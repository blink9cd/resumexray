"""Every typography check's wording, severity and provenance, held as data.

The tier that had NO configuration file at all until now. `rm_ats.
margin_findings` and `font_size_findings` used to build their `AtsFinding`
rows by hand with `Severity.WARN` frozen into the call -- the last of the
three check families whose severity no shipped file could reach. It was
measured directly: with every check in both `data/traps.json` and
`data/best_practices.json` set to `info` and disabled, `--strict` still
exited 1 on exactly these five, because nothing could touch them.

Mirrors `rm_trap_catalog`'s shape deliberately, down to the both-
directions key-set refusal in `parse_severities` and the convention-only
rule in `parse_enabled`: this is the same mechanism reaching a third check
family, not a new one invented for it. See that module's docstring for the
rationale neither repeats here.

**Severity is NOT here.** It lives in `data/typography.json` and reaches
`margin_findings`/`font_size_findings` as an argument, the way
`data/traps.json`'s severities reach `detect_traps`. `parse_severities`
below is the pure step that turns that file's `"checks"` mapping into the
argument; reading the file is a caller's job (`rm_ats_pipeline`), since this
module stays importable by a build that ships no filesystem.

**The four margin checks are one template with the edge word substituted**,
built by a comprehension over `("top", "bottom", "left", "right")` rather
than four hand-copied entries -- the same reasoning that keeps `TRAPS`
itself from repeating a wording twice. A margin message/suggestion also
carries `{}` fields for the values (the observed margin, the configured
threshold), which `rm_trap_rows.violation_row` and `pass_row` fill with
`.format(*fields)` at call time -- the edge name is baked in here, at
import time, because it never varies per call the way the numbers do.

**Each margin check id carries TWO wordings, not one, keyed by provenance
(`MarginSource`).** `TYPOGRAPHY`/`PASS_MESSAGES` below are the MEASURED
variant -- a PDF's margin, read from rendered text extents. `TYPOGRAPHY_
DECLARED`/`PASS_MESSAGES_DECLARED` are the DECLARED variant -- a DOCX's
margin, read from section-property metadata. The two can legitimately
disagree on the SAME document (`MarginSource`'s own docstring says why), so
one check id reporting one wording for both was the defect this pairing
fixes: it let a report claim a measurement that never happened. `rm_ats.
margin_findings` selects which pair to read from `Typography.margin_source`;
`small_body_font` has no such pair -- a DOCX's declared font size EQUALS
what is rendered, so there is no divergent claim to distinguish.
"""

from __future__ import annotations

from collections.abc import Mapping

from .rm_model import Severity
from .rm_model_enums import BasisKind
from .rm_offenders import quote_line

#: Page edges, in the order findings are reported, so output is deterministic.
#: The single definition: `rm_ats.margin_findings` imports this rather than
#: keeping its own copy, so the two cannot drift apart on which four ids exist.
MARGIN_EDGES = ("top", "bottom", "left", "right")

#: The plain-English direction each margin edge's overhanging content
#: reaches toward, for the MEASURED violation wording below (margin-overhang
#: task). "Furthest right"/"furthest left" already read naturally as the
#: edge word itself; "furthest top"/"furthest bottom" do not, so those two
#: get their own word instead of reusing the edge name.
_EDGE_DIRECTION: dict[str, str] = {
    "top": "up",
    "bottom": "down",
    "left": "left",
    "right": "right",
}

#: What a MEASURED margin violation's `Furthest {dir}:` clause says when
#: `Typography.margin_attribution` carries no entry for the edge at all.
#: That happens only for a `Typography` built without running
#: `measure_typography`'s own geometry pass -- every hand-built one in the
#: test suite, and any future caller that constructs one directly -- since a
#: real PDF always populates `margin_attribution` alongside a MEASURED
#: `margins_in` entry (`Typography`'s own docstring).
_NO_ATTRIBUTION_TEXT = "(location not available)"

#: What it says when the responsible row DOES exist but reconstructs to no
#: visible text -- a run of space characters happened to reach furthest into
#: the edge. `quote_line("")` would otherwise interpolate a silent, easy-to-
#: misread `""`; this names the situation explicitly instead.
_BLANK_ROW_TEXT = "(blank line)"


