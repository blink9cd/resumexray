# Changelog

Notable changes to this project, newest first.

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
