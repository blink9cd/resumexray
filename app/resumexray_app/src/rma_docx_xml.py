"""WordprocessingML XML extraction helpers for ResumeXray's DOCX preview builder.

Pure, stateless, iterative helpers that inspect ``python-docx`` / lxml elements
for run styles, tracked insertions/deletions, layout tables, content controls
(``w:sdt``), anchored text boxes, headers/footers, page breaks, page size, and
per-section column counts with bounded traversal depth.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Final

from docx.document import Document as DocxDocument
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.table import Table

W_NS: Final = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W_P: Final = W_NS + "p"
W_PPR: Final = W_NS + "pPr"
W_R: Final = W_NS + "r"
W_RPR: Final = W_NS + "rPr"
W_TBL: Final = W_NS + "tbl"
W_SDT: Final = W_NS + "sdt"
W_SDT_CONTENT: Final = W_NS + "sdtContent"
W_INS: Final = W_NS + "ins"
W_DEL: Final = W_NS + "del"
W_T: Final = W_NS + "t"
W_DEL_TEXT: Final = W_NS + "delText"
W_TAB: Final = W_NS + "tab"
W_BR: Final = W_NS + "br"
W_PAGE_BREAK_BEFORE: Final = W_NS + "pageBreakBefore"
W_LAST_RENDERED_PB: Final = W_NS + "lastRenderedPageBreak"
W_TYPE: Final = W_NS + "type"
W_TXBX_CONTENT: Final = W_NS + "txbxContent"
W_SECT_PR: Final = W_NS + "sectPr"
W_COLS: Final = W_NS + "cols"
W_NUM: Final = W_NS + "num"
W_B: Final = W_NS + "b"
W_I: Final = W_NS + "i"
W_U: Final = W_NS + "u"
W_COLOR: Final = W_NS + "color"
W_SZ: Final = W_NS + "sz"
W_JC: Final = W_NS + "jc"
W_VAL: Final = W_NS + "val"

_DEFAULT_PAGE_SIZE_IN: Final[tuple[float, float]] = (8.5, 11.0)
_HEX_COLOR_RE: Final = re.compile(r"^[0-9a-fA-F]{6}$")
_MIN_HALF_PT: Final = 8
_MAX_HALF_PT: Final = 144
_MAX_XML_DEPTH: Final = 128
_MAX_DOCX_COLUMNS: Final = 64
_ALIGN_MAP: Final[dict[str, str]] = {
    "center": "center",
    "right": "right",
    "both": "justify",
    "justify": "justify",
}

_MC_NS: Final = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_MC_ALT: Final = _MC_NS + "AlternateContent"
_MC_CHOICE: Final = _MC_NS + "Choice"
_MC_FALLBACK: Final = _MC_NS + "Fallback"


def iter_body_blocks(container: BaseOxmlElement) -> Iterator[BaseOxmlElement]:
    """Yield ``w:p`` and ``w:tbl`` elements in document order, unwrapping ``w:sdt``."""
    stack: list[tuple[BaseOxmlElement, int]] = [
        (child, 0) for child in reversed(list(container.iterchildren()))
    ]
    while stack:
        elem, depth = stack.pop()
        tag = elem.tag
        if tag in {W_P, W_TBL}:
            yield elem
        elif tag == W_SDT and depth < _MAX_XML_DEPTH:
            sdt_content = elem.find(W_SDT_CONTENT)
            if sdt_content is not None:
                for sub in reversed(list(sdt_content.iterchildren())):
                    stack.append((sub, depth + 1))


def collect_text(element: BaseOxmlElement, *, include_del: bool = False) -> str:
    """Collect visible text from *element* iteratively, deduping ``mc:AlternateContent``."""
    parts: list[str] = []
    stack: list[tuple[BaseOxmlElement, int]] = [(element, 0)]
    while stack:
        node, depth = stack.pop()
        tag = node.tag
        if tag == _MC_ALT:
            if depth < _MAX_XML_DEPTH:
                choice = node.find(_MC_CHOICE)
                branch = choice if choice is not None else node.find(_MC_FALLBACK)
                if branch is not None:
                    for sub in reversed(list(branch.iterchildren())):
                        stack.append((sub, depth + 1))
            continue
        if tag == W_T or (include_del and tag == W_DEL_TEXT):
            if node.text:
                parts.append(node.text)
            continue
        if tag == W_TAB:
            parts.append("\t")
            continue
        if tag == W_BR:
            parts.append("\n")
            continue
        if depth < _MAX_XML_DEPTH:
            for child in reversed(list(node.iterchildren())):
                stack.append((child, depth + 1))
    return "".join(parts)


def flag_on(rpr: BaseOxmlElement, tag: str) -> bool:
    """Return True when a boolean WordprocessingML flag like ``w:b`` is enabled."""
    child = rpr.find(tag)
    if child is None:
        return False
    val = child.get(W_VAL)
    return val is None or val.lower() not in {"0", "false", "none"}


def extract_run_style(run_elem: BaseOxmlElement) -> dict[str, object]:
    """Extract safe visual run properties (bold, italic, underline, color, size_pt)."""
    rpr = run_elem.find(W_RPR)
    if rpr is None:
        return {}
    style: dict[str, object] = {}
    if flag_on(rpr, W_B):
        style["bold"] = True
    if flag_on(rpr, W_I):
        style["italic"] = True
    if flag_on(rpr, W_U):
        style["underline"] = True
    color_el = rpr.find(W_COLOR)
    if color_el is not None:
        raw_color = color_el.get(W_VAL) or ""
        if _HEX_COLOR_RE.match(raw_color):
            style["color"] = f"#{raw_color.lower()}"
    sz_el = rpr.find(W_SZ)
    if sz_el is not None:
        raw_sz = sz_el.get(W_VAL) or ""
        if raw_sz.isascii() and raw_sz.isdigit():
            half_pt = int(raw_sz)
            if _MIN_HALF_PT <= half_pt <= _MAX_HALF_PT:
                style["size_pt"] = half_pt / 2.0
    return style


def extract_paragraph_align(p_elem: BaseOxmlElement) -> str | None:
    """Return CSS text alignment for a paragraph's ``w:jc`` value, or None for default."""
    ppr = p_elem.find(W_PPR)
    if ppr is None:
        return None
    jc = ppr.find(W_JC)
    if jc is None:
        return None
    return _ALIGN_MAP.get((jc.get(W_VAL) or "").lower())


