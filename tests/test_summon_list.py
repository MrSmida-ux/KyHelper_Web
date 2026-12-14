import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks import summon


class ListFakeDev:
    def __init__(self):
        self.cancel_event = None

    def check_cancel(self):
        pass

    def screen(self, refresh=False):
        return object()


class SummonListConfirmTests(unittest.TestCase):
    def setUp(self):
        self.dev = ListFakeDev()

    def test_empty_list_requires_stable_hold(self):
        with patch.object(summon, "is_connecting", return_value=False), \
             patch.object(summon, "_list_open", return_value=True), \
             patch.object(summon, "_scan", return_value=[]), \
             patch.object(summon.time, "sleep"), \
             patch.object(summon.time, "time", side_effect=[0.0, 0.0, 1.3]):
            todo, state = summon._wait_for_empty_list(self.dev, timeout=8, hold=1.2)
        self.assertEqual(state, "ready")
        self.assertEqual(todo, [])

    def test_badge_is_returned_immediately(self):
        badge = SimpleNamespace(cx=100, cy=400)
        with patch.object(summon, "is_connecting", return_value=False), \
             patch.object(summon, "_list_open", return_value=True), \
             patch.object(summon, "_scan", return_value=[badge]), \
             patch.object(summon.time, "time", return_value=0.0):
            todo, state = summon._wait_for_empty_list(self.dev)
        self.assertEqual(state, "found")
        self.assertEqual(todo, [badge])

    def test_closed_list_is_not_empty_completion(self):
        with patch.object(summon, "is_connecting", return_value=False), \
             patch.object(summon, "_list_open", return_value=False):
            todo, state = summon._wait_for_empty_list(self.dev)
        self.assertEqual(state, "closed")
        self.assertEqual(todo, [])

    def test_connecting_timeout_is_unknown(self):
        with patch.object(summon, "is_connecting", return_value=True), \
             patch.object(summon, "wait_connecting", return_value=False):
            todo, state = summon._wait_for_empty_list(self.dev)
        self.assertEqual(state, "unknown")
        self.assertEqual(todo, [])


if __name__ == "__main__":
    unittest.main()
