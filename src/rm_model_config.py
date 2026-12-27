"""Configuration and ATS diff data models.

Defines `EffectiveConfig` for three-layer configuration resolution and the
ATS comparison dataclasses (`FormatOnlyCheck`, `CheckMovement`,
`SectionWordDelta`). Every dataclass is `frozen=True, slots=True`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .rm_model_ats import AtsFinding

#: A resolved config value is always a scalar drawn from TOML or a CLI flag.
type ConfigValue = str | int | float | bool | None


@dataclass(frozen=True, slots=True)
class EffectiveConfig:
    """Every setting the tool resolved, and which layer each came from.

    `sources` values are one of the three precedence layers; `config_path` is
    `None` when no config file was found. `check_overrides` carries the raw
    `[checks]` table (`{check_id: {"severity": ..., "enabled": ...}}`) for
    catalog-aware validation by `rm_check_config.merge`.
    """

    values: dict[str, ConfigValue]
    sources: dict[str, Literal["default", "config", "flag"]]
    config_path: str | None
    check_overrides: dict[str, dict[str, object]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FormatOnlyCheck:
    """An ATS check the roster answers on one side's format and not the other's.

    `side` is `"before"` or `"after"`, the side the check could be measured on,
    and `source_format` is that side's format.
    """

    check_id: str
    side: str
    source_format: str


#: Direction a shared ATS check moved between `before` and `after`.
type MovementDirection = Literal["fixed", "regressed", "worse", "improved", "changed"]


@dataclass(frozen=True, slots=True)
class CheckMovement:
    """An ATS check measured on both sides whose outcome or severity differs.

    Both findings are carried so renderers and JSON consumers read the full
    verdict from each side without restating wording. `direction` classifies
    the transition for summary counts and UI badges.
    """

    check_id: str
    before: AtsFinding
    after: AtsFinding
    direction: MovementDirection


@dataclass(frozen=True, slots=True)
class SectionWordDelta:
    """What one section's extracted text lost and gained, as word counts.

    Computed over a section both sides recognized, as word multisets. `lost`
    holds `(word, count)` pairs only the before side carried, `gained` the
    after side's, each sorted by word.
    """

    section: str
    lost: tuple[tuple[str, int], ...]
    gained: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class AtsDiffReport:
    """Pure comparison of two `AtsReport` instances.

    Separates format-only checks from shared check movements so comparing a
    DOCX against an exported PDF never reports format limitations as fixes or
    regressions.
    """

    before_format: str
    after_format: str
    movements: tuple[CheckMovement, ...]
    format_only: tuple[FormatOnlyCheck, ...]
    section_word_deltas: tuple[SectionWordDelta, ...]
    summary: dict[str, int]
    sections_only_before: tuple[str, ...] = ()
    sections_only_after: tuple[str, ...] = ()
