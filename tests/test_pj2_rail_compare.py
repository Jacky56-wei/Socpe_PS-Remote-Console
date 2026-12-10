# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者：PJ2 rail（RT5147／TPS62826）設計對照現在只有圖 → 「PJ2 要」做成實測／spec 表格；
「spec U2 對比 EQ1」→ U.2 對 EQ1 Power IC（電壓 U2_12V 設計表、PG 串接上電順序、soft-start 範圍））
designref.rail_points（每次擷取存 info.json rail_spec）→ report.rail_spec_tables（穩態電壓、上電時序兩張表）

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_pj2_rail_compare.py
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

HAVE_TOOL = os.path.isdir(os.path.join(_TOOL, "u2core"))


def _js(seq, tid, case, label, vin="3.3", **kw):
    js = {"seq": seq, "arb": {"channels": [{"test_id": tid, "case": case, "case_label": label, "vin": vin}]}}
    js.update(kw)
    return js


def _up(**over):
    r = {"CORE": {"v": 0.781, "start_ms": 0.0, "ss_ms": 0.30}, "PHYIO": {"v": 0.91, "start_ms": 0.05, "ss_ms": 0.30},
         "DDRVPP": {"v": 1.9, "start_ms": 1.30, "ss_ms": 0.22}, "DDRIO": {"v": 1.10, "start_ms": 2.60, "ss_ms": 0.45},
         "NFCORE": {"v": 2.50, "start_ms": 2.55, "ss_ms": 0.35}, "NFIO": {"v": 1.20, "start_ms": 3.10, "ss_ms": 1.05},
         "GPIO": {"v": 1.80, "start_ms": 0.90, "ss_ms": 1.0}, "RSTn": {"v": 1.8, "start_ms": 8.30},
         "VIN": {"v": 3.3, "start_ms": -3.0, "ss_ms": 0.8}}
    r.update(over)
    return {"dir": "up", "rails": r}


def _caps(tid=4, vin="3.3"):
    down = {"dir": "down", "rails": {n: {"v": d["v"]} for n, d in _up()["rails"].items()}}
    return [_js(1, tid, 1, "Power On（t1 1 ms Ramp up）", vin, rail_spec=dict(_up(), dut="PJ2")),
            _js(2, tid, 2, "Power Off（t1 1 ms Ramp down）", vin, rail_spec=dict(down, dut="PJ2")),
            _js(3, tid, 1, "Power On（t1 1 ms Ramp up）", vin, pj2_rail=_up())]        # 0.117 開發中的舊鍵也讀


