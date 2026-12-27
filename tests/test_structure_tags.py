"""Structure tags: does the PDF RECORD a reading order, or leave every reader to infer one?

A tagged PDF carries `/MarkInfo << /Marked true >>` in its catalog and a
`/StructTreeRoot` holding the logical structure -- headings, paragraphs,
lists, in order. That tree is what a screen reader follows, and what a
parser that honors tags reads instead of guessing from glyph positions.
An untagged PDF records nothing of the kind: `divergent_reading_order`
exists precisely because such a file has no declared order to compare
against. University career centers publish accessible-résumé guides, and
no résumé tool checks this.

Three states, pinned against their neighbors:

* a `/StructTreeRoot` is present     -> `structure_tags` passes, naming it;
* the catalog carries neither key    -> the finding, graded `info`;
* `/MarkInfo` marked but no tree     -> the finding too, and the message
                                        says which half is missing, since
                                        the tree is what records the order
                                        and a bare flag records nothing.

**The message states the MECHANICAL observation -- no declared reading
order -- and the row is graded `convention`, by its verdict.** The roster
allows one `kind` per check, and its own rule decided this one: a
mechanical check cannot be quieted to `info` or switched off, because the
condition would still be present, while reportlab, every TeX engine and
the builder behind 2,484 real résumés write no tags at all (Chrome's
print-to-PDF does), so a mechanical grading would fail `--strict` on
nearly every real PDF for a condition that does not stop a parser reading it. No parser this tool
measures needs the tree; the reader an untagged PDF fails is a screen
reader, and that a résumé ought to be readable by one is the convention
the basis note carries. `info` by default, and adjustable on those terms.

PDF/UA validation is out of scope and stays so: presence of a structure
tree says the file declares an order, not that the order is right. The
follow-on this suite does NOT build: when tags exist, the reading-order
check gains a third, DECLARED order to compare against.

Fixtures: `typst_resume.pdf` is the corpus's one tagged PDF (Typst writes
tags by default); `simple.pdf` beside it is reportlab's, and carries none.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from pathlib import Path

from src import rm_ats_pipeline, rm_seams, rm_traps
from src.rm_model import AtsFinding, Outcome, Severity
from src.rm_seams import PdfPage, PdfStructure
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _is_pass,
    _page_with_black_text,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_TAGGED: PdfStructure = {"marked": True, "struct_tree_root": True}
_UNTAGGED: PdfStructure = {"marked": False, "struct_tree_root": False}
_MARKED_WITHOUT_TREE: PdfStructure = {"marked": True, "struct_tree_root": False}


class TestReadPdfStructure(unittest.TestCase):
    """The seam: the two catalog keys, as plain booleans."""

    def test_the_typst_fixture_is_tagged(self) -> None:
        self.assertEqual(
            rm_seams.read_pdf_structure(_FIXTURES / "typst_resume.pdf"), _TAGGED
        )

    def test_the_reportlab_fixture_is_not(self) -> None:
        self.assertEqual(
            rm_seams.read_pdf_structure(_FIXTURES / "simple.pdf"), _UNTAGGED
        )

    def test_a_file_that_needs_a_password_reports_nothing_rather_than_raising(
        self,
    ) -> None:
        # `read_pdf_metadata`'s contract: `rm_ingest` refuses such a file
        # before this is reached, and the seam's job is data, not exceptions.
        self.assertEqual(
            rm_seams.read_pdf_structure(_FIXTURES / "encrypted.pdf"), _UNTAGGED
        )


class TestStructureTagsRow(unittest.TestCase):
    """The CHECKS row, through `detect_traps`."""

    def _row(
        self, structure: PdfStructure | None, pages: Sequence[PdfPage] | None
    ) -> AtsFinding:
        rows = {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=None if pages is None else _agreeing_stream_texts(pages),
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=(),
                engine_texts=None if pages is None else _agreeing_engine_texts(pages),
                structure=structure,
            )
        }
        return rows["structure_tags"]

    def test_a_structure_tree_is_a_measured_pass_naming_it(self) -> None:
        row = self._row(_TAGGED, _page_with_black_text())
        self.assertTrue(_is_pass(row))
        self.assertIn("StructTreeRoot", row.message)

    def test_no_tags_at_all_is_the_finding_at_info(self) -> None:
        row = self._row(_UNTAGGED, _page_with_black_text())
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.INFO)
        self.assertIn("reading order", row.message)
        self.assertIn("no /MarkInfo", row.message)
        self.assertTrue(row.suggestion)

    def test_marked_without_a_tree_is_the_finding_and_says_so(self) -> None:
        row = self._row(_MARKED_WITHOUT_TREE, _page_with_black_text())
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertIn("declares it marked", row.message)
        self.assertIn("no /StructTreeRoot", row.message)

    def test_a_pageless_format_reports_not_measured_with_the_format_wording(
        self,
    ) -> None:
        row = self._row(None, None)
        self.assertFalse(row.applicable)
        self.assertIn("format", row.message.lower())
        self.assertEqual(row.configured_severity, Severity.INFO)


class TestStructureTagsEndToEnd(unittest.TestCase):
    """The pipeline reads the real catalogs: one tagged fixture, one not."""

    @staticmethod
    def _row_for(name: str) -> AtsFinding:
        report = rm_ats_pipeline.build_ats_report(
            _FIXTURES / name,
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        return {f.check_id: f for f in report.findings}["structure_tags"]

    def test_the_typst_fixture_passes(self) -> None:
        self.assertIs(self._row_for("typst_resume.pdf").outcome, Outcome.CLEAN)

    def test_the_reportlab_fixture_is_reported(self) -> None:
        self.assertIs(self._row_for("simple.pdf").outcome, Outcome.VIOLATED)

    def test_a_docx_is_not_measured(self) -> None:
        self.assertIs(self._row_for("simple.docx").outcome, Outcome.NOT_MEASURED)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
