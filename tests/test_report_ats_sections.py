"""The METADATA AND RESIDUE section, in every format, and its cross-format parity.

Its own suite rather than more of `test_report_ats.py`, which sits at the
repo-wide file-length cap. Three things are pinned:
the section renders in text, markdown and HTML (a section present in one
format and absent from another is a silent hole -- the class of gap the
HTML renderer once had for Parsability), the values are quoted verbatim
beneath a violated row and nowhere else, and the JSON payload carries the
rows and the values as fields.

The report with real values is built by the real pipeline over the shipped
clean sample, whose producer wrote only placeholders (`anonymous`); the
residue no committed file may carry is hand-built.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from src import rm_ats_pipeline, rm_report_ats_sections
from tests import report_render as ra_report
from src.rm_model import (
    AtsFinding,
    AtsReport,
    DocumentMetadata,
    DocumentResidue,
    MetadataField,
    MetadataSource,
    Outcome,
    Parsability,
    Severity,
    Typography,
)

_SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"
_HUMAN_FORMATS = ("text", "markdown", "html")


def _pipeline_report(name: str) -> AtsReport:
    return rm_ats_pipeline.build_ats_report(
        _SAMPLES / name,
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides={},
    )


def _row(
    check_id: str,
    outcome: Outcome,
    *,
    severity: Severity = Severity.WARN,
    observed: float | None = None,
    applies_to: tuple[str, ...] = ("docx",),
) -> AtsFinding:
    return AtsFinding(
        check_id=check_id,
        configured_severity=severity,
        message=f"{check_id} message.",
        suggestion=f"{check_id} suggestion.",
        outcome=outcome,
        observed=observed,
        threshold=0 if observed is not None else None,
        unit="runs" if observed is not None else None,
        comparison="==" if observed is not None else None,
        applies_to=applies_to,
    )


def _hand_built(
    rows: tuple[AtsFinding, ...],
    metadata: DocumentMetadata,
    *,
    source_format: str = "docx",
) -> AtsReport:
    return AtsReport(
        findings=(),
        parsability=Parsability(extractable_ratio=None, blocks_found={}),
        typography=Typography(applicable=False, min_body_pt=None),
        extracted_text="",
        hidden_text=(),
        links=(),
        source_format=source_format,
        hidden_text_applicable=False,
        links_applicable=False,
        metadata_findings=rows,
        document_metadata=metadata,
    )


#: A DOCX carrying every kind of residue, with the metadata-fields row switched
#: off: what the section shows must follow each ROW's status, not the payload.
_RESIDUE_METADATA = DocumentMetadata(
    fields=(MetadataField(MetadataSource.CORE, "author", "python-docx"),),
    residue=DocumentResidue(
        tracked_insertions=1,
        tracked_deletions=2,
        comment_count=3,
        hidden_runs=("python java", "kubernetes <angle>"),
    ),
)
_RESIDUE_ROWS = (
    _row(
        "document_metadata",
        Outcome.DISABLED,
        severity=Severity.INFO,
        applies_to=("pdf", "docx"),
    ),
    _row("tracked_changes", Outcome.VIOLATED, observed=3),
    _row("comments", Outcome.VIOLATED, observed=3),
    _row("hidden_font_runs", Outcome.VIOLATED, observed=2),
)


class TestTheSectionRendersInEveryHumanFormat(unittest.TestCase):
    """The heading, the rows and the quoted values, in text, markdown and HTML."""

    def test_the_heading_and_every_measurable_row_appear_in_each_format(self) -> None:
        report = _pipeline_report("clean_resume.pdf")
        headings = {
            "text": "METADATA AND RESIDUE",
            "markdown": "## Metadata and residue",
            "html": "<h2>Metadata and residue</h2>",
        }
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn(headings[fmt], rendered)
                self.assertIn("document_metadata", rendered)

    def test_a_violated_row_quotes_its_values_beneath_the_table(self) -> None:
        report = _pipeline_report("clean_resume.pdf")
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("info Author:", rendered)
                self.assertIn("anonymous", rendered)
                self.assertIn("info Title:", rendered)

    def test_the_html_escapes_a_quoted_value(self) -> None:
        rendered = ra_report.render(
            _hand_built(_RESIDUE_ROWS, _RESIDUE_METADATA), "html"
        )
        self.assertIn("hidden run: &quot;kubernetes &lt;angle&gt;&quot;", rendered)
        self.assertNotIn("<angle>", rendered)

    def test_hidden_runs_are_quoted_and_a_disabled_row_quotes_nothing(self) -> None:
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(
                    _hand_built(_RESIDUE_ROWS, _RESIDUE_METADATA), fmt
                )
                self.assertIn("hidden run:", rendered)
                self.assertIn("python java", rendered)
                # The fields row is DISABLED, so its value is not shown even
                # though the payload carries it.
                self.assertNotIn("core author:", rendered)

    def test_a_clean_report_quotes_nothing(self) -> None:
        report = _pipeline_report("clean_resume.docx")
        clean_rows = tuple(
            _row(f.check_id, Outcome.CLEAN, severity=Severity.INFO, observed=0)
            for f in report.metadata_findings
        )
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(
                    _hand_built(clean_rows, report.document_metadata), fmt
                )
                self.assertNotIn("core author:", rendered)
                self.assertNotIn("hidden run:", rendered)

    def test_an_undecodable_value_says_so(self) -> None:
        metadata = DocumentMetadata(
            fields=(MetadataField(MetadataSource.INFO, "Author", None),),
            residue=None,
        )
        rows = (
            _row(
                "document_metadata",
                Outcome.VIOLATED,
                severity=Severity.INFO,
                observed=1,
                applies_to=("pdf", "docx"),
            ),
        )
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(
                    _hand_built(rows, metadata, source_format="pdf"), fmt
                )
                self.assertIn("info Author: (undecodable)", rendered)


class TestTheFormatSplitInsideTheSection(unittest.TestCase):
    """Rows this format cannot measure list below the table, by the format that could."""

    def test_a_pdf_lists_the_three_residue_checks_as_measurable_on_a_docx(self) -> None:
        report = _pipeline_report("clean_resume.pdf")
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("Measurable on a .docx", rendered)
                for check_id in ("tracked_changes", "comments", "hidden_font_runs"):
                    self.assertIn(check_id, rendered)
                self.assertIn(
                    "Tracked changes could not be measured for this format", rendered
                )

    def test_a_docx_measures_everything_and_shows_no_split(self) -> None:
        # A DOCX input leaves only PDF-only checks unmeasurable, and those sit
        # in the CHECKS section's own split; nothing here is "measurable on
        # a .docx" because everything already was.
        report = _pipeline_report("clean_resume.docx")
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                self.assertNotIn("Measurable on a .docx", ra_report.render(report, fmt))

    def test_the_unmeasurable_group_keeps_the_checks_table_order(self) -> None:
        lines = rm_report_ats_sections.metadata_text(
            _pipeline_report("clean_resume.pdf")
        )
        listed = [
            line.split()[0]
            for line in lines
            if line.strip().startswith(("tracked_changes", "comments", "hidden_font"))
        ]
        self.assertEqual(listed, ["tracked_changes", "comments", "hidden_font_runs"])


class TestAHandBuiltReportWithNoRows(unittest.TestCase):
    """The defaulted fields: a report carrying no metadata rows still has a section."""

    def test_the_section_says_no_checks_and_quotes_nothing(self) -> None:
        report = _hand_built((), DocumentMetadata(None, None), source_format="text")
        for fmt in _HUMAN_FORMATS:
            with self.subTest(fmt=fmt):
                rendered = ra_report.render(report, fmt)
                self.assertIn("No checks", rendered)


class TestTheJsonPayload(unittest.TestCase):
    """Rows and values as fields, never parsed back out of prose."""

    def _payload(self, report: AtsReport) -> dict[str, Any]:
        return json.loads(ra_report.render(report, "json"))

    def test_the_rows_are_their_own_array_apart_from_findings(self) -> None:
        payload = self._payload(_pipeline_report("clean_resume.pdf"))
        ids = [row["check_id"] for row in payload["metadata_findings"]]
        self.assertEqual(
            ids,
            ["document_metadata", "tracked_changes", "comments", "hidden_font_runs"],
        )
        self.assertTrue(
            {row["check_id"] for row in payload["findings"]}.isdisjoint(ids)
        )
        self.assertEqual(payload["metadata_findings"][0]["applies_to"], ["pdf", "docx"])

    def test_the_values_are_fields(self) -> None:
        payload = self._payload(_pipeline_report("clean_resume.pdf"))
        fields = payload["document_metadata"]["fields"]
        self.assertIn(
            {"source": "info", "name": "Author", "value": "anonymous"}, fields
        )
        self.assertIsNone(payload["document_metadata"]["residue"])

    def test_the_residue_is_a_field_and_plain_text_carries_null(self) -> None:
        payload = self._payload(_hand_built(_RESIDUE_ROWS, _RESIDUE_METADATA))
        self.assertEqual(
            payload["document_metadata"]["residue"],
            {
                "tracked_insertions": 1,
                "tracked_deletions": 2,
                "comment_count": 3,
                "hidden_runs": ["python java", "kubernetes <angle>"],
            },
        )
        text_payload = self._payload(
            _hand_built((), DocumentMetadata(None, None), source_format="text")
        )
        self.assertEqual(
            text_payload["document_metadata"], {"fields": None, "residue": None}
        )


class TestTheTallyUnifiesMetadata(unittest.TestCase):
    """The summary line unifies `findings` and `metadata_findings`."""

    def test_warn_residue_rows_reach_the_summary(self) -> None:
        rendered = ra_report.render(
            _hand_built(_RESIDUE_ROWS, _RESIDUE_METADATA), "text"
        )
        self.assertIn("ats: 0 pass, 0 info, 3 warn, 0 fail, 1 n/a", rendered)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
