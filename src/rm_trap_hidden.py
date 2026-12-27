"""The three hidden-text rows: what the HIDDEN TEXT section quotes, given a status.

`rm_hidden_text.find_hidden_text` finds every run a parser reads and a reader is
never shown, and stamps each with the techniques that hid it. The quoted
section is the evidence; these rows are the verdict. They were added when
the family widened from white-on-white to three techniques (microtext, text
outside the page box, a fill near the background), because a quoted section
alone carried no severity `--strict` could read and no basis a reader could
weigh -- a résumé with a planted keyword block reported `0 fail` while
quoting the block underneath.

The rows are built FROM the finder's runs rather than measuring the pages
again, so the CHECKS table and the quoted section come from one list and
cannot disagree about what was found. Its own module for the reason
`rm_trap_permissions` is: `rm_traps` sits at the repo-wide 500-line cap, and these three answer from the finder's output
rather than from `pages`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_hidden_text import MICROTEXT_FLOOR_PT
from .rm_model import AtsFinding, HiddenText, Severity
from .rm_trap_catalog import (
    BACKGROUND_FILL_TEXT,
    HIDDEN_TEXT_CHECKS,
    MICROTEXT,
    OFF_PAGE_TEXT,
)
from .rm_trap_rows import AT_LEAST, AT_MOST, not_measured_row, pass_row, violation_row

#: The magnitude the fill and off-page rows report: how many quoted runs
#: the technique conceals, singular like `PATH_UNIT` so the table reads
#: "3 run" beside "<= 0 run" -- any run at all is the condition.
RUN_UNIT = "run"
#: The magnitude `microtext` reports instead: the smallest size found, in
#: points against the floor, the way `small_body_font` reports its own.
POINT_UNIT = "pt"


def _by_technique(hidden: Sequence[HiddenText], technique: str) -> list[HiddenText]:
    """The runs `technique` conceals, in document order -- a run hidden two ways is in both."""
    return [run for run in hidden if technique in run.techniques]


def _count_row(
    check_id: str, runs: Sequence[HiddenText], severities: Mapping[str, Severity]
) -> AtsFinding:
    """A pass, or a violation counting `runs` and attributed to the first one's page."""
    if not runs:
        return pass_row(check_id)
    return violation_row(
        check_id,
        severities,
        len(runs),
        observed=len(runs),
        threshold=0,
        unit=RUN_UNIT,
        comparison=AT_MOST,
        page=runs[0].page,
    )


def _microtext_row(
    runs: Sequence[HiddenText], severities: Mapping[str, Severity]
) -> AtsFinding:
    """A pass naming the floor, or the smallest run measured against it."""
    if not runs:
        return pass_row(MICROTEXT, MICROTEXT_FLOOR_PT)
    smallest = min(runs, key=lambda run: run.size_pt)
    return violation_row(
        MICROTEXT,
        severities,
        len(runs),
        MICROTEXT_FLOOR_PT,
        smallest.size_pt,
        observed=smallest.size_pt,
        threshold=MICROTEXT_FLOOR_PT,
        unit=POINT_UNIT,
        comparison=AT_LEAST,
        page=smallest.page,
    )


def hidden_text_traps(
    hidden: Sequence[HiddenText] | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """One row per technique in `HIDDEN_TEXT_CHECKS` order, or three n/a rows.

    `hidden` is the finder's output for a PDF -- possibly empty, which is
    three measured passes: the finder ran over every glyph and quoted
    nothing. `None` is the pageless-format abstention every geometry trap
    makes: a DOCX or plain text records neither a fill, a glyph size nor a
    position against a page box, so nothing here can be measured and each
    row says so rather than passing.
    """
    if hidden is None:
        return [
            not_measured_row(check_id, severities) for check_id in HIDDEN_TEXT_CHECKS
        ]
    return [
        _count_row(
            BACKGROUND_FILL_TEXT,
            _by_technique(hidden, BACKGROUND_FILL_TEXT),
            severities,
        ),
        _microtext_row(_by_technique(hidden, MICROTEXT), severities),
        _count_row(OFF_PAGE_TEXT, _by_technique(hidden, OFF_PAGE_TEXT), severities),
    ]
