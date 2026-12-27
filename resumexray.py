#!/usr/bin/env python3
"""ResumeXray CLI entry point and public Python API facade.

Inspects PDF, DOCX, and plain-text resumes offline for file-level ATS parsing
defects, compares two resume versions or formats, and verifies runtime health.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from src import rm_cli
from src.rm_ats_pipeline import build_ats_report
from src.rm_config import DEFAULTS, default_config
from src.rm_diff import compare_ats
from src.rm_model import AtsDiffReport, AtsFinding, AtsReport, EffectiveConfig
from src.rm_report_ats import render_ats_json, render_ats_markdown, render_ats_text
from src.rm_report_diff import render_diff_json, render_diff_markdown, render_diff_text
from src.rm_settings import UserSettings, load_user_settings, save_user_settings

# Resolve the vendored stdio_utf8 library at one fixed place beside this file.
sys.path.append(str(Path(__file__).resolve().parent / "stdio_utf8"))

import stdio_utf8  # noqa: E402 - resolved via bounded sys.path search above

__all__ = (
    "AtsDiffReport",
    "AtsFinding",
    "AtsReport",
    "EffectiveConfig",
    "UserSettings",
    "build_ats_report",
    "build_parser",
    "compare_ats",
    "default_config",
    "load_user_settings",
    "main",
    "render_ats_json",
    "render_ats_markdown",
    "render_ats_text",
    "render_diff_json",
    "render_diff_markdown",
    "render_diff_text",
    "save_user_settings",
)


def build_parser() -> argparse.ArgumentParser:
    """Build the ResumeXray command-line argument parser."""
    parser = stdio_utf8.EscapingArgumentParser(
        description=(
            "Offline ATS resume forensics inspector: check a single resume, "
            "compare two versions or formats, or run environment selfcheck."
        ),
        epilog=(
            "Prerequisites: Python >= 3.12 with pdfminer.six, pypdf, and "
            "python-docx installed. Run `--mode selfcheck` first to verify "
            "dependencies and shipped data files."
        ),
        formatter_class=rm_cli.CleanDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("check", "diff", "selfcheck"),
        help="Operation mode: check one resume, diff two resumes, or selfcheck.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Path to the resume file (.pdf, .docx, .txt) for --mode check.",
    )
    parser.add_argument(
        "--before",
        type=Path,
        default=None,
        help="Path to the baseline resume file for --mode diff.",
    )
    parser.add_argument(
        "--after",
        type=Path,
        default=None,
        help="Path to the revised or exported resume file for --mode diff.",
    )
    parser.add_argument(
        "--format",
        choices=rm_cli.SUPPORTED_FORMATS,
        default=None,
        help=f"Output format (config default: {DEFAULTS['format']}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write rendered report atomically to this path instead of stdout.",
    )
    parser.add_argument(
        "--min-font-size",
        type=float,
        default=None,
        help=f"Minimum body font size in points (config default: {DEFAULTS['min_font_size']}).",
    )
    parser.add_argument(
        "--min-margin-inches",
        type=float,
        default=None,
        help=f"Minimum page margin in inches (config default: {DEFAULTS['min_margin_inches']}).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to an explicit TOML config or JSON user settings file.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        default=None,
        help="Exit with code 1 in --mode check when any WARN or FAIL check is violated.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ResumeXray CLI."""
    stdio_utf8.force_utf8_streams(sys.stdout, sys.stderr)
    parser = build_parser()
    args = parser.parse_args(argv)
    return rm_cli.dispatch(args)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
