"""Does a piece of text NAME a section? -- the alias half of `rm_sections`.

Split out when `rm_sections` crossed the repo-wide 500-line cap, along the seam the module already had: everything here answers one
question about one STRING -- "which canonical section, if any, does this
name?" -- and knows nothing about lines, spans, documents or geometry. The
other half builds spans out of the answers.

That is why the split is this one and not another. `recognize` grew a second
route in (a heading recovered from page geometry rather than from its own
line), and both routes ask this same question of different text: the whole
line, then the line's leading gutter-separated block. A matcher that is a
function of text alone can be asked twice without knowing why.

Pure: every input arrives as an argument and nothing here reads a file. The
CLI edge loads `data/sections.json` once and passes its `"canonical"` mapping
in, per this project's "pure stages take their data as arguments" constraint.
"""

from __future__ import annotations

import re
import unicodedata

from collections.abc import Mapping, Sequence

#: Unicode's general category for a private-use codepoint. Matched by
#: CATEGORY rather than by codepoint range so that all three private-use
#: areas are covered without three magic numbers to keep in step -- the
#: ranges are Unicode's to define, and naming the category is how you say
#: "whatever Unicode currently means by this".
_PRIVATE_USE_CATEGORY = "Co"

#: Any run of whitespace, collapsed to one space after the fold above. A
#: fold that deleted an icon outright would join the words either side of an
#: interior one into a single unmatchable token, so it leaves a space -- and
#: that space is only harmless if runs then collapse, or a heading drawn as
#: icon-space-text would merely trade one unmatchable spelling for another.
_WHITESPACE_RUN = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Fold text to the form heading comparison is done in.

    Stripped and casefolded, and with every private-use codepoint replaced by
    a space before whitespace runs collapse.

    **The private-use fold is what lets an icon-font heading name a section.**
    A theme that draws its section icons from an icon font emits them as
    codepoints in a private-use area, and extraction keeps them, so the line
    arrives as the icon fused to the heading text and matches no alias
    exactly. Measured over a 354-document layout corpus, that alone accounted
    for 52 of the 76 documents that produced no experience section at all --
    every document of three themes -- and the result is a résumé reported as
    having no work history.

    **Only private-use, and the reason is a fact rather than a taste.** A
    codepoint in a private-use area has no assigned meaning outside the font
    that shipped it, so it cannot be part of any section's name. An assigned
    symbol -- a star, an arrow, an emoji -- means something everywhere, and
    calling it decoration would be a judgment about house style that nothing
    here has measured. `tests/test_heading_glyphs.py` pins that boundary.

    **Why here and not at the seam.** This narrows what a string has to look
    like to NAME a section, and touches nothing else: `RawParse.text` still
    carries the glyph, so `broken_font_encoding` keeps counting it from the
    character data. That is the reservation the `(cid:N)` fold in
    `rm_normalize` records, respected by staying above it rather than by
    repeating it.
    """
    folded = "".join(
        " " if unicodedata.category(character) == _PRIVATE_USE_CATEGORY else character
        for character in text
    )
    return _WHITESPACE_RUN.sub(" ", folded).strip().rstrip(":").strip().casefold()


#: Leading words that qualify a section heading without changing WHICH
#: section it is -- "Selected Awards" is the awards section, "Additional
#: Experience" the experience one. Stripping a small closed set generalizes
#: past whichever phrasings anyone thought to enumerate, and the alias file
#: already contained two hand-written instances of exactly this pattern
#: ("key skills", "relevant experience"), so the concept was there
#: implicitly before it was named.
_HEADING_QUALIFIERS = frozenset({"selected", "additional", "other", "relevant", "key"})


def _match_alias(normalized: str, canonical: Mapping[str, Sequence[str]]) -> str | None:
    """Exact, case-insensitive alias lookup for an already-normalized line."""
    for canon, aliases in canonical.items():
        for alias in aliases:
            if normalized == normalize(alias):
                return canon
    return None


def _without_qualifier(normalized: str) -> str | None:
    """Drop ONE leading qualifier word, or None when there is none to drop.

    Deliberately not recursive: a heading that is mostly qualifiers is not a
    résumé shape anyone writes, and allowing it would widen matching with
    nothing asking for it.
    """
    head, _, rest = normalized.partition(" ")
    return rest.strip() if head in _HEADING_QUALIFIERS and rest.strip() else None


#: What joins two section names into one heading. `/` is included because
#: `EDUCATION/TRAINING` is as ordinary as the ampersand form; it is safe here
#: only because EVERY part must match, so a date (`09/2011`) or a place pair
#: (`Harrisonburg/Charlottesville`) has a part naming no section and is left
#: alone.
_COMPOUND_SEPARATORS = re.compile(r"\s*(?:&|/|\band\b)\s*")

#: Below this, there is no compound to resolve -- one part is the exact match
#: `_match_alias` already made.
_MIN_COMPOUND_PARTS = 2


def _compound_canonical(
    normalized: str, canonical: Mapping[str, Sequence[str]]
) -> str | None:
    """Resolve a heading that names two sections, or None.

    `data/sections.json` had begun enumerating these one at a time --
    `education & training`, `honors and awards` -- which is an unbounded
    list, since every pairing of every category is a row nobody remembers to
    add. `CERTIFICATIONS & RECOGNITION` is what it costs: two existing
    aliases joined by `&`, matching nothing, bounding no section, and
    dropping its content into the section above.

    **EVERY part must name a section, and that is the safety property rather
    than strictness for its own sake.** Matching on ANY part looks equivalent
    and is not: an ordinary bullet like "Education & outreach programs for
    200 students" carries `education` as its first part, so it would become a
    heading in the middle of the experience section and truncate it there.
    Prose always has a part that names nothing, which is exactly what makes
    "every part" unreachable from prose -- and a heading composed entirely of
    section names is what a compound heading IS.

    The FIRST part wins where the parts name different sections. A line can
    bound only one span (`recognize` builds them contiguously), and the
    heading leads with what it leads with.

    The cost is accepted: a heading pairing a section with something this
    vocabulary does not name -- `SKILLS & MEMBERSHIPS` -- stays unmatched. A
    miss is a warning someone can judge; a phantom boundary is silent damage.
    Note where that cost actually lives: this rule's first example was
    `SKILLS & INTERESTS`, and it resolves now that `interests` is a category.
    Widening the vocabulary, not relaxing the rule, is what pays this down.
    """
    parts = [part for part in _COMPOUND_SEPARATORS.split(normalized) if part]
    if len(parts) < _MIN_COMPOUND_PARTS:
        return None
    matches = [_match_alias(part, canonical) for part in parts]
    return matches[0] if all(match is not None for match in matches) else None


def canonical_for(line: str, canonical: Mapping[str, Sequence[str]]) -> str | None:
    """Return the canonical section name `line` matches, or None.

    Matching is an exact, case-insensitive comparison against every alias --
    "Where I've Worked" resolves against the alias "where i've worked" --
    never a substring test, which would false-positive on body prose that
    merely contains a heading word (e.g. "my education continues here").
    A leading qualifier is retried once against the same exact comparison,
    so "Selected Awards" resolves while "Selected Nonsense" still does not.
    A heading naming TWO sections is resolved last, and only when every one
    of its parts names one -- see `_compound_canonical` for why "every" and
    not "any". That compound test runs TWICE where a qualifier was found:
    once on the line as written, then on the unqualified form, so a
    qualified compound like "Selected Awards & Publications" resolves.
    """
    normalized = normalize(line)
    if not normalized:
        return None
    direct = _match_alias(normalized, canonical)
    if direct is not None:
        return direct
    unqualified = _without_qualifier(normalized)
    if unqualified is not None:
        qualified_match = _match_alias(unqualified, canonical)
        if qualified_match is not None:
            return qualified_match
    compound = _compound_canonical(normalized, canonical)
    if compound is not None:
        return compound
    if unqualified is None:
        return None
    # The unqualified form gets its own compound attempt, and this ordering is
    # the fix rather than an optimization. The retry above tested the
    # unqualified string as a DIRECT alias only, so a qualified COMPOUND fell
    # through to a compound test on the string that still carried the
    # qualifier -- `SELECTED AWARDS & PUBLICATIONS` split into
    # `selected awards` and `publications`, and `_match_alias` is exact, so
    # the first part named nothing and "every part must match" refused the
    # whole heading. Both features worked; only their composition did not.
    # A compound is where the miss costs most: one unstripped qualifier on
    # one part fails the entire heading, which then bounds no section and
    # drops its content into the section above -- the exact damage
    # `_compound_canonical` exists to prevent. Still ONE qualifier: this
    # passes `_without_qualifier`'s single-drop result through unchanged and
    # never re-enters it, so `SELECTED OTHER NONSENSE` stays unmatched.
    return _compound_canonical(unqualified, canonical)
