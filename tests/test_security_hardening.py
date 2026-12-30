"""Security regression tests for ReDoS, DOCX DTD/size guards, non-regular files, and cyclic PDF refs."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from pdfminer.pdftypes import PDFObjRef

from src import rm_ingest, rm_ingest_format, rm_pdf_limits, rm_text_shapes


class _FakeCyclicDoc:
    """Minimal PDFDocument stand-in whose xref table holds a cyclic indirect reference."""

    def __init__(self, objects: dict[int, object]) -> None:
        self._objects = objects

    def getobj(self, objid: int) -> object:
        return self._objects[objid]


class SecurityHardeningTests(unittest.TestCase):
    """Pin defenses against ReDoS, DOCX DTD/size abuse, FIFO hangs, and cyclic PDF refs."""

    def test_email_regex_is_linear_on_long_non_email_run(self) -> None:
        # 25,000 word chars without '@' takes >2s under the unanchored regex,
        # and <5ms once bounded with a negative lookbehind.
        payload = "a" * 25_000
        started = time.monotonic()
        self.assertFalse(rm_text_shapes.has_email(payload))
        self.assertEqual(rm_text_shapes.email_spans(payload), [])
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)

    def test_guard_zip_rejects_doctype_and_entity_in_docx_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "xxe.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr(
                    "word/document.xml",
                    '<?xml version="1.0"?>'
                    '<!DOCTYPE foo [<!ENTITY x "y">]>'
                    "<w:document/>",
                )
            with self.assertRaises(rm_ingest.IngestError) as ctx:
                rm_ingest.guard_zip(docx_path)
            self.assertIn("DOCTYPE", str(ctx.exception))

    def test_guard_zip_ignores_non_dtd_malformed_xml_in_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "broken.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr("word/document.xml", "<w:document><unclosed>")
            # Malformed XML without a DOCTYPE/ENTITY is left for python-docx to reject.
            rm_ingest.guard_zip(docx_path)

    def test_guard_zip_rejects_oversized_compressed_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "huge.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr("word/document.xml", "<w:document/>")
            with (
                patch.object(rm_ingest, "MAX_DOCX_BYTES", 10),
                self.assertRaises(rm_ingest.IngestError) as ctx,
            ):
                rm_ingest.guard_zip(docx_path)
            self.assertIn("cap", str(ctx.exception))

    def test_non_regular_files_do_not_block_and_are_rejected(self) -> None:
        if not hasattr(os, "mkfifo"):  # pragma: no cover - POSIX only
            self.skipTest("mkfifo not available on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            fifo_path = Path(tmp) / "resume.pdf"
            os.mkfifo(fifo_path)
            # detect_format falls back to extension without blocking on a FIFO.
            self.assertEqual(rm_ingest_format.detect_format(fifo_path), "pdf")
            # guard_zip and guard_pdf_size both refuse non-regular files immediately.
            with self.assertRaises(rm_ingest.IngestError):
                rm_ingest.guard_zip(fifo_path)
            with self.assertRaises(OSError):
                rm_pdf_limits.guard_pdf_size(fifo_path, rm_pdf_limits.DEFAULT_LIMITS)

    def test_safe_resolve1_breaks_cyclic_pdf_obj_ref(self) -> None:
        objects: dict[int, object] = {}
        doc = _FakeCyclicDoc(objects)
        ref_a = PDFObjRef(doc, 1)  # type: ignore[arg-type]
        ref_b = PDFObjRef(doc, 2)  # type: ignore[arg-type]
        objects[1] = ref_b
        objects[2] = ref_a
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_pdf_limits.safe_resolve1(ref_a)

    def test_safe_resolve1_resolves_acyclic_chain_and_plain_value(self) -> None:
        objects: dict[int, object] = {}
        doc = _FakeCyclicDoc(objects)
        ref_inner = PDFObjRef(doc, 2)  # type: ignore[arg-type]
        ref_outer = PDFObjRef(doc, 1)  # type: ignore[arg-type]
        objects[1] = ref_inner
        objects[2] = 42
        self.assertEqual(rm_pdf_limits.safe_resolve1(ref_outer), 42)
        self.assertEqual(rm_pdf_limits.safe_resolve1("plain"), "plain")

    def test_safe_resolve1_enforces_max_hops_cap(self) -> None:
        objects: dict[int, object] = {}
        doc = _FakeCyclicDoc(objects)
        for idx in range(1, 70):
            objects[idx] = PDFObjRef(doc, idx + 1)  # type: ignore[arg-type]
        objects[70] = "end"
        with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
            rm_pdf_limits.safe_resolve1(PDFObjRef(doc, 1))  # type: ignore[arg-type]

    def test_open_guarded_pdf_enforces_size_and_regular_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "sample.pdf"
            pdf_path.write_bytes(b"%PDF-1.4\n1234567890")
            tiny = rm_pdf_limits.PdfLimits(max_bytes=5, max_pages=5, timeout_s=5.0)
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_pdf_limits.open_guarded_pdf(pdf_path, tiny)
            with rm_pdf_limits.open_guarded_pdf(
                pdf_path, rm_pdf_limits.DEFAULT_LIMITS
            ) as stream:
                self.assertTrue(stream.read().startswith(b"%PDF-1.4"))
            with (
                patch(
                    "src.rm_ingest_format.os.fstat",
                    return_value=os.stat(tmp),
                ),
                self.assertRaises(OSError),
            ):
                rm_pdf_limits.open_guarded_pdf(pdf_path, rm_pdf_limits.DEFAULT_LIMITS)

    def test_open_guarded_zip_returns_rewound_stream_and_rejects_non_regular(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "ok.docx"
            with zipfile.ZipFile(docx_path, "w") as archive:
                archive.writestr("word/document.xml", "<w:document/>")
            with rm_ingest.open_guarded_zip(docx_path) as stream:
                self.assertEqual(stream.tell(), 0)
                self.assertTrue(stream.read(2) == b"PK")
            with (
                patch(
                    "src.rm_ingest_format.os.fstat",
                    return_value=os.stat(tmp),
                ),
                self.assertRaises(rm_ingest.IngestError),
            ):
                rm_ingest.open_guarded_zip(docx_path)

    def test_docx_vanish_case_insensitive_off_and_none(self) -> None:
        import docx
        from docx.oxml import parse_xml

        from src import rm_seams_metadata

        doc = docx.Document()
        p = doc.add_paragraph()
        for val, text in (
            ("FALSE", "visible-false"),
            ("Off", "visible-off"),
            ("NONE", "visible-none"),
            ("true", "hidden-true"),
        ):
            r = parse_xml(
                '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                f'<w:rPr><w:vanish w:val="{val}"/></w:rPr><w:t>{text}</w:t></w:r>'
            )
            p._p.append(r)
        active = list(rm_seams_metadata._iter_active_elements(doc.element.body))
        self.assertEqual(rm_seams_metadata._hidden_run_texts(active), ["hidden-true"])

    def test_docx_text_boxes_deduplicates_alternate_content_outside_paragraph(
        self,
    ) -> None:
        from docx.oxml import parse_xml

        from src import rm_seams_docx

        body = parse_xml(
            '<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            "<mc:AlternateContent>"
            '<mc:Choice Requires="wps"><w:p><w:r><w:drawing>'
            "<w:txbxContent><w:p><w:r><w:t>ChoiceBox</w:t></w:r></w:p></w:txbxContent>"
            "</w:drawing></w:r></w:p></mc:Choice>"
            "<mc:Fallback><w:p><w:r><w:pict>"
            "<w:txbxContent><w:p><w:r><w:t>FallbackBox</w:t></w:r></w:p></w:txbxContent>"
            "</w:pict></w:r></w:p></mc:Fallback>"
            "</mc:AlternateContent></w:body>"
        )
        boxes = rm_seams_docx._text_boxes(body)
        self.assertEqual(len(boxes), 1)
        self.assertIn("ChoiceBox", "".join(boxes[0].itertext()))

    def test_docx_table_and_text_caps(self) -> None:
        import docx

        from src import rm_seams_docx

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "table.docx"
            doc = docx.Document()
            tbl = doc.add_table(rows=3, cols=2)
            for row in tbl.rows:
                for cell in row.cells:
                    cell.text = "cell-text"
            doc.save(str(path))
            with (
                patch.object(rm_seams_docx, "MAX_DOCX_TABLE_ROWS", 1),
                self.assertRaisesRegex(ValueError, "table rows"),
            ):
                rm_seams_docx.read_docx(path)
            with (
                patch.object(rm_seams_docx, "MAX_DOCX_TABLE_CELLS", 2),
                self.assertRaisesRegex(ValueError, "table cells"),
            ):
                rm_seams_docx.read_docx(path)
            with (
                patch.object(rm_seams_docx, "MAX_DOCX_TEXT_CHARS", 5),
                self.assertRaisesRegex(ValueError, "extracted text"),
            ):
                rm_seams_docx.read_docx(path)

    def test_ansi_escape_regex_is_linear_on_unterminated_dcs(self) -> None:
        from src import rm_report_ats_checks

        for seq in ("\x1bP", "\x90"):
            payload = seq * 15_000
            started = time.monotonic()
            cleaned = rm_report_ats_checks.sanitize_terminal_text(payload)
            elapsed = time.monotonic() - started
            self.assertEqual(cleaned, "")
            self.assertLess(elapsed, 0.5)

    def test_markdown_sections_escape_and_flatten_untrusted_values(self) -> None:
        from src import rm_report_ats_sections
        from src.rm_model import (
            AtsFinding,
            AtsReport,
            DocumentMetadata,
            HiddenText,
            LinkFinding,
            MetadataField,
            MetadataSource,
            Outcome,
            Parsability,
            Severity,
            Typography,
        )

        report = AtsReport(
            findings=(),
            parsability=Parsability(1.0, {}),
            typography=Typography(applicable=True, min_body_pt=11.0),
            extracted_text="",
            hidden_text=(
                HiddenText(
                    text="secret\n## Injected",
                    fill_color=(1.0, 1.0, 1.0),
                    section=None,
                    char_count=17,
                    page=1,
                    size_pt=10.0,
                    techniques=("background_fill",),
                    detail="white on white",
                ),
            ),
            links=(
                LinkFinding(
                    "example.com\n[evil](https://x)",
                    "https://example.com\n## Heading",
                    True,
                    True,
                ),
            ),
            source_format="pdf",
            hidden_text_applicable=True,
            links_applicable=True,
            metadata_findings=(
                AtsFinding(
                    "document_metadata",
                    Severity.INFO,
                    "meta",
                    "",
                    Outcome.VIOLATED,
                ),
            ),
            document_metadata=DocumentMetadata(
                fields=(
                    MetadataField(
                        MetadataSource.INFO,
                        "Author",
                        "Jane\n## Fake Heading [link](https://evil.example)",
                    ),
                ),
                residue=None,
            ),
        )
        ht_md = "\n".join(rm_report_ats_sections.hidden_text_markdown(report))
        self.assertNotIn("\n## Injected", ht_md)
        lk_md = "\n".join(rm_report_ats_sections.links_markdown(report))
        self.assertNotIn("\n## Heading", lk_md)
        self.assertNotIn("[evil](", lk_md)
        meta_md = "\n".join(rm_report_ats_sections.metadata_markdown(report))
        self.assertNotIn("\n## Fake Heading", meta_md)
        self.assertNotIn("[link](", meta_md)

    def test_load_user_settings_catches_recursion_error(self) -> None:
        from src import rm_settings

        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp) / "settings.json"
            nested.write_text("[" * 2000 + "]" * 2000, encoding="utf-8", newline="\n")
            settings, warning = rm_settings.load_user_settings(nested)
            self.assertEqual(settings, rm_settings.UserSettings.defaults())
            self.assertIsNotNone(warning)

    def test_present_token_requires_preceding_year(self) -> None:
        from src import rm_role_lines

        self.assertEqual(
            rm_role_lines.max_year("2019 - 2021 | Migrated to current platform"), 2021
        )
        self.assertEqual(rm_role_lines.max_year("Jan 2022 - Present"), 9999)
        self.assertEqual(rm_role_lines.max_year("2022-03 to Current"), 9999)

    def test_discover_config_path_ignores_relative_xdg(self) -> None:
        from src import rm_config

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rel_cfg = root / "rel_xdg" / "resumexray" / "config.toml"
            rel_cfg.parent.mkdir(parents=True)
            rel_cfg.write_text('format = "json"\n', encoding="utf-8", newline="\n")
            found = rm_config.discover_config_path(
                None, root, {"XDG_CONFIG_HOME": "rel_xdg"}, root / "home"
            )
            self.assertIsNone(found)

    def test_gap_is_a_word_space_guards_nonpositive_font_size(self) -> None:
        from src import rm_geometry

        prev = {
            "text": "a",
            "size": 10.0,
            "x0": 0.0,
            "y0": 0.0,
            "x1": 5.0,
            "y1": 10.0,
            "fill": None,
            "font": "F1",
            "cap_y1": 10.0,
        }
        nxt = {
            "text": "b",
            "size": 0.0,
            "x0": 5.5,
            "y0": 0.0,
            "x1": 10.0,
            "y1": 10.0,
            "fill": None,
            "font": "F1",
            "cap_y1": 10.0,
        }
        self.assertFalse(rm_geometry._gap_is_a_word_space(prev, nxt))  # type: ignore[arg-type]

    def test_cli_selfcheck_exits_1_when_rule_basis_missing(self) -> None:
        import argparse
        import io
        from contextlib import redirect_stdout

        from src import rm_cli, rm_paths

        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(
                mode="selfcheck",
                input=None,
                before=None,
                after=None,
                output=None,
                format="json",
                config=None,
                min_font_size=None,
                min_margin_inches=None,
                strict=None,
            )
            real_data_file = rm_paths.data_file

            def _missing_basis(name: str) -> Path:
                if name == "rule_basis.json":
                    return Path(tmp) / "missing_rule_basis.json"
                return real_data_file(name)

            buf = io.StringIO()
            with (
                patch.object(rm_paths, "data_file", side_effect=_missing_basis),
                redirect_stdout(buf),
            ):
                code = rm_cli.dispatch(args)
            self.assertEqual(code, 1)

    def test_guarded_open_cli_and_docx_edge_branches(self) -> None:
        import argparse
        from docx.oxml import parse_xml

        from src import rm_ats_pipeline, rm_cli, rm_seams_docx, rm_strip_metadata

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # 1. guard_pdf_size + open_pdf_stream oversized data + regular_file_size
            pdf = tmp_path / "tiny.pdf"
            pdf.write_bytes(b"%PDF-1.4\n1234567890")
            tiny = rm_pdf_limits.PdfLimits(max_bytes=5, max_pages=5, timeout_s=5.0)
            rm_pdf_limits.guard_pdf_size(pdf, rm_pdf_limits.DEFAULT_LIMITS)
            self.assertEqual(
                rm_ingest_format.regular_file_size(pdf), pdf.stat().st_size
            )
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_pdf_limits.open_pdf_stream(pdf, tiny, data=b"123456")
            with (
                patch.object(rm_ats_pipeline, "DEFAULT_LIMITS", tiny),
                self.assertRaises(rm_pdf_limits.PdfLimitExceeded),
            ):
                rm_ats_pipeline.build_ats_report(pdf)

            # 2. guard_zip propagates non-EINVAL OSError (FileNotFoundError)
            with self.assertRaises(FileNotFoundError):
                rm_ingest.guard_zip(tmp_path / "missing.docx")

            # 3. rm_cli validate_overrides on non-empty overrides and symlink output refusal
            cfg_toml = tmp_path / "resumexray.toml"
            cfg_toml.write_text(
                "[checks.page_count]\nenabled = false\n",
                encoding="utf-8",
                newline="\n",
            )
            cli_args = argparse.Namespace(
                mode="check",
                input=None,
                before=None,
                after=None,
                output=None,
                format=None,
                config=cfg_toml,
                min_font_size=None,
                min_margin_inches=None,
                strict=None,
            )
            eff = rm_cli._resolve_effective_config(cli_args)
            self.assertIn("page_count", eff.check_overrides)
            out_link = tmp_path / "out.txt"
            with (
                patch.object(Path, "is_symlink", return_value=True),
                self.assertRaises(rm_cli.ConfigError),
            ):
                rm_cli._write_output("hello", out_link)

            # 4. _text_boxes empty AlternateContent and depth cap
            empty_alt = parse_xml(
                '<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                "<mc:AlternateContent/></w:body>"
            )
            self.assertEqual(rm_seams_docx._text_boxes(empty_alt), [])
            with patch.object(rm_seams_docx, "_MAX_XML_DEPTH", 0):
                self.assertEqual(rm_seams_docx._text_boxes(empty_alt), [])

            # 5. _safe_pypdf_resolve max_hops cap
            from pypdf.generic import IndirectObject

            class _Hop(IndirectObject):
                def __init__(self, idnum: int, nxt: object) -> None:
                    super().__init__(idnum, 0, None)  # type: ignore[arg-type]
                    self._nxt = nxt

                def get_object(self) -> object:  # type: ignore[override]
                    return self._nxt

            chain = _Hop(1, _Hop(2, _Hop(3, "end")))
            with self.assertRaises(rm_pdf_limits.PdfLimitExceeded):
                rm_strip_metadata._safe_pypdf_resolve(chain, max_hops=2)


if __name__ == "__main__":  # pragma: no cover - direct test entry point
    unittest.main()
