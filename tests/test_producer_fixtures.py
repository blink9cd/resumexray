"""The readers, against files no library in this project wrote.

Every other committed fixture is written by `reportlab` or `python-docx` --
the two libraries `rm_seams` itself wraps. That is a blind spot with a
measured cost: a one-off sweep through a second DOCX writer found
`read_docx` coalescing four undeclared margins to `0.0` and reporting four
`narrow_margin_*` VIOLATIONS against a document that declares no margins at
all (`tests/test_docx_undeclared_margins.py` holds that story). The bug was
fixed; nothing in the tree stopped the CLASS returning, because no fixture
came from a foreign producer.

These do:

* `tex_resume.pdf` -- pdfTeX. Its point is 1/72.27 inch against
  PostScript's 1/72, so a document set at the shipped convention renders
  0.374% small and measures BELOW it. `rm_geometry.size_histogram`'s 0.1pt
  rounding is what absorbs that; until now the only witness was a numeric
  constant in a sibling module's docstring.
* `textutil_resume.docx` -- macOS's `textutil`, which emits a `<w:sectPr>`
  carrying no `<w:pgMar>` whatsoever. The producer that found the bug.
* `outlined_text.pdf` -- Ghostscript's `-dNoOutputFonts`, which re-writes
  `simple.pdf` with every glyph converted to the paths it drew and no font
  or character code left. The shape `outlined_text_page` exists to name,
  and one no library this project wraps can produce.
* `typst_resume.pdf` -- Typst, the Rust engine the developer résumé
  toolchain is moving to (`modern-cv`, `alta-typst`), with its own PDF
  writer, its own font subsetter and its own `ToUnicode` generation. Its
  fonts arrive as CID-keyed subsets under `Identity-H`, where the character
  codes are glyph indices and `ToUnicode` is the ONLY route back to text --
  a producer bug there would read as `broken_font_encoding`, and no other
  fixture in the tree exercises that route. Same invented CV as
  `tex_resume.pdf`, set to US Letter, so the two are like for like.

What the Typst fixture measured beside the TeX one, and the three producer
facts it pins, are in `tests/test_producer_typst.py`, split out when this
file crossed the 500-line cap.

**These tests pin PROPERTIES, not bytes.** A TeX Live upgrade moves the
committed PDF's bytes -- the engine version is in its `/Producer` string and
the embedded font subsets travel with the distribution -- but it does not
move the ratio between two definitions of a point, nor teach `textutil` to
declare a margin. Byte-stability is a regeneration concern that
`tests/fixtures/make_fixtures.md` owns and a hand run checks; what is GATED
is the structural facts above, which is why an engine upgrade cannot turn
this file red without a real change in what the readers do.

Nothing here runs a producer. Every fixture here is a committed binary read
exactly as the rest of the corpus is, so this suite needs no TeX, no macOS,
no Ghostscript and no Typst.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import (
    rm_ats,
    rm_ats_pipeline,
    rm_geometry,
    rm_ingest,
    rm_margins,
    rm_seams,
    rm_traps,
)
from src.rm_model import Outcome
from tests.ats_pages import SHIPPED_TYPOGRAPHY_SEVERITIES, TYPOGRAPHY_ALL_ENABLED
from tests.test_docx_undeclared_margins import CONVENTION_INCHES, MARGIN_CHECKS
from tests.test_producer_point_tolerance import CONVENTION_PT, TEX_TEN_POINT

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The fixtures no library in this project produced.
TEX_PDF = FIXTURES / "tex_resume.pdf"
TEXTUTIL_DOCX = FIXTURES / "textutil_resume.docx"
OUTLINED_PDF = FIXTURES / "outlined_text.pdf"
TYPST_PDF = FIXTURES / "typst_resume.pdf"


#: How close to the nominal margin a JUSTIFIED edge lands. TeX sets both side
#: edges flush, so the measured ink stops a fraction of a glyph's advance short
#: of the declared inch -- three thousandths of a point on this fixture. The
#: tolerance is wide enough to survive a different engine's rounding and far
#: narrower than the slack a ragged edge leaves (a quarter-inch below).
JUSTIFIED_TOLERANCE_IN = 0.001

#: The margin `tex_resume.pdf`'s source declares, via `geometry`'s `margin=1in`.
DECLARED_MARGIN_IN = 1.0

#: A reportlab fixture, read as the control below. Its text is ragged-right, so
#: its right margin is wherever its longest line happened to stop. It is also
#: the document `outlined_text.pdf` was outlined FROM, which makes the pair
#: differ in exactly one thing: whether the text is text.
RAGGED_CONTROL = FIXTURES / "simple.pdf"


def _tex_pages() -> list[rm_seams.PdfPage]:
    """Read the committed pdfTeX fixture through the real seam."""
    pages, _ = rm_seams.read_pdf(TEX_PDF)
    return list(pages)


def _tex_body_sizes() -> list[float]:
    """Every distinct non-whitespace glyph size in the pdfTeX fixture, ascending."""
    return sorted(
        {
            round(char["size"], 4)
            for page in _tex_pages()
            for char in page["chars"]
            if char["text"].strip()
        }
    )


class TestTexPointDifferenceOnARealFile(unittest.TestCase):
    """The tolerance the sibling module argues numerically, on an actual pdfTeX PDF."""

    def test_the_raw_body_glyphs_really_do_measure_below_the_convention(self) -> None:
        # Non-vacuousness first, and the reason this fixture exists: the file
        # is set at the convention, and `pdfminer` reads it as under.
        self.assertLess(min(_tex_body_sizes()), CONVENTION_PT)

    def test_the_raw_body_size_is_the_constant_the_sibling_module_states(self) -> None:
        # `TEX_TEN_POINT` was a measurement recorded in prose. This makes it a
        # measurement of a file in the tree -- imported, not restated, so the
        # two cannot drift into disagreeing about what pdfTeX emits.
        self.assertEqual(min(_tex_body_sizes()), TEX_TEN_POINT)

    def test_the_histogram_rounds_it_back_up_to_the_convention(self) -> None:
        histogram = rm_geometry.size_histogram(_tex_pages())
        self.assertIn(CONVENTION_PT, histogram)

    def test_and_so_the_document_does_not_read_as_small_bodied(self) -> None:
        # The consequence as the check itself sees it: the false
        # `small_body_font` violation the rounding prevents, end to end from a
        # real producer's bytes rather than from a hand-built page.
        histogram = rm_geometry.size_histogram(_tex_pages())
        measured = rm_ats.min_body_pt_from_histogram(histogram)
        assert measured is not None
        self.assertGreaterEqual(measured, CONVENTION_PT)


class TestTexGeometryIsRead(unittest.TestCase):
    """A typeset page's side margins are a measurement no drawn fixture produces.

    `rm_margins.page_margins_in` measures where ink actually lands, so a
    margin is only as close to its declared value as the text that reaches it.
    A typesetting engine JUSTIFIES, driving both side edges flush to the
    block; every reportlab fixture in this corpus is ragged-right, so its right
    margin records the longest line rather than the page's geometry. That makes
    the pair below a property of the producer, not of the page size.

    The top and bottom edges are deliberately not asserted: both are ink
    -dependent in every producer -- `simple.pdf`'s top measures 0.88in against
    the same nominal inch -- so a claim about them would say nothing.
    """

    def test_both_side_margins_measure_the_declared_inch(self) -> None:
        margins = rm_margins.page_margins_in(_tex_pages()[0])
        for edge in ("left", "right"):
            with self.subTest(edge=edge):
                self.assertAlmostEqual(
                    margins[edge], DECLARED_MARGIN_IN, delta=JUSTIFIED_TOLERANCE_IN
                )

    def test_a_ragged_right_producer_does_not_reach_its_margin(self) -> None:
        # Non-vacuousness: without this, the assertion above could be passing
        # because every PDF measures an inch, which would make it a statement
        # about the page rather than about the typesetting.
        pages, _ = rm_seams.read_pdf(RAGGED_CONTROL)
        margins = rm_margins.page_margins_in(pages[0])
        self.assertGreater(
            margins["right"], DECLARED_MARGIN_IN + JUSTIFIED_TOLERANCE_IN
        )


class TestTextutilDeclaresNoMargins(unittest.TestCase):
    """The undeclared-margin bug's own producer, committed so the class cannot return."""

    def test_the_seam_reports_no_margins_at_all(self) -> None:
        # `<w:sectPr></w:sectPr>` with no `<w:pgMar>` inside it. The old
        # behavior turned this into four zeroes.
        result = rm_seams.read_docx(TEXTUTIL_DOCX)
        self.assertEqual(result["margins_in"], {})

    def test_every_margin_check_reports_not_measured(self) -> None:
        # The regression proper: four VIOLATIONS against a document that
        # declares nothing is what this file exists to keep from coming back.
        parse = rm_ingest.ingest(TEXTUTIL_DOCX)
        rows = rm_ats.margin_findings(
            parse.typography,
            min_margin_inches=CONVENTION_INCHES,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        outcomes = {row.check_id: row.outcome for row in rows}
        for check_id in MARGIN_CHECKS:
            with self.subTest(check=check_id):
                self.assertIs(outcomes[check_id], Outcome.NOT_MEASURED)


class TestGhostscriptOutlinesAreNotText(unittest.TestCase):
    """A page whose glyphs became paths, from the producer that makes them so.

    The property gated is the one the trap reads: the seam recovers no
    character and no image from the page, and recovers the paths. The
    source file is read beside it as the non-vacuous control -- the same
    words, drawn as text, yield characters and no path -- so the assertions
    are about what outlining DID rather than about what any PDF measures.
    """

    def test_the_seam_reads_paths_and_no_characters(self) -> None:
        pages, _ = rm_seams.read_pdf(OUTLINED_PDF)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["chars"], [])
        self.assertEqual(pages[0]["images"], 0)
        self.assertGreater(pages[0]["paths"], rm_traps._MAX_BLANK_PAGE_PATHS)

    def test_the_source_it_was_outlined_from_draws_no_path(self) -> None:
        pages, _ = rm_seams.read_pdf(RAGGED_CONTROL)
        self.assertTrue(pages[0]["chars"])
        self.assertEqual(pages[0]["paths"], 0)

    def test_outlining_costs_at_least_one_path_per_glyph(self) -> None:
        # The ratio the threshold's basis note rests on, measured on files in
        # the tree rather than recorded in prose: every glyph became at
        # least one path object, so the count scales with the text it
        # replaced and a full page lands far above the line.
        outlined, _ = rm_seams.read_pdf(OUTLINED_PDF)
        source, _ = rm_seams.read_pdf(RAGGED_CONTROL)
        drawn_glyphs = sum(1 for char in source[0]["chars"] if char["text"].strip())
        self.assertGreaterEqual(outlined[0]["paths"], drawn_glyphs)

    def test_the_report_names_outlines_and_not_a_scan(self) -> None:
        # End to end through the real pipeline: the defect this fixture was
        # built for surfaced as "no blocks found" with no cause named, and
        # the image-only row must NOT be the one that fires -- nothing here
        # was scanned, and that remedy would be the wrong one.
        report = rm_ats_pipeline.build_ats_report(
            OUTLINED_PDF,
            min_font_size=CONVENTION_PT,
            min_margin_inches=CONVENTION_INCHES,
            check_overrides={},
        )
        rows = {finding.check_id: finding for finding in report.findings}
        self.assertIs(rows["outlined_text_page"].outcome, Outcome.VIOLATED)
        self.assertEqual(rows["outlined_text_page"].page, 1)
        self.assertIs(rows["image_only_page"].outcome, Outcome.CLEAN)
        # The glyph-derived abstention still stands beside the named cause.
        self.assertIs(rows["broken_font_encoding"].outcome, Outcome.NOT_MEASURED)


