"""core/protocol_stream.py 的纯本地测试（不连 Chrome）。"""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from core.protocol_stream import ProtocolStream, is_known_unparsed


def _ap_rec(ap: int = 57) -> dict:
    return {
        "kind": "down", "ok": True, "dir": "down",
        "type": "CharacterAp", "full": "GameCore.Characters.CharacterAp",
        "code": "0xeea5b5b8",
        "value": {"Ap": ap, "LastAp": {}, "FullAp": {}, "FullApHint": {}},
        "ts": 100.0,
    }


class ProtocolStreamLocalTest(unittest.TestCase):
    def test_known_unparsed_uplink_classification(self):
        self.assertTrue(is_known_unparsed("up", "ProtocolDecodeError: unknown typeCode 0x421b5d08"))
        self.assertTrue(is_known_unparsed("up", "unknown typeCode 0x9FB22DD8"))
        self.assertFalse(is_known_unparsed("down", "unknown typeCode 0x421b5d08"))
        self.assertFalse(is_known_unparsed("up", "unknown typeCode 0xdeadbeef"))
        self.assertFalse(is_known_unparsed("up", "trailing 129 bytes"))

    def test_publish_updates_state_and_shadow(self):
        with tempfile.TemporaryDirectory() as d:
            shadow = Path(d) / "shadow.jsonl"
            stream = ProtocolStream(shadow_path=shadow)
            stream._publish(_ap_rec(57))
            stream._publish(_ap_rec(58))
            st = stream.state.snapshot()
            self.assertEqual(st["ap"]["ap"], 58)
            self.assertEqual(st["seen"]["ap"], 2)
            lines = shadow.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn('"kind": "ap"', lines[0])
            self.assertNotIn("request_id", lines[0])

    def test_wait_for_receives_future_frame(self):
        stream = ProtocolStream()
        since = stream.seq
        result = {}

        def waiter():
            result["rec"] = stream.wait_for("CharacterAp", timeout=3.0, since_seq=since)

        th = threading.Thread(target=waiter)
        th.start()
        time.sleep(0.15)
        stream._publish(_ap_rec(61))
        th.join(timeout=4)
        self.assertIsNotNone(result.get("rec"))
        self.assertEqual(result["rec"]["type"], "CharacterAp")
        self.assertEqual(result["rec"]["value"]["Ap"], 61)
        # 旧帧不会再次命中：从最新 seq 起等应该超时
        self.assertIsNone(stream.wait_for("CharacterAp", timeout=0.15))

    def test_wait_for_predicate_and_direction(self):
        stream = ProtocolStream()
        stream._publish({"kind": "up", "ok": True, "type": "C2M_SendUpdate",
                         "full": "GameCore.Characters.C2M_SendUpdate",
                         "code": "0x650e4ad4", "value": {}, "ts": 1.0})
        # 默认只等下行
        self.assertIsNone(stream.wait_for("C2M_SendUpdate", timeout=0.1))
        rec = stream.wait_for(lambda r: r.get("type") == "C2M_SendUpdate", timeout=0.1, direction="up",
                              since_seq=0)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["kind"], "up")
        # 定向等待能跳过旧帧（since_seq=0），但不会重复消费
        self.assertIsNone(stream.wait_for(("CharacterAp", "CharacterBp"), timeout=0.1))

    def test_stop_unblocks_waiter(self):
        stream = ProtocolStream()
        result = {}

        def waiter():
            result["rec"] = stream.wait_for("CharacterAp", timeout=5.0)

        th = threading.Thread(target=waiter)
        th.start()
        time.sleep(0.1)
        stream.stop()
        th.join(timeout=2)
        self.assertFalse(th.is_alive())
        self.assertIsNone(result.get("rec"))

    def test_history_and_stats(self):
        stream = ProtocolStream()
        stream._publish(_ap_rec(10))
        stream._publish({"kind": "created", "url": "wss://example.invalid/ws", "ts": 1.0})
        hist = stream.history(since_seq=0)
        self.assertEqual(len(hist), 2)
        self.assertEqual(stream.history(since_seq=1)[0]["kind"], "created")
        st = stream.stats()
        self.assertEqual(st["frames"], {"down:CharacterAp": 1})
        self.assertEqual(st["state"]["ap"]["ap"], 10)


if __name__ == "__main__":
    unittest.main()