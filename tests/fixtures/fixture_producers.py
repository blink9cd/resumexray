r"""The recipes that do not WRITE a document -- they drive a foreign producer.

Every other recipe in this folder builds its fixture with `reportlab` or
`python-docx`, which are the two libraries `rm_seams` itself wraps. That makes
the whole committed corpus a test of the readers against their own writers,
and the blind spot has a measured cost: `read_docx` coalesced four undeclared
margins to `0.0` and reported four `narrow_margin_*` violations against a
document declaring none, and no fixture in the tree could have caught it.

So this module's seam is not a file type or a page-versus-container question
like its siblings' -- it is *provenance*. Every recipe here shells out to a
producer this project does not ship, does not wrap, and cannot influence:

* `pdflatex` -- TeX's point is 1/72.27 inch against PostScript's 1/72, so its
  output exercises a rounding tolerance no reportlab fixture can reach.
* `textutil` -- macOS's own converter, which writes a `<w:sectPr>` with no
  `<w:pgMar>` in it at all. The producer that found the bug above.
* `gs` -- Ghostscript's `pdfwrite` with `-dNoOutputFonts`, which re-writes a
  PDF with every glyph converted to the path geometry it drew and the fonts
  and character codes discarded. The same thing Illustrator's "Create
  Outlines" and many Canva and print-ready exports do, and the one shape of
  unreadable page no library this project wraps can produce: reportlab
  cannot be asked to outline its own text.
* `typst` -- the Rust engine the developer résumé toolchain is moving to,
  with its own PDF writer, font subsetter and `ToUnicode` generation. Its
  fonts come out as CID-keyed subsets under `Identity-H`, where the codes
  are glyph indices and `ToUnicode` is the only route back to text; it
  applies `fi`/`fl` ligatures by default; and it draws a space GLYPH between
  words where TeX positions the next word and draws nothing. The same
  invented CV as `pdflatex`'s, so the two read like for like.

Determinism, which is the whole reason these can be committed
--------------------------------------------------------------
None of the producers is reproducible out of the box, and each fails
differently:

* `pdflatex` stamps `/CreationDate` from the wall clock, fixed by
  `SOURCE_DATE_EPOCH` **together with** `FORCE_SOURCE_DATE` -- it ignores the
  first without the second. That still leaves the `/ID` trailer, an MD5 whose
  inputs include pdfTeX's JOBNAME: measured, two runs in one directory writing
  `name_one.pdf` and `name_two.pdf` get different `/ID`s, while the directory
  itself makes no difference. `make_tex_resume_pdf` always typesets a file of
  one fixed name inside a scratch directory, so it would be stable on that
  alone -- `\pdftrailerid` below pins the value anyway, which is what makes
  byte-stability a property of THIS SOURCE rather than of the way the recipe
  currently happens to invoke the engine.
* `textutil` writes an EMPTY `docProps/core.xml`, so there is no metadata
  timestamp to pin -- and it is still not reproducible, because the zip entry
  headers carry the wall clock regardless. Two runs a second apart agree only
  by landing in the same two-second DOS-timestamp bucket; five seconds apart
  they differ, and `SOURCE_DATE_EPOCH` does not reach it. The existing
  `fixture_common.pin_docx_timestamps` is the fix, unchanged -- it was written
  for python-docx but rewrites entry timestamps on any zip.

* `gs` stamps `/CreationDate` and `/ModDate`, derives the `/ID` trailer
  from them, and writes an XMP packet carrying a fresh UUID -- three
  run-varying values, and `SOURCE_DATE_EPOCH` reaches none of them. Its own
  `-dOmitInfoDate`, `-dOmitID` and `-dOmitXMP` switches drop all three, and
  measured with them set two runs seconds apart are byte-identical.

* `typst` stamps `/CreationDate` and `/ModDate` from the wall clock and
  derives the `/ID` trailer and the XMP `DocumentID` from the document
  including that date, so an unpinned run moves all four. Its
  `--creation-timestamp <unix>` pins the date and everything derived from
  it: measured on 0.15.1, two compiles SIX seconds apart are byte-identical
  (six, not two -- an earlier probe here measured inside a two-second
  timestamp bucket and concluded wrongly), and `SOURCE_DATE_EPOCH` in the
  environment produces the same bytes as the flag. The recipe passes the
  flag, because an argv is the more legible record. `--ignore-system-fonts`
  is the other half: Typst embeds Libertinus Serif in its own binary, and
  the switch stops a same-named font installed on the machine from being
  picked instead, so the bytes are a property of the Typst version rather
  than of the font set the generating box happens to carry.

What is NOT guaranteed, deliberately
-------------------------------------
Byte-stability holds for a GIVEN producer version, not across versions: a TeX
Live upgrade moves the `/Producer` string and the embedded font subsets. That
coupling is not pinned anywhere, because pinning it would mean either a doc
line recording engine versions (which goes stale silently) or version support
in the shared `prereq_registry` that Homebrew could not honor for BasicTeX
anyway. `tests/test_producer_fixtures.py` gates the structural PROPERTIES
these files carry instead, which an engine upgrade does not move.

A missing producer is a skip, not a failure: `make_fixtures.generate_all`
catches `ProducerUnavailable` so `--force` still regenerates every other
fixture on a machine with no TeX, no macOS, no Ghostscript and no Typst.
`typst` can be installed separately on `PATH` when regenerating the Typst fixture.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from fixture_common import EMAIL, NAME, PHONE, PROFILE, pin_docx_timestamps
from fixture_plain import make_simple_pdf

# Resolve the vendored bounded_run library at one fixed place under the project root.
sys.path.append(str(Path(__file__).resolve().parents[2] / "bounded_run"))

import bounded_run

#: Wall-clock ceiling on each producer run. Each finishes in under two seconds on
#: a one-page document; this is a bound that stops a wedged child process
#: hanging the generator,
#: not a performance expectation.
PRODUCER_TIMEOUT_S = 120.0

#: The fixed timestamp handed to `pdflatex` and `typst`. Any constant does; this
#: is the value `SOURCE_DATE_EPOCH` and the resulting `/CreationDate` carry, and
#: it is deliberately not "now" so a regeneration cannot accidentally agree
#: with the committed bytes for the wrong reason.
SOURCE_DATE_EPOCH = "1234567890"

#: Seed for pdfTeX's `/ID` trailer, whose default is derived from the jobname
#: -- see the module docstring for what that does and does not vary with.
TRAILER_ID = "resume-analysis-producer-fixture"

#: The Ghostscript switches that make `outlined_text.pdf` reproducible: the
#: conversion itself, then the three run-varying stamps dropped (see the
#: module docstring). Held as one tuple so the recipe and its documentation
#: name the same invocation.
GHOSTSCRIPT_OUTLINE_ARGS = (
    "-sDEVICE=pdfwrite",
    "-dNoOutputFonts",
    "-dOmitInfoDate=true",
    "-dOmitID=true",
    "-dOmitXMP=true",
)

#: The body size `tex_resume.pdf` declares. It is the shipped `min_font_size`
#: convention exactly -- which is the point: TeX renders it 0.374% small, so
#: the file measures BELOW the convention it is set at.
TEX_BODY_PT = 10

#: The body size `typst_resume.pdf` declares -- the TeX fixture's, derived
#: rather than restated, so the two files stay the like-for-like pair the
#: producer suite compares. Typst's point is PostScript's 1/72 inch, so unlike
#: TeX this renders at exactly the size it says.
TYPST_BODY_PT = TEX_BODY_PT

#: The size the name is set at in `typst_resume.pdf`: LaTeX's `\Large` under
#: the 10pt class option, which is what the TeX fixture's `{\Large\bfseries}`
#: name resolves to. Stated here because Typst has no named size ladder to
#: borrow it from. The section headings are left to Typst's own default (a
#: level-one heading at 1.4em), since the fixture exists to show what the
#: producer does unprompted.
TYPST_NAME_PT = 14.4

#: The Typst flags that make `typst_resume.pdf` reproducible (see the module
#: docstring): a pinned creation date, and the machine's fonts ignored so the
#: embedded Libertinus Serif is the one used everywhere.
TYPST_COMPILE_ARGS = (
    "--ignore-system-fonts",
    "--creation-timestamp",
    SOURCE_DATE_EPOCH,
)

#: LaTeX's own metacharacters, and the escape each needs in ordinary text.
#: The shared identity constants contain none of these today; escaping means a
#: later edit to one of them fails as a wrong-looking fixture rather than as an
#: opaque TeX error, or worse, silently drops a character.
_TEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

#: Typst markup's metacharacters in ordinary text, each escaped with a
#: backslash. `@` is the one the shared identity actually contains -- an
#: unescaped `@example` in the e-mail address parses as a label reference and
#: fails the compile -- and the rest are here for the same reason the TeX
#: table is: a later edit to a constant fails as a wrong-looking fixture, not
#: as an opaque engine error or a silently dropped character.
_TYPST_ESCAPES = {
    "\\": "\\\\",
    "#": "\\#",
    "*": "\\*",
    "_": "\\_",
    "`": "\\`",
    "$": "\\$",
    "<": "\\<",
    ">": "\\>",
    "@": "\\@",
    "[": "\\[",
    "]": "\\]",
    "~": "\\~",
}


class ProducerUnavailable(RuntimeError):
    """The external producer a recipe needs is not installed on this machine."""


def _tex_escape(text: str) -> str:
    """Escape LaTeX's metacharacters in `text` so it typesets as written."""
    # Backslash first: escaping it after the others would re-escape the
    # backslashes they just introduced.
    for character, replacement in _TEX_ESCAPES.items():
        text = text.replace(character, replacement)
    return text


