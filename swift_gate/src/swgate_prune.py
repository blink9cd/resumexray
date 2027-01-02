"""Each package's scratch dir names its package; dead or idle dirs are pruned.

Private to ``swift_gate``. Task worktrees are throwaway, so the build folder each one
leaves under the scratch base (a few hundred MB) outlives the package it was built for,
and long-lived worktrees or temp clones that stay on disk can accumulate stale caches
too. :func:`write_marker` records the package's resolved path in its scratch dir and
refreshes the marker's mtime on each run; :func:`prune_dead_scratch` removes a validly
marked sibling whose recorded package no longer exists or whose marker has been idle for
at least :data:`DEFAULT_MAX_IDLE_SECONDS`. :mod:`swgate_scratch` imports the naming rule
from here, so the name a marker is checked against is the name ``scratch_for`` gives.

Entry point assumptions
-----------------------
Both functions are best effort and never raise ``OSError``: a marker that cannot be
written leaves its dir unpruned, which is the state before markers existed, and a
sibling that cannot be read or removed is left for the outside sweep. The base is
opened by path without following a link, then judged from that descriptor (a folder of
the running user's, no group or other write); every sibling and marker is then reached
relative to a held descriptor, never following a link. A sibling is removed only after
it is renamed aside to a tombstone that is proven, by device and inode, to be the very
folder judged, so a folder swapped in after the judgment is never the one removed.
"""

from __future__ import annotations

import contextlib
import hashlib
import math
import os
import secrets
import shutil
import stat
import sys
import time
from pathlib import Path
from typing import Final

#: The marker file inside each package's scratch dir: the resolved package path, UTF-8.
MARKER_NAME: Final[str] = ".swift_gate-package"
#: Longer than any path the OS accepts (macOS PATH_MAX is 1024); longer text is refused.
MARKER_MAX_BYTES: Final[int] = 4096
#: Idle scratch dirs whose marker mtime is at least this old (72 hours) are pruned even
#: while their package still exists.
DEFAULT_MAX_IDLE_SECONDS: Final[float] = 3 * 24 * 3600.0
#: A sibling renamed aside for removal: the prefix plus random hex, never a 16-hex name,
#: so a leftover one (its removal failed) is never judged here; the outside sweep has it.
TOMBSTONE_PREFIX: Final[str] = ".swift_gate-removing-"
_SCRATCH_HASH_CHARS = 16
_TEMP_TOKEN_BYTES = 8
_PRIVATE_FILE_MODE = 0o600
# Group or other write on the base lets someone else rename or plant its entries.
_SHARED_WRITE = stat.S_IWGRP | stat.S_IWOTH


def scratch_name(package_key: str) -> str:
    """The scratch dir name for a resolved package path: its sha256's first 16 hex."""
    digest = hashlib.sha256(package_key.encode("utf-8")).hexdigest()
    return digest[:_SCRATCH_HASH_CHARS]


def write_marker(folder: int, package_key: str) -> None:  # pragma: only-on posix
    """Record *package_key* in the scratch dir open as *folder*, or refresh its mtime.

    When the marker already holds *package_key*, its mtime is touched on the already-open
    ``O_NOFOLLOW`` regular-file descriptor (best effort) so active packages stay fresh
    against the idle-age TTL without a second path lookup. Otherwise, written to a fresh
    temp file (``O_EXCL``, no-follow) and renamed over the marker, both relative to
    *folder*, so a reader never sees half a marker and a link planted at either name is
    replaced, never followed. A failure is dropped, and its temp file removed: an unmarked
    dir is only left unpruned, as every dir was before markers.
    """
    if sys.platform == "win32":  # pragma: only-on win32
        return  # no POSIX no-follow open; swift_gate runs on macOS only
    info = _read_marker_info(folder, refresh_if_matches=package_key)
    if info is not None and info[0] == package_key:
        return
    temp = f"{MARKER_NAME}.{secrets.token_hex(_TEMP_TOKEN_BYTES)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        descriptor = os.open(temp, flags, _PRIVATE_FILE_MODE, dir_fd=folder)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(package_key.encode("utf-8"))
        os.replace(temp, MARKER_NAME, src_dir_fd=folder, dst_dir_fd=folder)
    except OSError:
        with contextlib.suppress(OSError):  # absent when the open itself failed
            os.unlink(temp, dir_fd=folder)


