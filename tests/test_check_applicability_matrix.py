"""Every check's outcome on every format, pinned as explicit values.

The matrix is written out rather than derived from a run, so it still means
something once the pre-roster code path is gone: a test that compares the
code against itself passes for a tool that changed its mind about
everything.

`applicability_rows.EXPECTED_ROWS` was captured on exactly those terms: by
running the tool over the three inputs BEFORE the roster reached
`rm_ats_pipeline`, and pasting in the `(outcome, message)` pair every check
produced. Deriving it from a run of the wired code would make the
behavior-preservation test a tautology, which is the one thing this file
exists not to be. Re-capture it only from a deliberate, reviewed verdict
change -- never to make a red run green. The captured table sits in a sibling
module; the roster `_MATRIX` below stays here, because it is the gate.
"""

from __future__ import annotations

import functools
import unittest
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

from src import rm_ats_pipeline, rm_ats_stamps, rm_ingest, rm_rule_basis, rm_trap_rows
from src.rm_model import AtsFinding, AtsReport, Outcome
from tests.applicability_rows import EXPECTED_ROWS

#: check id -> the formats it can be measured on. Restated here on purpose:
#: this file is the gate, so deriving it from the data file it gates would
#: assert only that a file equals itself.
_MATRIX: dict[str, frozenset[str]] = {
    "multi_column": frozenset({"pdf", "docx"}),
    "broken_font_encoding": frozenset({"pdf"}),
    "sparse_trailing_page": frozenset({"pdf"}),
    "divergent_reading_order": frozenset({"pdf"}),
    "divergent_engines": frozenset({"pdf"}),
    "page_count": frozenset({"pdf"}),
    "layout_tables": frozenset({"docx"}),
    "text_boxes": frozenset({"docx"}),
    "smartart_or_footnotes": frozenset({"docx"}),
    "contact_in_header_footer": frozenset({"pdf", "docx"}),
    "narrow_margin_top": frozenset({"pdf", "docx"}),
    "narrow_margin_bottom": frozenset({"pdf", "docx"}),
    "narrow_margin_left": frozenset({"pdf", "docx"}),
    "narrow_margin_right": frozenset({"pdf", "docx"}),
    "small_body_font": frozenset({"pdf", "docx"}),
    "no_embedded_headshot": frozenset({"pdf", "docx"}),
    "image_only_page": frozenset({"pdf", "docx"}),
    "outlined_text_page": frozenset({"pdf"}),
    "structure_tags": frozenset({"pdf"}),
    "form_field_text": frozenset({"pdf"}),
    "page_orientation": frozenset({"pdf"}),
    "background_fill_text": frozenset({"pdf"}),
    "microtext": frozenset({"pdf"}),
    "off_page_text": frozenset({"pdf"}),
    "forbidden_extraction": frozenset({"pdf"}),
    "unrecognized_headings": frozenset({"pdf", "docx", "text"}),
    "mixed_script_tokens": frozenset({"pdf", "docx", "text"}),
    "invisible_chars": frozenset({"pdf", "docx", "text"}),
    "contact_block_complete": frozenset({"pdf", "docx", "text"}),
    "dates_on_every_role": frozenset({"pdf", "docx", "text"}),
    "consistent_date_format": frozenset({"pdf", "docx", "text"}),
    "reverse_chronological": frozenset({"pdf", "docx", "text"}),
    "file_size": frozenset({"pdf", "docx", "text"}),
    "filename_hygiene": frozenset({"pdf", "docx", "text"}),
    "document_metadata": frozenset({"pdf", "docx"}),
    "tracked_changes": frozenset({"docx"}),
    "comments": frozenset({"docx"}),
    "hidden_font_runs": frozenset({"docx"}),
}

#: This suite's own directory and the project root, both derived from
#: `__file__` rather than a working directory, so the inputs resolve wherever
#: the suite is invoked from.
_TESTS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _TESTS_DIR.parent

#: ONE resume, delivered as each capability class. The PDF and the DOCX are
#: the committed samples; the plain-text sibling is a fixture, written from
#: the same `CLEAN_LINES` body by `fixtures/fixture_samples.py`, because
#: `samples/` ships only the two formats a resume is actually sent in.
#: Holding the words constant is what makes a difference between two of these
#: reports attributable to the FORMAT.
_INPUTS: dict[str, Path] = {
    "pdf": _PROJECT_ROOT / "tests" / "fixtures" / "samples" / "clean_resume.pdf",
    "docx": _PROJECT_ROOT / "tests" / "fixtures" / "samples" / "clean_resume.docx",
    "text": _TESTS_DIR / "fixtures" / "clean_resume.txt",
}

