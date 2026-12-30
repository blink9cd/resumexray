"""Targeted regression tests for edge cases across core modules."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from typing import Any
from unittest import mock

from pdfminer.pdftypes import PDFStream
from pdfminer.psparser import PSException, PSLiteral

from src import (
    rm_ats_loaders,
    rm_cli,
    rm_config,
    rm_diff,
    rm_file_checks,
    rm_ingest,
    rm_metadata_xml,
    rm_overlay,
    rm_paths,
    rm_report_ats,
    rm_report_ats_checks,
    rm_report_diff,
    rm_role_lines,
    rm_seams,
    rm_seams_fonts,
    rm_seams_metadata,
    rm_settings,
    rm_strip_metadata,
)
from src.rm_model import (
    AtsFinding,
    AtsReport,
    Outcome,
    Parsability,
    Severity,
    Typography,
)


class TestBoundedXmpAndExternalRels(unittest.TestCase):
    """High #2/#3 and Medium #6/#7/#8 regressions."""

    def test_bounded_stream_bytes_rejects_decode_parms_multi_filter_and_truncated(
        self,
    ) -> None:
        payload = b"<x/>"
        compressed = zlib.compress(payload)

        # Short alias /Fl with no params succeeds
        fl = PDFStream({}, compressed)
        fl.get_filters = mock.Mock(return_value=[(PSLiteral("Fl"), None)])  # type: ignore[method-assign]
        self.assertEqual(rm_seams_metadata._bounded_stream_bytes(fl), payload)

        # /FlateDecode with predictor /DecodeParms is refused
        with_parms = PDFStream({}, compressed)
        with_parms.get_filters = mock.Mock(  # type: ignore[method-assign]
            return_value=[(PSLiteral("FlateDecode"), {"Predictor": 12})]
        )
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(with_parms))

        # Multi-filter chain is refused
        multi = PDFStream({}, compressed)
        multi.get_filters = mock.Mock(  # type: ignore[method-assign]
            return_value=[
                (PSLiteral("ASCII85Decode"), {}),
                (PSLiteral("FlateDecode"), {}),
            ]
        )
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(multi))

        # Truncated zlib stream (eof is False) is refused
        truncated = PDFStream({}, compressed[:-4])
        truncated.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(truncated))

    def test_bounded_stream_bytes_decrypts_before_flate_and_handles_ps_exception(
        self,
    ) -> None:
        payload = b"<x:xmpmeta/>"
        compressed = zlib.compress(payload)
        encrypted = bytes(b ^ 0x5A for b in compressed)

        def _xor_decipher(
            objid: int,
            genno: int,
            data: bytes,
            attrs: dict[str, Any] | None = None,
        ) -> bytes:
            self.assertEqual((objid, genno), (7, 0))
            return bytes(b ^ 0x5A for b in data)

        stream = PDFStream({}, encrypted, decipher=_xor_decipher)
        stream.set_objid(7, 0)
        stream.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertEqual(rm_seams_metadata._bounded_stream_bytes(stream), payload)

        def _failing_decipher(
            objid: int,
            genno: int,
            data: bytes,
            attrs: dict[str, Any] | None = None,
        ) -> bytes:
            raise PSException("bad encryption key")

        broken = PDFStream({}, encrypted, decipher=_failing_decipher)
        broken.set_objid(7, 0)
        broken.get_filters = mock.Mock(return_value=[(PSLiteral("FlateDecode"), {})])  # type: ignore[method-assign]
        self.assertIsNone(rm_seams_metadata._bounded_stream_bytes(broken))

    def test_strip_docx_app_matches_by_partname_fallback(self) -> None:
        app_blob = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            b"<Application>Word</Application>"
            b"</Properties>"
        )
        part = mock.Mock(partname="/docProps/app.xml", blob=app_blob)
        rel = mock.Mock(
            is_external=False,
            reltype="http://example.com/custom-reltype",
            target_part=part,
        )
        fake_doc = mock.Mock()
        fake_doc.part.package.rels = {"rApp": rel}
        fake_doc.part.package.iter_parts.return_value = []
        stripped: set[str] = set()
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)
        self.assertEqual(stripped, {"Application"})

    def test_docx_external_relationships_are_skipped_safely(self) -> None:
        ext_rel = mock.Mock(is_external=True, reltype="http://example.com/ext")
        type(ext_rel).target_part = mock.PropertyMock(
            side_effect=ValueError("external rel has no target_part")
        )
        fake_doc = mock.Mock()
        fake_doc.part.package.rels = {"rExt": ext_rel}
        fake_doc.part.package.iter_parts.return_value = []

        self.assertIsNone(
            rm_seams_metadata._find_package_part(
                fake_doc, "http://example.com/ext", "/docProps/app.xml"
            )
        )
        stripped: set[str] = set()
        rm_strip_metadata._strip_docx_app(fake_doc, stripped)
        rm_strip_metadata._strip_docx_custom(fake_doc, stripped)
        self.assertEqual(stripped, set())

    def test_custom_entries_extracts_nested_vt_vector_and_array(self) -> None:
        blob = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"'
            b' xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            b'<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Tags">'
            b'<vt:vector size="2" baseType="lpstr">'
            b"<vt:lpstr>alpha</vt:lpstr><vt:lpstr>beta</vt:lpstr>"
            b"</vt:vector></property></Properties>"
        )
        self.assertEqual(
            rm_metadata_xml.custom_entries(blob),
            [{"name": "Tags", "value": "alpha; beta"}],
        )

    def test_strip_docx_custom_reports_unreadable_custom_xml(self) -> None:
        bad_part = mock.Mock(partname="/docProps/custom.xml", blob=b"<broken")
        rel = mock.Mock(
            is_external=False,
            reltype=rm_strip_metadata._CUSTOM_PROPERTIES_RELTYPE,
            target_part=bad_part,
        )
        fake_doc = mock.Mock()
        fake_doc.part.package.rels = {"rCustom": rel}
        fake_doc.part.package.iter_parts.return_value = []
        stripped: set[str] = set()
        rm_strip_metadata._strip_docx_custom(fake_doc, stripped)
        self.assertEqual(stripped, {"custom.xml (unreadable)"})
        self.assertEqual(fake_doc.part.package.rels, {})


