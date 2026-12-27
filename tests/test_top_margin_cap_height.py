"""The top margin is measured to the cap-height line, not to the top of the em box.

**The defect.** `tex_resume.pdf` and `typst_resume.pdf` both declare a
one-inch margin, and both reported `narrow_margin_top` VIOLATED at 0.98in.
pdfminer's glyph box is exactly one em tall and rests on the descender
line, so its top sits at `baseline + (1 + descent) * size` -- 0.806em above
the baseline for Computer Modern, 0.754em for Libertinus -- while the
tallest ordinary glyph, a capital, stops at the font's CAP HEIGHT: 0.686em
and 0.645em. The box overshoots the ink by about a ninth of an em, 1.6pt on
a 14.4pt name line, on every producer alike. TeX's `\\topskip` sets the
first baseline 10pt below the margin, and Typst's default `top-edge` puts
the cap height exactly on it, so both documents are set AT the margin and
were read as inside it.

**The rule.** The seam records each font's `CapHeight` and `Descent` from
its descriptor as pdfminer renders the glyph (the only moment the font
object is in hand) and gives every `PdfChar` a `cap_y1`: the y of the
cap-height line above that glyph's baseline. `rm_margins` measures the top
edge to `cap_y1`; the other three edges are unchanged, because the em box's
bottom IS the descender line and its sides are the advance box, both of
which are where the ink stops. A font that declares no `CapHeight` keeps
the em-box top (`cap_y1 == y1`), which is exactly the old reading.

**Why the cap height and not the descriptor's `Ascent`.** Ascent reserves
room for accents that no glyph on the line draws -- Libertinus declares
0.894em against a 0.645em capital -- so it is the wrong line for the same
reason the em box is.

**Measured, on the files in the tree** (the constants below):

    tex_resume.pdf     em box 0.9778in -> cap line 1.0017in  (was VIOLATED)
    typst_resume.pdf   em box 0.9782in -> cap line 1.0000in  (was VIOLATED)
    narrow_margin.pdf  em box 0.5000in -> cap line 0.5115in  (still VIOLATED)

The last row is the non-vacuous control: a genuinely narrow margin moves
by a hundredth of an inch and stays a violation by half an inch.
"""

from __future__ import annotations

import unittest

from typing import cast

from pdfminer.pdffont import PDFFont
from pdfminer.psparser import PSLiteral

from src import rm_ats_pipeline, rm_margins, rm_seams, rm_seams_fonts
from src.rm_model import Outcome
from src.rm_seams import PdfChar
from tests.ats_pages import _BODY_PT, _chars, _page
from tests.test_docx_undeclared_margins import CONVENTION_INCHES
from tests.test_producer_fixtures import FIXTURES, TEX_PDF, TYPST_PDF
from tests.test_producer_point_tolerance import CONVENTION_PT

#: Where each fixture's top margin lands measured to the cap line, in inches,
#: and how close the reading must come. TeX sits a sixth of a point inside
#: its inch (`\\topskip` minus the name's cap height); Typst sits ON it.
TEX_CAP_TOP_IN = 1.0017
TYPST_CAP_TOP_IN = 1.0000
NARROW_CAP_TOP_IN = 0.5115
CAP_TOP_TOLERANCE_IN = 0.0005

#: Libertinus Serif Bold, per Typst's own font descriptor: `CapHeight 645`
#: and `Descent -246` in thousandths of an em. The em box therefore overshoots
#: the cap line by `1 - 0.246 - 0.645` of the size, which is what the seam
#: must reproduce for every glyph of that font.
LIBERTINUS_BOLD_CAP_HEIGHT_EM = 0.645
LIBERTINUS_DESCENT_EM = -0.246

#: A hand-built page's geometry, in points: the margin line, and a first row
#: whose em box crosses it while its cap line sits exactly on it.
PAGE_HEIGHT_PT = 792.0
MARGIN_PT = 72.0
NARROW_PT = 36.0
OVERSHOOT_PT = 1.6


def _row_with_cap_line(
    *, cap_y1: float, y1: float, text: str = "Jordan Example"
) -> list[PdfChar]:
    """One row of body-sized glyphs whose em boxes top out at `y1` and cap lines at `cap_y1`."""
    chars = _chars(text, x0=MARGIN_PT, y0=y1 - _BODY_PT)
    for char in chars:
        char["y1"] = y1
        char["cap_y1"] = cap_y1
    return chars


