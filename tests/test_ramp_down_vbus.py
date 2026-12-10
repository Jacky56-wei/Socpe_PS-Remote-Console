# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「960GB_20261208_091752_連續 ramp down 波形不完整，沒有完整 ramp down slew time（6104）」
「VBUS 也要抓到放電 0 V 波形」→ Ramp down 輔時基觸發後包住 VBUS 放電、學放電時間；VIN ramp 放大圖；報告放大圖與 VBUS 列"""
import html as H
import math
import os
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import figs as FG  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402


def _is125(x):
    m = x / 10 ** math.floor(math.log10(x))
    return any(abs(m - k) < 1e-6 for k in (1.0, 2.0, 5.0))


def _down_waves(t1=0.00165, hold=0.138, tau=0.4, floor=0.0, pre=1.0, post=3.0, n=200001):
    """實機 12-08 #2 的樣子：VIN 3.3 V 在 −hold−t1 開始掉、−hold 到 0；VBUS 跟著掉到 PLP 撐住的 2.95 V，
    RSTn ↓（t = 0）之後指數放電（tau）到 floor"""
    t = np.linspace(-pre, post, n)
    t_s = -hold - t1
    vin = np.clip(3.3 * (1 - (t - t_s) / t1), 0, 3.3)
    vbus = np.where(t < t_s, 3.3, np.where(t < 0, 2.95, floor + (2.95 - floor) * np.exp(-np.clip(t, 0, None) / tau)))
    rst = np.where(t < 0, 1.8, 0.0)
    return t, vin, vbus, rst


class _L:
    def __init__(self, td, dl, model="6104B"):
        self.td, self.dl, self.model = td, dl, model

    def q(self, c):
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")


def _cap(waves=None):
    cap = C.Capture.__new__(C.Capture)
    logs = []
    cap.log = logs.append
    cap.links = {"slave": _L(0.5, -1.0), "master": _L(0.01, 0.0, "8208HD")}
    cap.cfg = {"chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")], "8208HD": [(8, "RSTn")]}}
    return cap, logs


class Timebase(unittest.TestCase):
    def test_covers_pre_and_post(self):
        for t1 in (0.00165, 0.1, 1.0, 5.0):
            for hold in (0.05, 0.138, 0.5):
                for dis in (0.3, 2.0, 8.0):
                    td, dl = C.ramp_timebase(t1, True, 0.02, -0.0036, hold, dis)
                    d = 5 + dl / td
                    self.assertTrue(_is125(td), td)
                    self.assertGreaterEqual(td, 0.02)
                    self.assertGreaterEqual(d, 1.0 - 1e-9)                      # 前面看得到 VIN 穩態
                    self.assertGreaterEqual(d * td, 1.3 * (t1 + hold) + C.PRE_STEADY_DIV * td - 1e-9)  # 包住 VIN ramp ＋ PLP ＋ 穩態
                    self.assertGreaterEqual((10 - d) * td, 1.3 * max(dis, t1) - 1e-9)   # 觸發後包住 VBUS 放電／整段 t1
                    self.assertAlmostEqual(d * 2, round(d * 2))                  # 0.5 格刻度

    def test_real_case(self):
        td, dl = C.ramp_timebase(0.00165, True, 0.02, -0.0036, 0.138, 2.0)
        self.assertEqual(td, 0.5)
        self.assertAlmostEqual(5 + dl / td, 1.5)                 # 0.36 格 ramp＋PLP ＋ 0.8 格穩態 → 第 1.5 格
        td, dl = C.ramp_timebase(0.0033, True, 0.02, -0.0036, 0.134, 1.2)
        self.assertGreaterEqual((5 + dl / td) * td - 0.175 - 0.0033, 0.5 * td)   # 12-08 #4：PLP 實際 175 ms 也留得到穩態

    def test_user_timebase_enough(self):
        self.assertEqual(C.ramp_timebase(0.00165, True, 1.0, -3.0, 0.138, 2.0), (1.0, -3.0))   # 前 2 s、後 8 s

    def test_up_unchanged(self):
        self.assertEqual(C.ramp_timebase(0.00165, False, 0.01, 0.06, 0.138, 2.0), (0.01, 0.06))

    def test_slave_done(self):
        """0.104：慢擷取等逾時後再確認一次——觸發旗標或 TRIG_MODE STOP 都算收完"""
        class S:
            def __init__(self, inr, mode):
                self.inr, self.mode = inr, mode

            def q(self, c):
                return {"INR?": str(self.inr), "TRIG_MODE?": self.mode}.get(c, "")
        self.assertTrue(C.slave_done(S(C.INR_NEW_SIGNAL, "SINGLE")))
        self.assertTrue(C.slave_done(S(0, "STOP")))
        self.assertFalse(C.slave_done(S(0, "SINGLE")))

    def test_slave_wait_ramp_down(self):
        """0.104（12-10 實機）：輔 2 s/div、Delay −8 s → 觸發後 18 s；等待要明顯多於 18 s（以前 19 s 每次判沒觸發）"""
        src = open(C.__file__, encoding="utf-8").read()
        self.assertIn("pt * 1.3 + 5.0", src)
        pt = C.posttrig_s(_L(2.0, -8.0))
        self.assertAlmostEqual(pt, 18.0)
        self.assertGreaterEqual(pt * 1.3 + 5.0, 28.0)

    def test_posttrig(self):
        self.assertAlmostEqual(C.posttrig_s(_L(0.5, -1.0)), 3.5)
        self.assertAlmostEqual(C.pretrig_s(_L(0.5, -1.0)), 1.5)


class VbusLearn(unittest.TestCase):
    def test_reaches_zero(self):
        cap, logs = _cap()
        t, vin, vbus, rst = _down_waves(tau=0.4)
        r = cap._vbus_learn(2, {("6104B", 2): (t, vbus)})
        want = 0.4 * math.log(2.95 / C.VBUS_ZERO_V)                        # 約 1.35 s
        self.assertAlmostEqual(r["vbus_dis_ms"], want * 1e3, delta=5)
        self.assertAlmostEqual(cap._vbus_dis, want, delta=0.005)
        self.assertTrue(any("放電到" in s for s in logs))

    def test_stuck_at_1v(self):
        """主機開著 PERST# 反灌：VBUS 停在約 1 V → 記停住、不再一直拉長"""
        cap, logs = _cap()
        t, vin, vbus, rst = _down_waves(tau=0.2, floor=1.0)
        r = cap._vbus_learn(2, {("6104B", 2): (t, vbus)})
        self.assertTrue(r["vbus_stuck"])
        self.assertIsNone(r["vbus_dis_ms"])
        self.assertAlmostEqual(r["vbus_end_v"], 1.0, delta=0.02)
        self.assertLess(cap._vbus_dis, 3.0)
        self.assertTrue(any("停在" in s and "主機板漏電" in s for s in logs))

    def test_still_dropping_extends(self):
        cap, logs = _cap()
        t, vin, vbus, rst = _down_waves(tau=2.0, post=1.0)                 # 畫面只到觸發後 1 s，還有約 1.8 V
        r = cap._vbus_learn(2, {("6104B", 2): (t, vbus)})
        self.assertIsNone(r["vbus_dis_ms"])
        self.assertNotIn("vbus_stuck", r)
        want = 2.0 * math.log(2.95 / C.VBUS_ZERO_V)                         # 約 6.8 s
        self.assertGreater(cap._vbus_dis, 0.8 * want)
        self.assertLessEqual(cap._vbus_dis, C.VBUS_DIS_MAX_S)
        self.assertTrue(any("拉長" in s for s in logs))

    def test_100mv_residual_counts_as_zero(self):
        """12-08 使用者：主機板漏電改善後 VBUS 殘留約 100 mV → 算放到 0 V（門檻 0.2 V），不再寫「停在 0.10 V」"""
        cap, logs = _cap()
        t, vin, vbus, rst = _down_waves(tau=0.2, floor=0.1)
        r = cap._vbus_learn(2, {("6104B", 2): (t, vbus)})
        self.assertIsNotNone(r["vbus_dis_ms"])
        self.assertNotIn("vbus_stuck", r)

    def test_no_vbus(self):
        cap, _ = _cap()
        self.assertEqual(cap._vbus_learn(2, {}), {})


