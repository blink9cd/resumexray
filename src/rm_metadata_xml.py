"""Two XML metadata containers, flattened to name/value pairs -- pure, no I/O.

A PDF's XMP packet (the catalog's `/Metadata` stream) and a DOCX's
`docProps/app.xml` are both XML a résumé carries outside any page, and both
arrive here as bytes the seam pulled out of the container. This module turns
each into the same flat shape, `MetadataEntry`, so everything downstream --
the checks, the renderers, the JSON payload -- handles one kind of thing.

**The guard runs before the parse, on every packet.** Both blobs are
untrusted input from a file a stranger uploaded, so each is refused -- reported
as one undecodable entry, never silently skipped -- when it is over
`MAX_XMP_BYTES`, or declares a `DOCTYPE` or an `ENTITY` (a real XMP packet
never carries either; an entity-expansion attack always does), or simply fails
to parse. That is project standards entity-expansion guard, shipped with
the parser on day one rather than after an incident.

**XMP property names follow the namespace URI, never the packet's own prefix.**
A producer may bind Dublin Core to any prefix it likes, so reporting the prefix
the file happened to use would make two producers' packets read differently
for the same fact. `XMP_NAMESPACES` maps the URIs this tool reports to their
conventional prefixes; a property in any other namespace (PDF/A conformance
ids, page-geometry schemas) is a fact about the file format, not about the
author, and is not reported.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from xml.parsers import expat
from typing import TypedDict


class MetadataEntry(TypedDict):
    """One named value a document carries outside its pages -- primitives only.

    `value` is `None` when the field is PRESENT but would not decode: an
    Info string in neither of a PDF's two encodings, an XMP packet that is
    not XML. Reported rather than dropped, because "we could not read it"
    is a different claim from "it is not there".
    """

    name: str
    value: str | None


#: An XMP packet is a few kilobytes; a megabyte of it is not a résumé's
#: metadata, and the byte cap is what bounds the parse below when nothing
#: else would.
MAX_XMP_BYTES = 1_000_000

#: The XMP namespaces reported, keyed by URI (module docstring).
XMP_NAMESPACES: dict[str, str] = {
    "http://purl.org/dc/elements/1.1/": "dc",
    "http://ns.adobe.com/xap/1.0/": "xmp",
    "http://ns.adobe.com/pdf/1.3/": "pdf",
    "http://ns.adobe.com/xap/1.0/mm/": "xmpMM",
    "http://ns.adobe.com/pdfx/1.3/": "pdfx",
    "http://ns.adobe.com/photoshop/1.0/": "photoshop",
    "http://ns.adobe.com/xap/1.0/rights/": "xmpRights",
}

#: The `docProps/app.xml` properties reported. `Pages`/`Words`/`Characters`
#: are a renderer's cached counts (unreliable across renderers, so never
#: read); these six say who made the file and with what.
APP_PROPERTIES: tuple[str, ...] = (
    "Application",
    "AppVersion",
    "Company",
    "Manager",
    "Template",
    "TotalTime",
)

#: The one entry an unreadable container reports, per container.
UNDECODABLE_XMP: MetadataEntry = {"name": "packet", "value": None}
UNDECODABLE_APP: MetadataEntry = {"name": "part", "value": None}

_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_DESCRIPTION = f"{{{_RDF}}}Description"
_ITEM = f"{{{_RDF}}}li"
_CONTAINERS = frozenset({f"{{{_RDF}}}Seq", f"{{{_RDF}}}Bag", f"{{{_RDF}}}Alt"})
_APP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
_CUSTOM_NS = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"


class ForbiddenXmlError(Exception):
    """Raised when expat encounters a DOCTYPE or ENTITY declaration."""


def _reject_dtd(*_args: object) -> None:
    """Abort expat parsing immediately on any DTD or entity declaration."""
    raise ForbiddenXmlError


def create_dtd_guard() -> expat.XMLParserType:
    """Return a streaming expat parser that raises `ForbiddenXmlError` on DTD/ENTITY."""
    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _reject_dtd
    parser.EntityDeclHandler = _reject_dtd
    return parser


def feed_dtd_guard(
    parser: expat.XMLParserType | None, chunk: bytes, *, final: bool = False
) -> expat.XMLParserType | None:
    """Feed *chunk* to *parser*, propagating `ForbiddenXmlError` and stopping on `ExpatError`."""
    if parser is None:
        return None
    try:
        parser.Parse(chunk, final)
    except expat.ExpatError:
        return None
    return parser


def parse_guarded(blob: bytes, *, max_bytes: int = MAX_XMP_BYTES) -> ET.Element | None:
    """Parse `blob` as XML, or return `None` for anything the guard refuses.

    Three refusals, all before or instead of a parse (module docstring): over
    `max_bytes`, carrying a DOCTYPE or ENTITY declaration (in any encoding,
    including UTF-16/UTF-32), or not well-formed. The caller reports every
    `None` as undecodable rather than absent.
    """
    if len(blob) > max_bytes:
        return None
    parser = create_dtd_guard()
    try:
        parser.Parse(blob, True)
    except (ForbiddenXmlError, expat.ExpatError):
        return None
    try:
        return ET.fromstring(blob)
    except ET.ParseError:  # pragma: no cover - expat already validated well-formedness
        return None


def _qualified_name(tag: str) -> str | None:
    """`{uri}local` as `prefix:local` for a reported namespace, else `None`."""
    if not tag.startswith("{"):
        return None
    uri, local = tag[1:].split("}", 1)
    prefix = XMP_NAMESPACES.get(uri)
    return f"{prefix}:{local}" if prefix is not None else None


def _local_name(tag: str) -> str:
    """The local part of an ElementTree tag, with or without a namespace."""
    return tag.rsplit("}", 1)[-1]


def _text(element: ET.Element) -> str:
    """An element's own text, stripped, or the empty string."""
    return (element.text or "").strip()


