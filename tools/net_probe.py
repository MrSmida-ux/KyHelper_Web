#!/usr/bin/env python3
"""只读观察当前网页及其 iframe 的 HTTP/WebSocket 业务事件。

不发送、不重放、不改写请求；不记录 URL 查询参数、请求体、Cookie 或 Token。
输出位于 logs/net-evidence/，默认只保留脱敏后的 JSON 响应结构。
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.cdp import CDP  # noqa: E402

SENSITIVE_KEY = re.compile(
    r"(token|jwt|cookie|authorization|password|passwd|secret|session|"
    r"account|user_?id|player_?id|role_?id|guid|device)", re.I)
INTERESTING_HOST = re.compile(r"(funyours|ebuajk|cardoz|game|api|gateway)", re.I)
SKIP_PATH = re.compile(r"\.(js|wasm|data|png|jpg|jpeg|webp|mp3|css|hash)(\?|$)", re.I)


def clean_url(value: str) -> str:
    try:
        u = urlsplit(value)
        return f"{u.scheme}://{u.netloc}{u.path}"
    except Exception:
        return ""


def redact(value, key: str = "", depth: int = 0):
    if depth > 8:
        return "<max-depth>"
    if SENSITIVE_KEY.search(key):
        return "<redacted>"
    if isinstance(value, dict):
        return {str(k): redact(v, str(k), depth + 1)
                for k, v in list(value.items())[:120]}
    if isinstance(value, list):
        return [redact(v, key, depth + 1) for v in value[:30]]
    if isinstance(value, str):
        if len(value) > 240:
            return value[:240] + f"...<{len(value)} chars>"
        # 即使键名普通，也不把长得像 JWT 的字符串写入证据。
        if value.count(".") == 2 and len(value) > 80:
            return "<jwt-like-redacted>"
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return f"<{type(value).__name__}>"


def find_page(port: int) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
        targets = json.load(r)
    pages = [t for t in targets if t.get("type") == "page"]
    for t in pages:
        if "cloud_game" in t.get("url", ""):
            return t
    if not pages:
        raise RuntimeError("没有可连接的页面")
    return pages[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--seconds", type=float, default=45)
    ap.add_argument("--all-json", action="store_true",
                    help="也记录非游戏域名的 JSON（仍会脱敏）")
    args = ap.parse_args()

    page = find_page(args.port)
    cdp = CDP(page["webSocketDebuggerUrl"], timeout=10)
    cdp.call("Network.enable", {"maxTotalBufferSize": 20_000_000,
                                "maxResourceBufferSize": 5_000_000}, timeout=8)
    outdir = ROOT / "logs" / "net-evidence"
    outdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    outpath = outdir / f"net_{stamp}.jsonl"
    requests: dict[str, dict] = {}
    records: list[dict] = []
    ws_urls: dict[str, str] = {}
    counts = {"http": 0, "json": 0, "ws_recv": 0, "ws_sent": 0, "binary": 0}

    def emit(record: dict) -> None:
        records.append(record)
        with outpath.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        if record.get("kind") == "http" and record.get("interesting"):
            print(f"HTTP {record.get('status')} {record.get('method')} "
                  f"{record.get('url')} bytes={record.get('body_bytes', 0)}")
        elif record.get("kind") == "ws":
            print(f"WS {record['direction']} {record.get('url')} "
                  f"bytes={record.get('bytes', 0)} text={record.get('text_preview', '')[:100]}")

    print(f"只读监听 {args.seconds:.0f}s；证据：{outpath}")
    end = time.time() + args.seconds
    while time.time() < end:
        for ev in cdp.take_events("Network.requestWillBeSent", limit=300):
            p = ev.get("params", {})
            rid = str(p.get("requestId") or "")
            req = p.get("request", {})
            url = clean_url(req.get("url", ""))
            requests[rid] = {
                "url": url, "method": req.get("method", ""),
                "type": p.get("type", ""), "frame": p.get("frameId", ""),
            }
            if url and not SKIP_PATH.search(url):
                counts["http"] += 1

        for ev in cdp.take_events("Network.responseReceived", limit=300):
            p = ev.get("params", {})
            rid = str(p.get("requestId") or "")
            info = requests.setdefault(rid, {})
            resp = p.get("response", {})
            info.update(status=resp.get("status"), mime=resp.get("mimeType", ""))

        for ev in cdp.take_events("Network.loadingFinished", limit=300):
            p = ev.get("params", {})
            rid = str(p.get("requestId") or "")
            info = requests.pop(rid, {})
            url = info.get("url", "")
            if not url or SKIP_PATH.search(url):
                continue
            interesting = bool(INTERESTING_HOST.search(url)) or args.all_json
            body = None
            body_bytes = 0
            if interesting:
                try:
                    r = cdp.call("Network.getResponseBody", {"requestId": rid}, timeout=3)
                    raw = r.get("body", "") or ""
                    body_bytes = len(raw)
                    if r.get("base64Encoded"):
                        body_bytes = len(base64.b64decode(raw))
                        counts["binary"] += 1
                    elif "json" in str(info.get("mime", "")).lower() or raw[:1] in "{[":
                        try:
                            body = redact(json.loads(raw))
                            counts["json"] += 1
                        except Exception:
                            body = {"text_preview": raw[:200]}
                except Exception as e:
                    body = {"unavailable": type(e).__name__}
            emit({
                "kind": "http", "ts": round(time.time(), 3),
                "method": info.get("method"), "status": info.get("status"),
                "mime": info.get("mime"), "url": url,
                "interesting": interesting, "body_bytes": body_bytes,
                "body": body,
            })

        for ev in cdp.take_events("Network.webSocketCreated", limit=100):
            p = ev.get("params", {})
            rid = str(p.get("requestId") or "")
            url = clean_url(p.get("url", ""))
            ws_urls[rid] = url
            emit({"kind": "ws", "ts": round(time.time(), 3),
                  "direction": "created", "url": url})

        for method, direction in (("Network.webSocketFrameReceived", "recv"),
                                  ("Network.webSocketFrameSent", "sent")):
            for ev in cdp.take_events(method, limit=200):
                p = ev.get("params", {})
                rid = str(p.get("requestId") or "")
                resp = p.get("response", {})
                payload = resp.get("payloadData", "") or ""
                counts["ws_recv" if direction == "recv" else "ws_sent"] += 1
                preview = ""
                try:
                    preview = json.dumps(redact(json.loads(payload)), ensure_ascii=False)[:300]
                except Exception:
                    preview = "" if resp.get("opcode") == 2 else payload[:160]
                emit({"kind": "ws", "ts": round(time.time(), 3),
                      "direction": direction, "url": ws_urls.get(rid, ""),
                      "opcode": resp.get("opcode"), "bytes": len(payload),
                      "text_preview": preview})
        time.sleep(0.15)

    print("SUMMARY", json.dumps(counts, ensure_ascii=False), "records", len(records))
    cdp.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
