"""The `ats` subcommand's pipeline composition.

`rm_ingest` deliberately does not import `rm_normalize`, and neither pure
stage reads a file itself -- this module is the one place that loads
`data/sections.json` and `data/best_practices.json` and wires the pipeline:
ingest -> normalize -> recognize sections -> ats + practices. Callers invoke
`build_ats_report` and own everything CLI- or UI-shaped (argument parsing,
config-layer resolution, exit codes, rendering); this module owns none of
that, matching every other pure-stage module here.

Separate from the caller edge along the same policy/mechanism-shaped seam as
the `rm_ats`/`rm_geometry` split: pipeline composition lives here, while
argument handling and presentation stay outside. The findings list's two
declaration-driven post-passes live in `rm_ats_stamps`, whose docstring states
that seam.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

from . import (
    rm_ats,
    rm_ats_loaders,
    rm_ats_metadata,
    rm_ats_stamps,
    rm_config,
    rm_data_files,
    rm_hidden_text,
    rm_ingest,
    rm_invisible,
    rm_normalize,
    rm_overlay,
    rm_practices,
    rm_rule_basis,
    rm_scripts,
    rm_seams,
    rm_sections,
    rm_structured,
    rm_text_shapes,
    rm_trap_rows,
    rm_traps,
)
from .rm_ats_loaders import CheckOverrides
from .rm_model import (
    AtsReport,
    EffectiveConfig,
    Emphasis,
    RawParse,
    Typography,
)
from .rm_pdf_limits import DEFAULT_LIMITS, PdfLimitExceeded, open_guarded_pdf
from .rm_seams import PdfPage
from .rm_trap_engines import EngineTexts

#: The four blocks `Parsability.blocks_found` reports on, derived from which
#: canonical sections were recognized.
_EXPECTED_BLOCKS: tuple[str, ...] = ("contact", "experience", "education", "skills")


def _measure_typography_and_recovery(
    raw: RawParse, is_pdf: bool, pages: list[PdfPage]
) -> tuple[Typography, int, int]:
    """Return `(typography, extractable_chars, total_content_chars)` for `raw`.

    PDF: measured fresh from `pages` -- `RawParse`'s own PDF-path typography
    and char counts are `rm_ingest`'s conservative placeholders (its own
    module docstring). DOCX/plain text: `rm_ingest` already measured these
    directly (real python-docx metadata, or a lossless text read), so
    re-deriving them from an empty `pages` list would LOSE the real DOCX
    margins by reporting `applicable=False`.
    """
    if is_pdf:
        extractable, total = rm_ats.measure_char_recovery(pages)
        return rm_ats.measure_typography(pages), extractable, total
    return raw.typography, raw.layout.extractable_chars, raw.layout.total_content_chars


def _validate_positive_threshold(name: str, raw: object) -> float:
    """Validate that a pipeline threshold is a positive finite non-bool number."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise rm_config.ConfigError(
            f"{name} must be a positive finite number, got {raw!r}"
        )
    value = float(raw)
    if not math.isfinite(value) or value <= 0.0:
        raise rm_config.ConfigError(
            f"{name} must be a positive finite number, got {raw!r}"
        )
    return value


