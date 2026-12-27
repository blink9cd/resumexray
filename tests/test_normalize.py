"""`rm_normalize` -- the five silent-hazard folds.

Every fold here prevents a WRONG ANSWER rather than an error, which is why
the design contract lists the concrete failure mode alongside each one rather than
leaving it to be discovered later. The ligature test in particular is named
directly after that reasoning: a folding bug there is silent in both
directions at once (a real skill loses credit, a correctly-spelled word gains
a false spelling finding), so it gets its own test rather than being folded
into a general "normalization works" check.

Non-vacuousness was checked by hand for every group here (deliberate
mutation, observing red).
"""

from __future__ import annotations

import unicodedata
import unittest

from src import rm_normalize


class TestNormalize(unittest.TestCase):
    """Each fold prevents a wrong answer, not an error (the specification's own tests, verbatim)."""

    def test_ligature_folds_to_ascii(self) -> None:
        self.assertEqual(rm_normalize.fold_ligatures("identiﬁed"), "identified")

    def test_nfkc_does_not_fold_smart_punctuation(self) -> None:
        # Documenting the verified fact that motivates fold_punctuation existing.
        self.assertNotEqual(unicodedata.normalize("NFKC", "don’t"), "don't")

    def test_fold_punctuation_handles_apostrophes_and_all_three_dashes(self) -> None:
        self.assertEqual(rm_normalize.fold_punctuation("don’t"), "don't")
        self.assertEqual(rm_normalize.fold_punctuation("a–b—c−d"), "a-b-c-d")

    def test_hyphenation_rejoins_only_before_a_lowercase_continuation(self) -> None:
        self.assertEqual(
            rm_normalize.rejoin_hyphenation("engi-\nneering"), "engineering"
        )
        # A real compound at a line break must survive.
        self.assertEqual(
            rm_normalize.rejoin_hyphenation("cross-\nFunctional"), "cross-\nFunctional"
        )

    def test_repeated_page_furniture_is_dropped(self) -> None:
        pages = ["Jane Doe\nPage 1\nExperience...", "Jane Doe\nPage 2\nEducation..."]
        cleaned = rm_normalize.drop_page_furniture(pages)
        self.assertNotIn("Jane Doe", cleaned[1])
        self.assertIn("Education", cleaned[1])

    def test_bullet_identification_covers_glyphs_and_bare_indentation(self) -> None:
        lines = ["• Led a team", "  Managed a budget", "Summary"]
        flags = rm_normalize.identify_bullets(lines, ["•", "-"], 2)
        self.assertEqual(flags, [True, True, False])


class TestFoldPunctuationCoverage(unittest.TestCase):
    """Characters the given test doesn't exercise, and the identity path."""

    def test_curly_double_quotes_fold_to_straight(self) -> None:
        self.assertEqual(rm_normalize.fold_punctuation("“quoted”"), '"quoted"')

    def test_left_single_quote_folds_too(self) -> None:
        self.assertEqual(rm_normalize.fold_punctuation("‘word"), "'word")

    def test_ordinary_ascii_text_passes_through_unchanged(self) -> None:
        self.assertEqual(
            rm_normalize.fold_punctuation("plain text, no folds"),
            "plain text, no folds",
        )


class TestRejoinHyphenationCoverage(unittest.TestCase):
    """Boundaries the given examples don't reach: digits, end-of-text, empty input."""

    def test_a_hyphen_before_a_digit_is_not_rejoined(self) -> None:
        # A digit is neither upper- nor lower-case; treated as "not a lowercase
        # continuation" the same as an uppercase letter would be.
        self.assertEqual(
            rm_normalize.rejoin_hyphenation("model-\n2026"), "model-\n2026"
        )

    def test_a_trailing_hyphen_with_nothing_after_it_is_left_alone(self) -> None:
        self.assertEqual(rm_normalize.rejoin_hyphenation("cut off-\n"), "cut off-\n")

    def test_no_hyphen_break_is_a_no_op(self) -> None:
        self.assertEqual(
            rm_normalize.rejoin_hyphenation("no breaks here"), "no breaks here"
        )


