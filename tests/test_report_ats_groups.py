"""Partitioning the CHECKS rows by what this input format can measure."""

from __future__ import annotations

import functools
import unittest
from pathlib import Path

from src import rm_ats_pipeline, rm_rule_basis
from tests import report_render as ra_report
from src.rm_model import AtsFinding, AtsReport, Outcome, Severity
from src.rm_report_ats_groups import (
    _FORMAT_NOUNS,
    group_heading,
    not_measurable_html,
    not_measurable_markdown,
    not_measurable_text,
    partition,
)
from tests.ats_check_findings import pipeline_report

#: The one check that reaches the DISABLED-and-unmeasurable corner below:
#: `data/rule_basis.json` grades it `convention`, so configuration is allowed
#: to switch it off, and declares it PDF-only, so a `.docx` report cannot
#: measure it either. Both halves are needed at once, and no other check has
#: them.
_DISABLE_ME = "page_count"


@functools.cache
def _report_with_a_disabled_check() -> AtsReport:
    """A real `.docx` report with `_DISABLE_ME` switched off in configuration.

    Built by the real pipeline rather than hand-assembled, because the whole
    point of the row under test is that it carries BOTH a genuine
    `applies_to` roster (stamped by `rm_ats_stamps.stamped_with_applicability`)
    and `Outcome.DISABLED` -- and a hand-built `AtsFinding` leaves
    `applies_to` empty, which the first disjunct of `partition` routes to the
    measurable half for an unrelated reason. Paths derive from `__file__` and the settings are the shipped defaults, named
    here for the same reason `tests/ats_check_findings.py` names its own.
    """
    return rm_ats_pipeline.build_ats_report(
        Path(__file__).resolve().parent.parent
        / "tests"
        / "fixtures"
        / "samples"
        / "clean_resume.docx",
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides={_DISABLE_ME: {"enabled": False}},
    )


class TestPartition(unittest.TestCase):
    """`partition` splits a report's findings by measurability, grouped."""

    def test_a_pdf_report_groups_the_two_docx_checks_by_their_rosters(self) -> None:
        measurable, groups = partition(pipeline_report("pdf"))
        self.assertEqual([c.check_id for c in measurable][:1], ["multi_column"])
        # Two rows, two groups, because their rosters differ. `layout_tables`
        # is declared measurable on BOTH `docx` and `text`
        # (`data/rule_basis.json`, confirmed by
        # `tests/test_check_applicability_matrix.py`'s own hand-authored
        # matrix) -- not `docx` alone, which is what the check's NAME might
        # suggest -- while `text_boxes` is `docx` alone, since plain text
        # cannot carry a box. A PDF measures neither, so each is grouped
        # under the heading naming the formats that would. Groups sort by
        # their roster as a list of `FORMAT_ORDER` positions, so the
        # `.docx`-only roster sorts before the one that extends it.
        self.assertEqual(
            [(h, [r.check_id for r in rows]) for h, rows in groups],
            [
                ("Measurable on a .docx", ["text_boxes"]),
                ("Measurable on a .docx or plain text", ["layout_tables"]),
            ],
        )

    def test_a_docx_report_groups_the_twelve_pdf_checks(self) -> None:
        _, groups = partition(pipeline_report("docx"))
        self.assertEqual([h for h, _ in groups], ["Measurable on a PDF"])
        self.assertEqual(
            [r.check_id for _, rows in groups for r in rows],
            [
                "multi_column",
                "outlined_text_page",
                "broken_font_encoding",
                "forbidden_extraction",
                "structure_tags",
                "background_fill_text",
                "microtext",
                "off_page_text",
                "sparse_trailing_page",
                "divergent_reading_order",
                "divergent_engines",
                "page_count",
            ],
        )

    def test_a_text_report_has_three_groups_in_canonical_order(self) -> None:
        _, groups = partition(pipeline_report("text"))
        self.assertEqual(
            [h for h, _ in groups],
            [
                "Measurable on a PDF",
                "Measurable on a PDF or a .docx",
                "Measurable on a .docx",
            ],
        )

    def test_an_html_input_groups_exactly_as_text_does(self) -> None:
        """The one place a fourth source format could be silently forgotten."""
        self.assertEqual(
            partition(pipeline_report("html"))[1], partition(pipeline_report("text"))[1]
        )

    def test_a_document_reason_row_stays_in_the_measurable_half(self) -> None:
        """`consistent_date_format` with no dates is about the FILE, not the format."""
        measurable, _ = partition(pipeline_report("pdf"))
        self.assertIn("consistent_date_format", {c.check_id for c in measurable})

    def test_a_disabled_row_stays_in_the_measurable_half(self) -> None:
        """The carve-out `apply_applicability` makes must survive the partition.

        `tests/test_apply_applicability.py` pins the post-pass leaving a
        DISABLED row's WORDING alone; nothing pinned the partition leaving
        its SECTION alone, and it did not -- a check the operator switched
        off was filed under "Measurable on a PDF", advising an export that
        would still produce no verdict.
        """
        report = _report_with_a_disabled_check()
        row = next(f for f in report.findings if f.check_id == _DISABLE_ME)
        # Both halves of the corner, asserted rather than assumed: the row
        # really is disabled, and the roster really does exclude `.docx`.
        self.assertIs(row.outcome, Outcome.DISABLED)
        self.assertNotIn("docx", row.applies_to)
        self.assertTrue(row.applies_to)

        measurable, groups = partition(report)
        self.assertIn(_DISABLE_ME, {f.check_id for f in measurable})
        self.assertNotIn(_DISABLE_ME, {f.check_id for _, rows in groups for f in rows})

    def test_a_group_keeps_the_report_row_order(self) -> None:
        report = pipeline_report("text")
        _, groups = partition(report)
        order = [f.check_id for f in report.findings]
        for _, rows in groups:
            with self.subTest(rows=[f.check_id for f in rows]):
                ids = [f.check_id for f in rows]
                self.assertEqual(ids, sorted(ids, key=order.index))


