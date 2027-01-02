# Changelog

Notable changes to this project, newest first.

## 0.1.3 - 2027-01-02

### Improved

- Promoted the desktop workspace tab bar (`Findings`, `Original`, `Parser View`, and
  `Typography, Links & Metadata`) to full width above the two-column layout so the
  severity filter pills and active view align cleanly with the Scan Verdict card, while
  preserving natural reading and keyboard tab order on narrow viewports.
- Added DOM file drag-and-drop handling with a visual drag-over overlay and dashed
  welcome drop cue so dragging PDF, DOCX, or TXT files works consistently across desktop
  hosts, including Windows WebView2.

### Fixed

- Stamped ResumeXray's app version (`0.1.3`) and optional user-local About-box metadata
  (`credit` and `build_year` from `about.toml`) into the macOS `.app` bundle's
  `Info.plist`.
- Preserved pre-existing `window.pageApp` host callbacks (`postDroppedFiles`) during
  bridge initialization, normalized `drop-rejected` banner formatting when a host omits
  a filename or includes trailing periods, and gated the `Preflight / Doctor` menu
  action while the Settings modal is open.
- Deduplicated repeated ZIP member names in DOCX SmartArt/footnote/endnote extraction to
  prevent duplicate-member amplification, and escaped Markdown inline syntax
  (`` ` ``, `[`, `]`, `<`) inside exported `.md` report table cells.

## 0.1.2 - 2026-12-29

### Fixed

- Fixed `contact_block_complete` false failures when a phone number shares a row with a date
  range (`YYYY - YYYY`), and trimmed trailing sentence periods from `_EMAIL` matches.
- Eliminated `stat()`-to-`open()` TOCTOU races across all PDF readers, metadata stripping,
  and `guard_zip` by opening files non-blockingly and validating via `fstat`, and reused a
  single guarded snapshot across the PDF pipeline and DOCX zip reads.
- Eliminated quadratic backtracking in `_ANSI_ESCAPE` and added a hop-count cap to
  `safe_resolve1`, cycle/node caps in PDF annotation stripping, DOCX table/text size caps,
  and `RecursionError` handling when loading `settings.json`.
- Fixed Markdown injection in exported `.md` reports by escaping and flattening untrusted
  hidden text, link, and metadata values.
- Hardened desktop staging (`is_safe_staging_dir` and `sweep_stale_staging`) against Windows
  junctions and symlinked children, sanitized Windows-invalid characters and reserved device
  names in suggested filenames, and rejected non-finite `NaN`/`Infinity` JSON tokens in the
  desktop bridge.
- Fixed CLI `--mode selfcheck` so missing or corrupt `data/rule_basis.json` reports failure
  with exit 1 instead of aborting with exit 2, removed dead subcommand sections from
  `data/rule_basis.json`, and reported plain-text `layout_tables` and `image_only_page` as
  `N/A`.
- Fixed desktop UI bridge timeouts on interactive Open/Save dialogs, preserved non-cancelable
  in-flight tracking across `resetToWelcome`, and polished pluralization, small-number unit
  formatting, BOM handling, and X-Ray legends.
- Cleaned up standalone export packaging and documentation.

## 0.1.1 - 2026-12-27

### Fixed

- Bounded `_EMAIL` regex with a negative lookbehind to prevent quadratic backtracking on long
  non-email runs.
- Added streaming `expat` `DOCTYPE`/`ENTITY` rejection across all `.xml`/`.rels` members in
  `guard_zip`, a compressed DOCX archive size cap (`MAX_DOCX_BYTES`), and `O_NONBLOCK` +
  `S_ISREG` non-regular file guards across format detection, DOCX zip guarding, and PDF size
  guarding.
- Added cycle-detecting `safe_resolve1` across all PDF indirect object resolution call sites.
- Fixed standalone `.venv/bin/python` usage, working-directory clarity, signing configuration
  docs, Finder Quick Action enablement notes, and sample output mappings across README and
  companion docs.
- Fixed US spelling, removed stale references in `data/rule_basis.json`, removed em dashes
  from README and UI copy, and removed stale internal history comments.

## 0.1.0 - 2026-12-27

### Added

- Standalone offline ATS resume forensics engine (`resumexray.py`) supporting `--mode check`,
  `--mode diff`, and `--mode selfcheck` for `.pdf`, `.docx`, and `.txt` resumes, with
  `text`, `markdown`, and `json` report renderers.
- macOS desktop inspector app (`app/app.py` + `app/resumexray_app/` + `app/web/`) powered by
  `page_app_kit`, featuring drag-and-drop inspection, Finder Quick Action
  (**Inspect with ResumeXray**), side-by-side parser and comparison views, local settings
  persistence, and report export.
- Synthetic hand-verification sample resumes and expected reports under `samples/` and
  `app/samples/`.
