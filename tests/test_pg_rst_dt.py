# -*- coding: utf-8 -*-
"""0.134（12-15 使用者：「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」
「Brown out 要量 vin 返回時，VBus 掉電後反彈回來 3.3v 斜率」）：
BUSPG 第一次 L→H → RSTn 第一次 L→H 的 Δt（Test ID 3／4／5／10）；Test ID 12 報告列出 VBUS 回 3.3 V 斜率"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402
from scope_wave_saver import wavecheck as WC  # noqa: E402


def _step(t, t_up, hi=3.3, t_dn=None):
    y = np.where(t >= t_up, hi, 0.0)
    if t_dn is not None:
        y = np.where((t >= t_dn) & (t < t_up), 0.0, np.where(t < t_dn, hi, y))
    return y


class FirstLh(unittest.TestCase):
    t = np.linspace(-0.05, 0.05, 100001)                  # 1 µs／點

    def test_basic_and_glitch(self):
        y = _step(self.t, 0.010)
        self.assertAlmostEqual(WC.first_lh(self.t, y), 0.010, delta=2e-6)
        g = y.copy()
        g[(self.t > 0.002) & (self.t < 0.002 + 10e-6)] = 3.3      # 10 µs 毛刺不算
        self.assertAlmostEqual(WC.first_lh(self.t, g), 0.010, delta=2e-6)
        self.assertIsNone(WC.first_lh(self.t, np.full_like(self.t, 3.3)))   # 一直 H
        self.assertIsNone(WC.first_lh(self.t, np.zeros_like(self.t)))       # 一直 L

    def test_half_power_down(self):
        """Test ID 5 半掉電：一開始 H → 掉 L → 再拉 H → 取回 H 那次"""
        y = _step(self.t, 0.020, t_dn=-0.010)
        self.assertAlmostEqual(WC.first_lh(self.t, y), 0.020, delta=2e-6)

    def test_dt(self):
        r = WC.pg_rst_dt(self.t, _step(self.t, 0.004), self.t, _step(self.t, 0.0065, hi=1.8))
        self.assertAlmostEqual(r["dt_ms"], 2.5, places=2)
        self.assertAlmostEqual(r["buspg_ms"], 4.0, places=2)
        r2 = WC.pg_rst_dt(self.t, _step(self.t, 0.004), self.t, np.zeros_like(self.t))
        self.assertIsNone(r2["dt_ms"])
        self.assertIsNone(r2["rstn_ms"])


class _L:
    def __init__(self, model):
        self.model = model


class CaptureHook(unittest.TestCase):
    def _cap(self, tpl="SV10", unsync=False):
        cap = C.Capture.__new__(C.Capture)
        cap.cfg = {"arb": {"chans": [{"tpl": tpl}]}, "chans": {"8208HD": [(8, "RSTn")], "6104B": [(3, "BUSPG")]}}
        cap.links = {"master": _L("8208HD"), "slave": _L("6104B")}
        cap._arb_on = lambda: True
        cap._unsync = unsync
        cap.logs = []
        cap.log = cap.logs.append
        return cap

    def test_tids(self):
        t = np.linspace(-0.05, 0.05, 20001)
        w = {("6104B", 3): (t, _step(t, 0.001)), ("8208HD", 8): (t, _step(t, 0.004, hi=1.8))}
        for tpl in ("SV3", "SV4", "SV5", "SV10"):
            cap = self._cap(tpl)
            r = cap._pg_rst(1, w, True)
            self.assertAlmostEqual(r["dt_ms"], 3.0, places=1, msg=tpl)
            self.assertTrue(any("BUSPG L→H → RSTn L→H：Δt +3.0" in x for x in cap.logs), cap.logs)
        self.assertIsNone(self._cap("SV12")._pg_rst(1, w, True))             # brownout 不算
        nc = self._cap("SV10")
        nc._arb_on = lambda: False
        self.assertIsNone(nc._pg_rst(1, w, True))                            # 沒用 ARB（不是 Test ID）不算
        self.assertIsNone(self._cap("SV10")._pg_rst(1, w, False))            # 輔沒觸發
        self.assertIsNone(self._cap("SV10", unsync=True)._pg_rst(1, w, True))  # 兩台不同步


class ReportText(unittest.TestCase):
    def test_key_and_brownout(self):
        js = [{"pg_rst": {"dt_ms": 2.5}}, {"pg_rst": {"dt_ms": 2.7}}]
        for tid in (3, 4, 5, 10):
            self.assertIn("BUSPG↑→RSTn↑ +2.50–+2.70 ms", R._key_of(tid, "Case 1", js))
        self.assertNotIn("BUSPG↑→RSTn↑", R._key_of(12, "Case 1", js))
        bo = {"dip": True, "vbus": {"min": 2.88, "rebound": 2.91, "rise_vpms": 5.12, "rise_from": 2.89, "end": 3.27,
                                    "rise_t1090_ms": 0.06}, "buspg": {"low_ms": 14.2}}
        k = R._key_of(12, "Case 1", [{"brownout": bo}])
        self.assertIn("VBUS 回 3.3 V 斜率 5.12 V/ms", k)
        bo12 = {"dip": True, "vbus": {"base": 11.9, "rise_vpms": 20.0, "rise_from": 9.0, "end": 11.9, "rise_t1090_ms": 0.1}}
        self.assertIn("VBUS 回 12 V 斜率 20 V/ms", R._key_of(12, "Case 1", [{"brownout": bo12}]))   # U.2 EQ1
        self.assertEqual(WC.nom_v(3.27), "3.3")
        self.assertEqual(WC.nom_v(7.0), "7.0")
        self.assertEqual(WC.rise_label({}), "VBUS 回升斜率")
        for tid, txt in ((3, "BUSPG↑→RSTn↑"), (4, "BUSPG↑→RSTn↑"), (5, "BUSPG↑→RSTn↑"), (10, "BUSPG↑→RSTn↑"),
                         (12, "VBUS 回 3.3 V 斜率")):
            self.assertIn(txt, R._CRIT[tid])


if __name__ == "__main__":
    unittest.main()
