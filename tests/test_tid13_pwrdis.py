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


class FakePsuAll:
    """記下全部 SCPI（含通道）；MEAS 讀回 0 V（放電馬上到）"""
    up = True

    def __init__(self):
        self.cmds = []

    def call(self, f):
        outer = self

        class D:
            def w(_s, c):
                outer.cmds.append(c)

            def q(_s, c):
                return "0.0"
        return f(D())

    def volts(self):
        return [c for c in self.cmds if c.startswith("VOLT ")]


def _cap_vin(reboot, item="2", **p):
    from scope_wave_saver.capture import Capture
    cfg = {"nvme": {"reboot": reboot, "gate": True, "fail_s": 180},
           "arb": {"chans": [{"ch": 3, "tpl": "SV13", "p": dict(P, item=item, **p)}], "off_s": 0.05, "end": "off"}}
    cap = Capture({}, cfg, log=lambda *_: None, psu=FakePsuAll())
    cap.run_dir = tempfile.mkdtemp()
    cap._nv = FakeNv()
    logs = []
    cap.log = logs.append
    return cap, logs


class DutVinFromN6705Test(unittest.TestCase):
    """0.116（12-10 使用者：「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」）"""

    def test_defaults_and_gui_channels(self):
        self.assertEqual((P["pch"], P["vch"], P["vin"]), ("3", "1", "3.3"))
        from scope_wave_saver.gui import pwrdis_chans
        self.assertEqual(pwrdis_chans(P), (3, 1))
        self.assertEqual(pwrdis_chans(dict(P, vch="0")), (3, None))            # 0 = 主機板供電（照舊）
        with self.assertRaises(ValueError):
            pwrdis_chans(dict(P, vch="3"))                                     # 同一個通道不行
        with self.assertRaises(ValueError):
            pwrdis_chans(dict(P, pch="5"))
        with self.assertRaises(ValueError):                                        # 0.117：N6705B／C 只有 CH1、CH3
            pwrdis_chans(dict(P, pch="2"))
        with self.assertRaises(ValueError):
            pwrdis_chans(dict(P, vch="4"))

    def test_reboot_vin_off_then_on_at_boot(self):
        order = []

        def reboot(log, stop_evt, during_off=None, on_boot=None, **kw):
            order.append(("off", during_off()))
            order.append(("boot", on_boot()))                                  # PWR_SW 按下那一刻
            return True, "主機已連回"
        cap, logs = _cap_vin(reboot, item="4")                                  # PWRDIS-4 = H:Start
        self.assertEqual(cap._pw_vin_ch(), 1)
        cap._pw_begin(1)
        off, boot = order[0][1], order[1][1]
        self.assertIn("CH1 DUT VIN 放電到 0.000 V、停 0.05 s", off)            # 主機關著：DUT 先斷電
        self.assertIn("CH3 PWRDIS H", off)                                    # 斷電期間設 Start 準位
        self.assertNotIn("DUT VIN 3.3 V ON", off)                             # 主機 S5 時 DUT 不上電
        self.assertEqual(boot, "CH1 DUT VIN 3.3 V ON（讀回 0.000 V）")          # 開機那一刻才上電
        self.assertEqual(cap.psu.volts(), ["VOLT 0,(@1)", "VOLT 3.3,(@3)", "VOLT 3.3,(@1)"])
        self.assertTrue(cap._pw_vin_up)
        self.assertTrue(any("CH1 DUT VIN 先放電，按下開機那一刻才上電" in x for x in logs))

    def test_old_reboot_without_on_boot(self):
        def reboot(log, stop_evt, during_off=None, boot_s=None, retries=None):   # 舊版：不收 on_boot
            return True, during_off()
        cap, _l = _cap_vin(reboot)
        ok, msg = cap._pw_reboot(1, "L", "test")
        self.assertTrue(ok)
        self.assertIn("CH1 DUT VIN 3.3 V ON", msg)                             # 關機期間最後就回 VIN
        self.assertEqual(cap.psu.volts(), ["VOLT 0,(@1)", "VOLT 0,(@3)", "VOLT 3.3,(@1)"])

    def test_precheck_turns_vin_on_once(self):
        cap, _l = _cap_vin(lambda *a, **k: (True, ""))
        t1 = cap._pw_power("L")
        self.assertIn("CH3 PWRDIS L", t1)
        self.assertIn("CH1 DUT VIN 3.3 V ON", t1)
        t2 = cap._pw_power("L")
        self.assertNotIn("DUT VIN", t2)                                        # 已經開著 → 不再送
        self.assertEqual(cap.psu.volts(), ["VOLT 0,(@3)", "VOLT 3.3,(@1)", "VOLT 0,(@3)"])

    def test_motherboard_power_unchanged(self):
        seen = []

        def reboot(log, stop_evt, during_off=None, **kw):
            seen.append(during_off())
            self.assertNotIn("on_boot", kw)
            return True, "主機已連回"
        cap, _l = _cap_vin(reboot, vch="0")
        self.assertIsNone(cap._pw_vin_ch())
        cap._pw_reboot(1, "H", "test")
        self.assertEqual(seen, ["關機期間 CH3 PWRDIS H（3.3 V，讀回 0.000 V）"])
        self.assertEqual(cap.psu.volts(), ["VOLT 3.3,(@3)"])
        self.assertIsNone(cap._dut_zero_fn({}))                                 # 主機板供電：沒有 DUT 電可斷

    def test_dut_zero_and_end_off(self):
        cap, logs = _cap_vin(lambda *a, **k: (True, ""))
        fn = cap._dut_zero_fn({})
        self.assertIn("CH1 放電到", fn())                                       # 重試時斷的是 DUT VIN（CH1），不是 PWRDIS
        cap.psu.cmds.clear()
        cap._arb_safe("結束")
        self.assertIn("OUTP OFF,(@1)", cap.psu.cmds)                            # 結束後＝輸出 OFF → DUT VIN 也關
        self.assertTrue(any("CH1 DUT VIN 輸出 OFF" in x for x in logs))
        cap.cfg["arb"]["end"] = "keep"
        cap.psu.cmds.clear()
        cap._arb_safe("結束")
        self.assertNotIn("OUTP OFF,(@1)", cap.psu.cmds)

    def test_end_back_to_nominal(self):
        """0.117（12-10「或回到板子電壓預設」「好 照你建議」）：回到標稱 VIN → PWRDIS L（0 V）、DUT VIN 3.3 V，輸出 ON"""
        cap, logs = _cap_vin(lambda *a, **k: (True, ""))
        cap.cfg["arb"]["end"] = "nominal"
        cap.psu.cmds.clear()
        cap._arb_safe("結束")
        self.assertIn("VOLT 0,(@3)", cap.psu.cmds)
        self.assertIn("VOLT 3.3,(@1)", cap.psu.cmds)
        self.assertIn("OUTP ON,(@1)", cap.psu.cmds)
        self.assertIn("OUTP ON,(@3)", cap.psu.cmds)
        self.assertNotIn("OUTP OFF,(@1)", cap.psu.cmds)
        self.assertTrue(any("回到標稱 CH1 3.3 V、CH3 0 V" in x for x in logs), logs)
        cap.psu.cmds.clear()
        cap._arb_safe("掉盤停止", hold=True)                                   # 掉盤停止一律留現場
        self.assertNotIn("OUTP OFF,(@1)", cap.psu.cmds)
        self.assertFalse(any(c.startswith("VOLT") for c in cap.psu.cmds))

    def test_end_key_and_old_settings(self):
        from scope_wave_saver.gui import END_OPTS, end_key
        self.assertEqual([end_key(x) for x in END_OPTS], ["off", "nominal", "keep"])
        self.assertEqual((end_key("輸出 OFF"), end_key("維持最後電壓"), end_key("")), ("off", "keep", "off"))   # 舊設定檔


if __name__ == "__main__":
    unittest.main()
