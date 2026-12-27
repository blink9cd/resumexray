"""The three sample résumés `samples/` demonstrates, in PDF and DOCX.

Why these live here rather than in `samples/`
-----------------------------------------------
`samples/` ships *committed binaries*, exactly as `tests/fixtures/` does, and
for the same reason: a normal test run must not need `reportlab`. Building
them here means one generator, one reproducibility discipline
(`invariant=1` for PDF, `pin_docx_timestamps` for DOCX -- both documented in
`fixture_common`), and one synthetic identity, rather than a second parallel
recipe folder that could drift. `samples/` then holds byte-copies, which is
already how `simple_resume.pdf` got there, and `tests/test_samples.py`
gates that the copies still match.

These are recipes, so they sit beside `fixture_broken_font` in
`make_fixtures`'s `_GENERATORS` table -- this module is not a second entry
point and has no `main`.

What each résumé is FOR, and the trade-off that shaped the messy one
----------------------------------------------------------------------
`clean_resume` is the reachable ceiling: zero `warn`, zero `fail` on `ats`,
zero findings on `quality`, and full coverage of `sample_job.txt` on
`match`. It is not 18/18 `PASS`, and cannot be -- a PDF stores no table
objects, so `layout_tables` reports `N/A` for one, while a DOCX has no laid-
out page, so column count, glyph size and page count report `N/A` for that.
The two formats measure complementary halves; `samples/README.md` says so
rather than implying a perfect run exists.

`messy_resume` deliberately keeps **standard** `EXPERIENCE`/`EDUCATION`
headings even though it is the failure pole, and that is the one non-obvious
decision in this file. An earlier draft renamed every heading, which read as
"more broken" and was strictly worse: with no experience section detected,
`dates_on_every_role` and `reverse_chronological` both reported `N/A` --
checks that could not run instead of checks failing loudly. Recognizable
headings let them reach a real verdict, and the two *extra* non-standard
headings (`MY BACKGROUND`, `THINGS I KNOW`) still trip
`unrecognized_headings`. The renamed draft turned checks that now fail
loudly into checks that could not run; this one leaves exactly one `n/a`,
the structural `layout_tables` no PDF can answer. (`standard_section_names`
was a third such casualty until it was retired -- the argument never rested
on the count.) The tallies themselves are not restated here -- they are the last
line of the committed `samples/messy_resume.pdf.ats.txt`, which is where
they stay true.

`unreadable_resume` exists because the other two structurally cannot show
`fail`-severity parsability: a page whose only content is a raster image
yields zero extractable characters, and that cascades most other checks to
`N/A`. Kept as its own input for exactly that reason -- folding it into
`messy_resume` would have cascaded away every `warn` row that document
exists to produce.

**Both poles share ONE text body across both formats** (`CLEAN_LINES` /
`MESSY_LINES`). That is what lets `tests/test_samples.py` assert that
`profile`/`quality`/`match` render identically from the PDF and the DOCX:
same words in, same report out, with only the format-dependent `ats` checks
differing. Change the text here and both formats move together, which is the
property the invariance gate is testing.
"""

from __future__ import annotations

import io
from pathlib import Path

import docx
from docx.shared import Inches, Pt
from fixture_common import (
    EMAIL,
    FONT,
    INCH,
    NAME,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    PHONE,
    PROFILE,
    baseline_for_bottom,
    baseline_for_top,
    draw_lines,
    draw_lines_sized,
    pin_docx_timestamps,
)
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

#: Paragraph spacing for the DOCX samples, standing in for the blank lines
#: `_write_text_docx` must skip (see its docstring). Cosmetic only -- nothing
#: `ats` measures on a DOCX depends on it.
_DOCX_PARAGRAPH_SPACING_PT = 6

