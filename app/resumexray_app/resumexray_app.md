# resumexray_app: PageAppLive backend bridge

`resumexray_app.py` is the JSON-in / JSON-out backend action dispatcher invoked by the
ResumeXray `PageAppLive` desktop host. It reads one regular, non-symlinked JSON request
file (capped at 64 KiB), dispatches the named action, and prints one schema-1 JSON reply
envelope to stdout.

## Usage

```bash
../../.venv/bin/python resumexray_app.py --action selfcheck --request samples/selfcheck.request.json
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--action` | (required) | Action to execute: `check`, `diff`, `export`, `get-settings`, `load-sample`, `save-settings`, `selfcheck`, or `strip-metadata` |
| `--request` | (required) | Path to the JSON request object file |
| `--settings-path` | platform user config | Optional override path for the user settings JSON file |

## Environment variables

| Variable | Meaning |
| --- | --- |
| `RESUMEXRAY_SETTINGS_PATH` | Optional override path for the user settings JSON file when `--settings-path` is not passed |

## Reply envelope

Every action prints one JSON object with `"schema": 1`:

- Success: `{"schema": 1, "ok": true, "data": ...}`
- Failure: `{"schema": 1, "ok": false, "error": "<message>", "code": "<error_code>"}`

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | One schema-1 JSON reply envelope was printed to stdout. |
| 2 | Command-line argument parsing failed. |
