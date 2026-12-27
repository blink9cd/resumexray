"""`rm_practices` -- best-practice convention checks driven by data.

The specification's own tests are included verbatim, together with the
two groups that read the check CONFIG rather than the checks themselves:
that a per-check disable is first-class, and that a violation names its
offenders.

**The check-by-check discrimination tests live in
`test_practices_discriminate.py`.** They moved there when this suite
reached the repo-wide 500-line cap; that module's
docstring carries the reasoning for why they exist at all, which is that
two of the specification's three tests cannot fail for the reason they name.

Every input is built by `tests/practices_inputs.py`, shared with that
module rather than duplicated.
"""

from __future__ import annotations

import unittest

from src import rm_model, rm_practices
from src.rm_model import SectionSpan
from tests.practices_inputs import (
    all_enabled,
    parsed_with_headshot,
    parsed_with_pages,
    parsed_with_text,
)


class TestPractices(unittest.TestCase):
    """The per-check disable is first-class, not an afterthought (brief, verbatim)."""

    def test_a_disabled_check_reports_not_applicable_rather_than_passing(self) -> None:
        config = {"no_embedded_headshot": {"severity": "info", "enabled": False}}
        findings = rm_practices.check(parsed_with_headshot(), [], config)
        row = next(f for f in findings if f.check_id == "no_embedded_headshot")
        self.assertFalse(row.applicable)

    def test_severity_comes_from_the_data_file_not_the_code(self) -> None:
        config = {"page_count": {"severity": "fail", "enabled": True, "max_pages": 1}}
        findings = rm_practices.check(parsed_with_pages(3), [], config)
        self.assertEqual(findings[0].configured_severity, rm_model.Severity.FAIL)

    def test_inconsistent_date_format_is_detected(self) -> None:
        parsed = parsed_with_text("Jan 2020 - Mar 2021\n03/2021 - 06/2022")
        ids = {
            f.check_id
            for f in rm_practices.check(parsed, [], all_enabled())
            if f.configured_severity
        }
        self.assertIn("consistent_date_format", ids)


class TestPracticesConfigDriven(unittest.TestCase):
    """`check` follows `config`'s own keys -- never a hardcoded seven-item list."""

    def test_only_the_check_ids_present_in_config_are_returned(self) -> None:
        # Two IMPLEMENTED ids. An id with no implementation would also
        # produce a row -- that is the next test's subject -- so using one
        # here would collapse the two cases into one.
        config = {
            "page_count": {"severity": "warn", "enabled": True, "max_pages": 2},
            "no_embedded_headshot": {"severity": "info", "enabled": True},
        }
        findings = rm_practices.check(parsed_with_pages(1), [], config)
        self.assertEqual(
            {f.check_id for f in findings}, {"page_count", "no_embedded_headshot"}
        )

    def test_unknown_check_id_is_reported_not_applicable_never_silently_dropped(
        self,
    ) -> None:
        # A real severity: `_severity` no longer defaults a missing one.
        config = {"some_future_check_not_yet_implemented": {"severity": "warn"}}
        findings = rm_practices.check(parsed_with_pages(1), [], config)
        self.assertEqual(len(findings), 1)
        self.assertFalse(findings[0].applicable)
        self.assertIn("unknown", findings[0].message.lower())

    def test_finding_order_follows_config_order_not_a_fixed_internal_list(self) -> None:
        config = {
            "no_embedded_headshot": {"severity": "info", "enabled": True},
            "page_count": {"severity": "warn", "enabled": True, "max_pages": 2},
        }
        findings = rm_practices.check(parsed_with_pages(1), [], config)
        self.assertEqual(
            [f.check_id for f in findings], ["no_embedded_headshot", "page_count"]
        )


class TestPracticesNameOffenders(unittest.TestCase):
    """Enumerative checks must NAME what they found, not only count it.

    A bare count cannot be sanity-checked by the person reading it: "5 of
    11 role line(s) have no visible date" reads identically whether the
    resume holds five undated roles or the check promoted five bullets to
    roles. That ambiguity is what kept a real bullet-detection defect
    invisible through two attempted fixes, so every assertion here pins
    the OFFENDING TEXT rather than the tally alone.

    All three checks below read `_role_candidate_lines`, so naming is what
    makes that shared helper's actual output visible from three angles.

    The quoting itself -- the cap, the truncation, the whitespace collapse
    -- belongs to `rm_offenders` and is tested directly in
    `test_offenders.py`; what these assert is that each check is WIRED to
    it, which is the half those unit tests cannot see.
    """

    def test_dates_on_every_role_names_the_undated_line(self) -> None:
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
        self.assertIn('"Senior Analyst, Example Corp"', row.message)
        # The DATED role is not an offender and must not be named: a list
        # that names every role would be no more checkable than the count.
        self.assertNotIn("Junior Analyst", row.message)

    def test_reverse_chronological_names_the_pair_that_breaks_the_order(self) -> None:
        text = (
            "Experience\n"
            "Junior Analyst, Example Corp -- 2020-2022\n"
            "Senior Analyst, Example Corp -- 2023-2026"
        )
        spans = [SectionSpan(name="Experience", canonical="experience", start=0, end=3)]
        findings = rm_practices.check(parsed_with_text(text), spans, all_enabled())
        row = next(f for f in findings if f.check_id == "reverse_chronological")
        earlier = '"Junior Analyst, Example Corp -- 2020-2022"'
        later = '"Senior Analyst, Example Corp -- 2023-2026"'
        self.assertIn(earlier, row.message)
        self.assertIn(later, row.message)
        # Order carries the claim: the OLDER role is the one sitting above.
        self.assertLess(row.message.index(earlier), row.message.index(later))

    def test_consistent_date_format_names_a_line_for_each_format(self) -> None:
        findings = rm_practices.check(
            parsed_with_text(
                "Experience\nSenior Analyst -- Jan 2020\nJunior Analyst -- 03/2018"
            ),
            [],
            all_enabled(),
        )
        row = next(f for f in findings if f.check_id == "consistent_date_format")
        self.assertIn("month_year", row.message)
        self.assertIn("numeric_slash", row.message)
        self.assertIn('"Senior Analyst -- Jan 2020"', row.message)
        self.assertIn('"Junior Analyst -- 03/2018"', row.message)


if __name__ == "__main__":
    unittest.main()
