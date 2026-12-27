"""The trap that reads a PDF with TWO independent engines and reports where they disagree.

`divergent_reading_order` compares a PDF against itself: the same engine, the
same glyphs, read with and without layout analysis. This module makes the
stronger comparison. Where pdfminer (the tool's own ingest text) and pypdf
read different WORDS from a page -- a word fused to its neighbor across a
gap no space glyph fills, a heading's enlarged initial split off, a bullet
dash glued to the word after it, a glyph one engine decodes and the other
emits as a control byte, two columns interleaved letter by letter -- a third
parser nobody has seen will differ there too; where they agree, the file is
unambiguous. The check reports the disagreement as a ratio (the same `2M/T`
similarity `divergent_reading_order` renders, so the two rows read alike)
plus the words each engine read alone, quoted, so an applicant can see WHICH
words are ambiguous. It never claims which engine is right: nothing in the
file records that, and the disagreement itself is the finding.

**Words, not word ORDER -- and the corpus decided that, not a preference.**
The first version compared the two readings as word SEQUENCES. Measured over
the 354 browser-printed layout-corpus documents, that ratio had a median of
0.916 and only 67 documents at 1.0, and inspection showed why: a browser
draws text in DOM order, pypdf follows the content stream, and the tool's
own seam reads geometric rows, so the two readings differ in ORDER on almost
every themed page. `divergent_reading_order` already reports exactly that
(on 89 of those 354 documents once its ratio ran without difflib's junk
heuristic; 222 under the deflated measure this count was first taken with).
A second row restating it with a different number would be one finding
reported twice. Comparing the word MULTISETS instead --
which words each engine produced, however arranged -- puts the median at 1.0
with 199 documents there, and every remaining difference is one of the
engine-level ambiguities listed above. Order stays the reading-order row's
business; this row owns the words.

**One function, two per-page text sequences, one finding.** `engines_trap`
takes an `EngineTexts` pair -- the primary engine's text per page and the
second engine's -- and nothing else about the document. That is the seam a
browser build plugs into: pdf.js is already present in any browser, so a JS
caller can hand its own per-page text as the second reading and receive the
same row this CLI produces from pypdf, with no Python-side parser involved.
The CLI's second reading comes from `rm_seams.read_pdf_pypdf_texts`, which
runs pypdf under the same three resource caps as the other two PDF parses.

**Normalization decides whether the number means anything.** Both readings
pass through `rm_normalize`'s folds -- ligatures, smart punctuation,
hyphenation -- and are split on whitespace before comparison, so how an
engine SPELLS a ligature or wraps a line never counts, while a dropped or
inserted word space does: that is the ambiguity a third parser inherits.

Pure stage: every function takes its data as arguments and
opens nothing. The threshold lives here, beside the trap that applies it,
with the corpus measurement that set it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import zip_longest
from typing import NamedTuple

from . import rm_normalize
from .rm_model import AtsFinding, Severity
from .rm_trap_abstentions import NO_PAGE_TEXT, SECOND_ENGINE_UNREADABLE
from .rm_trap_rows import (
    AT_LEAST,
    PAGE_FILL_UNIT,
    not_measured_row,
    pass_row,
    violation_row,
)

#: The check this module builds, named once.
CHECK_ID = "divergent_engines"

#: What share of the words the two engines must agree on, page by page,
#: before they count as agreeing. `2M/T`: twice the words both produced,
#: over the words both produced in total -- `difflib`'s ratio, applied to
#: the word multisets. The row renders it as a percentage.
#:
#: Measured before it was chosen (`data/rule_basis.json` carries the method).
#: Worst page per document:
#:
#:     layout corpus, 354 browser-printed PDFs, 22 themes
#:         median 1.0000 (199 documents); p10 0.9596; p05 0.9366; min 0.5000
#:         below 0.95: 26 documents, 15 to 105 differing words each
#:     occupation corpus, 2,484 real resumes, one producer
#:         2,461 documents at 1.0000; min 0.9676; 23 differ, on 144 of 2,017,722 words
#:     fixtures
#:         first_letter_headings.pdf (three headings split at the initial)  0.8767
#:         tex_resume.pdf (one date fused to its employer, 38 words)         0.9600
#:         every other well-formed fixture                                  1.0000
#:
#: The line sits at 0.95: above the split-heading fixture, which a parser
#: reading it the second way cannot recognize a section from, and below the
#: TeX toy's one fused date, which a 38-word document makes look four times
#: worse than it would on a real page. No real resume in the occupation
#: corpus reaches it; on the layout corpus it fires on the 26 documents where
#: at least fifteen words are ambiguous and stays quiet on the 81 where three
#: are -- and a pass still shows its ratio, so a 96% is never mistaken for a
#: 100%.
MIN_ENGINE_SIMILARITY = 0.95

#: How many of the words one engine read alone are quoted per side before
#: the rest are counted. Four is enough to show a reader the SHAPE of the
#: ambiguity -- a fused list reads as one, a split heading as two -- and a
#: NOTES cell is thirty-odd characters wide.
MAX_QUOTED_WORDS = 4

#: The longest a quoted word may be, in characters, before it is cut with an
#: ellipsis: a fused skills list can run to a whole line.
_MAX_QUOTED_CHARS = 40

#: pypdf spells a glyph its font cannot decode as the raw byte, and a report
#: must never carry a control character. Every non-printable code point in a
#: quote becomes this one, the same replacement character a decoder emits.
_UNPRINTABLE = "�"

#: The two sides of a quote, named for WHICH reading they are without saying
#: which is right. "This tool's" is the ingest text every other row reads;
#: "the second engine's" is pypdf here and pdf.js in a browser build.
_PRIMARY_SIDE = "only this tool's reading has"
_SECONDARY_SIDE = "only the second engine's reading has"


class EngineTexts(NamedTuple):
    """Two engines' readings of one PDF, each as text per page in document order.

    `primary` is the tool's own ingest text -- what every other check reads,
    with word spaces inferred at the seam -- split at its page boundaries.
    `secondary` is the other engine's per-page text, and `None` when that
    engine could not read the file at all, which is a distinct row: the
    format supplied a PDF, and one parser could not open it.
    """

    primary: Sequence[str]
    secondary: Sequence[str] | None


class PageDivergence(NamedTuple):
    """One page's comparison: its number, the ratio, and the words each engine read alone.

    `only_primary` and `only_secondary` carry every word (with repeats) that
    one reading produced and the other did not, in the order that reading
    produced them, so a fused list and the words it swallowed sit side by
    side when quoted. Both are empty exactly when `similarity` is 1.0.
    """

    page: int
    similarity: float
    only_primary: tuple[str, ...]
    only_secondary: tuple[str, ...]


def comparison_tokens(text: str) -> list[str]:
    """`text` as the word tokens the two engines are compared on.

    The same folds `rm_normalize.normalize` applies to the document, in the
    same order and for the same reason: a ligature glyph, a smart quote or a
    hyphenated line break is a fact about how a producer wrote the file, and
    both engines decode it from the same bytes -- only how each SPELLS it
    differs. Splitting on whitespace afterwards is what makes a dropped word
    space a difference and a doubled one not.
    """
    folded = rm_normalize.fold_ligatures(text)
    folded = rm_normalize.drop_undecodable(folded)
    folded = rm_normalize.fold_punctuation(folded)
    return rm_normalize.rejoin_hyphenation(folded).split()


def _words_only_in(tokens: Sequence[str], surplus: Counter[str]) -> tuple[str, ...]:
    """The words of `tokens` that `surplus` says the other reading lacks, in reading order.

    `surplus` is a multiset difference, so a word the other reading has
    fewer of is kept exactly as many times as the shortfall, walking the
    tokens in order and spending the count as it goes.
    """
    remaining = Counter(surplus)
    kept: list[str] = []
    for token in tokens:
        if remaining[token] > 0:
            kept.append(token)
            remaining[token] -= 1
    return tuple(kept)


def compare_engines(
    primary: Sequence[str], secondary: Sequence[str]
) -> list[PageDivergence]:
    """Compare two engines' per-page texts, page by page, as word multisets.

    A page on which neither engine read a word is skipped rather than scored:
    two empty readings agree about nothing, and a ratio would call that a
    perfect 1.0 -- the same trap `_reading_order_trap` fell into on
    `image_only.pdf`. A page one engine returned and the other did not is
    compared against an empty reading and scores 0.0: an engine that reads
    nothing where another reads a page is the strongest disagreement there
    is, and dropping the page would hide it.

    Returned in document order with 1-indexed page numbers, matching what
    `AtsFinding.page` reports.
    """
    divergences: list[PageDivergence] = []
    for number, (first, second) in enumerate(
        zip_longest(primary, secondary, fillvalue=""), start=1
    ):
        first_tokens = comparison_tokens(first)
        second_tokens = comparison_tokens(second)
        if not first_tokens and not second_tokens:
            continue
        first_counts = Counter(first_tokens)
        second_counts = Counter(second_tokens)
        # `difflib.SequenceMatcher.ratio`'s own formula, 2M/T, with M the
        # words common to both readings however each arranged them.
        matched = sum((first_counts & second_counts).values())
        similarity = 2 * matched / (len(first_tokens) + len(second_tokens))
        divergences.append(
            PageDivergence(
                number,
                similarity,
                _words_only_in(first_tokens, first_counts - second_counts),
                _words_only_in(second_tokens, second_counts - first_counts),
            )
        )
    return divergences


def _quotable(word: str) -> str:
    """`word` fit for a report cell: printable and bounded."""
    printable = "".join(char if char.isprintable() else _UNPRINTABLE for char in word)
    if len(printable) > _MAX_QUOTED_CHARS:
        printable = printable[: _MAX_QUOTED_CHARS - 1] + "…"
    return f'"{printable}"'


def _quote_side(label: str, words: Sequence[str]) -> str:
    """One side's words as `label "a", "b" (+N more)`, or nothing when it has none."""
    if not words:
        return ""
    shown = ", ".join(_quotable(word) for word in words[:MAX_QUOTED_WORDS])
    remainder = len(words) - MAX_QUOTED_WORDS
    if remainder > 0:
        shown += f" (+{remainder} more)"
    return f"{label} {shown}"


