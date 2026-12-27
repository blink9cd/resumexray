"""What a DOCX genuinely declares, measured instead of placeheld.

Three signals a DOCX records directly and this tool used to report as
unmeasurable, on the same "a flow format has not been laid out" reasoning
that correctly rules out `page_count`. That reasoning is true of pages and
was over-applied to its neighbors: a header, a page size and a font size are
all DECLARED in the file and need no layout to read.

The distinction that decides each case is whether the source is the document
itself or a renderer's cache:

    page_count          docProps/app.xml <Pages>   a renderer's CACHE -> stays N/A
    contact_in_header_footer  the header part      the document's own -> measured
    page_size_in        sectPr page width/height   the document's own -> measured
    body_pt_histogram   run/style/docDefaults      the document's own -> measured

`page_count` stays N/A and `tests/test_docx_body_size.py` records the
measurement proving why: the cache claims one page for a document whose PDF
twin is three.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import docx

from src import rm_ats_pipeline, rm_ingest, rm_seams_docx
from src.rm_model import AtsFinding

SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"


def _docx_with_header(directory: Path, header: str) -> Path:
    """A minimal DOCX carrying `header` in its page header."""
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = header
    document.add_paragraph("EXPERIENCE")
    document.add_paragraph("Analyst, Example Corp -- 2021-2026")
    path = directory / "with_header.docx"
    document.save(str(path))
    return path


class TestContactInHeaderFooterIsMeasuredForDocx(unittest.TestCase):
    """The `fail`-severity check that used to abstain on every DOCX."""

    def _row(self, path: Path) -> AtsFinding:
        report = rm_ats_pipeline.build_ats_report(
            path,
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        return next(
            f for f in report.findings if f.check_id == "contact_in_header_footer"
        )

    def test_contact_details_in_a_docx_header_are_reported(self) -> None:
        with TemporaryDirectory() as tmp:
            path = _docx_with_header(
                Path(tmp), "jordan.example@example.com | +1 (555) 010-0100"
            )
            row = self._row(path)
            self.assertTrue(row.applicable)
            self.assertEqual(row.configured_severity.value, "fail")

    def test_a_docx_with_a_harmless_header_passes(self) -> None:
        # The paired case. A check that fired on ANY header would satisfy the
        # test above while being useless, so this drives the same code to the
        # opposite verdict on a header carrying no contact shape.
        with TemporaryDirectory() as tmp:
            path = _docx_with_header(Path(tmp), "Curriculum Vitae")
            row = self._row(path)
            self.assertTrue(row.applicable)
            self.assertEqual(row.configured_severity.value, "info")

    def test_a_docx_with_no_header_at_all_passes(self) -> None:
        row = self._row(SAMPLES / "clean_resume.docx")
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity.value, "info")

    def test_plain_text_still_reports_not_measured(self) -> None:
        # Plain text has no header/footer concept at all, so this must stay
        # an abstention rather than becoming a free pass.
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "resume.txt"
            path.write_text(
                "EXPERIENCE\nAnalyst, Example Corp -- 2021-2026\n",
                encoding="utf-8",
                newline="\n",
            )
            self.assertFalse(self._row(path).applicable)


class TestPageSizeIsMeasuredForDocx(unittest.TestCase):
    """The section declares it; nothing has to be laid out to read it."""

    def test_a_docx_reports_its_declared_page_size(self) -> None:
        typo = rm_ingest.ingest(SAMPLES / "clean_resume.docx").typography
        self.assertEqual(typo.page_size_in, (8.5, 11.0))

    def test_it_agrees_with_the_pdf_twin(self) -> None:
        from_pdf = rm_ats_pipeline.build_ats_report(
            SAMPLES / "clean_resume.pdf",
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        ).typography.page_size_in
        self.assertEqual(from_pdf, (8.5, 11.0))


class TestAPageSizeCanBeAbsent(unittest.TestCase):
    """A section that declares no page size reports none, not a guess."""

    def test_a_section_without_a_page_size_reports_none(self) -> None:
        # `page_width`/`page_height` can genuinely be `None` -- the same way
        # the margins can -- and substituting a Letter-sized default would be
        # a fabricated measurement of exactly the kind this project reports
        # `N/A` for instead.
        class _SectionWithoutPageSize:
            page_width = None
            page_height = None

        self.assertIsNone(rm_seams_docx._docx_page_size_in(_SectionWithoutPageSize()))


class TestSizeHistogramIsPopulatedForDocx(unittest.TestCase):
    """The histogram was already computed to find the body size, then dropped."""

    def test_a_docx_reports_its_size_histogram(self) -> None:
        typo = rm_ingest.ingest(SAMPLES / "clean_resume.docx").typography
        self.assertEqual(sorted(typo.body_pt_histogram), ["11.0", "13.0"])

    def test_the_histogram_counts_characters_not_paragraphs(self) -> None:
        # The weighting that keeps the two formats agreeing: a two-word
        # heading must not count the same as a page of body text.
        typo = rm_ingest.ingest(SAMPLES / "clean_resume.docx").typography
        self.assertGreater(
            typo.body_pt_histogram["11.0"], typo.body_pt_histogram["13.0"]
        )


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