class TestNotMeasurableText(unittest.TestCase):
    """The second section renders as a list, never as a second grid."""

    def test_the_section_is_a_list_not_a_grid(self) -> None:
        lines = not_measurable_text(partition(pipeline_report("docx"))[1])
        self.assertFalse(any("┌" in line or "│" in line for line in lines))
        self.assertEqual(lines[0], "NOT MEASURABLE FOR THIS FORMAT")

    def test_no_section_when_the_format_measures_everything(self) -> None:
        self.assertEqual(not_measurable_text([]), [])


class TestNotMeasurableMarkdown(unittest.TestCase):
    """The second section as nested Markdown bullets, one heading per group."""

    def test_the_heading_is_sentence_case_not_title_case(self) -> None:
        # Style consistency rule: `_SECTION_TITLE.title()` would
        # give "Not Measurable For This Format", clashing with this
        # renderer family's own sentence-case headings ("## Extracted
        # text", "## Links").
        lines = not_measurable_markdown(partition(pipeline_report("docx"))[1])
        self.assertEqual(lines[0], "## Not measurable for this format")

    def test_every_group_heading_and_check_id_appear_as_bullets(self) -> None:
        _, groups = partition(pipeline_report("text"))
        joined = "\n".join(not_measurable_markdown(groups))
        for heading, rows in groups:
            self.assertIn(f"**{heading}**", joined)
            for finding in rows:
                self.assertIn(f"- `{finding.check_id}` -- {finding.message}", joined)

    def test_no_section_when_the_format_measures_everything(self) -> None:
        self.assertEqual(not_measurable_markdown([]), [])


