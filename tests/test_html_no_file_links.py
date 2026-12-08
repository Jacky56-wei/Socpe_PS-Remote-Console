# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「HTML 不要點 csv … 那些檔案，因為只會提供 html 出去，點了會沒檔案」
→ 每個 case 段落不放 .csv／.trc 連結（圖都內嵌在 HTML）"""
import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import report as R  # noqa: E402


class NoFileLinks(unittest.TestCase):
    def test_cases_no_links(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "0001_101120")
            os.makedirs(f)
            for fn in ("0001_主_8208HD_C8_RSTn.csv", "0001_主_8208HD_C8_RSTn.trc", "0001_輔_6104B_C1_VIN.csv",
                       "0001_P量測.csv"):
                open(os.path.join(f, fn), "w").close()
            caps = [{"seq": 1, "time": "2026-12-08T10:11:20", "slave_triggered": True}]
            out = R._cases(d, caps, [], lambda r, n: "", [])
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0]["links"], [])


if __name__ == "__main__":
    unittest.main()
