"""One-click metadata stripper for PDF and DOCX resume files.

Creates a cleaned copy at a caller-chosen destination using `atomic_write`
(with `os.fsync` and restrictive `0o600` permissions) so concurrent readers
never see a half-written file. Dispatches on magic-byte format detection
(`rm_ingest.detect_format`) rather than filename suffix. Raises `ValueError`
for unsupported formats (such as `.txt`), missing files, encrypted PDFs, or
unreadable/corrupt containers, and `PdfLimitExceeded` for oversized/over-budget
PDFs.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Final

import docx
import docx.document
from docx.opc.constants import RELATIONSHIP_TYPE
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject

from . import rm_ingest, rm_metadata_xml, rm_settings
from .rm_pdf_limits import (
    ParseBudget,
    PdfLimits,
    guard_pdf_size,
    resolve_limits,
)

#: Mode used when writing cleaned output files (owner read/write only).
_CLEAN_FILE_MODE: Final[int] = 0o600

#: OPC relationship type for `docProps/custom.xml`.
_CUSTOM_PROPERTIES_RELTYPE: Final[str] = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    "custom-properties"
)

#: Namespace URI for `docProps/app.xml` extended properties.
_APP_NS: Final[str] = (
    "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
)

#: Mapping from XML local names in `docProps/core.xml` to canonical field names.
_CORE_XML_TO_NAME: Final[dict[str, str]] = {
    "creator": "author",
    "description": "comments",
    "lastModifiedBy": "last_modified_by",
    "lastPrinted": "last_printed",
    "contentStatus": "content_status",
}

#: PDF annotation keys carrying author or modification-date metadata.
_ANNOT_METADATA_KEYS: Final[tuple[tuple[str, str], ...]] = (
    ("/T", "AnnotationAuthor"),
    ("/M", "AnnotationModDate"),
)


def _strip_page_and_annot_metadata(writer: PdfWriter, stripped: set[str]) -> None:
    """Remove page-level `/Metadata` streams and annotation `/T`/`/M` metadata."""
    meta_key = NameObject("/Metadata")
    annots_key = NameObject("/Annots")
    for page in writer.pages:
        if meta_key in page:
            del page[meta_key]
            stripped.add("PageMetadata")
        if annots_key not in page:
            continue
        annots_obj = page[annots_key].get_object()
        if not isinstance(annots_obj, list):
            continue
        for ref in annots_obj:
            annot = ref.get_object()
            if not isinstance(annot, DictionaryObject):
                continue
            for key_str, label in _ANNOT_METADATA_KEYS:
                key_obj = NameObject(key_str)
                if key_obj in annot:
                    del annot[key_obj]
                    stripped.add(label)


def _strip_pdf(
    source: Path, destination: Path, *, limits: PdfLimits | None = None
) -> list[str]:
    """Clone PDF preserving structure/accessibility tags while stripping metadata."""
    resolved = resolve_limits(limits)
    guard_pdf_size(source, resolved)

    budget = ParseBudget(source, resolved)
    try:
        reader = PdfReader(str(source))
    except Exception as exc:
        raise ValueError(f"Could not read PDF '{source.name}': {exc}") from exc
    if reader.is_encrypted:
        raise ValueError(f"Cannot strip metadata from encrypted PDF '{source.name}'.")

    for index, _ in enumerate(reader.pages):
        budget.check_page(index)

    stripped: set[str] = set()
    if reader.metadata:
        for key, value in reader.metadata.items():
            if value is not None and str(value).strip():
                stripped.add(str(key).lstrip("/"))

    if "/Metadata" in reader.root_object:
        stripped.add("XMP")

    # `clone_document_from_reader` preserves document-level `/StructTreeRoot`,
    # `/MarkInfo`, `/Lang`, and `/Outlines` (keeping tagged PDFs tagged).
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    writer.add_metadata({})
    writer._info = None  # clear default pypdf /Producer so /Info is omitted entirely
    xmp_key = NameObject("/Metadata")
    if xmp_key in writer.root_object:
        del writer.root_object[xmp_key]
    _strip_page_and_annot_metadata(writer, stripped)

    buffer = io.BytesIO()
    writer.write(buffer)
    rm_settings.replace_bytes(destination, buffer.getvalue(), mode=_CLEAN_FILE_MODE)
    return sorted(stripped)


def _strip_docx_core(document: docx.document.Document, stripped: set[str]) -> None:
    """Remove all metadata child elements from `docProps/core.xml`."""
    core_el = document.core_properties._element
    for child in list(core_el):
        local = str(child.tag).rsplit("}", 1)[-1]
        text = (child.text or "").strip()
        if text and not (local == "revision" and text == "0"):
            stripped.add(_CORE_XML_TO_NAME.get(local, local))
        core_el.remove(child)


def _strip_docx_app(document: docx.document.Document, stripped: set[str]) -> None:
    """Clear reported extended properties from `docProps/app.xml`."""
    app_part = None
    for rel in document.part.package.rels.values():
        if rel.is_external:
            continue
        if (
            rel.reltype == RELATIONSHIP_TYPE.EXTENDED_PROPERTIES
            or str(rel.target_part.partname) == "/docProps/app.xml"
        ):
            app_part = rel.target_part
            break
    if app_part is None:
        return
    root = rm_metadata_xml.parse_guarded(app_part.blob)
    if root is None:
        raise ValueError("docProps/app.xml could not be parsed safely")
    changed = False
    for name in rm_metadata_xml.APP_PROPERTIES:
        child = root.find(f"{{{_APP_NS}}}{name}")
        if child is not None:
            text = (child.text or "").strip()
            if text and not (name == "TotalTime" and text == "0"):
                stripped.add(name)
            root.remove(child)
            changed = True
    if changed:
        app_part._blob = ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _strip_docx_custom(document: docx.document.Document, stripped: set[str]) -> None:
    """Remove `docProps/custom.xml` relationships from the package."""
    rels = document.part.package.rels
    to_remove = [
        r_id
        for r_id, rel in rels.items()
        if not rel.is_external
        and (
            rel.reltype == _CUSTOM_PROPERTIES_RELTYPE
            or str(rel.target_part.partname) == "/docProps/custom.xml"
        )
    ]
    for r_id in to_remove:
        part = rels[r_id].target_part
        if rm_metadata_xml.parse_guarded(part.blob) is None:
            stripped.add("custom.xml (unreadable)")
        else:
            for entry in rm_metadata_xml.custom_entries(part.blob):
                if entry["value"] and entry["value"].strip():
                    stripped.add(entry["name"])
        del rels[r_id]


def _strip_docx(source: Path, destination: Path) -> list[str]:
    """Clear DOCX core, app, and custom properties and save an atomic cleaned copy."""
    try:
        rm_ingest.guard_zip(source)
        document = docx.Document(str(source))
    except Exception as exc:
        raise ValueError(f"Could not read DOCX '{source.name}': {exc}") from exc

    stripped: set[str] = set()
    _strip_docx_core(document, stripped)
    _strip_docx_app(document, stripped)
    _strip_docx_custom(document, stripped)

    buffer = io.BytesIO()
    document.save(buffer)
    rm_settings.replace_bytes(destination, buffer.getvalue(), mode=_CLEAN_FILE_MODE)
    return sorted(stripped)


def strip_document_metadata(
    source: Path, destination: Path, *, limits: PdfLimits | None = None
) -> list[str]:
    """Strip document metadata from *source* into *destination*.

    Dispatches by content format (`rm_ingest.detect_format`) rather than file
    extension. Supports PDF and DOCX files. Returns a sorted list of stripped
    metadata field names. Raises `PdfLimitExceeded` if a PDF exceeds configured
    limits, or `ValueError` if *source* does not exist, uses an unsupported
    format, is encrypted, or cannot be parsed.
    """
    if not source.is_file():
        raise ValueError(f"Source file not found: '{source.name}'.")
    fmt = rm_ingest.detect_format(source)
    if fmt == "pdf":
        return _strip_pdf(source, destination, limits=limits)
    if fmt == "docx":
        return _strip_docx(source, destination)
    raise ValueError(
        f"Unsupported format '{fmt}' for metadata stripping; "
        "only .pdf and .docx files are supported."
    )
