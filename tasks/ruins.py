"""遗迹关卡：冒险 → 遗迹，五种遗迹 × 子项 × 难度多选，扫荡券优先。

实测要点（2026-11-16 用真机跑通后记录）：
- 冒险页点[遗迹 REMAINS]进遗迹选择页，上面五种遗迹卡片。
- 点遗迹卡片弹「任务一览」：结晶列六属性、碎片列六能力，其余只一项。
  弹窗里点条目中心就能进下一页。
- 进到难度页后，五行（初级/中级/上级/特级/超级）**必须点行右端的箭头**
  （基准 x≈2130），点行中间没反应 —— 这是踩过坑的地方。
- 详情页点[使用1个]弹确认框「是否使用 AP×10 与 扫荡券×1 进行扫荡？」，
  确定后进「礼物」结算页；扫荡券用不了（或没弹确认框）就退而点[挑战]。
- 扫荡和挑战都要 AP×10，所以「扫荡次数」当成全局上限，体力有限设小点。
"""
from __future__ import annotations

import time

from core.counts import CountSpec
from core.device import Device, NotFound, Skipped
from core.flows import (cancel_ap_refill, ensure_home, is_home, is_connecting,
                        wait_connecting)
from core.shadow import protocol_mark, protocol_reply, protocol_wait
from .sweep import close_sweep_result, set_count, use_point

REF_W = 2560
# 难度页每行右端的箭头 x（基准 2560 宽）。点这里才会进详情页。
DIFF_ARROW_X = 2130

# ---------------------------------------------------------------- 选项数据
# 每项: (值, 界面文字, 模板名)
RUINS = [
    ("crystal", "结晶遗迹", "card_relic_crystal"),
    ("shard", "碎片遗迹", "card_relic_shard"),
    ("potion", "秘药遗迹", "card_relic_potion"),
    ("gold", "雷格币遗迹", "card_relic_gold"),
    ("powder", "锤粉遗迹", "card_relic_powder"),
]
ATTRS = [
    ("dark", "魔", "attr_dark"),
    ("fire", "火", "attr_fire"),
    ("water", "水", "attr_water"),
    ("wind", "风", "attr_wind"),
    ("holy", "圣", "attr_holy"),
    ("mind", "想", "attr_mind"),
]
ABILS = [
    ("hp", "HP被动", "abil_hp"),
    ("patk", "物攻被动", "abil_patk"),
    ("pdef", "物防被动", "abil_pdef"),
    ("matk", "魔攻被动", "abil_matk"),
    ("mdef", "魔防被动", "abil_mdef"),
    ("sp", "SP被动", "abil_sp"),
]
DIFFS = [
    ("chu", "初级", "diff_chu"),
    ("zhong", "中级", "diff_zhong"),
    ("shang", "上级", "diff_shang"),
    ("te", "特级", "diff_te"),
    ("chao", "超级", "diff_chao"),
]

ALL_RUINS = [v for v, _, _ in RUINS]
ALL_ATTRS = [v for v, _, _ in ATTRS]
ALL_ABILS = [v for v, _, _ in ABILS]
ALL_DIFFS = [v for v, _, _ in DIFFS]

RUIN_TPL = {v: t for v, _, t in RUINS}
RUIN_LABEL = {v: l for v, l, _ in RUINS}
ATTR_TPL = {v: t for v, _, t in ATTRS}
ATTR_LABEL = {v: l for v, l, _ in ATTRS}
ABIL_TPL = {v: t for v, _, t in ABILS}
ABIL_LABEL = {v: l for v, l, _ in ABILS}
DIFF_TPL = {v: t for v, _, t in DIFFS}
DIFF_LABEL = {v: l for v, l, _ in DIFFS}


def _choice_option(key, label, hint, items):
    return {
        "key": key, "label": label, "hint": hint,
        "choices": [{"v": v, "label": l} for v, l, _ in items],
        "default": [v for v, _, _ in items],
    }


