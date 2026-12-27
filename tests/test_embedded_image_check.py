"""`no_embedded_headshot` against a document that actually carries a photo.

The check shipped reading `LayoutSignals.is_image_only`, which `rm_ingest`
sets only when a page has NO extractable text at all. A photo beside
ordinary text therefore never tripped it, and the row came back
`Outcome.CLEAN` carrying the sentence "No embedded image content was
detected." -- an affirmative false statement about the document rather
than a missed detection, which is the distinction that makes this a defect
and not a limitation.

Measured over 350 externally-produced PDFs, 68 (19%) carried an embedded
raster and every one of them was reported clean.

**Every case here is driven from a real file through the real seam**, not
from a hand-built `RawParse`. That is deliberate: the discarded number this
fix recovers was always present in `rm_seams`'s output, so a suite that
faked the seam could have "passed" against a `RawParse` no ingest path
would ever produce. `tests/practices_inputs.py`'s hand-built inputs cover
the check's own branching; what these cover is that ingest genuinely
carries the count that far.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import ClassVar

from src import rm_ats_pipeline, rm_ingest, rm_practices, rm_report_ats
from src.rm_model import Outcome, AtsFinding, RawParse, Severity

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The check under test, enabled at its shipped severity.
_ENABLED = {"no_embedded_headshot": {"severity": "info", "enabled": True}}

#: The exact sentence the CLEAN branch used to state about every document,
#: including ones holding a photograph. Pinned as a literal because the
#: defect was the CLAIM, not the outcome: a row may legitimately be clean,
#: but nothing may assert this about a file carrying an image.
_CLEAN_CLAIM = "No embedded image content was detected."


def _render_ats_text(resume: Path) -> str:
    """The `ats` report for `resume` as the default text format renders it.

    Through the real pipeline and the real renderer, because the thing
    under test is what a reader is shown -- a `AtsFinding` field that
    never reaches the page is not a disclosure.
    """
    report = rm_ats_pipeline.build_ats_report(
        resume,
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides={},
    )
    return rm_report_ats.render_text(report)


def _notes_cell(rendered: str, check_id: str) -> str:
    """The NOTES column of `check_id`'s CHECKS row, unwrapped back into one string.

    The column is narrow, so a message of any length is split across
    continuation rows -- asserting a sentence against the raw report would
    fail on the wrap rather than on the content, which is a test that
    breaks when the table is re-sized and says nothing when the message
    changes. Continuation rows are the ones still drawing cell borders
    before the next horizontal separator.
    """
    cell_border = "\N{BOX DRAWINGS LIGHT VERTICAL}"
    lines = rendered.splitlines()
    start = next(i for i, line in enumerate(lines) if check_id in line)
    cells: list[str] = []
    for line in lines[start:]:
        if not line.lstrip().startswith(cell_border):
            break
        cells.append(line.split(cell_border)[-2].strip())
    return " ".join(cell for cell in cells if cell)


def headshot_row(parsed: RawParse) -> AtsFinding:
    """Run the check over `parsed` and return its `no_embedded_headshot` row."""
    findings = rm_practices.check(parsed, [], _ENABLED)
    return next(f for f in findings if f.check_id == "no_embedded_headshot")


class TestPhotoBesideText(unittest.TestCase):
    """A portrait in the corner of an otherwise perfectly readable resume."""

    parsed: ClassVar[RawParse]

    @classmethod
    def setUpClass(cls) -> None:
        cls.parsed = rm_ingest.ingest(FIXTURES / "headshot_beside_text.pdf")

    def test_the_fixture_is_not_image_only_so_the_old_signal_cannot_see_it(
        self,
    ) -> None:
        # The premise of the whole suite: the boolean the check used to read
        # is correctly False here, because the text extracts perfectly.
        self.assertFalse(self.parsed.layout.is_image_only)
        self.assertIn("EXPERIENCE", self.parsed.text)

    def test_ingest_carries_the_image_count_the_seam_measured(self) -> None:
        self.assertEqual(self.parsed.layout.embedded_image_count, 1)

    def test_a_photo_beside_readable_text_is_a_violation(self) -> None:
        self.assertEqual(headshot_row(self.parsed).outcome, Outcome.VIOLATED)

    def test_the_row_never_claims_no_image_was_detected(self) -> None:
        self.assertNotIn(_CLEAN_CLAIM, headshot_row(self.parsed).message)

    def test_the_violation_reports_its_configured_severity(self) -> None:
        self.assertEqual(headshot_row(self.parsed).configured_severity, Severity.INFO)

    def test_the_message_says_how_many_images_were_found(self) -> None:
        self.assertIn("1", headshot_row(self.parsed).message)


class TestImageFreeDocument(unittest.TestCase):
    """The control: the same shape of resume with no raster on it at all."""

    parsed: ClassVar[RawParse]

    @classmethod
    def setUpClass(cls) -> None:
        cls.parsed = rm_ingest.ingest(FIXTURES / "simple.pdf")

    def test_a_pdf_with_no_images_counts_zero_rather_than_unavailable(self) -> None:
        self.assertEqual(self.parsed.layout.embedded_image_count, 0)

    def test_an_image_free_pdf_is_clean(self) -> None:
        self.assertEqual(headshot_row(self.parsed).outcome, Outcome.CLEAN)


class TestFullPageScan(unittest.TestCase):
    """The pole that already worked keeps its own, more specific verdict."""

    parsed: ClassVar[RawParse]

    @classmethod
    def setUpClass(cls) -> None:
        cls.parsed = rm_ingest.ingest(FIXTURES / "image_only.pdf")

    def test_an_image_only_page_is_still_a_violation(self) -> None:
        self.assertEqual(headshot_row(self.parsed).outcome, Outcome.VIOLATED)

    def test_an_image_only_page_keeps_its_full_page_scan_wording(self) -> None:
        # A whole-page raster and a corner portrait are different problems,
        # and the report is worth more for saying which one it found.
        self.assertIn("rather than extractable text", headshot_row(self.parsed).message)


class TestFormatCannotAnswer(unittest.TestCase):
    """Plain text has no images and no way to have any -- that is not zero."""

    def test_plain_text_reports_the_count_as_unavailable(self) -> None:
        parsed = rm_ingest.ingest_text("Jordan Example\nEXPERIENCE\nAnalyst")
        self.assertIsNone(parsed.layout.embedded_image_count)

    def test_plain_text_is_not_measured_rather_than_clean(self) -> None:
        # The exact failure `Outcome`'s own docstring exists to prevent: a
        # format that cannot answer must not be recorded as having passed.
        parsed = rm_ingest.ingest_text("Jordan Example\nEXPERIENCE\nAnalyst")
        row = headshot_row(parsed)
        self.assertEqual(row.outcome, Outcome.NOT_MEASURED)
        self.assertFalse(row.applicable)

    def test_plain_text_never_claims_no_image_was_detected(self) -> None:
        parsed = rm_ingest.ingest_text("Jordan Example\nEXPERIENCE\nAnalyst")
        self.assertNotIn(_CLEAN_CLAIM, headshot_row(parsed).message)


class TestDocxCarriesTheCount(unittest.TestCase):
    """The DOCX path measures the same thing by a different route."""

    def test_a_docx_with_an_inline_image_reports_it(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "unreadable_resume.docx")
        self.assertEqual(parsed.layout.embedded_image_count, 1)

    def test_a_docx_without_images_counts_zero(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "simple.docx")
        self.assertEqual(parsed.layout.embedded_image_count, 0)


class TestTheCaveatSurvivesRendering(unittest.TestCase):
    """The disclosure has to reach the reader, not just the dataclass.

    Every other test here asserts on a `AtsFinding` field, and all of
    them passed while the default text report showed this row's SUGGESTION
    instead of its message -- `rm_report_ats_checks` collapses a violation
    carrying `observed` that way, so populating that field silently
    deleted the caveat from the one format most readers see. A check named
    for headshots was flagging without ever saying it cannot recognize
    one. Nothing above could see that, which is why this reads the
    rendered text.
    """

    notes: ClassVar[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.notes = _notes_cell(
            _render_ats_text(FIXTURES / "headshot_beside_text.pdf"),
            "no_embedded_headshot",
        )

    def test_the_rendered_report_says_the_check_cannot_identify_the_image(self) -> None:
        self.assertIn("cannot tell a photo from a logo or a divider", self.notes)

    def test_the_rendered_report_states_the_count(self) -> None:
        self.assertIn("1 embedded image was found", self.notes)

    def test_the_rendered_report_does_not_show_the_generic_suggestion(self) -> None:
        # The regression itself: with `observed` populated the renderer
        # swapped this cell for "-> Avoid embedding photos/images", which
        # says nothing about what the check can actually distinguish.
        self.assertNotIn("Avoid embedding photos", self.notes)


if __name__ == "__main__":  # pragma: no cover - manual invocation only
    unittest.main()
