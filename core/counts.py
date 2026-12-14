"""统一的次数计划、实际完成与部分完成统计。

旧任务里的 ``times / rounds / sweeps`` 只表示一个整数。没有显式模式时继续按
``fixed`` 解释，避免把用户原来的“1 次”悄悄变成“最大可用”。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


MODE_ALIASES = {
    "fixed": "fixed", "specified": "fixed", "exact": "fixed", "指定": "fixed",
    "指定次数": "fixed", "固定": "fixed",
    "max": "max", "maximum": "max", "all": "max", "最大": "max",
    "最大次数": "max", "最多": "max", "最大可用": "max",
    "min": "min", "minimum": "min", "least": "min", "最少": "min",
    "最小": "min", "最少次数": "min", "至少": "min",
}


def as_int(value: Any, default: int = 1, lo: int = 1, hi: int = 999) -> int:
    try:
        if isinstance(value, list):
            value = value[0] if value else default
        n = int(value)
    except (TypeError, ValueError):
        n = default
    return max(lo, min(hi, n))


def parse_mode(value: Any, default: str = "fixed") -> str:
    if value is None:
        return default
    # 面板选项统一是 {"times_mode": ["fixed"]}；不能把整个列表转成
    # "['fixed']" 后因查不到别名而回退 default_mode=max。
    if isinstance(value, (list, tuple)):
        if not value:
            return default
        value = value[0]
    return MODE_ALIASES.get(str(value).strip().lower(),
                            MODE_ALIASES.get(str(value).strip(), default))


@dataclass
class CountSpec:
    """一个目标的次数计划。

    max 的 value 是安全上限，不是从游戏读取的“最大剩余次数”。达到上限时
    报告“已到安全上限”，不能声称游戏实际只有这么多。
    """

    mode: str = "fixed"
    value: int = 1
    cap: int = 20
    objective: str = "default"

    @property
    def target(self) -> int:
        return self.cap if self.mode == "max" else self.value

    @property
    def target_is_limit(self) -> bool:
        return self.mode == "max"

    def should_continue(self, completed: int, available: bool = True) -> bool:
        return available and completed < self.target

    def describe(self) -> str:
        if self.mode == "max":
            return f"最大可用（安全上限 {self.cap}）"
        if self.mode == "min":
            return f"最少 {self.value} 次"
        return f"指定 {self.value} 次"

    @classmethod
    def from_options(cls, opts: dict | None, keys=("times", "rounds", "sweeps", "count"),
                     default: int = 1, objective: str = "default",
                     default_mode: str = "fixed", cap: int = 20) -> "CountSpec":
        opts = opts or {}
        value: Any = None
        for key in keys:
            if key in opts and opts[key] not in (None, "", []):
                value = opts[key]
                break
        n = as_int(value, default)
        preferred = [f"{key}_mode" for key in keys] + ["count_mode", "times_mode"]
        raw_mode = next((opts[k] for k in preferred if opts.get(k) not in (None, "")), None)
        mode = parse_mode(raw_mode, default_mode)
        cap_n = as_int(opts.get("max_cap", cap), cap, lo=1, hi=999)
        # max 模式下，若界面把目标值放在同一个数值字段里，它就是安全上限。
        if mode == "max" and value is not None:
            cap_n = as_int(value, cap_n)
        return cls(mode=mode, value=n, cap=cap_n, objective=objective)


@dataclass
class ObjectiveResult:
    planned: int | None = None
    completed: int = 0
    attempted: int = 0
    unknown: int = 0
    quantity_known: bool = True
    quantity: int | None = None
    reason: str = ""
    target_is_limit: bool = False

    @property
    def remaining(self) -> int | None:
        if self.planned is None:
            return None
        return max(0, self.planned - self.completed)

    def as_dict(self) -> dict:
        return {
            "planned": self.planned,
            "completed": self.completed,
            "attempted": self.attempted,
            "unknown": self.unknown,
            "remaining": self.remaining,
            "quantity_known": self.quantity_known,
            "quantity": self.quantity,
            "reason": self.reason,
            "target_is_limit": self.target_is_limit,
        }


@dataclass
class TaskResult:
    job_key: str = ""
    job_name: str = ""
    status: str = "pending"       # pending/running/ok/partial/skip/fail/unknown
    message: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    objectives: dict[str, ObjectiveResult] = field(default_factory=dict)

    def objective(self, name: str = "default") -> ObjectiveResult:
        return self.objectives.setdefault(name, ObjectiveResult())

    def set_plan(self, planned: int | None, name: str = "default",
                 target_is_limit: bool = False) -> ObjectiveResult:
        obj = self.objective(name)
        obj.planned = planned
        obj.target_is_limit = target_is_limit
        return obj

    def apply_spec(self, spec: CountSpec, planned: int | None = None) -> ObjectiveResult:
        return self.set_plan(spec.target if planned is None else planned,
                             spec.objective, spec.target_is_limit)

    def add_completed(self, n: int = 1, name: str = "default") -> ObjectiveResult:
        obj = self.objective(name)
        obj.completed = max(0, obj.completed + int(n))
        return obj

    def add_attempted(self, n: int = 1, name: str = "default") -> ObjectiveResult:
        obj = self.objective(name)
        obj.attempted = max(0, obj.attempted + int(n))
        return obj

    def mark_unknown(self, n: int = 1, name: str = "default") -> ObjectiveResult:
        obj = self.objective(name)
        obj.unknown = max(0, obj.unknown + int(n))
        return obj

    def stop(self, reason: str, name: str = "default") -> None:
        obj = self.objective(name)
        obj.reason = str(reason)

    def set_quantity(self, quantity: int | None, known: bool = True,
                     name: str = "default") -> None:
        obj = self.objective(name)
        obj.quantity = quantity
        obj.quantity_known = known and quantity is not None

    @property
    def completed(self) -> int:
        return sum(o.completed for o in self.objectives.values())

    @property
    def attempted(self) -> int:
        return sum(o.attempted for o in self.objectives.values())

    @property
    def unknown(self) -> int:
        return sum(o.unknown for o in self.objectives.values())

    @property
    def planned(self) -> int | None:
        if not self.objectives or any(o.planned is None for o in self.objectives.values()):
            return None
        return sum(int(o.planned or 0) for o in self.objectives.values())

    @property
    def partial(self) -> bool:
        # 0 次可做是“跳过”；max 的计划数是安全上限，提前耗尽目标不算欠额。
        # 只有指定/最少次数已经完成了一部分但未达标，才叫部分完成。
        return any(not o.target_is_limit and o.completed > 0
                   and o.planned is not None and o.completed < o.planned
                   for o in self.objectives.values())

    def finalize(self, status: str, message: str = "") -> str:
        self.finished_at = time.time()
        self.message = message or self.message
        # 有“已验证完成”的次数且未达计划：按部分完成/跳过处理，而不是把后续
        # 任务拖进连续失败。结果未知的动作不能被这个规则掩盖。
        if status in ("ok", "skip", "fail") and self.partial and self.unknown == 0:
            status = "partial"
            if not self.message:
                self.message = "未达到计划次数，已安全收尾"
        if self.unknown:
            status = "unknown"
            if not self.message:
                self.message = "有动作结果无法确认，已停止后续消耗动作"
        self.status = status
        return status

    def duration(self) -> float:
        end = self.finished_at or time.time()
        return max(0.0, end - self.started_at)

    def count_text(self) -> str:
        if not self.objectives:
            return ""
        parts = []
        for name, obj in self.objectives.items():
            label = "" if name == "default" else f"{name}:"
            if obj.planned is None:
                text = f"{label}已完成 {obj.completed}"
            elif obj.target_is_limit:
                text = f"{label}已完成 {obj.completed}（安全上限 {obj.planned}）"
            else:
                text = f"{label}{obj.completed}/{obj.planned}"
            if obj.unknown:
                text += f"，结果未知 {obj.unknown}"
            if not obj.quantity_known:
                text += "，游戏内批量数量未读取"
            if obj.reason and obj.completed < (obj.planned or 0):
                text += f"；{obj.reason}"
            parts.append(text)
        return "；".join(parts)

    def as_dict(self) -> dict:
        return {
            "job_key": self.job_key,
            "job_name": self.job_name,
            "status": self.status,
            "message": self.message,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration": round(self.duration(), 3),
            "planned": self.planned,
            "completed": self.completed,
            "attempted": self.attempted,
            "unknown": self.unknown,
            "count_text": self.count_text(),
            "objectives": {k: v.as_dict() for k, v in self.objectives.items()},
        }


@dataclass
class RunSummary:
    results: list[TaskResult] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    stopped: bool = False
    aborted_reason: str = ""

    def add(self, result: TaskResult) -> None:
        self.results.append(result)

    def counts_by_status(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.status] = out.get(r.status, 0) + 1
        return out

    def duration(self) -> float:
        return max(0.0, time.time() - self.started_at)

    def as_dict(self) -> dict:
        return {
            "started_at": self.started_at,
            "duration": round(self.duration(), 3),
            "stopped": self.stopped,
            "aborted_reason": self.aborted_reason,
            "status_counts": self.counts_by_status(),
            "results": [r.as_dict() for r in self.results],
        }

    def text(self) -> str:
        lines = ["", "========== 执行统计 =========="]
        for r in self.results:
            mark = {"ok": "✓", "partial": "◐", "skip": "–", "fail": "✗",
                    "unknown": "?", "pending": "·"}.get(r.status, "·")
            detail = r.count_text() or r.message or r.status
            lines.append(f"{mark} {r.job_name}：{detail}")
            if r.message and r.message != detail and r.status != "ok":
                lines.append(f"   {r.message}")
        counts = self.counts_by_status()
        lines.append(
            "合计：" + " / ".join(f"{k} {v}" for k, v in counts.items())
            + f" · {self.duration():.0f}s"
        )
        if self.aborted_reason:
            lines.append(f"中止：{self.aborted_reason}")
        lines.append("==============================")
        return "\n".join(lines)
