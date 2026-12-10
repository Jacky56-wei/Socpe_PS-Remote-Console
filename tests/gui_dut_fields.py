# -*- coding: utf-8 -*-
"""12-07 使用者：「Dual scope 多一個案子 容量 版本輸入（跟 All in Test 一樣）爾後帶入報告內
還有沒有進溫箱的一律標 25 度室溫」
- 主視窗上方一排：型號／容量／PCBA 版本／測試人員（真的有顯示）、記住上次輸入
- 擷取後 run_info.json 有 dut_manual；報告表頭「受測裝置」帶型號／容量／PCBA 版本，「測試資訊」帶測試人員、溫度
- 沒進溫箱 → 標題「· 25 °C」、溫度「25 °C（室溫（沒進溫箱））」

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a -s "-screen 0 1920x1080x24" python -m pytest tests/gui_dut_fields.py
"""
from __future__ import annotations

import glob
import json
import os
import tempfile
import time
import unittest
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 0.119：直接 python tests/xxx.py 跑也找得到 scope_wave_saver（同 gui_wiring_report）
    sys.path.insert(0, _ROOT)


HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class DutFieldsTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = self.tmp
        self.settings = os.path.join(self.tmp, "settings.json")
        self.app = WaveSaverUI(demo=True, layout="-", settings=self.settings)
        self.app.geometry("1920x1080")
        self._spin(1.5)

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, w):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4 and w.winfo_width() > 20

    def test_fields_shown_saved_and_reported(self):
        a = self.app
        self.assertTrue(self._shown(a.dut_bar), "型號／容量／版本那排沒顯示")
        for k in ("dut_model", "dut_cap", "dut_rev", "operator"):
            self.assertTrue(self._shown(a.ent_dut[k]), f"{k} 欄位沒顯示")
        a.v["dut_model"].set("PJ2")
        a.v["dut_cap"].set("960G")
        a.v["dut_rev"].set("A1")
        a.v["operator"].set("Jacky")
        self._spin(0.3)
        a.autosave()
        d = json.load(open(self.settings, encoding="utf-8"))
        self.assertEqual((d["dut_model"], d["dut_cap"], d["dut_rev"], d["operator"]), ("PJ2", "960G", "A1", "Jacky"))
        self.assertEqual(a.dut_manual(), {"model": "PJ2", "cap": "960G", "pcba_rev": "A1", "operator": "Jacky"})
        a.v["folder"].set(self.tmp)
        a.start_capture(1)
        t0 = time.time()
        while time.time() - t0 < 60 and (a.cap is None or a.cap.th.is_alive()):
            self._spin(0.2)
        self._spin(1.0)
        runs = glob.glob(os.path.join(self.tmp, "*", "run_info.json"))
        self.assertTrue(runs, "沒有 run_info.json")
        info = json.load(open(runs[0], encoding="utf-8"))
        self.assertEqual(info["dut_manual"]["model"], "PJ2")
        from scope_wave_saver import report as R
        out = R.build(os.path.dirname(runs[0]))
        html = open(out, encoding="utf-8").read()
        self.assertIn("型號（人工輸入）", html)
        self.assertIn("PJ2", html)
        self.assertIn("容量（人工輸入）", html)
        self.assertIn("960G", html)
        self.assertIn("PCBA 版本", html)
        self.assertIn("Jacky", html)
        self.assertIn("25 °C（室溫（沒進溫箱））", html)
        self.assertIn("· 25 °C", html)


class TempOfTest(unittest.TestCase):
    def test_room_and_chamber(self):
        from scope_wave_saver import report as R
        self.assertEqual(R.temp_of({}), (25.0, "室溫（沒進溫箱）"))
        self.assertEqual(R.temp_of({"temp_c": 50}), (50.0, "SU-221 溫箱"))
        self.assertEqual(R.temp_of({"temp_c": 0}), (0.0, "SU-221 溫箱"))


if __name__ == "__main__":
    unittest.main()
