"""Structured document preview builder for ResumeXray's Original tab.

Produces safe, bounded preview payloads for PDF (rendered natively by the host),
plain text (capped non-blocking regular-file read), and DOCX (document-order
paragraphs, headings, content controls, tracked ``<w:ins>``/``<w:del>`` runs,
layout tables, anchored text boxes, and per-section multi-column metadata). Any
unexpected read or parse failure degrades to an ``unavailable`` payload so
document inspection never fails.
"""

from __future__ import annotations

import dataclasses
import itertools
import re
import sys
import zipfile
from pathlib import Path
from typing import Final

import docx
from docx.opc.exceptions import OpcError
from docx.oxml.parser import etree
from docx.table import Table
from docx.text.paragraph import Paragraph

_HERE = Path(__file__).resolve().parent
_PROJECT = _HERE.parents[2]
for _p in (str(_HERE), str(_PROJECT)):
    if _p not in sys.path:  # pragma: no cover - idempotent bootstrap insert
        sys.path.insert(0, _p)

import rma_docx_xml  # noqa: E402 - sibling src/ inserted above
from src import rm_ingest, rm_ingest_format, rm_model  # noqa: E402 - project root inserted above

#: Maximum lines returned for plain-text previews.
MAX_PREVIEW_LINES: Final = 500
#: Maximum characters read for plain-text previews.
MAX_PREVIEW_CHARS: Final = 100_000
#: Maximum raw UTF-8 bytes read for plain-text previews (up to 4 bytes per char).
MAX_PREVIEW_BYTES: Final = MAX_PREVIEW_CHARS * 4
#: Maximum body blocks (paragraphs/headings/tables) returned for DOCX previews.
MAX_DOCX_BLOCKS: Final = 300

_UNAVAILABLE_REASON: Final = "Preview unavailable for this file."
#: Word tokenizer matching `rm_diff._WORD`: preserves Unicode words and `C++`/`C#`.
_OVERLAP_WORD_RE: Final = re.compile(r"c\+\+|c#|\w+")


def _unavailable() -> dict[str, object]:
    """Return the fallback payload when preview generation cannot read a file."""
    return {"kind": "unavailable", "reason": _UNAVAILABLE_REASON}


def _preview_text(path: Path) -> dict[str, object]:
    """Read a bounded, non-blocking regular-file UTF-8 text preview from *path*."""
    raw_bytes, byte_truncated = rm_ingest_format.read_regular_bytes(
        path, max_bytes=MAX_PREVIEW_BYTES
    )
    raw = raw_bytes.decode("utf-8", errors="replace")
    truncated = byte_truncated or len(raw) > MAX_PREVIEW_CHARS
    if len(raw) > MAX_PREVIEW_CHARS:
        raw = raw[:MAX_PREVIEW_CHARS]
    lines = raw.splitlines()
    if len(lines) > MAX_PREVIEW_LINES:
        lines = lines[:MAX_PREVIEW_LINES]
        truncated = True
    return {"kind": "text", "lines": lines, "truncated": truncated}


def _preview_docx(path: Path) -> dict[str, object]:
    """Build a bounded structured preview from a guarded DOCX file."""
    with rm_ingest.open_guarded_zip(path) as stream:
        document = docx.Document(stream)
    body = document.element.body
    blocks: list[dict[str, object]] = []
    pages: list[list[dict[str, object]]] = []
    current_page: list[dict[str, object]] = []
    pending_section_blocks: list[dict[str, object]] = []
    truncated = False

    body_iter = rma_docx_xml.iter_body_blocks(body)
    for child in body_iter:
        tag = child.tag
        if len(blocks) >= MAX_DOCX_BLOCKS:
            truncated = True
            # Keep scanning for the current section's closing `w:sectPr` so
            # pending blocks still receive their true section column count.
            for rem in itertools.chain((child,), body_iter):
                if rem.tag == rma_docx_xml.W_P:
                    rem_sect = rma_docx_xml.paragraph_sect_pr(rem)
                    if rem_sect is not None:
                        rma_docx_xml.apply_section_columns(
                            pending_section_blocks, rem_sect
                        )
                        pending_section_blocks.clear()
                        break
            break
        if tag == rma_docx_xml.W_P:
            break_before, break_after = rma_docx_xml.paragraph_page_breaks(child)
            runs = rma_docx_xml.extract_paragraph_runs(child)
            sect_pr = rma_docx_xml.paragraph_sect_pr(child)
            if not any(str(r["text"]).strip() for r in runs):
                if (break_before or break_after) and current_page:
                    pages.append(current_page)
                    current_page = []
                if sect_pr is not None:
                    rma_docx_xml.apply_section_columns(pending_section_blocks, sect_pr)
                    pending_section_blocks.clear()
                continue
            if break_before and current_page:
                pages.append(current_page)
                current_page = []
            para = Paragraph(child, document)
            style_name = para.style.name if para.style and para.style.name else ""
            level = rma_docx_xml.heading_level(style_name)
            align = rma_docx_xml.extract_paragraph_align(child)
            if level is not None:
                block: dict[str, object] = {
                    "type": "heading",
                    "level": level,
                    "style": style_name,
                    "runs": runs,
                }
            else:
                block = {"type": "paragraph", "style": style_name, "runs": runs}
            if align is not None:
                block["align"] = align
            blocks.append(block)
            current_page.append(block)
            pending_section_blocks.append(block)
            if sect_pr is not None:
                rma_docx_xml.apply_section_columns(pending_section_blocks, sect_pr)
                pending_section_blocks.clear()
            if break_after:
                pages.append(current_page)
                current_page = []
        else:
            rows = rma_docx_xml.extract_table_rows(Table(child, document))
            if rows:
                tbl_block: dict[str, object] = {"type": "table", "rows": rows}
                blocks.append(tbl_block)
                current_page.append(tbl_block)
                pending_section_blocks.append(tbl_block)

    if pending_section_blocks:
        rma_docx_xml.apply_section_columns(
            pending_section_blocks, body.find(rma_docx_xml.W_SECT_PR)
        )
    if current_page:
        pages.append(current_page)

    headers, footers = rma_docx_xml.extract_headers_footers(document)
    return {
        "kind": "docx",
        "blocks": blocks,
        "pages": pages,
        "page_size_in": rma_docx_xml.extract_page_size_in(document),
        "headers": headers,
        "footers": footers,
        "text_boxes": rma_docx_xml.extract_text_boxes(body),
        "truncated": truncated,
    }


