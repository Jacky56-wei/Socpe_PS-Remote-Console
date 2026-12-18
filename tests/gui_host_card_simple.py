# -*- coding: utf-8 -*-
"""0.142（12-16 使用者：「可以把底下電腦控制選單簡化 重開機/關機/PWRSW 都可以留，留這幾次常用的即可」
「碟機資訊上面有顯示了 底下是不用了」）：④ 測試主機卡只顯示常用的，其他收進最下面「▸ 更多」（預設收起、收起不留空白）；
④ 右邊碟機資訊框不顯示。1920×1080 實際量 winfo_ismapped ＋ 尺寸。

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a python -m pytest tests/gui_host_card_simple.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"
COMMON = {"↻ 立刻 rescan", "⏻ 重開主機…", "⏻ 關機…", "💡 PWR_SW", "💡 C4 切換"}          # ④ 主區只留這幾顆（＋「▸ 更多」）


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class HostCardSimpleTest(unittest.TestCase):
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
        self.app._apply_fold(fold="conn,arb,trig", unfold="nvme_cfg")    # ④ 拉到畫面裡
        self._spin(0.3)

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
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4 and w.winfo_width() > 10

    def _buttons(self, root):
        out, st = [], [root]
        while st:
            w = st.pop()
            st += w.winfo_children()
            if w.winfo_class() == "TButton" and w.winfo_ismapped():
                out.append(w)
        return out

    def _nvme_on(self):
        a = self.app
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        self._spin(0.8)

    def test_common_only_and_more_collapsed(self):
        a = self.app
        self._nvme_on()
        card = a.folds["nvme_cfg"]
        # 常用的真的顯示：測試主機列（rescan／重開主機／關機）、繼電器 PWR_SW 列、認到才跑、每個 case 重開、預期 link
        for w in (a.host_btn_row, a.btn_nvme_now, a.btn_host_reboot, a.btn_host_off, a.relay_row, a.btn_pwrsw,
                  a.relay_c4_row, a.btn_c4_relay, a.btn_host_more):                   # 0.179：繼電器 C4 訊號那一列也在常用區
            self.assertTrue(self._shown(w), w)
        self.assertGreater(a.btn_host_off.winfo_rootx(), a.btn_host_reboot.winfo_rootx())   # 關機在重開主機右邊
        body = card.body
        texts = {str(b.cget("text")) for b in self._buttons(body)}
        more_txt = str(a.btn_host_more.cget("text"))
        self.assertTrue(more_txt.startswith("▸ 更多"), more_txt)
        self.assertEqual(texts, COMMON | {more_txt}, texts)                # 配對／Windows 更新／CDM／切換並重開都不在主區
        for k in ("nvme_gate", "nvme_reboot_each", "rl_sw_auto"):
            self.assertIn(k, a.v)
        # 不常用的收起來：不顯示、不佔空間
        for w in (a.host_more_box, a.os_row, a.btn_winupd, a.btn_cdm, a.btn_host_pair, a.cb_nvme_auto, a.reboot_how_row):
            self.assertFalse(w.winfo_ismapped(), w)
        # 碟機資訊框不顯示、不分左右
        self.assertFalse(a.nvme_info.winfo_ismapped())
        self.assertFalse(hasattr(a, "nvme_split"))
        # 順序：自動認碟設定在「▸ 更多」上面；收起時卡片底下沒有空白（更多鈕就是最後一列）
        a.update_idletasks()
        self.assertLess(a.nvme_box.winfo_rooty(), a.host_more_bar.winfo_rooty())
        bottom = a.host_more_bar.winfo_rooty() + a.host_more_bar.winfo_height()
        self.assertLessEqual(body.winfo_rooty() + body.winfo_height() - bottom, 12, "④ 收起時底下留白")

    def test_more_expand_collapse_no_blank(self):
        a = self.app
        self._nvme_on()
        card = a.folds["nvme_cfg"]
        h0 = card.winfo_height()
        a.btn_host_more.invoke()
        self._spin(0.4)
        self.assertTrue(str(a.btn_host_more.cget("text")).startswith("▾ 收起"))
        for w in (a.host_more_box, a.os_row, a.btn_winupd, a.btn_cdm, a.btn_host_pair, a.cb_nvme_auto, a.reboot_how_row,
                  a.os_row.switch_btn, a.os_row.win_btn):
            self.assertTrue(self._shown(w), w)
        self.assertEqual(a.host_more_box.winfo_rooty(),
                         a.host_more_bar.winfo_rooty() + a.host_more_bar.winfo_height(), "更多內容不在更多鈕正下方")
        h1 = card.winfo_height()
        self.assertGreater(h1, h0 + 150)
        self.assertLessEqual(abs((h1 - h0) - a.host_more_box.winfo_height()), 2, "展開多出的高度 ≠ 更多內容高度")
        for b in self._buttons(a.host_more_box):                          # 按鈕字沒被切
            self.assertGreaterEqual(b.winfo_width(), b.winfo_reqwidth() - 2, b.cget("text"))
        a.btn_host_more.invoke()
        self._spin(0.4)
        self.assertFalse(a.host_more_box.winfo_ismapped())
        self.assertEqual(card.winfo_height(), h0)                         # 收回原本高度（不留空白）

    def test_more_without_nvme(self):
        """自動認碟沒勾：④ 只剩勾選框＋「▸ 更多」；OS 切換／CDM 照樣打得開（以前就不管勾不勾都看得到）"""
        a = self.app
        self.assertFalse(a.nvme_box.winfo_ismapped())
        self.assertTrue(self._shown(a.btn_host_more))
        a._host_more_show(True)
        self._spin(0.3)
        for w in (a.os_row, a.btn_cdm, a.btn_host_pair):
            self.assertTrue(self._shown(w), w)
        a.v["nvme_on"].set(True)                                          # 再勾自動認碟：設定區排在「更多」上面
        a._nvme_toggle(start=False)
        self._spin(0.5)
        a.update_idletasks()
        self.assertLess(a.nvme_box.winfo_rooty(), a.host_more_bar.winfo_rooty())
        self.assertLess(a.host_more_bar.winfo_rooty(), a.host_more_box.winfo_rooty())

    def test_host_line_only_os(self):
        """12-16 使用者：「電腦主機資訊只要顯示作業系統是那個即可（連線成功顯示）」→ ④ 主機列連上只寫作業系統；
        沒連上寫狀態；agent 版本、連線方式、CPU… 放滑鼠提示"""
        from unittest import mock
        a = self.app
        self._nvme_on()
        t = time.time()
        while not getattr(a, "_host_os", None) and time.time() - t < 10:
            self._spin(0.2)
        self.assertTrue(self._shown(a.lb_host_line))
        self.assertEqual(a.v_host_line.get(), "✓ Windows 11 Pro 24H2（示範）")     # 示範主機的作業系統
        tip = a._host_line_tip()
        for k in ("CPU", "主機板", "作業系統"):
            self.assertIn(k, tip)

        class L:                                                   # 假的實機連線
            state = "ok"

            def linux_state(self):
                return self.state

            def where(self):
                return "ETH 10.4.0.1:5555"
        demo0, L0 = a.demo, a.pclink
        try:
            a.demo, a.pclink = False, L()
            a._host_os = {"os": "Ubuntu 24.04.1 LTS", "kernel": "6.8.0-45-generic", "cpu": "AMD Ryzen 7"}
            self.assertEqual(a._host_line_text(), "✓ Ubuntu 24.04.1 LTS")
            for bad in ("u2agent", "10.4.0.1", "6.8.0", "Ryzen"):            # 只寫作業系統
                self.assertNotIn(bad, a._host_line_text())
            self.assertIn("10.4.0.1", a._host_line_tip())                     # 細節在提示
            a._host_os = None                                       # 剛連上、還沒讀到 os-release → 先寫 Linux
            with mock.patch("u2core.agenticon.chip_text", lambda _L, short=False: "Linux" if short else "Linux · u2agent 1.6"):
                self.assertEqual(a._host_line_text(), "✓ Linux")
            a.pclink.state = "lost"
            self.assertEqual(a._host_line_text(), "⚠ 斷線，重新連線中…")
            a.pclink.state = "off"
            self.assertEqual(a._host_line_text(), "等開機／自動連線中…")
        finally:
            a.demo, a.pclink = demo0, L0


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class RelayMapTest(unittest.TestCase):
    """12-16 使用者：「PSON 會用 ch1；PWRSW 會用 ch4」「要變更控制 channel 連同 all in test／SPOR UI」
    → 舊設定檔的 PWR_SW 通道（以前預設 CH2）開程式一次改成 CH4；改過之後使用者再改的照存"""

    def _app(self, saved):
        import json
        from scope_wave_saver.gui import WaveSaverUI
        tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = tmp
        st = os.path.join(tmp, "settings.json")
        with open(st, "w", encoding="utf-8") as f:
            json.dump(saved, f)
        a = WaveSaverUI(demo=True, layout="-", settings=st)
        self.addCleanup(lambda: a._quit())
        a.update()
        return a, st

    def test_old_settings_moved_to_ch4_once(self):
        import json
        a, st = self._app({"rl_sw_ch": "2", "rl_sw_wr": "NC"})
        self.assertEqual((a.v["rl_sw_ch"].get(), a.v["rl_sw_wr"].get()), ("4", "NO"))   # 「PWRSW:COM-NO」
        a.autosave()
        with open(st, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual((d["rl_sw_ch"], d["relay_map"]), ("4", "1216"))

    def test_after_move_user_choice_kept(self):
        a, _st = self._app({"rl_sw_ch": "3", "rl_sw_wr": "NC", "relay_map": "1216"})
        self.assertEqual((a.v["rl_sw_ch"].get(), a.v["rl_sw_wr"].get()), ("3", "NC"))

    def test_wiring_marks_pson(self):
        from scope_wave_saver import wiringspec as WS
        a, _st = self._app({})
        self.assertEqual(a._pson_ch(), 1)
        spec = WS.build_spec({}, relay={"ch": "4", "wr": "NO", "backend": "USB 繼電器", "pson": "1"})
        g = next(x for x in spec["groups"] if x.get("name") == "USB 繼電器")
        ports = [ln[0] for ln in g["lines"]]
        self.assertIn("CH4 COM", ports)
        self.assertTrue(any(p.startswith("CH1") for p in ports), ports)              # 同一塊板 CH1 = PS_ON# 標出來
        guide = dict(WS.guide_sections({}, relay={"ch": "4", "wr": "NO", "pson": "1"}))
        txt = " ".join(next(v for k, v in guide.items() if k.startswith("5.")))
        self.assertIn("CH1 接 ATX PS_ON#", txt)


if __name__ == "__main__":
    unittest.main()