RUINS_OPTION = _choice_option("ruins", "遗迹", "全选 = 五种遗迹都打", RUINS)
ATTR_OPTION = _choice_option("attrs", "结晶属性", "只对结晶遗迹生效；全选 = 六种属性都打", ATTRS)
ABIL_OPTION = _choice_option("abils", "碎片能力", "只对碎片遗迹生效；全选 = 六种能力都打", ABILS)
DIFF_OPTION = _choice_option("diffs", "难度", "全选 = 初中上特超都打", DIFFS)
# 数值输入型选项（前端渲染成输入框，见 web/app.js 的 type==='number' 分支）
SWEEP_OPTION = {
    "key": "sweeps", "label": "次数/安全上限", "type": "number",
    "min": 1, "max": 99, "default": [5], "count_mode": True,
    "hint": "指定/最少=目标次数；最大=安全上限，AP/券不足或目标打完提前收工。每次消耗 AP×10，不自动购买",
}


# ---------------------------------------------------------------- 工具
def _picked(opts: dict, key: str, allowed: list[str]) -> list[str]:
    vals = opts.get(key)
    if not isinstance(vals, list) or not vals:
        return list(allowed)
    return [str(v) for v in vals if v in allowed]


def _count(opts: dict, key: str, default: int, lo: int = 1, hi: int = 99) -> int:
    vals = opts.get(key)
    try:
        n = int(vals[0]) if isinstance(vals, list) and vals else default
    except (ValueError, TypeError):
        n = default
    return max(lo, min(hi, n))


def _scale(dev: Device, x: int) -> int:
    """把基准 2560 宽的 x 换算到当前屏幕。"""
    return int(x * dev.screen().shape[1] / REF_W)


def _wait_exists(dev: Device, tpl: str, seconds: float) -> bool:
    """等某元素出现，超时返回 False（不抛异常）。"""
    deadline = time.time() + seconds
    while time.time() < deadline:
        dev.check_cancel()
        if dev.exists(tpl, 0.82):
            return True
        time.sleep(0.3)
    return False


# ---------------------------------------------------------------- 导航
def enter_relic_page(dev: Device) -> bool:
    """主页 → 冒险 → 遗迹选择页，逐步确认状态，点击被吞时从当前页重试。"""
    if not ensure_home(dev):
        return False
    for attempt in range(3):
        dev.check_cancel()
        dev.screen(True)
        if is_connecting(dev) and not wait_connecting(dev, timeout=90):
            raise NotFound("进入遗迹前 CONNECTING 超时，页面状态未知")
        if dev.exists("title_relic", 0.82) or dev.exists("card_relic_crystal", 0.82):
            return True
        entry = dev.find("btn_relic_entry", 0.85)
        if entry is None:
            # 必须和下面 _wait_exists(title_adventure) 用同一个阈值。
            # 以前这里写 0.88、_wait_exists 写 0.82：分数落在 0.82~0.88 时
            # on_adventure 判 False，走 else 分支，看到标题就 continue，
            # 三轮 1 秒内烧完 → "没能进入遗迹选择页"（12-16 08:33 那次）。
            on_adventure = (dev.matcher.has("title_adventure")
                            and dev.exists("title_adventure", 0.82))
            if is_home(dev) and not on_adventure:
                dev.log.info(f"  仍在主页，重新点[冒险]（第 {attempt + 1} 次）")
                if not dev.tap_img("tab_adventure", timeout=8, threshold=0.75,
                                   safety="safe", event="nav_adventure"):
                    raise NotFound("主页底部没找到[冒险]")
            elif on_adventure:
                if not _wait_exists(dev, "btn_relic_entry", 8):
                    raise NotFound("冒险页已确认但遗迹入口未出现，停止后续选卡")
            else:
                if not (_wait_exists(dev, "title_adventure", 5)
                        or _wait_exists(dev, "btn_relic_entry", 3)):
                    if is_connecting(dev):
                        continue
                    dev.dump("relic_adventure_unknown")
                    raise NotFound("已离开主页但无法确认冒险页，停止盲返回/盲点入口")
                # 标题出来了不等于入口已经渲染。这里以前直接 continue，
                # 下一轮入口还没出来就再 continue，三轮烧完直接判失败。
                # 等到入口出现（最多 8 秒），超时就留现场并明确报错。
                if not _wait_exists(dev, "btn_relic_entry", 8):
                    dev.dump("relic_entry_missing")
                    raise NotFound("冒险页已确认但遗迹入口未出现，停止后续选卡")
            continue

        dev.log.info(f"  找到遗迹入口 @({entry.cx},{entry.cy})，进入遗迹")
        dev.tap(entry.cx, entry.cy, safety="safe", event="nav_relic",
                target="btn_relic_entry")
        deadline = time.time() + 12
        while time.time() < deadline:
            dev.check_cancel()
            dev.screen(True)
            if is_connecting(dev) and not wait_connecting(dev, timeout=90):
                raise NotFound("进入遗迹时 CONNECTING 超时，页面状态未知")
            if dev.exists("title_relic", 0.82) or dev.exists("card_relic_crystal", 0.82):
                return True
            time.sleep(0.3)
        dev.log.warning("  点了遗迹入口但未确认遗迹页，下一轮先识别当前页")
    ok = dev.exists("title_relic", 0.82) or dev.exists("card_relic_crystal", 0.82)
    if not ok:
        # 这条失败路径原来没有任何现场，日志只有一行「没能进入遗迹选择页」，
        # 查了半天只能猜是哪个模板分数掉了。下次失败直接留帧。
        dev.dump("relic_enter_failed")
    return ok


