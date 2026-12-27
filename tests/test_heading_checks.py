"""The heading claims, narrowed to the one that can still be falsified.

**Why both moved at once.** Before structural emphasis was wired, an unaliased
heading bounded no section, so `unrecognized_headings` (filed `mechanical`) and
`standard_section_names` (filed `convention`) happened to fire on the same
lines and nobody had to say which claim was which. Wiring separated them:

- `unrecognized_headings` claims content is MISATTRIBUTED. That is true only of
  a heading that bounds nothing. Once typography rescues a heading into
  bounding its own section, the claim is not merely too severe -- it is false,
  which is why narrowing the check beats tuning its severity. It ships.
- `standard_section_names` claimed a heading uses a non-conventional NAME. It
  compared the heading's text against the CANONICAL word, so every legitimate
  alias -- "Professional Experience", "Work History" -- was reported as
  non-standard and advised to rename itself to "Experience". That is the exact
  unsourceable exact-whitelist advice this project's design rule rejected.
  Reading the span's empty `canonical` instead was the second wrong answer,
  and a measured one: it accused every typographically-emphasized line, which
  on a real layout is a job title, a city, an icon glyph or the candidate's
  own name. Narrowing it to `SpanOrigin` left it unable to fail at all, and it
  is now RETIRED -- `TheConventionCheckIsRetiredTest` below holds that
  decision, and `tests/test_span_origin.py` holds what `SpanOrigin` is still
  for once no check branches on it.

The ground they partitioned is unchanged; one side of it is simply no longer
claimed. A heading that bounds nothing is mechanical, and a heading typography
rescued into bounding its own section has its content attributed correctly
while its wording is a question this tool declines rather than guesses at.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import (
    rm_ats_pipeline,
    rm_model,
    rm_paths,
    rm_practices,
    rm_sections,
    rm_trap_catalog,
)
from src.rm_model import (
    LayoutSignals,
    RawParse,
    SectionSpan,
    SpanOrigin,
    Typography,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _canonical() -> dict[str, list[str]]:
    payload = json.loads(
        rm_paths.data_file("sections.json").read_text(encoding="utf-8")
    )
    return payload["canonical"]


def _parsed(text: str) -> RawParse:
    """A minimal `RawParse` -- the heading checks here read only `spans`."""
    return RawParse(
        text=text,
        source_format="pdf",
        page_count=1,
        layout=LayoutSignals(
            has_tables=False,
            est_columns=1,
            contact_in_header_footer=False,
            is_image_only=False,
            embedded_image_count=0,
            text_box_word_counts=(),
            extraction=None,
            extractable_chars=0,
            total_content_chars=0,
        ),
        typography=Typography(applicable=False, min_body_pt=None),
        sections=(),
    )


def _all_enabled() -> dict[str, dict[str, object]]:
    """Mirrors `data/best_practices.json`'s shape; only the heading rows matter."""
    return {
        "page_count": {"severity": "warn", "enabled": True, "max_pages": 2},
        "contact_block_complete": {"severity": "fail", "enabled": True},
        "dates_on_every_role": {"severity": "warn", "enabled": True},
        "consistent_date_format": {"severity": "warn", "enabled": True},
        "reverse_chronological": {"severity": "warn", "enabled": True},
        "no_embedded_headshot": {"severity": "info", "enabled": True},
    }


class UnrecognizedHeadingsReportsOnlyWhatBoundsNothingTest(unittest.TestCase):
    """The mechanical claim is misattribution, so only an unbounded heading qualifies."""

    CANONICAL = {"experience": ["experience"]}

    def test_a_heading_that_bounds_nothing_is_still_reported(self) -> None:
        lines = ["Experience", "Acme", "MY SUPERPOWERS", "Fast"]
        found = rm_sections.unrecognized_headings(lines, self.CANONICAL)
        self.assertEqual(found, ['"MY SUPERPOWERS"'])

    def test_a_heading_rescued_into_bounding_a_span_is_not_reported(self) -> None:
        """Typography bounded it, so nothing is misattributed and nothing is claimed."""
        lines = ["Experience", "Acme", "MY SUPERPOWERS", "Fast"]
        spans = [
            SectionSpan(name="Experience", canonical="experience", start=0, end=2),
            SectionSpan(
                name="MY SUPERPOWERS",
                canonical="",
                start=2,
                end=4,
                origin=SpanOrigin.EMPHASIS,
            ),
        ]
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL, spans=spans), []
        )

    def test_passing_no_spans_reports_everything_unbounded(self) -> None:
        """A text-only caller keeps exactly today's answer -- plain text abstains."""
        lines = ["Experience", "Acme", "MY SUPERPOWERS", "Fast"]
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL, spans=()),
            rm_sections.unrecognized_headings(lines, self.CANONICAL),
        )

    def test_the_offending_line_is_quoted_and_whitespace_collapsed(self) -> None:
        """Extracted text carries the document's padding; the report must not."""
        lines = ["Experience", "Acme", "  MY   SUPERPOWERS  ", "Fast"]
        self.assertEqual(
            rm_sections.unrecognized_headings(lines, self.CANONICAL),
            ['"MY SUPERPOWERS"'],
        )


