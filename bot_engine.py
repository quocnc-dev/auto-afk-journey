"""
State Machine - Logic bot AFK Journey.
IDLE -> LAUNCH_GAME (tìm cửa sổ game) -> AUTO_AFK (OCR + neo tọa độ) -> DONE / ERROR.
"""

import time
import threading
import logging
import traceback
from collections import deque
from enum import Enum, auto
from typing import Callable

import config
from vision import ScreenCapture
from controller import Controller
from ocr_engine import OcrEngine
from window_manager import (
    findGameWindow,
    focusGameWindow,
    getClientRectScreen,
    hasInputPermission,
    isPointInClientRect,
    isWindowForeground,
    openMacAccessibilitySettings,
    requestInputPermission,
)
from modules.auto_afk import run_auto_afk
from modules.debug_snapshot import DebugSnapshotter, IssueTracker, slugify
from modules.run_timer import DEFAULT_RUN_LIMIT_SEC, RunTimer, formatHours
from modules.system_helpers import BotSystemGuard

logger = logging.getLogger("AFK_Bot")


class State(Enum):
    IDLE = auto()
    LAUNCH_GAME = auto()
    AUTO_AFK = auto()
    DONE = auto()
    ERROR = auto()


class BotEngine:
    """
    Engine điều phối toàn bộ logic bot theo mô hình State Machine.
    Chạy trên thread riêng, giao tiếp với UI qua callback.
    """

    def __init__(self, log_callback: Callable[[str], None] = None, prompt_callback=None, progress_callback=None):
        self.capture = ScreenCapture()
        self.ocr = OcrEngine(config.OCR_FUZZY_THRESHOLD)
        self.ctrl = Controller(delay_after_click=config.DELAY_AFTER_CLICK)
        self.debugSnap = DebugSnapshotter()
        self.issues = IssueTracker()
        self.recentLogs: deque[str] = deque(maxlen=config.DEBUG_RECENT_LOG_LINES)
        self._lastCapture = (None, 0, 0, None)
        self._savingIssue = False
        self.log_callback = log_callback or (lambda msg: None)
        self.prompt_callback = prompt_callback
        self.progress_callback = progress_callback
        self.state = State.IDLE
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.task_auto_afk = True
        self.failThreshold, self.preferChallengeStart = config.DEFAULT_FAIL_THRESHOLD, True
        self.maxStuckSwitches, self.keepAwakeEnabled, self.notifyEnabled = config.MAX_STUCK_MODE_SWITCHES, True, False
        self.lastStopReason, self._sysGuard = "", BotSystemGuard()
        self.runLimitSec, self.runTimer = DEFAULT_RUN_LIMIT_SEC, RunTimer()

    def start(self):
        """Bắt đầu chạy bot"""
        if self._thread and self._thread.is_alive():
            self._log("⚠️ Bot đang chạy rồi!")
            return
        self._stop_event.clear()
        self.state = State.LAUNCH_GAME
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="BotEngine")
        self._thread.start()
        self._log("🚀 Bot đã khởi động (Chế độ OCR - không cần template)!")
        self.runTimer.start(self.runLimitSec, self._onTimeUp)
        if self.runLimitSec > 0:
            self._log(f"⏰ Hẹn giờ: tự dừng sau {formatHours(self.runLimitSec / 3600)}.")

    def stop(self):
        """Dừng bot (graceful)"""
        self._stop_event.set()
        self._log("🛑 Đang dừng bot...")

    def _onHotkeyStop(self):
        if not self._stop_event.is_set():
            self._log(f"⌨️ Đã nhấn phím tắt {config.STOP_HOTKEY_LABEL} — dừng bot khẩn cấp!")
            self.stop()

    def _onTimeUp(self):
        if not self._stop_event.is_set():
            self.lastStopReason = f"Đã chạy đủ {formatHours(self.runLimitSec / 3600)} theo hẹn giờ."
            self._log(f"⏰ Hết giờ hẹn ({formatHours(self.runLimitSec / 3600)}) — tự dừng bot.")
            self.stop()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def captureGameScreen(self):
        """
        Chụp riêng vùng client của cửa sổ game AFK Journey khi đang foreground.
        Không fallback toàn màn hình hoặc chụp khi bị cửa sổ khác che.
        """
        hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
        if not hwnd or not isWindowForeground(hwnd):
            return None, 0, 0, None
        rect = getClientRectScreen(hwnd)
        if rect is None:
            return None, 0, 0, None
        img, originX, originY = self.capture.capture_window(rect)
        self._lastCapture = (img, originX, originY, rect)
        return img, originX, originY, rect

    def peekScreen(self):
        """Chụp nhanh cửa sổ game (không OCR) để kiểm tra màn hình đã đổi sau click."""
        return self.captureGameScreen()[0]

    def isGameForeground(self) -> bool:
        """Cửa sổ game có đang ở trên cùng (focus) không — dùng để chẩn đoán popup tự hiện."""
        hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
        return bool(hwnd) and isWindowForeground(hwnd)

    def canInteractAt(self, x: int, y: int, expectedRect: tuple[int, int, int, int] | None = None) -> bool:
        """Kiểm tra cửa sổ game đang foreground, đúng rect đã chụp và chứa điểm (x, y)."""
        if self._stop_event.is_set():
            return False
        hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
        if not hwnd or not isWindowForeground(hwnd):
            return False
        rect = getClientRectScreen(hwnd)
        if expectedRect is not None and rect != expectedRect:
            return False
        return isPointInClientRect(rect, x, y)

    def canSendKey(self) -> bool:
        """Kiểm tra chưa Stop và cửa sổ game đang ở foreground trước khi gửi phím."""
        if self._stop_event.is_set():
            return False
        hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
        return bool(hwnd) and isWindowForeground(hwnd)

    def _run_loop(self):
        self.lastStopReason = ""
        self._sysGuard.start(self.keepAwakeEnabled, self._onHotkeyStop)
        try:
            while not self._stop_event.is_set():
                if self.state == State.LAUNCH_GAME:
                    self._state_launch_game()
                elif self.state == State.AUTO_AFK:
                    self._state_auto_afk()
                elif self.state == State.DONE:
                    self._log("✅ Hoàn thành tất cả nhiệm vụ hôm nay!")
                    break
                elif self.state == State.ERROR:
                    self._log("❌ Bot gặp lỗi, đã dừng.")
                    break
                elif self.state == State.IDLE:
                    break
        except Exception as e:
            self._log(f"💥 Lỗi không xử lý được: {e}")
            logger.exception("Lỗi không xử lý được trong BotEngine")
            self.saveIssueBundle("crash", str(e), tracebackText=traceback.format_exc())
            self.state = State.ERROR
        finally:
            self._sysGuard.stop()
            self.runTimer.cancel()
            if self.runTimer.expired and self.state != State.ERROR:
                self.state = State.DONE   # hết giờ hẹn = hoàn tất (gửi thông báo, UI hiện DONE)
            elif self._stop_event.is_set() and self.state not in (State.ERROR, State.DONE):
                self.state = State.IDLE
            self._sysGuard.notifyFinish(self.state.name, self.lastStopReason, self.notifyEnabled)
            self._log("🔴 Bot đã dừng.")

    def _state_launch_game(self):
        self._log("🎮 Kiểm tra cửa sổ game đang chạy...")

        hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
        if hwnd:
            focusGameWindow(hwnd)
            if self._stop_event.wait(0.3):
                return
            rect = getClientRectScreen(hwnd)
            if rect and isWindowForeground(hwnd):
                if not hasInputPermission():
                    requestInputPermission()
                    self._log("⚠️ Thiếu quyền Trợ năng (Accessibility) trên macOS — bot chưa thể click chuột!")
                    accMsg = (
                        "Bot chưa có quyền Trợ năng (Accessibility) trên macOS nên click chuột vào game bị chặn.\n\n"
                        "Vui lòng:\n"
                        "1. Mở System Settings → Privacy & Security → Accessibility.\n"
                        "2. Bật quyền cho AFKJourneyBot (nếu vừa cập nhật bản mới, hãy tắt/xóa rồi thêm lại).\n"
                        "3. Bấm OK để bot kiểm tra lại, hoặc Cancel để dừng bot."
                    )
                    if self.prompt_callback is not None:
                        openMacAccessibilitySettings()
                    self._askUser("Yêu cầu quyền Trợ năng (macOS)", accMsg)
                    return
                self._log(f"✅ Đã bắt được cửa sổ '{config.GAME_WINDOW_TITLE}' ({rect[2]}x{rect[3]}), tiếp tục...")
                self.state = State.AUTO_AFK if self.task_auto_afk else State.DONE
                return

        # Game chưa mở hoặc hệ điều hành từ chối đưa lên foreground → báo người dùng
        self._log("⚠️ Cửa sổ game chưa sẵn sàng hoặc chưa ở trên cùng! Đang chờ người dùng...")
        promptMsg = (
            f"Không thể tự đưa cửa sổ '{config.GAME_WINDOW_TITLE}' lên trên cùng hoặc game chưa mở.\n\n"
            "Vui lòng:\n"
            "1. Mở game AFK Journey lên và bấm chuột vào cửa sổ game để đưa lên trên cùng.\n"
            "2. Đảm bảo game đã vào sảnh chính và không bị thu nhỏ.\n"
            "3. Bấm OK rồi bấm vào cửa sổ game trong vòng "
            f"{config.LAUNCH_FOREGROUND_WAIT:.0f} giây, hoặc Cancel để dừng bot."
        )
        if not self._askUser("Yêu cầu mở / focus game", promptMsg):
            return
        # Vừa đóng hộp thoại thì focus đang ở app bot -> kiểm tra lại ngay luôn thất bại và hỏi lại liên tục.
        # Chờ người dùng bấm vào game (tối đa LAUNCH_FOREGROUND_WAIT giây) rồi mới kiểm tra lại.
        self._log(f"⏳ Chờ bạn bấm vào cửa sổ game (tối đa {config.LAUNCH_FOREGROUND_WAIT:.0f}s)...")
        deadline = time.monotonic() + config.LAUNCH_FOREGROUND_WAIT
        while time.monotonic() < deadline:
            hwnd = findGameWindow(config.GAME_WINDOW_TITLE)
            if hwnd and isWindowForeground(hwnd):
                break
            if self._stop_event.wait(0.5):
                return
        self._log("🔄 Đang kiểm tra lại cửa sổ game...")

    def _askUser(self, title: str, message: str) -> bool:
        """Hỏi người dùng qua hộp thoại OK/Cancel. Cancel -> dừng bot (hộp thoại modal chặn cả nút Stop). Trả về True nếu tiếp tục."""
        if self._stop_event.is_set():
            return False
        if self.prompt_callback is None:
            return not self._stop_event.wait(3.0)
        if self.prompt_callback(title, message) is False:
            self._log("🛑 Bạn đã chọn dừng bot từ hộp thoại.")
            if not self._stop_event.is_set():  # UI có thể đã gọi stop() khi bấm Cancel
                self.stop()
            return False
        return not self._stop_event.is_set()

    def _state_auto_afk(self):
        """Chạy nhánh nhiệm vụ Auto AFK và cập nhật trạng thái DONE/IDLE/ERROR chính xác."""
        try:
            success = run_auto_afk(self)
            if self._stop_event.is_set():
                self.state = State.IDLE
            elif success:
                self._log("✅ Auto AFK hoàn thành thành công!")
                self.state = State.DONE
            else:
                self._log("❌ Auto AFK dừng do timeout hoặc mất cửa sổ game.")
                self.state = State.ERROR
        except Exception as e:
            self._log(f"❌ Lỗi khi chạy Auto AFK: {e}")
            logger.exception("Lỗi trong run_auto_afk")
            self.saveIssueBundle("crash", str(e), tracebackText=traceback.format_exc())
            self.state = State.ERROR

    def saveIssueBundle(self, reason: str, message: str, count: int | None = None, tracebackText: str | None = None):
        """Lưu gói debug: ảnh game mới nhất + OCR + log gần nhất + chuột/focus/trạng thái (+ traceback nếu crash)."""
        if self._savingIssue:
            return None
        self._savingIssue = True
        try:
            fresh = self.captureGameScreen() if not self._stop_event.is_set() else (None, 0, 0, None)
            screen, ox, oy, rect = fresh if fresh[0] is not None else self._lastCapture
            try:
                items = self.ocr.scanImage(screen, originX=ox, originY=oy) if screen is not None else []
            except Exception:
                items = []
            extra = {
                "message": message, "count": count, "windowSeconds": config.ISSUE_WINDOW_SECONDS,
                "state": self.state.name, "lastClick": self.ctrl.lastClick, "cursor": self.ctrl.cursorPos(),
                "gameForeground": self.isGameForeground(), "traceback": tracebackText,
                "recentLogs": list(self.recentLogs),
            }
            path = self.debugSnap.save(reason, screen, items, rect, extra, allowNoImage=True)
            if path:
                what = "Bot crash" if reason == "crash" else f"Lỗi lặp lại {count} lần"
                self._log(f"📸 {what} → đã lưu gói debug: {path}")
            return path
        except Exception:
            logger.exception("Không lưu được gói debug")
            return None
        finally:
            self._savingIssue = False

    def _log(self, msg: str):
        timestamp = time.strftime("%H:%M:%S")
        full_msg = f"[{timestamp}] {msg}"
        logger.info(msg)
        self.recentLogs.append(full_msg)
        self.log_callback(full_msg)
        hit = self.issues.observe(msg)
        if hit is not None:
            self.saveIssueBundle(f"repeat_{slugify(hit[0], 40)}", msg, count=hit[1])
