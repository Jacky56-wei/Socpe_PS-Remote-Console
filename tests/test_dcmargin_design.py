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
                if rail == "VSTR":                                   # 0.171：JSON 沒有 VSTR，併的是 PLP 儲能設計值
                    lo, ty, hi = DR.vstr_design(k)
                    self.assertEqual(tuple(v), (ty, lo, hi), k)
                    continue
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
    """12-07「全部對齊 All in Test」：Test ID 10 直接用 All in Test u2core.iotable 出表（結果摘要／VIN 對保護門檻／IO 明細）"""
    def _caps(self, vin="3.3", core_hi=0.80):
        caps = []
        for seq, (pct, v, core, nv) in enumerate(((95, 3.135, 0.777, "OK"), (110, 3.63, core_hi, "FAIL")), 1):
            caps.append({"seq": seq, "means": {"VIN": v, "VBUS": v - 0.01, "CORE": core, "IBUS": 0.12},
                         "nvme": {"result": nv, "link": "Gen5 x4" if nv == "OK" else ""},
                         "arb": {"channels": [{"test_id": 10, "case": seq, "vin": vin,
                                               "case_label": f"{pct:g} % = {v:g} V"}]}})
        return caps

    def test_tables(self):
        from u2core import iotable as IOT
        from u2core import powerprofile as PP
        old = PP.get()
        tabs = R._tid10_tables(self._caps(), {}, [])
        self.assertEqual(PP.get(), old)                                   # 設計表還原
        titles = [t[0] for t in tabs]
        self.assertIn("結果摘要", titles[0])
        self.assertEqual(tabs[0][1], list(IOT.SUMMARY_HEAD))
        self.assertEqual([r[2] for r in tabs[0][2]], ["PASS", "FAIL"])     # 原判定照抄
        det = next(t for t in tabs if t[0] == IOT.title(10))
        self.assertTrue(det[3]["collapsed"])
        if hasattr(IOT, "vin_limit_tables"):                               # Autotest_tool 0.304
            lim = next(t for t in tabs if "VIN 對保護門檻" in t[0])
            self.assertEqual(lim[2][0][2], "3.135")
            self.assertIn("MP5519 BUSPG release", lim[2][0][3])            # 95 %：臨界
            self.assertIn("RT5147 AVIN POK OV", lim[2][1][3])
            self.assertTrue(any("VIN 保護門檻定義（M.2 PJ2" in t for t in titles))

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
        self.assertIn("PJ2 設計值對照（超出 → 報告這個 case 認到碟也標 WARN，不判 FAIL）：⚠ 設計範圍外 CORE 0.8 V（0.7683–0.7917） 偏高", logs[0])
        self.assertIn("範圍內 1 個", logs[0])

    def test_vin_limits_log(self):
        cap, logs = self._cap()
        cap._dc_design_log(5, {"VIN": 3.795, "CORE": 0.78})
        self.assertTrue(any("碰到保護門檻" in x and "VCLAMP" in x and "臨界" in x for x in logs), logs)

    def test_all_in_and_eq1(self):
        cap, logs = self._cap(vin="12")
        cap._dc_design_log(1, {"CORE": 0.85, "DDRIO": 1.2})
        self.assertIn("EQ1 設計值對照（超出 → 報告這個 case 認到碟也標 WARN，不判 FAIL）：都在設計範圍內", logs[0])

    def test_other_test_id_silent(self):
        cap, logs = self._cap(tpl="SV3")
        cap._dc_design_log(1, {"CORE": 0.5})
        self.assertFalse(logs)


if __name__ == "__main__":
    unittest.main()
