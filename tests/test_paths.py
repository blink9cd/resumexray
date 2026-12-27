"""Tests for runtime path resolution in `rm_paths`."""

from __future__ import annotations

import unittest
from pathlib import Path

from src import rm_paths


class TestPaths(unittest.TestCase):
    """Data paths resolve relative to the package, never cwd."""

    def test_data_dir_and_data_file(self) -> None:
        data_dir = rm_paths.data_dir()
        self.assertTrue(data_dir.is_dir())
        self.assertEqual(data_dir.name, "data")
        traps = rm_paths.data_file("traps.json")
        self.assertEqual(traps, data_dir / "traps.json")
        self.assertTrue(traps.is_file())
        self.assertIsInstance(traps, Path)