#: The measurement settings `EXPECTED_ROWS` was captured under, and the
#: shipped defaults at that time. Written out rather than read from
#: `rm_config.DEFAULTS`: they are part of the capture's provenance, so a
#: later change to a shipped default must surface here as a red run to be
#: read, not be silently absorbed into the expectations.
_MIN_FONT_SIZE = 10.0
_MIN_MARGIN_INCHES = 1.0

#: Checks whose `NOT_MEASURED` on a format is about the DOCUMENT rather than
#: the format, subtracted before the sentinel gate compares what actually ran
#: against what the roster declares.
#:
#: For these inputs that is `consistent_date_format` alone, on all three
#: formats: `clean_resume` writes every date as a bare year or year range,
#: which `rm_practices` recognizes no date FAMILY in, so the check abstains
#: with its own no-dates wording. That the abstention is identical across all
#: three formats is itself the evidence the reason is the document -- a
#: format limitation could not fall on every format at once.
_DOCUMENT_REASON_ROWS: dict[str, frozenset[str]] = {
    "pdf": frozenset({"consistent_date_format"}),
    "docx": frozenset({"consistent_date_format"}),
    "text": frozenset({"consistent_date_format"}),
}


def _build_report(fmt: str) -> AtsReport:
    """Run the real pipeline over the one resume delivered as `fmt`."""
    return rm_ats_pipeline.build_ats_report(
        _INPUTS[fmt],
        min_font_size=_MIN_FONT_SIZE,
        min_margin_inches=_MIN_MARGIN_INCHES,
        check_overrides={},
    )


@functools.cache
def _report(fmt: str) -> AtsReport:
    """`_build_report`, memoized for the tests that want it unmodified.

    Worth memoizing because most tests below want the same three reports and
    a PDF is parsed three times per build (`rm_ats_pipeline`'s own comments
    say why), and safe to memoize because the pipeline is pure and
    `AtsReport` is frozen. A test that patches anything the pipeline reads
    must call `_build_report` instead, or it would store -- or be served --
    a report built under the other conditions.
    """
    return _build_report(fmt)


def _both_lists(report: AtsReport) -> Sequence[AtsFinding]:
    """`findings` and `metadata_findings` together: one roster, two fields.

    The metadata rows are held apart from the parsability TALLY, not from
    the roster (`AtsReport.metadata_findings`'s own comment), so every gate
    in this file reads them alongside the rest.
    """
    return (*report.findings, *report.metadata_findings)


def _findings_after_applicability(fmt: str) -> Sequence[AtsFinding]:
    """Every row the pipeline emits for `fmt`, the roster post-pass included."""
    return _both_lists(_report(fmt))


def _identity(
    rows: Sequence[AtsFinding],
    applicable: object,
    catalog: object,
) -> list[AtsFinding]:
    """`apply_applicability`'s signature, rewriting nothing."""
    return list(rows)


@functools.cache
def _findings_before_applicability(fmt: str) -> Sequence[AtsFinding]:
    """Every row for `fmt` as its own family built it, before the roster pass.

    `rm_trap_rows.apply_applicability` is replaced with an identity function
    rather than the pipeline being reassembled here: the rows have to come
    from the real composition, or the sentinel gate would police a copy of
    the pipeline instead of the pipeline itself.
    """
    with mock.patch.object(rm_trap_rows, "apply_applicability", _identity):
        # `_build_report`, not `_report`: the patch has to be in force for
        # the run this returns, and `_report`'s cache is shared with the
        # tests that want the unmodified pipeline.
        return _both_lists(_build_report(fmt))


class TestTheDeclaredRoster(unittest.TestCase):
    """`data/rule_basis.json` must match the declared format matrix."""

    def test_the_data_file_matches_the_matrix(self) -> None:
        self.assertEqual(rm_rule_basis.check_formats(), _MATRIX)

    def test_every_capability_class_is_exercised(self) -> None:
        # Without this a format could be dropped from `_INPUTS` and every
        # test below would keep passing over the remaining two, reporting a
        # roster as proven on a format nothing ran.
        self.assertEqual(set(_INPUTS), set(rm_rule_basis.FORMATS))


class TestTheThreeInputsAreOneResume(unittest.TestCase):
    """The comparison is only meaningful while the words are held constant."""

    def test_the_plain_text_fixture_carries_the_same_body_as_the_docx(self) -> None:
        # `fixture_samples` writes both from one `CLEAN_LINES`, so this is
        # what catches the text fixture being left behind by an edit to that
        # body -- after which a difference between two reports below would be
        # a difference in the resume, silently read as one in the format.
        docx_body = rm_ingest.ingest(_INPUTS["docx"]).text
        text_body = rm_ingest.ingest(_INPUTS["text"]).text
        # Trailing newline only: a text FILE ends with one, a DOCX's final
        # paragraph does not.
        self.assertEqual(text_body.rstrip("\n"), docx_body.rstrip("\n"))


