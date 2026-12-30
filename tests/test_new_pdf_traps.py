"""Tests for PDF-only traps: `form_field_text` and `page_orientation`."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pdfminer.pdfdocument import PDFEncryptionError
from pdfminer.pdftypes import PDFObjRef
from pdfminer.psparser import PSLiteral
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import landscape, letter
from reportlab.pdfgen import canvas

from src import (
    rm_ats_pipeline,
    rm_config,
    rm_seams,
    rm_seams_pdf_forms,
    rm_trap_pdf_extras,
)
from src.rm_model import Outcome, Severity
from src.rm_pdf_limits import PdfLimitExceeded, PdfLimits
from tests.ats_pages import SHIPPED_SEVERITIES, _chars, _page

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _write_portrait_pdf(path: Path, *, page_count: int = 1) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for idx in range(page_count):
        pdf.setFont("Helvetica", 11)
        pdf.drawString(72, 720, f"Alex Rivera Page {idx + 1}")
        pdf.drawString(72, 700, "alex.rivera@example.com | 555-010-2020")
        pdf.drawString(72, 680, "EXPERIENCE")
        pdf.drawString(72, 660, "Engineer, Example Corp | Jan 2022 - Present")
        pdf.showPage()
    pdf.save()
    return path


def _write_landscape_pdf(path: Path) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=landscape(letter))
    pdf.setFont("Helvetica", 11)
    pdf.drawString(72, 520, "Alex Rivera")
    pdf.drawString(72, 500, "alex.rivera@example.com | 555-010-2020")
    pdf.save()
    return path


def _write_form_pdf(path: Path, *, value: str = "Senior Engineer") -> Path:
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.setFont("Helvetica", 11)
    pdf.drawString(72, 720, "Alex Rivera")
    pdf.drawString(72, 700, "alex.rivera@example.com | 555-010-2020")
    pdf.acroForm.textfield(
        name="JobTitle",
        tooltip="Current Role",
        x=72,
        y=640,
        width=200,
        height=20,
        value=value,
    )
    pdf.save()
    return path


class TestFormFieldTextTrap(unittest.TestCase):
    """Unit tests for `rm_trap_pdf_extras.form_field_text_trap`."""

    def test_none_returns_not_measured(self) -> None:
        [row] = rm_trap_pdf_extras.form_field_text_trap(None, SHIPPED_SEVERITIES)
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_empty_returns_clean(self) -> None:
        [row] = rm_trap_pdf_extras.form_field_text_trap([], SHIPPED_SEVERITIES)
        self.assertIs(row.outcome, Outcome.CLEAN)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_fields_report_count_truncation_unnamed_and_more_suffix(self) -> None:
        fields: list[rm_seams.PdfFormField] = [
            {"name": "Role", "value": "A" * 50},
            {"name": "", "value": "Anonymous value"},
            {"name": "Skill", "value": "Python"},
            {"name": "Extra", "value": "Ignored in preview"},
        ]
        [row] = rm_trap_pdf_extras.form_field_text_trap(fields, SHIPPED_SEVERITIES)
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual(row.observed, 4.0)
        self.assertIn('Role="' + "A" * 37 + '..."', row.message)
        self.assertIn('"Anonymous value"', row.message)
        self.assertIn("+1 more", row.message)


class TestFormFieldSeam(unittest.TestCase):
    """Seam and edge-case tests for `rm_seams_pdf_forms.read_pdf_form_fields`."""

    def test_reads_real_acroform_textfield_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = _write_form_pdf(Path(tmp) / "form.pdf", value="Staff Analyst")
            fields = rm_seams.read_pdf_form_fields(pdf_path)
            report = rm_ats_pipeline.build_ats_report(
                pdf_path, rm_config.default_config()
            )
        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0]["name"], "JobTitle")
        self.assertEqual(fields[0]["value"], "Staff Analyst")
        row = next(f for f in report.findings if f.check_id == "form_field_text")
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertIn("Staff Analyst", row.message)

    def test_clean_pdf_has_no_form_fields(self) -> None:
        fields = rm_seams.read_pdf_form_fields(SAMPLES / "clean_single.pdf")
        self.assertEqual(fields, [])

    def test_encrypted_pdf_returns_empty_list(self) -> None:
        fields = rm_seams.read_pdf_form_fields(FIXTURES / "encrypted.pdf")
        self.assertEqual(fields, [])

    def test_decode_and_extract_helpers_cover_all_branches(self) -> None:
        # Invalid PDFDocEncoding NUL byte triggers utf-8 fallback and control stripping.
        self.assertEqual(rm_seams_pdf_forms._decode_field_text(b"\x00abc"), "abc")
        self.assertEqual(rm_seams_pdf_forms._decode_field_text("  hello  "), "hello")
        self.assertEqual(
            rm_seams_pdf_forms._decode_field_text([b"Python", b"", "SQL"]),
            "Python, SQL",
        )
        self.assertEqual(rm_seams_pdf_forms._decode_field_text(PSLiteral("Off")), "")

        # Tooltip-only field triggers; bare /T without /V or /TU does not; /T is bounded.
        self.assertEqual(
            rm_seams_pdf_forms._extract_field_entry(
                {"T": b"N" * 200, "TU": b"Enter name"}
            ),
            {"name": "N" * 120, "value": "Enter name"},
        )
        self.assertIsNone(rm_seams_pdf_forms._extract_field_entry({"T": b"Empty"}))

    def test_walk_fields_guards_depth_non_dict_non_widget_kids_and_dupes(self) -> None:
        from src.rm_pdf_limits import ParseBudget, PdfLimits

        budget = ParseBudget(Path("mem.pdf"), PdfLimits())
        out: list[rm_seams.PdfFormField] = []
        seen_ids: set[int] = set()
        seen_pairs: set[tuple[str, str]] = set()
        visited = [0]

        # Non-dict resolved object is skipped.
        rm_seams_pdf_forms._walk_fields(
            [("not-a-dict", False)],
            budget=budget,
            seen_objids=seen_ids,
            seen_pairs=seen_pairs,
            out=out,
            visited=visited,
            max_nodes=rm_seams_pdf_forms.MAX_FORM_NODES,
        )
        self.assertEqual(out, [])

        # Non-widget annotation is skipped when require_widget=True.
        rm_seams_pdf_forms._walk_fields(
            [({"Subtype": PSLiteral("Link"), "V": b"ignored"}, True)],
            budget=budget,
            seen_objids=seen_ids,
            seen_pairs=seen_pairs,
            out=out,
            visited=visited,
            max_nodes=rm_seams_pdf_forms.MAX_FORM_NODES,
        )
        self.assertEqual(out, [])

        # Widget with Kids walks iteratively and deduplicates identical (name, value).
        kid = {"T": b"City", "V": b"Austin"}
        parent = {"Subtype": PSLiteral("Widget"), "Kids": [kid, kid]}
        rm_seams_pdf_forms._walk_fields(
            [(parent, True)],
            budget=budget,
            seen_objids=seen_ids,
            seen_pairs=seen_pairs,
            out=out,
            visited=visited,
            max_nodes=rm_seams_pdf_forms.MAX_FORM_NODES,
        )
        self.assertEqual(out, [{"name": "City", "value": "Austin"}])

        # Repeated PDFObjRef objid is skipped without re-resolving.
        fake_ref = mock.create_autospec(PDFObjRef, instance=True)
        fake_ref.objid = 42
        seen_ids.add(42)
        rm_seams_pdf_forms._walk_fields(
            [(fake_ref, False)],
            budget=budget,
            seen_objids=seen_ids,
            seen_pairs=seen_pairs,
            out=out,
            visited=visited,
            max_nodes=rm_seams_pdf_forms.MAX_FORM_NODES,
        )
        self.assertEqual(len(out), 1)

    def test_page_budget_and_encryption_error_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = _write_portrait_pdf(Path(tmp) / "two.pdf", page_count=2)
            with self.assertRaises(PdfLimitExceeded):
                rm_seams.read_pdf_form_fields(pdf_path, limits=PdfLimits(max_pages=1))
            with mock.patch.object(
                rm_seams_pdf_forms, "PDFDocument", side_effect=PDFEncryptionError
            ):
                self.assertEqual(rm_seams.read_pdf_form_fields(pdf_path), [])

            # AcroForm dict present but without a list Fields entry.
            fake_doc = mock.MagicMock()
            fake_doc.catalog = {"AcroForm": {"NeedAppearances": True}}
            with (
                mock.patch.object(
                    rm_seams_pdf_forms, "PDFDocument", return_value=fake_doc
                ),
                mock.patch.object(
                    rm_seams_pdf_forms.PDFPage, "create_pages", return_value=[]
                ),
            ):
                self.assertEqual(rm_seams.read_pdf_form_fields(pdf_path), [])


class TestPageOrientationTrap(unittest.TestCase):
    """Unit and end-to-end tests for `page_orientation`."""

    def test_unit_branches(self) -> None:
        [na] = rm_trap_pdf_extras.page_orientation_trap(None, SHIPPED_SEVERITIES)
        self.assertIs(na.outcome, Outcome.NOT_MEASURED)

        [clean] = rm_trap_pdf_extras.page_orientation_trap(
            [_page(_chars("Hi", x0=72.0, y0=700.0))], SHIPPED_SEVERITIES
        )
        self.assertIs(clean.outcome, Outcome.CLEAN)

        # Page 1 portrait, page 2 rotated 90 deg, page 3 landscape + rotated 180.
        p1 = _page(_chars("P1", x0=72.0, y0=700.0))
        p2 = _page(_chars("P2", x0=72.0, y0=700.0))
        p2["rotate"] = 90
        p3 = _page(_chars("P3", x0=72.0, y0=500.0))
        p3["width"] = 792.0
        p3["height"] = 612.0
        p3["rotate"] = 180
        [viol] = rm_trap_pdf_extras.page_orientation_trap(
            [p1, p2, p3], SHIPPED_SEVERITIES
        )
        self.assertIs(viol.outcome, Outcome.VIOLATED)
        self.assertEqual(viol.page, 2)
        self.assertEqual(viol.observed, 2.0)
        self.assertIn("page 2 (rotated 90 deg)", viol.message)
        self.assertIn("page 3 (rotated 180 deg, landscape)", viol.message)

    def test_landscape_and_rotated_real_pdfs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            land_path = _write_landscape_pdf(tmp_dir / "land.pdf")
            land_report = rm_ats_pipeline.build_ats_report(
                land_path, rm_config.default_config()
            )
            land_row = next(
                f for f in land_report.findings if f.check_id == "page_orientation"
            )
            self.assertIs(land_row.outcome, Outcome.VIOLATED)
            self.assertIn("landscape", land_row.message)

            portrait_path = _write_portrait_pdf(tmp_dir / "portrait.pdf")
            rotated_path = tmp_dir / "rotated.pdf"
            reader = PdfReader(str(portrait_path))
            writer = PdfWriter()
            page = reader.pages[0]
            page.rotate(90)
            writer.add_page(page)
            with rotated_path.open("wb") as handle:
                writer.write(handle)

            rot_report = rm_ats_pipeline.build_ats_report(
                rotated_path, rm_config.default_config()
            )
            rot_row = next(
                f for f in rot_report.findings if f.check_id == "page_orientation"
            )
            self.assertIs(rot_row.outcome, Outcome.VIOLATED)
            self.assertIn("rotated 90 deg", rot_row.message)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
