"""The Typst fixture beside the pdfTeX one: the same résumé through a different engine.

`tests/test_producer_fixtures.py` holds the corpus's foreign-producer files
and the reason each exists; this module is the Typst half, split out when
that file crossed the 500-line cap. It reads the same committed binaries
and adds nothing that runs a producer.

`typst_resume.pdf` is Typst -- the Rust engine the developer résumé
toolchain is moving to (`modern-cv`, `alta-typst`) -- compiling the SAME
invented CV as `tex_resume.pdf`, so every comparison here is between two
engines and not between two documents. Its fonts arrive as CID-keyed
subsets under `Identity-H`, where the character codes are glyph indices and
`ToUnicode` is the ONLY route back to text; a producer bug there would read
as `broken_font_encoding`, and no other fixture in the tree exercises that
route.

**What it measured, beside the TeX file.** Structurally the two agree on
everything: the same three blocks, one column, the same reading order with
and without layout analysis, every glyph decoding, 235 body glyphs at
10.0pt on each. Three differences have teeth, and each has a class below:

* Typst's point is PostScript's 1/72 inch, so a 10pt document measures
  10.0 exactly where pdfTeX's measures 9.9626 -- the rounding
  `test_producer_point_tolerance.py` argues for is not needed here, and the
  raw value pins that.
* Typst writes a TAGGED PDF -- `/MarkInfo`, a `/StructTreeRoot`, an
  `/Outlines` tree of the headings -- and no other PDF in the corpus
  carries any of the three. No check reads them yet; the fixture is pinned
  as carrying them so a future structure-tags check has a file waiting.
* Typst draws a space GLYPH between words; pdfTeX draws none and positions
  the next word instead. `rm_seams.read_pdf` keeps `LTChar` leaves only and
  drops the `LTAnno` whitespace pdfminer synthesizes -- a recorded decision
  (`rm_pdf_lines`, `rm_model_parse`) whose known cost was one heading fused
  to the body row beside it. The Typst control shows the whole-document
  cost: the same 267 non-space glyphs on both files, 28 spaces on Typst's
  and ZERO on pdfTeX's, so every word of a LaTeX résumé reached
  `normalize` fused to its neighbor until `rm_geometry.row_text` learned
  to read a wide gap as a word space (`tests/test_word_gap_spaces.py`).
  `TestTypstDrawsItsSpaces` pins the producer facts behind that rule, so
  the Typst fixture cannot silently stop being the control that found it.

Ligatures were measured and are a clean agreement: Typst applies `fi`,
`fl`, `ffi` and `ffl` by default (Libertinus Serif carries them), its
`ToUnicode` maps each ligature glyph to the letters it replaced, and
pdfminer expands them in place -- one `PdfChar` whose text is `"fi"` --
which `rm_geometry.row_text`'s ownership map already anticipates. No
U+FB01-range code point reaches `rm_normalize.fold_ligatures`, and the size
histogram counts each ligature once at the body size. The shared CV carries
no ligature pair, so that measurement lives in this prose rather than in a
committed page; it was made on a one-line probe beside the fixture.

**These tests pin PROPERTIES, not bytes**, on the terms the sibling module
states: a Typst upgrade moves the committed file's bytes and its `Creator`
string, and moves none of the facts above.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfparser import PDFParser

from src import rm_ats_pipeline, rm_geometry, rm_ingest, rm_margins, rm_seams
from src.rm_model import Outcome
from tests.test_docx_undeclared_margins import CONVENTION_INCHES
from tests.test_producer_fixtures import (
    DECLARED_MARGIN_IN,
    JUSTIFIED_TOLERANCE_IN,
    TEX_PDF,
    TYPST_PDF,
    _tex_body_sizes,
    _tex_pages,
)
from tests.test_producer_point_tolerance import CONVENTION_PT

#: US Letter, in inches: the page every other PDF fixture uses. Typst's own
#: default is A4, and the recipe overrides it so this fixture varies the
#: producer and nothing else -- the tool reports page size and never gates
#: it, so an A4 run would pass every check below and prove less.
LETTER_IN = (8.5, 11.0)


def _typst_pages() -> list[rm_seams.PdfPage]:
    """Read the committed Typst fixture through the real seam."""
    pages, _ = rm_seams.read_pdf(TYPST_PDF)
    return list(pages)


def _non_space_glyphs(pages: list[rm_seams.PdfPage]) -> int:
    """How many glyphs across `pages` carry something other than whitespace."""
    return sum(1 for page in pages for char in page["chars"] if char["text"].strip())


def _space_glyphs(pages: list[rm_seams.PdfPage]) -> int:
    """How many glyphs across `pages` ARE a drawn space."""
    return sum(1 for page in pages for char in page["chars"] if char["text"] == " ")


class TestTypstIsolatesTheProducerNotThePage(unittest.TestCase):
    """The recipe's own claim, gated: this is a Letter page, not Typst's A4."""

    def test_the_page_is_us_letter(self) -> None:
        # Typst's default paper is A4 (8.27 x 11.69in). Were this to drift
        # back, every margin and column figure below would be measured on a
        # different page from the one the TeX and reportlab fixtures use,
        # and the comparison this module rests on would stop being like for
        # like without any test noticing.
        size = rm_margins.page_size_in(_typst_pages())
        assert size is not None
        for measured, expected in zip(size, LETTER_IN, strict=True):
            self.assertAlmostEqual(measured, expected, places=3)


class TestTypstPointIsPostScripts(unittest.TestCase):
    """A Typst document set at the convention measures the convention EXACTLY.

    Typst defines `pt` as 1/72 inch -- PostScript's point, and pdfminer's --
    so there is no unit conversion between what the source says and what
    the reader measures. pdfTeX's 1/72.27 inch point is what
    `test_producer_point_tolerance.py` exists to absorb; this is the
    producer that shows the absorption is a TeX-specific need, on a file in
    the tree rather than in prose.
    """

    def test_the_raw_body_size_is_exactly_the_convention(self) -> None:
        # Raw, before `size_histogram`'s rounding: the point is that no
        # rounding is needed, which only the unrounded value can show.
        sizes = sorted(
            {
                round(char["size"], 4)
                for page in _typst_pages()
                for char in page["chars"]
                if char["text"].strip()
            }
        )
        self.assertEqual(min(sizes), CONVENTION_PT)

    def test_which_the_tex_fixture_beside_it_does_not(self) -> None:
        # Non-vacuousness: the same source size through the other engine
        # lands below the convention, so the equality above is a fact about
        # Typst's unit and not about every producer.
        self.assertLess(min(_tex_body_sizes()), CONVENTION_PT)

    def test_and_the_histogram_agrees_with_the_tex_one_on_the_body(self) -> None:
        # Like for like: the two files carry the identical invented CV, so
        # once the rounding has done its work for TeX the body bucket is the
        # same size in both -- the same glyphs, counted at the same size.
        typst = rm_geometry.size_histogram(_typst_pages())
        tex = rm_geometry.size_histogram(_tex_pages())
        self.assertEqual(typst[CONVENTION_PT], tex[CONVENTION_PT])


class TestTypstDrawsItsSpaces(unittest.TestCase):
    """Typst emits a space glyph per inter-word space; pdfTeX emits none.

    The seam keeps `LTChar` leaves only, so a space reaches the text layer
    only if the producer DREW one. Typst does (a glyph in the font, with a
    width and a `ToUnicode` entry); pdfTeX sets inter-word glue by
    positioning the next word and draws nothing. The arithmetic below is
    what makes this a like-for-like measurement rather than a count: the
    two files are the same CV, so their non-space glyphs agree exactly, and
    the whole difference between them is the spaces one of them drew.

    The consequence for the TeX file WAS that every word arrived fused to
    the next (`Builtthereportingpipeline...`), which `quality` graded as
    one misspelled proper noun -- the seam's recorded `LTAnno` decision
    reaching a producer it was never measured against. The gap rule in
    `rm_geometry.row_text` fixed it, and `tests/test_word_gap_spaces.py`
    holds that regression. This class pins the PRODUCER facts the rule
    rests on, so the Typst fixture cannot silently stop being the control
    that exposed them.

    The same shape recurs on BOTH producers at one place: the fill that
    pushes a date to the right margin (`#h(1fr)`, `\\hfill`) draws nothing
    either, so `Example Corp2021-2026` fused on the Typst file too, and the
    same rule recovers both.
    """

    def test_the_non_space_glyphs_agree_to_the_glyph(self) -> None:
        self.assertEqual(
            _non_space_glyphs(_typst_pages()), _non_space_glyphs(_tex_pages())
        )

    def test_typst_draws_a_space_glyph_between_words(self) -> None:
        self.assertGreater(_space_glyphs(_typst_pages()), 0)

    def test_pdftex_draws_none(self) -> None:
        # The control, and the measurement behind the module docstring's
        # claim: not "few", NONE. A TeX engine sets inter-word glue as a
        # position, never as a glyph.
        self.assertEqual(_space_glyphs(_tex_pages()), 0)

    def test_so_typst_words_reach_the_text_layer_separated(self) -> None:
        # End to end through ingest: the role line reads as words. This
        # held BEFORE the gap rule, because Typst drew the spaces; the TeX
        # file's same line is asserted in `tests/test_word_gap_spaces.py`,
        # where the rule that recovers it lives.
        parse = rm_ingest.ingest(TYPST_PDF)
        self.assertIn("Senior Analyst, Example Corp", parse.text)


class TestTypstGeometryIsRead(unittest.TestCase):
    r"""Typst's `#h(1fr)` fills a line to the margin the way TeX's `\hfill` does.

    Same claim as `TestTexGeometryIsRead`, same tolerance, on the other
    engine: both side margins land on the declared inch because the dates
    are pushed flush to the right edge and the body is set from the left
    one. The ragged-right control in the TeX class already shows this is a
    property of the producer and not of every page, so it is not repeated.
    """

    def test_both_side_margins_measure_the_declared_inch(self) -> None:
        margins = rm_margins.page_margins_in(_typst_pages()[0])
        for edge in ("left", "right"):
            with self.subTest(edge=edge):
                self.assertAlmostEqual(
                    margins[edge], DECLARED_MARGIN_IN, delta=JUSTIFIED_TOLERANCE_IN
                )


class TestTypstCidFontsDecode(unittest.TestCase):
    """Identity-H CID subsets, where `ToUnicode` is the only way back to text."""

    def test_every_glyph_decodes_and_the_report_says_so(self) -> None:
        # Through the real pipeline, so the verdict is the one a user sees:
        # a `ToUnicode` table Typst wrote wrongly would surface here as a
        # `broken_font_encoding` violation, and nothing else in the corpus
        # reads a font whose codes are glyph indices rather than characters.
        report = rm_ats_pipeline.build_ats_report(
            TYPST_PDF,
            min_font_size=CONVENTION_PT,
            min_margin_inches=CONVENTION_INCHES,
            check_overrides={},
        )
        rows = {finding.check_id: finding for finding in report.findings}
        self.assertIs(rows["broken_font_encoding"].outcome, Outcome.CLEAN)
        self.assertEqual(report.parsability.extractable_ratio, 1.0)

    def test_the_structural_rows_agree_with_the_tex_fixture(self) -> None:
        # The "agrees on everything structural" claim in the module
        # docstring, gated on the rows a layout engine could plausibly move:
        # the same CV through two engines must read as one column, in one
        # order, with the same blocks found.
        outcomes = {}
        for producer, path in (("typst", TYPST_PDF), ("tex", TEX_PDF)):
            report = rm_ats_pipeline.build_ats_report(
                path,
                min_font_size=CONVENTION_PT,
                min_margin_inches=CONVENTION_INCHES,
                check_overrides={},
            )
            outcomes[producer] = (
                {f.check_id: f.outcome for f in report.findings},
                report.parsability.blocks_found,
            )
        for check_id in ("multi_column", "divergent_reading_order", "image_only_page"):
            with self.subTest(check=check_id):
                self.assertIs(outcomes["typst"][0][check_id], Outcome.CLEAN)
                self.assertIs(outcomes["tex"][0][check_id], Outcome.CLEAN)
        self.assertEqual(outcomes["typst"][1], outcomes["tex"][1])


def _catalog_keys(path: Path) -> set[str]:
    """The names in `path`'s document catalog, read straight through pdfminer.

    Deliberately not through `rm_seams`: no seam function exposes the
    catalog because no check reads it yet. This is a property of the
    committed FILE, pinned so the check that will need it finds its fixture
    still carrying it.
    """
    with path.open("rb") as handle:
        return {str(key) for key in PDFDocument(PDFParser(handle)).catalog}


class TestTypstWritesATaggedPdf(unittest.TestCase):
    """The corpus's only tagged PDF, and its only one with an outline tree.

    Typst emits `/MarkInfo` and a `/StructTreeRoot` -- the structure tags
    a screen reader needs and the DECLARED reading order a parser that
    honors tags follows -- plus an `/Outlines` tree of the headings.
    A future structure-tags check would read exactly these, and until this
    file no fixture in the tree carried any of them. Pinned so a Typst
    upgrade that stops writing them, or a recipe edit that turns them off,
    is noticed before that check is built
    against a fixture that no longer has what it needs.
    """

    def test_the_typst_fixture_carries_tags_and_an_outline(self) -> None:
        keys = _catalog_keys(TYPST_PDF)
        for key in ("MarkInfo", "StructTreeRoot", "Outlines"):
            with self.subTest(key=key):
                self.assertIn(key, keys)

    def test_the_tex_fixture_beside_it_carries_none(self) -> None:
        # Non-vacuousness, and the reason the row is worth a fixture: a
        # plain `pdflatex` document has a catalog of `/Type` and `/Pages`
        # and nothing else, so tags are a property of THIS producer.
        keys = _catalog_keys(TEX_PDF)
        for key in ("MarkInfo", "StructTreeRoot", "Outlines"):
            with self.subTest(key=key):
                self.assertNotIn(key, keys)


if __name__ == "__main__":
    unittest.main()
