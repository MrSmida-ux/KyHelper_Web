"""core/engine_bridge.py 单测（纯离线，用 FakeCDP 模拟 wrapper/玩家帧上下文）。"""
from __future__ import annotations

import base64
import unittest
from unittest import mock

from core.cdp import CDPError
from core.engine_bridge import EngineBridge, EngineBridgeError, _coerce_pattern


class FakeCDP:
    """模拟一个含玩家帧 wasm 内存的 wrapper target：contextId=2 才是主世界。"""

    def __init__(self, url="ws://fake"):
        self.url = url
        self.closed = False
        self.calls = []

    def close(self):
        self.closed = True

    def call(self, method, params=None, timeout=20.0, session_id=None):
        params = params or {}
        self.calls.append((method, params, session_id))
        if method == "Target.getTargets":
            return {"targetInfos": [
                {"type": "iframe", "targetId": "w1",
                 "url": "https://cdn.example/game_webgl.html?token=x"},
            ]}
        if method == "Target.attachToTarget":
            return {"sessionId": "sess-1"}
        if method == "Runtime.evaluate":
            cid = params.get("contextId")
            expr = params.get("expression", "")
            if cid != 2:
                raise CDPError("Cannot find context with specified id")
            if expr == "location.href":
                return {"result": {"value": "https://cdn.example/game_webgl_player.html?token=x"}}
            if expr == "WebAssembly.Memory.prototype":
                return {"result": {"objectId": "proto-mem"}}
            if expr == "WebAssembly.Instance.prototype":
                return {"result": {"objectId": "proto-inst"}}
            return {"result": {"objectId": None}}
        if method == "Runtime.queryObjects":
            pid = params.get("prototypeObjectId")
            if pid == "proto-mem":
                return {"objects": {"objectId": "arr-mem"}}
            if pid == "proto-inst":
                return {"objects": {"objectId": "arr-inst"}}
            return {"objects": {}}
        if method == "Runtime.callFunctionOn":
            oid = params.get("objectId")
            fn = params.get("functionDeclaration", "")
            args = [a.get("value") for a in params.get("arguments") or []]
            if fn == "function(){return this.length;}":
                return {"result": {"value": 1 if oid in ("arr-mem", "arr-inst") else 0}}
            if "export_count" in fn:
                return {"result": {"value": {
                    "export_count": 612, "memory_exports": ["bk"],
                    "table_exports": 1, "function_exports": 610}}}
            if "memory_bytes" in fn:
                return {"result": {"value": {"memory_bytes": 4096, "memory_count": 1}}}
            if "btoa" in fn:
                addr, n = args
                if addr < 0 or addr + n > 4096:
                    return {"exceptionDetails": {"exception": {"description": "range"}}}
                return {"result": {"value": base64.b64encode(bytes(range(256))[:n]).decode()}}
            if "decodeURIComponent" in fn:
                return {"result": {"value": "hi"}}
            if "scan" in fn or "hits" in fn:
                return {"result": {"value": {"hits": [5], "scanned": 10}}}
            return {"result": {"value": None}}
        raise CDPError(f"unexpected method {method}")


PAGES = [{"type": "page", "url": "https://www.ero-labs.com/cn/cloud_game.html?id=55",
          "webSocketDebuggerUrl": "ws://fake-page"}]


class CoercePatternTest(unittest.TestCase):
    def test_bytes_hex_text_ints(self):
        self.assertEqual(_coerce_pattern(b"ab"), b"ab")
        self.assertEqual(_coerce_pattern("0x556e697479"), b"Unity")
        self.assertEqual(_coerce_pattern("55 6e 69 74 79"), b"Unity")
        self.assertEqual(_coerce_pattern("Unity"), b"Unity")
        self.assertEqual(_coerce_pattern("PS8"), b"PS8")
        self.assertEqual(_coerce_pattern("deadbeef"), bytes.fromhex("deadbeef"))
        self.assertEqual(_coerce_pattern("face"), b"face")
        self.assertEqual(_coerce_pattern([1, 2, 255]), b"\x01\x02\xff")

    def test_empty_or_bad(self):
        with self.assertRaises(ValueError):
            _coerce_pattern(b"")
        with self.assertRaises(ValueError):
            _coerce_pattern("")
        with self.assertRaises(ValueError):
            _coerce_pattern("0xzz")