def margin_row_note(attribution: tuple[int, str, int] | None) -> str:
    """The `Furthest {dir}:` clause's value for a MEASURED margin violation.

    `attribution` is `Typography.margin_attribution.get(edge)` -- `(page,
    row_text, tied_rows)` when `measure_typography` ran its geometry pass,
    `None` otherwise. A genuine unique culprit (`tied_rows == 1`, the
    ordinary case: one long line, or a right-aligned element, overhanging
    one edge) is quoted through `rm_offenders.quote_line`, the same
    length-capped, whitespace-collapsed quoting every other named-offender
    row in this report uses.

    **A MASS TIE (`tied_rows > 1`) is reported as a COUNT plus one example
    row, never as if the named row alone were the cause**. Flush-left or
    flush-top body text ties EVERY line at the identical
    coordinate -- trimming the one row this function would otherwise name
    fixes nothing, and a caller reading only `quote_line`'s output has no
    way to know that. The count itself is the useful diagnosis: it says
    the narrow edge is a PAGE-SETUP choice, not a stray overhanging
    element.

    A row that reconstructs to nothing visible reports `_BLANK_ROW_TEXT`
    instead of `quote_line`'s own silent `""`.
    """
    if attribution is None:
        return _NO_ATTRIBUTION_TEXT
    _, row_text, tied_rows = attribution
    quoted = quote_line(row_text) if row_text.strip() else _BLANK_ROW_TEXT
    if tied_rows > 1:
        return f"{tied_rows} rows tied, e.g. {quoted}"
    return quoted


#: Every typography check's VIOLATION message and suggestion, keyed by check
#: id -- moved verbatim out of `rm_ats.py`'s hand-rolled `_margin_finding`
#: and `font_size_findings` at that migration. A `{}` field is filled by
#: `violation_row`'s `message.format(*fields)`; an explicit `{1}` in a
#: suggestion picks the SECOND field (the threshold) out of the same tuple
#: the message's `{}` consumed in order, since `violation_row` formats both
#: from one `fields` tuple.
#:
#: This mapping is also the authority on WHICH typography checks exist:
#: `parse_severities` refuses a `data/typography.json` whose key set
#: disagrees with it, and the test suite derives its expected check-id set
#: from it.
#:
#: This is the MEASURED variant (module docstring). The four margin
#: SUGGESTIONS were refined by an earlier task to point at overhanging
#: CONTENT -- the true fix for a number that came from rendered text
#: extents, not from page setup -- while `TYPOGRAPHY_DECLARED` below points
#: at page setup instead.
#:
#: **The margin-overhang task adds a THIRD field to both wordings**: a
#: `Furthest {dir}:` clause built by `margin_row_note` from `Typography.
#: margin_attribution`, which is either a quoted row (a genuine unique
#: culprit) or a tie count plus an example (flush-left/
#: flush-top text ties every line, and naming only one would overclaim a
#: unique cause). It lands in BOTH message and suggestion, not just the
#: message, because `rm_report_ats_checks._detail` shows the SUGGESTION,
#: never the message, for any check with `observed` populated -- which
#: every margin violation is -- so the message alone would never reach a
#: human-rendered report. `TYPOGRAPHY_DECLARED` carries no third field: a
#: DECLARED margin has no rendered row to name.
#:
#: Both wordings were also tightened: the suggestion
#: used to run seven wrapped lines in the NOTES column, and its old "so it
#: reaches at least {1:.2f}in" bound "it" to the overhanging CONTENT rather
#: than to the margin.
#: How many decimal places a margin is PRINTED to, in every row and report
#: line that shows one -- and therefore the precision the margin VERDICT is
#: made at (`rm_ats.margin_findings`). One constant for both, because the
#: two used to disagree: the comparison ran on the raw float while the
#: message rounded, and a justified TeX edge measuring 0.99996in was
#: reported as "1.00in, below the 1.00in convention". A verdict made at
#: the printed precision can never contradict its own message.
#: `tests/test_margin_report_precision.py` pins the rule and its size.
MARGIN_REPORT_DECIMALS = 2

