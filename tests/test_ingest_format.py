"""`rm_ingest_format` -- which capability class a file's bytes belong to.

Magic bytes first, extension as the fallback, and it never raises. Reached
through `rm_ingest.detect_format`, the re-export every caller uses, so the
split that gave the subject its own module is invisible here -- which is the
point of the re-export.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import rm_ingest

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestDetectFormat(unittest.TestCase):
    """Magic bytes first, extension as the fallback -- and it never raises."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_pdf_by_magic_bytes_regardless_of_extension(self) -> None:
        path = self.tmp / "resume.dat"
        path.write_bytes(b"%PDF-1.7\n...")
        self.assertEqual(rm_ingest.detect_format(path), "pdf")

    def test_docx_by_zip_magic_bytes(self) -> None:
        path = self.tmp / "resume.dat"
        path.write_bytes(b"PK\x03\x04junk")
        self.assertEqual(rm_ingest.detect_format(path), "docx")

    def test_empty_zip_magic_bytes_are_also_docx(self) -> None:
        path = self.tmp / "empty.dat"
        path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
        self.assertEqual(rm_ingest.detect_format(path), "docx")

    def test_html_by_doctype_sniff_beats_a_misleading_extension(self) -> None:
        path = self.tmp / "posting.pdf"  # wrong extension on purpose
        path.write_bytes(b"<!DOCTYPE html><html><body>Job</body></html>")
        self.assertEqual(rm_ingest.detect_format(path), "html")

    def test_html_by_bare_html_tag_sniff(self) -> None:
        path = self.tmp / "fragment.saved"
        path.write_bytes(b"<html><body>Job</body></html>")
        self.assertEqual(rm_ingest.detect_format(path), "html")

    def test_html_sniff_tolerates_a_leading_utf8_bom_and_whitespace(self) -> None:
        path = self.tmp / "fragment2.saved"
        path.write_bytes(b"\xef\xbb\xbf  \n<html><body>Job</body></html>")
        self.assertEqual(rm_ingest.detect_format(path), "html")

    def test_html_falls_back_to_extension_when_content_has_no_marker(self) -> None:
        path = self.tmp / "fragment.html"
        path.write_bytes(b"<body>Job posting text, saved as a body-only snippet</body>")
        self.assertEqual(rm_ingest.detect_format(path), "html")

    def test_htm_extension_is_also_html(self) -> None:
        path = self.tmp / "fragment.htm"
        path.write_bytes(b"just text, no markers")
        self.assertEqual(rm_ingest.detect_format(path), "html")

    def test_pdf_extension_wins_when_content_has_no_marker(self) -> None:
        path = self.tmp / "weird.pdf"
        path.write_bytes(b"not really pdf bytes")
        self.assertEqual(rm_ingest.detect_format(path), "pdf")

    def test_docx_extension_wins_when_content_has_no_marker(self) -> None:
        path = self.tmp / "weird.docx"
        path.write_bytes(b"not really a zip")
        self.assertEqual(rm_ingest.detect_format(path), "docx")

    def test_plain_text_is_the_default(self) -> None:
        path = self.tmp / "notes.md"
        path.write_bytes(b"# Just markdown\n")
        self.assertEqual(rm_ingest.detect_format(path), "text")

    def test_missing_file_falls_back_to_extension_rather_than_raising(self) -> None:
        # detect_format itself never raises (that is `ingest`'s contract, not
        # this function's) -- a missing/unreadable path just cannot be sniffed.
        self.assertEqual(rm_ingest.detect_format(self.tmp / "missing.pdf"), "pdf")
