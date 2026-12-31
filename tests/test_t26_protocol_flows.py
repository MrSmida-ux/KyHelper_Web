"""T26 协议回执接入（任务奖励 / 派遣 / 信件配方）离线测试。

不连 Chrome、不连游戏：用 FakeDev/假回执验证正例、失败枚举与无回执回退。
"""
from __future__ import annotations

import unittest
from unittest import mock

from core.device import NotFound, Skipped
from core.evidence import match_response
from core.recipe import exec_steps, parse_steps
from tasks import dispatch, task_reward


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, m):
        self.lines.append(("info", str(m)))

    def warning(self, m):
        self.lines.append(("warn", str(m)))

    def error(self, m):
        self.lines.append(("error", str(m)))


class _Dev:
    def __init__(self):
        self.log = _Log()
        self.current_result = None
        self.done = 0
        self.unknown = 0
        self.attempts = 0
        self.taps = []

    def check_cancel(self):
        pass

    def wait_stable(self, timeout=0):
        pass

    def tap(self, x, y, **kw):
        self.taps.append((x, y, kw))

    def attempt_id(self, *a):
        return ":".join(map(str, a))

    def count_attempt(self, n=1, name="default"):
        self.attempts += n

    def count_done(self, n=1, name="default"):
        self.done += n

    def count_unknown(self, n=1, name="default"):
        self.unknown += n

    def count_stop(self, *a, **kw):
        pass

    def find(self, *a, **kw):
        return None

    def exists(self, name, th=None):
        return False

    def exists_any(self, names, th=None):
        return True

    def tap_img(self, *a, **kw):
        return True

    def tap_any(self, *a, **kw):
        return True

    def best_any(self, names):
        return ("none", 0.0)

    def notify(self, *a, **kw):
        pass


def _claim_rec(ev_type: str, value: dict) -> tuple[dict, dict]:
    msg = {"type": ev_type, "value": value}
    res = match_response("quest_claim_all", msg)
    rec = {"kind": "down", "ok": True, "type": ev_type, "value": value}
    return rec, res


