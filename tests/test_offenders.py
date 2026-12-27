"""`rm_offenders` -- the shared quoting behind every check that names what it found.

Exercised directly rather than through the checks that call it: the cap,
the truncation and the whitespace collapse are properties of THIS module,
and a test that reached them through `dates_on_every_role` would fail for
two unrelated reasons and diagnose neither.

Every bound is read from the module's own constant, so tightening a cap
moves these tests with it rather than leaving a hardcoded number that
silently stops testing the boundary it names.
"""

from __future__ import annotations

import unittest

from src.rm_offenders import (
    MAX_NAMED_OFFENDERS,
    MAX_QUOTED_LINE,
    quote_line,
    quote_offenders,
)


class TestQuoteLine(unittest.TestCase):
    """One line, made safe to embed in a finding's message."""

    def test_a_short_line_is_quoted_verbatim(self) -> None:
        self.assertEqual(quote_line("Senior Analyst"), '"Senior Analyst"')

    def test_internal_runs_of_whitespace_collapse_to_single_spaces(self) -> None:
        # Extracted text carries the source document's column padding.
        self.assertEqual(
            quote_line("Senior Analyst,\t  Example Corp"),
            '"Senior Analyst, Example Corp"',
        )

    def test_surrounding_whitespace_is_dropped(self) -> None:
        self.assertEqual(quote_line("   Senior Analyst   "), '"Senior Analyst"')

    def test_a_line_at_the_cap_is_not_truncated(self) -> None:
        exact = "x" * MAX_QUOTED_LINE
        self.assertEqual(quote_line(exact), f'"{exact}"')

    def test_a_line_one_over_the_cap_is_truncated_and_marked(self) -> None:
        quoted = quote_line("x" * (MAX_QUOTED_LINE + 1))
        self.assertTrue(quoted.endswith('…"'))
        # The mark REPLACES content rather than extending past the cap;
        # a truncation that grew the string would defeat the cap's purpose.
        self.assertEqual(len(quoted.strip('"')), MAX_QUOTED_LINE)

    def test_truncation_does_not_leave_a_space_before_the_mark(self) -> None:
        # "...Distributed …" reads as a missing word rather than a cut line.
        line = "y" * (MAX_QUOTED_LINE - 1) + " tail"
        self.assertNotIn(" …", quote_line(line))


class TestQuoteOffenders(unittest.TestCase):
    """A list of lines, capped so one pathological résumé cannot flood a report."""

    def test_every_line_is_named_when_the_list_is_under_the_cap(self) -> None:
        named = quote_offenders(["Alpha", "Beta"])
        self.assertEqual(named, '"Alpha", "Beta"')

    def test_a_list_exactly_at_the_cap_names_all_of_them_with_no_remainder(
        self,
    ) -> None:
        lines = [f"Role {n}" for n in range(MAX_NAMED_OFFENDERS)]
        named = quote_offenders(lines)
        self.assertIn(f'"Role {MAX_NAMED_OFFENDERS - 1}"', named)
        self.assertNotIn("more)", named)

    def test_a_list_over_the_cap_names_the_cap_and_counts_the_rest(self) -> None:
        lines = [f"Role {n}" for n in range(MAX_NAMED_OFFENDERS + 3)]
        named = quote_offenders(lines)
        self.assertIn(f'"Role {MAX_NAMED_OFFENDERS - 1}"', named)
        self.assertNotIn(f'"Role {MAX_NAMED_OFFENDERS}"', named)
        self.assertIn("(and 3 more)", named)

    def test_an_empty_list_names_nothing_rather_than_claiming_a_remainder(self) -> None:
        # Reachable only defensively -- every caller checks for offenders
        # first -- but a negative remainder rendering as "(and -5 more)"
        # would be a nonsense string in a published report.
        self.assertEqual(quote_offenders([]), "")


if __name__ == "__main__":
    unittest.main()
