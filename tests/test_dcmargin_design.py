# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「DC margin 帶入 EQ1／PJ2 比較」
- designref.dc_ref：VIN 標稱 < 6 V → PJ2（M.2 3.3 V）、否則 EQ1（U.2 12 V），設計值讀 Autotest_tool dut_power/*.json
- 報告（12-07 改「全部對齊 All in Test」）：Test ID 10 用 All in Test 的兩張表，設計值／VIN 保護門檻另列一張參考表、不判
- 擷取 log：每個準位一行設計對照"""
import os
import sys
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import designref as DR  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402


class DcRef(unittest.TestCase):
    def test_pick_by_vin(self):
        self.assertEqual(DR.dc_dut("3.3"), "PJ2")
        self.assertEqual(DR.dc_dut(12), "EQ1")
        self.assertIsNone(DR.dc_dut("abc"))
        pj2, eq1 = DR.dc_ref("3.3"), DR.dc_ref("12")
        self.assertEqual(pj2["volt"]["CORE"][1:], (0.7683, 0.7917))
        self.assertEqual(eq1["volt"]["CORE"][1:], (0.8443, 0.8703))
        self.assertIn("M2_3V3", pj2["src"])
        self.assertIn("U2_12V", eq1["src"])

    def test_fallback_matches_json(self):
        for k in ("PJ2", "EQ1"):
            ref = DR.dc_ref(dut=k)
            if ref["fallback"]:
                self.skipTest("沒有 Autotest_tool")
            for rail, v in ref["volt"].items():
                self.assertEqual(tuple(v), tuple(DR.DC_FALLBACK[k][rail]), (k, rail))

    def test_judge(self):
        ref = DR.dc_ref(dut="PJ2")
        self.assertEqual(DR.dc_judge(ref, "CORE", 0.776), "in")
        self.assertEqual(DR.dc_judge(ref, "CORE", 0.70), "low")
        self.assertEqual(DR.dc_judge(ref, "NFCORE", 2.6), "high")
        self.assertIsNone(DR.dc_judge(ref, "VIN", 2.97))         # margin 刺激本身不判
        self.assertIsNone(DR.dc_judge(ref, "RSTn", 1.8))         # 沒有範圍
        self.assertIsNone(DR.dc_judge(None, "CORE", 0.7))


class Tid10Tables(unittest.TestCase):
    """12-07「全部對齊 All in Test」：Test ID 10 用 All in Test 的表，設計值／門檻只列參考"""
    def _caps(self, vin="3.3", core_hi=0.80):
        caps = []
        for seq, (pct, v, core, nv) in enumerate(((95, 3.135, 0.777, "OK"), (110, 3.63, core_hi, "FAIL")), 1):
            caps.append({"seq": seq, "means": {"VIN": v, "VBUS": v - 0.01, "CORE": core, "IBUS": 0.12},
                         "nvme": {"result": nv, "link": "Gen5 x4" if nv == "OK" else ""},
                         "arb": {"channels": [{"test_id": 10, "case": seq, "vin": vin,
                                               "case_label": f"{pct:g} % = {v:g} V"}]}})
        return caps

    def test_tables(self):
        tabs = R._tid10_tables(self._caps(), {}, [])
        self.assertEqual(len(tabs), 3)
        t1, t2, t3 = tabs
        self.assertEqual(t1[1], ["Case", "t", "Point", "PC recognition", "Notes"])
        self.assertEqual([r[3] for r in t1[2]], ["PASS", "FAIL"])
        self.assertEqual(t2[0], "Test ID 10 Voltage margin with VIN 3.3V")
        self.assertEqual(t2[1], ["VIN Margin 3.3V", "95%", "110%"])
        labels = [r[0] for r in t2[2]]
        self.assertEqual(labels[0], "Scope CH")
        self.assertIn("Voltage · CORE", labels)
        self.assertIn("Current · IBUS", labels)
        self.assertEqual(labels[-1], "PCIe Gen5 Recognition Result")
        core = next(r for r in t2[2] if r[0] == "Voltage · CORE")
        self.assertEqual(core[1:], ["0.777", "0.8"])                     # 不上色、不判
        self.assertIn("只列參考、不判", t3[0])
        names = [r[0] for r in t3[2]]
        self.assertIn("CORE", names)
        self.assertIn("MP5519 VCLAMP（Input OVP，MODE LOW）", names)
        self.assertIsNone(t3[3]["verdict_col"])

    def test_eq1_keeps_12v(self):
        tabs = R._tid10_tables(self._caps(vin="12"), {}, [])
        self.assertEqual(tabs[1][1][0], "VIN Margin 12V")
        self.assertIn("EQ1", tabs[2][0])

    def test_not_tid10(self):
        caps = [{"seq": 1, "arb": {"channels": [{"test_id": 3, "case_label": "t1 1.65 ms Ramp up"}]}}]
        self.assertIsNone(R._tid10_tables(caps, {}, []))


class CaptureLog(unittest.TestCase):
    def _cap(self, tpl="SV10", vin="3.3"):
        from scope_wave_saver import capture as C
        cap = C.Capture.__new__(C.Capture)
        cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": {"vin": vin}, "ch": 1}]}}
        logs = []
        cap.log = logs.append
        return cap, logs

    def test_out_of_range(self):
        cap, logs = self._cap()
        cap._dc_design_log(3, {"VIN": 3.63, "CORE": 0.80, "NFCORE": 2.5, "RSTn": 1.8})
        self.assertEqual(len(logs), 2)                                   # 設計對照＋VIN 碰到 POK OV 門檻
        self.assertIn("PJ2 設計值對照（參考，不判）：設計範圍外 CORE 0.8 V（0.7683–0.7917） 偏高", logs[0])
        self.assertIn("範圍內 1 個", logs[0])

    def test_vin_limits_log(self):
        cap, logs = self._cap()
        cap._dc_design_log(5, {"VIN": 3.795, "CORE": 0.78})
        self.assertTrue(any("碰到保護門檻" in x and "VCLAMP" in x and "臨界" in x for x in logs), logs)

    def test_all_in_and_eq1(self):
        cap, logs = self._cap(vin="12")
        cap._dc_design_log(1, {"CORE": 0.85, "DDRIO": 1.2})
        self.assertIn("EQ1 設計值對照（參考，不判）：都在設計範圍內", logs[0])

    def test_other_test_id_silent(self):
        cap, logs = self._cap(tpl="SV3")
        cap._dc_design_log(1, {"CORE": 0.5})
        self.assertFalse(logs)


if __name__ == "__main__":
    unittest.main()
