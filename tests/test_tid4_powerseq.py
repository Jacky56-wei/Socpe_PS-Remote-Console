# -*- coding: utf-8 -*-
"""0.091（12-09 使用者：「Power sequence 也加入」）：Test ID 4 · Power sequence = 正常上電／下電各一次，走 Test ID 3 的 Ramp 流程"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402

P = {k: d for k, _l, d, _u, _s in T.FIELDS["SV4"]}


class Template(unittest.TestCase):
    def test_two_cases_ramp_labels(self):
        cs = T.tid_cases("SV4", P)
        self.assertEqual([c["case"] for c in cs], [1, 2])
        self.assertTrue(cs[0]["label"].startswith("Power On"))
        self.assertTrue(cs[1]["label"].startswith("Power Off"))
        m = [R.RAMP_RE.search(c["label"]) for c in cs]
        self.assertEqual([(x.group(1), x.group(2)) for x in m], [("1", "up"), ("1", "down")])   # 報告走 Ramp 那套
        self.assertEqual(T.TPL_NAME["SV4"], "Test ID 4 · Power sequence")
        self.assertEqual(T.TID_SLOPE["SV4"], "EITHER")

    def test_arb_levels_and_dir(self):
        up = T.build("SV4", P, ch=1, idx=0)
        dn = T.build("SV4", P, ch=1, idx=1)
        self.assertEqual((up.p("v0"), up.p("v1"), up.p("t1")), (0.0, 3.3, 0.001))
        self.assertEqual((dn.p("v0"), dn.p("v1")), (3.3, 0.0))
        self.assertTrue(up.last_value and dn.last_value)
        only = T.tid_cases("SV4", dict(P, dir="上", t1="2"))
        self.assertEqual(len(only), 1)
        self.assertIn("t1 2 ms", only[0]["label"])
        with self.assertRaises(ValueError):
            T.tid_cases("SV4", dict(P, t1="0"))

    def test_capture_treats_as_ramp(self):
        from scope_wave_saver.capture import Capture
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV4", "p": dict(P)}], "off_s": 0.05}}
        cap = Capture({}, cfg, log=lambda *_: None, psu=None)
        self.assertEqual(cap._ramp_t1(1), 0.001)
        self.assertEqual(cap._ramp_t1(2), 0.001)
        self.assertFalse(cap._case_powers_off(1))
        self.assertTrue(cap._case_powers_off(2))

    def test_purpose_text(self):
        self.assertIn("Power sequence", R.m2_purpose({"test_id": 4, "vin": "3.3"}))


if __name__ == "__main__":
    unittest.main()


class SeqOrderTables(unittest.TestCase):
    """12-09「Test ID 4 可自動量測 VIN－Each rail time slot；rise time；fall time，然後按前後排在 report 內」"""
    HEAD = ["rail", "示波器", "CH", "類型", "電壓 平均 V", "電壓 最小 V", "電壓 最大 V", "電壓 次數"] + [
        f"{k} {s}" for k in ("Rise time", "Fall time", "Δt 上電", "Δt 下電") for s in ("平均 ms", "最小 ms", "最大 ms", "次數")]

    def _row(self, name, ch, kind, v, rise, fall, up, dn):
        def q(x):
            return ["參考", "", "", ""] if x == "參考" else (["", "", "", 0] if x is None else [f"{x:.4f}", f"{x - 0.1:.4f}", f"{x + 0.1:.4f}", 3])
        return [name, "8208HD", ch, kind, f"{v:.4f}", "", "", 3] + q(rise) + q(fall) + q(up) + q(dn)

    def test_sorted_by_measured_order(self):
        rows = [self._row("CORE", "C1", "電源", 0.75, 0.5, 2.0, 3.2, 40.0),
                self._row("VIN", "C1", "電源", 3.3, 0.04, 0.05, "參考", "參考"),
                self._row("RSTn", "C8", "邏輯", 1.8, 0.1, 0.1, 9.5, 1.0),
                self._row("GPIO", "C3", "電源", 1.8, 0.4, 1.5, 1.1, None),
                self._row("IBUS (A)", "C4", "電流", 1.0, 0.2, 0.2, None, None)]
        out = R.seq_order_tables(self.HEAD, rows)
        self.assertEqual(len(out), 2)
        on, off = out
        self.assertIn("Power On 順序", on[0])
        self.assertEqual([r[1] for r in on[2]], ["VIN", "GPIO", "CORE", "RSTn"])          # 依 Δt 上電先後
        self.assertEqual([r[0] for r in on[2]], ["1", "2", "3", "4"])
        self.assertEqual(on[2][0][3], "0（參考）")
        self.assertTrue(on[2][1][3].startswith("1.1000（"))
        self.assertTrue(on[2][2][4].startswith("0.5000"))                                 # Rise time
        self.assertEqual([r[1] for r in off[2]], ["VIN", "RSTn", "CORE", "GPIO"])         # 下電先後；GPIO 沒量到排最後
        self.assertEqual(off[2][-1][0], "—")
        self.assertEqual(off[2][-1][3], "—（沒量到）")
        self.assertIn("Fall time ms", off[1])
        self.assertNotIn("IBUS (A)", [r[1] for r in on[2]])                               # 電流不排

    def test_no_data_no_table(self):
        self.assertEqual(R.seq_order_tables(self.HEAD, [self._row("VIN", "C1", "電源", 3.3, None, None, "參考", "參考")]), [])
