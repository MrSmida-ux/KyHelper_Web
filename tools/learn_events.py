#!/usr/bin/env python3
"""离线学习模板引用、历史日志与失败截图，并生成事件草案。

本工具只读游戏相关资料，不连接浏览器/游戏，不导入 GameSession，也不执行
任何点击。写入范围仅有：

* ``tasks/recipes/_states/inventory.json``
* ``tasks/recipes/_states/drafts/*.yaml``（只覆盖显式 ``draft: true`` 的文件）
* ``logs/state-learning-report.json``

用法示例::

    python tools/learn_events.py --no-images
    python tools/learn_events.py --limit-shots 20

"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Iterable, Sequence

import cv2
import numpy as np
import yaml

SCHEMA_VERSION = 1
GENERATOR = "tools/learn_events.py"
DEFAULT_THRESHOLD = 0.85
TOP_CANDIDATES = 5
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

# 这些步骤没有可作为“结果页锚点”的模板。向后寻找下一个视觉步骤时允许跨过
# 它们，但不会跨过 home/back/分支等步骤，更不会跨出当前 then/else 序列。
TRANSIENT_OPS = {"note", "sleep", "wait_stable", "wait_battle"}

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
CLICK_RE = re.compile(r"点击\s*\[\s*([^\]]+?)\s*\]\s*@\s*\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)")
FIND_BRACKET_RE = re.compile(r"(?<!没)(?<!未)找到\s*\[\s*([^\]]+?)\s*\]")
FIND_BARE_RE = re.compile(
    r"(?<!没)(?<!未)找到\s+([^\s@()（）\[\]【】，,：:]+?)\s*@\s*"
    r"\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)\s*相似度\s*=\s*([0-9.]+)"
)
APPEAR_RE = re.compile(
    r"(?:出现|命中)\s+\[?([^\s@()（）\[\]【】，,：:]+?)\]?\s*@\s*"
    r"\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)\s*(?:相似度\s*=\s*([0-9.]+))?"
)
TIMEOUT_RE = re.compile(r"等待\s*\[\s*([^\]]+?)\s*\]\s*超时\s*([0-9.]+)?")
TIMEOUT_ANY_RE = re.compile(r"等待\s+(.+?)\s+任意一个出现超时")
SHOT_IN_LOG_RE = re.compile(r"(?:现场\s*[:：]\s*)([^）)]+\.(?:png|jpg|jpeg))", re.I)


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def rel_path(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()


def clean_number(value: float | int) -> float | int:
    number = round(float(value), 3)
    return int(number) if number.is_integer() else number


def read_image(path: Path) -> np.ndarray | None:
    """用 np.fromfile + imdecode 读取图片，兼容中文/非 ANSI 路径。"""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except (OSError, ValueError, cv2.error):
        return None


def read_text_smart(path: Path) -> str:
    """日志编码不一致时尽量读取；最终使用替换字符，不让坏文件中断扫描。"""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def atomic_write_text(path: Path, text: str) -> None:
    """同目录临时文件 + os.replace，避免半写入或直接截断旧结果。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_json_atomic(path: Path, data: Any) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path, text)


def write_yaml_atomic(path: Path, data: dict[str, Any], header: str = "") -> None:
    body = yaml.safe_dump(
        data, allow_unicode=True, sort_keys=False, indent=2, width=120,
        default_flow_style=False,
    )
    atomic_write_text(path, header + body)


def as_xy(value: Any) -> list[float | int] | None:
    if isinstance(value, dict):
        if "x" in value and "y" in value:
            value = [value.get("x"), value.get("y")]
        else:
            return None
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    try:
        return [clean_number(float(value[0])), clean_number(float(value[1]))]
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_step(raw: Any) -> tuple[str, dict[str, Any]]:
    """兼容字符串、op 形式和 ``- tap_img: {...}`` 形式，但不导入 core。"""
    if isinstance(raw, str):
        return raw.strip(), {}
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"步骤必须是非空映射或字符串：{raw!r}")
    if "op" in raw:
        op = str(raw["op"])
        args = {k: v for k, v in raw.items() if k != "op"}
        return op, args
    op = str(next(iter(raw)))
    value = raw[op]
    extra = {k: v for k, v in raw.items() if k != op}
    if isinstance(value, dict):
        args = dict(value)
    elif value is None:
        args = {}
    else:
        args = {"value": value}
    args.update(extra)
    return op, args


