# -*- coding: utf-8 -*-
"""0.113（2026-12-10 16:10 實機：Test ID 10 Case 9 第 2 輪開機卡 Q-code 31；PWR_SW 自動救 2 次＋手動按程式都「已按」，
但繼電器沒動作；重開程式後讀回 PS_ON（CH1）吸合——整輪沒有叫 CH1 吸合；拔插繼電器 USB 才恢復）：
- 同一時間只跑一個繼電器動作（acting）；手動按鈕遇到正在動作 → RelayBusy，不排隊
- 使用者：「PS_ON；PWR_SW 要差 5 秒才能動其中一個」→ 一路動完另一路至少隔 RELAY_GAP_S
- PWR_SW 開機前確認 PS_ON 在開機狀態（pson_check）；改了 PS_ON 也要隔 5 s 才按 PWR_SW
- 💡 改 5 秒（使用者），測完回到正常狀態（不是回到讀到的亂掉狀態）
- relay_health：PS_ON 不在開機狀態／PWR_SW 一直按著 → 說明
- 使用者實測「pwr_sw 按了之後，要 5 秒以上主機才會 off」→ 長按 10 s

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_relay_state_guard.py
"""
from __future__ import annotations

import os
import sys
import threading
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP  # noqa: E402


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Board:
    """一塊 2 路板：st[ch] = 吸合?"""

    def __init__(self):
        self.st = {1: False, 2: False}

    def get(self, ch):
        return self.st.get(int(ch))


class FakeRelay:
    """hostpower.open_relay 換掉：同一塊板，通道／接法照叫的"""

    def __init__(self, board, ch, wiring, clk, ev):
        self.b, self.channel, self.wiring, self.clk, self.ev = board, int(ch), wiring, clk, ev
        self.idn = "USBRelay HID（Windows 原生，免 DLL）· 16C0:05DF · USBRelay2 · 序號 959BI"
        self.last_guard = ""

    def set_relay(self, on):
        self.b.st[self.channel] = bool(on)
        self.ev.append((round(self.clk.t, 2), self.channel, bool(on)))

    def host(self, on):
        from u2core import usbrelay as UR
        self.set_relay(UR.energize_for(on, self.wiring))

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        HP.mark_host_on()                       # 0.123：「主機關著」是全域狀態，每個測試先清掉
        HP._LAST.clear()
        HP._PWRSW_LAST_OFF["t"] = None
        self.clk, self.board, self.ev = Clock(), Board(), []
        self._orig = HP.open_relay
        HP.open_relay = lambda S, ch=None, wiring=None: FakeRelay(self.board, ch, wiring or "NO", self.clk, self.ev)

    def tearDown(self):
        HP.open_relay = self._orig
        HP._LAST.clear()


class ActingLockTest(Base):
    def test_manual_refused_while_busy(self):
        started, release = threading.Event(), threading.Event()

        def hold():
            with HP.acting("PWR_SW 長按：強制關機", ch=2):
                started.set()
                release.wait(5)
        th = threading.Thread(target=hold)
        th.start()
        started.wait(5)
        try:
            with self.assertRaises(HP.RelayBusy) as cm:
                HP.relay_blink({}, "1", 0.0, sleep=lambda s: None)
            self.assertIn("繼電器正在動作：PWR_SW 長按", str(cm.exception))
            with self.assertRaises(HP.RelayBusy):
                HP.pwrsw_press({}, "2", "NO", HP.PWRSW_SHORT_S, sleep=lambda s: None)
        finally:
            release.set()
            th.join(5)
        self.assertEqual(self.ev, [])                                   # 手動的都沒動到繼電器

    def test_auto_waits_instead(self):
        order, started = [], threading.Event()

        def hold():
            with HP.acting("💡 CH2", ch=None):
                started.set()
                order.append("blink")
                threading.Event().wait(0.2)
                order.append("blink done")
        th = threading.Thread(target=hold)
        th.start()
        started.wait(5)
        with HP.acting("PWR_SW 短按", ch=None):                         # 自動流程：等前一個做完
            order.append("press")
        th.join(5)
        self.assertEqual(order, ["blink", "blink done", "press"])


