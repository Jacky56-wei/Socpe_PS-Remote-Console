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
        self.assertIsNotNone(self.env, "溫度卡沒建起來")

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
        """0.174（12-18「可跟 plp+misc io ui 一樣」「su-221/gl840 可參考PLP+MISC IO UI Lite ui 排版，要統一」）：
        三張卡片一列（溫度條件｜溫箱 SU-221｜溫度記錄 GL840）＋ NVMe SMART 溫度卡，真的顯示、不超出、按鈕字沒被切"""
        c1, c2, c3 = e.cards
        k = e.ctl
        # 0.184（12-19「勾了啟動溫度，才跳出 su-221/GL840 設定頁面，這樣版面可以大點」）：沒勾只留溫度條件卡（補滿整列）
        e.v_on.set("0")
        e.refresh()
        self._spin(0.3)
        self.assertFalse(c2.winfo_ismapped() or c3.winfo_ismapped())
        self.assertTrue(self._shown(c1) and self._shown(e.card_sm))
        self.assertGreaterEqual(c1.winfo_width(), e.box.winfo_width() - 4)
        self.assertTrue(str(e.ck.cget("command")))                                      # 勾了 → 馬上 refresh（不等輪詢）
        e.v_on.set("1")
        e.refresh()
        self._spin(0.3)
        for w in (c1, c2, c3, e.card_sm, e.ent_temps, e.ent_tol, e.ent_hold, e.ck, k.e_com, k.b_conn, k.e_sv, k.b_run, k.b_stby,
                  k.b_tool, e.btn_gl, e.btn_names, e.btn_sm, c1.pill, c2.pill, c3.pill, e.card_sm.pill, e.lb_aen):
            self.assertTrue(self._shown(w), w)
        self.assertIsNone(c1.title)                                                      # 0.183：標題位置放大字勾選（同 Lite 0.7.3）
        self.assertEqual([c.title.cget("text") for c in e.cards[1:]], ["溫箱 SU-221", "溫度記錄 GL840"])
        from u2core import chamberpanel as CP
        self.assertIs(e.ck.master, c1.head)
        self.assertEqual(c1.head.pack_slaves()[:2], [e.ck, c1.pill])                     # 勾選 → 狀態標籤
        self.assertEqual((c1.cget("bg").upper(), c1.cget("highlightbackground").upper()), (CP.BAR_BG, CP.BAR_BD))
        self.assertEqual(int(c1.cget("highlightthickness")), 2)
        self.assertEqual(c1.body.cget("bg").upper(), CP.BAR_BG)
        self.assertLess(e.ck.winfo_rooty(), e.ent_temps.winfo_rooty())                    # 勾選在上一列、溫度點在下一列
        self.assertEqual((str(e.ck.cget("text")), str(k.b_run.cget("text")), str(k.b_tool.cget("text"))),
                         ("🌡 啟動溫箱環溫測試", "設溫", "進階…"))                       # 0.178：字同 All in Test
        from tkinter import font as tkfont, ttk
        from u2core import chamberpanel as CP
        self.assertEqual(str(e.ck.cget("text")), CP.CK_TEXT)
        f = tkfont.Font(root=a, font=ttk.Style(a).lookup("EnvCk.TCheckbutton", "font"))
        self.assertEqual((f.actual("size"), f.actual("weight")), (15, "bold"))           # 0.183：15 pt（同 Lite 0.7.3）
        self.assertGreaterEqual(e.ck.winfo_width(), e.ck.winfo_reqwidth() - 2)           # 字沒被切
        self.assertGreaterEqual(e.ck.winfo_height(), e.ck.winfo_reqheight() - 2)
        self.assertLessEqual(e.ck.winfo_rootx() + e.ck.winfo_width(), c1.winfo_rootx() + c1.winfo_width())
        self.assertEqual((str(e.btn_gl.cget("text")), str(e.btn_names.cget("text"))), ("連線", "通道…"))
        self.assertEqual(a.v["cham_temps"].get(), "25")                                  # 預設同 Lite
        self.assertEqual([c.pill.cget("text") for c in e.cards], ["溫箱未連線", "未連線", "未連線"])   # 勾著（上面勾的）、還沒連
        self.assertEqual(len({c.winfo_rooty() for c in e.cards}), 1)                     # 三張同一列
        self.assertLess(c1.winfo_rootx() + c1.winfo_width(), c2.winfo_rootx() + 1)
        self.assertLess(c2.winfo_rootx() + c2.winfo_width(), c3.winfo_rootx() + 1)
        self.assertGreater(e.card_sm.winfo_rooty(), c1.winfo_rooty() + c1.winfo_height() - 1)
        card = a.env_box
        for c in (c3, e.card_sm):
            self.assertLessEqual(c.winfo_rootx() + c.winfo_width(), card.winfo_rootx() + card.winfo_width(), "卡片超出")
        for b in (e.btn_gl, e.btn_names, e.btn_sm, k.b_conn, k.b_run, k.b_stby, k.b_tool):
            self.assertGreaterEqual(b.winfo_width(), b.winfo_reqwidth() - 2)
        self.assertFalse(e.btn_drv.winfo_ismapped())                                     # 連線失敗才出現
        self.assertEqual((len(e.gl_rows()), len(e.sm_rows())), (20, 18))                 # GL840 20 ch（同 Lite）；SMART 18 組
        e._gl_err = "USBError: no backend"
        e.refresh()
        self._spin(0.2)
        self.assertTrue(self._shown(e.btn_drv))
        self.assertEqual(c3.pill.cget("text"), "連線失敗")
        self.assertGreaterEqual(e.btn_drv.winfo_width(), e.btn_drv.winfo_reqwidth() - 2)
        self.assertLessEqual(e.btn_drv.winfo_rootx() + e.btn_drv.winfo_width(), c3.winfo_rootx() + c3.winfo_width())

    def test_position_under_test_id(self):
        """0.184（12-19「把溫度移到上方」→ 選「照功耗 Lite 那張」）：溫度卡在 ② 裡、Test ID 按鈕下面、參數上面（同四個 Lite）"""
        a, e = self.app, self.env
        self.assertIs(e.box.master, a.env_box)
        self.assertIs(a.folds["env"], a.folds["arb"])                                   # 舊名：展開 env = 展開 ②
        self.assertNotIn("⑤", "".join(str(getattr(f, "title", "")) for f in a.left_stack.winfo_children()))
        tid_btm = max(b.winfo_rooty() + b.winfo_height() for b in a.arb_tpl_btns.values())
        self.assertGreaterEqual(a.env_box.winfo_rooty(), tid_btm - 1)
        self.assertLessEqual(a.env_box.winfo_rooty() + a.env_box.winfo_height(), a.arb_body.winfo_rooty() + 1)
        e.v_on.set("1")
        e.refresh()
        self._spin(0.3)
        self.assertTrue(all(self._shown(c) for c in e.cards + [e.card_sm]))
        self.assertLessEqual(e.cards[0].winfo_rooty() + e.cards[0].winfo_height(), 1080)
        a.lb_cham_chip.event_generate("<Button-1>")                                     # 頂列溫度標籤 → 打開 ②
        a._apply_fold(fold="arb")
        self._spin(0.2)
        self.assertFalse(e.cards[0].winfo_ismapped())
        a._apply_fold(unfold="env")
        self._spin(0.3)
        self.assertTrue(e.cards[0].winfo_ismapped())

    def test_inst_row_same_12(self):
        """0.184（12-19「一起把所有的lite 這面排列方式統一」→「全部列一樣的儀器」，範圍含 ScopeWaveSaver）：
        ① 列同一份 12 項、同順序，1920×1080 一列放得下；用不到的灰字「不用」"""
        from scope_wave_saver import instrow
        a = self.app
        a._apply_fold(unfold="conn")
        self._spin(1.5)
        names = [a.inst_name[k].cget("text") for k, _n in instrow.INST]
        self.assertEqual(names, ["8208HD", "第二台示波器", "測試主機", "GL840", "N6705", "SU-221", "USB 繼電器", "LW-9642", "T3AFG",
                                 "LCR", "Binho", "DUT UART"])
        xs = [a.inst_chip[k].winfo_rootx() for k, _n in instrow.INST]
        self.assertEqual(xs, sorted(xs))
        for k, _n in instrow.INST:
            c = a.inst_chip[k]
            self.assertTrue(self._shown(c), k)
            self.assertGreaterEqual(c.winfo_width(), c.winfo_reqwidth() - 2, k)
        st = a.inst_strip
        self.assertLessEqual(st.winfo_reqwidth(), st.winfo_width())
        last = a.inst_chip["uart"]
        btn = [w for w in st.winfo_children() if w.winfo_class() == "TButton"][0]
        self.assertLess(last.winfo_rootx() + last.winfo_width(), btn.winfo_rootx())
        txt = {k: a.inst_txt[k].get() for k, _n in instrow.INST}
        for k in ("wind", "lcr", "binho", "uart", "cham", "fg"):                        # 本工具沒有／沒勾溫箱／不是 Test ID 7
            self.assertEqual(txt[k], "不用", k)
            self.assertEqual(a.inst_name[k].cget("fg"), instrow.OFF_FG, k)
        for k in ("scope", "scope2", "linux", "n6705"):
            self.assertEqual(txt[k], "模擬", (k, txt))
        self.assertIn("模擬", txt["relay"])                                              # PWR_SW CH4、C4 訊號 CH3
        self.assertIn("Abnormal VIN Test 用不到", a._inst_tip("lcr"))
        self.assertIn("SLAVE 輔", a._inst_tip("scope2"))
        e = self.env
        e.auto.on.set(True)                                                             # 勾溫箱 → SU-221 要用
        self._spin(1.3)
        self.assertEqual(a.inst_txt["cham"].get(), "未連線")
        e.auto.on.set(False)
        a._pick_tpl("SV7")                                                              # Test ID 7 → T3AFG 要用
        self._spin(1.3)
        self.assertNotEqual(a.inst_txt["fg"].get(), "不用")
        a._pick_tpl("SV3")
        a.v["rl_sw_ch"].set("無")
        a.v["rl_c4_ch"].set("無")
        self._spin(1.3)
        self.assertEqual(a.inst_txt["relay"].get(), "不用")

    def test_chamber_state_and_chip(self):
        from u2core import chamberpanel as CP
        e, a = self.env, self.app
        e.auto.on.set(False)
        self._spin(1.3)
        self.assertEqual(e.cham_state()[0], "off")
        self.assertFalse(a.lb_cham_chip.winfo_ismapped())
        a.v["cham_temps"].set("0/25/38/50")
        self._spin(1.3)
        self.assertEqual(e.cham_state()[0], "manual")                                   # 沒勾＋多個溫度 → 每點人工設溫
        self.assertEqual(a.v_cham_chip.get(), "🌡 人工設溫 0/25/38/50 °C")
        e.auto.on.set(True)
        self._spin(1.3)
        self.assertEqual(e.v_on.get(), "1")
        self.assertEqual(e.cards[0].pill.cget("text"), "溫箱未連線")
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
        self.assertEqual([c.pill.cget("text") for c in e.cards[:2]], ["自動控溫", "模擬連線"])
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

    def test_gl840_row_under_smart(self):
        """0.184（12-19「底下可以再多一排 GL840 EACH 溫度，這樣可即時看差異」「SMART 是 FW 讀溫度，GL840 是貼於 IC 表面讀溫度」）：
        SMART 卡下面一排 GL840 每一路（勾了「量」的全部，GL840 卡放不下的「另 N 路」這裡也看得到）；沒連 → 一行灰字提示"""
        e = self.env
        e.refresh()
        self._spin(0.3)
        self.assertTrue(self._shown(e.row_gl2) and self._shown(e.lb_gl2_off))           # 沒連：提示
        self.assertFalse(e.chips_gl2.winfo_ismapped())
        self.assertEqual(e.card_sm.title.cget("text"), "NVMe SMART 溫度（FW 讀）")
        self.assertTrue(e.connect(wait=True))
        for _i in range(30):
            self._spin(0.3)
            if e._gl_now():
                break
        e.refresh()
        self._spin(0.5)
        want = [n for n, _v in e._gl_now()]
        self.assertGreaterEqual(len(want), 4)
        self.assertEqual(e.chips_gl2.shown(), want)                                      # 每一路都在
        self.assertFalse(e.lb_gl2_off.winfo_ismapped())
        self.assertEqual(e.lb_gl2_more.cget("text"), "")
        self.assertGreater(e.row_gl2.winfo_rooty(), e.chips_sm.winfo_rooty())           # 在 SMART 那排下面
        for f, _n, x in e.chips_gl2.items:
            if f.winfo_manager():
                self.assertGreaterEqual(x.winfo_width(), x.winfo_reqwidth() - 1)        # 數字沒被切
        # 12-19「上下溫度可以 ALIGN 位置嗎」：上下兩排同一欄對齊（SMART 讀值是示範假資料 → 有幾格比幾格）
        e.show_smart({"health": {"smart": {"temp": 38, "s1": 41, "s2": 40, "soc": 45, "nand0": 40, "nand1": 41}}})
        e.refresh()
        self._spin(0.4)
        up = [f.winfo_rootx() for f, _n, _x in e.chips_sm.items if f.winfo_manager()]
        dn = [f.winfo_rootx() for f, _n, _x in e.chips_gl2.items if f.winfo_manager()]
        n = min(len(up), len(dn))
        self.assertGreaterEqual(n, 4)
        self.assertEqual(up[:n], dn[:n])

    def test_gl840_names_and_snapshot(self):
        e = self.env
        self.assertTrue(e.connect(wait=True))                                           # 示範 = 模擬 GL840
        d = e.open_gl_names()                                                           # 12-18「多一個channel name」
        self._spin(0.5)
        self.assertTrue(self._shown(d))
        self.assertTrue(self._shown(d.b_ok) and self._shown(d.b_cancel) and self._shown(d.lb_note))
        self.assertEqual(len(d.v), 20)
        self.assertLessEqual(d.winfo_rooty() + d.winfo_height(), 1080)
        self.assertGreaterEqual(d.b_ok.winfo_width(), d.b_ok.winfo_reqwidth() - 2)
        d.v[0]["name"].set("Controller")                                                # 跟 CH2 同名 → 不給存
        d.save()
        self.assertTrue(d.winfo_exists())
        self.assertEqual(d.msg.cget("text"), "名稱重複：Controller")
        d.v[0]["name"].set("VCC_CAP")                                                   # 「要能輸入溫度通道名」
        d.v[1]["en"].set(False)
        d.save()
        self._spin(0.2)
        self.assertFalse(d.winfo_exists())
        import json
        saved = json.loads(e.S.tab_var("plp_health", "plp_health.temps", "").get())    # 跟 Lite／All in Test 同一份
        self.assertEqual((saved[0]["name"], saved[1]["en"], len(saved)), ("VCC_CAP", False, 20))
        sel = e.prepare()
        self.assertEqual(sel["gl840"][0], "VCC_CAP")
        self.assertNotIn("Controller", sel["gl840"])
        snap = e.snapshot()
        self.assertIn("VCC_CAP", snap["gl840"])
        self.assertIsInstance(snap["gl840"]["VCC_CAP"], float)
        self._spin(6)                                                                   # 每 5 s 讀一次 → 卡片小方塊
        self.assertEqual(e.cards[2].pill.cget("text"), "已連線")
        self.assertEqual(str(e.btn_gl.cget("text")), "中斷")
        shown = e.chips.shown()
        self.assertEqual(shown[0], "VCC_CAP")
        self.assertNotIn("Controller", shown)
        n = len(e.gl_channels())
        self.assertEqual(e.cards[2].right.cget("text"), f"另 {n - len(shown)} 路" if n > len(shown) else "")   # 不切一半
        for f, _nm, _x in e.chips.items:
            if f.winfo_manager():
                self.assertLessEqual(f.winfo_rootx() + f.winfo_width(), e.chips.winfo_rootx() + e.chips.winfo_width() + 1)
        d = e.open_gl_names()
        self._spin(0.3)
        self.assertNotEqual(d.cur[0].cget("text"), "—")                                 # 視窗裡看得到目前溫度
        d.destroy()

    def test_gl_old_setting_migrated(self):
        """0.143–0.173 本工具另存的 scope.gl840_ch（10 ch）→ 共用設定還沒設過才搬一次"""
        import json
        from scope_wave_saver.envcard import merge_rows
        e = self.env
        old = [{"name": f"OLD{i}", "tc": "K", "lim": "", "en": i < 2} for i in range(10)]
        e.S.tab_var("plp_health", "plp_health.temps", "").set("")
        e.S.tab_var("scope", "gl840_ch", "").set(json.dumps(old))
        e._migrate_gl()
        self.assertEqual([n for _i, n in e.gl_channels()], ["OLD0", "OLD1"])
        self.assertEqual(len(e.gl_rows()), 20)
        e.S.tab_var("scope", "gl840_ch", "").set(json.dumps([dict(old[0], name="NEWER")]))
        e._migrate_gl()                                                                 # 已經有共用設定 → 不再蓋
        self.assertEqual(e.gl_rows()[0]["name"], "OLD0")
        e.S.tab_var("plp_health", "plp_health.temps", "").set(json.dumps(merge_rows("", e.H.DEF_CH)))

    def test_smart_dialog_and_chips(self):
        e, a = self.env, self.app
        d = e.open_sm_names()
        self._spin(0.5)
        self.assertTrue(self._shown(d))
        self.assertEqual(len(d.v), 18)
        self.assertLessEqual(d.winfo_rooty() + d.winfo_height(), 1080)
        d.v[1]["en"].set(False)
        d.v[0]["name"].set("SSD T")
        d.save()
        self.assertEqual(e.smart_sel()[0], ["temp", "SSD T"])
        self.assertNotIn("s1", [k for k, _n in e.smart_sel()])
        e.show_smart({"health": {"smart": {"temp": 38, "s1": 41, "soc": 45}}})
        self._spin(1.2)
        self.assertEqual(e.chips_sm.shown(), ["SSD T", "SoC"])
        self.assertEqual(e.card_sm.pill.cget("text"), "自動認碟沒開")
        a.v["nvme_on"].set(True)
        self._spin(1.2)
        self.assertEqual(e.card_sm.pill.cget("text"), "每個 case 記錄")
        d = e.open_sm_names()
        d.v[1]["en"].set(True)
        d.v[0]["name"].set("SSD 溫度 (SMART)")
        d.save()

    def test_plan_modes(self):
        """同 Lite plpenv.begin：實機勾了但溫箱沒連／模擬連線 → 不能開始；沒勾＋多個溫度 → 人工設溫"""
        from u2core import chamberpanel as CP
        e, a = self.env, self.app
        S = a._chamS()
        e.auto.on.set(False)
        a.v["cham_temps"].set("25")
        self.assertEqual(e.plan()[0::3], (None, ""))
        a.v["cham_temps"].set("0/25")
        self.assertEqual(e.plan()[0], "manual")
        a.v["cham_temps"].set("25/x")
        self.assertIn("溫度點填錯", e.plan()[3])
        a.v["cham_temps"].set("0/25")
        e.auto.on.set(True)
        self.assertIn("沒有連線", e.plan(demo=False)[3])
        self.assertEqual(e.plan(demo=True)[0], "manual")                                # 示範：照人工設溫跑（不跳窗）
        CP.com_var(S).set("")
        self.assertTrue(CP.connect(S)[0])
        self.assertIn("模擬連線", e.plan(demo=False)[3])
        m, ch, ts, why = e.plan(demo=True)
        self.assertEqual((m, ts, why), ("auto", [0.0, 25.0], ""))
        self.assertIsNotNone(ch)

    def test_manual_temps_run_each(self):
        """沒勾啟動溫箱環溫測試、溫度點 2 個 → 每個溫度確認後跑一輪（確認窗用假的回答）；取消 → 停止"""
        a, e = self.app, self.env
        e.auto.on.set(False)
        a.v["cham_temps"].set("0/25")
        asked, runs = [], []

        class FakeCap:
            run_dir = None
            running = False

        def fake_start(count=None, arb=None, temp=None):
            runs.append(temp)
            a.cap = FakeCap()
            a.after(30, lambda: a._temp_done and a._temp_done.set())
        ans = [True, True]
        try:
            with mock.patch.object(a, "_ask_temp", lambda t: (asked.append(t), ans.pop(0))[1]), \
                    mock.patch.object(a, "start_capture", fake_start):
                a.start_arb_capture(loops=1)
                self.assertTrue(a._temp_active)
                t = time.time()
                while a._temp_active and time.time() - t < 30:
                    self._spin(0.1)
                self.assertEqual((asked, runs), ([0.0, 25.0], [0.0, 25.0]))
                self.assertIn("全部跑完（人工設溫）", a.v_status.get())
                asked.clear(), runs.clear()
                ans[:] = [False]
                a.start_arb_capture(loops=1)
                t = time.time()
                while a._temp_active and time.time() - t < 30:
                    self._spin(0.1)
                self.assertEqual((asked, runs), ([0.0], []))
                self.assertIn("沒有確認", a.v_status.get())
        finally:
            a.cap = None

    def test_old_default_temps_migrated(self):
        """存檔是舊預設 0/25/38/50 又沒勾自動控溫 → 25（一次）；有勾或自己改過的不動"""
        a, e = self.app, self.env
        e.auto.on.set(False)
        a.v["cham_temps"].set("0/25/38/50")
        a._env_temps_mig("0/25/38/50")
        self.assertEqual(a.v["cham_temps"].get(), "25")
        a.v["cham_temps"].set("0/25/50")
        a._env_temps_mig("0/25/50")
        self.assertEqual(a.v["cham_temps"].get(), "0/25/50")
        e.auto.on.set(True)
        a.v["cham_temps"].set("0/25/38/50")
        a._env_temps_mig("0/25/38/50")
        self.assertEqual(a.v["cham_temps"].get(), "0/25/38/50")

    def test_vendor_flag(self):
        e, a = self.env, self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        self.assertTrue(e.vendor_on())                                                  # 同 All in Test：SoC／NAND 預設勾
        self.assertTrue(a._nvme_cfg()["vendor_temps"])
        rows = e.sm_rows()
        keep = [dict(r) for r in rows]
        for i in range(9, 18):
            rows[i]["en"] = False
        e.sm_save(rows)
        self.assertFalse(a._nvme_cfg()["vendor_temps"])
        self.assertEqual([k for k, _n in e.smart_sel()], ["temp"] + [f"s{i}" for i in range(1, 9)])
        e.sm_save(keep)

    def test_install_driver_button(self):
        e = self.env
        with mock.patch("u2core.usbdriver.ensure", lambda log=None, **k: (True, "already")):
            e.btn_drv.invoke()
            t = time.time()
            while "USB 驅動" not in e.v_gl_st.get() and time.time() - t < 5:
                self._spin(0.1)
        self.assertEqual(e.v_gl_st.get(), "USB 驅動：已是 libusbK（免裝）")
        self._spin(0.3)
        self.assertEqual(e.cards[2].right.cget("text"), "USB 驅動：已是 libusbK（免裝）")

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
            with mock.patch.object(a, "_temp_plan", lambda: ("auto", FakeCh(), [0.0, 25.0], "")), \
                    mock.patch.object(a, "start_arb_capture", fake_start):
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
        rows = e.gl_rows()
        rows[0]["name"] = "VCC_CAP"
        e.gl_save(rows)
        self.assertIsNone(e.dev)                                                         # 溫度點流程開始前自己連 GL840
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
