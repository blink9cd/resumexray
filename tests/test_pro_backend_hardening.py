"""Regression tests for Pro backend review hardening and sample alignment."""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

import docx
from docx.oxml import parse_xml
from pdfminer.pdftypes import PDFObjRef

from src import (
    rm_ats_pipeline,
    rm_diff,
    rm_ingest_format,
    rm_overlay,
    rm_pdf_limits,
    rm_report_ats,
    rm_report_ats_checks,
    rm_report_diff,
    rm_seams,
    rm_seams_docx,
    rm_seams_docx_extras,
    rm_seams_metadata,
    rm_seams_pdf_forms,
    rm_strip_metadata,
    rm_trap_measures,
    rm_trap_pdf_extras,
)
from src.rm_model import (
    AtsFinding,
    AtsReport,
    Outcome,
    Parsability,
    Severity,
    Typography,
)

_SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def _char(text: str, x0: float, y0: float, x1: float, y1: float) -> rm_seams.PdfChar:
    return {
        "text": text,
        "size": 11.0,
        "x0": x0,
        "y0": y0,
        "x1": x1,
        "y1": y1,
        "fill": (0.0, 0.0, 0.0),
        "font": "Helvetica",
        "cap_y1": y1,
    }


def _page(
    width: float, height: float, chars: list[rm_seams.PdfChar]
) -> rm_seams.PdfPage:
    return {
        "width": width,
        "height": height,
        "chars": chars,
        "images": 0,
        "paths": 0,
        "fills": [],
        "links": [],
        "rotate": 0,
    }


def _finding(
    check_id: str,
    outcome: Outcome = Outcome.CLEAN,
    *,
    observed: float | None = None,
    applies_to: tuple[str, ...] = ("pdf", "docx", "text"),
) -> AtsFinding:
    return AtsFinding(
        check_id=check_id,
        configured_severity=Severity.WARN,
        message=f"msg {check_id}",
        suggestion=f"fix {check_id}",
        outcome=outcome,
        observed=observed,
        applies_to=applies_to,
    )


