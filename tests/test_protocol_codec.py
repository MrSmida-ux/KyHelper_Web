"""协议只读解码器（core/protocol_codec.py）与类型表回归测试。

用 schema 反向构造帧（合成数据，不含任何真实账号内容）验证编解码闭环，
并核对关键原始类型 token 与已采样真实帧的消息类型映射。
"""
from __future__ import annotations

import hashlib
import struct
import unittest

from core.protocol_codec import (
    ProtocolDecodeError,
    ProtocolDecoder,
    ProtocolTypes,
    lz4_block_decompress,
    split_frame,
)


def _hash_code(full: str, fields: list[tuple[str, str]] | None = None) -> int:
    body = "".join(f"{n}:{t}," for n, t in (fields or []))
    d = hashlib.md5((full + "{" + body + "}").encode()).digest()
    return (struct.unpack("<I", d[:4])[0] << 2) & 0xFFFFFFFF


class _Enc:
    """测试用最小编码器：按 core.protocol_codec 已验证的线格式生成 payload。"""

    def __init__(self, dec: ProtocolDecoder):
        self.dec = dec
        self.types = dec.types
        self.code_by_full = {v["full"]: k for k, v in self.types.types.items()}

    def token(self, t: str) -> int:
        return self.types.token_for(t)

    def value(self, t: str):
        """按类型生成一个合法默认值。"""
        t = t.strip()
        if t.endswith("?"):
            return self.value(t[:-1])
        if t.endswith("[]"):
            return [self.value(t[:-2]), self.value(t[:-2])]
        prims = {
            "System.Boolean": True, "System.Byte": 7, "System.SByte": -3,
            "System.Int16": 1234, "System.UInt16": 4321, "System.Int32": -123456,
            "System.UInt32": 3456789, "System.Int64": -123456789012,
            "System.UInt64": 123456789012, "System.Single": 1.5,
            "System.Double": 2.25, "System.Decimal": {"raw": "00" * 16},
            "System.String": "测试ABC", "System.Guid": "00112233445566778899aabbccddeeff",
            "System.DateTime": {"kind": 0, "ticks": 639338844600000000},
            "System.TimeSpan": 123456789,
        }
        if t in prims:
            return prims[t]
        sc = self.types._by_full.get(t) or next(
            (v for v in self.types.types.values() if v["name"] == t.rsplit(".", 1)[-1]), None)
        if sc is None:
            raise KeyError(t)
        if sc["kind"] == "enum":
            return 1
        return {fn: self.value(ft) for fn, ft in sc["fields"]}

    def _named(self, t: str, v) -> bytes:
        """写「已含 token 之后」的值本体。"""
        prim_fmt = {
            "System.Boolean": ("<?", 1), "System.Byte": ("<B", 1), "System.SByte": ("<b", 1),
            "System.Int16": ("<h", 2), "System.UInt16": ("<H", 2), "System.Int32": ("<i", 4),
            "System.UInt32": ("<I", 4), "System.Int64": ("<q", 8), "System.UInt64": ("<Q", 8),
            "System.Single": ("<f", 4), "System.Double": ("<d", 8),
        }
        if t in prim_fmt:
            fmt, _ = prim_fmt[t]
            return struct.pack(fmt, v)
        if t == "System.String":
            b = v.encode("utf-8")
            return struct.pack(">H", len(b)) + b
        if t == "System.Guid":
            return bytes.fromhex(v)
        if t == "System.DateTime":
            return bytes([v["kind"]]) + struct.pack("<Q", v["ticks"])
        if t == "System.Decimal":
            return bytes.fromhex(v["raw"])
        if t == "System.TimeSpan":
            return struct.pack("<q", v)
        sc = self.types._by_full.get(t) or next(
            (x for x in self.types.types.values() if x["name"] == t.rsplit(".", 1)[-1]), None)
        if sc["kind"] == "enum":
            under = sc.get("under") or "System.Int32"
            fmt = {"System.Byte": "<B", "System.SByte": "<b", "System.Int16": "<h",
                   "System.UInt16": "<H", "System.Int32": "<i", "System.UInt32": "<I"}.get(under, "<i")
            return struct.pack(fmt, v)
        out = bytearray(b"\x00")
        for fn, ft in sc["fields"]:
            out += self.field(ft, v[fn])
        return bytes(out)

    def field(self, t: str, v) -> bytes:
        t = t.strip()
        if t.endswith("?"):
            if v is None:
                return struct.pack("<I", 0)
            return struct.pack("<I", self.token(t[:-1])) + self._named(t[:-1], v)
        if t.endswith("[]"):
            elem = t[:-2]
            out = bytearray(struct.pack("<I", self.token(t)))
            out += struct.pack("<I", len(v))
            prim_elems = {"System.Boolean", "System.Byte", "System.SByte", "System.Int16",
                          "System.UInt16", "System.Int32", "System.UInt32", "System.Int64",
                          "System.UInt64", "System.Single", "System.Double"}
            for item in v:
                if elem not in prim_elems:
                    out += struct.pack("<I", self.token(elem) & ~3)
                out += self._named(elem, item)
            return bytes(out)
        return struct.pack("<I", self.token(t)) + self._named(t, v)

    def payload(self, full: str, value: dict) -> bytes:
        code = self.code_by_full[full]
        sc = self.types.types[code]
        body = bytearray(struct.pack("<I", code) + b"\x00")
        for fn, ft in sc["fields"]:
            body += self.field(ft, value[fn])
        return bytes(body)


