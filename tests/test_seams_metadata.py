"""`rm_seams_metadata`: what a PDF and a DOCX carry OUTSIDE any page, as plain data.

Every document these tests read is written into a temp directory by
`tests/metadata_documents.py` at run time -- never committed -- because PII
metadata scanners read embedded metadata and correctly refuse a checked-in
file carrying an `Author`. The seam's contract is the one `rm_seams` states:
no library object crosses out, only `dict`/`list`/`str`/`int`/`None`.

A value that does not decode is REPORTED, as an entry whose value is `None`,
never dropped: an Info string a recipient's software cannot read is still a
string the file carries, and "we could not read it" is a different claim
from "it is not there".
"""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from tests.metadata_documents import (
    EXAMPLE_COMPANY,
    TEMPLATE_AUTHOR,
    TEMPLATE_EDITOR,
    XMP_PACKET,
    strip_app_part,
    write_docx,
    write_minimal_pdf,
    write_reportlab_pdf,
)
from src import rm_metadata_xml, rm_pdf_limits, rm_seams, rm_seams_metadata

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@contextmanager
def _scratch() -> Iterator[Path]:
    """A temp directory for one test's documents, removed afterwards."""
    with tempfile.TemporaryDirectory() as raw:
        yield Path(raw)


def _by_name(entries: list[rm_seams_metadata.MetadataEntry]) -> dict[str, str | None]:
    """Index a seam entry list by name, for assertions that read one field."""
    return {entry["name"]: entry["value"] for entry in entries}


