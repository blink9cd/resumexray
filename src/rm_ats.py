"""ATS traps, measured parsability, typography, hidden text and links.

Everything here is **measured from raw `PdfPage` data** -- per-character font
sizes, bounding boxes and fill colors -- and nothing here reads
`RawParse.layout`, whose `est_columns`, `has_tables` and
`contact_in_header_footer` are `rm_ingest`'s conservative placeholders on
the PDF path, since it deliberately does not interpret geometry. A check
that read a placeholder would always pass, and would look perfectly healthy
doing it.

The structural TRAPS -- what `detect_traps` reports, the catalog of their
wordings, and the two page-position predicates only they use -- live one
module over, in `rm_traps`, which imports this one for character recovery.
They left when the four silently-absent DOCX traps pushed this file past the
repo-wide 500-line cap, and the seam is by concern
rather than by size: a trap asks whether the document is SHAPED in a way a
parser trips over, while what stays here MEASURES it -- parsability,
typography, links -- and reports the two threshold conventions. Hidden text
left the same way on 2026-09-05, to `rm_hidden_text`, when the family grew
from one technique to three and its finder, its two measured thresholds and
the page background crossed the cap again.

This module owns the POLICY for the findings it still reports -- the two
threshold conventions; `rm_traps` owns the traps'. Their WORDING, like the
traps', lives one module over again, in `rm_typography_catalog`,
which is also where their severity and on/off state now come from, the same
way `rm_trap_catalog` supplies the traps' -- typography was the last check
family whose severity no configuration file could reach.
The measurements themselves live in `rm_geometry`, which knows nothing about
findings; each constant below is handed down to it as an argument. Text-shape
recognition -- what an email address, a phone number or a URL looks like as
text -- sits on that same seam one module over, in `rm_text_shapes`, which
`rm_practices` imports too so the two cannot answer one question differently.

The two thresholds the spec calls conventions rather than standards (minimum
body size and minimum margin) go one step further and are parameters of their
own check functions, so `--min-font-size` / `--min-margin-inches` can override
them without this module knowing a CLI exists.

Pure stage: every function takes its data as arguments and
opens nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from . import rm_geometry, rm_margins
from .rm_model import (
    AtsFinding,
    LinkFinding,
    MarginSource,
    Parsability,
    Severity,
    Typography,
)
from .rm_seams import PdfPage
from .rm_text_shapes import is_mismatch, url_spans
from .rm_trap_measures import MIN_GUTTER_PAGE_SHARE
from .rm_trap_rows import apply_enabled, not_measured_row, pass_row, violation_row
from .rm_typography_catalog import (
    MARGIN_EDGES,
    MARGIN_REPORT_DECIMALS,
    NO_BODY_TEXT,
    NOT_MEASURED,
    PASS_MESSAGES,
    PASS_MESSAGES_DECLARED,
    TYPOGRAPHY,
    TYPOGRAPHY_DECLARED,
    margin_row_note,
)


#: A font size used by fewer than this share of the dominant size's characters
#: is decoration -- a superscript, a symbol, a drop cap -- not body text, so it
#: must not drag the reported body size down. Anchoring to the dominant size
#: rather than to a flat count keeps the rule meaningful on a one-line page as
#: well as a dense one, and guarantees a non-empty answer whenever there is any
#: text at all, since the dominant size always clears its own share.
_BODY_SHARE_OF_DOMINANT = 0.1

#: `pdfminer` renders a glyph whose code it could not decode as this literal
#: text. Verified against `tests/fixtures/broken_encoding.pdf`, whose embedded
#: subset font ships no `/ToUnicode` CMap.
_UNMAPPED_PREFIX = "(cid:"

#: Measurement-field units/comparison for the two threshold checks
#: below: both pass at or above their threshold, in the unit named.
_INCH_UNIT = "in"
_POINT_UNIT = "pt"
_AT_LEAST = ">="


def measure_char_recovery(pages: Sequence[PdfPage]) -> tuple[int, int]:
    """Return `(extractable_chars, total_content_chars)` across every page.

    Both numbers count glyphs the PDF actually drew; they differ exactly where
    a glyph's code decoded to nothing usable. That difference is the only place
    a broken font encoding is visible as a number, and it is the denominator
    `measure_parsability` needs -- `rm_ingest` sets the two equal on the PDF
    path precisely because it has no detector of its own.

    A code that happens to land on a wrong-but-printable glyph is
    indistinguishable from correct text at this layer, so the extractable count
    is an upper bound on what was really recovered, never an overstatement of
    the damage.
    """
    total = 0
    extractable = 0
    for page in pages:
        for char in page["chars"]:
            total += 1
            if not char["text"].startswith(_UNMAPPED_PREFIX):
                extractable += 1
    return extractable, total


def measure_parsability(
    extractable_chars: int,
    total_content_chars: int,
    blocks: Mapping[str, bool],
    *,
    measurable: bool,
) -> Parsability:
    """Return the recovered-character ratio and which expected blocks were found.

    Measured, never a weighted score invented from guessed penalties: nobody
    can defend why a column costs twenty points, whereas a ratio has a real
    denominator.

    **`measurable` is required, and states whether a real denominator
    existed.** Only a PDF has one -- glyphs that decoded to usable text,
    against the glyphs that were there. `rm_ingest` hands a DOCX and a plain
    text file the same `len(text)` for both arguments, because a flow
    format's extraction IS our knowledge of it, so a ratio computed from them
    could only ever be 1.0 or 0.0. That is not a measurement of parsability
    but a restatement of whether the file had words in it, and it READ as
    reassurance beside a structural warning it could not support.

    It is a parameter rather than something inferred from the arguments
    because the two situations are indistinguishable from here: equal counts
    mean "flow format, no denominator" for one caller and "a PDF whose every
    glyph decoded" for another, and those must not collapse.

    A measurable document with nothing in it reports `0.0` rather than
    dividing by zero -- nothing was recovered, which is a real finding and
    stays distinct from `None`.
    """
    if not measurable:
        return Parsability(extractable_ratio=None, blocks_found=dict(blocks))
    ratio = extractable_chars / total_content_chars if total_content_chars else 0.0
    return Parsability(extractable_ratio=ratio, blocks_found=dict(blocks))


def min_body_pt_from_histogram(histogram: Mapping[float, int]) -> float | None:
    """The smallest size body text actually uses, or None when there is no text.

    Public because `rm_ingest` measures DOCX body size through this same
    rule. It is deliberately NOT a plain `min()` -- see
    `_BODY_SHARE_OF_DOMINANT` -- so a second caller reimplementing "the
    smallest size" would silently disagree with this one on any document
    carrying a superscript or a symbol font, and the two formats of one
    résumé would then report different body sizes.

    `histogram` counts CHARACTERS per size, not lines or paragraphs. A
    caller weighing whole paragraphs equally would let a two-word heading
    outvote a full page of body text.
    """
    if not histogram:
        return None
    dominant = max(histogram.values())
    return min(
        size
        for size, count in histogram.items()
        if count >= dominant * _BODY_SHARE_OF_DOMINANT
    )


def measure_typography(pages: Sequence[PdfPage]) -> Typography:
    """Measure body font sizes, margins and page size from the page characters.

    `applicable` is False for an empty page list, which is what a plain-text
    input produces: the renderer must then print "not applicable for this
    format" rather than a silent pass, because a check that quietly passes when
    it did not run is worse than no check.

    `margin_attribution` (margin-overhang task) names the page, row and tie
    count behind each `margins_in` entry, computed alongside it so
    `margin_findings` can say WHERE a narrow margin comes from, not only how
    narrow it measures. `min_gutter_share=MIN_GUTTER_PAGE_SHARE` reuses the
    `multi_column` trap's own gutter-width policy (`rm_trap_measures`'s own
    docstring) so a two-column row's attribution splits at the same gap a
    reader would call a column boundary, not merely an inter-word space.
    """
    histogram = rm_geometry.size_histogram(pages)
    attribution = rm_margins.tightest_margins_with_attribution_in(
        pages, min_gutter_share=MIN_GUTTER_PAGE_SHARE
    )
    return Typography(
        applicable=bool(pages),
        min_body_pt=min_body_pt_from_histogram(histogram),
        body_pt_histogram={
            f"{size:.1f}": histogram[size] for size in sorted(histogram)
        },
        margins_in=rm_margins.tightest_margins_in(pages),
        # Always MEASURED here (this task): every margin this function reports
        # comes from `rm_margins.tightest_margins_in`'s bounding-box union
        # over rendered characters, never from declared page-setup metadata --
        # see `MarginSource`'s own docstring for why a reader needs to know.
        margin_source=MarginSource.MEASURED,
        margin_attribution={
            edge: (attr.page, attr.row_text, attr.tied_rows)
            for edge, attr in attribution.items()
        },
        page_size_in=rm_margins.page_size_in(pages),
    )


def _page_link_findings(page: PdfPage) -> list[LinkFinding]:
    """Classify every URL-shaped run drawn on one page against its own annotations."""
    rects = rm_geometry.link_rects(page)
    findings: list[LinkFinding] = []
    # One COLUMN at a time, not the whole row. `text_rows` groups by vertical
    # position, so a two-column page yields rows spanning both -- and they
    # arrive fused, because extraction keeps positioned-glyph leaves and drops
    # the synthesized whitespace. A URL regex over that absorbed the start of
    # the text beside it and named a destination the document does not
    # contain. `MIN_GUTTER_PAGE_SHARE` is the same column-gutter width
    # `estimate_columns` judges by, so the two cannot disagree about where a
    # column ends.
    minimum_gutter = page["width"] * MIN_GUTTER_PAGE_SHARE
    for block in (
        block
        for row in rm_geometry.text_rows(page["chars"])
        for block in rm_geometry.row_blocks(row, minimum_gutter)
    ):
        text, owners = rm_geometry.row_text(block)
        for start, end in url_spans(text):
            run = block[owners[start] : owners[end - 1] + 1]
            visible = text[start:end]
            target = rm_geometry.target_over(rm_geometry.char_bbox(run), rects)
            findings.append(
                LinkFinding(
                    visible_text=visible,
                    target=target,
                    is_real_link=target is not None,
                    mismatch=target is not None and is_mismatch(visible, target),
                )
            )
    return findings


# fuzz-target
def check_links(pages: Sequence[PdfPage], text: str) -> list[LinkFinding]:
    """Classify every URL-shaped run: real link or dead text, target agreeing or not.

    Page runs are found geometrically, so each is paired with the annotation
    that actually sits over it -- the only way to tell three identically-worded
    lines apart when one carries a matching link, one carries none and one
    points somewhere else (`tests/fixtures/links.pdf`). `text` then covers the
    inputs that have no pages at all -- a plain-text or DOCX resume -- and is
    read ONLY for those.

    **De-duplicating the two readings by exact text was not enough, and could
    not be.** The text path used to run for a PDF as well, contributing any URL
    the page path had not already named. That worked precisely while both read
    the same characters, and stopped the moment one of them read better: the
    page path now scans a row one COLUMN at a time, so on a two-column page it
    reports `example.com/in/x` where the fused line still says
    `example.com/in/x-`. Neither string contains the other's, so both survived
    and the report named a link the document does not contain -- twice over.
    Where a page exists it is the better evidence, carrying the annotation
    rectangles as well as the glyphs, so it is the only evidence read.

    The cost, stated rather than discovered: a URL that becomes visible only
    after normalization rejoins it across a soft-hyphenated line break is no
    longer picked up on a PDF. That is a narrower loss than a fabricated
    destination is a harm, and the page path still reports whatever run is
    genuinely drawn on each line.

    A link anchored on non-URL text ("Portfolio") is out of scope: nothing
    visible claims a destination, so there is no visible/target agreement to
    judge.
    """
    if pages:
        return [finding for page in pages for finding in _page_link_findings(page)]
    return [
        LinkFinding(
            visible_text=text[start:end],
            target=None,
            is_real_link=False,
            mismatch=False,
        )
        for start, end in url_spans(text)
    ]


def margin_findings(
    typo: Typography,
    *,
    min_margin_inches: float,
    severities: Mapping[str, Severity],
    enabled: Mapping[str, bool],
) -> list[AtsFinding]:
    """One finding per page edge, always: a violation, a measured pass, or n/a.

    Every one of the four `MARGIN_EDGES` reports a row now --
    before, an edge that met the threshold, or a `Typography` that never
    applied at all, both produced NOTHING, and a reader could not tell "this
    edge is fine" from "this edge was never measured."

    **The wording is selected by `typo.margin_source`, not just the number**
    (defect fix, an earlier task): a PDF's margin is MEASURED from rendered
    text and a DOCX's is DECLARED page-setup metadata, and the two can
    legitimately disagree without either being wrong (`MarginSource`'s own
    docstring). The check id, threshold, severity and `--strict` behavior
    are unchanged either way -- only which of `TYPOGRAPHY`/
    `TYPOGRAPHY_DECLARED` (violation) or `PASS_MESSAGES`/
    `PASS_MESSAGES_DECLARED` (pass) supplies the row's prose.

    **A MEASURED violation also carries `page` and a `Furthest {dir}:` note**
    (margin-overhang task): `typo.margin_attribution[edge]` names the page,
    row and tie count behind the tightest extent, so the finding can say
    WHERE to look, not only how narrow. `margin_row_note` builds the note
    either way -- a real page/row (unique or mass-tied), a
    blank row, or no attribution at all (its own docstring covers all
    three). A DECLARED violation stays page-setup-only: there is no
    rendered row to attribute to, and a clean pass or a not-measured row
    gets no attribution either -- it belongs on a violation, where it
    answers "where do I look?"

    `severities`/`enabled` reach here from `data/typography.json`
    (`rm_typography_catalog.parse_severities`/`parse_enabled`), the same
    configuration mechanism `data/traps.json` reaches `detect_traps` through.
    Ends with `apply_enabled`, exactly as `detect_traps` does.
    """
    declared = typo.margin_source is MarginSource.DECLARED
    violation_catalog = TYPOGRAPHY_DECLARED if declared else TYPOGRAPHY
    pass_catalog = PASS_MESSAGES_DECLARED if declared else PASS_MESSAGES
    findings = []
    for edge in MARGIN_EDGES:
        check_id = f"narrow_margin_{edge}"
        if not typo.applicable or edge not in typo.margins_in:
            findings.append(
                not_measured_row(check_id, severities, catalog=NOT_MEASURED)
            )
            continue
        observed = typo.margins_in[edge]
        # Compared at the precision the row PRINTS, never on the raw float: a
        # justified edge stops a fraction of a glyph short of its declared
        # inch (pdfTeX's measures 0.99996in), and comparing raw produced
        # "measures 1.00in, below the 1.00in convention" -- a violation of a
        # margin set at the convention, contradicted by its own message.
        # `tests/test_margin_report_precision.py` pins the rule and its size.
        if round(observed, MARGIN_REPORT_DECIMALS) < round(
            min_margin_inches, MARGIN_REPORT_DECIMALS
        ):
            if declared:
                fields: tuple[object, ...] = (observed, min_margin_inches)
                page = None
            else:
                attribution = typo.margin_attribution.get(edge)
                fields = (observed, min_margin_inches, margin_row_note(attribution))
                page = attribution[0] if attribution is not None else None
            findings.append(
                violation_row(
                    check_id,
                    severities,
                    *fields,
                    observed=observed,
                    threshold=min_margin_inches,
                    unit=_INCH_UNIT,
                    comparison=_AT_LEAST,
                    page=page,
                    catalog=violation_catalog,
                )
            )
        else:
            findings.append(
                pass_row(
                    check_id,
                    observed,
                    observed=observed,
                    threshold=min_margin_inches,
                    unit=_INCH_UNIT,
                    comparison=_AT_LEAST,
                    catalog=pass_catalog,
                )
            )
    return apply_enabled(findings, enabled, severities)


def font_size_findings(
    typo: Typography,
    *,
    min_font_size: float,
    severities: Mapping[str, Severity],
    enabled: Mapping[str, bool],
) -> list[AtsFinding]:
    """The body-font-size finding, always: a violation, a measured pass, or n/a.

    The threshold is a convention rather than a standard, which is why it
    arrives as a named parameter instead of a literal here.
    `min_body_pt is None` covers two DIFFERENT situations, and they still say
    so separately (`rm_typography_catalog.NO_BODY_TEXT`'s own comment says
    why that wording lives apart from `NOT_MEASURED`). A `Typography` that
    never applied is a format recording no font sizes at all (plain text);
    one that applied but measured nothing is a document with no body text to
    size (an image-only page). Either way nothing was measured, which is a
    different claim from a measured size that cleared the threshold, and the
    two must render distinctly.

    **Both messages used to say "for this format", and one of them was
    routinely wrong.** Every DOCX reported "could not be measured for this
    format" while `read_docx` was resolving a size for every paragraph -- the
    sizes simply never reached `min_body_pt` (`rm_ingest`). A DOCX now
    measures like any other format, so the remaining n/a cases are about the
    INPUT rather than its format, and are worded that way.

    `severities`/`enabled` reach here the same way `margin_findings` reads
    them; see that function's docstring. Ends with `apply_enabled`, exactly
    as `detect_traps` does.
    """
    check_id = "small_body_font"
    if typo.min_body_pt is None:
        # `typo.applicable` picks which of the two not-measured catalogs
        # applies -- both are `not_measured_row`'s own shape, so neither
        # branch hand-rolls an `AtsFinding`.
        catalog = NO_BODY_TEXT if typo.applicable else NOT_MEASURED
        findings = [not_measured_row(check_id, severities, catalog=catalog)]
    elif typo.min_body_pt < min_font_size:
        findings = [
            violation_row(
                check_id,
                severities,
                typo.min_body_pt,
                min_font_size,
                observed=typo.min_body_pt,
                threshold=min_font_size,
                unit=_POINT_UNIT,
                comparison=_AT_LEAST,
                catalog=TYPOGRAPHY,
            )
        ]
    else:
        findings = [
            pass_row(
                check_id,
                typo.min_body_pt,
                min_font_size,
                observed=typo.min_body_pt,
                threshold=min_font_size,
                unit=_POINT_UNIT,
                comparison=_AT_LEAST,
                catalog=PASS_MESSAGES,
            )
        ]
    return apply_enabled(findings, enabled, severities)
