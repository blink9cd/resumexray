"""What each trap says when it could NOT measure: the abstention catalogs.

`rm_trap_catalog` holds `TRAPS` and `PASS_MESSAGES` -- what a check says when
it RAN; this module holds the three catalogs for what a check says when it
could NOT measure, each for a different reason a reader acts on differently:

* `NOT_MEASURED` -- this FORMAT supplies none of the data the check reads,
  and a PDF export (or a `.docx`) would;
* `NO_PAGE_TEXT` -- the format is fine and the DOCUMENT has no glyphs, so
  advising a PDF export would be useless to someone whose PDF is the empty
  thing;
* `SECOND_ENGINE_UNREADABLE` -- the format is a PDF, the tool's own engine
  read it, and the second engine could not open it at all.

All three are keyed by the SAME check id the measured row uses, and every
message says what was not measured and why -- never a guess at what the
answer would have been. `rm_trap_rows.not_measured_row` takes whichever one
applies as its `catalog`, which is how one builder serves all three.
"""

from __future__ import annotations

from .rm_trap_catalog import BACKGROUND_FILL_TEXT, MICROTEXT, OFF_PAGE_TEXT

#: What each trap says when the input's format supplies none of the data it
#: reads, keyed by the SAME check id the measured row uses. A separate
#: `<check>_not_measured` id was the old spelling, from before `AtsFinding`
#: carried `applicable`: the id was then the only unambiguous home for "did
#: not run", at the cost of one check answering to two names. The flag is
#: that home now, so a consumer looks up one id and reads the flag.
#:
#: Each message says what was not measured and why the format cannot supply
#: it -- never a guess at what the answer would have been.
NOT_MEASURED: dict[str, tuple[str, str]] = {
    "multi_column": (
        "Column layout could not be measured for this format.",
        "Check by eye, or measure it on a PDF export: a column boundary is a "
        "gap between where characters sit, and this format records no such "
        "geometry.",
    ),
    "contact_in_header_footer": (
        "Whether contact details sit in a page header or footer could not be "
        "measured for this format.",
        "Check by eye, or measure it on a PDF export: the header and footer "
        "bands are page geometry, and this format records none.",
    ),
    "broken_font_encoding": (
        "Font-encoding recovery could not be measured for this format.",
        "Re-check after exporting to PDF: only an embedded font can fail to "
        "map its glyph codes back to text, and this format stores characters "
        "directly rather than as glyph codes.",
    ),
    "outlined_text_page": (
        "Whether text is drawn as vector outlines could not be measured for "
        "this format.",
        "Re-check after exporting to PDF: only a PDF can carry its text as "
        "path geometry in place of characters, and this format stores "
        "characters directly.",
    ),
    "forbidden_extraction": (
        "Whether text extraction is permitted could not be measured for this format.",
        "Re-check after exporting to PDF: only a PDF carries an extraction "
        "permission for a parser to honor, and this format stores no such "
        "flag.",
    ),
    "structure_tags": (
        "Whether the file declares structure tags could not be measured for "
        "this format.",
        "Re-check after exporting to PDF: a DOCX's XML is its own structure, "
        "and the tags a screen reader follows are written at export.",
    ),
    BACKGROUND_FILL_TEXT: (
        "Whether text is filled to match the page background could not be "
        "measured for this format.",
        "Re-check after exporting to PDF: only a PDF records the fill "
        "color each glyph was drawn in.",
    ),
    MICROTEXT: (
        "Whether text is set too small to read could not be measured for this format.",
        "Re-check after exporting to PDF: only a PDF records the size each "
        "glyph was drawn at.",
    ),
    OFF_PAGE_TEXT: (
        "Whether text sits outside the page box could not be measured for this format.",
        "Re-check after exporting to PDF: only a PDF positions its glyphs "
        "against a page box a viewer clips to.",
    ),
    "sparse_trailing_page": (
        "Whether the last page carries enough content could not be measured "
        "for this format.",
        "Check by eye, or measure it on a PDF export: how far down a page "
        "its content reaches is page geometry, and this format records none.",
    ),
    "divergent_reading_order": (
        "Reading order could not be measured for this format.",
        "Check by eye, or measure it on a PDF export: this compares two "
        "readings of the same positioned glyphs, and this format stores "
        "characters in order rather than positioning them.",
    ),
    "divergent_engines": (
        "Whether two extraction engines agree could not be measured for this format.",
        "Re-check on a PDF export: this compares two independent PDF text "
        "extractors' readings of the same positioned glyphs, and this format "
        "stores its characters in order for a single reader.",
    ),
    "layout_tables": (
        "Whether content sits in a layout table could not be measured for this format.",
        "Check by eye, or convert to a format that records tables: a PDF stores "
        "no table objects, only the text a table positioned.",
    ),
    "image_only_page": (
        "Whether any page is image-only could not be measured for this format.",
        "Plain text carries no pages or images; re-check on the PDF or .docx "
        "export you plan to submit.",
    ),
    "text_boxes": (
        "Whether content sits in a text box could not be measured for this format.",
        "Check by eye, or measure it on the .docx: a PDF stores no text-box "
        "objects, only the text a box positioned, and plain text cannot "
        "carry one.",
    ),
    "form_field_text": (
        "Interactive form-field text could not be measured for this format.",
        "Re-check on a PDF export: only a PDF carries AcroForm widget "
        "annotations outside the page text stream.",
    ),
    "page_orientation": (
        "Page orientation could not be measured for this format.",
        "Re-check on a PDF export: page rotation and rendered page "
        "orientation are recorded per page in a PDF.",
    ),
    "smartart_or_footnotes": (
        "Whether content sits in SmartArt, footnotes, or endnotes could not "
        "be measured for this format.",
        "Check by eye, or measure it on the .docx: only a .docx stores "
        "separate diagram, footnote, and endnote XML parts.",
    ),
}


