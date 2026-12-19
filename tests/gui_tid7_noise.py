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
        self.assertRegex(a.v_n7.get(), r"N6705 CH\d → DUT VIN（DC 3.3 V")              # 0.152：M.2 改由 N6705 外供
        self.assertNotIn("主機板", a.v_n7.get())
        self.assertIn("關注入 → 再 rescan：認不到 → link reset", a.v_n7.get())     # 0.149：流程同 All in Test
        self.assertIn("PWR_SW 重開主機", a.v_n7.get())
        self.assertGreaterEqual(lbs[0].winfo_height(), lbs[0].winfo_reqheight())  # 說明多一行也整段看得到
        self.assertNotIn("vsrc", [k.split("_")[-1] for k in a.v if k.startswith("arb_SV7_")])   # 「VIN 供電」欄拿掉
        a.v["arb_SV7_vin"].set("12")
        self._spin(0.6)
        self.assertIn("U.2", a.v_n7.get())                        # VIN 改了說明跟著換
        self.assertIn("N6705 ARB 正弦", a.v_n7.get())
        self.assertIn(f"N6705 CH{a._arb_sel_ch()} → DUT VIN", a.v_n7.get())      # U.2：N6705 供 VIN
        # 每個參數欄都看得到
        for w in a.arb_par.winfo_children():
            if w.winfo_class() in ("TEntry", "TLabel"):
                self.assertTrue(self._shown(w) or not str(w.cget("text") if w.winfo_class() == "TLabel" else "x"),
                                f"參數欄沒顯示：{w}")
        self.assertIn("示波器 F1–F8", a.v_n7.get())                                # 0.150
        self.assertIn("沒打 noise 的基準", a.v_n7.get())
        self.assertIn("AC ripple board", a.v_n7.get())
        self.assertIn("CH2", a.v_n7.get())
        # 0.149：舊設定檔留下的「VIN 供電」值不讀、不擋
        old = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], vsrc="CH2")}]}
        self.assertNotIn("VIN 供電", a._fg_needed(old) or "")
        # AC ripple board 繼電器不能跟 PWR_SW／PS_ON 同一路
        arb = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], brd=a.v["rl_sw_ch"].get())}]}
        if a.v["rl_sw_ch"].get().strip() not in ("", "無", "0"):
            self.assertIn("PWR_SW", a._fg_needed(arb))
        arb = {"chans": [{"tpl": "SV7", "p": dict(a._arb_params()[1], brd=str(a._pson_ch()))}]}
        self.assertIn("PS_ON", a._fg_needed(arb))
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

    def _run(self, want):
        a = self.app
        a.start_arb_capture(loops=1)
        t = time.time()
        while (a.cap is None or a.cap.running or getattr(a, "_report_busy", False)) and time.time() - t < 300:
            self._spin(0.2)
        self.assertEqual(a.cap.done, want)
        return [json.load(open(p, encoding="utf-8"))["noise7"]
                for p in sorted(glob.glob(os.path.join(a.cap.run_dir, "*", "*_info.json")))]

    def test_demo_cal_then_test(self):
        """0.154：沒校正不准跑 → 空載校正（拔 DUT）→ 校正值給 22K 用、15K 以 VIN 實測為準"""
        from unittest import mock
        with mock.patch.dict(os.environ, SCOPE_ID7_CAL=os.path.join(self.tmp, "cal.json")):
            a = self.app
            self._reveal()
            a.v["folder"].set(self.tmp)
            a._pick_tpl("SV7")
            self._spin(0.8)
            for k, v in dict(vin="3.3", sup="2", freq="15K/22K", dwell="0.2s", wl="0", gain="2", cal_from="22K", lim_mv="").items():
                a.v[f"arb_SV7_{k}"].set(v)
            self._spin(0.6)
            for k in ("comp", "cal", "cal_from"):                                     # 新欄位真的看得到
                w = next(x for x in a.arb_par.winfo_children() if x.winfo_class() == "TEntry"
                         and str(x.cget("textvariable")) == str(a.v[f"arb_SV7_{k}"]))
                self.assertTrue(self._shown(w), k)
            self.assertNotIn("隔直電容", a.v_n7.get())                        # ripple board 供電時不該再寫舊接法
            a.start_arb_capture(loops=1)
            self._spin(0.5)
            self.assertIsNone(a.cap)
            self.assertIn("22K 還沒有空載校正值", a.v_status.get())
            a.v["arb_SV7_cal"].set("1")
            self._spin(0.6)
            self.assertIn("J5 拔線", a.v_n7.get())
            self.assertGreaterEqual(a.lb_n7.winfo_height(), a.lb_n7.winfo_reqheight())
            n7 = self._run(2)
            self.assertEqual({x["verdict"] for x in n7}, {"N/A"})
            self.assertTrue(all(x["inj_ok"].startswith("校正 OK") for x in n7), [x["inj_ok"] for x in n7])
            self.assertFalse(a._sim_board[-1][1])
            a.v["arb_SV7_cal"].set("0")
            self._spin(0.6)
            n7 = {x["freq_label"]: x for x in self._run(2)}
            self.assertNotIn("cal", n7["15K"])
            self.assertTrue(n7["15K"]["inj_ok"].startswith("到位"), n7["15K"]["inj_ok"])
            self.assertIn("T3AFG 補償到", n7["15K"]["inj_ok"])                # 0.155：起始 60 mVpp → 自動補到 120
            self.assertAlmostEqual(n7["15K"]["vin_inj_mv"], 120, delta=6)
            self.assertNotIn("comp", n7["22K"])
            self.assertIn("空載校正 120 mVpp", n7["22K"]["inj_ok"])
            self.assertEqual(n7["22K"]["verdict"], n7["22K"]["rec"])          # 空載校正的頻點不會因 VIN 量少變 ERROR
            a.v["arb_SV7_comp"].set("2")                                      # 0.156 打到最大：只記錄，不因為跟 120 差很多變 ERROR
            a.v["arb_SV7_freq"].set("15K")
            self._spin(0.6)
            n7 = self._run(1)[0]
            self.assertTrue(n7["inj_ok"].startswith("最大 "), n7["inj_ok"])
            self.assertGreater(n7["vin_inj_mv"], 200)
            self.assertNotEqual(n7["verdict"], "ERROR")

    def test_demo_limit(self):
        """0.182（12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」）：兩個新欄位看得到、字沒被切；50 → 加大 → 報告有極限表"""
        from scope_wave_saver import report as RP
        a = self.app
        self._reveal()
        a.v["folder"].set(self.tmp)
        a._pick_tpl("SV7")
        self._spin(0.8)
        for k, v in dict(vin="3.3", sup="2", freq="Initial/15K", dwell="0.2s", wl="0", lim_s="0.2").items():
            a.v[f"arb_SV7_{k}"].set(v)
        self._spin(0.6)
        a.v["nvme_on"].set(True)                                                  # 沒認碟就不能加大（不知道碟好不好）
        self._spin(0.3)
        self.assertTrue(a.v["arb_SV7_lim_mv"].get().startswith("50/"))
        from tkinter import font as tkfont
        for k in ("lim_mv", "lim_s"):
            w = next(x for x in a.arb_par.winfo_children() if x.winfo_class() == "TEntry"
                     and str(x.cget("textvariable")) == str(a.v[f"arb_SV7_{k}"]))
            self.assertTrue(self._shown(w), k)
            f = tkfont.nametofont(str(w.cget("font") or "TkTextFont"))
            self.assertGreaterEqual(w.winfo_width(), f.measure(a.v[f"arb_SV7_{k}"].get()), k)
        for w in a.arb_par.winfo_children():                                      # 標籤沒有互相蓋到／超出
            self.assertLessEqual(w.winfo_x() + w.winfo_width(), a.arb_par.winfo_width() + 1, w)
        self.assertIn("一級一級加大", a.v_n7.get())
        self.assertGreaterEqual(a.lb_n7.winfo_height(), a.lb_n7.winfo_reqheight())
        if os.environ.get("SHOT"):
            os.system(f"import -window root {os.environ['SHOT']}")
        n7 = {x["freq_label"]: x for x in self._run(2)}
        self.assertNotIn("limit", n7["Initial"])
        r = n7["15K"]
        self.assertEqual(r["inj_target_mv"], 50.0)
        self.assertAlmostEqual(r["vin_inj_mv"], 50, delta=4)
        L = r["limit"]
        self.assertGreaterEqual(len(L["steps"]), 3, L)
        self.assertEqual(L["end"], "填完", L)                                     # 示範的碟不會掉、VIN 中心 3.30 V → 300 都打得到
        self.assertAlmostEqual(L["ok_mv"], 300, delta=10)
        self.assertEqual(r["verdict"], "PASS", r["notes"])
        self.assertFalse(a.fg_link.dev.on, "跑完 T3AFG 輸出沒關")
        self.run_html = RP.find_report(a.cap.run_dir)
        html = open(self.run_html, encoding="utf-8").read()
        for t in ("加大找極限（第一級完整測試後", "加大找極限每一級明細", "級數打完", "還沒有 Dell MRD"):
            self.assertIn(t, html)
        if os.environ.get("SHOT"):
            import shutil
            shutil.copy(self.run_html, os.environ["SHOT"] + ".html")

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
        self.assertEqual(r10["inj_src"], "n6705")
        self.assertIn("Idle", r10["phases"])
        vin_fft = next(f for f in r10["phases"]["Idle"]["ffts"] if f["src"] == "VIN")
        self.assertAlmostEqual(vin_fft["pc"]["amp_at_inj"], 0.06, delta=0.015)       # T3AFG 120 mVpp → 60 mVpk
        self.assertEqual(vin_fft["base"]["by"], "示波器 FFT")                           # 0.150：示波器 FFT 對原始 FFT
        self.assertGreater(vin_fft["base"]["delta_db"], 10)
        self.assertEqual(len([x for x in os.listdir(os.path.join(run, "原始FFT")) if x.endswith(".csv")]), 11)
        self.assertTrue(os.path.isfile(os.path.join(run, "ID07_FFT_compare.csv")))
        self.assertEqual(a.cap.links["master"].dev.math[("F1", "VIEW")], "False")       # 跑完 F 還原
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
        self.assertEqual(len(ons), 1)                                    # 只有 1.5M 用 T3AFG（10K 由 N6705 打；Initial、30M 不注入）
        for t in ons:
            b_on = max(tb for tb, on in brd if on and tb <= t)
            self.assertGreaterEqual(t - b_on, 0.5 - 0.03)
        for t in offs:
            later = [tb for tb, on in brd if not on and tb >= t]
            if later and any(t0 < t for t0 in ons):
                self.assertGreaterEqual(min(later) - t, 0.5 - 0.03)
        self.assertEqual(sum(1 for _t, on in brd if on), 1)
        self.assertAlmostEqual(n7["1.5M"][0]["board"]["on_gap_s"], 0.5, delta=0.15)
        self.assertAlmostEqual(n7["1.5M"][0]["board"]["off_gap_s"], 0.5, delta=0.15)
        self.assertNotIn("board", r10)                                  # N6705 注入不開 ripple board
        self.assertIsNone(a.bus.steady)
        self.assertIsNone(a.bus.noise)
        st = a.tv_case.item(a.tv_case.get_children()[1], "values")
        self.assertTrue(any(("PASS" in str(x) or "FAIL" in str(x) or "N/A" in str(x)) for x in st), st)


if __name__ == "__main__":
    unittest.main()
