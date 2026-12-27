"""Typography severities come from `data/typography.json`, not a frozen WARN.

`margin_findings`/`font_size_findings` once built every row with
`Severity.WARN` hardcoded -- the last check family whose severity no shipped
file could reach (`rm_typography_catalog`'s own module docstring). The
parser is pinned in `test_typography_catalog.py`, but a parser test proves
only that `data/typography.json` PARSES; it says nothing about whether the
parsed value actually reaches a row. This suite is that proof, mirroring
`test_trap_severity.py`'s `TestConfiguredSeverityReachesTheRow` for the
typography tier: drive `margin_findings`/`font_size_findings` with a
non-shipped severity and watch the row's `configured_severity` follow it.

Caught live: reverting `margin_findings`/`font_size_findings` to `return
findings` (dropping the trailing `apply_enabled` call, or equivalently never
threading `severities` into the row builders) left the pre-fix suite green at
100% branch coverage, because every one of its eleven call sites drove the
checks through `SHIPPED_TYPOGRAPHY_SEVERITIES`/`TYPOGRAPHY_ALL_ENABLED` --
all `warn`, all `True` -- so a hardcoded `Severity.WARN` was indistinguishable
from a correctly-threaded one.
"""

from __future__ import annotations

import unittest

from src import rm_ats
from src.rm_model import MarginSource, Outcome, Severity, Typography
from src.rm_typography_catalog import TYPOGRAPHY
from tests.ats_pages import TYPOGRAPHY_ALL_ENABLED

#: Narrow on `top` AND `bottom` (both violate the 1.0in default), wide on
#: `left`/`right` (both pass) -- lets one test configure `top` away from the
#: shipped WARN and confirm `bottom`, left untouched, stays at its own
#: independently-configured value rather than picking up `top`'s override.
_NARROW_TOP_AND_BOTTOM = {"top": 0.25, "bottom": 0.3, "left": 1.5, "right": 1.5}


def _every_severity_warn() -> dict[str, Severity]:
    """A severity map covering the catalog, for calls that ignore severity."""
    return dict.fromkeys(TYPOGRAPHY, Severity.WARN)


class TestConfiguredSeverityReachesTheRow(unittest.TestCase):
    """What is configured is what is scored."""

    def test_a_margin_violation_carries_the_configured_severity(self) -> None:
        # `narrow_margin_top` shipped as WARN; configured to FAIL it must
        # score FAIL, or the config is decorative. `narrow_margin_bottom`
        # ALSO violates here but is left at WARN, so this proves the
        # configured value is per-check, not a global override.
        severities = _every_severity_warn() | {"narrow_margin_top": Severity.FAIL}
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in=_NARROW_TOP_AND_BOTTOM,
            margin_source=MarginSource.MEASURED,
        )
        findings = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=severities,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }
        self.assertEqual(findings["narrow_margin_top"].outcome, Outcome.VIOLATED)
        self.assertEqual(
            findings["narrow_margin_top"].configured_severity, Severity.FAIL
        )
        self.assertEqual(findings["narrow_margin_bottom"].outcome, Outcome.VIOLATED)
        self.assertEqual(
            findings["narrow_margin_bottom"].configured_severity, Severity.WARN
        )

    def test_a_margin_not_measured_row_carries_the_configured_severity(self) -> None:
        # The format-invariance property `not_measured_row` exists to
        # protect: the n/a row must agree with the measured row on what a
        # violation WOULD score.
        severities = _every_severity_warn() | {"narrow_margin_top": Severity.FAIL}
        typo = Typography(applicable=False, min_body_pt=None)
        row = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=severities,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }["narrow_margin_top"]
        self.assertFalse(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_margin_pass_stays_info_whatever_is_configured(self) -> None:
        # `pass_row`'s standing contract: INFO means "ran, nothing to
        # report", and no configured severity may promote a clean row into
        # the `--strict` failure set.
        severities = dict.fromkeys(TYPOGRAPHY, Severity.FAIL)
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in={"top": 1.5, "bottom": 1.5, "left": 1.5, "right": 1.5},
            margin_source=MarginSource.MEASURED,
        )
        row = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=severities,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }["narrow_margin_top"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_a_font_size_violation_carries_the_configured_severity(self) -> None:
        severities = _every_severity_warn() | {"small_body_font": Severity.FAIL}
        typo = Typography(applicable=True, min_body_pt=8.0)
        row = rm_ats.font_size_findings(
            typo,
            min_font_size=10.0,
            severities=severities,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )[0]
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_font_size_not_measured_row_carries_the_configured_severity(
        self,
    ) -> None:
        # Both not-measured branches: `applicable=False` reads
        # `rm_typography_catalog.NOT_MEASURED`, `applicable=True` with no
        # body text reads `NO_BODY_TEXT` -- both must honor `severities`.
        severities = _every_severity_warn() | {"small_body_font": Severity.FAIL}
        for typo in (
            Typography(applicable=False, min_body_pt=None),
            Typography(applicable=True, min_body_pt=None),
        ):
            row = rm_ats.font_size_findings(
                typo,
                min_font_size=10.0,
                severities=severities,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )[0]
            self.assertFalse(row.applicable, typo)
            self.assertEqual(row.configured_severity, Severity.FAIL, typo)

    def test_a_font_size_pass_stays_info_whatever_is_configured(self) -> None:
        severities = dict.fromkeys(TYPOGRAPHY, Severity.FAIL)
        typo = Typography(applicable=True, min_body_pt=11.0)
        row = rm_ats.font_size_findings(
            typo,
            min_font_size=10.0,
            severities=severities,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )[0]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
