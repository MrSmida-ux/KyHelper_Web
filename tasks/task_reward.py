"""每日任务奖励领取 —— 协议回执驱动循环点「全部领取」，直到按钮灰显，再回主页。

为什么不用录制脚本：每天可领取的任务批次不固定（实测 1~6 批），旧录制脚本
把「全部领取 → 确认」写死了两轮（rec_04/rec_05 其实和 rec_02/rec_03 是同一处
按钮的另一种样式），领完第一批按钮就灰了，脚本还在傻等第二个「全部领取」，
6 秒超时 → 误判成失败。

2026-12-29 修复两个真问题：
1. 点击任务入口后页面还有 1 秒左右转场，旧代码 `wait_stable()` 会在转场开始
   前提前返回，立刻在旧主页画面上找不到「全部领取」，把「页面还没加载完」
   误当成「按钮灰显」→ 0 次点击却报完成。现在必须等到任务页的亮/灰按钮出现，
   等不到就失败，绝不按已领取处理。
2. 协议回执不只是事后日志：每批点击前记游标，点击后等 M2C_GetAllQuestReward；
   明确失败枚举立即停；无回执且无弹窗、按钮还亮 = 点击被吞，换新 attempt_id
   重试一次；协议关闭时保留原模板确认兜底。

灰显判定实测（2560x1440）：亮态模板匹配 0.96~1.00，灰显只有 0.79~0.82，
阈值 0.90 能干净分开；灰显搜索限制在任务页右下按钮区域，主页不会误命中。
大后期常会出现第 2 批（完成数奖励，例如晶石），所以领完一批必须重新扫描按钮，
直到确实灰显为止。
"""
from __future__ import annotations

import time

from core.device import Device, NotFound
from core.flows import GIFT_OKS, ensure_home, gift_popup_up
from core.shadow import protocol_mark, protocol_wait

# 进任务页：底部导航的「任务」入口（第一张录制模板就是它）
TASK_ENTRY = "rec_任务奖励领取_01"
# 「全部领取」按钮的两种样式（不同页签底色不同：米色 / 深色），都是同一个按钮位置
CLAIM_BTNS = ("rec_任务奖励领取_02", "rec_任务奖励领取_04")
# 领取确认弹窗的「确认」按钮两种样式
CONFIRM_BTNS = ("rec_任务奖励领取_03", "rec_任务奖励领取_05")
# 亮态/灰显的分界：亮 0.96~1.00，灰显 0.79~0.82
CLAIM_TH = 0.90
# 灰显也在右下按钮区识别（任务页 2560x1440 实测按钮中心约 2274,1136）
GREY_TH = 0.70
TASK_BTN_REGION = (1750, 900, 2560, 1320)
TASK_PAGE_TIMEOUT = 10.0
# 保险丝：真要一天领几十批也不该，超过就停，避免按钮识别抽风时死循环
MAX_BATCHES = 12

NEEDS = [TASK_ENTRY, *CLAIM_BTNS, *CONFIRM_BTNS, "title_gift", *GIFT_OKS]


def _claim_point(dev: Device, screen=None):
    """找一个亮态「全部领取」，返回 (cx, cy, score)；全灰显返回 None。"""
    scr = screen if screen is not None else dev.screen(True)
    best = None
    for name in CLAIM_BTNS:
        if not dev.matcher.has(name):
            continue
        m = dev.matcher.find(scr, name, CLAIM_TH)
        if m is not None and (best is None or m.score > best[2]):
            best = (int(m.cx), int(m.cy), float(m.score))
    return best


def _grey_claim_button(dev: Device, screen=None):
    """任务页「全部领取」灰显识别（区域限定右下按钮区），灰显/亮态都返回匹配。"""
    scr = screen if screen is not None else dev.screen(True)
    x1, y1, x2, y2 = TASK_BTN_REGION
    box = (x1, y1, max(1, x2 - x1), max(1, y2 - y1))
    best = None
    for name in CLAIM_BTNS:
        if not dev.matcher.has(name):
            continue
        m = dev.matcher.find(scr, name, GREY_TH, region=box)
        if m is not None and m.score < CLAIM_TH and (best is None or m.score > best[2]):
            best = (int(m.cx), int(m.cy), float(m.score))
    return best


