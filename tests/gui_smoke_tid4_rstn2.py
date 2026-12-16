# -*- coding: utf-8 -*-
"""0.141：② Test ID 4 多一個欄位「第二張 RSTn ↓ 時基（ms/div，空白＝不加）」（預設 2），case 表多一列
「Power Off 第二張（RSTn ↓ 觸發、2 ms/div）」；欄位清空 → case 表回到 2 列。欄位、case 列都要真的顯示（1920×1080）"""
from __future__ import annotations

import os
import tempfile
import time
import unittest

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"
LABEL = "第二張 RSTn ↓ 時基（ms/div，空白＝不加）"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class Tid4Rstn2GuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except (SystemExit, ImportError) as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.geometry("1920x1080+0+0")
        self.app.update()

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _shown(self, w):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4

    def _rows(self, n):
        a = self.app
        t0 = time.time()
        while time.time() - t0 < 3 and len(a.tv_case.get_children()) != n:
            a.update()
            time.sleep(0.05)
        return [a.tv_case.item(i, "values") for i in a.tv_case.get_children()]

    def test_field_and_case_row(self):
        a = self.app
        a._pick_tpl("SV4")
        rows = self._rows(3)
        self.assertEqual(len(rows), 3, rows)
        self.assertTrue(any("Power Off 第二張（RSTn ↓ 觸發、2 ms/div）" in " ".join(map(str, r)) for r in rows), rows)
        kids = a.arb_par.winfo_children()
        lb = [w for w in kids if w.winfo_class() == "TLabel" and str(w.cget("text")) == LABEL]
        self.assertEqual(len(lb), 1)
        self.assertTrue(self._shown(lb[0]))
        ent = [w for w in kids if w.winfo_class() == "TEntry" and str(w.cget("textvariable")) == str(a.v["arb_SV4_rstn2"])]
        self.assertEqual(len(ent), 1)
        self.assertTrue(self._shown(ent[0]))
        self.assertGreater(ent[0].winfo_width(), 30)
        self.assertEqual(a.v["arb_SV4_rstn2"].get(), "2")
        print(f"[gui] 欄位 {LABEL}：mapped={lb[0].winfo_ismapped()} h={lb[0].winfo_height()}；"
              f"輸入框 w={ent[0].winfo_width()} h={ent[0].winfo_height()}；case 表 {len(rows)} 列")
        a.v["arb_SV4_rstn2"].set("")
        a.update()
        rows = self._rows(2)
        self.assertEqual(len(rows), 2, rows)
        a.v["arb_SV4_rstn2"].set("1")
        a.update()
        rows = self._rows(3)
        self.assertTrue(any("1 ms/div" in " ".join(map(str, r)) for r in rows), rows)


if __name__ == "__main__":
    unittest.main()
