"""A heading naming two sections resolves to the first, or to neither.

`data/sections.json` had begun enumerating compound headings one at a time --
`education & training`, `honors and awards`, `awards and honors` -- which is
an unbounded list: every pairing of every category is a row nobody will
remember to add. `CERTIFICATIONS & RECOGNITION` was the one that bit, on a
real résumé. It is literally two existing aliases joined by `&`, and because
the whole string was compared it matched nothing, bounded no section, and
dropped three certification lines into the experience span -- where
`dates_on_every_role` then reported them as undated roles.

**EVERY part must match, and that requirement is the whole safety property.**
An "any part matches" rule looked equivalent and is not: an ordinary bullet
like "Education & outreach programs for 200 students" splits into
`education` -- a real alias -- and a phrase that matches nothing, so the
bullet would become a section heading in the middle of EXPERIENCE and
truncate it there. Measured before this was written: that document's
experience span runs 0..4 today and would have been cut at the bullet.

Requiring every part makes the rule unreachable from prose, because prose
always carries a part that names no section. A heading composed entirely of
section names is what a compound heading IS and what a sentence never is.

The cost is deliberate: `SKILLS & INTERESTS` stays unmatched, because
`interests` is no category here. A miss is a warning someone can judge; a
phantom boundary is silent damage, and the project already learned that
asymmetry the hard way when shape-based boundaries were rejected.
"""

from __future__ import annotations

import unittest

from src import rm_ats_loaders, rm_sections
from src.rm_model import Emphasis


def _canonical(heading: str) -> str | None:
    """Which canonical section `heading` resolves to, if any."""
    canonical, _markers, _indent = rm_ats_loaders.load_section_data()
    spans = rm_sections.recognize(
        [heading, "some content"], canonical, emphasis=[Emphasis.BODY] * 2
    )
    return next((s.canonical for s in spans if s.canonical), None)


class TestACompoundHeadingResolves(unittest.TestCase):
    """Both halves name a section, so the heading names one."""

    def test_the_heading_that_prompted_this(self) -> None:
        self.assertEqual(_canonical("CERTIFICATIONS & RECOGNITION"), "certifications")

    def test_the_word_and_works_as_well_as_the_ampersand(self) -> None:
        self.assertEqual(_canonical("HONORS AND AWARDS"), "awards")

    def test_a_slash_works_too(self) -> None:
        self.assertEqual(_canonical("EDUCATION/TRAINING"), "education")

    def test_the_FIRST_part_wins_when_the_halves_differ(self) -> None:
        # `certifications` and `recognition` name different sections, and a
        # line can bound only one span. The heading leads with
        # certifications, so that is what it is taken to name.
        self.assertEqual(_canonical("CERTIFICATIONS & RECOGNITION"), "certifications")
        self.assertEqual(_canonical("RECOGNITION & CERTIFICATIONS"), "awards")


class TestTheEnumeratedCompoundsAreSubsumed(unittest.TestCase):
    """The rows this rule replaces must keep resolving without them."""

    def test_education_and_training(self) -> None:
        self.assertEqual(_canonical("EDUCATION & TRAINING"), "education")

    def test_awards_and_honors_both_ways_round(self) -> None:
        self.assertEqual(_canonical("AWARDS AND HONORS"), "awards")
        self.assertEqual(_canonical("HONORS AND AWARDS"), "awards")


class TestItCannotBeReachedFromProse(unittest.TestCase):
    """The safety property, and the reason for 'every part'."""

    def test_a_bullet_beginning_with_a_section_word_is_not_a_heading(self) -> None:
        # The measured counterexample. Under "any part matches" this bullet
        # becomes an EDUCATION heading and truncates the experience section
        # at line 2; under "every part" it stays a bullet.
        canonical, _m, _i = rm_ats_loaders.load_section_data()
        lines = [
            "EXPERIENCE",
            "Analyst, Example Corp -- 2021-2026",
            "- Education & outreach programs for 200 students.",
            "- Ran the weekly reporting cycle.",
            "SKILLS",
            "Python, SQL",
        ]
        spans = rm_sections.recognize(
            lines, canonical, emphasis=[Emphasis.BODY] * len(lines)
        )
        experience = next(s for s in spans if s.canonical == "experience")
        self.assertEqual((experience.start, experience.end), (0, 4))

    def test_a_half_matching_heading_stays_unmatched(self) -> None:
        # Conservative on purpose: `memberships` names no section here, so
        # the heading is reported rather than guessed at.
        #
        # This case used to be spelled `SKILLS & INTERESTS`, and it stopped
        # being one when `interests` was added to the vocabulary -- which is
        # the rule working, not failing. The heading now resolves to `skills`
        # because BOTH parts name a section. Pinning the rule needs a part
        # that genuinely names nothing, and the example has to be re-chosen
        # whenever the vocabulary grows to cover the old one.
        self.assertIsNone(_canonical("SKILLS & MEMBERSHIPS"))

    def test_a_widened_vocabulary_turns_a_former_miss_into_a_match(self) -> None:
        """The cost `_compound_canonical` documented, now paid off.

        Its docstring named `SKILLS & INTERESTS` as the accepted cost of
        requiring every part to match. That cost was never the rule's -- it
        was the vocabulary's, and naming `interests` settled it with no
        change to the rule at all.
        """
        self.assertEqual(_canonical("SKILLS & INTERESTS"), "skills")

    def test_a_sentence_of_section_words_still_needs_every_part(self) -> None:
        self.assertIsNone(_canonical("Education & my career so far"))


