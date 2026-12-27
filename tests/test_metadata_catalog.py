"""`rm_metadata_catalog`: the fourth check family's wording and its two parsers.

The typography-family suite's twin (`test_typography_catalog.py`), for the
same reason that family's exists: the catalog is what a row SAYS, the
parsers are what `data/metadata.json` is allowed to say about severity and
on/off, and both refuse in both directions -- a shipped row for a check that
does not exist, and a cataloged check the shipped file forgot.
"""

from __future__ import annotations

import json
import unittest

from src import rm_data_files, rm_metadata_catalog, rm_rule_basis
from src.rm_model import BasisKind, Severity

_CONVENTION_KINDS = {
    check_id: BasisKind.CONVENTION for check_id in rm_metadata_catalog.METADATA
}


def _shipped_rows() -> dict[str, dict[str, object]]:
    with rm_data_files.reading("metadata.json") as path:
        checks = json.loads(path.read_text(encoding="utf-8"))["checks"]
        assert isinstance(checks, dict)
        return checks


class TestTheCatalogIsComplete(unittest.TestCase):
    """Every check has all three wordings, or a row would render blank."""

    def test_the_three_catalogs_name_the_same_checks(self) -> None:
        self.assertEqual(
            set(rm_metadata_catalog.METADATA), set(rm_metadata_catalog.PASS_MESSAGES)
        )
        self.assertEqual(
            set(rm_metadata_catalog.METADATA), set(rm_metadata_catalog.NOT_MEASURED)
        )

    def test_the_four_checks_the_brief_names_exist(self) -> None:
        self.assertEqual(
            set(rm_metadata_catalog.METADATA),
            {"document_metadata", "tracked_changes", "comments", "hidden_font_runs"},
        )

    def test_every_wording_is_a_real_sentence(self) -> None:
        for check_id, (message, suggestion) in rm_metadata_catalog.METADATA.items():
            with self.subTest(check=check_id):
                self.assertTrue(message.endswith("."), message)
                self.assertTrue(suggestion.endswith("."), suggestion)
        for check_id, (message, suggestion) in rm_metadata_catalog.NOT_MEASURED.items():
            with self.subTest(check=check_id):
                self.assertIn("could not be measured for this format", message)
                self.assertTrue(suggestion.endswith("."), suggestion)


class TestTheShippedFile(unittest.TestCase):
    """`data/metadata.json` as it ships: the grading the specification asked for, recorded."""

    def test_metadata_fields_are_info_and_residue_is_warn(self) -> None:
        severities = rm_metadata_catalog.parse_severities(_shipped_rows())
        self.assertEqual(severities["document_metadata"], Severity.INFO)
        self.assertEqual(severities["tracked_changes"], Severity.WARN)
        self.assertEqual(severities["comments"], Severity.WARN)
        self.assertEqual(severities["hidden_font_runs"], Severity.WARN)

    def test_only_the_convention_ships_switchable_and_every_check_ships_on(
        self,
    ) -> None:
        kinds = rm_rule_basis.check_kinds()
        enabled = rm_metadata_catalog.parse_enabled(_shipped_rows(), kinds)
        self.assertEqual(
            enabled, {check_id: True for check_id in rm_metadata_catalog.METADATA}
        )
        self.assertIs(kinds["document_metadata"], BasisKind.CONVENTION)
        for check_id in ("tracked_changes", "comments", "hidden_font_runs"):
            with self.subTest(check=check_id):
                self.assertIs(kinds[check_id], BasisKind.MECHANICAL)
                self.assertNotIn("enabled", _shipped_rows()[check_id])


class TestParseSeverities(unittest.TestCase):
    """The both-directions key-set refusal, and the value checks."""

    def test_a_missing_check_is_refused_by_name(self) -> None:
        rows = _shipped_rows()
        del rows["comments"]
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_severities(rows)
        self.assertIn("comments", str(caught.exception))

    def test_an_unknown_check_is_refused_by_name(self) -> None:
        rows = _shipped_rows() | {"thumbnail": {"severity": "warn"}}
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_severities(rows)
        self.assertIn("thumbnail", str(caught.exception))

    def test_a_row_without_a_string_severity_is_refused(self) -> None:
        rows = _shipped_rows() | {"comments": {"severity": 3}}
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_severities(rows)
        self.assertIn("comments", str(caught.exception))

    def test_an_unknown_severity_is_refused(self) -> None:
        rows = _shipped_rows() | {"comments": {"severity": "loud"}}
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_severities(rows)
        self.assertIn("loud", str(caught.exception))


class TestParseEnabled(unittest.TestCase):
    """Only a `convention` may carry the key; a missing key means on."""

    def test_a_row_without_the_key_is_on(self) -> None:
        rows = {
            check_id: {"severity": "warn"} for check_id in rm_metadata_catalog.METADATA
        }
        enabled = rm_metadata_catalog.parse_enabled(rows, _CONVENTION_KINDS)
        self.assertTrue(all(enabled.values()))

    def test_a_convention_may_be_switched_off(self) -> None:
        rows = _shipped_rows() | {
            "document_metadata": {"severity": "info", "enabled": False}
        }
        enabled = rm_metadata_catalog.parse_enabled(rows, rm_rule_basis.check_kinds())
        self.assertFalse(enabled["document_metadata"])

    def test_a_mechanical_check_carrying_the_key_is_refused(self) -> None:
        rows = _shipped_rows() | {"comments": {"severity": "warn", "enabled": False}}
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_enabled(rows, rm_rule_basis.check_kinds())
        self.assertIn("comments", str(caught.exception))
        self.assertIn("mechanical", str(caught.exception))

    def test_a_non_boolean_value_is_refused(self) -> None:
        rows = _shipped_rows() | {
            "document_metadata": {"severity": "info", "enabled": "no"}
        }
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_enabled(rows, rm_rule_basis.check_kinds())
        self.assertIn("document_metadata", str(caught.exception))

    def test_a_check_with_no_declared_basis_is_refused(self) -> None:
        kinds = dict(_CONVENTION_KINDS)
        del kinds["hidden_font_runs"]
        with self.assertRaises(ValueError) as caught:
            rm_metadata_catalog.parse_enabled(_shipped_rows(), kinds)
        self.assertIn("hidden_font_runs", str(caught.exception))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
