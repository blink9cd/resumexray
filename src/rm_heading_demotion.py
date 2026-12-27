"""The rule that reads a styled ENTRY TITLE as subordinate to its section.

Split out of `rm_sections` when that module crossed the repo-wide 500-line cap, along the cleanest seam available: this rule needs only
the line texts and the heading matches already found, and none of the alias,
identity or gutter machinery beside it. Keeping it here also keeps
`rm_sections`' `# fuzz-target` marker sitting on `recognize`, where the
property test covering heading recovery expects it.

`rm_sections._heading_matches` is the only caller, and both of that function's
consumers -- `recognize`, which acts on the boundaries, and
`subordinate_heading_lines`, which reports the demotions so
`unrecognized_headings` does not advise renaming an absorbed job title -- read
one answer from it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence


def demote_subordinate_headings(
    lines: Sequence[str],
    matches: list[tuple[int, str, str]],
) -> frozenset[int]:
    """Drop the emphasis headings that would leave a NAMED section empty.

    The defect `tools/parse_fidelity` was built to find, and the first one it
    found. Every `Emphasis.HEADING` line is a boundary, so a theme that sets
    each job title in heading type turns every title into a span of its own
    and closes the named section above it on the very next line:

        Work Experience                  <- alias heading, bounds NOTHING
        Charge Nurse, Medical-Surgical   <- emphasis heading, own span
        - a bullet
        Staff Nurse, Step-Down Unit      <- emphasis heading, own span

    Every role is then outside the experience section, so `role_lines` finds
    none and `match` reports the résumé's real experience as absent. Measured
    over the layout corpus: 55 of a 120-document sample recognized an
    experience section bounding no role lines, and four themes lost every role
    that way -- all 24 documents of `cora`, 14 of `class`, 10 of `actual`, 7
    of `caffeine`.

    **The evidence is structural, which is what makes it safe to act on.**
    `unrecognized_headings`' own docstring records that no text-only test
    separates a creative section title from a styled job title, and that
    design rule stands -- nothing here reads the WORDS. What it reads is that a
    NAMED section would bound nothing at all. A résumé does not have empty
    sections, so a named heading whose next non-blank line is another heading
    is not describing one: the heading below it is subordinate, and so is
    every emphasis heading after it until the next NAMED heading, since they
    are siblings of the first.

    **It fires only on that anomaly, and the `SpanOrigin.EMPHASIS` path is
    otherwise untouched.** A creative heading following real content still
    bounds its own section, because the section above it is not empty; so does
    one opening a document, and one beside another creative heading, since
    neither is preceded by a named section. Two ALIAS headings in a row are
    left alone too -- the first genuinely bounds nothing, and that is a fact
    about the document this has no business hiding.

    The cost, stated rather than hidden: where a section HAS content before
    its first styled title, the title still opens a span, and the parse is
    imperfect there. No structural evidence separates that case from a
    creative heading, and inventing one would be the text test this rule
    exists to avoid.
    Returns the demoted INDICES rather than the surviving matches, so the one
    caller that needs the decision itself (`subordinate_heading_lines`) reads
    the same answer `recognize` acts on.
    """
    has_body_between = _body_between(lines)
    demoted: set[int] = set()
    for position, (start, _name, canon) in enumerate(matches):
        if not canon or position + 1 >= len(matches):
            continue
        following = matches[position + 1]
        if following[2] or has_body_between(start, following[0]):
            continue
        # The named section would bound nothing. Demote the emphasis heading
        # that empties it and every emphasis sibling after it, stopping at the
        # next NAMED heading -- which opens a section of its own either way.
        for later in matches[position + 1 :]:
            if later[2]:
                break
            demoted.add(later[0])
    return frozenset(demoted)


def _body_between(lines: Sequence[str]) -> Callable[[int, int], bool]:
    """Build the predicate "is any line strictly between these two non-blank".

    Blank lines are layout, not content, so a blank line between a section
    heading and the heading below it leaves the section just as empty.
    """

    def between(start: int, end: int) -> bool:
        return any(lines[index].strip() for index in range(start + 1, end))

    return between
