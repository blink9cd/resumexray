"""The two-engine trap: where two independent PDF text extractors disagree.

`divergent_reading_order` reads a PDF twice with the SAME engine and reports
the disagreement between its two readings. Two INDEPENDENT engines
disagreeing is stronger evidence of the same thing: where pdfminer's reading
and pypdf's reading produce different WORDS from a page -- a word fused to
its neighbor across an undrawn space, a heading's enlarged initial split
off, a glyph one decodes and the other emits as a control byte -- a third
parser nobody has seen will differ there too, and where they agree the file
is unambiguous. `rm_trap_engines.engines_trap` reports that disagreement as
the share of words both engines read (the same `2M/T` ratio the
reading-order row renders, so the two rows read alike) plus the words each
engine read alone, quoted, so an applicant can see WHICH words are
ambiguous. It never claims which engine is right: the disagreement is the
finding.

**Words, not word order.** A browser draws text in DOM order, pypdf follows
the content stream and the tool's seam reads geometric rows, so the two
readings differ in ORDER on almost every themed page -- and
`divergent_reading_order` already reports that. Measured over the layout
corpus, an order-sensitive ratio had a median of 0.916; the word-multiset
ratio has a median of 1.0, and what remains below it is exactly the list
above. A reordering therefore scores 1.0 here, and a test says so.

**Normalization decides whether the number means anything.** Both readings
pass through `rm_normalize`'s folds (ligatures, smart punctuation,
hyphenation) and are split on whitespace before comparison, so a ratio
below 1.0 is a disagreement about which words are there and never about
how an engine spells a ligature or wraps a line. The suite pins each fold
from the comparison's own side.

Five states, each pinned against its neighbors so no two collapse:

* no second reading at all (a DOCX, plain text)  -> not measured, format reason;
* the second engine could not read the file      -> not measured, saying so;
* both engines read no text                      -> not measured, no-text reason;
* the engines agree                              -> a measured PASS, ratio shown;
* the engines disagree past the measured line    -> the trap fires, words quoted.

The seam half (`rm_seams.read_pdf_pypdf_texts`) is pinned here too: it runs
under the same three resource caps the other two PDF parses do, because a
second parser is a second resource cost.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from pathlib import Path

from src import rm_ats_pipeline, rm_ingest, rm_seams, rm_trap_engines, rm_traps
from src.rm_model import AtsFinding, Outcome, Severity
from src.rm_pdf_limits import PdfLimitExceeded, PdfLimits
from src.rm_seams import PdfPage
from src.rm_trap_engines import EngineTexts, PageDivergence
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_stream_texts,
    _page_with_black_text,
)
from tests.test_docx_undeclared_margins import CONVENTION_INCHES
from tests.test_producer_point_tolerance import CONVENTION_PT

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The check under test, named once.
CHECK = "divergent_engines"

#: A page both engines read the same way; the same words in another order
#: (the reading-order row's business, not this one's); and the same page
#: with every pair of words fused across an undrawn space -- far below any
#: threshold the corpus could justify.
_ORDERED = "alpha beta gamma delta epsilon zeta eta theta"
_SCRAMBLED = "theta eta zeta epsilon delta gamma beta alpha"
_FUSED = "alphabeta gammadelta epsilonzeta etatheta"


class TestNormalizationBeforeComparison(unittest.TestCase):
    """A difference in spelling a ligature or wrapping a line is not a disagreement."""

    def _similarity(self, primary: str, secondary: str) -> float:
        (page,) = rm_trap_engines.compare_engines([primary], [secondary])
        return page.similarity

    def test_identical_text_scores_one(self) -> None:
        self.assertEqual(self._similarity(_ORDERED, _ORDERED), 1.0)

    def test_a_ligature_is_folded_before_comparing(self) -> None:
        self.assertEqual(self._similarity("ﬁnance oﬃce", "finance office"), 1.0)

    def test_smart_punctuation_is_folded_before_comparing(self) -> None:
        self.assertEqual(
            self._similarity("don’t “quote” – dash", 'don\'t "quote" - dash'),
            1.0,
        )

    def test_a_hyphenated_line_break_is_rejoined_before_comparing(self) -> None:
        self.assertEqual(
            self._similarity("engi-\nneering team", "engineering team"), 1.0
        )

    def test_whitespace_shape_does_not_count(self) -> None:
        self.assertEqual(
            self._similarity("alpha  beta\n\ngamma", "alpha beta gamma"), 1.0
        )

    def test_a_dropped_word_space_IS_a_disagreement(self) -> None:
        # The TeX case: one engine reads the gap before a right-aligned date
        # as a space and the other fuses the words. A third parser could do
        # either, which is exactly the ambiguity being measured.
        (page,) = rm_trap_engines.compare_engines(
            ["Acme Corp 2021-2026"], ["Acme Corp2021-2026"]
        )
        self.assertEqual(page.similarity, 2 * 1 / (3 + 2))
        self.assertEqual(page.only_primary, ("Corp", "2021-2026"))
        self.assertEqual(page.only_secondary, ("Corp2021-2026",))

    def test_a_reordering_is_the_reading_order_rows_business_not_this_ones(
        self,
    ) -> None:
        # The same words in another order are the same words. Measured over
        # the layout corpus, order alone moved the median from 1.0 to 0.916,
        # and `divergent_reading_order` already reports it.
        (page,) = rm_trap_engines.compare_engines([_ORDERED], [_SCRAMBLED])
        self.assertEqual(page.similarity, 1.0)
        self.assertEqual(page.only_primary, ())
        self.assertEqual(page.only_secondary, ())

    def test_fused_words_score_low_and_name_the_words(self) -> None:
        (page,) = rm_trap_engines.compare_engines([_ORDERED], [_FUSED])
        self.assertEqual(page.similarity, 0.0)
        self.assertEqual(page.only_primary, tuple(_ORDERED.split()))
        self.assertEqual(page.only_secondary, tuple(_FUSED.split()))
        self.assertEqual(page.page, 1)

    def test_a_repeated_word_counts_as_many_times_as_it_is_short(self) -> None:
        (page,) = rm_trap_engines.compare_engines(["and and and"], ["and"])
        self.assertEqual(page.similarity, 2 * 1 / (3 + 1))
        self.assertEqual(page.only_primary, ("and", "and"))


class TestPagesArePairedHonestly(unittest.TestCase):
    """A page one engine never returned is a page the engines disagree on entirely."""

    def test_both_engines_empty_on_a_page_yields_no_comparison(self) -> None:
        self.assertEqual(rm_trap_engines.compare_engines(["", "  \n"], ["", ""]), [])

    def test_a_page_missing_from_one_engine_scores_zero(self) -> None:
        pages = rm_trap_engines.compare_engines([_ORDERED, _ORDERED], [_ORDERED])
        self.assertEqual([page.page for page in pages], [1, 2])
        self.assertEqual(pages[1].similarity, 0.0)

    def test_page_numbers_follow_document_order_past_skipped_pages(self) -> None:
        pages = rm_trap_engines.compare_engines(["", _ORDERED], ["", _FUSED])
        self.assertEqual([page.page for page in pages], [2])


class TestQuotingTheDifferences(unittest.TestCase):
    """What the applicant is shown: which reading has which words, capped, printable."""

    def _quoted(self, primary: tuple[str, ...], secondary: tuple[str, ...]) -> str:
        return rm_trap_engines.quote_differences(
            PageDivergence(1, 0.5, primary, secondary)
        )

    def test_both_sides_are_named_for_which_reading_they_are(self) -> None:
        quoted = self._quoted(("EXPERIENCE",), ("E", "XPERIENCE"))
        self.assertIn('this tool\'s reading has "EXPERIENCE"', quoted)
        self.assertIn('second engine\'s reading has "E", "XPERIENCE"', quoted)

    def test_a_side_with_nothing_of_its_own_is_left_out(self) -> None:
        quoted = self._quoted((), ("Corp2021-2026",))
        self.assertNotIn("this tool", quoted)
        self.assertIn('"Corp2021-2026"', quoted)

    def test_the_count_is_capped_and_the_remainder_counted(self) -> None:
        many = tuple(f"word{n}" for n in range(9))
        quoted = self._quoted(many, ())
        self.assertEqual(quoted.count('"word'), rm_trap_engines.MAX_QUOTED_WORDS)
        self.assertIn(f"(+{9 - rm_trap_engines.MAX_QUOTED_WORDS} more)", quoted)

    def test_a_long_word_is_truncated(self) -> None:
        long = "KafkaKubernetesTerraformPrometheusS3GoRustJavaPythonScala"
        quoted = self._quoted((long,), ())
        self.assertNotIn(long, quoted)
        self.assertIn("…", quoted)

    def test_control_characters_are_replaced_not_printed(self) -> None:
        # `broken_encoding.pdf`: pypdf spells an undecodable glyph as the raw
        # byte, and a report must not carry control characters.
        quoted = self._quoted((), ("\x01\x02", "\x00"))
        self.assertNotIn("\x01", quoted)
        self.assertNotIn("\x00", quoted)
        self.assertIn("�", quoted)


class _TrapsCase(unittest.TestCase):
    """Shared driver: the two-engine row for a page list and a pair of readings."""

    def _row(
        self,
        texts: EngineTexts | None,
        *,
        pages: Sequence[PdfPage] | None = None,
    ) -> AtsFinding:
        if pages is None and texts is not None:
            pages = _page_with_black_text()
        rows = {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=None if pages is not None else False,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts(pages),
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=(),
                engine_texts=texts,
                structure=None if pages is None else UNTAGGED,
            )
        }
        return rows[CHECK]


class TestTheFiveStates(_TrapsCase):
    """Each pair of readings produces its own row, and no two rows collapse."""

    def test_no_second_reading_is_not_measured_with_the_format_reason(self) -> None:
        row = self._row(None)
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertIn("format", row.message)
        self.assertEqual(row.configured_severity, SHIPPED_SEVERITIES[CHECK])

    def test_an_unreadable_second_engine_is_not_measured_saying_so(self) -> None:
        row = self._row(EngineTexts(primary=[_ORDERED], secondary=None))
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertIn("second", row.message.lower())
        self.assertNotIn("format", row.message)

    def test_no_text_on_either_side_is_not_measured_with_the_no_text_reason(
        self,
    ) -> None:
        row = self._row(EngineTexts(primary=[""], secondary=[""]))
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertIn("No text", row.message)
        self.assertIsNone(row.observed)

    def test_agreeing_engines_are_a_measured_pass_showing_the_ratio(self) -> None:
        row = self._row(EngineTexts(primary=[_ORDERED], secondary=[_SCRAMBLED]))
        self.assertIs(row.outcome, Outcome.CLEAN)
        self.assertEqual(row.configured_severity, Severity.INFO)
        self.assertEqual(row.observed, 100.0)
        self.assertEqual(row.threshold, rm_trap_engines.MIN_ENGINE_SIMILARITY * 100)
        self.assertEqual(row.comparison, ">=")
        self.assertEqual(row.unit, "%")
        self.assertNotIn("page", row.message)

    def test_a_pass_below_one_hundred_names_the_words_in_its_message(self) -> None:
        # One fused pair in a long page clears the line; the human table
        # shows nothing beneath a pass, so the JSON consumer's message is
        # where the two words still appear.
        long_page = " ".join(f"word{n}" for n in range(60))
        row = self._row(
            EngineTexts(
                primary=[long_page + " alpha beta"],
                secondary=[long_page + " alphabeta"],
            )
        )
        self.assertIs(row.outcome, Outcome.CLEAN)
        assert row.observed is not None
        self.assertLess(row.observed, 100.0)
        self.assertIn('"alphabeta"', row.message)
        self.assertIn("page 1", row.message)

    def test_disagreeing_engines_fire_at_the_shipped_severity(self) -> None:
        row = self._row(EngineTexts(primary=[_ORDERED], secondary=[_FUSED]))
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual(row.page, 1)
        self.assertEqual(row.observed, 0.0)
        self.assertEqual(row.comparison, ">=")

    def test_the_suggestion_quotes_the_words_each_engine_read_alone(self) -> None:
        # A violation renders its SUGGESTION beneath the row, not its message
        # (`rm_report_ats_checks._detail`), so the quoted words live there.
        row = self._row(EngineTexts(primary=[_ORDERED], secondary=[_FUSED]))
        self.assertIn('"alpha"', row.suggestion)
        self.assertIn('"alphabeta"', row.suggestion)

    def test_the_wording_never_names_a_winner(self) -> None:
        row = self._row(EngineTexts(primary=[_ORDERED], secondary=[_FUSED]))
        for word in ("correct", "wrong", "misread"):
            self.assertNotIn(word, (row.message + row.suggestion).lower())

    def test_the_worst_page_is_the_one_reported(self) -> None:
        row = self._row(
            EngineTexts(primary=[_ORDERED, _ORDERED], secondary=[_ORDERED, _FUSED])
        )
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.page, 2)


class TestTheSeam(unittest.TestCase):
    """`read_pdf_pypdf_texts`: per-page text from the second engine, under the same caps."""

    def test_a_readable_fixture_yields_one_text_per_page(self) -> None:
        texts = rm_seams.read_pdf_pypdf_texts(FIXTURES / "messy_resume.pdf")
        pages, _ = rm_seams.read_pdf(FIXTURES / "messy_resume.pdf")
        self.assertIsNotNone(texts)
        assert texts is not None
        self.assertEqual(len(texts), len(pages))
        self.assertIn("EXPERIENCE", texts[0])

    def test_a_password_protected_file_is_none_rather_than_raising(self) -> None:
        self.assertIsNone(rm_seams.read_pdf_pypdf_texts(FIXTURES / "encrypted.pdf"))

    def test_an_owner_only_file_is_read_like_any_other(self) -> None:
        # The permission is `forbidden_extraction`'s to report; this parse
        # answers only what the second engine reads.
        texts = rm_seams.read_pdf_pypdf_texts(FIXTURES / "forbidden_extraction.pdf")
        self.assertIsNotNone(texts)
        assert texts is not None
        self.assertTrue(texts[0].strip())

    def test_bytes_that_are_not_a_pdf_are_none_rather_than_raising(self) -> None:
        self.assertIsNone(rm_seams.read_pdf_pypdf_texts(FIXTURES / "simple.docx"))

    def test_the_page_cap_refuses_before_the_page_is_read(self) -> None:
        with self.assertRaises(PdfLimitExceeded):
            rm_seams.read_pdf_pypdf_texts(
                FIXTURES / "messy_resume.pdf", limits=PdfLimits(max_pages=1)
            )

    def test_the_byte_cap_refuses_before_the_file_is_opened(self) -> None:
        with self.assertRaises(PdfLimitExceeded):
            rm_seams.read_pdf_pypdf_texts(
                FIXTURES / "simple.pdf", limits=PdfLimits(max_bytes=10)
            )

    def test_the_deadline_refuses_a_spent_budget(self) -> None:
        with self.assertRaises(PdfLimitExceeded):
            rm_seams.read_pdf_pypdf_texts(
                FIXTURES / "simple.pdf", limits=PdfLimits(timeout_s=0.0)
            )


class TestAgainstTheRealFixtures(unittest.TestCase):
    """The measurements the threshold is bracketed by, taken through both seams."""

    def _worst(self, name: str) -> float:
        # The ingest text, split at its page boundaries, is the primary
        # reading: it is what every other check reads, word spaces inferred.
        primary = rm_ingest.ingest(FIXTURES / name).text.split("\f")
        secondary = rm_seams.read_pdf_pypdf_texts(FIXTURES / name)
        assert secondary is not None
        return min(
            page.similarity
            for page in rm_trap_engines.compare_engines(primary, secondary)
        )

    def test_a_well_formed_resume_agrees_completely(self) -> None:
        self.assertEqual(self._worst("clean_resume.pdf"), 1.0)

    def test_the_tex_fixture_differs_where_no_space_glyph_was_drawn(self) -> None:
        self.assertLess(self._worst("tex_resume.pdf"), 1.0)

    def test_columns_read_in_a_different_order_are_the_same_words(self) -> None:
        # The load-bearing NEGATIVE. `two_column.pdf` draws the left column
        # entirely and then the right; the tool's row reader reads across
        # both columns at once and pypdf reads them one after the other, so
        # an order-sensitive ratio scored this page 0.5625. The words are
        # identical, and a row that fired here would be a second copy of
        # what `multi_column` and the reading-order row already say.
        self.assertEqual(self._worst("two_column.pdf"), 1.0)

    def test_a_heading_whose_initial_is_set_larger_splits_in_one_engine(self) -> None:
        # The load-bearing POSITIVE: a `::first-letter` heading reads as
        # `EXPERIENCE` to the tool and `E XPERIENCE` to pypdf, on all three
        # headings, and a parser reading it the second way recognizes no
        # section. Measured at 0.8767.
        self.assertLess(
            self._worst("first_letter_headings.pdf"),
            rm_trap_engines.MIN_ENGINE_SIMILARITY,
        )


class TestTheFixturesEndToEnd(unittest.TestCase):
    """The real pipeline over the committed fixtures."""

    def _rows(self, name: str) -> dict[str, AtsFinding]:
        report = rm_ats_pipeline.build_ats_report(
            FIXTURES / name,
            min_font_size=CONVENTION_PT,
            min_margin_inches=CONVENTION_INCHES,
            check_overrides={},
        )
        return {finding.check_id: finding for finding in report.findings}

    def test_a_clean_resume_passes_with_the_ratio(self) -> None:
        row = self._rows("clean_resume.pdf")[CHECK]
        self.assertIs(row.outcome, Outcome.CLEAN)
        self.assertEqual(row.observed, 100.0)

    def test_the_split_heading_fixture_fires_and_quotes_the_heading(self) -> None:
        row = self._rows("first_letter_headings.pdf")[CHECK]
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.page, 1)
        self.assertIn('"EXPERIENCE"', row.suggestion)
        self.assertIn('"XPERIENCE"', row.suggestion)

    def test_the_two_column_fixture_passes_this_row(self) -> None:
        self.assertIs(self._rows("two_column.pdf")[CHECK].outcome, Outcome.CLEAN)

    def test_an_image_only_page_abstains_with_the_no_text_reason(self) -> None:
        row = self._rows("image_only.pdf")[CHECK]
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertIn("No text", row.message)

    def test_a_docx_reports_the_row_as_not_measurable(self) -> None:
        row = self._rows("simple.docx")[CHECK]
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)


class TestThresholdBracket(unittest.TestCase):
    """Both ends of the window the corpus measured."""

    def test_the_threshold_is_above_the_split_heading_fixture(self) -> None:
        self.assertGreater(rm_trap_engines.MIN_ENGINE_SIMILARITY, 0.8767)

    def test_the_threshold_is_below_every_well_formed_document(self) -> None:
        self.assertLess(rm_trap_engines.MIN_ENGINE_SIMILARITY, 1.0)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
