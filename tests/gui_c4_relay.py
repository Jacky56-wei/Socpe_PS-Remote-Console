# -*- coding: utf-8 -*-
"""0.178 GUI：④「C4 切換」真的顯示；Test ID 13 → 吸合、跑完釋放；同一路擋下；接線圖、接線說明寫 CH3"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class T(unittest.TestCase):
    def setUp(self):
        from scope_wave_saver.gui import WaveSaverUI
        self.a = WaveSaverUI(demo=True, layout="-", settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.a.geometry("1920x1080+0+0")
        self.pump(1)

    def tearDown(self):
        self.a._quit()

    def pump(self, s, until=lambda: False):
        t = time.time()
        while time.time() - t < s and not until():
            self.a.update()
            time.sleep(0.02)

    def test_all(self):
        a = self.a
        a.v["folder"].set(tempfile.mkdtemp())
        w = a.cb_c4_ch
        a.v["nvme_on"].set(True)
        a._nvme_toggle(start=False)
        a._apply_fold(unfold="nvme_cfg")
        self.pump(1)
        row = a.relay_row.winfo_children()
        self.assertEqual(w.get(), "3")
        for x in row:
            self.assertTrue(x.winfo_ismapped() and x.winfo_height() > 10 and x.winfo_width() >= x.winfo_reqwidth() - 1, str(x))
            self.assertLessEqual(x.winfo_rootx() + x.winfo_width(), 1920)
        if len(sys.argv) > 1 and os.path.isdir(sys.argv[-1]):
            cv = a.relay_row
            while cv is not None and not (hasattr(cv, "yview_moveto") and cv.winfo_class() == "Canvas"):
                cv = cv.master
            if cv is not None:                                            # 捲到 ④ 那一列再拍
                tot = cv.bbox("all")[3]
                y = a.relay_row.winfo_rooty() - cv.winfo_rooty() + cv.canvasy(0)
                cv.yview_moveto(max(0.0, (y - 250) / tot))
                self.pump(1)
            os.system(f"import -window root {sys.argv[-1]}/c4_relay.png")
        self.assertNotIn("1", w.cget("values"))                           # CH1 = PS_ON#，不能選
        a.v["rl_c4_ch"].set("4")
        self.assertIn("PWR_SW 同一路", a._c4_conflict())
        a.start_capture(count=1)
        self.assertFalse(a.cap is not None and a.cap.running)
        a.v["rl_c4_ch"].set("3")
        self.assertEqual(a._c4_conflict(), "")
        a._pick_tpl("SV13")
        self.pump(1)
        cfg = a._capture_cfg(1)
        cfg["arb"] = a._arb_cfg()
        sp = a._wiring_spec(cfg)
        ln = next(g for g in sp["groups"] if g["name"] == "USB 繼電器")["lines"]
        self.assertEqual([x[0] for x in ln if x[0].startswith("CH3")], ["CH3 COM", "CH3 NC", "CH3 NO"])
        self.assertNotIn("夾回", str(sp))
        a.start_capture(count=1, arb=cfg["arb"])
        self.pump(5, lambda: getattr(a, "_sim_c4", None))
        self.assertEqual(a._sim_c4[:1], [True])
        a.cap.stop()
        self.pump(40, lambda: not a.cap.running)
        self.assertEqual(a._sim_c4, [True, False])                        # 按停止也切回 VSTR
        a.v["rl_c4_ch"].set("無")
        self.assertIsNone(a._c4_fn())
        self.assertIsNone(a._capture_cfg(1)["c4_relay"])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
