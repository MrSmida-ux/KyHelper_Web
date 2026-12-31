"""tools/protocol_sniff.py 的 CDP 事件转换纯函数测试（不连浏览器）。"""
from __future__ import annotations

import base64
import unittest

from core.protocol_codec import default_decoder
from tools.protocol_sniff import decode_ws_event

# 2026-12-26 实测捕获的客户端心跳：C2M_SendUpdate 空消息（无账号内容）
HEARTBEAT_B64 = "DQAAAAUAAAAFAAAA1EoOZQA="


def _frame_event(b64: str, *, received: bool = False, opcode: int = 2) -> dict:
    return {
        "method": "Network.webSocketFrameReceived" if received else "Network.webSocketFrameSent",
        "params": {
            "requestId": "1.1",
            "timestamp": 1.0,
            "response": {"opcode": opcode, "mask": True, "payloadData": b64},
        },
    }


class ProtocolSniffEventTest(unittest.TestCase):
    def setUp(self):
        self.dec = default_decoder()

    def test_decode_sent_heartbeat(self):
        rec = decode_ws_event(_frame_event(HEARTBEAT_B64), self.dec, session_label="wrapper")
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["dir"], "up")
        self.assertEqual(rec["type"], "C2M_SendUpdate")
        self.assertEqual(rec["bytes"], 17)
        self.assertIn("value", rec)
        self.assertEqual(rec["session"], "wrapper")

    def test_types_only_drops_values(self):
        rec = decode_ws_event(_frame_event(HEARTBEAT_B64, received=True), self.dec,
                              types_only=True)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["dir"], "down")
        self.assertNotIn("value", rec)

    def test_undecoded_and_non_binary(self):
        raw = base64.b64encode(b"not-a-frame").decode()
        rec = decode_ws_event(_frame_event(raw), self.dec)
        self.assertFalse(rec["ok"])
        self.assertIn("head", rec)
        txt = decode_ws_event(_frame_event("hello", opcode=1), self.dec)
        self.assertFalse(txt["ok"])
        self.assertEqual(txt["text"], "hello")

    def test_lifecycle_events(self):
        c = decode_ws_event({"method": "Network.webSocketCreated",
                             "params": {"url": "wss://example.invalid/ws"}}, self.dec)
        self.assertEqual(c["kind"], "created")
        self.assertEqual(c["url"], "wss://example.invalid/ws")
        cl = decode_ws_event({"method": "Network.webSocketClosed",
                              "params": {"requestId": "1.1"}}, self.dec)
        self.assertEqual(cl["kind"], "closed")
        er = decode_ws_event({"method": "Network.webSocketFrameError",
                              "params": {"requestId": "1.1", "errorMessage": "boom"}}, self.dec)
        self.assertEqual(er["kind"], "error")
        self.assertEqual(er["message"], "boom")


if __name__ == "__main__":
    unittest.main()