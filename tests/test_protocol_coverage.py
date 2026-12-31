"""协议请求-响应覆盖验收（离线）。

防止「今天跑通就算完成」的退步：所有日常入口都必须有 protocol_mark/check 或
代码里的 protocol_mark/protocol_wait 钩子，且 recipe 引用的 action 必须在
core.evidence.ACTION_MANIFEST 登记；新加 recipe 若拼错 action 也能被拦下。
"""
from __future__ import annotations

import unittest
from pathlib import Path

import yaml

from core.evidence import manifest

ROOT = Path(__file__).resolve().parents[1]

# 20 个游戏内日常入口（zoom_100 是浏览器本地操作，无游戏协议）
CODE_INTEGRATED = (
    "tasks/login.py", "tasks/market.py", "tasks/summon.py", "tasks/ruins.py",
    "tasks/yicezhan.py", "tasks/labyrinth.py", "tasks/main_story.py",
    "tasks/paladin.py", "tasks/rescue.py", "tasks/task_reward.py", "tasks/daily.py",
)
RECIPE_INTEGRATED = (
    "tasks/recipes/mail.yaml",
    "tasks/recipes/同盟捐拜.yaml",
    "tasks/recipes/竞技场3v3快速战斗.yaml",
    "tasks/recipes/竞技场快速战斗.yaml",
    "tasks/recipes/资源收集.yaml",
    "tasks/recipes/task_21.yaml",
    "tasks/recipes/领取pass奖励.yaml",
    "tasks/recipes/_embedded/迷宫挑战_跳过.yaml",
)


def _iter_steps(steps):
    for st in steps or []:
        yield st
        if isinstance(st, dict):
            for v in st.values():
                if isinstance(v, list):
                    yield from _iter_steps(v)
                elif isinstance(v, dict):
                    for key in ("then", "else"):
                        if isinstance(v.get(key), list):
                            yield from _iter_steps(v[key])


class ProtocolCoverageTest(unittest.TestCase):
    def test_all_gameplay_entries_have_protocol_hooks(self):
        for rel in CODE_INTEGRATED:
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertTrue(
                "protocol_mark" in src and ("protocol_wait" in src or "protocol_reply" in src),
                f"{rel} 缺少请求-响应钩子")
        for rel in RECIPE_INTEGRATED:
            doc = yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))
            steps = list(_iter_steps(doc.get("steps")))
            ops = [s.get("op") or next(iter(s)) for s in steps if isinstance(s, dict)]
            # 两种合法接法：
            # 1) 显式 protocol_mark + protocol_check（点击前记游标、点击后核对）；
            # 2) tap_img 带 protocol_action（引擎在点击前自动 mark，点击后用回执门控，
            #    比 1) 更强：回执缺失且按钮仍在会安全重试，不再只写日志）。
            has_gate = any(
                isinstance(s, dict) and isinstance(s.get("tap_img"), dict)
                and s["tap_img"].get("protocol_action")
                for s in steps)
            has_classic = "protocol_mark" in ops and "protocol_check" in ops
            self.assertTrue(has_gate or has_classic, rel)

    def test_recipe_protocol_actions_are_registered(self):
        names = manifest()
        for p in sorted((ROOT / "tasks" / "recipes").rglob("*.yaml")):
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                continue
            for st in _iter_steps(doc.get("steps")):
                if not isinstance(st, dict):
                    continue
                if "protocol_check" in st:
                    act = (st["protocol_check"] or {}).get("action")
                    self.assertIn(act, names, f"{p.name} 引用了未登记 action={act}")
                if isinstance(st.get("tap_img"), dict) and st["tap_img"].get("protocol_action"):
                    act = st["tap_img"]["protocol_action"]
                    self.assertIn(act, names, f"{p.name} 引用了未登记 action={act}")


if __name__ == "__main__":
    unittest.main()