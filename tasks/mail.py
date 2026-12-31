"""领取信件：支持「不领折扣券」逐封领取，并接入请求-响应回执。

两种模式（选项 ``skip_coupon``，默认不勾选）：
- 不勾选：沿用原来的底部「全部领取」批量路径（超过 100 封时自动再来一轮）。
- 勾选：逐封处理；先按标题「打折券」/票券图标「OFF」识别折扣券并跳过，
  其余未领信件逐封点开详情 → 领取 → 关闭奖励弹窗，直到没有可领的
  非折扣券或达到安全上限。

折扣券比例可能是 10%~40%，所以不匹配具体百分比数字：
- 文字模板 ``mail_discount_text`` 只裁了固定的「打折券」三个字；
- 图标模板 ``mail_coupon_off`` 只裁了票券上固定的「OFF」。
任一命中即按折扣券跳过。

协议请求-响应（只读旁听，不伪造/重发帧）：
- 打开信件面板：等 ``M2C_LoadMail`` 回执，记录初始未领数量。
- 每封领取：点击前记游标，等 ``mail_claim`` 回执。``M2C_RewardMail``
  的 Mails 里出现 IsGet=True（claimed_count>0）才算成功；错误枚举
  ``M2C_GetMailItem.result`` 按 None=无错误 / 其余=失败 判定。
- 没收到回执或回执未明确成功：记 unknown 并停止，绝不凭弹窗猜成功。
"""
from __future__ import annotations

import time

import cv2

from core.device import Device, NotFound, Skipped
from core.flows import ensure_home
from core.shadow import protocol_mark, protocol_wait
from core.vision import Match

REF_W = 2560
REF_H = 1440

# 主页信件红点区域（x1,y1,x2,y2）
MAIL_BADGE_BOX = (2444, 1018, 2500, 1074)

# 信件列表右侧按钮列（x,y,w,h）——用于过滤 find_all 的误命中
ROW_BUTTON_BOX = (2000, 250, 2470, 1240)
ROW_TPLS = ("mail_btn_claim", "mail_btn_unconfirmed", "mail_btn_confirmed")
ROW_THRESHOLDS = {
    "mail_btn_claim": 0.90,
    "mail_btn_unconfirmed": 0.90,
    "mail_btn_confirmed": 0.92,   # 未确认/已确认互相相似度约 0.83，必须 >0.90
}
DETAIL_CLAIM_BOX = (560, 1020, 1000 - 560, 1220 - 1020)
REWARD_POPUP_BOX = (850, 1040, 1650 - 850, 1380 - 1040)

DISCOUNT_TEXT_THRESHOLD = 0.85
DISCOUNT_OFF_THRESHOLD = 0.85

# 已领取行左侧的 GET 飘带（普通 / 被「包含复数礼物」蓝标遮住上半截两种形态）
GET_TPLS = ("mail_get_ribbon", "mail_get_ribbon_multi")
GET_THRESHOLD = 0.78

# 逐封路径的安全上限（不是游戏限制，只是避免异常情况下无限循环）
MAX_CLAIMS = 200
# 列表顶部一行按钮中心 y≈424；列表滚动偏移时可能露出 y<400 的半截行
# （左侧 GET 飘带被表头裁掉，不能只看按钮判定是否未领）。
ROW_TOP_CUT = 400
# 底部「全部领取」最多续领轮数（每轮最多 100 封，5 轮 = 500 封）
MAX_BULK_ROUNDS = 5

# 列表滑动坐标（手指上滑=看下一屏；手指下滑=回顶部）
_SCROLL_NEXT = ((1850, 1120), (1850, 520))
_SCROLL_PREV = ((1850, 520), (1850, 1120))


def _xy(dev: Device, x: int, y: int) -> tuple[int, int]:
    w = int(dev.screen().shape[1])
    k = w / REF_W
    return int(x * k), int(y * k)


def _swipe(dev: Device, pts, ms: int = 380) -> None:
    (x1, y1), (x2, y2) = pts
    a, b = _xy(dev, x1, y1), _xy(dev, x2, y2)
    dev.swipe(a[0], a[1], b[0], b[1], ms)


