"""The injected I/O boundary for what a document carries OUTSIDE any page.

The third seam module, beside `rm_seams` (pdfminer, the pages) and
`rm_seams_docx` (python-docx, the body): this one reads the parts of the same
two containers that no page renders -- a PDF's Info dictionary and XMP
packet, a DOCX's core and app properties and the revision, comment and hidden
markup left in its body. It keeps the contract the other two state: nothing
returned is a library object, so `rm_ats_metadata` can be driven by a
hand-built dict and the browser build carries no new dependency.

**Why its own module rather than more of either sibling.** `rm_seams` and
`rm_seams_docx` each read ONE library; this reads both, because the question
it answers -- "what does the file say about its author that the page does
not?" -- is the same for both formats and is what `rm_ats_metadata` composes
per format. Splitting it by library would put one section's two halves in
two files and leave neither under the cap for long.

**The PDF strings are decoded strictly, not with pdfminer's own decoder.**
`pdfminer.utils.decode_text` maps a byte PDFDocEncoding leaves undefined to
NUL and decodes UTF-16 with `errors="ignore"`, so a value that does not
decode comes back as plausible text with pieces missing. That is the wrong
answer for a report that quotes the value: `decode_pdf_string` below refuses
instead, and the refusal is reported as an entry whose value is `None`.
"""

from __future__ import annotations

import datetime
import zlib
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TypedDict

import docx
import docx.document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.part import XmlPart
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from pdfminer.pdfdocument import PDFDocument, PDFEncryptionError
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import PDFStream
from pdfminer.psparser import PSException
from pdfminer.utils import PDFDocEncoding

from .rm_metadata_xml import (
    MAX_XMP_BYTES,
    UNDECODABLE_XMP,
    MetadataEntry,
    app_entries,
    custom_entries,
    xmp_entries,
)
from .rm_pdf_limits import (
    PdfLimits,
    open_pdf_stream,
    resolve_limits,
    safe_resolve1,
)


class PdfMetadata(TypedDict):
    """A PDF's two metadata containers, each as a list of entries -- primitives only."""

    info: list[MetadataEntry]
    xmp: list[MetadataEntry]


class DocxMetadata(TypedDict):
    """A DOCX's two property parts and its body residue -- primitives only.

    `comment_count` is `None` when the package has no comments part at all,
    and a count (possibly zero) when it has one: a part that exists is a
    fact about the file even when it is empty.
    """

    core: list[MetadataEntry]
    app: list[MetadataEntry]
    tracked_insertions: int
    tracked_deletions: int
    comment_count: int | None
    hidden_runs: list[str]


_UTF16_BOM = b"\xfe\xff"
_UTF8_BOM = b"\xef\xbb\xbf"

#: Every property python-docx's `CoreProperties` exposes, by attribute name.
_CORE_PROPERTIES: tuple[str, ...] = (
    "author",
    "category",
    "comments",
    "content_status",
    "created",
    "identifier",
    "keywords",
    "language",
    "last_modified_by",
    "last_printed",
    "modified",
    "revision",
    "subject",
    "title",
    "version",
)

_APP_PART_NAME = "/docProps/app.xml"
_CUSTOM_PART_NAME = "/docProps/custom.xml"
_CUSTOM_PROPERTIES_RELTYPE = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    "custom-properties"
)

#: Clark names for skipping `mc:Fallback` when `mc:Choice` is present.
_COMPAT_NS = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ALTERNATE_CONTENT = _COMPAT_NS + "AlternateContent"
_CHOICE = _COMPAT_NS + "Choice"
_FALLBACK = _COMPAT_NS + "Fallback"
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W_INS = _W_NS + "ins"
_W_DEL = _W_NS + "del"
_W_R = _W_NS + "r"
_W_RPR = _W_NS + "rPr"
_W_VANISH = _W_NS + "vanish"
_W_T = _W_NS + "t"

#: `w:vanish` values that switch the property OFF -- the shape a run takes
#: when it inherits hidden from a style and overrides it (OOXML ST_OnOff).
_VANISH_OFF = frozenset({"0", "false", "off", "none"})


def decode_pdf_string(raw: bytes) -> str | None:
    """Decode one PDF text string, or `None` when it will not decode.

    The two encodings a PDF string may use (PDF 32000's text-string
    section): UTF-16BE behind a byte-order mark, and PDFDocEncoding
    otherwise; PDF 2.0 added UTF-8 behind its own mark. Every branch is
    strict. A PDFDocEncoding byte the standard leaves undefined maps to NUL
    in pdfminer's table, and NUL is not text, so its presence is the refusal
    for that branch.
    """
    try:
        if raw.startswith(_UTF16_BOM):
            return raw[len(_UTF16_BOM) :].decode("utf-16-be")
        if raw.startswith(_UTF8_BOM):
            return raw[len(_UTF8_BOM) :].decode("utf-8")
    except UnicodeDecodeError:
        return None
    text = "".join(PDFDocEncoding[byte] for byte in raw)
    return None if "\x00" in text else text


