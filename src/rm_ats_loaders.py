"""The `ats` check-configuration loaders: each shipped data file, merged with the user's `[checks]`.

Split out of `rm_ats_pipeline` when the two-engine trap's wiring took that
module past the repo-wide 500-line cap, along the seam
its own docstring already drew: the pipeline COMPOSES pure stages, and these
six functions are the one place it READS a file to do so -- `data/sections.
json` for the section recognizer, and the four check-configuration files
(`best_practices.json`, `traps.json`, `typography.json`, and, through
`rm_rule_basis`, `rule_basis.json`) layered with the user's `[checks]` table
via `rm_check_config.merge`. Nothing here decides a verdict; each function
returns the argument a pure stage takes.

Names are public here, unlike the private aliases they carried while they
lived beside their only reader -- the same reasoning `rm_trap_catalog`
records for its own: a module whose whole purpose is to be imported should
not export underscore names.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import cast

from . import (
    rm_check_config,
    rm_data_files,
    rm_rule_basis,
    rm_trap_catalog,
    rm_typography_catalog,
)
from .rm_model import Severity

#: `EffectiveConfig.check_overrides`'s own shape -- the WHOLE `[checks]`
#: table, unfiltered. Named here rather than spelled out at every one of the
#: five `load_*` call sites below, each of which passes it straight through
#: to `rm_check_config.merge` (that function's own docstring explains why
#: passing it unfiltered, rather than pre-scoping it per family, is what
#: keeps a typo'd check id from slipping past every family's filter unnoticed).
type CheckOverrides = Mapping[str, Mapping[str, object]]


def load_section_data() -> tuple[dict[str, list[str]], list[str], int]:
    """Load `data/sections.json`'s canonical mapping, bullet markers and indent floor."""
    with rm_data_files.reading("sections.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return (
            payload["canonical"],
            payload["bullet_markers"],
            payload["bullet_indent_min_spaces"],
        )


def _validate_positive_number(
    check_id: str, key: str, raw: object, *, integer_only: bool = False
) -> None:
    """Validate that a numeric option in `best_practices.json` is positive and finite."""
    if isinstance(raw, bool):
        raise ValueError(f"{check_id}.{key} must be a positive number, got {raw!r}")
    if integer_only:
        if not isinstance(raw, int) or raw <= 0:
            raise ValueError(
                f"{check_id}.{key} must be a positive integer, got {raw!r}"
            )
        return
    if not isinstance(raw, int | float) or not math.isfinite(raw) or raw <= 0.0:
        raise ValueError(
            f"{check_id}.{key} must be a positive finite number, got {raw!r}"
        )


def _validate_practice_options(raw_checks: Mapping[str, Mapping[str, object]]) -> None:
    """Validate numeric thresholds in `data/best_practices.json` rows."""
    page_row = raw_checks.get("page_count")
    if isinstance(page_row, Mapping) and "max_pages" in page_row:
        _validate_positive_number(
            "page_count", "max_pages", page_row["max_pages"], integer_only=True
        )
    size_row = raw_checks.get("file_size")
    if isinstance(size_row, Mapping):
        for key in ("warn_mb", "fail_mb"):
            if key in size_row:
                _validate_positive_number("file_size", key, size_row[key])
        if "warn_mb" in size_row and "fail_mb" in size_row:
            warn_mb = cast(int | float, size_row["warn_mb"])
            fail_mb = cast(int | float, size_row["fail_mb"])
            if float(warn_mb) > float(fail_mb):
                raise ValueError(
                    f"file_size.warn_mb ({warn_mb}) must not exceed "
                    f"file_size.fail_mb ({fail_mb})"
                )


