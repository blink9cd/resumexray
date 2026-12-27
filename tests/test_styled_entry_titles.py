"""A job title styled as a heading is an ENTRY, not a section — when the section is empty.

The defect the parse-fidelity instrument was built to find, and the first one
it found. `recognize` makes every `Emphasis.HEADING` line a span boundary,
whether or not an alias names it, so a theme that sets each job title in
heading type turns every title into a span of its own. The named section above
then closes on the very next line and bounds NOTHING:

    Work Experience                     <- alias heading, bounds 0 lines
    Charge Nurse, Medical-Surgical      <- emphasis heading, own span
    - a bullet
    Staff Nurse, Step-Down Unit         <- emphasis heading, own span
    - a bullet

Every role is then outside the experience section, so `role_lines` finds none,
`dates_on_every_role` and `reverse_chronological` abstain, and `match` reports
the résumé's real experience as absent. Measured over the layout corpus: 55 of
a 120-document sample recognized an experience section bounding no role lines,
and four themes lost every role that way — all 24 documents of `cora`, 14 of
`class`, 10 of `actual`, 7 of `caffeine`.

**The evidence is structural, and that is what makes it safe.** The signal is
not "this line looks like a job title" — `unrecognized_headings`' own docstring
records that no text-only test separates a creative section title from a styled
job title, and that design rule stands. The signal is that a NAMED section would
bound nothing at all. A résumé does not have empty sections, so a named heading
whose very next line is another heading is not describing an empty section: the
heading below it is subordinate.

**It fires only on that anomaly**, which is what keeps the `SpanOrigin.EMPHASIS`
path intact. A creative heading that follows real content still bounds its own
section, because the section above it is not empty — that case is untouched, and
the tests below pin it in both directions.
"""

from __future__ import annotations

import unittest

from src import rm_sections
from src.rm_model import Emphasis, SpanOrigin

#: The canonical alias table these cases need, keyed as `data/sections.json`
#: keys it. Deliberately tiny: this suite is about the boundary rule, and a
#: real table would make each case's evidence harder to see.
_CANONICAL = {
    "experience": ["experience", "work experience"],
    "education": ["education"],
    "skills": ["skills"],
}


def _spans(lines: list[str], headings: set[int]) -> list[rm_sections.SectionSpan]:
    """Recognize `lines`, with every index in `headings` set in heading type."""
    emphasis = tuple(
        Emphasis.HEADING if index in headings else Emphasis.BODY
        for index in range(len(lines))
    )
    return rm_sections.recognize(lines, _CANONICAL, emphasis=emphasis)


#: The failing shape, reduced: a named section whose every entry title is set
#: as a heading. Line 0 is the identity block, which `recognize` exempts.
_STYLED_TITLES = [
    "Priya Example",
    "Work Experience",
    "Charge Nurse, Medical-Surgical",
    "- Coordinated care plans for a 32-bed unit.",
    "Staff Nurse, Step-Down Unit",
    "- Administered medications across a 5-patient assignment.",
    "Education",
    "B.S.N., Example State University",
]


class TestAStyledEntryTitleDoesNotCloseItsSection(unittest.TestCase):
    """The fix: the named section keeps its entries instead of closing empty."""

    def test_the_named_section_bounds_its_entries(self) -> None:
        spans = _spans(_STYLED_TITLES, {1, 2, 4, 6})
        experience = next(s for s in spans if s.canonical == "experience")
        self.assertEqual((experience.start, experience.end), (1, 6))

    def test_every_styled_title_stays_inside_that_section(self) -> None:
        # Not one span apiece: the whole run of them belongs to the section.
        spans = _spans(_STYLED_TITLES, {1, 2, 4, 6})
        self.assertEqual(
            [(s.canonical, s.name) for s in spans],
            [("experience", "Work Experience"), ("education", "Education")],
        )

    def test_the_following_named_section_is_untouched(self) -> None:
        spans = _spans(_STYLED_TITLES, {1, 2, 4, 6})
        education = next(s for s in spans if s.canonical == "education")
        self.assertEqual((education.start, education.end), (6, 8))

    def test_a_skills_section_listing_styled_group_names_keeps_them(self) -> None:
        # The same shape in the other section the corpus showed it in: the
        # skill GROUP names are set as headings, so `skills` bounded nothing.
        lines = [
            "Priya Example",
            "Skills",
            "Patient Care",
            "medication administration, wound care",
            "Clinical Systems",
            "electronic health records",
        ]
        spans = _spans(lines, {1, 2, 4})
        skills = next(s for s in spans if s.canonical == "skills")
        self.assertEqual((skills.start, skills.end), (1, 6))


