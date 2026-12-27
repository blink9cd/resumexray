"""`rm_metadata_xml`: the two XML containers flattened, driven with bare bytes.

`tests/test_seams_metadata.py` proves the same functions through real
documents; this suite drives them directly, because the shapes an XMP packet
may take -- an `rdf:Alt` title, a `rdf:Bag` of subjects, a bare structure,
an empty item -- are cheaper to state as bytes than to wrap in a PDF each.
"""

from __future__ import annotations

import unittest

from src import rm_metadata_xml

_RDF = 'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"'
_DC = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'
_MM = 'xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"'
_REF = 'xmlns:stRef="http://ns.adobe.com/xap/1.0/sType/ResourceRef#"'


def _packet(body: str) -> bytes:
    return (
        f"<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF {_RDF}>"
        f"<rdf:Description rdf:about='' {_DC} {_MM} {_REF}>{body}"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
    ).encode("utf-8")


class TestXmpEntries(unittest.TestCase):
    """Every property shape XMP allows, read to one string each."""

    def test_an_alt_and_a_bag_read_like_a_seq(self) -> None:
        found = rm_metadata_xml.xmp_entries(
            _packet(
                "<dc:title><rdf:Alt><rdf:li xml:lang='x-default'>Sample"
                "</rdf:li></rdf:Alt></dc:title>"
                "<dc:subject><rdf:Bag><rdf:li>alpha</rdf:li><rdf:li>beta"
                "</rdf:li></rdf:Bag></dc:subject>"
            )
        )
        self.assertEqual(
            found,
            [
                {"name": "dc:title", "value": "Sample"},
                {"name": "dc:subject", "value": "alpha; beta"},
            ],
        )

    def test_a_bare_structure_reads_as_field_value_pairs(self) -> None:
        found = rm_metadata_xml.xmp_entries(
            _packet(
                "<xmpMM:DerivedFrom rdf:parseType='Resource'>"
                "<stRef:instanceID>uuid:example</stRef:instanceID>"
                "<stRef:documentID>uuid:example-doc</stRef:documentID>"
                "</xmpMM:DerivedFrom>"
            )
        )
        self.assertEqual(
            found,
            [
                {
                    "name": "xmpMM:DerivedFrom",
                    "value": "instanceID=uuid:example, documentID=uuid:example-doc",
                }
            ],
        )

    def test_an_empty_container_and_an_empty_property_read_as_empty(self) -> None:
        found = rm_metadata_xml.xmp_entries(
            _packet("<dc:creator><rdf:Seq/></dc:creator><dc:rights/>")
        )
        self.assertEqual(
            found,
            [
                {"name": "dc:creator", "value": ""},
                {"name": "dc:rights", "value": ""},
            ],
        )

    def test_a_non_item_child_of_a_container_is_ignored(self) -> None:
        # Only `rdf:li` is an item; anything else under a Seq is not one.
        found = rm_metadata_xml.xmp_entries(
            _packet(
                "<dc:creator><rdf:Seq><rdf:li>a</rdf:li><dc:stray>x</dc:stray>"
                "</rdf:Seq></dc:creator>"
            )
        )
        self.assertEqual(found, [{"name": "dc:creator", "value": "a"}])

    def test_an_unprefixed_attribute_or_element_is_not_a_property(self) -> None:
        # `rdf:about` is RDF plumbing; an element in no namespace names
        # nothing this tool knows.
        found = rm_metadata_xml.xmp_entries(_packet("<plain>x</plain>"))
        self.assertEqual(found, [])

    def test_a_packet_with_no_description_yields_nothing(self) -> None:
        self.assertEqual(rm_metadata_xml.xmp_entries(b"<x/>"), [])


class TestParseGuarded(unittest.TestCase):
    """The three refusals, each on its own."""

    def test_over_the_cap(self) -> None:
        self.assertIsNone(rm_metadata_xml.parse_guarded(b"<x/>", max_bytes=3))

    def test_an_entity_declaration_is_refused_without_a_doctype_keyword(self) -> None:
        self.assertIsNone(
            rm_metadata_xml.parse_guarded(b'<!ENTITY a "a"><x/>', max_bytes=100)
        )

    def test_malformed_xml(self) -> None:
        self.assertIsNone(rm_metadata_xml.parse_guarded(b"<x>", max_bytes=100))

    def test_utf16_doctype_and_entity_are_refused(self) -> None:
        xml_str = '<!DOCTYPE x [<!ENTITY a "boom">]><x>&a;</x>'
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            self.assertIsNone(
                rm_metadata_xml.parse_guarded(xml_str.encode(encoding), max_bytes=1000)
            )

    def test_well_formed_xml_parses(self) -> None:
        root = rm_metadata_xml.parse_guarded(b"<x/>", max_bytes=100)
        self.assertIsNotNone(root)


class TestAppEntries(unittest.TestCase):
    """`docProps/app.xml`, the part python-docx never reads."""

    def test_only_the_reported_properties_come_back_in_catalog_order(self) -> None:
        blob = (
            b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
            b'2006/extended-properties"><Pages>3</Pages><Company>Example Corp'
            b"</Company><Application>Example Word</Application></Properties>"
        )
        self.assertEqual(
            rm_metadata_xml.app_entries(blob),
            [
                {"name": "Application", "value": "Example Word"},
                {"name": "Company", "value": "Example Corp"},
            ],
        )

    def test_an_unreadable_part_is_the_one_undecodable_entry(self) -> None:
        self.assertEqual(
            rm_metadata_xml.app_entries(b"<Properties"),
            [{"name": "part", "value": None}],
        )

    def test_custom_entries_reads_named_properties_and_handles_invalid_xml(
        self,
    ) -> None:
        blob = (
            b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
            b'2006/custom-properties">'
            b'<property name="Department"><lpwstr>Engineering</lpwstr></property>'
            b'<property name="   "><lpwstr>Ignored</lpwstr></property>'
            b"</Properties>"
        )
        self.assertEqual(
            rm_metadata_xml.custom_entries(blob),
            [{"name": "Department", "value": "Engineering"}],
        )
        self.assertEqual(
            rm_metadata_xml.custom_entries(b"<broken"),
            [{"name": "part", "value": None}],
        )


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
