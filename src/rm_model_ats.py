"""ATS report: the full output of the `ats` command.

Part of the `rm_model_*` family, sharing frozen+slots semantics, the
mutable-dict-field exception, and `Literal`-vs-`StrEnum` conventions with
every sibling submodule.

Two sibling imports: `Severity` comes from `rm_model_enums` (the
shared-vocabulary module every group reads an enum from, never a sibling
group directly -- see that module's docstring). `Typography` comes from
`rm_model_parse`, reused rather than re-declared here: font/page geometry is
parse output, not an ATS-specific measurement, and `rm_model_parse` has no
reverse dependency on this module, so the import stays one-directional.
"""

from __future__ import annotations

from dataclasses import dataclass

from .rm_model_enums import BasisKind, MetadataSource, Outcome, Severity
from .rm_model_structured import StructuredBasics, StructuredParse
from .rm_model_parse import Typography


@dataclass(frozen=True, slots=True)
class AtsFinding:
    """One structural finding about machine readability.

    `outcome` is what the check actually DID -- see `Outcome`'s own
    docstring for the four states and why they stay apart from severity.
    `applicable` below is a read-only VIEW of it (`True` for `VIOLATED`/
    `CLEAN`, `False` for `NOT_MEASURED`/`DISABLED`), kept because it is the
    name every consumer already asks for. Without the distinction,
    `[INFO] dates_on_every_role: No experience section was detected.`
    (never ran) was formally indistinguishable from `[INFO]
    dates_on_every_role: Every detected role line carries a date.` (ran and
    passed) -- the difference surviving only as English prose. A check that
    quietly passes when it did not run is worse than no check. `outcome` has no default, so every construction site must
    say which of the four states it means.

    **`configured_severity` is not a verdict when `applicable` is False.**
    The row keeps its CONFIGURED severity -- what a violation WOULD have
    scored -- rather than being coerced or dropped, because that is what
    the JSON consumer and the report's own renderer both read: a `--strict`
    consumer parsing the payload directly, and the text/markdown/HTML
    renderers, want to show what a disabled or unmeasurable check was
    CONFIGURED to catch, not a severity flattened to nothing. Every
    consumer must therefore gate on `applicable` first: the `--strict` exit
    rule, the report's info/warn/fail counts, and the renderers, which
    print `N/A` in the severity slot instead of a severity nothing
    measured. `rm_model.counts_as_failure` is the one sanctioned place
    `applicable` and `configured_severity` combine into a pass/fail
    verdict -- read that instead of re-deriving the combination at a new
    call site.

    A report SECTION that could not be measured carries the same claim as a
    flag of its own instead; see `AtsReport`.

    **The measurement fields, all nullable and all optional.**
    `observed`/`threshold` are the raw numbers a threshold-shaped check
    compared -- e.g. a measured margin in inches against `--min-margin-
    inches` -- so a JSON consumer reads the value directly instead of
    regex-parsing it back out of `message`'s prose, and `message` itself
    stops being the only place the number lives (never restate a derivable
    value: project standards). `unit` names what the two numbers are
    measured in (`"pt"`, `"in"`, `"column"`, `"%"`, or `None` for a bare
    count); `comparison` is the operator the check applied (`">="`, `"<="`,
    `"=="`), read together with `threshold` as "what passing requires."  A
    check with no natural magnitude -- a boolean presence/absence check like
    `layout_tables` or `no_embedded_headshot` -- leaves all four `None` and
    renders `--`; nothing requires a check to populate them.

    `page` is the one PAGE-attributable field, nullable because most checks
    are not page-scoped at all: it is populated for the trap checks that are
    already measured per page in `rm_traps` (`multi_column`,
    `contact_in_header_footer`, `image_only_page`), and -- since the
    margin-overhang task -- for a MEASURED margin VIOLATION (`narrow_margin_
    *` when `Typography.margin_source is MarginSource.MEASURED`), with the
    1-indexed page the row responsible for that edge's tightest extent sits
    on (`rm_margins.tightest_margins_with_attribution_in`, threaded through
    `Typography.margin_attribution`). It stays `None` for a clean pass
    (nothing was located), for a DECLARED margin violation (page-setup
    metadata carries no rendered geometry to attribute to), for a `Typography`
    built without running `measure_typography`'s own geometry pass (no
    attribution to read), and for every other check with no per-page
    geometry to attribute to -- body font size is still measured as the
    TIGHTEST value across the whole document (`rm_geometry.size_histogram`),
    not per page, so genuine page attribution for it would need that
    measurement restructured the same way margins' just was, which stays
    out of scope here.
    """

    check_id: str
    configured_severity: Severity
    message: str
    suggestion: str
    outcome: Outcome
    observed: float | None = None
    threshold: float | None = None
    unit: str | None = None
    comparison: str | None = None
    page: int | None = None
    basis_kind: BasisKind | None = None
    basis_note: str | None = None
    #: The `source_format` values this check can be measured on, from
    #: `data/rule_basis.json` via `rm_rule_basis.check_formats`, stamped by
    #: `rm_ats_stamps.stamped_with_applicability` -- a separate pass from the
    #: sibling one that stamps `basis_kind`, over the same list. Defaults
    #: to `()` for a hand-built finding that never went through the
    #: pipeline -- the same "no declaration to show" convention
    #: `basis_kind`'s `None` uses, rather than a guess that would put a
    #: fabricated roster in a JSON consumer's hands.
    applies_to: tuple[str, ...] = ()

    @property
    def applicable(self) -> bool:
        """True when this row carries a verdict -- a violation or a clean pass.

        Derived from `outcome` rather than stored beside it, so the two can
        never disagree. Kept as a name because it is what every consumer
        already asks for; `counts_as_failure` remains the one sanctioned
        place `applicable` and `configured_severity` combine into a verdict.
        """
        return self.outcome in (Outcome.VIOLATED, Outcome.CLEAN)


