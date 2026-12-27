"""Unit tests for `rm_report_ats` -- the `ats` report family's four renderers.

Driven through `ra_report.render` / `render_html` rather than the family
module directly: the dispatch is part of the contract these renderers ship
under, and every earlier phase's tests reach them the same way.

**Every section is asserted in all three text-shaped formats.** The formats
are advertised as interchangeable views of one report, and the one section
that had no per-format parity assertion (Parsability) was silently missing
from HTML through four reviews. Each "not applicable" assertion is paired
with one driving the SAME code path to "none found", so neither can pass
vacuously.
"""

from __future__ import annotations

import json
import unittest

from tests import report_render as ra_report
from src.rm_model import (
    AtsFinding,
    AtsReport,
    HiddenText,
    LinkFinding,
    MarginSource,
    Outcome,
    Parsability,
    Severity,
    Typography,
)


def _ats_report_with_a_finding() -> AtsReport:
    finding = AtsFinding(
        check_id="multi_column",
        configured_severity=Severity.WARN,
        message="Text is laid out in more than one column.",
        suggestion="Use a single-column layout.",
        outcome=Outcome.VIOLATED,
    )
    parsability = Parsability(
        extractable_ratio=0.95,
        blocks_found={"contact": True, "experience": True, "education": False},
    )
    typography = Typography(
        applicable=True,
        min_body_pt=10.5,
        margins_in={"top": 1.0, "bottom": 1.0, "left": 1.0, "right": 1.0},
        margin_source=MarginSource.MEASURED,
        page_size_in=(8.5, 11.0),
    )
    hidden = HiddenText(
        text="Python Kubernetes Docker",
        fill_color=(1.0, 1.0, 1.0),
        section=None,
        char_count=24,
        page=1,
        size_pt=11.0,
        techniques=("background_fill_text",),
        detail="fill (1.0, 1.0, 1.0) against a (1.0, 1.0, 1.0) background",
    )
    link = LinkFinding(
        visible_text="example.com/in/jane",
        target="https://example.com/in/jane",
        is_real_link=True,
        mismatch=False,
    )
    return AtsReport(
        findings=(finding,),
        parsability=parsability,
        typography=typography,
        extracted_text="",
        hidden_text=(hidden,),
        links=(link,),
        source_format="pdf",
    )


def _clean_ats_report() -> AtsReport:
    """No findings, and a plain-text input's inapplicable typography."""
    return AtsReport(
        findings=(),
        parsability=Parsability(extractable_ratio=1.0, blocks_found={"contact": True}),
        typography=Typography(applicable=False, min_body_pt=None),
        extracted_text="",
        hidden_text=(),
        links=(),
        source_format="text",
    )


