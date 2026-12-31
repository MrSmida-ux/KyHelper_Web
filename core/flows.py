"""通用流程工具：回主页、关弹窗。

这些动作内置任务和录制任务都要用，单独放一层，避免 tasks/daily.py 和
core/recipe.py 互相 import。
"""
from __future__ import annotations

import time

from .device import Device


def home_template(dev: Device) -> str:
    return str(dev.cfg.get("game", {}).get("home_template", "") or "")


# 主页备胎锚点。主锚点「特典」按钮是会被挂红点角标的 —— 一旦有未读公告/
# 活动，按钮右上角多个「!」，相似度就从 1.0 掉到 0.82，按 0.85 判就认不出来了。
# 这两个是主页右侧功能区的图标和右上角的「1/1」横幅角标，平时不会被角标盖住。
HOME_FALLBACKS = ("home_flag", "icon_rescue")


def is_home(dev: Device) -> bool:
    tpl = home_template(dev)
    if tpl and dev.matcher.has(tpl) and dev.exists(tpl, 0.80):
        return True
    for name in HOME_FALLBACKS:
        if dev.matcher.has(name) and dev.exists(name, 0.85):
            return True
    return False


def is_connecting(dev: Device) -> bool:
    """游戏右下角的 CONNECTING：请求/转场未完成，此时不能当作按钮消失。"""
    return bool(dev.matcher.has("connecting")
                and dev.exists("connecting", 0.88))


def wait_connecting(dev: Device, timeout: float = 90.0) -> bool:
    """若出现 CONNECTING，只等待它消失；超时返回 False，绝不继续导航/消耗。"""
    if not is_connecting(dev):
        return True
    dev.log.info("  游戏正在 CONNECTING，等待响应/渲染完成…")
    deadline = time.time() + max(0.0, timeout)
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        if not is_connecting(dev):
            return True
        time.sleep(0.35)
    dev.log.warning("  CONNECTING 持续超时，保持当前页面，不再发送导航动作")
    return False


def _known_overlay(dev: Device) -> str:
    """只在看到明确标题/特征时返回遮挡类型，不用通用“确定”按钮猜页面。"""
    checks = (
        ("ap_refill", "title_ap_refill", 0.88),
        ("gift", GIFT_TITLE, GIFT_TITLE_TH),
        ("result", "result_title", 0.88),
        ("result", "yice_result_title", 0.88),
        # 「挑战结果」模态（救援战/部分战斗结算）：2026-12-26 07:23:46 实拍
        # logs\fails\072346_home_fail.png 上 title_result=0.995，其它页面 ≤0.50；
        # 之前不在浮层表里 → ensure_home 只按返回键点不掉它 → 救援战直接失败。
        ("result", "title_result", 0.88),
        ("battle_end", BATTLE_END_TITLE, BATTLE_END_THRESHOLD),
        ("reward", "title_reward", 0.88),
        ("summon_result", "title_summon_result", 0.88),
        ("announcement", "btn_announce_close", 0.90),
    )
    for pid, name, threshold in checks:
        if dev.matcher.has(name) and dev.exists(name, threshold):
            return pid
    return ""


def _wait_after_nav(dev: Device, timeout: float) -> str:
    """导航后等确定结果：主页 / 已知遮挡 / 连接中结束。

    主页一出现立即返回，避免固定 wait_stable 白等；看到已知弹窗也立刻交回
    ensure_home 处理。CONNECTING 期间不超时退出，直到总上限耗尽。
    """
    deadline = time.time() + max(0.0, timeout)
    announced = False
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        if is_connecting(dev):
            if not announced:
                dev.log.info("  CONNECTING 中，继续等待页面就绪")
                announced = True
            if not wait_connecting(dev, timeout=90):
                return "connecting_timeout"
            # 连接恢复后给新页面一个短渲染窗口，不沿用已耗尽的导航超时。
            deadline = max(deadline, time.time() + 2.0)
            continue
        overlay = _known_overlay(dev)
        if overlay:
            return overlay
        if is_home(dev):
            return "home"
        time.sleep(0.25)
    return "timeout"


