# -*- coding: utf-8 -*-
"""GUI 煙霧測試（需要 DISPLAY；CI 用 xvfb）：簡化版畫面真的有顯示出來（winfo_ismapped ＋ 實際高度）。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/gui_smoke_simple.py
"""
from __future__ import annotations

import os
import tempfile
import unittest
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 0.119：直接 python tests/xxx.py 跑也找得到 scope_wave_saver（同 gui_wiring_report）
    sys.path.insert(0, _ROOT)


HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class SimpleGuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.st = os.path.join(self.tmp, "settings.json")
        self.app = WaveSaverUI(demo=True, layout="-", settings=self.st)
        self._spin(1.5)

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        import time
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, w, mw=0, mh=4):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > mh and w.winfo_width() >= mw

    def test_cards_and_buttons_shown(self):
        a = self.app
        for w in (a.btn_arb, a.btn_go, a.btn_stop, a.tv_case, a.pb, a.banner, a.lb_banner):
            self.assertTrue(self._shown(w), w)
        # 0.117（12-10「UI 右半部可以全部拿掉。不會仔細看！主要認碟資訊要明顯」）：右半部（波形／實機畫面、Rail 表）不顯示，
        # 元件照建（報告／存檔照舊）；切檢視也不會跑出來
        self.assertFalse(a.body.right.winfo_ismapped())
        for w in (a.wave.cv.get_tk_widget(), a.tv_rail, a.shot_area):
            self.assertFalse(w.winfo_ismapped(), w)
        a._pick_view("實機")
        self._spin(0.3)
        self.assertFalse(a.shot_area.winfo_ismapped())
        a._pick_view("波形")
        self.assertEqual(sorted(k for k in a.folds if k != "conn"), ["arb", "env", "nvme_cfg", "railt", "shots", "trig"])   # 0.143：⑤ 溫度環境
        self.assertFalse(a.saved_txt.winfo_ismapped())       # 12-02：擷取結果不在 UI 顯示
        for k in ("SV3", "SV5", "SV10", "SV11", "SV12", "CUSTOM"):
            self.assertTrue(self._shown(a.arb_tpl_btns[k]), k)
        # 拿掉的東西不在了
        for gone in ("tv_pm", "tv_spec", "fig", "seq_pw"):
            self.assertFalse(hasattr(a, gone), gone)

    def test_ch3_no_voltage_and_manual_ps(self):
        """12-02：CH3 不帶電壓（標籤 CH3）；電源手動預設 0 V，⏻ 輸出 ON → N6705 VOLT／OUTP ON、讀回"""
        a = self.app
        self.assertTrue(a.arb_ch_btns[3].cget("text").startswith("CH3"))
        # 12-02：輸出通道按鈕帶模組型號（示範：SimN6705 SYST:CHAN:MOD?）
        import time
        t = time.time()
        while "N6762A" not in a.arb_ch_btns[3].cget("text") and time.time() - t < 10:
            self._spin(0.2)
        self.assertEqual(a.arb_ch_btns[3].cget("text"), "CH3 N6762A")             # 0.117「輸出通道可以改小」：一行
        self.assertEqual(a.arb_ch_btns[1].cget("text"), "CH1 N6762A")
        self.assertEqual(a._ch_name(3), "CH3 N6762A")
        self.assertTrue(self._shown(a.arb_ch_btns[3]))
        a._set_mods((1, 3), {1: "N6762A", 3: "N6762A"})
        self.assertEqual(sorted(a.arb_ch_btns), [1, 3])                        # 0.117「CH2/CH4 刪除，6705B/C 只有 CH1/CH3」
        self.assertFalse(hasattr(a, "btn_adv"))
        a.v["arb_ch"].set("4")                                                   # 舊設定存 CH4 → 當 CH3
        self.assertEqual(a._arb_sel_ch(), 3)
        a.v["arb_ch"].set("3")
        self.assertEqual(a.v["arb_lb"].get(), "CH3")
        self.assertEqual(a.v["ps_volt"].get(), "0")
        a.v["ps_volt"].set("3.3")
        a.psu_dc(True)
        self._spin(1.0)
        self.assertIn("CH3 3.3 V", a.v_ps_read.get())
        dev = a.psu.dev
        self.assertIn("VOLT 3.3,(@3)", dev.sent)
        self.assertIn("OUTP ON,(@3)", dev.sent)
        a.psu_dc(False)
        self._spin(0.8)
        self.assertIn("OUTP OFF,(@3)", dev.sent)
        a._pick_tpl("CUSTOM")
        self._spin(0.3)
        c = a._custom_get()
        self.assertEqual(c.dc_value, 0.0)
        self.assertEqual(c.params["TRAP"]["v0"], 0.0)

    def test_custom_panel_and_back(self):
        a = self.app
        a._pick_tpl("CUSTOM")
        self._spin(0.5)
        self.assertTrue(self._shown(a.arb_panel))
        self.assertFalse(a.tv_case.winfo_ismapped())
        a.arb_panel.pick_shape("UDEF")
        self._spin(0.5)
        arb = a._arb_cfg()
        self.assertEqual(arb["chans"][0]["tpl"], "CUSTOM")
        self.assertEqual(arb["chans"][0]["ch"], 3)
        a._pick_ch(1)
        self.assertEqual(a.arb_panel.v_ch.get(), "1")
        a._pick_tpl("SV11")
        self._spin(0.4)
        self.assertFalse(a.arb_panel.winfo_ismapped())
        self.assertTrue(self._shown(a.tv_case))
        self.assertEqual(a.v["trig_slope"].get(), "NEG")

    def test_nvme_fold_no_blank_and_table(self):
        a = self.app
        self.assertFalse(a.nvme_box.winfo_ismapped())         # 預設關：不佔空間
        self.assertIsNone(a.nvme_tab)
        a.v["nvme_on"].set(True)
        a._nvme_toggle()
        self._spin(2.0)
        self.assertTrue(self._shown(a.nvme_box))
        self.assertFalse(a.tv_nvme.winfo_ismapped())         # 0.117：右半部拿掉（表照填，不顯示）
        self.assertTrue(self._shown(a.host_chip))
        self.assertEqual(len(a.tv_nvme.get_children()), 1)   # 示範模式立刻 rescan → 1 顆
        self.assertTrue(self._shown(a.lb_banner))            # 0.117：認碟判定在頂列大字橫幅
        self.assertEqual(a.lb_banner_tag.cget("text"), "✓ 認碟 OK")
        # 0.184（12-19「統一待測物 nvme ssd 資訊位置」）：碟的資訊在待測物那一列最右邊的「待測 SSD」，橫幅不重複
        self.assertTrue(self._shown(a.dutinfo.lb, 200))
        self.assertIn("DEMO SSD 3840GB", a.dutinfo.full_text())
        self.assertEqual(a.dutinfo.state, "ok")
        self.assertNotIn("DEMO SSD 3840GB", a.v_banner.get())
        self.assertEqual(a.dutinfo.winfo_parent(), str(a.dut_bar))
        # 0.142（12-16 使用者：「碟機資訊上面有顯示了 底下是不用了」）：④ 右邊碟機資訊框不顯示（最上面橫幅已經有型號），
        # 元件照建、內容照填（_nvme_last 給 CDM 選碟用）
        self.assertFalse(a.nvme_info.winfo_ismapped())
        self.assertFalse(hasattr(a, "nvme_split"))           # 不再分左右，分隔條一起拿掉
        txt, stack = [], [a.nvme_info]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if w.winfo_class() == "Label":
                txt.append(w.cget("text"))
        self.assertIn("型號", txt)
        self.assertIn("DEMO SSD 3840GB", txt)
        self.assertTrue(any("Gen5 x4" in t for t in txt), txt)
        self.assertTrue(a._nvme_last and a._nvme_last[0])    # CDM 選碟照樣拿得到認到的碟
        # 12-02：作業系統資訊照讀（報告「測試主機」段用），只是 ④ 不顯示
        import time
        t = time.time()
        while not getattr(a, "_host_os", None) and time.time() - t < 10:
            self._spin(0.2)
        self._spin(0.3)
        allt = []
        stack = [a.nvme_info]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if isinstance(w, __import__("tkinter").Label):
                allt.append(w.cget("text"))
        self.assertIn("作業系統", allt)
        self.assertIn("Windows 11 Pro 24H2", allt)
        self.assertIn("DEMO SSD 3840GB", allt)
        a.v["nvme_on"].set(False)
        a._nvme_toggle()
        self._spin(0.3)
        self.assertFalse(a.nvme_box.winfo_ismapped())
        self.assertIsNone(a.nvme_tab)
        self.assertTrue(self._shown(a.host_chip))          # 測試主機燈一直在（OS 自動連線，跟 ④ 勾不勾無關）

    def test_case_arb_export_edit_import(self):
        """12-02：每個 test case 的 ARB 可匯出／編輯／匯入；表格標「✎ 已編輯」、按鈕與對話框真的有顯示"""
        import glob
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        for w in (a.btn_case_exp, a.btn_case_imp, a.tv_case):
            self.assertTrue(self._shown(w), w)
        d = os.path.join(self.tmp, "arbcsv")
        os.makedirs(d)
        files = a._case_export(folder=d)
        n = len(a.tv_case.get_children())
        self.assertEqual(len(files), n)
        self.assertEqual(sorted(os.path.basename(f) for f in glob.glob(os.path.join(d, "*.csv")))[0], "TestID11_Case01.csv")
        # 改 Case 02 的 CSV：電壓全部 ×0.5 → 匯入只動 Case 02
        from u2core import arbmodule as AM
        T = a._T
        _t, p = a._arb_params()
        c2 = T.build("SV11", p, ch=3, idx=1)
        tt, vv = T.preview(c2)
        c2.shape = "UDEF"
        c2.steps = [[round(v * 0.5, 3), 0.001] for v in vv[::max(1, len(vv) // 50)]]
        f2 = os.path.join(d, "TestID11_Case02.csv")
        AM.export_csv(c2, f2)
        self.assertEqual(a._case_import([f2]), 1)
        vals = a.tv_case.item("1", "values")
        self.assertEqual(vals[5], "✎ 已編輯")
        self.assertEqual(a.tv_case.item("0", "values")[5], "Test ID 定義")
        _t, p = a._arb_params()
        self.assertIn("1", p["override"])
        self.assertIn("1", a._arb_cfg()["chans"][0]["p"]["override"])
        # 0.132：Excel 一個檔、這個 Test ID 的所有 case 同一張工作表「Test ID 11」（一列一個點）→ 改 Case 1 第一個點 → 只動 Case 1
        x = os.path.join(self.tmp, "TestID11_ARB.xlsx")
        self.assertEqual(a._case_export(xlsx=x), [x])
        from openpyxl import load_workbook
        wb = load_workbook(x)
        self.assertEqual(wb.sheetnames, ["Test ID 11"])
        ws = wb["Test ID 11"]
        cases = sorted({ws.cell(r, 2).value for r in range(5, ws.max_row + 1)})
        self.assertEqual(len(cases), n)
        r0 = next(r for r in range(5, ws.max_row + 1) if ws.cell(r, 2).value == 1 and ws.cell(r, 5).value == 1)
        ws.cell(r0, 6).value = 1.234
        wb.save(x)
        self.assertEqual(a._case_import([x]), 2)                 # Case01 剛改、Case02 之前就編輯過；其他跟定義一樣不標
        self.assertEqual(a.tv_case.item("0", "values")[5], "✎ 已編輯")
        self.assertEqual(a.tv_case.item("2", "values")[5], "Test ID 定義")
        # 雙擊編輯對話框
        w = a._case_edit(0)
        self._spin(0.6)
        self.assertTrue(self._shown(w._panel))
        w._apply()
        self._spin(0.3)
        self.assertEqual(a.tv_case.item("0", "values")[5], "✎ 已編輯")
        # autosave → 重開還在
        a.autosave()
        import json
        with open(self.st, encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["case_ovr"]["SV11"]), ["0", "1"])
        a._case_ovr_clear()
        self.assertEqual(a.tv_case.item("1", "values")[5], "Test ID 定義")

    def test_scope_strip(self):
        """0.184（12-19「scopewave 也要有這個示波器 channel 說 6104+8208 channel name 對應，可以給操作人員看並接好訊號線」）：
        ② 排程列上面一列 12 張小卡（排法同 PLP-MISC-IO-Lite 的 ③ 示波器通道）：輔 C1–C4、主 C1–C8；Test ID 13 → 輔 C4 PWRDIS 黃底"""
        a = self.app
        a.folds["arb"].set_open(True)
        a._pick_tpl("SV3")
        self._spin(1.2)
        a._scope_strip_paint()
        keys = list(a.scope_cards)
        self.assertEqual(len(keys), 12)
        txt = [a.scope_cards[k][1].cget("text") for k in keys]
        self.assertEqual(txt[:4], ["輔 C1　VIN", "輔 C2　VBUS", "輔 C3　BUSPG", "輔 C4　VSTR"])
        self.assertEqual(txt[4], "主 C1　CORE")
        self.assertTrue(txt[11].startswith("主 C8　RSTn"))
        for k in keys:                                                    # 12 張都真的顯示、字沒被切掉
            c, lb, sub = a.scope_cards[k]
            self.assertTrue(self._shown(c, 60, 30), k)
            self.assertLessEqual(lb.winfo_reqwidth(), c.winfo_width() + 2, (k, lb.cget("text")))
        self.assertLess(a.scope_strip.winfo_rooty(), a.sched_bar.winfo_rooty())          # 在排程列上面
        self.assertTrue(self._shown(a.lb_trig_cable, 300))                                # 兩條觸發線（12-19）
        self.assertIn("輔 AUX OUT → 主 EXT", a.lb_trig_cable.cget("text"))
        self.assertLessEqual(a.lb_trig_cable.winfo_rootx() + a.lb_trig_cable.winfo_reqwidth(), a.lb_scope_note.winfo_rootx() + 2)   # 不跟右邊的字疊
        a._pick_tpl("SV13")
        self._spin(0.4)
        a._scope_strip_paint()
        c, lb, sub = a.scope_cards[("6104B", 4)]
        self.assertEqual(lb.cget("text"), "輔 C4　PWRDIS")
        self.assertEqual(c.cget("bg").lower(), "#fff8c5")
        a._pick_tpl("SV3")
        self._spin(0.4)
        a._scope_strip_paint()
        self.assertEqual(a.scope_cards[("6104B", 4)][1].cget("text"), "輔 C4　VSTR")

    def test_time_in_flow_row(self):
        """0.184（12-19「測試時間+預估完成時間」「統一測試流水bar（含各phase test status）」，同四個 Lite）：
        第二列 = 流程條（flowbar.py）＋「測試時間 mm:ss　預估完成 hh:mm（剩 …）」；跑完「✓ 測試時間 …　結束 hh:mm」、流程條全綠；
        排程寫「排程 1／1」，停止 →「■ 已停止」、流程條停的那段橘色 ■。0.133 DUT 選項旁的「⏱ 預估完成」拿掉（不重複）"""
        import time
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        self.assertFalse(hasattr(a, "lb_eta"))
        self.assertTrue(self._shown(a.flow, 300, 20))
        self.assertLess(a.flow.winfo_rooty(), a.banner.winfo_rooty())         # 在橫幅上面（同 Lite）
        a._case_all(False)
        a._case_off["SV11"].discard(0)
        a._case_fill()
        a.v["folder"].set(self.tmp)
        rows0 = [w for w in a._fold_rows() if w.winfo_ismapped()]
        a.folds["trig"].set_open(True)
        a.folds["nvme_cfg"].set_open(True)
        self.assertTrue(rows0)
        a.start_arb_capture(loops=1)
        self._spin(1.5)
        # 0.184（12-19「開始測試後 dut 底下設定頁面自動收合，底下就可以放大點」）：② 設定列收起來
        self.assertTrue(all(not w.winfo_ismapped() for w in a._fold_rows()))
        self.assertFalse(a.folds["trig"].opened)                                     # ③ 示波器（觸發＋擷取）也收
        self.assertFalse(a.folds["nvme_cfg"].opened)                                 # ④ 測試主機設定也收
        self.assertTrue(self._shown(a.tv_case, 300, 100))
        self.assertTrue(all(self._shown(b, 40, 20) for b in a.ff_btns.values()))   # DUT 規格留著
        self.assertTrue(self._shown(a.lb_time, 150))
        self.assertIn("測試時間", a.v_time.get())
        self.assertIn("預估完成", a.v_time.get())
        self.assertEqual(a.v_flow_cnt.get(), "第 1／1 個 case")
        self.assertIn("now", [k for _n, k in a.flow.status()])
        self.assertLess(a.lb_time.winfo_rooty(), a.banner.winfo_rooty())
        t = time.time()
        while a.cap.running and time.time() - t < 90:
            self._spin(0.2)
        self._spin(0.5)
        self.assertTrue(a.v_time.get().startswith("✓ 測試時間"), a.v_time.get())
        self._spin(1.5)
        self.assertTrue(all(w.winfo_ismapped() for w in rows0))                    # 結束 → 放回原位
        self.assertTrue(a.folds["trig"].opened and a.folds["nvme_cfg"].opened)
        self.assertIn("結束", a.v_time.get())
        self.assertEqual({k for _n, k in a.flow.status()}, {"done"})
        # 排程：全部跑完的時間
        a.v["sched"].set("11")
        a.sched_start()
        self._spin(1.2)
        self.assertIn("排程 1／1", a.v_time.get())
        a._sched["stop"] = True
        a.stop_capture() if hasattr(a, "stop_capture") else a.cap.stop()
        t = time.time()
        while (a.cap.running or a._sched is not None) and time.time() - t < 90:
            self._spin(0.2)
        self._spin(3.5)
        self.assertTrue(a.v_time.get().startswith("■ 已停止"), a.v_time.get())
        self.assertIn("stop", [k for _n, k in a.flow.status()])

    def test_case_arb_export_all_import(self):
        """0.132（12-15「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」）＋0.132（「每個 case 要在同一個 sheet」）：
        「⇩ 全部 Test ID…」按鈕真的有顯示；全部 Test ID 一個 Excel、每個 Test ID 一張工作表 → 改 Test ID 5、11 各一個 case
        → 一次匯入兩個都套上；切到 Test ID 5 覆寫還在"""
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        for w in (a.btn_case_exp_all, a.btn_case_exp, a.btn_case_imp):
            self.assertTrue(self._shown(w), w)
            self.assertGreater(w.winfo_width(), 20, w)
        bar = a.nametowidget(a.btn_case_exp_all.winfo_parent())      # 同一列的按鈕（全選／全不選／還原全部…）沒被擠掉
        for w in bar.winfo_children():
            if w.winfo_class() == "TButton":
                self.assertTrue(self._shown(w) and w.winfo_width() > 20, w.cget("text"))
        x0 = min(w.winfo_rootx() for w in bar.winfo_children() if w.winfo_class() == "TButton")
        self.assertGreaterEqual(x0, bar.winfo_rootx())                # 沒有跑出左邊界
        x = os.path.join(self.tmp, "全部TestID_ARB.xlsx")
        self.assertEqual(a._case_export_all(x), [x])
        from openpyxl import load_workbook
        wb = load_workbook(x)
        self.assertEqual(wb.sheetnames, [f"Test ID {t}" for t in (3, 4, 5, 10, 11, 12, 13)])   # 每個 Test ID 一張
        for tid, no in ((11, 2), (5, 1)):
            ws = wb[f"Test ID {tid}"]                                  # 那個 Test ID 的 case 都在同一張
            self.assertEqual({ws.cell(r, 1).value for r in range(5, ws.max_row + 1)}, {tid})
            r0 = next(r for r in range(5, ws.max_row + 1) if (ws.cell(r, 2).value, ws.cell(r, 5).value) == (no, 1))
            ws.cell(r0, 6).value = 1.234
        wb.save(x)
        self.assertEqual(a._case_import([x]), 2)                  # 其他 case 跟定義一樣 → 不標
        self.assertEqual(a.tv_case.item("1", "values")[5], "✎ 已編輯")
        self.assertEqual(a.tv_case.item("0", "values")[5], "Test ID 定義")
        self.assertEqual(sorted(a._case_ovr.get("SV5", {})), ["0"])
        a._pick_tpl("SV5")
        self._spin(0.6)
        self.assertEqual(a.tv_case.item("0", "values")[5], "✎ 已編輯")   # 切過去覆寫還在
        self.assertEqual(a.tv_case.item("1", "values")[5], "Test ID 定義")
        a._case_ovr_clear()
        a._pick_tpl("SV11")
        self._spin(0.3)
        a._case_ovr_clear()

    def test_rail_table_after_capture(self):
        """各 rail Rise／Fall／Δt 整理表：擷取後有 12 條 rail、表頭短到不用橫捲"""
        import time
        from scope_wave_saver.gui import set_sim_window
        set_sim_window(-8, 10)
        try:
            a = self.app
            a.v["folder"].set(self.tmp)
            a.start_capture(count=2)
            t = time.time()
            self._spin(1.0)
            while a.cap.running and time.time() - t < 60:
                self._spin(0.2)
            self._spin(0.5)
            rows = [a.tv_rail.item(i, "values") for i in a.tv_rail.get_children()]
            self.assertEqual(len(rows), 12)
            self.assertEqual(rows[0][0], "VIN")
            self.assertEqual(rows[0][8], "參考")
            self.assertTrue(10.5 < float(rows[0][3]) < 13.5, rows[0])          # 12-02：VIN 電壓平均（V）
            # 0.117（12-10「UI 右半部可以全部拿掉」）：波形檢視／設計對照不畫（右半部不顯示），設計對照圖檔照樣產生（報告用）
            self.assertEqual(len(a.wave.traces), 0)
            self.assertTrue(a._design_src and a._design_src.endswith("PJ2設計對照.png"), a._design_src)
            self.assertTrue(os.path.isfile(a._design_src))
            self.assertEqual(a.tv_rail.heading("電壓 平均", "text"), "V")          # 0.097：畫面只顯示平均，表頭縮成 V
            # HTML 報告 Rail 表有「電壓 V」欄
            with open(__import__("scope_wave_saver.report", fromlist=["x"]).find_report(a.cap.run_dir), encoding="utf-8") as fh:
                self.assertIn("電壓 V", fh.read())
            self.assertTrue(os.path.isfile(os.path.join(a.cap.run_dir, "rail_時序整理.csv")))
            # 結束自動匯出 HTML；工具列「📄 匯出 HTML」可按、看得到
            self.assertTrue(os.path.isfile(__import__("scope_wave_saver.report", fromlist=["x"]).find_report(a.cap.run_dir)))
            self.assertEqual(str(a.btn_html.cget("state")), "normal")
            self.assertTrue(self._shown(a.btn_html))
        finally:
            set_sim_window(-2, 8)

    def test_case_table_select_and_run(self):
        """12-02「這個不是很多個 test case」：case 表一列一個 case，勾選要跑的 → 只跑那些（Test ID 11 勾 1、3）"""
        import csv
        import glob
        import time
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        self.assertTrue(self._shown(a.tv_case))
        self.assertEqual(len(a.tv_case.get_children()), 6)
        a._case_all(False)
        for iid in ("0", "2"):
            a._case_off["SV11"].discard(int(iid))
        a._case_fill()
        arb = a._arb_cfg()
        self.assertEqual((arb["nsweep"], arb["cases"]), (2, [0, 2]))
        self.assertIn("勾 2 個", a.v_case_sum.get())
        a.v["folder"].set(self.tmp)
        # 12-02 全面檢查：④ 啟用、只勾「認到才跑」沒勾「自動 rescan 判定」→ 認碟關卡照樣要做（以前會整個跳過）
        a.v["nvme_on"].set(True)
        a._nvme_toggle()
        a.v["nvme_auto"].set(False)
        self._spin(1.5)
        cfg = a._nvme_cfg()
        self.assertTrue(cfg["auto"] and cfg["gate"] and cfg["pre"])
        self.assertEqual(cfg["host_os"].get("os"), "Windows 11 Pro 24H2")
        a.start_arb_capture(loops=1)
        t = time.time()
        self._spin(1.0)
        while a.cap.running and time.time() - t < 90:
            self._spin(0.2)
        with open(glob.glob(os.path.join(a.cap.run_dir, "TestID_結果.csv"))[0], encoding="utf-8-sig") as f:
            rows = [r for r in csv.reader(f)][1:]
        ran = [r[2] for r in rows if r[5] != "未執行"]
        self.assertEqual(ran, ["1", "3"])
        self.assertTrue(all(r[6] == "PASS" for r in rows if r[5] != "未執行"), rows)     # 每個 case 都有認碟結果
        self.assertTrue(os.path.isfile(os.path.join(a.cap.run_dir, "nvme_開始前.json")))
        with open(__import__("scope_wave_saver.report", fromlist=["x"]).find_report(a.cap.run_dir), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Windows 11 Pro 24H2", html)                                       # 報告的測試主機有作業系統
        a._case_all(False)
        with self.assertRaises(ValueError):
            a._arb_cfg()

    def test_autosave_roundtrip(self):
        a = self.app
        a._pick_tpl("CUSTOM")
        self._spin(0.3)
        a.arb_panel.pick_shape("STEP")
        a.v["prefix"].set("ROUND")
        a.v["ps_volt"].set("7")
        a.v["arb_lb"].set("VIN 12V")                            # 舊版存的標籤 → 開程式改回 CH3
        a.autosave()
        import json
        d = json.load(open(self.st, encoding="utf-8"))
        self.assertEqual(d["prefix"], "ROUND")
        self.assertFalse(any(k.startswith("nvme_host") or k == "nvme_pw" for k in d))   # 不再有 SSH 主機／密碼
        self.assertEqual(d["arb_custom"]["shape"], "STEP")
        a._quit()
        from scope_wave_saver.gui import WaveSaverUI
        self.app = b = WaveSaverUI(demo=True, layout="-", settings=self.st)
        self._spin(0.8)
        self.assertEqual(b.v["prefix"].get(), "ROUND")
        self.assertEqual(b.v["arb_tpl"].get(), "CUSTOM")
        self.assertEqual(b._custom_get().shape, "STEP")
        self.assertEqual(b.v["ps_volt"].get(), "0")             # 電源手動每次從 0 V 開始
        self.assertEqual(b.v["arb_lb"].get(), "CH3")

    def test_os_switch_and_windows_update(self):
        """12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「Linux Windows 切換設定」「然後把 Windows 更新也加入」
        → ④ 測試主機 OS 列（下次開機 Linux／Win11、設為預設、切換並重開、Win11 狀態、Windows 更新）真的有顯示；
        自動認碟沒啟用也看得到；Win11 時 Windows 更新視窗打得開、面板與記錄都有高度"""
        a = self.app
        self.assertFalse(a.nvme_box.winfo_ismapped())          # 自動認碟沒啟用
        row = a.os_row
        self.assertIsNotNone(row)
        # 0.142（12-16「電腦控制選單簡化」）：OS 列收在 ④ 最下面「▸ 更多」（預設收起、不佔空間）；自動認碟沒啟用也打得開
        self.assertTrue(self._shown(a.btn_host_more))
        self.assertFalse(row.winfo_ismapped())
        a.btn_host_more.invoke()
        self._spin(0.3)
        for w in (row, row.pill, row.onoff, row.switch_btn, row.reload_btn, row.win_btn, a.btn_winupd, row.cur_label):
            self.assertTrue(self._shown(w), w)
        self._spin(2.0)
        self.assertIn("DEMO", a.getvar(str(row.cur_label.cget("textvariable"))))
        self.assertIn("disabled", row.switch_btn.state())          # 示範模式不能切
        self.assertIn("disabled", a.btn_winupd.state())            # 沒連 Win11 不能按
        a.v_status.set("")
        a._win_update_open()                                       # 沒連 Win11 → 擋下、說原因
        self.assertIn("Win11", a.v_status.get())
        self.assertIsNone(getattr(a, "_wu_win", None))

        class H:                                                   # 假的 Win11（w2agent）連線
            hello = {"ver": "1.6"}
            cfg = {"agent_net_host": "10.4.0.1", "agent_net_port": 5555, "agent_token": "t"}
            is_network = True

            def is_windows(self):
                return True

        class L:
            S = None

            def __init__(self):
                self.h = H()

            def current(self):
                return self.h

            def _stale(self, h):
                return False
        a.pclink = L()
        a._win_update_open()
        self._spin(0.6)
        w = a._wu_win
        self.assertIsNotNone(w)
        p = a._wu_panel
        for x in (p, p.relay_btn, p.scan_btn, p.inst_btn, p.tree):
            self.assertTrue(self._shown(x), x)
        logs = [c for c in p.master.winfo_children() if c.winfo_class() == "Text"]
        self.assertTrue(logs and self._shown(logs[0]))
        a._win_update_open()                                       # 再按一次：同一個視窗，不開第二個
        self.assertIs(a._wu_win, w)
        a._wu_close()
        self.assertIsNone(a._wu_win)
        a.pclink = None

    def test_pmeas_on_connect(self):
        """12-05「實圖波形要開 P 一起抓」：一連上兩台就開固定 P（實圖有量測列），背景設定步驟顯示 OK"""
        import time
        a = self.app
        t = time.time()
        while time.time() - t < 10:
            self._spin(0.3)
            sent = {m: list(getattr(a.links[m].dev, "sent", []) or []) for m in a.links}
            if all(any("Measure.P1.ParamEngine" in x for x in v) for v in sent.values()):
                break
        self.assertIn('VBS \'app.Measure.P8.Source1 = "C8"\'', sent["8208HD"])
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', sent["6104B"])
        self.assertIn("VBS 'app.Measure.ShowMeasure = True'", sent["6104B"])

    def test_cdm_dialog(self):
        """12-06「多一個 CDM 選單測試（Linux/Windows）」：④ CDM 測試… 鈕有顯示；視窗設定列、All、4 個測項鈕、
        8 個結果格、記錄框都有高度；示範模式跑 All 填滿 8 格；擷取鈕在 CDM 跑時擋下"""
        a = self.app
        a._host_more_show(True)                                    # 0.142：CDM 收在 ④「▸ 更多」
        self._spin(0.3)
        self.assertTrue(self._shown(a.btn_cdm))
        a._nvme_last = ([{"dev": "/dev/nvme1n1", "model": "SSSTC CL5", "serial": "SN-123", "fw": "FW9", "capacity": "3.84 TB",
                          "link": "32GT/s x4", "bdf": "0000:01:00.0"}], None, None)
        a._cdm_open()
        self._spin(0.6)
        st = a._cdm
        # 12-06「效能表單要有碟機資訊」：視窗上有型號／序號／韌體／容量／Link／BDF，CSV 也有
        txt = [c.cget("text") for c in st["info"].winfo_children()]
        for x in ("型號", "SSSTC CL5", "序號", "SN-123", "韌體", "FW9", "容量", "3.84 TB", "Link", "PCIe BDF", "0000:01:00.0"):
            self.assertTrue(any(x in t for t in txt), (x, txt))
        self.assertTrue(self._shown(st["info"]) and all(self._shown(c) for c in st["info"].winfo_children()))
        self.assertIn("示範", st["v"]["os"].get())
        notes = [c for c in a._cdm_win.winfo_children() if c.winfo_class() == "TLabel" and "實際工具" in str(c.cget("text"))]
        self.assertTrue(notes and self._shown(notes[0]))                 # 12-06 說明補充：UI 叫 CDM，Linux 實跑 fio
        self.assertIn("fio", notes[0].cget("text"))
        self.assertEqual(st["v"]["dev"].get(), "/dev/nvme1n1")
        for x in [st["all"], st["log"]] + st["btns"] + st["inputs"] + [c[2] for c in st["cells"].values()]:
            self.assertTrue(self._shown(x), x)
        self.assertEqual(len(st["btns"]), 4)
        self.assertEqual(len(st["cells"]), 8)
        a._cdm_win.update_idletasks()                                # 最下面一列（RND4K Q1T1）不被記錄框蓋住
        last = st["btns"][-1]
        self.assertLessEqual(last.winfo_rooty() + last.winfo_height(), st["log"].winfo_rooty())
        for x in st["inputs"]:                                       # 設定列最右邊（間隔秒）沒被切掉
            self.assertLessEqual(x.winfo_rootx() + x.winfo_width(), a._cdm_win.winfo_rootx() + a._cdm_win.winfo_width())
        st["v"]["mode"].set("read")                                  # 只讀：不跳寫入確認
        st["v"]["runs"].set("1")
        st["v"]["interval"].set("0")
        a._cdm_run(None)
        self.assertTrue(st["run"])
        a.v_status.set("")
        a.start_arb_capture() if hasattr(a, "start_arb_capture") else None
        self._spin(3.0)
        self.assertFalse(st["run"])
        got = {k: c[0].get() for k, c in st["cells"].items()}
        self.assertTrue(all(got[(t, "read")] != "—" for t in ("SEQ1M Q8T1", "SEQ1M Q1T1", "RND4K Q32T16", "RND4K Q1T1")),
                        got)
        self.assertEqual(len(st["rows"]), 4)
        self.assertIn("完成", st["msg"].get())
        p = a._cdm_save()
        body = open(p, encoding="utf-8-sig").read()
        for x in ("型號,SSSTC CL5", "序號,SN-123", "韌體,FW9", "Link,", "PCIe BDF,0000:01:00.0", "RND4K Q1T1"):
            self.assertIn(x, body)
        a._cdm_open()                                                # 再按：同一個視窗
        self.assertIs(a._cdm_win.winfo_exists(), 1)
        a._cdm_close()
        self.assertIsNone(a._cdm_win)


if __name__ == "__main__":
    unittest.main()
