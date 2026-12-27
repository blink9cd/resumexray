"""The `[checks]` TOML layer: shipped severities, overridden by the user's own file.

`data/traps.json`, `data/best_practices.json` and `data/typography.json` each
carry a `"checks"` mapping the CHECKOUT ships -- editable only by editing the
checkout itself. This module is the second, user-facing layer on top of that
one: a `[checks.<id>]` table in the user's own TOML file, which `rm_config.
resolve` already pops out of the flat scalar layer and carries on `Effective
Config.check_overrides` (that field's own docstring explains why it cannot be
just another `DEFAULTS` key).

`merge` is the one function this module exists to provide, called once per
check-family loader in `rm_ats_pipeline.py` (traps, typography, best
practices), each with its own SHIPPED mapping but the SAME `overrides` (the
whole `[checks]` table, unfiltered) and the SAME `kinds` (every `ats` check's
declared `BasisKind`, from `data/rule_basis.json` -- a strict superset of any
one family's own checks). Passing the unfiltered `overrides` to every call,
rather than pre-filtering it per family, is deliberate: filtering first would
let an override naming a check id that belongs to NO family at all -- a typo
-- slip through every family's filter unnoticed, which is exactly the
"scoring nothing while looking configured" loophole rule 1 below exists to
close. `merge` itself confines its per-check loop to `shipped`'s own ids, so
an override meant for a DIFFERENT family is simply not iterated here and
raises no error from this call -- it is that other family's call which
applies it.

**Why this module, and not another `parse_severities`/`parse_enabled` pair,
closes the best-practices asymmetry.** `rm_trap_catalog.parse_severities`
and `rm_typography_catalog.parse_enabled` each validate their shipped
file's severities against a hardcoded catalog of check ids. `best_
practices.json` has no such module -- `rm_practices.check` iterates
whatever keys the file happens to carry -- so nothing has ever validated
that every one of its rows carries a real severity; `rm_practices._severity`
silently defaulted a missing one to `Severity.INFO`, which is the same
"quiet way to disable a gate" this whole layer exists to close (a missing
`severity` key on a mechanical-equivalent convention check would leave
`--strict`'s failure set with no error at all). `merge` validates every
`shipped` row's severity itself (rule 3), independent of whether some OTHER
validator already checked it -- redundant for traps/typography (`parse_
severities` already raised first, for a checkout defect), but the first and
only check for best practices, where no catalog module exists to run one
before this. This is deliberate, not an oversight: one validator, called by
every family, is what keeps the three tiers validated alike.

Raises `rm_config.ConfigError` throughout, not `ValueError` -- unlike the
catalogs' `parse_severities`/`parse_enabled`, whose `ValueError` means "this
checkout's own shipped file disagrees with itself" and is deliberately let
through `rm_data_files.reading`'s `DataFileError` wrapper unwrapped as a
different kind of defect. A `ConfigError` here can equally originate from the
user's own `[checks]` table (rules 1, 2, 4) or from a shipped row `merge`
itself is the first to validate (rule 3, for best practices), so one
exception type is used throughout rather than asking every caller to
distinguish which layer was at fault -- `rm_cli.dispatch`
catches it as a usage error, exit 2, alongside every other `ConfigError` this
tool raises.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from .rm_config import ConfigError
from .rm_model_enums import BasisKind, Severity

#: The only two keys a `[checks.<id>]` table may carry (rule 2). There is no
#: per-check flag layer here -- `best_practices.json`'s own extra keys (e.g.
#: `page_count`'s `max_pages`) stay checkout-only, editable by editing the
#: shipped file, exactly as before this layer existed.
_OVERRIDABLE_KEYS = frozenset({"severity", "enabled"})


@dataclass(frozen=True, slots=True)
class CheckSetting:
    """One check's effective severity and enabled state, after both layers merge.

    `basis` is carried alongside the two configurable fields because both
    validation rules below (4 and 5) turn on it, and a consumer rendering
    `--show-config` needs it in the same row without a second
    lookup. `source` is `"config"` when the check's `[checks.<id>]` table was
    present in the user's file AT ALL -- whichever of `severity`/`enabled` it
    set -- and `"default"` otherwise; there is no per-field source, matching
    `EffectiveConfig.sources`' own one-source-per-setting shape.
    """

    severity: Severity
    enabled: bool
    basis: BasisKind
    source: Literal["default", "config"]


def _parsed_severity(check_id: str, raw: object) -> Severity:
    """Validate and parse one check's effective severity, naming it on failure.

    `raw` may be `None` (neither layer supplied a `"severity"` key at all) --
    that is rule 3's "outside `Severity`" case too, not a separate branch:
    `isinstance(None, str)` is false, so it fails the same way a bad string
    would, with the same message.
    """
    if not isinstance(raw, str):
        raise ConfigError(f"check {check_id!r} has no valid 'severity'")
    try:
        return Severity(raw)
    except ValueError as exc:
        raise ConfigError(f"check {check_id!r} has unknown severity {raw!r}") from exc


def _parsed_enabled(check_id: str, raw: object) -> bool:
    """Validate one check's effective `enabled` value; JSON/TOML both carry real booleans."""
    if not isinstance(raw, bool):
        raise ConfigError(
            f"check {check_id!r} has a non-boolean 'enabled' value {raw!r}"
        )
    return raw


