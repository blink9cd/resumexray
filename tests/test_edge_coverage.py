"""Behavioral tests for edge paths across data loading, ingest, normalize, and parsing."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import (
    rm_data_files,
    rm_ingest,
    rm_ingest_format,
    rm_normalize,
    rm_paths,
    rm_rule_basis,
    rm_structured,
    rm_text_shapes,
)
from src.rm_model import LayoutSignals, RawParse, Typography


class TestDataFilesErrors(unittest.TestCase):
    """`rm_data_files.reading` wraps expected load failures and leaves bugs unwrapped."""

    def test_missing_file_raises_data_file_error(self) -> None:
        with self.assertRaises(rm_data_files.DataFileError) as ctx:
            with rm_data_files.reading("nonexistent_catalog.json") as path:
                path.read_text(encoding="utf-8")
        self.assertIn("nonexistent_catalog.json", str(ctx.exception))

    def test_unexpected_runtime_error_propagates_unwrapped(self) -> None:
        with self.assertRaises(RuntimeError):
            with rm_data_files.reading("traps.json"):
                raise RuntimeError("boom")


class TestLegacyDocRejection(unittest.TestCase):
    """OLE2 legacy `.doc` files are detected and rejected cleanly."""

    def test_ole2_magic_detected_and_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "legacy.doc"
            doc.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
            self.assertEqual(rm_ingest_format.detect_format(doc), "ole2")
            with self.assertRaises(rm_ingest.IngestError) as ctx:
                rm_ingest.ingest(doc)
        self.assertIn("legacy Microsoft Office", str(ctx.exception))


class TestNormalizeEdgeCases(unittest.TestCase):
    """Empty-line hyphenation rejoin and misaligned source reconciliation."""

    def test_rejoin_hyphenated_empty_lines(self) -> None:
        lines, sources = rm_normalize._rejoin_tracked([], [], ("-",), 2)
        self.assertEqual(lines, [""])
        self.assertEqual(sources, [None])

    def test_reconciled_sources_abstains_on_mismatch(self) -> None:
        result = rm_normalize._aligned_sources("alpha\nbeta", [("gamma", 0)])
        self.assertEqual(result, (None, None))


class TestRuleBasisValidation(unittest.TestCase):
    """Invalid format sets in `rule_basis.json` fail validation loudly."""

    def test_invalid_format_set_raises_data_file_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "rule_basis.json"
            bad.write_text(
                json.dumps(
                    {
                        "bases": {
                            "ats": {
                                "bad_check": {
                                    "kind": "mechanical",
                                    "note": "x",
                                    "formats": ["unknown_fmt"],
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
                newline="\n",
            )
            with mock.patch.object(rm_paths, "data_file", return_value=bad):
                with self.assertRaises(rm_data_files.DataFileError):
                    rm_rule_basis.check_formats()


class TestStructuredAndTextShapesEdges(unittest.TestCase):
    """Parenthesized phone numbers and merged frequency-excluded spans."""

    def test_structured_parse_preserves_opening_paren_on_phone(self) -> None:
        text = "Alex Rivera\n(555) 555-0117\nalex@example.com\n"
        parsed = RawParse(
            text=text,
            source_format="text",
            page_count=1,
            layout=LayoutSignals(
                has_tables=False,
                est_columns=1,
                contact_in_header_footer=False,
                is_image_only=False,
                embedded_image_count=0,
                text_box_word_counts=(),
                extraction=None,
                extractable_chars=len(text),
                total_content_chars=len(text),
            ),
            typography=Typography(applicable=False, min_body_pt=None),
            sections=(),
        )
        structured = rm_structured.build_parse(parsed, [])
        self.assertIn("(555) 555-0117", structured.basics.phones)

    def test_frequency_excluded_spans_merges_contact_and_location(self) -> None:
        spans = rm_text_shapes.frequency_excluded_spans("Austin, TX | alex@example.com")
        self.assertGreaterEqual(len(spans), 2)
