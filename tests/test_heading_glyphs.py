"""An icon glyph fused onto a heading must not stop it naming its section.

**Measured, not theoretical.** Over the 354-document layout corpus, 76
documents produced no `experience` span at all, and 52 of them — every
document of three themes — carry a private-use codepoint immediately before
the heading text, because the theme draws its section icon from an icon font
and the extractor keeps the codepoint. `canonical_for` compares exactly, so
`U+F0F2` then `WORK EXPERIENCE` matches no alias, bounds no section, and
every role-reading check downstream reports a résumé with no work history
(observed across the layout corpus).

**Why private-use and nothing else.** A codepoint in a private-use area has
no assigned meaning at all outside the font that shipped it — it is not a
character of any language, so it cannot be part of a section's NAME. That is
a fact about Unicode, not a judgment about decoration, which is why the
boundary is drawn there and why `TestOnlyPrivateUseIsFolded` pins a starred
heading as still unmatched: dropping an assigned symbol would be a different
and unmeasured claim.

**Why in the comparison form and not in the document text.** The `(cid:N)`
fold went into `rm_normalize`, and that design rule explains why it could go no lower:
`broken_font_encoding` counts undecodable glyphs from the character data, so
a fold that reached the seam would empty its evidence. This one has a
narrower target than that — only whether a string NAMES a section — so it
sits in `rm_section_aliases.normalize`, whose whole job is to produce the
form headings are compared in. `RawParse.text` is untouched, and so is every
check that reads it.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src import rm_section_aliases

_DATA = Path(__file__).resolve().parents[1] / "data" / "sections.json"

#: The real alias table, not a fake. The claim under test is that a heading a
#: real theme prints resolves against the vocabulary this tool really ships;
#: a hand-built table would assert that against words chosen to pass.
_CANONICAL = json.loads(_DATA.read_text(encoding="utf-8"))["canonical"]

#: One private-use codepoint, written as an escape rather than pasted. The
#: literal glyph renders as a blank box in every font that did not ship it,
#: so a reader of this file would see nothing at all where the subject of the
#: test should be — hence naming it by codepoint in prose.
_ICON = "\uf0f2"


class TestAnIconGlyphDoesNotHideAHeading(unittest.TestCase):
    """The corpus shape: an icon drawn immediately before the heading text."""

    def test_a_leading_icon_still_names_the_section(self) -> None:
        """`U+F0F2` then `WORK EXPERIENCE` is the experience section."""
        self.assertEqual(
            rm_section_aliases.canonical_for(f"{_ICON} WORK EXPERIENCE", _CANONICAL),
            "experience",
        )

    def test_an_icon_with_no_space_after_it_still_names_the_section(self) -> None:
        """Whether the theme left a space is not something a reader can see."""
        self.assertEqual(
            rm_section_aliases.canonical_for(f"{_ICON}WORK EXPERIENCE", _CANONICAL),
            "experience",
        )

    def test_an_interior_icon_becomes_a_SPACE_not_nothing(self) -> None:
        """Deleting it outright would fuse the words either side into one.

        The companion that decides HOW the fold is spelled: `WORK`+icon+
        `EXPERIENCE` resolves only if the icon leaves a separator behind.
        Dropping it would produce `workexperience`, which names nothing.
        """
        self.assertEqual(
            rm_section_aliases.canonical_for(f"WORK{_ICON}EXPERIENCE", _CANONICAL),
            "experience",
        )

    def test_a_line_of_nothing_but_icons_names_no_section(self) -> None:
        """Folding must not turn a decorative row into an empty match."""
        self.assertIsNone(rm_section_aliases.canonical_for(_ICON * 3, _CANONICAL))

    def test_an_icon_does_not_rescue_a_heading_that_names_nothing(self) -> None:
        """The load-bearing companion: the fold widens spelling, never vocabulary.

        An implementation that resolved anything once an icon was stripped
        would pass every test above and fail this one.
        """
        self.assertIsNone(
            rm_section_aliases.canonical_for(f"{_ICON} ARBITRARY BANNER", _CANONICAL)
        )


class TestOnlyPrivateUseIsFolded(unittest.TestCase):
    """The boundary, pinned so that widening it is a decision someone makes.

    A private-use codepoint means nothing outside one font. An assigned
    symbol — a star, an arrow, an emoji — means something everywhere, and
    treating it as decoration is a judgment this change did not measure and
    does not make.
    """

    def test_an_assigned_symbol_before_a_heading_is_not_folded(self) -> None:
        """`U+2605` BLACK STAR is category `So`, not `Co`, and stays."""
        self.assertIsNone(
            rm_section_aliases.canonical_for("★ WORK EXPERIENCE", _CANONICAL)
        )

    def test_an_ordinary_heading_is_unaffected(self) -> None:
        """The no-op case, so a fold that broke plain matching fails here."""
        self.assertEqual(
            rm_section_aliases.canonical_for("Work Experience", _CANONICAL),
            "experience",
        )


class TestRunsOfWhitespaceCollapse(unittest.TestCase):
    """Folding an icon to a space is only safe if runs of space then collapse.

    Otherwise the fold trades one unmatchable spelling for another, and the
    behavior would depend on whether the theme happened to leave a space
    beside its icon — which is exactly the accident this is removing.
    """

    def test_a_doubled_space_inside_a_heading_still_matches(self) -> None:
        self.assertEqual(
            rm_section_aliases.canonical_for("WORK   EXPERIENCE", _CANONICAL),
            "experience",
        )

    def test_a_tab_between_the_words_still_matches(self) -> None:
        self.assertEqual(
            rm_section_aliases.canonical_for("WORK\tEXPERIENCE", _CANONICAL),
            "experience",
        )


if __name__ == "__main__":
    unittest.main()
