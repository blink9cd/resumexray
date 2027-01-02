# app: ResumeXray desktop inspector app

`app.py` checks, builds, signs, installs, and removes the **ResumeXray** macOS desktop app
powered by `page_app_kit` (`PageAppLive`), and manages its Finder Quick Action. Requires
macOS 14 or newer and Swift 6.0+ command-line tools.

## Usage

Run from the repository root using the project virtual environment:

```bash
.venv/bin/python app/app.py --mode check-manifest
.venv/bin/python app/app.py --mode install-app
.venv/bin/python app/app.py --mode uninstall-app
.venv/bin/python app/app.py --mode install-quick-action
.venv/bin/python app/app.py --mode uninstall-quick-action
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--mode` | (required) | `check-manifest`, `install-app`, `uninstall-app`, `install-quick-action`, or `uninstall-quick-action` |
| `--python` | this interpreter | `install-app`: Python interpreter baked into the app |
| `--signing-config` | `~/.config/swift_gate/signing.toml` | `install-app`: optional signing identity config |
| `--dry-bundle` | none | `install-app`: build and verify the bundle into this folder without installing |

## Signing configuration

A Keychain code-signing identity is optional. When `--signing-config` points to a missing file,
`install-app` falls back to ad-hoc signing (`-`). To sign with a Keychain identity, create a
file outside any git checkout (default `~/.config/swift_gate/signing.toml`) containing:

```toml
identity = "Apple Development: Example (ABCDE12345)"
```

## About-box metadata (optional)

Before compiling, `install-app` checks `~/.config/page_app_kit/about.toml` (falling back
to `~/.config/menubar_kit/about.toml` when absent) without following symlinks. Optional
`credit` (`NSHumanReadableCopyright`) and `build_year` (`CFBundleVersion`) keys stamp the
macOS About panel without storing personal metadata in the repository.

## Finder Quick Action

After running `--mode install-quick-action`, right-click any `.pdf`, `.docx`, or `.txt` file in
Finder and choose **Quick Actions > Inspect with ResumeXray**. If the action is hidden, enable
**Inspect with ResumeXray** under **System Settings > General > Login Items & Extensions >
Finder** (or **Privacy & Security > Extensions > Finder** on macOS 14).

## Actions

The manifest (`resumexray.page-app.json`) declares eight actions handled by
`resumexray_app/resumexray_app.py`:

- `check`: runs offline ATS inspection on a `.pdf`, `.docx`, or `.txt` resume file.
- `diff`: compares a baseline resume against a revised or exported resume.
- `export`: renders a `check` or `diff` report in `markdown`, `json`, or `text` format
  and writes it atomically to a chosen output path (or a private staged temp file).
- `get-settings`: loads local user thresholds, toggleable checks, and any recovery warning.
- `load-sample`: runs `check` or `diff` on any bundled synthetic sample resume or
  comparison pair (DOCX vs. PDF, messy vs. clean PDF, or PDF vs. plain text).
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
