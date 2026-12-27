"""`rm_typography_catalog`: the five geometry checks, as data rather than code.

The tier that had no configuration file at all. Its severities were frozen
at `Severity.WARN` inside `rm_ats`, so with every other check in the tool
set to `info` and disabled, `--strict` still exited 1 on these five.
"""

from __future__ import annotations

import unittest

from src import rm_typography_catalog
from src.rm_model_enums import BasisKind, Severity

_IDS = {
    "narrow_margin_top",
    "narrow_margin_bottom",
    "narrow_margin_left",
    "narrow_margin_right",
    "small_body_font",
}

_MARGIN_IDS = {
    "narrow_margin_top",
    "narrow_margin_bottom",
    "narrow_margin_left",
    "narrow_margin_right",
}


class CatalogTests(unittest.TestCase):
    def test_all_three_catalogs_cover_exactly_the_five_checks(self) -> None:
        self.assertEqual(set(rm_typography_catalog.TYPOGRAPHY), _IDS)
        self.assertEqual(set(rm_typography_catalog.PASS_MESSAGES), _IDS)
        self.assertEqual(set(rm_typography_catalog.NOT_MEASURED), _IDS)


class DeclaredMarginCatalogTests(unittest.TestCase):
    """The DECLARED variant (this task): margins only -- `small_body_font` has none."""

    def test_declared_catalogs_cover_exactly_the_four_margin_checks(self) -> None:
        self.assertEqual(set(rm_typography_catalog.TYPOGRAPHY_DECLARED), _MARGIN_IDS)
        self.assertEqual(set(rm_typography_catalog.PASS_MESSAGES_DECLARED), _MARGIN_IDS)

    def test_declared_wording_says_set_to_and_points_at_page_setup(self) -> None:
        for check_id in _MARGIN_IDS:
            message, suggestion = rm_typography_catalog.TYPOGRAPHY_DECLARED[check_id]
            self.assertIn("is set to", message)
            self.assertNotIn("measures", message)
            self.assertIn("page setup", suggestion)

    def test_declared_pass_wording_says_set_to(self) -> None:
        for check_id in _MARGIN_IDS:
            message = rm_typography_catalog.PASS_MESSAGES_DECLARED[check_id]
            self.assertIn("is set to", message)
            self.assertNotIn("measures", message)

    def test_measured_wording_still_measures_and_points_at_overhanging_content(
        self,
    ) -> None:
        # The paired half: the pre-existing MEASURED catalog keeps its
        # message unchanged and its suggestion refined to point at content,
        # never at page setup -- the two variants must stay distinguishable.
        for check_id in _MARGIN_IDS:
            message, suggestion = rm_typography_catalog.TYPOGRAPHY[check_id]
            self.assertIn("measures", message)
            self.assertIn("overhang", suggestion)
            self.assertNotIn("page setup", suggestion)


class MeasuredMarginThirdFieldTests(unittest.TestCase):
    """The margin-overhang task: MEASURED wording reserves a THIRD field for the row.

    `TYPOGRAPHY_DECLARED` must not gain the same field -- a DECLARED margin
    has no rendered row to attribute to -- so its own test below formats with
    exactly the two fields production ever supplies and proves that alone does
    not raise.
    """

    def test_measured_message_and_suggestion_both_place_the_third_field(self) -> None:
        for check_id in _MARGIN_IDS:
            message, suggestion = rm_typography_catalog.TYPOGRAPHY[check_id]
            filled_message = message.format(0.5, 1.0, '"Example row"')
            filled_suggestion = suggestion.format(0.5, 1.0, '"Example row"')
            self.assertIn('"Example row"', filled_message, check_id)
            self.assertIn('"Example row"', filled_suggestion, check_id)

    def test_declared_wording_reserves_no_third_field(self) -> None:
        for check_id in _MARGIN_IDS:
            message, suggestion = rm_typography_catalog.TYPOGRAPHY_DECLARED[check_id]
            # Raises IndexError/KeyError if a stray `{2}` crept in -- the
            # DECLARED path in `rm_ats.margin_findings` never supplies one.
            message.format(0.5, 1.0)
            suggestion.format(0.5, 1.0)


