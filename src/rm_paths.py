"""Runtime path resolution.

Every path is derived from this file's own location. Nothing here is hardcoded
to a machine, and nothing reads the working directory.
"""

from __future__ import annotations

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Return the shipped domain-data directory."""
    return _PROJECT_ROOT / "data"


def data_file(name: str) -> Path:
    """Return the path to one shipped data file."""
    return data_dir() / name
