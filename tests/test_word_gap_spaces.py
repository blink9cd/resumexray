"""A gap wide enough to be a word space IS one, even when no producer drew a glyph for it.

**The defect.** `rm_seams.read_pdf` keeps pdfminer's `LTChar` leaves and
discards the `LTAnno` whitespace it synthesizes from gaps -- a recorded
decision whose known cost was a heading fused to the body row beside it.
The Typst fixture, as a control beside the pdfTeX one, showed the cost
nobody had measured: a TeX engine sets inter-word glue as a POSITION and
draws no space glyph at all, so `tex_resume.pdf` reached `normalize` as
`Builtthereportingpipelinethreeteamsnowplanagainst` and `quality` graded
it as one misspelled proper noun with no verb. Every other producer
measured draws a space glyph, which is why two corpora never saw it. The
same shape recurs on every engine at the fill before a right-aligned date
(`\\hfill`, `#h(1fr)`): `Example Corp2021-2026`.

**The rule.** `rm_geometry.row_text` now reads the horizontal gap between
consecutive glyphs on a row and inserts one space where it exceeds
`WORD_GAP_EM` times the following glyph's size, unless a drawn space
already sits on either side of it. The space is OWNED by the glyph before
the gap in the ownership map, so a regex match over the text still slices
back to real bounding boxes.

**The threshold is measured, then chosen between two floors.** The gap
between adjacent glyphs, as a share of the following glyph's size, was
histogrammed across the committed fixtures and 150 real résumés from the
occupation corpus (668,537 letter-to-letter pairs):

    pdfTeX      intra-word gaps at 0.00 +/- 0.05em; inter-word at 0.35-0.40em;
                the date fill at 1.35em and above -- nothing in between
    Typst       every gap 0.00 (spaces are glyphs); only the two fills wider
    reportlab   every gap exactly 0.00
    real corpus 96.7% NEGATIVE (the builder tracks its text tight), 3.3% at
                0.00, and 17 pairs in 150 documents at 0.35-0.45em

Every producer leaves the band from 0.05em to 0.35em EMPTY, so the corpus
cannot discriminate inside it and the choice rests on two known floors:
CSS `letter-spacing` and TeX `\\addtolength{\\tracking}` habitually sit at
0.1em, which must stay inside the word, and TeX's inter-word glue can
SHRINK to 0.222em under a tight justification, which must still read as a
space. 0.15em is the geometric midpoint of the two, and pdfminer's own
`word_margin` default (0.1 of the glyph's larger dimension, about 0.11em)
sits just below it. The threshold is pinned both ways below.
"""

from __future__ import annotations

import unittest

from src import rm_geometry, rm_ingest
from src.rm_seams import PdfChar
from tests.ats_pages import _ADVANCE, _BODY_PT, _chars
from tests.test_producer_fixtures import TEX_PDF, TYPST_PDF

#: A gap one hundredth of an em either side of the threshold, so the pair
#: pins the SIZE of the rule and not merely its existence.
JUST_ABOVE_EM = rm_geometry.WORD_GAP_EM + 0.01
JUST_BELOW_EM = rm_geometry.WORD_GAP_EM - 0.01

#: The measured shapes from the module docstring, in em.
TEX_INTER_WORD_EM = 0.35
TEX_SHRUNK_INTER_WORD_EM = 0.222
TRACKING_EM = 0.1
KERN_EM = 0.05
DATE_FILL_EM = 10.0


def _row(*segments: tuple[str, float]) -> list[PdfChar]:
    """Glyphs for each `(text, gap_before_em)` segment laid out on one row.

    The first segment's gap is ignored. Each later segment starts
    `gap_before_em` times the body size after the previous glyph's right
    edge, which is exactly the quantity `row_text` measures.
    """
    chars: list[PdfChar] = []
    x0 = 72.0
    for text, gap_em in segments:
        if chars:
            x0 = chars[-1]["x1"] + gap_em * _BODY_PT
        chars.extend(_chars(text, x0=x0, y0=700.0))
    return chars


class TestAPositionedSpaceBecomesASpace(unittest.TestCase):
    """The pdfTeX shape: words set apart by position alone."""

    def test_an_inter_word_gap_reads_as_a_space(self) -> None:
        text, _ = rm_geometry.row_text(
            _row(("Senior", 0.0), ("Analyst", TEX_INTER_WORD_EM))
        )
        self.assertEqual(text, "Senior Analyst")

    def test_the_tightest_justified_tex_space_still_reads_as_one(self) -> None:
        # TeX's inter-word glue shrinks to 0.222em under a tight line; the
        # threshold has to sit below that or a justified paragraph fuses at
        # exactly its tightest lines.
        text, _ = rm_geometry.row_text(
            _row(("Senior", 0.0), ("Analyst", TEX_SHRUNK_INTER_WORD_EM))
        )
        self.assertEqual(text, "Senior Analyst")

    def test_the_fill_before_a_right_aligned_date_reads_as_a_space(self) -> None:
        # The shape every engine shares: `\\hfill` and `#h(1fr)` draw nothing.
        text, _ = rm_geometry.row_text(
            _row(("Example Corp", 0.0), ("2021", DATE_FILL_EM))
        )
        self.assertEqual(text, "Example Corp 2021")

    def test_the_synthesized_space_is_owned_by_the_glyph_before_the_gap(self) -> None:
        # The ownership map is what lets a regex match slice back to boxes;
        # a space that came from no glyph is credited to the one whose
        # right edge the gap follows, so every index still points at a glyph.
        row = _row(("Senior", 0.0), ("Analyst", TEX_INTER_WORD_EM))
        text, owners = rm_geometry.row_text(row)
        self.assertEqual(len(owners), len(text))
        space = text.index(" ")
        self.assertEqual(owners[space], len("Senior") - 1)
        for index, code_point in enumerate(text):
            if index != space:
                with self.subTest(index=index):
                    self.assertIn(code_point, row[owners[index]]["text"])


