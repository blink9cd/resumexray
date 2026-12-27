"""The trailing-page trap: a last page carrying almost nothing.

Deliberately narrower than the "under-utilized page" idea it grew out of.
**The honest claim is about a TRAILING page, never about density in general**: a deliberately short
senior resume with generous whitespace is a choice, not a defect, which is the
same one-directional reasoning that keeps the margin rule reporting only
"too small".

The threshold's bracket is measured from the shipped samples and recorded on
`MIN_TRAILING_PAGE_FILL` in `rm_trap_geometry`; the cases below pin both ends of it,
so moving the constant out of that window fails here rather than silently
re-tuning what the tool claims.
"""

from __future__ import annotations

import unittest

from src import rm_trap_geometry, rm_traps
from src.rm_model import AtsFinding, Severity
from src.rm_seams import PdfPage
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _chars,
    _page,
    _page_with_black_text,
)

_PAGE_HEIGHT = 792.0
_CHECK_ID = "sparse_trailing_page"


def _page_filled_to(fraction: float) -> PdfPage:
    """A page whose glyphs span `fraction` of its height, starting at the top.

    Two rows, placed at the top and at the depth that makes the union of their
    boxes the requested share of the page -- the same union `char_bbox` takes,
    so the fixture and the subject agree on what "filled" means by
    construction rather than by a duplicated calculation.
    """
    top = _PAGE_HEIGHT - 72.0
    bottom = top - fraction * _PAGE_HEIGHT
    return _page(
        _chars("top of the content", x0=72.0, y0=top)
        + _chars("bottom of the content", x0=72.0, y0=bottom)
    )


def _traps(pages: list[PdfPage] | None) -> dict[str, AtsFinding]:
    """Every trap for `pages`, keyed by check id, at shipped severities."""
    return {
        finding.check_id: finding
        for finding in rm_traps.detect_traps(
            pages,
            has_tables=None,
            image_only=False,
            unrecognized_headings=(),
            severities=SHIPPED_SEVERITIES,
            contact_in_header_footer=None,
            stream_texts=_agreeing_stream_texts(pages),
            engine_texts=_agreeing_engine_texts(pages),
            structure=None if pages is None else UNTAGGED,
            enabled=ALL_ENABLED,
            text_box_word_counts=None,
            extraction=None if pages is None else UNRESTRICTED,
            hidden_text=None if pages is None else [],
            mixed_script_tokens=(),
        )
    }


class TestTrailingPageIsReported(unittest.TestCase):
    """The condition itself: a last page of several, carrying almost nothing."""

    def test_a_nearly_empty_last_page_is_reported(self) -> None:
        row = _traps([_page_with_black_text()[0], _page_filled_to(0.01)])[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual(row.page, 2)

    def test_a_well_filled_last_page_passes(self) -> None:
        row = _traps([_page_with_black_text()[0], _page_filled_to(0.60)])[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_a_single_page_document_never_reports_a_trailing_page(self) -> None:
        # The load-bearing exemption. `simple_resume.pdf` is a COMPLETE
        # resume spanning 0.192 of its only page; reporting it would conflate
        # overall density with trailing-page spillover.
        row = _traps([_page_filled_to(0.19)])[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_only_the_LAST_page_is_judged(self) -> None:
        # A sparse page in the MIDDLE is a section break, not a spillover.
        rows = _traps(
            [
                _page_with_black_text()[0],
                _page_filled_to(0.01),
                _page_filled_to(0.60),
            ]
        )
        self.assertEqual(rows[_CHECK_ID].configured_severity, Severity.INFO)

    def test_a_pageless_format_reports_not_measured(self) -> None:
        row = _traps(None)[_CHECK_ID]
        self.assertFalse(row.applicable)

    def test_an_empty_page_list_passes_rather_than_crashing(self) -> None:
        # `pages=[]` is a PDF whose geometry checks ran over nothing -- the
        # same vacuously-clean reading every other geometry trap gives it.
        row = _traps([])[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.INFO)

    def test_a_last_page_with_no_glyphs_at_all_is_reported(self) -> None:
        # `char_bbox` needs a non-empty sequence, so this is the branch that
        # would raise if the emptiness were not handled before measuring.
        row = _traps([_page_with_black_text()[0], _page([])])[_CHECK_ID]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)


class TestThresholdBracket(unittest.TestCase):
    """Both ends of the window the shipped samples measured."""

    def test_the_threshold_is_above_the_measured_empty_trailing_pages(self) -> None:
        # messy_resume.pdf pages 2 and 3 span 0.010 of their height.
        self.assertGreater(rm_trap_geometry.MIN_TRAILING_PAGE_FILL, 0.010)

    def test_the_threshold_is_at_or_below_a_whole_short_resume(self) -> None:
        # simple_resume.pdf carries a COMPLETE resume in 0.192 of one page,
        # so a trailing page holding that much is holding real content.
        self.assertLessEqual(rm_trap_geometry.MIN_TRAILING_PAGE_FILL, 0.192)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
