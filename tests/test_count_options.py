import unittest

from tasks.daily import Job
from tasks.registry import resolved_options


class CountOptionTests(unittest.TestCase):
    def test_count_number_gets_mode_option(self):
        job = Job("a", "A", lambda dev: None, options=[
            {"key": "times", "type": "number", "count_mode": True, "default": [1]},
        ])
        keys = [o["key"] for o in job.options]
        self.assertIn("times_mode", keys)
        mode = next(o for o in job.options if o["key"] == "times_mode")
        self.assertEqual(mode["default"], ["fixed"])
        self.assertTrue(mode["single"])

    def test_non_count_number_does_not_get_mode(self):
        job = Job("maze", "迷宫", lambda dev: None, options=[
            {"key": "rerolls", "type": "number", "min": 1, "max": 30},
        ])
        self.assertEqual([o["key"] for o in job.options], ["rerolls"])

    def test_yice_default_mode_max(self):
        from tasks.yicezhan import COUNT_OPTION
        job = Job("y", "Y", lambda dev, opts: None, options=[COUNT_OPTION])
        mode = next(o for o in job.options if o["key"] == "times_mode")
        self.assertEqual(mode["default"], ["max"])

    def test_saved_mode_is_kept(self):
        job = Job("a", "A", lambda dev, opts: None, options=[
            {"key": "times", "type": "number", "count_mode": True,
             "default": [1], "min": 1, "max": 20},
        ])
        out = resolved_options(job, {"a": {"times": ["7"], "times_mode": ["max"]}})
        self.assertEqual(out["times"], ["7"])
        self.assertEqual(out["times_mode"], ["max"])

    def test_invalid_mode_falls_back_to_default(self):
        job = Job("a", "A", lambda dev, opts: None, options=[
            {"key": "times", "type": "number", "count_mode": True, "default": [1]},
        ])
        out = resolved_options(job, {"a": {"times_mode": ["hack"]}})
        self.assertEqual(out["times_mode"], ["fixed"])


if __name__ == "__main__":
    unittest.main()
