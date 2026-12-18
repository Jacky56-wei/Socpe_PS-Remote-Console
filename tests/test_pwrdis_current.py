# -*- coding: utf-8 -*-
"""0.135（12-15 使用者問「PWRDIS IOL IOH 是多少」→ 規格沒有 →「要」實際量）：
Test ID 13 PWRDIS pattern 跑的時候背景量 N6705 PWRDIS 通道 V／I，依讀回電壓分 H／L 整理；
N6761A／N6762A 先把電流量測檔改小、量完改回；報告主要實測列 H／L 電流。
＋「有多的 p 可以顯示嗎」：Test ID 3／4／10 6104B P7 = C3 BUSPG Delay（相對主 RSTn 觸發）"""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import n6705 as N  # noqa: E402
from scope_wave_saver import pmeas as PM  # noqa: E402
from scope_wave_saver import pwrdisi as PI  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402


class _Psu:
    """Link 替身：call(fn) → fn(dev)，同一時間一個（同 link.Link 的 RLock）"""
    def __init__(self, dev):
        self.dev, self.lock = dev, threading.RLock()

    def call(self, fn, *a, **kw):
        with self.lock:
            return fn(self.dev, *a, **kw)


def _sim(ch=3, model="N6762A", hv=3.3):
    d = N.SimN6705()
    d.open()
    d.mods[ch] = model
    d.labels[ch] = "PWRDIS"
    d.out[ch] = True
    d.mode[ch] = "ARB"
    # 0–0.4 s L、0.4–0.8 s H、0.8 s 起 L（換準位瞬間）
    d.run[ch] = (time.time(), [0.0, 0.4, 0.4, 0.8, 0.8, 5.0], [0.0, 0.0, hv, hv, 0.0, 0.0])
    return d


class Stats(unittest.TestCase):
    def test_levels(self):
        smp = [(0.0, 0.001, 1e-7), (0.2, 3.29, 3.3e-4), (0.4, 3.31, 3.4e-4), (0.6, 1.6, 1.6e-4), (0.8, 0.0, -2e-7)]
        st = PI.stats(smp, 3.3, 0.0)
        self.assertEqual((st["H"]["n"], st["L"]["n"], st["mid"]), (2, 2, 1))
        self.assertAlmostEqual(st["H"]["mean"], 3.35e-4)
        self.assertAlmostEqual(st["H"]["max"], 3.4e-4)
        self.assertIn("H 3.3 V 平均 335 µA", PI.text(st))
        self.assertIn("L 0.0005 V 平均 -0.05 µA", PI.text(st))
        self.assertEqual(PI.fmt_a(1.5e-3), "1.5 mA")
        # item 9 IO level：H = VIH min 2.1 V、L = VIL max 0.3 V
        st9 = PI.stats([(0, 2.1, 2.1e-4), (0.2, 0.3, 3e-5)], 2.1, 0.3)
        self.assertEqual((st9["H"]["n"], st9["L"]["n"]), (1, 1))
        self.assertIn("H 沒量到", PI.text(PI.stats([(0, 0.0, 0.0)], 3.3, 0.0)))


class SamplerSim(unittest.TestCase):
    def test_low_range_and_restore(self):
        d = _sim()
        smp = PI.Sampler(_Psu(d).call, 3, time.time() + 1.2, period=0.03, model="N6762A").start()
        time.sleep(1.4)
        smp.stop()
        sent = [c for c in d.sent if c.startswith("SENS:CURR:RANG")]
        self.assertEqual(sent, ["SENS:CURR:RANG 0.01,(@3)", "SENS:CURR:RANG 3.06,(@3)"])   # 改小檔 → 量完改回
        self.assertAlmostEqual(smp.rng, 0.01)
        self.assertIn("N6762A 電流量測檔設 0.01 A", smp.rng_note)
        st = PI.result(smp, 3.3, 0.0)
        self.assertGreater(st["H"]["n"], 3)
        self.assertGreater(st["L"]["n"], 3)
        self.assertAlmostEqual(st["H"]["mean"], 3.3 / N.SIM_PWRDIS_R, places=6)
        self.assertAlmostEqual(st["L"]["mean"], 0.0, places=9)
        self.assertEqual(st["ch"], 3)
        self.assertTrue(st["samples"])

    def test_other_module_keeps_range(self):
        d = _sim(model="N6754A")
        smp = PI.Sampler(_Psu(d).call, 3, time.time() + 0.3, period=0.05, model="N6754A").start()
        time.sleep(0.5)
        smp.stop()
        self.assertFalse([c for c in d.sent if c.startswith("SENS:CURR:RANG")])
        self.assertIn("N6754A 用目前的量測檔", smp.rng_note)
        self.assertTrue(smp.samples)

    def test_stop_event_and_errors(self):
        ev = threading.Event()
        calls = []

        def bad(fn):
            calls.append(1)
            raise OSError("VI_ERROR_TMO")
        smp = PI.Sampler(bad, 3, time.time() + 5, ev, period=0.01, model="").start()
        time.sleep(0.3)
        smp.stop()
        self.assertTrue(any("連續 5 次讀不到" in e for e in smp.errors), smp.errors)
        ev.set()
        smp2 = PI.Sampler(_Psu(_sim()).call, 3, time.time() + 5, ev, period=0.01).start()
        smp2.stop(1.0)
        self.assertFalse(smp2._th.is_alive())


