"""The three DOCX recipes whose subject is the FORMAT itself, not the words on the page.

Split out of `make_fixtures.py` when that module reached the repo-wide 500-line
cap, and the seam is the question rather than the line
count. What is left behind draws PDFs -- pages, baselines, fonts, encryption --
while these three build a zip of XML and care about what that container can
hold: a plain flow document, a real table object used for layout, and a
document part that decompresses to a thousand times its stored size.

That is a genuine boundary and not merely a file-type one. A PDF records
where ink landed, so its traps are geometric; a DOCX records structure, so its
traps are structural -- a table read as columns, a part read as a bomb. The
two need different libraries, different helpers and different reasoning, which
is why nothing here imports `reportlab` and nothing left behind imports
`docx`.

`fixture_word_template` is the DOCX sibling that stayed separate on the same
question seam: its subject is a word-processor's SCAFFOLDING (a header part, a
borderless layout table), one step further into "what only a flow format
records" than the plain recipes here.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import docx
from docx.table import Table
from fixture_common import EMAIL, NAME, PHONE, PROFILE, pin_docx_timestamps

#: One repeated character, ~50 MiB decompressed, for `make_zip_bomb_docx`. DEFLATE
#: compresses a single repeated byte extremely well, which is what keeps the
#: resulting .docx small enough to commit despite the huge decompressed size.
_ZIP_BOMB_CHAR = "A"
_ZIP_BOMB_DECOMPRESSED_BYTES = 50 * 1024 * 1024


def make_simple_docx(path: Path) -> None:
    """Write a single-section resume with plain paragraphs -- no tables, no images."""
    document = docx.Document()
    document.add_paragraph(NAME, style="Title")
    document.add_paragraph(f"{EMAIL} | {PHONE} | {PROFILE}")
    document.add_heading("Experience", level=1)
    document.add_paragraph(
        "Senior Analyst, Example Corp -- 2021-2026", style="List Bullet"
    )
    document.add_heading("Education", level=1)
    document.add_paragraph("B.S. in Statistics, Example State University -- 2017")
    document.save(str(path))
    pin_docx_timestamps(path)


def make_table_layout_docx(path: Path) -> None:
    """Write a resume whose skills section is laid out in a table -- an ATS parsing trap."""
    document = docx.Document()
    document.add_paragraph(NAME, style="Title")
    document.add_heading("Skills", level=1)
    table: Table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Languages"
    table.cell(0, 1).text = "Python, SQL"
    table.cell(1, 0).text = "Tools"
    table.cell(1, 1).text = "Docker, Kubernetes, Terraform"
    document.save(str(path))
    pin_docx_timestamps(path)


def make_zip_bomb_docx(path: Path) -> None:
    """Write a valid DOCX whose document.xml decompresses ~1000x its file size.

    A DOCX is a zip of XML; one
    massively-repeated text run is the plainest decompression bomb in that
    shape. Guarding against it is `rm_ingest`'s job (a later task); this only
    has to exist and be genuinely lopsided -- `--out` prints the ratio.
    """
    document = docx.Document()
    run = document.add_paragraph().add_run()
    run.text = _ZIP_BOMB_CHAR * _ZIP_BOMB_DECOMPRESSED_BYTES
    document.save(str(path))
    pin_docx_timestamps(path)


def zip_bomb_ratio(path: Path) -> float:
    """Return `path`'s compressed-to-decompressed size ratio, for the generation report.

    Public rather than module-private only because it now crosses a module
    boundary: `make_fixtures.main` prints the ratio after regenerating the
    bomb, and a leading underscore on an imported name would claim a privacy
    the import contradicts.
    """
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("word/document.xml")
        return info.file_size / info.compress_size