def _page_state(dev: Device):
    """返回 ('bright'|'grey'|None, (x, y, score) | None)。"""
    scr = dev.screen(True)
    pt = _claim_point(dev, screen=scr)
    if pt is not None:
        return "bright", pt
    grey = _grey_claim_button(dev, screen=scr)
    if grey is not None:
        return "grey", grey
    return None, None


def _wait_task_page(dev: Device, timeout: float = TASK_PAGE_TIMEOUT):
    """等任务页真正加载出「全部领取」按钮（亮或灰），超时抛错不按已完成处理。"""
    deadline = time.time() + max(0.5, float(timeout))
    while True:
        dev.check_cancel()
        kind, pt = _page_state(dev)
        if kind is not None:
            return kind, pt
        if time.time() >= deadline:
            raise NotFound("点任务入口后任务页没加载出来（识别不到「全部领取」亮/灰按钮），"
                           "不按已领取处理")
        time.sleep(0.35)


def _find_confirm(dev: Device):
    """扫一遍画面上的确认键：任务页自己的 03/05 + 礼物弹窗那几套。"""
    dev.screen(True)
    for name in CONFIRM_BTNS + GIFT_OKS:
        if not dev.matcher.has(name):
            continue
        m = dev.matcher.find(dev.screen(), name, 0.88)
        if m is not None:
            return name, int(m.cx), int(m.cy)
    return None


def _clear_confirm(dev: Device, wait: float = 4.0) -> bool:
    """点掉领取后的确认弹窗，直到画面上一个都不剩。返回这一批是否见到过确认框。

    关键是「等」：领奖要过服务器，弹窗往往比点击晚一两秒才渲染出来。
    旧实现扫一眼没有就直接返回（`if hit is None: return`），弹窗正好漏过去，
    之后按返回全被这个模态框吃掉 —— 2026-12-04 任务奖励领取就卡在这儿，
    连按 5 次返回回不了主页，屏幕停在「已领取下列物品」上。

    另外必须先确认画面确实是「礼物」模态框（title_gift）再找确认键，
    避免在任务页/主页把长得像的橙色按钮误当确认键点掉。
    """
    seen = False
    t0 = time.time()
    seen_at = None
    while True:
        dev.check_cancel()
        dev.screen(True)
        if gift_popup_up(dev, 0.0):
            hit = _find_confirm(dev)
            if hit is not None:
                name, x, y = hit
                dev.log.info(f"  确认领取 [{name}] @({x},{y})")
                dev.tap(x, y)
                seen = True
                seen_at = time.time()
                dev.wait_stable(timeout=2.0)
                continue
        if seen:
            limit = 1.2
            base = seen_at or t0
        else:
            limit = wait
            base = t0
        if time.time() - base >= limit:
            if gift_popup_up(dev, 0.0):
                dev.log.warning("  礼物弹窗还在，但没认出底部确认键；保留现场等待排查")
            return seen
        time.sleep(0.4)


