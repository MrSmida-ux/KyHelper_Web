import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks import ruins


class RelicNavFakeDev:
    def __init__(self):
        self.home = True
        self.relic = False
        self.entry_found = False
        self.adventure_taps = 0
        self.relic_taps = 0
        self.cancel_event = None
        self.save_on_fail = False
        self.log = logging.getLogger("ruins-nav-test")
        self.matcher = SimpleNamespace(has=lambda name: name == "title_adventure")

    def check_cancel(self):
        pass

    def screen(self, refresh=False):
        return object()

    def exists(self, name, threshold=None):
        if name in ("title_relic", "card_relic_crystal"):
            return self.relic
        if name == "title_adventure":
            return not self.home
        return False

    def find(self, name, threshold=None, region=None):
        if name == "btn_relic_entry" and self.entry_found:
            return SimpleNamespace(cx=1830, cy=480)
        return None

    def tap_img(self, name, **kwargs):
        if name == "tab_adventure":
            self.adventure_taps += 1
            if self.adventure_taps >= 2:
                self.home = False
                self.entry_found = True
            return True
        return False

    def tap(self, *args, **kwargs):
        if kwargs.get("event") == "nav_relic":
            self.relic_taps += 1
            self.relic = True

    def dump(self, tag):
        return ""


class RelicNavTests(unittest.TestCase):
    def test_swallowed_adventure_tap_is_retried_from_home(self):
        dev = RelicNavFakeDev()
        with patch.object(ruins, "ensure_home", return_value=True), \
             patch.object(ruins, "is_connecting", return_value=False), \
             patch.object(ruins, "is_home", side_effect=lambda dev: dev.home), \
             patch.object(ruins, "_wait_exists", return_value=True), \
             patch.object(ruins.time, "sleep"):
            self.assertTrue(ruins.enter_relic_page(dev))
        self.assertEqual(dev.adventure_taps, 2)
        self.assertEqual(dev.relic_taps, 1)


class ThresholdGapDev(RelicNavFakeDev):
    """冒险页标题实际分数约 0.85：_wait_exists 的 0.82 认得，旧的 0.88 认不出。

    遗迹入口晚几帧才渲染 —— 这正是 12-16 08:33 那次失败的形态：
    旧的 on_adventure(0.88) 判 False → else 分支看到标题就 continue，
    三轮 1 秒内烧完 → "没能进入遗迹选择页"。
    """

    def __init__(self):
        super().__init__()
        self.home = False                 # 已经离开主页，站在冒险页
        self.entry_polls = 0

    def exists(self, name, threshold=None):
        if name in ("title_relic", "card_relic_crystal"):
            return self.relic
        if name == "title_adventure":
            return (threshold if threshold is not None else 1.0) <= 0.82
        if name == "btn_relic_entry":
            self.entry_polls += 1
            return self.entry_polls >= 3
        return False

    def find(self, name, threshold=None, region=None):
        if name == "btn_relic_entry" and self.entry_polls >= 3:
            return SimpleNamespace(cx=1830, cy=480)
        return None


class RelicThresholdGapTests(unittest.TestCase):
    def test_title_between_082_and_088_waits_for_entry(self):
        """标题分数落在阈值缝里时，必须等入口出现，不能空转三轮直接判失败。"""
        dev = ThresholdGapDev()
        with patch.object(ruins, "ensure_home", return_value=True), \
             patch.object(ruins, "is_connecting", return_value=False), \
             patch.object(ruins, "is_home", side_effect=lambda d: d.home), \
             patch.object(ruins.time, "sleep"):     # 不 mock _wait_exists：要真的走等待分支
            self.assertTrue(ruins.enter_relic_page(dev))
        self.assertEqual(dev.relic_taps, 1)


if __name__ == "__main__":
    unittest.main()
