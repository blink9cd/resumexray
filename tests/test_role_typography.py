"""A role line is one that looks like the DATED lines of its own document.

`dates_on_every_role` never identified roles. `role_candidate_lines` returns
every non-blank, non-bullet, non-continuation line inside the experience
span, and the check called all of them roles -- so a résumé that groups its
bullets under sub-headings had each sub-heading reported as a role missing a
date. Found on a real document: four competency sub-headings reported as
"4 of 6 role line(s) have no visible date".

**The rule now is comparative, not a model of what a role looks like.** The
lines that DO carry dates are, by construction, roles; their typographic
signature is what a role looks like *in this document*. An undated line
sharing that signature is a role missing its date; one that differs is
something else. Nothing here encodes "italic means sub-heading" or any other
convention -- a document that sets sub-headings in bold, or larger, or in
small caps is served by the same comparison.

**It degrades honestly.** Where a document gives no typographic signal at all
-- plain text, or a résumé setting every line identically -- every undated
line matches the dated ones and the check reports exactly what it always did.
That is the fallback, not a failure: with no evidence of a distinction there
is no basis for excluding anything.

Corpus measurements shaped this heuristic; the one worth repeating is that SIZE
alone was not enough. The document that exposed the defect sets its
sub-headings in italics at body size, so `rm_emphasis` -- which measures size
against the document's modal body --
saw `body` for every line in the section.
"""

from __future__ import annotations

import unittest

from pathlib import Path