class TestReadPdfMetadataInfo(unittest.TestCase):
    """The Info dictionary, decoded, through the two encodings a PDF string may use."""

    def test_every_set_field_comes_back_decoded_in_file_order(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            found = rm_seams.read_pdf_metadata(tmp / "meta.pdf")
        info = _by_name(found["info"])
        self.assertEqual(info["Author"], TEMPLATE_AUTHOR)
        self.assertEqual(info["Title"], "Sample: metadata")
        self.assertEqual(info["Subject"], "Example subject")
        self.assertEqual(info["Keywords"], "alpha, beta")
        self.assertEqual(info["Creator"], "Example Creator")
        self.assertIn("ReportLab", info["Producer"] or "")
        # `invariant=1` pins the date, so the seam is reporting a real
        # string the file carries rather than the clock.
        self.assertEqual(info["CreationDate"], "D:20000101000000+00'00'")
        self.assertEqual(info["ModDate"], "D:20000101000000+00'00'")

    def test_a_non_string_info_value_is_not_reported(self) -> None:
        # reportlab writes `/Trapped /False`, a NAME object: not text, so
        # not something a reader would see as a field.
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            found = rm_seams.read_pdf_metadata(tmp / "meta.pdf")
        self.assertNotIn("Trapped", _by_name(found["info"]))

    def test_a_title_outside_pdfdocencoding_decodes_through_its_utf16_bom(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf", title="Résumé ✓ v7")
            found = rm_seams.read_pdf_metadata(tmp / "meta.pdf")
        self.assertEqual(_by_name(found["info"])["Title"], "Résumé ✓ v7")

    def test_entries_are_primitives_only(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            found = rm_seams.read_pdf_metadata(tmp / "meta.pdf")
        for entry in found["info"]:
            self.assertIsInstance(entry["name"], str)
            self.assertIsInstance(entry["value"], str)

    def test_an_undecodable_utf16_value_is_reported_not_dropped(self) -> None:
        # A BOM followed by a lone high surrogate: strict UTF-16 refuses it.
        with _scratch() as tmp:
            write_minimal_pdf(
                tmp / "bad.pdf",
                info={"Author": b"\xfe\xff\xd8\x00", "Title": b"ok"},
                xmp=None,
            )
            found = rm_seams.read_pdf_metadata(tmp / "bad.pdf")
        self.assertEqual(
            found["info"],
            [
                {"name": "Author", "value": None},
                {"name": "Title", "value": "ok"},
            ],
        )

    def test_a_byte_pdfdocencoding_leaves_undefined_is_undecodable(self) -> None:
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "bad.pdf", info={"Subject": b"ab\x7fcd"}, xmp=None)
            found = rm_seams.read_pdf_metadata(tmp / "bad.pdf")
        self.assertEqual(found["info"], [{"name": "Subject", "value": None}])

    def test_a_pdf_with_no_info_dictionary_reports_an_empty_list(self) -> None:
        # Measured absence: we looked, and the trailer names no `/Info`.
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "bare.pdf", info=None, xmp=None)
            found = rm_seams.read_pdf_metadata(tmp / "bare.pdf")
        self.assertEqual(found, {"info": [], "xmp": []})

    def test_an_encrypted_pdf_yields_empty_lists_rather_than_raising(self) -> None:
        # Mirrors `read_pdf`'s contract: a locked document is data for the
        # caller to branch on, not an exception to catch at every read site.
        found = rm_seams.read_pdf_metadata(FIXTURES / "encrypted.pdf")
        self.assertEqual(found, {"info": [], "xmp": []})

    def test_the_byte_cap_applies_before_the_file_is_parsed(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_seams.read_pdf_metadata(
                    tmp / "meta.pdf", limits=rm_pdf_limits.PdfLimits(max_bytes=10)
                )


class TestDecodePdfString(unittest.TestCase):
    """The strict decoder, byte-exact: pdfminer's own is lossy in both branches."""

    def test_pdfdocencoding_maps_its_defined_bytes(self) -> None:
        # 0x84 is an em dash in PDFDocEncoding, not in Latin-1.
        self.assertEqual(rm_seams_metadata.decode_pdf_string(b"a\x84b"), "a—b")

    def test_utf16_bom_decodes_strictly(self) -> None:
        self.assertEqual(
            rm_seams_metadata.decode_pdf_string(b"\xfe\xff\x00R\x27\x13"), "R✓"
        )
        self.assertIsNone(rm_seams_metadata.decode_pdf_string(b"\xfe\xff\x00R\x00"))

    def test_utf8_bom_decodes_strictly(self) -> None:
        self.assertEqual(
            rm_seams_metadata.decode_pdf_string(b"\xef\xbb\xbfR\xc3\xa9"), "Ré"
        )
        self.assertIsNone(rm_seams_metadata.decode_pdf_string(b"\xef\xbb\xbf\xc3"))

    def test_a_nul_byte_is_not_text(self) -> None:
        self.assertIsNone(rm_seams_metadata.decode_pdf_string(b"a\x00b"))

    def test_the_empty_string_decodes_to_the_empty_string(self) -> None:
        self.assertEqual(rm_seams_metadata.decode_pdf_string(b""), "")


class TestReadPdfMetadataXmp(unittest.TestCase):
    """The catalog's `/Metadata` stream: an XMP packet, flattened to name/value."""

    def test_the_packet_s_properties_are_read_by_namespace_prefix(self) -> None:
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=XMP_PACKET)
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        xmp = _by_name(found["xmp"])
        self.assertEqual(xmp["dc:creator"], TEMPLATE_AUTHOR)
        self.assertEqual(xmp["xmp:CreatorTool"], "Example Writer 1.0")
        # Attribute-form property, the other lawful XMP spelling.
        self.assertEqual(xmp["xmp:CreateDate"], "2000-01-01T00:00:00Z")
        self.assertEqual(
            xmp["xmpMM:History"],
            "action=saved, softwareAgent=Example Writer 1.0, when=2000-01-01T00:00:00Z",
        )

    def test_the_prefix_follows_the_namespace_uri_not_the_packet_s_own(self) -> None:
        # A producer may bind Dublin Core to any prefix; the report names the
        # namespace, so two producers' packets read alike.
        packet = (
            XMP_PACKET.replace(b"xmlns:dc=", b"xmlns:dublin=")
            .replace(b"<dc:creator>", b"<dublin:creator>")
            .replace(b"</dc:creator>", b"</dublin:creator>")
        )
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=packet)
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(_by_name(found["xmp"])["dc:creator"], TEMPLATE_AUTHOR)

    def test_a_property_in_an_unknown_namespace_is_not_reported(self) -> None:
        packet = XMP_PACKET.replace(
            b"<xmp:CreatorTool>",
            b'<pdfaid:part xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">1'
            b"</pdfaid:part><xmp:CreatorTool>",
        )
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=packet)
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertNotIn("pdfaid:part", _by_name(found["xmp"]))

    def test_a_packet_that_is_not_xml_is_reported_as_undecodable(self) -> None:
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=b"<not xml")
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(found["xmp"], [{"name": "packet", "value": None}])

    def test_a_packet_declaring_a_doctype_is_refused_before_parsing(self) -> None:
        # The entity-expansion guard: a real XMP packet never carries a
        # DOCTYPE, and one that does is refused rather than expanded.
        hostile = b'<!DOCTYPE x [<!ENTITY a "aaaa">]>' + XMP_PACKET
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=hostile)
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(found["xmp"], [{"name": "packet", "value": None}])

    def test_a_stream_pdfminer_cannot_decode_is_reported_as_undecodable(self) -> None:
        # `/Crypt` is a filter pdfminer refuses; the packet stays a fact
        # about the file, so it is reported rather than raised.
        with _scratch() as tmp:
            write_minimal_pdf(
                tmp / "xmp.pdf", info=None, xmp=XMP_PACKET, xmp_filter="Crypt"
            )
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(found["xmp"], [{"name": "packet", "value": None}])

    def test_a_metadata_entry_that_is_not_a_stream_is_undecodable(self) -> None:
        # `/Metadata` pointing at a plain dictionary is a malformed file,
        # not a missing packet.
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info={"Title": b"t"}, xmp=None)
            raw = (tmp / "xmp.pdf").read_bytes()
            (tmp / "xmp.pdf").write_bytes(
                raw.replace(b"/Pages 2 0 R", b"/Pages 2 0 R /Metadata 4 0 R", 1)
            )
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(found["xmp"], [{"name": "packet", "value": None}])

    def test_a_packet_over_the_byte_cap_is_not_parsed(self) -> None:
        padding = b"<!-- " + b"x" * rm_metadata_xml.MAX_XMP_BYTES + b" -->"
        with _scratch() as tmp:
            write_minimal_pdf(tmp / "xmp.pdf", info=None, xmp=XMP_PACKET + padding)
            found = rm_seams.read_pdf_metadata(tmp / "xmp.pdf")
        self.assertEqual(found["xmp"], [{"name": "packet", "value": None}])