def _typst_escape(text: str) -> str:
    """Escape Typst markup's metacharacters in `text` so it typesets as written."""
    # Backslash first, for the reason `_tex_escape` gives.
    for character, replacement in _TYPST_ESCAPES.items():
        text = text.replace(character, replacement)
    return text


def _require(tool: str) -> str:
    """Return `tool`'s absolute path, or raise `ProducerUnavailable`.

    Resolved through `PATH` rather than a hardcoded install location, so this
    works on any machine that has the producer.
    """
    found = shutil.which(tool)
    if found is None:
        raise ProducerUnavailable(
            f"{tool} is not on PATH -- this fixture's producer is not installed here"
        )
    return found


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    """Run `command` in `cwd`, raising with its output if it fails.

    Through `bounded_run.run_bounded` rather than `subprocess.run`: it kills
    the process tree before reading back the captured pipes, which is what
    makes `PRODUCER_TIMEOUT_S` an actual bound (see the import bootstrap).
    """
    # `command` is an argv list built here, never a shell string.
    result = bounded_run.run_bounded(
        command,
        cwd=cwd,
        env=env,
        timeout=PRODUCER_TIMEOUT_S,
    )
    if result.returncode != 0:
        # The producer's own diagnostic is the only useful thing here; a bare
        # exit code sends the reader back to re-run it by hand to learn why.
        raise RuntimeError(
            f"{command[0]} exited {result.returncode}:\n"
            f"{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
        )


