"""Parse output: what `rm_ingest` hands every later stage.

Split out of `rm_model.py`; see that module's docstring for the split's full
rationale and for the design contract (frozen+slots semantics, the
mutable-dict-field exception, `Literal`-vs-`StrEnum`) shared by every
`rm_model_*` submodule, stated once there rather than repeated here.

This group has no dependency on any sibling `rm_model_*` module -- it is one
of the split's leaves. `LayoutSignals`, `Typography` and `SectionSpan` are
read by `RawParse` below (within this file); one group over,
`rm_model_ats.AtsReport` also reads `Typography` from here, since font/page
geometry is parse output rather than an ATS-specific measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .rm_model_enums import Emphasis, MarginSource, SpanOrigin


@dataclass(frozen=True, slots=True)
class ExtractionPermissions:
    """What a PDF's security settings permit a parser to do with its text.

    Decoded from the `/P` permission integer of the document's `/Encrypt`
    dictionary, and only meaningful as a set: the two bits exist only when
    the file is encrypted, which is why they ride together rather than as
    three independent fields on `LayoutSignals`. `extract` is bit 5 (value
    16), "copy or otherwise extract text and graphics" -- the bit a
    permission-honoring parser reads before it extracts anything.
    `accessibility_extract` is bit 10 (value 512), the accessibility
    variant, carried so a finding can NAME what is cleared; PDF 2.0
    deprecates it and no parser this project knows of gates on it.

    An unencrypted file carries this too, with both bits set: "we looked,
    and nothing is restricted" is a measurement, and it must not collapse
    into the `None` that means "this format has no such flag".
    """

    is_encrypted: bool
    extract: bool
    accessibility_extract: bool


@dataclass(frozen=True, slots=True)
class LayoutSignals:
    """Structural signals a parser would trip over."""

    has_tables: bool
    est_columns: int
    #: `None` where the input's format cannot answer -- plain text has no
    #: header/footer concept, and a PDF's answer is measured from page
    #: geometry downstream rather than taken from here. Only a DOCX fills
    #: this in, because only a DOCX both HAS header parts and records them
    #: without being laid out.
    contact_in_header_footer: bool | None
    is_image_only: bool
    #: How many raster images the document embeds, or `None` where the
    #: format cannot answer -- the same "cannot answer" that
    #: `contact_in_header_footer` above spells, and never a stand-in for
    #: zero. Plain text is the `None` case: it has no images and no way to
    #: have any, which is a different claim from "it was checked and had
    #: none", and collapsing the two is what lets a check report a pass it
    #: never measured.
    #:
    #: Counts ANY embedded image. Nothing here distinguishes a photograph
    #: from a logo, an icon, or a horizontal rule drawn as a raster,
    #: because `rm_seams` reports a per-page count and carries no bounding
    #: boxes; separating them needs geometry this field does not have. A
    #: consumer must therefore phrase its finding as "an image", never as
    #: "a headshot" -- see `rm_practices._check_no_embedded_headshot`,
    #: which is where that distinction is stated to a reader.
    embedded_image_count: int | None
    #: One word count per floating text box the document anchors, in anchor
    #: order, or `None` where the format cannot answer -- a PDF stores no
    #: text-box objects and plain text cannot carry one -- on the same
    #: "cannot answer is not zero" terms as `embedded_image_count` above. An
    #: empty tuple is a DOCX that was checked and anchors none. The words
    #: themselves are already in `RawParse.text`, read at each box's anchor
    #: (`rm_seams_docx._body_paragraphs`); this carries only what the
    #: `text_boxes` trap needs to say how much sits outside the flow.
    text_box_word_counts: tuple[int, ...] | None
    #: `None` where the format has no permission flag at all -- a DOCX, plain
    #: text -- the same "cannot answer" `contact_in_header_footer` spells,
    #: and never a stand-in for "unrestricted". Every PDF that ingests
    #: carries a value: a file that needs a password never reaches here
    #: (`rm_ingest` refuses it), so the record is always the one read from
    #: an OPENED document, whether or not it was encrypted.
    extraction: ExtractionPermissions | None
    extractable_chars: int
    total_content_chars: int


@dataclass(frozen=True, slots=True)
class Typography:
    """Font and page geometry.

    `applicable` is load-bearing: False for plain-text inputs, so the renderer
    prints "not applicable for this format" rather than a silent pass. A check
    that quietly passes when it did not run is worse than no check.

    `margin_source` names WHERE `margins_in` came from: `MarginSource.MEASURED`
    (rendered text extents, the PDF path) or `MarginSource.DECLARED` (section-
    property metadata, the DOCX path) -- see `MarginSource`'s own docstring for
    why a reader needs to know which. `None` means there are no margins at all
    (the plain-text path, where `margins_in` stays empty), never "unknown":
    `__post_init__` below REFUSES construction of the state where `margins_in`
    is populated and this is left `None`, so that pairing is not merely a
    convention any construction site could quietly violate.

    `margin_attribution` names WHICH page and row produced each `margins_in`
    entry -- `(page, row_text, tied_rows)`, 1-indexed page, RAW reconstructed
    row text (already sliced to one column; see `rm_margins.MarginAttribution`'s
    own docstring for why), and a COUNT of how many rows across the document
    reach that exact same tightest value -- so a MEASURED violation can say
    where to look, not only how narrow (margin-overhang task; `rm_geometry.
    tightest_margins_with_attribution_in`). `tied_rows > 1` is a MASS TIE
    (flush-left/flush-top body text, typically), where the named row is only
    the first of several and is not itself "the" culprit -- a reader of this
    field alone must not assume uniqueness; `rm_typography_catalog.
    margin_row_note` is where that distinction becomes prose. Populated only
    alongside a MEASURED `margins_in` (a DECLARED margin has no rendered
    extent to attribute to, and `measure_typography` never fills it for that
    path); empty for every other `Typography`, including one built directly
    rather than through `measure_typography` -- unlike `margin_source`,
    nothing here refuses that state, since a caller with no geometry to
    attribute is a legitimate, not a defective, construction.
    """

    applicable: bool
    min_body_pt: float | None
    body_pt_histogram: dict[str, int] = field(default_factory=dict)
    margins_in: dict[str, float] = field(default_factory=dict)
    margin_source: MarginSource | None = None
    margin_attribution: dict[str, tuple[int, str, int]] = field(default_factory=dict)
    page_size_in: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        """Refuse a `margins_in` with no `margin_source` to say where it came from.

        The one `__post_init__` in this project's data model, and it earns
        the exception the other frozen dataclasses here do not need: the
        failure mode of skipping it is not a crash or a `KeyError`, it is a
        REPORT asserting a measurement that never happened. A frozen,
        `slots=True` dataclass still runs `__post_init__` after its fields
        are set (this method only validates and never assigns, so it needs
        none of `frozen`'s `object.__setattr__` workaround). Without this
        guard, `_typography_rows` (`rm_report_ats.py`) prints an unlabeled
        margin -- neither "(measured)" nor "(declared)" -- which reads as a
        clean, provenance-free fact rather than as the missing information
        it actually is, and `rm_ats.margin_findings` silently falls back to
        the MEASURED wording for a margin nothing measured.
        """
        if self.margins_in and self.margin_source is None:
            raise ValueError(
                "Typography.margin_source must be MEASURED or DECLARED "
                "whenever margins_in is non-empty -- None means there are "
                "no margins to report, not an unlabeled measurement."
            )


@dataclass(frozen=True, slots=True)
class SectionSpan:
    """One recognized section heading and the line range it covers.

    `start`/`end` are LINE INDICES into the `lines` sequence passed to
    `rm_sections.recognize` -- NOT character offsets into `RawParse.text`.
    `start` is the index of the heading line itself; `end` is EXCLUSIVE (one
    past the section's last line), so spans are contiguous and
    non-overlapping (`earlier.end <= later.start` always holds, proven for
    arbitrary input by the property test `test_fuzz_recognize` in
    `tests/test_sections_fuzz.py`). A later stage that needs a section's text
    must slice its OWN `lines` sequence (`lines[span.start : span.end]`),
    never `RawParse.text` directly -- these indices carry no
    character-offset mapping into that string.

    `canonical` answers WHAT this section is; `origin` answers HOW it was
    found. Read `origin` -- never an empty `canonical` -- to ask whether the
    document actually named this section: the empty string once carried both
    questions and could not tell them apart. See `SpanOrigin`.
    """

    name: str
    canonical: str
    start: int
    end: int
    #: How this span was recognized. Defaults to `ALIAS`, which the guard
    #: below then requires a canonical name for -- so a span built by hand
    #: with no name must say `EMPHASIS` out loud rather than inherit a
    #: default that would misdescribe it.
    origin: SpanOrigin = SpanOrigin.ALIAS

    def __post_init__(self) -> None:
        """Reject a span whose `origin` contradicts its `canonical` name.

        The two fields describe one event from two sides: an alias match is
        exactly what produces a canonical name, and typography alone is
        exactly what leaves none. Letting them disagree would restore the
        ambiguity `origin` exists to remove, and silently -- every consumer
        reads one field or the other and would simply believe it. Guarded the
        way `Typography.margin_source` guards its own paired fact.
        """
        if (self.origin is SpanOrigin.ALIAS) != bool(self.canonical):
            raise ValueError(
                "SectionSpan.origin must be ALIAS exactly when canonical names "
                "a section: an alias match is what produces the name, and "
                "typography alone is what leaves none. "
                f"Got origin={self.origin!r} with canonical={self.canonical!r}."
            )


@dataclass(frozen=True, slots=True)
class RawParse:
    """Everything extracted from a document before any analysis stage runs."""

    text: str
    source_format: str
    page_count: int
    layout: LayoutSignals
    typography: Typography
    sections: tuple[SectionSpan, ...]
    #: One `Emphasis` per line of `text.splitlines()` -- a parallel array, the
    #: same contract `rm_normalize.identify_bullets`' result carries. Defaulted
    #: to empty so a caller constructing a `RawParse` by hand (every fixture in
    #: the suite) need not supply one; an empty array means "no structural
    #: signal offered", which consumers must treat as UNKNOWN rather than BODY.
    line_emphasis: tuple[Emphasis, ...] = ()
    #: Whether each line is set in italics, parallel to `line_emphasis`.
    #: `None` where the format cannot say (plain text carries no typography),
    #: which must never be read as `False` -- the same rule `Emphasis.UNKNOWN`
    #: states for its own axis.
    #:
    #: A SECOND axis rather than another `Emphasis` member, because the two
    #: are independent: a line can be italic at body size, which is exactly
    #: the case that exposed the need for it. `Emphasis` measures size
    #: against the document's modal body and saw `body` for every line of a
    #: résumé whose sub-headings were italic at body size.
    line_italic: tuple[bool | None, ...] = ()
    #: Each line's LEFT EDGE in PDF points, parallel to the two axes above.
    #: An EMPTY tuple where the format declares no coordinates at all -- a
    #: DOCX and plain text both, which must read as "no signal offered"
    #: rather than as zero.
    #:
    #: **Abstention here is WHOLESALE, never per line**, which is why the
    #: element type is a plain `float` while the two axes above admit `None`.
    #: Those two have a token for "this line could not be read" --
    #: `Emphasis.UNKNOWN`, and `line_italic`'s own `None` -- and a measured
    #: edge has none. It needs none: a format that measures coordinates at
    #: all measures every line, because `rm_pdf_lines` builds each one from a
    #: row that holds at least one glyph and therefore always has an `x0` to
    #: take a minimum of. `tests/test_reconstructed_line_fields.py` pins that
    #: precondition, which is what this type rests on.
    #:
    #: A MEASUREMENT, deliberately, not the judgment derived from it.
    #: "Indented" is meaningless for one line in isolation; it is a fact about
    #: a line's position relative to the rest of the page, which is
    #: `rm_indent.list_indent_flags`' question. Storing the raw edge keeps the
    #: two claims separable, the same discipline `SpanOrigin` draws between
    #: how a span was found and what it is named.
    line_left_edge: tuple[float, ...] = ()
    #: Each line's LEADING gutter-separated block of text, parallel to the
    #: three axes above. `None` per line that holds only one block, and an
    #: EMPTY tuple where the format declares no coordinates at all -- DOCX and
    #: plain text both, exactly as `line_left_edge` abstains for them.
    #:
    #: **This is what a heading in a left GUTTER leaves behind.** Reading
    #: order is rebuilt from vertical position alone, so a heading drawn
    #: beside its first body row merges into one line and stops being a line
    #: of its own; the horizontal gap is the only record that two separate
    #: runs of text were ever there. Extraction keeps `LTChar` leaves only and
    #: drops pdfminer's synthesized `LTAnno` whitespace; `rm_geometry.
    #: row_text` reads a wide gap as a word space, so the merged line carries
    #: one -- but a space cannot tell a heading from a sentence's first word,
    #: and nothing downstream of normalization can recover WHICH gap was the
    #: gutter from the string.
    #:
    #: A MEASUREMENT, not the judgment: whether the block NAMES a section is
    #: `rm_sections.recognize`'s question, and it answers it against the same
    #: alias table it uses for a standalone heading line.
    line_lead_text: tuple[str | None, ...] = ()
    #: On-disk file size in bytes when ingested from a file path, else `None`.
    file_size_bytes: int | None = None
    #: Base filename (e.g. `Jane_Doe_Resume.pdf`) when ingested from a path, else `None`.
    file_name: str | None = None
