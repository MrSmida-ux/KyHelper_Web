#!/usr/bin/env python3
"""从 Il2CppDumper dump.cs 生成网络协议 typeCode 映射。

已用真实 WebSocket 帧验证：typeCode = (uint)MD5(规范化全名 + "{" +
自身公开实例字段名:类型 + "," ... + "}")[0:4] << 2。低 2 位是数组层级。
只输出类型/字段/枚举名称，不包含协议正文、账号或 Token。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

CLASS_RE = re.compile(
    r"^(?:public|internal|private|protected)?\s*"
    r"(?:sealed\s+|abstract\s+|static\s+)*class\s+"
    r"([A-Za-z_]\w*)(?:\s*:\s*(.*?))?\s*//\s*TypeDefIndex:\s*(\d+)"
)
NAMESPACE_RE = re.compile(r"^// Namespace:\s*(.*?)\s*$")
FIELD_RE = re.compile(
    r"^\s*public\s+(?!static\b|const\b|readonly\b)"
    r"([\w.<>\[\], ]+?)\s+([A-Za-z_]\w*)\s*;\s*//\s*0x[0-9A-Fa-f]+"
)
ALIASES = {
    "uint": "System.UInt32", "int": "System.Int32",
    "bool": "System.Boolean", "byte": "System.Byte",
    "sbyte": "System.SByte", "short": "System.Int16",
    "ushort": "System.UInt16", "long": "System.Int64",
    "ulong": "System.UInt64", "float": "System.Single",
    "double": "System.Double", "decimal": "System.Decimal",
    "string": "System.String", "Guid": "System.Guid",
    "object": "System.Object", "DateTime": "System.DateTime",
    "TimeSpan": "System.TimeSpan",
}


def normalize_type(raw: str, namespace: str, known: dict[str, Any]) -> str:
    text = re.sub(r"\s+", " ", raw.strip())
    if text in ALIASES:
        return ALIASES[text]
    if text.endswith("[]"):
        return normalize_type(text[:-2], namespace, known) + "[]"
    if text.startswith(("List<", "IReadOnlyList<", "IEnumerable<", "Dictionary<")):
        # 字段结构哈希使用运行时类型的全名；泛型保留规范化参数。
        def repl(m: re.Match) -> str:
            inner = m.group(1)
            args = ",".join(normalize_type(x, namespace, known)
                            for x in inner.split(","))
            return f"{m.group(1)}<{args}>"
        return re.sub(r"([A-Za-z_]\w*)<([^<>]+)>", repl, text)
    base = text.split(".")[-1]
    if base in known:
        ns = known[base].get("namespace") or namespace
        return f"{ns}.{base}" if ns else base
    if "." not in text and namespace:
        return f"{namespace}.{text}"
    return text


def parse_dump(path: Path) -> dict[str, Any]:
    known: dict[str, Any] = {}
    ns = ""
    current: dict[str, Any] | None = None
    depth = 0
    opened = False

    def finish() -> None:
        nonlocal current, depth, opened
        if current is not None:
            known[current["name"]] = current
        current = None
        depth = 0
        opened = False

    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n")
            mns = NAMESPACE_RE.match(line)
            if mns and current is None:
                ns = mns.group(1)
                continue
            if current is None:
                mc = CLASS_RE.match(line.strip())
                if not mc:
                    continue
                name, base, typedef = mc.groups()
                current = {"name": name, "namespace": ns,
                           "base": (base or "").split("//")[0].strip(),
                           "typedef": int(typedef), "fields": []}
                depth = 0
                opened = False
                continue

            if not opened:
                if "{" in line:
                    opened = True
                    depth = line.count("{") - line.count("}")
                    if depth <= 0:
                        finish()
                continue

            # 只收集类主体第一层的公开实例字段；嵌套类/方法不算。
            if depth == 1:
                mf = FIELD_RE.match(line)
                if mf:
                    ftype, fname = mf.groups()
                    current["fields"].append({"name": fname, "type_raw": ftype})
            # dump.cs 的方法体为空，但属性/嵌套类型仍有大括号。
            depth += line.count("{") - line.count("}")
            if depth <= 0:
                finish()
    finish()

    # 第二遍：字段类型规范化（此时已知所有类的命名空间）。
    for item in known.values():
        for field in item["fields"]:
            field["type"] = normalize_type(field.pop("type_raw"),
                                           item["namespace"], known)
    return known


def type_code(item: dict[str, Any]) -> int:
    full = (item["namespace"] + "." if item["namespace"] else "") + item["name"]
    body = "".join(f"{f['name']}:{f['type']}," for f in item["fields"])
    digest = hashlib.md5((full + "{" + body + "}").encode("utf-8")).digest()
    return (struct.unpack("<I", digest[:4])[0] << 2) & 0xFFFFFFFF


def build(dump: Path) -> dict[str, Any]:
    classes = parse_dump(dump)
    protocols = {}
    for name, item in classes.items():
        if not name.startswith(("C2M_", "M2C_")):
            continue
        protocols[str(type_code(item))] = {
            "name": name,
            "namespace": item["namespace"],
            "base": item["base"],
            "fields": item["fields"],
        }
    return {
        "schema_version": 1,
        "algorithm": "md5-fullname-own-public-instance-fields-u32le-shl2",
        "protocol_count": len(protocols),
        "protocols": protocols,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dump", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    data = build(args.dump)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(args.out.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")
    tmp.replace(args.out)
    print(f"协议 {data['protocol_count']} 个 → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
