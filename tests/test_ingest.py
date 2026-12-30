"""`rm_ingest` -- extraction and the entity-expansion guard.

Format detection moved to `test_ingest_format.py` with its subject, and the
PDF permission cases (a password versus an owner-only file) live in
`test_ingest_permissions.py`, each a topic sibling of this module.

The error-path tests drive every malformed-input branch through a faked
`rm_seams`-shaped object rather than a fixture, which makes every
malformed-input branch reachable without a fixture zoo. The fakes below
deliberately use a path that does not exist on disk (`Path("x.pdf")`) --
`ingest` must dispatch on extension/content without ever requiring the path
to be openable when a seam is injected, since only the injected seam (never
`ingest` itself) is expected to touch the filesystem in that case.

A handful of tests run the real parsers against the committed fixtures
(`tests/fixtures/`), confirming the seam's contract -- and this module's
reconstruction of it into a `RawParse` -- matches reality, the same integration
strategy `test_seams.py` uses for the seam itself.

Non-vacuousness was checked by hand for every group here (deliberate mutation,
observing red).
"""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src import rm_ingest, rm_seams
from tests.seam_records import unrestricted

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Determinism convention for Hypothesis: register/load BEFORE any @given test is
# decorated (decoration snapshots the then-current settings), so the in-suite run
# stays reproducible and `--explore` can still re-stamp its own settings object.
# too_slow is suppressed as well: on a cold .hypothesis cache the first draw also
# pays Hypothesis's one-time setup (the unicode tables a text strategy needs, a scan
# of the local modules for constants), which under load outlasts even the limit
# left without a deadline.
settings.register_profile(
    "deterministic",
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("deterministic")

# Measured: plain st.binary almost never lands on a real magic-byte
# prefix (5000 examples produced 1 "pdf" and 2 "docx" classification in
# review), so _ingest_pdf/_ingest_docx/guard_zip were effectively unfuzzed --
# only the reject-early (unrecognized bytes -> "text") path got exercised.
# Composing arbitrary bytes with each real prefix biases a meaningful share of
# examples into those paths; the invariant under test is unchanged (nothing
# but IngestError escapes), only what the input space actually reaches.
_ARBITRARY_BYTES = st.binary(min_size=0, max_size=4096)
_PDF_LIKE_BYTES = _ARBITRARY_BYTES.map(lambda payload: b"%PDF-" + payload)
_ZIP_LIKE_BYTES = _ARBITRARY_BYTES.map(lambda payload: b"PK\x03\x04" + payload)
_FUZZ_PAYLOAD = st.one_of(_ARBITRARY_BYTES, _PDF_LIKE_BYTES, _ZIP_LIKE_BYTES)


def _char(text: str, x0: float, y0: float, size: float = 11.0) -> rm_seams.PdfChar:
    """Build one minimal `PdfChar` for hand-built layout tests -- no real PDF needed."""
    return {
        "text": text,
        "size": size,
        "x0": x0,
        "y0": y0,
        "x1": x0 + size * 0.6,
        "y1": y0 + size,
        "cap_y1": y0 + size,
        "fill": None,
        "font": "Helvetica",
    }


class TestIngestErrors(unittest.TestCase):
    """The bytes-are-broken branches, reached through a faked seam."""

    def test_image_only_pdf_is_a_finding_not_a_crash(self) -> None:
        # A resume an ATS cannot read is a finding, not a crash.
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                return [
                    {
                        "width": 612.0,
                        "height": 792.0,
                        "chars": [],
                        "images": 1,
                        "paths": 0,
                        "fills": [],
                        "links": [],
                    }
                ], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertTrue(parsed.layout.is_image_only)
        self.assertEqual(parsed.layout.extractable_chars, 0)

    def test_missing_file_raises_ingest_error(self) -> None:
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest(Path("/nonexistent/resume.pdf"))

    def test_zero_page_pdf_that_is_not_encrypted_succeeds_emptily(self) -> None:
        # Pins the distinction from the password case (`test_ingest_permissions`):
        # an empty page list ALONE is not what triggers IngestError --
        # `needs_password` is. A mutant that raises on "not pages" instead of
        # "needs_password" would pass the password test (which also has empty
        # pages) but fail this one.
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                return [], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertEqual(parsed.page_count, 0)
        self.assertEqual(parsed.text, "")
        self.assertFalse(parsed.layout.is_image_only)

    def test_multi_page_mixed_content_is_not_document_wide_image_only(self) -> None:
        # One page has real text, the other is image-only: the DOCUMENT still has
        # extractable content, so the document-wide flag must not fire -- only a
        # per-page finding (rm_ats's job, later) would be the honest signal here.
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                text_page: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": [_char("H", 72.0, 700.0)],
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                image_page: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": [],
                    "images": 1,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                return [text_page, image_page], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertFalse(parsed.layout.is_image_only)
        self.assertEqual(parsed.layout.extractable_chars, 1)

    def test_page_size_in_inches_is_recorded_from_the_first_page(self) -> None:
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                page: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": [_char("A", 72.0, 700.0)],
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                return [page], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertIsNotNone(parsed.typography.page_size_in)
        assert parsed.typography.page_size_in is not None
        self.assertAlmostEqual(parsed.typography.page_size_in[0], 8.5)
        self.assertAlmostEqual(parsed.typography.page_size_in[1], 11.0)

    def test_two_lines_are_reconstructed_top_to_bottom_left_to_right(self) -> None:
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                top = [_char(ch, 72.0 + i * 6, 700.0) for i, ch in enumerate("Hi")]
                bottom = [_char(ch, 72.0 + i * 6, 650.0) for i, ch in enumerate("Bye")]
                page: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": top + bottom,
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                return [page], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertEqual(parsed.text, "Hi\nBye")

    def test_two_pages_are_joined_with_a_form_feed(self) -> None:
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                page_one: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": [_char("A", 72.0, 700.0)],
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                page_two: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": [_char("B", 72.0, 700.0)],
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                return [page_one, page_two], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertEqual(parsed.text, "A\fB")
        self.assertEqual(parsed.page_count, 2)


class TestEntityExpansionGuard(unittest.TestCase):
    """A DOCX is a zip of XML; guard it before parsing."""

    def test_zip_bomb_is_refused(self) -> None:
        with self.assertRaises(rm_ingest.IngestError) as ctx:
            rm_ingest.guard_zip(FIXTURES / "zip_bomb.docx")
        self.assertIn("expansion", str(ctx.exception).lower())

    def test_ordinary_docx_passes_the_guard(self) -> None:
        rm_ingest.guard_zip(FIXTURES / "simple.docx")  # must not raise

    def test_absolute_size_cap_without_a_suspicious_ratio(self) -> None:
        # Each entry's own ratio stays at 1 (never trips MAX_ZIP_RATIO); only the
        # SUM of decompressed sizes crosses MAX_ZIP_BYTES. zip_bomb.docx's single
        # huge-ratio entry is caught by the ratio check first and never reaches
        # this branch, so it needs its own synthetic archive info (mocked --
        # building a real 50MB-plus low-compressibility fixture just to reach
        # this branch would be pure overhead for the same assertion).
        fake_entries = [
            SimpleNamespace(
                filename="a.xml", file_size=30_000_000, compress_size=30_000_000
            ),
            SimpleNamespace(
                filename="b.xml", file_size=30_000_000, compress_size=30_000_000
            ),
        ]
        fake_archive = mock.MagicMock()
        fake_archive.__enter__.return_value = fake_archive
        fake_archive.infolist.return_value = fake_entries
        import io

        with (
            mock.patch.object(
                rm_ingest, "open_regular_binary", return_value=(io.BytesIO(b""), 100)
            ),
            mock.patch.object(rm_ingest.zipfile, "ZipFile", return_value=fake_archive),
        ):
            with self.assertRaises(rm_ingest.IngestError) as ctx:
                rm_ingest.guard_zip(Path("fake.docx"))
        self.assertIn("uncompressed", str(ctx.exception).lower())


class TestIngestAgainstRealFixtures(unittest.TestCase):
    """Real parsers, real files -- confirms the reconstruction against reality."""

    def test_simple_pdf_recovers_the_name_and_headings(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "simple.pdf")
        self.assertIn("Jordan Example", parsed.text)
        self.assertIn("EXPERIENCE", parsed.text)
        self.assertEqual(parsed.source_format, "pdf")
        self.assertFalse(parsed.layout.is_image_only)
        self.assertGreater(parsed.layout.extractable_chars, 0)

    def test_image_only_fixture_has_zero_extractable_chars(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "image_only.pdf")
        self.assertTrue(parsed.layout.is_image_only)
        self.assertEqual(parsed.text, "")

    def test_two_column_fixture_still_recovers_both_columns_worth_of_text(self) -> None:
        # rm_ingest does not attempt column-aware ordering (that is rm_ats's
        # estimate_columns) -- both columns' content must still be PRESENT
        # in the reconstructed text, even if not ordered column-by-column.
        parsed = rm_ingest.ingest(FIXTURES / "two_column.pdf")
        self.assertIn("Left column line 1", parsed.text)
        self.assertIn("Right column line 1", parsed.text)


class TestIngestPlainAndHtmlFormats(unittest.TestCase):
    """Text and (for now, raw-markup) HTML both go through `read_text`."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_plain_text_file_is_read_verbatim_and_typography_is_not_applicable(
        self,
    ) -> None:
        path = self.tmp / "posting.txt"
        path.write_text(
            "Senior Analyst\nRequirements: SQL, Python\n",
            encoding="utf-8",
            newline="\n",
        )
        parsed = rm_ingest.ingest(path)
        self.assertEqual(parsed.source_format, "text")
        self.assertIn("SQL", parsed.text)
        self.assertFalse(parsed.typography.applicable)
        self.assertIsNone(parsed.typography.page_size_in)

    def test_html_file_is_read_as_raw_markup_for_now(self) -> None:
        # Local HTML files are not stripped of markup here; the raw markup
        # passes through as text rather than being silently (and wrongly)
        # treated as already-clean content.
        path = self.tmp / "posting.html"
        path.write_text(
            "<html><body>Senior Analyst</body></html>", encoding="utf-8", newline="\n"
        )
        parsed = rm_ingest.ingest(path)
        self.assertEqual(parsed.source_format, "html")
        self.assertIn("Senior Analyst", parsed.text)

    def test_non_utf8_bytes_raise_ingest_error_not_unicodedecodeerror(self) -> None:
        path = self.tmp / "garbled.txt"
        path.write_bytes(b"\xff\xfe\x00bad")
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest(path)

    def test_zip_that_is_not_a_real_docx_raises_ingest_error(self) -> None:
        path = self.tmp / "notreally.docx"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("hello.txt", "just a plain zip, not a docx")
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest(path)

    def test_garbage_pdf_bytes_raise_ingest_error_not_a_pdfminer_exception(
        self,
    ) -> None:
        path = self.tmp / "garbage.pdf"
        path.write_bytes(b"%PDF-1.4\nnot really valid pdf content at all")
        with self.assertRaises(rm_ingest.IngestError):
            rm_ingest.ingest(path)


class FuzzIngestTest(unittest.TestCase):
    """Property test: ingest never raises anything but IngestError."""

    # The fuzz harness requires the EXACT name `test_fuzz_<target>` for a
    # `# fuzz-target`-marked `ingest` -- i.e. `test_fuzz_ingest` -- so the
    # method is named that rather than a longer descriptive name like
    # `test_fuzz_ingest_never_raises_unexpectedly`; the docstring below carries
    # the descriptive intent instead. The tempdir is created INLINE rather than
    # in `setUp`: an exploration campaign resolves and calls a `TestCase` method
    # directly without running `setUp` (the campaign runner does not invoke
    # `setUp`), so `self.tmp` would not exist under
    # `--explore` -- caught by actually running the campaign, not by reasoning
    # about it. It is a context manager rather than a bare `mkdtemp()` because
    # this body runs once per generated example, and a bare one left that many
    # dirs in the system temp dir on every run.
    @given(_FUZZ_PAYLOAD)
    def test_fuzz_ingest(self, payload: bytes) -> None:
        """Ingest either succeeds or raises IngestError -- never anything else."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "arbitrary.bin"
            path.write_bytes(payload)
            try:
                parsed = rm_ingest.ingest(path)
            except rm_ingest.IngestError:
                return
        # Invariant: RawParse.sections is empty at ingest time (rm_sections
        # populates section spans downstream), so this stays vacuously true
        # and pins non-overlapping order if populated.
        for earlier, later in zip(parsed.sections, parsed.sections[1:]):
            self.assertLessEqual(earlier.end, later.start)


if __name__ == "__main__":
    unittest.main()
