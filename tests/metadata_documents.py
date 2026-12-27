"""Documents carrying metadata and residue, built at TEST time into a temp dir.

Nothing here is committed as a file, and that is the point. The repo's PII
gate reads embedded metadata (`pii_scan`'s `BINARY_META` class) and fails on
any tag naming a person, a device or a place -- correctly, since a committed
PDF carrying an `Author` is exactly the leak the gate exists to catch. So a
fixture whose whole subject IS an `Author` field cannot be committed; it has
to be written fresh by the test that reads it. Every value below is an
obvious placeholder (`<template author>`, `Example Corp`), never a real name
and never a real résumé.

Three builders, one per producer. `write_reportlab_pdf` uses the same library
the shipped samples were generated with, so its Info dictionary is the real
thing a real producer writes (UTF-16 for a non-Latin title, a pinned date
under `invariant=1`). `write_minimal_pdf` hand-assembles a PDF byte by byte
-- objects, xref table, trailer -- because two cases need bytes no library
will write for you: an XMP packet (reportlab has no API for one) and an Info
string that does not decode. `write_docx` builds with python-docx and reaches
past its API with lxml where the API stops: tracked changes have no accessor,
and `docProps/app.xml` is a bare part with a blob.
"""

from __future__ import annotations

import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path

import docx
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.text.paragraph import Paragraph
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

#: The one placeholder identity every builder writes. Angle brackets on
#: purpose: nothing a scanner or a reader could mistake for a person.
TEMPLATE_AUTHOR = "<template author>"
TEMPLATE_EDITOR = "<template editor>"
EXAMPLE_COMPANY = "Example Corp"

#: A minimal XMP packet naming a creator, a creator tool, one attribute-form
#: property and a one-event editing history -- the four shapes a reader of
#: the packet has to handle. Byte-exact placeholders throughout.
XMP_PACKET = b"".join(
    [
        b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n',
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/">\n',
        b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n',
        b'<rdf:Description rdf:about=""\n',
        b'    xmlns:dc="http://purl.org/dc/elements/1.1/"\n',
        b'    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n',
        b'    xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"\n',
        b'    xmlns:stEvt="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#"\n',
        b'    xmp:CreateDate="2000-01-01T00:00:00Z">\n',
        b"<dc:creator><rdf:Seq><rdf:li>&lt;template author&gt;</rdf:li>"
        b"</rdf:Seq></dc:creator>\n",
        b"<xmp:CreatorTool>Example Writer 1.0</xmp:CreatorTool>\n",
        b'<xmpMM:History><rdf:Seq><rdf:li rdf:parseType="Resource">'
        b"<stEvt:action>saved</stEvt:action>"
        b"<stEvt:softwareAgent>Example Writer 1.0</stEvt:softwareAgent>"
        b"<stEvt:when>2000-01-01T00:00:00Z</stEvt:when>"
        b"</rdf:li></rdf:Seq></xmpMM:History>\n",
        b"</rdf:Description>\n</rdf:RDF>\n</x:xmpmeta>\n",
        b'<?xpacket end="w"?>',
    ]
)


