"""The merged CHECKS table: one row per finding, its STATUS and OBSERVED columns.

Its own module rather than more of `test_report_ats.py`, mirroring the seam
`test_report_ats_applicable.py` already used for the same reason (that
suite's own docstring): the CHECKS table is a big enough addition to carry
its own suite rather than crowd an already-large one. It drives the table
both through `ra_report.render` end to end (`rm_report_ats.py`'s own
dispatch contract) AND directly against `rm_report_ats_checks`, the leaf
module the table's own builders live in (split off `rm_report_ats.py` for
the identical file-length reason once this table pushed it over the cap).

**The merged DETAIL line beneath a row is `test_report_ats_detail_line.py`**,
which moved out when this suite reached the 500-line cap; that module's
docstring carries the merge rule and the two corrections behind it. What
stays here is the row itself: its status word, the measurement columns, the
page suffix, and what a malformed finding renders as.

**The standing no-vacuous-test rule applies directly here.** A test
asserting "every check appears" passes trivially if the check list is
empty, so every set-based assertion below pins the ACTUAL id set, never
merely "the set is non-empty" -- and every PASS/INFO/WARN/FAIL/N-A claim is
paired with a case proving the renderer can produce a DIFFERENT status for a
different finding, so a renderer hardcoded to one label could not pass both
halves of any pair.

The findings themselves are built by `tests/ats_check_findings.py`, shared
with the detail-line module rather than duplicated.
"""

from __future__ import annotations

import unittest

from src import rm_model, rm_report_ats_checks
from tests import report_render as ra_report
from src.rm_model import AtsFinding, Severity
from tests.ats_check_findings import (
    FAIL_BOOLEAN,
    INFO_VIOLATED,
    NOT_APPLICABLE,
    ONE_FINDING_PER_STATUS_WORD,
    PASS_MEASURED,
    WARN_MEASURED,
    report_with,
)


class TestStatusLabel(unittest.TestCase):
    """`status_label`: the plain-English word, distinct from the raw severity."""

    def test_an_applicable_info_row_reports_pass_not_info(self) -> None:
        self.assertEqual(rm_report_ats_checks.status_label(PASS_MEASURED), "PASS")

    def test_a_violated_info_row_reports_info_not_pass(self) -> None:
        # Same as above but VIOLATED, not CLEAN.
        self.assertEqual(rm_report_ats_checks.status_label(INFO_VIOLATED), "INFO")

    def test_a_warn_violation_reports_warn(self) -> None:
        self.assertEqual(rm_report_ats_checks.status_label(WARN_MEASURED), "WARN")

    def test_a_fail_violation_reports_fail(self) -> None:
        self.assertEqual(rm_report_ats_checks.status_label(FAIL_BOOLEAN), "FAIL")

    def test_a_not_applicable_row_reports_n_a_regardless_of_its_configured_severity(
        self,
    ) -> None:
        # `NOT_APPLICABLE` carries `configured_severity=WARN` (what a
        # violation would have scored) -- `status_label` must read
        # `outcome` FIRST, or this would wrongly report "WARN".
        self.assertEqual(rm_report_ats_checks.status_label(NOT_APPLICABLE), "N/A")


class TestChecksTableListsEveryCheck(unittest.TestCase):
    """Every finding gets a CHECKS-table row, in every text-shaped format."""

    #: check_id -> its STATUS word, one per row of `ONE_FINDING_PER_STATUS_WORD`.
    _EXPECTED = {
        "small_body_font": "PASS",
        "no_embedded_headshot": "INFO",
        "narrow_margin_top": "WARN",
        "image_only_page": "FAIL",
        "layout_tables": "N/A",
    }

    def test_every_check_id_and_status_appears_in_text_and_markdown(self) -> None:
        rendered = {
            fmt: ra_report.render(report_with(*ONE_FINDING_PER_STATUS_WORD), fmt)
            for fmt in ("text", "markdown")
        }
        for fmt, body in rendered.items():
            with self.subTest(fmt=fmt):
                checks_section = body[body.lower().index("checks") :]
                for check_id in self._EXPECTED:
                    self.assertIn(check_id, checks_section)
                for status in self._EXPECTED.values():
                    self.assertIn(status, checks_section)

    def test_every_check_id_and_status_appears_in_the_html_checks_table(self) -> None:
        body = ra_report.render_html(report_with(*ONE_FINDING_PER_STATUS_WORD))
        checks_section = body[
            body.index("<h2>Checks</h2>") : body.index("<h2>Parsability</h2>")
        ]
        for check_id in self._EXPECTED:
            self.assertIn(f"<td>{check_id}</td>", checks_section)
        for status in self._EXPECTED.values():
            self.assertIn(f"<td>{status}</td>", checks_section)

    def test_an_empty_report_says_no_checks_in_every_format(self) -> None:
        rendered = {
            fmt: ra_report.render(report_with(), fmt) for fmt in ("text", "markdown")
        }
        for fmt, body in rendered.items():
            with self.subTest(fmt=fmt):
                self.assertIn("No checks.", body)
        html_body = ra_report.render_html(report_with())
        self.assertIn("None found.", html_body)


