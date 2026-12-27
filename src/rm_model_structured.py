"""The structured-parse types: what an `ats` report says it RECOGNIZED.

The model half of `rm_structured`, split from it for the reason every
`rm_model_*` module exists: `rm_model_ats.AtsReport` carries a
`StructuredParse`, and the builder imports `rm_role_lines`, which imports
`rm_model` -- so holding the types beside the builder made a cycle. Types
here, recognition there, matching how `rm_model_ats` holds `AtsFinding` while
`rm_traps` builds them.

**Nothing in this module infers anything, and the absent fields are the
point.** There is no `name`, no start/end date pair and no education or
skills entry, because no recognizer in this tool produces any of them;
`rm_structured`'s own docstring records why each is missing. A consumer
scoring parse fidelity against these types therefore knows an absent field
means "this tool does not recognize it", never "this résumé lacks it".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StructuredBasics:
    """The contact values recovered from the document, as strings.

    `rm_text_shapes` returns `(start, end)` offsets rather than values,
    because its own callers redact and exclude rather than read. A consumer
    scoring whether an email was RECOVERED needs the string, so this is where
    the spans are sliced -- the one transformation in this module.

    Each is a tuple because a résumé may carry more than one of each, and
    because the empty tuple is the honest answer for a document that carries
    none. Deliberately no `name` and no `profiles`: the tool extracts
    neither (this module's own docstring says why).
    """

    emails: tuple[str, ...]
    phones: tuple[str, ...]
    urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StructuredSection:
    """One section the tool bounded: its canonical name, its heading, its lines.

    `canonical` is `""` where typography bounded the section without naming
    it (`SpanOrigin.EMPHASIS`), and that distinction is preserved rather than
    smoothed: a consumer must be able to tell a section this tool NAMED from
    one it merely found the edges of. `heading` is the line as the document
    wrote it, which is what a reader compares against when the canonical name
    is empty.

    `lines` excludes the heading line itself -- it is `heading` -- and runs to
    the span's exclusive end.
    """

    canonical: str
    heading: str
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StructuredRole:
    """One role entry the tool recognized inside the experience section.

    `line` is the role line as extracted and `continuation` its second line
    where this document sets entries over two (the title-and-dates then
    employer-and-location shape), `None` otherwise. `latest_year` is
    `rm_role_lines.max_year`'s answer for that line and the only date fact
    the tool has: no month, no start year, no range.
    """

    line: str
    continuation: str | None
    latest_year: int | None


@dataclass(frozen=True, slots=True)
class StructuredParse:
    """Everything the tool recognized about one résumé, shaped for a consumer.

    Carried on `AtsReport` and rendered by the JSON format alone: a human
    reading the report wants the verdicts, and printing this beneath them
    would double its length to restate what the CHECKS table already implies.

    A document the tool recognized nothing in yields empty collections rather
    than `None`. There is no abstention here and there should not be: every
    input format has a text layer, so this always ran -- unlike the trap rows,
    whose formats genuinely cannot answer.
    """

    basics: StructuredBasics
    sections: tuple[StructuredSection, ...]
    work: tuple[StructuredRole, ...]
