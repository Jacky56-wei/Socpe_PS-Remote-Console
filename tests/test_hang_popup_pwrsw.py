# -*- coding: utf-8 -*-
"""0.107（2026-12-10 實機 Test ID 11 第 2 輪 Case 19：主機卡 Q-code 31，PWR_SW 自動救 2 次都沒回來）：
使用者：「下了 pwr_sw 也沒反應，似乎是 ui 當了」「按了沒跳出」
- 擷取中按 💡 PWR_SW 以前只在狀態列寫「擷取中不能點繼電器」→ 改跳視窗；暫停等主機時直接叫出暫停視窗
- 暫停視窗放 PWR_SW 長按／短按按鈕（hostpower.pwrsw_press）、已等多久／最多幾分
- PWR_SW 自動救過還是沒回來 → 文字改「拔 AC 10 秒」（不再寫 Q-code 00、長按電源鍵）

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_hang_popup_pwrsw.py
"""
from __future__ import annotations

import os
import sys
import time
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP  # noqa: E402
from tests.test_host_retry_dut_off import _cap  # noqa: E402

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


class FakeRelay:
    channel = 2

    def __init__(self):
        self.seq, self.closed = [], False

    def host(self, on):
        self.seq.append(bool(on))

    def close(self):
        self.closed = True


class PwrswPressTest(unittest.TestCase):
    def setUp(self):
        self.r = FakeRelay()
        self._orig = HP.open_relay
        HP.open_relay = lambda S, ch=None, wiring=None: self.r
        HP._PWRSW_LAST_OFF["t"] = None

    def tearDown(self):
        HP.open_relay = self._orig

    def test_long_press(self):
        slept = []
        msg = HP.pwrsw_press({}, "2", "NO", HP.PWRSW_LONG_S, sleep=slept.append)
        self.assertEqual(self.r.seq, [True, False])                  # 按下 → 放開
        self.assertEqual(slept, [HP.PWRSW_LONG_S])
        self.assertTrue(self.r.closed)
        self.assertIn("CH2", msg)
        self.assertIn(f"{HP.PWRSW_LONG_S:g} s", msg)                # 12-10 起長按 10 s（「要 5 秒以上主機才會 off」）

    def test_release_even_if_sleep_fails(self):
        def boom(_s):
            raise RuntimeError("x")
        with self.assertRaises(RuntimeError):
            HP.pwrsw_press({}, "2", "NO", 0.5, sleep=boom)
        self.assertEqual(self.r.seq, [True, False])                  # 出錯也一定放開電源鍵
        self.assertTrue(self.r.closed)

    def test_short_right_after_long_waits_interval(self):
        # 12-10「PWR_SW 也要有」interval：長按關機放開後馬上按短按 → 先等滿 3 s
        t = {"v": 100.0}
        slept = []

        def sleep(s):
            slept.append(round(s, 2))
            t["v"] += s
        HP.pwrsw_press({}, "2", "NO", HP.PWRSW_LONG_S, sleep=sleep, now=lambda: t["v"])
        t["v"] += 1.0                                                # 1 s 後就按短按
        msg = HP.pwrsw_press({}, "2", "NO", HP.PWRSW_SHORT_S, sleep=sleep, now=lambda: t["v"])
        self.assertEqual(slept, [HP.PWRSW_LONG_S, 2.0, HP.PWRSW_SHORT_S])
        self.assertIn("先等 2.0 s", msg)
        self.assertGreaterEqual(HP.PWRSW_MIN_OFF_S, 3.0)
        slept.clear()
        HP.pwrsw_press({}, "2", "NO", HP.PWRSW_SHORT_S, sleep=sleep, now=lambda: t["v"])
        self.assertEqual(slept, [HP.PWRSW_SHORT_S])                 # 沒有剛長按過 → 不用等

    def test_no_channel(self):
        with self.assertRaises(ValueError):
            HP.pwrsw_press({}, "無")


