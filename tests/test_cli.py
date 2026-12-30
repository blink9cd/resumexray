"""Tests for the ResumeXray CLI entry point (`resumexray.py` and `src/rm_cli.py`)."""

from __future__ import annotations

import argparse
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import resumexray
from src import rm_ats_pipeline, rm_cli, rm_pdf_limits, rm_settings

sys.path.append(str(Path(__file__).resolve().parent.parent / "bounded_run"))

import bounded_run  # noqa: E402 - resolved via bounded sys.path search above

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT_ROOT / "resumexray.py"


def _write_text_resume(path: Path, *, include_contact: bool = True) -> Path:
    """Write a synthetic plain-text resume for CLI tests."""
    lines = ["Alex Rivera"]
    if include_contact:
        lines.append("alex.rivera@example.com | 555-010-2020")
    lines.extend(
        [
            "",
            "EXPERIENCE",
            "Senior Engineer, Example Corp (2021 - Present)",
            "- Built offline document inspection pipelines.",
            "",
            "EDUCATION",
            "B.S. Computer Science, State University (2018)",
            "",
            "SKILLS",
            "Python, SQL, Linux",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


def _run_in_process(argv: list[str]) -> tuple[int, str, str]:
    """Run `resumexray.main(argv)` capturing stdout and stderr."""
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = resumexray.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestHelpFormatter(unittest.TestCase):
    """Help output hides `(default: None)` on required options (Python 3.12 safe)."""

    def test_required_option_help_omits_default_none(self) -> None:
        """CleanDefaultsHelpFormatter returns action.help unchanged when required."""
        formatter = rm_cli.CleanDefaultsHelpFormatter(prog="resumexray")
        required_action = argparse.Action(
            option_strings=["--mode"],
            dest="mode",
            default=None,
            required=True,
            help="Operation mode.",
        )
        optional_action = argparse.Action(
            option_strings=["--format"],
            dest="format",
            default="text",
            required=False,
            help="Output format.",
        )
        self.assertEqual(formatter._get_help_string(required_action), "Operation mode.")
        opt_help = formatter._get_help_string(optional_action)
        self.assertIsNotNone(opt_help)
        assert opt_help is not None
        self.assertIn("%(default)s", opt_help)

    def test_cli_help_renders_cleanly_via_subprocess(self) -> None:
        """Live subprocess `--help` succeeds and omits `(default: None)` on --mode."""
        proc = bounded_run.run_bounded(
            [sys.executable, str(SCRIPT), "--help"],
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("--mode", proc.stdout)
        self.assertIn("--input", proc.stdout)
        self.assertIn("--before", proc.stdout)
        self.assertIn("--after", proc.stdout)
        self.assertIn("--strict", proc.stdout)
        for line in proc.stdout.splitlines():
            if "--mode" in line:
                self.assertNotIn("(default: None)", line)


class TestCliCheckMode(unittest.TestCase):
    """`--mode check` across formats, output file, thresholds, config, and strict."""

    def test_check_json_text_markdown_and_output_file(self) -> None:
        """`--mode check` supports json, text, markdown, and atomic `--output`."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            resume = _write_text_resume(tmp_dir / "resume.txt")
            out_file = tmp_dir / "report.json"

            code, stdout, stderr = _run_in_process(
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--format",
                    "json",
                    "--output",
                    str(out_file),
                ]
            )
            self.assertEqual(code, 0, msg=stderr)
            self.assertEqual(stdout, "")
            if sys.platform != "win32":  # pragma: no cover - POSIX permission check
                self.assertEqual(stat.S_IMODE(os.stat(out_file).st_mode), 0o600)
            payload = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["source_format"], "text")
            self.assertIn("Alex Rivera", payload["extracted_text"])

            code_txt, out_txt, _ = _run_in_process(
                ["--mode", "check", "--input", str(resume), "--format", "text"]
            )
            self.assertEqual(code_txt, 0)
            self.assertIn("CHECKS", out_txt)

            code_md, out_md, _ = _run_in_process(
                ["--mode", "check", "--input", str(resume), "--format", "markdown"]
            )
            self.assertEqual(code_md, 0)
            self.assertIn("# ResumeXray Inspection Report", out_md)
            self.assertIn("## Issues Found", out_md)

    def test_check_strict_exits_one_on_violation_and_zero_when_clean(self) -> None:
        """`--strict` exits 1 when a WARN/FAIL check fails, else 0."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            no_contact = _write_text_resume(
                tmp_dir / "no_contact.txt", include_contact=False
            )
            clean = _write_text_resume(tmp_dir / "clean.txt", include_contact=True)

            code_fail, _, _ = _run_in_process(
                [
                    "--mode",
                    "check",
                    "--input",
                    str(no_contact),
                    "--format",
                    "json",
                    "--strict",
                ]
            )
            self.assertEqual(code_fail, 1)

            code_ok, _, _ = _run_in_process(
                [
                    "--mode",
                    "check",
                    "--input",
                    str(clean),
                    "--format",
                    "json",
                    "--strict",
                ]
            )
            self.assertEqual(code_ok, 0)

    def test_check_with_json_and_toml_config_and_threshold_flags(self) -> None:
        """`--config` accepts both JSON user settings and TOML config files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            resume = _write_text_resume(tmp_dir / "resume.txt")

            json_cfg = tmp_dir / "settings.json"
            rm_settings.save_user_settings(
                json_cfg,
                rm_settings.UserSettings(
                    min_font_size=9.0,
                    min_margin_inches=0.75,
                    disabled_checks=("no_embedded_headshot",),
                ),
            )
            code, stdout, stderr = _run_in_process(
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--config",
                    str(json_cfg),
                    "--format",
                    "json",
                    "--min-font-size",
                    "8.5",
                    "--min-margin-inches",
                    "0.5",
                ]
            )
            self.assertEqual(code, 0, msg=stderr)
            payload = json.loads(stdout)
            headshot = next(
                f
                for f in payload["findings"]
                if f["check_id"] == "no_embedded_headshot"
            )
            self.assertEqual(headshot["outcome"], "disabled")

            # Corrupt JSON settings warns on stderr and recovers to defaults.
            bad_json = tmp_dir / "corrupt.json"
            bad_json.write_text("{broken", encoding="utf-8", newline="\n")
            code_bad, _, err_bad = _run_in_process(
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--config",
                    str(bad_json),
                    "--format",
                    "json",
                ]
            )
            self.assertEqual(code_bad, 0)
            self.assertTrue(err_bad)

            # TOML config file works too.
            toml_cfg = tmp_dir / "resumexray.toml"
            toml_cfg.write_text(
                'format = "json"\nmin_font_size = 9.0\nmin_margin_inches = 0.8\n',
                encoding="utf-8",
                newline="\n",
            )
            code_toml, out_toml, err_toml = _run_in_process(
                ["--mode", "check", "--input", str(resume), "--config", str(toml_cfg)]
            )
            self.assertEqual(code_toml, 0, msg=err_toml)
            self.assertEqual(json.loads(out_toml)["source_format"], "text")

    def test_check_errors_exit_two(self) -> None:
        """Missing --input, missing file, bad thresholds, or missing --config exit 2."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            resume = _write_text_resume(tmp_dir / "resume.txt")

            for argv in (
                ["--mode", "check"],
                ["--mode", "check", "--input", str(tmp_dir / "missing.pdf")],
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--min-font-size",
                    "-2",
                ],
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--min-margin-inches",
                    "0",
                ],
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--config",
                    str(tmp_dir / "absent.json"),
                ],
                [
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--config",
                    str(tmp_dir / "absent.toml"),
                ],
            ):
                code, _, err = _run_in_process(argv)
                self.assertEqual(code, 2, msg=f"argv={argv} err={err}")
                self.assertTrue(err)

    def test_pdf_limit_exceeded_exits_two_with_stderr_message(self) -> None:
        """`PdfLimitExceeded` is caught by `dispatch` and maps to exit code 2."""
        with tempfile.TemporaryDirectory() as tmp:
            resume = _write_text_resume(Path(tmp) / "resume.txt")
            with mock.patch.object(
                rm_ats_pipeline,
                "build_ats_report",
                side_effect=rm_pdf_limits.PdfLimitExceeded("PDF exceeds 50-page cap"),
            ):
                code, out, err = _run_in_process(
                    ["--mode", "check", "--input", str(resume), "--format", "json"]
                )
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn("50-page cap", err)

    def test_selfcheck_reports_invalid_vs_missing_data_files(self) -> None:
        """Corrupt data catalog renders as 'invalid'; absent catalog renders as 'missing'."""
        payload: dict[str, object] = {
            "ok": False,
            "python_version": "3.12.0",
            "dependencies": {"pdfminer.six": {"available": True, "version": "1.0"}},
            "data_files": {
                "traps.json": False,
                "nonexistent_catalog.json": False,
            },
        }
        rendered_txt = rm_cli._render_selfcheck(payload, "text")
        self.assertIn("traps.json: invalid", rendered_txt)
        self.assertIn("nonexistent_catalog.json: missing", rendered_txt)
        rendered_md = rm_cli._render_selfcheck(payload, "markdown")
        self.assertIn("traps.json: invalid", rendered_md)
        self.assertIn("nonexistent_catalog.json: missing", rendered_md)


