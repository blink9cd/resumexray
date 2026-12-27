"""The plain PDF recipes -- documents drawn straight onto a reportlab canvas.

Split out of `make_fixtures.py` when it crossed the repo-wide 500-line cap, following this directory's own convention of one module
per specialized generator (`fixture_broken_font`, `fixture_columns`,
`fixture_headings`). `make_fixtures.py` keeps what it alone can hold: the
registry that names every fixture, and the CLI that writes them.

The dependency runs one way, as it does for every sibling here -- this module
imports primitives from `fixture_common` and never imports the registry.

**The `rl_config.invariant` assignment travels WITH `make_encrypted_pdf`, and
must.** `pdfencrypt` reads that flag once, at its own import time, so the
assignment has to precede the import in whichever module performs it; leaving
it behind in `make_fixtures.py` would have left this module importing
`pdfencrypt` first and silently losing byte-reproducibility for
`encrypted.pdf` -- a fixture whose whole point is that it repeats.
"""

from __future__ import annotations

from pathlib import Path

import reportlab.rl_config as rl_config
from fixture_samples import CLEAN_LINES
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
    draw_body,
    draw_lines,
)
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

# `pdfencrypt` (imported below) reads `rl_config.invariant` ONCE, at its own
# import time, to decide whether encryption draws its IV/key from a fixed
# byte stream instead of `os.urandom`. The per-Canvas `invariant=1` argument
# governs only timestamp/ID metadata and does not reach this separate check,
# so it must be set here, first (verified: without this, two regenerations of
# encrypted.pdf differed; with it, byte-identical).
rl_config.invariant = 1

from reportlab.lib.pdfencrypt import StandardEncryption  # noqa: E402 - must follow the rl_config.invariant assignment above

# --- Recipe-specific constants ---------------------------------------------
# The shared identity, page geometry and drawing helpers every recipe below
# uses live in `fixture_common`; only the constants belonging to one recipe
# each are declared here.

#: Fixture-only credentials for `make_encrypted_pdf`. These open nothing but the
#: one test PDF generated below; not a secret in the sense project standards means.
_FIXTURE_USER_PASS = "fixture-user-pw"
_FIXTURE_OWNER_PASS = "fixture-owner-pw"

#: Keyword block hidden in `make_hidden_text_pdf` -- resume-plausible tool names
#: chosen only so a "recovered invisible text" oracle check has something to spot.
_HIDDEN_KEYWORDS = "Python Kubernetes Docker Terraform AWS Security-Clearance"

#: The dark band `make_hidden_text_pdf` sets the name on, its depth in
#: points, the near-white an injection hides behind (#FAFAFA), and a
#: microtext size: each sits well inside its technique's range rather than
#: on a boundary, which the unit suite pins from the subject's constants.
_BAND = (0.2, 0.4, 0.6)
_BAND_DEPTH = 60.0
_NEAR_WHITE = (0.98, 0.98, 0.98)
_MICROTEXT_PT = 2.0

#: Half an inch, in points -- the target margin for `make_narrow_margin_pdf`.
_NARROW_MARGIN = 0.5 * INCH


# --- PDF fixtures -----------------------------------------------------------


