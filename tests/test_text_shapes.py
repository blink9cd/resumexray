"""`rm_text_shapes` -- the contact/URL predicates `rm_ats` and `rm_practices` share.

Two of this module's three answers were wrong in ways only a direct test can
pin, so each group below carries BOTH directions: the input that must be
rejected and the near-neighbor that must still be accepted. A test that
only proved the rejection would be satisfied by a predicate that rejects
everything.
"""

from __future__ import annotations

import unittest

from src import rm_text_shapes


class TestUrlMismatch(unittest.TestCase):
    """`is_mismatch`: a target must continue the visible URL, not extend its label."""

    def test_a_lookalike_host_extending_the_visible_label_is_a_mismatch(self) -> None:
        # The whole point of the check: the visible text names one host and
        # the destination is a different one that merely starts with it. A
        # bare `startswith` prefix test called this honest.
        self.assertTrue(
            rm_text_shapes.is_mismatch(
                "example.com", "https://example.com.attacker.example/steal"
            )
        )

    def test_a_target_extending_the_last_path_segment_is_a_mismatch(self) -> None:
        # The same hole one level down: the destination is not the profile
        # the reader sees, it is a different, longer one.
        self.assertTrue(
            rm_text_shapes.is_mismatch(
                "example.com/in/jane", "https://example.com/in/janedoe-tracking"
            )
        )

    def test_honest_truncation_at_a_path_boundary_is_not_a_mismatch(self) -> None:
        # The case the prefix rule exists FOR, and the reason the fix is a
        # boundary test rather than plain equality: without this test, a
        # predicate that simply returned True would pass the two above.
        self.assertFalse(
            rm_text_shapes.is_mismatch("example.com", "https://example.com/in/jane")
        )

    def test_a_query_string_boundary_is_also_honest_truncation(self) -> None:
        self.assertFalse(
            rm_text_shapes.is_mismatch("example.com", "https://example.com?ref=x")
        )

    def test_a_target_equal_to_its_visible_text_is_not_a_mismatch(self) -> None:
        # The equality branch: normalization strips the scheme and the
        # trailing slash, so these two are the same resource.
        self.assertFalse(
            rm_text_shapes.is_mismatch("example.com/in/jane", "example.com/in/jane/")
        )

    def test_a_wholly_different_host_is_a_mismatch(self) -> None:
        self.assertTrue(
            rm_text_shapes.is_mismatch("example.com/in/jane", "https://example.net/x")
        )