class TestReadDocxMetadataProperties(unittest.TestCase):
    """Core and app properties, the two parts a DOCX keeps outside its body."""

    def test_set_core_properties_come_back_by_python_docx_name(self) -> None:
        with _scratch() as tmp:
            write_docx(
                tmp / "meta.docx",
                core={
                    "author": TEMPLATE_AUTHOR,
                    "last_modified_by": TEMPLATE_EDITOR,
                    "title": "Sample: metadata",
                    "subject": "Example subject",
                    "keywords": "alpha, beta",
                    "comments": "Example comment",
                    "revision": 7,
                },
            )
            found = rm_seams.read_docx_metadata(tmp / "meta.docx")
        core = _by_name(found["core"])
        self.assertEqual(core["author"], TEMPLATE_AUTHOR)
        self.assertEqual(core["last_modified_by"], TEMPLATE_EDITOR)
        self.assertEqual(core["title"], "Sample: metadata")
        self.assertEqual(core["subject"], "Example subject")
        self.assertEqual(core["keywords"], "alpha, beta")
        self.assertEqual(core["comments"], "Example comment")
        self.assertEqual(core["revision"], "7")

    def test_dates_are_reported_as_iso_8601_text(self) -> None:
        # The default template's own pinned timestamp, so this reads a real
        # `dcterms:created` rather than the clock.
        with _scratch() as tmp:
            write_docx(tmp / "meta.docx")
            found = rm_seams.read_docx_metadata(tmp / "meta.docx")
        core = _by_name(found["core"])
        self.assertEqual(core["created"], "2013-12-23T23:15:00+00:00")
        self.assertEqual(core["modified"], "2013-12-23T23:15:00+00:00")

    def test_an_unset_property_is_absent_and_a_blank_one_is_blank(self) -> None:
        # `last_printed` is `None` in the default template (no element);
        # `last_modified_by` is an empty element. The seam keeps the two
        # apart; the rule that treats a blank as absent lives one layer up.
        with _scratch() as tmp:
            write_docx(tmp / "meta.docx")
            found = rm_seams.read_docx_metadata(tmp / "meta.docx")
        core = _by_name(found["core"])
        self.assertNotIn("last_printed", core)
        self.assertEqual(core["last_modified_by"], "")

    def test_app_properties_are_read_from_the_part_python_docx_does_not_expose(
        self,
    ) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "meta.docx", company=EXAMPLE_COMPANY)
            found = rm_seams.read_docx_metadata(tmp / "meta.docx")
        app = _by_name(found["app"])
        self.assertEqual(app["Company"], EXAMPLE_COMPANY)
        self.assertEqual(app["Template"], "Normal.dotm")
        self.assertEqual(app["Application"], "Microsoft Macintosh Word")
        self.assertEqual(app["TotalTime"], "0")
        # A renderer's cached page count is not a property about the author.
        self.assertNotIn("Pages", app)

    def test_a_package_without_an_app_part_reports_no_app_properties(self) -> None:
        # Measured absence, the way a converter that writes no such part
        # leaves the file: the part is not there, so nothing is invented.
        with _scratch() as tmp:
            write_docx(tmp / "bare.docx")
            strip_app_part(tmp / "bare.docx")
            found = rm_seams.read_docx_metadata(tmp / "bare.docx")
        self.assertEqual(found["app"], [])
        # The core part is untouched, so this is the app part alone.
        self.assertEqual(_by_name(found["core"])["author"], "python-docx")

    def test_entries_are_primitives_only(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "meta.docx", company=EXAMPLE_COMPANY)
            found = rm_seams.read_docx_metadata(tmp / "meta.docx")
        for entry in [*found["core"], *found["app"]]:
            self.assertIsInstance(entry["name"], str)
            self.assertIsInstance(entry["value"], str)


