# -*- coding: utf-8 -*-
"""0.091（12-09 使用者：「把 pwrdis 加進來這個 UI 內，會透過 6705 ARB 去控制 pwrdis，M.2 會由主板供電」
＋選「主機板供 M.2、N6705 只打 PWRDIS」「沿用 All in Test Test ID 13 PWRDIS-1～8」「每個 case 都 PS_ON 重開主機」）"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import nvmecheck as NV  # noqa: E402
from tests.test_host_retry_dut_off import FakeNv  # noqa: E402

P = {k: d for k, _l, d, _u, _s in T.FIELDS["SV13"]}


class TemplateTest(unittest.TestCase):
    def test_eight_items_same_as_all_in_test(self):
        from pwrdis.excel_io import SAMPLE_ROWS
        cs = T.tid_cases("SV13", P)
        self.assertEqual([c["case"] for c in cs], list(range(1, 10)))
        self.assertEqual([c["point"].split("（")[0] for c in cs[:8]], [r[1] for r in SAMPLE_ROWS])

    def test_item9_io_level(self):
        """12-09「PWRDIS 增加一個 M.2 IO level VIH／VIL test case」：H = VIH min、L = VIL max"""
        c9 = T.tid_cases("SV13", P)[8]
        self.assertEqual(c9["case"], 9)
        self.assertIn("IO level", c9["label"])
        self.assertIn("VIH min 2.1 V", c9["point"])
        steps = T.build("SV13", P, idx=8).steps
        self.assertEqual(sorted({v for v, *_r in steps}), [0.3, 2.1])
        p = dict(P, vih="1.8", vil="0.6", item="9")
        self.assertEqual(sorted({v for v, *_r in T.build("SV13", p, idx=0).steps}), [0.6, 1.8])
        with self.assertRaises(ValueError):
            T.tid_cases("SV13", dict(P, vih="0.5", vil="0.6"))
        self.assertEqual(max(v for v, *_r in T.build("SV13", P, idx=1).steps), 3.3)   # 其他 item 照 PWRDIS High
        self.assertIn("SV13", T.TESTIDS)
        self.assertEqual(T.TPL_NAME["SV13"], "Test ID 13 · PWRDIS")

    def test_pattern_to_udef(self):
        c = T.build("SV13", P, ch=3, idx=1)                       # PWRDIS-2
        self.assertEqual(c.shape, "UDEF")
        self.assertEqual(c.channel, 3)
        self.assertTrue(c.last_value)
        self.assertEqual([(v, d) for v, d, *_r in c.steps], [(0.0, 12.0), (3.3, 5.0), (0.0, 30.0), (3.3, 20.0), (3.3, 0.01)])
        self.assertEqual(T.tid_cases("SV13", P)[1]["end"], "H")
        self.assertEqual(T.tid_cases("SV13", P)[3]["end"], "L")

    def test_end_default_long_split_and_io_skip(self):
        steps, skip, end = T.pwrdis_steps("L:Start 12 s → H:600 s → L:End", hv=3.3, end_s=7.0)
        self.assertEqual([round(d, 3) for _v, d, *_r in steps], [12.0, 262.0, 262.0, 76.0, 7.0])
        self.assertEqual(end, "L")
        _s, skip, _e = T.pwrdis_steps("L:Start 1 s → I/O Run → H:5 s → I/O Verify → L:End", end_s=1.0)
        self.assertEqual(skip, 2)
        self.assertIn("I/O 步驟略過", T.tid_cases("SV13", P)[5]["point"])
        c7 = T.build("SV13", P, ch=1, idx=6)                      # ×100 → 202 點 ≤ 511
        self.assertEqual(len(c7.steps), 1 + 200 + 1)

    def test_hv_and_item_selection(self):
        p = dict(P, hv="1.8", item="2/8")
        cs = T.tid_cases("SV13", p)
        self.assertEqual([c["case"] for c in cs], [2, 8])
        self.assertEqual(max(v for v, *_r in T.build("SV13", p, idx=0).steps), 1.8)
        with self.assertRaises(ValueError):
            T.tid_cases("SV13", dict(P, item="10"))


class FakePsu:
    def __init__(self):
        self.dc = []

    def call(self, f):
        class D:
            def w(_s, c):
                if c.startswith("VOLT "):
                    self.dc.append(c)

            def q(_s, c):
                return "0.0"
        return f(D())


def _cap(reboot, item="2"):
    from scope_wave_saver.capture import Capture
    cfg = {"nvme": {"reboot": reboot, "gate": True, "fail_s": 180},
           "arb": {"chans": [{"ch": 3, "tpl": "SV13", "p": dict(P, item=item)}], "off_s": 0.05}}
    cap = Capture({}, cfg, log=lambda *_: None, psu=FakePsu())
    cap.run_dir = tempfile.mkdtemp()
    cap._nv = FakeNv()
    logs = []
    cap.log = logs.append
    return cap, logs


class FlowTest(unittest.TestCase):
    def test_is_pwrdis_and_no_host_off_flow(self):
        cap, _l = _cap(lambda *a, **k: (True, "ok"))
        self.assertTrue(cap._is_pwrdis())
        self.assertFalse(cap._no_hotplug())                       # 主機開著跑 pattern（不是主機關著上電）

    def test_begin_reboots_with_start_level_then_skip_when_booted(self):
        seen = []

        def reboot(log, stop_evt, during_off=None, **kw):
            seen.append(during_off() if during_off else "")
            return True, "主機已連回"
        cap, logs = _cap(reboot, item="4/2")                      # PWRDIS-4 = H:Start、PWRDIS-2 = L:Start
        cap._pw_begin(1)
        self.assertIn("PWRDIS H", seen[0])
        self.assertEqual(cap._pw["boot"]["result"], NV.OK)
        cap._pw_booted = True
        cap._pw_begin(2)                                          # L:Start 且主機已在 L 開好 → 不重開
        self.assertEqual(len(seen), 1)
        self.assertTrue(any("直接跑 pattern" in x for x in logs))

    def test_collect_reboots_low_and_judges(self):
        seen = []

        def reboot(log, stop_evt, during_off=None, **kw):
            seen.append(during_off())
            return True, "主機已連回"
        cap, logs = _cap(reboot)
        cap._pw = {"seq": 1, "t_end": None, "start": "L", "end": "H", "label": "PWRDIS-2 閒置時啟用", "io_skip": 0}
        res = cap._nvme_collect(1)
        self.assertIn("PWRDIS L", seen[0])                       # 重開期間 PWRDIS 一定是 L
        self.assertEqual(res["result"], NV.OK)
        self.assertEqual(res["pwrdis"]["end"], "H")
        self.assertEqual(cap._nv.kicks[0], "PWRDIS pattern 結束（H）主機開著")
        rec, note = cap._rec(res)
        self.assertEqual(rec, "PASS")
        self.assertIn("重開測試主機（PWRDIS L）後認到", note)
        self.assertNotIn("PS_ON", note)                           # 0.115：PS_ON 不控制
        self.assertTrue(cap._pw_booted)

    def test_collect_host_not_back_fail(self):
        cap, _l = _cap(lambda log, stop_evt, during_off=None, **kw: (False, "開機 180 s 還沒連回來"))
        cap._pw = {"seq": 2, "t_end": None, "start": "L", "end": "L", "label": "PWRDIS-1", "io_skip": 0}
        res = cap._nvme_collect(2)
        self.assertEqual(res["result"], NV.DROP)
        self.assertEqual(cap._rec(res)[0], "FAIL")
        self.assertFalse(cap._pw_booted)

    def test_io_level_reboot_at_vil_and_note(self):
        seen = []

        def reboot(log, stop_evt, during_off=None, **kw):
            seen.append(during_off())
            return True, "主機已連回"
        cap, logs = _cap(reboot, item="9")
        cap._pw_booted = True
        cap._pw_begin(1)                                          # L:Start 但 L = VIL max → 一定重開、在 VIL 開機
        self.assertIn("0.3 V", seen[0])
        cap._pw["t_end"] = None
        res = cap._nvme_collect(1)
        self.assertIn("0.3 V", seen[1])                           # 結束重開也停在 VIL max
        rec, note = cap._rec(res)
        self.assertEqual(rec, "PASS")
        self.assertIn("VIL max 0.3 V", note)
        self.assertIn("VIH min 2.1 V", note)
        self.assertFalse(cap._pw_booted)                          # 停在 VIL（不是 0 V）→ 下一個 case 重開

    def test_no_nvme_no_judge(self):
        cap, logs = _cap(lambda *a, **k: (True, ""))
        cap._nv = None
        cap._pw = {"seq": 3, "t_end": None, "start": "L", "end": "H", "label": "PWRDIS-2", "io_skip": 0}
        self.assertIsNone(cap._nvme_collect(3))
        self.assertTrue(any("沒開自動認碟" in x for x in logs))
        self.assertTrue(cap.psu.dc)                              # PWRDIS 回 L

    def test_reboot_between_skipped(self):
        called = []
        cap, _l = _cap(lambda *a, **k: (True, ""))
        cap.cfg["nvme"]["reboot_each"] = lambda *a, **k: called.append(1) or (True, "")
        cap._reboot_between(1, 3)
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