class TestForeignProducersIngestCleanly(unittest.TestCase):
    """`rm_ingest.ingest` is a `# fuzz-target`; these are its foreign-producer cases.

    Its property is that no library underneath ever surfaces a raw exception.
    Hypothesis explores malformed bytes; what these add is the shape that
    exploration cannot reach -- a well-formed file from a writer the seam was
    not developed against.

    **Deliberately cases, not Hypothesis seeds -- measured, so it is not
    re-investigated.** Seeding the campaign with these files was considered and
    does not apply: `test_ingest._FUZZ_PAYLOAD` generates SYNTHETIC bytes
    (`st.binary`, plus `%PDF-` and `PK\\x03\\x04` prefixes), and Hypothesis's
    example database persists only inputs that FALSIFIED a property. A
    well-formed file satisfies "never raises anything but `IngestError`" by
    simply succeeding, so it would carry no information there. Running
    an exploration campaign over all five targets after these landed was clean
    and persisted no new seed.
    """

    def test_the_tex_pdf_ingests_with_readable_text(self) -> None:
        parse = rm_ingest.ingest(TEX_PDF)
        self.assertEqual(parse.source_format, "pdf")
        self.assertIn("EXPERIENCE", parse.text)

    def test_the_textutil_docx_ingests_with_readable_text(self) -> None:
        parse = rm_ingest.ingest(TEXTUTIL_DOCX)
        self.assertEqual(parse.source_format, "docx")
        self.assertIn("EXPERIENCE", parse.text)

    def test_the_typst_pdf_ingests_with_readable_text(self) -> None:
        parse = rm_ingest.ingest(TYPST_PDF)
        self.assertEqual(parse.source_format, "pdf")
        self.assertIn("EXPERIENCE", parse.text)

    def test_the_outlined_pdf_ingests_as_a_page_with_no_text(self) -> None:
        # The honest empty result, not a crash: the page IS blank to a text
        # extractor, and saying so is the finding.
        parse = rm_ingest.ingest(OUTLINED_PDF)
        self.assertEqual(parse.source_format, "pdf")
        self.assertEqual(parse.text.strip(), "")
        self.assertEqual(parse.page_count, 1)


if __name__ == "__main__":
    unittest.main()
