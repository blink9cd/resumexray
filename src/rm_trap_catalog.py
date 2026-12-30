"""Every trap's wording, severity and provenance, held as data away from the logic.

Kept separate from `rm_traps` so the detection code reads as the list of
CONDITIONS it is rather than a wall of copy, and so every row's wording sits
in one reviewable place. The catalogs are keyed by the SAME check id and are
meant to be read together: `TRAPS` is what a violation says and `PASS_MESSAGES`
what a clean run says, both here; what a check says when it could NOT
measure -- a format that cannot answer, a page with no text, a second engine
that could not open the file -- lives beside them in `rm_trap_abstentions`.
A check id missing from any of them is a row that would render blank.

**Severity is NOT here.** It lives in `data/traps.json` and reaches
`detect_traps` as an argument, the way `data/best_practices.json`'s severities
reach `evaluate_practices`. Traps were previously the one check family whose
severity no configuration could touch, which was not cosmetic: severity is the
axis `--strict` reads (`rm_model.counts_as_failure` is `outcome is
Outcome.VIOLATED and configured_severity != Severity.INFO`), so a trap's
contribution to the exit code was unconfigurable while a practice's was not.
`parse_severities` below is the pure step that turns that file's `"checks"`
mapping into the argument; reading the file is a caller's job, since this
module stays importable by a build that ships no filesystem.

Names are public here, unlike the private aliases they carried while they
lived beside their only reader: a module whose whole purpose is to be
imported should not export underscore names.
"""

from __future__ import annotations

from collections.abc import Mapping

from .rm_model import Severity
from .rm_model_enums import BasisKind

#: Every trap's message and suggestion, keyed by check id -- its WORDING, and
#: since the severity migration nothing else. Held as data so `detect_traps`
#: reads as the list of CONDITIONS it is, rather than a wall of copy, and so
#: every row's wording sits in one reviewable place. A message may carry `{}`
#: fields, filled by `_trap`; none carries a literal brace, which is what
#: makes that `format` call safe.
#:
#: This mapping is also the authority on WHICH traps exist: `parse_severities`
#: refuses a `data/traps.json` whose key set disagrees with it, and the test
#: suites derive their expected check-id sets from it.
#: The hidden-text family's check ids, in the order the family reports
#: them. Constants rather than literals, and the one place the ids are
#: spelled, because two modules must agree on them exactly: `rm_ats.
#: find_hidden_text` stamps each quoted run with the technique that hid it,
#: and `rm_trap_hidden` counts those stamps into the rows below -- a literal
#: mistyped on either side would quietly count nothing.
BACKGROUND_FILL_TEXT = "background_fill_text"
MICROTEXT = "microtext"
OFF_PAGE_TEXT = "off_page_text"
HIDDEN_TEXT_CHECKS = (BACKGROUND_FILL_TEXT, MICROTEXT, OFF_PAGE_TEXT)

