# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者）：
  · 「UI 右半部可以全部拿掉。不會仔細看！主要認碟資訊要明顯」→ 右半部不顯示、左邊佔滿寬度、頂列大字認碟橫幅
  · 「增加 U2／M2 選單…記得 VIN 電壓要對應不同 form factor 輸入」→ ② DUT 規格按鈕、切換套用參數、M.2 > 6 V 拒絕
  · 「Pwrdis 頁面說明探棒通道變動」→ Test ID 13 說明有顯示、擷取設定 C4 = PWRDIS
驗收照使用者規則：量 winfo_ismapped ＋ 實際寬高，不只看 widget 有沒有建立。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 直接 python tests/xxx.py 跑也找得到 scope_wave_saver
    sys.path.insert(0, _ROOT)
HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class FfBannerGuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except (SystemExit, ImportError) as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.geometry("1920x1080+0+0")
        self.app.update()

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _settle(self, s=0.3):
        t0 = time.time()
        while time.time() - t0 < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, w, min_h=4):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > min_h

    def test_right_pane_hidden_left_full_width(self):
        a = self.app
        self._settle()
        self.assertFalse(a.body.right.winfo_ismapped())                       # 右半部拿掉
        self.assertEqual(len(a.body.pw.panes()), 1)
        left = a.body.left
        self.assertTrue(self._shown(left))
        self.assertGreater(left.winfo_width(), a.body.winfo_width() - 30)     # 左邊設定佔滿寬度
        for key in ("arb", "trig", "nvme_cfg"):
            self.assertTrue(self._shown(a.folds[key]), key)
        self.assertFalse(a.wave.winfo_ismapped())                             # 波形檢視不顯示、也不畫
        self.assertIsNone(a._wave_show({"waves": {}}))

    def test_banner_prominent_and_colored(self):
        a = self.app
        self._settle()
        b, lb, tag = a.banner, a.lb_banner, a.lb_banner_tag
        self.assertTrue(self._shown(b, 30))
        self.assertGreater(b.winfo_width(), 1800)                            # 整列寬
        from tkinter import font as tkfont
        self.assertGreaterEqual(tkfont.Font(root=a, font=lb.cget("font")).actual("size"), 16)    # 大字
        self.assertTrue(self._shown(lb, 20))
        self.assertTrue(self._shown(tag, 20))
        self.assertLess(b.winfo_rooty(), a.body.winfo_rooty())                 # 在設定區上面
        d = {"dev": "nvme0n1", "model": "KXG80ZNV960G", "serial": "SN123", "fw": "FW01", "cap_bytes": 960197124096,
             "link": "Gen4 x4"}
        a._nvme_fill({"result": "OK", "drives": [d], "found": 1, "link": "Gen4 x4", "seq": 3, "phase": "上電後"})
        self._settle(0.1)
        self.assertIn("認盤 OK", a.v_banner.get())
        # 0.184：碟的資訊在待測物那一列的「待測 SSD」（五個工具同一個位置），橫幅不重複
        self.assertIn("KXG80ZNV960G", a.dutinfo.full_text())
        self.assertNotIn("KXG80ZNV960G", a.v_banner.get())
        self.assertEqual(a.dutinfo.state, "ok")
        self.assertEqual(tag.cget("text"), "✓ 認碟 OK")
        self.assertEqual(lb.cget("bg").lower(), "#dafbe1")                     # PASS 綠底
        self.assertTrue(a.v_banner_t.get())
        a._nvme_fill({"result": "掉盤", "drives": [], "found": 0, "seq": 4, "phase": "上電後"})
        self._settle(0.1)
        self.assertEqual(tag.cget("text"), "✗ 認碟 FAIL")
        self.assertEqual(lb.cget("bg").lower(), "#ffebe9")                     # FAIL 紅底
        self.assertEqual(a.dutinfo.state, "fail")                              # 待測 SSD 跟著變紅（12-19「若有出現 fail，待測物即時資訊也會跟著變」）
        self.assertEqual(a.dutinfo.lb.cget("bg").lower(), "#cf222e")
        a._nvme_fill({"result": "OK", "drives": [d], "found": 1, "link": "Gen4 x4", "seq": 5, "phase": "上電後"})
        self._settle(0.1)
        self.assertEqual(a.dutinfo.state, "ok")                                # 又認到 → 回到碟的資訊
        self.assertIn("KXG80ZNV960G", a.dutinfo.full_text())
        self.assertTrue(self._shown(lb, 20))

    def test_ff_selector_apply_and_lock(self):
        a = self.app
        self._settle()
        for k, btn in a.ff_btns.items():
            self.assertTrue(self._shown(btn, 20), k)
            self.assertGreater(btn.winfo_width(), 120, k)
        self.assertTrue(self._shown(a.lb_ff_note, 8))
        # 12-10 21:28「輸出通道可以改小，formfactor 改大」：DUT 規格按鈕比輸出通道按鈕大（字、寬、高）
        from tkinter import font as tkfont
        fsz = lambda w: tkfont.Font(root=a, font=w.cget("font")).actual("size")       # noqa: E731
        ff, ch = a.ff_btns["M2"], a.arb_ch_btns[3]
        self.assertTrue(self._shown(ch, 10))
        self.assertGreaterEqual(fsz(ff), 15)
        self.assertLessEqual(fsz(ch), 10)
        self.assertGreater(ff.winfo_height(), ch.winfo_height() * 1.6)
        self.assertGreater(ff.winfo_width(), ch.winfo_width())
        self.assertIn("\n", ff.cget("text"))                                   # 兩行：M.2／PJ2 · VIN 3.3 V
        self.assertEqual(a.v_ff.get(), "M2")                                   # 每次開程式預設 M.2
        self.assertEqual(a.v["arb_SV10_vin"].get(), "3.3")
        self.assertEqual(a.ff_btns["M2"].cget("relief"), "sunken")
        a._ff_pick("U2")
        self._settle(0.4)
        self.assertEqual(a.v_ff.get(), "U2")
        self.assertEqual(a.ff_btns["U2"].cget("relief"), "sunken")
        self.assertEqual({a.v[f"arb_{t}_vin"].get() for t in ("SV3", "SV4", "SV5", "SV10", "SV11", "SV12", "SV13")}, {"12"})
        self.assertEqual((a.v["arb_SV5_v1"].get(), a.v["arb_SV5_rv1"].get(), a.v["arb_SV5_step"].get(),
                          a.v["arb_SV5_hlo"].get(), a.v["arb_SV5_hstep"].get()), ("4", "9", "0.5", "7.5", "0.1"))
        self.assertEqual(a.v["arb_SV10_pct"].get(), "80/85/90/95/100/105/110/115/120")
        self.assertEqual(a.v["ff_applied"].get(), "U2")
        a._pick_tpl("SV10")
        self._settle(0.2)
        cfg = a._arb_cfg()                                                     # U.2 12 V：允許
        self.assertEqual(cfg["chans"][0]["p"]["vin"], "12")
        a.v_ff.set("M2")                                                       # 只切按鈕、參數還是 12 V → 安全鎖
        with self.assertRaises(ValueError) as e:
            a._arb_cfg()
        self.assertIn("6 V", str(e.exception))
        a.v["ps_volt"].set("12")
        a.psu_dc(None)
        self.assertIn("拒絕", a.v_ps_read.get())
        a.v_ff.set("U2")
        a._ff_pick("M2")
        self._settle(0.3)
        self.assertEqual(a.v["arb_SV10_vin"].get(), "3.3")
        self.assertEqual(a.v["arb_SV10_pct"].get(), "90/92.5/95/100/105/107.5/110")
        self.assertEqual(a._arb_cfg()["chans"][0]["p"]["vin"], "3.3")

    def test_restart_after_u2_defaults_m2(self):
        """上次存的是 U.2 → 重開程式一律回 M.2（參數也改回）"""
        a = self.app
        a._ff_pick("U2")
        self._settle(0.3)
        a.autosave()
        a._quit()
        from scope_wave_saver.gui import WaveSaverUI
        self.app = b = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        b.update()
        self.assertEqual(b.v_ff.get(), "M2")
        self.assertEqual(b.v["arb_SV12_vin"].get(), "3.3")
        self.assertEqual(b.v["ff_applied"].get(), "M2")

    def test_first_launch_keeps_custom_m2_fields(self):
        """0.116 的設定檔（沒有 ff_applied、VIN 全是 3.3 V、Test ID 10 % 改過）→ 第一次開 0.117 視為 M.2，改過的欄位不動"""
        import json
        a = self.app
        a._quit()
        p = os.path.join(self.tmp, "old.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"arb_params": {"arb_SV10_pct": "95/100/105", "arb_SV10_vin": "3.3"}}, f)
        from scope_wave_saver.gui import WaveSaverUI
        self.app = b = WaveSaverUI(demo=True, layout="-", settings=p)
        b.update()
        self.assertEqual(b.v["arb_SV10_pct"].get(), "95/100/105")
        self.assertEqual((b.v_ff.get(), b.v["ff_applied"].get()), ("M2", "M2"))

    def test_pwrdis_probe_hint_and_c4(self):
        a = self.app
        a._pick_tpl("SV13")
        self._settle(0.4)
        def hints(key):
            return [w for w in a.arb_par.winfo_children() if key in str(w.cget("text") if "text" in w.keys() else "")]
        hint = hints("輔 6104B C4：探棒接繼電器 CH3 COM")                           # 0.179：繼電器 CH3 自動切（預設）
        self.assertEqual(len(hint), 1)
        self.assertTrue(self._shown(hint[0], 10))
        self.assertIn("不用換探棒", hint[0].cget("text"))
        self.assertNotIn("探棒要夾回 VSTR", hint[0].cget("text"))
        a.v["rl_c4_ch"].set("無")                                                  # 沒接這一路 → 照舊人工換探棒
        self._settle(0.4)
        hint = hints("探棒通道變動")
        self.assertEqual(len(hint), 1)
        self.assertTrue(self._shown(hint[0], 10))
        self.assertIn("自動確認 C4 開著", hint[0].cget("text"))
        self.assertIn("探棒要夾回 VSTR", hint[0].cget("text"))                     # 0.171：C4 平常量 VSTR
        a.v["rl_c4_ch"].set("3")
        self._settle(0.2)
        cfg = a._capture_cfg()
        self.assertIn((4, "PWRDIS"), cfg["chans"]["6104B"])
        self.assertIn("C4 PWRDIS", a._legend())
        a._pick_tpl("SV3")
        self._settle(0.2)
        self.assertIn((4, "VSTR"), a._capture_cfg()["chans"]["6104B"])             # 0.171：C4 = VSTR


if __name__ == "__main__":
    unittest.main()
