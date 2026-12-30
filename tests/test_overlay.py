"""Tests for Page 1 radiographic overlay geometry (`rm_overlay`)."""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats_pipeline, rm_overlay
from src.rm_model import AtsFinding, HiddenText, Outcome, Severity
from src.rm_seams import PdfChar, PdfPage

_SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def _char(
    text: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    size: float = 11.0,
    fill: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> PdfChar:
    return {
        "text": text,
        "x0": x0,
        "y0": y0,
        "x1": x1,
        "y1": y1,
        "cap_y1": y1,
        "size": size,
        "font": "Helvetica",
        "fill": fill,
    }


def _page(chars: list[PdfChar], width: float = 612.0, height: float = 792.0) -> PdfPage:
    return {
        "width": width,
        "height": height,
        "chars": chars,
        "fills": [],
        "images": 0,
        "paths": 0,
        "links": [],
    }


def _violated(check_id: str, severity: Severity = Severity.WARN) -> AtsFinding:
    return AtsFinding(check_id, severity, "violated", "fix", Outcome.VIOLATED)


class TestPage1Overlay(unittest.TestCase):
    """Page 1 geometry, column split, and trap marker generation."""

    def test_empty_or_degenerate_pages_return_none(self) -> None:
        self.assertIsNone(
            rm_overlay.build_page1_overlay([], findings=(), min_margin_in=1.0)
        )
        self.assertIsNone(
            rm_overlay.build_page1_overlay(
                [_page([], width=0.0, height=792.0)], findings=(), min_margin_in=1.0
            )
        )
        self.assertIsNone(
            rm_overlay.build_page1_overlay(
                [_page([], width=0.1, height=792.0)], findings=(), min_margin_in=1.0
            )
        )

    def test_clean_single_pdf_produces_overlay_without_split(self) -> None:
        report = rm_ats_pipeline.build_ats_report(_SAMPLES / "clean_single.pdf")
        overlay = report.page1_overlay
        self.assertIsNotNone(overlay)
        assert overlay is not None
        self.assertAlmostEqual(overlay.page_width_in, 8.5, places=2)
        self.assertAlmostEqual(overlay.page_height_in, 11.0, places=2)
        self.assertEqual(overlay.min_margin_in, 1.0)
        self.assertIsNone(overlay.column_split_x_pct)
        self.assertEqual(
            set(overlay.margins_in.keys()), {"top", "bottom", "left", "right"}
        )

    def test_messy_two_column_pdf_produces_split_and_margin_markers(self) -> None:
        report = rm_ats_pipeline.build_ats_report(_SAMPLES / "messy_two_column.pdf")
        overlay = report.page1_overlay
        self.assertIsNotNone(overlay)
        assert overlay is not None
        self.assertIsNotNone(overlay.column_split_x_pct)
        assert overlay.column_split_x_pct is not None
        self.assertGreater(overlay.column_split_x_pct, 10.0)
        self.assertLess(overlay.column_split_x_pct, 90.0)
        marker_ids = {m.check_id for m in overlay.trap_markers}
        self.assertIn("multi_column", marker_ids)
        for marker in overlay.trap_markers:
            self.assertGreaterEqual(marker.x_pct, 0.0)
            self.assertLessEqual(marker.x_pct, 100.0)
            self.assertGreaterEqual(marker.y_pct, 0.0)
            self.assertLessEqual(marker.y_pct, 100.0)

    def test_docx_and_text_reports_have_none_overlay(self) -> None:
        docx_report = rm_ats_pipeline.build_ats_report(_SAMPLES / "draft_resume.docx")
        self.assertIsNone(docx_report.page1_overlay)
        txt_report = rm_ats_pipeline.build_ats_report(
            "Alex Rivera\nalex@example.com\nExperience\nEngineer -- 2020-2024\n"
        )
        self.assertIsNone(txt_report.page1_overlay)

    def test_synthetic_narrow_margins_header_contact_and_hidden_text_markers(
        self,
    ) -> None:
        # Narrow on all four edges + header contact + white hidden text on Page 1.
        chars = [
            _char("alex@example.com", 20.0, 770.0, 120.0, 782.0),
            _char("body", 20.0, 20.0, 595.0, 32.0),
            _char("secret", 200.0, 400.0, 260.0, 412.0, fill=(1.0, 1.0, 1.0)),
        ]
        page = _page(chars)
        findings = (
            _violated("narrow_margin_top"),
            _violated("narrow_margin_bottom"),
            _violated("narrow_margin_left"),
            _violated("narrow_margin_right"),
            _violated("contact_in_header_footer", Severity.FAIL),
            _violated("background_fill_text", Severity.FAIL),
        )
        hidden = (
            HiddenText(
                text="secret",
                fill_color=(1.0, 1.0, 1.0),
                section=None,
                char_count=6,
                page=1,
                size_pt=11.0,
                techniques=("background_fill_text",),
                detail="white",
                bbox=(100.0, 400.0, 160.0, 412.0),
            ),
            HiddenText(
                text="micro",
                fill_color=(0.0, 0.0, 0.0),
                section=None,
                char_count=5,
                page=1,
                size_pt=2.0,
                techniques=("microtext",),
                detail="2.0pt",
            ),
            HiddenText(
                text="page2secret",
                fill_color=(1.0, 1.0, 1.0),
                section=None,
                char_count=11,
                page=2,
                size_pt=11.0,
                techniques=("background_fill_text",),
                detail="white",
                bbox=(100.0, 400.0, 160.0, 412.0),
            ),
            HiddenText(
                text="micro",
                fill_color=(0.0, 0.0, 0.0),
                section=None,
                char_count=5,
                page=1,
                size_pt=2.0,
                techniques=("microtext",),
                detail="2.0pt",
            ),
        )
        overlay = rm_overlay.build_page1_overlay(
            [page], findings=findings, min_margin_in=1.0, hidden_text=hidden
        )
        assert overlay is not None
        by_id = {m.check_id: m for m in overlay.trap_markers}
        self.assertIn("narrow_margin_top", by_id)
        self.assertIn("narrow_margin_bottom", by_id)
        self.assertIn("narrow_margin_left", by_id)
        self.assertIn("narrow_margin_right", by_id)
        self.assertIn("contact_in_header_footer", by_id)
        self.assertIn("background_fill_text", by_id)
        self.assertIn("microtext", by_id)
        # Real bbox places background_fill_text near x=21.2%, not hardcoded 50%.
        self.assertLess(by_id["background_fill_text"].x_pct, 30.0)
        self.assertEqual(by_id["microtext"].x_pct, 50.0)
        self.assertEqual(overlay.narrow_edges, ("top", "bottom", "left", "right"))
        # Header contact is near top of page (small y_pct).
        self.assertLess(by_id["contact_in_header_footer"].y_pct, 10.0)

    def test_page2_only_violations_produce_no_false_page1_markers(self) -> None:
        # Page 1 has wide margins, no header/footer contact, and a non-straddling
        # gutter (a lone right-aligned footer), while findings report violations
        # that occurred on Page 2.
        chars = [
            _char("Row1", 80.0, 650.0, 200.0, 662.0),
            _char("Row2", 80.0, 620.0, 200.0, 632.0),
            _char("Row3", 80.0, 590.0, 200.0, 602.0),
            _char("Footer", 450.0, 100.0, 520.0, 112.0),
        ]
        page = _page(chars)
        findings = (
            _violated("multi_column"),
            _violated("narrow_margin_left"),
            _violated("contact_in_header_footer", Severity.FAIL),
        )
        overlay = rm_overlay.build_page1_overlay(
            [page], findings=findings, min_margin_in=1.0
        )
        assert overlay is not None
        self.assertIsNone(overlay.column_split_x_pct)
        self.assertEqual(overlay.trap_markers, ())

        # Page 1 with zero glyphs + multi_column violation on another page.
        empty_overlay = rm_overlay.build_page1_overlay(
            [_page([])], findings=(_violated("multi_column"),), min_margin_in=1.0
        )
        assert empty_overlay is not None
        self.assertIsNone(empty_overlay.column_split_x_pct)
        self.assertEqual(empty_overlay.trap_markers, ())

    def test_two_page_resume_produces_distinct_per_page_overlays(self) -> None:
        report = rm_ats_pipeline.build_ats_report(_SAMPLES / "two_page_resume.pdf")
        self.assertEqual(len(report.page_overlays), 2)
        self.assertEqual(report.page1_overlay, report.page_overlays[0])

        page1, page2 = report.page_overlays
        assert page1 is not None and page2 is not None
        self.assertIn("top", page1.narrow_edges)
        self.assertIsNotNone(page1.column_split_x_pct)
        self.assertIsNone(page1.sparse_fill_pct)

        self.assertIn("left", page2.narrow_edges)
        self.assertIsNone(page2.column_split_x_pct)
        self.assertIsNotNone(page2.sparse_fill_pct)
        assert page2.sparse_fill_pct is not None
        self.assertAlmostEqual(page2.sparse_fill_pct, 7.4, delta=0.5)

    def test_build_page_overlays_filters_hidden_text_and_handles_sparse_without_observed(
        self,
    ) -> None:
        page1 = _page([_char("Page1", 80.0, 650.0, 200.0, 662.0)])
        page2 = _page([_char("Page2", 80.0, 650.0, 200.0, 662.0)])
        hidden = (
            HiddenText(
                text="p2secret",
                fill_color=(1.0, 1.0, 1.0),
                section=None,
                char_count=8,
                page=2,
                size_pt=11.0,
                techniques=("background_fill_text",),
                detail="white",
                bbox=(100.0, 400.0, 160.0, 412.0),
            ),
        )
        findings = (
            _violated("background_fill_text", Severity.FAIL),
            _violated("sparse_trailing_page", Severity.WARN),
        )
        overlays = rm_overlay.build_page_overlays(
            [page1, page2],
            findings=findings,
            min_margin_in=1.0,
            hidden_text=hidden,
        )
        self.assertEqual(len(overlays), 2)
        assert overlays[0] is not None and overlays[1] is not None
        self.assertEqual(overlays[0].trap_markers, ())
        self.assertEqual(
            [m.check_id for m in overlays[1].trap_markers], ["background_fill_text"]
        )
        self.assertIsNone(overlays[1].sparse_fill_pct)


if __name__ == "__main__":
    unittest.main()
