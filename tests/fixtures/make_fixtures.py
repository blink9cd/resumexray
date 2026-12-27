#!/usr/bin/env python3
"""Regenerate the committed PDF/DOCX fixtures under ``tests/fixtures/``.

Every recipe lives in a `fixture_*` sibling -- `fixture_plain` for documents
drawn straight onto a canvas, `fixture_docx` for those whose subject is the
container rather than the page, and one module per specialized generator
besides. This module owns what only it can: the registry naming every
fixture, and the CLI that writes them. See `fixture_docx`'s own docstring
for why each seam is a question and not a file-type convenience.

Why this script exists, and why its output is committed
---------------------------------------------------------
`rm_seams` is a thin, replaceable wrapper
around `pdfminer.six` and `python-docx`. Its own unit tests fake the seam's return
value to reach every malformed-input branch in milliseconds; what this script builds
is the *other* half -- a handful of genuinely malformed real files that exercise the
real parsers for integration confidence, so the seam's contract is checked against
reality and not just against its own fakes.

Each *fixture* is deliberately malformed in one specific, verifiable way; the
`_GENERATORS` table below is the list, and each recipe's own docstring says which
way. The table also builds the three `samples/` résumés, which are NOT malformed
in that sense -- one is the deliberately clean pole -- and live in
`fixture_samples` for that reason; they are generated here so a single
reproducibility discipline covers every committed binary this project ships.
`reportlab` places text at *exact* coordinates and font sizes -- that
precision is what makes a claim like "tiny_font.pdf is reliably 8pt" or
"narrow_margin.pdf is reliably half-inch" literally true rather than approximate.
The one fixture reportlab cannot express as drawing -- a font whose glyph codes
decode to nothing -- lives in `fixture_broken_font`, which says why.

**Output is byte-reproducible.** Every `Canvas(...)` passes `invariant=1`, and
`rl_config.invariant` is forced to `1` before `pdfencrypt` is imported -- in
`fixture_plain`, which is where that import now happens and therefore where
the assignment has to sit. Together they remove reportlab's two sources of
run-to-run difference: `/CreationDate` and encryption's random IV/key.
`fixture_common.pin_docx_timestamps` is the DOCX-side equivalent, applied by each DOCX
recipe module. Verified byte-for-byte
across two regenerations and against the committed copies -- task report.

The fixtures in `fixture_producers` are reproducible on the same terms
but not on the same GUARANTEE. reportlab and python-docx are version-pinned
dependencies, so their output is stable outright; `pdflatex`, `textutil`,
`gs` and `typst` are whatever the machine has, so their bytes are stable for a given
engine and move on an upgrade. Nothing pins those engines -- what is gated is the
structural properties those files carry, in
`../test_producer_fixtures.py`. A TeX Live upgrade therefore changes their
bytes without changing any verdict, and re-committing them is a choice
rather than a chore.

`reportlab` and `pillow` are fixture-generation-only dependencies:
a normal test run reads the committed binaries below and needs neither package, so
this script is never imported by shipped code. Regenerate with::

    python tests/fixtures/make_fixtures.py --out tests/fixtures --force

Every fixture uses the same synthetic identity throughout: a placeholder name, an ``example.com`` address, and a documentation-
register phone number -- never a real person's details.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from typing import NamedTuple
from pathlib import Path

from fixture_broken_font import make_broken_encoding_pdf
from fixture_indentation import (
    make_hanging_indent_bullets_pdf,
    make_hyphen_prose_pdf,
)
from fixture_headings import (
    make_distant_contact_block_pdf,
    make_emphasized_role_lines_pdf,
    make_mixed_case_headings_docx,
    make_mixed_case_headings_pdf,
    make_styled_headings_docx,
)
from fixture_first_letter_headings import (
    make_first_letter_headings_pdf,
    make_single_run_headings_pdf,
)
from fixture_embedded_image import (
    make_headshot_beside_text_pdf,
    make_image_only_pdf,
)
from fixture_docx import (
    make_simple_docx,
    make_table_layout_docx,
    make_zip_bomb_docx,
    zip_bomb_ratio,
)
from fixture_columns import (
    make_interleaved_columns_pdf,
    make_two_column_resume_pdf,
)
from fixture_italic_subheadings import (
    make_italic_subheadings_docx,
    make_italic_subheadings_pdf,
    make_plain_subheadings_docx,
    make_plain_subheadings_pdf,
)
from fixture_plain import (
    make_encrypted_pdf,
    make_forbidden_extraction_pdf,
    make_header_contact_pdf,
    make_hidden_text_pdf,
    make_homoglyph_resume_txt,
    make_links_pdf,
    make_narrow_margin_pdf,
    make_permitted_extraction_pdf,
    make_simple_pdf,
    make_tiny_font_pdf,
    make_two_column_pdf,
)
from fixture_producers import (
    ProducerUnavailable,
    make_outlined_text_pdf,
    make_tex_resume_pdf,
    make_textutil_resume_docx,
    make_typst_resume_pdf,
)
from fixture_text_boxes import make_text_boxes_docx
from fixture_side_headings import (
    make_side_gutter_headings_pdf,
    make_stacked_headings_pdf,
)
from fixture_word_template import make_template_resume_docx
from fixture_samples import (
    make_clean_resume_docx,
    make_clean_resume_pdf,
    make_clean_resume_txt,
    make_messy_resume_docx,
    make_messy_resume_pdf,
    make_unreadable_resume_docx,
    make_unreadable_resume_pdf,
)

#: Every fixture this script can produce, in the order `--force` regenerates them.
_GENERATORS: dict[str, Callable[[Path], None]] = {
    "simple.pdf": make_simple_pdf,
    "two_column.pdf": make_two_column_pdf,
    "interleaved_columns.pdf": make_interleaved_columns_pdf,
    "italic_subheadings.pdf": make_italic_subheadings_pdf,
    "italic_subheadings.docx": make_italic_subheadings_docx,
    "plain_subheadings.pdf": make_plain_subheadings_pdf,
    "plain_subheadings.docx": make_plain_subheadings_docx,
    "tiny_font.pdf": make_tiny_font_pdf,
    "narrow_margin.pdf": make_narrow_margin_pdf,
    "image_only.pdf": make_image_only_pdf,
    "headshot_beside_text.pdf": make_headshot_beside_text_pdf,
    "encrypted.pdf": make_encrypted_pdf,
    # The pair `encrypted.pdf` is the other half of: both open with NO
    # password, and differ in exactly one permission bit. See
    # `fixture_plain._write_owner_only_pdf`.
    "forbidden_extraction.pdf": make_forbidden_extraction_pdf,
    "permitted_extraction.pdf": make_permitted_extraction_pdf,
    "hidden_text.pdf": make_hidden_text_pdf,
    "homoglyph_resume.txt": make_homoglyph_resume_txt,
    "header_contact.pdf": make_header_contact_pdf,
    "links.pdf": make_links_pdf,
    "broken_encoding.pdf": make_broken_encoding_pdf,
    "simple.docx": make_simple_docx,
    "table_layout.docx": make_table_layout_docx,
    # The DOCX-only trap a paragraph walk cannot see: content in floating
    # text boxes, one DrawingML and one legacy VML. See `fixture_text_boxes`.
    "text_boxes.docx": make_text_boxes_docx,
    "zip_bomb.docx": make_zip_bomb_docx,
    # The three sample resumes `samples/` byte-copies, built here so one
    # generator owns every committed binary in this project and one
    # reproducibility discipline covers them -- see `fixture_samples`.
    "clean_resume.pdf": make_clean_resume_pdf,
    "clean_resume.docx": make_clean_resume_docx,
    # The pass pole's THIRD capability class. Fixture-only, unlike the pair
    # above: `samples/` ships the two formats a resume is actually sent in,
    # and this exists so one document can be run through all three.
    "clean_resume.txt": make_clean_resume_txt,
    "messy_resume.pdf": make_messy_resume_pdf,
    "messy_resume.docx": make_messy_resume_docx,
    "two_column_resume.pdf": make_two_column_resume_pdf,
    "unreadable_resume.pdf": make_unreadable_resume_pdf,
    "template_resume.docx": make_template_resume_docx,
    "unreadable_resume.docx": make_unreadable_resume_docx,
    # Structural-heading fixtures. The poles cover upper-case headings with
    # DIRECT run formatting; these cover the two shapes they cannot: headings
    # invisible to `isupper()`, and headings carried by a NAMED style.
    "mixed_case_headings.pdf": make_mixed_case_headings_pdf,
    "mixed_case_headings.docx": make_mixed_case_headings_docx,
    "styled_headings.docx": make_styled_headings_docx,
    "emphasized_role_lines.pdf": make_emphasized_role_lines_pdf,
    "distant_contact_block.pdf": make_distant_contact_block_pdf,
    # Side-heading fixtures: one pair differing ONLY in where the heading
    # sits, so geometry is isolated from the words and the type size. See
    # `fixture_side_headings` for why the pair is worth more than either half.
    "side_gutter_headings.pdf": make_side_gutter_headings_pdf,
    "stacked_headings.pdf": make_stacked_headings_pdf,
    # First-letter fixtures: one pair differing ONLY in whether the heading's
    # opening capital is drawn as its own, larger run. See
    # `fixture_first_letter_headings` for why that changes the extracted text.
    "first_letter_headings.pdf": make_first_letter_headings_pdf,
    "single_run_headings.pdf": make_single_run_headings_pdf,
    # Indentation fixtures: the two poles a text-only detector cannot tell
    # apart. See `fixture_indentation` for why each exists.
    "hanging_indent_bullets.pdf": make_hanging_indent_bullets_pdf,
    "hyphen_prose.pdf": make_hyphen_prose_pdf,
    # The only fixtures NOT written by a library this project wraps. They
    # drive an external producer instead, so each is skipped rather than failed
    # where that producer is absent -- see `fixture_producers`.
    "tex_resume.pdf": make_tex_resume_pdf,
    "textutil_resume.docx": make_textutil_resume_docx,
    "outlined_text.pdf": make_outlined_text_pdf,
    "typst_resume.pdf": make_typst_resume_pdf,
}


class GenerationResult(NamedTuple):
    """What one `generate_all` run wrote, and what it could not."""

    #: Fixtures written this run, in registry order.
    written: list[Path]
    #: One line per fixture whose external producer is not installed here.
    #: Empty on a machine holding every producer, which is the normal case
    #: for a regeneration that is about to be committed.
    skipped: list[str]


def generate_all(out_dir: Path, *, force: bool) -> GenerationResult:
    """Write every fixture into `out_dir` (skipping existing ones unless `force`).

    A fixture whose external producer is not installed is recorded in
    `skipped` and does not stop the run: the producer-driven recipes need a
    TeX installation, macOS, Ghostscript and Typst respectively, and a
    regeneration on a machine without them must still rewrite every other fixture rather
    than dying on the first one it cannot build (`fixture_producers`' own
    docstring).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    skipped: list[str] = []
    for name, generator in _GENERATORS.items():
        target = out_dir / name
        if target.exists() and not force:
            continue
        try:
            generator(target)
        except ProducerUnavailable as exc:
            skipped.append(f"{name}: {exc}")
            continue
        written.append(target)
    return GenerationResult(written=written, skipped=skipped)


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """Parse `argv` into the `--out`/`--force` options this script accepts."""
    parser = argparse.ArgumentParser(
        description=(
            "Regenerate the committed resumexray PDF/DOCX test fixtures. "
            "Needs reportlab and pillow; a normal test run needs neither, since "
            "the fixtures this writes are committed binaries."
        ),
        # Renders each optional's live default; the plain
        # stdlib formatter suffices since this project's 3.14 floor is past the
        # CPython <3.13 required-option bug.
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Directory to write the fixtures into (created if missing).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite fixtures that already exist instead of skipping them.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: generate fixtures per `argv`'s `--out`/`--force`, report what wrote.

    `argv` defaults `None`, resolved to `sys.argv[1:]` inside `_parse_args`,
    keeping the slice bound out of static `sys.exit(...)` exit-code scans.
    """
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    result = generate_all(args.out, force=args.force)
    written = result.written
    # Printed before the "nothing written" branch below: a run that produced
    # nothing BECAUSE every producer is missing is a different outcome from one
    # that found every fixture already present, and must not read as the same.
    for note in result.skipped:
        print(f"skipped {note}")
    if not written:
        print(f"Nothing written -- every fixture already exists in {args.out}.")
        print("Pass --force to regenerate them.")
        return 0
    for path in written:
        print(f"wrote {path}")
    bomb_path = args.out / "zip_bomb.docx"
    if bomb_path in written:
        ratio = zip_bomb_ratio(bomb_path)
        print(f"zip_bomb.docx: document.xml decompresses {ratio:,.0f}x its stored size")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point, per project standards
    sys.exit(main())
