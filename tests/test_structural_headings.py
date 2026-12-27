"""Structural heading detection: typography bounds a section where the alias table cannot.

**The defect, stated concretely.** `rm_sections.recognize` matches only the
alias table, and that match is already case-insensitive -- so "Professional
Experience" and "Education" are recognized today whatever their case. The
victim is a heading matching NO alias:

- `mixed_case_headings`: "Core Skills" bounds nothing, so the `education`
  span runs to end-of-document and swallows it. And because "Core Skills" is
  not `isupper()`, `unrecognized_headings` does not report it either --
  misattributed AND invisible.
- `messy_resume`: "MY BACKGROUND" and "THINGS I KNOW" are the louder half.
  They ARE reported, being upper case, but still bound nothing.

Typography is the signal that fixes both, and both format seams already carry
it and discard it.

**The threshold is measured, not chosen.** `simple_resume`'s name and contact
sit at x1.09 over its body and are NOT headings; the weakest true heading in
the corpus is x1.18. `_HEADING_RATIO` sits at 1.15, biased so that a
near-threshold document is MISSED rather than mis-bounded -- because an
unrecognized heading now BOUNDS a span, so a false positive truncates a
section while a false negative merely leaves today's behavior standing.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_ingest, rm_paths, rm_sections
from src.rm_model import Emphasis

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"


def _canonical() -> dict[str, list[str]]:
    payload = json.loads(
        rm_paths.data_file("sections.json").read_text(encoding="utf-8")
    )
    return payload["canonical"]


def _spans(path: Path) -> list[rm_sections.SectionSpan]:
    parsed = rm_ingest.ingest_source(path)
    return rm_sections.recognize(
        parsed.text.splitlines(), _canonical(), emphasis=parsed.line_emphasis
    )


def _names(path: Path) -> list[str]:
    return [span.name.strip() for span in _spans(path)]


class UnaliasedHeadingBoundsASpanTest(unittest.TestCase):
    """A heading the alias table does not know still bounds its own section."""

    def test_core_skills_bounds_a_span_it_previously_did_not(self) -> None:
        """The silent case: no alias, not upper case, content swallowed by `education`."""
        self.assertIn("Core Skills", _names(_FIXTURES / "mixed_case_headings.pdf"))

    def test_the_education_span_no_longer_runs_to_end_of_document(self) -> None:
        """The companion, and the actual defect: education used to swallow what followed."""
        spans = _spans(_FIXTURES / "mixed_case_headings.pdf")
        education = next(s for s in spans if s.canonical == "education")
        core_skills = next(s for s in spans if s.name.strip() == "Core Skills")
        self.assertEqual(education.end, core_skills.start)

    def test_an_unaliased_heading_carries_no_canonical_name(self) -> None:
        """It bounds a section without claiming to BE one -- there is no alias to name it."""
        span = next(
            s
            for s in _spans(_FIXTURES / "mixed_case_headings.pdf")
            if s.name.strip() == "Core Skills"
        )
        self.assertEqual(span.canonical, "")

    def test_the_upper_case_unaliased_headings_bound_spans_too(self) -> None:
        """`messy_resume`'s reported-but-unbounding headings, now bounding."""
        names = _names(_SAMPLES / "messy_resume.pdf")
        self.assertIn("MY BACKGROUND", names)
        self.assertIn("THINGS I KNOW", names)


class NegativeCaseTest(unittest.TestCase):
    """The measured negative: emphasis alone must not make a heading."""

    def test_a_slightly_larger_contact_line_is_not_a_heading(self) -> None:
        """`simple_resume`'s name and contact sit at x1.09 and bound nothing.

        The companion to every positive above. A detector that flags any line
        larger than the modal body passes all of those and fails this one.
        """
        names = _names(_SAMPLES / "simple_resume.pdf")
        self.assertNotIn("Jordan Example", names)
        self.assertTrue(all("@example.com" not in name for name in names))


class CrossFormatConvergenceTest(unittest.TestCase):
    """DOCX style/size and PDF glyph size must yield the SAME sections.

    Compared on NAMES AND ORDER, never on line indices. The committed samples
    were authored so both formats have equal line counts, but a real document
    has no such property -- so an index comparison would pass here and mean
    nothing in the field.
    """

    def test_direct_formatted_docx_agrees_with_its_pdf(self) -> None:
        self.assertEqual(
            _names(_FIXTURES / "mixed_case_headings.pdf"),
            _names(_FIXTURES / "mixed_case_headings.docx"),
        )

    def test_a_named_style_docx_finds_the_same_headings(self) -> None:
        """`styled_headings.docx` carries its size on the STYLE, not on any run.

        Every `run.font.size` is None there, so a run-size-only reader sees a
        document with no emphasis at all and finds nothing.
        """
        self.assertEqual(
            _names(_FIXTURES / "styled_headings.docx"),
            _names(_FIXTURES / "mixed_case_headings.pdf"),
        )


class PlainTextAbstainsTest(unittest.TestCase):
    """A format with no typography says UNKNOWN, and UNKNOWN is not BODY."""

    def test_plain_text_lines_are_unknown_not_body(self) -> None:
        parsed = rm_ingest.ingest_source(_SAMPLES / "sample_job.txt")
        # Asserted BEFORE the all(): an empty array satisfies all() vacuously,
        # so without this the test would keep passing if the text path stopped
        # emitting emphasis altogether.
        self.assertEqual(len(parsed.line_emphasis), len(parsed.text.splitlines()))
        self.assertTrue(
            all(e is Emphasis.UNKNOWN for e in parsed.line_emphasis),
            "a format carrying no typography must not assert BODY",
        )

    def test_no_emphasis_argument_keeps_the_alias_only_behavior(self) -> None:
        """A caller holding only text gets exactly today's spans, not fewer."""
        parsed = rm_ingest.ingest_source(_FIXTURES / "mixed_case_headings.pdf")
        without = rm_sections.recognize(parsed.text.splitlines(), _canonical())
        self.assertEqual(
            [s.name.strip() for s in without],
            ["Professional Experience", "Education"],
        )


if __name__ == "__main__":
    unittest.main()