class TestCliDiffAndSelfcheckModes(unittest.TestCase):
    """`--mode diff` and `--mode selfcheck`, plus live subprocess smoke test."""

    def test_diff_mode_json_text_markdown_and_missing_args(self) -> None:
        """`--mode diff` compares two files and rejects missing --before/--after."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            before = _write_text_resume(tmp_dir / "before.txt", include_contact=False)
            after = _write_text_resume(tmp_dir / "after.txt", include_contact=True)

            code, out_json, err = _run_in_process(
                [
                    "--mode",
                    "diff",
                    "--before",
                    str(before),
                    "--after",
                    str(after),
                    "--format",
                    "json",
                ]
            )
            self.assertEqual(code, 0, msg=err)
            payload = json.loads(out_json)
            self.assertEqual(payload["before_format"], "text")
            self.assertEqual(payload["after_format"], "text")
            self.assertGreaterEqual(payload["summary"]["fixed"], 1)

            code_txt, out_txt, _ = _run_in_process(
                [
                    "--mode",
                    "diff",
                    "--before",
                    str(before),
                    "--after",
                    str(after),
                    "--format",
                    "text",
                ]
            )
            self.assertEqual(code_txt, 0)
            self.assertIn("CHECKS THAT MOVED", out_txt)

            code_md, out_md, _ = _run_in_process(
                [
                    "--mode",
                    "diff",
                    "--before",
                    str(before),
                    "--after",
                    str(after),
                    "--format",
                    "markdown",
                ]
            )
            self.assertEqual(code_md, 0)
            self.assertIn("# ResumeXray Comparison Report", out_md)
            self.assertIn("## Check Movement", out_md)

            code_missing, _, err_missing = _run_in_process(
                ["--mode", "diff", "--before", str(before)]
            )
            self.assertEqual(code_missing, 2)
            self.assertTrue(err_missing)

    def test_selfcheck_json_text_markdown_and_missing_dep(self) -> None:
        """`--mode selfcheck` verifies dependencies and shipped data files."""
        for fmt in ("json", "text", "markdown"):
            code, out, err = _run_in_process(["--mode", "selfcheck", "--format", fmt])
            self.assertEqual(code, 0, msg=err)
            if fmt == "json":
                payload = json.loads(out)
                self.assertTrue(payload["ok"])
                self.assertIn("pdfminer.six", payload["dependencies"])
                self.assertTrue(all(payload["data_files"].values()))
            elif fmt == "text":
                self.assertIn("selfcheck: ok", out)
            else:
                self.assertIn("## Selfcheck", out)

        with mock.patch.object(
            rm_cli,
            "_dependency_status",
            return_value={"pdfminer.six": {"available": False, "version": None}},
        ):
            code_fail, out_fail, _ = _run_in_process(
                ["--mode", "selfcheck", "--format", "json"]
            )
            self.assertEqual(code_fail, 1)
            self.assertFalse(json.loads(out_fail)["ok"])

    def test_live_subprocess_check_and_selfcheck_smoke(self) -> None:
        """Live subprocess invocation crosses process/stdio boundary cleanly."""
        proc_sc = bounded_run.run_bounded(
            [sys.executable, str(SCRIPT), "--mode", "selfcheck", "--format", "json"],
            timeout=30,
        )
        self.assertEqual(proc_sc.returncode, 0, msg=proc_sc.stderr)
        self.assertTrue(json.loads(proc_sc.stdout)["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            resume = _write_text_resume(Path(tmp) / "resume.txt")
            proc_chk = bounded_run.run_bounded(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--mode",
                    "check",
                    "--input",
                    str(resume),
                    "--format",
                    "json",
                ],
                timeout=30,
            )
            self.assertEqual(proc_chk.returncode, 0, msg=proc_chk.stderr)
            self.assertEqual(json.loads(proc_chk.stdout)["source_format"], "text")


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
