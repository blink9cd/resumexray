"""Grouped suite: idle scratch dirs past the TTL are pruned, and active markers refresh.

Companion to :mod:`test_scratch_prune`. Long-lived worktrees and temporary clones that
stay on disk keep their package path alive, so dead-package pruning alone cannot reclaim
their build caches. Every run refreshes an existing marker's mtime, and a validly marked
sibling idle for at least :data:`swgate_prune.DEFAULT_MAX_IDLE_SECONDS` is pruned.
"""

from __future__ import annotations

import errno
import os
import sys
import unittest
from pathlib import Path
from typing import Final
from unittest import mock

import test_cli
import test_scratch_prune
from _fixtures import StagedRunner, write

import swgate_prune
import swgate_stages

MARKER: Final[str] = swgate_prune.MARKER_NAME
TOMB: Final[str] = swgate_prune.TOMBSTONE_PREFIX
_BASE_TIME: Final[float] = 1_700_000_000.0


class MarkerRefreshTests(test_scratch_prune._PruneCase):
    """write_marker refreshes an existing matching marker's mtime on its open fd."""

    def prepare(self, package: Path) -> Path:
        """Prepare *package*'s scratch dir with its marker; the dir."""
        scratch, key = swgate_stages.scratch_and_key(package, self.base)
        swgate_stages.prepare_scratch(scratch, self.base, package_key=key)
        return scratch

    def test_a_right_marker_has_its_mtime_refreshed(self) -> None:
        scratch = self.sibling(self.live)
        os.utime(scratch / MARKER, (_BASE_TIME, _BASE_TIME))
        before = (scratch / MARKER).stat().st_ino
        self.prepare(self.live)
        after = (scratch / MARKER).stat()
        self.assertEqual(after.st_ino, before)
        self.assertGreater(after.st_mtime, _BASE_TIME)

    def test_a_marker_touch_error_is_ignored(self) -> None:
        scratch = self.sibling(self.live)
        os.utime(scratch / MARKER, (_BASE_TIME, _BASE_TIME))
        before_ino = (scratch / MARKER).stat().st_ino
        denied = OSError(errno.EPERM, "Operation not permitted")
        with mock.patch.object(swgate_prune.os, "utime", side_effect=denied) as utime:
            self.prepare(self.live)
        utime.assert_called_once()
        (target_arg,) = utime.call_args.args
        self.assertIsInstance(target_arg, int)
        after = (scratch / MARKER).stat()
        self.assertEqual(after.st_ino, before_ino)
        self.assertEqual(after.st_mtime, _BASE_TIME)
        self.assertEqual((scratch / MARKER).read_text(encoding="utf-8"), str(self.live))

    def test_a_linked_marker_is_replaced_without_touching_target_mtime(self) -> None:
        target = write(self.root / "target-marker", str(self.live))
        os.utime(target, (_BASE_TIME, _BASE_TIME))
        scratch = swgate_stages.scratch_for(self.live, self.base)
        scratch.mkdir(mode=0o700)
        (scratch / MARKER).symlink_to(target)
        self.prepare(self.live)
        self.assertFalse((scratch / MARKER).is_symlink())
        self.assertEqual((scratch / MARKER).read_text(encoding="utf-8"), str(self.live))
        self.assertEqual(target.stat().st_mtime, _BASE_TIME)


