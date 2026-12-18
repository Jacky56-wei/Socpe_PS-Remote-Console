# -*- coding: utf-8 -*-
"""0.108（2026-12-10 擁有者：「評估測報 html 重點結論排版調整，pm/rd/dqa 等都會看，要一目了然」→「這種方式呈現」「全改」；
「HTML 檔名：案子 容量 版本-test id sv item_日期」）：
- case_summary：一句結論、DUT FAIL／環境異常分開計數、需關注、N 輪符號、關鍵實測（N 輪範圍）、DUT 一行、判定依據
- report_name：TestID3_Voltage ramp_PJ2_960G_A1_20261210.html（0.112 同資料夾規則）；find_report 找新檔名（沒有才舊的 報告.html）"""
from __future__ import annotations

import datetime
import os
import sys
import tempfile
import time
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import report as RP  # noqa: E402

T_HEAD = ["序號", "Case", "條件", "觸發", "PC recognition", "Notes"]
S_HEAD = ["序號", "NVMe 判定", "NVMe 說明", "NVMe 速度", "NVMe 寬度", "輔觸發", "觸發方式"]


def _col(r, name):
    i = {h: k for k, h in enumerate(S_HEAD)}.get(name)
    return r[i] if i is not None and i < len(r) else ""


def _caps():
    def js(seq, wid_s, off_ms):
        return {"seq": seq, "pmeas": [{"訊號": "VIN", "參數": "WID", "示波器值": wid_s}], "off_hold_ms": off_ms,
                "nvme": {"drives": [{"fw": "H92RDP20", "serial": "002G461Y002E", "link": "Gen5 x4"}]}}
    return [js(1, 0.95, 251.1), js(2, 0.95, 255.3), js(3, 0.98, 250.0), js(4, 0.98, 253.0), js(5, 0.73, 249.0)]


def _rows():
    t = [["1", "01", "t 950 ms", "OK", "PASS", ""],
         ["2", "01", "t 950 ms", "OK", "PASS", ""],
         ["3", "02", "t 980 ms", "OK", "PASS", ""],
         ["4", "02", "t 980 ms", "OK", "FAIL", "測試主機 PWR_SW 開機後 180 s 內沒連回來 → 需人工處理"],
         ["5", "03", "t 730 ms", "OK", "FAIL", ""]]
    s = [["1", "OK", "", "5", "4", "Y", "觸發"],
         ["2", "OK", "", "5", "4", "Y", "觸發"],
         ["3", "OK", "", "5", "4", "Y", "觸發"],
         ["4", "掉盤", "開主機 180 s 內沒認到碟（測試主機沒連回）", "", "", "Y", "觸發"],
         ["5", "掉盤", "", "", "", "N", "強制"]]
    return t, s


INFO = {"test_id": 11, "start": "2026-12-10 11:00:05",
        "dut_manual": {"model": "PJ2", "cap": "960G", "pcba_rev": "A1", "operator": "Jacky"},
        "arb": {"name": "Test ID 11 · Instant ON/OFF"}}


