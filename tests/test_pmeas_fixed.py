# -*- coding: utf-8 -*-
"""2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」
12 CH 編號：8208HD C1–C8 = CH1–CH8、6104B C1–C4 = CH9–CH12（VIN、VBUS、BUSPG、VSTR；0.171 前 C4 是 IBUS）。"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import pmeas as PM  # noqa: E402


class FixedRowsTest(unittest.TestCase):
    def test_master_mean_c1_c8(self):
        sl = PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)
        self.assertEqual([(s["p"], s["param"], s["ch1"]) for s in sl], [(i, "MEAN", i) for i in range(1, 9)])
        self.assertTrue(all(s["where"] == "scope" for s in sl))

    def test_slave_mean_rise_dt(self):
        sl = PM.parse(PM.fixed_rows("6104B"), "6104B", 4)
        got = [(s["p"], s["param"], s["ch1"], s["ch2"]) for s in sl]
        self.assertEqual(got, [(1, "MEAN", 1, None), (2, "MEAN", 2, None), (3, "MEAN", 3, None),   # CH9–CH11
                               (4, "RISE", 1, None), (5, "RISE", 2, None),                         # CH9 VIN、CH10 VBUS
                               (6, "DTLEV", 1, 2)])                                                # Δt CH9 → CH10
        self.assertTrue(all(s["where"] == "scope" for s in sl))            # 6104B 上限 P1–P8，都在示波器量
        self.assertEqual((sl[5]["lv1"], sl[5]["lv2"]), (90.0, 90.0))
        self.assertNotIn(4, [s["ch1"] for s in sl])                        # CH12（C4 VSTR）不佔 P 欄

    def test_tid11_vin_width(self):
        """12-10「測試 test id 11 要有 vin 的 on 波形時間 p」→ 6104B P7；0.129（實機 Width 顯示 ---，MAUI 手冊 PACU 表：
        WID 只量正脈衝、WIDN 量負脈衝）→ P7 = Width− C1 VIN（PACU 7,WIDN,C1）；其他 Test ID、主機不加"""
        sl = PM.parse(PM.fixed_rows("6104B", tpl="SV11"), "6104B", 4)
        self.assertEqual((sl[6]["p"], sl[6]["param"], sl[6]["ch1"], sl[6]["where"]), (7, "WIDN", 1, "scope"))
        self.assertEqual(len(sl), 7)
        cmds = PM.setup_cmds(sl, PM.inst_max("6104B"))
        self.assertIn("PACU 7,WIDN,C1", cmds)
        self.assertFalse(any("P7.ParamEngine" in c for c in cmds))
        self.assertIn("VBS 'app.Measure.P7.View = True'", cmds)
        self.assertEqual(len(PM.fixed_rows("6104B", tpl="SV5")), 6)
        self.assertEqual(PM.fixed_rows("8208HD", tpl="SV11"), PM.fixed_rows("8208HD"))
        # Mean Gate 不套到 Width−（整段 OFF 都要在量測範圍）
        PM.apply_gate(sl, PM.mean_gate(0.05, -0.15, "NEG"))
        self.assertIsNone(sl[6].get("gate"))

    def test_widn_readback_aliases(self):
        """讀回 ParamEngine：手冊沒給名稱 → WidthNegative／WidthN／WIDN 都算對；Width 不算"""
        sl = PM.parse(PM.fixed_rows("6104B", tpl="SV11"), "6104B", 4)
        for eng, ok in (("WidthNegative", True), ("WidthN", True), ("Width", False)):
            def q(c, eng=eng):
                m = re.search(r"P(\d+)\.(\w+)", c)
                i, k = int(m.group(1)), m.group(2)
                s_ = sl[i - 1]
                if k == "ParamEngine":
                    return eng if i == 7 else PM.ENGINE[s_["param"]]
                if k == "Source1":
                    return f"C{s_['ch1']}"
                if k == "Source2":
                    return f"C{s_['ch2']}"
                if k == "Operator":
                    return ""
                return ""
            bad = [b for b in PM.readback(q, [x for x in sl if x["p"] == 7], 8) if "ParamEngine" in b]
            self.assertEqual(not bad, ok, (eng, bad))

    def test_tid11_width_pc(self):
        """PC 計算：VIN 3.3 V → OFF 150 ms → 3.3 V，Width− = 150 ms；舊的正脈衝 Width 照量"""
        import numpy as np
        t = np.linspace(-0.1, 0.4, 50001)
        y = np.where((t >= 0.0) & (t < 0.15), 0.0, 3.3)
        sl = PM.parse(PM.fixed_rows("6104B", tpl="SV11"), "6104B", 4)
        r = PM.measure(sl, {1: (t, y)}, {})
        self.assertAlmostEqual(r[6]["pc"], 0.15, delta=2e-5)
        self.assertEqual(r[6]["unit"], "s")
        y2 = np.where((t >= 0.0) & (t < 0.15), 3.3, 0.0)
        self.assertAlmostEqual(PM.local({"param": "WID", "ch1": 1}, {1: (t, y2)}), 0.15, delta=2e-5)

    def test_narrow_off_rise_matches_scope(self):
        """0.129 實機 OFF 10 ms 只佔 0.5 s 畫面 2 %：VIN Rise PC 214 µs vs 示波器 35.65 µs → base／top 改兩群中位數"""
        import numpy as np
        t = np.linspace(-0.1, 0.4, 500001)
        y = np.full_like(t, 3.29)
        y[(t >= 0.0) & (t < 0.010)] = 0.0
        k = (t >= 0.010) & (t < 0.010 + 40e-6)                              # 0 → 3.29 V 40 µs 線性上升
        y[k] = 3.29 * (t[k] - 0.010) / 40e-6
        lo, hi = PM._bt(y)
        self.assertAlmostEqual(lo, 0.0, places=3)
        self.assertAlmostEqual(hi, 3.29, places=3)
        r = PM.local({"param": "RISE", "ch1": 1, "lv1": 10.0, "lv2": 90.0}, {1: (t, y)})
        self.assertAlmostEqual(r, 32e-6, delta=2e-6)                         # 10–90 % = 0.8 × 40 µs
        w = np.where(np.arange(t.size) % 2, 3.3, 0.0)                        # 兩群都很多 → 照舊 2／98 % 分位
        self.assertEqual(PM._bt(w), (0.0, 3.3))

    def test_cmds(self):
        sl = PM.parse(PM.fixed_rows("6104B"), "6104B", 4)
        cmds = PM.setup_cmds(sl, PM.inst_max("6104B"))
        self.assertIn("VBS 'app.Measure.StatsOn = True'", cmds)
        self.assertIn('VBS \'app.Measure.P4.ParamEngine = "Rise"\'', cmds)
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', cmds)
        self.assertIn('VBS \'app.Measure.P6.Source2 = "C2"\'', cmds)
        self.assertIn("VBS 'app.Measure.P7.View = False'", cmds)


class CaptureWritesTest(unittest.TestCase):
    def test_capture_sends_and_saves(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.rails import NAMES
        bus = SimBus(seed=5)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        for ln in links.values():
            ln.start()
            assert ln.wait_up(timeout=10)
        cfg = dict(count=1, trig_timeout_s=10, base=tempfile.mkdtemp(), prefix="pm",
                   chans={m: [(i + 1, n) for i, n in enumerate(NAMES[m])] for m in NAMES},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", html=False)
        logs = []
        cap = Capture(links, cfg, log=logs.append)
        cap.start()
        cap.th.join(timeout=120)
        sent = {m: list(links[r].dev.sent) for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        for ln in links.values():
            ln.close()
        self.assertEqual(cap.done, 1, "\n".join(logs[-8:]))
        self.assertIn('VBS \'app.Measure.P8.Source1 = "C8"\'', sent["8208HD"])
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', sent["6104B"])
        rows = list(csv.DictReader(open(os.path.join(cap.run_dir, "P量測整理.csv"), encoding="utf-8-sig")))
        self.assertEqual(len(rows), 8 + 6)
        self.assertEqual(sorted(r["CH"] for r in rows if r["參數"] == "MEAN"),
                         sorted(f"CH{i}" for i in range(1, 12)))
        rise = {r["訊號"]: r for r in rows if r["參數"] == "RISE"}
        self.assertEqual(set(rise), {"VIN", "VBUS"})
        dt = [r for r in rows if r["參數"] == "DELTA_TIME"]
        self.assertEqual([(r["CH"], r["訊號"]) for r in dt], [("CH9→CH10", "VIN → VBUS")])
        info = [f for f in os.listdir(cap.run_dir) if f.startswith("0001_")]
        j = json.load(open(os.path.join(cap.run_dir, info[0], "0001_info.json"), encoding="utf-8"))
        self.assertEqual(len(j["pmeas"]), 14)
        self.assertTrue(any("P 量測：" in x for x in logs))
        # 12-05「抓波形是以上 P 都要顯示一起抓」：每次 arm 前補 ShowMeasure；波形圖標上 P 值
        for m, ss in sent.items():
            i_show = max(i for i, x in enumerate(ss) if "ShowMeasure = True" in x)
            i_arm = max(i for i, x in enumerate(ss) if x.upper().startswith(("TRIG_MODE SINGLE", "TRMD SINGLE")))
            self.assertLess(i_show, i_arm, m)
        lab = Capture._pm_labels(j["pmeas"])
        self.assertEqual(len(lab[("8208HD", 1)]), 1)
        self.assertTrue(lab[("8208HD", 1)][0].startswith("P1 Mean "))
        self.assertEqual([x.split()[1] for x in lab[("6104B", 1)]], ["Mean", "Rise", "Δt→VBUS"])
        self.assertEqual([x.split()[1] for x in lab[("6104B", 2)]], ["Mean", "Rise"])
        self.assertTrue(os.path.getsize(os.path.join(cap.run_dir, info[0], "0001_波形.png")) > 1000)


if __name__ == "__main__":
    unittest.main()


class MeanGateTest(unittest.TestCase):
    """12-07「每個 case 抓的波形 P 都有問題，非 ARB 電壓」：Test ID 10 case 1（VIN 90 % = 2.97 V），
    整個畫面 Mean 含上電前 0 V → 2.19 V；改成只算觸發後穩定段 → ≈ 2.97 V"""

    def test_gate_divs(self):
        g = PM.mean_gate(0.01, -0.0152, "POS")                 # 實機主 8208HD：觸發在第 3.48 格
        self.assertAlmostEqual(g[0], 3.78, places=2)
        self.assertAlmostEqual(g[1], 5.78, places=2)                 # 穩態只取 2 格
        self.assertAlmostEqual(g[2][0], 0.003, places=6)        # 觸發後 3 ms 起
        g = PM.mean_gate(0.05, -0.1, "NEG")                     # 下電：左緣 → 觸發前
        self.assertAlmostEqual(g[0], 0.7, places=3)
        self.assertAlmostEqual(g[1], 2.7, places=3)
        self.assertIsNone(PM.mean_gate(0.01, 0.048, "POS"))     # 觸發點在 9.8 格 → 剩不到 0.3 格 → 整個畫面

    def test_trigger_near_right_edge(self):
        """12-08 實機 960GB_20261208_094127：輔 0.05 s/div、Delay 0.2 s（觸發點第 9 格）→ 以前 Gate 放棄、整個畫面平均
        VIN 3.3 V 算成 0.45 V，「VIN 對 ARB」全 FAIL。→ 9.3–10 格（觸發後 15–50 ms）"""
        import numpy as np
        g = PM.mean_gate(0.05, 0.2, "POS")
        self.assertEqual((g[0], g[1]), (9.3, 10.0))
        self.assertAlmostEqual(g[2][0], 0.015, places=6)
        self.assertAlmostEqual(g[2][1], 0.05, places=6)
        t = np.linspace(-0.45, 0.05, 50001)
        vin = np.where(t < -0.0153, 0.0, 3.3)                    # 實機 #5：觸發前 15 ms 上電
        self.assertAlmostEqual(float(np.mean(vin)), 0.45, delta=0.05)     # 以前：整個畫面
        sel = (t >= g[2][0]) & (t <= g[2][1])
        self.assertAlmostEqual(float(np.mean(vin[sel])), 3.3, places=6)
        g = PM.mean_gate(0.05, 0.225, "POS")                     # 第 9.5 格 → 讓開縮到 0.1 格：9.6–10
        self.assertEqual((g[0], g[1]), (9.6, 10.0))
        g = PM.mean_gate(0.05, -0.225, "NEG")                    # 下電、觸發點第 0.5 格 → 0–0.4
        self.assertEqual((g[0], g[1]), (0.0, 0.4))
        g = PM.mean_gate(0.01, 0.035, "POS")                    # 觸發在 8.5 格 → 8.8–10（夾到右緣）
        self.assertEqual(g[1], 10.0)

    def test_cmds_and_local(self):
        import numpy as np
        sl = PM.apply_gate(PM.parse(PM.fixed_rows("6104B"), "6104B", 4), PM.mean_gate(0.05, -0.1, "POS"))
        cmds = PM.setup_cmds(sl, PM.inst_max("6104B"))
        self.assertIn("VBS 'app.Measure.P1.GateStart = 3.3'", cmds)
        self.assertIn("VBS 'app.Measure.P1.GateStop = 5.3'", cmds)
        self.assertIn("VBS 'app.Measure.P4.GateStart = 0'", cmds)          # Rise 整個畫面
        t = np.linspace(-0.15, 0.35, 5001)                                   # 6104B 畫面 −150～+350 ms
        vin = np.where(t < -0.012, 0.0, 2.97)                                # 觸發前 12 ms 上電
        vin = np.where(t > 0.25, 0.0, vin)                                   # +250 ms 後又掉（實機 BUSPG 那樣）
        whole = float(vin.mean())
        self.assertLess(whole, 2.5)                                          # 舊做法：被 0 V 拉低
        v = PM.local(sl[0], {1: (t, vin)})
        self.assertAlmostEqual(v, 2.97, places=3)


class M2PurposeTest(unittest.TestCase):
    """12-07「是 M.2 為何還有 12 V」：VIN 3.3 V 的 ARB → 報告目的用 M.2 說明，不寫 12 V"""

    def test_m2(self):
        from scope_wave_saver.report import m2_purpose
        ch = {"test_id": 10, "vin": "3.3", "pct": "90/92.5/95/100/105/107.5/110"}
        t = m2_purpose(ch)
        self.assertIn("M.2", t)
        self.assertIn("3.3 V", t)
        self.assertNotIn("12 V", t)
        for tid in (3, 5, 11, 12):
            self.assertNotIn("12 V", m2_purpose(dict(ch, test_id=tid)))
        self.assertIsNone(m2_purpose(dict(ch, vin="12")))            # U.2：照 All in Test
        self.assertIsNone(m2_purpose({"vin": "3.3"}))                # 自訂 ARB（沒有 Test ID）
