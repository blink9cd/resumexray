"""Targeted regression and hardening tests across core modules."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

import docx
from docx.oxml import parse_xml
from pdfminer.pdftypes import PDFStream
from pdfminer.psparser import PSLiteral
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
)

from src import (
    rm_ats_loaders,
    rm_ats_metadata,
    rm_ats_pipeline,
    rm_diff,
    rm_emphasis,
    rm_ingest,
    rm_pdf_limits,
    rm_report_ats_checks,
    rm_seams,
    rm_seams_docx,
    rm_seams_fonts,
    rm_seams_metadata,
    rm_section_aliases,
    rm_strip_metadata,
    rm_text_shapes,
    rm_trap_measures,
)
from src.rm_model import (
    AtsFinding,
    AtsReport,
    Outcome,
    Parsability,
    Severity,
    Typography,
)
from src.rm_seams import PdfPage
from tests.ats_pages import _chars, _page

_SAMPLES = Path(__file__).resolve().parents[1] / "samples"


class TestLoaderAndPipelineHardening(unittest.TestCase):
    """Validation in `rm_ats_loaders` and seam error boundaries in `rm_ats_pipeline`."""

    def test_validate_practice_options_accepts_partial_and_rejects_invalid(
        self,
    ) -> None:
        # Missing sections or missing keys pass cleanly.
        rm_ats_loaders._validate_practice_options({})
        rm_ats_loaders._validate_practice_options({"file_size": {}})

        # Booleans, non-positive integers, and non-finite/non-positive floats fail.
        for bad in (
            {"page_count": {"max_pages": True}},
            {"page_count": {"max_pages": 0}},
            {"page_count": {"max_pages": 1.5}},
            {"file_size": {"warn_mb": False}},
            {"file_size": {"warn_mb": 0.0}},
            {"file_size": {"fail_mb": float("nan")}},
            {"file_size": {"fail_mb": "5"}},
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                rm_ats_loaders._validate_practice_options(bad)

    def test_pipeline_wraps_secondary_pdf_and_metadata_seam_errors(self) -> None:
        pdf = _SAMPLES / "clean_single.pdf"
        with (
            mock.patch.object(
                rm_seams,
                "read_pdf_stream_texts",
                side_effect=rm_pdf_limits.PdfLimitExceeded("limit hit"),
            ),
            self.assertRaises(rm_pdf_limits.PdfLimitExceeded),
        ):
            rm_ats_pipeline.build_ats_report(pdf)

        with (
            mock.patch.object(
                rm_seams,
                "read_pdf_stream_texts",
                side_effect=RuntimeError("boom"),
            ),
            self.assertRaises(rm_ingest.IngestError),
        ):
            rm_ats_pipeline.build_ats_report(pdf)

        with (
            mock.patch.object(
                rm_ats_metadata,
                "compose",
                side_effect=rm_ingest.IngestError("meta ingest"),
            ),
            self.assertRaises(rm_ingest.IngestError),
        ):
            rm_ats_pipeline.build_ats_report("Alex Rivera\nalex@example.com\n")

        with (
            mock.patch.object(
                rm_ats_metadata,
                "compose",
                side_effect=RuntimeError("unexpected meta boom"),
            ),
            self.assertRaises(rm_ingest.IngestError),
        ):
            rm_ats_pipeline.build_ats_report("Alex Rivera\nalex@example.com\n")


class TestZipAndPdfSeamHardening(unittest.TestCase):
    """Streaming zip bomb guard, missing `/P`, bool fill, and bounded XMP streams."""

    def test_guard_zip_streaming_check_catches_spoofed_central_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "fake.docx"
            with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.writestr("a.txt", b"x" * 50)
            with (
                mock.patch.object(rm_ingest, "MAX_ZIP_BYTES", 100),
                mock.patch.object(
                    zipfile.ZipFile,
                    "open",
                    return_value=io.BytesIO(b"x" * 200),
                ),
                self.assertRaises(rm_ingest.IngestError),
            ):
                rm_ingest.guard_zip(zpath)

    def test_read_encryption_handles_missing_or_bool_permissions(self) -> None:
        fake_doc = mock.Mock()
        fake_doc.encryption = (b"id", {})
        enc = rm_seams._read_encryption(fake_doc)
        self.assertTrue(enc["is_encrypted"])
        self.assertFalse(enc["extract_permitted"])
        self.assertFalse(enc["accessibility_extract_permitted"])

        fake_doc.encryption = (b"id", {"P": True})
        enc_bool = rm_seams._read_encryption(fake_doc)
        self.assertFalse(enc_bool["extract_permitted"])

    def test_normalize_fill_and_cap_height_reject_bool_and_nonfinite(self) -> None:
        self.assertIsNone(rm_seams._normalize_fill(True))
        self.assertIsNone(rm_seams._normalize_fill((True, 0.0, 0.0)))
        fake_font = mock.Mock()
        fake_font.descriptor = {"CapHeight": float("inf")}
        fake_font.get_descent.return_value = -0.2
        fake_font.vscale = 0.001
        self.assertIsNone(rm_seams_fonts.font_vertical_metrics(fake_font))

    def test_bounded_stream_bytes_flate_and_other_filters(self) -> None:
        # Valid FlateDecode stream
        payload = b"<x/>"
        flate = PDFStream(
            {"Filter": NameObject("/FlateDecode")}, zlib.compress(payload)
        )
        flate.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertEqual(rm_seams_metadata._bounded_stream_bytes(flate), payload)

        # Corrupt FlateDecode stream
        bad_flate = PDFStream({}, b"not-zlib")
        bad_flate.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(bad_flate))

        # Oversized FlateDecode stream
        big = zlib.compress(b"A" * (rm_seams_metadata.MAX_XMP_BYTES + 100))
        big_flate = PDFStream({}, big)
        big_flate.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(big_flate))

        # Non-Flate filter is refused instead of falling back to unbounded get_data()
        other = PDFStream({}, b"3C782F3E")
        other.get_filters = mock.Mock(return_value=[(PSLiteral("ASCIIHexDecode"), {})])  # type: ignore[method-assign]
        other.get_data = mock.Mock(side_effect=AssertionError("must not call get_data"))  # type: ignore[method-assign]
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(other))


class TestDocxSeamsAndMetadataHardening(unittest.TestCase):
    """Merged cells, SDT content controls, first/even headers, floating images, mc:Fallback."""

    def test_docx_merged_cells_sdt_headers_and_floating_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rich.docx"
            document = docx.Document()
            document.settings.odd_and_even_pages_header_footer = True
            sec1 = document.sections[0]
            sec1.different_first_page_header_footer = True
            sec1.header.paragraphs[0].text = "Primary Header"
            sec1.first_page_header.paragraphs[0].text = "first@example.com"
            htable = sec1.first_page_footer.add_table(
                rows=1, cols=1, width=docx.shared.Inches(2)
            )
            htable.cell(0, 0).text = "555-010-9999"
            sec1.even_page_header.paragraphs[0].text = "Even Header"

            # Second section linked to previous (exercises is_linked_to_previous skip)
            document.add_section()

            # Merged table cells (should only be read once)
            table = document.add_table(rows=1, cols=2)
            merged = table.cell(0, 0).merge(table.cell(0, 1))
            merged.text = "Merged Once"

            # Content control (w:sdt with w:sdtContent, plus empty w:sdt)
            sdt_xml = parse_xml(
                '<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:sdtContent><w:p><w:r><w:t>Inside SDT</w:t></w:r></w:p></w:sdtContent>"
                "</w:sdt>"
            )
            empty_sdt = parse_xml(
                '<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'
            )
            document.element.body.append(sdt_xml)
            document.element.body.append(empty_sdt)

            # Floating image inside mc:AlternateContent (Choice + Fallback), plus
            # a wp:anchor without a:blip, plus an empty mc:AlternateContent.
            drawing_xml = parse_xml(
                '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
                ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
                ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                "<mc:AlternateContent>"
                "<mc:Choice><w:drawing><wp:anchor><a:blip/></wp:anchor></w:drawing></mc:Choice>"
                "<mc:Fallback><w:drawing><wp:anchor><a:blip/></wp:anchor></w:drawing></mc:Fallback>"
                "</mc:AlternateContent>"
                "<mc:AlternateContent/>"
                "<w:drawing><wp:anchor/></w:drawing>"
                "</w:p>"
            )
            document.element.body.append(drawing_xml)
            document.save(str(path))

            parsed = rm_seams_docx.read_docx(path)
            raw_paragraphs = parsed["paragraphs"]
            assert isinstance(raw_paragraphs, list)
            para_texts = [p["text"] for p in raw_paragraphs]
            self.assertEqual(para_texts.count("Merged Once"), 1)
            self.assertIn("Inside SDT", para_texts)
            self.assertEqual(parsed["inline_image_count"], 1)
            hf = str(parsed["header_footer_text"])
            self.assertIn("first@example.com", hf)
            self.assertIn("555-010-9999", hf)
            self.assertIn("Even Header", hf)

    def test_docx_metadata_mc_fallback_skip_part_fallback_and_non_xml_comments(
        self,
    ) -> None:
        # _iter_active_elements skips mc:Fallback when mc:Choice exists, and handles empty mc:AlternateContent
        el = parse_xml(
            '<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            "<mc:AlternateContent>"
            "<mc:Choice><w:ins/></mc:Choice>"
            "<mc:Fallback><w:ins/><w:del/></mc:Fallback>"
            "</mc:AlternateContent>"
            "<mc:AlternateContent/>"
            "</w:body>"
        )
        tags = [
            e.tag.rsplit("}", 1)[-1]
            for e in rm_seams_metadata._iter_active_elements(el)
        ]
        self.assertEqual(tags, ["ins"])

        # _find_package_part falls back to iter_parts() when reltype doesn't match
        fake_part = mock.Mock()
        fake_part.partname = "/docProps/app.xml"
        fake_part.blob = b"<x/>"
        fake_doc = mock.Mock()
        fake_doc.part.package.rels = {}
        fake_doc.part.package.iter_parts.return_value = [fake_part]
        self.assertEqual(
            rm_seams_metadata._find_package_part(
                fake_doc, "other", "/docProps/app.xml"
            ),
            b"<x/>",
        )

        # _comment_count returns None when part is not an XmlPart
        fake_doc.part.part_related_by.return_value = object()
        self.assertIsNone(rm_seams_metadata._comment_count(fake_doc))


class TestStripMetadataEdgeBranches(unittest.TestCase):
    """Edge branches in `rm_strip_metadata` for 100% coverage."""

    def test_strip_pdf_non_list_annots_non_dict_annot_and_clean_annot(self) -> None:
        writer = PdfWriter()
        p1 = writer.add_blank_page(width=612, height=792)
        p1[NameObject("/Annots")] = NumberObject(5)
        p2 = writer.add_blank_page(width=612, height=792)
        clean_annot = DictionaryObject({NameObject("/Subtype"): NameObject("/Link")})
        p2[NameObject("/Annots")] = ArrayObject(
            [NullObject(), writer._add_object(clean_annot)]
        )
        stripped: set[str] = set()
        budget = rm_pdf_limits.ParseBudget(
            Path("test.pdf"), rm_pdf_limits.DEFAULT_LIMITS
        )
        rm_strip_metadata._strip_page_and_annot_metadata(writer, stripped, budget)
        self.assertEqual(stripped, set())

    def test_strip_docx_missing_app_corrupt_app_and_empty_custom(self) -> None:
        document = docx.Document()
        # Clear core with empty element + revision=0
        document.core_properties.author = ""
        stripped: set[str] = set()
        rm_strip_metadata._strip_docx_core(document, stripped)

        # No EXTENDED_PROPERTIES rel -> no-op
        fake_doc = mock.Mock()
        fake_doc.part.package.rels = {}
        fake_doc.part.package.iter_parts.return_value = []
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)

        # Corrupt app.xml -> parse_guarded returns None -> raises ValueError
        bad_part = mock.Mock(blob=b"<broken")
        bad_rel = mock.Mock(
            is_external=False,
            reltype=rm_strip_metadata.RELATIONSHIP_TYPE.EXTENDED_PROPERTIES,
            target_part=bad_part,
        )
        fake_doc.part.package.rels = {"r1": bad_rel}
        with self.assertRaisesRegex(
            ValueError, "docProps/app.xml could not be parsed safely"
        ):
            rm_strip_metadata._strip_docx_app(fake_doc, stripped)

        # app.xml with no reported fields -> changed=False
        empty_app = mock.Mock(
            blob=(
                b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
                b'2006/extended-properties"><Pages>1</Pages></Properties>'
            )
        )
        fake_doc.part.package.rels = {
            "r1": mock.Mock(
                is_external=False,
                reltype=rm_strip_metadata.RELATIONSHIP_TYPE.EXTENDED_PROPERTIES,
                target_part=empty_app,
            )
        }
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)

        # app.xml with TotalTime=0 -> removed without adding to stripped
        zero_time = mock.Mock(
            blob=(
                b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
                b'2006/extended-properties"><TotalTime>0</TotalTime></Properties>'
            )
        )
        fake_doc.part.package.rels = {
            "r1": mock.Mock(
                is_external=False,
                reltype=rm_strip_metadata.RELATIONSHIP_TYPE.EXTENDED_PROPERTIES,
                target_part=zero_time,
            )
        }
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)
        self.assertNotIn("TotalTime", stripped)

        # custom.xml with blank property value -> removed without adding to stripped
        blank_custom = mock.Mock(
            partname="/docProps/custom.xml",
            blob=(
                b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
                b'2006/custom-properties">'
                b'<property name="EmptyProp"><lpwstr>   </lpwstr></property>'
                b"</Properties>"
            ),
        )
        fake_doc.part.package.rels = {
            "r2": mock.Mock(
                is_external=False,
                reltype=rm_strip_metadata._CUSTOM_PROPERTIES_RELTYPE,
                target_part=blank_custom,
            )
        }
        rm_strip_metadata._strip_docx_custom(fake_doc, stripped)
        self.assertNotIn("EmptyProp", stripped)


class TestMiscLowAndNitFixes(unittest.TestCase):
    """URL tech pairs, terminal sanitization, diff union/C++, aliases, emphasis, caps."""

    def test_tech_stack_slash_pairs_are_not_urls(self) -> None:
        self.assertEqual(
            rm_text_shapes.url_spans(
                "Stack: Node.js/Express, Next.js/React, ASP.NET/Core"
            ),
            [],
        )
        self.assertEqual(len(rm_text_shapes.url_spans("Visit https://asp.net/core")), 1)
        self.assertEqual(len(rm_text_shapes.url_spans("See github.com/alice/repo")), 1)

    def test_sanitize_terminal_text_strips_ansi_and_bidi(self) -> None:
        dirty = "\x1b[31mRed\x1b[0m \u202eSpoof\x07\nSafe\tTab"
        self.assertEqual(
            rm_report_ats_checks.sanitize_terminal_text(dirty),
            "Red Spoof\nSafe\tTab",
        )

    def test_section_alias_strips_trailing_colon_and_emphasis_tiebreaks_smaller(
        self,
    ) -> None:
        self.assertEqual(rm_section_aliases.normalize("EXPERIENCE:"), "experience")
        self.assertEqual(rm_emphasis.modal_body_size([12.0, 10.0, 12.0, 10.0]), 10.0)

    def test_reading_order_similarity_caps_huge_inputs_and_handles_zero_height(
        self,
    ) -> None:
        huge = "a" * (rm_trap_measures._MAX_DIFF_CHARS + 1)
        page: PdfPage = _page(_chars("a", x0=72.0, y0=700.0))
        self.assertIsNone(rm_trap_measures.reading_order_similarity(page, huge))
        zero_h: PdfPage = {**page, "height": 0.0}
        self.assertEqual(rm_trap_measures.page_fill_share(zero_h), 0.0)

    def test_diff_format_only_checks_uses_union_and_preserves_cpp_csharp(self) -> None:
        self.assertEqual(
            dict(rm_diff._words(["Built C++ and C# services"])),
            {"built": 1, "c++": 1, "and": 1, "c#": 1, "services": 1},
        )
        only_after = AtsFinding(
            "after_only_check",
            Severity.WARN,
            "m",
            "s",
            Outcome.VIOLATED,
            applies_to=("pdf",),
        )
        before = AtsReport(
            findings=(),
            parsability=Parsability(None, {}),
            typography=Typography(False, None),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="docx",
        )
        after = AtsReport(
            findings=(only_after,),
            parsability=Parsability(1.0, {}),
            typography=Typography(True, 11.0),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="pdf",
        )
        diff = rm_diff.compare_ats(before, after)
        self.assertEqual([c.check_id for c in diff.format_only], ["after_only_check"])


if __name__ == "__main__":
    unittest.main()
