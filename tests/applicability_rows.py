"""Every check's captured outcome on every format -- the data `test_check_applicability_matrix.py` gates.

Captured, not derived: by running the tool over the three inputs BEFORE the
roster reached `rm_ats_pipeline`, and pasting in the `(outcome, message)`
pair every check produced, so the behavior-preservation test compares the
wired code against a record rather than against itself. Re-capture a row
only from a deliberate, reviewed verdict change -- never to make a red run
green. `outlined_text_page`'s three rows were added on exactly those terms
when the check landed: a measured pass on the PDF, and the format
abstention on the two formats that cannot carry text as path geometry.
`text_boxes`' three rows likewise: a measured pass on the DOCX, and the
format abstention on the PDF, which stores no text-box objects, and on
plain text, which cannot carry one.
The three hidden-text rows (`background_fill_text`, `microtext`,
`off_page_text`) followed when that family became CHECKS rows: measured
passes on the PDF, whose glyphs carry a fill, a size and a position, and
the format abstention on the two formats that record none of the three.
`mixed_script_tokens`' three rows are measured passes on every format,
since every format has a text layer and the one résumé mixes no scripts.
`structure_tags`' rows: the one résumé's PDF is reportlab's and carries no
tags, so the PDF row is the finding itself (the row's normal state for
most producers), and the two pageless formats abstain.
`divergent_engines`' three rows too: a measured pass on the PDF -- both
engines read every word of the clean sample, so its message quotes nothing
-- and the format abstention on the two formats that have one reading and
no second engine.

Lives beside the suite rather than in it because a data table this size is
written out on purpose and read, not code that needs to be near its
assertions. The name is public because it crosses a module boundary; the
suite's `_MATRIX` stays private and stays there, because that one is the
gate itself.
"""

from __future__ import annotations

from src.rm_model import Outcome

