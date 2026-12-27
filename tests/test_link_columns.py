"""A URL is read from its own COLUMN, not from every glyph sharing its baseline.

`rm_geometry.text_rows` groups a page's glyphs by vertical position, so on a
two-column page one row spans both columns and arrives fused -- extraction keeps
positioned-glyph leaves and drops the synthesized whitespace, so there is no
delimiter between them. Running a URL regex over that row lets a link in one
column absorb the start of whatever sits beside it, and the report then names a
destination the document does not contain:

    example.com/in/jordanexample- [text-only]

The trailing hyphen is the first character of the bullet in the next column. It
is committed in `samples/two_column_resume.pdf.ats.txt` today.

**The repair reuses the block-merging this project already has.**
`rm_geometry.occupied_blocks` merges a row's glyph extents into visual blocks
and `rm_trap_measures.MIN_GUTTER_PAGE_SHARE` is the column-gutter width
`estimate_columns` already judges by -- so the link scan and the multi-column
trap cannot disagree about where one column ends. Nothing new is measured and
no threshold is introduced.

`text_rows` itself is unchanged and must stay so: `estimate_columns` asks
whether a visual row STRADDLES a gutter, and for that question two columns on
one baseline genuinely are one row.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats_pipeline

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _links(name: str) -> list[tuple[str, bool, bool]]:
    """Every link finding for a committed fixture, as (text, is_real, mismatch)."""
    report = rm_ats_pipeline.build_ats_report(
        _FIXTURES / name,
        min_font_size=10.0,
        min_margin_inches=1.0,
        check_overrides={},
    )
    return [
        (link.visible_text, link.is_real_link, link.mismatch) for link in report.links
    ]


class TestAUrlDoesNotAbsorbTheColumnBesideIt(unittest.TestCase):
    """The defect: a fabricated destination assembled from two columns."""

    def test_the_two_column_resume_reports_only_the_url_it_contains(self) -> None:
        self.assertEqual(
            [text for text, _real, _mismatch in _links("two_column_resume.pdf")],
            ["example.com/in/jordanexample"],
        )


class TestPairingAUrlWithItsAnnotationStillWorks(unittest.TestCase):
    """The discriminating half, and the reason the fix could not be careless.

    `links.pdf` draws three identically-worded URLs -- one under a matching
    annotation, one under none, one under an annotation pointing elsewhere.
    Telling them apart is the whole reason the page path is geometric rather
    than textual, and it works by slicing a regex match back to the glyphs that
    drew it. Re-grouping the row changes which glyphs a match indexes into, so
    an off-by-one here would silently re-pair every link with the wrong
    rectangle -- and the visible text would still look right.
    """

    def test_each_url_keeps_its_own_annotation(self) -> None:
        self.assertEqual(
            [(real, mismatch) for _text, real, mismatch in _links("links.pdf")],
            [(True, False), (False, False), (True, True)],
        )

    def test_every_one_of_them_still_reads_as_the_same_visible_text(self) -> None:
        texts = {text for text, _real, _mismatch in _links("links.pdf")}
        self.assertEqual(len(texts), 1)


if __name__ == "__main__":  # pragma: no cover - unittest entry point
    unittest.main()
