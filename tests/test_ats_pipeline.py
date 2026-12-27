"""Direct tests of `rm_ats_pipeline`'s own composition helpers.

Most of `rm_ats_pipeline.build_ats_report` is exercised end-to-end through
`tests/test_cli_ats.py`'s black-box `main(argv)` tests over the real committed
fixtures and the real shipped `data/best_practices.json`, which is what
drives its 100% branch coverage. This file covers what an end-to-end run
cannot reach without either committing a second, deliberately-misconfigured
`best_practices.json` (which would change real production behavior for
every command) or reaching into that shipped data file at runtime:
`_practice_findings_as_ats_findings`'s own severity-coercion contract,
tested directly against a config dict built in the test.
"""

from __future__ import annotations

import dataclasses
import unittest

from src import rm_practices
from src.rm_model import LayoutSignals, RawParse, Severity, Typography


def _bare_raw_parse(text: str = "") -> RawParse:
    """A minimal, valid `RawParse` for exercising `rm_practices.check` in isolation."""
    return RawParse(
        text=text,
        source_format="text",
        page_count=1,
        layout=LayoutSignals(
            has_tables=False,
            est_columns=1,
            contact_in_header_footer=False,
            is_image_only=False,
            embedded_image_count=0,
            text_box_word_counts=(),
            extraction=None,
            extractable_chars=len(text),
            total_content_chars=len(text),
        ),
        typography=Typography(applicable=False, min_body_pt=None),
        sections=(),
    )


class TestAtsFindingsAsAtsFindings(unittest.TestCase):
    """`AtsFinding.applicable` must reach `AtsFinding.applicable` intact.

    This first surfaced as a SEVERITY bug: turning a check
    off in `best_practices.json` made `ats --strict` fail the run on it,
    because the flag saying it never ran was dropped at this conversion
    site. The fix then was to coerce the severity to INFO. The flag now
    exists on `AtsFinding` itself, so the row carries BOTH -- its
    configured severity (what a violation would have scored) and the fact
    that it produced no verdict -- and every consumer gates on
    `applicable`: the `--strict` rule, the severity counts, and the
    renderers' `[N/A]` tag.
    """

    def test_a_disabled_check_is_reported_not_applicable(self) -> None:
        # The reviewer's own reproduction: turning a check OFF must not make
        # `ats --strict` fail the run on it.
        config = {"contact_block_complete": {"severity": "fail", "enabled": False}}
        findings = rm_practices.check(_bare_raw_parse(), [], config)
        self.assertEqual(len(findings), 1)
        self.assertFalse(findings[0].applicable)
        self.assertIn("Disabled by configuration", findings[0].message)

    def test_a_disabled_check_keeps_its_configured_severity(self) -> None:
        # The row is not DROPPED and not rewritten: `best_practices.json`
        # said `fail`, and the payload still says so. What stops that
        # severity being read as a verdict is `applicable`, asserted above.
        config = {"contact_block_complete": {"severity": "fail", "enabled": False}}
        findings = rm_practices.check(_bare_raw_parse(), [], config)
        self.assertEqual(findings[0].configured_severity, Severity.FAIL)

    def test_an_enabled_check_at_fail_severity_is_applicable_and_fails(self) -> None:
        # Pairs with the tests above: the conversion must not blanket-mark
        # every row not-applicable -- only the ones that produced no verdict.
        config = {"contact_block_complete": {"severity": "fail", "enabled": True}}
        findings = rm_practices.check(
            _bare_raw_parse("no contact info in this text at all"), [], config
        )
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].applicable)
        self.assertEqual(findings[0].configured_severity, Severity.FAIL)

    def test_a_check_that_could_not_run_is_reported_not_applicable(self) -> None:
        # The other applicable=False path: a check that ran but could not
        # apply (no experience section detected), distinct from "disabled".
        config = {"dates_on_every_role": {"severity": "warn", "enabled": True}}
        findings = rm_practices.check(
            _bare_raw_parse("no experience section heading here"), [], config
        )
        self.assertEqual(len(findings), 1)
        self.assertFalse(findings[0].applicable)
        self.assertIn("No experience section", findings[0].message)

    def test_a_check_that_ran_and_passed_is_applicable_and_info(self) -> None:
        # Pairs with the test above on the SAME check: a clean pass and a
        # never-ran row both read INFO-ish in prose, and `applicable` is
        # the only thing that tells them apart.
        config = {"consistent_date_format": {"severity": "warn", "enabled": True}}
        findings = rm_practices.check(
            _bare_raw_parse("Senior Analyst, Example Corp -- Jan 2021"), [], config
        )
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].applicable)
        self.assertEqual(findings[0].configured_severity, Severity.INFO)

    def test_a_practice_findings_measurement_fields_carry_through_unchanged(
        self,
    ) -> None:
        # `AtsFinding.observed`/`threshold`/`unit`/`comparison`
        # must widen onto the `AtsFinding` exactly like `applicable` already
        # does -- a conversion that dropped them would silently erase
        # `page_count`'s only numeric evidence the moment it joined the ATS
        # report's single findings list.
        config = {"page_count": {"severity": "warn", "enabled": True, "max_pages": 2}}
        parsed = dataclasses.replace(
            _bare_raw_parse(), source_format="pdf", page_count=1
        )
        findings = rm_practices.check(parsed, [], config)
        self.assertEqual(findings[0].observed, 1.0)
        self.assertEqual(findings[0].threshold, 2.0)
        self.assertEqual(findings[0].comparison, "<=")
        # No `page` counterpart on `AtsFinding` (that dataclass's own
        # docstring says why), so the widened row must leave it `None`.
        self.assertIsNone(findings[0].page)


if __name__ == "__main__":
    unittest.main()