def pick_subitems(dev: Device, tpls: dict[str, str], wanted: list[str], label: str):
    """在「任务一览」弹窗里，把勾选的子项（属性/能力）逐个点进去。

    生成器：每次 yield (值, 标签)，调用方在处理完一个子项回到弹窗后继续 next。
    """
    for v in wanted:
        tpl = tpls.get(v)
        if not tpl or not dev.matcher.has(tpl):
            continue
        # 弹窗列表可能要滚动：先找，找不到就上下滑再找
        m = dev.find(tpl)
        if m is None:
            for _ in range(3):
                dev.swipe(_scale(dev, 1280), _scale(dev, 850),
                          _scale(dev, 1280), _scale(dev, 400), 500)
                dev.wait_stable(timeout=1.5)
                m = dev.find(tpl)
                if m is not None:
                    break
            # 滑到底还找不到，滚回顶部再找一次
            if m is None:
                for _ in range(3):
                    dev.swipe(_scale(dev, 1280), _scale(dev, 400),
                              _scale(dev, 1280), _scale(dev, 900), 500)
                    dev.wait_stable(timeout=1.5)
                m = dev.find(tpl)
        if m is None:
            dev.log.warning(f"  弹窗里没找到 {label}[{tpls[v]}]，跳过这个子项")
            continue
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=4)
        yield v


def back_to_tasklist(dev: Device) -> bool:
    """从难度页/详情页退回「任务一览」弹窗。"""
    for _ in range(3):
        dev.back()
        dev.wait_stable(timeout=2.5)
        if dev.exists("title_tasklist", 0.82):
            return True
    return False


# ---------------------------------------------------------------- 难度页
def tap_difficulty(dev: Device, diff: str) -> bool:
    """在难度页点指定难度行的右端箭头。返回是否点中。"""
    tpl = DIFF_TPL[diff]
    m = dev.find(tpl)
    if m is None:
        dev.log.warning(f"  难度页没找到[{DIFF_LABEL[diff]}]")
        return False
    # 关键：必须点行右端箭头，点行中间没反应
    dev.tap(_scale(dev, DIFF_ARROW_X), m.cy, safety="safe",
            event="nav_ruins_difficulty", target=tpl)
    deadline = time.time() + 10
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        if is_connecting(dev) and not wait_connecting(dev, timeout=90):
            return False
        if dev.exists("btn_teams_relic", 0.82):
            return True
        time.sleep(0.3)
    return False