@dataclass(frozen=True, slots=True)
class Parsability:
    """The measured, denominator-backed parsability ratio and block recovery.

    `blocks_found` keys are expected-block names (contact, experience,
    education, skills).
    """

    #: `None` where the input's format supplies no independent denominator,
    #: which is every format but PDF. A PDF counts glyphs that decoded to
    #: usable text against the glyphs that were there; a flow format's
    #: extraction IS our knowledge of it, so the ratio could only ever be
    #: 1.0 or 0.0 -- a restatement of whether the file had words, wearing a
    #: measurement's clothes. `0.0` therefore keeps its own meaning:
    #: something was measurable and none of it came back.
    extractable_ratio: float | None
    blocks_found: dict[str, bool]


@dataclass(frozen=True, slots=True)
class HiddenText:
    """A run of text a parser reads and a reader is never shown, with how it was hidden.

    One run per technique set, quoted verbatim: the section that renders
    these exists to show WHAT was hidden, and since the family widened past
    white-on-white it also says HOW and WHERE. `techniques` names the
    check ids of the techniques the run exhibits (`rm_trap_catalog.
    HIDDEN_TEXT_CHECKS`, in that order -- a run can be white AND tiny), and
    `detail` is the rendered phrase for them ("fill (0.996, 0.996, 0.996)
    against a (1.0, 1.0, 1.0) background", "2.0pt", "outside the 612x792pt
    page at x=700.0..765.4, y=597.7..608.7"), built once here so every
    renderer quotes the same words.

    `fill_color` is the raw color-space component tuple read from the PDF
    graphics state rather than a normalized hex string, so the report can
    show exactly what the parser saw; `None` for a run the seam could not
    reduce to a color, which can still be tiny or off the page. `size_pt`
    is the smallest glyph size in the run, the magnitude the `microtext` row
    reports. `page` is 1-indexed, matching `AtsFinding.page`. `section` is
    None when the hidden text falls outside every recognized section span.
    """

    text: str
    fill_color: tuple[float, ...] | None
    section: str | None
    char_count: int
    page: int
    size_pt: float
    techniques: tuple[str, ...]
    detail: str
    bbox: tuple[float, float, float, float] | None = None