class TestTheEmphasisPathIsIntact(unittest.TestCase):
    """A creative heading after real content still bounds its own section."""

    def test_a_creative_heading_below_content_still_bounds_a_section(self) -> None:
        # The case `SpanOrigin.EMPHASIS` exists for, and the one this fix must
        # not take away: the section above it is NOT empty, so nothing about
        # it is anomalous.
        lines = [
            "Priya Example",
            "Work Experience",
            "Charge Nurse -- 2021-2026",
            "- Coordinated care plans.",
            "My Superpowers",
            "- Reads a room.",
        ]
        spans = _spans(lines, {1, 4})
        self.assertEqual(
            [(s.canonical, s.name, s.origin) for s in spans],
            [
                ("experience", "Work Experience", SpanOrigin.ALIAS),
                ("", "My Superpowers", SpanOrigin.EMPHASIS),
            ],
        )

    def test_a_creative_heading_opening_the_document_still_bounds_a_section(
        self,
    ) -> None:
        # No named section precedes it, so there is no empty section and
        # nothing to demote.
        lines = ["Priya Example", "My Superpowers", "- Reads a room."]
        spans = _spans(lines, {1})
        self.assertEqual([s.origin for s in spans], [SpanOrigin.EMPHASIS])

    def test_two_creative_headings_in_a_row_both_still_bound(self) -> None:
        # Neither is preceded by a NAMED section, so the anomaly this reads
        # never arises and both keep their spans -- even though the first
        # bounds nothing, which `unrecognized_headings` is what reports.
        lines = ["Priya Example", "My Superpowers", "My Kryptonite", "- Cake."]
        spans = _spans(lines, {1, 2})
        self.assertEqual([s.name for s in spans], ["My Superpowers", "My Kryptonite"])

    def test_a_blank_line_between_does_not_rescue_the_heading(self) -> None:
        # Layout, not content: a blank line between the section heading and
        # the styled title leaves the section just as empty.
        lines = [
            "Priya Example",
            "Work Experience",
            "",
            "Charge Nurse, Medical-Surgical",
            "- Coordinated care plans.",
        ]
        spans = _spans(lines, {1, 3})
        self.assertEqual([s.canonical for s in spans], ["experience"])

    def test_a_named_section_followed_by_a_NAMED_section_is_untouched(self) -> None:
        # Two alias headings in a row: the first genuinely bounds nothing, and
        # that is a fact about the document this rule has no business hiding.
        lines = ["Priya Example", "Experience", "Education", "B.S.N."]
        spans = _spans(lines, {1, 2})
        self.assertEqual([s.canonical for s in spans], ["experience", "education"])


class TestADemotedTitleIsNotAnUnrecognizedHeading(unittest.TestCase):
    """The advice half: do not tell an applicant to rename a job title.

    `unrecognized_headings` reports an attempted heading that BOUNDS NO
    SECTION, and its stated consequence is that the content "reads as part of
    the section above". Demoting a styled title makes exactly that happen --
    deliberately, and correctly, because the section above is the one it
    belongs to. Left alone, the check then fired on 7 more layout-corpus
    documents and advised renaming their job titles.

    So the check READS the demotion decision rather than re-deriving it, the
    same discipline that has it read `spans` rather than re-deriving what
    bounds a section.
    """

    def _reported(self, lines: list[str], headings: set[int]) -> list[str]:
        emphasis = tuple(
            Emphasis.HEADING if index in headings else Emphasis.BODY
            for index in range(len(lines))
        )
        spans = rm_sections.recognize(lines, _CANONICAL, emphasis=emphasis)
        return rm_sections.unrecognized_headings(
            lines,
            _CANONICAL,
            spans=spans,
            subordinate=rm_sections.subordinate_heading_lines(
                lines, _CANONICAL, emphasis=emphasis
            ),
        )

    def test_a_demoted_all_caps_title_is_not_reported(self) -> None:
        # The contact line is load-bearing: `_identity_lines` exempts the name
        # block only where a contact detail sits in it, so without one the
        # all-caps NAME is itself reported and the case proves nothing.
        lines = [
            "PRIYA EXAMPLE",
            "priya.example@example.com",
            "Work Experience",
            "CHARGE NURSE",
            "- Coordinated care plans.",
        ]
        self.assertEqual(self._reported(lines, {2, 3}), [])

    def test_a_genuinely_unbounded_heading_is_still_reported(self) -> None:
        # The other direction, and the reason this is a narrow exclusion
        # rather than switching the check off inside named sections. Quoted,
        # as the report quotes every heading it names.
        lines = [
            "Priya Example",
            "priya.example@example.com",
            "MY SUPERPOWERS",
            "- Reads a room.",
        ]
        self.assertEqual(self._reported(lines, set()), ['"MY SUPERPOWERS"'])

    def test_the_subordinate_set_names_exactly_the_demoted_lines(self) -> None:
        emphasis = tuple(
            Emphasis.HEADING if index in {1, 2, 4, 6} else Emphasis.BODY
            for index in range(len(_STYLED_TITLES))
        )
        self.assertEqual(
            rm_sections.subordinate_heading_lines(
                _STYLED_TITLES, _CANONICAL, emphasis=emphasis
            ),
            frozenset({2, 4}),
        )

    def test_nothing_is_subordinate_without_the_anomaly(self) -> None:
        lines = ["Priya Example", "My Superpowers", "- Reads a room."]
        emphasis = (Emphasis.BODY, Emphasis.HEADING, Emphasis.BODY)
        self.assertEqual(
            rm_sections.subordinate_heading_lines(lines, _CANONICAL, emphasis=emphasis),
            frozenset(),
        )


class TestWhatTheRuleDeliberatelyLeaves(unittest.TestCase):
    """Its edges, pinned so a later reader does not mistake them for bugs."""

    def test_a_styled_title_below_content_keeps_its_own_span(self) -> None:
        # The rule reads ONE anomaly and does not generalize past it. Where
        # the section has content before the first styled title, the title
        # still opens a span -- the parse is imperfect there and no
        # structural evidence distinguishes it from a creative heading.
        lines = [
            "Priya Example",
            "Work Experience",
            "Charge Nurse -- 2021-2026",
            "Staff Nurse, Step-Down Unit",
            "- Administered medications.",
        ]
        spans = _spans(lines, {1, 3})
        self.assertEqual(len(spans), 2)
        self.assertEqual(spans[1].name, "Staff Nurse, Step-Down Unit")

    def test_no_emphasis_at_all_behaves_exactly_as_before(self) -> None:
        # Every DOCX and plain-text input, and every caller holding only text.
        spans = rm_sections.recognize(_STYLED_TITLES, _CANONICAL)
        self.assertEqual([s.canonical for s in spans], ["experience", "education"])


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