def make_simple_pdf(path: Path) -> None:
    """Write a single-column resume at normal size and margins -- the happy path."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Fixture: simple resume")
    draw_body(canvas, [NAME, f"{EMAIL} | {PHONE} | {PROFILE}"], font_size=12.0)
    draw_lines(
        canvas,
        INCH,
        PAGE_HEIGHT - INCH - 40,
        [
            "EXPERIENCE",
            "Senior Analyst, Example Corp -- 2021-2026",
            "- Led a cross-functional initiative that cut cycle time by 30%.",
            "- Mentored two junior analysts through their first review cycle.",
            "EDUCATION",
            "B.S. in Statistics, Example State University -- 2017",
            "SKILLS",
            "Python, SQL, data visualization, stakeholder communication",
            # The corpus's ONLY certifications section: two rules read an
            # inventory section and shipped with no sample at all. Pure
            # acronyms, and shorter than the longest line above -- each
            # constraint's reason, and why "no role-shaped phrase" is NOT one
            # of them any more, is in samples/README.md.
            "CERTIFICATIONS",
            "CISSP, PMP, ITIL Foundation, AWS Cloud Certification",
        ],
        font_size=11.0,
    )
    canvas.showPage()
    canvas.save()


def make_two_column_pdf(path: Path) -> None:
    """Write two side-by-side text columns with a clear horizontal gap between them."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    left = [f"Left column line {n}" for n in range(1, 9)]
    right = [f"Right column line {n}" for n in range(1, 9)]
    draw_lines(canvas, 72.0, PAGE_HEIGHT - 90.0, left, font_size=10.0)
    draw_lines(canvas, 324.0, PAGE_HEIGHT - 90.0, right, font_size=10.0)
    canvas.showPage()
    canvas.save()


def make_tiny_font_pdf(path: Path) -> None:
    """Write body text set at exactly 8pt -- below a conventionally readable minimum."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    draw_body(
        canvas,
        [
            NAME,
            EMAIL,
            "EXPERIENCE",
            "Analyst, Example Corp -- 2022-2026",
            "Delivered quarterly reporting for six product lines.",
        ],
        font_size=8.0,
    )
    canvas.showPage()
    canvas.save()


def make_narrow_margin_pdf(path: Path) -> None:
    """Write text whose bounding-box union sits exactly `_NARROW_MARGIN` from every edge."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    font_size = 11.0
    top_baseline = baseline_for_top(PAGE_HEIGHT - _NARROW_MARGIN, font_size)
    bottom_baseline = baseline_for_bottom(_NARROW_MARGIN, font_size)
    # Anchors TOP+LEFT; body lines stay well inside; anchors BOTTOM+RIGHT.
    canvas.setFont(FONT, font_size)
    canvas.drawString(_NARROW_MARGIN, top_baseline, NAME)
    draw_lines(
        canvas,
        _NARROW_MARGIN,
        top_baseline - 16.0,
        [f"{EMAIL} | {PHONE}", "EXPERIENCE", "Analyst, Example Corp -- 2022-2026"],
        font_size=font_size,
    )
    canvas.setFont(FONT, font_size)
    canvas.drawRightString(PAGE_WIDTH - _NARROW_MARGIN, bottom_baseline, PROFILE)
    canvas.showPage()
    canvas.save()


def make_encrypted_pdf(path: Path) -> None:
    """Write a PDF that requires a password to open; `pdfminer` must report it, not raise."""
    encryption = StandardEncryption(
        _FIXTURE_USER_PASS,
        ownerPassword=_FIXTURE_OWNER_PASS,
        canPrint=1,
        canModify=0,
        canCopy=0,
        canAnnotate=0,
    )
    canvas = Canvas(str(path), pagesize=letter, encrypt=encryption, invariant=1)
    draw_body(canvas, [NAME, EMAIL, "EXPERIENCE"], font_size=11.0)
    canvas.showPage()
    canvas.save()


def _write_owner_only_pdf(path: Path, *, can_copy: int) -> None:
    """Write a PDF that opens with NO password but carries an owner password.

    The empty user password is the whole point: `pdfminer` opens the file
    without a prompt, exactly as a reader does, and what distinguishes the
    two fixtures built from this is only the `/P` permission integer --
    `can_copy` sets or clears bit 5, "copy or otherwise extract text and
    graphics", the bit a permission-honoring parser reads before it
    extracts anything. `canPrint=1` and the rest are held constant so the
    pair differs in exactly the one bit under test. reportlab always sets
    bit 10, the accessibility-extraction variant, so neither fixture can
    clear it; the trap's unit tests cover that combination by hand.
    """
    encryption = StandardEncryption(
        "",
        ownerPassword=_FIXTURE_OWNER_PASS,
        canPrint=1,
        canModify=0,
        canCopy=can_copy,
        canAnnotate=0,
    )
    canvas = Canvas(str(path), pagesize=letter, encrypt=encryption, invariant=1)
    draw_body(canvas, [NAME, EMAIL, "EXPERIENCE"], font_size=11.0)
    canvas.showPage()
    canvas.save()


