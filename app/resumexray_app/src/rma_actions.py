"""Backend action handlers for ResumeXray's PageAppLive desktop app.

Implements ``check``, ``diff``, ``export``, ``get-settings``, ``load-sample``,
``save-settings``, ``selfcheck``, and ``strip-metadata`` with strict request
validation, atomic settings/export writes, and schema-1 JSON reply envelopes
(``{schema: 1, ok: true, data: ...}`` or
``{schema: 1, ok: false, error: str, code: str}``).
"""

from __future__ import annotations

import dataclasses
import os
import stat
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Final

_HERE = Path(__file__).resolve().parent
_PROJECT = _HERE.parents[2]
if str(_PROJECT) not in sys.path:  # pragma: no cover - idempotent bootstrap insert
    sys.path.insert(0, str(_PROJECT))

from src import (  # noqa: E402 - project root inserted above
    rm_ats_pipeline,
    rm_cli,
    rm_data_files,
    rm_diff,
    rm_ingest,
    rm_pdf_limits,
    rm_report_ats,
    rm_report_diff,
    rm_settings,
    rm_strip_metadata,
)

# Resolve the vendored atomic_write library at one fixed place under the project root.
sys.path.append(str(_PROJECT / "atomic_write"))

import atomic_write  # noqa: E402 - resolved via bounded sys.path search above
import shutil  # noqa: E402 - kept below import block to preserve export anchor
import time  # noqa: E402 - kept below import block to preserve export anchor
import unicodedata  # noqa: E402 - kept below import block to preserve export anchor

#: Envelope schema version required by PageAppCore's ReplyShaper.
ENVELOPE_SCHEMA: Final = 1

#: Supported export formats and their file extensions.
_EXPORT_SUFFIXES: Final[dict[str, str]] = {
    "markdown": ".md",
    "json": ".json",
    "text": ".txt",
}

#: Supported export modes.
_EXPORT_MODES: Final = frozenset({"check", "diff"})

#: Stale staged export/clean-copy TTL in seconds (10 minutes).
_STAGE_TTL_SECONDS: Final = 600.0

#: Maximum length of a sanitized suggested filename (chars and UTF-8 bytes).
_MAX_SUGGESTED_NAME_LEN: Final = 120
_MAX_SUGGESTED_NAME_BYTES: Final = 180
_MAX_SUFFIX_LEN: Final = 16

#: Detected-format extensions used for metadata-clean copies.
_STRIP_SUFFIXES: Final[dict[str, str]] = {"pdf": ".pdf", "docx": ".docx"}

#: Display metadata (title, check family) for configurable convention checks.
_CHECK_METADATA: Final[dict[str, tuple[str, str]]] = {
    "consistent_date_format": ("Consistent Date Format", "Resume Conventions"),
    "contact_block_complete": ("Complete Contact Block", "Resume Conventions"),
    "dates_on_every_role": ("Dates on Every Role", "Resume Conventions"),
    "document_metadata": ("Document Metadata Properties", "Metadata & Residue"),
    "filename_hygiene": ("Filename Hygiene", "Resume Conventions"),
    "narrow_margin_bottom": ("Bottom Margin Width", "Typography & Margins"),
    "narrow_margin_left": ("Left Margin Width", "Typography & Margins"),
    "narrow_margin_right": ("Right Margin Width", "Typography & Margins"),
    "narrow_margin_top": ("Top Margin Width", "Typography & Margins"),
    "no_embedded_headshot": ("No Embedded Headshot", "Resume Conventions"),
    "page_count": ("Page Count Limit", "Typography & Margins"),
    "reverse_chronological": ("Reverse Chronological Order", "Resume Conventions"),
    "small_body_font": ("Minimum Body Font Size", "Typography & Margins"),
    "sparse_trailing_page": ("Sparse Trailing Page", "Typography & Margins"),
    "structure_tags": ("PDF Structure Tags", "Parsing Mechanics"),
}


class BadRequest(ValueError):
    """Raised when a backend request fails schema or path validation."""


ActionHandler = Callable[[Mapping[str, object], Path], dict[str, object]]


def ok_reply(data: object) -> dict[str, object]:
    """Build a schema-1 success reply envelope."""
    return {"schema": ENVELOPE_SCHEMA, "ok": True, "data": data}


