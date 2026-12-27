"""Reading structure off raw PDF page data: rows, their text, boxes, gutters, runs.

Page margins, the row that sets each one, and page size moved to
`rm_margins` when the word-space rule pushed this file past the 500-line
cap; that module reads through the mechanics here and shares this
contract.

The mechanism half of `rm_ats`. Everything here answers "where is the ink and
what color is it"; nothing here decides what any of it *means* -- no
threshold, no severity, no finding. Every policy number a check leans on (how
wide a gutter must be, how close a fill has to be to the background, what
counts as body text) arrives as an argument from `rm_ats`, which owns those
conventions because they are the ones a CLI flag overrides.

That split is what keeps both files reviewable, and it is also the reason this
module has no `rm_model` import: it deals in numbers and characters, and a
`Typography` or an `AtsFinding` is a conclusion, not a measurement.

Input is always the seam's plain `TypedDict` data, so no
`pdfminer` object reaches here either. Functions take `Sequence[PdfChar]` or
`PdfPage` and return primitives, tuples and lists.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import TypeVar

from .rm_seams import PdfChar, PdfFill, PdfPage

#: The key `keyed_runs` cuts on: anything comparable for equality and falsy
#: when a character is ordinary.
_K = TypeVar("_K", bound=Hashable)

#: How far apart two characters' `y0` may sit and still be one visual row.
#: Per-character baseline jitter within one drawn line is well under a point,
#: while consecutive lines sit a whole leading apart, so a coarse tolerance
#: separates them cleanly. `rm_pdf_lines.reconstruct_page_lines` reads its
#: lines off this same grouping rather than repeating it -- see `text_rows`
#: for why that consolidation happened.
_ROW_Y_TOLERANCE = 2.0

#: Decimals a fill component is compared at (`fill_matches`): a PDF content
#: stream writes `rg` operands to about this many, and so does the report.
_FILL_DECIMALS = 3


def text_rows(chars: Sequence[PdfChar]) -> list[list[PdfChar]]:
    """Group `chars` into visual rows, top to bottom, each row left to right.

    **Two passes, two different keys, and the split is the whole point.**
    GROUPING walks the glyphs y-descending, so which glyphs share a row is
    decided by vertical proximity alone (`_ROW_Y_TOLERANCE`, anchored to each
    row's FIRST character so per-character jitter cannot accumulate into
    drift across a long row). ORDERING inside a bounded row is then `x0`,
    ALONE -- a row is read across, never re-stacked.

    Using ONE key for both jobs -- sorting by `(-y0, x0)` and taking the
    result as the reading order -- is what this used to do, and it reads a
    row whose glyphs do not all share a `y0` as a stack of y-bands instead of
    a line. Glyphs on one visual line stop sharing a `y0` the moment they
    stop sharing a SIZE, because `pdfminer` sets an `LTChar`'s `y0` to
    `baseline + descent * size`: a heading whose opening capital is set
    larger -- an ordinary `::first-letter` stylesheet rule -- puts that
    capital's box a fraction of a point BELOW its neighbors', so it sorted
    behind every letter that followed it and `EXPERIENCE` read as
    `XPERIENCEE`. Measured across a 350-document layout corpus, 1165 of 13078
    rows (8.91%) read differently once ordered by position alone, spread over
    204 documents and 12 themes -- not one theme's quirk.
    `tests/test_first_letter_order.py` pins it, from a hand-built row and
    from a drawn fixture pair.

    **Grouping is deliberately unchanged.** A row that has swept up two
    genuine visual lines is a question about `_ROW_Y_TOLERANCE`, not about
    the order within a row, and both orderings garble it either way.
    """
    rows: list[list[PdfChar]] = []
    anchor_y0 = 0.0
    for char in sorted(chars, key=lambda item: (-item["y0"], item["x0"])):
        if rows and abs(anchor_y0 - char["y0"]) <= _ROW_Y_TOLERANCE:
            rows[-1].append(char)
        else:
            rows.append([char])
            anchor_y0 = char["y0"]
    return [sorted(row, key=lambda item: item["x0"]) for row in rows]


#: How wide a horizontal gap between two glyphs on a row must be, as a
#: share of the FOLLOWING glyph's size, before it reads as a word space.
#: A TeX engine sets inter-word glue by position and draws no space glyph,
#: so without this rule every word of a LaTeX résumé reached `normalize`
#: fused to the next; the fill before a right-aligned date draws nothing on
#: any engine. Measured across the fixtures and 150 real résumés, every
#: producer leaves the band from 0.05em to 0.35em empty, so the value sits
#: between two known floors: tracking at 0.1em (CSS `letter-spacing`, TeX's
#: usual `\tracking`) must stay inside a word, and TeX's glue shrinks to
#: 0.222em under a tight justification and must still be a space. 0.15em
#: is their geometric midpoint; pdfminer's own `word_margin` default lands
#: at about 0.11em. `tests/test_word_gap_spaces.py` carries the histogram
#: and pins the threshold one hundredth of an em either side.
WORD_GAP_EM = 0.15


def _gap_is_a_word_space(previous: PdfChar, following: PdfChar) -> bool:
    """True when the gap between two row-adjacent glyphs is a word boundary.

    Judged against the FOLLOWING glyph's size, in em, per `WORD_GAP_EM`. A
    drawn space on either side already marks the boundary, so the gap
    beside it -- a justified line stretching past its space glyph -- adds
    nothing: producers that draw their spaces keep exactly the spaces they
    drew.
    """
    if not previous["text"].strip() or not following["text"].strip():
        return False
    return following["x0"] - previous["x1"] > WORD_GAP_EM * following["size"]


def row_text(row: Sequence[PdfChar]) -> tuple[str, list[int]]:
    """Return a row's text plus the index of the character each code point came from.

    A `PdfChar`'s text is usually one code point but can be more -- pdfminer
    expands a ligature in place -- so the ownership map is built rather than
    assumed. It is what lets a regex match over the text be sliced back to the
    exact characters that drew it, and therefore to their bounding boxes.

    A gap between two glyphs wide enough to be a word space becomes one
    (`_gap_is_a_word_space`): the seam keeps glyph leaves only, and a TeX
    engine draws no glyph for its inter-word glue at all, so the gap is the
    only record of the boundary. The synthesized space is OWNED by the glyph
    before the gap -- it came from no glyph, and crediting it to the one
    whose right edge the gap follows keeps every index pointing at a real
    box. `tests/test_word_gap_spaces.py` holds the measurement.
    """
    pieces: list[str] = []
    owners: list[int] = []
    for index, char in enumerate(row):
        if index and _gap_is_a_word_space(row[index - 1], char):
            pieces.append(" ")
            owners.append(index - 1)
        pieces.append(char["text"])
        owners.extend([index] * len(char["text"]))
    return "".join(pieces), owners


def char_bbox(chars: Sequence[PdfChar]) -> tuple[float, float, float, float]:
    """The `(x0, y0, x1, y1)` union of every bounding box in a non-empty `chars`."""
    return (
        min(char["x0"] for char in chars),
        min(char["y0"] for char in chars),
        max(char["x1"] for char in chars),
        max(char["y1"] for char in chars),
    )


def occupied_spans(chars: Sequence[PdfChar]) -> list[list[float]]:
    """Merge every character's x extent into maximal occupied intervals."""
    merged: list[list[float]] = []
    for x0, x1 in sorted((char["x0"], char["x1"]) for char in chars):
        if merged and x0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])
    return merged


