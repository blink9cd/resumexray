"""The two traps that read the TEXT layer rather than page geometry or the file.

Split out of `rm_traps` when the `mixed_script_tokens` row crossed the
repo-wide 500-line cap there, along the seam the other
trap modules already use: `rm_trap_geometry` reads pages, `rm_trap_permissions`
reads the file's security record, `rm_trap_hidden` reads the finder's runs,
and this reads what the pipeline recognized in the normalized text --
headings that bound no section (`rm_sections`), and tokens that mix scripts
(`rm_scripts`). Both measure on every format, because every format has a
text layer, so neither ever abstains. `rm_traps.detect_traps` still emits
the rows in its fixed order; only the functions that build them live here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_model import AtsFinding, MixedScriptToken, Severity
from .rm_trap_rows import AT_MOST, TOKEN_UNIT, pass_row, violation_row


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