def _clamp_box(shape, box: tuple[int, int, int, int]):
    h, w = shape[:2]
    x, y, bw, bh = (int(v) for v in box)
    x = max(0, min(w - 1, x))
    y = max(0, min(h - 1, y))
    bw = max(1, min(w - x, bw))
    bh = max(1, min(h - y, bh))
    return x, y, bw, bh


def _region_match(dev: Device, screen, name: str,
                  box: tuple[int, int, int, int],
                  threshold: float) -> Match | None:
    """只在指定区域找模板，绝不回退到全屏（避免别处的同名按钮假命中）。"""
    tpl = dev.matcher._gray_for(name, screen.shape)
    x, y, bw, bh = _clamp_box(screen.shape, box)
    area = screen[y:y + bh, x:x + bw]
    if area.size == 0 or area.shape[0] < tpl.shape[0] or area.shape[1] < tpl.shape[1]:
        return None
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY) if area.ndim == 3 else area
    res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(res)
    if float(mx) < threshold:
        return None
    return Match(name, x + int(loc[0]), y + int(loc[1]),
                 int(tpl.shape[1]), int(tpl.shape[0]), float(mx))


def _region_score(dev: Device, screen, name: str,
                  box: tuple[int, int, int, int]) -> float:
    tpl = dev.matcher._gray_for(name, screen.shape)
    x, y, bw, bh = _clamp_box(screen.shape, box)
    area = screen[y:y + bh, x:x + bw]
    if area.size == 0 or area.shape[0] < tpl.shape[0] or area.shape[1] < tpl.shape[1]:
        return 0.0
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY) if area.ndim == 3 else area
    res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
    return float(res.max())


def _wait_region(dev: Device, name: str, box: tuple[int, int, int, int],
                 threshold: float, timeout: float = 3.0) -> Match | None:
    deadline = time.time() + timeout
    while True:
        dev.check_cancel()
        m = _region_match(dev, dev.screen(), name, box, threshold)
        if m is not None:
            return m
        if time.time() >= deadline:
            return None
        time.sleep(0.2)


def _row_is_claimed(dev: Device, screen, row_cy: int) -> bool:
    """行左侧有 GET 飘带 = 已领取（按钮可能仍显示「已确认」，不能只看按钮）。"""
    box = (1140, row_cy - 132, 190, 92)
    for name in GET_TPLS:
        if dev.matcher.has(name) and _region_score(dev, screen, name, box) >= GET_THRESHOLD:
            return True
    return False


def _drop_claimed_rows(dev: Device, screen, rows: list[Match]) -> list[Match]:
    keep: list[Match] = []
    for row in rows:
        if _row_is_claimed(dev, screen, row.cy):
            continue
        keep.append(row)
    return keep


def _find_claimable_rows(dev: Device, screen) -> list[Match]:
    """找出当前屏所有未领信件行右侧按钮（领取 / 未确认 / 已确认）。

    已领取行会留下 GET 飘带（通用按钮可能是「已确认」），必须先排掉，
    否则批量领取成功后第二轮会空点，逐封路径也会误碰已领信件。
    """
    bx, by, bw, bh = ROW_BUTTON_BOX
    found: list[Match] = []
    for name in ROW_TPLS:
        if not dev.matcher.has(name):
            continue
        for m in dev.matcher.find_all(screen, name, ROW_THRESHOLDS[name],
                                      max_results=10, min_gap=60):
            if bx <= m.cx <= bx + bw and by <= m.cy <= by + bh:
                found.append(m)
    found.sort(key=lambda m: (m.cy, m.cx))
    rows: list[Match] = []
    for m in found:
        if rows and abs(m.cy - rows[-1].cy) < 70:
            if m.score > rows[-1].score:
                rows[-1] = m
        else:
            rows.append(m)
    return _drop_claimed_rows(dev, screen, rows)


def discount_decision(text_score: float, off_score: float) -> bool:
    """折扣券判定：固定的「打折券」文字 或 票券上的「OFF」任一命中。"""
    return (float(text_score) >= DISCOUNT_TEXT_THRESHOLD
            or float(off_score) >= DISCOUNT_OFF_THRESHOLD)


