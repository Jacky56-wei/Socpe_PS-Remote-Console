# -*- coding: utf-8 -*-
"""12-09 使用者：「主資料夾名稱：Test ID sv item_日期」→ 12-10：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」「HTML 也是如此 rule」
→ capture.run_name：TestID10_Voltage margin_PJ2_960G_A1_20261209；溫度點 …_25C_日期；只擷取 → 擷取_日期；同名 → _2"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import unittest

from scope_wave_saver import capture as C

D = dt.date(2026, 12, 9)


def cfg(tpl=None, **kw):
    c = dict(kw)
    if tpl:
        c["arb"] = {"chans": [{"tpl": tpl, "ch": 1, "p": {}}]}
    return c


class RunNameTest(unittest.TestCase):
    def test_test_ids(self):
        self.assertEqual(C.run_name(cfg("SV10"), D), "TestID10_Voltage margin_20261209")
        self.assertEqual(C.run_name(cfg("SV3"), D), "TestID3_Voltage ramp_20261209")
        self.assertEqual(C.run_name(cfg("SV11"), D), "TestID11_Instant ON-OFF_20261209")   # / 不能當檔名
        self.assertEqual(C.run_name(cfg("SV12"), D), "TestID12_Brownout_20261209")

    def test_temp(self):
        self.assertEqual(C.run_name(cfg("SV10", temp_c=25.0), D), "TestID10_Voltage margin_25C_20261209")
        self.assertEqual(C.run_name(cfg("SV10", temp_c=0), D), "TestID10_Voltage margin_0C_20261209")

    def test_dut_fields(self):
        """12-10 使用者：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」"""
        dut = {"model": "PJ2", "cap": "960G", "pcba_rev": "A1", "operator": "Jacky"}
        self.assertEqual(C.run_name(cfg("SV10", dut=dut), D), "TestID10_Voltage margin_PJ2_960G_A1_20261209")
        self.assertEqual(C.run_name(cfg("SV10", dut=dut, temp_c=25.0), D), "TestID10_Voltage margin_PJ2_960G_A1_25C_20261209")
        self.assertEqual(C.run_name(cfg("SV3", dut={"model": "PJ2", "cap": "", "pcba_rev": "A1"}), D),
                         "TestID3_Voltage ramp_PJ2_A1_20261209")                    # 空的省略
        self.assertEqual(C.run_name(cfg("SV11", dut={"model": "PJ2/EVT"}), D), "TestID11_Instant ON-OFF_PJ2-EVT_20261209")

    def test_html_same_rule(self):
        """「HTML 也是如此 rule」→ 報告檔名 = 資料夾名 ＋ .html（同一個 naming.build）"""
        from scope_wave_saver import arbtpl as T
        from scope_wave_saver import report as RP
        dut = {"model": "PJ2", "cap": "960G", "pcba_rev": "A1"}
        for tpl, temp in (("SV10", None), ("SV3", None), ("SV11", None), ("SV10", 50.0)):
            info = {"arb": {"name": T.TPL_NAME[tpl]}, "dut_manual": dut, "start": "2026-12-09 08:00:00", "temp_c": temp}
            self.assertEqual(RP.report_name(info), C.run_name(cfg(tpl, dut=dut, temp_c=temp), D) + ".html")

    def test_no_arb_and_custom(self):
        self.assertEqual(C.run_name(cfg(None, prefix="960GB"), D), "擷取_20261209")       # 前綴不再用在主資料夾
        self.assertEqual(C.run_name(cfg("NONE"), D), "擷取_20261209")
        self.assertTrue(C.run_name(cfg("CUSTOM"), D).startswith("自訂 ARB"))
        for bad in '<>:"/\\|?*':
            self.assertNotIn(bad, C.run_name(cfg("RAMP"), D))

    def test_unique(self):
        base = tempfile.mkdtemp()
        n = "TestID10_Voltage margin_20261209"
        p1 = C.unique_dir(base, n)
        self.assertEqual(os.path.basename(p1), n)
        os.makedirs(p1)
        p2 = C.unique_dir(base, n)
        self.assertEqual(os.path.basename(p2), n + "_2")
        os.makedirs(p2)
        self.assertEqual(os.path.basename(C.unique_dir(base, n)), n + "_3")


class HtmlFollowsFolderTest(unittest.TestCase):
    """0.124（12-11 使用者：「為何資料夾／html 檔名沒照 rule」）：同天再跑 → 資料夾 …_20261211_2，
    HTML 也要 …_20261211_2.html（以前少了 _2，兩輪報告同名）"""

    def setUp(self):
        from scope_wave_saver import tooldir as TD
        TD.setup()                            # 單獨跑這個檔也 import 得到 u2core（報告用 All in Test 的 write_summary）

    def _mk(self, name, stale=False):
        import csv
        import json
        base = tempfile.mkdtemp()
        d = os.path.join(base, name)
        os.makedirs(d)
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-11 11:31:31", "arb": {"name": "Test ID 10 · Voltage margin"},
                       "dut_manual": {"model": "PJ2", "cap": "960GB", "pcba_rev": "A1"}}, f, ensure_ascii=False)
        with open(os.path.join(d, "summary.csv"), "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(["序號", "觸發方式", "NVMe 判定"])
        if stale:
            with open(os.path.join(d, "TestID10_Voltage margin_PJ2_960GB_A1_20261211.html"), "w", encoding="utf-8") as f:
                f.write("old")
        return d

    def test_second_run_html_has_suffix(self):
        from scope_wave_saver import report as RP
        d = self._mk("TestID10_Voltage margin_PJ2_960GB_A1_20261211_2")
        out = RP.build(d)
        self.assertEqual(os.path.basename(out), "TestID10_Voltage margin_PJ2_960GB_A1_20261211_2.html")
        self.assertEqual(RP.find_report(d), out)

    def test_first_run_unchanged(self):
        from scope_wave_saver import report as RP
        d = self._mk("TestID10_Voltage margin_PJ2_960GB_A1_20261211")
        self.assertEqual(os.path.basename(RP.build(d)), "TestID10_Voltage margin_PJ2_960GB_A1_20261211.html")

    def test_stale_old_name_replaced(self):
        """0.124 前在 _2 資料夾產生的舊名報告 → 重產時改成新檔名，不會留兩份"""
        from scope_wave_saver import report as RP
        d = self._mk("TestID10_Voltage margin_PJ2_960GB_A1_20261211_3", stale=True)
        out = RP.build(d)
        htmls = sorted(f for f in os.listdir(d) if f.endswith(".html"))
        self.assertEqual(htmls, ["TestID10_Voltage margin_PJ2_960GB_A1_20261211_3.html"])
        self.assertNotEqual(open(out, encoding="utf-8").read(), "old")

    def test_folder_not_rule_keeps_report_name(self):
        from scope_wave_saver import report as RP
        d = self._mk("自己改的名字")
        self.assertEqual(os.path.basename(RP.build(d)), "TestID10_Voltage margin_PJ2_960GB_A1_20261211.html")


if __name__ == "__main__":
    unittest.main()