def step_targets(op: str, args: dict[str, Any]) -> list[str]:
    if op in {"tap_img", "wait", "if"}:
        value = args.get("target", args.get("value", args.get("name")))
        values = value if isinstance(value, (list, tuple)) else [value]
    elif op == "wait_any":
        value = args.get("target", args.get("value", args.get("names")))
        values = value if isinstance(value, (list, tuple)) else [value]
    else:
        return []
    result: list[str] = []
    for value in values:
        if isinstance(value, str) and value and value not in result:
            result.append(value)
    return result


def step_summary(step: dict[str, Any] | None) -> dict[str, Any] | None:
    if step is None:
        return None
    return {
        "step": step["index"],
        "step_path": step["step_path"],
        "op": step["op"],
        "targets": step["targets"],
    }


# ---------------------------------------------------------------------------
# 模板清单与 YAML 引用
# ---------------------------------------------------------------------------
def scan_templates(root: Path, errors: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    directory = root / "assets" / "templates"
    stems: set[str] = set()
    files: dict[str, dict[str, Path]] = defaultdict(dict)
    if directory.is_dir():
        for path in sorted(directory.iterdir(), key=lambda p: p.name):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix == ".json" or suffix in IMAGE_SUFFIXES:
                kind = "json" if suffix == ".json" else "image"
                # 同名 .jpg/.png 时优先 PNG；正常仓库每个模板只有一张图。
                if kind not in files[path.stem] or suffix == ".png":
                    files[path.stem][kind] = path
                stems.add(path.stem)

    templates: dict[str, dict[str, Any]] = {}
    for name in sorted(stems):
        paths = files[name]
        image_path = paths.get("image")
        json_path = paths.get("json")
        image_size: list[int] | None = None
        image_error: str | None = None
        if image_path is not None:
            image = read_image(image_path)
            if image is None:
                image_error = "图片不存在、为空或无法解码"
                errors.append({"kind": "bad_template_image", "template": name,
                               "path": rel_path(root, image_path), "error": image_error})
            else:
                h, w = image.shape[:2]
                image_size = [int(w), int(h)]
        else:
            image_error = "缺少图片"
            errors.append({"kind": "missing_template_image", "template": name,
                           "path": rel_path(root, directory / f"{name}.png"),
                           "error": image_error})

        meta: dict[str, Any] = {}
        json_error: str | None = None
        xy: list[float | int] | None = None
        ref: list[int] | None = None
        if json_path is not None:
            try:
                loaded = json.loads(read_text_smart(json_path))
                if not isinstance(loaded, dict):
                    raise ValueError("模板 JSON 顶层必须是对象")
                meta = loaded
                raw_xy = as_xy([loaded.get("x"), loaded.get("y")])
                if raw_xy is not None:
                    xy = raw_xy
                elif "x" in loaded or "y" in loaded:
                    json_error = "x/y 不完整或不是数字"
                try:
                    rw, rh = int(loaded.get("ref_w") or 0), int(loaded.get("ref_h") or 0)
                    if rw > 0 and rh > 0:
                        ref = [rw, rh]
                    elif loaded.get("ref_w") is not None or loaded.get("ref_h") is not None:
                        json_error = "ref_w/ref_h 必须为正数"
                except (TypeError, ValueError):
                    json_error = "ref_w/ref_h 不是整数"
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                json_error = str(exc)
                errors.append({"kind": "bad_template_json", "template": name,
                               "path": rel_path(root, json_path), "error": str(exc)})

        entry: dict[str, Any] = {
            "name": name,
            "image": rel_path(root, image_path) if image_path else None,
            "json": rel_path(root, json_path) if json_path else None,
            "image_size": image_size,
            "xy": xy,
            "ref": ref,
            "references": [],
            "recipes": [],
        }
        if image_error:
            entry["image_error"] = image_error
        if json_error:
            entry["json_error"] = json_error
        templates[name] = entry
    return templates


def click_offset_for(
    template: dict[str, Any] | None,
    at: list[float | int] | None,
) -> list[float | int] | None:
    if not template or at is None:
        return None
    size = template.get("image_size")
    xy = template.get("xy")
    if not size or not xy or len(size) != 2 or len(xy) != 2:
        return None
    center_x = float(xy[0]) + float(size[0]) / 2.0
    center_y = float(xy[1]) + float(size[1]) / 2.0
    return [
        clean_number(float(at[0]) - center_x),
        clean_number(float(at[1]) - center_y),
    ]


def iter_recipe_files(root: Path) -> list[Path]:
    directory = root / "tasks" / "recipes"
    files: list[Path] = []
    if directory.is_dir():
        files.extend(sorted(directory.glob("*.yaml"), key=lambda p: p.name))
        embedded = directory / "_embedded"
        if embedded.is_dir():
            files.extend(sorted(embedded.glob("*.yaml"), key=lambda p: p.name))
    return files


def walk_steps(
    raw_steps: Any,
    recipe_path: str,
    branch: str,
    templates: dict[str, dict[str, Any]],
    unresolved: list[dict[str, Any]],
    issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """展平一个步骤序列，并返回带相邻关系的记录；递归处理 if/repeat。"""
    if raw_steps is None:
        return []
    if not isinstance(raw_steps, list):
        raise ValueError(f"{branch} 步骤列表必须是数组")

    records: list[dict[str, Any]] = []
    for position, raw in enumerate(raw_steps, start=1):
        step_path = f"{branch}[{position - 1}]"
        try:
            op, args = normalize_step(raw)
        except (ValueError, TypeError) as exc:
            issues.append({"recipe": recipe_path, "step_path": step_path, "error": str(exc)})
            continue
        at = as_xy(args.get("at"))
        if args.get("at") is not None and at is None:
            issues.append({"recipe": recipe_path, "step_path": step_path,
                           "error": "at 必须是 [x, y]"})
        targets = step_targets(op, args)
        record = {
            "index": position,
            "step_path": step_path,
            "branch": branch,
            "op": op,
            "args": args,
            "targets": targets,
            "at": at,
        }
        records.append(record)

        for target in targets:
            template = templates.get(target)
            offset = click_offset_for(template, at)
            reference = {
                "recipe": recipe_path,
                "step": position,
                "step_path": step_path,
                "branch": branch,
                "op": op,
                "at": at,
                "click_offset": offset,
                "region": args.get("region"),
                "optional": bool(args.get("optional", False)),
            }
            if args.get("offset") is not None:
                reference["configured_offset"] = args.get("offset")
            if template is None:
                unresolved.append({**reference, "template": target})
            else:
                template["references"].append({"template": target, **reference})
                if recipe_path not in template["recipes"]:
                    template["recipes"].append(recipe_path)

        # 递归分支。then/else 属于当前 if 之下，repeat.steps 同理。
        for key in ("then", "else"):
            child = args.get(key)
            if isinstance(child, list):
                records.extend(walk_steps(
                    child, recipe_path, f"{step_path}.{key}", templates, unresolved, issues
                ))
        child = args.get("steps")
        if isinstance(child, list):
            records.extend(walk_steps(
                child, recipe_path, f"{step_path}.steps", templates, unresolved, issues
            ))
    return records


def next_visual_step(record: dict[str, Any], records: list[dict[str, Any]],
                     index: int) -> tuple[dict[str, Any] | None, list[int]]:
    """只在同一线性分支内寻找后续视觉步骤，不把 else 当成 then 的结果。"""
    skipped: list[int] = []
    for following in records[index + 1:]:
        if following["branch"] != record["branch"]:
            return None, skipped
        if following["targets"]:
            return following, skipped
        if following["op"] in TRANSIENT_OPS:
            skipped.append(following["index"])
            continue
        return None, skipped
    return None, skipped


def build_event(
    recipe_path: str,
    record: dict[str, Any],
    previous: dict[str, Any] | None,
    following: dict[str, Any] | None,
    skipped: list[int],
    event_number: int,
) -> dict[str, Any]:
    args = record["args"]
    target = record["targets"][0]
    outcome_candidates = []
    if following is not None:
        for outcome_target in following["targets"]:
            outcome_candidates.append({
                "template": outcome_target,
                "step": following["index"],
                "step_path": following["step_path"],
                "op": following["op"],
                "relation": "next_visual_step_in_same_branch",
                "evidence": "inferred",
            })

    reasons = ["no_post_click_result_screenshot"]
    if not outcome_candidates:
        reasons.append("no_adjacent_outcome_template")
    if skipped:
        reasons.append("transient_steps_between_outcome")

    event: dict[str, Any] = {
        "id": f"e{event_number:03d}",
        "evidence": "inferred",
        "consumable": "unknown",
        "needs_sample": True,
        "sample_reasons": reasons,
        "step": record["index"],
        "step_path": record["step_path"],
        "branch": record["branch"],
        "action": "tap_img",
        "target": target,
        "at": record["at"],
        "click_offset": record.get("click_offset"),
        "region": args.get("region"),
        "optional": bool(args.get("optional", False)),
        "outcome_candidates": outcome_candidates,
        "source": {"recipe": recipe_path, "step_path": record["step_path"]},
        "adjacent": {
            "previous": step_summary(previous),
            "immediately_next": None,
            "outcome": step_summary(following),
            "skipped_transient_steps": skipped,
        },
    }
    if args.get("offset") is not None:
        event["configured_offset"] = args.get("offset")
    for key in ("timeout", "threshold", "settle"):
        if key in args:
            event[key] = args[key]
    # 立即下一步单独保留，避免“跨过 wait_stable”后丢失原始相邻关系。
    # records 的下一项由调用方通过 _immediate_next 临时传入。
    if "_immediate_next" in record:
        event["adjacent"]["immediately_next"] = step_summary(record["_immediate_next"])
    return event


def analyze_recipes(
    root: Path,
    templates: dict[str, dict[str, Any]],
    errors: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]],
           list[dict[str, Any]]]:
    unresolved: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    recipes: list[dict[str, Any]] = []
    bundles: list[dict[str, Any]] = []

    for path in iter_recipe_files(root):
        recipe_path = rel_path(root, path)
        try:
            data = yaml.safe_load(read_text_smart(path)) or {}
            if not isinstance(data, dict):
                raise ValueError("YAML 顶层必须是映射")
            records = walk_steps(data.get("steps", []), recipe_path, "main",
                                 templates, unresolved, issues)
        except (OSError, UnicodeError, yaml.YAMLError, ValueError, TypeError) as exc:
            errors.append({"kind": "bad_recipe", "recipe": recipe_path, "error": str(exc)})
            recipes.append({"recipe": recipe_path, "ok": False, "error": str(exc),
                            "event_count": 0})
            continue

        events: list[dict[str, Any]] = []
        for i, record in enumerate(records):
            if record["op"] != "tap_img" or not record["targets"]:
                continue
            target = record["targets"][0]
            record["click_offset"] = click_offset_for(templates.get(target), record["at"])
            previous = (records[i - 1] if i > 0
                        and records[i - 1]["branch"] == record["branch"] else None)
            following, skipped = next_visual_step(record, records, i)
            if i + 1 < len(records) and records[i + 1]["branch"] == record["branch"]:
                record["_immediate_next"] = records[i + 1]
            event = build_event(recipe_path, record, previous, following, skipped,
                                len(events) + 1)
            events.append(event)

        recipes.append({
            "recipe": recipe_path,
            "key": data.get("key"),
            "name": data.get("name"),
            "ok": True,
            "step_records": len(records),
            "event_count": len(events),
            "draft": f"tasks/recipes/_states/drafts/{path.name}",
        })
        bundles.append({"recipe": recipe_path, "path": path, "data": data,
                        "events": events})
    return recipes, unresolved, issues, bundles


