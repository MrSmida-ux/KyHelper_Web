import unittest

import numpy as np

from core.capture import Capture


class FakeSession:
    cfg = {}
    geo = {"x": 0, "y": 0, "w": 100, "h": 50}
    vw, vh = 100, 50
    root = None


class FakeLog:
    def warning(self, *args):
        pass


class CaptureCacheTests(unittest.TestCase):
    def make_capture(self):
        cap = Capture(FakeSession(), FakeLog())
        cap._jpeg = b"not-a-real-jpeg-but-decode-is-mocked"
        cap._jpeg_seq = 7
        cap._fit = lambda img: img
        calls = {"n": 0}

        def fake_decode(jpg, gray):
            calls["n"] += 1
            if gray:
                return np.zeros((50, 100), dtype=np.uint8)
            return np.zeros((50, 100, 3), dtype=np.uint8)

        cap._decode = fake_decode
        return cap, calls

    def test_force_does_not_decode_same_seq_twice(self):
        cap, calls = self.make_capture()
        a = cap.frame(force=True)
        b = cap.frame(force=True)
        self.assertIs(a, b)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(cap.decode_count, 1)
        self.assertGreaterEqual(cap.frame_cache_hits, 1)

    def test_gray_is_reused_for_same_seq(self):
        cap, calls = self.make_capture()
        cap.gray_with_seq()
        cap.gray_with_seq()
        self.assertEqual(calls["n"], 1)

    def test_new_seq_decodes(self):
        cap, calls = self.make_capture()
        cap.frame()
        cap._jpeg_seq = 8
        cap.frame()
        self.assertEqual(calls["n"], 2)

    def test_geometry_change_refits_without_jpeg_decode(self):
        cap, calls = self.make_capture()
        cap.frame()
        cap.s.geo = {"x": 1, "y": 1, "w": 90, "h": 45}
        cap.frame(force=True)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(cap.refit_count, 2)


if __name__ == "__main__":
    unittest.main()
