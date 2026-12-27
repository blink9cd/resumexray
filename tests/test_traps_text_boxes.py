"""The text-box trap: content a paragraph walk never reaches, counted and worded.

"Avoid text boxes" is in every ATS guide and nothing counted them. A box's
words are read into the flow now (`test_docx_text_boxes.py`), so no other
row reports a symptom of the box; this trap is the one row that names the
cause, and it says two things a reader can check: how many boxes, and how
many words sit in them.

Three states, the same three every DOCX-only trap has, pinned against each
other so none can imitate another:

* the format cannot answer (a PDF stores no text-box objects, plain text has
  no boxes and no way to carry any)     -> `NOT_MEASURED`, never a pass;
* a DOCX with no box                    -> a measured `CLEAN` pass;
* a DOCX with boxes                     -> the configured severity, with the
                                           box and word counts in the row.

The count is the magnitude and the threshold is zero: any box at all is the
condition, so the row reads "2 box" against "<= 0 box" the way
`multi_column` reads "2 column" against "== 1 column".
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from pathlib import Path

from src import rm_ats_pipeline, rm_traps
from src.rm_model import AtsFinding, Outcome, Severity
from src.rm_trap_abstentions import NOT_MEASURED
from src.rm_trap_catalog import PASS_MESSAGES, TRAPS
from src.rm_trap_rows import AT_MOST, BOX_UNIT
from tests.ats_pages import ALL_ENABLED, SHIPPED_SEVERITIES, _is_pass

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"


def _text_box_row(word_counts: Sequence[int] | None) -> AtsFinding:
    """The `text_boxes` row for a pageless format reporting `word_counts`."""
    rows = rm_traps.detect_traps(
        None,
        has_tables=False,
        image_only=False,
        unrecognized_headings=(),
        severities=SHIPPED_SEVERITIES,
        contact_in_header_footer=None,
        stream_texts=None,
        engine_texts=None,
        structure=None,
        enabled=ALL_ENABLED,
        text_box_word_counts=word_counts,
        extraction=None,
        hidden_text=None,
        mixed_script_tokens=(),
    )
    return {row.check_id: row for row in rows}["text_boxes"]


class TestTheThreeStates(unittest.TestCase):
    """Not measurable, measured clean, and a violation carrying its counts."""

    def test_a_format_that_cannot_answer_reports_not_measured(self) -> None:
        row = _text_box_row(None)
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertFalse(row.applicable)
        # The configured severity rides on the n/a row too, the contract
        # every not-measured row keeps so `diff` never reads a format
        # difference as a document difference.
        self.assertEqual(row.configured_severity, SHIPPED_SEVERITIES["text_boxes"])

    def test_a_document_with_no_box_is_a_measured_pass(self) -> None:
        row = _text_box_row(())
        self.assertTrue(_is_pass(row))
        self.assertEqual(row.message, PASS_MESSAGES["text_boxes"])

    def test_boxes_are_reported_with_their_count_and_their_words(self) -> None:
        row = _text_box_row((7, 5))
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, SHIPPED_SEVERITIES["text_boxes"])
        self.assertIn("2 text box", row.message)
        self.assertIn("12 words", row.message)
        self.assertEqual(
            (row.observed, row.threshold, row.unit, row.comparison),
            (2, 0, BOX_UNIT, AT_MOST),
        )

    def test_one_box_holding_no_words_is_still_a_box(self) -> None:
        # An empty box is still drawn over the page and still a shape a
        # parser must handle; the count is the condition, not the words.
        row = _text_box_row((0,))
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.observed, 1)
        self.assertIn("0 words", row.message)


class TestTheCatalog(unittest.TestCase):
    """Every wording the row can carry exists, and says what it claims."""

    def test_the_check_is_cataloged_in_all_three_wordings(self) -> None:
        for catalog in (TRAPS, NOT_MEASURED, PASS_MESSAGES):
            self.assertIn("text_boxes", catalog)

    def test_the_violation_names_the_parser_claim_it_makes(self) -> None:
        # The claim is that the words are OUTSIDE the flow -- not that every
        # parser drops them. Some parsers do read a box, at its anchor
        # rather than where it is drawn; the wording must not promise the
        # stronger of the two.
        message, suggestion = TRAPS["text_boxes"]
        self.assertIn("flow", message)
        self.assertIn("anchor", message)

    def test_the_format_abstention_says_why_a_pdf_cannot_answer(self) -> None:
        message, _ = NOT_MEASURED["text_boxes"]
        self.assertIn("could not be measured for this format", message)


class TestThePipeline(unittest.TestCase):
    """The row as the real pipeline builds it, per input format."""

    def _row(self, path: Path) -> AtsFinding:
        report = rm_ats_pipeline.build_ats_report(
            path,
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        return {row.check_id: row for row in report.findings}["text_boxes"]

    def test_the_fixture_reports_its_two_boxes(self) -> None:
        row = self._row(FIXTURES / "text_boxes.docx")
        self.assertIs(row.outcome, Outcome.VIOLATED)
        self.assertEqual(row.observed, 2)
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_a_docx_with_no_box_passes(self) -> None:
        self.assertTrue(_is_pass(self._row(FIXTURES / "simple.docx")))

    def test_a_pdf_reports_not_measured_and_is_declared_docx_only(self) -> None:
        row = self._row(SAMPLES / "clean_resume.pdf")
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertEqual(row.applies_to, ("docx",))

    def test_plain_text_reports_not_measured_never_a_pass(self) -> None:
        # Plain text has no boxes and no way to carry any, which is not the
        # same claim as "checked, and none" -- the distinction
        # `LayoutSignals.embedded_image_count` already draws for images.
        row = self._row(FIXTURES / "clean_resume.txt")
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
