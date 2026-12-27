"""The hidden-text family: three ways a run reaches a parser without reaching a reader.

`rm_hidden_text.find_hidden_text` used to know one technique -- a fill within a
tolerance of the page background -- and reported it as a quoted section with
no row in the CHECKS table, no severity and no basis. An August 2026 study
of 200,000 résumés found injected hidden content in at least 1% of them, and
the techniques are wider than white: text set too small to read (microtext),
text positioned wholly outside the page box, and a fill NEAR the background
rather than equal to it. Each run is still quoted -- that is the whole
point, a reader sees WHAT was hidden -- and now says WHICH technique hid it
and where; each technique is also a CHECKS row of its own, so it has a
severity `--strict` reads and a basis a reader can weigh.

Three techniques, three rows, and the suite pins each against its
neighbors:

* `background_fill_text` -- fill within `FILL_MATCH_TOLERANCE` of the page
  background, the original check, its tolerance now recorded;
* `microtext`           -- a glyph under `MICROTEXT_FLOOR_PT`; a tiny
  footnote IS reported, because unreadable is the finding;
* `off_page_text`       -- a glyph bbox wholly outside the page box; a glyph
  merely clipped at the margin is NOT outside.

**The two thresholds are the judgments here, and each boundary is pinned
on both sides**, read from the subject's constants so the tests pin the
COMPARISON rather than restating the number -- the same reason
`test_traps_outlined.py` reads `_MAX_BLANK_PAGE_PATHS`. Their basis is
recorded in `data/rule_basis.json`.

A run hidden two ways at once -- white AND tiny -- is quoted once, naming
both techniques, and counts toward both rows: the rows report how much text
each technique conceals, and a run concealed twice is concealed by each.

**The background is what was PAINTED under the glyph, not an assumed white
page.** Four of the twenty-two browser themes in the layout corpus set the
name or a sidebar in white on a filled band, on 44 of 354 rendered
documents, and every one of those glyphs sits inside a non-white filled
path; a white-page assumption reported all of them as concealed. The seam
now carries each filled path's box and color, and the finder compares a
glyph's fill against the LAST filled path containing it, falling back to
the page background where none does -- so white on a band is visible, and
band-colored text on the band is hidden against the band.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from src import rm_hidden_text, rm_trap_hidden, rm_traps
from src.rm_model import AtsFinding, HiddenText, Severity
from src.rm_seams import PdfChar, PdfFill, PdfPage
from src.rm_trap_catalog import (
    BACKGROUND_FILL_TEXT,
    HIDDEN_TEXT_CHECKS,
    MICROTEXT,
    OFF_PAGE_TEXT,
)
from tests.ats_pages import (
    _PAGE_HEIGHT,
    _PAGE_WIDTH,
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _chars,
    _is_pass,
    _page,
    _page_with_black_text,
    _page_with_white_text,
)

_WHITE_PAGE = (1.0, 1.0, 1.0)
_FLOOR = rm_hidden_text.MICROTEXT_FLOOR_PT
_TOLERANCE = rm_hidden_text.FILL_MATCH_TOLERANCE
#: One step inside and outside each boundary, at the resolution the seam
#: reports: a font size to a hundredth of a point, a fill component to a
#: thousandth.
_SIZE_STEP = 0.01
_FILL_STEP = 0.001


def _find(pages: Sequence[PdfPage]) -> list[HiddenText]:
    return rm_hidden_text.find_hidden_text(pages, _WHITE_PAGE)


_BAND = (0.2, 0.4, 0.6)


def _fill(
    x0: float, y0: float, x1: float, y1: float, color: tuple[float, float, float] | None
) -> PdfFill:
    """A filled path the seam would report: its box and its fill color."""
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "color": color}


def _header_band(color: tuple[float, float, float] | None = _BAND) -> PdfFill:
    """A band across the top of the page, the shape four themes set the name in."""
    return _fill(0.0, 700.0, _PAGE_WIDTH, _PAGE_HEIGHT, color)


def _off_right(text: str, *, y0: float = 600.0) -> list[PdfChar]:
    """`text` starting at the page's right edge, so every glyph is wholly outside."""
    return _chars(text, x0=_PAGE_WIDTH, y0=y0)