def _assert_enabled_is_configurable(check_id: str, basis: BasisKind) -> None:
    """Rule 4: only a `convention` check carries an `enabled` knob at all.

    One function rather than the message written at each site, because
    `merge` reaches this rule from the EFFECTIVE value (either layer) while
    `validate_overrides` reaches it from the override alone -- two callers,
    one sentence, so the two cannot drift into disagreeing about what the
    tool refuses.
    """
    if basis is not BasisKind.CONVENTION:
        raise ConfigError(
            f"check {check_id!r} is graded {basis.value!r}, not 'convention', "
            "so it cannot carry an 'enabled' key: switching it off would hide "
            "the condition rather than configure it"
        )


def _assert_info_is_available(check_id: str, basis: BasisKind) -> None:
    """Rule 5: only a `convention` check may be dropped to `info`.

    Shares its two callers with `_assert_enabled_is_configurable`, for the
    same reason -- and the pair must stay symmetric, since `enabled = false`
    and `severity = "info"` reach the identical exit-code outcome.
    """
    if basis is not BasisKind.CONVENTION:
        raise ConfigError(
            f"check {check_id!r} is graded {basis.value!r}, not 'convention', "
            "so its severity cannot be set to 'info': the condition would "
            "still be present. Choose 'warn' or 'fail' instead -- a "
            f"{basis.value} check cannot be excluded from --strict by "
            "severity or by disabling it."
        )


def validate_overrides(
    overrides: Mapping[str, Mapping[str, object]],
    kinds: Mapping[str, BasisKind],
) -> None:
    """Refuse a user-authored `[checks]` table that no run could honor.

    Every rule here reads the OVERRIDE layer alone, which is what makes it
    runnable without loading any family's shipped `data/*.json`: an id is
    real or not (rule 1), a key is overridable or not (rule 2), and a
    severity the user wrote is parseable and legal for that check's basis
    (rules 3-5). None of those needs a shipped default to answer.

    **That is why this is separable from `merge`, and why it matters.**
    `merge` runs only on the `ats` report path, so before this function
    existed a typo in `[checks]` was silently inert under `quality`,
    `profile`, `match` and `diff` -- the table looked configured, and
    configured nothing. The config file is read by every subcommand, so the
    user who typed the typo is equally likely to meet it from any of them.
    `rm_cli` therefore calls this unconditionally, beside the format
    and `semantic_threshold` checks that are generic for the same reason.

    The rules `merge` keeps are the ones that genuinely need the shipped
    rows: a shipped id with no declared basis, and an EFFECTIVE severity
    that falls back to the shipped default. Those describe a broken
    checkout rather than a user's typo, and only the `ats` path can see
    them.

    Args:
        overrides: `EffectiveConfig.check_overrides`, the whole `[checks]` table.
        kinds: every `ats` check's declared `BasisKind` (`data/rule_basis.json`).

    Raises:
        ConfigError: rules 1-5 as they apply to the override layer.
    """
    unknown = sorted(set(overrides) - set(kinds))
    if unknown:
        raise ConfigError(f"[checks] names unknown check id(s): {unknown}")

    # Sorted, not insertion order: a table with two bad entries must name the
    # same one every run, or the failure reads as flaky.
    for check_id in sorted(overrides):
        override_row = overrides[check_id]
        basis = kinds[check_id]
        extra_keys = sorted(set(override_row) - _OVERRIDABLE_KEYS)
        if extra_keys:
            raise ConfigError(f"[checks.{check_id}] has unknown key(s): {extra_keys}")
        if "enabled" in override_row:
            _assert_enabled_is_configurable(check_id, basis)
            _parsed_enabled(check_id, override_row["enabled"])
        if "severity" in override_row:
            severity = _parsed_severity(check_id, override_row["severity"])
            if severity is Severity.INFO:
                _assert_info_is_available(check_id, basis)