def write_reportlab_pdf(
    path: Path,
    *,
    author: str = TEMPLATE_AUTHOR,
    title: str = "Sample: metadata",
    subject: str = "Example subject",
    keywords: str = "alpha, beta",
    creator: str = "Example Creator",
) -> None:
    """Write a one-page PDF whose Info dictionary carries the five settable fields.

    `invariant=1` pins the creation date and document ID, so two runs are
    byte-identical and the date the seam reports is a known constant.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setAuthor(author)
    canvas.setTitle(title)
    canvas.setSubject(subject)
    canvas.setKeywords(keywords)
    canvas.setCreator(creator)
    canvas.setFont("Helvetica", 11)
    canvas.drawString(72, 700, "Example body text")
    canvas.showPage()
    canvas.save()


def write_minimal_pdf(
    path: Path,
    *,
    info: Mapping[str, bytes] | None,
    xmp: bytes | None,
    xmp_filter: str | None = None,
) -> None:
    """Hand-assemble a one-page PDF with exactly the given Info bytes and XMP packet.

    `info` maps each key to the RAW bytes of its string object, written as a
    hex string so any byte sequence -- a UTF-16 BOM, a lone surrogate, a byte
    PDFDocEncoding leaves undefined -- reaches the reader untouched. `None`
    omits the `/Info` entry from the trailer altogether, which is how a PDF
    with no Info dictionary at all looks. `xmp=None` likewise omits the
    catalog's `/Metadata` entry. `xmp_filter` names a `/Filter` to declare on
    the stream without applying it -- the way to hand the reader a stream it
    cannot decode.
    """
    objects: list[bytes] = []
    catalog = b"<< /Type /Catalog /Pages 2 0 R"
    if xmp is not None:
        catalog += b" /Metadata 4 0 R"
    objects.append(catalog + b" >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>")
    if xmp is not None:
        declared_filter = (
            b"" if xmp_filter is None else b" /Filter /" + xmp_filter.encode("ascii")
        )
        objects.append(
            b"<< /Type /Metadata /Subtype /XML /Length %d%s >>\nstream\n"
            % (len(xmp), declared_filter)
            + xmp
            + b"\nendstream"
        )
    info_number: int | None = None
    if info is not None:
        entries = b" ".join(
            b"/" + key.encode("ascii") + b" <" + raw.hex().encode("ascii") + b">"
            for key, raw in info.items()
        )
        objects.append(b"<< " + entries + b" >>")
        info_number = len(objects)

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    trailer = b"<< /Size %d /Root 1 0 R" % (len(objects) + 1)
    if info_number is not None:
        trailer += b" /Info %d 0 R" % info_number
    out += b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref_at
    path.write_bytes(bytes(out))


def _append_tracked_insertion(paragraph: Paragraph, text: str, number: int) -> None:
    """Wrap a new run in `w:ins`, the way Word records an inserted revision."""
    paragraph._p.append(
        parse_xml(
            f'<w:ins {nsdecls("w")} w:id="{number}" w:author="&lt;editor&gt;" '
            f'w:date="2000-01-01T00:00:00Z"><w:r><w:t>{text}</w:t></w:r></w:ins>'
        )
    )


def _append_tracked_deletion(paragraph: Paragraph, text: str, number: int) -> None:
    """Append a `w:del` run: deleted text Word keeps in the file as `w:delText`."""
    paragraph._p.append(
        parse_xml(
            f'<w:del {nsdecls("w")} w:id="{number}" w:author="&lt;editor&gt;" '
            f'w:date="2000-01-01T00:00:00Z"><w:r><w:delText>{text}</w:delText>'
            "</w:r></w:del>"
        )
    )


def _set_app_property(document: docx.document.Document, name: str, value: str) -> None:
    """Insert `<name>value</name>` into `docProps/app.xml`, which python-docx never edits.

    The part is a bare blob, so the edit is textual.
    """
    for part in document.part.package.iter_parts():
        if str(part.partname) == "/docProps/app.xml":
            blob = part.blob
            assert isinstance(blob, bytes)
            marker = b"</Properties>"
            assert marker in blob
            # The default template already carries an EMPTY element for
            # some of these (`<Company></Company>`); a second one would
            # sit behind it unread.
            for empty in (f"<{name}></{name}>", f"<{name}/>"):
                blob = blob.replace(empty.encode("utf-8"), b"")
            part._blob = blob.replace(
                marker, f"<{name}>{value}</{name}>".encode("utf-8") + marker
            )
            return
    raise AssertionError("the default template ships docProps/app.xml")


def write_docx(
    path: Path,
    *,
    core: Mapping[str, object] | None = None,
    company: str | None = None,
    insertions: int = 0,
    deletions: int = 0,
    comment_texts: Sequence[str] = (),
    hidden_runs: Sequence[str] = (),
    unhidden_runs: Sequence[str] = (),
) -> None:
    """Write a DOCX carrying the requested core fields and body residue.

    `core` sets python-docx `core_properties` by attribute name. `company`
    lands in `docProps/app.xml`. `insertions`/`deletions` count `w:ins`/
    `w:del` revisions to inject. Each `hidden_runs` text becomes a run with
    Word's Hidden font property set; each `unhidden_runs` text becomes a run
    carrying the property explicitly switched OFF (`w:vanish w:val="0"`),
    the shape a run inheriting hidden from a style and overriding it takes.
    """
    document = docx.Document()
    paragraph = document.add_paragraph("Example body text")
    for name, value in (core or {}).items():
        setattr(document.core_properties, name, value)
    if company is not None:
        _set_app_property(document, "Company", company)
    for number in range(insertions):
        _append_tracked_insertion(paragraph, f"inserted {number}", number + 1)
    for number in range(deletions):
        _append_tracked_deletion(paragraph, f"deleted {number}", number + 101)
    for text in comment_texts:
        document.add_comment(paragraph.runs[0], text=text, author="<reviewer>")
    for text in hidden_runs:
        paragraph.add_run(text).font.hidden = True
    for text in unhidden_runs:
        paragraph.add_run(text).font.hidden = False
    document.save(str(path))


#: The three places a package names its app-properties part; all three go
#: when `strip_app_part` removes it, or python-docx refuses to open the file.
_APP_PART_REFERENCES = (
    b'<Override PartName="/docProps/app.xml" '
    b'ContentType="application/vnd.openxmlformats-officedocument.'
    b'extended-properties+xml"/>',
)


def strip_app_part(path: Path) -> None:
    """Rewrite the DOCX at `path` without its `/docProps/app.xml` part.

    macOS `textutil` and some converters write a package with no
    app-properties part at all; python-docx's default template always has
    one, so the shape has to be made. The part, its content-type override
    and its package relationship are all removed -- leaving a dangling
    reference to a missing part is a broken package, not a converter's.
    """
    with zipfile.ZipFile(path, "r") as source:
        entries = [(info, source.read(info.filename)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as rewritten:
        for info, blob in entries:
            if info.filename == "docProps/app.xml":
                continue
            if info.filename == "[Content_Types].xml":
                for reference in _APP_PART_REFERENCES:
                    blob = blob.replace(reference, b"")
            if info.filename == "_rels/.rels":
                blob = _without_app_relationship(blob)
            rewritten.writestr(info, blob)


def _without_app_relationship(rels: bytes) -> bytes:
    """`_rels/.rels` with the one `<Relationship .../>` targeting the app part removed."""
    start = rels.find(b"<Relationship ")
    while start != -1:
        end = rels.index(b"/>", start) + len(b"/>")
        if b'Target="docProps/app.xml"' in rels[start:end]:
            return rels[:start] + rels[end:]
        start = rels.find(b"<Relationship ", end)
    raise AssertionError("the default template relates docProps/app.xml")
