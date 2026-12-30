"""Config discovery and three-layer precedence.

Settings resolve through defaults, then a TOML file, then flags, later
overriding earlier. Environment variables are deliberately not a
fourth layer. The resolved record carries the SOURCE of each value, because a
config file makes settings invisible at the call site and "why did it do that?"
is unanswerable without knowing which layer won.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from .rm_model import (
    AtsFinding,
    ConfigValue,
    EffectiveConfig,
    Outcome,
    counts_as_failure,
)

# `CheckSetting` is a TYPE_CHECKING-only import: `rm_check_config` imports
# `ConfigError` from THIS module, so a runtime import here would close that
# into a cycle. `from __future__ import annotations` (below) already makes
# every annotation in this file a lazy string, so the guard costs nothing at
# runtime and mypy still resolves the real type statically -- the same
# pattern `rm_model_config.py` uses for the identical reason (its own
# comment there, and the module layering rule). The dependency runs one way
# only: check-config -> config.
if TYPE_CHECKING:
    from .rm_check_config import CheckSetting


class ConfigError(Exception):
    """A config file is missing, malformed, or names an unknown setting."""


# Built-in defaults, chosen so the tool is useful with no configuration at all.
DEFAULTS: dict[str, object] = {
    "format": "text",
    "min_font_size": 10.0,
    "min_margin_inches": 1.0,
    "strict": False,
}

#: Allowed values for the `format` setting.
SUPPORTED_FORMATS: tuple[str, ...] = ("json", "text", "markdown")

#: Threshold keys that must be positive finite numbers (booleans excluded).
_POSITIVE_FLOAT_KEYS = frozenset({"min_font_size", "min_margin_inches"})


def _validate_setting_value(key: str, value: object, source: str) -> ConfigValue:
    """Validate domain constraints on a single config or flag value."""
    if key == "format":
        if not isinstance(value, str) or value not in SUPPORTED_FORMATS:
            raise ConfigError(
                f"{source}: format must be one of {SUPPORTED_FORMATS}, got {value!r}"
            )
        return value
    if key in _POSITIVE_FLOAT_KEYS:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ConfigError(
                f"{source}: {key} must be a positive finite number, got {value!r}"
            )
        num = float(value)
        if not math.isfinite(num) or num <= 0.0:
            raise ConfigError(
                f"{source}: {key} must be a positive finite number, got {value!r}"
            )
        return num
    return cast(ConfigValue, value)


def default_config() -> EffectiveConfig:
    """Return an `EffectiveConfig` populated strictly from `DEFAULTS`."""
    return resolve({}, None)


def discover_config_path(
    explicit: Path | None,
    cwd: Path,
    env: Mapping[str, str],
    home: Path,
) -> Path | None:
    """Return the config file to use, or None.

    cwd/env/home are arguments rather than reads so the order is testable
    without mutating the host.
    """
    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(f"config file not found: {explicit}")
        return explicit
    candidates = [cwd / "resumexray.toml"]
    xdg = env.get("XDG_CONFIG_HOME")
    if xdg and Path(xdg).is_absolute():
        candidates.append(Path(xdg) / "resumexray" / "config.toml")
    candidates.append(home / ".config" / "resumexray" / "config.toml")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _expected_type(default: object) -> type:
    """Return the type a config-file value must match."""
    return type(default)


def _matches_expected_type(value: object, expected: type) -> bool:
    """True when `value` is a legitimate TOML rendering of `expected`.

    Two guards a bare `isinstance` check would miss:
    `bool` is a subclass of `int` in Python, so `True`/`False` must never
    satisfy a non-bool expectation (and must never be accepted FOR a
    non-bool expectation via a `isinstance(value, (int, float))`-style
    check either) -- checked first, unconditionally. And a `float`-typed
    setting also accepts a bare TOML integer literal (`9` as well as
    `9.0`): TOML's own int/float distinction is a formatting choice a user
    should not have to get right for a plain numeric threshold, not a
    semantic one.
    """
    if isinstance(value, bool):
        return expected is bool
    if expected is float:
        return isinstance(value, int | float)
    return isinstance(value, expected)


def _validated_checks_table(
    raw: object, config_path: Path
) -> dict[str, dict[str, object]]:
    """Validate the popped `checks` value's SHAPE: a table of tables.

    Only shape -- `checks` itself must be a table, and every value inside it
    must also be a table. Catalog-aware validation (does this check id
    exist, is `"severity"` one this tool defines, ...) is deliberately NOT
    done here: `resolve` has no access to the shipped `data/*.json` files or
    `data/rule_basis.json` that validation needs, so it runs later, in
    `rm_check_config.merge` (this function's own module docstring, and
    `EffectiveConfig.check_overrides`'s).
    """
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: checks must be a table, got {raw!r}")
    validated: dict[str, dict[str, object]] = {}
    for check_id, row in raw.items():
        if not isinstance(row, dict):
            raise ConfigError(
                f"{config_path}: checks.{check_id} must be a table, "
                f"got {type(row).__name__} ({row!r})"
            )
        validated[check_id] = row
    return validated


def resolve(
    flags: Mapping[str, object],
    config_path: Path | None,
    *,
    defaults: Mapping[str, object] = DEFAULTS,
) -> EffectiveConfig:
    """Merge the three layers and record where each winning value came from."""
    # defaults/flags are typed Mapping[str, object] at this boundary (argparse's
    # Namespace and our own DEFAULTS both erase to that), but every value they
    # actually carry is a TOML/CLI scalar -- exactly ConfigValue's shape. The cast
    # documents that narrowing instead of silently relying on dict's runtime
    # laxity.
    values: dict[str, ConfigValue] = {
        key: cast(ConfigValue, value) for key, value in defaults.items()
    }
    sources: dict[str, Literal["default", "config", "flag"]] = {
        key: "default" for key in defaults
    }
    check_overrides: dict[str, dict[str, object]] = {}

    if config_path is not None:
        try:
            loaded = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"cannot read config {config_path}: {exc}") from exc
        # `checks` is intercepted BEFORE the scalar loop below, not added to
        # DEFAULTS: its value is a table, and both that loop and
        # `_matches_expected_type` handle scalars only (this function's own
        # `_validated_checks_table` docstring).
        if "checks" in loaded:
            check_overrides = _validated_checks_table(loaded.pop("checks"), config_path)
        for key, value in loaded.items():
            if key not in defaults:
                raise ConfigError(f"unknown setting in {config_path}: {key}")
            expected = _expected_type(defaults[key])
            if not _matches_expected_type(value, expected):
                raise ConfigError(
                    f"{config_path}: {key} must be a {expected.__name__}, "
                    f"got {type(value).__name__} ({value!r})"
                )
            # A TOML integer legitimately satisfying a float setting is
            # normalized here, once, so every downstream reader sees a real
            # float regardless of whether the file wrote `9` or `9.0`.
            normalized = float(value) if expected is float else value
            values[key] = _validate_setting_value(key, normalized, str(config_path))
            sources[key] = "config"

    for key, value in flags.items():
        # argparse hands unset options through as None; that is "unset", not a
        # value. Every boolean option is declared action="store_true", default=None
        # for exactly this reason -- bare store_true's False-when-unset would be
        # indistinguishable from a deliberate False and would always win here.
        if value is None or key not in defaults:
            continue
        values[key] = _validate_setting_value(key, value, "CLI flag")
        sources[key] = "flag"

    return EffectiveConfig(
        values=values,
        sources=sources,
        # EffectiveConfig.config_path is str | None (JSON-round-trip friendly per
        # rm_model); this is the one place a Path is serialized down to that.
        config_path=str(config_path) if config_path is not None else None,
        check_overrides=check_overrides,
    )


def _not_gating(setting: CheckSetting) -> bool:
    """True when `setting`'s check could not reach `--strict`'s failure set.

    Modeled with a SYNTHETIC `AtsFinding` rather than re-deriving the rule
    inline: `Outcome.VIOLATED` for an enabled check (the worst case a real
    violation could reach), `Outcome.DISABLED` for a disabled one -- handed
    to `rm_model.counts_as_failure`, documented as the one sanctioned place
    that combination is computed.
    """
    outcome = Outcome.VIOLATED if setting.enabled else Outcome.DISABLED
    finding = AtsFinding(
        check_id="",
        configured_severity=setting.severity,
        message="",
        suggestion="",
        outcome=outcome,
    )
    return not counts_as_failure(finding)


def _check_rows(checks: Mapping[str, CheckSetting]) -> list[str]:
    """Render the `checks (N):` header and one aligned row per check id, sorted."""
    id_width = max(len(check_id) for check_id in checks)
    severity_width = max(len(setting.severity.value) for setting in checks.values())
    basis_width = max(len(setting.basis.value) for setting in checks.values())
    lines = [f"checks ({len(checks)}):"]
    for check_id in sorted(checks):
        setting = checks[check_id]
        enabled = "enabled" if setting.enabled else "disabled"
        marker = "   not gating" if _not_gating(setting) else ""
        lines.append(
            f"  {check_id:<{id_width}}  {setting.severity.value:<{severity_width}}  "
            f"{enabled:<8}  {setting.basis.value:<{basis_width}}  "
            f"[{setting.source}]{marker}"
        )
    return lines


def render_show_config(
    cfg: EffectiveConfig, checks: Mapping[str, CheckSetting] | None = None
) -> str:
    """Render every effective setting, plus (when given) every check's effective grading.

    `checks` is `rm_check_config.CheckSetting` per check id, passed in as
    its own argument rather than carried on `EffectiveConfig` (this file's
    `TYPE_CHECKING` guard above is why: this module must not import
    `rm_check_config` at runtime). `None` (the default) renders the scalar
    block alone; passing a resolved check table appends the check-grading
    block.
    """
    width = max(len(key) for key in cfg.values)
    lines = [f"config file: {cfg.config_path or '(none found)'}", ""]
    lines.extend(
        f"  {key:<{width}}  {cfg.values[key]!r:>12}  [{cfg.sources[key]}]"
        for key in sorted(cfg.values)
    )
    # Truthy, not `is not None`, deliberately: an EMPTY mapping is treated
    # the same as `None` (no block rendered) rather than reaching
    # `_check_rows`, whose `max()` calls would raise on an empty sequence.
    # `ats` never actually passes an empty dict (`effective_checks` always
    # returns every cataloged id), so the two cases coincide in practice; this
    # keeps the coincidence from becoming a crash if that ever changes.
    if checks:
        lines.append("")
        lines.extend(_check_rows(checks))
    return "\n".join(lines)
