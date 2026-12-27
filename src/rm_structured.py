"""What the tool RECOGNIZED, as data: the report's structured parse.

Every other part of an `ats` report states a VERDICT about the document --
this check fired, that one abstained. None of them states what was actually
recovered, so nothing downstream can score the recognition itself. This
module exposes that: which sections were named and where they end, which
lines were read as roles and what each carries, which contact values were
found. `tools/parse_fidelity` compares it against the JSON Resume source the
layout corpus is rendered FROM, which is how a parse-fidelity number gets a
real denominator instead of an invented one.

**It adds no recognition of its own, and that is the whole discipline.**
Every field below comes from a recognizer that already ships and is already
tested: sections from `rm_sections.recognize` (through the spans the caller
hands over), roles from `rm_role_lines.role_entries`, contact values from the
spans `rm_text_shapes` locates. Nothing here infers, and what the tool cannot
do is therefore ABSENT rather than approximated:

* **no name.** `rm_sections._identity_lines` bounds the identity block but
  returns line indices, and returns none at all when no contact detail sits
  in that region. A `name` field would be this module inventing a recognizer,
  and the fidelity score would then measure the invention.
* **no date range.** `rm_role_lines.max_year` is the tool's entire date
  capability: the latest four-digit year on a line. There is no month, no
  start year, no open-ended marker, so a role carries `latest_year` and
  nothing that would read as a range.
* **no education or skills entries.** Neither is split into records anywhere
  in the tool; both are sections whose LINES are reported, and a consumer
  scores against those.

Shaped LIKE JSON Resume rather than as it: the names line up where a field
exists on both sides (`basics`, `work`, and a `sections` list that has no
counterpart there), and a field the tool cannot fill is left out rather than
emitted empty. A consumer reading this for a fidelity score therefore knows
that an absent field means "not recognized by this tool", never "absent from
this résumé".

Pure stage: every function takes its data as arguments and
opens nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

from . import rm_role_lines, rm_text_shapes
from .rm_model_parse import RawParse, SectionSpan
from .rm_model_structured import (
    StructuredBasics,
    StructuredParse,
    StructuredRole,
    StructuredSection,
)


def _values_at(text: str, spans: Sequence[tuple[int, int]]) -> tuple[str, ...]:
    """The substrings of `text` at each `(start, end)` span, stripped.

    Order follows the spans, which follow the document, so a consumer reading
    the first email gets the one written first.
    """
    return tuple(text[start:end].strip() for start, end in spans)


def _with_opening_bracket(text: str, start: int, end: int) -> tuple[int, int]:
    """`(start, end)` widened left over an area code's opening bracket.

    `rm_text_shapes._PHONE_CANDIDATE` begins at a DIGIT, because its callers
    redact and exclude a run rather than read it -- so on the commonest
    written form the span omits the bracket it opens with and a naive slice
    reads `555) 555-0117`. Harmless where the span is a region; wrong where
    it is a value, which is the difference this module exists to bridge.

    Narrow on purpose: the character immediately before the span must be the
    bracket, and the span must actually close it, so nothing widens over a
    stray bracket that belongs to the prose beside the number.
    """
    unbalanced = text.count(")", start, end) > text.count("(", start, end)
    if unbalanced and start > 0 and text[start - 1] == "(":
        return start - 1, end
    return start, end


def _basics(text: str) -> StructuredBasics:
    """The contact values in `text`, each sliced from the span that located it.

    Read over the WHOLE document rather than a contact section, matching what
    `rm_practices._contact_text` already does when no contact heading is
    named: a résumé rarely carries one, and the values are what a consumer
    scores.
    """
    return StructuredBasics(
        emails=_values_at(text, rm_text_shapes.email_spans(text)),
        phones=_values_at(
            text,
            [
                _with_opening_bracket(text, start, end)
                for start, end in rm_text_shapes.phone_spans(text)
            ],
        ),
        urls=_values_at(text, rm_text_shapes.url_spans(text)),
    )


def _sections(
    lines: Sequence[str], spans: Sequence[SectionSpan]
) -> tuple[StructuredSection, ...]:
    """Each span as a section: its canonical name, its heading line, its body.

    `span.start` is the heading line itself and `span.end` is exclusive
    (`SectionSpan`'s own contract), so the body is everything strictly
    between. Blank lines are dropped: they are a layout fact, and a consumer
    scoring whether a term was recovered gains nothing from them.
    """
    return tuple(
        StructuredSection(
            canonical=span.canonical,
            heading=lines[span.start] if span.start < len(lines) else span.name,
            lines=tuple(
                line
                for line in lines[span.start + 1 : min(span.end, len(lines))]
                if line.strip()
            ),
        )
        for span in spans
    )


def _work(parsed: RawParse, spans: Sequence[SectionSpan]) -> tuple[StructuredRole, ...]:
    """The recognized role entries, or `()` where no experience section was named.

    `span_for` returns `None` rather than an empty span for a résumé with no
    experience heading, and the empty tuple carries that through honestly:
    nothing was recognized, which is a different claim from a section that
    was found and held no roles -- and one a consumer can tell apart by
    looking for `experience` among the sections.
    """
    span = rm_role_lines.span_for("experience", spans)
    if span is None:
        return ()
    return tuple(
        StructuredRole(
            line=entry.text,
            continuation=entry.continuation,
            latest_year=rm_role_lines.max_year(entry.text),
        )
        for entry in rm_role_lines.role_entries(parsed, span)
    )


def build_parse(parsed: RawParse, spans: Sequence[SectionSpan]) -> StructuredParse:
    """Assemble what the tool recognized about `parsed` into one structure.

    `parsed` must be the RawParse whose `text` is the NORMALIZED text the
    `spans` index into -- `rm_ats_pipeline`'s `parsed_for_practices`, the
    same pairing `rm_practices.check` takes. Handing over the raw parse
    beside normalized spans would slice one document's lines with another's
    boundaries, which is why the two travel together everywhere in this
    project.
    """
    lines = rm_role_lines.lines_of(parsed)
    return StructuredParse(
        basics=_basics(parsed.text),
        sections=_sections(lines, spans),
        work=_work(parsed, spans),
    )
