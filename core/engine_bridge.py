"""T6 本地 Unity WebGL 引擎只读桥（零注入、零改内存、零发帧）。

背景：
  - 游戏实际跑在 `game_webgl.html`（wrapper）里的 `game_webgl_player.html` 子帧；
  - 玩家帧的主世界上下文（executionContextId=4 一类）里存在唯一的
    `WebAssembly.Instance` / `WebAssembly.Memory`（约 1.1GB 线性内存）；
  - wrapper 的全局 `gameInstance` 在页面脚本里永远是 null，拿不到实例；
    但可以用 CDP `Runtime.queryObjects(WebAssembly.Memory.prototype)` 在
    玩家帧主世界里找到内存对象，再用 `Runtime.callFunctionOn` 只读访问。

能力（全部只读）：
  - `heap_stats()`            线性内存大小、导出名统计、当前上下文信息
  - `read_bytes(addr, n)`     读取线性内存片段（有硬上限，避免把大 buffer 拖回 Python）
  - `read_cstring(addr)`      读 C 风格 UTF-8 字符串
  - `find_pattern(pat, ...)`  在线性内存里查找字节序列（在页面内扫描，只回地址）
  - `capabilities()`          能力登记；不提供 SendMessage/写内存/调游戏函数

连接失效/页面刷新后下一次调用自动重挂；每次读取都从 `memory.buffer` 重建
`Uint8Array` 视图，跨 memory.grow 不会拿到已 detach 的旧 buffer。
"""
from __future__ import annotations

import base64
import json
import threading
import time
import urllib.request
from typing import Any, Callable

from core.cdp import CDP, CDPError

DEFAULT_PORT = 9222
_MAX_READ_BYTES = 1 << 20          # 单次 read_bytes 硬上限 1MB
_DEFAULT_SCAN_BYTES = 128 << 20    # find_pattern 默认最多扫 128MB，避免卡死渲染线程


class EngineBridgeError(RuntimeError):
    """引擎桥不可用（未找到玩家帧/内存对象/连接断开等）。"""


def _coerce_pattern(pattern: Any) -> bytes:
    """把 bytes / bytearray / hex 字符串 / 文本字符串 / 整数序列 统一成 bytes。

    字符串：可选的 `0x` 前缀 + 全十六进制且偶数长度 → 按 hex 解析；
    否则按 UTF-8 文本编码（例如 "Unity"、"野猪型魔兽"）。
    """
    if isinstance(pattern, (bytes, bytearray, memoryview)):
        out = bytes(pattern)
    elif isinstance(pattern, str):
        text = pattern.strip()
        explicit_hex = text.lower().startswith("0x")
        hex_body = text[2:] if explicit_hex else text
        compact = hex_body.replace(" ", "").replace("\n", "").replace("\t", "")
        is_hex_chars = bool(compact) and len(compact) % 2 == 0 and all(
            c in "0123456789abcdefABCDEF" for c in compact)
        # 0x 前缀强制 hex；否则只有“含数字或带分隔空格”的 hex 串才按 hex，
        # 避免把 "face"/"dead" 这类英文单词误解析成字节序列。
        if explicit_hex and not is_hex_chars:
            raise ValueError("0x 开头的 pattern 必须全是合法十六进制且长度为偶数")
        if is_hex_chars and (explicit_hex or any(c.isdigit() for c in compact) or " " in text or len(compact) >= 8):
            out = bytes.fromhex(compact)
        else:
            out = text.encode("utf-8")
    else:
        try:
            out = bytes(int(x) & 0xFF for x in pattern)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"pattern 不支持的类型：{type(pattern).__name__}") from e
    if not out:
        raise ValueError("pattern 不能为空")
    return out


def _no_proxy_json(url: str, timeout: float = 5.0):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