def error_reply(message: str, code: str) -> dict[str, object]:
    """Build a schema-1 error reply envelope."""
    return {"schema": ENVELOPE_SCHEMA, "ok": False, "error": message, "code": code}


def default_settings_path() -> Path:
    """Return the platform-appropriate user settings JSON file path."""
    override = os.environ.get("RESUMEXRAY_SETTINGS_PATH", "").strip()
    if override:
        return Path(override)
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "ResumeXray"
            / "settings.json"
        )
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home()
        return base / "ResumeXray" / "settings.json"
    xdg_raw = os.environ.get("XDG_CONFIG_HOME")
    xdg = Path(xdg_raw) if xdg_raw else Path.home() / ".config"
    return xdg / "resumexray" / "settings.json"


def _check_keys(body: Mapping[str, object], allowed: frozenset[str]) -> None:
    """Refuse any unknown key in *body*."""
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise BadRequest(f"unexpected field(s): {', '.join(unknown)}")


def _require_path(body: Mapping[str, object], key: str) -> Path:
    """Read a required non-empty path string from *body*."""
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise BadRequest(f"field {key!r} must be a non-empty path string")
    return Path(value)


def _require_existing_file(path: Path, label: str) -> Path:
    """Verify *path* exists as a readable regular file (not a directory)."""
    if not path.exists():
        raise FileNotFoundError(f"{label} file not found: {path.name}")
    if not path.is_file():
        raise BadRequest(f"{label} path is not a regular file: {path.name}")
    return path


def _configurable_checks() -> list[dict[str, str]]:
    """Return metadata records for every user-toggleable convention check."""
    records: list[dict[str, str]] = []
    for check_id in rm_settings.configurable_check_ids():
        title, family = _CHECK_METADATA.get(
            check_id, (check_id.replace("_", " ").title(), "Resume Conventions")
        )
        records.append({"id": check_id, "title": title, "family": family})
    return records


def _is_safe_staging_dir(root: Path) -> bool:
    """Return True when *root* is a real, private, user-owned directory."""
    try:
        st = root.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return False
    if sys.platform != "win32" and (
        st.st_uid != os.getuid() or bool(st.st_mode & 0o022)
    ):
        return False
    return True


def _staging_root() -> Path:
    """Return (creating at 0700) a verified app-private staging root directory."""
    if sys.platform == "win32":
        suffix = ""
    else:
        suffix = f"-{os.getuid()}"
    root = Path(tempfile.gettempdir()) / f"resumexray-stage{suffix}"
    if not root.exists() and not root.is_symlink():
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not _is_safe_staging_dir(root):
        return Path(tempfile.mkdtemp(prefix="resumexray-stage-"))
    if sys.platform != "win32":
        root.chmod(0o700)
    return root


def _sweep_stale_staging(max_age_seconds: float = _STAGE_TTL_SECONDS) -> None:
    """Remove staged directories older than *max_age_seconds*."""
    root = _staging_root()
    cutoff = time.time() - max_age_seconds
    for entry in root.iterdir():
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            continue
        if mtime <= cutoff:
            shutil.rmtree(entry, ignore_errors=True)


def _truncate_utf8(text: str, max_chars: int, max_bytes: int) -> str:
    """Truncate *text* to at most *max_chars* code points and *max_bytes* UTF-8 bytes."""
    out: list[str] = []
    used_bytes = 0
    for ch in text[:max_chars]:
        ch_bytes = len(ch.encode("utf-8"))
        if used_bytes + ch_bytes > max_bytes:
            break
        out.append(ch)
        used_bytes += ch_bytes
    return "".join(out)


def _sanitize_suggested_name(stem: str, suffix: str) -> str:
    """Strip control/bidi/path-separator chars and bound length and UTF-8 bytes."""
    clean_stem = "".join(
        ch
        for ch in stem
        if ch not in "/\\" and unicodedata.category(ch) not in {"Cc", "Cf"}
    ).strip(" .")
    clean_suffix = "".join(
        ch
        for ch in suffix
        if ch not in "/\\" and unicodedata.category(ch) not in {"Cc", "Cf"}
    )
    clean_suffix = _truncate_utf8(clean_suffix, _MAX_SUFFIX_LEN, _MAX_SUFFIX_LEN * 4)
    tail = f"_clean{clean_suffix}"
    max_stem_chars = max(1, _MAX_SUGGESTED_NAME_LEN - len(tail))
    max_stem_bytes = max(1, _MAX_SUGGESTED_NAME_BYTES - len(tail.encode("utf-8")))
    trimmed = _truncate_utf8(clean_stem, max_stem_chars, max_stem_bytes)
    if not trimmed:
        trimmed = "resume"
    return f"{trimmed}{tail}"


