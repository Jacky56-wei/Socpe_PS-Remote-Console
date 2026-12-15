# -*- coding: utf-8 -*-
"""0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t → 回 3.3 V」，
觸發在 OFF 那一刻）→ ARB = VIN 停留 → 0 V OFF t → 回到 VIN（保持）；輔 6104B 用 VIN ↓ 自己觸發、觸發點第 2 格，
每個 case 依 OFF t 開輔時基；Mean 取 OFF 前；VIN Width = OFF 時間（LeCroy：第一個轉態是下降 → 量下降到上升）；
舊 pattern 匯入／編輯過的 case 不再套用；UI 開始前讀回示波器的斜率不再蓋掉 Test ID 規定的斜率"""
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


class Pattern(unittest.TestCase):
    def test_steps_on_off_on(self):
        p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV11"]}
        p.update(t="10/730", vin="3.3", on0="2s")
        cs = T.tid_cases("SV11", p)
        self.assertEqual([c["label"] for c in cs], ["OFF t 10 ms", "OFF t 730 ms"])
        cfg = cs[1]["make"](1)
        st = [s_[:2] for s_ in cfg.steps]
        self.assertEqual(st[0], [3.3, 2.0])                                   # DUT 供電電壓先停 2 s
        self.assertEqual(st[1][0], 0.0)
        self.assertAlmostEqual(st[1][1], 0.73)                                # OFF t
        self.assertEqual(st[2][0], 3.3)                                       # 回到 DUT 供電電壓
        self.assertTrue(cfg.last_value)                                       # ARB 結束停在 VIN（DUT 繼續有電）
        v0, v1, top = C._arb_levels(cfg)
        self.assertEqual((v0, v1, top), (3.3, 3.3, 3.3))

    def test_old_override_ignored(self):
        old = {"name": "SV11", "shape": "UDEF", "steps": [[0.0, 2.0, 0, "OFF（t 計時起點前）"], [3.3, 0.01, 1, "ON"],
                                                           [0.0, 2.0, 0, "OFF 2 s"], [3.3, 0.002, 1, "ON"]]}
        new = {"name": "SV11", "shape": "UDEF", "steps": [[3.3, 1.0, 0, "ON"], [0.0, 0.01, 0, "OFF"], [3.3, 0.002, 0, "ON"]]}
        self.assertIsNone(T.case_override({"override": {"0": old}}, 0))
        self.assertEqual(T.case_override({"override": {"0": new}}, 0), new)


class Timebase(unittest.TestCase):
    def test_covers_off_and_back(self):
        for t_off in (0.01, 0.04, 0.25, 0.73, 1.0, 5.0):
            td, dl = C.tid11_timebase(t_off, 0.05)
            d = 5 + dl / td
            self.assertAlmostEqual(d, C.TID11_TRIG_DIV)
            self.assertGreaterEqual(td, 0.05)
            self.assertGreaterEqual((10 - d) * td, 1.3 * t_off + C.TID11_AFTER_S - 1e-9, (t_off, td))
            m = td / 10 ** np.floor(np.log10(td) + 1e-9)
            self.assertTrue(any(abs(m - k) < 1e-6 for k in (1, 2, 5)), td)

    def test_real(self):
        self.assertEqual(C.tid11_timebase(0.01, 0.05), (0.05, -0.15))         # 觸發後 400 ms 夠
        self.assertEqual(C.tid11_timebase(0.73, 0.05), (0.2, -0.6))           # OFF 730 ms → 0.2 s/div、觸發後 1.6 s
        self.assertEqual(C.tid11_timebase(1.0, 0.05), (0.2, -0.6))

    def test_std(self):
        self.assertEqual(C.SLAVE_TB_STD["SV11"], (0.05, -0.15))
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
    cap.links = {"slave": _L(0.05, -0.15), "master": _L(0.01, -0.0016, "8208HD")}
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

    def test_t_off_and_timebase(self):
        cap = _cap()
        self.assertAlmostEqual(cap._tid11_t(1), 0.04)
        self.assertAlmostEqual(cap._tid11_t(2), 0.73)
        ss = cap.links["slave"]
        cap._case_timebase(1)
        self.assertEqual((ss.td, ss.dl), (0.05, -0.15))
        cap._case_timebase(2)
        self.assertEqual((ss.td, ss.dl), (0.2, -0.6))
        self.assertTrue(any("OFF t 730 ms" in x for x in cap.logs), cap.logs)
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, -0.15))

    def test_gate_before_off(self):
        cap = _cap()
        cap._case_timebase(2)
        for m in ("6104B", "8208HD"):
            g = [s for s in cap._pm_slots[m] if s["param"] == "MEAN"][0]["tgate"]
            self.assertLess(g[1], 0, m)                                       # Mean 取 OFF（觸發）前 = DUT 供電電壓
        self.assertIsNone([s for s in cap._pm_slots["6104B"] if s["param"] == "WID"][0].get("gate"))

    def test_slave_self_trigger(self):
        cap = _cap()
        cap._arb_on = lambda: True
        self.assertEqual(cap._slave_self_trig(), (1, 3.135))                  # 輔 C1 VIN 下降 95 %

    def test_width_is_off_time(self):
        t = np.linspace(-0.1, 0.4, 50001)
        y = np.where((t >= 0.0) & (t < 0.04), 0.0, 3.3)                      # OFF 40 ms 後回到 3.3 V
        sl = {"param": "WID", "ch1": 1}
        self.assertAlmostEqual(PM.local(sl, {1: (t, y)}), 0.04, delta=1e-4)
        y2 = np.where((t >= 0.0) & (t < 0.04), 3.3, 0.0)                     # 舊 pattern：正脈衝 → 上升到下降
        self.assertAlmostEqual(PM.local(sl, {1: (t, y2)}), 0.04, delta=1e-4)


class OffAnalysis(unittest.TestCase):
    """0.128：Test ID 11 VIN OFF 到 0 V 也跑 VIN dip 分析（VBUS／BUSPG／DUT reset）→ 報告「關鍵實測」VIN OFF＋判讀"""
    def test_brownout_hook_and_key(self):
        cap = _cap("10")
        cap._arb_on = lambda: True
        cap._m_reset = False
        cap.cfg["chans"]["6104B"] = [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]
        t = np.linspace(-0.1, 0.4, 5001)
        off = (t >= 0.0) & (t < 0.01)
        vin = np.where(off, 0.0, 3.3)
        vbus = np.where(off, 2.91, 3.25)                                      # PLP 接手穩壓
        pg = np.where(off, 0.0, 3.3)
        w = {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("6104B", 3): (t, pg)}
        r = cap._brownout(3, w, True)
        self.assertTrue(r["dip"])
        self.assertAlmostEqual(r["dip_ms"], 10.0, delta=0.5)
        self.assertEqual(r["verdict"], "直接回復（PLP 沒重開，rebuck）")
        self.assertTrue(any(x.startswith("第 3 次 Test ID 11 ON-OFF-ON：") for x in cap.logs), cap.logs)
        from scope_wave_saver import report as R
        js = {"brownout": r, "pmeas": [{"示波器": "6104B", "訊號": "VIN", "參數": "WID", "示波器值": 0.01, "PC 計算": 0.01}]}
        k = R._key_of(11, "OFF t 10 ms", [js])
        self.assertIn("VIN OFF 10.00 ms", k)
        self.assertIn("直接回復", k)
        self.assertNotIn("VIN ON", k)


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