def _producer_env() -> dict[str, str]:
    """Return the environment a producer runs in, minus anything run-varying.

    Inherited rather than rebuilt: `pdflatex` needs `TEXMFHOME`, `PATH` and
    the rest of its installation's own configuration to find its formats and
    fonts, and a hand-built environment would resolve differently on every
    machine.
    """
    return dict(os.environ)


def tex_resume_source() -> str:
    """Return the LaTeX source `tex_resume.pdf` is typeset from.

    Built from `fixture_common`'s shared identity rather than a literal, so
    this fixture carries the same synthetic person as every other and there
    is one place a real name could ever have to be written. `enumitem` is deliberately unused: a minimal TeX installation
    does not ship it, and a fixture that needs an optional package is a
    fixture that regenerates on fewer machines.
    """
    name, email, phone, profile = (
        _tex_escape(value) for value in (NAME, EMAIL, PHONE, PROFILE)
    )
    return "\n".join(
        (
            # Before \documentclass: this pins the /ID trailer, which pdfTeX
            # otherwise derives from the output file name.
            rf"\pdftrailerid{{{TRAILER_ID}}}",
            rf"\documentclass[{TEX_BODY_PT}pt,letterpaper]{{article}}",
            r"\usepackage[margin=1in]{geometry}",
            r"\pagestyle{empty}",
            r"\begin{document}",
            r"\begin{center}",
            rf"{{\Large\bfseries {name}}}\\[2pt]",
            rf"{email} \quad {phone} \quad {profile}",
            r"\end{center}",
            r"\section*{EXPERIENCE}",
            r"\textbf{Senior Analyst, Example Corp} \hfill 2021--2026\\",
            r"Built the reporting pipeline three teams now plan against.\\",
            r"Reduced month-end close from nine days to two.",
            r"\section*{EDUCATION}",
            r"B.S. in Statistics, Example State University \hfill 2017",
            r"\end{document}",
            "",
        )
    )