class TestChecksTableCarriesTheMeasurement(unittest.TestCase):
    """The observed value and threshold, not just prose."""

    def test_a_measured_pass_shows_its_observed_value_and_test(self) -> None:
        rendered = ra_report.render(report_with(PASS_MEASURED), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("11.0pt", checks_section)
        self.assertIn(">= 10.0pt", checks_section)

    def test_a_different_measured_finding_shows_a_different_value(self) -> None:
        # The discriminating half: a table hardcoding one measurement string
        # would satisfy the test above for any input.
        rendered = ra_report.render(report_with(WARN_MEASURED), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("0.50in", checks_section)
        self.assertIn(">= 1.00in", checks_section)

    def test_a_check_that_measures_nothing_shows_dashes(self) -> None:
        rendered = ra_report.render(report_with(FAIL_BOOLEAN), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("--", checks_section)

    def test_a_not_applicable_row_also_shows_dashes_not_a_fabricated_number(
        self,
    ) -> None:
        rendered = ra_report.render(report_with(NOT_APPLICABLE), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("--", checks_section)


class TestPageAttributionIsRendered(unittest.TestCase):
    """`AtsFinding.page` is captured but was never shown outside JSON.

    Rendered as a `[pN]` suffix on the CHECK column (`_check_id_label`'s own
    docstring) rather than a fifth table column, since `page` is null on
    every finding except the three per-page traps -- a dedicated column
    would read `--` on nearly every row.
    """

    _ON_PAGE_TWO = AtsFinding(
        check_id="multi_column",
        configured_severity=Severity.WARN,
        message="Text is laid out in more than one column.",
        suggestion="Use a single-column layout.",
        outcome=rm_model.Outcome.VIOLATED,
        observed=2.0,
        threshold=1.0,
        unit="column",
        comparison="==",
        page=2,
    )

    def test_check_id_label_appends_the_page_suffix_when_set(self) -> None:
        self.assertEqual(
            rm_report_ats_checks._check_id_label(self._ON_PAGE_TWO),
            "multi_column [p2]",
        )

    def test_check_id_label_leaves_a_document_level_check_alone(self) -> None:
        # The discriminating half: a helper that always appended a suffix
        # would pass the test above and fail this one.
        self.assertEqual(
            rm_report_ats_checks._check_id_label(WARN_MEASURED), "narrow_margin_top"
        )

    def test_the_page_suffix_appears_in_the_text_table(self) -> None:
        rendered = ra_report.render(report_with(self._ON_PAGE_TWO), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("multi_column [p2]", checks_section)

    def test_a_document_level_check_carries_no_page_suffix_in_text(self) -> None:
        rendered = ra_report.render(report_with(WARN_MEASURED), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("narrow_margin_top", checks_section)
        self.assertNotIn("narrow_margin_top [p", checks_section)

    def test_the_page_suffix_appears_in_markdown_and_html(self) -> None:
        markdown = ra_report.render(report_with(self._ON_PAGE_TWO), "markdown")
        self.assertIn("multi_column [p2]", markdown)
        html_body = ra_report.render_html(report_with(self._ON_PAGE_TWO))
        self.assertIn("<td>multi_column [p2]</td>", html_body)


class TestCheckRowDefendsAMalformedFinding(unittest.TestCase):
    """`_check_row`'s TEST column never fabricates a threshold that is missing.

    No production call site sets `comparison` without `threshold` -- every
    real check populates both together or neither -- but the two are
    independent dataclass fields, so nothing stops a future call site (or a
    hand-built `AtsFinding` in a test) from doing exactly that. The TEST
    column must still print `--` rather than a string built from `None`.
    """

    def test_a_comparison_with_no_threshold_renders_as_dashes(self) -> None:
        malformed = AtsFinding(
            check_id="small_body_font",
            configured_severity=Severity.INFO,
            message="malformed for this test only",
            suggestion="",
            outcome=rm_model.Outcome.CLEAN,
            observed=11.0,
            comparison=">=",
        )
        row = rm_report_ats_checks._check_row(malformed)
        self.assertEqual(row.test, "--")

    def test_a_comparison_with_a_real_threshold_renders_the_test(self) -> None:
        # The discriminating half: the guard above must not swallow the
        # ordinary, fully-populated case too.
        row = rm_report_ats_checks._check_row(PASS_MEASURED)
        self.assertEqual(row.test, ">= 10.0pt")


if __name__ == "__main__":
    unittest.main()