def quote_differences(divergence: PageDivergence) -> str:
    """The words each engine read alone, as one sentence fragment.

    Each side is named for WHICH reading it is -- this tool's, or the second
    engine's -- never for which is right; a side with nothing of its own is
    left out rather than quoted empty. At most `MAX_QUOTED_WORDS` per side
    are quoted and the rest counted, so a reader knows how much of the page
    is ambiguous without the row becoming the page.
    """
    sides = [
        _quote_side(_PRIMARY_SIDE, divergence.only_primary),
        _quote_side(_SECONDARY_SIDE, divergence.only_secondary),
    ]
    return "; ".join(side for side in sides if side)


def engines_trap(
    texts: EngineTexts | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The two-engine row: the worst diverging page, a measured pass, or its abstention.

    Reports the WORST page and names it, the "worst case in the document"
    convention `_reading_order_trap` and `rm_geometry.tightest_margins_in`
    already use. The quoted words are that page's, carried in the SUGGESTION
    rather than the message on a violation, because a measured violation
    renders its suggestion beneath the row (`rm_report_ats_checks._detail`)
    and the words are the one thing the row's own numbers cannot show. A
    pass below 100% carries them in its MESSAGE instead: the human table
    shows nothing beneath a pass, but the JSON consumer still gets to see
    which words the engines split on.

    Three abstentions, no two alike, each worded for what a reader can do
    about it. `texts is None` is the pageless-format abstention every
    geometry trap makes: a DOCX or plain text has one reading and no second
    engine to disagree with it. `texts.secondary is None` is a PDF the second
    engine could not open at all -- a fact about the file worth knowing,
    since a parser the applicant cannot see may fail the same way, but not a
    measurement of agreement, so it is a not-measured row saying so rather
    than a verdict. No words on either side is the no-text abstention the
    glyph-derived traps share: two engines cannot disagree about a page
    neither could read, and `outlined_text_page` and `image_only_page` are
    the rows that name why.

    Agreement is reported with its ratio, never as proof: two engines read
    nothing from an outlined page and agree perfectly about it. Disagreement
    is evidence of ambiguity, never of failure, and the wording says which
    reading has which words without saying which is right.
    """
    if texts is None:
        return [not_measured_row(CHECK_ID, severities)]
    if texts.secondary is None:
        return [
            not_measured_row(CHECK_ID, severities, catalog=SECOND_ENGINE_UNREADABLE)
        ]
    divergences = compare_engines(texts.primary, texts.secondary)
    if not divergences:
        return [not_measured_row(CHECK_ID, severities, catalog=NO_PAGE_TEXT)]
    worst = min(divergences, key=lambda item: item.similarity)
    observed = worst.similarity * 100
    threshold = MIN_ENGINE_SIMILARITY * 100
    quoted = quote_differences(worst)
    if worst.similarity < MIN_ENGINE_SIMILARITY:
        return [
            violation_row(
                CHECK_ID,
                severities,
                observed,
                quoted,
                observed=observed,
                threshold=threshold,
                unit=PAGE_FILL_UNIT,
                comparison=AT_LEAST,
                page=worst.page,
            )
        ]
    return [
        pass_row(
            CHECK_ID,
            observed,
            f" (page {worst.page}: {quoted})" if quoted else "",
            observed=observed,
            threshold=threshold,
            unit=PAGE_FILL_UNIT,
            comparison=AT_LEAST,
        )
    ]