class CaseSummaryGlanceTest(unittest.TestCase):
    def setUp(self):
        t, s = _rows()
        self.sc = RP.case_summary(T_HEAD, t, s, _col, _caps(), INFO)

    def test_rows_loops_and_colors(self):
        sc = self.sc
        self.assertEqual(sc["head"][:3], ["Case", "條件", "結果"])
        self.assertEqual(sc["head"][3], "2 輪認碟")
        self.assertEqual([r[0] for r in sc["rows"]], ["01", "02", "03"])
        self.assertEqual([r[2] for r in sc["rows"]], ["PASS", "環境異常", "FAIL"])
        self.assertEqual([r[3] for r in sc["rows"]], ["✓✓", "✓!", "✗"])
        self.assertEqual(sc["row_cls"], ["", "env", "fail"])
        self.assertEqual(sc["loops_col"], 3)

    def test_link_column(self):
        # 12-10 使用者：「沒說明到 GEN5/4LANE result」→ PCIe link 欄（每輪一樣寫一次、不一樣照輪次）
        sc = self.sc
        self.assertEqual(sc["head"][4], "PCIe link")
        self.assertEqual(sc["rows"][0][4], "Gen5 x4")
        self.assertEqual(sc["rows"][1][4], "Gen5 x4／—")                 # 第 2 輪主機沒連回（環境異常）→ —
        self.assertEqual(sc["rows"][2][4], "掉碟")
        self.assertIn("PCIe link 基準：Gen5 x4", sc["legend"])
        self.assertIn("PCIe Gen5 x4", sc["dutline"])

    def test_key_measure_range(self):
        k1 = self.sc["rows"][0][5]
        self.assertIn("VIN ON 950.00 ms", k1)
        self.assertIn("OFF→RSTn↓ 251.1–255.3 ms", k1)

    def test_conclusion_counts_attention(self):
        sc = self.sc
        self.assertEqual(sc["conclusion"]["cls"], "fail")
        txt = "".join(t for _b, t in sc["conclusion"]["parts"])
        self.assertIn("3 PASS", txt)
        self.assertIn("DUT FAIL 1", txt)
        self.assertIn("環境異常 1", txt)
        self.assertIn("不計入 DUT", txt)
        cnt = {lab: n for lab, n, _c in sc["counts"]}
        self.assertEqual((cnt["PASS"], cnt["DUT FAIL"], cnt["環境異常"], cnt["強制擷取"]), (3, 1, 1, 1))
        heads = [h for _k, h, _t in sc["attention"]]
        self.assertIn("✗ Case 03 第 1 輪", heads)
        self.assertIn("! Case 02 第 2 輪", heads)
        self.assertTrue(any("輔示波器沒觸發" in t for _k, _h, t in sc["attention"]))

    def test_attention_merges_rounds(self):
        # 12-10：3 輪同樣掉碟不要列 3 行 → 「✗ Case 01 第 1、2 輪」
        t, s = _rows()
        t2 = [list(r) for r in t[:2]]
        s2 = [list(r) for r in s[:2]]
        for r in t2:
            r[4] = "FAIL"
        for r in s2:
            r[1] = "掉盤"
        sc = RP.case_summary(T_HEAD, t2, s2, _col, _caps(), INFO)
        heads = [h for _k, h, _t in sc["attention"]]
        self.assertEqual(heads, ["✗ Case 01 第 1、2 輪"])

    def test_link_downgrade_text(self):
        t, s = _rows()
        s3 = [list(r) for r in s[:1]]
        s3[0][1], s3[0][3], s3[0][4] = "降速", "4", "4"
        t3 = [list(r) for r in t[:1]]
        t3[0][4] = "FAIL"
        sc = RP.case_summary(T_HEAD, t3, s3, _col, _caps(), INFO)
        self.assertEqual(sc["rows"][0][4], "Gen4 x4（降速）")

    def test_dutline_and_criteria(self):
        sc = self.sc
        for x in ("PJ2 960G A1", "FW H92RDP20", "SN 002G461Y002E", "PCIe Gen5 x4", "2 輪", "測試人員 Jacky", "ScopeWaveSaver"):
            self.assertIn(x, sc["dutline"])
        self.assertIn("P7 Width", sc["criteria"])
        self.assertIn("環境異常", sc["legend"])

    def test_all_pass_green(self):
        t, s = _rows()
        sc = RP.case_summary(T_HEAD, t[:3], s[:3], _col, _caps(), INFO)
        self.assertEqual(sc["conclusion"]["cls"], "pass")
        self.assertEqual(sc["attention"], [])

    def test_no_rows(self):
        self.assertIsNone(RP.case_summary(T_HEAD, [], [], _col))