TYPOGRAPHY: dict[str, tuple[str, str]] = {
    f"narrow_margin_{edge}": (
        f"The {edge} margin measures {{:.{MARGIN_REPORT_DECIMALS}f}}in, below the "
        f"{{:.{MARGIN_REPORT_DECIMALS}f}}in "
        f"convention. Furthest {_EDGE_DIRECTION[edge]}: {{}}",
        f"Widen the {edge} margin to {{1:.{MARGIN_REPORT_DECIMALS}f}}in by trimming or reflowing "
        "what overhangs -- it is measured from rendered text, not a "
        f"declared setting. Furthest {_EDGE_DIRECTION[edge]}: {{2}}",
    )
    for edge in MARGIN_EDGES
} | {
    "small_body_font": (
        "Body text is set at {:.1f}pt, below the {:.1f}pt convention.",
        "Raise body text to at least {1:.1f}pt; below that a human reviewer "
        "skims rather than reads, whatever a parser recovers.",
    ),
}

#: The DECLARED counterpart to the four `TYPOGRAPHY` margin entries (module
#: docstring) -- read only when `Typography.margin_source is MarginSource.
#: DECLARED` (the DOCX path). Says the margin IS SET TO the observed value
#: rather than MEASURING it, and points the suggestion at page setup rather
#: than at overhanging content -- the genuinely different fix a declared
#: number calls for. Holds only the four margin ids: `small_body_font` has
#: no declared/measured split (module docstring's own note on why).
TYPOGRAPHY_DECLARED: dict[str, tuple[str, str]] = {
    f"narrow_margin_{edge}": (
        f"The {edge} margin is set to {{:.{MARGIN_REPORT_DECIMALS}f}}in, below the "
        f"{{:.{MARGIN_REPORT_DECIMALS}f}}in convention.",
        f"Widen the {edge} margin to at least {{1:.{MARGIN_REPORT_DECIMALS}f}}in in the document's "
        "page setup.",
    )
    for edge in MARGIN_EDGES
}


#: What each typography check says when the input's format supplies none of
#: the data it reads, keyed by the SAME check id the measured row uses --
#: `NOT_MEASURED`'s own contract in `rm_trap_catalog`. Fully static: unlike
#: `TYPOGRAPHY` above, nothing here is filled at call time, since the only
#: thing that ever varied (the edge name) is already baked in.
#:
#: `small_body_font` carries only ONE of the two wordings `font_size_
#: findings` used to choose between. The other -- "ran over real pages and
#: found no body text to size" -- is not a format limitation, it is a
#: content one, so it stays a literal in `rm_ats.font_size_findings` rather
#: than forcing a second id into a catalog keyed one-per-check.
NOT_MEASURED: dict[str, tuple[str, str]] = {
    f"narrow_margin_{edge}": (
        f"The {edge} margin could not be measured for this format.",
        "Check by eye, or measure it on a PDF/DOCX export: a margin is the "
        "gap between the page edge and the text, and this input records none.",
    )
    for edge in MARGIN_EDGES
} | {
    "small_body_font": (
        "This input records no font sizes to measure.",
        "Check by eye, or measure it on a PDF or DOCX export: "
        "plain text records no font sizes at all.",
    ),
}


#: The not-measured wording that is about CONTENT rather than FORMAT: a real
#: page list was measured and simply drew no body text (an image-only page).
#: `NOT_MEASURED["small_body_font"]` carries the FORMAT-limitation wording
#: instead (plain text has no font sizes at all). A separate one-entry
#: catalog rather than a second key in `NOT_MEASURED` -- an existing
#: test pins that dict at exactly the five cataloged checks -- but still a
#: `dict[str, tuple[str, str]]`, so `rm_trap_rows.not_measured_row`'s existing
#: `catalog` parameter builds this row too: `font_size_findings` picks
#: between the two catalogs by `Typography.applicable`, never hand-rolling
#: an `AtsFinding` of its own.
NO_BODY_TEXT: dict[str, tuple[str, str]] = {
    "small_body_font": (
        "No body text was found to measure a font size from.",
        "Check by eye: there is no text here whose size could be read, so "
        "nothing about it has been ruled out.",
    ),
}


#: What each typography check says on a genuine clean pass. Every message
#: here embeds a value (the observed margin, or both the observed
#: and configured font size) directly in its text -- unlike a trap's static
#: `PASS_MESSAGES`, so `pass_row`'s `message.format(*fields)` fills a `{}`
#: field here too, on the same fields tuple the caller already built for the
#: measured value. This is the MEASURED variant (module docstring); see
#: `PASS_MESSAGES_DECLARED` for its DOCX counterpart.
PASS_MESSAGES: dict[str, str] = {
    f"narrow_margin_{edge}": (
        f"The {edge} margin measures {{:.{MARGIN_REPORT_DECIMALS}f}}in, at or above the convention."
    )
    for edge in MARGIN_EDGES
} | {
    "small_body_font": "Body text is set at {:.1f}pt, at or above the {:.1f}pt convention.",
}