def _info_entries(document: PDFDocument) -> list[MetadataEntry]:
    """The Info dictionary's string-valued entries, decoded, in file order.

    `document.info` holds one dictionary per trailer, newest first; an
    incrementally-updated file may carry several, and the newest value of a
    key is the one a reader sees, so older dictionaries are folded in first.
    A non-string value (`/Trapped /False`, a name object) is not a field a
    person would read and is not reported.
    """
    merged: dict[str, object] = {}
    for info in reversed(document.info):
        merged.update(info)
    entries: list[MetadataEntry] = []
    for key, value in merged.items():
        raw = safe_resolve1(value)
        if isinstance(raw, bytes):
            entries.append({"name": str(key), "value": decode_pdf_string(raw)})
    return entries


def _bounded_stream_bytes(stream: PDFStream) -> bytes | None:
    """Decompress *stream* up to `MAX_XMP_BYTES`, returning `None` if oversized or unsupported."""
    raw = stream.get_rawdata()
    if raw is None:  # pragma: no cover - PDFStream always carries rawdata
        return None
    decipher = getattr(stream, "decipher", None)
    if callable(decipher) and stream.objid is not None and stream.genno is not None:
        try:
            raw = decipher(stream.objid, stream.genno, raw, stream.attrs)
        except (PSException, ValueError, TypeError, KeyError):
            return None
    filters = stream.get_filters()
    if not filters:
        return raw if len(raw) <= MAX_XMP_BYTES else None
    if (
        len(filters) == 1
        and str(getattr(filters[0][0], "name", filters[0][0])).lstrip("/")
        in ("FlateDecode", "Fl")
        and not filters[0][1]
    ):
        decompressor = zlib.decompressobj()
        try:
            data = decompressor.decompress(raw, MAX_XMP_BYTES + 1)
        except zlib.error:
            return None
        if (
            len(data) > MAX_XMP_BYTES
            or decompressor.unconsumed_tail
            or not decompressor.eof
        ):
            return None
        return data
    return None


def _xmp_entries(document: PDFDocument) -> list[MetadataEntry]:
    """The catalog's `/Metadata` stream as entries, or `[]` when there is none.

    A stream pdfminer cannot decode (an unsupported filter) or that exceeds
    `MAX_XMP_BYTES` is reported as the one undecodable entry rather than
    raised: the packet is data for the caller to branch on, the same contract
    every reader here keeps.
    """
    if "Metadata" not in document.catalog:
        return []
    stream = safe_resolve1(document.catalog["Metadata"])
    if not isinstance(stream, PDFStream):
        return [UNDECODABLE_XMP]
    blob = _bounded_stream_bytes(stream)
    if blob is None:
        return [UNDECODABLE_XMP]
    return xmp_entries(blob)


def read_pdf_metadata(
    path: Path, *, limits: PdfLimits | None = None, data: bytes | None = None
) -> PdfMetadata:
    """Read `path`'s Info dictionary and XMP packet as plain data.

    A fourth open of the same file after `rm_ingest` and `rm_seams`'s two
    page reads, and the cheapest of the four: no page is interpreted, so only
    the byte cap of `limits` applies, applied before the file is opened as
    `read_pdf` applies it. A document that needs a password yields two empty
    lists rather than raising, matching `read_pdf`'s contract; `rm_ingest`
    has already refused such a file before this is ever reached.
    """
    limits = resolve_limits(limits)
    with open_pdf_stream(path, limits, data=data) as handle:
        try:
            document = PDFDocument(PDFParser(handle))
        except PDFEncryptionError:
            return {"info": [], "xmp": []}
        return {"info": _info_entries(document), "xmp": _xmp_entries(document)}


def _core_entries(document: docx.document.Document) -> list[MetadataEntry]:
    """Every core property python-docx reports as present, as text.

    A date renders as ISO 8601; the revision count as its digits. A property
    whose element is absent (`None` from python-docx) is absent here too, and
    one whose element is present but empty is reported as `""` -- the rule
    that treats a blank as nothing lives one layer up, with the checks.
    """
    properties = document.core_properties
    entries: list[MetadataEntry] = []
    for name in _CORE_PROPERTIES:
        value = getattr(properties, name)
        if value is None:
            continue
        text = value.isoformat() if isinstance(value, datetime.datetime) else str(value)
        entries.append({"name": name, "value": text})
    return entries