def _row_is_discount(dev: Device, screen, row_cy: int) -> tuple[bool, float, float]:
    """只看这一行标题/图标的局部裁剪，比例 10%~40% 都不影响固定字样。"""
    # 标题区域：x 1320~2010，垂直方向覆盖整行文字
    title_box = (1320, row_cy - 75, 690, 120)
    # 图标区域：x 1110~1340，只看左侧票券图标
    icon_box = (1110, row_cy - 90, 230, 150)
    ts = _region_score(dev, screen, "mail_discount_text", title_box)
    os_ = _region_score(dev, screen, "mail_coupon_off", icon_box)
    return discount_decision(ts, os_), ts, os_


def _panel_open(dev: Device) -> bool:
    return dev.exists("btn_mail_close", 0.85) or dev.exists("btn_mail_claim", 0.85)


def _close_mail_panel(dev: Device) -> bool:
    """关掉奖励弹窗（如果有）再点左上角 ×；拿不到面板就返回 False。"""
    for _ in range(3):
        dev.check_cancel()
        if dev.exists("btn_mail_reward_ok", 0.93):
            dev.tap_img("btn_mail_reward_ok", timeout=2, threshold=0.93)
            time.sleep(0.7)
            continue
        if dev.exists("btn_mail_close", 0.85):
            dev.tap_img("btn_mail_close", timeout=3, threshold=0.85)
            dev.wait_stable(timeout=2.5)
            return True
        break
    return not _panel_open(dev)


def _open_mail_panel(dev: Device) -> int | None:
    """回主页 → 点信件；返回 M2C_LoadMail 的 unclaimed_count（无回执则 None）。"""
    if not ensure_home(dev):
        raise NotFound("回不到主页，可能卡在某个弹窗里")

    if dev.red_ratio(MAIL_BADGE_BOX) < 0.08:
        raise Skipped("信件图标没有红点，今天没有未领取的信件")

    mark = protocol_mark()
    if not dev.tap_img("icon_mail", timeout=8):
        raise NotFound("主页没找到信件图标")
    dev.wait_stable(timeout=5)

    if not _panel_open(dev):
        # 偶尔第一下点在动画上，补一次点击（这是导航，不是消费动作）
        time.sleep(0.8)
        if not dev.exists("icon_mail", 0.85):
            raise NotFound("点了信件图标但没出现信件面板")
        dev.tap_img("icon_mail", timeout=3)
        dev.wait_stable(timeout=4)
        if not _panel_open(dev):
            raise NotFound("点了信件图标但没出现信件面板")

    rec, res = protocol_wait(mark, "mail_load", timeout=2.5)
    unclaimed: int | None = None
    if rec is not None:
        rb = res.get("readback") or {}
        if rb.get("unclaimed_count") is not None:
            unclaimed = int(rb.get("unclaimed_count") or 0)
        dev.log.info(f"  协议回执 {rec.get('type')}："
                     f"未领 {unclaimed if unclaimed is not None else '?'} 封 / "
                     f"未读 {int(rb.get('unread_count') or 0)} 封")
    else:
        dev.log.info("  未收到 M2C_LoadMail 回执，按模板扫描信件列表")

    # 回到列表顶部（正常打开就在顶部，这一步防止沿用上次滚动位置）
    for _ in range(2):
        _swipe(dev, _SCROLL_PREV, 300)
        time.sleep(0.2)
    return unclaimed


def _dismiss_reward_popups(dev: Device, seq: int) -> None:
    """领取成功后弹出的奖励/礼物一览确认框，逐个点掉，回到信件列表。"""
    popped = False
    for i in range(9):
        dev.check_cancel()
        screen = dev.screen()
        hit = _region_match(dev, screen, "btn_mail_reward_ok",
                            REWARD_POPUP_BOX, 0.93)
        if hit is None:
            hit = _region_match(dev, screen, "btn_gift_confirm",
                                REWARD_POPUP_BOX, 0.93)
        if hit is not None:
            dev.log.info(f"  奖励弹窗 → 确认 @({hit.cx},{hit.cy})")
            dev.tap_match(hit,
                          attempt_id=dev.attempt_id("mail_reward_ok", f"{seq}_{i}"),
                          safety="safe", event="mail_reward_ok")
            popped = True
            time.sleep(0.85)
            continue
        if popped:
            break
        time.sleep(0.35)


