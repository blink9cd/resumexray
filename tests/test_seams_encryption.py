"""`rm_seams.read_pdf`'s encryption record, and the `/P` bit decoder behind it.

Split out of `test_seams.py` when the four-state record replaced the one
flag that used to stand for both shapes of encryption; the rest of the seam's
contract stays there.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_seams

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestReadPdfEncryption(unittest.TestCase):
    """The encryption record must vary with the actual file, not be a constant.

    Four fixtures, four distinct records: encryption has two shapes that
    used to collapse into one flag. A USER password keeps the file from
    opening at all; an OWNER password with an empty user password opens
    without a prompt and carries a `/P` permission integer whose cleared
    bit 5 forbids extraction. The two owner-only fixtures differ in exactly
    that bit, so the copy flag is proven to come from the file rather than
    from "is there an /Encrypt dictionary at all".
    """

    def test_a_user_password_reports_needs_password_with_no_pages(self) -> None:
        pages, encryption = rm_seams.read_pdf(FIXTURES / "encrypted.pdf")
        self.assertTrue(encryption["needs_password"])
        self.assertTrue(encryption["is_encrypted"])
        self.assertEqual(pages, [])

    def test_a_normal_pdf_reports_unencrypted_and_unrestricted(self) -> None:
        # Mirrors the test above: without it, a read_pdf that always reports
        # `needs_password` would still pass the user-password case.
        _, encryption = rm_seams.read_pdf(FIXTURES / "simple.pdf")
        self.assertEqual(
            encryption,
            {
                "needs_password": False,
                "is_encrypted": False,
                "extract_permitted": True,
                "accessibility_extract_permitted": True,
            },
        )

    def test_an_owner_only_pdf_opens_and_reports_the_cleared_copy_bit(self) -> None:
        pages, encryption = rm_seams.read_pdf(FIXTURES / "forbidden_extraction.pdf")
        # Opened, and READ: the whole defect is that the text comes out here
        # while a permission-honoring parser refuses it.
        self.assertTrue(pages[0]["chars"])
        self.assertEqual(
            encryption,
            {
                "needs_password": False,
                "is_encrypted": True,
                "extract_permitted": False,
                # reportlab always sets bit 10, so this fixture cannot clear
                # it; the trap's own tests cover that combination by hand.
                "accessibility_extract_permitted": True,
            },
        )

    def test_an_owner_only_pdf_that_permits_copying_says_so(self) -> None:
        # The control for the case above: same password shape, bit 5 SET.
        # Without it, a seam reporting `extract_permitted=False` for every
        # encrypted file would pass the forbidden case.
        pages, encryption = rm_seams.read_pdf(FIXTURES / "permitted_extraction.pdf")
        self.assertTrue(pages[0]["chars"])
        self.assertTrue(encryption["is_encrypted"])
        self.assertTrue(encryption["extract_permitted"])
        self.assertFalse(encryption["needs_password"])


class TestDecodePermissions(unittest.TestCase):
    """`decode_permissions` reads the two extraction bits of a `/P` integer."""

    def test_the_copy_bit_is_bit_five(self) -> None:
        # -60 is what reportlab writes for canCopy=0 with print allowed: every
        # high bit set, bits 4, 5 and 6 clear (modify, copy, annotate).
        self.assertEqual(rm_seams.decode_permissions(-60), (False, True))

    def test_the_accessibility_bit_is_bit_ten(self) -> None:
        # All permissions set except bit 10 (value 512).
        self.assertEqual(rm_seams.decode_permissions(-1 & ~512), (True, False))

    def test_all_bits_set_permits_both(self) -> None:
        self.assertEqual(rm_seams.decode_permissions(-1), (True, True))

    def test_the_two_bits_are_read_independently(self) -> None:
        # Both cleared: neither bit stands in for the other.
        self.assertEqual(rm_seams.decode_permissions(-1 & ~16 & ~512), (False, False))
