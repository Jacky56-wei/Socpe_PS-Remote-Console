# -*- coding: utf-8 -*-
"""0.100（12-10 使用者：「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）：
每個 case 一張工作表的 Excel 匯出 → 匯入 → 解析出的點表跟 N6705 CSV 一樣；改格子 → 匯入讀到新值"""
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
        AX.export_xlsx(path, "Test ID 11", cases)
        back = AX.import_xlsx(path)
        self.assertEqual(sorted(back), [c[0] for c in cases])           # 總表不讀，每個 case 一張
        for (no, *_r, txt), (idx, *_x) in zip(cases, rows):
            base = T.build("SV11", p, ch=3, idx=idx)
            a, _w = AM.parse_csv(txt, base)
            b, _w = AM.parse_csv(back[no], base)
            self.assertEqual(AM.to_udef(a), AM.to_udef(b), f"Case {no}")

    def test_edit_cell_and_names(self):
        from openpyxl import load_workbook
        p, rows, cases = self._cases()
        path = os.path.join(tempfile.mkdtemp(), "a.xlsx")
        AX.export_xlsx(path, "Test ID 11", cases)
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames[0], "總表")
        self.assertEqual(wb.sheetnames[1], "Case01")
        ws = wb["Case01"]
        r0 = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "VALUE")
        self.assertIsInstance(ws.cell(r0 + 1, 1).value, (int, float))     # 數字存成數字
        ws.cell(r0 + 1, 1).value = 1.234
        wb.save(path)
        a, _w = AM.parse_csv(AX.import_xlsx(path)[1], T.build("SV11", p, ch=3, idx=0))
        self.assertAlmostEqual(AM.to_udef(a)[0][0], 1.234)


if __name__ == "__main__":
    unittest.main()
