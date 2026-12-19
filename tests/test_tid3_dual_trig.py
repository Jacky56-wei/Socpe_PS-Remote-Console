# -*- coding: utf-8 -*-
"""0.145（12-16 使用者：「主輔示波器都有觸發線，所有 test id 確認這個功能都能正常」「Test id 3 兩條觸發線需確認」）：
Test ID 3 兩條觸發線都用——
· Ramp up：主 8208HD RSTn ↑ → 主 AUX OUT ──BNC── 輔 6104B EXT（照舊）
· Ramp down（實機）：輔 6104B C1 VIN ↓ 3.0 V（U.2 10.9 V）→ 輔 AUX OUT ──BNC── 主 8208HD EXT（同 Test ID 4 Power Off）
  觸發點靠左、觸發後包住剩下的 ramp ＋ PLP 撐住 ＋ VBUS 放電；PLP 撐住、VBUS 放電改以主 RSTn 掉下去的時間為 0 量
· 反向那條線沒接（主沒收到）→ 第一次主強制擷取，之後的 Ramp down 照舊主 RSTn ↓（時基、分析都舊做法）
· 12-16 實機 #96／#98：慢時基（5 s/div、觸發點第 1.5 格）強制擷取只等 3 s → 「強制擷取也沒完成」、整次沒存波形
  → 主 FRTR 後等觸發後那段收完（多留 30 %＋5 s），輔也一樣"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver.figs import slew_rate  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tid4_vin_trig as T4  # noqa: E402

FRAC = C.SV4_OFF_FRAC


def _cap3(vin="3.3", sim=False, t1="1.65/990", dir_="上+下"):
    cap = T4._cap("SV3", vin=vin, sim=sim, t1=t1, dir=dir_)
    return cap


class Kinds(T4._TbTmp):
    def test_down_uses_reverse_line(self):
        cap = _cap3()
        self.assertEqual([cap._case_powers_off(s) for s in (1, 2, 3, 4)], [False, True, False, True])
        for seq, rev in ((1, False), (2, True), (3, False), (4, True)):
            cap._case_seq = seq
            self.assertEqual(cap._sv3_down_vin(), rev, seq)
            self.assertEqual(cap._rev_tid(), rev, seq)
            self.assertEqual(cap._rev_sync(), rev, seq)
        cap._case_seq = 2
        self.assertEqual(cap._slave_self_trig(), (1, 3.0))                    # M.2 3.3 V → 3.0 V
        u2 = _cap3(vin="12")
        u2._case_seq = 2
        self.assertEqual(u2._slave_self_trig(), (1, round(12 * FRAC, 3)))     # U.2 同比例 10.909 V
        self.assertFalse(cap._strict())                                       # Test ID 3 不是 strict（線沒接 → 強制擷取 → 之後舊做法）

    def test_demo_and_line_missing_keep_rstn(self):
        sim = _cap3(sim=True)
        sim._case_seq = 2
        self.assertFalse(sim._sv3_down_vin())                                 # 示範模式（SimBus 沒有 EXT）照舊主 RSTn ↓
        self.assertFalse(sim._rev_sync())
        cap = _cap3()
        cap._case_seq = 2
        cap._rev_off = True                                                   # 主收不到輔 AUX OUT（線沒接）
        self.assertFalse(cap._sv3_down_vin())
        self.assertFalse(cap._rev_sync())
        self.assertIsNone(cap._slave_self_trig())

    def test_trigger_commands_up_down_up(self):
        cap = _cap3()
        ss, ms = cap.links["slave"], cap.links["master"]
        cap._case_seq = 1                                                     # Ramp up：主 RSTn（③ 設定）
        cap._apply_trig(ms)
        self.assertIn("C8:TRIG_SLOPE WINDOW", ms.sent)
        self.assertNotIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ms.sent)
        cap._apply_slave_trig(ss)
        self.assertEqual(ss.sent, [])                                         # 輔本來就是 EX10（主 AUX OUT → 輔 EXT）
        cap._case_seq = 2                                                     # Ramp down：輔 VIN ↓ → AUX OUT → 主 EXT
        cap._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,C1,HT,OFF", ss.sent)
        self.assertIn("C1:TRIG_LEVEL 3", ss.sent)
        self.assertIn("C1:TRIG_SLOPE NEG", ss.sent)
        self.assertIn("AUXILIARY_OUTPUT TRIGGER_OUT", ss.sent)
        cap._apply_trig(ms)
        self.assertEqual(ms.sent[-3:], ["TRIG_SELECT EDGE,SR,EX10,HT,OFF", "EX10:TRIG_LEVEL 0.5", "EX10:TRIG_SLOPE POS"])
        self.assertTrue(cap._sv4_trig_used)                                   # 整輪結束主觸發改回 ③ 設定
        self.assertTrue(any("輔 6104B AUX OUT 設成 Trigger Out" in x for x in cap.logs), cap.logs)
        ss.sent.clear()
        cap._case_seq = 3                                                     # 下一個 Ramp up：輔改回 EX10、主回 RSTn
        cap._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ss.sent)
        ms.sent.clear()
        cap._apply_trig(ms)
        self.assertNotIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ms.sent)
        self.assertTrue(any(x.startswith("TRIG_SELECT EDGE,SR,C8") for x in ms.sent), ms.sent)


class Timebase(T4._TbTmp):
    def _check(self, t1, hold, dis, td0=0.005, dl0=-0.0049):
        td, dl = C.ramp_down_vin_timebase(t1, FRAC, td0, dl0, hold, dis)
        pre_win, post_win = (5.0 + dl / td) * td, (5.0 - dl / td) * td
        self.assertGreaterEqual(pre_win + 1e-12, 1.3 * (1 - FRAC) * t1 + C.PRE_STEADY_DIV * td, (t1, td, dl))
        self.assertGreaterEqual(post_win + 1e-12, 1.3 * (FRAC * t1 + hold + dis), (t1, td, dl))
        self.assertGreaterEqual(5 + dl / td, 1.0)                              # 觸發點至少第 1 格
        self.assertAlmostEqual((5 + dl / td) * 2, round((5 + dl / td) * 2))     # 0.5 格刻度
        return td, dl

    def test_covers_ramp_hold_and_vbus(self):
        for t1 in (0.00165, 0.0033, 0.0165, 0.165, 0.99, 2.5):
            for hold, dis in ((0.037, 0.5), (0.2, 2.0), (0.037, 13.0)):
                self._check(t1, hold, dis)

    def test_user_timebase_kept_when_enough(self):
        self.assertEqual(C.ramp_down_vin_timebase(0.00165, FRAC, 0.5, -2.0, 0.037, 0.5), (0.5, -2.0))

    def test_case_timebase_down_and_up(self):
        cap = _cap3()
        ss, ms = cap.links["slave"], cap.links["master"]
        cap._case_seq = 2
        cap._case_timebase(2)
        td, dl = C.ramp_down_vin_timebase(0.00165, FRAC, 0.5, -2.0, C.PLP_HOLD_GUESS_S, C.VBUS_DIS_GUESS_S)
        self.assertEqual((ss.td, ss.dl), (td, dl))
        self.assertEqual((ms.td, ms.dl), (td, dl))                           # 主時基跟輔（時間格對齊）
        self.assertTrue(any("輔 VIN ↓ 91 % 觸發 → AUX OUT → 主 EXT" in x for x in cap.logs), cap.logs)
        cap._case_seq = 4                                                     # t1 990 ms Ramp down
        cap._case_timebase(4)
        self._check(0.99, C.PLP_HOLD_GUESS_S, C.VBUS_DIS_GUESS_S, 0.5, -2.0)
        cap._case_seq = 3                                                     # Ramp up：照舊 ramp_timebase（主 RSTn ↑）
        cap._case_timebase(3)
        self.assertEqual((ss.td, ss.dl), C.ramp_timebase(0.99, False, 0.5, -2.0))
        cap._restore_timebase()


class DownLearn(T4._TbTmp):
    def _waves(self, t1=0.0165, t_rst=0.06, rst_falls=True):
        t = np.linspace(-0.02, 0.5, 52001)
        t_s = -t1 * (1 - FRAC)                                                # VIN 在 t = 0 掉到 3.0 V
        vin = np.clip(3.3 * (1 - (t - t_s) / t1), 0, 3.3)
        rst = np.where((t < t_rst) | (not rst_falls), 1.8, 0.0)
        vbus = np.where(t < t_rst, 2.9, 2.9 * np.exp(-np.clip(t - t_rst, 0, None) / 0.03))
        return {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("8208HD", 8): (t, rst)}

    def test_shift_to_rstn(self):
        cap = _cap3(t1="16.5")
        cap._case_seq, cap._rev_hit = 2, True
        w = self._waves()
        r = slew_rate(*w[("6104B", 1)], full=3.3)
        out = cap._down_learn(2, w[("6104B", 1)], r, w)
        self.assertAlmostEqual(out["rstn_after_trig_ms"], 60.0, delta=0.05)
        t10 = (FRAC - 0.1) * 0.0165                                           # VIN 掉到 10 % 的時間（觸發 = VIN 過 3.0 V = 0）
        self.assertAlmostEqual(out["hold_ms"], (0.06 - t10) * 1e3, delta=0.3)
        self.assertIn("vbus_dis_ms", out)
        self.assertTrue(any("Ramp down：VIN ↓ 觸發後 60.0 ms 主 RSTn 拉低" in x for x in cap.logs), cap.logs)

    def test_dut_not_up_rstn_never_falls(self):
        """12-16 實機 #96：前一個 Ramp up DUT 沒起來 → RSTn 一直低 → 以前主等不到 RSTn ↓、沒存波形；
        現在輔 VIN ↓ 觸發照樣抓到，fall time 照量，PLP／VBUS 放電不量"""
        cap = _cap3(t1="16.5")
        cap._case_seq, cap._rev_hit = 2, True
        w = self._waves()
        t = w[("8208HD", 8)][0]
        w[("8208HD", 8)] = (t, np.zeros_like(t))
        out = cap._down_learn(2, w[("6104B", 1)], slew_rate(*w[("6104B", 1)], full=3.3), w)
        self.assertNotIn("hold_ms", out)
        self.assertIn("falls", out)
        self.assertTrue(any("畫面內主 RSTn 沒有拉低（DUT 沒起來" in x for x in cap.logs), cap.logs)

    def test_unsync_no_learning(self):
        cap = _cap3(t1="16.5")
        cap._case_seq, cap._rev_hit, cap._unsync = 2, False, True
        old = getattr(cap, "_plp_hold", C.PLP_HOLD_GUESS_S)
        w = self._waves()
        out = cap._down_learn(2, w[("6104B", 1)], slew_rate(*w[("6104B", 1)], full=3.3), w)
        self.assertNotIn("hold_ms", out)
        self.assertEqual(getattr(cap, "_plp_hold", C.PLP_HOLD_GUESS_S), old)
        self.assertIn("falls", out)


class ForcedWait(T4._TbTmp):
    """12-16 實機 #96：主 5 s/div、觸發點第 1.5 格 → FRTR 後要等觸發後 42.5 s 那段收完；以前只等 3 s"""

    def test_force_waits_post_trigger(self):
        cap = _cap3(t1="990")
        cap.cfg.update(arb_retry=0, trig_timeout_s=1.0)
        cap.done, cap._nv, cap._arb_off, cap._arb_txt = 0, None, True, "SV3"
        cap.emit = lambda *a, **k: None
        for nm in ("_arb_prepare", "_pm_show", "_apply_slave_trig", "_case_timebase"):
            setattr(cap, nm, lambda *a, **k: None)
        cap._is_pwrdis = lambda: False
        cap._no_hotplug = lambda: False
        cap._wait_boot_edge = lambda *a: False
        cap._rev_off = True                                                   # 走舊做法（主 RSTn ↓）
        cap._arb_go = lambda seq: ({"channels": []}, 1.0)
        waits = []

        def force(link, wait_s=C.FORCE_WAIT_S):
            waits.append((link.model, wait_s))
            return False
        cap._force = force
        ms = cap.links["master"]
        ms.td, ms.dl = 5.0, -17.5                                             # 觸發點第 1.5 格 → 觸發後 42.5 s
        arm, wt = C.arm_single, C.wait_trig
        C.arm_single = lambda link, stop_evt=None: True
        C.wait_trig = lambda link, t, stop_evt=None: False
        try:
            with self.assertRaises(C.TriggerTimeout) as cm:
                cap.once(2, 3)
        finally:
            C.arm_single, C.wait_trig = arm, wt
        self.assertEqual(waits[0][0], "8208HD")
        self.assertAlmostEqual(waits[0][1], 42.5 * 1.3 + 5.0, places=6)
        self.assertIn("強制擷取（FRTR）60 s 內也沒完成", str(cm.exception))


class Wiring(unittest.TestCase):
    def test_rev_cable_drawn_for_tid3(self):
        from scope_wave_saver import wiringspec as WS
        self.assertIn("SV3", WS.REV_TIDS)
        sp = WS.build_spec({"arb": {"chans": [{"tpl": "SV3", "p": {"vin": "3.3"}}], "nsweep": 2}, "chans": {}})
        self.assertTrue(sp["rev"])
        sec = WS.guide_sections({"arb": {"chans": [{"tpl": "SV3", "p": {"vin": "3.3"}}]}, "chans": {}})
        txt = "\n".join(x for _h, ls in sec for x in ls)
        self.assertIn("兩條 BNC 都常態接著", txt)
        self.assertIn("這個 Test ID 用反向那條", txt)
        self.assertIn("Test ID 3 Ramp down", txt)


if __name__ == "__main__":
    unittest.main()
