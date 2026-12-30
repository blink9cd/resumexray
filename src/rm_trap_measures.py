"""What a page MEASURES, separated from what a trap CONCLUDES from it.

Every function here is a pure measurement over page data, answering a question
of fact with no notion of a threshold, a severity, or a finding. The thresholds
that judge these numbers stay in `rm_traps` beside the traps that apply them,
because a measurement and the line drawn through it are different decisions
with different evidence behind them.

That also makes these the cheapest things in the project to test: each takes
plain `PdfPage` data and returns a number or a bool.

`rm_traps` re-exports every public name here, so `rm_traps.estimate_columns`
and friends remain available on `rm_traps`.
"""

from __future__ import annotations

from collections.abc import Sequence
from difflib import SequenceMatcher
from math import ceil, isfinite

from . import rm_geometry
from .rm_seams import PdfChar, PdfPage
from .rm_text_shapes import has_contact_shape

_POINTS_PER_INCH = 72.0

#: The minimum width of an empty vertical band before it can be a column
#: gutter, as a share of the page width rather than an absolute measure -- a
#: gutter is a proportion of the page, not a fixed number of points, so this
#: stays right on a page that is not US letter. On letter it works out at
#: roughly the half inch a two-column resume template leaves.
#:
#: PUBLIC: `rm_ats.margin_findings`
#: reads this too, to decide where a MEASURED margin violation's quoted row
#: may split -- `text_rows` groups purely by y-proximity, so a two-column
#: layout's row can otherwise concatenate both columns' text into one
#: unsearchable quote. Reusing this constant rather than a second literal is
#: what keeps "how wide counts as a column gutter" answered once.
MIN_GUTTER_PAGE_SHARE = 0.06

#: ...and at least this share of the page's text rows must straddle that band
#: before it counts as a column boundary. See `estimate_columns` for the probe
#: that made the second condition necessary.
_MIN_GUTTER_ROW_SHARE = 0.5
#: The band at the top and bottom of a page treated as header/footer. A
#: convention, not a standard: it is narrower than the one-inch body margin a
#: resume normally uses, so ordinary first-line contact details do not trip it.
_HEADER_FOOTER_BAND_PT = 0.5 * _POINTS_PER_INCH


def estimate_columns(chars: Sequence[PdfChar], page_width: float) -> int:
    """Count the text columns on a page, from the characters' own x positions.

    A wide empty vertical band is a column boundary only when text rows
    actually straddle it. Trusting the band alone reads a right-aligned footer
    as a second column -- found by probe against `narrow_margin.pdf`, whose
    body sits at the left and whose profile line sits at the bottom right, with
    a 136pt hole between them that not one row crosses.

    **Two gates, and a CSS sidebar fails whichever one it reaches first.**
    The band above is the PRECONDITION: `occupied_spans` merges every glyph on
    the page onto the x-axis, so a gutter must be empty across the WHOLE page,
    and one full-width line closes it before any row is examined. The row
    share is then the second gate.

    **A partial-height side block is deliberately NOT a column** -- decided
    from measurement, not left over. On the 354-document layout
    corpus this counted columns on 1 rendering, while three CSS themes float a
    short block beside the body and a second engine reads those in a different
    order. Two widenings were measured against every theme. Counting rows
    that CONSECUTIVELY straddle a shared gap cannot see the blocks at all,
    because `text_rows` seldom groups a sidebar line with a body line of a
    different leading (the two worst themes reach 2 and 3 such rows), and
    fires instead on role-header tables in single-column themes (up to 6).
    Projecting glyphs onto y-bands and counting consecutive bands with text
    on both sides of a gap ranks the themes correctly but does not separate
    them: the one theme with a real side block spans 6 bands of a 67-band
    page, the two-column fixtures 3 to 6, a short contact block 2, and a
    single-column theme's role tables 4 to 7. Any cut that admits the side
    block admits the tables. What those blocks cost -- a naive parser reading
    them in another order -- is `divergent_reading_order`'s finding, and with
    its measure corrected it reports the two whose stream order differs.

    **A FULL-HEIGHT sidebar is not one either** -- re-measured because the
    reading above named the wrong gate for most of those themes. Their gutter
    never exists: across every rendering of the nine seed documents the widest
    page-wide empty band ANY page reaches is 0.3pt in `caffeine`, 0.7pt in
    `macchiato`, 19.3pt in `elegant` and 32.7pt in `even`, all under the share
    this constant asks for, so `rows_straddling` is never consulted and the
    argument above does not apply to them. `orbit` is the one that reaches the
    second gate and is refused there: a real 54.0pt gutter on every first
    page, its two sides overlapping vertically over 0.79 to 0.965 of the
    page's text height -- genuinely full height, not a floated block -- and
    still only 2 to 5 of its 35 to 57 rows straddle, against the 18 to 29 this
    share needs, because the sidebar and the body share no baseline grid.
    `tests/test_traps.py` pins that shape, and a relaxed share fails it.

    **Widening the second gate cannot pay, and the ratio is why.** Of 93
    reading-order-damaged renderings in that measurement only 18 have a
    page-wide band at all, so 75 are out of reach of any threshold here;
    meanwhile 14 UNDAMAGED renderings do have one, 8 of them `paper`, a real
    label/content two-column layout whose reading order survives intact
    (similarity 0.899 to 0.972). On the natural discriminator -- how far the
    gutter's two sides overlap vertically -- `orbit` (0.79-0.965) does not
    separate from `paper` (0.875-0.893) at all; only a second, fitted
    parameter does, by 0.05. That is the same non-separation reached from
    a new direction, so the answer stands: this counts columns, and
    `divergent_reading_order` measures the damage (all nine `orbit` seeds,
    0.652-0.888).
    """
    if not isfinite(page_width) or page_width <= 0.0:
        return 1
    rows = rm_geometry.text_rows(chars)
    if not rows:
        return 1
    needed = max(1, ceil(len(rows) * _MIN_GUTTER_ROW_SHARE))
    gutters = rm_geometry.gutters_wider_than(chars, page_width * MIN_GUTTER_PAGE_SHARE)
    return 1 + sum(
        1 for gutter in gutters if rm_geometry.rows_straddling(rows, gutter) >= needed
    )