class TaskRewardProtocolTest(unittest.TestCase):
    def _run(self, wait_result, page_states=None):
        dev = _Dev()
        # 任务页加载后第一轮是亮按钮；每批领完后默认只有一批，下一轮直接灰显收尾。
        page_states = list(page_states or [("grey", None)])
        with mock.patch.object(task_reward, "ensure_home", return_value=True), \
             mock.patch.object(task_reward, "_wait_task_page",
                               return_value=("bright", (100, 200, 0.99))), \
             mock.patch.object(task_reward, "_page_state", side_effect=page_states), \
             mock.patch.object(task_reward, "_clear_confirm", return_value=True), \
             mock.patch.object(task_reward, "protocol_mark", return_value=("s", 1)), \
             mock.patch.object(task_reward, "protocol_wait", return_value=wait_result):
            task_reward.job_task_reward(dev)
        return dev

    def test_success_counts_done(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 1},
            "UpdateQuests": [{}], "getMoney": 50, "getItems": [{}, {}]})
        self.assertTrue(res["success"])
        dev = self._run((rec, res))
        self.assertEqual(dev.done, 1)
        self.assertEqual(dev.unknown, 0)
        self.assertTrue(any("Success" in m for _, m in dev.log.lines))

    def test_failure_enum_stops_without_counting_done(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 0}})
        self.assertIs(res["success"], False)
        with self.assertRaises(NotFound):
            self._run((rec, res))

    def test_no_reply_falls_back_to_template(self):
        dev = self._run((None, None))
        self.assertEqual(dev.done, 1)
        self.assertTrue(any("按模板确认" in m or "按确认弹窗兜底" in m
                            for _, m in dev.log.lines))

    def test_second_batch_is_not_skipped(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 1},
            "UpdateQuests": [{}], "getMoney": 50, "getItems": [{}]})
        dev = self._run((rec, res), page_states=[
            ("bright", (100, 200, 0.99)), ("grey", None)])
        self.assertEqual(dev.done, 2)
        self.assertEqual(len([t for t in dev.taps if "task_reward_claim" in
                              str(t[2].get("attempt_id", ""))]), 2)

    def test_unloaded_task_page_is_failure_not_skip(self):
        dev = _Dev()
        with mock.patch.object(task_reward, "ensure_home", return_value=True), \
             mock.patch.object(task_reward, "_wait_task_page",
                               side_effect=NotFound("任务页没加载出来")):
            with self.assertRaises(NotFound):
                task_reward.job_task_reward(dev)
        self.assertEqual(dev.taps, [])
        self.assertEqual(dev.done, 0)

    def test_wait_task_page_polls_before_giving_up(self):
        with mock.patch.object(task_reward, "_page_state",
                               side_effect=[(None, None), ("bright", (1, 2, 0.99))]), \
             mock.patch.object(task_reward.time, "sleep", lambda s: None):
            kind, pt = task_reward._wait_task_page(_Dev(), timeout=1.0)
        self.assertEqual(kind, "bright")
        self.assertEqual(pt, (1, 2, 0.99))

    def test_swallowed_click_retries_then_succeeds(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 1},
            "UpdateQuests": [{}], "getMoney": 50, "getItems": [{}]})
        dev = _Dev()
        with mock.patch.object(task_reward, "ensure_home", return_value=True), \
             mock.patch.object(task_reward, "_wait_task_page",
                               return_value=("bright", (100, 200, 0.99))), \
             mock.patch.object(task_reward, "_page_state", side_effect=[
                 ("bright", (100, 200, 0.99)), ("grey", None)]), \
             mock.patch.object(task_reward, "_clear_confirm",
                               side_effect=[False, True]), \
             mock.patch.object(task_reward, "protocol_mark", return_value=("s", 1)), \
             mock.patch.object(task_reward, "protocol_wait",
                               side_effect=[(None, None), (rec, res)]):
            task_reward.job_task_reward(dev)
        self.assertEqual(dev.done, 1)
        claim_taps = [t for t in dev.taps if "task_reward_claim" in
                      str(t[2].get("attempt_id", ""))]
        self.assertEqual(len(claim_taps), 2)
        self.assertNotEqual(claim_taps[0][2].get("attempt_id"),
                            claim_taps[1][2].get("attempt_id"))


class _MatchStub:
    def __init__(self, cx=10, cy=20, score=0.99):
        self.cx, self.cy, self.score = cx, cy, score


class _MatcherStub:
    def __init__(self):
        self.visible = set()

    def has(self, name):
        return True

    def find(self, screen, name, threshold=None, region=None):
        return _MatchStub() if name in self.visible else None


class _TapDev:
    """只够跑 tap_img 的小假设备：不连 Chrome，不点真实画面。"""
    def __init__(self):
        self.log = _Log()
        self.job_key = "test"
        self.step_matches = {}
        self.matcher = _MatcherStub()
        self.taps = []

    def tap(self, x, y, **kw):
        self.taps.append((x, y, kw))

    def screen(self, refresh=False):
        return object()

    def wait(self, name, timeout=0, threshold=None):
        return _MatchStub(cx=111, cy=222, score=0.97)

    def find(self, name, th=None):
        return _MatchStub() if name in self.matcher.visible else None

    def check_cancel(self):
        pass


