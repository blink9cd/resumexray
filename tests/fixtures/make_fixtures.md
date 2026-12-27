# make_fixtures.py

Regenerate the committed PDF/DOCX fixtures `rm_seams`'s and `rm_ats`'s integration
tests read. Run by hand when a fixture needs to change; the small binaries it writes
are committed and reviewed like source. This script is never imported by the
`resumexray` package itself, and a normal test run needs neither of its two
dependencies.

**Output is byte-reproducible.** Most PDFs are written with reportlab's
`invariant=1` (plus `reportlab.rl_config.invariant = 1`, forced before
`pdfencrypt` is imported, since encryption reads that flag separately at its
own import time); every DOCX has its zip entry timestamps pinned to a fixed
epoch after it is written. Running this script twice, or against
the committed fixtures, produces byte-identical output -- verified by hand
before each commit that touches this script.

**The foreign-producer fixtures are not reportlab's or python-docx's**, and
their guarantee is narrower. `tex_resume.pdf` comes from `pdflatex`,
`textutil_resume.docx` from macOS's `textutil`, `outlined_text.pdf` from
Ghostscript and `typst_resume.pdf` from Typst -- producers this project
neither ships nor pins, so their bytes
are reproducible for a GIVEN engine version and move when that engine is
upgraded. Nothing pins the engines: what is gated is the structural
properties those files carry, in `../test_producer_fixtures.py`. An upgrade
therefore changes their bytes without changing a verdict, and re-committing
them is a choice rather than a chore. `fixture_producers.py`'s docstring
records what each producer needed before it would repeat itself at all --
none does out of the box, and each fails differently.

## Prerequisites

* `reportlab==5.0.1` and `pillow` (the `fixtures` extra in `../../pyproject.toml`).
* `python-docx`, already a runtime dependency of the package.
* **Optional:** `pdflatex` (any TeX distribution), `textutil` (macOS), `gs`
  (Ghostscript) and `typst`, for the producer-driven fixtures. `typst` installs
  through the shared registry -- `install_prereqs.py --install --group typst
  --apply` from the repository root -- which is where its verified package names
  and the no-Linux-package caveat live. A missing one is reported as
  a skip and does not stop the run, so a machine with none of them still
  regenerates every other fixture. Note that a skipped fixture is *not*
  rewritten -- the committed copy stands.

## Where the recipes live

The registry, the CLI and the plain PDF recipes are in `make_fixtures.py`.
Sibling `fixture_*.py` modules sit below it, imported by name, and the file
list is the roster -- `fixture_common.py` holds the shared synthetic identity,
page geometry, baseline arithmetic and the DOCX timestamp pinner, and each
other sibling's own docstring says which question split it out. The dependency
runs one way only -- recipes import primitives, never the reverse -- which is
what lets a sibling exist at all, and what keeps `make_fixtures.py` inside the
repo-wide 500-line file cap it had reached exactly.

Each split is a *question*, not a file-type convenience: `fixture_docx.py` is
what a container can hold, `fixture_broken_font.py` is font embedding rather
than canvas drawing, `fixture_embedded_image.py` is how much of a page is
raster, `fixture_samples.py` is the résumés `../../samples/` byte-copies, and
`fixture_producers.py` is provenance -- the only recipes that do not write a
document themselves but drive an outside producer.

## Usage

```text
python tests/fixtures/make_fixtures.py --out DIR [--force]
```

| Argument | Required | Default | Meaning |
| --- | --- | --- | --- |
| `--out DIR` | yes | -- | Directory to write the fixtures into (created if missing). |
| `--force` | no | `False` | Overwrite fixtures that already exist instead of skipping them. |

## What it does

Writes one file per row below. The first table is the malformed fixtures, each
broken in one verifiable way:

