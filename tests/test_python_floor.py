"""Every source file must parse under the floor `requires-python` declares."""

from __future__ import annotations

import ast
import sys
import tomllib
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _declared_floor() -> tuple[int, int]:
    """Read `(major, minor)` from `pyproject.toml`'s `requires-python`."""
    payload = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    spec = payload["project"]["requires-python"]
    digits = spec.lstrip("><=~^ ")
    major, _, minor = digits.partition(".")
    return int(major), int(minor.split(".")[0])


def _source_files() -> list[Path]:
    """Every `.py` file this project ships, excluding build caches."""
    return sorted(
        path for path in PROJECT_ROOT.rglob("*.py") if "__pycache__" not in path.parts
    )


class TestSourceParsesUnderTheDeclaredFloor(unittest.TestCase):
    """No file may use syntax newer than `requires-python` promises."""

    def test_every_source_file_parses_at_the_floor(self) -> None:
        floor = _declared_floor()
        if floor > sys.version_info[:2]:  # pragma: no cover - not reachable here
            self.skipTest(f"floor {floor} is newer than the running interpreter")
        offenders: list[str] = []
        for path in _source_files():
            try:
                ast.parse(path.read_text(encoding="utf-8"), feature_version=floor)
            except SyntaxError as exc:
                offenders.append(
                    f"{path.relative_to(PROJECT_ROOT)}:{exc.lineno}: {exc.msg}"
                )
        self.assertEqual(
            offenders, [], f"syntax newer than Python {floor[0]}.{floor[1]}"
        )

    def test_the_sweep_actually_reaches_the_source_tree(self) -> None:
        files = _source_files()
        self.assertGreater(len(files), 60)
        names = {path.name for path in files}
        self.assertIn("rm_seams_docx.py", names)

    def test_the_floor_is_3_12_from_pyproject(self) -> None:
        self.assertEqual(_declared_floor(), (3, 12))