class TestMicrotext(unittest.TestCase):
    """A glyph under the floor is quoted with its size, whatever its color."""

    def test_tiny_black_text_is_reported_as_microtext(self) -> None:
        found = _find([_page(_chars("kubernetes docker", x0=72.0, y0=400.0, size=2.0))])
        self.assertEqual([h.text for h in found], ["kubernetes docker"])
        self.assertEqual(found[0].techniques, (MICROTEXT,))
        self.assertEqual(found[0].size_pt, 2.0)
        self.assertIn("2.0pt", found[0].detail)

    def test_a_glyph_at_the_floor_is_readable(self) -> None:
        self.assertEqual(
            _find([_page(_chars("footnote", x0=72.0, y0=400.0, size=_FLOOR))]), []
        )

    def test_a_glyph_one_step_under_the_floor_is_microtext(self) -> None:
        found = _find(
            [_page(_chars("footnote", x0=72.0, y0=400.0, size=_FLOOR - _SIZE_STEP))]
        )
        self.assertEqual([h.techniques for h in found], [(MICROTEXT,)])

    def test_the_run_carries_its_smallest_size(self) -> None:
        chars = _chars("ab", x0=72.0, y0=400.0, size=2.0)
        chars[1]["size"] = 1.5
        self.assertEqual(_find([_page(chars)])[0].size_pt, 1.5)

    def test_tiny_whitespace_alone_is_not_reported(self) -> None:
        self.assertEqual(_find([_page(_chars("   ", x0=72.0, y0=400.0, size=1.0))]), [])


class TestOffPageText(unittest.TestCase):
    """A glyph wholly outside the page box is quoted with where it sits."""

    def test_text_right_of_the_page_is_reported_with_its_position(self) -> None:
        found = _find([_page(_off_right("terraform"))])
        self.assertEqual([h.text for h in found], ["terraform"])
        self.assertEqual(found[0].techniques, (OFF_PAGE_TEXT,))
        self.assertIn("outside the", found[0].detail)
        self.assertIn(f"x={_PAGE_WIDTH:.1f}", found[0].detail)

    def test_text_left_of_the_page_is_reported(self) -> None:
        # Nine glyphs at the fixture advance end exactly at x=0, so every
        # one is wholly outside; the last one's right edge touches the box.
        chars = _chars("terraform", x0=-54.0, y0=600.0)
        self.assertEqual(
            [h.techniques for h in _find([_page(chars)])], [(OFF_PAGE_TEXT,)]
        )

    def test_text_above_and_below_the_page_is_reported(self) -> None:
        chars = _chars("above", x0=72.0, y0=_PAGE_HEIGHT) + _chars(
            "below", x0=72.0, y0=-20.0
        )
        found = _find([_page(chars)])
        self.assertEqual(sorted(h.text for h in found), ["above", "below"])
        self.assertTrue(all(h.techniques == (OFF_PAGE_TEXT,) for h in found))

    def test_a_glyph_clipped_at_the_margin_is_not_outside(self) -> None:
        # The third glyph's box straddles the right edge: partly visible,
        # so not hidden. Its neighbors that are WHOLLY outside still are
        # -- the reader sees "Str" and never sees the rest.
        chars = _chars("Straddles", x0=_PAGE_WIDTH - 15.0, y0=600.0)
        found = _find([_page(chars)])
        self.assertEqual([h.text for h in found], ["addles"])

    def test_ordinary_body_text_is_not_outside(self) -> None:
        self.assertEqual(_find(_page_with_black_text()), [])


class TestBackgroundFill(unittest.TestCase):
    """The original technique, now naming its fill and the background it matched."""

    def test_white_on_white_names_the_technique_and_both_colors(self) -> None:
        found = _find(_page_with_white_text())
        self.assertEqual(found[0].techniques, (BACKGROUND_FILL_TEXT,))
        self.assertEqual(found[0].fill_color, (1.0, 1.0, 1.0))
        self.assertIn(
            "fill (1.0, 1.0, 1.0) against a (1.0, 1.0, 1.0) background", found[0].detail
        )

    def test_a_fill_at_the_tolerance_is_hidden(self) -> None:
        component = round(1.0 - _TOLERANCE, 3)
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=(component,) * 3)
        found = _find([_page(chars)])
        self.assertEqual([h.techniques for h in found], [(BACKGROUND_FILL_TEXT,)])
        self.assertIn(f"fill ({component}, {component}, {component})", found[0].detail)

    def test_a_fill_one_step_past_the_tolerance_is_visible(self) -> None:
        component = round(1.0 - _TOLERANCE - _FILL_STEP, 3)
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=(component,) * 3)
        self.assertEqual(_find([_page(chars)]), [])


