"""Tests for one-click document metadata stripping (`rm_strip_metadata`)."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import docx
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)

from src import (
    rm_ats_metadata,
    rm_pdf_limits,
    rm_seams_metadata,
    rm_seams_structure,
    rm_strip_metadata,
)


def _write_pdf_with_metadata(
    path: Path,
    *,
    include_xmp: bool = True,
    include_tags: bool = False,
    include_page_meta: bool = False,
    include_annot_meta: bool = False,
) -> None:
    """Create a minimal PDF carrying Info, optional XMP, tags, page meta, and annots."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    writer.add_metadata(
        {
            "/Author": "Alex Rivera",
            "/Title": "Draft Resume",
            "/Creator": "Example Suite",
        }
    )
    if include_xmp:
        xmp = DecodedStreamObject()
        xmp[NameObject("/Type")] = NameObject("/Metadata")
        xmp[NameObject("/Subtype")] = NameObject("/XML")
        xmp.set_data(
            b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            b'<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/">'
            b"<dc:creator><rdf:Seq><rdf:li>Alex Rivera</rdf:li></rdf:Seq></dc:creator>"
            b'</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
        )
        writer.root_object[NameObject("/Metadata")] = writer._add_object(xmp)
    if include_tags:
        mark_info = DictionaryObject({NameObject("/Marked"): BooleanObject(True)})
        struct_root = DictionaryObject(
            {NameObject("/Type"): NameObject("/StructTreeRoot")}
        )
        writer.root_object[NameObject("/MarkInfo")] = writer._add_object(mark_info)
        writer.root_object[NameObject("/StructTreeRoot")] = writer._add_object(
            struct_root
        )
        writer.root_object[NameObject("/Lang")] = TextStringObject("en-US")
    if include_page_meta:
        page_xmp = DecodedStreamObject()
        page_xmp.set_data(b"<x/>")
        page[NameObject("/Metadata")] = writer._add_object(page_xmp)
    if include_annot_meta:
        annot = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Text"),
                NameObject("/T"): TextStringObject("Reviewer Name"),
                NameObject("/M"): TextStringObject("D:20260101000000Z"),
            }
        )
        page[NameObject("/Annots")] = ArrayObject([writer._add_object(annot)])
    with path.open("wb") as handle:
        writer.write(handle)


def _write_docx_with_metadata(path: Path, *, include_custom: bool = False) -> None:
    """Create a minimal DOCX carrying populated core, app, and optional custom properties."""
    document = docx.Document()
    document.add_paragraph("Alex Rivera")
    props = document.core_properties
    props.author = "Alex Rivera"
    props.last_modified_by = "Alex Rivera"
    props.title = "Resume Draft"
    props.subject = "Application"
    props.comments = "Internal notes"
    props.category = "Career"
    props.keywords = "python, ats"
    props.identifier = "doc-001"
    props.version = "2"
    props.content_status = "Draft"
    props.language = "en-US"
    document.save(str(path))
    if include_custom:
        _inject_custom_xml(path)


def _inject_custom_xml(docx_path: Path) -> None:
    """Add `docProps/custom.xml` and its package relationship to an existing DOCX."""
    custom_xml = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"'
        b' xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        b'<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="ClientSecret">'
        b"<vt:lpwstr>Acme Internal</vt:lpwstr></property></Properties>"
    )
    rel_entry = (
        '<Relationship Id="rId99" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" '
        'Target="docProps/custom.xml"/>'
    )
    content_type = (
        '<Override PartName="/docProps/custom.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>'
    )
    raw_entries: dict[str, bytes] = {}
    with zipfile.ZipFile(docx_path, "r") as zin:
        for info in zin.infolist():
            raw_entries[info.filename] = zin.read(info.filename)
    rels_text = (
        raw_entries["_rels/.rels"]
        .decode("utf-8")
        .replace("</Relationships>", f"{rel_entry}</Relationships>")
    )
    ct_text = (
        raw_entries["[Content_Types].xml"]
        .decode("utf-8")
        .replace("</Types>", f"{content_type}</Types>")
    )
    raw_entries["_rels/.rels"] = rels_text.encode("utf-8")
    raw_entries["[Content_Types].xml"] = ct_text.encode("utf-8")
    raw_entries["docProps/custom.xml"] = custom_xml
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in raw_entries.items():
            zout.writestr(name, data)


