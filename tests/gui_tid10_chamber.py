# -*- coding: utf-8 -*-
"""12-07 使用者：「在 DC margin 加入 SU-221 0/25/50 degree 控制，會量三種溫度下的 DC margin」
0.143 起溫箱在 ⑤ 溫度環境卡（所有 Test ID 共用，預設 0/25/38/50）；勾「用溫箱自動設溫」＋溫箱（模擬）連著 →
每個溫度點設溫、到溫才跑全部 case，每個溫度一個資料夾、一份報告（標題帶溫度），跑完溫箱轉待機。

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a python -m pytest tests/gui_tid10_chamber.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import tempfile
import time
import unittest
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 0.119：直接 python tests/xxx.py 跑也找得到 scope_wave_saver（同 gui_wiring_report）
    sys.path.insert(0, _ROOT)


HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class Tid10ChamberTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = self.tmp                         # shared.json（溫箱設定）放暫存
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.geometry("1920x1080")
        self._spin(1.5)

    def tearDown(self):
        try:
            from u2core import chamberpanel as CP
            CP.disconnect(self.app._chamS())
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

    def test_rows_all_tids(self):
        """0.143（12-16「su221 … 全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」）：溫箱列搬到 ⑤ 溫度環境卡，
        每個 Test ID 都看得到；預設 0/25/38/50 °C"""
        a = self.app
        a._apply_fold(fold="conn,arb,trig,nvme_cfg", unfold="env")
        a.env.v_on.set("1")                                             # 0.184：勾了才出現溫箱 SU-221 控制列
        a.env.refresh()
        for tpl in ("SV10", "SV11", "SV4"):
            a._pick_tpl(tpl)
            self._spin(0.4)
            self.assertTrue(self._shown(a.env.ck), f"{tpl}：啟動溫箱環溫測試勾選沒顯示")
            self.assertTrue(self._shown(a.env.ent_temps), f"{tpl}：溫度點沒顯示")
            self.assertTrue(self._shown(a.cham_ctl), f"{tpl}：溫箱 SU-221 控制列沒顯示")
            self.assertTrue(self._shown(a.cham_ctl.b_conn))
        self.assertEqual(a._tid10_temps(), [25.0])                      # 舊名照用；0.174 預設同 Lite
        a.v["cham_temps"].set("0/25/38/50")
        self.assertEqual(a._cham_temps(), [0.0, 25.0, 38.0, 50.0])

    def test_three_temps_run(self):
        from u2core import chamberpanel as CP
        a = self.app
        a.v["folder"].set(self.tmp)
        a._pick_tpl("SV10")
        self._spin(0.5)
        a.v["arb_SV10_pct"].set("90/100")
        a.v["arb_SV10_dwell"].set("0.02s")
        a._case_fill()
        a.v["cham_temps"].set("0/25/50")
        S = a._chamS()
        CP.com_var(S).set("")                                     # 空白 = 模擬溫箱
        ok, msg = CP.connect(S)
        self.assertTrue(ok, msg)
        CP.tol_var(S).set("5")
        CP.hold_var(S).set("0")
        a.cham_auto.on.set(True)
        a.CHAM_POLL_S = 0.05
        self.assertIsNotNone(a._cham_on())
        a.start_arb_capture(loops=1)
        self.assertTrue(a._temp_active)
        self.assertEqual(str(a.btn_arb.cget("state")), "disabled")
        t = time.time()
        while (a._temp_active or (a.cap is not None and a.cap.running)) and time.time() - t < 240:
            self._spin(0.2)
        self.assertFalse(a._temp_active, "溫度點流程沒跑完")
        dirs = sorted(glob.glob(os.path.join(self.tmp, "TestID10_*C_*")))   # 12-09：TestID10_Voltage margin_25C_日期
        tags = sorted(re.search(r"_(-?\d+(?:\.\d+)?C)_", os.path.basename(d)).group(1) for d in dirs)
        self.assertEqual(tags, ["0C", "25C", "50C"], dirs)
        for d in dirs:
            info = json.load(open(os.path.join(d, "run_info.json"), encoding="utf-8"))
            self.assertIn(info["temp_c"], (0.0, 25.0, 50.0))
            html = open(__import__("scope_wave_saver.report", fromlist=["x"]).find_report(d), encoding="utf-8").read()
            self.assertIn(f"Test ID 10 · {info['temp_c']:g} °C", html)
        ch = CP.get(S)
        self.assertEqual(ch.tr.mode, "STANDBY")                    # 跑完溫箱轉待機
        self.assertIn("全部跑完", a.v_status.get())
        self.assertEqual(str(a.btn_arb.cget("state")), "normal")


if __name__ == "__main__":
    unittest.main()
