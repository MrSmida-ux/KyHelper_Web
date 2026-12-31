"""详情页「使用N个」扫荡数量调节 —— 遗迹和主线共用。

这个网页版的调节条有四个坑，全是实测踩出来的：

1. **必须点实测圆心**：12-26 18:30 主线 16-3-3 详情页实跑，旧写死坐标加号
   (2210,845)/(2226,850)/(2196,840) 三次全没中，日志误判「体力只够 1 次」；
   同页模板实测加号圆心是 (2186,848)，CDP 点圆心一次就从「使用1个」变
   「使用2个」。现在统一用 `dev.find` 返回的圆心，只在模板匹配失败时退回
   修正后的兜底坐标。
2. **连点会被吞**：同一个坐标连着点，第二次经常不认。要挪几个像素再点。
3. **数字刷新滞后**：长按 2 秒期间数字还是旧值，下一次点击才刷出来。所以
   必须回读「使用N个」里的数字核对，固定 sleep 会误判成「点不动」。
4. **数量会被记住**：上一次把数量调成 2，下次进同一个详情页（甚至换个难度）
   还是 2。所以**每次扫荡前都必须归 1**，不能因为「这次只要 1 次」就跳过
   归位 —— 这正是「明明只要 1 次、每次都扫 2 次」的根因。

归 1 的做法：先点 RESET；RESET 有时点不动（或整条控件因为体力只够 1 次而
变灰），就用减号一路探 —— 每点一次减号回读数字，数字变了说明还没到 1；
连点两个不同落点都不变，才认定已经在 1。RESET 是否生效不再靠模板亮暗判断。
"""
from __future__ import annotations

import time

from core.device import Device, NotFound
from core.flows import is_connecting, wait_connecting

REF_W = 2560

# 调节条（基准 2560×1440）：RESET / − / [使用N个] / + / MAX
# 下面的常数只作模板暂时匹配失败时的兜底；正常路径一律用 dev.find 的**实测
# 圆心**来点（12-26 18:30 实跑证明写死坐标会整体偏右：主线 16-3-3 详情页
# 加号圆心是 2186，旧常量写成 2210/2226/2196，点三次一次都没中）。
SWEEP_RESET_POINTS = ((1620, 847), (1620, 835), (1608, 850))
SWEEP_PLUS_POINTS = ((2186, 848), (2190, 843), (2182, 852), (2188, 840))
SWEEP_MINUS_POINTS = ((1715, 847), (1715, 836), (1707, 850), (1722, 844))
SWEEP_USE_X, SWEEP_USE_Y = 1986, 873
# 「使用N个」整条按钮区域（含数字），用来判断数量有没有真的变
SWEEP_COUNT_BOX = (1790, 828, 390, 88)

# 数字真变了的判定：这块 UI 是静止的，空转两帧差 0 个像素；
# 数字每涨/减一次有 200~340 个像素跳变。60 是留足余量后的门槛。
COUNT_CHANGED_PX = 60


def tap_xy(dev: Device, x: int, y: int) -> None:
    """按基准坐标点一下（画面由 Capture 归一到 2560×1440，不用再换算）。"""
    dev.tap(x, y)


def _match_center(dev: Device, name: str, threshold: float = 0.80):
    """模板实测圆心 → (x, y)。模板匹配用的是当前帧，坐标天然与 dev.tap 对齐。"""
    if not dev.matcher.has(name):
        return None
    m = dev.find(name, threshold)
    if m is None:
        return None
    return int(round(m.cx)), int(round(m.cy))


def _around(center, fallbacks, offsets):
    """围绕实测圆心生成几个落点；匹配不到时才退回旧兜底坐标。"""
    if center is None:
        return tuple(fallbacks)
    cx, cy = center
    return tuple((cx + dx, cy + dy) for dx, dy in offsets)


def _button_points(dev: Device, name: str, fallbacks):
    """优先用模板实测圆心；找不到时返回兜底坐标。

    12-26 实跑教训：详情页会被缩放到 2560×1440 的游戏区，旧代码把加号/减号
    的坐标按肉眼估计写死，整体偏右 40~70px，点半天数字都不动。
    """
    c = _match_center(dev, name)
    if c is None:
        return tuple(fallbacks)
    return _around(c, fallbacks, ((0, 0), (4, 4), (-5, -3), (3, -5)))


