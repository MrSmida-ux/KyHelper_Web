"""Unity WebGL 协议帧只读解码器（纯本地、无网络、无写入）。

数据来源：
  assets/protocol_types.json —— 由网页版 global-metadata.dat（IL2CPP v29）
  与 APK dump.cs 对齐生成的类型 schema（仅类型名/字段名/类型，不含协议正文）。

线格式（已在真实帧上验证）：
  帧外头:  [u32 A][u32 B][u32 C][body]；B==C 时 body 为明文，否则为 LZ4 block
  明文:    [u32 typeCode][u8 0x00][按声明顺序的字段值...]
  字段值:  [u32 类型 token][原始值]
    - 原始类型: bool/byte/sbyte 1B, int16/uint16 2B, int32/uint32/float 4B,
                int64/uint64/double/timeSpan 8B, decimal 16B
    - string:  token + 长度 + UTF-8（长度宽度见 STRING_LEN_FMT，可自动探测）
    - DateTime: token + u8 kind + u64 ticks
    - Guid:     token + 16B
    - 数组:     token(元素 token|1) + u32 count + 每项「自身 token + 值」
    - 对象:     token + 0x00 + 各字段值
    - 枚举:     token + 底层原始类型
    - Nullable<T>: 4 字节 token 为 0 表示 null，否则 token(T)+T 值
  类型 token = md5(全名 + "{" + 字段名:类型,... + "}")[0:4] << 2；低 2 位为数组层级。

本模块只做解码，不参与发送/重放/修改协议；未知或解码失败时抛 ProtocolDecodeError，
调用方可直接降级忽略该帧。
"""
from __future__ import annotations

import hashlib
import json
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TYPES_PATH = ROOT / "assets" / "protocol_types.json"

# 已知原始类型 token（与 assets/protocol_types.json 中枚举/schema 独立，避免循环）
PRIMITIVE_TOKENS: dict[str, int] = {
    "System.Boolean": 0x96D03930,
    "System.Byte": 0x016DCD50,
    "System.SByte": 0x0B670F24 & 0,  # 占位，稍后用哈希公式补全
    "System.Int16": 0x0B670F24,
    "System.UInt16": 0x235B2340,
    "System.Int32": 0x4441CDFC,
    "System.UInt32": 0x22F20A7C,
    "System.Int64": 0xF951D74C,
    "System.UInt64": 0x6CCCC6A4,
    "System.Single": 0x8C0E9040,
    "System.Double": 0x246EA580,
    "System.Decimal": 0xF9F41B2C,
    "System.String": 0x2DD45A30,
    "System.DateTime": 0x27400F40,
    "System.Guid": 0xDD637680,
    "System.TimeSpan": 0x857B0798,
}


def _hash_code(full_name: str, fields: list[tuple[str, str]] | None = None) -> int:
    body = "".join(f"{n}:{t}," for n, t in (fields or []))
    digest = hashlib.md5((full_name + "{" + body + "}").encode("utf-8")).digest()
    return (struct.unpack("<I", digest[:4])[0] << 2) & 0xFFFFFFFF


# 用哈希公式补全/校验原始类型 token（原始类型无字段）
for _name in list(PRIMITIVE_TOKENS):
    if _name != "System.SByte" or PRIMITIVE_TOKENS[_name] == 0:
        PRIMITIVE_TOKENS[_name] = _hash_code(_name, [])

_PRIM_STRUCT: dict[str, tuple[str, int]] = {
    "System.Boolean": ("<?", 1),
    "System.Byte": ("<B", 1),
    "System.SByte": ("<b", 1),
    "System.Int16": ("<h", 2),
    "System.UInt16": ("<H", 2),
    "System.Int32": ("<i", 4),
    "System.UInt32": ("<I", 4),
    "System.Int64": ("<q", 8),
    "System.UInt64": ("<Q", 8),
    "System.Single": ("<f", 4),
    "System.Double": ("<d", 8),
}
_EPOCH = datetime(1, 1, 1, tzinfo=timezone.utc)