class TestAQualifierComposesWithACompound(unittest.TestCase):
    """A qualified compound resolves, where before each half worked alone.

    `canonical_for` tried three things in order and the third never saw the
    second's work: it computed the unqualified form, tested it as a DIRECT
    alias only, then handed `_compound_canonical` the string with the
    qualifier still on. So both features worked and their combination did
    not -- `SELECTED AWARDS` resolved, `AWARDS & PUBLICATIONS` resolved, and
    `SELECTED AWARDS & PUBLICATIONS` resolved to nothing.

    A compound is exactly where the miss costs most. Every part must match
    for a compound to resolve at all, so one unstripped qualifier on the
    FIRST part fails the whole heading -- and a heading bounding no section
    drops its content into the section above, which is the damage the
    compound work was written to stop in the first place.
    """

    def test_a_qualified_compound_resolves_to_its_first_part(self) -> None:
        self.assertEqual(_canonical("SELECTED AWARDS & PUBLICATIONS"), "awards")

    def test_each_half_already_worked_alone(self) -> None:
        # Pins the shape of the defect: neither feature was broken, only
        # their composition, so a fix to either one alone proves nothing.
        self.assertEqual(_canonical("SELECTED AWARDS"), "awards")
        self.assertEqual(_canonical("AWARDS & PUBLICATIONS"), "awards")

    def test_the_qualifier_is_still_dropped_only_once(self) -> None:
        # The unqualified retry must not become recursive by the back door:
        # `_without_qualifier` drops ONE word, and routing its result through
        # the compound path must not let a second qualifier be stripped.
        self.assertIsNone(_canonical("SELECTED OTHER NONSENSE & PUBLICATIONS"))

    def test_a_qualified_compound_of_prose_still_does_not_resolve(self) -> None:
        # The safety property survives the fix: every part must still name a
        # section, so prose carrying a qualifier stays unreachable.
        self.assertIsNone(
            _canonical("Selected education & outreach programs for 200 students")
        )


class TestSelfDirectedLearningNamesASection(unittest.TestCase):
    """A learning-and-projects heading resolves, and resolves to `projects`.

    Found on a real resume: `SELECTED INDEPENDENT LEARNING & SIDE PROJECTS`
    bounded a span with no NAME, so eight distinctive terms and an
    unexpanded acronym came back attributed to nothing, and
    the since-retired `standard_section_names` warned. `side projects` was
    already an alias;
    `independent learning` named nothing, so "every part must match" refused
    the heading.

    **`projects` rather than `education`, and the reason is behavioral, not
    a matter of which word reads better.** The first part wins where the
    halves differ, so this choice decides how the whole block is graded.
    `education` sits in `ra_acronyms._EXEMPT_SECTIONS` because it holds
    RECORDS -- a degree, a school, dates -- and filing a block of
    accomplishment bullets there suppresses its acronym findings outright.
    A self-directed-learning section is prose bullets, so it wants the
    grading `projects` gets: acronyms scanned, verb openings checked.

    Two aliases, not a family. `continuing education` and `professional
    development` are deliberately absent: both read as formal and
    education-shaped, and enumerating a family is the habit
    `_compound_canonical`'s own docstring exists to break.
    """

    def test_the_heading_that_prompted_this(self) -> None:
        self.assertEqual(
            _canonical("SELECTED INDEPENDENT LEARNING & SIDE PROJECTS"), "projects"
        )

    def test_it_resolves_without_the_qualifier_too(self) -> None:
        self.assertEqual(_canonical("INDEPENDENT LEARNING & SIDE PROJECTS"), "projects")

    def test_each_new_alias_names_projects_on_its_own(self) -> None:
        # If either mapped elsewhere, the first-part-wins rule would file the
        # compound under that other section instead.
        self.assertEqual(_canonical("INDEPENDENT LEARNING"), "projects")
        self.assertEqual(_canonical("SELF-STUDY"), "projects")

    def test_formal_education_wording_is_deliberately_NOT_an_alias(self) -> None:
        # Pins the boundary the docstring argues for: these are education's
        # language, and admitting them would quietly widen what counts as a
        # projects section.
        self.assertIsNone(_canonical("PROFESSIONAL DEVELOPMENT"))
        self.assertIsNone(_canonical("CONTINUING EDUCATION"))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
