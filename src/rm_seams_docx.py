"""The injected I/O boundary around `python-docx`.

Kept separate from `rm_seams` along the library boundary: `rm_seams` wraps
`pdfminer.six` and this module wraps `python-docx`, sharing only the contract
they both keep.

**That contract, restated because it is what makes this module worth
isolating:** no library object crosses out of here. Everything returned is a
plain `dict`/`list`/`str`/`int`/`float`, so `rm_ingest` can be tested against
a hand-built dict and a same-language browser port stays possible.

`rm_seams` re-exports `read_docx`, because the seam is injected wholesale --
callers pass `seams=rm_seams` and reach for `seams.read_docx`.
"""

from __future__ import annotations

from pathlib import Path

import docx
import docx.document
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.types import ProvidesStoryPart

from .rm_seams_docx_extras import read_docx_smartart_and_notes


#: The element a text box's content lives in, and the compatibility wrapper
#: Word puts around every modern box. Clark notation rather than python-docx's
#: `xpath` helper, whose namespace map knows neither `mc` nor `wps` nor `v`.
_WORDPROCESSING_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TXBX_CONTENT = _WORDPROCESSING_NS + "txbxContent"
_PARAGRAPH = _WORDPROCESSING_NS + "p"
_SDT_CONTENT = _WORDPROCESSING_NS + "sdtContent"
_SECT_PR = _WORDPROCESSING_NS + "sectPr"
_PPR_CHANGE = _WORDPROCESSING_NS + "pPrChange"
_COLS = _WORDPROCESSING_NS + "cols"
_NUM = _WORDPROCESSING_NS + "num"
_COMPAT_NS = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ALTERNATE_CONTENT = _COMPAT_NS + "AlternateContent"
_CHOICE = _COMPAT_NS + "Choice"
_FALLBACK = _COMPAT_NS + "Fallback"
_WP_NS = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_WP_ANCHOR = _WP_NS + "anchor"
_DRAWING_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_A_BLIP = _DRAWING_NS + "blip"

#: Maximum XML nesting depth walked iteratively in DOCX body/drawing trees.
_MAX_XML_DEPTH = 128
#: Sanity cap on declared Word section column count (`w:cols/@w:num`).
_MAX_DOCX_COLUMNS = 64
#: Caps on DOCX table rows, unique table cells, and total extracted characters.
MAX_DOCX_TABLE_ROWS = 10_000
MAX_DOCX_TABLE_CELLS = 50_000
MAX_DOCX_TEXT_CHARS = 5_000_000


def _body_paragraphs(
    container: BaseOxmlElement, parent: ProvidesStoryPart
) -> list[Paragraph]:
    """Every paragraph under `container`, in DOCUMENT order, tables included.

    Iteratively walks `w:p`, `w:tbl`, `w:sdt`, and anchored text boxes up to
    `_MAX_XML_DEPTH` so deeply nested tables or content controls cannot hit
    Python's recursion limit.
    """
    found: list[Paragraph] = []
    total_table_rows = 0
    total_table_cells = 0
    # Stack entries are `(child_element, story_parent, depth)` pushed in reverse
    # order so popping yields strict document order.
    stack: list[tuple[BaseOxmlElement, ProvidesStoryPart, int]] = [
        (child, parent, 0) for child in reversed(list(container.iterchildren()))
    ]
    while stack:
        child, cur_parent, depth = stack.pop()
        tag = str(child.tag).rsplit("}", 1)[-1]
        if tag == "p":
            found.append(Paragraph(child, cur_parent))
            if depth < _MAX_XML_DEPTH:
                for box in reversed(_anchored_text_boxes(child)):
                    for box_child in reversed(list(box.iterchildren())):
                        stack.append((box_child, cur_parent, depth + 1))
        elif tag == "tbl":
            if depth >= _MAX_XML_DEPTH:
                continue
            table = Table(child, cur_parent)
            seen_cells: set[object] = set()
            cell_frames: list[tuple[BaseOxmlElement, ProvidesStoryPart, int]] = []
            for row in table.rows:
                total_table_rows += 1
                if total_table_rows > MAX_DOCX_TABLE_ROWS:
                    raise ValueError(
                        f"DOCX table rows exceed the {MAX_DOCX_TABLE_ROWS:,}-row cap"
                    )
                for cell in row.cells:
                    tc = cell._tc
                    if tc in seen_cells:
                        continue
                    seen_cells.add(tc)
                    total_table_cells += 1
                    if total_table_cells > MAX_DOCX_TABLE_CELLS:
                        raise ValueError(
                            f"DOCX table cells exceed the {MAX_DOCX_TABLE_CELLS:,}-cell cap"
                        )
                    for cell_child in cell._element.iterchildren():
                        cell_frames.append((cell_child, cell, depth + 1))
            for frame in reversed(cell_frames):
                stack.append(frame)
        elif tag == "sdt":
            if depth >= _MAX_XML_DEPTH:
                continue
            sdt_content = child.find(_SDT_CONTENT)
            if sdt_content is not None:
                for sdt_child in reversed(list(sdt_content.iterchildren())):
                    stack.append((sdt_child, cur_parent, depth + 1))
    return found