class TestTheSentinelGate(unittest.TestCase):
    """The families already agree with the roster, before the post-pass."""

    def test_rows_are_not_measured_for_exactly_the_unlisted_checks(self) -> None:
        """The sentinel gate: the families already agree with the roster.

        Runs the real pipeline over the same resume content in each format and
        reads the assembled list BEFORE `apply_applicability`, so a check that
        gains or loses a format without the roster hearing about it fails here
        rather than being silently overwritten.

        **The narrow half.** Being an EQUALITY it needs
        `_DOCUMENT_REASON_ROWS`, so it can only run against a document whose
        content is known. `tests/test_check_applicability_corpus.py` sweeps
        every shipped document for the direction that needs no such knowledge.
        """
        for fmt in _INPUTS:
            with self.subTest(fmt=fmt):
                rows = _findings_before_applicability(fmt)
                not_measured = {
                    r.check_id for r in rows if r.outcome.name == "NOT_MEASURED"
                }
                expected = {c for c, formats in _MATRIX.items() if fmt not in formats}
                self.assertEqual(not_measured - _DOCUMENT_REASON_ROWS[fmt], expected)

    def test_every_rewritten_row_was_already_not_measured(self) -> None:
        """`apply_applicability`'s docstring cites this file for exactly this.

        That post-pass preserves each row's `configured_severity` instead of
        re-reading it, which is only sound while every row it rewrites was
        already a `not_measured_row` carrying the configured severity. Read
        straight off the pre-pass list, per check, per format.
        """
        for fmt in _INPUTS:
            with self.subTest(fmt=fmt):
                before = {r.check_id: r for r in _findings_before_applicability(fmt)}
                rewritten = [
                    check_id
                    for check_id, formats in _MATRIX.items()
                    if fmt not in formats
                ]
                # Non-vacuousness: every format has some check it cannot
                # measure, so an empty list here means the roster stopped
                # being read rather than that nothing needed rewriting.
                self.assertNotEqual(rewritten, [])
                for check_id in rewritten:
                    self.assertIs(before[check_id].outcome, Outcome.NOT_MEASURED)


class TestBehaviorIsPreserved(unittest.TestCase):
    """No verdict may move: outcome AND wording, per check, per format."""

    def test_the_rendered_report_is_unchanged_by_the_roster(self) -> None:
        """Behavior preservation: outcome AND wording, per check, per format."""
        for fmt in _INPUTS:
            with self.subTest(fmt=fmt):
                rows = _findings_after_applicability(fmt)
                # A dropped row would otherwise pass this loop vacuously.
                self.assertEqual({r.check_id for r in rows}, set(EXPECTED_ROWS[fmt]))
                for row in rows:
                    self.assertEqual(
                        (row.outcome, row.message),
                        EXPECTED_ROWS[fmt][row.check_id],
                        row.check_id,
                    )


class TestTheRosterReachesTheReport(unittest.TestCase):
    """The two fields Tasks 5 and 6 partition the CHECKS table on."""

    def test_every_finding_carries_the_roster_in_canonical_order(self) -> None:
        for fmt in _INPUTS:
            with self.subTest(fmt=fmt):
                for row in _findings_after_applicability(fmt):
                    expected = tuple(
                        f
                        for f in rm_rule_basis.FORMAT_ORDER
                        if f in _MATRIX[row.check_id]
                    )
                    self.assertEqual(row.applies_to, expected, row.check_id)

    def test_the_post_pass_is_actually_wired_into_the_pipeline(self) -> None:
        """Dropping `apply_applicability` from `rm_ats_pipeline` must not stay green.

        Nothing else in this file would notice: the families already agree
        with the roster for real inputs (the sentinel gate above), so every
        row arrives already rewritten and the post-pass is a no-op on them.
        The roster is therefore moved under the pipeline's feet -- one
        PDF-only check re-declared DOCX-only -- leaving the post-pass as the
        only thing that can produce the row asserted here.
        """
        narrowed = dict(_MATRIX) | {"multi_column": frozenset({"docx"})}
        with mock.patch.object(rm_rule_basis, "check_formats", lambda: narrowed):
            rows = {r.check_id: r for r in _build_report("pdf").findings}
        row = rows["multi_column"]
        self.assertIs(row.outcome, Outcome.NOT_MEASURED)
        self.assertEqual(
            row.message, rm_ats_stamps.NOT_MEASURABLE_CATALOG["multi_column"][0]
        )
        # And the stamp follows the same moved roster, so the two passes
        # cannot be reading different declarations of one check.
        self.assertEqual(row.applies_to, ("docx",))

    def test_the_report_records_which_format_it_read(self) -> None:
        # The report's own `source_format`, not the capability class it was
        # measured under: `html` reads as `text` for the roster and must
        # still say `html` here, or the report would misreport its input.
        for fmt in _INPUTS:
            with self.subTest(fmt=fmt):
                self.assertEqual(_report(fmt).source_format, fmt)
