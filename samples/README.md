# ResumeXray samples

Synthetic, PII-free hand-verification inputs and committed expected outputs for
`resumexray.py`. Every document uses placeholder data (`Alex Rivera`,
`alex.rivera@example.com`, `555-010-2020`, `Example Corp`).

## Sample inputs

| File | Format | What it demonstrates |
| --- | --- | --- |
| `clean_single.pdf` | PDF | Clean single-column layout with ~1.0 in margins (0.99 in top margin), 11 pt body font, and standard section headings. |
| `messy_two_column.pdf` | PDF | Narrow margins, 8.5 pt body font, interleaved two-column layout, and an unrecognized heading (`MY SUPERPOWERS`). |
| `draft_resume.docx` | DOCX | Flow-format draft containing a layout table and a tracked insertion (`w:ins`). |

## Hand-verification commands

Run from the repository root and compare stdout against the committed output
files:

```bash
.venv/bin/python resumexray.py --mode check --input samples/messy_two_column.pdf --format text    # -> samples/check_messy_two_column.txt
.venv/bin/python resumexray.py --mode check --input samples/messy_two_column.pdf --format json    # -> samples/check_messy_two_column.json
.venv/bin/python resumexray.py --mode check --input samples/clean_single.pdf --format text        # -> samples/check_clean_single.txt
.venv/bin/python resumexray.py --mode check --input samples/clean_single.pdf --format json        # -> samples/check_clean_single.json
.venv/bin/python resumexray.py --mode check --input samples/draft_resume.docx --format text       # -> samples/check_draft_resume.txt
.venv/bin/python resumexray.py --mode diff --before samples/draft_resume.docx --after samples/clean_single.pdf --format text  # -> samples/diff_draft_to_clean.txt
.venv/bin/python resumexray.py --mode diff --before samples/draft_resume.docx --after samples/clean_single.pdf --format json  # -> samples/diff_draft_to_clean.json
```
