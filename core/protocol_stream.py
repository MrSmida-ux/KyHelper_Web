"""只读协议实时帧管道（CDP Network 域 + 只读解码 + 状态/影子落盘）。

为什么用 CDP Network 域而不是页面 JS hook：
  云游戏页面是两级 iframe（cloud_game.html → game_webgl.html → game_webgl_player.html），
  活 WebSocket 在嵌套 player frame 的闭包里，JS 侧拿不到引用；而给外层 iframe target
  打开 Network 域后，Chrome 会直接推送该 target 内 socket 的 FrameSent / FrameReceived
  事件（含二进制 payloadData），纯只读、无需注入、也无需知道 socket 实例。

能力：
  - ProtocolStream.start() 后台线程持续收帧，自动解码；
  - 自动把解码消息喂给 ProtocolState（只读状态聚合）与可选 ShadowRecorder（语义证据落盘）；
  - wait_for(type, timeout)：事件驱动等待某类响应帧（线程安全，可多线程并发等待）；
  - 连接/页面刷新断开后自动重挂（reconnect=True），并记录错误与重连次数。

约束：绝不发送、重放、伪造任何协议帧；发送方向帧仅被动旁观、用于对齐时序。
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.request
from collections import Counter, deque
from pathlib import Path
from typing import Any, Callable

from core.cdp import CDP, CDPError
from core.protocol_codec import default_decoder
from core.protocol_state import ProtocolState, ShadowRecorder

# 已知但尚未解出的上行壳 typeCode（37B 上行帧，出现在登录/刷新/请求壳阶段，多次实跑
# 反复出现同一批值）。它们不是下行回执，登记为 known-unparsed 单列统计，不混进
# 真正的解码失败；后续拿到对应 schema 再迁出白名单。
KNOWN_UNPARSED_UPLINK_CODES = frozenset({
    "0x421b5d08", "0x9fb22dd8", "0x08659c78",
})
_UNKNOWN_CODE_RE = re.compile(r"unknown typeCode (0x[0-9a-fA-F]+)")


def is_known_unparsed(direction: str, error: str) -> bool:
    if direction != "up":
        return False
    m = _UNKNOWN_CODE_RE.search(str(error or ""))
    return bool(m and m.group(1).lower() in KNOWN_UNPARSED_UPLINK_CODES)


WS_EVENTS = (
    "Network.webSocketCreated",
    "Network.webSocketFrameSent",
    "Network.webSocketFrameReceived",
    "Network.webSocketFrameError",
    "Network.webSocketClosed",
)


def decode_ws_event(event: dict, dec, *, types_only: bool = False,
                    session_label: str = "") -> dict | None:
    """把一条 CDP Network.webSocket* 事件转成记录；非帧事件返回摘要记录。

    - 二进制帧（opcode=2，payloadData 为 base64）：交给 core.protocol_codec 解码；
    - 文本帧/控制帧：只记录 opcode 与长度，不改写内容；
    纯函数，便于单测，不触碰网络。
    """
    method = event.get("method") or ""
    p = event.get("params") or {}
    base = {"ts": time.time(), "session": session_label}
    if method == "Network.webSocketCreated":
        return {**base, "kind": "created", "url": p.get("url", "")}
    if method == "Network.webSocketClosed":
        return {**base, "kind": "closed", "requestId": p.get("requestId")}
    if method == "Network.webSocketFrameError":
        return {**base, "kind": "error", "requestId": p.get("requestId"),
                "message": str(p.get("errorMessage", ""))[:200]}
    if method not in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived"):
        return None
    direction = "up" if method.endswith("FrameSent") else "down"
    resp = p.get("response") or {}
    opcode = resp.get("opcode")
    payload_data = resp.get("payloadData") or ""
    if opcode == 2:
        try:
            raw = base64.b64decode(payload_data)
        except Exception as e:  # noqa: BLE001
            return {**base, "kind": direction, "requestId": p.get("requestId"),
                    "opcode": opcode, "ok": False, "error": f"base64: {e}"}
    else:
        raw = payload_data.encode("utf-8", "replace")
    rec: dict = {"ts": base["ts"], "session": session_label, "kind": direction,
                 "dir": direction, "requestId": p.get("requestId"),
                 "opcode": opcode, "bytes": len(raw)}
    if opcode != 2:
        rec["ok"] = False
        rec["error"] = f"non-binary opcode={opcode}"
        if opcode == 1:
            rec["text"] = raw.decode("utf-8", "replace")[:400]
        return rec
    try:
        msg = dec.decode_frame(raw)
        rec["ok"] = True
        rec["type"] = msg["type"]
        rec["full"] = msg["full"]
        rec["code"] = f"0x{msg['code']:08x}"
        if not types_only:
            rec["value"] = msg["value"]
        return rec
    except Exception as e:  # noqa: BLE001 - ProtocolDecodeError/任何格式异常都只记录不崩
        rec["ok"] = False
        rec["error"] = f"{type(e).__name__}: {e}"[:200]
        rec["head"] = raw[:24].hex()
        if is_known_unparsed(direction, rec["error"]):
            rec["known_unparsed"] = True
        return rec


def _connect(port: int = 9222):
    """连接顶层页并给顶层页 + 游戏 iframe target（含 wrapper）打开 Network 域。"""
    pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5))
    page = next(t for t in pages if t.get("type") == "page" and "cloud_game" in t.get("url", ""))
    cdp = CDP(page["webSocketDebuggerUrl"], timeout=12)
    sessions: list[tuple[str | None, str]] = [(None, "top")]
    try:
        tree = cdp.call("Target.getTargets", {}, timeout=6).get("targetInfos", [])
    except CDPError:
        tree = []
    for t in tree:
        if t.get("type") != "iframe":
            continue
        url = t.get("url", "")
        if "cloudfront.net" not in url and "game_webgl" not in url:
            continue
        try:
            sid = cdp.call("Target.attachToTarget",
                           {"targetId": t["targetId"], "flatten": True}, timeout=6)["sessionId"]
            label = "wrapper" if "game_webgl.html" in url and "player" not in url else (
                "player" if "player" in url else "iframe")
            sessions.append((sid, label))
        except CDPError:
            continue
    enabled: list[tuple[str | None, str]] = []
    for sid, label in sessions:
        try:
            cdp.call("Network.enable", {}, session_id=sid, timeout=8)
            enabled.append((sid, label))
        except CDPError:
            continue
    # wrapper 里的 player 是嵌套子 target：只给外层开 Network 在部分 Chrome
    # 版本上收不到子帧 WebSocket 事件；对 wrapper 开 flatten 自动挂载，
    # 并把子 target 一并加入收帧会话（只读，不发业务帧）。
    for sid, label in list(enabled):
        if not sid or label != "wrapper":
            continue
        try:
            cdp.call("Target.setAutoAttach", {
                "autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True,
            }, session_id=sid, timeout=6)
        except CDPError:
            continue
        deadline = time.time() + 1.2
        while time.time() < deadline:
            attached = cdp.take_events("Target.attachedToTarget", limit=20)
            if not attached:
                time.sleep(0.05)
                continue
            for ev in attached:
                info = (ev.get("params") or {}).get("targetInfo") or {}
                child_sid = (ev.get("params") or {}).get("sessionId")
                if not child_sid or any(s == child_sid for s, _ in enabled):
                    continue
                url = info.get("url", "")
                child_label = "player" if "player" in url else "child"
                try:
                    cdp.call("Network.enable", {}, session_id=child_sid, timeout=6)
                except CDPError:
                    continue
                enabled.append((child_sid, child_label))
            break
    if not enabled:
        cdp.close()
        raise CDPError("没有可用的 CDP target 可打开 Network 域")
    return cdp, enabled


def _matches(rec: dict, expected: Any) -> bool:
    if not rec.get("ok"):
        return False
    if callable(expected):
        try:
            return bool(expected(rec))
        except Exception:  # noqa: BLE001
            return False
    if isinstance(expected, str):
        return rec.get("type") == expected or rec.get("full") == expected
    if isinstance(expected, (set, frozenset, list, tuple)):
        return rec.get("type") in expected or rec.get("full") in expected
    return False


class ProtocolStream:
    """后台收帧管道 + 事件驱动等待；线程安全，可随时 start/stop/重连。"""

    def __init__(self, port: int = 9222, *,
                 on_record: Callable[[dict], None] | None = None,
                 shadow_path: str | Path | None = None,
                 reconnect: bool = True,
                 history: int = 500):
        self.port = port
        self.on_record = on_record
        self.recorder = ShadowRecorder(shadow_path) if shadow_path else None
        self.reconnect = reconnect
        self.state = ProtocolState()
        self._dec = default_decoder()
        self._history: deque[dict] = deque(maxlen=max(10, history))
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._seq = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cdp: CDP | None = None
        self._sessions: list[tuple[str | None, str]] = []
        self._seen_sig: set[tuple] = set()
        self.connected = False
        self.connect_count = 0
        self.reconnect_count = 0
        self.last_error = ""
        self.counts: Counter[str] = Counter()
        self.frame_counts: Counter[str] = Counter()

    # ------------------------------------------------------------ 生命周期
    def start(self, wait_connect: float = 8.0) -> "ProtocolStream":
        if self._thread and self._thread.is_alive():
            return self
        self._stop.clear()
        do_connect = threading.Event()

        def run():
            # 首次连接同步完成，失败由 start() 抛出；之后断线自动重连
            try:
                self._attach()
            except Exception as e:  # noqa: BLE001
                self.last_error = str(e)[:200]
                do_connect.set()
                return
            do_connect.set()
            self._loop()

        self._thread = threading.Thread(target=run, name="protocol-stream", daemon=True)
        self._thread.start()
        if not do_connect.wait(wait_connect):
            raise CDPError("协议流首次连接超时")
        if not self.connected:
            raise CDPError(f"协议流连接失败：{self.last_error}")
        return self

    def stop(self) -> None:
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        cdp = self._cdp
        if cdp is not None:
            try:
                cdp.close()
            except Exception:  # noqa: BLE001
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.connected = False

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False

    def _attach(self) -> None:
        cdp, sessions = _connect(self.port)
        self._cdp = cdp
        self._sessions = sessions
        self._seen_sig.clear()
        self.connected = True
        self.connect_count += 1
        with self._lock:
            self.state = self.state  # 保持状态跨重连累积
            self._cv.notify_all()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._poll_once()
            except Exception as e:  # noqa: BLE001 - 断线/超时统一走重连
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                self.connected = False
                with self._cv:
                    self._cv.notify_all()
                old = self._cdp
                if old is not None:
                    try:
                        old.close()
                    except Exception:  # noqa: BLE001
                        pass
                if not self.reconnect:
                    break
                # 1s 起步退避，最长 5s，期间可被 stop() 打断
                delay = 1.0
                while delay > 0 and not self._stop.is_set():
                    time.sleep(0.5)
                    delay -= 0.5
                if self._stop.is_set():
                    break
                try:
                    self._attach()
                    self.reconnect_count += 1
                except Exception as e:  # noqa: BLE001
                    self.last_error = f"reconnect: {type(e).__name__}: {e}"[:200]
                    time.sleep(1.0)
                    continue
            time.sleep(0.2)

    def _poll_once(self) -> None:
        cdp = self._cdp
        if cdp is None:
            raise CDPError("未连接")
        for method in WS_EVENTS:
            for ev in cdp.take_events(method, limit=200):
                sid = ev.get("sessionId")
                if sid:
                    label = next((lb for s, lb in self._sessions if s == sid), "iframe")
                else:
                    label = "top"
                if method in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived"):
                    p = ev.get("params") or {}
                    sig = (p.get("requestId"), p.get("timestamp"), method)
                    if sig in self._seen_sig:
                        continue
                    self._seen_sig.add(sig)
                    if len(self._seen_sig) > 4000:
                        self._seen_sig.clear()
                rec = decode_ws_event(ev, self._dec, types_only=False, session_label=label)
                if rec is not None:
                    self._publish(rec)

    # ------------------------------------------------------------ 分发
    def _publish(self, rec: dict) -> None:
        kind = rec.get("kind")
        with self._cv:
            self._seq += 1
            rec["_seq"] = self._seq
            self._history.append(rec)
            if kind in ("up", "down"):
                if rec.get("ok"):
                    self.frame_counts[f"{kind}:{rec.get('type')}"] += 1
                else:
                    self.frame_counts[f"{kind}:?err"] += 1
            else:
                self.counts[str(kind)] += 1
            self._cv.notify_all()

        # 状态聚合 & 影子落盘（只在下行解码成功时；发送帧仅旁观不落敏感内容）
        if kind == "down" and rec.get("ok"):
            msg = {
                "type": rec.get("type"),
                "full": rec.get("full"),
                "code": int(str(rec.get("code", "0x0")), 16),
                "value": rec.get("value") or {},
            }
            try:
                self.state.update(msg)
            except Exception as e:  # noqa: BLE001
                self.last_error = f"state: {type(e).__name__}: {e}"[:200]
            if self.recorder is not None:
                try:
                    self.recorder.record(msg, direction="recv", ts=rec.get("ts"))
                except Exception as e:  # noqa: BLE001
                    self.last_error = f"recorder: {type(e).__name__}: {e}"[:200]
        if self.on_record is not None:
            try:
                self.on_record(rec)
            except Exception:  # noqa: BLE001 - 回调异常不能拖垮收帧线程
                pass

    # ------------------------------------------------------------ 查询/等待
    @property
    def seq(self) -> int:
        with self._lock:
            return self._seq

    def history(self, since_seq: int = 0, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = [r for r in self._history if r.get("_seq", 0) > since_seq]
        return rows[-limit:]

    def wait_for(self, expected: Any, timeout: float = 15.0, *,
                 direction: str | None = "down", since_seq: int | None = None) -> dict | None:
        """等待一条匹配的解码帧；返回记录（含 _seq）或 None（超时/流断开）。

        expected: 消息类型名（"M2C_UpdateQuest"）、全名、类型集合或 callable(rec)。
        since_seq: 只匹配序号大于该值的帧（动作前先取 stream.seq 可避免旧帧误命中）。
        """
        deadline = time.time() + max(0.0, timeout)
        with self._cv:
            cursor = self._seq if since_seq is None else since_seq
            while True:
                for rec in self._history:
                    if rec.get("_seq", 0) <= cursor:
                        continue
                    if direction is not None and rec.get("kind") != direction:
                        continue
                    if _matches(rec, expected):
                        return dict(rec)
                if self._stop.is_set():
                    return None
                left = deadline - time.time()
                if left <= 0:
                    return None
                self._cv.wait(min(left, 0.5))

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self.connected,
                "connect_count": self.connect_count,
                "reconnect_count": self.reconnect_count,
                "last_error": self.last_error,
                "sessions": [lb for _, lb in self._sessions],
                "frames": dict(self.frame_counts),
                "events": dict(self.counts),
                "state": self.state.snapshot(),
            }