def _receipt_ok(dev: Device, rec, res, seq: int) -> bool:
    """严格判定单封领取回执：必须收到且 success is True。"""
    if rec is None:
        dev.count_unknown(name="claim")
        dev.log.warning("  未收到领取协议回执，结果未知；停止后续领取，避免重复点")
        raise NotFound("领取信件未收到协议回执，结果未知")
    ev = res.get("evidence") or {}
    pname = ev.get("result_name") or (
        f"claimed={ev.get('claimed_count')}" if "claimed_count" in ev else "?")
    rtype = rec.get("type") or "?"
    if res.get("success") is False:
        dev.count_stop(f"协议回执 {rtype}={pname}", "claim")
        dev.log.warning(f"  协议回执 {rtype}={pname}，领取失败")
        raise NotFound(f"信件领取协议回执失败：{rtype}={pname}")
    if res.get("success") is not True:
        dev.count_unknown(name="claim")
        dev.log.warning(f"  协议回执 {rtype} 未给出明确成功（{pname}），停止后续领取")
        raise NotFound(f"信件领取协议回执未确认成功：{rtype}={pname}")
    dev.log.info(f"  协议回执 {rtype}（{pname}）确认领取成功")
    dev.count_done(name="claim")
    return True


def _claim_row(dev: Device, row: Match, seq: int) -> None:
    """逐封领取一行：未确认→详情领取，或单礼物「领取」直接领取。"""
    dev.log.info(f"  逐封领取信件 @({row.cx},{row.cy}) "
                 f"[{row.name} {row.score:.2f}]")

    # 「领取」金色按钮可能直接发 C2M_GetMailItem；未确认/已确认按钮先发
    # C2M_ReadMail 并打开左侧详情，详情里才有真正的领取按钮。
    if row.name == "mail_btn_claim":
        dev.count_attempt(name="claim")
        direct_mark = protocol_mark()
        dev.tap_match(row, attempt_id=dev.attempt_id("mail_row_claim", seq),
                      safety="consume", event="mail_row_claim")
        rec = res = None
        detail = None
        deadline = time.time() + 3.0
        while time.time() < deadline:
            dev.check_cancel()
            rec, res = protocol_wait(direct_mark, "mail_claim", timeout=0.15)
            if rec is not None and res.get("success") is not None:
                break
            detail = _region_match(dev, dev.screen(), "btn_mail_detail_claim",
                                   DETAIL_CLAIM_BOX, 0.90)
            if detail is not None:
                break
            time.sleep(0.2)
        if rec is not None and res.get("success") is not None:
            _dismiss_reward_popups(dev, seq)
            _receipt_ok(dev, rec, res, seq)
            return
        if detail is None:
            # 可能已经出奖励弹窗但回执稍晚；再等一次
            rec, res = protocol_wait(direct_mark, "mail_claim", timeout=2.5)
            if rec is not None and res.get("success") is not None:
                _dismiss_reward_popups(dev, seq)
                _receipt_ok(dev, rec, res, seq)
                return
            dev.count_unknown(name="claim")
            raise NotFound("点击信件[领取]后既没有详情领取按钮，也没有确认回执")
        # 走详情领取路径（极少见：单礼物点了却弹详情）
    else:
        # 未确认 / 已确认：点按钮标记已读并打开左侧信件详情（不消耗奖励）
        dev.tap_match(row, safety="safe", event="mail_open_detail")
        detail = _wait_region(dev, "btn_mail_detail_claim",
                              DETAIL_CLAIM_BOX, 0.90, timeout=3.0)
        if detail is None:
            dev.count_unknown(name="claim")
            raise NotFound(f"点开信件 [{row.name}] 后没找到详情领取按钮")

    # 点击详情左下角「领取」——真正发 C2M_GetMailItem 的消费动作
    dev.count_attempt(name="claim")
    mark = protocol_mark()
    dev.tap_match(detail, attempt_id=dev.attempt_id("mail_detail_claim", seq),
                  safety="consume", event="mail_detail_claim")
    rec, res = protocol_wait(mark, "mail_claim", timeout=4.0)
    _dismiss_reward_popups(dev, seq)
    _receipt_ok(dev, rec, res, seq)