def cancel_ap_refill(dev: Device) -> bool:
    """体力不足时游戏会弹「AP回复」框：是否花 晶石×100 换 AP×100。

    **绝不购买**——只点[取消]，任何情况下都不碰右边红色的[确定]。
    双重保险：先认「AP回复」标题确认是这个弹窗，再要求取消按钮落在左半屏
    （即使模板误匹配到右侧[确定]，cx 也会 >= 0.55 屏宽而被挡下）；找不到取消就按返回键。
    返回 True 表示确实处理了这个购买框。
    """
    title = "title_ap_refill"
    if not dev.matcher.has(title) or not dev.exists(title, 0.88):
        return False
    dev.log.warning("  体力不足，弹出[AP回复]购买框 → 点[取消]，不花晶石")
    screen = dev.screen(True)
    w = screen.shape[1]
    hit = None
    if dev.matcher.has("btn_ap_refill_cancel"):
        hit = dev.matcher.find(screen, "btn_ap_refill_cancel", threshold=0.85)
    if hit is not None and hit.cx < w * 0.55:
        dev.tap(hit.cx, hit.cy)
    else:
        dev.log.warning("  没定位到[取消]，只按返回键（不点确定）")
        dev.back()
    dev.wait_stable(timeout=2)
    return True


# 召唤结果页右下角[关闭]的位置（基准 2560×1440）。抽卡流程万一没走完，这个弹窗
# 会盖住整个画面，之后点哪都没反应、每个任务都在同一处撞死 —— 用户遇到的
# 「免费召唤完不点关闭，接着一个接一个报错」就是这么来的。所以放进公共流程里兜底。
SUMMON_CLOSE_ZONE = (1880, 1160, 660, 280)


def close_summon_result(dev: Device, rounds: int = 2) -> bool:
    """屏幕上如果有「召唤结果」弹窗，点右下角[关闭]把它关掉。

    返回 True 表示确实关掉了一个。没有这个模板的模板包会自动跳过。
    只认 [关闭] 这个按钮本身（不认「再召唤」），绝不重复抽卡。
    """
    if not dev.matcher.has("btn_summon_close"):
        return False
    closed = False
    for _ in range(max(1, rounds)):
        dev.screen(True)
        m = dev.matcher.find(dev.screen(), "btn_summon_close",
                             threshold=0.92, region=SUMMON_CLOSE_ZONE)
        if m is None:
            m = dev.find("btn_summon_close", 0.92)
        if m is None:
            break
        dev.log.info(f"  关掉召唤结果页 @({m.cx},{m.cy})")
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=2.5)
        closed = True
    return closed


def dismiss_announcements(dev: Device, rounds: int = 4) -> int:
    """关掉「游戏公告 / 活动一览」这类维护弹窗（底部橙色圆「关闭」）。

    公告只在有更新时弹，而且常常**比主页晚几秒才渲染**。如果回主页时不先关它，
    它会盖住主页锚点 → 判「不在主页」→ 一直按返回键也关不掉 → 第一个任务就失败，
    等失败截图拍下来时公告反而已经出来了（11-21 登录奖励领取就是这么挂的）。

    只认 btn_announce_close：实测公告页 0.996、纯主页测不到（<0.5），不会误点主页。
    """
    if not dev.matcher.has("btn_announce_close"):
        return 0
    n = 0
    for _ in range(max(1, rounds)):
        dev.screen(True)
        m = dev.find("btn_announce_close", 0.90)
        if m is None:
            break
        dev.log.info(f"  关掉游戏公告弹窗 @({m.cx},{m.cy})")
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=2)
        n += 1
    return n


