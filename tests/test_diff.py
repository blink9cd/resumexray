"""Tests for the standalone ATS diff engine and diff report renderers."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from src import rm_ats_pipeline, rm_config, rm_diff, rm_report_diff
from src.rm_model import (
    AtsFinding,
    AtsReport,
    Outcome,
    Parsability,
    Severity,
    StructuredBasics,
    StructuredParse,
    StructuredSection,
    Typography,
)


def _write_docx(
    path: Path,
    *,
    with_tracked_changes: bool = False,
    with_table: bool = False,
    margin_in: float = 1.0,
    extra_experience_line: str | None = None,
) -> Path:
    """Create a synthetic DOCX resume for comparison tests."""
    from docx.shared import Inches

    doc = Document()
    for section in doc.sections:
        section.left_margin = Inches(margin_in)
        section.right_margin = Inches(margin_in)
        section.top_margin = Inches(margin_in)
        section.bottom_margin = Inches(margin_in)

    doc.add_paragraph("Alex Rivera")
    doc.add_paragraph("alex.rivera@example.com | 555-010-2020")
    doc.add_paragraph("EXPERIENCE")
    para = doc.add_paragraph("Senior Engineer, Example Corp (2021 - Present)")
    if with_tracked_changes:
        ins = OxmlElement("w:ins")
        ins.set(qn("w:id"), "1")
        ins.set(qn("w:author"), "<template reviewer>")
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = " (revised)"
        run.append(text)
        ins.append(run)
        para._p.append(ins)
    doc.add_paragraph("- Built offline document inspection pipelines.")
    if extra_experience_line is not None:
        doc.add_paragraph(extra_experience_line)
    if with_table:
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Core Skills"
        table.cell(0, 1).text = "Python, SQL"
    doc.add_paragraph("EDUCATION")
    doc.add_paragraph("B.S. Computer Science, State University (2018)")
    doc.add_paragraph("SKILLS")
    doc.add_paragraph("Python, SQL, Linux")
    doc.save(str(path))
    return path


def _write_pdf(
    path: Path,
    *,
    left_x: float = 72.0,
    drop_experience_bullet: bool = False,
) -> Path:
    """Create a synthetic PDF resume for cross-format comparison tests."""
    pdf = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    pdf.setFont("Helvetica", 11)
    lines = [
        "Alex Rivera",
        "alex.rivera@example.com | 555-010-2020",
        "EXPERIENCE",
        "Senior Engineer, Example Corp (2021 - Present)",
    ]
    if not drop_experience_bullet:
        lines.append("- Built offline document inspection pipelines.")
    lines.extend(
        [
            "EDUCATION",
            "B.S. Computer Science, State University (2018)",
            "SKILLS",
            "Python, SQL, Linux",
        ]
    )
    y = 720.0
    for line in lines:
        pdf.drawString(left_x, y, line)
        y -= 18.0
    pdf.showPage()
    pdf.save()
    return path


def _finding(
    check_id: str,
    outcome: Outcome,
    *,
    severity: Severity = Severity.WARN,
    applies_to: tuple[str, ...] = ("pdf", "docx", "text"),
) -> AtsFinding:
    """Build a minimal `AtsFinding` for unit tests."""
    return AtsFinding(
        check_id=check_id,
        configured_severity=severity,
        message=f"Message for {check_id}",
        suggestion="",
        outcome=outcome,
        applies_to=applies_to,
    )


def _synthetic_report(
    source_format: str,
    findings: tuple[AtsFinding, ...],
    *,
    metadata_findings: tuple[AtsFinding, ...] = (),
    sections: tuple[StructuredSection, ...] = (),
) -> AtsReport:
    """Build a minimal `AtsReport` for unit tests."""
    return AtsReport(
        findings=findings,
        metadata_findings=metadata_findings,
        parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
        typography=Typography(applicable=True, min_body_pt=11.0),
        extracted_text="sample",
        hidden_text=(),
        links=(),
        source_format=source_format,
        structured_parse=StructuredParse(
            basics=StructuredBasics((), (), ()),
            sections=sections,
            work=(),
        ),
    )


class TestCompareAtsPipeline(unittest.TestCase):
    """End-to-end ATS comparison over real pipeline reports."""

    def test_cross_format_docx_vs_pdf_separates_format_only_and_shared_checks(
        self,
    ) -> None:
        """DOCX-only checks land in format_only; shared checks report movement."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            docx_path = _write_docx(
                tmp_dir / "before.docx",
                with_tracked_changes=True,
                with_table=True,
                margin_in=1.0,
            )
            pdf_path = _write_pdf(
                tmp_dir / "after.pdf",
                left_x=28.0,  # ~0.39in left margin -> narrow_margin_left violated
                drop_experience_bullet=True,
            )
            cfg = rm_config.default_config()
            docx_report = rm_ats_pipeline.build_ats_report(docx_path, cfg)
            pdf_report = rm_ats_pipeline.build_ats_report(pdf_path, cfg)

        diff = rm_diff.compare_ats(docx_report, pdf_report)
        self.assertEqual(diff.before_format, "docx")
        self.assertEqual(diff.after_format, "pdf")

        format_only_ids = {item.check_id for item in diff.format_only}
        movement_ids = {item.check_id for item in diff.movements}
        self.assertIn("layout_tables", format_only_ids)
        self.assertIn("tracked_changes", format_only_ids)
        self.assertIn("page_orientation", format_only_ids)
        self.assertNotIn("multi_column", format_only_ids)
        self.assertNotIn("tracked_changes", movement_ids)
        self.assertNotIn("layout_tables", movement_ids)

        # Shared check narrow_margin_left regressed when exported with narrow left edge.
        margin_moves = [m for m in diff.movements if m.check_id == "narrow_margin_left"]
        self.assertEqual(len(margin_moves), 1)
        self.assertEqual(margin_moves[0].direction, "regressed")

        # Shared metadata check is never classified as format_only on DOCX vs PDF.
        self.assertNotIn("document_metadata", format_only_ids)

        # Dropped bullet words are surfaced in section_word_deltas.
        exp_deltas = [d for d in diff.section_word_deltas if d.section == "experience"]
        self.assertEqual(len(exp_deltas), 1)
        lost_words = dict(exp_deltas[0].lost)
        self.assertIn("pipelines", lost_words)
        self.assertIn("inspection", lost_words)

    def test_same_format_docx_tracks_tracked_changes_fix(self) -> None:
        """Fixing tracked_changes in DOCX registers as direction='fixed'."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            dirty = _write_docx(tmp_dir / "dirty.docx", with_tracked_changes=True)
            clean = _write_docx(tmp_dir / "clean.docx", with_tracked_changes=False)
            cfg = rm_config.default_config()
            before = rm_ats_pipeline.build_ats_report(dirty, cfg)
            after = rm_ats_pipeline.build_ats_report(clean, cfg)

        diff = rm_diff.compare_ats(before, after)
        self.assertEqual(diff.format_only, ())
        fixed = {m.check_id for m in diff.movements if m.direction == "fixed"}
        self.assertIn("tracked_changes", fixed)
        self.assertGreaterEqual(diff.summary["fixed"], 1)
        self.assertEqual(diff.summary["format_only"], 0)


class TestCompareAtsDirectionsAndSections(unittest.TestCase):
    """Unit tests covering every movement direction, alias, and section delta branch."""

    def test_all_movement_directions_and_summary_counts(self) -> None:
        """Every outcome/severity transition classifies to its exact direction."""
        before = _synthetic_report(
            "pdf",
            findings=(
                _finding("c_fixed", Outcome.VIOLATED, severity=Severity.WARN),
                _finding("c_regressed", Outcome.CLEAN, severity=Severity.FAIL),
                _finding("c_worse_sev", Outcome.VIOLATED, severity=Severity.WARN),
                _finding("c_improved_sev", Outcome.VIOLATED, severity=Severity.FAIL),
                _finding("c_worse_nm", Outcome.NOT_MEASURED, severity=Severity.WARN),
                _finding("c_changed", Outcome.CLEAN, severity=Severity.INFO),
                _finding("c_unchanged", Outcome.CLEAN, severity=Severity.WARN),
            ),
            metadata_findings=(
                _finding("document_metadata", Outcome.VIOLATED, severity=Severity.INFO),
            ),
            sections=(
                StructuredSection("experience", "EXPERIENCE", ("alpha beta beta",)),
                StructuredSection("projects", "PROJECTS", ("old project",)),
                StructuredSection("", "UNNAMED", ("ignored",)),
            ),
        )
        after = _synthetic_report(
            "pdf",
            findings=(
                _finding("c_fixed", Outcome.CLEAN, severity=Severity.WARN),
                _finding("c_regressed", Outcome.VIOLATED, severity=Severity.FAIL),
                _finding("c_worse_sev", Outcome.VIOLATED, severity=Severity.FAIL),
                _finding("c_improved_sev", Outcome.VIOLATED, severity=Severity.WARN),
                _finding("c_worse_nm", Outcome.VIOLATED, severity=Severity.WARN),
                _finding("c_changed", Outcome.DISABLED, severity=Severity.INFO),
                _finding("c_unchanged", Outcome.CLEAN, severity=Severity.WARN),
            ),
            metadata_findings=(
                _finding("document_metadata", Outcome.CLEAN, severity=Severity.INFO),
            ),
            sections=(
                StructuredSection("experience", "EXPERIENCE", ("alpha gamma",)),
                StructuredSection("skills", "SKILLS", ("python",)),
            ),
        )

        diff = rm_diff.compare_ats(before, after)
        by_id = {m.check_id: m.direction for m in diff.movements}
        self.assertEqual(
            by_id,
            {
                "c_fixed": "fixed",
                "c_regressed": "regressed",
                "c_worse_sev": "worse",
                "c_improved_sev": "improved",
                "c_worse_nm": "worse",
                "c_changed": "changed",
                "document_metadata": "fixed",
            },
        )
        self.assertEqual(
            diff.summary,
            {
                "fixed": 2,
                "regressed": 1,
                "worse": 2,
                "improved": 1,
                "changed": 1,
                "unchanged": 1,
                "format_only": 0,
            },
        )
        self.assertEqual(diff.sections_only_before, ("projects",))
        self.assertEqual(diff.sections_only_after, ("skills",))
        self.assertEqual(len(diff.section_word_deltas), 1)
        delta = diff.section_word_deltas[0]
        self.assertEqual(delta.section, "experience")
        self.assertEqual(delta.lost, (("beta", 2),))
        self.assertEqual(delta.gained, (("gamma", 1),))

    def test_html_aliases_to_text_for_format_only_checks(self) -> None:
        """HTML reports map to the `text` capability class for format_only checks."""
        before = _synthetic_report(
            "html",
            findings=(
                _finding("layout_tables", Outcome.CLEAN, applies_to=("docx", "text")),
                _finding("multi_column", Outcome.NOT_MEASURED, applies_to=("pdf",)),
            ),
        )
        after = _synthetic_report(
            "pdf",
            findings=(
                _finding(
                    "layout_tables", Outcome.NOT_MEASURED, applies_to=("docx", "text")
                ),
                _finding("multi_column", Outcome.CLEAN, applies_to=("pdf",)),
            ),
        )
        diff = rm_diff.compare_ats(before, after)
        self.assertEqual(
            {(c.check_id, c.side, c.source_format) for c in diff.format_only},
            {
                ("layout_tables", "before", "html"),
                ("multi_column", "after", "pdf"),
            },
        )
        self.assertEqual(diff.movements, ())

    def test_identical_sections_produce_no_word_deltas(self) -> None:
        """Unchanged section text yields an empty section_word_deltas tuple."""
        sec = (StructuredSection("skills", "SKILLS", ("Python SQL",)),)
        before = _synthetic_report("text", (), sections=sec)
        after = _synthetic_report("text", (), sections=sec)
        diff = rm_diff.compare_ats(before, after)
        self.assertEqual(diff.section_word_deltas, ())
        self.assertEqual(diff.sections_only_before, ())
        self.assertEqual(diff.sections_only_after, ())

    def test_missing_after_row_and_one_sided_format_and_word_deltas(self) -> None:
        """Handles partial hand-built reports, one-sided format checks, and pure lost/gained deltas."""
        before = _synthetic_report(
            "docx",
            findings=(
                _finding("only_in_before_report", Outcome.CLEAN),
                _finding("tracked_changes", Outcome.VIOLATED, applies_to=("docx",)),
            ),
            sections=(
                StructuredSection("skills", "SKILLS", ("python sql",)),
                StructuredSection("education", "EDUCATION", ("bs",)),
            ),
        )
        after = _synthetic_report(
            "pdf",
            findings=(
                _finding("tracked_changes", Outcome.NOT_MEASURED, applies_to=("docx",)),
            ),
            sections=(
                StructuredSection("skills", "SKILLS", ("python",)),
                StructuredSection("education", "EDUCATION", ("bs ms",)),
            ),
        )
        diff = rm_diff.compare_ats(before, after)
        self.assertEqual(diff.movements, ())
        self.assertEqual(len(diff.format_only), 2)
        text = rm_report_diff.render_diff_text(diff)
        self.assertIn("RESUMEXRAY COMPARISON REPORT", text)
        self.assertIn(
            "measurable only on docx (File A): only_in_before_report, tracked_changes",
            text,
        )
        self.assertNotIn("measurable only on pdf (File B)", text)
        self.assertIn("skills: lost sql", text)
        self.assertIn("education: gained ms", text)

        md = rm_report_diff.render_diff_markdown(diff)
        self.assertIn("| `skills` | sql | -- | -1 |", md)
        self.assertIn("| `education` | -- | ms | +1 |", md)


class TestDiffRenderers(unittest.TestCase):
    """Renderers for `AtsDiffReport`: JSON, text, and markdown."""

    def test_render_json_text_and_markdown_for_cross_format_diff(self) -> None:
        """All three diff renderers produce deterministic, complete output."""
        many_lost = " ".join(f"lostword{i}" for i in range(35))
        before = _synthetic_report(
            "docx",
            findings=(
                _finding("tracked_changes", Outcome.VIOLATED, applies_to=("docx",)),
                _finding(
                    "narrow_margin_left",
                    Outcome.CLEAN,
                    severity=Severity.WARN,
                    applies_to=("pdf", "docx"),
                ),
                _finding("multi_column", Outcome.NOT_MEASURED, applies_to=("pdf",)),
            ),
            sections=(
                StructuredSection("experience", "EXPERIENCE", (many_lost, "dup dup")),
                StructuredSection("projects", "PROJECTS", ("old",)),
            ),
        )
        after = _synthetic_report(
            "pdf",
            findings=(
                _finding("tracked_changes", Outcome.NOT_MEASURED, applies_to=("docx",)),
                _finding(
                    "narrow_margin_left",
                    Outcome.VIOLATED,
                    severity=Severity.WARN,
                    applies_to=("pdf", "docx"),
                ),
                _finding("multi_column", Outcome.CLEAN, applies_to=("pdf",)),
            ),
            sections=(
                StructuredSection("experience", "EXPERIENCE", ("gainedword",)),
                StructuredSection("certifications", "CERTIFICATIONS", ("aws",)),
            ),
        )
        diff = rm_diff.compare_ats(before, after)

        payload = json.loads(rm_report_diff.render_diff_json(diff))
        self.assertEqual(payload["before_format"], "docx")
        self.assertEqual(payload["after_format"], "pdf")
        self.assertEqual(payload["summary"]["regressed"], 1)
        self.assertEqual(payload["summary"]["format_only"], 2)

        text = rm_report_diff.render_diff_text(diff)
        self.assertIn("RESUMEXRAY COMPARISON REPORT", text)
        self.assertIn("FORMAT DIFFERENCES (File A: docx, File B: pdf)", text)
        self.assertIn("tracked_changes", text)
        self.assertIn("multi_column", text)
        self.assertIn("narrow_margin_left", text)
        self.assertIn("[regressed]", text)
        self.assertIn("dup x2", text)
        self.assertIn("more", text)
        self.assertIn("sections recognized only in File A: projects", text)
        self.assertIn("sections recognized only in File B: certifications", text)

        md = rm_report_diff.render_diff_markdown(diff)
        self.assertIn("# ResumeXray Comparison Report", md)
        self.assertIn("**Summary:**", md)
        self.assertIn("## Check Movement", md)
        self.assertIn("| Check | Direction | File A | File B | Notes |", md)
        self.assertIn("| `narrow_margin_left` | **regressed** | PASS | WARN |", md)
        self.assertIn("## Format-Only Checks", md)
        self.assertIn("| Check | Side | Format |", md)
        self.assertIn("| `tracked_changes` | File A | DOCX |", md)
        self.assertIn("| `multi_column` | File B | PDF |", md)
        self.assertIn("## Section Word Deltas", md)
        self.assertIn("| Section | Lost | Gained | Net |", md)
        self.assertIn("- **Sections recognized only in File A:** projects", md)
        self.assertIn("- **Sections recognized only in File B:** certifications", md)

    def test_render_empty_same_format_diff(self) -> None:
        """Same-format diff with no movements or word deltas omits format block."""
        finding = _finding("contact_block_complete", Outcome.CLEAN)
        before = _synthetic_report("pdf", (finding,))
        after = _synthetic_report("pdf", (finding,))
        diff = rm_diff.compare_ats(before, after)

        text = rm_report_diff.render_diff_text(diff)
        self.assertIn("RESUMEXRAY COMPARISON REPORT", text)
        self.assertNotIn("FORMAT DIFFERENCES", text)
        self.assertIn("None:", text)
        self.assertIn("No section's words differ", text)

        md = rm_report_diff.render_diff_markdown(diff)
        self.assertIn("# ResumeXray Comparison Report", md)
        self.assertNotIn("## Format-Only Checks", md)
        self.assertIn("None:", md)
        self.assertIn("No section's words differ", md)

    def test_render_markdown_with_only_one_sided_sections(self) -> None:
        """One-sided section changes still render cleanly without a word-delta table."""
        before = _synthetic_report(
            "pdf",
            (),
            sections=(StructuredSection("projects", "PROJECTS", ("demo",)),),
        )
        after = _synthetic_report("pdf", (), sections=())
        diff = rm_diff.compare_ats(before, after)
        md = rm_report_diff.render_diff_markdown(diff)
        self.assertNotIn("| Section | Lost | Gained | Net |", md)
        self.assertIn("- **Sections recognized only in File A:** projects", md)
        self.assertNotIn("No section's words differ", md)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