class GapTest(Base):
    def test_ps_then_sw_waits_5s(self):
        """「PS_ON；PWR_SW 要差 5 秒才能動其中一個」：💡 PS_ON 做完 1 s 後按 PWR_SW 短按 → 先等滿 5 s"""
        HP.relay_blink({}, "1", 5.0, sleep=self.clk.sleep, now=self.clk.now, normal=False)
        t_ps = self.clk.t
        self.clk.t += 1.0
        msg = HP.pwrsw_press({}, "2", "NO", HP.PWRSW_SHORT_S, sleep=self.clk.sleep, now=self.clk.now)
        sw_on = next(e for e in self.ev if e[1] == 2 and e[2])
        self.assertAlmostEqual(sw_on[0] - t_ps, HP.RELAY_GAP_S)          # PS_ON 動完 5 s 才按 PWR_SW
        self.assertIn(f"跟 PS_ON 至少隔 {HP.RELAY_GAP_S:g} s：先等 4.0 s", msg)
        # 反過來：PWR_SW 剛按完馬上 💡 PS_ON → 也等滿 5 s
        t_sw = self.clk.t
        msg2 = HP.relay_blink({}, "1", 5.0, sleep=self.clk.sleep, now=self.clk.now, normal=False)
        ps_on = [e for e in self.ev if e[1] == 1][2]
        self.assertAlmostEqual(ps_on[0] - t_sw, HP.RELAY_GAP_S)
        self.assertIn("跟另一路至少隔 5 s：先等 5.0 s", msg2)

    def test_gap_helpers(self):
        HP.mark(1, now=lambda: 100.0)
        self.assertAlmostEqual(HP.gap_left(2, now=lambda: 101.0), 4.0)
        self.assertEqual(HP.gap_left(1, now=lambda: 101.0), 0.0)        # 同一路不用隔 5 s
        self.assertEqual(HP.gap_left(2, now=lambda: 106.0), 0.0)
        slept, logs = [], []
        w = HP.gap_wait(2, sleep=slept.append, now=lambda: 102.0, log=logs.append)
        self.assertAlmostEqual(w, 3.0)
        self.assertEqual(slept, [3.0])
        self.assertIn("PS_ON／PWR_SW 至少隔 5 s：CH2 再等 3.0 s", logs[0])

    def test_cycle_press_waits_after_pson(self):
        """自動流程：PWR_SW 短按前 pson_check 改了 PS_ON → 先隔 5 s 才按"""
        r = FakeRelay(self.board, 2, "NO", self.clk, self.ev)
        self.board.st[1] = True                                         # PS_ON（NC）吸合 = PSU 斷電，程式沒叫它
        st = {"n": 0}

        def state():
            st["n"] += 1
            return "ok" if st["n"] > 40 else "down"
        logs = []
        ok, _m = HP.pwrsw_cycle(r, state, log=logs.append, sleep=self.clk.sleep, now=self.clk.now, settle_s=0,
                                pson=lambda: HP.pson_check({}, ("1", "NC"), now=self.clk.now))
        self.assertTrue(ok)
        fix = next(e for e in self.ev if e[1] == 1)
        short = [e for e in self.ev if e[1] == 2 and e[2]][1]          # 第 2 次按下 = 短按
        self.assertEqual(fix[2], False)                                 # PS_ON 改回釋放（NC = 開機）
        self.assertGreaterEqual(short[0] - fix[0], HP.RELAY_GAP_S - 1e-6)
        self.assertTrue(any("PS_ON（CH1）讀回吸合" in m and "已改回開機" in m for m in logs), logs)
        self.assertTrue(any("至少隔 5 s" in m for m in logs), logs)


class PsonCheckTest(Base):
    def test_ok_no_change(self):
        self.assertEqual(HP.pson_check({}, ("1", "NC")), "")
        self.assertEqual(self.ev, [])
        self.assertEqual(HP.pson_check({}, None), "")
        self.assertEqual(HP.pson_check({}, ("無", "NC")), "")

    def test_abnormal_fixed(self):
        self.board.st[1] = True
        msg = HP.pson_check({}, ("1", "NC"), now=self.clk.now)
        self.assertFalse(self.board.st[1])
        self.assertIn("PSU 斷電狀態", msg)
        self.assertIn("USBRelay2 序號 959BI", msg)
        self.assertIn("拔插繼電器 USB", msg)
        self.assertIn(1, HP._LAST)

    def test_reboot_cycle_checks_before_short(self):
        r = FakeRelay(self.board, 2, "NO", self.clk, self.ev)
        calls = []
        st = {"n": 0}

        def state():
            st["n"] += 1
            return "ok" if st["n"] > 50 else "lost"
        ok, _m = HP.pwrsw_reboot_cycle(r, state, log=lambda *_: None, sleep=self.clk.sleep, now=self.clk.now,
                                       pson=lambda: calls.append(len(self.ev)) or "", settle_s=0, boot_s=200)
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        presses = [e for e in self.ev if e[1] == 2 and e[2]]
        self.assertEqual(calls[0], self.ev.index(presses[-1]))          # 短按（最後一次按下）之前確認