def contact_in_band(page: PdfPage) -> bool:
    """True when contact-shaped text sits in the page's header or footer band."""
    if not isfinite(page["height"]) or page["height"] <= 0.0:
        return False
    header_edge = page["height"] - _HEADER_FOOTER_BAND_PT
    for row in rm_geometry.text_rows(page["chars"]):
        _, y0, _, y1 = rm_geometry.char_bbox(row)
        in_band = y1 > header_edge or y0 < _HEADER_FOOTER_BAND_PT
        if in_band and has_contact_shape(rm_geometry.row_text(row)[0]):
            return True
    return False


#: The unmapped-glyph share compared against `_MAX_UNMAPPED_SHARE`, and the
#: measured column count compared against 1, both stated as PERCENT/count
#: for the `AtsFinding.observed`/`threshold` pair -- see `violation_row`'s own
#: docstring for why these live beside the catalog rather than inline at
#: each call site.


def has_measurable_glyphs(pages: Sequence[PdfPage]) -> bool:
    """True when at least one page carries a character something could measure.

    The question every glyph-derived trap must ask before reporting a verdict,
    and it is NOT the question those traps used to ask. They gated on
    `pages is not None` -- "does this format record page geometry?" -- which a
    scanned resume, a failed export and a blank cover page all answer yes to
    while carrying nothing to measure. Each then fell through to a benign
    default (`max(<empty>, default=1)`, `0/0`, `similarity('', '')`) and
    published it as an observed measurement.

    Deliberately per-DOCUMENT, not per-page: a resume whose last page is blank
    has plenty to measure, and abstaining on the whole document would discard
    the real answer its other pages carry. The per-page questions stay
    per-page -- `has_image_only_page` is the one that must not be widened this
    way, since a single scanned page among readable ones is exactly what it
    exists to find.

    Named for the question rather than for its callers, like
    `has_image_only_page` beside it, because `rm_ats.measure_typography` asks
    the same thing of the same data and the two families reporting different
    answers about one page is the defect this exists to close.
    """
    return any(page["chars"] for page in pages)


