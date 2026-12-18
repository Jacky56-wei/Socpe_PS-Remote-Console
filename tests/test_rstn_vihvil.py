"""0.140 RSTn VIH／VIL、VBUS → RSTn release／reset delay（PJ2／EQ1 各自對設計），Test ID 5 報告一定有
（12-16 使用者：「測試RSTn 時,VIH/VIL 也要報告說明」「VBUS-RSTn release/reset delay time 如果有也要量測並記錄」
「PJ2/EQ1 各自對比designspec」「有關 RSTn 新數據都要加入 Test ID 5 報告內」「你先看 pj2/eq1 線路設計」→「VBus」）

  designref.rstn_io／rstn_io_txt／rstn_log_txt／rail_design、wavecheck（trips／first_lh 遲滯、rstn_levels、rstn_trans）、
  capture（_rstn_io、_rstn_check、_rstn_dropped）、sequencing（RSTn 上電 VIH、下電 VIL）、report（rstn_table、spec_tables、
  Test ID 5 關鍵實測與判定依據）、示範模式跑 Test ID 5 → HTML 有 RSTn 表
"""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import designref as DR  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402
from scope_wave_saver import sequencing as SQ  # noqa: E402
from scope_wave_saver import wavecheck as WC  # noqa: E402


class _Ln:
    def __init__(self, model):
        self.model = model
        self.dev = type("D", (), {"sim": True})()

    def w(self, c):
        pass

    def q(self, c):
        return "0"


def _cap(vin="3.3", tpl="SV4"):
    from scope_wave_saver import capture as C
    cap = C.Capture.__new__(C.Capture)
    cap.links = {"master": _Ln("8208HD"), "slave": _Ln("6104B")}
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": {"vin": vin}, "ch": 1}]},
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")], "8208HD": [(1, "CORE"), (8, "RSTn")]}}
    cap._arb_on = lambda: True
    cap.logs = []
    cap.log = cap.logs.append
    return cap


T = np.linspace(-0.01, 0.09, 100001)          # 1 µs／點、100 ms


def _ramp(t, t0, t1, v0, v1):
    return np.clip(v0 + (v1 - v0) * (t - t0) / (t1 - t0), min(v0, v1), max(v0, v1))


class DesignTest(unittest.TestCase):
    def test_rstn_io_pj2_eq1(self):
        p = DR.rstn_io("PJ2")
        self.assertEqual((p["vdd"], p["vih"], p["vil"], p["vol_max"]), (1.8, 1.17, 0.63, 0.55))
        self.assertEqual((p["rel_from"], p["rel_ms"]), ("CORE", 8.0))
        self.assertIn("P_VIN_3V3", p["mon"])
        self.assertIn("RT5147 GPIO1 nRESET", p["drv"])
        e = DR.rstn_io("EQ1")
        self.assertEqual((e["vih"], e["vil"], e["vol_max"]), (1.17, 0.63, None))
        self.assertEqual(e["rel_from"], "VBUS")
        self.assertEqual(e["rel_ms"], 22.0)
        self.assertEqual(e["rel_lim"], (14.3, 22.0, 30.8))
        self.assertIn("P_12V（SGM41664 BUS 輸出＝工具 VBUS", e["mon"])            # 12-16 看線路圖 →「VBus」
        self.assertIn("p.17 U510 R3150 這頁只有 P_12V", e["mon_src"])
        self.assertIn("C491", e["det_txt"])
        n = DR.rstn_io(None)                                                      # 讀不到 DUT：1.8 V 上拉、JESD8-7
        self.assertEqual((n["vih"], n["vil"]), (1.17, 0.63))
        txt = DR.rstn_io_txt(p)
        self.assertIn("VIH ≥ 1.17 V、VIL ≤ 0.63 V（1.8 V LVCMOS JESD8-7", txt)
        self.assertIn("SoC datasheet 不在 design kit", txt)
        self.assertIn("Reset 來源 VOL ≤ 0.55 V", txt)
        self.assertIn("R3150N018A datasheet 沒給 VOL", DR.rstn_io_txt(e))
        self.assertNotIn("（，", DR.rstn_io_txt(n))

    def test_rail_design_rstn(self):
        p = DR.rail_design("PJ2")["RSTn"]
        self.assertIn("release：CORE POK ＋ 8 ms", p["up"])
        self.assertIn("｜過 VIH 1.17 V 算放開（JESD8-7 工具預設）", p["up"])
        self.assertTrue(p["down"].startswith("低於 VIL 0.63 V 算 reset（JESD8-7 工具預設）｜"))
        e = DR.rail_design("EQ1")["RSTn"]
        self.assertIn("VBUS 過 +VDET → RSTn ↑ 設計 22 ms（14.3–30.8 ms", e["up"])
        self.assertIn("過 VIH 1.17 V 算放開", e["up"])

    def test_rel_judge(self):
        e = DR.rstn_io("EQ1")
        self.assertEqual(DR.rel_judge(e, 22.1), "in")
        self.assertEqual(DR.rel_judge(e, 35.0), "high")
        self.assertEqual(DR.rel_judge(e, 10.0), "low")
        self.assertIsNone(DR.rel_judge(DR.rstn_io("PJ2"), 8.1))                 # PJ2：DS 沒給誤差 → 只顯示差多少


