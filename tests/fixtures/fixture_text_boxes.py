"""The resume that keeps its contact line and its skills in floating text boxes.

A text box is drawn OVER the page rather than placed IN it: Word records the
box's content under the run that anchors it, inside a `w:txbxContent`, which
is neither a body paragraph nor a table cell. A parser walking paragraphs and
tables never enters it, so a resume laying out its sidebar, contact block or
skills list this way loses that content before any check runs -- and "avoid
text boxes" is in every ATS guide precisely because of it.

Two boxes, in the two shapes Word writes:

* a DrawingML box (`wps:txbx`), which Word wraps in `mc:AlternateContent`
  with a `mc:Choice` holding the DrawingML form AND a `mc:Fallback` holding a
  VML copy carrying the SAME text. That doubling is the gotcha the whole
  measurement is designed around: a naive count of `w:txbxContent` reads one
  box as two;
* a legacy VML box (`v:textbox`) with no `mc:AlternateContent` around it, the
  form Word 2003-2007 wrote and a converter still writes.

`python-docx` has no text-box API, so both are injected as XML. The fragments
below are the shapes Word writes with the geometry attributes it needs to
render, trimmed of nothing a parser reads; a reader can open the fixture in
Word and see two boxes on the page.
"""

from __future__ import annotations

from pathlib import Path

import docx
from docx.oxml import parse_xml
from docx.text.paragraph import Paragraph
from fixture_common import EMAIL, NAME, PHONE, pin_docx_timestamps

#: The contact line the DrawingML box holds. Its whole reason for being a
#: contact line: `contact_block_complete` is the check that reports it missing
#: when the box is not read, proving why text boxes are extracted into the flow.
CONTACT_LINE = f"{EMAIL} | {PHONE}"

#: The skills the legacy VML box holds, as the two lines a sidebar sets them
#: on. `match` reports each unmentioned one as a gap when the box is not read.
SKILL_LINES = ("Python, SQL, Terraform", "Docker, Kubernetes")

#: Every namespace the two fragments declare, public so a test can shape a
#: fragment of its own. Declared on each fragment root rather than registered
#: globally: a registered prefix is process-wide state, and a fixture recipe
#: should not change how every other module's XML serializes.
NAMESPACES = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:o="urn:schemas-microsoft-com:office:office"'
)

#: EMUs per inch, DrawingML's unit: the boxes are sized in it.
_EMU_PER_INCH = 914400


def _paragraph_xml(lines: tuple[str, ...]) -> str:
    """One `w:p` per line, the content a `w:txbxContent` carries."""
    return "".join(
        f"<w:p><w:r><w:t xml:space='preserve'>{line}</w:t></w:r></w:p>"
        for line in lines
    )


def _vml_shape_xml(shape_id: int, lines: tuple[str, ...], width_in: float) -> str:
    """A VML `v:shape` carrying a `v:textbox`, the legacy form and the fallback form.

    One function for both because Word writes the same VML either way: the
    fallback of a modern box IS a legacy box, which is what makes the
    doubling invisible to a count that does not know the wrapper.
    """
    return (
        f'<v:shape id="Text Box {shape_id}" o:spid="_x0000_s{1025 + shape_id}" '
        f'type="#_x0000_t202" style="position:absolute;margin-left:0;'
        f"margin-top:0;width:{width_in}in;height:0.6in;z-index:{shape_id}"
        f'">'
        f"<v:textbox><w:txbxContent>{_paragraph_xml(lines)}</w:txbxContent>"
        f"</v:textbox></v:shape>"
    )


def drawingml_box_xml(lines: tuple[str, ...], width_in: float = 3.0) -> str:
    """A modern text box as Word writes it: `mc:AlternateContent` with BOTH forms.

    Public so a test can build a document holding exactly this shape and
    prove the count reads it once. The Choice carries the DrawingML box; the
    Fallback carries the VML copy with the same `lines`.
    """
    extent = int(width_in * _EMU_PER_INCH)
    return (
        f"<w:r {NAMESPACES}><mc:AlternateContent>"
        '<mc:Choice Requires="wps"><w:drawing>'
        '<wp:anchor distT="0" distB="0" distL="114300" distR="114300" '
        'simplePos="0" relativeHeight="251659264" behindDoc="0" locked="0" '
        'layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset>'
        "</wp:positionH>"
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset>'
        "</wp:positionV>"
        f'<wp:extent cx="{extent}" cy="548640"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        '<wp:docPr id="1" name="Text Box 1"/><wp:cNvGraphicFramePr/>'
        "<a:graphic><a:graphicData "
        'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<wps:wsp><wps:cNvSpPr txBox="1"/>'
        f'<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{extent}" cy="548640"/>'
        '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr>'
        f"<wps:txbx><w:txbxContent>{_paragraph_xml(lines)}</w:txbxContent></wps:txbx>"
        '<wps:bodyPr rot="0" vert="horz" wrap="square" anchor="t" '
        'anchorCtr="0"><a:noAutofit/></wps:bodyPr>'
        "</wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing>"
        "</mc:Choice>"
        f"<mc:Fallback><w:pict>{_vml_shape_xml(1, lines, width_in)}</w:pict>"
        "</mc:Fallback></mc:AlternateContent></w:r>"
    )


def legacy_vml_box_xml(lines: tuple[str, ...], width_in: float = 3.0) -> str:
    """A legacy text box: a bare `w:pict` with no `mc:AlternateContent` around it.

    Public for the same reason as `drawingml_box_xml`: a test that wants only
    this shape builds it here rather than restating the XML.
    """
    return (
        f"<w:r {NAMESPACES}><w:pict>{_vml_shape_xml(2, lines, width_in)}</w:pict></w:r>"
    )


def anchor_box(paragraph: Paragraph, run_xml: str) -> None:
    """Append `run_xml` -- a `w:r` holding a text box -- to `paragraph`.

    The paragraph is the box's ANCHOR: where in the flow Word records it,
    which is not where on the page it is drawn. A reader that reaches the
    box at all reaches it here.
    """
    # python-docx's own parser rather than lxml's directly: it is the one
    # the document was read with, and it is typed, so no stub package is
    # needed for a fixture recipe.
    paragraph._p.append(parse_xml(run_xml))


def make_text_boxes_docx(path: Path) -> None:
    """Write a resume whose contact line and skills live in floating text boxes.

    The body is the ordinary flow every other DOCX fixture carries; what
    differs is that the two pieces of content every check most needs are not
    in it. The contact line sits in a DrawingML box anchored under the name,
    and the skills in a legacy VML box anchored under the SKILLS heading --
    one of each form, so both shapes are exercised by one document.
    """
    document = docx.Document()
    document.add_paragraph(NAME, style="Title")
    anchor_box(document.add_paragraph(), drawingml_box_xml((CONTACT_LINE,)))
    document.add_heading("Experience", level=1)
    document.add_paragraph(
        "Senior Analyst, Example Corp -- 2021-2026", style="List Bullet"
    )
    document.add_paragraph(
        "Led a migration of 40 reporting pipelines.", style="List Bullet"
    )
    document.add_heading("Education", level=1)
    document.add_paragraph("B.S. in Statistics, Example State University -- 2017")
    document.add_heading("Skills", level=1)
    anchor_box(document.add_paragraph(), legacy_vml_box_xml(SKILL_LINES))
    document.save(str(path))
    pin_docx_timestamps(path)
