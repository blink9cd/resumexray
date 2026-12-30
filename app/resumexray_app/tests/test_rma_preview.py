"""Unit tests for ResumeXray's structured Original-tab document preview builder."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import docx
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

_HERE = Path(__file__).resolve().parent
_APP = _HERE.parent
_PROJECT = _APP.parents[1]
for _p in (str(_APP / "src"), str(_PROJECT)):
    if _p not in sys.path:  # pragma: no cover - idempotent bootstrap insert
        sys.path.insert(0, _p)

import rma_actions  # noqa: E402 - in sibling src/
import rma_preview  # noqa: E402 - in sibling src/
from src import rm_ingest  # noqa: E402 - project root inserted above


def _save_rich_docx(path: Path) -> None:
    """Create a synthetic DOCX with headings, paragraphs, tracked edits, tables, and text boxes."""
    doc = docx.Document()
    doc.add_heading("Jordan Lee", level=1)
    doc.add_heading("Experience", level=2)

    # Empty paragraph should be skipped.
    doc.add_paragraph("   ")

    # Paragraph with normal text, tab, line break, tracked insertion, and tracked deletion.
    p = doc.add_paragraph()
    p.add_run("Senior ")
    p.add_run("Engineer")
    p._p.append(
        parse_xml(
            f"<w:r {nsdecls('w')}><w:tab/><w:t></w:t><w:br/><w:t>Remote</w:t></w:r>"
        )
    )
    p._p.append(
        parse_xml(
            f'<w:ins {nsdecls("w")} w:id="1" w:author="Alex">'
            "<w:r><w:t> Lead</w:t></w:r>"
            "</w:ins>"
        )
    )
    p._p.append(
        parse_xml(
            f'<w:del {nsdecls("w")} w:id="2" w:author="Alex">'
            "<w:r><w:delText> Junior</w:delText><w:tab/><w:br/><w:t></w:t></w:r>"
            "</w:del>"
        )
    )

    # Table with a horizontally merged cell and an empty row.
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Skill"
    tbl.cell(0, 1).text = "Level"
    merged = tbl.cell(1, 0).merge(tbl.cell(1, 1))
    merged.text = "Python"

    # Empty table should be skipped.
    doc.add_table(rows=1, cols=1)

    # Paragraph anchoring a modern mc:AlternateContent text box (Choice + Fallback)
    # plus a fallback-only text box and a duplicate box.
    anchor_p = doc.add_paragraph("Body line")
    mc_ns = (
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    )
    anchor_p._p.append(
        parse_xml(
            f"<mc:AlternateContent {mc_ns}>"
            "<mc:Choice><w:drawing><w:txbxContent>"
            "<w:p><w:r><w:t>Sidebar Contact</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>   </w:t></w:r></w:p>"
            "<w:tbl/>"
            "</w:txbxContent></w:drawing></mc:Choice>"
            "<mc:Fallback><w:pict><w:txbxContent>"
            "<w:p><w:r><w:t>Sidebar Contact</w:t></w:r></w:p>"
            "</w:txbxContent></w:pict></mc:Fallback>"
            "</mc:AlternateContent>"
        )
    )
    # Run containing an mc:AlternateContent (tests skip inside _collect_run_text_without_txbx).
    anchor_p._p.append(
        parse_xml(
            f"<w:r {mc_ns}><mc:AlternateContent>"
            "<mc:Choice><w:drawing/></mc:Choice>"
            "<mc:Fallback><w:pict><w:txbxContent>"
            "<w:p><w:r><w:t>Fallback Box</w:t></w:r></w:p>"
            "</w:txbxContent></w:pict></mc:Fallback>"
            "</mc:AlternateContent></w:r>"
        )
    )
    # Duplicate text box content should be deduplicated.
    anchor_p._p.append(
        parse_xml(
            f"<w:r {mc_ns}><w:txbxContent>"
            "<w:p><w:r><w:t>Sidebar Contact</w:t></w:r></w:p>"
            "</w:txbxContent></w:r>"
        )
    )

    doc.save(str(path))


class TestRmaPreview(unittest.TestCase):
    """Tests for rma_preview.build_document_preview and rma_actions wiring."""

    def test_pdf_returns_pdf_kind(self) -> None:
        result = rma_preview.build_document_preview(Path("resume.pdf"), "pdf")
        self.assertEqual(result, {"kind": "pdf"})

    def test_text_normal_and_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "resume.txt"
            path.write_bytes(b"Line 1\nLine 2 \xff\n")
            result = rma_preview.build_document_preview(path, "text")
            self.assertEqual(result["kind"], "text")
            self.assertEqual(result["lines"], ["Line 1", "Line 2 \ufffd"])
            self.assertFalse(result["truncated"])

    def test_text_truncates_by_lines_and_chars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            many_lines = Path(tmp) / "many_lines.txt"
            many_lines.write_text(
                "\n".join(f"L{i}" for i in range(rma_preview.MAX_PREVIEW_LINES + 5)),
                encoding="utf-8",
                newline="\n",
            )
            res_lines = rma_preview.build_document_preview(many_lines, "text")
            self.assertEqual(res_lines["kind"], "text")
            self.assertTrue(res_lines["truncated"])
            lines_list = res_lines["lines"]
            assert isinstance(lines_list, list)
            self.assertEqual(len(lines_list), rma_preview.MAX_PREVIEW_LINES)

            huge_line = Path(tmp) / "huge_line.txt"
            huge_line.write_text(
                "A" * (rma_preview.MAX_PREVIEW_CHARS + 50),
                encoding="utf-8",
                newline="\n",
            )
            res_chars = rma_preview.build_document_preview(huge_line, "text")
            self.assertTrue(res_chars["truncated"])
            char_lines = res_chars["lines"]
            assert isinstance(char_lines, list)
            self.assertEqual(len(char_lines[0]), rma_preview.MAX_PREVIEW_CHARS)

    def test_docx_rich_structure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rich.docx"
            _save_rich_docx(path)
            result = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(result["kind"], "docx")
            self.assertFalse(result["truncated"])
            blocks = result["blocks"]
            assert isinstance(blocks, list)
            self.assertEqual(blocks[0]["type"], "heading")
            self.assertEqual(blocks[0]["level"], 1)
            self.assertEqual(blocks[1]["type"], "heading")
            self.assertEqual(blocks[1]["level"], 2)

            tracked_para = blocks[2]
            self.assertEqual(tracked_para["type"], "paragraph")
            runs = tracked_para["runs"]
            assert isinstance(runs, list)
            self.assertEqual(
                runs,
                [
                    {"type": "text", "text": "Senior Engineer\t\nRemote"},
                    {"type": "ins", "text": " Lead"},
                    {"type": "del", "text": " Junior\t\n"},
                ],
            )

            table_block = blocks[3]
            self.assertEqual(table_block["type"], "table")
            self.assertEqual(
                table_block["rows"],
                [["Skill", "Level"], ["Python"]],
            )

            self.assertEqual(
                result["text_boxes"],
                ["Sidebar Contact", "Fallback Box"],
            )

    def test_docx_run_styles_colors_and_alignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "styled.docx"
            doc = docx.Document()
            p = doc.add_paragraph()
            p._p.append(
                parse_xml(f'<w:pPr {nsdecls("w")}><w:jc w:val="center"/></w:pPr>')
            )
            p._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}>"
                    '<w:rPr><w:b/><w:i/><w:u w:val="single"/>'
                    '<w:color w:val="1A4D8F"/><w:sz w:val="28"/></w:rPr>'
                    "<w:t>Styled Title</w:t></w:r>"
                )
            )
            p._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}>"
                    '<w:rPr><w:b w:val="0"/><w:i w:val="false"/>'
                    '<w:u w:val="none"/><w:color w:val="auto"/>'
                    '<w:sz w:val="bad"/></w:rPr>'
                    "<w:t> Plain</w:t></w:r>"
                )
            )
            p2 = doc.add_paragraph()
            p2._p.append(
                parse_xml(f'<w:pPr {nsdecls("w")}><w:jc w:val="both"/></w:pPr>')
            )
            p2._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}>"
                    '<w:rPr><w:color w:val="not-hex"/><w:sz w:val="400"/></w:rPr>'
                    "<w:t>Justified</w:t></w:r>"
                )
            )
            p2._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}><w:rPr><w:b/></w:rPr><w:t> Bold</w:t></w:r>"
                )
            )
            doc.save(str(path))

            result = rma_preview.build_document_preview(path, "docx")
            blocks = result["blocks"]
            assert isinstance(blocks, list)
            self.assertEqual(blocks[0]["align"], "center")
            self.assertEqual(
                blocks[0]["runs"],
                [
                    {
                        "type": "text",
                        "text": "Styled Title",
                        "bold": True,
                        "italic": True,
                        "underline": True,
                        "color": "#1a4d8f",
                        "size_pt": 14.0,
                    },
                    {"type": "text", "text": " Plain"},
                ],
            )
            self.assertEqual(blocks[1]["align"], "justify")
            self.assertEqual(
                blocks[1]["runs"],
                [
                    {"type": "text", "text": "Justified"},
                    {"type": "text", "text": " Bold", "bold": True},
                ],
            )

    def test_docx_extracts_headers_and_footers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hf.docx"
            doc = docx.Document()
            section = doc.sections[0]
            section.header.paragraphs[0].text = "Jordan Lee | jordan@example.com"
            section.footer.paragraphs[0].text = "Page 1"
            section2 = doc.add_section()
            section2.header.is_linked_to_previous = False
            section2.header.paragraphs[0].text = "Jordan Lee | jordan@example.com"
            doc.add_paragraph("Body line")
            doc.save(str(path))

            result = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(result["headers"], ["Jordan Lee | jordan@example.com"])
            self.assertEqual(result["footers"], ["Page 1"])

    def test_docx_splits_pages_and_reports_page_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multipage.docx"
            doc = docx.Document()
            doc.sections[0].page_width = docx.shared.Inches(8.27)
            doc.sections[0].page_height = docx.shared.Inches(11.69)

            doc.add_paragraph("Page 1 intro")
            # Explicit page break before this paragraph.
            p2 = doc.add_paragraph("Page 2 via pageBreakBefore")
            p2._p.insert(
                0,
                parse_xml(f"<w:pPr {nsdecls('w')}><w:pageBreakBefore/></w:pPr>"),
            )
            # Disabled pageBreakBefore stays on Page 2.
            p2b = doc.add_paragraph("Still page 2")
            p2b._p.insert(
                0,
                parse_xml(
                    f'<w:pPr {nsdecls("w")}><w:pageBreakBefore w:val="0"/></w:pPr>'
                ),
            )
            # Standalone empty paragraph with w:br type="page" flushes Page 2.
            brk = doc.add_paragraph()
            brk._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:br w:type="page"/></w:r>'))
            # Page 3 paragraph with trailing w:br type="page" flushes Page 3.
            p3 = doc.add_paragraph()
            p3._p.append(
                parse_xml(
                    f'<w:r {nsdecls("w")}><w:t>Page 3</w:t><w:br w:type="page"/></w:r>'
                )
            )
            # Page 4 paragraph starting with lastRenderedPageBreak on already-empty page,
            # followed by another paragraph with leading lastRenderedPageBreak -> Page 5.
            p4 = doc.add_paragraph()
            p4._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}><w:lastRenderedPageBreak/><w:t>Page 4</w:t></w:r>"
                )
            )
            p5 = doc.add_paragraph()
            p5._p.append(
                parse_xml(
                    f"<w:r {nsdecls('w')}><w:lastRenderedPageBreak/><w:t>Page 5</w:t></w:r>"
                )
            )
            doc.save(str(path))

            result = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(result["page_size_in"], [8.27, 11.69])
            pages = result["pages"]
            blocks = result["blocks"]
            assert isinstance(pages, list) and isinstance(blocks, list)
            self.assertEqual([len(p) for p in pages], [1, 2, 1, 1, 1])
            self.assertEqual(len(blocks), 6)

            # Empty DOCX yields pages == [] and falls back to default 8.5x11 when size missing.
            empty_path = Path(tmp) / "empty.docx"
            empty_doc = docx.Document()
            empty_doc.sections[0].page_width = None
            empty_doc.save(str(empty_path))
            empty_res = rma_preview.build_document_preview(empty_path, "docx")
            self.assertEqual(empty_res["pages"], [])
            self.assertEqual(empty_res["blocks"], [])
            self.assertEqual(empty_res["page_size_in"], [8.5, 11.0])

    def test_docx_truncates_at_max_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.docx"
            doc = docx.Document()
            for i in range(5):
                doc.add_paragraph(f"Para {i}")
            doc.save(str(path))
            with mock.patch.object(rma_preview, "MAX_DOCX_BLOCKS", 3):
                result = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(result["kind"], "docx")
            self.assertTrue(result["truncated"])
            blocks = result["blocks"]
            assert isinstance(blocks, list)
            self.assertEqual(len(blocks), 3)

    def test_unavailable_fallbacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.txt"
            self.assertEqual(
                rma_preview.build_document_preview(missing, "text")["kind"],
                "unavailable",
            )
            bad_zip = Path(tmp) / "bad.docx"
            bad_zip.write_bytes(b"not a zip")
            self.assertEqual(
                rma_preview.build_document_preview(bad_zip, "docx")["kind"],
                "unavailable",
            )
            self.assertEqual(
                rma_preview.build_document_preview(bad_zip, "rtf")["kind"],
                "unavailable",
            )
            with mock.patch.object(
                rm_ingest, "guard_zip", side_effect=rm_ingest.IngestError("bomb")
            ):
                self.assertEqual(
                    rma_preview.build_document_preview(bad_zip, "docx")["kind"],
                    "unavailable",
                )

    def test_actions_attach_document_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            txt = Path(tmp) / "plain.txt"
            txt.write_text(
                "Jordan Lee\njordan@example.com\n", encoding="utf-8", newline="\n"
            )

            check_reply = rma_actions.dispatch_action(
                "check", {"path": str(txt)}, settings_path=settings_path
            )
            self.assertTrue(check_reply["ok"])
            check_data = check_reply["data"]
            assert isinstance(check_data, dict)
            self.assertEqual(check_data["document_preview"]["kind"], "text")

            sample_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "draft_resume.docx"},
                settings_path=settings_path,
            )
            self.assertTrue(sample_reply["ok"])
            sample_data = sample_reply["data"]
            assert isinstance(sample_data, dict)
            self.assertEqual(sample_data["document_preview"]["kind"], "docx")

    def test_docx_multi_column_sections_tag_only_multi_column_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multicol.docx"
            doc = docx.Document()

            # Section 1: 1-column top header ended by a continuous w:pPr/w:sectPr (cols=1),
            # plus a section break with no w:cols child.
            header_p = doc.add_heading("Jordan Lee", level=1)
            header_p._p.get_or_add_pPr().append(
                parse_xml(
                    f"<w:sectPr {nsdecls('w')}>"
                    '<w:type w:val="continuous"/>'
                    '<w:cols w:num="1"/>'
                    "</w:sectPr>"
                )
            )
            no_cols_break = doc.add_paragraph("")
            no_cols_break._p.get_or_add_pPr().append(
                parse_xml(
                    f'<w:sectPr {nsdecls("w")}><w:type w:val="continuous"/></w:sectPr>'
                )
            )

            # Section 2: 2-column body ended by an empty section-break paragraph (cols=2).
            doc.add_heading("Experience", level=2)
            doc.add_paragraph("Left column role")
            empty_break = doc.add_paragraph("")
            empty_break._p.get_or_add_pPr().append(
                parse_xml(
                    f"<w:sectPr {nsdecls('w')}>"
                    '<w:type w:val="continuous"/>'
                    '<w:cols w:num="2"/>'
                    "</w:sectPr>"
                )
            )

            # Section 3: 2-column trailing section governed by body/w:sectPr (cols=2).
            doc.add_paragraph("Trailing column block")
            w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            body_sect_pr = doc.element.body.find(f"{w_ns}sectPr")
            assert body_sect_pr is not None
            existing_cols = body_sect_pr.find(f"{w_ns}cols")
            if existing_cols is not None:
                body_sect_pr.remove(existing_cols)
            body_sect_pr.append(parse_xml(f'<w:cols {nsdecls("w")} w:num="2"/>'))
            doc.save(str(path))

            result = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(result["kind"], "docx")
            blocks = result["blocks"]
            assert isinstance(blocks, list)
            self.assertEqual(len(blocks), 4)
            self.assertNotIn("columns", blocks[0])
            self.assertEqual(blocks[1]["columns"], 2)
            self.assertEqual(blocks[2]["columns"], 2)
            self.assertEqual(blocks[3]["columns"], 2)

            # Also cover missing body/w:sectPr (no-op) via a body without sectPr.
            no_sect_path = Path(tmp) / "no_sect.docx"
            doc2 = docx.Document()
            doc2.add_paragraph("Plain")
            sect2 = doc2.element.body.find(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sectPr"
            )
            if sect2 is not None:
                doc2.element.body.remove(sect2)
            doc2.save(str(no_sect_path))
            res2 = rma_preview.build_document_preview(no_sect_path, "docx")
            blocks2 = res2["blocks"]
            assert isinstance(blocks2, list)
            self.assertNotIn("columns", blocks2[0])


if __name__ == "__main__":  # pragma: no cover - direct test invocation
    unittest.main()
