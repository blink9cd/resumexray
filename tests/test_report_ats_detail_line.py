"""The CHECKS table's merged DETAIL line: which of message/suggestion a row shows.

Split out of `test_report_ats_checks.py` when that suite reached the
repo-wide 500-line cap. This group is the bulk of it
and one coherent claim, which is what made it the seam: for every status,
the field that must appear paired with the field that must NOT.

**A post-review correction folded the old FINDINGS section into CHECKS,
then a SECOND correction fixed the merge rule itself.** CHECKS used to sit
above a separate FINDINGS list that restated the same rows in full prose;
once every check emitted a row on every run, that made every row appear
twice. The first merge rule was PASS -> row alone, WARN/FAIL -> row plus
SUGGESTION, N/A -> row plus MESSAGE -- which silently dropped
`unrecognized_headings`' own message (the only place its offending heading
NAMES appeared), because that check is a `WARN` with no measurement, not an
`N/A`. The corrected rule (`rm_report_ats_checks`'s own module docstring):
PASS -> row alone, regardless of `observed`; any other status with
`observed` populated -> row plus SUGGESTION; any other status with
`observed` null -> row plus MESSAGE. `N/A` rows fall into the null-observed
bucket by construction (no `_not_measured` builder anywhere sets
`observed`), so this generalizes the original rule rather than replacing it.
The tests below pin all three outcomes, each paired with the field that must
not also appear.

**The standing no-vacuous-test rule applies directly here.** Every
PASS/INFO/WARN/FAIL/N-A claim is paired with a case proving the renderer can
produce a DIFFERENT result for a different finding, so a renderer hardcoded
to one branch could not pass both halves of any pair.
"""

from __future__ import annotations

import html
import unittest

from src import rm_model, rm_report_ats_checks
from tests import report_render as ra_report
from src.rm_model import AtsFinding, Severity
from tests.ats_check_findings import (
    FAIL_BOOLEAN,
    NOT_APPLICABLE,
    ONE_FINDING_PER_STATUS_WORD,
    PASS_MEASURED,
    WARN_ENUMERATIVE,
    WARN_MEASURED,
    report_with,
)
from tests.checks_grid import detail_prose


