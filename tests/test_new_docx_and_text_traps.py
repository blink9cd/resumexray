"""Tests for DOCX `multi_column`, `smartart_or_footnotes`, `invisible_chars`, and TXT sample."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src import (
    rm_ats_pipeline,
    rm_config,
    rm_docx_fields,
    rm_ingest,
    rm_invisible,
    rm_seams_docx_extras,
    rm_trap_docx,
    rm_trap_geometry,
    rm_trap_text,
)
from src.rm_model import Outcome, Severity
from tests.ats_pages import SHIPPED_SEVERITIES

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def _base_docx(path: Path) -> Path:
    document = docx.Document()
    document.add_paragraph("Alex Rivera")
    document.add_paragraph("alex.rivera@example.com | 555-010-2020")
    document.add_paragraph("EXPERIENCE")
    document.add_paragraph("Engineer, Example Corp | Jan 2022 - Present")
    document.save(str(path))
    return path


def _append_zip_entries(
    src_path: Path, dst_path: Path, entries: dict[str, bytes]
) -> Path:
    with zipfile.ZipFile(src_path, "r") as zin, zipfile.ZipFile(dst_path, "w") as zout:
        for item in zin.infolist():
            if item.filename not in entries:
                zout.writestr(item, zin.read(item.filename))
        for name, data in entries.items():
            zout.writestr(name, data)
    return dst_path


class TestDocxMultiColumn(unittest.TestCase):
    """DOCX `multi_column` detection across body and paragraph `w:sectPr/w:cols`."""

    def test_body_sectpr_two_columns_triggers_warn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "two_cols.docx"
            document = docx.Document()
            document.add_paragraph("Alex Rivera")
            sect_pr = document.sections[0]._sectPr
            cols = sect_pr.find(qn("w:cols"))
            if cols is None:
                cols = OxmlElement("w:cols")
                sect_pr.append(cols)
            cols.set(qn("w:num"), "2")
            document.save(str(path))

            report = rm_ats_pipeline.build_ats_report(path, rm_config.default_config())
        row = next(f for f in report.findings if f.check_id == "multi_column")
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual(row.observed, 2.0)

    def test_paragraph_sectpr_three_columns_and_invalid_num_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "para_cols.docx"
            document = docx.Document()
            p1 = document.add_paragraph("Section 1")
            p1_ppr = p1._p.get_or_add_pPr()
            # Paragraph sectPr with no w:cols child -> skipped.
            p1_ppr.append(OxmlElement("w:sectPr"))

            p2 = document.add_paragraph("Section 2")
            p2_sect = OxmlElement("w:sectPr")
            p2_cols = OxmlElement("w:cols")  # no w:num attribute -> skipped.
            p2_sect.append(p2_cols)
            p2._p.get_or_add_pPr().append(p2_sect)

            p3 = document.add_paragraph("Section 3")
            p3_sect = OxmlElement("w:sectPr")
            p3_cols = OxmlElement("w:cols")
            p3_cols.set(qn("w:num"), "not-a-number")
            p3_sect.append(p3_cols)
            p3._p.get_or_add_pPr().append(p3_sect)

            p3b = document.add_paragraph("Section 3b")
            p3b_sect = OxmlElement("w:sectPr")
            p3b_cols = OxmlElement("w:cols")
            p3b_cols.set(qn("w:num"), "1")
            p3b_sect.append(p3b_cols)
            p3b._p.get_or_add_pPr().append(p3b_sect)

            p4 = document.add_paragraph("Section 4")
            p4_sect = OxmlElement("w:sectPr")
            p4_cols = OxmlElement("w:cols")
            p4_cols.set(qn("w:num"), "3")
            p4_sect.append(p4_cols)
            p4._p.get_or_add_pPr().append(p4_sect)
            document.save(str(path))

            report = rm_ats_pipeline.build_ats_report(path, rm_config.default_config())
        row = next(f for f in report.findings if f.check_id == "multi_column")
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.observed, 3.0)

    def test_draft_sample_passes_multi_column_and_unit_helper(self) -> None:
        report = rm_ats_pipeline.build_ats_report(
            SAMPLES / "draft_resume.docx", rm_config.default_config()
        )
        row = next(f for f in report.findings if f.check_id == "multi_column")
        self.assertIs(row.outcome, Outcome.CLEAN)

        self.assertIs(
            rm_trap_geometry.multi_column_from_caller(None, SHIPPED_SEVERITIES).outcome,
            Outcome.NOT_MEASURED,
        )


class TestSmartArtAndFootnotes(unittest.TestCase):
    """DOCX `smartart_or_footnotes` seam, guards, and trap verdicts."""

    def test_trap_unit_branches(self) -> None:
        [na] = rm_trap_docx.smartart_or_footnotes_trap(None, SHIPPED_SEVERITIES)
        self.assertIs(na.outcome, Outcome.NOT_MEASURED)

        [clean] = rm_trap_docx.smartart_or_footnotes_trap((0, 0, 0), SHIPPED_SEVERITIES)
        self.assertIs(clean.outcome, Outcome.CLEAN)

        [viol] = rm_trap_docx.smartart_or_footnotes_trap((2, 1, 3), SHIPPED_SEVERITIES)
        self.assertIs(viol.outcome, Outcome.VIOLATED)
        self.assertEqual(viol.observed, 6.0)
        self.assertIn("2 SmartArt text items", viol.message)
        self.assertIn("1 footnote", viol.message)
        self.assertIn("3 endnotes", viol.message)

        [s_only] = rm_trap_docx.smartart_or_footnotes_trap(
            (1, 0, 0), SHIPPED_SEVERITIES
        )
        self.assertIn("1 SmartArt text item", s_only.message)
        [f_only] = rm_trap_docx.smartart_or_footnotes_trap(
            (0, 2, 0), SHIPPED_SEVERITIES
        )
        self.assertIn("2 footnotes", f_only.message)
        [e_only] = rm_trap_docx.smartart_or_footnotes_trap(
            (0, 0, 1), SHIPPED_SEVERITIES
        )
        self.assertIn("1 endnote", e_only.message)

        # Fallback when fake seam omits smartart_and_notes.
        self.assertEqual(rm_docx_fields.docx_smartart_counts({}), (0, 0, 0))

    def test_detects_smartart_footnotes_endnotes_and_skips_separators(self) -> None:
        smartart_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"'
            b' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            b"<a:t>Cloud Architecture</a:t><a:t>   </a:t>"
            b"</dgm:dataModel>"
        )
        footnotes_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b'<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:t>---</w:t></w:r></w:p></w:footnote>'
            b'<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:t>===</w:t></w:r></w:p></w:footnote>'
            b'<w:footnote w:id="1"><w:p><w:r><w:t>See portfolio link.</w:t></w:r></w:p></w:footnote>'
            b'<w:footnote w:id="2"><w:p><w:r><w:t>   </w:t></w:r></w:p></w:footnote>'
            b"</w:footnotes>"
        )
        endnotes_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<w:endnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b'<w:endnote w:type="separator" w:id="-1"><w:p><w:r><w:t>---</w:t></w:r></w:p></w:endnote>'
            b'<w:endnote w:id="1"><w:p><w:r><w:t>Patent pending.</w:t></w:r></w:p></w:endnote>'
            b"</w:endnotes>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            base = _base_docx(tmp_dir / "base.docx")
            rich = _append_zip_entries(
                base,
                tmp_dir / "rich.docx",
                {
                    "word/diagrams/data1.xml": smartart_xml,
                    "word/footnotes.xml": footnotes_xml,
                    "word/endnotes.xml": endnotes_xml,
                },
            )
            report = rm_ats_pipeline.build_ats_report(rich, rm_config.default_config())
        row = next(f for f in report.findings if f.check_id == "smartart_or_footnotes")
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.observed, 3.0)
        self.assertIn("1 SmartArt text item", row.message)
        self.assertIn("1 footnote", row.message)
        self.assertIn("1 endnote", row.message)

    def test_guarded_xml_handles_dtd_malformed_and_oversized_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            base = _base_docx(tmp_dir / "base.docx")
            dtd_docx = _append_zip_entries(
                base,
                tmp_dir / "dtd.docx",
                {"word/diagrams/data1.xml": b"<!DOCTYPE foo><a/>"},
            )
            # Standalone invocation runs guard_zip, refusing DTDs up front.
            with self.assertRaises(rm_ingest.IngestError):
                rm_seams_docx_extras.read_docx_smartart_and_notes(dtd_docx)
            # Direct _read_guarded_xml also rejects DTDs defensively.
            with zipfile.ZipFile(dtd_docx) as archive:
                elem, _ = rm_seams_docx_extras._read_guarded_xml(
                    archive, "word/diagrams/data1.xml"
                )
            self.assertIsNone(elem)

            bad = _append_zip_entries(
                base,
                tmp_dir / "bad.docx",
                {
                    "word/footnotes.xml": b"<unclosed",
                    "word/endnotes.xml": b"<w:endnotes/>",
                },
            )
            result = rm_seams_docx_extras.read_docx_smartart_and_notes(bad)
            self.assertEqual(result["smartart_texts"], [])
            self.assertEqual(result["footnote_texts"], [])

            with mock.patch.object(rm_seams_docx_extras, "_MAX_XML_PART_BYTES", 5):
                oversized = rm_seams_docx_extras.read_docx_smartart_and_notes(bad)
            self.assertEqual(oversized["endnote_texts"], [])

    def test_duplicate_zip_members_parsed_once_and_markdown_cell_escapes_inline(
        self,
    ) -> None:
        from src import rm_report_ats_checks

        fn_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b'<w:footnote w:id="1"><w:p><w:r><w:t>Only once</w:t></w:r></w:p></w:footnote>'
            b"</w:footnotes>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            dup_docx = Path(tmp) / "dup.docx"
            with zipfile.ZipFile(dup_docx, "w") as zout:
                zout.writestr("word/footnotes.xml", fn_xml)
                zout.writestr("word/footnotes.xml", fn_xml)
                zout.writestr("WORD/FOOTNOTES.XML", fn_xml)
            result = rm_seams_docx_extras.read_docx_smartart_and_notes(dup_docx)
        self.assertEqual(result["footnote_texts"], ["Only once"])
        self.assertEqual(
            rm_report_ats_checks.escape_markdown_cell(
                "![x](https://example.com) `<tag>` >= 10pt"
            ),
            r"!\[x\](https://example.com) \`\<tag>\` >= 10pt",
        )


class TestInvisibleCharsAndPlainSample(unittest.TestCase):
    """Cross-format `invisible_chars` detection and `samples/plain_resume.txt`."""

    def test_scanner_and_row_builder(self) -> None:
        self.assertEqual(rm_invisible.find_invisible_chars("Clean ASCII text"), [])
        # Leading BOM at index 0 is benign; mid-text BOM is flagged.
        self.assertEqual(rm_invisible.find_invisible_chars("\ufeffClean"), [])

        dirty = (
            "Python\u200b\u200b SQL\u200c\u200d\u00ad "
            "mid\ufeffbom \ufffd caf\u00c3\u00a9 \u00e2\u20ac"
        )
        hits = rm_invisible.find_invisible_chars(dirty)
        labels = {h.label: h.count for h in hits}
        self.assertEqual(labels["U+200B ZERO WIDTH SPACE"], 2)
        self.assertEqual(labels["U+200C ZERO WIDTH NON-JOINER"], 1)
        self.assertEqual(labels["U+200D ZERO WIDTH JOINER"], 1)
        self.assertEqual(labels["U+00AD SOFT HYPHEN"], 1)
        self.assertEqual(labels["U+FEFF ZERO WIDTH NO-BREAK SPACE"], 1)
        self.assertEqual(labels["U+FFFD REPLACEMENT CHARACTER"], 1)
        self.assertEqual(labels["mojibake"], 2)

        row = rm_trap_text.invisible_chars_row(hits, SHIPPED_SEVERITIES)
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.observed, 9.0)
        self.assertIn("U+200B ZERO WIDTH SPACE x2", row.message)
        self.assertIn("mojibake x2", row.message)

    def test_bundled_plain_resume_sample_triggers_expected_checks(self) -> None:
        report = rm_ats_pipeline.build_ats_report(
            SAMPLES / "plain_resume.txt", rm_config.default_config()
        )
        by_id = {f.check_id: f for f in report.findings}
        self.assertIs(by_id["invisible_chars"].outcome, Outcome.VIOLATED)
        self.assertIn("mojibake", by_id["invisible_chars"].message)
        self.assertIs(by_id["mixed_script_tokens"].outcome, Outcome.VIOLATED)
        self.assertIs(by_id["unrecognized_headings"].outcome, Outcome.VIOLATED)
        self.assertIn("MY SUPERPOWERS", by_id["unrecognized_headings"].message)
        self.assertIs(by_id["contact_block_complete"].outcome, Outcome.CLEAN)
        self.assertIs(by_id["dates_on_every_role"].outcome, Outcome.CLEAN)
        self.assertIs(by_id["reverse_chronological"].outcome, Outcome.CLEAN)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