# 战斗画面左上角的指示器模板。不同活动长得不一样：
#   - battle_hud       = 橙色「WAVE」菱形（主线/疾走讨伐战这类）
#   - battle_time_flag = 橙色「TIME」菱形（异策战SR 这类限时战斗）
# 只认一个会漏：11-21 异界战SR 就是 TIME 样式，旧代码只认 WAVE，
# 战斗没等到就去点下一步的「关闭」，6 秒超时后连按返回也回不了主页。
# 两个模板在结算页/主页都 ≤0.42，不会误认，任一命中即算在战斗中。
BATTLE_HUDS = ("battle_hud", "battle_time_flag")
BATTLE_HUD_THRESHOLD = 0.88

# 技能特写 / 必杀演出时整屏被特效盖住，HUD 明明还在，相似度却掉到 0.6x
# （12-03 03:44 无限讨伐战那张就是 0.683）。这时按「HUD 不见了」判战斗结束，
# 就会在战斗中途去点下一步、去按返回 —— 后面整条链全崩。
# 兜底：只看左上角 HUD 那一小块、放低阈值再确认一次。实测非战斗页在同一块
# 区域最高 0.388，战斗页最低 0.683，中间空得很，0.60 不会误判。
BATTLE_HUD_SOFT = 0.60
BATTLE_HUD_ZONE = (0, 0, 700, 220)

# 战斗结束后要连续这么久看不到 HUD 才算真打完（躲开技能演出的短暂遮挡）
BATTLE_QUIET_HOLD = 6.0


# 战斗结算「Result」页的识别信号 + 关闭按钮。这三类活动（异策战、异界战SR、
# 疾走讨伐战等）打完都停在同一个 Result 页上，[关闭] 按钮位置/皮肤每期可能变，
# 但「Result」大字和「关闭」二字稳定 —— 和异策战任务里用的是同一套模板。
# 结算页会把返回键吃掉：不点[关闭]，连按返回也回不到主页 → 后续任务连锁失败。
# 只有“标题”能证明当前是结算页。关闭按钮是通用橙/米色样式，曾在派遣加速
# 确认框的取消按钮上达到 0.879；把它当页面证据会导致盲点和重复点击。
RESULT_TITLE_SIGNALS = ("result_title", "yice_result_title", "title_result")
RESULT_SIGNALS = RESULT_TITLE_SIGNALS
RESULT_CLOSE_THRESHOLD = 0.86

# 「无限讨伐战」这类活动的结算页是另一套皮肤：整屏「Battle End」大字 + 右下角
# 一个橙色[关闭]，既没有 Result 标题也没有「关闭」二字的小模板，而且同样吃返回键。
# 12-03 03:47 就卡在这儿：五轮返回全无效，后面迷宫、PASS 三个任务跟着废。
BATTLE_END_TITLE = "battle_end_title"
BATTLE_END_CLOSE = "battle_end_close"
BATTLE_END_THRESHOLD = 0.88


def _result_shown(dev: Device) -> bool:
    for tpl in RESULT_TITLE_SIGNALS:
        if dev.matcher.has(tpl) and dev.exists(tpl, 0.88):
            return True
    return False


