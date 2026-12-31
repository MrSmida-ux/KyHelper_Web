"""主线冒险：主页 → 冒险 → 主线故事 → 选难度/章节 → 关卡 → 扫荡券优先 → 回主页。

实测要点（2026-11-16 真机记录）：
- 冒险页点[主线故事 MAIN STORY]进主线。右上 Normal(蓝)/Hard(红) 切换难度。
- 左上章节标签点开是「选择章节」下拉框，纵向列表 + 滚动，每行是「第N章(Hard)」。
  列表顺序固定、行间距固定 112px(基准)，用每章行模板定位；未来新章没有模板时，
  用 ALL 星标锚点 + 已知章当「里程标」按行距推算，所以列表变长也兼容。
- 章节节点地图：所有 Hard 章都是 3 个节节点(第1/2/3节)，坐标固定；点节点弹关卡列表。
  Normal 只打 1-1-1。
- 关卡列表：每节 3 关(如 16-3-1/2/3)，右侧 GET 图标 find_all 定位第几关，点卡片进详情。
- 详情页和遗迹同构：[使用1个] → 确认框「AP×10 与 扫荡券×1」→ 礼物结算。
  扫荡次数是全局上限，扫荡/挑战都吃 AP×10，体力不足跳过。
"""
from __future__ import annotations

import re
import time

from core.counts import CountSpec
from core.device import Device, NotFound, Skipped
from core.flows import (cancel_ap_refill, ensure_home, is_home, is_connecting,
                        wait_connecting)
from core.shadow import protocol_mark, protocol_reply
from .sweep import close_sweep_result, set_count, use_point

REF_W = 2560
# Hard 章节节点地图的三个节节点中心（基准 2560×1440）
SECTION_POINTS = {1: (521, 848), 2: (1292, 813), 3: (2169, 936)}
# Normal 节点布局不同（11 个节点：第1节/第2节/第3·4节…），只打第1节
NORMAL_SECTION_1 = (420, 870)
# 章节下拉列表行间距（基准像素）
ROW_STEP = 112
MAX_KNOWN_CHAPTER = 16  # 已采模板的最大章号；更大的章用里程标推算


# ---------------------------------------------------------------- 选项数据
DIFFS = [("normal", "Normal"), ("hard", "Hard")]
ALL_DIFFS = [v for v, _ in DIFFS]
DIFF_LABEL = {v: l for v, l in DIFFS}

DIFF_OPTION = {
    "key": "diffs", "label": "难度",
    "hint": "Normal 只打 1-1-1；Hard 按下面填的章节打",
    "choices": [{"v": v, "label": l} for v, l in DIFFS],
    "default": ["hard"],
}
CHAPTER_OPTION = {
    "key": "chapter", "label": "章节", "type": "text",
    "default": ["1-1-1"],
    "hint": "Hard 用：章-节-关，如 16-3-3（章1~99、节1~3、关1~3）",
}
SWEEP_OPTION = {
    "key": "sweeps", "label": "次数/安全上限", "type": "number",
    "min": 1, "max": 99, "default": [5], "count_mode": True,
    "hint": "指定/最少=目标次数；最大=安全上限，AP/券不足或关卡结束提前收工。不自动购买体力",
}


# ---------------------------------------------------------------- 工具
def _scale(dev: Device, x: int) -> int:
    return int(x * dev.screen().shape[1] / REF_W)


def _wait_exists(dev: Device, tpl: str, seconds: float) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        dev.check_cancel()
        if dev.exists(tpl, 0.82):
            return True
        time.sleep(0.3)
    return False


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


def parse_chapter(text: str) -> tuple[int, int, int]:
    """解析 16-3-3 → (16,3,3)。容错：全角横杠、空格、多段。"""
    s = str(text).replace("－", "-").replace("—", "-").replace("–", "-")
    m = re.search(r"(\d+)\s*-\s*(\d+)\s*-\s*(\d+)", s)
    if not m:
        return (1, 1, 1)
    ch, sec, lv = (int(x) for x in m.groups())
    return (max(1, min(999, ch)), max(1, min(3, sec)), max(1, min(3, lv)))