def make_forbidden_extraction_pdf(path: Path) -> None:
    """Write a PDF that opens without a password but forbids text extraction.

    The shape an exporter's "no copying" checkbox produces: it reads
    perfectly in a viewer and in `pdfminer`, and a parser that honors the
    permission (Apache PDFBox's text stripper, and so Tika) refuses it. The
    defect `forbidden_extraction` exists to name.
    """
    _write_owner_only_pdf(path, can_copy=0)


def make_permitted_extraction_pdf(path: Path) -> None:
    """Write a PDF that is encrypted yet permits text extraction: the control.

    Same owner password, same empty user password, bit 5 SET -- so a test
    can tell "encrypted" apart from "extraction forbidden", which is the
    distinction the whole change rests on.
    """
    _write_owner_only_pdf(path, can_copy=1)


def make_hidden_text_pdf(path: Path) -> None:
    """Write a résumé hiding one run per technique, and one white run that is NOT hidden.

    Four planted runs, each attributed to exactly one technique so a finder
    that conflated them would misname one: the keyword line filled in the
    page's own white (the original white-on-white case); the same line in
    `_NEAR_WHITE`, the #FAFAFA a deliberate injection uses; a `_MICROTEXT_PT`
    line in ordinary black; and a black line drawn wholly past the right
    edge of the page box. Above them the name sits in white on a dark band
    -- the shape four browser themes set a name in -- which is the negative
    the painted-background rule exists for: the band is a filled path the
    seam must carry, and the name must not be quoted.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    # The band first, so it is painted under the name: draw order is what
    # `rm_geometry.background_under` reads.
    canvas.setFillColorRGB(*_BAND)
    canvas.rect(0, PAGE_HEIGHT - _BAND_DEPTH, PAGE_WIDTH, _BAND_DEPTH, stroke=0, fill=1)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.setFont(FONT, 16.0)
    canvas.drawString(INCH, PAGE_HEIGHT - _BAND_DEPTH / 2, NAME)
    canvas.setFillColorRGB(0, 0, 0)
    draw_lines(
        canvas,
        INCH,
        PAGE_HEIGHT - _BAND_DEPTH - INCH / 2,
        [EMAIL, "EXPERIENCE", "Analyst, Example Corp -- 2022-2026"],
        font_size=11.0,
    )
    # White-on-white: the page background is white with nothing drawn, so this
    # fill genuinely matches it, not merely approximates it.
    canvas.setFillColorRGB(1, 1, 1)
    canvas.setFont(FONT, 11.0)
    canvas.drawString(INCH, PAGE_HEIGHT - INCH - 160.0, _HIDDEN_KEYWORDS)
    # Near-white: visibly nothing on a white page, and not an exact match.
    canvas.setFillColorRGB(*_NEAR_WHITE)
    canvas.drawString(INCH, PAGE_HEIGHT - INCH - 180.0, _HIDDEN_KEYWORDS)
    # Microtext, in black: hidden by size alone.
    canvas.setFillColorRGB(0, 0, 0)
    canvas.setFont(FONT, _MICROTEXT_PT)
    canvas.drawString(INCH, PAGE_HEIGHT - INCH - 200.0, _HIDDEN_KEYWORDS)
    # Off the page: black, body-sized, and drawn entirely past the right edge.
    canvas.setFont(FONT, 11.0)
    canvas.drawString(PAGE_WIDTH + INCH, PAGE_HEIGHT - INCH - 220.0, _HIDDEN_KEYWORDS)
    canvas.showPage()
    canvas.save()


def make_header_contact_pdf(path: Path) -> None:
    """Write contact details in the page's top margin band, above where the body starts."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    header_font_size = 9.0
    # 0.4in from the top edge -- inside the margin band a 1in-margin body never reaches.
    header_baseline = baseline_for_top(PAGE_HEIGHT - 0.4 * INCH, header_font_size)
    canvas.setFont(FONT, header_font_size)
    canvas.drawCentredString(  # spelling: allow[centred] ReportLab's own canvas method name
        PAGE_WIDTH / 2, header_baseline, f"{NAME} | {EMAIL} | {PHONE}"
    )
    draw_body(
        canvas,
        [
            "EXPERIENCE",
            "Analyst, Example Corp -- 2022-2026",
            "- Delivered quarterly reporting for six product lines.",
        ],
        font_size=11.0,
    )
    canvas.showPage()
    canvas.save()


