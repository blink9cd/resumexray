"""Regression: `consistent_date_format` on text with NO recognized dates.

Its own module because it is a REGRESSION for one specific branch, kept
findable by that branch's name rather than folded into the general
`rm_practices` suites. (It was first split off when `test_practices.py`
stood at exactly the 500-line cap; that suite has since been decomposed,
so the cap is no longer the reason this module exists.)

`_check_consistent_date_format` and `_check_reverse_chronological` are
structurally identical for this shape: both start from a count of
recognized dated things and both must answer "there was nothing to compare"
with `Outcome.NOT_MEASURED`, not `Outcome.CLEAN`. `_check_reverse_
chronological` was corrected for its own `len(dated) < 2` branch earlier in
this same branch's history; `_check_consistent_date_format`'s `len(examples)
== 0` branch was missed, and kept affirming "dates use a single consistent
format" for a document holding no recognized dates at all -- five of the
nine shipped `samples/` inputs take exactly this path, `clean_resume.pdf`
among them (its `2021-2026` dates match none of `rm_role_lines.
DATE_FORMAT_PATTERNS`).
"""

from __future__ import annotations

import unittest

from src import rm_model, rm_practices, rm_role_lines
from src.rm_model import SectionSpan
from tests.practices_inputs import parsed_with_text


def _config() -> dict[str, dict[str, object]]:
    return {"consistent_date_format": {"severity": "warn", "enabled": True}}


class TestConsistentDateFormatWithNoRecognizedDates(unittest.TestCase):
    """Zero recognized dates is "nothing to compare", not "compared, clean"."""

    def test_zero_dates_is_not_measured_not_clean(self) -> None:
        # Regression: no line here matches any DATE_FORMAT_PATTERNS entry,
        # the same shape five of the nine shipped samples take.
        parsed = parsed_with_text("Jane Doe\nSummary\nDid good work.")
        findings = rm_practices.check(parsed, [], _config())
        row = next(f for f in findings if f.check_id == "consistent_date_format")
        self.assertIs(row.outcome, rm_model.Outcome.NOT_MEASURED)
        self.assertEqual(row.configured_severity, rm_model.Severity.WARN)
        self.assertFalse(row.applicable)

    def test_one_recognized_date_stays_clean(self) -> None:
        # A single recognized date IS trivially self-consistent -- only the
        # zero case changes; this pins that the boundary moved by exactly
        # one, not further.
        parsed = parsed_with_text("Jan 2020 - Mar 2021")
        findings = rm_practices.check(parsed, [], _config())
        row = next(f for f in findings if f.check_id == "consistent_date_format")
        self.assertIs(row.outcome, rm_model.Outcome.CLEAN)

    def test_zero_dates_names_no_dates_in_the_message(self) -> None:
        spans: list[SectionSpan] = []
        parsed = parsed_with_text("Jane Doe\nSummary\nDid good work.")
        row = next(
            f
            for f in rm_practices.check(parsed, spans, _config())
            if f.check_id == "consistent_date_format"
        )
        self.assertIn("No dates were recognized", row.message)

    def test_non_month_words_and_invalid_numeric_months_do_not_match(self) -> None:
        self.assertEqual(
            rm_role_lines.format_examples(
                "market 2023\nmaybe 2024\nseparate 2020\n13/2023\n00-2023"
            ),
            [],
        )

    def test_iso_year_month_and_present_sentinel(self) -> None:
        examples = rm_role_lines.format_examples("Engineer 2023-05 to 2024-08")
        self.assertEqual([name for name, _ in examples], ["iso_year_month"])
        self.assertEqual(rm_role_lines.max_year("Lead (2021 - Present)"), 9999)
        self.assertEqual(rm_role_lines.max_year("Lead (2021 - Current)"), 9999)
        self.assertEqual(rm_role_lines.max_year("Lead (2021 - Now)"), 9999)
        self.assertIsNone(rm_role_lines.max_year("Current responsibilities"))


if __name__ == "__main__":
    unittest.main()