def close_result_page(dev: Device, rounds: int = 4, settle_wait: float = 6.0) -> bool:
    """通用兜底：若停在战斗结算 Result 页，点[关闭]关掉它。

    录制任务打完一场战斗后如果停在结算页（下一步的「关闭」没点/没找到），
    ensure_home 按返回键无效，就会卡死。这里按「Result 标题 / 关闭按钮 /
    关闭二字」三信号判定，按找到的按钮位置点，不认就按对的模板位置点，
    绝不硬编码坐标（位置每期变）。返回是否确实关掉过。

    结算页可能在点击后晚几秒才渲染，首屏给 settle_wait 秒等待窗口。
    """
    present = [t for t in RESULT_SIGNALS if dev.matcher.has(t)]
    if not present:
        return False

    closed = False
    for page in range(max(1, rounds)):
        # 首屏等结算渲染（战斗→结算转场慢），后续页等得短一点。
        # 即使 settle_wait=0 也至少检查当前帧一次，否则“已看到标题”反而不处理。
        wait_this_round = settle_wait if page == 0 else 4.0
        deadline = time.time() + max(0.05, wait_this_round)
        shown = False
        while time.time() < deadline:
            dev.check_cancel()
            dev.screen(True)
            if _result_shown(dev):
                shown = True
                break
            # 已经回到干净页面（主页/列表），不用再等
            if is_home(dev):
                return closed
            time.sleep(0.5)
        if not shown:
            break

        # 找到关闭按钮就按它的位置点；哪个信号命中用哪个的位置
        m = None
        for tpl, th in (("yice_result_close", RESULT_CLOSE_THRESHOLD),
                        ("yice_close_word", 0.80),
                        (BATTLE_END_CLOSE, 0.85),
                        ("btn_close_reward", 0.95)):
            if dev.matcher.has(tpl):
                m = dev.find(tpl, th)
                if m is not None:
                    break
        if m is None:
            # 认出结算但没定位到关闭按钮，留现场别乱点
            dev.dump("result_no_close")
            dev.log.warning("  结算页没找到[关闭]按钮（现场在 logs/fails）")
            break
        dev.log.info(f"  关掉战斗结算 Result 页 @({m.cx},{m.cy})")
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=2.5)
        closed = True
    return closed


def close_battle_end_page(dev: Device, rounds: int = 3, settle_wait: float = 5.0,
                          title_th: float = BATTLE_END_THRESHOLD) -> bool:
    """通用兜底：若停在「Battle End」全屏结算页，点右下角[关闭]关掉它。

    和 close_result_page 是两套皮肤，别合并。「Battle End」页只认标题大字
    （实测本页 1.000，其余 66 张历史截图最高 0.33），按页面里的橙色[关闭]
    位置点；认不出按钮就留现场不乱点。返回是否确实关掉过。

    title_th：SKIP 出来的那层结算浮层是半透明的，同一行「Battle End」只有
    0.81（12-03 04:01 实测），用默认 0.88 认不出来 → 浮层盖住底下的准备页，
    返回/首页都点不动。ensure_home 兜底时传低一点的阈值。
    """
    if not dev.matcher.has(BATTLE_END_TITLE):
        return False
    closed = False
    for page in range(max(1, rounds)):
        wait_this_round = settle_wait if page == 0 else 4.0
        deadline = time.time() + max(0.05, wait_this_round)
        shown = False
        while time.time() < deadline:
            dev.check_cancel()
            dev.screen(True)
            if dev.exists(BATTLE_END_TITLE, title_th):
                shown = True
                break
            if is_home(dev):
                return closed
            time.sleep(0.5)
        if not shown:
            break

        m = dev.find(BATTLE_END_CLOSE, 0.86) or dev.find(BATTLE_END_CLOSE, 0.78)
        if m is None:
            dev.dump("battle_end_no_close")
            dev.log.warning("  认出了 Battle End 结算页但没找到[关闭]按钮（现场在 logs/fails）")
            break
        dev.log.info(f"  关掉 Battle End 结算页 @({m.cx},{m.cy})")
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=3)
        closed = True
    return closed


def close_reward_page(dev: Device, rounds: int = 3) -> bool:
    """通用兜底：若停在「报酬一览」领奖面板，点底部[关闭]关掉它。

    救援战打完走「挑战结果 → 下一步 → 报酬一览 → 解放 → 关闭」这套流程。
    如果最后那下[关闭]点偏（动画中/按钮边缘），面板会留在屏幕上 —— 它是模态
    面板，返回键关不掉、还盖住主页锚点 → ensure_home 一直按返回也回不去，
    一个任务卡死后全连锁。这里认 title_reward（实测只在报酬页 0.997，
    其它页 ≤0.43），按找到的 btn_close_reward 位置点，并回读确认真消失。
    """
    if not (dev.matcher.has("title_reward") and dev.matcher.has("btn_close_reward")):
        return False
    closed = False
    for _ in range(max(1, rounds)):
        dev.screen(True)
        if not dev.exists("title_reward", 0.88):
            break
        m = dev.find("btn_close_reward", 0.90) or dev.find("btn_close_reward", 0.80)
        if m is None:
            break
        dev.log.info(f"  关掉报酬一览面板 @({m.cx},{m.cy})")
        dev.tap(m.cx, m.cy)
        dev.wait_stable(timeout=2.5)
        closed = True
    return closed


