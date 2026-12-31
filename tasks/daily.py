"""日常任务定义 —— 双穹幻想 Burst

这里放「内置任务」：逻辑比较复杂、用代码写更清楚的那些。
简单任务不用写代码 —— 用 GUI 里的「录制」直接生成 tasks/recipes/*.yaml。

加新任务的两种方式：
  A. 录制（推荐）：GUI 点「+ 新建任务」→ 照着走一遍 → 保存
  B. 写代码：照 job_stamina 的样子写函数，再追加到 JOBS
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Callable

from core.device import Cancelled, Device, NotFound, Skipped
from core.flows import close_popups, dismiss_ads, ensure_home, enter_tokuten  # noqa: F401  （外部还会用到）
from core.shadow import protocol_mark, protocol_reply
from .dispatch import DISPATCH_NEEDS, job_dispatch
from .market import MARKET_NEEDS, job_market_free
from .mail import MAIL_NEEDS, SKIP_COUPON_OPTION, job_mail
from .paladin import NEEDS as PALADIN_NEEDS, job_paladin_gift
from .rescue import (
    AID_NEEDS, DIFF_OPTION, ELEMENT_OPTION, JOIN_TIMEOUT_OPTION, ROUND_OPTION,
    REFRESH_WAIT_OPTION, START_NEEDS, TIMES_OPTION, job_rescue_aid, job_rescue_start,
)
from .ruins import (
    ABIL_OPTION, ATTR_OPTION, DIFF_OPTION as RUINS_DIFF_OPTION,
    RUINS_NEEDS, RUINS_OPTION, SWEEP_OPTION, job_ruins,
)
from .main_story import (
    CHAPTER_OPTION, DIFF_OPTION as STORY_DIFF_OPTION,
    MAIN_STORY_NEEDS, SWEEP_OPTION as STORY_SWEEP_OPTION, job_main_story,
)
from .labyrinth import (
    DIFF_OPTION as MAZE_DIFF_OPTION, NEEDS as MAZE_NEEDS,
    TARGET_OPTION as MAZE_TARGET_OPTION, BUFF_OPTION as MAZE_BUFF_OPTION,
    MODE_OPTION as MAZE_MODE_OPTION,
    RETRY_OPTION as MAZE_RETRY_OPTION, job_labyrinth,
)
from .login import job_login_bonus, login_needs
from .summon import NEEDS as SUMMON_NEEDS, job_free_summon
from .task_reward import NEEDS as TASK_REWARD_NEEDS, job_task_reward
from .yicezhan import COUNT_OPTION as YICE_COUNT_OPTION, NEEDS as YICE_NEEDS, job_yice

# 主页锚点：特典按钮只在主页出现，用来判断"我现在是不是在主页"
# 别用底部导航栏当锚点 —— 底部导航在特典页/记录页也都存在，判不出来
HOME = "btn_tokuten"

# 连续这么多个任务都失败，就判定游戏卡住了，停止后面的任务（不是崩，是止损）
CONSECUTIVE_FAIL_LIMIT = 3


@dataclass
class Job:
    key: str
    name: str
    # 带选项的任务 fn 收两个参数 (dev, opts)，opts 是 {选项key: [值, ...]}
    fn: Callable[..., None]
    needs: list[str] = field(default_factory=list)
    desc: str = ""
    source: str = "code"     # code | recipe
    path: str = ""           # recipe 任务的 yaml 路径
    enabled: bool = True
    # 执行前要让用户勾的东西（属性、难度之类）。空表 = 没得选，直接跑。
    options: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        # 只有显式声明 count_mode 的数值项才是“任务次数”。像迷宫重刷上限
        # 虽然也是 number，但不是挑战次数，不能追加最大/最少模式。
        extra: list[dict] = []
        for opt in self.options:
            if opt.get("type") != "number" or not opt.get("count_mode"):
                continue
            key = f"{opt['key']}_mode"
            if any(o.get("key") == key for o in self.options):
                continue
            extra.append({
                "key": key,
                "label": "次数方式",
                "single": True,
                "default": [str(opt.get("default_mode") or "fixed")],
                "show_when": opt.get("show_when"),
                "hint": "指定=尝试 N 次；最大=持续到目标/资源耗尽，数值是安全上限；"
                        "最少=先完成 N 次，达到后允许安全收尾。不会自动购买体力或次数。",
                "choices": [
                    {"v": "fixed", "label": "指定"},
                    {"v": "max", "label": "最大可用"},
                    {"v": "min", "label": "最少"},
                ],
            })
        self.options = [*self.options, *extra]

    @property
    def deletable(self) -> bool:
        return self.source == "recipe"

    @property
    def has_options(self) -> bool:
        return bool(self.options)


# ---------------------------------------------------------------- 缩放 100%
def job_zoom_100(dev: Device) -> None:
    """把网页缩放拨到 100%，并重新对齐画面（日常第一步）。

    缩放是浏览器进程级的快捷键，只能发系统按键（会抢一下前台 1~2 秒），所以
    单独做成一个任务、放在最前面：确认画面尺寸对了，后面所有截图识别才准。
    dev.s 是 GameSession，zoom_and_settle 和面板「缩放100%」按钮是同一套逻辑。
    """
    s = getattr(dev, "s", None)
    if s is None or not hasattr(s, "zoom_and_settle"):
        dev.log.warning("  当前入口不支持缩放任务（命令行/旧版服务端），跳过")
        return
    dev.log.info("  把网页缩放拨到 100%（会抢一下前台）…")
    r = s.zoom_and_settle()
    if not r.get("ok"):
        # 缩放没成功不抛错：可能本来就是 100%（zoom_to_100 会返回 moved=False），
        # 也可能窗口没拿到焦点。后面任务照跑，交给用户看日志决定。
        dev.log.warning("  缩放没成功：" + (r.get("hint") or "未知原因") + "，继续后面的任务")
        return
    dev.log.info("  已缩放到 100% 并重新对齐画面")


# ---------------------------------------------------------------- 体力领取
def job_stamina(dev: Device) -> None:
    """领取 AP（特典 → AP 领取 → 一并领取）。

    幂等：今天领过了再跑一次也不会出错 —— 点「一并领取」不会有"回复成功"提示，
    代码按"今日已领取"处理，直接关掉弹窗回主页。
    """
    if not ensure_home(dev):
        raise NotFound("回不到主页，可能卡在某个弹窗里")

    dev.log.info("  进入特典")
    if not enter_tokuten(dev):
        raise NotFound("主页没找到 [特典] 按钮")

    if dev.current_result is not None:
        # 没有回复弹窗时无法区分“今天已领”和“提示未出现”，不设 0/1 欠额。
        dev.current_result.set_plan(None, "stamina")
    dev.log.info("  打开 AP 领取")
    if not dev.tap_img("card_ap_claim", timeout=8):
        raise NotFound("特典页没找到 [AP 领取] 卡片")
    dev.wait_stable(timeout=8)

    # 到了领取弹窗就该看到「一并领取」；看不到说明页面没打开
    if not dev.exists("btn_claim_all", threshold=0.82):
        dev.log.warning("  没进到领取弹窗，退回主页")
        ensure_home(dev)
        return

    dev.count_attempt(name="stamina")
    claim_mark = protocol_mark()
    dev.tap_img("btn_claim_all", timeout=4, threshold=0.82,
                attempt_id=dev.attempt_id("stamina_claim", "once"),
                safety="consume", event="stamina_claim_all")

    # 领到了会弹「AP回复 / 已回复AP」；都领过则什么都不弹。协议只读旁听
    # M2C_GetActivityDailyAp / M2C_FreeApRecovery / M2C_ApRecovery：
    # Success 才算领取成功；AlreadyGet/AlreadyRecovery/ApMax 属于今天已领；
    # 协议流不可用时退回原来的弹窗提示判断。
    proto_rec = None
    proto_res = None
    dlg_seen = False
    recovered = False
    deadline = time.time() + 6
    while time.time() < deadline:
        dev.check_cancel()
        proto_rec, proto_res = protocol_reply(claim_mark, "stamina_claim")
        dlg_seen = dlg_seen or dev.exists("dlg_ap_recovered", 0.85)
        if proto_rec is not None or dlg_seen:
            break
        time.sleep(0.25)

    if proto_rec is not None:
        ev = proto_res.get("evidence") or {}
        name = ev.get("result_name") or ""
        if proto_res.get("success") is True:
            dev.log.info(
                f"  协议回执 {proto_rec.get('type')}=Success：AP+{ev.get('get_ap', 0)} "
                f"BP+{ev.get('get_bp', 0)} 回复数={ev.get('recovery_num', 0)}")
            dev.count_done(name="stamina")
            recovered = True
            dev.tap_img("btn_ap_confirm", timeout=3,
                        attempt_id=dev.attempt_id("stamina_result_ok", "once"),
                        safety="consume", event="stamina_recovered_ok")
        elif name in ("AlreadyGet", "AlreadyRecovery", "ApMax", "NoReward", "CantGet"):
            dev.log.info(f"  协议回执 {proto_rec.get('type')}={name}，今天已领/无奖励可领")
            dev.count_stop(f"协议回执 {name}（今天已领取/无奖励）", "stamina")
        else:
            dev.log.warning(f"  协议回执 {proto_rec.get('type')}={name or '失败'}，领取未成功")
            dev.count_stop(f"协议回执 {name or '失败'}，未领取到 AP", "stamina")
    elif dlg_seen:
        dev.log.info("  ✓ AP 回复成功（画面提示；协议回执未到）")
        dev.tap_img("btn_ap_confirm", timeout=4,
                    attempt_id=dev.attempt_id("stamina_result_ok", "once"),
                    safety="consume", event="stamina_recovered_ok")
        dev.count_done(name="stamina")
        recovered = True
    else:
        dev.count_stop("未出现 AP 回复提示且无协议回执（可能已领取，需以游戏内 AP 到账为准）",
                       "stamina")
        dev.log.info("  没有出现回复提示，按可能已领取处理，不重复点击")

    # 关掉弹窗，最多试 4 轮：先点「关闭」，点不到就按返回
    for _ in range(4):
        if dev.tap_img("btn_claim_close", timeout=2):
            dev.wait_stable(timeout=5)
            break
        dev.back()
        dev.wait_stable(timeout=4)

    if ensure_home(dev):
        dev.log.info("  已返回主页")
    else:
        dev.log.warning("  没能确认回到主页")
        if not recovered:
            raise NotFound("AP 领取后未能确认返回主页")
    if not recovered:
        raise Skipped("没有出现 AP 回复提示：未到领取时间或今天已领取，未重复点击")


# ---------------------------------------------------------------- 任务表
JOBS: list[Job] = [
    Job(
        "zoom_100",
        "缩放100%",
        job_zoom_100,
        desc="第一步：把网页缩放拨到 100% 并重新对齐画面（会抢一下前台 1~2 秒）",
    ),
    # 「游戏登录」：原先是录制任务 tasks/recipes/task_23.yaml（逐帧死记 14 步模板）。
    # 2026-12-26 07:13 活动登录奖励 GET 盖章页一弹出来，第 4 步模板等不到 →
    # 整个任务「结果未知」还连累后面。改成内置的「认意图」清弹窗逻辑
    # （tasks/login.py）：看到 NEXT 点 NEXT、看到关闭点关闭、看到活动登录奖励页
    # 点一下继续，直到认出主页；已经在主页则秒过。key 仍叫 task_23，
    # 用户已勾选的 selection.json / order.json 不用改；录制版 yaml 会被同名 key 跳过。
    Job(
        "task_23",
        "游戏登录",
        job_login_bonus,
        needs=login_needs(),
        desc="标题页点 GAME START → 清掉登录奖励/活动/公告等启动弹窗 → 回主页；已在主页则直接跳过",
    ),
    Job(
        "stamina",
        "体力领取",
        job_stamina,
        needs=[
            "btn_tokuten", "card_ap_claim", "btn_claim_all",
            "dlg_ap_recovered", "btn_ap_confirm", "btn_claim_close", "tab_home",
        ],
        desc="特典页领取每天的 AP，重复运行不会出错",
    ),
    Job(
        "dispatch",
        "派遣领取",
        job_dispatch,
        needs=DISPATCH_NEEDS,
        desc="特典 → 派遣，领已归来的奖励并用同队伍再派一轮；没归来就跳过",
    ),
    Job(
        "market_free",
        "市场免费礼物",
        job_market_free,
        needs=MARKET_NEEDS,
        desc="商店 → 市场 → 期间限定，领每天的免费礼物；领过就跳过",
    ),
    Job(
        "paladin_gift",
        "圣骑士送羁绊礼物",
        job_paladin_gift,
        needs=PALADIN_NEEDS,
        desc="圣骑士 → 带感叹号的角色 → 羁绊，只送糖果；遇到要送花的角色就换下一个，"
             "最多试 6 个，都不行则跳过并提示",
    ),
    Job(
        "rescue_aid",
        "救援战·援助",
        job_rescue_aid,
        needs=AID_NEEDS,
        desc="参加别人的救援战：清单里挑一场，默认队伍打完领奖；可设次数连打",
        options=[ELEMENT_OPTION, DIFF_OPTION, TIMES_OPTION,
                 REFRESH_WAIT_OPTION, JOIN_TIMEOUT_OPTION],
    ),
    Job(
        "rescue_start",
        "救援战·发起",
        job_rescue_start,
        needs=START_NEEDS,
        desc="自己发起救援战：冒险 → 特殊关卡 → 救援战，打完领奖；可开自动周回连打",
        options=[ELEMENT_OPTION, DIFF_OPTION, ROUND_OPTION],
    ),
    Job(
        "ruins",
        "遗迹关卡",
        job_ruins,
        needs=RUINS_NEEDS,
        desc="冒险 → 遗迹，五种遗迹×属性/能力×难度多选，扫荡券优先，体力不足跳过",
        options=[RUINS_OPTION, ATTR_OPTION, ABIL_OPTION, RUINS_DIFF_OPTION, SWEEP_OPTION],
    ),
    Job(
        "main_story",
        "主线冒险",
        job_main_story,
        needs=MAIN_STORY_NEEDS,
        desc="冒险 → 主线故事，Normal(1-1-1)/Hard(填章节如16-3-3)，扫荡券优先，体力不足跳过",
        options=[STORY_DIFF_OPTION, CHAPTER_OPTION, STORY_SWEEP_OPTION],
    ),
    Job(
        "free_summon",
        "免费召唤",
        job_free_summon,
        needs=SUMMON_NEEDS,
        desc="召唤 → LIST，带感叹号的卡池逐个点进去抽掉每天一次的免费抽，抽完回主页",
    ),
    Job(
        "labyrinth",
        "迷宫挑战",
        job_labyrinth,
        needs=MAZE_NEEDS,
        desc="冒险→特殊关卡→迷宫。方式二选一：跳过=点SKIP白嫖(十几秒)；"
             "手动=从左到右开门找指定王，匹配上才开打，逐层逐房打完到通关回主页。"
             "游戏每天只给一次，所以合并成一个任务。默认 手动+骑士王+Hard",
        options=[MAZE_MODE_OPTION, MAZE_TARGET_OPTION, MAZE_DIFF_OPTION,
                 MAZE_BUFF_OPTION, MAZE_RETRY_OPTION],
    ),
    Job(
        "yicezhan",
        "异策战",
        job_yice,
        needs=YICE_NEEDS,
        options=[YICE_COUNT_OPTION],
        desc="冒险 → 期间限定 → 异策战，默认清空带感叹号的 BOSS（第一场真打，之后 SKIP），回主页",
    ),
    Job(
        "mail",
        "领取信件",
        job_mail,
        needs=MAIL_NEEDS,
        options=[SKIP_COUPON_OPTION],
        desc="主页 → 信件。默认底部全部领取（超 100 封自动续轮）；勾选「不领折扣券」"
             "则逐封点开领取，按固定「打折券」字样/票券 OFF 图标跳过 10%~40% 折扣券，"
             "每封以 M2C_RewardMail / M2C_GetMailItem 回执确认，协议仍有未领未识别会报未知",
    ),
    Job(
        "任务奖励领取",
        "每日任务奖励领取",
        job_task_reward,
        needs=TASK_REWARD_NEEDS,
        desc="任务页 →「全部领取」→ 确认，循环领到按钮灰显为止（每天批次 1~6 不定），"
             "领完回主页；当天已领过则跳过，不误判失败",
        source="code",
    ),
]


def run_jobs(
    dev: Device,
    jobs: list[Job],
    on_job: Callable[[int, int, Job], None] | None = None,
    on_result: Callable[[Job, str, str], None] | None = None,
    opts_map: dict[str, dict] | None = None,
    on_summary: Callable[[object], None] | None = None,
) -> tuple[int, int]:
    """按顺序执行，并记录每个任务的次数、部分完成与未知动作。

    on_result 状态：ok / partial / fail / skip / unknown。
    partial 和 skip 都不计入连续失败；unknown 按需要人工介入的失败处理。
    返回值仍保持旧接口 ``(ok, fail)``，其中 ok 包含 partial，fail 包含 unknown。
    """
    from core.counts import RunSummary, TaskResult

    ok = fail = 0
    streak = 0
    opts_map = opts_map or {}
    summary = RunSummary()
    dev.run_summary = summary

    def emit_summary() -> None:
        dev.last_run_summary = summary
        try:
            dev.log.info(summary.text())
        except Exception:
            pass
        if on_summary:
            on_summary(summary)

    try:
        for i, job in enumerate(jobs, 1):
            dev.check_cancel()
            dev.log.info(f"[{i}/{len(jobs)}] {job.name}")
            dismiss_ads(dev)
            if on_job:
                on_job(i, len(jobs), job)
            result = TaskResult(job_key=job.key, job_name=job.name)
            dev.begin_job_result(result)
            summary.add(result)
            state, msg = "ok", ""
            try:
                if job.has_options:
                    job.fn(dev, opts_map.get(job.key) or {})
                else:
                    job.fn(dev)
                state = result.finalize("ok")
                if state == "partial":
                    msg = result.count_text()
                    dev.log.warning(f"  部分完成：{msg}")
                elif state == "unknown":
                    msg = result.count_text()
                    dev.log.warning(f"  结果未知：{msg}")
                else:
                    dev.log.info("  完成")
            except Cancelled:
                result.finalize("skip", "用户停止")
                raise
            except Skipped as e:
                msg = str(e) or "跳过"
                state = result.finalize("skip", msg)
                if state == "partial":
                    msg = result.count_text() + f"；{e}"
                    dev.log.warning(f"  部分完成：{msg}")
                else:
                    dev.log.info(f"  跳过：{e}")
                try:
                    ensure_home(dev)
                except Cancelled:
                    raise
                except Exception:
                    pass
            except NotFound as e:
                msg = str(e)
                state = result.finalize("fail", msg)
                if state == "partial":
                    msg = result.count_text() + f"；{e}"
                    dev.log.warning(f"  部分完成：{msg}")
                else:
                    dev.log.warning(f"  失败：{e}")
                try:
                    ensure_home(dev)
                except Cancelled:
                    raise
                except Exception:
                    pass
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                state = result.finalize("fail", msg)
                if state == "partial":
                    dev.log.warning(f"  部分完成：{result.count_text()}；{e}")
                else:
                    dev.log.error(f"  异常：{type(e).__name__}: {e}")

            if state in ("unknown", "fail"):
                # 已发出的消耗动作结果不明，不能当成普通跳过继续冲下一个任务。
                fail += 1
                streak += 1
            elif state in ("ok", "partial", "skip"):
                ok += 1 if state in ("ok", "partial") else 0
                streak = 0

            if result.count_text() and state not in ("fail",):
                dev.log.info(f"  统计：{result.count_text()}")
            if on_result:
                on_result(job, state, msg)

            if streak >= CONSECUTIVE_FAIL_LIMIT:
                msg = f"连续 {streak} 个任务失败，游戏可能卡住了（加载动画/弹窗）"
                dev.log.error(f"  {msg}，后面的任务先不跑")
                dev.notify(f"{msg}，已停下，麻烦看一眼游戏画面")
                summary.aborted_reason = msg
                if on_result:
                    for rest in jobs[i:]:
                        pending = TaskResult(job_key=rest.key, job_name=rest.name,
                                             status="skip", message="未执行：前面连续失败已中止")
                        summary.add(pending)
                        on_result(rest, "skip", pending.message)
                break
    except Cancelled:
        summary.stopped = True
        for rest in jobs[len(summary.results):]:
            pending = TaskResult(job_key=rest.key, job_name=rest.name,
                                 status="skip", message="未执行：用户停止")
            summary.add(pending)
        raise
    finally:
        emit_summary()
    return ok, fail
