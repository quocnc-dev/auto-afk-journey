"""Hẹn giờ dừng bot: mặc định 3h, chạy đủ giờ thì tự dừng và kết thúc ở trạng thái DONE."""

import threading
import time
import unittest

import bot_engine
import config
from modules.run_timer import RunTimer, formatRemaining, parseRunLimitHours


class TestRunTimerHelpers(unittest.TestCase):

    def test_parse_choices(self):
        self.assertEqual(parseRunLimitHours(config.DEFAULT_RUN_TIMER), 3.0)
        self.assertEqual(parseRunLimitHours("1.5h"), 1.5)
        self.assertEqual(parseRunLimitHours("Tắt"), 0.0)
        for label in config.RUN_TIMER_CHOICES[1:]:
            self.assertGreater(parseRunLimitHours(label), 0)

    def test_format_remaining(self):
        self.assertEqual(formatRemaining(3 * 3600), "3:00:00")
        self.assertEqual(formatRemaining(61.2), "0:01:02")

    def test_engine_default_is_three_hours(self):
        self.assertEqual(bot_engine.BotEngine().runLimitSec, 3 * 3600)


class TestRunTimer(unittest.TestCase):

    def test_fires_once(self):
        fired = threading.Event()
        t = RunTimer()
        t.start(0.05, fired.set)
        self.assertIsNotNone(t.remaining())
        self.assertTrue(fired.wait(1.0))
        self.assertTrue(t.expired)

    def test_cancel_and_zero_do_not_fire(self):
        calls = []
        t = RunTimer()
        t.start(0.05, lambda: calls.append(1))
        t.cancel()
        t.start(0, lambda: calls.append(2))
        self.assertIsNone(t.remaining())
        time.sleep(0.15)
        self.assertEqual(calls, [])
        self.assertFalse(t.expired)

    def test_restart_replaces_old_timer(self):
        calls = []
        t = RunTimer()
        t.start(0.05, lambda: calls.append("old"))
        t.start(0.1, lambda: calls.append("new"))
        time.sleep(0.25)
        self.assertEqual(calls, ["new"])


class TestEngineStopsWhenTimeUp(unittest.TestCase):

    def setUp(self):
        self.orig = bot_engine.BotEngine._state_launch_game

        def fakeLaunch(eng):   # giả lập bot đang chạy liên tục tới khi bị dừng
            eng._stop_event.wait(5.0)
        bot_engine.BotEngine._state_launch_game = fakeLaunch

    def tearDown(self):
        bot_engine.BotEngine._state_launch_game = self.orig

    def _run(self, limitSec, stopEarly=False):
        eng = bot_engine.BotEngine()
        eng.debugSnap.enabled = False
        eng._sysGuard = type("G", (), {"start": lambda *a: None, "stop": lambda *a: None,
                                       "notifyFinish": lambda *a: None})()
        eng.runLimitSec = limitSec
        eng.start()
        if stopEarly:
            eng.stop()
        eng._thread.join(3.0)
        self.assertFalse(eng.is_running())
        return eng

    def test_time_up_stops_bot_as_done(self):
        eng = self._run(0.1)
        self.assertEqual(eng.state, bot_engine.State.DONE)
        self.assertIn("hẹn giờ", eng.lastStopReason)
        self.assertTrue(any("Hết giờ hẹn" in m for m in eng.recentLogs))
        self.assertIsNone(eng.runTimer.remaining())

    def test_manual_stop_is_not_time_up(self):
        eng = self._run(60, stopEarly=True)
        self.assertEqual(eng.state, bot_engine.State.IDLE)
        self.assertFalse(eng.runTimer.expired)


if __name__ == "__main__":
    unittest.main()
