# -*- coding: utf-8 -*-
"""0.090（12-09 使用者：「ramp down VIN／VBUS fall time（SS）也要抓一張圖跟數字」）：
fall_time 量 90 %→10 %；Capture._falls 記數字＋log；fall_png 出圖；報告加兩列＋圖"""
import os
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import figs as FG  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402
from tests.test_ramp_down_vbus import _cap, _down_waves  # noqa: E402


class FallTime(unittest.TestCase):
    def test_linear_vin(self):
        t = np.linspace(-0.01, 0.01, 20001)
        y = np.clip(3.3 * (1 - (t + 0.002) / 0.004), 0, 3.3)          # 4 ms 3.3 → 0 V
        r = FG.fall_time(t, y)
        self.assertAlmostEqual(r["fall_ms"], 3.2, delta=0.02)          # 90→10 % = 0.8 × 4 ms
        self.assertLess(r["slew"], 0)
        self.assertLess(r["t90_s"], r["t10_s"])
        self.assertAlmostEqual(r["v_from"], 3.3, delta=0.01)
        self.assertAlmostEqual(r["v_to"], 0.0, delta=0.01)

    def test_rise_and_flat_rejected(self):
        t = np.linspace(0, 1, 1000)
        self.assertIn("why", FG.fall_time(t, t * 3.3))
        self.assertIn("why", FG.fall_time(t, np.full_like(t, 3.3)))

    def test_vbus_includes_plp_hold_and_stuck_floor(self):
        t, vin, vbus, rst = _down_waves(floor=0.89)
        r = FG.fall_time(t, vbus)
        self.assertAlmostEqual(r["v_to"], 0.89, delta=0.05)           # 停在主機板漏電的電壓也照實算
        self.assertGreater(r["fall_ms"], 138.0)                        # 90 % 在 PLP 撐住前、10 % 在放電後


class CaptureFalls(unittest.TestCase):
    def test_falls_logged_and_png(self):
        cap, logs = _cap()
        t, vin, vbus, rst = _down_waves()
        waves = {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("8208HD", 8): (t, rst)}
        out = cap._falls(3, waves)
        self.assertIn("vin_fall_ms", out)
        self.assertIn("vbus_fall_ms", out)
        self.assertAlmostEqual(out["vin_fall_ms"], 0.8 * 1.65, delta=0.05)
        self.assertTrue(any("fall time 90→10 %" in x and "VBUS" in x for x in logs))
        d = tempfile.mkdtemp()
        p = FG.fall_png({"VIN": (t, vin), "VBUS": (t, vbus)}, out["falls"], os.path.join(d, "f.png"), title="#3")
        self.assertTrue(os.path.getsize(p) > 2000)
        self.assertIsNone(FG.fall_png({"VIN": (t, vin)}, {"VIN": {"why": "x"}}, os.path.join(d, "g.png")))


class ReportRows(unittest.TestCase):
    def test_rows(self):
        import html as H

        def it(seq, **kw):
            return dict({"seq": seq, "means": {"VIN": 3.3}, "img": None, "how": "", "nv": "", "link": ""}, **kw)
        g = [("Case 1 t1 1.65 ms Ramp up", "up", 3.3, [it(1)]),
             ("Case 2 t1 1.65 ms Ramp down", "down", 3.3, [it(2, vin_fall=1.32, vbus_fall=1500.0)])]
        out = R._result_html(g, H.escape, lambda p: p, "Test ID 3", "3.3", "")
        self.assertIn("VIN fall 90→10 % (ms)", out)
        self.assertIn("VBUS fall 90→10 % (ms)", out)
        self.assertIn("<td>1.32</td>", out)
        self.assertIn("<td>1500</td>", out)

    def test_fig_has_fall_image(self):
        import html as H
        it = {"seq": 2, "label": "Case 2 Ramp down", "img": "/x/2.png", "fall": "/x/2f.png", "how": "", "nv": ""}
        out = R._fig(it, H.escape, lambda p: p, "Ramp down")
        self.assertIn("/x/2f.png", out)
        self.assertIn("fall time 90→10 %", out)


if __name__ == "__main__":
    unittest.main()
