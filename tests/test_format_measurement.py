"""`_format_measurement`: the shared number+unit formatter behind the CHECKS table.

Split out of `test_report_ats_checks.py` once this task's own INFO-status-word
additions pushed that file over the repo-wide 500-line cap -- the same file-length reason that split `test_report_ats_checks.py` off
`test_report_ats.py` in the first place (that file's own module docstring).
This formatter is a pure leaf function with no dependency on the CHECKS
table's shared fixtures (`_PASS_MEASURED` and friends), which is what makes
it the cleanly-severable piece: `TestChecksTableCarriesTheMeasurement`, which
exercises the identical function THROUGH the rendered table, stays behind in
`test_report_ats_checks.py` since it needs those fixtures.
"""

from __future__ import annotations

import unittest

from src import rm_report_ats_checks


class TestFormatMeasurement(unittest.TestCase):
    """`_format_measurement`: the shared number+unit formatter behind the table."""

    def test_none_renders_as_two_dashes(self) -> None:
        self.assertEqual(rm_report_ats_checks._format_measurement(None, "pt"), "--")

    def test_a_glued_unit_renders_with_its_fixed_precision(self) -> None:
        self.assertEqual(rm_report_ats_checks._format_measurement(11.0, "pt"), "11.0pt")
        self.assertEqual(rm_report_ats_checks._format_measurement(0.5, "in"), "0.50in")

    def test_a_word_unit_renders_with_a_separating_space(self) -> None:
        self.assertEqual(
            rm_report_ats_checks._format_measurement(1.0, "column"), "1 column"
        )

    def test_no_unit_renders_the_bare_number(self) -> None:
        self.assertEqual(rm_report_ats_checks._format_measurement(2.0, None), "2")


if __name__ == "__main__":
    unittest.main()
