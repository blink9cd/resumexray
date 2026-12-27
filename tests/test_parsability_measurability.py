"""The extractable ratio is a PDF measurement, and says so on other formats.

`extractable ratio` compares the characters recovered against the characters
that were there to recover. A PDF supplies both: `rm_ats.measure_char_recovery`
counts glyphs that decoded to usable text against the glyph count, which is
why `broken_encoding.pdf` reports an intermediate 14.58%.

**No other format has the second number.** `rm_ingest` sets
`extractable_chars` and `total_content_chars` to the same `len(text)` for a
DOCX and for plain text, because a flow format's extraction IS our knowledge
of it -- there is no independent denominator to compare against. The ratio
could therefore only ever be 100% (any text at all) or 0% (none), which is
not a measurement of parsability but a restatement of whether the file had
words in it.

It read as one, though, and that is why this matters. `template_resume.docx`
-- the deliberately hostile Word-template sample, contact block in the header
and body in a layout table -- displayed "extractable ratio: 100.00%" and
every section found. Both true of THIS reader; neither evidence that anything
else will manage the document. The structural warning `layout_tables` is what
carries that claim, and a reassuring number beside it undercut the warning.

Reporting `N/A` instead is the same move `page_count` and `multi_column`
already make for a DOCX: a check that quietly passes when it did not run is
worse than no check.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import rm_ats, rm_ats_pipeline
from src.rm_model import Parsability

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"


def _parsability(path: Path) -> Parsability:
    return rm_ats_pipeline.build_ats_report(
        path,
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides={},
    ).parsability


class TestOnlyAPdfSuppliesTheDenominator(unittest.TestCase):
    """Which formats can answer, and which must abstain."""

    def test_a_pdf_reports_a_real_ratio(self) -> None:
        self.assertEqual(
            _parsability(SAMPLES / "clean_resume.pdf").extractable_ratio, 1.0
        )

    def test_a_damaged_pdf_reports_an_intermediate_ratio(self) -> None:
        # The case that proves the PDF number is a measurement rather than a
        # restatement: it takes a value that is neither 0 nor 1.
        ratio = _parsability(FIXTURES / "broken_encoding.pdf").extractable_ratio
        assert ratio is not None
        self.assertGreater(ratio, 0.0)
        self.assertLess(ratio, 0.5)

    def test_a_docx_abstains(self) -> None:
        self.assertIsNone(_parsability(SAMPLES / "clean_resume.docx").extractable_ratio)

    def test_the_hostile_template_docx_abstains_too(self) -> None:
        # The document this was found on. It used to display 100.00% beside
        # a layout-table warning, which read as reassurance the tool cannot
        # give for a flow format.
        self.assertIsNone(
            _parsability(SAMPLES / "template_resume.docx").extractable_ratio
        )

    def test_plain_text_abstains(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "resume.txt"
            path.write_text("EXPERIENCE\nAnalyst\n", encoding="utf-8", newline="\n")
            self.assertIsNone(_parsability(path).extractable_ratio)


class TestTheBlocksStillReport(unittest.TestCase):
    """Abstaining on the ratio must not silence the rest of the section."""

    def test_a_docx_still_reports_which_blocks_were_found(self) -> None:
        blocks = _parsability(SAMPLES / "clean_resume.docx").blocks_found
        self.assertEqual(
            {name: found for name, found in sorted(blocks.items())},
            {"contact": True, "education": True, "experience": True, "skills": True},
        )


class TestTheMeasurementItself(unittest.TestCase):
    """`measure_parsability`'s own contract, driven directly."""

    def test_no_denominator_means_not_measured(self) -> None:
        self.assertIsNone(
            rm_ats.measure_parsability(0, 0, {}, measurable=False).extractable_ratio
        )

    def test_a_measurable_empty_document_reports_zero_not_none(self) -> None:
        # An image-only PDF measured nothing OUT of something: that is a real
        # 0.0, and it must stay distinguishable from "could not measure".
        self.assertEqual(
            rm_ats.measure_parsability(0, 0, {}, measurable=True).extractable_ratio, 0.0
        )


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
