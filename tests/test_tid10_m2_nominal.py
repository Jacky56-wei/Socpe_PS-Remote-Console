# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「Test ID 10 · 25 °C report 有些不合理」（PJ2 M.2 實機 960GB_20261208_083355）
1. Rail 時序整理 VIN／VBUS／IBUS／BUSPG／DDRVPP／PHYIO 整列空白、Δt 寫「參考」：標稱用了 U.2 的 VNOM（VIN 12、DDRVPP 2.5、
   PHYIO 1.2、BUSPG 3.3），M.2 永遠到不了 90 % → 改照 DUT 設計表（rails.vnom_for）
2. IO 結果摘要「VIN 對 ARB」整欄 N/A → 用 VIN P Mean 對這個準位的 ARB 電壓（±5 %）
3. 「到正常輸出」PHYIO 每個準位都未到：等距抽點帶高頻雜訊 → 分段平均"""
import os
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402
from scope_wave_saver import sequencing as SQ  # noqa: E402
from scope_wave_saver.rails import VNOM, vnom_for  # noqa: E402


class Nominal(unittest.TestCase):
    def test_pj2(self):
        v = vnom_for("3.3")
        self.assertEqual((v["VIN"], v["VBUS"]), (3.3, 3.3))
        self.assertAlmostEqual(v["DDRVPP"], 1.8)
        self.assertAlmostEqual(v["PHYIO"], 0.91)
        self.assertAlmostEqual(v["CORE"], 0.78)
        self.assertEqual(vnom_for("3.3", 2.805)["VIN"], 2.805)          # Test ID 10 85 % 準位
        self.assertEqual(vnom_for(None), VNOM)

    def test_eq1(self):
        v = vnom_for("12")
        self.assertEqual(v["VIN"], 12.0)
        self.assertAlmostEqual(v["DDRVPP"], 2.5)

    def test_rails_reach_90pct(self):
        """實機 PJ2 穩態（P Mean）都要過 90 % 門檻 → Rise time 算得出來"""
        rails = {r["name"]: r for r in SQ.default_rails(vnom_for("3.3"))}
        meas = {"VIN": 3.2941, "VBUS": 3.2545, "BUSPG": 1.798, "DDRVPP": 1.7668, "PHYIO": 0.9211}
        for nm, v in meas.items():
            r = rails[nm]
            thr = r["logic_v"] if r["logic_v"] else r["nom"] * r["hi_pct"] / 100
            self.assertLess(thr, v, nm)
        old = {r["name"]: r for r in SQ.default_rails()}
        self.assertGreater(old["DDRVPP"]["nom"] * 0.9, meas["DDRVPP"])   # 舊的（U.2）到不了 → 空白的原因

    def test_capture_vnom_uses_case_level(self):
        from scope_wave_saver import arbtpl as T
        cap = C.Capture.__new__(C.Capture)
        p = {"vin": "3.3", "pct": "85/100", "dwell": "3s"}
        cap.cfg = {"arb": {"chans": [{"tpl": "SV10", "p": p, "ch": 1}], "sweep_mode": "each", "cases": []}}
        labs = [c["label"] for c in T.tid_cases("SV10", p)]
        seq = labs.index(next(x for x in labs if x.startswith("85"))) + 1
        self.assertAlmostEqual(cap._vnom(seq)["VIN"], 2.805, places=3)
        self.assertAlmostEqual(cap._vnom()["VIN"], 3.3)


class VinVsArb(unittest.TestCase):
    def test_level(self):
        r = R._vin_vs_arb({"VIN": 3.2941}, 3.3)
        self.assertEqual(r["verdict"], "PASS")
        self.assertIn("ARB 3.3 V", r["summary"])
        self.assertEqual(R._vin_vs_arb({"VIN": 2.5}, 3.3)["verdict"], "FAIL")
        self.assertEqual(R._vin_vs_arb({}, 3.3)["verdict"], "N/A")


class BlockMean(unittest.TestCase):
    def test_noise_averaged(self):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "0001_100000")
        os.makedirs(f)
        rng = np.random.default_rng(1)
        n = 200000
        y = np.where(np.arange(n) < n // 4, 0.0, 0.921) + rng.normal(0, 0.012, n)   # PHYIO 0.921 V ＋ 12 mV rms 雜訊
        np.savetxt(os.path.join(f, "0001_主_8208HD_C5_PHYIO.csv"), np.c_[np.arange(n) * 1e-6, y], delimiter=",",
                   header="t,v", comments="")
        (role, ch, nm, ys), = R._case_waves(d, 1)
        self.assertEqual((role, ch, nm, len(ys)), ("主", 5, "PHYIO", R.IO_MAX_PTS))
        tail = ys[len(ys) // 2:]
        raw = y[len(y) // 2:]
        self.assertGreater(np.ptp(raw), 0.08)                                # 原始：雜訊撐破 ±13.7 mV 的設計範圍
        self.assertLess(np.std(tail), np.std(raw) / 5)                       # 分段平均後雜訊小很多
        inside = (tail > 0.8963) & (tail < 0.9236)
        run = best = 0
        for ok in inside:
            run = run + 1 if ok else 0
            best = max(best, run)
        self.assertGreaterEqual(best, 50)                                    # reach 要連續 50 點落在範圍內


if __name__ == "__main__":
    unittest.main()
