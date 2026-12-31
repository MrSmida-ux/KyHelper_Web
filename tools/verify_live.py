"""现场只读体检：本地引擎 wasm 桥 + 协议 WebSocket 帧流（不发帧/不写内存/不点界面）。

用法（游戏页面已打开、Chrome 开着 9222 调试端口）：
    .venv-build\\Scripts\\python.exe tools\\verify_live.py
    .venv-build\\Scripts\\python.exe tools\\verify_live.py --heartbeat-timeout 45

退出码 0 表示两项都通过；1 表示至少一项失败（失败原因会打印出来）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.engine_bridge import EngineBridge  # noqa: E402
from core.protocol_stream import ProtocolStream  # noqa: E402


def check_engine(port: int) -> tuple[bool, dict]:
    b = EngineBridge(port=port)
    try:
        st = b.connect()
        sample = b.read_bytes(0x100000, 16).hex()
        hit = b.find_pattern("Unity", scan_bytes=16 << 20, max_hits=3)
        out = {
            "ok": True,
            "memory_bytes": st.get("memory_bytes"),
            "memory_exports": st.get("memory_exports"),
            "export_count": st.get("export_count"),
            "function_exports": st.get("function_exports"),
            "context_id": st.get("context_id"),
            "read16_at_1MB": sample,
            "find_Unity_hits": hit.get("hits", [])[:3],
            "find_Unity_scanned": hit.get("scanned"),
        }
        ok = bool(st.get("memory_bytes")) and int(st.get("export_count") or 0) > 0
        return ok, out
    except Exception as e:  # noqa: BLE001
        return False, {"ok": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        b.close()


def check_stream(port: int, timeout: float) -> tuple[bool, dict]:
    s = ProtocolStream(port=port, reconnect=False)
    try:
        s.start(wait_connect=6.0)
        t0 = time.time()
        rec = s.wait_for("C2M_SendUpdate", timeout=timeout, direction="up")
        if rec is None:
            # 没等到心跳就看窗口里有没有任一条已解帧
            hist = s.history(limit=5)
            rec = hist[-1] if hist else None
        out = {
            "ok": bool(rec is not None and rec.get("ok")),
            "connected": bool(s.connected),
            "waited_seconds": round(time.time() - t0, 1),
            "frame": None if rec is None else {
                "kind": rec.get("kind"), "type": rec.get("type"),
                "bytes": rec.get("bytes"), "ok": rec.get("ok"),
                "error": rec.get("error"),
            },
            "state_seen": dict(s.state.seen),
        }
        return out["ok"], out
    except Exception as e:  # noqa: BLE001
        return False, {"ok": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        s.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="KyHelper_Web 现场只读体检")
    ap.add_argument("--port", type=int, default=9222, help="Chrome 调试端口（默认 9222）")
    ap.add_argument("--heartbeat-timeout", type=float, default=40.0,
                    help="等待心跳/任一条已解帧的最长秒数（默认 40）")
    args = ap.parse_args()

    ok_engine, engine = check_engine(args.port)
    print("== 本地引擎 wasm 桥（只读）==")
    print(json.dumps(engine, ensure_ascii=False, indent=2))
    ok_stream, stream = check_stream(args.port, args.heartbeat_timeout)
    print("== 协议 WS 只读帧流 ==")
    print(json.dumps(stream, ensure_ascii=False, indent=2))
    ok = ok_engine and ok_stream
    print("== 结果 ==")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())