#!/usr/bin/env python3
"""从外部 APK/IL2CPP 资料提取 UI 语义索引（只读）。

支持两类输入：

1. ``--dump`` 指向 Il2CppDumper 的 dump.cs；
2. ``--app-root`` 指向包含 ``_Reverse/symbols/dump.cs`` 和
   ``games.*/files/com.unity.addressables`` 的外部目录；
3. ``--apk`` 可选：只列出 Unity 资源条目和大小，不解压、不执行。

输出 JSON 只包含页面类、序列化字段、方法签名和 Addressables 资源键，
不包含请求头、Token、Cookie、账号 ID 或抓包正文。它是“候选规则证据”，
不是网页版当前页面状态，也不会被执行器自动当成点击授权。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CLASS_RE = re.compile(
    r"^(?:public|internal|private|protected)?\s*(?:sealed\s+|abstract\s+|static\s+)*"
    r"class\s+([A-Za-z_][A-Za-z0-9_<>]*).*?//\s*TypeDefIndex:\s*(\d+)"
)
FIELD_RE = re.compile(
    r"^\s*(?:\[SerializeField\][^\n]*)?"
    r"(?:public|private|protected|internal)\s+"
    r"([\w.<>\[\], ]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*;\s*//\s*0x[0-9A-Fa-f]+"
)
METHOD_RE = re.compile(
    r"^\s*(?:public|private|protected|internal)\s+"
    r"([\w.<>\[\], ]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*\{\s*\}"
)
UI_WORDS = ("wnd", "window", "panel", "page", "dialog", "popup", "view", "scene")
ACTION_WORDS = ("open", "show", "close", "load", "enter", "back", "receive",
                "claim", "challenge", "sweep", "skip", "buy", "purchase",
                "send", "dispatch", "fight", "result", "reward", "update",
                "click", "tap", "select", "set")
DANGEROUS_PROTOCOL_RE = re.compile(
    r"(token|cookie|jwt|password|passwd|secret|authorization|accountid|guid)",
    re.I,
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def parse_dump(dump_path: Path, include_all: bool = False) -> dict[str, Any]:
    classes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    brace_depth = 0

    def finish() -> None:
        nonlocal current
        if current is None:
            return
        name = current["name"].lower()
        if include_all or any(w in name for w in UI_WORDS):
            classes.append(current)
        current = None

    with dump_path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n")
            cm = CLASS_RE.match(line.strip())
            if cm:
                finish()
                current = {
                    "name": cm.group(1),
                    "typedef": int(cm.group(2)),
                    "fields": [],
                    "methods": [],
                }
                brace_depth = 0
                continue
            if current is None:
                continue
            if "{" in line:
                brace_depth += line.count("{")
            if "}" in line:
                brace_depth -= line.count("}")
                if brace_depth <= 0 and current["fields"] or (
                        brace_depth <= 0 and current["methods"]):
                    finish()
                    continue
                if brace_depth <= 0:
                    finish()
                    continue
            fm = FIELD_RE.match(line)
            if fm:
                field_type, field_name = fm.group(1).strip(), fm.group(2)
                if DANGEROUS_PROTOCOL_RE.search(field_name):
                    continue
                current["fields"].append({"type": field_type, "name": field_name})
                continue
            mm = METHOD_RE.match(line)
            if mm:
                ret, name, args = mm.groups()
                low = name.lower()
                if not include_all and not any(w in low for w in ACTION_WORDS):
                    continue
                # 参数只保留类型，避免默认值/变量名中偶然出现敏感内容。
                arg_types = []
                for arg in args.split(","):
                    arg = arg.strip()
                    if not arg:
                        continue
                    parts = arg.split()
                    arg_types.append(parts[0] if parts else arg)
                current["methods"].append({
                    "return": ret.strip(), "name": name, "params": arg_types,
                })
    finish()
    return {"source": "dump.cs", "class_count": len(classes), "classes": classes}


def parse_catalog(path: Path) -> dict[str, Any]:
    data = json.loads(_read_text(path))
    ids = data.get("m_InternalIds") or []
    safe: list[str] = []
    for value in ids:
        text = str(value)
        if DANGEROUS_PROTOCOL_RE.search(text):
            continue
        # 只保留资源/配置路径，过滤播放器选项和可能含账号信息的 URL。
        if text.startswith(("http://", "https://")):
            continue
        if any(text.lower().endswith(ext) for ext in
               (".png", ".asset", ".bundle", ".json", ".xml", ".bytes")):
            safe.append(text)
    return {
        "source": path.name,
        "resource_count": len(safe),
        "resources": safe,
        "groups": dict(Counter(
            text.split("/")[2] if text.startswith("Assets/Bundles/") and len(text.split("/")) > 2
            else text.split("/")[0]
            for text in safe
        ).most_common(40)),
    }


def inspect_apk(path: Path) -> dict[str, Any]:
    entries = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename
            if name.startswith(("assets/bin/Data/", "assets/aa/")) or name.startswith("lib/"):
                entries.append({"path": name, "size": info.file_size})
    return {"source": path.name, "entry_count": len(entries), "entries": entries}


def find_default_dump(app_root: Path) -> Path:
    return app_root / "_Reverse" / "symbols" / "dump.cs"


def find_catalogs(app_root: Path) -> list[Path]:
    base = app_root / "games.kyonyuufantasyburst" / "files" / "com.unity.addressables"
    return sorted(base.glob("catalog_*.json"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app-root", type=Path,
                    help="APP 反编译根目录；自动寻找 dump.cs 和最新 Addressables catalog")
    ap.add_argument("--dump", type=Path, help="直接指定 dump.cs")
    ap.add_argument("--catalog", type=Path, action="append", default=[],
                    help="直接指定 catalog JSON，可多次")
    ap.add_argument("--apk", type=Path, help="可选：列出 APK 内 Unity 资源条目")
    ap.add_argument("--out", type=Path, required=True, help="输出 JSON")
    ap.add_argument("--all-classes", action="store_true",
                    help="保留所有类（默认只保留名称像 UI 的类）")
    args = ap.parse_args(argv)

    dump = args.dump
    catalogs = list(args.catalog)
    if args.app_root:
        dump = dump or find_default_dump(args.app_root)
        if not catalogs:
            found = find_catalogs(args.app_root)
            catalogs = found[-1:] if found else []
    if dump is None or not dump.is_file():
        ap.error("找不到 dump.cs，请用 --dump 或 --app-root 指定")

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "evidence": "apk_static_inferred",
        "notice": "仅用于离线生成候选页面关系；网页版必须由当前帧确认后才能执行动作。",
        "ui": parse_dump(dump, args.all_classes),
        "catalogs": [parse_catalog(p) for p in catalogs if p.is_file()],
    }
    if args.apk:
        if not args.apk.is_file():
            ap.error(f"APK 不存在：{args.apk}")
        result["apk"] = inspect_apk(args.apk)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(args.out.suffix + ".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(args.out)
    print(f"UI 类 {result['ui']['class_count']}， catalog {len(result['catalogs'])}，"
          f"资源 {sum(c['resource_count'] for c in result['catalogs'])}")
    print(f"已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
