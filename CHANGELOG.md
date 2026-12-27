# Changelog

Notable changes to this project, newest first.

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
