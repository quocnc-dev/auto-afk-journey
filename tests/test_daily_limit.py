"""
Popup 'Bạn đã đạt đủ giới hạn tiến trình AFK hôm nay... Bạn có muốn tiếp tục thử thách không?'
(1 lần/ngày, hiện trước khi vào trận): bot phải bấm nút ✓ xanh lá, không bấm X.
Fixture: ảnh thật thu về 672x892, cửa sổ đặt ở (1000, 30). Nút ✓ tâm ~(1483, 717), nút X ~(1377, 716).
"""

import os
import unittest

import cv2
import numpy as np

from modules import auto_afk
from modules.afk_detectors import findDailyLimitConfirm
from ocr_engine import OcrEngine
from tests.test_ocr_and_logic import MockBot
from tests.test_smooth_flow import _ocrItem, _runScenes

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "daily_limit_popup_672.jpg")
ORIGIN = (1000, 30)


class TestDailyLimitPopup(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.ocr = OcrEngine()
        cls.img = cv2.imread(FIXTURE)
        cls.items = cls.ocr.scanImage(cls.img, originX=ORIGIN[0], originY=ORIGIN[1])

    def _assertOnCheck(self, x, y):
        self.assertTrue(1455 <= x <= 1510 and 690 <= y <= 745, (x, y))

    def test_real_screen_finds_green_check(self):
        hit = findDailyLimitConfirm(MockBot(self.ocr, []), self.img, *ORIGIN, self.items, auto_afk._findKey)
        self.assertIsNotNone(hit)
        self._assertOnCheck(*hit)

    def test_fallback_ratio_lands_on_check(self):
        dark = np.zeros_like(self.img)   # không thấy nút xanh -> dùng tỉ lệ
        hit = findDailyLimitConfirm(MockBot(self.ocr, []), dark, *ORIGIN, self.items, auto_afk._findKey)
        self._assertOnCheck(*hit)

    def test_other_screens_not_matched(self):
        items = [_ocrItem("Chiến Đấu", 500, 800), _ocrItem("Thử Lại", 300, 800), _ocrItem("AFK", 100, 100)]
        self.assertIsNone(findDailyLimitConfirm(MockBot(self.ocr, []), self.img, *ORIGIN, items, auto_afk._findKey))

    def test_loop_clicks_check_once(self):
        popup = [_ocrItem("Bạn đã đạt đủ giới hạn tiến trình AFK", 338, 366, w=380),
                 _ocrItem("Giới Hạn Hàng Ngày: 1950", 338, 586, w=280)]
        bot, _, _ = _runScenes(self.ocr, [popup], auto_afk.run_auto_afk)
        self.assertEqual(len(bot.ctrl.clicks), 1)
        x, y = bot.ctrl.clicks[0]
        self.assertGreater(x, 338)   # nút ✓ bên phải, không phải X
        self.assertTrue(any("giới hạn tiến trình" in m for m in bot.logs), bot.logs[-5:])


if __name__ == "__main__":
    unittest.main()
