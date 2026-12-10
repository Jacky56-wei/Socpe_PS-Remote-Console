# -*- coding: utf-8 -*-
"""0.089（12-09 使用者：「請把環境照片改進去」「照片加入html」）：
待測物列（測試人員後面）有「加入實測環境圖…」「全部清除」「已選 N 張」，畫面真的顯示（winfo_ismapped＋高度）；
匯出 HTML 先選整輪資料夾（可選搬走的舊資料夾），重產的報告「測試環境照片」段落內嵌照片。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/gui_smoke_envphoto.py
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class EnvPhotoGuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
            from u2core import envphoto
        except (SystemExit, ImportError) as e:
            self.skipTest(str(e))
        self.EP = envphoto
        self.EP.clear()
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self.app.update()

    def tearDown(self):
        self.EP.clear()
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _shown(self, w):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4

    def test_controls_after_operator(self):
        a = self.app
        ctl = a.envphoto_ctl
        self.assertIsNotNone(ctl)
        self.assertIs(ctl.master, a.dut_bar)
        kids = a.dut_bar.pack_slaves()
        self.assertGreater(kids.index(ctl), kids.index(a.ent_dut["operator"]))
        for w in list(ctl.winfo_children()):
            self.assertTrue(self._shown(w), w)
        p = os.path.join(self.tmp, "env.png")
        with open(p, "wb") as f:
            f.write(PNG)
        self.EP.add_paths([p])
        a.update()
        self.assertEqual(ctl.nlab.cget("text"), "已選 1 張")
        self.assertEqual(str(a.btn_html.cget("state")), "normal")      # 一開程式就能按（選舊資料夾重產）

    def test_no_big_panel_manager_on_click(self):
        """0.117（12-10「加入實測環境圖 有兩處重複」「留上面那個」「加入圖片不用顯示太大區域，不然底下會變很擠」）：
        ① 不再放照片面板；加照片主畫面只改「已選 N 張」，下面的區塊不會被擠；點「已選 N 張」才開縮圖／說明／移除視窗（同一份清單）"""
        import tkinter as tk
        a = self.app
        self.assertIsNone(a.envphoto_panel)
        a._apply_fold(unfold="conn")
        a.update()
        y_arb = a.folds["arb"].winfo_rooty()
        p = os.path.join(self.tmp, "env2.png")
        with open(p, "wb") as f:
            f.write(PNG)
        self.EP.add_paths([p])
        a.update()
        self.assertEqual(a.envphoto_ctl.nlab.cget("text"), "已選 1 張")
        self.assertEqual(a.folds["arb"].winfo_rooty(), y_arb)                    # ② 沒有被往下擠
        before = set(a.winfo_children())
        a.photo_manager()
        a.update()
        win = next(w for w in a.winfo_children() if w not in before and isinstance(w, tk.Toplevel))
        self.assertTrue(win.winfo_ismapped())
        btn = [w for w in self._walk(win) if w.winfo_class() == "TButton" and "移除" in str(w.cget("text"))]
        self.assertEqual(len(btn), 1)                                            # 一張照片一列，可以單張移除
        self.assertTrue(self._shown(btn[0]))
        win.destroy()

    @staticmethod
    def _walk(w):
        out, st = [], [w]
        while st:
            x = st.pop()
            out.append(x)
            st += x.winfo_children()
        return out

    def test_pick_run_dir(self):
        a = self.app
        run = os.path.join(self.tmp, "TestID10_Voltage margin_20261209")
        os.makedirs(run)
        self.assertEqual(a.pick_run_dir(ask=lambda init: run), "")          # 沒有 run_info.json → 不收
        with open(os.path.join(run, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({}, f)
        seen = []
        self.assertEqual(a.pick_run_dir(ask=lambda init: seen.append(init) or run), os.path.normpath(run))
        self.assertEqual(a._last_run, os.path.normpath(run))
        self.assertEqual(a.pick_run_dir(ask=lambda init: seen.append(init) or ""), "")   # 取消
        self.assertEqual(seen[-1], os.path.normpath(run))                    # 下次預設上次那個

    def test_report_embeds_photo(self):
        from u2core import htmlreport as HR
        p = os.path.join(self.tmp, "env.png")
        with open(p, "wb") as f:
            f.write(PNG)
        self.EP.add_paths([p])
        self.EP.set_caption(0, "PJ2 測試環境")
        out = os.path.join(self.tmp, "r.html")
        HR.write_summary(out, "Test ID 10")
        with open(out, encoding="utf-8") as f:
            h = f.read()
        self.assertIn("測試環境照片", h)
        self.assertIn("data:image/png;base64,", h)
        self.assertIn("PJ2 測試環境", h)


if __name__ == "__main__":
    unittest.main()
