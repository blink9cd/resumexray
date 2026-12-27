"""Typed dataclasses shared by every stage -- a re-export facade.

Every dataclass, enum, and type alias lives in one of five sibling
`rm_model_*` submodules (`rm_model_enums`, `rm_model_parse`, `rm_model_ats`,
`rm_model_structured`, `rm_model_config`). None of these modules imports a
feature module, keeping the import graph acyclic.

Every dataclass is `frozen=True, slots=True`. Sequence-shaped fields use
`tuple[...]` for true immutability; `dict`-typed fields stay plain `dict` for
clean stdlib JSON serialization and are treated as read-only by convention.
"""

from __future__ import annotations

from .rm_model_ats import (
    AtsFinding,
    AtsReport,
    DocumentMetadata,
    DocumentResidue,
    HiddenText,
    LinkFinding,
    MetadataField,
    MixedScriptToken,
    OverlayMarker,
    PageOverlay,
    Parsability,
)
from .rm_model_config import (
    AtsDiffReport,
    CheckMovement,
    ConfigValue,
    EffectiveConfig,
    FormatOnlyCheck,
    MovementDirection,
    SectionWordDelta,
)
from .rm_model_enums import (
    BasisKind,
    Emphasis,
    MarginSource,
    MetadataSource,
    Outcome,
    Severity,
    SpanOrigin,
)
from .rm_model_parse import (
    ExtractionPermissions,
    LayoutSignals,
    RawParse,
    SectionSpan,
    Typography,
)
from .rm_model_structured import (
    StructuredBasics,
    StructuredParse,
    StructuredRole,
    StructuredSection,
)

__all__ = (
    "AtsDiffReport",
    "AtsFinding",
    "AtsReport",
    "BasisKind",
    "CheckMovement",
    "ConfigValue",
    "DocumentMetadata",
    "DocumentResidue",
    "EffectiveConfig",
    "Emphasis",
    "ExtractionPermissions",
    "FormatOnlyCheck",
    "HiddenText",
    "LayoutSignals",
    "LinkFinding",
    "MarginSource",
    "MetadataField",
    "MetadataSource",
    "MixedScriptToken",
    "MovementDirection",
    "Outcome",
    "OverlayMarker",
    "PageOverlay",
    "Parsability",
    "RawParse",
    "SectionSpan",
    "SectionWordDelta",
    "Severity",
    "SpanOrigin",
    "StructuredBasics",
    "StructuredParse",
    "StructuredRole",
    "StructuredSection",
    "Typography",
    "counts_as_failure",
)

#: Standard message reported for a check disabled in configuration.
DISABLED_MESSAGE = "Disabled by configuration."


def counts_as_failure(finding: AtsFinding) -> bool:
    """True when `finding` is a violation `--strict` must act on.

    The single sanctioned place `outcome` and `configured_severity` combine
    into a pass/fail verdict: only `Outcome.VIOLATED` rows at WARN or FAIL
    severity count as failures.
    """
    return (
        finding.outcome is Outcome.VIOLATED
        and finding.configured_severity != Severity.INFO
    )
