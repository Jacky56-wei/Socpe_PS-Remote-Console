# -*- coding: utf-8 -*-
"""0.114（2026-12-10 17:03 實機 Test ID 10 Case 4 92.5 %：開機卡 Q-code 31，PWR_SW 自動救 2 次中）：
使用者：「都沒反應」「重上 usb relay 也沒反應」「UI 重開又可以控制 usb relay」「是 ui 當了?」
→ 不是當掉：自動救（2 次 × 長按 10 s → 短按 → 等 180 s）期間 💡 被擋、暫停視窗要 2 次都救不回才跳，
  log 又整段空白 → 看起來像當掉。改：
- 自動救一開始就跳「測試主機沒連回」視窗（d["auto"]），可以手動按 PWR_SW 或「✋ 停止自動救」（capture.take_over）
- 手動接手 → 自動救這一步做完就停，改等人處理（不會跟手動按的疊在一起）
- 等主機時 log 不再空白：PWR_SW 短按開機後每 30 s、暫停等人每 60 s 寫一行
- 擷取中點 💡 也寫一行 log（看得出程式有收到）

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_rescue_takeover.py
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


class Clock:
    def __init__(self):
        self.t = 1000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeRelay:
    channel = 2

    def __init__(self):
        self.seq = []

    def host(self, on):
        self.seq.append(bool(on))


class ProgressLogTest(unittest.TestCase):
    def setUp(self):
        HP._LAST.clear()

    def test_boot_wait_logs_every_30s(self):
        c, logs = Clock(), []
        ok, msg = HP.pwrsw_cycle(FakeRelay(), lambda: "down", log=logs.append, long_s=1, gap_s=0, short_s=0.5,
                                 boot_s=95, settle_s=0, sleep=c.sleep, now=c.now)
        self.assertFalse(ok)
        self.assertIn("95 s 還沒連回", msg)
        prog = [x for x in logs if x.startswith("… PWR_SW 短按開機後")]
        self.assertEqual([p.split("後 ")[1].split(" s")[0] for p in prog], ["30", "60", "90"])   # 每 30 s 一行

    def test_back_quick_no_progress(self):
        c, logs = Clock(), []
        n = {"k": 0}

        def state():
            n["k"] += 1
            return "ok" if n["k"] > 3 else "down"
        ok, _m = HP.pwrsw_cycle(FakeRelay(), state, log=logs.append, long_s=1, gap_s=0, short_s=0.5,
                                boot_s=180, settle_s=0, sleep=c.sleep, now=c.now)
        self.assertTrue(ok)
        self.assertFalse([x for x in logs if x.startswith("… PWR_SW 短按開機後")])


class CaptureTakeOverTest(unittest.TestCase):
    def _cap(self):
        cap = _cap(lambda *a, **k: (True, ""))
        cap.HANG_POLL_S = 0.01
        cap.HANG_SETTLE_S = 0.0
        cap.HANG_WAIT_S = 0.08
        cap.HANG_LOG_S = 0.02
        logs, ev = [], []
        cap.log = logs.append
        cap.emit = lambda k, d: ev.append((k, d))
        cap.cfg["nvme"]["alive"] = lambda: False
        return cap, logs, ev

    def test_popup_at_start_of_each_try_then_pause(self):
        cap, logs, ev = self._cap()
        cap.cfg["nvme"]["pwrsw"] = lambda log, stop_evt, on_off=None: (False, "沒連回")
        self.assertFalse(cap._host_hang_wait(4, "第 4 次開主機 180 s 沒連回"))
        hangs = [d for k, d in ev if k == "host_hang"]
        self.assertEqual([d.get("auto") for d in hangs], [1, 2, None])      # 第 1、2 次自動救一開始就跳，最後暫停等人
        self.assertEqual(hangs[0]["auto_n"], cap.PWRSW_TRIES)
        self.assertEqual(hangs[-1]["pwrsw_tries"], cap.PWRSW_TRIES)
        self.assertFalse(hangs[-1]["manual"])
        self.assertTrue(any("拔測試主機 AC" in x for x in logs if x.startswith("⏸")))
        self.assertTrue(any(x.startswith("… 暫停等測試主機") for x in logs))   # 暫停等人也有 log（不再整段空白）

    def test_take_over_stops_rescue(self):
        cap, logs, ev = self._cap()
        seen = []

        def fn(log, stop_evt, on_off=None):
            seen.append(stop_evt.is_set())
            self.assertTrue(cap.take_over("手動按 PWR_SW 長按"))           # 使用者在自動救中按了
            seen.append(stop_evt.is_set())                                   # pwrsw_cycle 看得到「停」
            return False, "已停止"
        cap.cfg["nvme"]["pwrsw"] = fn
        self.assertFalse(cap._host_hang_wait(4, "x"))
        self.assertEqual(seen, [False, True])
        hangs = [d for k, d in ev if k == "host_hang"]
        self.assertEqual([d.get("auto") for d in hangs], [1, None])         # 第 2 次沒做
        self.assertTrue(hangs[-1]["manual"])
        self.assertEqual(hangs[-1]["pwrsw_tries"], 1)
        self.assertTrue(any(x.startswith("✋ 手動按 PWR_SW 長按 → 停止 PWR_SW 自動救") for x in logs))
        self.assertTrue(any(x.startswith("✋ 手動接手：停止 PWR_SW 自動救（做了 1 次）") for x in logs))
        pause = next(x for x in logs if x.startswith("⏸"))
        self.assertIn("已停止 PWR_SW 自動救", pause)
        self.assertFalse([x for x in logs if x.startswith("✗ 已停止")])      # 不寫成失敗
        stops = [x for x in logs if x.startswith("■ ")]
        self.assertTrue(stops and "還沒連回" in stops[0])                     # 接手後照樣等人（等滿才停，不是接手就停擷取）

    def test_take_over_when_not_rescuing(self):
        cap, logs, _ev = self._cap()
        self.assertFalse(cap.take_over("x"))
        self.assertFalse(cap.rescue_skip.is_set())
        self.assertFalse(logs)

    def test_next_hang_rescues_again(self):
        cap, logs, ev = self._cap()
        cap.rescue_skip.set()                                                 # 上一次手動接手留下來的
        n = {"k": 0}
        cap.cfg["nvme"]["pwrsw"] = lambda log, stop_evt, on_off=None: (n.__setitem__("k", n["k"] + 1) or (False, "x"))
        cap._host_hang_wait(9, "x")
        self.assertEqual(n["k"], cap.PWRSW_TRIES)                             # 下一次卡住照樣自動救 2 次


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class RescuePopupGuiTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.logs = []
        self.app.log = self.logs.append
        self._spin(1.0)
        self.app.v["rl_ps_ch"].set("1")
        self.app.v["rl_sw_ch"].set("2")

    def tearDown(self):
        try:
            self.app.cap = None
            self.app._hang_close()
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, wdg):
        return bool(wdg.winfo_ismapped()) and wdg.winfo_height() > 10

    def test_auto_popup_then_pause_same_window(self):
        a = self.app
        a._hang_popup({"seq": 4, "why": "第 4 次開主機 180 s 沒連回", "auto": 1, "auto_n": 2, "pwrsw_tries": 0,
                       "wait_s": 300.0})
        self._spin(1.2)
        w = a._hang_win
        self.assertTrue(w.winfo_ismapped())
        self.assertGreater(w.winfo_height(), 150)
        self.assertIn("自動救中（第 1/2 次）", a.v_hang_head.get())
        self.assertIn("✋ 停止自動救", a.v_hang_body.get())
        self.assertTrue(self._shown(a._hang_stop_btn))                       # 「✋ 停止自動救」真的看得到
        for b in a._hang_btns:                                               # 自動救中也能手動按 PWR_SW
            self.assertTrue(self._shown(b))
            self.assertFalse(b.instate(["disabled"]))
        self.assertIn("PWR_SW 自動救中", a.v_hang_left.get())
        self.assertNotIn("最多 5 分", a.v_hang_left.get())
        a._hang_win.withdraw()                                               # 使用者按「知道了」
        a._hang_popup({"seq": 4, "why": "x", "auto": 2, "auto_n": 2, "pwrsw_tries": 1, "wait_s": 300.0})
        self._spin(0.3)
        self.assertIs(a._hang_win, w)                                        # 同一個視窗，只更新內容
        self.assertFalse(w.winfo_ismapped())                                 # 自動救第 2 次不硬跳出來
        self.assertIn("第 2/2 次", a.v_hang_head.get())
        a._hang_popup({"seq": 4, "why": "x", "pwrsw_tries": 2, "wait_s": 300.0})   # 救不回 → 要人處理
        self._spin(1.2)
        self.assertIs(a._hang_win, w)
        self.assertTrue(w.winfo_ismapped())                                  # 叫回前面
        self.assertIn("擷取暫停中", a.v_hang_head.get())
        self.assertIn("拔測試主機 AC", a.v_hang_body.get())
        self.assertFalse(a._hang_stop_btn.winfo_ismapped())                  # 沒在自動救 → 不顯示停止鈕
        self.assertTrue(self._shown(a._hang_ok_btn))
        self.assertRegex(a.v_hang_left.get(), r"已等 0:0[0-9]／最多 5 分")

    def test_stop_auto_and_press_take_over(self):
        a = self.app
        calls = []

        class Cap:
            running = True

            def take_over(self, why):
                calls.append(why)
                return len(calls) == 1
        a.cap = Cap()
        a._hang_popup({"seq": 4, "why": "x", "auto": 1, "auto_n": 2, "wait_s": 300.0})
        self._spin(0.5)
        a._hang_stop_auto()
        self._spin(0.3)
        self.assertEqual(calls, ["按「停止自動救」"])
        self.assertIn("已叫自動救停下來", a.v_hang_msg.get())
        self.assertFalse(a._hang_stop_btn.winfo_ismapped())                  # 停了 → 鈕收起來
        a._hang_press("long")                                                # 示範模式：只寫 log
        self._spin(0.2)
        self.assertEqual(len(calls), 2)                                      # 手動按也會叫 take_over
        self.assertTrue(any(x.startswith("⏻ 手動 PWR_SW 長按") for x in self.logs))

    def test_press_during_auto_logs_taken_over(self):
        a = self.app

        class Cap:
            running = True

            def take_over(self, why):
                return True
        a.cap = Cap()
        a._hang_popup({"seq": 4, "why": "x", "auto": 1, "auto_n": 2, "wait_s": 300.0})
        self._spin(0.3)
        a._hang_press("short")
        self._spin(0.2)
        self.assertTrue(any("已停止自動救" in x for x in self.logs if x.startswith("⏻ 手動 PWR_SW 短按")))

    def test_bulb_during_capture_logs_and_opens_window(self):
        from tkinter import messagebox
        a = self.app

        class Cap:
            running = True
        a.cap = Cap()
        shown = []
        orig = messagebox.showinfo
        messagebox.showinfo = lambda *x, **k: shown.append(x)
        try:
            a._relay_blink("ps")                                             # 擷取中、主機沒卡 → 說明視窗＋log
            self.assertEqual(len(shown), 1)
            self.assertTrue(any(x.startswith("💡 擷取中點 PS_ON → 不能點") for x in self.logs))
            a._hang_popup({"seq": 4, "why": "x", "auto": 1, "auto_n": 2, "wait_s": 300.0})
            a._hang_win.withdraw()
            self._spin(0.2)
            a._relay_blink("sw")                                             # 自動救中 → 叫出視窗
            self._spin(0.3)
            self.assertTrue(a._hang_win.winfo_ismapped())
            self.assertEqual(len(shown), 1)
            self.assertTrue(any(x.startswith("💡 擷取中點 PWR_SW → 叫出") for x in self.logs))
        finally:
            messagebox.showinfo = orig


if __name__ == "__main__":
    unittest.main()