class RecipeProtocolTapTest(unittest.TestCase):
    def _run(self, steps, *, enabled=True, marks=None, waits=None, visible=()):
        dev = _TapDev()
        dev.matcher.visible = set(visible)
        with mock.patch("core.shadow.protocol_enabled", return_value=enabled), \
             mock.patch("core.shadow.protocol_mark",
                        side_effect=marks or [("s", 1)]), \
             mock.patch("core.shadow.protocol_wait",
                        side_effect=waits or [(None, None)]) as pw, \
             mock.patch("core.recipe._settle_after_tap", lambda *a, **k: None), \
             mock.patch("core.recipe.flows.gift_popup_up", return_value=False):
            exec_steps(dev, parse_steps(steps), dev.log)
        return dev, pw

    def test_protocol_action_marks_before_tap_and_waits_reply(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 1},
            "UpdateQuests": [{}], "getMoney": 50, "getItems": [{}]})
        dev, pw = self._run([
            {"tap_img": {"target": "btn", "protocol_action": "pass_claim",
                         "protocol_wait": 1, "protocol_retries": 1}},
        ], marks=[("s", 7)], waits=[(rec, res)])
        self.assertEqual(len(dev.taps), 1)
        pw.assert_called_once()
        self.assertEqual(pw.call_args.args[0], ("s", 7))

    def test_swallowed_click_retries_with_new_attempt_id(self):
        rec, res = _claim_rec("M2C_GetAllQuestReward", {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 1},
            "UpdateQuests": [{}], "getMoney": 50, "getItems": [{}]})
        dev, pw = self._run([
            {"tap_img": {"target": "btn", "protocol_action": "pass_claim",
                         "protocol_wait": 1, "protocol_retries": 1}},
        ], marks=[("s", 7), ("s", 8)], waits=[(None, None), (rec, res)],
            visible=("btn",))
        self.assertEqual(len(dev.taps), 2)
        self.assertNotEqual(dev.taps[0][2]["attempt_id"],
                            dev.taps[1][2]["attempt_id"])
        self.assertEqual(pw.call_count, 2)

    def test_no_reply_and_no_popup_is_failure(self):
        with self.assertRaises(NotFound):
            self._run([
                {"tap_img": {"target": "btn", "protocol_action": "pass_claim",
                             "protocol_wait": 1, "protocol_retries": 0}},
            ])

    def test_protocol_off_uses_fallback_confirm_template(self):
        dev, pw = self._run([
            {"tap_img": {"target": "btn", "protocol_action": "pass_claim",
                         "fallback_confirm": "rec_confirm"}},
        ], enabled=False)
        self.assertEqual(len(dev.taps), 2)   # 先点目标，再点 fallback_confirm
        self.assertEqual(dev.taps[-1][:2], (111, 222))
        pw.assert_not_called()

    def test_fallback_tap_false_leaves_confirm_to_next_step(self):
        """同盟：协议关闭时只等弹窗按钮出现，不抢着点，留给下一步点一次。"""
        dev, pw = self._run([
            {"tap_img": {"target": "donate", "protocol_action": "guild_contribute_pray",
                         "fallback_confirm": "rec_confirm", "fallback_tap": False}},
            {"tap_img": {"target": "rec_confirm"}},
        ], enabled=False, visible=("rec_confirm",))
        self.assertEqual(len(dev.taps), 2)
        self.assertEqual(dev.taps[-1][:2], (111, 222))
        pw.assert_not_called()


