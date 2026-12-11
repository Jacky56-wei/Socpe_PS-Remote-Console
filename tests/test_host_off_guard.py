# -*- coding: utf-8 -*-
"""0.122（2026-12-11 實機 PJ2 Test ID 10 第 1 輪 Case 6 100 %）：
- 08:56:28 開主機 180 s 沒連回 → 自動救長按 10 s 關掉主機；08:56:41 使用者又手動長按 10 s：主機已經關著 →
  先開機、約 4 s 後又被強制關，AM5 記憶體 training 被打斷，之後開機都停在 Q-code 29 好幾分鐘
  → 程式記住主機關著（長按、OS 關機做完；短按開機／連回清掉），關著時按「長按」先問（建議改短按）
- 08:56:42 「⚠ PWR_SW（CH1）讀回吸合（= 電源鍵一直按著）→ 拔插繼電器 USB」是手動長按正按著時讀的 → 誤報；
  relay_health 先等正在按的做完才讀
- 08:53:25 「BUSPG ↑ 時 VBUS 3.311 V（release ⚠ 偏高）」：BUSPG 在 VBUS 到頂後 ~3 ms 才 ↑，那一刻 VBUS ≈ VIN 不是門檻
  → 判成「VBUS 早就穩了才拉高，不是門檻點」；慢斜坡／階梯往上（之後 VIN 還在爬）照舊當門檻點

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_host_off_guard.py
"""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP  # noqa: E402
from scope_wave_saver import wavecheck as WC  # noqa: E402

HAVE_TOOL = os.path.isdir(os.path.join(_TOOL, "u2core"))


class FakeRelay:
    channel = 1

    def __init__(self):
        self.seq = []

    def host(self, on):
        self.seq.append(bool(on))

    def close(self):
        pass


class HostOffMarkTest(unittest.TestCase):
    def setUp(self):
        self.r = FakeRelay()
        self._orig = HP.open_relay
        HP.open_relay = lambda S, ch=None, wiring=None: self.r
        HP._PWRSW_LAST_OFF["t"] = None
        HP._LAST.clear()
        HP.mark_host_on()

    def tearDown(self):
        HP.open_relay = self._orig
        HP.mark_host_on()
        HP._LAST.clear()

    def test_manual_long_marks_off_short_clears(self):
        self.assertIsNone(HP.host_known_off())
        HP.pwrsw_press({}, "1", "NO", HP.PWRSW_LONG_S, sleep=lambda s: None)
        off = HP.host_known_off()
        self.assertIsNotNone(off)
        self.assertAlmostEqual(off[0], time.time(), delta=5)
        self.assertIn("長按", off[1])
        HP.pwrsw_press({}, "1", "NO", HP.PWRSW_SHORT_S, sleep=lambda s: None)
        self.assertIsNone(HP.host_known_off())

    def test_press_mark(self):
        HP.press_mark(HP.BLINK_S, "💡 PWR_SW 按住 5 s（強制關機）")      # 💡 主機開著按住 5 s = 強制關機
        self.assertEqual(HP.host_known_off()[1], "💡 PWR_SW 按住 5 s（強制關機）")
        HP.press_mark(HP.PWRSW_SHORT_S)
        self.assertIsNone(HP.host_known_off())

    def test_auto_rescue_marks(self):
        """自動救（pwrsw_cycle）：長按 → 關著；短按 → 開機中（不再當關著）"""
        seen = []
        orig_mark = HP.press_mark

        def spy(sec, what=""):
            orig_mark(sec, what)
            seen.append((sec, HP.host_known_off() is not None))

        class Clk:
            t = 1000.0

            def now(self):
                return self.t

            def sleep(self, s):
                self.t += s
        c = Clk()
        HP.press_mark = spy
        try:
            ok, _m = HP.pwrsw_cycle(self.r, lambda: "ok", log=lambda m: None, sleep=c.sleep, now=c.now, boot_s=20)
        finally:
            HP.press_mark = orig_mark
        self.assertTrue(ok)
        self.assertEqual(seen, [(HP.PWRSW_LONG_S, True), (HP.PWRSW_SHORT_S, False)])
        self.assertIsNone(HP.host_known_off())


