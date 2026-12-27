"""Heading recognition and non-overlapping section spans.

`recognize` and `unrecognized_headings` are pure functions: both take
`lines`/`canonical` as arguments and never read `data/sections.json` --
the CLI edge loads that file once and passes its `"canonical"` mapping in,
per this project's "pure stages take their data as arguments" constraint.

Whether a piece of TEXT names a section is `rm_section_aliases`' question,
split out when this module crossed the 500-line cap; this one turns those
answers into spans over a document. `recognize` asks it twice per line --
of the line, then of the line's leading gutter-separated block -- which is
what a matcher that is a function of text alone makes possible.

`SectionSpan.start`/`.end` here are LINE INDICES into the caller's own
`lines` sequence, not character offsets into `RawParse.text`. `end` is
EXCLUSIVE -- one past the section's last line -- so spans are contiguous and
non-overlapping: `earlier.end <= later.start` always holds for any input
(proven for arbitrary text by the property test `test_fuzz_recognize` in
`tests/test_sections_fuzz.py`, the design contract). Note: `rm_model.SectionSpan`'s
own docstring describes `start`/`end` as character offsets into `RawParse.
text`; that predates this task's pinned design (this module's `lines:
Sequence[str]` signature has no character-offset mapping to produce a
char-offset span from). Flagged rather than silently reconciled --
correcting `rm_model.py`'s docstring is outside this task's
file list.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set as AbstractSet

from . import rm_heading_demotion
from .rm_model import Emphasis, SectionSpan, SpanOrigin
from .rm_offenders import quote_line
from .rm_section_aliases import canonical_for
from .rm_text_shapes import has_email, has_phone

#: A heading candidate line is short -- a resume heading is a label, not a
#: sentence -- which is what stops `unrecognized_headings` from mistaking a
#: long shouted sentence for an attempted section title.
_MAX_HEADING_WORDS = 6


def _aligned_leads(
    lines: Sequence[str], leads: Sequence[str | None]
) -> Sequence[str | None]:
    """`leads` when it covers `lines` exactly, else an all-abstaining sequence.

    Whole-sequence abstention rather than a per-index bounds check, and the
    reason is `rm_normalize.SourceMap.remap`'s: a parallel array that does not
    cover the lines it was measured against was measured on a DIFFERENT
    decomposition of the same document, so its indices are SHIFTED rather than
    merely short. Every value is then wrong instead of missing, and silently
    so. Reading the prefix would bound sections off another document's
    geometry; abstaining leaves the alias-only behavior standing.
    """
    if len(leads) == len(lines):
        return leads
    return [None] * len(lines)


def _heading_for(
    line: str,
    lead: str | None,
    canonical: Mapping[str, Sequence[str]],
) -> tuple[str, str] | None:
    """The `(canonical, heading text)` a line names, or None.

    The WHOLE line is tried first, so a standalone heading resolves exactly as
    it always has and geometry can only ever ADD a span, never move one.
    Failing that, the line's leading gutter-separated block is tried against
    the same exact alias comparison -- which is what recovers a heading drawn
    beside its body text instead of above it.

    **The second element is the heading TEXT, not the line**, and that is the
    difference between naming a section and quoting one. A merged row reads
    `EXPERIENCESenior Engineer, Example Corp, 2019-2026`; reporting that as
    the heading would put a job title and a date range into every heading the
    report prints. `SectionSpan.name` takes this instead.
    """
    direct = canonical_for(line, canonical)
    if direct is not None:
        return direct, line
    if lead is None:
        return None
    canon = canonical_for(lead, canonical)
    return None if canon is None else (canon, lead)


def _heading_matches(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    emphasis: Sequence[Emphasis],
    leads: Sequence[str | None],
) -> tuple[list[tuple[int, str, str]], frozenset[int]]:
    """Every heading line paired with its name, and the ones demoted as subordinate.

    The single place both halves of the rule live: which lines ATTEMPT a
    heading, and which of those `_demote_subordinate_headings` then reads as
    an entry title inside a named section. `recognize` takes the first and
    `subordinate_heading_lines` the second, so the boundary decision and the
    advice about it cannot disagree -- the same discipline that has
    `unrecognized_headings` read `spans` rather than re-derive them.
    """
    aligned = _aligned_leads(lines, leads)
    identity = _identity_lines(lines, canonical, aligned)
    matches: list[tuple[int, str, str]] = []
    for index, line in enumerate(lines):
        named = _heading_for(line, aligned[index], canonical)
        if named is not None:
            canon, heading = named
            matches.append((index, heading, canon))
        elif (
            index not in identity
            and index < len(emphasis)
            and emphasis[index] is Emphasis.HEADING
            and line.strip()
        ):
            matches.append((index, line, ""))
    demoted = rm_heading_demotion.demote_subordinate_headings(lines, matches)
    return [match for match in matches if match[0] not in demoted], demoted


def subordinate_heading_lines(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    emphasis: Sequence[Emphasis] = (),
    leads: Sequence[str | None] = (),
) -> frozenset[int]:
    """Line indices `recognize` read as ENTRY TITLES rather than section headings.

    The demotion decision, exposed so `unrecognized_headings` can read it
    instead of re-deriving it. Without that, a demoted all-caps title is a
    line that attempts a heading and bounds no section -- exactly what that
    check reports -- so it advised renaming a job title on 7 layout-corpus
    documents whose titles this rule had deliberately absorbed.

    Empty for every caller holding only text, since nothing is demoted
    without typography to demote.
    """
    return _heading_matches(lines, canonical, emphasis, leads)[1]


# fuzz-target
def recognize(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    emphasis: Sequence[Emphasis] = (),
    leads: Sequence[str | None] = (),
) -> list[SectionSpan]:
    """Recognize every heading line in `lines` and pair it with its section span.

    Each recognized line becomes one `SectionSpan` running from that line
    (inclusive) to the next recognized line (exclusive), or to `len(lines)`
    for the last one -- contiguous and non-overlapping by construction,
    proven never to violate `earlier.end <= later.start` for arbitrary text
    by the property test `test_fuzz_recognize`.

    **`emphasis` lets typography bound a section the alias table cannot
    name.** A line the seams measured as `HEADING` becomes a boundary even
    with no alias match, carrying `SpanOrigin.EMPHASIS` -- it bounds a section
    without claiming to BE one, because there is no alias to name it. This is
    what stops a heading like "Core Skills" from having its content swallowed
    by the section above it.

    **That distinction is carried by `origin`, never by an empty `canonical`.**
    The empty string used to mean both "no alias names this" and "this line
    was not claiming a name", and a consumer could not tell which -- see
    `SpanOrigin` for the check that read the second and accused 297 of 350
    corpus documents on the strength of it.

    **`leads` lets GEOMETRY name a heading the line stream has swallowed.**
    Reading order is rebuilt from vertical position alone, so a layout that
    draws a section heading in a left gutter beside its first body row merges
    the two into one line -- and that line is not the heading, so no alias
    matches it. `rm_pdf_lines` measures each line's leading gutter-separated
    block; a block that names a section bounds one, carrying
    `SpanOrigin.ALIAS`, because the alias table did name it. Measured on a
    350-document layout corpus, 53 documents produced NO spans at all for
    exactly this reason.

    The heading text, not the merged line, becomes `name` -- see
    `_heading_for`.

    **A known residual, stated rather than hidden.** The heading word stays
    fused into its line's text, so `label_heading_lines` cannot exclude it
    from vocabulary the way it does for a standalone heading: the word is
    inside a line that also carries real content, and the word-count guard
    there correctly refuses to drop the whole line. Splitting the line stream
    would fix it and would move every check that reads text; bounding the
    section is the larger win and is taken alone.

    Passing no `emphasis` and no `leads` keeps the alias-only behavior
    exactly, which is what every caller holding only text gets -- and what
    DOCX and plain text get, since neither format declares the coordinates a
    gutter is measured in.

    The identity block is excluded: a name is frequently the largest text on
    a resume, and treating it as a heading would open a spurious section
    covering the contact details -- the same reason `unrecognized_headings`
    exempts it too. `_identity_lines` decides how far that block reaches.
    """
    matches, _subordinate = _heading_matches(lines, canonical, emphasis, leads)
    spans: list[SectionSpan] = []
    for position, (start, name, canon) in enumerate(matches):
        end = matches[position + 1][0] if position + 1 < len(matches) else len(lines)
        spans.append(
            SectionSpan(
                name=name,
                canonical=canon,
                start=start,
                end=end,
                origin=SpanOrigin.ALIAS if canon else SpanOrigin.EMPHASIS,
            )
        )
    return spans


def front_matter_end(spans: Sequence[SectionSpan]) -> int:
    """The first line index that is NOT front matter: the earliest heading's own line.

    Front matter is the name-and-contact block above every recognized
    heading, and three checks need that boundary for the same reason --
    it holds IDENTITY rather than prose. Downstream checks skip it so an
    all-caps name is not read as one finding per word and a name or
    callsign is not counted as vocabulary the résumé chose. It lived as an
    inline expression in the first consumer, which is one copy short of a
    shared fact.

    **`0` when no span was recognized, never `len(lines)`.** A résumé whose
    headings the alias table cannot name has no front matter to speak of,
    and treating the whole document as front matter would silently disable
    every consumer at once -- each would then report a clean empty result
    that reads exactly like a résumé with nothing in it. That is the
    fails-quietly shape this project keeps writing rules against, and every
    consumer pins the case in its own tests rather than trusting this note.
    """
    return min((span.start for span in spans), default=0)


def label_heading_lines(lines: Sequence[str], spans: Sequence[SectionSpan]) -> set[int]:
    """Line indices that are a section LABEL and hold no vocabulary of their own.

    A heading names the résumé's structure; it is not a word the writer chose
    to describe themselves. Counted as vocabulary it competes for room in
    every frequency report -- `CERTIFICATIONS` reached DISTINCTIVE TERMS on a
    real résumé, and a heading reached `profile`'s PHRASES on another.

    **In `quality` the miss is mostly invisible, which is why it was worth
    closing.** That report applies a general-English frequency floor, which
    MOST canonical heading words clear (`contact` at 141,090 occurrences,
    `experience` at 77,975); the ones that fall under it are the uncommon
    two, `certifications` (52) and `publications` (576), and those are what
    show. Whether the defect appears depends on which words a writer named
    their sections with. No count of how many clear it is stated here on
    purpose: the floor is a live lookup into a shipped corpus and the
    category set grows, so a tally is a second source of truth that goes
    stale silently -- one did, when four cited categories were added and all
    four cleared it. `profile`
    applies no such floor and counted every heading, always.

    **Short lines only, and that is the safety half.** An alias-matched
    heading is a label by construction, since `recognize` compares the WHOLE
    stripped line against the alias table. A typography-detected one
    (`SpanOrigin.EMPHASIS`) is matched on boldness instead, so a bold
    "Skills: Python, SQL, Docker, ..." is a heading span that also carries
    real content; excluding it wholesale would delete vocabulary silently.
    `_MAX_HEADING_WORDS` already encodes "a heading is a label, not a
    sentence" and is reused rather than reinvented. The trade matches the one
    `_compound_canonical` settled: a miss someone can see beats damage they
    cannot.

    Paired with `front_matter_end`: together they are the two positions that
    hold identity and structure rather than prose.
    """
    labels: set[int] = set()
    for span in spans:
        if not 0 <= span.start < len(lines):
            continue
        words = lines[span.start].split()
        if 1 <= len(words) <= _MAX_HEADING_WORDS:
            labels.add(span.start)
    return labels


def _looks_like_heading(line: str) -> bool:
    """A conservative, text-only guess at whether a line is an attempted heading.

    All-uppercase and short is the signal used: `str.isupper()` requires at
    least one cased character and rejects mixed-case content, so an
    ordinary Title-Case company name or job title ("Acme Corp") is never
    mistaken for a heading, while a creative all-caps section title ("MY
    SUPERPOWERS") is caught. This under-detects Title-Case creative
    headings -- no font/layout signal reaches this text-only stage to
    distinguish "State University" the school from a genuine Title-Case
    heading -- a deliberate, documented trade-off: fewer false positives on
    body text, at the cost of missing some non-all-caps creative headings.
    """
    stripped = line.strip()
    words = stripped.split()
    return (
        bool(stripped) and 1 <= len(words) <= _MAX_HEADING_WORDS and stripped.isupper()
    )


#: How far below the first non-blank line a contact detail may sit and still
#: mark that line as a NAME block, in a document that names NO section. It is
#: the fallback bound only: where a section IS named, the document supplies a
#: real boundary and this number is not consulted. A résumé's contact block
#: sits at the very top; one at the FOOT of the document is a different shape
#: and must not retroactively license the opening line.
_CONTACT_BLOCK_LINES = 5


def _first_named_line(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    leads: Sequence[str | None],
) -> int | None:
    """Index of the first line that NAMES a section, or None when none does.

    Reads `leads` for the same reason `recognize` does: a side-gutter heading
    names a section, so it must bound identity too. Without it this module
    would disagree with itself -- `recognize` opening a span at a line that
    `_identity_lines` still believes sits above every heading.
    """
    for index, line in enumerate(lines):
        if _heading_for(line, leads[index], canonical) is not None:
            return index
    return None


def _identity_lines(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    leads: Sequence[str | None] = (),
) -> frozenset[int]:
    """Line indices holding the résumé's IDENTITY rather than any section of it.

    A name typed in capitals matches `_looks_like_heading` exactly -- it is
    short and all-caps -- so without this the report advised renaming a
    heading that was never a heading, and typography opened a spurious
    section swallowing the contact details beneath it.

    **The region is bounded by the document, not by a count.** This asked
    whether a contact detail sat within `_CONTACT_BLOCK_LINES` non-blank
    lines of the first one, which is a single-column geometry assumption
    extraction does not preserve: across the layout corpus the email lands
    above the name, below a job title, or seven lines down past a location
    and a tagline, and the window then misses. Identity is instead everything
    ABOVE the first heading that names a section, up to and including the last
    contact detail in it -- a boundary the document itself states.

    **Where nothing names a section there is no such boundary, and none is
    invented**: the old single-line rule stands unchanged, because widening
    an unanchored region would swallow whatever creative heading came next.
    `front_matter_end` refuses the same guess for the same reason.

    The exemption stays CONDITIONAL on a contact detail actually being in the
    region rather than blanket-exempting what sits above the first section,
    so a document that opens with a genuine creative heading and no contact
    block is still reported, and the check cannot be silenced by reordering.

    The first NON-BLANK line is the subject, not line index 0: DOCX
    extraction preserves empty paragraphs and PDF extraction has none, so
    an index-based rule would behave differently per format.
    """
    non_blank = [index for index, line in enumerate(lines) if line.strip()]
    if not non_blank:
        return frozenset()
    named = _first_named_line(lines, canonical, _aligned_leads(lines, leads))
    window = (
        [index for index in non_blank if index < named]
        if named is not None
        else non_blank[:_CONTACT_BLOCK_LINES]
    )
    contacts = [
        index for index in window if has_email(lines[index]) or has_phone(lines[index])
    ]
    if not contacts:
        return frozenset()
    if named is None:
        return frozenset({non_blank[0]})
    return frozenset(index for index in window if index <= max(contacts))


def unrecognized_headings(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    spans: Sequence[SectionSpan] = (),
    leads: Sequence[str | None] = (),
    subordinate: AbstractSet[int] = frozenset(),
) -> list[str]:
    """Return every attempted heading that BOUNDS NO SECTION, quoted for the report.

    Reported, never swallowed: a creative section title like "MY
    SUPERPOWERS" would otherwise vanish from the analysis with no trace
    that a section existed there at all.

    **`spans` is what keeps this check's claim true.** The finding is filed
    `mechanical`, and its mechanical consequence is misattribution -- a
    heading that bounds nothing leaves its content attributed to the section
    above. Once typography rescues a heading into bounding its own span that
    consequence is gone, so reporting it would assert something false rather
    than merely something minor. Its WORDING is then reported by nothing:
    `standard_section_names` once claimed that ground and was retired, because
    judging only alias-recognized spans left it unable to fail. That is an
    accepted cost, not an oversight -- no text-only test separates a creative
    section title from a styled job title. Where such a heading names a block
    this tool expects, the PARSABILITY block still reports the block missing.

    The bound set is READ from `spans` rather than re-derived, so this
    function cannot disagree with `recognize` about what bounds a section.
    Passing no `spans` reports every attempted heading -- which is exactly
    right for a caller holding only text, and for plain text, where nothing
    bounds anything because emphasis abstains.

    **`subordinate` is the other half of that same discipline.** A line
    `recognize` demoted from heading to entry title bounds no section BY
    DESIGN, and its content reads as part of the section above deliberately,
    so reporting it would advise renaming a job title. The set comes from
    `subordinate_heading_lines`, which reads the decision `recognize` acted
    on rather than re-deriving it; empty for a caller holding only text,
    where nothing is demoted.
    """
    return [
        quote_line(lines[index])
        for index in unrecognized_heading_lines(
            lines, canonical, spans, leads, subordinate
        )
    ]


def unrecognized_heading_lines(
    lines: Sequence[str],
    canonical: Mapping[str, Sequence[str]],
    spans: Sequence[SectionSpan] = (),
    leads: Sequence[str | None] = (),
    subordinate: AbstractSet[int] = frozenset(),
) -> list[int]:
    """Line indices of every attempted heading that bounds no section.

    The index form of `unrecognized_headings`, which renders these same
    lines for the report. Split out because a SECOND caller needs to know
    WHERE such a heading sits rather than what it says: downstream checks stop a
    list-section exclusion at one, so that accomplishment bullets under a
    creative heading are not swallowed by whichever section happens to
    precede it.

    **That second use is narrower than the one this project rejected**, and
    the difference is the cost of being wrong. Using `_looks_like_heading`
    to bound section spans GLOBALLY was killed by a real case -- a bare
    all-caps `SQL` line inside a skills list would truncate the section and
    silently lose the rest of it. Here a misfire only ends an exclusion
    early, which puts some list rows back in front of a lexicon that will
    mostly reject them: visible noise rather than silent loss.
    """
    aligned = _aligned_leads(lines, leads)
    identity = _identity_lines(lines, canonical, aligned)
    bounded = {span.start for span in spans}
    return [
        index
        for index, line in enumerate(lines)
        if index not in identity
        and index not in bounded
        and index not in subordinate
        and _heading_for(line, aligned[index], canonical) is None
        and _looks_like_heading(line)
    ]