def ticks_to_iso(ticks: int) -> str:
    """.NET DateTime ticks(100ns) → ISO8601(UTC)。"""
    try:
        dt = _EPOCH + timedelta(microseconds=ticks // 10)
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    except (OverflowError, ValueError):
        return ""


class ProtocolDecodeError(Exception):
    """帧不符合已解析 schema（未知类型、token 不匹配、长度不符等）。"""


class ProtocolTypes:
    """类型表：typeCode → schema，并负责按字段类型计算 token。"""

    def __init__(self, path: str | Path | None = None, string_len_fmt: str = ">H"):
        data = json.loads(Path(path or DEFAULT_TYPES_PATH).read_text(encoding="utf-8"))
        self.types: dict[int, dict[str, Any]] = {
            int(k): v for k, v in data["types"].items()
        }
        self.string_len_fmt = string_len_fmt
        self._token_cache: dict[str, int] = {}
        self._by_full: dict[str, dict[str, Any]] = {}
        for code, sc in self.types.items():
            self._by_full.setdefault(sc["full"], sc)

    def get(self, code: int) -> dict[str, Any] | None:
        return self.types.get(code)

    def enum_name(self, type_name: str, value: int) -> str | None:
        """枚举值 → 成员名（schema 里由 dump.cs 采集的 values 表）；未知返回 None。"""
        name = str(type_name or "").strip()
        if name.endswith("?"):
            name = name[:-1]
        sc = self._by_full.get(name)
        if sc is None:
            # 嵌套类型在 dump.cs 里是 A.B，WebGL 运行时是 Namespace.A+B；
            # sc["name"] 仍保留 A.B，因此先按 name 精确匹配再退化短名。
            sc = next((v for v in self._by_full.values() if v.get("name") == name), None)
        if sc is None:
            short = name.rsplit(".", 1)[-1].replace("+", ".")
            sc = next((v for v in self._by_full.values() if v["name"] == short), None)
        if sc is None or sc.get("kind") != "enum":
            return None
        try:
            iv = int(value)
        except (TypeError, ValueError):
            return None
        for k, v in (sc.get("values") or {}).items():
            try:
                if int(v) == iv:
                    return k
            except (TypeError, ValueError):
                continue
        return None

    def token_for(self, type_name: str) -> int:
        """字段声明类型 → 线格式 token（数组低位置层级）。"""
        cached = self._token_cache.get(type_name)
        if cached is not None:
            return cached
        name = type_name.strip()
        depth = 0
        while name.endswith("[]"):
            depth += 1
            name = name[:-2]
        if name.endswith("?"):
            name = name[:-1]
        if name in PRIMITIVE_TOKENS:
            tok = PRIMITIVE_TOKENS[name]
        else:
            sc = self._by_full.get(name)
            if sc is None:
                # 退化：按短名唯一匹配
                short = name.rsplit(".", 1)[-1]
                sc = next((v for v in self._by_full.values() if v["name"] == short), None)
            if sc is None:
                raise KeyError(name)
            code = next((c for c, v in self.types.items() if v is sc), 0)
            tok = code
        if depth:
            tok = (tok & ~3) | min(depth, 3)
        self._token_cache[type_name] = tok
        return tok


class _Reader:
    __slots__ = ("buf", "off")

    def __init__(self, buf: bytes, off: int = 0):
        self.buf = buf
        self.off = off

    def remaining(self) -> int:
        return len(self.buf) - self.off

    def need(self, n: int) -> None:
        if self.off + n > len(self.buf):
            raise ProtocolDecodeError(f"truncated at {self.off} need {n} left {self.remaining()}")

    def u8(self) -> int:
        self.need(1)
        v = self.buf[self.off]
        self.off += 1
        return v

    def u32(self) -> int:
        self.need(4)
        v = struct.unpack_from("<I", self.buf, self.off)[0]
        self.off += 4
        return v

    def raw(self, n: int) -> bytes:
        self.need(n)
        v = self.buf[self.off:self.off + n]
        self.off += n
        return v

    def unpack(self, fmt: str, size: int) -> Any:
        self.need(size)
        v = struct.unpack_from(fmt, self.buf, self.off)[0]
        self.off += size
        return v


def lz4_block_decompress(src: bytes, out_size: int) -> bytes:
    """纯 Python LZ4 block 解压（帧体格式为 LZ4 block，无帧头）。"""
    dst = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                if i >= n:
                    raise ProtocolDecodeError("lz4 literal overflow")
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        if i + lit > n:
            raise ProtocolDecodeError("lz4 literal out of range")
        dst += src[i:i + lit]
        i += lit
        if i >= n:
            break
        if i + 2 > n:
            raise ProtocolDecodeError("lz4 offset truncated")
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0 or off > len(dst):
            raise ProtocolDecodeError("lz4 bad offset")
        mlen = token & 15
        if mlen == 15:
            while True:
                if i >= n:
                    raise ProtocolDecodeError("lz4 match overflow")
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        mlen += 4
        start = len(dst) - off
        if off >= mlen:
            dst += dst[start:start + mlen]
        else:
            for k in range(mlen):
                dst.append(dst[start + k])
    if out_size and len(dst) != out_size:
        raise ProtocolDecodeError(f"lz4 size mismatch got {len(dst)} want {out_size}")
    return bytes(dst)


def split_frame(raw: bytes) -> tuple[dict[str, int], bytes]:
    """拆分 WS 二进制帧：[u32 A][u32 B][u32 C][body] → (头, 解压后的 payload)。"""
    if len(raw) < 12:
        raise ProtocolDecodeError("frame too short")
    a, b, c = struct.unpack_from("<III", raw, 0)
    if 12 + c > len(raw):
        raise ProtocolDecodeError("frame body truncated")
    body = raw[12:12 + c]
    if b == c:
        payload = body
    else:
        payload = lz4_block_decompress(body, b)
    return {"a": a, "b": b, "c": c, "compressed": b != c}, payload


class ProtocolDecoder:
    """schema 驱动的只读解码器。线程内复用即可。"""

    def __init__(self, types: ProtocolTypes | None = None, string_len_fmt: str = ">H"):
        self.types = types or ProtocolTypes()
        self.string_len_fmt = string_len_fmt
        self._tok_by_type = self.types.token_for

    # ---- 公共入口 ----
    def decode_frame(self, raw: bytes) -> dict[str, Any]:
        """解码一整帧 WS 二进制（含 12 字节帧头）。失败抛 ProtocolDecodeError。"""
        header, payload = split_frame(raw)
        msg = self.decode_payload(payload)
        msg["header"] = header
        return msg

    def decode_payload(self, payload: bytes) -> dict[str, Any]:
        """解码已解压的明文 payload。"""
        r = _Reader(payload, 0)
        code = r.u32()
        sc = self.types.get(code)
        if sc is None or sc.get("kind") == "enum":
            raise ProtocolDecodeError(f"unknown typeCode 0x{code:08x}")
        marker = r.u8()
        if marker != 0:
            raise ProtocolDecodeError(f"bad object marker 0x{marker:02x} at 4")
        value = self._read_fields(r, sc)
        if r.remaining() != 0:
            raise ProtocolDecodeError(
                f"trailing {r.remaining()} bytes after {sc['name']}")
        return {"code": code, "type": sc["name"], "full": sc["full"], "value": value}

    # ---- 内部 ----
    def _expect_token(self, r: _Reader, type_name: str) -> int:
        tok = self._tok_by_type(type_name)
        got = r.u32()
        if got != tok:
            raise ProtocolDecodeError(
                f"token mismatch for {type_name}: got 0x{got:08x} want 0x{tok:08x} at {r.off - 4}")
        return got

    def _read_fields(self, r: _Reader, sc: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for fname, ftype in sc["fields"]:
            out[fname] = self._read_value(r, ftype)
        return out

    def _read_value(self, r: _Reader, type_name: str) -> Any:
        t = type_name.strip()
        if t.endswith("?"):
            # Nullable<T>：0 token 表示 null；否则按 T 的 token 读取
            base_t = t[:-1]
            tok_pos = r.off
            tok = r.u32()
            if tok == 0:
                return None
            try:
                want = self._tok_by_type(base_t)
            except KeyError as e:
                raise ProtocolDecodeError(f"unsupported nullable base {base_t}") from e
            if tok != want:
                raise ProtocolDecodeError(
                    f"nullable token mismatch for {t}: got 0x{tok:08x} want 0 or 0x{want:08x} at {tok_pos}")
            return self._read_value_named(r, base_t)
        return self._read_tokenized(r, t)

    def _read_tokenized(self, r: _Reader, t: str) -> Any:
        # 数组：token = elem token | depth
        if t.endswith("[]"):
            elem_t = t[:-2]
            tok_pos = r.off
            tok = r.u32()
            if tok == 0xFFFFFFFF:
                return None
            want = self._tok_by_type(t)
            if tok != want:
                raise ProtocolDecodeError(
                    f"token mismatch for {t}: got 0x{tok:08x} want 0x{want:08x} at {tok_pos}")
            count = r.u32()
            if count > 100000:
                raise ProtocolDecodeError(f"array too large {count}")
            # 真实帧验证（M2C_GetRaidList.raids[].Dmgs / C2M_GetRaidList.RaidBossSettingIds）：
            # 原始值类型数组（UInt32 等）每项直接是值本体、没有逐项类型 token；
            # 引用类型/对象数组（RaidClient 等）才带逐项 token。
            inline_elem = elem_t in _PRIM_STRUCT
            elem_base_tok = self._tok_by_type(elem_t) & ~3
            items = []
            for _ in range(count):
                if not inline_elem:
                    etok = r.u32()
                    if etok == 0xFFFFFFFF:
                        items.append(None)   # 真实帧验证：引用类型数组里的 null 项用 0xffffffff 占位
                        continue
                    if etok != elem_base_tok:
                        raise ProtocolDecodeError(
                            f"array elem token mismatch for {elem_t}: got 0x{etok:08x} want 0x{elem_base_tok:08x} at {r.off - 4}")
                items.append(self._read_value_named(r, elem_t))
            return items
        tok = r.u32()
        if tok == 0xFFFFFFFF:
            # 真实帧验证（M2C_JoinRaid 失败响应）：数组/字符串/引用为 null 时
            # 都只写一个 0xffffffff 占位、没有后续字节（和类引用 null 同一规则）。
            return None
        want = self._tok_by_type(t)
        if tok != want:
            raise ProtocolDecodeError(
                f"token mismatch for {t}: got 0x{tok:08x} want 0x{want:08x} at {r.off - 4}")
        return self._read_value_named(r, t)

    def _read_value_named(self, r: _Reader, t: str) -> Any:
        """已消费 type token 之后读取值本体。"""
        t = t.strip()
        if t.endswith("?"):
            raise ProtocolDecodeError("nested nullable not supported")
        if t.endswith("[]"):
            raise ProtocolDecodeError("nested array not supported")
        if t in _PRIM_STRUCT:
            fmt, size = _PRIM_STRUCT[t]
            return r.unpack(fmt, size)
        if t == "System.String":
            # 真实帧验证（AccountResource.LimitedIaps[].ProductId）：
            # token 后是 2 字节大端长度（14 → 00 0e），随后 UTF-8 正文字节。
            if self.string_len_fmt == "<H":
                ln = r.unpack("<H", 2)
            elif self.string_len_fmt == ">H":
                ln = r.unpack(">H", 2)
            elif self.string_len_fmt == "<I":
                ln = r.u32()
            else:
                ln = r.unpack(self.string_len_fmt, struct.calcsize(self.string_len_fmt))
            if ln > 1_000_000:
                raise ProtocolDecodeError(f"string too long {ln}")
            return r.raw(ln).decode("utf-8", "replace")
        if t == "System.Guid":
            b = r.raw(16)
            return b.hex()
        if t == "System.DateTime":
            kind = r.u8()
            ticks = r.unpack("<Q", 8)
            return {"kind": kind, "ticks": ticks, "iso": ticks_to_iso(ticks)}
        if t == "System.Decimal":
            return {"raw": r.raw(16).hex()}
        if t == "System.TimeSpan":
            return r.unpack("<q", 8)
        sc = self.types._by_full.get(t) or next(
            (v for v in self.types.types.values() if v["name"] == t.rsplit(".", 1)[-1]), None)
        if sc is None:
            raise ProtocolDecodeError(f"unknown type {t}")
        if sc.get("kind") == "enum":
            under = sc.get("under") or "System.Int32"
            fmt, size = _PRIM_STRUCT.get(under, ("<i", 4))
            val = r.unpack(fmt, size)
            return {"_enum": sc["name"], "value": val}
        # class / struct：token 后固定 1 字节 0x00 标记
        marker = r.u8()
        if marker != 0:
            raise ProtocolDecodeError(f"bad object marker 0x{marker:02x} for {t} at {r.off - 1}")
        return self._read_fields(r, sc)


# 便捷单例（延迟加载表，避免导入即读 340KB JSON）
_DEFAULT_DECODER: ProtocolDecoder | None = None


def default_decoder() -> ProtocolDecoder:
    global _DEFAULT_DECODER
    if _DEFAULT_DECODER is None:
        _DEFAULT_DECODER = ProtocolDecoder()
    return _DEFAULT_DECODER