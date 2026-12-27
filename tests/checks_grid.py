"""Reading the bordered CHECKS grid back apart, for the suites that assert on it.

`rm_report_ats_checks.checks_text` renders its four columns as a box-drawn
grid and wraps each detail line to that grid's own width. Wrapping is what
keeps one long suggestion from stretching the columns, but it also means a
suite can no longer assert that a whole `message`/`suggestion` field appears
in the rendered text -- the field is split across visual lines.

`detail_prose` rebuilds the logical text so those assertions keep checking
the FULL field. That distinction is the point: weakening them to match only
a leading fragment would let a renderer that silently truncates its detail
text pass, which is precisely the regression the merge rule's own tests
exist to catch.

Lives here rather than in one suite because the grid is rendered by one
function and asserted on by more than one file, and because
`test_report_ats_checks.py` sits close enough to the repo-wide 500-line cap that carrying a shared helper inline pushed it over.
"""

from __future__ import annotations

#: The grid's vertical border. Every line of the table is a genuine row, so a
#: note is read out of its own cell rather than off a spanning line.
_BORDER = "\u2502"

#: Columns in the rendered grid (CHECK/OBSERVED/TEST/STATUS/BASIS/NOTES);
#: a line splitting into any other count is a horizontal rule, not a row.
_COLUMNS = 6

#: The NOTES cell's index, and the first-column word marking the heading row.
_NOTES = 5
_HEADING = "CHECK"


def detail_prose(checks_section: str) -> str:
    """Every NOTES cell in `checks_section`, unwrapped and joined into one string.

    A note longer than its column wraps across rows whose other cells are
    blank, so reading the column downward and joining rebuilds the logical
    text an assertion names.
    """
    parts: list[str] = []
    for line in checks_section.splitlines():
        stripped = line.strip()
        if not (stripped.startswith(_BORDER) and stripped.endswith(_BORDER)):
            continue
        cells = [cell.strip() for cell in stripped.strip(_BORDER).split(_BORDER)]
        if len(cells) != _COLUMNS or cells[0] == _HEADING:
            continue
        if cells[_NOTES]:
            parts.append(cells[_NOTES])
    return " ".join(parts)
