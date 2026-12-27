"""How a span was RECOGNIZED, held apart from what it is NAMED.

`SectionSpan.canonical` carried two different claims at once. An empty string
meant "the alias table does not name this", and the same empty string was read
by the retired `standard_section_names` check as "this is a section heading
whose name is not standard". Those are not the same statement, and over a
layout corpus of 350 externally-produced documents the difference was the whole
check: it returned `clean` on none of them, accusing icon glyphs, image
alt-text, city lines, job titles and two column headings glued together by
extraction of being badly-named sections.

`origin` says which of the two happened, so neither claim has to be inferred
from the other. A span found by TYPOGRAPHY bounds a section without asserting
anything at all about its name.

**Its one branching reader is gone, and the field stays.** Separating the two
claims left `standard_section_names` unable to reach `VIOLATED` at all, and it
was retired rather than reworded -- `tests/test_heading_checks.py` holds that
decision and its reasoning. What remains here is a producer,
`rm_sections.recognize`, and the `__post_init__` invariant pinning `origin is
ALIAS` to exactly the spans that name a section. That pairing is the point, and
is why the field is not now dead: it is what stops a later reader taking an
empty `canonical` for an accusation again, making the original defect
unstateable rather than merely unlikely.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats_pipeline, rm_model, rm_sections
from src.rm_model import Outcome, SectionSpan, SpanOrigin

_FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: One alias each, so a test reads as a statement about origins rather than
#: about how rich the real table is.
_CANONICAL = {"experience": ["experience"], "skills": ["skills"]}

#: A role line the `emphasized_role_lines.pdf` fixture sets at HEADING size.
#: Quoted from the fixture rather than paraphrased: the assertion below is
#: worthless if this string is not really in the document.
_STYLED_ROLE_LINE = "Senior Data Analyst"


class TestRecognizeRecordsHowEachSpanWasFound(unittest.TestCase):
    """The two routes into a span are now distinguishable from the span itself."""

    def test_an_alias_match_records_an_alias_origin(self) -> None:
        spans = rm_sections.recognize(["Experience", "Acme"], _CANONICAL)
        self.assertEqual([span.origin for span in spans], [SpanOrigin.ALIAS])

    def test_a_typographic_boundary_records_an_emphasis_origin(self) -> None:
        """No alias named it; emphasis alone bounded it, and that is all it claims."""
        lines = ["Experience", "Acme", "Core Skills", "Python"]
        emphasis = [
            rm_model.Emphasis.HEADING,
            rm_model.Emphasis.BODY,
            rm_model.Emphasis.HEADING,
            rm_model.Emphasis.BODY,
        ]
        spans = rm_sections.recognize(lines, _CANONICAL, emphasis=emphasis)
        self.assertEqual(
            [(span.name, span.origin) for span in spans],
            [("Experience", SpanOrigin.ALIAS), ("Core Skills", SpanOrigin.EMPHASIS)],
        )


class TestSpanOriginCannotDisagreeWithItsCanonicalName(unittest.TestCase):
    """The two fields describe one event, so a span that contradicts itself is rejected.

    Without this, a hand-built span could claim an ALIAS origin while naming
    no section -- reintroducing exactly the ambiguity the field was added to
    remove, and silently, since every consumer would simply believe it. The
    guard is the one `Typography.margin_source` already uses for the same
    shape of paired fact.

    This invariant is now the field's principal enforcement rather than one
    guard among several, since no check branches on `origin` any more.
    """

    def test_an_alias_origin_requires_a_canonical_name(self) -> None:
        with self.assertRaises(ValueError):
            SectionSpan(
                name="Core Skills",
                canonical="",
                start=0,
                end=1,
                origin=SpanOrigin.ALIAS,
            )

    def test_an_emphasis_origin_must_name_no_section(self) -> None:
        with self.assertRaises(ValueError):
            SectionSpan(
                name="Experience",
                canonical="experience",
                start=0,
                end=1,
                origin=SpanOrigin.EMPHASIS,
            )


class TestALayoutThatStylesItsRolesStillReadsAsNamed(unittest.TestCase):
    """The corpus shape, end to end through the real seams rather than by hand.

    `emphasized_role_lines.pdf` sets its job titles at the same size as its
    section headings, which is what most community layouts do. Every role line
    is therefore measured `Emphasis.HEADING` and bounds a span -- correctly,
    since it does separate one role from the next -- while naming no section.
    The document's own headings are `PROFESSIONAL EXPERIENCE` and `EDUCATION`,
    both squarely in the alias table.

    **The assertion is deliberately check-agnostic.** It used to name the one
    check that quoted such a line, and that check is retired; pinning the
    guarantee to any single successor would let the defect return through a
    different one. What must stay true of this document is that NO finding
    quotes a role line as though it were a heading.
    """

    def _report(self) -> rm_model.AtsReport:
        return rm_ats_pipeline.build_ats_report(
            _FIXTURES / "emphasized_role_lines.pdf",
            min_margin_inches=1.0,
            min_font_size=10.0,
            check_overrides={},
        )

    def test_the_styled_role_lines_bound_their_own_sections(self) -> None:
        """The positive control: emphasis DID rescue them, so nothing is misattributed.

        Without this, the quoting assertion below would also pass on a
        document whose role lines were never detected at all.
        """
        row = next(
            f for f in self._report().findings if f.check_id == "unrecognized_headings"
        )
        self.assertEqual(row.outcome, Outcome.CLEAN)

    def test_no_finding_quotes_a_styled_role_line(self) -> None:
        """The precise breach: a role line quoted as though it were a heading."""
        for finding in self._report().findings:
            with self.subTest(check_id=finding.check_id):
                self.assertNotIn(_STYLED_ROLE_LINE, finding.message)


if __name__ == "__main__":  # pragma: no cover - unittest CLI entry point
    unittest.main()
