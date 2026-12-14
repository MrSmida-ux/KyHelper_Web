"""当前 UI 观察、页面规则与决策结果。

设计上不追求“每张截图都认识”，而是要求：
- 同一帧内的所有锚点共用灰度图和匹配缓存；
- 高优先级模态/战斗状态先于任务页面；
- 证据不足返回 unknown，不猜页面；
- 页面规则可来自 YAML，也可由内置任务注册专用 detector。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Iterable

from .device import Device, NotFound
from .vision import Match


@dataclass(frozen=True)
class Anchor:
    template: str
    threshold: float | None = None
    region: tuple[int, int, int, int] | None = None

    @classmethod
    def parse(cls, value: Any) -> "Anchor":
        if isinstance(value, Anchor):
            return value
        if isinstance(value, str):
            return cls(value)
        if not isinstance(value, dict) or not value.get("template"):
            raise ValueError(f"无效页面锚点：{value!r}")
        region = value.get("region")
        if region is not None:
            region = tuple(int(v) for v in region)
            if len(region) != 4:
                raise ValueError(f"region 必须是 Matcher 的 [x,y,w,h]：{region}")
        return cls(str(value["template"]), value.get("threshold"), region)


@dataclass
class Observation:
    """绑定一个画面帧的只读观察上下文。"""

    dev: Device
    seq: int
    matches: dict[tuple, Match | None] = field(default_factory=dict)

    @classmethod
    def grab(cls, dev: Device, refresh: bool = False) -> "Observation":
        # screen() 负责动作后等新帧；同帧解码本身已缓存。
        dev.screen(refresh)
        return cls(dev=dev, seq=int(getattr(dev.cap, "seq", -1)))

    def find(self, anchor: str | Anchor) -> Match | None:
        a = Anchor.parse(anchor)
        key = (a.template, a.threshold, a.region)
        if key in self.matches:
            return self.matches[key]
        # Device.find 还有跨 Observation 的同帧缓存；这里保存本页判定证据。
        m = self.dev.find(a.template, a.threshold, a.region)
        self.matches[key] = m
        return m

    def first(self, anchors: Iterable[str | Anchor]) -> tuple[Anchor, Match] | None:
        for anchor in anchors:
            a = Anchor.parse(anchor)
            m = self.find(a)
            if m is not None:
                return a, m
        return None

    def exists(self, anchor: str | Anchor) -> bool:
        return self.find(anchor) is not None


@dataclass
class PageSpec:
    id: str
    any: list[Anchor] = field(default_factory=list)
    all: list[Anchor] = field(default_factory=list)
    none: list[Anchor] = field(default_factory=list)
    priority: int = 100
    # 连续确认由 StateMachine/等待循环处理；单帧检测结果不直接执行高风险动作。
    confirm_frames: int = 1
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "PageSpec":
        def anchors(key: str) -> list[Anchor]:
            raw = data.get(key) or []
            if isinstance(raw, (str, dict)):
                raw = [raw]
            return [Anchor.parse(v) for v in raw]

        pid = str(data.get("id") or data.get("page") or "")
        if not pid:
            raise ValueError(f"页面规则缺少 id：{data!r}")
        return cls(
            id=pid,
            any=anchors("any"), all=anchors("all"), none=anchors("none"),
            priority=int(data.get("priority", 100)),
            confirm_frames=max(1, int(data.get("confirm_frames", 1))),
            meta={k: v for k, v in data.items()
                  if k not in ("id", "page", "any", "all", "none",
                               "priority", "confirm_frames")},
        )


@dataclass
class PageMatch:
    page: PageSpec
    score: float
    anchor: str
    match: Match | None = None
    evidence: list[Match] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.page.id


class PageDetector:
    def __init__(self, pages: Iterable[PageSpec] | None = None) -> None:
        self.pages = list(pages or [])

    def add(self, page: PageSpec) -> None:
        self.pages.append(page)
        self.pages.sort(key=lambda p: p.priority)

    def detect(self, obs: Observation, candidates: Iterable[str] | None = None) -> PageMatch:
        wanted = set(candidates) if candidates is not None else None
        for page in self.pages:
            if wanted is not None and page.id not in wanted:
                continue
            if not self._none_ok(page, obs):
                continue
            evidence: list[Match] = []
            best = 0.0
            anchor = ""
            ok = True
            if page.all:
                for a in page.all:
                    m = obs.find(a)
                    if m is None:
                        ok = False
                        break
                    evidence.append(m)
                    best = max(best, m.score)
                    anchor = a.template
            if not ok:
                continue
            if page.any:
                hit = obs.first(page.any)
                if hit is None:
                    continue
                a, m = hit
                evidence.append(m)
                best = max(best, m.score)
                anchor = a.template
            if not page.all and not page.any:
                continue
            return PageMatch(page, best, anchor,
                             next((m for m in reversed(evidence) if m), None), evidence)
        return PageMatch(PageSpec("unknown"), 0.0, "")

    @staticmethod
    def _none_ok(page: PageSpec, obs: Observation) -> bool:
        # none 常用于“标题存在时排除另一个皮肤”，全部扫描成本较高，仅对
        # 配置了 none 的页面执行。
        return all(obs.find(a) is None for a in page.none)


def global_pages() -> list[PageSpec]:
    """跨任务模态/战斗状态。只定义识别，不决定具体点击。

    数值越小越优先。这里的模板缺失时对应页面自然不会命中。
    """
    def p(pid, priority, anchors, **kw):
        parsed = []
        for item in anchors:
            if isinstance(item, str):
                if pid == "home" and item == "btn_tokuten":
                    item = {"template": item, "threshold": 0.80}
                elif pid == "gift_popup" and item == "title_gift":
                    item = {"template": item, "threshold": 0.96}
                elif pid == "battle_end" and item == "battle_end_title":
                    item = {"template": item, "threshold": 0.88}
            parsed.append(Anchor.parse(item))
        return PageSpec(pid, any=parsed, priority=priority, **kw)

    return [
        p("ap_refill", 10, ["title_ap_refill"], confirm_frames=2),
        p("battle", 20, ["battle_hud", "battle_time_flag"], confirm_frames=1),
        p("summon_result", 30, ["title_summon_result", "btn_summon_close"]),
        p("gift_popup", 31, ["title_gift"], confirm_frames=2),
        p("reward_panel", 32, ["title_reward"]),
        p("battle_end", 33, ["battle_end_title"], confirm_frames=2),
        p("result", 34, ["result_title", "yice_result_title"]),
        p("announcement", 35, ["btn_announce_close"]),
        p("ad", 36, ["ad_ap_low", "ad_buy", "ad_countdown"]),
        p("home", 90, ["btn_tokuten", "home_flag", "icon_rescue"]),
    ]


def handle_global_overlay(dev: Device, detector: PageDetector | None = None,
                          *, wait: float = 0.0) -> str | None:
    """识别并处理已知的全局遮挡，返回处理动作名。

    只调用 flows 里经过实机验证的专用处理器；本函数不根据单个“确定”按钮
    猜测购买意图。战斗中只返回 ``battle``，绝不点击导航或挑战。
    """
    from . import flows

    detector = detector or PageDetector(global_pages())
    obs = Observation.grab(dev)
    hit = detector.detect(obs)
    pid = hit.id
    if pid == "unknown":
        return None
    if pid == "battle":
        return "battle"
    if pid == "ap_refill":
        return "ap_refill" if flows.cancel_ap_refill(dev) else None
    if pid == "gift_popup":
        return "gift_popup" if flows.close_gift_popup(dev, rounds=1, wait=wait) else None
    if pid == "summon_result":
        return "summon_result" if flows.close_summon_result(dev, rounds=1) else None
    if pid == "reward_panel":
        return "reward_panel" if flows.close_reward_page(dev, rounds=1) else None
    if pid == "battle_end":
        return "battle_end" if flows.close_battle_end_page(dev, rounds=1) else None
    if pid == "result":
        return "result" if flows.close_result_page(dev, rounds=1, settle_wait=0) else None
    if pid == "announcement":
        return "announcement" if flows.dismiss_announcements(dev, rounds=1) else None
    if pid == "ad":
        return "ad" if flows.dismiss_ads(dev, rounds=1) else None
    return None


def wait_for_page(dev: Device, detector: PageDetector, page_ids: list[str],
                  timeout: float = 10, interval: float = 0.25,
                  refresh: bool = True) -> PageMatch:
    """等待指定页面之一；unknown 不抛“找不到某张图”，由调用方决策。"""
    deadline = time.time() + max(0.0, timeout)
    while True:
        dev.check_cancel()
        obs = Observation.grab(dev, refresh=refresh)
        hit = detector.detect(obs, page_ids)
        if hit.id != "unknown":
            return hit
        if time.time() >= deadline:
            return hit
        time.sleep(min(interval, max(0.02, deadline - time.time())))
