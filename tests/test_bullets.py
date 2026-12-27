"""`rm_bullets` -- rejoining a wrapped bullet with its continuation lines.

**The defect this module exists to fix.** `rm_normalize.identify_bullets`
flags only the line carrying the bullet MARKER, so a bullet that wraps onto a
second rendered line contributes one line and silently drops the rest. That
is not a cosmetic miscount: `identify_bullets`' own docstring says a bullet it
misses "is not merely uncounted, it is promoted to a role", and
`rm_practices._role_candidate_lines` is literally "non-blank, non-bullet lines
under a heading". A continuation line is both.

Measured on this project's own corpus before any code was written, because a
rule with no true positive anywhere is the hole the semantic tier shipped
with. Of O*NET's 18,838 task statements -- professionally-edited,
verb-initial fragments, the same register as a resume bullet -- **11,673
(62%) exceed 80 characters and therefore wrap**, so this is the majority case
on a real document, not an edge.

**Why the join rule is "the continuation starts with a lowercase letter".**
Two rules were measured against that corpus, wrapped at 72/88/100 columns:

    starts lowercase              99.6% of real continuations   <- chosen
    previous line lacks a period  100.0% of real continuations

The second has perfect recall and is unusable. A resume whose bullets carry
no terminal punctuation at all has no bullet ending in a period, so that rule
absorbs the line after EVERY bullet -- including the next role header -- and
destroys role detection on exactly the documents the terminal-punctuation
check exists to serve. It is also circular with that check. The first rule
absorbs a role header only if the role header itself begins lowercase, and
**0 of 8,049 O*NET job titles do**.

The 0.4% it misses are continuations wrapping onto a capitalized word. That
miss leaves the previous (broken) behavior standing for one line, which is
the correct direction: `rm_emphasis` took the same bias deliberately, since a
false positive invents structure while a false negative merely fails to find
it.

Per this suite's standing discipline every positive assertion is paired with
a companion proving the opposite result from the same code path. The
load-bearing pair is `test_a_lowercase_line_after_a_bullet_is_joined` against
`test_a_role_header_after_a_bullet_is_not_joined`: both are non-bullet lines
directly after a bullet, and only one is absorbed, so an implementation that
joins every following line passes the first and FAILS the second.
"""

from __future__ import annotations

import unittest

from src import rm_bullets
from src.rm_model import SectionSpan

#: One role, one wrapped bullet, one unwrapped bullet. Line 2's continuation
#: is line 3; line 4 stands alone.
_WRAPPED = (
    "EXPERIENCE",
    "Senior Analyst, Example Corp -- 2021-2024",
    "- Led a migration of 40 reporting pipelines across four business units,",
    "cutting the nightly refresh time by 30% and retiring two schedulers.",
    "- Mentored 4 junior analysts.",
)
_WRAPPED_BULLETS = (False, False, True, False, True)
_WRAPPED_SPANS = (
    SectionSpan(name="EXPERIENCE", canonical="experience", start=0, end=5),
)
_HEADINGS = frozenset({0})


