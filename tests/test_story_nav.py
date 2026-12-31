import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks import main_story


class StoryNavFakeDev:
    def __init__(self):
        self.home = True
        self.story = False
        self.entry_found = False
        self.adventure_taps = 0
        self.story_taps = 0
        self.cancel_event = None
        self.save_on_fail = False
        self.log = logging.getLogger("story-nav-test")
        self.matcher = SimpleNamespace(has=lambda name: name == "title_adventure")

    def check_cancel(self):
        pass

    def screen(self, refresh=False):
        return object()

    def exists(self, name, threshold=None):
        if name == "title_mainstory":
            return self.story
        if name == "title_adventure":
            return not self.home
        return False

    def find(self, name, threshold=None, region=None):
        if name == "btn_mainstory_entry" and self.entry_found:
            return SimpleNamespace(cx=1285, cy=976)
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
        if kwargs.get("event") == "nav_main_story":
            self.story_taps += 1
            self.story = True

    def dump(self, tag):
        return ""


class StoryNavTests(unittest.TestCase):
    def test_swallowed_adventure_tap_is_retried_from_home(self):
        dev = StoryNavFakeDev()
        with patch.object(main_story, "ensure_home", return_value=True), \
             patch.object(main_story, "is_connecting", return_value=False), \
             patch.object(main_story, "is_home", side_effect=lambda dev: dev.home), \
             patch.object(main_story, "_wait_exists", return_value=True), \
             patch.object(main_story.time, "sleep"):
            self.assertTrue(main_story.enter_story_page(dev))
        self.assertEqual(dev.adventure_taps, 2)
        self.assertEqual(dev.story_taps, 1)


class StoryThresholdGapDev(StoryNavFakeDev):
    """冒险页标题分数约 0.85、MAIN STORY 入口晚几帧出现（同 ruins 的阈值缝）。"""

    def __init__(self):
        super().__init__()
        self.home = False
        self.entry_polls = 0

    def exists(self, name, threshold=None):
        if name == "title_mainstory":
            return self.story
        if name == "title_adventure":
            return (threshold if threshold is not None else 1.0) <= 0.82
        if name == "btn_mainstory_entry":
            self.entry_polls += 1
            return self.entry_polls >= 3
        return False

    def find(self, name, threshold=None, region=None):
        if name == "btn_mainstory_entry" and self.entry_polls >= 3:
            return SimpleNamespace(cx=1285, cy=976)
        return None


class StoryThresholdGapTests(unittest.TestCase):
    def test_title_between_082_and_088_waits_for_entry(self):
        dev = StoryThresholdGapDev()
        with patch.object(main_story, "ensure_home", return_value=True), \
             patch.object(main_story, "is_connecting", return_value=False), \
             patch.object(main_story, "is_home", side_effect=lambda d: d.home), \
             patch.object(main_story.time, "sleep"):
            self.assertTrue(main_story.enter_story_page(dev))
        self.assertEqual(dev.story_taps, 1)


class StoryTransitionDev(StoryNavFakeDev):
    """点亮冒险后仍在转场：第三次重试刚好看到冒险页，不能就此耗尽重试次数。"""

    def __init__(self):
        super().__init__()
        self._adv_pending = 0

    def tap_img(self, name, **kwargs):
        if name == "tab_adventure":
            self.adventure_taps += 1
            if self.adventure_taps >= 2:
                self.home = False
                self._adv_pending = 2       # 前两次识别还在转场，入口尚未出现
            return True
        return False

    def exists(self, name, threshold=None):
        if name == "title_mainstory":
            return self.story
        if name == "title_adventure":
            if self.home:
                return False
            if self._adv_pending > 0:
                self._adv_pending -= 1
                return self._adv_pending == 0
            return True
        if name == "btn_mainstory_entry":
            return self._adv_pending == 0 and not self.home
        return False

    def find(self, name, threshold=None, region=None):
        if name == "btn_mainstory_entry" and self._adv_pending == 0 and not self.home:
            return SimpleNamespace(cx=1285, cy=976)
        return None


class StoryTransitionTests(unittest.TestCase):
    def test_transition_on_last_retry_still_clicks_main_story(self):
        dev = StoryTransitionDev()
        with patch.object(main_story, "ensure_home", return_value=True), \
             patch.object(main_story, "is_connecting", return_value=False), \
             patch.object(main_story, "is_home", side_effect=lambda d: d.home), \
             patch.object(main_story.time, "sleep"):
            self.assertTrue(main_story.enter_story_page(dev))
        self.assertEqual(dev.adventure_taps, 2)
        self.assertEqual(dev.story_taps, 1)


if __name__ == "__main__":
    unittest.main()