| Fixture | Malformation |
| --- | --- |
| `simple.pdf` | None -- a normal single-column resume; the happy path. |
| `two_column.pdf` | Two side-by-side text columns with a clear horizontal gap. Its content stream draws the left column entirely, then the right, so its byte order already is its reading order. |
| `italic_subheadings.pdf` / `.docx` | One resume in both formats, sub-headings italic at BODY SIZE. The pair `dates_on_every_role` is measured against: the two formats reach the slant by different routes (`run.italic` vs the glyph's font NAME), which is what makes the cross-format claim testable. |
| `plain_subheadings.pdf` / `.docx` | The control: the same resume with the italics removed, so a test can tell "the typography was read" from "undated lines are never reported". |
| `interleaved_columns.pdf` | The same two columns, but drawn row by row across them, so the content stream alternates. The only fixture carrying genuine reading-order damage. |
| `tiny_font.pdf` | Body text set at exactly 8pt. |
| `narrow_margin.pdf` | Text bounding-box union sits exactly 0.5in from every edge. Read back, three edges measure 0.50in and the top 0.51in, because the top edge is measured to the cap line and Helvetica's sits 0.0115in below its em box at 11pt. |
| `image_only.pdf` | The only content is a rasterized image; zero extractable characters. |
| `headshot_beside_text.pdf` | One portrait-shaped raster in the top-right corner of an otherwise ordinary, fully extractable résumé. The counterpart to the row above, and the pair is the point: `is_image_only` is true for the first and false for the second, so a check reading only that boolean sees no image here at all. Both rasters are DRAWN, never photographed -- no EXIF, no camera, no license. |
| `encrypted.pdf` | Requires a password to open: a USER password, so `pdfminer` cannot open it at all and ingest refuses it (exit 2). |
| `forbidden_extraction.pdf` | Opens with NO password -- an OWNER password only -- but its `/P` permission integer clears bit 5, "copy or otherwise extract text and graphics". `pdfminer` reads it anyway; a parser that honors the flag refuses it. The shape `forbidden_extraction` names. |
| `permitted_extraction.pdf` | The control for the row above: the same owner-only encryption with bit 5 SET, so "encrypted" and "extraction forbidden" can be told apart. Both open, both read, and they differ in exactly that bit. reportlab always sets bit 10 (the accessibility variant), so neither fixture can clear it; the trap's unit tests cover that combination by hand. |
| `hidden_text.pdf` | One keyword line per hidden-text technique -- white on white, near-white, 2pt microtext, drawn past the page edge -- and a white name on a dark band that is NOT hidden. |
| `header_contact.pdf` | Contact details sit in the top margin band, above the body's own margin. |
| `broken_encoding.pdf` | An embedded subset font with no `/ToUnicode` CMap: a reader sees correct text, every extractor sees unusable glyph codes. |
| `links.pdf` | A real link annotation matching its visible text, a URL-shaped line with no annotation at all, and a real link annotation whose target does NOT match its visible text. |
| `simple.docx` | None -- plain paragraphs, no tables or images. |
| `table_layout.docx` | The skills section is laid out in a table. |
| `text_boxes.docx` | The contact line and the skills list sit in floating text boxes: one DrawingML box, which Word wraps in `mc:AlternateContent` with a VML fallback carrying the SAME text, and one bare legacy VML box. Neither is a body paragraph or a table cell, so a paragraph walk never reaches them; the doubled form is what makes a whole-tree count read one box as two. Built by `fixture_text_boxes`, injected as XML, since python-docx has no text-box API. |
| `zip_bomb.docx` | `document.xml` decompresses roughly 1000x its stored size. |
| `mixed_case_headings.pdf` / `.docx` | Section headings in Mixed Case, so `isupper()` cannot see them: the shape the upper-case poles above cannot cover. |
| `styled_headings.docx` | Headings carried by a NAMED style rather than direct run formatting -- the other shape those poles miss. |

The second table is the layout-shape fixtures. Nothing in it is malformed and
none is a sample: each is a well-formed résumé that a TEXT-ONLY rule misreads,
so what settles it is where a line sits on the page rather than which
characters the line carries. All six came out of the same measured layout
corpus, and the last four are two deliberate PAIRS -- a pair pins a rule
against both of its failure directions at once, which neither half can do
alone.

| Fixture | What it isolates |
| --- | --- |
| `emphasized_role_lines.pdf` | Job titles set at HEADING size, above sections that are themselves named conventionally -- what most community layouts do. Every role line then measures as an emphasis heading and bounds a span of its own, correctly, while naming no section. The fixture pins that an emphasis-derived span must not make a document look badly named when every heading it actually wrote is standard. |
| `distant_contact_block.pdf` | An emphasized name seven non-blank lines above its own contact details, with nothing contact-shaped in between -- past the five a proximity window looked through. Extraction reorders columns freely, so that separation is ordinary rather than exotic, and without the exemption the name reads as a section heading. |
| `side_gutter_headings.pdf` | Section headings drawn in a left gutter, on the SAME baseline as their section's first body line. Reading order is rebuilt from vertical position alone, so heading and body land in one reconstructed line and the heading stops being a line of its own -- the state in which `ra_sections.recognize` returned no spans at all. One font size throughout, deliberately: the emphasis route is given nothing to promote, leaving the horizontal gap as the only surviving signal. |
| `stacked_headings.pdf` | The control for the row above: the identical words at the identical size, with each heading on its own row ABOVE its body. Every span here is recognized by the whole-line comparison that has always existed, so it pins that the fixture text itself is recognizable and leaves POSITION as the only difference between the two documents. |
| `hanging_indent_bullets.pdf` | The false-NEGATIVE pole: list items marked ONLY by a hanging indent, with no marker glyph of any kind in the text layer -- not the conventional character, not a hyphen, not a private-use icon codepoint. It is what a theme setting `list-style: none` produces, and text-only detection reads every item as ordinary prose, which `ra_practices` then promotes to a role header. |
| `hyphen_prose.pdf` | The false-POSITIVE pole: a prose line opening with a hyphen, ISOLATED among lines that do not, flush at the body edge. Isolated is the load-bearing word -- written with every prose line hyphen-led it stops being the measured shape and becomes an ordinary terse list, and the rule that then forces destroys `messy_resume.pdf`, whose eight consecutive hyphen-led lines at the body edge are a perfectly normal résumé. A repeated line-opening hyphen is a CONVENTION and must be believed; a lone one amid prose is punctuation. |

The third table is the synthetic sample résumés under `samples/`, plus the one
plain-text sibling that stays a fixture. `fixture_samples.py`'s own docstring
explains the design decisions behind them.

| Sample | What it is |
| --- | --- |
| `clean_resume.pdf` / `.docx` | The reachable ceiling: no `warn`, no `fail`, no `quality` finding, full coverage of the sample posting. |
| `homoglyph_resume.txt` | `clean_resume.txt` with one code point changed: the `P` of `Python` is a Cyrillic er (U+0440), the `mixed_script_tokens` positive pole. |
| `clean_resume.txt` | The same body again as plain text: the third capability class, so one résumé can be run through all three. Fixture-only -- `../../samples/` ships the two formats a résumé is actually sent in, and a plain-text expectation there would demonstrate nothing a reader needs. |
| `messy_resume.pdf` / `.docx` | The failure pole: narrow margins, tiny body text, three pages, mixed date formats, an undated role, and prose built from the cliche, weak-verb and passive-voice tables. |
| `unreadable_resume.pdf` / `.docx` | One flat raster image and nothing else -- `fail`-severity parsability, which the other two structurally cannot show. |
| `template_resume.docx` | What a word-processor template produces: the contact block in the page HEADER and the body inside a table. The only sample tripping `contact_in_header_footer` and `layout_tables`, and it trips both. DOCX-only: a PDF records neither a header part nor a table object. |
| `two_column_resume.pdf` | A sidebar-and-main-column resume whose glyphs are written row by row ACROSS the gutter. The only sample tripping `multi_column` and `divergent_reading_order`, and it trips both -- `two_column.pdf` above has the same geometry and trips only the first. PDF-only: both findings are facts about a laid-out page. |

The fourth table is the foreign-producer fixtures. Nothing about them is
malformed and neither is a sample: what makes them worth committing is who
WROTE them. Every other file above comes from `reportlab` or `python-docx`,
the two libraries `ra_seams` wraps, so without these the corpus only ever
tested the readers against their own writers -- and that gap has already cost
one real bug, recorded in `../test_docx_undeclared_margins.py`.

| Fixture | What only this producer gives |
| --- | --- |
| `tex_resume.pdf` | A typeset page. TeX's point is 1/72.27in against PostScript's 1/72, so a document set at the 10.0pt convention measures 9.9626pt -- below it. The 0.1pt rounding in `ra_geometry.size_histogram` is what stops that reading as a violation, and this is the only file in the tree that exercises it. Its side margins are also the corpus's only JUSTIFIED ones: both edges land on the declared inch, where a ragged-right reportlab page leaves a quarter-inch of slack. |
| `textutil_resume.docx` | A `<w:sectPr>` with no `<w:pgMar>` in it at all -- a DOCX that declares no page margins, which `python-docx` cannot be made to write by accident and which read as four `narrow_margin_*` violations until the seam stopped inventing 0.0 for an absent edge. |
| `typst_resume.pdf` | The same invented CV as `tex_resume.pdf`, compiled by Typst -- a Rust engine with its own PDF writer, font subsetter and `ToUnicode` generation, and the toolchain developer résumé templates are moving to. Three things only it gives: fonts as CID-keyed subsets under `Identity-H`, where the codes are glyph indices and `ToUnicode` is the only route back to text; a TAGGED page (`/MarkInfo`, `/StructTreeRoot`, an `/Outlines` tree), the corpus's only one; and a drawn space glyph between every word, which is what showed that pdfTeX draws none and that a LaTeX résumé's words reach the text layer fused. Set to US Letter explicitly, since Typst's default is A4, so the pair differs in the producer and nothing else. Its point is PostScript's, so it measures exactly the 10.0pt it declares. |
| `outlined_text.pdf` | `simple.pdf` re-written by Ghostscript with `-dNoOutputFonts`: every glyph converted to the path geometry it drew, the fonts and character codes discarded. The page renders identically and reads as nothing -- zero characters, zero images, several hundred path objects -- which is what Illustrator's "Create Outlines" and many Canva and print-ready exports produce, and the shape `outlined_text_page` names. reportlab cannot be asked to outline its own text, so no other file in the tree carries it. Its source is built fresh by `simple.pdf`'s own recipe in a scratch directory, so the pair differs in exactly one thing. |

The fifth table is a PAIR, and the pair is the point: two documents carrying
the identical words at the identical body size, differing only in how the
heading's opening capital is DRAWN. Neither is malformed -- a `::first-letter`
rule is ordinary typography -- but one of them extracts scrambled, so the
difference isolates an extractor's intra-row ordering from every other
variable. `fixture_first_letter_headings.py`'s own docstring carries the
descent arithmetic that makes the effect reach the text layer at all.

| Fixture | What it isolates |
| --- | --- |
| `first_letter_headings.pdf` | Each heading's initial capital drawn as its own, larger run on the shared baseline. The larger glyph's bounding box sits about 0.9pt below its neighbors', so a row ordered by baseline before position reads `EXPERIENCE` as `XPERIENCEE`. |
| `single_run_headings.pdf` | The control: the same headings drawn as one run at one size, so every glyph on the line shares a `y0` and no sort order can disturb it. |

`reportlab` places text at exact coordinates and font sizes, which is what
makes the size- and margin-based fixtures above precise rather than
approximate: `tiny_font.pdf`'s body text is measurably 8.0pt and
`narrow_margin.pdf`'s box union is measurably 0.5in from every edge when read
back through `pdfminer`, not merely close to that value (the top MARGIN reads
0.51in, since it is measured to the cap line rather than the box).

Every file in every table above reuses the same synthetic identity (a
placeholder name, an `example.com` address, a documentation-register phone
number) so nothing resembling a real person ever enters the repository. That
holds for the producer fixtures too: `fixture_producers.py` builds its LaTeX
and plain-text sources from `fixture_common`'s constants rather than from
literals of its own, so there stays exactly one place a real name could ever
have to be written.

Regenerating with `--force` and comparing against the committed copies is the
check that the reproducibility discipline above still holds, and it is what
lets `../../samples/` commit byte-exact expected outputs at all. Compare from
a scratch directory rather than in place -- `--out <tmpdir>` writes the whole
set without touching the committed one, which is also how the producer
fixtures' independence from the output path gets exercised.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Every requested fixture was written, or skipped -- as already-existing without `--force`, or because its external producer is not installed here. A skip of the second kind is printed as `skipped <fixture>: ...` so it cannot be mistaken for a rewrite. |
