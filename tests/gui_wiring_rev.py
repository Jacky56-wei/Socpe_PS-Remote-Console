# -*- coding: utf-8 -*-
"""0.138（12-16 使用者：「接線圖要更新」）：Test ID 11／12 接線圖多畫反向那條 BNC
（SLAVE 6104B 背板 AUX OUT（Trigger Out）→ MASTER 8208HD EXT），線兩端的字寫對方向；其他 Test ID 不畫。
報告用的 SVG、🔌 接線圖視窗（Canvas）都要有，視窗要真的顯示（winfo_ismapped＋尺寸）。"""
from __future__ import annotations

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
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"

OUT = f"反向觸發 Test ID 3／4／5／11／12（BNC） → MASTER 8208HD EXT"
IN_ = f"反向觸發 Test ID 3／4／5／11／12（BNC） ← SLAVE 6104B Aux Out"
WRONG = ("反向觸發 Test ID 3／4／5／11／12（BNC） → SLAVE", "反向觸發 Test ID 3／4／5／11／12（BNC） ← MASTER")


def _cfg(tpl, nsweep=1):
    from scope_wave_saver import arbtpl as T
    from scope_wave_saver.rails import names_for
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    return {"chans": {m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names_for(tpl).items()},
            "arb": {"chans": [{"tpl": tpl, "p": p, "ch": 3 if tpl == "SV13" else 1}], "nsweep": nsweep}}


class SpecRev(unittest.TestCase):
    def test_rev_cable_only_tid11_12(self):
        from u2core import scopebnc as B
        from scope_wave_saver import wiringspec as WS
        for tpl in ("SV3", "SV4", "SV5", "SV11", "SV12"):                              # 0.141：Test ID 4／5；0.145 Test ID 3 也用
            sp = WS.augment(WS.build_spec(_cfg(tpl, 3)))
            keys = [c["key"] for c in sp["bnc"]]
            self.assertEqual(keys, ["trig", "rev"], tpl)
            rev = sp["bnc"][1]
            self.assertIn("6104B", rev["from"])
            self.assertIn("SLAVE", rev["from"])
            self.assertIn("8208HD", rev["to"])
            self.assertIn("MASTER", rev["to"])
            g = {x["name"]: x for x in sp["groups"]}
            self.assertEqual(g[rev["to"]]["bnc_in"], [(WS.REV_IN_PORT, "rev")])            # 主方塊最上面多 EXT
            self.assertEqual(g[rev["from"]]["bnc_out"], [(WS.REV_OUT_PORT, "rev")])        # 輔方塊最下面多 AUX OUT
            self.assertEqual(g[rev["to"]]["bnc_out"], [(B.CABLES["trig"][0], "trig")])     # 主 → 輔那條照舊
            notes = "\n".join(sp["notes"])
            self.assertIn("BNC 反向觸發（Test ID 3／4／5／11／12）：SLAVE 6104B 背板 AUX OUT（Trigger Out）→ MASTER 8208HD EXT", notes)
            self.assertNotIn(WS.REV_NOTE, sp["notes"])                                     # 不重複
            self.assertIs(WS.add_rev_cable(sp), sp)                                        # 加過不再加
            # 路線：反向那條比較長 → 外側線道，兩條不交叉
            ys = {("out", rev["to"], "trig"): 300, ("in", rev["from"], "trig"): 340,
                  ("in", rev["to"], "rev"): 40, ("out", rev["from"], "rev"): 520}
            r = B.bnc_routes(sp["bnc"], ys, 360)
            self.assertEqual([c["key"] for c, _p, _x in r], ["trig", "rev"])
            self.assertGreater(r[1][2], r[0][2])
        # 0.184（12-19「現在 6104-8208 外部都有各接 AUX OUT-EXT trigger」）：兩條常態接著 → 其他 Test ID 也畫兩條
        for tpl in ("SV7", "SV10", "SV13"):
            sp = WS.augment(WS.build_spec(_cfg(tpl)))
            self.assertEqual([c["key"] for c in sp["bnc"]], ["trig", "rev"], tpl)

    def test_fix_text(self):
        from scope_wave_saver import wiringspec as WS
        s = "<text><tspan>反向觸發 Test ID 3／4／5／11／12（BNC） → SLAVE EXT</tspan></text><tspan>反向觸發 Test ID 3／4／5／11／12（BNC） ← MASTER Aux Out</tspan>"
        f = WS.fix_rev_svg(s)
        self.assertIn(OUT, f)
        self.assertIn(IN_, f)
        self.assertFalse(any(w in f for w in WRONG))


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class GuiRev(unittest.TestCase):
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

    def test_svg_and_window(self):
        import tkinter as tk
        from u2core import envphoto as EP
        from scope_wave_saver import wiringspec as WS
        a = self.app
        a._pick_tpl("SV12")
        a.update()
        cfg = a._capture_cfg(1)
        cfg["arb"] = a._arb_cfg()
        a._wiring_attach(cfg)
        svg = cfg.get("wiring_svg") or ""
        self.assertIn(OUT, svg)
        self.assertIn(IN_, svg)
        self.assertIn("Trigger sync（BNC） → SLAVE EXT", svg)                       # 主 → 輔那條照舊
        self.assertFalse(any(w in svg for w in WRONG), svg[:200])
        self.assertIn(OUT, (EP.wiring_for(WS.PAGE) or {}).get("svg", ""))           # 報告登記的也是改過的
        if os.environ.get("U2_WIRING_SVG_OUT"):
            with open(os.environ["U2_WIRING_SVG_OUT"], "w", encoding="utf-8") as f:
                f.write(svg)
        # 🔌 接線圖視窗：Canvas 上的字也改對、視窗真的有顯示
        before = set(a.winfo_children())
        a.show_wiring()
        t0, win = time.time(), None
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

        def canvases(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Canvas):
                    yield c
                yield from canvases(c)
        cv = next(c for c in canvases(win) if any(c.type(i) == "text" for i in c.find_all()))
        self.assertTrue(cv.winfo_ismapped())
        self.assertGreater(cv.winfo_height(), 200)
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertIn(OUT, texts)
        self.assertIn(IN_, texts)
        self.assertFalse(any(any(w in t for w in WRONG) for t in texts))
        self.assertIn("EXT（外部觸發輸入）", texts)
        self.assertIn("AUX OUT（背板，Trigger Out）", texts)
        win.destroy()


if __name__ == "__main__":
    unittest.main()
