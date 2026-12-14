import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import flows


class HomeStateFake:
    def __init__(self, home=False, connecting=False, titles=None):
        self.cfg = {"game": {"home_template": "home", "home_tab": "tab_home"}}
        self.log = SimpleNamespace(info=lambda *a: None,
                                   warning=lambda *a: None)
        self.matcher = SimpleNamespace(has=lambda name: True,
                                       find=lambda *a, **k: None)
        self.home = home
        self.connecting = connecting
        self.titles = set(titles or [])
        self.taps = []
        self.back_count = 0
        self.screens = 0
        self.cancelled = False

    def check_cancel(self):
        pass

    def screen(self, refresh=False):
        self.screens += 1
        return object()

    def find(self, name, threshold=None, region=None):
        if name == "home":
            return object() if self.home else None
        if name == "icon_rescue" or name == "home_flag":
            return None
        if name == "connecting":
            return object() if self.connecting else None
        if name == "tab_home":
            return SimpleNamespace(cx=310, cy=1345)
        if name in self.titles:
            return object()
        return None

    def exists(self, name, threshold=None):
        return self.find(name, threshold) is not None

    def tap(self, *args, **kwargs):
        self.taps.append((args, kwargs))

    def back(self):
        self.back_count += 1

    def dump(self, tag):
        return ""

    def wait_stable(self, *args, **kwargs):
        return True


class HomeStateTests(unittest.TestCase):
    def test_already_home_returns_before_overlay_work(self):
        dev = HomeStateFake(home=True)
        self.assertTrue(flows.ensure_home(dev))
        self.assertEqual(dev.taps, [])
        self.assertEqual(dev.back_count, 0)
        self.assertEqual(dev.screens, 1)

    def test_connecting_timeout_does_not_navigate(self):
        dev = HomeStateFake(connecting=True)
        ticks = iter([0.0, 91.0])
        with patch("core.flows.time.time", side_effect=lambda: next(ticks, 91.0)):
            with patch("core.flows.time.sleep"):
                self.assertFalse(flows.ensure_home(dev))
        self.assertEqual(dev.taps, [])
        self.assertEqual(dev.back_count, 0)

    def test_failed_home_tab_is_followed_by_back_not_another_tab_tap(self):
        dev = HomeStateFake(home=False)
        with patch.object(flows, "_wait_after_nav", side_effect=["timeout", "home"]), \
             patch.object(flows, "in_battle", return_value=False), \
             patch.object(flows, "close_summon_result", return_value=False), \
             patch.object(flows, "dismiss_announcements", return_value=False), \
             patch.object(flows, "close_reward_page", return_value=False), \
             patch.object(flows, "close_gift_popup", return_value=False):
            self.assertTrue(flows.ensure_home(dev, tries=3, grace=0))
        self.assertEqual(len(dev.taps), 1)
        self.assertEqual(dev.back_count, 1)


if __name__ == "__main__":
    unittest.main()
