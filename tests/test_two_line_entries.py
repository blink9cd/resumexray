"""A role entry that spans two lines is one role, not one role and one gap.

The commonest résumé layout there is puts the job title and its dates on one
line and the employer and location on the next:

    Principal Engineer          Feb. 2018-Present
    Example Corp                Somewhere, State

`role_candidate_lines` returns both, `dates_on_every_role` called both roles,
and the second has no date on it -- so a résumé with seven such entries was
told that seven of its fourteen roles were undated. Found on a real document
whose dates were, in fact, all perfectly visible.

**The rule is document-relative, like the typographic one beside it.** If the
dated lines in a section are CONSISTENTLY followed by an undated non-bullet
line, that is the shape of this document's entries -- not a repeated
omission. A résumé that dates most entries and genuinely leaves one out shows
no such pattern, and is still reported.

**Adjacency is measured on raw lines, never on the candidate list.** Bullets
are not candidates, so on the candidate list an undated role three bullets
below a dated one looks adjacent to it. That would have excluded exactly the
true positive this check exists for -- `messy_resume`'s undated role, which
follows its predecessor's bullets.
"""

from __future__ import annotations

import unittest

from src import rm_practices
from src.rm_model import (
    Emphasis,
    LayoutSignals,
    AtsFinding,
    RawParse,
    SectionSpan,
    Severity,
    Typography,
)


def _finding(lines: list[str]) -> AtsFinding:
    """The `dates_on_every_role` row for `lines`, all set identically."""
    parsed = RawParse(
        text="\n".join(lines),
        source_format="docx",
        page_count=1,
        layout=LayoutSignals(
            has_tables=False,
            est_columns=1,
            contact_in_header_footer=None,
            is_image_only=False,
            embedded_image_count=0,
            text_box_word_counts=(),
            extraction=None,
            extractable_chars=0,
            total_content_chars=0,
        ),
        typography=Typography(applicable=True, min_body_pt=11.0),
        sections=(),
        line_emphasis=tuple([Emphasis.BODY] * len(lines)),
        line_italic=tuple([False] * len(lines)),
    )
    span = SectionSpan(
        name="EXPERIENCE", canonical="experience", start=0, end=len(lines)
    )
    return next(
        f
        for f in rm_practices.check(
            parsed,
            [span],
            {"dates_on_every_role": {"severity": "warn", "enabled": True}},
        )
        if f.check_id == "dates_on_every_role"
    )


class TestTwoLineEntriesAreOneRole(unittest.TestCase):
    """The defect: the employer half of an entry counted as an undated role."""

    def test_a_document_of_two_line_entries_passes(self) -> None:
        row = _finding(
            [
                "EXPERIENCE",
                "Principal Engineer\tFeb. 2018-Present",
                "Example Corp\tSomewhere, State",
                "- Led a migration of 40 pipelines.",
                "Senior Engineer\tDec. 2014-Feb. 2018",
                "Example Labs\tElsewhere, State",
                "- Built 3 forecasting models.",
            ]
        )
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_a_SINGLE_entry_is_not_a_pattern_and_is_reported(self) -> None:
        # The floor, and the reason it exists. One dated line followed by one
        # undated line is mechanically identical whether it is a two-line
        # entry or a genuinely undated second role -- so with a single
        # instance there is no evidence either way, and the check reports.
        row = _finding(
            [
                "EXPERIENCE",
                "Principal Engineer\tFeb. 2018-Present",
                "Example Corp\tSomewhere, State",
                "- Led a migration of 40 pipelines.",
            ]
        )
        self.assertEqual(row.configured_severity, Severity.WARN)


class TestAGenuinelyUndatedRoleStillFires(unittest.TestCase):
    """The true positive the rule must not swallow."""

    def test_an_undated_role_after_bullets_is_reported(self) -> None:
        # `messy_resume`'s shape. The undated role follows its predecessor's
        # BULLETS, so no two-line pattern exists and it is reported.
        row = _finding(
            [
                "EXPERIENCE",
                "Junior Analyst, Example Labs -- 2015-2018",
                "- Helped with reporting tasks.",
                "Analyst, Example Corp -- 2018-2021",
                "- Managed the weekly cycle.",
                "Senior Analyst, Example Group",
            ]
        )
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertIn("Senior Analyst, Example Group", row.message)

    def test_one_pattern_instance_against_one_counterexample_reports_both(
        self,
    ) -> None:
        # Half and half is not a document format, it is ambiguity, and the
        # check reports rather than guessing which reading was meant.
        row = _finding(
            [
                "EXPERIENCE",
                "Principal Engineer\tFeb. 2018-Present",
                "Example Corp\tSomewhere, State",
                "Senior Engineer\tDec. 2014-Feb. 2018",
                "- Built 3 forecasting models.",
                "Staff Engineer, Example Labs",
            ]
        )
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_a_document_with_no_dated_line_reports_everything(self) -> None:
        row = _finding(
            ["EXPERIENCE", "Principal Engineer", "Example Corp", "Senior Engineer"]
        )
        self.assertEqual(row.configured_severity, Severity.WARN)


class TestAdjacencyIsMeasuredOnRawLines(unittest.TestCase):
    """The distinction that decides whether the true positive survives."""

    def test_bullets_between_break_the_adjacency(self) -> None:
        # On the CANDIDATE list this undated line is adjacent to a dated one;
        # on the raw lines it is not, because bullets sit between them. The
        # raw reading is the correct one and this pins it.
        row = _finding(
            [
                "EXPERIENCE",
                "Principal Engineer\tFeb. 2018-Present",
                "- Led a migration of 40 pipelines.",
                "- Mentored 4 junior analysts.",
                "Staff Engineer, Example Labs",
            ]
        )
        self.assertEqual(row.configured_severity, Severity.WARN)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
