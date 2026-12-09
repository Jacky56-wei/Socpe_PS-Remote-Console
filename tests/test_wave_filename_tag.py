# -*- coding: utf-8 -*-
"""0.099（12-10 使用者：「主輔機每個 case 波形檔名可以有 test id、test case、loop 檔名嗎？」）：
報告讀 .trc／CSV 時，新檔名（0001_TID10_Case01_Loop1_主_…）和舊檔名（0001_主_…）都讀得到"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import report as R  # noqa: E402


class CaseWavesNameTest(unittest.TestCase):
    def _mk(self, names):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "0001_Case01")
        os.makedirs(f)
        for n in names:
            np.savetxt(os.path.join(f, n), np.c_[np.arange(10) * 1e-6, np.ones(10)], delimiter=",",
                       header="time_s,V", comments="")
        return d

    def test_new_and_old_names(self):
        for names, exp in ((["0001_TID10_Case01_Loop1_主_8208HD_C8_RSTn.csv", "0001_TID10_Case01_Loop2_輔_6104B_C1_VIN.csv"],
                            {("主", 8, "RSTn"), ("輔", 1, "VIN")}),
                           (["0001_Case03_Loop1_輔_6104B_C2_VBUS.csv"], {("輔", 2, "VBUS")}),
                           (["0001_主_8208HD_C1_CORE.csv"], {("主", 1, "CORE")})):
            got = {(r, c, n) for r, c, n, _y in R._case_waves(self._mk(names), 1)}
            self.assertEqual(got, exp)


    def test_png_new_and_old(self):
        d = tempfile.mkdtemp()
        for n in ("0001_TID10_Case01_Loop2_畫面_上下.png", "0002_波形_合併.png", "0010_TID10_Case01_Loop1_畫面_上下.png"):
            open(os.path.join(d, n), "wb").write(b"png")
        self.assertTrue(R._seq_png(d, 1, "畫面_上下.png").endswith("0001_TID10_Case01_Loop2_畫面_上下.png"))
        self.assertTrue(R._seq_png(d, 2, "波形_合併.png").endswith("0002_波形_合併.png"))
        self.assertIsNone(R._seq_png(d, 1, "波形_合併.png"))
        self.assertIsNone(R._seq_png(None, 1, "畫面_上下.png"))


if __name__ == "__main__":
    unittest.main()