def _job_mail_skip_coupon(dev: Device) -> None:
    unclaimed_initial = _open_mail_panel(dev)
    if unclaimed_initial == 0:
        dev.log.info("  协议回执确认未领 0 封，跳过")
        _close_mail_panel(dev)
        raise Skipped("协议回执确认没有未领信件")

    claimed = 0
    discounts_seen = 0
    seq = 0
    no_target_scrolls = 0
    try:
        while claimed < MAX_CLAIMS:
            dev.check_cancel()
            # 协议 M2C_LoadMail 的未领数就是可领带礼物信件数（实帧对账 67=67）；
            # 已成功领满这个数就不再扫列表，避免去碰已领/无奖励的「已确认」行。
            if unclaimed_initial is not None and claimed >= unclaimed_initial:
                dev.log.info(f"  协议初始未领 {unclaimed_initial} 封已全部领取成功，停止扫描")
                break
            screen = dev.screen()
            rows = _find_claimable_rows(dev, screen)
            if any(r.cy < ROW_TOP_CUT for r in rows):
                # 列表有滚动偏移，顶部半截行的 GET 飘带会被表头裁掉；先滑回顶部再扫
                _swipe(dev, _SCROLL_PREV, 360)
                time.sleep(0.45)
                screen = dev.screen()
                rows = [r for r in _find_claimable_rows(dev, screen)
                        if r.cy >= ROW_TOP_CUT]
            targets: list[Match] = []
            discounts: list[Match] = []
            for row in rows:
                is_discount, ts, os_ = _row_is_discount(dev, screen, row.cy)
                if is_discount:
                    discounts.append(row)
                    dev.log.info(f"  跳过折扣券 @y={row.cy} "
                                 f"(打折券文字={ts:.2f}, OFF图标={os_:.2f})")
                else:
                    targets.append(row)
            discounts_seen = max(discounts_seen, len(discounts))

            if targets:
                no_target_scrolls = 0
                _claim_row(dev, targets[0], seq)
                claimed += 1
                seq += 1
                dev.log.info(f"  已领取 {claimed} 封（本次跳过折扣券 {discounts_seen} 封）")
                continue

            # 当前屏没有可领的非折扣券：再往下翻两屏确认没有藏在下面的未领信件
            if no_target_scrolls < 2:
                _swipe(dev, _SCROLL_NEXT, 420)
                time.sleep(0.5)
                no_target_scrolls += 1
                continue
            break

        if claimed >= MAX_CLAIMS:
            dev.log.warning(f"  达到安全上限 {MAX_CLAIMS} 封，停止本轮逐封领取")

        _close_mail_panel(dev)

        remaining = None
        if unclaimed_initial is not None:
            remaining = max(0, unclaimed_initial - claimed)
            # 剩余未领应该都是被跳过的折扣券；多出来的说明有未领信件没被识别/领取
            if claimed < MAX_CLAIMS and remaining > discounts_seen:
                dev.log.warning(
                    f"  协议初始未领 {unclaimed_initial} 封，成功领取 {claimed} 封，"
                    f"剩余应领 {remaining} 封，但只识别到 {discounts_seen} 封折扣券；"
                    "可能有未识别/未领取的信件")
                ensure_home(dev)
                dev.count_unknown(name="claim")
                raise NotFound(
                    f"仍有 {remaining - discounts_seen} 封协议未领信件未能领取/识别")
        else:
            dev.log.info("  无初始 M2C_LoadMail 计数，按列表扫描结果收尾")

        if ensure_home(dev):
            dev.log.info("  已返回主页")
        else:
            dev.log.warning("  没能确认回到主页")

        skipped_note = f"，按设置跳过折扣券 {discounts_seen} 封" if discounts_seen else ""
        if claimed == 0 and discounts_seen > 0:
            dev.notify(f"信件：仅剩折扣券 {discounts_seen} 封，按设置跳过")
            raise Skipped(f"仅剩折扣券 {discounts_seen} 封，按设置不领取")
        if claimed == 0:
            dev.log.info("  列表里没有可领取的非折扣券信件")
            raise Skipped("没有可领取的信件")
        dev.log.info(f"  完成：逐封领取 {claimed} 封{skipped_note}")
        dev.notify(f"信件：逐封领取 {claimed} 封{skipped_note}")
    except Exception:
        # 异常时也尽量把奖励弹窗/信件面板收掉，避免挡住后面任务
        try:
            _close_mail_panel(dev)
        except Exception:
            pass
        raise


