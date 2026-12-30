"""`rm_ats` against the committed fixtures: real parsers, real files, a handful of times.

The hand-built pages in `test_ats.py` drive every branch in milliseconds; what
these tests add is the integration half -- proof that `rm_seams`'s contract
matches reality, so a change in `pdfminer`'s output shape fails here rather
than silently invalidating every fake in the suite.

Each fixture is read through the real seam. `rm_ats` itself still never opens a
file: the test calls `rm_seams.read_pdf` and hands the resulting plain data in,
exactly as the CLI edge will.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ats, rm_hidden_text, rm_seams, rm_trap_measures, rm_traps
from src.rm_model import AtsFinding, LinkFinding
from src.rm_trap_catalog import TRAPS
from tests.ats_pages import (
    ALL_ENABLED,
    SHIPPED_SEVERITIES,
    SHIPPED_TYPOGRAPHY_SEVERITIES,
    TYPOGRAPHY_ALL_ENABLED,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
)

# Imported rather than restated: which traps abstain on a glyph-free
# document is `test_traps_glyphless`'s own subject, and a second copy of
# that set would drift the moment a trap joined or left the family.
from tests.test_top_margin_cap_height import CAP_TOP_TOLERANCE_IN, NARROW_CAP_TOP_IN
from tests.test_traps_glyphless import GLYPH_DERIVED

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The page background every fixture is drawn on -- reportlab paints nothing,
#: and an unpainted PDF page is white.
_WHITE_PAGE = (1.0, 1.0, 1.0)


#: What every fixture here is: a PDF, which stores no table objects, so
#: `has_tables` is the not-measurable `None` rather than a `False` that would
#: read as "measured, and there are none".
_PDF_HAS_TABLES = None

#: ...which means every PDF reports these check ids carrying
#: `applicable=False` rather than a second id of their own (`AtsFinding`'s
#: own docstring). Two, for one reason: a PDF stores neither table objects
#: nor text-box objects, only the text either positioned.
_PDF_NOT_MEASURED = frozenset({"layout_tables", "text_boxes", "smartart_or_footnotes"})

#: Every check id `detect_traps` reports for a real page list (they are all
#: unconditional), DERIVED from the catalog rather than restated.
#: `detect_traps` names its ids as literals rather than by iterating
#: `TRAPS`, so this stays a cross-check between two sources -- and makes a
#: claim a hardcoded set could not: a check catalogd but never wired into
#: `detect_traps` fails here instead of hiding behind a matching count.
_ALL_TRAP_CHECK_IDS = frozenset(TRAPS)


def _traps(
    pages: list[rm_seams.PdfPage], stream_texts: list[str] | None = None
) -> list[AtsFinding]:
    """Every trap `detect_traps` reports for `pages`, read as a PDF.

    `stream_texts` defaults to a one-empty-string-per-page list rather than
    `None`: these cases drive traps other than reading order, and `None`
    would make that one report itself not-measured, which is a claim about
    the FORMAT and false of a PDF. Empty strings compare equal to the pages
    built here only where those pages are themselves empty, so the cases that
    care pass the real thing (`_traps_of`).
    """
    return rm_traps.detect_traps(
        pages,
        has_tables=_PDF_HAS_TABLES,
        # Every call here passes a real page list, so `detect_traps` measures
        # image-only from it and IGNORES this argument (`_image_only_trap`
        # says why). Passed as the real measurement anyway, so the call reads
        # as what a PDF caller should write rather than relying on a reader
        # knowing the argument is inert here.
        image_only=rm_traps.has_image_only_page(pages),
        unrecognized_headings=(),
        severities=SHIPPED_SEVERITIES,
        contact_in_header_footer=None,
        stream_texts=(
            stream_texts
            if stream_texts is not None
            else ["".join(c["text"] for c in page["chars"]) for page in pages]
        ),
        enabled=ALL_ENABLED,
        text_box_word_counts=None,
        extraction=None if pages is None else UNRESTRICTED,
        hidden_text=None if pages is None else [],
        mixed_script_tokens=(),
        engine_texts=_agreeing_engine_texts(pages),
        structure=None if pages is None else UNTAGGED,
        form_fields=None if pages is None else (),
        smartart_or_footnotes=None,
    )


def _trap_ids(pages: list[rm_seams.PdfPage]) -> list[str]:
    """Every trap check id `detect_traps` reports for `pages`, read as a PDF."""
    return [finding.check_id for finding in _traps(pages)]


def _trap_map(pages: list[rm_seams.PdfPage]) -> dict[str, AtsFinding]:
    """Every trap `detect_traps` reports for `pages`, keyed by check id.

    Every trap reports unconditionally, so `_trap_ids` alone
    (a bare membership list) can no longer distinguish a clean pass from a
    genuine violation -- callers that need the verdict, not just presence,
    look it up here instead.
    """
    return {finding.check_id: finding for finding in _traps(pages)}


class TestAgainstRealFixtures(unittest.TestCase):
    """Real parsers, real files, a handful of times."""

    def test_two_column_fixture_is_detected_as_two_columns(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "two_column.pdf")
        self.assertEqual(
            rm_trap_measures.estimate_columns(pages[0]["chars"], pages[0]["width"]), 2
        )

    def test_tiny_font_fixture_reports_eight_point_body(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "tiny_font.pdf")
        measured = rm_ats.measure_typography(pages).min_body_pt
        assert measured is not None  # a None body size is itself the failure
        self.assertAlmostEqual(measured, 8.0, places=1)

    def test_hidden_text_fixture_yields_the_planted_keywords(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "hidden_text.pdf")
        self.assertTrue(rm_hidden_text.find_hidden_text(pages, _WHITE_PAGE))

    def test_hidden_text_fixture_plants_one_run_per_technique(self) -> None:
        # The fixture carries all three techniques exactly once, and each is
        # attributed to its own technique alone -- the near-white run is not
        # tiny and the tiny run is black, so a finder that conflated them
        # would misname one.
        pages, _ = rm_seams.read_pdf(FIXTURES / "hidden_text.pdf")
        found = rm_hidden_text.find_hidden_text(pages, _WHITE_PAGE)
        self.assertEqual(
            sorted(h.techniques for h in found),
            [
                ("background_fill_text",),
                ("background_fill_text",),
                ("microtext",),
                ("off_page_text",),
            ],
        )

    def test_hidden_text_fixture_reads_the_band_under_its_white_name(self) -> None:
        # The negative half, in the same file: the name is white on a dark
        # band, which a white-page assumption reported as concealed. The seam
        # must carry the band as a fill, and the finder must not quote the name.
        pages, _ = rm_seams.read_pdf(FIXTURES / "hidden_text.pdf")
        self.assertTrue(any(f["color"] != _WHITE_PAGE for f in pages[0]["fills"]))
        # The name is the one white run set at the band's 16pt; every
        # planted run is 11pt or smaller, so a quoted 16pt run is the name.
        found = rm_hidden_text.find_hidden_text(pages, _WHITE_PAGE)
        self.assertEqual([h.size_pt for h in found if h.size_pt > 11.0], [])


class TestFixturesDiscriminate(unittest.TestCase):
    """The negative half: a fixture WITHOUT the defect must come back clean.

    Without these, every assertion above would still pass against a subject
    that reported the defect unconditionally.
    """

    def test_the_single_column_fixture_is_one_column(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        self.assertEqual(
            rm_trap_measures.estimate_columns(pages[0]["chars"], pages[0]["width"]), 1
        )

    def test_the_simple_fixture_hides_nothing(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        self.assertEqual(rm_hidden_text.find_hidden_text(pages, _WHITE_PAGE), [])

    def test_the_simple_fixture_body_is_eleven_point(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        measured = rm_ats.measure_typography(pages).min_body_pt
        assert measured is not None  # a None body size is itself the failure
        self.assertAlmostEqual(measured, 11.0, places=1)


class TestGeometryFixtures(unittest.TestCase):
    """Margins and header-band detection, measured off real bounding boxes."""

    def test_narrow_margin_fixture_measures_half_an_inch_on_every_edge(self) -> None:
        # The fixture places its em-box union exactly half an inch from every
        # edge. Three edges read the box; the TOP reads the cap line, which
        # sits `1 + descent - cap_height` of an em below the box top -- for
        # Helvetica at 11pt, 0.0115in -- so it measures 0.51in, still half an
        # inch short of the convention (`tests/test_top_margin_cap_height.py`).
        pages, _ = rm_seams.read_pdf(FIXTURES / "narrow_margin.pdf")
        margins = rm_ats.measure_typography(pages).margins_in
        self.assertEqual(sorted(margins), ["bottom", "left", "right", "top"])
        for edge in ("bottom", "left", "right"):
            self.assertAlmostEqual(margins[edge], 0.5, places=2, msg=edge)
        self.assertAlmostEqual(
            margins["top"], NARROW_CAP_TOP_IN, delta=CAP_TOP_TOLERANCE_IN
        )

    def test_narrow_margin_fixture_is_a_finding_at_the_one_inch_convention(
        self,
    ) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "narrow_margin.pdf")
        typo = rm_ats.measure_typography(pages)
        self.assertEqual(
            [
                f.check_id
                for f in rm_ats.margin_findings(
                    typo,
                    min_margin_inches=1.0,
                    severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                    enabled=TYPOGRAPHY_ALL_ENABLED,
                )
            ],
            [
                "narrow_margin_top",
                "narrow_margin_bottom",
                "narrow_margin_left",
                "narrow_margin_right",
            ],
        )

    def test_header_contact_fixture_puts_contact_details_in_the_band(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "header_contact.pdf")
        row = _trap_map(pages)["contact_in_header_footer"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity.value, "fail")

    def test_the_simple_fixture_keeps_its_contact_details_in_the_body(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        row = _trap_map(pages)["contact_in_header_footer"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity.value, "info")


class TestBrokenInputFixtures(unittest.TestCase):
    """The three inputs whose bytes are broken rather than merely awkward."""

    def test_the_image_only_fixture_is_reported_as_image_only(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "image_only.pdf")
        self.assertIn("image_only_page", _trap_ids(pages))

    def test_the_encrypted_fixture_yields_no_pages_but_every_check_still_reports(
        self,
    ) -> None:
        # `read_pdf` returns `([], needs_password)` rather than raising, so
        # `rm_ats` sees an empty (not `None`) page list. The row-per-trap
        # invariant is what this test exists for and is
        # unchanged: every trap contributes a row rather than being silently
        # absent. (`rm_ingest` refuses this file before any trap runs; the
        # traps are driven directly here to hold the invariant on the
        # emptiest page list the seam can produce.)
        #
        # What each row SAYS changed. A password-protected PDF recovers no glyphs, so
        # the four glyph-derived traps abstain instead of publishing the
        # statistics they used to compute over nothing. The rest still
        # measure: `image_only_page` answers from the image inventory,
        # `sparse_trailing_page` from page geometry, `unrecognized_headings`
        # from text. `layout_tables` and `text_boxes` abstain for their own
        # older reason -- `None` is what every PDF passes for both, since a
        # PDF stores neither table objects nor text-box objects.
        pages, is_encrypted = rm_seams.read_pdf(FIXTURES / "encrypted.pdf")
        self.assertTrue(is_encrypted)
        # from text. `layout_tables` abstains for its own older reason --
        # `has_tables=None` is what every PDF passes, since a PDF stores no
        # table objects.
        pages, encryption = rm_seams.read_pdf(FIXTURES / "encrypted.pdf")
        self.assertTrue(encryption["needs_password"])
        findings = _trap_map(pages)
        self.assertEqual(set(findings), _ALL_TRAP_CHECK_IDS)
        abstaining = {*_PDF_NOT_MEASURED, *GLYPH_DERIVED}
        for check_id in abstaining:
            self.assertFalse(findings[check_id].applicable, check_id)
        for check_id in _ALL_TRAP_CHECK_IDS - abstaining:
            row = findings[check_id]
            self.assertTrue(row.applicable, check_id)
            self.assertEqual(row.configured_severity.value, "info", check_id)

    def test_the_broken_encoding_fixture_recovers_almost_nothing(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "broken_encoding.pdf")
        extractable, total = rm_ats.measure_char_recovery(pages)
        self.assertGreater(total, 0)
        ratio = rm_ats.measure_parsability(
            extractable, total, {}, measurable=True
        ).extractable_ratio
        assert ratio is not None  # `measurable=True` always yields a number
        self.assertLess(
            ratio,
            0.2,
        )

    def test_the_broken_encoding_fixture_is_reported_as_a_trap(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "broken_encoding.pdf")
        self.assertIn("broken_font_encoding", _trap_ids(pages))

    def test_a_sound_fixture_recovers_every_character(self) -> None:
        # The discriminating half: a recovery count that always under-reported
        # would pass the two tests above and fail this one.
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        extractable, total = rm_ats.measure_char_recovery(pages)
        self.assertEqual(extractable, total)
        self.assertGreater(total, 0)

    def test_a_sound_fixture_reports_a_measured_pass_not_a_missing_row(self) -> None:
        pages, _ = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        row = _trap_map(pages)["broken_font_encoding"]
        self.assertTrue(row.applicable)
        self.assertEqual(row.configured_severity.value, "info")


class TestLinkFixture(unittest.TestCase):
    """`links.pdf` carries the three shapes `check_links` has to tell apart."""

    def _findings(self) -> list[LinkFinding]:
        pages, _ = rm_seams.read_pdf(FIXTURES / "links.pdf")
        return rm_ats.check_links(pages, "")

    def test_all_three_url_runs_are_found(self) -> None:
        self.assertEqual(len(self._findings()), 3)

    def test_the_annotated_matching_run_is_a_real_link_that_agrees(self) -> None:
        finding = self._findings()[0]
        self.assertTrue(finding.is_real_link)
        self.assertFalse(finding.mismatch)

    def test_the_bare_url_run_has_no_annotation(self) -> None:
        finding = self._findings()[1]
        self.assertFalse(finding.is_real_link)
        self.assertIsNone(finding.target)

    def test_the_annotated_run_whose_target_differs_is_a_mismatch(self) -> None:
        finding = self._findings()[2]
        self.assertTrue(finding.is_real_link)
        self.assertTrue(finding.mismatch)


if __name__ == "__main__":
    unittest.main()
