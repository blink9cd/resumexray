"""Contract tests for the standalone ResumeXray ATS engine."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import rm_ats_pipeline, rm_config, rm_report_ats, rm_seams
from src.rm_model import Outcome, Severity

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_FORBIDDEN_PROSE = re.compile(
    r"(?:"
    r"\bspec(?:\s+#\s*|\s+)section(?:\s+#\s*|\s+)\d+\b"
    r"|\bplan(?:\s+#\s*|\s+)(?:Task|Phase)\s*\d*\b"
    r"|\bTask(?:\s+#\s*|\s+)\d+(?:\.\d+)?\b"
    r"|\bAGENTS\.md\b"
    r"|docs/technical_notes/"
    r"|resume_analysis"
    r")",
    re.IGNORECASE,
)


def _sample_text_resume(directory: Path) -> Path:
    path = directory / "resume.txt"
    path.write_text(
        "Alex Rivera\n"
        "alex.rivera@example.com | 555-010-2020\n"
        "\n"
        "EXPERIENCE\n"
        "Senior Engineer, Example Corp (2021 - Present)\n"
        "- Built offline document inspection pipelines.\n"
        "\n"
        "EDUCATION\n"
        "B.S. Computer Science, State University (2018)\n"
        "\n"
        "SKILLS\n"
        "Python, SQL, Linux\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def _sample_pdf(directory: Path) -> Path:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = directory / "resume.pdf"
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.setFont("Helvetica", 11)
    y = 720
    for line in [
        "Alex Rivera",
        "alex.rivera@example.com | 555-010-2020",
        "EXPERIENCE",
        "Senior Engineer, Example Corp (2021 - Present)",
        "- Built offline document inspection pipelines.",
        "EDUCATION",
        "B.S. Computer Science, State University (2018)",
        "SKILLS",
        "Python, SQL, Linux",
    ]:
        pdf.drawString(72, y, line)
        y -= 18
    pdf.save()
    return path


def _sample_docx_with_tracked_changes(directory: Path) -> Path:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    path = directory / "tracked.docx"
    doc = Document()
    doc.add_paragraph("Alex Rivera")
    doc.add_paragraph("alex.rivera@example.com | 555-010-2020")
    doc.add_paragraph("EXPERIENCE")
    para = doc.add_paragraph("Senior Engineer, Example Corp (2021 - Present)")
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), "1")
    ins.set(qn("w:author"), "Reviewer")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = " (updated)"
    run.append(text)
    ins.append(run)
    para._p.append(ins)
    doc.add_paragraph("EDUCATION")
    doc.add_paragraph("B.S. Computer Science, State University (2018)")
    doc.add_paragraph("SKILLS")
    doc.add_paragraph("Python, SQL, Linux")
    doc.save(str(path))
    return path


class TestEngineContract(unittest.TestCase):
    """End-to-end contract tests for the extracted ATS engine."""

    def test_ats_report_populates_secondary_extracted_text_on_pdf(self) -> None:
        """Dual-engine PDF extraction populates both primary and secondary text."""
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = _sample_pdf(Path(tmp))
            report = rm_ats_pipeline.build_ats_report(
                pdf_path, rm_config.default_config()
            )
        self.assertTrue(report.extracted_text)
        self.assertIsInstance(report.secondary_extracted_text, str)
        assert report.secondary_extracted_text is not None
        self.assertIn("Alex Rivera", report.secondary_extracted_text)

    def test_ats_report_secondary_text_none_when_pypdf_fails(self) -> None:
        """When pypdf fails on a PDF, secondary_extracted_text is None."""
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(rm_seams, "read_pdf_pypdf_texts", return_value=None),
        ):
            pdf_path = _sample_pdf(Path(tmp))
            report = rm_ats_pipeline.build_ats_report(
                pdf_path, rm_config.default_config()
            )
        self.assertTrue(report.extracted_text)
        self.assertIsNone(report.secondary_extracted_text)

    def test_ats_report_secondary_text_none_for_text_and_docx(self) -> None:
        """Non-PDF formats always leave secondary_extracted_text as None."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            txt_report = rm_ats_pipeline.build_ats_report(
                _sample_text_resume(tmp_dir), rm_config.default_config()
            )
            docx_report = rm_ats_pipeline.build_ats_report(
                _sample_docx_with_tracked_changes(tmp_dir), rm_config.default_config()
            )
        self.assertTrue(txt_report.extracted_text)
        self.assertIsNone(txt_report.secondary_extracted_text)
        self.assertTrue(docx_report.extracted_text)
        self.assertIsNone(docx_report.secondary_extracted_text)

    def test_verdict_counts_unify_findings_and_metadata_findings(self) -> None:
        """verdict_counts() and all_findings() unify parsing and metadata checks."""
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = _sample_docx_with_tracked_changes(Path(tmp))
            report = rm_ats_pipeline.build_ats_report(
                docx_path, rm_config.default_config()
            )
        unified = report.all_findings()
        self.assertEqual(unified, report.findings + report.metadata_findings)
        self.assertEqual(len(unified), 34)
        counts = report.verdict_counts()
        self.assertEqual(set(counts), {"fail", "warn", "info", "pass", "na"})
        self.assertEqual(sum(counts.values()), len(unified))
        tracked = next(f for f in unified if f.check_id == "tracked_changes")
        self.assertIs(tracked.outcome, Outcome.VIOLATED)
        self.assertIn(tracked.configured_severity, (Severity.WARN, Severity.FAIL))
        self.assertGreaterEqual(counts["warn"] + counts["fail"], 1)

    def test_json_renderer_always_includes_extracted_text_and_secondary(self) -> None:
        """JSON output always carries extracted_text and secondary_extracted_text."""
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = _sample_pdf(Path(tmp))
            report = rm_ats_pipeline.build_ats_report(
                pdf_path, rm_config.default_config()
            )
        payload = json.loads(rm_report_ats.render_ats_json(report))
        self.assertEqual(payload["extracted_text"], report.extracted_text)
        self.assertEqual(
            payload["secondary_extracted_text"], report.secondary_extracted_text
        )
        self.assertTrue(rm_report_ats.render_ats_text(report))
        self.assertTrue(rm_report_ats.render_ats_markdown(report))

    def test_no_monorepo_internal_prose_in_project(self) -> None:
        """No extracted source or test file contains monorepo-internal prose."""
        offenders: list[str] = []
        for folder in (PROJECT_ROOT / "src", PROJECT_ROOT / "tests"):
            for path in sorted(folder.rglob("*.py")):
                if path.name == "test_engine_contract.py":
                    continue
                text = path.read_text(encoding="utf-8")
                match = _FORBIDDEN_PROSE.search(text)
                if match is not None:
                    offenders.append(
                        f"{path.relative_to(PROJECT_ROOT)}: {match.group(0)}"
                    )
        self.assertEqual(offenders, [])

    def test_build_ats_report_accepts_default_omitted_config(self) -> None:
        """Calling build_ats_report without an explicit config uses defaults."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _sample_text_resume(Path(tmp))
            report = rm_ats_pipeline.build_ats_report(path)
        self.assertEqual(report.source_format, "text")
        self.assertEqual(len(report.all_findings()), 34)
