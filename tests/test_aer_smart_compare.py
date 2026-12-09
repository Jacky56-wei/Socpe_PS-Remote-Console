# -*- coding: utf-8 -*-
"""0.094（12-09 使用者：「PCIe 還要多 case 前後 AER／warn 值比較」）：
每次認到碟讀 PCIe AER（sysfs aer_dev_*）＋ SMART（CW／ME／EL／警告／臨界溫度時間），跟前一次比，
log、summary.csv、HTML 報告表都看得到（只記錄、不判）"""
from __future__ import annotations

import json
import os
import sys
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import nvmecheck as NV  # noqa: E402
from scope_wave_saver import nvmehost as NH  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402

SMART_JSON = json.dumps({"critical_warning": 0, "media_errors": 2, "num_err_log_entries": 15,
                         "warning_temp_time": 3, "critical_comp_time": 0})
AER_OUT = "==correctable==\nRxErr 0\nBadTLP 1\nTOTAL_ERR_COR 4\n==nonfatal==\nTOTAL_ERR_NONFATAL 0\n==fatal==\nTOTAL_ERR_FATAL 0\n"


class FakeHost:
    def run(self, cmd, timeout=30):
        if "smart-log" in cmd:
            return 0, SMART_JSON, ""
        if "aer_dev_" in cmd:
            return 0, AER_OUT, ""
        return 0, "", ""


class ParseTest(unittest.TestCase):
    def test_smart_health_json_and_text(self):
        self.assertEqual(NH.parse_smart_health(SMART_JSON),
                         {"crit_warn": 0, "media_err": 2, "err_log": 15, "warn_temp": 3, "crit_temp": 0})
        t = "critical_warning : 0x4\nmedia_errors : 1,024\nnum_err_log_entries : 7\n"
        h = NH.parse_smart_health(t)
        self.assertEqual((h["crit_warn"], h["media_err"], h["err_log"], h["warn_temp"]), (4, 1024, 7, None))
        self.assertIsNone(NH.parse_smart_health("nothing"))

    def test_attach(self):
        d = [{"dev": "/dev/nvme0n1", "bdf": "0000:01:00.0"}]
        NH.attach_smart(FakeHost(), d)
        NH.attach_aer(FakeHost(), d)
        self.assertEqual(d[0]["smart_cw"], 0)
        self.assertEqual(d[0]["smart_h"]["err_log"], 15)
        self.assertEqual(d[0]["aer"], {"corr": 4, "nonfatal": 0, "fatal": 0})
        sim = [{"dev": "/dev/nvme0n1"}]
        NH.attach_aer(NH.SimHost("ok"), sim)
        self.assertEqual(sim[0]["aer"]["fatal"], 0)


class CompareTest(unittest.TestCase):
    def test_prev_delta_and_csv(self):
        ar = NV.AutoRescan({"on": True, "sim": True}, run_dir_fn=lambda: None, log=lambda *_: None)
        h1 = {"aer": {"corr": 1, "nonfatal": 0, "fatal": 0}, "smart": {"crit_warn": 0, "media_err": 2, "err_log": 10,
                                                                       "warn_temp": 3, "crit_temp": 0}}
        h2 = {"aer": {"corr": 3, "nonfatal": 0, "fatal": 0}, "smart": {"crit_warn": 0, "media_err": 2, "err_log": 12,
                                                                       "warn_temp": 5, "crit_temp": 0}}
        r1 = ar.compare_health({"result": NV.OK, "health": h1})
        self.assertNotIn("(+", r1["health_txt"])
        r2 = ar.compare_health({"result": NV.OK, "health": h2})
        self.assertIn("corr=3", r2["health_txt"])
        self.assertNotIn("corr=3(+", r2["health_txt"])                        # 0.098：AER 不算 Δ
        self.assertIn("EL=12(+2)", r2["health_txt"])
        self.assertIn("警告溫度時間=5(+2)", r2["health_txt"])
        self.assertTrue(r2["health_txt"].startswith("⚠"))
        self.assertEqual(r2["health_prev"], h1)
        c = NV.csv_cols(r2)
        self.assertEqual((c["AER corr"], c["SMART EL"], c["SMART 警告溫度時間"]), (3, 12, 5))
        self.assertEqual(set(NV.HEALTH_COLS) <= set(c), True)
        self.assertEqual(NV.csv_cols(None)["AER corr"], "")
        self.assertIsNone(ar.compare_health({"result": NV.DROP}).get("health_txt"))   # 沒認到碟 → 不比

    def test_judge_carries_health(self):
        d = [{"dev": "/dev/nvme0n1", "sn": "S", "model": "M", "link": "32.0 GT/s x4", "smart_cw": 0,
              "smart_h": {"crit_warn": 0}, "aer": {"corr": 0, "nonfatal": 0, "fatal": 0}}]
        res = NV.judge(d)
        self.assertEqual(res["health"]["aer"]["corr"], 0)


