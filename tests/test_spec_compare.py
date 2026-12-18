# -*- coding: utf-8 -*-
"""0.116（2026-12-10 使用者）：
- 「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」→ wavecheck.plp_events、capture._plp_events、
  designref.plp_spec、report.mp5519_tables／brownout_case_table
- 「Reset 觸發也要有實際量測表格跟 spec 對比」→ wavecheck.trips（Rising 階梯也記拉 high）、report.reset_trip_table
- 「Rail Sequence 我有打算一起排程測試」→ Test ID 12 輔改 VIN ↓ 自己觸發的狀態記在連線上，下一個 Test ID 一定改回 EX10

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_spec_compare.py
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import designref as DR  # noqa: E402
from scope_wave_saver import report as RP  # noqa: E402
from scope_wave_saver import wavecheck as WC  # noqa: E402

HAVE_TOOL = os.path.isdir(os.path.join(_TOOL, "u2core"))


def _power_on():
    """Rail Sequence Power On：VIN 1 ms 0 → 3.3 V；VIN 過 2.5 V 後 3.25 ms VBUS 才開始（10 % 在 +3.4 ms）、
    0 → 3.29 V 線性 1.5 ms（10–90 % = 1.2 ms）；BUSPG 在 VBUS 過 3.05 V 拉高"""
    t = np.linspace(-0.01, 0.04, 50001)
    vin = np.interp(t, [-1, 0, 0.001, 1], [0, 0, 3.3, 3.3])
    ts = 0.001 * 2.5 / 3.3 + 0.00325
    vbus = np.interp(t, [-1, ts, ts + 0.0015, 1], [0, 0, 3.29, 3.29])
    return t, vin, vbus, np.where(vbus >= 3.05, 1.8, 0.0), np.clip((t - ts - 0.0015) * 1e3 * 0.15, 0.0, 31.2)   # 0.171：C4 VSTR


def _power_off():
    """Rail Sequence Power Off：VIN 1 ms 3.3 → 0；VBUS 跟著 VIN 掉到 2.82 V（BUSPG ↓）、下衝 2.75 V、1 ms 後穩在 2.91 V、
    撐到 180 ms 放完、5 ms 垮到 0；0.171 起 C4 = VSTR：31.2 V，BUSPG ↓ 後放電（180 ms 到 2.9 V）"""
    t = np.linspace(-0.05, 0.4, 450001)
    vin = np.interp(t, [-1, 0, 0.001, 1], [3.3, 3.3, 0, 0])
    td = (3.29 - 2.82) / 3.3 * 0.001
    vbus = np.interp(t, [-1, 0, td, td + 0.0003, td + 0.001, 0.18, 0.185, 1], [3.29, 3.29, 2.82, 2.75, 2.91, 2.91, 0, 0])
    vs = np.where(t < td, 31.2, np.sqrt(np.clip(31.2 ** 2 - (31.2 ** 2 - 2.9 ** 2) / 0.18 * (t - td), 2.9 ** 2, None)))
    return t, vin, vbus, np.where(t > td, 0.0, 1.8), vs


# Brownout 3 ms dip 到 2.5 V，rebuck（QPOR = 00）：VIN 一回來 VBUS 就接回
TB = np.linspace(-0.05, 0.45, 200001)
VIN_B = np.interp(TB, [-1, 0, 0.001, 0.004, 0.005, 1], [3.3, 3.3, 2.5, 2.5, 3.3, 3.3])
VB_REBUCK = np.interp(TB, [-1, 0, 0.0008, 0.0015, 0.002, 0.0045, 0.0055, 1], [3.29, 3.29, 2.85, 2.7, 2.95, 2.95, 3.29, 3.29])
PG_REBUCK = np.where((TB > 0.0009) & (TB < 0.006), 0.0, 3.3)


class PlpEventsTest(unittest.TestCase):
    def test_cold_power_on(self):
        t, vin, vbus, pg, ib = _power_on()
        r = WC.plp_events(t, vin, vbus, pg, ib)
        self.assertAlmostEqual(r["on"]["tpor_ms"], 3.40, delta=0.03)          # VIN 過 2.5 V → VBUS 10 %
        self.assertAlmostEqual(r["on"]["dvdt_ms"], 1.20, delta=0.03)          # VBUS 10 → 90 %
        self.assertTrue(r["on"]["vin_settled"])
        self.assertAlmostEqual(r["on"]["uvlo_cross_ms"], 0.2 / 3.3, delta=0.005)   # 1 ms 斜坡：2.4 → 2.6 V 0.06 ms
        self.assertTrue(DR.tpor_ok(r["on"], {"tpor_ms": 3.4}))
        self.assertAlmostEqual(r["pg_rise"]["vbus"], 3.05, delta=0.02)        # BUSPG 拉高那刻的 VBUS
        self.assertFalse(r["pg_rise"]["settled"])
        self.assertNotIn("pg_fall", r)
        self.assertNotIn("pre", r)                                             # 一開始 VIN 0 V：沒有掉之前的負載

    def test_slow_vin_ramp_is_not_dvdt(self):
        t = np.linspace(-0.01, 0.3, 310001)
        vin = np.interp(t, [-1, 0, 0.2, 1], [0, 0, 3.3, 3.3])                 # 200 ms 慢斜坡：VBUS 跟著 VIN
        tu = 0.2 * 2.5 / 3.3
        vbus = np.where(t > tu + 0.0034, vin - 0.01, 0.0)
        r = WC.plp_events(t, vin, vbus)
        self.assertAlmostEqual(r["on"]["tpor_ms"], 3.4, delta=0.05)
        self.assertFalse(r["on"]["vin_settled"])
        self.assertFalse(DR.tpor_ok(r["on"], {"tpor_ms": 3.4}))                # 200 ms 斜坡爬過 2.4–2.6 V 要 12 ms → 不比

    def test_power_off_plp_hold(self):
        t, vin, vbus, pg, vs = _power_off()
        r = WC.plp_events(t, vin, vbus, pg, vs)
        self.assertNotIn("p_w", r["pre"])                                     # 0.171：負載改由 capture 用 N6705 讀回
        self.assertAlmostEqual(r["pre"]["vin"], 3.3, delta=0.01)
        self.assertAlmostEqual(r["pre"]["vstr"], 31.2, delta=0.01)
        self.assertAlmostEqual(r["pg_fall"]["vstr_end"], 2.9, delta=0.3)
        f = r["pg_fall"]
        self.assertAlmostEqual(f["vbus"], 2.82, delta=0.02)
        self.assertAlmostEqual(f["vbus_min"], 2.75, delta=0.01)
        self.assertAlmostEqual(f["reg"], 2.91, delta=0.005)
        self.assertAlmostEqual(f["plp_ms"], 180.1, delta=0.5)
        self.assertEqual(f["plp_end"], "down")
        self.assertNotIn("on", r)

    def test_brownout_rebuck_vin_back(self):
        r = WC.plp_events(TB, VIN_B, VB_REBUCK, PG_REBUCK)
        f = r["pg_fall"]
        self.assertAlmostEqual(f["vbus_min"], 2.70, delta=0.01)
        self.assertAlmostEqual(f["reg"], 2.95, delta=0.005)
        self.assertEqual(f["plp_end"], "up")                                   # VIN 回來 e-fuse 直接接回（不是 PLP 放完）
        self.assertLess(f["plp_ms"], 6.0)
        self.assertTrue(r["pg_back"]["settled"])                               # VBUS 早就到 3.29 V 才放開 → 不是門檻點

    def test_not_enough_data(self):
        self.assertIsNone(WC.plp_events([0, 1], [0, 1], [0, 1]))
        t = np.linspace(0, 1, 1000)
        self.assertEqual(WC.plp_events(t, np.full_like(t, 3.3), np.full_like(t, 3.29)), {})


class TripRisingTest(unittest.TestCase):
    def test_rising_staircase_records_rise(self):
        """Case 2 Rising 0 → 3.3 V：從 L 開始也要記拉 high 的 VIN（之前只記從 H 開始的）"""
        lv = np.round(np.arange(0, 3.31, 0.1), 3)
        t = np.linspace(0, 0.02 * len(lv), 66001)
        vin = lv[np.minimum((t / 0.02).astype(int), len(lv) - 1)]
        pg = np.where(vin >= 3.1 - 1e-9, 1.8, 0.0)
        rst = np.where(vin >= 2.8 - 1e-9, 1.8, 0.0)
        b, r = WC.trips(t, pg, t, vin), WC.trips(t, rst, t, vin)
        self.assertFalse(b["was_high"])
        self.assertAlmostEqual(b["rise_v"], 3.1, delta=0.005)
        self.assertAlmostEqual(r["rise_v"], 2.8, delta=0.005)
        self.assertNotIn("fall_v", b)
        self.assertNotIn("hyst_v", b)


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class PlpSpecTest(unittest.TestCase):
    def test_values_from_autotest_tool(self):
        sp = DR.plp_spec(3.3)
        self.assertFalse(sp["fallback"])
        fb = DR.PLP_SPEC_FALLBACK
        for k in ("det", "reg", "rel", "mp_uvlo_r", "mp_uvlo_f", "pmic_uvlo_f", "rst_rise", "rst_fall"):
            for a, b in zip(sp[k], fb[k]):
                self.assertAlmostEqual(a, b, delta=1e-3, msg=k)                # 備用值要跟 Autotest_tool 算的一樣
        self.assertEqual((sp["tpor_ms"], sp["dvdt_ms"]), (fb["tpor_ms"], fb["dvdt_ms"]))
        for a, b in zip(sp["hyst"], (0.052, 0.231, 0.410)):                  # release − DET（不重疊 → BUSPG 不抖）
            self.assertAlmostEqual(a, b, delta=1e-3)
        ty, wo = sp["hold"](1.5)
        self.assertAlmostEqual(ty, fb["hold_ref"][1], delta=0.2)
        self.assertAlmostEqual(wo, fb["hold_ref"][2], delta=0.2)
        self.assertIsNone(sp["hold"](0))
        self.assertIsNone(sp["hold"](0.1))                                     # 負載 < 0.3 W（N6705 讀到零點）→ 不算
        self.assertEqual(sp["qpor"], "01")
        # 0.119（12-11「Reset 量測 eq1 是跟著 vbus」）：RT5147 AVIN 接 VBUS → PJ2 也看 VBUS；SYSMON 範圍寬 → 不比延遲
        self.assertEqual((sp["dut"], sp["names"]["ic"], sp["rst_node"], sp["rst_delay_ms"]), ("PJ2", "MP5519", "VBUS", None))

    def test_eq1_values(self):
        """0.117（12-10「spec U2 對比 EQ1」「Brown out 也要針對 SGM PLP spec 做調整」）：EQ1 = SGM41664＋R3150"""
        sp = DR.plp_spec(12)
        self.assertFalse(sp["fallback"])
        fb = DR.PLP_SPEC_FALLBACK_EQ1
        for k in ("det", "reg", "rel", "floor", "rst_rise", "rst_fall"):
            for a, b in zip(sp[k], fb[k]):
                self.assertAlmostEqual(a, b, delta=1e-3, msg=k)                # 備用值要跟 Autotest_tool 算的一樣
        self.assertEqual((sp["tdly_ms"], sp["tss_ms"]), (fb["tdly_ms"], round(fb["tss_ms"], 3)))
        self.assertEqual((sp["tpor_ms"], sp["dvdt_ms"]), (26.65, 13.18))        # t_DLY 25 ＋ t_SS 10 %；t_SS × 0.8
        self.assertEqual(sp["uvlo_r"], (None, 8.4, 9.0))                       # SGM41664 VPORR（OVP floating）
        self.assertEqual(DR.uvlo_span(sp), (8.4, 9.0))
        self.assertEqual((sp["dut"], sp["ff"], sp["names"]["ic"], sp["rst_node"], sp["rst_delay_ms"]),
                         ("EQ1", "U.2", "SGM41664", "VBUS", 22.0))
        self.assertEqual(sp["qpor"], "0")                                      # SYS[5] 預設 0
        ty, wo = sp["hold"](28.06)
        self.assertAlmostEqual(ty, fb["hold_ref"][1], delta=0.3)
        self.assertAlmostEqual(wo, fb["hold_ref"][2], delta=0.3)
        self.assertIsNone(DR.plp_spec(dut="XX"))

    def test_in_spec(self):
        det = DR.plp_spec(3.3)["det"]
        self.assertEqual(DR.in_spec(2.8, det), "in")
        self.assertEqual(DR.in_spec((2.90, 2.92), det), "in")                  # 區間碰到 spec 就算 in
        self.assertEqual(DR.in_spec((2.95, 2.97), det), "high")
        self.assertEqual(DR.in_spec(2.6, det), "low")
        self.assertIsNone(DR.in_spec(None, det))


def _js(seq, tid, case, label, **kw):
    js = {"seq": seq, "arb": {"channels": [{"test_id": tid, "case": case, "case_label": label, "vin": "3.3",
                                            "step": "0.1", "cyc": "10"}]}}
    js.update(kw)
    return js


FALL1 = "Falling 3.3 → 2.3 V（10 階）"
RISE2 = "Rising 0 → 3.3 V（33 階）"
HALF3 = "半掉電 3.3 → 2.6 → 3.3 V（20 mV／階、底部停 1 s）"


def _reset_caps():
    f = {"BUSPG": {"was_high": True, "fall_v": 2.8, "fall_ms": 100.0}, "RSTn": {"was_high": True, "fall_v": 2.3, "fall_ms": 290.0}}
    r = {"BUSPG": {"was_high": False, "rise_v": 3.1, "rise_ms": 600.0}, "RSTn": {"was_high": False, "rise_v": 2.8, "rise_ms": 560.0}}
    h1 = {"BUSPG": {"was_high": True, "fall_v": 2.8, "fall_ms": -200.0, "rise_v": 3.06, "rise_ms": 1700.0, "hyst_v": 0.26}}
    h2 = {"BUSPG": {"was_high": True, "fall_v": 2.95, "fall_ms": -200.0, "rise_v": 3.06, "rise_ms": 1700.0, "hyst_v": 0.11}}
    return [_js(1, 5, 1, FALL1, trips=f), _js(2, 5, 1, FALL1, trips=f), _js(3, 5, 2, RISE2, trips=r),
            _js(4, 5, 3, HALF3, trips=h1), _js(5, 5, 3, HALF3, trips=h2)]


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class ResetTableTest(unittest.TestCase):
    def test_rows(self):
        tb, kp = RP.reset_trip_table(_reset_caps())
        title, head, rows, _opt = tb
        self.assertIn("Reset 觸發 實測／spec 對比", title)
        self.assertEqual(head, RP.RESET_HEAD)
        got = {(r[0], r[1].split(" ")[1]): r for r in rows}
        r = got[("BUSPG 拉 low", "1")]
        self.assertIn("MP5519 VBUS_DET 2.737／2.822／2.910 V", r[2])
        self.assertEqual(r[3], "2.800、2.800 V")
        self.assertEqual(r[4], "2.800–2.900 V（步階 100 mV）")                # 拉 low：門檻在 [v, v + 步階)
        self.assertEqual(r[5], "✓ 在 spec 內（2/2）")
        self.assertIn("N6705 直接供給 M.2", r[6])
        r = got[("RSTn 拉 low", "1")]                                          # BUSPG 先拉低（PLP 接手）→ 只看 ≤ UVLO max
        self.assertTrue(r[2].startswith("≤ 2.600 V"))
        self.assertEqual(r[5], "✓ ≤ UVLO max（PLP 放完才 reset）（2/2）")
        self.assertIn("退回用 VIN", r[6])                                       # 0.119：沒有 VBUS 的舊資料才用 VIN
        self.assertEqual(got[("BUSPG 拉 high", "2")][4], "3.000–3.100 V（步階 100 mV）")
        self.assertEqual(got[("BUSPG 拉 high", "2")][5], "✓ 在 spec 內（1/1）")
        r = got[("RSTn 拉 high", "2")]
        self.assertIn("RT5147 SYSMON（Reset L→H） 2.725／2.725／3.100 V", r[2])
        self.assertEqual(r[5], "✓ 在 spec 內（1/1）")
        r = got[("BUSPG 拉 low", "3")]
        self.assertEqual(r[4], "2.800–2.970 V（步階 20 mV）")
        self.assertEqual(r[5], "⚠ 高於 spec 1/2、✓ 在 spec 內 1/2")
        self.assertEqual(got[("BUSPG 遲滯", "3")][5], "✓ 在 spec 內（2/2）")
        self.assertNotIn(("RSTn 拉 low", "3"), got)                              # 半掉電這兩輪 RSTn 沒動 → 不列
        self.assertEqual(kp, ("", "Reset 觸發 spec 對比", "6 項在 spec 內、1 項有超出（見 Reset 觸發 實測／spec 對比表）"))

    def test_none_without_trips(self):
        self.assertIsNone(RP.reset_trip_table([_js(1, 5, 1, FALL1)]))

    def test_eq1_rstn_on_vbus(self):
        """0.117（12-10「這樣 U2 reset 電壓要改？」）：U.2 EQ1 的 R3150 看 VBUS → RSTn 用轉態那一刻的 VBUS 比 −VDET／+VDET；
        拉 high 另列 VBUS 過 +VDET typ 到 RSTn ↑ 的時間（C_D 2.2 nF → 22 ms）；BUSPG 比 SGM41664 VBUS_DET"""
        f = {"BUSPG": {"was_high": True, "fall_v": 8.5, "fall_ms": 100.0},
             "RSTn": {"was_high": True, "fall_v": 5.0, "fall_ms": 290.0, "fall_vbus": 6.02}}
        r = {"BUSPG": {"was_high": False, "rise_v": 9.5, "rise_ms": 600.0},
             "RSTn": {"was_high": False, "rise_v": 9.0, "rise_ms": 560.0, "rise_vbus": 8.95, "rise_delay_ms": 21.4}}
        caps = [_js(1, 5, 1, "Falling 12 → 4 V（16 階）", trips=f), _js(2, 5, 2, "Rising 0 → 9 V（18 階）", trips=r)]
        for js in caps:
            js["arb"]["channels"][0].update(vin="12", step="0.5")
        tb, kp = RP.reset_trip_table(caps)
        title, head, rows, _o = tb
        self.assertIn("SGM41664 BUSPG、R3150 Reset IC", title)
        self.assertEqual(head, RP.RESET_HEAD_EQ1)
        got = {(x[0], x[1].split(" ")[1]): x for x in rows}
        x = got[("BUSPG 拉 low", "1")]
        self.assertIn("SGM41664 VBUS_DET 8.108／8.470／8.829 V", x[2])
        self.assertEqual(x[4], "8.500–9.000 V（步階 500 mV）")
        self.assertEqual(x[5], "✓ 在 spec 內（1/1）")
        self.assertIn("N6705 直接供給 U.2", x[6])
        x = got[("RSTn 拉 low（VBUS）", "1")]
        self.assertIn("R3150 −VDET（VBUS ↓） 5.910／6.000／6.090 V", x[2])
        self.assertEqual(x[3], "6.020 V（VBUS）；當時 VIN 5.000 V")                 # 0.119：當時 VIN 一起記
        self.assertEqual(x[5], "✓ 在 spec 內（1/1）")
        self.assertIn("VIN 不是門檻", x[6])
        self.assertNotIn(("RSTn 拉 low", "1"), got)                                 # U.2 不用 VIN 比 RSTn
        x = got[("RSTn 拉 high（VBUS）", "2")]
        self.assertIn("release delay 設計 22 ms", x[2])
        self.assertEqual(x[5], "✓ VBUS 已過 +VDET min（release delay 後才拉高）（1/1）；"
                               "release delay：VBUS 過 7.2 V → RSTn ↑ 21.4 ms（設計 22 ms，14.3–30.8 ms 內 ✓）")   # 0.119：範圍
        self.assertEqual(kp[2], "4 項在 spec 內")

    def test_pj2_rstn_on_vbus(self):
        """0.119（12-11「Reset 量測 eq1 是跟著 vbus」）：PJ2 RT5147 AVIN 接 VBUS → RSTn 也用轉態那一刻的 VBUS 比；
        PLP 先接手時 VIN 還在 2.70 V（0.116 用 VIN 比會標「⚠ VIN 還在 UVLO 以上就 reset」），VBUS 2.51 V 才是 AVIN UVLO；
        拉 high 比 SYSMON min、不比延遲；同一份報告裡沒有 VBUS 的舊資料 case 退回用 VIN"""
        f = {"BUSPG": {"was_high": True, "fall_v": 2.8, "fall_ms": 100.0},
             "RSTn": {"was_high": True, "fall_v": 2.7, "fall_ms": 260.0, "fall_vbus": 2.51}}
        r = {"BUSPG": {"was_high": False, "rise_v": 3.1, "rise_ms": 600.0},
             "RSTn": {"was_high": False, "rise_v": 2.9, "rise_ms": 560.0, "rise_vbus": 2.88}}
        old = {"BUSPG": {"was_high": True, "fall_v": 2.8, "fall_ms": -200.0},
               "RSTn": {"was_high": True, "fall_v": 2.56, "fall_ms": 20.0}}            # 0.116 資料：沒有 VBUS
        caps = [_js(1, 5, 1, FALL1, trips=f), _js(2, 5, 2, RISE2, trips=r), _js(3, 5, 3, HALF3, trips=old)]
        tb, kp = RP.reset_trip_table(caps)
        title, head, rows, _o = tb
        self.assertIn("MP5519 BUSPG、RT5147 nRESET", title)
        self.assertEqual(head, RP.RESET_HEAD_VBUS)
        got = {(x[0], x[1].split(" ")[1]): x for x in rows}
        x = got[("RSTn 拉 low（VBUS）", "1")]
        self.assertIn("RT5147 AVIN UVLO ↓ 2.400／2.500／2.600 V", x[2])
        self.assertEqual(x[3], "2.510 V（VBUS）；當時 VIN 2.700 V")
        self.assertEqual(x[4], "—（VBUS 連續變化，量轉態那一刻）")
        self.assertEqual(x[5], "✓ 在 spec 內（1/1）")
        self.assertIn("RT5147（AVIN 接 VBUS）看的是 VBUS", x[6])
        self.assertIn("VIN 不是門檻", x[6])
        self.assertNotIn(("RSTn 拉 low", "1"), got)                                 # 有 VBUS → 不另列 VIN
        self.assertFalse(any("UVLO 以上就 reset" in y[5] for y in rows))
        x = got[("RSTn 拉 high（VBUS）", "2")]
        self.assertIn("RT5147 SYSMON（Reset L→H） 2.725／2.725／3.100 V", x[2])
        self.assertNotIn("release delay", x[2])
        self.assertEqual(x[3], "2.880 V（VBUS）；當時 VIN 2.900 V")
        self.assertEqual(x[5], "✓ VBUS 已過 SYSMON min（上電完 nRESET delay 後才拉高）（1/1）")
        self.assertIn("CORE POK", x[6])
        x = got[("RSTn 拉 low", "3")]                                               # 舊資料 → 退回 VIN（PLP 先接手）
        self.assertEqual(x[5], "✓ ≤ UVLO max（PLP 放完才 reset）（1/1）")
        self.assertIn("退回用 VIN", x[6])
        self.assertNotIn(("RSTn 拉 low（VBUS）", "3"), got)
        self.assertEqual(kp[2], "6 項在 spec 內")

    def test_vbus_helpers(self):
        from scope_wave_saver import wavecheck as WC
        t = np.linspace(0, 0.05, 50001)
        vb = np.clip((t - 0.01) * 1000.0, 0, 9.0)                               # 10 ms 起 1 V/ms 上升到 9 V
        self.assertAlmostEqual(WC.level_at(t, vb, 0.0172), 7.2, places=2)
        tc = WC.last_cross_up(t, vb, 7.2, 0.0394)
        self.assertAlmostEqual(tc * 1e3, 17.2, delta=0.05)
        self.assertIsNone(WC.last_cross_up(t, vb, 7.2, 0.012))                   # 那之前還沒穿過
        self.assertIsNone(WC.level_at(t[:2], vb[:2], 0.0))


def _rail_caps():
    on = {"on": {"tpor_ms": 3.5, "dvdt_ms": 1.15, "vin_settled": True, "uvlo_cross_ms": 0.06},
          "pg_rise": {"vbus": 3.05, "settled": False}}
    off = {"pre": {"vin": 3.3, "ibus": 0.45, "p_w": 1.485},
           "pg_fall": {"vbus": 2.82, "vbus_min": 2.75, "reg": 2.91, "plp_ms": 180.0, "plp_end": "down"}}
    return [_js(1, 4, 1, "Power On（t1 1 ms Ramp up）", plp=on), _js(2, 4, 2, "Power Off（t1 1 ms Ramp down）", plp=off)]


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class Mp5519TableTest(unittest.TestCase):
    def test_rail_sequence_rows(self):
        tables, kp = RP.mp5519_tables(_rail_caps())
        self.assertEqual(len(tables), 1)                                       # 不是 Test ID 12 → 沒有 brownout 各 case 表
        title, head, rows, _o = tables[0]
        self.assertIn("MP5519 實測／spec 對比", title)
        self.assertEqual(head, RP.SPEC_HEAD)
        by = {r[0]: r for r in rows}
        self.assertEqual([r[0] for r in rows], ["VBUS_DET（BUSPG 拉 low 時 VBUS）", "PLP 接手瞬間 VBUS 最低",
                                                "VBUS_REG（PLP 接手後穩壓）", "PLP 撐住（BUSPG ↓ → PLP 放完）",
                                                "BUSPG release（BUSPG 拉 high 時 VBUS）", "e-fuse 開啟延遲 t_TPOR",
                                                "VBUS soft-start t_DVDT"])
        self.assertEqual(by["VBUS_DET（BUSPG 拉 low 時 VBUS）"][2], "2.820 V")
        self.assertEqual(by["VBUS_DET（BUSPG 拉 low 時 VBUS）"][3], "✓ 在 spec 內（1/1）")
        self.assertEqual(by["PLP 接手瞬間 VBUS 最低"][3], "✓ 高於 UVLO max（1/1）")
        self.assertEqual(by["VBUS_REG（PLP 接手後穩壓）"][1], "2.819／2.908／2.999 V")
        r = by["PLP 撐住（BUSPG ↓ → PLP 放完）"]
        self.assertIn("設計 typ 160／worst 115 ms（負載 1.49 W）", r[1])
        self.assertEqual(r[2], "180 ms")
        self.assertEqual(r[3], "✓ 不短於設計 worst（1/1）")
        self.assertEqual(by["e-fuse 開啟延遲 t_TPOR"][2], "3.50 ms")
        self.assertEqual(by["e-fuse 開啟延遲 t_TPOR"][3], "Δ +3 %（DS 只給 typ）")
        self.assertEqual(by["VBUS soft-start t_DVDT"][3], "Δ −4 %（DS 只給 typ）")
        self.assertEqual(kp, [("", "MP5519 spec 對比", "5 項在 spec 內、2 項 DS 只給 typ（列偏差）（見 MP5519 實測／spec 對比表）")])

    def test_out_of_spec_and_settled_release(self):
        caps = _rail_caps()
        caps[1]["plp"]["pg_fall"].update(vbus=2.97, vbus_min=2.5, plp_ms=90.0)   # FBD 問題：DET 以上就拉低；接手掉進 UVLO
        caps[0]["plp"]["pg_rise"]["settled"] = True
        by = {r[0]: r for r in RP.mp5519_tables(caps)[0][0][2]}
        self.assertEqual(by["VBUS_DET（BUSPG 拉 low 時 VBUS）"][3], "⚠ 高於 spec（1/1）")
        self.assertEqual(by["PLP 接手瞬間 VBUS 最低"][3], "⚠ 落在 UVLO 範圍（看個體）（1/1）")
        self.assertEqual(by["PLP 撐住（BUSPG ↓ → PLP 放完）"][3], "⚠ 比設計 worst 短（1/1）")
        self.assertIn("不比", by["BUSPG release（BUSPG 拉 high 時 VBUS）"][3])

    def test_eq1_or_no_data(self):
        caps = _rail_caps()
        for js in caps:
            js["arb"]["channels"][0]["vin"] = "12"
        tables, kp = RP.mp5519_tables(caps)                                     # 0.117：U.2 → EQ1 SGM41664 表
        self.assertTrue(tables[0][0].startswith("SGM41664 實測／spec 對比（EQ1 U.2"), tables[0][0])
        names = [r[0] for r in tables[0][2]]
        self.assertIn("BLKFET 開啟延遲 t_DLY", names)
        self.assertEqual(kp[0][1], "SGM41664 spec 對比")
        self.assertEqual(RP.mp5519_tables([_js(1, 4, 1, "Power On")]), ([], []))


def _bo(seq, case, label, fell, reset, end="down", pms=175.0):
    b = {"dip": True, "buspg": {"was_high": True, "fell": fell}, "reset": reset}
    p = {"pre": {"vin": 3.3, "ibus": 0.4545, "p_w": 1.5}}
    if fell:
        p["pg_fall"] = {"vbus": 2.82, "vbus_min": 2.7, "reg": 2.9, "plp_ms": pms, "plp_end": end}
    return _js(seq, 12, case, label, brownout=b, plp=p)


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class BrownoutCaseTableTest(unittest.TestCase):
    def test_qpor_01(self):
        caps = [_bo(1, 5, "Shallow dip 3.0V 100ms", False, False), _bo(2, 7, "Dip 2.5V 3ms", True, True),
                _bo(3, 7, "Dip 2.5V 3ms", True, True), _bo(4, 9, "Dip 2.5V 300ms", True, True)]
        tables, kp = RP.mp5519_tables(caps)
        bo = tables[-1]
        self.assertIn("Brownout 各 case", bo[0])
        rows = {r[0]: r for r in bo[2]}
        r = rows["Case 5 Shallow dip 3.0V 100ms"]
        self.assertEqual(r[1], "3.00 V × 100 ms")
        self.assertIn("PLP 不接手", r[2])
        self.assertEqual(r[4], "✓ 沒接手；✓ 沒 reset")
        r = rows["Case 7 Dip 2.5V 3ms"]
        self.assertIn("QPOR 00 直接接回不 reset", r[2])
        self.assertEqual(r[3], "BUSPG ↓、PLP 放完 175 ms、DUT reset ×2")
        self.assertEqual(r[4], "✓ 接手；符合 QPOR 01（rebuck 沒開） ×2")
        r = rows["Case 9 Dip 2.5V 300ms"]
        self.assertIn("≥ 設計撐住 typ 158 ms", r[2])
        self.assertEqual(r[4], "✓ 接手；✓ reset")
        self.assertIn(("", "Brownout QPOR 判讀", "VIN 在撐住時間內回來的 dip：reset 2 次 → 符合 QPOR 01（rebuck 沒開，出廠預設）"), kp)

    def test_eq1_sys5_wording(self):
        """0.117（12-10「Brown out 也要針對 SGM PLP spec 做調整」）：U.2 用 SGM41664 VBUS_DET、EQ1 撐住時間、SYS[5] 判讀"""
        def bo(seq, case, label, fell, reset, end="down", pms=40.0):
            js = _bo(seq, case, label, fell, reset, end=end, pms=pms)
            js["arb"]["channels"][0]["vin"] = "12"
            js["plp"]["pre"] = {"vin": 12.0, "ibus": 2.34, "p_w": 28.06}
            if fell:
                js["plp"]["pg_fall"].update(vbus=8.4, vbus_min=8.2, reg=9.3)
            return js
        caps = [bo(1, 5, "Shallow dip 10.8V 100ms", False, False), bo(2, 7, "Dip 7.5V 3ms", True, True),
                bo(3, 8, "Dip 7.5V 10ms", True, False, end="up", pms=9.0), bo(4, 9, "Dip 7.5V 300ms", True, True)]
        tables, kp = RP.mp5519_tables(caps)
        bo_t = tables[-1]
        self.assertEqual(bo_t[0], "Brownout 各 case：SGM41664 spec 預期 vs 實測（SYS[5]=0 = 預設續 Buck、1 = VIN 回來接回）")
        rows = {r[0]: r for r in bo_t[2]}
        self.assertEqual(rows["Case 5 Shallow dip 10.8V 100ms"][1], "10.80 V × 100 ms")
        self.assertIn("VBUS_DET max 8.829 V → PLP 不接手", rows["Case 5 Shallow dip 10.8V 100ms"][2])
        r = rows["Case 7 Dip 7.5V 3ms"]
        self.assertIn("SYS[5]=1 直接接回不 reset、0（預設）繼續 Buck 到 VSTR 放完才 POR → reset", r[2])
        self.assertEqual(r[4], "✓ 接手；符合 SYS[5]=0（續 Buck 到放完）")
        self.assertEqual(rows["Case 8 Dip 7.5V 10ms"][1], "7.50 V × 10 ms")
        self.assertEqual(rows["Case 8 Dip 7.5V 10ms"][4], "✓ 接手；符合 SYS[5]=1（VIN 回來就接回）")
        self.assertIn("≥ 設計撐住 typ 26 ms", rows["Case 9 Dip 7.5V 300ms"][2])   # 0.173：VSTR 31.55 V（FBS 27k）→ 3 A 約 18–26 ms
        self.assertIn(("", "Brownout SYS[5] 判讀", "VIN 在撐住時間內回來的 dip：reset 1 次、沒 reset 1 次（SYS[5] 行為不一致，看各 case）"), kp)

    def test_qpor_00_rebuck(self):
        caps = [_bo(1, 7, "Dip 2.5V 3ms", True, False, end="up", pms=4.0), _bo(2, 1, "Short intermediate potential", True, False,
                                                                               end="up", pms=4.0)]
        tables, kp = RP.mp5519_tables(caps)
        rows = {r[0]: r for r in tables[-1][2]}
        self.assertEqual(rows["Case 7 Dip 2.5V 3ms"][3], "BUSPG ↓、VIN 接回 4 ms、沒 reset")
        self.assertEqual(rows["Case 7 Dip 2.5V 3ms"][4], "✓ 接手；符合 QPOR 00（rebuck 有開）")
        self.assertEqual(rows["Case 1 Short intermediate potential"][1], "1.65 V × 3 ms")
        self.assertIn(("", "Brownout QPOR 判讀", "VIN 在撐住時間內回來的 dip：沒 reset 2 次 → 符合 QPOR 00（rebuck 有開）"), kp)


class _Ln:
    def __init__(self, model, sim=True, fail=False):
        self.model = model
        self.dev = type("D", (), {"sim": sim})()
        self.sent = []
        self.fail = fail

    def w(self, c):
        if self.fail:
            raise OSError("VISA timeout")
        self.sent.append(c)

    def q(self, c):
        return "EDGE,SR,EX10,HT,OFF" if c == "TRIG_SELECT?" else "0"


def _cap(tpl, p=None, slave=None):
    from scope_wave_saver import capture as C
    cap = C.Capture.__new__(C.Capture)
    cap.links = {"master": _Ln("8208HD"), "slave": slave or _Ln("6104B")}
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p or {"vin": "3.3"}, "ch": 1}]},
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "VSTR")], "8208HD": [(8, "RSTn")]},
               "units": {}}
    cap._arb_on = lambda: True
    cap.logs = []
    cap.log = cap.logs.append
    return cap


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class CaptureHookTest(unittest.TestCase):
    def test_power_off_log(self):
        t, vin, vbus, pg, vs = _power_off()
        w = {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("6104B", 3): (t, pg), ("6104B", 4): (t, vs)}
        cap = _cap("SV4")
        smp = type("S", (), {"samples": [(0.1, 3.3, 0.45), (0.3, 3.31, 0.45), (0.5, 3.3, 0.45)], "errors": [],
                              "stop": lambda self: None})()
        cap._vl = {"seq": 2, "ch": 1, "smp": smp}                                # 0.171：負載 = N6705 VIN 讀回 × VIN
        r = cap._plp_events(2, w, True)
        self.assertEqual(r["pg_fall"]["plp_end"], "down")
        txt = "\n".join(cap.logs)
        self.assertIn("第 2 次 MP5519：BUSPG ↓ 時 VBUS 2.8", txt)
        self.assertIn("VBUS_DET 2.737–2.910 V ✓", txt)
        self.assertIn("接手最低 2.75", txt)
        self.assertIn("VBUS_REG 2.819–2.999 V ✓", txt)
        self.assertIn("ms 後PLP 放完（負載 1.49 W 設計撐住 typ 160", txt)
        c12 = _cap("SV4", {"vin": "12"})                                         # 0.117：U.2 → EQ1 SGM41664 照樣分析
        self.assertIsNotNone(c12._plp_events(2, w, True))
        self.assertIn("第 2 次 SGM41664：", "\n".join(c12.logs))
        self.assertIsNone(cap._plp_events(2, w, False))                         # 輔沒觸發 → 不做

    def test_power_on_log(self):
        t, vin, vbus, pg, ib = _power_on()
        w = {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("6104B", 3): (t, pg), ("6104B", 4): (t, ib)}
        cap = _cap("SV4")
        cap._plp_events(1, w, True)
        txt = "\n".join(cap.logs)
        self.assertIn("VIN 過 2.5 V → VBUS 10 % 3.40 ms（t_TPOR typ 3.4 ms）", txt)
        self.assertIn("VBUS 10→90 % 1.20 ms（t_DVDT typ 1.2 ms）", txt)
        self.assertIn("BUSPG ↑ 時 VBUS 3.05", txt)


class ScheduleSlaveSyncTest(unittest.TestCase):
    def test_next_test_id_restores_ex10(self):
        """排程 Test ID 12 → Test ID 4（Rail Sequence）：12 跑完改回 EX10 失敗 → 4 開跑第一次擷取前一定改回"""
        ss = _Ln("6104B", sim=False)
        c12 = _cap("SV12", slave=ss)
        c12._apply_slave_trig(ss)
        self.assertEqual(ss.own_trig, (1, 3.135))
        ss.fail = True
        c12._restore_slave_sync()                                               # 改回失敗（例 VISA timeout）
        self.assertEqual(ss.own_trig, (1, 3.135))
        self.assertTrue(any("下一個 Test ID 擷取前會再改一次" in x for x in c12.logs))
        ss.fail = False
        ss.sent.clear()
        c4 = _cap("SV4", slave=ss)                                              # 排程開新的 Capture，連線沿用
        c4._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ss.sent)
        self.assertIsNone(ss.own_trig)
        ss.sent.clear()
        c4._apply_slave_trig(ss)                                                # 改回過了 → 不再重送
        self.assertEqual(ss.sent, [])


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class ReportHtmlTest(unittest.TestCase):
    def _run(self, tid, name, caps):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-10 20:00:00", "test_id": tid, "arb": {"name": name}}, f, ensure_ascii=False)
        with open(os.path.join(d, "summary.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["序號", "觸發方式", "NVMe 判定"])
            for js in caps:
                w.writerow([js["seq"], "主觸發", "OK"])
        with open(os.path.join(d, "TestID_結果.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["序號", "Test ID", "Case", "條件", "Point", "觸發", "PC recognition", "Notes", "資料夾"])
            for js in caps:
                ch = js["arb"]["channels"][0]
                w.writerow([js["seq"], tid, ch["case"], ch["case_label"], "", "主觸發", "PASS", "", ""])
        for js in caps:
            sub = os.path.join(d, f"{js['seq']:04d}_x")
            os.makedirs(sub)
            with open(os.path.join(sub, f"{js['seq']:04d}_info.json"), "w", encoding="utf-8") as f:
                json.dump(js, f, ensure_ascii=False)
        return open(RP.build(d), encoding="utf-8").read()

    def test_tid5_html(self):
        html = self._run(5, "Test ID 5 · Reset IC", _reset_caps())
        self.assertIn("Reset 觸發 實測／spec 對比", html)
        self.assertIn("⚠ 高於 spec 1/2、✓ 在 spec 內 1/2", html)
        self.assertIn("spec 對比（超出 designspec 的 case 判 WARN，不判 FAIL）：Reset 觸發 spec 對比 6 項在 spec 內、1 項有超出", html)   # 一頁式總結判定依據

    def test_tid4_html(self):
        html = self._run(4, "Test ID 4 · Power sequence", _rail_caps())
        self.assertIn("MP5519 實測／spec 對比", html)
        self.assertIn("e-fuse 開啟延遲 t_TPOR", html)
        self.assertNotIn("Reset 觸發 實測／spec 對比", html)


if __name__ == "__main__":
    unittest.main()
