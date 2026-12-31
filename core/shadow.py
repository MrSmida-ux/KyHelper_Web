"""影子模式旁路（T8）：任务执行期间只读旁听协议，不影响任何执行决策。

用途：
  - 任务正常跑（仍用现有模板匹配路径），同时后台用 ProtocolStream 只读收帧；
  - 已知语义的消息落 logs/protocol-shadow/shadow_*.jsonl（不含原始 payload/token）；
  - 所有解码帧（含尚未写语义提取器的新消息）的类型/长度摘要落 frames_*.jsonl，
    方便下一轮补 T4 语义表（只记录类型名、字段名数量、长度，不记录字段值）；
  - 协议流连接失败/游戏断开/任何异常都只记警告并继续原任务，绝不改变任务结果。

配置：config.yaml 写 `protocol_evidence` 三态：
  - `off`：完全不连接协议流，不产生任何协议判定；
  - `shadow`（默认）：只读采集落盘，`protocol_mark()`/`protocol_reply()` 一律返回空，
    执行器严格忽略回执，任务决策与 `off` 完全一致；
  - `on`：执行器才采用协议回执（缺失/未匹配/异常仍退回模板路径）。
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from core.protocol_state import extract_evidence
from core.protocol_stream import ProtocolStream

_DEFAULTS = {"off", "shadow", "on"}

# 当前进程里正在运行的只读协议流（由 shadow_session 设置/清理）。
# 执行器只用来「按动作等对应下行回执」，绝不通过它发送任何帧。
_ACTIVE_STREAM = None
# 当前旁路模式；只有 mode == "on" 时执行器才允许读取回执影响决策。
_ACTIVE_MODE = "off"
_ACTIVE_LOCK = threading.Lock()


def active_stream():
    """返回当前活跃的只读 ProtocolStream（供诊断/影子采集）；未启用时返回 None。"""
    with _ACTIVE_LOCK:
        return _ACTIVE_STREAM


def active_mode() -> str:
    """当前生效的协议证据模式：off / shadow / on。"""
    with _ACTIVE_LOCK:
        return _ACTIVE_MODE


def protocol_enabled() -> bool:
    """执行器是否允许采用协议回执（仅 on 模式为 True）。"""
    return active_mode() == "on" and active_stream() is not None


def _set_active_stream(stream, mode: str = "off") -> None:
    global _ACTIVE_STREAM, _ACTIVE_MODE
    with _ACTIVE_LOCK:
        _ACTIVE_STREAM = stream
        _ACTIVE_MODE = mode if stream is not None else "off"


def protocol_mark():
    """动作前记下当前只读协议流游标。

    - `off` / `shadow`：返回 (None, -1)，保证影子模式严格零决策影响；
    - `on`：返回 (stream, seq)；旁路未连接/异常时同样返回 (None, -1)。
    """
    if not protocol_enabled():
        return None, -1
    s = active_stream()
    try:
        return (s, s.seq) if s is not None else (None, -1)
    except Exception:  # noqa: BLE001
        return None, -1


def protocol_reply(mark, action: str):
    """在动作之后收到的下行帧里找该动作的回执（只读，永不发帧）。

    返回 (rec, matched_result) 或 (None, None)。判定规则来自 core.evidence；
    仅 `on` 模式生效；没有协议流或没收到回执时调用方继续走原模板路径。
    """
    if not protocol_enabled():
        return None, None
    s, since = mark if mark else (None, -1)
    if s is None or s is not active_stream():
        return None, None
    try:
        rows = s.history(since_seq=since, limit=500)
    except Exception:  # noqa: BLE001
        return None, None
    from core.evidence import match_response
    fallback = (None, None)
    for rec in rows:
        if rec.get("kind") != "down" or not rec.get("ok"):
            continue
        msg = {"type": rec.get("type"), "value": rec.get("value") or {}}
        res = match_response(action, msg)
        if not res.get("matched"):
            continue
        # 有的动作会先来一条状态推送（如 M2C_UpdateIap），真正的结果枚举在其后到达。
        # 优先返回带明确结果的响应；只有伴随推送时先留作兜底，继续找主回执。
        if res.get("success") is not None or res.get("reason") != "no_result_enum":
            return rec, res
        if fallback[0] is None:
            fallback = (rec, res)
    return fallback


def protocol_wait(mark, action: str, timeout: float = 0.0, interval: float = 0.2):
    """在 timeout 内轮询等待某动作的回执（只读，不发帧）。

    回执常常比点击/弹窗晚一两帧到达；`protocol_reply` 是瞬时查询，这里补一个
    有界等待。若只收到无结果枚举的伴随推送，会继续等主回执到超时再返回该推送；
    超时仍没有回执则返回 (None, None) 交由模板路径兜底。
    """
    deadline = time.time() + max(0.0, float(timeout or 0))
    fallback = (None, None)
    while True:
        rec, res = protocol_reply(mark, action)
        if rec is not None:
            if res.get("success") is not None or res.get("reason") != "no_result_enum":
                return rec, res
            fallback = (rec, res)
        if time.time() >= deadline:
            return fallback
        time.sleep(max(0.05, float(interval)))


def mode_from_config(cfg: dict[str, Any] | None) -> str:
    raw = (cfg or {}).get("protocol_evidence", "shadow")
    # YAML 1.1 会把裸写的 on/off/yes/no 解析成布尔值；必须按布尔语义还原，
    # 否则 `protocol_evidence: on` 会被当成未知值退回 shadow（2026-12-27 实测踩坑）。
    if isinstance(raw, bool):
        return "on" if raw else "off"
    raw = str(raw or "shadow").strip().lower()
    if raw in ("0", "false", "no", "disabled"):
        return "off"
    if raw not in _DEFAULTS:
        return "shadow"
    return raw


class ShadowSession:
    """只读影子旁路；上下文退出时输出一行摘要并关闭连接。"""

    def __init__(self, root: str | Path, *, mode: str = "shadow", port: int = 9222,
                 log=None, tag: str = "") -> None:
        self.root = Path(root)
        self.mode = mode
        self.port = port
        self.log = log
        self.tag = tag
        self.stream: ProtocolStream | None = None
        self.started = False
        self.semantic_path: Path | None = None
        self.meta_path: Path | None = None
        self._lock = threading.Lock()
        self._type_counts: dict[str, int] = {}
        self._unknown_types: dict[str, int] = {}
        self._frames = 0
        self._down = 0
        self._up = 0
        self._errors = 0
        self._known_unparsed = 0

    def _log(self, level: str, msg: str) -> None:
        if self.log is not None:
            getattr(self.log, level, self.log.info)(msg)

    def start(self) -> bool:
        if self.mode == "off":
            return False
        outdir = self.root / "logs" / "protocol-shadow"
        outdir.mkdir(parents=True, exist_ok=True)
        stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
        self.semantic_path = outdir / f"shadow_{stamp}.jsonl"
        self.meta_path = outdir / f"frames_{stamp}.jsonl"
        try:
            self.stream = ProtocolStream(port=self.port, shadow_path=self.semantic_path,
                                         on_record=self._on_record)
            self.stream.start(wait_connect=6.0)
            self.started = True
            if self.mode in ("shadow", "on"):
                _set_active_stream(self.stream, self.mode)
            self._log("info", f"[protocol-shadow] 只读协议旁路已连接（{self.mode}），"
                              f"语义日志 logs/protocol-shadow/{self.semantic_path.name}")
            return True
        except Exception as e:  # noqa: BLE001 - 旁路失败绝不能影响任务
            self._log("warning", f"[protocol-shadow] 旁路未启用（{type(e).__name__}: {e}），"
                                 "任务继续走原有模板路径")
            self.stream = None
            self.started = False
            return False

    def _on_record(self, rec: dict) -> None:
        kind = rec.get("kind")
        if kind not in ("up", "down"):
            return
        mtype = rec.get("type") or ("?" + str(rec.get("error", ""))[:40] if not rec.get("ok") else "?")
        with self._lock:
            self._frames += 1
            if kind == "down":
                self._down += 1
            else:
                self._up += 1
            if not rec.get("ok"):
                if rec.get("known_unparsed"):
                    self._known_unparsed += 1
                else:
                    self._errors += 1
            self._type_counts[f"{kind}:{mtype}"] = self._type_counts.get(f"{kind}:{mtype}", 0) + 1
            if rec.get("ok") and kind == "down" and mtype not in _SEMANTIC_TYPES:
                mapped = extract_evidence({"type": mtype, "value": rec.get("value") or {}})
                if mapped is None:
                    self._unknown_types[mtype] = self._unknown_types.get(mtype, 0) + 1
        if self.meta_path is None:
            return
        # 原始帧摘要：只含类型/长度/会话，不含任何字段值或原始字节
        meta: dict[str, Any] = {
            "ts": rec.get("ts"), "dir": kind, "ok": bool(rec.get("ok")),
            "type": rec.get("type"), "full": rec.get("full"),
            "bytes": rec.get("bytes"), "session": rec.get("session"),
        }
        if not rec.get("ok"):
            meta["error"] = rec.get("error")
            if rec.get("known_unparsed"):
                meta["known_unparsed"] = True
        try:
            with self.meta_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(meta, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def stop(self) -> dict[str, Any]:
        stream, self.stream = self.stream, None
        summary: dict[str, Any] = {
            "mode": self.mode, "started": self.started,
            "frames": self._frames, "down": self._down, "up": self._up,
            "decode_errors": self._errors,
            "known_unparsed": self._known_unparsed,
            "types": dict(self._type_counts),
            "unmapped_down_types": dict(self._unknown_types),
            "semantic": stream.recorder.counts() if (stream and stream.recorder) else {},
            "semantic_log": str(self.semantic_path) if self.semantic_path else "",
            "meta_log": str(self.meta_path) if self.meta_path else "",
        }
        if stream is not None:
            if active_stream() is stream:
                _set_active_stream(None, "off")
            try:
                stream.stop()
            except Exception:  # noqa: BLE001
                pass
        if self.started:
            extra = f"，known-unparsed 上行壳 {self._known_unparsed}" if self._known_unparsed else ""
            self._log("info", f"[protocol-shadow] 收帧 {self._frames}（下行 {self._down}/"
                              f"上行 {self._up}/解码失败 {self._errors}{extra}），语义 {summary['semantic']}，"
                              f"未映射下行类型 {summary['unmapped_down_types']}")
        if self.meta_path is not None:
            try:
                with self.meta_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"summary": summary}, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return summary


_SEMANTIC_TYPES = {
    "CharacterAp", "CharacterBp", "AccountResource", "CharacterResource",
    "M2C_UpdateQuest", "M2C_Response",
}


@contextmanager
def shadow_session(root: str | Path, *, mode: str = "shadow", port: int = 9222,
                   log=None, tag: str = ""):
    """任务执行旁路上下文：yield ShadowSession（可能未启动）；永不向调用方抛异常。"""
    sess = ShadowSession(root, mode=mode, port=port, log=log, tag=tag)
    try:
        sess.start()
    except Exception:  # noqa: BLE001
        pass
    try:
        yield sess
    finally:
        try:
            sess.stop()
        except Exception:  # noqa: BLE001
            pass