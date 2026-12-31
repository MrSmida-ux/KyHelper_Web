"""collect_reward：点[下一步]被吞时要自动重试，不能死等后整场失败。"""
import unittest
from unittest import mock

from core.device import NotFound
from tasks.rescue import _proto_mark, _proto_reply, collect_reward


class _Matcher:
    def __init__(self, names):
        self.names = set(names)

    def has(self, name):
        return name in self.names


class _Match:
    name = "btn_next_step"
    cx = 1270
    cy = 1302


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)

    def warning(self, msg):
        self.lines.append("W:" + msg)


class FakeDev:
    def __init__(self, swallow_taps=1, stuck=False):
        self.log = _Log()
        self.matcher = _Matcher({"btn_next_step", "title_result", "title_reward"})
        self.swallow_taps = swallow_taps
        self.stuck = stuck
        self.taps = 0
        self.reward_shown = False
        self.waits = 0

    def find(self, name, threshold=None):
        return _Match() if name == "btn_next_step" else None

    def tap_match(self, m):
        self.taps += 1
        if self.taps > self.swallow_taps:
            self.reward_shown = True

    def wait(self, name, timeout=None):
        self.waits += 1
        if name == "title_reward" and self.reward_shown:
            return _Match()
        raise NotFound(f"等待 [{name}] 超时")

    def exists(self, name, threshold=None):
        if name == "title_reward":
            return self.reward_shown
        if name == "title_result":
            return not self.reward_shown
        return False

    def wait_stable(self, timeout=None):
        return None

    def tap_img(self, name, timeout=None):
        return False

    def screen(self, force=True):
        return None

    def dump(self, name):
        return ""

    def back(self):
        return None


class CollectRewardRetryTest(unittest.TestCase):
    def test_retry_after_swallowed_tap(self):
        dev = FakeDev(swallow_taps=1, stuck=True)
        collect_reward(dev)
        self.assertEqual(dev.taps, 2)       # 第一次被吞，第二次成功
        self.assertTrue(dev.reward_shown)

    def test_three_failures_raise(self):
        dev = FakeDev(swallow_taps=99, stuck=True)
        with self.assertRaises(NotFound) as ctx:
            collect_reward(dev)
        self.assertEqual(dev.taps, 3)
        self.assertIn("仍停在挑战结果页", str(ctx.exception))


class ProtoReplyTest(unittest.TestCase):
    class _S:
        def __init__(self):
            self.seq = 10
            self.rows = [{"kind": "down", "ok": True, "type": "M2C_CreateRaid", "value": {
                "result": {"_enum": "M2C_CreateRaid.Result", "value": 3}, "raid": None}}]

        def history(self, since_seq=0, limit=200):
            return [r for r in self.rows if True] if since_seq <= 10 else []

    def test_proto_mark_and_reply_without_stream(self):
        with mock.patch("core.shadow._ACTIVE_STREAM", None), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            m = _proto_mark()
            self.assertIsNone(m[0])
            self.assertEqual(_proto_reply(m, "raid_start"), (None, None))

    def test_proto_reply_matches_create_raid_result(self):
        s = self._S()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "on"):
            m = _proto_mark()
            self.assertEqual(m[1], 10)
            rec, res = _proto_reply(m, "raid_start")
            self.assertIsNotNone(rec)
            self.assertTrue(res["matched"])
            self.assertFalse(res["success"])
            self.assertEqual(res["evidence"]["result_name"], "NoTicket")
            self.assertIsNone(_proto_reply(m, "raid_join")[0])

    def test_shadow_mode_has_zero_decision_effect(self):
        s = self._S()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "shadow"):
            m = _proto_mark()
            self.assertEqual(m, (None, -1))
            self.assertEqual(_proto_reply((s, 10), "raid_start"), (None, None))

    def test_off_mode_has_zero_decision_effect(self):
        s = self._S()
        with mock.patch("core.shadow._ACTIVE_STREAM", s), \
             mock.patch("core.shadow._ACTIVE_MODE", "off"):
            self.assertEqual(_proto_mark(), (None, -1))
            self.assertEqual(_proto_reply((s, 10), "raid_start"), (None, None))


if __name__ == "__main__":
    unittest.main()