# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者，21:34–21:39）：
  · 「實測環境圖旁多一個連線接線圖操作說明，點開後彈開視窗說明」
  · 「加入實測環境圖 有兩處重複」「留上面那個」
  · 「加入排程那排也要明顯」
  · 「測試時 test case 可以自動滾動往下拉並顯示目前測試 case」「不然不知當下測試進度到哪」
驗收照使用者規則：量 winfo_ismapped ＋ 實際寬高，不只看 widget 有沒有建立。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import types
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 直接 python tests/xxx.py 跑也找得到 scope_wave_saver
    sys.path.insert(0, _ROOT)
HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class ProgressWiringGuiTest(unittest.TestCase):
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
            from u2core import envphoto as EP
            EP.clear()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s=0.3):
        t0 = time.time()
        while time.time() - t0 < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, w, min_h=4):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > min_h

    def _all(self, w):
        out, st = [], [w]
        while st:
            x = st.pop()
            out.append(x)
            st += x.winfo_children()
        return out

    def test_photo_button_once_and_manager(self):
        import tkinter as tk
        a = self.app
        a._apply_fold(unfold="conn")
        self._spin()
        btns = [w for w in self._all(a) if w.winfo_class() == "TButton" and "加入實測環境圖" in str(w.cget("text"))
                and w.winfo_toplevel() is a and w.winfo_ismapped()]
        self.assertEqual(len(btns), 1)                                           # 只剩頂列那一個
        self.assertIs(btns[0].master, a.envphoto_ctl)
        self.assertIsNone(a.envphoto_panel)
        before = set(a.winfo_children())
        a.envphoto_ctl.nlab.event_generate("<Button-1>")                        # 點「已選 N 張」→ 縮圖／說明／移除
        self._spin(0.4)
        win = next(w for w in a.winfo_children() if w not in before and isinstance(w, tk.Toplevel))
        self.assertTrue(win.winfo_ismapped())
        self.assertGreater(win.winfo_width(), 500)
        win.destroy()

    def test_wiring_guide_next_to_photo(self):
        a = self.app
        b = a.btn_wiring
        self.assertTrue(self._shown(b, 15))
        self.assertIs(b.master, a.dut_bar)
        kids = a.dut_bar.pack_slaves()
        self.assertEqual(kids.index(b), kids.index(a.envphoto_ctl) + 1)          # 緊接在實測環境圖那組後面
        self.assertEqual(b.cget("text"), "連線接線圖操作說明…")
        self.assertFalse(any("接線圖" in str(w.cget("text")) for w in a.btn_arb.master.winfo_children()
                             if w.winfo_class() == "TButton"))                   # 工具列不再另放一顆
        a._pick_tpl("SV13")
        self._spin(0.3)
        win = a.show_wiring()
        self._spin(0.8)
        self.assertTrue(win.winfo_ismapped())
        self.assertGreater(win.winfo_width(), 900)
        self.assertGreater(win.winfo_height(), 500)
        self.assertTrue(win.cv.winfo_ismapped())
        self.assertGreater(win.cv.winfo_height(), 200)
        self.assertGreater(len(win.cv.find_all()), 50)                          # 接線圖真的畫了
        self.assertTrue(win.txt.winfo_ismapped())
        self.assertGreater(win.txt.winfo_height(), 100)
        txt = win.txt.get("1.0", "end")
        for t in ("1. N6705C 供電", "2. 主示波器 8208HD", "3. 輔示波器 HDO6104B", "4. 兩台觸發線（BNC，兩條都常態接著）",
                  "5. USB 繼電器", "6. 測試主機", "7. 實拍照片與報告",
                  # 0.179：C4 探棒接繼電器 CH3 COM（NC = VSTR、NO = PWRDIS），Test ID 13 自動切
                  "C4 探棒（電壓探棒）接 USB 繼電器 CH3 COM", "程式自動吸合 → C4 量 PWRDIS", "不用換探棒",
                  "加入實測環境圖"):
            self.assertIn(t, txt, t)
        self.assertNotIn("探棒要夾回 VSTR", txt)
        self.assertIn("Test ID 13", win.title())
        win.destroy()

    def test_schedule_row_prominent(self):
        a = self.app
        a._apply_fold(unfold="arb")
        self._spin()
        r = a.sched_bar
        """0.175：排程列排版同 PLP-MISC-IO-Lite（淺藍底細框、LOOP、右邊說明），1920×1080 全部顯示、不重疊、字沒切"""
        self.assertTrue(self._shown(r, 28))
        self.assertGreater(r.winfo_width(), 900)
        self.assertEqual(r.cget("bg").upper(), "#EAF6FD")
        self.assertEqual(str(a.btn_sched.cget("text")), "▶ 排程開始")
        ws = (a.ent_sched, a.btn_sched_add, a.btn_sched_clr, a.ent_sched_loop, a.btn_sched, a.lb_sched_hint)
        for w in ws:
            self.assertTrue(self._shown(w, 16), w)
            self.assertGreaterEqual(w.winfo_width(), w.winfo_reqwidth() - 2, w)
        xs = [(w.winfo_rootx(), w.winfo_rootx() + w.winfo_width()) for w in ws]
        for (_a0, a1), (b0, _b1) in zip(xs, xs[1:]):
            self.assertLessEqual(a1, b0 + 1)                                  # 由左到右、不重疊
        self.assertLessEqual(xs[-1][1], r.winfo_rootx() + r.winfo_width())
        a.v["sched"].set("10×1, 3×1")
        self._spin(0.2)
        self.assertTrue(self._shown(a.lb_sched_sum, 10))
        self.assertEqual(a._sched_items(), [("SV10", 1), ("SV3", 1)])
        a.v["sched_loop"].set("2")
        self._spin(0.2)
        self.assertEqual(a._sched_items(), [("SV10", 1), ("SV3", 1)] * 2)
        self.assertIn("排程 4 項", a.v_sched_sum.get())
        a.v["sched_loop"].set("0")
        self._spin(0.2)
        self.assertIn("LOOP 要填 1～99", a.v_sched_sum.get())
        a.sched_start()
        self.assertIsNone(a._sched)                                           # LOOP 填錯 → 不開始
        self.assertIn("LOOP 要填", a.v_status.get())
        a.v["sched_loop"].set("1")

    def test_loop_in_case_row(self):
        """12-10 21:56「循環次數可以移至 test case 那行」：Test ID → 循環在 case 表標題列；自訂 ARB → 留在下面那一行（不會兩個都出現）"""
        a = self.app
        a._apply_fold(unfold="arb")
        a._pick_tpl("SV10")
        self._spin(0.4)
        self.assertTrue(self._shown(a.loop_tid, 10))
        self.assertTrue(self._shown(a.spin_loops, 10))
        hdr = a.loop_tid.master
        self.assertTrue(any(w.winfo_class() == "TLabel" and str(w.cget("text")) == "Test case" for w in hdr.winfo_children()))
        self.assertFalse(a.loop_cus.winfo_ismapped())
        a.v["arb_loops"].set("3")
        self.assertEqual(a.spin_loops.get(), "3")
        a._pick_tpl("CUSTOM")
        self._spin(0.5)
        self.assertTrue(self._shown(a.loop_cus, 10))                              # 自訂 ARB：下面那一行
        self.assertFalse(a.loop_tid.winfo_ismapped())
        a._pick_tpl("SV3")
        self._spin(0.3)
        self.assertFalse(a.loop_cus.winfo_ismapped())
        self.assertTrue(self._shown(a.loop_tid, 10))

    def test_current_case_scroll_and_strip(self):
        a = self.app
        a.geometry("1920x820+0+0")
        a._apply_fold(unfold="arb")
        a._pick_tpl("SV3")
        self._spin(0.5)
        kids = a.tv_case.get_children("")
        self.assertGreaterEqual(len(kids), 20)
        inner = a.body.page
        cv = inner.master
        cv.yview_moveto(0)
        a.tv_case.yview_moveto(0)
        self._spin(0.3)
        iid = kids[19]
        self.assertEqual(a.tv_case.bbox(iid), "")                                 # 一開始第 20 列在表外
        a.cap = types.SimpleNamespace(cfg={"count": len(kids)}, running=True, run_dir="")
        a._run_tpl, a._run_case, a._run_t0 = "SV3", None, None
        a._on_cap("progress", {"state": "waiting", "case_idx": int(iid), "round": 1, "n": 19})
        self._spin(0.6)
        bb = a.tv_case.bbox(iid)
        self.assertTrue(bb)                                                       # 表內捲到那一列
        y0 = a.tv_case.winfo_rooty() + bb[1]
        self.assertGreaterEqual(y0, cv.winfo_rooty())                             # 整頁也捲到看得到那一列
        self.assertLessEqual(y0 + bb[3], cv.winfo_rooty() + cv.winfo_height())
        self.assertIn("st_run", a.tv_case.item(iid, "tags"))
        self.assertTrue(a.v_case_now.get().startswith(f"▶ 目前 Case {a.tv_case.item(iid, 'values')[1]}（第 20／"))
        self.assertFalse(a.lb_case_now.winfo_ismapped())                          # 0.184：目前 case 只在頂列橫幅寫一次
        nxt = kids[22]                                                            # 接下來的 case 也看得到（不是卡在表的最底）
        self.assertTrue(a.tv_case.bbox(nxt))
        # 0.184：頂列大字進度併進橫幅（同 Lite：一條橫幅 = 判定＋目前 case）
        self.assertTrue(self._shown(a.lb_banner, 20))
        self.assertGreater(a.banner.winfo_width(), 1500)
        self.assertLess(a.banner.winfo_rooty(), a.body.winfo_rooty())
        self.assertIn(f"（第 20／{len(kids)} 個）", a.v_banner.get())
        self.assertIn("Test ID 3", a.v_banner.get())
        a._case_now_clear()
        self._spin(0.2)
        self.assertNotIn("Test ID 3", a.v_banner.get())
        self.assertFalse(a.lb_case_now.winfo_ismapped())
        a.cap = None


if __name__ == "__main__":
    unittest.main()