class HangWaitTextTest(unittest.TestCase):
    def _cap(self):
        cap = _cap(lambda *a, **k: (True, ""))
        cap.HANG_POLL_S = 0.01
        cap.HANG_SETTLE_S = 0.0
        cap.HANG_WAIT_S = 0.05
        logs, ev = [], []
        cap.log = logs.append
        cap.emit = lambda k, d: ev.append((k, d))
        cap.cfg["nvme"]["alive"] = lambda: False
        return cap, logs, ev

    def test_after_pwrsw_tries_says_pull_ac(self):
        cap, logs, ev = self._cap()
        cap.cfg["nvme"]["pwrsw"] = lambda log, stop_evt, on_off=None: (False, "沒連回")
        self.assertFalse(cap._host_hang_wait(39, "第 39 次開主機 180 s 沒連回"))
        d = dict(ev)["host_hang"]
        self.assertEqual(d["pwrsw_tries"], cap.PWRSW_TRIES)
        self.assertEqual(d["wait_s"], 0.05)
        pause = next(x for x in logs if x.startswith("⏸"))
        self.assertIn("拔測試主機 AC", pause)
        self.assertIn("Q-code 31", pause)
        self.assertNotIn("（Q-code 00）", pause)

    def test_no_pwrsw_says_long_press(self):
        cap, logs, ev = self._cap()
        cap._host_hang_wait(5, "x")
        d = dict(ev)["host_hang"]
        self.assertEqual(d["pwrsw_tries"], 0)
        pause = next(x for x in logs if x.startswith("⏸"))
        self.assertIn("長按測試主機電源鍵 5 秒", pause)
        self.assertIn("拔 AC", pause)


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class HangPopupGuiTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self._spin(1.0)

    def tearDown(self):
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

    def _texts(self, w):
        out = []
        for c in w.winfo_children():
            if "text" in c.keys():
                out.append(str(c.cget("text")))
            out.extend(self._texts(c))
        return out

    def test_popup_has_pwrsw_buttons_and_ac_text(self):
        a = self.app
        a.v["rl_sw_ch"].set("2")
        a._hang_popup({"seq": 39, "why": "第 39 次開主機 180 s 沒連回", "pwrsw_tries": 2, "wait_s": 300.0})
        self.assertIn("拔 AC", a.v_status.get())                  # 狀態列也寫（示範模式連線訊息之後可能蓋掉，先看）
        self._spin(1.3)
        w = a._hang_win
        self.assertTrue(w.winfo_ismapped())
        self.assertGreater(w.winfo_height(), 150)
        txt = " ".join(self._texts(w))
        self.assertIn("拔測試主機 AC", txt)
        self.assertIn("Q-code 31", txt)
        self.assertIn("最多等 5 分", txt)
        self.assertRegex(a.v_hang_left.get(), r"已等 0:0[0-9]／最多 5 分")
        self.assertEqual(len(a._hang_btns), 2)
        for b in a._hang_btns:                                     # 按鈕真的顯示、可以按
            self.assertTrue(b.winfo_ismapped())
            self.assertGreater(b.winfo_height(), 10)
            self.assertFalse(b.instate(["disabled"]))
        a._hang_press("short")                                     # 示範模式：只寫 log
        self._spin(0.2)
        self.assertIn("PWR_SW 短按", a.v_hang_msg.get())

    def test_popup_buttons_disabled_without_channel(self):
        a = self.app
        a.v["rl_sw_ch"].set("無")
        a._hang_popup({"seq": 3, "why": "x"})
        self._spin(0.3)
        for b in a._hang_btns:
            self.assertTrue(b.instate(["disabled"]))
        self.assertIn("沒設 PWR_SW", a.v_hang_msg.get())
        self.assertIn("長按測試主機電源鍵 5 秒", " ".join(self._texts(a._hang_win)))

    def test_bulb_during_capture(self):
        from tkinter import messagebox
        a = self.app

        class Running:
            running = True
        a.cap = Running()
        shown = []
        orig = messagebox.showinfo
        messagebox.showinfo = lambda *x, **k: shown.append(x)
        try:
            a._relay_blink("sw")                                   # 擷取中、沒暫停 → 跳視窗說明（以前只寫狀態列）
            self.assertEqual(len(shown), 1)
            self.assertIn("擷取中不能點繼電器", shown[0][1])
            a._hang_popup({"seq": 7, "why": "x", "pwrsw_tries": 2})
            a._hang_win.withdraw()                                 # 使用者按了「知道了」
            self._spin(0.2)
            self.assertFalse(a._hang_win.winfo_ismapped())
            a._relay_blink("sw")                                   # 暫停等主機 → 叫回暫停視窗
            self._spin(0.3)
            self.assertTrue(a._hang_win.winfo_ismapped())
            self.assertEqual(len(shown), 1)
        finally:
            messagebox.showinfo = orig
            a.cap = None


