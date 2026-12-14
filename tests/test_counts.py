import unittest

from core.counts import CountSpec, TaskResult


class CountSpecTests(unittest.TestCase):
    def test_legacy_number_means_fixed(self):
        spec = CountSpec.from_options({"times": ["3"]})
        self.assertEqual(spec.mode, "fixed")
        self.assertEqual(spec.target, 3)

    def test_max_number_is_safety_cap(self):
        spec = CountSpec.from_options({"times": ["5"], "count_mode": "max"})
        self.assertEqual(spec.mode, "max")
        self.assertEqual(spec.target, 5)
        self.assertTrue(spec.target_is_limit)

    def test_minimum(self):
        spec = CountSpec.from_options({"rounds": "2", "count_mode": "最少"})
        self.assertEqual(spec.mode, "min")
        self.assertEqual(spec.target, 2)

    def test_list_fixed_mode_does_not_fall_back_to_max(self):
        # 面板 resolved_options 的真实形状是单元素列表。
        spec = CountSpec.from_options(
            {"times": ["1"], "times_mode": ["fixed"]},
            default=12, default_mode="max", cap=12)
        self.assertEqual(spec.mode, "fixed")
        self.assertEqual(spec.target, 1)
        self.assertFalse(spec.target_is_limit)
        self.assertEqual(spec.describe(), "指定 1 次")

    def test_list_max_mode_still_uses_value_as_cap(self):
        spec = CountSpec.from_options(
            {"times": ["12"], "times_mode": ["max"]},
            default=1, default_mode="fixed", cap=12)
        self.assertEqual(spec.mode, "max")
        self.assertEqual(spec.target, 12)
        self.assertIn("安全上限 12", spec.describe())

    def test_bad_number_is_clamped(self):
        spec = CountSpec.from_options({"sweeps": ["abc"]})
        self.assertEqual(spec.target, 1)
        spec = CountSpec.from_options({"sweeps": ["9999"]})
        self.assertEqual(spec.target, 999)


class TaskResultTests(unittest.TestCase):
    def test_no_work_is_skip_not_partial(self):
        r = TaskResult(job_key="x", job_name="X")
        r.apply_spec(CountSpec(value=3))
        r.stop("没有目标")
        self.assertEqual(r.finalize("skip", "没有目标"), "skip")

    def test_some_completion_is_partial(self):
        r = TaskResult(job_key="x", job_name="X")
        r.apply_spec(CountSpec(value=3))
        r.add_completed(1)
        r.stop("AP 不足")
        self.assertEqual(r.finalize("skip"), "partial")
        self.assertIn("1/3", r.count_text())
        self.assertIn("AP 不足", r.count_text())

    def test_max_early_exhaustion_is_not_partial(self):
        r = TaskResult(job_key="x", job_name="X")
        spec = CountSpec(mode="max", value=20, cap=20)
        r.apply_spec(spec)
        r.add_completed(4)
        r.stop("次数耗尽")
        self.assertEqual(r.finalize("ok"), "ok")
        self.assertIn("安全上限 20", r.count_text())

    def test_unknown_overrides_success(self):
        r = TaskResult(job_key="x", job_name="X")
        r.apply_spec(CountSpec(value=1))
        r.add_attempted()
        r.mark_unknown()
        self.assertEqual(r.finalize("ok"), "unknown")

    def test_unknown_batch_quantity_is_explicit(self):
        r = TaskResult(job_key="x", job_name="X")
        r.set_quantity(None, known=False)
        self.assertIn("批量数量未读取", r.count_text())

    def test_summary_text_contains_each_job(self):
        r = TaskResult(job_key="x", job_name="测试")
        r.apply_spec(CountSpec(value=2))
        r.add_completed(1)
        r.finalize("partial")
        from core.counts import RunSummary
        s = RunSummary(results=[r])
        text = s.text()
        self.assertIn("测试", text)
        self.assertIn("1/2", text)
        self.assertIn("执行统计", text)


if __name__ == "__main__":
    unittest.main()
