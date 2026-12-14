"""动作安全分类、一次性尝试账本与 JSONL 动作日志。

这里的“安全”只表示可以有限重试的导航/关闭动作，不表示可以乱点。挑战、
扫荡、召唤、领取、捐赠等模板必须保守归类；录制任务里无法确定语义的模板
按 unknown 处理，同样禁止自动重点。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path


SAFE_RETAP = {
    "tab_home", "tab_adventure", "tab_summon", "tab_paladin",
    "btn_back", "btn_back_relic", "btn_story_back", "btn_story_menu",
    "btn_announce_close", "btn_ad_close", "btn_login_close",
    "btn_mail_close", "btn_tasklist_close", "btn_close_detail",
    "btn_story_skip", "btn_story_skip_yes", "dlg_story_skip",
    "btn_claim_close", "btn_close_reward", "btn_result_close",
}

# 明确会消耗次数、体力、票券或产生领取/赠送结果的模板。未知的 rec_* 不在
# 这里猜测，由调用方通过 safety/consumable 显式标记。
CONSUME_TEMPLATES = {
    "btn_battle_start", "btn_challenge", "btn_challenge_relic",
    "btn_story_challenge", "maze_btn_challenge", "maze_btn_ok",
    "btn_sweep_ok", "btn_sweep_once", "btn_story_sweep_once",
    "btn_claim_all", "btn_mail_claim", "btn_mail_confirm",
    "btn_mail_reward_ok", "btn_gift_confirm", "btn_gift_ok_relic",
    "btn_market_gift_ok", "btn_dispatch_claim_all",
    "btn_dispatch_claim_all_trad", "btn_dispatch_go",
    "btn_join_bp", "btn_join_bp1", "btn_join_bp2",
    "btn_free_gift", "btn_gift_ok", "gift_btn_ok", "gift_btn_min",
    # btn_ap_confirm 也用于“AP 回复成功”提示，不能仅凭模板禁止；购买框由
    # title_ap_refill / ap_refill_buy 上下文显式拦截。
}

FORBIDDEN_TEMPLATES: set[str] = set()

FORBIDDEN_CONTEXT = {"ap_refill_buy", "buy_attempts_confirm", "purchase_confirm"}


def classify(template: str = "", explicit: str | bool | None = None,
             event: str = "") -> str:
    """返回 safe / consume / forbidden / unknown。

    explicit=True 兼容旧调用的 consumable=True。事件名只能补充明确语义，
    不用包含“ok/confirm”的模糊名字推断安全。
    """
    if explicit is True:
        return "consume"
    if explicit is False:
        return "safe"
    if explicit in ("safe", "consume", "forbidden", "unknown"):
        return str(explicit)
    if event in FORBIDDEN_CONTEXT:
        return "forbidden"
    name = str(template or "")
    if name in FORBIDDEN_TEMPLATES:
        return "forbidden"
    if name in CONSUME_TEMPLATES:
        return "consume"
    if name in SAFE_RETAP:
        return "safe"
    if event.startswith(("close_", "back_", "nav_")):
        return "safe"
    if event.startswith(("challenge_", "sweep_", "summon_", "claim_",
                         "donate_", "dispatch_", "pull_")):
        return "consume"
    return "unknown"


def can_retap(template: str = "", explicit: str | bool | None = None,
              event: str = "") -> bool:
    return classify(template, explicit, event) == "safe"


class AttemptLedger:
    """同一次消耗尝试最多派发一次输入。

    attempt_id 应由“任务 + 目标 + 轮次 + 事件”组成。不同轮次必须使用新 ID；
    因此不会妨碍合法的多场挑战或多次领奖。
    """

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def begin(self, attempt_id: str) -> bool:
        if not attempt_id:
            return True
        with self._lock:
            if attempt_id in self._seen:
                return False
            self._seen.add(attempt_id)
            if len(self._seen) > 5000:
                self._seen = set(list(self._seen)[-2500:])
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


class ActionJournal:
    """只记录操作事实，不记录 cookie、JWT 或账号信息。"""

    def __init__(self, root: str | Path | None = None) -> None:
        self.path = Path(root) / "logs" / "action-journal.jsonl" if root else None
        self._lock = threading.Lock()

    def write(self, **record) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            item = {"ts": round(time.time(), 3), **record}
            line = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
            with self._lock:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError:
            # 日志失败不能影响游戏动作。
            pass