def build_ats_report(
    resume: Path | str,
    config: EffectiveConfig | None = None,
    *,
    min_font_size: float | None = None,
    min_margin_inches: float | None = None,
    check_overrides: CheckOverrides | None = None,
) -> AtsReport:
    """Compose ingest -> normalize -> recognize sections -> ats + practices for `resume`.

    Every stage below is a pure function; this module is the one place their
    outputs are threaded together. `resume` is a `Path` for a file on disk or
    raw plain text (`rm_ingest.ingest_source` dispatches on type). Raises
    `rm_ingest.IngestError` for unreadable or broken inputs.

    `config` defaults to `rm_config.default_config()`. Explicit keyword
    arguments (`min_font_size`, `min_margin_inches`, `check_overrides`)
    override the corresponding values from `config`.
    """
    effective = config if config is not None else rm_config.default_config()
    resolved_min_font = _validate_positive_threshold(
        "min_font_size",
        min_font_size
        if min_font_size is not None
        else effective.values["min_font_size"],
    )
    resolved_min_margin = _validate_positive_threshold(
        "min_margin_inches",
        min_margin_inches
        if min_margin_inches is not None
        else effective.values["min_margin_inches"],
    )
    resolved_overrides = (
        check_overrides if check_overrides is not None else effective.check_overrides
    )
    pdf_bytes: bytes | None = None
    if isinstance(resume, Path) and rm_ingest.detect_format(resume) == "pdf":
        try:
            with open_guarded_pdf(resume, DEFAULT_LIMITS) as handle:
                pdf_bytes = handle.read(DEFAULT_LIMITS.max_bytes + 1)
            if len(pdf_bytes) > DEFAULT_LIMITS.max_bytes:
                raise PdfLimitExceeded(
                    f"{resume}: grew past the {DEFAULT_LIMITS.max_bytes:,}-byte cap"
                )
        except PdfLimitExceeded:
            raise
        except Exception as exc:
            raise rm_ingest.IngestError(
                f"{resume}: could not be read as pdf: {exc}"
            ) from exc
    raw, pages, pdf_page_texts = rm_ingest.ingest_source_with_pdf_pages(
        resume, pdf_bytes=pdf_bytes
    )
    canonical, markers, indent_min = rm_ats_loaders.load_section_data()

    is_pdf = raw.source_format == "pdf"
    # Carry the true per-page strings from `_ingest_pdf_with_pages` rather than
    # splitting `raw.text` on `\f`, so a literal form-feed character inside a
    # page's text never fabricates a false page boundary.
    pdf_pages = list(pdf_page_texts) if pdf_page_texts is not None else None
    #: Populated only for a PDF; `None` is what makes the reading-order trap
    #: report itself not-measured for every other format.
    stream_texts: list[str] | None = None
    #: Likewise: the tool's own per-page text beside a second engine's, for
    #: the two-engine trap, and `None` for a format with a single reading.
    engine_texts: EngineTexts | None = None
    structure: rm_seams.PdfStructure | None = None
    form_fields: list[rm_seams.PdfFormField] | None = None
    normalized = rm_normalize.normalize_lines(
        raw.text, pages=pdf_pages, markers=markers, indent_min=indent_min
    )
    normalized_text = normalized.text
    lines = normalized_text.splitlines()
    # `raw.line_emphasis` is measured on the EXTRACTED lines; `lines` are the
    # normalized ones, and normalization drops and merges lines. `remap`
    # re-indexes across that gap and abstains whole if the two decompositions
    # disagree -- see its own docstring for why a shifted map is worse than
    # none, now that a HEADING bounds a section.
    # Hoisted so `recognize` and the unrecognized-heading check below read
    # the SAME geometry: two independent remaps could disagree about which
    # lines carry a gutter, and the second check exists to say what the
    # first one could not bound.
    leads = normalized.remap(raw.line_lead_text, default=None)
    # Hoisted: `recognize` and `subordinate_heading_lines` must read the SAME
    # typography, or the boundary decision and the advice about it disagree.
    heading_emphasis = normalized.remap(raw.line_emphasis, default=Emphasis.UNKNOWN)
    spans = rm_sections.recognize(
        lines, canonical, emphasis=heading_emphasis, leads=leads
    )
    # `spans`, not just `lines`: the check reports only headings that bound
    # NOTHING, and `spans` is the one place that was decided. `subordinate`
    # carries the other half of that decision -- the entry titles `recognize`
    # demoted, which bound no section BY DESIGN and must not be reported as
    # headings to rename.
    unrecognized = rm_sections.unrecognized_headings(
        lines,
        canonical,
        spans=spans,
        leads=leads,
        subordinate=rm_sections.subordinate_heading_lines(
            lines, canonical, emphasis=heading_emphasis, leads=leads
        ),
    )

    has_tables: bool | None = raw.layout.has_tables
    pypdf_pages: list[str] | None = None
    if is_pdf:
        assert isinstance(resume, Path)
        assert pdf_pages is not None
        try:
            stream_texts = rm_seams.read_pdf_stream_texts(resume, data=pdf_bytes)
            pypdf_pages = rm_seams.read_pdf_pypdf_texts(resume, data=pdf_bytes)
            structure = rm_seams.read_pdf_structure(resume, data=pdf_bytes)
            form_fields = rm_seams.read_pdf_form_fields(resume, data=pdf_bytes)
        except (rm_ingest.IngestError, PdfLimitExceeded):
            raise
        except Exception as exc:
            raise rm_ingest.IngestError(
                f"{resume}: could not be read as pdf: {exc}"
            ) from exc
        engine_texts = EngineTexts(pdf_pages, pypdf_pages)
        has_tables = None

    typography, extractable, total = _measure_typography_and_recovery(
        raw, is_pdf, pages
    )
    blocks = {
        name: any(span.canonical == name for span in spans) for name in _EXPECTED_BLOCKS
    }
    # `Parsability` asks which expected blocks were RECOVERABLE, not which
    # were headed -- and a resume rarely carries a "Contact" heading at all,
    # which is exactly why `rm_practices._contact_text` falls back to the
    # whole document when it finds no contact span.
    #
    # Deliberately `has_email`/`has_phone`, never `has_contact_shape`: a
    # portfolio or project URL in Skills or Projects should not mark the
    # contact block as recovered when neither an email nor a phone number
    # is present.
    blocks["contact"] = blocks["contact"] or any(
        rm_text_shapes.has_email(line) or rm_text_shapes.has_phone(line)
        for line in lines
    )
    # Only a PDF supplies an independent denominator (decoded glyphs against
    # glyphs present). For every other format `rm_ingest` sets both counts to
    # the same `len(text)`, so a ratio from them would restate whether the
    # file had words rather than measure how much survived.
    parsability = rm_ats.measure_parsability(
        extractable, total, blocks, measurable=is_pdf
    )

    # Found once, read twice (the rows and the quoted section); `None` for a pageless format.
    hidden_text = rm_hidden_text.find_hidden_text(pages) if is_pdf else None
    findings = rm_traps.detect_traps(
        # `pages if is_pdf else None`, never the empty list: `[]` says "a PDF
        # whose geometry checks ran over no pages", and `None` says "this
        # format has no page geometry to run them against". Passing `[]` here
        # is what made three traps silently absent from every DOCX and
        # plain-text report (`detect_traps`'s own docstring).
        pages if is_pdf else None,
        has_tables=has_tables,
        # `rm_ingest`'s own measurement: python-docx's inline-shape count
        # against the recovered text, or False for a text file, which has no
        # images to be made of. `detect_traps` reads this only for a pageless
        # format -- a PDF's answer is measured per-page inside `rm_traps`, since
        # this DOCUMENT-wide field would miss one scanned page among readable ones.
        image_only=raw.layout.is_image_only,
        unrecognized_headings=unrecognized,
        severities=rm_ats_loaders.load_trap_severities(resolved_overrides),
        stream_texts=stream_texts,
        enabled=rm_ats_loaders.load_trap_enabled(resolved_overrides),
        # `rm_ingest`'s own measurement on a DOCX, and its own `None` on a
        # PDF or plain text -- unlike `has_tables` above, the field is honest
        # on every format, so it is passed straight through.
        text_box_word_counts=raw.layout.text_box_word_counts,
        # `rm_ingest`'s own measurement, and honest about not having one:
        # `None` for a format with no header concept. Read only where
        # `pages` is None -- a PDF's answer is measured from its geometry.
        contact_in_header_footer=raw.layout.contact_in_header_footer,
        # `rm_ingest`'s reading of the file's `/P` permissions; `None` for a format with none.
        extraction=raw.layout.extraction,
        hidden_text=hidden_text,
        mixed_script_tokens=rm_scripts.find_mixed_script_tokens(lines),
        engine_texts=engine_texts,
        structure=structure,
        docx_columns=raw.layout.est_columns if raw.source_format == "docx" else None,
        form_fields=form_fields,
        smartart_or_footnotes=raw.layout.smartart_or_footnotes,
        invisible_chars=rm_invisible.find_invisible_chars(raw.text),
    )
    typography_severities = rm_ats_loaders.load_typography_severities(
        resolved_overrides
    )
    typography_enabled = rm_ats_loaders.load_typography_enabled(resolved_overrides)
    findings += rm_ats.margin_findings(
        typography,
        min_margin_inches=resolved_min_margin,
        severities=typography_severities,
        enabled=typography_enabled,
    )
    findings += rm_ats.font_size_findings(
        typography,
        min_font_size=resolved_min_font,
        severities=typography_severities,
        enabled=typography_enabled,
    )

    # Practices reads `parsed.text.splitlines()` internally and indexes it
    # with the SAME `spans` computed above -- both must come from the
    # normalized text, or the section-span line indices would not line up
    # with what `rm_practices` re-splits on its own.
    # The typography travels WITH the normalized text, remapped the same way
    # `rm_sections.recognize` above already remaps it. Carrying `raw`'s own
    # per-line arrays onto normalized text would misalign them wherever
    # normalization rejoins or drops a line -- and `dates_on_every_role` now
    # indexes them, so a stale mapping would compare one line's slant against
    # another line's text.
    parsed_for_practices = dataclasses.replace(
        raw,
        text=normalized_text,
        line_emphasis=tuple(
            normalized.remap(raw.line_emphasis, default=Emphasis.UNKNOWN)
        ),
        line_italic=tuple(normalized.remap(raw.line_italic, default=None)),
    )
    findings += rm_practices.check(
        parsed_for_practices,
        spans,
        rm_ats_loaders.load_best_practices_checks(resolved_overrides),
    )
    structured_parse = rm_structured.build_parse(parsed_for_practices, spans)
    try:
        metadata_rows, document_metadata = rm_ats_metadata.compose(
            resume, raw.source_format, resolved_overrides, pdf_bytes=pdf_bytes
        )
    except (
        rm_ingest.IngestError,
        PdfLimitExceeded,
        rm_data_files.DataFileError,
        rm_config.ConfigError,
    ):
        raise
    except Exception as exc:
        raise rm_ingest.IngestError(
            f"{resume}: could not be read as {raw.source_format}: {exc}"
        ) from exc
    findings += metadata_rows

    # The roster the report is assembled against. `apply_applicability` is a
    # post-pass over the ASSEMBLED list rather than a condition threaded
    # through each family, for the reason its own docstring gives: the rows
    # come from three families building their check ids as independent
    # literals, so a new one could be written without consulting the roster
    # and nothing would say so.
    check_formats = rm_rule_basis.check_formats()
    applicable_here = rm_ats_stamps.applicable_checks(check_formats, raw.source_format)
    # The three post-passes, each named, so the order they run in reads
    # top-to-bottom instead of inside-out: rewrite the rows this format
    # cannot measure, then stamp onto every row what the roster declares
    # about it -- its provenance, then the formats it is measurable on.
    measured = rm_trap_rows.apply_applicability(
        findings, applicable_here, rm_ats_stamps.NOT_MEASURABLE_CATALOG
    )
    with_basis = rm_ats_stamps.stamped_with_basis(
        measured, rm_rule_basis.rule_bases(rm_rule_basis.ATS)
    )
    stamped = rm_ats_stamps.stamped_with_applicability(with_basis, check_formats)
    parse_rows, metadata_rows = rm_ats_metadata.split_rows(stamped)
    secondary_text = "\n\n".join(pypdf_pages) if pypdf_pages is not None else None
    page_overlays = (
        rm_overlay.build_page_overlays(
            pages,
            findings=parse_rows,
            min_margin_in=resolved_min_margin,
            hidden_text=hidden_text or (),
        )
        if is_pdf
        else ()
    )
    page1_overlay = page_overlays[0] if page_overlays else None
    return AtsReport(
        findings=tuple(parse_rows),
        parsability=parsability,
        typography=typography,
        extracted_text=normalized_text,
        hidden_text=tuple(hidden_text or ()),
        links=tuple(rm_ats.check_links(pages, normalized_text)),
        source_format=raw.source_format,
        hidden_text_applicable=is_pdf,
        links_applicable=is_pdf,
        metadata_findings=tuple(metadata_rows),
        structured_parse=structured_parse,
        document_metadata=document_metadata,
        secondary_extracted_text=secondary_text,
        page1_overlay=page1_overlay,
        page_overlays=page_overlays,
    )
