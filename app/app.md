# app: ResumeXray desktop inspector app

`app.py` checks, builds, signs, installs, and removes the **ResumeXray** macOS desktop app
powered by `page_app_kit` (`PageAppLive`), and manages its Finder Quick Action.

## Usage

```bash
python app.py --mode check-manifest
python app.py --mode install-app
python app.py --mode uninstall-app
python app.py --mode install-quick-action
python app.py --mode uninstall-quick-action
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--mode` | (required) | `check-manifest`, `install-app`, `uninstall-app`, `install-quick-action`, or `uninstall-quick-action` |
| `--python` | this interpreter | `install-app`: Python interpreter baked into the app |
| `--signing-config` | `~/.config/swift_gate/signing.toml` | `install-app`: signing identity config |
| `--dry-bundle` | none | `install-app`: build and verify the bundle into this folder without installing |

## Actions

The manifest (`resumexray.page-app.json`) declares eight actions handled by
`resumexray_app/resumexray_app.py`:

- `check`: runs offline ATS inspection on a `.pdf`, `.docx`, or `.txt` resume file.
- `diff`: compares a baseline resume against a revised or exported resume.
- `export`: renders a `check` or `diff` report in `markdown`, `json`, or `text` format
  and writes it atomically to a chosen output path (or a private staged temp file).
- `get-settings`: loads local user thresholds, toggleable checks, and any recovery warning.
- `load-sample`: runs the standard `check` pipeline on the bundled messy sample resume.
- `save-settings`: validates and atomically persists user thresholds and disabled checks.
- `selfcheck`: verifies Python runtime, dependencies, and shipped data catalogs (also
  wired to `App > Preflight / Doctor…`).
- `strip-metadata`: strips removable document metadata from a `.pdf` or `.docx` resume
  into a private staged copy.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Completed cleanly. |
| 1 | A build, sign, install, or uninstall step failed. |
| 2 | Usage error, missing kit, or refused manifest/install. |
