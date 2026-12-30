"""The ONE rendering convention for a finding that did not run.

`AtsFinding.applicable=False` says the check never produced a verdict --
disabled by configuration, or unmeasurable for the input's format. Before
this convention existed, such a row rendered `[INFO] dates_on_every_role:
No experience section was detected.`, formally indistinguishable from
`[INFO] dates_on_every_role: Every detected role line carries a date.` --
the distinction survived only as English prose in the message.

Companion to `test_report_ats.py`: that suite asserts the five SECTIONS render
in every format, while this one asserts the FINDING-row convention.

**Every assertion here is paired.** A renderer that stamped the marker on
every row would satisfy the not-applicable half alone, so each case is
followed by one driving the same renderer with `applicable=True` and
asserting the marker is absent.
"""

from __future__ import annotations

import json
import unittest

from tests import report_render as ra_report
from src.rm_model import (
    AtsFinding,
    AtsReport,
    Outcome,
    Parsability,
    Severity,
    Typography,
    counts_as_failure,
)
from src.rm_report_ats_checks import status_label

#: Every format the ats family renders, so a new one cannot quietly skip
#: the convention (`ra_report.SUPPORTED_FORMATS` is the shipped set).
_TEXT_SHAPED_FORMATS = ("text", "markdown")


def _report_with(finding: AtsFinding) -> AtsReport:
    """An otherwise-empty `AtsReport` carrying exactly one finding."""
    return AtsReport(
        findings=(finding,),
        parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
        typography=Typography(applicable=True, min_body_pt=11.0),
        extracted_text="",
        hidden_text=(),
        links=(),
        # A measured body size, so a laid-out page. The convention under
        # test is format-independent; the label still has to be honest.
        source_format="pdf",
    )


def _finding(*, applicable: bool, severity: Severity = Severity.INFO) -> AtsFinding:
    """One finding differing ONLY in `applicable` (and severity where asked)."""
    # The message matches `rm_practices._check_dates_on_every_role`'s own
    # not-measured row, so `applicable=False` here means NOT_MEASURED, not
    # DISABLED -- the same disambiguation that module's own docstring states.
    if not applicable:
        outcome = Outcome.NOT_MEASURED
    elif severity == Severity.INFO:
        outcome = Outcome.CLEAN
    else:
        outcome = Outcome.VIOLATED
    return AtsFinding(
        check_id="dates_on_every_role",
        configured_severity=severity,
        message="No experience section was detected.",
        suggestion="",
        outcome=outcome,
    )


class TestNotApplicableRowIsVisuallyDistinct(unittest.TestCase):
    """A row that did not run must not read as a passing PASS row.

    Since the CHECKS/FINDINGS merge, `status_label`'s vocabulary
    (`PASS`/`INFO`/`WARN`/`FAIL`/`N/A`) is the ONLY status wording any
    format prints -- there is no second, `[INFO]`-worded FINDINGS list any
    more to also check, so these assertions pin the merged table's own
    STATUS column directly.
    """

    def test_text_and_markdown_tag_a_not_applicable_row(self) -> None:
        text = ra_report.render(_report_with(_finding(applicable=False)), "text")
        text_checks = text[text.index("CHECKS") : text.index("PARSABILITY")]
        self.assertIn("N/A", text_checks)
        # The point of the marker: the row must NOT also claim PASS.
        self.assertNotIn("PASS", text_checks)

        md = ra_report.render(_report_with(_finding(applicable=False)), "markdown")
        self.assertIn("## Not Applicable", md)
        self.assertIn("| `dates_on_every_role` | N/A |", md)
        self.assertNotIn("## Passing Checks", md)

    def test_text_and_markdown_leave_an_applicable_info_row_alone(self) -> None:
        # The discriminating half: a renderer stamping N/A on every row would
        # pass the test above vacuously.
        text = ra_report.render(_report_with(_finding(applicable=True)), "text")
        text_checks = text[text.index("CHECKS") : text.index("PARSABILITY")]
        self.assertIn("PASS", text_checks)
        self.assertNotIn("N/A", text_checks)

        md = ra_report.render(_report_with(_finding(applicable=True)), "markdown")
        self.assertIn("## Passing Checks", md)
        self.assertIn("| `dates_on_every_role` | -- | -- |", md)
        self.assertNotIn("## Not Applicable", md)

    def test_html_marks_the_status_cell_rather_than_saying_pass(self) -> None:
        body = ra_report.render_html(_report_with(_finding(applicable=False)))
        self.assertIn("<td>N/A</td>", body)
        self.assertNotIn("<td>PASS</td>", body)

    def test_html_leaves_an_applicable_info_row_alone(self) -> None:
        body = ra_report.render_html(_report_with(_finding(applicable=True)))
        self.assertIn("<td>PASS</td>", body)
        self.assertNotIn("<td>N/A</td>", body)


