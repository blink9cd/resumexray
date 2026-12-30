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
from pypdf.generic import DictionaryObject, IndirectObject, NameObject

from . import rm_ingest, rm_metadata_xml, rm_settings
from .rm_pdf_limits import (
    MAX_INDIRECT_HOPS,
    ParseBudget,
    PdfLimitExceeded,
    PdfLimits,
    open_guarded_pdf,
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
#: Maximum total annotation entries inspected while stripping a PDF.
_MAX_ANNOT_NODES: Final[int] = 10_000
#: Minimal empty custom-properties XML written when an unlinked custom part remains.
_EMPTY_CUSTOM_XML: Final[bytes] = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
    b'custom-properties"/>'
)


def _safe_pypdf_resolve(obj: object, *, max_hops: int = MAX_INDIRECT_HOPS) -> object:
    """Resolve a `pypdf` `IndirectObject` chain with cycle and hop-count guards."""
    seen: set[tuple[int, int]] = set()
    current = obj
    while isinstance(current, IndirectObject):
        key = (current.idnum, current.generation)
        if key in seen:
            raise PdfLimitExceeded(
                f"cyclic PDF indirect object reference ({current.idnum} {current.generation})"
            )
        if len(seen) >= max_hops:
            raise PdfLimitExceeded(
                f"PDF indirect reference chain exceeded the {max_hops}-hop cap"
            )
        seen.add(key)
        current = current.get_object()
    return current


def _strip_page_and_annot_metadata(
    writer: PdfWriter, stripped: set[str], budget: ParseBudget
) -> None:
    """Remove page-level `/Metadata` streams and annotation `/T`/`/M` metadata."""
    meta_key = NameObject("/Metadata")
    annots_key = NameObject("/Annots")
    visited_annots = 0
    for page in writer.pages:
        budget.check_deadline(context="while stripping page metadata")
        if meta_key in page:
            del page[meta_key]
            stripped.add("PageMetadata")
        if annots_key not in page:
            continue
        annots_obj = _safe_pypdf_resolve(page[annots_key])
        if not isinstance(annots_obj, list):
            continue
        for ref in annots_obj:
            visited_annots += 1
            if visited_annots > _MAX_ANNOT_NODES:
                raise PdfLimitExceeded(
                    f"PDF annotation traversal exceeded the {_MAX_ANNOT_NODES:,}-node cap"
                )
            budget.check_deadline(context="while stripping annotations")
            annot = _safe_pypdf_resolve(ref)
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
    budget = ParseBudget(source, resolved)
    with open_guarded_pdf(source, resolved) as handle:
        try:
            reader = PdfReader(handle)
        except Exception as exc:
            raise ValueError(f"Could not read PDF '{source.name}': {exc}") from exc
        if reader.is_encrypted:
            raise ValueError(
                f"Cannot strip metadata from encrypted PDF '{source.name}'."
            )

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
        writer._info = (
            None  # clear default pypdf /Producer so /Info is omitted entirely
        )
        xmp_key = NameObject("/Metadata")
        if xmp_key in writer.root_object:
            del writer.root_object[xmp_key]
        _strip_page_and_annot_metadata(writer, stripped, budget)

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


#: Extended properties cleared from `docProps/app.xml` (reported fields plus `HyperlinkBase`).
_STRIP_APP_PROPERTIES: Final[tuple[str, ...]] = (
    *rm_metadata_xml.APP_PROPERTIES,
    "HyperlinkBase",
)


def _strip_docx_app(document: docx.document.Document, stripped: set[str]) -> None:
    """Clear reported extended properties and `HyperlinkBase` from all `docProps/app.xml` parts."""
    candidates = [
        rel.target_part
        for rel in document.part.package.rels.values()
        if not rel.is_external
        and (
            rel.reltype == RELATIONSHIP_TYPE.EXTENDED_PROPERTIES
            or str(rel.target_part.partname).casefold() == "/docprops/app.xml"
        )
    ]
    candidates.extend(
        part
        for part in document.part.package.iter_parts()
        if str(part.partname).casefold() == "/docprops/app.xml"
    )
    seen_parts: set[int] = set()
    for app_part in candidates:
        if id(app_part) in seen_parts:
            continue
        seen_parts.add(id(app_part))
        root = rm_metadata_xml.parse_guarded(app_part.blob)
        if root is None:
            raise ValueError("docProps/app.xml could not be parsed safely")
        changed = False
        for name in _STRIP_APP_PROPERTIES:
            child = root.find(f"{{{_APP_NS}}}{name}")
            if child is not None:
                text = (child.text or "").strip()
                if text and not (name == "TotalTime" and text == "0"):
                    stripped.add(name)
                root.remove(child)
                changed = True
        if changed:
            app_part._blob = ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _record_custom_part(blob: bytes, stripped: set[str]) -> None:
    """Record stripped property names from a `docProps/custom.xml` part blob."""
    if rm_metadata_xml.parse_guarded(blob) is None:
        stripped.add("custom.xml (unreadable)")
        return
    for entry in rm_metadata_xml.custom_entries(blob):
        if entry["value"] and entry["value"].strip():
            stripped.add(entry["name"])


def _strip_docx_custom(document: docx.document.Document, stripped: set[str]) -> None:
    """Remove `docProps/custom.xml` relationships and clear any remaining custom parts."""
    rels = document.part.package.rels
    seen_parts: set[int] = set()
    to_remove = [
        r_id
        for r_id, rel in rels.items()
        if not rel.is_external
        and (
            rel.reltype == _CUSTOM_PROPERTIES_RELTYPE
            or str(rel.target_part.partname).casefold() == "/docprops/custom.xml"
        )
    ]
    for r_id in to_remove:
        part = rels[r_id].target_part
        if id(part) not in seen_parts:
            seen_parts.add(id(part))
            _record_custom_part(part.blob, stripped)
            part._blob = _EMPTY_CUSTOM_XML
        del rels[r_id]
    for part in document.part.package.iter_parts():
        if (
            str(part.partname).casefold() == "/docprops/custom.xml"
            and id(part) not in seen_parts
        ):
            seen_parts.add(id(part))
            _record_custom_part(part.blob, stripped)
            part._blob = _EMPTY_CUSTOM_XML


def _strip_docx(source: Path, destination: Path) -> list[str]:
    """Clear DOCX core, app, and custom properties and save an atomic cleaned copy."""
    try:
        with rm_ingest.open_guarded_zip(source) as stream:
            document = docx.Document(stream)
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
