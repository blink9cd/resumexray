"""`check_overrides` actually reaches the report -- not just that `merge` is correct.

`tests/test_check_config.py` proves `rm_check_config.merge` is correct in
isolation, called with hand-built `shipped`/`overrides`/`kinds` mappings. It
proves nothing about WIRING: whether `rm_ats_pipeline.build_ats_report`
actually threads its `check_overrides` argument into each of the five
severity/enabled loaders, as opposed to, say, passing `{}` at one of those
call sites while still passing the real value at the other four. A test
built entirely from synthetic dicts cannot catch that class of bug, because
the loaders themselves -- and the real `data/*.json` files they read -- are
never exercised.

Each test below drives `build_ats_report` on a real fixture through a real
`[checks]`-shaped override and asserts the resulting `AtsFinding` changed the
way the override demands, proving one call site is genuinely wired:

- `test_a_trap_severity_override_changes_the_reported_severity` --
  `rm_ats_loaders.load_trap_severities`
- `test_a_trap_enabled_override_disables_the_check` -- `rm_ats_loaders.load_trap_enabled`
- `test_a_typography_severity_override_changes_the_reported_severity` --
  `rm_ats_loaders.load_typography_severities`
- `test_a_typography_enabled_override_disables_the_check` --
  `rm_ats_loaders.load_typography_enabled`
- `test_a_best_practice_severity_override_changes_the_reported_severity` --
  `rm_ats_loaders.load_best_practices_checks` (the one loader that merges
  severity AND enabled in a single call, so one assertion here stands for
  that whole call site rather than needing a second enabled-flip test)

`tests/fixtures/messy_resume.pdf` was picked because ONE fixture already
violates a check in every family at the shipped default (confirmed by
reading `samples/messy_resume.pdf.ats.txt`, the committed sample for the
byte-identical `samples/messy_resume.pdf` -- `tests/test_samples.py`'s own
`TestSampleInputsMatchTheirFixtures` pins that identity): `sparse_trailing_
page` (the one CONVENTION-graded trap), all four `narrow_margin_*` checks,
and `page_count`, among others. A violated row is required, not merely a
present one: a CLEAN row always renders `PASS` regardless of its configured
severity (`rm_model.Outcome`'s own docstring), so a clean check could not
show a severity override took effect at all.

Each mutation this file guards against was performed and observed to turn
the matching test red before being reverted.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats_pipeline
from src.rm_model import AtsFinding, Outcome, Severity

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_MESSY = _FIXTURES / "messy_resume.pdf"


def _finding(
    check_id: str, check_overrides: dict[str, dict[str, object]]
) -> AtsFinding:
    """Build `messy_resume.pdf`'s `ats` report under `check_overrides` and return one row."""
    report = rm_ats_pipeline.build_ats_report(
        _MESSY,
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides=check_overrides,
    )
    return next(f for f in report.findings if f.check_id == check_id)


class TrapOverrideWiringTests(unittest.TestCase):
    """`rm_ats_loaders.load_trap_severities`/`rm_ats_loaders.load_trap_enabled` apply `check_overrides` for real."""

    def test_a_trap_severity_override_changes_the_reported_severity(self) -> None:
        # Shipped default is "warn" (data/traps.json); messy_resume.pdf
        # violates it (sparse_trailing_page [p3], 1.0% < 10.0% -- samples/
        # messy_resume.pdf.ats.txt).
        row = _finding(
            "sparse_trailing_page",
            {"sparse_trailing_page": {"severity": "fail"}},
        )
        self.assertEqual(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_trap_enabled_override_disables_the_check(self) -> None:
        row = _finding(
            "sparse_trailing_page",
            {"sparse_trailing_page": {"enabled": False}},
        )
        self.assertEqual(row.outcome, Outcome.DISABLED)


class TypographyOverrideWiringTests(unittest.TestCase):
    """`rm_ats_loaders.load_typography_severities`/`rm_ats_loaders.load_typography_enabled` apply `check_overrides` for real."""

    def test_a_typography_severity_override_changes_the_reported_severity(
        self,
    ) -> None:
        # Shipped default is "warn"; messy_resume.pdf measures 0.50in against
        # the 1.00in convention on every edge (samples/messy_resume.pdf.ats.txt).
        row = _finding(
            "narrow_margin_top",
            {"narrow_margin_top": {"severity": "fail"}},
        )
        self.assertEqual(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_typography_enabled_override_disables_the_check(self) -> None:
        row = _finding(
            "narrow_margin_bottom",
            {"narrow_margin_bottom": {"enabled": False}},
        )
        self.assertEqual(row.outcome, Outcome.DISABLED)


class BestPracticeOverrideWiringTests(unittest.TestCase):
    """`rm_ats_loaders.load_best_practices_checks` applies `check_overrides` for real."""

    def test_a_best_practice_severity_override_changes_the_reported_severity(
        self,
    ) -> None:
        # Shipped default is "warn"; messy_resume.pdf is 3 pages against the
        # max_pages=2 convention (samples/messy_resume.pdf.ats.txt).
        row = _finding("page_count", {"page_count": {"severity": "fail"}})
        self.assertEqual(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.FAIL)


if __name__ == "__main__":
    unittest.main()
