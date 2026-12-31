"""主线选章：顶部章节标签必须按文字区严格识别，不能把第16章误判成第15章。"""
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from core.vision import Matcher
from tasks import main_story
from tasks.main_story import (detect_top_chapter, already_on_chapter,
                               _select_chapter_once, _finish_home)

TEMPLATES = str(Path(__file__).resolve().parents[1] / "assets" / "templates")


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)

    def warning(self, msg):
        self.lines.append(msg)


class _FakeDev:
    def __init__(self, screen_img):
        self._screen = screen_img
        self.matcher = Matcher(TEMPLATES)
        self.log = _Log()

    def screen(self, fresh=False):
        return self._screen

    def find(self, name, threshold=None):
        return self.matcher.find(self._screen, name,
                                 threshold if threshold is not None else 0.85)


def _screen_with_chapter(ch: int):
    import cv2
    screen = np.zeros((1440, 2560, 3), dtype=np.uint8)
    tpl = cv2.imread(str(Path(TEMPLATES) / f"chapter_{ch:02d}_hard.png"))
    screen[90:90 + tpl.shape[0], 110:110 + tpl.shape[1]] = tpl
    return screen


class TopChapterDetectTest(unittest.TestCase):
    def test_chapter_16_not_confused_with_15(self):
        dev = _FakeDev(_screen_with_chapter(16))
        info = detect_top_chapter(dev, "hard")
        self.assertIsNotNone(info)
        self.assertEqual(info["chapter"], 16)
        self.assertGreater(info["score"], 0.99)
        self.assertLess(info["scores"][15], 0.93)
        self.assertTrue(already_on_chapter(dev, 16, "hard"))
        self.assertFalse(already_on_chapter(dev, 15, "hard"))

    def test_chapter_15_still_recognized(self):
        dev = _FakeDev(_screen_with_chapter(15))
        info = detect_top_chapter(dev, "hard")
        self.assertEqual(info["chapter"], 15)
        self.assertTrue(already_on_chapter(dev, 15, "hard"))
        self.assertFalse(already_on_chapter(dev, 16, "hard"))

    def test_blank_screen_returns_none(self):
        dev = _FakeDev(np.zeros((1440, 2560, 3), dtype=np.uint8))
        self.assertIsNone(detect_top_chapter(dev, "hard"))
        self.assertFalse(already_on_chapter(dev, 15, "hard"))


class ScrollSkipTest(unittest.TestCase):
    def _dev_with(self, tpl_name):
        import cv2
        screen = np.zeros((1440, 2560, 3), dtype=np.uint8)
        tpl = cv2.imread(str(Path(TEMPLATES) / tpl_name))
        screen[735:735 + tpl.shape[0], 1030:1030 + tpl.shape[1]] = tpl
        dev = _FakeDev(screen)
        dev.taps = []
        dev.tap = lambda x, y, **kw: dev.taps.append((x, y))
        dev.tap_img = lambda name, timeout=None, **kw: name in (
            "label_chapter", "label_chapter_normal", "btn_chapter_confirm")
        dev.wait_stable = lambda timeout=None: None
        dev.check_cancel = lambda: None
        dev.find = lambda name, threshold=None: dev.matcher.find(
            dev.screen(), name, threshold if threshold is not None else 0.85)
        dev.find_all = lambda name, threshold=None: dev.matcher.find_all(
            dev.screen(), name, threshold if threshold is not None else 0.85)
        return dev

    def test_hard_target_visible_skips_all_scrolling(self):
        dev = self._dev_with("chapter_row_15_hard.png")
        with mock.patch.object(main_story, "_scroll_chapter_list") as sw:
            ok = _select_chapter_once(dev, 15, "hard")
        self.assertTrue(ok)
        self.assertEqual(sw.call_count, 0)
        self.assertTrue(dev.taps)

    def test_normal_first_row_selected_without_scroll(self):
        dev = self._dev_with("chapter_all_star.png")
        with mock.patch.object(main_story, "_scroll_chapter_list") as sw:
            ok = _select_chapter_once(dev, 1, "normal")
        self.assertTrue(ok)
        self.assertEqual(sw.call_count, 0)
        self.assertTrue(dev.taps)

    def test_normal_force_top_still_scrolls_for_retry(self):
        dev = self._dev_with("chapter_all_star.png")
        with mock.patch.object(main_story, "_scroll_chapter_list") as sw:
            ok = _select_chapter_once(dev, 1, "normal", force_top=True)
        self.assertTrue(ok)
        self.assertEqual(sw.call_count, 6)


class FinishHomeTest(unittest.TestCase):
    def _dev(self, detail_sequence):
        dev = _FakeDev(np.zeros((1440, 2560, 3), dtype=np.uint8))
        dev.cfg = {"game": {"home_tab": "tab_home"}}
        dev.taps = []
        dev.backs = 0
        dev._detail = list(detail_sequence)
        dev.tap = lambda x, y, **kw: dev.taps.append((x, y, kw))
        dev.check_cancel = lambda: None
        dev.wait_stable = lambda timeout=None: None

        def _exists(name, threshold=None):
            if name in ("btn_story_teams", "btn_story_sweep_once"):
                if len(dev._detail) > 1:
                    return dev._detail.pop(0)
                return dev._detail[0]
            return False
        dev.exists = _exists

        def _back():
            dev.backs += 1
            if len(dev._detail) > 1:
                dev._detail.pop(0)
        dev.back = _back
        dev.find = lambda name, threshold=None: None   # 走固定坐标兜底
        return dev

    def test_taps_home_tab_directly_when_not_on_detail(self):
        dev = self._dev([False])
        with mock.patch.object(main_story, "is_home", side_effect=[False, True]), \
             mock.patch.object(main_story, "is_connecting", return_value=False), \
             mock.patch.object(main_story, "ensure_home") as eh, \
             mock.patch.object(main_story.time, "sleep"):
            ok = _finish_home(dev)
        self.assertTrue(ok)
        self.assertEqual(dev.backs, 0)
        self.assertEqual(len(dev.taps), 1)
        self.assertEqual(dev.taps[0][:2], (310, 1345))
        self.assertEqual(dev.taps[0][2].get("event"), "nav_home")
        eh.assert_not_called()

    def test_detail_page_backs_once_before_tapping_home(self):
        # 仍在详情页 → 必须先按一次返回离开，绝不能在详情页底部点 (310,1345)
        dev = self._dev([True, False])
        with mock.patch.object(main_story, "is_home", side_effect=[False, True]), \
             mock.patch.object(main_story, "is_connecting", return_value=False), \
             mock.patch.object(main_story, "ensure_home") as eh, \
             mock.patch.object(main_story.time, "sleep"):
            ok = _finish_home(dev)
        self.assertTrue(ok)
        self.assertEqual(dev.backs, 1)
        self.assertEqual(len(dev.taps), 1)
        self.assertEqual(dev.taps[0][:2], (310, 1345))
        eh.assert_not_called()

    def test_detail_page_stuck_falls_back_without_blind_tap(self):
        dev = self._dev([True])
        with mock.patch.object(main_story, "ensure_home", return_value=False) as eh, \
             mock.patch.object(main_story.time, "sleep"):
            ok = _finish_home(dev)
        self.assertFalse(ok)
        self.assertEqual(dev.backs, 2)
        self.assertEqual(dev.taps, [])        # 详情页底部绝不盲点
        eh.assert_called_once()


if __name__ == "__main__":
    unittest.main()