"""Backend action handlers for ResumeXray's PageAppLive desktop app."""

from __future__ import annotations

import dataclasses
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath
from typing import Final

_HERE = Path(__file__).resolve().parent
_PROJECT = _HERE.parents[2]
for _p in (str(_HERE), str(_PROJECT)):
    if _p not in sys.path:  # pragma: no cover - idempotent bootstrap insert
        sys.path.insert(0, _p)

import rma_preview  # noqa: E402 - sibling src/ inserted above
import rma_staging  # noqa: E402 - sibling src/ inserted above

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

#: Envelope schema version required by PageAppCore's ReplyShaper.
ENVELOPE_SCHEMA: Final = 1

_EXPORT_SUFFIXES: Final[dict[str, str]] = {
    "markdown": ".md",
    "json": ".json",
    "text": ".txt",
}
_EXPORT_MODES: Final = frozenset({"check", "diff"})
_STRIP_SUFFIXES: Final[dict[str, str]] = {"pdf": ".pdf", "docx": ".docx"}

# Re-exported for compatibility with tests that patch or call these helpers.
_is_safe_staging_dir = rma_staging.is_safe_staging_dir
_staging_root = rma_staging.staging_root
_sweep_stale_staging = rma_staging.sweep_stale_staging
_sanitize_suggested_name = rma_staging.sanitize_suggested_name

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
        return Path.home() / "Library/Application Support/ResumeXray/settings.json"
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return (Path(appdata) if appdata else Path.home()) / "ResumeXray/settings.json"
    raw_xdg = os.environ.get("XDG_CONFIG_HOME", "")
    xdg_base = (
        Path(raw_xdg)
        if (raw_xdg and PurePosixPath(raw_xdg).is_absolute())
        else Path.home() / ".config"
    )
    return xdg_base / "resumexray/settings.json"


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
            "document_preview": rma_preview.build_document_preview(
                target, report.source_format
            ),
            "settings_warning": warning,
        }
    )


def _diff_reply(
    before_path: Path,
    after_path: Path,
    settings_path: Path,
    *,
    include_paths: bool = False,
) -> dict[str, object]:
    """Compare *before_path* and *after_path* and build the schema-1 diff reply."""
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    before_r = rm_ats_pipeline.build_ats_report(before_path, cfg)
    after_r = rm_ats_pipeline.build_ats_report(after_path, cfg)
    data: dict[str, object] = {
        "diff": dataclasses.asdict(rm_diff.compare_ats(before_r, after_r)),
        **rma_preview.build_compare_preview_fields(
            before_path, before_r, after_path, after_r
        ),
        "settings_warning": warning,
    }
    if include_paths:
        data["mode"] = "diff"
        data["before_path"] = str(before_path)
        data["after_path"] = str(after_path)
    return ok_reply(data)


def _handle_diff(body: Mapping[str, object], settings_path: Path) -> dict[str, object]:
    """Compare before/after resume files and return the serialized AtsDiffReport."""
    _sweep_stale_staging()
    _check_keys(body, frozenset({"before", "after"}))
    before_path = _require_existing_file(_require_path(body, "before"), "before")
    after_path = _require_existing_file(_require_path(body, "after"), "after")
    return _diff_reply(before_path, after_path, settings_path)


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
        if output_path.is_symlink() or os.path.isjunction(output_path):
            raise BadRequest(
                "refusing to overwrite symbolic link or junction output path"
            )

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


_SAMPLES = frozenset(
    {
        "alex_rivera_resume.pdf",
        "messy_two_column.pdf",
        "two_page_resume.pdf",
        "clean_single.pdf",
        "two_column_resume.docx",
        "draft_resume.docx",
        "plain_resume.txt",
    }
)
_COMPARE_SAMPLES: Final[dict[str, tuple[str, str]]] = {
    "compare_docx_vs_pdf": ("draft_resume.docx", "clean_single.pdf"),
    "compare_messy_to_clean_pdf": ("messy_two_column.pdf", "alex_rivera_resume.pdf"),
    "compare_pdf_vs_txt": ("alex_rivera_resume.pdf", "pasted_resume.txt"),
}


def _handle_load_sample(
    body: Mapping[str, object], settings_path: Path
) -> dict[str, object]:
    """Run check or compare on a bundled synthetic sample."""
    _sweep_stale_staging()
    _check_keys(body, frozenset({"sample"}))
    sample = body.get("sample", "messy_two_column.pdf")
    if not isinstance(sample, str) or sample not in _SAMPLES | _COMPARE_SAMPLES.keys():
        raise BadRequest("field 'sample' must be a bundled sample name")
    samples_dir = _PROJECT / "samples"
    if sample in _COMPARE_SAMPLES:
        b_name, a_name = _COMPARE_SAMPLES[sample]
        before = _require_existing_file(samples_dir / b_name, "before")
        after = _require_existing_file(samples_dir / a_name, "after")
        return _diff_reply(before, after, settings_path, include_paths=True)
    user_settings, warning = rm_settings.load_user_settings(settings_path)
    cfg = user_settings.to_effective_config(config_path=str(settings_path))
    sample_path = _require_existing_file(samples_dir / sample, "sample")
    report = rm_ats_pipeline.build_ats_report(sample_path, cfg)
    return ok_reply(
        {
            "path": str(sample_path),
            "display_name": sample_path.name,
            "report": dataclasses.asdict(report),
            "document_preview": rma_preview.build_document_preview(
                sample_path, report.source_format
            ),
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
