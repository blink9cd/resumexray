"""How one résumé line is classified: bullet, role header, or date.

**`role_lines` is the answer to "which of these lines are roles", and it is
here rather than in `rm_practices` for the reason the split below states:
everything here answers what KIND a line is, and `rm_practices` decides what
to report about the answers. Two rules narrow the candidates, neither
subsuming the other -- one reads how a line is SET, the other where it SITS.

Split out of `rm_practices` when that module crossed the 500-line cap. The cut
is by RESPONSIBILITY, not by size: everything here answers "what kind of line
is this", while `rm_practices` decides what to report about the answers. The
`_severity` helper deliberately stayed behind -- it reads configuration, not
lines.

**The cost of getting `is_bullet_line` wrong is asymmetric, and was seen in
the field.** An undetected bullet is not merely uncounted: `role_candidate_
lines` promotes it to a ROLE HEADER, and `dates_on_every_role` then reports it
as undated -- "27 of 33 role line(s)" for a résumé holding six. The same
asymmetry is why a wrapped bullet's continuation must be excluded here rather
than filtered downstream.

Pure stage: every input arrives as an argument and nothing here reads a file.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import NamedTuple

from . import rm_bullets, rm_indent
from .rm_model import RawParse, SectionSpan
from .rm_markers import opens_with_symbol_marker


#: Bullet/detail-line markers, kept as a small local convention rather than
#: reading `data/sections.json`'s `bullet_markers` -- this module's signature
#: (`check(parsed, spans, config)`) has no channel for that file's contents,
#: and a role-vs-bullet-line distinction only needs "does this line look like
#: a detail bullet," not the full canonical glyph list.
#:
#: An UNLISTED glyph is handled structurally instead, by `rm_markers.
#: opens_with_symbol_marker` -- shared rather than re-duplicated here because
#: it reads no data file, so the reason this list stays local does not apply
#: to it. The cost of missing one is asymmetric and was seen in the field: an
#: undetected bullet is not merely uncounted, `role_candidate_lines` promotes
#: it to a ROLE HEADER, and `dates_on_every_role` then reports it as an
#: undated role ("27 of 33 role line(s)" for a resume holding six).
BULLET_GLYPHS = ("•", "▪", "●", "◦", "‣", "⁃", "·", "-", "*", "–", "—")

#: A leading indent this deep (with no bullet glyph) is also treated as detail
#: content, not a role/company header line -- mirrors `rm_normalize.
#: identify_bullets`'s own indent convention.
BULLET_INDENT_MIN = 2

# Word-boundary anchored so a 4-digit year run inside a longer digit string
# (never true for real dates, but true for phone numbers) is not treated as
# a date; the `(19|20)` prefix keeps them to a plausible career-year range.
MONTH_YEAR_DATE = re.compile(
    r"\b(?:"
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
    r")\.?\s+(?:19|20)\d{2}\b",
    re.IGNORECASE,
)
SLASH_DATE = re.compile(r"\b(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}\b")
DASH_NUMERIC_DATE = re.compile(r"\b(?:0?[1-9]|1[0-2])-(?:19|20)\d{2}\b")
ISO_YEAR_MONTH = re.compile(r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])\b")
BARE_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")

#: Sentinel year returned by `max_year` for ongoing roles (`Present`/`Current`/`Now`).
_CURRENT_ROLE_YEAR = 9999
_PRESENT_TOKEN = re.compile(
    r"(?:[-–—]|\bto\b)\s*(?:present|current|now)\b", re.IGNORECASE
)


def lines_of(parsed: RawParse) -> list[str]:
    """The résumé's physical lines, as extracted.

    One accessor rather than `parsed.text.splitlines()` scattered through the
    checks, so every consumer agrees on what "a line" is -- the distinction
    that matters once `rm_bullets` rejoins some of them into logical bullets.
    """
    return parsed.text.splitlines()


def span_for(canon: str, spans: Sequence[SectionSpan]) -> SectionSpan | None:
    """The span whose canonical name is `canon`, or None when the résumé has none.

    None is the honest answer, not an empty span: a résumé with no EXPERIENCE
    heading has not "got an empty experience section", and the checks that
    depend on one report not-applicable rather than passing vacuously.
    """
    for span in spans:
        if span.canonical == canon:
            return span
    return None


def is_bullet_line(line: str, *, at_list_indent: bool | None = None) -> bool:
    """Whether `line` reads as a detail bullet rather than a role/company header.

    Routes, widest first: the page says the line sits at a list indent, a
    glyph from `BULLET_GLYPHS`, an unlisted symbol recognized by shape, or a
    deep enough indent in the text. Missing one is expensive and asymmetric --
    see the module docstring.

    `at_list_indent` is what `rm_indent.list_indent_flags` measured for this
    line, or `None` where the format declares no coordinates. It is the same
    signal `rm_normalize.identify_bullets` reads, and it is here for the
    reason the module docstring gives: on a layout whose list markers never
    reach the text layer -- 36.9% of a 350-document corpus -- every bullet in
    the résumé is otherwise promoted to a ROLE, and then reported as undated.

    The veto is deliberately NOT applied here, and that asymmetry is the
    point. `identify_bullets` refuses a weak marker the page contradicts
    because over-counting a bullet skews a metric; here a missed bullet
    becomes a phantom role and a wrong verdict, so an unindented hyphen stays
    a detail line. The two detectors already differ on purpose -- this one
    carries its own `BULLET_GLYPHS` -- and they differ in the direction each
    can afford.
    """
    stripped = line.lstrip()
    indent = len(line) - len(stripped)
    return (
        bool(at_list_indent)
        or stripped.startswith(BULLET_GLYPHS)
        or opens_with_symbol_marker(stripped)
        or indent >= BULLET_INDENT_MIN
    )


def bullet_line_flags(parsed: RawParse) -> list[bool]:
    """`is_bullet_line` over the whole résumé, with the page's geometry applied.

    One place builds the map, so `role_candidate_indices` and
    `role_candidate_lines` cannot drift into asking the question differently
    -- they already share `lines_of` for exactly that reason.

    `RawParse.line_left_edge` is parallel to `lines_of(parsed)` (both are the
    EXTRACTED lines), so no re-indexing is needed here. That is not true of
    downstream stages that measure on extracted lines and detect on
    normalized ones, and must remap across the gap.
    """
    lines = lines_of(parsed)
    # Geometry is a FALLBACK here for the same measured reason it is one in
    # `rm_normalize.identify_bullets`: a résumé whose markers already work
    # has its list, and adding every indented line to it adds whatever that
    # stylesheet happened to inset. Asked of the whole document, once.
    if any(is_bullet_line(line) for line in lines):
        return [is_bullet_line(line) for line in lines]
    indented = rm_indent.list_indent_flags(parsed.line_left_edge)
    return [
        is_bullet_line(
            line, at_list_indent=indented[index] if index < len(indented) else None
        )
        for index, line in enumerate(lines)
    ]


def role_candidate_indices(
    parsed: RawParse, span: SectionSpan
) -> list[tuple[int, str]]:
    """`role_candidate_lines`, keeping each line's index into `lines_of`.

    The index is what lets a caller read the line's typography out of
    `RawParse.line_emphasis` / `line_italic`, which are parallel to those
    same lines. `role_candidate_lines` stays the text-only view because most
    callers want only the text, and threading indices they discard would make
    every one of them noisier to read.
    """
    lines = lines_of(parsed)
    bullets = bullet_line_flags(parsed)
    continuations = rm_bullets.continuation_flags(
        lines, bullets, heading_lines={span.start}
    )
    return [
        (index, lines[index])
        for index in range(span.start + 1, min(span.end, len(lines)))
        if lines[index].strip() and not bullets[index] and not continuations[index]
    ]


def line_signature(parsed: RawParse, index: int) -> tuple[object, object]:
    """How prominently, and in what slant, line `index` is set.

    The pair a role line is recognized BY -- see `rm_practices`'s
    `dates_on_every_role`. Two axes because they are independent and either
    alone is blind to a real distinction: size misses italics at body size,
    slant misses a larger upright sub-heading.

    A missing entry reads as unknown rather than as a default, so a document
    whose typography was never measured compares equal to itself and no line
    is excluded on evidence that does not exist.
    """
    emphasis = parsed.line_emphasis
    italic = parsed.line_italic
    return (
        emphasis[index] if index < len(emphasis) else None,
        italic[index] if index < len(italic) else None,
    )


def role_candidate_lines(parsed: RawParse, span: SectionSpan) -> list[str]:
    """Non-blank, non-bullet, non-CONTINUATION lines under a heading.

    The continuation clause is what stops a wrapped bullet becoming a role.
    A bullet that wraps puts its second line here with no marker on it, and
    this function's answer feeds `dates_on_every_role` and
    `reverse_chronological` -- so before `rm_bullets` existed, a resume with
    one correctly dated role and three wrapped bullets reported "2 of 3 role
    line(s) have no visible date", and a year mentioned in passing inside a
    bullet ("...unchanged since 2011") made a correctly ordered resume WARN as
    out of order. The second is a wrong verdict, not a noisy count.

    `continuation_flags` is passed this module's OWN `is_bullet_line` map
    rather than `rm_normalize.identify_bullets`: the two detectors differ
    here deliberately (this one carries `BULLET_GLYPHS`), and sharing the
    join RULE while each keeps its own detector is exactly why that helper
    takes the bullet map as an argument.
    """
    lines = lines_of(parsed)
    bullets = bullet_line_flags(parsed)
    continuations = rm_bullets.continuation_flags(
        lines, bullets, heading_lines={span.start}
    )
    return [
        lines[index]
        for index in range(span.start + 1, min(span.end, len(lines)))
        if lines[index].strip() and not bullets[index] and not continuations[index]
    ]


def max_year(line: str) -> int | None:
    """The latest four-digit year on `line`, or None if it carries no date.

    The latest rather than the first: a role line reads "2018-2021", and the
    END year is what orders roles against each other. Ongoing roles that pair
    a year with `Present`, `Current`, or `Now` return `9999` so they sort
    ahead of any finished role.
    """
    years = [int(match.group(0)) for match in BARE_YEAR.finditer(line)]
    if not years:
        return None
    if _PRESENT_TOKEN.search(line):
        return _CURRENT_ROLE_YEAR
    return max(years)


#: The date families `format_examples` recognizes, in the order it reports
#: them. Lives here beside the patterns themselves rather than with the check
#: that consumes it: `consistent_date_format` decides what to say about two
#: families appearing together, but WHICH families exist is a property of how
#: a line is read.
DATE_FORMAT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("month_year", MONTH_YEAR_DATE),
    ("numeric_slash", SLASH_DATE),
    ("numeric_dash", DASH_NUMERIC_DATE),
    ("iso_year_month", ISO_YEAR_MONTH),
)


def format_examples(text: str) -> list[tuple[str, str]]:
    """Each date format present, paired with the first line that uses it.

    Ordered by `DATE_FORMAT_PATTERNS` rather than alphabetically, so the
    reported order is the declared one and stays stable as formats are
    added. Naming a line per format is what lets a reader see WHICH entries
    disagree; the format names alone say only that two of them exist.
    """
    lines = text.splitlines()
    found: list[tuple[str, str]] = []
    for name, pattern in DATE_FORMAT_PATTERNS:
        example = next((line for line in lines if pattern.search(line)), None)
        if example is not None:
            found.append((name, example))
    return found


#: How many dated entries a section needs before their shared shape counts as
#: this document's entry FORMAT rather than a coincidence. Two is the smallest
#: number that can show a repetition at all.
_MIN_ENTRIES_FOR_A_FORMAT = 2


def _entry_continuations(
    parsed: RawParse, span: SectionSpan, candidates: list[tuple[int, str]]
) -> set[int]:
    """Line indices that continue the entry above rather than starting a new one.

    The commonest résumé layout puts the title and its dates on one line and
    the employer and location on the next. Both are candidates and only the
    first carries a date, so a document of seven such entries reported seven
    undated roles -- on a résumé whose dates were all perfectly visible.

    **Document-relative, like the typographic rule beside it.** One dated
    line followed by an undated one proves nothing; a MAJORITY of them
    followed that way is the shape of this document's entries. A résumé that
    dates most of its roles and genuinely omits one shows no such pattern and
    is still reported -- which is the case this must not swallow.

    **Adjacency is measured on RAW LINES, never on the candidate list.**
    Bullets are not candidates, so on that list an undated role sitting three
    bullets below a dated one looks adjacent to it. Reading adjacency there
    would have excluded exactly the true positive this check exists for.
    """
    lines = lines_of(parsed)
    candidate_at = dict(candidates)
    dated = [index for index, line in candidates if max_year(line) is not None]
    followers: set[int] = set()
    for index in dated:
        following = next(
            (
                later
                for later in range(index + 1, min(span.end, len(lines)))
                if lines[later].strip()
            ),
            None,
        )
        if (
            following is not None
            and following in candidate_at
            and max_year(candidate_at[following]) is None
        ):
            followers.add(following)
    # A strict majority AND a floor of two dated entries. The majority keeps
    # half-and-half ambiguous, so it is reported rather than guessed at. The
    # floor is what stops ONE instance counting as a format: a single dated
    # role followed by a single undated one is mechanically identical to a
    # two-line entry, and reading it as one would swallow exactly the case
    # this check exists for. `bullet_style` sets its own consistency floor
    # for the same reason -- below it, a 1-1 split is not evidence of a
    # style.
    if len(dated) < _MIN_ENTRIES_FOR_A_FORMAT:
        return set()
    return followers if len(followers) * 2 > len(dated) else set()


class RoleEntry(NamedTuple):
    """One recognized role: the line itself, where it sits, and what continues it.

    The entry-boundary primitive, made public when `rm_structured` needed to
    report an entry rather than a line. `line_index` is into `lines_of` (never
    `index`, which every tuple already answers to), so a
    caller can read the line's own typography out of `RawParse.line_emphasis`
    / `line_italic`; `continuation` is the second line of a two-line entry --
    the employer-and-location half of the commonest résumé layout -- and
    `None` where this document does not use that shape or this entry has no
    second line.

    It carries no date beyond what `max_year` reads, and deliberately: the
    tool parses no month and no start year, so an entry cannot honestly
    offer a range (`rm_structured`'s own tests hold that line).
    """

    line_index: int
    text: str
    continuation: str | None


def role_entries(parsed: RawParse, span: SectionSpan) -> list[RoleEntry]:
    """The role ENTRIES under `span`: each role line with the line that continues it.

    The structured half of `role_lines` below, which is now its text view.
    Both narrowings live here, in the order that matters -- entry
    continuations first, then the typographic signature -- so the two
    functions cannot disagree about what a role is.

    A continuation is reported only where `_entry_continuations` established
    the two-line shape for this document as a whole; on a résumé that sets
    one line per entry every `continuation` is `None`, which is the honest
    answer rather than the next line guessed at.
    """
    candidates = role_candidate_indices(parsed, span)
    continuations = _entry_continuations(parsed, span, candidates)
    kept = [(index, line) for index, line in candidates if index not in continuations]
    dated_shapes = {
        line_signature(parsed, index)
        for index, line in kept
        if max_year(line) is not None
    }
    lines = lines_of(parsed)
    return [
        RoleEntry(
            index,
            line,
            _continuation_after(index, continuations, lines),
        )
        for index, line in kept
        if not dated_shapes or line_signature(parsed, index) in dated_shapes
    ]


def _continuation_after(
    index: int, continuations: set[int], lines: Sequence[str]
) -> str | None:
    """The text of the continuation line belonging to the role at `index`, if any.

    The nearest following line that `_entry_continuations` classified as one,
    with nothing but blanks between -- the same adjacency that classified it,
    read forward instead of back.
    """
    for later in range(index + 1, len(lines)):
        if not lines[later].strip():
            continue
        return lines[later] if later in continuations else None
    return None


def role_lines(parsed: RawParse, span: SectionSpan) -> list[str]:
    """The lines under `span` that are ROLE entries, not subordinate headings.

    **The dated lines define what a role looks like in this document.** They
    are roles by construction -- nothing else in a résumé carries a date in
    that position -- so their typographic signature is the evidence. An
    undated line sharing it is a role missing its date; one that differs is
    something else, most often a sub-heading grouping the bullets below it.

    Nothing here encodes a convention. It does not know that italics mean a
    sub-heading, or that headings are larger; it knows only that these lines
    are set like the dated ones and those are not. A document distinguishing
    its sub-headings any other way `line_signature` can see is served by the
    same comparison, and one that distinguishes them in a way it cannot see
    is served no worse than before.

    **With no dated line there is nothing to compare against**, so every
    candidate stays a role. That is the honest reading rather than a
    limitation: a résumé whose experience section carries no date at all is
    exactly what this check exists to report, and excluding lines on evidence
    that does not exist would be inventing a distinction.

    Why this was needed: `role_candidate_lines` returns every non-blank,
    non-bullet, non-continuation line, and calling all of them roles reported
    four competency sub-headings on a real résumé as "4 of 6 role line(s)
    have no visible date". Its sub-headings were italic at BODY SIZE, which
    is why size alone (`rm_emphasis`) could not see them.

    `_entry_continuations` runs FIRST and handles the case typography cannot:
    a second real résumé set every line identically, and its undated lines
    were the employer half of a two-line entry. Neither rule subsumes the
    other -- one reads how a line is SET, the other where it SITS -- and a
    document can need either.
    """
    return [entry.text for entry in role_entries(parsed, span)]
