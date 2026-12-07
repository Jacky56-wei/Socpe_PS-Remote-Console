# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「再確定 auto scale 波形要自動化」：每次擷取後削頂／出畫面／太小的通道自動重設 V/div＋Offset"""
import os
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import autorange as AR  # noqa: E402


def ramp(v, n=2000):
    return np.concatenate([np.zeros(n // 2), np.full(n // 2, float(v))])


class Judge(unittest.TestCase):
    def test_ok_untouched(self):
        # 3.3 V，1 V/div、offset −1.65（中心 1.65 V，畫面 −2.35～5.65）→ 正常
        self.assertIsNone(AR.judge(ramp(3.3), 1.0, -1.65, 3.3))

    def test_clipped_top(self):
        # 12 V 訊號、0.5 V/div offset −1（畫面 −1～3 V）→ 讀到 3 V 碰頂 → 放大，預期 12 V
        y = np.clip(ramp(12.0), -1, 3.0)
        r = AR.judge(y, 0.5, -1.0, 12.0)
        self.assertEqual(r["why"], "削頂")
        self.assertGreaterEqual(r["vdiv"] * 8 / 2 - r["offset"], 12.0)     # 新畫面上緣 ≥ 12 V
        self.assertLessEqual(-r["offset"] - r["vdiv"] * 4, 0.0)             # 0 V 也在畫面內

    def test_clipped_no_plan(self):
        y = np.clip(ramp(1.8), -0.2, 0.6)
        r = AR.judge(y, 0.1, -0.2, None)
        self.assertEqual(r["why"], "削頂")
        self.assertGreater(r["vdiv"], 0.1)

    def test_below_screen(self):
        y = np.clip(ramp(-2.0), -0.5, 5)
        r = AR.judge(y, 0.5, -1.5, None)                   # 畫面 −0.5～3.5 → 最小值碰底
        self.assertIn("下", r["why"])

    def test_small_untouched(self):
        # 12-07「label 錯位了」：比較小（分層排列）不再自動縮、不置中
        self.assertIsNone(AR.judge(ramp(0.84), 5.0, -10.0, 0.84))

    def test_keep_lane(self):
        # 0 V 在畫面 +2 格（offset = 2 × 0.5），12 V 削頂 → 放大 V/div，0 V 仍在 +2 格（分層不變）
        y = np.clip(ramp(12.0), -5, 1.0)                    # 畫面上緣 = −1 + 4×0.5 = 1 V
        r = AR.judge(y, 0.5, 1.0, 12.0)
        self.assertEqual(r["why"], "削頂")
        self.assertAlmostEqual(r["offset"] / r["vdiv"], 2.0, places=6)
        self.assertGreaterEqual((12.0 + r["offset"]) / r["vdiv"], 0)
        self.assertLessEqual((12.0 + r["offset"]) / r["vdiv"], 4.0)

    def test_lane_at_edge_falls_back(self):
        y = np.clip(ramp(3.3), -5, 0.05)                    # 0 V 在 +3.9 格，上面沒空間 → 退回置中
        r = AR.judge(y, 0.1, 0.39, 3.3)
        self.assertIsNotNone(r)
        self.assertLess(r["offset"] / r["vdiv"], 3.0)

    def test_plan_changes(self):
        waves = {("8208HD", 1): (None, ramp(0.84)), ("8208HD", 2): (None, ramp(1.8)), ("6104B", 1): (None, ramp(12))}
        st = {1: {"vdiv": 5.0, "offset": -10.0}, 2: {"vdiv": 0.5, "offset": -0.9}}
        ch = AR.plan_changes(waves, st, {1: 0.84, 2: 1.8}, "8208HD", {1: "CORE", 2: "DDRVPP"})
        self.assertEqual(ch, [])                               # 比較小的通道不動


class CaptureAuto(unittest.TestCase):
    def test_capture_rescales_and_emits(self):
        """模擬：8208HD C1 刻度設成 0.05 V/div（削頂）→ 擷取後自動放大、0 V 位置不動、讀回、emit vdiv"""
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.rails import NAMES
        from scope_wave_saver import settings as ST
        bus = SimBus(seed=5)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        for ln in links.values():
            ln.start()
            assert ln.wait_up(timeout=10)
        m = links["master"]
        before = m.call(lambda d: ST.read_vdiv(d.q, "8208HD"))
        m.call(lambda d: d.w("C1:VOLT_DIV 0.05V"))       # CORE ~0.8 V → 畫面上緣 0.2 V 削頂
        m.call(lambda d: d.w("C1:OFFSET 0V"))
        cfg = dict(count=1, trig_timeout_s=10, base=tempfile.mkdtemp(), prefix="ar",
                   chans={k: [(i + 1, n) for i, n in enumerate(NAMES[k])] for k in NAMES},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", html=False,
                   autoscale={"8208HD": [{"ch": 1, "vmax": 0.84}]})
        logs, ev = [], []
        cap = Capture(links, cfg, log=logs.append, emit=lambda k, d: ev.append((k, d)))
        cap.start()
        cap.th.join(timeout=120)
        after = m.call(lambda d: ST.read_vdiv(d.q, "8208HD"))
        for ln in links.values():
            ln.close()
        self.assertEqual(cap.done, 1, "\n".join(logs[-8:]))
        self.assertTrue(any("Auto scale（第 1 次後，自動）：8208HD" in x and "C1 CORE 削頂" in x for x in logs), logs[-12:])
        self.assertGreater(after[0]["vdiv"], 0.05)
        self.assertAlmostEqual(after[0]["offset"], 0.0, places=6)      # 0 V 位置不動（分層不變）
        vd = [d for k, d in ev if k == "vdiv" and d["model"] == "8208HD"]
        self.assertTrue(vd and 1 in vd[0]["auto"])
        changed = vd[0]["auto"]
        for b, a in zip(before[1:], after[1:]):                      # 沒列在 auto 的通道刻度不變
            if a["ch"] not in changed:
                self.assertAlmostEqual(a["vdiv"], b["vdiv"], places=6)


if __name__ == "__main__":
    unittest.main()
