"""The outlined-text trap: text drawn as vector paths, which a parser reads as blank.

A PDF whose text has been converted to outlines -- Illustrator's "Create
Outlines", many Canva exports, a print-ready workflow, `gs -dNoOutputFonts` --
renders identically to a normal PDF and contains no font and no character
code. Before this trap existed the page surfaced as "no blocks found,
extractable ratio not measurable" with no cause named: `image_only_page`
needs an image and `broken_font_encoding` needs glyphs, and an outlined page
has neither. The file gives one signal that neither of those reads -- the
path objects the glyphs became -- and this trap reads it.

Three states on a page with zero extractable characters, and the suite pins
each against its neighbors:

* many path objects, no glyph          -> `outlined_text_page` fires;
* an image, no glyph                   -> `image_only_page`, unchanged;
* nothing at all                       -> genuinely blank; no trap fires, and
                                          the existing not-measured rows stand.

**The threshold is the one judgment here, and the boundary is pinned on
both sides.** A rule under a heading, a border, a bullet drawn as a circle
are all paths a text-bearing page legitimately carries, and a blank trailing
page of a templated resume can carry a background rectangle; a page holding
a handful of paths and nothing else must read as blank, not as outlined
text. `rm_traps._MAX_BLANK_PAGE_PATHS` is that line, its basis is recorded
in `data/rule_basis.json`, and the tests below drive one path either side
of it so the comparison cannot drift by one.

**An image does not gate the trap.** A Canva template with a headshot
beside outlined text is the commonest real shape of this defect, and on
that page `image_only_page` fires too -- correctly, since its condition
("image content with no extractable text alongside it") holds. Reporting
only the image would send the reader to re-export "rather than a scan",
which is the wrong remedy for a page that was never scanned. Both rows
fire, each naming its own cause.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from src import rm_traps
from src.rm_model import AtsFinding, Severity
from src.rm_seams import PdfPage
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _is_pass,
    _page,
    _page_with_black_text,
)

#: The threshold under test, read from the subject so a boundary assertion
#: below pins the COMPARISON rather than restating the number -- the same
#: reason `test_reading_order.py` reads `_MIN_READING_ORDER_SIMILARITY`.
_MAX_BLANK = rm_traps._MAX_BLANK_PAGE_PATHS

#: A page of outlined body text, in the scale the measured corpus gave: a
#: full page outlines to several hundred path objects (`data/rule_basis.json`
#: records the numbers), so this is comfortably inside the firing range
#: without sitting on the boundary -- the boundary has its own tests.
_OUTLINED_BODY_PATHS = 500


class _TrapsCase(unittest.TestCase):
    """Shared driver: every trap for `pages`, keyed by check id."""

    def _traps(
        self,
        pages: Sequence[PdfPage] | None,
        *,
        image_only: bool = False,
    ) -> dict[str, AtsFinding]:
        return {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=None,
                image_only=image_only,
                unrecognized_headings=(),
                severities=SHIPPED_SEVERITIES,
                contact_in_header_footer=None,
                stream_texts=None if pages is None else _agreeing_stream_texts(pages),
                engine_texts=None if pages is None else _agreeing_engine_texts(pages),
                structure=None if pages is None else UNTAGGED,
                enabled=ALL_ENABLED,
                text_box_word_counts=None,
                extraction=None if pages is None else UNRESTRICTED,
                hidden_text=None if pages is None else [],
                mixed_script_tokens=(),
            )
        }

    def _outlined_row(
        self, pages: Sequence[PdfPage] | None, *, image_only: bool = False
    ) -> AtsFinding:
        return self._traps(pages, image_only=image_only)["outlined_text_page"]


class TestGlyphlessPagePaths(unittest.TestCase):
    """The pure measurement: each glyph-free page's path count, with its page number."""

    def test_a_page_with_paths_and_no_glyphs_is_reported_with_its_count(self) -> None:
        self.assertEqual(
            rm_traps.glyphless_page_paths([_page((), paths=_OUTLINED_BODY_PATHS)]),
            [(1, _OUTLINED_BODY_PATHS)],
        )

    def test_a_page_carrying_glyphs_is_not_a_glyphless_page(self) -> None:
        # Paths beside real text are decoration: a heading rule, a border.
        # The question is only ever asked of a page with nothing to read.
        pages = _page_with_black_text()
        pages[0]["paths"] = _OUTLINED_BODY_PATHS
        self.assertEqual(rm_traps.glyphless_page_paths(pages), [])

    def test_a_blank_page_is_reported_with_a_count_of_zero(self) -> None:
        # Zero is a measurement, not an absence: the page was looked at and
        # carried nothing. The trap, not this measure, decides what that means.
        self.assertEqual(rm_traps.glyphless_page_paths([_page(())]), [(1, 0)])

    def test_page_numbers_are_one_indexed_and_in_document_order(self) -> None:
        pages = [*_page_with_black_text(), _page((), paths=3), _page((), paths=7)]
        self.assertEqual(rm_traps.glyphless_page_paths(pages), [(2, 3), (3, 7)])