class IdleTtlPruneTests(test_scratch_prune._PruneCase):
    """Validly marked siblings idle at or past max_idle_seconds are pruned."""

    def test_an_idle_live_sibling_at_or_past_ttl_is_pruned(self) -> None:
        live = self.sibling(self.live)
        os.utime(live / MARKER, (_BASE_TIME, _BASE_TIME))
        ttl = swgate_prune.DEFAULT_MAX_IDLE_SECONDS
        self.assertEqual(ttl, 3 * 24 * 3600.0)
        self.assertEqual(
            swgate_prune.prune_dead_scratch(
                self.base, keep="", now=_BASE_TIME + ttl - 1.0
            ),
            0,
        )
        self.assertTrue(live.is_dir())
        self.assertEqual(
            swgate_prune.prune_dead_scratch(self.base, keep="", now=_BASE_TIME + ttl),
            1,
        )
        self.assertFalse(live.exists())

    def test_idle_ttl_disabled_when_none(self) -> None:
        live = self.sibling(self.live)
        os.utime(live / MARKER, (_BASE_TIME, _BASE_TIME))
        removed = swgate_prune.prune_dead_scratch(
            self.base, keep="", max_idle_seconds=None, now=_BASE_TIME + 365 * 86400.0
        )
        self.assertEqual(removed, 0)
        self.assertTrue(live.is_dir())

    def test_keep_dir_is_never_pruned_even_when_idle(self) -> None:
        live = self.sibling(self.live)
        os.utime(live / MARKER, (_BASE_TIME, _BASE_TIME))
        removed = swgate_prune.prune_dead_scratch(
            self.base,
            keep=live.name,
            now=_BASE_TIME + swgate_prune.DEFAULT_MAX_IDLE_SECONDS + 100.0,
        )
        self.assertEqual(removed, 0)
        self.assertTrue(live.is_dir())

    def test_unmarked_or_mismatched_old_sibling_is_kept(self) -> None:
        unmarked = swgate_stages.scratch_for(self.root / "unmarked", self.base)
        write(unmarked / "out" / "build.o", "object")
        mismatched = self.sibling(self.live, marker=str(self.root / "other"))
        os.utime(mismatched / MARKER, (_BASE_TIME, _BASE_TIME))
        removed = swgate_prune.prune_dead_scratch(
            self.base,
            keep="",
            now=_BASE_TIME + swgate_prune.DEFAULT_MAX_IDLE_SECONDS + 100.0,
        )
        self.assertEqual(removed, 0)
        self.assertTrue(unmarked.is_dir())
        self.assertTrue(mismatched.is_dir())

    def test_non_positive_or_invalid_max_idle_seconds_is_refused(self) -> None:
        bad_values: tuple[float | int | bool, ...] = (
            0.0,
            -1.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            10**400,
            True,
            False,
        )
        for bad in bad_values:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                swgate_prune.prune_dead_scratch(
                    self.base, keep="", max_idle_seconds=bad
                )

    def test_invalid_now_is_refused_and_future_mtime_is_kept(self) -> None:
        bad_values: tuple[float | int | bool, ...] = (
            float("nan"),
            float("inf"),
            float("-inf"),
            10**400,
            True,
            False,
        )
        for bad in bad_values:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                swgate_prune.prune_dead_scratch(self.base, keep="", now=bad)
        live = self.sibling(self.live)
        os.utime(live / MARKER, (_BASE_TIME + 3600.0, _BASE_TIME + 3600.0))
        removed = swgate_prune.prune_dead_scratch(self.base, keep="", now=_BASE_TIME)
        self.assertEqual(removed, 0)
        self.assertTrue(live.is_dir())

    def test_unstatable_recorded_path_past_ttl_is_pruned(self) -> None:
        live = self.sibling(self.live)
        os.utime(live / MARKER, (_BASE_TIME, _BASE_TIME))
        denied = PermissionError(errno.EACCES, "Permission denied")
        real_lstat = os.lstat
        checked: list[object] = []

        def fake_lstat(path: object, **kwargs: object) -> os.stat_result:
            checked.append(path)
            if path == str(self.live):
                raise denied
            return real_lstat(path, **kwargs)  # type: ignore[arg-type]  # os.lstat's own

        with mock.patch.object(swgate_prune.os, "lstat", side_effect=fake_lstat):
            removed = swgate_prune.prune_dead_scratch(
                self.base,
                keep="",
                now=_BASE_TIME + swgate_prune.DEFAULT_MAX_IDLE_SECONDS,
            )
        self.assertIn(str(self.live), checked)
        self.assertEqual(removed, 1)
        self.assertFalse(live.exists())

    def test_old_tombstone_past_ttl_is_never_pruned(self) -> None:
        tomb = self.base / f"{TOMB}deadbeef"
        write(tomb / MARKER, str(self.live))
        os.utime(tomb / MARKER, (_BASE_TIME, _BASE_TIME))
        removed = swgate_prune.prune_dead_scratch(
            self.base,
            keep="",
            now=_BASE_TIME + swgate_prune.DEFAULT_MAX_IDLE_SECONDS + 100.0,
        )
        self.assertEqual(removed, 0)
        self.assertTrue(tomb.is_dir())


@unittest.skipIf(sys.platform == "win32", "descriptor-relative folders are under test")
class RunIdlePruneTests(test_cli._CliCase):
    """Through main(): an idle live sibling is pruned and the running dir refreshes."""

    def test_run_prunes_idle_live_sibling_and_refreshes_own_marker(self) -> None:
        other_pkg = self.root / "idle-live-pkg"
        other_pkg.mkdir()
        idle = swgate_stages.scratch_for(other_pkg, self.base)
        write(idle / "out" / "build.o", "object")
        write(idle / MARKER, str(other_pkg))
        os.utime(idle / MARKER, (_BASE_TIME, _BASE_TIME))

        own = swgate_stages.scratch_for(self.pkg, self.base)
        own.mkdir(mode=0o700)
        write(own / MARKER, str(self.pkg))
        os.utime(own / MARKER, (_BASE_TIME, _BASE_TIME))

        code, out, _ = self.main([], StagedRunner(), home=self.root)
        self.assertNotEqual(code, 2, out)
        self.assertFalse(idle.exists())
        self.assertTrue(own.is_dir())
        self.assertGreater((own / MARKER).stat().st_mtime, _BASE_TIME)


if __name__ == "__main__":  # pragma: no cover - direct-run entry point
    unittest.main()