def job_task_reward(dev: Device) -> None:
    if not ensure_home(dev):
        raise NotFound("回不到主页，可能卡在某个弹窗里")

    dev.log.info("  进入任务页")
    if not dev.tap_img(TASK_ENTRY, timeout=8):
        raise NotFound("主页没找到 [任务] 入口")

    # 关键：等任务页按钮真的出现（亮或灰），不能拿旧主页帧直接判「灰显」。
    kind, pt = _wait_task_page(dev, timeout=TASK_PAGE_TIMEOUT)
    if kind == "grey":
        dev.log.info("  任务页已加载，「全部领取」灰显，今天没有可领的任务奖励，跳过")
        if not ensure_home(dev):
            dev.log.warning("  领完没能回到主页，后面的任务会再试一次")
        return

    got = 0
    while got < MAX_BATCHES:
        dev.check_cancel()
        if kind != "bright" or pt is None:
            break
        x, y, score = pt
        claimed = False
        for attempt in (1, 2):
            dev.check_cancel()
            dev.log.info(f"  第 {got + 1} 批（第 {attempt} 次）：点「全部领取」@({x},{y}) "
                         f"相似度 {score:.3f}")
            dev.count_attempt(name="reward_batch")
            claim_mark = protocol_mark()
            proto_on = bool(claim_mark and claim_mark[0] is not None)
            dev.tap(x, y, attempt_id=dev.attempt_id(
                        "task_reward_claim", f"{got + 1}_{attempt}"),
                    safety="consume", event="task_reward_claim_all", target=TASK_ENTRY)

            rec = res = None
            if proto_on:
                rec, res = protocol_wait(claim_mark, "quest_claim_all", timeout=2.5)
            if rec is not None:
                ev = res.get("evidence") or {}
                rb = res.get("readback") or {}
                pname = ev.get("result_name") or "?"
                if res.get("success") is False:
                    dev.count_unknown(name="reward_batch")
                    raise NotFound(f"协议回执 M2C_GetAllQuestReward={pname}，"
                                   "奖励未领取，停止重复点击")
                if res.get("success") is True:
                    dev.log.info(
                        f"  协议回执 M2C_GetAllQuestReward=Success，"
                        f"任务 {rb.get('count', 0)} 条 / 金币 +{rb.get('money', 0)} / "
                        f"道具 +{rb.get('new_item_count', 0)}")
                else:
                    dev.log.info(f"  协议回执 M2C_GetAllQuestReward={pname}（无 Success 枚举）")

            # 协议成功或关闭协议时都等确认框；协议开启但完全没回执时少等一点，尽快判吞点击。
            confirmed = _clear_confirm(
                dev, wait=4.0 if (not proto_on or rec is not None) else 2.0)

            if rec is not None and res.get("success") is True:
                claimed = True
                break
            if rec is not None and res.get("success") is not False and confirmed:
                claimed = True
                break
            if rec is None and confirmed:
                dev.log.warning("  未收到 M2C_GetAllQuestReward 协议回执，按确认弹窗兜底")
                claimed = True
                break

            # 既没有成功回执、也没见到确认弹窗：看按钮状态，区分「被吞」与「已灰」。
            dev.wait_stable(timeout=1.5)
            kind2, pt2 = _page_state(dev)
            if kind2 == "grey":
                dev.log.warning("  无成功回执/确认弹窗，但「全部领取」已灰显；按页面状态记为已受理")
                claimed = True
                break
            if kind2 == "bright" and attempt == 1:
                pt = pt2
                x, y, score = pt
                dev.log.warning("  点击无协议回执、无确认弹窗且按钮仍亮 → 安全重试一次")
                continue
            dev.count_unknown(name="reward_batch")
            raise NotFound("点击「全部领取」后无协议回执且按钮仍亮，领取未生效")

        if not claimed:
            dev.count_unknown(name="reward_batch")
            raise NotFound("点击「全部领取」后未能确认领取成功")
        dev.count_done(name="reward_batch")
        got += 1

        # 一批领完重新扫描：亮 → 下一批（如完成数奖励）；灰 → 真正领干净。
        kind, pt = _page_state(dev)
        if kind is None:
            dev.wait_stable(timeout=2.0)
            kind, pt = _page_state(dev)
        if kind is None:
            raise NotFound("领取后找不到任务页「全部领取」按钮，无法确认是否还有下一批")
        if kind == "grey":
            dev.log.info("  「全部领取」已灰显，任务奖励领取完毕")

    if got == 0:
        # 只有任务页已加载且明确识别为灰显才会走到这里（亮按钮至少会尝试一批）。
        dev.log.info("  「全部领取」是灰的，今天没有可领的任务奖励，跳过")
    else:
        dev.log.info(f"  共领取 {got} 批任务奖励")

    # 领完回主页。回不去不算这个任务的失败（后面任务会自己 ensure_home），
    # 但记一笔，方便排查是不是卡在哪个确认框里。
    if not ensure_home(dev):
        dev.log.warning("  领完没能回到主页，后面的任务会再试一次")