def _anchored_text_boxes(element: BaseOxmlElement) -> list[BaseOxmlElement]:
    """Every text box anchored under `element`, ONE element per box, in anchor order.

    Iteratively walks descendants up to `_MAX_XML_DEPTH`, deduplicating
    `mc:AlternateContent` by preferring `mc:Choice` over `mc:Fallback`.
    """
    found: list[BaseOxmlElement] = []
    # Each stack item is either `("node", elem, depth)` or
    # `("fallback_if_empty", fallback_elem, depth, count_before_choice)`.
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
        if tag == _TXBX_CONTENT:
            found.append(elem)
            continue
        if depth >= _MAX_XML_DEPTH:
            continue
        if tag == _ALTERNATE_CONTENT:
            choice = elem.find(_CHOICE)
            fallback = elem.find(_FALLBACK)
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


def _text_boxes(container: BaseOxmlElement) -> list[BaseOxmlElement]:
    """Every text box under `container`, in anchor order, wherever its anchor sits."""
    found: list[BaseOxmlElement] = []
    # Stack items: `(kind, elem, depth, count_before)` mirroring `_anchored_text_boxes`.
    stack: list[tuple[str, BaseOxmlElement, int, int]] = [
        ("node", child, 0, 0) for child in reversed(list(container.iterchildren()))
    ]
    while stack:
        kind, child, depth, count_before = stack.pop()
        if kind == "fallback_if_empty":
            if len(found) == count_before:
                for sub in reversed(list(child.iterchildren())):
                    stack.append(("node", sub, depth, 0))
            continue
        if kind == "box":
            found.append(child)
            if depth < _MAX_XML_DEPTH:
                for sub in reversed(list(child.iterchildren())):
                    stack.append(("node", sub, depth + 1, 0))
            continue
        if child.tag == _PARAGRAPH:
            for box in reversed(_anchored_text_boxes(child)):
                stack.append(("box", box, depth, 0))
        elif child.tag == _ALTERNATE_CONTENT:
            if depth < _MAX_XML_DEPTH:
                choice = child.find(_CHOICE)
                fallback = child.find(_FALLBACK)
                if choice is not None:
                    if fallback is not None:
                        stack.append(
                            ("fallback_if_empty", fallback, depth + 1, len(found))
                        )
                    for sub in reversed(list(choice.iterchildren())):
                        stack.append(("node", sub, depth + 1, 0))
                elif fallback is not None:
                    for sub in reversed(list(fallback.iterchildren())):
                        stack.append(("node", sub, depth + 1, 0))
        elif depth < _MAX_XML_DEPTH:
            for sub in reversed(list(child.iterchildren())):
                stack.append(("node", sub, depth + 1, 0))
    return found


def _paragraph_italic(paragraph: object) -> bool | None:
    """Whether EVERY text-bearing run in `paragraph` is italic, or `None` if empty.

    All-or-nothing so a single italicized company/title does not mark a whole
    line. `run.italic is None` (inherited) is treated conservatively as not
    italic rather than walking the style chain.
    """
    runs = [run for run in getattr(paragraph, "runs", []) if run.text.strip()]
    if not runs:
        return None
    return all(run.italic is True for run in runs)


def _is_list_paragraph(paragraph: object) -> bool:
    """Whether `paragraph` is a Word list item via direct `numPr` or a list style.

    Checks both `_p.pPr.numPr` (Word's "List Paragraph" direct numbering) and
    list-flavored style names (e.g. `style="List Bullet"`).
    """
    properties = paragraph._p.pPr  # type: ignore[attr-defined]
    if properties is not None and properties.numPr is not None:
        return True
    style = paragraph.style  # type: ignore[attr-defined]
    name = style.name if style is not None else None
    return bool(name) and str(name).casefold().startswith("list")