class WaveTest(unittest.TestCase):
    def test_trips_hysteresis(self):
        """RSTn 掉到 0.9 V（VIL～VIH 之間）不算拉 low；真的掉到 0 V 才算（遲滯）。單一門檻 1 V 會在 0.9 V 那一刻就算"""
        y = np.full_like(T, 1.8)
        y[(T > 0.02) & (T < 0.03)] = 0.9
        y[(T > 0.05) & (T < 0.06)] = 0.0
        old = WC.trips(T, y, T, np.full_like(T, 3.3))
        new = WC.trips(T, y, T, np.full_like(T, 3.3), high_v=1.17, low_v=0.63)
        self.assertAlmostEqual(old["fall_ms"], 20.0, delta=0.1)
        self.assertAlmostEqual(new["fall_ms"], 50.0, delta=0.1)
        self.assertAlmostEqual(new["rise_ms"], 60.0, delta=0.1)

    def test_first_lh_low_v(self):
        y = np.where(T > 0.02, 1.8, 0.9)                   # 從 0.9 V（不確定區）起來：沒有真的 L → 不算 L→H
        self.assertIsNone(WC.first_lh(T, y, 1.17, 0.63))
        self.assertAlmostEqual(WC.first_lh(T, y, 1.0) * 1e3, 20.0, delta=0.01)    # 舊的單一門檻照算
        y2 = np.where(T > 0.02, 1.8, 0.0)
        self.assertAlmostEqual(WC.first_lh(T, y2, 1.17, 0.63) * 1e3, 20.0, delta=0.01)
        r = WC.pg_rst_dt(T, y2, T, y, rst_vih=1.17, rst_vil=0.63)
        self.assertIsNone(r["rstn_ms"])

    def test_levels_and_trans(self):
        y = np.where((T > 0.02) & (T < 0.07), 1.79, 0.05)
        lv = WC.rstn_levels(T, y, 1.17, 0.63)
        self.assertEqual((lv["h_v"], lv["l_v"], lv["h_ok"], lv["l_ok"]), (1.79, 0.05, True, True))
        lv2 = WC.rstn_levels(T, np.where(T > 0.02, 1.1, 0.7), 1.17, 0.63)    # H 1.1 V < VIH、L 0.7 V > VIL
        self.assertEqual((lv2["h_ok"], lv2["l_ok"]), (False, False))
        tr = WC.rstn_trans(T, y, 1.17, 0.63)
        self.assertFalse(tr["was_high"])
        self.assertAlmostEqual(tr["rise_ms"], 20.0, delta=0.01)
        self.assertAlmostEqual(tr["fall_ms"], 70.0, delta=0.01)
        self.assertAlmostEqual(tr["rise_mid"] * 1e3, 20.0, delta=0.01)
        self.assertTrue(tr["rise_edge"]["lt"])                                   # 理想步階：≤ 2 個取樣


