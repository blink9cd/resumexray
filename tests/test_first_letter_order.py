"""A row is read LEFT TO RIGHT, whatever each glyph's baseline box does.

**The defect, stated concretely.** Glyphs are grouped into visual rows by a
coarse y-tolerance, which is right: per-character baseline jitter inside one
drawn line is well under a point while consecutive lines sit a whole leading
apart. The ORDER inside a grouped row was then taken from the same key --
`(-y0, x0)`, baseline before position -- so a row whose glyphs do not all
share a `y0` was re-sorted into y-bands instead of being read across.

Glyphs on one visual line stop sharing a `y0` as soon as they stop sharing a
SIZE. `pdfminer` gives an `LTChar` a `y0` of `baseline + descent * size`, so
a heading whose opening capital is set larger -- an ordinary `::first-letter`
stylesheet rule -- puts that capital's box a fraction of a point BELOW its
neighbors'. Under the old key it sorted last, and `EXPERIENCE` extracted as
`XPERIENCEE`.

**Measured across the 350-document layout corpus**: 1165 of 13078 rows
(8.91%) read differently once ordered left to right, spread across 204 of 350
documents and 12 themes -- not one theme's quirk. Concrete cases, every one an
improvement:

    'ORKXPERIENCEEngineering Manager...W E' -> 'WORK EXPERIENCEEngineering Manager...'
    'TO2018-01-08  2020-09-08'              -> '2018-01-08 TO 2020-09-08'
    ' ABOUT CONTACT<icon><icon>'            -> '<icon> ABOUT<icon> CONTACT'

**What this suite does NOT cover.** Grouping is unchanged, and one sampled
corpus row (theme `actual`) is two visual lines over-grouped into a single
row, baselines 0.97pt apart, garbled under either ordering. That is a
question about the row TOLERANCE, not about the order inside a row, and is
deliberately left standing.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_geometry, rm_ingest, rm_paths, rm_pdf_lines, rm_seams, rm_sections
from src.rm_seams import PdfChar

_FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The gutter share `rm_ingest` passes in production, so these tests exercise
#: the real policy rather than an invented one. A point value, not a share:
#: `reconstruct_page_lines` takes points and leaves the page arithmetic to
#: its caller.
_LETTER_WIDTH = 612.0
_MINIMUM_GUTTER = _LETTER_WIDTH * rm_pdf_lines.HEADING_GAP_PAGE_SHARE


def _char(text: str, *, x0: float, y0: float, size: float = 10.0) -> PdfChar:
    """One glyph at an exact position, with everything else held constant.

    Hand-built rather than read from a file because the ordering question is
    answerable from two numbers, and a synthetic row can put a glyph a
    quarter of a point out of line -- finer than any drawn document this
    project can generate.

    Each glyph is a full em wide, so the callers' ten-point spacing lays
    them out CONTIGUOUS: this suite asks in what order a row reads, and a
    half-em gap between its letters would now read as three words
    (`rm_geometry.WORD_GAP_EM`), which is a different question.
    """
    return PdfChar(
        text=text,
        x0=x0,
        x1=x0 + size,
        y0=y0,
        y1=y0 + size,
        cap_y1=y0 + size,
        size=size,
        font="Helvetica",
        fill=(0.0, 0.0, 0.0),
    )


def _canonical() -> dict[str, list[str]]:
    payload = json.loads(
        rm_paths.data_file("sections.json").read_text(encoding="utf-8")
    )
    return payload["canonical"]


def _spans(path: Path) -> list[rm_sections.SectionSpan]:
    """Recognize `path`'s spans exactly as the three pipelines do."""
    parsed = rm_ingest.ingest_source(path)
    return rm_sections.recognize(
        parsed.text.splitlines(),
        _canonical(),
        emphasis=parsed.line_emphasis,
        leads=parsed.line_lead_text,
    )


def _rows(path: Path) -> list[str]:
    """Every reconstructed row's text, page one, through the real seam."""
    pages, _ = rm_seams.read_pdf(path)
    return [
        rm_geometry.row_text(row)[0] for row in rm_geometry.text_rows(pages[0]["chars"])
    ]