class TestDropPageFurnitureCoverage(unittest.TestCase):
    """Blank-line and single-/no-page edge cases, beyond the given repeated-header test."""

    def test_a_single_page_is_returned_unchanged(self) -> None:
        # Furniture is defined as recurring ACROSS pages; one page has nothing
        # to recur against.
        self.assertEqual(rm_normalize.drop_page_furniture(["Only page"]), ["Only page"])

    def test_no_pages_is_a_no_op(self) -> None:
        self.assertEqual(rm_normalize.drop_page_furniture([]), [])

    def test_a_shared_blank_line_at_the_same_index_is_not_flagged_as_furniture(
        self,
    ) -> None:
        # "Name" recurs at index 0 and IS furniture; the blank line at index 1
        # also recurs but must survive -- flagging a shared blank line would
        # strip real (if empty) structure from every page for no diagnostic
        # value. The surviving leading blank confirms index 1 was left alone.
        pages = ["Name\n\nBody one", "Name\n\nBody two"]
        cleaned = rm_normalize.drop_page_furniture(pages)
        self.assertEqual(cleaned, ["\nBody one", "\nBody two"])

    def test_ragged_page_lengths_do_not_false_positive_on_a_lone_line(self) -> None:
        # Page two has no line at index 2 at all; a line that exists on only
        # ONE page can never be "recurring", so it must survive untouched.
        pages = ["Header\nA\nOnly on page one", "Header\nB"]
        cleaned = rm_normalize.drop_page_furniture(pages)
        self.assertEqual(cleaned, ["A\nOnly on page one", "B"])

    def test_incrementing_page_numbers_are_recognized_as_furniture(self) -> None:
        # "Page 1" / "Page 2" is the design contract's own named example and the
        # single most common real-world case -- an exact-match check alone
        # (the specification's own given test) never catches it, since the two lines
        # are not byte-identical.
        pages = ["Jane Doe\nPage 1\nBody one", "Jane Doe\nPage 2\nBody two"]
        cleaned = rm_normalize.drop_page_furniture(pages)
        self.assertEqual(cleaned, ["Body one", "Body two"])


class TestIdentifyBulletsCoverage(unittest.TestCase):
    """The indent-floor boundary and the blank-line guard, beyond the given example."""

    def test_indentation_exactly_at_the_floor_counts(self) -> None:
        flags = rm_normalize.identify_bullets(["  Item"], [], 2)
        self.assertEqual(flags, [True])

    def test_indentation_one_short_of_the_floor_does_not_count(self) -> None:
        flags = rm_normalize.identify_bullets([" Item"], [], 2)
        self.assertEqual(flags, [False])

    def test_a_deeply_indented_blank_line_is_not_a_bullet(self) -> None:
        # Satisfies the indent floor by column count alone; must not count as a
        # bullet, since there's no content there for a bullet to introduce.
        flags = rm_normalize.identify_bullets(["    "], [], 2)
        self.assertEqual(flags, [False])

    def test_empty_marker_list_still_finds_indentation_bullets(self) -> None:
        flags = rm_normalize.identify_bullets(["    Item"], [], 2)
        self.assertEqual(flags, [True])

    def test_an_indented_bullet_glyph_is_recognized_via_the_stripped_line(self) -> None:
        # Regression: a mutation checking the marker against the RAW line
        # (leading indentation included) instead of the left-stripped line
        # passes every other test here, because indentation alone often ALSO
        # satisfies the indent-floor fallback on its own. indent_min is set
        # higher than the actual indent so the marker match against the
        # STRIPPED text is the only thing that can produce True.
        flags = rm_normalize.identify_bullets(["  • Led a team"], ["•"], 5)
        self.assertEqual(flags, [True])


class TestUnlistedBulletGlyphs(unittest.TestCase):
    """Bullets whose glyph is absent from `data/sections.json`'s marker list.

    That list is a curated allowlist, and a real export routinely yields a
    glyph outside it -- a Wingdings/private-use codepoint, a decorative
    arrow -- while dropping the leading indentation the indent floor would
    otherwise catch. Verified by probe: both the PDF and the DOCX sample
    extract EVERY line at indent 0, so the indent branch is dead on any real
    document and the allowlist is the only thing standing between a bullet
    and being promoted to a role header by `rm_practices._role_candidate_
    lines` -- which is how `dates_on_every_role` came to report 33 roles for
    a resume that has six. Recognizing a marker STRUCTURALLY is the same
    choice `ra_acronyms` already makes over a curated list, for the same
    reason: a hand-written list encodes whatever cases its author happened
    to meet.
    """

    def test_an_unlisted_symbol_opener_is_a_bullet(self) -> None:
        flags = rm_normalize.identify_bullets(["\u25b8 Led a team"], ["\u2022"], 2)
        self.assertEqual(flags, [True])

    def test_a_private_use_glyph_opener_is_a_bullet(self) -> None:
        # How Word exports a Wingdings bullet: a private-use codepoint no
        # allowlist can anticipate.
        line = "\uf0a7 Managed a budget"
        self.assertEqual(rm_normalize.identify_bullets([line], ["\u2022"], 2), [True])

    def test_a_parenthesized_opener_is_not_a_bullet(self) -> None:
        # A role header, not a bullet: brackets and quotes open real content.
        line = "(2015) Analyst, Example Corp"
        self.assertEqual(rm_normalize.identify_bullets([line], ["\u2022"], 2), [False])

    def test_a_symbol_with_no_following_space_is_not_a_bullet(self) -> None:
        # ".NET Developer" opens with punctuation but is a word, not a marker.
        line = ".NET Developer"
        self.assertEqual(rm_normalize.identify_bullets([line], ["\u2022"], 2), [False])

    def test_a_lone_symbol_with_no_content_is_not_a_bullet(self) -> None:
        # A marker introduces something; alone on its line it introduces
        # nothing, matching the blank-line guard one class above.
        self.assertEqual(rm_normalize.identify_bullets(["*"], ["\u2022"], 2), [False])


