"""What every trap says when the input's format supplies none of its data.

Split out of `test_traps.py` when it crossed the repo-wide 500-line cap -- the split that module's own header anticipated.

**The paired-assertion convention is load-bearing here above anywhere else,
and this file is where the pairs live.** Every case below asserts a trap
reports itself NOT APPLICABLE, and a `detect_traps` that returned
not-applicable unconditionally would satisfy all of them. Each is therefore
paired with a case in `test_traps.py` driving the SAME trap, on a real page,
to a real verdict -- a finding, or a measured clean pass. Moving these into
their own file does not dissolve that pairing; it is why this docstring
names it.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from src import rm_traps
from src.rm_model import AtsFinding, Severity
from src.rm_seams import PdfPage
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _ALL_CHECK_IDS,
    _chars,
    _is_pass,
    _page,
    _page_with_black_text,
    _two_column_page,
)


class TestPagelessFormatsReportThemselves(unittest.TestCase):
    """The traps that read `pages` must not go SILENT on a DOCX or a .txt.

    `pages=None` is what a format with no page geometry passes. Before this,
    those callers passed `[]` and three of these traps simply produced no
    row -- a DOCX report said nothing whatsoever about columns, header/footer
    contact details or font encoding, and a reader could not tell that from a
    clean bill of health. `layout_tables` and `image_only_page` have honest
    answers on those formats and give them instead.

    Every case below is paired with the same trap firing, or measuring a
    genuine clean pass, on real page data.
    """

    def _traps(
        self,
        pages: Sequence[PdfPage] | None,
        *,
        has_tables: bool | None = False,
        image_only: bool = False,
    ) -> dict[str, AtsFinding]:
        """Every trap for `pages`, keyed by check id."""
        return {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=has_tables,
                image_only=image_only,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts(pages),
                engine_texts=_agreeing_engine_texts(pages),
                structure=None if pages is None else UNTAGGED,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=(),
            )
        }

    def test_a_pageless_format_reports_every_geometry_trap_as_not_measured(
        self,
    ) -> None:
        findings = self._traps(None)
        # All six still show up -- only these three are the
        # pageless-format not-measured rows; `layout_tables`,
        # `image_only_page` and `unrecognized_headings` have honest answers
        # even with no page geometry, asserted by the tests below.
        self.assertEqual(set(findings), _ALL_CHECK_IDS)
        for check_id in (
            "multi_column",
            "contact_in_header_footer",
            "broken_font_encoding",
        ):
            self.assertFalse(findings[check_id].applicable, check_id)

    def test_a_multi_column_page_still_reports_a_real_column_finding(self) -> None:
        # The pairing for `multi_column`: a trap hardcoded to not-applicable
        # would satisfy the case above and never find a real two-column page.
        row = self._traps([_two_column_page()])["multi_column"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_a_single_column_page_reports_a_measured_pass_not_a_missing_row(
        self,
    ) -> None:
        # ...and the third state, which is what "measured, clean" looks like
        # now: an applicable, INFO-severity row -- not absence, which is
        # exactly the state a pageless format must not be allowed to imitate.
        row = self._traps(_page_with_black_text())["multi_column"]
        self.assertTrue(_is_pass(row))

    def test_contact_details_in_the_header_band_still_report_a_real_finding(
        self,
    ) -> None:
        chars = _chars("jordan.example@example.com", x0=72.0, y0=770.0)
        row = self._traps([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_body_contact_details_report_a_measured_pass_not_a_missing_row(
        self,
    ) -> None:
        chars = _chars("jordan.example@example.com", x0=72.0, y0=700.0)
        row = self._traps([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(_is_pass(row))

    def test_undecodable_glyphs_still_report_a_real_encoding_finding(self) -> None:
        # `_chars` lays out one PdfChar per code point, so the pdfminer
        # placeholder has to be stamped onto each one -- a literal
        # "(cid:1)(cid:2)" string would be a page of ordinary punctuation.
        chars = _chars("abcd", x0=72.0, y0=700.0)
        for char in chars:
            char["text"] = "(cid:9)"
        row = self._traps([_page(chars)])["broken_font_encoding"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_decodable_glyphs_report_a_measured_pass_not_a_missing_row(self) -> None:
        row = self._traps(_page_with_black_text())["broken_font_encoding"]
        self.assertTrue(_is_pass(row))

    def test_an_empty_page_list_is_not_the_same_claim_as_no_pages(self) -> None:
        # The distinction this test is named for is still real, and still
        # worth a test -- but it is no longer carried by the OUTCOME. Both
        # abstain now: `[]` because that PDF had no glyphs to measure, `None`
        # because the format records no geometry at all. What separates them
        # is the WORDING, and that separation is the load-bearing part: a
        # reader holding a DOCX is told to try a PDF export, and telling that
        # to someone whose PDF is the empty thing would be useless advice.
        empty = self._traps([])
        pageless = self._traps(None)
        self.assertEqual(set(empty), _ALL_CHECK_IDS)
        for check_id in ("multi_column", "contact_in_header_footer"):
            self.assertFalse(empty[check_id].applicable, check_id)
            self.assertFalse(pageless[check_id].applicable, check_id)
            self.assertNotEqual(
                empty[check_id].message, pageless[check_id].message, check_id
            )

    def test_image_only_content_is_reported_on_a_pageless_format(self) -> None:
        # The one of the four a pageless format CAN answer: python-docx
        # counts inline shapes, and `rm_ingest` compares that count against
        # the extracted text. A verdict, never a not-measured row.
        row = self._traps(None, image_only=True)["image_only_page"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_text_bearing_content_reports_a_measured_pass_on_a_pageless_format(
        self,
    ) -> None:
        # The pairing: `image_only=False` on the same path is a measured
        # clean pass, not a not-applicable row.
        row = self._traps(None, image_only=False)["image_only_page"]
        self.assertTrue(_is_pass(row))

    def test_a_pageless_format_still_reports_a_real_table_measurement(self) -> None:
        # `layout_tables` was already honest on DOCX and stays so: the row is
        # a verdict, not one of the three not-measured rows.
        row = self._traps(None, has_tables=True)["layout_tables"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)


class TestNotMeasuredRowsKeepTheirConfiguredSeverity(unittest.TestCase):
    """A not-measured row carries what a violation WOULD have scored.

    `AtsFinding`'s own docstring makes this a contract, and `rm_practices`
    already honored it -- a disabled `fail`-severity check keeps `fail`.
    `_not_measured` coerced to INFO instead, so one DOCX payload carried both
    rules at once. The concrete cost is what the JSON consumer and the
    report's own renderer both read: coercing `contact_in_header_footer`'s
    severity to INFO on a not-measured row would make a `fail`-severity
    check look like a clean pass in the very report a human or a JSON
    consumer reads, a difference about the FORMAT reported as a difference
    about the document.
    """

    @staticmethod
    def _row(check_id: str) -> AtsFinding:
        """The not-measured row for `check_id`, off a format with no pages."""
        rows = {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                None,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts(None),
                engine_texts=_agreeing_engine_texts(None),
                structure=None,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None,
                hidden_text=None,
                mixed_script_tokens=(),
            )
        }
        return rows[check_id]

    def test_a_not_measured_row_keeps_its_fail_severity(self) -> None:
        row = self._row("contact_in_header_footer")
        self.assertEqual(row.configured_severity, Severity.FAIL)
        # Both halves, together: the severity survives AND the row still says
        # nothing was scored. Either alone would be the wrong contract.
        self.assertFalse(row.applicable)

    def test_a_not_measured_row_keeps_its_warn_severity(self) -> None:
        # The discriminating half: a builder hardcoded to FAIL would satisfy
        # the case above. These two check ids are configured differently in
        # `_TRAPS`, so the severity can only be coming from that catalog.
        row = self._row("multi_column")
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertFalse(row.applicable)

    def test_the_measured_row_for_the_same_check_scores_the_same_severity(
        self,
    ) -> None:
        # And the row this one mirrors: a real contact-in-header finding is
        # FAIL too, which is what makes the not-measured row's severity a
        # true statement about the check rather than a borrowed constant.
        chars = _chars("jordan.example@example.com", x0=72.0, y0=770.0)
        rows = rm_traps.detect_traps(
            [_page(chars)],
            has_tables=False,
            image_only=False,
            unrecognized_headings=(),
            severities=SHIPPED_SEVERITIES,
            contact_in_header_footer=None,
            stream_texts=_agreeing_stream_texts([_page(chars)]),
            engine_texts=_agreeing_engine_texts([_page(chars)]),
            structure=UNTAGGED,
            enabled=ALL_ENABLED,
            text_box_word_counts=None,
            extraction=UNRESTRICTED,
            hidden_text=[],
            mixed_script_tokens=(),
        )
        measured = [f for f in rows if f.check_id == "contact_in_header_footer"]
        self.assertEqual(len(measured), 1)
        self.assertEqual(measured[0].configured_severity, Severity.FAIL)
        self.assertTrue(measured[0].applicable)