#: A visible-text/target mismatch target for `make_links_pdf`: an RFC
#: 5737-style "no relation to the visible text next to it" destination, never
#: matched to the anchor text drawn beside it on purpose.
_MISMATCH_TARGET = "https://example.net/mismatched-target"


def make_links_pdf(path: Path) -> None:
    """Write the three link shapes a hyperlink check must tell apart.

    A matching real `/Link` annotation, a URL-shaped bare text run with NO
    annotation, and a real annotation whose target does NOT match its visible
    text -- proving `rm_seams`'s Annots wiring against a real PDF writer's
    output, not only the hand-built dicts its own unit tests use.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    font_size = 11.0
    leading = font_size * 1.3
    top_y = PAGE_HEIGHT - INCH
    canvas.setFont(FONT, font_size)

    matching_text = f"Real link: {PROFILE}"
    canvas.drawString(INCH, top_y, matching_text)
    matching_width = canvas.stringWidth(matching_text, FONT, font_size)
    canvas.linkURL(
        f"https://{PROFILE}",
        (INCH, top_y - 2.0, INCH + matching_width, top_y + font_size),
        relative=0,
    )

    bare_y = top_y - leading
    bare_text = f"Plain text, not a link: {PROFILE}"
    canvas.drawString(INCH, bare_y, bare_text)
    # Deliberately no linkURL call: looks like the line above, has no annotation.

    mismatch_y = bare_y - leading
    mismatch_text = f"Mismatched link: {PROFILE}"
    canvas.drawString(INCH, mismatch_y, mismatch_text)
    mismatch_width = canvas.stringWidth(mismatch_text, FONT, font_size)
    canvas.linkURL(
        _MISMATCH_TARGET,
        (INCH, mismatch_y - 2.0, INCH + mismatch_width, mismatch_y + font_size),
        relative=0,
    )

    canvas.showPage()
    canvas.save()


#: The one substituted letter `make_homoglyph_resume_txt` plants: a Cyrillic
#: er (U+0440) where `Python`'s Latin `p` would be. It is drawn like `p` in
#: every font, which is the whole point.
_CYRILLIC_ER = "\u0440"


def make_homoglyph_resume_txt(path: Path) -> None:
    """Write the clean résumé as plain text with ONE letter of `Python` in Cyrillic.

    The `mixed_script_tokens` positive pole: identical to `clean_resume.txt`
    except for a single code point, so the two files differ in exactly the
    thing the check reports and a diff of the two extracted texts shows one
    character. Plain text rather than a PDF because the check reads the text
    layer and no geometry, so the format that carries the least is the one
    that proves the claim holds on every format.
    """
    lines = [line for line in CLEAN_LINES if line]
    skills = [index for index, line in enumerate(lines) if line.startswith("Python,")]
    assert len(skills) == 1, "the clean body must carry exactly one Python skills line"
    lines[skills[0]] = _CYRILLIC_ER + lines[skills[0]][1:]
    # `newline="\n"` explicitly, on `make_clean_resume_txt`'s own terms: the
    # committed bytes must not depend on the host's line ending.
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
