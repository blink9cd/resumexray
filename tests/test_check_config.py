"""`rm_check_config.merge`: the `[checks]` TOML layer over a family's shipped severities.

Every test below constructs `shipped`/`overrides`/`kinds` directly rather than
reading a real `data/*.json` -- `merge` is pure and takes already-parsed
mappings, the same reason `rm_trap_catalog.parse_severities` does (that
module's own docstring). That proves `merge` is correct in isolation; it
proves nothing about whether `rm_ats_pipeline.build_ats_report` actually
threads a real override into it. Two other files carry that half, each
checked to genuinely contain what it claims before being cited here:

- `tests/test_ats_pipeline_checks.py` drives `build_ats_report` on a real
  fixture through a real override and asserts the resulting finding's
  severity/outcome changed -- one test per severity/enabled loader
  (`rm_ats_loaders.load_trap_severities`, `load_trap_enabled`,
  `load_typography_severities`, `load_typography_enabled`,
  `load_best_practices_checks`),
  proving each call site is wired rather than merely assuming it.
- `tests/test_cli_ats_config.py`'s `test_an_invalid_checks_entry_is_a_usage_
  error_not_a_crash` drives a real `[checks]` entry through `main(argv)` and
  asserts an invalid one exits 2 with a clean message rather than a
  traceback -- the regression test for `ra_cli_runner.run_analysis_command`
  catching `rm_config.ConfigError` raised from inside `build_report`.
"""

from __future__ import annotations

import unittest

from src import rm_check_config, rm_config
from src.rm_model_enums import BasisKind, Severity


class MergeTests(unittest.TestCase):
    """The two-layer precedence and each `CheckSetting` field it produces."""

    def test_an_override_wins_over_the_shipped_default(self) -> None:
        merged = rm_check_config.merge(
            shipped={"page_count": {"severity": "warn"}},
            overrides={"page_count": {"severity": "fail"}},
            kinds={"page_count": BasisKind.CONVENTION},
        )
        self.assertEqual(merged["page_count"].severity, Severity.FAIL)
        self.assertEqual(merged["page_count"].source, "config")

    def test_an_un_overridden_check_reports_the_shipped_default(self) -> None:
        merged = rm_check_config.merge(
            shipped={"page_count": {"severity": "warn"}},
            overrides={},
            kinds={"page_count": BasisKind.CONVENTION},
        )
        self.assertEqual(merged["page_count"].severity, Severity.WARN)
        self.assertEqual(merged["page_count"].source, "default")

    def test_basis_is_carried_onto_the_merged_row(self) -> None:
        merged = rm_check_config.merge(
            shipped={"multi_column": {"severity": "warn"}},
            overrides={},
            kinds={"multi_column": BasisKind.MECHANICAL},
        )
        self.assertEqual(merged["multi_column"].basis, BasisKind.MECHANICAL)

    def test_enabled_defaults_to_true_when_neither_layer_sets_it(self) -> None:
        merged = rm_check_config.merge(
            shipped={"page_count": {"severity": "warn"}},
            overrides={},
            kinds={"page_count": BasisKind.CONVENTION},
        )
        self.assertTrue(merged["page_count"].enabled)

    def test_an_override_can_disable_a_convention_check(self) -> None:
        merged = rm_check_config.merge(
            shipped={"page_count": {"severity": "warn"}},
            overrides={"page_count": {"enabled": False}},
            kinds={"page_count": BasisKind.CONVENTION},
        )
        self.assertFalse(merged["page_count"].enabled)
        self.assertEqual(merged["page_count"].source, "config")

    def test_an_override_naming_no_such_check_id_raises(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "typo_column"):
            rm_check_config.merge(
                shipped={"multi_column": {"severity": "warn"}},
                overrides={"typo_column": {"severity": "info"}},
                kinds={"multi_column": BasisKind.MECHANICAL},
            )

    def test_a_check_id_belonging_to_a_different_family_is_not_falsely_unknown(
        self,
    ) -> None:
        # The whole `[checks]` table is passed to every family's call
        # unfiltered (this module's own docstring): an override meant for a
        # DIFFERENT family's check must not raise here merely because this
        # family's `shipped` does not carry that id -- `kinds`, not
        # `shipped`, is what rule 1 checks unknown ids against.
        merged = rm_check_config.merge(
            shipped={"multi_column": {"severity": "warn"}},
            overrides={"narrow_margin_top": {"severity": "info"}},
            kinds={
                "multi_column": BasisKind.MECHANICAL,
                "narrow_margin_top": BasisKind.CONVENTION,
            },
        )
        self.assertEqual(merged["multi_column"].source, "default")

    def test_a_shipped_check_with_no_declared_basis_raises(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "multi_column"):
            rm_check_config.merge(
                shipped={"multi_column": {"severity": "warn"}},
                overrides={},
                kinds={},
            )

    def test_an_unknown_key_inside_a_checks_table_raises(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "max_pages"):
            rm_check_config.merge(
                shipped={"page_count": {"severity": "warn", "max_pages": 2}},
                overrides={"page_count": {"max_pages": 3}},
                kinds={"page_count": BasisKind.CONVENTION},
            )

    def test_an_invalid_severity_names_the_offending_check(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "page_count"):
            rm_check_config.merge(
                shipped={"page_count": {"severity": "warn"}},
                overrides={"page_count": {"severity": "critical"}},
                kinds={"page_count": BasisKind.CONVENTION},
            )

    def test_a_missing_shipped_severity_raises_naming_the_check(self) -> None:
        # The best-practices asymmetry this module's docstring closes:
        # `rm_practices._severity` used to default a missing `severity` key
        # to INFO rather than raise -- the same quiet-disable loophole rule 5
        # closes for `info` on a non-convention check, one layer earlier.
        with self.assertRaisesRegex(rm_config.ConfigError, "page_count"):
            rm_check_config.merge(
                shipped={"page_count": {}},
                overrides={},
                kinds={"page_count": BasisKind.CONVENTION},
            )

    def test_enabled_on_a_non_convention_check_raises(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "mechanical"):
            rm_check_config.merge(
                shipped={"multi_column": {"severity": "warn"}},
                overrides={"multi_column": {"enabled": False}},
                kinds={"multi_column": BasisKind.MECHANICAL},
            )

    def test_a_shipped_enabled_key_on_a_non_convention_check_also_raises(self) -> None:
        # Rule 4 is checked on the EFFECTIVE key presence, not only on an
        # override: a shipped row carrying `"enabled"` on a non-convention
        # check would advertise the same non-existent knob a TOML override
        # would (this module's own docstring).
        with self.assertRaisesRegex(rm_config.ConfigError, "multi_column"):
            rm_check_config.merge(
                shipped={"multi_column": {"severity": "warn", "enabled": True}},
                overrides={},
                kinds={"multi_column": BasisKind.MECHANICAL},
            )

    def test_a_non_boolean_enabled_value_raises(self) -> None:
        with self.assertRaisesRegex(rm_config.ConfigError, "page_count"):
            rm_check_config.merge(
                shipped={"page_count": {"severity": "warn"}},
                overrides={"page_count": {"enabled": "no"}},
                kinds={"page_count": BasisKind.CONVENTION},
            )


