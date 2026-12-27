"""A heading BESIDE its body text still bounds a section.

**The defect, stated concretely.** `rm_pdf_lines.reconstruct_page_lines` groups
glyphs into lines by vertical position alone, so a layout that puts a section
heading in a left gutter at the same baseline as its first body row merges the
two into ONE reconstructed line. `rm_section_aliases.canonical_for` then compares
that whole line against the alias table and finds nothing, because the line is
not the heading -- it is the heading followed by a job title. With no size
contrast either, the emphasis route has nothing to promote, and the document
ends with NO section spans at all, so every section-scoped judgment downstream is
degraded -- parsability reports `experience: missing` for a document that plainly has
one, and each check that needs the section abstains.

Measured across a layout corpus of 350 externally-produced documents, 53
produced zero spans for exactly this reason, concentrated in three themes.

**Why geometry and not text.** The seam keeps only `LTChar` leaves and
discards the `LTAnno` objects pdfminer synthesizes for inferred whitespace.
When this fix landed the merged row therefore arrived FUSED --
`EXPERIENCESenior Engineer, ...` -- with no delimiter between the heading and
the body. `rm_geometry.row_text` has since learned to read a wide gap as a
word space, so the row now carries one (`EXPERIENCE Senior Engineer, ...`);
that is still not a heading boundary, because a space cannot tell a heading
from the first word of a sentence. The horizontal gap's WIDTH remains the
signal, and the leading block is what names the heading.

**The threshold is measured, and reuse was tried and refused.**
`rm_trap_measures.MIN_GUTTER_PAGE_SHARE` already answers "how wide counts as
a column gutter", and reusing it looked right -- one definition of a gutter
serving every caller. The corpus said otherwise: a COLUMN gutter is about
half an inch, while the gap between a heading and the body beside it is
smaller, so at 0.06 only 8 of the 53 zero-span documents recovered.
`rm_pdf_lines.HEADING_GAP_PAGE_SHARE` carries the bracket that replaced it --
floor 0.0018 (the widest gap inside a standalone heading), ceiling 0.0353
(the narrowest post-heading gap that must be caught), and a flat corpus
outcome everywhere between.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_ingest, rm_paths, rm_pdf_lines, rm_sections
from src.rm_model import SpanOrigin
from src.rm_seams import PdfChar

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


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


def _canonicals(path: Path) -> list[str]:
    return [span.canonical for span in _spans(path)]


class SideGutterHeadingBoundsASpanTest(unittest.TestCase):
    """The failing shape: a heading in a left gutter beside its first body row."""

    def test_the_document_produces_section_spans_at_all(self) -> None:
        """The corpus symptom: 53 documents produced none, so nothing downstream ran."""
        self.assertNotEqual(_spans(_FIXTURES / "side_gutter_headings.pdf"), [])

    def test_every_side_heading_is_recognized_by_name(self) -> None:
        """Not merely bounded -- NAMED, which is what `standard_section_names` needs."""
        self.assertEqual(
            _canonicals(_FIXTURES / "side_gutter_headings.pdf"),
            ["experience", "education", "skills"],
        )

    def test_a_side_heading_span_claims_the_alias_route(self) -> None:
        """`SpanOrigin.ALIAS`, since the alias table did name it -- via the lead."""
        spans = _spans(_FIXTURES / "side_gutter_headings.pdf")
        self.assertTrue(all(s.origin is SpanOrigin.ALIAS for s in spans))

    def test_the_span_name_is_the_heading_not_the_merged_row(self) -> None:
        """The report must quote `EXPERIENCE`, never the fused 40-character row.

        Reading `name` off the whole line would put a job title and a date
        range into every heading the report prints, and into
        `unrecognized_headings`' quoted output.
        """
        first = _spans(_FIXTURES / "side_gutter_headings.pdf")[0]
        self.assertEqual(first.name.strip(), "EXPERIENCE")

    def test_the_body_text_beside_the_heading_stays_inside_its_span(self) -> None:
        """The merged row holds the section's first body line; the span must cover it."""
        parsed = rm_ingest.ingest_source(_FIXTURES / "side_gutter_headings.pdf")
        lines = parsed.text.splitlines()
        spans = _spans(_FIXTURES / "side_gutter_headings.pdf")
        experience = next(s for s in spans if s.canonical == "experience")
        merged = lines[experience.start]
        self.assertIn("Senior Engineer", merged)
        self.assertLess(experience.start, experience.end)