class EngineBridge:
    """只读访问本地 Unity WebGL 引擎 wasm 线性内存。"""

    def __init__(self, port: int = DEFAULT_PORT, *,
                 cdp_factory: Callable[[str], CDP] | None = None,
                 ctx_scan_limit: int = 24,
                 default_scan_bytes: int = _DEFAULT_SCAN_BYTES,
                 max_read_bytes: int = _MAX_READ_BYTES):
        self.port = int(port)
        self._cdp_factory = cdp_factory or (lambda url: CDP(url, timeout=12))
        self._ctx_scan_limit = max(4, int(ctx_scan_limit))
        self._default_scan_bytes = max(0, int(default_scan_bytes))
        self._max_read_bytes = max(1, int(max_read_bytes))
        self._lock = threading.RLock()
        self._cdp: CDP | None = None
        self._sid: str | None = None
        self._cid: int | None = None
        self._mem_oid: str | None = None
        self._inst_oid: str | None = None
        self._info: dict[str, Any] = {}
        self.connected = False
        self.connect_count = 0
        self.last_error = ""

    # ------------------------------------------------------------ 连接发现
    def close(self) -> None:
        with self._lock:
            try:
                if self._cdp is not None:
                    self._cdp.close()
            except Exception:  # noqa: BLE001
                pass
            self._cdp = None
            self._sid = None
            self._cid = None
            self._mem_oid = None
            self._inst_oid = None
            self.connected = False

    def _attach_wrapper(self) -> tuple[CDP, str, str]:
        """连到 cloud_game 顶层页 → attach 到 game_webgl wrapper target。"""
        pages = _no_proxy_json(f"http://127.0.0.1:{self.port}/json/list")
        page = next((t for t in pages if t.get("type") == "page"
                     and "cloud_game" in t.get("url", "")), None)
        if page is None:
            raise EngineBridgeError("未找到 cloud_game 页面（游戏是否已打开？）")
        cdp = self._cdp_factory(page["webSocketDebuggerUrl"])
        tg = cdp.call("Target.getTargets", {}, timeout=6).get("targetInfos", [])
        wrapper = next((t for t in tg if t.get("type") == "iframe"
                        and "game_webgl.html" in t.get("url", "")
                        and "player" not in t.get("url", "")), None)
        if wrapper is None:
            try:
                cdp.close()
            except Exception:  # noqa: BLE001
                pass
            raise EngineBridgeError("未找到 game_webgl.html wrapper target")
        sid = cdp.call("Target.attachToTarget",
                       {"targetId": wrapper["targetId"], "flatten": True},
                       timeout=6)["sessionId"]
        return cdp, sid, wrapper.get("url", "")

    def _query_objects(self, expr: str) -> str | None:
        """在已定位的玩家帧主世界上下文里按原型查询对象数组。"""
        rr = self._cdp.call("Runtime.evaluate",
                            {"expression": expr, "contextId": self._cid},
                            session_id=self._sid, timeout=5)
        oid = (rr.get("result") or {}).get("objectId")
        if not oid:
            return None
        q = self._cdp.call("Runtime.queryObjects", {"prototypeObjectId": oid},
                           session_id=self._sid, timeout=10)
        return (q.get("objects") or {}).get("objectId")

    def _array_len(self, oid: str | None) -> int:
        if not oid:
            return 0
        r = self._cdp.call("Runtime.callFunctionOn", {
            "objectId": oid,
            "functionDeclaration": "function(){return this.length;}",
            "returnByValue": True,
        }, session_id=self._sid, timeout=8)
        val = (r.get("result") or {}).get("value")
        return int(val or 0)

    def _scan_contexts(self) -> tuple[int, str, str]:
        """扫描 wrapper 的 executionContextId，找到含 wasm Memory 的玩家主世界。

        不调用 Runtime.enable（游戏 console 日志会淹没事件队列），直接按
        contextId 枚举；不在 Runtime 域发出任何写操作。
        """
        last_err = ""
        for cid in range(1, self._ctx_scan_limit + 1):
            self._cid = cid
            try:
                mem_oid = self._query_objects("WebAssembly.Memory.prototype")
                n_mem = self._array_len(mem_oid)
                if n_mem <= 0:
                    continue
                inst_oid = self._query_objects("WebAssembly.Instance.prototype")
                if self._array_len(inst_oid) <= 0:
                    continue
                href = ""
                try:
                    rr = self._cdp.call("Runtime.evaluate", {
                        "expression": "location.href", "contextId": cid,
                        "returnByValue": True,
                    }, session_id=self._sid, timeout=5)
                    href = str((rr.get("result") or {}).get("value") or "")
                except CDPError:
                    pass
                return cid, mem_oid or "", inst_oid or ""
            except CDPError as e:
                last_err = str(e)
                continue
        self._cid = None
        raise EngineBridgeError(f"未在 wrapper 上下文里找到 wasm 实例/内存（{last_err or 'no context'}）")

    def _inspect_exports(self) -> dict[str, Any]:
        """读 wasm 实例导出摘要（名字/数量/内存与表导出名），只读。"""
        if not self._inst_oid:
            return {}
        r = self._cdp.call("Runtime.callFunctionOn", {
            "objectId": self._inst_oid,
            "functionDeclaration": (
                "function(){var ex=this[0].exports; var ks=Object.keys(ex);"
                "var mem=[],tables=0,fns=0;"
                "for(var i=0;i<ks.length;i++){var v=ex[ks[i]];"
                "if(v instanceof WebAssembly.Memory)mem.push(ks[i]);"
                "else if(v instanceof WebAssembly.Table)tables++;"
                "else if(typeof v==='function')fns++;}"
                "return {export_count:ks.length,memory_exports:mem,table_exports:tables,"
                "function_exports:fns};}"
            ),
            "returnByValue": True,
        }, session_id=self._sid, timeout=8)
        val = (r.get("result") or {}).get("value")
        return val if isinstance(val, dict) else {}

    def connect(self, force: bool = False) -> dict[str, Any]:
        """建立/刷新只读桥；返回 heap_stats()。失败抛 EngineBridgeError。"""
        with self._lock:
            if self.connected and not force and self._cid is not None and self._mem_oid:
                try:
                    return self.heap_stats()
                except EngineBridgeError:
                    pass
            self.close()
            try:
                cdp, sid, wrapper_url = self._attach_wrapper()
                self._cdp, self._sid = cdp, sid
                cid, mem_oid, inst_oid = self._scan_contexts()
                self._cid, self._mem_oid, self._inst_oid = cid, mem_oid, inst_oid
                info = {"wrapper_url": wrapper_url, "context_id": cid}
                info.update(self._inspect_exports())
                # 标记已连接后再读内存大小：_mem_call 在未连接时会触发重挂，
                # 不能在 connect() 内部还没置位时递归进入。
                self._info = info
                self.connected = True
                stats = self._heap_stats_raw()
                self._info.update(stats)
                self.connect_count += 1
                self.last_error = ""
                return dict(self._info)
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                self.close()
                if isinstance(e, EngineBridgeError):
                    raise
                raise EngineBridgeError(self.last_error) from e

    def _reconnect_locked(self) -> None:
        self.close()
        self.connect(force=True)

    # ------------------------------------------------------------ 只读访问
    def _mem_call(self, fn: str, args: list[Any] | None = None,
                  timeout: float = 20.0) -> Any:
        """在内存对象数组上执行只读 JS 函数；连接失效自动重挂一次。"""
        with self._lock:
            if not self.connected or not self._mem_oid or not self._cid:
                self._reconnect_locked()
            for attempt in range(2):
                try:
                    r = self._cdp.call("Runtime.callFunctionOn", {
                        "objectId": self._mem_oid,
                        "functionDeclaration": fn,
                        "arguments": [{"value": a} for a in (args or [])],
                        "returnByValue": True,
                    }, session_id=self._sid, timeout=timeout)
                    if r.get("exceptionDetails"):
                        desc = (r.get("exceptionDetails") or {}).get("exception") or r["exceptionDetails"]
                        msg = desc.get("description") if isinstance(desc, dict) else str(desc)
                        raise EngineBridgeError(f"JS 异常：{str(msg)[:200]}")
                    return (r.get("result") or {}).get("value")
                except CDPError as e:
                    self.last_error = str(e)[:200]
                    if attempt == 0:
                        try:
                            self._reconnect_locked()
                            continue
                        except EngineBridgeError:
                            break
                    raise EngineBridgeError(f"引擎桥调用失败：{e}") from e
            raise EngineBridgeError(self.last_error or "引擎桥调用失败")

    def _heap_stats_raw(self) -> dict[str, Any]:
        val = self._mem_call(
            "function(){var m=this[0];return {memory_bytes:m.buffer.byteLength,"
            "memory_count:this.length};}", timeout=10.0)
        if not isinstance(val, dict):
            raise EngineBridgeError("读取内存统计失败")
        return val

    def heap_stats(self) -> dict[str, Any]:
        """返回线性内存统计；不可用时抛 EngineBridgeError。"""
        with self._lock:
            if not self.connected:
                self._reconnect_locked()
            val = self._mem_call(
                "function(){var m=this[0];return {memory_bytes:m.buffer.byteLength,"
                "memory_count:this.length};}", timeout=10.0)
            if not isinstance(val, dict):
                raise EngineBridgeError("读取内存统计失败")
            out = dict(self._info)
            out.update(val)
            out["ok"] = True
            out["connected"] = True
            out["capabilities"] = self.capabilities()
            return out

    def read_bytes(self, addr: int, n: int) -> bytes:
        """从线性内存 addr 起读 n 字节；n 超过硬上限直接拒绝。"""
        addr = int(addr)
        n = int(n)
        if addr < 0 or n < 0:
            raise ValueError("addr/n 不能为负")
        if n > self._max_read_bytes:
            raise ValueError(f"单次最多读 {self._max_read_bytes} 字节（请求 {n}）")
        if n == 0:
            return b""
        b64 = self._mem_call(
            "function(addr,n){var u=new Uint8Array(this[0].buffer);"
            "if(addr<0||addr+n>u.length)throw new Error('range '+addr+'+'+n+' > '+u.length);"
            "var s='';var CH=0x8000;"
            "for(var i=0;i<n;i+=CH){s+=String.fromCharCode.apply(null,u.subarray(addr+i,addr+Math.min(n,i+CH)));}"
            "return btoa(s);}",
            [addr, n], timeout=20.0)
        if not isinstance(b64, str):
            raise EngineBridgeError("read_bytes 返回异常")
        return base64.b64decode(b64)

    def read_cstring(self, addr: int, max_len: int = 256) -> str:
        """读取以 NUL 结尾的 UTF-8 字符串（最多 max_len 字节）。"""
        addr = int(addr)
        max_len = max(1, min(int(max_len), self._max_read_bytes))
        s = self._mem_call(
            "function(addr,maxLen){var u=new Uint8Array(this[0].buffer);"
            "if(addr<0||addr>=u.length)throw new Error('range '+addr);"
            "var end=Math.min(u.length,addr+maxLen),out=[];"
            "for(var i=addr;i<end;i++){var b=u[i];if(b===0)break;out.push(b);}"
            "var s='';for(var i=0;i<out.length;i++)s+=String.fromCharCode(out[i]);"
            "try{return decodeURIComponent(escape(s));}catch(e){return s;}}",
            [addr, max_len], timeout=10.0)
        return str(s or "")

    def find_pattern(self, pattern: Any, *, start: int = 0, end: int | None = None,
                     scan_bytes: int | None = None, max_hits: int = 20,
                     step: int = 1) -> dict[str, Any]:
        """在线性内存中查找字节序列，返回 {hits, scanned, start, end, truncated}。

        只扫描窗口内的数据并只回地址；step>1 可用于对齐扫描（如 4 字节对齐）。
        """
        pat = _coerce_pattern(pattern)
        if len(pat) > 256:
            raise ValueError("pattern 最长 256 字节")
        start = max(0, int(start))
        step = max(1, int(step))
        max_hits = max(1, min(int(max_hits), 200))
        if not self.connected:
            with self._lock:
                self._reconnect_locked()
        mem_bytes = int(self._info.get("memory_bytes") or 0)
        if mem_bytes <= 0:
            mem_bytes = int(self.heap_stats().get("memory_bytes") or 0)
        end_i = mem_bytes if end is None else max(0, min(int(end), mem_bytes))
        limit = self._default_scan_bytes if scan_bytes is None else max(0, int(scan_bytes))
        truncated = False
        if limit and end_i - start > limit:
            end_i = start + limit
            truncated = True
        if start >= end_i:
            return {"hits": [], "scanned": 0, "start": start, "end": end_i, "truncated": truncated}
        val = self._mem_call(
            "function(pat,start,end,maxHits,step){var u=new Uint8Array(this[0].buffer);"
            "end=Math.min(end,u.length);var p=new Uint8Array(pat),pl=p.length;"
            "var hits=[];if(pl===0||start>=end)return {hits:hits,scanned:0};"
            "var first=p[0],last=end-pl,i;"
            "for(i=start;i<=last;i+=step){if(u[i]===first){var ok=true;"
            "for(var j=1;j<pl;j++){if(u[i+j]!==p[j]){ok=false;break;}}"
            "if(ok){hits.push(i);if(hits.length>=maxHits)break;}}}"
            "return {hits:hits,scanned:(i>start?i-start:0)};}",
            [list(pat), start, end_i, max_hits, step], timeout=60.0)
        if not isinstance(val, dict):
            raise EngineBridgeError("find_pattern 返回异常")
        out = {"hits": list(val.get("hits") or []), "scanned": int(val.get("scanned") or 0),
               "start": start, "end": end_i, "truncated": truncated}
        return out

    def capabilities(self) -> dict[str, Any]:
        """能力登记：只读；SendMessage / 写内存 / 调游戏函数一律不可用。"""
        return {
            "read_only": True,
            "read_bytes": True,
            "read_cstring": True,
            "find_pattern": True,
            "heap_stats": True,
            "write_memory": False,
            "send_message": False,
            "invoke_export": False,
        }

    def __enter__(self) -> "EngineBridge":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def probe(port: int = DEFAULT_PORT) -> dict[str, Any]:
    """便捷探针：连接并返回 heap_stats；失败返回 {ok: False, error}。"""
    b = EngineBridge(port=port)
    try:
        st = b.connect()
        st["ok"] = True
        return st
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        b.close()