# ---- 「礼物」模态弹窗 ------------------------------------------------------
# 领奖（PASS / 每日任务 / 邮件）和赠送礼物都会弹这个框：绿标题条 + 底部一颗[确认]。
# 它是模态的 —— 盖住主页锚点和底部导航，返回键关不掉，不点掉后面的任务全连锁失败
# （2026-12-04 就卡在这：领完任务奖励弹出「已领取下列物品」，脚本没认出来，
#   连着按了 5 次返回都回不了主页）。
GIFT_TITLE = "title_gift"        # 「礼物 / 已领取下列物品」的绿标题条（市场任务也在用同一张）
# 0.96：这张图在领奖弹窗上 0.996，「赠送礼物」弹窗只有 0.695、别的页面 ≤0.43。
# 故意不认「赠送礼物」—— 那颗按钮是送礼，不能当「领取」误点（送礼有 paladin.py 自己的流程）。
GIFT_TITLE_TH = 0.96
# 底部确认键有好几种皮肤，按可靠度排。实测在这张弹窗上都 ≥0.99。
# 刻意不收 0.84 的橙色款（gift_btn_ok）和米金款（gift_btn_ok2）—— 那是送礼/羁绊弹窗的，
# 标题都过不了上面那道门，收进来只会误点。
GIFT_OKS = ("btn_gift_confirm", "btn_mail_reward_ok", "btn_gift_ok_relic",
            "rec_任务奖励领取_03", "rec_任务奖励领取_05", "rec_领取pass奖励_02")
GIFT_OK_TH = 0.90


def gift_popup_up(dev: Device, wait: float = 0.0) -> bool:
    """画面上有没有「礼物」弹窗。wait>0 时最多等这么多秒（领奖弹窗会晚一两秒才渲染）。"""
    if not dev.matcher.has(GIFT_TITLE):
        return False
    end = time.time() + max(0.0, wait)
    while True:
        dev.check_cancel()
        dev.screen(True)
        if dev.find(GIFT_TITLE, GIFT_TITLE_TH) is not None:
            return True
        if time.time() >= end:
            return False
        time.sleep(0.4)


def close_gift_popup(dev: Device, rounds: int = 3, wait: float = 0.0) -> bool:
    """关掉「礼物」弹窗，直到它真的消失，返回是否点过。

    两件事要照顾：
    · 领奖类弹窗常在请求回来之后才渲染（实测晚 1~2 秒），第一次得等它出现，
      不能扫一眼没有就判「没弹」—— 那正是这次卡住的原因；
    · 赠送类有两层（选数量 → 「羁绊+1」），点完还要再看一眼。
    """
    if not dev.matcher.has(GIFT_TITLE):
        return False
    closed = False
    for i in range(max(1, rounds)):
        if not gift_popup_up(dev, wait if i == 0 else 1.0):
            break
        hit = None
        for name in GIFT_OKS:
            if not dev.matcher.has(name):
                continue
            m = dev.find(name, GIFT_OK_TH)
            if m is not None:
                hit = (name, int(m.cx), int(m.cy))
                break
        if hit is None:
            dev.log.warning("  有「礼物」弹窗，但没认出底部的确认键")
            break
        name, x, y = hit
        dev.log.info(f"  关掉礼物弹窗 [{name}] @({x},{y})")
        dev.tap(x, y)
        closed = True
        dev.wait_stable(timeout=2.5)
    return closed