class RelayHealthWaitTest(unittest.TestCase):
    """手動長按正按著時跳出的讀回 → 先等按完才讀（不會誤報「電源鍵一直按著」）"""

    def setUp(self):
        from u2core import usbrelay as UR   # noqa: F401  （沒有 Autotest_tool 就跳過）
        self.st = {1: False}
        test = self

        class R:
            channel, wiring = 1, "NO"

            class b:
                @staticmethod
                def get(ch):
                    return test.st[int(ch)]

            def close(self):
                pass
        self._orig = HP.open_relay
        HP.open_relay = lambda S, ch=None, wiring=None: R()

    def tearDown(self):
        HP.open_relay = self._orig

    @unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（u2core）")
    def test_waits_for_press(self):
        started, out = threading.Event(), []

        def press():
            with HP.acting("手動 PWR_SW 長按 10 s", wait=False, ch=None):
                self.st[1] = True                   # 正按著
                started.set()
                time.sleep(0.4)
                self.st[1] = False                  # 放開
        th = threading.Thread(target=press)
        th.start()
        started.wait(5)
        out = HP.relay_health({}, None, ("1", "NO"))
        th.join(5)
        self.assertEqual(out, [])                   # 按完才讀 → 釋放，正常

    @unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（u2core）")
    def test_still_reports_stuck(self):
        self.st[1] = True                           # 沒人在按、讀回吸合 → 真的卡住，照報
        out = HP.relay_health({}, None, ("1", "NO"))
        self.assertEqual(len(out), 1)
        self.assertIn("電源鍵一直按著", out[0])

    def test_gives_up_quietly_when_busy_too_long(self):
        rel = threading.Event()

        def hold():
            with HP.acting("PWR_SW 長按", ch=None):
                rel.wait(5)
        th = threading.Thread(target=hold)
        th.start()
        time.sleep(0.05)
        try:
            self.assertEqual(HP.relay_health({}, None, ("1", "NO"), wait_s=0.1), [])
        finally:
            rel.set()
            th.join(5)


def _step_delay(vin_v=3.325, creep=0.021, pg_after_top_s=2.8e-3):
    """Case 6 實機樣子：VIN 0 → 3.3 V 步階；5.3 ms 後 VBUS soft-start 1 ms 到 3.29，之後慢慢再爬 21 mV；
    BUSPG 在 VBUS 到頂後 2.8 ms 才 ↑"""
    t = np.linspace(-0.02, 0.03, 50001)
    vin = np.interp(t, [-1, 0, 4e-5, 1], [0, 0, vin_v, vin_v])
    ts = 5.3e-3
    vb = np.interp(t, [-1, ts, ts + 1.0e-3, ts + 1.0e-3 + pg_after_top_s, 1],
                   [0, 0, vin_v - 0.035, vin_v - 0.035 + creep, vin_v - 0.035 + creep])
    pg = np.where(t > ts + 1.0e-3 + pg_after_top_s, 1.8, 0.0)
    return t, vin, vb, pg


class ReleaseSettledTest(unittest.TestCase):
    def test_case6_step_pg_late_is_not_threshold(self):
        r = WC.plp_events(*_step_delay())["pg_rise"]
        self.assertAlmostEqual(r["vbus"], 3.311, delta=0.005)
        self.assertTrue(r["settled"])                                    # 以前 VBUS 小爬升 21 mV → False → 「⚠ 偏高」

    def test_margin_95_also_settled(self):
        r = WC.plp_events(*_step_delay(vin_v=3.159))["pg_rise"]          # Case 5 95 %：以前碰巧在範圍內標 ✓
        self.assertTrue(r["settled"])

    def test_pg_right_at_crossing_is_threshold(self):
        t = np.linspace(-0.01, 0.04, 50001)
        vin = np.interp(t, [-1, 0, 0.001, 1], [0, 0, 3.3, 3.3])
        ts = 0.004
        vb = np.interp(t, [-1, ts, ts + 0.0015, 1], [0, 0, 3.29, 3.29])
        r = WC.plp_events(t, vin, vb, np.where(vb >= 3.05, 1.8, 0.0))["pg_rise"]
        self.assertAlmostEqual(r["vbus"], 3.05, delta=0.02)
        self.assertFalse(r["settled"])

    def test_slow_ramp_is_threshold(self):
        """Test ID 3 200 ms 慢斜坡：0.5 ms 內 VBUS 只變 8 mV，以前會被當「早就穩了」"""
        t = np.linspace(-0.01, 0.3, 310001)
        vin = np.interp(t, [-1, 0, 0.2, 1], [0, 0, 3.3, 3.3])
        vb = np.maximum(vin - 0.01, 0)
        r = WC.plp_events(t, vin, vb, np.where(vb >= 3.05, 1.8, 0.0))["pg_rise"]
        self.assertAlmostEqual(r["vbus"], 3.05, delta=0.01)
        self.assertFalse(r["settled"])

    def test_staircase_up_is_threshold(self):
        """Test ID 5 半掉電回升：20 mV／階，BUSPG 在過門檻那一階 3 ms 後 ↑ → 那一階就是門檻（之後 VIN 還往上）"""
        t = np.linspace(0, 0.6, 600001)
        lv = np.minimum(3.0 + 0.02 * np.floor(t / 0.05), 3.3)
        vb = lv - 0.01
        i_up = int(np.flatnonzero(vb >= 3.05)[0])
        r = WC.plp_events(t, lv, vb, np.where(t > t[i_up] + 3e-3, 1.8, 0.0))["pg_rise"]
        self.assertAlmostEqual(r["vbus"], 3.05, delta=0.01)
        self.assertFalse(r["settled"])


HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class HangLongPressGuardGuiTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app._host_alive_fn = lambda: (lambda: False)              # 主機沒連線
        self.app.v["rl_sw_ch"].set("1")
        HP.mark_host_off("PWR_SW 長按：強制關機")
        self._spin(0.5)

    def tearDown(self):
        HP.mark_host_on()
        try:
            self.app._hang_close()
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _press(self, answer):
        from tkinter import messagebox
        a, asked = self.app, []
        a._hang_popup({"seq": 6, "why": "第 6 次開主機 180 s 沒連回", "pwrsw_tries": 1, "wait_s": 300.0})
        self._spin(0.5)
        orig = messagebox.askyesnocancel
        messagebox.askyesnocancel = lambda *x, **k: (asked.append((x, k)), answer)[1]
        try:
            a._hang_press("long")
        finally:
            messagebox.askyesnocancel = orig
        self._spin(0.3)
        return asked

    def test_off_long_asks_and_switches_to_short(self):
        asked = self._press(True)
        self.assertEqual(len(asked), 1)
        title, body = asked[0][0][:2]
        self.assertIn("關著", title)
        self.assertIn("Q-code 29", body)
        self.assertIn("改成短按", body)
        self.assertEqual(asked[0][1].get("default"), "yes")
        self.assertIn("PWR_SW 短按", self.app.v_hang_msg.get())        # 示範模式：改按短按

    def test_off_long_cancel_presses_nothing(self):
        self._press(None)
        self.assertIn("已取消", self.app.v_hang_msg.get())

    def test_off_long_confirmed_still_long(self):
        self._press(False)
        self.assertIn("PWR_SW 長按", self.app.v_hang_msg.get())

    @unittest.skipIf(os.name == "nt", "Windows 用原生 MessageBox，不是 Tk 視窗，抓不到")
    def test_question_really_shows_on_top(self):
        """真的跳出問題視窗（不是 mock）：顯示在暫停視窗上面、看得到大小；答完暫停視窗回到最上層"""
        a, res = self.app, {}
        a._hang_popup({"seq": 6, "why": "第 6 次開主機 180 s 沒連回", "pwrsw_tries": 1, "wait_s": 300.0})
        self._spin(0.5)
        hw = a._hang_win
        self.assertTrue(hw.attributes("-topmost"))

        def check():
            w = str(hw) + ".__tk__messagebox"
            try:
                res["mapped"] = int(a.tk.call("winfo", "ismapped", w))
                res["wh"] = (int(a.tk.call("winfo", "width", w)), int(a.tk.call("winfo", "height", w)))
                res["above"] = int(a.tk.call("wm", "stackorder", w, "isabove", str(hw)))
                a.tk.call(w + ".yes", "invoke")
            except Exception as e:  # noqa: BLE001
                res["err"] = repr(e)
                for c in ("yes", "ok"):
                    try:
                        a.tk.call(w + "." + c, "invoke")
                    except Exception:  # noqa: BLE001
                        pass
        a.after(800, check)
        a._hang_press("long")
        self._spin(0.3)
        self.assertNotIn("err", res, res)
        self.assertEqual(res["mapped"], 1)
        self.assertGreater(res["wh"][0], 200)
        self.assertGreater(res["wh"][1], 150)
        self.assertEqual(res["above"], 1)                               # 問題視窗在暫停視窗上面（沒被 topmost 蓋住）
        self.assertTrue(hw.attributes("-topmost"))                      # 答完暫停視窗還是 topmost
        self.assertTrue(hw.winfo_ismapped())
        self.assertIn("PWR_SW 短按", a.v_hang_msg.get())

    def test_alive_host_no_question(self):
        self.app._host_alive_fn = lambda: (lambda: True)               # 主機連著 → 一定開著，不問
        asked = self._press(True)
        self.assertEqual(asked, [])
        self.assertIsNone(HP.host_known_off())                          # 連著 → 清掉「關著」
        self.assertIn("PWR_SW 長按", self.app.v_hang_msg.get())


if __name__ == "__main__":
    unittest.main()
