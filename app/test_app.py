"""Tests for ResumeXray's PageAppLive entry, manifest, and app icon SVGs."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import app  # noqa: E402 - beside this file

_EXPECTED_ACTIONS = (
    "check",
    "diff",
    "export",
    "get-settings",
    "load-sample",
    "save-settings",
    "selfcheck",
    "strip-metadata",
)


def _assert_safe_svg(case: unittest.TestCase, svg_path: Path) -> str:
    """Verify *svg_path* is well-formed static SVG without active or external content."""
    content = svg_path.read_text(encoding="utf-8")
    lowered = content.lower()
    for forbidden in (
        "<!doctype",
        "<!entity",
        "<script",
        "foreignobject",
        "javascript:",
    ):
        case.assertNotIn(forbidden, lowered, f"{svg_path.name} contains {forbidden}")
    root = ET.fromstring(content)
    case.assertTrue(root.tag.endswith("svg"), f"{svg_path.name} root tag is not svg")
    for elem in root.iter():
        for attr_val in elem.attrib.values():
            case.assertNotIn("http://", attr_val.lower())
            case.assertNotIn("https://", attr_val.lower())
    return content


class AppEntryTest(unittest.TestCase):
    """Manifest validation, entry dispatch, and app icon SVG safety checks."""

    def test_check_manifest_succeeds_and_declares_file_document(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = app.main(["--mode", "check-manifest"])
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("manifest OK: resumexray", text)
        self.assertIn("display name: ResumeXray", text)
        self.assertIn("document: file,", text)
        self.assertIn("python floor: 3.12", text)
        self.assertIn("accept extensions: .pdf, .docx, .txt", text)
        self.assertIn("quick action: Inspect with ResumeXray", text)
        for action in _EXPECTED_ACTIONS:
            self.assertIn(action, text)

    def test_manifest_declares_expected_contract_fields(self) -> None:
        doc = json.loads(app.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(doc["name"], "resumexray")
        self.assertEqual(doc["display_name"], "ResumeXray")
        self.assertEqual(doc["python_floor"], [3, 12])
        self.assertEqual(doc["web_root"], "./web")
        self.assertEqual(doc["web_include"], ["index.html", "css", "js"])
        self.assertEqual(doc["document"]["kind"], "file")
        self.assertEqual(doc["document"]["new_title"], "Open Resume")
        self.assertEqual(doc["doctor_action"], "selfcheck")
        self.assertEqual(doc["accept_extensions"], [".pdf", ".docx", ".txt"])
        self.assertEqual(doc["quick_action"]["title"], "Inspect with ResumeXray")
        self.assertEqual(
            doc["quick_action"]["utis"],
            [
                "com.adobe.pdf",
                "org.openxmlformats.wordprocessingml.document",
                "public.plain-text",
            ],
        )
        self.assertTrue(doc["settings_menu"])
        self.assertEqual(sorted(doc["actions"]), sorted(_EXPECTED_ACTIONS))

    def test_icon_c2_svgs_are_safe_and_match_palette(self) -> None:
        for filename in ("app-icon.svg", "app-icon-small.svg"):
            svg_path = _HERE / "icon" / filename
            self.assertTrue(svg_path.is_file(), f"missing {svg_path}")
            content = _assert_safe_svg(self, svg_path)
            self.assertIn('viewBox="0 0 1024 1024"', content)
            for token in ("#145378", "#041324", "#fbfaf7", "#083052", "#ff5c5c"):
                self.assertIn(token, content.lower(), f"{filename} missing {token}")

    def test_find_library_takes_the_kit_at_the_root(self) -> None:
        found = app.find_library(Path(app.__file__).resolve(), "page_app_kit")
        self.assertEqual(found, _HERE.parent / "page_app_kit")

    def test_find_library_never_takes_a_kit_above_the_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            planted = Path(tmp) / "page_app_kit"
            planted.mkdir()
            (planted / "page_app_kit.py").write_text("", encoding="utf-8", newline="\n")
            start = Path(tmp) / "project" / "app" / "app.py"
            with (
                mock.patch("sys.stderr", io.StringIO()),
                self.assertRaises(SystemExit) as caught,
            ):
                app.find_library(start, "page_app_kit")
        self.assertEqual(caught.exception.code, app.EXIT_COULD_NOT_RUN)


if __name__ == "__main__":  # pragma: no cover - direct test execution
    unittest.main()
