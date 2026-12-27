"""`rm_ats_metadata`: the seam's entries become the report's METADATA AND RESIDUE rows.

Two layers, tested apart. The pure half turns a seam dict into a
`DocumentMetadata` and that into four `AtsFinding` rows, driven here with
hand-built dicts the way every `rm_ats` suite drives `PdfPage`s. `compose`
is the pipeline-facing half that opens real documents and reads
`data/metadata.json`, proven against documents written at test time
(`tests/metadata_documents.py`) rather than committed ones -- PII metadata
scanners refuse a checked-in file carrying an `Author`, and rightly so.

**A document with nothing outside its pages is a MEASURED clean result.**
Every assertion on an empty PDF or DOCX below checks `Outcome.CLEAN`, not
`NOT_MEASURED`: we looked, and it was absent. Only plain text, which has no
metadata container to look in, abstains.
"""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src import rm_ats_metadata, rm_metadata_catalog
from src.rm_model import (
    DISABLED_MESSAGE,
    DocumentMetadata,
    DocumentResidue,
    MetadataField,
    MetadataSource,
    Outcome,
    Severity,
)
from src.rm_seams_metadata import DocxMetadata, PdfMetadata
from tests.metadata_documents import (
    EXAMPLE_COMPANY,
    TEMPLATE_AUTHOR,
    write_docx,
    write_reportlab_pdf,
)

_SEVERITIES = {
    "document_metadata": Severity.INFO,
    "tracked_changes": Severity.WARN,
    "comments": Severity.WARN,
    "hidden_font_runs": Severity.WARN,
}
_ALL_ON = {check_id: True for check_id in _SEVERITIES}

_CLEAN_DOCX: DocxMetadata = {
    "core": [],
    "app": [],
    "tracked_insertions": 0,
    "tracked_deletions": 0,
    "comment_count": None,
    "hidden_runs": [],
}


def _rows(metadata: DocumentMetadata) -> dict[str, rm_ats_metadata.AtsFinding]:
    return {
        f.check_id: f
        for f in rm_ats_metadata.metadata_rows(metadata, _SEVERITIES, _ALL_ON)
    }


@contextmanager
def _scratch() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as raw:
        yield Path(raw)


class TestDocumentMetadataFromPdf(unittest.TestCase):
    """Info then XMP, blanks dropped, the undecodable kept, no residue."""

    def test_fields_keep_their_source_and_order(self) -> None:
        seam: PdfMetadata = {
            "info": [{"name": "Author", "value": TEMPLATE_AUTHOR}],
            "xmp": [{"name": "xmp:CreatorTool", "value": "Example Writer"}],
        }
        found = rm_ats_metadata.document_metadata_from_pdf(seam)
        self.assertEqual(
            found.fields,
            (
                MetadataField(MetadataSource.INFO, "Author", TEMPLATE_AUTHOR),
                MetadataField(MetadataSource.XMP, "xmp:CreatorTool", "Example Writer"),
            ),
        )
        self.assertIsNone(found.residue)

    def test_a_blank_value_is_absent_and_an_undecodable_one_is_present(self) -> None:
        seam: PdfMetadata = {
            "info": [
                {"name": "Keywords", "value": ""},
                {"name": "Subject", "value": "   "},
                {"name": "Author", "value": None},
            ],
            "xmp": [],
        }
        found = rm_ats_metadata.document_metadata_from_pdf(seam)
        self.assertEqual(
            found.fields, (MetadataField(MetadataSource.INFO, "Author", None),)
        )

    def test_nothing_at_all_is_an_empty_tuple_not_none(self) -> None:
        found = rm_ats_metadata.document_metadata_from_pdf({"info": [], "xmp": []})
        self.assertEqual(found.fields, ())