class CaptureHook(unittest.TestCase):
    def test_start_finish_info(self):
        d = _sim()
        cap = C.Capture.__new__(C.Capture)
        cap.cfg = {"arb": {"chans": [{"ch": 3, "tpl": "SV13", "p": {"hv": "3.3"}}]}}
        cap.psu = _Psu(d)
        cap.stop_evt = threading.Event()
        cap._pw = {"seq": 4, "hv": 3.3, "lv": 0.0}
        cap._pw_i = cap._pw_i_last = None
        cap.logs = []
        cap.log = cap.logs.append
        cap._arb_on = lambda: True
        cap._pw_i_start(4, time.time() + 1.0)
        self.assertTrue(any("背景量 N6705 CH3 N6762A 電流" in x for x in cap.logs), cap.logs)
        time.sleep(1.5)
        st = cap._pw_i_finish(4)
        self.assertIsNotNone(st)
        self.assertEqual(cap._pw_i_last["seq"], 4)
        txt = "\n".join(cap.logs)
        self.assertIn("第 4 次 PWRDIS 電流（N6705 CH3；N6762A 電流量測檔設 0.01 A", txt)
        self.assertIn("H 3.3 V 平均 330 µA", txt)
        self.assertIsNone(cap._pw_i_finish(4))                        # 收過了
        cap.cfg["pw_curr"] = False
        cap._pw_i_start(5, time.time() + 1.0)
        self.assertIsNone(cap._pw_i)                                  # 關掉不量


class ReportText(unittest.TestCase):
    def test_key_and_crit(self):
        js = [{"pwrdis_i": {"H": {"mean": 3.3e-4}, "L": {"mean": 2e-7}}},
              {"pwrdis_i": {"H": {"mean": 3.4e-4}, "L": {"mean": 1e-7}}}]
        k = R._key_of(13, "PWRDIS-1", js)
        self.assertEqual(k, "PWRDIS H 電流 330–340 µA｜L 電流 0.1–0.2 µA")
        self.assertEqual(R._key_of(13, "PWRDIS-1", [{}]), "")
        self.assertIn("規格沒有 IOL／IOH", R._CRIT[13])


class BuspgDelayP(unittest.TestCase):
    def test_p7_rows(self):
        for tpl in ("SV3", "SV4", "SV10"):
            sl = PM.parse(PM.fixed_rows("6104B", tpl=tpl), "6104B", 4)
            self.assertEqual((sl[6]["p"], sl[6]["param"], sl[6]["ch1"], sl[6]["where"]), (7, "DELAY", 3, "scope"), tpl)
            cmds = PM.setup_cmds(sl, PM.inst_max("6104B"))
            self.assertIn("VBS 'app.Measure.P7.ParamEngine = \"Delay\"'", cmds)
            self.assertEqual(PM.fixed_rows("8208HD", tpl=tpl), PM.fixed_rows("8208HD"))   # 主機不加
        for tpl in ("SV5", "SV12", "SV13", None):
            self.assertFalse(any(r["param"] == "DELAY" for r in PM.fixed_rows("6104B", tpl=tpl)), tpl)
        sl = PM.parse(PM.fixed_rows("6104B", tpl="SV10"), "6104B", 4)
        PM.apply_gate(sl, PM.mean_gate(0.05, -0.15, "POS"))
        self.assertIsNone(sl[6].get("gate"))                          # Delay 不套 Mean Gate

    def test_local_first_crossing(self):
        """Test ID 10 BUSPG 先拉高又被 UVLO 拉低（頭尾都 L）→ Delay = 第一個 50 % 穿越（拉高那一刻）"""
        t = np.linspace(-0.01, 0.01, 2001)
        y = np.where((t > -0.003) & (t < 0.006), 3.3, 0.0)
        sl = PM.parse(PM.fixed_rows("6104B", tpl="SV10"), "6104B", 4)[6]
        v = PM.local(sl, {3: (t, y)})
        self.assertAlmostEqual(v, -0.003, delta=2e-5)
        y2 = np.where(t > 0.002, 3.3, 0.0)                            # 一般上升
        self.assertAlmostEqual(PM.local(sl, {3: (t, y2)}), 0.002, delta=2e-5)


if __name__ == "__main__":
    unittest.main()
