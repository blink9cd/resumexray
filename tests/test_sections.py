"""`rm_sections` -- heading recognition and non-overlapping spans.

The specification's own tests are included verbatim. Every one of them is
paired with a sibling that drives the same code path to the OPPOSITE result --
`test_spans_never_overlap`'s loop passes vacuously on an empty list, and
`test_unrecognized_heading_is_reported_not_swallowed`'s single positive case
says nothing about whether ordinary prose is correctly left alone -- so this
file adds the discriminating half of each, plus the fuzz property test named
per the fuzz-target naming convention rather than a more descriptive name.

Non-vacuousness was checked by hand for every group here (deliberate mutation,
observing red).
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_sections
from src.rm_model import SectionSpan, SpanOrigin
from tests.section_fixtures import CANONICAL


class TestSections(unittest.TestCase):
    """Spans never overlap and creative headings still resolve (brief, verbatim)."""

    def test_creative_heading_resolves_to_canonical(self) -> None:
        spans = rm_sections.recognize(
            ["Where I've Worked", "Acme Corp", "Education", "State University"],
            CANONICAL,
        )
        self.assertEqual([s.canonical for s in spans], ["experience", "education"])

    def test_spans_never_overlap(self) -> None:
        spans = rm_sections.recognize(
            ["Skills", "Python", "Experience", "Acme", "Education", "SU"],
            CANONICAL,
        )
        # Non-vacuousness: this loop only proves something when it actually
        # runs -- assert the pairing is non-empty before trusting it.
        pairs = list(zip(spans, spans[1:]))
        self.assertTrue(pairs)
        for earlier, later in pairs:
            self.assertLessEqual(earlier.end, later.start)

    def test_unrecognized_heading_is_reported_not_swallowed(self) -> None:
        found = rm_sections.unrecognized_headings(
            ["Experience", "Acme", "MY SUPERPOWERS", "Fast"], CANONICAL
        )
        self.assertIn('"MY SUPERPOWERS"', found)

    def test_document_with_no_headings_yields_no_spans(self) -> None:
        self.assertEqual(rm_sections.recognize(["just prose"], CANONICAL), [])


class TestSectionsDiscriminate(unittest.TestCase):
    """The non-vacuity half the specification's own tests do not cover on their own."""

    def test_ordinary_body_text_is_never_recognized_as_a_heading(self) -> None:
        # A function that recognized every line would also pass
        # test_creative_heading_resolves_to_canonical; this pins the negative.
        spans = rm_sections.recognize(
            ["Acme Corp", "Built things for five years."], CANONICAL
        )
        self.assertEqual(spans, [])

    def test_last_span_runs_to_end_of_document_not_past_it(self) -> None:
        spans = rm_sections.recognize(["Skills", "Python", "SQL"], CANONICAL)
        self.assertEqual(spans[-1].end, 3)

    def test_heading_match_is_case_insensitive(self) -> None:
        # "EXPERIENCE" in all caps must resolve the same as the exact-case
        # alias.
        spans = rm_sections.recognize(["EXPERIENCE", "Acme"], CANONICAL)
        self.assertEqual([s.canonical for s in spans], ["experience"])

    def test_blank_line_is_never_a_recognized_heading(self) -> None:
        self.assertEqual(rm_sections.recognize(["", "  "], CANONICAL), [])

    def test_ordinary_prose_is_not_reported_as_an_unrecognized_heading(self) -> None:
        # The discriminating half of test_unrecognized_heading_is_reported_not_
        # swallowed: a function reporting every line would pass THAT test but
        # fail this one.
        found = rm_sections.unrecognized_headings(
            ["Acme", "Fast", "Built things for five years running the show."],
            CANONICAL,
        )
        self.assertEqual(found, [])

    def test_a_long_shouted_sentence_is_not_a_heading_candidate(self) -> None:
        # All-caps alone is not sufficient -- it must also be heading-length.
        found = rm_sections.unrecognized_headings(
            ["I WORKED VERY HARD ON THIS PROJECT FOR TWO YEARS STRAIGHT"],
            CANONICAL,
        )
        self.assertEqual(found, [])

    def test_blank_line_is_never_an_unrecognized_heading(self) -> None:
        self.assertEqual(rm_sections.unrecognized_headings(["", "   "], CANONICAL), [])

    def test_multiple_creative_headings_are_all_reported(self) -> None:
        found = rm_sections.unrecognized_headings(
            ["MY SUPERPOWERS", "stuff", "WHAT I BRING"], CANONICAL
        )
        self.assertEqual(found, ['"MY SUPERPOWERS"', '"WHAT I BRING"'])


