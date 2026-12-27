"""The post-pass that rewrites rows this input format cannot measure."""

from __future__ import annotations

import unittest

from src.rm_model import AtsFinding, Outcome, Severity
from src.rm_trap_rows import apply_applicability

_CATALOG = {"multi_column": ("Column layout could not be measured.", "Export a PDF.")}


def _row(check_id: str, outcome: Outcome = Outcome.CLEAN) -> AtsFinding:
    return AtsFinding(
        check_id=check_id,
        configured_severity=Severity.WARN,
        message="ran",
        suggestion="do a thing",
        outcome=outcome,
        observed=2.0,
        threshold=1.0,
        unit="column",
        comparison="==",
        page=3,
    )


class TestApplyApplicability(unittest.TestCase):
    """Test the apply_applicability post-pass."""

    def test_a_non_applicable_row_is_rewritten_from_the_catalog(self) -> None:
        (row,) = apply_applicability([_row("multi_column")], frozenset(), _CATALOG)
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertEqual(row.message, "Column layout could not be measured.")
        self.assertEqual(row.suggestion, "Export a PDF.")

    def test_a_rewritten_row_carries_no_stale_measurement(self) -> None:
        """The old numbers described a measurement that did not happen here."""
        (row,) = apply_applicability([_row("multi_column")], frozenset(), _CATALOG)
        self.assertEqual(
            (row.observed, row.threshold, row.unit, row.comparison, row.page),
            (None, None, None, None, None),
        )

    def test_a_rewritten_row_keeps_its_configured_severity(self) -> None:
        """What a violation WOULD have scored survives; only the verdict goes."""
        (row,) = apply_applicability([_row("multi_column")], frozenset(), _CATALOG)
        self.assertIs(row.configured_severity, Severity.WARN)

    def test_an_applicable_row_is_untouched(self) -> None:
        original = _row("multi_column")
        (row,) = apply_applicability([original], frozenset({"multi_column"}), _CATALOG)
        self.assertIs(row, original)

    def test_a_disabled_row_wins_over_not_applicable(self) -> None:
        """Disabled is the nearer cause and the one the operator controls.

        Telling someone who switched a check off that it is unmeasurable for
        this format sends them to export a PDF and still get no verdict.
        """
        (row,) = apply_applicability(
            [_row("multi_column", Outcome.DISABLED)], frozenset(), _CATALOG
        )
        self.assertIs(row.outcome, Outcome.DISABLED)

    def test_order_is_preserved_and_no_row_is_dropped(self) -> None:
        rows = [_row("a"), _row("multi_column"), _row("b")]
        catalog = _CATALOG | {"a": ("x", "y"), "b": ("x", "y")}
        result = apply_applicability(rows, frozenset({"a", "b"}), catalog)
        self.assertEqual([r.check_id for r in result], ["a", "multi_column", "b"])
