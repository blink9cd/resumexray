"""The two traps that read the TEXT layer rather than page geometry or the file.

Each trap module reads one layer: `rm_trap_geometry` reads pages,
`rm_trap_permissions` reads the file's security record, `rm_trap_hidden` reads
the finder's runs, and this module reads what the pipeline recognized in the
normalized text -- headings that bound no section (`rm_sections`), and tokens
that mix scripts (`rm_scripts`). Both measure on every format, because every
format has a text layer, so neither ever abstains. `rm_traps.detect_traps`
still emits the rows in its fixed order; only the functions that build them
live here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_invisible import InvisibleCharHit
from .rm_model import AtsFinding, MixedScriptToken, Severity
from .rm_trap_rows import AT_MOST, CHAR_UNIT, TOKEN_UNIT, pass_row, violation_row


def headings_row(
    unrecognized_headings: Sequence[str], severities: Mapping[str, Severity]
) -> AtsFinding:
    """The unrecognized-headings row: the offending headings, or a measured pass.

    Always computed from the normalized text -- never `applicable=False`,
    since every format supplies section headings to recognize.
    """
    if unrecognized_headings:  # already quoted by `rm_sections`
        return violation_row(
            "unrecognized_headings", severities, ", ".join(unrecognized_headings)
        )
    return pass_row("unrecognized_headings")


def mixed_script_row(
    tokens: Sequence[MixedScriptToken], severities: Mapping[str, Severity]
) -> AtsFinding:
    """The mixed-script row: every homoglyph token quoted by code point, or a measured pass.

    Never `applicable=False`, for the reason `headings_row` gives: every
    format supplies text. Each token is quoted with the letters
    that do not belong and its line, joined here the way the headings are,
    because the table cannot carry a list and the code point is the one thing
    a reader cannot see for themselves.
    """
    if not tokens:
        return pass_row("mixed_script_tokens")
    quoted = "; ".join(
        f"{token.token} ({', '.join(token.foreign)}, line {token.line_number})"
        for token in tokens
    )
    return violation_row(
        "mixed_script_tokens",
        severities,
        len(tokens),
        quoted,
        observed=len(tokens),
        threshold=0,
        unit=TOKEN_UNIT,
        comparison=AT_MOST,
    )


def invisible_chars_row(
    hits: Sequence[InvisibleCharHit], severities: Mapping[str, Severity]
) -> AtsFinding:
    """The `invisible_chars` row: zero-width/mojibake counts and names, or a pass."""
    if not hits:
        return pass_row("invisible_chars")
    total = sum(hit.count for hit in hits)
    details = ", ".join(
        f"{hit.label} x{hit.count}" if hit.count > 1 else hit.label for hit in hits
    )
    return violation_row(
        "invisible_chars",
        severities,
        total,
        details,
        observed=float(total),
        threshold=0.0,
        unit=CHAR_UNIT,
        comparison=AT_MOST,
    )