TRAPS: dict[str, tuple[str, str]] = {
    "multi_column": (
        "Text is laid out in more than one column.",
        "Use a single-column layout: a parser reading left to right interleaves "
        "the two columns of a page into nonsense.",
    ),
    "contact_in_header_footer": (
        "Contact details sit in the page header or footer band.",
        "Move contact details into the body of the first page; many parsers "
        "discard header and footer content before reading.",
    ),
    "layout_tables": (
        "Content is laid out inside a table.",
        "Replace layout tables with ordinary paragraphs; cell order is not "
        "reading order once the table is flattened.",
    ),
    # Worded as a claim about the FLOW, not about any one parser: the words
    # are outside it, and that is the one thing every parser shares. A
    # paragraph walk never reaches a box; a whole-tree walk reaches it at
    # the anchor, which is not where the box is drawn. Which failure a given
    # parser produces is not claimed. The fields are the count, its noun,
    # the word count and its noun, pre-pluralized by `rm_trap_docx.text_box_trap`.
    "text_boxes": (
        "Content sits in {} {} holding {} {}, outside the body flow: a parser "
        "walking paragraphs never reaches it, and one that does reads it at "
        "the box's anchor, not where the box is drawn.",
        "Move the words into ordinary paragraphs: a text box is drawn over "
        "the page rather than placed in it, so a sidebar, contact block or "
        "skills list kept in one is the content most likely to be dropped "
        "or to land in the wrong place.",
    ),
    # Worded without "page" in the claim itself: the id keeps that name
    # because a PDF's answer IS per-page, but a DOCX has no pages and reaches
    # the same trap through its inline-shape count. One wording that is true
    # of both beats a second row saying the same thing about a DOCX.
    "image_only_page": (
        "Image content was found with no extractable text alongside it.",
        "Export a text-bearing document rather than a scan or a screenshot; "
        "there is nothing there for a parser to read.",
    ),
    # Its remedy is the ENCODING map, not outlining: this suggestion used to
    # say "as text rather than outlines", which named the one condition no
    # check detected at the time -- an outlined page has no glyphs at all,
    # so this trap abstains on it. `outlined_text_page` below owns that
    # remedy now, and each row names its own.
    "broken_font_encoding": (
        "Only {} of {} glyphs decode to usable text.",
        "Re-export with a font that carries a usable ToUnicode map, or from a "
        "different generator: the page looks right and reads as garbage.",
    ),
    # Worded as what the page APPEARS to be and what a parser reads, because
    # the file records no intent: it holds path objects where glyphs would
    # be, and the count is the only evidence. The `{}` is that count.
    "outlined_text_page": (
        "Text appears drawn as vector outlines: {} path objects and no "
        "character on the page, so a parser reads a blank page.",
        "Re-export with the text kept as text: turn off the exporter's "
        '"create outlines", "convert text to curves" or "flatten" '
        "option, or export from the original document rather than a "
        "print-ready file. The page looks right and reads as nothing.",
    ),
    # The `{}` names WHICH permission bits are cleared, because reportlab
    # and most exporters clear only bit 5 and leave the accessibility bit
    # set, and a message implying every extraction path is closed would
    # overstate a file that a screen reader can still read. Worded as what
    # the file's settings DO, not what the author meant: an exporter's "no
    # copying" checkbox is the usual cause, and the remedy is the same.
    "forbidden_extraction": (
        "The file is encrypted and its permissions clear {}, so a parser "
        "that honors the flag extracts nothing.",
        "Re-export without security settings: turn off the exporter's "
        'password, permissions or "no copying" option, or print to a fresh '
        "PDF from the original document. The file opens and reads perfectly "
        "here; it is blank to a parser that refuses to extract what the "
        "permission forbids.",
    ),
    # Worded as the mechanical observation -- no DECLARED reading order --
    # while the row is graded `convention` by its verdict; the basis note
    # records why the roster's own rules make that the honest split. The
    # `{}` names which half of a tagged PDF is missing.
    "structure_tags": (
        "The PDF carries no structure tree ({}), so it records no reading "
        "order: a screen reader, and any parser that honors tags, must infer "
        "one from glyph positions.",
        "Export a tagged PDF: turn on the exporter's \"document structure tags "
        "for accessibility\" option (Word, LibreOffice, Typst and Chrome's "
        "print-to-PDF write them; reportlab, TeX engines and the common online "
        "resume builders do not). A tagged file declares the order a screen "
        "reader follows.",
    ),
    # The three hidden-text rows share one shape: a count of RUNS, because
    # a run is what the HIDDEN TEXT section quotes, and the row exists to
    # give that quoted section a status and a severity. Each message points
    # at the section rather than restating the runs -- the table cannot
    # carry a quotation, and one copy of the text is one place to read it.
    BACKGROUND_FILL_TEXT: (
        "{} run(s) of text are filled to match the page background, quoted "
        "under HIDDEN TEXT: a reader cannot see them and a parser reads them.",
        "Remove the concealed text: a machine reads it as part of the resume, "
        "and employer-side screening treats hidden keywords as an injection.",
    ),
    # Its magnitude is the SIZE, not the run count, so the table reads
    # "2.0 pt against >= 4.0 pt" the way `small_body_font` reads; the count
    # is in the message. Worded for both causes at once -- a planted
    # keyword line and a footnote set too small -- because the file records
    # only the size, and at that size neither is readable.
    MICROTEXT: (
        "{} run(s) of text are set below {:.1f}pt, the smallest at {:.1f}pt, "
        "quoted under HIDDEN TEXT: unreadable at that size, and read in "
        "full by a parser.",
        "Set the text at a readable size or remove it: a footnote nobody can "
        "read is still read by a machine, and screening that looks for "
        "hidden keywords cannot tell it from one.",
    ),
    OFF_PAGE_TEXT: (
        "{} run(s) of text sit wholly outside the page box, quoted under "
        "HIDDEN TEXT: no viewer draws them and a parser reads them.",
        "Move the text onto the page or remove it: a viewer clips at the "
        "page edge and a parser does not, so a machine reads what no reader "
        "is shown.",
    ),
    # Fires only where a heading bounds NO section, which is what keeps this
    # WARN unconditionally true; `data/rule_basis.json` carries the why.
    # Worded about a TRAILING page, never about density in general:
    # a deliberately short resume with generous whitespace is a choice, and a
    # check that could not tell the two apart would be advising against the good one.
    "sparse_trailing_page": (
        "The last page carries almost no content.",
        "Fit this content onto the previous page, or give the last page "
        "enough to justify itself: a trailing page holding a few lines "
        "reads as a layout accident rather than a section.",
    ),
    # Worded as a DIVERGENCE between two readings of the same page, never as
    # "the order is wrong": the tool has no oracle for the right order, only
    # the fact that two parsers disagree about it. That disagreement is the
    # finding, and it is a claim we can actually support.
    "divergent_reading_order": (
        "Read without layout analysis, this page comes out in a different "
        "order: only {:.1f}% of the text matches.",
        "Lay the page out in a single linear flow: the text is positioned so "
        "that recovering the intended order takes analysis a simpler parser "
        "does not do, and such a parser reads it interleaved.",
    ),
    # Worded as a DISAGREEMENT between two independent readers, never as
    # "one engine misread it": the tool has no oracle for the right words,
    # only the fact that two parsers produced different ones from the same
    # page -- and a third would too. `{0}` is the share of words both read;
    # `{1}` is the words each read alone, carried by the SUGGESTION because
    # a measured violation renders its suggestion beneath the row
    # (`rm_report_ats_checks._detail`) and the words are the one thing the
    # row's numbers cannot show. `rm_trap_engines.quote_differences` builds
    # them and names each side for WHICH reading it is, never for which is
    # right.
    "divergent_engines": (
        "Two independent PDF text extractors read different words from this "
        "page: only {0:.1f}% of the words match.",
        "Where they differ -- {1}. A parser you have never seen will split "
        "or fuse those words its own way, so re-set them plainly: a drawn "
        "space between every word, no enlarged initial or icon glyph inside "
        "a heading, one column. Neither reading is the right one; the "
        "disagreement is the finding.",
    ),
    "unrecognized_headings": (
        "Heading(s) bound no section, so their content reads as part of the "
        "section above: {}",
        "Rename these to a conventional equivalent, or set them larger or "
        "bolder than the body text; as written, nothing marks a section start.",
    ),
    # The `{}` is the quoted list, each token with the code points that do
    # not belong and its line, pre-joined by `rm_traps` the way the headings
    # above are: the table cannot carry a list, and a homoglyph is precisely
    # the defect a reader cannot see without the code point named.
    "mixed_script_tokens": (
        "{} token(s) mix Latin with another script, so they spell right and "
        "match no keyword: {}",
        "Retype each token in one script -- the letters named are the ones "
        "that do not belong, usually pasted in from a web page. A keyword "
        "matcher compares code points, and a Cyrillic letter is not the "
        "Latin one it resembles.",
    ),
    "form_field_text": (
        "{} form field(s) carry text outside the page content stream ({}): "
        "many parsers skip interactive form widgets and drop their values.",
        "Flatten or re-export the PDF with form fields converted to ordinary "
        "page text so every parser reads their values.",
    ),
    "page_orientation": (
        "{} page(s) are rotated or laid out in landscape orientation ({}).",
        "Export all pages upright in portrait orientation: rotated or "
        "landscape pages can scramble line grouping and column order in text "
        "extractors.",
    ),
    "smartart_or_footnotes": (
        "Content sits outside the main body in {}: parsers that walk body "
        "paragraphs routinely drop SmartArt diagrams, footnotes, and endnotes.",
        "Move SmartArt diagram text, footnotes, and endnotes into ordinary "
        "body paragraphs so every parser reads them in order.",
    ),
    "invisible_chars": (
        "{} invisible or mojibake artifact(s) found in text ({}): hidden "
        "control characters break keyword matching and mojibake indicates "
        "corrupted encoding.",
        "Remove zero-width characters and fix encoding artifacts by retyping "
        "or pasting through a plain-text editor.",
    ),
}


