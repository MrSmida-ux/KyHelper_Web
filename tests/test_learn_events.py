from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
import yaml

from tools import learn_events as le

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOOL = PROJECT_ROOT / "tools" / "learn_events.py"


class LearnEventsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="learn-events-中文-")
        self.root = Path(self._tmp.name)
        (self.root / "assets" / "templates").mkdir(parents=True)
        (self.root / "tasks" / "recipes" / "_embedded").mkdir(parents=True)
        (self.root / "logs" / "fails").mkdir(parents=True)
        (self.root / "logs" / "shots").mkdir(parents=True)
        # 这些是用户配置的哨兵：离线工具绝不能写入。
        (self.root / "tasks" / "options.json").write_text('{"keep": true}', encoding="utf-8")
        (self.root / "tasks" / "selection.json").write_text('["keep"]', encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_png(self, relative: str, color: tuple[int, int, int] = (20, 40, 60)) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        image = np.zeros((10, 20, 3), dtype=np.uint8)
        image[:] = color
        ok, encoded = cv2.imencode(".png", image)
        self.assertTrue(ok)
        encoded.tofile(str(path))  # 与实现一致，覆盖中文临时目录。
        return path

    def write_template(self, name: str, x: int, y: int) -> None:
        self.write_png(f"assets/templates/{name}.png")
        (self.root / f"assets/templates/{name}.json").write_text(
            json.dumps({"ref_w": 2560, "ref_h": 1440, "x": x, "y": y}),
            encoding="utf-8",
        )

    def write_recipe(self, name: str, data: dict) -> Path:
        path = self.root / "tasks" / "recipes" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                        encoding="utf-8")
        return path

    def populate_minimal_repo(self) -> None:
        # 20x10，左上角 (100, 200)，中心 (110, 205)。
        self.write_template("btn_ok", 100, 200)
        # 第二张模板供相邻 wait 推断。
        self.write_template("wait_next", 500, 600)
        self.write_recipe("demo.yaml", {
            "key": "demo",
            "name": "演示",
            "steps": [
                {"tap_img": {"target": "btn_ok", "at": [1110, 705], "timeout": 6}},
                {"wait_stable": 2},
                {"wait": "wait_next"},
                {"if": {
                    "target": "wait_next",
                    "then": [
                        {"tap_img": {"target": "btn_ok", "at": [120, 230]}},
                    ],
                    "else": [
                        {"note": "不能把 else 当成 then 的结果"},
                    ],
                }},
                {"tap_img": {"target": "missing_template", "at": [1, 2]}},
            ],
        })
        self.write_recipe("_embedded/extra.yaml", {
            "key": "extra",
            "steps": [{"tap_img": "btn_ok"}],
        })
        # 坏 YAML 不应阻断其他配方。
        (self.root / "tasks/recipes/broken.yaml").write_text("steps: [\n", encoding="utf-8")
        # 坏 JSON 也应被隔离；图片仍可进入清单。
        self.write_png("assets/templates/bad_meta.png")
        (self.root / "assets/templates/bad_meta.json").write_text("{bad", encoding="utf-8")

    def test_inventory_references_offset_and_bad_files(self) -> None:
        self.populate_minimal_repo()
        result = le.analyze(self.root, no_images=True)
        inventory = result["inventory"]

        btn = inventory["templates"]["btn_ok"]
        self.assertEqual(btn["image_size"], [20, 10])
        self.assertEqual(btn["xy"], [100, 200])
        self.assertEqual(btn["ref"], [2560, 1440])

        demo_refs = [r for r in btn["references"] if r["recipe"].endswith("demo.yaml")]
        self.assertEqual(len(demo_refs), 2)
        first = next(r for r in demo_refs if r["step_path"] == "main[0]")
        self.assertEqual(first["click_offset"], [1000, 500])
        self.assertEqual(first["at"], [1110, 705])
        nested = next(r for r in demo_refs if ".then[0]" in r["step_path"])
        self.assertEqual(nested["click_offset"], [10, 25])
        self.assertIn("tasks/recipes/demo.yaml", btn["recipes"])
        self.assertIn("tasks/recipes/_embedded/extra.yaml", btn["recipes"])

        unresolved = {(r["template"], r["recipe"]) for r in inventory["unresolved_references"]}
        self.assertIn(("missing_template", "tasks/recipes/demo.yaml"), unresolved)
        self.assertTrue(any(e["kind"] == "bad_recipe" for e in result["report"]["errors"]))
        self.assertTrue(any(e["kind"] == "bad_template_json" for e in result["report"]["errors"]))

        # 原子输出的 JSON 可重新解析。
        saved = json.loads((self.root / "tasks/recipes/_states/inventory.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], le.SCHEMA_VERSION)
        self.assertEqual(saved["template_count"], 3)

    def test_drafts_are_inferred_unknown_and_protect_manual_rules(self) -> None:
        self.populate_minimal_repo()
        # locked.yaml 对应一个已有非草案规则，工具不得覆盖。
        self.write_recipe("locked.yaml", {
            "key": "locked", "steps": [{"tap_img": "btn_ok"}],
        })
        draft_dir = self.root / "tasks/recipes/_states/drafts"
        draft_dir.mkdir(parents=True, exist_ok=True)
        protected_path = draft_dir / "locked.yaml"
        protected_text = "draft: false\nevents:\n  - id: manual\n    consumable: consume\n"
        protected_path.write_text(protected_text, encoding="utf-8")

        result = le.analyze(self.root, no_images=True)
        draft_path = draft_dir / "demo.yaml"
        document = yaml.safe_load(draft_path.read_text(encoding="utf-8"))
        self.assertIs(document["draft"], True)
        self.assertEqual(document["evidence"], "inferred")
        self.assertEqual(document["consumable"], "unknown")
        self.assertTrue(document["needs_sample"])
        self.assertGreaterEqual(len(document["events"]), 3)

        first = document["events"][0]
        self.assertEqual(first["evidence"], "inferred")
        self.assertEqual(first["consumable"], "unknown")
        self.assertTrue(first["needs_sample"])
        self.assertEqual(first["click_offset"], [1000, 500])
        self.assertEqual(first["outcome_candidates"][0]["template"], "wait_next")
        self.assertIn("no_post_click_result_screenshot", first["sample_reasons"])
        # 相邻关系只能来自同一分支。
        nested_event = next(e for e in document["events"] if ".then[0]" in e["step_path"])
        self.assertEqual(nested_event["outcome_candidates"], [])

        self.assertEqual(protected_path.read_text(encoding="utf-8"), protected_text)
        self.assertTrue(any(d["status"] == "protected" and d["recipe"].endswith("locked.yaml")
                            for d in result["report"]["drafts"]))

        # 第二次运行应识别为未变化，而不是重写或提升证据等级。
        again = le.analyze(self.root, no_images=True)
        self.assertGreaterEqual(again["report"]["summary"]["draft_unchanged"], 2)
        self.assertEqual(yaml.safe_load(draft_path.read_text(encoding="utf-8"))["evidence"],
                         "inferred")

        self.assertEqual(json.loads((self.root / "tasks/options.json").read_text("utf-8")),
                         {"keep": True})
        self.assertEqual(json.loads((self.root / "tasks/selection.json").read_text("utf-8")),
                         ["keep"])

    def test_log_parsing_counts_required_patterns(self) -> None:
        self.populate_minimal_repo()
        log = self.root / "logs/run_demo.log"
        log.write_text(
            "\x1b[32m✓ 找到 btn_ok@(110,205) 相似度=0.987\x1b[0m\n"
            "→ 点击 [btn_ok] @(1110,705) 相似度 0.987\n"
            "✓ 找到 [wait_next]\n"
            "失败：等待 [wait_next] 超时 10s\n"
            "02. tap_img btn_ok 没等到，重点上一步后再试（第 1 次）\n"
            "不再重点上一步 [btn_ok]：消耗/未知动作结果未确认\n"
            "失败：等待 [missing_template] 超时 6s\n",
            encoding="utf-8",
        )
        logs = le.parse_logs(self.root, [])
        self.assertEqual(logs["success_hits"], 2)
        self.assertEqual(logs["clicks"], 1)
        self.assertEqual(logs["timeouts"], 2)
        self.assertEqual(logs["retaps"], 1)
        self.assertEqual(logs["retap_suppressed"], 1)
        self.assertEqual(logs["by_template"]["btn_ok"]["success_hits"], 1)
        self.assertEqual(logs["by_template"]["btn_ok"]["clicks"], 1)
        self.assertEqual(logs["by_template"]["btn_ok"]["retaps"], 1)
        self.assertEqual(logs["by_template"]["btn_ok"]["retap_suppressed"], 1)
        self.assertEqual(logs["by_template"]["wait_next"]["timeouts"], 1)
        self.assertAlmostEqual(logs["by_template"]["btn_ok"]["avg_score"], 0.987)
        self.assertEqual(len(logs["timeout_events"]), 2)

    def test_bad_screenshot_is_unknown_and_does_not_stop_replay(self) -> None:
        self.populate_minimal_repo()
        bad = self.root / "logs/fails/120000_timeout_btn_ok.png"
        bad.write_bytes(b"not a png")

        class FakeMatch:
            def __init__(self, name: str, score: float) -> None:
                self.name = name
                self.score = score
                self.cx, self.cy = 10, 20
                self.x, self.y, self.w, self.h = 0, 0, 5, 5

        class FakeMatcher:
            def __init__(self, *_args, **_kwargs) -> None:
                self.roi = True

            def find(self, _screen, name, threshold=None):
                return FakeMatch(name, 0.5)

        errors: list[dict] = []
        result = le.replay_screenshots(
            self.root,
            {"btn_ok": {"image_size": [20, 10]}},
            enabled=True,
            limit=1,
            errors=errors,
            matcher_factory=lambda _root: FakeMatcher,
        )
        self.assertEqual(result["selected"], 1)
        self.assertEqual(result["unknown"], 1)
        self.assertEqual(result["failures"][0]["status"], "unknown")
        self.assertTrue(result["failures"][0]["error"])

    def test_cli_no_images_and_limit_validation(self) -> None:
        self.populate_minimal_repo()
        bad_shot = self.root / "logs/fails/bad.png"
        bad_shot.write_bytes(b"bad")
        command = [sys.executable, str(TOOL), "--root", str(self.root),
                   "--no-images", "--limit-shots", "1"]
        completed = subprocess.run(command, cwd=self.root, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace",
                                   timeout=60)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("离线学习完成", completed.stdout)
        report_path = self.root / "logs/state-learning-report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(report["screenshots"]["enabled"])
        self.assertEqual(report["screenshots"]["skipped"], 1)
        self.assertTrue(report["offline"])
        self.assertFalse(report["game_session_created"])

        invalid = subprocess.run(
            [sys.executable, str(TOOL), "--root", str(self.root), "--limit-shots", "-1"],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60,
        )
        self.assertNotEqual(invalid.returncode, 0)


if __name__ == "__main__":
    unittest.main()