class Ramp0100(unittest.TestCase):
    """0.118（12-11 使用者：「Ramp 打出來跟量測有差異 正常嗎」「所以要取 0-100？」）：照樣量 10–90 %，
    log／info 另給換算 0–100 %（÷ 0.8）跟設定 t1 的差；跟不上時提醒改選高效能模組那個通道"""
    def _run(self, t_ramp_s, t1_s):
        cap, logs = _cap()
        t = np.linspace(-0.02, 0.06, 80001)
        y = np.clip(3.3 * (t + 0.005) / t_ramp_s, 0, 3.3)
        cap._tid11_t = lambda seq: None
        cap._arb_build = lambda seq, x: (0, {"steps": [(0.0, 0.001, False, "s"), (3.3, t1_s, True, "ramp")]})
        cap._ramp_t1 = lambda seq: t1_s
        cap._case_powers_off = lambda seq: False
        cap.cfg["arb"] = {"chans": [{"ch": 1, "tpl": "SV3"}]}
        r = cap._vin_slew(1, {("6104B", 1): (t, y)}, True)
        return r, logs

    def test_matches_t1(self):
        r, logs = self._run(0.0033, 0.0033)
        self.assertAlmostEqual(r["t1090_ms"], 2.64, delta=0.02)
        self.assertAlmostEqual(r["t0100_ms"], 3.3, delta=0.02)
        self.assertEqual(r["t1_ms"], 3.3)
        self.assertLess(abs(r["t1_dev_pct"]), 2)
        self.assertTrue(any("10–90 % 2.64 ms → 換算 0–100 % 3.3 ms，設定 t1 3.3 ms，差 " in x for x in logs), logs)
        self.assertNotIn("slow", r)

    def test_module_too_slow(self):
        r, logs = self._run(0.0163, 0.00165)                                    # 12-07 實機：t1 1.65 ms 量到 13 ms
        self.assertTrue(r["slow"])
        self.assertGreater(r["t1_dev_pct"], 800)
        self.assertTrue(any("換算 0–100 % 量到 16.3 ms，設定 t1 1.65 ms" in x and "高效能模組" in x for x in logs), logs)


