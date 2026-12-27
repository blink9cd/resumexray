"""The five silent-hazard text normalization folds.

`rm_normalize` runs on extracted text before any later stage reads it. Every
hazard here produces a **wrong answer rather than an error** -- a term that
silently fails to match, a spelling finding on a word spelled correctly, a
posture percentage skewed by a repeated header -- which is exactly what makes
each one worth specifying rather than discovered by accident downstream.

This module is deliberately independent of `rm_ingest`: it takes plain `str`
and `list[str]` arguments only, never a path or a seam, so it stays testable
in isolation and portable to a same-language browser port. Wiring it into the
extraction pipeline -- which needs `data/sections.json`'s bullet markers,
loaded once at the CLI edge -- is a later task's job.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeVar

from .rm_markers import opens_with_bullet_marker

#: What `NormalizedText.remap` carries. Unbound on purpose: this module
#: knows only that a value belongs to a line, never what the value means.
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class NormalizedText:
    """Normalized text, and where each of its lines came from.

    `source_lines[i]` is the index -- into the lines of the text `normalize`
    was GIVEN -- that output line `i` began at, or `None` for a line no
    source produced. `source_line_count` is the size of that source index
    space, so a caller can confirm its own per-line sequence covers it.
    """

    text: str
    source_lines: tuple[int | None, ...]
    source_line_count: int

    def remap(self, values: Sequence[_T], *, default: _T) -> tuple[_T, ...]:
        r"""Re-index a per-SOURCE-line sequence onto this text's own lines.

        Generic rather than typed to `Emphasis` on purpose: this module
        takes plain data and never imports the model (see the module
        docstring's independence contract), and "which source line did this
        line come from" is a fact about line indices, not about typography.

        **The size check is the point of putting this here rather than in
        each caller.** A sequence that does not cover `source_line_count`
        was measured against a different decomposition of the same document
        -- an extractor sizing itself with `str.splitlines()` where the map
        counts `str.split("\n")` -- so its indices are SHIFTED, not merely
        short. Every value is then wrong rather than missing, and silently
        so. Abstaining whole is the only honest answer, and it leaves the
        alias-only behavior standing instead of mis-bounding a section.
        """
        if len(values) != self.source_line_count:
            return tuple(default for _ in self.source_lines)
        return tuple(
            default if source is None else values[source]
            for source in self.source_lines
        )


#: Curly quotes and every dash variant folded to their ASCII equivalents.
#: Unicode NFKC deliberately does NOT perform this fold (verified --
#: `tests/test_normalize.py`'s `test_nfkc_does_not_fold_smart_punctuation`
#: pins the fact so nobody "simplifies" this map away later), so it must be
#: explicit.
_PUNCTUATION_MAP: dict[str, str] = {
    "‘": "'",  # LEFT SINGLE QUOTATION MARK
    "’": "'",  # RIGHT SINGLE QUOTATION MARK
    "‚": "'",  # SINGLE LOW-9 QUOTATION MARK
    "‛": "'",  # SINGLE HIGH-REVERSED-9 QUOTATION MARK
    "“": '"',  # LEFT DOUBLE QUOTATION MARK
    "”": '"',  # RIGHT DOUBLE QUOTATION MARK
    "„": '"',  # DOUBLE LOW-9 QUOTATION MARK
    "‟": '"',  # DOUBLE HIGH-REVERSED-9 QUOTATION MARK
    "‐": "-",  # HYPHEN
    "‑": "-",  # NON-BREAKING HYPHEN
    "‒": "-",  # FIGURE DASH
    "–": "-",  # EN DASH
    "—": "-",  # EM DASH
    "―": "-",  # HORIZONTAL BAR
    "−": "-",  # MINUS SIGN
}

#: A hyphen immediately followed by a line break, capturing the one character
#: that follows -- `rejoin_hyphenation` decides per-match whether that
#: character starts a genuine word continuation.
_HYPHEN_LINEBREAK = re.compile(r"-\n(.)")

#: A run of one or more digits, for `_numeric_template`'s incrementing-page-number fold.
_DIGIT_RUN = re.compile(r"\d+")

#: pdfminer's own spelling for an undecodable glyph -- see `drop_undecodable`.
_UNDECODABLE_GLYPH = re.compile(r"\(cid:\d+\)")


_MICRO_SIGN = "\u00b5"


def fold_ligatures(text: str) -> str:
    """Fold typographic ligatures via NFKC while preserving `U+00B5` (MICRO SIGN)."""
    return _MICRO_SIGN.join(
        unicodedata.normalize("NFKC", part) for part in text.split(_MICRO_SIGN)
    )


def drop_undecodable(text: str) -> str:
    """Remove pdfminer's placeholder for a glyph its font could not decode.

    Where a font's `/ToUnicode` map cannot decode a glyph, pdfminer renders it
    as `(cid:N)` -- seven or more characters standing in for one. **That is what
    the extractor says ABOUT the document, not anything the document says**, and
    leaving it in put a fabricated word in front of every stage that reads
    words, the alias table included: it compares a heading's WHOLE line, so a
    section stopped being named the moment an icon-font glyph preceded it.

    **Dropping it here cannot quiet the check that reports the defect.**
    `broken_font_encoding` measures the undecodable share from the character
    data at the seam, never from this text. Folding one layer lower -- in the
    seam, or in line reconstruction -- would look identical to every reader of
    the text and silently empty that check instead. A line of only such glyphs
    folds to an EMPTY line rather than disappearing: `RawParse.line_emphasis`
    is indexed against the line count.
    """
    return _UNDECODABLE_GLYPH.sub("", text)


def fold_punctuation(text: str) -> str:
    """Fold smart quotes and every dash variant to their ASCII equivalents.

    `don't` (typed apostrophe) and `don't` (a "smart" one from a word
    processor) are different strings without this fold, and NFKC does not
    perform it -- verified, and pinned by this module's own test suite.
    """
    return "".join(_PUNCTUATION_MAP.get(char, char) for char in text)


def _is_lowercase_continuation(char: str) -> bool:
    r"""True when `char` (the character right after a hyphen+linebreak) is lower-case.

    A lower-case start is treated as "the same word continues"; anything else
    (upper-case, a digit, punctuation, or nothing at all) is treated as a
    genuine compound or a new line that must not be merged --
    `cross-\\nFunctional` is "cross-functional", not "crossFunctional".
    """
    return char.islower()


def rejoin_hyphenation(text: str) -> str:
    r"""Rejoin a hyphen at end-of-line when the next line begins lower-case.

    Justified body text wraps mid-word as `engi-\\nneering`; without this
    fold that reads as two unrelated fragments to every later stage (term
    matching, spell checking, quantification density).
    """

    def _rejoin(match: re.Match[str]) -> str:
        following = match.group(1)
        return following if _is_lowercase_continuation(following) else match.group(0)

    return _HYPHEN_LINEBREAK.sub(_rejoin, text)


def _numeric_template(line: str) -> str:
    """Fold every digit run in `line` to one placeholder, for cross-page comparison.

    Lets an incrementing "Page 1" / "Page 2" footer -- the design contract's own
    named example, and the single most common real-world page-furniture
    shape -- be recognized even though the two lines are not byte-identical.
    This is exact-template matching, not fuzzy similarity: every candidate at
    a position must fold to the SAME template. That is a deliberately
    conservative trade, not a free one -- content that legitimately differs
    only by a number (e.g. "Q1 2020 review" vs "Q2 2021 review" at the same
    line index on two pages) would also fold together. the design contract accepts
    that trade explicitly: dropping real content is worse than keeping noise,
    but a page number recurring at a fixed position is overwhelmingly the
    common case this guards against.
    """
    return _DIGIT_RUN.sub("\x00", line)


def drop_page_furniture(pages: list[str]) -> list[str]:
    """Drop lines that repeat (verbatim, or as an incrementing number) at the same index.

    A résumé's own name and a page number recur at the same position on
    every page -- and posture is reported as *shares*, so a
    repeated header does not merely add noise, it shifts every percentage in
    a later posture comparison. Detection is position-based rather than "any
    repeated line" on purpose: two pages coincidentally sharing an ordinary
    bullet's wording should not be stripped, but the masthead at the same
    index on every page should be.

    A blank line shared at the same index is deliberately never flagged: it
    is normal document spacing, not a repeated header, and stripping it would
    remove real (if empty) structure for no diagnostic gain. A line present
    on only one page can never "recur" and is left untouched regardless of
    ragged page lengths.
    """
    split_pages = [page.split("\n") for page in pages]
    positions = _furniture_positions(split_pages)
    return [
        "\n".join(line for i, line in enumerate(lines) if i not in positions)
        for lines in split_pages
    ]


def _furniture_positions(split_pages: Sequence[Sequence[str]]) -> frozenset[int]:
    """Line indices that `drop_page_furniture` removes from every page.

    Split out from `drop_page_furniture` so the index-tracking path in
    `normalize_lines` decides furniture from this one site rather than
    replaying the rule. A second copy of the decision could drift from this
    one, and the failure would be silent: the text and its line map would
    disagree about which lines survived.
    """
    if len(split_pages) < 2:
        return frozenset()
    max_lines = max(len(lines) for lines in split_pages)
    positions: set[int] = set()
    for index in range(max_lines):
        candidates = [lines[index] for lines in split_pages if index < len(lines)]
        if len(candidates) < 2 or not candidates[0].strip():
            continue
        if len(set(candidates)) == 1:
            positions.add(index)
        elif len({_numeric_template(candidate) for candidate in candidates}) == 1:
            positions.add(index)
    return frozenset(positions)


def identify_bullets(
    lines: list[str],
    markers: Sequence[str],
    indent_min: int,
    *,
    indented: Sequence[bool] = (),
) -> list[bool]:
    """Flag each line as a bullet, reading the PAGE as well as the character.

    `quality` (a later stage) measures quantification density and bullet
    length, and `rm_practices` treats every non-bullet line under the
    experience heading as a ROLE HEADER -- so a bullet this misses is not
    merely uncounted, it is promoted to a role.

    `indented[i]` says whether line `i` sits at a list indent, measured from
    the page by `rm_indent.list_indent_flags` and re-indexed onto these lines
    by the caller. An EMPTY sequence means no geometry was offered -- a DOCX
    declares no coordinates and plain text has none -- and every route below
    then behaves exactly as it did before geometry existed.
    `markers`/`indent_min` stay caller-supplied (from `data/sections.json`,
    loaded once at the CLI edge) per this module's pure-stage contract.

    **Why geometry is here at all.** Which glyph reaches the text layer is a
    property of the stylesheet: measured over 350 externally-produced
    documents, not one community theme emitted the conventional bullet
    character at line start and 36.9% of documents recognized no bullets.
    The `indent_min` route was meant to cover that and could not, because it
    reads the extracted TEXT and neither extractor preserves leading
    whitespace -- every line of both comes back at indent 0. It still runs,
    and still matters, for plain-text input, where the whitespace is real.

    **Geometry applies only when the markers find NOTHING, and that is a
    measured restriction rather than a cautious one.** Unioning the two
    routes made the `quality --strict` verdict MORE dependent on layout, not
    less: across theme pairs rendering the same résumé to within 5% of the
    same extracted text, pairs whose documents already recognized bullets
    went from disagreeing 12.4% of the time to 28.8%. A document whose
    markers work already has its list; adding every indented line to it adds
    whatever that stylesheet happens to inset, which differs per theme. The
    allowlist was described as "the single point of failure", and the answer
    to a single point of failure is a SECOND route when the first finds
    nothing -- not a wider net.

    Where it does apply, geometry gives:

    - A line at a list indent is a bullet even with no marker at all. Within
      a run of indented lines a lower-case opener is a WRAPPED continuation,
      not a new bullet -- geometry marks a bullet's continuation exactly as
      it marks its first line, so flagging the run wholesale would roughly
      double the count. This is `rm_bullets`' own rule, reached through this
      module's `_is_lowercase_continuation` because importing `rm_bullets`
      here would be a cycle.
    The FALSE-POSITIVE half is deliberately not solved with geometry, and
    that is a measured conclusion rather than a scoping decision. Both shapes
    a layout corpus caught being miscounted -- a bare `-` and a date fragment
    `- 2021-2026` -- came from a hyphen-styled theme whose real bullets also
    carry hyphens, so neither indentation nor how often the document uses the
    marker separates them from the genuine list around them. Both are
    answered instead by `opens_with_bullet_marker` requiring that a marker
    introduce real content, which is format-independent and needs no page.

    Two vetoes that read a marker against the page were built and measured
    wrong before that: refusing a weak marker on an unindented line emptied
    `messy_resume`, whose eight `- ` bullets sit flush at the body edge, and
    requiring the marker to repeat emptied `simple_resume`, which has two.
    Neither is recorded here as a caution -- both are simply gone -- but the
    shape of the mistake is worth keeping: absence of corroboration is not
    evidence against.

    A line carrying no content is never flagged, on any route: there is no
    bullet there, only whitespace.
    """
    stripped_lines = [line.lstrip(" ") for line in lines]
    marked = [opens_with_bullet_marker(line, markers) for line in stripped_lines]
    # Geometry is a FALLBACK for a document whose markers failed, never a
    # route unioned with them -- see this docstring's "only when the markers
    # find nothing" paragraph for the measurement that settled it.
    use_geometry = not any(marked)

    flags: list[bool] = []
    previously_indented = False
    for index, (line, stripped) in enumerate(zip(lines, stripped_lines, strict=True)):
        at_list_indent = (
            indented[index] if use_geometry and index < len(indented) else None
        )
        if at_list_indent and stripped:
            continues = previously_indented and _is_lowercase_continuation(stripped[0])
            flags.append(not continues)
        elif marked[index]:
            flags.append(True)
        else:
            indent = len(line) - len(stripped)
            flags.append(indent >= indent_min and stripped != "")
        previously_indented = bool(at_list_indent)
    return flags


def _rejoin_tracked(
    lines: Sequence[str],
    sources: Sequence[int | None],
    markers: Sequence[str],
    indent_min: int,
) -> tuple[list[str], list[int | None]]:
    r"""`rejoin_hyphenation`, but bullet-aware, and reporting where each line began.

    **Bullet-aware, which the plain rule cannot be.** `rejoin_hyphenation`
    looks only at the line's very first character, and a symbol bullet
    (`-`, a glyph) or leading indentation already defeats it, neither being
    a lower-case letter. A plain-ASCII marker CAN be lower-case though ("o "
    for a sub-bullet): "cross-\no functional teams" would then read as a
    genuine continuation even though the next line is a NEW bullet. That is
    `normalize`'s own reason to accept `markers`/`indent_min` at all -- the
    standalone `rejoin_hyphenation` has no such parameter and needs none for
    its simpler contract.

    The one implementation of the merge rule, tracked and untracked alike,
    so the text and its line map can never disagree about which lines were
    joined. A merged line reports the source
    index of the line it STARTED at -- the continuation it absorbed is a
    fragment of the same wrapped line, and any per-line attribute worth
    carrying (typography, above all) belongs to where the line began.

    An empty `lines` yields one empty line sourced from nowhere, matching
    what the string path produces for an empty page: `"".split("\n")` is
    `[""]`, never `[]`, so a page emptied entirely by furniture-dropping
    still occupies one blank line in the rejoined document.
    """
    if not lines:
        return [""], [None]
    bullet_flags = identify_bullets(list(lines), markers, indent_min)
    merged: list[str] = [lines[0]]
    merged_sources: list[int | None] = [sources[0]]
    for index in range(1, len(lines)):
        current = lines[index]
        previous = merged[-1]
        continuation = bool(current) and _is_lowercase_continuation(current[0])
        if previous.endswith("-") and not bullet_flags[index] and continuation:
            merged[-1] = previous[:-1] + current
        else:
            merged.append(current)
            merged_sources.append(sources[index])
    return merged, merged_sources


def normalize(
    text: str,
    *,
    pages: list[str] | None = None,
    markers: Sequence[str],
    indent_min: int,
) -> str:
    """Run every fold above, in the order that keeps each one correct.

    Ligatures and punctuation fold first, since a soft-hyphenated word ending
    in a character either fold changes must not fail the hyphenation check
    for the wrong reason. When `pages` is given, it is treated as the
    authoritative page-by-page breakdown of `text` (the same document,
    chunked at its page boundaries): furniture-dropping needs those
    boundaries and cannot run on a flattened string, so the return value is
    rebuilt from the cleaned, form-feed-joined pages rather than from `text`
    directly. When `pages` is omitted, `text` is folded and rejoined as one
    flat string -- the DOCX/plain-text case, which has no page concept for
    furniture to repeat across.
    """
    return normalize_lines(
        text, pages=pages, markers=markers, indent_min=indent_min
    ).text


def normalize_lines(
    text: str,
    *,
    pages: list[str] | None = None,
    markers: Sequence[str],
    indent_min: int,
) -> NormalizedText:
    r"""`normalize`, plus the line map that says where each output line came from.

    **Why the map has to exist.** Normalization both DROPS lines (repeated
    page furniture) and MERGES them (a soft-hyphen line break), so a
    per-line attribute measured on the extracted text -- `RawParse.
    line_emphasis` above all -- cannot be indexed against the normalized
    lines a later stage actually reads. Without this map the two index
    spaces silently diverge on precisely the documents a real resume
    produces, and since a line measured as a HEADING now BOUNDS a section, a
    misaligned one truncates that section at an arbitrary body line.

    `source_line_count` is what the map's indices are drawn from, so a
    caller can check its own per-line sequence covers the same space before
    trusting the map. It is summed from `str.split("\n")`, while an
    extractor sizes its sequence with `str.splitlines()` -- which also
    breaks on form feed and the other Unicode line boundaries -- so the two
    are equal for ordinary extracted text and deliberately comparable rather
    than assumed equal.
    """
    if pages is not None:
        folded_pages = [
            fold_punctuation(fold_ligatures(drop_undecodable(page))) for page in pages
        ]
        split_pages = [page.split("\n") for page in folded_pages]
        positions = _furniture_positions(split_pages)
        page_texts: list[str] = []
        pairs: list[tuple[str, int | None]] = []
        offset = 0
        for lines in split_pages:
            kept = [
                (line, offset + index)
                for index, line in enumerate(lines)
                if index not in positions
            ]
            merged, sources = _rejoin_tracked(
                [line for line, _ in kept],
                [source for _, source in kept],
                markers,
                indent_min,
            )
            page_texts.append("\n".join(merged))
            pairs.extend(zip(merged, sources))
            offset += len(lines)
        joined = "\f".join(page_texts)
        return NormalizedText(joined, _aligned_sources(joined, pairs), offset)
    folded = fold_punctuation(fold_ligatures(drop_undecodable(text)))
    lines = folded.split("\n")
    merged, sources = _rejoin_tracked(
        lines, list(range(len(lines))), markers, indent_min
    )
    joined = "\n".join(merged)
    return NormalizedText(
        joined, _aligned_sources(joined, list(zip(merged, sources))), len(lines)
    )


def _aligned_sources(
    text: str, pairs: Sequence[tuple[str, int | None]]
) -> tuple[int | None, ...]:
    r"""Reconcile the tracked lines against `text.splitlines()`, or abstain.

    The map is built page by page on `str.split("\n")`, but every consumer
    reads the joined document with `str.splitlines()`, and the two disagree
    in two ways. `splitlines` drops ONE trailing empty element (`"a\f"` is
    `["a"]`, not `["a", ""]`), which is exact and is repaired here. It also
    breaks on `\v`, `\r` and the other Unicode line boundaries that
    `split("\n")` keeps inside a line, which would shift every later index.

    A shift cannot be repaired, only detected -- so it returns a map of
    `None`, which every consumer reads as "no per-line signal here". That is
    the same abstain-rather-than-assert posture a format carrying no
    typography already takes, and it is deliberate: a wrong map mis-bounds a
    section, while an absent one merely leaves the alias-only behavior
    standing.
    """
    actual = text.splitlines()
    if len(pairs) == len(actual) + 1 and pairs[-1][0] == "":
        pairs = pairs[:-1]
    if [line for line, _ in pairs] != actual:
        return tuple(None for _ in actual)
    return tuple(source for _, source in pairs)
