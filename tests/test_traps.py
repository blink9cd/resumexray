"""`rm_traps`: every structural trap, and what each says when it did not run.

Its own module rather than more of `test_ats_content.py`, mirroring the
`rm_traps`/`rm_ats` source split: this suite drives the trap catalog and
the two page-geometry predicates only traps use, while that one drives the
hidden-text and link checks.

**The paired-assertion convention is load-bearing here above anywhere else.**
Half these cases assert a trap reports itself NOT APPLICABLE, and a
`detect_traps` that returned not-applicable unconditionally would satisfy
every one of them. So each is paired with a case driving the SAME trap, on a
real page, to a real verdict -- a finding, or a measured clean pass.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from src import rm_geometry, rm_trap_measures, rm_traps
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
    _PAGE_WIDTH,
    _full_height_sidebar_page,
    _page_with_black_text,
    _right_aligned_footer_page,
    _two_column_page,
)


class TestColumns(unittest.TestCase):
    """A gutter is only a column boundary when rows actually straddle it."""

    def test_single_column_body_is_one_column(self) -> None:
        page = _page(_chars("Analyst, Example Corp", x0=72.0, y0=700.0))
        self.assertEqual(
            rm_trap_measures.estimate_columns(page["chars"], page["width"]), 1
        )

    def test_side_by_side_blocks_are_two_columns(self) -> None:
        page = _two_column_page()
        self.assertEqual(
            rm_trap_measures.estimate_columns(page["chars"], page["width"]), 2
        )

    def test_a_right_aligned_footer_is_not_a_second_column(self) -> None:
        page = _right_aligned_footer_page()
        self.assertEqual(
            rm_trap_measures.estimate_columns(page["chars"], page["width"]), 1
        )

    def test_a_page_with_no_characters_is_one_column(self) -> None:
        self.assertEqual(rm_trap_measures.estimate_columns([], _PAGE_WIDTH), 1)

    def test_a_partial_height_side_block_under_a_full_width_header_is_one_column(
        self,
    ) -> None:
        # The CSS-sidebar shape from the layout corpus: a header spanning the
        # whole width, then a short block beside the body. Pinned as ONE column
        # by decision, not oversight -- see `estimate_columns`:
        # two widened rules were measured across 354 renderings and neither
        # told this block from a role-header table or a contact block.
        chars = list(
            _chars("A header line that spans the whole page width", x0=72.0, y0=740.0)
        )
        for index in range(20):
            chars.extend(
                _chars("Body line of the main column", x0=72.0, y0=700.0 - index * 14.0)
            )
        for index in range(4):
            chars.extend(_chars("Side block", x0=420.0, y0=700.0 - index * 14.0))
        page = _page(chars)
        self.assertEqual(
            rm_trap_measures.estimate_columns(page["chars"], page["width"]), 1
        )

    def test_a_full_height_sidebar_is_one_column(self) -> None:
        # The OTHER half of the sidebar decision, and a different gate from the
        # partial-height case above: that one is refused because a full-width
        # header closes the x-projection, so no gutter exists at all. This one
        # HAS a real gutter and both sides run the full text height -- it is a
        # genuine two-column layout by eye -- and is still one column, because
        # the two sides share no baseline grid and so almost never land in the
        # same row. Pinned as a DECISION, not an oversight: the
        # rule's reach was re-measured over 198 renderings and only 18 of the 93
        # reading-order-damaged ones leave a page-wide gutter for any threshold
        # here to act on, while 14 undamaged ones do. What a sidebar costs a
        # naive parser is `divergent_reading_order`'s finding.
        page = _full_height_sidebar_page()
        self.assertEqual(
            rm_trap_measures.estimate_columns(page["chars"], page["width"]), 1
        )

    def test_the_sidebar_pin_would_catch_a_relaxed_straddle_rule(self) -> None:
        # The pin above passes today, so on its own it cannot show it tests
        # anything. This states the property that makes it load-bearing: the
        # page DOES carry a gutter, and rows do straddle it -- just too few.
        # Relax the share and the count changes, which is the reversal the pin
        # exists to fail on.
        page = _full_height_sidebar_page()
        rows = rm_geometry.text_rows(page["chars"])
        gutters = rm_geometry.gutters_wider_than(
            page["chars"], page["width"] * rm_trap_measures.MIN_GUTTER_PAGE_SHARE
        )
        self.assertEqual(len(gutters), 1)
        straddling = rm_geometry.rows_straddling(rows, gutters[0])
        self.assertGreater(straddling, 0)
        self.assertLess(straddling, len(rows) / 2)


class TestTraps(unittest.TestCase):
    """Each trap is measured from the page data, never read off a placeholder.

    Every check reports on every call, so a test cannot
    tell "found nothing" from "check absent" by list membership -- every
    test below looks up the SPECIFIC check by id and asserts its verdict.
    """

    def _trap_map(
        self,
        pages: Sequence[PdfPage] | None,
        *,
        has_tables: bool | None = False,
        image_only: bool = False,
        unrecognized_headings: Sequence[str] = (),
        text_box_word_counts: Sequence[int] | None = (),
    ) -> dict[str, AtsFinding]:
        """Run `detect_traps` with harmless defaults, keyed by check id.

        `text_box_word_counts` defaults to "measured, none" the way
        `has_tables` does, so the clean-page test below sees every trap pass
        rather than one format abstention among the passes.
        """
        return {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=has_tables,
                image_only=image_only,
                unrecognized_headings=unrecognized_headings,
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts(pages),
                engine_texts=_agreeing_engine_texts(pages),
                structure=None if pages is None else UNTAGGED,
                enabled=ALL_ENABLED,
                text_box_word_counts=text_box_word_counts,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=(),
                docx_columns=None if pages is not None else 1,
                form_fields=None if pages is None else (),
                smartart_or_footnotes=(0, 0, 0),
                invisible_chars=(),
            )
        }

    def test_a_clean_single_column_page_trips_nothing(self) -> None:
        # Every one of the six checks must report -- the standing
        # no-vacuous-test rule: asserting only `all(_is_pass(...))`
        # over an EMPTY mapping would pass trivially, so the id set is pinned
        # explicitly too.
        findings = self._trap_map(_page_with_black_text())
        self.assertEqual(set(findings), _ALL_CHECK_IDS)
        self.assertTrue(all(_is_pass(f) for f in findings.values()), findings)

    def test_two_columns_are_reported(self) -> None:
        row = self._trap_map([_two_column_page()])["multi_column"]
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertTrue(row.applicable)
        self.assertEqual(row.page, 1)

    def test_contact_details_in_the_top_band_are_reported(self) -> None:
        chars = _chars("jordan.example@example.com", x0=72.0, y0=770.0)
        chars.extend(_chars("EXPERIENCE", x0=72.0, y0=700.0))
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertTrue(row.applicable)
        self.assertEqual(row.page, 1)

    def test_body_contact_details_are_not_in_the_header_band(self) -> None:
        chars = _chars("jordan.example@example.com", x0=72.0, y0=700.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(_is_pass(row))

    def test_a_phone_shaped_run_alone_in_the_header_band_is_reported(self) -> None:
        # No email and no URL on this row, so the digit-count branch is the only
        # one that can decide it -- the `or` chain short-circuits behind the
        # email everywhere else in the suite.
        chars = _chars("+1 (555) 010-0100", x0=72.0, y0=770.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertTrue(row.applicable)

    def test_a_bare_year_range_in_the_header_band_is_not_contact_details(self) -> None:
        # Eight digits, and a career range is exactly what a header
        # legitimately carries. This is what pins `rm_text_shapes`'s own
        # `_MIN_PHONE_DIGITS` from ABOVE: drop it to four and this test goes
        # red.
        chars = _chars("2021-2026", x0=72.0, y0=770.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(_is_pass(row))

    def test_two_adjacent_date_ranges_in_the_header_band_are_not_contact(
        self,
    ) -> None:
        # Sixteen digits on one row, and not a phone number among them.
        # `rm_ingest._reconstruct_page_lines` flattens a multi-column page's
        # same-row lines into one line, so two date cells landing side by
        # side is routine -- and a candidate run that bridged the gap
        # between them counted sixteen digits and reported contact details
        # in the header band, a FAIL-severity finding on a page that has
        # none.
        chars = _chars("2021-2026  2019-2020", x0=72.0, y0=770.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(_is_pass(row))

    def test_dated_roles_flattened_onto_one_header_row_are_not_contact(
        self,
    ) -> None:
        # The same row shape with the columns' text included. This one was
        # wrong for a second, independent reason: the predicate counted
        # digits across the WHOLE row rather than within one candidate run,
        # so any row carrying ten digits in total read as a phone number
        # however they were scattered.
        chars = _chars("Analyst 2021-2026 | Manager 2019-2020", x0=72.0, y0=770.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(_is_pass(row))

    def test_a_profile_url_alone_in_the_footer_band_is_reported(self) -> None:
        # The URL branch, reached only when the email search has already failed.
        chars = _chars("example.com/in/jane", x0=72.0, y0=20.0)
        row = self._trap_map([_page(chars)])["contact_in_header_footer"]
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertTrue(row.applicable)

    def test_an_image_only_page_is_reported(self) -> None:
        row = self._trap_map([_page([], images=1)], image_only=True)["image_only_page"]
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertTrue(row.applicable)
        self.assertEqual(row.page, 1)

    def test_a_page_of_unmapped_glyph_codes_is_reported(self) -> None:
        chars = _chars("abcd", x0=72.0, y0=700.0)
        for char in chars:
            char["text"] = "(cid:9)"
        row = self._trap_map([_page(chars)])["broken_font_encoding"]
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertTrue(row.applicable)

    def test_layout_tables_are_reported_from_the_callers_measurement(self) -> None:
        row = self._trap_map(_page_with_black_text(), has_tables=True)["layout_tables"]
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertTrue(row.applicable)

    def test_a_format_that_cannot_measure_tables_says_so_rather_than_passing(
        self,
    ) -> None:
        # `None` is what every PDF passes. A silent pass here would be the
        # placeholder trap moved one layer up into the CLI wiring.
        #
        # ONE check id, not two: `layout_tables_not_measured` was a separate
        # row only because `AtsFinding` carried no `applicable` flag, so the
        # id was the sole unambiguous home for "did not run". The flag exists
        # now, and a consumer asking "what does this report say about layout
        # tables" gets one answer to look for instead of two.
        row = self._trap_map(_page_with_black_text(), has_tables=None)["layout_tables"]
        self.assertFalse(row.applicable)

    def test_a_measured_table_row_is_applicable(self) -> None:
        # The discriminating half of the row above: the SAME check id, from
        # a caller that did measure it, must not carry the not-run flag.
        row = self._trap_map(_page_with_black_text(), has_tables=True)["layout_tables"]
        self.assertTrue(row.applicable)

    def test_a_measured_absence_of_tables_reports_nothing_at_all(self) -> None:
        # The discriminating half: `False` means something looked and found
        # none -- a genuine, applicable PASS, not the not-measured row.
        row = self._trap_map(_page_with_black_text(), has_tables=False)["layout_tables"]
        self.assertTrue(_is_pass(row))

    def test_unrecognized_headings_are_reported(self) -> None:
        row = self._trap_map(
            _page_with_black_text(), unrecognized_headings=("MY SUPERPOWERS",)
        )["unrecognized_headings"]
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertTrue(row.applicable)

    def test_unrecognized_headings_absent_is_a_measured_pass(self) -> None:
        # The discriminating half: an empty `unrecognized_headings` must
        # produce a genuine PASS, not merely "not a WARN".
        row = self._trap_map(_page_with_black_text())["unrecognized_headings"]
        self.assertTrue(_is_pass(row))

    def test_every_violation_or_not_measured_row_carries_a_suggestion(self) -> None:
        # A clean PASS carries no suggestion (there is nothing to fix), so
        # this only holds for a row that is either a real violation or an
        # `applicable=False` not-measured row -- both are exercised in one
        # call: `has_tables=True`/`image_only=True`/a real unrecognized
        # heading force three violations, while the empty page draws no
        # columns and no header-band text, so multi_column and
        # contact_in_header_footer land as clean passes in the SAME call.
        findings = rm_traps.detect_traps(
            [_page([], images=1)],
            has_tables=True,
            image_only=True,
            unrecognized_headings=("X",),
            severities=SHIPPED_SEVERITIES,
            contact_in_header_footer=None,
            stream_texts=_agreeing_stream_texts([_page([], images=1)]),
            engine_texts=_agreeing_engine_texts([_page([], images=1)]),
            structure=UNTAGGED,
            enabled=ALL_ENABLED,
            text_box_word_counts=None,
            extraction=UNRESTRICTED,
            hidden_text=[],
            mixed_script_tokens=(),
        )
        self.assertTrue(findings)
        needs_suggestion = [f for f in findings if not _is_pass(f)]
        self.assertTrue(needs_suggestion)  # the assertion below must not be vacuous
        for finding in needs_suggestion:
            self.assertIsInstance(finding.configured_severity, Severity)
            self.assertTrue(finding.suggestion, finding.check_id)


class TestImageOnlyPageMeasurement(unittest.TestCase):
    """`has_image_only_page` is the PDF half of the image-only signal.

    Deliberately NOT `RawParse.layout.is_image_only`, which is document-wide
    (`rm_ingest` sets it only when EVERY page is image-only). The trap is
    per-page: one scanned page in an otherwise readable resume is still a
    page a parser recovers nothing from.
    """

    def test_a_page_with_an_image_and_no_characters_is_image_only(self) -> None:
        self.assertTrue(rm_traps.has_image_only_page([_page([], images=1)]))

    def test_a_page_with_characters_is_not_image_only(self) -> None:
        self.assertFalse(rm_traps.has_image_only_page(_page_with_black_text()))

    def test_a_page_with_no_characters_and_no_image_is_not_image_only(self) -> None:
        # A genuinely blank page is not a scan: there is no image on it to
        # have hidden the text.
        self.assertFalse(rm_traps.has_image_only_page([_page([], images=0)]))

    def test_a_pdf_ignores_the_callers_image_only_answer(self) -> None:
        # The safety property `_image_only_trap` exists for: where there ARE
        # pages, the caller's answer is not consulted at all, so wiring
        # `RawParse.layout.is_image_only` (document-wide) in cannot weaken
        # the per-page trap. `image_only=False` here would suppress the row
        # if the parameter still won.
        rows = {
            f.check_id: f
            for f in rm_traps.detect_traps(
                [_page([], images=1)],
                has_tables=False,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts([_page([], images=1)]),
                engine_texts=_agreeing_engine_texts([_page([], images=1)]),
                structure=UNTAGGED,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=UNRESTRICTED,
                hidden_text=[],
                mixed_script_tokens=(),
            )
        }
        row = rows["image_only_page"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_a_pdf_with_readable_pages_is_not_forced_by_the_callers_answer(
        self,
    ) -> None:
        # The other direction of the same property, so "ignore the parameter"
        # is not satisfied by a trap that simply always fires.
        rows = {
            f.check_id: f
            for f in rm_traps.detect_traps(
                _page_with_black_text(),
                has_tables=False,
                image_only=True,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=_agreeing_stream_texts(_page_with_black_text()),
                engine_texts=_agreeing_engine_texts(_page_with_black_text()),
                structure=UNTAGGED,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=UNRESTRICTED,
                hidden_text=[],
                mixed_script_tokens=(),
            )
        }
        self.assertTrue(_is_pass(rows["image_only_page"]))

    def test_one_image_only_page_among_readable_ones_is_reported(self) -> None:
        # The per-page half, which the document-wide signal would miss.
        pages = [*_page_with_black_text(), _page([], images=1)]
        self.assertTrue(rm_traps.has_image_only_page(pages))


if __name__ == "__main__":
    unittest.main()