class ZoomPng(unittest.TestCase):
    def test_down_both_panels(self):
        t, vin, vbus, rst = _down_waves()
        r = FG.slew_rate(t, vin, full=3.3)
        self.assertAlmostEqual(r["t1090_ms"], 1.32, delta=0.02)          # 實機 0.8 × 1.65 ms
        with tempfile.TemporaryDirectory() as d:
            p = FG.ramp_zoom_png({"VIN": (t, vin), "VBUS": (t, vbus), "RSTn": (t, rst)}, dict(r, hold_ms=138.0, vbus_dis_ms=1350.0),
                                 os.path.join(d, "z.png"), title="#2", down=True, vbus={"vbus_dis_ms": 1350.0})
            self.assertTrue(p and os.path.getsize(p) > 5000)

    def test_up_only_slew(self):
        t = np.linspace(-0.01, 0.01, 20001)
        y = np.clip(3.3 * (t + 0.005) / 0.00165, 0, 3.3)
        r = FG.slew_rate(t, y, full=3.3)
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(FG.ramp_zoom_png({"VIN": (t, y)}, r, os.path.join(d, "z.png")))

    def test_nothing(self):
        self.assertIsNone(FG.ramp_zoom_png({}, {}, "/nonexistent/z.png"))


class LongDownPost(unittest.TestCase):
    def test_t1_5s(self):
        """12-08 實機 #26：t1 5000 ms down，RSTn 在 ramp 中間拉低 → 觸發後也要包住整段 t1"""
        td, dl = C.ramp_timebase(5.0, True, 0.05, 0.2, 0.012, 1.4)
        d = 5 + dl / td
        self.assertGreaterEqual((10 - d) * td, 1.3 * 5.0)
        self.assertGreaterEqual(d * td, 1.3 * 5.012)


class SlewLeftEdge(unittest.TestCase):
    def test_ramp_near_left_edge(self):
        """12-08 實機 #4：輔 0.2 s/div、VIN 在畫面左緣 22 ms 處就掉（前 5 % 畫面大半是 0 V）→ 以前算「變化只有 0 V」"""
        t = np.linspace(-0.2, 1.8, 200001)
        y = np.clip(3.3 * (1 - (t + 0.1786) / 0.0033), 0, 3.3)
        r = FG.slew_rate(t, y, full=3.3)
        self.assertNotIn("why", r)
        self.assertAlmostEqual(r["VIN"], -1.0, delta=0.02)
        self.assertAlmostEqual(r["v_from"], 3.3, delta=0.01)


class MeanGateLead(unittest.TestCase):
    def test_lead(self):
        from scope_wave_saver import pmeas as PM
        g = PM.mean_gate(0.5, -0.5, "NEG", lead_s=1.265)        # 觸發第 4 格、VIN 在觸發前 1.1 s 開始掉
        self.assertEqual(g[0], 0.0)
        self.assertAlmostEqual(g[1], 1.17, places=2)
        self.assertAlmostEqual(g[2][1], (1.17 - 4.0) * 0.5, places=2)   # PC 用的時間仍相對觸發


class Report(unittest.TestCase):
    def test_fig_has_zoom(self):
        it = {"seq": 2, "label": "Case 2 t1 1.65 ms Ramp down", "img": "/x/2.png", "zoom": "/x/2z.png", "how": "主觸發", "nv": ""}
        out = R._fig(it, H.escape, lambda p: p, "t1 1.65 ms Power Off")
        self.assertIn("/x/2z.png", out)
        self.assertIn("VBUS 放電", out)

    def test_result_row(self):
        def it(seq, **kw):
            return dict({"seq": seq, "means": {"VIN": 3.3}, "img": None, "how": "", "nv": "", "link": ""}, **kw)
        g = [("Case 1 t1 1.65 ms Ramp up", "up", 3.3, [it(1)]),
             ("Case 2 t1 1.65 ms Ramp down", "down", 3.3, [it(2, vbus_dis=1350.0, vbus_end=0.05)]),
             ("Case 4 t1 3.3 ms Ramp down", "down", 3.3, [it(4, vbus_end=0.89, vbus_stuck=True)]),
             ("Case 6 t1 7.7 ms Ramp down", "down", 3.3, [it(6, vbus_end=1.5)])]
        out = R._result_html(g, H.escape, lambda p: p, "Test ID 3", "3.3", "")
        self.assertIn("RSTn ↓ → VBUS ≤ 0.2 V (ms)", out)
        self.assertIn("<td>1350</td>", out)
        self.assertIn("停在 0.89 V（主機板漏電）", out)      # 12-08 實機：DUT 斷電後主機板漏電
        self.assertIn("停在 1.50 V（還在放電）", out)


if __name__ == "__main__":
    unittest.main()
