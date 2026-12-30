"""Atomic local JSON persistence and validation for ResumeXray user settings.

Settings are stored in a user-local JSON file written atomically with mode
`0600` (via `atomic_write`). Corrupt, truncated, or hand-edited
files with invalid values never crash startup: `load_user_settings` recovers
cleanly to `UserSettings.defaults()` alongside a human-readable warning string.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from . import rm_config, rm_rule_basis
from .rm_model import BasisKind, ConfigValue, EffectiveConfig

# Resolve the vendored atomic_write library at one fixed place under the project root.
sys.path.append(str(Path(__file__).resolve().parent.parent / "atomic_write"))

import atomic_write  # noqa: E402 - resolved via bounded sys.path search above

#: Permitted top-level keys in the persisted user settings JSON file.
_ALLOWED_KEYS = frozenset({"min_font_size", "min_margin_inches", "disabled_checks"})

#: File permission mode for persisted local settings (owner read/write only).
_SETTINGS_MODE = 0o600


@dataclass(frozen=True, slots=True)
class UserSettings:
    """Validated user preferences persisted locally as JSON."""

    min_font_size: float = 10.0
    min_margin_inches: float = 1.0
    disabled_checks: tuple[str, ...] = ()

    @classmethod
    def defaults(cls) -> UserSettings:
        """Return default settings derived from `rm_config.DEFAULTS`."""
        return cls(
            min_font_size=float(rm_config.DEFAULTS["min_font_size"]),  # type: ignore[arg-type]
            min_margin_inches=float(rm_config.DEFAULTS["min_margin_inches"]),  # type: ignore[arg-type]
            disabled_checks=(),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize settings into a JSON-ready dictionary."""
        return {
            "min_font_size": self.min_font_size,
            "min_margin_inches": self.min_margin_inches,
            "disabled_checks": list(self.disabled_checks),
        }

    def to_effective_config(
        self,
        *,
        config_path: str | None = None,
        flags: Mapping[str, object] | None = None,
    ) -> EffectiveConfig:
        """Convert settings into an `EffectiveConfig` accepted by `build_ats_report`."""
        values: dict[str, ConfigValue] = {
            "format": str(rm_config.DEFAULTS["format"]),
            "min_font_size": self.min_font_size,
            "min_margin_inches": self.min_margin_inches,
            "strict": bool(rm_config.DEFAULTS["strict"]),
        }
        sources: dict[str, Literal["default", "config", "flag"]] = {
            "format": "default",
            "min_font_size": "config",
            "min_margin_inches": "config",
            "strict": "default",
        }
        if flags:
            for key, value in flags.items():
                if value is None or key not in values:
                    continue
                values[key] = rm_config._validate_setting_value(key, value, "CLI flag")
                sources[key] = "flag"
        overrides: dict[str, dict[str, object]] = {
            check_id: {"enabled": False} for check_id in self.disabled_checks
        }
        return EffectiveConfig(
            values=values,
            sources=sources,
            config_path=config_path,
            check_overrides=overrides,
        )


def configurable_check_ids() -> tuple[str, ...]:
    """Return sorted check IDs that may be toggled off (`convention` basis only)."""
    kinds = rm_rule_basis.check_kinds()
    return tuple(
        sorted(
            check_id for check_id, kind in kinds.items() if kind is BasisKind.CONVENTION
        )
    )


def _validate_positive_float(name: str, raw: object) -> float:
    """Validate that `raw` is a positive finite number (rejecting booleans)."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise ValueError(f"{name} must be a positive number, got {raw!r}")
    value = float(raw)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be positive and finite, got {raw!r}")
    return value


def _validate_disabled_checks(raw: object) -> tuple[str, ...]:
    """Validate `disabled_checks` against known `convention` check IDs."""
    if not isinstance(raw, list | tuple):
        raise ValueError("disabled_checks must be a list of check IDs")
    kinds = rm_rule_basis.check_kinds()
    cleaned: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"disabled_checks entry must be a string, got {item!r}")
        if item not in kinds:
            raise ValueError(f"unknown check id in disabled_checks: {item!r}")
        if kinds[item] is not BasisKind.CONVENTION:
            raise ValueError(
                f"check {item!r} is {kinds[item].value!r} and cannot be disabled"
            )
        cleaned.add(item)
    return tuple(sorted(cleaned))


def validate_user_settings(raw: Mapping[str, object]) -> UserSettings:
    """Validate a raw mapping into a `UserSettings` instance or raise `ValueError`."""
    unknown = sorted(set(raw) - _ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"unknown settings key(s): {', '.join(unknown)}")
    defaults = UserSettings.defaults()
    min_font = (
        _validate_positive_float("min_font_size", raw["min_font_size"])
        if "min_font_size" in raw
        else defaults.min_font_size
    )
    min_margin = (
        _validate_positive_float("min_margin_inches", raw["min_margin_inches"])
        if "min_margin_inches" in raw
        else defaults.min_margin_inches
    )
    disabled: tuple[str, ...] = (
        _validate_disabled_checks(raw["disabled_checks"])
        if "disabled_checks" in raw
        else defaults.disabled_checks
    )
    return UserSettings(
        min_font_size=min_font,
        min_margin_inches=min_margin,
        disabled_checks=disabled,
    )


def load_user_settings(path: Path) -> tuple[UserSettings, str | None]:
    """Load and validate user settings from `path`, recovering to defaults on error.

    Returns `(settings, warning)`. When `path` does not exist, returns
    `(UserSettings.defaults(), None)`. On unreadable, corrupt, or invalid
    content, returns `(UserSettings.defaults(), warning_message)`.
    """
    try:
        read_result = atomic_write.read_bytes_nofollow(path, max_bytes=64 * 1024)
        payload = json.loads(read_result.data.decode("utf-8"))
    except FileNotFoundError:
        return UserSettings.defaults(), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        return (
            UserSettings.defaults(),
            f"Settings file {path.name} could not be read ({exc}); using defaults.",
        )
    if not isinstance(payload, dict):
        return (
            UserSettings.defaults(),
            f"Settings file {path.name} must contain a JSON object; using defaults.",
        )
    try:
        return validate_user_settings(payload), None
    except ValueError as exc:
        return (
            UserSettings.defaults(),
            f"Settings file {path.name} has invalid values ({exc}); using defaults.",
        )


def replace_bytes(path: Path, payload: bytes, *, mode: int = _SETTINGS_MODE) -> None:
    """Atomically write *payload* to *path* with fsync and restrictive permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write.replace_bytes(path, payload, mode=mode)


def save_user_settings(path: Path, settings: UserSettings) -> None:
    """Validate and atomically write `settings` to `path` with mode `0600`."""
    validated = validate_user_settings(settings.to_dict())
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(validated.to_dict(), indent=2) + "\n"
    atomic_write.replace_text(path, rendered, mode=_SETTINGS_MODE)
