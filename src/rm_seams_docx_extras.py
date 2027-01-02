"""Guarded DOCX zip reader for SmartArt diagrams, footnotes, and endnotes.

Inspects `word/diagrams/data*.xml`, `word/footnotes.xml`, and `word/endnotes.xml`
directly from the DOCX archive with `guard_zip`, bounded per-member and
aggregate diagram reads, and a DTD/ENTITY guard so this helper is safe even
when invoked standalone outside `rm_ingest`.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import BinaryIO, TypedDict
from xml.parsers.expat import XMLParserType

from .rm_metadata_xml import ForbiddenXmlError, create_dtd_guard, feed_dtd_guard

_DRAWING_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_A_T = _DRAWING_NS + "t"
_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W_T = _WORD_NS + "t"
_W_TYPE = _WORD_NS + "type"
_W_FOOTNOTE = _WORD_NS + "footnote"
_W_ENDNOTE = _WORD_NS + "endnote"

#: Built-in Word separator notes that carry no user content.
_SEPARATOR_TYPES = frozenset(
    {"separator", "continuationSeparator", "continuationNotice"}
)

#: Per-member decompressed byte cap for XML parts read here (5 MiB).
_MAX_XML_PART_BYTES = 5 * 1024 * 1024
#: Aggregate decompressed byte cap across all `word/diagrams/data*.xml` entries (10 MiB).
_MAX_TOTAL_DIAGRAM_BYTES = 10 * 1024 * 1024


class DocxSmartArtNotes(TypedDict):
    """Non-empty text items extracted from SmartArt, footnotes, and endnotes."""

    smartart_texts: list[str]
    footnote_texts: list[str]
    endnote_texts: list[str]


def _read_guarded_xml(
    archive: zipfile.ZipFile,
    name: str,
    *,
    max_bytes: int | None = None,
) -> tuple[ET.Element | None, int]:
    """Read and parse one XML member with a byte cap and DTD/ENTITY guard."""
    limit = _MAX_XML_PART_BYTES if max_bytes is None else max_bytes
    guard: XMLParserType | None = create_dtd_guard()
    chunks: list[bytes] = []
    total = 0
    with archive.open(name) as member:
        try:
            while chunk := member.read(65_536):
                total += len(chunk)
                if total > limit:
                    return None, total
                guard = feed_dtd_guard(guard, chunk)
                chunks.append(chunk)
            feed_dtd_guard(guard, b"", final=True)
        except ForbiddenXmlError:
            return None, total
    try:
        return ET.fromstring(b"".join(chunks)), total
    except ET.ParseError:
        return None, total


def _extract_smartart_texts(root: ET.Element) -> list[str]:
    """Return non-empty `<a:t>` text values from one SmartArt data XML part."""
    texts: list[str] = []
    for elem in root.iter(_A_T):
        text = (elem.text or "").strip()
        if text:
            texts.append(text)
    return texts


def _extract_note_texts(root: ET.Element, note_tag: str) -> list[str]:
    """Return non-empty footnote/endnote texts in a linear single-pass walk.

    Skips built-in separator notes and never re-traverses descendants when
    malformed XML nests a `<w:footnote>` or `<w:endnote>` inside another.
    """
    texts: list[str] = []
    # Stack entries are `(element, exit_marker)`. When entering a top-level
    # non-separator note, push an exit marker so we flush its accumulated text
    # once all of its descendants have been visited in O(N) total time.
    active_parts: list[str] | None = None
    stack: list[tuple[ET.Element | None, bool]] = [(root, False)]
    while stack:
        elem, is_exit = stack.pop()
        if is_exit:
            assert active_parts is not None
            joined = "".join(active_parts).strip()
            if joined:
                texts.append(joined)
            active_parts = None
            continue
        assert elem is not None
        if elem.tag == note_tag and active_parts is None:
            if elem.get(_W_TYPE) in _SEPARATOR_TYPES:
                continue
            active_parts = []
            stack.append((None, True))
        elif elem.tag == _W_T and active_parts is not None:
            if elem.text:
                active_parts.append(elem.text)
        for child in reversed(list(elem)):
            stack.append((child, False))
    return texts


def _scan_archive_extras(archive: zipfile.ZipFile) -> DocxSmartArtNotes:
    """Extract SmartArt, footnote, and endnote text from an already-guarded zip."""
    smartart: list[str] = []
    footnotes: list[str] = []
    endnotes: list[str] = []
    diagram_bytes_remaining = _MAX_TOTAL_DIAGRAM_BYTES
    seen: set[str] = set()
    for name in archive.namelist():
        lower = name.lower()
        if lower in seen:
            continue
        seen.add(lower)
        if lower.startswith("word/diagrams/data") and lower.endswith(".xml"):
            if diagram_bytes_remaining <= 0:
                continue
            cap = min(_MAX_XML_PART_BYTES, diagram_bytes_remaining)
            root, read_bytes = _read_guarded_xml(archive, name, max_bytes=cap)
            diagram_bytes_remaining = max(0, diagram_bytes_remaining - read_bytes)
            if root is not None:
                smartart.extend(_extract_smartart_texts(root))
        elif lower == "word/footnotes.xml":
            root, _ = _read_guarded_xml(archive, name)
            if root is not None:
                footnotes.extend(_extract_note_texts(root, _W_FOOTNOTE))
        elif lower == "word/endnotes.xml":
            root, _ = _read_guarded_xml(archive, name)
            if root is not None:
                endnotes.extend(_extract_note_texts(root, _W_ENDNOTE))
    return {
        "smartart_texts": smartart,
        "footnote_texts": footnotes,
        "endnote_texts": endnotes,
    }


def read_docx_smartart_and_notes(
    path: Path, *, stream: BinaryIO | None = None
) -> DocxSmartArtNotes:
    """Inspect a DOCX zip for non-empty SmartArt, footnote, and endnote text."""
    if stream is not None:
        with zipfile.ZipFile(stream) as archive:
            return _scan_archive_extras(archive)
    from .rm_ingest import (
        open_guarded_zip,
    )  # lazy import avoids rm_ingest <-> rm_seams cycle

    with open_guarded_zip(path) as handle, zipfile.ZipFile(handle) as archive:
        return _scan_archive_extras(archive)
