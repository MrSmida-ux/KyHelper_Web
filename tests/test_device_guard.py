import unittest
from types import SimpleNamespace

from core.device import Device


class FakeCDP:
    def __init__(self):
        self.calls = []

    def call(self, method, params=None, timeout=0):
        self.calls.append((method, params))
        return {}


class FakeSession:
    def __init__(self):
        self.cdp = FakeCDP()
        self.root = None

    def to_css(self, x, y):
        return float(x), float(y)


class FakeCap:
    seq = 1

    def gray_with_seq(self):
        return None, 1


class FakeLog:
    def info(self, *a): pass
    def warning(self, *a): pass


class DeviceGuardTests(unittest.TestCase):
    def make_dev(self):
        cfg = {"input": {"tap_jitter": 0, "delay_min": 0, "delay_max": 0},
               "bot": {}, "game": {}}
        dev = Device(FakeSession(), FakeCap(), None, cfg, FakeLog())
        dev._pause = lambda: None
        return dev

    def test_same_attempt_id_dispatches_once(self):
        dev = self.make_dev()
        dev.tap(10, 20, attempt_id="job:challenge:1", safety="consume")
        dev.tap(10, 20, attempt_id="job:challenge:1", safety="consume")
        mouse_pressed = [c for c in dev.s.cdp.calls
                         if c[0] == "Input.dispatchMouseEvent"
                         and c[1].get("type") == "mousePressed"]
        self.assertEqual(len(mouse_pressed), 1)

    def test_new_round_attempt_allowed(self):
        dev = self.make_dev()
        dev.tap(10, 20, attempt_id="job:challenge:1")
        dev.tap(10, 20, attempt_id="job:challenge:2")
        self.assertEqual(dev.tap_count, 2)


if __name__ == "__main__":
    unittest.main()