# ---------------------------------------------------------------- 导航
def enter_story_page(dev: Device) -> bool:
    """主页 → 冒险 → 主线故事页，每一步都确认实际所在页面。

    12-26 19:00 实跑：第一次点[冒险]被窗口最小化恢复吞掉，重试第二次才进
    冒险页；第 3 轮刚好看到转场后的冒险页，旧代码 `continue` 后循环次数用尽，
    没点 MAIN STORY 就报「没能进入主线故事页」（现场截图其实已停在冒险页）。
    现在改成 45 秒内按页面状态推进，识别到冒险页后继续下一轮点入口，不再
    让「等页面」白吃一次重试机会。
    """
    if not ensure_home(dev):
        return False
    deadline = time.time() + 45
    adventure_taps = 0
    entry_taps = 0
    while time.time() < deadline:
        dev.check_cancel()
        dev.screen(True)
        if is_connecting(dev) and not wait_connecting(dev, timeout=90):
            raise NotFound("进入主线前 CONNECTING 超时，页面状态未知")
        if dev.exists("title_mainstory", 0.82):
            return True
        entry = dev.find("btn_mainstory_entry", 0.85)
        if entry is None:
            # 和下面 _wait_exists(title_adventure) 统一用 0.82。
            # 0.88 会让 0.82~0.88 的标题分数落到 else 分支、三轮空转后判失败
            # （ruins.py 12-16 08:33 就是这么挂的，两处写法一样）。
            on_adventure = (dev.matcher.has("title_adventure")
                            and dev.exists("title_adventure", 0.82))
            if is_home(dev) and not on_adventure:
                if adventure_taps >= 4:
                    dev.log.warning("  连续 4 次点[冒险]仍停在主页，先停手")
                    return False
                dev.log.info(f"  仍在主页，重新点[冒险]（第 {adventure_taps + 1} 次）")
                if not dev.tap_img("tab_adventure", timeout=8, threshold=0.75,
                                   safety="safe", event="nav_adventure"):
                    raise NotFound("主页底部没找到[冒险]")
                adventure_taps += 1
            elif on_adventure:
                dev.log.info("  已在冒险页，等待 MAIN STORY 入口加载")
                if not _wait_exists(dev, "btn_mainstory_entry", 8):
                    raise NotFound("冒险页已确认但 MAIN STORY 入口未出现，停止后续选关")
            else:
                # 已离开主页但还没看到冒险入口：可能是转场或通用弹窗。
                dev.log.info("  等待冒险页标题/入口加载")
                if not (_wait_exists(dev, "title_adventure", 5)
                        or _wait_exists(dev, "btn_mainstory_entry", 3)):
                    if is_connecting(dev):
                        continue
                    dev.dump("story_adventure_unknown")
                    raise NotFound("已离开主页但无法确认冒险页，停止盲返回/盲点入口")
                # 标题出来了不代表 MAIN STORY 入口已渲染，等到它出现再往下走
                if not _wait_exists(dev, "btn_mainstory_entry", 8):
                    dev.dump("story_entry_missing")
                    raise NotFound("冒险页已确认但 MAIN STORY 入口未出现，停止后续选关")
            continue

        if entry_taps >= 3:
            dev.log.warning("  连续 3 次点 MAIN STORY 仍未进入主线，停止重试")
            break
        dev.log.info(f"  找到 MAIN STORY @({entry.cx},{entry.cy})，进入主线")
        dev.tap(entry.cx, entry.cy, safety="safe", event="nav_main_story",
                target="btn_mainstory_entry")
        entry_taps += 1
        inner_deadline = time.time() + 12
        while time.time() < inner_deadline:
            dev.check_cancel()
            dev.screen(True)
            if is_connecting(dev) and not wait_connecting(dev, timeout=90):
                raise NotFound("进入主线时 CONNECTING 超时，页面状态未知")
            if dev.exists("title_mainstory", 0.82):
                return True
            time.sleep(0.3)
        dev.log.warning("  点了 MAIN STORY 但未确认主线标题，下一轮先识别当前页")
    ok = dev.exists("title_mainstory", 0.82)
    if not ok:
        dev.dump("story_enter_failed")
    return ok


def set_difficulty(dev: Device, diff: str) -> bool:
    """切到 Normal / Hard，返回是否切换成功。"""
    tpl = "btn_diff_normal" if diff == "normal" else "btn_diff_hard"
    if not dev.tap_img(tpl, timeout=5):
        dev.log.warning(f"  没找到难度按钮[{DIFF_LABEL[diff]}]")
        return False
    dev.wait_stable(timeout=2.5)
    return True


# ---------------------------------------------------------------- 章节选择
def _row_hits(dev: Device) -> list:
    """当前下拉视口里所有章节行的命中（按 y 排序）。ALL 星标每行一个，精确可靠。"""
    return sorted(dev.find_all("chapter_all_star", threshold=0.9) or [], key=lambda m: m.cy)


def _scroll_chapter_list(dev: Device, direction: str) -> None:
    """在下拉框里滚动。direction=up 看后面的章，down 回到前面的章。"""
    if direction == "up":
        dev.swipe(_scale(dev, 1280), _scale(dev, 850),
                  _scale(dev, 1280), _scale(dev, 450), 380)
    else:
        dev.swipe(_scale(dev, 1280), _scale(dev, 450),
                  _scale(dev, 1280), _scale(dev, 850), 380)
    time.sleep(0.7)


# 顶部章节标签模板 chapter_NN_hard 是 470×120 的整条横幅，字只占中间一小块。
# 直接拿整张模板做 matchTemplate 时，15 与 16 的区分度只有 0.993 vs 1.000
# （12-26 18:10 实跑：人在第16章，chapter_15_hard 以 0.993 过了 0.985 门槛，
# 被误判成「已在第15章，跳过选章」，结果在后面地图上扫了 16-3-3，统计却写 15-3-3）。
# 改成只比对中间文字区：同章 1.000、相邻章 0.84~0.89，区分度足够拉开。
_CHAPTER_TEXT_BOX = (150, 35, 240, 85)   # (x0,y0,x1,y1) 相对 470×120 横幅
_CHAPTER_MATCH_ON = 0.93
_CHAPTER_MATCH_MARGIN = 0.03


