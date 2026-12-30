"""CLI dispatch, configuration resolution, and selfcheck logic for ResumeXray.

Argument parsing lives in the top-level `resumexray.py` entry script so every
`add_argument` call is directly visible to CLI documentation checks; this
module owns validation, config/settings resolution, dispatch, and formatting.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import platform
import sys
from pathlib import Path
from typing import cast

from . import (
    rm_ats_pipeline,
    rm_check_config,
    rm_config,
    rm_data_files,
    rm_diff,
    rm_ingest,
    rm_paths,
    rm_report_ats,
    rm_report_diff,
    rm_rule_basis,
    rm_settings,
)
from .rm_config import ConfigError
from .rm_model import EffectiveConfig, counts_as_failure
from .rm_pdf_limits import PdfLimitExceeded

# Resolve the vendored atomic_write library at one fixed place under the project root.
sys.path.append(str(Path(__file__).resolve().parent.parent / "atomic_write"))

import atomic_write  # noqa: E402 - resolved via bounded sys.path search above

#: Supported CLI output formats.
SUPPORTED_FORMATS: tuple[str, ...] = ("json", "text", "markdown")

#: Runtime distribution packages checked by `--mode selfcheck`.
_REQUIRED_DEPENDENCIES: tuple[str, ...] = ("pdfminer.six", "pypdf", "python-docx")

#: Shipped JSON catalogs verified by `--mode selfcheck`.
_SHIPPED_DATA_FILES: tuple[str, ...] = (
    "best_practices.json",
    "metadata.json",
    "rule_basis.json",
    "sections.json",
    "traps.json",
    "typography.json",
)


class CleanDefaultsHelpFormatter(argparse.ArgumentDefaultsHelpFormatter):
    """Suppress misleading `(default: None)` on required options (Python 3.12 safe)."""

    def _get_help_string(self, action: argparse.Action) -> str | None:
        """Return `action.help` unchanged for required options."""
        if action.required:
            return action.help
        return super()._get_help_string(action)


def _validate_positive_flag(name: str, value: float | None) -> None:
    """Reject non-positive or non-finite numeric CLI flags."""
    if value is None:
        return
    if not math.isfinite(value) or value <= 0.0:
        raise ConfigError(f"{name} must be a positive number, got {value!r}")


def _resolve_effective_config(args: argparse.Namespace) -> EffectiveConfig:
    """Resolve CLI flags over either a JSON user settings file or TOML config."""
    _validate_positive_flag("--min-font-size", args.min_font_size)
    _validate_positive_flag("--min-margin-inches", args.min_margin_inches)
    flags: dict[str, object] = {
        "format": args.format,
        "min_font_size": args.min_font_size,
        "min_margin_inches": args.min_margin_inches,
        "strict": args.strict,
    }
    config_arg: Path | None = args.config
    if config_arg is not None and config_arg.suffix.lower() == ".json":
        if not config_arg.is_file():
            raise ConfigError(f"config file not found: {config_arg}")
        user_settings, warning = rm_settings.load_user_settings(config_arg)
        if warning is not None:
            print(f"warning: {warning}", file=sys.stderr)
        return user_settings.to_effective_config(
            config_path=str(config_arg), flags=flags
        )
    discovered = rm_config.discover_config_path(
        config_arg, Path.cwd(), os.environ, Path.home()
    )
    effective = rm_config.resolve(flags, discovered)
    if args.mode != "selfcheck" and effective.check_overrides:
        rm_check_config.validate_overrides(
            effective.check_overrides, rm_rule_basis.check_kinds()
        )
    return effective


def _write_output(rendered: str, output_path: Path | None) -> None:
    """Write `rendered` atomically to `output_path` or print to stdout."""
    if output_path is None:
        print(rendered, file=sys.stdout)
        return
    if output_path.is_symlink():
        raise ConfigError(f"output path must not be a symbolic link: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write.replace_text(output_path, rendered + "\n", mode=0o600)


def _dependency_status() -> dict[str, dict[str, object]]:
    """Return availability and installed version for each runtime dependency."""
    status: dict[str, dict[str, object]] = {}
    for pkg in _REQUIRED_DEPENDENCIES:
        try:
            ver = importlib.metadata.version(pkg)
            status[pkg] = {"available": True, "version": ver}
        except (
            importlib.metadata.PackageNotFoundError
        ):  # pragma: no cover - venv has all deps
            status[pkg] = {"available": False, "version": None}
    return status


def _data_files_status() -> dict[str, bool]:
    """Return whether each shipped JSON catalog exists and parses cleanly."""
    status: dict[str, bool] = {}
    for name in _SHIPPED_DATA_FILES:
        path = rm_paths.data_file(name)
        try:
            json.loads(path.read_text(encoding="utf-8"))
            status[name] = True
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ):  # pragma: no cover - intact checkout
            status[name] = False
    return status


def run_selfcheck() -> dict[str, object]:
    """Check Python runtime, dependencies, and shipped data catalogs."""
    deps = _dependency_status()
    data_files = _data_files_status()
    all_deps_ok = all(bool(entry["available"]) for entry in deps.values())
    all_data_ok = all(data_files.values())
    return {
        "ok": all_deps_ok and all_data_ok,
        "python_version": platform.python_version(),
        "dependencies": deps,
        "data_files": data_files,
    }


def _data_file_label(name: str, ok: bool) -> str:
    """Return `'ok'`, `'invalid'` (present but corrupt/unreadable), or `'missing'`."""
    if ok:
        return "ok"
    return "invalid" if rm_paths.data_file(name).exists() else "missing"


def _render_selfcheck(payload: dict[str, object], fmt: str) -> str:
    """Render selfcheck payload as JSON, plain text, or Markdown."""
    if fmt == "json":
        return json.dumps(payload, indent=2)
    deps = cast(dict[str, dict[str, object]], payload["dependencies"])
    data_files = cast(dict[str, bool], payload["data_files"])
    status_word = "ok" if payload["ok"] else "failed"
    if fmt == "markdown":
        lines = [
            "## Selfcheck",
            f"- status: {status_word}",
            f"- python: {payload['python_version']}",
            "",
            "### Dependencies",
            *(
                f"- {pkg}: {info['version'] if info['available'] else 'missing'}"
                for pkg, info in deps.items()
            ),
            "",
            "### Data files",
            *(
                f"- {name}: {_data_file_label(name, present)}"
                for name, present in data_files.items()
            ),
        ]
        return "\n".join(lines)
    lines = [
        f"selfcheck: {status_word}",
        f"python: {payload['python_version']}",
        "dependencies:",
        *(
            f"  {pkg}: {info['version'] if info['available'] else 'missing'}"
            for pkg, info in deps.items()
        ),
        "data files:",
        *(
            f"  {name}: {_data_file_label(name, present)}"
            for name, present in data_files.items()
        ),
    ]
    return "\n".join(lines)


def _cmd_check(args: argparse.Namespace, cfg: EffectiveConfig) -> int:
    """Execute `--mode check` on a single resume file."""
    if args.input is None:
        raise ConfigError("--input is required when --mode is 'check'")
    report = rm_ats_pipeline.build_ats_report(args.input, cfg)
    fmt = str(cfg.values["format"])
    rendered = rm_report_ats.FORMAT_RENDERERS[fmt](report)
    _write_output(rendered, args.output)
    strict = bool(cfg.values["strict"])
    if strict and any(counts_as_failure(f) for f in report.all_findings()):
        return 1
    return 0


def _cmd_diff(args: argparse.Namespace, cfg: EffectiveConfig) -> int:
    """Execute `--mode diff` comparing `--before` and `--after` resume files."""
    if args.before is None or args.after is None:
        raise ConfigError("--before and --after are required when --mode is 'diff'")
    before_report = rm_ats_pipeline.build_ats_report(args.before, cfg)
    after_report = rm_ats_pipeline.build_ats_report(args.after, cfg)
    diff_report = rm_diff.compare_ats(before_report, after_report)
    fmt = str(cfg.values["format"])
    rendered = rm_report_diff.DIFF_FORMAT_RENDERERS[fmt](diff_report)
    _write_output(rendered, args.output)
    return 0


def _cmd_selfcheck(args: argparse.Namespace, cfg: EffectiveConfig) -> int:
    """Execute `--mode selfcheck`."""
    payload = run_selfcheck()
    fmt = str(cfg.values["format"])
    rendered = _render_selfcheck(payload, fmt)
    _write_output(rendered, args.output)
    return 0 if payload["ok"] else 1


def dispatch(args: argparse.Namespace) -> int:
    """Validate configuration and dispatch the selected CLI mode."""
    try:
        cfg = _resolve_effective_config(args)
        if args.mode == "check":
            return _cmd_check(args, cfg)
        if args.mode == "diff":
            return _cmd_diff(args, cfg)
        return _cmd_selfcheck(args, cfg)
    except (
        ConfigError,
        rm_ingest.IngestError,
        rm_data_files.DataFileError,
        PdfLimitExceeded,
        OSError,
    ) as exc:
        print(f"resumexray: {exc}", file=sys.stderr)
        return 2