def _structure_text(element: ET.Element) -> str:
    """A structured value (`rdf:parseType="Resource"`) as `field=value` pairs.

    An `xmpMM:History` event is the common case: `action`, `softwareAgent`
    and `when` read together as one line, which is how an editing trail is
    meant to be read.
    """
    children = list(element)
    if not children:
        return _text(element)
    return ", ".join(f"{_local_name(child.tag)}={_text(child)}" for child in children)


def _property_value(element: ET.Element) -> str:
    """One XMP property's value: simple text, an array's items, or a structure.

    Array items (`rdf:li` under a `Seq`/`Bag`/`Alt`) are joined with `; ` --
    a multi-valued creator, or the events of a history -- so one entry
    carries the whole property rather than the first item only.
    """
    for child in element:
        if child.tag in _CONTAINERS:
            return "; ".join(
                _structure_text(item) for item in child if item.tag == _ITEM
            )
    return _structure_text(element)


def xmp_entries(blob: bytes) -> list[MetadataEntry]:
    """Every reported property in an XMP packet, in packet order.

    Reads both lawful spellings of a property: as a child element of an
    `rdf:Description`, and as an attribute on it. A packet the guard refuses
    yields the one `UNDECODABLE_XMP` entry.
    """
    root = parse_guarded(blob)
    if root is None:
        return [UNDECODABLE_XMP]
    entries: list[MetadataEntry] = []
    for description in root.iter(_DESCRIPTION):
        for attribute, value in description.attrib.items():
            name = _qualified_name(attribute)
            if name is not None:
                entries.append({"name": name, "value": value})
        for child in description:
            name = _qualified_name(child.tag)
            if name is not None:
                entries.append({"name": name, "value": _property_value(child)})
    return entries


def app_entries(blob: bytes) -> list[MetadataEntry]:
    """The reported `docProps/app.xml` properties in `blob`, in `APP_PROPERTIES` order.

    An unreadable part yields the one `UNDECODABLE_APP` entry. A property
    that is absent from the part is absent from the result: this reads what
    is there and does not fabricate a blank for what is not.
    """
    root = parse_guarded(blob)
    if root is None:
        return [UNDECODABLE_APP]
    entries: list[MetadataEntry] = []
    for name in APP_PROPERTIES:
        element = root.find(f"{{{_APP_NS}}}{name}")
        if element is not None:
            entries.append({"name": name, "value": _text(element)})
    return entries


def custom_entries(blob: bytes) -> list[MetadataEntry]:
    """The custom properties in `docProps/custom.xml`, in document order.

    An unreadable part yields the one `UNDECODABLE_APP` entry.
    """
    root = parse_guarded(blob)
    if root is None:
        return [UNDECODABLE_APP]
    entries: list[MetadataEntry] = []
    for prop in root.findall(f"{{{_CUSTOM_NS}}}property"):
        name = prop.get("name", "").strip()
        if not name:
            continue
        parts = [chunk.strip() for chunk in prop.itertext() if chunk.strip()]
        value = "; ".join(parts)
        entries.append({"name": name, "value": value})
    return entries
