"""Trap severities come from `data/traps.json`, not from the trap catalog.

Traps were the one check family whose severity no configuration could reach:
`best_practices.json` drove the practice checks while `rm_trap_catalog.TRAPS`
hardcoded the trap ones. That asymmetry was not cosmetic -- severity is the
axis `--strict` reads (`rm_model.counts_as_failure` is `outcome is
Outcome.VIOLATED and configured_severity != Severity.INFO`), so a trap's
contribution to the exit code was unconfigurable while a practice's was not.

Its own module rather than more of `test_traps.py`, which sits 11 lines under
the repo-wide 500-line cap.
"""

from __future__ import annotations

import json
import unittest

from src import rm_paths, rm_traps
from src.rm_model import Severity
from src.rm_trap_catalog import TRAPS, parse_severities
from tests.ats_pages import ALL_ENABLED

#: What every trap scored before severities moved into data, pinned so a
#: change to a shipped default has to be made deliberately rather than
#: arriving as a side effect. This is a REGRESSION pin, not a restated
#: derivable value: nothing else records what the migration was required to
#: preserve.
_SEVERITIES_BEFORE_THE_MIGRATION = {
    "multi_column": Severity.WARN,
    "contact_in_header_footer": Severity.FAIL,
    "layout_tables": Severity.WARN,
    "image_only_page": Severity.FAIL,
    "broken_font_encoding": Severity.FAIL,
    "unrecognized_headings": Severity.WARN,
}


def _shipped_checks() -> dict[str, dict[str, object]]:
    """The `"checks"` mapping of the shipped `data/traps.json`."""
    payload = json.loads(rm_paths.data_file("traps.json").read_text(encoding="utf-8"))
    return dict(payload["checks"])


def _every_severity_warn() -> dict[str, Severity]:
    """A severity map covering the catalog, for calls that ignore severity."""
    return dict.fromkeys(TRAPS, Severity.WARN)


class TestParseSeverities(unittest.TestCase):
    """The pure parse step: a checks mapping in, id -> Severity out."""

    def test_a_well_formed_mapping_becomes_severities(self) -> None:
        parsed = parse_severities(
            {check_id: {"severity": "warn"} for check_id in TRAPS}
        )
        self.assertEqual(parsed, _every_severity_warn())

    def test_a_trap_missing_from_the_mapping_is_refused(self) -> None:
        # A cataloged trap with no configured severity has no honest
        # default: guessing one silently changes what `--strict` fails on.
        checks = {check_id: {"severity": "warn"} for check_id in TRAPS}
        del checks["multi_column"]
        with self.assertRaises(ValueError) as caught:
            parse_severities(checks)
        self.assertIn("multi_column", str(caught.exception))

    def test_a_check_id_the_catalog_does_not_know_is_refused(self) -> None:
        # The mirror of the above, and the one a KeyError would NOT catch:
        # an extra row is silently ignored by a consumer that only looks up
        # the ids it knows, so it has to be refused explicitly.
        checks = {check_id: {"severity": "warn"} for check_id in TRAPS}
        checks["not_a_trap"] = {"severity": "warn"}
        with self.assertRaises(ValueError) as caught:
            parse_severities(checks)
        self.assertIn("not_a_trap", str(caught.exception))

    def test_an_unparseable_severity_is_refused(self) -> None:
        checks = {check_id: {"severity": "warn"} for check_id in TRAPS}
        checks["multi_column"] = {"severity": "catastrophic"}
        with self.assertRaises(ValueError) as caught:
            parse_severities(checks)
        self.assertIn("catastrophic", str(caught.exception))

    def test_a_row_with_no_severity_key_is_refused(self) -> None:
        checks = {check_id: {"severity": "warn"} for check_id in TRAPS}
        checks["multi_column"] = {}
        with self.assertRaises(ValueError) as caught:
            parse_severities(checks)
        self.assertIn("multi_column", str(caught.exception))


class TestShippedTrapConfig(unittest.TestCase):
    """`data/traps.json` itself: complete, and unchanged in what it scores."""

    def test_the_shipped_file_covers_exactly_the_catalog(self) -> None:
        self.assertEqual(set(_shipped_checks()), set(TRAPS))

    def test_the_shipped_severities_are_what_the_catalog_used_to_hardcode(
        self,
    ) -> None:
        # Restricted to the ids the migration actually moved, so a trap added
        # LATER extends the file without weakening this pin. An equality over
        # the whole mapping would have made every new trap look like a
        # regression in the six this test exists to protect.
        shipped = parse_severities(_shipped_checks())
        migrated = {
            check_id: severity
            for check_id, severity in shipped.items()
            if check_id in _SEVERITIES_BEFORE_THE_MIGRATION
        }
        self.assertEqual(migrated, _SEVERITIES_BEFORE_THE_MIGRATION)


class TestConfiguredSeverityReachesTheRow(unittest.TestCase):
    """The point of the migration: what is configured is what is scored."""

    def test_a_violation_carries_the_configured_severity(self) -> None:
        # `multi_column` shipped as WARN; configured to FAIL it must score
        # FAIL, or the config is decorative.
        severities = _every_severity_warn() | {"multi_column": Severity.FAIL}
        findings = {
            f.check_id: f
            for f in rm_traps.detect_traps(
                None,
                has_tables=None,
                image_only=False,
                unrecognized_headings=("Widgets",),
                severities=severities,
                contact_in_header_footer=None,
                stream_texts=None,
                engine_texts=None,
                structure=None,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None,
                hidden_text=None,
                mixed_script_tokens=(),
            )
        }
        self.assertEqual(
            findings["unrecognized_headings"].configured_severity, Severity.WARN
        )
        self.assertEqual(findings["multi_column"].configured_severity, Severity.FAIL)

    def test_a_not_measured_row_carries_the_configured_severity(self) -> None:
        # The format-invariance property `_not_measured` exists to protect:
        # the n/a row must agree with the measured row on what a violation
        # WOULD score, so `diff` across formats reports no phantom change.
        severities = _every_severity_warn() | {"multi_column": Severity.FAIL}
        row = {
            f.check_id: f
            for f in rm_traps.detect_traps(
                None,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=severities,
                contact_in_header_footer=None,
                stream_texts=None,
                engine_texts=None,
                structure=None,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None,
                hidden_text=None,
                mixed_script_tokens=(),
            )
        }["multi_column"]
        self.assertFalse(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_clean_pass_stays_info_whatever_is_configured(self) -> None:
        # `_pass`'s standing contract: INFO means "ran, nothing to report",
        # and no configured severity may promote a clean row into the
        # `--strict` failure set.
        severities = dict.fromkeys(TRAPS, Severity.FAIL)
        row = {
            f.check_id: f
            for f in rm_traps.detect_traps(
                None,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=severities,
                contact_in_header_footer=None,
                stream_texts=None,
                engine_texts=None,
                structure=None,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None,
                hidden_text=None,
                mixed_script_tokens=(),
            )
        }["unrecognized_headings"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