class ReportNameTest(unittest.TestCase):
    """0.112（12-10「HTML 也是如此 rule」）：HTML 檔名 = 整輪資料夾同一條規則 TestID_SV Item_案子_容量_版本_日期"""
    def test_full(self):
        info = {"dut_manual": {"model": "PJ2", "cap": "960G", "pcba_rev": "A1"}, "arb": {"name": "Test ID 3 · Voltage ramp"},
                "start": "2026-12-10 09:00:00"}
        self.assertEqual(RP.report_name(info), "TestID3_Voltage ramp_PJ2_960G_A1_20261210.html")

    def test_chamber_and_slash(self):
        info = dict(INFO, temp_c=25)
        self.assertEqual(RP.report_name(info), "TestID11_Instant ON-OFF_PJ2_960G_A1_25C_20261210.html")

    def test_empty_dut_and_no_start(self):
        n = RP.report_name({"arb": {"name": "Test ID 10 · VIN margin"}}, today=datetime.date(2026, 12, 11))
        self.assertEqual(n, "TestID10_VIN margin_20261211.html")
        self.assertEqual(RP.report_name({}, today=datetime.date(2026, 12, 11)), "擷取_20261211.html")

    def test_find_report_prefers_new_name(self):
        d = tempfile.mkdtemp()
        self.assertIsNone(RP.find_report(d))
        old = os.path.join(d, RP.REPORT_NAME)
        open(old, "w").close()
        self.assertEqual(RP.find_report(d), old)
        time.sleep(0.01)
        new = os.path.join(d, "TestID3_Voltage ramp_PJ2_960G_A1_20261210.html")
        open(new, "w").close()
        os.utime(old, None)                                       # 舊檔比較新也要選新檔名
        self.assertEqual(RP.find_report(d), new)


if __name__ == "__main__":
    unittest.main()


class WarnStateTest(unittest.TestCase):
    """12-10 使用者：「是否多一個 nvme 狀態值比如說 AEN (WARN)」→ 認到碟但 AER／SMART 不乾淨 = WARN（⚠，只記錄不判 FAIL）"""
    S_HEAD_H = S_HEAD + ["AER corr", "AER nonfatal", "AER fatal", "SMART ME", "SMART EL"]

    def _col(self, r, name):
        i = {h: k for k, h in enumerate(self.S_HEAD_H)}.get(name)
        return r[i] if i is not None and i < len(r) else ""

    def test_aer_and_smart_increase(self):
        t, s = _rows()
        s = [r + ["0", "0", "0", "0", "2"] for r in s]
        s[1][7] = "3"                                          # 第 2 次 AER corr 3
        s[2][11] = "3"                                         # 第 3 次 Error log 2 → 3
        sc = RP.case_summary(T_HEAD, t[:3], s[:3], self._col, _caps(), INFO, pre={"smart": {"media_err": 0, "err_log": 2}})
        self.assertEqual([r[2] for r in sc["rows"]], ["WARN", "WARN"])
        self.assertEqual([r[3] for r in sc["rows"]], ["✓⚠", "⚠"])
        self.assertEqual(sc["row_cls"], ["env", "env"])
        cnt = {lab: k for lab, k, _c in sc["counts"]}
        self.assertEqual((cnt["PASS"], cnt["WARN（AER／SMART／超出 designspec）"]), (1, 2))
        txt = "".join(t_ for _b, t_ in sc["conclusion"]["parts"])
        self.assertIn("WARN 2", txt)
        self.assertEqual(sc["conclusion"]["cls"], "warn")
        heads = {h: t_ for _k, h, t_ in sc["attention"]}
        self.assertIn("AER corr 3", heads["⚠ Case 01 第 2 輪"])
        self.assertIn("認到碟 Gen5 x4", heads["⚠ Case 01 第 2 輪"])
        self.assertIn("Error log +1（3）", heads["⚠ Case 02 第 1 輪"])
        self.assertIn("WARN＝", sc["criteria"])

    def test_clean_health_stays_pass(self):
        t, s = _rows()
        s = [r + ["0", "0", "0", "0", "2"] for r in s]
        sc = RP.case_summary(T_HEAD, t[:3], s[:3], self._col, _caps(), INFO, pre={"smart": {"media_err": 0, "err_log": 2}})
        self.assertEqual([r[2] for r in sc["rows"]], ["PASS", "PASS"])
        self.assertEqual({lab: k for lab, k, _c in sc["counts"]}["WARN（AER／SMART／超出 designspec）"], 0)
