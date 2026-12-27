"""The two declaration post-passes, and the one wiring each of them can lose silently.

`tests/test_check_applicability_matrix.py` proves the roster reaches the
report for the three formats a résumé is delivered in. Three things it cannot
reach are pinned here instead, each of which fails invisibly:

- `html`. It is a real `RawParse.source_format` (`rm_ingest.detect_format`
  returns it), it shares `text`'s capability class, and no end-to-end `ats`
  test reads one -- so `capability_class` being dropped from
  `applicable_checks` would leave every check unmeasurable on an HTML input
  while every other suite stayed green. A unit test of `capability_class`
  itself does not pin its CALL SITE.
- Canonical order. A frozenset's iteration order is arbitrary, so a pass
  that returned it would agree with the roster on a one-format check and
  disagree at random on the rest.
- The catalog's coverage. `rm_trap_rows.apply_applicability` INDEXES the
  catalog, so a check that declares a format limitation with no family
  supplying the wording is a `KeyError` in production, on that format only.
"""

from __future__ import annotations

import unittest

from src import rm_ats_stamps, rm_rule_basis
from src.rm_model import AtsFinding, Outcome, Severity


def _finding(check_id: str) -> AtsFinding:
    """A minimal row carrying only the check id the passes match on."""
    return AtsFinding(
        check_id=check_id,
        configured_severity=Severity.INFO,
        message="",
        suggestion="",
        outcome=Outcome.CLEAN,
    )


class TestApplicableChecks(unittest.TestCase):
    """Which checks an input's own `source_format` may be measured against."""

    def test_html_is_measured_under_the_text_capability_class(self) -> None:
        formats = rm_rule_basis.check_formats()
        self.assertEqual(
            rm_ats_stamps.applicable_checks(formats, "html"),
            rm_ats_stamps.applicable_checks(formats, "text"),
        )

    def test_a_text_input_cannot_measure_a_pdf_only_check(self) -> None:
        # Pairs with the case above: without it, an `applicable_checks` that
        # returned every check would satisfy the html/text equality for the
        # wrong reason.
        applicable = rm_ats_stamps.applicable_checks(
            rm_rule_basis.check_formats(), "text"
        )
        self.assertNotIn("multi_column", applicable)
        self.assertIn("contact_block_complete", applicable)

    def test_an_unknown_format_measures_nothing_rather_than_guessing(self) -> None:
        # `capability_class`'s own contract, held at the call site: a format
        # nothing has taught this tool to read must report every check as
        # unmeasurable rather than inherit another format's verdicts.
        self.assertEqual(
            rm_ats_stamps.applicable_checks(rm_rule_basis.check_formats(), "rtf"),
            frozenset(),
        )


class TestStampedWithApplicability(unittest.TestCase):
    """The roster reaches the row in a stable, renderable order."""

    def test_the_roster_is_stamped_in_canonical_order(self) -> None:
        stamped = rm_ats_stamps.stamped_with_applicability(
            [_finding("narrow_margin_top")],
            {"narrow_margin_top": frozenset({"docx", "pdf"})},
        )
        # `("pdf", "docx")`, never `sorted()` and never the set's own order:
        # this value is rendered into JSON two runs are expected to diff.
        self.assertEqual(stamped[0].applies_to, ("pdf", "docx"))

    def test_an_undeclared_check_is_stamped_empty_rather_than_guessed(self) -> None:
        # `.get`, not an index, unlike `stamped_with_basis` beside it: a row
        # this pass has no declaration for keeps `AtsFinding.applies_to`'s
        # own "nothing to show" default.
        stamped = rm_ats_stamps.stamped_with_applicability([_finding("nope")], {})
        self.assertEqual(stamped[0].applies_to, ())


class TestTheNotMeasurableCatalog(unittest.TestCase):
    """Every row the applicability pass can rewrite must have wording to use."""

    def test_every_format_limited_check_has_a_not_measurable_row(self) -> None:
        formats = rm_rule_basis.check_formats()
        limited = {
            check_id
            for check_id, declared in formats.items()
            if declared != rm_rule_basis.FORMATS
        }
        # Non-vacuousness: a roster in which nothing is format-limited would
        # satisfy the subset below for the wrong reason.
        self.assertNotEqual(limited, set())
        self.assertEqual(limited - set(rm_ats_stamps.NOT_MEASURABLE_CATALOG), set())

    def test_the_catalog_names_no_check_the_roster_does_not(self) -> None:
        # The other direction: wording for a check that no longer exists is
        # dead prose nothing would report.
        self.assertEqual(
            set(rm_ats_stamps.NOT_MEASURABLE_CATALOG)
            - set(rm_rule_basis.check_formats()),
            set(),
        )
