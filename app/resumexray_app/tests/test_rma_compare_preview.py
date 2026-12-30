"""Unit tests for ResumeXray Compare Mode preview and overlap payloads."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_APP = _HERE.parent
_PROJECT = _APP.parents[1]
for _p in (str(_APP / "src"), str(_PROJECT)):
    if _p not in sys.path:  # pragma: no cover - idempotent bootstrap insert
        sys.path.insert(0, _p)

import rma_actions  # noqa: E402 - in sibling src/
import rma_preview  # noqa: E402 - in sibling src/


class TestRmaComparePreview(unittest.TestCase):
    """Tests for text_overlap_ratio and diff/compare preview payloads."""

    def test_text_overlap_ratio(self) -> None:
        self.assertEqual(rma_preview.text_overlap_ratio("", "   "), 1.0)
        self.assertEqual(
            rma_preview.text_overlap_ratio("Python Rust", "python, rust!"), 1.0
        )
        self.assertEqual(rma_preview.text_overlap_ratio("alpha beta", "gamma"), 0.0)
        self.assertAlmostEqual(
            rma_preview.text_overlap_ratio("alpha beta", "beta gamma"), 1.0 / 3.0
        )

    def test_diff_and_compare_sample_attach_previews_and_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            before = Path(tmp) / "before.txt"
            after = Path(tmp) / "after.txt"
            before.write_text(
                "Jordan Lee\nExperience\nPython Engineer\n",
                encoding="utf-8",
                newline="\n",
            )
            after.write_text(
                "Alex Rivera\nEducation\nBiology Major\n",
                encoding="utf-8",
                newline="\n",
            )

            diff_reply = rma_actions.dispatch_action(
                "diff",
                {"before": str(before), "after": str(after)},
                settings_path=settings_path,
            )
            self.assertTrue(diff_reply["ok"])
            diff_data = diff_reply["data"]
            assert isinstance(diff_data, dict)
            self.assertEqual(diff_data["before_preview"]["kind"], "text")
            self.assertEqual(diff_data["after_preview"]["kind"], "text")
            self.assertEqual(diff_data["text_overlap"], 0.0)
            self.assertIsInstance(diff_data["before_findings"], list)
            self.assertIsInstance(diff_data["after_findings"], list)
            for side_key in ("before_findings", "after_findings"):
                side_findings = diff_data[side_key]
                assert isinstance(side_findings, list)
                self.assertGreater(len(side_findings), 0)
                for row in side_findings:
                    self.assertEqual(
                        set(row.keys()),
                        {
                            "check_id",
                            "outcome",
                            "configured_severity",
                            "observed",
                            "threshold",
                            "page",
                            "unit",
                            "message",
                        },
                    )
                    self.assertEqual(row["outcome"], "violated")

            compare_sample = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "compare_docx_vs_pdf"},
                settings_path=settings_path,
            )
            self.assertTrue(compare_sample["ok"])
            compare_data = compare_sample["data"]
            assert isinstance(compare_data, dict)
            self.assertEqual(compare_data["mode"], "diff")
            self.assertEqual(compare_data["before_preview"]["kind"], "docx")
            self.assertEqual(compare_data["after_preview"]["kind"], "pdf")
            self.assertIsNone(compare_data["before_overlay"])
            self.assertIsInstance(compare_data["after_overlay"], dict)
            self.assertEqual(compare_data["before_overlays"], [])
            self.assertEqual(
                compare_data["after_overlays"], [compare_data["after_overlay"]]
            )
            self.assertIsInstance(compare_data["before_findings"], list)
            self.assertIsInstance(compare_data["after_findings"], list)
            before_ids = {row["check_id"] for row in compare_data["before_findings"]}
            self.assertIn("layout_tables", before_ids)
            self.assertIsInstance(compare_data["text_overlap"], float)
            self.assertGreater(compare_data["text_overlap"], 0.0)

    def test_compare_messy_to_clean_pdf_and_pdf_vs_txt_samples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"

            pdf_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "compare_messy_to_clean_pdf"},
                settings_path=settings_path,
            )
            self.assertTrue(pdf_reply["ok"])
            pdf_data = pdf_reply["data"]
            assert isinstance(pdf_data, dict)
            self.assertEqual(pdf_data["mode"], "diff")
            self.assertEqual(pdf_data["before_preview"]["kind"], "pdf")
            self.assertEqual(pdf_data["after_preview"]["kind"], "pdf")
            self.assertIsInstance(pdf_data["before_overlay"], dict)
            self.assertIsInstance(pdf_data["after_overlay"], dict)
            self.assertGreaterEqual(len(pdf_data["before_overlays"]), 1)
            self.assertGreaterEqual(len(pdf_data["after_overlays"]), 1)
            fixed_ids = {
                m["check_id"]
                for m in pdf_data["diff"]["movements"]
                if m["direction"] == "fixed"
            }
            self.assertGreaterEqual(len(fixed_ids), 6)

            txt_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "compare_pdf_vs_txt"},
                settings_path=settings_path,
            )
            self.assertTrue(txt_reply["ok"])
            txt_data = txt_reply["data"]
            assert isinstance(txt_data, dict)
            self.assertEqual(txt_data["mode"], "diff")
            self.assertEqual(txt_data["before_preview"]["kind"], "pdf")
            self.assertEqual(txt_data["after_preview"]["kind"], "text")
            self.assertGreater(txt_data["text_overlap"], 0.7)
            regressed_ids = {
                m["check_id"]
                for m in txt_data["diff"]["movements"]
                if m["direction"] == "regressed"
            }
            self.assertIn("invisible_chars", regressed_ids)
            self.assertIn("mixed_script_tokens", regressed_ids)


if __name__ == "__main__":  # pragma: no cover - direct test invocation
    unittest.main()