def use_point(dev: Device) -> tuple[int, int]:
    """确认按钮（现在写「使用N个」）的中心：优先匹配，其次用加减号中点推算。"""
    for name in ("btn_story_sweep_once", "btn_sweep_once"):
        c = _match_center(dev, name, 0.80)
        if c is not None:
            return c
    p = _match_center(dev, "btn_sweep_plus")
    m = _match_center(dev, "btn_sweep_minus")
    if p is not None and m is not None:
        return (p[0] + m[0]) // 2, (p[1] + m[1]) // 2
    return SWEEP_USE_X, SWEEP_USE_Y


def count_sig(dev: Device):
    """「使用N个」区域的小灰度指纹。数字变了它一定变。"""
    import cv2

    img = dev.screen(True)
    x, y, w, h = SWEEP_COUNT_BOX
    crop = img[y:y + h, x:x + w]
    return cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype("float32")


def count_delta(a, b) -> int:
    return int((abs(a - b) > 25).sum())


def wait_change(dev: Device, base, timeout: float = 2.0):
    """等「使用N个」里的数字变一次。返回 (变了没, 新的指纹)。"""
    end = time.time() + timeout
    cur = base
    while time.time() < end:
        dev.check_cancel()
        time.sleep(0.18)
        cur = count_sig(dev)
        if count_delta(base, cur) > COUNT_CHANGED_PX:
            return True, cur
    return False, cur


def plus_score(dev: Device) -> float:
    """加号当前匹配分：亮色真值 1.000、误配减号 0.870、灰态 0.59。"""
    m = dev.find("btn_sweep_plus", 0.0)
    return 0.0 if m is None else float(m.score)


def minus_score(dev: Device) -> float:
    """减号匹配分（btn_sweep_minus 模板裁的是灰态，归 1 后 0.999）。"""
    m = dev.find("btn_sweep_minus", 0.0)
    return 0.0 if m is None else float(m.score)


def _nudge_away(dev: Device) -> None:
    """把指针挪开：网页版偶尔会把「按下」状态留住，同位置再点就没反应。"""
    dev.move_to(1280, 760)
    time.sleep(0.15)


def _reset_by_button(dev: Device) -> bool:
    """点 RESET 归 1，用「数字有没有变」+「加减亮暗」两个信号确认。

    只看减号是不是灰的不够：体力只够 1 次时整条控件都可能变灰，那时数量
    可能还记着 2 —— 靠那个判据会误判成「已经在 1」，于是又扫了 2 次。
    """
    for x, y in _button_points(dev, "btn_sweep_reset", SWEEP_RESET_POINTS):
        dev.check_cancel()
        base = count_sig(dev)
        tap_xy(dev, x, y)
        changed, _ = wait_change(dev, base, 1.3)
        if changed:
            return True                      # 数字变了 → 确实归 1 了
        # 数字没变：只有「加号亮着 + 减号灰着」才能肯定是 1
        # （加号亮 = 体力够 2 次；减号灰 = 已经在 1，减不动）
        ms, ps = minus_score(dev), plus_score(dev)
        if ms >= 0.95 and ps >= 0.95:
            return True
        if ms >= 0.95:
            break                            # 减号已经是灰的，再点 RESET 也没意义 → 交给减号探底
        _nudge_away(dev)
    return False


def _probe_minus_to_one(dev: Device) -> bool:
    """用减号把数量一路探到 1（RESET 点不动时的兜底）。

    返回 True = 已确认在 1。判定方式：连续用两个不同落点点减号，数字都不变。
    数字没变只有两种可能：已经在 1（减号按不动），或者点被吞了 —— 所以换个
    落点再点一次，两次都不变才认定到 1。
    """
    minus_pts = _button_points(dev, "btn_sweep_minus", SWEEP_MINUS_POINTS)
    for i in range(20):
        dev.check_cancel()
        base = count_sig(dev)
        tap_xy(dev, *minus_pts[i % len(minus_pts)])
        changed, _ = wait_change(dev, base, 1.5)
        if changed:
            continue
        _nudge_away(dev)
        # 换两个落点再确认（点被吞时换位置通常就好了；不必把四个落点全试一遍）
        for p in minus_pts[1:3]:
            dev.check_cancel()
            base = count_sig(dev)
            tap_xy(dev, *p)
            changed, _ = wait_change(dev, base, 1.5)
            if changed:
                break
            _nudge_away(dev)
        if not changed:
            return True
    return False


def reset_to_one(dev: Device) -> bool:
    """把扫荡数量归到 1，返回是否确认成功。

    不管这次要扫几次都要调 —— 游戏会记住上一次设的数量。
    """
    if _reset_by_button(dev):
        return True
    dev.log.info("  RESET 没生效，改用减号一路退到 1")
    return _probe_minus_to_one(dev)


