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
