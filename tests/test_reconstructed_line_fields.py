"""Every reconstructed line MEASURES its size, slant and left edge -- it never abstains.

`rm_pdf_lines.ReconstructedLine.size`, `.italic` and `.left_edge` are
non-optional, and the whole of that guarantee is held one module away:
`rm_geometry.text_rows` opens every row it returns with `rows.append([char])`,
so a row always carries at least one glyph and `_build_line` always has
something to measure.

**That precondition is invisible to the type checker AND to the gate.** Python
spells "sequence" the same way whether or not it can be empty, so nothing in
`rm_pdf_lines`' signatures records what its field types rest on -- and
`rm_geometry`, the module that must not break it, does not import the module
that would notice. This file is the link between the two, and it is why the
narrowing is safe to keep rather than merely safe today.

**Why the suites already exercising this path did not hold it.** `_build_line`
used to carry `... if line else None` guards against an empty row, which was
unreachable even then. They read as fully covered and were not: coverage.py
branch-measures an `if` STATEMENT, but a conditional EXPRESSION is one line
that either ran or did not, so nothing ever asked whether `if line` took both
values. Removing those guards is what narrowed the three fields; these tests
are what stops the precondition drifting back out from under them.
"""

from __future__ import annotations

import unittest

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src import rm_geometry, rm_pdf_lines
from src.rm_seams import PdfChar