class TheTwoChecksNeverContradictEachOtherTest(unittest.TestCase):
    """One report must not answer the same question two ways.

    Only one of the two now ships. The class keeps its name and its fixture
    because the guarantee it states is unchanged and is the reason the
    convention check could be retired at all: this document must not be
    accused, and there is now exactly one check left that could accuse it.
    """

    def test_a_typography_bearing_document_accuses_neither_way(self) -> None:
        """ "Core Skills" bounds its own section, so neither claim is true of it.

        Its content is attributed correctly, which is what retires the
        mechanical claim; and emphasis says nothing about wording, which is
        what retired the convention one -- as a check, not merely as a verdict
        on this document. Nothing in the report may name the span.
        """
        report = rm_ats_pipeline.build_ats_report(
            _FIXTURES / "mixed_case_headings.pdf",
            min_margin_inches=1.0,
            min_font_size=10.0,
            check_overrides={},
        )
        rows = {f.check_id: f for f in report.findings}
        self.assertEqual(
            rows["unrecognized_headings"].configured_severity, rm_model.Severity.INFO
        )
        for finding in report.findings:
            with self.subTest(check_id=finding.check_id):
                self.assertNotIn("Core Skills", finding.message)

    def test_a_plain_text_document_reports_the_mechanical_claim(self) -> None:
        """No typography means nothing bounds it, so the misattribution IS live."""
        found = rm_sections.unrecognized_headings(
            ["Experience", "Acme", "CORE SKILLS", "Python"],
            {"experience": ["experience"]},
        )
        self.assertEqual(found, ['"CORE SKILLS"'])


class TrapMessagesStateWhatIsActuallyMeasuredTest(unittest.TestCase):
    """A pass message that outlives what its check measures is a false statement."""

    def test_the_pass_message_speaks_of_bounding_not_of_conventional_names(
        self,
    ) -> None:
        message = rm_trap_catalog.PASS_MESSAGES["unrecognized_headings"]
        self.assertIn("bound", message.lower())
        self.assertNotIn("conventional", message.lower())


if __name__ == "__main__":  # pragma: no cover - unittest CLI entry point
    unittest.main()


class TheConventionCheckIsRetiredTest(unittest.TestCase):
    """`standard_section_names` no longer ships, because it could not fail.

    Reading `SpanOrigin` left the check judging only spans the alias table had
    NAMED, and such a span carries a canonical name by construction -- so
    `VIOLATED` became unreachable and the row asserted a tautology. Measured
    over 350 externally-produced documents it read 288 clean, 62 not_measured,
    0 violated, and the zero is structural rather than a property of that
    corpus.

    Retiring it rather than rewording it is the decision this class pins. The
    bar is whether a row changes what a reader does, and each outcome failed
    it: the clean row rendered `PASS` with an empty NOTES cell, and both
    not_measured messages restate what the PARSABILITY block already reports
    per BLOCK ("education: missing"), which is strictly more specific. The
    falsifiable half of the question stays with `unrecognized_headings`.

    Giving it back a failing case was rejected based on corpus measurements:
    a typography-bounded span the table cannot name is overwhelmingly a job
    title, an employer line, a city or an icon glyph, and no text-only test
    separates `'San Francisco, USA'` from `'Core Skills'`. That path rebuilds
    the exact false-accusation defect
    `SpanOrigin` removed.

    `rm_trap_catalog`'s "a trap that RAN and found nothing must say so as a row
    of its own" does not bind here: it forbids silently omitting a LIVE check
    so a reader cannot confuse "ran and passed" with "never ran". A retired
    check leaves no such ambiguity.
    """

    def test_the_shipped_config_does_not_name_it(self) -> None:
        checks = json.loads(
            rm_paths.data_file("best_practices.json").read_text(encoding="utf-8")
        )["checks"]
        self.assertNotIn("standard_section_names", checks)

    def test_no_implementation_survives_for_it(self) -> None:
        self.assertNotIn("standard_section_names", rm_practices._CHECKS)

    def test_the_shipped_config_and_the_implementations_agree_exactly(self) -> None:
        """Guards BOTH directions, so a half-done retirement cannot pass.

        The row-per-key contract means `best_practices.json` decides which
        checks run, so a key left behind would ship a row with no
        implementation, and an implementation left behind would be dead code
        no config reaches.
        """
        checks = json.loads(
            rm_paths.data_file("best_practices.json").read_text(encoding="utf-8")
        )["checks"]
        self.assertEqual(set(checks), set(rm_practices._CHECKS))

    def test_a_real_report_carries_no_such_row(self) -> None:
        report = rm_ats_pipeline.build_ats_report(
            _FIXTURES / "mixed_case_headings.pdf",
            min_margin_inches=1.0,
            min_font_size=10.0,
            check_overrides={},
        )
        self.assertNotIn(
            "standard_section_names", {f.check_id for f in report.findings}
        )
