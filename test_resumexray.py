#!/usr/bin/env python3
"""Aggregate ResumeXray's grouped test suites under `tests/`."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SUITE_DIR = _HERE / "tests"

sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_SUITE_DIR))

import resumexray  # noqa: E402 - local project root added to sys.path above


def _discovered() -> unittest.TestSuite:
    """Discover every `test_*.py` module under `tests/`."""
    return unittest.TestLoader().discover(
        start_dir=str(_SUITE_DIR),
        pattern="test_*.py",
        top_level_dir=str(_HERE),
    )


class AggregatorTest(unittest.TestCase):
    """Verify the top-level facade and grouped test discovery."""

    def test_facade_exports_core_engine_symbols(self) -> None:
        self.assertTrue(callable(resumexray.build_ats_report))
        self.assertTrue(callable(resumexray.default_config))
        self.assertTrue(callable(resumexray.render_ats_json))
        self.assertTrue(callable(resumexray.render_ats_text))
        self.assertTrue(callable(resumexray.render_ats_markdown))

    def test_grouped_discovery_finds_suites(self) -> None:
        suite = _discovered()
        self.assertGreater(suite.countTestCases(), 1000)


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    """unittest protocol hook: include every grouped suite under `tests/`."""
    standard_tests.addTests(_discovered())
    return standard_tests


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
