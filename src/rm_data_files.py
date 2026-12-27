"""Reading one shipped `data/` file, with every failure named rather than raw.

The four `_load_*` families in the pipelines each read a `data/*.json` (or
`.txt`) at run time, parse it, and hand the payload to a validator. Any of
those three steps can fail, and before this module every one of them reached
the caller as a raw Python traceback -- the single failure mode
exit-2 error handling promises does not happen, since each exit-2 case
comes with "a clean stderr message and no traceback".

**One wrapper around the whole load, not one per step**, because the steps fail
with unrelated exception types at unrelated depths: `OSError` from the read,
`json.JSONDecodeError` from the parse, `KeyError`/`TypeError` from indexing a
payload of the wrong shape, and `ValueError` from a validator several frames
down (`rm_trap_catalog.parse_severities` and `parse_enabled` both raise it).
A reader who has hand-edited a data file needs the same answer from all five:
which file, and what is wrong with it.

`DataFileError` deliberately joins the `ConfigError`/`IngestError` family
rather than introducing a new exit code. It funnels through the same top-level
error handler those use, so a broken data file exits 2 for the reason an
unreadable config file does: exit 1 means "a declared check failed", and a
caller has to be able to tell "your resume failed a strict check" from "this
installation is broken".

This module reads the filesystem, so it is a seam: the pure stages take their
data as arguments and open nothing. Only the `_pipeline` modules import it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import rm_paths

#: What the wrapper below converts. Deliberately a NAMED tuple of the four
#: families a malformed data file actually produces, never a bare `Exception`:
#: the block it guards holds nothing but a read, a parse and a validation, and
#: a genuine bug in one of those must still surface as itself rather than be
#: relabeled "your data file is broken". `tests/test_data_file_errors.py` pins that a
#: `RuntimeError` raised inside the block escapes unwrapped.
#:
#: `json.JSONDecodeError` is a `ValueError` subclass and needs no entry of its
#: own; `TypeError` covers indexing a payload that parsed to a list.
_DATA_FAILURES = (OSError, ValueError, KeyError, TypeError)


class DataFileError(Exception):
    """A shipped `data/` file is missing, malformed, or refused by its validator.

    Carries a message naming both the file and the underlying complaint, and
    chains the original exception as `__cause__` for a debugger.
    """


@contextmanager
def reading(name: str) -> Iterator[Path]:
    """Yield the path to shipped data file `name`, naming it in any failure.

    Wraps the whole load -- read, parse and validate -- rather than the read
    alone, which is the point: the validators raise `ValueError` several frames
    below the caller, so a wrapper around `read_text` would miss exactly the
    cases a hand-edited file produces.

    The path is yielded rather than the caller re-deriving it, so the file's
    name appears once at the call site and cannot drift from the name that
    reaches the user in the message.

    Usage::

        with rm_data_files.reading("traps.json") as path:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return parse_severities(payload["checks"])

    Args:
        name: the file's basename within `data/`, as `rm_paths.data_file`
            takes it.

    Yields:
        The resolved path, for the caller to read.

    Raises:
        DataFileError: the block raised anything in `_DATA_FAILURES`. Anything
            else propagates unchanged.
    """
    try:
        yield rm_paths.data_file(name)
    except _DATA_FAILURES as exc:
        # Both halves matter: the wrapper knows WHICH file, and only the
        # original knows WHAT is wrong with it. A message carrying one
        # without the other leaves the reader hunting.
        raise DataFileError(f"shipped data file {name}: {exc}") from exc
