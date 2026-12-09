# -*- coding: utf-8 -*-
"""0.094（12-09 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」「不確定 relay map 是哪顆」）：
- hostpower.pwrsw_cycle：長按（強制關機）→ DUT 斷電 → 等 → 短按（開機）→ 等連回
- PS_ON／PWR_SW 通道、接法由 UI 指定（relay_settings 覆蓋共用設定）
- capture：主機卡住先 PWR_SW 自動救，救回不跳提示；救不回才暫停等人"""
from __future__ import annotations

import os
import sys
import threading
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP  # noqa: E402
from tests.test_host_retry_dut_off import _cap  # noqa: E402


class FakeRelay:
    def __init__(self, clk):
        self.clk, self.ev = clk, []

    def host(self, on):
        self.ev.append((round(self.clk.t, 2), bool(on)))


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeVar:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v


class FakeS:
    def __init__(self, d):
        self.d = d

    def tab_var(self, tab, name, default):
        return FakeVar(self.d.get((tab, name), default))


class PwrSwCycleTest(unittest.TestCase):
    def test_long_then_short_then_alive(self):
        clk = Clock()
        r = FakeRelay(clk)
        st = {"n": 0}
        off = []

        def state():
            st["n"] += 1
            return "ok" if st["n"] >= 30 else "down"
        ok, msg = HP.pwrsw_cycle(r, state, log=lambda *_: None, sleep=clk.sleep, now=clk.now, settle_s=0,
                                 on_off=lambda: off.append(clk.t) or "DUT 0 V")
        self.assertTrue(ok, msg)
        # 按下 0 s → 放開 6 s；短按 11 s → 11.5 s
        self.assertEqual(r.ev[:4], [(0.0, True), (6.0, False), (11.0, True), (11.5, False)])
        self.assertEqual(off, [6.0])                                 # 長按放開後才 DUT 斷電

    def test_never_alive(self):
        clk = Clock()
        r = FakeRelay(clk)
        ok, msg = HP.pwrsw_cycle(r, lambda: "down", log=lambda *_: None, sleep=clk.sleep, now=clk.now, boot_s=20)
        self.assertFalse(ok)
        self.assertIn("沒連回", msg)
        self.assertFalse(r.ev[-1][1])                                # 一定放開

    def test_stop(self):
        clk = Clock()
        r = FakeRelay(clk)
        e = threading.Event()
        e.set()
        ok, _ = HP.pwrsw_cycle(r, lambda: "ok", log=lambda *_: None, stop_evt=e, sleep=clk.sleep, now=clk.now)
        self.assertFalse(ok)
        self.assertEqual(r.ev, [(0.0, True), (6.0, False)])          # 長按完就停，不再短按開機


class RelaySettingsTest(unittest.TestCase):
    def test_override(self):
        try:
            import u2core.usbrelay  # noqa: F401
        except Exception:  # noqa: BLE001
            self.skipTest("沒有 u2core")
        S = FakeS({("spor", "relay_ch"): "1", ("spor", "relay_wiring"): "NC", ("usbrelay", "serial"): "959BI"})
        be, sn, ch, wr = HP.relay_settings(S)
        self.assertEqual((sn, ch, wr), ("959BI", 1, "NC"))
        _be, _sn, ch, wr = HP.relay_settings(S, "2", "NO")
        self.assertEqual((ch, wr), (2, "NO"))
        _be, _sn, ch, _wr = HP.relay_settings(S, "無")
        self.assertEqual(ch, 1)

    def test_ch_override(self):
        self.assertEqual(HP.ch_override("2"), 2)
        self.assertEqual(HP.ch_override("CH3"), 3)
        self.assertIsNone(HP.ch_override("無"))
        self.assertIsNone(HP.ch_override(""))
        self.assertIsNone(HP.ch_override("9"))

    def test_recover_no_channel(self):
        ok, msg = HP.pwrsw_recover(None, lambda: "ok", "無")
        self.assertFalse(ok)
        self.assertIn("通道", msg)


class CaptureRecoverTest(unittest.TestCase):
    def _cap(self):
        cap = _cap(lambda *a, **k: (True, ""))
        cap.HANG_POLL_S = 0.01
        cap.HANG_SETTLE_S = 0.0
        ev = []
        cap.emit = lambda k, d: ev.append((k, d))
        return cap, ev

    def test_pwrsw_ok_no_popup(self):
        cap, ev = self._cap()
        calls = []

        def fn(log, stop_evt, on_off=None):
            calls.append(on_off)
            return True, "連回"
        cap.cfg["nvme"]["pwrsw"] = fn
        cap.cfg["nvme"]["alive"] = lambda: False
        self.assertTrue(cap._host_hang_wait(11, "開主機 180 s 沒連回"))
        kinds = [k for k, _d in ev]
        self.assertNotIn("host_hang", kinds)                         # 不跳提示
        self.assertTrue(ev[-1][1].get("pwrsw"))
        self.assertEqual(len(calls), 1)
        self.assertTrue(callable(calls[0]))                          # DUT 斷電的 hook 有帶進去

    def test_pwrsw_fail_then_popup(self):
        cap, ev = self._cap()
        n = {"k": 0}
        cap.cfg["nvme"]["pwrsw"] = lambda log, stop_evt, on_off=None: (n.__setitem__("k", n["k"] + 1) or (False, "沒連回"))
        m = {"k": 0}

        def alive():
            m["k"] += 1
            return m["k"] >= 3
        cap.cfg["nvme"]["alive"] = alive
        self.assertTrue(cap._host_hang_wait(11, "x"))
        self.assertEqual(n["k"], cap.PWRSW_TRIES)                    # 試 2 次
        kinds = [k for k, _d in ev]
        self.assertIn("host_hang", kinds)                            # 再跳提示等人
        self.assertEqual(kinds[-1], "host_back")

    def test_dut_zero_no_psu(self):
        cap, _ev = self._cap()
        cap.psu = None
        self.assertEqual(cap._dut_zero_now(), "")


if __name__ == "__main__":
    unittest.main()
