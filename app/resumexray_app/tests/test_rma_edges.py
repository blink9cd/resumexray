"""Edge-case tests for settings, validation, export errors, and platform paths."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

_BRIDGE_DIR = Path(__file__).resolve().parents[1]
_PROJECT = _BRIDGE_DIR.parents[1]
sys.path.insert(0, str(_BRIDGE_DIR / "src"))
sys.path.insert(0, str(_PROJECT))

import rma_actions  # noqa: E402 - bridge src/ inserted above

_CLEAN_PDF = _PROJECT / "samples" / "clean_single.pdf"


class BridgeEdgesTest(unittest.TestCase):
    """Settings, validation, error-mapping, and platform-path edge cases."""

    def test_diff_missing_file_returns_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            reply = rma_actions.dispatch_action(
                "diff",
                {"before": str(_CLEAN_PDF), "after": str(tmp_path / "missing.pdf")},
                settings_path=tmp_path / "settings.json",
            )
            self.assertFalse(reply["ok"])
            self.assertEqual(reply["code"], "not_found")

    def test_export_validation_errors_and_symlink_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"
            out = tmp_path / "out.txt"
            cases: list[dict[str, object]] = [
                {"mode": "bogus", "format": "text", "output": str(out)},
                {
                    "mode": "check",
                    "format": "xml",
                    "output": str(out),
                    "path": str(_CLEAN_PDF),
                },
                {"mode": "check", "format": "text", "output": str(out)},
                {"mode": "diff", "format": "text", "output": str(out)},
            ]
            for payload in cases:
                reply = rma_actions.dispatch_action(
                    "export", payload, settings_path=settings_file
                )
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["code"], "bad_request")

            with mock.patch.object(Path, "is_symlink", return_value=True):
                sym_reply = rma_actions.dispatch_action(
                    "export",
                    {
                        "mode": "check",
                        "format": "text",
                        "output": str(out),
                        "path": str(_CLEAN_PDF),
                    },
                    settings_path=settings_file,
                )
            self.assertEqual(sym_reply["code"], "bad_request")

    def test_get_and_save_settings_roundtrip_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            initial = rma_actions.dispatch_action(
                "get-settings", {}, settings_path=settings_file
            )
            self.assertTrue(initial["ok"])
            data = initial["data"]
            assert isinstance(data, dict)
            self.assertIsNone(data["warning"])
            checks = data["configurable_checks"]
            assert isinstance(checks, list)
            self.assertGreater(len(checks), 0)
            for item in checks:
                self.assertEqual(sorted(item.keys()), ["family", "id", "title"])

            saved = rma_actions.dispatch_action(
                "save-settings",
                {
                    "min_font_size": 10.5,
                    "min_margin_inches": 0.75,
                    "disabled_checks": ["no_embedded_headshot"],
                },
                settings_path=settings_file,
            )
            self.assertTrue(saved["ok"])
            saved_data = saved["data"]
            assert isinstance(saved_data, dict)
            self.assertEqual(
                saved_data["settings"],
                {
                    "min_font_size": 10.5,
                    "min_margin_inches": 0.75,
                    "disabled_checks": ["no_embedded_headshot"],
                },
            )

            invalid = rma_actions.dispatch_action(
                "save-settings",
                {
                    "min_font_size": -2.0,
                    "min_margin_inches": 1.0,
                    "disabled_checks": [],
                },
                settings_path=settings_file,
            )
            self.assertFalse(invalid["ok"])
            self.assertEqual(invalid["code"], "invalid_settings")

    def test_selfcheck_unknown_action_and_error_mapping(self) -> None:
        reply = rma_actions.dispatch_action("selfcheck", {})
        self.assertEqual(reply["schema"], 1)
        self.assertTrue(reply["ok"])
        data = reply["data"]
        assert isinstance(data, dict)
        self.assertTrue(data["ok"])

        unknown = rma_actions.dispatch_action("no-such-action", {})
        self.assertEqual(unknown["code"], "bad_request")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"

            extra = rma_actions.dispatch_action(
                "selfcheck", {"unexpected": 1}, settings_path=settings_file
            )
            self.assertEqual(extra["code"], "bad_request")

            bad_path = rma_actions.dispatch_action(
                "check", {"path": "bad\x00path.pdf"}, settings_path=settings_file
            )
            self.assertEqual(bad_path["code"], "bad_request")

            dir_reply = rma_actions.dispatch_action(
                "check", {"path": str(tmp_path)}, settings_path=settings_file
            )
            self.assertEqual(dir_reply["code"], "bad_request")

            with mock.patch.object(
                rma_actions.rm_ats_pipeline,
                "build_ats_report",
                side_effect=rma_actions.rm_data_files.DataFileError("corrupt data"),
            ):
                df_reply = rma_actions.dispatch_action(
                    "check", {"path": str(_CLEAN_PDF)}, settings_path=settings_file
                )
            self.assertEqual(df_reply["code"], "data_error")

            with mock.patch.object(
                rma_actions.rm_ats_pipeline,
                "build_ats_report",
                side_effect=OSError("disk full"),
            ):
                io_reply = rma_actions.dispatch_action(
                    "check", {"path": str(_CLEAN_PDF)}, settings_path=settings_file
                )
            self.assertEqual(io_reply["code"], "io_error")

    def test_default_settings_path_env_and_platforms(self) -> None:
        with mock.patch.dict(
            os.environ, {"RESUMEXRAY_SETTINGS_PATH": "/tmp/custom.json"}
        ):
            self.assertEqual(
                rma_actions.default_settings_path(), Path("/tmp/custom.json")
            )
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(Path, "home", return_value=Path("/fake-home")),
        ):
            path = rma_actions.default_settings_path()
            self.assertEqual(path.name, "settings.json")
            self.assertIn("Application Support", path.parts)
        with (
            mock.patch.dict(os.environ, {"APPDATA": "/tmp/roaming"}, clear=True),
            mock.patch.object(sys, "platform", "win32"),
        ):
            path = rma_actions.default_settings_path()
            self.assertEqual(path.name, "settings.json")
            self.assertIn("ResumeXray", path.parts)
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(Path, "home", return_value=Path("/fake-home")),
        ):
            self.assertEqual(rma_actions.default_settings_path().name, "settings.json")
        with (
            mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/xdg"}, clear=True),
            mock.patch.object(sys, "platform", "linux"),
        ):
            path = rma_actions.default_settings_path()
            self.assertEqual(path.name, "settings.json")
            self.assertIn("resumexray", path.parts)
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "home", return_value=Path("/fake-home")),
        ):
            self.assertEqual(rma_actions.default_settings_path().name, "settings.json")

    def test_pdf_limit_exceeded_and_page_count_family(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            with mock.patch.object(
                rma_actions.rm_ats_pipeline,
                "build_ats_report",
                side_effect=rma_actions.rm_pdf_limits.PdfLimitExceeded(
                    "too many pages"
                ),
            ):
                reply = rma_actions.dispatch_action(
                    "check", {"path": str(_CLEAN_PDF)}, settings_path=settings_file
                )
            self.assertFalse(reply["ok"])
            self.assertEqual(reply["code"], "pdf_limit_exceeded")
            self.assertIn("too many pages", str(reply["error"]))

            settings_reply = rma_actions.dispatch_action(
                "get-settings", {}, settings_path=settings_file
            )
            data = settings_reply["data"]
            assert isinstance(data, dict)
            checks = {c["id"]: c["family"] for c in data["configurable_checks"]}
            self.assertEqual(checks["page_count"], "Typography & Margins")

    def test_export_mode_0600_and_staged_cleanup_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"
            out = tmp_path / "private.md"
            reply = rma_actions.dispatch_action(
                "export",
                {
                    "mode": "check",
                    "format": "markdown",
                    "output": str(out),
                    "path": str(_CLEAN_PDF),
                },
                settings_path=settings_file,
            )
            self.assertTrue(reply["ok"])
            if os.name == "posix":
                self.assertEqual(out.stat().st_mode & 0o777, 0o600)

            stage_root = tmp_path / "stage"
            stage_root.mkdir(mode=0o700)
            with (
                mock.patch.object(
                    rma_actions, "_staging_root", return_value=stage_root
                ),
                mock.patch.object(
                    rma_actions.atomic_write,
                    "replace_text",
                    side_effect=OSError("disk full"),
                ),
            ):
                failed = rma_actions.dispatch_action(
                    "export",
                    {"mode": "check", "format": "text", "path": str(_CLEAN_PDF)},
                    settings_path=settings_file,
                )
            self.assertFalse(failed["ok"])
            self.assertEqual(failed["code"], "io_error")
            self.assertEqual(list(stage_root.iterdir()), [])

            with (
                mock.patch.object(
                    rma_actions, "_staging_root", return_value=stage_root
                ),
                mock.patch.object(
                    rma_actions.rm_strip_metadata,
                    "strip_document_metadata",
                    side_effect=OSError("write failed"),
                ),
            ):
                strip_failed = rma_actions.dispatch_action(
                    "strip-metadata",
                    {"path": str(_CLEAN_PDF)},
                    settings_path=settings_file,
                )
            self.assertFalse(strip_failed["ok"])
            self.assertEqual(strip_failed["code"], "io_error")
            self.assertEqual(list(stage_root.iterdir()), [])

    def test_sanitize_suggested_name_and_stale_stage_sweep(self) -> None:
        self.assertEqual(
            rma_actions._sanitize_suggested_name("\u202e\x07...", ""),
            "resume_clean",
        )
        self.assertEqual(
            rma_actions._sanitize_suggested_name("a/b\\c\u202etest", ".pdf"),
            "abctest_clean.pdf",
        )
        long_name = rma_actions._sanitize_suggested_name("x" * 200, ".docx")
        self.assertLessEqual(len(long_name), 120)
        self.assertTrue(long_name.endswith("_clean.docx"))

        cjk_name = rma_actions._sanitize_suggested_name("履歴書🎉" * 40, ".pdf")
        self.assertLessEqual(len(cjk_name), 120)
        self.assertLessEqual(len(cjk_name.encode("utf-8")), 180)
        self.assertTrue(cjk_name.endswith("_clean.pdf"))

        long_suffix = rma_actions._sanitize_suggested_name("cv", "." + "a" * 40)
        self.assertTrue(long_suffix.endswith("_clean." + "a" * 15))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with (
                mock.patch.object(tempfile, "gettempdir", return_value=str(tmp_path)),
                mock.patch.object(sys, "platform", "win32"),
            ):
                win_root = rma_actions._staging_root()
                self.assertEqual(win_root, tmp_path / "resumexray-stage")

            self.assertFalse(rma_actions._is_safe_staging_dir(tmp_path / "missing"))

            if sys.platform != "win32":
                suffix = f"-{os.getuid()}"
                sym_target = tmp_path / "outside"
                sym_target.mkdir()
                sym_root = tmp_path / f"resumexray-stage{suffix}"
                sym_root.symlink_to(sym_target)
                with mock.patch.object(
                    tempfile, "gettempdir", return_value=str(tmp_path)
                ):
                    fallback = rma_actions._staging_root()
                self.assertNotEqual(fallback, sym_root)
                self.assertNotEqual(fallback.resolve(), sym_target.resolve())
                fallback.rmdir()
                sym_root.unlink()

                wide_root = tmp_path / f"resumexray-stage{suffix}"
                wide_root.mkdir()
                wide_root.chmod(0o777)
                with mock.patch.object(
                    tempfile, "gettempdir", return_value=str(tmp_path)
                ):
                    fallback_wide = rma_actions._staging_root()
                self.assertNotEqual(fallback_wide, wide_root)
                self.assertEqual(wide_root.lstat().st_mode & 0o777, 0o777)
                fallback_wide.rmdir()
                wide_root.rmdir()

            stage_root = tmp_path / "stage"
            stage_root.mkdir(mode=0o700)
            old_dir = stage_root / "export-old"
            old_dir.mkdir()
            (old_dir / "report.md").write_bytes(b"stale")
            fresh_dir = stage_root / "export-fresh"
            fresh_dir.mkdir()
            os.utime(old_dir, (1_000_000, 1_000_000))

            vanished_entry = mock.Mock(spec=Path)
            vanished_entry.lstat.side_effect = OSError("gone")
            real_iterdir = Path.iterdir

            def _iter_with_vanished(self_path: Path) -> Iterator[Path]:
                yield vanished_entry
                yield from real_iterdir(self_path)

            with (
                mock.patch.object(
                    rma_actions.rma_staging,
                    "fixed_staging_root",
                    return_value=stage_root,
                ),
                mock.patch.object(Path, "iterdir", _iter_with_vanished),
            ):
                rma_actions._sweep_stale_staging(max_age_seconds=60.0)

            self.assertFalse(old_dir.exists())
            self.assertTrue(fresh_dir.exists())

    def test_strip_metadata_uses_detected_format_and_propagates_pdf_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"
            mislabeled = tmp_path / "resume.txt"
            mislabeled.write_bytes(_CLEAN_PDF.read_bytes())

            reply = rma_actions.dispatch_action(
                "strip-metadata",
                {"path": str(mislabeled)},
                settings_path=settings_file,
            )
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertEqual(data["suggested_name"], "resume_clean.pdf")
            self.assertTrue(str(data["output"]).endswith("resume_clean.pdf"))

            stage_root = tmp_path / "stage"
            stage_root.mkdir(mode=0o700)
            with (
                mock.patch.object(
                    rma_actions, "_staging_root", return_value=stage_root
                ),
                mock.patch.object(
                    rma_actions.rm_strip_metadata,
                    "strip_document_metadata",
                    side_effect=rma_actions.rm_pdf_limits.PdfLimitExceeded(
                        "pdf budget exceeded"
                    ),
                ),
            ):
                limit_reply = rma_actions.dispatch_action(
                    "strip-metadata",
                    {"path": str(_CLEAN_PDF)},
                    settings_path=settings_file,
                )
            self.assertFalse(limit_reply["ok"])
            self.assertEqual(limit_reply["code"], "pdf_limit_exceeded")
            self.assertEqual(list(stage_root.iterdir()), [])

    def test_load_sample_two_page_resume_has_distinct_page_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "two_page_resume.pdf"},
                settings_path=settings_file,
            )
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertEqual(data["display_name"], "two_page_resume.pdf")
            report = data["report"]
            assert isinstance(report, dict)
            violated = [f for f in report["findings"] if f.get("outcome") == "violated"]
            p1_ids = {f["check_id"] for f in violated if f.get("page") == 1}
            p2_ids = {f["check_id"] for f in violated if f.get("page") == 2}
            self.assertIn("narrow_margin_top", p1_ids)
            self.assertIn("multi_column", p1_ids)
            self.assertIn("narrow_margin_left", p2_ids)
            self.assertIn("sparse_trailing_page", p2_ids)

    def test_load_sample_clean_pdf_and_two_column_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            clean_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "alex_rivera_resume.pdf"},
                settings_path=settings_file,
            )
            self.assertTrue(clean_reply["ok"])
            clean_data = clean_reply["data"]
            assert isinstance(clean_data, dict)
            self.assertEqual(clean_data["display_name"], "alex_rivera_resume.pdf")
            clean_report = clean_data["report"]
            assert isinstance(clean_report, dict)
            fail_or_warn = [
                f
                for f in (
                    *clean_report["findings"],
                    *clean_report["metadata_findings"],
                )
                if f.get("outcome") == "violated"
                and f.get("configured_severity") in {"fail", "warn"}
            ]
            self.assertEqual(fail_or_warn, [])

            docx_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "two_column_resume.docx"},
                settings_path=settings_file,
            )
            self.assertTrue(docx_reply["ok"])
            docx_data = docx_reply["data"]
            assert isinstance(docx_data, dict)
            docx_report = docx_data["report"]
            assert isinstance(docx_report, dict)
            violated_ids = {
                f["check_id"]
                for f in docx_report["findings"]
                if f.get("outcome") == "violated"
            }
            self.assertIn("multi_column", violated_ids)
            preview = docx_data["document_preview"]
            assert isinstance(preview, dict)
            blocks = preview["blocks"]
            assert isinstance(blocks, list)
            self.assertTrue(any(b.get("columns") is None for b in blocks))
            self.assertTrue(any(b.get("columns") == 2 for b in blocks))


if __name__ == "__main__":  # pragma: no cover - direct test execution
    unittest.main()
