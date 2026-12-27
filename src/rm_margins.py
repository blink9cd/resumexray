"""Page margins, the row that sets each one, and page size -- in inches.

Split out of `rm_geometry` when the word-space rule pushed it past the
repo-wide 500-line cap, along the seam that was
already there: everything here converts page geometry to INCHES and asks
which edge of which row sits closest to the page box, while `rm_geometry`
keeps the row, box, gutter and run mechanics this module reads through.
The contract is the same as its parent's: measurements only, no threshold
and no verdict -- `rm_ats.margin_findings` owns the convention a margin is
compared against.

Input is the seam's plain `TypedDict` data, as everywhere in the
measurement layer; nothing here sees a `pdfminer` object.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from .rm_geometry import occupied_blocks, row_text, text_rows
from .rm_seams import PdfChar, PdfPage

_POINTS_PER_INCH = 72.0


def _bbox_margins(
    bbox: tuple[float, float, float, float], width: float, height: float
) -> dict[str, float]:
    """The four edge gaps, in inches, for one bounding box on a `width` x `height` page.

    The arithmetic `page_margins_in` applies to a whole page's union bbox,
    factored out so `tightest_margins_with_attribution_in` can apply the
    IDENTICAL conversion to one row's bbox at a time -- sharing this rather
    than hand-copying the four lines is what guarantees the two functions
    can never compute a margin differently for the same box.
    """
    x0, y0, x1, y1 = bbox
    return {
        "top": (height - y1) / _POINTS_PER_INCH,
        "bottom": y0 / _POINTS_PER_INCH,
        "left": x0 / _POINTS_PER_INCH,
        "right": (width - x1) / _POINTS_PER_INCH,
    }


def ink_bbox(chars: Sequence[PdfChar]) -> tuple[float, float, float, float]:
    """The `(x0, y0, x1, y1)` union of where `chars`' INK stops, for a margin.

    `rm_geometry.char_bbox` unions the em boxes, whose tops overshoot the
    ink by about a ninth of an em (`PdfChar.cap_y1`): a document set at a
    one-inch margin read as 0.98in on every producer measured. The top edge
    here is the highest CAP LINE instead; the other three are the em box's,
    because its bottom is the descender line and its sides the advance box,
    which are where the ink stops. `tests/test_top_margin_cap_height.py`
    holds the measurement.
    """
    return (
        min(char["x0"] for char in chars),
        min(char["y0"] for char in chars),
        max(char["x1"] for char in chars),
        max(char["cap_y1"] for char in chars),
    )


def page_margins_in(page: PdfPage) -> dict[str, float]:
    """The gap in inches between the page box and the union of its text's ink.

    EMPTY -- rather than four numbers -- when the page drew no text at all: an
    image-only page has no margins, and reporting the full page size as one
    would be an invented measurement. Empty rather than None because the two
    are indistinguishable to every caller (an empty mapping contributes
    nothing either way), and a distinction nothing can observe is one no test
    can pin: a mutation swapping None for {} left the whole suite green.
    """
    if not page["chars"]:
        return {}
    return _bbox_margins(ink_bbox(page["chars"]), page["width"], page["height"])


def tightest_margins_in(pages: Sequence[PdfPage]) -> dict[str, float]:
    """The narrowest margin per edge across every page that drew text.

    The narrowest rather than the first page's: a threshold check wants the
    worst case in the document, and a resume whose second page runs into the
    edge is exactly what a first-page-only reading would miss.
    """
    tightest: dict[str, float] = {}
    for page in pages:
        for edge, inches in page_margins_in(page).items():
            tightest[edge] = min(tightest.get(edge, inches), inches)
    return tightest


class MarginAttribution(NamedTuple):
    """One edge's tightest measured margin, and the page/row(s) that produced it.

    `inches` is the same number `tightest_margins_in` reports for the edge
    (see `tightest_margins_with_attribution_in`'s own docstring for why the
    two can never disagree). `page` is 1-indexed, matching `AtsFinding.
    page`'s own convention. `row_text` is the RAW reconstructed text of the
    FIRST row to reach the extreme, sliced to just the occupied BLOCK
    (`occupied_blocks`) containing the character that actually set it --
    never the whole row -- so a caller never has to collapse whitespace or
    cap length here; that is a report concern (`row_text`, this module;
    `rm_offenders.quote_line` is where a caller does it).

    `tied_rows` counts how many rows across the WHOLE document reach this
    EXACT SAME inches value: 1 for a genuine unique culprit (the ordinary
    case -- one long line, or a right-aligned element, overhanging one
    edge), and MORE THAN 1 for a mass tie -- flush-left or flush-top body
    text, where every line starts at the identical coordinate, so no single
    named row is "the" cause and trimming it alone fixes nothing. A caller
    must read this before a message claims a unique
    culprit: `rm_typography_catalog.margin_row_note` is where that branch
    lives for the margin check.

    **Why `row_text` is a BLOCK, not the whole row.**
    `text_rows` groups characters by y-proximity alone, so one "row" can
    legitimately span more than one column of a multi-column layout at the
    same visual height. Reconstructing the WHOLE row's text would then
    concatenate two columns with no separator -- found on `tests/fixtures/
    two_column_resume.pdf`, where a sidebar contact address runs directly
    into the next column's job title with no space between them, a string
    nothing in the source document reads as one run, and therefore
    unsearchable by the reader the quote exists to help. `occupied_blocks`
    merges a row's characters into the CONTIGUOUS runs a reader would call
    one piece of text, so slicing to the one block containing the extremal
    character keeps the quote to a single column.
    """

    inches: float
    page: int
    row_text: str
    tied_rows: int


def _extremal_char(row: Sequence[PdfChar], edge: str) -> PdfChar:
    """The character in `row` whose own extent sets that edge's row-level margin.

    `right`/`top` narrow toward a MAXIMUM (`x1`/`cap_y1`); `left`/`bottom`
    toward a MINIMUM (`x0`/`y0`) -- the module docstring's own "right edge
    -> maximum x1" rule, applied per character instead of once per page,
    with the top edge read at the cap line exactly as `ink_bbox` reads it.
    `max`/`min` keep the FIRST character reaching the extreme value on a
    tie, which is `row`'s own left-to-right order (`text_rows`'s
    contract) -- the same first-wins rule `tightest_margins_with_
    attribution_in` applies across whole rows.
    """
    if edge == "right":
        return max(row, key=lambda char: char["x1"])
    if edge == "top":
        return max(row, key=lambda char: char["cap_y1"])
    if edge == "left":
        return min(row, key=lambda char: char["x0"])
    return min(row, key=lambda char: char["y0"])  # edge == "bottom"


def _block_text(row: Sequence[PdfChar], edge: str, minimum_gutter: float) -> str:
    """The reconstructed text of just the BLOCK containing `edge`'s extremal character.

    `MarginAttribution.row_text`'s own docstring explains WHY; this is HOW:
    find the character that set the row's margin
    for `edge`, find which `occupied_blocks` block it falls in -- always
    exactly one, since blocks are built from these same characters' own
    extents -- and reconstruct text from only that block's characters, in
    their original row order.
    """
    extremal = _extremal_char(row, edge)
    block = next(
        (x0, x1)
        for x0, x1 in occupied_blocks(row, minimum_gutter)
        if x0 <= extremal["x0"] and extremal["x1"] <= x1
    )
    block_chars = [
        char for char in row if block[0] <= char["x0"] and char["x1"] <= block[1]
    ]
    text, _ = row_text(block_chars)
    return text


def tightest_margins_with_attribution_in(
    pages: Sequence[PdfPage], *, min_gutter_share: float
) -> dict[str, MarginAttribution]:
    """`tightest_margins_in`'s own per-edge value, plus which page and row(s) produced it.

    A violation naming only "0.95in" tells a reader THAT a margin is narrow,
    never WHERE to look: `page_margins_in`'s page-wide union bbox has already
    discarded which row contributed the extreme. This walks the same rows
    `text_rows` groups a page into, one at a time, computing each row's own
    margin contribution through `_bbox_margins` -- the SAME conversion
    `page_margins_in` uses on the page-wide union -- so the two can never
    disagree on what a given bounding box's margin is. Every character
    belongs to exactly one row, and a page's union extreme in any one
    dimension is exactly the min/max over its rows' own extents in that
    dimension, so the value returned here for an edge always equals
    `tightest_margins_in`'s (proven, not merely asserted, by `tests/
    test_margins.py`'s direct cross-check).

    On a tie -- two rows reaching the identical extreme -- the FIRST wins
    the NAMED row: pages in `pages`' own order, then rows top-to-bottom
    within a page (`text_rows`'s own order), never left to dict ordering.
    Every OTHER row reaching the same extreme still counts, in `tied_rows`
    (`MarginAttribution`'s own docstring) -- a tie is not silently resolved
    to a single winner, it is counted and the first is only which one gets
    quoted. A page that drew no text contributes nothing, mirroring
    `page_margins_in`'s own EMPTY-dict convention for that page.

    `min_gutter_share`, a fraction of PAGE WIDTH, is `occupied_blocks`'
    `minimum_gutter` policy threaded through -- see that function's own
    docstring for what a caller should pass.
    """
    best: dict[str, MarginAttribution] = {}
    for page_no, page in enumerate(pages, start=1):
        if not page["chars"]:
            continue
        minimum_gutter = page["width"] * min_gutter_share
        for row in text_rows(page["chars"]):
            row_margins = _bbox_margins(ink_bbox(row), page["width"], page["height"])
            for edge, inches in row_margins.items():
                if edge not in best or inches < best[edge].inches:
                    best[edge] = MarginAttribution(
                        inches=inches,
                        page=page_no,
                        row_text=_block_text(row, edge, minimum_gutter),
                        tied_rows=1,
                    )
                elif inches == best[edge].inches:
                    best[edge] = best[edge]._replace(tied_rows=best[edge].tied_rows + 1)
    return best


def page_size_in(pages: Sequence[PdfPage]) -> tuple[float, float] | None:
    """The first page's `(width, height)` in inches, or None for no pages at all."""
    if not pages:
        return None
    return (
        pages[0]["width"] / _POINTS_PER_INCH,
        pages[0]["height"] / _POINTS_PER_INCH,
    )
