"""Private staging directory and filename sanitization helpers for ResumeXray app.

Kept separate from `rma_actions` so `rma_actions` stays well under the file
length cap while isolating POSIX fd-hardening (`fstat`/`fchmod`) and read-only
stale-directory sweeps.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Final

STAGE_TTL_SECONDS: Final = 600.0
_MAX_SUGGESTED_NAME_LEN: Final = 120
_MAX_SUGGESTED_NAME_BYTES: Final = 180
_MAX_SUFFIX_LEN: Final = 16
#: Characters illegal in Windows filenames (superset of POSIX `/`).
_FORBIDDEN_NAME_CHARS: Final = frozenset('<>:"/\\|?*')
#: Windows reserved device names (case-insensitive, matched before the first dot).
_WINDOWS_RESERVED_NAMES: Final = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{n}" for n in range(1, 10)),
        *(f"LPT{n}" for n in range(1, 10)),
    }
)


def fixed_staging_root() -> Path:
    """Return the deterministic per-user staging directory path without creating it."""
    if sys.platform == "win32":
        suffix = ""
    else:  # pragma: only-on posix
        suffix = f"-{os.getuid()}"
    return Path(tempfile.gettempdir()) / f"resumexray-stage{suffix}"


def is_safe_staging_dir(root: Path) -> bool:
    """Return True when *root* is a real, private, user-owned directory."""
    try:
        st = root.lstat()
    except OSError:
        return False
    return (
        not stat.S_ISLNK(st.st_mode)
        and not os.path.isjunction(root)
        and stat.S_ISDIR(st.st_mode)
        and (
            sys.platform == "win32"
            or (st.st_uid == os.getuid() and not (st.st_mode & 0o022))
        )
    )


def _verify_and_harden_staging_dir(root: Path) -> bool:
    """Verify *root* is a safe private directory and harden mode to 0700 without TOCTOU."""
    if sys.platform == "win32":
        return is_safe_staging_dir(root)
    else:  # pragma: only-on posix
        flags = (
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)
        )
        try:
            fd = os.open(root, flags)
        except OSError:
            return False
        try:
            st = os.fstat(fd)
            if (
                not stat.S_ISDIR(st.st_mode)
                or st.st_uid != os.getuid()
                or bool(st.st_mode & 0o022)
            ):
                return False
            os.fchmod(fd, 0o700)
            return True
        except OSError:
            return False
        finally:
            os.close(fd)


def staging_root() -> Path:
    """Return (creating at 0700) a verified app-private staging root directory."""
    root = fixed_staging_root()
    if not root.exists() and not root.is_symlink() and not os.path.isjunction(root):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not _verify_and_harden_staging_dir(root):
        return Path(tempfile.mkdtemp(prefix="resumexray-stage-"))
    return root


def sweep_stale_staging(max_age_seconds: float = STAGE_TTL_SECONDS) -> None:
    """Remove staged entries older than *max_age_seconds* without creating a new root."""
    root = fixed_staging_root()
    if not is_safe_staging_dir(root):
        return
    cutoff = time.time() - max_age_seconds
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for entry in entries:
        try:
            st = entry.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or os.path.isjunction(entry):
            continue
        if st.st_mtime <= cutoff:
            if stat.S_ISDIR(st.st_mode):
                shutil.rmtree(entry, ignore_errors=True)
            else:
                try:
                    entry.unlink(missing_ok=True)
                except OSError:
                    pass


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


def sanitize_suggested_name(stem: str, suffix: str) -> str:
    """Strip control/bidi/Windows-invalid chars, avoid reserved names, and bound length."""
    clean_stem = "".join(
        ch
        for ch in stem
        if ch not in _FORBIDDEN_NAME_CHARS
        and unicodedata.category(ch) not in {"Cc", "Cf"}
    ).strip(" .")
    clean_suffix = "".join(
        ch
        for ch in suffix
        if ch not in _FORBIDDEN_NAME_CHARS
        and unicodedata.category(ch) not in {"Cc", "Cf"}
    )
    clean_suffix = _truncate_utf8(clean_suffix, _MAX_SUFFIX_LEN, _MAX_SUFFIX_LEN * 4)
    tail = f"_clean{clean_suffix}"
    max_stem_chars = max(1, _MAX_SUGGESTED_NAME_LEN - len(tail))
    max_stem_bytes = max(1, _MAX_SUGGESTED_NAME_BYTES - len(tail.encode("utf-8")))
    trimmed = _truncate_utf8(clean_stem, max_stem_chars, max_stem_bytes) or "resume"
    if trimmed.split(".", 1)[0].upper() in _WINDOWS_RESERVED_NAMES:
        trimmed = "resume"
    return f"{trimmed}{tail}"
