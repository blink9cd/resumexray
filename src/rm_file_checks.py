"""File-level checks: file size caps (`file_size`) and filename hygiene (`filename_hygiene`).

Pure functions registered in `rm_practices._CHECKS` and driven by
`data/best_practices.json`. Both read `RawParse.file_size_bytes` and
`RawParse.file_name` (populated by `rm_ingest.ingest` for on-disk files,
and `None` for raw pasted text, where both checks abstain honestly).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from .rm_model import AtsFinding, Outcome, RawParse, SectionSpan, Severity

#: Bytes in one mebibyte (2^20).
_BYTES_PER_MB = 1024 * 1024

#: Default portal file-size thresholds in MB.
_DEFAULT_WARN_MB = 2.0
_DEFAULT_FAIL_MB = 5.0

#: Characters in a filename stem that cause URL-encoding or portal upload issues.
_SPECIAL_CHARS = frozenset("()#%&@!+=$^[]{}~`;,'?*\"<>|:")

#: Tokens that carry no identifying candidate name on their own.
_GENERIC_TOKENS = frozenset(
    {
        "resume",
        "cv",
        "curriculum",
        "vitae",
        "document",
        "doc",
        "untitled",
        "final",
        "copy",
        "new",
        "updated",
        "latest",
        "draft",
        "version",
        "file",
    }
)

#: Clutter tokens that signal an unpolished draft or duplicate filename.
_CLUTTER_TOKENS = frozenset({"final", "copy"})

#: Pattern splitting a filename stem into Unicode alphanumeric tokens.
_TOKEN_SPLIT = re.compile(r"[\W_]+")

_FILENAME_SUGGESTION = (
    "Rename to a clean pattern such as FirstName_LastName_Resume.pdf "
    "using letters, digits, hyphens, or underscores."
)


def _float_option(cfg: Mapping[str, object], key: str, default: float) -> float:
    """Read a numeric threshold option from a check config mapping."""
    raw = cfg.get(key, default)
    assert isinstance(raw, int | float) and not isinstance(raw, bool)
    return float(raw)


def check_file_size(
    parsed: RawParse,
    _spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    """Check whether the resume file fits within typical ATS portal size limits."""
    size_bytes = parsed.file_size_bytes
    if size_bytes is None:
        return AtsFinding(
            "file_size",
            severity,
            "File size could not be measured (no file on disk).",
            "",
            Outcome.NOT_MEASURED,
        )
    warn_mb = _float_option(cfg, "warn_mb", _DEFAULT_WARN_MB)
    fail_mb = _float_option(cfg, "fail_mb", _DEFAULT_FAIL_MB)
    actual_mb = size_bytes / _BYTES_PER_MB
    observed_mb = round(actual_mb, 2)
    if observed_mb > fail_mb:
        return AtsFinding(
            "file_size",
            Severity.FAIL,
            f"File size is {observed_mb:.2f} MB, exceeding the {fail_mb:.1f} MB "
            "hard limit enforced by many application portals.",
            f"Compress embedded images or export a text-based PDF/DOCX under {warn_mb:.1f} MB.",
            Outcome.VIOLATED,
            observed=observed_mb,
            threshold=fail_mb,
            unit="MB",
            comparison="<=",
        )
    if observed_mb > warn_mb:
        return AtsFinding(
            "file_size",
            severity,
            f"File size is {observed_mb:.2f} MB, above the {warn_mb:.1f} MB "
            "portal warning threshold (many Workday/Greenhouse portals cap at 2-5 MB).",
            f"Compress images or re-export without bloated fonts to stay under {warn_mb:.1f} MB.",
            Outcome.VIOLATED,
            observed=observed_mb,
            threshold=warn_mb,
            unit="MB",
            comparison="<=",
        )
    return AtsFinding(
        "file_size",
        Severity.INFO,
        f"File size is {observed_mb:.2f} MB, within the {warn_mb:.1f} MB portal limit.",
        "",
        Outcome.CLEAN,
        observed=observed_mb,
        threshold=warn_mb,
        unit="MB",
        comparison="<=",
    )


def _filename_issues(filename: str) -> list[str]:
    """Return human-readable hygiene issues found in *filename* (empty when clean)."""
    stem = Path(filename).stem
    issues: list[str] = []
    if any(ch.isspace() or ch in _SPECIAL_CHARS for ch in stem):
        issues.append("contains spaces or special characters")
    tokens = [tok for tok in _TOKEN_SPLIT.split(stem.casefold()) if tok]
    if any(tok in _CLUTTER_TOKENS for tok in tokens):
        issues.append("contains draft/copy clutter (such as 'final' or 'copy')")
    meaningful = [
        tok for tok in tokens if tok not in _GENERIC_TOKENS and not tok.isdigit()
    ]
    if not meaningful:
        issues.append("uses a generic filename without a candidate name")
    return issues


def check_filename_hygiene(
    parsed: RawParse,
    _spans: Sequence[SectionSpan],
    _cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    """Flag generic or messy resume filenames and suggest a clean naming pattern."""
    file_name = parsed.file_name
    if file_name is None:
        return AtsFinding(
            "filename_hygiene",
            severity,
            "Filename could not be measured (no file on disk).",
            "",
            Outcome.NOT_MEASURED,
        )
    issues = _filename_issues(file_name)
    if issues:
        return AtsFinding(
            "filename_hygiene",
            severity,
            f'Filename "{file_name}" {"; ".join(issues)}.',
            _FILENAME_SUGGESTION,
            Outcome.VIOLATED,
        )
    return AtsFinding(
        "filename_hygiene",
        Severity.INFO,
        f'Filename "{file_name}" follows clean naming conventions.',
        "",
        Outcome.CLEAN,
    )