#: What each trap says on a genuine clean pass: a trap that RAN and found
#: nothing must say so as a row of its own, never by being absent
#: Every measured trap gets an entry;
#: `unrecognized_headings` too, since it is always computed from text,
#: never `applicable=False`. Its message speaks of BOUNDING, not naming: a
#: heading matching no alias but bounding its own section passes here, and
#: nothing else reports it. `standard_section_names` used to, and was wrong
#: to -- a span typography bounded makes no claim about its own wording, so
#: it is not evidence about naming. Reading only the spans that DID claim a
#: name then left that check unable to fail, and it was retired; "nothing
#: else reports it" is now unqualified. See `rm_model_enums.SpanOrigin`.
#: The two ways `forbidden_extraction` can pass, and the two ways it can
#: fail, as the phrases its cataloged sentences take. Kept here, beside
#: the sentences they complete, so every string a row can render lives in
#: one module; `rm_traps._extraction_trap` picks which applies.
PERMITTED_UNENCRYPTED = "the file is not encrypted"
PERMITTED_ENCRYPTED = "the file is encrypted, but its permissions permit it"
CLEARED_COPY_ONLY = (
    'the "copy or extract text" permission (extraction for accessibility is '
    "still permitted)"
)
CLEARED_COPY_AND_ACCESSIBILITY = (
    'both the "copy or extract text" and the "extract for accessibility" permissions'
)
#: The two ways `structure_tags` can fail, on the same terms: the phrase
#: naming which half of a tagged PDF the catalog lacks.
TAGS_NONE = "no /MarkInfo and no /StructTreeRoot"
TAGS_MARKED_WITHOUT_TREE = "/MarkInfo declares it marked, but no /StructTreeRoot exists"

