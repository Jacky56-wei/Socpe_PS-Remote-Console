# -*- coding: utf-8 -*-
"""12-08 使用者「HTML 一頁式總結 test case result 能否簡化」→「全部 case 一張表」：
report.case_summary：每個 case 一列，循環多次合成一列（結果取最差、認碟列出每次）。
12-10 擁有者「pm/rd/dqa 都會看，要一目了然」「全改」→ 欄位改成 Case／條件／結果／N 輪認碟（每輪一個符號 ✓✗!—）／
PCIe link（每輪一樣寫一次、不一樣照輪次）／關鍵實測（0.119 更新測試期望值，跟現行版面一致）"""
from __future__ import annotations

import unittest

from scope_wave_saver import report as R

T_HEAD = ["序號", "Test ID", "Case", "條件", "Point", "觸發", "PC recognition", "Notes", "資料夾"]
S_HEAD = ["序號", "NVMe Link", "NVMe 判定", "NVMe 速度", "NVMe 寬度"]


def t(seq, case, cond, pcr, trig="主觸發", note=""):
    return [str(seq), "Test ID 10", str(case), cond, "", trig, pcr, note, ""]


def s(seq, j, sp="Gen5", wd="x4"):
    return [str(seq), "32GT/s x4" if j == "OK" else "", j, sp if j == "OK" else "", wd if j == "OK" else ""]


def col_of(head):
    idx = {h: i for i, h in enumerate(head)}
    return lambda r, k: r[idx[k]] if k in idx and idx[k] < len(r) else ""


class CaseSummaryTest(unittest.TestCase):
    def test_loops_merge(self):
        t_rows = [t(1, 1, "85 % = 2.805 V", "FAIL"), t(2, 5, "100 % = 3.3 V", "PASS"),
                  t(3, 1, "85 % = 2.805 V", "FAIL"), t(4, 5, "100 % = 3.3 V", "PASS"),
                  t(5, 1, "85 % = 2.805 V", "PASS"), t(6, 5, "100 % = 3.3 V", "FAIL")]
        s_rows = [s(1, "掉盤"), s(2, "OK"), s(3, "掉盤"), s(4, "OK"), s(5, "OK"), s(6, "掉盤")]
        sc = R.case_summary(T_HEAD, t_rows, s_rows, col_of(S_HEAD))
        self.assertEqual(sc["head"], ["Case", "條件", "結果", "3 輪認碟", "PCIe link", "關鍵實測（3 輪範圍）"])
        self.assertEqual(sc["verdict_col"], 2)
        self.assertEqual(sc["rows"][0], ["1", "85 % = 2.805 V", "FAIL", "✗✗✓", "掉碟／掉碟／Gen5 x4", "—"])
        self.assertEqual(sc["rows"][1], ["5", "100 % = 3.3 V", "FAIL", "✓✓✗", "Gen5 x4／Gen5 x4／掉碟", "—"])
        self.assertEqual(sc["row_cls"], ["fail", "fail"])

    def test_every_try_listed(self):
        # 12-08 使用者「認碟結果也要都有」→ 每一次都列出來，不合併成 ×3
        t_rows = [t(i, 4, "95 % = 3.135 V", "PASS") for i in (1, 2, 3)]
        s_rows = [s(i, "OK") for i in (1, 2, 3)]
        sc = R.case_summary(T_HEAD, t_rows, s_rows, col_of(S_HEAD))
        self.assertEqual(sc["rows"], [["4", "95 % = 3.135 V", "PASS", "✓✓✓", "Gen5 x4", "—"]])   # 每輪一個符號；link 一樣寫一次
        one = R.case_summary(T_HEAD, t_rows[:1], s_rows[:1], col_of(S_HEAD))
        self.assertEqual(one["head"][3], "認碟")
        self.assertEqual(one["rows"][0][3:5], ["✓", "Gen5 x4"])

    def test_record_and_not_run(self):
        t_rows = [t(1, 2, "t1 1.65 ms Ramp down", "記錄"), ["", "Test ID 11", "7", "t 127.18 s", "", "未執行", "N/A", "", ""]]
        sc = R.case_summary(T_HEAD, t_rows, [s(1, "OK")], col_of(S_HEAD))
        self.assertEqual(sc["rows"][0][2], "記錄")
        self.assertEqual(sc["rows"][1], ["7", "t 127.18 s", "N/A", "—", "—", "—"])          # 未執行：符號／link 都是 —

    def test_empty(self):
        self.assertIsNone(R.case_summary(T_HEAD, [], [], col_of(S_HEAD)))


if __name__ == "__main__":
    unittest.main()
