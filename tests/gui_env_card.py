# -*- coding: utf-8 -*-
"""0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」
「GL840 開 10ch 就可以」「要能輸入溫度通道名」「Smart 溫度可以參 all in test 可開多組 smart」「GL840 UI 要多一個安裝 USB driver」
「用溫箱…改為啟動溫箱環溫測試要明顯直覺設定」）：⑤ 溫度環境卡真的顯示（1920×1080，winfo_ismapped＋尺寸），
通道名稱可改、每個 case 記錄、排程每個溫度跑完整個排程、示範跑一輪 summary.csv／報告有環境欄。

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a python -m pytest tests/gui_env_card.py
"""
from __future__ import annotations

import csv
import glob
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class EnvCardTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = self.tmp
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.geometry("1920x1080+0+0")
        self._spin(1.5)
        self.app._apply_fold(fold="conn,arb,trig,nvme_cfg", unfold="env")
        self._spin(0.4)
        self.env = self.app.env
        self.assertIsNotNone(self.env, "⑤ 溫度環境卡沒建起來")

    def tearDown(self):
        try:
            from u2core import chamberpanel as CP
            self.env.auto.on.set(False)
            CP.disconnect(self.app._chamS())
            self.env.close()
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
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4 and w.winfo_width() > 10

    def test_card_shown(self):
        e, a = self.env, self.app
        for w in (e.cham_bar, e.auto, e.auto.ck, e.ent_temps, e.lb_cham_st, e.ctl, e.ctl.b_conn, e.row_gl, e.btn_gl, e.btn_drv,
                  e.cb_gl_on, e.gl_panel, e.sm_panel, e.lb_aen):
            self.assertTrue(self._shown(w), w)
        self.assertEqual(str(e.auto.ck.cget("text")), "🌡 啟動溫箱環溫測試")          # 12-16：改名、大字
        self.assertEqual(a.v["cham_temps"].get(), "0/25/38/50")
        self.assertEqual(str(e.btn_drv.cget("text")), "安裝 USB 驅動")
        self.assertEqual((len(e.gl_panel.rows), len(e.sm_panel.rows)), (10, 18))         # GL840 10 ch；SMART 綜合＋8＋SoC＋NAND 8
        self.assertLess(e.gl_panel.winfo_rootx() + e.gl_panel.winfo_width(), e.sm_panel.winfo_rootx())   # 兩張並排
        self.assertEqual(e.gl_panel.winfo_rooty(), e.sm_panel.winfo_rooty())
        card = a.folds["env"]
        self.assertLessEqual(e.sm_panel.winfo_rootx() + e.sm_panel.winfo_width(), card.winfo_rootx() + card.winfo_width(),
                             "SMART 表超出卡片")
        for b in (e.btn_gl, e.btn_drv):
            self.assertGreaterEqual(b.winfo_width(), b.winfo_reqwidth() - 2)

    def test_chamber_state_and_chip(self):
        from u2core import chamberpanel as CP
        e, a = self.env, self.app
        e.auto.on.set(False)
        self._spin(1.3)
        self.assertEqual(e.cham_state()[0], "off")
        self.assertFalse(a.lb_cham_chip.winfo_ismapped())
        e.auto.on.set(True)
        self._spin(1.3)
        self.assertEqual(e.cham_state()[0], "wait")                                     # 勾了但溫箱沒連
        self.assertTrue(self._shown(a.lb_cham_chip))
        self.assertEqual(a.v_cham_chip.get(), "🌡 環溫測試 0/25/38/50 °C（溫箱未連線）")
        S = a._chamS()
        CP.com_var(S).set("")
        ok, msg = CP.connect(S)
        self.assertTrue(ok, msg)
        self._spin(1.3)
        k, txt = e.cham_state()
        self.assertEqual(k, "ready")
        self.assertIn("0 → 25 → 38 → 50 °C", txt)
        t = time.time()
        while "溫箱 25.0 °C" not in a.v_cham_chip.get() and time.time() - t < 8:   # 「測試過程多一個目前溫箱溫度/SMART溫度」
            self._spin(0.3)
        self.assertEqual(a.v_cham_chip.get(), "🌡 環溫測試 0/25/38/50 °C｜溫箱 25.0 °C（設 25）")
        e.show_smart({"health": {"smart": {"temp": 41}}})
        self._spin(1.2)
        self.assertEqual(a.v_cham_chip.get(), "🌡 環溫測試 0/25/38/50 °C｜溫箱 25.0 °C（設 25）｜SMART 41 °C")
        self.assertIsNotNone(a._cham_on())                                              # 所有 Test ID 都用
        a._pick_tpl("SV11")
        self.assertIsNotNone(a._cham_on())

    def test_gl840_names_and_snapshot(self):
        e = self.env
        self.assertTrue(e.connect(wait=True))                                           # 示範 = 模擬 GL840
        e.gl_panel.rows[0]["name"].set("VCC_CAP")                                       # 「要能輸入溫度通道名」
        e.gl_panel.rows[1]["en"].set(False)
        sel = e.prepare()
        self.assertEqual(sel["gl840"][0], "VCC_CAP")
        self.assertNotIn("Controller", sel["gl840"])
        snap = e.snapshot()
        self.assertIn("VCC_CAP", snap["gl840"])
        self.assertIsInstance(snap["gl840"]["VCC_CAP"], float)
        self._spin(6)                                                                   # 每 5 s 讀一次 → 表格「目前 °C」
        self.assertIn("VCC_CAP", e.v_gl_vals.get())

    def test_vendor_flag(self):
        e, a = self.env, self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        self.assertTrue(e.vendor_on())                                                  # 同 All in Test：SoC／NAND 預設勾
        self.assertTrue(a._nvme_cfg()["vendor_temps"])
        for i in range(9, 18):
            e.sm_panel.rows[i]["en"].set(False)
        self.assertFalse(a._nvme_cfg()["vendor_temps"])
        self.assertEqual([k for k, _n in e.smart_sel()], ["temp"] + [f"s{i}" for i in range(1, 9)])

    def test_install_driver_button(self):
        e = self.env
        with mock.patch("u2core.usbdriver.ensure", lambda log=None, **k: (True, "already")):
            e.btn_drv.invoke()
            t = time.time()
            while "USB 驅動" not in e.v_gl_st.get() and time.time() - t < 5:
                self._spin(0.1)
        self.assertEqual(e.v_gl_st.get(), "USB 驅動：已是 libusbK（免裝）")

    def test_schedule_each_temp_runs_whole_schedule(self):
        a = self.app
        calls, stdby = [], []

        class FakeCh:
            def soak(self, t, tol=1.0, hold_s=60.0, timeout_s=7200.0, poll_s=5.0, on_tick=None, stop=None):
                return True, t

            def standby(self):
                stdby.append(1)

        a.v["cham_temps"].set("0/25")
        a.v["sched"].set("10×1, 11×1")

        class FakeCap:                                     # 「跑起來了」：排程確認 cap.running 才往下等
            run_dir = None

            def __init__(self):
                self.running = True

        def fake_start(loops=None, temp=None):
            calls.append((a.v["arb_tpl"].get(), loops, temp))
            cap = FakeCap()
            a.cap = cap

            def fin():
                cap.running = False
                a._sched_after("finished")
            a.after(20, fin)
        try:
            with mock.patch.object(a, "_cham_on", lambda: FakeCh()), mock.patch.object(a, "start_arb_capture", fake_start):
                a.sched_start()
                t = time.time()
                while a._sched is not None and time.time() - t < 60:
                    self._spin(0.2)
        finally:
            a.cap = None
        self.assertIsNone(a._sched)
        self.assertEqual(calls, [("SV10", 1, 0.0), ("SV11", 1, 0.0), ("SV10", 1, 25.0), ("SV11", 1, 25.0)])   # 溫度外圈
        t = time.time()
        while not stdby and time.time() - t < 3:
            self._spin(0.1)
        self.assertTrue(stdby, "跑完溫箱沒轉待機")
        self.assertIn("全部 2 項跑完（2 個溫度點）", a.v_status.get())

    def test_demo_run_env_columns_and_report(self):
        from u2core import chamberpanel as CP
        a, e = self.app, self.env
        a.v["folder"].set(self.tmp)
        a._pick_tpl("SV10")
        self._spin(0.4)
        a.v["arb_SV10_pct"].set("90/100")
        a.v["arb_SV10_dwell"].set("0.02s")
        a._case_fill()
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a.v["cham_temps"].set("25")
        S = a._chamS()
        CP.com_var(S).set("")
        self.assertTrue(CP.connect(S)[0])
        CP.tol_var(S).set("5")
        CP.hold_var(S).set("0")
        e.auto.on.set(True)
        a.CHAM_POLL_S = 0.05
        self.assertTrue(e.connect(wait=True))
        e.gl_panel.rows[0]["name"].set("VCC_CAP")
        a.start_arb_capture(loops=1)
        t = time.time()
        while (a._temp_active or (a.cap is not None and a.cap.running)) and time.time() - t < 300:
            self._spin(0.2)
        self.assertFalse(a._temp_active, "溫度點流程沒跑完")
        d = sorted(glob.glob(os.path.join(self.tmp, "TestID10_*25C_*")))
        self.assertTrue(d, os.listdir(self.tmp))
        with open(os.path.join(d[-1], "summary.csv"), encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        head = rows[0]
        for c in ("溫箱 PV °C", "溫箱 SV °C", "GL840 VCC_CAP °C", "SSD 溫度 (SMART) °C", "SMART SoC °C", "WCTEMP °C", "AEN"):
            self.assertIn(c, head)
        r1 = dict(zip(head, rows[1]))
        self.assertEqual(r1["SSD 溫度 (SMART) °C"], "38")                               # 示範碟
        self.assertTrue(r1["GL840 VCC_CAP °C"])
        self.assertTrue(r1["溫箱 PV °C"])
        from scope_wave_saver import report as RP
        html = open(RP.find_report(d[-1]), encoding="utf-8").read()
        self.assertIn("環境溫度／AEN 每個 case", html)
        self.assertIn("GL840 VCC_CAP", html)


if __name__ == "__main__":
    unittest.main()