#: format -> check id -> the `(outcome, message)` pair the tool produced.
EXPECTED_ROWS: dict[str, dict[str, tuple[Outcome, str]]] = {
    "pdf": {
        "multi_column": (Outcome.CLEAN, "Text uses a single column."),
        "contact_in_header_footer": (
            Outcome.CLEAN,
            "Contact details are not in the header or footer band.",
        ),
        "layout_tables": (
            Outcome.NOT_MEASURED,
            "Whether content sits in a layout table could not be measured for this format.",
        ),
        "text_boxes": (
            Outcome.NOT_MEASURED,
            "Whether content sits in a text box could not be measured for this format.",
        ),
        "smartart_or_footnotes": (
            Outcome.NOT_MEASURED,
            "Whether content sits in SmartArt, footnotes, or endnotes could not be measured for this format.",
        ),
        "image_only_page": (Outcome.CLEAN, "No image-only page was found."),
        "outlined_text_page": (
            Outcome.CLEAN,
            "No page carries vector outlines in place of text.",
        ),
        "broken_font_encoding": (Outcome.CLEAN, "Every glyph decodes to usable text."),
        "forbidden_extraction": (
            Outcome.CLEAN,
            "Text extraction is permitted: the file is not encrypted.",
        ),
        "structure_tags": (
            Outcome.VIOLATED,
            "The PDF carries no structure tree (no /MarkInfo and no /StructTreeRoot), so it records no reading order: a screen reader, and any parser that honors tags, must infer one from glyph positions.",
        ),
        "form_field_text": (
            Outcome.CLEAN,
            "No interactive form-field text was found.",
        ),
        "page_orientation": (
            Outcome.CLEAN,
            "All pages are upright portrait.",
        ),
        "background_fill_text": (
            Outcome.CLEAN,
            "No run of text is filled to match the page background.",
        ),
        "microtext": (Outcome.CLEAN, "No run of text is set below 4.0pt."),
        "off_page_text": (Outcome.CLEAN, "No run of text sits outside the page box."),
        "sparse_trailing_page": (
            Outcome.CLEAN,
            "The last page carries enough content to justify itself.",
        ),
        "divergent_reading_order": (
            Outcome.CLEAN,
            "Text reads in the same order with or without layout analysis.",
        ),
        "divergent_engines": (
            Outcome.CLEAN,
            "Two independent PDF text extractors agree on 100.0% of the words.",
        ),
        "unrecognized_headings": (
            Outcome.CLEAN,
            "Every detected heading bounds its own section.",
        ),
        "mixed_script_tokens": (Outcome.CLEAN, "Every token is written in one script."),
        "invisible_chars": (
            Outcome.CLEAN,
            "No invisible characters or mojibake artifacts were found.",
        ),
        "narrow_margin_top": (
            Outcome.CLEAN,
            # Deliberately re-captured from 1.00in when the top edge began
            # reading the cap line instead of the em-box top (a measurement
            # definition change, `tests/test_top_margin_cap_height.py`); the
            # verdict did not move, the reported inch did by the overshoot.
            "The top margin measures 1.01in, at or above the convention.",
        ),
        "narrow_margin_bottom": (
            Outcome.CLEAN,
            "The bottom margin measures 6.16in, at or above the convention.",
        ),
        "narrow_margin_left": (
            Outcome.CLEAN,
            "The left margin measures 1.00in, at or above the convention.",
        ),
        "narrow_margin_right": (
            Outcome.CLEAN,
            "The right margin measures 1.77in, at or above the convention.",
        ),
        "small_body_font": (
            Outcome.CLEAN,
            "Body text is set at 11.0pt, at or above the 10.0pt convention.",
        ),
        "page_count": (
            Outcome.CLEAN,
            "Resume is 1 page, within the recommended maximum of 2.",
        ),
        "contact_block_complete": (
            Outcome.CLEAN,
            "Contact block includes both an email address and a phone number.",
        ),
        "dates_on_every_role": (
            Outcome.CLEAN,
            "Every detected role line carries a date.",
        ),
        "consistent_date_format": (
            Outcome.NOT_MEASURED,
            "No dates were recognized to compare for a consistent format.",
        ),
        "reverse_chronological": (
            Outcome.CLEAN,
            "Roles appear in reverse-chronological order.",
        ),
        "no_embedded_headshot": (Outcome.CLEAN, "No embedded images were found."),
        "file_size": (
            Outcome.CLEAN,
            "File size is 0.00 MB, within the 2.0 MB portal limit.",
        ),
        "filename_hygiene": (
            Outcome.CLEAN,
            'Filename "clean_resume.pdf" follows clean naming conventions.',
        ),
        "document_metadata": (
            Outcome.VIOLATED,
            "Metadata travels with the file outside any page (7 fields): Author, CreationDate, Creator, ModDate, Producer, Subject, Title.",
        ),
        "tracked_changes": (
            Outcome.NOT_MEASURED,
            "Tracked changes could not be measured for this format.",
        ),
        "comments": (
            Outcome.NOT_MEASURED,
            "Comments could not be measured for this format.",
        ),
        "hidden_font_runs": (
            Outcome.NOT_MEASURED,
            "Runs carrying Word's Hidden font property could not be measured for this format.",
        ),
    },
    "docx": {
        "multi_column": (Outcome.CLEAN, "Text uses a single column."),
        "contact_in_header_footer": (
            Outcome.CLEAN,
            "Contact details are not in the header or footer band.",
        ),
        "layout_tables": (Outcome.CLEAN, "No layout tables were detected."),
        "text_boxes": (Outcome.CLEAN, "No text box was found."),
        "smartart_or_footnotes": (
            Outcome.CLEAN,
            "No SmartArt diagram, footnote, or endnote text was found.",
        ),
        "image_only_page": (Outcome.CLEAN, "No image-only page was found."),
        "outlined_text_page": (
            Outcome.NOT_MEASURED,
            "Whether text is drawn as vector outlines could not be measured for this format.",
        ),
        "broken_font_encoding": (
            Outcome.NOT_MEASURED,
            "Font-encoding recovery could not be measured for this format.",
        ),
        "forbidden_extraction": (
            Outcome.NOT_MEASURED,
            "Whether text extraction is permitted could not be measured for this format.",
        ),
        "structure_tags": (
            Outcome.NOT_MEASURED,
            "Whether the file declares structure tags could not be measured for this format.",
        ),
        "form_field_text": (
            Outcome.NOT_MEASURED,
            "Interactive form-field text could not be measured for this format.",
        ),
        "page_orientation": (
            Outcome.NOT_MEASURED,
            "Page orientation could not be measured for this format.",
        ),
        "background_fill_text": (
            Outcome.NOT_MEASURED,
            "Whether text is filled to match the page background could not be measured for this format.",
        ),
        "microtext": (
            Outcome.NOT_MEASURED,
            "Whether text is set too small to read could not be measured for this format.",
        ),
        "off_page_text": (
            Outcome.NOT_MEASURED,
            "Whether text sits outside the page box could not be measured for this format.",
        ),
        "sparse_trailing_page": (
            Outcome.NOT_MEASURED,
            "Whether the last page carries enough content could not be measured for this format.",
        ),
        "divergent_reading_order": (
            Outcome.NOT_MEASURED,
            "Reading order could not be measured for this format.",
        ),
        "divergent_engines": (
            Outcome.NOT_MEASURED,
            "Whether two extraction engines agree could not be measured for this format.",
        ),
        "unrecognized_headings": (
            Outcome.CLEAN,
            "Every detected heading bounds its own section.",
        ),
        "mixed_script_tokens": (Outcome.CLEAN, "Every token is written in one script."),
        "invisible_chars": (
            Outcome.CLEAN,
            "No invisible characters or mojibake artifacts were found.",
        ),
        "narrow_margin_top": (
            Outcome.CLEAN,
            "The top margin is set to 1.00in, at or above the convention.",
        ),
        "narrow_margin_bottom": (
            Outcome.CLEAN,
            "The bottom margin is set to 1.00in, at or above the convention.",
        ),
        "narrow_margin_left": (
            Outcome.CLEAN,
            "The left margin is set to 1.00in, at or above the convention.",
        ),
        "narrow_margin_right": (
            Outcome.CLEAN,
            "The right margin is set to 1.00in, at or above the convention.",
        ),
        "small_body_font": (
            Outcome.CLEAN,
            "Body text is set at 11.0pt, at or above the 10.0pt convention.",
        ),
        "page_count": (
            Outcome.NOT_MEASURED,
            "Page count could not be measured for this format.",
        ),
        "contact_block_complete": (
            Outcome.CLEAN,
            "Contact block includes both an email address and a phone number.",
        ),
        "dates_on_every_role": (
            Outcome.CLEAN,
            "Every detected role line carries a date.",
        ),
        "consistent_date_format": (
            Outcome.NOT_MEASURED,
            "No dates were recognized to compare for a consistent format.",
        ),
        "reverse_chronological": (
            Outcome.CLEAN,
            "Roles appear in reverse-chronological order.",
        ),
        "no_embedded_headshot": (Outcome.CLEAN, "No embedded images were found."),
        "file_size": (
            Outcome.CLEAN,
            "File size is 0.04 MB, within the 2.0 MB portal limit.",
        ),
        "filename_hygiene": (
            Outcome.CLEAN,
            'Filename "clean_resume.docx" follows clean naming conventions.',
        ),
        "document_metadata": (
            Outcome.VIOLATED,
            "Metadata travels with the file outside any page (8 fields): author, comments, created, modified, revision, Application, AppVersion, Template.",
        ),
        "tracked_changes": (
            Outcome.CLEAN,
            "No tracked change remains in the document.",
        ),
        "comments": (
            Outcome.CLEAN,
            "No comment remains in the document.",
        ),
        "hidden_font_runs": (
            Outcome.CLEAN,
            "No run carries Word's Hidden font property.",
        ),
    },
    "text": {
        "multi_column": (
            Outcome.NOT_MEASURED,
            "Column layout could not be measured for this format.",
        ),
        "contact_in_header_footer": (
            Outcome.NOT_MEASURED,
            "Whether contact details sit in a page header or footer could not be measured for this format.",
        ),
        "layout_tables": (
            Outcome.NOT_MEASURED,
            "Whether content sits in a layout table could not be measured for this format.",
        ),
        "text_boxes": (
            Outcome.NOT_MEASURED,
            "Whether content sits in a text box could not be measured for this format.",
        ),
        "smartart_or_footnotes": (
            Outcome.NOT_MEASURED,
            "Whether content sits in SmartArt, footnotes, or endnotes could not be measured for this format.",
        ),
        "image_only_page": (
            Outcome.NOT_MEASURED,
            "Whether any page is image-only could not be measured for this format.",
        ),
        "outlined_text_page": (
            Outcome.NOT_MEASURED,
            "Whether text is drawn as vector outlines could not be measured for this format.",
        ),
        "broken_font_encoding": (
            Outcome.NOT_MEASURED,
            "Font-encoding recovery could not be measured for this format.",
        ),
        "forbidden_extraction": (
            Outcome.NOT_MEASURED,
            "Whether text extraction is permitted could not be measured for this format.",
        ),
        "structure_tags": (
            Outcome.NOT_MEASURED,
            "Whether the file declares structure tags could not be measured for this format.",
        ),
        "form_field_text": (
            Outcome.NOT_MEASURED,
            "Interactive form-field text could not be measured for this format.",
        ),
        "page_orientation": (
            Outcome.NOT_MEASURED,
            "Page orientation could not be measured for this format.",
        ),
        "background_fill_text": (
            Outcome.NOT_MEASURED,
            "Whether text is filled to match the page background could not be measured for this format.",
        ),
        "microtext": (
            Outcome.NOT_MEASURED,
            "Whether text is set too small to read could not be measured for this format.",
        ),
        "off_page_text": (
            Outcome.NOT_MEASURED,
            "Whether text sits outside the page box could not be measured for this format.",
        ),
        "sparse_trailing_page": (
            Outcome.NOT_MEASURED,
            "Whether the last page carries enough content could not be measured for this format.",
        ),
        "divergent_reading_order": (
            Outcome.NOT_MEASURED,
            "Reading order could not be measured for this format.",
        ),
        "divergent_engines": (
            Outcome.NOT_MEASURED,
            "Whether two extraction engines agree could not be measured for this format.",
        ),
        "unrecognized_headings": (
            Outcome.CLEAN,
            "Every detected heading bounds its own section.",
        ),
        "mixed_script_tokens": (Outcome.CLEAN, "Every token is written in one script."),
        "invisible_chars": (
            Outcome.CLEAN,
            "No invisible characters or mojibake artifacts were found.",
        ),
        "narrow_margin_top": (
            Outcome.NOT_MEASURED,
            "The top margin could not be measured for this format.",
        ),
        "narrow_margin_bottom": (
            Outcome.NOT_MEASURED,
            "The bottom margin could not be measured for this format.",
        ),
        "narrow_margin_left": (
            Outcome.NOT_MEASURED,
            "The left margin could not be measured for this format.",
        ),
        "narrow_margin_right": (
            Outcome.NOT_MEASURED,
            "The right margin could not be measured for this format.",
        ),
        "small_body_font": (
            Outcome.NOT_MEASURED,
            "This input records no font sizes to measure.",
        ),
        "page_count": (
            Outcome.NOT_MEASURED,
            "Page count could not be measured for this format.",
        ),
        "contact_block_complete": (
            Outcome.CLEAN,
            "Contact block includes both an email address and a phone number.",
        ),
        "dates_on_every_role": (
            Outcome.CLEAN,
            "Every detected role line carries a date.",
        ),
        "consistent_date_format": (
            Outcome.NOT_MEASURED,
            "No dates were recognized to compare for a consistent format.",
        ),
        "reverse_chronological": (
            Outcome.CLEAN,
            "Roles appear in reverse-chronological order.",
        ),
        "no_embedded_headshot": (
            Outcome.NOT_MEASURED,
            "This format does not report embedded images, so none were counted.",
        ),
        "file_size": (
            Outcome.CLEAN,
            "File size is 0.00 MB, within the 2.0 MB portal limit.",
        ),
        "filename_hygiene": (
            Outcome.CLEAN,
            'Filename "clean_resume.txt" follows clean naming conventions.',
        ),
        "document_metadata": (
            Outcome.NOT_MEASURED,
            "Document metadata could not be measured for this format.",
        ),
        "tracked_changes": (
            Outcome.NOT_MEASURED,
            "Tracked changes could not be measured for this format.",
        ),
        "comments": (
            Outcome.NOT_MEASURED,
            "Comments could not be measured for this format.",
        ),
        "hidden_font_runs": (
            Outcome.NOT_MEASURED,
            "Runs carrying Word's Hidden font property could not be measured for this format.",
        ),
    },
}
