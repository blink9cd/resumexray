"""The reading-order trap: what a parser sees without layout analysis.

**Why this check needs two parses, and why nothing cheaper works.**
`rm_seams.read_pdf` builds its characters through `PDFPageAggregator(...,
laparams=LAParams())`, so the char order the rest of the tool holds is
already pdfminer's LAYOUT-AWARE answer. Any check inspecting only that order
measures pdfminer's competence rather than the document's risk: a two-column
PDF arrives correctly de-interleaved and would pass. Modeling the naive
parser -- the same page read with no layout analysis, near content-stream
order -- is the only way to say anything honest without a layout oracle.

**The corpus measurement that shaped the threshold**:

    every real sample, every page      1.0000  <- well-formed, no divergence
    interleaved_columns.pdf            0.5507  <- genuine reading-order damage

Re-measured 2026-09-05 with the junk heuristic off (`TestTheMeasureIsNotAFunctionOfPageLength`),
over 354 browser-printed layouts and 2,484 real résumés, the 0.90 line flags 89 layouts
and 3 real documents; the numbers behind keeping it there are in `rm_traps` beside the
constant and in `tools/engine_divergence/engine_divergence.md`.

`two_column.pdf` scores 1.0000 and is NOT a positive case: it draws the left
column entirely and then the right, so its byte order is already its reading
order. That measurement is why `interleaved_columns.pdf` had to be built --
without it the threshold would have been unfalsifiable, the same hole the
semantic tier shipped with when its threshold fired on 0 of 16 true pairs.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_seams, rm_traps
from src.rm_model import AtsFinding, Severity
from src.rm_seams import PdfPage
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _chars,
    _page,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
_CHECK_ID = "divergent_reading_order"


def _traps(
    pages: list[PdfPage] | None, stream_texts: list[str] | None
) -> dict[str, AtsFinding]:
    """Every trap for `pages`, keyed by check id, at shipped severities."""
    return {
        finding.check_id: finding
        for finding in rm_traps.detect_traps(
            pages,
            has_tables=None,
            image_only=False,
            unrecognized_headings=(),
            severities=SHIPPED_SEVERITIES,
            contact_in_header_footer=None,
            stream_texts=stream_texts,
            engine_texts=_agreeing_engine_texts(pages),
            structure=None if pages is None else UNTAGGED,
            enabled=ALL_ENABLED,
            text_box_word_counts=None,
            extraction=None if pages is None else UNRESTRICTED,
            hidden_text=None if pages is None else [],
            mixed_script_tokens=(),
        )
    }


def _page_reading(text: str) -> PdfPage:
    """A page whose layout-aware characters spell `text` on one row."""
    return _page(_chars(text, x0=72.0, y0=700.0))


class TestDivergenceIsReported(unittest.TestCase):
    """The condition: the same page read two ways, in two different orders."""

    def test_matching_orders_pass(self) -> None:
        row = _traps([_page_reading("alpha beta gamma")], ["alpha beta gamma"])[
            _CHECK_ID
        ]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_a_scrambled_stream_order_is_reported(self) -> None:
        row = _traps(
            [_page_reading("alpha beta gamma delta epsilon zeta eta theta")],
            ["theta eta zeta epsilon delta gamma beta alpha"],
        )[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual(row.page, 1)

    def test_the_worst_page_is_the_one_reported(self) -> None:
        row = _traps(
            [
                _page_reading("alpha beta gamma"),
                _page_reading("alpha beta gamma delta epsilon zeta eta theta"),
            ],
            ["alpha beta gamma", "theta eta zeta epsilon delta gamma beta alpha"],
        )[_CHECK_ID]
        self.assertEqual(row.page, 2)

    def test_a_pageless_format_reports_not_measured(self) -> None:
        row = _traps(None, None)[_CHECK_ID]
        self.assertFalse(row.applicable)

    def test_differing_CONTENT_is_not_a_reading_order_claim(self) -> None:
        # The guard that keeps this check from misattributing someone else's
        # defect. If the two parses recovered different CHARACTERS, the
        # difference is not about order, and a low similarity would otherwise
        # be reported as a reading-order fault -- blaming layout for what is
        # actually an extraction problem.
        row = _traps([_page_reading("alpha beta gamma")], ["wholly different text"])[
            _CHECK_ID
        ]
        self.assertFalse(row.applicable)

    def test_an_empty_page_list_is_not_measured(self) -> None:
        # A row is still produced -- the row-per-trap invariant -- but it
        # abstains. There is no pair of readings to compare when there are no
        # pages, and the 1.0 `min` default this used to publish said the two
        # agreed perfectly.
        row = _traps([], [])[_CHECK_ID]
        self.assertFalse(row.applicable)
        self.assertIsNone(row.observed)


class TestTheMeasureIsNotAFunctionOfPageLength(unittest.TestCase):
    """`difflib`'s default junk heuristic must not decide the verdict.

    With `autojunk` on, any item occurring in more than one percent of a string
    of 200 characters or more is junk and can no longer START a matching
    block -- for prose that is nearly every letter. Two readings sharing every
    line but with their blocks in a different order then score near zero, and
    a threshold set against that number is a threshold against page length.
    Measured on the layout corpus: a page reading 0.027 with the heuristic and
    0.969 without, 24 of its 24 lines present in both readings.
    """

    def test_two_long_blocks_read_in_the_other_order_keep_most_of_their_similarity(
        self,
    ) -> None:
        block_a = " ".join(f"alpha{i} beta gamma delta" for i in range(20))
        block_b = " ".join(f"omega{i} theta iota kappa" for i in range(20))
        self.assertGreater(len(block_a), 200)
        page = _page_reading(block_a + " " + block_b)
        score = rm_traps.reading_order_similarity(page, block_b + " " + block_a)
        assert score is not None
        # One of the two blocks survives whole, so the ratio is at least the
        # larger block's share of the text; the heuristic reads it as ~0.1.
        self.assertGreater(score, 0.45)

    def test_a_short_page_is_measured_the_same_way(self) -> None:
        # Below 200 characters the heuristic never applied; the change must
        # not move the short-page answer that bracketed the threshold.
        page = _page_reading("alpha beta gamma delta")
        self.assertEqual(
            rm_traps.reading_order_similarity(page, "alpha beta gamma delta"), 1.0
        )


class TestAgainstTheRealFixtures(unittest.TestCase):
    """The measurements the threshold is bracketed by, taken through the seam."""

    def _similarity(self, name: str) -> float:
        pages, _ = rm_seams.read_pdf(FIXTURES / name)
        stream = rm_seams.read_pdf_stream_texts(FIXTURES / name)
        scores = [
            score
            for page, text in zip(pages, stream, strict=True)
            if (score := rm_traps.reading_order_similarity(page, text)) is not None
        ]
        return min(scores)

    def test_the_interleaved_fixture_diverges(self) -> None:
        self.assertLess(self._similarity("interleaved_columns.pdf"), 0.60)

    def test_the_plain_two_column_fixture_does_NOT_diverge(self) -> None:
        # Load-bearing negative: a geometrically two-column page whose byte
        # order is already correct. Reporting it would be a false alarm.
        self.assertEqual(self._similarity("two_column.pdf"), 1.0)

    def test_a_well_formed_resume_does_not_diverge(self) -> None:
        self.assertEqual(self._similarity("clean_resume.pdf"), 1.0)

    def test_the_interleaved_fixture_is_reported_end_to_end(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "interleaved_columns.pdf")
        stream = rm_seams.read_pdf_stream_texts(FIXTURES / "interleaved_columns.pdf")
        row = _traps(list(pages), list(stream))[_CHECK_ID]
        self.assertEqual(row.configured_severity, Severity.WARN)


class TestTheStreamSeamOnBrokenInput(unittest.TestCase):
    """The second parse fails the same way the first one does, or not at all."""

    def test_an_encrypted_pdf_yields_no_stream_texts_rather_than_raising(
        self,
    ) -> None:
        # `read_pdf` answers a password-protected file with `([], needs_password)`
        # rather than an exception, and this seam must agree: a caller branching on data
        # from one and catching an exception from the other would be two
        # contracts for one file.
        self.assertEqual(rm_seams.read_pdf_stream_texts(FIXTURES / "encrypted.pdf"), [])

    def test_an_encrypted_pdf_reports_not_measured_not_a_crash(self) -> None:
        # The no-crash half of this test is unchanged and is still the point:
        # `read_pdf` returns `([], needs_password)` rather than raising. What changed is
        # the verdict. A password-protected resume recovers no glyphs, so
        # reading order is unmeasurable -- and telling its owner their text
        # "reads in the same order with or without layout analysis" was a
        # claim about a document nothing had read.
        pages, encryption = rm_seams.read_pdf(FIXTURES / "encrypted.pdf")
        self.assertTrue(encryption["needs_password"])
        row = _traps(
            list(pages), rm_seams.read_pdf_stream_texts(FIXTURES / "encrypted.pdf")
        )[_CHECK_ID]
        self.assertFalse(row.applicable)
        self.assertIsNone(row.observed)


class TestThresholdBracket(unittest.TestCase):
    """Both ends of the window the corpus measured."""

    def test_the_threshold_is_above_the_interleaved_fixture(self) -> None:
        self.assertGreater(rm_traps._MIN_READING_ORDER_SIMILARITY, 0.5507)

    def test_the_threshold_is_below_every_well_formed_document(self) -> None:
        self.assertLess(rm_traps._MIN_READING_ORDER_SIMILARITY, 1.0)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
