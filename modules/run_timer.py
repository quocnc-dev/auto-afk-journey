"""Hẹn giờ dừng bot: sau N giờ chạy thì tự dừng an toàn (0 = tắt)."""

import threading
import time
from typing import Callable

import config


def parseRunLimitHours(label: str) -> float:
    """'3h' -> 3.0, '1.5h' -> 1.5, 'Tắt'/rác -> 0 (không hẹn giờ)."""
    try:
        return max(0.0, float(str(label).strip().lower().rstrip("h").replace(",", ".")))
    except ValueError:
        return 0.0


def formatHours(hours: float) -> str:
    return f"{hours:g}h"


def formatRemaining(seconds: float) -> str:
    total = int(seconds + 0.999)
    h, rem = divmod(total, 3600)
    return f"{h}:{rem // 60:02d}:{rem % 60:02d}"


class RunTimer:
    """Gọi onExpire đúng một lần sau `seconds` giây; cancel() khi bot dừng sớm."""

    def __init__(self):
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self.deadline = 0.0          # time.monotonic(); 0 = không hẹn giờ
        self.expired = False

    def start(self, seconds: float, onExpire: Callable[[], None]):
        self.cancel()
        self.expired = False
        if seconds <= 0:
            return
        with self._lock:
            self.deadline = time.monotonic() + seconds
            timer = threading.Timer(seconds, self._fire, args=(onExpire,))
            timer.daemon = True
            self._timer = timer
        timer.start()

    def _fire(self, onExpire: Callable[[], None]):
        with self._lock:
            if self._timer is None or self._timer is not threading.current_thread():
                return  # đã bị cancel / thay bằng timer mới
            self.expired = True
        onExpire()

    def cancel(self):
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self.deadline = 0.0

    def remaining(self) -> float | None:
        """Số giây còn lại, None nếu không hẹn giờ."""
        deadline = self.deadline
        return max(0.0, deadline - time.monotonic()) if deadline else None


DEFAULT_RUN_LIMIT_SEC = parseRunLimitHours(config.DEFAULT_RUN_TIMER) * 3600