# ---------------------------------------------------------------- 详情页
# 扫荡数量调节条的实现放在 tasks/sweep.py（遗迹和主线共用一份）：
# 热区偏上、连点被吞、数字刷新滞后、**数量会被记住**这四个坑都在那里处理。
# 这里最关键的一条：不管这次扫几次，都要先把数量归 1 —— 否则上一次设的 2
# 会一直留着，每次点「使用2个」就是扫 2 次。
def sweep_batch(dev: Device, count: int, attempt_id: str = ""):
    """详情页一次性批量扫荡最多 count 次。
    返回实际次数(int，体力不足时小于 count) / "fallback"（券不可用）/ 抛 Skipped。
    """
    n = count
    actual = set_count(dev, count)
    if actual <= 0:
        dev.log.info("  数量调节不可用（体力大概只够 1 次），先按单次扫荡")
        n = 1
    else:
        n = actual
        if n < count:
            dev.log.info(f"  数量只调到 {n} 次（体力不够更多），就按 {n} 次扫")
        else:
            dev.log.info(f"  数量已调到 {n} 次")
    sweep_mark = protocol_mark()
    dev.tap(*use_point(dev))
    confirm_seen = (dev.exists("dlg_sweep_confirm", 0.82)
                    or _wait_exists(dev, "dlg_sweep_confirm", 3))
    if not confirm_seen:
        # AP 连一次都不够时会弹「AP回复」购买框 —— 取消，绝不买晶石
        if cancel_ap_refill(dev):
            dev.notify("体力不足，已取消晶石购买（未扣晶石），遗迹任务跳过")
            raise Skipped("体力不足，已取消购买 AP")
        return "fallback"
    if not dev.tap_img("btn_sweep_ok", timeout=4,
                       attempt_id=attempt_id, safety="consume", event="ruins_sweep"):
        # 与主线相同：确认框已经出现，就不能改走挑战或再次使用。
        dev.count_unknown(name="total")
        shot = dev.dump("ruins_sweep_confirm_unclicked") if dev.save_on_fail else ""
        raise NotFound("遗迹扫荡确认框已出现但未能点击确认，结果未知；"
                       "禁止改走挑战或重复消耗，已停止"
                       + (f"（现场：{shot}）" if shot else ""))
    rec, res = protocol_wait(sweep_mark, "story_sweep", timeout=0.8)
    ptimes = int((res.get("readback") or {}).get("times") or 0) if rec is not None else 0
    if rec is not None:
        if ptimes > 0:
            if ptimes != n:
                dev.log.warning(f"  协议回执 M2C_SkipStageBattle times={ptimes}，"
                                f"与界面设定 {n} 次不一致，以协议为准")
            else:
                dev.log.info(f"  协议回执 M2C_SkipStageBattle times={ptimes}，确认扫荡成功")
            n = ptimes
        else:
            dev.log.info(f"  协议回执 {rec.get('type')} 已收到（times=0/无字段）")
    else:
        dev.log.info("  未收到 M2C_SkipStageBattle 协议回执，按模板确认结果")

    try:
        state = close_sweep_result(
            dev, timeout=20, attempt_id=f"{attempt_id}:result",
            event="ruins_sweep_result_ok", detail_anchor="btn_back_relic")
    except NotFound:
        # 协议已确认扫荡成功时，不再把界面慢判成未知后回退挑战（避免重复消耗）。
        if ptimes > 0:
            dev.log.warning("  结算画面未确认，但协议已确认扫荡成功，按成功计次不再重试")
            return n
        dev.count_unknown(name="total")
        raise
    if state != "confirmed":
        if ptimes > 0:
            dev.log.warning("  结算奖励页未确认，但协议已确认扫荡成功，按成功计次不再重试")
            return n
        dev.count_unknown(name="total")
        return 0
    return n


