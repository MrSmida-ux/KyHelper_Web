"""静态防线：tasks/ 与 core/ 模块里不允许出现未导入/未定义的全局名。

背景：2026-12-27 实跑连续踩到 `ensure_home`（体力）与
`ensure_home/is_connecting/wait_connecting/...`（救援）漏导入，单测没覆盖到函数入口，
到真实任务才 NameError。这里用标准库 symtable 做零依赖全量扫描，防止复制代码时再漏。
"""
from __future__ import annotations

import builtins
import symtable
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOW = {"__file__", "__name__", "__doc__", "__package__"}


def _missing_globals(path: Path) -> dict[str, set[str]]:
    src = path.read_text(encoding="utf-8")
    st = symtable.symtable(src, str(path), "exec")
    top = {s.get_name() for s in st.get_symbols()
           if s.is_assigned() or s.is_imported() or s.is_namespace()}
    missing: dict[str, set[str]] = {}

    def walk(t):
        for s in t.get_symbols():
            name = s.get_name()
            if (s.is_global() and not s.is_assigned()
                    and name not in top and name not in ALLOW
                    and not hasattr(builtins, name)):
                missing.setdefault(name, set()).add(t.get_name())
        for c in t.get_children():
            walk(c)

    walk(st)
    return missing


class StaticNamesTest(unittest.TestCase):
    def test_no_undefined_globals_in_tasks_and_core(self):
        bad = {}
        for sub in ("tasks", "core"):
            for p in sorted((ROOT / sub).glob("*.py")):
                m = _missing_globals(p)
                if m:
                    bad[f"{sub}/{p.name}"] = {k: sorted(v) for k, v in m.items()}
        self.assertEqual({}, bad)


if __name__ == "__main__":
    unittest.main()