# ResumeXray samples

Synthetic, PII-free hand-verification inputs and committed expected outputs for
`resumexray.py`. Every document uses placeholder data (`Alex Rivera`,
`alex.rivera@example.com`, `555-010-2020`, `Example Corp`).

## Sample inputs

| File | Format | What it demonstrates |
| --- | --- | --- |
| `alex_rivera_resume.pdf` | PDF | Clean single-column 1-page resume with >= 1.10 in margins on all sides, 11 pt body font, standard headings, zero metadata fields, and 0 FAIL / 0 WARN findings. |
| `clean_single.pdf` | PDF | Clean single-column layout with ~1.0 in margins (0.99 in top margin), 11 pt body font, and standard section headings. |
| `messy_two_column.pdf` | PDF | Same Alex Rivera resume content as `alex_rivera_resume.pdf`, laid out in a messy two-column format with narrow top/left margins, 8.5 pt body font, header-band contact text, and default producer metadata. |
| `two_page_resume.pdf` | PDF | Two-page resume with distinct page-level issues: narrow top margin and two-column layout on Page 1; narrow left margin and sparse trailing page on Page 2. |
| `two_column_resume.docx` | DOCX | Explicit two-column Word layout: full-width 1-column header (Section 1, continuous break) followed by a balanced 2-column body (Section 2, `w:cols w:num="2"`). |
| `draft_resume.docx` | DOCX | Flow-format draft containing a layout table and a tracked insertion (`w:ins`). |
| `plain_resume.txt` | TXT | Plain-text resume containing UTF-8 mojibake (`â€”`), a mixed-script Cyrillic-Latin homoglyph token, and an unrecognized heading (`MY SUPERPOWERS`). |
| `pasted_resume.txt` | TXT | Copy-pasted plain-text counterpart of `alex_rivera_resume.pdf` with UTF-8 mojibake (`â€”`) and a Cyrillic-Latin homoglyph (`Exаmple`) for PDF-vs-TXT comparison. |

## Hand-verification commands

Run from the repository root and compare stdout against the committed output
files:

```bash
.venv/bin/python resumexray.py --mode check --input samples/alex_rivera_resume.pdf --format text  # -> samples/check_alex_rivera_resume.txt
.venv/bin/python resumexray.py --mode check --input samples/messy_two_column.pdf --format text    # -> samples/check_messy_two_column.txt
.venv/bin/python resumexray.py --mode check --input samples/messy_two_column.pdf --format json    # -> samples/check_messy_two_column.json
.venv/bin/python resumexray.py --mode check --input samples/two_page_resume.pdf --format text     # -> samples/check_two_page_resume.txt
.venv/bin/python resumexray.py --mode check --input samples/clean_single.pdf --format text        # -> samples/check_clean_single.txt
.venv/bin/python resumexray.py --mode check --input samples/clean_single.pdf --format json        # -> samples/check_clean_single.json
.venv/bin/python resumexray.py --mode check --input samples/two_column_resume.docx --format text  # -> samples/check_two_column_resume.txt
.venv/bin/python resumexray.py --mode check --input samples/draft_resume.docx --format text       # -> samples/check_draft_resume.txt
.venv/bin/python resumexray.py --mode check --input samples/plain_resume.txt --format text        # -> samples/check_plain_resume.txt
.venv/bin/python resumexray.py --mode diff --before samples/draft_resume.docx --after samples/clean_single.pdf --format text  # -> samples/diff_draft_to_clean.txt
.venv/bin/python resumexray.py --mode diff --before samples/draft_resume.docx --after samples/clean_single.pdf --format json  # -> samples/diff_draft_to_clean.json
.venv/bin/python resumexray.py --mode diff --before samples/messy_two_column.pdf --after samples/alex_rivera_resume.pdf --format text
.venv/bin/python resumexray.py --mode diff --before samples/alex_rivera_resume.pdf --after samples/pasted_resume.txt --format text
```