# ---------------------------------------------------------------------------
# 草案安全写入
# ---------------------------------------------------------------------------
def draft_document(bundle: dict[str, Any]) -> dict[str, Any]:
    data = bundle["data"]
    events = bundle["events"]
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "draft": True,
        "recipe": bundle["recipe"],
        "key": data.get("key"),
        "name": data.get("name"),
        "evidence": "inferred",
        "consumable": "unknown",
        "needs_sample": any(event["needs_sample"] for event in events),
        "notice": "仅由相邻 YAML 步骤推断；未获得消耗动作授权，采样确认前禁止自动点击。",
        "events": events,
    }


def write_drafts(
    root: Path,
    bundles: list[dict[str, Any]],
    errors: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    output_dir = root / "tasks" / "recipes" / "_states" / "drafts"
    results: list[dict[str, Any]] = []
    used_names: dict[str, str] = {}
    for bundle in bundles:
        source = bundle["path"]
        recipe_path = bundle["recipe"]
        target = output_dir / source.name
        rel_target = rel_path(root, target)
        if source.name in used_names and used_names[source.name] != recipe_path:
            message = f"同名 YAML 草案冲突：{used_names[source.name]} 与 {recipe_path}"
            errors.append({"kind": "draft_name_collision", "recipe": recipe_path,
                           "error": message})
            results.append({"recipe": recipe_path, "draft": rel_target,
                            "status": "error", "error": message})
            continue
        used_names[source.name] = recipe_path

        document = draft_document(bundle)
        try:
            if target.exists():
                try:
                    old = yaml.safe_load(read_text_smart(target))
                except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
                    results.append({"recipe": recipe_path, "draft": rel_target,
                                    "status": "protected", "reason": f"现有文件无法解析：{exc}"})
                    continue
                if not isinstance(old, dict) or old.get("draft") is not True:
                    results.append({"recipe": recipe_path, "draft": rel_target,
                                    "status": "protected",
                                    "reason": "现有文件不是显式 draft: true，未覆盖"})
                    continue
            text = yaml.safe_dump(
                document, allow_unicode=True, sort_keys=False, indent=2, width=120,
                default_flow_style=False,
            )
            header = (
                "# 离线推断草案：只有 draft: true 时工具才会更新。\n"
                "# consumable=unknown；needs_sample=true 的事件不得据此获得消耗点击权限。\n"
            )
            new_text = header + text
            if target.exists() and target.read_text(encoding="utf-8") == new_text:
                status = "unchanged"
            else:
                atomic_write_text(target, new_text)
                status = "written"
            results.append({"recipe": recipe_path, "draft": rel_target,
                            "status": status, "event_count": len(document["events"])})
        except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
            errors.append({"kind": "draft_write_failed", "recipe": recipe_path,
                           "draft": rel_target, "error": str(exc)})
            results.append({"recipe": recipe_path, "draft": rel_target,
                            "status": "error", "error": str(exc)})
    return results


# ---------------------------------------------------------------------------
# 日志统计
# ---------------------------------------------------------------------------
def empty_template_stats() -> dict[str, Any]:
    return {
        "success_hits": 0,
        "clicks": 0,
        "timeouts": 0,
        "retaps": 0,
        "retap_suppressed": 0,
        "score_min": None,
        "score_max": None,
        "score_sum": 0.0,
        "score_count": 0,
        "last_match": None,
        "last_click": None,
        "last_timeout": None,
    }


def add_score(stats: dict[str, Any], score: float) -> None:
    stats["score_count"] += 1
    stats["score_sum"] += score
    stats["score_min"] = score if stats["score_min"] is None else min(stats["score_min"], score)
    stats["score_max"] = score if stats["score_max"] is None else max(stats["score_max"], score)


def parse_logs(root: Path, errors: list[dict[str, Any]]) -> dict[str, Any]:
    log_dir = root / "logs"
    files = sorted(log_dir.glob("run_*.log")) if log_dir.is_dir() else []
    by_name: dict[str, dict[str, Any]] = defaultdict(empty_template_stats)
    timeout_events: list[dict[str, Any]] = []
    retap_events: list[dict[str, Any]] = []
    totals = {
        "files": len(files), "read_errors": 0, "lines": 0,
        "success_hits": 0, "clicks": 0, "timeouts": 0,
        "retaps": 0, "retap_suppressed": 0, "unscoped_timeouts": 0,
    }

    def bump(name: str, kind: str) -> dict[str, Any]:
        stats = by_name[name]
        stats[kind] += 1
        totals[kind] += 1
        return stats

    for path in files:
        rel_log = rel_path(root, path)
        try:
            text = read_text_smart(path)
        except OSError as exc:
            totals["read_errors"] += 1
            errors.append({"kind": "bad_log", "log": rel_log, "error": str(exc)})
            continue
        for line_number, original in enumerate(text.splitlines(), start=1):
            totals["lines"] += 1
            line = ANSI_RE.sub("", original).strip()
            if not line:
                continue

            click = CLICK_RE.search(line)
            if click:
                name, x, y = click.groups()
                stats = bump(name, "clicks")
                stats["last_click"] = {"x": int(x), "y": int(y), "log": rel_log,
                                       "line": line_number}

            success = False
            for match in FIND_BARE_RE.finditer(line):
                name, x, y, score_text = match.groups()
                try:
                    score = float(score_text)
                except ValueError:
                    score = None
                stats = bump(name, "success_hits")
                if score is not None:
                    add_score(stats, score)
                stats["last_match"] = {"x": int(x), "y": int(y), "score": score,
                                       "log": rel_log, "line": line_number}
                success = True
            if not success:
                for match in FIND_BRACKET_RE.finditer(line):
                    name = match.group(1).strip()
                    stats = bump(name, "success_hits")
                    stats["last_match"] = {"log": rel_log, "line": line_number}
                    success = True
            for match in APPEAR_RE.finditer(line):
                name, x, y, score_text = match.groups()
                # “找到”行已经统计过；APPEAR 主要覆盖“出现/命中”。
                if "找到" in line:
                    continue
                try:
                    score = float(score_text) if score_text else None
                except ValueError:
                    score = None
                stats = bump(name, "success_hits")
                if score is not None:
                    add_score(stats, score)
                stats["last_match"] = {"x": int(x), "y": int(y), "score": score,
                                       "log": rel_log, "line": line_number}

            timeout = TIMEOUT_RE.search(line)
            if timeout:
                name = timeout.group(1).strip()
                seconds = timeout.group(2)
                shot = SHOT_IN_LOG_RE.search(line)
                event = {
                    "template": name, "seconds": float(seconds) if seconds else None,
                    "log": rel_log, "line": line_number,
                    "screenshot": shot.group(1) if shot else None,
                    "message": line[-300:],
                }
                stats = bump(name, "timeouts")
                stats["last_timeout"] = {k: event[k] for k in ("log", "line", "seconds")}
                timeout_events.append(event)
            elif TIMEOUT_ANY_RE.search(line):
                raw_names = TIMEOUT_ANY_RE.search(line).group(1)  # type: ignore[union-attr]
                names = [n.strip(" []、,，") for n in re.split(r"[,，、\s]+", raw_names) if n.strip(" []、,，")]
                for name in names:
                    bump(name, "timeouts")
                timeout_events.append({"templates": names, "log": rel_log,
                                       "line": line_number, "message": line[-300:]})
            elif "超时" in line and ("等待" in line or "等" in line):
                totals["unscoped_timeouts"] += 1

            if "不再重点" in line or "禁止重点" in line:
                name = extract_retap_name(line)
                if name:
                    bump(name, "retap_suppressed")
                else:
                    totals["retap_suppressed"] += 1
            elif "重点上一步" in line or "重点一次" in line:
                name = extract_retap_name(line)
                event = {"template": name, "log": rel_log, "line": line_number,
                         "message": line[-300:]}
                if name:
                    bump(name, "retaps")
                else:
                    totals["retaps"] += 1
                retap_events.append(event)

    templates: dict[str, Any] = {}
    for name in sorted(by_name):
        stats = by_name[name]
        score_count = stats.pop("score_count")
        score_sum = stats.pop("score_sum")
        stats["avg_score"] = round(score_sum / score_count, 4) if score_count else None
        for key in ("score_min", "score_max"):
            if stats[key] is not None:
                stats[key] = round(stats[key], 4)
        templates[name] = stats

    return {
        **totals,
        "by_template": templates,
        "timeout_events": timeout_events,
        "retap_events": retap_events,
    }


def extract_retap_name(line: str) -> str | None:
    patterns = [
        r"上一步\s*\[\s*([^\]]+?)\s*\]",
        r"tap_img\s+([^\s]+?)\s+没等到",
        r"点击\s*\[\s*([^\]]+?)\s*\]",
    ]
    for pattern in patterns:
        match = re.search(pattern, line)
        if match:
            return match.group(1).strip()
    return None


# ---------------------------------------------------------------------------
# 截图只读回放
# ---------------------------------------------------------------------------
def discover_screenshots(root: Path) -> tuple[list[Path], list[Path]]:
    logs = root / "logs"
    fails = sorted((logs / "fails").glob("*.png")) if (logs / "fails").is_dir() else []
    shots = sorted((logs / "shots").glob("*.png")) if (logs / "shots").is_dir() else []
    return fails, shots


def load_matcher_class(root: Path) -> type:
    """按文件加载 core/vision.py，避免执行 core/__init__.py 的 GameSession 导入。"""
    vision_path = root / "core" / "vision.py"
    if vision_path.is_file():
        module_name = "_kyhelper_offline_vision"
        spec = importlib.util.spec_from_file_location(module_name, vision_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载 {vision_path}")
        module = importlib.util.module_from_spec(spec)
        assert isinstance(module, ModuleType)
        spec.loader.exec_module(module)
        return module.Matcher
    # 临时测试仓库没有 core 时，允许复用当前 Python 路径中的实现。
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from core.vision import Matcher  # type: ignore[import-not-found]
    return Matcher


def expected_template_from_filename(path: Path) -> str | None:
    stem = path.stem
    match = re.search(r"(?:^|_)timeout_(.+)$", stem)
    if match:
        name = match.group(1)
        if name and name != "any":
            return name
    return None


def match_to_dict(match: Any) -> dict[str, Any]:
    return {
        "name": match.name,
        "score": round(float(match.score), 4),
        "center": [int(match.cx), int(match.cy)],
        "box": [int(match.x), int(match.y), int(match.w), int(match.h)],
    }


def replay_one(
    matcher: Any,
    path: Path,
    root: Path,
    kind: str,
    template_names: Sequence[str],
    default_threshold: float,
    errors: list[dict[str, Any]],
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "file": rel_path(root, path),
        "kind": kind,
        "expected_template": expected_template_from_filename(path),
        "status": "unknown",
        "default_threshold": default_threshold,
        "top_candidates": [],
        "threshold_candidates": [],
    }
    screen = read_image(path)
    if screen is None:
        record["error"] = "截图无法解码或为空"
        errors.append({"kind": "bad_screenshot", "file": record["file"],
                       "error": record["error"]})
        return record

    candidates: list[dict[str, Any]] = []
    template_errors: set[str] = set()
    for name in template_names:
        try:
            # 先用模板 JSON 的 ROI；低分或未命中时关闭 ROI 做全图粗搜。
            matcher.roi = True
            best = matcher.find(screen, name, threshold=-1.0)
            if best is None or float(best.score) < default_threshold:
                matcher.roi = False
                full = matcher.find(screen, name, threshold=-1.0)
                if full is not None and (best is None or float(full.score) > float(best.score)):
                    best = full
            matcher.roi = True
            if best is None:
                continue
            item = match_to_dict(best)
            item["above_threshold"] = item["score"] >= default_threshold
            candidates.append(item)
        except Exception as exc:  # 单个坏模板/异常不能毁掉整张图的报告。
            if name not in template_errors:
                template_errors.add(name)
                errors.append({"kind": "template_replay_failed", "template": name,
                               "file": record["file"], "error": str(exc)})
            continue

    candidates.sort(key=lambda item: (-item["score"], item["name"]))
    top = candidates[:TOP_CANDIDATES]
    confirmed = [item for item in candidates if item["above_threshold"]]
    confirmed.sort(key=lambda item: (-item["score"], item["name"]))
    record["top_candidates"] = top
    record["threshold_candidates"] = confirmed
    record["status"] = "confirmed" if confirmed else "unknown"
    if record["expected_template"]:
        expected = next((item for item in candidates
                         if item["name"] == record["expected_template"]), None)
        record["expected_match"] = expected
    return record


def replay_screenshots(
    root: Path,
    templates: dict[str, dict[str, Any]],
    enabled: bool,
    limit: int,
    errors: list[dict[str, Any]],
    matcher_factory: Callable[[Path], type] | None = None,
) -> dict[str, Any]:
    fails, shots = discover_screenshots(root)
    total_available = len(fails) + len(shots)
    selected = fails + shots
    if limit > 0:
        selected = selected[:limit]
    result: dict[str, Any] = {
        "enabled": enabled,
        "default_threshold": DEFAULT_THRESHOLD,
        "top_candidate_count": TOP_CANDIDATES,
        "available": {"fails": len(fails), "shots": len(shots), "total": total_available},
        "selected": len(selected) if enabled else 0,
        "limit": limit,
        "failures": [],
        "shots": [],
        "confirmed": 0,
        "unknown": 0,
        "errors": 0,
    }
    if not enabled:
        result["skipped"] = total_available
        return result

    template_names = sorted(
        name for name, entry in templates.items()
        if entry.get("image_size") and not entry.get("image_error")
    )
    try:
        loader = matcher_factory or load_matcher_class
        matcher_class = loader(root)
        matcher = matcher_class(str(root / "assets" / "templates"),
                                threshold=DEFAULT_THRESHOLD)
    except Exception as exc:
        message = f"Matcher 初始化失败，所有截图均标为 unknown：{exc}"
        errors.append({"kind": "matcher_init_failed", "error": str(exc)})
        result["error"] = message
        for path in selected:
            kind = "fail" if path.parent.name == "fails" else "shot"
            item = {"file": rel_path(root, path), "kind": kind, "status": "unknown",
                    "top_candidates": [], "threshold_candidates": [], "error": message}
            result["failures" if kind == "fail" else "shots"].append(item)
            result["unknown"] += 1
        return result

    for path in selected:
        kind = "fail" if path.parent.name == "fails" else "shot"
        try:
            item = replay_one(matcher, path, root, kind, template_names,
                              DEFAULT_THRESHOLD, errors)
        except Exception as exc:  # 最后一道单文件隔离。
            item = {"file": rel_path(root, path), "kind": kind, "status": "unknown",
                    "top_candidates": [], "threshold_candidates": [], "error": str(exc)}
            errors.append({"kind": "bad_screenshot_replay", "file": item["file"],
                           "error": str(exc)})
        result["failures" if kind == "fail" else "shots"].append(item)
        if item["status"] == "confirmed":
            result["confirmed"] += 1
        else:
            result["unknown"] += 1
        if item.get("error"):
            result["errors"] += 1
    return result


# ---------------------------------------------------------------------------
# 主流程 / CLI
# ---------------------------------------------------------------------------
def build_inventory(
    root: Path,
    templates: dict[str, dict[str, Any]],
    recipes: list[dict[str, Any]],
    unresolved: list[dict[str, Any]],
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    referenced = sum(1 for entry in templates.values() if entry["references"])
    reference_count = sum(len(entry["references"]) for entry in templates.values())
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "coordinate_space": "模板 JSON 的 ref_w/ref_h；click_offset=at-(x+image_w/2,y+image_h/2)",
        "template_count": len(templates),
        "referenced_template_count": referenced,
        "reference_count": reference_count,
        "templates": templates,
        "recipes": recipes,
        "unresolved_references": unresolved,
        "step_issues": issues,
    }


def analyze(root: Path, no_images: bool = False, limit_shots: int = 0) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    templates = scan_templates(root, errors)
    recipes, unresolved, issues, bundles = analyze_recipes(root, templates, errors)
    draft_results = write_drafts(root, bundles, errors)
    logs = parse_logs(root, errors)
    images = replay_screenshots(root, templates, not no_images, limit_shots, errors)

    protected = [item for item in draft_results if item["status"] == "protected"]
    report = {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "offline": True,
        "game_session_created": False,
        "summary": {
            "templates": len(templates),
            "recipes": len(recipes),
            "recipes_ok": sum(1 for item in recipes if item.get("ok")),
            "events": sum(item.get("event_count", 0) for item in recipes),
            "unresolved_references": len(unresolved),
            "draft_written": sum(item["status"] == "written" for item in draft_results),
            "draft_unchanged": sum(item["status"] == "unchanged" for item in draft_results),
            "drafts_protected": len(protected),
            "draft_errors": sum(item["status"] == "error" for item in draft_results),
            "log_files": logs["files"],
            "log_success_hits": logs["success_hits"],
            "log_clicks": logs["clicks"],
            "log_timeouts": logs["timeouts"],
            "log_retaps": logs["retaps"],
            "log_retap_suppressed": logs["retap_suppressed"],
            "screenshots_confirmed": images["confirmed"],
            "screenshots_unknown": images["unknown"],
            "analysis_errors": len(errors),
        },
        "logs": logs,
        "screenshots": images,
        "drafts": draft_results,
        "protected_existing_rules": protected,
        "errors": errors,
    }

    inventory = build_inventory(root, templates, recipes, unresolved, issues)
    write_json_atomic(root / "tasks" / "recipes" / "_states" / "inventory.json", inventory)
    write_json_atomic(root / "logs" / "state-learning-report.json", report)
    return {"inventory": inventory, "report": report,
            "inventory_path": root / "tasks" / "recipes" / "_states" / "inventory.json",
            "report_path": root / "logs" / "state-learning-report.json"}


def nonnegative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是整数") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("必须 >= 0")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="离线学习模板/YAML/日志/失败截图，不连接游戏")
    parser.add_argument("--root", type=Path, default=default_root,
                        help=f"项目根目录（默认：{default_root}）")
    parser.add_argument("--no-images", action="store_true",
                        help="跳过 logs/fails 与 logs/shots 的截图匹配回放")
    parser.add_argument("--limit-shots", type=nonnegative_int, default=0,
                        help="最多回放多少张截图（fails 优先，0=不限制）")
    args = parser.parse_args(argv)
    root = args.root.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"--root 不是目录：{root}")

    try:
        result = analyze(root, no_images=args.no_images, limit_shots=args.limit_shots)
    except OSError as exc:
        print(f"离线分析失败（输出写入或读取权限问题）：{exc}", file=sys.stderr)
        return 1

    summary = result["report"]["summary"]
    print(
        "离线学习完成："
        f"模板 {summary['templates']}，YAML {summary['recipes_ok']}/{summary['recipes']}，"
        f"事件 {summary['events']}，日志命中 {summary['log_success_hits']}，"
        f"超时 {summary['log_timeouts']}，重点 {summary['log_retaps']}，"
        f"截图确认 {summary['screenshots_confirmed']} / "
        f"未知 {summary['screenshots_unknown']}。"
    )
    print(f"inventory: {result['inventory_path']}")
    print(f"report:    {result['report_path']}")
    print(
        f"草案：新写 {summary['draft_written']}，未变 {summary['draft_unchanged']}，"
        f"保护既有规则 {summary['drafts_protected']}，错误 {summary['draft_errors']}；"
        f"分析容错记录 {summary['analysis_errors']} 条。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