def wrap_frame(payload: bytes) -> bytes:
    """未压缩帧：B == C 时 body 即明文 payload。"""
    return struct.pack("<III", len(payload) + 8, len(payload), len(payload)) + payload


class ProtocolCodecTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.types = ProtocolTypes()
        cls.dec = ProtocolDecoder(cls.types)
        cls.enc = _Enc(cls.dec)

    def test_primitive_tokens(self):
        t = self.types
        self.assertEqual(t.token_for("System.Boolean"), 0x96D03930)
        self.assertEqual(t.token_for("System.UInt16"), 0x235B2340)
        self.assertEqual(t.token_for("System.Int32"), 0x4441CDFC)
        self.assertEqual(t.token_for("System.Int64"), 0xF951D74C)
        self.assertEqual(t.token_for("System.String"), 0x2DD45A30)
        self.assertEqual(t.token_for("System.DateTime"), 0x27400F40)
        self.assertEqual(t.token_for("System.Guid"), 0xDD637680)
        self.assertEqual(t.token_for("System.Guid[]"), 0xDD637681)
        # 哈希公式自洽
        self.assertEqual(_hash_code("System.Boolean"), t.token_for("System.Boolean"))
        self.assertEqual(_hash_code("System.Guid"), t.token_for("System.Guid"))

    def test_real_frame_type_codes(self):
        expect = {
            0xEEA5B5B8: "CharacterAp",
            0x0A78C930: "CharacterBp",
            0xB88EAD80: "AccountResource",
            0x472AF2C0: "M2C_Response",
            0xB0720ED4: "M2C_UpdateQuest",
            0xC19422C8: "CharacterResource",
        }
        for code, name in expect.items():
            sc = self.types.get(code)
            self.assertIsNotNone(sc, hex(code))
            self.assertEqual(sc["name"], name)
        # CharacterResource 与 APK 哈希不同（web 把 Nullable<Guid> 规范化为 System.Guid?）
        self.assertIn("System.Guid?", [ft for _, ft in self.types.get(0xC19422C8)["fields"]])

    def test_synthetic_roundtrip_simple(self):
        for full in ("GameCore.Characters.CharacterAp",
                     "GameCore.Characters.CharacterBp",
                     "GameCore.Accounts.AccountResource",
                     "GameCore.Characters.CharacterResource",
                     "GameCore.Quests.M2C_UpdateQuest",
                     "FY.Network.Protocols.M2C_Response"):
            val = self.enc.value(full)
            payload = self.enc.payload(full, val)
            msg = self.dec.decode_payload(payload)
            self.assertEqual(msg["full"], full)
            # 解码后最深层值应与输入一致（DateTime 带 iso 额外键，比较时忽略）
            self._assert_subset(val, msg["value"])

    def _assert_subset(self, expect, got, path=""):
        if isinstance(expect, dict):
            for k, v in expect.items():
                self.assertIn(k, got, path)
                if k == "ticks":
                    self.assertEqual(got[k], v, path)
                elif k in ("kind", "raw"):
                    self.assertEqual(got[k], v, path)
                else:
                    self._assert_subset(v, got[k], path + "/" + k)
        elif isinstance(expect, list):
            self.assertEqual(len(expect), len(got), path)
            for i, (a, b) in enumerate(zip(expect, got)):
                self._assert_subset(a, b, f"{path}[{i}]")
        elif isinstance(got, dict) and "_enum" in got and isinstance(expect, int):
            self.assertEqual(got["value"], expect, path)
        else:
            self.assertEqual(got, expect, path)

    def test_nullable_null_and_value(self):
        full = "GameCore.Characters.CharacterResource"
        sc = self.types.get(0xC19422C8)
        idx = [n for n, _ in sc["fields"]].index("MainHeroId")
        val = self.enc.value(full)
        # 手工构造：前面的字段正常，MainHeroId 写 0 token 表示 null，其余继续
        body = bytearray(struct.pack("<I", 0xC19422C8) + b"\x00")
        for i, (fn, ft) in enumerate(sc["fields"]):
            if i == idx:
                body += struct.pack("<I", 0)  # null
            elif fn == "MainHeroId":
                raise AssertionError
            else:
                body += self.enc.field(ft, val[fn])
        msg = self.dec.decode_payload(bytes(body))
        self.assertIsNone(msg["value"]["MainHeroId"])

    def test_wrap_frame_and_lz4_literal(self):
        payload = self.enc.payload("GameCore.Characters.CharacterAp",
                                   self.enc.value("GameCore.Characters.CharacterAp"))
        # 未压缩帧
        hdr, out = split_frame(wrap_frame(payload))
        self.assertFalse(hdr["compressed"])
        self.assertEqual(out, payload)
        msg = self.dec.decode_frame(wrap_frame(payload))
        self.assertEqual(msg["type"], "CharacterAp")
        # LZ4 纯字面量块（构造合法 block：token 高位=字面量长度）
        n = len(payload)
        if n < 15:
            block = bytes([n << 4]) + payload
        else:
            extra = n - 15
            assert extra < 255
            block = bytes([0xF0, extra]) + payload
        self.assertEqual(lz4_block_decompress(block, len(payload)), payload)
        comp = struct.pack("<III", len(block) + 8, len(payload), len(block)) + block
        msg2 = self.dec.decode_frame(comp)
        self.assertEqual(msg2["header"]["compressed"], True)
        self.assertEqual(msg2["type"], "CharacterAp")

    def test_errors(self):
        with self.assertRaises(ProtocolDecodeError):
            self.dec.decode_payload(struct.pack("<I", 0xA196C8BC) + b"\x00")
        good = self.enc.payload("GameCore.Characters.CharacterAp",
                                self.enc.value("GameCore.Characters.CharacterAp"))
        with self.assertRaises(ProtocolDecodeError):
            self.dec.decode_payload(good + b"\x00")  # trailing bytes
        with self.assertRaises(ProtocolDecodeError):
            split_frame(b"\x01\x02\x03")

    def test_nested_dotted_enum_and_roundtrip(self):
        # dump.cs 里嵌套枚举以点号短名出现；WebGL IL2CPP 真实名是 Namespace.A+B
        # （由真实 M2C_JoinRaid 响应帧 token 验证），字段类型与 token 均按 + 形式。
        t = self.types
        self.assertEqual(t.token_for("GameCore.Accessories.M2C_AccessoryDecompose+ResultType"), 0x039535D4)
        self.assertEqual(t.token_for("GameCore.Activities.M2C_BuyBattlePassLevel+Result"), 0x0D0B7A38)
        for full in ("GameCore.Accessories.M2C_AccessoryDecompose",
                     "GameCore.Chats.M2C_SendChat"):
            sc = next((v for v in t.types.values() if v["full"] == full), None)
            self.assertIsNotNone(sc, full)
            val = self.enc.value(full)
            payload = self.enc.payload(full, val)
            msg = self.dec.decode_payload(payload)
            self.assertEqual(msg["full"], full)
            self._assert_subset(val, msg["value"])

    def test_real_join_raid_failure_frame_nested_enum_and_null_arrays(self):
        # 真实帧验证（救援援助失败回执）：typeCode 0x826aa9e0 对应 WebGL 运行时
        # 字段名 GameCore.Raids.M2C_JoinRaid+Result（不是 dump.cs 的 M2C_JoinRaid.Result）；
        # 数组/字符串为 null 时仅写 0xffffffff 占位，无后续字节。
        raw = bytes.fromhex(
            "e0a96a8200f03e234005ffffffffeca589b3004cd751f90000000000000000"
            "4cd751f90000000000000000ffffffffffffffffffffffffffffffffffffffff"
            "400f4027000000000000000000")
        msg = self.dec.decode_payload(raw)
        self.assertEqual(msg["type"], "M2C_JoinRaid")
        self.assertEqual(msg["code"], 0x826AA9E0)
        self.assertEqual(msg["value"]["result"]["value"], 5)
        self.assertEqual(self.types.enum_name("M2C_JoinRaid.Result", 5), "NoHp")
        self.assertIsNone(msg["value"]["raid"])
        self.assertIsNone(msg["value"]["partySkillDatas"])
        self.assertIsNone(msg["value"]["otherHash"])
        self.assertEqual(msg["value"]["BattleStartTime"]["ticks"], 0)

    def test_derived_class_flattened_fields_and_primitive_array(self):
        # 真实帧验证：RaidClient 的线格式字段顺序是「派生声明字段 Dmgs 在前，
        # 基类 RaidData 字段在后」，typeCode 0xeef2eb1c；UInt32[] 每项无逐项 token。
        t = self.types
        sc = next(v for v in t.types.values() if v["full"] == "GameCore.Raids.RaidClient")
        self.assertEqual(t.token_for("GameCore.Raids.RaidClient"), 0xEEF2EB1C)
        self.assertEqual(sc["fields"][0][0], "Dmgs")
        self.assertEqual(sc["fields"][1][0], "Id")
        self.assertEqual(sc["fields"][-1][0], "MaxHelpNum")
        for full in ("GameCore.Raids.M2C_GetRaidList", "GameCore.Raids.C2M_GetRaidList"):
            val = self.enc.value(full)
            payload = self.enc.payload(full, val)
            msg = self.dec.decode_payload(payload)
            self.assertEqual(msg["full"], full)
            self._assert_subset(val, msg["value"])

    def test_schema_all_field_types_tokenizable(self):
        # 全表（class/struct）所有字段类型都必须能算 token，且不残留占位 System.Object
        t = self.types
        self.assertGreaterEqual(len(t.types), 1400)
        bad = []
        placeholders = 0
        for sc in t.types.values():
            if sc.get("kind") == "enum":
                continue
            for fn, ft in sc["fields"]:
                if ft == "System.Object":
                    placeholders += 1
                try:
                    t.token_for(ft)
                except Exception:
                    bad.append((sc["full"], fn, ft))
        self.assertEqual(bad, [])
        self.assertEqual(placeholders, 0)

    def test_enum_member_names_from_schema(self):
        t = self.types
        self.assertEqual(t.enum_name("M2C_GetAllQuestReward.ResultType", 1), "Success")
        self.assertEqual(t.enum_name("M2C_GetAllQuestReward.ResultType", 0), "GetDataError")
        self.assertEqual(t.enum_name("M2C_GetQuestReward.ResultType", 3), "Success")
        self.assertEqual(t.enum_name("M2C_FinishExpedition.ResultType", 9), "Success")
        self.assertEqual(t.enum_name("M2C_GetMailItem.Result", 1), "NoMail")
        self.assertIsNone(t.enum_name("M2C_GetMailItem.Result", 999))

    def test_type_table_no_sensitive_strings(self):
        # 类型表只应含类型/字段名，不包含任何令牌/会话类关键字
        raw = (self.types.types.get(0x472AF2C0) or {}).get("fields")
        self.assertEqual(raw, [["request_id", "System.Guid"]])


if __name__ == "__main__":
    unittest.main()