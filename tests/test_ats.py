"""`rm_ats`'s measured quantities: recovery, columns, typography and its findings.

The specification's own tests are included verbatim. Several of them assert
that nothing is reported -- `find_hidden_text(...) == []`,
`margin_findings(...) == []`, `measure_typography([]).applicable is False` --
and every one of those passes against a subject that ALWAYS returns
empty/False. So each is paired here with a sibling in the same class driving
the SAME function to the opposite result, and each pairing was checked by
deliberate mutation (break the subject, watch the negative test go red,
restore).

Page data here is built by hand rather than read from a file: `rm_ats` is a
pure stage that never opens anything, so a `PdfPage` dict is the whole input
surface. The committed fixtures are exercised separately, in
`test_ats_fixtures.py`, which is what proves the seam's contract matches
these hand-built shapes.

This file holds the checks that read a *number* off a page. The checks that
read its *content* -- hidden text, links and the trap set -- are in
`test_ats_content.py`, and the page builders both drive are in `ats_pages.py`;
one file could not hold all three and stay inside the repo-wide 500-line cap.

**`margin_findings` itself moved on again, to `test_ats_margins.py`**
(margin-overhang task), once adding page/row attribution pushed this file
past the cap a second time. The seam is the same "measurement vs. finding"
one `test_ats_fixtures.py`'s own docstring already draws: what stays here is
`measure_typography`'s own OUTPUT (body size, histogram, page size, the raw
`margins_in`/`margin_attribution` numbers); what moved is everything about
turning that output into `AtsFinding` rows -- violations, passes,
not-measured rows, and the MEASURED/DECLARED provenance-wording split.
"""

from __future__ import annotations

import unittest

from src import rm_ats
from src.rm_model import MarginSource, Severity
from tests.ats_pages import (
    SHIPPED_TYPOGRAPHY_SEVERITIES,
    TYPOGRAPHY_ALL_ENABLED,
    _BODY_PT,
    _chars,
    _page,
    _page_with_black_text,
    _page_with_text_at,
)


class TestParsability(unittest.TestCase):
    """Measured, never a weighted score invented from guessed penalties."""

    def test_ratio_has_a_real_denominator(self) -> None:
        result = rm_ats.measure_parsability(80, 100, {"contact": True}, measurable=True)
        # `measurable=True` guarantees a number; the assert makes that
        # guarantee visible to the type checker rather than assumed.
        assert result.extractable_ratio is not None
        self.assertAlmostEqual(result.extractable_ratio, 0.8)

    def test_empty_document_does_not_divide_by_zero(self) -> None:
        self.assertEqual(
            rm_ats.measure_parsability(0, 0, {}, measurable=True).extractable_ratio, 0.0
        )

    def test_blocks_found_is_carried_through_unchanged(self) -> None:
        blocks = {"contact": True, "experience": False}
        self.assertEqual(
            rm_ats.measure_parsability(1, 2, blocks, measurable=True).blocks_found,
            blocks,
        )

    def test_a_fully_recovered_document_scores_one(self) -> None:
        # The discriminating half of the divide-by-zero test: a function that
        # always returned 0.0 would pass THAT one and fail this.
        self.assertEqual(
            rm_ats.measure_parsability(50, 50, {}, measurable=True).extractable_ratio,
            1.0,
        )


class TestCharRecovery(unittest.TestCase):
    """`(cid:N)` is pdfminer saying the glyph decoded to nothing usable."""

    def test_ordinary_text_is_fully_recoverable(self) -> None:
        pages = [_page(_chars("Analyst", x0=72.0, y0=700.0))]
        self.assertEqual(rm_ats.measure_char_recovery(pages), (7, 7))

    def test_unmapped_glyph_codes_do_not_count_as_extractable(self) -> None:
        chars = _chars("ab", x0=72.0, y0=700.0)
        chars[0]["text"] = "(cid:14)"
        self.assertEqual(rm_ats.measure_char_recovery([_page(chars)]), (1, 2))

    def test_a_document_with_no_pages_recovers_nothing(self) -> None:
        self.assertEqual(rm_ats.measure_char_recovery([]), (0, 0))


class TestTypographyApplicability(unittest.TestCase):
    """A check that quietly passes when it did not run is worse than no check."""

    def test_plain_text_input_is_not_applicable(self) -> None:
        self.assertFalse(rm_ats.measure_typography([]).applicable)

    def test_a_pdf_page_is_applicable(self) -> None:
        # The discriminating half: a function hardcoding applicable=False would
        # pass the test above and fail this one.
        self.assertTrue(rm_ats.measure_typography(_page_with_black_text()).applicable)

    def test_a_page_of_only_whitespace_has_no_body_size(self) -> None:
        pages = [_page(_chars("   ", x0=72.0, y0=700.0))]
        self.assertIsNone(rm_ats.measure_typography(pages).min_body_pt)