def _handle_check(body: Mapping[str, object], settings_path: Path) -> dict[str, object]:
    """Inspect a single resume file and return its serialized AtsReport."""
    _sweep_stale_staging()
    _check_keys(body, frozenset({"path"}))
    target = _require_existing_file(_require_path(body, "path"), "resume")
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    report = rm_ats_pipeline.build_ats_report(target, cfg)
    return ok_reply(
        {
            "report": dataclasses.asdict(report),
            "settings_warning": warning,
        }
    )


def _handle_diff(body: Mapping[str, object], settings_path: Path) -> dict[str, object]:
    """Compare before/after resume files and return the serialized AtsDiffReport."""
    _sweep_stale_staging()
    _check_keys(body, frozenset({"before", "after"}))
    before_path = _require_existing_file(_require_path(body, "before"), "before")
    after_path = _require_existing_file(_require_path(body, "after"), "after")
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    before_report = rm_ats_pipeline.build_ats_report(before_path, cfg)
    after_report = rm_ats_pipeline.build_ats_report(after_path, cfg)
    diff_report = rm_diff.compare_ats(before_report, after_report)
    return ok_reply(
        {
            "diff": dataclasses.asdict(diff_report),
            "settings_warning": warning,
        }
    )


def _handle_export(
    body: Mapping[str, object], settings_path: Path
) -> dict[str, object]:
    """Render a check or diff report and write it atomically to *output* or a staged temp file."""
    _sweep_stale_staging()
    _check_keys(
        body, frozenset({"mode", "format", "output", "path", "before", "after"})
    )
    mode = body.get("mode")
    if not isinstance(mode, str) or mode not in _EXPORT_MODES:
        raise BadRequest("field 'mode' must be 'check' or 'diff'")
    fmt = body.get("format")
    if not isinstance(fmt, str) or fmt not in _EXPORT_SUFFIXES:
        raise BadRequest("field 'format' must be 'markdown', 'json', or 'text'")
    output_path: Path | None = None
    if body.get("output") is not None:
        output_path = _require_path(body, "output")
        if output_path.is_symlink():
            raise BadRequest("refusing to overwrite symbolic link output path")

    user_settings, _warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    if mode == "check":
        target = _require_existing_file(_require_path(body, "path"), "resume")
        report = rm_ats_pipeline.build_ats_report(target, cfg)
        rendered = rm_report_ats.FORMAT_RENDERERS[fmt](report)
    else:
        before_path = _require_existing_file(_require_path(body, "before"), "before")
        after_path = _require_existing_file(_require_path(body, "after"), "after")
        before_report = rm_ats_pipeline.build_ats_report(before_path, cfg)
        after_report = rm_ats_pipeline.build_ats_report(after_path, cfg)
        diff_report = rm_diff.compare_ats(before_report, after_report)
        rendered = rm_report_diff.DIFF_FORMAT_RENDERERS[fmt](diff_report)

    if output_path is None:
        staged_dir = Path(tempfile.mkdtemp(prefix="export-", dir=_staging_root()))
        output_path = staged_dir / f"{mode}-report{_EXPORT_SUFFIXES[fmt]}"
        try:
            atomic_write.replace_text(output_path, rendered + "\n", mode=0o600)
        except BaseException:
            shutil.rmtree(staged_dir, ignore_errors=True)
            raise
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.replace_text(output_path, rendered + "\n", mode=0o600)
    return ok_reply({"output": str(output_path)})


def _handle_get_settings(
    body: Mapping[str, object], settings_path: Path
) -> dict[str, object]:
    """Return current validated settings, toggleable checks, and any recovery warning."""
    _check_keys(body, frozenset())
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    return ok_reply(
        {
            "settings": user_settings.to_dict(),
            "configurable_checks": _configurable_checks(),
            "warning": warning,
        }
    )