class RuleFiveTests(unittest.TestCase):
    """`info` is refused where `enabled = false` would be, and for one reason.

    Both reach the same exit code: `counts_as_failure` acts only on a
    VIOLATED row whose severity is not INFO, so quieting a check to `info`
    removes it from `--strict` exactly as disabling it does. Guarding one
    door and leaving the other open is not a gate.
    """

    def test_info_on_a_mechanical_check_is_refused(self) -> None:
        with self.assertRaises(rm_config.ConfigError) as caught:
            rm_check_config.merge(
                shipped={"multi_column": {"severity": "warn"}},
                overrides={"multi_column": {"severity": "info"}},
                kinds={"multi_column": BasisKind.MECHANICAL},
            )
        self.assertIn("multi_column", str(caught.exception))
        self.assertIn("mechanical", str(caught.exception))
        # The message must name the honest alternative, not just refuse
        # (Step 3, rule 5's own wording) -- without this assertion, the
        # "Choose 'warn' or 'fail' instead" clause could be deleted with
        # this test still green.
        self.assertIn("Choose 'warn' or 'fail'", str(caught.exception))

    def test_info_on_a_convention_check_is_accepted(self) -> None:
        merged = rm_check_config.merge(
            shipped={"narrow_margin_top": {"severity": "warn"}},
            overrides={"narrow_margin_top": {"severity": "info"}},
            kinds={"narrow_margin_top": BasisKind.CONVENTION},
        )
        self.assertEqual(merged["narrow_margin_top"].severity, Severity.INFO)
        self.assertEqual(merged["narrow_margin_top"].source, "config")

    def test_a_shipped_info_default_on_a_convention_check_is_accepted(self) -> None:
        # The only check that ships at `info` -- `no_embedded_headshot` -- is
        # a `convention`. Proven here without the real data file: a SHIPPED
        # (not overridden) `info` on a convention check must merge cleanly,
        # the same as an overridden one does above.
        merged = rm_check_config.merge(
            shipped={"no_embedded_headshot": {"severity": "info"}},
            overrides={},
            kinds={"no_embedded_headshot": BasisKind.CONVENTION},
        )
        self.assertEqual(merged["no_embedded_headshot"].severity, Severity.INFO)
        self.assertEqual(merged["no_embedded_headshot"].source, "default")


if __name__ == "__main__":
    unittest.main()
