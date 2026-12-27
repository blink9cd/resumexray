"""The resume whose word-processor SCAFFOLDING is the trap, not its words.

Split out when `fixture_samples.py` crossed the repo-wide 500-line cap, following this directory's convention of one module
per specialized generator (`fixture_columns`, `fixture_broken_font`,
`fixture_headings`).

Its sibling `fixture_columns` holds the documents whose COLUMNS are the
point; this holds the one whose TEMPLATE is. Both exist for the same reason:
a structural trap that is invisible on the rendered page and decisive to a
parser needs a document a reader can actually run the tool against.
"""

from __future__ import annotations

from pathlib import Path

import docx
from docx.table import Table
from fixture_common import EMAIL, NAME, PHONE, pin_docx_timestamps


#: The Word-template resume's body, laid out two columns to a row inside a
#: table -- label on the left, content on the right, which is how a template
#: puts a resume on a page without the author ever seeing a table.
#:
#: Detail lines carry a real bullet glyph, as a template's would. Without one
#: they extract as plain lines and every bullet is counted a role, which
#: buries the finding this document exists to show under noise about its own
#: construction rather than about layout tables.
#:
#: Note what the DATE column does once the cells are read in reading order:
#: the date and the role it belongs to are in different cells, so they come
#: out as two separate lines and the role line genuinely carries no date.
#: That is not a defect in the reader -- it is exactly the damage a layout
#: table does to a parser, and this sample is where it is visible.
_TEMPLATE_ROWS: tuple[tuple[str, str], ...] = (
    ("EXPERIENCE", ""),
    ("2021-2026", "Senior Analyst, Example Corp"),
    ("", "\u2022 Led a migration of 40 reporting pipelines."),
    ("2018-2021", "Analyst, Example Labs"),
    ("", "\u2022 Built 3 forecasting models."),
    ("EDUCATION", ""),
    ("2017", "B.S. in Statistics, Example State University"),
    ("SKILLS", ""),
    ("", "\u2022 Python, SQL, data visualization"),
)


def make_template_resume_docx(path: Path) -> None:
    """Write the DOCX a Word template produces: table body, header contact block.

    Two findings in one document, and both are DOCX-only structural traps
    that no other sample trips:

    * `contact_in_header_footer` (`fail`) -- the contact details sit in the
      page HEADER. Many parsers discard header and footer content before
      reading, so the one block a recruiter must be able to act on is the
      block most likely to vanish.
    * `layout_tables` (`warn`) -- the body is a table. Cell order is not
      reading order once the table is flattened.

    **This shape is not contrived, which is the point of shipping it.** It is
    what a word-processor resume template produces, and an author choosing
    one never sees either trap: the header looks like part of the page and
    the table has no visible borders. Both are invisible on screen and
    decisive to a parser, which is the class of defect this tool exists for.

    A PDF twin would report neither the same way -- a PDF stores no table
    objects at all -- so this ships PDF-free, unlike the other samples.
    """
    document = docx.Document()
    section = document.sections[0]
    # The contact block, in the header rather than the body. `read_docx`
    # reads every section's header, so this is found wherever it sits.
    section.header.paragraphs[0].text = f"{NAME} | {EMAIL} | {PHONE}"
    table: Table = document.add_table(rows=len(_TEMPLATE_ROWS), cols=2)
    for index, (label, content) in enumerate(_TEMPLATE_ROWS):
        table.cell(index, 0).text = label
        table.cell(index, 1).text = content
    document.save(str(path))
    pin_docx_timestamps(path)