class TestPhoneShape(unittest.TestCase):
    """`has_phone`: a digit run only reads as a phone when it is one run of ten."""

    def test_a_single_date_range_is_not_a_phone_number(self) -> None:
        self.assertFalse(rm_text_shapes.has_phone("2021-2026"))

    def test_two_date_ranges_separated_by_a_whitespace_run_are_not_one_number(
        self,
    ) -> None:
        # `rm_ingest._reconstruct_page_lines` flattens a multi-column page's
        # same-row lines into one line, so two career ranges on one line is
        # routine -- and a candidate regex spanning the gap between them
        # counted sixteen digits and passed a fail-severity check on a
        # document carrying no phone number at all.
        self.assertFalse(rm_text_shapes.has_phone("2021-2026  2019-2020"))

    def test_two_dated_roles_on_one_flattened_line_are_not_a_phone_number(self) -> None:
        self.assertFalse(
            rm_text_shapes.has_phone("Analyst 2021-2026 | Manager 2019-2020")
        )

    def test_a_grouped_phone_number_with_single_spaces_is_still_found(self) -> None:
        # The discriminating half: the "no whitespace RUN" rule must not
        # also reject the single spaces a real number is written with, or
        # the three tests above would pass against a predicate that always
        # returned False.
        self.assertTrue(rm_text_shapes.has_phone("+1 (555) 010-0100"))

    def test_a_hyphenated_phone_number_is_found(self) -> None:
        self.assertTrue(rm_text_shapes.has_phone("202-555-0147"))

    def test_a_fully_run_together_ten_digit_number_is_found(self) -> None:
        self.assertTrue(rm_text_shapes.has_phone("5550100147"))

    def test_a_country_code_hyphenated_number_is_found(self) -> None:
        self.assertTrue(rm_text_shapes.has_phone("+1-555-010-0100"))

    def test_a_uk_style_number_with_two_area_code_length_groups_is_found(
        self,
    ) -> None:
        # A blunt "any group of 4+ digits is a year" rule rejects this real
        # UK number (020 area code, 7946 and 0958 both real subscriber-block
        # digits) -- "7946" and "0958" are both four digits, so it saw
        # two "year-shaped" groups and called the whole thing a glued date
        # range. Neither falls in the 1900-2100 career-date window, so the
        # year-VALUE-aware rule must accept this.
        self.assertTrue(rm_text_shapes.has_phone("020 7946 0958"))

    def test_a_number_with_an_extension_is_found(self) -> None:
        # "x5678" is an extension suffix, not a
        # second phone number -- the whole thing is one contact detail.
        self.assertTrue(rm_text_shapes.has_phone("555-1234 x5678"))

    def test_two_date_ranges_glued_with_no_separator_are_not_one_number(self) -> None:
        # The bug this module's comment used to misdescribe: `rm_ingest.
        # _reconstruct_page_lines` and `rm_geometry.row_text` both join a
        # multi-column page's same-row cells with an EMPTY string, not a
        # whitespace run -- so the real flattened text is
        # "2021-20262019-2020", with nothing at all between the two ranges,
        # and the old whitespace-only rule never touched it.
        self.assertFalse(rm_text_shapes.has_phone("2021-20262019-2020"))

    def test_two_date_ranges_separated_by_one_space_are_not_one_number(self) -> None:
        # A single space is exactly what the "grouped phone number" test
        # above needs to accept, so the old rule could not reject this
        # shape without also rejecting a real number.
        self.assertFalse(rm_text_shapes.has_phone("2021-2026 2019-2020"))

    def test_three_bare_years_are_not_a_phone_number(self) -> None:
        # No hyphens at all here, only single-space-separated year-length
        # digit groups -- the shape a token-boundary rule must still catch.
        self.assertFalse(rm_text_shapes.has_phone("2021 2022 2023"))

    def test_a_run_split_across_a_line_break_is_not_bridged(self) -> None:
        # `rm_practices` applies this to the whole document text, so a
        # newline must never join two lines' digits into one candidate.
        self.assertFalse(rm_text_shapes.has_phone("2021-2026\n2019-2020"))


class TestContactShape(unittest.TestCase):
    """`has_contact_shape`: the three ORed signals, each reachable on its own."""

    def test_an_email_address_alone_is_contact_shaped(self) -> None:
        self.assertTrue(rm_text_shapes.has_contact_shape("jordan.example@example.com"))

    def test_a_profile_url_alone_is_contact_shaped(self) -> None:
        # No email and no phone-length digit run, so only the URL branch
        # can decide this one.
        self.assertTrue(rm_text_shapes.has_contact_shape("example.com/in/jordan"))

    def test_a_phone_number_alone_is_contact_shaped(self) -> None:
        self.assertTrue(rm_text_shapes.has_contact_shape("+1 (555) 010-0100"))

    def test_two_dated_roles_on_one_flattened_line_are_not_contact_shaped(
        self,
    ) -> None:
        # `rm_ats` reached this predicate by counting digits across the
        # whole line, so a flattened multi-column row carrying two date
        # ranges -- sixteen digits between them -- read as contact details.
        self.assertFalse(
            rm_text_shapes.has_contact_shape("Analyst 2021-2026 | Manager 2019-2020")
        )

    def test_two_adjacent_date_ranges_are_not_contact_shaped(self) -> None:
        self.assertFalse(rm_text_shapes.has_contact_shape("2021-2026  2019-2020"))

    def test_ordinary_prose_is_not_contact_shaped(self) -> None:
        # Without this, a predicate hardcoded to True would satisfy all three
        # tests above.
        self.assertFalse(rm_text_shapes.has_contact_shape("Led a B.S. team in 2021"))


class TestUrlSpans(unittest.TestCase):
    """`url_spans`: where a URL starts and ends in a line of extracted text."""

    def test_a_trailing_sentence_full_stop_is_trimmed(self) -> None:
        text = "portfolio: example.com/in/jordan."
        spans = rm_text_shapes.url_spans(text)
        self.assertEqual(
            [text[start:end] for start, end in spans], ["example.com/in/jordan"]
        )

    def test_an_email_address_is_not_a_url(self) -> None:
        self.assertEqual(rm_text_shapes.url_spans("jordan.example@example.com"), [])


