"""The structural ATS traps: their conditions, thresholds and wording.

Separated from `rm_ats` by concern -- a trap asks whether the document is
SHAPED in a way a parser trips over, while `rm_ats` measures the document
itself. This module owns the two page-geometry predicates nothing else uses (`estimate_columns`, `_contact_in_band`), their
thresholds, and the catalog of every trap's wording, so all of it sits in
one reviewable place.

**Nothing here reads `RawParse.layout`.** `rm_ingest` fills `est_columns`,
`has_tables` and `contact_in_header_footer` with conservative placeholders on
the PDF path; a check reading one would pass unconditionally and look
perfectly healthy doing it. Every trap is either measured from the raw
`PdfPage` characters or handed to `detect_traps` by a caller that genuinely
measured it elsewhere -- and the TYPES say which, so wiring a placeholder in
is unrepresentable rather than merely discouraged: `pages=None` and
`has_tables=None` are this module's two "the format supplies no such data"
spellings, and each turns its checks into `Outcome.NOT_MEASURED` rows.

Pure stage: every function takes its data as arguments and
opens nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_ats import measure_char_recovery
from .rm_invisible import InvisibleCharHit
from .rm_model import (
    AtsFinding,
    ExtractionPermissions,
    HiddenText,
    MixedScriptToken,
    Severity,
)
from .rm_seams import PdfFormField, PdfPage, PdfStructure
from .rm_trap_measures import (
    glyphless_page_paths,
    has_image_only_page,
    has_measurable_glyphs,
    reading_order_similarity,
)
from . import (
    rm_trap_docx,
    rm_trap_engines,
    rm_trap_geometry,
    rm_trap_hidden,
    rm_trap_pdf_extras,
    rm_trap_permissions,
    rm_trap_text,
)
from .rm_trap_abstentions import NO_PAGE_TEXT
from .rm_trap_rows import (
    AT_LEAST,
    AT_MOST,
    PAGE_FILL_UNIT,
    PATH_UNIT,
    UNMAPPED_SHARE_UNIT,
    apply_enabled,
    not_measured_row,
    pass_row,
    violation_row,
)

#: The header/footer band below is the only thing here measured in absolute
#: page units, and this is what converts the inch it is stated in.
#: Above this share of undecodable glyph codes, the document's font encoding is
#: broken rather than merely carrying a few unusual glyphs.
_MAX_UNMAPPED_SHARE = 0.1


#: How similar a page's layout-aware character sequence must be to the same
#: page read with NO layout analysis before the two count as agreeing.
#:
#: Measured across the corpus, as a `difflib` similarity ratio (heuristic OFF
#: -- `reading_order_similarity` says why the default was a defect):
#:
#:     every real sample, every page   1.0000  <- well-formed, no divergence
#:     two_column.pdf                  1.0000  <- NOT a positive case; see below
#:     two_column_resume.pdf           0.6391  <- a violation (0.4246 deflated)
#:     interleaved_columns.pdf         0.5507  <- genuine reading-order damage
#:
#: That brackets any valid threshold to (0.5507, 1.0000). It sits at 0.90,
#: well clear of both ends, because the two errors are not symmetric: a false
#: positive tells someone their PDF is unreadable in a way they cannot see and
#: cannot easily check, which is among the most alarming things this tool can
#: say. Room is left for benign minor reordering that no document in the
#: corpus exhibits but a real-world generator plausibly might.
#:
#: Re-measured against a second engine's order agreement (Apache Tika over
#: PDFBox), over 354 browser-printed layouts and 2,484 real résumés:
#:
#:     cut     layouts flagged (Tika agrees)   real flagged (Tika agrees)
#:     0.85              53  (2)                        2  (1)
#:     0.90              89  (7)                        3  (1)
#:     0.95             179 (17)                       20 (15)
#:
#: At 0.95, fifteen of the twenty real documents flagged are ones a second
#: engine reads in the same order -- the alarming false positive above, on
#: real people's résumés -- so the line stays at 0.90. Under the deflated
#: measure it had flagged 222 layouts and 18 real documents.
#:
#: **`two_column.pdf` scoring 1.0000 is the load-bearing negative.** It is
#: geometrically two-column but draws the left column entirely and then the
#: right, so its byte order already IS its reading order and no parser
#: mis-reads it. A check that reported it would be a false alarm on the very
#: shape it appears to be about -- and the reason `interleaved_columns.pdf`
#: had to be built to have any true positive at all.
_MIN_READING_ORDER_SIMILARITY = 0.90

#: The most vector path objects a page with NO glyphs may draw and still be
#: read as blank. Above it, the page is read as text converted to outlines:
#: a page that renders as a resume and reaches a parser as nothing at all.
#:
#: Measured, in path objects per page as pdfminer counts them (the full
#: method is the check's `data/rule_basis.json` note; this is the summary):
#:
#:     page furniture, 66 browser-printed pages, 20 themes   0 .. 64
#:     sparse trailing page of 19 glyphs, outlined              26
#:     sparsest FULL fixture page (96 glyphs), outlined        119
#:     ordinary full page, outlined                       300 .. 2400
#:
#: Outlining costs 1.2 to 1.5 path objects per glyph it replaces, on every
#: producer tried, so the two poles are the decoration a page carries
#: beside its text and the glyph count of the sparsest page worth reading.
#: The line sits between them and NEARER the outlined pole, because the
#: errors are not symmetric: a false positive tells someone a blank page
#: with a border on it is unreadable text, which is alarming and wrong,
#: while a false negative on a sparse outlined page leaves the existing
#: "no glyphs were found to decode" abstention standing, which is at least
#: not a false claim. A trailing page holding a few outlined lines is
#: therefore missed by design.
_MAX_BLANK_PAGE_PATHS = 100


def _font_encoding_trap(
    pages: Sequence[PdfPage] | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The broken-encoding row: a violation, or a measured pass, or its n/a row.

    Two different abstentions, and they must not be merged: `pages is None`
    means this FORMAT stores characters directly rather than as glyph codes,
    and no glyph on any page means this DOCUMENT gave the decoder nothing to
    work on. `NO_PAGE_TEXT` says the second in its own words.

    `unmapped_share` used to read 0.0 when `total` was zero -- `0/0` published
    as "every glyph decodes to usable text", which is the strongest claim this
    check makes and was being made about no glyphs at all. `observed`/
    `threshold` report a PERCENT of glyphs, matching the ratio
    `_MAX_UNMAPPED_SHARE` is stated in, not the raw counts the violation
    message still quotes.
    """
    if pages is None:
        return [not_measured_row("broken_font_encoding", severities)]
    if not has_measurable_glyphs(pages):
        return [
            not_measured_row("broken_font_encoding", severities, catalog=NO_PAGE_TEXT)
        ]
    extractable, total = measure_char_recovery(pages)
    unmapped_share = (total - extractable) / total if total else 0.0
    observed_pct = unmapped_share * 100
    threshold_pct = _MAX_UNMAPPED_SHARE * 100
    if unmapped_share > _MAX_UNMAPPED_SHARE:
        return [
            violation_row(
                "broken_font_encoding",
                severities,
                extractable,
                total,
                observed=observed_pct,
                threshold=threshold_pct,
                unit=UNMAPPED_SHARE_UNIT,
                comparison=AT_MOST,
            )
        ]
    return [
        pass_row(
            "broken_font_encoding",
            observed=observed_pct,
            threshold=threshold_pct,
            unit=UNMAPPED_SHARE_UNIT,
            comparison=AT_MOST,
        )
    ]


