"""Tests for `rm_config`: discovery, precedence, validation, and rendering."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import rm_ats_pipeline, rm_config
from src.rm_check_config import CheckSetting
from src.rm_model import BasisKind, Severity


class TestConfigDiscovery(unittest.TestCase):
    """Config file discovery order: explicit > cwd > XDG > home."""

    def test_explicit_missing_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.toml"
            with self.assertRaises(rm_config.ConfigError):
                rm_config.discover_config_path(missing, Path(tmp), {}, Path(tmp))

    def test_explicit_existing_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            explicit = root / "custom.toml"
            explicit.write_text("", encoding="utf-8", newline="\n")
            self.assertEqual(
                rm_config.discover_config_path(explicit, root, {}, root),
                explicit,
            )

    def test_cwd_xdg_home_fallback_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cwd = root / "cwd"
            xdg = root / "xdg"
            home = root / "home"
            cwd.mkdir()
            xdg.mkdir()
            home.mkdir()
            self.assertIsNone(rm_config.discover_config_path(None, cwd, {}, home))
            home_cfg = home / ".config" / "resumexray" / "config.toml"
            home_cfg.parent.mkdir(parents=True)
            home_cfg.write_text("", encoding="utf-8", newline="\n")
            self.assertEqual(
                rm_config.discover_config_path(None, cwd, {}, home), home_cfg
            )
            xdg_cfg = xdg / "resumexray" / "config.toml"
            xdg_cfg.parent.mkdir(parents=True)
            xdg_cfg.write_text("", encoding="utf-8", newline="\n")
            self.assertEqual(
                rm_config.discover_config_path(
                    None, cwd, {"XDG_CONFIG_HOME": str(xdg)}, home
                ),
                xdg_cfg,
            )
            cwd_cfg = cwd / "resumexray.toml"
            cwd_cfg.write_text("", encoding="utf-8", newline="\n")
            self.assertEqual(
                rm_config.discover_config_path(
                    None, cwd, {"XDG_CONFIG_HOME": str(xdg)}, home
                ),
                cwd_cfg,
            )


class TestConfigResolveAndRender(unittest.TestCase):
    """Three-layer resolution, type validation, and config rendering."""

    def test_default_config_and_flag_override(self) -> None:
        cfg = rm_config.default_config()
        self.assertIsNone(cfg.config_path)
        self.assertEqual(cfg.values["min_font_size"], 10.0)
        self.assertEqual(cfg.sources["min_font_size"], "default")

        overridden = rm_config.resolve(
            {"min_font_size": 9.5, "strict": None, "ignored": 123}, None
        )
        self.assertEqual(overridden.values["min_font_size"], 9.5)
        self.assertEqual(overridden.sources["min_font_size"], "flag")
        self.assertEqual(overridden.sources["strict"], "default")

    def test_toml_resolution_and_int_to_float_coercion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "resumexray.toml"
            cfg_path.write_text(
                'format = "json"\n'
                "min_font_size = 9\n"
                "strict = true\n"
                "[checks.no_embedded_headshot]\n"
                "enabled = false\n",
                encoding="utf-8",
                newline="\n",
            )
            cfg = rm_config.resolve({}, cfg_path)
        self.assertEqual(cfg.values["format"], "json")
        self.assertEqual(cfg.values["min_font_size"], 9.0)
        self.assertIsInstance(cfg.values["min_font_size"], float)
        self.assertTrue(cfg.values["strict"])
        self.assertEqual(cfg.sources["min_font_size"], "config")
        self.assertEqual(
            cfg.check_overrides, {"no_embedded_headshot": {"enabled": False}}
        )

    def test_toml_errors_raise_config_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Malformed TOML
            bad = root / "bad.toml"
            bad.write_text("min_font_size = [", encoding="utf-8", newline="\n")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad)

            # Unknown setting
            unknown = root / "unknown.toml"
            unknown.write_text("nope = 1\n", encoding="utf-8", newline="\n")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, unknown)

            # Wrong type (bool for float)
            wrong_bool = root / "wrong_bool.toml"
            wrong_bool.write_text(
                "min_font_size = true\n", encoding="utf-8", newline="\n"
            )
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, wrong_bool)

            # Wrong type (string for float)
            wrong_str = root / "wrong_str.toml"
            wrong_str.write_text(
                'min_font_size = "big"\n', encoding="utf-8", newline="\n"
            )
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, wrong_str)

            # Non-table checks
            bad_checks = root / "bad_checks.toml"
            bad_checks.write_text('checks = "nope"\n', encoding="utf-8", newline="\n")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad_checks)

            # Non-table check row
            bad_row = root / "bad_row.toml"
            bad_row.write_text(
                '[checks]\nfoo = "bar"\n', encoding="utf-8", newline="\n"
            )
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad_row)

    def test_render_show_config_with_and_without_checks(self) -> None:
        cfg = rm_config.default_config()
        bare = rm_config.render_show_config(cfg)
        self.assertIn("config file: (none found)", bare)
        self.assertNotIn("checks (", bare)

        checks = {
            "a_fail": CheckSetting(
                severity=Severity.FAIL,
                enabled=True,
                basis=BasisKind.MECHANICAL,
                source="default",
            ),
            "b_info": CheckSetting(
                severity=Severity.INFO,
                enabled=True,
                basis=BasisKind.CONVENTION,
                source="default",
            ),
            "c_disabled": CheckSetting(
                severity=Severity.WARN,
                enabled=False,
                basis=BasisKind.MEASURED,
                source="config",
            ),
        }
        rendered = rm_config.render_show_config(cfg, checks=checks)
        self.assertIn("checks (3):", rendered)
        self.assertIn("not gating", rendered)
        self.assertIn("disabled", rendered)

    def test_resolve_and_pipeline_reject_invalid_format_and_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_fmt = root / "bad_fmt.toml"
            bad_fmt.write_text('format = "yaml"\n', encoding="utf-8", newline="\n")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad_fmt)

            bad_font = root / "bad_font.toml"
            bad_font.write_text("min_font_size = 0.0\n", encoding="utf-8", newline="\n")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad_font)

            nan_margin = root / "nan_margin.toml"
            nan_margin.write_text(
                "min_margin_inches = nan\n", encoding="utf-8", newline="\n"
            )
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, nan_margin)

        with self.assertRaises(rm_config.ConfigError):
            rm_config.resolve({"format": "xml"}, None)
        with self.assertRaises(rm_config.ConfigError):
            rm_config.resolve({"min_font_size": True}, None)
        with self.assertRaises(rm_config.ConfigError):
            rm_config.resolve({"min_margin_inches": -1.0}, None)

        with self.assertRaises(rm_config.ConfigError):
            rm_ats_pipeline.build_ats_report("text", min_font_size=0.0)
        with self.assertRaises(rm_config.ConfigError):
            rm_ats_pipeline.build_ats_report("text", min_margin_inches=float("inf"))
        with self.assertRaises(rm_config.ConfigError):
            rm_ats_pipeline.build_ats_report(
                "text",
                min_font_size=True,  # type: ignore[arg-type]
            )
