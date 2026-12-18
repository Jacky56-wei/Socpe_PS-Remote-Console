# -*- coding: utf-8 -*-
"""0.091：② 多「Test ID 4 Power sequence」「Test ID 13 PWRDIS」；13，選了 case 表 8 列（PWRDIS-1～8）、接線／觸發提醒有顯示、觸發斜率 Falling；排程吃 13×n"""
from __future__ import annotations

import os
import tempfile
import time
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
        while time.time() - t0 < 3 and len(a.tv_case.get_children()) != 9:
            a.update()
            time.sleep(0.05)
        self.assertEqual(len(a.tv_case.get_children()), 9)
        hint = [w for w in a.arb_par.winfo_children() if "DUT 供電通道" in str(w.cget("text") if "text" in w.keys() else "")
                and "PWRDIS 通道" in str(w.cget("text"))]
        self.assertEqual(len(hint), 1)
        self.assertTrue(self._shown(hint[0]))
        # 0.116（12-10「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」）：兩個通道欄位真的顯示
        kids = a.arb_par.winfo_children()
        for t in ("DUT 供電通道（0 = 主機板）", "PWRDIS 通道"):
            lb = [w for w in kids if w.winfo_class() == "TLabel" and str(w.cget("text")) == t]
            self.assertEqual(len(lb), 1, t)
            self.assertTrue(self._shown(lb[0]), t)
        ents = [w for w in kids if w.winfo_class() == "TEntry"
                and str(w.cget("textvariable")) in (str(a.v["arb_SV13_vch"]), str(a.v["arb_SV13_pch"]))]
        self.assertEqual(len(ents), 2)
        for e in ents:
            self.assertTrue(self._shown(e))
            self.assertGreater(e.winfo_width(), 30)
        self.assertEqual((a.v["arb_SV13_pch"].get(), a.v["arb_SV13_vch"].get()), ("3", "1"))
        ch0 = a.v["arb_ch"].get()
        a.v["arb_ch"].set("1")                                  # 上面選 CH1（其他 Test ID 的 DUT VIN）
        try:
            self.assertEqual(a._arb_cfg()["chans"][0]["ch"], 3)   # PWRDIS 照自己的參數打在 CH3
        finally:
            a.v["arb_ch"].set(ch0)
        if not getattr(a, "_trig_slope_user", False):
            self.assertEqual(a.v["trig_slope"].get(), "NEG")
        self.assertEqual(a._sched_parse("13×2, 4, 10"), [("SV13", 2), ("SV4", 1), ("SV10", 1)])

    def test_tid4_button(self):
        """12-09「Power sequence 也加入」：② 多一顆 Test ID 4，選了 case 表 Power On／Off；
        0.141 預設多第三列「Power Off 第二張（RSTn ↓ 觸發）」→ 3 列（第二張時基空白 → 2 列）"""
        import time
        a = self.app
        b = a.arb_tpl_btns["SV4"]
        self.assertTrue(self._shown(b))
        self.assertIn("Power sequence", b.cget("text"))
        a._pick_tpl("SV4")
        t0 = time.time()
        while time.time() - t0 < 3 and len(a.tv_case.get_children()) != 3:
            a.update()
            time.sleep(0.05)
        self.assertEqual(len(a.tv_case.get_children()), 3)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class HangPopupGuiTest(Tid13GuiTest):
    """0.092：主機沒連回 → 提示視窗真的顯示；連回自動關"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_popup_show_close(self):
        a = self.app
        a._hang_popup({"seq": 13, "why": "第 13 次開主機 180 s 沒連回"})
        a.update()
        w = a._hang_win
        self.assertTrue(w.winfo_ismapped())
        self.assertGreater(w.winfo_height(), 100)
        txt = " ".join(str(c.cget("text")) for c in w.winfo_children() if "text" in c.keys())
        self.assertIn("長按測試主機電源鍵 5 秒", txt)
        self.assertIn("暫停", a.v_status.get() + txt)
        self.assertTrue(a._host_alive_fn()())                   # 示範模式一直連著
        a._hang_close()
        a.update()
        self.assertIsNone(a._hang_win)


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class DutOnGuiTest(Tid13GuiTest):
    """0.093：④「M.2 DUT 上電時機」下拉真的顯示；選「主機開機瞬間上電」→ nvme cfg dut_on = boot"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_dut_on_combo(self):
        from scope_wave_saver.gui import DUT_ON
        a = self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(unfold="nvme_cfg")
        a.update()
        cbs = []

        def walk(w):
            for c in w.winfo_children():
                if c.winfo_class() == "TCombobox" and str(c.cget("textvariable")) == str(a.v["nvme_dut_on_v2"]):
                    cbs.append(c)
                walk(c)
        walk(a)
        self.assertEqual(len(cbs), 1)
        self.assertTrue(self._shown(cbs[0]), "下拉沒顯示")
        self.assertGreater(cbs[0].winfo_width(), 60, "下拉被擠扁")
        self.assertEqual(a.v["nvme_dut_on_v2"].get(), DUT_ON[1])   # 12-09「採用 1 方式」→ 預設開機瞬間上電
        a.v["nvme_on"].set(True)
        a.v["nvme_dut_on_v2"].set(DUT_ON[1])
        self.assertEqual(a._nvme_cfg()["dut_on"], "boot")
        a.v["nvme_dut_on_v2"].set(DUT_ON[0])
        self.assertEqual(a._nvme_cfg()["dut_on"], "off")


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class RelayRowGuiTest(Tid13GuiTest):
    """0.094：④ 繼電器列（通道＋接法、💡 點一下、自動救主機）真的顯示；nvme cfg 帶 pwrsw。
    0.115（12-10 使用者：「pson 就不控制」「Pson 只留給 SPOR host power on 用」）：只剩 PWR_SW（沒有 PS_ON 通道／💡 PS_ON）"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_relay_row(self):
        from scope_wave_saver import gui as G
        a = self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(unfold="nvme_cfg")
        a.update()
        rw = a.relay_row
        self.assertTrue(self._shown(rw), "繼電器列沒顯示")
        kids = rw.winfo_children()
        btns = [c for c in kids if c.winfo_class() == "TButton"]
        self.assertEqual([b.cget("text") for b in btns], ["💡 PWR_SW"])            # 沒有 💡 PS_ON
        for b in btns:
            self.assertTrue(self._shown(b), b.cget("text"))
            self.assertGreater(b.winfo_width(), 40)
        cbs = [c for c in kids if c.winfo_class() == "TCombobox"]
        self.assertEqual(len(cbs), 2)                                                # PWR_SW 通道＋接法
        for c in cbs:
            self.assertTrue(self._shown(c))
        chk = [c for c in kids if c.winfo_class() == "TCheckbutton"]                # 「卡住 → 自動救」在同一列
        self.assertTrue(chk and self._shown(chk[0]))
        labels = " ".join(str(c.cget("text")) for c in kids if c.winfo_class() == "TLabel")
        # 0.142（12-16「PSON 會用 ch1；PWRSW 會用 ch4」）：PS_ON# 只標出是哪一路（All in Test 用），沒有 PS_ON 的按鈕／通道選單
        self.assertIn("CH1 = PS_ON#", labels)
        self.assertTrue(self._shown(a.lb_pson_ch))
        self.assertNotIn("1", tuple(a.cb_pwrsw_ch.cget("values")))               # PS_ON# 那一路不能選成 PWR_SW
        self.assertEqual(tuple(a.cb_pwrsw_ch.cget("values")), ("無", "2", "3", "4"))
        self.assertLessEqual(rw.winfo_x() + rw.winfo_reqwidth(), rw.master.winfo_width() + 2, "繼電器列超出框")
        for k in ("rl_sw_ch", "rl_sw_wr", "rl_sw_auto"):
            self.assertIn(k, G.SAVE_KEYS)
        for k in ("rl_ps_ch", "rl_ps_wr", "nvme_reboot_how"):                       # PS_ON 設定不存、不讀
            self.assertNotIn(k, G.SAVE_KEYS)
            self.assertNotIn(k, a.v)
        self.assertEqual((a.v["rl_sw_ch"].get(), a.v["rl_sw_wr"].get()), ("4", "NO"))   # 0.142：4 路板 PWR_SW CH4
        a.v["rl_sw_ch"].set("無")
        self.assertIsNone(a._nvme_cfg()["pwrsw"])                  # PWR_SW 沒設 → 不自動救
        logs = []
        log0, a.log = a.log, (lambda m, *_k, **_kw: logs.append(str(m)))
        try:
            a.v["rl_sw_ch"].set("1")                               # 舊設定檔手改成 PS_ON# 那一路 → 開始前 log 警告（照跑）
            self.assertTrue(callable(a._nvme_cfg()["pwrsw"]))
        finally:
            a.log = log0
        self.assertTrue(any("PS_ON#" in m and "CH4" in m for m in logs), logs)
        a.v["rl_sw_ch"].set("2")
        fn = a._nvme_cfg()["pwrsw"]
        self.assertTrue(callable(fn))
        ok, _m = fn(lambda *_: None, None, on_off=lambda: "")
        self.assertTrue(ok)
        a.v["rl_sw_auto"].set(False)
        self.assertIsNone(a._nvme_cfg()["pwrsw"])


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class C4RelayGuiTest(Tid13GuiTest):
    """0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）：
    ④「繼電器 C4 訊號」列真的顯示；通道衝突不給開始；Test ID 13 示範跑一輪 → 吸合、跑完放開；其他 Test ID → 只放開"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def _host_card(self):
        a = self.app
        a.geometry("1920x1080+0+0")
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(fold="conn,arb,trig,env", unfold="nvme_cfg")
        for _ in range(8):
            a.update()
            time.sleep(0.05)

    def test_row_shown(self):
        from scope_wave_saver import gui as G
        a = self.app
        self._host_card()
        rw = a.relay_c4_row
        for w in (rw, a.cb_c4_ch, a.btn_c4_relay, a.lb_c4_relay):
            self.assertTrue(self._shown(w), w)
            self.assertGreaterEqual(w.winfo_width(), w.winfo_reqwidth() - 2, w)                 # 字沒被切
        self.assertGreater(rw.winfo_rooty(), a.relay_row.winfo_rooty())                         # 在 PWR_SW 那一列下面
        self.assertLessEqual(a.lb_c4_relay.winfo_rootx() + a.lb_c4_relay.winfo_width(), rw.winfo_rootx() + rw.winfo_width())
        self.assertEqual(a.v["rl_c4_ch"].get(), "3")                                            # 預設 CH3
        self.assertEqual(tuple(a.cb_c4_ch.cget("values")), ("無", "2", "3", "4"))               # PS_ON# 那一路不能選
        self.assertEqual(str(a.btn_c4_relay.cget("text")), "💡 C4 切換")
        self.assertIn("COM = 6104B C4 探棒、NC = VSTR、NO = PWRDIS", str(a.lb_c4_relay.cget("text")))
        self.assertIn("rl_c4_ch", G.SAVE_KEYS)

    def test_channel_conflicts(self):
        a = self.app
        self.assertEqual((a._c4_relay_ch(), a._c4_relay_why(), a._c4_relay_spec()), (3, "", "3"))
        self.assertTrue(callable(a._c4_fn()))
        a.v["rl_c4_ch"].set("4")                                                                # = PWR_SW → 切 C4 會按到電源鍵
        self.assertIn("跟 PWR_SW 同一路", a._c4_relay_why())
        self.assertIsNone(a._c4_fn())
        self.assertEqual(a._c4_relay_spec(), "")
        a.v["rl_c4_ch"].set("1")                                                                # 舊設定檔手改成 PS_ON#
        self.assertIn("PS_ON#", a._c4_relay_why())
        self.assertIsNone(a._c4_fn())
        a.v["rl_c4_ch"].set("無")
        self.assertEqual((a._c4_relay_ch(), a._c4_relay_why()), (None, ""))
        self.assertIsNone(a._c4_fn())
        a.v["rl_c4_ch"].set("2")                                                                # Test ID 7 ripple board 預設 CH2
        arb7 = {"chans": [{"tpl": "SV7", "p": {"brd": "2"}}]}
        self.assertIn("AC ripple board relay 選 CH2", a._c4_relay_why(arb7))
        self.assertEqual(a._c4_relay_why({"chans": [{"tpl": "SV7", "p": {"brd": "0"}}]}), "")
        a.v["rl_c4_ch"].set("3")
        self.assertEqual(a._c4_relay_why(arb7), "")

    def test_conflict_blocks_start(self):
        a = self.app
        a._pick_tpl("SV13")
        a.update()
        a.v["rl_c4_ch"].set("4")
        a.start_arb_capture(loops=1)
        a.update()
        self.assertIsNone(a.cap)
        self.assertIn("跟 PWR_SW 同一路", a.v_status.get())

    def test_probe_note_follows_setting(self):
        a = self.app
        a._pick_tpl("SV13")
        a.update()

        def note():
            return " ".join(str(w.cget("text")) for w in a.arb_par.winfo_children() if w.winfo_class() == "TLabel")
        self.assertIn("繼電器 CH3 COM（NC = VSTR、NO = PWRDIS IO）", note())
        self.assertIn("不用換探棒", note())
        a.v["rl_c4_ch"].set("無")
        for _ in range(5):
            a.update()
        self.assertIn("探棒要夾回 VSTR", note())
        self.assertNotIn("不用換探棒", note())

    def _run(self, tpl):
        a = self.app
        t = time.time()
        while time.time() - t < 20 and not (all(ln.up for ln in a.links.values()) and a.psu is not None and a.psu.up):
            a.update()                                                                          # 示範儀器連上才開始
            time.sleep(0.05)
        a.v["folder"].set(self.tmp)
        a._pick_tpl(tpl)
        a.update()
        a.v["nvme_on"].set(False)
        a._nvme_toggle(start=False)
        p = {k: a.v[f"arb_{tpl}_{k}"].get() for k, *_r in a._T.FIELDS.get(tpl, [])}
        rows = a._T.case_rows(tpl, p)
        a._case_off[tpl] = {r[0] for r in rows[1:]}                                             # 只跑第一個 case
        a._sim_c4 = []
        logs = []
        log0 = a.log
        a.log = lambda m, *k, **kw: (logs.append(str(m)), log0(m, *k, **kw))[1]
        try:
            a.start_arb_capture(loops=1)
            t = time.time()
            self.assertIsNotNone(a.cap, a.v_status.get())
            while a.cap is not None and a.cap.running and time.time() - t < 240:
                a.update()
                time.sleep(0.05)
            for _ in range(10):
                a.update()
                time.sleep(0.05)
        finally:
            a.log = log0
        self.assertFalse(a.cap is not None and a.cap.running, "擷取沒跑完")
        return [on for _t, on in a._sim_c4], logs

    def test_tid13_demo_switches_and_releases(self):
        states, logs = self._run("SV13")
        self.assertEqual(states, [True, False], logs[-12:])                                     # 吸合（PWRDIS）→ 跑完放開（VSTR）
        self.assertTrue(any("繼電器 C4 訊號" in m and "輔 C4 量 PWRDIS" in m for m in logs), logs)
        self.assertTrue(any("繼電器 C4 訊號" in m and "回到 VSTR" in m for m in logs), logs)
        i_sw = next(i for i, m in enumerate(logs) if "輔 C4 量 PWRDIS" in m)
        i_cap = next((i for i, m in enumerate(logs) if "第 1 次" in m or "Case 1" in m), len(logs))
        self.assertLess(i_sw, i_cap)                                                            # 先切好才擷取

    def test_other_tid_demo_only_releases(self):
        states, logs = self._run("SV10")
        self.assertEqual(states, [False], logs[-12:])
        self.assertTrue(any("繼電器 C4 訊號" in m and "輔 C4 量 VSTR" in m for m in logs), logs)


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class RebootHowGuiTest(Tid13GuiTest):
    """0.096：④ 每個 case 怎麼重開測試主機。0.115：只有「OS 關機 → PWR_SW 開機」（文字列，不再有下拉）；
    PWR_SW 沒設 → 不能自動重開（不再退回 PS_ON 斷電重開）"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_reboot_how(self):
        from scope_wave_saver import gui as G
        a = self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(unfold="nvme_cfg")
        a._host_more_show(True)                                  # 0.142：重開方式說明收在 ④「▸ 更多」
        a.update()
        rw = a.reboot_how_row
        self.assertTrue(self._shown(rw), "重開方式列沒顯示")
        self.assertFalse([c for c in rw.winfo_children() if c.winfo_class() == "TCombobox"])   # 沒有下拉
        lb = [c for c in rw.winfo_children() if c.winfo_class() == "TLabel"]
        self.assertTrue(lb and self._shown(lb[0]))
        self.assertGreater(lb[0].winfo_width(), 150, "文字被擠扁")
        self.assertIn(G.REBOOT_TXT, lb[0].cget("text"))
        self.assertIn("PS_ON 不控制", lb[0].cget("text"))
        self.assertFalse(hasattr(G, "REBOOT_HOW"))
        self.assertEqual(a._reboot_sw_ch(), 4)                     # 0.142：4 路板 PWR_SW CH4
        logs = []
        fn = a._host_reboot_fn()
        ok, _m = fn(logs.append, None)
        self.assertTrue(ok)
        self.assertIn("PWR_SW", logs[0])
        a.v["rl_sw_ch"].set("無")
        self.assertIsNone(a._reboot_sw_ch())


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class RightPaneSimpleTest(Tid13GuiTest):
    """0.097（12-09「可以把右側視窗再簡化」）：Rail 時序表只顯示平均、不用橫捲；更新／即時更新只在實機畫面顯示"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_right_pane(self):
        """0.117（12-10「UI 右半部可以全部拿掉。不會仔細看」）：右半部不顯示（Rail 表、實機畫面設定照舊，只是不放畫面）"""
        from scope_wave_saver import gui as G
        a = self.app
        a.geometry("1920x1080+0+0")
        a.update()
        self.assertEqual(tuple(a.tv_rail["displaycolumns"]), G.RAIL_SHOW)
        self.assertFalse(a.body.right.winfo_ismapped())
        self.assertFalse(a.tv_rail.winfo_ismapped())
        self.assertFalse(a.shot_opts.winfo_ismapped())
        self.assertFalse(a.v["fmt_csv_v2"].get())                    # 12-09「測試資料太大」→ CSV 預設不存
        self.assertTrue(a.v["fmt_trc"].get())


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class SplitPaneGuiTest(Tid13GuiTest):
    """0.097（12-09「有文字太長造成錯位」「所有子視窗都可以手動縮放」）：
    ④ 設定／碟機資訊、② case 表／ARB 預覽中間是可拖曳分隔條；碟機資訊不再被擠小。
    0.110 ② 預覽拿掉、0.142 ④ 碟機資訊拿掉 → 兩邊都不再分割"""
    def test_button_cases_hint(self):
        pass

    def test_tid4_button(self):
        pass

    def test_nvme_split(self):
        """0.142（12-16 使用者：「碟機資訊上面有顯示了 底下是不用了」）：④ 不再分設定／碟機資訊（分隔條一起拿掉），
        設定列佔整個 ④ 寬度、每列都放得下（不超出框）；碟機資訊元件照建不顯示"""
        a = self.app
        a.geometry("1920x1080+0+0")
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(unfold="nvme_cfg")
        for _ in range(5):
            a.update()
        self.assertFalse(hasattr(a, "nvme_split"))
        self.assertFalse(a.nvme_info.winfo_ismapped())
        self.assertTrue(self._shown(a.nvme_box))
        for rw in (a.host_btn_row, a.relay_row):
            self.assertTrue(self._shown(rw))
            self.assertLessEqual(rw.winfo_reqwidth(), a.nvme_box.winfo_width() + 2, "列比 ④ 寬（錯位）")

    def test_arb_case_table_no_preview(self):
        """0.110（12-10 使用者：「UI 這裡都可刪了」）：② case 表下面的 ARB 預覽圖拿掉（分隔條也拿掉），case 表 12 列、真的顯示"""
        from scope_wave_saver import gui as G
        a = self.app
        a.geometry("1920x1080+0+0")
        a._apply_fold(unfold="arb")
        a._pick_tpl("SV10")
        for _ in range(8):
            a.update()
        self.assertFalse(hasattr(a, "cv_arb"))
        self.assertFalse(hasattr(a, "arb_split"))
        self.assertTrue(self._shown(a.tv_case))
        self.assertEqual(int(a.tv_case.cget("height")), G.CASE_ROWS)
        self.assertGreaterEqual(a.tv_case.winfo_height(), 12 * 18)              # 12 列真的有高度
        self.assertLessEqual(a.arb_tid.winfo_height(), 515)                     # ② 不比以前（表 6 列＋預覽圖）高
        self.assertTrue(len(a.tv_case.get_children()) >= 7)
        a._arb_preview()                                                        # 刷新照常：case 表、摘要
        self.assertTrue(a.v_arb_sum.get())
        self.assertNotIn("預覽", a.v_case_sum.get())                            # 提示文字不再寫「點一列看預覽」