class TestRoleLinesAndTerminalAndMarkdown(unittest.TestCase):
    """Medium #5/#10 and Low #16 regressions."""

    def test_max_year_requires_date_separator_before_present_tokens(self) -> None:
        self.assertEqual(rm_role_lines.max_year("Engineer | 2022 - Present"), 9999)
        self.assertEqual(rm_role_lines.max_year("Engineer | 2022–Current"), 9999)
        self.assertEqual(rm_role_lines.max_year("Engineer | 2022—Now"), 9999)
        self.assertEqual(rm_role_lines.max_year("Engineer | 2022 to present"), 9999)
        self.assertEqual(rm_role_lines.max_year("2022 Present quarterly reports"), 2022)
        self.assertEqual(rm_role_lines.max_year("2021 Current address"), 2021)
        self.assertEqual(rm_role_lines.max_year("2020 now retired"), 2020)

    def test_sanitize_terminal_text_strips_dcs_osc_and_c1_sequences(self) -> None:
        cases = (
            ("A\x1bP1$r0m\x1b\\B", "AB"),
            ("A\x1bXsos\x9cB", "AB"),
            ("A\x1b^pm\x1b\\B", "AB"),
            ("A\x1b_apc\x1b\\B", "AB"),
            ("A\x1b]0;title\x07B", "AB"),
            ("A\x1b]0;unterminated", "A"),
            ("A\x9b31mB\x9b0mC", "ABC"),
            ("A\x9d0;c1osc\x07B", "AB"),
            ("A\x9d0;title\x1b\\B", "AB"),
            ("A\x9d0;unterminated", "A"),
            ("A\x90dcs\x9cB", "AB"),
            ("A\x90dcs\x1b\\B", "AB"),
            ("A\x98sos\x9cB", "AB"),
            ("A\x9epm\x9cB", "AB"),
            ("A\x9fapc", "A"),
            ("A\x1b]trailing", "A"),
        )
        for raw, expected in cases:
            self.assertEqual(
                rm_report_ats_checks.sanitize_terminal_text(raw),
                expected,
                msg=repr(raw),
            )

    def test_unterminated_string_escapes_do_not_erase_later_lines_or_sections(
        self,
    ) -> None:
        for seq in ("\x1bP", "\x1b_", "\x90"):
            finding = AtsFinding(
                "unrecognized_headings",
                Severity.WARN,
                f"Heading {seq}unterminated",
                "Rename heading",
                Outcome.VIOLATED,
            )
            report = AtsReport(
                findings=(finding,),
                parsability=Parsability(1.0, {}),
                typography=Typography(False, None),
                extracted_text=f"Line1 {seq}cut\nLine2 intact",
                hidden_text=(),
                links=(),
                source_format="text",
            )
            rendered = rm_report_ats.render_text(report)
            self.assertIn("PARSABILITY", rendered, msg=repr(seq))
            self.assertIn("Line2 intact", rendered, msg=repr(seq))

            before = AtsReport(
                findings=(),
                parsability=Parsability(1.0, {}),
                typography=Typography(False, None),
                extracted_text="EXPERIENCE\nClean line",
                hidden_text=(),
                links=(),
                source_format="text",
            )
            after = AtsReport(
                findings=(finding,),
                parsability=Parsability(1.0, {}),
                typography=Typography(False, None),
                extracted_text=f"EXPERIENCE\nDirty {seq}unterminated\nSKILLS\nPython",
                hidden_text=(),
                links=(),
                source_format="text",
            )
            diff_text = rm_report_diff.render_diff_text(
                rm_diff.compare_ats(before, after)
            )
            self.assertIn("EXTRACTED TEXT BY SECTION", diff_text, msg=repr(seq))
            self.assertIn("diff:", diff_text, msg=repr(seq))

    def test_overlay_narrow_edges_respects_violated_findings(self) -> None:
        page: rm_seams.PdfPage = {
            "width": 612.0,
            "height": 792.0,
            "chars": [
                {
                    "text": "X",
                    "x0": 10.0,
                    "y0": 10.0,
                    "x1": 602.0,
                    "y1": 782.0,
                    "cap_y1": 782.0,
                    "size": 11.0,
                    "font": "Helvetica",
                    "fill": (0.0, 0.0, 0.0),
                }
            ],
            "fills": [],
            "images": 0,
            "paths": 0,
            "links": [],
        }
        only_left = AtsFinding(
            "narrow_margin_left",
            Severity.WARN,
            "Left margin narrow",
            "Widen margin",
            Outcome.VIOLATED,
        )
        overlay = rm_overlay.build_page1_overlay(
            [page], findings=(only_left,), min_margin_in=1.0
        )
        assert overlay is not None
        self.assertEqual(overlay.narrow_edges, ("left",))

    def test_checks_text_aligns_columns_after_sanitizing_ansi(self) -> None:
        finding = AtsFinding(
            "unrecognized_headings",
            Severity.WARN,
            "Heading \x1b[31mBOOM\x1b[0m found",
            "Rename heading",
            Outcome.VIOLATED,
        )
        lines = rm_report_ats_checks.checks_text([finding])
        grid_lines = [line for line in lines if line.startswith("  ")]
        self.assertEqual(len({len(line) for line in grid_lines}), 1)

    def test_render_markdown_uses_dynamic_backtick_fence(self) -> None:
        report = AtsReport(
            findings=(),
            parsability=Parsability(1.0, {}),
            typography=Typography(False, None),
            extracted_text="Code example:\n```python\nprint('hi')\n```",
            hidden_text=(),
            links=(),
            source_format="text",
        )
        md = rm_report_ats.render_markdown(report)
        self.assertIn("\n````\n", md)
        self.assertTrue(md.split("## Extracted Text\n\n")[1].startswith("````\n"))