class TestReadDocxMetadataResidue(unittest.TestCase):
    """Body residue: revisions, comments and Word's Hidden font property."""

    def test_a_clean_document_measures_zero_of_everything(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "clean.docx")
            found = rm_seams.read_docx_metadata(tmp / "clean.docx")
        self.assertEqual(found["tracked_insertions"], 0)
        self.assertEqual(found["tracked_deletions"], 0)
        self.assertIsNone(found["comment_count"])
        self.assertEqual(found["hidden_runs"], [])

    def test_tracked_insertions_and_deletions_are_counted_separately(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "rev.docx", insertions=2, deletions=3)
            found = rm_seams.read_docx_metadata(tmp / "rev.docx")
        self.assertEqual(found["tracked_insertions"], 2)
        self.assertEqual(found["tracked_deletions"], 3)

    def test_a_comments_part_is_told_apart_from_no_comments_part(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "c.docx", comment_texts=["fix this", "and this"])
            found = rm_seams.read_docx_metadata(tmp / "c.docx")
        self.assertEqual(found["comment_count"], 2)

    def test_hidden_runs_are_quoted_and_an_overridden_one_is_not(self) -> None:
        with _scratch() as tmp:
            write_docx(
                tmp / "h.docx",
                hidden_runs=["python java kubernetes", "second run"],
                unhidden_runs=["visible after all"],
            )
            found = rm_seams.read_docx_metadata(tmp / "h.docx")
        self.assertEqual(found["hidden_runs"], ["python java kubernetes", "second run"])

    def test_a_hidden_run_with_no_text_hides_nothing(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "h.docx", hidden_runs=["", "shown"])
            found = rm_seams.read_docx_metadata(tmp / "h.docx")
        self.assertEqual(found["hidden_runs"], ["shown"])


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