def challenge_once(dev: Device, attempt_id: str = "") -> None:
    """扫荡券用不了时走挑战：详情页[挑战] → 编队页[挑战] → 战斗 → 结算 → 领奖。

    两级挑战按钮：详情页点一次进编队页，编队页右下角红色[挑战]再点一次才开打。
    AP 不足时游戏会弹「AP回复」购买框 —— 只点取消、绝不买晶石，然后跳过任务。
    """
    mark = protocol_mark()
    if not dev.tap_img("btn_challenge_relic", timeout=6,
                       attempt_id=f"{attempt_id}:detail" if attempt_id else "",
                       safety="consume", event="ruins_challenge_detail"):
        raise NotFound("详情页没找到[挑战]")
    # 等「编队页」或「AP 回复购买框」二选一，别白等
    arrived = None
    deadline = time.time() + 10
    while time.time() < deadline:
        dev.check_cancel()
        if dev.exists("btn_battle_start", 0.85):
            arrived = "team"
            break
        if dev.exists("title_ap_refill", 0.88):
            arrived = "ap"
            break
        time.sleep(0.6)
    if arrived == "ap":
        cancel_ap_refill(dev)
        dev.notify("体力不足（AP 不够 10），已取消晶石购买，遗迹任务跳过")
        raise Skipped("体力不足，已取消购买 AP")
    if arrived == "team":
        dev.log.info("  编队页，点[挑战]开打")
        time.sleep(0.5)
        dev.tap_img("btn_battle_start", timeout=5,
                    attempt_id=f"{attempt_id}:party" if attempt_id else "",
                    safety="consume", event="ruins_challenge_party")
        dev.wait_stable(timeout=4)
        rec, res = protocol_wait(mark, "story_battle_start", timeout=2.0)
        if rec is not None:
            pname = (res.get("evidence") or {}).get("result_name") or "?"
            if res.get("success") is False:
                cancel_ap_refill(dev)
                if pname == "ApError":
                    dev.notify("体力不足（AP 不够 10），已取消晶石购买，遗迹任务跳过")
                raise Skipped(f"协议回执 M2C_CreateStageBattle={pname}，挑战未开始")
            if res.get("success") is True:
                dev.log.info("  协议回执 M2C_CreateStageBattle=Success，确认已开战")
        else:
            dev.log.info("  未收到 M2C_CreateStageBattle 协议回执，按模板等待结算页")
    else:
        dev.log.warning("  没进编队页（可能体力不足或直接开打）")
    # 3 波战斗通常 1~2 分钟才出结算页，给足 180 秒（只等 9 秒会误判成失败）
    # 判据用 btn_next_step（Win 结算页右下「下一步」，1.000）；title_result 是另一种结算页样式
    got = False
    verify_logged = False
    deadline = time.time() + 180
    while time.time() < deadline:
        dev.check_cancel()
        if not verify_logged:
            rec, res = protocol_reply(mark, "story_battle_verify")
            if rec is not None:
                verify_logged = True
                ev = res.get("evidence") or {}
                dev.log.info("  协议回执 M2C_VerifyStageBattle result=%s 胜利=%s"
                             % (ev.get("result_name"), ev.get("player_win")))
        if dev.exists("btn_next_step", 0.90) or dev.exists("title_result", 0.82):
            got = True
            break
        time.sleep(2)
    if not got:
        shot = dev.dump("ruins_challenge_no_result") if dev.save_on_fail else ""
        dev.count_unknown(name="total")
        dev.notify("挑战后没看到结算页，结果未确认，停止后续消耗"
                   + (f"（现场：{shot}）" if shot else ""))
        raise NotFound("挑战后没看到结算页，结果未知，已停止后续消耗")
    # Win 结算页 →「下一步」→ 战利品页（获得道具）
    if dev.tap_img("btn_next_step", timeout=8):
        dev.wait_stable(timeout=3)
    # 战利品页底部有 [HOME]，一步回主页，比 SKIP→下一战场 省事
    if dev.tap_img("btn_loot_home", timeout=6):
        dev.log.info("  战利品页点[HOME]回主页")
        dev.wait_stable(timeout=4)
        return
    # 没有 HOME 的结算页样式：退回旧领奖流程
    if dev.tap_img("btn_next_step", timeout=8):
        dev.wait("title_reward", timeout=20)
        if dev.tap_img("btn_release", timeout=8):
            dev.wait_stable(timeout=3)
        if dev.tap_img("btn_close_reward", timeout=10):
            dev.wait_stable(timeout=4)
        else:
            dev.back()
    else:
        dev.back()


