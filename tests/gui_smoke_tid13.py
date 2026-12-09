# -*- coding: utf-8 -*-
"""0.091：② 多一顆「Test ID 13 PWRDIS」，選了 case 表 8 列（PWRDIS-1～8）、接線／觸發提醒有顯示、觸發斜率 Falling；排程吃 13×n"""
from __future__ import annotations

import os
import tempfile
import unittest

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class Tid13GuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except (SystemExit, ImportError) as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.update()

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _shown(self, w):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4

    def test_button_cases_hint(self):
        a = self.app
        b = a.arb_tpl_btns["SV13"]
        self.assertTrue(self._shown(b))
        self.assertIn("PWRDIS", b.cget("text"))
        a._pick_tpl("SV13")
        import time
        t0 = time.time()
        while time.time() - t0 < 3 and len(a.tv_case.get_children()) != 8:
            a.update()
            time.sleep(0.05)
        self.assertEqual(len(a.tv_case.get_children()), 8)
        hint = [w for w in a.arb_par.winfo_children() if "主機板 M.2 槽電" in str(w.cget("text") if "text" in w.keys() else "")]
        self.assertEqual(len(hint), 1)
        self.assertTrue(self._shown(hint[0]))
        if not getattr(a, "_trig_slope_user", False):
            self.assertEqual(a.v["trig_slope"].get(), "NEG")
        self.assertEqual(a._sched_parse("13×2, 10"), [("SV13", 2), ("SV10", 1)])


if __name__ == "__main__":
    unittest.main()
