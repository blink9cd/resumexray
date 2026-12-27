"""A typography check may be switched off, and the row says so instead of firing.

`parse_enabled` (pinned in `test_typography_catalog.py`) proves the parser
turns `data/typography.json`'s rows into the right `bool` map; it says
nothing about whether that map actually reaches `margin_findings`/
`font_size_findings` and suppresses a real finding. This suite is that
proof, the typography-tier twin of `test_trap_enabled.py`'s
`TestDisabledTrapRow`: switch one check off, confirm it would otherwise have
fired, and confirm the row that comes back is the disabled row -- not the
violation, not silence.
"""

from __future__ import annotations

import unittest

from src.rm_ats import font_size_findings, margin_findings
from src.rm_model import (
    DISABLED_MESSAGE,
    MarginSource,
    Outcome,
    Typography,
    counts_as_failure,
)
from tests.ats_pages import SHIPPED_TYPOGRAPHY_SEVERITIES, TYPOGRAPHY_ALL_ENABLED

#: A margin narrow enough on `top` to trip the check, generous elsewhere.
_NARROW_TOP = {"top": 0.1, "bottom": 1.5, "left": 1.5, "right": 1.5}


class TestDisabledMarginRow(unittest.TestCase):
    """What a disabled margin check actually reports, which is not silence."""

    def test_a_disabled_margin_check_reports_instead_of_firing(self) -> None:
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in=_NARROW_TOP,
            margin_source=MarginSource.MEASURED,
        )
        # First: prove the fixture actually TRIPS the check when enabled --
        # otherwise disabling it would suppress nothing and this test would
        # pass for the wrong reason.
        fired = {
            f.check_id: f
            for f in margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }["narrow_margin_top"]
        self.assertEqual(fired.outcome, Outcome.VIOLATED)

        enabled = dict(TYPOGRAPHY_ALL_ENABLED) | {"narrow_margin_top": False}
        findings = {
            f.check_id: f
            for f in margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=enabled,
            )
        }
        row = findings["narrow_margin_top"]
        self.assertEqual(row.outcome, Outcome.DISABLED)
        self.assertEqual(row.message, DISABLED_MESSAGE)
        self.assertFalse(row.applicable)
        # The other three edges are untouched by the disable.
        self.assertEqual(findings["narrow_margin_bottom"].outcome, Outcome.CLEAN)

    def test_a_disabled_margin_check_keeps_its_configured_severity(self) -> None:
        # The same contract `not_measured_row` documents: a row that scored
        # nothing still says what a violation WOULD have scored, so `diff`
        # does not read a config change as a document change.
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in=_NARROW_TOP,
            margin_source=MarginSource.MEASURED,
        )
        enabled = dict(TYPOGRAPHY_ALL_ENABLED) | {"narrow_margin_top": False}
        row = {
            f.check_id: f
            for f in margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=enabled,
            )
        }["narrow_margin_top"]
        self.assertEqual(
            row.configured_severity, SHIPPED_TYPOGRAPHY_SEVERITIES["narrow_margin_top"]
        )

    def test_a_disabled_margin_check_cannot_fail_a_strict_run(self) -> None:
        # `counts_as_failure` gates on `applicable`, so this holds without a
        # severity coercion -- the bare-severity read is what once made a
        # DISABLED check fail the build.
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in=_NARROW_TOP,
            margin_source=MarginSource.MEASURED,
        )
        enabled = dict(TYPOGRAPHY_ALL_ENABLED) | {"narrow_margin_top": False}
        row = {
            f.check_id: f
            for f in margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=enabled,
            )
        }["narrow_margin_top"]
        self.assertFalse(counts_as_failure(row))


class TestDisabledFontSizeRow(unittest.TestCase):
    """The `small_body_font` twin of `TestDisabledMarginRow`."""

    def test_a_disabled_font_size_check_reports_instead_of_firing(self) -> None:
        typo = Typography(applicable=True, min_body_pt=8.0)  # below the 10pt floor
        fired = font_size_findings(
            typo,
            min_font_size=10.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )[0]
        self.assertEqual(fired.outcome, Outcome.VIOLATED)

        enabled = dict(TYPOGRAPHY_ALL_ENABLED) | {"small_body_font": False}
        row = font_size_findings(
            typo,
            min_font_size=10.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=enabled,
        )[0]
        self.assertEqual(row.outcome, Outcome.DISABLED)
        self.assertEqual(row.message, DISABLED_MESSAGE)
        self.assertFalse(row.applicable)

    def test_a_disabled_font_size_check_cannot_fail_a_strict_run(self) -> None:
        typo = Typography(applicable=True, min_body_pt=8.0)
        enabled = dict(TYPOGRAPHY_ALL_ENABLED) | {"small_body_font": False}
        row = font_size_findings(
            typo,
            min_font_size=10.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=enabled,
        )[0]
        self.assertFalse(counts_as_failure(row))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
