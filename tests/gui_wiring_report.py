# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者：「每個 test id 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」）
接線圖依本輪設定畫（u2core.wiring）→ SVG 存資料夾 → 報告「測試環境照片」第一張；人工實拍照片（envphoto）接在後面；
🔌 接線圖 按鈕打開的視窗要真的顯示（winfo_ismapped＋尺寸）。"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:                      # 直接 python tests/xxx.py 跑也找得到 scope_wave_saver
    sys.path.insert(0, _ROOT)
HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


def _cfg(tpl, nsweep=1):
    from scope_wave_saver import arbtpl as T
    from scope_wave_saver.rails import names_for
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    return {"chans": {m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names_for(tpl).items()},
            "arb": {"chans": [{"tpl": tpl, "p": p, "ch": 3 if tpl == "SV13" else 1}], "nsweep": nsweep}}


class SpecTest(unittest.TestCase):
    def test_tid13_and_tid12(self):
        from scope_wave_saver import wiringspec as WS
        sp = WS.build_spec(_cfg("SV13", 9), addr={"host": "10.4.0.21"}, relay={"ch": "2", "wr": "NO"})
        self.assertEqual(sp["page"], "Dual Scope ＋ N6705 · Test ID 13 PWRDIS（依本輪設定自動產生）")
        g = {x["name"]: x for x in sp["groups"]}
        self.assertEqual([l[0] for l in g["N6705C"]["lines"]], ["CH1 +", "CH1 −", "CH3 +", "CH3 −"])
        self.assertIn("PWRDIS ARB", g["N6705C"]["lines"][2][2])
        self.assertIn(("CH4（電壓探棒）", "PWRDIS", "Test ID 13：C4 探棒從 VSTR 改勾 PWRDIS IO（N6705 CH3）"),
                      g["示波器 HDO6104B"]["lines"])
        self.assertIn("USB 繼電器", g)
        self.assertTrue(any("跑完名稱改回 VSTR（通道照開）" in n for n in sp["notes"]))
        sp12 = WS.build_spec(_cfg("SV12", 10))
        g12 = {x["name"]: x for x in sp12["groups"]}
        self.assertEqual([l[0] for l in g12["N6705C"]["lines"]], ["CH1 +", "CH1 −"])
        self.assertIn(("CH4（電壓探棒）", "VSTR", "PLP 儲能電壓（約 28–31 V），通道常開"), g12["示波器 HDO6104B"]["lines"])   # 0.171
        self.assertNotIn("USB 繼電器", g12)                                         # 沒給 PWR_SW 通道 → 不畫
        self.assertEqual(sp12["summary"], "Test ID 12 · Brownout：10 個 case；M.2（PJ2，VIN 3.3 V）")

    def test_register_and_old_runs(self):
        from u2core import envphoto as EP
        from scope_wave_saver import wiringspec as WS
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        WS.save(d, "<svg xmlns='http://www.w3.org/2000/svg'/>")
        self.assertTrue(WS.register(d, {"page": "Dual Scope ＋ N6705 · Test ID 5 Reset IC（依本輪設定自動產生）", "when": "t"}))
        self.assertEqual(EP.wiring_for(WS.PAGE)["page"], "Dual Scope ＋ N6705 · Test ID 5 Reset IC（依本輪設定自動產生）")
        old = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, old, True)
        self.assertFalse(WS.register(old))                                           # 0.117 以前的 run：清掉，不放別輪的圖
        self.assertIsNone(EP.wiring_for(WS.PAGE))


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class GuiWiringTest(unittest.TestCase):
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
        from u2core import envphoto as EP
        EP.clear()
        EP.clear_wiring()
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, True)

    def test_attach_render_report_with_photo(self):
        from u2core import envphoto as EP
        from scope_wave_saver import report as RP
        a = self.app
        a._pick_tpl("SV13")
        a.update()
        cfg = a._capture_cfg(1)
        cfg["arb"] = a._arb_cfg()
        a._wiring_attach(cfg)
        svg = cfg.get("wiring_svg") or ""
        self.assertTrue(svg.startswith("<svg") or "<svg" in svg[:200], svg[:80])
        for t in ("N6705C", "PWRDIS", "8208HD", "6104B", "MASTER", "SLAVE"):
            self.assertIn(t, svg, t)
        self.assertIn("Test ID 13 PWRDIS", cfg["wiring"]["page"])
        # 報告：接線圖第一張、實拍照片在後面
        d = os.path.join(self.tmp, "run")
        os.makedirs(d)
        from scope_wave_saver import wiringspec as WS
        WS.save(d, svg)
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-10 21:00:00", "test_id": 13, "wiring": cfg["wiring"],
                       "arb": {"name": "Test ID 13 · PWRDIS"}}, f, ensure_ascii=False)
        from PIL import Image
        ph = os.path.join(self.tmp, "實拍_桌面.jpg")
        Image.new("RGB", (64, 48), (200, 30, 30)).save(ph)
        EP.add_paths([ph])
        EP.set_caption(0, "實測環境：N6705＋兩台示波器")
        html = open(RP.build(d), encoding="utf-8").read()
        i_w = html.find("接線確認圖（Dual Scope ＋ N6705 · Test ID 13 PWRDIS（依本輪設定自動產生）")
        i_p = html.find("實測環境：N6705＋兩台示波器")
        self.assertGreater(i_w, 0)
        self.assertGreater(i_p, i_w)                                                 # 實拍照片接在接線圖後面
        self.assertIn("figure class='wiring'", html)
        b64 = html.split("data:image/svg+xml;base64,", 1)[1].split("'", 1)[0]
        self.assertIn("PWRDIS", base64.b64decode(b64).decode("utf-8"))

    def test_toolbar_button_window_shown(self):
        import tkinter as tk
        a = self.app
        before = set(a.winfo_children())
        a.show_wiring()
        t0 = time.time()
        win = None
        while time.time() - t0 < 3 and win is None:
            a.update()
            win = next((w for w in a.winfo_children() if w not in before and isinstance(w, tk.Toplevel)), None)
            time.sleep(0.05)
        self.assertIsNotNone(win)
        t0 = time.time()
        while time.time() - t0 < 1:
            a.update()
            time.sleep(0.05)
        self.assertTrue(win.winfo_ismapped())
        self.assertGreater(win.winfo_width(), 600)
        self.assertGreater(win.winfo_height(), 400)
        win.destroy()


if __name__ == "__main__":
    unittest.main()