class TestTheTopEdgeReadsTheCapLine(unittest.TestCase):
    """Hand-built: the em box crosses the margin, the cap line sits on it."""

    def test_the_top_margin_is_measured_to_the_cap_line(self) -> None:
        page = _page(
            _row_with_cap_line(
                cap_y1=PAGE_HEIGHT_PT - MARGIN_PT,
                y1=PAGE_HEIGHT_PT - MARGIN_PT + OVERSHOOT_PT,
            )
        )
        self.assertAlmostEqual(
            rm_margins.page_margins_in(page)["top"], CONVENTION_INCHES
        )

    def test_a_font_without_a_cap_height_keeps_the_em_box_reading(self) -> None:
        # The fallback IS the old behavior: `cap_y1 == y1` reads the box top.
        y1 = PAGE_HEIGHT_PT - MARGIN_PT + OVERSHOOT_PT
        page = _page(_row_with_cap_line(cap_y1=y1, y1=y1))
        self.assertAlmostEqual(
            rm_margins.page_margins_in(page)["top"], (PAGE_HEIGHT_PT - y1) / 72
        )

    def test_the_other_three_edges_are_unchanged(self) -> None:
        # Bottom, left and right still read the em box and the advance box:
        # a cap line far below the box top moves none of them.
        y1 = PAGE_HEIGHT_PT - MARGIN_PT + OVERSHOOT_PT
        boxed = rm_margins.page_margins_in(_page(_row_with_cap_line(cap_y1=y1, y1=y1)))
        capped = rm_margins.page_margins_in(
            _page(_row_with_cap_line(cap_y1=y1 - OVERSHOOT_PT, y1=y1))
        )
        for edge in ("bottom", "left", "right"):
            with self.subTest(edge=edge):
                self.assertEqual(capped[edge], boxed[edge])

    def test_the_attribution_names_the_row_whose_cap_line_is_highest(self) -> None:
        # Two rows: the first's em box reaches higher, the second's CAP LINE
        # does -- a taller font with a low cap height beside a small one set
        # tight to the margin. The row a reader must look at is the second.
        tall = _row_with_cap_line(
            cap_y1=PAGE_HEIGHT_PT - MARGIN_PT - 4.0,
            y1=PAGE_HEIGHT_PT - MARGIN_PT + 2.0,
            text="Tall box, low caps",
        )
        tight = _row_with_cap_line(
            cap_y1=PAGE_HEIGHT_PT - NARROW_PT,
            y1=PAGE_HEIGHT_PT - NARROW_PT + 1.0,
            text="Tight to the edge",
        )
        for char in tight:
            char["y0"] -= 40.0  # a separate row, below the first
            char["y1"] -= 40.0
            char["cap_y1"] -= 40.0
        # Keep `tight`'s cap line the higher one after that shift.
        for char in tight:
            char["cap_y1"] = PAGE_HEIGHT_PT - NARROW_PT
        attribution = rm_margins.tightest_margins_with_attribution_in(
            [_page(tall + tight)], min_gutter_share=0.06
        )
        self.assertEqual(attribution["top"].row_text, "Tight to the edge")
        self.assertAlmostEqual(attribution["top"].inches, NARROW_PT / 72)


class TestTheSeamRecordsTheCapLine(unittest.TestCase):
    """`cap_y1` comes from the font descriptor, per glyph, through the real seam."""

    def test_every_typst_glyph_carries_a_cap_line_below_its_box_top(self) -> None:
        pages, _ = rm_seams.read_pdf(TYPST_PDF)
        for char in pages[0]["chars"]:
            if char["text"].strip():
                with self.subTest(glyph=char["text"]):
                    self.assertLess(char["cap_y1"], char["y1"])

    def test_the_overshoot_is_the_descriptor_arithmetic(self) -> None:
        # The name line is Libertinus Serif Bold: box top minus cap line,
        # as a share of the size, is `1 + descent - cap_height` from the
        # descriptor the file itself carries.
        pages, _ = rm_seams.read_pdf(TYPST_PDF)
        name_glyph = max(pages[0]["chars"], key=lambda char: char["y1"])
        overshoot_em = (name_glyph["y1"] - name_glyph["cap_y1"]) / name_glyph["size"]
        self.assertAlmostEqual(
            overshoot_em,
            1.0 + LIBERTINUS_DESCENT_EM - LIBERTINUS_BOLD_CAP_HEIGHT_EM,
            places=3,
        )


