"""What every trap says about a PDF whose pages carry no extractable glyphs.

The sibling of `test_traps_pageless.py`, and a DIFFERENT question. That file
asks what a trap says when the FORMAT records no page geometry (a DOCX, a
`.txt`); this one asks what it says when the format records geometry perfectly
well and the DOCUMENT has nothing in it -- a scan, a failed export, a blank
cover page. The two were conflated: every geometry trap gated on
`pages is not None` ("does this format have pages?") where the honest question
is "was there anything on them to measure?".

The defect that produced this file, measured on the committed
`tests/fixtures/image_only.pdf`: the report claimed `divergent_reading_order`
PASS at an observed 100.0%, `multi_column` PASS at 1 column, and
`broken_font_encoding` PASS at 0.0% -- three statistics computed over zero
glyphs (`similarity('', '')`, `max(<empty>, default=1)`, `0/0`) and rendered
as measurements. The same report, for the same page, correctly said
`small_body_font` was N/A because "No body text was found to measure a font
size from." One report cannot hold both conventions.

**The paired-assertion convention `test_traps_pageless.py` names applies here
for the same reason, and this file carries both halves itself.** Every case
asserting a trap reports itself not-measured is paired with one driving the
SAME trap to a real verdict on real glyphs, so an implementation that returned
not-measured unconditionally fails this suite rather than satisfying it.

`TestGlyphlessPagesStillMeasureWhatTheyCan` is the other guard, and it is not
decoration: it pins the traps that must KEEP answering, so a later widening of
the glyph gate cannot quietly convert a real measurement into an abstention.
An abstention that hides a true finding is the same defect as a pass that
hides one, in the other direction.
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
    _chars,
    _is_pass,
    _page,
    _page_with_black_text,
    _two_column_page,
)

#: The five traps that derive their answer from where glyphs SIT or what they
#: decoded to. Each fabricates a benign default over an empty glyph set, which
#: is why they move together; the traps outside this set answer from something
#: other than glyphs and are pinned separately below. `divergent_engines`
#: joined when it landed: two engines reading nothing agree perfectly about
#: nothing, which is the same fabricated 1.0 the reading-order row abstains on.
GLYPH_DERIVED = (
    "multi_column",
    "contact_in_header_footer",
    "broken_font_encoding",
    "divergent_reading_order",
    "divergent_engines",
)


class _TrapsCase(unittest.TestCase):
    """Shared driver: every trap for `pages`, keyed by check id."""

    def _traps(
        self,
        pages: Sequence[PdfPage] | None,
        *,
        has_tables: bool | None = False,
        image_only: bool = False,
        unrecognized_headings: Sequence[str] = (),
    ) -> dict[str, AtsFinding]:
        return {
            finding.check_id: finding
            for finding in rm_traps.detect_traps(
                pages,
                has_tables=has_tables,
                image_only=image_only,
                unrecognized_headings=unrecognized_headings,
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


class TestGlyphlessPagesReportThemselves(_TrapsCase):
    """A PDF page with no glyphs measures nothing, and must say so."""

    def test_a_glyphless_page_reports_every_glyph_trap_as_not_measured(self) -> None:
        findings = self._traps([_page(())])
        for check_id in GLYPH_DERIVED:
            self.assertFalse(findings[check_id].applicable, check_id)

    def test_a_glyphless_page_states_no_observed_value_for_those_traps(self) -> None:
        # The sharper half of the defect: not merely a PASS, but a PASS
        # carrying a NUMBER nothing observed. A row that abstains must not
        # keep quoting the fabricated statistic beside its abstention.
        findings = self._traps([_page(())])
        for check_id in GLYPH_DERIVED:
            self.assertIsNone(findings[check_id].observed, check_id)

    def test_a_zero_page_pdf_reports_the_same_traps_as_not_measured(self) -> None:
        # `pages=[]` is a PDF whose checks ran over nothing -- a distinct
        # claim from `pages=None` (`detect_traps`' own contract), and equally
        # not a measurement. A well-formed PDF with an empty page tree parses
        # to exactly this.
        findings = self._traps([])
        for check_id in GLYPH_DERIVED:
            self.assertFalse(findings[check_id].applicable, check_id)

    def test_one_glyph_bearing_page_among_blanks_is_still_measured(self) -> None:
        # The gate is per-DOCUMENT, not per-page: a resume whose second page
        # is blank has plenty to measure, and abstaining on the whole document
        # would lose the real answer the first page carries.
        findings = self._traps([*_page_with_black_text(), _page(())])
        for check_id in GLYPH_DERIVED:
            self.assertTrue(findings[check_id].applicable, check_id)


class TestTheSameTrapsMeasureOnRealGlyphs(_TrapsCase):
    """The pairing: each trap above reaching a real verdict on real glyphs.

    Without these, a `detect_traps` hardcoded to not-measured would satisfy
    every case in the class above.
    """

    def test_multi_column_measures_a_two_column_page(self) -> None:
        row = self._traps([_two_column_page()])["multi_column"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_multi_column_measures_a_clean_pass_on_one_column(self) -> None:
        self.assertTrue(_is_pass(self._traps(_page_with_black_text())["multi_column"]))

    def test_contact_in_header_footer_measures_a_header_band_hit(self) -> None:
        chars = _chars("jordan.example@example.com", x0=72.0, y0=770.0)
        row = self._traps([_page(chars)])["contact_in_header_footer"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_broken_font_encoding_measures_a_clean_pass_on_real_text(self) -> None:
        row = self._traps(_page_with_black_text())["broken_font_encoding"]
        self.assertTrue(_is_pass(row))
        self.assertIsNotNone(row.observed)

    def test_divergent_reading_order_measures_a_clean_pass_on_real_text(self) -> None:
        row = self._traps(_page_with_black_text())["divergent_reading_order"]
        self.assertTrue(_is_pass(row))
        self.assertIsNotNone(row.observed)

    def test_divergent_engines_measures_a_clean_pass_on_real_text(self) -> None:
        row = self._traps(_page_with_black_text())["divergent_engines"]
        self.assertTrue(_is_pass(row))
        self.assertIsNotNone(row.observed)


class TestGlyphlessPagesStillMeasureWhatTheyCan(_TrapsCase):
    """The traps that answer from something other than glyphs must not abstain.

    Each of these has a real answer for a page with no text, and losing it
    would be the mirror-image defect: an abstention concealing a true finding.
    `image_only_page` is the one that matters most -- it is the whole reason
    the tool looks at a scanned resume at all.
    """

    def test_image_only_page_still_fires_on_a_glyphless_page_with_an_image(
        self,
    ) -> None:
        row = self._traps([_page((), images=1)])["image_only_page"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.FAIL)

    def test_image_only_page_still_passes_on_a_glyphless_page_without_images(
        self,
    ) -> None:
        self.assertTrue(_is_pass(self._traps([_page(())])["image_only_page"]))

    def test_sparse_trailing_page_still_measures_a_blank_trailing_page(self) -> None:
        # Two pages, the last one blank: genuinely a spillover, and the
        # answer comes from page geometry rather than from glyph statistics.
        row = self._traps([*_page_with_black_text(), _page(())])["sparse_trailing_page"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity, Severity.WARN)

    def test_unrecognized_headings_still_measures_on_a_glyphless_page(self) -> None:
        # Heading recognition reads the normalized TEXT, which a caller
        # supplies; it never touches page geometry, so a blank page changes
        # nothing about what it can answer.
        row = self._traps([_page(())], unrecognized_headings=("Kudos",))[
            "unrecognized_headings"
        ]
        self.assertTrue(row.applicable)


if __name__ == "__main__":
    unittest.main()
