import unittest

from core.actions import AttemptLedger, can_retap, classify


class ActionSafetyTests(unittest.TestCase):
    def test_unknown_recorded_click_cannot_retap(self):
        self.assertEqual(classify("rec_raid_07"), "unknown")
        self.assertFalse(can_retap("rec_raid_07"))

    def test_known_consume_cannot_retap(self):
        self.assertEqual(classify("btn_challenge"), "consume")
        self.assertFalse(can_retap("btn_challenge"))

    def test_explicit_safe_close(self):
        self.assertTrue(can_retap("rec_custom_close", "safe", "close_popup"))

    def test_forbidden_purchase_context_wins(self):
        self.assertEqual(classify("btn_ap_confirm", event="ap_refill_buy"), "forbidden")

    def test_ap_success_confirm_not_globally_forbidden(self):
        # 同一模板也用于“AP 回复成功”，不能仅按文件名永久禁止。
        self.assertNotEqual(classify("btn_ap_confirm"), "forbidden")


class LedgerTests(unittest.TestCase):
    def test_same_attempt_only_once(self):
        ledger = AttemptLedger()
        self.assertTrue(ledger.begin("job:1:challenge"))
        self.assertFalse(ledger.begin("job:1:challenge"))
        self.assertTrue(ledger.begin("job:2:challenge"))

    def test_empty_id_does_not_block(self):
        ledger = AttemptLedger()
        self.assertTrue(ledger.begin(""))
        self.assertTrue(ledger.begin(""))


if __name__ == "__main__":
    unittest.main()