def load_best_practices_checks(
    overrides: CheckOverrides,
) -> dict[str, dict[str, object]]:
    """Load `data/best_practices.json`'s checks, merged with the user's `[checks]` table.

    Unlike traps/typography, best practices has no catalog module: `rm_practices.check`
    iterates whatever keys the file happens to carry, so
    nothing validated a shipped row's severity before `rm_check_config.merge`
    landed (that function's own docstring names the asymmetry this closes).
    `merge` is therefore this family's ONLY validator, not a second one
    layered atop an existing `parse_severities` call.

    Every OTHER key in a shipped row (`page_count`'s own `max_pages`, in
    particular) survives untouched: `merge` only understands `severity`/
    `enabled` (there is no per-check flag layer in the TOML surface), so this
    function starts from each row's own shipped table and overwrites just
    those two fields with the merged, validated result -- `rm_practices.
    check`'s `_severity` reads `"severity"` from what this returns and can
    now assume it is always present and valid, closing the branch that used
    to default a missing one to `Severity.INFO`.
    """
    with rm_data_files.reading("best_practices.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = cast(dict[str, dict[str, object]], payload["checks"])
        _validate_practice_options(raw_checks)
        kinds = rm_rule_basis.check_kinds()
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return {
            check_id: {
                **raw_checks[check_id],
                "severity": setting.severity.value,
                "enabled": setting.enabled,
            }
            for check_id, setting in merged.items()
        }


def load_trap_severities(overrides: CheckOverrides) -> dict[str, Severity]:
    """Load `data/traps.json` into one severity per cataloged trap, merged with `overrides`.

    `rm_trap_catalog.parse_severities` still validates the shipped file's
    key set against the fixed `TRAPS` catalog first (unchanged from
    before this layer existed) -- `rm_check_config.merge` has no notion of
    that catalog, only of `shipped`'s own keys, so this call is what
    catches a shipped file that has drifted from the checked-in catalog.
    `merge` then layers `overrides` on top and re-validates severities
    itself, redundantly for this family (`rm_check_config`'s own docstring
    explains why that redundancy is deliberate).
    """
    with rm_data_files.reading("traps.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = payload["checks"]
        rm_trap_catalog.parse_severities(raw_checks)
        kinds = rm_rule_basis.check_kinds()
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return {check_id: setting.severity for check_id, setting in merged.items()}


def load_trap_enabled(overrides: CheckOverrides) -> dict[str, bool]:
    """Load which traps are switched on, shipped default merged with `overrides`.

    Reads BOTH shipped files, because whether a trap may be switched off at
    all depends on the `kind` `data/rule_basis.json` grades it -- only a
    `convention` may be. `rm_trap_catalog.parse_enabled` still validates
    the SHIPPED file's own `enabled` keys against that rule first (unchanged
    from before this layer existed); `rm_check_config.merge` then applies
    the same rule to `overrides` too, and returns the effective value either
    layer won.

    The coupling is worth naming: `rule_basis.json` stopped being purely
    documentation when this landed. Re-grading a check's `kind` now changes
    what a user is allowed to turn off.
    """
    with rm_data_files.reading("traps.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = payload["checks"]
        kinds = rm_rule_basis.check_kinds()
        rm_trap_catalog.parse_enabled(raw_checks, kinds)
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return {check_id: setting.enabled for check_id, setting in merged.items()}


def load_typography_severities(overrides: CheckOverrides) -> dict[str, Severity]:
    """Load `data/typography.json` into one severity per check, merged with `overrides`.

    The typography-side twin of `_load_trap_severities`; see that function's
    docstring for why the catalog call and the `merge` call are both
    needed rather than either alone.
    """
    with rm_data_files.reading("typography.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = payload["checks"]
        rm_typography_catalog.parse_severities(raw_checks)
        kinds = rm_rule_basis.check_kinds()
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return {check_id: setting.severity for check_id, setting in merged.items()}


def load_typography_enabled(overrides: CheckOverrides) -> dict[str, bool]:
    """Load which typography checks are switched on, merged with `overrides`.

    The typography-side twin of `_load_trap_enabled`; see that function's
    docstring for why both the catalog call and the `merge` call run.
    """
    with rm_data_files.reading("typography.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = payload["checks"]
        kinds = rm_rule_basis.check_kinds()
        rm_typography_catalog.parse_enabled(raw_checks, kinds)
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return {check_id: setting.enabled for check_id, setting in merged.items()}
