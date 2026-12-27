"""Tokens that mix Unicode scripts: the homoglyph a reader cannot see and a matcher cannot match.

A Cyrillic `а`, `е`, `о`, `р`, `с` or a Greek `ο` inside an otherwise-Latin
word renders identically and is a different code point, so `рython` is not
`python` to any keyword matcher. It arrives by copy-paste out of a web page
as often as by deliberate evasion, and either way the token silently
matches nothing. This module finds such tokens on the normalized text;
`rm_traps` reports them as the `mixed_script_tokens` row.

The rules, stated once here and pinned in `tests/test_mixed_scripts.py`:

* a token is a maximal run of letters (Unicode category `L*`) with
  combining marks (`M*`) attached; digits, apostrophes, hyphens and every
  other non-letter end a token, so `α-helix`, `O'Neill` and `Web3` never
  mix anything -- a physics résumé's Greek letters are their own tokens;
* a letter's script is the first word of its Unicode name (`LATIN`,
  `CYRILLIC`, `GREEK`, ...); a combining mark contributes no script, and
  neither does a modifier letter (`Lm`), which is script-neutral -- the
  curly apostrophe U+02BC inside "I've" is the measured case;
* a token is reported when its letters span more than one script and one
  of them is Latin. A wholly non-Latin token is a foreign word, not a
  homoglyph; a wholly Latin one is ordinary; a Greek word fused to a Latin
  one without a hyphen IS reported, which is the cost of the rule and is
  stated in `data/rule_basis.json`;
* the letters named are those of the token's MINORITY script(s), since
  those are the substituted ones whichever script the word was meant to be
  in: a Latin `s` planted in a Cyrillic word is named just as a Cyrillic
  `р` planted in a Latin one is. On a tie, every non-Latin letter is named.

`unicodedata` answers all of it, so this adds no dependency and stays in
the browser build's import closure.

Pure stage: takes lines, returns tokens, opens nothing.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence

from .rm_model import MixedScriptToken

#: The script every keyword table is written in, and the one whose presence
#: in a mixed token makes it a homoglyph rather than a foreign word.
LATIN = "LATIN"


#: The letter categories that carry a script. `Lm` (modifier letters) is
#: excluded on purpose: U+02BC MODIFIER LETTER APOSTROPHE is a letter by
#: category and belongs to no script, and some browser themes emit it as
#: the apostrophe in a contraction -- every "I've" on four of 354 rendered
#: documents read as Latin mixed with a "MODIFIER" script until it was
#: measured. A modifier letter stays IN the token, like a combining mark,
#: and says nothing about which script the token is in.
_SCRIPT_CATEGORIES = frozenset({"Lu", "Ll", "Lt", "Lo"})


def _is_letter(char: str) -> bool:
    """A Unicode letter that carries a script -- a modifier letter does not."""
    return unicodedata.category(char) in _SCRIPT_CATEGORIES


def _is_token_char(char: str) -> bool:
    """A letter, or a combining mark riding on the letter before it."""
    return unicodedata.category(char)[0] in "LM"


#: Letters whose Unicode NAME does not start with their script, corrected by
#: hand because the standard library exposes no Script property: the
#: masculine and feminine ordinal indicators are Latin ("Nº", "1ª"), and
#: the micro sign belongs to no script ("µm"). Measured, not guessed: on
#: 2,484 real résumés these three and the modifier apostrophe were every
#: token the name rule reported, and no genuine homoglyph was among them.
_SCRIPT_OVERRIDES = {"\u00aa": LATIN, "\u00ba": LATIN, "\u00b5": ""}


def _script(char: str) -> str:
    """The first word of `char`'s Unicode name -- `LATIN`, `CYRILLIC`, `GREEK`, ...

    A letter with no name (an unassigned or private-use code point) has no
    script to speak of, and its empty string never equals another script's
    name, so it neither mixes with anything nor counts as Latin. The
    `_SCRIPT_OVERRIDES` above are the letters the name rule mis-files.
    """
    if char in _SCRIPT_OVERRIDES:
        return _SCRIPT_OVERRIDES[char]
    return unicodedata.name(char, "").split(" ")[0]


def _tokens(line: str) -> Iterable[str]:
    """Maximal runs of token characters in `line`, in order."""
    current: list[str] = []
    for char in line:
        if _is_token_char(char):
            current.append(char)
        elif current:
            yield "".join(current)
            current = []
    if current:
        yield "".join(current)


def _name(char: str) -> str:
    """`U+0440 CYRILLIC SMALL LETTER ER`: the code point, then the name."""
    return f"U+{ord(char):04X} {unicodedata.name(char)}"


def _foreign_letters(token: str) -> tuple[str, ...]:
    """The named minority-script letters of `token`, or `()` if it mixes nothing.

    Empty when the token's letters all share one script, or when none of
    the scripts is Latin -- the two cases the module docstring rules out.
    """
    letters = [char for char in token if _is_letter(char)]
    scripts = Counter(_script(char) for char in letters)
    scripts.pop("", None)
    if len(scripts) < 2 or LATIN not in scripts:
        return ()
    majority = max(scripts.values())
    minority = {script for script, count in scripts.items() if count < majority} or (
        set(scripts) - {LATIN}
    )
    named: list[str] = []
    for char in letters:
        if _script(char) in minority and _name(char) not in named:
            named.append(_name(char))
    return tuple(named)


def find_mixed_script_tokens(lines: Sequence[str]) -> list[MixedScriptToken]:
    """Every token in `lines` mixing Latin with another script, each occurrence with its line.

    Line numbers are 1-based, in the order given -- the normalized text's
    own lines, which is what the report's other line references count.
    """
    found: list[MixedScriptToken] = []
    for line_number, line in enumerate(lines, start=1):
        for token in _tokens(line):
            foreign = _foreign_letters(token)
            if foreign:
                found.append(
                    MixedScriptToken(
                        token=token, line_number=line_number, foreign=foreign
                    )
                )
    return found