def in_battle(dev: Device) -> bool:
    """是否还在战斗里（左上角 WAVE 或 TIME 指示器，两种活动样式都认）。

    实测：各自的战斗画面 1.000，结算页/详情页/主页 ≤0.42。
    必杀演出期间整屏被特效覆盖，会掉到 0.6x —— 这时再用左上角那一小块
    放宽阈值确认一次，免得把「正在放技能」当成「战斗结束」。
    """
    for tpl in BATTLE_HUDS:
        if dev.matcher.has(tpl) and dev.exists(tpl, BATTLE_HUD_THRESHOLD):
            return True
    for tpl in BATTLE_HUDS:
        if dev.matcher.has(tpl) and dev.find(tpl, BATTLE_HUD_SOFT, region=BATTLE_HUD_ZONE):
            return True
    return False


def battle_over(dev: Device, hold: float = BATTLE_QUIET_HOLD, timeout: float = 600.0,
                start_grace: float = 30.0) -> bool:
    """战斗是否真的结束了：先确认战斗**真的开始了**，再要求连续 hold 秒没 HUD。

    两个坑都要躲：
    1) 技能特写、转场闪白会让 HUD 消失一两秒 —— 所以要求连续 hold 秒都没有。
    2) 更阴的一个：点完「挑战」到 HUD 出来之间有十几秒加载转场，这期间屏幕
       本来就没有 HUD。12-03 03:44 无限讨伐战就是这么崩的：刚点完挑战就开始
       数「安静」，6 秒一到宣布「打完了」，于是在战斗里点关闭、按返回，任务
       卡在 Battle End 页，后面迷宫/PASS 全废。所以先给 start_grace 秒等 HUD
       出现，并且要连续两帧都认到才算「真的开打了」（躲开转场一闪而过的误命
       中）。HUD 一直不出现，说明压根没进战斗（或者瞬间结束），直接返回 True。
    """
    deadline = time.time() + max(1.0, timeout)
    start_deadline = time.time() + max(0.0, start_grace)
    seen = 0
    quiet_since = None
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        alive = in_battle(dev)
        if alive:
            seen = min(2, seen + 1)
            quiet_since = None
        elif seen < 2:
            # 还没确认战斗开始：转场/加载里等一等
            if time.time() >= start_deadline:
                return True
        elif quiet_since is None:
            quiet_since = time.time()
        elif time.time() - quiet_since >= hold:
            return True
        time.sleep(1.0 if alive else 0.8)
    return False


def wait_battle_end(dev: Device, timeout: float = 600.0) -> bool:
    """等战斗结束再干别的。

    战斗中按安卓返回键（key 4）会弹出游戏菜单 —— 连着按就会把菜单弹两次，
    既打断战斗也容易误触退出。所以战斗没打完就先别导航。

    战斗时长从几秒到三五分钟不等（限时战斗、高难度关更久），超时给 10 分钟，
    全程以 HUD 是否消失为准，绝不中途放弃去按返回键（那会卡在战斗里）。
    """
    return battle_over(dev, timeout=timeout)
    return not in_battle(dev)


def _settle(dev: Device, seconds: float, rounds: int = 2) -> None:
    """等画面稳定；如果一直在动（转场/加载条），再多给一轮时间。

    云游戏从战斗结算回主页、或者从竞技场退回列表，中间经常有十几秒的加载动画。
    以前 wait_stable 一返回 False 就当「这一步失败了」，结果一个任务失败后，
    后面每个任务都在同一条加载动画上撞死 —— 看着就是「接连报错」。
    """
    for _ in range(max(1, rounds)):
        dev.check_cancel()
        if dev.wait_stable(timeout=seconds):
            return


