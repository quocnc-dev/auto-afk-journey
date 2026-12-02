"""
Kẹt màn hình lạ (log 2026-12-02 22:06 -> 22:26): bấm X popup tắt auto lỡ mở trang chi tiết tướng,
bot đứng 'Đang theo dõi...' 20 phút, game ngủ sang màn 'Nhấn để tiếp tục' rồi bot tự dừng.
Giờ: màn 'Nhấn để tiếp tục' -> bấm giữa màn; màn lạ lâu -> ESC rồi bấm '←' góc dưới trái.
Fixture: ảnh thật 672x928 (có thanh tiêu đề), cửa sổ đặt ở (999, 30).
"""

import os
import unittest

import cv2

import config
from modules import auto_afk
from modules.afk_detectors import AfkLoopState
from modules.unknown_recovery import handleUnknownScreen
from ocr_engine import OcrEngine
from tests.test_ocr_and_logic import MockBot
from tests.test_smooth_flow import _runScenes

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
ORIGIN = (999, 30)


class TestUnknownRecovery(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.ocr = OcrEngine()
        cls.idle = cv2.imread(os.path.join(FIX, "tap_continue_idle_672.jpg"))
        cls.hero = cv2.imread(os.path.join(FIX, "hero_detail_stuck_672.jpg"))
        cls.idleItems = cls.ocr.scanImage(cls.idle, originX=ORIGIN[0], originY=ORIGIN[1])
        cls.heroItems = cls.ocr.scanImage(cls.hero, originX=ORIGIN[0], originY=ORIGIN[1])

    def _handle(self, img, items, streak):
        bot, clicks, escapes = MockBot(self.ocr, []), [], []
        done = handleUnknownScreen(bot, AfkLoopState(), img, *ORIGIN, items, None, streak, auto_afk._findKey,
                                   lambda b, x, y, r, s, t: clicks.append((x, y)), lambda b: escapes.append(1))
        return done, clicks, escapes, bot.logs

    def test_idle_screen_taps_center(self):
        done, clicks, escapes, _ = self._handle(self.idle, self.idleItems, 1)
        self.assertTrue(done)
        self.assertEqual(clicks, [(999 + 336, 30 + 464)])
        self.assertEqual(escapes, [])

    def test_hero_screen_is_not_tap_continue(self):
        self.assertIsNone(auto_afk._findKey(MockBot(self.ocr, []), self.heroItems, "tap_continue"))

    def test_hero_screen_waits_then_escapes_then_back_arrow(self):
        start, every = config.UNKNOWN_RECOVER_STREAK, config.UNKNOWN_RECOVER_EVERY
        done, clicks, escapes, _ = self._handle(self.hero, self.heroItems, start - 1)
        self.assertFalse(done)
        self.assertEqual((clicks, escapes), ([], []))
        done, clicks, escapes, _ = self._handle(self.hero, self.heroItems, start)
        self.assertTrue(done)
        self.assertEqual((clicks, len(escapes)), ([], 1))
        self.assertFalse(self._handle(self.hero, self.heroItems, start + 1)[0])
        done, clicks, escapes, _ = self._handle(self.hero, self.heroItems, start + every)
        self.assertTrue(done)
        self.assertEqual(escapes, [])
        x, y = clicks[0]
        # Mũi tên '←' trên trang tướng: tâm ~(45, 868) trong ảnh -> (1044, 898) trên màn hình
        self.assertTrue(1025 <= x <= 1065 and 880 <= y <= 915, (x, y))

    def test_loop_recovers_instead_of_idling(self):
        n = config.UNKNOWN_RECOVER_STREAK + config.UNKNOWN_RECOVER_EVERY + 2
        bot, _, _ = _runScenes(self.ocr, [[] for _ in range(n)], auto_afk.run_auto_afk)
        self.assertEqual(bot.ctrl.escapes, 1)
        self.assertEqual(len(bot.ctrl.clicks), 1)
        self.assertTrue(any("ESC" in m for m in bot.logs))


if __name__ == "__main__":
    unittest.main()
