"""扫荡数量调节：必须点模板实测圆心，不能再用偏右的写死坐标。

12-26 18:30 实跑：主线 16-3-3 详情页把数量从 1 调到 2 时，加号连点三次
(2210,845)/(2226,850)/(2196,840) 都没中，日志误判「体力只够 1 次」，实际
加号圆心在 (2186,848)。这里锁死：正常路径一律用 dev.find 返回的圆心。
"""
import unittest
from types import SimpleNamespace
from unittest import mock

from tasks import sweep


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)

    def warning(self, msg):
        self.lines.append(msg)


class _Matcher:
    def has(self, name):
        return True


class _Dev:
    def __init__(self, centers):
        self.centers = centers
        self.matcher = _Matcher()
        self.log = _Log()
        self.taps = []

    def find(self, name, threshold=None):
        c = self.centers.get(name)
        if c is None:
            return None
        return SimpleNamespace(cx=c[0], cy=c[1], score=0.99)

    def tap(self, x, y, **kw):
        self.taps.append((x, y))

    def move_to(self, x, y):
        pass

    def check_cancel(self):
        pass


class SweepCenterTest(unittest.TestCase):
    def test_set_count_taps_measured_plus_center(self):
        dev = _Dev({"btn_sweep_plus": (2186, 848),
                    "btn_sweep_minus": (1715, 847),
                    "btn_sweep_reset": (1620, 847)})
        with mock.patch.object(sweep, "reset_to_one", return_value=True), \
             mock.patch.object(sweep, "plus_score", return_value=1.0), \
             mock.patch.object(sweep, "count_sig", return_value="sig0"), \
             mock.patch.object(sweep, "wait_change",
                               side_effect=[(True, "sig1"), (False, "sig1")]), \
             mock.patch.object(sweep, "_nudge_away"):
            got = sweep.set_count(dev, 2)
        self.assertEqual(got, 2)
        self.assertEqual(dev.taps[0], (2186, 848))

    def test_reset_taps_measured_reset_center(self):
        dev = _Dev({"btn_sweep_reset": (1620, 847),
                    "btn_sweep_plus": (2186, 848),
                    "btn_sweep_minus": (1715, 847)})
        with mock.patch.object(sweep, "count_sig", return_value="sig0"), \
             mock.patch.object(sweep, "wait_change", return_value=(True, "sig1")), \
             mock.patch.object(sweep, "plus_score", return_value=1.0), \
             mock.patch.object(sweep, "minus_score", return_value=1.0):
            ok = sweep.reset_to_one(dev)
        self.assertTrue(ok)
        self.assertEqual(dev.taps[0], (1620, 847))

    def test_use_point_uses_measured_use_button(self):
        dev = _Dev({"btn_story_sweep_once": (1986, 873)})
        self.assertEqual(sweep.use_point(dev), (1986, 873))

    def test_no_center_falls_back_to_updated_constants(self):
        dev = _Dev({})
        dev.find = lambda name, threshold=None: None
        dev.taps = []
        with mock.patch.object(sweep, "count_sig", return_value="sig0"), \
             mock.patch.object(sweep, "wait_change", return_value=(True, "sig1")):
            ok = sweep._reset_by_button(dev)
        self.assertTrue(ok)
        self.assertEqual(dev.taps[0], sweep.SWEEP_RESET_POINTS[0])


if __name__ == "__main__":
    unittest.main()