# ResumeXray

**No fake 73% ATS score. No paywall. No upload. Built for what online checkers and LLMs cannot do natively.**

ResumeXray is an offline, file-level ATS resume forensics engine and desktop inspector for
`.pdf`, `.docx`, and `.txt` resumes. Online ATS checkers upload your personal information to a
cloud server and return arbitrary match percentages, while LLMs only see flattened text or
rendered page images and cannot measure what real document parsers extract from the binary file.
ResumeXray inspects PDF content streams, glyph geometry, and DOCX XML directly on your machine
to surface dual-engine extraction divergence (`pdfminer.six` vs. `pypdf`), multi-column
reading-order scrambling, hidden or off-page text, DOCX text boxes and layout tables, measured
margins and font sizes, file size and filename hygiene, and leaked document metadata, with zero
network code.

## How ResumeXray compares

| Capability | Commercial Checkers (Jobscan, Enhancv, etc.) | General LLMs (ChatGPT, Claude, etc.) | OpenResume | ResumeXray |
| --- | --- | --- | --- | --- |
| **Offline, zero upload** | Uploads resume PII to cloud | Uploads resume PII to cloud | Browser client-side | Native local app, zero network code |
| **Deterministic scoring** | Arbitrary "% match" + paywalled fixes | Non-deterministic prose feedback | Extraction preview only | Exact `Fail` / `Warn` / `Info` / `Pass` / `N/A` + provenance |
| **Binary file-level forensics** | Mostly text/keyword matching | Cannot inspect raw PDF streams, glyph boxes, or DOCX XML natively | Single-column text only | Dual-engine diff, PDF geometry, X-Ray overlay, hidden text, DOCX XML, metadata strip |
| **DOCX vs. PDF export diff** | No | No deterministic parser-level diff | No | Built-in Compare mode with word-loss deltas |

## Screenshots

*All screenshots use the synthetic sample resumes shipped under `samples/` (no real PII).*

### Findings and evidence jump

![ResumeXray Findings view showing Fail, Warn, Pass, and N/A verdicts with Inspect jumps](docs/findings.webp)

### X-Ray Per-Page Overlay

![ResumeXray X-Ray Overlay highlighting per-page narrow margins, column splits, and metadata strip](docs/xray-overlay.webp)

### Side-by-Side Parser View

![ResumeXray Side-by-Side Parser View comparing pdfminer.six and pypdf extracted text with Autofill Preview](docs/side-by-side.webp)

### Compare Mode (DOCX vs. PDF)

![ResumeXray Compare Mode diffing draft_resume.docx against clean_single.pdf with check movement and format-only separation](docs/compare-mode.webp)

## Privacy boundary

ResumeXray is strictly offline and local-only:

- Zero network calls, telemetry, cloud APIs, or hosted LLMs.
- Resume files are read directly from disk and never leave your machine.
- Local settings are stored atomically with restrictive permissions (`0600` on POSIX) in your
  user configuration directory.

## What ResumeXray measures vs. cannot measure

**Measures (38 deterministic file-level and structural checks):**

- Dual-engine text extraction fidelity (`pdfminer.six` vs. `pypdf`) and reading-order fidelity.
- Structural parsing traps: image-only pages, multi-column text scrambling, PDF structure
  tags, PDF interactive form-field text, rotated or landscape page orientation, background-fill
  text, microtext, off-page text, mixed-script tokens, invisible Unicode characters and
  mojibake, DOCX layout tables, DOCX multi-column sections, DOCX text boxes, and DOCX SmartArt,
  footnotes, and endnotes.
- Measured typography and page geometry: body font size, page margins, page count, sparse
  trailing pages, and interactive per-page X-Ray overlays highlighting margin violations,
  column splits, and trapped elements on every PDF page.
- File-size limits (2 MB warn / 5 MB fail) and filename hygiene checks.
- Document metadata and tracked-change residue in PDF/DOCX headers, plus one-click metadata
  stripping to save a clean copy directly from the app.
- Cross-version and cross-format before/after comparisons (`diff`) across DOCX vs. PDF,
  messy vs. clean PDF, and PDF vs. plain text, distinguishing genuine regressions from
  format-only differences.

**Cannot measure:**

- Recruiter judgment, writing quality, role fit, or proprietary employer-specific ATS ranking
  algorithms.
- PDF graphics-state opacity (`ExtGState` alpha) or invisible text rendering mode (`3 Tr`),
  which `pdfminer.six` does not expose per glyph.

## Requirements

- Python 3.12 or newer (`requires-python = ">=3.12"`).
- Runtime packages: `pdfminer.six`, `pypdf`, and `python-docx`.
- For the optional macOS desktop app: macOS 14 or newer, Xcode command-line tools (`swift`),
  Inkscape (to render icons from SVG), and an optional code-signing identity in your keychain
  (falls back to ad-hoc signing when absent).

## Install

Create a virtual environment and install the pinned runtime dependencies so you can run
ResumeXray from this checkout:

```bash
python3.12 -m venv .venv
.venv/bin/pip install .
```

Verify the environment and shipped data catalogs:

```bash
.venv/bin/python resumexray.py --mode selfcheck
```

## macOS desktop app and Finder Quick Action

On macOS, `app/app.py` builds, signs, and installs **ResumeXray.app** (`~/Applications/ResumeXray.app`)
using the vendored `page_app_kit` desktop shell:

```bash
.venv/bin/python app/app.py --mode check-manifest
.venv/bin/python app/app.py --mode install-app
.venv/bin/python app/app.py --mode install-quick-action
```

Once installed:

- Open `~/Applications/ResumeXray.app`, then drag and drop any `.pdf`, `.docx`, or `.txt` resume
  onto the ResumeXray window or Dock icon, or choose a sample tile under **Try a sample** to
  explore the inspector immediately.
- Right-click any resume in Finder and choose **Quick Actions > Inspect with ResumeXray**. If it
  does not appear, enable **Inspect with ResumeXray** under **System Settings > General > Login
  Items & Extensions > Finder** (or **Privacy & Security > Extensions > Finder** on macOS 14).
- Jump straight from any finding to its evidence (**Inspect**), view **Side-by-Side** dual-engine
  extraction diffs (`pdfminer.six` vs. `pypdf`), copy raw extracted text, preview portal autofill
  fields, strip leaked PDF/DOCX metadata in one click, compare two versions (`draft.docx` vs.
  `exported.pdf`), tune thresholds in Settings, and export reports in Markdown, JSON, or plain
  text.

See [app/app.md](app/app.md) for install options, signing configuration, and removal commands.

## CLI usage

Inspect a single resume:

```bash
.venv/bin/python resumexray.py --mode check --input path/to/resume.pdf --format text
.venv/bin/python resumexray.py --mode check --input path/to/resume.pdf --format markdown --output report.md
.venv/bin/python resumexray.py --mode check --input path/to/resume.pdf --format json --strict
```

Compare a baseline resume against a revised or exported version:

```bash
.venv/bin/python resumexray.py --mode diff --before draft.docx --after final.pdf --format text
.venv/bin/python resumexray.py --mode diff --before draft.docx --after final.pdf --format markdown --output diff.md
```

Full CLI options, exit codes, and hand-verification samples are documented in
[resumexray.md](resumexray.md) and [samples/README.md](samples/README.md).