class CaptureTest(unittest.TestCase):
    def _eq1(self):
        e = DR.rstn_io("EQ1")["sp"]
        lr, lf = e["rst_rise"][1], e["rst_fall"][1]
        vbus = np.where(T < 0.05, _ramp(T, 0.002, 0.004, 0.0, 12.0), _ramp(T, 0.06, 0.062, 12.0, 0.0))
        t_r = 0.002 + lr / 12.0 * 0.002                     # VBUS 往上過 +VDET typ
        t_f = 0.06 + (12.0 - lf) / 12.0 * 0.002             # VBUS 往下過 −VDET typ
        rst = np.where((T > t_r + 0.022) & (T < t_f + 20e-6), 1.8, 0.0)
        w = {("6104B", 1): (T, np.where((T > 0) & (T < 0.058), 12.0, 0.0)), ("6104B", 2): (T, vbus),
             ("8208HD", 8): (T, rst)}
        return w

    def test_eq1_vbus_delays(self):
        cap = _cap("12")
        r = cap._rstn_check(3, self._eq1(), True)
        self.assertEqual(r["dut"], "EQ1")
        self.assertEqual((r["h_v"], r["l_v"], r["h_ok"], r["l_ok"]), (1.8, 0.0, True, True))
        self.assertNotIn("vol_max", r)                                           # R3150 DS 沒給 VOL
        self.assertAlmostEqual(r["rise_delay_ms"], 22.0, delta=0.02)
        self.assertAlmostEqual(r["fall_delay_ms"], 0.02, delta=0.01)
        self.assertTrue(r["sync"])
        self.assertNotIn("pok_rst_ms", r)                                        # EQ1 release 從 VBUS 算
        txt = "\n".join(cap.logs)
        self.assertIn("第 3 次 RSTn（EQ1，VIH 1.17／VIL 0.63 V）：H 1.800 V ✓、L 0.000 V ✓", txt)
        self.assertIn("VBUS 過 7.2 V → RSTn ↑ 22 ms（設計 22 ms，14.3–30.8 ms 內 ✓）", txt)
        self.assertRegex(txt, r"VBUS 過 6 V → RSTn ↓ (19|20|21) µs（只記錄）")             # 50 µs 平滑，±1 µs

    def test_unsync_no_vbus_delay(self):
        cap = _cap("12")
        cap._unsync = True
        r = cap._rstn_check(4, self._eq1(), True)
        self.assertFalse(r["sync"])
        self.assertNotIn("rise_delay_ms", r)
        self.assertIn("h_v", r)                                                  # 準位只看主一台，照量
        self.assertIn("主／輔沒同步觸發 → VBUS → RSTn delay 不量", "\n".join(cap.logs))
        self.assertNotIn("rise_delay_ms", _cap("12")._rstn_check(5, self._eq1(), False))   # 輔沒觸發

    def test_pj2_core_pok(self):
        cap = _cap("3.3")
        core = _ramp(T, 0.001, 0.0013, 0.0, 0.78)
        t_pok = 0.001 + 0.9 * 0.0003
        rst = np.where(T > t_pok + 0.008, 1.8, 0.0)
        vbus = _ramp(T, 0.0, 0.001, 0.0, 3.3)
        w = {("8208HD", 1): (T, core), ("8208HD", 8): (T, rst), ("6104B", 2): (T, vbus)}
        r = cap._rstn_check(2, w, True)
        self.assertEqual(r["dut"], "PJ2")
        self.assertAlmostEqual(r["pok_rst_ms"], 8.0, delta=0.02)
        self.assertEqual((r["vol_max"], r["vol_ok"]), (0.55, True))
        t_vb = 2.725 / 3.3 * 0.001
        self.assertAlmostEqual(r["rise_delay_ms"], (t_pok + 0.008 - t_vb) * 1e3, delta=0.05)   # 只記錄
        txt = "\n".join(cap.logs)
        self.assertIn("CORE POK → RSTn ↑ 8.00 ms（設計 8 ms，差 +0.00 ms）", txt)
        self.assertIn("RSTn ↑", txt)
        self.assertIn("（只記錄）", txt)

    def test_trip_volts_uses_vih_vil(self):
        """Test ID 5：RSTn 掉到 0.9 V（VIL～VIH）不算拉 low（0.140 以前 > 1 V 單一門檻會算）"""
        cap = _cap("3.3", "SV5")
        vin = np.full_like(T, 3.3)
        rst = np.where((T > 0.02) & (T < 0.03), 0.9, 1.8)
        r = cap._trip_volts(1, {("6104B", 1): (T, vin), ("8208HD", 8): (T, rst)}, True)
        self.assertNotIn("fall_ms", (r or {}).get("RSTn", {}))

    def test_rstn_dropped_vil(self):
        cap = _cap("12", "SV11")
        t = np.linspace(-0.1, 0.4, 5001)
        self.assertFalse(cap._rstn_dropped({("8208HD", 8): (t, np.full_like(t, 1.8))}))
        self.assertTrue(cap._rstn_dropped({("8208HD", 8): (t, np.where((t > 0.2) & (t < 0.25), 0.0, 1.8))}))
        self.assertIsNone(cap._rstn_dropped({("8208HD", 8): (t, np.where((t > 0.2) & (t < 0.25), 0.9, 1.8))}))
        self.assertEqual(cap._rstn_mid_v, 0.9)                                    # 掉到 VIL～VIH 之間 = 不確定
        self.assertIsNone(cap._rstn_dropped({("8208HD", 8): (t, np.full_like(t, 1.0))}))   # 觸發前就不是 H