class TestUrlSpansAreCaseInsensitive(unittest.TestCase):
    """`url_spans` matches a scheme/`www.` prefix regardless of case.

    Schemes and hosts are case-insensitive by RFC 3986; `_URL` was compiled
    without `re.IGNORECASE` and let an upper/mixed-case URL escape
    entirely, which silently let `count_terms`'s contact-line noise back in
    (gated purely on capitalization -- `tests/test_terms.py`'s own
    coverage) and let an upper-case résumé hyperlink escape `rm_ats.
    check_links`'s coverage entirely (`tests/test_ats_content.py`'s own
    coverage, the sharper miss, since it is a different, already-shipped
    command reaching the same module).
    """

    def test_an_uppercase_www_prefixed_url_is_still_recognized(self) -> None:
        text = "Portfolio: WWW.JANEDOE.EXAMPLE available"
        spans = rm_text_shapes.url_spans(text)
        self.assertEqual(
            [text[start:end] for start, end in spans], ["WWW.JANEDOE.EXAMPLE"]
        )

    def test_a_mixed_case_scheme_is_still_recognized(self) -> None:
        text = "Visit Https://JaneDoe.Example today"
        spans = rm_text_shapes.url_spans(text)
        self.assertEqual(
            [text[start:end] for start, end in spans], ["Https://JaneDoe.Example"]
        )

    def test_narrowing_survives_case_insensitivity(self) -> None:
        # The obvious way this fix could overshoot: re.IGNORECASE only
        # changes which LITERALS match ("https"/"www"), never which
        # alternative a candidate must satisfy first -- a bare label.TLD
        # with no scheme, no www., and no path must still be rejected,
        # uppercase or not, or the flag would silently resurrect the
        # bare-domain matching the structural-marker narrowing removed.
        for text in ("Node.JS", "ASP.NET", "COST.IMPROVED"):
            with self.subTest(text=text):
                self.assertEqual(rm_text_shapes.url_spans(text), [])


class TestEmailAndPhoneSpans(unittest.TestCase):
    """`email_spans`/`phone_spans`: the span-returning siblings of `has_email`/`has_phone`.

    Supports callers that need to know WHERE a contact-shaped run sits, not
    merely whether one exists.
    """

    def test_email_spans_locates_the_whole_address(self) -> None:
        text = "Contact: jordan.example@example.com please"
        spans = rm_text_shapes.email_spans(text)
        self.assertEqual(
            [text[start:end] for start, end in spans], ["jordan.example@example.com"]
        )

    def test_ordinary_prose_has_no_email_span(self) -> None:
        # Pairs the test above: an email_spans that always returned
        # something would also "locate" the address in the positive case.
        self.assertEqual(rm_text_shapes.email_spans("led a cross-functional team"), [])

    def test_phone_spans_locates_a_grouped_number(self) -> None:
        text = "call +1 555 010-0100 anytime"
        spans = rm_text_shapes.phone_spans(text)
        self.assertEqual([text[start:end] for start, end in spans], ["+1 555 010-0100"])

    def test_phone_spans_excludes_a_concatenated_date_range(self) -> None:
        # Pairs the test above: a phone_spans built on the digit-count
        # candidate ALONE (skipping _is_phone_shaped's concatenated-dates
        # guard) would also treat "2021-2026" as a phone-shaped span.
        self.assertEqual(rm_text_shapes.phone_spans("2021-2026"), [])


