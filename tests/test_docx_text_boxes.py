"""A DOCX's floating text boxes are counted once each, and their words with them.

`rm_seams_docx._body_paragraphs` walks `w:p` and `w:tbl` siblings under the
body and recurses into table cells. A text box is under neither: Word writes
its content as a `w:txbxContent` nested inside `w:drawing//wps:txbx`
(DrawingML) or, in the legacy form, `w:pict//v:textbox`. So a resume keeping
its contact block, sidebar or skills list in a text box loses that content
before any check runs -- the same wrong-not-quiet failure the table fix in
`test_docx_table_text.py` records, with `match` reporting skills the document
plainly lists as gaps.

**The doubled form is the gotcha, and the first test here.** Word wraps every
modern text box in `mc:AlternateContent` with a `mc:Choice` (the `wps:txbx`
form) AND a `mc:Fallback` (the VML form) carrying the SAME text. A count that
walks the whole tree for `w:txbxContent` reads each such box twice. The seam
counts once per `mc:AlternateContent`, preferring the Choice, and a bare
legacy `w:pict//v:textbox` once.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import docx
from docx.oxml import parse_xml

from src import rm_ingest, rm_seams

FIXTURES = Path(__file__).resolve().parent / "fixtures"
# The fixture recipes import each other by bare name, so the directory is
# put on the path the way `make_fixtures.py` itself sees it.
sys.path.insert(0, str(FIXTURES))

from fixture_text_boxes import (  # noqa: E402 -- needs the path above
    CONTACT_LINE,
    NAMESPACES,
    SKILL_LINES,
    anchor_box,
    drawingml_box_xml,
    legacy_vml_box_xml,
)


def _text_boxes(path: Path) -> list[str]:
    boxes = rm_seams.read_docx(path)["text_boxes"]
    assert isinstance(boxes, list)
    return [str(box) for box in boxes]


def _paragraph_texts(path: Path) -> list[str]:
    paragraphs = rm_seams.read_docx(path)["paragraphs"]
    assert isinstance(paragraphs, list)
    return [str(paragraph["text"]) for paragraph in paragraphs]


def _document_with(run_xml: str) -> "docx.document.Document":
    """A one-paragraph document whose only content is the box in `run_xml`."""
    document = docx.Document()
    anchor_box(document.add_paragraph(), run_xml)
    return document


class TestTextBoxesAreCountedOnce(unittest.TestCase):
    """One box, one entry -- whichever of Word's shapes wrote it."""

    def test_a_modern_box_with_choice_and_fallback_is_counted_once(self) -> None:
        # The load-bearing case: the Choice and the Fallback carry the same
        # `w:txbxContent`, and a whole-tree count reads this one box as two.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modern.docx"
            _document_with(drawingml_box_xml(("one box",))).save(str(path))
            self.assertEqual(_text_boxes(path), ["one box"])

    def test_a_legacy_vml_box_is_counted_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.docx"
            _document_with(legacy_vml_box_xml(("old box",))).save(str(path))
            self.assertEqual(_text_boxes(path), ["old box"])

    def test_a_document_with_no_boxes_reports_an_empty_list(self) -> None:
        # An empty list, never a missing key: "checked, and none" is the
        # measured pass the trap reports, and it must be told apart from a
        # format that cannot answer.
        self.assertEqual(_text_boxes(FIXTURES / "simple.docx"), [])


class TestTheFixture(unittest.TestCase):
    """The committed document: two boxes, two shapes, in anchor order."""

    def test_the_two_boxes_arrive_in_anchor_order_with_their_lines(self) -> None:
        self.assertEqual(
            _text_boxes(FIXTURES / "text_boxes.docx"),
            [CONTACT_LINE, "\n".join(SKILL_LINES)],
        )


def _alternate_content(choice_xml: str | None, fallback_xml: str | None) -> str:
    """A hand-shaped `mc:AlternateContent` run, with either half optional."""
    choice = f'<mc:Choice Requires="wps">{choice_xml}</mc:Choice>' if choice_xml else ""
    fallback = f"<mc:Fallback>{fallback_xml}</mc:Fallback>" if fallback_xml else ""
    return (
        f"<w:r {NAMESPACES}><mc:AlternateContent>{choice}{fallback}"
        "</mc:AlternateContent></w:r>"
    )


def _comment(text: str) -> object:
    """An XML comment node, parsed out of a throwaway run."""
    return parse_xml(f"<w:r {NAMESPACES}><!-- {text} --></w:r>")[0]


def _bare_vml_pict(text: str) -> str:
    """A `w:pict` holding one VML text box, as a Fallback carries it."""
    return (
        '<w:pict><v:shape id="x" type="#_x0000_t202"><v:textbox><w:txbxContent>'
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
        "</w:txbxContent></v:textbox></v:shape></w:pict>"
    )


