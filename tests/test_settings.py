"""Tests for atomic local user settings persistence and safe recovery."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from src import rm_ats_pipeline, rm_settings
from src.rm_settings import UserSettings, load_user_settings, save_user_settings


class TestUserSettingsLoadAndSave(unittest.TestCase):
    """Round-trip persistence, atomic write, and recovery from invalid inputs."""

    def test_missing_file_returns_defaults_without_warning(self) -> None:
        """A fresh install with no settings file loads defaults silently."""
        with tempfile.TemporaryDirectory() as tmp:
            settings, warning = load_user_settings(Path(tmp) / "settings.json")
        self.assertEqual(settings, UserSettings.defaults())
        self.assertIsNone(warning)

    def test_save_and_load_roundtrip(self) -> None:
        """Valid settings persist atomically and reload identically."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "settings.json"
            original = UserSettings(
                min_font_size=9.5,
                min_margin_inches=0.75,
                disabled_checks=("document_metadata", "no_embedded_headshot"),
            )
            save_user_settings(path, original)
            self.assertTrue(path.is_file())
            if sys.platform != "win32":  # pragma: no cover - POSIX permission check
                mode = stat.S_IMODE(os.stat(path).st_mode)
                self.assertEqual(mode, 0o600)
            loaded, warning = load_user_settings(path)
        self.assertEqual(loaded, original)
        self.assertIsNone(warning)

    def test_load_recovers_from_corrupt_json(self) -> None:
        """Malformed JSON falls back to defaults with a non-None warning."""
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "settings.json"
            bad.write_text("{not json", encoding="utf-8", newline="\n")
            settings, warning = load_user_settings(bad)
        self.assertEqual(settings, UserSettings.defaults())
        self.assertIsNotNone(warning)

    def test_load_recovers_from_non_object_json(self) -> None:
        """A JSON array or scalar recovers safely to defaults with a warning."""
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "settings.json"
            bad.write_text("[1, 2, 3]", encoding="utf-8", newline="\n")
            settings, warning = load_user_settings(bad)
        self.assertEqual(settings, UserSettings.defaults())
        self.assertIsNotNone(warning)

    def test_load_recovers_from_unreadable_path(self) -> None:
        """A directory standing at the settings path recovers safely with a warning."""
        with tempfile.TemporaryDirectory() as tmp:
            as_dir = Path(tmp) / "settings.json"
            as_dir.mkdir()
            settings, warning = load_user_settings(as_dir)
        self.assertEqual(settings, UserSettings.defaults())
        self.assertIsNotNone(warning)

    def test_load_recovers_from_negative_or_invalid_thresholds(self) -> None:
        """Negative, zero, boolean, or non-finite thresholds recover to defaults."""
        bad_payloads: list[dict[str, object]] = [
            {"min_font_size": -4.0},
            {"min_font_size": 0},
            {"min_font_size": True},
            {"min_font_size": "ten"},
            {"min_margin_inches": -0.5},
            {"min_margin_inches": 0.0},
            {"min_margin_inches": False},
            {"unknown_key": 123},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            for payload in bad_payloads:
                path.write_text(json.dumps(payload), encoding="utf-8", newline="\n")
                settings, warning = load_user_settings(path)
                self.assertEqual(settings, UserSettings.defaults(), msg=str(payload))
                self.assertIsNotNone(warning, msg=str(payload))

    def test_load_recovers_from_unknown_or_non_convention_check_ids(self) -> None:
        """Unknown check IDs or non-convention checks cannot be disabled."""
        bad_payloads: list[dict[str, object]] = [
            {"disabled_checks": ["totally_made_up_check"]},
            {"disabled_checks": ["layout_tables"]},  # mechanical, not convention
            {"disabled_checks": "no_embedded_headshot"},  # not a list
            {"disabled_checks": [42]},  # non-string entry
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            for payload in bad_payloads:
                path.write_text(json.dumps(payload), encoding="utf-8", newline="\n")
                settings, warning = load_user_settings(path)
                self.assertEqual(settings, UserSettings.defaults(), msg=str(payload))
                self.assertIsNotNone(warning, msg=str(payload))

    def test_save_rejects_invalid_settings(self) -> None:
        """Programmatically invalid UserSettings raises ValueError on save."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            with self.assertRaises(ValueError):
                save_user_settings(path, UserSettings(min_font_size=-1.0))
            with self.assertRaises(ValueError):
                save_user_settings(
                    path, UserSettings(disabled_checks=("unknown_check",))
                )
            with self.assertRaises(ValueError):
                save_user_settings(
                    path, UserSettings(disabled_checks=("layout_tables",))
                )
            self.assertFalse(path.exists())

    def test_to_effective_config_runs_pipeline_cleanly(self) -> None:
        """EffectiveConfig built from UserSettings applies thresholds and disables checks."""
        settings = UserSettings(
            min_font_size=9.0,
            min_margin_inches=0.5,
            disabled_checks=("no_embedded_headshot",),
        )
        cfg = settings.to_effective_config()
        self.assertEqual(cfg.values["min_font_size"], 9.0)
        self.assertEqual(cfg.values["min_margin_inches"], 0.5)
        self.assertEqual(
            cfg.check_overrides, {"no_embedded_headshot": {"enabled": False}}
        )
        report = rm_ats_pipeline.build_ats_report(
            "Alex Rivera\nalex.rivera@example.com | 555-010-2020\nEXPERIENCE\n"
            "Engineer (2021 - Present)\nEDUCATION\nB.S. (2018)\nSKILLS\nPython\n",
            cfg,
        )
        headshot = next(
            f for f in report.all_findings() if f.check_id == "no_embedded_headshot"
        )
        self.assertFalse(headshot.applicable)

    def test_configurable_check_ids_returns_convention_checks(self) -> None:
        """configurable_check_ids includes convention checks and excludes mechanical ones."""
        ids = rm_settings.configurable_check_ids()
        self.assertIn("no_embedded_headshot", ids)
        self.assertIn("document_metadata", ids)
        self.assertNotIn("layout_tables", ids)
        self.assertNotIn("tracked_changes", ids)
        self.assertEqual(tuple(sorted(ids)), ids)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
