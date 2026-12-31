"""2026-12-26 根本优化这一轮的回归测试。

覆盖三处改动：
  1. tasks/labyrinth.py::_match_all 半分辨率粗搜 + 全分辨率复核（与旧实现同结果、更快）
  2. core/flows.py 把「挑战结果」(title_result) 纳入已知结算浮层并能定位[关闭]
  3. tasks/rescue.py 筛选面板/救援清单进入确认 + tasks/login.py 活动登录奖励弹窗
"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from core import flows
from tasks import labyrinth as lab
from tasks import login, rescue
from tasks.daily import JOBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tpl(name):
    p = os.path.join(ROOT, "assets", "templates", f"{name}.png")
    return cv2.imread(p)


class _FakeDev:
    def __init__(self, img, seq=1):
        self._img = img
        self.cap = SimpleNamespace(seq=seq)
        self.log = SimpleNamespace(info=lambda *a: None,
                                   warning=lambda *a: None)

    def screen(self, refresh=False):
        return self._img


class LabyrinthMatchAllTests(unittest.TestCase):
    def _old_match_all(self, dev, name, th, per=6, scales=None):
        g = cv2.cvtColor(dev.screen(), cv2.COLOR_BGR2GRAY)
        t0 = lab._tpl_gray(name)
        hits = []
        for s in (scales or lab.ROOM_SCALES):
            t = t0 if abs(s - 1.0) < 1e-6 else cv2.resize(
                t0, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
            rr = r.copy()
            for _ in range(per):
                _, mx, _, ml = cv2.minMaxLoc(rr)
                if mx < th:
                    break
                hits.append((float(mx), float(s),
                             ml[0] + t.shape[1] // 2, ml[1] + t.shape[0] // 2))
                cv2.circle(rr, ml, int(max(t.shape) * 0.55), 0, -1)
        hits.sort(reverse=True)
        out = []
        for h in hits:
            if all(abs(h[2] - o[2]) > 70 or abs(h[3] - o[3]) > 70 for o in out):
                out.append(h)
        return out

    def test_coarse_to_fine_matches_brute_force(self):
        rng = np.random.default_rng(3)
        bg = rng.integers(20, 90, (1440, 2560, 3), dtype=np.uint8)
        bg = cv2.GaussianBlur(bg, (41, 41), 0)
        chest = _tpl("maze_chest")
        clear = _tpl("maze_clear")
        placed = []
        for cx, cy, s in ((640, 420, 0.90), (1900, 500, 1.05), (1280, 1000, 1.00)):
            t = cv2.resize(chest, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            h, w = t.shape[:2]
            bg[cy - h // 2:cy - h // 2 + h, cx - w // 2:cx - w // 2 + w] = t
            placed.append((cx, cy, s))
        t2 = cv2.resize(clear, None, fx=1.0, fy=1.0, interpolation=cv2.INTER_AREA)
        bg[300:300 + t2.shape[0], 1500:1500 + t2.shape[1]] = t2

        lab._GRAY_CACHE.update(seq=None, gray=None, small=None, ds=1)
        dev = _FakeDev(bg, seq=77)
        new = lab._match_all(dev, "maze_chest", 0.85)
        old = self._old_match_all(dev, "maze_chest", 0.85)
        self.assertEqual(len(new), len(old))
        for h in old:
            self.assertTrue(any(abs(h[2] - o[2]) <= 6 and abs(h[3] - o[3]) <= 6
                                for o in new), f"旧实现命中在新结果里找不到: {h}")
        for cx, cy, _s in placed:
            self.assertTrue(any(abs(o[2] - cx) <= 6 and abs(o[3] - cy) <= 6
                                for o in new), f"贴上去的宝箱没被扫到: {(cx, cy)}")
        # clear 模板用同一套粗搜也要能扫到
        lab._GRAY_CACHE.update(seq=None, gray=None, small=None, ds=1)
        dev2 = _FakeDev(bg, seq=78)
        hits = lab._match_all(dev2, "maze_clear", 0.90)
        self.assertTrue(hits)
        self.assertLessEqual(abs(hits[0][2] - (1500 + t2.shape[1] // 2)), 6)
        self.assertLessEqual(abs(hits[0][3] - (300 + t2.shape[0] // 2)), 6)

    def test_frame_cache_reused_for_same_seq(self):
        rng = np.random.default_rng(5)
        bg = rng.integers(20, 90, (1440, 2560, 3), dtype=np.uint8)
        lab._GRAY_CACHE.update(seq=None, gray=None, small=None, ds=1)
        dev = _FakeDev(bg, seq=1234)
        g1, s1, ds1 = lab._screen_gray_pair(dev)
        g2, s2, _ = lab._screen_gray_pair(dev)
        self.assertIs(g1, g2)
        self.assertIs(s1, s2)
        self.assertEqual(ds1, 2)
        self.assertEqual(s1.shape[:2], (720, 1280))


class _OverlayDev:
    def __init__(self, visible):
        self.cfg = {"game": {"home_template": "home", "home_tab": "tab_home"}}
        self.visible = visible
        self.log = SimpleNamespace(info=lambda *a: None,
                                   warning=lambda *a: None)
        self.matcher = SimpleNamespace(has=lambda name: True)
        self.taps = []
        self.dumps = []

    def check_cancel(self):
        pass

    def screen(self, refresh=False):
        return object()

    def exists(self, name, threshold=None):
        return name in self.visible

    def find(self, name, threshold=None, region=None):
        if name == "yice_close_word":
            return SimpleNamespace(cx=1281, cy=1301, score=0.998)
        if name == "btn_close_reward":
            return SimpleNamespace(cx=1270, cy=1302, score=0.998)
        return None

    def tap(self, *args, **kwargs):
        self.taps.append(args)

    def wait_stable(self, *args, **kwargs):
        return True

    def dump(self, tag):
        self.dumps.append(tag)
        return ""


class ResultOverlayTests(unittest.TestCase):
    def test_title_result_is_known_result_overlay(self):
        self.assertIn("title_result", flows.RESULT_TITLE_SIGNALS)
        dev = _OverlayDev({"title_result"})
        self.assertEqual(flows._known_overlay(dev), "result")
        self.assertTrue(flows._result_shown(dev))

    def test_title_result_page_closed_by_close_word(self):
        dev = _OverlayDev({"title_result"})
        with patch("core.flows.time.sleep"):
            ok = flows.close_result_page(dev, rounds=1, settle_wait=0)
        self.assertTrue(ok)
        self.assertEqual(dev.taps, [(1281, 1301)])


class RescueGuardTests(unittest.TestCase):
    def test_panel_opened_rejects_unchanged_screen(self):
        img = np.full((360, 640, 3), 50, np.uint8)
        dev = _FakeDev(img)
        dev.wait_stable = lambda *a, **k: True
        dev.find = lambda *a, **k: None
        self.assertFalse(rescue._panel_opened(dev, img, tries=2))

    def test_panel_opened_accepts_dimmed_screen(self):
        before = np.full((360, 640, 3), 200, np.uint8)
        after = np.full((360, 640, 3), 60, np.uint8)
        dev = _FakeDev(after)
        dev.wait_stable = lambda *a, **k: True
        self.assertTrue(rescue._panel_opened(dev, before, tries=1))

    def test_apply_filter_stops_when_panel_not_open(self):
        img = np.full((360, 640, 3), 120, np.uint8)
        dev = _FakeDev(img)
        dev.log = SimpleNamespace(info=lambda *a: None,
                                  warning=lambda *a: None)
        dev.matcher = SimpleNamespace(has=lambda n: True)
        dev.tap_img = lambda *a, **k: True
        dev.wait_stable = lambda *a, **k: True
        dev.find = lambda *a, **k: None
        dev.taps = []
        dev.tap = lambda *a, **k: dev.taps.append(a)
        dev.dump = lambda tag: ""
        with self.assertRaises(Exception) as cm:
            rescue.apply_filter(dev, ["fire"], ["hard"])
        self.assertIn("筛选面板没有打开", str(cm.exception))
        self.assertEqual(dev.taps, [])


class LoginTaskTests(unittest.TestCase):
    def test_task_23_is_builtin_login_job(self):
        job = next(j for j in JOBS if j.key == "task_23")
        self.assertEqual(job.name, "游戏登录")
        self.assertIs(job.fn, login.job_login_bonus)
        self.assertIn(login.EVENT_LOGIN_TPL, job.needs)

    def test_any_popup_detects_event_login_page(self):
        dev = SimpleNamespace(
            matcher=SimpleNamespace(has=lambda n: True),
            exists=lambda name, th=None: name == login.EVENT_LOGIN_TPL,
        )
        self.assertTrue(login.event_login_up(dev))
        self.assertTrue(login.any_popup(dev))


if __name__ == "__main__":
    unittest.main()