class ReportTableTest(unittest.TestCase):
    def test_table_rows_and_delta(self):
        head = ["序號", "NVMe 判定", "NVMe 觸發"] + list(NV.HEALTH_COLS)
        rows = [["1", "OK", "主機關著上電後開機", "1", "0", "0", "0", "2", "10", "3", "0"],
                ["2", "", "", "", "", "", "", "", "", "", ""],                       # 下電：沒認碟
                ["3", "OK", "主機關著上電後開機", "4", "0", "0", "0", "2", "13", "3", "0"]]
        th, tr = ["序號", "條件"], [["1", "t1 1.65 ms Ramp up"], ["3", "t1 3.3 ms Ramp up"]]
        pre = {"aer": {"corr": 0, "nonfatal": 0, "fatal": 0}, "smart": {"crit_warn": 0, "media_err": 2, "err_log": 10}}
        title, hd, out, _o = R.health_table(head, rows, th, tr, pre)
        self.assertIn("前後比較", title)
        self.assertEqual([r[0] for r in out], ["開始前", "1", "3"])
        self.assertEqual(out[1][1], "t1 1.65 ms Ramp up")
        self.assertEqual(out[1][3], "1 ⚠")                                          # 0.098：AER 只寫本次值
        self.assertEqual(out[2][3], "4 ⚠")
        self.assertEqual(out[2][4], "0")
        self.assertEqual(out[2][8], "13（+3）⚠")                                    # EL 10 → 13
        self.assertEqual(out[2][7], "2")                                            # ME 沒變
        self.assertEqual(out[2][6], "0x0")
        self.assertIsNone(R.health_table(["序號"], rows))

    def test_aer_reset_each_boot(self):
        """0.098：前一個 case corr 3、這次重新上電後 1 → 以前寫「1」沒 ⚠（漏標），現在「1 ⚠」"""
        head = ["序號", "NVMe 判定", "NVMe 觸發"] + list(NV.HEALTH_COLS)
        rows = [["1", "OK", "", "3", "0", "0", "0", "0", "0", "0", "0"],
                ["2", "OK", "", "1", "0", "0", "0", "0", "0", "0", "0"],
                ["3", "OK", "", "0", "0", "0", "0", "0", "0", "0", "0"]]
        _t, _h, out, _o = R.health_table(head, rows)
        self.assertEqual([r[3] for r in out], ["3 ⚠", "1 ⚠", "0"])
        ar = NV.AutoRescan({"on": True, "sim": True}, run_dir_fn=lambda: None, log=lambda *_: None)
        sm = {"crit_warn": 0, "media_err": 0, "err_log": 0}
        ar.compare_health({"result": NV.OK, "health": {"aer": {"corr": 3, "nonfatal": 0, "fatal": 0}, "smart": sm}})
        r = ar.compare_health({"result": NV.OK, "health": {"aer": {"corr": 1, "nonfatal": 0, "fatal": 0}, "smart": sm}})
        self.assertTrue(r["health_txt"].startswith("⚠"))
        r = ar.compare_health({"result": NV.OK, "health": {"aer": {"corr": 0, "nonfatal": 0, "fatal": 0}, "smart": sm}})
        self.assertTrue(r["health_txt"].startswith("✔"))


if __name__ == "__main__":
    unittest.main()