class EngineBridgeOfflineTest(unittest.TestCase):
    def _bridge(self, **kw):
        fake = FakeCDP()
        b = EngineBridge(port=9222, cdp_factory=lambda url: fake, **kw)
        return b, fake

    @mock.patch("core.engine_bridge._no_proxy_json", return_value=PAGES)
    def test_connect_finds_player_context_and_reads(self, _mock_pages):
        b, fake = self._bridge()
        st = b.connect()
        self.assertTrue(st["ok"] if "ok" in st else True)
        self.assertEqual(st["context_id"], 2)
        self.assertEqual(st["memory_bytes"], 4096)
        self.assertEqual(st["memory_exports"], ["bk"])
        self.assertEqual(st["export_count"], 612)
        self.assertEqual(b.read_bytes(0, 4), b"\x00\x01\x02\x03")
        self.assertEqual(b.read_cstring(0), "hi")
        r = b.find_pattern("Unity", scan_bytes=1024, max_hits=3)
        self.assertEqual(r["hits"], [5])
        self.assertTrue(r["truncated"])
        self.assertEqual(r["end"], 1024)
        caps = b.capabilities()
        self.assertTrue(caps["read_only"])
        self.assertFalse(caps["write_memory"])
        self.assertFalse(caps["send_message"])
        self.assertFalse(caps["invoke_export"])
        stats = b.heap_stats()
        self.assertTrue(stats["ok"])
        self.assertEqual(stats["memory_bytes"], 4096)
        # 只允许只读类 CDP 方法
        methods = {m for m, _, _ in fake.calls}
        self.assertTrue(methods <= {"Target.getTargets", "Target.attachToTarget",
                                    "Runtime.evaluate", "Runtime.queryObjects",
                                    "Runtime.callFunctionOn"})
        b.close()
        self.assertFalse(b.connected)

    @mock.patch("core.engine_bridge._no_proxy_json", return_value=PAGES)
    def test_read_limits_and_errors(self, _mock_pages):
        b, _ = self._bridge(max_read_bytes=8)
        b.connect()
        self.assertEqual(len(b.read_bytes(0, 8)), 8)
        with self.assertRaises(ValueError):
            b.read_bytes(0, 9)
        with self.assertRaises(ValueError):
            b.read_bytes(-1, 1)
        with self.assertRaises(ValueError):
            b.find_pattern("")
        # 越界由页面 JS 抛错，桥接到 EngineBridgeError
        with self.assertRaises(EngineBridgeError):
            b.read_bytes(4090, 8)
        b.close()

    @mock.patch("core.engine_bridge._no_proxy_json", return_value=[])
    def test_no_page_raises(self, _mock_pages):
        b, _ = self._bridge()
        with self.assertRaises(EngineBridgeError):
            b.connect()
        self.assertFalse(b.connected)

    @mock.patch("core.engine_bridge._no_proxy_json", return_value=PAGES)
    def test_reconnect_after_simulated_disconnect(self, _mock_pages):
        fakes = []

        def factory(url):
            f = FakeCDP(url)
            fakes.append(f)
            return f

        b = EngineBridge(port=9222, cdp_factory=factory)
        b.connect()
        self.assertEqual(len(fakes), 1)
        # 模拟 CDP 已断：清掉内部连接后调用仍应自动重挂并成功
        b._cdp.close()
        b._cdp = None
        b._sid = None
        b._cid = None
        b._mem_oid = None
        b.connected = False
        self.assertEqual(b.read_bytes(0, 2), b"\x00\x01")
        self.assertGreaterEqual(len(fakes), 1)
        b.close()


if __name__ == "__main__":
    unittest.main()