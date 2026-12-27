"""The injected I/O boundary around `python-docx`.

Split out of `rm_seams` when it crossed the repo-wide 500-line cap, along the only seam that was ever really there: one half wraps
`pdfminer.six` and the other wraps `python-docx`, and they share nothing but
the contract they both keep.

**That contract, restated because it is what makes this module worth
isolating:** no library object crosses out of here. Everything returned is a
plain `dict`/`list`/`str`/`int`/`float`, so `rm_ingest` can be tested against
a hand-built dict and a same-language browser port stays possible.

`rm_seams` re-exports `read_docx`, because the seam is injected wholesale --
callers pass `seams=rm_seams` and reach for `seams.read_docx` -- so the split
must not change what that object offers.
"""

from __future__ import annotations

from pathlib import Path

import docx
import docx.document
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.types import ProvidesStoryPart


#: The element a text box's content lives in, and the compatibility wrapper
#: Word puts around every modern box. Clark notation rather than python-docx's
#: `xpath` helper, whose namespace map knows neither `mc` nor `wps` nor `v`.
_WORDPROCESSING_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TXBX_CONTENT = _WORDPROCESSING_NS + "txbxContent"
_PARAGRAPH = _WORDPROCESSING_NS + "p"
_SDT_CONTENT = _WORDPROCESSING_NS + "sdtContent"
_COMPAT_NS = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ALTERNATE_CONTENT = _COMPAT_NS + "AlternateContent"
_CHOICE = _COMPAT_NS + "Choice"
_FALLBACK = _COMPAT_NS + "Fallback"
_WP_NS = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_WP_ANCHOR = _WP_NS + "anchor"
_DRAWING_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_A_BLIP = _DRAWING_NS + "blip"


def _body_paragraphs(
    container: BaseOxmlElement, parent: ProvidesStoryPart
) -> list[Paragraph]:
    """Every paragraph under `container`, in DOCUMENT order, tables included.

    `document.paragraphs` is body-level only -- python-docx does not count a
    paragraph inside a table cell as one of the document's paragraphs -- so
    reading that property drops every word a résumé lays out in a table. On
    this project's own `table_layout.docx` that was the entire skills list,
    and the loss was silent: `match` reports an unmentioned requirement as a
    GAP, so a résumé listing its skills in a grid was told it lacked them.

    The XML body holds paragraphs (`w:p`) and tables (`w:tbl`) as siblings in
    reading order, so walking it recovers position as well as content -- a
    skills table belongs BETWEEN its heading and what follows, and text
    appended at the end would land in the wrong section span.

    Cells are read row-major, which is the order a parser walking the file
    gets. For a full-page layout table that is interleaved, and deliberately
    so: it is what happens to the document, and `layout_tables` already warns
    that cell order is not reading order. Recursion carries this into nested
    tables, which word-processor templates use routinely.

    **A text box's paragraphs follow the paragraph that anchors it**, on the
    same terms. A box is under neither `w:p` nor `w:tbl` -- Word nests it in
    the anchoring RUN -- so before this the contact block or skills list a
    resume keeps in one vanished the same way table cells once did, and with
    the same cost: measured on `text_boxes.docx`, `match` reported three
    listed skills as gaps and `contact_block_complete` reported a present
    contact block missing. The anchor is where a reader that reaches the
    box at all reaches it, and it is not where the box is drawn -- a sidebar
    anchored in the first paragraph lands at the top of the flow -- which is
    the caveat `text_boxes` carries, as `layout_tables` carries the one about
    cells. The blank anchor paragraph itself stays: it is a paragraph, and
    the walk reports what the file holds. `_anchored_text_boxes` is what
    keeps a modern box from arriving twice.
    """
    found: list[Paragraph] = []
    for child in container.iterchildren():
        tag = str(child.tag).rsplit("}", 1)[-1]
        if tag == "p":
            found.append(Paragraph(child, parent))
            for box in _anchored_text_boxes(child):
                found.extend(_body_paragraphs(box, parent))
        elif tag == "tbl":
            table = Table(child, parent)
            seen_cells: set[object] = set()
            for row in table.rows:
                for cell in row.cells:
                    tc = cell._tc
                    if tc in seen_cells:
                        continue
                    seen_cells.add(tc)
                    found.extend(_body_paragraphs(cell._element, cell))
        elif tag == "sdt":
            sdt_content = child.find(_SDT_CONTENT)
            if sdt_content is not None:
                found.extend(_body_paragraphs(sdt_content, parent))
    return found