def typst_resume_source() -> str:
    r"""Return the Typst source `typst_resume.pdf` is compiled from.

    The same invented CV as `tex_resume_source`, line for line, so the
    producer suite compares two engines and not two documents: the same
    shared identity (one place a real name could ever be written), the same
    body size, the name at the size LaTeX's `\\Large` gives it, the dates
    pushed to the right margin with `#h(1fr)` as `\\hfill` pushes them.

    **The page is set to US Letter explicitly, because Typst's default is
    A4.** The tool reports page size and never gates it, so an A4 fixture
    would pass every check -- but it would then differ from the other
    producers' files in two things instead of one, and the comparison is
    the point. No `#import` of a Universe package, for the reason
    `enumitem` is left out of the TeX source: a package resolves over the
    network on first use, and a fixture that needs one regenerates on fewer
    machines and less reproducibly.
    """
    name, email, phone, profile = (
        _typst_escape(value) for value in (NAME, EMAIL, PHONE, PROFILE)
    )
    return "\n".join(
        (
            '#set page(paper: "us-letter", margin: 1in)',
            f"#set text(size: {TYPST_BODY_PT}pt)",
            "#align(center)[",
            f'  #text(size: {TYPST_NAME_PT}pt, weight: "bold")[{name}] \\',
            f"  {email} #h(1em) {phone} #h(1em) {profile}",
            "]",
            "= EXPERIENCE",
            "*Senior Analyst, Example Corp* #h(1fr) 2021--2026 \\",
            "Built the reporting pipeline three teams now plan against. \\",
            "Reduced month-end close from nine days to two.",
            "= EDUCATION",
            "B.S. in Statistics, Example State University #h(1fr) 2017",
            "",
        )
    )


def textutil_resume_text() -> str:
    """Return the plain text `textutil_resume.docx` is converted from.

    Same shared identity, same reason as `tex_resume_source`. Plain text is
    what `textutil` takes: the point of this fixture is the CONTAINER its
    converter emits, not the words in it.
    """
    return "\n".join(
        (
            NAME,
            f"{EMAIL} | {PHONE} | {PROFILE}",
            "",
            "EXPERIENCE",
            "Senior Analyst, Example Corp   2021-2026",
            "Built the reporting pipeline three teams now plan against.",
            "Reduced month-end close from nine days to two.",
            "",
            "EDUCATION",
            "B.S. in Statistics, Example State University   2017",
            "",
        )
    )