def _handle_save_settings(
    body: Mapping[str, object], settings_path: Path
) -> dict[str, object]:
    """Validate and atomically persist user settings."""
    try:
        validated = rm_settings.validate_user_settings(body)
    except ValueError as exc:
        return error_reply(str(exc), "invalid_settings")
    rm_settings.save_user_settings(settings_path, validated)
    return ok_reply({"settings": validated.to_dict()})


def _handle_selfcheck(
    body: Mapping[str, object], _settings_path: Path
) -> dict[str, object]:
    """Run environment and data-file health checks."""
    _sweep_stale_staging()
    _check_keys(body, frozenset())
    return ok_reply(rm_cli.run_selfcheck())


def _handle_load_sample(
    body: Mapping[str, object], settings_path: Path
) -> dict[str, object]:
    """Run the standard check pipeline on the bundled messy sample resume."""
    _sweep_stale_staging()
    _check_keys(body, frozenset())
    sample_path = _require_existing_file(
        _PROJECT / "samples" / "messy_two_column.pdf", "sample"
    )
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    report = rm_ats_pipeline.build_ats_report(sample_path, cfg)
    return ok_reply(
        {
            "path": str(sample_path),
            "display_name": sample_path.name,
            "report": dataclasses.asdict(report),
            "settings_warning": warning,
        }
    )


def _handle_strip_metadata(
    body: Mapping[str, object], _settings_path: Path
) -> dict[str, object]:
    """Strip document metadata into a staged private temp copy."""
    _sweep_stale_staging()
    _check_keys(body, frozenset({"path"}))
    source = _require_existing_file(_require_path(body, "path"), "resume")
    detected = rm_ingest.detect_format(source)
    suffix = _STRIP_SUFFIXES.get(detected, source.suffix)
    suggested_name = _sanitize_suggested_name(source.stem, suffix)
    staged_dir = Path(tempfile.mkdtemp(prefix="clean-", dir=_staging_root()))
    staged_path = staged_dir / suggested_name
    try:
        stripped_fields = rm_strip_metadata.strip_document_metadata(source, staged_path)
    except rm_pdf_limits.PdfLimitExceeded:
        shutil.rmtree(staged_dir, ignore_errors=True)
        raise
    except ValueError as exc:
        shutil.rmtree(staged_dir, ignore_errors=True)
        return error_reply(str(exc), "strip_error")
    except BaseException:
        shutil.rmtree(staged_dir, ignore_errors=True)
        raise
    return ok_reply(
        {
            "output": str(staged_path),
            "stripped_fields": stripped_fields,
            "suggested_name": suggested_name,
        }
    )


#: Declared action dispatch table.
ACTIONS: Final[dict[str, ActionHandler]] = {
    "check": _handle_check,
    "diff": _handle_diff,
    "export": _handle_export,
    "get-settings": _handle_get_settings,
    "load-sample": _handle_load_sample,
    "save-settings": _handle_save_settings,
    "selfcheck": _handle_selfcheck,
    "strip-metadata": _handle_strip_metadata,
}


def dispatch_action(
    action: str,
    payload: Mapping[str, object],
    *,
    settings_path: Path | None = None,
) -> dict[str, object]:
    """Dispatch *action* with *payload* and return a schema-1 JSON reply dict."""
    handler = ACTIONS.get(action)
    if handler is None:
        return error_reply(f"unknown action: {action!r}", "bad_request")
    resolved_settings = (
        default_settings_path() if settings_path is None else settings_path
    )
    try:
        return handler(payload, resolved_settings)
    except BadRequest as exc:
        return error_reply(str(exc), "bad_request")
    except FileNotFoundError as exc:
        return error_reply(str(exc), "not_found")
    except rm_ingest.IngestError as exc:
        return error_reply(str(exc), "ingest_error")
    except rm_pdf_limits.PdfLimitExceeded as exc:
        return error_reply(str(exc), "pdf_limit_exceeded")
    except rm_data_files.DataFileError as exc:
        return error_reply(str(exc), "data_error")
    except OSError as exc:
        return error_reply(f"I/O error: {exc.strerror or exc}", "io_error")
