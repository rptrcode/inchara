from __future__ import annotations

from collections import deque
from datetime import datetime
from threading import Lock

_LOCK = Lock()
_SYSTEM_LOGS: deque[str] = deque(maxlen=500)


def format_log_line(source: str, message: str) -> str:
    ts = datetime.now().strftime("%H:%M:%S")
    return f"[{ts}] [{source}] {message}"


def log_system(source: str, message: str) -> str:
    line = format_log_line(source, message)
    with _LOCK:
        _SYSTEM_LOGS.append(line)
    return line


def get_system_logs() -> str:
    with _LOCK:
        return "\n".join(_SYSTEM_LOGS)


def clear_system_logs() -> None:
    with _LOCK:
        _SYSTEM_LOGS.clear()
