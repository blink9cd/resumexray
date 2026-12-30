"""The DOCX ingest path: its real fixtures, and the signals it actually measures.

Covers the DOCX format branch of `rm_ingest` -- `rm_ingest` dispatches
PDF / DOCX / plain text, and the DOCX branch has a driven seam of its own.

`_ingest_docx` fills three `LayoutSignals` fields from real python-docx data
(`has_tables`, `is_image_only`, and `Typography.margins_in`) and leaves two as
placeholders it cannot measure (`est_columns`, `contact_in_header_footer`).
Which is which matters: a placeholder read as a measurement passes every
check unconditionally while looking healthy, so the checks that would read
those two report themselves not-applicable instead (`rm_traps.detect_traps`).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src import rm_ingest, rm_model
from src.rm_model import RawParse

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestDocxFixtures(unittest.TestCase):
    """The committed DOCX fixtures, through the real python-docx seam."""

    def test_simple_docx_recovers_paragraph_text_and_declared_margins(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "simple.docx")
        self.assertIn("Jordan Example", parsed.text)
        self.assertEqual(parsed.source_format, "docx")
        self.assertTrue(parsed.typography.applicable)
        self.assertAlmostEqual(parsed.typography.margins_in["left"], 1.25)
        # Declared, not measured: a DOCX margin comes straight off
        # section-property metadata, never a bounding-box union, so it
        # must never render with the PDF path's "measured" wording.
        # assertIs, not assertEqual: two different `StrEnum`s sharing a
        # value (`MarginSource.MEASURED == BasisKind.MEASURED` is True)
        # means equality alone would not actually pin the type.
        self.assertIs(parsed.typography.margin_source, rm_model.MarginSource.DECLARED)
        self.assertFalse(parsed.layout.has_tables)

    def test_table_layout_docx_reports_has_tables(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "table_layout.docx")
        self.assertTrue(parsed.layout.has_tables)

    def test_zip_bomb_docx_is_refused_before_any_xml_parses(self) -> None:
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest(FIXTURES / "zip_bomb.docx")


class TestDocxImageOnly(unittest.TestCase):
    """`is_image_only` on the DOCX path is measured, not the placeholder it was.

    `read_docx` already returned `inline_image_count` and `_ingest_docx`
    discarded it, hardcoding `is_image_only=False`. That placeholder made two
    checks unconditionally clean on every DOCX -- `no_embedded_headshot`, and
    (once the traps stopped being silent for pageless formats) the
    `image_only_page` trap. A driven seam is the only way to reach the branch:
    it needs a DOCX whose body is one image and no text, which no committed
    fixture is.

    Each case differs from its neighbor in ONE input, so the verdict turns on
    that input and nothing else.
    """

    @staticmethod
    def _ingest_with(*, paragraphs: list[str], images: int) -> RawParse:
        """Ingest a real DOCX file's bytes, with `read_docx`'s answer injected.

        The path is a genuine committed DOCX because `ingest` runs
        `guard_zip` against the real file before dispatching -- only the
        seam's RESULT is faked, never the zip guard it protects.
        """

        class Fake:
            @staticmethod
            def read_docx(path: Path) -> dict[str, object]:
                return {
                    "paragraphs": [
                        {"text": text, "style": None, "is_list_item": False}
                        for text in paragraphs
                    ],
                    "table_count": 0,
                    "margins_in": {
                        "top": 1.0,
                        "bottom": 1.0,
                        "left": 1.0,
                        "right": 1.0,
                    },
                    "inline_image_count": images,
                    # The seam's contract grew; a fake that under-reports it
                    # would let `_ingest_docx` read a key the real seam
                    # always supplies and this one never did -- the exact
                    # shape of fake-vs-real drift this project has been
                    # bitten by before. Neutral values: this suite drives
                    # image-only detection, not headers or page size.
                    "header_footer_text": "",
                    "page_size_in": (8.5, 11.0),
                    "text_boxes": [],
                    "column_count": 1,
                    "smartart_and_notes": {
                        "smartart_texts": [],
                        "footnote_texts": [],
                        "endnote_texts": [],
                    },
                }

        return rm_ingest.ingest(FIXTURES / "simple.docx", seams=Fake())

    def test_images_and_no_text_is_image_only(self) -> None:
        parsed = self._ingest_with(paragraphs=[], images=1)
        self.assertTrue(parsed.layout.is_image_only)

    def test_images_alongside_real_text_is_not_image_only(self) -> None:
        # One input different from the case above: there IS recoverable text,
        # so an embedded photo beside it is not an unreadable document.
        parsed = self._ingest_with(
            paragraphs=["Jordan Example", "EXPERIENCE"], images=1
        )
        self.assertFalse(parsed.layout.is_image_only)

    def test_no_images_and_no_text_is_not_image_only(self) -> None:
        # The other input flipped: an empty document is empty, not a scan --
        # there is no image on it to have hidden the text.
        parsed = self._ingest_with(paragraphs=[], images=0)
        self.assertFalse(parsed.layout.is_image_only)

    def test_whitespace_only_paragraphs_do_not_count_as_recoverable_text(self) -> None:
        # A blank paragraph beside an image recovers nothing a parser can
        # read, so the length of the joined text is the wrong test.
        parsed = self._ingest_with(paragraphs=["   ", ""], images=1)
        self.assertTrue(parsed.layout.is_image_only)


if __name__ == "__main__":
    unittest.main()


class TestDocxListParagraphsBecomeBullets(unittest.TestCase):
    """A Word list item carries NO bullet glyph in its text -- only a style.

    Word stores the bullet as a numbering property, so `paragraph.text` for a
    list item is the sentence alone. Every downstream bullet rule here is
    text-level, so before this fix a resume whose bullets were real Word
    lists had ZERO bullets recognized: `quality` reported "No bullets
    recognized" and a false "0% of bullets quantified", and every bullet fell
    through `rm_practices._role_candidate_lines` to be counted as an undated
    ROLE -- the "27 of 33 role line(s)" shape, reproduced here from a DOCX.

    Ingest therefore restores the marker the format kept structurally, which
    is also what the SAME document exports into a PDF -- so the two formats
    converge rather than diverging, which the cross-format invariance tests
    depend on.
    """

    @staticmethod
    def _list_docx(directory: Path) -> Path:
        import docx

        document = docx.Document()
        document.add_paragraph("EXPERIENCE")
        document.add_paragraph("Senior Analyst, Example Corp -- 2019 to Present")
        document.add_paragraph("Led a team of six.", style="List Bullet")
        document.add_paragraph("Analyst, Example Labs -- 2015 to 2018")
        document.add_paragraph("Built a reporting pipeline.", style="List Bullet")
        path = directory / "list_resume.docx"
        document.save(str(path))
        return path

    def test_list_paragraphs_ingest_with_a_bullet_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = rm_ingest.ingest(self._list_docx(Path(tmp)))
        lines = raw.text.splitlines()
        self.assertTrue(
            any(line.startswith("\u2022 Led a team of six.") for line in lines),
            f"list paragraph kept no marker: {lines}",
        )
        # A non-list paragraph must be untouched, or every heading would
        # become a bullet and the role lines would vanish instead.
        self.assertIn("EXPERIENCE", lines)

    def test_the_bullets_are_no_longer_counted_as_undated_roles(self) -> None:
        from src import rm_ats_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            report = rm_ats_pipeline.build_ats_report(
                self._list_docx(Path(tmp)),
                min_font_size=10.0,
                min_margin_inches=1.0,
                check_overrides={},
            )
        row = next(f for f in report.findings if f.check_id == "dates_on_every_role")
        self.assertEqual(row.configured_severity, rm_model.Severity.INFO)
