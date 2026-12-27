"""`rm_margins.tightest_margins_with_attribution_in`: naming the row, not just the gap.

`rm_ats.measure_typography` already reduces every character on every page to
four numbers (`tightest_margins_in`); this is the companion that keeps the
row responsible for each number instead of throwing it away, so a later
stage (`rm_ats.margin_findings`, tested in `test_ats_margins.py`) can quote
it. Page data is hand-built, the same way `ats_pages.py`'s builders and
every `rm_ats`/`rm_geometry` suite already does: `rm_geometry` is a pure
stage that never opens a file, so a `PdfPage` dict is its whole input
surface -- except the two-column tests below, which read a real fixture
because the defect they pin was found ONLY on real
`pdfminer` output: a hand-built page's characters touch exactly, so the
synthetic builder can't reproduce the ordinary inter-glyph gaps that made
`occupied_spans` alone the wrong tool.

`min_gutter_share` is `MIN_GUTTER_PAGE_SHARE` throughout -- the SAME
constant `rm_ats.measure_typography` passes in production and
`rm_trap_measures.estimate_columns` uses for the `multi_column` trap, so
these tests exercise the real policy value rather than an invented one.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from pathlib import Path

from src import rm_margins, rm_seams
from src.rm_seams import PdfPage
from src.rm_trap_measures import MIN_GUTTER_PAGE_SHARE
from tests.ats_pages import _chars, _page, _page_with_text_at

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _attribution_in(
    pages: Sequence[PdfPage],
) -> dict[str, rm_margins.MarginAttribution]:
    """`tightest_margins_with_attribution_in`, pinned to the real policy gutter share."""
    return rm_margins.tightest_margins_with_attribution_in(
        pages, min_gutter_share=MIN_GUTTER_PAGE_SHARE
    )


class TightestMarginsWithAttributionTests(unittest.TestCase):
    """The value each edge reports, paired with the page and row that produced it."""

    def test_no_pages_names_nothing(self) -> None:
        self.assertEqual(_attribution_in([]), {})

    def test_a_page_with_no_text_contributes_no_attribution(self) -> None:
        # Mirrors `page_margins_in`'s own EMPTY-dict convention for a page
        # that drew no characters at all -- the discriminating case is
        # `test_a_single_row_names_itself` below, which proves this is not
        # simply "the function always returns {}".
        self.assertEqual(_attribution_in([_page([])]), {})

    def test_a_single_row_names_itself(self) -> None:
        page = _page_with_text_at(x0=18.0)[0]  # 0.25in left margin
        result = _attribution_in([page])
        attribution = result["left"]
        self.assertAlmostEqual(attribution.inches, 0.25, places=4)
        self.assertEqual(attribution.page, 1)
        self.assertEqual(attribution.row_text, "Jordan Example")
        self.assertEqual(attribution.tied_rows, 1)

    def test_the_tightest_page_is_named_even_when_it_is_not_the_first(self) -> None:
        # The multi-page proof mutation #2 (always report page 1) needs: the
        # narrower margin -- and therefore the winning attribution -- sits on
        # the SECOND page, not the first.
        pages = _page_with_text_at(x0=144.0) + _page_with_text_at(x0=18.0)
        result = _attribution_in(pages)
        self.assertEqual(result["left"].page, 2)
        self.assertEqual(result["left"].row_text, "Jordan Example")

    def test_right_edge_is_attributed_to_the_row_reaching_furthest_right(self) -> None:
        # Mutation #1's proof: swapping the right edge's selection to the
        # MINIMUM x1 (the short row) instead of the maximum (the long row)
        # must flip which row_text comes back.
        chars = _chars("Short", x0=72.0, y0=700.0)
        chars.extend(
            _chars("A considerably longer second line of body text", x0=72.0, y0=680.0)
        )
        page = _page(chars)
        result = _attribution_in([page])
        self.assertEqual(
            result["right"].row_text,
            "A considerably longer second line of body text",
        )

    def test_left_edge_is_attributed_to_the_row_reaching_furthest_left(self) -> None:
        # The paired half of the right-edge test above: left tightens toward
        # the MINIMUM x0, the opposite extreme from right's maximum x1.
        chars = _chars("Deep", x0=18.0, y0=700.0)
        chars.extend(_chars("Shallow", x0=72.0, y0=680.0))
        page = _page(chars)
        result = _attribution_in([page])
        self.assertEqual(result["left"].row_text, "Deep")

    def test_a_tie_within_one_page_is_broken_by_the_first_row_encountered(self) -> None:
        # Two rows reach the identical extreme on both edges (same x0, same
        # x1); the topmost -- first in `text_rows`' own order -- must win,
        # not whichever happens to sort last in a dict. This IS a mass tie
        # (both rows reach equally far), so `tied_rows`
        # must say 2, not silently pick a winner and forget the runner-up.
        chars = _chars("AAAA", x0=72.0, y0=700.0)
        chars.extend(_chars("BBBB", x0=72.0, y0=650.0))
        page = _page(chars)
        result = _attribution_in([page])
        self.assertEqual(result["left"].row_text, "AAAA")
        self.assertEqual(result["left"].tied_rows, 2)
        self.assertEqual(result["right"].row_text, "AAAA")
        self.assertEqual(result["right"].tied_rows, 2)

    def test_a_tie_across_pages_is_broken_by_the_earlier_page(self) -> None:
        # The within-page tie-break above says nothing
        # about ORDER ACROSS PAGES. Both pages' only row starts at the same
        # x0, so this is a genuine two-way tie spanning two pages -- the
        # earlier page must win the named row, and the count must still be 2.
        page1 = _page(_chars("Page One Row", x0=72.0, y0=700.0))
        page2 = _page(_chars("Page Two Row", x0=72.0, y0=700.0))
        result = _attribution_in([page1, page2])
        self.assertEqual(result["left"].page, 1)
        self.assertEqual(result["left"].row_text, "Page One Row")
        self.assertEqual(result["left"].tied_rows, 2)

    def test_a_unique_culprit_reports_a_tied_rows_count_of_one(self) -> None:
        # The discriminating half of the two tie tests above: an edge with
        # exactly one row reaching its extreme must not be reported as tied.
        chars = _chars("Short", x0=72.0, y0=700.0)
        chars.extend(
            _chars("A considerably longer second line of body text", x0=72.0, y0=680.0)
        )
        page = _page(chars)
        result = _attribution_in([page])
        self.assertEqual(result["right"].tied_rows, 1)

    def test_every_edge_agrees_with_tightest_margins_in_on_the_number(self) -> None:
        # The anti-drift guard: this function computes its numbers
        # independently of `tightest_margins_in` (per-row, not per-page
        # union), so nothing enforces agreement except this test. A
        # disagreement here means the geometry itself changed, which the
        # margin-overhang task must never do.
        pages = _page_with_text_at(x0=144.0) + _page_with_text_at(x0=18.0)
        tightest = rm_margins.tightest_margins_in(pages)
        attributed = _attribution_in(pages)
        for edge in ("top", "bottom", "left", "right"):
            self.assertAlmostEqual(
                attributed[edge].inches, tightest[edge], places=9, msg=edge
            )


class TwoColumnAttributionTests(unittest.TestCase):
    """A two-column row's quote must not splice both columns.

    `text_rows` groups purely by y-proximity, so one "row" on
    `two_column_resume.pdf` legitimately spans BOTH columns at the same
    visual height. Quoting the whole row concatenates them with no
    separator -- the sidebar's contact email runs directly into the main
    column's job title, found by probe -- a string nothing in the source
    document reads as one run, and therefore unsearchable by the reader the
    feature exists to help. `row_text` must instead stop at the gutter.

    Both expected values below were confirmed by a direct probe against the
    committed fixture, the same way `test_ats_fixtures.py` pins real-fixture
    numbers rather than a hand-built approximation.
    """

    @staticmethod
    def _pages() -> list[PdfPage]:
        pages, _ = rm_seams.read_pdf(FIXTURES / "two_column_resume.pdf")
        return pages

    def test_the_right_edge_quotes_only_its_own_column(self) -> None:
        result = _attribution_in(self._pages())
        # The row responsible for the tightest right margin pairs the
        # sidebar's contact email with the main column's job title/dates on
        # the same visual line; the extremal character sits in the RIGHT
        # (main) column, so only that column's text may appear -- a
        # genuine unique culprit, `tied_rows == 1`.
        attribution = result["right"]
        self.assertEqual(
            attribution.row_text, "Senior Analyst, Example Corp -- 2021-2026"
        )
        self.assertEqual(attribution.tied_rows, 1)
        self.assertNotIn("jordan.example@example.com", attribution.row_text)

    def test_the_left_edge_quotes_only_its_own_column(self) -> None:
        result = _attribution_in(self._pages())
        # The left edge is a MASS TIE: the sidebar column starts at the
        # identical x0 on 12 of the page's 13 rows, so
        # `tied_rows` must say 12, not 1 -- and the named row's own text
        # must still stop at the gutter rather than spilling into
        # "EXPERIENCE", the main column's text on that same first row.
        attribution = result["left"]
        self.assertEqual(attribution.row_text, "Jordan Example")
        self.assertEqual(attribution.tied_rows, 12)
        self.assertNotIn("EXPERIENCE", attribution.row_text)


if __name__ == "__main__":
    unittest.main()
