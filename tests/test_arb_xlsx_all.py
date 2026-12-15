# -*- coding: utf-8 -*-
"""0.132（12-15「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」「每個 case 要在同一個 sheet」
「Test id test case 分 sheet」）：全部 Test ID 一個 Excel、每個 Test ID 一張工作表（那個 Test ID 的 case 都在同一張）
→ read_sheets 讀回 (Test ID, Case, CSV)，點跟原本一樣"""
from __future__ import annotations

import os
import tempfile
import unittest

from scope_wave_saver import tooldir

tooldir.setup()

from u2core import arbmodule as AM  # noqa: E402

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import arbxlsx as AX  # noqa: E402


def _groups(tpls=("SV5", "SV11")):
    out = []
    for tpl in tpls:
        p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
        cases = []
        for idx, no, cond, pt, dur, ed in T.case_rows(tpl, p):
            cases.append((no, cond, pt, dur, ed, AM.csv_text(T.build(tpl, p, ch=1, idx=idx),
                                                              note=os.path.splitext(T.case_csv_name(tpl, no))[0])))
        out.append((int(tpl[2:]), T.TPL_NAME.get(tpl, tpl), cases))
    return out


class ArbXlsxAllTest(unittest.TestCase):
    def test_sheet_names(self):
        self.assertEqual(AX.sheet_name(3), "Case03")
        self.assertEqual(AX.sheet_name(3, 11), "TID11_Case03")

    def test_roundtrip_all_sheet_per_tid(self):
        from openpyxl import load_workbook
        g = _groups()
        x = os.path.join(tempfile.mkdtemp(), "全部TestID_ARB.xlsx")
        AX.export_all_xlsx(x, "全部 Test ID", g)
        wb = load_workbook(x)
        self.assertEqual(wb.sheetnames, ["Test ID 5", "Test ID 11"])     # 每個 Test ID 一張
        for tid, _n, cs in g:
            ws = wb[AX.tid_sheet(tid)]
            self.assertEqual(ws.freeze_panes, "A5")
            self.assertTrue(ws.auto_filter.ref.startswith("A4:I"))
            firsts = [(ws.cell(r, 1).value, ws.cell(r, 2).value) for r in range(5, ws.max_row + 1) if ws.cell(r, 5).value == 1]
            self.assertEqual(firsts, [(tid, c[0]) for c in cs])          # 這個 Test ID 每個 case 的第一列，照 Case 順序
        got = AX.read_sheets(x)
        self.assertEqual(len(got), sum(len(c) for _t, _n, c in g))
        back = {(t, n): txt for t, n, txt in got}
        for tid, _nm, cases in g:
            tpl = f"SV{tid}"
            p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
            for k, (no, *_r, txt) in enumerate(cases):
                base = T.build(tpl, p, ch=1, idx=k)
                a, _w = AM.parse_csv(back[(tid, no)], base)
                b, _w = AM.parse_csv(txt, base)
                self.assertEqual(AM.to_udef(a), AM.to_udef(b), (tpl, no))


if __name__ == "__main__":
    unittest.main()