def paragraph_sect_pr(p_elem: BaseOxmlElement) -> BaseOxmlElement | None:
    """Return the section-ending ``w:pPr/w:sectPr`` element on *p_elem*, if any."""
    ppr = p_elem.find(W_PPR)
    return ppr.find(W_SECT_PR) if ppr is not None else None


def apply_section_columns(
    blocks: list[dict[str, object]], sect_pr: BaseOxmlElement | None
) -> None:
    """Tag *blocks* with ``columns`` when *sect_pr* declares 2 or more columns."""
    if sect_pr is None:
        return
    cols = sect_pr.find(W_COLS)
    if cols is None:
        return
    raw_num = cols.get(W_NUM) or ""
    if raw_num.isascii() and raw_num.isdigit():
        col_count = min(int(raw_num), _MAX_DOCX_COLUMNS)
        if col_count >= 2:
            for block in blocks:
                block["columns"] = col_count


def _append_run(
    runs: list[dict[str, object]],
    kind: str,
    text: str,
    style: dict[str, object] | None = None,
) -> None:
    """Append *text* to *runs*, coalescing adjacent runs with identical kind and style."""
    if not text:
        return
    entry: dict[str, object] = {"type": kind, "text": text}
    if style:
        entry.update(style)
    if runs and {k: v for k, v in runs[-1].items() if k != "text"} == {
        k: v for k, v in entry.items() if k != "text"
    }:
        runs[-1]["text"] = str(runs[-1]["text"]) + text
    else:
        runs.append(entry)