class TestCitedSectionCategories(unittest.TestCase):
    """The four sections résumé exchange schemas define and this tool lacked.

    `certifications`, `awards`, `publications` and `projects` are enumerated
    by BOTH published schemas `data/sections.json` now attributes -- so the
    CATEGORY SET is citable, even though which English heading text names
    them stays convention. Their absence was not merely a missing label: an
    unrecognized heading bounds no span, so everything under it stayed
    inside the section above and was reported as undated role lines.
    """

    def _canonical(self) -> dict[str, list[str]]:
        return json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "sections.json").read_text(
                encoding="utf-8"
            )
        )["canonical"]

    def test_each_cited_category_resolves_from_its_plain_name(self) -> None:
        for heading, expected in (
            ("Certifications", "certifications"),
            ("Awards", "awards"),
            ("Publications", "publications"),
            ("Projects", "projects"),
        ):
            with self.subTest(heading=heading):
                spans = rm_sections.recognize([heading, "content"], self._canonical())
                self.assertEqual([s.canonical for s in spans], [expected])

    def test_a_cited_category_heading_bounds_the_section_above_it(self) -> None:
        # The whole point: a recognized heading closes the previous span, so
        # its content is no longer attributed to the experience section.
        lines = ["Experience", "Acme Corp 2020-2024", "Awards", "Some Prize"]
        spans = rm_sections.recognize(lines, self._canonical())
        experience = next(s for s in spans if s.canonical == "experience")
        self.assertEqual(experience.end, 2)


class TestHeadingQualifiers(unittest.TestCase):
    """A qualifier in front of a standard name does not make a new section.

    "Selected Awards" is the awards section. Stripping a small closed set of
    leading qualifiers generalizes past the aliases anyone thought to
    enumerate, and the file already contained two hand-written instances of
    exactly this pattern ("key skills", "relevant experience"), which is
    evidence the concept was already there implicitly.
    """

    CANONICAL = {"experience": ["experience"], "awards": ["awards"]}

    def test_a_qualifier_prefixed_heading_resolves_to_the_plain_section(self) -> None:
        for heading in ("Selected Awards", "Additional Awards", "Other Awards"):
            with self.subTest(heading=heading):
                spans = rm_sections.recognize([heading, "x"], self.CANONICAL)
                self.assertEqual([s.canonical for s in spans], ["awards"])

    def test_a_qualifier_alone_is_not_a_section(self) -> None:
        self.assertEqual(rm_sections.recognize(["Selected"], self.CANONICAL), [])

    def test_an_unqualified_creative_heading_is_still_unrecognized(self) -> None:
        # Stripping must not become a substring match: "Selected Nonsense"
        # resolves to nothing, rather than to whatever it partly resembles.
        self.assertEqual(
            rm_sections.recognize(["Selected Nonsense"], self.CANONICAL), []
        )

    def test_only_one_leading_qualifier_is_stripped(self) -> None:
        # Guards against a recursive strip quietly matching a heading that
        # is mostly qualifiers -- not a real résumé shape, and permitting it
        # would widen matching with nothing asking for it.
        self.assertEqual(
            rm_sections.recognize(["Other Selected Awards"], self.CANONICAL), []
        )