def _find_package_part(
    document: docx.document.Document, reltype: str, fallback_partname: str
) -> bytes | None:
    """Locate a package part by relationship type, falling back to its conventional path."""
    for rel in document.part.package.rels.values():
        if rel.is_external:
            continue
        if rel.reltype == reltype:
            return rel.target_part.blob
    for part in document.part.package.iter_parts():
        if str(part.partname).casefold() == fallback_partname.casefold():
            return part.blob
    return None


def _app_entries(document: docx.document.Document) -> list[MetadataEntry]:
    """The `docProps/app.xml` and `docProps/custom.xml` properties, or `[]` without them.

    Resolved via OPC relationship types (`EXTENDED_PROPERTIES` and
    `custom-properties`) with fallback to their conventional part names.
    """
    entries: list[MetadataEntry] = []
    app_blob = _find_package_part(
        document, RELATIONSHIP_TYPE.EXTENDED_PROPERTIES, _APP_PART_NAME
    )
    if app_blob is not None:
        entries.extend(app_entries(app_blob))
    custom_blob = _find_package_part(
        document, _CUSTOM_PROPERTIES_RELTYPE, _CUSTOM_PART_NAME
    )
    if custom_blob is not None:
        entries.extend(custom_entries(custom_blob))
    return entries


#: Maximum XML nesting depth walked iteratively in DOCX body trees.
_MAX_XML_DEPTH = 128


def _iter_active_elements(element: BaseOxmlElement) -> Iterator[BaseOxmlElement]:
    """Yield descendants of *element* iteratively, skipping `mc:Fallback` when `mc:Choice` exists."""
    stack: list[tuple[BaseOxmlElement, int]] = [
        (child, 0) for child in reversed(list(element.iterchildren()))
    ]
    while stack:
        child, depth = stack.pop()
        if child.tag == _ALTERNATE_CONTENT:
            if depth >= _MAX_XML_DEPTH:
                continue
            choice = child.find(_CHOICE)
            branch = choice if choice is not None else child.find(_FALLBACK)
            if branch is not None:
                for sub in reversed(list(branch.iterchildren())):
                    stack.append((sub, depth + 1))
        else:
            yield child
            if depth < _MAX_XML_DEPTH:
                for sub in reversed(list(child.iterchildren())):
                    stack.append((sub, depth + 1))


def _hidden_run_texts(active: Sequence[BaseOxmlElement]) -> list[str]:
    """The text of every run carrying Word's Hidden font property, switched on.

    Direct formatting only: a run inheriting hidden from a character style
    carries no `w:vanish` of its own and is not seen here. A run whose
    `w:vanish` is explicitly switched off is visible and is skipped, and a
    hidden run with no text hides nothing. Operates on the pre-walked active
    elements (which skip `mc:Fallback` when `mc:Choice` is present).
    """
    texts: list[str] = []
    for elem in active:
        if elem.tag != _W_R:
            continue
        rpr = elem.find(_W_RPR)
        if rpr is None:
            continue
        vanish = rpr.find(_W_VANISH)
        if vanish is None:
            continue
        raw_val = vanish.get(qn("w:val"))
        if raw_val is not None and raw_val.strip().casefold() in _VANISH_OFF:
            continue
        text = "".join(t.text or "" for t in elem.findall(_W_T))
        if text:
            texts.append(text)
    return texts


def _comment_count(document: docx.document.Document) -> int | None:
    """How many comments the comments part holds, or `None` when there is no part.

    Reached through the relationship rather than `document.comments`, which
    CREATES an empty comments part on a document that has none -- the read
    would then report the part it had just added.
    """
    try:
        part = document.part.part_related_by(RELATIONSHIP_TYPE.COMMENTS)
    except KeyError:
        return None
    if not isinstance(part, XmlPart):
        return None
    return len(part.element.xpath("./w:comment"))


def read_docx_metadata(path: Path) -> DocxMetadata:
    """Read `path`'s properties and body residue as plain data.

    Revisions are counted over the body only, headers and footers excluded,
    and only the two Word writes for an edit: `w:ins` and `w:del`. A tracked
    MOVE is recorded as a different pair of elements and is not counted.
    Skips `mc:Fallback` subtrees when `mc:Choice` exists.
    """
    from .rm_ingest import open_guarded_zip

    with open_guarded_zip(path) as stream:
        document = docx.Document(stream)
    body = document.element.body
    active = list(_iter_active_elements(body))
    return {
        "core": _core_entries(document),
        "app": _app_entries(document),
        "tracked_insertions": sum(1 for el in active if el.tag == _W_INS),
        "tracked_deletions": sum(1 for el in active if el.tag == _W_DEL),
        "comment_count": _comment_count(document),
        "hidden_runs": _hidden_run_texts(active),
    }