class TestWhereTheAnchorSits(unittest.TestCase):
    """A box is found wherever its anchoring paragraph is."""

    def test_a_box_anchored_in_a_table_cell_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            document = docx.Document()
            cell = document.add_table(rows=1, cols=1).cell(0, 0)
            anchor_box(cell.paragraphs[0], legacy_vml_box_xml(("in a cell",)))
            path = Path(tmp) / "cell.docx"
            document.save(str(path))
            self.assertEqual(_text_boxes(path), ["in a cell"])

    def test_a_box_inside_a_box_is_its_own_box_after_its_container(self) -> None:
        inner = legacy_vml_box_xml(("inner",))
        outer = (
            f"<w:r {NAMESPACES}><w:pict><v:shape><v:textbox><w:txbxContent>"
            f"<w:p><w:r><w:t>outer</w:t></w:r>{inner}</w:p>"
            "</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested.docx"
            _document_with(outer).save(str(path))
            self.assertEqual(_text_boxes(path)[1:], ["inner"])

    def test_an_xml_comment_beside_a_box_is_stepped_over(self) -> None:
        # Legal in document.xml and written by some generators. lxml gives a
        # comment a callable `tag` and no children, so the walk descends into
        # it and finds nothing -- pinned so a guard is never added for it.
        # The comment nodes are parsed inside a throwaway run, since the
        # typed parser python-docx exposes only parses whole elements.
        with tempfile.TemporaryDirectory() as tmp:
            document = docx.Document()
            paragraph = document.add_paragraph()
            paragraph._p.append(_comment("inside the paragraph"))
            anchor_box(paragraph, legacy_vml_box_xml(("after a comment",)))
            document.element.body.append(_comment("in the body"))
            path = Path(tmp) / "commented.docx"
            document.save(str(path))
            self.assertEqual(_text_boxes(path), ["after a comment"])


class TestTheCompatibilityWrapper(unittest.TestCase):
    """`mc:AlternateContent` is one box: the Choice where it has one, else the Fallback."""

    def test_the_fallback_is_read_when_the_choice_holds_no_box(self) -> None:
        # A Choice that is a plain shape with no text body, and a Fallback
        # that is a VML box: what a converter that puts text only in the
        # legacy half produces. The Fallback exists to be read by a consumer
        # that cannot read the Choice, and here that consumer is this seam.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fallback.docx"
            run = _alternate_content(
                "<w:drawing><wp:anchor/></w:drawing>", _bare_vml_pict("fallback only")
            )
            _document_with(run).save(str(path))
            self.assertEqual(_text_boxes(path), ["fallback only"])

    def test_a_wrapper_with_only_a_fallback_is_read_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "no_choice.docx"
            _document_with(_alternate_content(None, _bare_vml_pict("lone"))).save(
                str(path)
            )
            self.assertEqual(_text_boxes(path), ["lone"])

    def test_a_wrapper_holding_no_box_in_either_half_is_no_box(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "boxless.docx"
            run = _alternate_content("<w:drawing><wp:anchor/></w:drawing>", None)
            _document_with(run).save(str(path))
            self.assertEqual(_text_boxes(path), [])


class TestBoxContentIsRead(unittest.TestCase):
    """A text box's words join the document flow at its anchor.

    Measured both ways on the committed fixture before this was written.
    Unread, `match` reported three of four required skills as gaps and
    `contact_block_complete` reported the contact block "missing an email
    address and a phone number" -- two affirmative false statements about a
    document that plainly carries both, with no row naming the cause. Read,
    every row states what is true of the document and `text_boxes` alone
    carries the warning, following the same `layout_tables` rule used for table cells.
    """

    def test_the_boxes_paragraphs_follow_their_anchor_paragraph(self) -> None:
        # The anchor paragraph itself stays (blank: its run holds a box, not
        # text), and the box's lines come right after it -- the contact line
        # under the name, the skills under their heading, where the author
        # anchored them. Position matters as much as presence, for the same
        # reason `test_docx_table_text.py` gives: text appended at the end
        # would land in the wrong section span.
        texts = _paragraph_texts(FIXTURES / "text_boxes.docx")
        self.assertEqual(texts[:3], ["Jordan Example", "", CONTACT_LINE])
        self.assertEqual(texts[-3:], ["", *SKILL_LINES])

    def test_the_ingested_text_carries_the_skills_and_the_contact_line(self) -> None:
        recovered = rm_ingest.ingest(FIXTURES / "text_boxes.docx").text
        for line in (CONTACT_LINE, *SKILL_LINES):
            self.assertIn(line, recovered)

    def test_a_modern_box_is_read_once_into_the_flow(self) -> None:
        # The same doubling as the count: the Choice and the Fallback carry
        # the same paragraphs, and reading both would put every box's words
        # into the flow twice.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modern.docx"
            _document_with(drawingml_box_xml(("one box",))).save(str(path))
            self.assertEqual(_paragraph_texts(path), ["", "one box"])
