# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「每個 loop 測 3 次，report 是用疊圖嗎？」→「3 張並排：波形總表每格放 3 張小圖」"""
import html as H
import os
import sys
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import report as R  # noqa: E402


def _it(seq, lab="Case 1"):
    return {"seq": seq, "label": lab, "img": f"/x/{seq}.png", "how": "主觸發", "nv": "OK", "zoom": None}


class Grid(unittest.TestCase):
    def test_wave_grid_three_tries(self):
        g = [("85 %", "VIN = 2.805 V（85 %）", 2.805, [_it(1), _it(11), _it(21)]),
             ("90 %", "VIN = 2.97 V（90 %）", 2.97, [_it(2), _it(12), _it(22)])]
        out = R._wave_grid(g, H.escape, lambda p: p)
        for s in (1, 11, 21, 2, 12, 22):
            self.assertIn(f"/x/{s}.png", out)
        self.assertIn("每次擷取並排", out)
        self.assertIn("display:flex", out)
        self.assertIn("第 3 次", out)

    def test_wave_grid_single_unchanged(self):
        g = [("85 %", "VIN = 2.805 V（85 %）", 2.805, [_it(1)])]
        out = R._wave_grid(g, H.escape, lambda p: p)
        self.assertNotIn("display:flex", out)
        self.assertIn("/x/1.png", out)

    def test_ramp_three_tries(self):
        ramp = {1.65: {"up": [_it(1, "t1 1.65 ms Ramp up"), _it(27, "t1 1.65 ms Ramp up"), _it(53, "t1 1.65 ms Ramp up")],
                       "down": [_it(2, "t1 1.65 ms Ramp down"), _it(28, "t1 1.65 ms Ramp down"), _it(54, "t1 1.65 ms Ramp down")]}}
        out = R._ramp_wave_grid(ramp, H.escape, lambda p: p)
        for s in (1, 27, 53, 2, 28, 54):
            self.assertIn(f"/x/{s}.png", out)
        self.assertIn("rowspan='2'", out)
        self.assertIn("Power Off（Ramp down）", out)

    def test_ramp_single_unchanged(self):
        ramp = {1.65: {"up": [_it(1, "t1 1.65 ms Ramp up")], "down": [_it(2, "t1 1.65 ms Ramp down")]}}
        out = R._ramp_wave_grid(ramp, H.escape, lambda p: p)
        self.assertNotIn("display:flex", out)


if __name__ == "__main__":
    unittest.main()