@dataclass(frozen=True, slots=True)
class MixedScriptToken:
    """One token whose letters span more than one Unicode script, Latin among them.

    `рython` with a Cyrillic er spells right to a reader and is a different
    code point to every keyword matcher (`rm_scripts.find_mixed_script_tokens`
    states the rules). `foreign` names the token's MINORITY-script letters as
    `U+XXXX NAME`, each once in first-appearance order, since those are the
    substituted ones whichever script the word was meant to be in; `token`
    is kept as written, and `line_number` is 1-based, on the normalized
    text, because a reader needs where.
    """

    token: str
    line_number: int
    foreign: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LinkFinding:
    """Whether a URL-shaped piece of text is a real, matching link.

    `target` is the link annotation's actual destination when `is_real_link`
    is True; it is None when the text merely looks like a URL and there is no
    destination to report.
    """

    visible_text: str
    target: str | None
    is_real_link: bool
    mismatch: bool


@dataclass(frozen=True, slots=True)
class MetadataField:
    """One named value the file carries outside any page, quoted verbatim.

    `value` is `None` when the field is present but would not decode -- an
    Info string in neither of a PDF's encodings. Reported as a field rather
    than dropped, for the same reason `HiddenText` quotes a white run: what
    a recipient's software reads is the finding, and "we could not read it"
    is a different claim from "it is not there".
    """

    source: MetadataSource
    name: str
    value: str | None


@dataclass(frozen=True, slots=True)
class DocumentResidue:
    """What a DOCX body keeps that no page shows: revisions, comments, hidden runs.

    `comment_count` is `None` when the package has no comments part and a
    count -- possibly zero -- when it has one. `hidden_runs` quotes each run
    carrying Word's Hidden font property (`w:vanish`), a different mechanism
    from the white-fill `HiddenText` check and measured on the other format.
    """

    tracked_insertions: int
    tracked_deletions: int
    comment_count: int | None
    hidden_runs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DocumentMetadata:
    """The METADATA AND RESIDUE section's quoted values, apart from its rows.

    The rows (`AtsReport.metadata_findings`) carry the verdicts; this
    carries what they quote, so a JSON consumer reads each value as a field
    rather than parsing it back out of a message. `fields` is `None` where
    the format has no metadata container to read (plain text) and `()` where
    it has one and it was empty -- the measured-clean/abstained distinction
    this project keeps everywhere. `residue` is `None` for every format but
    DOCX, the only one that records revisions as markup.
    """

    fields: tuple[MetadataField, ...] | None
    residue: DocumentResidue | None


@dataclass(frozen=True, slots=True)
class OverlayMarker:
    """One normalized per-page trap marker for radiographic plate overlays."""

    check_id: str
    label: str
    severity: str
    x_pct: float
    y_pct: float


@dataclass(frozen=True, slots=True)
class PageOverlay:
    """Per-page geometry and trap coordinates for X-Ray visual overlays."""

    page_width_in: float
    page_height_in: float
    margins_in: dict[str, float]
    min_margin_in: float
    column_split_x_pct: float | None = None
    trap_markers: tuple[OverlayMarker, ...] = ()
    narrow_edges: tuple[str, ...] = ()
    sparse_fill_pct: float | None = None
    page: int = 1


