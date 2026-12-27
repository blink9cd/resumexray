"""Security regression tests for ReDoS, DOCX DTD/size guards, non-regular files, and cyclic PDF refs."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from pdfminer.pdftypes import PDFObjRef

from src import rm_ingest, rm_ingest_format, rm_pdf_limits, rm_text_shapes


class _FakeCyclicDoc:
    """Minimal PDFDocument stand-in whose xref table holds a cyclic indirect reference."""

    def __init__(self, objects: dict[int, object]) -> None:
        self._objects = objects

    def getobj(self, objid: int) -> object:
        return self._objects[objid]


class SecurityHardeningTests(unittest.TestCase):
    """Pin defenses against ReDoS, DOCX DTD/size abuse, FIFO hangs, and cyclic PDF refs."""

    def test_email_regex_is_linear_on_long_non_email_run(self) -> None:
        # 25,000 word chars without '@' takes >2s under the unanchored regex,
        # and <5ms once bounded with a negative lookbehind.
        payload = "a" * 25_000
        started = time.monotonic()
        self.assertFalse(rm_text_shapes.has_email(payload))
        self.assertEqual(rm_text_shapes.email_spans(payload), [])
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)

    def test_guard_zip_rejects_doctype_and_entity_in_docx_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "xxe.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr(
                    "word/document.xml",
                    '<?xml version="1.0"?>'
                    '<!DOCTYPE foo [<!ENTITY x "y">]>'
                    "<w:document/>",
                )
            with self.assertRaises(rm_ingest.IngestError) as ctx:
                rm_ingest.guard_zip(docx_path)
            self.assertIn("DOCTYPE", str(ctx.exception))

    def test_guard_zip_ignores_non_dtd_malformed_xml_in_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "broken.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr("word/document.xml", "<w:document><unclosed>")
            # Malformed XML without a DOCTYPE/ENTITY is left for python-docx to reject.
            rm_ingest.guard_zip(docx_path)

    def test_guard_zip_rejects_oversized_compressed_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "huge.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr("word/document.xml", "<w:document/>")
            with (
                patch.object(rm_ingest, "MAX_DOCX_BYTES", 10),
                self.assertRaises(rm_ingest.IngestError) as ctx,
            ):
                rm_ingest.guard_zip(docx_path)
            self.assertIn("cap", str(ctx.exception))

    def test_non_regular_files_do_not_block_and_are_rejected(self) -> None:
        if not hasattr(os, "mkfifo"):  # pragma: no cover - POSIX only
            self.skipTest("mkfifo not available on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            fifo_path = Path(tmp) / "resume.pdf"
            os.mkfifo(fifo_path)
            # detect_format falls back to extension without blocking on a FIFO.
            self.assertEqual(rm_ingest_format.detect_format(fifo_path), "pdf")
            # guard_zip and guard_pdf_size both refuse non-regular files immediately.
            with self.assertRaises(rm_ingest.IngestError):
                rm_ingest.guard_zip(fifo_path)
            with self.assertRaises(OSError):
                rm_pdf_limits.guard_pdf_size(fifo_path, rm_pdf_limits.DEFAULT_LIMITS)

    def test_safe_resolve1_breaks_cyclic_pdf_obj_ref(self) -> None:
        objects: dict[int, object] = {}
        doc = _FakeCyclicDoc(objects)
        ref_a = PDFObjRef(doc, 1)  # type: ignore[arg-type]
        ref_b = PDFObjRef(doc, 2)  # type: ignore[arg-type]
        objects[1] = ref_b
        objects[2] = ref_a
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_pdf_limits.safe_resolve1(ref_a)

    def test_safe_resolve1_resolves_acyclic_chain_and_plain_value(self) -> None:
        objects: dict[int, object] = {}
        doc = _FakeCyclicDoc(objects)
        ref_inner = PDFObjRef(doc, 2)  # type: ignore[arg-type]
        ref_outer = PDFObjRef(doc, 1)  # type: ignore[arg-type]
        objects[1] = ref_inner
        objects[2] = 42
        self.assertEqual(rm_pdf_limits.safe_resolve1(ref_outer), 42)
        self.assertEqual(rm_pdf_limits.safe_resolve1("plain"), "plain")


if __name__ == "__main__":  # pragma: no cover - direct test entry point
    unittest.main()
