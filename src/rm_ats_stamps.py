"""What `data/rule_basis.json` declares about each assembled `ats` row, attached.

Two post-passes over the finished findings list, one per column of the same
file's row: `stamped_with_basis` attaches the check's declared PROVENANCE,
`stamped_with_applicability` the FORMATS it can be measured on. Neither opens
a file -- both take the loaded mapping as an argument, so this module stays
pure and `rm_ats_pipeline` remains the one place a data file is read.

A third public name sits beside them and is neither a post-pass nor a
stamp: `applicable_checks` is the roster LOOKUP those passes are applied
from -- the set of check ids `rm_trap_rows.apply_applicability` tests each
row against. It lives here because it is the same file's same column read
for the same list, and because it is where a `source_format` crosses into
a roster key (its own docstring says why that crossing belongs in one
place).

**Split out of `rm_ats_pipeline` when the roster post-pass doubled it and
that module crossed the repo-wide 500-line cap**. The
seam is the one the second function's existence exposed: composing the
pipeline is a different job from stamping what the declarations say about
what it produced, and the two stamping passes belong beside each other
because they read one file's two columns and must agree about which rows
exist.

The catalog below lives here for the same reason: it is what the
applicability pass rewrites a row's wording FROM, and it is assembled from
the three families' own declarations rather than authored here.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence

from . import (
    rm_metadata_catalog,
    rm_practices,
    rm_rule_basis,
    rm_trap_abstentions,
    rm_typography_catalog,
)
from .rm_model import AtsFinding, BasisKind

#: Every family's "this format supplies no such data" wording in one
#: mapping, for `rm_trap_rows.apply_applicability`. A union rather than a
#: fifth copy: each family keeps owning its own check's prose, and this only
#: says the post-pass may read all of them.
NOT_MEASURABLE_CATALOG: dict[str, tuple[str, str]] = (
    dict(rm_trap_abstentions.NOT_MEASURED)
    | dict(rm_typography_catalog.NOT_MEASURED)
    | dict(rm_practices.NOT_MEASURED)
    | dict(rm_metadata_catalog.NOT_MEASURED)
)


def applicable_checks(
    check_formats: Mapping[str, frozenset[str]], fmt: str
) -> frozenset[str]:
    """Which checks `fmt` can be measured on, given the loaded roster.

    `fmt` is a `RawParse.source_format`, mapped through
    `rm_rule_basis.capability_class` here rather than by the caller: an
    unmapped value is exactly the mistake that would silently report every
    check as unmeasurable, and it should be made in one place.
    """
    here = rm_rule_basis.capability_class(fmt)
    return frozenset(
        check_id for check_id, formats in check_formats.items() if here in formats
    )


def stamped_with_basis(
    findings: Sequence[AtsFinding], bases: Mapping[str, tuple[BasisKind, str]]
) -> list[AtsFinding]:
    """Attach each finding's declared provenance, matched on check id.

    Stamped in a post-pass over the assembled list rather than inside the
    stages that build the findings: provenance is a property of the rule,
    read from a data file, and those stages are pure and open nothing. This
    is the one point at which every finding from all three producers is
    already in one list.

    Indexes rather than `.get`s deliberately. A check with no declared basis
    is a data defect that should stop the run loudly rather than quietly
    emit a finding with no provenance, and `tests/test_rule_basis.py` gates
    the two sets against each other in both directions so it cannot reach a
    user in the first place.
    """
    stamped: list[AtsFinding] = []
    for finding in findings:
        kind, note = bases[finding.check_id]
        stamped.append(dataclasses.replace(finding, basis_kind=kind, basis_note=note))
    return stamped


def stamped_with_applicability(
    findings: Sequence[AtsFinding], formats: Mapping[str, frozenset[str]]
) -> list[AtsFinding]:
    """Stamp each finding with the formats its check can be measured on.

    A sibling of `stamped_with_basis`, reading the same file's other
    column, so the renderers get the roster through the report rather than
    reading a data file themselves -- which they must not do (`rm_report_ats`'s
    determinism contract).

    Canonical order, never the set's iteration order: a frozenset's order is
    not stable across runs, and this value is rendered into JSON that two
    runs are expected to diff cleanly.
    """
    return [
        dataclasses.replace(
            finding,
            applies_to=tuple(
                f
                for f in rm_rule_basis.FORMAT_ORDER
                if f in formats.get(finding.check_id, frozenset())
            ),
        )
        for finding in findings
    ]