class ManualShortPsonTest(Base):
    def test_short_fixes_ps_then_waits(self):
        """暫停視窗「PWR_SW 短按」：PS_ON 讀回斷電 → 先改回開機、隔 5 s 才按 PWR_SW"""
        self.board.st[1] = True
        msg = HP.pwrsw_press({}, "2", "NO", HP.PWRSW_SHORT_S, sleep=self.clk.sleep, now=self.clk.now, ps=("1", "NC"))
        fix = next(e for e in self.ev if e[1] == 1)
        sw_on = next(e for e in self.ev if e[1] == 2 and e[2])
        self.assertFalse(fix[2])
        self.assertAlmostEqual(sw_on[0] - fix[0], HP.RELAY_GAP_S)
        self.assertIn("PS_ON（CH1）讀回吸合", msg)
        self.assertIn("先等 5.0 s 才按", msg)

    def test_long_press_does_not_touch_ps(self):
        self.board.st[1] = True
        HP.pwrsw_press({}, "2", "NO", HP.PWRSW_LONG_S, sleep=self.clk.sleep, now=self.clk.now, ps=("1", "NC"))
        self.assertTrue(self.board.st[1])                               # 長按（強制關機）不動 PS_ON
        self.assertEqual([e[1] for e in self.ev], [2, 2])


class BlinkTest(Base):
    def test_5s_and_back_to_normal(self):
        self.board.st[1] = True                                         # 讀到亂掉的狀態（PS_ON 吸合）
        slept = []
        msg = HP.relay_blink({}, "1", HP.BLINK_S, sleep=slept.append, normal=False)
        self.assertEqual(slept, [5.0])
        self.assertFalse(self.board.st[1])                               # 測完回到正常（釋放），不是回到吸合
        self.assertEqual([e[2] for e in self.ev], [True, False])
        self.assertIn("原本讀回吸合，不是正常狀態", msg)
        self.assertIn("USBRelay2 序號 959BI", msg)

    def test_old_behaviour_without_normal(self):
        self.board.st[2] = True
        HP.relay_blink({}, "2", 0.0, sleep=lambda s: None)
        self.assertTrue(self.board.st[2])                                # 沒給 normal → 照舊回到讀到的狀態

    def test_constants(self):
        self.assertEqual(HP.BLINK_S, 5.0)                                # 使用者：「💡 PS_ON、💡 PWR_SW 改到 5 秒」
        self.assertGreaterEqual(HP.PWRSW_LONG_S, 10.0)                   # 「要 5 秒以上主機才會 off」
        self.assertEqual(HP.RELAY_GAP_S, 5.0)                            # 「要差 5 秒」


class HealthTest(Base):
    def test_health(self):
        self.assertEqual(HP.relay_health({}, ("1", "NC"), ("2", "NO")), [])
        self.board.st[1] = True
        self.board.st[2] = True
        bad = HP.relay_health({}, ("1", "NC"), ("2", "NO"))
        self.assertEqual(len(bad), 2, bad)
        self.assertIn("PS_ON（CH1）讀回吸合，正常應該釋放（= PSU 斷電狀態）", bad[0])
        self.assertIn("PWR_SW（CH2）讀回吸合，正常應該釋放（= 電源鍵一直按著）", bad[1])
        self.assertEqual(HP.relay_health({}, None, None), [])

    def test_relay_name(self):
        r = FakeRelay(self.board, 2, "NO", self.clk, self.ev)
        self.assertEqual(HP.relay_name(r), "USBRelay2 序號 959BI")
        r.idn = "DLL · 序號 ABCDE · 2 路"
        self.assertEqual(HP.relay_name(r), "序號 ABCDE")
        r.idn = ""
        self.assertEqual(HP.relay_name(r), "USB 繼電器")


HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class GuiTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        import time
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.time = time
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self._spin(1.0)

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        t = self.time.time()
        while self.time.time() - t < s:
            self.app.update()
            self.time.sleep(0.02)

    def test_blink_5s_texts(self):
        """💡 PWR_SW 5 s；0.115（12-10「pson 就不控制」）起沒有 💡 PS_ON：_relay_blink("ps") 不跳確認、不動繼電器"""
        from tkinter import messagebox
        a = self.app
        a.v["rl_sw_ch"].set("2")
        seen, logs = [], []
        orig_ask, orig_log = messagebox.askyesno, a.log
        messagebox.askyesno = lambda title, txt, **k: seen.append(txt) or True
        a.log = lambda m, *x, **k: logs.append(m)
        try:
            a._relay_blink("sw")
            a._relay_blink("ps")
        finally:
            messagebox.askyesno, a.log = orig_ask, orig_log
        self.assertEqual(len(seen), 1)                                  # 只有 PWR_SW 跳確認
        self.assertIn("測試主機現在開著（有連線）", seen[0])            # 示範模式：主機一直連著
        self.assertIn("按住 5 s 再放開", seen[0])                      # 使用者：「💡 PWR_SW 改到 5 秒」
        self.assertIn("5 秒多後會關機", seen[0])                       # 使用者實測：要 5 秒以上才會 off
        self.assertIn("主機關著時點 → 只短按 0.5 s（開機）", seen[0])
        self.assertIn("PS_ON 那顆程式不會動", seen[0])
        self.assertIn("PS_ON 不控制", a.v_status.get())
        self.assertEqual([m for m in logs if "💡" in m], ["💡（示範）PWR_SW CH2 反轉 5 s 再回到正常狀態"])

    def test_blink_host_off_short_press(self):
        """0.120（12-11 使用者：「起來後，又馬上 power off」）：主機關著（沒連線）→ 💡 只短按 0.5 s（按住 5 秒會開了又被強制關機）；
        接法選 NC → 確認視窗先警告"""
        from tkinter import messagebox
        a = self.app
        a.v["rl_sw_ch"].set("1")
        a.v["rl_sw_wr"].set("NC")
        seen, logs = [], []
        orig_ask, orig_log, orig_alive = messagebox.askyesno, a.log, a._host_alive_fn
        messagebox.askyesno = lambda title, txt, **k: seen.append(txt) or True
        a.log = lambda m, *x, **k: logs.append(m)
        a._host_alive_fn = lambda: (lambda: False)
        try:
            a._relay_blink("sw")
        finally:
            messagebox.askyesno, a.log, a._host_alive_fn = orig_ask, orig_log, orig_alive
            a.v["rl_sw_wr"].set("NO")
        self.assertIn("測試主機現在沒連線（關著）：CH1 短按 0.5 s", seen[0])
        self.assertIn("按住 4 秒以上，主機會開機後又被強制關機", seen[0])
        self.assertTrue(seen[0].startswith("⚠ 接法設成 NC"))
        self.assertEqual([m for m in logs if "💡" in m], ["💡（示範）PWR_SW CH1 反轉 0.5 s 再回到正常狀態"])

    def test_reboot_now_no_double(self):
        a = self.app
        a._reboot_busy = True
        a._host_reboot_now()
        self.assertIn("正在重開", a.v_status.get())
        a._reboot_busy = False


class RelayChannelCountTest(unittest.TestCase):
    """0.120（12-11 使用者：「PWR SW 沒反應」→ 單 port 繼電器（USBRelay1）、UI 還選 CH2）：連上就擋，說明要改哪一路"""

    def _patch(self, nch):
        from u2core import usbrelay as UR
        sent = []

        class B:
            pass

        class R:
            def __init__(self, be, sn, ch, wr):
                self.channel, self.wiring, self.b = int(ch), wr, B()
                self.b.nch = nch
                self.idn = "USBRelay HID（Windows 原生，免 DLL）· 16C0:05DF · USBRelay1 · 序號 959BI"
                self.closed = False

            def connect(self):
                return self.idn

            def set_relay(self, on):
                sent.append(on)

            def close(self):
                self.closed = True
        self._orig = UR.Relay
        UR.Relay = R
        self.addCleanup(lambda: setattr(UR, "Relay", self._orig))
        return sent

    def test_single_port_board_rejects_ch2(self):
        sent = self._patch(1)
        with self.assertRaises(HP.RelayChannelError) as cm:
            HP.open_relay({}, "2", "NO")
        self.assertEqual((cm.exception.nch, cm.exception.ch), (1, 2))
        self.assertIn("繼電器板只有 1 路（USBRelay1 序號 959BI），PWR_SW 選的是 CH2 → ④「繼電器 PWR_SW」要選 CH1",
                      str(cm.exception))
        self.assertEqual(sent, [])                                       # 沒送任何指令（不進 45 s 掉線重連）
        with self.assertRaises(HP.RelayChannelError):
            HP.relay_blink({}, "2", 0.0, sleep=lambda s: None)

    def test_ok_and_unknown_count(self):
        self._patch(1)
        self.assertEqual(HP.open_relay({}, "1", "NO").channel, 1)
        self._patch(0)                                                   # 讀不到路數（序列型板）→ 不擋
        self.assertEqual(HP.open_relay({}, "3", "NO").channel, 3)
        self._patch(4)
        with self.assertRaises(HP.RelayChannelError) as cm:
            HP.open_relay({}, "5", "NO")
        self.assertIn("要選 CH1–4", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
