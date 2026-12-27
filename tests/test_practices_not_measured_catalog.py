"""The best-practice family's format catalog, and that nothing restates it."""

from __future__ import annotations

import inspect
import unittest

from src import rm_practices


class TestPracticesNotMeasuredCatalog(unittest.TestCase):
    """The NOT_MEASURED catalog and that wording is not duplicated."""

    def test_catalog_covers_the_two_format_limited_practices(self) -> None:
        """`page_count` and `no_embedded_headshot` are the two the format can gate."""
        self.assertEqual(
            set(rm_practices.NOT_MEASURED), {"page_count", "no_embedded_headshot"}
        )

    def test_catalog_wording_is_unchanged(self) -> None:
        """Moving a literal into a dict must not reword it: the samples pin these."""
        self.assertEqual(
            rm_practices.NOT_MEASURED["page_count"][0],
            "Page count could not be measured for this format.",
        )
        self.assertEqual(
            rm_practices.NOT_MEASURED["no_embedded_headshot"][0],
            "This format does not report embedded images, so none were counted.",
        )

    def test_no_inline_copy_of_the_catalog_wording_survives(self) -> None:
        """The literals moved; they did not get duplicated.

        Reads the module source rather than its behavior, because a second copy
        left behind would keep every other test green while re-creating exactly
        the drift this move exists to remove.
        """
        source = inspect.getsource(rm_practices)
        for message, _ in rm_practices.NOT_MEASURED.values():
            self.assertEqual(
                source.count(message),
                1,
                f"Message appears {source.count(message)} times, expected 1: {message!r}",
            )