class RailPointsTest(unittest.TestCase):
    def test_from_rows(self):
        rows = [{"name": "CORE", "kind": "rail", "direction": "up", "t_lo": 1.0e-3, "rise": 0.2e-3, "v_on": 0.781},
                {"name": "DDRVPP", "kind": "rail", "direction": "up", "t_lo": 2.3e-3, "rise": 0.18e-3, "v_on": 1.9},
                {"name": "RSTn", "kind": "logic", "direction": "up", "t_on": 9.2e-3, "v_on": 1.8}]
        p = DR.rail_points(rows)
        self.assertEqual(p["CORE"], {"v": 0.781, "start_ms": 0.0, "ss_ms": 0.25})
        self.assertAlmostEqual(p["DDRVPP"]["start_ms"], (2.3 - 0.0225) - (1.0 - 0.025), places=4)   # 同 compare_rows
        self.assertAlmostEqual(p["RSTn"]["start_ms"], 9.2 - (1.0 - 0.025), places=4)               # RSTn 用邏輯門檻那一刻
        down = [dict(r, direction="down") for r in rows]
        self.assertEqual(DR.rail_points(down)["CORE"], {"v": 0.781})                                # 下電只有電壓

    def test_from_sim_waves(self):
        from scope_wave_saver import sequencing as SQ
        from scope_wave_saver.lecroy import sim_waves
        w = {}
        for m in ("8208HD", "6104B"):
            for ch, tw in sim_waves(m, t0=-8e-3, t1=10e-3, rng=np.random.default_rng(1), direction="up").items():
                w[(m, ch)] = tw
        p = DR.rail_points(SQ.analyze(w, direction="up"))
        self.assertEqual(p["CORE"]["start_ms"], 0.0)
        self.assertIn("RSTn", p)
        self.assertGreater(p["RSTn"]["start_ms"], 0.0)
        json.dumps(p)                                                                              # 存得進 info.json


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class RailTableTest(unittest.TestCase):
    def test_tid4_two_tables(self):
        tables, kp = RP.rail_spec_tables(_caps())
        self.assertEqual(len(tables), 2)
        tv, tt = tables
        self.assertIn("PJ2 rail 穩態電壓 實測／spec", tv[0])
        self.assertEqual(tv[1], RP.RAIL_V_HEAD)
        v = {r[0]: r for r in tv[2]}
        self.assertNotIn("VIN", v)                                                  # VIN 是激勵，不比
        self.assertEqual(v["CORE"][2], "0.7683／0.7800／0.7917 V")
        self.assertEqual(v["CORE"][3], "0.7810 V，3 次")                            # 上電 2 次＋下電 1 次都有電壓
        self.assertEqual(v["CORE"][4], "✓ 在 spec 內（3/3）")
        self.assertEqual(v["DDRVPP"][4], "⚠ 高於 spec（3/3）")
        self.assertIn("RT5147 LDO1", v["DDRVPP"][1])
        self.assertIn("PJ2 rail 上電時序 實測／spec", tt[0])
        self.assertEqual(tt[1], RP.RAIL_T_HEAD)
        t = {r[0]: r for r in tt[2]}
        self.assertNotIn("VIN", t)
        self.assertEqual(t["CORE"][1:4], ["0（基準）", "0.00，2 次", "基準"])           # 只用上電那 2 次
        self.assertEqual(t["CORE"][6], "✓ ≤ max（2/2）")
        self.assertEqual(t["PHYIO"][3], "✓ 差 ≤ 1 個 time slot（0.25 ms）（2/2）")
        self.assertEqual(t["DDRIO"][1], "2.25")
        self.assertEqual(t["DDRIO"][3], "⚠ 晚超過 1 個 slot（2/2）")               # 2.60 − 2.25 = 0.35 ms
        self.assertEqual(t["DDRIO"][4], "0.25（max 0.4）")
        self.assertEqual(t["DDRIO"][6], "⚠ 超過 max（2/2）")
        self.assertEqual(t["DDRVPP"][6], "Δ −2 %（設計只給一個值）")
        self.assertEqual(t["NFIO"][3], "Δ +0.10 ms（TPS62826 EN 延遲估算）")
        self.assertEqual(t["GPIO"][1:4], ["依 P_SB", "0.90，2 次", "—"])
        self.assertEqual(t["RSTn"][1], "8.25")
        self.assertEqual(t["RSTn"][3], "Δ +0.05 ms（nRESET 延遲 8 ms，DS 沒給誤差）")
        self.assertEqual(t["RSTn"][5], "—")
        self.assertEqual(kp, [("", "PJ2 rail spec 對比", "電壓 6/7 個 rail 在 spec 內、開始時間 3/4 個 rail 在 1 個 time slot 內、"
                                                         "soft-start 3/4 個 rail ≤ max（見 PJ2 rail 實測／spec 表）")])

    def test_tid10_timing_only(self):
        tables, kp = RP.rail_spec_tables(_caps(tid=10))
        self.assertEqual([x[0].split("（")[0] for x in tables], ["PJ2 rail 上電時序 實測／spec"])   # DC 已有 All in Test 表
        self.assertNotIn("電壓", kp[0][2])
        self.assertEqual(RP.rail_spec_tables([_js(1, 4, 1, "Power On")]), ([], []))

    def test_eq1_tables(self):
        """0.117（12-10「spec U2 對比 EQ1」「記得要調整給 EQ1 U.2 用」）：電壓照 U2_12V 設計表；時序看 PG 串接順序
        （CORE → DDRVPP → GPIO → DDRIO／NFIO／NFCORE／PHYIO 同時）＋ soft-start 範圍；RSTn 看最後一組之後多久"""
        vref = DR.dc_ref(dut="EQ1")["volt"]
        seq = DR.eq1_seq()

        def mid(n):
            typ, lo, hi = vref[n]
            return round((lo + hi) / 2, 4) if lo is not None and hi is not None else typ
        r = {"CORE": {"v": mid("CORE"), "start_ms": 0.0, "ss_ms": 0.95},
             "DDRVPP": {"v": mid("DDRVPP"), "start_ms": 1.20, "ss_ms": 1.122},
             "GPIO": {"v": mid("GPIO"), "start_ms": 2.50, "ss_ms": 1.10},
             "DDRIO": {"v": mid("DDRIO"), "start_ms": 3.80, "ss_ms": 1.5},
             "NFIO": {"v": mid("NFIO"), "start_ms": 3.90, "ss_ms": 1.7},
             "NFCORE": {"v": mid("NFCORE"), "start_ms": 3.85, "ss_ms": 1.7},
             "PHYIO": {"v": mid("PHYIO"), "start_ms": 0.50, "ss_ms": 2.2},          # 比 GPIO 早開始 → ⚠
             "RSTn": {"v": 1.8, "start_ms": 18.0}, "VIN": {"v": 12.0}}
        caps = [_js(k, 4, 1, "Power On", "12", rail_spec={"dut": "EQ1", "dir": "up", "rails": r}) for k in (1, 2)]
        tables, kp = RP.rail_spec_tables(caps)
        self.assertEqual(len(tables), 2)
        tv, tt = tables
        self.assertIn("EQ1 rail 穩態電壓 實測／spec", tv[0])
        v = {x[0]: x for x in tv[2]}
        self.assertEqual(v["CORE"][1], seq["source"]["CORE"])
        n_rng = sum(1 for n in v if vref[n][1] is not None and vref[n][2] is not None)
        self.assertTrue(all(v[n][4].startswith("✓") for n in v if vref[n][1] is not None and vref[n][2] is not None))
        self.assertIn("EQ1 rail 上電順序 實測／spec", tt[0])
        t = {x[0]: x for x in tt[2]}
        self.assertEqual(t["CORE"][1:4], ["0（基準）", "0.00，2 次", "基準"])
        self.assertEqual(t["DDRVPP"][1], "CORE PG 後")
        self.assertEqual(t["DDRVPP"][3], "✓ 在 CORE 之後（2/2）（距 CORE 開始 +1.20 ms，2 次）")
        self.assertEqual(t["GPIO"][1], "DDRVPP PG 後")
        self.assertEqual(t["DDRIO"][1], "GPIO PG 後（4 個同時）")
        self.assertEqual(t["PHYIO"][3], "⚠ 比 GPIO 早（2/2）（距 GPIO 開始 −2.00 ms，2 次）")
        self.assertEqual(t["CORE"][4:], ["0.86–1.02", "0.950，2 次", "✓ 在設計範圍內（2/2）"])
        self.assertEqual(t["DDRVPP"][6], "Δ +2 %（設計只給一個值）")
        self.assertTrue(t["RSTn"][1].startswith("最後一組 DC/DC 之後 ~14 ms"))
        self.assertEqual(t["RSTn"][3], "最後一組開始後 14.10 ms，2 次（設計圖標示 ~14 ms，只參考）")
        self.assertEqual(kp, [("", "EQ1 rail spec 對比", f"電壓 {n_rng}/{n_rng} 個 rail 在 spec 內、上電順序 5/6 個 rail 對、"
                                                          "soft-start 1/1 個 rail 在設計範圍內（見 EQ1 rail 實測／spec 表）")])

    def test_in_spec_tables_and_html(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        caps = _caps()
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-10 21:00:00", "test_id": 4, "arb": {"name": "Test ID 4 · Power sequence"}}, f,
                      ensure_ascii=False)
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
                w.writerow([js["seq"], 4, ch["case"], ch["case_label"], "", "主觸發", "PASS", "", ""])
        for js in caps:
            sub = os.path.join(d, f"{js['seq']:04d}_x")
            os.makedirs(sub)
            with open(os.path.join(sub, f"{js['seq']:04d}_info.json"), "w", encoding="utf-8") as f:
                json.dump(js, f, ensure_ascii=False)
        html = open(RP.build(d), encoding="utf-8").read()
        self.assertIn("PJ2 rail 穩態電壓 實測／spec", html)
        self.assertIn("PJ2 rail 上電時序 實測／spec", html)
        self.assertIn("⚠ 晚超過 1 個 slot（2/2）", html)
        self.assertIn("PJ2 rail spec 對比 電壓 6/7 個 rail 在 spec 內", html)             # 一頁式總結判定依據


if __name__ == "__main__":
    unittest.main()
