# -*- coding: utf-8 -*-
"""0.138（12-16 使用者：「確認上下疊圖時 輔波形要在主波形前 這樣時序才一致，不是只有記錄」）：
上下實圖要時間格對齊 → 每個 case arm 前主時基一律跟輔一樣（T/div、Delay），整輪跑完改回；
各自觸發（Test ID 11／12 線沒接）→ 主改回原本的；上下圖標題照實寫對齊或沒對齊"""
from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import pmeas as PM  # noqa: E402


class _L:
    def __init__(self, td, dl, model, sim=False):
        self.td, self.dl, self.model, self.sent = td, dl, model, []
        self.dev = type("D", (), {"sim": sim})()

    def q(self, c):
        if c.startswith("VBS?"):
            return "VBS TriggerOut"
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")

    def w(self, c):
        self.sent.append(c)
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])


def _cap(tpl, slave_tb, master_tb=(0.01, -0.03), arb=True, **pv):
    cap = C.Capture.__new__(C.Capture)
    cap.logs = []
    cap.log = cap.logs.append
    cap.links = {"slave": _L(*slave_tb, "6104B"), "master": _L(*master_tb, "8208HD")}
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    p.update(vin="3.3", **pv)
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p, "ch": 1}], "nsweep": 2}, "count": 2,
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")], "8208HD": [(1, "CORE"), (8, "RSTn")]}}
    cap._arb_on = lambda: arb
    cap._pm_slots = {"6104B": PM.parse(PM.fixed_rows("6104B", tpl=tpl), "6104B", 4),
                     "8208HD": PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)}
    return cap


class MasterFollow(unittest.TestCase):
    def setUp(self):
        self._pend = C._tb_pending_path
        C._tb_pending_path = lambda role="slave": os.path.join(os.path.dirname(__file__), f"_tmp_tb_pending_mf_{role}.json")

    def tearDown(self):
        for role in ("slave", "master"):
            try:
                os.remove(C._tb_pending_path(role))
            except OSError:
                pass
        C._tb_pending_path = self._pend

    def test_tid10_std(self):
        cap = _cap("SV10", C.SLAVE_TB_STD["SV10"])                      # 輔已是 Test ID 10 標準時基
        ms = cap.links["master"]
        cap._case_timebase(1)
        self.assertEqual((ms.td, ms.dl), C.SLAVE_TB_STD["SV10"])
        self.assertTrue(any("第 1 次：主 8208HD 時基跟輔一樣 0.05 s/div、觸發點第 5 格（上下實圖時間格對齊" in x
                            for x in cap.logs), cap.logs)
        # 主的 Mean Gate 依新的主時基重算（0.05 s/div）
        gs = [c for c in ms.sent if "GateStart" in c]
        self.assertTrue(gs)
        n = len(ms.sent)
        cap._case_timebase(2)
        self.assertEqual(len(ms.sent), n)                                 # 一樣就不再送
        cap._restore_timebase()
        self.assertEqual((ms.td, ms.dl), (0.01, -0.03))                   # 整輪跑完改回

    def test_tid3_ramp_follows_each_case(self):
        cap = _cap("SV3", (0.01, -0.03))
        cap._ramp_t1 = lambda seq: 1.0                                    # 這個 case t1 = 1 s（Ramp up）
        cap._case_powers_off = lambda seq: False
        ss, ms = cap.links["slave"], cap.links["master"]
        cap._case_timebase(1)
        self.assertEqual((ms.td, ms.dl), (ss.td, ss.dl))                  # Ramp：輔包住整段 ramp，主跟著
        self.assertNotEqual(ss.td, 0.01)
        cap._restore_timebase()
        self.assertEqual((ms.td, ms.dl), (0.01, -0.03))

    def test_same_already_no_write(self):
        cap = _cap("SV4", (0.01, -0.03), (0.01, -0.03))                   # 使用者已「套用到兩台」→ 不用改
        cap._case_timebase(1)
        self.assertFalse([c for c in cap.links["master"].sent if c.startswith(("TIME_DIV", "TRIG_DELAY"))])
        self.assertFalse(any("時基跟輔一樣" in x for x in cap.logs))

    def test_not_arb_untouched(self):
        cap = _cap("SV10", (0.05, 0.0), arb=False)
        cap._master_follow_slave(1)
        self.assertEqual(cap.links["master"].sent, [])

    def test_self_trigger_unsynced_restores(self):
        cap = _cap("SV12", C.SLAVE_TB_STD["SV12"])
        ms = cap.links["master"]
        cap._case_timebase(1)                                             # 實機、線還沒判定 → 主跟輔
        self.assertEqual((ms.td, ms.dl), C.SLAVE_TB_STD["SV12"])
        cap._rev_off = True                                               # 線沒接 → 各自觸發 → 主改回
        cap._case_timebase(2)
        self.assertEqual((ms.td, ms.dl), (0.01, -0.03))

    def test_stack_title(self):
        cap = _cap("SV10", (0.05, 0.0), (0.05, 0.0))
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._unsync = False
        self.assertEqual(cap._stack_title(ms, ss, True), "上：輔 SLAVE　／　下：主 MASTER（時間格對齊：0.05 s/div、觸發點第 5 格）")
        ms.td = 0.01
        self.assertIn("⚠ 時基不同：輔 0.05 s/div、主 0.01 s/div", cap._stack_title(ms, ss, True))
        cap._unsync = True
        self.assertIn("兩台各自觸發，時間格沒對齊", cap._stack_title(ms, ss, True))
        self.assertIn("輔沒觸發", cap._stack_title(ms, ss, False))

    def test_tb_same(self):
        self.assertTrue(C._tb_same((0.05, 0.0), (0.05, 1e-12)))
        self.assertFalse(C._tb_same((0.05, 0.0), (0.05, -0.1)))
        self.assertFalse(C._tb_same((0.05, 0.0), (0.02, 0.0)))


if __name__ == "__main__":
    unittest.main()