def prune_dead_scratch(
    base: Path,
    *,
    keep: str,
    max_idle_seconds: float | None = DEFAULT_MAX_IDLE_SECONDS,
    now: float | None = None,
) -> int:
    """Remove each sibling under *base* whose package is gone or idle past the TTL.

    *keep* names the running package's own dir, never removed even if its package
    vanished mid-run or its marker is older than *max_idle_seconds*. A validly marked
    sibling goes when :func:`_is_stale_or_dead` holds for it (its recorded package is
    gone, or *max_idle_seconds* is set and its marker's mtime is at least that old
    relative to *now*, defaulting to :func:`time.time`), and then through
    :func:`_remove_judged`. Passing ``None`` for *max_idle_seconds* disables idle-age
    pruning; a non-positive, non-finite, or boolean *max_idle_seconds*, or a non-finite
    or boolean *now*, raises :class:`ValueError`. A live package at or past the idle TTL
    right as another package's run prunes can hit the same transient rename-away failure
    as a recreated package (rebuildable scratch cache only; no symlink or security
    impact). Nothing is pruned where rmtree cannot resist a link swapped in mid-walk, or
    when the base is not a folder of the running user's that no one else may write. Any
    OS error skips that sibling, or the whole prune when the base itself cannot be opened
    or listed; no ``OSError`` is raised.
    """
    if max_idle_seconds is not None:
        max_idle_seconds = _validate_finite_float(
            "max_idle_seconds", max_idle_seconds, positive=True
        )
    if now is not None:
        now = _validate_finite_float("now", now)
    if sys.platform == "win32":  # pragma: only-on win32
        return 0  # swift_gate runs on macOS only
    else:  # pragma: only-on posix
        if not getattr(shutil.rmtree, "avoids_symlink_attacks", False):
            return 0
        try:
            base_fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            return 0
        try:
            if not _is_private_base(base_fd):
                return 0
            current_time = time.time() if now is None else now
            names = _sibling_names(base_fd, keep)
            return sum(
                _prune_one(
                    base_fd,
                    name,
                    max_idle_seconds=max_idle_seconds,
                    now=current_time,
                )
                for name in names
            )
        finally:
            os.close(base_fd)


def _validate_finite_float(name: str, value: float, *, positive: bool = False) -> float:
    """Validate *value* is a finite float (not bool); raise ValueError otherwise."""
    detail = "positive " if positive else ""
    message = f"{name} must be a finite {detail}number or None"
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise ValueError(message) from exc
    if not math.isfinite(numeric) or (positive and numeric <= 0):
        raise ValueError(message)
    return numeric


def _is_private_base(base_fd: int) -> bool:  # pragma: only-on posix
    """True when the open base is the running user's folder, closed to group and other.

    The prepare step judged the base already, but this is a second open by path, so the
    folder now held is judged again before anything in it is removed.
    """
    if sys.platform == "win32":  # pragma: only-on win32
        return False  # no POSIX uid to compare; swift_gate runs on macOS only
    try:
        status = os.fstat(base_fd)
    except OSError:
        return False
    return (
        stat.S_ISDIR(status.st_mode)
        and status.st_uid == os.getuid()
        and not stat.S_IMODE(status.st_mode) & _SHARED_WRITE
    )


def _sibling_names(base_fd: int, keep: str) -> list[str]:  # pragma: only-on posix
    """Every entry in the base but *keep*, sorted; none when the base cannot be listed."""
    try:
        names = os.listdir(base_fd)
    except OSError:
        return []
    return sorted(name for name in names if name != keep)


def _prune_one(
    base_fd: int,
    name: str,
    *,
    max_idle_seconds: float | None,
    now: float,
) -> bool:  # pragma: only-on posix
    """Remove sibling *name* if stale or dead; True only when it was removed whole.

    The sibling's descriptor stays open from the judgment through the removal, so the
    device and inode judged are the ones :func:`_remove_judged` checks the tombstone by.
    """
    opened = _open_own_folder(base_fd, name)
    if opened is None:
        return False
    folder, judged = opened
    try:
        return _is_stale_or_dead(
            folder, name, max_idle_seconds=max_idle_seconds, now=now
        ) and _remove_judged(base_fd, name, judged)
    finally:
        os.close(folder)


def _open_own_folder(
    base_fd: int, name: str
) -> tuple[int, os.stat_result] | None:  # pragma: only-on posix
    """Sibling *name* opened, with its status, if a real folder of the user's own.

    Opened no-follow as a directory, so a link or a file there is refused by the open
    itself; the owner is read from that same descriptor, which the caller closes. None,
    with nothing left open, for anything else.
    """
    if sys.platform == "win32":  # pragma: only-on win32
        return None  # no POSIX no-follow open; swift_gate runs on macOS only
    try:
        folder = os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=base_fd
        )
    except OSError:
        return None
    try:
        status = os.fstat(folder)
    except OSError:
        status = None
    if status is None or status.st_uid != os.getuid():
        os.close(folder)
        return None
    return folder, status


