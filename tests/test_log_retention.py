from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.log import (
    DEFAULT_RETENTION_DAYS,
    LogCleaner,
    _retention_days,
    cleanup_old_logs,
)

NOW = 1_800_000_000.0
DAY = 86400.0


class LogRetentionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="kyhelper-log-retention-")
        self.root = Path(self._tmp.name)
        self.logs = self.root / "logs"
        (self.logs / "fails").mkdir(parents=True)
        (self.logs / "shots").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_file(self, relative: str, age_days: float, data: bytes = b"abc") -> Path:
        path = self.logs / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        stamp = NOW - age_days * DAY
        os.utime(path, (stamp, stamp))
        return path

    def test_deletes_only_files_older_than_seven_days(self) -> None:
        old_log = self.make_file("run_old.log", 8, b"12345")
        old_shot = self.make_file("fails/old.png", 30, b"1234567")
        fresh = self.make_file("run_fresh.log", 6)
        boundary = self.make_file("shots/exact_7_days.png", 7)

        result = cleanup_old_logs(self.logs, 7, now=NOW)

        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["bytes"], 12)
        self.assertEqual(result["failed"], 0)
        self.assertFalse(old_log.exists())
        self.assertFalse(old_shot.exists())
        self.assertTrue(fresh.exists())
        self.assertTrue(boundary.exists())
        self.assertTrue((self.logs / "fails").is_dir())
        self.assertTrue((self.logs / "shots").is_dir())

    def test_active_file_is_protected_even_when_old(self) -> None:
        current = self.make_file("run_current.log", 100)
        stale = self.make_file("run_stale.log", 100)

        result = cleanup_old_logs(self.logs, 7, now=NOW, active_files=[current])

        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["skipped_active"], 1)
        self.assertTrue(current.exists())
        self.assertFalse(stale.exists())

    def test_zero_or_negative_disables_cleanup(self) -> None:
        old = self.make_file("run_old.log", 100)
        for days in (0, -1):
            result = cleanup_old_logs(self.logs, days, now=NOW)
            self.assertFalse(result["enabled"])
            self.assertEqual(result["deleted"], 0)
            self.assertTrue(old.exists())

    def test_invalid_config_uses_seven_days(self) -> None:
        self.assertEqual(_retention_days("bad"), DEFAULT_RETENTION_DAYS)
        self.assertEqual(_retention_days(None), DEFAULT_RETENTION_DAYS)
        self.assertEqual(_retention_days("3.5"), 3.5)

    def test_delete_failure_is_counted_not_raised(self) -> None:
        old = self.make_file("locked.log", 8)
        with patch.object(Path, "unlink", side_effect=OSError("in use")):
            result = cleanup_old_logs(self.logs, 7, now=NOW)
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertTrue(old.exists())

    def test_missing_directory_is_noop(self) -> None:
        result = cleanup_old_logs(self.root / "missing", 7, now=NOW)
        self.assertEqual(result["deleted"], 0)
        self.assertTrue(result["enabled"])

    def test_cleaner_thread_stops(self) -> None:
        import logging
        cleaner = LogCleaner(logging.getLogger("test-log-retention"), self.logs, 7)
        cleaner.start()
        thread = cleaner._thread
        self.assertIsNotNone(thread)
        self.assertTrue(thread.daemon)
        cleaner.stop()
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