class StackedControlIsUnaffectedTest(unittest.TestCase):
    """The control: identical words at an identical size, heading ABOVE its body."""

    def test_the_control_names_the_same_sections(self) -> None:
        """Geometry is the ONLY difference, so the two documents must agree."""
        self.assertEqual(
            _canonicals(_FIXTURES / "stacked_headings.pdf"),
            _canonicals(_FIXTURES / "side_gutter_headings.pdf"),
        )

    def test_the_control_needs_no_geometry_to_be_recognized(self) -> None:
        """Passing NO leads leaves the stacked document exactly as it always was.

        This is what pins that the fixture text itself is recognizable, so a
        failure in its sibling is attributable to position and nothing else.
        """
        parsed = rm_ingest.ingest_source(_FIXTURES / "stacked_headings.pdf")
        spans = rm_sections.recognize(parsed.text.splitlines(), _canonical())
        self.assertEqual(
            [s.canonical for s in spans], ["experience", "education", "skills"]
        )


class RecognizeReadsLeadsTest(unittest.TestCase):
    """`recognize`'s new optional parallel sequence, unit-level."""

    CANONICAL = {"experience": ["experience"], "skills": ["skills"]}

    def test_a_lead_naming_a_section_bounds_a_span(self) -> None:
        spans = rm_sections.recognize(
            ["EXPERIENCEAcme Corp", "a bullet"],
            self.CANONICAL,
            leads=["EXPERIENCE", None],
        )
        self.assertEqual(
            [(s.canonical, s.start, s.end) for s in spans], [("experience", 0, 2)]
        )

    def test_a_lead_naming_nothing_bounds_nothing(self) -> None:
        """Exact alias matching is the safety property: a date column names no section."""
        spans = rm_sections.recognize(
            ["2019-2026Senior Engineer"], self.CANONICAL, leads=["2019-2026"]
        )
        self.assertEqual(spans, [])

    def test_no_leads_reproduces_the_alias_only_behavior_exactly(self) -> None:
        """Every text-only caller, every DOCX and every plain-text document."""
        lines = ["EXPERIENCEAcme Corp", "a bullet"]
        self.assertEqual(rm_sections.recognize(lines, self.CANONICAL), [])

    def test_a_shorter_leads_sequence_abstains_rather_than_misaligning(self) -> None:
        """A sequence that does not cover `lines` has SHIFTED indices, not missing ones."""
        spans = rm_sections.recognize(
            ["prose", "EXPERIENCEAcme Corp"], self.CANONICAL, leads=["EXPERIENCE"]
        )
        self.assertEqual(spans, [])

    def test_the_whole_line_still_wins_where_it_matches(self) -> None:
        """A standalone heading is matched as it always was, lead or no lead."""
        spans = rm_sections.recognize(
            ["Experience", "Acme"], self.CANONICAL, leads=["Experience", None]
        )
        self.assertEqual(spans[0].name, "Experience")


class ReconstructedLineLeadTextTest(unittest.TestCase):
    """`rm_pdf_lines` reports the leading gutter-separated block, or None."""

    @staticmethod
    def _char(text: str, x0: float, y0: float = 700.0) -> PdfChar:
        return {
            "text": text,
            "size": 10.0,
            "x0": x0,
            "y0": y0,
            "x1": x0 + 6.0,
            "y1": y0 + 10.0,
            "cap_y1": y0 + 10.0,
            "fill": None,
            "font": "Helvetica",
        }

    def test_a_row_split_by_a_wide_gap_reports_its_leading_block(self) -> None:
        chars = [self._char("A", 72.0), self._char("B", 78.0), self._char("C", 300.0)]
        lines = rm_pdf_lines.reconstruct_page_lines(chars, minimum_gutter=12.24)
        self.assertEqual(lines[0].lead_text, "AB")
        # The gutter reads as a word space now (`rm_geometry.WORD_GAP_EM`),
        # so the merged row is no longer the fused `ABC` the module docstring
        # describes; the LEAD text is still what names the heading.
        self.assertEqual(lines[0].text, "AB C")

    def test_an_ordinary_row_reports_no_lead(self) -> None:
        """Inter-word spacing is not a gutter, so a normal line has one block."""
        chars = [self._char("A", 72.0), self._char("B", 78.0), self._char("C", 84.0)]
        lines = rm_pdf_lines.reconstruct_page_lines(chars, minimum_gutter=12.24)
        self.assertIsNone(lines[0].lead_text)


if __name__ == "__main__":  # pragma: no cover - unittest CLI entry point
    unittest.main()
