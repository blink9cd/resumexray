"""How one check's finding is BUILT, for ANY check family, given its catalog.

Following the seam `rm_trap_catalog`'s docstring implies: a catalog holds what
a row SAYS, this module holds how a row is ASSEMBLED, and `rm_traps` stays the
list of CONDITIONS it is meant to read as.

**Traps were the first check family built this way, not the only one.** Each
builder below takes its wording catalog as a keyword argument, defaulting
to the trap catalogs (`TRAPS`/`PASS_MESSAGES`/`NOT_MEASURED`) so every
existing trap call site is unchanged. `rm_ats.margin_findings` and
`font_size_findings` pass `rm_typography_catalog`'s own three catalogs
instead of duplicating these four functions -- duplicating them is exactly
what left typography's severity unreachable by any configuration file in the
first place (`rm_typography_catalog`'s own module docstring).

The four builders are the four things a check can report, and keeping them
together is what keeps their contracts comparable at a glance -- particularly
the one that is easy to get wrong: a clean pass is always `Severity.INFO`
whatever is configured, while a not-measured row carries the CONFIGURED
severity, because the two rows for one check must agree on what a violation
would have scored.

Names are public here, unlike the private aliases they carried while they
lived beside their only reader -- the same reasoning `rm_trap_catalog`
records for its own.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence, Set as AbstractSet

from .rm_model import DISABLED_MESSAGE, AtsFinding, Outcome, Severity
from .rm_trap_abstentions import NOT_MEASURED
from .rm_trap_catalog import PASS_MESSAGES, TRAPS

#: The comparison operators and unit strings every measured row renders.
#: They live beside the builders rather than beside the traps because
#: each one exists solely to fill an `AtsFinding` field, and two trap
#: modules now need the same vocabulary -- a second copy of `>=` is a
#: second chance for one report to disagree with itself.
UNMAPPED_SHARE_UNIT = "%"
COLUMN_UNIT = "column"
#: The magnitude `outlined_text_page` reports: how many vector path objects
#: a glyph-free page drew, singular like `COLUMN_UNIT` so the table reads
#: "567 path" beside "2 column".
PATH_UNIT = "path"
#: The magnitude `mixed_script_tokens` reports: how many tokens mix scripts,
#: singular like the rest, so "2 token" sits beside "<= 0 token".
TOKEN_UNIT = "token"
#: The magnitude `text_boxes` reports: how many floating text boxes the
#: document anchors, singular for the same reason, so "2 box" sits beside
#: "<= 0 box" -- any box at all is the condition.
BOX_UNIT = "box"
#: Magnitudes for form fields, oriented pages, SmartArt/note items, and
#: invisible/mojibake character artifacts.
FIELD_UNIT = "field"
PAGE_UNIT = "page"
ITEM_UNIT = "item"
CHAR_UNIT = "char"
#: The comparison every threshold-shaped trap below applies: multi_column
#: passes at exactly one column, broken_font_encoding passes at or under the
#: unmapped-share ceiling.
EQUALS = "=="
AT_MOST = "<="
AT_LEAST = ">="
#: The magnitude the measured rows report: a percentage rather than the raw
#: ratio, spelled exactly as `broken_font_encoding` spells its own share. A
#: longer, more self-explaining unit ("% of page height") was tried and
#: reverted -- it widened every column of the findings table for all eighteen
#: rows to explain one, and the check's own name already says what is being
#: measured.
PAGE_FILL_UNIT = "%"


def violation_row(
    check_id: str,
    severities: Mapping[str, Severity],
    *fields: object,
    observed: float | None = None,
    threshold: float | None = None,
    unit: str | None = None,
    comparison: str | None = None,
    page: int | None = None,
    catalog: Mapping[str, tuple[str, str]] = TRAPS,
) -> AtsFinding:
    """Build the named check's VIOLATION finding, filling `{}` fields in its wording.

    `observed`/`threshold`/`unit`/`comparison`/`page` ride straight onto the
    `AtsFinding` (see its docstring). All default `None`, so a
    boolean-shaped trap with no magnitude (`layout_tables`, `image_only_page`)
    calls this exactly as it always did.

    Both `message` and `suggestion` are filled from the SAME `fields` tuple
    -- no trap wording needs more than `message`'s own `{}`s, but a
    typography suggestion that restates the configured threshold (e.g.
    "Widen the top margin to at least {1:.2f}in...") picks it out of the
    same tuple by explicit index, so one call site's `fields` serves both.

    `catalog` defaults to `TRAPS` so every existing trap call site is
    unchanged; a caller building a different check family's rows (typography's
    `rm_typography_catalog.TYPOGRAPHY`) passes its own.
    """
    message, suggestion = catalog[check_id]
    return AtsFinding(
        check_id=check_id,
        configured_severity=severities[check_id],
        message=message.format(*fields),
        suggestion=suggestion.format(*fields),
        outcome=Outcome.VIOLATED,
        observed=observed,
        threshold=threshold,
        unit=unit,
        comparison=comparison,
        page=page,
    )


def pass_row(
    check_id: str,
    *fields: object,
    observed: float | None = None,
    threshold: float | None = None,
    unit: str | None = None,
    comparison: str | None = None,
    catalog: Mapping[str, str] = PASS_MESSAGES,
) -> AtsFinding:
    """Build the named check's CLEAN-PASS row: ran, found nothing to report.

    Severity is always `Severity.INFO`, never the configured violation
    severity -- `rm_practices`'s own "Severity semantics" contract (a CLEAN
    row always reports `Severity.INFO`, regardless of what a violation of
    the same check would carry), honored here rather than re-derived. No
    `page` parameter: a pass locates nothing to attribute (`AtsFinding.
    page`'s own docstring).

    `fields` fills `{}` in the cataloged message, exactly as `violation_row`
    fills its own -- no trap's pass message needs one, but a typography pass
    embeds the measured value inline (e.g. "The top margin measures
    {:.2f}in, at or above the convention.") rather than leaving it to the
    `observed`/`threshold` fields alone.

    `catalog` defaults to `PASS_MESSAGES` so every existing trap call site
    is unchanged; a caller building a different check family's rows passes
    its own.
    """
    return AtsFinding(
        check_id=check_id,
        configured_severity=Severity.INFO,
        message=catalog[check_id].format(*fields),
        suggestion="",
        outcome=Outcome.CLEAN,
        observed=observed,
        threshold=threshold,
        unit=unit,
        comparison=comparison,
    )


def not_measured_row(
    check_id: str,
    severities: Mapping[str, Severity],
    *,
    catalog: Mapping[str, tuple[str, str]] = NOT_MEASURED,
) -> AtsFinding:
    """Build the named check's "this format supplies no such data" row.

    The severity comes from the `severities` argument -- the SAME argument
    `violation_row` reads for the measured row -- so the two rows for one
    check agree on what a violation of it would score; `catalog` supplies
    only the row's WORDING, never its severity. `outcome=Outcome.NOT_MEASURED` is
    what says nothing was scored, and is the only thing that needs to say
    it: coercing the severity here as well contradicted `AtsFinding`'s own
    contract, which `rm_practices` honors, and put both rules in one
    payload. The row keeps its CONFIGURED severity because that is what a
    violation WOULD have scored, and the JSON consumer and the report's own
    renderer both read that field -- coercing it to INFO would make a
    disabled or unmeasurable `fail`-severity check look like a clean pass in
    the very report a human or a JSON consumer reads.

    `catalog` defaults to `NOT_MEASURED` so every existing trap call site
    is unchanged; a caller building a different check family's rows passes
    its own. Unlike `violation_row`/`pass_row`, this builder takes no
    `fields`: nothing in a not-measured row's wording has ever needed a
    runtime value filled -- what varies (a margin's edge word) is already
    baked into the catalog text at import time.
    """
    message, suggestion = catalog[check_id]
    return AtsFinding(
        check_id=check_id,
        configured_severity=severities[check_id],
        message=message,
        suggestion=suggestion,
        outcome=Outcome.NOT_MEASURED,
    )


def disabled_row(check_id: str, severities: Mapping[str, Severity]) -> AtsFinding:
    """Build the named check's "switched off in configuration" row.

    Takes no catalog: unlike the other three builders, a disabled row's
    wording is the same `DISABLED_MESSAGE` constant for every check in every
    family, `rm_practices.check`'s own disabled best-practice row included,
    so the families cannot drift apart in a report that renders them in one
    table.

    Carries the CONFIGURED severity for the same reason `not_measured_row`
    does -- the row says what a violation WOULD have scored -- and
    `outcome=Outcome.DISABLED` for the same reason too: nothing was scored.
    `applicable` (derived from `outcome`) is also what keeps the row out of
    `--strict`'s failure set, via `rm_model.counts_as_failure`; coercing the
    severity to INFO here would reach the same exit code while throwing away
    what the operator configured.
    """
    return AtsFinding(
        check_id=check_id,
        configured_severity=severities[check_id],
        message=DISABLED_MESSAGE,
        suggestion="",
        outcome=Outcome.DISABLED,
    )


def apply_enabled(
    rows: Sequence[AtsFinding],
    enabled: Mapping[str, bool],
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """Replace every switched-off check's row with its disabled row.

    A post-pass over the ASSEMBLED list rather than a condition threaded
    through each detection helper, and that is the point: `detect_traps`
    composes its rows from six helpers that build their check ids as
    independent literals, so a seventh helper could be written without ever
    consulting `enabled` and nothing would say so. Applied here, being
    switchable is a property of the list, not something each helper has to
    remember -- the same reasoning that made both test suites derive their
    check-id sets from `TRAPS` rather than restate them.

    The measurement still RUNS for a disabled trap and its result is
    discarded. Deliberate: every trap reads data the caller already holds, so
    the discarded work is negligible, and the alternative -- letting
    configuration decide what the pipeline parses -- would put a second copy
    of the on/off rule upstream of this one.

    Order is preserved, and so is the one-row-per-trap invariant:
    a row is replaced, never dropped, so a disabled check still appears in the
    report saying why it has no verdict.
    """
    return [
        disabled_row(row.check_id, severities)
        if not enabled.get(row.check_id, True)
        else row
        for row in rows
    ]


def apply_applicability(
    rows: Sequence[AtsFinding],
    applicable: AbstractSet[str],
    catalog: Mapping[str, tuple[str, str]],
) -> list[AtsFinding]:
    """Rewrite every row whose check this input format cannot measure.

    A post-pass over the ASSEMBLED list, for the reason `apply_enabled`'s
    docstring gives for being one: the rows come from helpers across three
    families that build their check ids as independent literals, so a new
    helper could be written without ever consulting the roster and nothing
    would say so. Applied here, format applicability is a property of the
    list, and one call site covers all three families -- including best
    practices, which does not share the traps' assembly path at all.

    **The row's `configured_severity` is preserved rather than re-read from
    a severities mapping.** The row being rewritten already carries what a
    violation of that check would score, from the same `data/*.json` the
    mapping would come from, so re-reading it would be a second route to one
    value. Two files make that safe, and they divide the work:
    `tests/test_check_applicability_matrix.py` asserts it per check per
    format on one resume, and `tests/test_check_applicability_corpus.py`
    sweeps every shipped sample and fixture. Either way, every row this pass
    rewrites was already `NOT_MEASURED`, so the severity it carries is
    `not_measured_row`'s own.

    **A `DISABLED` row is left alone.** Both states leave `applicable` False
    so the tally is identical either way, but disabled is the nearer cause
    and the one the operator controls: "not measurable for this format"
    would send someone who switched a check off to export a PDF and still
    get no verdict.

    Order is preserved and no row is dropped, keeping the one-row-per-check
    invariant: a row is rewritten, never removed.
    """
    return [
        dataclasses.replace(
            row,
            message=catalog[row.check_id][0],
            suggestion=catalog[row.check_id][1],
            outcome=Outcome.NOT_MEASURED,
            # The old numbers described a measurement that did not happen on
            # this format; carrying them would put a magnitude beside "N/A".
            observed=None,
            threshold=None,
            unit=None,
            comparison=None,
            page=None,
        )
        if row.check_id not in applicable and row.outcome is not Outcome.DISABLED
        else row
        for row in rows
    ]
