"""The structural-heading fixtures: the two shapes the sample poles cannot carry.

A sibling recipe module to `fixture_samples`, in the same relationship
`fixture_broken_font` already has to it -- one recipe family per module, so
no single file owns every binary in the project.

**Why these exist at all.** The sample poles cover upper-case headings set
with DIRECT run formatting, which is the common real shape. They cannot cover
the two that break a naive detector:

- headings whose case makes them invisible to `str.isupper()`, which is what
  `rm_sections._looks_like_heading` tests -- and what Word's small-caps and
  All-Caps FORMATTING both extract as, being rendering properties rather than
  characters;
- headings whose size lives on a NAMED style rather than on any run, where
  every `run.font.size` is `None` and a run-size-only reader sees a document
  with no emphasis anywhere.

The mixed-case pair ships in both formats so cross-format convergence can be
asserted on it directly, rather than inferred from the poles.
"""

from __future__ import annotations

from pathlib import Path

import docx
from docx.shared import Inches, Pt

from fixture_common import INCH, pin_docx_timestamps
from fixture_samples import (
    _CLEAN_FONT_SIZE,
    _CLEAN_MARGIN,
    _DOCX_PARAGRAPH_SPACING_PT,
    EMAIL,
    NAME,
    PHONE,
    _write_text_docx,
    _write_text_pdf,
)

#: A resume whose headings are TITLE CASE, not upper case. This is the
#: motivating false-negative class: `rm_sections._looks_like_heading` is
#: `str.isupper()`, so every heading below is invisible to text-only
#: detection -- not reported, not recognized, bounding nothing. Word's
#: small-caps and All-Caps FORMATTING extract exactly this way too, since
#: both are rendering properties rather than characters.
_MIXED_CASE_LINES: tuple[str, ...] = (
    NAME,
    f"{EMAIL} | {PHONE}",
    "",
    "Professional Experience",
    "Senior Data Analyst, Example Corp -- 2021-2026",
    "- Led a migration of 40 reporting pipelines, cutting refresh time by 30%.",
    "",
    "Education",
    "B.S. in Statistics, Example State University -- 2017",
    "",
    "Core Skills",
    "Python, SQL, data visualization",
)
_MIXED_CASE_HEADINGS = frozenset(
    {"Professional Experience", "Education", "Core Skills"}
)
#: 13/11 (x1.18), matching the clean pole: this fixture varies CASE, so it
#: must hold the size ratio constant to isolate that one variable.
_MIXED_CASE_HEADING_PT = 13.0


def make_mixed_case_headings_pdf(path: Path) -> None:
    """Title-Case headings at x1.18, as a PDF -- invisible to `isupper()` detection."""
    canvas = _write_text_pdf(
        path,
        _MIXED_CASE_LINES,
        title="Fixture: mixed-case headings",
        font_size=_CLEAN_FONT_SIZE,
        margin=_CLEAN_MARGIN,
        headings=_MIXED_CASE_HEADINGS,
        heading_size=_MIXED_CASE_HEADING_PT,
    )
    canvas.save()


def make_mixed_case_headings_docx(path: Path) -> None:
    """The same document as a DOCX, for the cross-format convergence test.

    Direct run formatting, matching the poles: the PDF has only size to go
    on, so the DOCX must be detectable by size too or the two formats cannot
    converge on the same spans.
    """
    _write_text_docx(
        path,
        _MIXED_CASE_LINES,
        margin=_CLEAN_MARGIN,
        body_size=_CLEAN_FONT_SIZE,
        headings=_MIXED_CASE_HEADINGS,
        heading_size=_MIXED_CASE_HEADING_PT,
    )