class TestPaintedBackground(unittest.TestCase):
    """A fill is judged against what was painted under the glyph."""

    def test_white_text_on_a_dark_band_is_not_hidden(self) -> None:
        chars = _chars("Jane Example", x0=72.0, y0=740.0, fill=(1.0, 1.0, 1.0))
        self.assertEqual(_find([_page(chars, fills=[_header_band()])]), [])

    def test_band_colored_text_on_the_band_is_hidden_against_the_band(self) -> None:
        chars = _chars("kubernetes", x0=72.0, y0=740.0, fill=_BAND)
        found = _find([_page(chars, fills=[_header_band()])])
        self.assertEqual([h.techniques for h in found], [(BACKGROUND_FILL_TEXT,)])
        self.assertIn(f"against a {_BAND} background", found[0].detail)

    def test_a_band_that_does_not_contain_the_glyph_leaves_the_page_background(
        self,
    ) -> None:
        # The band ends at y=700; text below it sits on the white page.
        chars = _chars("kubernetes", x0=72.0, y0=650.0, fill=(1.0, 1.0, 1.0))
        found = _find([_page(chars, fills=[_header_band()])])
        self.assertEqual([h.techniques for h in found], [(BACKGROUND_FILL_TEXT,)])

    def test_the_last_painted_fill_is_the_one_seen(self) -> None:
        # A white box painted over the band: what the reader sees under the
        # glyph is white, so white text there is hidden after all.
        white_box = _fill(60.0, 730.0, 300.0, 760.0, (1.0, 1.0, 1.0))
        chars = _chars("kubernetes", x0=72.0, y0=740.0, fill=(1.0, 1.0, 1.0))
        found = _find([_page(chars, fills=[_header_band(), white_box])])
        self.assertEqual([h.techniques for h in found], [(BACKGROUND_FILL_TEXT,)])

    def test_a_fill_with_no_color_is_not_a_background(self) -> None:
        # A pattern or shading the seam could not reduce to RGB: nothing is
        # known about what it painted, so the page background stands.
        chars = _chars("kubernetes", x0=72.0, y0=740.0, fill=(1.0, 1.0, 1.0))
        found = _find([_page(chars, fills=[_header_band(None)])])
        self.assertEqual([h.techniques for h in found], [(BACKGROUND_FILL_TEXT,)])


class TestRunsAndPages(unittest.TestCase):
    """How runs are cut, and how each says where it is."""

    def test_a_run_hidden_two_ways_is_quoted_once_naming_both(self) -> None:
        chars = _chars("aws", x0=72.0, y0=400.0, size=1.0, fill=(1.0, 1.0, 1.0))
        found = _find([_page(chars)])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].techniques, (BACKGROUND_FILL_TEXT, MICROTEXT))
        self.assertIn("; ", found[0].detail)

    def test_a_change_of_technique_mid_row_cuts_the_run(self) -> None:
        # White then tiny-white on one row: two runs, because the second is
        # hidden in a way the first is not, and each quote must say how.
        chars = _chars("aws", x0=72.0, y0=400.0, fill=(1.0, 1.0, 1.0))
        chars += _chars("gcp", x0=90.0, y0=400.0, size=1.0, fill=(1.0, 1.0, 1.0))
        self.assertEqual(
            [h.techniques for h in _find([_page(chars)])],
            [(BACKGROUND_FILL_TEXT,), (BACKGROUND_FILL_TEXT, MICROTEXT)],
        )

    def test_each_run_names_its_one_indexed_page(self) -> None:
        pages = [*_page_with_black_text(), _page(_off_right("terraform"))]
        self.assertEqual([h.page for h in _find(pages)], [2])

    def test_a_run_with_no_reported_color_can_still_be_tiny(self) -> None:
        chars = _chars("aws", x0=72.0, y0=400.0, size=1.0, fill=None)
        found = _find([_page(chars)])
        self.assertEqual(found[0].techniques, (MICROTEXT,))
        self.assertIsNone(found[0].fill_color)