def merge(
    shipped: Mapping[str, Mapping[str, object]],
    overrides: Mapping[str, Mapping[str, object]],
    kinds: Mapping[str, BasisKind],
) -> dict[str, CheckSetting]:
    """Layer the user's `[checks]` table over one family's shipped severities.

    Two layers only, matching this module's docstring: `shipped` (this
    family's `data/*.json` `"checks"` mapping, raw -- not yet parsed to
    `Severity`) is the default, `overrides` (`EffectiveConfig.check_
    overrides`, the WHOLE `[checks]` table, unfiltered) wins where it names
    one of `shipped`'s own ids. `kinds` is every `ats` check's declared
    `BasisKind` (`data/rule_basis.json`), a strict superset of `shipped`'s
    own keys -- it is what rules 4/5 below turn on, and what rule 1 checks
    both `shipped` and `overrides` against, since it is the one mapping wide
    enough to answer "is this check id real at all" regardless of which of
    the three families it belongs to.

    Every rule below already has a precedent in the codebase (this module's
    docstring, and each rule's own note):

    1. An unknown check id is an error, in both directions against `kinds`:
       an override naming a check id `kinds` never declared ("an extra row
       sits in a config scoring nothing while looking configured", matching
       `parse_severities`' refusal of a disagreeing key set), and a shipped
       row whose own id `kinds` never declared (a checkout defect: a check
       with no basis cannot be judged by rules 4/5 at all).
    2. An unknown key inside a check's OVERRIDE table is an error, matching
       `resolve`'s unknown-setting rule -- `shipped`'s own extra keys (e.g.
       `max_pages`) are untouched, since there is no per-check flag layer
       here to validate them against.
    3. A severity outside `Severity` is an error, naming the offending check
       id -- checked on the EFFECTIVE value (override if given, else
       shipped), which is what makes this the validator that closes the
       best-practices asymmetry this module's docstring describes.
    4. `enabled` is accepted -- from EITHER layer -- only where `kinds
       [check_id] is BasisKind.CONVENTION`. `parse_enabled`'s existing rule,
       applied uniformly to the TOML layer AND to a shipped row, since a
       shipped `"enabled"` key on a non-convention check would advertise the
       same non-existent knob a TOML override would.
    5. `severity = "info"`, effective, is refused where `kinds[check_id] is
       not BasisKind.CONVENTION`. `enabled = false` and `severity = "info"`
       reach the same exit-code outcome (`rm_model.counts_as_failure` is
       `outcome is VIOLATED and configured_severity != INFO`), so guarding
       one door and leaving the other open is not a gate. The message names
       the honest alternative: there is no severity or enabled state that
       excludes a non-convention check from `--strict`, because the check
       describes something a parser actually does.

    Args:
        shipped: this family's `data/*.json` `"checks"` mapping.
        overrides: `EffectiveConfig.check_overrides`, unfiltered.
        kinds: every `ats` check's declared `BasisKind`.

    Returns:
        One `CheckSetting` per id in `shipped`.

    Raises:
        ConfigError: any of the five rules above.
    """
    # Rules 1-5 as they read on the OVERRIDE layer. Delegated rather than
    # repeated: `rm_cli` runs the same function on every subcommand,
    # and two copies would let `ats` and `quality` disagree about which
    # `[checks]` tables are legal.
    validate_overrides(overrides, kinds)
    undeclared = sorted(set(shipped) - set(kinds))
    if undeclared:
        raise ConfigError(
            f"check(s) with no declared basis in data/rule_basis.json: {undeclared}"
        )

    result: dict[str, CheckSetting] = {}
    for check_id, shipped_row in shipped.items():
        # A plain index, not `.get`: the `undeclared` check above already
        # proved every id in `shipped` is also in `kinds`, so a KeyError here
        # would mean that guard has a bug, not that this row lacks a basis.
        basis = kinds[check_id]
        override_row = overrides.get(check_id, {})

        severity = _parsed_severity(
            check_id, override_row.get("severity", shipped_row.get("severity"))
        )

        enabled_key_present = "enabled" in override_row or "enabled" in shipped_row
        if enabled_key_present:
            _assert_enabled_is_configurable(check_id, basis)
        enabled = _parsed_enabled(
            check_id, override_row.get("enabled", shipped_row.get("enabled", True))
        )

        if severity is Severity.INFO:
            _assert_info_is_available(check_id, basis)

        result[check_id] = CheckSetting(
            severity=severity,
            enabled=enabled,
            basis=basis,
            source="config" if check_id in overrides else "default",
        )
    return result
