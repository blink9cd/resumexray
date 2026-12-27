"""A DOCX's table cells are text, and the tool used to drop all of it.

`rm_seams.read_docx` returned `document.paragraphs`, which python-docx defines
as BODY-LEVEL paragraphs only: a paragraph inside a table cell is not in it.
So every word laid out in a table vanished before any check ran. Measured on
the project's own `table_layout.docx` fixture, the tool recovered
`'Jordan Example\\nSkills'` and silently dropped `Python, SQL, Docker,
Kubernetes, Terraform`.

**The failure was a wrong answer, not a noisy one.** `match` reports a
requirement as a GAP when the résumé does not mention it, so a résumé listing
its skills in a table -- an extremely common shape -- was reported as missing
skills it plainly lists. Nothing in the output said the text had never been
read; `layout_tables` warns that "cell order is not reading order", which is a
different claim entirely.

**Cells are read in DOCUMENT order, row-major, in place.** That is what a
parser walking the file gets, so it models what happens to the résumé rather
than hiding it. For a full-page layout table the result is interleaved -- and
that is the honest answer, with `layout_tables` already carrying the caveat.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import docx

from src import rm_ingest, rm_seams
from src.rm_model import RawParse

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _texts(path: Path) -> list[str]:
    paragraphs = rm_seams.read_docx(path)["paragraphs"]
    assert isinstance(paragraphs, list)
    return [str(paragraph["text"]) for paragraph in paragraphs]


class TestTableTextIsRead(unittest.TestCase):
    """The defect itself, on the fixture that exposed it."""

    def test_the_skills_table_fixture_recovers_its_skills(self) -> None:
        recovered = rm_ingest.ingest(FIXTURES / "table_layout.docx").text
        for skill in ("Python, SQL", "Docker, Kubernetes, Terraform"):
            self.assertIn(skill, recovered)

    def test_cells_arrive_in_document_order_between_the_paragraphs(self) -> None:
        # Position matters as much as presence: a skills table sits BETWEEN
        # its heading and whatever follows, and text appended at the end
        # would land in the wrong section span.
        with tempfile.TemporaryDirectory() as tmp:
            document = docx.Document()
            document.add_paragraph("EXPERIENCE")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Languages"
            table.cell(0, 1).text = "Python"
            document.add_paragraph("EDUCATION")
            path = Path(tmp) / "ordered.docx"
            document.save(str(path))
            self.assertEqual(
                _texts(path),
                ["EXPERIENCE", "Languages", "Python", "EDUCATION"],
            )

    def test_a_nested_table_is_reached_too(self) -> None:
        # Word templates nest tables inside cells routinely; stopping at one
        # level would leave the same silent hole one layer down.
        with tempfile.TemporaryDirectory() as tmp:
            document = docx.Document()
            outer = document.add_table(rows=1, cols=1)
            inner = outer.cell(0, 0).add_table(rows=1, cols=1)
            inner.cell(0, 0).text = "Buried but readable"
            path = Path(tmp) / "nested.docx"
            document.save(str(path))
            self.assertIn("Buried but readable", _texts(path))


class TestTheParallelArraysStayAligned(unittest.TestCase):
    """Every per-line array must grow with the lines, or indices lie."""

    def _parsed(self) -> RawParse:
        return rm_ingest.ingest(FIXTURES / "table_layout.docx")

    def test_typography_arrays_match_the_line_count(self) -> None:
        # `line_emphasis` and `line_italic` are indexed by line number by
        # `dates_on_every_role`. A table paragraph that added a LINE without
        # adding an entry would silently shift every signature after it.
        parsed = self._parsed()
        lines = parsed.text.splitlines()
        self.assertEqual(len(parsed.line_emphasis), len(lines))
        self.assertEqual(len(parsed.line_italic), len(lines))


class TestWhatDidNotChange(unittest.TestCase):
    """The table COUNT is a separate signal and must not move."""

    def test_layout_tables_still_sees_the_table(self) -> None:
        # Reading a table's text is not a reason to stop warning about it:
        # the warning is about ORDER, which reading it does not fix.
        parsed = rm_ingest.ingest(FIXTURES / "table_layout.docx")
        self.assertTrue(parsed.layout.has_tables)

    def test_a_table_free_document_is_unaffected(self) -> None:
        before = rm_ingest.ingest(FIXTURES / "simple.docx").text
        self.assertIn("Jordan Example", before)
        self.assertNotIn("\n\n", before)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
