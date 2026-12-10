# -*- coding: utf-8 -*-
"""12-10 使用者：「test id 11：示波器要抓 arb off 那時間」
→ Test ID 11 觸發 RSTn ↓（ARB OFF 之後 PLP 撐住才拉低）；輔時基每個 case 依 t ON＋PLP 撐住時間開，觸發點第 8 格；
  學 OFF → RSTn ↓ 的時間；輔 Mean 量 VIN ON 那段；UI 開始前讀回示波器的斜率不再蓋掉 Test ID 規定的斜率"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import pmeas as PM  # noqa: E402


class Timebase(unittest.TestCase):
    def test_covers_on_and_hold(self):
        for t_on in (0.01, 0.04, 0.25, 0.73, 1.0, 5.0):
            for hold in (0.1, 0.137, 0.5):
                td, dl = C.tid11_timebase(t_on, hold, 0.05)
                d = 5 + dl / td
                self.assertAlmostEqual(d, C.TID11_TRIG_DIV)
                self.assertGreaterEqual(td, 0.05)
                self.assertGreaterEqual((d - 0.5) * td, 1.3 * (t_on + hold) - 1e-9, (t_on, hold, td))
                m = td / 10 ** np.floor(np.log10(td) + 1e-9)
                self.assertTrue(any(abs(m - k) < 1e-6 for k in (1, 2, 5)), td)

    def test_real(self):
        self.assertEqual(C.tid11_timebase(0.04, 0.13, 0.05), (0.05, 0.15))      # 前 400 ms 夠
        self.assertEqual(C.tid11_timebase(0.73, 0.13, 0.05), (0.2, 0.6))       # t 730 ms → 0.2 s/div

    def test_std(self):
        self.assertEqual(C.SLAVE_TB_STD["SV11"], (0.05, 0.15))
        self.assertEqual(T.TID_SLOPE["SV11"], "NEG")


class _L:
    def __init__(self, td, dl, model="6104B"):
        self.td, self.dl, self.model, self.sent = td, dl, model, []

    def q(self, c):
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")

    def w(self, c):
        self.sent.append(c)
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])


def _cap(t_list="40/730"):
    cap = C.Capture.__new__(C.Capture)
    cap.logs = []
    cap.log = cap.logs.append
    cap.links = {"slave": _L(0.05, 0.15), "master": _L(0.01, -0.0016, "8208HD")}
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV11"]}
    p.update(t=t_list, vin="3.3")
    cap.cfg = {"arb": {"chans": [{"tpl": "SV11", "p": p, "ch": 1}], "nsweep": 2}, "count": 2,
               "chans": {"6104B": [(1, "VIN")], "8208HD": [(8, "RSTn")]}}
    cap._pm_slots = {"6104B": PM.parse(PM.fixed_rows("6104B", tpl="SV11"), "6104B", 4),
                     "8208HD": PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)}
    return cap


class CaseFlow(unittest.TestCase):
    def setUp(self):
        self._pend = C._tb_pending_path
        C._tb_pending_path = lambda: os.path.join(os.path.dirname(__file__), "_tmp_tb_pending_tid11.json")

    def tearDown(self):
        try:
            os.remove(C._tb_pending_path())
        except OSError:
            pass
        C._tb_pending_path = self._pend

    def test_t_on_and_timebase(self):
        cap = _cap()
        self.assertAlmostEqual(cap._tid11_t(1), 0.04)
        self.assertAlmostEqual(cap._tid11_t(2), 0.73)
        ss = cap.links["slave"]
        cap._case_timebase(1)
        self.assertEqual((ss.td, ss.dl), (0.05, 0.15))
        cap._case_timebase(2)
        self.assertEqual((ss.td, ss.dl), (0.2, 0.6))
        self.assertTrue(any("t ON 730 ms" in x for x in cap.logs), cap.logs)
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.15))

    def test_gate_on_vin_pulse(self):
        cap = _cap()
        cap._off_hold = 0.13
        cap._case_timebase(1)
        sl = cap._pm_slots["6104B"]
        g = [s for s in sl if s["param"] == "MEAN"][0]["tgate"]
        self.assertAlmostEqual(g[0], -0.13 - 0.85 * 0.04, places=4)           # VIN ON 中間 70 %
        self.assertAlmostEqual(g[1], -0.13 - 0.15 * 0.04, places=4)
        self.assertIsNone([s for s in sl if s["param"] == "WID"][0].get("gate"))
        gm = cap._pm_slots["8208HD"][0]["tgate"]
        self.assertLess(gm[1], 0)                                            # 主：觸發（RSTn ↓）前

    def test_off_learn(self):
        cap = _cap()
        t = np.linspace(-0.4, 0.1, 50001)
        y = np.where((t >= -0.17) & (t < -0.13), 3.3, 0.0)                  # ON 40 ms，OFF 後 130 ms RSTn ↓
        self.assertAlmostEqual(cap._off_learn(1, (t, y)), 130.0, delta=0.1)
        self.assertAlmostEqual(cap._off_hold, 0.13, delta=1e-4)
        cap._off_learn(2, (t, np.zeros_like(t)))                            # 觸發前整段 0 V → 加倍
        self.assertGreaterEqual(cap._off_hold, 0.8)


class GuiSlope(unittest.TestCase):
    """UI：Test ID 規定的斜率優先；示波器讀回不算使用者設定；使用者在這個 Test ID 點過才不覆蓋"""
    def _fake(self, tpl):
        from scope_wave_saver import gui as G

        class V:
            def __init__(self, v):
                self.v = v

            def get(self):
                return self.v

            def set(self, v):
                self.v = v
        a = G.WaveSaverUI.__new__(G.WaveSaverUI)
        a._T = T
        a.v = {"arb_tpl": V(tpl), "trig_slope": V("EITHER")}
        a._sync_trig_level = lambda: None
        a._trig_slope_user, a._trig_slope_user_tpl = False, None
        return a

    def test_tid_slope_wins(self):
        try:
            a = self._fake("SV11")
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"gui 載入不了：{e}")
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "NEG")
        a.v["trig_slope"].set("EITHER")
        a._on_slope_click()                                  # 使用者在 Test ID 11 點了 Either → 保留
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "EITHER")
        a.v["arb_tpl"].set("SV10")                           # 換 Test ID → 回到 Test ID 10 的 ↑
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "POS")
        a.v["arb_tpl"].set("CUSTOM")
        self.assertIsNone(a._tid_slope())


if __name__ == "__main__":
    unittest.main()
