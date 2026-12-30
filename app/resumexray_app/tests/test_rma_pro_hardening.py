"""Regression tests for Pro backend review hardening in the desktop app."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import docx
from docx.opc.exceptions import OpcError
from docx.oxml import parse_xml
from docx.oxml.parser import etree

_APP_ROOT = Path(__file__).resolve().parents[1]
_PROJECT = _APP_ROOT.parents[1]
for _p in (str(_APP_ROOT), str(_APP_ROOT / "src"), str(_PROJECT)):
    if _p not in sys.path:  # pragma: no cover - idempotent path setup
        sys.path.insert(0, _p)

import rma_docx_xml  # noqa: E402 - sibling src/ inserted above
import rma_preview  # noqa: E402 - sibling src/ inserted above
import rma_staging  # noqa: E402 - sibling src/ inserted above
from src import rm_model  # noqa: E402 - project root inserted above

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


class TestPreviewAndXmlHardening(unittest.TestCase):
    """FIFO guard, corrupt DOCX catching, XML edge cases, and overlap tokenizer."""

    def test_preview_text_rejects_fifo_and_non_regular_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            regular = tmp_dir / "note.txt"
            regular.write_bytes(b"hello")
            fake_st = os.stat_result((stat.S_IFIFO | 0o600, 0, 0, 1, 0, 0, 0, 0, 0, 0))
            with mock.patch.object(os, "fstat", return_value=fake_st):
                payload = rma_preview.build_document_preview(regular, "text")
            self.assertEqual(payload["kind"], "unavailable")

            if hasattr(os, "mkfifo"):
                fifo = tmp_dir / "pipe.txt"
                os.mkfifo(fifo)
                self.assertEqual(
                    rma_preview.build_document_preview(fifo, "text")["kind"],
                    "unavailable",
                )

    def test_preview_docx_catches_corrupt_exceptions_and_returns_unavailable(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "broken.docx"
            docx.Document().save(str(sample))
            for exc in (
                OpcError("bad opc"),
                etree.XMLSyntaxError("bad xml", None, 1, 1),
                KeyError("missing part"),
                RecursionError("too deep"),
            ):
                with mock.patch.object(rma_preview, "_preview_docx", side_effect=exc):
                    payload = rma_preview.build_document_preview(sample, "docx")
                self.assertEqual(payload["kind"], "unavailable")

    def test_docx_preview_unwraps_sdt_and_preserves_columns_on_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sdt_cols.docx"
            doc = docx.Document()
            body = doc.element.body
            # Empty SDT (no w:sdtContent), table after truncation, and a second
            # paragraph without sectPr followed by one ending a 2-column section.
            body.insert(0, parse_xml(f'<w:sdt xmlns:w="{_W_NS}"/>'))
            body.insert(
                1,
                parse_xml(
                    f'<w:sdt xmlns:w="{_W_NS}"><w:sdtContent>'
                    "<w:p><w:r><w:t>Inside SDT</w:t></w:r></w:p>"
                    "</w:sdtContent></w:sdt>"
                ),
            )
            body.insert(
                2,
                parse_xml(
                    f'<w:tbl xmlns:w="{_W_NS}"><w:tr><w:tc>'
                    "<w:p><w:r><w:t>Cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
                ),
            )
            body.insert(
                3,
                parse_xml(f'<w:p xmlns:w="{_W_NS}"><w:r><w:t>Mid</w:t></w:r></w:p>'),
            )
            body.insert(
                4,
                parse_xml(
                    f'<w:p xmlns:w="{_W_NS}"><w:pPr>'
                    '<w:sectPr><w:cols w:num="2"/></w:sectPr>'
                    "</w:pPr><w:r><w:t>Truncated block</w:t></w:r></w:p>"
                ),
            )
            doc.save(str(path))
            with mock.patch.object(rma_preview, "MAX_DOCX_BLOCKS", 1):
                payload = rma_preview.build_document_preview(path, "docx")
            self.assertEqual(payload["kind"], "docx")
            self.assertTrue(payload["truncated"])
            blocks = payload["blocks"]
            assert isinstance(blocks, list)
            self.assertEqual(len(blocks), 1)
            self.assertEqual(blocks[0]["columns"], 2)
            self.assertEqual(blocks[0]["runs"][0]["text"], "Inside SDT")

    def test_xml_ascii_digits_mc_fallback_headers_and_depth_caps(self) -> None:
        # Unicode superscript '²' must not crash int() in extract_run_style or apply_section_columns.
        run_el = parse_xml(
            f'<w:r xmlns:w="{_W_NS}"><w:rPr><w:sz w:val="\u00b2"/></w:rPr></w:r>'
        )
        self.assertEqual(rma_docx_xml.extract_run_style(run_el), {})

        sect_el = parse_xml(
            f'<w:sectPr xmlns:w="{_W_NS}"><w:cols w:num="\u00b2"/></w:sectPr>'
        )
        blocks: list[dict[str, object]] = [{"type": "paragraph"}]
        rma_docx_xml.apply_section_columns(blocks, sect_el)
        self.assertNotIn("columns", blocks[0])

        # AlternateContent inside w:ins skips mc:Fallback when mc:Choice is present.
        ins_el = parse_xml(
            f'<w:ins xmlns:w="{_W_NS}" xmlns:mc="{_MC_NS}">'
            "<mc:AlternateContent>"
            "<mc:Choice><w:r><w:t>Chosen</w:t></w:r></mc:Choice>"
            "<mc:Fallback><w:r><w:t>Duplicate</w:t></w:r></mc:Fallback>"
            "</mc:AlternateContent></w:ins>"
        )
        self.assertEqual(rma_docx_xml.collect_text(ins_el), "Chosen")

        # Fallback-only AlternateContent in _find_txbx_contents and collect_text.
        fb_only = parse_xml(
            f'<w:p xmlns:w="{_W_NS}" xmlns:mc="{_MC_NS}">'
            "<mc:AlternateContent><mc:Fallback>"
            "<w:txbxContent><w:p><w:r><w:t>FallbackBox</w:t></w:r></w:p></w:txbxContent>"
            "</mc:Fallback></mc:AlternateContent></w:p>"
        )
        self.assertEqual(len(rma_docx_xml._find_txbx_contents(fb_only)), 1)
        self.assertEqual(rma_docx_xml.collect_text(fb_only), "FallbackBox")

        # Empty AlternateContent (no Choice/Fallback) and Choice-only AlternateContent.
        empty_alt = parse_xml(
            f'<w:p xmlns:w="{_W_NS}" xmlns:mc="{_MC_NS}"><mc:AlternateContent/></w:p>'
        )
        choice_only = parse_xml(
            f'<w:p xmlns:w="{_W_NS}" xmlns:mc="{_MC_NS}">'
            "<mc:AlternateContent><mc:Choice><w:r><w:t>C</w:t></w:r></mc:Choice>"
            "</mc:AlternateContent></w:p>"
        )
        self.assertEqual(rma_docx_xml.collect_text(empty_alt), "")
        self.assertEqual(rma_docx_xml._find_txbx_contents(empty_alt), [])
        self.assertEqual(rma_docx_xml._find_txbx_contents(choice_only), [])

        # Headers/footers include first_page, even_page, empty paras, and tables.
        doc = docx.Document()
        doc.settings.odd_and_even_pages_header_footer = True
        sec = doc.sections[0]
        sec.different_first_page_header_footer = True
        sec.header.is_linked_to_previous = False
        sec.header.paragraphs[0].text = "Main Header"
        sec.header.add_paragraph("")
        tbl = sec.header.add_table(rows=1, cols=2, width=docx.shared.Inches(4))
        tbl.cell(0, 0).text = "Left"
        tbl.cell(0, 1).text = "Right"
        sec.first_page_header.is_linked_to_previous = False
        sec.first_page_header.paragraphs[0].text = "First Header"
        sec.even_page_header.is_linked_to_previous = False
        sec.even_page_header.paragraphs[0].text = "Even Header"
        sec.first_page_footer.is_linked_to_previous = False
        sec.first_page_footer.paragraphs[0].text = "First Footer"
        sec.even_page_footer.is_linked_to_previous = False
        sec.even_page_footer.paragraphs[0].text = "Even Footer"
        headers, footers = rma_docx_xml.extract_headers_footers(doc)
        self.assertTrue(any("Left | Right" in h for h in headers))
        self.assertIn("First Header", headers)
        self.assertIn("Even Header", headers)
        self.assertIn("First Footer", footers)
        self.assertIn("Even Footer", footers)

        # Depth caps on iterative walkers (including nested AlternateContent and runs).
        plain_p = parse_xml(f'<w:p xmlns:w="{_W_NS}"><w:r><w:t>x</w:t></w:r></w:p>')
        with mock.patch.object(rma_docx_xml, "_MAX_XML_DEPTH", 0):
            list(rma_docx_xml.iter_body_blocks(doc.element.body))
            rma_docx_xml.collect_text(ins_el)
            rma_docx_xml.collect_text(
                parse_xml(f'<mc:AlternateContent xmlns:mc="{_MC_NS}"/>')
            )
            rma_docx_xml._collect_run_text_without_txbx(run_el)
            rma_docx_xml._find_txbx_contents(fb_only)
            rma_docx_xml.paragraph_page_breaks(plain_p)

    def test_text_overlap_preserves_unicode_and_cpp_csharp_and_null_overlays(
        self,
    ) -> None:
        self.assertEqual(
            rma_preview.text_overlap_ratio(
                "C++ C# résumé 日本語", "c++ c# résumé 日本語"
            ),
            1.0,
        )
        self.assertLess(
            rma_preview.text_overlap_ratio("C++ developer", "C# developer"),
            1.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.txt"
            p.write_bytes(b"hello")
            report = rm_model.AtsReport(
                findings=(),
                parsability=rm_model.Parsability(None, {}),
                typography=rm_model.Typography(applicable=False, min_body_pt=None),
                extracted_text="hello",
                hidden_text=(),
                links=(),
                source_format="text",
                page1_overlay=None,
                page_overlays=(None,),
            )
            fields = rma_preview.build_compare_preview_fields(p, report, p, report)
            self.assertEqual(fields["before_overlays"], [None])
            self.assertEqual(fields["after_overlays"], [None])


class TestStagingHardening(unittest.TestCase):
    """Read-only stale staging sweep and POSIX fd-based hardening."""

    def test_sweep_stale_staging_skips_missing_unsafe_and_iterdir_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            with mock.patch.object(
                rma_staging, "fixed_staging_root", return_value=missing
            ):
                rma_staging.sweep_stale_staging()
            self.assertFalse(missing.exists())

            existing = Path(tmp) / "stage"
            existing.mkdir(mode=0o700)
            with (
                mock.patch.object(
                    rma_staging, "fixed_staging_root", return_value=existing
                ),
                mock.patch.object(Path, "iterdir", side_effect=OSError("perm denied")),
            ):
                rma_staging.sweep_stale_staging()

    def test_verify_and_harden_handles_open_and_fchmod_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir(mode=0o700)
            if sys.platform != "win32":
                with mock.patch.object(os, "open", side_effect=OSError("no")):
                    self.assertFalse(rma_staging._verify_and_harden_staging_dir(root))
                with mock.patch.object(os, "fchmod", side_effect=OSError("ro")):
                    self.assertFalse(rma_staging._verify_and_harden_staging_dir(root))

    def test_is_safe_staging_dir_rejects_windows_junction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir(mode=0o700)
            with mock.patch.object(os.path, "isjunction", return_value=True):
                self.assertFalse(rma_staging.is_safe_staging_dir(root))

    def test_sweep_stale_staging_skips_junction_and_unlinks_stale_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir(mode=0o700)
            stale_file = root / "stale.txt"
            stale_file.write_text("old", encoding="utf-8", newline="\n")
            stale_dir = root / "stale_dir"
            stale_dir.mkdir()
            junc_dir = root / "junc_dir"
            junc_dir.mkdir()
            old_ts = 1000.0
            for p in (stale_file, stale_dir, junc_dir):
                os.utime(p, (old_ts, old_ts))

            real_isjunction = os.path.isjunction

            def _fake_isjunction(p: object) -> bool:
                return Path(str(p)) == junc_dir or real_isjunction(str(p))

            with (
                mock.patch.object(rma_staging, "fixed_staging_root", return_value=root),
                mock.patch.object(os.path, "isjunction", side_effect=_fake_isjunction),
            ):
                rma_staging.sweep_stale_staging(max_age_seconds=60.0)
            self.assertFalse(stale_file.exists())
            self.assertFalse(stale_dir.exists())
            self.assertTrue(junc_dir.exists())

            # Unlink OSError is swallowed cleanly.
            locked_file = root / "locked.txt"
            locked_file.write_text("old", encoding="utf-8", newline="\n")
            os.utime(locked_file, (old_ts, old_ts))
            with (
                mock.patch.object(rma_staging, "fixed_staging_root", return_value=root),
                mock.patch.object(Path, "unlink", side_effect=OSError("locked")),
            ):
                rma_staging.sweep_stale_staging(max_age_seconds=60.0)
            self.assertTrue(locked_file.exists())

            # Unsafe fixed_staging_root falls back to mkdtemp.
            with (
                mock.patch.object(rma_staging, "fixed_staging_root", return_value=root),
                mock.patch.object(
                    rma_staging, "_verify_and_harden_staging_dir", return_value=False
                ),
            ):
                fallback = rma_staging.staging_root()
            self.assertNotEqual(fallback, root)
            self.assertTrue(fallback.is_dir())
            fallback.rmdir()

    def test_staging_root_skips_mkdir_on_broken_junction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken_junc = Path(tmp) / "broken_stage"
            with (
                mock.patch.object(
                    rma_staging, "fixed_staging_root", return_value=broken_junc
                ),
                mock.patch.object(os.path, "isjunction", return_value=True),
                mock.patch.object(Path, "mkdir") as mock_mkdir,
            ):
                fallback = rma_staging.staging_root()
            mock_mkdir.assert_not_called()
            self.assertNotEqual(fallback, broken_junc)
            self.assertTrue(fallback.is_dir())
            fallback.rmdir()

    def test_handle_export_rejects_junction_output_path(self) -> None:
        import rma_actions

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "junc_out.md"
            settings_path = Path(tmp) / "settings.json"
            with (
                mock.patch.object(os.path, "isjunction", return_value=True),
                self.assertRaisesRegex(rma_actions.BadRequest, "symbolic link"),
            ):
                rma_actions._handle_export(
                    {"mode": "check", "format": "markdown", "output": str(out_path)},
                    settings_path,
                )

    def test_sanitize_suggested_name_strips_windows_invalid_and_reserved(self) -> None:
        self.assertEqual(
            rma_staging.sanitize_suggested_name('bad<>:"|?*name', ".pdf"),
            "badname_clean.pdf",
        )
        self.assertEqual(
            rma_staging.sanitize_suggested_name("CON", ".pdf"),
            "resume_clean.pdf",
        )
        self.assertEqual(
            rma_staging.sanitize_suggested_name("nul.txt", ".pdf"),
            "resume_clean.pdf",
        )

    def test_bridge_rejects_nan_and_infinity_in_request_and_reply(self) -> None:
        import io
        import json
        from contextlib import redirect_stdout

        import resumexray_app

        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "req.json"
            req.write_text('{"min_font_size": NaN}', encoding="utf-8", newline="\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = resumexray_app.main(
                    ["--action", "selfcheck", "--request", str(req)]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["code"], "bad_request")

            req_ok = Path(tmp) / "ok.json"
            req_ok.write_text("{}", encoding="utf-8", newline="\n")
            buf2 = io.StringIO()
            with (
                mock.patch.object(
                    resumexray_app.rma_actions,
                    "dispatch_action",
                    return_value={"schema": 1, "ok": True, "data": {"x": float("nan")}},
                ),
                redirect_stdout(buf2),
            ):
                rc2 = resumexray_app.main(
                    ["--action", "selfcheck", "--request", str(req_ok)]
                )
            self.assertEqual(rc2, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertFalse(payload2["ok"])
            self.assertEqual(payload2["code"], "internal_error")

    def test_default_settings_path_ignores_relative_xdg(self) -> None:
        import rma_actions

        with (
            mock.patch.dict(
                os.environ, {"XDG_CONFIG_HOME": "relative/xdg"}, clear=True
            ),
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "home", return_value=Path("/fake-home")),
        ):
            path = rma_actions.default_settings_path()
            self.assertEqual(path, Path("/fake-home/.config/resumexray/settings.json"))

    def test_extract_table_rows_enforces_row_col_and_char_caps(self) -> None:
        doc = docx.Document()
        tbl = doc.add_table(rows=4, cols=4)
        for r_idx, row in enumerate(tbl.rows):
            for c_idx, cell in enumerate(row.cells):
                cell.text = f"r{r_idx}c{c_idx}-abcdef"
        with (
            mock.patch.object(rma_docx_xml, "MAX_PREVIEW_TABLE_ROWS", 2),
            mock.patch.object(rma_docx_xml, "MAX_PREVIEW_TABLE_COLS", 2),
            mock.patch.object(rma_docx_xml, "MAX_PREVIEW_CELL_CHARS", 5),
        ):
            rows = rma_docx_xml.extract_table_rows(tbl)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(len(r) == 2 for r in rows))
        self.assertTrue(all(len(c) <= 5 for r in rows for c in r))


if __name__ == "__main__":  # pragma: no cover - direct test runner
    unittest.main()
