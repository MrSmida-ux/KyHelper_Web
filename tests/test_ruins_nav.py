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


if __name__ == "__main__":
    unittest.main()