class MarginRowNoteTests(unittest.TestCase):
    """`margin_row_note`: the fallback and mass-tie rules a bare `.get()` result needs."""

    def test_no_attribution_says_so_explicitly(self) -> None:
        self.assertEqual(
            rm_typography_catalog.margin_row_note(None), "(location not available)"
        )

    def test_a_unique_culprit_is_quoted_through_quote_line(self) -> None:
        self.assertEqual(
            rm_typography_catalog.margin_row_note((2, "Senior Analyst", 1)),
            '"Senior Analyst"',
        )

    def test_a_blank_row_is_named_rather_than_quoted_as_empty(self) -> None:
        self.assertEqual(
            rm_typography_catalog.margin_row_note((1, "   ", 1)), "(blank line)"
        )

    def test_a_long_row_is_capped_with_an_ellipsis(self) -> None:
        note = rm_typography_catalog.margin_row_note((1, "x" * 100, 1))
        self.assertLess(len(note), 60)
        self.assertIn("…", note)

    def test_a_mass_tie_reports_the_count_not_a_unique_culprit(self) -> None:
        # The wording must not claim a unique row is
        # responsible when 23 rows share the exact same extreme.
        note = rm_typography_catalog.margin_row_note((1, "Jordan Example", 23))
        self.assertIn("23", note)
        self.assertIn('"Jordan Example"', note)

    def test_a_mass_tied_blank_row_still_names_itself_as_blank(self) -> None:
        # The two special cases compose: a tie whose named row is itself
        # blank must not silently drop back to `""`.
        note = rm_typography_catalog.margin_row_note((1, "   ", 5))
        self.assertIn("5", note)
        self.assertIn("(blank line)", note)


class ParseSeveritiesTests(unittest.TestCase):
    def test_a_key_set_that_disagrees_is_refused_both_directions(self) -> None:
        with self.assertRaises(ValueError):
            rm_typography_catalog.parse_severities(
                {"narrow_margin_top": {"severity": "warn"}}
            )
        with self.assertRaises(ValueError):
            rm_typography_catalog.parse_severities(
                {check_id: {"severity": "warn"} for check_id in _IDS | {"invented"}}
            )

    def test_an_unknown_severity_names_the_offending_check(self) -> None:
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        rows["small_body_font"] = {"severity": "critical"}
        with self.assertRaisesRegex(ValueError, "small_body_font"):
            rm_typography_catalog.parse_severities(rows)

    def test_a_valid_file_parses_to_one_severity_per_check(self) -> None:
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        self.assertEqual(
            rm_typography_catalog.parse_severities(rows),
            {check_id: Severity.WARN for check_id in _IDS},
        )

    def test_a_row_with_no_severity_key_is_refused(self) -> None:
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        rows["small_body_font"] = {}
        with self.assertRaisesRegex(ValueError, "small_body_font"):
            rm_typography_catalog.parse_severities(rows)


class ParseEnabledTests(unittest.TestCase):
    def test_every_typography_check_may_be_switched_off(self) -> None:
        # All five are graded `convention` in data/rule_basis.json, which is
        # what `parse_enabled`'s rule requires -- a convention is a claim a
        # user may legitimately reject.
        kinds = {check_id: BasisKind.CONVENTION for check_id in _IDS}
        rows = {check_id: {"severity": "warn", "enabled": False} for check_id in _IDS}
        self.assertEqual(
            rm_typography_catalog.parse_enabled(rows, kinds),
            {check_id: False for check_id in _IDS},
        )

    def test_a_mapping_with_no_enabled_keys_enables_everything(self) -> None:
        # Absent means enabled, matching `rm_trap_catalog.parse_enabled`'s
        # own contract, so a file that never mentions the key behaves exactly
        # as it did before the key existed.
        kinds = {check_id: BasisKind.CONVENTION for check_id in _IDS}
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        self.assertEqual(
            rm_typography_catalog.parse_enabled(rows, kinds),
            dict.fromkeys(_IDS, True),
        )

    def test_a_check_with_no_declared_basis_is_refused(self) -> None:
        # Mirrors `rm_trap_catalog.parse_enabled`'s index-don't-`.get`
        # reasoning: a check whose kind is unknown cannot be judged
        # switchable either way, and guessing would quietly pick one.
        kinds = {check_id: BasisKind.CONVENTION for check_id in _IDS}
        del kinds["small_body_font"]
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        with self.assertRaisesRegex(ValueError, "small_body_font"):
            rm_typography_catalog.parse_enabled(rows, kinds)

    def test_a_non_convention_check_refuses_being_switched_off(self) -> None:
        # Every SHIPPED typography check is graded `convention`, so this
        # fabricates a stricter grading to prove the rule is enforced
        # generically rather than assumed true of every row it happens to see.
        kinds = {check_id: BasisKind.CONVENTION for check_id in _IDS}
        kinds["small_body_font"] = BasisKind.MECHANICAL
        rows: dict[str, dict[str, object]] = {
            check_id: {"severity": "warn"} for check_id in _IDS
        }
        rows["small_body_font"] = {"severity": "warn", "enabled": False}
        with self.assertRaisesRegex(ValueError, "small_body_font"):
            rm_typography_catalog.parse_enabled(rows, kinds)

    def test_a_non_boolean_enabled_is_refused(self) -> None:
        # JSON has a real boolean, so a string here is a mistake rather than a
        # spelling of one -- and truthiness would read "false" as ON.
        kinds = {check_id: BasisKind.CONVENTION for check_id in _IDS}
        rows = {check_id: {"severity": "warn"} for check_id in _IDS}
        rows["small_body_font"] = {"severity": "warn", "enabled": "no"}
        with self.assertRaisesRegex(ValueError, "small_body_font"):
            rm_typography_catalog.parse_enabled(rows, kinds)
