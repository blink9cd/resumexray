"""Tests for file-size and filename-hygiene checks (`rm_file_checks`)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import (
    rm_ats_pipeline,
    rm_config,
    rm_file_checks,
    rm_model,
    rm_practices,
    rm_settings,
)
from src.rm_model import Outcome, Severity
from tests.practices_inputs import parsed_with_text


def _parsed_file(
    *,
    file_size_bytes: int | None = 120_000,
    file_name: str | None = "Jane_Doe_Resume.pdf",
    source_format: str = "pdf",
) -> rm_model.RawParse:
    """Build a minimal RawParse carrying file size and filename metadata."""
    base = parsed_with_text("Experience\nEngineer -- 2020-2024\n")
    return rm_model.RawParse(
        text=base.text,
        source_format=source_format,
        page_count=1,
        layout=base.layout,
        typography=base.typography,
        sections=(),
        file_size_bytes=file_size_bytes,
        file_name=file_name,
    )


class TestFileSizeCheck(unittest.TestCase):
    """Threshold and abstention behavior for `file_size`."""

    def test_clean_under_warn_threshold(self) -> None:
        parsed = _parsed_file(file_size_bytes=1_048_576)  # 1.00 MB
        finding = rm_file_checks.check_file_size(
            parsed, (), {"warn_mb": 2.0, "fail_mb": 5.0}, Severity.WARN
        )
        self.assertEqual(finding.check_id, "file_size")
        self.assertEqual(finding.outcome, Outcome.CLEAN)
        self.assertEqual(finding.configured_severity, Severity.INFO)
        self.assertEqual(finding.observed, 1.0)
        self.assertEqual(finding.threshold, 2.0)
        self.assertEqual(finding.unit, "MB")
        self.assertEqual(finding.comparison, "<=")

    def test_warns_between_2mb_and_5mb(self) -> None:
        parsed = _parsed_file(file_size_bytes=int(3.25 * 1024 * 1024))
        finding = rm_file_checks.check_file_size(
            parsed, (), {"warn_mb": 2.0, "fail_mb": 5.0}, Severity.WARN
        )
        self.assertEqual(finding.outcome, Outcome.VIOLATED)
        self.assertEqual(finding.configured_severity, Severity.WARN)
        self.assertEqual(finding.observed, 3.25)
        self.assertEqual(finding.threshold, 2.0)
        self.assertEqual(finding.unit, "MB")
        self.assertTrue(finding.suggestion)

    def test_fails_above_5mb(self) -> None:
        parsed = _parsed_file(file_size_bytes=int(5.5 * 1024 * 1024))
        finding = rm_file_checks.check_file_size(
            parsed, (), {"warn_mb": 2.0, "fail_mb": 5.0}, Severity.WARN
        )
        self.assertEqual(finding.outcome, Outcome.VIOLATED)
        self.assertEqual(finding.configured_severity, Severity.FAIL)
        self.assertEqual(finding.observed, 5.5)
        self.assertEqual(finding.threshold, 5.0)
        self.assertEqual(finding.unit, "MB")

    def test_boundary_rounding_and_custom_warn_mb_in_suggestion(self) -> None:
        # 2.004 MB rounds to 2.00 MB, so it must not warn against a 2.0 MB cap.
        boundary = _parsed_file(file_size_bytes=int(2.004 * 1024 * 1024))
        finding = rm_file_checks.check_file_size(
            boundary, (), {"warn_mb": 2.0, "fail_mb": 5.0}, Severity.WARN
        )
        self.assertEqual(finding.outcome, Outcome.CLEAN)

        custom = _parsed_file(file_size_bytes=int(2.5 * 1024 * 1024))
        warn_finding = rm_file_checks.check_file_size(
            custom, (), {"warn_mb": 1.5, "fail_mb": 4.0}, Severity.WARN
        )
        self.assertIn("1.5 MB", warn_finding.suggestion)

    def test_abstains_when_file_size_absent(self) -> None:
        parsed = _parsed_file(file_size_bytes=None)
        finding = rm_file_checks.check_file_size(
            parsed, (), {"warn_mb": 2.0, "fail_mb": 5.0}, Severity.WARN
        )
        self.assertEqual(finding.outcome, Outcome.NOT_MEASURED)
        self.assertFalse(finding.applicable)


class TestFilenameHygieneCheck(unittest.TestCase):
    """Convention checks for clean vs messy resume filenames."""

    def test_clean_filenames_pass(self) -> None:
        for name in (
            "Jane_Doe_Resume.pdf",
            "Alex-Rivera-CV.docx",
            "clean_single.pdf",
            "messy_two_column.pdf",
            "田中_履歴書.pdf",
        ):
            parsed = _parsed_file(file_name=name)
            finding = rm_file_checks.check_filename_hygiene(
                parsed, (), {"enabled": True}, Severity.WARN
            )
            self.assertEqual(finding.outcome, Outcome.CLEAN, name)
            self.assertEqual(finding.configured_severity, Severity.INFO)

    def test_messy_and_generic_filenames_violate(self) -> None:
        messy = (
            "resume.pdf",
            "CV.docx",
            "resume (1).pdf",
            "FINAL FINAL.pdf",
            "Jane Doe Resume.pdf",
            "Jane_Doe#2_Resume.pdf",
            "Jane_Doe_Resume_FINAL.pdf",
            "Jane_Doe_Resume_Copy.pdf",
            "resume_2026.txt",
        )
        for name in messy:
            parsed = _parsed_file(file_name=name)
            finding = rm_file_checks.check_filename_hygiene(
                parsed, (), {"enabled": True}, Severity.WARN
            )
            self.assertEqual(finding.outcome, Outcome.VIOLATED, name)
            self.assertEqual(finding.configured_severity, Severity.WARN)
            self.assertIn("FirstName_LastName_Resume.pdf", finding.suggestion)

    def test_abstains_when_filename_absent(self) -> None:
        parsed = _parsed_file(file_name=None)
        finding = rm_file_checks.check_filename_hygiene(
            parsed, (), {"enabled": True}, Severity.WARN
        )
        self.assertEqual(finding.outcome, Outcome.NOT_MEASURED)
        self.assertFalse(finding.applicable)

    def test_pipeline_and_settings_integration(self) -> None:
        self.assertIn("filename_hygiene", rm_settings.configurable_check_ids())
        self.assertNotIn("file_size", rm_settings.configurable_check_ids())

        with tempfile.TemporaryDirectory() as tmp:
            messy_txt = Path(tmp) / "resume (1).txt"
            messy_txt.write_bytes(
                (
                    "Alex Rivera\nalex@example.com | 555-010-2020\n\nExperience\n"
                    "Engineer, Example Corp -- 2020-2024\n- Built pipelines.\n"
                ).encode("utf-8")
            )
            report = rm_ats_pipeline.build_ats_report(messy_txt)
            by_id = {f.check_id: f for f in report.findings}
            self.assertEqual(by_id["file_size"].outcome, Outcome.CLEAN)
            self.assertEqual(by_id["filename_hygiene"].outcome, Outcome.VIOLATED)

            disabled_cfg = rm_config.default_config()
            disabled_cfg = rm_model.EffectiveConfig(
                values=disabled_cfg.values,
                sources=disabled_cfg.sources,
                config_path=None,
                check_overrides={"filename_hygiene": {"enabled": False}},
            )
            report_off = rm_ats_pipeline.build_ats_report(messy_txt, disabled_cfg)
            by_id_off = {f.check_id: f for f in report_off.findings}
            self.assertEqual(by_id_off["filename_hygiene"].outcome, Outcome.DISABLED)

    def test_practices_dispatch_includes_both_checks(self) -> None:
        parsed = _parsed_file(file_size_bytes=500, file_name="resume.pdf")
        findings = rm_practices.check(
            parsed,
            [],
            {
                "file_size": {"severity": "warn", "warn_mb": 2.0, "fail_mb": 5.0},
                "filename_hygiene": {"severity": "warn", "enabled": True},
            },
        )
        by_id = {f.check_id: f for f in findings}
        self.assertEqual(by_id["file_size"].outcome, Outcome.CLEAN)
        self.assertEqual(by_id["filename_hygiene"].outcome, Outcome.VIOLATED)


if __name__ == "__main__":
    unittest.main()