def _doc_default_pt(document: object) -> float | None:
    """The document's default body size in points, from `docDefaults` in styles.xml.

    Required, not a nicety. python-docx resolves neither `run.font.size` nor
    `style.font.size` for an ordinary body paragraph -- both come back `None`
    on every fixture in this suite -- so without this the ONLY measurable
    sizes in a styled document are its headings, and "the most common
    measured size" would resolve to the heading size itself. Every heading
    would then read as ordinary body text and nothing would be detected.

    `w:sz` is in HALF-points, hence the halving. Returns `None` when the part
    declares no default, which leaves the caller to fall back to whatever the
    runs and styles do provide.
    """
    styles = getattr(document, "styles", None)
    element = getattr(styles, "element", None)
    xpath = getattr(element, "xpath", None)
    if xpath is None:  # pragma: no cover - python-docx always provides one
        return None
    values = xpath(".//w:docDefaults//w:rPr/w:sz/@w:val")
    if not values:
        return None
    try:
        return float(values[0]) / 2.0
    # Parenthesized deliberately: the unparenthesized form (PEP 758) is 3.14-only
    # syntax, and this package must import under the Python its browser runtime
    # ships -- see this project's `requires-python` and pyproject's floor comment.
    except (TypeError, ValueError):  # pragma: no cover - w:val is always numeric
        return None


def _effective_pt(paragraph: object, default_pt: float | None) -> float | None:
    """One paragraph's effective font size, resolving run -> style -> document default.

    All three levels are needed and each is exercised by a shipped fixture:
    the sample poles carry DIRECT run sizes, `styled_headings.docx` carries
    its heading size on the named style with every run `None`, and body text
    in both carries neither and falls through to `docDefaults`.

    Where several runs disagree, the LARGEST wins: a heading whose trailing
    punctuation was typed at body size is still a heading, and taking the
    smallest (or the first) would lose it.
    """
    runs = getattr(paragraph, "runs", ())
    sizes = [
        run.font.size.pt
        for run in runs
        if getattr(run, "font", None) is not None and run.font.size is not None
    ]
    if sizes:
        return float(max(sizes))
    style = getattr(paragraph, "style", None)
    font = getattr(style, "font", None) if style is not None else None
    if font is not None and font.size is not None:
        return float(font.size.pt)
    return default_pt


def _floating_image_count(element: BaseOxmlElement) -> int:
    """Count `wp:anchor` floating images under *element*, deduping `mc:AlternateContent`."""
    count = 0
    stack: list[tuple[BaseOxmlElement, int]] = [
        (child, 0) for child in reversed(list(element.iterchildren()))
    ]
    while stack:
        child, depth = stack.pop()
        tag = child.tag
        if tag == _WP_ANCHOR:
            if any(desc.tag == _A_BLIP for desc in child.iter()):
                count += 1
            continue
        if depth >= _MAX_XML_DEPTH:
            continue
        if tag == _ALTERNATE_CONTENT:
            choice = child.find(_CHOICE)
            branch = choice if choice is not None else child.find(_FALLBACK)
            if branch is not None:
                for sub in reversed(list(branch.iterchildren())):
                    stack.append((sub, depth + 1))
        else:
            for sub in reversed(list(child.iterchildren())):
                stack.append((sub, depth + 1))
    return count


def _header_footer_text(document: docx.document.Document) -> str:
    """Every active section's header and footer text (paragraphs and tables), newline-joined.

    Includes `first_page_*` parts when `different_first_page_header_footer` is
    enabled and `even_page_*` parts when `odd_and_even_pages_header_footer` is
    enabled. Walks `_body_paragraphs` so tables inside headers/footers are read.
    """
    lines: list[str] = []
    even_enabled = bool(document.settings.odd_and_even_pages_header_footer)
    for section in document.sections:
        parts = [section.header, section.footer]
        if section.different_first_page_header_footer:
            parts.extend((section.first_page_header, section.first_page_footer))
        if even_enabled:
            parts.extend((section.even_page_header, section.even_page_footer))
        for part in parts:
            if part.is_linked_to_previous:
                continue
            lines.extend(p.text for p in _body_paragraphs(part._element, part))
    return "\n".join(lines)


def _docx_page_size_in(section: object) -> tuple[float, float] | None:
    """The section's declared page size in inches, or None if it declares none.

    `page_width`/`page_height` can genuinely be `None` -- the same way the
    margins above can -- for a document that never set them, so this reports
    "not declared" rather than substituting a Letter-sized guess.
    """
    width = getattr(section, "page_width", None)
    height = getattr(section, "page_height", None)
    if width is None or height is None:
        return None
    return (float(width.inches), float(height.inches))


def _max_docx_columns(document: docx.document.Document) -> int:
    """Maximum declared column count across active `w:sectPr/w:cols` elements.

    Skips `w:pPrChange` revision history and `mc:Fallback` subtrees, and caps
    parsed values at `_MAX_DOCX_COLUMNS`.
    """
    max_cols = 1
    stack: list[tuple[BaseOxmlElement, int]] = [(document.element.body, 0)]
    while stack:
        elem, depth = stack.pop()
        tag = elem.tag
        if tag in (_PPR_CHANGE, _FALLBACK):
            continue
        if tag == _SECT_PR:
            cols = elem.find(_COLS)
            raw_num = cols.get(_NUM) if cols is not None else None
            if raw_num is not None and raw_num.isascii() and raw_num.isdigit():
                num = min(int(raw_num), _MAX_DOCX_COLUMNS)
                if num > max_cols:
                    max_cols = num
            continue
        if depth < _MAX_XML_DEPTH:
            for child in reversed(list(elem.iterchildren())):
                stack.append((child, depth + 1))
    return max_cols