class TestNormalizeOrchestration(unittest.TestCase):
    """`normalize` itself: not directly tested by the specification's own examples, so its
    contract is pinned here -- it runs every fold above in the order that keeps
    each one correct, and its own marker/indent_min parameters guard hyphen
    rejoining against merging into what is actually a new bullet line.
    """

    def test_runs_ligature_and_punctuation_folds_before_returning(self) -> None:
        text = "identiﬁed don’t"
        result = rm_normalize.normalize(text, markers=["-"], indent_min=2)
        self.assertEqual(result, "identified don't")

    def test_rejoins_hyphenation_when_no_bullet_follows(self) -> None:
        text = "cross-\nfunctional teams"
        result = rm_normalize.normalize(text, markers=["•"], indent_min=2)
        self.assertEqual(result, "crossfunctional teams")

    def test_does_not_rejoin_hyphenation_into_a_new_bullet_line(self) -> None:
        # "o " is a plain-ASCII sub-bullet marker some resumes use, and its
        # own first character IS itself lower-case -- so the base
        # lowercase-continuation rule alone cannot tell "a new bullet that
        # happens to start with a letter" apart from "a genuine word
        # continuation". Only identify_bullets, using the caller's marker
        # set, can, which is the whole reason normalize() accepts
        # markers/indent_min at all (verified: removing this guard from
        # _rejoin_tracked turns this test red without
        # touching any other). A
        # symbol marker like "•" would NOT distinguish this, since "•"
        # itself is already non-lower-case and the base rule alone refuses
        # it -- this test would stay green even with the guard deleted if it
        # used one, which is exactly the vacuous-test trap this project's
        # briefs warn about.
        text = "cross-\no functional teams"
        result = rm_normalize.normalize(text, markers=["o "], indent_min=2)
        self.assertEqual(result, "cross-\no functional teams")

    def test_pages_given_drops_furniture_and_returns_form_feed_joined_text(
        self,
    ) -> None:
        pages = ["Jane Doe\nExperience", "Jane Doe\nEducation"]
        result = rm_normalize.normalize(
            "unused-when-pages-given", pages=pages, markers=["-"], indent_min=2
        )
        self.assertEqual(result, "Experience\fEducation")

    def test_pages_none_uses_the_flat_text_argument(self) -> None:
        result = rm_normalize.normalize(
            "plain text", pages=None, markers=["-"], indent_min=2
        )
        self.assertEqual(result, "plain text")


class TestUndecodableGlyphsAreDropped(unittest.TestCase):
    """pdfminer's `(cid:N)` placeholder is what the EXTRACTOR said, not the document.

    Where a font offers no usable Unicode mapping, one glyph renders as that
    seven-or-more-character literal. Left in, it is a fabricated word in front
    of every stage that reads words -- the spell checker, the term and acronym
    counters, and any whole-line table match, which stops matching the moment
    an icon-font glyph precedes real text.
    """

    def test_the_placeholder_is_removed(self) -> None:
        self.assertEqual(
            rm_normalize.drop_undecodable("(cid:0)EXPERIENCE"), "EXPERIENCE"
        )

    def test_every_occurrence_goes_not_only_the_first(self) -> None:
        self.assertEqual(
            rm_normalize.drop_undecodable("(cid:3)a(cid:41)b(cid:7)"), "ab"
        )

    def test_ordinary_parenthesized_text_is_untouched(self) -> None:
        """The discriminating half: the pattern is pdfminer's, not "any brackets"."""
        for kept in ("(cid)", "(cid:)", "Lead (contract) work", "(2021-2026)"):
            with self.subTest(text=kept):
                self.assertEqual(rm_normalize.drop_undecodable(kept), kept)

    def test_a_line_of_only_placeholders_becomes_empty_not_absent(self) -> None:
        """Line COUNT is load-bearing: a per-line array is indexed against it.

        `RawParse.line_emphasis` is parallel to the document's lines, so a
        vanished line would shift every measurement after it onto the wrong
        text. Folding to an empty line keeps the index space intact.
        """
        folded = rm_normalize.drop_undecodable("a\n(cid:0)(cid:1)\nb")
        self.assertEqual(folded.split("\n"), ["a", "", "b"])

    def test_the_fold_runs_inside_normalize(self) -> None:
        """Pinned at the pipeline entry, not only on the helper.

        The helper being right is worth nothing if nothing calls it -- the
        wiring defect this project has now found more than once.
        """
        result = rm_normalize.normalize(
            "(cid:0)SKILLS", pages=None, markers=["-"], indent_min=2
        )
        self.assertEqual(result, "SKILLS")


if __name__ == "__main__":
    unittest.main()
