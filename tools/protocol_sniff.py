#!/usr/bin/env python3
"""只读 WebSocket 协议嗅探/解码探针（CDP Network 域，附加到运行中的游戏页面）。

路线说明（2026-12-26 实测）：
  云游戏是两级 iframe：cloud_game.html → game_webgl.html(外层) → game_webgl_player.html(内层)，
  活 WebSocket 在嵌套 player frame 里，页面 JS 上下文拿不到引用；
  但给外层 iframe target 打开 CDP Network 域后，浏览器会直接推送该 target 内 socket 的
  Network.webSocketFrameSent / FrameReceived 事件（含二进制 payloadData，base64），
  无需注入、无需页面上下文、也无需知道 socket 实例。

- 纯只读：不发送、不重放、不修改任何协议数据；发送方向（sent）仅被动旁观。
- 收到的二进制帧用 core.protocol_codec 解码为「消息类型 + 字段值」，
  写入 logs/protocol-shadow/proto_<时间>.jsonl，作为后续「协议主路径 / 影子对账」的现场证据。
- 只输出类型与长度摘要到控制台；完整内容仅落本地日志（不要提交到仓库）。

用法（游戏已在浏览器里登录并显示主页）：
  .venv-build\\Scripts\\python.exe tools\\protocol_sniff.py --seconds 60
  ... --types-only    # 不记录字段值，只记录消息类型与长度

提示：主页空闲时客户端约每 30 秒发一次 C2M_SendUpdate 心跳，建议 --seconds >= 40 确认链路；
      进入任务/信箱/战斗等页面时下行帧会明显变多。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.cdp import CDPError  # noqa: E402
from core.protocol_codec import ProtocolDecodeError, default_decoder  # noqa: E402

from core.protocol_stream import WS_EVENTS, _connect as connect_targets, decode_ws_event  # noqa: E402


def attach(port: int = 9222):
    """连接顶层页并给顶层页与游戏 iframe target（含外层 wrapper）打开 Network 域。"""
    return connect_targets(port)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--out", default="")
    ap.add_argument("--types-only", action="store_true",
                    help="只记录消息类型与长度，不记录字段值")
    args = ap.parse_args(argv)

    dec = default_decoder()
    cdp, sessions = attach(args.port)
    print("NETWORK_ENABLED", json.dumps([label for _, label in sessions], ensure_ascii=False))
    outdir = ROOT / "logs" / "protocol-shadow"
    outdir.mkdir(parents=True, exist_ok=True)
    path = Path(args.out) if args.out else outdir / f"proto_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    print("OUT", path)
    counts: Counter[str] = Counter()
    total = 0
    seen_sig: set[tuple] = set()
    end = time.time() + args.seconds
    with path.open("a", encoding="utf-8") as f:
        while time.time() < end:
            for method in WS_EVENTS:
                for ev in cdp.take_events(method, limit=200):
                    sid = ev.get("sessionId")
                    label = next((lb for s, lb in sessions if s == sid), "") if sid else "top"
                    # 顶层与 iframe 可能重复推送同一事件：按 requestId+时间戳+方向去重
                    if method in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived"):
                        p = ev.get("params") or {}
                        sig = (p.get("requestId"), p.get("timestamp"), method)
                        if sig in seen_sig:
                            continue
                        seen_sig.add(sig)
                    rec = decode_ws_event(ev, dec, types_only=args.types_only,
                                          session_label=label)
                    if rec is None:
                        continue
                    kind = rec.get("kind")
                    if kind == "created":
                        print("WS_CREATED", rec.get("url", "")[:90])
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        continue
                    if kind == "closed":
                        print("WS_CLOSED", rec.get("requestId"))
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        continue
                    if kind == "error":
                        print("WS_ERROR", rec.get("message"))
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        continue
                    total += 1
                    if rec.get("ok"):
                        counts[f"{kind}:{rec['type']}"] += 1
                        print("FRAME", kind, rec["type"], f"{rec.get('bytes', 0)}B")
                    else:
                        counts[f"{kind}:?err"] += 1
                        print("FRAME", kind, "UNDECODED", rec.get("error", "")[:100])
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            time.sleep(0.25)
    cdp.close()
    print("DONE", total, dict(counts))
    if total == 0:
        print("WARN 未捕获到任何 WebSocket 帧：主页空闲时心跳约 30s 一次，"
              "请把 --seconds 调到 40 以上；若仍为 0，检查游戏是否已断线重连。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