class DispatchProtocolTest(unittest.TestCase):
    def _claim(self, wait_result):
        dev = _Dev()
        with mock.patch.object(dispatch, "protocol_mark", return_value=("s", 1)), \
             mock.patch.object(dispatch, "protocol_wait", return_value=wait_result), \
             mock.patch.object(dispatch.time, "sleep", lambda s: None):
            ok = dispatch.claim_all(dev)
        return ok, dev

    def test_claim_success(self):
        res = match_response("expedition_finish", {"type": "M2C_FinishExpedition", "value": {
            "Result": {"_enum": "M2C_FinishExpedition+ResultType", "value": 9},
            "MonsterId": 4, "Order": 2, "getItems": [{}], "getMoney": 20}})
        self.assertTrue(res["success"])
        rec = {"kind": "down", "ok": True, "type": "M2C_FinishExpedition", "value": {}}
        ok, dev = self._claim((rec, res))
        self.assertTrue(ok)
        self.assertEqual(dev.done, 1)
        self.assertEqual(dev.unknown, 0)

    def test_claim_failure_not_counted(self):
        res = match_response("expedition_finish", {"type": "M2C_FinishExpedition", "value": {
            "Result": {"_enum": "M2C_FinishExpedition+ResultType", "value": 4}}})
        self.assertIs(res["success"], False)
        rec = {"kind": "down", "ok": True, "type": "M2C_FinishExpedition", "value": {}}
        ok, dev = self._claim((rec, res))
        self.assertFalse(ok)
        self.assertEqual(dev.done, 0)
        self.assertEqual(dev.unknown, 1)

    def test_claim_no_reply_uses_template(self):
        ok, dev = self._claim((None, None))
        self.assertTrue(ok)
        self.assertEqual(dev.done, 1)
        self.assertTrue(any("按模板弹窗关闭确认" in m for _, m in dev.log.lines))

    def test_redispatch_protocol_success_not_downgraded_by_template(self):
        """实测 12-30：M2C_StartNextExplore=Success，但 btn_accel 模板未认出，不能算未知。"""
        dev = _Dev()
        dev.exists = lambda name, th=None: name == "btn_dialog_yes"
        rec = {"kind": "down", "ok": True, "type": "M2C_StartNextExplore", "value": {}}
        res = {"success": True, "evidence": {"result_name": "Success"}, "reason": "ok"}
        with mock.patch.object(dispatch, "protocol_mark", return_value=("s", 1)), \
             mock.patch.object(dispatch, "protocol_wait", return_value=(rec, res)), \
             mock.patch.object(dispatch.time, "sleep", lambda s: None):
            self.assertEqual(dispatch.redispatch(dev), "proto_ok")

    def test_job_dispatch_protocol_success_counts_done_not_unknown(self):
        dev = _Dev()
        dev.exists = lambda name, th=None: False
        with mock.patch.object(dispatch, "open_dispatch", return_value=None), \
             mock.patch.object(dispatch, "find_returned", return_value=True), \
             mock.patch.object(dispatch, "claim_all", return_value=True), \
             mock.patch.object(dispatch, "redispatch", return_value="proto_ok"), \
             mock.patch.object(dispatch, "ensure_home", return_value=True):
            dispatch.job_dispatch(dev)
        self.assertEqual(dev.done, 1)
        self.assertEqual(dev.unknown, 0)
        self.assertTrue(any("协议回执 Success 确认再派遣已受理" in m
                            for _, m in dev.log.lines))


class RecipeProtocolOpsTest(unittest.TestCase):
    def test_mark_and_check_logs_reply(self):
        dev = _Dev()
        res = match_response("mail_load", {"type": "M2C_LoadMail", "value": {"Mails": [
            {"IsRead": False, "IsGet": False}, {"IsRead": True, "IsGet": False}]}})
        rec = {"kind": "down", "ok": True, "type": "M2C_LoadMail", "value": {}}
        steps = parse_steps([
            {"protocol_mark": "mail_open"},
            {"protocol_check": {"mark": "mail_open", "action": "mail_load", "wait": 1}},
        ])
        with mock.patch("core.shadow.protocol_mark", return_value=("s", 3)), \
             mock.patch("core.shadow.protocol_wait", return_value=(rec, res)) as pw:
            exec_steps(dev, steps, dev.log)
        pw.assert_called_once()
        self.assertTrue(any("unclaimed_count=2" in m for _, m in dev.log.lines))

    def test_fail_fast_enum_raises_skipped(self):
        dev = _Dev()
        res = match_response("quest_claim_all", {"type": "M2C_GetAllQuestReward", "value": {
            "Result": {"_enum": "M2C_GetAllQuestReward+ResultType", "value": 0}}})
        rec = {"kind": "down", "ok": True, "type": "M2C_GetAllQuestReward", "value": {}}
        steps = parse_steps([
            {"protocol_mark": "q"},
            {"protocol_check": {"mark": "q", "action": "quest_claim_all",
                                "wait": 0, "fail_fast": True}},
        ])
        with mock.patch("core.shadow.protocol_mark", return_value=("s", 3)), \
             mock.patch("core.shadow.protocol_wait", return_value=(rec, res)):
            with self.assertRaises(Skipped):
                exec_steps(dev, steps, dev.log)

    def test_no_stream_is_silent_fallback(self):
        dev = _Dev()
        steps = parse_steps([
            {"protocol_mark": "mail_open"},
            {"protocol_check": {"mark": "mail_open", "action": "mail_load", "wait": 0}},
        ])
        exec_steps(dev, steps, dev.log)
        self.assertTrue(any("未收到 [mail_load] 协议回执" in m for _, m in dev.log.lines))


if __name__ == "__main__":
    unittest.main()