def ensure_home(dev: Device, tries: int = 5, grace: float = 10.0) -> bool:
    """确保回到主页。

    优先点底部「首页」—— 比按返回键安全，返回键在主页会弹「确认退出游戏」。
    主页锚点必须是「只在主页出现」的元素，底部导航栏不行（它在别的页面也画着）。

    grace：前面几轮都没成功时，最后再干等这么多秒轮询主页锚点。
    切场景/结算动画期间页面在动，点哪里都没用，只能等它自己出来。
    """
    tpl = home_template(dev)
    if not tpl:
        return True
    if not dev.matcher.has(tpl):
        dev.log.warning(f"  主页锚点模板 [{tpl}] 不存在，跳过主页检查")
        return True

    dev.screen(True)
    if not wait_connecting(dev):
        return False
    if is_home(dev):
        return True

    # 战斗中按返回会弹出游戏菜单（连按会弹两次），先等它打完
    if in_battle(dev):
        dev.log.info("  还在战斗中，等打完再回主页")
        wait_battle_end(dev)

    # AP 回复/派遣加速等消耗确认框必须先凭专用标题识别，只取消。
    cancel_ap_refill(dev)
    dismiss_ads(dev)
    close_summon_result(dev)
    dismiss_announcements(dev)
    # 只有确实看到结算标题才进入等待/关闭；不能因为模板文件存在，就在每个
    # 普通页面先等 3~6 秒。晚到的结算由 _wait_after_nav 继续观察。
    if _result_shown(dev):
        close_result_page(dev, settle_wait=0)
    if dev.exists(BATTLE_END_TITLE, 0.78):
        close_battle_end_page(dev, title_th=0.78, settle_wait=0)
    # 救援战「报酬一览」是模态面板，点偏[关闭]后会留着盖住主页 → 同样兜底关掉
    if dev.exists("title_reward", 0.88):
        close_reward_page(dev)
    # 领奖 / 送礼的「礼物」弹窗同理，而且它最常见（PASS、每日任务、邮件都弹它）
    if dev.exists(GIFT_TITLE, GIFT_TITLE_TH):
        close_gift_popup(dev, wait=0)

    tab = str(dev.cfg.get("game", {}).get("home_tab", "tab_home"))
    # 暗色底部首页有时不可点。同一页面上的首页点击若无效果，下一轮先返回，
    # 不要连续重试同一个位置；返回改变页面后，再允许尝试底部首页。
    back_first = False
    for i in range(max(1, tries)):
        dev.check_cancel()
        dev.screen(True)
        if is_home(dev):
            return True
        if is_connecting(dev) and not wait_connecting(dev):
            return False
        # 半路又进了战斗（录制任务触发的那种）→ 等打完再走，别在战斗里按返回
        if in_battle(dev):
            dev.log.info("  又在战斗中，等打完再回主页")
            wait_battle_end(dev)
            continue
        # 只处理当前帧确实看到的遮挡；晚到的弹窗由导航后的状态等待捕获。
        if close_summon_result(dev):
            continue
        if dismiss_announcements(dev):
            continue
        if _result_shown(dev) and close_result_page(dev, settle_wait=0):
            continue
        if dev.exists(BATTLE_END_TITLE, 0.78) and close_battle_end_page(
                dev, settle_wait=0, title_th=0.78):
            continue
        if dev.exists("title_reward", 0.88) and close_reward_page(dev):
            continue
        if dev.exists(GIFT_TITLE, GIFT_TITLE_TH) and close_gift_popup(dev, wait=0):
            continue
        # 底部导航存在时先试一次「首页」；暗色不可点时下一轮改走左上角返回。
        # 返回后 back_first 复位，因为新页面可能又有可用的底部首页。
        hit = (None if back_first else
               (dev.find(tab, 0.82) if dev.matcher.has(tab) else None))
        if hit is not None:
            dev.log.info(f"  点底部[首页]（第 {i + 1} 次）")
            dev.tap(hit.cx, hit.cy, safety="safe", event="nav_home", target=tab)
            state = _wait_after_nav(dev, timeout=6)
            if state == "home":
                return True
            if state == "connecting_timeout":
                return False
            if state == "timeout":
                dev.log.info("  底部首页未生效，下一轮先返回，不重复点同一位置")
            back_first = True
            continue
        dev.back()
        back_first = False
        state = _wait_after_nav(dev, timeout=6)
        if state == "home":
            return True
        if state == "connecting_timeout":
            return False
        # 返回后若已出现可处理的遮挡，下一轮会先关闭；否则可再试底部首页。

    # 最后一轮：页面可能还在加载（结算/转场），干等一会儿再判一次
    if grace > 0:
        dev.log.info(f"  还没回到主页，再等 {grace:.0f}s（可能在加载）")
        end = time.time() + grace
        while time.time() < end:
            dev.check_cancel()
            if is_home(dev):
                return True
            time.sleep(0.6)

    ok = is_home(dev)
    if not ok:
        # 留一张现场图：任务接连失败时，这张图能直接看出卡在哪个界面
        try:
            shot = dev.dump("home_fail")
            if shot:
                dev.log.warning(f"  回不到主页，现场截图：{shot}")
        except Exception:
            pass
    return ok