class TestConfigCliIngestLimitsAndMisc(unittest.TestCase):
    """Medium #11/#13, Low #14/#17/#18, and font descent nit regressions."""

    def test_config_resolve_catches_unicode_decode_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_cfg = Path(tmp) / "resumexray.toml"
            bad_cfg.write_bytes(b"\xff\xfeinvalid")
            with self.assertRaises(rm_config.ConfigError):
                rm_config.resolve({}, bad_cfg)

    def test_data_file_label_reports_invalid_for_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_dir = Path(tmp) / "traps.json"
            fake_dir.mkdir()
            with mock.patch.object(rm_paths, "data_file", return_value=fake_dir):
                self.assertEqual(
                    rm_cli._data_file_label("traps.json", False), "invalid"
                )

    def test_guard_zip_rejects_excessive_entry_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "many.docx"
            with zipfile.ZipFile(zpath, "w") as zf:
                for i in range(5):
                    zf.writestr(f"f{i}.txt", b"x")
            with (
                mock.patch.object(rm_ingest, "MAX_ZIP_ENTRIES", 3),
                self.assertRaisesRegex(rm_ingest.IngestError, "entries"),
            ):
                rm_ingest.guard_zip(zpath)

    def test_read_text_enforces_max_text_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "big.txt"
            tpath.write_bytes(b"a\r\nb\rc")
            self.assertEqual(rm_seams.read_text(tpath), "a\nb\nc")
            with (
                mock.patch.object(rm_seams, "MAX_TEXT_BYTES", 3),
                self.assertRaisesRegex(ValueError, "exceeds"),
            ):
                rm_seams.read_text(tpath)

    def test_validate_practice_options_rejects_warn_gt_fail(self) -> None:
        rm_ats_loaders._validate_practice_options(
            {"file_size": {"warn_mb": 2.0, "fail_mb": 2.0}}
        )
        with self.assertRaisesRegex(ValueError, "must not exceed"):
            rm_ats_loaders._validate_practice_options(
                {"file_size": {"warn_mb": 6.0, "fail_mb": 5.0}}
            )

    def test_user_settings_to_effective_config_validates_flags(self) -> None:
        settings = rm_settings.UserSettings.defaults()
        with self.assertRaises(rm_config.ConfigError):
            settings.to_effective_config(flags={"format": "xml"})
        with self.assertRaises(rm_config.ConfigError):
            settings.to_effective_config(flags={"min_font_size": -1.0})

    def test_filename_hygiene_flags_windows_and_shell_special_chars(self) -> None:
        for ch in '?*"<>|:':
            issues = rm_file_checks._filename_issues(f"Alex{ch}Rivera.pdf")
            self.assertTrue(
                any("special characters" in issue for issue in issues),
                msg=f"expected special char flag for {ch!r}",
            )

    def test_font_vertical_metrics_rejects_nonfinite_descent(self) -> None:
        fake_font = mock.Mock()
        fake_font.descriptor = {"CapHeight": 700}
        fake_font.get_descent.return_value = float("nan")
        fake_font.vscale = 0.001
        self.assertIsNone(rm_seams_fonts.font_vertical_metrics(fake_font))


if __name__ == "__main__":
    unittest.main()