class TestDocumentMetadataFromDocx(unittest.TestCase):
    """Core then app, zero counts dropped, the residue carried."""

    def test_fields_and_residue_are_both_carried(self) -> None:
        seam: DocxMetadata = {
            "core": [{"name": "author", "value": TEMPLATE_AUTHOR}],
            "app": [{"name": "Company", "value": EXAMPLE_COMPANY}],
            "tracked_insertions": 2,
            "tracked_deletions": 3,
            "comment_count": 1,
            "hidden_runs": ["python java"],
        }
        found = rm_ats_metadata.document_metadata_from_docx(seam)
        self.assertEqual(
            found.fields,
            (
                MetadataField(MetadataSource.CORE, "author", TEMPLATE_AUTHOR),
                MetadataField(MetadataSource.APP, "Company", EXAMPLE_COMPANY),
            ),
        )
        self.assertEqual(
            found.residue,
            DocumentResidue(
                tracked_insertions=2,
                tracked_deletions=3,
                comment_count=1,
                hidden_runs=("python java",),
            ),
        )

    def test_a_zero_revision_or_editing_time_records_nothing(self) -> None:
        # python-docx reports `revision` 0 for an absent element and Word
        # writes `TotalTime` 0 for a document never edited; neither says
        # anything about the author.
        zeroed: DocxMetadata = {
            **_CLEAN_DOCX,
            "core": [{"name": "revision", "value": "0"}],
            "app": [{"name": "TotalTime", "value": "0"}],
        }
        self.assertEqual(rm_ats_metadata.document_metadata_from_docx(zeroed).fields, ())
        counted: DocxMetadata = {
            **_CLEAN_DOCX,
            "core": [{"name": "revision", "value": "7"}],
            "app": [{"name": "TotalTime", "value": "143"}],
        }
        self.assertEqual(
            rm_ats_metadata.document_metadata_from_docx(counted).fields,
            (
                MetadataField(MetadataSource.CORE, "revision", "7"),
                MetadataField(MetadataSource.APP, "TotalTime", "143"),
            ),
        )


class TestMetadataRows(unittest.TestCase):
    """Four rows, always; which of the four states each is in depends on the data."""

    def test_every_check_emits_exactly_one_row_in_catalog_order(self) -> None:
        rows = rm_ats_metadata.metadata_rows(
            rm_ats_metadata.NOT_MEASURED_METADATA, _SEVERITIES, _ALL_ON
        )
        self.assertEqual([r.check_id for r in rows], list(rm_metadata_catalog.METADATA))

    def test_plain_text_abstains_on_all_four(self) -> None:
        for row in _rows(rm_ats_metadata.NOT_MEASURED_METADATA).values():
            with self.subTest(check=row.check_id):
                self.assertIs(row.outcome, Outcome.NOT_MEASURED)
                self.assertIs(row.configured_severity, _SEVERITIES[row.check_id])
                self.assertEqual(
                    row.message, rm_metadata_catalog.NOT_MEASURED[row.check_id][0]
                )

    def test_a_pdf_with_no_metadata_passes_and_abstains_on_the_residue(self) -> None:
        rows = _rows(DocumentMetadata(fields=(), residue=None))
        self.assertIs(rows["document_metadata"].outcome, Outcome.CLEAN)
        self.assertEqual(rows["document_metadata"].observed, 0)
        for check_id in ("tracked_changes", "comments", "hidden_font_runs"):
            with self.subTest(check=check_id):
                self.assertIs(rows[check_id].outcome, Outcome.NOT_MEASURED)

    def test_metadata_fields_present_violate_at_the_configured_severity(self) -> None:
        fields = (
            MetadataField(MetadataSource.INFO, "Author", TEMPLATE_AUTHOR),
            MetadataField(MetadataSource.INFO, "Title", None),
            MetadataField(MetadataSource.XMP, "dc:creator", TEMPLATE_AUTHOR),
        )
        row = _rows(DocumentMetadata(fields=fields, residue=None))["document_metadata"]
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertIs(row.configured_severity, Severity.INFO)
        self.assertEqual((row.observed, row.threshold), (3, 0))
        self.assertEqual((row.unit, row.comparison), ("fields", "=="))
        self.assertIn("Author, Title, dc:creator", row.message)
        self.assertTrue(row.suggestion)

    def test_a_clean_docx_passes_all_four(self) -> None:
        clean = DocumentMetadata(
            fields=(),
            residue=DocumentResidue(0, 0, None, ()),
        )
        for row in _rows(clean).values():
            with self.subTest(check=row.check_id):
                self.assertIs(row.outcome, Outcome.CLEAN)
                self.assertIs(row.configured_severity, Severity.INFO)
                self.assertEqual(row.observed, 0)

    def test_an_empty_comments_part_still_passes(self) -> None:
        # The part exists but holds nothing a recipient could read.
        residue = DocumentResidue(0, 0, 0, ())
        row = _rows(DocumentMetadata(fields=(), residue=residue))["comments"]
        self.assertIs(row.outcome, Outcome.CLEAN)

    def test_residue_violates_with_its_counts_and_quotes_the_hidden_runs(self) -> None:
        residue = DocumentResidue(
            tracked_insertions=2,
            tracked_deletions=3,
            comment_count=4,
            hidden_runs=("python java", "kubernetes"),
        )
        rows = _rows(DocumentMetadata(fields=(), residue=residue))
        changes = rows["tracked_changes"]
        self.assertIs(changes.outcome, Outcome.VIOLATED)
        self.assertIs(changes.configured_severity, Severity.WARN)
        self.assertEqual((changes.observed, changes.unit), (5, "changes"))
        self.assertIn("2 insertions", changes.message)
        self.assertIn("3 deletions", changes.message)
        comments = rows["comments"]
        self.assertIs(comments.outcome, Outcome.VIOLATED)
        self.assertEqual((comments.observed, comments.unit), (4, "comments"))
        hidden = rows["hidden_font_runs"]
        self.assertIs(hidden.outcome, Outcome.VIOLATED)
        self.assertEqual((hidden.observed, hidden.unit), (2, "runs"))
        self.assertIn('"python java", "kubernetes"', hidden.message)

    def test_a_switched_off_convention_reports_the_disabled_row(self) -> None:
        fields = (MetadataField(MetadataSource.INFO, "Author", TEMPLATE_AUTHOR),)
        enabled = dict(_ALL_ON) | {"document_metadata": False}
        rows = {
            f.check_id: f
            for f in rm_ats_metadata.metadata_rows(
                DocumentMetadata(fields=fields, residue=None), _SEVERITIES, enabled
            )
        }
        self.assertIs(rows["document_metadata"].outcome, Outcome.DISABLED)
        self.assertEqual(rows["document_metadata"].message, DISABLED_MESSAGE)


