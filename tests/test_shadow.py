"""core/shadow.py 影子旁路测试（不连 Chrome；失败必须静默降级）。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.shadow import (ShadowSession, mode_from_config, protocol_mark,
                         protocol_reply, shadow_session)


class ShadowTest(unittest.TestCase):
    def test_mode_from_config(self):
        self.assertEqual(mode_from_config(None), "shadow")
        self.assertEqual(mode_from_config({}), "shadow")
        self.assertEqual(mode_from_config({"protocol_evidence": "off"}), "off")
        self.assertEqual(mode_from_config({"protocol_evidence": "false"}), "off")
        self.assertEqual(mode_from_config({"protocol_evidence": "ON"}), "on")
        # YAML 1.1 裸 on/off 会变 bool，必须按 on/off 处理
        self.assertEqual(mode_from_config({"protocol_evidence": True}), "on")
        self.assertEqual(mode_from_config({"protocol_evidence": False}), "off")
        self.assertEqual(mode_from_config({"protocol_evidence": "weird"}), "shadow")

    def test_off_does_not_connect(self):
        with tempfile.TemporaryDirectory() as d:
            with shadow_session(d, mode="off") as sess:
                self.assertFalse(sess.started)
                self.assertIsNone(sess.stream)
            self.assertEqual(list((Path(d) / "logs").glob("**/*")) if (Path(d) / "logs").exists() else [], [])

    def test_connect_failure_degrades_quietly(self):
        with tempfile.TemporaryDirectory() as d:
            sess = ShadowSession(d, mode="shadow", port=1)
            self.assertFalse(sess.start())  # 连不上 Chrome 也不能抛异常
            info = sess.stop()
            self.assertFalse(info["started"])
            self.assertEqual(info["frames"], 0)

    def test_shadow_mode_records_only_without_decisions(self):
        class _Stream:
            seq = 7
            rows = [{"kind": "down", "ok": True, "type": "M2C_CreateRaid",
                     "value": {"result": {"_enum": "M2C_CreateRaid.Result", "value": 4},
                               "raid": None}}]

            def history(self, since_seq=0, limit=500):
                return list(self.rows) if since_seq <= self.seq else []

        s = _Stream()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "shadow"):
            self.assertEqual(protocol_mark(), (None, -1))
            self.assertEqual(protocol_reply((s, 7), "raid_start"), (None, None))
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            mark = protocol_mark()
            self.assertEqual(mark, (s, 7))
            rec, res = protocol_reply(mark, "raid_start")
            self.assertIsNotNone(rec)
            self.assertTrue(res["success"])

    def test_prefers_primary_result_over_secondary_update_push(self):
        """先到的 M2C_UpdateIap 只是伴随推送，不能遮住后面的 M2C_BuyFreeIap 结果回执。"""
        class _Stream:
            seq = 10
            rows = [
                {"kind": "down", "ok": True, "type": "M2C_UpdateIap",
                 "value": {"Datas": [{"ProductId": "kyoWEB_free"}]}},
                {"kind": "down", "ok": True, "type": "M2C_BuyFreeIap",
                 "value": {"resultData": {"result": {"_enum": "GameCore.Iaps.IapResult", "value": 1},
                                          "productId": "kyoWEB_free"}}},
            ]

            def history(self, since_seq=0, limit=500):
                return list(self.rows) if since_seq <= self.seq else []

        s = _Stream()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            rec, res = protocol_reply((s, 10), "market_free_gift")
        self.assertEqual(rec["type"], "M2C_BuyFreeIap")
        self.assertTrue(res["success"])

    def test_secondary_only_still_falls_back(self):
        class _Stream:
            seq = 10
            rows = [{"kind": "down", "ok": True, "type": "M2C_UpdateIap",
                     "value": {"Datas": [{"ProductId": "kyoWEB_free"}]}}]

            def history(self, since_seq=0, limit=500):
                return list(self.rows) if since_seq <= self.seq else []

        s = _Stream()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            rec, res = protocol_reply((s, 10), "market_free_gift")
        self.assertEqual(rec["type"], "M2C_UpdateIap")
        self.assertIsNone(res["success"])

    def test_stale_or_other_stream_mark_is_rejected(self):
        class _Stream:
            seq = 1

            def history(self, since_seq=0, limit=500):
                return [{"kind": "down", "ok": True, "type": "M2C_CreateRaid",
                         "value": {"result": {"_enum": "M2C_CreateRaid.Result", "value": 4}}}]

        cur, other = _Stream(), _Stream()
        with mock.patch("core.shadow._ACTIVE_STREAM", cur), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            self.assertEqual(protocol_reply((other, 1), "raid_start"), (None, None))

    def test_meta_record_has_no_values_and_counts_unmapped(self):
        with tempfile.TemporaryDirectory() as d:
            sess = ShadowSession(d, mode="shadow")
            sess.started = True
            sess.semantic_path = Path(d) / "shadow.jsonl"
            sess.meta_path = Path(d) / "frames.jsonl"
            sess._on_record({"kind": "down", "ok": True, "type": "M2C_NewThing",
                             "full": "GameCore.X.M2C_NewThing", "bytes": 42,
                             "value": {"secret_field_value": 123}, "ts": 1.0})
            sess._on_record({"kind": "down", "ok": True, "type": "CharacterAp",
                             "full": "GameCore.Characters.CharacterAp", "bytes": 20,
                             "value": {}, "ts": 2.0})
            sess._on_record({"kind": "up", "ok": True, "type": "C2M_SendUpdate",
                             "full": "GameCore.Characters.C2M_SendUpdate", "bytes": 17,
                             "value": {}, "ts": 3.0})
            sess._on_record({"kind": "down", "ok": False, "error": "bad frame", "bytes": 9, "ts": 4.0})
            summary = sess.stop()
            self.assertEqual(summary["frames"], 4)
            self.assertEqual(summary["down"], 3)
            self.assertEqual(summary["up"], 1)
            self.assertEqual(summary["unmapped_down_types"], {"M2C_NewThing": 1})
            lines = [json.loads(x) for x in sess.meta_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 5)  # 4 帧 + 1 摘要
            first = lines[0]
            self.assertEqual(first["type"], "M2C_NewThing")
            self.assertEqual(first["bytes"], 42)
            self.assertNotIn("value", first)
            self.assertNotIn("secret_field_value", sess.meta_path.read_text(encoding="utf-8"))
            self.assertIn("summary", lines[-1])


if __name__ == "__main__":
    unittest.main()