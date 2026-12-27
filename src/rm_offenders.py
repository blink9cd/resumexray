"""Naming the specific lines an enumerative check found, rather than counting them.

A bare tally cannot be checked by the person reading it. "5 of 11 role
line(s) have no visible date" reads identically whether a résumé holds five
undated roles or the check promoted five section headings to roles -- and
that ambiguity is not hypothetical: it kept a real bullet-detection defect
invisible through two attempted fixes, because every report of the symptom
was a number nobody could sanity-check against the document.

So this module owns one concern: turning found lines into the quoted,
bounded fragment a finding's message carries. It is shared rather than
restated so the checks that name offenders cannot drift apart in how they
do it, and it is separate from `rm_text_shapes` deliberately -- that module
RECOGNIZES shapes in text and disclaims report wording, which is precisely
what this produces.

Pure stage: every function takes its data as an argument
and opens nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

#: How many offending lines a message NAMES before falling back to a count
#: of the rest, and how long each quoted line may run.
#:
#: Both caps serve READABILITY only, so neither may be so tight that the
#: diagnosis it exists to deliver is lost: five covers the observed
#: real-world case, and a résumé with more genuinely-undated roles than
#: that has already made its point without the full list.
MAX_NAMED_OFFENDERS = 5
MAX_QUOTED_LINE = 50

#: Marks a line cut short by `MAX_QUOTED_LINE`, so a truncated quote cannot
#: be misread as the document's actual content.
_TRUNCATION_MARK = "…"


def quote_line(line: str) -> str:
    """One offending line, whitespace-collapsed and length-capped, in quotes.

    The collapse is not cosmetic. Extracted text carries the column padding
    of the document it came from, so a line quoted verbatim arrives with
    runs of spaces inside it and reads as a defect in the REPORT rather
    than in the résumé being reported on.
    """
    collapsed = " ".join(line.split())
    if len(collapsed) > MAX_QUOTED_LINE:
        collapsed = collapsed[: MAX_QUOTED_LINE - 1].rstrip() + _TRUNCATION_MARK
    return f'"{collapsed}"'


def quote_offenders(lines: Sequence[str]) -> str:
    """Name the offending lines, capped, with a bare count of any beyond the cap."""
    named = ", ".join(quote_line(line) for line in lines[:MAX_NAMED_OFFENDERS])
    remainder = len(lines) - MAX_NAMED_OFFENDERS
    return f"{named} (and {remainder} more)" if remainder > 0 else named