class _TrapsCase(unittest.TestCase):
    """Shared driver: every trap for `pages`, keyed by check id."""

    def _traps(self, pages: Sequence[PdfPage] | None) -> dict[str, AtsFinding]:
        hidden = None if pages is None else _find(pages)
        return {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=None,
                image_only=False,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=None if pages is None else _agreeing_stream_texts(pages),
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=hidden,
                mixed_script_tokens=(),
                engine_texts=None if pages is None else _agreeing_engine_texts(pages),
                structure=None if pages is None else UNTAGGED,
            )
        }


class TestHiddenTextRows(_TrapsCase):
    """Three rows, one per technique, each reporting on every run."""

    def test_the_family_is_three_checks(self) -> None:
        self.assertEqual(
            HIDDEN_TEXT_CHECKS, (BACKGROUND_FILL_TEXT, MICROTEXT, OFF_PAGE_TEXT)
        )

    def test_a_clean_page_passes_all_three(self) -> None:
        rows = self._traps(_page_with_black_text())
        for check_id in HIDDEN_TEXT_CHECKS:
            with self.subTest(check=check_id):
                self.assertTrue(_is_pass(rows[check_id]))

    def test_a_white_run_fails_the_fill_row_and_only_that_row(self) -> None:
        rows = self._traps(_page_with_white_text())
        row = rows[BACKGROUND_FILL_TEXT]
        self.assertFalse(_is_pass(row))
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertEqual((row.observed, row.threshold, row.unit), (1, 0, "run"))
        self.assertEqual(row.page, 1)
        self.assertIn("HIDDEN TEXT", row.message)
        self.assertTrue(_is_pass(rows[MICROTEXT]))
        self.assertTrue(_is_pass(rows[OFF_PAGE_TEXT]))

    def test_a_tiny_run_reports_its_size_against_the_floor(self) -> None:
        pages = [_page(_chars("kubernetes", x0=72.0, y0=400.0, size=2.0))]
        row = self._traps(pages)[MICROTEXT]
        self.assertFalse(_is_pass(row))
        self.assertEqual(row.configured_severity, Severity.WARN)
        self.assertEqual((row.observed, row.threshold, row.unit), (2.0, _FLOOR, "pt"))
        self.assertIn("2.0pt", row.message)

    def test_the_smallest_run_is_the_one_attributed(self) -> None:
        pages = [
            _page(_chars("first", x0=72.0, y0=400.0, size=2.5)),
            _page(_chars("second", x0=72.0, y0=400.0, size=1.0)),
        ]
        row = self._traps(pages)[MICROTEXT]
        self.assertEqual((row.observed, row.page), (1.0, 2))

    def test_an_off_page_run_fails_the_position_row(self) -> None:
        row = self._traps([_page(_off_right("terraform"))])[OFF_PAGE_TEXT]
        self.assertFalse(_is_pass(row))
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertEqual((row.observed, row.unit), (1, "run"))

    def test_a_run_hidden_two_ways_counts_toward_both_rows(self) -> None:
        chars = _chars("aws", x0=72.0, y0=400.0, size=1.0, fill=(1.0, 1.0, 1.0))
        rows = self._traps([_page(chars)])
        self.assertEqual(rows[BACKGROUND_FILL_TEXT].observed, 1)
        self.assertEqual(rows[MICROTEXT].observed, 1.0)

    def test_a_pageless_format_reports_all_three_not_measured(self) -> None:
        rows = self._traps(None)
        for check_id in HIDDEN_TEXT_CHECKS:
            with self.subTest(check=check_id):
                self.assertFalse(rows[check_id].applicable)
                self.assertIn("format", rows[check_id].message.lower())

    def test_a_pdf_with_no_pages_passes_vacuously(self) -> None:
        rows = self._traps([])
        self.assertTrue(
            all(_is_pass(rows[check_id]) for check_id in HIDDEN_TEXT_CHECKS)
        )

    def test_the_rows_read_the_runs_they_are_given(self) -> None:
        # The pure builder, driven directly: the rows and the quoted section
        # come from ONE list, so they cannot disagree about what was found.
        rows = {
            row.check_id: row
            for row in rm_trap_hidden.hidden_text_traps(
                _find([_page(_off_right("terraform"))]), SHIPPED_SEVERITIES
            )
        }
        self.assertEqual(set(rows), set(HIDDEN_TEXT_CHECKS))
        self.assertFalse(_is_pass(rows[OFF_PAGE_TEXT]))


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