if __name__ == "__main__":
    unittest.main()


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class StateRelay(FakeRelay):
    host_state = None

    def host(self, on):
        super().host(on)
        self.host_state = bool(on)


class MinOffIntervalTest(unittest.TestCase):
    """12-10「PS_ON 不能馬上 on-off-on，要有 interval，不然會停在 00」「SPOR ps on 至少是 3 秒以上」「PWR_SW 也要有」"""

    def test_pson_stop_right_after_release_still_waits(self):
        import threading
        clk, r = Clock(), StateRelay()
        ev = threading.Event()
        logs = []

        def during_off():
            ev.set()                                               # 放開後馬上按停止
            return ""
        ok, msg = HP.cycle(r, lambda: "ok", log=logs.append, stop_evt=ev, sleep=clk.sleep, now=clk.now,
                           settle_s=0, during_off=during_off, off_s=0.5)
        self.assertFalse(ok)
        self.assertEqual(r.seq, [False, True])                     # 最後一定拉回開機
        self.assertGreaterEqual(clk.t, HP.PSON_MIN_OFF_S)          # 但至少斷電 3 s 才開
        self.assertTrue(any("再等" in x and "Q-code 00" in x for x in logs))

    def test_pson_off_s_below_min_is_raised(self):
        clk, r = Clock(), StateRelay()
        t_on = {}

        def state():
            if r.host_state is False:
                return "off"
            t_on.setdefault("t", clk.t)
            return "ok" if clk.t - t_on["t"] > 20 else "lost"
        ok, _ = HP.cycle(r, state, log=lambda *_: None, sleep=clk.sleep, now=clk.now, settle_s=0, off_s=0.5, drop_s=0)
        self.assertTrue(ok)
        self.assertGreaterEqual(t_on["t"], HP.PSON_MIN_OFF_S)      # off_s 設 0.5 也至少斷 3 s

    def test_pwrsw_cycle_gap_min(self):
        clk, r = Clock(), StateRelay()
        marks = []

        def host(on, _h=r.host):
            marks.append((on, clk.t))
            _h(on)
        r.host = host
        ok, _ = HP.pwrsw_cycle(r, lambda: "ok", log=lambda *_: None, sleep=clk.sleep, now=clk.now, gap_s=0.0,
                               long_s=6.0, short_s=0.5, settle_s=0)
        self.assertTrue(ok)
        t_long_up = marks[1][1]                                    # 長按放開
        t_short_dn = marks[2][1]                                   # 短按按下
        self.assertGreaterEqual(t_short_dn - t_long_up, HP.PWRSW_MIN_OFF_S)

    def test_pwrsw_reboot_cycle_off_min(self):
        HP.mark_host_on()                       # 0.123：主機狀態不明 → 沒連著照舊先長按
        clk, r = Clock(), StateRelay()
        marks = []

        def host(on, _h=r.host):
            marks.append((on, clk.t))
            _h(on)
        r.host = host
        seen = {"n": 0}

        def state():
            seen["n"] += 1
            return "lost" if seen["n"] < 5 else "ok"
        HP.pwrsw_reboot_cycle(r, state, log=lambda *_: None, sleep=clk.sleep, now=clk.now, off_s=0.0, settle_s=0,
                              boot_s=30, retries=0)
        presses = [t for on, t in marks if on]
        releases = [t for on, t in marks if not on]
        self.assertGreaterEqual(presses[1] - releases[0], HP.PWRSW_MIN_OFF_S)   # 長按放開 → 短按至少 3 s