PASS_MESSAGES: dict[str, str] = {
    "multi_column": "Text uses a single column.",
    "contact_in_header_footer": "Contact details are not in the header or footer band.",
    "layout_tables": "No layout tables were detected.",
    "text_boxes": "No text box was found.",
    "image_only_page": "No image-only page was found.",
    "outlined_text_page": "No page carries vector outlines in place of text.",
    "broken_font_encoding": "Every glyph decodes to usable text.",
    # The one pass message with a `{}`: "not encrypted" and "encrypted, but
    # permitted" are both passes and different facts, and a reader deciding
    # whether to re-export deserves to know which they have. The trap fills
    # it with one of the two `PERMITTED_*` phrasings below.
    "forbidden_extraction": "Text extraction is permitted: {}.",
    "structure_tags": (
        "The PDF is tagged: a /StructTreeRoot records its reading order."
    ),
    BACKGROUND_FILL_TEXT: "No run of text is filled to match the page background.",
    MICROTEXT: "No run of text is set below {:.1f}pt.",
    OFF_PAGE_TEXT: "No run of text sits outside the page box.",
    "sparse_trailing_page": "The last page carries enough content to justify itself.",
    "divergent_reading_order": "Text reads in the same order with or without layout analysis.",
    # Agreement is reported with its ratio, never as proof: two engines read
    # nothing from an outlined page and agree perfectly about it, and the
    # rows that measure THAT are `outlined_text_page` and `image_only_page`.
    # `{0}` is the ratio; `{1}` is empty at 100% and otherwise names the
    # words the engines split on, so a JSON consumer reading a 96% pass can
    # see which four words that was -- the human table shows nothing beneath
    # a pass, and the row's own OBSERVED column carries the number.
    "divergent_engines": (
        "Two independent PDF text extractors agree on {0:.1f}% of the words{1}."
    ),
    "unrecognized_headings": "Every detected heading bounds its own section.",
    "mixed_script_tokens": "Every token is written in one script.",
    "form_field_text": "No interactive form-field text was found.",
    "page_orientation": "All pages are upright portrait.",
    "smartart_or_footnotes": "No SmartArt diagram, footnote, or endnote text was found.",
    "invisible_chars": "No invisible characters or mojibake artifacts were found.",
}