def make_styled_headings_docx(path: Path) -> None:
    """Headings carried by a NAMED `Heading 1` style, with no direct run size.

    The other DOCX heading idiom, and the one a style-name check sees while a
    run-size check does not: `run.font.size` is None on every paragraph here,
    because the size lives on the style. Between this fixture and the poles
    (which use direct formatting and no named style) both shapes are covered,
    which is the point -- a detector handling only one of them silently fails
    on half of real documents.
    """
    document = docx.Document()
    for section in document.sections:
        section.top_margin = Inches(_CLEAN_MARGIN / INCH)
        section.bottom_margin = Inches(_CLEAN_MARGIN / INCH)
        section.left_margin = Inches(_CLEAN_MARGIN / INCH)
        section.right_margin = Inches(_CLEAN_MARGIN / INCH)
    for line in _MIXED_CASE_LINES:
        if not line:
            continue
        style = "Heading 1" if line in _MIXED_CASE_HEADINGS else None
        paragraph = document.add_paragraph(line, style=style)
        paragraph.paragraph_format.space_after = Pt(_DOCX_PARAGRAPH_SPACING_PT)
    document.save(str(path))
    pin_docx_timestamps(path)


#: A résumé that sets its JOB TITLES at heading size, which most community
#: layouts do. Every role line is then measured `Emphasis.HEADING` and bounds
#: a span of its own -- correctly, since it does separate one role from the
#: next -- while naming no section. The whole point is that its sections ARE
#: named: an emphasis-derived span must not make a document look badly-named
#: when every heading it actually wrote is standard.
_EMPHASIZED_ROLE_LINES: tuple[str, ...] = (
    NAME,
    f"{EMAIL} | {PHONE}",
    "",
    "PROFESSIONAL EXPERIENCE",
    "Senior Data Analyst, Example Corp -- 2021-2026",
    "- Led a migration of 40 reporting pipelines, cutting refresh time by 30%.",
    "Data Analyst, Example Labs -- 2018-2021",
    "- Built a reporting pipeline twelve teams now run their week from.",
    "",
    "EDUCATION",
    "B.S. in Statistics, Example State University -- 2017",
)
#: The section headings AND the role lines, so the emphasis signal cannot
#: tell them apart -- which is exactly the corpus shape.
_EMPHASIZED_ROLE_HEADINGS = frozenset(
    {
        "PROFESSIONAL EXPERIENCE",
        "EDUCATION",
        "Senior Data Analyst, Example Corp -- 2021-2026",
        "Data Analyst, Example Labs -- 2018-2021",
    }
)

#: A résumé whose contact block sits SEVEN non-blank lines below the name --
#: past the five a proximity window looked through. Extraction reorders
#: columns freely, so this separation is ordinary rather than exotic; the
#: measured corpus puts the email above the name as readily as below it.
#: Nothing between the two carries a contact detail, which is what makes the
#: old window miss and the name read as a section heading.
_DISTANT_CONTACT_LINES: tuple[str, ...] = (
    NAME.upper(),
    "Senior Data Analyst",
    "San Francisco, USA",
    "Available immediately",
    "Open to relocation",
    "Fluent in Spanish",
    f"{EMAIL} | {PHONE}",
    "",
    "EXPERIENCE",
    "Analyst, Example Corp -- 2021-2026",
    "- Rebuilt the weekly forecast, cutting its error by a fifth.",
)
#: The NAME is emphasized, as a résumé's name almost always is. That is what
#: opened a spurious section over the contact block when the exemption missed.
_DISTANT_CONTACT_HEADINGS = frozenset({NAME.upper(), "EXPERIENCE"})


def make_emphasized_role_lines_pdf(path: Path) -> None:
    """Job titles set at heading size, above sections that ARE named."""
    canvas = _write_text_pdf(
        path,
        _EMPHASIZED_ROLE_LINES,
        title="Fixture: emphasized role lines",
        font_size=_CLEAN_FONT_SIZE,
        margin=_CLEAN_MARGIN,
        headings=_EMPHASIZED_ROLE_HEADINGS,
        heading_size=_MIXED_CASE_HEADING_PT,
    )
    canvas.save()


def make_distant_contact_block_pdf(path: Path) -> None:
    """An emphasized name seven non-blank lines above its own contact details."""
    canvas = _write_text_pdf(
        path,
        _DISTANT_CONTACT_LINES,
        title="Fixture: distant contact block",
        font_size=_CLEAN_FONT_SIZE,
        margin=_CLEAN_MARGIN,
        headings=_DISTANT_CONTACT_HEADINGS,
        heading_size=_MIXED_CASE_HEADING_PT,
    )
    canvas.save()