class SequencingTest(unittest.TestCase):
    def test_default_rails(self):
        r = {x["name"]: x for x in SQ.default_rails(logic_th={"RSTn": (1.17, 0.63)})}
        self.assertEqual((r["RSTn"]["logic_v"], r["RSTn"]["logic_v_dn"]), (1.17, 0.63))
        self.assertIsNone(r["BUSPG"]["logic_v_dn"])
        d = {x["name"]: x for x in SQ.default_rails()}
        self.assertEqual((d["RSTn"]["logic_v"], d["RSTn"]["logic_v_dn"]), (round(0.65 * d["RSTn"]["nom"], 3),
                                                                           round(0.35 * d["RSTn"]["nom"], 3)))

    def test_down_uses_vil(self):
        rails = SQ.default_rails(logic_th={"RSTn": (1.17, 0.63)})
        rows_ = [x for x in rails if x["name"] in ("VIN", "RSTn")]
        vin = rows_[0] if rows_[0]["name"] == "VIN" else rows_[1]
        rst = rows_[1] if vin is rows_[0] else rows_[0]
        t = np.linspace(0, 0.05, 50001)
        w = {(vin["model"], vin["ch"]): (t, np.where(t < 0.01, 3.3, 0.0)),
             (rst["model"], rst["ch"]): (t, _ramp(t, 0.02, 0.03, 1.8, 0.0))}
        out = {x["name"]: x for x in SQ.analyze(w, rows_, direction="down")}
        self.assertAlmostEqual(out["RSTn"]["t_on"], 0.02 + (1.8 - 0.63) / 1.8 * 0.01, delta=2e-5)
        up = {x["name"]: x for x in SQ.analyze({(rst["model"], rst["ch"]): (t, _ramp(t, 0.02, 0.03, 0.0, 1.8)),
                                                (vin["model"], vin["ch"]): (t, np.where(t > 0.01, 3.3, 0.0))},
                                               rows_, direction="up")}
        self.assertAlmostEqual(up["RSTn"]["t_on"], 0.02 + 1.17 / 1.8 * 0.01, delta=2e-5)


def _js(vin, case, lab, rstn, tid=5):
    return {"rstn": rstn, "arb": {"channels": [{"test_id": tid, "case": case, "case_label": lab, "vin": vin}]}}