class TestContactSpans(unittest.TestCase):
    """`contact_spans`: the merged, sorted union `has_contact_shape` is defined on."""

    def test_contact_spans_finds_all_three_kinds_in_one_line(self) -> None:
        text = "Jordan Example | jordan@example.com | +1 555 010-0100 | example.com/in/jordan"
        spans = rm_text_shapes.contact_spans(text)
        found = [text[start:end] for start, end in spans]
        self.assertIn("jordan@example.com", found)
        self.assertIn("+1 555 010-0100", found)
        self.assertIn("example.com/in/jordan", found)
        self.assertEqual(len(found), 3)

    def test_ordinary_prose_yields_no_contact_spans(self) -> None:
        # Pairs the test above: a contact_spans that always returned
        # something would also "find" contact details in the positive case.
        self.assertEqual(
            rm_text_shapes.contact_spans("led a cross-functional initiative"), []
        )

    def test_spans_are_sorted_left_to_right(self) -> None:
        # The phone number appears before the email in this line -- proves
        # the merge actually SORTS rather than concatenating each
        # detector's own results in a fixed email/url/phone order.
        text = "+1 555 010-0100 or jordan@example.com"
        spans = rm_text_shapes.contact_spans(text)
        starts = [start for start, _ in spans]
        self.assertEqual(starts, sorted(starts))

    def test_overlapping_spans_from_two_detectors_are_merged_into_one(self) -> None:
        # A digit run that is ALSO the start of an email's local part is
        # phone-shaped on its own (>= 10 digits) and email-shaped as the
        # whole run -- two detectors' spans that genuinely overlap, not a
        # contrived pair of coordinates. Un-merged, a caller slicing text on
        # these spans would receive two overlapping ranges and either slice
        # wrong or double-remove content.
        text = "5550100100@example.com is my contact"
        spans = rm_text_shapes.contact_spans(text)
        self.assertEqual(spans, [(0, len("5550100100@example.com"))])

    def test_phone_sharing_row_with_date_range_is_detected(self) -> None:
        line = "555-010-2020 2022 - 2026"
        self.assertTrue(rm_text_shapes.has_phone(line))
        self.assertEqual(
            [line[s:e] for s, e in rm_text_shapes.phone_spans(line)], ["555-010-2020"]
        )
        leading = "2022 - 2026 555-010-2020"
        self.assertTrue(rm_text_shapes.has_phone(leading))
        self.assertEqual(
            [leading[s:e] for s, e in rm_text_shapes.phone_spans(leading)],
            ["555-010-2020"],
        )
        uk = "020 7946 2021"
        self.assertTrue(rm_text_shapes.has_phone(uk))

    def test_email_trims_trailing_sentence_period(self) -> None:
        line = "Reach me at jane@example.com."
        self.assertEqual(
            [line[s:e] for s, e in rm_text_shapes.email_spans(line)],
            ["jane@example.com"],
        )


if __name__ == "__main__":
    unittest.main()


class TestLocationSpans(unittest.TestCase):
    """`location_spans`: the "City, ST" suffix résumés put after an employer or school.

    Structural, not lexical, and that is the whole point. A gazetteer of
    city names would strip `Washington` out of "University of Mary
    Washington" and `Jackson` out of a surname -- a company or a school
    named after a place is not a place. What is recognizable here is the
    SHAPE: a capitalized run followed by a comma and one of the fifty-one
    postal codes, which is how a location is written and how an institution
    name is not.
    """

    def _stripped(self, text: str) -> list[str]:
        return [text[start:end] for start, end in rm_text_shapes.location_spans(text)]

    def test_a_city_state_suffix_after_an_employer_is_found(self) -> None:
        self.assertEqual(
            self._stripped("Cyber Engineer, Raytheon, Arlington, VA"),
            [", Arlington, VA"],
        )

    def test_a_two_word_city_is_found(self) -> None:
        self.assertEqual(
            self._stripped("Analyst, Example Corp, San Antonio, TX"),
            [", San Antonio, TX"],
        )

    def test_the_district_of_columbia_is_recognized(self) -> None:
        # DC is not a state and is the one every capital-area résumé needs.
        self.assertEqual(
            self._stripped("The George Washington University, Washington, DC"),
            [", Washington, DC"],
        )

    def test_an_institution_named_after_a_place_is_left_alone(self) -> None:
        # **The case a city list would get wrong.** Only the trailing
        # location is a span; the school's own name is ordinary text.
        text = "University of Mary Washington, Fredericksburg, VA"
        self.assertEqual(self._stripped(text), [", Fredericksburg, VA"])

    def test_ordinary_prose_yields_no_location_spans(self) -> None:
        # Pairs every positive above: a detector that always fired would
        # satisfy them all.
        self.assertEqual(
            rm_text_shapes.location_spans("led a cross-functional initiative"), []
        )

    def test_a_capitalized_pair_without_a_postal_code_is_not_a_location(self) -> None:
        # The discriminating negative: the shape is a comma AND a real
        # postal code, not merely two capitalized words with a comma.
        self.assertEqual(
            rm_text_shapes.location_spans(
                "Reverse Engineering, Vulnerability Research"
            ),
            [],
        )

    def test_a_lowercase_two_letter_word_is_not_a_postal_code(self) -> None:
        # "as", "at", "in", "of" are two letters too. Requiring upper case
        # is what keeps a sentence from ending in a phantom location.
        self.assertEqual(rm_text_shapes.location_spans("shipped Docker, as"), [])
