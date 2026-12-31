"""tools/reconcile_shadow.py 离线对账测试（不连浏览器）。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools import reconcile_shadow


class ReconcileShadowTest(unittest.TestCase):
    def test_parses_run_results_and_matches_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            logs = root / "logs"
            shadow = logs / "protocol-shadow"
            shadow.mkdir(parents=True)
            run = logs / "run_20261227_080000.log"
            run.write_text(
                "08:00:00  [protocol-shadow] 只读协议旁路已连接（shadow），"
                "语义日志 logs/protocol-shadow/shadow_20261227_080000.jsonl\n"
                "08:00:01  [1/2] 主线冒险\n"
                "08:00:02    协议回执 M2C_SkipStageBattle times=1，确认扫荡成功\n"
                "08:00:03  [2/2] 领取信件\n"
                "08:00:04 ========== 执行统计 ==========\n"
                "✓ 主线冒险：total:1/1\n"
                "✓ 领取信件：ok\n"
                "合计：ok 2 · 12s\n"
                "08:00:05  [protocol-shadow] 收帧 4（下行 3/上行 1/解码失败 0），"
                "语义 {'story_sweep': 1, 'mail_list': 1}，未映射下行类型 {'M2C_NewThing': 1}\n",
                encoding="utf-8",
            )
            (shadow / "shadow_20261227_080000.jsonl").write_text(
                "\n".join(json.dumps(x, ensure_ascii=False) for x in [
                    {"ts": 1, "dir": "recv", "type": "M2C_SkipStageBattle",
                     "evidence": {"kind": "story_sweep", "times": 1}},
                    {"ts": 2, "dir": "recv", "type": "M2C_LoadMail",
                     "evidence": {"kind": "mail_list", "count": 1, "mails": []}},
                ]) + "\n",
                encoding="utf-8",
            )
            (shadow / "frames_20261227_080000.jsonl").write_text(
                json.dumps({"dir": "down", "ok": True, "type": "M2C_SkipStageBattle"}) + "\n"
                + json.dumps({"dir": "down", "ok": False, "error": "bad frame"}) + "\n"
                + json.dumps({"summary": {"unmapped_down_types": {"M2C_NewThing": 1}}}) + "\n",
                encoding="utf-8",
            )
            report, summary = reconcile_shadow.build_report(logs, [run])
        self.assertIn("| 1/2 | 主线冒险 | ✓ | total:1/1 |", report)
        self.assertIn("| 2/2 | 领取信件 | ✓ | ok |", report)
        self.assertIn("story_sweep", summary["actions_hit"])
        self.assertIn("mail_load", summary["actions_hit"])
        self.assertEqual(summary["unmapped"], {"M2C_NewThing": 1})
        self.assertEqual(summary["decode_errors"], {"bad frame": 1})
        self.assertIn("协议回执：M2C_SkipStageBattle times=1", report)
        self.assertIn("| M2C_NewThing | 1 |", report)


if __name__ == "__main__":
    unittest.main()