#: Conventional body size and margin the `ats` best-practice checks look for.
#: `clean_resume` sits exactly at both, so it passes without a safety cushion
#: that would hide an off-by-one in the margin arithmetic.
#: Which lines in each pole are SECTION HEADINGS, and how large they are set.
#:
#: Until this landed both poles were drawn at ONE size in both formats, so
#: every sample carried no structural signal at all -- measured: 14 lines all
#: 11.0pt in the clean PDF, 24 lines all 8.0pt in the messy one, and every
#: DOCX paragraph on `Normal` with no run size or bold anywhere. A
#: size-relative heading detector would have found nothing in any sample, in
#: BOTH formats, and the cross-format invariance gate would have passed
#: because the two sides agreed on nothing.
#:
#: **The two ratios differ deliberately.** A detector tuned against a single
#: ratio is fitted to invented data and proves nothing, so the poles span a
#: realistic spread: the clean pole is a modest 13/11 (x1.18), the messy one a
#: strong 11/8 (x1.375). `simple_resume` supplies the NEGATIVE case for free
#: and is left alone -- its name and contact sit at 12pt over an 11pt body
#: (x1.09) and are emphatically not section headings, so any threshold that
#: admits them is wrong.
_CLEAN_HEADINGS = frozenset({"EXPERIENCE", "EDUCATION", "SKILLS"})
_MESSY_HEADINGS = frozenset(
    {"MY BACKGROUND", "EXPERIENCE", "EDUCATION", "THINGS I KNOW"}
)
_CLEAN_HEADING_PT = 13.0
_MESSY_HEADING_PT = 11.0

_CLEAN_FONT_SIZE = 11.0
_CLEAN_MARGIN = INCH

#: `messy_resume`'s geometry: both conventions breached, and breached at a
#: value a reader can recognize in the report ("0.50in >= 1.00in").
_MESSY_FONT_SIZE = 8.0
_MESSY_MARGIN = 0.5 * INCH

#: Anchored bottom-right in the messy PDF so the bottom AND right margins
#: measure 0.50in too. Without an anchor the text block stops mid-page and
#: both of those checks pass, understating the document -- the same
#: two-anchor trick `make_narrow_margin_pdf` uses.
_MESSY_BOTTOM_ANCHOR = "References available upon request."

#: One line per extra page, so `page_count` exceeds the two-page convention.
#: Padding a too-long résumé actually accumulates, not filler.
_MESSY_EXTRA_PAGES: tuple[str, ...] = (
    "Portfolio available upon request.",
    "Interests: reading.",
)

#: The clean pole. Every bullet opens with a distinct strong verb and carries
#: a figure (100% quantified, no repeated verbs); nothing here appears in
#: `data/cliches.json` or `data/weak_verbs.json`; and the SKILLS line carries
#: every required term in `samples/sample_job.txt`. Hyphenated compounds are
#: avoided deliberately -- the spell checker flags `cross-functional`, which
#: is what keeps `simple.pdf` off a clean sheet.
CLEAN_LINES: tuple[str, ...] = (
    NAME,
    f"{EMAIL} | {PHONE} | {PROFILE}",
    "",
    "EXPERIENCE",
    "Senior Data Analyst, Example Corp -- 2021-2026",
    # Authored as a WRAPPED bullet -- two physical lines, the second opening
    # lowercase, exactly as a PDF extractor yields a bullet that runs past the
    # text column. It is the clean pole's job to prove `rm_bullets` works:
    # before it, this pair made `dates_on_every_role` report the continuation
    # as an undated role and dropped "30%" from the quantification count, so
    # a resume that must have NO warn and NO fail could not have contained
    # one. Both lines stay under the length of the longest other line so no
    # margin check is disturbed.
    "- Led a migration of 40 reporting pipelines across four business units,",
    "cutting the nightly refresh time by 30% and retiring two schedulers.",
    "- Mentored 4 junior analysts through their first 2 review cycles.",
    "- Automated 12 manual reports, saving 15 hours every month.",
    "",
    "Data Analyst, Example Labs -- 2018-2021",
    "- Built 3 forecasting models that improved accuracy by 18%.",
    "- Designed 25 dashboards adopted by 6 partner teams.",
    "",
    "EDUCATION",
    "B.S. in Statistics, Example State University -- 2017",
    "",
    "SKILLS",
    "Python, SQL, data visualization, stakeholder communication",
)