@dataclass(frozen=True, slots=True)
class AtsReport:
    """The full output of the `ats` command.

    **The section half of the project's one "not applicable" convention.**
    `AtsFinding.applicable` (see its docstring) carries the claim for a
    FINDING; a whole report SECTION that could not be measured carries it
    as a flag of its own -- `hidden_text_applicable`, `links_applicable`,
    and `Typography.applicable` one object down. The split is by payload
    shape, not by accident: a section renders a list of measurements and
    needs a "did not run" state for the list, which no single finding row
    can express.

    Both default `True` so every construction site that measured something
    stays unchanged. Each marks a check whose only real evidence is PDF
    annotation/character geometry: DOCX and plain-text inputs pass
    `find_hidden_text` and `check_links` no pages at all. Without the flag,
    hidden text's `()` was byte-identical in the rendered report to a
    genuinely hidden-text-free PDF ("none found"), and every link recovered
    from DOCX text rendered as `[text-only]` -- a POSITIVE claim that the
    link is dead, which is the single actionable thing that check exists to
    say and which nothing on those paths measured.
    """

    findings: tuple[AtsFinding, ...]
    parsability: Parsability
    typography: Typography
    extracted_text: str
    hidden_text: tuple[HiddenText, ...]
    links: tuple[LinkFinding, ...]
    #: The input's `RawParse.source_format`. Required, with no default: the
    #: report already claims "not applicable for this format" in four
    #: places while carrying no record of which format that was, and a
    #: default here would let a construction site mislabel one silently.
    #: `rm_report_ats_groups` reads it with `applies_to` to partition the
    #: CHECKS table. Declared above the defaulted fields because a dataclass
    #: admits no required field after one carrying a default.
    source_format: str
    hidden_text_applicable: bool = True
    links_applicable: bool = True
    #: The METADATA AND RESIDUE section's rows, held in their own field so
    #: section rendering can present metadata/residue separately from parsing
    #: checks, while `all_findings()` and `verdict_counts()` unify them with
    #: `findings` for the summary tally and diffing. They are `AtsFinding`s
    #: all the same, stamped by the same three post-passes, so a JSON consumer
    #: reads them with the code it already has. Defaults to `()` so a
    #: hand-built report renders the section as empty rather than fabricating
    #: rows.
    metadata_findings: tuple[AtsFinding, ...] = ()
    #: What those rows quote. Defaults to "nothing measured" (both `None`),
    #: the same "no declaration to show" convention `applies_to`'s `()` uses.
    document_metadata: DocumentMetadata = DocumentMetadata(None, None)
    #: What the tool RECOGNIZED, as data rather than as verdicts
    #: (`rm_structured`): the sections it named, the roles it read, the
    #: contact values it found. Rendered by the JSON format alone, since a
    #: human reading the report wants the verdicts and this would restate
    #: what the CHECKS table already implies. No abstention state and none
    #: needed: every input format has a text layer, so this always ran.
    #: Defaults to an empty parse so a hand-built report carries the field
    #: without fabricating recognition.
    structured_parse: StructuredParse = StructuredParse(
        StructuredBasics((), (), ()), (), ()
    )
    #: Secondary PDF text extraction (`pypdf`), `"\n\n".join(pages)` when
    #: dual-engine extraction succeeded on a PDF, else `None` (including when
    #: `pypdf` fails or for non-PDF formats).
    secondary_extracted_text: str | None = None
    #: Page 1 geometry and normalized trap markers for PDF radiographic overlays;
    #: `None` for non-PDF formats or empty PDFs. Kept populated as
    #: `page_overlays[0]` when non-empty for backward compatibility.
    page1_overlay: PageOverlay | None = None
    #: Per-page geometry and normalized trap markers indexed 1:1 with PDF pages
    #: (`None` for a page whose dimensions could not be normalized); `()` for
    #: non-PDF formats or empty PDFs.
    page_overlays: tuple[PageOverlay | None, ...] = ()

    def all_findings(self) -> tuple[AtsFinding, ...]:
        """Return all checks unified across parsing and metadata/residue."""
        return self.findings + self.metadata_findings

    def verdict_counts(self) -> dict[str, int]:
        """Count `fail`, `warn`, `info`, `pass`, and `na` across all checks."""
        unified = self.all_findings()
        violated = [
            f.configured_severity for f in unified if f.outcome is Outcome.VIOLATED
        ]
        return {
            "fail": sum(1 for s in violated if s == Severity.FAIL),
            "warn": sum(1 for s in violated if s == Severity.WARN),
            "info": sum(1 for s in violated if s == Severity.INFO),
            "pass": sum(1 for f in unified if f.outcome is Outcome.CLEAN),
            "na": sum(1 for f in unified if not f.applicable),
        }
