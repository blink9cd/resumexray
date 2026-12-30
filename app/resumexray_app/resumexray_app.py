#!/usr/bin/env python3
"""Backend CLI bridge for ResumeXray's PageAppLive desktop actions.

Reads one JSON request file (capped at 64 KiB, refusing symlinks and non-regular
files), dispatches the named action (``check``, ``diff``, ``export``,
``get-settings``, ``load-sample``, ``save-settings``, ``selfcheck``, or
``strip-metadata``), and prints one schema-1 JSON reply envelope to stdout.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import stat
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

_HERE = Path(__file__).resolve().parent
_PROJECT = _HERE.parents[1]
for _path in (str(_HERE / "src"), str(_PROJECT)):
    if _path not in sys.path:  # pragma: no cover - idempotent bootstrap insert
        sys.path.insert(0, _path)

# Resolve the vendored stdio_utf8 library at one fixed place under the project root.
sys.path.append(str(_PROJECT / "stdio_utf8"))

import rma_actions  # noqa: E402 - sibling src/ inserted above
import stdio_utf8  # noqa: E402 - resolved via bounded sys.path search above
from src.rm_cli import CleanDefaultsHelpFormatter  # noqa: E402 - project root above

#: Maximum JSON request file size accepted (64 KiB).
MAX_REQUEST_BYTES: Final = 64 * 1024
#: Chunk size for bounded request reads.
_READ_CHUNK_BYTES: Final = 16 * 1024

EPILOG: Final = (
    "Prerequisites: Python 3.12+ with ResumeXray dependencies installed, and a JSON"
    " request file written by the PageAppLive host. Always prints one schema-1 JSON"
    " reply envelope to stdout and exits 0 when an answer was produced."
)


def build_parser() -> argparse.ArgumentParser:
    """Build the named-options CLI parser for the PageAppLive backend bridge."""
    parser = stdio_utf8.EscapingArgumentParser(
        description="Run one ResumeXray PageAppLive backend action.",
        epilog=EPILOG,
        formatter_class=CleanDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--action",
        required=True,
        choices=sorted(rma_actions.ACTIONS),
        help="the declared action to execute",
    )
    parser.add_argument(
        "--request",
        required=True,
        type=Path,
        help="path to the JSON request file",
    )
    parser.add_argument(
        "--settings-path",
        type=Path,
        default=None,
        help="optional override path for the user settings JSON file",
    )
    return parser


def _reject_non_finite(token: str) -> object:
    """Reject non-standard JSON tokens (`NaN`, `Infinity`, `-Infinity`)."""
    raise ValueError(f"non-finite JSON constant not allowed: {token}")


def _read_request(path: Path) -> dict[str, object]:
    """Read and parse a regular non-symlinked JSON object file up to MAX_REQUEST_BYTES."""
    if path.is_symlink():
        raise rma_actions.BadRequest("cannot open request file: symbolic link refused")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOCTTY", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise rma_actions.BadRequest(
            f"cannot open request file: {exc.strerror or exc}"
        ) from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise rma_actions.BadRequest(
                f"request file is not a regular file (errno {errno.EINVAL})"
            )
        chunks: list[bytes] = []
        remaining = MAX_REQUEST_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    if len(raw) > MAX_REQUEST_BYTES:
        raise rma_actions.BadRequest("request file exceeds 64 KiB")
    try:
        parsed = json.loads(raw.decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise rma_actions.BadRequest(f"invalid JSON request: {exc}") from exc
    if not isinstance(parsed, dict):
        raise rma_actions.BadRequest("request body must be a JSON object")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run the requested action, and print its JSON envelope."""
    stdio_utf8.force_utf8_streams(sys.stdout, sys.stderr)
    args = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        body = _read_request(args.request)
        reply = rma_actions.dispatch_action(
            args.action, body, settings_path=args.settings_path
        )
    except rma_actions.BadRequest as exc:
        reply = rma_actions.error_reply(str(exc), "bad_request")
    try:
        encoded = json.dumps(reply, sort_keys=True, allow_nan=False)
    except ValueError as exc:
        encoded = json.dumps(
            rma_actions.error_reply(f"invalid reply value: {exc}", "internal_error"),
            sort_keys=True,
            allow_nan=False,
        )
    print(encoded, flush=True)
    return 0


if __name__ == "__main__":  # pragma: no cover - direct CLI entry point
    raise SystemExit(main())
