# -*- coding: utf-8 -*-
"""0.109（2026-12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms 才能看到 uvlo pg 拉 low 波形」
「全面檢查波形完整抓取」）：
- wavecheck.edges：畫面左右邊緣訊號還在變 → 可能沒抓完整（log、info.json edge、報告需關注）
- wavecheck.pg_fall：Test ID 10 BUSPG RSTn ↑ 後拉高、多久拉低
- 報告：需關注「! 輔 VBUS 右緣沒抓完整」、Test ID 10 關鍵實測「BUSPG ↓ +250 ms」"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import wavecheck as WC  # noqa: E402

N = 20000
T = np.linspace(-0.15, 0.35, N)            # Test ID 10 新輔時基：觸發前 150 ms、後 350 ms


def _step(t0, lo=0.0, hi=3.3, tau=0.002):
    return lo + (hi - lo) / (1 + np.exp(-(T - t0) / tau))


class EdgeOfTest(unittest.TestCase):
    def test_flat_and_complete_step_ok(self):
        self.assertEqual(WC.edge_of(np.full(N, 3.3)), [])
        self.assertEqual(WC.edge_of(_step(0.0)), [])                         # 轉態在中間、前後都平 → 完整

    def test_noise_does_not_trigger(self):
        rng = np.random.default_rng(1)
        y = _step(0.0) + rng.normal(0, 0.05, N)
        self.assertEqual(WC.edge_of(y), [])

    def test_right_edge_still_falling(self):
        y = np.where(T < 0.2, 3.3, 3.3 * np.exp(-(T - 0.2) / 0.1))        # VBUS 放電還沒到 0 就到右緣
        r = WC.edge_of(y)
        self.assertEqual([x[0] for x in r], ["右"])
        self.assertGreater(r[0][1], r[0][2])

    def test_left_edge_still_rising(self):
        y = np.clip((T + 0.2) / 0.1, 0, 1) * 3.3                         # ramp 從畫面左邊外面就開始
        self.assertEqual([x[0] for x in WC.edge_of(y)], ["左"])

    def test_step_near_edge_but_settled_ok(self):
        self.assertEqual(WC.edge_of(_step(0.31)), [])                     # 右緣前 40 ms 才轉、最後 3 % 已經平 → 完整

    def test_step_right_at_edge(self):
        self.assertEqual([x[0] for x in WC.edge_of(_step(0.345))], ["右"])  # 轉態就在右緣 → 沒抓完

    def test_small_swing_ignored(self):
        self.assertEqual(WC.edge_of(np.linspace(0.0, 0.1, N)), [])

    def test_edges_skip_current_and_roles(self):
        waves = {("6104B", 1): (T, _step(-0.02)), ("6104B", 2): (T, np.where(T < 0.2, 3.3, 3.3 * np.exp(-(T - 0.2) / 0.1))),
                 ("6104B", 4): (T, np.linspace(0, 2, N)), ("8208HD", 1): (T, _step(-0.01, hi=0.75))}
        chans = {"6104B": [(1, "VIN"), (2, "VBUS"), (4, "IBUS")], "8208HD": [(1, "CORE")]}
        es = WC.edges(waves, chans, {"6104B": {4: "A"}}, roles={"6104B": "輔", "8208HD": "主"})
        self.assertEqual([(e["role"], e["name"], e["side"]) for e in es], [("輔", "VBUS", "右")])   # IBUS 不判
        self.assertEqual(WC.text(es[0]), "輔 VBUS 右緣 1.20 → 0.74 V")
        self.assertIn("往左移", WC.hint(es))


class PgFallTest(unittest.TestCase):
    def test_rise_then_fall(self):
        y = np.where((T > 0.012) & (T < 0.25), 3.3, 0.0)
        r = WC.pg_fall(T, y)
        self.assertTrue(r["high"])
        self.assertAlmostEqual(r["rise_ms"], 12, delta=0.1)
        self.assertAlmostEqual(r["fall_ms"], 250, delta=0.1)

    def test_glitch_ignored_and_stays_high(self):
        y = np.where(T > 0.012, 3.3, 0.0)
        y[12000:12010] = 0.0                                              # 10 點毛刺（< 1 % 畫面）
        r = WC.pg_fall(T, y)
        self.assertIsNone(r["fall_ms"])

    def test_never_high(self):
        r = WC.pg_fall(T, np.full(N, 0.4))
        self.assertFalse(r["high"])
        self.assertEqual(r["max_v"], 0.4)

    def test_fall_at_right_edge(self):
        y = np.where(T > 0.01, 3.3, 0.0)
        y[-5:] = 0.0                                                     # 右緣才掉（只剩 5 點）
        self.assertIsNotNone(WC.pg_fall(T, y)["fall_ms"])


class _Ln:
    def __init__(self, model):
        self.model = model


class CaptureHooksTest(unittest.TestCase):
    def _cap(self, tpl="SV10"):
        from scope_wave_saver import capture as C
        cap = C.Capture.__new__(C.Capture)
        cap.links = {"master": _Ln("8208HD"), "slave": _Ln("6104B")}
        cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": {}, "ch": 1}]},
                   "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")],
                             "8208HD": [(8, "RSTn")]}, "units": {"6104B": {4: "A"}}}
        cap._arb_on = lambda: True
        cap.logs = []
        cap.log = cap.logs.append
        return cap

    def _waves(self):
        return {("6104B", 1): (T, _step(-0.02, hi=2.97)), ("6104B", 2): (T, _step(-0.02, hi=2.9)),
                ("6104B", 3): (T, np.where((T > 0.012) & (T < 0.252), 3.3, 0.0)),
                ("6104B", 4): (T, np.zeros(N)), ("8208HD", 8): (T, _step(0.0, hi=1.8))}

    def test_buspg_fall_logged_for_tid10(self):
        cap = self._cap()
        r = cap._buspg_fall(2, self._waves(), True)
        self.assertAlmostEqual(r["fall_ms"], 252, delta=0.2)
        self.assertAlmostEqual(r["high_ms"], 240, delta=0.3)                        # 12-10：H 維持多久（+12 → +252 ms）
        self.assertTrue(any("+252 ms 拉低（相對 RSTn ↑；UVLO PG），H 維持 240 ms" in x for x in cap.logs), cap.logs)
        self.assertIsNone(self._cap("SV11")._buspg_fall(2, self._waves(), True))   # 其他 Test ID 不記
        self.assertIsNone(cap._buspg_fall(2, self._waves(), False))                 # 輔沒觸發不記

    def test_edges_logged(self):
        cap = self._cap()
        w = self._waves()
        self.assertEqual(cap._wave_edges(1, w), [])
        w[("6104B", 2)] = (T, np.where(T < 0.2, 2.9, 2.9 * np.exp(-(T - 0.2) / 0.1)))
        es = cap._wave_edges(1, w)
        self.assertEqual([(e["role"], e["name"], e["side"]) for e in es], [("輔", "VBUS", "右")])
        self.assertTrue(any("可能沒抓完整" in x and "輔 VBUS 右緣" in x and "往左移" in x for x in cap.logs))


class ReportTest(unittest.TestCase):
    def test_attention_and_key(self):
        from scope_wave_saver import report as RP
        t_head = ["序號", "Case", "條件", "觸發", "PC recognition", "Notes"]
        s_head = ["序號", "NVMe 判定", "NVMe 說明", "觸發方式"]

        def col(r, name):
            i = {h: k for k, h in enumerate(s_head)}.get(name)
            return r[i] if i is not None and i < len(r) else ""
        t_rows = [["1", "01", "90 % = 2.97 V", "OK", "FAIL", ""], ["2", "01", "90 % = 2.97 V", "OK", "FAIL", ""],
                  ["3", "02", "100 % = 3.3 V", "OK", "PASS", ""]]
        s_rows = [["1", "掉盤", "", "觸發"], ["2", "掉盤", "", "觸發"], ["3", "OK", "", "觸發"]]
        edge = [{"role": "輔", "name": "VBUS", "side": "右", "from": 2.9, "to": 1.2}]
        caps = [{"seq": 1, "pmeas": [{"訊號": "VIN", "參數": "MEAN", "示波器值": 2.968}],
                 "buspg": {"high": True, "rise_ms": -6.0, "fall_ms": 251.0, "high_ms": 257.0}, "edge": edge},
                {"seq": 2, "pmeas": [{"訊號": "VIN", "參數": "MEAN", "示波器值": 2.970}],
                 "buspg": {"high": True, "rise_ms": -5.0, "fall_ms": 255.0}, "edge": edge},      # 舊 info.json 沒 high_ms → 用 fall − rise
                {"seq": 3, "pmeas": [{"訊號": "VIN", "參數": "MEAN", "示波器值": 3.301}], "buspg": {"high": True, "fall_ms": None}}]
        sc = RP.case_summary(t_head, t_rows, s_rows, col, caps, {"test_id": 10})
        self.assertIn("BUSPG ↓ +251–255 ms（H 257–260 ms）", sc["rows"][0][5])     # 12-10：H 維持多久也寫
        self.assertNotIn("BUSPG", sc["rows"][1][5])                      # 100 % 沒拉低 → 不寫
        att = [(h, t) for _k, h, t in sc["attention"]]
        hit = [x for x in att if x[0] == "! 輔 VBUS 右緣沒抓完整"]
        self.assertEqual(len(hit), 1)                                     # 同一個通道／邊合成一行
        self.assertIn("Case 01 第 1 輪、Case 01 第 2 輪（共 2 次）", hit[0][1])
        self.assertIn("往左移", hit[0][1])
        self.assertIn("BUSPG ↓", sc["criteria"])


if __name__ == "__main__":
    unittest.main()
