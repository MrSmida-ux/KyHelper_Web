import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from core.device import Skipped
from core.recipe import _retap_prev, exec_steps, parse_steps
from core.vision import Match, Matcher


class FakeLog:
    def info(self, *a): pass
    def warning(self, *a): pass


class FakeDev:
    job_key = "test"

    def __init__(self, matcher, match):
        self.matcher = matcher or SimpleNamespace(has=lambda name: True)
        self.match = match
        self.taps = []
        self.step_matches = {}
        self.find_calls = 0
        self.wait_calls = 0
        self.cancel_event = None

    def check_cancel(self): pass
    def screen(self, refresh=False): pass
    def invalidate(self): pass

    def find(self, name, threshold=None, region=None):
        self.find_calls += 1
        return self.match

    def wait(self, name, timeout=None, threshold=None):
        self.wait_calls += 1
        return self.match

    def tap(self, x, y, **kw):
        self.taps.append((x, y, kw))

    def wait_stable(self, *a, **k): pass


class RecordedClickTests(unittest.TestCase):
    def test_at_maps_relative_hotspot(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = np.full((20, 40, 3), 180, dtype=np.uint8)
            cv2.imencode(".png", img)[1].tofile(str(root / "btn.png"))
            (root / "btn.json").write_text(json.dumps({
                "x": 100, "y": 200, "ref_w": 2560, "ref_h": 1440,
            }), encoding="utf-8")
            matcher = Matcher(str(root), threshold=0.8)
            m = Match("btn", 300, 400, 80, 40, 0.99)
            # 原 at=(110,210) 是 40×20 模板内的 (10,10)；放大两倍后
            # 对应匹配原点 +(20,20)，不是模板中心 (340,420)。
            self.assertEqual(matcher.recorded_click("btn", m, [110, 210]), (320, 420))
            self.assertIsNone(matcher.recorded_click("btn", m, [0, 0]))


class RecipeSafetyTests(unittest.TestCase):
    def test_skip_op_raises_skipped(self):
        dev = FakeDev(None, None)
        steps = parse_steps([{"skip": "今日已完成"}])
        with self.assertRaisesRegex(Skipped, "今日已完成"):
            exec_steps(dev, steps, FakeLog())
        self.assertEqual(dev.taps, [])

    def test_consume_tap_is_not_retapped_after_timeout(self):
        m = Match("rec_confirm", 100, 200, 40, 20, 0.99)
        matcher = SimpleNamespace(has=lambda name: True,
                                  find=lambda *a, **k: m)
        dev = FakeDev(matcher, m)
        prev = parse_steps([{
            "tap_img": {"target": "rec_confirm", "safety": "consume",
                        "event": "donate_confirm"},
        }])[0]
        self.assertFalse(_retap_prev(dev, prev, FakeLog(), "  "))
        self.assertEqual(dev.taps, [])

    def test_safe_navigation_can_still_be_retapped(self):
        m = Match("rec_nav", 100, 200, 40, 20, 0.99)
        matcher = SimpleNamespace(has=lambda name: True,
                                  find=lambda *a, **k: m)
        dev = FakeDev(matcher, m)
        prev = parse_steps([{
            "tap_img": {"target": "rec_nav", "safety": "safe",
                        "event": "nav_alliance"},
        }])[0]
        with patch("core.recipe.time.sleep"):
            self.assertTrue(_retap_prev(dev, prev, FakeLog(), "  "))
        self.assertEqual(len(dev.taps), 1)


class RecipeReuseTests(unittest.TestCase):
    def test_if_match_reused_by_following_tap(self):
        m = Match("rec_x", 100, 200, 40, 20, 0.99)
        dev = FakeDev(None, m)
        steps = parse_steps([{
            "if": {"target": "rec_x", "timeout": 0,
                   "then": [{"tap_img": {"target": "rec_x", "timeout": 6}}],
                   "else": []},
        }])
        with patch("core.recipe._settle_after_tap"):
            exec_steps(dev, steps, FakeLog())
        self.assertEqual(len(dev.taps), 1)
        self.assertEqual(dev.wait_calls, 0)
        # if 一次 find；tap 应复用，不再 find/wait。
        self.assertEqual(dev.find_calls, 1)


if __name__ == "__main__":
    unittest.main()