def make_tex_resume_pdf(path: Path) -> None:
    r"""Typeset the LaTeX resume with `pdflatex` and write the PDF to `path`.

    Reproducible byte-for-byte on one engine version: `SOURCE_DATE_EPOCH` and
    `FORCE_SOURCE_DATE` pin the dates -- pdfTeX honors the first only in the
    presence of the second -- and `\pdftrailerid` in the source pins the `/ID`
    trailer. Typesetting happens in a scratch directory so the engine's
    `.aux`/`.log` droppings never land beside the fixture.
    """
    pdflatex = _require("pdflatex")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        source = build / "tex_resume.tex"
        source.write_text(tex_resume_source(), encoding="utf-8", newline="\n")
        _run(
            [pdflatex, "-interaction=batchmode", "-halt-on-error", source.name],
            cwd=build,
            # A minimal environment would lose the TeX installation's own
            # variables; both settings are additions, and `FORCE_SOURCE_DATE`
            # is what makes pdfTeX honor the first one at all.
            env={
                **_producer_env(),
                "SOURCE_DATE_EPOCH": SOURCE_DATE_EPOCH,
                "FORCE_SOURCE_DATE": "1",
            },
        )
        shutil.copyfile(build / "tex_resume.pdf", path)


def make_textutil_resume_docx(path: Path) -> None:
    """Convert the plain-text resume to DOCX with `textutil` and write it to `path`.

    `pin_docx_timestamps` afterwards is not optional: `textutil`'s zip entry
    headers carry the wall clock, so without it two regenerations minutes
    apart differ. See the module docstring.
    """
    textutil = _require("textutil")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        source = build / "textutil_resume.txt"
        source.write_text(textutil_resume_text(), encoding="utf-8", newline="\n")
        produced = build / "textutil_resume.docx"
        _run(
            [textutil, "-convert", "docx", "-output", produced.name, source.name],
            cwd=build,
        )
        shutil.copyfile(produced, path)
    pin_docx_timestamps(path)


def make_outlined_text_pdf(path: Path) -> None:
    """Re-write the simple resume with every glyph converted to outlines, at `path`.

    The source is `simple.pdf` built fresh in a scratch directory by its own
    recipe -- the same words, the same geometry, the same synthetic identity
    -- so the pair differs in exactly one thing: whether the text is text.
    Read back through `rm_seams`, the result has zero characters, zero
    images and several hundred path objects, which is the shape
    `outlined_text_page` exists to name.

    Reproducible byte-for-byte on one Ghostscript version, with the three
    run-varying stamps dropped (`GHOSTSCRIPT_OUTLINE_ARGS`). Like the other
    two producers here, an engine upgrade may move the bytes; what
    `tests/test_producer_fixtures.py` gates is the property.
    """
    ghostscript = _require("gs")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        source = build / "simple.pdf"
        make_simple_pdf(source)
        produced = build / "outlined_text.pdf"
        _run(
            [
                ghostscript,
                "-q",
                f"-o{produced.name}",
                *GHOSTSCRIPT_OUTLINE_ARGS,
                source.name,
            ],
            cwd=build,
        )
        shutil.copyfile(produced, path)


def make_typst_resume_pdf(path: Path) -> None:
    """Compile the Typst resume with `typst` and write the PDF to `path`.

    Reproducible byte-for-byte on one Typst version with
    `TYPST_COMPILE_ARGS`: the creation date pinned (which pins the `/ID`
    and XMP identifiers derived from it) and the machine's fonts ignored.
    Compiled in a scratch directory like the TeX recipe, so nothing but the
    PDF lands beside the fixture. No document author is set, and the only
    identifying string in the output is Typst's own `Creator` -- an engine
    version, which is a pin and not a person.
    """
    typst = _require("typst")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        source = build / "typst_resume.typ"
        source.write_text(typst_resume_source(), encoding="utf-8", newline="\n")
        produced = build / "typst_resume.pdf"
        _run(
            [typst, "compile", *TYPST_COMPILE_ARGS, source.name, produced.name],
            cwd=build,
        )
        shutil.copyfile(produced, path)