class TestAtsReportRendering(unittest.TestCase):
    """`AtsReport` through every format, dispatched via `render`/`render_html`."""

    def test_text_names_the_finding_and_a_summary_line(self) -> None:
        rendered = ra_report.render(_ats_report_with_a_finding(), "text")
        self.assertIn("multi_column", rendered)
        self.assertIn("WARN", rendered)
        self.assertIn("1 warn", rendered)

    def test_markdown_names_the_finding(self) -> None:
        rendered = ra_report.render(_ats_report_with_a_finding(), "markdown")
        self.assertIn("multi_column", rendered)
        self.assertIn("## Checks", rendered)

    def test_json_round_trips_severity_as_a_plain_string(self) -> None:
        rendered = ra_report.render(_ats_report_with_a_finding(), "json")
        payload = json.loads(rendered)
        self.assertEqual(payload["findings"][0]["configured_severity"], "warn")
        self.assertEqual(payload["parsability"]["blocks_found"]["education"], False)

    def test_html_names_the_finding(self) -> None:
        rendered = ra_report.render(_ats_report_with_a_finding(), "html")
        self.assertIn("multi_column", rendered)
        self.assertIn("<!doctype html>", rendered.lower())

    def test_hidden_text_is_quoted_in_every_format(self) -> None:
        # The hand-verification bar applies here too: the report must show
        # WHAT was hidden, not merely that something was.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                self.assertIn("Python Kubernetes Docker", ra_report.render(report, fmt))

    @staticmethod
    def _hidden_text_section(rendered: str) -> str:
        """Slice out just the "hidden text" section.

        Every `_render_ats_*` renderer emits a LINKS section immediately
        after hidden text, so it is a safe, always-present boundary marker
        -- this keeps an assertion about hidden text from being confused by
        the unrelated LINKS/TYPOGRAPHY sections also legitimately saying
        "none found" / "not applicable" in the same rendered document.
        """
        lowered = rendered.lower()
        start = lowered.index("hidden text")
        end = lowered.index("links", start)
        return lowered[start:end]

    def test_hidden_text_not_applicable_says_so_rather_than_none_found(self) -> None:
        # hidden_text_applicable=False (DOCX/plain-text)
        # must render distinctly from a genuinely-measured, empty PDF result
        # -- "not applicable" and "none found" are NOT the same claim, and
        # rendering them identically was the bug.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=True, min_body_pt=11.0),
            extracted_text="",
            hidden_text=(),
            links=(),
            hidden_text_applicable=False,
            source_format="docx",
        )
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                section = self._hidden_text_section(ra_report.render(report, fmt))
                self.assertIn("not applicable", section)
                self.assertNotIn("none found", section)

    def test_hidden_text_applicable_and_empty_says_none_found(self) -> None:
        # Pairs with the test above: without it, a renderer that always
        # prints "not applicable" for hidden text would pass it vacuously.
        # This is the genuinely-measured, empty-PDF-result case.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=True, min_body_pt=11.0),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="pdf",
        )
        self.assertTrue(report.hidden_text_applicable)  # the dataclass default
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                section = self._hidden_text_section(ra_report.render(report, fmt))
                self.assertIn("none found", section)
                self.assertNotIn("not applicable", section)

    @staticmethod
    def _links_section(rendered: str) -> str:
        """Slice out just the "links" section.

        Every `rm_report_ats` renderer closes with the same
        `ats: N info, ...` summary line, so it is a safe, always-present
        boundary after the links section -- the same trick
        `_hidden_text_section` uses above, and for the same reason: the
        hidden-text and typography sections legitimately say "none found"
        and "not applicable" in the same rendered document.
        """
        lowered = rendered.lower()
        start = lowered.index("links")
        return lowered[start : lowered.index("ats:", start)]

    def test_links_not_applicable_says_so_rather_than_none_found(self) -> None:
        # `check_links` finds a REAL link only from PDF annotation geometry,
        # so on DOCX and plain text every URL-shaped run comes back
        # `is_real_link=False` and renders `[text-only]` -- a positive claim
        # that the link is dead, which nothing on those paths measured.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=True, min_body_pt=11.0),
            extracted_text="",
            hidden_text=(),
            links=(),
            links_applicable=False,
            source_format="docx",
        )
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                section = self._links_section(ra_report.render(report, fmt))
                self.assertIn("not applicable", section)
                self.assertNotIn("none found", section)

    def test_links_applicable_and_empty_says_none_found(self) -> None:
        # Pairs with the test above: a PDF with genuinely no URLs on it must
        # still say "none found", or a renderer that always printed "not
        # applicable" would pass that one vacuously.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=True, min_body_pt=11.0),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="pdf",
        )
        self.assertTrue(report.links_applicable)  # the dataclass default
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                section = self._links_section(ra_report.render(report, fmt))
                self.assertIn("none found", section)
                self.assertNotIn("not applicable", section)

    def test_an_applicable_link_finding_is_named_in_every_format(self) -> None:
        # The third state: measured, and something to report. Without it,
        # both tests above would pass against a renderer that never printed
        # a link at all.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                section = self._links_section(ra_report.render(report, fmt))
                self.assertIn("example.com/in/jane", section)
                self.assertNotIn("not applicable", section)
                self.assertNotIn("none found", section)
                # The destination itself: text, markdown and HTML all show it
                # (`_ats_report_with_a_finding`'s own link carries a target).
                self.assertIn("https://example.com/in/jane", section)

    def test_a_links_status_word_is_shown_in_every_format_that_carries_one(
        self,
    ) -> None:
        # Markdown's Links section previously printed only `visible_text`,
        # dropping the mismatch/real/text-only status text already carried.
        # HTML's own Links section renders separately and does not include
        # that status tag, so this checks text and markdown.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown"):
            with self.subTest(fmt=fmt):
                section = self._links_section(ra_report.render(report, fmt))
                self.assertIn("[real]", section)

    def test_parsability_is_reported_in_every_format(self) -> None:
        # The HTML renderer omitted this whole section for four reviews:
        # it was the only part of the report with no per-format parity
        # assertion. Both halves are pinned -- the measured ratio and a
        # per-block verdict -- because a heading alone would prove nothing.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("extractable ratio: 95.00%", rendered)
                self.assertIn("education: missing", rendered)
                self.assertIn("experience: found", rendered)

    def test_every_typography_measurement_is_reported_in_every_format(self) -> None:
        # Markdown and HTML printed only the body size while text also
        # printed margins and page size, so the three formats were not the
        # interchangeable views of one report they are advertised as.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("min body size: 10.5pt", rendered)
                self.assertIn("left margin: 1.00in (measured)", rendered)
                self.assertIn("page size: 8.50in x 11.00in", rendered)

    def test_declared_margins_are_labeled_declared_not_measured(self) -> None:
        # The DOCX path (this task): `margin_source` is DECLARED, and the
        # TYPOGRAPHY block must say so rather than reusing the PDF path's
        # "measured" label on a number nothing measured.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(
                applicable=True,
                min_body_pt=None,
                margins_in={"left": 1.0},
                margin_source=MarginSource.DECLARED,
            ),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="docx",
        )
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("left margin: 1.00in (declared)", rendered)
                self.assertNotIn("(measured)", rendered)

    def test_a_document_with_no_findings_says_so(self) -> None:
        rendered = ra_report.render(_clean_ats_report(), "text")
        self.assertIn("No checks.", rendered)
        self.assertIn("0 warn", rendered)

    def test_inapplicable_typography_says_so_rather_than_a_silent_pass(self) -> None:
        # Typography.applicable is load-bearing (rm_model's own docstring): a
        # renderer that silently omitted this section would look like a pass.
        report = _clean_ats_report()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                self.assertIn("not applicable", ra_report.render(report, fmt).lower())

    def test_applicable_typography_does_not_say_not_applicable(self) -> None:
        # The mirror of the test above -- without it, a renderer that always
        # prints "not applicable" would pass the previous test vacuously.
        report = _ats_report_with_a_finding()
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                self.assertNotIn(
                    "not applicable", ra_report.render(report, fmt).lower()
                )

    def test_html_escapes_hidden_text_rather_than_interpolating_it(self) -> None:
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=False, min_body_pt=None),
            extracted_text="",
            hidden_text=(
                HiddenText(
                    text="<script>x</script>",
                    fill_color=(1.0, 1.0, 1.0),
                    section=None,
                    char_count=19,
                    page=1,
                    size_pt=11.0,
                    techniques=("background_fill_text",),
                    detail="fill (1.0, 1.0, 1.0) against a (1.0, 1.0, 1.0) background",
                ),
            ),
            links=(),
            source_format="pdf",
        )
        rendered = ra_report.render_html(report)
        self.assertNotIn("<script>x</script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)

    def test_extracted_text_appears_only_when_present(self) -> None:
        empty = _ats_report_with_a_finding()
        with_text = AtsReport(
            findings=empty.findings,
            parsability=empty.parsability,
            typography=empty.typography,
            extracted_text="SKILLS: Python, SQL",
            hidden_text=empty.hidden_text,
            links=empty.links,
            source_format=empty.source_format,
        )
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                self.assertNotIn("SKILLS: Python, SQL", ra_report.render(empty, fmt))
                self.assertIn("SKILLS: Python, SQL", ra_report.render(with_text, fmt))

    def test_extracted_text_lines_are_numbered_1indexed_in_every_format(self) -> None:
        # Under 10 lines, so the width computation needs no padding to
        # isolate the numbering claim from the alignment claim below.
        empty = _ats_report_with_a_finding()
        with_text = AtsReport(
            findings=empty.findings,
            parsability=empty.parsability,
            typography=empty.typography,
            extracted_text="SKILLS: Python, SQL\nEXPERIENCE",
            hidden_text=empty.hidden_text,
            links=empty.links,
            source_format=empty.source_format,
        )
        for fmt in ("text", "markdown"):
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(with_text, fmt)
                self.assertIn("1 | SKILLS: Python, SQL", rendered)
                self.assertIn("2 | EXPERIENCE", rendered)
        html_rendered = ra_report.render(with_text, "html")
        self.assertIn("1 | SKILLS: Python, SQL", html_rendered)
        self.assertIn("2 | EXPERIENCE", html_rendered)

    def test_extracted_text_is_wrapped_in_a_markdown_code_fence(self) -> None:
        # Unfenced, a blank SOURCE line becomes a non-blank "N | " row once
        # numbered, so a Markdown renderer no longer sees a paragraph break
        # there and collapses the whole dump into one run-on paragraph with
        # the numbers read as prose -- invisible in a plain-text diff of a
        # sample, which is exactly how it got through review the first
        # time. A fence renders every row, blank-line rows included,
        # verbatim -- proven here by checking the blank-line row's own
        # numbered content lands INSIDE the fence markers, not beside them.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=False, min_body_pt=None),
            extracted_text="SKILLS: Python\n\nEXPERIENCE",
            hidden_text=(),
            links=(),
            source_format="text",
        )
        rendered = ra_report.render(report, "markdown")
        opening = "## Extracted text\n```\n"
        self.assertIn(opening, rendered)
        self.assertIn("```\n\n**ats:", rendered)
        fence_start = rendered.index(opening) + len(opening)
        fence_end = rendered.index("```", fence_start)
        fenced_body = rendered[fence_start:fence_end]
        self.assertIn("1 | SKILLS: Python", fenced_body)
        # The numbered blank-line row -- "2 | " -- must be INSIDE the
        # fence, which is the actual regression this pins: outside a
        # fence this row reads as ordinary prose to a Markdown renderer,
        # not as a preserved blank line in a preformatted block.
        self.assertIn("\n2 | \n", fenced_body)
        self.assertIn("3 | EXPERIENCE", fenced_body)

    def test_extracted_text_line_numbers_right_align_on_the_widest_number(self) -> None:
        # Ten lines: line 1's number must be padded to match line 10's width
        # so the `|` separators line up -- a reader scanning the dump for a
        # given number relies on the column, not just the digit.
        text = "\n".join(f"line{n}" for n in range(1, 11))
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=False, min_body_pt=None),
            extracted_text=text,
            hidden_text=(),
            links=(),
            source_format="text",
        )
        rendered = ra_report.render(report, "text")
        self.assertIn(" 1 | line1", rendered)
        self.assertIn("10 | line10", rendered)

    def test_extracted_text_numbering_survives_html_escaping(self) -> None:
        # The numbering is applied to the RAW line before HTML-escaping, so
        # a line that needs escaping still gets numbered like any other --
        # the escaping must not swallow or shift the prefix this adds.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=False, min_body_pt=None),
            extracted_text="<b>Bold</b> heading",
            hidden_text=(),
            links=(),
            source_format="text",
        )
        rendered = ra_report.render(report, "html")
        self.assertIn("1 | &lt;b&gt;Bold&lt;/b&gt; heading", rendered)
        self.assertNotIn("<b>Bold</b>", rendered)

    def test_applicable_typography_with_no_measurable_body_size(self) -> None:
        # A page list with characters but nothing meeting the body-size share
        # filter: applicable=True (typography measurement DID run), yet
        # min_body_pt is None -- distinct from "not applicable" above.
        report = AtsReport(
            findings=(),
            parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
            typography=Typography(applicable=True, min_body_pt=None),
            extracted_text="",
            hidden_text=(),
            links=(),
            source_format="pdf",
        )
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt).lower()
                self.assertNotIn("not applicable", rendered)
                self.assertIn("not measurable", rendered)

    def test_unsupported_format_raises_for_an_ats_payload(self) -> None:
        with self.assertRaises(ValueError):
            ra_report.render(_clean_ats_report(), "pdf")


if __name__ == "__main__":
    unittest.main()
