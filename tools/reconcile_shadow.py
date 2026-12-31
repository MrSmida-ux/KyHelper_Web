"""影子日志离线对账（T24，只读）：把模板路径结果与只读协议证据逐项对齐。

用法：
    .venv-build\\Scripts\\python.exe tools\\reconcile_shadow.py
    .venv-build\\Scripts\\python.exe tools\\reconcile_shadow.py --logs-dir logs --out docs\\shadow-reconcile.md
    .venv-build\\Scripts\\python.exe tools\\reconcile_shadow.py --run logs\\run_20261226_192259.log

输出内容：
  - 每次运行、每个任务的模板结果；
  - 对应影子会话的收帧/解码失败/未映射下行类型；
  - 语义证据命中的证据动作（区分 verified / 未验证）；
  - 已知证据类型未在日志中出现、以及未映射下行类型的汇总。

全部离线读取 logs/ 与 docs/，不连浏览器、不发帧、不改任何游戏/用户数据。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.evidence import ACTION_MANIFEST  # noqa: E402
from core.protocol_state import extract_evidence  # noqa: E402
from core.protocol_stream import is_known_unparsed  # noqa: E402


def _current_unmapped(d: dict[str, Any] | None) -> dict[str, Any]:
    """历史日志里记录的未映射类型按当前 extract_evidence 重新判定。"""
    out: dict[str, Any] = {}
    for k, v in (d or {}).items():
        try:
            mapped = extract_evidence({"type": k, "value": {}}) is not None
        except Exception:  # noqa: BLE001
            mapped = False
        if not mapped:
            out[k] = v
    return out

_TASK_RE = re.compile(r"^\d\d:\d\d:\d\d\s+\[(\d+)/(\d+)\]\s+(.+?)\s*$")
_RESULT_RE = re.compile(r"^([✓◐–✗?])\s*(.+?)：(.+?)\s*$")
_SHADOW_RE = re.compile(r"语义日志\s+([^\s，]+shadow_\d{8}_\d{6}\.jsonl)")
_SUMMARY_RE = re.compile(
    r"收帧\s+(\d+)（下行\s+(\d+)/上行\s+(\d+)/解码失败\s+(\d+)）"
    r".*?语义\s+(\{.*?\})，未映射下行类型\s+(\{.*?\})\s*$"
)


@dataclass
class TaskBlock:
    index: int
    total: int
    name: str
    result: str = ""
    note: str = ""
    protocol_lines: list[str] = field(default_factory=list)


@dataclass
class RunBlock:
    path: Path
    start: str = ""
    tasks: list[TaskBlock] = field(default_factory=list)
    results: list[tuple[str, str, str]] = field(default_factory=list)
    shadow_files: list[str] = field(default_factory=list)
    summary: dict[str, Any] | None = None
    overall: str = ""


def _parse_log(path: Path) -> RunBlock:
    run = RunBlock(path=path)
    cur: TaskBlock | None = None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.rstrip()
        if not line:
            continue
        m = _TASK_RE.match(line)
        if m:
            cur = TaskBlock(int(m.group(1)), int(m.group(2)), m.group(3))
            run.tasks.append(cur)
            continue
        m = _SHADOW_RE.search(line)
        if m:
            run.shadow_files.append(m.group(1).replace("\\", "/").split("/")[-1])
            continue
        m = _SUMMARY_RE.search(line)
        if m:
            run.summary = {
                "frames": int(m.group(1)),
                "down": int(m.group(2)),
                "up": int(m.group(3)),
                "decode_errors": int(m.group(4)),
                "semantic": _loads_obj(m.group(5)),
                "unmapped": _loads_obj(m.group(6)),
            }
            continue
        if "协议回执" in line and cur is not None:
            cur.protocol_lines.append(line.split("协议回执", 1)[1].strip())
        m = _RESULT_RE.match(line.strip())
        if m:
            run.results.append((m.group(1), m.group(2).strip(), m.group(3).strip()))
        if line.strip().startswith(("合计：", "成功 ", "已手动停止")):
            run.overall = line.strip()
    # 结果统一出现在日志末尾的「执行统计」块；按任务名回填，避免同名/顺序变化错位。
    used: set[int] = set()
    for t in run.tasks:
        for i, (mark, name, note) in enumerate(run.results):
            if i in used:
                continue
            if name == t.name or name in t.name or t.name in name:
                t.result, t.note = mark, note
                used.add(i)
                break
    return run


def _loads_obj(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return {}


def _load_shadow(path: Path) -> dict[str, Any]:
    kinds: Counter[str] = Counter()
    types: Counter[str] = Counter()
    actions: list[str] = []
    raw_evidence: list[dict[str, Any]] = []
    if not path.exists():
        return {"exists": False, "kinds": kinds, "types": types, "actions": actions,
                "raw": raw_evidence}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        ev = row.get("evidence")
        if not isinstance(ev, dict):
            continue
        kind = str(ev.get("kind") or "")
        mtype = str(row.get("type") or "")
        kinds[kind] += 1
        types[mtype] += 1
        raw_evidence.append({"kind": kind, "type": mtype, "evidence": ev})
    # 类型 → 证据动作（与 match_response 的 responses 规则保持一致）
    matched: set[str] = set()
    for action, spec in ACTION_MANIFEST.items():
        if any(t in spec.get("responses", ()) for t in types):
            matched.add(action)
    actions = sorted(matched)
    return {"exists": True, "kinds": kinds, "types": types, "actions": actions,
            "raw": raw_evidence}


def _load_frames(path: Path) -> dict[str, Any]:
    types: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    known_unparsed: Counter[str] = Counter()
    summary: dict[str, Any] = {}
    if not path.exists():
        return {"exists": False, "types": types, "errors": errors,
                "known_unparsed": known_unparsed, "summary": summary}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(row.get("summary"), dict):
            summary = row["summary"]
            continue
        if not row.get("ok"):
            err = str(row.get("error") or "decode_error")
            if row.get("known_unparsed"):
                known_unparsed[err] += 1
            elif row.get("dir") == "up" and is_known_unparsed("up", err):
                known_unparsed[err] += 1
            else:
                errors[err] += 1
            continue
        if row.get("dir") == "down" and row.get("type"):
            types[str(row["type"])] += 1
    return {"exists": True, "types": types, "errors": errors,
            "known_unparsed": known_unparsed, "summary": summary}


def _fmt_counter(c: Counter[str], limit: int = 12) -> str:
    if not c:
        return "—"
    items = c.most_common(limit)
    text = "、".join(f"{k}×{v}" for k, v in items)
    if len(c) > limit:
        text += f" 等 {len(c)} 类"
    return text


def _fmt_json_obj(obj: Any, limit: int = 12) -> str:
    if not isinstance(obj, dict) or not obj:
        return "—"
    return "、".join(f"{k}×{v}" for k, v in list(obj.items())[:limit])


def build_report(logs_dir: Path, runs: list[Path], since: str = "") -> tuple[str, dict[str, Any]]:
    run_blocks = [_parse_log(p) for p in runs]
    if since:
        run_blocks = [r for r in run_blocks if r.path.name >= f"run_{since}"]
    total_frames: Counter[str] = Counter()
    total_unmapped: Counter[str] = Counter()
    total_errors: Counter[str] = Counter()
    total_known_unparsed: Counter[str] = Counter()
    action_hits: Counter[str] = Counter()
    action_runs: dict[str, list[str]] = defaultdict(list)
    all_shadow_actions: Counter[str] = Counter()
    seen_shadow: set[str] = set()

    lines: list[str] = []
    lines.append("# 影子日志对账报告（T24）")
    lines.append("")
    lines.append(f"- 生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"- 扫描运行日志：{len(run_blocks)} 份（{logs_dir}）")
    lines.append("- 口径：模板结果取自 `logs/run_*.log`；协议证据取自该轮 `[protocol-shadow]` 指向的 "
                 "`logs/protocol-shadow/shadow_*.jsonl` 与 `frames_*.jsonl`；全部只读离线解析。")
    lines.append("")

    for rb in run_blocks:
        lines.append(f"## {rb.path.name}")
        lines.append("")
        if rb.tasks:
            lines.append("| # | 任务 | 模板结果 | 备注 |")
            lines.append("|---|---|---|---|")
            for t in rb.tasks:
                mark = t.result or ("" if not t.note else "?")
                lines.append(f"| {t.index}/{t.total} | {t.name} | {mark or '—'} | {t.note or '—'} |")
            lines.append("")
        else:
            lines.append("- 本轮没有任务执行记录。")
            lines.append("")
        if rb.overall:
            lines.append(f"- 汇总：`{rb.overall}`")
        if rb.summary:
            s = rb.summary
            lines.append(f"- 收帧：{s['frames']}（下行 {s['down']}/上行 {s['up']}/解码失败 {s['decode_errors']}）；"
                         f"未映射下行：{_fmt_json_obj(_current_unmapped(s.get('unmapped')))}")
        for fname in rb.shadow_files:
            stamp = fname[len("shadow_"):-len(".jsonl")]
            spath = logs_dir / "protocol-shadow" / fname
            fpath = logs_dir / "protocol-shadow" / f"frames_{stamp}.jsonl"
            info = _load_shadow(spath)
            finfo = _load_frames(fpath)
            if fname in seen_shadow:
                lines.append(f"- 影子 `{fname}`（本轮重复引用，已在首次出现时统计）")
                continue
            seen_shadow.add(fname)
            lines.append(f"- 影子 `{fname}`：存在={info['exists']}；证据类型 {_fmt_counter(info['types'])}；"
                         f"语义 {_fmt_counter(info['kinds'])}；命中动作 {', '.join(info['actions']) or '—'}")
            if finfo["exists"]:
                lines.append(f"  - 帧摘要：下行类型 {_fmt_counter(finfo['types'])}；"
                             f"解码失败 {_fmt_counter(finfo['errors'])}"
                             + (f"；known-unparsed 上行壳 {_fmt_counter(finfo['known_unparsed'])}"
                                if finfo["known_unparsed"] else "")
                             + (f"；{_fmt_json_obj(_current_unmapped(finfo['summary'].get('unmapped_down_types')))}"
                                if finfo["summary"] else ""))
            for a in info["actions"]:
                all_shadow_actions[a] += 1
                action_runs[a].append(rb.path.name)
            for k, v in info["types"].items():
                total_frames[k] += v
            for k, v in _current_unmapped(finfo["summary"].get("unmapped_down_types")).items():
                total_unmapped[k] += int(v)
            for k, v in finfo["errors"].items():
                total_errors[k] += int(v)
            for k, v in finfo["known_unparsed"].items():
                total_known_unparsed[k] += int(v)
        for t in rb.tasks:
            for pl in t.protocol_lines:
                lines.append(f"- 任务「{t.name}」运行中协议回执：{pl}")
        lines.append("")

    # ---- 汇总 ----
    lines.append("## 汇总")
    lines.append("")
    lines.append(f"- 影子语义类型累计：{_fmt_counter(total_frames)}")
    lines.append(f"- 未映射下行类型累计：{_fmt_json_obj(total_unmapped)}")
    lines.append(f"- 解码失败累计：{_fmt_counter(total_errors)}")
    if total_known_unparsed:
        lines.append(f"- known-unparsed 上行壳累计：{_fmt_counter(total_known_unparsed)}")
    lines.append("")
    lines.append("### 证据动作覆盖（来自影子日志）")
    lines.append("")
    lines.append("| 动作 | 标签 | verified | 命中日志数 | 日志 |")
    lines.append("|---|---|---|---|---|")
    for action in sorted(ACTION_MANIFEST):
        spec = ACTION_MANIFEST[action]
        n = all_shadow_actions.get(action, 0)
        runs_txt = "、".join(sorted(set(action_runs.get(action, []))))[:180]
        lines.append(f"| {action} | {spec.get('label', '')} | "
                     f"{'✅' if spec.get('verified') else '—'} | {n} | {runs_txt or '—'} |")
    lines.append("")
    no_hit = [a for a in sorted(ACTION_MANIFEST) if not all_shadow_actions.get(a)]
    lines.append(f"- 尚无影子日志命中的动作（{len(no_hit)}）：{', '.join(no_hit) or '—'}")
    lines.append("")
    lines.append("### 未映射下行类型清单")
    lines.append("")
    if total_unmapped:
        lines.append("| 类型 | 次数 |")
        lines.append("|---|---|")
        for k, v in total_unmapped.most_common():
            lines.append(f"| {k} | {v} |")
    else:
        lines.append("（无）")
    lines.append("")

    summary = {
        "runs": len(run_blocks),
        "shadow_files": len(seen_shadow),
        "actions_hit": dict(all_shadow_actions),
        "actions_missing": no_hit,
        "unmapped": dict(total_unmapped),
        "decode_errors": dict(total_errors),
        "known_unparsed": dict(total_known_unparsed),
    }
    return "\n".join(lines) + "\n", summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="影子日志离线对账（只读）")
    ap.add_argument("--logs-dir", default=str(ROOT / "logs"))
    ap.add_argument("--out", default="")
    ap.add_argument("--since", default="", help="只统计 >= 该日期前缀的 run 日志，如 20261226")
    ap.add_argument("--run", action="append", default=[], help="只统计指定 run 日志（可多次）")
    ap.add_argument("--json", action="store_true", help="只输出汇总 JSON 到 stdout")
    args = ap.parse_args(argv)

    logs_dir = Path(args.logs_dir)
    if args.run:
        runs = [Path(x) for x in args.run]
    else:
        runs = sorted(logs_dir.glob("run_*.log"))
    runs = [p for p in runs if p.exists()]
    report, summary = build_report(logs_dir, runs, since=args.since)
    out = Path(args.out) if args.out else ROOT / f"docs/shadow-reconcile-{datetime.now():%Y%m%d}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"已写入 {out}")
        print(f"运行 {summary['runs']} 份 · 影子 {summary['shadow_files']} 份 · "
              f"动作命中 {len(summary['actions_hit'])}/{len(ACTION_MANIFEST)} · "
              f"未映射 {len(summary['unmapped'])} 类 · 解码失败 {sum(summary['decode_errors'].values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())