class ReportTest(unittest.TestCase):
    EQ1 = {"dut": "EQ1", "vdd": 1.8, "vih": 1.17, "vil": 0.63, "h_v": 1.8, "l_v": 0.01, "h_ok": True, "l_ok": True,
           "rise_ms": 25.2, "rise_edge": {"us": 1.2, "dt_us": 0.5, "lt": False}, "rise_delay_ms": 22.1,
           "fall_ms": 61.0, "fall_delay_ms": 0.02, "sync": True, "rise_level": 7.2, "fall_level": 6.0}
    PJ2 = {"dut": "PJ2", "vdd": 1.8, "vih": 1.17, "vil": 0.63, "h_v": 1.8, "l_v": 0.6, "h_ok": True, "l_ok": True,
           "vol_max": 0.55, "vol_ok": False, "rise_ms": 9.3, "pok_rst_ms": 8.05, "rise_delay_ms": 8.44, "sync": True,
           "rise_level": 2.725}

    def test_eq1_table(self):
        bad = dict(self.EQ1, rise_delay_ms=35.0, h_v=1.1, h_ok=False)
        tb, kp = R.rstn_table([_js("12", 1, "Falling", self.EQ1), _js("12", 2, "Rising", bad)])
        title, head, rows, _opt = tb
        self.assertIn("RSTn VIH／VIL 與 release／reset delay 實測／EQ1 design spec 對比", title)
        self.assertEqual(head, R.RSTN_HEAD)
        got = {(x[0], x[1]): x for x in rows}
        d = got[("RSTn 設計（EQ1）", "全部")]
        self.assertIn("R3150N018A DOUT", d[2])
        self.assertIn("Reset IC 看 P_12V", d[2])
        self.assertIn("release 設計：VBUS 過 +VDET → RSTn ↑ 設計 22 ms", d[2])
        self.assertEqual(got[("release delay（VBUS → RSTn ↑）", "Case 1 Falling")][4], "✓ 在設計範圍內（1/1）")
        self.assertEqual(got[("release delay（VBUS → RSTn ↑）", "Case 2 Rising")][4], "⚠ 比設計長（1/1）")
        self.assertEqual(got[("RSTn H 準位", "Case 2 Rising")][4], "⚠ 低於 VIH（SoC 不保證看成 H）（1/1）")
        self.assertIn("reset delay（VBUS → RSTn ↓）", {x[0] for x in rows})
        self.assertIn("rise time（10→90 %） 1.2 µs", got[("RSTn 拉 high（↑）", "Case 1 Falling")][3])
        self.assertIn("2 項超出", kp[2])

    def test_pj2_table(self):
        tb, _kp = R.rstn_table([_js("3.3", 3, "半掉電", self.PJ2)])
        got = {x[0]: x for x in tb[2]}
        self.assertIn("差 +0.05 ms（DS 沒給誤差，只對照）", got["release delay（CORE POK → RSTn ↑）"][4])
        self.assertIn("設計不是從 VBUS 算", got["release delay（VBUS → RSTn ↑）"][2])
        self.assertEqual(got["release delay（VBUS → RSTn ↑）"][4], "只記錄")
        self.assertEqual(got["RSTn L 準位"][4], "⚠ 高於 RT5147 GPIO1 nRESET VOL max（1/1）")   # 0.6 V ≤ VIL 但 > VOL 0.55 V
        self.assertIn("Reset IC 看 P_VIN_3V3", got["RSTn 設計（PJ2）"][2])

    def test_tid5_report_parts(self):
        caps = [_js("3.3", 3, "半掉電", self.PJ2)]
        tabs, kp = R.spec_tables(caps)
        self.assertTrue(any(t[0].startswith("RSTn VIH／VIL 與 release") for t in tabs))
        self.assertTrue(any(k[1] == "RSTn VIH／VIL（PJ2）" for k in kp))
        self.assertIn("CORE POK→RSTn↑ 8.05 ms", R._key_of(5, "Case 3", caps))
        self.assertIn("VBUS→RSTn↑ 22.1 ms", R._key_of(5, "Case 1", [_js("12", 1, "Falling", self.EQ1)]))
        self.assertNotIn("RSTn↑ 8.05", R._key_of(4, "Power On", [_js("3.3", 1, "Power On", self.PJ2, tid=4)]))
        c = R._rstn_crit(caps)
        self.assertIn("VIH ≥ 1.17 V、VIL ≤ 0.63 V", c)
        self.assertIn("release 設計：CORE POK → RSTn ↑ 設計 8 ms", c)
        self.assertIn("RSTn 低於 VIL 算拉 low、高於 VIH 算拉 high", R._CRIT[5])
        self.assertIsNone(R.rstn_table([_js("3.3", 1, "x", {})]))


class DemoTid5Test(unittest.TestCase):
    def test_demo_report_has_rstn_table(self):
        """示範模式跑 Test ID 5（M.2）→ HTML 報告有 RSTn VIH／VIL 表、log 有每一次的 RSTn 準位"""
        from scope_wave_saver import arbtpl as T_
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        from scope_wave_saver.rails import names_for
        bus = SimBus(seed=5)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        p = {k: d for k, _l, d, _u, _s in T_.FIELDS["SV5"]}
        p.update(T_.ff_params("M2")["SV5"])
        cfg = dict(count=2, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="r",
                   chans={m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names_for("SV5").items()},
                   fmt={"png": False, "trc": False, "csv": True, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", force_on_miss=True,
                   autoscale_on_miss=False, autoscale={}, html=True,
                   arb={"chans": [{"ch": 1, "label": "VIN", "tpl": "SV5", "p": p}], "sweep_mode": "each", "nsweep": 2,
                        "off_s": 0.05, "end": "off"})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=240)
        for ln in list(links.values()) + [psu]:
            ln.close()
        rep = R.find_report(cap.run_dir)
        self.assertTrue(rep and os.path.isfile(rep), logs[-8:])
        doc = open(rep, encoding="utf-8").read()
        self.assertIn("RSTn VIH／VIL 與 release／reset delay 實測／PJ2 design spec 對比", doc)
        self.assertIn("≥ VIH 1.17 V", doc)
        self.assertIn("RSTn 設計（PJ2）", doc)
        self.assertTrue(any("RSTn（PJ2，VIH 1.17／VIL 0.63 V）" in x for x in logs), logs[-10:])


if __name__ == "__main__":
    unittest.main()