def gutters_wider_than(
    chars: Sequence[PdfChar], minimum_width: float
) -> list[tuple[float, float]]:
    """Every empty vertical band between occupied x intervals, at least that wide."""
    spans = occupied_spans(chars)
    return [
        (spans[index][1], spans[index + 1][0])
        for index in range(len(spans) - 1)
        if spans[index + 1][0] - spans[index][1] >= minimum_width
    ]


def rows_straddling(
    rows: Sequence[Sequence[PdfChar]], gutter: tuple[float, float]
) -> int:
    """How many of `rows` put text on both sides of `gutter`."""
    left, right = gutter
    return sum(
        1
        for row in rows
        if any(char["x1"] <= left for char in row)
        and any(char["x0"] >= right for char in row)
    )


def size_histogram(pages: Sequence[PdfPage]) -> dict[float, int]:
    """Count non-whitespace characters per font size, rounded to a tenth of a point.

    Whitespace is excluded because a space carries whatever size the run was
    set in without being evidence of anything: counting it would let a heavily
    spaced heading outvote the body text it sits above.

    **The rounding is load-bearing, not tidying -- do not tighten it.**
    Producers disagree about what a "point" is: TeX's is 1/72.27 inch and
    PostScript's is 1/72, so a LaTeX document set at 10pt reaches this
    function as 9.9626 and one set at 11pt as 10.9091 (measured through
    `pdfminer`, across pdfTeX, XeTeX and LuaTeX). Compared raw against the
    shipped 10.0pt convention, the first is a `small_body_font` violation --
    of a document set at exactly the size the convention asks for. Rounding
    to a tenth absorbs that 0.374% difference for every realistic body size,
    which is what makes the check agree with the author's intent rather than
    with a unit conversion. `tests/test_producer_point_tolerance.py` pins it,
    with the measured constants and the arithmetic.
    """
    counts: dict[float, int] = {}
    for page in pages:
        for char in page["chars"]:
            if char["text"].strip():
                size = round(char["size"], 1)
                counts[size] = counts.get(size, 0) + 1
    return counts