def _job_mail_all(dev: Device) -> None:
    """原来的底部「全部领取」路径；超过 100 封时自动再来一轮。"""
    unclaimed_initial = _open_mail_panel(dev)
    if unclaimed_initial == 0:
        dev.log.info("  协议回执确认未领 0 封，跳过")
        _close_mail_panel(dev)
        raise Skipped("协议回执确认没有未领信件")

    rounds = 0
    total_claimed = 0
    try:
        for round_i in range(MAX_BULK_ROUNDS):
            dev.check_cancel()
            screen = dev.screen()
            rows = _find_claimable_rows(dev, screen)
            if not rows:
                break

            dev.count_attempt(name="claim")
            mark = protocol_mark()
            if not dev.tap_img("btn_mail_claim", timeout=8, threshold=0.90,
                               attempt_id=dev.attempt_id("mail_all", round_i),
                               safety="consume", event="mail_claim_all"):
                dev.count_unknown(name="claim")
                raise NotFound("信件面板没找到 [全部领取] 按钮")
            confirm = _wait_region(dev, "btn_mail_confirm",
                                   (1270, 1050, 1710 - 1270, 1210 - 1050),
                                   0.95, timeout=8.0)
            if confirm is None:
                dev.count_unknown(name="claim")
                raise NotFound("点了 [全部领取] 但没有出现确认弹窗")
            dev.tap_match(confirm,
                          attempt_id=dev.attempt_id("mail_confirm", round_i),
                          safety="consume", event="mail_claim_confirm")
            _dismiss_reward_popups(dev, 1000 + round_i)
            rec, res = protocol_wait(mark, "mail_claim", timeout=3.0)
            _receipt_ok(dev, rec, res, 1000 + round_i)
            rounds += 1
            total_claimed += 1
            dev.wait_stable(timeout=3)

        if rounds == 0:
            _close_mail_panel(dev)
            ensure_home(dev)
            raise Skipped("没有可领取的信件")
        _close_mail_panel(dev)
        if ensure_home(dev):
            dev.log.info("  已返回主页")
        dev.log.info(f"  完成：底部全部领取 {rounds} 轮")
        dev.notify(f"信件：全部领取完成（{rounds} 轮）")
    except Exception:
        try:
            _close_mail_panel(dev)
        except Exception:
            pass
        raise


SKIP_COUPON_OPTION = {
    "key": "skip_coupon",
    "label": "不领折扣券",
    "type": "checkbox",
    "default": [],
    "hint": "勾选后逐封点开领取，跳过 10%~40% 的折扣券；不勾选=原来的底部全部领取",
}


def job_mail(dev: Device, opts: dict | None = None) -> None:
    opts = opts or {}
    skip_coupon = any(str(v).strip().lower() in ("1", "true", "on", "yes")
                      for v in (opts.get("skip_coupon") or []))
    dev.log.info(f"  信件领取模式：{'逐封领取·不领折扣券' if skip_coupon else '底部全部领取'}")
    if skip_coupon:
        _job_mail_skip_coupon(dev)
    else:
        _job_mail_all(dev)


MAIL_NEEDS = [
    "icon_mail", "btn_mail_claim", "btn_mail_confirm",
    "btn_mail_reward_ok", "btn_mail_close",
    "mail_btn_claim", "mail_btn_unconfirmed", "mail_btn_confirmed",
    "mail_get_ribbon", "mail_get_ribbon_multi",
    "btn_mail_detail_claim", "mail_discount_text", "mail_coupon_off",
]