def read_docx(path: Path) -> dict[str, object]:
    """Read `path` as a DOCX, returning paragraphs, tables, margins and images as plain data.

    Thin wrapper over `python-docx` -- no analysis. `margins_in` reads only the
    FIRST section: every fixture here, and the overwhelming majority of real
    resumes, has exactly one section, and a single section is what
    `docx.Document()` itself defaults to. A margin can genuinely come back
    `None` (an explicit `section.top_margin = None` un-sets it -- proven in
    `tests/test_seams.py`), and such an edge is **omitted from the mapping**
    rather than coalesced to a number.

    **That omission is the whole point, and it was once a `0.0`.** A DOCX
    written by macOS `textutil` carries a `<w:sectPr>` with no `<w:pgMar>`
    inside it at all, so all four margins read `None`; coalescing them to
    `0.0` made the four `narrow_margin_*` checks compare 0.0 against the
    1.0in convention and report four violations of a document that declares
    no margins whatsoever. Omitting the edge instead routes it to
    `rm_ats.margin_findings`' existing `edge not in typo.margins_in` branch,
    which reports `NOT_MEASURED` -- the same answer, for the same reason,
    that `rm_margins.page_margins_in` already gives a PDF page that drew no
    text ("reporting the full page size as one would be an invented
    measurement"). A DECLARED `0.0` remains a real violation; only an ABSENT
    value is unmeasurable, and `tests/test_docx_undeclared_margins.py` pins
    that the two do not collapse back together.
    """
    from .rm_ingest import (
        open_guarded_zip,
    )  # lazy import avoids rm_ingest <-> rm_seams cycle

    with open_guarded_zip(path) as stream:
        document = docx.Document(stream)
        stream.seek(0)
        smartart_and_notes = read_docx_smartart_and_notes(path, stream=stream)
    default_pt = _doc_default_pt(document)
    paragraphs: list[dict[str, object]] = []
    extracted_chars = 0
    for paragraph in _body_paragraphs(document.element.body, document):
        text = paragraph.text
        extracted_chars += len(text)
        if extracted_chars > MAX_DOCX_TEXT_CHARS:
            raise ValueError(
                f"DOCX extracted text exceeds the {MAX_DOCX_TEXT_CHARS:,}-character cap"
            )
        paragraphs.append(
            {
                "text": text,
                "style": paragraph.style.name
                if paragraph.style is not None
                else None,  # pragma: no cover - unreachable via python-docx's own API
                "is_list_item": _is_list_paragraph(paragraph),
                "italic": _paragraph_italic(paragraph),
                "effective_pt": _effective_pt(paragraph, default_pt),
            }
        )
    section = document.sections[0]
    declared_margins = {
        "top": section.top_margin,
        "bottom": section.bottom_margin,
        "left": section.left_margin,
        "right": section.right_margin,
    }
    margins_in = {
        edge: length.inches
        for edge, length in declared_margins.items()
        if length is not None
    }
    return {
        "paragraphs": paragraphs,
        # One entry per floating text box, in anchor order, holding the
        # box's paragraph text newline-joined -- the same words the walk
        # above already placed in `paragraphs`, listed again here so
        # `text_boxes` can count them and say how many words sit outside
        # the flow. A box nested inside another box is its own entry AND
        # part of its container's text, so its words count twice; nesting
        # is rare enough in a resume that the simpler rule wins.
        "text_boxes": [
            "\n".join(p.text for p in _body_paragraphs(box, document))
            for box in _text_boxes(document.element.body)
        ],
        "table_count": len(document.tables),
        "margins_in": margins_in,
        "inline_image_count": len(document.inline_shapes)
        + _floating_image_count(document.element.body),
        # Every section's header and footer text, joined. A DOCX records
        # these as real parts, so unlike a page COUNT they need no layout to
        # read -- and a resume with its contact details up here is the exact
        # hazard `contact_in_header_footer` exists for, which Word users hit
        # constantly. Read across ALL sections rather than the first: margins
        # above take section one by documented convention, but a header is
        # content, and missing one because it lives in a later section would
        # be a false clean bill of health.
        "header_footer_text": _header_footer_text(document),
        # Declared on the section itself, so this is the document's own
        # answer rather than a renderer's cached guess -- the distinction
        # that makes it readable when `page_count` is not.
        "page_size_in": _docx_page_size_in(section),
        "column_count": _max_docx_columns(document),
        "smartart_and_notes": smartart_and_notes,
    }
