"""Regression tests for backend metadata stripping, ingest limits, and PDF/DOCX parsing invariants."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import docx
from docx.oxml import parse_xml
from pdfminer.pdftypes import PDFObjRef

from src import (
    rm_ats_pipeline,
    rm_ingest,
    rm_pdf_limits,
    rm_seams,
    rm_seams_docx,
    rm_seams_metadata,
    rm_seams_pdf_forms,
    rm_strip_metadata,
)

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_CUSTOM_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"'
    b' xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    b'<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="SecretTag">'
    b"<vt:lpwstr>InternalOnly</vt:lpwstr></property></Properties>"
)


class TestBackendHardening(unittest.TestCase):
    """Pins DOCX metadata stripping, zip/read bounds, AlternateContent fallback, and PDF caps."""

    def test_strip_docx_custom_empties_removed_rel_blob_dedups_and_casefolds(
        self,
    ) -> None:
        # Removed-rel custom parts must have their _blob emptied even if still
        # reachable via iter_parts(), duplicate rels must not double-record,
        # and part-name matching must be case-insensitive.
        part = SimpleNamespace(partname="/docProps/CUSTOM.XML", _blob=_CUSTOM_XML)
        part.blob = part._blob  # type: ignore[attr-defined]
        rel_a = SimpleNamespace(
            is_external=False,
            reltype=rm_strip_metadata._CUSTOM_PROPERTIES_RELTYPE,
            target_part=part,
        )
        rel_b = SimpleNamespace(
            is_external=False,
            reltype="http://example.invalid/other",
            target_part=part,
        )
        orphan = SimpleNamespace(partname="/docProps/Custom.xml", _blob=_CUSTOM_XML)
        orphan.blob = orphan._blob  # type: ignore[attr-defined]
        rels = {"rId1": rel_a, "rId2": rel_b}
        package = SimpleNamespace(
            rels=rels,
            iter_parts=lambda: [part, orphan],
        )
        fake_doc = SimpleNamespace(part=SimpleNamespace(package=package))
        stripped: set[str] = set()

        with mock.patch.object(
            rm_strip_metadata,
            "_record_custom_part",
            wraps=rm_strip_metadata._record_custom_part,
        ) as record_spy:
            rm_strip_metadata._strip_docx_custom(fake_doc, stripped)  # type: ignore[arg-type]

        self.assertEqual(rels, {})
        self.assertEqual(record_spy.call_count, 2)
        self.assertEqual(stripped, {"SecretTag"})
        self.assertEqual(part._blob, rm_strip_metadata._EMPTY_CUSTOM_XML)
        self.assertEqual(orphan._blob, rm_strip_metadata._EMPTY_CUSTOM_XML)

    def test_strip_docx_app_and_find_package_part_casefold_fallback_partnames(
        self,
    ) -> None:
        # OPC fallback part-name matching must be case-insensitive in both
        # _strip_docx_app and _find_package_part.
        app_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            b"<Company>Acme Corp</Company></Properties>"
        )
        rel_part = SimpleNamespace(partname="/docProps/APP.XML", _blob=app_xml)
        rel_part.blob = rel_part._blob  # type: ignore[attr-defined]
        orphan_part = SimpleNamespace(partname="/DOCPROPS/app.xml", _blob=app_xml)
        orphan_part.blob = orphan_part._blob  # type: ignore[attr-defined]
        other_rel = SimpleNamespace(
            is_external=False,
            reltype="http://example.invalid/other",
            target_part=rel_part,
        )
        package = SimpleNamespace(
            rels={"rId1": other_rel},
            iter_parts=lambda: [rel_part, orphan_part],
        )
        fake_doc = SimpleNamespace(part=SimpleNamespace(package=package))

        found = rm_seams_metadata._find_package_part(
            fake_doc,  # type: ignore[arg-type]
            "http://example.invalid/missing",
            "/docProps/app.xml",
        )
        self.assertEqual(found, app_xml)

        stripped: set[str] = set()
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)  # type: ignore[arg-type]
        self.assertEqual(stripped, {"Company"})
        self.assertNotIn(b"Acme Corp", rel_part._blob)
        self.assertNotIn(b"Acme Corp", orphan_part._blob)

    def test_read_docx_metadata_uses_open_guarded_zip(self) -> None:
        # read_docx_metadata must enforce zip-bomb limits via open_guarded_zip.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bomb.docx"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("word/document.xml", b"A" * 50_000)
            with (
                mock.patch.object(rm_ingest, "MAX_ZIP_BYTES", 1024),
                self.assertRaises(rm_ingest.IngestError),
            ):
                rm_seams_metadata.read_docx_metadata(path)

    def test_pdf_pipeline_snapshot_bounds_read_after_fstat(self) -> None:
        # handle.read() in build_ats_report must be bounded to
        # DEFAULT_LIMITS.max_bytes + 1 and raise PdfLimitExceeded if exceeded.
        small_limits = rm_pdf_limits.PdfLimits(max_bytes=16)
        read_sizes: list[int | None] = []

        class _BoundedStream(io.BytesIO):
            def read(self, size: int | None = -1) -> bytes:
                read_sizes.append(size)
                return super().read(size)

        growing_stream = _BoundedStream(b"%PDF-1.4\n" + b"X" * 100)
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "growing.pdf"
            pdf_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
            with (
                mock.patch.object(rm_ats_pipeline, "DEFAULT_LIMITS", small_limits),
                mock.patch.object(
                    rm_ats_pipeline, "open_guarded_pdf", return_value=growing_stream
                ),
                self.assertRaises(rm_pdf_limits.PdfLimitExceeded),
            ):
                rm_ats_pipeline.build_ats_report(pdf_path)
        self.assertEqual(read_sizes, [small_limits.max_bytes + 1])

    def test_docx_text_boxes_top_level_alternate_content_fallback_if_empty(
        self,
    ) -> None:
        # Top-level mc:AlternateContent in _text_boxes falls back to
        # mc:Fallback when mc:Choice yields no text boxes, skips Fallback when
        # Choice yields a box, and handles Fallback-only / Choice-only cleanly.
        doc = docx.Document()
        body = doc.element.body
        body.append(
            parse_xml(
                f'<mc:AlternateContent xmlns:mc="{_MC_NS}" xmlns:w="{_W_NS}">'
                "<mc:Choice><w:p><w:r><w:t>plain choice</w:t></w:r></w:p></mc:Choice>"
                "<mc:Fallback><w:p><w:txbxContent>"
                "<w:p><w:r><w:t>from fallback</w:t></w:r></w:p>"
                "</w:txbxContent></w:p></mc:Fallback>"
                "</mc:AlternateContent>"
            )
        )
        body.append(
            parse_xml(
                f'<mc:AlternateContent xmlns:mc="{_MC_NS}" xmlns:w="{_W_NS}">'
                "<mc:Choice><w:p><w:txbxContent>"
                "<w:p><w:r><w:t>from choice</w:t></w:r></w:p>"
                "</w:txbxContent></w:p></mc:Choice>"
                "<mc:Fallback><w:p><w:txbxContent>"
                "<w:p><w:r><w:t>ignored fallback</w:t></w:r></w:p>"
                "</w:txbxContent></w:p></mc:Fallback>"
                "</mc:AlternateContent>"
            )
        )
        body.append(
            parse_xml(
                f'<mc:AlternateContent xmlns:mc="{_MC_NS}" xmlns:w="{_W_NS}">'
                "<mc:Fallback><w:p><w:txbxContent>"
                "<w:p><w:r><w:t>fallback only</w:t></w:r></w:p>"
                "</w:txbxContent></w:p></mc:Fallback>"
                "</mc:AlternateContent>"
            )
        )
        body.append(
            parse_xml(
                f'<mc:AlternateContent xmlns:mc="{_MC_NS}" xmlns:w="{_W_NS}">'
                "<mc:Choice><w:p><w:r><w:t>choice only</w:t></w:r></w:p></mc:Choice>"
                "</mc:AlternateContent>"
            )
        )
        boxes = rm_seams_docx._text_boxes(body)
        texts = [
            "".join(t.text or "" for t in box.findall(f".//{{{_W_NS}}}t"))
            for box in boxes
        ]
        self.assertEqual(texts, ["from fallback", "from choice", "fallback only"])

    def test_build_page_enforces_annots_cap_and_deadline(self) -> None:
        # _build_page must cap annotation count and check ParseBudget deadline.
        fake_layout = mock.Mock(width=612.0, height=792.0, _objs=[])
        annots: list[dict[str, object]] = [{} for _ in range(5)]
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_seams._build_page(fake_layout, annots, max_annots=3)

        expired = rm_pdf_limits.ParseBudget(
            Path("mem.pdf"), rm_pdf_limits.PdfLimits(timeout_s=0.0)
        )
        with self.assertRaisesRegex(
            rm_pdf_limits.PdfLimitExceeded, "while reading page annotations"
        ):
            rm_seams._build_page(fake_layout, [{}], budget=expired)

    def test_resolve_tracking_objids_enforces_max_hops(self) -> None:
        # _resolve_tracking_objids must cap non-cyclic indirect hop chains.
        refs = [mock.create_autospec(PDFObjRef, instance=True) for _ in range(5)]
        for idx, ref in enumerate(refs):
            ref.objid = idx + 1
            ref.resolve.return_value = refs[idx + 1] if idx + 1 < len(refs) else {}
        with self.assertRaisesRegex(rm_pdf_limits.PdfLimitExceeded, "exceeded 3 hops"):
            rm_seams_pdf_forms._resolve_tracking_objids(refs[0], set(), max_hops=3)


if __name__ == "__main__":  # pragma: no cover - direct test run
    unittest.main()
