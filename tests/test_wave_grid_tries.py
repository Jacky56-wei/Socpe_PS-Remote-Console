# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「每個 loop 測 3 次」→ 3 張並排；
12-09 使用者：「多圈以上排版方式不要用累加呈現」→ 選「每圈分開一段」：第 k 圈各一段，每段照單圈排法"""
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
        self.assertNotIn("display:flex", out)                      # 不再並排累加
        for k in (1, 2, 3):
            self.assertIn(f"Test Result Waveform — 第 {k} 圈", out)
        a, b, c = (out.index(f"第 {k} 圈") for k in (1, 2, 3))
        self.assertTrue(a < out.index("/x/1.png") < out.index("/x/2.png") < b)      # 第 1 圈：case 85 %、90 %
        self.assertTrue(b < out.index("/x/11.png") < out.index("/x/12.png") < c)
        self.assertGreater(out.index("/x/21.png"), c)

    def test_uneven_loops(self):
        g = [("85 %", "A", 2.805, [_it(1), _it(11)]), ("90 %", "B", 2.97, [_it(2)])]   # 第 2 圈 90 % 沒跑到
        out = R._wave_grid(g, H.escape, lambda p: p)
        self.assertGreater(out.index("/x/11.png"), out.index("第 2 圈"))
        self.assertEqual(out.count("/x/2.png"), 1)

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
        self.assertNotIn("display:flex", out)
        self.assertEqual(out.count("<h2>Test Result Waveform — 第"), 3)
        b = out.index("第 2 圈")
        self.assertTrue(out.index("/x/1.png") < out.index("/x/2.png") < b < out.index("/x/27.png") < out.index("/x/28.png"))
        self.assertIn("<th>Power On（Ramp up）</th><th>Power Off（Ramp down）</th>", out)   # 每圈照單圈排法

    def test_ramp_single_unchanged(self):
        ramp = {1.65: {"up": [_it(1, "t1 1.65 ms Ramp up")], "down": [_it(2, "t1 1.65 ms Ramp down")]}}
        out = R._ramp_wave_grid(ramp, H.escape, lambda p: p)
        self.assertNotIn("display:flex", out)


if __name__ == "__main__":
    unittest.main()
