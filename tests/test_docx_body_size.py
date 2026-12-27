"""A DOCX reports its body font size, because it genuinely knows it.

`small_body_font` used to report `applicable=False` for every DOCX, on the
same "layout has not happened" reasoning that correctly rules out
`page_count`. The two are not alike, and the difference is worth stating
because it is the whole justification for this suite:

* A DOCX has no PAGE COUNT until something lays it out. The only available
  source is the renderer's cached `<Pages>` in `docProps/app.xml`, which is
  a stale side-channel proxy -- measured on the shipped samples, it claims
  `Pages=1` for `messy_resume.docx`, whose PDF twin is three pages, and
  `Words=0` for a document full of words. That check stays `N/A`, correctly.
* A DOCX absolutely does know its FONT SIZES. `rm_seams.read_docx` already
  resolves run -> paragraph style -> `docDefaults` for every paragraph, and
  `rm_ingest` was already consuming those sizes for heading emphasis. They
  were simply never fed to `min_body_pt`.

**The cross-format agreement below is the evidence that closing this was
right**, not a coincidence to be grateful for: each sample ships in both
formats, and the DOCX now reports exactly what its PDF twin reports.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats, rm_ats_pipeline, rm_ingest
from tests.ats_pages import SHIPPED_TYPOGRAPHY_SEVERITIES, TYPOGRAPHY_ALL_ENABLED

SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"


class TestDocxReportsItsBodySize(unittest.TestCase):
    """The measurement itself, through the real seam and the real files."""

    def _min_body_pt(self, name: str) -> float | None:
        return rm_ingest.ingest(SAMPLES / name).typography.min_body_pt

    def test_a_clean_docx_reports_its_body_size(self) -> None:
        self.assertEqual(self._min_body_pt("clean_resume.docx"), 11.0)

    def test_a_docx_set_in_tiny_type_reports_that(self) -> None:
        self.assertEqual(self._min_body_pt("messy_resume.docx"), 8.0)

    def test_the_check_now_produces_a_verdict_for_a_docx(self) -> None:
        rows = {
            finding.check_id: finding
            for finding in rm_ats.font_size_findings(
                rm_ingest.ingest(SAMPLES / "messy_resume.docx").typography,
                min_font_size=10.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }
        row = rows["small_body_font"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.observed, 8.0)


class TestItAgreesWithThePdfTwin(unittest.TestCase):
    """The invariance that makes this a fix rather than a second opinion.

    The cross-format invariance check is weaker than it looks if it only checks
    presence, so these assert the SIZE the two formats report, not merely that
    both produced something.
    """

    def _reported(self, name: str) -> float | None:
        """What the `small_body_font` row actually shows for `name`.

        Through the PIPELINE, not `rm_ingest`, and that distinction is the
        point: `RawParse`'s PDF-path typography is `rm_ingest`'s conservative
        PLACEHOLDER -- the real PDF measurement happens later, in
        `rm_ats.measure_typography(pages)`. Comparing the two ingests would
        have compared a placeholder against a measurement and called the
        disagreement a bug. This compares what a reader sees.
        """
        report = rm_ats_pipeline.build_ats_report(
            SAMPLES / name,
            min_font_size=10.0,
            min_margin_inches=1.0,
            check_overrides={},
        )
        row = next(f for f in report.findings if f.check_id == "small_body_font")
        self.assertTrue(row.applicable, name)
        return row.observed

    def _pair(self, stem: str) -> tuple[float | None, float | None]:
        return (self._reported(f"{stem}.pdf"), self._reported(f"{stem}.docx"))

    def test_the_clean_pair_agrees(self) -> None:
        from_pdf, from_docx = self._pair("clean_resume")
        self.assertEqual(from_pdf, from_docx)

    def test_the_messy_pair_agrees(self) -> None:
        from_pdf, from_docx = self._pair("messy_resume")
        self.assertEqual(from_pdf, from_docx)


class TestWhatStillCannotBeMeasured(unittest.TestCase):
    """The cases that legitimately remain `applicable=False`."""

    def test_a_docx_with_no_text_at_all_measures_nothing(self) -> None:
        # `unreadable_resume.docx` is inline images and no text, so there are
        # no paragraph sizes to weigh -- "measured nothing" rather than a
        # size, exactly as an image-only PDF page reports.
        self.assertIsNone(self._unreadable())

    def _unreadable(self) -> float | None:
        return rm_ingest.ingest(
            SAMPLES / "unreadable_resume.docx"
        ).typography.min_body_pt


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
