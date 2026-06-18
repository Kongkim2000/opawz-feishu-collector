"""
日志模块 - 统一 JSON 行格式 + 终端彩色输出

日志文件:
  - logs/polling.log     轮询周期日志
  - logs/download.log    文件下载日志
  - logs/error.log       异常堆栈

用法:
  from logger import get_logger
  log = get_logger("polling")
  log.ok("轮询完成", new_msgs=3, elapsed_ms=412)
  log.error("下载失败", file="xxx.jpg", error="HTTP 403")
"""

import json
import os
import sys
from datetime import datetime, timezone


_LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")


def _ensure_log_dir():
    os.makedirs(_LOG_DIR, exist_ok=True)


def _ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _write(path, record: dict):
    _ensure_log_dir()
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(os.path.join(_LOG_DIR, path), "a", encoding="utf-8") as f:
        f.write(line)


# ── 终端颜色 ──────────────────────────────────────────
_GREEN = "\033[92m"
_RED = "\033[91m"
_YELLOW = "\033[93m"
_CYAN = "\033[96m"
_RESET = "\033[0m"


class _Log:
    """日志实例，绑定到一个分类文件"""

    def __init__(self, name: str):
        self._file = f"{name}.log"
        self._name = name

    def ok(self, message: str, **kwargs):
        """成功事件"""
        record = {"time": _ts(), "event": self._name, "status": "ok", "message": message, **kwargs}
        _write(self._file, record)
        print(f"[{_ts()[11:19]}] {_GREEN}✅ {message}{_RESET}", file=sys.stdout)

    def fail(self, message: str, **kwargs):
        """失败事件"""
        record = {"time": _ts(), "event": self._name, "status": "error", "message": message, **kwargs}
        _write(self._file, record)
        print(f"[{_ts()[11:19]}] {_RED}❌ {message}{_RESET}", file=sys.stderr)

    def warn(self, message: str, **kwargs):
        """警告事件"""
        record = {"time": _ts(), "event": self._name, "status": "warn", "message": message, **kwargs}
        _write(self._file, record)
        print(f"[{_ts()[11:19]}] {_YELLOW}⚠️ {message}{_RESET}", file=sys.stderr)

    def info(self, message: str, **kwargs):
        """一般信息"""
        record = {"time": _ts(), "event": self._name, "status": "info", "message": message, **kwargs}
        _write(self._file, record)
        print(f"[{_ts()[11:19]}] {_CYAN}ℹ️  {message}{_RESET}", file=sys.stdout)

    def exception(self, message: str, exc_info: Exception | None = None, **kwargs):
        """异常（写入 error.log + 自身分类日志）"""
        import traceback
        tb = "".join(traceback.format_exception(type(exc_info), exc_info, exc_info.__traceback__)) if exc_info else ""
        record = {"time": _ts(), "event": self._name, "status": "exception", "message": message, "traceback": tb, **kwargs}
        _write(self._file, record)
        _write("error.log", record)
        print(f"[{_ts()[11:19]}] {_RED}💥 {message}{_RESET}", file=sys.stderr)
        if tb:
            print(tb, file=sys.stderr)


_loggers: dict[str, _Log] = {}


def get_logger(name: str) -> _Log:
    """获取或创建日志实例"""
    if name not in _loggers:
        _loggers[name] = _Log(name)
    return _loggers[name]