def _collect_run_text_without_txbx(element: BaseOxmlElement) -> str:
    """Collect ``w:t``/``w:tab``/``w:br`` text under *element* iteratively, skipping text boxes."""
    parts: list[str] = []
    stack: list[tuple[BaseOxmlElement, int]] = [(element, 0)]
    while stack:
        node, depth = stack.pop()
        tag = node.tag
        if tag in {W_TXBX_CONTENT, _MC_ALT}:
            continue
        if tag == W_T:
            if node.text:
                parts.append(node.text)
            continue
        if tag == W_TAB:
            parts.append("\t")
            continue
        if tag == W_BR:
            if (node.get(W_TYPE) or "").lower() != "page":
                parts.append("\n")
            continue
        if depth < _MAX_XML_DEPTH:
            for child in reversed(list(node.iterchildren())):
                stack.append((child, depth + 1))
    return "".join(parts)


def extract_paragraph_runs(p_elem: BaseOxmlElement) -> list[dict[str, object]]:
    """Extract ordered ``text``, ``ins``, and ``del`` runs from a ``w:p`` element."""
    runs: list[dict[str, object]] = []
    for child in p_elem.iterchildren():
        tag = child.tag
        if tag == W_INS:
            _append_run(runs, "ins", collect_text(child))
        elif tag == W_DEL:
            _append_run(runs, "del", collect_text(child, include_del=True))
        elif tag not in {W_PPR, _MC_ALT}:
            # Skip anchored drawing text boxes inside runs; they are surfaced
            # separately in ``text_boxes`` so body text is not duplicated.
            text = _collect_run_text_without_txbx(child)
            style = extract_run_style(child) if tag == W_R else None
            _append_run(runs, "text", text, style)
    return runs


def heading_level(style_name: str) -> int | None:
    """Return heading level 1 or 2 for Word title/heading styles, else None."""
    lower = style_name.strip().lower()
    if lower == "title" or lower == "heading 1":
        return 1
    if lower.startswith("heading"):
        return 2
    return None


#: Caps on preview table dimensions and cell text size.
MAX_PREVIEW_TABLE_ROWS = 200
MAX_PREVIEW_TABLE_COLS = 50
MAX_PREVIEW_CELL_CHARS = 4_000


def extract_table_rows(table: Table) -> list[list[str]]:
    """Extract bounded, deduplicated cell text rows from a python-docx *table*."""
    rows: list[list[str]] = []
    for row in table.rows:
        if len(rows) >= MAX_PREVIEW_TABLE_ROWS:
            break
        seen_tc: set[object] = set()
        cells: list[str] = []
        for cell in row.cells:
            if len(cells) >= MAX_PREVIEW_TABLE_COLS:
                break
            if cell._tc in seen_tc:
                continue
            seen_tc.add(cell._tc)
            cell_lines = [p.text.strip() for p in cell.paragraphs if p.text.strip()]
            cell_text = "\n".join(cell_lines)
            if len(cell_text) > MAX_PREVIEW_CELL_CHARS:
                cell_text = cell_text[:MAX_PREVIEW_CELL_CHARS]
            cells.append(cell_text)
        if any(cells):
            rows.append(cells)
    return rows


def _find_txbx_contents(element: BaseOxmlElement) -> list[BaseOxmlElement]:
    """Find every ``w:txbxContent`` iteratively, preferring ``mc:Choice`` over ``mc:Fallback``."""
    found: list[BaseOxmlElement] = []
    stack: list[tuple[str, BaseOxmlElement, int, int]] = [
        ("node", child, 0, 0) for child in reversed(list(element.iterchildren()))
    ]
    while stack:
        kind, elem, depth, mark = stack.pop()
        if kind == "fallback_if_empty":
            if len(found) == mark:
                for sub in reversed(list(elem.iterchildren())):
                    stack.append(("node", sub, depth, 0))
            continue
        tag = elem.tag
        if tag == W_TXBX_CONTENT:
            found.append(elem)
            continue
        if depth >= _MAX_XML_DEPTH:
            continue
        if tag == _MC_ALT:
            choice = elem.find(_MC_CHOICE)
            fallback = elem.find(_MC_FALLBACK)
            if choice is not None:
                if fallback is not None:
                    stack.append(("fallback_if_empty", fallback, depth + 1, len(found)))
                for sub in reversed(list(choice.iterchildren())):
                    stack.append(("node", sub, depth + 1, 0))
            elif fallback is not None:
                for sub in reversed(list(fallback.iterchildren())):
                    stack.append(("node", sub, depth + 1, 0))
        else:
            for sub in reversed(list(elem.iterchildren())):
                stack.append(("node", sub, depth + 1, 0))
    return found