# 「特典」按钮右上角常挂一个红点/感叹号，一挂上相似度就从 1.0 掉到 0.82，
# 用默认阈值 0.85 会直接判「找不到」。点它的时候必须放宽。
TOKUTEN_THRESHOLD = 0.78


def enter_tokuten(dev: Device, timeout: float = 8) -> bool:
    """从主页进特典页（AP 领取、派遣都在这后面）。"""
    if not dev.tap_img("btn_tokuten", timeout=timeout, threshold=TOKUTEN_THRESHOLD):
        return False
    dev.wait_stable(timeout=8)
    return True


def dismiss_ads(dev: Device, rounds: int = 4) -> int:
    """关掉游戏里那些「AP不够吗？」「活动促销」之类的广告弹窗（右上角 X）。

    这类弹窗在任何任务、任何页面都可能突然弹出（尤其 AP 见底时点挑战/扫荡），
    不关掉的话会盖住所有按钮，导航直接失败。所以放在 core 层，所有任务共用。
    返回关掉了几个。

    只认「广告独有标志」（如 ad_ap_low 的『AP不够吗？』文字）才动手，避免
    误点到长得像的正常确认框。关完弹窗要重新截图，否则下一轮用的是旧帧。
    """
    n = 0
    # AP不足/BP不足弹的是同一套促销广告：文案可能是「AP不够吗？」也可能别的，
    # 但都有蓝色[购买]按钮、倒计时、右上角X。用这些通用特征认，别只盯某句文案。
    ad_tpls = [t for t in ("ad_buy", "ad_ap_low", "ad_countdown") if dev.matcher.has(t)]
    if not ad_tpls or not dev.matcher.has("btn_ad_close"):
        return 0
    for _ in range(rounds):
        screen = dev.screen(True)
        is_ad = any(dev.matcher.find(screen, t, threshold=0.82) for t in ad_tpls)
        if not is_ad:
            break
        if dev.tap_img("btn_ad_close", timeout=2, threshold=0.85):
            dev.log.info("  关掉广告弹窗（AP/BP不足/促销）")
            n += 1
            dev.wait_stable(timeout=1.5)
        else:
            break
    return n


def close_popups(dev: Device, rounds: int = 3) -> None:
    """关掉当前界面上能关的弹窗（含 AP 回复购买框、广告）。没做对应模板的会自动跳过。"""
    cancel_ap_refill(dev)
    dismiss_ads(dev)
    for _ in range(rounds):
        screen = dev.screen(True)
        hit = False
        for tpl in ("popup_confirm", "popup_close"):
            if not dev.matcher.has(tpl):
                continue
            m = dev.matcher.find(screen, tpl, threshold=0.82)
            if m:
                dev.log.info(f"  关闭弹窗 [{tpl}]")
                dev.tap_match(m)
                hit = True
                break
        if not hit:
            return
