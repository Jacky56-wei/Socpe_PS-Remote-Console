# -*- coding: utf-8 -*-
"""0.184（12-19 使用者：「一起把所有的lite 這面排列方式統一」→「全部列一樣的儀器」）：
① 儀器連線五個工具（PLP-MISC-IO-Lite、Power-Consumption-Test-tool、Wind-tunnel-test-UI-lite、SPOR_Test、本工具）同一份 12 項、同順序。
改這份要五個 repo 的 instrow.py 一起改。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scope_wave_saver import instrow  # noqa: E402


class InstRowTest(unittest.TestCase):
    def test_same_list(self):
        self.assertEqual([n for _k, n in instrow.INST], ["8208HD", "第二台示波器", "測試主機", "GL840", "N6705", "SU-221", "USB 繼電器",
                                                         "LW-9642", "T3AFG", "LCR", "Binho", "DUT UART"])
        self.assertEqual(len({k for k, _n in instrow.INST}), 12)
        self.assertEqual(instrow.OFF, "不用")

    def test_tip(self):
        self.assertEqual(instrow.off_tip("lcr", "ScopeWaveSaver "), "LCR 表：ScopeWaveSaver 用不到這一項")
        self.assertEqual(instrow.off_tip("cham", ""), "ESPEC SU-221 溫箱")


if __name__ == "__main__":
    unittest.main()
