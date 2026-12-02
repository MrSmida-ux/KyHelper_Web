"""内容热更新：只同步「改动过」的模板和录制任务，不下载整包、不重启。

为什么单独开一条通道：
    换 exe 那条路（core/update.py）要下 72MB 整包、退程序、PowerShell 换目录、
    重启。而日常改动绝大多数是 `assets/templates/*.png`（调坐标、换锚点）和
    `tasks/recipes/*.yaml`（补步骤），这两样**都在可写目录里**，直接覆盖文件就
    生效：模板按 mtime 自动重载（vision.Matcher._load），任务下次运行前会重新
    load_jobs。所以没必要为了改两个模板让所有人重下整包。

怎么知道哪里变了：
    拉一次 GitHub 的 git tree（一个请求，拿到全仓库每个文件的 blob sha），只挑
    WATCH 前缀下的文件，和本地算出来的 git blob sha 比对 —— 两边都是同一种 sha，
    连 manifest 都不用往仓库里塞。差几个文件就只下几个（raw.githubusercontent），
    一个模板几十 KB。

怎么不冲掉用户自己的东西：
    用户会自己录任务、自己裁模板，文件名很可能和上游撞（都叫 task_21）。
    `.content-state.json` 记着「我们上次写进去的 sha」：
      · 本地 sha == 基线 sha → 没人动过 → 可以覆盖（覆盖前还会备份一份）
      · 本地 sha != 基线 sha → 用户改过 → 跳过，日志里提示一句
      · 本地不存在但基线里有 → 用户自己删了 → 不动，别又给他塞回来
      · 本地没有、基线也没有 → 上游新增 → 直接放进去
    第一次运行没有基线，就拿当前本地文件当基线（所以旧版本的文件会被更新，
    而已经改过的文件会被当成「用户改过」保护起来）。

私有仓库：tree 接口 404。这里当「检查不到」处理，只记 debug，不影响使用。
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from core import update

DEFAULT_REPO = update.DEFAULT_REPO
DEFAULT_BRANCH = "main"
TREE_API = "https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"

# 只同步这两类：改了立刻生效，而且不牵涉 exe。
WATCH = ("assets/templates/", "tasks/recipes/")
SUFFIX = (".png", ".jpg", ".jpeg", ".json", ".yaml", ".yml")
STATE_NAME = ".content-state.json"
BACKUP_DIR = "update/content-backup"


def blob_sha(data: bytes) -> str:
    """git 的 blob sha1，和 GitHub tree 里给的值直接可比。"""
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


TEXT_SUFFIX = (".yaml", ".yml", ".json")
# 基线里的「这个文件我这儿没有，别给我加回来」标记（必须非空：空串会让
# startswith("") 永远为真，用户改动保护就整条失效）
ABSENT = "absent:"


def _norm(data: bytes, suffix: str) -> bytes:
    """文本统一按 LF 算 sha。

    Windows 上 git 默认把 .yaml/.json 签出成 CRLF，仓库里存的是 LF，不归一化的话
    每个 yaml 每次检查都会被当成「变了」，白下一遍还反复刷日志。
    """
    if suffix.lower() in TEXT_SUFFIX:
        return data.replace(b"\r\n", b"\n")
    return data


def _file_sha(p: Path, suffix: str = "") -> str | None:
    try:
        return blob_sha(_norm(p.read_bytes(), suffix or p.suffix))
    except OSError:
        return None


class ContentSync:
    """查/同步模板与录制任务。UI 线程只读 snapshot()。"""

    def __init__(self, root: Path, log, repo: str = DEFAULT_REPO,
                 branch: str = DEFAULT_BRANCH, enabled: bool = True) -> None:
        self.root = Path(root)
        self.log = log
        self.repo = repo or DEFAULT_REPO
        self.branch = branch or DEFAULT_BRANCH
        self.enabled = bool(enabled)
        self.info = {
            "ok": False, "enabled": self.enabled, "hint": "", "busy": False,
            "checked_at": 0, "applied_at": 0,
            "changed": [], "skipped": [], "added": [],
            "count": 0, "applied": 0,
        }
        self._lock = threading.RLock()
        self._busy = False

    # ---------- 对外 ----------
    def snapshot(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self.info))

    def check(self) -> dict:
        """只查差异，不落盘。"""
        return self._run(apply=False)

    def sync(self) -> dict:
        """查差异并下载落地。"""
        return self._run(apply=True)

    # ---------- 状态 ----------
    def _state_path(self) -> Path:
        return self.root / "tasks" / STATE_NAME

    def _load_state(self) -> dict:
        try:
            data = json.loads(self._state_path().read_text(encoding="utf-8"))
            files = data.get("files")
            if isinstance(files, dict):
                return {"files": {str(k): str(v) for k, v in files.items()},
                        "synced_at": float(data.get("synced_at") or 0)}
        except (OSError, ValueError):
            pass
        return {"files": {}, "synced_at": 0.0}

    def _save_state(self, st: dict) -> None:
        p = self._state_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".htmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, p)
        except OSError as e:
            self.log.debug(f"内容基线写入失败：{e}")

    # ---------- 远端 ----------
    def _fetch_tree(self, timeout: float = 15.0) -> dict[str, dict]:
        """返回 {相对路径: {"sha":..., "size":...}}，只留 WATCH 下的文件。"""
        url = TREE_API.format(repo=self.repo,
                              branch=urllib.parse.quote(self.branch, safe=""))
        with update._open(url, timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace") or "{}")
        if data.get("truncated"):
            self.log.warning("内容清单被 GitHub 截断（仓库文件太多），这次只处理拿到的部分")
        out: dict[str, dict] = {}
        for it in data.get("tree") or []:
            if it.get("type") != "blob":
                continue
            p = str(it.get("path") or "")
            if not p.startswith(WATCH) or not p.lower().endswith(SUFFIX):
                continue
            out[p] = {"sha": str(it.get("sha") or ""), "size": int(it.get("size") or 0)}
        return out

    def _fetch_raw(self, path: str, timeout: float = 25.0) -> bytes:
        url = RAW.format(repo=self.repo,
                         branch=urllib.parse.quote(self.branch, safe=""),
                         path=urllib.parse.quote(path, safe="/"))
        with update._open(url, timeout, headers={"Accept": "*/*"}) as r:
            return r.read()

    # ---------- 主流程 ----------
    def _run(self, apply: bool) -> dict:
        if not self.enabled:
            return self._finish(self._blank(hint="已在 config.yaml 里关掉内容同步"))
        with self._lock:
            if self._busy:
                return self.snapshot()
            self._busy = True
            self.info["busy"] = True
        try:
            return self._inner(apply)
        except Exception as e:                      # 兜底：这条通道出问题不能影响主流程
            if hasattr(self.log, "warning"):
                self.log.warning(f"内容同步异常：{type(e).__name__}: {e}")
            return self._finish(self._blank(hint=f"同步异常：{type(e).__name__}"))
        finally:
            with self._lock:
                self._busy = False
                self.info["busy"] = False

    def _blank(self, hint: str = "") -> dict:
        return {
            "ok": False, "enabled": self.enabled, "hint": hint,
            "checked_at": int(time.time()), "applied_at": int(self.info.get("applied_at") or 0),
            "changed": [], "skipped": [], "added": [], "count": 0, "applied": 0,
        }

    def _inner(self, apply: bool) -> dict:
        try:
            tree = self._fetch_tree()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return self._finish(self._blank("仓库暂不可访问（未公开或已改名），跳过内容同步"))
            if e.code in (403, 429):
                return self._finish(self._blank("GitHub 限流了，过一会儿再试"))
            return self._finish(self._blank(f"内容清单拉取失败：HTTP {e.code}"))
        except Exception as e:
            return self._finish(self._blank(f"连不上 GitHub（{type(e).__name__}）"))

        st = self._load_state()
        known: dict[str, str] = dict(st["files"])
        first_run = not known

        added: list[str] = []
        changed: list[str] = []
        skipped: list[str] = []

        for path in sorted(tree):
            tsha = tree[path]["sha"]
            local = self.root / path
            lsha = _file_sha(local, local.suffix)
            base = known.get(path)

            if lsha is None:
                if base is None:
                    if first_run:
                        # 一上来本地就没有：多半是用户不想要这个任务，记下这一版别再塞回来
                        known[path] = ABSENT + tsha
                    else:
                        added.append(path)      # 上游新增
                    continue
                if base.startswith(ABSENT):
                    if base[len(ABSENT):] != tsha:
                        added.append(path)      # 上游换版本了，再给一次
                    continue
                skipped.append(path)            # 有基线但本地没了 → 用户删了
                continue
            if lsha == tsha:
                known[path] = tsha              # 已经一致
                continue
            if base is not None and not base.startswith(ABSENT) and lsha != base:
                skipped.append(path)            # 用户改过
                continue
            # 本地等于基线（旧版本），或首次运行还没有基线 → 可以更新
            changed.append(path)

        if first_run:
            res_hint = "首次运行，已建立本地基线"
        else:
            res_hint = ""

        res = {
            "ok": True, "enabled": True, "hint": res_hint,
            "checked_at": int(time.time()),
            "applied_at": int(self.info.get("applied_at") or 0),
            "changed": changed, "skipped": skipped, "added": added,
            "count": len(changed) + len(added), "applied": 0,
        }

        if not apply or not res["count"]:
            # 只查不落盘时也把基线写回去：这一轮「已经一致 / 明确不要」的判断要记住
            self._save_state({"files": known, "synced_at": time.time()})
            self._log(res, applied=False)
            return self._finish(res)

        ok_n, fails = 0, []
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for path in changed + added:
            try:
                blob = self._fetch_raw(path)
                if tree[path]["size"] and len(blob) != tree[path]["size"]:
                    raise ValueError(f"大小不符 {len(blob)}≠{tree[path]['size']}")
                if tree[path]["sha"] and blob_sha(blob) != tree[path]["sha"]:
                    raise ValueError("sha 校验不通过（内容被改过或没下完）")
                self._write(path, blob, stamp)
                known[path] = tree[path]["sha"]
                ok_n += 1
            except Exception as e:
                fails.append(f"{path}（{type(e).__name__}）")
                self.log.warning(f"  内容同步失败 {path}：{e}")

        self._save_state({"files": known, "synced_at": time.time()})
        res["applied"] = ok_n
        if ok_n:
            res["applied_at"] = int(time.time())
        if fails:
            res["ok"] = False
            res["hint"] = f"{len(fails)} 个文件没下成：{', '.join(fails[:3])}"
        self._log(res, applied=True)
        return self._finish(res)

    def _write(self, rel: str, blob: bytes, stamp: str) -> None:
        dst = self.root / rel
        if dst.exists():                        # 覆盖前留一份，改坏了能拿回来
            bak = self.root / BACKUP_DIR / stamp / rel
            try:
                bak.parent.mkdir(parents=True, exist_ok=True)
                bak.write_bytes(dst.read_bytes())
            except OSError:
                pass
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".htmp")
        tmp.write_bytes(blob)
        os.replace(tmp, dst)

    # ---------- 结果 ----------
    def _finish(self, res: dict) -> dict:
        with self._lock:
            self.info.update(res)
            self.info["busy"] = False
            self.info["enabled"] = self.enabled
            return json.loads(json.dumps(self.info))

    def _log(self, res: dict, applied: bool) -> None:
        n = res["count"]
        if not n:
            msg = "内容同步：模板与任务都是最新的"
            if res.get("hint"):
                msg += f"（{res['hint']}）"
            self.log.debug(msg)
            return
        names = ", ".join((res["added"] + res["changed"])[:5])
        more = "" if n <= 5 else f" 等 {n} 个"
        self.log.info(f"{'已热更新' if applied else '发现更新'}：{names}{more}"
                      f"（模板/任务，不用重装也不用重启）")
        if res.get("skipped"):
            self.log.info(f"  跳过 {len(res['skipped'])} 个你改过/删掉的文件，不覆盖")
