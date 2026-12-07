# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「DC margin 帶入 EQ1／PJ2 比較」
- designref.dc_ref：VIN 標稱 < 6 V → PJ2（M.2 3.3 V）、否則 EQ1（U.2 12 V），設計值讀 Autotest_tool dut_power/*.json
- 報告 Test Result 表（Test ID 10）多一欄設計值、各 rail 在範圍內綠／超出紅、最後一列設計範圍判定
- 擷取 log：每個準位一行設計對照"""
import html as H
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


def _groups(core_hi):
    def it(seq, core):
        return {"seq": seq, "means": {"VIN": 3.135 if seq == 1 else 3.63, "CORE": core, "NFCORE": 2.5, "RSTn": 1.8}, "img": None, "how": "",
                "nv": "OK", "link": "Gen5 x4"}
    return [("95 %", "VIN = 3.135 V（95 %）", 3.135, [it(1, 0.777)]),
            ("110 %", "VIN = 3.63 V（110 %）", 3.63, [it(2, core_hi)])]


class VinLimits(unittest.TestCase):
    """12-07「OVP／UVLO spec in」"""
    def test_pj2_matches_bench(self):
        """12-07 實機 PJ2：85 % FAIL、90／92.5 % FAIL、95–110 % PASS、115／120 % 沒觸發 → 門檻對得起來"""
        lims = {x["name"].split("（")[0]: x for x in DR.vin_limits("PJ2")}
        rel = lims["MP5519 BUSPG release ↑"]
        clamp = lims["MP5519 VCLAMP"]
        self.assertEqual(DR.vin_judge(lims["MP5519 VBUS_DET"], 3.3 * 0.85), "edge")
        self.assertEqual(DR.vin_judge(rel, 3.3 * 0.85), "hit")
        self.assertEqual(DR.vin_judge(rel, 3.3 * 0.925), "edge")
        self.assertEqual(DR.vin_judge(rel, 3.3), "ok")
        self.assertEqual(DR.vin_judge(clamp, 3.3 * 1.10), "ok")
        self.assertEqual(DR.vin_judge(clamp, 3.3 * 1.15), "edge")
        self.assertEqual(DR.vin_judge(clamp, 3.3 * 1.20), "hit")
        self.assertIsNone(DR.vin_judge(clamp, None))

    def test_eq1(self):
        lims = {x["name"].split("（")[0]: x for x in DR.vin_limits("EQ1")}
        ovp = lims["SGM41664 Input OVP"]
        self.assertEqual((ovp["lo"], ovp["hi"]), (13.77, 14.45))
        self.assertEqual(DR.vin_judge(ovp, 12 * 1.20), "edge")      # 14.4 V：在 13.77–14.45 之間
        self.assertEqual(DR.vin_judge(ovp, 14.5), "hit")
        self.assertEqual(DR.vin_judge(ovp, 12 * 1.10), "ok")
        self.assertEqual(DR.vin_judge(lims["SGM41664 VBUS_DET"], 12 * 0.8), "ok")
        self.assertIn("limits", DR.dc_ref("12"))


class ReportTable(unittest.TestCase):
    def test_pj2_columns_and_verdict(self):
        out = R._result_html(_groups(0.80), H.escape, lambda p: p, "Test ID 10", "3.3", "", "Input Voltage Percentage",
                             design=DR.dc_ref("3.3"))
        self.assertIn("<th>設計值（PJ2）</th>", out)
        self.assertIn(f"<td style='{R.PF_STYLE[True]}'>0.777</td>", out)
        self.assertIn(f"<td style='{R.PF_STYLE[False]}'>0.800</td>", out)
        self.assertIn("<td>PJ2 設計範圍</td><td>—</td>", out)
        self.assertIn("<b>Fail</b><br>CORE 偏高", out)
        self.assertIn("<b>Pass</b>", out)
        self.assertIn("RSTn (V)</td><td>1.8</td>", out)           # 沒有範圍：只列 typ
        self.assertIn("設計值非正式規格", out)
        self.assertIn("<td>MP5519 VCLAMP（Input OVP，MODE LOW）</td><td>3.7–3.95<br>typ 3.7</td>", out)
        self.assertIn(f"<td style='{R.WARN_STYLE}'>臨界</td>", out)          # 95 %：BUSPG release 臨界
        self.assertIn("OVP、UVLO", out)

    def test_eq1(self):
        g = [("100 %", "VIN = 12 V", 12.0, [{"seq": 1, "means": {"CORE": 0.85}, "img": None, "how": "", "nv": "", "link": ""}])]
        out = R._result_html(g, H.escape, lambda p: p, "Test ID 10", "12", "", design=DR.dc_ref("12"))
        self.assertIn("<th>設計值（EQ1）</th>", out)
        self.assertIn("0.8443–0.8703", out)
        self.assertIn("<td>EQ1 設計範圍</td>", out)

    def test_no_design_unchanged(self):
        out = R._result_html(_groups(0.80), H.escape, lambda p: p, "Test ID 3", "3.3", "")
        self.assertNotIn("設計值", out)
        self.assertIn("<td>CORE (V)</td><td>0.78</td><td>0.80</td>", out)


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
        self.assertIn("PJ2 設計對照：⚠ 超出 CORE 0.8 V（0.7683–0.7917） 偏高", logs[0])
        self.assertIn("範圍內 1 個", logs[0])

    def test_vin_limits_log(self):
        cap, logs = self._cap()
        cap._dc_design_log(5, {"VIN": 3.795, "CORE": 0.78})
        self.assertTrue(any("碰到保護門檻" in x and "VCLAMP" in x and "臨界" in x for x in logs), logs)

    def test_all_in_and_eq1(self):
        cap, logs = self._cap(vin="12")
        cap._dc_design_log(1, {"CORE": 0.85, "DDRIO": 1.2})
        self.assertIn("EQ1 設計對照：全部在設計範圍內", logs[0])

    def test_other_test_id_silent(self):
        cap, logs = self._cap(tpl="SV3")
        cap._dc_design_log(1, {"CORE": 0.5})
        self.assertFalse(logs)


if __name__ == "__main__":
    unittest.main()