#: The failure pole. Each line below is chosen to trip a *named* check, so a
#: reader comparing the two reports can attribute every finding:
#:   no phone .................. contact_block_complete (the one `fail`)
#:   MY BACKGROUND/THINGS I KNOW unrecognized_headings
#:   third role has no dates ... dates_on_every_role
#:   2015-2018 before Jan 2018 . reverse_chronological
#:   `09/2011` in EDUCATION .... consistent_date_format (a second date family;
#:                               placed outside EXPERIENCE so it cannot also
#:                               give the undated role a date)
#:   cliche/weak/passive lines . the `quality` cliche, weak-verb and passive
#:                               tallies, with `Helped` twice for repeated verbs
#:   no digit in any bullet .... 0% quantified
#:   three misspellings ........ the spelling tally
#:   an unexpanded `KPI` ....... the unexpanded-acronym tally
#:   `and and` ................. the doubled-word check
#:   one lower-case bullet ..... bullet_style, capitalization axis
#:   one bullet with no period . bullet_style, punctuation axis
#:   Word/email/teamwork ....... zero overlap with sample_job.txt's requirements
_MESSY_BODY: tuple[str, ...] = (
    NAME,
    EMAIL,
    "",
    "MY BACKGROUND",
    "A results-driven team player and self-starter with a proven track record.",
    "Detail-oriented professional who can hit the ground running.",
    "",
    "EXPERIENCE",
    "Junior Analyst, Example Labs -- 2015-2018",
    "- Helped with various reporting tasks as needed.",
    "- Assisted with the quarterly KPI review process.",
    "- Was responsible for a number of ad hoc requests.",
    "",
    "Analyst, Example Corp -- Jan 2018 to March 2021",
    # Lower-case opening where the other seven bullets are capitalized --
    # the `bullet_style` capitalization axis.
    "- worked on several projects that were managed by the wider team.",
    "- Helped out with occassional data clenaing and recieved feedback.",
    # "and and" -- the doubled-word check. Both tokens spell correctly, so
    # nothing else in the tool sees it.
    "- Duties included attending meetings and and taking notes.",
    # Present tense under a role that ENDED in March 2021 -- the messy pole
    # must populate every `quality` category, and without this line the
    # tense check finds nothing here (every other bullet is past tense).
    "- Manage the weekly reporting cycle across three teams.",
    "",
    "Senior Analyst, Example Group",
    # No terminal period where the other seven bullets have one -- the
    # `bullet_style` punctuation axis.
    "- Handled escalations and was tasked with the weekly summary",
    "",
    "EDUCATION",
    "Studied at Example State University, 09/2011",
    "",
    "THINGS I KNOW",
    "Microsoft Word, email, teamwork, willingness to learn",
)

#: The messy résumé's full text, in the order a reader (and an extractor)
#: meets it: the body block, then the bottom-right anchor, then one line per
#: extra page. Composed rather than retyped so the PDF -- which places those
#: last three by GEOMETRY rather than in the flow -- and the DOCX, which has
#: no geometry to place them with and simply appends them, carry identical
#: text. That identity is what `tests/test_samples.py` asserts when it
#: reproduces one `profile`/`quality`/`match` expectation from both formats;
#: an earlier draft kept these three PDF-side only and the invariance test
#: caught it immediately.
MESSY_LINES: tuple[str, ...] = (
    *_MESSY_BODY,
    _MESSY_BOTTOM_ANCHOR,
    *_MESSY_EXTRA_PAGES,
)


