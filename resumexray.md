# resumexray.py

Offline ATS resume forensics inspector and cross-format comparison CLI.

## Prerequisites

- Python 3.12 or newer.
- Runtime packages: `pdfminer.six`, `pypdf`, and `python-docx`.
- Run `--mode selfcheck` first to verify that dependencies and shipped `data/*.json` catalogs are
  present and readable.

## Usage

```text
.venv/bin/python resumexray.py --mode check --input RESUME [--format FORMAT] [--output PATH]
                    [--min-font-size PT] [--min-margin-inches IN]
                    [--config PATH] [--strict]

.venv/bin/python resumexray.py --mode diff --before BEFORE --after AFTER [--format FORMAT]
                    [--output PATH] [--min-font-size PT] [--min-margin-inches IN]
                    [--config PATH]

.venv/bin/python resumexray.py --mode selfcheck [--format FORMAT] [--output PATH]
                    [--config PATH]
```

## Options

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `--mode` | yes | — | Operation mode: `check`, `diff`, or `selfcheck`. |
| `--input` | in `check` | `None` | Path to the resume file (`.pdf`, `.docx`, `.txt`) for `--mode check`. |
| `--before` | in `diff` | `None` | Path to the baseline resume file for `--mode diff`. |
| `--after` | in `diff` | `None` | Path to the revised or exported resume file for `--mode diff`. |
| `--format` | no | `text` (from config) | Output format: `json`, `text`, or `markdown`. |
| `--output` | no | `None` (stdout) | Write rendered report atomically to this file instead of stdout. |
| `--min-font-size` | no | `10.0` (from config) | Minimum body font size in points. |
| `--min-margin-inches` | no | `1.0` (from config) | Minimum page margin in inches. |
| `--config` | no | `None` (auto-discover) | Path to an explicit TOML config or JSON user settings file. Paths ending in `.json` are loaded as user settings (corrupt or invalid JSON warns on stderr and recovers to defaults); all other paths are parsed as strict TOML config files. |
| `--strict` | no | `False` | Exit with code `1` in `--mode check` when any `WARN` or `FAIL` check is violated. |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success (report rendered or selfcheck passed). |
| `1` | `--strict` check found at least one violated `WARN` or `FAIL` finding, or `--mode selfcheck` failed. |
| `2` | Usage, configuration, ingestion, or I/O error. |

## Hand-verification samples

Synthetic sample resumes and committed expected outputs live in `samples/` (see
`samples/README.md`).
