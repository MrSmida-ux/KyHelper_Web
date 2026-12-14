import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.counts import CountSpec
from core.device import NotFound
from tasks.daily import Job, run_jobs


class FakeLog:
    def info(self, *a): pass
    def warning(self, *a): pass
    def error(self, *a): pass


class FakeDevice:
    def __init__(self):
        self.log = FakeLog()
        self.current_result = None
        self.cancel_event = None

    def check_cancel(self):
        pass

    def notify(self, msg):
        pass

    def begin_job_result(self, result):
        self.current_result = result

    def count_done(self, n=1, name="default"):
        self.current_result.add_completed(n, name)

    def count_unknown(self, n=1, name="default"):
        self.current_result.mark_unknown(n, name)


class RunJobsTests(unittest.TestCase):
    def setUp(self):
        self.dev = FakeDevice()
        self.patches = [
            patch("tasks.daily.dismiss_ads", lambda dev: 0),
            patch("tasks.daily.ensure_home", lambda dev: True),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_partial_after_not_found_not_failure(self):
        def work(dev):
            r = dev.current_result
            r.apply_spec(CountSpec(value=3))
            dev.count_done()
            r.stop("AP 不足")
            raise NotFound("后续页面没出现")

        states = []
        summaries = []
        jobs = [Job("a", "A", work)]
        ok, fail = run_jobs(self.dev, jobs,
                            on_result=lambda j, s, m: states.append(s),
                            on_summary=summaries.append)
        summary = summaries[0]
        self.assertEqual((ok, fail), (1, 0))
        self.assertEqual(states, ["partial"])
        self.assertEqual(summary.results[0].completed, 1)
        self.assertEqual(summary.results[0].status, "partial")

    def test_unknown_counts_as_failure(self):
        def work(dev):
            dev.count_unknown()

        states = []
        ok, fail = run_jobs(self.dev, [Job("u", "U", work)],
                            on_result=lambda j, s, m: states.append(s))
        self.assertEqual((ok, fail), (0, 1))
        self.assertEqual(states, ["unknown"])

    def test_zero_completion_not_found_stays_failure(self):
        def work(dev):
            raise NotFound("完全不认识页面")

        states = []
        ok, fail = run_jobs(self.dev, [Job("f", "F", work)],
                            on_result=lambda j, s, m: states.append(s))
        self.assertEqual((ok, fail), (0, 1))
        self.assertEqual(states, ["fail"])


if __name__ == "__main__":
    unittest.main()
