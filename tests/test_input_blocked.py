"""
Regression (Windows, 01/12): game chạy quyền Administrator -> UIPI nuốt SendInput nhưng vẫn báo thành công.
Log ghi 'Click Thách Đấu Huyền Linh SV' mà chuột đứng yên ở nút Start của bot (video 17:39:52).
Bot phải phát hiện chuột không tới điểm click, không coi là đã click, và báo người dùng chạy bằng quyền Admin.
"""

import os
import unittest

import controller
from modules.game_actions import safeClick
from tests.test_ocr_and_logic import MockBot


class TestCursorLanded(unittest.TestCase):

    def setUp(self):
        self.orig = (controller.sys.platform, controller.getCursorPos, controller._moveCursor,
                     controller._sendMouseClick)
        self.clicks = []
        controller._moveCursor = lambda x, y: True
        controller._sendMouseClick = lambda button="left": self.clicks.append(button) or True

    def tearDown(self):
        (controller.sys.platform, controller.getCursorPos, controller._moveCursor,
         controller._sendMouseClick) = self.orig

    def _win(self, cursor):
        controller.sys.platform = "win32"
        controller.getCursorPos = lambda: cursor

    def test_cursor_landed_check(self):
        self._win((745, 93))  # chuột kẹt ở nút Start của bot
        self.assertFalse(controller.cursorLandedAt(1527, 865))
        self._win((1528, 866))
        self.assertTrue(controller.cursorLandedAt(1527, 865))

    def test_blocked_move_aborts_click(self):
        def blockedMove(x, y):   # giống nhánh Windows: SendInput OK nhưng chuột không tới
            controller._lastMoveBlocked[0] = True
            return False
        controller._moveCursor = blockedMove
        ctrl = controller.Controller(delay_after_click=0)
        self.assertFalse(ctrl.click(1527, 865))
        self.assertTrue(ctrl.inputBlocked)
        self.assertEqual(self.clicks, [])
        self.assertIsNone(ctrl.lastClick)

    def test_landed_move_clicks(self):
        ctrl = controller.Controller(delay_after_click=0)
        self.assertTrue(ctrl.click(1527, 865))
        self.assertFalse(ctrl.inputBlocked)
        self.assertEqual(self.clicks, ["left"])

    def test_non_windows_skips_check(self):
        controller.sys.platform = "darwin"
        controller.getCursorPos = lambda: (0, 0)
        self.assertTrue(controller.cursorLandedAt(500, 500))

    def test_safe_click_tells_user_to_run_as_admin_once(self):
        bot = MockBot(None, [])
        bot.ctrl.click = lambda *a, **k: False
        bot.ctrl.inputBlocked = True
        self.assertFalse(safeClick(bot, 10, 10))
        self.assertFalse(safeClick(bot, 10, 10))
        msgs = [m for m in bot.logs if "Run as administrator" in m]
        self.assertEqual(len(msgs), 1)


class TestWindowsBuildRequestsAdmin(unittest.TestCase):

    def test_ci_and_bat_use_uac_admin(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in (".github/workflows/ci.yml", "build_exe.bat"):
            with open(os.path.join(root, rel), encoding="utf-8") as f:
                self.assertIn("--uac-admin", f.read(), rel)


if __name__ == "__main__":
    unittest.main()
