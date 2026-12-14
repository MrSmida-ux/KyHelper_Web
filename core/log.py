"""日志 + 失败现场存档。"""
from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

DEFAULT_RETENTION_DAYS = 7.0
CLEANUP_INTERVAL_SECONDS = 24 * 3600


def _retention_days(value) -> float:
    """0/负数关闭清理；配置写坏时用 7 天，不能因此阻止程序启动。"""
    if value is None or value == "":
        return DEFAULT_RETENTION_DAYS
    try:
        days = float(value)
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return days if days > 0 else 0.0


def _active_log_files() -> set[Path]:
    """当前进程仍打开的日志文件，即使 mtime 很旧也不能删。"""
    active: set[Path] = set()
    for name in ("gamebot", ""):
        logger = logging.getLogger(name)
        for handler in logger.handlers:
            if isinstance(handler, logging.FileHandler):
                try:
                    active.add(Path(handler.baseFilename).resolve())
                except (OSError, ValueError):
                    pass
    return active


def cleanup_old_logs(log_dir: str | Path = "logs", retention_days=DEFAULT_RETENTION_DAYS,
                     now: float | None = None,
                     active_files: Iterable[str | Path] | None = None) -> dict:
    """删除 logs 目录内早于保留期限的普通文件，不递归到目录链接。

    运行日志、失败截图、手动截图和分析报告都在这个目录下，按 mtime 判断。
    目录结构、配置、模板和登录数据不在清理范围内。单个文件删除失败只计数，
    不向任务流程抛异常；Windows 上被其他进程占用的文件通常会留到下一轮。
    """
    days = _retention_days(retention_days)
    result = {"deleted": 0, "bytes": 0, "failed": 0, "skipped_active": 0,
              "enabled": days > 0}
    if days <= 0:
        return result

    root = Path(log_dir)
    try:
        root = root.resolve()
    except OSError:
        return result
    if not root.is_dir():
        return result

    protected = _active_log_files()
    for item in active_files or ():
        try:
            protected.add(Path(item).resolve())
        except (OSError, TypeError, ValueError):
            continue

    cutoff = (time.time() if now is None else float(now)) - days * 86400.0
    try:
        files = list(root.rglob("*"))
    except OSError:
        return result

    for path in files:
        try:
            # 不跟随符号链接，也不处理目录；resolve 后再确认仍在 logs 内。
            if path.is_symlink() or not path.is_file():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                continue
            if resolved in protected:
                result["skipped_active"] += 1
                continue
            stat = path.stat()
            if stat.st_mtime >= cutoff:
                continue
            size = max(0, int(stat.st_size))
            path.unlink()
            result["deleted"] += 1
            result["bytes"] += size
        except FileNotFoundError:
            # 另一个清理进程刚删掉，不算失败。
            continue
        except OSError:
            result["failed"] += 1
    return result


class LogCleaner:
    """面板运行期间每天清理一次；程序退出时后台线程随之结束。"""

    def __init__(self, log: logging.Logger, log_dir: str | Path = "logs",
                 retention_days=DEFAULT_RETENTION_DAYS,
                 interval_seconds: float = CLEANUP_INTERVAL_SECONDS) -> None:
        self.log = log
        self.log_dir = log_dir
        self.retention_days = _retention_days(retention_days)
        self.interval_seconds = max(60.0, float(interval_seconds))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def cleanup_once(self) -> dict:
        result = cleanup_old_logs(self.log_dir, self.retention_days)
        if result["deleted"]:
            mb = result["bytes"] / 1024 / 1024
            self.log.info(f"日志清理：删除 {result['deleted']} 个超过 "
                          f"{self.retention_days:g} 天的文件，释放 {mb:.1f} MB")
        if result["failed"]:
            self.log.debug(f"日志清理：{result['failed']} 个文件被占用或无法删除，下次再试")
        return result

    def start(self) -> None:
        if self.retention_days <= 0 or self._thread is not None:
            return

        def loop() -> None:
            while not self._stop.wait(self.interval_seconds):
                try:
                    self.cleanup_once()
                except Exception as exc:  # 清理绝不能影响面板和游戏任务
                    self.log.debug(f"日志清理异常：{type(exc).__name__}: {exc}")

        self._thread = threading.Thread(target=loop, name="log-cleaner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def setup(level: str = "INFO", log_dir: str = "logs",
          retention_days=DEFAULT_RETENTION_DAYS) -> logging.Logger:
    # Windows 控制台默认 GBK，中文日志会炸，强制 UTF-8
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream and (stream.encoding or "").lower() not in ("utf-8", "utf8"):
                stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("gamebot")
    log.setLevel(getattr(logging, level.upper(), logging.INFO))
    log.handlers.clear()

    fmt = logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S")

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    log.addHandler(sh)

    fh = logging.FileHandler(
        Path(log_dir) / f"run_{time.strftime('%Y%m%d_%H%M%S')}.log", encoding="utf-8"
    )
    fh.setFormatter(fmt)
    log.addHandler(fh)

    cleaner = LogCleaner(log, Path(log_dir), retention_days)
    result = cleaner.cleanup_once()
    if result["deleted"]:
        log.info(f"本次启动已清理 {result['deleted']} 个过期日志/截图文件")
    return log


def save_shot(img: np.ndarray, tag: str, out_dir: str = "logs/fails") -> str:
    """把当前画面存盘，用于排查"为什么没认出来"。"""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:40]
    path = Path(out_dir) / f"{time.strftime('%H%M%S')}_{safe}.png"
    ok, buf = cv2.imencode(".png", img)
    if ok:
        buf.tofile(str(path))  # 支持中文路径
    return str(path)
