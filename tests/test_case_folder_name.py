# -*- coding: utf-8 -*-
"""12-09 使用者：「輸出結果資料夾可以有 test case 編號嗎 不要用時間」
→ 每次擷取資料夾 0001_Case01（循環多輪加 _第2輪）；沒有 ARB case → 0001_擷取；序號照舊放最前面"""
from __future__ import annotations

import unittest

from scope_wave_saver import capture as C


def cap(count, case_of):
    c = C.Capture.__new__(C.Capture)
    c.cfg = {"count": count}
    c._case_of = case_of
    return c


class FolderNameTest(unittest.TestCase):
    def test_case_no_single_round(self):
        c = cap(10, lambda seq: {"case_idx": seq - 1, "case_no": seq, "round": 1, "n_case": 10})
        self.assertEqual(c._seq_folder(1), "0001_Case01")
        self.assertEqual(c._seq_folder(10), "0010_Case10")

    def test_loops_add_round(self):
        c = cap(30, lambda seq: {"case_idx": (seq - 1) % 10, "case_no": (seq - 1) % 10 + 1,
                                 "round": (seq - 1) // 10 + 1, "n_case": 10})
        self.assertEqual(c._seq_folder(1), "0001_Case01_第1輪")
        self.assertEqual(c._seq_folder(11), "0011_Case01_第2輪")
        self.assertEqual(c._seq_folder(30), "0030_Case10_第3輪")

    def test_no_arb_case(self):
        c = cap(5, lambda seq: {})
        self.assertEqual(c._seq_folder(3), "0003_擷取")          # 報告用 0003_* 找得到

    def test_no_time_in_name(self):
        import re
        c = cap(26, lambda seq: {"case_no": 26, "round": 1, "n_case": 26})
        self.assertIsNone(re.search(r"_\d{6}$", c._seq_folder(26)))


if __name__ == "__main__":
    unittest.main()