def has_image_only_page(pages: Sequence[PdfPage]) -> bool:
    """True when ANY page carries image content and no extractable text.

    Per-page on purpose, and deliberately not `RawParse.layout.is_image_only`,
    which `rm_ingest` sets only when EVERY page is image-only: one scanned
    page in an otherwise readable resume is still a page a parser recovers
    nothing from, and the document-wide signal would call that clean.

    Public, and named for the question rather than for the trap, because
    `_image_only_trap` is not its only reasonable caller: anything holding
    page geometry can ask, and nothing outside this module should have to
    re-derive "an image, and nothing to read" from the raw inventory.
    """
    return any(
        not any(char["text"].strip() for char in page["chars"]) and page["images"] > 0
        for page in pages
    )


def glyphless_page_paths(pages: Sequence[PdfPage]) -> list[tuple[int, int]]:
    """Each page carrying no glyph at all, as `(page_number, path_count)` pairs.

    Per-page, like `has_image_only_page` beside it, and for the same reason:
    one outlined page among readable ones is still a page a parser recovers
    nothing from, and any document-wide total would call it clean.

    Asked only of a glyph-FREE page, deliberately. Paths beside real text
    are decoration -- a rule under a heading, a border, a bullet drawn as a
    circle -- and two of the browser themes in the layout corpus draw a
    path per glyph on top of the text itself, so a count taken on a page
    with text says nothing about whether the text survived. The question
    this answers is narrower: on a page with nothing to read, how much was
    DRAWN? Zero is a measurement ("looked, found nothing"), not an absence,
    so a blank page appears here with a count of zero rather than being
    dropped; what any count means is `rm_traps`' decision, where the
    threshold lives with the trap that applies it.

    Page numbers are 1-indexed, in document order, matching what
    `AtsFinding.page` reports.
    """
    return [
        (number, page["paths"])
        for number, page in enumerate(pages, start=1)
        if not page["chars"]
    ]


def page_fill_share(page: PdfPage) -> float:
    """What share of `page`'s height the union of its glyph boxes spans.

    Zero for a page with no glyphs at all or non-positive/non-finite height,
    which is both the honest answer and the guard `rm_geometry.char_bbox`
    needs -- it takes `min`/`max` over the sequence and raises on an empty one.
    """
    if not page["chars"] or not isfinite(page["height"]) or page["height"] <= 0.0:
        return 0.0
    _, y0, _, y1 = rm_geometry.char_bbox(page["chars"])
    if not (isfinite(y0) and isfinite(y1)):
        return 0.0
    return (y1 - y0) / page["height"]


#: Maximum character length accepted by `reading_order_similarity` to avoid
#: quadratic `SequenceMatcher` stalls on huge pages.
_MAX_DIFF_CHARS = 100_000


def reading_order_similarity(page: PdfPage, stream_text: str) -> float | None:
    """How closely `page`'s layout-aware order matches its content-stream order.

    1.0 means a parser doing no layout analysis reads the page exactly as one
    doing full analysis does. Lower means the two disagree about ORDER --
    the only claim this can make, and only because the guard below has
    established that both readings recovered the same characters.

    Returns `None` when they did NOT: the difference is then not about order,
    and this function has nothing to say. That case is deliberately not
    folded into a 1.0 "pass", because a page whose reading order could not be
    compared has not been shown to be fine -- it has not been measured, which
    is a different row. Blaming layout for what is really an extraction fault
    (a broken font encoding, say) would misattribute a defect the caller
    already reports correctly elsewhere.

    `autojunk=False`, and the default was a defect rather than a choice: on a
    string of 200 characters or more `difflib` treats any item occurring in
    more than one percent of it as junk that cannot START a match, which for
    prose is nearly every letter. Two readings sharing every line but with
    their blocks in a different order then scored 0.027 on a layout-corpus
    page and 0.969 without the heuristic -- a number about page length, not
    order. A page's glyph run is a few thousand characters, so the quadratic
    worst case stays in the tens of milliseconds.
    """
    layout_text = "".join(char["text"] for char in page["chars"])
    if not layout_text and not stream_text:
        return 1.0
    if len(layout_text) > _MAX_DIFF_CHARS or len(stream_text) > _MAX_DIFF_CHARS:
        return None
    if sorted(layout_text) != sorted(stream_text):
        return None
    return SequenceMatcher(None, layout_text, stream_text, autojunk=False).ratio()