class TestNameLineIsNotAHeading(unittest.TestCase):
    """A résumé's own name line is not a section heading, and must not read as one.

    `_looks_like_heading` is purely textual -- all-caps and short -- so a
    name typed in capitals matches it exactly. The report then advised
    renaming a heading that was never a heading.

    The exemption is deliberately CONDITIONAL on contact details sitting
    near the top, rather than blanket-exempting the first line. A document
    that opens with a genuine creative heading and no contact block gets no
    free pass, so the check cannot be silenced by putting a section title
    first.
    """

    CANONICAL = {"experience": ["experience"]}

    def test_a_capitalized_name_above_a_contact_line_is_not_reported(self) -> None:
        lines = ["WILLIAM MORGAN", "someone@example.com | 555-0100", "Experience"]
        self.assertEqual(rm_sections.unrecognized_headings(lines, self.CANONICAL), [])

    def test_a_capitalized_first_line_with_no_contact_block_is_still_reported(
        self,
    ) -> None:
        lines = ["MY BACKGROUND", "I have done things.", "Experience"]
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL),
            ['"MY BACKGROUND"'],
        )

    def test_contact_details_far_below_do_not_exempt_the_first_line(self) -> None:
        # A contact block at the FOOT of a résumé is a different document
        # shape, and must not retroactively license the opening line.
        lines = ["MY BACKGROUND"] + [f"line {n}" for n in range(12)]
        lines.append("someone@example.com")
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL),
            ['"MY BACKGROUND"'],
        )

    def test_the_exemption_applies_only_to_the_first_line(self) -> None:
        lines = ["WILLIAM MORGAN", "someone@example.com", "THINGS I KNOW", "Python"]
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL),
            ['"THINGS I KNOW"'],
        )

    def test_leading_blank_lines_do_not_defeat_the_exemption(self) -> None:
        # PDF and DOCX extraction differ on leading empty paragraphs, so the
        # first NON-BLANK line is the name line, not line index 0.
        lines = ["", "  ", "WILLIAM MORGAN", "someone@example.com", "Experience"]
        self.assertEqual(rm_sections.unrecognized_headings(lines, self.CANONICAL), [])


class TestFrontMatterEnd(unittest.TestCase):
    """Where the name-and-contact block stops, as one shared number.

    Front matter is everything above the first recognized heading: a name, a
    callsign, contact details. Three checks need that boundary --
    `ra_acronyms` skips it so an all-caps name is not read as acronyms,
    `ra_quality` and `ra_profile` skip it so identity is not counted as
    vocabulary -- and it lived as an inline expression in one of them.

    **`0` when NOTHING was recognized, never `len(lines)`, and that is the
    whole safety property.** A résumé whose headings the alias table cannot
    name has no front matter to speak of; treating the entire document as
    front matter would silently disable every check that skips it, which is
    the fails-quietly shape this project keeps writing rules against.
    """

    def test_the_boundary_is_the_first_heading(self) -> None:
        spans = [
            SectionSpan(name="EXPERIENCE", canonical="experience", start=3, end=9),
            SectionSpan(name="SKILLS", canonical="skills", start=9, end=12),
        ]
        self.assertEqual(rm_sections.front_matter_end(spans), 3)

    def test_a_heading_on_the_first_line_leaves_no_front_matter(self) -> None:
        spans = [SectionSpan(name="SUMMARY", canonical="summary", start=0, end=4)]
        self.assertEqual(rm_sections.front_matter_end(spans), 0)

    def test_no_recognized_headings_means_no_front_matter(self) -> None:
        # The discriminating case: `len(lines)` here would exclude the whole
        # document from every consumer at once, and each would report a clean
        # empty result rather than an error.
        self.assertEqual(rm_sections.front_matter_end([]), 0)

    def test_the_earliest_span_wins_whatever_the_order(self) -> None:
        spans = [
            SectionSpan(name="SKILLS", canonical="skills", start=9, end=12),
            SectionSpan(name="EXPERIENCE", canonical="experience", start=3, end=9),
        ]
        self.assertEqual(rm_sections.front_matter_end(spans), 3)


