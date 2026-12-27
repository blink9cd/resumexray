"""`Outcome`: what a check actually DID, held apart from how bad it would be.

Its own suite because the enum exists to break an overload -- severity was
carrying both "how bad is a violation" and "did this run violate" -- and the
tests that matter are the ones pinning the two apart.
"""

from __future__ import annotations

import dataclasses
import unittest

from src.rm_model import AtsFinding, Severity
from src.rm_model_enums import Outcome


class OutcomeValuesTests(unittest.TestCase):
    """The four states a check can report, and their serialized spellings."""

    def test_members_are_exactly_the_four_states(self) -> None:
        self.assertEqual(
            {member.value for member in Outcome},
            {"violated", "clean", "not_measured", "disabled"},
        )

    def test_is_a_string_enum_so_the_json_payload_carries_the_value(self) -> None:
        # `dataclasses.asdict` serializes the member itself; a StrEnum makes
        # that a plain string, matching Severity and BasisKind beside it.
        self.assertIsInstance(Outcome.VIOLATED, str)
        self.assertEqual(Outcome.VIOLATED, "violated")


class ApplicableIsDerivedTests(unittest.TestCase):
    """`applicable` is a VIEW of outcome, not a second field to disagree with it."""

    @staticmethod
    def _finding(outcome: Outcome) -> AtsFinding:
        return AtsFinding(
            check_id="narrow_margin_top",
            configured_severity=Severity.WARN,
            message="m",
            suggestion="s",
            outcome=outcome,
        )

    def test_a_verdict_is_applicable(self) -> None:
        self.assertTrue(self._finding(Outcome.VIOLATED).applicable)
        self.assertTrue(self._finding(Outcome.CLEAN).applicable)

    def test_no_verdict_is_not_applicable(self) -> None:
        self.assertFalse(self._finding(Outcome.NOT_MEASURED).applicable)
        self.assertFalse(self._finding(Outcome.DISABLED).applicable)

    def test_outcome_has_no_default_so_a_site_must_state_it(self) -> None:
        # There is no honest default: inventing one would quietly change what
        # `--strict` fails on, the argument `parse_severities` already records.
        with self.assertRaises(TypeError):
            AtsFinding(  # type: ignore[call-arg]
                check_id="x",
                configured_severity=Severity.WARN,
                message="m",
                suggestion="s",
            )

    def test_the_json_payload_carries_outcome_and_not_applicable(self) -> None:
        payload = dataclasses.asdict(self._finding(Outcome.DISABLED))
        self.assertEqual(payload["outcome"], "disabled")
        self.assertNotIn("applicable", payload)