#: The DECLARED counterpart to the four `PASS_MESSAGES` margin entries, for
#: the same reason `TYPOGRAPHY_DECLARED` exists beside `TYPOGRAPHY` (module
#: docstring). Margin ids only: `small_body_font` has no declared/measured
#: split.
PASS_MESSAGES_DECLARED: dict[str, str] = {
    f"narrow_margin_{edge}": (
        f"The {edge} margin is set to {{:.{MARGIN_REPORT_DECIMALS}f}}in, at or above the convention."
    )
    for edge in MARGIN_EDGES
}


def parse_severities(
    checks: Mapping[str, Mapping[str, object]],
) -> dict[str, Severity]:
    """Turn `data/typography.json`'s `"checks"` mapping into one severity per check.

    Pure, and takes the already-parsed mapping rather than a path, so this
    module stays importable by a build that ships no filesystem (the browser
    target the design's section 14 records) and so the validation below is
    testable without a fixture file. The same both-directions refusal
    `rm_trap_catalog.parse_severities` documents applies here for the same
    reason -- see that docstring for the rationale.

    Raises:
        ValueError: the key set disagrees with `TYPOGRAPHY`, a row carries no
            `severity`, or a severity is not one this tool defines.
    """
    missing = sorted(set(TYPOGRAPHY) - set(checks))
    unknown = sorted(set(checks) - set(TYPOGRAPHY))
    if missing or unknown:
        raise ValueError(
            "data/typography.json must name exactly the cataloged checks; "
            f"missing: {missing}, unknown: {unknown}"
        )
    severities: dict[str, Severity] = {}
    for check_id, row in checks.items():
        raw = row.get("severity")
        if not isinstance(raw, str):
            raise ValueError(
                f"typography check {check_id!r} has no string 'severity' in "
                "data/typography.json"
            )
        try:
            severities[check_id] = Severity(raw)
        except ValueError as exc:  # re-raised with the offending id named
            raise ValueError(
                f"typography check {check_id!r} has unknown severity {raw!r}"
            ) from exc
    return severities


def parse_enabled(
    checks: Mapping[str, Mapping[str, object]],
    kinds: Mapping[str, BasisKind],
) -> dict[str, bool]:
    """Turn `data/typography.json`'s rows into one on/off answer per check.

    Pure, and takes both already-parsed mappings rather than paths, for the
    same reason `parse_severities` does. The same convention-only rule
    `rm_trap_catalog.parse_enabled` documents applies here -- every
    typography check is graded `convention` in `data/rule_basis.json` (a
    margin threshold and a minimum body size are both widely-followed
    practice with no authoritative source), so every one of the five is, in
    fact, switchable; the check still runs the rule generically rather than
    assuming that grading.

    Args:
        checks: `data/typography.json`'s `"checks"` mapping. Assumed to have
            already passed `parse_severities`, which is what validates its
            key set against the catalog -- re-checking that here would put
            the same rule in two places.
        kinds: every `ats` check's declared `BasisKind`, from
            `data/rule_basis.json`. A superset of the typography checks is
            expected: it covers the trap and best-practice checks too.

    Returns:
        One `bool` per cataloged typography check.

    Raises:
        ValueError: a check has no declared basis in `kinds`, a
            non-convention check carries the `enabled` key at all, or the
            value is not a bool.
    """
    enabled: dict[str, bool] = {}
    for check_id in TYPOGRAPHY:
        row = checks.get(check_id, {})
        if check_id not in kinds:
            raise ValueError(
                f"typography check {check_id!r} has no declared basis in "
                "data/rule_basis.json"
            )
        if "enabled" not in row:
            enabled[check_id] = True
            continue
        if kinds[check_id] is not BasisKind.CONVENTION:
            raise ValueError(
                f"typography check {check_id!r} is graded "
                f"{kinds[check_id].value!r}, not 'convention', so it cannot "
                "carry an 'enabled' key: switching it off would hide the "
                "condition rather than configure it"
            )
        raw = row["enabled"]
        if not isinstance(raw, bool):
            raise ValueError(
                f"typography check {check_id!r} has a non-boolean 'enabled' "
                f"value {raw!r}"
            )
        enabled[check_id] = raw
    return enabled
