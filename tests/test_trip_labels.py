# -*- coding: utf-8 -*-
"""0.136（12-15 使用者：「實際波形 BUSPG／RSTn 可以 label vin 轉態觸發電壓嗎」）：
截實圖前讀波形 → BUSPG（輔）／RSTn（主）拉 low／拉 high 那一刻的 VIN → 示波器 Label（LabelsText／LabelsPosition）
→ 截圖 → Label 改回通道名稱"""
from __future__ import annotations

import glob
import json
import os
import sys
import tempfile
import unittest

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import capture as C  # noqa: E402

T = np.linspace(-0.01, 0.01, 20001)          # 1 µs／點
VIN = np.clip((T + 0.01) / 0.01, 0, 1) * 3.3     # −10 ms → 0 ms：0 → 3.3 V 斜坡
BUSPG = np.where(VIN > 3.05, 3.3, 0.0)           # VIN 3.05 V 拉高
RSTN = np.where(T > -0.0005, 1.8, 0.0)           # −0.5 ms 拉高（VIN 3.135 V）


class _Ln:
    def __init__(self, model):
        self.model, self.sent = model, []
        self.dev = self

    def w(self, c):
        self.sent.append(c)

    def q(self, c):
        return "TDIV 2.0E-3 S" if c.startswith("TIME_DIV") else ("TRDL 0 S" if c.startswith("TRIG_DELAY") else "0")

    def call(self, fn, *a, **kw):
        return fn(self, *a, **kw)


def _cap(tpl="SV3", unsync=False):
    cap = C.Capture.__new__(C.Capture)
    cap.cfg = {"arb": {"chans": [{"tpl": tpl}]},
               "chans": {"8208HD": [(1, "CORE"), (8, "RSTn")], "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]}}
    cap.links = {"master": _Ln("8208HD"), "slave": _Ln("6104B")}
    cap._arb_on = lambda: True
    cap._unsync = unsync
    cap.logs = []
    cap.log = cap.logs.append
    return cap


def _waves():
    return {("6104B", 1): (T, VIN), ("6104B", 3): (T, BUSPG), ("8208HD", 8): (T, RSTN)}


class TripLabels(unittest.TestCase):
    def test_vin_at_transitions(self):
        cap = _cap()
        tl = cap._trip_labels(1, _waves(), True)
        self.assertAlmostEqual(tl["vin_at"]["BUSPG"]["rise_v"], 3.05, delta=0.01)
        self.assertAlmostEqual(tl["vin_at"]["RSTn"]["rise_v"], 3.135, delta=0.01)
        (txt, pos), = tl["labels"]["6104B"][3]
        self.assertEqual(txt, "BUSPG ^ VIN 3.05V")
        self.assertAlmostEqual(pos, -0.000758, delta=2e-5)
        self.assertEqual(tl["labels"]["8208HD"][8][0][0], "RSTn ^ VIN 3.14V")
        self.assertIn("BUSPG ↑ VIN 3.04", tl["txt"][0])                  # log 3 位小數（平滑後 3.047 V）
        # 兩台不同步 → RSTn 不標；輔沒觸發 → 不標
        self.assertNotIn("8208HD", _cap(unsync=True)._trip_labels(1, _waves(), True)["labels"])
        self.assertIsNone(_cap()._trip_labels(1, _waves(), False))
        self.assertIsNone(_cap()._trip_labels(1, {("8208HD", 8): (T, RSTN)}, True))      # 沒有 VIN

    def test_fall_and_sv5_uses_trip_value(self):
        vin = np.where(T < 0, 3.3, 2.9)                       # 階梯：0 ms 掉到 2.9 V
        pg = np.where(T < 0.0001, 3.3, 0.0)                   # 0.1 ms 拉低
        w = {("6104B", 1): (T, vin), ("6104B", 3): (T, pg)}
        tl = _cap("SV5")._trip_labels(2, w, True)
        self.assertEqual(tl["labels"]["6104B"][3][0][0], "BUSPG v VIN 2.90V")
        self.assertAlmostEqual(tl["vin_at"]["BUSPG"]["fall_v"], 2.9, delta=0.01)

    def test_write_and_restore(self):
        cap = _cap()
        tl = cap._trip_labels(1, _waves(), True)
        cap._label_spread = lambda: cap.logs.append("spread")
        cap._trip_labels_write(1, tl)
        s_ = cap.links["slave"].sent
        self.assertIn("VBS 'app.Acquisition.C3.LabelsText = \"BUSPG ^ VIN 3.05V\"'", s_)
        self.assertTrue(any(c.startswith("VBS 'app.Acquisition.C3.LabelsPosition = \"-0.000") for c in s_), s_)
        self.assertIn("VBS 'app.Acquisition.C3.ViewLabels = True'", s_)
        self.assertIn("VBS 'app.Acquisition.C8.LabelsText = \"RSTn ^ VIN 3.14V\"'", cap.links["master"].sent)
        self.assertTrue(any("實圖 Label（轉態那一刻的 VIN）：BUSPG ↑ VIN 3.04" in x for x in cap.logs), cap.logs)
        cap._trip_labels_restore(tl)
        self.assertEqual(s_[-2:], ["VBS 'app.Acquisition.C3.LabelsText = \"BUSPG\"'", "VBS 'app.Acquisition.C3.ViewLabels = True'"])
        self.assertEqual(cap.links["master"].sent[-2], "VBS 'app.Acquisition.C8.LabelsText = \"RSTn\"'")
        self.assertEqual(cap.logs[-1], "spread")


class DemoCapture(unittest.TestCase):
    def test_labels_before_screenshot(self):
        """示範模式整段跑：實圖前寫 Label、截圖後改回，info.json 有 vin_at"""
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        from u2core import arbmodule as AM
        bus = SimBus(seed=3)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        c = AM.ArbConfig(channel=3, shape="UDEF", steps=[[12.0, 0.002, 0], [0.0, 0.005, 0], [12.0, 0.01, 0]],
                         last_value=True, dc_value=12.0, name="my")
        cfg = dict(count=1, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="c",
                   chans={"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "NEG"}, trig_text="", force_on_miss=True,
                   autoscale_on_miss=False, autoscale={},
                   arb={"chans": [{"ch": 3, "label": "VIN", "tpl": "CUSTOM", "p": {"cfg": c.to_dict()}, "keep_v": 12.0}],
                        "sweep_mode": "each", "nsweep": 1, "end": "off"})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=120)
        sent = {r: list(links[r].dev.sent) for r in links}
        for ln in list(links.values()) + [psu]:
            ln.close()
        lab = [x for x in logs if "實圖 Label（轉態那一刻的 VIN）" in x]
        self.assertTrue(lab, logs[-12:])
        allc = sent["slave"] + sent["master"]
        k = next(i for i, x in enumerate(allc) if "LabelsText" in x and "VIN" in x)
        self.assertTrue(any(x.startswith("VBS 'app.Acquisition.C") and x.endswith("ViewLabels = True'") for x in allc[k:]))
        info = json.load(open(glob.glob(os.path.join(cap.run_dir, "0001_*", "0001_info.json"))[0], encoding="utf-8"))
        self.assertTrue(info.get("vin_at"), info.keys())


if __name__ == "__main__":
    unittest.main()