class TestKerningAndTrackingStayInsideTheWord(unittest.TestCase):
    """A gap narrower than a word space is letter spacing, not a boundary."""

    def test_a_kern_sized_gap_inserts_nothing(self) -> None:
        text, _ = rm_geometry.row_text(_row(("Sen", 0.0), ("ior", KERN_EM)))
        self.assertEqual(text, "Senior")

    def test_a_tracked_heading_stays_one_word(self) -> None:
        # `letter-spacing: 0.1em` and TeX's usual tracking both sit here.
        text, _ = rm_geometry.row_text(
            _row(("E", 0.0), ("X", TRACKING_EM), ("P", TRACKING_EM))
        )
        self.assertEqual(text, "EXP")

    def test_an_overlapping_glyph_inserts_nothing(self) -> None:
        # A negative gap: a glyph with a negative left sidebearing, or a
        # producer that tracks its text tight (96.7% of the real corpus).
        text, _ = rm_geometry.row_text(_row(("Sen", 0.0), ("ior", -0.1)))
        self.assertEqual(text, "Senior")


class TestTheThresholdIsPinnedBothWays(unittest.TestCase):
    """The size of the rule, one hundredth of an em either side."""

    def test_just_above_the_threshold_is_a_space(self) -> None:
        text, _ = rm_geometry.row_text(_row(("a", 0.0), ("b", JUST_ABOVE_EM)))
        self.assertEqual(text, "a b")

    def test_just_below_the_threshold_is_not(self) -> None:
        text, _ = rm_geometry.row_text(_row(("a", 0.0), ("b", JUST_BELOW_EM)))
        self.assertEqual(text, "ab")

    def test_the_threshold_scales_with_the_following_glyph_size(self) -> None:
        # The rule is in em, so a heading's gap is judged against the
        # heading's size and a footnote's against the footnote's.
        big = _chars("a", x0=72.0, y0=700.0, size=2 * _BODY_PT)
        gap_pt = JUST_ABOVE_EM * _BODY_PT  # a space for body text...
        small_after = _chars("b", x0=big[-1]["x1"] + gap_pt, y0=700.0, size=_BODY_PT)
        # ...and it IS one here, because the following glyph is body-sized.
        self.assertEqual(rm_geometry.row_text(big + small_after)[0], "a b")
        big_after = _chars("b", x0=big[-1]["x1"] + gap_pt, y0=700.0, size=2 * _BODY_PT)
        # ...but not here, where the same points are under an em of a
        # glyph twice the size.
        self.assertEqual(rm_geometry.row_text(big + big_after)[0], "ab")


class TestADrawnSpaceIsNotDoubled(unittest.TestCase):
    """Producers that draw a space glyph keep exactly the spaces they drew."""

    def test_a_drawn_space_between_contiguous_glyphs_stays_one_space(self) -> None:
        text, owners = rm_geometry.row_text(_chars("Senior Analyst", x0=72.0, y0=700.0))
        self.assertEqual(text, "Senior Analyst")
        self.assertEqual(len(owners), len(text))

    def test_a_stretched_drawn_space_is_not_followed_by_a_second(self) -> None:
        # Justification that positions the next word past a drawn space:
        # the gap is beside a space glyph already, so it adds nothing.
        row = _chars("Senior ", x0=72.0, y0=700.0)
        row += _chars(
            "Analyst", x0=row[-1]["x1"] + TEX_INTER_WORD_EM * _BODY_PT, y0=700.0
        )
        text, _ = rm_geometry.row_text(row)
        self.assertEqual(text, "Senior Analyst")

    def test_a_reportlab_page_is_unchanged(self) -> None:
        # Contiguous boxes are what every drawn-space producer measures as
        # (0.00em on all 350 pairs of `simple.pdf`), so the fixture builder's
        # own layout must round-trip exactly.
        sentence = "Built the reporting pipeline three teams now plan against."
        text, _ = rm_geometry.row_text(_chars(sentence, x0=72.0, y0=700.0))
        self.assertEqual(text, sentence)
        self.assertEqual(_ADVANCE, _chars("x", x0=0.0, y0=0.0)[0]["x1"])


class TestTheTexFixtureReadsAsWords(unittest.TestCase):
    """End to end, on the file that found it: a LaTeX résumé's words are words."""

    def test_the_tex_body_reaches_ingest_as_separate_words(self) -> None:
        parse = rm_ingest.ingest(TEX_PDF)
        self.assertIn(
            "Built the reporting pipeline three teams now plan against.", parse.text
        )
        self.assertIn("Senior Analyst, Example Corp 2021", parse.text)

    def test_the_typst_date_fill_reads_as_a_space_too(self) -> None:
        parse = rm_ingest.ingest(TYPST_PDF)
        self.assertIn("Senior Analyst, Example Corp 2021", parse.text)


if __name__ == "__main__":
    unittest.main()