from src import rm_ats_pipeline, rm_practices
from src.rm_model import (
    AtsFinding,
    Emphasis,
    LayoutSignals,
    RawParse,
    Severity,
    Typography,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"

_EXPERIENCE = "EXPERIENCE"


def _parsed(
    lines: list[str],
    *,
    italic: list[bool | None] | None = None,
    emphasis: list[Emphasis] | None = None,
) -> RawParse:
    """A `RawParse` over `lines`, with one typography entry per line."""
    return RawParse(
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
        line_emphasis=tuple(emphasis or [Emphasis.BODY] * len(lines)),
        line_italic=tuple(italic if italic is not None else [False] * len(lines)),
    )


def _dates_finding(parsed: RawParse) -> AtsFinding:
    """The `dates_on_every_role` row for `parsed`, sections recognized simply."""
    spans = rm_practices.rm_role_lines.SectionSpan(
        name=_EXPERIENCE,
        canonical="experience",
        start=0,
        end=len(parsed.text.splitlines()),
    )
    findings = rm_practices.check(
        parsed,
        [spans],
        {"dates_on_every_role": {"severity": "warn", "enabled": True}},
    )
    return next(f for f in findings if f.check_id == "dates_on_every_role")


class TestSubHeadingsAreNotRoles(unittest.TestCase):
    """The defect: an undated line set differently from the dated ones."""

    def _billy_shape(self, *, italic_subheadings: bool) -> RawParse:
        # The real document's shape: a dated role line, an undated
        # sub-heading, its bullets, then the same again.
        #
        # The MIDDLE sub-heading follows a bullet on purpose. One sitting
        # directly under a dated line is excluded by POSITION
        # (`_entry_continuations`) whatever its slant, so it proves nothing
        # about typography; only a bullet-separated one can isolate that rule.
        lines = [
            _EXPERIENCE,
            "Principal Engineer | Example Corp | 2021-2026",
            "Platform Migration & Tooling",
            "- Lead developer for the shared build pipeline.",
            "Reporting & Data Quality",
            "- Rebuilt the weekly metrics pack.",
            "Senior Engineer | Example Labs | 2011-2021",
            "Delivery & Mentoring",
            "- Reviewed 12 designs across three teams.",
        ]
        marks: list[bool | None] = [False] * len(lines)
        if italic_subheadings:
            for index in (2, 4, 7):
                marks[index] = True
        return _parsed(lines, italic=marks)

    def test_italic_subheadings_are_not_reported_as_undated_roles(self) -> None:
        row = self._dates(self._billy_shape(italic_subheadings=True))
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_the_same_lines_ARE_reported_when_nothing_distinguishes_them(
        self,
    ) -> None:
        # The paired case, and the one that keeps the rule honest: identical
        # text, identical structure, no typographic distinction.
        #
        # Only the BULLET-SEPARATED sub-heading survives to be reported here.
        # The other two sit directly under dated lines, so
        # `_entry_continuations` accounts for them whatever their slant --
        # which is exactly why the fixture puts one out of that rule's reach.
        # That single row is what proves the typographic rule, not position,
        # did the work in the italic case above.
        row = self._dates(self._billy_shape(italic_subheadings=False))
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertIn("Reporting & Data Quality", row.message)

    def _dates(self, parsed: RawParse) -> AtsFinding:
        return _dates_finding(parsed)


class TestATrueUndatedRoleSurvives(unittest.TestCase):
    """The true positive the narrowing alternative would have thrown away."""

    def test_an_undated_role_matching_the_dated_ones_is_still_reported(
        self,
    ) -> None:
        # `messy_resume`'s shape: three role lines set identically, one of
        # them missing its date. Nothing distinguishes it, so it is a role.
        row = _dates_finding(
            _parsed(
                [
                    _EXPERIENCE,
                    "Junior Analyst, Example Labs -- 2015-2018",
                    "Analyst, Example Corp -- 2018-2021",
                    "Senior Analyst, Example Group",
                ]
            )
        )
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertIn("Senior Analyst, Example Group", row.message)

    def test_a_size_difference_discriminates_too_not_only_italics(self) -> None:
        # Nothing here is italic-specific: a document setting its
        # sub-headings LARGER is served by the same comparison.
        row = _dates_finding(
            _parsed(
                [
                    _EXPERIENCE,
                    "Analyst, Example Corp -- 2018-2021",
                    "Areas of Focus",
                ],
                emphasis=[
                    Emphasis.HEADING,
                    Emphasis.BODY,
                    Emphasis.HEADING,
                ],
            )
        )
        self.assertEqual(row.configured_severity, Severity.INFO)


class TestTheHonestFallbacks(unittest.TestCase):
    """What happens when the document supplies no signal to compare against."""

    def test_plain_text_reports_every_undated_line_as_before(self) -> None:
        # No typography at all: every signature is identical, so nothing is
        # excluded and the check behaves exactly as it did before.
        row = _dates_finding(
            _parsed(
                [
                    _EXPERIENCE,
                    "Analyst, Example Corp -- 2018-2021",
                    "Senior Analyst, Example Group",
                ],
                italic=[None, None, None],
                emphasis=[Emphasis.UNKNOWN] * 3,
            )
        )
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_no_dated_line_at_all_reports_every_candidate(self) -> None:
        # With nothing dated there is no signature to learn from, so the
        # check cannot exclude anything -- and a résumé whose experience
        # section carries no date at all is exactly what it should report.
        row = _dates_finding(
            _parsed(
                [_EXPERIENCE, "Analyst, Example Corp", "Senior Analyst, Example Group"],
                italic=[False, True, False],
            )
        )
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertIn("2 of 2", row.message)


class TestAgainstTheRealFixturesInBothFormats(unittest.TestCase):
    """The claim measured end to end, through both real parsers.

    Everything above drives `rm_practices` with a hand-built `RawParse`,
    which proves the RULE but not that either format can supply the evidence
    it needs. These four cases prove the whole path -- and the pair is what
    makes the invariance testable: python-docx reports `run.italic`, while a
    PDF records no italic flag at all and the slant is read off each glyph's
    FONT NAME. Two independent routes to one answer is exactly where a
    cross-format claim can quietly fail.
    """

    def _row(self, name: str) -> AtsFinding:
        report = rm_ats_pipeline.build_ats_report(
            FIXTURES / name,
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        return next(f for f in report.findings if f.check_id == "dates_on_every_role")

    def test_italic_subheadings_are_excluded_in_docx(self) -> None:
        self.assertEqual(
            self._row("italic_subheadings.docx").configured_severity, Severity.INFO
        )

    def test_italic_subheadings_are_excluded_in_pdf(self) -> None:
        self.assertEqual(
            self._row("italic_subheadings.pdf").configured_severity, Severity.INFO
        )

    def test_the_plain_control_still_reports_them_in_docx(self) -> None:
        # Without the control this suite could not tell "the typography was
        # read" from "undated lines are never reported any more".
        self.assertEqual(
            self._row("plain_subheadings.docx").configured_severity, Severity.WARN
        )

    def test_the_plain_control_still_reports_them_in_pdf(self) -> None:
        self.assertEqual(
            self._row("plain_subheadings.pdf").configured_severity, Severity.WARN
        )

    def test_both_formats_agree_on_the_italic_pair(self) -> None:
        # The invariance itself, asserted on the VERDICT rather than on the
        # flags: two formats agreeing about a line's slant is only useful if
        # they then agree about the document.
        self.assertEqual(
            self._row("italic_subheadings.docx").configured_severity,
            self._row("italic_subheadings.pdf").configured_severity,
        )


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