def _is_stale_or_dead(
    folder: int,
    name: str,
    *,
    max_idle_seconds: float | None,
    now: float,
) -> bool:  # pragma: only-on posix
    """True when open *folder* is validly marked for *name* and dead or past idle TTL.

    The hash check means a marker can only ever condemn the folder named for its own
    path: a planted or stale one naming another package keeps the folder. A validly
    marked sibling is eligible when its recorded package is gone or when its marker's
    mtime is at least *max_idle_seconds* older than *now*.
    """
    info = _read_marker_info(folder)
    if info is None:
        return False
    recorded, mtime = info
    if scratch_name(recorded) != name:
        return False
    if _is_gone(recorded):
        return True
    return max_idle_seconds is not None and (now - mtime) >= max_idle_seconds


def _remove_judged(
    base_fd: int, name: str, judged: os.stat_result
) -> bool:  # pragma: only-on posix
    """Rename *name* to a tombstone, prove it is the *judged* folder, then remove it.

    The rename takes the name away first, so a run recreating the package gets a fresh
    dir, and whatever the rename carried is compared by device and inode with the folder
    judged: a different one (swapped in after the judgment) is left as a tombstone and
    never removed here. Any OS error skips this sibling; a tombstone whose removal
    failed is left for the outside sweep, since its name can never hash-match a marker
    here. Between the inode check and rmtree's own open lies a window only a process of
    the same user could use, and only by guessing the tombstone's random name, since
    the base is the user's alone: accepted.
    """
    tomb = f"{TOMBSTONE_PREFIX}{secrets.token_hex(_TEMP_TOKEN_BYTES)}"
    try:
        os.rename(name, tomb, src_dir_fd=base_fd, dst_dir_fd=base_fd)
        moved = os.lstat(tomb, dir_fd=base_fd)
    except OSError:
        return False
    if (moved.st_dev, moved.st_ino) != (judged.st_dev, judged.st_ino):
        # Never renamed back: no exclusive rename exists, so putting it back could
        # replace an empty dir a new run just made at that name. Left as a tombstone,
        # it is never removed here and costs at most a cache the outside sweep clears.
        return False
    try:
        shutil.rmtree(tomb, dir_fd=base_fd)
    except OSError:
        return False  # this sibling only: the run goes on, the outside sweep has it
    return True


def _read_marker_info(
    folder: int, *, refresh_if_matches: str | None = None
) -> tuple[str, float] | None:  # pragma: only-on posix
    """The marker's text and mtime in *folder*: a regular file holding an absolute path.

    Anything else (absent, a link, a folder, unreadable, too long, not UTF-8, relative,
    holding a NUL) is None. ``O_NONBLOCK`` keeps a planted FIFO from stalling the open.
    The mtime is read from the same ``O_NOFOLLOW`` descriptor via ``fstat``, so there is
    no extra race window between reading the marker and judging its idle age. When
    *refresh_if_matches* equals the valid marker text, ``os.utime`` refreshes that same
    open descriptor (best effort) before closing it; the returned mtime is the
    pre-refresh mtime from the initial ``fstat``.
    """
    if sys.platform == "win32":  # pragma: only-on win32
        return None  # no POSIX no-follow open; swift_gate runs on macOS only
    try:
        marker = os.open(
            MARKER_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder
        )
    except OSError:
        return None
    try:
        status = os.fstat(marker)
        if not stat.S_ISREG(status.st_mode):
            return None
        chunks: list[bytes] = []
        remaining = MARKER_MAX_BYTES + 1
        while remaining > 0:
            chunk = os.read(marker, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MARKER_MAX_BYTES:
            return None
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        # No OS path holds a NUL, and the gone-check could not even ask about one.
        if not (os.path.isabs(text) and "\x00" not in text):
            return None
        if refresh_if_matches is not None and text == refresh_if_matches:
            with contextlib.suppress(OSError):
                os.utime(marker)
        return text, status.st_mtime
    except OSError:
        return None
    finally:
        os.close(marker)


def _is_gone(path: str) -> bool:  # pragma: only-on posix
    """True only when *path* is not found; any other error to read it means keep.

    ``ValueError`` (a path the OS cannot even take) means keep too.
    """
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False
