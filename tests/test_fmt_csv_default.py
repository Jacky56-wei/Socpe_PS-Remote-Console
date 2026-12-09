# -*- coding: utf-8 -*-
"""0.097（12-09 使用者：「整個測試資料檔案太大，需調整」→ 選「預設不存 CSV」）：
每通道 CSV 預設不存（設定鍵 fmt_csv_v2 預設不勾）；勾了照存；報告照樣從 .trc 讀波形"""
from __future__ import annotations

import os
import re
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"


class CsvDefaultTest(unittest.TestCase):
    def test_capture_default_off(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "scope_wave_saver", "capture.py"), encoding="utf-8").read()
        self.assertIn('fmt.get("csv", False)', src)
        self.assertIn('fmt.get("trc", True)', src)

    def test_gui_key_and_default(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "scope_wave_saver", "gui.py"), encoding="utf-8").read()
        self.assertIn('("csv_v2", "CSV", False)', src)
        self.assertIn('"fmt_csv_v2"', src)
        self.assertIsNone(re.search(r'"fmt_csv"[,\]]', src))          # 舊鍵不再存（舊的「有勾」不沿用）


if __name__ == "__main__":
    unittest.main()
