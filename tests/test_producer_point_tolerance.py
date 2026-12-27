"""The 0.1pt size rounding absorbs the TeX/PostScript point difference. Do not tighten it.

`rm_geometry.size_histogram` rounds every glyph size to a tenth of a point.
Its docstring explains why WHITESPACE is excluded but never why the sizes
are rounded, so the tolerance reads as a tidying detail. It is not: it is
what stops a whole class of producer from failing a threshold it actually
meets.

**The measurement behind this file.** The same invented CV was rendered
through five independent producers -- reportlab, pdfTeX, XeTeX, LuaTeX and
Chrome's Skia -- and their glyph sizes read back with `pdfminer`:

    reportlab  11pt document -> 11.0     exactly
    Chrome     11pt document -> 10.995
    pdfTeX     11pt document -> 10.9091
    pdfTeX     10pt document ->  9.9626   <-- BELOW a 10.0pt threshold

TeX's point is 1/72.27 inch; PostScript's is 1/72. A TeX document therefore
renders 0.374% smaller than its nominal size, and a LaTeX CV that says
`10pt` measures 9.9626pt. Compared raw against the shipped 10.0pt
convention that is a violation -- of a document that is set at exactly the
size the convention asks for. The rounding is what makes the check agree
with the author's intent instead of with a unit conversion.

**The tolerance is sufficient for every realistic body size, not just this
one.** The gap is 0.374% of the nominal size, and rounding to a tenth
absorbs anything under 0.05pt, so it holds while `size * 0.00374 < 0.05` --
i.e. below about 13.4pt. Every body-text size is far under that; the
headings that exceed it are not what `small_body_font` reads.

These are pure unit tests over the measured constants, and they stay that
way: the finding is numeric, so the regression is numeric, and a page built
by `tests/ats_pages.py` reaches it in microseconds without a parser.

**A pdfTeX fixture IS now committed**, and `tests/test_producer_fixtures.py`
reads `TEX_TEN_POINT` straight out of it -- so the constant below is no
longer only a number recorded in prose. This file used to say no such
fixture could exist because a pdfTeX PDF embeds a live `CreationDate`; that
was measured again and is wrong. `SOURCE_DATE_EPOCH` fixes it, provided
`FORCE_SOURCE_DATE` is set too, which is what pdfTeX actually reads.

Chrome remains excluded, on the ground that survived re-measurement: its
`Creator` string embeds the OS and browser version, which is
environment-identifying, and it auto-updates.
"""

from __future__ import annotations

import unittest

from src import rm_ats, rm_geometry
from src.rm_seams import PdfPage
from tests.ats_pages import _chars, _page

#: Measured with `pdfminer`, not derived: what pdfTeX actually emits for a
#: document whose class option says `10pt`. The nominal-to-rendered ratio is
#: 72/72.27, and this is that ratio applied to 10.
TEX_TEN_POINT = 9.9626

#: The shipped `min_font_size` convention the above must not fall foul of.
CONVENTION_PT = 10.0


def _page_of(size: float) -> PdfPage:
    """One page of body text set entirely at `size`.

    Built through `tests/ats_pages.py`, the shared builder every other
    `rm_geometry` suite uses, so these tests cannot drift from the page
    shape the rest of the corpus asserts against.
    """
    return _page(_chars("body text at one size", x0=72.0, y0=700.0, size=size))


class TestTexPointDifferenceIsAbsorbed(unittest.TestCase):
    """A LaTeX document set at the convention must not read as below it."""

    def test_a_tex_ten_point_document_rounds_up_to_the_convention(self) -> None:
        histogram = rm_geometry.size_histogram([_page_of(TEX_TEN_POINT)])
        self.assertEqual(list(histogram), [CONVENTION_PT])

    def test_and_therefore_does_not_read_as_below_the_convention(self) -> None:
        # The consequence, stated as the check itself sees it: this is the
        # false `small_body_font` violation the rounding prevents.
        histogram = rm_geometry.size_histogram([_page_of(TEX_TEN_POINT)])
        measured = rm_ats.min_body_pt_from_histogram(histogram)
        assert measured is not None
        self.assertGreaterEqual(measured, CONVENTION_PT)

    def test_the_raw_value_really_is_below_it(self) -> None:
        # Non-vacuousness: without the rounding the two assertions above
        # would be claims about nothing. The unrounded measurement IS a
        # violation, which is exactly why the rounding matters.
        self.assertLess(TEX_TEN_POINT, CONVENTION_PT)


class TestGenuinelySmallTextStillFails(unittest.TestCase):
    """The tolerance must not swallow a real violation."""

    def test_a_nine_point_document_is_still_below_the_convention(self) -> None:
        # The paired opposite: 9.0pt is a real 1pt shortfall, an order of
        # magnitude past the 0.0374pt the unit difference can explain, so it
        # must survive the rounding as a violation.
        histogram = rm_geometry.size_histogram([_page_of(9.0)])
        measured = rm_ats.min_body_pt_from_histogram(histogram)
        assert measured is not None
        self.assertLess(measured, CONVENTION_PT)

    def test_the_tolerance_is_a_twentieth_of_a_point_not_more(self) -> None:
        # Pins the SIZE of the tolerance, which is what a future change to
        # the rounding would move. 9.94 is beyond half a tenth below 10.0,
        # so it must round DOWN and stay a violation.
        histogram = rm_geometry.size_histogram([_page_of(9.94)])
        self.assertEqual(list(histogram), [9.9])


if __name__ == "__main__":
    unittest.main()
