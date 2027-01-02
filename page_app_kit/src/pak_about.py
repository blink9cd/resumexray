"""Optional manifest version and user-local About-box metadata for `page_app_kit`.

`parse_version` validates an optional manifest ``version`` string for
``CFBundleShortVersionString`` (and ``CFBundleVersion`` unless overridden by
``about.toml``). `read_about_plist` reads optional user-local About metadata from
``<home>/.config/page_app_kit/about.toml`` (falling back to
``<home>/.config/menubar_kit/about.toml`` when the kit-specific file is absent) without
following symlinks, mapping ``credit`` and ``build_year`` to
``NSHumanReadableCopyright`` and ``CFBundleVersion``.

Entry point assumptions: `parse_version` requires only `page_app_kit/src/` on
``sys.path``; `read_about_plist` lazily imports `atomic_write` and `app_bundle`
(placed on ``sys.path`` by importing `signed_app`).
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from pak_manifest_extra import ManifestError

__all__ = [
    "ABOUT_RELPATH",
    "FALLBACK_ABOUT_RELPATH",
    "MAX_ABOUT_BYTES",
    "MAX_VERSION_LEN",
    "parse_version",
    "read_about_plist",
]

#: Primary user-local About-box config path relative to the user's home directory.
ABOUT_RELPATH: Final = Path(".config") / "page_app_kit" / "about.toml"
#: Shared fallback About-box config path used by `menubar_kit` builds.
FALLBACK_ABOUT_RELPATH: Final = Path(".config") / "menubar_kit" / "about.toml"
#: Maximum accepted size in bytes for `about.toml`.
MAX_ABOUT_BYTES: Final = 4096
#: Maximum accepted length for a manifest `version` string.
MAX_VERSION_LEN: Final = 32
#: Allowed keys in `about.toml`.
_ABOUT_KEYS: Final = frozenset({"credit", "build_year"})
#: Valid macOS `CFBundleVersion` built from a 4-digit year and optional dotted integers.
_BUILD_YEAR_RE: Final = re.compile(r"^\d{4}(?:\.\d+)*$", re.ASCII)
#: Valid manifest `version` (`CFBundleShortVersionString`/`CFBundleVersion`): dotted digits.
_VERSION_RE: Final = re.compile(r"^[0-9]+(?:\.[0-9]+)*$", re.ASCII)


def parse_version(raw: object) -> str | None:
    """Validate optional manifest `version`; return None when absent."""
    if raw is None:
        return None
    if (
        not isinstance(raw, str)
        or len(raw) > MAX_VERSION_LEN
        or not _VERSION_RE.fullmatch(raw)
    ):
        raise ManifestError(
            "version must be a dotted numeric version string (e.g. '0.1.2')"
        )
    return raw


def _has_control_char(value: str) -> bool:
    """Return True when `value` contains any Unicode control (Cc) or format (Cf) char."""
    return any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in value)


def _validate_credit(value: object) -> str:
    """Validate `about.toml`'s `credit` value; raise `Refused` when malformed."""
    from app_bundle import Refused

    if not isinstance(value, str) or not value.strip() or _has_control_char(value):
        raise Refused(
            "about.toml 'credit' must be a non-empty string with no control characters"
        )
    return value


def _validate_build_year(value: object) -> str:
    """Validate `about.toml`'s `build_year` value; raise `Refused` when malformed."""
    from app_bundle import Refused

    if not isinstance(value, str) or not _BUILD_YEAR_RE.fullmatch(value):
        raise Refused(
            "about.toml 'build_year' must match YYYY or YYYY.N (digits and dots)"
        )
    return value


def _read_first_about_bytes(home: Path) -> tuple[Path, bytes] | None:
    """Read the first existing About config under `home`, refusing symlinks/errors."""
    import atomic_write
    from app_bundle import Refused

    for relpath in (ABOUT_RELPATH, FALLBACK_ABOUT_RELPATH):
        path = home / relpath
        try:
            raw = atomic_write.read_bytes_nofollow(path, max_bytes=MAX_ABOUT_BYTES).data
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise Refused(
                f"could not read about config {path.name} ({type(exc).__name__})"
            ) from None
        return path, raw
    return None


def read_about_plist(home: Path) -> Mapping[str, str]:
    """Read optional About-box Info.plist overrides from user-local `about.toml`.

    Checks `<home>/.config/page_app_kit/about.toml` first and falls back to
    `<home>/.config/menubar_kit/about.toml`. Returns an empty mapping when neither
    exists; rejects symlinks, oversized files, invalid UTF-8/TOML, unknown keys, and
    malformed values with `Refused`.
    """
    from app_bundle import Refused

    loaded = _read_first_about_bytes(home)
    if loaded is None:
        return {}
    path, raw = loaded
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"about config {path.name} must be valid UTF-8") from None
    try:
        parsed = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as exc:
        raise Refused(f"about config {path.name} is invalid TOML: {exc}") from None
    unknown = set(parsed) - _ABOUT_KEYS
    if unknown:
        names = ", ".join(sorted(unknown))
        raise Refused(f"about config {path.name} contains unknown key(s): {names}")
    result: dict[str, str] = {}
    if "credit" in parsed:
        result["NSHumanReadableCopyright"] = _validate_credit(parsed["credit"])
    if "build_year" in parsed:
        result["CFBundleVersion"] = _validate_build_year(parsed["build_year"])
    return result
