import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks.daily import JOBS
from tasks.registry import resolved_options
from tasks.rescue import JOIN_TIMEOUT_OPTION, REFRESH_WAIT_OPTION, wait_join


class RescueWaitOptionsTests(unittest.TestCase):
    def test_aid_has_custom_refresh_timing_options(self):
        job = next(j for j in JOBS if j.key == "rescue_aid")
        keys = {o["key"] for o in job.options}
        self.assertIn("refresh_wait", keys)
        self.assertIn("join_timeout", keys)
        opts = resolved_options(job, {
            "rescue_aid": {"refresh_wait": ["9"], "join_timeout": ["75"]},
        })
        self.assertEqual(opts["refresh_wait"], ["9"])
        self.assertEqual(opts["join_timeout"], ["75"])

    def test_option_ranges_are_sane(self):
        self.assertEqual(REFRESH_WAIT_OPTION["default"], [4])
        self.assertEqual(JOIN_TIMEOUT_OPTION["default"], [30])
        self.assertLessEqual(JOIN_TIMEOUT_OPTION["max"], 180)


class RescueWaitJoinTests(unittest.TestCase):
    def test_target_after_refresh_returns_without_fixed_sleep(self):
        dev = SimpleNamespace(
            check_cancel=lambda: None,
            tap_img=lambda *a, **k: True,
            log=SimpleNamespace(info=lambda *a: None),
        )
        target = SimpleNamespace(cx=2119, cy=470)
        # 第一次扫描没有，刷新后的第一次扫描立刻有。
        with patch("tasks.rescue.first_join", side_effect=[None, target]) as scan, \
             patch("tasks.rescue.time.sleep") as sleep:
            got = wait_join(dev, seconds=30, refresh_wait=12)
        self.assertIs(got, target)
        self.assertEqual(scan.call_count, 2)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
