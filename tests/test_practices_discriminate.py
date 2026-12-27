"""`rm_practices` check-by-check: the same code path reaching the OPPOSITE result.

Split out of `test_practices.py` when that suite reached the repo-wide
500-line cap. This group is the bulk of it, and it is
one coherent claim, which is what made it the seam: for every check, a real
violation and a genuine pass, distinguished by outcome and severity rather
than by "the row exists."

**Why that claim needs its own suite.** The specification's own tests (kept in
`test_practices.py`) are structurally weak alone -- one filters on
`if f.configured_severity`, which is always true, so it proves only that a
check_id reached the output. Every test here is the sibling that proves the
check actually discriminated.

Non-vacuousness was checked by hand for every group here (deliberate
mutation, observing red).
"""

from __future__ import annotations

import unittest

from src import rm_model, rm_practices
from src.rm_model import SectionSpan
from tests.practices_inputs import (
    all_enabled,
    parsed_from_a_format_that_cannot_count_images,
    parsed_with_headshot,
    parsed_with_pages,
    parsed_with_photo_beside_text,
    parsed_with_text,
    parsed_without_headshot,
)

#: `no_embedded_headshot` at its shipped severity, enabled.
_HEADSHOT_ENABLED = {"no_embedded_headshot": {"severity": "info", "enabled": True}}


def _headshot_row(parsed: rm_model.RawParse) -> rm_model.AtsFinding:
    """The `no_embedded_headshot` row from a check run over `parsed`."""
    findings = rm_practices.check(parsed, [], _HEADSHOT_ENABLED)
    return next(f for f in findings if f.check_id == "no_embedded_headshot")