class TestStripDocumentMetadata(unittest.TestCase):
    """PDF, DOCX, structure preservation, limits, format sniffing, and atomic writes."""

    def test_strip_pdf_removes_info_xmp_page_meta_and_annot_meta_preserving_tags(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dirty.pdf"
            dst = Path(tmp) / "out" / "dirty_clean.pdf"
            _write_pdf_with_metadata(
                src,
                include_xmp=True,
                include_tags=True,
                include_page_meta=True,
                include_annot_meta=True,
            )

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            for expected in (
                "Author",
                "Title",
                "Creator",
                "XMP",
                "PageMetadata",
                "AnnotationAuthor",
                "AnnotationModDate",
            ):
                self.assertIn(expected, stripped)
            self.assertEqual(stripped, sorted(stripped))
            self.assertTrue(dst.is_file())
            if sys.platform != "win32":  # pragma: no cover - POSIX permission check
                self.assertEqual(stat.S_IMODE(os.stat(dst).st_mode), 0o600)

            after = rm_seams_metadata.read_pdf_metadata(dst)
            self.assertEqual(after["info"], [])
            self.assertEqual(after["xmp"], [])

            structure = rm_seams_structure.read_pdf_structure(dst)
            self.assertTrue(structure["struct_tree_root"])
            self.assertTrue(structure["marked"])

            reloaded = PdfReader(str(dst))
            self.assertNotIn("/Metadata", reloaded.pages[0])
            annots = reloaded.pages[0]["/Annots"].get_object()
            assert isinstance(annots, ArrayObject)
            annot = annots[0].get_object()
            assert isinstance(annot, DictionaryObject)
            self.assertNotIn("/T", annot)
            self.assertNotIn("/M", annot)

    def test_strip_pdf_without_metadata_returns_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "clean.pdf"
            dst = Path(tmp) / "clean_out.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer._info = None
            with src.open("wb") as handle:
                writer.write(handle)

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            self.assertEqual(stripped, [])
            self.assertTrue(dst.is_file())

    def test_strip_pdf_skips_blank_metadata_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "blank_val.pdf"
            dst = Path(tmp) / "blank_val_clean.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer.add_metadata({"/Author": "   ", "/Title": "Real Title"})
            with src.open("wb") as handle:
                writer.write(handle)

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            self.assertIn("Title", stripped)
            self.assertNotIn("Author", stripped)

    def test_strip_pdf_enforces_size_and_page_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "two_pages.pdf"
            dst = Path(tmp) / "out.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer.add_blank_page(width=612, height=792)
            with src.open("wb") as handle:
                writer.write(handle)

            tiny_size = rm_pdf_limits.PdfLimits(
                max_bytes=10, max_pages=50, timeout_s=30.0
            )
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_strip_metadata.strip_document_metadata(src, dst, limits=tiny_size)

            one_page = rm_pdf_limits.PdfLimits(
                max_bytes=1_000_000, max_pages=1, timeout_s=30.0
            )
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_strip_metadata.strip_document_metadata(src, dst, limits=one_page)

    def test_extension_mismatch_dispatches_by_magic_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # A real PDF renamed with a .txt extension is still stripped as PDF.
            disguised_pdf = Path(tmp) / "resume.txt"
            dst = Path(tmp) / "clean.pdf"
            _write_pdf_with_metadata(disguised_pdf, include_xmp=False)
            stripped = rm_strip_metadata.strip_document_metadata(disguised_pdf, dst)
            self.assertIn("Author", stripped)

            # A real DOCX renamed with a .pdf extension is still stripped as DOCX.
            disguised_docx = Path(tmp) / "resume.pdf"
            _write_docx_with_metadata(disguised_docx)
            dst_docx = Path(tmp) / "clean.docx"
            stripped_docx = rm_strip_metadata.strip_document_metadata(
                disguised_docx, dst_docx
            )
            self.assertIn("author", stripped_docx)

    def test_strip_docx_clears_core_app_and_custom_metadata_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dirty.docx"
            dst = Path(tmp) / "dirty_clean.docx"
            _write_docx_with_metadata(src, include_custom=True)

            before = rm_seams_metadata.read_docx_metadata(src)
            self.assertTrue(before["core"])
            self.assertTrue(before["app"])

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            for expected in (
                "author",
                "comments",
                "created",
                "language",
                "last_modified_by",
                "modified",
                "revision",
                "title",
                "Application",
                "ClientSecret",
            ):
                self.assertIn(expected, stripped)
            self.assertTrue(dst.is_file())

            after = rm_seams_metadata.read_docx_metadata(dst)
            self.assertEqual(
                rm_ats_metadata.document_metadata_from_docx(after).fields, ()
            )
            self.assertEqual(after["app"], [])

            reloaded = docx.Document(str(dst))
            self.assertEqual(reloaded.paragraphs[0].text, "Alex Rivera")

    def test_unsupported_missing_encrypted_and_corrupt_raise_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dst = tmp_path / "out.pdf"

            txt = tmp_path / "resume.txt"
            txt.write_bytes(b"plain text")
            with self.assertRaisesRegex(ValueError, "Unsupported format"):
                rm_strip_metadata.strip_document_metadata(txt, dst)

            with self.assertRaisesRegex(ValueError, "not found"):
                rm_strip_metadata.strip_document_metadata(tmp_path / "nope.pdf", dst)

            locked = tmp_path / "locked.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            writer.encrypt(user_password="pw", owner_password="owner")
            with locked.open("wb") as handle:
                writer.write(handle)
            with self.assertRaisesRegex(ValueError, "encrypted"):
                rm_strip_metadata.strip_document_metadata(locked, dst)

            corrupt_pdf = tmp_path / "broken.pdf"
            corrupt_pdf.write_bytes(b"%PDF-1.4\x00broken")
            with self.assertRaisesRegex(ValueError, "Could not read PDF"):
                rm_strip_metadata.strip_document_metadata(corrupt_pdf, dst)

            # A valid ZIP header with corrupt DOCX content triggers the DOCX error path.
            corrupt_docx = tmp_path / "broken.docx"
            with zipfile.ZipFile(corrupt_docx, "w") as zf:
                zf.writestr("word/document.xml", b"<broken")
            with self.assertRaisesRegex(ValueError, "Could not read DOCX"):
                rm_strip_metadata.strip_document_metadata(corrupt_docx, dst)

    def test_atomic_write_cleans_up_staging_file_on_replace_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src.pdf"
            dst = tmp_path / "dst.pdf"
            _write_pdf_with_metadata(src, include_xmp=False)

            with (
                mock.patch("os.replace", side_effect=OSError("boom")),
                self.assertRaises(OSError),
            ):
                rm_strip_metadata.strip_document_metadata(src, dst)
            leftovers = [p for p in tmp_path.iterdir() if p.suffix == ".partial"]
            self.assertEqual(leftovers, [])

    def test_strip_docx_clears_unlinked_app_and_custom_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "unlinked.docx"
            dst = Path(tmp) / "unlinked_clean.docx"
            _write_docx_with_metadata(src, include_custom=True)
            # Move app.xml and custom.xml relationships from package _rels/.rels
            # to word/_rels/document.xml.rels so they remain reachable via
            # iter_parts() without appearing in package.rels.
            raw_entries: dict[str, bytes] = {}
            with zipfile.ZipFile(src, "r") as zin:
                for info in zin.infolist():
                    raw_entries[info.filename] = zin.read(info.filename)
            pkg_rels = raw_entries["_rels/.rels"].decode("utf-8")
            # Strip app.xml and custom.xml rels from package rels.
            import re

            pkg_rels = re.sub(
                r'<Relationship[^>]*docProps/(?:app|custom)\.xml"[^>]*/>', "", pkg_rels
            )
            raw_entries["_rels/.rels"] = pkg_rels.encode("utf-8")
            doc_rels_key = "word/_rels/document.xml.rels"
            doc_rels = raw_entries[doc_rels_key].decode("utf-8")
            extra = (
                '<Relationship Id="rId901" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
                'Target="../docProps/app.xml"/>'
                '<Relationship Id="rId902" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" '
                'Target="../docProps/custom.xml"/>'
            )
            raw_entries[doc_rels_key] = doc_rels.replace(
                "</Relationships>", f"{extra}</Relationships>"
            ).encode("utf-8")
            with zipfile.ZipFile(src, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for name, data in raw_entries.items():
                    zout.writestr(name, data)

            stripped = rm_strip_metadata.strip_document_metadata(src, dst)
            self.assertIn("Application", stripped)
            self.assertIn("ClientSecret", stripped)
            after = rm_seams_metadata.read_docx_metadata(dst)
            self.assertEqual(after["app"], [])

    def test_strip_pdf_annot_cycle_and_node_cap(self) -> None:
        from pypdf.generic import IndirectObject

        class _FakeIndirect(IndirectObject):
            def __init__(self, idnum: int, target: object) -> None:
                super().__init__(idnum, 0, None)  # type: ignore[arg-type]
                self._target = target

            def get_object(self) -> object:  # type: ignore[override]
                return self._target

        ref_a = _FakeIndirect(1, None)
        ref_b = _FakeIndirect(2, ref_a)
        ref_a._target = ref_b
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_strip_metadata._safe_pypdf_resolve(ref_a)

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "annots.pdf"
            dst = Path(tmp) / "annots_clean.pdf"
            _write_pdf_with_metadata(src, include_annot_meta=True)
            with (
                mock.patch.object(rm_strip_metadata, "_MAX_ANNOT_NODES", 0),
                self.assertRaises(rm_pdf_limits.PdfLimitExceeded),
            ):
                rm_strip_metadata.strip_document_metadata(src, dst)


if __name__ == "__main__":
    unittest.main()
