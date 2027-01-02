"""pak_about: optional manifest version and user-local About-box metadata."""

from __future__ import annotations

import dataclasses
import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _pak_fixtures import make_install_kit  # noqa: E402
from _pak_manifest_case import ClientCase, with_key  # noqa: E402
import app_bundle  # noqa: E402 - on sys.path once _pak_fixtures is imported
import atomic_write  # noqa: E402 - on sys.path once _pak_fixtures is imported
import pak_about  # noqa: E402
import pak_install  # noqa: E402
from app_bundle import Refused  # noqa: E402
from pak_manifest import ManifestError  # noqa: E402


class ParseVersionTests(unittest.TestCase):
    """Manifest `version` validation."""

    def test_absent_returns_none(self) -> None:
        self.assertIsNone(pak_about.parse_version(None))

    def test_valid_versions_accepted(self) -> None:
        for raw in ("0.1.2", "1.0", "2026.1.0", "42"):
            with self.subTest(raw=raw):
                self.assertEqual(pak_about.parse_version(raw), raw)

    def test_invalid_versions_rejected(self) -> None:
        bad_values: list[object] = [
            123,
            True,
            "",
            "   ",
            "v1.0.0",
            "0.1.2\n",
            "0.1.2/extra",
            "0.1.2-beta.1",
            "0.1.2-.",
            "0.1.2-a..b",
            "1." + "0" * 40,
        ]
        for raw in bad_values:
            with self.subTest(raw=raw):
                with self.assertRaises(ManifestError):
                    pak_about.parse_version(raw)