def detect_top_chapter(dev: Device, diff: str):
    """识别节点地图顶部当前章节，返回 dict 或 None（认不准时宁可不认）。

    返回 {"chapter": int, "score": float, "second": int|None, "second_score": float,
          "scores": {chapter: score}}。
    Hard 用 1~16 章专用横幅的文字区做归一化相关，要求最高分 ≥0.93 且比第二名高
    ≥0.03；Normal 只认 chapter_01_normal 标签（0.985）。
    """
    if diff == "normal":
        if dev.matcher.has("chapter_01_normal") and dev.exists("chapter_01_normal", 0.985):
            return {"chapter": 1, "score": 1.0, "second": None,
                    "second_score": 0.0, "scores": {1: 1.0}}
        return None
    import cv2

    screen = dev.screen(True)
    k = screen.shape[1] / REF_W
    rx0, ry0 = int(0 * k), int(40 * k)
    rx1, ry1 = min(screen.shape[1], int(1100 * k)), min(screen.shape[0], int(420 * k))
    roi = screen[ry0:ry1, rx0:rx1]
    x0, y0, x1, y1 = _CHAPTER_TEXT_BOX
    # 第一步：整条横幅粗筛前 4 名（单字章如「6章」的文字区会出现在「16章」里，
    # 不能直接拿文字区对全部章打分，否则第6章会和第16章并列 1.000）。
    coarse: dict[int, float] = {}
    for c in range(1, MAX_KNOWN_CHAPTER + 1):
        name = f"chapter_{c:02d}_hard"
        if not dev.matcher.has(name):
            continue
        tpl = dev.matcher._load(name)
        if tpl.shape[0] > roi.shape[0] or tpl.shape[1] > roi.shape[1]:
            continue
        r = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
        _, mx, _, _ = cv2.minMaxLoc(r)
        coarse[c] = float(mx)
    if not coarse:
        return None
    top = [c for c, _ in sorted(coarse.items(), key=lambda kv: kv[1], reverse=True)[:4]]
    # 第二步：只对粗筛前 4 名用中间文字区精判（同章 1.000、相邻章 0.84~0.89）。
    scores: dict[int, float] = {}
    for c in top:
        tpl = dev.matcher._load(f"chapter_{c:02d}_hard")
        crop = tpl[y0:y1, x0:x1]
        if crop.shape[0] > roi.shape[0] or crop.shape[1] > roi.shape[1]:
            continue
        r = cv2.matchTemplate(roi, crop, cv2.TM_CCOEFF_NORMED)
        _, mx, _, _ = cv2.minMaxLoc(r)
        scores[c] = float(mx)
    if not scores:
        return None
    order = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_c, best_s = order[0]
    second_c, second_s = order[1] if len(order) > 1 else (None, 0.0)
    info = {"chapter": best_c, "score": best_s, "second": second_c,
            "second_score": second_s, "scores": scores}
    if best_s < _CHAPTER_MATCH_ON or (second_c is not None
                                      and best_s - second_s < _CHAPTER_MATCH_MARGIN):
        return None   # 认不准就不认，交给下拉框选章，绝不靠猜
    return info


def already_on_chapter(dev: Device, ch: int, diff: str) -> bool:
    """当前节点地图页顶部标签是否已经是目标章节（文字区严格识别）。"""
    if diff == "normal":
        if ch != 1:
            return False
        return (dev.matcher.has("chapter_01_normal")
                and dev.exists("chapter_01_normal", 0.985))
    info = detect_top_chapter(dev, diff)
    return bool(info and info["chapter"] == ch)