#: What each glyph-derived trap says when the format records page geometry
#: perfectly well and the DOCUMENT has no glyphs on it -- a scan, a failed
#: export, a blank cover page. Separate from `NOT_MEASURED` because the reason
#: is different and a reader acts on it differently: `NOT_MEASURED` says this
#: FORMAT cannot answer and a PDF export would, which is useless advice to
#: someone whose PDF is the thing with nothing in it.
#:
#: The typography family already needed this distinction and already drew it
#: (`rm_typography_catalog.NO_BODY_TEXT`); this is the trap side of the same
#: split, worded the same way. Only the four glyph-derived traps appear: the
#: rest answer from images, page geometry or text, and keep measuring.
NO_PAGE_TEXT: dict[str, tuple[str, str]] = {
    "multi_column": (
        "No text was found on the page, so column layout was not measured.",
        "Check by eye: a column boundary is a gap between where characters "
        "sit, and this document has no characters to place.",
    ),
    "contact_in_header_footer": (
        "No text was found on the page, so the header and footer bands were "
        "not measured.",
        "Check by eye: nothing here could be read, so nothing about where "
        "contact details sit has been ruled out.",
    ),
    "broken_font_encoding": (
        "No glyphs were found to decode, so font-encoding recovery was not measured.",
        "Check by eye: a document recovering no text at all is usually a "
        "scan; run OCR or export a text-bearing PDF, then re-check.",
    ),
    "divergent_reading_order": (
        "No text was found on the page, so reading order was not measured.",
        "Check by eye: this compares two readings of the same positioned "
        "glyphs, and there are none to read either way.",
    ),
    "divergent_engines": (
        "No text was found on any page, so the two extraction engines had "
        "nothing to disagree about.",
        "Check by eye: two engines cannot disagree about a page neither "
        "could read, and the image-only and outlined-text rows above name "
        "why there was nothing to read.",
    ),
}


#: What `divergent_engines` says when the format is a PDF, the tool's own
#: engine read it, and the SECOND engine could not open it at all -- a
#: malformed cross-reference table it will not repair, an encryption it has
#: no cipher for. Separate from `NOT_MEASURED` because the format DID supply
#: a PDF, and from `NO_PAGE_TEXT` because there may be plenty of text; the
#: one thing missing is a second reading to compare it with. Worded as a
#: fact worth knowing rather than a verdict: a parser the applicant cannot
#: see may fail the same way, but nothing about agreement was measured, so
#: this stays a not-measured row and never a pass.
SECOND_ENGINE_UNREADABLE: dict[str, tuple[str, str]] = {
    "divergent_engines": (
        "The second extraction engine could not read this file, so whether "
        "two engines agree was not measured.",
        "Treat that as a warning in its own right: a parser you cannot see "
        "may fail the same way. Re-export the PDF from the original document "
        "and re-check.",
    ),
}
