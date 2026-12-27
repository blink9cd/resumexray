"""Homoglyphs: a token mixing Unicode scripts spells right and matches no keyword.

A Cyrillic `а`, `е`, `о`, `р`, `с` or a Greek `ο` inside an otherwise-Latin
word renders identically to a reader and is a different code point to every
keyword matcher, so `рython` (U+0440 CYRILLIC SMALL LETTER ER) is not
`python` to a machine. It arrives by copy-paste out of a web page as often
as by deliberate evasion, and either way the token silently matches nothing.

**An `ats` check, not a `quality` one, and the reasons are recorded here
because the specification asked for the argument.** The consequence is what a
MACHINE can match, which is `ats`'s question; it holds on every format,
since every format has a text layer; and it must run whatever language the
document is in -- `quality` abstains on a non-English résumé, which would
switch a homoglyph check off exactly where a Cyrillic letter is likeliest.

The rules, each pinned below:

* a token is a maximal run of letters (Unicode category L*) with combining
  marks (M*) attached; digits, apostrophes, hyphens and punctuation end a
  token, so `α-helix`, `O'Neill` and `Web3` never mix anything;
* a letter's script is the first word of its Unicode name (`LATIN`,
  `CYRILLIC`, `GREEK`...); a combining mark contributes no script;
* a token is reported when its letters span more than one script and one
  of them is Latin; a wholly non-Latin token is a foreign word, not a
  homoglyph, and a wholly Latin one is ordinary;
* the characters named are those of the token's MINORITY script(s) -- the
  substituted ones -- as `U+XXXX NAME`, so a Latin `s` planted in a
  Cyrillic word is named just as a Cyrillic `р` planted in a Latin one is;
* every occurrence is reported with its 1-based line, since a reader needs
  where, and `unicodedata` alone answers all of it -- no new dependency.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from pathlib import Path

from src import rm_ats_pipeline, rm_scripts, rm_traps
from src.rm_model import AtsFinding, MixedScriptToken, Severity
from src.rm_seams import PdfPage
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _is_pass,
    _page_with_black_text,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_CYRILLIC_ER = "р"
_CYRILLIC_ES = "с"
_GREEK_ALPHA = "α"
_GREEK_OMICRON = "ο"
_COMBINING_ACUTE = "́"
_MODIFIER_APOSTROPHE = "\u02bc"
_FI_LIGATURE = "ﬁ"


def _find(*lines: str) -> list[MixedScriptToken]:
    return rm_scripts.find_mixed_script_tokens(lines)


class TestFindMixedScriptTokens(unittest.TestCase):
    """The pure finder, rule by rule."""

    def test_a_cyrillic_letter_in_a_latin_word_is_named_by_code_point(self) -> None:
        found = _find(f"Skills: {_CYRILLIC_ER}ython, docker")
        self.assertEqual(
            found,
            [
                MixedScriptToken(
                    token=f"{_CYRILLIC_ER}ython",
                    line_number=1,
                    foreign=("U+0440 CYRILLIC SMALL LETTER ER",),
                )
            ],
        )

    def test_ordinary_latin_text_is_clean(self) -> None:
        self.assertEqual(_find("Built a data pipeline in Python and Go."), [])

    def test_micro_sign_unit_survives_full_ats_pipeline_without_false_positive(
        self,
    ) -> None:
        report = rm_ats_pipeline.build_ats_report(
            "Alex Rivera\nalex@example.com | 555-010-2020\n\n"
            "EXPERIENCE\n"
            "Process Engineer (2021 - Present)\n"
            "- Calibrated 5\u00b5m wafer lithography tolerances.\n"
        )
        row = next(f for f in report.findings if f.check_id == "mixed_script_tokens")
        self.assertTrue(_is_pass(row))

    def test_a_wholly_non_latin_word_is_a_foreign_word_not_a_homoglyph(self) -> None:
        self.assertEqual(_find("Языки: python, английский"), [])

    def test_a_hyphenated_greek_letter_is_two_tokens_and_clean(self) -> None:
        text = f"Modelled the {_GREEK_ALPHA}-helix fold"  # spelling: allow[modelled] invented résumé text, spelled as a British writer would
        self.assertEqual(_find(text), [])

    def test_a_greek_letter_fused_into_a_latin_word_is_reported(self) -> None:
        found = _find(f"{_GREEK_ALPHA}helix")
        self.assertEqual(found[0].foreign, ("U+03B1 GREEK SMALL LETTER ALPHA",))

    def test_digits_and_apostrophes_end_a_token(self) -> None:
        # Each of these would mix nothing even if the halves were different
        # scripts, because the non-letter between them ends the token.
        self.assertEqual(_find("3D O'Neill Web3 x86_64 don't"), [])
        self.assertEqual(_find(f"IT-{_CYRILLIC_ES}пециалист"), [])

    def test_the_minority_script_is_the_one_named(self) -> None:
        # A Latin `s` planted in a Cyrillic word: the Cyrillic letters are
        # the majority, so the Latin one is the substitution.
        found = _find("sпециалист")
        self.assertEqual(found[0].foreign, ("U+0073 LATIN SMALL LETTER S",))

    def test_every_minority_character_is_named_once_in_order(self) -> None:
        # Two Cyrillic letters in a Latin word, one of them twice: named in
        # first-appearance order, each once.
        word = f"{_CYRILLIC_ER}yth{_GREEK_OMICRON}n{_CYRILLIC_ER}"
        found = _find(word)
        self.assertEqual(
            found[0].foreign,
            ("U+0440 CYRILLIC SMALL LETTER ER", "U+03BF GREEK SMALL LETTER OMICRON"),
        )

    def test_a_modifier_letter_apostrophe_contributes_no_script(self) -> None:
        # U+02BC is a LETTER by category (Lm) and belongs to no script; some
        # browser themes emit it as the apostrophe in a contraction, so
        # every "I've" and "don't" on four of 354 rendered documents read as
        # a Latin word mixed with a "MODIFIER" script before this was pinned.
        self.assertEqual(
            _find(f"I{_MODIFIER_APOSTROPHE}ve don{_MODIFIER_APOSTROPHE}t"), []
        )

    def test_the_ordinal_indicators_are_latin_and_the_micro_sign_is_no_script(
        self,
    ) -> None:
        # Three Latin-1 letters whose Unicode names do not start with their
        # script: the masculine and feminine ordinal indicators (Latin, in
        # "Nº" and "1ª") and the micro sign (no script, in "µm"). On the real
        # corpus they were 12 of the 12 documents reported before this was
        # measured, and the only ones.
        self.assertEqual(_find("N\u00ba 12 1\u00aa 5\u00b5m"), [])

    def test_a_combining_mark_contributes_no_script(self) -> None:
        self.assertEqual(_find(f"caf{'e' + _COMBINING_ACUTE}"), [])

    def test_a_latin_ligature_is_latin(self) -> None:
        self.assertEqual(_find(f"{_FI_LIGATURE}nance"), [])

    def test_each_occurrence_is_reported_with_its_line(self) -> None:
        word = f"{_CYRILLIC_ER}ython"
        found = _find("Summary", f"Expert in {word}", "", f"Taught {word} to teams")
        self.assertEqual([t.line_number for t in found], [2, 4])
        self.assertEqual([t.token for t in found], [word, word])

    def test_case_is_kept_as_written(self) -> None:
        found = _find(f"{_CYRILLIC_ER.upper()}YTHON")
        self.assertEqual(found[0].token, f"{_CYRILLIC_ER.upper()}YTHON")
        self.assertEqual(found[0].foreign, ("U+0420 CYRILLIC CAPITAL LETTER ER",))


class TestMixedScriptRow(unittest.TestCase):
    """The CHECKS row, through `detect_traps`, on every format."""

    def _row(
        self, tokens: Sequence[MixedScriptToken], pages: Sequence[PdfPage] | None
    ) -> AtsFinding:
        rows = {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=None if pages is None else _agreeing_stream_texts(pages),
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=tokens,
                engine_texts=None if pages is None else _agreeing_engine_texts(pages),
                structure=None if pages is None else UNTAGGED,
            )
        }
        return rows["mixed_script_tokens"]

    def test_no_mixed_token_is_a_measured_pass(self) -> None:
        self.assertTrue(_is_pass(self._row([], _page_with_black_text())))

    def test_a_mixed_token_is_quoted_with_its_code_point_and_line(self) -> None:
        token = MixedScriptToken(
            token=f"{_CYRILLIC_ER}ython",
            line_number=12,
            foreign=("U+0440 CYRILLIC SMALL LETTER ER",),
        )
        row = self._row([token], _page_with_black_text())
        self.assertFalse(_is_pass(row))
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual((row.observed, row.threshold, row.unit), (1, 0, "token"))
        self.assertIn(f"{_CYRILLIC_ER}ython", row.message)
        self.assertIn("U+0440 CYRILLIC SMALL LETTER ER", row.message)
        self.assertIn("line 12", row.message)

    def test_the_check_measures_on_a_pageless_format_too(self) -> None:
        # Every format has a text layer, so unlike the geometry traps this
        # one never abstains for want of pages.
        row = self._row([], None)
        self.assertTrue(row.applicable)
        self.assertTrue(_is_pass(row))


class TestHomoglyphFixture(unittest.TestCase):
    """The committed plain-text fixture: the clean résumé with ONE letter substituted."""

    def test_the_fixture_reports_exactly_the_planted_letter(self) -> None:
        report = rm_ats_pipeline.build_ats_report(
            _FIXTURES / "homoglyph_resume.txt",
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        row = {f.check_id: f for f in report.findings}["mixed_script_tokens"]
        self.assertFalse(_is_pass(row))
        self.assertEqual(row.observed, 1)
        self.assertIn("U+0440 CYRILLIC SMALL LETTER ER", row.message)
        self.assertIn(f"{_CYRILLIC_ER}ython", row.message)

    def test_the_clean_twin_reports_no_mixed_token(self) -> None:
        # The negative: the same words with no substitution.
        report = rm_ats_pipeline.build_ats_report(
            _FIXTURES / "clean_resume.txt",
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        row = {f.check_id: f for f in report.findings}["mixed_script_tokens"]
        self.assertTrue(_is_pass(row))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
