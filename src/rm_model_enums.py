"""The shared verdict enums, used across several `rm_model` report groups.

Split out of `rm_model.py` when that module crossed its 500-line cap; see `rm_model`'s own module docstring for the split's
full rationale and for the design contract (frozen+slots semantics, the
mutable-dict-field exception, `Literal`-vs-`StrEnum`) that applies uniformly
across every `rm_model_*` submodule and is stated once there, not repeated
per file.

This module holds the project's verdict vocabulary rather than any one
group's own detail -- enums a `rm_model_*` group module reads to describe
what a check found, not what the group itself measures. Some (`Severity`,
`Outcome`, `BasisKind`) are already read by more than one group's finding
type; others are read by a single group today and stay here anyway,
because giving every verdict enum one shared, dependency-free home -- this
module imports nothing but the stdlib -- is what keeps the split's import
graph a DAG: any group module that needs one of them imports it from here,
never from whichever sibling group happened to define a dataclass that
also uses it, so no two group modules ever need each other.
"""

from __future__ import annotations

from enum import StrEnum


class Emphasis(StrEnum):
    """How prominently one line is set, relative to its own document's body text.

    Deliberately NOT a style name and NOT a point size: both are
    format-specific and cannot converge. A DOCX carries style names and run
    sizes, a PDF carries glyph sizes, and the only quantity both can express
    is *emphasis relative to this document's own modal body size*.

    `UNKNOWN` must never be treated as `BODY`. A plain-text resume carries no
    typography at all, and a check that quietly passes when it did not run is
    worse than no check -- the same reason `N/A` is kept distinct from `PASS`.
    """

    HEADING = "heading"
    BODY = "body"
    UNKNOWN = "unknown"


class SpanOrigin(StrEnum):
    """How a `SectionSpan` came to be recognized -- by NAME, or by typography alone.

    `SectionSpan.canonical` used to carry this fact implicitly: an empty
    string meant both "the alias table does not name this section" and "this
    line was never claiming to be a section name". Those are different
    statements, and a consumer reading the empty string could not tell which
    one it had. `rm_practices`' `standard_section_names` read it as the
    second and so accused every typographically-emphasized line of being a
    badly-named section -- across a 350-document layout corpus that meant icon
    glyphs, image alt-text, city lines, job titles and the candidate's own
    name, and the check returned `clean` on no document at all.

    **That check no longer exists, and this enum still does.** Separating the
    claims left it unable to reach `VIOLATED` at all, so it was retired rather
    than reworded, and no check now branches on `origin`. What the field earns
    without one is the `__post_init__` invariant below: it makes "the table
    does not name this" unstateable as "this is badly named", so the defect
    cannot be re-derived from `canonical` by the next reader.

    `ALIAS` is a claim about the line's WORDS: it matched the alias table, so
    the document named this section and the name is one this tool knows.
    `EMPHASIS` is a claim about the line's TYPOGRAPHY and nothing else: it was
    set like a heading, so it bounds a section, but the alias table cannot
    name it and no text-only test can tell a creative section title from a
    styled job title -- that was measured, not assumed. A check about naming
    must therefore read `ALIAS` spans only.

    The two are kept consistent with `canonical` by `SectionSpan.__post_init__`
    rather than by convention, so a span cannot claim one and carry the other.
    """

    ALIAS = "alias"
    EMPHASIS = "emphasis"


class Severity(StrEnum):
    """Finding severity, ordered least to most serious."""

    INFO = "info"
    WARN = "warn"
    FAIL = "fail"


class Outcome(StrEnum):
    """What a check DID, held apart from how bad a violation of it would be.

    `configured_severity` used to carry both facts, and they collided at
    `INFO`: `status_label` had no other field to read, so a check the
    operator had merely quieted rendered as one the document passed. A
    `no_embedded_headshot` graded `info` reported `PASS` on a resume that
    genuinely carried a headshot.

    `VIOLATED` is the only outcome `counts_as_failure` acts on, and the only
    one whose row renders as its configured severity. `CLEAN` renders `PASS`
    whatever is configured. `NOT_MEASURED` and `DISABLED` both mean no
    verdict was produced -- they are kept distinct because a reader needs to
    know whether the input could not answer or the operator switched the
    check off, and because `AtsFinding.applicable` is derived from the pair.
    """

    VIOLATED = "violated"
    CLEAN = "clean"
    NOT_MEASURED = "not_measured"
    DISABLED = "disabled"


class BasisKind(StrEnum):
    """What KIND of grounding a check rests on -- provenance, not a citation.

    Most resume conventions this tool checks have no authoritative source:
    no ATS vendor publishes a margin threshold or a page limit. Declaring the
    kind is honest where a bibliography would not be, and it is the more
    useful signal anyway -- it tells a reader which findings are physics and
    which are taste, so a `CONVENTION` finding can be argued with.

    `MECHANICAL`: follows from how parsers and extractors physically behave,
    and is checkable independently of anyone's opinion. `MEASURED`: derived
    from an experiment this project actually ran, with the method named in
    the note. `CONVENTION`: widely-followed practice with no authority behind
    it. `CITED`: a real, individually-verified source -- deliberately unused
    by the `ats` rules, because none of them had one that survived checking.
    """

    MECHANICAL = "mechanical"
    MEASURED = "measured"
    CONVENTION = "convention"
    CITED = "cited"


class MetadataSource(StrEnum):
    """Which container a `MetadataField` was read from.

    Two per format, and the report names them because the fix differs: a
    PDF's `INFO` dictionary and `XMP` packet are cleared by different
    export settings, and a DOCX's `CORE` properties are what Word's
    document inspector removes while `APP` properties (company, template,
    editing time) sit in a part it does not always show.
    """

    INFO = "info"
    XMP = "xmp"
    CORE = "core"
    APP = "app"


class MarginSource(StrEnum):
    """Whether a `Typography`'s margins were MEASURED or DECLARED.

    The distinction exists because the two can legitimately disagree
    without either being wrong. A PDF's margin is measured: the gap
    between the page box and the union of rendered character bounding
    boxes (`rm_margins.tightest_margins_in`), so it answers "how much
    white space actually surrounds the text". A DOCX's margin is
    declared: read straight off `python-docx`'s section properties
    (`rm_ingest._ingest_docx`'s own comment calls this "declared
    metadata, never something that needs measuring from"), so it answers
    "what page setup does the document claim". Content can overhang a
    declared margin without the section properties ever changing -- a
    document can genuinely set one-inch margins in its page setup and
    still lay text past that edge. Reporting one number's provenance as
    the other's sends a reader to fix the wrong thing: page setup when
    the real defect is overhanging content, or the reverse.

    `None` on `Typography.margin_source` means there are no margins at
    all (the plain-text path, where `margins_in` stays empty) -- never
    "unknown provenance" for a margin that is genuinely there.
    """

    MEASURED = "measured"
    DECLARED = "declared"
