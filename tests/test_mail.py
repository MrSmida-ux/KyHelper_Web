"""信件领取改造：折扣券识别、勾选选项、请求-响应回执与逐封循环（纯离线）。"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from core.device import NotFound, Skipped
from core.protocol_state import ProtocolState
from core.vision import Match
from tasks import mail
from tasks.daily import Job
from tasks.registry import load_jobs, resolved_options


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
        self.notified = []
        self.unknown = 0
        self.stops = []

    def check_cancel(self):
        pass

    def screen(self):
        return np.zeros((8, 16, 3), dtype=np.uint8)

    def notify(self, m):
        self.notified.append(str(m))

    def count_unknown(self, n=1, name="default"):
        self.unknown += n

    def count_stop(self, reason="", name="default"):
        self.stops.append((str(reason), name))


class MailDiscountTest(unittest.TestCase):
    def test_discount_decision_uses_fixed_text_or_off_icon(self):
        # 10%~40% 比例只改数字，固定的「打折券」文字和票券 OFF 图标都能命中
        self.assertTrue(mail.discount_decision(0.98, 0.10))
        self.assertTrue(mail.discount_decision(0.10, 0.95))
        # 非折扣券邮件实测最高约 0.60 / 0.35
        self.assertFalse(mail.discount_decision(0.60, 0.35))
        self.assertFalse(mail.discount_decision(0.84, 0.84))

    def test_mail_option_is_unchecked_checkbox_by_default(self):
        self.assertEqual(mail.SKIP_COUPON_OPTION["type"], "checkbox")
        self.assertEqual(mail.SKIP_COUPON_OPTION["default"], [])
        job = Job("mail", "领取信件", mail.job_mail,
                  options=[mail.SKIP_COUPON_OPTION])
        self.assertEqual(resolved_options(job, {})["skip_coupon"], [])
        self.assertEqual(
            resolved_options(job, {"mail": {"skip_coupon": ["1"]}})["skip_coupon"],
            ["1"])
        self.assertEqual(
            resolved_options(job, {"mail": {"skip_coupon": ["0"]}})["skip_coupon"],
            [])

    def test_claimed_rows_with_get_ribbon_are_excluded(self):
        # 批量领取后已领行仍显示「已确认」，但左侧有 GET 飘带，必须排除
        rows = [
            Match("mail_btn_confirmed", 2150, 590, 246, 96, 1.0),
            Match("mail_btn_confirmed", 2150, 798, 246, 96, 1.0),
            Match("mail_btn_unconfirmed", 2150, 1006, 246, 96, 1.0),
        ]
        dev = _Dev()
        with mock.patch.object(mail, "_row_is_claimed",
                               side_effect=lambda d, s, cy: cy != 1054):
            kept = mail._drop_claimed_rows(dev, dev.screen(), rows)
        self.assertEqual([r.cy for r in kept], [1054])

    def test_mail_job_registered_and_templates_exist(self):
        root = Path(__file__).resolve().parents[1]
        jobs = {j.key: j for j in load_jobs(root)}
        self.assertIn("mail", jobs)
        job = jobs["mail"]
        self.assertEqual(job.source, "code")
        self.assertTrue(job.has_options)
        for name in mail.MAIL_NEEDS:
            self.assertTrue((root / "assets" / "templates" / f"{name}.png").is_file(),
                            name)


class MailProtocolEvidenceTest(unittest.TestCase):
    def test_get_mail_item_result_enum(self):
        st = ProtocolState()
        ok = st.update({"type": "M2C_GetMailItem", "value": {
            "result": {"_enum": "M2C_GetMailItem.Result", "value": 0}}})
        self.assertTrue(ok["success"])
        bad = st.update({"type": "M2C_GetMailItem", "value": {
            "result": {"_enum": "M2C_GetMailItem.Result", "value": 1}}})
        self.assertFalse(bad["success"])
        self.assertEqual(bad["result_name"], "NoMail")

    def test_single_claim_reward_mail_success(self):
        st = ProtocolState()
        ev = st.update({"type": "M2C_RewardMail", "value": {
            "Mails": [{"Id": "aa", "IsRead": True, "IsGet": True}],
            "getItems": [{"ItemId": 1}], "getMoney": 0}})
        self.assertEqual(ev["claimed_count"], 1)
        self.assertTrue(ev["success"])
        # 如果只回状态帧、没有 IsGet=True，不误判成功
        ev2 = st.update({"type": "M2C_RewardMail", "value": {
            "Mails": [{"Id": "bb", "IsRead": False, "IsGet": False}]}})
        self.assertEqual(ev2["claimed_count"], 0)
        self.assertNotIn("success", ev2)


class MailSkipLoopTest(unittest.TestCase):
    def _run(self, unclaimed_initial, rows_per_scan, claim_error=None):
        dev = _Dev()
        coupon = Match("mail_btn_claim", 2200, 382, 244, 84, 1.0)
        normal = Match("mail_btn_unconfirmed", 2200, 590, 246, 96, 1.0)
        calls = []

        def fake_claim(d, row, seq):
            calls.append((row.cy, seq))
            if claim_error:
                raise claim_error

        with mock.patch.object(mail, "_open_mail_panel", return_value=unclaimed_initial), \
             mock.patch.object(mail, "_find_claimable_rows",
                               side_effect=lambda d, s: list(rows_per_scan)), \
             mock.patch.object(mail, "_row_is_discount",
                               side_effect=lambda d, s, cy: (cy == 424, 1.0 if cy == 424 else 0.2,
                                                             0.2)), \
             mock.patch.object(mail, "_claim_row", side_effect=fake_claim), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe"), \
             mock.patch.object(mail, "ensure_home", return_value=True):
            return dev, calls

    def test_skips_coupon_and_claims_other_mail(self):
        # 扫描 1：折扣券 + 可领；扫描 2：只剩折扣券；之后两屏没东西 → 结束
        scans = [
            [Match("mail_btn_claim", 2200, 382, 244, 84, 1.0),
             Match("mail_btn_unconfirmed", 2200, 590, 246, 96, 1.0)],
            [Match("mail_btn_claim", 2200, 382, 244, 84, 1.0)],
            [],
            [],
        ]
        dev = _Dev()
        idx = {"i": 0}

        def scan(d, s):
            i = min(idx["i"], len(scans) - 1)
            idx["i"] += 1
            return scans[i]

        claimed = []
        with mock.patch.object(mail, "_open_mail_panel", return_value=2), \
             mock.patch.object(mail, "_find_claimable_rows", side_effect=scan), \
             mock.patch.object(mail, "_row_is_discount",
                               side_effect=lambda d, s, cy: (cy == 424, 1.0 if cy == 424 else 0.2,
                                                             0.2)), \
             mock.patch.object(mail, "_claim_row",
                               side_effect=lambda d, row, seq: claimed.append(row.cy)), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe"), \
             mock.patch.object(mail, "ensure_home", return_value=True):
            mail._job_mail_skip_coupon(dev)
        self.assertEqual(claimed, [638])
        self.assertEqual(dev.unknown, 0)

    def test_only_coupon_is_skipped_not_unknown(self):
        scan_rows = [[Match("mail_btn_claim", 2200, 382, 244, 84, 1.0)], [], [], []]
        idx = {"i": 0}

        def scan(d, s):
            i = min(idx["i"], len(scan_rows) - 1)
            idx["i"] += 1
            return scan_rows[i]

        dev = _Dev()
        with mock.patch.object(mail, "_open_mail_panel", return_value=1), \
             mock.patch.object(mail, "_find_claimable_rows", side_effect=scan), \
             mock.patch.object(mail, "_row_is_discount", return_value=(True, 1.0, 1.0)), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe"), \
             mock.patch.object(mail, "ensure_home", return_value=True):
            with self.assertRaises(Skipped):
                mail._job_mail_skip_coupon(dev)
        self.assertEqual(dev.unknown, 0)

    def test_stops_at_protocol_unclaimed_count_without_extra_scan(self):
        # 协议未领 1 封，领完 1 封后列表仍有已确认行（顶部偏移/已领），不得再点
        scans = [
            [Match("mail_btn_unconfirmed", 2150, 590, 246, 96, 1.0)],
            [Match("mail_btn_confirmed", 2150, 290, 246, 96, 1.0)],
            [],
        ]
        idx = {"i": 0}

        def scan(d, s):
            i = min(idx["i"], len(scans) - 1)
            idx["i"] += 1
            return scans[i]

        dev = _Dev()
        claimed = []
        with mock.patch.object(mail, "_open_mail_panel", return_value=1), \
             mock.patch.object(mail, "_find_claimable_rows", side_effect=scan), \
             mock.patch.object(mail, "_row_is_discount", return_value=(False, 0.2, 0.2)), \
             mock.patch.object(mail, "_claim_row",
                               side_effect=lambda d, row, seq: claimed.append(row.cy)), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe"), \
             mock.patch.object(mail, "ensure_home", return_value=True):
            mail._job_mail_skip_coupon(dev)
        self.assertEqual(claimed, [638])
        self.assertEqual(dev.unknown, 0)

    def test_clipped_top_row_scrolls_back_to_top_before_claim(self):
        # 滚动偏移露出 y=338 的半截行（GET 被表头裁掉）→ 滑回顶部再判定
        scan_results = [
            [Match("mail_btn_confirmed", 2150, 290, 246, 96, 1.0)],
            [Match("mail_btn_unconfirmed", 2150, 590, 246, 96, 1.0)],
            [],
            [],
        ]
        idx = {"i": 0}

        def scan(d, s):
            i = min(idx["i"], len(scan_results) - 1)
            idx["i"] += 1
            return scan_results[i]

        dev = _Dev()
        claimed = []
        with mock.patch.object(mail, "_open_mail_panel", return_value=1), \
             mock.patch.object(mail, "_find_claimable_rows", side_effect=scan), \
             mock.patch.object(mail, "_row_is_discount", return_value=(False, 0.2, 0.2)), \
             mock.patch.object(mail, "_claim_row",
                               side_effect=lambda d, row, seq: claimed.append(row.cy)), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe") as swipe, \
             mock.patch.object(mail, "ensure_home", return_value=True):
            mail._job_mail_skip_coupon(dev)
        self.assertEqual(claimed, [638])
        self.assertTrue(swipe.called)

    def test_unrecognized_remaining_mail_reports_unknown(self):
        # 协议说初始 3 封未领，成功领 1 封、只看到 1 封折扣券 → 还有 1 封没识别
        scans = [
            [Match("mail_btn_claim", 2200, 382, 244, 84, 1.0),
             Match("mail_btn_unconfirmed", 2200, 590, 246, 96, 1.0)],
            [Match("mail_btn_claim", 2200, 382, 244, 84, 1.0)],
            [],
            [],
        ]
        idx = {"i": 0}

        def scan(d, s):
            i = min(idx["i"], len(scans) - 1)
            idx["i"] += 1
            return scans[i]

        dev = _Dev()
        with mock.patch.object(mail, "_open_mail_panel", return_value=3), \
             mock.patch.object(mail, "_find_claimable_rows", side_effect=scan), \
             mock.patch.object(mail, "_row_is_discount",
                               side_effect=lambda d, s, cy: (cy == 424, 1.0 if cy == 424 else 0.2,
                                                             0.2)), \
             mock.patch.object(mail, "_claim_row", return_value=None), \
             mock.patch.object(mail, "_close_mail_panel", return_value=True), \
             mock.patch.object(mail, "_swipe"), \
             mock.patch.object(mail, "ensure_home", return_value=True):
            with self.assertRaises(NotFound):
                mail._job_mail_skip_coupon(dev)
        self.assertEqual(dev.unknown, 1)


if __name__ == "__main__":
    unittest.main()