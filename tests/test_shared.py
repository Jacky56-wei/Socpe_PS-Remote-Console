# -*- coding: utf-8 -*-
"""五個工具共用、內容一模一樣的三個檔（2026-12-19 使用者：「一起把所有的lite 這面排列方式統一」「測試時間+預估完成時間」
「統一測試流水bar（含各phase test status）」「統一待測物 nvme ssd 資訊位置」）：
instrow.py（① 儀器連線 12 項）、flowbar.py（流程條＋測試時間＋測試中收合）、dutinfo.py（待測 SSD）。
PLP-MISC-IO-Lite、Power-Consumption-Test-tool、Wind-tunnel-test-UI-lite、SPOR_Test、Socpe_PS-Remote-Console 五個 repo 都放同一份；
改了要五個 repo 一起複製、一起改這裡的雜湊。"""
import hashlib
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scope_wave_saver import dutinfo, flowbar  # noqa: E402

SHA = {"instrow.py": "6b584e8be44359fc7ac9a7af298e773d5d622376755995dbdd0a4c9f40c2b307", "flowbar.py": "2a7f68afc4608ecb17dc2c78e9e8b41b6d9aa5d4fbbe318ebce8d92334d43729", "dutinfo.py": "bd5496823c1506e0aa9d072bc0442850ac68fd181bf46f09c401476d32e45228"}


class SharedFiles(unittest.TestCase):
    def test_same_as_other_tools(self):
        for n, h in SHA.items():
            with open(os.path.join(ROOT, "scope_wave_saver", n), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h, f"{n} 跟其他四個工具的不一樣：五個 repo 要一起改")

    def test_flow_states(self):
        S = ("連線", "等到溫", "跑 Workload", "判定")
        self.assertEqual(flowbar.states(S, "跑 Workload", True), ["done", "done", "now", "todo"])
        self.assertEqual(flowbar.states(S, "完成", False), ["done"] * 4)
        self.assertEqual(flowbar.states(S, None, False), ["todo"] * 4)
        self.assertEqual(flowbar.states(S, "等到溫", False, "fail"), ["done", "fail", "todo", "todo"])
        self.assertEqual(flowbar.states(S, "判定", False, "stop"), ["done", "done", "done", "stop"])

    def test_clock_text(self):
        t = flowbar.clock_text(754, 1630)
        self.assertTrue(t.startswith("測試時間 12:34　預估完成 "), t)
        self.assertIn("（剩 27:10）", t)
        self.assertEqual(flowbar.clock_text(754), "測試時間 12:34　預估完成 估算中…")
        self.assertEqual(flowbar.clock_text(3723, end=time.time()), f"測試時間 1:02:03　結束 {time.strftime('%H:%M')}")
        self.assertTrue(flowbar.clock_text(10, 20, head="LOOP 2／3　").startswith("LOOP 2／3　測試時間 00:10"))

    def test_dut_line(self):
        self.assertEqual(dutinfo.ident("KXG80ZNV960G", "SN123", "FW01", "960 GB", "16GT/s x4", "nvme0"),
                         "nvme0 · KXG80ZNV960G · SN SN123 · FW FW01 · 960 GB · 16GT/s x4")
        self.assertEqual(dutinfo.ident(model="X", sn="—", fw="N/A（Linux）"), "X")
        self.assertEqual(dutinfo.link_txt("Speed 16GT/s (ok), Width x4 (ok)"), "16GT/s x4")
        self.assertEqual(dutinfo.link_txt(""), "")


if __name__ == "__main__":
    unittest.main()