# The determinism convention tests/test_sections_fuzz.py records: register and
# load BEFORE any @given test is decorated, since decoration snapshots the
# then-current settings.
# too_slow is suppressed as well: on a cold .hypothesis cache the first draw also
# pays Hypothesis's one-time setup (the unicode tables a text strategy needs, a scan
# of the local modules for constants), which under load outlasts even the limit
# left without a deadline.
settings.register_profile(
    "deterministic",
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("deterministic")

#: US Letter, in points, so the gutter below is a real page's share rather than
#: an invented point value -- the same width `rm_ingest` derives from in
#: production.
_LETTER_WIDTH = 612.0
_LETTER_HEIGHT = 792.0

#: A point value, not a share: `reconstruct_page_lines` takes points and leaves
#: the page arithmetic to its caller.
_MINIMUM_GUTTER = _LETTER_WIDTH * rm_pdf_lines.HEADING_GAP_PAGE_SHARE

#: Comfortably beyond `rm_geometry`'s 2pt row tolerance, so a hand-built page's
#: rows group the way the test says they do without depending on that constant's
#: exact value.
_LINE_LEADING = 20.0

#: Enough glyphs for a generated page to have several rows and a real spread of
#: sizes, without the campaign spending its budget on length rather than shape.
_MAX_GENERATED_GLYPHS = 40


def _char(
    text: str,
    *,
    x0: float,
    y0: float,
    size: float = 10.0,
    font: str = "Helvetica",
) -> PdfChar:
    """One glyph at an exact position, with everything else held constant."""
    return PdfChar(
        text=text,
        x0=x0,
        x1=x0 + size * 0.5,
        y0=y0,
        y1=y0 + size,
        cap_y1=y0 + size,
        size=size,
        font=font,
        fill=(0.0, 0.0, 0.0),
    )


#: Both spellings of a slanted face, plus an upright one, so a generated line's
#: modal slant is genuinely decided rather than always `False`.
_FONTS = ("Helvetica", "Helvetica-Oblique", "Times-Italic")

_GLYPH = st.builds(
    _char,
    st.text(min_size=1, max_size=2),
    x0=st.floats(
        min_value=0.0, max_value=_LETTER_WIDTH, allow_nan=False, allow_infinity=False
    ),
    y0=st.floats(
        min_value=0.0, max_value=_LETTER_HEIGHT, allow_nan=False, allow_infinity=False
    ),
    size=st.floats(
        min_value=1.0, max_value=48.0, allow_nan=False, allow_infinity=False
    ),
    font=st.sampled_from(_FONTS),
)

_PAGE = st.lists(_GLYPH, max_size=_MAX_GENERATED_GLYPHS)


class TextRowsNeverYieldsAnEmptyRowTest(unittest.TestCase):
    """The producer-side precondition `ReconstructedLine`'s field types rest on."""

    def test_no_glyphs_is_no_rows_rather_than_one_empty_row(self) -> None:
        self.assertEqual(rm_geometry.text_rows([]), [])

    def test_one_glyph_is_one_occupied_row(self) -> None:
        rows = rm_geometry.text_rows([_char("A", x0=72.0, y0=700.0)])
        self.assertEqual([len(row) for row in rows], [1])

    def test_every_row_of_a_three_row_page_is_occupied(self) -> None:
        chars = [
            _char(letter, x0=72.0 + offset, y0=700.0 - row * _LINE_LEADING)
            for row in range(3)
            for offset, letter in enumerate("abc")
        ]
        rows = rm_geometry.text_rows(chars)
        self.assertEqual([len(row) for row in rows], [3, 3, 3])

    @given(chars=_PAGE)
    def test_a_generated_page_never_produces_an_empty_row(
        self, chars: list[PdfChar]
    ) -> None:
        """No row is empty, rows exist exactly when glyphs do, and none is lost.

        The second and third assertions are what keep this from passing
        vacuously: without them an implementation returning `[]` for every
        input would satisfy the invariant the class is named for.
        """
        rows = rm_geometry.text_rows(chars)
        for row in rows:
            self.assertTrue(row, "text_rows yielded an empty row")
        self.assertEqual(bool(rows), bool(chars))
        self.assertEqual(sum(len(row) for row in rows), len(chars))


class ReconstructedLineAlwaysMeasuresTest(unittest.TestCase):
    """Each of the three axes reports a value on every line, for every page."""

    def test_a_page_with_no_glyphs_reconstructs_no_lines(self) -> None:
        self.assertEqual(
            rm_pdf_lines.reconstruct_page_lines([], minimum_gutter=_MINIMUM_GUTTER),
            [],
        )

    def test_a_line_reports_the_size_it_was_drawn_at(self) -> None:
        chars = [
            _char("H", x0=72.0, y0=700.0, size=18.0),
            _char("i", x0=82.0, y0=700.0, size=18.0),
        ]
        lines = rm_pdf_lines.reconstruct_page_lines(
            chars, minimum_gutter=_MINIMUM_GUTTER
        )
        self.assertEqual([line.size for line in lines], [18.0])

    def test_an_upright_line_answers_false_rather_than_abstaining(self) -> None:
        """`False` and "cannot say" are different claims; an upright line makes the first."""
        lines = rm_pdf_lines.reconstruct_page_lines(
            [_char("A", x0=72.0, y0=700.0)], minimum_gutter=_MINIMUM_GUTTER
        )
        self.assertEqual([line.italic for line in lines], [False])

    def test_an_italic_line_answers_true(self) -> None:
        lines = rm_pdf_lines.reconstruct_page_lines(
            [_char("A", x0=72.0, y0=700.0, font="Helvetica-Oblique")],
            minimum_gutter=_MINIMUM_GUTTER,
        )
        self.assertEqual([line.italic for line in lines], [True])

    def test_the_left_edge_is_the_lines_minimum_x0(self) -> None:
        """Minimum, not the first glyph's: a negative sidebearing can start left of it."""
        chars = [
            _char("W", x0=72.4, y0=700.0),
            _char("a", x0=71.9, y0=700.0),
            _char("r", x0=80.0, y0=700.0),
        ]
        lines = rm_pdf_lines.reconstruct_page_lines(
            chars, minimum_gutter=_MINIMUM_GUTTER
        )
        self.assertEqual([line.left_edge for line in lines], [71.9])

    @given(chars=_PAGE)
    def test_a_generated_page_measures_all_three_axes_on_every_line(
        self, chars: list[PdfChar]
    ) -> None:
        """No line abstains on size, slant or left edge, whatever the page.

        Written as an explicit `is not None` rather than leaning on the
        annotations, because the annotation is the claim under test: a future
        edit that re-widened these fields and restored the guards would keep
        type-checking and would fail here.
        """
        lines = rm_pdf_lines.reconstruct_page_lines(
            chars, minimum_gutter=_MINIMUM_GUTTER
        )
        self.assertEqual(len(lines), len(rm_geometry.text_rows(chars)))
        for line in lines:
            self.assertIsNotNone(line.size)
            self.assertIsNotNone(line.italic)
            self.assertIsNotNone(line.left_edge)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