def occupied_blocks(
    chars: Sequence[PdfChar], minimum_gutter: float
) -> list[list[float]]:
    """Merge `occupied_spans`' fine-grained x intervals into visual text BLOCKS.

    `occupied_spans` merges only touching/overlapping extents, which leaves
    ordinary inter-glyph and inter-word spacing as its own tiny span -- real
    text is never printed with zero gap between letters or words, so a raw
    line of body text fragments into many small spans, not one span per
    word or column. This is the coarser merge one CONTIGUOUS run of text
    (one column's worth, on one row) actually needs: two spans separated by
    LESS than `minimum_gutter` belong to the same block; a gap that wide is
    a column boundary, not ordinary spacing.

    `minimum_gutter` is a policy number (module docstring: policy arrives
    as an argument), so this takes it rather than assuming one. A caller
    slicing a MARGIN attribution's row is expected to reuse
    `rm_trap_measures.MIN_GUTTER_PAGE_SHARE` times the page width -- the
    SAME definition `estimate_columns` applies for the `multi_column` trap
    -- so the two checks cannot disagree on what counts as a gutter.
    """
    blocks: list[list[float]] = []
    for x0, x1 in occupied_spans(chars):
        if blocks and x0 - blocks[-1][1] < minimum_gutter:
            blocks[-1][1] = max(blocks[-1][1], x1)
        else:
            blocks.append([x0, x1])
    return blocks


def row_blocks(chars: Sequence[PdfChar], minimum_gutter: float) -> list[list[PdfChar]]:
    """`occupied_blocks`, returning the CHARACTERS of each block rather than its extent.

    The same merge, answered in the unit two callers actually need: one wants a
    block's text (`rm_pdf_lines`, for the heading a left gutter separates), the
    other wants its glyphs (`rm_ats`, which slices a URL match back to the
    characters that drew it so the run can be paired with the annotation over
    it). Both bucket a row by the intervals `occupied_blocks` returns, and doing
    that twice is one edit away from the two disagreeing about which glyph sits
    in which column.

    A glyph is assigned to the block whose interval CONTAINS it. Every glyph's
    extent contributed to some interval by construction, so none is dropped.
    """
    blocks = occupied_blocks(chars, minimum_gutter)
    return [
        [char for char in chars if left <= char["x0"] and char["x1"] <= right]
        for left, right in blocks
    ]


def fill_matches(
    fill: tuple[float, float, float] | None,
    background: tuple[float, float, float],
    tolerance: float,
) -> bool:
    """True when a character's fill is the page background, within `tolerance`.

    A `None` fill is a pattern or shading the seam could not reduce to RGB. It
    is not evidence of concealment, so it never matches.

    The distance is judged at the thousandth, the resolution a content
    stream writes a color component at (`.996 .996 .996 rg`) and the one
    the report prints, so a component typed as `0.98` sits AT a `0.02`
    tolerance rather than a binary hair past it -- the raw subtraction gives
    `0.02000000000000002`, and a verdict made on that would contradict the
    numbers the row shows.
    """
    if fill is None:
        return False
    return all(
        round(abs(component - reference), _FILL_DECIMALS) <= tolerance
        for component, reference in zip(fill, background)
    )