class TestTypographyMeasurement(unittest.TestCase):
    """Sizes, histogram and margins, all read off the characters themselves."""

    def test_min_body_pt_is_the_smallest_size_body_text_actually_uses(self) -> None:
        chars = _chars("Analyst, Example Corp", x0=72.0, y0=700.0, size=9.0)
        chars.extend(_chars("Delivered reporting", x0=72.0, y0=680.0, size=12.0))
        measured = rm_ats.measure_typography([_page(chars)]).min_body_pt
        assert measured is not None  # a None body size is itself the failure
        self.assertAlmostEqual(measured, 9.0)

    def test_a_lone_decorative_glyph_does_not_set_the_body_size(self) -> None:
        # A single 4pt superscript is not "the body font"; the dominant-size
        # share is what keeps it out of the answer.
        chars = _chars("Analyst, Example Corp, a whole body line", x0=72.0, y0=700.0)
        chars.extend(_chars("1", x0=300.0, y0=708.0, size=4.0))
        measured = rm_ats.measure_typography([_page(chars)]).min_body_pt
        assert measured is not None  # a None body size is itself the failure
        self.assertAlmostEqual(measured, _BODY_PT)

    def test_the_histogram_counts_characters_per_size(self) -> None:
        typo = rm_ats.measure_typography([_page(_chars("abcd", x0=72.0, y0=700.0))])
        self.assertEqual(typo.body_pt_histogram, {"11.0": 4})

    def test_page_size_is_reported_in_inches(self) -> None:
        typo = rm_ats.measure_typography(_page_with_black_text())
        self.assertEqual(typo.page_size_in, (8.5, 11.0))

    def test_margins_are_the_gap_between_the_page_box_and_the_text(self) -> None:
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))
        self.assertAlmostEqual(typo.margins_in["left"], 0.25)

    def test_the_tightest_margin_across_pages_is_the_one_reported(self) -> None:
        pages = _page_with_text_at(x0=144.0) + _page_with_text_at(x0=18.0)
        self.assertAlmostEqual(
            rm_ats.measure_typography(pages).margins_in["left"], 0.25
        )

    def test_a_page_with_no_text_contributes_no_margins(self) -> None:
        self.assertEqual(rm_ats.measure_typography([_page([])]).margins_in, {})

    def test_margin_attribution_names_the_row_responsible(self) -> None:
        # `1` at the end is `tied_rows`: a single-row page has no tie
        # (`rm_typography_catalog.margin_row_note`'s own docstring covers
        # what `> 1` would mean).
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))
        self.assertEqual(typo.margin_attribution["left"], (1, "Jordan Example", 1))

    def test_margin_attribution_follows_the_tightest_page_not_the_first(self) -> None:
        # Mutation #2's proof at the `Typography` level: the narrower left
        # margin -- and so the attributed page -- sits on the SECOND page.
        pages = _page_with_text_at(x0=144.0) + _page_with_text_at(x0=18.0)
        self.assertEqual(
            rm_ats.measure_typography(pages).margin_attribution["left"],
            (2, "Jordan Example", 1),
        )

    def test_measured_margins_carry_measured_provenance(self) -> None:
        # `margin_source` is what lets a report say WHICH question a margin
        # number answers (this task) -- the PDF path always measures.
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))
        # assertIs, not assertEqual: `MarginSource.MEASURED == BasisKind.
        # MEASURED` is True (both are `StrEnum` members with the value
        # "measured"), so an equality check would pass against the wrong
        # enum entirely -- identity is what actually pins the type.
        self.assertIs(typo.margin_source, MarginSource.MEASURED)


class TestFontSize(unittest.TestCase):
    """The other named, overridable typography convention -- always reports."""

    def test_body_text_below_the_threshold_is_a_finding(self) -> None:
        chars = _chars("Analyst, Example Corp", x0=72.0, y0=700.0, size=8.0)
        typo = rm_ats.measure_typography([_page(chars)])
        findings = rm_ats.font_size_findings(
            typo,
            min_font_size=10.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertEqual([f.check_id for f in findings], ["small_body_font"])
        self.assertEqual(findings[0].configured_severity, Severity.WARN)
        self.assertTrue(findings[0].applicable)
        self.assertEqual(findings[0].observed, 8.0)
        self.assertEqual(findings[0].threshold, 10.0)

    def test_body_text_at_the_threshold_is_a_measured_pass(self) -> None:
        # EXACTLY on the threshold, not merely above it: at 10.0 this test stays
        # green when `>=` is mutated to `>`, so it would pin nothing that its own
        # name claims to pin.
        typo = rm_ats.measure_typography(_page_with_black_text())  # 11pt
        findings = rm_ats.font_size_findings(
            typo,
            min_font_size=11.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertEqual([f.check_id for f in findings], ["small_body_font"])
        self.assertEqual(findings[0].configured_severity, Severity.INFO)
        self.assertTrue(findings[0].applicable)

    def test_a_document_with_no_measurable_body_reports_not_measured(self) -> None:
        typo = rm_ats.measure_typography([])
        findings = rm_ats.font_size_findings(
            typo,
            min_font_size=10.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertEqual([f.check_id for f in findings], ["small_body_font"])
        self.assertFalse(findings[0].applicable)


if __name__ == "__main__":
    unittest.main()
