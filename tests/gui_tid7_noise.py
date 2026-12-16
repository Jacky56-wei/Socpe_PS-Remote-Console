# -*- coding: utf-8 -*-
"""0.144（12-16 使用者：「也把 noise on test id 加入」「功能加入 scope ps Ui 內」）：
Test ID 7 · Noise on VIN 在 ScopeWaveSaver（示範模式）：按鈕、① T3AFG 連線、參數下的注入說明都真的顯示（1920×1080）；
跑 4 個頻點（Initial、10K、1.5M、30M）→ 每個 case info.json 有 noise7（All in Test result 結構）、FFT 圖、
TestID_結果.csv、HTML 報告有本工具總表＋All in Test Test ID 7 正式表；跑完 T3AFG 輸出關、示範 bus 回一般模式。

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a -s "-screen 0 1920x1080x24" python -m pytest tests/gui_tid7_noise.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
import tempfile
import time
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class Tid7NoiseGuiTest(unittest.TestCase):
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

    def _reveal(self):
        a = self.app
        for w in list(a.winfo_children()):                       # 連線中心等子視窗蓋住 → 收起來（只看主視窗）
            if w.winfo_class() == "Toplevel":
                try:
                    w.withdraw()
                except Exception:  # noqa: BLE001
                    pass
        try:
            a._apply_fold(fold="trig,nvme_cfg,env", unfold="conn,arb")
        except Exception:  # noqa: BLE001
            pass
        self._spin(0.4)

    def test_ui_shown_and_t3afg_connects(self):
        a = self.app
        self._reveal()
        self.assertIn("SV7", a.arb_tpl_btns)
        self.assertIsNone(a.fg_link, "還沒選 Test ID 7 就開始連 T3AFG（平常不該一直重試）")
        a._pick_tpl("SV7")
        self._spin(1.0)
        self.assertTrue(self._shown(a.arb_tpl_btns["SV7"]), "Test ID 7 按鈕沒顯示")
        self.assertIn("Test ID 7", a.arb_tpl_btns["SV7"].cget("text"))
        self.assertTrue(a.fg_link is not None and a.fg_link.up, "選 Test ID 7 後 T3AFG（模擬）沒連上")
        self.assertIn("已連線", a.st_var["T3AFG"].get())
        chip = a.rows["T3AFG"].dot.master
        self.assertTrue(self._shown(chip) and a.rows["T3AFG"].dot.winfo_ismapped(), "① T3AFG 狀態沒顯示")
        self.assertLessEqual(chip.winfo_x() + chip.winfo_width(), chip.master.winfo_width(), "① T3AFG 被擠出畫面")
        warn = a.bg_warn["T3AFG"]
        self.assertFalse(warn.winfo_ismapped() and "對時" in warn.cget("text"), warn.cget("text"))   # 模擬 T3AFG 對時讀回對得上
        lbs = [a.lb_n7]
        self.assertTrue(self._shown(lbs[0]), "Test ID 7 注入說明沒顯示")
        self.assertGreater(lbs[0].winfo_y(), a.arb_par.winfo_y())                 # 在參數格下面
        self.assertLess(lbs[0].winfo_y(), a.tv_case.winfo_rooty() - a.arb_tid.winfo_rooty())   # 在 case 表上面
        self.assertIn("T3AFG", a.v_n7.get())
        self.assertIn("M.2", a.v_n7.get())
        self.assertIn("由主機板供電", a.v_n7.get())                               # 12-16：M.2 VIN 來自主機板
        self.assertIn("relay CH3 吸合", a.v_n7.get())                             # 0.147：relay CH3 切 VIN 來源
        self.assertIn("vsrc", [k.split("_")[-1] for k in a.v if k.startswith("arb_SV7_")])   # 「VIN 供電」欄
        self.assertEqual(a.v["arb_SV7_vrel"].get(), "3")                          # 「VIN 來源 relay CH」欄，預設 CH3
        lb_vrel = [w for w in a.arb_par.winfo_children() if w.winfo_class() == "TLabel" and "VIN 來源 relay" in str(w.cget("text"))]
        self.assertTrue(lb_vrel and self._shown(lb_vrel[0]), "「VIN 來源 relay CH」欄沒顯示")
        self.assertIn("CH3 = DUT VIN 來源", str(a.lb_pson_ch.cget("text")))         # ④ 繼電器列旁邊標出來
        a.v["arb_SV7_vrel"].set("0")
        self._spin(0.6)
        self.assertNotIn("VIN 來源", str(a.lb_pson_ch.cget("text")))               # 0 = 不切 → 不標
        self.assertIn("轉接板自己切", a.v_n7.get())
        a.v["arb_SV7_vrel"].set("3")
        self._spin(0.6)
        self.assertIn("CH3 = DUT VIN 來源", str(a.lb_pson_ch.cget("text")))
        a.v["arb_SV7_vin"].set("12")
        self._spin(0.6)
        self.assertIn("U.2", a.v_n7.get())                        # VIN 改了說明跟著換
        self.assertIn("N6705 ARB 正弦", a.v_n7.get())
        self.assertIn(f"N6705 CH{a._arb_sel_ch()} → relay CH3 NC → DUT VIN", a.v_n7.get())      # U.2：N6705 經 relay NC 供 VIN
        # 每個參數欄都看得到
        for w in a.arb_par.winfo_children():
            if w.winfo_class() in ("TEntry", "TLabel"):
                self.assertTrue(self._shown(w) or not str(w.cget("text") if w.winfo_class() == "TLabel" else "x"),
                                f"參數欄沒顯示：{w}")
        self.assertIn("AC ripple board", a.v_n7.get())
        self.assertIn("CH2", a.v_n7.get())
        # 0.146「VIN 供電」看不懂 → 不開始、寫原因
        bad = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], vsrc="CH2")}]}
        self.assertIn("VIN 供電", a._fg_needed(bad))
        # AC ripple board 繼電器不能跟 PWR_SW／PS_ON 同一路
        arb = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], brd=a.v["rl_sw_ch"].get())}]}
        if a.v["rl_sw_ch"].get().strip() not in ("", "無", "0"):
            self.assertIn("PWR_SW", a._fg_needed(arb))
        arb = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], brd=str(a._pson_ch()))}]}
        self.assertIn("PS_ON", a._fg_needed(arb))
        # 0.147 VIN 來源 relay 不能跟 AC ripple board／PWR_SW／PS_ON 同一路
        for v, who in (("2", "AC ripple board"), (str(a._pson_ch()), "PS_ON"), (a.v["rl_sw_ch"].get(), "PWR_SW")):
            if v.strip() in ("", "無", "0"):
                continue
            arb = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], vrel=v)}]}
            self.assertIn("VIN 來源 relay", a._fg_needed(arb), who)
            self.assertIn(who, a._fg_needed(arb))
        # 排程可以加 Test ID 7
        a.v["sched"].set("")
        a._sched_add()
        self.assertEqual(a._sched_parse(), [("SV7", max(1, int(float(a.v["arb_loops"].get() or 1))))])
        a._pick_tpl("SV3")
        self._spin(0.3)
        self.assertFalse(lbs[0].winfo_ismapped())                                 # 別的 Test ID 不顯示
        a._pick_tpl("SV7")
        self._spin(0.3)
        self.assertTrue(self._shown(lbs[0]))                                      # 再切回來還在（只建一次）

    def test_demo_run_report(self):
        from scope_wave_saver import report as RP
        a = self.app
        self._reveal()
        a.v["folder"].set(self.tmp)
        a._pick_tpl("SV7")
        self._spin(0.8)
        a.v["arb_SV7_vin"].set("3.3")
        a.v["arb_SV7_freq"].set("Initial/10K/1.5M/30M")
        a.v["arb_SV7_dwell"].set("0.2s")
        a.v["arb_SV7_wl"].set("1")
        a.v["arb_SV7_att"].set("")
        self._spin(0.6)
        a._case_fill()
        self.assertEqual(len(a.tv_case.get_children()), 4)
        a.start_arb_capture(loops=1)
        t = time.time()
        while (a.cap is None or a.cap.running or getattr(a, "_report_busy", False)) and time.time() - t < 300:
            self._spin(0.2)
        self.assertFalse(a.cap.running, "Test ID 7 示範沒跑完")
        self.assertEqual(a.cap.done, 4)
        run = a.cap.run_dir
        infos = sorted(glob.glob(os.path.join(run, "*", "*_info.json")))
        self.assertEqual(len(infos), 4, infos)
        n7 = {}
        for p in infos:
            js = json.load(open(p, encoding="utf-8"))
            self.assertIn("noise7", js, p)
            n7[js["noise7"]["freq_label"]] = (js["noise7"], os.path.dirname(p))
        self.assertEqual(sorted(n7), sorted(["Initial", "10K", "1.5M", "30M"]))
        r10, d10 = n7["10K"]
        self.assertEqual(r10["inj_src"], "fgen")
        self.assertIn("Idle", r10["phases"])
        vin_fft = next(f for f in r10["phases"]["Idle"]["ffts"] if f["src"] == "VIN")
        self.assertAlmostEqual(vin_fft["pc"]["amp_at_inj"], 0.06, delta=0.015)       # T3AFG 120 mVpp → 60 mVpk
        self.assertIn("base", vin_fft)                                                # 對 Case 00 原始 FFT
        self.assertIsNotNone(r10["vin_vpp_mv"])
        self.assertTrue(str(r10.get("inj_ok", "")).startswith("到位"), r10.get("inj_ok"))
        self.assertTrue(glob.glob(os.path.join(d10, "*FFT_Idle.png")))
        self.assertTrue(glob.glob(os.path.join(d10, "*畫面_上下.png")))
        self.assertTrue(glob.glob(os.path.join(d10, "*.trc")))
        self.assertEqual(n7["30M"][0]["rec"], "N/A")                                 # > 20 MHz 不注入
        self.assertIsNone(n7["30M"][0]["inj_src"])
        self.assertIn("Workload", r10["phases"])                                      # 模擬主機 → Workload 段 N/A（有原因）
        self.assertTrue(r10["phases"]["Workload"].get("note") or r10["phases"]["Workload"].get("ffts"))
        rows = list(csv.reader(open(os.path.join(run, "TestID_結果.csv"), encoding="utf-8-sig")))
        self.assertEqual(sum(1 for r in rows[1:] if r and r[1] == "Test ID 7"), 4)
        html = open(RP.find_report(run), encoding="utf-8").read()
        self.assertIn("Test ID 7 · Noise on VIN 總表", html)
        self.assertIn("Noise on power rail with VIN", html)
        self.assertIn("FFT", html)
        fg = a.fg_link.dev
        self.assertFalse(fg.on, "跑完 T3AFG 輸出沒關")
        # 12-16：AC ripple board 繼電器（預設 CH2）：T3AFG 每次 ON 前 ≥ 0.5 s ripple board 已開、每次 OFF 後 ≥ 0.5 s 才關
        brd = a._sim_board
        self.assertTrue(brd and brd[-1][1] is False, "跑完 AC ripple board 沒關")
        ons = [t for t, on in fg.events if on]
        offs = [t for t, on in fg.events if not on]
        self.assertEqual(len(ons), 2)                                    # 10K、1.5M 兩個 T3AFG 頻點（Initial、30M 不注入）
        for t in ons:
            b_on = max(tb for tb, on in brd if on and tb <= t)
            self.assertGreaterEqual(t - b_on, 0.5 - 0.03)
        for t in offs:
            later = [tb for tb, on in brd if not on and tb >= t]
            if later and any(t0 < t for t0 in ons):
                self.assertGreaterEqual(min(later) - t, 0.5 - 0.03)
        self.assertEqual(sum(1 for _t, on in brd if on), 2)
        # 0.147 VIN 來源 relay（CH3）：開始吸合（切主機板）在第一個 T3AFG ON 之前，結束放開（切回 N6705）在最後一個 T3AFG OFF 之後
        vs = a._sim_vsel
        self.assertEqual([on for _t, on in vs], [True, False], vs)
        self.assertLess(vs[0][0], min(ons))
        self.assertGreater(vs[-1][0], max(offs))
        self.assertFalse(a._sim_vsel_on, "跑完 VIN 來源 relay 沒放開（DUT VIN 還在主機板）")
        self.assertIn("relay CH3 吸合", r10["vin_src"])
        self.assertAlmostEqual(r10["board"]["on_gap_s"], 0.5, delta=0.15)
        self.assertAlmostEqual(r10["board"]["off_gap_s"], 0.5, delta=0.15)
        self.assertIsNone(a.bus.steady)
        self.assertIsNone(a.bus.noise)
        st = a.tv_case.item(a.tv_case.get_children()[1], "values")
        self.assertTrue(any(("PASS" in str(x) or "FAIL" in str(x) or "N/A" in str(x)) for x in st), st)


if __name__ == "__main__":
    unittest.main()