def extract_text_boxes(body: BaseOxmlElement) -> list[str]:
    """Extract deduplicated non-empty text box contents from *body*."""
    boxes: list[str] = []
    seen: set[str] = set()
    for txbx in _find_txbx_contents(body):
        lines: list[str] = []
        for child in txbx.iterchildren():
            if child.tag == W_P:
                text = collect_text(child).strip()
                if text:
                    lines.append(text)
        joined = "\n".join(lines)
        if joined and joined not in seen:
            seen.add(joined)
            boxes.append(joined)
    return boxes


def _header_footer_part_text(part: object) -> str:
    """Extract non-empty paragraph and table text from one header/footer part."""
    lines: list[str] = []
    for p in getattr(part, "paragraphs", ()):
        text = p.text.strip()
        if text:
            lines.append(text)
    for table in getattr(part, "tables", ()):
        for row in extract_table_rows(table):
            lines.append(" | ".join(cell for cell in row if cell))
    return "\n".join(lines)


def extract_headers_footers(document: DocxDocument) -> tuple[list[str], list[str]]:
    """Extract deduplicated non-empty header and footer text blocks across sections.

    Includes ``first_page_*`` parts when ``different_first_page_header_footer``
    is enabled, ``even_page_*`` parts when ``odd_and_even_pages_header_footer``
    is enabled, and tables inside headers/footers.
    """
    headers: list[str] = []
    footers: list[str] = []
    even_enabled = bool(document.settings.odd_and_even_pages_header_footer)
    for section in document.sections:
        header_parts = [section.header]
        footer_parts = [section.footer]
        if section.different_first_page_header_footer:
            header_parts.append(section.first_page_header)
            footer_parts.append(section.first_page_footer)
        if even_enabled:
            header_parts.append(section.even_page_header)
            footer_parts.append(section.even_page_footer)
        for parts, target in ((header_parts, headers), (footer_parts, footers)):
            for part in parts:
                if part.is_linked_to_previous:
                    continue
                joined = _header_footer_part_text(part)
                if joined and joined not in target:
                    target.append(joined)
    return headers, footers


def paragraph_page_breaks(p_elem: BaseOxmlElement) -> tuple[bool, bool]:
    """Return ``(break_before, break_after)`` page-break flags for a ``w:p`` element."""
    ppr = p_elem.find(W_PPR)
    break_before = ppr is not None and flag_on(ppr, W_PAGE_BREAK_BEFORE)
    break_after = False
    seen_text = False
    stack: list[tuple[BaseOxmlElement, int]] = [
        (child, 0) for child in reversed(list(p_elem.iterchildren()))
    ]
    while stack:
        node, depth = stack.pop()
        tag = node.tag
        if tag in {W_PPR, W_TXBX_CONTENT, _MC_ALT}:
            continue
        if tag == W_T and (node.text or "").strip():
            seen_text = True
            continue
        if tag == W_LAST_RENDERED_PB or (
            tag == W_BR and (node.get(W_TYPE) or "").lower() == "page"
        ):
            if seen_text:
                break_after = True
            else:
                break_before = True
            continue
        if depth < _MAX_XML_DEPTH:
            for child in reversed(list(node.iterchildren())):
                stack.append((child, depth + 1))
    return break_before, break_after


def extract_page_size_in(document: DocxDocument) -> list[float]:
    """Return ``[width_in, height_in]`` for section 0, defaulting to US Letter."""
    if not document.sections:
        return list(_DEFAULT_PAGE_SIZE_IN)
    sec = document.sections[0]
    if sec.page_width is not None and sec.page_height is not None:
        return [
            round(float(sec.page_width.inches), 2),
            round(float(sec.page_height.inches), 2),
        ]
    return list(_DEFAULT_PAGE_SIZE_IN)
