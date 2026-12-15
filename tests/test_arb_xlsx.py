# -*- coding: utf-8 -*-
"""0.100（12-10「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）→ 0.132（12-15「每個 case 要在同一個 sheet」
「Test id test case 分 sheet」）：每個 Test ID 一張工作表、那個 Test ID 的所有 case 在同一張（一列一個點）→ 匯入 → 解析出的點表跟 N6705 CSV 一樣；改格子 → 匯入讀到新值；
插入的列 Test ID／Case 留空 = 上一列的 case；舊格式（每個 case 一張工作表）照樣能讀"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from u2core import arbmodule as AM  # noqa: E402

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import arbxlsx as AX  # noqa: E402


class ArbXlsxTest(unittest.TestCase):
    def _cases(self, tpl="SV11"):
        p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
        rows = T.case_rows(tpl, p)
        out = []
        for idx, no, cond, pt, dur, ed in rows:
            out.append((no, cond, pt, dur, ed, AM.csv_text(T.build(tpl, p, ch=3, idx=idx),
                                                          note=os.path.splitext(T.case_csv_name(tpl, no))[0])))
        return p, rows, out

    def test_roundtrip_same_points(self):
        p, rows, cases = self._cases()
        self.assertGreater(len(cases), 1)
        path = os.path.join(tempfile.mkdtemp(), "TestID11_ARB.xlsx")
        AX.export_xlsx(path, "Test ID 11", cases, tid=11)
        got = AX.read_sheets(path)
        self.assertEqual([(t, n) for t, n, _x in got], [(11, c[0]) for c in cases])
        back = AX.import_xlsx(path)
        for (no, *_r, txt), (idx, *_x) in zip(cases, rows):
            base = T.build("SV11", p, ch=3, idx=idx)
            a, _w = AM.parse_csv(txt, base)
            b, _w = AM.parse_csv(back[no], base)
            self.assertEqual(AM.to_udef(a), AM.to_udef(b), f"Case {no}")

    def test_one_sheet_edit_and_insert(self):
        from openpyxl import load_workbook
        p, rows, cases = self._cases()
        path = os.path.join(tempfile.mkdtemp(), "a.xlsx")
        AX.export_xlsx(path, "Test ID 11", cases, tid=11)
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames, ["Test ID 11"])                     # 這個 Test ID 的所有 case 同一張
        ws = wb["Test ID 11"]
        self.assertEqual([c.value for c in ws[4]], AX.HEAD)
        n_pts = sum(len(AX.steps_of(c[5])) for c in cases)
        self.assertEqual(ws.max_row - 4, n_pts)                             # 一列一個點
        r1 = 5                                                              # Case 1 第一個點
        self.assertEqual((ws.cell(r1, 1).value, ws.cell(r1, 2).value, ws.cell(r1, 5).value), (11, 1, 1))
        self.assertIsInstance(ws.cell(r1, 6).value, (int, float))           # 數字存成數字
        ws.cell(r1, 6).value = 1.234
        # Case 1 最後面插一列（Test ID／Case 留空 = 跟上一列同一個 case）
        last1 = max(r for r in range(5, ws.max_row + 1) if ws.cell(r, 2).value in (1, None) and
                    all(ws.cell(k, 2).value in (1, None) for k in range(5, r + 1)))
        ws.insert_rows(last1 + 1)
        ws.cell(last1 + 1, 6).value = 0.5
        ws.cell(last1 + 1, 7).value = "3 ms"                                # 可帶單位
        wb.save(path)
        a, _w = AM.parse_csv(AX.import_xlsx(path)[1], T.build("SV11", p, ch=3, idx=0))
        u = AM.to_udef(a)
        self.assertAlmostEqual(u[0][0], 1.234)
        self.assertAlmostEqual(u[-1][0], 0.5)
        self.assertAlmostEqual(u[-1][1], 0.003)
        b, _w = AM.parse_csv(AX.import_xlsx(path)[2], T.build("SV11", p, ch=3, idx=1))
        self.assertEqual(AM.to_udef(b), AM.to_udef(AM.parse_csv(cases[1][5], T.build("SV11", p, ch=3, idx=1))[0]))
        # Test ID 欄整個清掉 → 用工作表名稱「Test ID 11」
        wb = load_workbook(path)
        ws = wb["Test ID 11"]
        for r in range(5, ws.max_row + 1):
            ws.cell(r, 1).value = None
        wb.save(path)
        self.assertEqual({t for t, _n, _x in AX.read_sheets(path)}, {11})

    def test_old_format_still_reads(self):
        """0.100 每個 case 一張工作表（Case01…）、0.132 TID11_Case01…"""
        from openpyxl import Workbook
        p, rows, cases = self._cases()
        path = os.path.join(tempfile.mkdtemp(), "old.xlsx")
        wb = Workbook()
        wb.active.title = "總表"
        for nm, txt in (("Case01", cases[0][5]), ("TID11_Case02", cases[1][5])):
            sh = wb.create_sheet(nm)
            for ln in txt.splitlines():
                sh.append([AX._num(c) for c in ln.split(",")] if "," in ln else [ln])
        wb.save(path)
        got = {(t, n): x for t, n, x in AX.read_sheets(path)}
        self.assertEqual(sorted(got, key=lambda k: k[1]), [(None, 1), (11, 2)])
        a, _w = AM.parse_csv(got[(None, 1)], T.build("SV11", p, ch=3, idx=0))
        b, _w = AM.parse_csv(cases[0][5], T.build("SV11", p, ch=3, idx=0))
        self.assertEqual(AM.to_udef(a), AM.to_udef(b))


if __name__ == "__main__":
    unittest.main()