class TestMergedDetailLine(unittest.TestCase):
    """The reviewer's own merge rule: STATUS decides how much prose survives.

    Every assertion here is paired with what must NOT appear, so a renderer
    that always shows both fields (or neither) fails at least one half.
    """

    def test_a_pass_row_shows_neither_message_nor_suggestion(self) -> None:
        rendered = ra_report.render(report_with(PASS_MEASURED), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertNotIn(PASS_MEASURED.message, checks_section)
        self.assertNotIn("->", checks_section)

    def test_a_warn_row_shows_its_suggestion_not_its_message(self) -> None:
        rendered = ra_report.render(report_with(WARN_MEASURED), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn(f"-> {WARN_MEASURED.suggestion}", detail_prose(checks_section))
        self.assertNotIn(WARN_MEASURED.message, detail_prose(checks_section))

    def test_an_enumerative_fail_row_shows_its_message_not_its_suggestion(self) -> None:
        # `image_only_page` measures nothing (`observed` is `None`), so its
        # row is `--  --  FAIL` -- the corrected rule shows the MESSAGE
        # here, not the suggestion, the same branch an N/A row takes.
        rendered = ra_report.render(report_with(FAIL_BOOLEAN), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn(FAIL_BOOLEAN.message, detail_prose(checks_section))
        self.assertNotIn(FAIL_BOOLEAN.suggestion, detail_prose(checks_section))

    def test_an_enumerative_warn_row_shows_the_offending_names_the_row_cannot(
        self,
    ) -> None:
        # The literal regression this correction fixes: `unrecognized_
        # headings` is a WARN with no measurement, so before the fix its
        # message -- the only place the actual offending heading NAMES
        # appeared -- was dropped in favor of generic advice.
        rendered = ra_report.render(report_with(WARN_ENUMERATIVE), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn("MY SUPERPOWERS", detail_prose(checks_section))
        self.assertNotIn(WARN_ENUMERATIVE.suggestion, detail_prose(checks_section))

    def test_a_not_applicable_row_shows_its_message_not_its_suggestion(self) -> None:
        rendered = ra_report.render(report_with(NOT_APPLICABLE), "text")
        checks_section = rendered[: rendered.index("PARSABILITY")]
        self.assertIn(NOT_APPLICABLE.message, detail_prose(checks_section))
        # The N/A message itself is shown PLAIN, never arrow-marked -- there
        # is nothing actionable to suggest for a format limitation.
        self.assertNotIn(f"-> {NOT_APPLICABLE.message}", detail_prose(checks_section))
        self.assertNotIn(NOT_APPLICABLE.suggestion, checks_section)

    def test_markdown_carries_the_same_three_rules(self) -> None:
        rendered = ra_report.render(
            report_with(*ONE_FINDING_PER_STATUS_WORD), "markdown"
        )
        self.assertNotIn(PASS_MEASURED.message, rendered)
        self.assertIn(f"-> {WARN_MEASURED.suggestion}", rendered)
        self.assertIn(NOT_APPLICABLE.message, rendered)
        self.assertNotIn(NOT_APPLICABLE.suggestion, rendered)

    def test_html_puts_the_detail_in_a_colspan_row_beneath_the_main_one(self) -> None:
        body = ra_report.render_html(report_with(WARN_MEASURED, NOT_APPLICABLE))
        self.assertIn(
            f'<td colspan="4">-&gt; {html.escape(WARN_MEASURED.suggestion)}</td>',
            body,
        )
        self.assertIn(
            f'<td colspan="4">{html.escape(NOT_APPLICABLE.message)}</td>', body
        )
        self.assertNotIn(PASS_MEASURED.message, body)

    def test_detail_helper_returns_none_for_a_clean_pass(self) -> None:
        self.assertIsNone(rm_report_ats_checks._detail(PASS_MEASURED))

    def test_a_pass_row_shows_nothing_even_if_it_carries_a_stray_suggestion(
        self,
    ) -> None:
        # Defensive, not reachable by any real production PASS builder
        # today (every one of them passes `suggestion=""`): PASS must be
        # excluded EXPLICITLY by status, not merely because its suggestion
        # happens to be empty -- caught by mutation testing, which found
        # that deleting the PASS branch entirely still passed every OTHER
        # test here, since `PASS_MEASURED`'s own suggestion is "".
        stray = AtsFinding(
            check_id="x",
            configured_severity=Severity.INFO,
            message="a clean pass",
            suggestion="should never be shown",
            outcome=rm_model.Outcome.CLEAN,
        )
        self.assertIsNone(rm_report_ats_checks._detail(stray))

    def test_detail_helper_returns_the_suggestion_for_a_violation(self) -> None:
        self.assertEqual(
            rm_report_ats_checks._detail(WARN_MEASURED),
            ("suggestion", WARN_MEASURED.suggestion),
        )

    def test_detail_helper_returns_the_message_for_not_applicable(self) -> None:
        self.assertEqual(
            rm_report_ats_checks._detail(NOT_APPLICABLE),
            ("message", NOT_APPLICABLE.message),
        )

    def test_detail_helper_returns_the_message_for_an_enumerative_violation(
        self,
    ) -> None:
        # The corrected rule's own discriminator: an APPLICABLE, non-PASS
        # row with `observed=None` takes the same branch as N/A -- keyed on
        # the measurement, not on the applicable flag.
        self.assertEqual(
            rm_report_ats_checks._detail(WARN_ENUMERATIVE),
            ("message", WARN_ENUMERATIVE.message),
        )

    def test_detail_helper_returns_the_suggestion_for_a_measured_fail(self) -> None:
        # The other discriminator: a MEASURED violation shows the
        # suggestion regardless of WARN vs FAIL severity.
        measured_fail = AtsFinding(
            check_id="broken_font_encoding",
            configured_severity=Severity.FAIL,
            message="Only 10 of 100 glyphs decode to usable text.",
            suggestion="Re-export with fonts embedded as text.",
            outcome=rm_model.Outcome.VIOLATED,
            observed=90.0,
            threshold=10.0,
            unit="%",
            comparison="<=",
        )
        self.assertEqual(
            rm_report_ats_checks._detail(measured_fail),
            ("suggestion", measured_fail.suggestion),
        )

    def test_detail_plain_text_marks_only_a_suggestion(self) -> None:
        self.assertEqual(
            rm_report_ats_checks._detail_plain_text(("suggestion", "Do X.")), "-> Do X."
        )
        self.assertEqual(
            rm_report_ats_checks._detail_plain_text(("message", "Could not run.")),
            "Could not run.",
        )

    def test_an_empty_suggestion_suppresses_the_measured_detail_line(self) -> None:
        # Defensive branch (no real construction site does this today, per
        # `_detail`'s own docstring): a MEASURED violation (`observed` set)
        # with an empty suggestion must not print a bare "->" with nothing
        # after it.
        finding = AtsFinding(
            check_id="x",
            configured_severity=Severity.WARN,
            message="violation with no suggestion",
            suggestion="",
            outcome=rm_model.Outcome.VIOLATED,
            observed=1.0,
        )
        self.assertIsNone(rm_report_ats_checks._detail(finding))

    def test_an_empty_message_suppresses_the_enumerative_detail_line(self) -> None:
        # Defensive: an enumerative/N/A row (`observed` is `None`) with an
        # empty message must not print a blank line either.
        finding = AtsFinding(
            check_id="x",
            configured_severity=Severity.WARN,
            message="",
            suggestion="unused",
            outcome=rm_model.Outcome.NOT_MEASURED,
        )
        self.assertIsNone(rm_report_ats_checks._detail(finding))

    def test_an_empty_message_also_suppresses_it_when_applicable_is_true(self) -> None:
        # The discriminating half: the branch is keyed on `observed`, not
        # on `applicable` -- an APPLICABLE enumerative row with an empty
        # message must be suppressed exactly like the not-applicable one
        # above, or the rule would secretly still be keyed on status.
        finding = AtsFinding(
            check_id="x",
            configured_severity=Severity.WARN,
            message="",
            suggestion="unused",
            outcome=rm_model.Outcome.VIOLATED,
        )
        self.assertIsNone(rm_report_ats_checks._detail(finding))


if __name__ == "__main__":
    unittest.main()