class TestPracticesDiscriminate(unittest.TestCase):
    """The opposite-result sibling for every check the specification's tests leave untested."""

    def test_the_same_disabled_check_is_a_real_finding_when_enabled(self) -> None:
        # The check reads `layout.embedded_image_count`, a real count from
        # both ingest paths. It cannot tell a photo from a logo -- no
        # bounding boxes exist to gate on -- and the message it emits says
        # so rather than claiming a detection it did not make.
        row = _headshot_row(parsed_with_headshot())
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)
        pass_row = _headshot_row(parsed_without_headshot())
        # The discriminating assertion: presence vs absence must produce a
        # different message, not the same row regardless of input.
        self.assertNotEqual(row.message, pass_row.message)

    def test_an_image_beside_readable_text_is_a_violation_not_a_pass(self) -> None:
        # The defect this check shipped with: `is_image_only` is False for
        # this input -- correctly, the text extracts -- and reading it alone
        # produced a CLEAN row asserting no image content was detected.
        row = _headshot_row(parsed_with_photo_beside_text())
        self.assertEqual(row.outcome, rm_model.Outcome.VIOLATED)
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)

    def test_the_count_is_carried_in_the_message_not_as_a_measurement(self) -> None:
        # `observed` stays None on purpose: the report collapses a measured
        # violation to its suggestion, which would drop the caveat below.
        # See `_check_no_embedded_headshot`'s docstring.
        row = _headshot_row(parsed_with_photo_beside_text())
        self.assertIsNone(row.observed)
        self.assertIn("1 embedded image was found", row.message)

    def test_several_images_are_reported_in_the_plural(self) -> None:
        # Wording, not arithmetic: "1 embedded images were found" is the
        # kind of tell that makes a reader distrust the number beside it.
        row = _headshot_row(parsed_with_text("Jane Doe", embedded_image_count=3))
        self.assertIn("3 embedded images were found", row.message)
        self.assertIn(
            "1 embedded image was found",
            _headshot_row(parsed_with_photo_beside_text()).message,
        )

    def test_a_violation_discloses_that_it_counted_rather_than_identified(self) -> None:
        # Both halves of the disclosure, pinned separately: what the check
        # DID measure and what it cannot distinguish. Asserting one fragment
        # let the other be deleted silently -- found by mutation, and the
        # reason this reads as two assertions rather than one.
        row = _headshot_row(parsed_with_photo_beside_text())
        self.assertIn("counts any embedded image", row.message)
        self.assertIn("cannot tell a photo from a logo or a divider", row.message)

    def test_a_format_that_cannot_count_images_is_not_measured(self) -> None:
        # `Outcome`'s own docstring exists to keep these two apart: a format
        # with no way to answer must not be recorded as having passed.
        row = _headshot_row(parsed_from_a_format_that_cannot_count_images())
        self.assertEqual(row.outcome, rm_model.Outcome.NOT_MEASURED)
        self.assertFalse(row.applicable)
        self.assertNotEqual(
            row.message, _headshot_row(parsed_without_headshot()).message
        )

    def test_an_image_only_page_keeps_its_more_specific_wording(self) -> None:
        # A full-page scan and a corner portrait are different problems, and
        # both are violations -- so outcome alone cannot tell them apart.
        scan = _headshot_row(parsed_with_headshot())
        photo = _headshot_row(parsed_with_photo_beside_text())
        self.assertEqual(scan.outcome, photo.outcome)
        self.assertNotEqual(scan.message, photo.message)

    def test_page_count_within_the_limit_is_not_flagged_as_a_violation(self) -> None:
        config = {"page_count": {"severity": "fail", "enabled": True, "max_pages": 2}}
        findings = rm_practices.check(parsed_with_pages(1), [], config)
        self.assertEqual(findings[0].configured_severity, rm_model.Severity.INFO)
        self.assertTrue(findings[0].applicable)

    def test_page_count_is_not_applicable_when_the_format_never_measured_it(
        self,
    ) -> None:
        # `rm_ingest._ingest_docx` sets page_count=1 as an unmeasured
        # placeholder -- python-docx exposes no page-count property short of
        # rendering the document. Reading that placeholder as fact printed
        # "within the recommended maximum" for a DOCX of any real length;
        # it must say the count was never measured instead.
        parsed = parsed_with_text("Jane Doe", source_format="docx")
        config = {"page_count": {"severity": "warn", "enabled": True, "max_pages": 2}}
        findings = rm_practices.check(parsed, [], config)
        row = findings[0]
        self.assertFalse(row.applicable)
        self.assertNotIn("recommended maximum", row.message)

    def test_page_count_still_reports_a_real_measurement_for_pdf(self) -> None:
        # The discriminating half: a genuinely-measured PDF page count must
        # still report applicable=True, or a predicate that always answered
        # not-applicable would satisfy the test above too.
        config = {"page_count": {"severity": "warn", "enabled": True, "max_pages": 2}}
        findings = rm_practices.check(parsed_with_pages(1), [], config)
        self.assertTrue(findings[0].applicable)

    def test_page_count_carries_the_observed_and_threshold_on_a_pass(self) -> None:
        # `page_count` is the one practice check with a natural
        # magnitude, so a JSON consumer must read the count directly rather
        # than parsing it back out of the message.
        config = {"page_count": {"severity": "warn", "enabled": True, "max_pages": 2}}
        row = rm_practices.check(parsed_with_pages(1), [], config)[0]
        self.assertEqual(row.observed, 1.0)
        self.assertEqual(row.threshold, 2.0)
        self.assertEqual(row.comparison, "<=")

    def test_page_count_carries_the_observed_and_threshold_on_a_violation(self) -> None:
        # The discriminating half: the SAME two fields on the opposite
        # verdict, so a constructor hardcoding them only on the pass branch
        # would be caught.
        config = {"page_count": {"severity": "warn", "enabled": True, "max_pages": 2}}
        row = rm_practices.check(parsed_with_pages(4), [], config)[0]
        self.assertEqual(row.configured_severity, rm_model.Severity.WARN)
        self.assertEqual(row.observed, 4.0)
        self.assertEqual(row.threshold, 2.0)

    def test_consistent_date_format_passes_when_only_one_style_is_used(self) -> None:
        parsed = parsed_with_text("Jan 2020 - Mar 2021\nApr 2021 - Jun 2022")
        findings = rm_practices.check(parsed, [], all_enabled())
        row = next(f for f in findings if f.check_id == "consistent_date_format")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)

    def test_consistent_date_format_violation_carries_the_configured_severity(
        self,
    ) -> None:
        parsed = parsed_with_text("Jan 2020 - Mar 2021\n03/2021 - 06/2022")
        findings = rm_practices.check(parsed, [], all_enabled())
        row = next(f for f in findings if f.check_id == "consistent_date_format")
        self.assertEqual(row.configured_severity, rm_model.Severity.WARN)
        self.assertTrue(row.applicable)

    def test_contact_block_complete_passes_with_email_and_phone(self) -> None:
        parsed = parsed_with_text(
            "Jane Doe\nEmail: jane.doe@example.com Phone: 202-555-0147"
        )
        findings = rm_practices.check(parsed, [], all_enabled())
        row = next(f for f in findings if f.check_id == "contact_block_complete")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)

    def test_contact_block_missing_a_phone_number_is_flagged(self) -> None:
        parsed = parsed_with_text("Jane Doe\nEmail: jane.doe@example.com")
        findings = rm_practices.check(parsed, [], all_enabled())
        row = next(f for f in findings if f.check_id == "contact_block_complete")
        self.assertEqual(row.configured_severity, rm_model.Severity.FAIL)
        self.assertTrue(row.applicable)

    def test_a_bare_date_range_does_not_satisfy_the_phone_check(self) -> None:
        # Regression for a review-confirmed Critical defect: the phone
        # regex's minimum match length was 9 characters (`\d` + 7 + `\d`),
        # and a bare year range like "2023-2026" is exactly 9 characters,
        # so it satisfied the check without a real phone number anywhere in
        # the document. Reproduction is the review's own scenario, verbatim
        # (a real email, a dated role, no phone number at all).
        text = (
            "Jane Doe\njane.doe@example.com\n\nExperience\n"
            "Senior Analyst, Example Corp -- 2023-2026\n"
            "- Led a cross-functional initiative.\n"
        )
        parsed = parsed_with_text(text)
        findings = rm_practices.check(
            parsed,
            [],
            {"contact_block_complete": {"severity": "fail", "enabled": True}},
        )
        row = findings[0]
        self.assertEqual(row.configured_severity, rm_model.Severity.FAIL)
        self.assertTrue(row.applicable)
        self.assertIn("phone", row.message.lower())

    def test_two_date_ranges_on_one_line_do_not_satisfy_the_phone_check(self) -> None:
        # The same defect as the single-range regression above, one step on:
        # the candidate regex spanned the whitespace between two neighboring
        # ranges, so "2021-2026  2019-2020" was ONE sixteen-digit candidate
        # and passed. A multi-column page flattened by `rm_ingest.
        # _reconstruct_page_lines` produces exactly this line shape.
        text = (
            "Jane Doe\njane.doe@example.com\n\nExperience\n"
            "Senior Analyst, Example Corp\n2021-2026  2019-2020\n"
        )
        findings = rm_practices.check(
            parsed_with_text(text),
            [],
            {"contact_block_complete": {"severity": "fail", "enabled": True}},
        )
        row = findings[0]
        self.assertEqual(row.configured_severity, rm_model.Severity.FAIL)
        self.assertIn("phone", row.message.lower())

    def test_a_phone_number_written_with_single_spaces_is_still_recognized(
        self,
    ) -> None:
        # The discriminating half of the two rejection tests above: the
        # whitespace-run rule must not also reject a real number's own
        # single spaces, or a predicate that never finds a phone would pass
        # both of them.
        parsed = parsed_with_text("Jane Doe\njane.doe@example.com\n+1 (555) 010-0100")
        findings = rm_practices.check(parsed, [], all_enabled())
        row = next(f for f in findings if f.check_id == "contact_block_complete")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)

    def test_contact_block_reads_the_contact_span_when_one_is_recognized(self) -> None:
        # A resume WITH a labeled contact section: the check must read that
        # span's own lines, not merely fall back to the whole document (the
        # negative case above never has a "contact" span, so this is the
        # only test that exercises the span-found branch at all).
        text = (
            "Contact\nEmail: jane.doe@example.com Phone: 202-555-0147\nExperience\nAcme"
        )
        spans = [SectionSpan(name="Contact", canonical="contact", start=0, end=2)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "contact_block_complete")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)

    def test_dates_on_every_role_passes_when_every_role_is_dated(self) -> None:
        text = (
            "Experience\n"
            "Senior Analyst, Example Corp -- 2023-2026\n"
            "- Led a cross-functional initiative.\n"
            "Junior Analyst, Example Corp -- 2020-2022\n"
            "- Mentored two new hires."
        )
        # An extra, non-matching span first, so the lookup helper's loop
        # actually exercises "not this one, keep looking" before matching.
        spans = [
            SectionSpan(name="Skills", canonical="skills", start=0, end=0),
            SectionSpan(name="Experience", canonical="experience", start=0, end=5),
        ]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "dates_on_every_role")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)
        self.assertTrue(row.applicable)

    def test_an_unlisted_bullet_glyph_is_not_counted_as_an_undated_role(self) -> None:
        # Both roles ARE dated; only the bullets lack years. A glyph outside
        # `_BULLET_GLYPHS` used to fall through to "role candidate", so each
        # bullet was counted as an undated role and the check warned on a
        # clean resume -- the real-world shape of it was "27 of 33 role
        # line(s) have no visible date" for a resume with six roles.
        text = (
            "Experience\n"
            "Senior Analyst, Example Corp -- 2023-2026\n"
            "\u25b8 Led a cross-functional initiative.\n"
            "Junior Analyst, Example Corp -- 2020-2022\n"
            "\u25b8 Mentored two new hires."
        )
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=5)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "dates_on_every_role")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)
        self.assertTrue(row.applicable)

    def test_dates_on_every_role_flags_a_role_with_no_visible_date(self) -> None:
        text = (
            "Experience\n"
            "Senior Analyst, Example Corp\n"
            "- Led a cross-functional initiative.\n"
            "Junior Analyst, Example Corp -- 2020-2022\n"
            "- Mentored two new hires."
        )
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=5)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "dates_on_every_role")
        self.assertEqual(row.configured_severity, rm_model.Severity.WARN)
        self.assertTrue(row.applicable)

    def test_dates_on_every_role_is_not_applicable_with_no_experience_section(
        self,
    ) -> None:
        # A non-empty spans list that still lacks "experience" -- distinct
        # from an empty list, and the case the lookup helper's loop must
        # fully exhaust without a match.
        spans = [SectionSpan(name="Skills", canonical="skills", start=0, end=1)]
        findings = rm_practices.check(
            parsed_with_text("Skills\nPython"), spans, all_enabled()
        )
        row = next(f for f in findings if f.check_id == "dates_on_every_role")
        self.assertFalse(row.applicable)

    def test_reverse_chronological_passes_when_most_recent_role_is_first(self) -> None:
        text = (
            "Experience\n"
            "Senior Analyst, Example Corp -- 2023-2026\n"
            "Junior Analyst, Example Corp -- 2020-2022"
        )
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=3)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "reverse_chronological")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)
        self.assertTrue(row.applicable)

    def test_reverse_chronological_flags_roles_listed_oldest_first(self) -> None:
        text = (
            "Experience\n"
            "Junior Analyst, Example Corp -- 2020-2022\n"
            "Senior Analyst, Example Corp -- 2023-2026"
        )
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=3)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "reverse_chronological")
        self.assertEqual(row.configured_severity, rm_model.Severity.WARN)
        self.assertTrue(row.applicable)

    def test_reverse_chronological_not_measured_with_too_few_dates(self) -> None:
        # Regression: 0/1 dated roles cannot be ordered; must not read CLEAN.
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=3)]
        cases = {
            "zero dated roles": "Experience\nSenior Analyst, Example Corp\n- Led it.",
            "one dated role": "Experience\nSenior Analyst -- 2023-2026\n- Led it.",
        }
        not_enough = "Not enough dated roles to verify chronological order."
        for label, text in cases.items():
            with self.subTest(label):
                findings = rm_practices.check(
                    parsed_with_text(text), spans, all_enabled()
                )
                row = next(f for f in findings if f.check_id == "reverse_chronological")
                self.assertEqual(row.outcome, rm_model.Outcome.NOT_MEASURED)
                # The message pins the length-check branch, not the no-section one.
                self.assertEqual(row.message, not_enough)


if __name__ == "__main__":
    unittest.main()