def _wait_chapter(dev: Device, ch: int, diff: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    info = None
    while time.time() < deadline:
        dev.check_cancel()
        info = detect_top_chapter(dev, diff)
        if info and info["chapter"] == ch:
            return True, info
        time.sleep(0.4)
    return False, info


def select_chapter(dev: Device, ch: int, diff: str) -> bool:
    """点开章节下拉框，选中第 ch 章并确定；选完回读顶部标签确认章号。

    先用 detect_top_chapter 判断当前是否已在目标章 —— 是就直接返回，不再开下拉框。
    否则开下拉：已知章 1~16 用专用行模板严格匹配；未来新章用 ALL 星标行 +
    已知章当里程标、按固定行距推算。确认后回读顶部标签，章号不符会重开下拉重试一次，
    仍不符就返回 False（宁可跳过也不能打错章）。
    """
    for attempt in range(2):
        info = detect_top_chapter(dev, diff)
        if info is not None:
            if info["chapter"] == ch:
                dev.log.info(f"  顶部识别：第{info['chapter']}章（匹配度{info['score']:.3f}），"
                             f"已在目标章，跳过选章")
                return True
            if attempt == 0:
                dev.log.info(f"  顶部识别：第{info['chapter']}章（匹配度{info['score']:.3f}，"
                             f"次优第{info['second']}章 {info['second_score']:.3f}）"
                             f"→ 需要选第{ch}章")
        elif attempt == 0:
            dev.log.info("  顶部章节标签认不准（可能不在节点地图），打开下拉框选章")
        if attempt == 1:
            dev.log.warning(f"  选章重试后顶部仍不是第{ch}章，停止（避免扫错章）")
            return False
        if _select_chapter_once(dev, ch, diff, force_top=(attempt > 0)):
            ok, info2 = _wait_chapter(dev, ch, diff, timeout=5)
            if ok:
                dev.log.info(f"  选章完成：顶部已确认第{ch}章（匹配度{info2['score']:.3f}）")
                return True
            got = info2["chapter"] if info2 else "未知"
            got_s = info2["score"] if info2 else 0.0
            dev.log.warning(f"  选完章顶部识别为第{got}章（{got_s:.3f}）≠ 第{ch}章，重试")
        else:
            return False
    return False


def _list_at_top(dev: Device) -> bool:
    """下拉列表是否已经滚在顶部：第1章行模板当前可见且位置合理。"""
    if not dev.matcher.has("chapter_row_01_hard"):
        return False
    hit = dev.find("chapter_row_01_hard", threshold=0.90)
    return hit is not None


def _select_chapter_once(dev: Device, ch: int, diff: str,
                         force_top: bool = False) -> bool:
    """开下拉框并点选指定章（不含验证，由 select_chapter 复核）。

    force_top=True 用于上一次选错后的重试：强制先滚回顶部再找。
    """
    label_tpl = "label_chapter" if diff == "hard" else "label_chapter_normal"
    if not dev.tap_img(label_tpl, timeout=5):
        dev.log.warning(f"  没找到章节标签[{label_tpl}]，无法选章")
        return False
    dev.wait_stable(timeout=1.2)

    # Normal 只打 1-1-1：第1章就是列表第一行，滚到顶点 ALL 星标最上面那行即可，
    # 不依赖章号模板（Normal 行文字没有难度字样，模板和 Hard 不通用）。
    if diff == "normal" and ch == 1:
        # 下拉框刚打开通常第一行就是第 1 章：先直接看可见行，抓到就点，
        # 不再「闭眼下滑 6 次回顶」白耗时间；只有首次选错后的重试(force_top)
        # 才老老实实滚到顶，确保不会点到别的章。
        rows = _row_hits(dev)
        if force_top or not rows:
            for _ in range(6):
                _scroll_chapter_list(dev, "down")
            rows = _row_hits(dev)
        if not rows:
            dev.log.warning("  Normal 下拉框里没找到章节行")
            dev.back()
            return False
        row = rows[0]
        dev.log.info(f"  Normal 选第1章（列表首行 y={row.cy}，"
                     f"{'滚到顶后' if force_top else '未额外滚动'}）")
        dev.tap(row.cx, row.cy)
        dev.wait_stable(timeout=1.0)
        if not dev.tap_img("btn_chapter_confirm", timeout=4):
            dev.tap(_scale(dev, 1470), _scale(dev, 1065))
        dev.wait_stable(timeout=2.5)
        return True

    # 章号模板 + 严格阈值：真章 1.000、相邻章 ≤0.98，用 0.985 区分。
    # 已知章(1~16)用专用模板；未来新章(>16)用「最后一行=最大章」+ ALL星标行距推算。
    tpl = f"chapter_row_{ch:02d}_hard"
    known = dev.matcher.has(tpl) and ch <= MAX_KNOWN_CHAPTER
    STRICT = 0.985

    def find_target():
        if known:
            return dev.find(tpl, threshold=STRICT)
        return None

    # 先看目标章是不是已经在当前视口里（下拉框常记住/停在当前章附近）→ 一步到位
    hit = find_target()
    if hit is None:
        # 不在视口：只有列表当前不在顶部时才需要先回顶；如果第1章行已经可见，
        # 说明本来就在顶部，省掉 6 次「下滑回顶」的空动作。
        if force_top or not _list_at_top(dev):
            for _ in range(6):
                _scroll_chapter_list(dev, "down")
                if _list_at_top(dev):
                    break
            dev.wait_stable(timeout=0.4)
        if known:
            # 逐屏上滚找目标，命中立即停，不再先无脑刷满 12 屏
            for _ in range(12):
                dev.check_cancel()
                hit = find_target()
                if hit is not None:
                    break
                _scroll_chapter_list(dev, "up")
                time.sleep(0.25)
        if hit is None and not known:
            # 未来章兜底：滚到底，最后一行是最大已解锁章，按差值和行距往上数
            for _ in range(12):
                _scroll_chapter_list(dev, "up")
            rows = _row_hits(dev)
            if rows:
                # 找到最后一个已知章行当锚，推算目标
                last_known = min(MAX_KNOWN_CHAPTER, ch)
                anchor = dev.find(f"chapter_row_{last_known:02d}_hard", threshold=STRICT)
                if anchor:
                    step = _scale(dev, ROW_STEP)
                    want_y = anchor.cy + (ch - last_known) * step
                    near = min(rows, key=lambda m: abs(m.cy - want_y))
                    if abs(near.cy - want_y) <= step * 0.6:
                        hit = near

    if hit is None:
        dev.log.warning(f"  下拉框里没定位到第{ch}章（可能超出已解锁范围）")
        dev.back()
        return False

    dev.log.info(f"  点第{ch}章行 y={hit.cy}")
    dev.tap(hit.cx, hit.cy)
    dev.wait_stable(timeout=1.0)
    if not dev.tap_img("btn_chapter_confirm", timeout=4):
        dev.tap(_scale(dev, 1470), _scale(dev, 1065))
    dev.wait_stable(timeout=2.5)
    return True


def pick_level(dev: Device, sec: int, lv: int, diff: str = "hard", chapter: tuple = (1, 1, 1)) -> str:
    """在章节节点地图点第 sec 节 → 关卡列表点指定编号的关卡。

    返回 detail（进到详情页）/ cutscene（点了剧情关，等 SKIP）/ fail。
    按「编号字样」定位（不靠位置假设）：Normal 的 1-1-1 用 level_1_1_1 编号模板
    精确匹配；Hard 用 GET 图标 find_all，列表顺序即编号顺序（16-3-1/2/3 已实测）。
    列表可滚动，编号不在视口时滚动查找。
    """
    if diff == "normal":
        x, y = NORMAL_SECTION_1
    else:
        x, y = SECTION_POINTS.get(sec, SECTION_POINTS[1])
    dev.tap(_scale(dev, x), _scale(dev, y))
    dev.wait_stable(timeout=2.5)

    # Normal 1-1-1：认编号字样（列表可滚动，要滚到顶才看得到）
    if diff == "normal" and chapter[:2] == (1, 1) and lv == 1:
        tpl = "level_1_1_1"
        if dev.matcher.has(tpl):
            hit = None
            # 滚到列表顶（面板中央 x=1800 才在滑动区内；x=1280 是边界无效）
            for _ in range(3):
                dev.swipe(_scale(dev, 1800), _scale(dev, 300),
                          _scale(dev, 1800), _scale(dev, 700), 500)
                time.sleep(0.6)
                hit = dev.find(tpl, threshold=0.92)
                if hit is not None:
                    break
            if hit is not None:
                dev.log.info(f"  认出编号 1-1-1 y={hit.cy}")
                dev.tap(hit.cx + _scale(dev, 400), hit.cy + _scale(dev, 25))  # 点该行卡片
                dev.wait_stable(timeout=3)
                if dev.exists("btn_story_teams", 0.82):
                    return "detail"
                # 若进了剧情演出（极少），交给 SKIP 处理
                if dev.exists("btn_story_menu", 0.82):
                    return "cutscene"
                return "fail"

    # 通用：GET 图标 find_all，按 y 排序（列表顺序 = 编号顺序）
    gets = dev.find_all("card_story_get", threshold=0.9) or []
    gets = sorted(gets, key=lambda m: m.cy)
    idx = lv - 1
    # 编号不在视口则往上滚一屏再找
    if len(gets) <= idx:
        for _ in range(3):
            dev.swipe(_scale(dev, 1800), _scale(dev, 700),
                      _scale(dev, 1800), _scale(dev, 300), 500)
            time.sleep(0.6)
            gets = sorted(dev.find_all("card_story_get", threshold=0.9) or [], key=lambda m: m.cy)
            if len(gets) > idx:
                break
    if len(gets) <= idx:
        dev.log.warning(f"  关卡列表只找到 {len(gets)} 关，要第 {lv} 关")
        return "fail"
    dev.tap(gets[idx].cx, gets[idx].cy)
    dev.wait_stable(timeout=3)
    if dev.exists("btn_story_teams", 0.82):
        return "detail"
    if dev.exists("btn_story_menu", 0.82):
        return "cutscene"
    return "fail"


def skip_cutscene(dev: Device) -> bool:
    """剧情关：点右上 MENU → SKIP → 确认「是」。剧情跳过直接回主页。"""
    if not dev.tap_img("btn_story_menu", timeout=6):
        time.sleep(1.5)
        if not dev.tap_img("btn_story_menu", timeout=6):
            dev.log.warning("  剧情画面没找到 MENU")
            return False
    dev.wait_stable(timeout=1.0)
    if not dev.tap_img("btn_story_skip", timeout=4):
        dev.log.warning("  MENU 里没找到 SKIP")
        return False
    dev.wait_stable(timeout=1.0)
    if not dev.exists("dlg_story_skip", 0.82) and not _wait_exists(dev, "dlg_story_skip", 3):
        dev.log.warning("  没弹出 SKIP 确认框")
        return False
    if not dev.tap_img("btn_story_skip_yes", timeout=4):
        dev.tap(_scale(dev, 1489), _scale(dev, 1074))
    dev.wait_stable(timeout=3)
    return True


# ---------------------------------------------------------------- 详情页
# 扫荡数量调节条的实现放在 tasks/sweep.py（遗迹和主线共用一份）：
# 热区偏上、连点被吞、数字刷新滞后、**数量会被记住**这四个坑都在那里处理。
# 「+ 和 − 外观相似、模板互匹配 0.87」也在那边靠回读数字解决。
def sweep_batch(dev: Device, count: int, attempt_id: str = ""):
    """在详情页一次性批量扫荡最多 count 次（扫荡券）。

    返回实际扫荡次数(int，可能因体力不足小于 count) / "fallback"（券不可用，改走挑战）
    / 抛 Skipped（扫荡后没结算页）。
    """
    actual = set_count(dev, count)
    n = 1 if actual <= 0 else actual
    if actual <= 0:
        dev.log.info("  数量调节不可用（体力大概只够 1 次），先按单次扫荡")
    elif n < count:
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
            dev.notify("体力不足，已取消晶石购买（未扣晶石），主线任务跳过")
            raise Skipped("体力不足，已取消购买 AP")
        return "fallback"
    if not dev.tap_img("btn_sweep_ok", timeout=4,
                       attempt_id=attempt_id, safety="consume", event="main_story_sweep"):
        # 确认框已出现，说明使用动作已把待扫荡清单打开。此时不能改走挑战：
        # 第一次点击可能已受理，只是确认按钮晚到；再点挑战会形成第二种消耗。
        dev.count_unknown(name="total")
        shot = dev.dump("story_sweep_confirm_unclicked") if dev.save_on_fail else ""
        raise NotFound("扫荡确认框已出现但未能点击确认，结果未知；"
                       "禁止改走挑战或重复消耗，已停止"
                       + (f"（现场：{shot}）" if shot else ""))
    try:
        state = close_sweep_result(
            dev, timeout=20, attempt_id=f"{attempt_id}:result",
            event="main_story_sweep_result_ok", detail_anchor="btn_story_back",
            team_anchor="btn_story_teams")
    except NotFound:
        dev.count_unknown(name="total")
        raise
    if state != "confirmed":
        # 已有奖励页证据但没抓到确认按钮：消耗很可能已发生，但不能按完整成功
        # 继续补扫。返回 0 会让上层停止并保留未确认数量。
        dev.count_unknown(name="total")
        return 0
    # 协议回执只读核对：M2C_SkipStageBattle.times 是服务器确认的实际扫荡次数，
    # 比「模板确认页面出现」更权威；回执缺失/为 0 时退回模板确认的 n。
    rec, res = protocol_reply(sweep_mark, "story_sweep")
    if rec is not None:
        rb = res.get("readback") or {}
        ptimes = int(rb.get("times") or 0)
        if ptimes > 0:
            if ptimes != n:
                dev.log.warning(f"  协议回执 M2C_SkipStageBattle times={ptimes}，"
                                f"与界面设定 {n} 次不一致，以协议为准")
            else:
                dev.log.info(f"  协议回执 M2C_SkipStageBattle times={ptimes}，确认扫荡成功")
            n = ptimes
    else:
        dev.log.info("  未收到 M2C_SkipStageBattle 协议回执，按模板确认结果计次")
    return n


def challenge_once(dev: Device, attempt_id: str = "") -> None:
    """扫荡券用不了时走挑战：详情页[挑战] → 编队页[挑战] → 战斗 → 结算 → 领奖。

    注意是两级挑战按钮：详情页点一次进编队页，编队页还要再点一次才真正开打
    （编队页右下角红色[挑战]，btn_battle_start）。
    AP 不足时游戏会弹「AP回复」购买框 —— 只点取消、绝不买晶石，然后跳过任务。
    """
    mark = protocol_mark()
    if not dev.tap_img("btn_story_challenge", timeout=6,
                       attempt_id=f"{attempt_id}:detail" if attempt_id else "",
                       safety="consume", event="main_story_challenge_detail"):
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
        dev.notify("体力不足（AP 不够 10），已取消晶石购买，主线任务跳过")
        raise Skipped("体力不足，已取消购买 AP")
    if arrived == "team":
        # 编队页：再点一次[挑战]才真正开打
        dev.log.info("  编队页，点[挑战]开打")
        time.sleep(0.5)
        dev.tap_img("btn_battle_start", timeout=5,
                    attempt_id=f"{attempt_id}:party" if attempt_id else "",
                    safety="consume", event="main_story_challenge_party")
        dev.wait_stable(timeout=4)
    else:
        dev.log.warning("  没进编队页（可能体力不足或直接开打）")
    # 3 波战斗通常 1~2 分钟才出结算页，给足 180 秒（只等 9 秒会误判成失败）
    # 判据用 btn_next_step（Win 结算页右下「下一步」，1.000）；title_result 是另一种结算页样式
    got = False
    proto_start_checked = False
    proto_verify_logged = False
    deadline = time.time() + 180
    while time.time() < deadline:
        dev.check_cancel()
        if not proto_start_checked:
            rec, res = protocol_reply(mark, "story_battle_start")
            if rec is not None:
                proto_start_checked = True
                if res.get("success") is False:
                    name = (res.get("evidence") or {}).get("result_name") or "失败"
                    cancel_ap_refill(dev)
                    dev.log.warning(f"  协议回执 M2C_CreateStageBattle={name}，挑战未开始")
                    if name == "ApError":
                        dev.notify("体力不足（AP 不够 10），已取消晶石购买，主线任务跳过")
                        raise Skipped("体力不足，已取消购买 AP")
                    raise Skipped(f"协议回执 M2C_CreateStageBattle={name}，挑战未开始")
                if res.get("success") is True:
                    dev.log.info("  协议回执 M2C_CreateStageBattle=Success，确认已开战")
        if not proto_verify_logged:
            rec, res = protocol_reply(mark, "story_battle_verify")
            if rec is not None:
                proto_verify_logged = True
                ev = res.get("evidence") or {}
                rb = res.get("readback") or {}
                dev.log.info(
                    "  协议回执 M2C_VerifyStageBattle result=%s 胜利=%s 道具=%s 金币=%s"
                    % (ev.get("result_name"), ev.get("player_win"),
                       rb.get("new_item_count"), rb.get("money")))
        if dev.exists("btn_next_step", 0.90) or dev.exists("title_result", 0.82):
            got = True
            break
        time.sleep(2)
    if not got:
        shot = dev.dump("mainstory_challenge_no_result") if dev.save_on_fail else ""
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
    """在详情页扫荡最多 times 次：一次性把数量调到目标值、确认一次，比分多遍快得多。
    扫荡券不可用则退回逐次挑战。数量调不上去（体力只够 1 次）就按单次扫，
    扫完标记体力见底，别再往后面的关卡白跑。
    """
    want = min(times, counter["limit"] - counter["done"])
    if want <= 0:
        return
    dev.check_cancel()
    dev.log.info(f"  批量扫荡 {want} 次（一次确认）")
    dev.count_attempt(name=objective)
    r = sweep_batch(dev, want, attempt_id=dev.attempt_id(f"story_sweep:{objective}", want))
    if r == "fallback":
        # 券用不了：退回逐次挑战（详情页[挑战] → 编队页[挑战] → 结算）
        dev.log.info("  扫荡券不可用，改用挑战")
        for i in range(want):
            if counter["done"] >= counter["limit"]:
                break
            dev.check_cancel()
            dev.count_attempt(name=objective)
            challenge_once(dev, dev.attempt_id(f"story_fight:{objective}", i))
            counter["done"] += 1
            dev.count_done(name=objective)
            dev.count_done(name="total")
            dev.log.info(f"  已完成 {counter['done']}/{counter['limit']} 次（全局）")
            if not dev.exists("btn_story_teams", 0.82):
                break
    else:
        counter["done"] += r
        dev.count_done(r, objective)
        dev.count_done(r, "total")
        dev.count_quantity(r, known=True, name=objective)
        dev.log.info(f"  已完成 {counter['done']}/{counter['limit']} 次（全局）")
        if r < want:
            counter["exhausted"] = True
            dev.log.info(f"  体力只够 {r} 次，主线先收工")


# ---------------------------------------------------------------- 主任务
def _on_story_detail(dev: Device) -> bool:
    """是否还停在关卡详情页（此时底部是掉落物/返回，不是全局导航栏）。"""
    return (dev.exists("btn_story_teams", 0.82)
            or dev.exists("btn_story_sweep_once", 0.82))


def _finish_home(dev: Device) -> bool:
    """主线收尾：先离开关卡详情页，再直接点底部[首页]。

    12-26 18:25 实跑：详情页底部不是导航栏，旧逻辑直接点 (310,1345) 会命中
    「掉落物·雷格币」打开物品详情弹窗（18:30 实跑踩中）。正确顺序是：
    ① 若还在详情页（有「过关队伍」/「扫荡」按钮），先点一次[返回] → 关卡列表；
    ② 此时底部全局导航栏重新露出，宽松匹配 tab_home（压暗时 ~0.6），
       匹配不到就直接点首页固定位置 (310,1345)；
    ③ 仍未回主页再退回 ensure_home 兜底。
    """
    tab = str(dev.cfg.get("game", {}).get("home_tab", "tab_home"))
    if _on_story_detail(dev):
        dev.log.info("  主线收尾：还在关卡详情页，先点[返回]离开（底部是掉落物不是导航栏）")
        dev.back()
        dev.wait_stable(timeout=2.5)
        if _on_story_detail(dev):
            # 返回键偶尔被吞，重试一次；仍在详情页就绝不在底部乱点
            dev.log.info("  仍停在详情页，再点一次[返回]")
            dev.back()
            dev.wait_stable(timeout=2.5)
            if _on_story_detail(dev):
                dev.log.warning("  两次返回都没离开详情页，改用 ensure_home 兜底")
                return ensure_home(dev)
    if not dev.matcher.has(tab):
        return ensure_home(dev)
    dev.screen(True)
    hit = dev.find(tab, 0.55)
    if hit is not None:
        x, y = hit.cx, hit.cy
        extra = f"（放宽阈值 0.55，相似度={hit.score:.3f}）"
    else:
        x, y = _scale(dev, 310), _scale(dev, 1345)
        extra = "（模板偏暗未命中，直接点首页固定坐标）"
    dev.log.info(f"  主线收尾：直接点底部[首页] @({x},{y}){extra}")
    dev.tap(x, y, safety="safe", event="nav_home", target=tab)
    deadline = time.time() + 10
    while time.time() < deadline:
        dev.check_cancel()
        if is_home(dev):
            return True
        if is_connecting(dev) and not wait_connecting(dev, timeout=15):
            return False
        time.sleep(0.4)
    dev.log.info("  直接点底部[首页]未确认回到主页，改用 ensure_home 兜底")
    return ensure_home(dev)


def job_main_story(dev: Device, opts: dict) -> None:
    diffs = _picked(opts, "diffs", ALL_DIFFS)
    chapter_raw = ""
    vals = opts.get("chapter")
    if isinstance(vals, list) and vals:
        chapter_raw = str(vals[0])
    ch, sec, lv = parse_chapter(chapter_raw)
    spec = CountSpec.from_options(opts, keys=("sweeps",), default=5,
                                  objective="total", cap=99)
    limit = spec.target
    counter = {"done": 0, "limit": limit}
    dev.plan_count(spec, "total")

    dev.log.info(f"  主线：难度 {'/'.join(DIFF_LABEL[d] for d in diffs)} · "
                 f"章节 {ch}-{sec}-{lv} · {spec.describe()}")

    if not enter_story_page(dev):
        raise NotFound("没能进入主线故事页")

    for d in diffs:
        if counter["done"] >= limit or counter.get("exhausted"):
            break
        dev.check_cancel()
        if not set_difficulty(dev, d):
            continue

        if d == "normal":
            targets = [(1, 1, 1)]  # Normal 只打 1-1-1
        else:
            targets = [(ch, sec, lv)]

        for tch, tsec, tlv in targets:
            if counter["done"] >= limit or counter.get("exhausted"):
                break
            dev.check_cancel()
            objective = f"{DIFF_LABEL[d]} {tch}-{tsec}-{tlv}"
            if dev.current_result is not None:
                dev.current_result.set_plan(None, objective)
            dev.log.info(f"    目标：{DIFF_LABEL[d]} {tch}-{tsec}-{tlv}")
            if not select_chapter(dev, tch, d):
                dev.log.warning(f"    选章失败，跳过 {tch}-{tsec}-{tlv}")
                continue
            result = pick_level(dev, tsec, tlv, d, (tch, tsec, tlv))
            if result == "cutscene":
                # Normal 1-1-1 实际是剧情关：SKIP 掉即可（跳过直接回主页）
                dev.log.info("    剧情关，执行 SKIP")
                if skip_cutscene(dev):
                    counter["done"] += 1
                    dev.count_done(name=objective)
                    dev.count_done(name="total")
                    dev.log.info(f"    剧情已跳过 {counter['done']}/{counter['limit']}（全局）")
                else:
                    dev.log.warning("    剧情 SKIP 失败")
                ensure_home(dev)
                continue
            if result != "detail":
                dev.log.warning(f"    关卡没进去，跳过 {tch}-{tsec}-{tlv}")
                dev.back()
                dev.wait_stable(timeout=2)
                continue
            run_detail(dev, limit - counter["done"], counter, objective)
            # 没后续难度了就直接回主页 —— 底部导航亮着时点「首页」一步到位，
            # 比一层层按返回快（ensure_home 自己会先试点首页、点不到才 back）
            if counter["done"] >= limit or counter.get("exhausted"):
                break
            # 挑战路径的[HOME]已经把界面带回主页了，主页再按返回会弹「确认退出游戏」
            if is_home(dev):
                break
            # 还有别的难度要跑 → 退回节点地图接着切难度
            dev.back()
            dev.wait_stable(timeout=2)
            dev.back()
            dev.wait_stable(timeout=2)

    if counter.get("exhausted"):
        dev.count_stop("AP/扫荡券不足或数量无法继续增加，提前收工", "total")
    elif counter["done"] >= limit:
        dev.count_stop(f"达到计划/安全上限 {limit} 次", "total")
    _finish_home(dev)
    dev.log.info(f"  主线任务结束，共执行 {counter['done']} 次")


# ---------------------------------------------------------------- 模板清单
MAIN_STORY_NEEDS = [
    "tab_adventure", "btn_mainstory_entry", "title_mainstory", "label_chapter", "label_chapter_normal",
    "chapter_01_normal",
    "btn_diff_normal", "btn_diff_hard", "chapter_all_star",
    "card_story_get", "level_1_1_1", "card_story_cutscene",
    "btn_story_menu", "btn_story_skip", "dlg_story_skip", "btn_story_skip_yes",
    "btn_story_teams", "btn_story_sweep_once", "btn_sweep_reset", "btn_sweep_plus",
    "btn_story_back", "btn_story_challenge", "btn_battle_start",
    "dlg_sweep_confirm", "btn_sweep_ok", "title_gift_relic", "btn_gift_ok_relic",
    "tab_home",
    "btn_ad_close", "ad_buy", "ad_ap_low",
    "title_ap_refill", "btn_ap_refill_cancel", "btn_loot_home", "battle_hud",
    "title_result", "btn_next_step", "title_reward", "btn_release", "btn_close_reward",
] + [f"chapter_row_{c:02d}_hard" for c in range(1, MAX_KNOWN_CHAPTER + 1)]