class TestNonRegularFileAndWalkers(unittest.TestCase):
    """FIFO/non-regular-file guards and iterative XML/PDF walkers."""

    def test_read_regular_bytes_rejects_fifo_and_non_regular_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            regular = tmp_dir / "ok.txt"
            regular.write_bytes(b"hello world")
            data, truncated = rm_ingest_format.read_regular_bytes(regular, max_bytes=5)
            self.assertEqual(data, b"hello")
            self.assertTrue(truncated)

            # Simulated non-regular file works identically on POSIX and Windows.
            fake_st = os.stat_result((stat.S_IFIFO | 0o600, 0, 0, 1, 0, 0, 0, 0, 0, 0))
            with mock.patch.object(os, "fstat", return_value=fake_st):
                with self.assertRaisesRegex(ValueError, "not a regular file"):
                    rm_seams.read_text(regular)
                self.assertEqual(rm_ingest_format._read_head_regular(regular), b"")

            if hasattr(os, "mkfifo"):
                fifo = tmp_dir / "pipe.txt"
                os.mkfifo(fifo)
                with self.assertRaisesRegex(ValueError, "not a regular file"):
                    rm_seams.read_text(fifo)

    def test_pdf_walk_and_annots_cycle_guard(self) -> None:
        class _Node:
            def __init__(self, child: object | None = None) -> None:
                self._objs = [child] if child is not None else []

        root = _Node()
        cur = root
        for _ in range(150):
            nxt = _Node()
            cur._objs = [nxt]
            cur = nxt
        walked = rm_seams._walk(root)
        self.assertEqual(len(walked), rm_seams._MAX_LAYOUT_DEPTH + 1)

        cyclic_ref = mock.create_autospec(PDFObjRef, instance=True)
        cyclic_ref.objid = 7
        cyclic_ref.resolve.return_value = cyclic_ref
        fake_layout = mock.Mock(width=612.0, height=792.0, _objs=[])
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_seams._build_page(fake_layout, cyclic_ref)

    def test_form_field_traversal_caps_chains_cycles_and_budget(self) -> None:
        budget = rm_pdf_limits.ParseBudget(Path("mem.pdf"), rm_pdf_limits.PdfLimits())

        # Intermediate indirect chain A -> B -> dict records BOTH objids.
        ref_b = mock.create_autospec(PDFObjRef, instance=True)
        ref_b.objid = 20
        ref_b.resolve.return_value = {"T": b"Role", "V": b"Engineer"}
        ref_a = mock.create_autospec(PDFObjRef, instance=True)
        ref_a.objid = 10
        ref_a.resolve.return_value = ref_b
        seen: set[int] = set()
        out: list[rm_seams.PdfFormField] = []
        rm_seams_pdf_forms._walk_fields(
            [(ref_a, False)],
            budget=budget,
            seen_objids=seen,
            seen_pairs=set(),
            out=out,
            visited=[0],
            max_nodes=100,
        )
        self.assertEqual(seen, {10, 20})
        self.assertEqual(out, [{"name": "Role", "value": "Engineer"}])

        # Cyclic indirect chain A -> B -> A raises PdfLimitExceeded.
        cyc_a = mock.create_autospec(PDFObjRef, instance=True)
        cyc_b = mock.create_autospec(PDFObjRef, instance=True)
        cyc_a.objid = 1
        cyc_b.objid = 2
        cyc_a.resolve.return_value = cyc_b
        cyc_b.resolve.return_value = cyc_a
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_seams_pdf_forms._resolve_tracking_objids(cyc_a, set())

        # Deep tree beyond _MAX_FIELD_DEPTH stops cleanly without recursion error.
        deep: dict[str, object] = {"V": b"leaf"}
        for _ in range(rm_seams_pdf_forms._MAX_FIELD_DEPTH + 5):
            deep = {"Kids": [deep]}
        deep_out: list[rm_seams.PdfFormField] = []
        rm_seams_pdf_forms._walk_fields(
            [(deep, False)],
            budget=budget,
            seen_objids=set(),
            seen_pairs=set(),
            out=deep_out,
            visited=[0],
            max_nodes=1000,
        )
        self.assertEqual(deep_out, [])

        # Wide tree exceeding max_nodes raises PdfLimitExceeded.
        wide = {"Kids": [{"V": f"v{i}".encode()} for i in range(10)]}
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_seams_pdf_forms._walk_fields(
                [(wide, False)],
                budget=budget,
                seen_objids=set(),
                seen_pairs=set(),
                out=[],
                visited=[0],
                max_nodes=3,
            )

        # Exhausted deadline raises PdfLimitExceeded.
        expired = rm_pdf_limits.ParseBudget(
            Path("mem.pdf"), rm_pdf_limits.PdfLimits(timeout_s=0.0)
        )
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_seams_pdf_forms._walk_fields(
                [({"V": b"x"}, False)],
                budget=expired,
                seen_objids=set(),
                seen_pairs=set(),
                out=[],
                visited=[0],
                max_nodes=10,
            )

        # Long field name is truncated in _format_field_sample.
        sample = rm_trap_pdf_extras._format_field_sample(
            [{"name": "Field" * 20, "value": "ok"}]
        )
        self.assertIn('...="ok"', sample)


