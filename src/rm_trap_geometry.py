"""The traps answered by WHERE the glyphs sit on the page.

Each trap here asks a question about position -- how many columns the glyphs
form, whether any sit in the header/footer band, and how far down the last
page they reach.

`divergent_reading_order` deliberately stays in `rm_traps`. It reads the
glyphs' ORDER rather than their position, and comparing two readings of the
same page is a different kind of question from measuring one.

The thresholds these apply live here too, with the traps that apply them: a
measurement and the line drawn through it are different decisions, but the
line belongs beside the code that draws it, not beside the code that measures.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_model import AtsFinding, Severity
from .rm_seams import PdfPage


from .rm_trap_measures import (
    contact_in_band,
    estimate_columns,
    has_measurable_glyphs,
    page_fill_share,
)
from .rm_trap_abstentions import NO_PAGE_TEXT
from .rm_trap_rows import (
    AT_LEAST,
    COLUMN_UNIT,
    EQUALS,
    PAGE_FILL_UNIT,
    not_measured_row,
    pass_row,
    violation_row,
)

#: What share of a page's height the LAST page's content must span before the
#: page is considered to justify itself.
#:
#: Bracketed by the shipped samples, which measure the union of every glyph
#: box over the page height:
#:
#:     messy_resume  pages 2-3   0.010  <- empty trailing pages (true positive)
#:     simple_resume page 1      0.192  <- a COMPLETE short resume, one page
#:     clean_resume  page 1      0.331  <- a complete resume, generous spacing
#:
#: That brackets any valid threshold to (0.010, 0.192]. The upper bound is the
#: load-bearing one and it is easy to get backwards: a whole short resume
#: occupies only 0.192 of its page, so a trailing page spanning a fifth of the
#: page may well be carrying real content, and a threshold set by intuition
#: ("a quarter of a page is obviously too little") would sit ABOVE the
#: evidence and report a populated page as empty.
#:
#: It sits at 0.10, deliberately near the bottom of that window for the same
#: reason `rm_emphasis._HEADING_RATIO` sits near the top of its own: the two
#: errors do not cost the same. A false positive tells someone to restructure
#: a page that is fine; a false negative merely leaves a spillover unmentioned,
#: which is what the tool did before this check existed. At 0.10 of a
#: letter page the trigger is roughly five or six lines -- the classic
#: spillover -- and nothing denser.
MIN_TRAILING_PAGE_FILL = 0.10


def multi_column_finding(
    pages: Sequence[PdfPage], severities: Mapping[str, Severity]
) -> AtsFinding:
    """The multi_column row: a violation on the worst page, or a measured pass.

    `columns` is the WORST (highest) count across every page -- the same
    "worst case in the document" convention `rm_geometry.
    tightest_margins_in` uses for margins -- and `page_no` is the first page
    reaching it.

    **A document with no glyphs abstains rather than passing**, and this
    function is where the convention it replaces was written. `max`'s
    `default=(None, 1)` used to be read as a genuine measurement -- "the
    vacuous column count of a page that draws nothing is 1" -- so a scanned
    resume was told its text used a single column. The default survives
    because `max` needs one, but it is no longer reachable as a verdict:
    nothing here is published unless some page carried a character to place.
    See `has_measurable_glyphs` for why the question is per-document.
    """
    if not has_measurable_glyphs(pages):
        return not_measured_row("multi_column", severities, catalog=NO_PAGE_TEXT)
    page_no, columns = max(
        (
            (index, estimate_columns(page["chars"], page["width"]))
            for index, page in enumerate(pages, start=1)
        ),
        key=lambda item: item[1],
        default=(None, 1),
    )
    if columns > 1:
        return violation_row(
            "multi_column",
            severities,
            observed=float(columns),
            threshold=1.0,
            unit=COLUMN_UNIT,
            comparison=EQUALS,
            page=page_no,
        )
    return pass_row(
        "multi_column",
        observed=float(columns),
        threshold=1.0,
        unit=COLUMN_UNIT,
        comparison=EQUALS,
    )


def contact_band_finding(
    pages: Sequence[PdfPage], severities: Mapping[str, Severity]
) -> AtsFinding:
    """The contact_in_header_footer row: the first offending page, or a measured pass.

    A boolean presence check, so no observed/threshold/unit/comparison --
    there is no magnitude to state, only where it was found.

    A glyph-free document abstains: scanning zero rows for a contact shape
    finds none, and reporting that as "contact details are not in the header
    or footer band" states a conclusion about text nobody could read.
    """
    if not has_measurable_glyphs(pages):
        return not_measured_row(
            "contact_in_header_footer", severities, catalog=NO_PAGE_TEXT
        )
    page_no = next(
        (index for index, page in enumerate(pages, start=1) if contact_in_band(page)),
        None,
    )
    if page_no is not None:
        return violation_row("contact_in_header_footer", severities, page=page_no)
    return pass_row("contact_in_header_footer")


def multi_column_from_caller(
    docx_columns: int | None, severities: Mapping[str, Severity]
) -> AtsFinding:
    """The multi_column row for a pageless format (DOCX section columns, or TXT n/a)."""
    if docx_columns is None:
        return not_measured_row("multi_column", severities)
    if docx_columns > 1:
        return violation_row(
            "multi_column",
            severities,
            observed=float(docx_columns),
            threshold=1.0,
            unit=COLUMN_UNIT,
            comparison=EQUALS,
        )
    return pass_row(
        "multi_column",
        observed=float(docx_columns),
        threshold=1.0,
        unit=COLUMN_UNIT,
        comparison=EQUALS,
    )


def geometry_traps(
    pages: Sequence[PdfPage] | None,
    severities: Mapping[str, Severity],
    contact_in_header_footer: bool | None,
    docx_columns: int | None = None,
) -> list[AtsFinding]:
    """The two traps that need per-character page POSITIONS, or their pageless twins.

    `pages is None` means the input's format records no page geometry at all
    (DOCX, plain text, HTML). A DOCX still declares section columns (`w:cols`)
    and header/footer parts, so both answer from the caller's measurements when
    present and abstain (`None`) on plain text.
    """
    if pages is None:
        return [
            multi_column_from_caller(docx_columns, severities),
            contact_from_caller(contact_in_header_footer, severities),
        ]
    return [
        multi_column_finding(pages, severities),
        contact_band_finding(pages, severities),
    ]


def contact_from_caller(
    contact_in_header_footer: bool | None, severities: Mapping[str, Severity]
) -> AtsFinding:
    """The header/footer row for a format with no page geometry.

    `None` means nothing measured it -- plain text has no header or footer
    concept at all -- and must stay an abstention rather than becoming a free
    pass, which is the whole reason the parameter is `bool | None` and not a
    `bool` defaulting to False. That default is exactly what this check had
    before: every DOCX reported "could not be measured for this format" while
    python-docx read its header back on request.

    Consulted ONLY for a pageless format. A PDF's answer is measured from its
    own geometry in `contact_band_finding`, so a caller cannot weaken the
    PDF verdict by passing something here -- the same one-way safety property
    `_image_only_trap` documents for `image_only`.
    """
    if contact_in_header_footer is None:
        return not_measured_row("contact_in_header_footer", severities)
    if contact_in_header_footer:
        return violation_row("contact_in_header_footer", severities)
    return pass_row("contact_in_header_footer")


def trailing_page_trap(
    pages: Sequence[PdfPage] | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The trailing-page row: a violation on the last page, or a measured pass.

    **Only the LAST page is judged, and only when there is more than one.** A
    sparse page in the middle of a document is a section break; a sparse page
    at the end is a spillover. A single-page document has no trailing page at
    all, so it passes -- reporting it would be the "density in general" claim
    trailing-page rule distinguishes this, and the corpus says why:
    `simple_resume.pdf` is a complete resume occupying 0.192 of its only page.

    **Page-derived, not glyph-derived, so it keeps measuring on a blank
    page** -- and deliberately so: a trailing page carrying no text IS a
    spillover, which is the finding, and `page_fill_share` returns an honest
    0.0 for it. That is why this trap is absent from `NO_PAGE_TEXT` while
    `multi_column_finding` beside it is not; the two used to share a
    convention and no longer do.

    An empty `pages` list has no trailing page to judge and takes the
    magnitude-free pass below, the same one a single-page document takes.
    """
    if pages is None:
        return [not_measured_row("sparse_trailing_page", severities)]
    if len(pages) < 2:
        # No trailing page exists, so nothing was measured: a pass carrying
        # NO magnitude, not a fabricated "100%". An empty `pages` list lands
        # here too -- there is no last-of-several page either way.
        return [pass_row("sparse_trailing_page")]
    share = page_fill_share(pages[-1])
    observed = share * 100
    threshold = MIN_TRAILING_PAGE_FILL * 100
    if share < MIN_TRAILING_PAGE_FILL:
        return [
            violation_row(
                "sparse_trailing_page",
                severities,
                observed=observed,
                threshold=threshold,
                unit=PAGE_FILL_UNIT,
                comparison=AT_LEAST,
                page=len(pages),
            )
        ]
    return [
        pass_row(
            "sparse_trailing_page",
            observed=observed,
            threshold=threshold,
            unit=PAGE_FILL_UNIT,
            comparison=AT_LEAST,
        )
    ]
