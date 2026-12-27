"""`ingest_text`/`ingest_source` -- the no-file résumé text path.

Split out of `tests/test_ingest.py` once that file crossed the 500-line file
cap, keeping the in-memory text ingestion tests in their own module.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import rm_ingest


class TestIngestText(unittest.TestCase):
    """`ingest_text` -- the no-file plain-text ingestion path.

    Callers pass already-extracted plain text, so there is nothing here to
    sniff a format from; this verifies the properties that make it safe to
    feed straight into `rm_normalize.normalize` downstream (same `RawParse`
    shape as a local plain-text file).
    """

    def test_default_source_format_is_text(self) -> None:
        parsed = rm_ingest.ingest_text("Senior Analyst\nRequirements: SQL")
        self.assertEqual(parsed.source_format, "text")
        self.assertIn("SQL", parsed.text)

    def test_typography_is_not_applicable_no_page_geometry_to_measure(self) -> None:
        # Discriminates against a mutant that flipped `applicable` to True --
        # fetched text carries no page/font geometry at all, so a renderer
        # that trusted this flag would print a fabricated typography section.
        parsed = rm_ingest.ingest_text("some fetched text")
        self.assertFalse(parsed.typography.applicable)

    def test_extractable_chars_equal_total_content_chars(self) -> None:
        # Fetched text has no "hidden" characters the way a PDF might --
        # extractable and total must agree exactly, or `ats`-style parsability
        # math (never actually run on this path, but shared model shape)
        # would read a fabricated shortfall.
        text = "Senior Analyst position, five years Python required."
        parsed = rm_ingest.ingest_text(text)
        self.assertEqual(parsed.layout.extractable_chars, len(text))
        self.assertEqual(parsed.layout.total_content_chars, len(text))

    def test_source_format_is_overridable(self) -> None:
        parsed = rm_ingest.ingest_text("<p>hi</p>", source_format="html")
        self.assertEqual(parsed.source_format, "html")

    def test_empty_text_yields_an_empty_raw_parse_rather_than_raising(self) -> None:
        parsed = rm_ingest.ingest_text("")
        self.assertEqual(parsed.text, "")
        self.assertEqual(parsed.layout.extractable_chars, 0)


class TestIngestSource(unittest.TestCase):
    """`ingest_source` -- the one Path|str dispatch every `build_*_report` pipeline shares."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_a_path_goes_through_the_ordinary_file_dispatch(self) -> None:
        path = self.tmp / "posting.txt"
        path.write_text("Senior Analyst\n", encoding="utf-8", newline="\n")
        parsed = rm_ingest.ingest_source(path)
        self.assertEqual(parsed.source_format, "text")
        self.assertIn("Senior Analyst", parsed.text)

    def test_a_str_goes_through_ingest_text_with_no_file_read(self) -> None:
        # The discriminating case: a bare `ingest(resume)` call (no
        # isinstance dispatch at all) would raise a TypeError on a `str`
        # (pathlib expects a path-like, not fetched-text) rather than
        # returning a RawParse -- this proves the `str` branch is genuinely
        # taken, not merely that neither branch crashed.
        parsed = rm_ingest.ingest_source("Senior Analyst, fetched from example.com")
        self.assertEqual(parsed.source_format, "text")
        self.assertIn("Senior Analyst", parsed.text)

    def test_a_path_that_cannot_be_read_still_raises_ingest_error(self) -> None:
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest_source(self.tmp / "does_not_exist.pdf")


if __name__ == "__main__":
    unittest.main()