def text_overlap_ratio(before_text: str, after_text: str) -> float:
    """Return Jaccard word overlap in [0.0, 1.0] between *before_text* and *after_text*."""
    before_words = set(_OVERLAP_WORD_RE.findall(before_text.casefold()))
    after_words = set(_OVERLAP_WORD_RE.findall(after_text.casefold()))
    union = before_words | after_words
    if not union:
        return 1.0
    return len(before_words & after_words) / len(union)


def build_document_preview(path: Path, source_format: str) -> dict[str, object]:
    """Build the Original-tab preview payload for *path* of *source_format*."""
    if source_format == "pdf":
        return {"kind": "pdf"}
    try:
        if source_format == "text":
            return _preview_text(path)
        if source_format == "docx":
            return _preview_docx(path)
    except (
        OSError,
        rm_ingest.IngestError,
        ValueError,
        zipfile.BadZipFile,
        OpcError,
        etree.XMLSyntaxError,
        KeyError,
        RecursionError,
    ):
        return _unavailable()
    return _unavailable()


def _serialize_overlay(overlay: object) -> dict[str, object] | None:
    """Serialize a ``PageOverlay`` dataclass to a dict, or return None."""
    if (
        overlay is None
        or not dataclasses.is_dataclass(overlay)
        or isinstance(overlay, type)
    ):
        return None
    return dataclasses.asdict(overlay)


def _violated_finding_summaries(report: rm_model.AtsReport) -> list[dict[str, object]]:
    """Return compact summaries of every violated finding in *report*."""
    summaries: list[dict[str, object]] = []
    for finding in (*report.findings, *report.metadata_findings):
        if finding.outcome == rm_model.Outcome.VIOLATED:
            summaries.append(
                {
                    "check_id": finding.check_id,
                    "outcome": str(finding.outcome),
                    "configured_severity": str(finding.configured_severity),
                    "observed": finding.observed,
                    "threshold": finding.threshold,
                    "page": finding.page,
                    "unit": finding.unit or "",
                    "message": finding.message,
                }
            )
    return summaries


def build_compare_preview_fields(
    before_path: Path,
    before_report: rm_model.AtsReport,
    after_path: Path,
    after_report: rm_model.AtsReport,
) -> dict[str, object]:
    """Build side-by-side preview, overlay, findings, and overlap fields for a diff reply."""
    return {
        "before_preview": build_document_preview(
            before_path, before_report.source_format
        ),
        "after_preview": build_document_preview(after_path, after_report.source_format),
        "before_overlay": _serialize_overlay(before_report.page1_overlay),
        "after_overlay": _serialize_overlay(after_report.page1_overlay),
        "before_overlays": [
            _serialize_overlay(item) for item in before_report.page_overlays
        ],
        "after_overlays": [
            _serialize_overlay(item) for item in after_report.page_overlays
        ],
        "before_findings": _violated_finding_summaries(before_report),
        "after_findings": _violated_finding_summaries(after_report),
        "text_overlap": round(
            text_overlap_ratio(
                before_report.extracted_text, after_report.extracted_text
            ),
            4,
        ),
    }