def _image_only_trap(
    pages: Sequence[PdfPage] | None,
    image_only: bool | None,
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """The image-only row: a violation (with its page, for a PDF), or a measured pass.

    The caller's `image_only` is consulted ONLY for a pageless format, and
    that asymmetry is the safety property, not an oversight: `RawParse.layout.
    is_image_only` is document-wide -- `rm_ingest` sets it only when EVERY
    page is image-only -- while this trap is per-page. Measuring here means a
    caller CANNOT weaken the PDF answer by passing that field, because the
    PDF answer never comes from the parameter. A test could not have caught
    the substitution: the two disagree only on a multi-page PDF mixing
    scanned and readable pages, which no fixture is.
    """
    if pages is not None:
        if not has_image_only_page(pages):
            return [pass_row("image_only_page")]
        page_no = next(
            index
            for index, page in enumerate(pages, start=1)
            if not any(char["text"].strip() for char in page["chars"])
            and page["images"] > 0
        )
        return [violation_row("image_only_page", severities, page=page_no)]
    if image_only is None:
        return [not_measured_row("image_only_page", severities)]
    if image_only:
        return [violation_row("image_only_page", severities)]
    return [pass_row("image_only_page")]


def _outlined_text_trap(
    pages: Sequence[PdfPage] | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The outlined-text row: the worst glyph-free page, or a measured pass, or n/a.

    Reads the one signal an outlined page still carries -- the path objects
    its glyphs became -- and only on a page with no glyph at all, since
    paths beside real text are decoration (`glyphless_page_paths` says why).
    Reports the WORST such page and names it, the "worst case in the
    document" convention `_reading_order_trap` and `rm_geometry.
    tightest_margins_in` already use.

    **An image on the page does not gate this.** A template with a headshot
    beside outlined text is the commonest real shape of the defect, and on
    that page `image_only_page` fires too, correctly: its condition holds.
    Reporting only the image would send the reader to re-export "rather than
    a scan", the wrong remedy for a page that was never scanned. Each row
    names its own cause.

    A blank page is a measured PASS, not an abstention: the count ran and
    found nothing drawn. The abstentions on a glyph-free page belong to the
    glyph-derived traps (`NO_PAGE_TEXT`) and are unchanged -- this trap is
    the one that gives that page a cause when it has one.

    `pages is None` is the pageless-format abstention every geometry trap
    makes: a DOCX stores characters, not paths, so it cannot answer.
    """
    if pages is None:
        return [not_measured_row("outlined_text_page", severities)]
    worst = max(glyphless_page_paths(pages), key=lambda item: item[1], default=None)
    if worst is None or worst[1] <= _MAX_BLANK_PAGE_PATHS:
        return [pass_row("outlined_text_page")]
    page_no, path_count = worst
    return [
        violation_row(
            "outlined_text_page",
            severities,
            path_count,
            observed=path_count,
            threshold=_MAX_BLANK_PAGE_PATHS,
            unit=PATH_UNIT,
            comparison=AT_MOST,
            page=page_no,
        )
    ]


def _reading_order_trap(
    pages: Sequence[PdfPage] | None,
    stream_texts: Sequence[str] | None,
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """The reading-order row: the worst diverging page, or a measured pass.

    Reports the WORST page and names it, the same "worst case in the
    document" convention `_multi_column_finding` and `rm_geometry.
    tightest_margins_in` already use.

    `stream_texts` comes from `rm_seams.read_pdf_stream_texts` -- a SECOND
    parse of the same file with layout analysis disabled. It is a parameter
    rather than a measurement because this module is pure and opens nothing;
    `None` means the format supplied none, which is every format without page
    geometry.
    """
    if pages is None or stream_texts is None or len(pages) != len(stream_texts):
        return [not_measured_row("divergent_reading_order", severities)]
    if not has_measurable_glyphs(pages):
        # Both readings recover the empty string from a glyph-free page, and
        # `SequenceMatcher` scores that a perfect 1.0 -- the report then said
        # "Text reads in the same order with or without layout analysis"
        # about a page with no text. Caught on `tests/fixtures/image_only.pdf`.
        return [
            not_measured_row(
                "divergent_reading_order", severities, catalog=NO_PAGE_TEXT
            )
        ]
    comparable = [
        (index, score)
        for index, (page, text) in enumerate(
            zip(pages, stream_texts, strict=False), start=1
        )
        if (score := reading_order_similarity(page, text)) is not None
    ]
    if pages and not comparable:
        # Pages exist but none could be compared -- the two readings recovered
        # different characters throughout, so nothing about ORDER was
        # measured. An empty page list is different and falls through to the
        # vacuously-clean pass every other geometry trap gives it.
        return [not_measured_row("divergent_reading_order", severities)]
    worst_page, similarity = min(
        comparable, key=lambda item: item[1], default=(None, 1.0)
    )
    observed = similarity * 100
    threshold = _MIN_READING_ORDER_SIMILARITY * 100
    if similarity < _MIN_READING_ORDER_SIMILARITY:
        return [
            violation_row(
                "divergent_reading_order",
                severities,
                observed,
                observed=observed,
                threshold=threshold,
                unit=PAGE_FILL_UNIT,
                comparison=AT_LEAST,
                page=worst_page,
            )
        ]
    return [
        pass_row(
            "divergent_reading_order",
            observed=observed,
            threshold=threshold,
            unit=PAGE_FILL_UNIT,
            comparison=AT_LEAST,
        )
    ]


def detect_traps(
    pages: Sequence[PdfPage] | None,
    *,
    has_tables: bool | None,
    image_only: bool | None,
    unrecognized_headings: Sequence[str],
    severities: Mapping[str, Severity],
    contact_in_header_footer: bool | None,
    stream_texts: Sequence[str] | None,
    enabled: Mapping[str, bool],
    text_box_word_counts: Sequence[int] | None,
    extraction: ExtractionPermissions | None,
    hidden_text: Sequence[HiddenText] | None,
    mixed_script_tokens: Sequence[MixedScriptToken],
    engine_texts: rm_trap_engines.EngineTexts | None,
    structure: PdfStructure | None,
    docx_columns: int | None = None,
    form_fields: Sequence[PdfFormField] | None = None,
    smartart_or_footnotes: tuple[int, int, int] | None = None,
    invisible_chars: Sequence[InvisibleCharHit] = (),
) -> list[AtsFinding]:
    """Report every structural trap, in a fixed order, saying which did not run.

    **Every trap emits exactly one row, always.** A clean pass is
    no longer silence: it is a row of its own, `Outcome.CLEAN` and
    `Severity.INFO`, so a reader can tell "ran, found nothing" apart from
    "did not run" (an `Outcome.NOT_MEASURED` row) and from "never rendered
    at all" -- the old failure mode, where three traps contributed nothing on
    every DOCX/plain-text report and read exactly like a check that never
    ran. Several genuinely cannot be measured without page geometry and say
    so; `image_only_page` has an honest answer on those formats too. (No
    count here: the catalog has grown twice since this was written, and a
    restated number goes stale silently -- read `NOT_MEASURED`.)

    `pages` is `None` for a format with no page geometry, and a real list
    (possibly empty) for a PDF. NEVER pass `[]` for a pageless format: an
    empty list is a PDF whose checks ran over nothing, which is a different
    claim, and the two must not collapse.

    `has_tables` and `image_only` are parameters rather than measurements,
    because their only honest source is a caller holding data this module
    never sees. Pass `has_tables=None` when the format cannot report it --
    every PDF, which stores no table objects -- and a `bool` only when
    something genuinely measured it, as `python-docx`'s table count does.
    `image_only` is a plain `bool` because EVERY format can answer it -- but
    it is read only where `pages` is None, since a PDF's answer is measured
    here (`_image_only_trap` says why passing the document-wide
    `RawParse.layout.is_image_only` therefore cannot weaken it). NEVER pass
    `RawParse.layout.has_tables` for a PDF: that field is `rm_ingest`'s
    placeholder `False`, and a check reading it would pass unconditionally
    while looking healthy.

    `unrecognized_headings` likewise comes from `rm_sections`, which owns
    heading recognition.

    `stream_texts` is the same pages read with layout analysis OFF, from
    `rm_seams.read_pdf_stream_texts`, and is required rather than defaulted
    for the same reason `has_tables` must not be handed `rm_ingest`'s
    placeholder: a PDF caller that quietly omitted it would get a
    reading-order check reporting "not measured" forever, which reads exactly
    like a check that has nothing to say. Pass `None` only for a format that
    genuinely has no page geometry.

    `contact_in_header_footer` is the caller's own measurement, read ONLY
    for a pageless format -- `None` where nothing could measure it (plain
    text, which has no header concept), a `bool` where something did (a
    DOCX's header and footer parts). NEVER pass `False` to mean "did not
    look": that is what made this check abstain on every DOCX.

    `severities` maps every cataloged check id to what a VIOLATION of it
    scores, and is required rather than defaulted: it comes from
    `data/traps.json` via `rm_trap_catalog.parse_severities`, and a default
    here would silently restore the hardcoding that file replaced. A clean
    pass ignores it and stays `Severity.INFO` (`pass_row`'s contract); an n/a row
    does NOT, because the two rows for one check must agree on what a
    violation would score or `diff` reports a format difference as a document
    difference.

    `text_box_word_counts` is `rm_ingest`'s own measurement of a DOCX's
    floating text boxes -- one word count per box -- and `None` for a format
    that stores no such objects (every PDF) or cannot carry one (plain
    text). Required rather than defaulted for the reason `stream_texts` is:
    a caller that quietly omitted it would report "not measured" on every
    DOCX forever, which reads exactly like a check that has nothing to say.
    `extraction` is the file's decoded `/P` permissions, from `rm_ingest`
    via `RawParse.layout.extraction`, and is required for the reason
    `stream_texts` is: a PDF caller that quietly omitted it would get a
    `forbidden_extraction` row reporting "not measured" forever. Pass `None`
    only for a format that carries no permission flag -- a DOCX, plain
    text -- and NEVER for an unencrypted PDF, whose record has every bit set
    and is a measured pass, not an abstention.
    `hidden_text` is `rm_hidden_text.find_hidden_text`'s output for the same pages
    -- the runs the HIDDEN TEXT section quotes, handed in rather than
    measured again so the three rows `rm_trap_hidden` builds from it and
    the quoted section cannot disagree. `None` only for a pageless format;
    a PDF that hides nothing passes `[]`, which is three measured passes.
    Required for the reason `stream_texts` is.

    `mixed_script_tokens` is `rm_scripts.find_mixed_script_tokens`'s output
    on the normalized lines, never `None`: every format has a text layer,
    so this check measures on all of them, like `unrecognized_headings`.

    `engine_texts` pairs the tool's own per-page text with a SECOND engine's
    (`rm_trap_engines.EngineTexts`; `rm_seams.read_pdf_pypdf_texts` supplies
    the second half), required for the reason `stream_texts` is. `None` only
    for a format with one reading; a PDF the second engine could not open is
    `EngineTexts(pages, None)`, its own row. `structure` is `rm_seams.
    read_pdf_structure`'s reading of the catalog, `None` only for a format
    with no PDF catalog and never for a PDF, whose untagged catalog is a
    measured finding rather than an abstention.

    `enabled` says which traps to report at all, from `data/traps.json` via
    `rm_trap_catalog.parse_enabled`, and is required for the same reason
    `severities` is: a default here would silently ignore what the operator
    configured, which is the "a flag that does nothing" failure
    `rm_config.DEFAULTS` records in its own comment. A switched-off trap is
    not dropped -- it still emits one row, saying it was disabled -- so the
    row-per-trap invariant above holds whatever the configuration says. Only
    a `convention`-graded trap may be switched off; `parse_enabled` owns that
    rule and refuses the rest.
    """
    findings = rm_trap_geometry.geometry_traps(
        pages, severities, contact_in_header_footer, docx_columns
    )
    findings += rm_trap_docx.table_trap(has_tables, severities)
    findings += rm_trap_docx.text_box_trap(text_box_word_counts, severities)
    findings += rm_trap_docx.smartart_or_footnotes_trap(
        smartart_or_footnotes, severities
    )
    findings += _image_only_trap(pages, image_only, severities)
    findings += _outlined_text_trap(pages, severities)
    findings += _font_encoding_trap(pages, severities)
    findings += rm_trap_permissions.extraction_trap(extraction, severities)
    findings += rm_trap_permissions.structure_row(structure, severities)
    findings += rm_trap_pdf_extras.form_field_text_trap(form_fields, severities)
    findings += rm_trap_pdf_extras.page_orientation_trap(pages, severities)
    findings += rm_trap_hidden.hidden_text_traps(hidden_text, severities)
    findings += rm_trap_geometry.trailing_page_trap(pages, severities)
    findings += _reading_order_trap(pages, stream_texts, severities)
    findings += rm_trap_engines.engines_trap(engine_texts, severities)
    findings.append(rm_trap_text.headings_row(unrecognized_headings, severities))
    findings.append(rm_trap_text.mixed_script_row(mixed_script_tokens, severities))
    findings.append(rm_trap_text.invisible_chars_row(invisible_chars, severities))
    return apply_enabled(findings, enabled, severities)