def _write_text_pdf(
    path: Path,
    lines: tuple[str, ...],
    *,
    title: str,
    font_size: float,
    margin: float,
    headings: frozenset[str] = frozenset(),
    heading_size: float = 0.0,
) -> Canvas:
    """Draw `lines` as one left-anchored block `margin` from the top and left edges.

    Anchors the FIRST line by its glyph top rather than its baseline
    (`baseline_for_top`), which is the whole difference between a document
    that measures `1.00in` and one that measures `0.87in`: `draw_body` treats
    its `top_y` as a baseline, so a caller wanting an exact top margin must
    do this conversion. Returns the still-open canvas so a caller can add its
    own anchors before saving.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle(title)
    draw_lines_sized(
        canvas,
        margin,
        baseline_for_top(PAGE_HEIGHT - margin, font_size),
        [(line, heading_size if line in headings else font_size) for line in lines],
    )
    return canvas


def _write_text_docx(
    path: Path,
    lines: tuple[str, ...],
    *,
    margin: float,
    body_size: float,
    headings: frozenset[str] = frozenset(),
    heading_size: float = 0.0,
) -> None:
    """Write each non-blank line as a paragraph, with every page margin set to `margin`.

    **Blank entries are SKIPPED, and that is required for correctness, not
    tidiness.** The blanks in `CLEAN_LINES`/`MESSY_LINES` are vertical spacing
    for the PDF, where an empty `drawString` puts no glyphs on the page and so
    yields no extracted line at all. A DOCX has no such notion: an empty
    paragraph survives extraction as an empty *line*, which shifts every line
    number after it. Measured on the messy pole: 29 extracted lines from the
    DOCX against 23 from the PDF, so `quality`'s spelling and acronym findings
    cited "line 4" from one and "line 3" from the other -- identical findings,
    different citations, and the two formats stopped being comparable. Skipping
    the blanks makes the extracted text identical, which is what
    `tests/test_samples.py`'s invariance cases assert. It is also the more
    realistic document: spacing in Word belongs to the paragraph style, and an
    empty paragraph is a known Word anti-pattern.

    That divergence is a property of the FORMATS, not a defect this works
    around -- a real DOCX résumé written with empty paragraphs genuinely does
    produce different line citations from its own PDF export. `samples/
    README.md` records it where a reader will meet it.

    `margin` is in points, the unit the PDF side works in; `Inches` is the only
    unit python-docx offers that round-trips it exactly.

    **`body_size` is set explicitly on every non-heading run, and omitting it
    silently un-did the size hierarchy on one pole.** A run that declares no
    size inherits `docDefaults`, which python-docx's stock template puts at
    11pt -- so the messy pole, whose PDF twin is 8pt body against 11pt
    headings, was written as 11pt against 11pt. Its DOCX carried NO
    hierarchy, structural detection found nothing in it while finding four
    headings in the PDF, and the two files stopped being the same résumé.
    Nothing reported it: `ats` calls a DOCX's body size "not measurable"
    whatever the runs say, because the document has not been laid out.
    `styled_headings.docx` remains the fixture that exercises the
    `docDefaults` path, so setting a size here costs no coverage of it.
    """
    document = docx.Document()
    for section in document.sections:
        section.top_margin = Inches(margin / INCH)
        section.bottom_margin = Inches(margin / INCH)
        section.left_margin = Inches(margin / INCH)
        section.right_margin = Inches(margin / INCH)
    for line in lines:
        if not line:
            continue
        paragraph = document.add_paragraph(line)
        # Restores the visual separation the skipped blanks provided, without
        # putting an extractable empty line back into the document.
        paragraph.paragraph_format.space_after = Pt(_DOCX_PARAGRAPH_SPACING_PT)
        for run in paragraph.runs:
            run.font.size = Pt(body_size)
        if line in headings:
            # DIRECT run formatting, deliberately, and NOT a named `Heading 1`
            # style: this is the shape that defeats a style-name detector, and
            # it is what real resumes overwhelmingly use. The dedicated
            # `styled_headings.docx` fixture covers the named-style shape, so
            # between them both DOCX heading idioms are exercised.
            for run in paragraph.runs:
                run.font.size = Pt(heading_size)
                run.bold = True
    document.save(str(path))
    pin_docx_timestamps(path)


def make_clean_resume_pdf(path: Path) -> None:
    """Write the pass pole as a PDF: 1in margins, 11pt body, one page."""
    canvas = _write_text_pdf(
        path,
        CLEAN_LINES,
        title="Sample: clean resume",
        font_size=_CLEAN_FONT_SIZE,
        margin=_CLEAN_MARGIN,
        headings=_CLEAN_HEADINGS,
        heading_size=_CLEAN_HEADING_PT,
    )
    canvas.showPage()
    canvas.save()


def make_clean_resume_docx(path: Path) -> None:
    """Write the pass pole as a DOCX: the same words, 1in margins."""
    _write_text_docx(
        path,
        CLEAN_LINES,
        margin=_CLEAN_MARGIN,
        body_size=_CLEAN_FONT_SIZE,
        headings=_CLEAN_HEADINGS,
        heading_size=_CLEAN_HEADING_PT,
    )


def make_clean_resume_txt(path: Path) -> None:
    """Write the pass pole as plain text: the same words, no geometry at all.

    The third CAPABILITY CLASS (`rm_rule_basis.FORMATS`), and the one no
    `samples/` file covers: a résumé is SENT as a PDF or a DOCX, so `samples/`
    ships those two, while `tests/test_check_applicability_matrix.py` needs
    one document in all three to compare a check's verdict across them.

    **Blank entries are skipped, exactly as `_write_text_docx` skips them**,
    and for that function's own reason: a blank line survives extraction from
    a flow format as an empty LINE and shifts every line number after it,
    while the PDF's blanks put no glyphs on the page and so yield no extracted
    line at all. Skipping them makes this file's extracted text identical to
    the DOCX's, which is what lets the matrix test attribute a difference
    between two reports to the FORMAT rather than to the words.
    """
    # `newline="\n"` explicitly: text mode would otherwise translate to the
    # host's line ending, so this committed fixture's bytes would differ by the
    # machine that regenerated it -- the same reproducibility discipline
    # `invariant=1` and
    # `pin_docx_timestamps` give the binaries beside it.
    path.write_text(
        "\n".join(line for line in CLEAN_LINES if line) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def make_messy_resume_pdf(path: Path) -> None:
    """Write the failure pole as a PDF: half-inch margins, 8pt body, three pages."""
    canvas = _write_text_pdf(
        path,
        _MESSY_BODY,
        title="Sample: messy resume",
        font_size=_MESSY_FONT_SIZE,
        margin=_MESSY_MARGIN,
        headings=_MESSY_HEADINGS,
        heading_size=_MESSY_HEADING_PT,
    )
    # Anchors the bottom and right margins at 0.50in each -- see
    # `_MESSY_BOTTOM_ANCHOR`.
    canvas.setFont(FONT, _MESSY_FONT_SIZE)
    canvas.drawRightString(
        PAGE_WIDTH - _MESSY_MARGIN,
        baseline_for_bottom(_MESSY_MARGIN, _MESSY_FONT_SIZE),
        _MESSY_BOTTOM_ANCHOR,
    )
    canvas.showPage()
    for trailing in _MESSY_EXTRA_PAGES:
        draw_lines(
            canvas,
            _MESSY_MARGIN,
            baseline_for_top(PAGE_HEIGHT - _MESSY_MARGIN, _MESSY_FONT_SIZE),
            (trailing,),
            font_size=_MESSY_FONT_SIZE,
        )
        canvas.showPage()
    canvas.save()


def make_messy_resume_docx(path: Path) -> None:
    """Write the failure pole as a DOCX: the same words, half-inch margins.

    No page-count or font-size counterpart: a DOCX has not been laid out, so
    `ats` reports both as `N/A` for it however this is written (module
    docstring). The margins DO carry across, which is why they are set.
    """
    _write_text_docx(
        path,
        MESSY_LINES,
        margin=_MESSY_MARGIN,
        body_size=_MESSY_FONT_SIZE,
        headings=_MESSY_HEADINGS,
        heading_size=_MESSY_HEADING_PT,
    )


def _gray_page_image() -> Image.Image:
    """Return the flat raster stand-in for a scanned résumé page."""
    return Image.new("RGB", (400, 500), color=(210, 210, 210))


def make_unreadable_resume_pdf(path: Path) -> None:
    """Write a résumé that is one flat image -- zero extractable characters."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: unreadable resume")
    canvas.drawImage(
        ImageReader(_gray_page_image()),
        _CLEAN_MARGIN,
        _CLEAN_MARGIN,
        width=PAGE_WIDTH - 2 * _CLEAN_MARGIN,
        height=PAGE_HEIGHT - 2 * _CLEAN_MARGIN,
    )
    canvas.showPage()
    canvas.save()


def make_unreadable_resume_docx(path: Path) -> None:
    """Write the DOCX counterpart: a document whose only content is one image."""
    document = docx.Document()
    buffer = io.BytesIO()
    _gray_page_image().save(buffer, format="PNG")
    buffer.seek(0)
    document.add_picture(buffer, width=Inches(6.0))
    document.save(str(path))
    pin_docx_timestamps(path)
