"""声明式任务：一串 YAML 步骤。

这是「录制」能成立的前提 —— 录制器产出的就是这个格式，加新功能不用写 Python。

文件放在 tasks/recipes/*.yaml，格式：

    key: mail                   # 唯一标识，英文
    name: 领取邮件               # 界面显示的名字
    desc: 主页 → 信件 → 一键领取 → 关闭
    steps:
      - note: 进入信件
      - tap_img: btn_mail       # 找到按钮就点
        timeout: 8
      - wait_stable: 6          # 等画面加载完
      - tap_img: btn_claim_all
        optional: true          # 找不到不报错，跳过继续
      - back
      - home                    # 回主页

所有命令（每条步骤只能用一个）：

  动作类
    home                     回主页
    back                     按返回键
    tap_img: 模板名           找图 → 点中心
    tap_img: {target: 模板名, offset: [dx,dy], region: [x1,y1,x2,y2]}
                             offset  找到之后按偏移点（比如点在图标旁边）
                             region  只在这块屏幕区域内找 —— 列表里有一堆长得
                                     一样的图标时，用它避开点不到的边角位置
    tap_xy: [x, y]           直接点坐标（坐标按模板基准分辨率写）
    swipe: [x1,y1,x2,y2]     滑动
    scroll: down|up          屏幕中部滚动

  等待类
    wait: 模板名              等它出现，超时算失败
    wait_any: [a, b]         等其中任意一个出现
    wait_stable: 秒           等画面停止变化
    sleep: 秒                 死等
    wait_battle: {timeout: 600, grace: 30}
                             等这场战斗打完：先最多 grace 秒等战斗 HUD 出来，
                             再等它连续几秒消失。录制时「点完挑战 → 手打一场
                             → 点关闭」中间的等待录不进去，就靠它补。

  组织类
    repeat: {times: 3, steps: [...]}     循环
    if: 模板名 {then: [...], else: [...]} 条件分支
    if: {target: 模板名, timeout: 3, then: [...], else: [...]}
                             timeout 可选：先等它最多这么多秒再判断。
                             用来判断「这个按钮今天在不在」——比如竞技场的
                             「领取」按钮，没东西可领时游戏直接把它变灰/藏起来，
                             等 3 秒还认不出来就走 else 跳过。
    if_red: {region: [x1,y1,x2,y2], min: 0.08, then: [...], else: [...]}
                             区域内红色像素占比够不够 —— 专门用来判断
                             「图标上有没有红色数字角标」。角标里的数字会变，
                             做模板只认得出某一个数字，看颜色才稳。
    gift_ok                  关掉「礼物 / 已领取下列物品」模态弹窗（点底部确认，
                             有几层点几层）。领奖类弹窗比点击晚一两秒才渲染，
                             所以默认先等 3 秒；wait / rounds 可调。
    note: 文字                            往日志里写一行

  协议证据（仅 protocol_evidence: on 生效；shadow/off 自动跳过、零决策影响）
    protocol_mark: 名字                   在点击前记下只读协议流游标
    protocol_check: {mark: 名字, action: 动作名, wait: 秒, fail_fast: true}
                             点击后只读核对对应下行回执并打日志；无回执/无流
                             回退模板路径；fail_fast 时失败枚举判 Skipped
    tap_img 也可直接带 protocol_action / protocol_wait / protocol_retries /
    fallback_confirm：点击前记游标、点击后等对应下行回执作为是否生效的判据；
    无回执且按钮仍在时安全重重点一次；off/shadow 下走 fallback_confirm 旧模板路径。
    这样协议回执是动作的「请求-响应确认」，而不仅是事后日志。

  通用可选参数（任何步骤都能加）
    optional: true           失败就跳过，不中断任务
    timeout: 秒               覆盖默认超时
    threshold: 0.9            覆盖默认匹配阈值
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import flows
from .actions import can_retap, classify
from .device import Device, NotFound, Skipped


@dataclass
class Step:
    op: str
    args: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        val = self.args.get("target", self.args.get("value", ""))
        extra = ""
        if self.args.get("optional"):
            extra = " (可选)"
        return f"{self.op} {val}{extra}".strip()


def _v(a: dict, key: str = "target", default=None):
    """取参数：先看指定 key，再退回通用 value。"""
    if key in a:
        return a[key]
    return a.get("value", default)


def parse_steps(raw: list) -> list[Step]:
    steps: list[Step] = []
    for item in raw or []:
        if isinstance(item, str):
            steps.append(Step(item.strip(), {}))
            continue
        if not isinstance(item, dict):
            raise ValueError(f"看不懂的步骤：{item!r}")
        if "op" in item:
            args = {k: v for k, v in item.items() if k != "op"}
            steps.append(Step(str(item["op"]), args))
            continue
        op, val = next(iter(item.items()))
        # 兄弟键（timeout / threshold / optional …）要一并带上，
        # 否则 `- wait: xxx` 下面再写 `threshold: 0.9` 会被悄悄丢掉。
        extra = {k: v for k, v in item.items() if k != op}
        if isinstance(val, dict):
            args = dict(val)
        elif val is None:
            args = {}
        else:
            args = {"value": val}
        args.update(extra)
        steps.append(Step(str(op), args))
    return steps


def collect_needs(steps: list[Step]) -> list[str]:
    """提取这段步骤依赖的模板名，启动前统一检查。"""
    needs: list[str] = []
    for st in steps:
        if st.op in ("tap_img", "wait"):
            name = _v(st.args, "target")
            if isinstance(name, str) and name and name not in needs:
                needs.append(name)
        elif st.op == "skip_if_absent":
            for name in (_v(st.args, "target"), st.args.get("page")):
                if isinstance(name, str) and name and name not in needs:
                    needs.append(name)
        elif st.op == "wait_any":
            for n in _v(st.args, "target") or []:
                if n not in needs:
                    needs.append(n)
        elif st.op == "repeat":
            for n in collect_needs(parse_steps(st.args.get("steps", []))):
                if n not in needs:
                    needs.append(n)
        elif st.op == "if":
            cond = _v(st.args, "target")
            if isinstance(cond, str) and cond and cond not in needs:
                needs.append(cond)
            for key in ("then", "else"):
                for n in collect_needs(parse_steps(st.args.get(key, []))):
                    if n not in needs:
                        needs.append(n)
        elif st.op == "if_red":
            for key in ("then", "else"):
                for n in collect_needs(parse_steps(st.args.get(key, []))):
                    if n not in needs:
                        needs.append(n)
    return needs


# ---------------------------------------------------------------- 执行
def exec_steps(dev: Device, steps: list[Step], log, depth: int = 0,
               scope: str = "", state: dict[str, Any] | None = None) -> None:
    """按顺序执行一组步骤。

    某一步「等不到东西」时，先看一眼**上一步点的那个按钮还在不在**：
    还在 = 那一下被游戏吞了（弹窗是「由小放大」弹进来的，动画那零点几秒里的
    点击不生效；录制的脚本一步接一步跑得很快，很容易正好撞上，用户看到的就是
    「点太快，第一次没关闭弹窗」）。这种情况重点一次上一步，再重试本步，
    最多两轮。按钮已经不在了就不乱点 —— 说明点击是生效的，只是下一页慢。
    """
    pad = "  " * (depth + 1)
    if state is None:
        state = {"marks": {}}
    retries: dict[int, int] = {}
    i = 0
    while i < len(steps):
        dev.check_cancel()
        st = steps[i]
        head = f"{pad}{i + 1:02d}."
        try:
            _exec_one(dev, st, log, head, depth, scope, state)
        except NotFound as e:
            if st.args.get("optional"):
                log.warning(f"{head} {st} 跳过 —— {e}")
                i += 1
                continue
            # 网络请求/渲染未完成时，找不到目标不等于上一步点击被吞，更不能
            # 据此重点消耗按钮。CONNECTING 消失后重试同一步，不消耗 retap 额度。
            try:
                if flows.is_connecting(dev):
                    if not flows.wait_connecting(dev, timeout=90):
                        dev.count_unknown()
                        dev.count_stop(f"等待 {st} 时 CONNECTING 超时")
                        raise NotFound(f"{st} 等待期间 CONNECTING 超时，结果未知") from e
                    log.warning(f"{head} CONNECTING 已结束，重试当前步骤")
                    continue
            except NotFound:
                raise
            except Exception:
                pass
            # 上一步点了「出击」进战斗、战斗还没打完 → 等它打完再重试本步。
            # 必须先于「重点上一步」：战斗中如果去重点上一步的出击按钮，
            # 有可能重复消费次数/体力。只在确实看到 battle_hud 时才等。
            if i > 0 and retries.get(f"battle{i}", 0) < 1 and _in_battle_now(dev):
                retries[f"battle{i}"] = 1
                if _wait_recorded_battle(dev, log):
                    log.warning(f"{head} 上一步进了战斗，已等它打完 → 重试本步")
                    continue
            # 先处理挡住目标页的已知模态框。只处理一次，避免和后续安全重试
            # 形成无限循环；无法识别的页面仍走失败现场，不盲目返回/点击。
            if retries.get(f"overlay{i}", 0) < 1:
                try:
                    from .ui_state import handle_global_overlay
                    action = handle_global_overlay(dev, wait=0.0)
                except Exception:
                    action = None
                if action and action != "battle":
                    retries[f"overlay{i}"] = 1
                    log.warning(f"{head} 等待时发现遮挡 [{action}]，已优先处理 → 重试本步")
                    continue
            prev = steps[i - 1] if i > 0 else None
            if (i > 0 and retries.get(i, 0) < 1 and prev is not None
                    and _retap_prev(dev, prev, log, pad)):
                retries[i] = retries.get(i, 0) + 1
                log.warning(f"{head} {st} 没等到，安全重试上一步后再试（第 {retries[i]} 次）")
                continue
            if prev is not None and prev.op == "tap_img":
                prev_name = _v(prev.args)
                if not can_retap(prev_name, prev.args.get("safety"),
                                str(prev.args.get("event", ""))):
                    dev.count_unknown()
                    dev.count_stop(f"上一消耗/未知动作 [{prev_name}] 后等待 {st} 超时")
                    log.warning(f"{head} 不再重点上一步 [{prev_name}]：消耗/未知动作"
                                "结果未确认，避免重复消费；请检查当前页面")
            raise
        i += 1


def _in_battle_now(dev) -> bool:
    """当前是否正停在战斗画面。统一走 flows.in_battle —— 认 WAVE 和 TIME
    两种 HUD（不同活动样式不同），别在这里另写一套判定漏掉某一种。"""
    try:
        dev.screen(True)
        return flows.in_battle(dev)
    except Exception:
        return False


def _wait_recorded_battle(dev: Device, log=None) -> bool:
    """当前在战斗中：等到它打完。返回是否确实等过。

    只在确实看到战斗 HUD 时被调用，战斗中按返回键会弹游戏菜单，所以只等不点。
    战斗时长跨度很大：快的几秒，慢的三五分钟（限时战斗/高难度），所以上限给
    10 分钟，且只要 HUD 还在就一直等 —— 绝不因为「等太久」提前放弃去乱点，
    否则会停在战斗中或结算页上，后面全部连锁失败。
    """
    def say(msg):
        if log is not None:
            log.info("  " + msg)

    say("录制步骤触发了一场战斗，等它打完（最长 10 分钟）…")
    # 判定交给 flows.battle_over：必须连续几秒看不到 HUD 才算打完。
    # 以前这里是一帧没认到就 break —— 必杀演出盖住 HUD 的那一帧会让它
    # 以为战斗结束了，接着就在战斗中重试下一步/按返回，12-03 就是这么崩的。
    finished = flows.battle_over(dev, hold=flows.BATTLE_QUIET_HOLD, timeout=590.0)
    # 打完后结算页可能晚几秒渲染。给 6 秒缓冲（期间画面可能一直在动，
    # wait_stable 会提前返回），确保下一步的「关闭」模板能找到，而不是又超时。
    if finished:
        dev.wait_stable(timeout=6)
        _end = time.time() + 3.0   # 固定短等：战斗→结算转场时画面常是静止的
        while time.time() < _end:
            dev.check_cancel()     # 这 3 秒里点停止也要能立刻停
            time.sleep(min(0.2, max(0.0, _end - time.time())))
        say("  战斗结束，继续后面的录制步骤")
    else:
        if log is not None:
            log.warning("  战斗等了 10 分钟还没结束，继续后续步骤（可能失败，请看现场）")
        dev.dump("recorded_battle_timeout")
    return True


def _settle_after_tap(dev: Device, seconds: float = 0.45) -> None:
    """点完之后多给界面一点时间把弹窗弹完/把页面翻过去。

    Device.tap 自带 0.55~1.1s 的随机间隔，但录制脚本是「找到就点、点完立刻找下一个」，
    弹窗的小幅放大动画还没结束就发下一步，游戏会把那一下吞掉。这里再补一小段
    可被打断的等待；长脚本每步多半零点四秒，比事后重试省时间。

    「录制时手动等了一场战斗、等待没被录进去」的情况由 exec_steps 在下一步
    等不到按钮时处理（见那里对 _wait_recorded_battle 的调用），不在每步都检测，
    避免普通步骤被检测拖慢。
    """
    end = time.time() + max(0.0, seconds)
    while time.time() < end:
        dev.check_cancel()
        time.sleep(min(0.15, max(0.0, end - time.time())))
    dev.invalidate()


def _retap_prev(dev: Device, prev: Step, log, pad: str) -> bool:
    """上一步点空了就再点一次（只在「目标按钮还在屏幕上」时才动手）。

    只认 tap_img：它有明确目标，能验证点击有没有生效。
    tap_xy 只是坐标，看不出点没点中，盲点可能重复消费（比如又买一次），所以不碰。
    """
    if prev.op != "tap_img":
        return False
    name = _v(prev.args)
    if not isinstance(name, str) or not name or not dev.matcher.has(name):
        return False
    # 消耗/领取/捐赠确认即使按钮还在，也不能由录制引擎自动重点。
    # 按钮仍在可能意味着第一次点击已受理但结果弹窗晚到，重复点击会二次消费。
    if not can_retap(name, prev.args.get("safety"), str(prev.args.get("event", ""))):
        return False
    th = prev.args.get("threshold")
    region = prev.args.get("region")
    box = None
    if region and len(region) >= 4:
        x1, y1, x2, y2 = (int(v) for v in region[:4])
        box = (x1, y1, max(1, x2 - x1), max(1, y2 - y1))
    m = dev.matcher.find(dev.screen(True), name, th, region=box)
    if m is None:
        return False
    off = prev.args.get("offset") or (0, 0)
    x, y = int(m.cx) + int(off[0]), int(m.cy) + int(off[1])
    log.warning(f"{pad}  上一步 [{name}] 还在画面上（点空了）→ 重点一次 @({x},{y})")
    dev.tap(x, y)
    dev.wait_stable(timeout=2.5)
    return True


def _find_in_region(dev: Device, name: str, region, timeout: float,
                    threshold) -> tuple[int, int, float]:
    """只在屏幕的一块区域里找模板，返回 (cx, cy, 相似度)。

    列表页常有几十个一模一样的图标（比如「可送礼」的感叹号），全屏找会命中
    边角那种点不到的位置。圈定区域既能避开它们，也能少算一大块像素。
    """
    x1, y1, x2, y2 = (int(v) for v in region)
    box = (x1, y1, max(1, x2 - x1), max(1, y2 - y1))
    deadline = time.time() + max(0.1, timeout)
    while True:
        dev.check_cancel()
        screen = dev.screen(True)
        # 一定要把「整屏」交给 matcher，region 只作为参数传下去。
        # 自己先裁好再传会踩坑：模板缩放是按传入画面的宽度算的，
        # 传 1960 宽的裁剪块，模板会被缩成 0.76 倍，永远匹配不上。
        m = dev.matcher.find(screen, name, threshold, region=box)
        if m is not None:
            return m.cx, m.cy, m.score
        if time.time() >= deadline:
            raise NotFound(f"区域内没找到 [{name}]：{region}")
        time.sleep(0.25)


def _protocol_gate_after_tap(dev: Device, name: str, a: dict, mark, action: str,
                            log, head: str, retry_tap) -> None:
    """点击后用只读协议回执确认这次动作是否真的生效。

    协议流是只读旁听，不能主动发帧；这里把它当作「请求-响应」里的响应侧：
      · on 模式：点击前已记游标 → 等对应下行回执；
        明确失败枚举直接 NotFound，不静默算成功；
        没有回执且目标模板还在 → 用新的 attempt_id 安全重重点一次；
        仍无回执但确认弹窗/确认键已出现 → 记录画面兜底；否则 NotFound。
      · off/shadow：不读回执，按 fallback_confirm 走原来的模板流程（保底线）。
    """
    from .shadow import protocol_enabled, protocol_wait

    confirm_fallback = a.get("fallback_confirm")
    confirm_th = a.get("confirm_threshold", 0.88)

    if not protocol_enabled() or not mark or mark[0] is None:
        # 协议旁路关闭/影子模式：退回旧模板路径，行为与改造前一致。
        # fallback_tap: false 只等待/确认它出现，把点击留给配方下一步（如先等回执再关弹窗）。
        if isinstance(confirm_fallback, str) and confirm_fallback \
                and dev.matcher.has(confirm_fallback):
            m = dev.wait(confirm_fallback, float(a.get("fallback_timeout",
                                                         a.get("timeout", 6)) or 6))
            cx, cy = int(m.cx), int(m.cy)
            if a.get("fallback_tap", True):
                log.info(f"{head} 未启用协议回执，按模板等待 [{confirm_fallback}] "
                         f"@({cx},{cy}) 相似度 {m.score:.3f}")
                dev.tap(cx, cy)
                _settle_after_tap(dev, float(a.get("settle", 0.25)))
            else:
                log.info(f"{head} 未启用协议回执，已等到 [{confirm_fallback}] "
                         f"@({cx},{cy})，由后续步骤点击")
        return

    timeout = float(a.get("protocol_wait", a.get("reply_timeout", 3.0)) or 3.0)
    retries = max(0, int(a.get("protocol_retries", 1) or 0))
    attempt = 0
    while True:
        rec, res = protocol_wait(mark, action, timeout=timeout)
        if rec is not None:
            ev = res.get("evidence") or {}
            pname = ev.get("result_name") or "?"
            if res.get("success") is False:
                log.warning(f"{head} 协议回执 {rec.get('type')}={pname}（{action}），动作未成功")
                raise NotFound(f"协议回执 {rec.get('type')}={pname}，动作未成功")
            log.info(f"{head} 协议回执 {rec.get('type')}={pname}（{action}）")
            return
        if attempt < retries:
            attempt += 1
            # 弹窗已经出来时绝不重复点（可能只是回执解析延迟），走下面的画面兜底。
            if flows.gift_popup_up(dev, 0.0):
                break
            dev.screen(True)
            if dev.matcher.find(dev.screen(), name, a.get("threshold")) is not None:
                log.warning(f"{head} 未收到 [{action}] 协议回执且 [{name}] 仍在 "
                            f"→ 安全重试（{attempt}/{retries}）")
                mark = retry_tap(attempt)
                continue
        break

    confirm = confirm_fallback if isinstance(confirm_fallback, str) and confirm_fallback \
        else "title_gift"
    if dev.matcher.has(confirm) and dev.find(confirm, confirm_th) is not None:
        log.warning(f"{head} 未收到 [{action}] 协议回执，但画面已出现 [{confirm}]，"
                    "按画面兜底确认")
        return
    raise NotFound(f"未收到 [{action}] 协议回执，点击未确认生效")


def _exec_one(dev: Device, st: Step, log, head: str, depth: int,
              scope: str = "", state: dict[str, Any] | None = None) -> None:
    op, a = st.op, st.args
    if state is None:
        state = {"marks": {}}

    if op == "protocol_mark":
        # 记住当前只读协议游标（不点击、不发帧）。仅 protocol_evidence=on 时有效，
        # shadow/off 模式下得到空游标，后续 protocol_check 自动跳过 → 零决策影响。
        from .shadow import protocol_mark
        name = str(_v(a) or "default")
        state.setdefault("marks", {})[name] = protocol_mark()
        log.info(f"{head} 协议游标 [{name}] 已记录")
        return

    if op == "protocol_check":
        # 只读核对某动作的协议回执：命中即打日志；失败枚举可按 fail_fast 跳过。
        # 无回执/无流/异常一律回退模板路径，不阻断原流程。
        from .shadow import protocol_wait
        name = str(a.get("mark") or _v(a) or "")
        action = str(a.get("action") or name)
        marks = state.setdefault("marks", {})
        if name not in marks:
            log.info(f"{head} 未记录协议游标 [{name}]，跳过协议回执核对")
            return
        mark = marks.get(name)
        timeout = float(a.get("wait", a.get("timeout", 0)) or 0)
        if not mark or mark[0] is None:
            # 旁路未启用（off/shadow）或没有连接：不用白等 timeout，直接回退模板路径。
            log.info(f"{head} 未收到 [{action}] 协议回执（协议旁路未启用），按模板路径继续")
            return
        rec, res = protocol_wait(mark, action, timeout=timeout)
        if rec is None:
            log.info(f"{head} 未收到 [{action}] 协议回执，按模板路径继续")
            return
        ev = res.get("evidence") or {}
        rb = res.get("readback") or {}
        pname = ev.get("result_name")
        if res.get("success") is False:
            log.warning(f"{head} 协议回执 {rec.get('type')}={pname or '失败'}（{action}）")
            if a.get("fail_fast"):
                raise Skipped(f"协议回执 {rec.get('type')}={pname or '失败'}")
            return
        if pname:
            log.info(f"{head} 协议回执 {rec.get('type')}={pname}（{action}）")
        else:
            detail = "，".join(f"{k}={rb[k]}" for k in (
                "unread_count", "unclaimed_count", "deleted_count",
                "arrive_count", "active_count", "new_item_count", "money",
                "get_coin_num", "hero_count", "item_count", "boss_dmg",
                "new_total_point", "layer", "stage_count", "reward_val") if k in rb)
            log.info(f"{head} 协议回执 {rec.get('type')} 已收到"
                     + (f"（{detail}）" if detail else ""))
        return

    if op == "note":
        log.info(f"{head} · {_v(a, 'value', '')}")
        return

    if op == "home":
        if not flows.ensure_home(dev):
            raise NotFound("回不到主页，可能卡在弹窗里")
        log.info(f"{head} 已回到主页")
        return

    if op == "skip":
        # 与内置任务的 Skipped 相同：明确“今天没活/已完成”，不计为失败。
        # 只应由前置页面/事件条件进入，不能把等待超时一概当成跳过。
        raise Skipped(str(_v(a, "value", "") or "按页面条件跳过"))

    if op == "skip_if_absent":
        # “入口/每日按钮消失”必须同时满足：所属页面锚点仍在、没有 CONNECTING、
        # 目标连续缺失达到 hold。等待期间目标重新出现则返回，继续后面的点击；
        # 页面丢失或到超时仍无法确认则 NotFound，绝不等价于 else=已完成。
        name = _v(a, "target")
        page = a.get("page")
        if not isinstance(name, str) or not name:
            raise ValueError(f"skip_if_absent 缺少 target：{a}")
        if not isinstance(page, str) or not page:
            raise ValueError(f"skip_if_absent 缺少 page：{a}")
        timeout = float(a.get("timeout", 8) or 8)
        hold = float(a.get("hold", 2.0) or 0)
        threshold = a.get("threshold")
        page_threshold = a.get("page_threshold", 0.88)
        deadline = time.time() + max(0.1, timeout)
        absent_since = None
        while True:
            dev.check_cancel()
            dev.screen(True)
            if flows.is_connecting(dev):
                if not flows.wait_connecting(dev, timeout=90):
                    raise NotFound(f"等待 [{name}] 时 CONNECTING 超时，状态未知")
                absent_since = None
                # CONNECTING 的时间不计入“按钮消失”的确认窗口。
                deadline = max(deadline, time.time() + timeout)
                continue
            if dev.find(name, threshold) is not None:
                log.info(f"{head} 目标 [{name}] 已出现，继续执行")
                return
            if dev.find(page, page_threshold) is None:
                # 标题暂时消失可能是转场；这段时间不能计入“按钮已完成消失”。
                absent_since = None
            else:
                now = time.time()
                if absent_since is None:
                    absent_since = now
                elif now - absent_since >= hold:
                    raise Skipped(str(a.get("message")
                                      or f"[{name}] 已消失且页面状态确认，跳过"))
            if time.time() >= deadline:
                raise NotFound(
                    f"无法确认 [{name}] 消失：页面 [{page}] 不稳定或等待超时，"
                    "不按已完成处理")
            time.sleep(0.35)

    if op == "back":
        dev.back()
        dev.wait_stable(timeout=5)
        log.info(f"{head} 返回")
        return

    if op == "tap_img":
        name = _v(a)
        if not isinstance(name, str) or not name:
            raise ValueError(f"tap_img 缺少模板名：{a}")
        if not dev.matcher.has(name):
            raise NotFound(f"模板 [{name}] 不存在")
        to = float(a.get("timeout", 6))
        if st.args.get("optional"):
            # optional 表示“今天可能没有这个事件”，不值得为同一帧等满 6~10 秒。
            # 点击后的奖励弹窗仍有 settle/专门流程负责，这里只缩短探测窗口。
            to = min(to, 2.5)
        th = a.get("threshold")
        off = a.get("offset") or (0, 0)
        region = a.get("region")
        reuse_key = a.get("_reuse_match")
        m = dev.step_matches.pop(reuse_key, None) if reuse_key else None
        if m is not None and region:
            x1, y1, x2, y2 = (int(v) for v in region)
            if not (x1 <= m.cx <= x2 and y1 <= m.cy <= y2):
                m = None
        if m is None:
            if region:
                cx, cy, score = _find_in_region(dev, name, region, to, th)
                m = dev.find(name, th)
            else:
                m = dev.wait(name, to, th)
        cx, cy, score = m.cx, m.cy, m.score
        x, y = int(cx) + int(off[0]), int(cy) + int(off[1])
        # 录制时保存了真实点击位置 at：优先还原“按钮上当时点的那一点”，
        # 特别是列表卡片、加减号和箭头；显式 offset 仍拥有最高优先级。
        if not region and not off and isinstance(a.get("at"), (list, tuple)):
            recorded = dev.matcher.recorded_click(name, m, a.get("at"))
            if recorded is not None:
                x, y = recorded
        log.info(f"{head} 点击 [{name}] @({x},{y}) 相似度 {score:.3f}")
        occurrence = a.get("attempt") or f"{scope}:{depth}:{head}"
        base_attempt = str(a.get("attempt_id")
                           or f"recipe:{dev.job_key}:{name}:{occurrence}")
        p_action = a.get("protocol_action")
        mark = None
        if p_action:
            from .shadow import protocol_mark
            mark = protocol_mark()
        dev.tap(x, y, attempt_id=base_attempt,
                safety=a.get("safety"), event=str(a.get("event", "")), target=name)
        _settle_after_tap(dev, float(a.get("settle", 0.25)))
        if p_action:
            def _retry_tap(n: int):
                from .shadow import protocol_mark
                m2 = protocol_mark()
                # 重试必须换新 attempt_id，否则会被 Device 的动作台账拦截（等于没点）。
                dev.tap(x, y, attempt_id=f"{base_attempt}:proto_retry{n}",
                        safety=a.get("safety"), event=str(a.get("event", "")), target=name)
                _settle_after_tap(dev, float(a.get("settle", 0.25)))
                return m2
            _protocol_gate_after_tap(dev, name, a, mark, str(p_action),
                                     log, head, _retry_tap)
        return

    if op == "tap_xy":
        pt = _v(a)
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise ValueError(f"tap_xy 需要 [x, y]：{a}")
        dev.tap(int(pt[0]), int(pt[1]))
        log.info(f"{head} 点击坐标 ({int(pt[0])},{int(pt[1])})")
        _settle_after_tap(dev, float(a.get("settle", 0.45)))
        if a.get("wait"):
            dev.wait_stable(timeout=float(a["wait"]))
        return

    if op == "wait":
        name = _v(a)
        if not dev.matcher.has(name):
            raise NotFound(f"模板 [{name}] 不存在")
        m = dev.wait(name, float(a.get("timeout", 10)), a.get("threshold"))
        dev.step_matches[f"wait:{scope}:{head}"] = m
        log.info(f"{head} 出现 {m}")
        return

    if op == "wait_any":
        names = _v(a) or []
        got, m = dev.wait_any(list(names), float(a.get("timeout", 10)), a.get("threshold"))
        log.info(f"{head} 命中 {got} @({m.cx},{m.cy})")
        return

    if op == "wait_stable":
        secs = float(_v(a, "timeout", _v(a, "value", 8)) or 8)
        dev.wait_stable(timeout=secs)
        log.info(f"{head} 画面已稳定")
        return

    if op == "wait_battle":
        secs = float(a.get("timeout", 600) or 600)
        grace = float(a.get("grace", 30) or 0)
        log.info(f"{head} 等战斗打完（最长 {secs:.0f}s）")
        over = flows.battle_over(dev, timeout=secs, start_grace=grace)
        if not over:
            # 不在战斗里抛 NotFound —— 那会让引擎去重试上一步（在战斗里重点
            # 「挑战」/按返回，会多消耗次数或弹出游戏菜单）。留现场继续往下走。
            log.warning(f"{head} 等了 {secs:.0f}s 还没打完，继续后面的步骤（可能失败，请看现场）")
            dev.dump("wait_battle_timeout")
            return
        dev.wait_stable(timeout=6)
        # 结算页常晚几秒才渲染，给一点固定缓冲，免得下一步的「关闭」找不到
        end = time.time() + 2.5
        while time.time() < end:
            dev.check_cancel()
            time.sleep(min(0.2, max(0.0, end - time.time())))
        log.info(f"{head} 战斗结束")
        return

    if op == "sleep":
        # 注意：别在这里 import time —— 会把 time 变成整个函数的局部变量，
        # 上面 if/timeout 那段在赋值前引用就会 UnboundLocalError。
        secs = float(_v(a, "value", a.get("seconds", 1)) or 1)
        log.info(f"{head} 等待 {secs:.1f}s")
        # 分段睡：录制脚本里常见 sleep 10~30s，整段睡过去按了停止要等很久才停
        end = time.time() + secs
        while time.time() < end:
            dev.check_cancel()
            time.sleep(min(0.3, max(0.0, end - time.time())))
        dev.invalidate()
        return

    if op == "swipe":
        pt = _v(a) or []
        if len(pt) < 4:
            raise ValueError(f"swipe 需要 [x1,y1,x2,y2]：{a}")
        dev.swipe(int(pt[0]), int(pt[1]), int(pt[2]), int(pt[3]),
                  int(a.get("duration", 400)))
        log.info(f"{head} 滑动")
        return

    if op == "scroll":
        direction = _v(a, "value", "down") or "down"
        dev.scroll(str(direction), float(a.get("ratio", 0.4)))
        log.info(f"{head} 滚动 {direction}")
        return

    if op == "repeat":
        times = int(a.get("times", 1))
        sub = parse_steps(a.get("steps", []))
        for n in range(times):
            dev.check_cancel()
            log.info(f"{head} 循环 {n + 1}/{times}")
            exec_steps(dev, sub, log, depth + 1, f"{scope}:repeat{n + 1}", state)
        return

    if op == "if":
        cond = _v(a)
        th = a.get("threshold")
        to = float(a.get("timeout", 0) or 0)
        ok = False
        found_match = None
        deadline = time.time() + max(0.0, to)
        while True:
            dev.check_cancel()
            dev.screen(True)          # if 常拿来判断「今天这个按钮在不在」，不能读旧帧
            found_match = dev.find(cond, th) if isinstance(cond, str) else None
            if found_match is not None:
                ok = True
                break
            if time.time() >= deadline:
                break
            time.sleep(0.25)
        log.info(f"{head} 条件{'成立' if ok else '不成立'} [{cond}]")
        branch_steps = parse_steps(a.get("then" if ok else "else", []))
        if ok and isinstance(cond, str) and found_match is not None:
            # 同一个 if 常紧跟同模板 tap_img（先判断能否领取，再点领取）。
            # 把这次观察交给它，省掉一次 wait 和重复匹配。
            for st in branch_steps:
                if st.op == "tap_img" and _v(st.args) == cond:
                    st.args["_reuse_match"] = f"if:{scope}:{head}"
                    dev.step_matches[st.args["_reuse_match"]] = found_match
                    break
        exec_steps(dev, branch_steps, log,
                   depth + 1, f"{scope}:if:{ok}", state)
        return

    if op == "if_red":
        region = a.get("region")
        if not region or len(region) < 4:
            raise ValueError(f"if_red 需要 region [x1,y1,x2,y2]：{a}")
        need = float(a.get("min", 0.08))
        ratio = dev.red_ratio(region)
        hit = ratio >= need
        log.info(f"{head} 红色占比 {ratio * 100:.1f}%（门槛 {need * 100:.0f}%）→ "
                 f"{'有红点' if hit else '没红点'}")
        exec_steps(dev, parse_steps(a.get("then" if hit else "else", [])), log,
                   depth + 1, f"{scope}:red:{hit}", state)
        return

    if op == "gift_ok":
        # 领完奖 / 送完礼弹的「礼物」模态框。它是模态的：盖住主页锚点和底部导航，
        # 返回键关不掉 —— 不点掉，这个任务和后面所有任务都会卡住。
        # 领奖弹窗比点击晚一两秒才渲染，所以先等（wait，默认 3 秒）。
        waited = float(a.get("wait", 3.0) or 0)
        closed = flows.close_gift_popup(dev, rounds=int(a.get("rounds", 3) or 3),
                                        wait=waited)
        log.info(f"{head} 礼物弹窗{'已关闭' if closed else '没有'}")
        return

    raise ValueError(f"未知步骤命令：{op}（{head.strip()}）")


# ---------------------------------------------------------------- 载入
def load_recipe(path: str | Path) -> dict:
    p = Path(path)
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_recipe(path: str | Path, data: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, indent=2)