class ReadAboutPlistTests(unittest.TestCase):
    """User-local `about.toml` reader and validator."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)

    def _write(self, relpath: Path, data: bytes | str) -> Path:
        target = self.home / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            atomic_write.replace_text(target, data)
        else:
            atomic_write.replace_bytes(target, data)
        return target

    def test_absent_config_returns_empty(self) -> None:
        self.assertEqual(pak_about.read_about_plist(self.home), {})

    def test_reads_menubar_kit_fallback(self) -> None:
        self._write(
            pak_about.FALLBACK_ABOUT_RELPATH,
            'credit = "Copyright 2026 Example Author"\nbuild_year = "2026.1"\n',
        )
        self.assertEqual(
            pak_about.read_about_plist(self.home),
            {
                "NSHumanReadableCopyright": "Copyright 2026 Example Author",
                "CFBundleVersion": "2026.1",
            },
        )

    def test_prefers_page_app_kit_over_fallback(self) -> None:
        self._write(
            pak_about.FALLBACK_ABOUT_RELPATH,
            'credit = "Fallback Author"\n',
        )
        self._write(
            pak_about.ABOUT_RELPATH,
            'credit = "Primary Author"\n',
        )
        self.assertEqual(
            pak_about.read_about_plist(self.home),
            {"NSHumanReadableCopyright": "Primary Author"},
        )

    def test_credit_only_and_build_year_only(self) -> None:
        self._write(pak_about.ABOUT_RELPATH, 'build_year = "2026"\n')
        self.assertEqual(
            pak_about.read_about_plist(self.home),
            {"CFBundleVersion": "2026"},
        )

    def test_rejects_symlink(self) -> None:
        real = self.home / "real.toml"
        atomic_write.replace_text(real, 'credit = "Example"\n')
        link = self.home / pak_about.ABOUT_RELPATH
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(real)
        with self.assertRaises(Refused):
            pak_about.read_about_plist(self.home)

    def test_rejects_oversized_file(self) -> None:
        self._write(
            pak_about.ABOUT_RELPATH,
            'credit = "' + ("a" * pak_about.MAX_ABOUT_BYTES) + '"\n',
        )
        with self.assertRaises(Refused):
            pak_about.read_about_plist(self.home)

    def test_rejects_invalid_utf8(self) -> None:
        self._write(pak_about.ABOUT_RELPATH, b"\xff\xfe\x00")
        with self.assertRaises(Refused):
            pak_about.read_about_plist(self.home)

    def test_rejects_invalid_toml(self) -> None:
        self._write(pak_about.ABOUT_RELPATH, "credit = [unclosed\n")
        with self.assertRaises(Refused):
            pak_about.read_about_plist(self.home)

    def test_rejects_unknown_keys(self) -> None:
        self._write(pak_about.ABOUT_RELPATH, 'author = "Example"\n')
        with self.assertRaises(Refused):
            pak_about.read_about_plist(self.home)

    def test_rejects_malformed_credit(self) -> None:
        for body in (
            "credit = 42\n",
            'credit = "   "\n',
            'credit = "Line1\\nLine2"\n',
            'credit = "Bad\\u007f"\n',
            'credit = "C1\\u0085ctrl"\n',
            'credit = "Bidi\\u202eoverride"\n',
        ):
            with self.subTest(body=body):
                self._write(pak_about.ABOUT_RELPATH, body)
                with self.assertRaises(Refused):
                    pak_about.read_about_plist(self.home)

    def test_rejects_malformed_build_year(self) -> None:
        for body in (
            "build_year = 2026\n",
            'build_year = "26"\n',
            'build_year = "2026-beta"\n',
        ):
            with self.subTest(body=body):
                self._write(pak_about.ABOUT_RELPATH, body)
                with self.assertRaises(Refused):
                    pak_about.read_about_plist(self.home)

    def test_oserror_while_reading_raises_refused_without_path(self) -> None:
        with mock.patch.object(
            atomic_write,
            "read_bytes_nofollow",
            side_effect=PermissionError(13, "denied", str(self.home / "secret")),
        ):
            with self.assertRaises(Refused) as caught:
                pak_about.read_about_plist(self.home)
        self.assertIn("PermissionError", str(caught.exception))
        self.assertNotIn(str(self.home), str(caught.exception))


class ManifestVersionTests(ClientCase):
    """Optional `version` key in `parse_manifest`."""

    def test_version_parsed_when_present(self) -> None:
        manifest = self.load(self.edited(with_key("version", "0.1.2")))
        self.assertEqual(manifest.version, "0.1.2")
        self.assertEqual(pak_install.layout_for(manifest).version, "0.1.2")

    def test_version_defaults_to_kit_version_when_absent(self) -> None:
        manifest = self.load(self.edited(lambda _doc: None))
        self.assertIsNone(manifest.version)
        self.assertEqual(
            pak_install.layout_for(manifest).version, pak_install.KIT_VERSION
        )


@unittest.skipUnless(os.name == "posix", "install_app requires POSIX private folders")
class InstallAboutPlistTests(unittest.TestCase):
    """`install_app` stamps manifest version and `about.toml` metadata into Info.plist."""

    def test_stamps_version_and_about_toml(self) -> None:
        kit = make_install_kit(self)
        about = kit.host.home / pak_about.FALLBACK_ABOUT_RELPATH
        about.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.replace_text(
            about,
            'credit = "Copyright 2026 Example Author"\nbuild_year = "2026.2"\n',
        )
        manifest = dataclasses.replace(kit.manifest(), version="0.1.2")
        bundle = pak_install.install_app(
            manifest, kit.python, kit.signing_config, kit.host
        )
        plist = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
        self.assertEqual(plist["CFBundleShortVersionString"], "0.1.2")
        self.assertEqual(plist["CFBundleVersion"], "2026.2")
        self.assertEqual(
            plist["NSHumanReadableCopyright"], "Copyright 2026 Example Author"
        )

    def test_malformed_about_refused_before_swift_build(self) -> None:
        kit = make_install_kit(self)
        about = kit.host.home / pak_about.ABOUT_RELPATH
        about.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.replace_text(about, "bad = 1\n")
        state = pak_install.state_dir(kit.manifest(), kit.host.home)
        with mock.patch.object(app_bundle, "swift_build") as swift_build:
            with self.assertRaises(Refused):
                pak_install.install_app(
                    kit.manifest(), kit.python, kit.signing_config, kit.host
                )
        swift_build.assert_not_called()
        self.assertFalse(state.exists())


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
