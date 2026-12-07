# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「Ramp 也可以等同 Test ID 10 抓圖方式，不過有 ramp up／ramp down，這也要有 VIN slew rate」
「Ramp up ＋ 8CH on waveform；Ramp down ＋ 8CH off waveform」「PLP 有放電時間，每次 PC on/off 時間要大於 3~5 秒」"""
import os
import sys
import threading
import time
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver.figs import slew_rate  # noqa: E402


def _ramp(t1, up=True, v=3.3, n=4000, span=None, t0=None):
    span = span or 2.5 * t1
    t = np.linspace(-span / 2, span / 2, n)
    t0 = -t1 / 2 if t0 is None else t0
    frac = np.clip((t - t0) / t1, 0, 1)
    y = v * (frac if up else 1 - frac)
    return t, y


class SlewRate(unittest.TestCase):
    def test_up(self):
        t, y = _ramp(0.01)                                   # 3.3 V / 10 ms = 0.33 V/ms
        r = slew_rate(t, y)
        self.assertAlmostEqual(r["VIN"], 0.33, delta=0.01)
        self.assertAlmostEqual(r["t1090_ms"], 8.0, delta=0.1)

    def test_down_negative(self):
        t, y = _ramp(1.0, up=False)
        r = slew_rate(t, y)
        self.assertAlmostEqual(r["VIN"], -0.0033, delta=0.0002)

    def test_ramp_not_in_window(self):
        t, y = _ramp(1.0, span=0.2, t0=-0.9)                 # 畫面只看到中間一段
        self.assertIn("why", slew_rate(t, y, full=3.3))

    def test_flat(self):
        self.assertIn("why", slew_rate(np.linspace(0, 1, 1000), np.full(1000, 3.3)))


class RampTimebase(unittest.TestCase):
    def test_short_ramp_keeps_user(self):
        self.assertEqual(C.ramp_timebase(0.00165, False, 0.01, 0.06), (0.01, 0.06))
        self.assertEqual(C.ramp_timebase(0.00165, True, 0.01, 0.06, 0.05), (0.01, 0.06))   # 觸發前 110 ms 夠包 PLP 50 ms

    def test_long_ramp_fits_up(self):
        for t1 in (0.1, 1.0, 5.0):
            td, dl = C.ramp_timebase(t1, False, 0.01, 0.06)
            self.assertLessEqual(t1 / td, 7.0 + 1e-9)                # 整段 ramp ≤ 7 格
            self.assertAlmostEqual(5 + dl / td, 7.5)
            self.assertIn(round(td / 10 ** np.floor(np.log10(td)), 6), (1.0, 2.0, 5.0))

    def test_down_covers_plp_hold(self):
        """12-07 實機：Ramp down 觸發（RSTn ↓）在 VIN 掉到 0 之後 ≥ 96 ms → 觸發前要包住 t1 ＋ PLP 撐住時間"""
        for t1 in (0.00165, 0.1, 5.0):
            for hold in (0.1, 0.5, 2.0):
                td, dl = C.ramp_timebase(t1, True, 0.02, -0.0036, hold)
                pre = (5 + dl / td) * td
                self.assertGreaterEqual(pre, 1.3 * (t1 + hold) - 1e-9)
                self.assertAlmostEqual(5 + dl / td, 9.0)
        # 使用者時基觸發前已經夠長 → 照用
        self.assertEqual(C.ramp_timebase(0.00165, True, 0.5, 2.0, 0.1), (0.5, 2.0))

    def test_snap(self):
        self.assertEqual(C._snap125(0.17), 0.2)
        self.assertEqual(C._snap125(0.2), 0.2)
        self.assertEqual(C._snap125(0.6), 1.0)


def _sv3_cap(t1_list="1.65/1000", dirs="上+下"):
    cap = C.Capture.__new__(C.Capture)
    p = {k: v for k, _lb, v, *_r in T.FIELDS["SV3"]} if hasattr(T, "FIELDS") else {}
    p.update({"vin": "3.3", "t1": t1_list, "dir": dirs})
    ns = T.n_sweep("SV3", p)
    cap.cfg = {"arb": {"chans": [{"tpl": "SV3", "p": p, "ch": 1, "label": "VIN"}], "sweep_mode": "each", "cases": []}}
    return cap, p, ns


class CasePowersOff(unittest.TestCase):
    def test_up_down(self):
        cap, p, ns = _sv3_cap()
        labs = [c["label"] for c in T.tid_cases("SV3", p)]
        self.assertEqual(len(labs), ns)
        for seq in range(1, ns + 1):
            lab = labs[seq - 1]
            self.assertEqual(cap._case_powers_off(seq), "down" in lab.lower(), lab)
            t1 = cap._ramp_t1(seq)
            self.assertIsNotNone(t1, lab)

    def test_not_ramp(self):
        cap = C.Capture.__new__(C.Capture)
        cap.cfg = {"arb": {"chans": [{"tpl": "SV10", "p": {"vin": "3.3"}, "ch": 1}], "sweep_mode": "each", "cases": []}}
        self.assertIsNone(cap._ramp_t1(1))


class CaseTimebase(unittest.TestCase):
    def _cap(self):
        cap, p, ns = _sv3_cap("1.65/1000")
        sent = {"slave": [], "master": []}

        class L:
            def __init__(self, role, model, td, dl):
                self.role, self.model, self.td, self.dl = role, model, td, dl

            def w(self, c):
                sent[self.role].append(c)
                if c.startswith("TIME_DIV "):
                    self.td = float(c.split()[1])
                if c.startswith("TRIG_DELAY "):
                    self.dl = float(c.split()[1])

            def q(self, c):
                return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")
        cap.links = {"slave": L("slave", "6104B", 0.01, 0.0), "master": L("master", "8208HD", 0.01, 0.0)}
        cap._plp_hold = 0.1
        cap._pm_slots = {"8208HD": [{"p": 1, "param": "MEAN", "where": "scope", "ch1": 1}],
                         "6104B": [{"p": 1, "param": "MEAN", "where": "scope", "ch1": 1}]}
        cap.log = lambda *_a: None
        labs = [c["label"] for c in T.tid_cases("SV3", p)]
        return cap, sent, labs

    def test_long_ramp_then_restore(self):
        cap, sent, labs = self._cap()
        seq = next(i + 1 for i, lb in enumerate(labs) if "1000" in lb and "down" in lb.lower())
        cap._case_timebase(seq)
        self.assertIn("TIME_DIV 0.2", sent["slave"])                # 1.3 × (1 s ＋ 0.1 s) / 9 → 0.2 s/div
        self.assertIn("TRIG_DELAY 0.8", sent["slave"])               # 觸發點第 9 格
        self.assertFalse(any(c.startswith("TIME_DIV") for c in sent["master"]))   # 主（8 CH）照使用者時基
        # 下電 → Mean 在觸發前
        g = [c for c in sent["master"] if "GateStart" in c]
        self.assertTrue(g and float(g[-1].split("=")[1].strip(" '")) < 5)
        cap._restore_timebase()
        self.assertEqual(sent["slave"][-2:], ["TIME_DIV 0.01", "TRIG_DELAY 0"])

    def test_short_up_no_change(self):
        cap, sent, labs = self._cap()
        seq = next(i + 1 for i, lb in enumerate(labs) if "1.65" in lb and "up" in lb.lower())
        cap._case_timebase(seq)
        self.assertFalse(any(c.startswith("TIME_DIV") or c.startswith("TRIG_DELAY") for c in sent["slave"]))
        self.assertFalse(sent["master"])                     # 上電 Gate 跟開跑時一樣 → 不重送
        cap._restore_timebase()
        self.assertFalse(sent["slave"])


class PlpLearn(unittest.TestCase):
    def _cap(self):
        cap = C.Capture.__new__(C.Capture)
        logs = []
        cap.log = logs.append
        return cap, logs

    def test_measured(self):
        cap, logs = self._cap()
        t = np.linspace(-0.5, 0.5, 20001)
        y = np.where(t < -0.3, 3.3, np.where(t < -0.29, 3.3 * (-0.29 - t) / 0.01, 0.0))   # 10 ms 下降，-290 ms 到 0
        r = slew_rate(t, y, full=3.3)
        self.assertLess(r["VIN"], 0)
        h = cap._plp_learn(2, (t, y), r)
        self.assertAlmostEqual(h, 291, delta=2)
        self.assertAlmostEqual(cap._plp_hold, 0.291, delta=0.002)

    def test_flat_zero_doubles(self):
        cap, logs = self._cap()
        t = np.linspace(-0.0964, 0.1036, 1000)
        cap._plp_learn(2, (t, np.full(1000, 0.02)), None)
        self.assertGreaterEqual(cap._plp_hold, 2 * 0.0964)
        self.assertGreaterEqual(cap._plp_hold, 2 * C.PLP_HOLD_GUESS_S)
        self.assertTrue(any("PLP" in s for s in logs))


class ReportDownPlp(unittest.TestCase):
    def test_down_not_fail(self):
        import html as H
        from scope_wave_saver import report as R

        def it(seq, pg):
            return {"seq": seq, "means": {"VIN": 3.3, "BUSPG": pg}, "img": None, "how": "", "nv": "", "link": ""}
        g = [("Case 1 t1 1.65 ms Ramp up", "up", 3.3, [it(1, 3.3)]),
             ("Case 2 t1 1.65 ms Ramp down", "down", 3.3, [it(2, 0.0)])]
        out = R._result_html(g, H.escape, lambda p: p, "Test ID 3", "3.3", "")
        self.assertIn("<td>—（下電）</td>", out)
        self.assertNotIn("Fail", out)


class RampWaveGrid(unittest.TestCase):
    def test_t1_rows_up_down_side_by_side(self):
        import html as H
        from scope_wave_saver import report as R

        def it(seq, lab):
            return {"seq": seq, "label": lab, "img": f"/x/{seq}.png", "how": "主觸發", "nv": "OK" if "up" in lab else ""}
        ramp = {0.00165 * 1e3: {"up": [it(1, "t1 1.65 ms Ramp up")], "down": [it(2, "t1 1.65 ms Ramp down")]},
                165.0: {"up": [it(3, "t1 165 ms Ramp up")], "down": []}}
        out = R._ramp_wave_grid(ramp, H.escape, lambda p: p)
        self.assertIn("<th>Power On（Ramp up）</th><th>Power Off（Ramp down）</th>", out)
        self.assertLess(out.index("t1 1.65 ms"), out.index("t1 165 ms"))
        row = out[out.index("t1 1.65 ms"):out.index("t1 165 ms")]
        self.assertLess(row.index("/x/1.png"), row.index("/x/2.png"))         # 同一列：up 在左、down 在右
        self.assertIn("沒有這個 case", out[out.index("t1 165 ms"):])


class PlpHold(unittest.TestCase):
    def test_default_5s(self):
        self.assertGreaterEqual(C.OFF_S_DEF, 5.0)

    def test_after_ramp_down_waits_remaining(self):
        """上一個 case 停在 0 V（Ramp down）→ 0 V 要停滿 off_s 才下一個 Ramp up"""
        cap, p, ns = _sv3_cap()
        cap.cfg["arb"]["off_s"] = 0.3
        cap.stop_evt = threading.Event()
        logs = []
        cap.log = logs.append
        cap._arb_end = {1: 0.0}
        cap._arb_off_t = {1: time.monotonic() - 0.1}
        up = next(i + 1 for i, c in enumerate(T.tid_cases("SV3", p)) if "up" in c["label"].lower())
        x = cap.cfg["arb"]["chans"][0]
        _i, cfg = cap._arb_build(up, x)
        t0 = time.monotonic()
        cap._pre_discharge(up, x, cfg)
        self.assertGreaterEqual(time.monotonic() - t0, 0.15)
        self.assertTrue(any("PLP" in s for s in logs))


if __name__ == "__main__":
    unittest.main()