class TestOutlinedTextTrap(_TrapsCase):
    """The three states, and the boundary between the first and the third."""

    def test_a_glyphless_page_of_many_paths_is_reported_as_outlined_text(
        self,
    ) -> None:
        row = self._outlined_row([_page((), paths=_OUTLINED_BODY_PATHS)])
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertEqual(row.page, 1)
        self.assertEqual(row.observed, _OUTLINED_BODY_PATHS)
        self.assertEqual(row.threshold, _MAX_BLANK)

    def test_the_violation_names_outlines_and_a_blank_read(self) -> None:
        row = self._outlined_row([_page((), paths=_OUTLINED_BODY_PATHS)])
        self.assertIn("outline", row.message.lower())
        self.assertIn("blank", row.message.lower())
        self.assertTrue(row.suggestion)

    def test_a_genuinely_blank_page_is_a_measured_pass(self) -> None:
        # State three: nothing at all. The trap RAN -- it counted zero paths
        # on a glyph-free page -- so this is a pass, not an abstention; the
        # abstentions belong to the glyph-derived traps and are unchanged.
        self.assertTrue(_is_pass(self._outlined_row([_page(())])))

    def test_an_image_only_page_without_paths_is_a_pass_here(self) -> None:
        # State two: a scan. `image_only_page` owns it; this trap has
        # nothing to say about a page carrying no paths.
        rows = self._traps([_page((), images=1)])
        self.assertTrue(_is_pass(rows["outlined_text_page"]))
        self.assertFalse(_is_pass(rows["image_only_page"]))

    def test_a_text_bearing_page_is_a_measured_pass_whatever_it_decorates(
        self,
    ) -> None:
        pages = _page_with_black_text()
        pages[0]["paths"] = _OUTLINED_BODY_PATHS
        self.assertTrue(_is_pass(self._outlined_row(pages)))

    def test_a_page_at_the_threshold_still_reads_as_blank(self) -> None:
        self.assertTrue(_is_pass(self._outlined_row([_page((), paths=_MAX_BLANK)])))

    def test_one_path_over_the_threshold_reads_as_outlined_text(self) -> None:
        row = self._outlined_row([_page((), paths=_MAX_BLANK + 1)])
        self.assertFalse(_is_pass(row))
        self.assertTrue(row.applicable)

    def test_an_image_beside_outlined_text_fires_both_traps(self) -> None:
        # The commonest real shape of this defect: a template with a
        # headshot whose text was exported as outlines. Both conditions hold
        # and both rows say so; see the module docstring for why the image
        # must not silence this one.
        rows = self._traps([_page((), images=1, paths=_OUTLINED_BODY_PATHS)])
        self.assertFalse(_is_pass(rows["outlined_text_page"]))
        self.assertFalse(_is_pass(rows["image_only_page"]))

    def test_the_worst_glyphless_page_is_the_one_attributed(self) -> None:
        pages = [
            *_page_with_black_text(),
            _page((), paths=_MAX_BLANK),
            _page((), paths=_OUTLINED_BODY_PATHS),
        ]
        row = self._outlined_row(pages)
        self.assertEqual(row.page, 3)
        self.assertEqual(row.observed, _OUTLINED_BODY_PATHS)

    def test_a_pageless_format_reports_not_measured_with_the_format_wording(
        self,
    ) -> None:
        # The paired half of the pass above: an implementation returning a
        # pass unconditionally fails here. A DOCX stores characters, not
        # paths, so it cannot answer and must say so rather than pass.
        row = self._outlined_row(None)
        self.assertFalse(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)
        self.assertIn("format", row.message.lower())

    def test_a_pdf_with_no_pages_at_all_is_a_vacuous_pass(self) -> None:
        # The same convention every other geometry trap gives an empty page
        # list: the checks ran over nothing and found nothing.
        self.assertTrue(_is_pass(self._outlined_row([])))


if __name__ == "__main__":
    unittest.main()
