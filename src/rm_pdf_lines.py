"""Rebuilding a PDF page's LINES -- and how each was set -- from loose glyphs.

Split out of `rm_ingest` when it crossed the repo-wide 500-line cap, along a seam that had been forming for a while: a PDF hands over
positioned characters and nothing else, so somebody has to decide what a line
is before any check can ask a question about one. `rm_geometry.text_rows`
makes that decision; this module answers what each resulting line is MADE
of -- every field of `ReconstructedLine`, from its TEXT to the leading block
a heading would occupy.

They are returned together because they all fall out of one walk over one
line's glyphs, rather than being recovered by a separate pass apiece.

Pure: every input arrives as an argument and nothing here reads a file.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import NamedTuple

from . import rm_geometry
from .rm_seams import PdfChar

#: Below this many gutter-separated blocks there is no leading block to name:
#: one block IS the whole line, which the caller already has as `text`.
_MIN_GUTTER_BLOCKS = 2

#: How wide a horizontal gap must be, as a share of PAGE WIDTH, before the text
#: to its left counts as a separate block -- and therefore as a heading
#: candidate. A share rather than a point value so it stays right on a page
#: that is not US Letter, the same reasoning `rm_trap_measures.
#: MIN_GUTTER_PAGE_SHARE` records for its own.
#:
#: **Measured, and deliberately NOT that constant.** Reusing the column-gutter
#: share was tried first, on the reasonable ground that one definition of
#: "how wide is a gutter" should serve every caller. Measurement refused it:
#: `MIN_GUTTER_PAGE_SHARE` answers "how wide is a COLUMN gutter" (0.06, about
#: the half inch a two-column template leaves), and the gap between a heading
#: and the body text beside it is a different, smaller quantity. Across the
#: layout corpus the median post-heading gap is 0.048, so most fall UNDER a
#: column gutter and were missed.
#:
#: The bracket, both sides, from 350 externally-produced documents:
#:
#: * FLOOR 0.0018 -- the widest gap found INSIDE a standalone heading
#:   (n=2223). A threshold at or below that splits `WORK EXPERIENCE` in half.
#: * CEILING 0.0353 -- the narrowest post-heading gap this has to catch, the
#:   one an inline-heading theme leaves after `EXPERIENCE`.
#:
#: Between those two the corpus outcome is FLAT: every value from 0.004 to
#: 0.035 leaves the same 17 documents without spans, and 0.06 leaves 45. So
#: this is not a tuned number -- it is a plateau, and anything on it behaves
#: alike. 0.02 sits at the arithmetic center of the bracket, above its
#: geometric center, which biases a near-threshold gap toward being MISSED
#: rather than mis-split -- `rm_emphasis._HEADING_RATIO` states the same bias
#: for the same reason: a false positive truncates a section, while a false
#: negative merely leaves today's behavior standing.
HEADING_GAP_PAGE_SHARE = 0.02

#: What a PostScript/TrueType font name calls a slanted face. Both spellings
#: are standard and neither is ours to choose: "Italic" is a drawn face,
#: "Oblique" a mechanically slanted one, and a generator picks whichever its
#: font family ships (reportlab's Helvetica family uses `-Oblique`, Times uses
#: `-Italic`). Matching the NAME is the only route a PDF offers -- the format
#: records no italic flag, only the font each glyph was drawn with.
_ITALIC_FONT_MARKERS = ("italic", "oblique")


def _font_is_italic(font: str) -> bool:
    """Whether a PDF font name denotes a slanted face."""
    lowered = font.lower()
    return any(marker in lowered for marker in _ITALIC_FONT_MARKERS)


class ReconstructedLine(NamedTuple):
    """One rebuilt line: its text, how it was set, and where it starts.

    A named tuple rather than a bare tuple because the positional form stopped
    being readable once there was more than one float in it -- `for text,
    _size, _italic, _left, _lead in page` says nothing about which is which.
    Tuple-compatible, so the grouping below still builds one per line in a
    single pass.

    **`size`, `italic` and `left_edge` always answer.** Every line is built
    from one of `rm_geometry.text_rows`' rows, and a row always holds at least
    one glyph -- the grouping opens each with `rows.append([char])` -- so there
    is always something to take a modal size, a modal slant and a minimum `x0`
    from. `lead_text` is the exception and is genuinely optional, for a reason
    of its own rather than an empty line: see its own note below.

    That precondition lives in another module and is invisible here, so
    `tests/test_reconstructed_line_fields.py` pins it. It has to be a test:
    Python spells "sequence" the same way whether or not it can be empty, and
    the guards this replaced -- `... if line else None` -- were conditional
    EXPRESSIONS, which coverage.py does not branch-measure, so they read as
    covered for as long as they existed while the `else` was unreachable.
    """

    text: str
    size: float
    italic: bool
    #: The line's LEFT EDGE in PDF points. A measurement, not a judgment:
    #: whether the line sits at a list indent is `rm_indent`'s question to
    #: answer from the whole page, and cannot be decided one line at a time.
    left_edge: float
    #: The text of this line's LEADING gutter-separated block, or `None` when
    #: the line holds only one block. A measurement, like `left_edge`, and
    #: judged elsewhere: whether that block NAMES a section is
    #: `rm_sections`' question, answered against the alias table.
    #:
    #: Leading only, never every block. A left-gutter heading is the shape
    #: this recovers, and matching any block would let an ordinary
    #: two-column body row -- a skills table whose right cell happened to
    #: read like a section name -- open a span in the middle of a document.
    #: The same trade `rm_sections._compound_canonical` settled: a miss
    #: someone can see beats damage they cannot.
    lead_text: str | None


def _leading_block_text(line: Sequence[PdfChar], minimum_gutter: float) -> str | None:
    """The text of `line`'s first gutter-separated block, or `None` if it has one block.

    `rm_geometry.occupied_blocks` does the merging; only the WIDTH that counts
    as a gutter differs from its other callers, and
    `HEADING_GAP_PAGE_SHARE` records why it has to. See
    `ReconstructedLine.lead_text` for why only the LEADING block is reported.
    """
    blocks = rm_geometry.row_blocks(line, minimum_gutter)
    if len(blocks) < _MIN_GUTTER_BLOCKS:
        return None
    text, _ = rm_geometry.row_text(blocks[0])
    return text


def _build_line(line: Sequence[PdfChar], minimum_gutter: float) -> ReconstructedLine:
    """Assemble one `ReconstructedLine` from the glyphs grouped onto it.

    `line` is one of `rm_geometry.text_rows`' rows and is therefore never
    empty, which is what lets the three measured fields answer
    unconditionally -- see `ReconstructedLine` for the whole of that argument
    and for where it is pinned.
    """
    return ReconstructedLine(
        # Through `row_text`, not a bare join: a gap wide enough to be a word
        # space is one, which is the only record a TeX engine leaves of it.
        rm_geometry.row_text(line)[0],
        statistics.mode(round(char["size"], 1) for char in line),
        # MODAL slant, for the same reason the size is modal: one
        # italicized word inside an upright line does not make the line
        # italic, and one upright glyph inside an italic heading does not
        # make it upright.
        statistics.mode(_font_is_italic(char["font"]) for char in line),
        # The MINIMUM x0, not the first character's: the grouping sorts
        # left-to-right, but a glyph with a negative left sidebearing can
        # still start marginally left of the one before it, and a left
        # edge that wanders by a fraction of a point across otherwise
        # identical lines would split one indent level into several.
        min(char["x0"] for char in line),
        _leading_block_text(line, minimum_gutter),
    )


def reconstruct_page_lines(
    chars: Sequence[PdfChar], *, minimum_gutter: float
) -> list[ReconstructedLine]:
    """Each reconstructed line, with the modal size and slant that drew it, and its left edge.

    `minimum_gutter` is a policy number in PDF points and is required rather
    than defaulted, matching `rm_geometry`'s own "policy arrives as an
    argument" contract: a gutter is a proportion of the PAGE, so only a
    caller holding the page width can state it. It decides `lead_text` and
    nothing else -- the grouping into lines is unchanged by it.

    The grouping predates structural heading detection: it was always
    computed here and then discarded when each line was collapsed to a
    string, which is why that feature needed no new extraction pass, only
    this return type.

    The size is the line's MODAL glyph size, not its maximum: a heading
    followed by a smaller trailing glyph (a footnote marker, a stray
    punctuation run at body size) would take the maximum away from what the
    line is actually set in.

    `rm_seams.read_pdf` deliberately keeps only `LTChar` leaves, discarding the `LTAnno` objects
    pdfminer synthesizes for inferred line breaks and word spaces. Reading
    order is therefore rebuilt from geometry alone -- and so are the word
    spaces a producer never drew, by `rm_geometry.row_text`, which this
    builder goes through. `rm_geometry.text_rows` is what rebuilds
    it -- lines top-to-bottom by a coarse y0 tolerance, glyphs within a line
    left-to-right by position.

    **This module used to carry its own copy of that grouping**, with the
    same tolerance and the same sort, and the two docstrings cross-referenced
    each other to say so. That is what a shared behavior looks like just
    before it drifts: one intra-row ordering defect had to be found twice and
    would have had to be fixed twice. A row is one thing, so one function
    decides what a row is; this module keeps only what is genuinely its own,
    which is what a line is MADE OF -- the text, the modal size, the modal
    slant, the left edge and the leading block.

    This is a coarse, single-column reading order by design: a genuinely
    multi-column page interleaves each column's same-row line into one
    reconstructed line rather than reading column-by-column. Column-aware
    ordering is `rm_traps.estimate_columns`' job, not this step's.
    """
    return [_build_line(line, minimum_gutter) for line in rm_geometry.text_rows(chars)]
