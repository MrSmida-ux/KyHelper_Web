"""录制模板编号：同 key 已有旧模板时不能用 01 覆盖。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from core import recorder


class RecorderNumberingTest(unittest.TestCase):
    def _rec(self, root: Path, key="demo") -> recorder.Recording:
        return recorder.Recording(root, root / "templates", key, key)

    def test_new_recording_continues_after_existing_templates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = root / "templates"
            tpl.mkdir()
            (tpl / "rec_demo_01.png").write_bytes(b"old1")
            (tpl / "rec_demo_02.png").write_bytes(b"old2")
            (tpl / "rec_demo_05.png").write_bytes(b"old5")
            rec = self._rec(root)
            self.assertEqual(rec._seq, 5)
            frame = np.zeros((40, 40, 3), dtype=np.uint8)
            crop = recorder.CropResult((0, 0, 10, 10), 1.0, 1, 10.0, True)
            with mock.patch.object(recorder, "auto_crop", return_value=crop):
                res = rec.add_tap(frame, 20, 20)
            self.assertEqual(res["template"], "rec_demo_06")
            # 旧 01/02/05 原样保留，没有被覆盖
            self.assertEqual((tpl / "rec_demo_01.png").read_bytes(), b"old1")
            self.assertEqual((tpl / "rec_demo_02.png").read_bytes(), b"old2")
            self.assertEqual((tpl / "rec_demo_05.png").read_bytes(), b"old5")
            self.assertTrue((tpl / "rec_demo_06.png").is_file())

    def test_add_tap_skips_gap_occupied_by_json_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = root / "templates"
            tpl.mkdir()
            (tpl / "rec_demo_01.json").write_text("{}", encoding="utf-8")
            rec = self._rec(root)
            frame = np.zeros((40, 40, 3), dtype=np.uint8)
            crop = recorder.CropResult((0, 0, 10, 10), 1.0, 1, 10.0, True)
            with mock.patch.object(recorder, "auto_crop", return_value=crop):
                res = rec.add_tap(frame, 20, 20)
            self.assertEqual(res["template"], "rec_demo_02")
            self.assertEqual((tpl / "rec_demo_01.json").read_text(encoding="utf-8"), "{}")

    def test_rename_refuses_to_overwrite_existing_template(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = root / "templates"
            tpl.mkdir()
            rec = self._rec(root, key="newtask")
            frame = np.zeros((40, 40, 3), dtype=np.uint8)
            crop = recorder.CropResult((0, 0, 10, 10), 1.0, 1, 10.0, True)
            with mock.patch.object(recorder, "auto_crop", return_value=crop):
                rec.add_tap(frame, 20, 20)
            (tpl / "rec_old_01.png").write_bytes(b"old")
            with self.assertRaises(ValueError):
                rec._rename_templates("old")
            self.assertEqual((tpl / "rec_old_01.png").read_bytes(), b"old")
            self.assertTrue((tpl / "rec_newtask_01.png").is_file())


if __name__ == "__main__":
    unittest.main()