class RowOrderIgnoresTheBaselineBoxTest(unittest.TestCase):
    """`rm_geometry.text_rows`: within one grouped row, `x0` decides, alone."""

    def test_a_lower_glyph_on_the_same_row_still_reads_in_position_order(self) -> None:
        # The unit statement of the defect: the leading glyph sits a fraction
        # of a point lower, exactly as an oversized initial capital does.
        row = rm_geometry.text_rows(
            [
                _char("C", x0=10.0, y0=99.1),
                _char("O", x0=20.0, y0=100.0),
                _char("N", x0=30.0, y0=100.0),
            ]
        )[0]
        self.assertEqual(rm_geometry.row_text(row)[0], "CON")

    def test_a_higher_leading_glyph_reads_in_position_order_too(self) -> None:
        # The mirror case, so a fix that merely REVERSED the y key would
        # fail here rather than pass both: order must not depend on y at all.
        row = rm_geometry.text_rows(
            [
                _char("C", x0=10.0, y0=100.9),
                _char("O", x0=20.0, y0=100.0),
                _char("N", x0=30.0, y0=100.0),
            ]
        )[0]
        self.assertEqual(rm_geometry.row_text(row)[0], "CON")

    def test_glyphs_further_apart_than_the_tolerance_are_still_two_rows(self) -> None:
        # The guard on the half that must NOT change: grouping is untouched,
        # so a real second line stays a second row and is not swept into the
        # first by an x-only sort.
        rows = rm_geometry.text_rows(
            [_char("A", x0=10.0, y0=100.0), _char("B", x0=20.0, y0=90.0)]
        )
        self.assertEqual([rm_geometry.row_text(r)[0] for r in rows], ["A", "B"])

    def test_rows_still_read_top_to_bottom(self) -> None:
        # The other half of the grouping contract: the ROW sequence is still
        # y-descending even though order INSIDE a row no longer is.
        rows = rm_geometry.text_rows(
            [_char("B", x0=10.0, y0=90.0), _char("A", x0=10.0, y0=100.0)]
        )
        self.assertEqual([rm_geometry.row_text(r)[0] for r in rows], ["A", "B"])


class ReconstructedLinesShareThatOrderTest(unittest.TestCase):
    """`rm_pdf_lines.reconstruct_page_lines` reads a row the same way, by reusing it."""

    def _texts(self, chars: list[PdfChar]) -> list[str]:
        return [
            line.text
            for line in rm_pdf_lines.reconstruct_page_lines(
                chars, minimum_gutter=_MINIMUM_GUTTER
            )
        ]

    def test_a_lower_leading_glyph_reads_in_position_order(self) -> None:
        self.assertEqual(
            self._texts(
                [
                    _char("C", x0=10.0, y0=99.1),
                    _char("O", x0=20.0, y0=100.0),
                    _char("N", x0=30.0, y0=100.0),
                ]
            ),
            ["CON"],
        )

    def test_it_agrees_with_text_rows_glyph_for_glyph(self) -> None:
        # The claim that makes ONE fix legitimate for TWO call sites. Both
        # modules' docstrings already cross-reference each other; this is
        # what stops the two drifting apart again.
        chars = [
            _char("C", x0=10.0, y0=99.1),
            _char("O", x0=20.0, y0=100.0),
            _char("N", x0=30.0, y0=100.0),
            _char("X", x0=10.0, y0=80.0),
        ]
        self.assertEqual(
            self._texts(chars),
            [rm_geometry.row_text(row)[0] for row in rm_geometry.text_rows(chars)],
        )

    def test_an_empty_page_still_reconstructs_nothing(self) -> None:
        self.assertEqual(self._texts([]), [])


class FirstLetterHeadingsReadCorrectlyTest(unittest.TestCase):
    """The drawn fixture: a real PDF whose headings carry a split initial capital."""

    def test_the_headings_are_not_scrambled(self) -> None:
        rows = _rows(_FIXTURES / "first_letter_headings.pdf")
        self.assertIn("EXPERIENCE", rows)
        self.assertNotIn("XPERIENCEE", rows)

    def test_every_heading_reads_correctly_not_just_the_first(self) -> None:
        rows = _rows(_FIXTURES / "first_letter_headings.pdf")
        for heading in ("EXPERIENCE", "EDUCATION", "SKILLS"):
            self.assertIn(heading, rows)

    def test_the_document_produces_named_section_spans(self) -> None:
        """The downstream symptom: a scrambled heading matches no alias at all."""
        self.assertEqual(
            [
                span.canonical
                for span in _spans(_FIXTURES / "first_letter_headings.pdf")
            ],
            ["experience", "education", "skills"],
        )

    def test_the_split_capital_really_does_sit_lower(self) -> None:
        """Pins that the fixture still carries the condition under test.

        Without this, a regenerated fixture that lost the size contrast would
        leave every assertion above passing for the wrong reason -- the same
        vacuous-green shape `PRINCIPLES_AND_LESSONS.md` records under
        "Testing discipline".
        """
        pages, _ = rm_seams.read_pdf(_FIXTURES / "first_letter_headings.pdf")
        heading = next(
            row
            for row in rm_geometry.text_rows(pages[0]["chars"])
            if rm_geometry.row_text(row)[0] in {"EXPERIENCE", "XPERIENCEE"}
        )
        offsets = {round(char["y0"], 4) for char in heading}
        self.assertEqual(len(offsets), 2)
        self.assertAlmostEqual(max(offsets) - min(offsets), 0.9315, places=3)


class SingleRunControlIsUnaffectedTest(unittest.TestCase):
    """The control: identical words, one size, so no ordering can disturb them."""

    def test_the_control_reads_the_same_headings(self) -> None:
        rows = _rows(_FIXTURES / "single_run_headings.pdf")
        for heading in ("EXPERIENCE", "EDUCATION", "SKILLS"):
            self.assertIn(heading, rows)

    def test_the_pair_names_the_same_sections(self) -> None:
        """The split capital is the ONLY difference, so the two must agree."""
        self.assertEqual(
            [s.canonical for s in _spans(_FIXTURES / "first_letter_headings.pdf")],
            [s.canonical for s in _spans(_FIXTURES / "single_run_headings.pdf")],
        )


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