def run_detail(dev: Device, times: int, counter: dict, objective: str = "total") -> None:
    """在详情页扫荡最多 times 次：一次把数量调到目标值、确认一次，比分多遍快得多。
    券用不了退回逐次挑战；数量调不上去（体力只够 1 次）按单次扫，扫完收工。

    少扫了会再补一次（最多两轮）：这个网页版的「+」偶尔会连续吞点击，
    停一会儿重来往往就好了。RESET 会把旧数量清掉，所以重来不会叠加。
    """
    want = min(times, counter["limit"] - counter["done"])
    if want <= 0:
        return
    dev.check_cancel()
    dev.log.info(f"  批量扫荡 {want} 次（一次确认）")
    for attempt in range(2):
        dev.count_attempt(name=objective)
        r = sweep_batch(dev, want,
                        attempt_id=dev.attempt_id(f"ruins_sweep:{objective}", attempt))
        if r == "fallback":
            dev.log.info("  扫荡券不可用，改用挑战")
            for i in range(want):
                if counter["done"] >= counter["limit"]:
                    break
                dev.check_cancel()
                dev.count_attempt(name=objective)
                challenge_once(dev, dev.attempt_id(f"ruins_fight:{objective}", i))
                counter["done"] += 1
                dev.count_done(name=objective)
                dev.count_done(name="total")
                dev.log.info(f"  已完成 {counter['done']}/{counter['limit']} 次（全局）")
                if not dev.exists("btn_teams_relic", 0.82):
                    break
            return
        counter["done"] += r
        dev.count_done(r, objective)
        dev.count_done(r, "total")
        dev.count_quantity(r, known=True, name=objective)
        dev.log.info(f"  已完成 {counter['done']}/{counter['limit']} 次（全局）")
        if r >= want:
            return
        want = min(want - r, counter["limit"] - counter["done"])
        if want <= 0:
            return
        dev.log.info(f"  比要求少扫了，再补 {want} 次")
    counter["exhausted"] = True
    dev.log.info("  数量调不上去了（多半体力只够这么多），遗迹先收工")