class TestCompose(unittest.TestCase):
    """The pipeline-facing entry: a real document in, rows and values out."""

    def test_a_pdf_is_read_and_its_residue_abstains(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            rows, metadata = rm_ats_metadata.compose(tmp / "meta.pdf", "pdf", {})
        by_id = {row.check_id: row for row in rows}
        self.assertIs(by_id["document_metadata"].outcome, Outcome.VIOLATED)
        self.assertIs(by_id["tracked_changes"].outcome, Outcome.NOT_MEASURED)
        assert metadata.fields is not None
        self.assertIn(
            MetadataField(MetadataSource.INFO, "Author", TEMPLATE_AUTHOR),
            metadata.fields,
        )
        self.assertIsNone(metadata.residue)

    def test_a_docx_is_read_with_its_residue(self) -> None:
        with _scratch() as tmp:
            write_docx(tmp / "rev.docx", deletions=1, hidden_runs=["kubernetes"])
            rows, metadata = rm_ats_metadata.compose(tmp / "rev.docx", "docx", {})
        by_id = {row.check_id: row for row in rows}
        self.assertIs(by_id["tracked_changes"].outcome, Outcome.VIOLATED)
        self.assertIs(by_id["hidden_font_runs"].outcome, Outcome.VIOLATED)
        self.assertIs(by_id["comments"].outcome, Outcome.CLEAN)
        self.assertEqual(metadata.residue, DocumentResidue(0, 1, None, ("kubernetes",)))

    def test_plain_text_abstains_without_opening_anything(self) -> None:
        rows, metadata = rm_ats_metadata.compose("Example body text", "text", {})
        self.assertTrue(all(r.outcome is Outcome.NOT_MEASURED for r in rows))
        self.assertEqual(metadata, rm_ats_metadata.NOT_MEASURED_METADATA)

    def test_the_users_checks_table_reaches_the_rows(self) -> None:
        with _scratch() as tmp:
            write_reportlab_pdf(tmp / "meta.pdf")
            rows, _ = rm_ats_metadata.compose(
                tmp / "meta.pdf", "pdf", {"document_metadata": {"enabled": False}}
            )
        by_id = {row.check_id: row for row in rows}
        self.assertIs(by_id["document_metadata"].outcome, Outcome.DISABLED)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