class TestNotMeasurableHtml(unittest.TestCase):
    """The second section as HTML, escaped like every other renderer here."""

    def test_the_heading_is_sentence_case_not_title_case(self) -> None:
        rendered = not_measurable_html(partition(pipeline_report("docx"))[1])
        self.assertIn("<h2>Not measurable for this format</h2>", rendered)

    def test_every_group_heading_and_check_id_appear(self) -> None:
        _, groups = partition(pipeline_report("text"))
        rendered = not_measurable_html(groups)
        for heading, rows in groups:
            self.assertIn(f"<h3>{heading}</h3>", rendered)
            for finding in rows:
                self.assertIn(f"<code>{finding.check_id}</code>", rendered)
                self.assertIn(finding.message, rendered)

    def test_a_check_id_or_message_is_escaped_not_interpolated(self) -> None:
        # Hand-built rather than a real finding: no shipped check_id or
        # message needs escaping today, so this is the only way to prove
        # the renderer would still be safe if one ever did.
        finding = AtsFinding(
            check_id="<script>",
            configured_severity=Severity.WARN,
            message="<b>bold</b> & unescaped",
            suggestion="",
            outcome=Outcome.NOT_MEASURED,
        )
        rendered = not_measurable_html([("Measurable on a PDF", [finding])])
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("<b>bold</b>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt; &amp; unescaped", rendered)

    def test_no_section_when_the_format_measures_everything(self) -> None:
        self.assertEqual(not_measurable_html([]), "")


class TestGroupedSectionRendersIdenticallyEverywhere(unittest.TestCase):
    """The grouped NOT MEASURABLE section, asserted across all three renderers.

    These two tests exercise the full `ra_report.render`/`render_html`
    dispatch rather than
    `not_measurable_markdown`/`not_measurable_html` directly, but the
    grouped section is what they are actually about, so they belong beside
    this module's other `partition`-driven tests, not in the renderer
    suite. The parity they prove matters -- this renderer family once
    silently dropped a whole section from HTML for four reviews.
    """

    def test_every_renderer_names_every_unmeasurable_check(self) -> None:
        """The three formats are interchangeable views; a missing section is a hole."""
        for fmt in ("pdf", "docx", "text"):
            with self.subTest(fmt=fmt):
                report = pipeline_report(fmt)
                _, groups = partition(report)
                expected = {f.check_id for _, rows in groups for f in rows}
                for rendered in (
                    ra_report.render(report, "text"),
                    ra_report.render(report, "markdown"),
                    ra_report.render_html(report),
                ):
                    for check_id in expected:
                        self.assertIn(check_id, rendered)

    def test_every_renderer_shows_the_group_headings(self) -> None:
        """Each group heading (e.g. "Measurable on a PDF") appears in every format."""
        for fmt in ("pdf", "docx", "text"):
            with self.subTest(fmt=fmt):
                report = pipeline_report(fmt)
                headings = [h for h, _ in partition(report)[1]]
                for rendered in (
                    ra_report.render(report, "text"),
                    ra_report.render(report, "markdown"),
                    ra_report.render_html(report),
                ):
                    for heading in headings:
                        self.assertIn(heading, rendered)


class TestGroupHeading(unittest.TestCase):
    """`group_heading` names the formats that WOULD answer a check, in order."""

    def test_a_single_format_names_just_that_format(self) -> None:
        self.assertEqual(group_heading(("pdf",)), "Measurable on a PDF")

    def test_two_formats_are_joined_in_canonical_order_not_argument_order(self) -> None:
        self.assertEqual(
            group_heading(("text", "docx")), "Measurable on a .docx or plain text"
        )

    def test_every_declarable_format_has_a_noun(self) -> None:
        """The last hand-written copy of the format set, gated against the roster.

        `_FORMAT_NOUNS` maps a format key to the English name a person reads,
        so it cannot be derived from `rm_rule_basis.FORMAT_ORDER` the way
        `FORMATS` now is. Without this, a fourth declarable format would be a
        `KeyError` raised inside `group_heading` at render time, on that
        format alone -- and only for a report that actually has a group.
        """
        self.assertEqual(set(_FORMAT_NOUNS), set(rm_rule_basis.FORMATS))


if __name__ == "__main__":
    unittest.main()
