"""Tests for ResumeXray's PageAppLive backend bridge CLI and core actions."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

_HERE = Path(__file__).resolve().parent
_PROJECT = _HERE.parents[1]
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "src"))
sys.path.insert(0, str(_PROJECT))

import resumexray_app  # noqa: E402 - beside this file
import rma_actions  # noqa: E402 - in sibling src/

_SAMPLES = _PROJECT / "samples"
_CLEAN_PDF = _SAMPLES / "clean_single.pdf"
_MESSY_PDF = _SAMPLES / "messy_two_column.pdf"
_DRAFT_DOCX = _SAMPLES / "draft_resume.docx"


def _write_utf8(path: Path, text: str) -> None:
    """Write UTF-8 *text* to *path* using raw bytes."""
    path.write_bytes(text.encode("utf-8"))


def _write_large_image_only_pdf(
    path: Path, *, min_bytes: int = 5 * 1024 * 1024
) -> None:
    """Create a valid > 5 MiB PDF with one raster-image-only (no-text) page."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    img = DecodedStreamObject()
    img[NameObject("/Type")] = NameObject("/XObject")
    img[NameObject("/Subtype")] = NameObject("/Image")
    img[NameObject("/Width")] = NumberObject(1)
    img[NameObject("/Height")] = NumberObject(1)
    img[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
    img[NameObject("/BitsPerComponent")] = NumberObject(8)
    img.set_data(b"\xff\x00\x00")
    img_ref = writer._add_object(img)

    resources = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): img_ref})}
    )
    page[NameObject("/Resources")] = resources

    content = DecodedStreamObject()
    content.set_data(b"q 612 0 0 792 0 0 cm /Im0 Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)

    buf = io.BytesIO()
    writer.write(buf)
    base = buf.getvalue()
    marker = b"%%EOF"
    idx = base.rfind(marker)
    pad_len = max(0, min_bytes - len(base) + 64)
    padding = b"%" + (b"A" * 78 + b"\n") * (pad_len // 79 + 1)
    path.write_bytes(base[:idx] + padding + base[idx:])


def _write_encrypted_pdf(path: Path) -> None:
    """Create a password-protected PDF that requires a user password to open."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt(user_password="secret-user-pw", owner_password="secret-owner-pw")
    with path.open("wb") as handle:
        writer.write(handle)


class BridgeCoreActionsTest(unittest.TestCase):
    """Core check, diff, export, and selfcheck tests for rma_actions."""

    def test_check_valid_pdf_returns_report_and_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            reply = rma_actions.dispatch_action(
                "check", {"path": str(_CLEAN_PDF)}, settings_path=settings_file
            )
            self.assertEqual(reply["schema"], 1)
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertIsNone(data["settings_warning"])
            report = data["report"]
            assert isinstance(report, dict)
            self.assertEqual(report["source_format"], "pdf")
            self.assertTrue(report["extracted_text"])

    def test_check_large_over_5mib_image_only_pdf_reports_image_only_page(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            large_pdf = tmp_path / "scanned_large.pdf"
            _write_large_image_only_pdf(large_pdf)
            self.assertGreater(large_pdf.stat().st_size, 5 * 1024 * 1024)
            reply = rma_actions.dispatch_action(
                "check",
                {"path": str(large_pdf)},
                settings_path=tmp_path / "settings.json",
            )
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            report = data["report"]
            assert isinstance(report, dict)
            findings = {f["check_id"]: f for f in report["findings"]}
            self.assertIn("image_only_page", findings)
            self.assertEqual(findings["image_only_page"]["outcome"], "violated")

    def test_check_corrupt_unreadable_and_encrypted_pdfs_return_clean_error(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"

            corrupt = tmp_path / "corrupt.pdf"
            corrupt.write_bytes(b"%PDF-1.4\x00broken")
            bad_reply = rma_actions.dispatch_action(
                "check", {"path": str(corrupt)}, settings_path=settings_file
            )
            self.assertEqual(bad_reply["schema"], 1)
            self.assertFalse(bad_reply["ok"])
            self.assertEqual(bad_reply["code"], "ingest_error")
            self.assertTrue(bad_reply["error"])

            encrypted = tmp_path / "locked.pdf"
            _write_encrypted_pdf(encrypted)
            enc_reply = rma_actions.dispatch_action(
                "check", {"path": str(encrypted)}, settings_path=settings_file
            )
            self.assertFalse(enc_reply["ok"])
            self.assertEqual(enc_reply["code"], "ingest_error")

            missing_reply = rma_actions.dispatch_action(
                "check",
                {"path": str(tmp_path / "does_not_exist.pdf")},
                settings_path=settings_file,
            )
            self.assertFalse(missing_reply["ok"])
            self.assertEqual(missing_reply["code"], "not_found")

    def test_check_with_corrupt_settings_surfaces_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            _write_utf8(settings_file, "{broken json")
            reply = rma_actions.dispatch_action(
                "check", {"path": str(_CLEAN_PDF)}, settings_path=settings_file
            )
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertIsInstance(data["settings_warning"], str)

    def test_diff_cross_format_docx_vs_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            reply = rma_actions.dispatch_action(
                "diff",
                {"before": str(_DRAFT_DOCX), "after": str(_CLEAN_PDF)},
                settings_path=settings_file,
            )
            self.assertEqual(reply["schema"], 1)
            self.assertTrue(reply["ok"])
            data = reply["data"]
            assert isinstance(data, dict)
            diff = data["diff"]
            assert isinstance(diff, dict)
            self.assertEqual(diff["before_format"], "docx")
            self.assertEqual(diff["after_format"], "pdf")
            self.assertIn("movements", diff)
            self.assertIn("format_only", diff)

    def test_export_check_and_diff_all_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"
            for fmt in ("markdown", "json", "text"):
                out_check = tmp_path / f"check.{fmt}"
                reply = rma_actions.dispatch_action(
                    "export",
                    {
                        "mode": "check",
                        "format": fmt,
                        "output": str(out_check),
                        "path": str(_CLEAN_PDF),
                    },
                    settings_path=settings_file,
                )
                self.assertTrue(reply["ok"], reply)
                self.assertTrue(out_check.is_file())
                self.assertGreater(out_check.stat().st_size, 0)

                out_diff = tmp_path / f"diff.{fmt}"
                diff_reply = rma_actions.dispatch_action(
                    "export",
                    {
                        "mode": "diff",
                        "format": fmt,
                        "output": str(out_diff),
                        "before": str(_DRAFT_DOCX),
                        "after": str(_MESSY_PDF),
                    },
                    settings_path=settings_file,
                )
                self.assertTrue(diff_reply["ok"], diff_reply)
                self.assertTrue(out_diff.is_file())

    def test_export_without_output_stages_private_temp_file(self) -> None:
        expected_suffixes = {"markdown": ".md", "json": ".json", "text": ".txt"}
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            for fmt, suffix in expected_suffixes.items():
                reply = rma_actions.dispatch_action(
                    "export",
                    {"mode": "check", "format": fmt, "path": str(_CLEAN_PDF)},
                    settings_path=settings_file,
                )
                self.assertTrue(reply["ok"], reply)
                data = reply["data"]
                assert isinstance(data, dict)
                staged = Path(str(data["output"]))
                try:
                    self.assertTrue(staged.is_file())
                    self.assertEqual(staged.suffix, suffix)
                    self.assertGreater(staged.stat().st_size, 0)
                finally:
                    staged.unlink(missing_ok=True)
                    staged.parent.rmdir()

    def test_strip_metadata_stages_cleaned_copy_and_handles_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            settings_file = tmp_path / "settings.json"
            dirty_pdf = tmp_path / "dirty_resume.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer.add_metadata({"/Author": "Alex Rivera", "/Title": "Draft"})
            with dirty_pdf.open("wb") as handle:
                writer.write(handle)

            reply = rma_actions.dispatch_action(
                "strip-metadata",
                {"path": str(dirty_pdf)},
                settings_path=settings_file,
            )
            self.assertEqual(reply["schema"], 1)
            self.assertTrue(reply["ok"], reply)
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertEqual(data["suggested_name"], "dirty_resume_clean.pdf")
            self.assertIn("Author", data["stripped_fields"])
            staged = Path(str(data["output"]))
            try:
                self.assertTrue(staged.is_file())
                self.assertEqual(staged.name, "dirty_resume_clean.pdf")
            finally:
                staged.unlink(missing_ok=True)
                staged.parent.rmdir()

            txt = tmp_path / "plain.txt"
            _write_utf8(txt, "Alex Rivera")
            bad = rma_actions.dispatch_action(
                "strip-metadata",
                {"path": str(txt)},
                settings_path=settings_file,
            )
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["code"], "strip_error")

    def test_load_sample_runs_bundled_messy_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            reply = rma_actions.dispatch_action(
                "load-sample", {}, settings_path=settings_file
            )
            self.assertEqual(reply["schema"], 1)
            self.assertTrue(reply["ok"], reply)
            data = reply["data"]
            assert isinstance(data, dict)
            self.assertEqual(data["display_name"], "messy_two_column.pdf")
            self.assertTrue(Path(str(data["path"])).is_file())
            self.assertIsNone(data["settings_warning"])
            report = data["report"]
            assert isinstance(report, dict)
            self.assertEqual(report["source_format"], "pdf")
            self.assertIsNotNone(report["page1_overlay"])


class BridgeCliTest(unittest.TestCase):
    """Tests for resumexray_app.py CLI argument and request-file handling."""

    def test_cli_selfcheck_prints_valid_json_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "req.json"
            _write_utf8(req, "{}")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = resumexray_app.main(
                    ["--action", "selfcheck", "--request", str(req)]
                )
            self.assertEqual(code, 0)
            reply = json.loads(buf.getvalue())
            self.assertEqual(reply["schema"], 1)
            self.assertTrue(reply["ok"])

    def test_cli_refuses_oversize_invalid_symlink_non_regular_and_missing(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            big = tmp_path / "big.json"
            big.write_bytes(b" " * (resumexray_app.MAX_REQUEST_BYTES + 10))
            for candidate in (big, tmp_path / "missing.json"):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = resumexray_app.main(
                        ["--action", "selfcheck", "--request", str(candidate)]
                    )
                self.assertEqual(code, 0)
                reply = json.loads(buf.getvalue())
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["code"], "bad_request")

            for body in ("[1, 2, 3]", "{not-json"):
                bad = tmp_path / "bad.json"
                _write_utf8(bad, body)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    resumexray_app.main(
                        ["--action", "selfcheck", "--request", str(bad)]
                    )
                self.assertEqual(json.loads(buf.getvalue())["code"], "bad_request")

            target = tmp_path / "req.json"
            _write_utf8(target, "{}")
            buf_sym = io.StringIO()
            with (
                mock.patch.object(Path, "is_symlink", return_value=True),
                redirect_stdout(buf_sym),
            ):
                resumexray_app.main(["--action", "selfcheck", "--request", str(target)])
            self.assertEqual(json.loads(buf_sym.getvalue())["code"], "bad_request")

            fake_stat = mock.Mock(st_mode=0o040755)
            buf_dir = io.StringIO()
            with (
                mock.patch("os.fstat", return_value=fake_stat),
                redirect_stdout(buf_dir),
            ):
                resumexray_app.main(["--action", "selfcheck", "--request", str(target)])
            self.assertEqual(json.loads(buf_dir.getvalue())["code"], "bad_request")

            big_valid = tmp_path / "big_valid.json"
            _write_utf8(big_valid, " " * 20_000 + "{}")
            buf_ok = io.StringIO()
            with redirect_stdout(buf_ok):
                resumexray_app.main(
                    ["--action", "selfcheck", "--request", str(big_valid)]
                )
            self.assertTrue(json.loads(buf_ok.getvalue())["ok"])

    def test_load_sample_named_and_compare_variants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            clean_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "clean_single.pdf"},
                settings_path=settings_path,
            )
            self.assertTrue(clean_reply["ok"])
            clean_data = clean_reply["data"]
            assert isinstance(clean_data, dict)
            self.assertEqual(clean_data["display_name"], "clean_single.pdf")

            diff_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "compare_docx_vs_pdf"},
                settings_path=settings_path,
            )
            self.assertTrue(diff_reply["ok"])
            diff_data = diff_reply["data"]
            assert isinstance(diff_data, dict)
            self.assertEqual(diff_data["mode"], "diff")
            self.assertIn("draft_resume.docx", str(diff_data["before_path"]))
            self.assertIn("clean_single.pdf", str(diff_data["after_path"]))
            self.assertIn("diff", diff_data)

            bad_reply = rma_actions.dispatch_action(
                "load-sample",
                {"sample": "../etc/passwd"},
                settings_path=settings_path,
            )
            self.assertFalse(bad_reply["ok"])
            self.assertEqual(bad_reply["code"], "bad_request")


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    """Include the grouped edge-case suite under sibling ``tests/``."""
    standard_tests.addTests(
        loader.discover(str(_HERE / "tests"), pattern=pattern or "test_*.py")
    )
    return standard_tests


if __name__ == "__main__":  # pragma: no cover - direct test execution
    unittest.main()