def parse_severities(
    checks: Mapping[str, Mapping[str, object]],
) -> dict[str, Severity]:
    """Turn `data/traps.json`'s `"checks"` mapping into one severity per trap.

    Pure, and takes the already-parsed mapping rather than a path, so this
    module stays importable by a build that ships no filesystem (e.g., browser
    WebAssembly runtimes) and so the validation below is testable without a
    fixture file.

    **Both directions of disagreement are refused, and only one of them would
    otherwise be noticed.** A cataloged trap missing from the file raises at
    lookup time anyway, so refusing it here only improves the message. An
    EXTRA row is the one that matters: a consumer looking up just the ids it
    knows ignores it silently, so a typo'd check id would sit in the shipped
    config scoring nothing, looking configured. Neither has an honest default
    -- inventing one would quietly change what `--strict` fails on, which is
    the exact axis this file exists to make explicit.

    Raises:
        ValueError: the key set disagrees with `TRAPS`, a row carries no
            `severity`, or a severity is not one this tool defines.
    """
    missing = sorted(set(TRAPS) - set(checks))
    unknown = sorted(set(checks) - set(TRAPS))
    if missing or unknown:
        raise ValueError(
            "data/traps.json must name exactly the cataloged traps; "
            f"missing: {missing}, unknown: {unknown}"
        )
    severities: dict[str, Severity] = {}
    for check_id, row in checks.items():
        raw = row.get("severity")
        if not isinstance(raw, str):
            raise ValueError(
                f"trap {check_id!r} has no string 'severity' in data/traps.json"
            )
        try:
            severities[check_id] = Severity(raw)
        except ValueError as exc:  # re-raised with the offending id named
            raise ValueError(f"trap {check_id!r} has unknown severity {raw!r}") from exc
    return severities


def parse_enabled(
    checks: Mapping[str, Mapping[str, object]],
    kinds: Mapping[str, BasisKind],
) -> dict[str, bool]:
    """Turn `data/traps.json`'s rows into one on/off answer per trap.

    Pure, and takes both already-parsed mappings rather than paths, for the
    same reason `parse_severities` does: this module stays importable by a
    build that ships no filesystem, and the rules below stay testable without
    a fixture file.

    **A trap may be switched off only where `kinds` grades it
    `BasisKind.CONVENTION`.** A convention is a claim a user may legitimately
    reject -- `sparse_trailing_page` is "widely-repeated layout guidance with
    no authoritative source", and its own basis note says to treat it as a
    prompt rather than a defect. Every other grading is a claim about the
    file or about evidence: switching off `broken_font_encoding` does not
    make the glyphs decode, it just stops saying so, which is hiding a defect
    rather than configuring a tool.

    The check id, not the FILE, carries that distinction, and this is the
    whole point of reading `kinds` here. Every mechanical `ats` check happens
    to be a trap, but not every trap is mechanical, so "traps are
    non-negotiable" would have been true of the file and false of one of its
    rows. A future trap graded `convention` becomes switchable with no code
    change, and re-grading one closes the switch again.

    **The key's PRESENCE is refused on a non-convention trap, not merely a
    `false` value.** A shipped file carrying `"enabled": true` on a row that
    would reject `false` advertises a knob that does not exist; refusing the
    key keeps the file's contents an honest map of what is adjustable.

    An absent key means enabled, matching `rm_practices`' own
    `raw_cfg.get("enabled", True)`, so a file that never mentions the key
    behaves exactly as it did before the key existed.

    Args:
        checks: `data/traps.json`'s `"checks"` mapping. Assumed to have
            already passed `parse_severities`, which is what validates its
            key set against the catalog -- re-checking that here would put
            the same rule in two places.
        kinds: every `ats` check's declared `BasisKind`, from
            `data/rule_basis.json`. A superset of the traps is expected: it
            covers the best-practice and geometry checks too.

    Returns:
        One `bool` per cataloged trap.

    Raises:
        ValueError: a trap has no declared basis in `kinds`, a non-convention
            trap carries the `enabled` key at all, or the value is not a bool.
    """
    enabled: dict[str, bool] = {}
    for check_id in TRAPS:
        row = checks.get(check_id, {})
        if check_id not in kinds:
            # Indexed rather than defaulted, the same reasoning
            # `_stamped_with_basis` records: a trap whose basis is unknown
            # cannot be judged switchable either way, and a default would
            # quietly pick one of the two answers.
            raise ValueError(
                f"trap {check_id!r} has no declared basis in data/rule_basis.json"
            )
        if "enabled" not in row:
            enabled[check_id] = True
            continue
        if kinds[check_id] is not BasisKind.CONVENTION:
            raise ValueError(
                f"trap {check_id!r} is graded {kinds[check_id].value!r}, not "
                "'convention', so it cannot carry an 'enabled' key: switching "
                "it off would hide the condition rather than configure it"
            )
        raw = row["enabled"]
        if not isinstance(raw, bool):
            # JSON has a real boolean, so a string is a mistake rather than a
            # spelling of one -- and truthiness would read "false" as ON.
            raise ValueError(
                f"trap {check_id!r} has a non-boolean 'enabled' value {raw!r}"
            )
        enabled[check_id] = raw
    return enabled