def _anchored_text_boxes(element: BaseOxmlElement) -> list[BaseOxmlElement]:
    """Every text box anchored under `element`, ONE element per box, in anchor order.

    Returns the `w:txbxContent` elements, which hold the box's paragraphs the
    way the body holds the document's. The walk stops at each one it finds
    rather than descending, so a box nested inside another box is that box's
    content here and its own box only when its container is walked in turn.

    **An `mc:AlternateContent` is one box, not two.** Word wraps every modern
    text box in one, with a `mc:Choice` holding the DrawingML form
    (`w:drawing//wps:txbx`) and a `mc:Fallback` holding a VML copy
    (`w:pict//v:textbox`) of the SAME content, so a reader that walks the
    whole tree for `w:txbxContent` counts each such box twice -- proven by
    `tests/test_docx_text_boxes.py`, whose first test over-counted exactly
    that way against the naive walk. The Choice is read where it holds a
    box; the Fallback only where the Choice holds none, since a Fallback
    exists to be read by a consumer that cannot read the Choice. A bare
    legacy `w:pict` with no wrapper -- Word 2003-2007's form, and what some
    converters still write -- is reached by the ordinary descent and counted
    once like anything else.
    """
    found: list[BaseOxmlElement] = []
    for child in element.iterchildren():
        tag = child.tag
        if tag == _TXBX_CONTENT:
            found.append(child)
        elif tag == _ALTERNATE_CONTENT:
            choice = child.find(_CHOICE)
            boxes = _anchored_text_boxes(choice) if choice is not None else []
            fallback = child.find(_FALLBACK)
            if not boxes and fallback is not None:
                boxes = _anchored_text_boxes(fallback)
            found.extend(boxes)
        else:
            found.extend(_anchored_text_boxes(child))
    return found


def _text_boxes(container: BaseOxmlElement) -> list[BaseOxmlElement]:
    """Every text box under `container`, in anchor order, wherever its anchor sits.

    A box is anchored in a paragraph, and that paragraph can sit in a table
    cell, a content control or another box, so this descends through
    everything that is not a paragraph and asks each paragraph what it
    anchors. A box found inside a box is listed right after its container,
    which is walked as soon as it is found -- the same in-place rule
    `_body_paragraphs` applies to a nested table.
    """
    found: list[BaseOxmlElement] = []
    for child in container.iterchildren():
        if child.tag == _PARAGRAPH:
            for box in _anchored_text_boxes(child):
                found.append(box)
                found.extend(_text_boxes(box))
        else:
            found.extend(_text_boxes(child))
    return found


def _paragraph_italic(paragraph: object) -> bool | None:
    """Whether EVERY text-bearing run in `paragraph` is italic.

    All-or-nothing on purpose. A line with one italicized word -- a company
    name, a publication title -- is not "an italic line", and treating it as
    one would make a role line look structurally different from its
    neighbors for a reason that says nothing about structure.

    `run.italic` is python-docx's tri-state: `True`, `False`, or `None`
    meaning "inherit from the style". `None` is read as not-italic here
    rather than resolved up the style chain, which is the conservative
    direction: it can only fail to notice a distinction, never invent one.

    Returns `None` for a paragraph with no text at all, so an empty line
    contributes no signature rather than a false `False`.
    """
    runs = [run for run in getattr(paragraph, "runs", []) if run.text.strip()]
    if not runs:
        return None
    return all(run.italic is True for run in runs)


def _is_list_paragraph(paragraph: object) -> bool:
    """Whether `paragraph` is a Word list item, by either route Word uses.

    Word keeps a bullet in the paragraph's NUMBERING, never in its text, so
    this is the only signal that a line was a bullet -- `paragraph.text`
    returns the sentence alone.

    Two routes, because neither alone is complete. Direct numbering (`numPr`
    on the paragraph) is what Word writes when it applies its "List
    Paragraph" style, which is the common case in real documents. A
    list-flavored STYLE with no direct numbering is what python-docx writes
    for `style="List Bullet"`, and what a template-driven document has when
    the numbering lives on the style definition instead -- verified by
    building both and inspecting them.

    `_p.pPr` is python-docx private API: the library exposes no public
    accessor for numbering, and this attribute has been stable across its
    releases. `pPr` is `None` for a paragraph carrying no properties at all,
    which is why it is checked before `numPr`.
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
    for child in element.iterchildren():
        tag = child.tag
        if tag == _ALTERNATE_CONTENT:
            choice = child.find(_CHOICE)
            branch = choice if choice is not None else child.find(_FALLBACK)
            if branch is not None:
                count += _floating_image_count(branch)
        elif tag == _WP_ANCHOR:
            if any(desc.tag == _A_BLIP for desc in child.iter()):
                count += 1
        else:
            count += _floating_image_count(child)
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
    document = docx.Document(str(path))
    # Resolved ONCE per document, not per paragraph: it is a property of
    # the styles part, and every body paragraph falls through to it.
    default_pt = _doc_default_pt(document)
    paragraphs = [
        {
            # `paragraph.style` can be `None` per python-docx's own type (a
            # document missing its default "Normal" style entirely), but no
            # document opened through python-docx's own API -- including an
            # explicit `paragraph.style = None`, which re-resolves to the
            # default style rather than clearing it -- has been found to
            # produce that (checked by hand).
            "text": paragraph.text,
            "style": paragraph.style.name
            if paragraph.style is not None
            else None,  # pragma: no cover - unreachable via python-docx's own API
            "is_list_item": _is_list_paragraph(paragraph),
            "italic": _paragraph_italic(paragraph),
            "effective_pt": _effective_pt(paragraph, default_pt),
        }
        for paragraph in _body_paragraphs(document.element.body, document)
    ]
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
    }
