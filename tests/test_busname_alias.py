# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「示波器底下 ch name 沒改？」
實機截圖：主 8208HD 的 P 量測顯示 max(VIN)、max(IVIN)（C1／C2 還是 All in Test Test ID 1 留下的通道名稱），波形 Label 卻是對的。
原因：probe_alias 讀 CMR? 拿到前面步驟留下的舊錯誤碼 → 誤判「不支援 Alias」→ 只寫 Label。"""
import re
import unittest

from scope_wave_saver import busname as BN


class FakeScope:
    """有 Alias 的 MAUI：CMR? 第一次回舊錯誤碼（讀過就清 0）"""

    def __init__(self, stale_cmr=21, accept=True):
        self.alias = {1: "VIN", 2: "IVIN"}
        self.label = {}
        self.cmr = stale_cmr
        self.accept = accept
        self.sent = []

    def w(self, c):
        self.sent.append(c)
        m = re.match(r"VBS 'app\.Acquisition\.C(\d)\.Alias = \"(.*)\"'", c)
        if m and self.accept:
            self.alias[int(m.group(1))] = m.group(2)
        m = re.match(r"VBS 'app\.Acquisition\.C(\d)\.LabelsText = \"(.*)\"'", c)
        if m:
            self.label[int(m.group(1))] = m.group(2)

    def q(self, c):
        if c == "CMR?":
            v, self.cmr = self.cmr, 0
            return f"CMR {v}"
        m = re.match(r"VBS\? 'return=Len\(app\.Acquisition\.C(\d)\.Alias\)'", c)
        if m:
            return f"VBS {len(self.alias.get(int(m.group(1)), ''))}"
        m = re.match(r"VBS\? 'return=app\.Acquisition\.C(\d)\.Alias'", c)
        if m:
            return f"VBS {self.alias.get(int(m.group(1)), '')}"
        return ""


NAMES = [(1, "CORE"), (2, "DDRVPP"), (3, "GPIO")]


class AliasTest(unittest.TestCase):
    def test_stale_cmr_no_longer_blocks_alias(self):
        s = FakeScope(stale_cmr=21)
        r = BN.set_names(s.w, s.q, NAMES, mode="both", log=None)
        self.assertTrue(r["alias"])
        self.assertEqual(r["bad"], [])
        self.assertEqual((s.alias[1], s.alias[2], s.alias[3]), ("CORE", "DDRVPP", "GPIO"))
        self.assertEqual(s.label[1], "CORE")

    def test_readback_mismatch_reported(self):
        s = FakeScope(stale_cmr=0, accept=False)            # 示波器沒吃 Alias 寫入
        r = BN.set_names(s.w, s.q, NAMES, mode="both", log=None)
        self.assertTrue(r["bad"])
        self.assertIn("C1", r["bad"][0])
        self.assertIn("VIN", r["bad"][0])


if __name__ == "__main__":
    unittest.main()