class TestDocxHardeningAndMetadataStrip(unittest.TestCase):
    """DOCX iterative walkers, column cap, aggregate diagram cap, and metadata strip."""

    def test_docx_walkers_depth_caps_and_max_columns(self) -> None:
        doc = docx.Document()
        body = doc.element.body
        # Build a deeply nested element to hit _MAX_XML_DEPTH in iterative walkers.
        w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        mc_ns = "http://schemas.openxmlformats.org/markup-compatibility/2006"
        xml_cols = (
            f'<w:p xmlns:w="{w_ns}" xmlns:mc="{mc_ns}">'
            "<w:pPr>"
            '<w:pPrChange w:id="1" w:author="a">'
            '<w:pPr><w:sectPr><w:cols w:num="5"/></w:sectPr></w:pPr>'
            "</w:pPrChange>"
            '<mc:AlternateContent><mc:Choice Requires="wps">'
            '<w:sectPr><w:cols w:num="999"/></w:sectPr>'
            "</mc:Choice><mc:Fallback>"
            '<w:sectPr><w:cols w:num="12"/></w:sectPr>'
            "</mc:Fallback></mc:AlternateContent>"
            "</w:pPr></w:p>"
        )
        body.append(parse_xml(xml_cols))
        self.assertEqual(rm_seams_docx._max_docx_columns(doc), 64)

        # Depth caps in _body_paragraphs, _anchored_text_boxes, _text_boxes,
        # _floating_image_count, and _iter_active_elements.
        with (
            mock.patch.object(rm_seams_docx, "_MAX_XML_DEPTH", 0),
            mock.patch.object(rm_seams_metadata, "_MAX_XML_DEPTH", 0),
        ):
            doc2 = docx.Document()
            doc2.add_paragraph("Body paragraph")
            doc2.add_table(rows=1, cols=1)
            doc2.element.body.append(
                parse_xml(
                    f'<w:p xmlns:w="{w_ns}">'
                    "<w:txbxContent><w:p><w:r><w:t>box</w:t></w:r></w:p></w:txbxContent>"
                    "</w:p>"
                )
            )
            doc2.element.body.append(
                parse_xml(
                    f'<w:sdt xmlns:w="{w_ns}"><w:sdtContent><w:p/></w:sdtContent></w:sdt>'
                )
            )
            doc2.element.body.append(
                parse_xml(
                    f'<mc:AlternateContent xmlns:mc="{mc_ns}" xmlns:w="{w_ns}">'
                    "<mc:Choice><w:p/></mc:Choice></mc:AlternateContent>"
                )
            )
            rm_seams_docx._body_paragraphs(doc2.element.body, doc2)
            rm_seams_docx._anchored_text_boxes(doc2.element.body)
            rm_seams_docx._text_boxes(doc2.element.body)
            rm_seams_docx._floating_image_count(doc2.element.body)
            rm_seams_docx._max_docx_columns(doc2)
            list(rm_seams_metadata._iter_active_elements(doc2.element.body))

        # AlternateContent with Fallback-only (no Choice) in _anchored_text_boxes.
        fallback_only = parse_xml(
            f'<w:p xmlns:w="{w_ns}" xmlns:mc="{mc_ns}">'
            "<mc:AlternateContent><mc:Fallback>"
            "<w:txbxContent><w:p><w:r><w:t>fb</w:t></w:r></w:p></w:txbxContent>"
            "</mc:Fallback></mc:AlternateContent></w:p>"
        )
        self.assertEqual(len(rm_seams_docx._anchored_text_boxes(fallback_only)), 1)

    def test_docx_extras_aggregate_diagram_cap_and_linear_notes(self) -> None:
        w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        nested_notes = ET.fromstring(
            f'<w:footnotes xmlns:w="{w_ns}">'
            '<w:footnote w:type="continuationNotice"><w:p><w:r><w:t>skip</w:t></w:r></w:p></w:footnote>'
            '<w:footnote w:id="1">'
            "<w:p><w:r><w:t>Outer </w:t><w:t/></w:r></w:p>"
            '<w:footnote w:id="2"><w:p><w:r><w:t>Inner</w:t></w:r></w:p></w:footnote>'
            "</w:footnote></w:footnotes>"
        )
        # Single-pass walk emits the outer note once without quadratic re-traversal.
        self.assertEqual(
            rm_seams_docx_extras._extract_note_texts(
                nested_notes, f"{{{w_ns}}}footnote"
            ),
            ["Outer Inner"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "diag.docx"
            docx.Document().save(str(src))
            diag_xml = (
                b'<dgm:dataModel xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                b' xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram">'
                b"<a:t>Item</a:t></dgm:dataModel>"
            )
            with zipfile.ZipFile(src, "a") as zf:
                zf.writestr("word/diagrams/data0.xml", b"<broken")
                zf.writestr("word/diagrams/data1.xml", diag_xml)
                zf.writestr("word/diagrams/data2.xml", diag_xml)
            with mock.patch.object(
                rm_seams_docx_extras,
                "_MAX_TOTAL_DIAGRAM_BYTES",
                len(b"<broken") + len(diag_xml),
            ):
                res = rm_seams_docx_extras.read_docx_smartart_and_notes(src)
            self.assertEqual(res["smartart_texts"], ["Item"])

    def test_strip_docx_app_clears_hyperlink_base_and_multiple_parts(self) -> None:
        app_ns = (
            "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "in.docx"
            dst = tmp_dir / "out.docx"
            docx.Document().save(str(src))
            # Inject HyperlinkBase into docProps/app.xml.
            with zipfile.ZipFile(src, "r") as zin:
                items = {name: zin.read(name) for name in zin.namelist()}
            items["docProps/app.xml"] = (
                f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<Properties xmlns="{app_ns}">'
                "<Company>Acme</Company>"
                "<HyperlinkBase>https://internal.example</HyperlinkBase>"
                "</Properties>"
            ).encode("utf-8")
            with zipfile.ZipFile(src, "w") as zout:
                for name, blob in items.items():
                    zout.writestr(name, blob)

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            self.assertIn("Company", stripped)
            self.assertIn("HyperlinkBase", stripped)
            with zipfile.ZipFile(dst, "r") as zchk:
                cleaned_app = zchk.read("docProps/app.xml").decode("utf-8")
            self.assertNotIn("HyperlinkBase", cleaned_app)

            # Duplicate rels pointing to the same app part are deduplicated.
            doc = docx.Document(str(dst))
            app_rel = next(
                r
                for r in doc.part.package.rels.values()
                if str(r.target_part.partname) == "/docProps/app.xml"
            )
            doc.part.package.rels["rIdDup"] = app_rel
            rm_strip_metadata._strip_docx_app(doc, set())


class TestOverlaysNonFiniteMarkdownAndDiff(unittest.TestCase):
    """1:1 overlay indexing, non-finite guards, Markdown escaping, and sample alignment."""

    def test_overlay_preserves_1_to_1_indexing_and_rejects_non_finite_floats(
        self,
    ) -> None:
        bad_p1 = _page(0.0, 792.0, [])
        nan_p2 = _page(math.nan, 792.0, [])
        good_p3 = _page(612.0, 792.0, [_char("A", 72.0, 700.0, 80.0, 712.0)])
        overlays = rm_overlay.build_page_overlays(
            [bad_p1, nan_p2, good_p3], findings=(), min_margin_in=1.0
        )
        self.assertEqual(len(overlays), 3)
        self.assertIsNone(overlays[0])
        self.assertIsNone(overlays[1])
        self.assertIsNotNone(overlays[2])
        assert overlays[2] is not None
        self.assertEqual(overlays[2].page, 3)
        self.assertIsNone(
            rm_overlay.build_page1_overlay(
                [bad_p1, good_p3], findings=(), min_margin_in=1.0
            )
        )
        self.assertEqual(rm_overlay._clamp_pct(math.nan), 2.0)

        # JSON serialization preserves null entries and 1-based page numbers.
        report = self._report(
            source_format="pdf", page1_overlay=overlays[0], page_overlays=overlays
        )
        parsed = json.loads(rm_report_ats.render_json(report))
        self.assertIsNone(parsed["page_overlays"][0])
        self.assertEqual(parsed["page_overlays"][2]["page"], 3)

    @staticmethod
    def _report(
        findings: tuple[AtsFinding, ...] = (),
        *,
        source_format: str = "text",
        extracted_text: str = "",
        page1_overlay: rm_overlay.PageOverlay | None = None,
        page_overlays: tuple[rm_overlay.PageOverlay | None, ...] = (),
    ) -> AtsReport:
        return AtsReport(
            findings=findings,
            parsability=Parsability(None, {}),
            typography=Typography(applicable=False, min_body_pt=None),
            extracted_text=extracted_text,
            hidden_text=(),
            links=(),
            source_format=source_format,
            page1_overlay=page1_overlay,
            page_overlays=page_overlays,
        )

    def test_non_finite_guards_in_measures_and_strict_json(self) -> None:
        ch = _char("x", 72.0, math.nan, 80.0, 712.0)
        self.assertEqual(rm_trap_measures.estimate_columns([ch], math.nan), 1)
        self.assertFalse(rm_trap_measures.contact_in_band(_page(612.0, math.inf, [ch])))
        self.assertEqual(
            rm_trap_measures.page_fill_share(_page(612.0, math.nan, [ch])), 0.0
        )
        self.assertEqual(
            rm_trap_measures.page_fill_share(_page(612.0, 792.0, [ch])), 0.0
        )

        nan_report = self._report((_finding("x", Outcome.VIOLATED, observed=math.nan),))
        with self.assertRaises(ValueError):
            rm_report_ats.render_json(nan_report)
        clean_report = self._report((_finding("x", Outcome.CLEAN),))
        diff = rm_diff.compare_ats(nan_report, clean_report)
        with self.assertRaises(ValueError):
            rm_report_diff.render_diff_json(diff)

    def test_markdown_escaping_sanitization_and_one_sided_after_check(self) -> None:
        self.assertEqual(
            rm_report_ats_checks.escape_markdown_cell("a\\|b\n\x1b[31mred\x1b[0m"),
            r"a\\\|b red",
        )
        before = self._report(
            (_finding("shared", Outcome.CLEAN),), extracted_text="hello\x1b[31m"
        )
        after = self._report(
            (
                _finding("shared", Outcome.CLEAN),
                _finding("only_in_after", Outcome.VIOLATED),
            ),
            extracted_text="hello",
        )
        diff = rm_diff.compare_ats(before, after)
        self.assertEqual(
            [(c.check_id, c.side) for c in diff.format_only],
            [("only_in_after", "after")],
        )
        md = rm_report_ats.render_markdown(before)
        self.assertNotIn("\x1b[31m", md)
        html_body = rm_report_ats.render_html_body(before)
        self.assertIn("<h1>ResumeXray inspection report</h1>", html_body)
        self.assertIn("Format:", html_body)

    def test_messy_two_column_pdf_matches_alex_rivera_resume_content(self) -> None:
        messy = rm_ats_pipeline.build_ats_report(_SAMPLES / "messy_two_column.pdf")
        clean = rm_ats_pipeline.build_ats_report(_SAMPLES / "alex_rivera_resume.pdf")
        diff = rm_diff.compare_ats(messy, clean)
        fixed_ids = {m.check_id for m in diff.movements if m.direction == "fixed"}
        self.assertIn("multi_column", fixed_ids)
        self.assertIn("small_body_font", fixed_ids)
        self.assertIn("narrow_margin_top", fixed_ids)
        self.assertIn("narrow_margin_left", fixed_ids)
        self.assertEqual(diff.summary["regressed"], 0)
        # Ensure all core content words from Alex Rivera's resume are present in both.
        for keyword in (
            "Alex Rivera",
            "alex.rivera@example.com",
            "Example Corp",
            "Sample Labs",
            "Example State University",
            "TypeScript",
        ):
            self.assertIn(keyword, messy.extracted_text)
            self.assertIn(keyword, clean.extracted_text)


if __name__ == "__main__":  # pragma: no cover - direct test runner
    unittest.main()
