# -*- coding: utf-8 -*-
"""0.132（12-15 使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」）：
全部 Test ID 一個 Excel（總表＋每個 case 一張工作表 TIDnn_CaseNN）→ read_sheets 讀回 (Test ID, Case, CSV)；
舊的單一 Test ID 檔（CaseNN）照樣讀得到（Test ID = None）"""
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

    def test_roundtrip_all(self):
        from openpyxl import load_workbook
        g = _groups()
        x = os.path.join(tempfile.mkdtemp(), "全部TestID_ARB.xlsx")
        AX.export_all_xlsx(x, "全部 Test ID", g)
        wb = load_workbook(x)
        n = sum(len(c) for _t, _n, c in g)
        self.assertEqual(wb.sheetnames[0], "總表")
        self.assertEqual(len(wb.sheetnames), n + 1)
        self.assertIn("TID5_Case01", wb.sheetnames)
        self.assertIn("TID11_Case06", wb.sheetnames)
        ws = wb["總表"]
        self.assertEqual([c.value for c in ws[4]][:3], ["Test ID", "名稱", "Case"])
        self.assertEqual(ws.cell(5, 8).value, "TID5_Case01")
        self.assertEqual(ws.cell(5, 8).hyperlink.location, "'TID5_Case01'!A1")     # 活頁簿內連結
        got = {(t, no): txt for t, no, txt in AX.read_sheets(x)}
        self.assertEqual(len(got), n)
        for tid, _nm, cases in g:
            tpl = f"SV{tid}"
            p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
            for k, (no, *_r, txt) in enumerate(cases):
                base = T.build(tpl, p, ch=1, idx=k)
                a, _w = AM.parse_csv(got[(tid, no)], base)
                b, _w = AM.parse_csv(txt, base)
                self.assertEqual(AM.to_udef(a), AM.to_udef(b), (tpl, no))
        # 改 TID11_Case02 第一個點 → 讀回新值
        ws = wb["TID11_Case02"]
        r0 = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "VALUE")
        ws.cell(r0 + 1, 1).value = 1.234
        wb.save(x)
        got = {(t, no): txt for t, no, txt in AX.read_sheets(x)}
        p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV11"]}
        c, _w = AM.parse_csv(got[(11, 2)], T.build("SV11", p, ch=1, idx=1))
        self.assertAlmostEqual(AM.to_udef(c)[0][0], 1.234)

    def test_old_single_tid_file(self):
        g = _groups(("SV11",))
        x = os.path.join(tempfile.mkdtemp(), "TestID11_ARB.xlsx")
        AX.export_xlsx(x, "Test ID 11", g[0][2])
        rows = AX.read_sheets(x)
        self.assertEqual({t for t, _n, _x in rows}, {None})
        self.assertEqual(sorted(n for _t, n, _x in rows), [c[0] for c in g[0][2]])
        self.assertEqual(AX.import_xlsx(x)[1], rows[0][2])          # 舊介面照舊


if __name__ == "__main__":
    unittest.main()