class TestNotApplicableIsMachineReadable(unittest.TestCase):
    """JSON must carry a FIELD, never a prose convention a consumer must parse."""

    def test_json_carries_outcome_not_measured(self) -> None:
        payload = json.loads(
            ra_report.render(_report_with(_finding(applicable=False)), "json")
        )
        self.assertEqual(len(payload["findings"]), 1)
        self.assertEqual(payload["findings"][0]["outcome"], "not_measured")
        self.assertNotIn("applicable", payload["findings"][0])

    def test_json_carries_outcome_clean_for_a_row_that_ran(self) -> None:
        payload = json.loads(
            ra_report.render(_report_with(_finding(applicable=True)), "json")
        )
        self.assertEqual(len(payload["findings"]), 1)
        self.assertEqual(payload["findings"][0]["outcome"], "clean")


class TestNotApplicableRowsAreNotCounted(unittest.TestCase):
    """The summary line counts verdicts, and a row that did not run has none.

    Load-bearing, not cosmetic: a check DISABLED in `best_practices.json`
    keeps its configured `fail` severity on the row (nothing is dropped),
    so a counter reading severity alone would print `1 fail` for a check
    the operator switched off.
    """

    def test_a_not_applicable_fail_row_counts_as_neither_fail_nor_info(self) -> None:
        rendered = ra_report.render(
            _report_with(_finding(applicable=False, severity=Severity.FAIL)), "text"
        )
        self.assertIn("0 pass, 0 info, 0 warn, 0 fail, 1 n/a", rendered)

    def test_an_applicable_fail_row_is_counted(self) -> None:
        # The discriminating half: a counter that ignored every row would
        # satisfy the test above.
        rendered = ra_report.render(
            _report_with(_finding(applicable=True, severity=Severity.FAIL)), "text"
        )
        self.assertIn("0 pass, 0 info, 0 warn, 1 fail, 0 n/a", rendered)


class TestNotApplicableRowsDoNotFlagThePage(unittest.TestCase):
    """The HTML status class is the FOURTH consumer of severity.

    `--strict`, the severity counts and the `[N/A]` tag were each pinned when
    `applicable` landed; this one shipped with a comment claiming "a
    not-applicable row never reddens the page" and no test anywhere -- both
    ternary branches execute during the suite, so branch coverage was
    satisfied while the behavior was entirely unasserted.
    """

    def test_a_not_applicable_fail_row_leaves_the_page_reading_ok(self) -> None:
        body = ra_report.render_html(
            _report_with(_finding(applicable=False, severity=Severity.FAIL))
        )
        self.assertIn('class="status-ok"', body)
        self.assertNotIn('class="status-fail"', body)

    def test_an_applicable_fail_row_reddens_the_page(self) -> None:
        # The discriminating half: a page hardcoded to status-ok would
        # satisfy the case above and never flag a real failure.
        body = ra_report.render_html(
            _report_with(_finding(applicable=True, severity=Severity.FAIL))
        )
        self.assertIn('class="status-fail"', body)
        self.assertNotIn('class="status-ok"', body)


class ViolatedInfoIsNotAPassTests(unittest.TestCase):
    """A check the operator QUIETED is not a check the document PASSED.

    The regression test for the bug this work exists to fix:
    `no_embedded_headshot` ships at `info`, `samples/unreadable_resume.docx`
    genuinely carries an embedded headshot, and the committed report said
    `PASS`. Severity was the only field `status_label` could read, so
    quieting a check and passing it were the same row.
    """

    def test_a_violated_info_check_renders_info_not_pass(self) -> None:
        finding = AtsFinding(
            check_id="no_embedded_headshot",
            configured_severity=Severity.INFO,
            message="An embedded image was found.",
            suggestion="Remove it.",
            outcome=Outcome.VIOLATED,
        )
        self.assertEqual(status_label(finding), "INFO")

    def test_a_clean_check_still_renders_pass_whatever_is_configured(self) -> None:
        finding = AtsFinding(
            check_id="no_embedded_headshot",
            configured_severity=Severity.FAIL,
            message="No embedded image was found.",
            suggestion="",
            outcome=Outcome.CLEAN,
        )
        self.assertEqual(status_label(finding), "PASS")

    def test_a_violated_info_check_does_not_fail_strict(self) -> None:
        # INFO still means "do not gate on this" -- that half is unchanged,
        # and is why the row is reported rather than hidden.
        finding = AtsFinding(
            check_id="no_embedded_headshot",
            configured_severity=Severity.INFO,
            message="An embedded image was found.",
            suggestion="Remove it.",
            outcome=Outcome.VIOLATED,
        )
        self.assertFalse(counts_as_failure(finding))


if __name__ == "__main__":
    unittest.main()