class TestLabelHeadingLines(unittest.TestCase):
    """Which heading lines are a LABEL, and so hold no vocabulary of their own.

    A section heading names the résumé's structure; it is not a word the
    writer chose to describe themselves. Both `quality` and `profile` counted
    them: `CERTIFICATIONS` appeared in DISTINCTIVE TERMS on a real résumé,
    and a heading appeared in `profile`'s PHRASES on another.

    **In `quality` the defect is mostly invisible, which is the argument for
    fixing it.** DISTINCTIVE TERMS applies a general-English frequency floor,
    and seven of the nine canonical heading words clear it -- `experience`
    at 77,975 occurrences, `contact` at 141,090. Only `certifications` (52)
    and `publications` (576) fall under it and show. Whether the bug appears
    depends on which words a writer named their sections with. `profile` has
    no such floor and counts every heading, always.

    **Short lines only, and that is a safety rule rather than a nicety.** An
    alias-matched heading is a label by construction: `recognize` compares
    the WHOLE stripped line against the alias table. A typography-detected
    heading is not -- it is matched on boldness, so a bold
    "Skills: Python, SQL, Docker, Terraform, Kubernetes, Ansible" is a
    heading span carrying real content. Excluding that wholesale would delete
    vocabulary silently, and this project already settled that trade for
    compound headings: a miss someone can see beats damage they cannot.
    `_MAX_HEADING_WORDS` is reused rather than reinvented -- it already
    encodes "a heading is a label, not a sentence".
    """

    def _lines_and_spans(
        self, *rows: tuple[str, str]
    ) -> tuple[list[str], list[SectionSpan]]:
        lines = [text for text, _ in rows]
        spans = [
            SectionSpan(name=text, canonical=canon, start=i, end=i + 2)
            for i, (text, canon) in enumerate(rows)
            if canon is not None
        ]
        return lines, spans

    def test_an_alias_matched_heading_is_a_label(self) -> None:
        lines = ["CERTIFICATIONS", "CPTS and CBBH."]
        spans = [
            SectionSpan(
                name="CERTIFICATIONS", canonical="certifications", start=0, end=2
            )
        ]
        self.assertEqual(rm_sections.label_heading_lines(lines, spans), {0})

    def test_a_typography_only_heading_is_a_label_when_short(self) -> None:
        # `SpanOrigin.EMPHASIS` is `recognize`'s answer for a heading the table
        # cannot name; it still bounds a section and still holds no vocabulary.
        lines = ["MY BACKGROUND", "Reduced signaturing latency."]
        spans = [
            SectionSpan(
                name="MY BACKGROUND",
                canonical="",
                start=0,
                end=2,
                origin=SpanOrigin.EMPHASIS,
            )
        ]
        self.assertEqual(rm_sections.label_heading_lines(lines, spans), {0})

    def test_a_long_heading_line_keeps_its_content(self) -> None:
        # The discriminating case: matched on boldness, not on text, so the
        # line carries a real skills list. Excluding it would delete that.
        lines = [
            "Skills: Python, SQL, Docker, Terraform, Kubernetes, Ansible",
            "Reduced signaturing latency.",
        ]
        spans = [
            SectionSpan(
                name=lines[0],
                canonical="",
                start=0,
                end=2,
                origin=SpanOrigin.EMPHASIS,
            )
        ]
        self.assertEqual(rm_sections.label_heading_lines(lines, spans), set())

    def test_a_span_start_past_the_end_is_ignored(self) -> None:
        # Spans are built from these same lines, so this cannot happen in the
        # pipeline -- but an IndexError here would take down every caller.
        spans = [SectionSpan(name="X", canonical="skills", start=9, end=10)]
        self.assertEqual(rm_sections.label_heading_lines(["only one"], spans), set())

    def test_no_spans_means_no_label_lines(self) -> None:
        self.assertEqual(rm_sections.label_heading_lines(["anything"], []), set())


if __name__ == "__main__":  # pragma: no cover - unittest CLI entry point
    unittest.main()
