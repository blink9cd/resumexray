"""Bullet detection reads the PAGE, not just the character at line start.

**The defect this module exists to fix.** Detection had three routes -- a
glyph from the `markers` allowlist, an unlisted symbol recognized by shape,
and bare indentation -- and its own docstring recorded that the third was dead
on real documents, because neither extractor preserves leading whitespace. So
both live routes required a marker character to be present in the text layer,
and a layout corpus of 350 externally-produced documents measured what that
costs: not one community theme emitted the conventional bullet character at
line start, and 129 of the 350 (36.9%) recognized zero bullets. Holding the
published text constant, two renderings of the SAME résumé disagreed on the
`quality --strict` exit code in 24.7% of theme pairs.

It failed in both directions at once, which is why a longer glyph list was
never the answer: a hyphen-styled theme counted a bare `-` and a date fragment
as bullets.

**The indentation route was dead only because it read NORMALIZED TEXT.** The
x-coordinate survives one layer down -- `rm_seams` carries per-character
bounding boxes and `rm_pdf_lines` already groups them into lines -- and a
hanging indent is a property of the document rather than of the stylesheet.
That is the signal these tests pin.

Both fixtures are SYNTHETIC (`fixtures/fixture_indentation.py`). No corpus
document is committable and none is used here; the two reconstruct the shapes
the corpus measured.

Deliberately NOT about what the REPORT says when detection finds nothing --
that is `test_quality_no_bullets.py`, which landed first precisely so this
change lands against a report layer that no longer clears bullets it never
found.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_indent, rm_ingest, rm_normalize, rm_role_lines
from src.rm_model import RawParse, SectionSpan
from src.rm_model_enums import SpanOrigin

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_DATA = Path(__file__).resolve().parent.parent / "data" / "sections.json"


def _markers() -> tuple[list[str], int]:
    payload = json.loads(_DATA.read_text(encoding="utf-8"))
    return payload["bullet_markers"], payload["bullet_indent_min_spaces"]


def _detect(name: str) -> tuple[list[str], list[bool]]:
    """Ingest a PDF fixture and run detection exactly as the quality pipeline does.

    Mirrors `ra_quality_pipeline.build_quality_report`'s own three steps rather
    than re-deriving them, so a test that passes here cannot pass against a
    pipeline that threads the geometry differently.
    """
    markers, indent_min = _markers()
    raw = rm_ingest.ingest_source(_FIXTURES / name)
    pages = raw.text.split("\f") if raw.source_format == "pdf" else None
    normalized = rm_normalize.normalize_lines(
        raw.text, pages=pages, markers=markers, indent_min=indent_min
    )
    lines = normalized.text.splitlines()
    indented = normalized.remap(
        rm_indent.list_indent_flags(raw.line_left_edge), default=False
    )
    return lines, rm_normalize.identify_bullets(
        lines, markers, indent_min, indented=indented
    )


def _flagged_text(lines: list[str], flags: list[bool]) -> list[str]:
    return [line.strip() for line, flag in zip(lines, flags, strict=True) if flag]


class HangingIndentIsABullet(unittest.TestCase):
    """A list item marked ONLY by its indent is still a list item."""

    def test_indented_lines_are_detected_as_bullets(self) -> None:
        lines, flags = _detect("hanging_indent_bullets.pdf")
        found = _flagged_text(lines, flags)
        self.assertEqual(
            found,
            [
                "Rebuilt the quarterly reporting pipeline, cutting refresh",
                "Led a team of four analysts across two product lines.",
                "Automated a manual reconciliation covering 40 accounts.",
            ],
        )

    def test_wrapped_continuation_is_not_its_own_bullet(self) -> None:
        """The second line of a wrapped bullet sits at the SAME indent as its first.

        Geometry marks the whole run, first lines and continuations alike, so
        flagging the run wholesale would roughly double the count. The
        lower-case continuation rule separates them -- the same rule
        `rm_bullets` applies downstream, reached here through
        `rm_normalize`'s own primitive rather than by importing `rm_bullets`,
        which would be a cycle.
        """
        lines, flags = _detect("hanging_indent_bullets.pdf")
        wrapped = "time from six hours to under twenty minutes."
        index = next(i for i, line in enumerate(lines) if line.strip() == wrapped)
        self.assertFalse(flags[index])

    def test_flush_left_role_lines_are_not_bullets(self) -> None:
        lines, flags = _detect("hanging_indent_bullets.pdf")
        for text in (
            "Senior Analyst, Example Corp -- 2021-2026",
            "Analyst, Example State Agency -- 2018-2021",
            "EXPERIENCE",
        ):
            index = next(i for i, line in enumerate(lines) if line.strip() == text)
            self.assertFalse(flags[index], text)

    def test_the_defect_is_real_without_geometry(self) -> None:
        """Detection with no geometry offered still finds nothing -- the before state.

        Pins that this fixture genuinely reproduces the measured defect rather
        than being detectable some other way, so the test above cannot pass
        for an accidental reason.
        """
        markers, indent_min = _markers()
        raw = rm_ingest.ingest_source(_FIXTURES / "hanging_indent_bullets.pdf")
        lines = raw.text.splitlines()
        self.assertEqual(
            sum(rm_normalize.identify_bullets(lines, markers, indent_min)), 0
        )


class AMarkerMustIntroduceSomething(unittest.TestCase):
    """The false-positive pole -- answered by content, deliberately not by the page.

    Both shapes the corpus caught came from a hyphen-styled theme whose real
    bullets ALSO carry hyphens, so neither indentation nor how often the
    document uses the marker separates them from the genuine list around
    them. Two vetoes that read the marker against the page were built and
    measured wrong first: refusing an unindented weak marker emptied
    `messy_resume` (eight `- ` bullets, flush left), and requiring the marker
    to repeat emptied `simple_resume` (two). Absence of corroboration is not
    evidence against.
    """

    def test_a_bare_marker_and_a_date_fragment_are_not_bullets(self) -> None:
        lines, flags = _detect("hyphen_prose.pdf")
        self.assertEqual(_flagged_text(lines, flags), [])

    def test_the_false_positive_is_real_without_geometry(self) -> None:
        """The fixture reproduces the defect against the OLD rule, not just the new one.

        `identify_bullets` before this change had no content bar on its
        listed-marker route, so both lines counted. Pinning that here is what
        stops the test above passing for an accidental reason -- and the
        assertion is against the shipped predicate's absence, so it stays
        meaningful without a second copy of the old code.
        """
        markers, _indent_min = _markers()
        raw = rm_ingest.ingest_source(_FIXTURES / "hyphen_prose.pdf")
        opened_by_a_marker = [
            line
            for line in raw.text.splitlines()
            if any(line.lstrip().startswith(marker) for marker in markers)
        ]
        self.assertEqual(opened_by_a_marker, ["-", "- 2021-2026"])

    def test_a_marker_carrying_its_own_separator_still_works(self) -> None:
        """`"o "` is a configured sub-bullet marker and ends in whitespace itself.

        Demanding a separator AFTER it silently stopped it being a marker --
        caught by an existing hyphenation-rejoin test, which is the one that
        cared.
        """
        flags = rm_normalize.identify_bullets(["o functional teams"], ["o "], 2)
        self.assertEqual(flags, [True])

    def test_a_marker_introducing_words_is_untouched(self) -> None:
        markers, indent_min = _markers()
        flags = rm_normalize.identify_bullets(
            ["• Led a team", "- Owned the pipeline"],
            markers,
            indent_min,
            indented=(False, False),
        )
        self.assertEqual(flags, [True, True])


class GeometryIsOptional(unittest.TestCase):
    """A format that cannot measure a page keeps exactly its old behavior."""

    def test_no_geometry_leaves_every_route_unchanged(self) -> None:
        markers, indent_min = _markers()
        lines = ["• Led a team", "- Owned the pipeline", "Plain prose"]
        self.assertEqual(
            rm_normalize.identify_bullets(lines, markers, indent_min),
            rm_normalize.identify_bullets(lines, markers, indent_min, indented=()),
        )

    def test_docx_list_markers_survive(self) -> None:
        """DOCX restores its marker from Word's numbering property, not the page.

        That property is authoritative where a PDF's geometry is inferred, so
        the DOCX path offers no geometry and must keep counting its restored
        markers.
        """
        markers, indent_min = _markers()
        raw = rm_ingest.ingest_source(_FIXTURES / "clean_resume.docx")
        lines = raw.text.splitlines()
        self.assertGreater(
            sum(rm_normalize.identify_bullets(lines, markers, indent_min)), 0
        )
        self.assertEqual(raw.line_left_edge, ())


class ListIndentFlags(unittest.TestCase):
    """`rm_indent.list_indent_flags` -- the page-derived half, in isolation."""

    def test_a_level_indented_from_a_populous_base_is_a_list(self) -> None:
        edges = [72.0] * 5 + [102.0] * 3
        self.assertEqual(
            rm_indent.list_indent_flags(edges),
            (False,) * 5 + (True,) * 3,
        )

    def test_a_second_COLUMN_is_not_an_indent(self) -> None:
        """A column sits far too far right to be a list inset, and must not read as one.

        The measured failure this guards: a naive "further right than the
        modal edge" rule flagged reference blockquotes and the whole of a
        second column as bullets.
        """
        edges = [72.0] * 8 + [430.0] * 6
        self.assertEqual(rm_indent.list_indent_flags(edges), (False,) * 14)

    def test_sub_point_jitter_is_not_an_indent(self) -> None:
        edges = [72.0, 72.4, 71.8, 72.1, 72.0, 72.3]
        self.assertEqual(rm_indent.list_indent_flags(edges), (False,) * 6)

    def test_a_base_needs_a_population_before_it_anchors_anything(self) -> None:
        """One stray line to the left does not make everything right of it a list."""
        edges = [40.0] + [102.0] * 6
        self.assertEqual(rm_indent.list_indent_flags(edges), (False,) * 7)

    def test_no_edges_at_all(self) -> None:
        """An abstaining format hands over nothing -- the ONLY abstention this takes.

        There is deliberately no per-line counterpart, and one stood here
        until `RawParse.line_left_edge` narrowed to `tuple[float, ...]`: a
        `[None, 72.0, None]` case asserting a shape no producer could build.
        A format either measures coordinates for every line or declares none
        at all, because `rm_pdf_lines` builds each line from a row holding at
        least one glyph. `test_docx_list_markers_survive` above covers the
        abstention that does occur, end to end and through the real ingest.
        """
        self.assertEqual(rm_indent.list_indent_flags([]), ())

    def test_each_column_anchors_its_own_list(self) -> None:
        """A two-column page has two body edges, and a list hangs off each.

        Measured on the corpus: one theme's main column began at 177.2 with
        its list items at 201.9, while a sidebar ran at 50.2. A single
        page-wide base would have missed the list entirely.
        """
        edges = [50.0] * 4 + [177.0] * 5 + [202.0] * 3
        flags = rm_indent.list_indent_flags(edges)
        self.assertEqual(flags[:9], (False,) * 9)
        self.assertEqual(flags[9:], (True,) * 3)


class RoleDetectionReadsTheSameSignal(unittest.TestCase):
    """The SECOND detector, whose misses cost more than a miscount.

    `rm_role_lines` classifies a line as bullet-or-role, and `rm_practices`
    reports every non-bullet line under the experience heading as a role. An
    undetected bullet is therefore promoted to a ROLE and then reported as
    undated -- the "27 of 33 role line(s)" shape seen in the field. On a
    markerless theme every bullet in the document takes that path.
    """

    def _parsed(self, name: str) -> RawParse:
        return rm_ingest.ingest_source(_FIXTURES / name)

    def _experience_span(self, parsed: RawParse) -> SectionSpan:
        lines = rm_role_lines.lines_of(parsed)
        start = next(i for i, line in enumerate(lines) if line.strip() == "EXPERIENCE")
        end = next(i for i, line in enumerate(lines) if line.strip() == "EDUCATION")
        return SectionSpan(
            name="EXPERIENCE",
            canonical="experience",
            start=start,
            end=end,
            origin=SpanOrigin.ALIAS,
        )

    def test_indented_bullets_are_not_promoted_to_roles(self) -> None:
        parsed = self._parsed("hanging_indent_bullets.pdf")
        span = self._experience_span(parsed)
        roles = rm_role_lines.role_candidate_lines(parsed, span)
        self.assertEqual(
            [role.strip() for role in roles],
            [
                "Senior Analyst, Example Corp -- 2021-2026",
                "Analyst, Example State Agency -- 2018-2021",
            ],
        )


if __name__ == "__main__":
    unittest.main()