def background_under(
    char: PdfChar,
    fills: Sequence[PdfFill],
    page_background: tuple[float, float, float],
) -> tuple[float, float, float]:
    """The color painted under `char`: the last fill containing it, else the page's.

    `fills` is in draw order, so the last containing one is what a viewer
    shows behind the glyph -- a white box painted over a dark band makes the
    background white again. Containment is of the whole glyph box, on the
    same all-or-nothing terms as `is_outside_page`: a band that covers half
    a glyph is not what the glyph sits on. A fill whose color the seam
    could not reduce to RGB paints nothing this can reason about, and is
    skipped rather than guessed at.
    """
    background = page_background
    for fill in fills:
        if fill["color"] is None:
            continue
        if (
            fill["x0"] <= char["x0"]
            and fill["y0"] <= char["y0"]
            and fill["x1"] >= char["x1"]
            and fill["y1"] >= char["y1"]
        ):
            background = fill["color"]
    return background


def is_outside_page(char: PdfChar, width: float, height: float) -> bool:
    """True when `char`'s box lies WHOLLY outside a `width` x `height` page box.

    Wholly, on every edge: a glyph that straddles the page edge is partly
    drawn, so a reader sees part of it and it is not hidden -- the glyphs
    beyond it that clear the edge entirely are. The page box's origin is
    the seam's `(0, 0)`, so a negative coordinate is off the left or bottom
    edge and one past the dimension is off the right or top.
    """
    return (
        char["x1"] <= 0.0
        or char["y1"] <= 0.0
        or char["x0"] >= width
        or char["y0"] >= height
    )


def keyed_runs(
    row: Sequence[PdfChar], key: Callable[[PdfChar], _K]
) -> list[tuple[_K, list[PdfChar]]]:
    """Maximal runs of consecutive characters on `row` sharing a truthy `key`.

    A character whose key is falsy is ordinary and ends any run; two
    neighbors with different truthy keys start separate runs, because a
    run is reported with its key and one run cannot carry two. It replaced
    a boolean-keyed `hidden_runs` when the hidden-text family widened: the
    key is now the SET of techniques a character exhibits, so a run of
    white text is not cut at every change of size and a white-and-tiny run
    is quoted once, naming both.
    """
    runs: list[tuple[_K, list[PdfChar]]] = []
    previous: _K | None = None
    for char in row:
        current = key(char)
        if current and previous == current:
            runs[-1][1].append(char)
        elif current:
            runs.append((current, [char]))
        previous = current if current else None
    return runs


def link_rects(page: PdfPage) -> list[tuple[tuple[float, float, float, float], str]]:
    """Each link annotation's rectangle and target, as numbers rather than strings.

    `rm_seams` writes every rectangle component through `str(float(...))`, so
    the conversion back cannot fail on data that came through the seam.
    """
    return [
        (
            (
                float(link["x0"]),
                float(link["y0"]),
                float(link["x1"]),
                float(link["y1"]),
            ),
            link["uri"],
        )
        for link in page["links"]
    ]


def target_over(
    bbox: tuple[float, float, float, float],
    rects: Sequence[tuple[tuple[float, float, float, float], str]],
) -> str | None:
    """The target of the first annotation covering `bbox`'s center point, if any.

    The CENTER rather than full containment: a link rectangle is authored by
    hand and routinely misses a glyph box by a fraction of a point. Measured on
    `tests/fixtures/links.pdf`, the annotation's lower edge sits 0.3pt above
    its own text row's y0, so a containment test would report a real link as
    dead text.
    """
    center_x = (bbox[0] + bbox[2]) / 2.0
    center_y = (bbox[1] + bbox[3]) / 2.0
    for (x0, y0, x1, y1), uri in rects:
        if x0 <= center_x <= x1 and y0 <= center_y <= y1:
            return uri
    return None
