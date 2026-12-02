"""Gỡ kẹt khi bot đứng ở màn hình lạ (vd: lỡ mở trang chi tiết tướng, màn chờ 'Nhấn để tiếp tục').

Trước đây bot chỉ đứng nhìn tới hết 20 phút rồi tự dừng. Giờ:
- Màn chờ 'Nhấn để tiếp tục' (game ngủ khi treo lâu) -> bấm giữa màn hình ngay.
- Không nhận ra màn hình liên tục UNKNOWN_RECOVER_STREAK vòng -> thử thoát ra: lần lẻ nhấn ESC,
  lần chẵn bấm mũi tên '←' góc dưới trái; lặp lại mỗi UNKNOWN_RECOVER_EVERY vòng.
"""

import config
from modules.debug_snapshot import saveSnapshot


def handleUnknownScreen(bot, st, screen, originX, originY, items, rect, streak, findKeyFn, clickSettleFn, escapeFn) -> bool:
    """Xử lý 1 vòng không nhận ra màn hình. Trả True nếu đã thao tác (vòng lặp nên quét lại ngay)."""
    h, w = screen.shape[:2]
    if findKeyFn(bot, items, "tap_continue"):
        st.markProgress("tap_continue")
        bot._log("🖱 Màn chờ 'Nhấn để tiếp tục' — bấm giữa màn hình để vào lại game...")
        clickSettleFn(bot, originX + w // 2, originY + h // 2, rect, screen, 2.0)
        return True

    bot._log("⏳ Đang theo dõi trận đấu hoặc trạng thái game...")
    if streak == config.DEBUG_UNKNOWN_STREAK:
        saveSnapshot(bot, "unknown_screen", screen, items, rect, extra={"lastState": st.lastStateKey})
    start, every = config.UNKNOWN_RECOVER_STREAK, config.UNKNOWN_RECOVER_EVERY
    if streak < start or (streak - start) % every:
        return False
    attempt = (streak - start) // every + 1
    if attempt % 2:
        bot._log(f"↩️ Kẹt ở màn hình lạ {streak} vòng — nhấn ESC để thoát ra (lần {attempt})...")
        escapeFn(bot)
    else:
        bx, by = config.UNKNOWN_BACK_ARROW
        x, y = originX + int(w * bx), originY + int(h * by)
        bot._log(f"↩️ Kẹt ở màn hình lạ {streak} vòng — bấm mũi tên '←' góc dưới trái ({x}, {y}) (lần {attempt})...")
        clickSettleFn(bot, x, y, rect, screen, 2.0)
    return True
