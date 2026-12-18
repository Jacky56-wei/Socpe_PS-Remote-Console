# -*- coding: utf-8 -*-
"""0.171（2026-12-18 使用者：「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」
「然後評估VSTR 在各項目能比對哪些參考資訊」「12根訊號 IBUS 改為VSTR or pwrdis」）

· VSTR 設計值：U.2 EQ1 31.55 V（0.173 起 FBS 680k／27k，30.52–32.62；0.171–0.172 曾用 30.1k／28.43 V）、M.2 PJ2 31.2 V；
  U.2 hold-up 3 A 約 18–26 ms
· PLP 設計 hold-up 的負載：IBUS 拿掉 → N6705 VIN 通道讀回（vinload）；讀不到寫原因、不亂算
· Test ID 12 Brown-out：VSTR 放電最低值、VSTR 回復時間；PLP 對比表加 VSTR 列、儲能電容估算
· 輔 C4 刻度：VSTR 看得到 26–33 V（autorange.c4_view）；合併圖 VSTR 放下面小圖；波形完整檢查不判 VSTR

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_vstr_c4.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import autorange as AR  # noqa: E402
from scope_wave_saver import designref as DR  # noqa: E402
from scope_wave_saver import vinload as VL  # noqa: E402
from scope_wave_saver import wavecheck as WC  # noqa: E402

C_UF, ETA = 1800.0, 0.88
V_U2, STRPG_U2 = 31.55, 27.49           # U.2 EQ1 VSTR typ、STRPG ↑（0.173：FBS 680k／27k）


def _vstr_dis(v0, p_w, t_s, c_uf=C_UF):
    """½·C·(V0² − V²)·η = P·t → V（t 秒）"""
    x = v0 * v0 - 2.0 * p_w * np.clip(t_s, 0, None) / (ETA * c_uf * 1e-6)
    return np.sqrt(np.clip(x, 0, None))


def _brownout_u2(dip_s=0.010, p_w=28.0, i_chg=0.5, n=40000):
    """U.2：VIN 12 → 7.5 V 停 dip_s → 回 12 V；PLP 接手（BUSPG ↓）→ VBUS 穩壓 9.35 V、VSTR 放電；VIN 回來 → Boost 定電流回充"""
    t = np.linspace(-0.05, 0.35, n)
    vin = np.where((t >= 0) & (t < dip_s), 7.5, 12.0)
    pg = np.where((t >= 0.05e-3) & (t < dip_s + 1e-3), 0.0, 3.3)
    vbus = np.where((t >= 0.05e-3) & (t < dip_s), 9.35, np.where((t >= 0) & (t < 0.05e-3), 9.0, 12.0))
    v_lo = float(_vstr_dis(V_U2, p_w, dip_s))
    rec = v_lo + (t - dip_s) * 1e3 * (i_chg / (C_UF * 1e-6)) * 1e-3
    vstr = np.where(t < 0, V_U2, np.where(t < dip_s, _vstr_dis(V_U2, p_w, t), np.minimum(V_U2, rec)))
    return t, vin, vbus, pg, vstr, v_lo


def _poweroff_u2(p_w=28.0, n=40000):
    """U.2 斷電：VIN 12 → 0 V；BUSPG ↓ → VBUS 穩壓 9.35 V 直到 VSTR 放到 9.6 V（Buck 撐不住）→ VBUS 垮掉"""
    t = np.linspace(-0.01, 0.06, n)
    vin = np.where(t < 0, 12.0, 0.0)
    vstr = np.where(t < 0, V_U2, _vstr_dis(V_U2, p_w, t))
    t_end = ETA * C_UF * 1e-6 * (V_U2 ** 2 - 9.6 ** 2) / (2 * p_w)
    vbus = np.where(t < 0, 12.0, np.where(t < t_end, 9.35, np.clip(9.35 - (t - t_end) * 2e3, 0, None)))
    pg = np.where(t < 0.05e-3, 3.3, 0.0)
    return t, vin, vbus, pg, vstr, t_end


class DesignTest(unittest.TestCase):
    def test_vstr_design(self):
        """0.173：U.2 FBS 680k／27k（12-18 使用者更正「U2 是上27K」；EQ1 線路圖 R247 27K）→ 31.55 V（30.52–32.62）；M.2 31.2 V"""
        lo, ty, hi = DR.vstr_design("EQ1")
        self.assertAlmostEqual(ty, 31.55, places=2)
        self.assertAlmostEqual(lo, 30.52, places=2)
        self.assertAlmostEqual(hi, 32.62, places=2)
        self.assertAlmostEqual(DR.vstr_design("PJ2")[1], 31.2, places=2)
        self.assertEqual(DR.vstr_design("X"), (None, None, None))
        ref = DR.dc_ref(12)
        self.assertAlmostEqual(ref["volt"]["VSTR"][0], 31.55, places=2)       # dc_ref 是 (typ, min, max)
        self.assertIn("680k／27k", ref["src"])
        self.assertNotIn("30.1k", ref["src"])

    def test_eq1_holdup_text_and_value(self):
        """0.173：U.2 FBS 改回 27k → VSTR 31.55 V、3 A 約 18–26 ms（1800 µF）；0.171–0.172 的 30.1k（28.43 V、14–20 ms）不再出現"""
        sp = DR.plp_spec(12)
        typ, worst = sp["hold"](3.0 * 9.3533)
        self.assertAlmostEqual(typ, 25.6, delta=0.15)
        self.assertAlmostEqual(worst, 18.1, delta=0.15)
        self.assertIn("31.55 V", sp["src"]["hold"])
        self.assertIn("18–26 ms", sp["src"]["hold"])
        self.assertNotIn("28.43", sp["src"]["hold"] + sp["src"]["vstr"])
        self.assertEqual(DR.PLP_SPEC_FALLBACK_EQ1["hold_ref"], (28.06, 25.6, 18.1))
        self.assertAlmostEqual(sp["vstr"][1], 31.55, places=2)
        self.assertEqual(sp["strpg"], (26.185185, 27.494444))
        self.assertEqual(sp["c_uf"], 1800.0)
        from scope_wave_saver import arbtpl as T
        u2_case8 = next(x for x in T.ID12_EXTRA if x[0] == 8)[4]["U2"]
        self.assertIn("18–26 ms", u2_case8)
        self.assertNotIn("14–20", u2_case8)

    def test_eq1_fallback_matches_tool(self):
        """備用值（讀不到 Autotest_tool 時用）跟 Autotest_tool 算的一樣（27k）"""
        fb = DR.PLP_SPEC_FALLBACK_EQ1
        sp = DR.plp_spec(12)
        for k in ("vstr", "vstr_vref", "strpg"):
            for a, b in zip(fb[k], sp[k]):
                self.assertAlmostEqual(a, b, places=4, msg=k)
        self.assertAlmostEqual(fb["t_chg_ms"], sp["t_chg_ms"], delta=0.05)

    def test_estimators(self):
        self.assertAlmostEqual(DR.c_est_uf(28.06, 20.34, 28.43, 9.3533), 1800, delta=5)
        self.assertIsNone(DR.c_est_uf(0.1, 20, 28.4, 9.35))                    # 負載 < 0.3 W
        self.assertIsNone(DR.c_est_uf(28, 20, 9.0, 9.35))                      # 沒放電
        self.assertAlmostEqual(DR.vstr_after(28.43, 28.0, 10.0, 1800), float(_vstr_dis(28.43, 28.0, 0.01)), places=6)
        self.assertEqual(DR.vstr_after(28.43, 28.0, 1000.0, 1800), 0.0)        # 能量不夠 → 0
        self.assertAlmostEqual(DR.recharge_ms(1800, 20.0, 28.43, 0.5), 30.348, places=2)
        self.assertEqual(DR.recharge_ms(1800, 29.0, 28.43, 0.5), 0.0)


class Pj2CapacityTest(unittest.TestCase):
    """0.173（12-18 使用者上傳 PJ2-GW3T84P_V4A_0605_Final.pdf）：p.1 HV_STORAGE EC1–EC10 ×10 顆，
    56 µF（4TB、960GB）／47 µF（2TB、480GB、240GB）→ C_STR 依容量 560／470 µF"""

    def test_capacity_parse(self):
        self.assertEqual(DR.cap_gb("960GB"), 960.0)
        self.assertEqual(DR.cap_gb("0.96 TB"), 960.0)
        self.assertEqual(DR.cap_gb("3,840,755,982,336 bytes（3.84 TB）"), 3840.0)
        self.assertAlmostEqual(DR.cap_gb(480_103_981_056), 480.104, places=3)
        self.assertIsNone(DR.cap_gb(""))
        self.assertIsNone(DR.cap_gb("abc"))

    def test_cstr_by_capacity(self):
        for cap, uf in (("240GB", 470.0), ("480GB", 470.0), (480_103_981_056, 470.0), ("960GB", 560.0),
                        ("2TB", 470.0), ("1.92 TB", 470.0), ("3.84 TB", 560.0), ("4TB", 560.0)):
            self.assertEqual(DR.pj2_cstr(cap)[0], uf, cap)
        uf, why = DR.pj2_cstr(None)
        self.assertEqual(uf, 560.0)
        self.assertIn("容量不明", why)

    def test_plp_spec_follows_capacity(self):
        s560, s470 = DR.plp_spec(3.3, cap="960GB"), DR.plp_spec(3.3, cap="480GB")
        self.assertEqual((s560["c_uf"], s470["c_uf"]), (560.0, 470.0))
        p = 3.0 * 2.908
        t560, t470 = s560["hold"](p), s470["hold"](p)
        self.assertAlmostEqual(t470[0] / t560[0], 470 / 560, delta=0.01)       # hold-up 跟電容成正比
        self.assertIn("C_STR 470 µF（480 GB → 10 × 47 µF）", s470["src"]["hold"])
        self.assertIn("EC1–EC10", s470["src"]["cstr"])
        self.assertIn("C_STR 470 µF／35 V（480 GB → 10 × 47 µF）", s470["src"]["vstr"])
        self.assertNotIn("560", s470["src"]["vstr"] + s470["src"]["hold"])
        self.assertEqual(DR.plp_spec(12, cap="480GB")["c_uf"], 1800.0)        # U.2 EQ1 不受影響
        self.assertAlmostEqual(s470["t_chg_ms"], 275.16, delta=0.05)          # Boost 充電段跟 C 成正比

    def test_fallback_scales_with_capacity(self):
        import sys
        saved = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "u2core" or k.startswith("u2core.")}
        sys.modules["u2core"] = None                                          # 模擬讀不到 Autotest_tool
        try:
            s = DR.plp_spec(3.3, cap="480GB")
        finally:
            sys.modules.pop("u2core", None)
            sys.modules.update(saved)
        self.assertTrue(s["fallback"])
        self.assertEqual(s["c_uf"], 470.0)
        self.assertAlmostEqual(s["t_chg_ms"], 275.16, delta=0.05)
        t = s["hold"](3.0 * 2.908)
        self.assertAlmostEqual(t[0], 22.9, delta=0.3)
        self.assertAlmostEqual(t[1], 16.5, delta=0.3)

    def test_capture_capacity_source(self):
        cap = _cap_plp("3.3")
        self.assertIsNone(cap._dut_capacity())
        cap._pre_nvme = {"drives": [{"capacity_b": 960_197_124_096}]}
        self.assertEqual(cap._dut_capacity(), 960_197_124_096)
        cap._nvme_last = {"drives": [{"capacity_b": 480_103_981_056}]}
        self.assertEqual(cap._dut_capacity(), 480_103_981_056)              # 最近一次認碟優先
        cap.cfg["dut"] = {"cap": "480GB"}
        self.assertEqual(cap._dut_capacity(), "480GB")                        # 手動欄位最優先

    def test_report_uses_run_capacity(self):
        from scope_wave_saver import report as RP
        caps = ReportTest()._caps()
        for js in caps:
            js["arb"]["channels"][0]["vin"] = "3.3"
        self.assertIsNone(RP._run_cap(caps))
        caps[1]["nvme"] = {"drives": [{"capacity_b": 480_103_981_056}]}
        self.assertEqual(RP._run_cap(caps), 480_103_981_056)
        caps[0]["plp"]["dut_cap"] = "960GB"
        self.assertEqual(RP._run_cap(caps), "960GB")


class WaveTest(unittest.TestCase):
    def test_brownout_vstr_min_and_recovery(self):
        """12-18 使用者：「Test ID 12 Brown-out 加 VSTR 放電最低值、VSTR 回復時間」"""
        t, vin, vbus, pg, vstr, v_lo = _brownout_u2()
        r = WC.brownout(t, vin, vbus, pg, vstr=vstr)
        vs = r["vstr"]
        self.assertAlmostEqual(vs["base"], V_U2, places=2)
        self.assertAlmostEqual(vs["min"], v_lo, delta=0.05)
        self.assertAlmostEqual(vs["t_min_ms"], 10.0, delta=0.3)
        self.assertTrue(vs["moved"])
        thr = V_U2 - max(0.2, 0.02 * V_U2)
        exp_rec = (thr - v_lo) / (0.5 / (C_UF * 1e-6) * 1e-3)                 # ms
        self.assertAlmostEqual(vs["rec_ms"], exp_rec, delta=0.6)
        self.assertAlmostEqual(vs["thr"], thr, places=2)
        self.assertGreater(vs["chg_vpms"], 0.2)
        self.assertNotIn("vstr", WC.brownout(t, vin, vbus, pg))               # 沒給 VSTR（舊資料）→ 不會多出鍵

    def test_brownout_vstr_not_moved(self):
        t, vin, vbus, pg, _vs, _lo = _brownout_u2()
        r = WC.brownout(t, vin, vbus, pg, vstr=np.full_like(t, V_U2))
        self.assertFalse(r["vstr"]["moved"])
        self.assertIsNone(r["vstr"]["rec_ms"])
        self.assertIn("沒掉到", r["vstr"]["rec_note"])

    def test_brownout_vstr_not_back_in_window(self):
        t, vin, vbus, pg, vstr, _lo = _brownout_u2(i_chg=0.02)                # 回充很慢：畫面結束還沒回去
        r = WC.brownout(t, vin, vbus, pg, vstr=vstr)
        self.assertIsNone(r["vstr"]["rec_ms"])
        self.assertIn("時基要再長", r["vstr"]["rec_note"])

    def test_plp_events_vstr(self):
        t, vin, vbus, pg, vstr, t_end = _poweroff_u2()
        r = WC.plp_events(t, vin, vbus, pg, vstr, uvlo_v=8.4, uvlo_span=(8.4, 9.0), vstr_full=STRPG_U2)
        self.assertAlmostEqual(r["pre"]["vstr"], V_U2, places=2)
        self.assertNotIn("p_w", r["pre"])                                     # 負載由 capture 用 N6705 補
        f = r["pg_fall"]
        self.assertEqual(f["plp_end"], "down")
        self.assertAlmostEqual(f["plp_ms"], t_end * 1e3, delta=0.3)
        self.assertAlmostEqual(f["vstr_end"], 9.6, delta=0.2)
        self.assertAlmostEqual(f["vstr_at"], V_U2, delta=0.05)              # BUSPG ↓ 那一刻（VSTR 才剛開始放）
        ce = DR.c_est_uf(28.0, f["plp_ms"], r["pre"]["vstr"], f["vstr_end"])
        self.assertAlmostEqual(ce, C_UF, delta=0.03 * C_UF)                   # 用 VSTR 實測頭尾估回設計電容

    def test_plp_events_cold_boot_charge(self):
        t = np.linspace(-0.02, 0.4, 42000)
        vin = np.where(t < 0, 0.0, 12.0)
        vbus = np.where(t < 0.04, 0.0, 12.0)
        pg = np.where(t < 0.05, 0.0, 3.3)
        vstr = np.clip((t - 0.045) * 1e3 * 0.15, 0, V_U2)
        r = WC.plp_events(t, vin, vbus, pg, vstr, uvlo_v=8.4, uvlo_span=(8.4, 9.0), vstr_full=STRPG_U2)
        self.assertAlmostEqual(r["on"]["chg_ms"], 45 + STRPG_U2 / 0.15, delta=0.5)
        self.assertAlmostEqual(r["on"]["vstr_end"], V_U2, places=2)

    def test_edges_skip_vstr(self):
        t = np.linspace(0, 1, 4000)
        ramp = np.clip(t * 40.0, 0, 40)                                       # 右緣還在變
        waves = {("6104B", 4): (t, ramp), ("6104B", 2): (t, ramp)}
        es = WC.edges(waves, {"6104B": [(2, "VBUS"), (4, "VSTR")]})
        self.assertEqual({e["name"] for e in es}, {"VBUS"})


class LoadTest(unittest.TestCase):
    def test_load_w(self):
        smp = [(0.0, 0.0, 0.0), (0.2, 6.1, 1.2), (0.4, 11.95, 2.30), (0.6, 12.02, 2.34), (0.8, 12.0, 2.36), (1.0, 12.01, 3.9)]
        r = VL.load_w(smp, 12.0)
        self.assertEqual((r["n"], r["n_all"]), (4, 6))                        # 0 V、6 V 那兩點不在準位
        self.assertAlmostEqual(r["i_a"], 2.35, places=3)                      # 中位數（Boost 充電 3.9 A 那點不影響）
        self.assertAlmostEqual(r["p_w"], 2.35 * 12.0, places=3)               # × 示波器 VIN（DUT 端）
        self.assertIn("負載 28.20 W", VL.text(r))
        self.assertIn("不在 VIN", VL.load_w([(0, 3.3, 0.5)], 12.0)["why"])
        self.assertIn("沒讀到", VL.load_w([], 12.0)["why"])
        r0 = VL.load_w([(0, 12.0, 0.001)], 12.0)
        self.assertNotIn("p_w", r0)
        self.assertIn("< 0.3 W", r0["why"])
        self.assertIn("沒量到", VL.load_w([(0, 12, 1)], None)["why"])

    def test_sampler_stops(self):
        class D:
            def q(self, c):
                return "12.0" if c.startswith("MEAS:VOLT?") else "2.0"
        dev = D()
        import time
        s = VL.Sampler(lambda fn: fn(dev), 3, time.time() + 5, threading.Event(), period=0.01).start()
        time.sleep(0.1)
        s.stop()
        self.assertGreaterEqual(len(s.samples), 2)
        self.assertEqual(s.samples[0][1:], (12.0, 2.0))
        self.assertFalse(s._th.is_alive())


def _cap_plp(vin="12"):
    from scope_wave_saver import capture as C
    cap = C.Capture.__new__(C.Capture)
    cap.links = {"slave": type("L", (), {"model": "6104B"})(), "master": type("L", (), {"model": "8208HD"})()}
    cap.cfg = {"arb": {"chans": [{"tpl": "SV4", "p": {"vin": vin}, "ch": 1}]},
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "VSTR")]}}
    cap._arb_on = lambda: True
    cap.logs = []
    cap.log = cap.logs.append
    return cap


class _Smp:
    def __init__(self, samples, errors=()):
        self.samples, self.errors, self.stopped = list(samples), list(errors), False

    def stop(self):
        self.stopped = True


class CaptureTest(unittest.TestCase):
    def _waves(self):
        t, vin, vbus, pg, vstr, _te = _poweroff_u2()
        return {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("6104B", 3): (t, pg), ("6104B", 4): (t, vstr)}

    def test_load_from_n6705(self):
        """「負載功率原本用 IBUS 算，拿掉後沒有負載電流，設計 hold-up 要改寫法（例如讀 N6705 電流），不可以留空或算錯」"""
        cap = _cap_plp()
        smp = _Smp([(0.1, 12.0, 2.33), (0.3, 12.01, 2.34), (0.5, 0.0, 0.0)])
        cap._vl = {"seq": 7, "ch": 1, "smp": smp}
        r = cap._plp_events(7, self._waves(), True)
        self.assertTrue(smp.stopped)
        self.assertIsNone(getattr(cap, "_vl", None))
        pre = r["pre"]
        self.assertAlmostEqual(pre["p_w"], 2.335 * pre["vin"], places=3)
        self.assertEqual((pre["p_src"], pre["n_n6705"], pre["n_all_n6705"]), ("N6705 CH1", 2, 3))
        self.assertTrue(any("PLP 負載功率" in x and "N6705 VIN 讀回" in x for x in cap.logs), cap.logs)
        log = next(x for x in cap.logs if "SGM41664" in x)
        self.assertIn("設計撐住", log)                                        # 有負載 → 設計 hold-up 算得出來
        self.assertIn(f"斷電前 VSTR {V_U2:.2f} V", log)
        self.assertIn("儲能電容估算", log)

    def test_no_sampler_reason(self):
        cap = _cap_plp()
        r = cap._plp_events(7, self._waves(), True)
        self.assertNotIn("p_w", r["pre"])
        self.assertIn("沒有 N6705 VIN 讀回", r["pre"]["p_why"])
        log = next(x for x in cap.logs if "SGM41664" in x)
        self.assertNotIn("設計撐住", log)                                     # 沒負載 → 不亂算

    def test_other_seq_sampler_ignored(self):
        cap = _cap_plp()
        smp = _Smp([(0.1, 12.0, 2.33)])
        cap._vl = {"seq": 6, "ch": 1, "smp": smp}
        r = cap._plp_events(7, self._waves(), True)
        self.assertIn("p_why", r["pre"])
        self.assertFalse(smp.stopped)

    def test_plp_records_capacity(self):
        cap = _cap_plp("3.3")
        cap.cfg["dut"] = {"cap": "480GB"}
        r = cap._plp_events(7, self._waves(), True)
        self.assertEqual((r["dut_cap"], r["c_str_uf"]), ("480GB", 470.0))

    def test_vl_start_needs_psu(self):
        cap = _cap_plp()
        cap.psu = None
        cap._vl_start(1, 0.0)
        self.assertIsNone(getattr(cap, "_vl", None))


class ReportTest(unittest.TestCase):
    def _caps(self):
        t, vin, vbus, pg, vstr, _te = _poweroff_u2()
        plp = WC.plp_events(t, vin, vbus, pg, vstr, uvlo_v=8.4, uvlo_span=(8.4, 9.0), vstr_full=STRPG_U2)
        plp["pre"]["p_w"] = 28.0
        caps = [{"seq": 1, "arb": {"channels": [{"test_id": 4, "case": 2, "case_label": "Power Off", "vin": "12"}]},
                 "plp": plp}]
        tb, vin_, vbus_, pg_, vs_, _lo = _brownout_u2()
        bo = WC.brownout(tb, vin_, vbus_, pg_, vstr=vs_)
        bo["reset"] = False
        plp2 = WC.plp_events(tb, vin_, vbus_, pg_, vs_, uvlo_v=8.4, uvlo_span=(8.4, 9.0))
        plp2["pre"]["p_w"] = 28.0
        caps.append({"seq": 2, "arb": {"channels": [{"test_id": 12, "case": 8, "case_label": "Dip", "vin": "12"}]},
                     "plp": plp2, "brownout": bo})
        return caps

    def test_plp_table_vstr_rows(self):
        from scope_wave_saver import report as RP
        tables, _kp = RP.mp5519_tables(self._caps(), DR.plp_spec(12))
        rows = {r[0]: r for r in tables[0][2]}
        self.assertIn("VSTR（斷電前，PLP 儲能電壓）", rows)
        self.assertTrue(rows["VSTR（斷電前，PLP 儲能電壓）"][3].startswith("✓"))
        self.assertIn("30.52", rows["VSTR（斷電前，PLP 儲能電壓）"][1])
        ce = next(r for k, r in rows.items() if k.startswith("儲能電容估算"))
        self.assertTrue(ce[3].startswith("✓"), ce)
        hold = rows["PLP 撐住（BUSPG ↓ → PLP 放完）"]
        self.assertIn("負載 28.00 W", hold[1])
        self.assertIn("N6705", hold[4])

    def test_brownout_vstr_table(self):
        """12-18：「Test ID 12 Brown-out 加 VSTR 放電最低值、VSTR 回復時間（design spec 有這兩項）」"""
        from scope_wave_saver import report as RP
        tables, _kp = RP.mp5519_tables(self._caps(), DR.plp_spec(12))
        tb = next(t for t in tables if t[0].startswith("Brownout VSTR"))
        self.assertEqual(tb[1], RP.BO_VSTR_HEAD)
        row = tb[2][0]
        self.assertIn("Case 8", row[0])
        self.assertIn(f"{V_U2:.2f}", row[1])
        self.assertIn("V", row[2])
        self.assertNotEqual(row[3], "—")                                     # 設計預期最低（typ／worst）
        self.assertIn("ms", row[4])                                          # 回復時間實測
        self.assertIn("回充平均 ≈ 0.50 A", row[4])                            # C_STR × dV/dt（合成波形 0.5 A 回充）
        self.assertIn("I_chg 0.5 A 估算", row[5])
        self.assertIn("✓ 不低於設計 worst", row[6])

    def test_no_load_reason_in_table(self):
        from scope_wave_saver import report as RP
        caps = self._caps()
        caps[0]["plp"]["pre"].pop("p_w")
        caps[0]["plp"]["pre"]["p_why"] = "N6705 讀回 3 點都不在 VIN 12.00 V ±0.36 V 內（VIN 在準位的時間太短）"
        tables, _kp = RP.mp5519_tables(caps[:1], DR.plp_spec(12))
        rows = {r[0]: r for r in tables[0][2]}
        self.assertIn("VIN 在準位的時間太短", rows["PLP 撐住（BUSPG ↓ → PLP 放完）"][1])
        self.assertTrue(any(k.startswith("儲能電容估算 C_est（N6705") for k in rows), list(rows))


class ViewTest(unittest.TestCase):
    def test_c4_view(self):
        """「設定 V/div 與 Offset，要看得到約 28–31 V」"""
        self.assertEqual(AR.c4_view("VSTR", 0.02, -0.06), {"vdiv": 5.0, "offset": -17.0, "why": "看不到 26–33 V"})
        self.assertIsNone(AR.c4_view("VSTR", 5.0, -17.0))
        self.assertIsNone(AR.c4_view("VSTR", 2.0, -29.0))
        self.assertEqual(AR.c4_view("VSTR", None, None)["why"], "讀不到目前刻度")
        vd, of = AR.VSTR_VIEW
        lo, hi = -of - 4 * vd, -of + 4 * vd
        self.assertLessEqual(lo, -2.0)                                        # 0 V（充電起點）看得到
        self.assertGreaterEqual(hi, 36.0)                                     # STR OVP 36 V 看得到
        p = AR.c4_view("PWRDIS", 5.0, -17.0, hv=3.3)
        self.assertEqual(p["vdiv"], 1)
        self.assertIsNone(AR.c4_view("PWRDIS", p["vdiv"], p["offset"], hv=3.3))
        self.assertIsNone(AR.c4_view("VIN", 0.01, 0))

    def test_combined_png_vstr_panel(self):
        """合併圖：VSTR（28 V）放下面小圖，上面電壓軸照 ARB 最高電壓"""
        from PIL import Image
        from scope_wave_saver import figs as FG
        t = np.linspace(-1e-3, 5e-3, 3000)
        waves = {("6104B", 1): (t, np.full_like(t, 3.3)), ("6104B", 4): (t, np.full_like(t, 31.2)),
                 ("8208HD", 1): (t, np.full_like(t, 0.84))}
        chans = {"6104B": [(1, "VIN"), (4, "VSTR")], "8208HD": [(1, "CORE")]}
        p = os.path.join(tempfile.mkdtemp(), "c.png")
        import matplotlib
        matplotlib.use("Agg")
        orig = FG._fig
        figs = []
        FG._fig = lambda *a, **k: figs.append(orig(*a, **k)) or figs[-1]
        try:
            FG.combined_png(waves, chans, {}, "6104B", "8208HD", p, ylim=(-0.2, 4.0))
        finally:
            FG._fig = orig
        self.assertTrue(os.path.isfile(p))
        axes = figs[0].axes
        self.assertEqual(len(axes), 2)
        self.assertEqual(axes[0].get_ylim(), (-0.2, 4.0))
        self.assertEqual(axes[1].get_ylabel(), "V")
        self.assertGreater(axes[1].get_ylim()[1], 31.0)
        self.assertGreater(Image.open(p).size[0], 100)


if __name__ == "__main__":
    unittest.main()
