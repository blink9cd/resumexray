"""`rm_ingest` and the two shapes of PDF encryption.

A USER password keeps the file from opening at all, and ingest refuses it:
broken bytes, exit 2, unchanged. An OWNER password with an empty user
password opens without a prompt, and until 2026-09-05 ingest refused that
too, because one seam flag stood for both shapes. That design rule was reopened
and reversed: such a file ingests, and its decoded `/P` permissions ride on
`RawParse.layout.extraction` for `rm_traps` to report
(`test_traps_extraction.py`). The faked-seam cases drive the branch without
a fixture; the fixture cases prove the real parser agrees.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_ingest, rm_seams
from src.rm_model import ExtractionPermissions
from tests.ats_pages import _chars
from tests.seam_records import needs_password, unrestricted

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestPermissionsThroughAFakedSeam(unittest.TestCase):
    """The password and owner-only branches, reached without a fixture."""

    def test_a_pdf_needing_a_password_raises_ingest_error(self) -> None:
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                return [], needs_password()

        with self.assertRaises(rm_ingest.IngestError) as caught:
            rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        # The reason is the PASSWORD, not encryption as such: an encrypted
        # file that opens is no longer refused here (the test below).
        self.assertIn("password", str(caught.exception))

    def test_an_owner_only_pdf_is_a_finding_not_a_crash(self) -> None:
        # The reversed rule (2026-09-05): a PDF that opens with the empty
        # user password but forbids extraction used to raise here, because
        # both shapes of encryption set one flag. It now ingests, and the
        # cleared permission rides on the parse for the trap to report.
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                page: rm_seams.PdfPage = {
                    "width": 612.0,
                    "height": 792.0,
                    "chars": _chars("A", x0=72.0, y0=700.0),
                    "images": 0,
                    "paths": 0,
                    "fills": [],
                    "links": [],
                }
                return [page], {
                    "needs_password": False,
                    "is_encrypted": True,
                    "extract_permitted": False,
                    "accessibility_extract_permitted": True,
                }

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertEqual(parsed.text, "A")
        self.assertEqual(
            parsed.layout.extraction,
            ExtractionPermissions(
                is_encrypted=True, extract=False, accessibility_extract=True
            ),
        )

    def test_an_unencrypted_pdf_carries_unrestricted_permissions(self) -> None:
        # The measured pass, not an abstention: `None` here would read as
        # "this format has no permission flag", which is a DOCX's answer.
        class Fake:
            @staticmethod
            def read_pdf(
                path: Path,
            ) -> tuple[list[rm_seams.PdfPage], rm_seams.PdfEncryption]:
                return [], unrestricted()

        parsed = rm_ingest.ingest(Path("x.pdf"), seams=Fake())
        self.assertEqual(
            parsed.layout.extraction,
            ExtractionPermissions(
                is_encrypted=False, extract=True, accessibility_extract=True
            ),
        )


class TestPermissionsAgainstRealFixtures(unittest.TestCase):
    """Real parser, real files: the seam's record reaches the parse model intact."""

    def test_the_user_password_fixture_still_raises(self) -> None:
        # The regression guard for the half that did NOT change: a file that
        # cannot be opened is still broken bytes, exit 2.
        with self.assertRaises(rm_ingest.IngestError) as caught:
            rm_ingest.ingest(FIXTURES / "encrypted.pdf")
        self.assertIn("password", str(caught.exception))

    def test_the_forbidden_extraction_fixture_ingests_with_the_cleared_bit(
        self,
    ) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "forbidden_extraction.pdf")
        self.assertIn("EXPERIENCE", parsed.text)
        self.assertEqual(
            parsed.layout.extraction,
            ExtractionPermissions(
                is_encrypted=True, extract=False, accessibility_extract=True
            ),
        )

    def test_the_permitted_extraction_fixture_ingests_as_encrypted_but_allowed(
        self,
    ) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "permitted_extraction.pdf")
        self.assertIn("EXPERIENCE", parsed.text)
        self.assertEqual(
            parsed.layout.extraction,
            ExtractionPermissions(
                is_encrypted=True, extract=True, accessibility_extract=True
            ),
        )

    def test_the_simple_fixture_is_unencrypted_and_unrestricted(self) -> None:
        parsed = rm_ingest.ingest(FIXTURES / "simple.pdf")
        self.assertEqual(
            parsed.layout.extraction,
            ExtractionPermissions(
                is_encrypted=False, extract=True, accessibility_extract=True
            ),
        )

    def test_a_docx_carries_no_extraction_permissions(self) -> None:
        # `None`, the "this format has no such flag" answer -- never a
        # fabricated unrestricted record, which would let the trap report a
        # pass it never measured.
        self.assertIsNone(rm_ingest.ingest(FIXTURES / "simple.docx").layout.extraction)