class ContinuationFlags(unittest.TestCase):
    """The predicate every consumer shares, so no two can drift apart."""

    def test_a_lowercase_line_after_a_bullet_is_joined(self) -> None:
        flags = rm_bullets.continuation_flags(
            _WRAPPED, _WRAPPED_BULLETS, heading_lines=_HEADINGS
        )
        self.assertTrue(flags[3], "the wrapped continuation must be recognized")

    def test_a_role_header_after_a_bullet_is_not_joined(self) -> None:
        """The companion: same shape, capitalized, and it must NOT be absorbed.

        This is the pair that makes the suite meaningful. A rule that joins
        every non-bullet line after a bullet passes the test above and fails
        here, taking role detection with it.
        """
        lines = (
            "EXPERIENCE",
            "- Built 3 forecasting models that improved accuracy by 18%.",
            "Data Analyst, Example Labs -- 2018-2021",
        )
        flags = rm_bullets.continuation_flags(
            lines, (False, True, False), heading_lines=frozenset({0})
        )
        self.assertFalse(flags[2], "a role header must never be absorbed")

    def test_a_bullet_line_is_never_a_continuation(self) -> None:
        flags = rm_bullets.continuation_flags(
            _WRAPPED, _WRAPPED_BULLETS, heading_lines=_HEADINGS
        )
        self.assertFalse(flags[2])
        self.assertFalse(flags[4])

    def test_a_heading_is_never_a_continuation_even_if_lowercase(self) -> None:
        """A lowercase heading is still a heading; the span bounds win.

        Without this guard the lowercase rule would swallow a heading that
        happens to be set in lower case, which is a structural error rather
        than a miscount.
        """
        lines = ("- Built 3 models.", "skills")
        joined = rm_bullets.continuation_flags(
            lines, (True, False), heading_lines=frozenset({1})
        )
        self.assertFalse(joined[1])
        loose = rm_bullets.continuation_flags(
            lines, (True, False), heading_lines=frozenset()
        )
        self.assertTrue(loose[1], "without the guard the same line IS absorbed")

    def test_a_continuation_chains_across_several_wrapped_lines(self) -> None:
        lines = (
            "- Led a migration of 40 pipelines across four business units,",
            "cutting the nightly refresh time by 30% while retiring two",
            "legacy schedulers that had run unchanged since 2011.",
        )
        flags = rm_bullets.continuation_flags(lines, (True, False, False))
        self.assertEqual(flags, (False, True, True))

    def test_a_blank_line_ends_the_bullet(self) -> None:
        """A blank line breaks the chain, so prose below is not absorbed."""
        lines = ("- Built 3 models,", "", "cutting refresh time by 30%.")
        flags = rm_bullets.continuation_flags(lines, (True, False, False))
        self.assertEqual(flags, (False, False, False))

    def test_a_lowercase_line_with_no_bullet_above_it_is_not_a_continuation(
        self,
    ) -> None:
        flags = rm_bullets.continuation_flags(
            ("summary of work", "more prose here"), (False, False)
        )
        self.assertEqual(flags, (False, False))

    def test_a_continuation_opening_on_a_capital_is_missed_deliberately(self) -> None:
        """The documented 0.4%: a miss leaves prior behavior, never invents it."""
        lines = ("- Migrated the reporting stack to the new", "Oracle warehouse.")
        flags = rm_bullets.continuation_flags(lines, (True, False))
        self.assertFalse(flags[1])


class LogicalBullets(unittest.TestCase):
    """The joined view `quality` measures, built on the shared predicate."""

    def test_a_wrapped_bullet_is_returned_as_one_bullet(self) -> None:
        found = rm_bullets.logical_bullets(
            _WRAPPED, _WRAPPED_BULLETS, heading_lines=_HEADINGS
        )
        self.assertEqual(len(found), 2)
        self.assertIn("retiring two schedulers.", found[0].text)
        self.assertIn("40 reporting pipelines", found[0].text)

    def test_the_joined_text_matches_the_unwrapped_original(self) -> None:
        """Wrapping must be invisible: same content, same bullet text."""
        unwrapped = (
            "EXPERIENCE",
            "Senior Analyst, Example Corp -- 2021-2024",
            "- Led a migration of 40 reporting pipelines across four business "
            "units, cutting the nightly refresh time by 30% and retiring two "
            "schedulers.",
            "- Mentored 4 junior analysts.",
        )
        flat = rm_bullets.logical_bullets(
            unwrapped, (False, False, True, True), heading_lines=_HEADINGS
        )
        wrapped = rm_bullets.logical_bullets(
            _WRAPPED, _WRAPPED_BULLETS, heading_lines=_HEADINGS
        )
        self.assertEqual([b.text for b in flat], [b.text for b in wrapped])

    def test_each_bullet_reports_the_line_range_it_covers(self) -> None:
        found = rm_bullets.logical_bullets(
            _WRAPPED, _WRAPPED_BULLETS, heading_lines=_HEADINGS
        )
        self.assertEqual((found[0].start, found[0].end), (2, 4))
        self.assertEqual((found[1].start, found[1].end), (4, 5))

    def test_a_document_with_no_bullets_yields_none(self) -> None:
        self.assertEqual(
            rm_bullets.logical_bullets(("SUMMARY", "Prose."), (False, False)), ()
        )

    def test_the_marker_is_stripped_from_the_joined_text(self) -> None:
        found = rm_bullets.logical_bullets(("- Built 3 models.",), (True,))
        self.assertEqual(found[0].text, "Built 3 models.")


if __name__ == "__main__":  # pragma: no cover - unittest CLI entry point
    unittest.main()