# ---------------------------------------------------------------- 主任务
def job_ruins(dev: Device, opts: dict) -> None:
    ruins = _picked(opts, "ruins", ALL_RUINS)
    attrs = _picked(opts, "attrs", ALL_ATTRS)
    abils = _picked(opts, "abils", ALL_ABILS)
    diffs = _picked(opts, "diffs", ALL_DIFFS)
    spec = CountSpec.from_options(opts, keys=("sweeps",), default=5,
                                  objective="total", cap=99)
    limit = spec.target
    counter = {"done": 0, "limit": limit}
    dev.plan_count(spec, "total")

    dev.log.info(f"  遗迹：{'/'.join(RUIN_LABEL[r] for r in ruins)} · "
                 f"难度：{'/'.join(DIFF_LABEL[d] for d in diffs)} · {spec.describe()}")

    if not enter_relic_page(dev):
        raise NotFound("没能进入遗迹选择页")

    for r in ruins:
        if counter["done"] >= limit or counter.get("exhausted"):
            break
        dev.check_cancel()
        tpl = RUIN_TPL[r]
        if not dev.matcher.has(tpl):
            dev.log.warning(f"  缺模板 {tpl}，跳过 {RUIN_LABEL[r]}")
            continue
        if not dev.tap_img(tpl, timeout=6):
            dev.log.warning(f"  没找到遗迹[{RUIN_LABEL[r]}]，跳过")
            continue
        dev.wait_stable(timeout=3)
        if not dev.exists("title_tasklist", 0.82):
            dev.log.warning(f"  [{RUIN_LABEL[r]}] 没弹出任务一览，跳过")
            continue

        # 结晶/碎片有多个子项，逐个进；其余遗迹弹窗里就一个条目
        if r == "crystal":
            subs = list(pick_subitems(dev, ATTR_TPL, attrs, "属性"))
            sub_label = ATTR_LABEL
        elif r == "shard":
            subs = list(pick_subitems(dev, ABIL_TPL, abils, "能力"))
            sub_label = ABIL_LABEL
        else:
            # 单项：点弹窗里唯一的条目（用遗迹卡片模板在弹窗内找，或点固定位置）
            m = dev.find("title_tasklist")
            if m:
                dev.tap(m.cx + _scale(dev, 40), m.cy + _scale(dev, 130))
            else:
                dev.tap(_scale(dev, 1280), _scale(dev, 290))
            dev.wait_stable(timeout=3)
            subs = [r]
            sub_label = RUIN_LABEL

        for sub in subs:
            if counter["done"] >= limit or counter.get("exhausted"):
                break
            dev.check_cancel()
            dev.log.info(f"  目标：{RUIN_LABEL[r]}·{sub_label[sub]}")
            # 现在应在难度页
            for d in diffs:
                if counter["done"] >= limit or counter.get("exhausted"):
                    break
                dev.check_cancel()
                if not dev.exists("btn_teams_relic", 0.82) and not dev.exists("diff_chu", 0.82):
                    dev.log.warning("  不在难度页了，跳过剩余难度")
                    break
                objective = f"{RUIN_LABEL[r]}·{sub_label[sub]}·{DIFF_LABEL[d]}"
                if dev.current_result is not None:
                    dev.current_result.set_plan(None, objective)
                dev.log.info(f"    难度：{DIFF_LABEL[d]}")
                if tap_difficulty(dev, d):
                    run_detail(dev, limit - counter["done"], counter, objective)
                    # 从详情页退回难度页
                    dev.back()
                    dev.wait_stable(timeout=2.5)
            # 回到任务一览，处理下一个子项
            if not back_to_tasklist(dev):
                break
        # 回到遗迹选择页，处理下一个遗迹
        dev.back()
        dev.wait_stable(timeout=2.5)

    if counter.get("exhausted"):
        dev.count_stop("AP/扫荡券不足或数量无法继续增加，提前收工", "total")
    elif counter["done"] >= limit:
        dev.count_stop(f"达到计划/安全上限 {limit} 次", "total")
    ensure_home(dev)
    dev.log.info(f"  遗迹任务结束，共执行 {counter['done']} 次")


# ---------------------------------------------------------------- 模板清单
RUINS_NEEDS = [
    "tab_adventure", "btn_relic_entry", "title_relic", "title_tasklist",
    "btn_tasklist_close", "btn_teams_relic", "btn_sweep_once",
    "btn_sweep_reset", "btn_sweep_plus",
    "dlg_sweep_confirm", "btn_sweep_ok", "title_gift_relic", "btn_gift_ok_relic",
    "btn_challenge_relic", "btn_battle_start", "tab_home",
    # 全局广告弹窗（AP/BP不足促销）——core.flows.dismiss_ads 用
    "btn_ad_close", "ad_buy", "ad_ap_low",
    "title_ap_refill", "btn_ap_refill_cancel", "btn_loot_home", "battle_hud",
    # 战斗兜底（挑战路径）
    "title_result", "btn_next_step", "title_reward", "btn_release", "btn_close_reward",
] + [t for _, _, t in RUINS] + [t for _, _, t in ATTRS] \
  + [t for _, _, t in ABILS] + [t for _, _, t in DIFFS]