def close_sweep_result(dev: Device, *, timeout: float = 20.0,
                       attempt_id: str = "", event: str = "sweep_result_ok",
                       detail_anchor: str = "btn_back_relic",
                       team_anchor: str = "btn_teams_relic") -> str:
    """确认扫荡奖励已处理并离开结果状态。

    返回：
    - ``confirmed``：实际点到了奖励确认，随后确认按钮消失或详情页返回；
    - ``returned``：看到过奖励结果，但没抓到按钮便回到详情页；调用方必须按
      “消耗已发生、奖励关闭未直接确认”处理，不能虚报完整成功。

    只有 CONNECTING、或直接按返回不算确认；超时抛 NotFound，由调用方记 unknown，
    且不得继续下一次消耗。
    """
    deadline = time.time() + timeout
    clicked = False
    saw_result = False
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        if is_connecting(dev):
            if not wait_connecting(dev, timeout=90):
                raise NotFound("扫荡奖励结算期间 CONNECTING 超时，结果未知")
            deadline = max(deadline, time.time() + 5)
            dev.screen(True)

        # 奖励确认可能比标题晚到；也兼容通用礼物确认皮肤。
        ok = dev.find("btn_gift_ok_relic", 0.86)
        if ok is None and dev.exists("title_gift", 0.94):
            ok = dev.find("btn_gift_confirm", 0.88)
        if ok is not None:
            saw_result = True
            dev.log.info(f"  关闭扫荡奖励 @({ok.cx},{ok.cy})")
            dev.tap(ok.cx, ok.cy, attempt_id=attempt_id,
                    safety="consume", event=event, target=ok.name)
            clicked = True
            time.sleep(0.4)
            continue

        if dev.exists("title_gift_relic", 0.86) or dev.exists("title_gift", 0.94):
            saw_result = True

        # 详情页两个稳定锚点：左下返回与顶部队伍信息。奖励页关闭后才允许返回。
        if (dev.exists(detail_anchor, 0.90)
                and dev.exists(team_anchor, 0.86)):
            if clicked or saw_result:
                return "confirmed" if clicked else "returned"
            # 确认后已经直接回到详情页（奖励页可能一闪而过）。不能仅凭这一帧
            # 推断成功；继续观察到超时，避免把点击未受理当成已领奖。
        time.sleep(0.3)

    shot = dev.dump("sweep_result_unconfirmed") if dev.save_on_fail else ""
    raise NotFound("扫荡发出后未能确认奖励页/奖励关闭，结果未知，停止后续消耗"
                   + (f"（现场：{shot}）" if shot else ""))


def set_count(dev: Device, count: int) -> int:
    """把扫荡数量调到 count，返回**实际能调到的次数**。

    返回 0 表示基线没确认（调节条点不动），调用方按「单次扫荡」处理。
    """
    if not reset_to_one(dev):
        dev.log.warning("  数量没法归到 1，基线不确定")
        return 0

    if count <= 1:
        return 1

    ps = plus_score(dev)
    if ps < 0.95:
        dev.log.info(f"  + 号是灰的（匹配 {ps:.2f}），体力只够 1 次，按单次扫")
        return 1

    plus_pts = _button_points(dev, "btn_sweep_plus", SWEEP_PLUS_POINTS)
    minus_pts = _button_points(dev, "btn_sweep_minus", SWEEP_MINUS_POINTS)
    got = 1
    base = count_sig(dev)
    for _ in range(count - 1):
        stepped = False
        for attempt in range(3):
            dev.check_cancel()
            x, y = plus_pts[attempt % len(plus_pts)]
            tap_xy(dev, x, y)
            ok, cur = wait_change(dev, base)
            if ok:
                base, got, stepped = cur, got + 1, True
                break
            _nudge_away(dev)
        if not stepped:
            dev.log.warning(f"  加到 {got} 次就点不动了（多半是体力只够这么多）")
            break

    # 收尾再看一眼：网页版的数字慢半拍，晚了才刷出来的那一下也算数
    ok, base = wait_change(dev, base, 1.2)
    if ok:
        got += 1
        dev.log.info("  有一次点击是延迟生效的，按实际次数算")

    # 多出来的用减号收回去（同样要回读核对）
    while got > count:
        trimmed = False
        for i in range(4):
            dev.check_cancel()
            tap_xy(dev, *minus_pts[i % len(minus_pts)])
            ok, cur = wait_change(dev, base, 1.8)
            if ok:
                base, got, trimmed = cur, got - 1, True
                break
            _nudge_away(dev)
        if not trimmed:
            dev.log.warning(f"  多调了 {got - count} 次但减不回去，就按 {got} 次扫")
            break
    return got