class _FakeFont:
    """The three things `font_vertical_metrics` reads off a pdfminer font, and nothing else."""

    vscale = 0.001

    def __init__(self, cap_height: object, descent: float = -246.0) -> None:
        self.descriptor: dict[str, object] = {"CapHeight": cap_height}
        if cap_height is None:
            del self.descriptor["CapHeight"]
        self._descent = descent

    def get_descent(self) -> float:
        """Descent in em, the way pdfminer's `PDFFont.get_descent` scales it."""
        return self._descent * self.vscale


def _metrics(
    cap_height: object, descent: float = -246.0
) -> rm_seams_fonts.FontVerticalMetrics | None:
    """`font_vertical_metrics` over a fake font declaring `cap_height` (thousandths)."""
    return rm_seams_fonts.font_vertical_metrics(
        cast(PDFFont, _FakeFont(cap_height, descent))
    )


class TestTheDescriptorIsReadDefensively(unittest.TestCase):
    """`font_vertical_metrics` returns `None` -- the box reading -- for anything unusable.

    A malformed descriptor must never raise: `rm_ingest.ingest` is a
    `# fuzz-target`, and the descriptor is untrusted bytes like the rest of
    the file. Each case below is one guard, and the well-formed case at the
    end is the non-vacuous control that the guards are not refusing
    everything.
    """

    def test_a_missing_cap_height_reads_as_the_box(self) -> None:
        self.assertIsNone(_metrics(None))

    def test_a_non_numeric_cap_height_reads_as_the_box(self) -> None:
        # A literal or a string where a number belongs: what a hand-edited
        # or broken descriptor can carry.
        for junk in (PSLiteral("tall"), "645", True):
            with self.subTest(value=junk):
                self.assertIsNone(_metrics(junk))

    def test_a_non_positive_cap_height_reads_as_the_box(self) -> None:
        for value in (0, -100):
            with self.subTest(value=value):
                self.assertIsNone(_metrics(value))

    def test_a_cap_line_above_the_box_reads_as_the_box(self) -> None:
        # `cap_height > 1 + descent` would place the cap line ABOVE the em
        # box and read a margin wider than the box: no real font does it.
        self.assertIsNone(_metrics(900))

    def test_a_well_formed_descriptor_yields_both_fractions(self) -> None:
        metrics = _metrics(645)
        assert metrics is not None
        self.assertAlmostEqual(metrics.cap_height, LIBERTINUS_BOLD_CAP_HEIGHT_EM)
        self.assertAlmostEqual(metrics.descent, LIBERTINUS_DESCENT_EM)


class TestOnTheRealFiles(unittest.TestCase):
    """The two one-inch fixtures read as at the margin; the half-inch one does not."""

    def _top(self, path: object) -> float:
        pages, _ = rm_seams.read_pdf(path)  # type: ignore[arg-type]
        return rm_margins.page_margins_in(pages[0])["top"]

    def test_the_tex_top_margin_is_the_measured_cap_line_value(self) -> None:
        self.assertAlmostEqual(
            self._top(TEX_PDF), TEX_CAP_TOP_IN, delta=CAP_TOP_TOLERANCE_IN
        )

    def test_the_typst_top_margin_is_exactly_its_declared_inch(self) -> None:
        # Typst's `top-edge` default is the cap height, so the cap line of
        # its first row IS the margin, to the tolerance of a rounding.
        self.assertAlmostEqual(
            self._top(TYPST_PDF), TYPST_CAP_TOP_IN, delta=CAP_TOP_TOLERANCE_IN
        )

    def test_the_narrow_fixture_moves_a_hundredth_and_stays_narrow(self) -> None:
        top = self._top(FIXTURES / "narrow_margin.pdf")
        self.assertAlmostEqual(top, NARROW_CAP_TOP_IN, delta=CAP_TOP_TOLERANCE_IN)
        self.assertLess(top, CONVENTION_INCHES)

    def test_both_one_inch_documents_pass_the_top_check_end_to_end(self) -> None:
        for path in (TEX_PDF, TYPST_PDF):
            report = rm_ats_pipeline.build_ats_report(
                path,
                min_font_size=CONVENTION_PT,
                min_margin_inches=CONVENTION_INCHES,
                check_overrides={},
            )
            rows = {finding.check_id: finding for finding in report.findings}
            with self.subTest(fixture=path.name):
                self.assertIs(rows["narrow_margin_top"].outcome, Outcome.CLEAN)


if __name__ == "__main__":
    unittest.main()
