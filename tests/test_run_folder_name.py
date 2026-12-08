# -*- coding: utf-8 -*-
"""12-09 使用者：「主資料夾名稱：Test ID sv item_日期」
→ capture.run_name：TestID10_Voltage margin_20261209；溫度點 …_25C_日期；只擷取 → 擷取_日期；同名 → _2"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import unittest

from scope_wave_saver import capture as C

D = dt.date(2026, 12, 9)


def cfg(tpl=None, **kw):
    c = dict(kw)
    if tpl:
        c["arb"] = {"chans": [{"tpl": tpl, "ch": 1, "p": {}}]}
    return c


class RunNameTest(unittest.TestCase):
    def test_test_ids(self):
        self.assertEqual(C.run_name(cfg("SV10"), D), "TestID10_Voltage margin_20261209")
        self.assertEqual(C.run_name(cfg("SV3"), D), "TestID3_Voltage ramp_20261209")
        self.assertEqual(C.run_name(cfg("SV11"), D), "TestID11_Instant ON-OFF_20261209")   # / 不能當檔名
        self.assertEqual(C.run_name(cfg("SV12"), D), "TestID12_Brownout_20261209")

    def test_temp(self):
        self.assertEqual(C.run_name(cfg("SV10", temp_c=25.0), D), "TestID10_Voltage margin_25C_20261209")
        self.assertEqual(C.run_name(cfg("SV10", temp_c=0), D), "TestID10_Voltage margin_0C_20261209")

    def test_no_arb_and_custom(self):
        self.assertEqual(C.run_name(cfg(None, prefix="960GB"), D), "擷取_20261209")       # 前綴不再用在主資料夾
        self.assertEqual(C.run_name(cfg("NONE"), D), "擷取_20261209")
        self.assertTrue(C.run_name(cfg("CUSTOM"), D).startswith("自訂 ARB"))
        for bad in '<>:"/\\|?*':
            self.assertNotIn(bad, C.run_name(cfg("RAMP"), D))

    def test_unique(self):
        base = tempfile.mkdtemp()
        n = "TestID10_Voltage margin_20261209"
        p1 = C.unique_dir(base, n)
        self.assertEqual(os.path.basename(p1), n)
        os.makedirs(p1)
        p2 = C.unique_dir(base, n)
        self.assertEqual(os.path.basename(p2), n + "_2")
        os.makedirs(p2)
        self.assertEqual(os.path.basename(C.unique_dir(base, n)), n + "_3")


if __name__ == "__main__":
    unittest.main()
