# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「6104 波形怪」——Test ID 3 中途停止、程式被關，輔 6104B 停在 Ramp 的 1 s/div、Delay −1 s，
重開後 Test ID 10 當成使用者設定。→ 改輔時基前記下使用者設定，還原後刪掉；開始擷取時還在 → 先改回去"""
import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import capture as C  # noqa: E402


class _L:
    def __init__(self, td, dl, model="6104B"):
        self.td, self.dl, self.model, self.sent = td, dl, model, []

    def w(self, c):
        self.sent.append(c)
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])

    def q(self, c):
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")


class Pending(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(), "tb.json")
        os.environ["SCOPE_TB_PENDING"] = self.p

    def tearDown(self):
        os.environ.pop("SCOPE_TB_PENDING", None)

    def _cap(self, ss):
        cap = C.Capture.__new__(C.Capture)
        cap.links = {"slave": ss, "master": _L(0.01, 0.0, "8208HD")}
        cap.logs = []
        cap.log = cap.logs.append
        return cap

    def test_save_keeps_first(self):
        C._tb_pending_save("6104B", 0.05, 0.2)
        C._tb_pending_save("6104B", 1.0, -1.0)              # 第二次（已經是 Ramp 的）不蓋掉
        self.assertEqual(C._tb_pending_load(), {"model": "6104B", "tdiv": 0.05, "delay": 0.2})

    def test_restore_on_start_after_crash(self):
        C._tb_pending_save("6104B", 0.05, 0.2)                 # 上次 Ramp 改了、沒還原就被關
        ss = _L(1.0, -1.0)
        cap = self._cap(ss)
        cap._restore_pending_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.2))
        self.assertFalse(os.path.exists(self.p))
        self.assertTrue(any("沒還原" in x for x in cap.logs))

    def test_normal_restore_clears(self):
        C._tb_pending_save("6104B", 0.05, 0.2)
        ss = _L(1.0, -1.0)
        cap = self._cap(ss)
        cap._slave_tb0, cap._slave_tb_cur = (0.05, 0.2), (1.0, -1.0)
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.2))
        self.assertFalse(os.path.exists(self.p))

    def test_nothing_pending(self):
        ss = _L(0.05, 0.2)
        self._cap(ss)._restore_pending_timebase()
        self.assertEqual(ss.sent, [])

    def test_other_model_ignored(self):
        C._tb_pending_save("HDO9404", 0.05, 0.2)
        ss = _L(1.0, -1.0)
        self._cap(ss)._restore_pending_timebase()
        self.assertEqual(ss.sent, [])


class StdTimebase(unittest.TestCase):
    """12-08 使用者：「我有調到 6104 水平，跑 margin 要調回來正確」"""
    def _cap(self, ss, tpl):
        cap = C.Capture.__new__(C.Capture)
        cap.links = {"slave": ss, "master": _L(0.01, 0.0, "8208HD")}
        cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": {}, "ch": 1}]}}
        cap._arb_on = lambda: True
        cap.logs = []
        cap.log = cap.logs.append
        return cap

    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(), "tb.json")
        os.environ["SCOPE_TB_PENDING"] = self.p

    def tearDown(self):
        os.environ.pop("SCOPE_TB_PENDING", None)

    def test_margin_resets(self):
        # 12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms」→ Delay 0.2 → −0.1 s（觸發點第 3 格）
        # 0.124（12-11 使用者：「6104 波形都偏右了」→ 選「觸發點置中」）→ Delay 0 s：觸發點第 5 格，前、後各 250 ms
        ss = _L(1.0, -1.0)
        cap = self._cap(ss, "SV10")
        cap._std_slave_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.0))
        self.assertAlmostEqual(5 + ss.dl / ss.td, 5.0)
        self.assertAlmostEqual(-ss.dl + 5 * ss.td, 0.25)               # 觸發後 250 ms
        self.assertAlmostEqual(ss.dl + 5 * ss.td, 0.25)                # 觸發前 250 ms
        self.assertTrue(any("觸發點第 5 格" in x and "原本 1 s/div" in x and "跑完改回" in x for x in cap.logs))
        self.assertEqual(ss.sent[-2:], ["TIME_DIV 0.05", "TRIG_DELAY 0"])

    def test_margin_restores_user_after_run(self):
        # 12-10「全面檢查波形完整抓取」：標準時基只用在這個 Test ID，跑完改回（以前留著，下一個 Test ID 觸發點跟著亂跳）
        ss = _L(0.05, -0.035)
        cap = self._cap(ss, "SV10")
        cap._std_slave_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.0))
        self.assertEqual(C._tb_pending_load()["delay"], -0.035)        # 程式中途被關也改得回來
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, -0.035))
        self.assertFalse(os.path.exists(self.p))
        self.assertTrue(any("改回使用者設定" in x for x in cap.logs))

    def test_tid11_restores_user_not_std(self):
        ss = _L(0.05, 0.2)
        cap = self._cap(ss, "SV11")
        cap._std_slave_timebase()                                       # 標準 0.05／0.15
        cap._slave_tb0, cap._slave_tb_cur = (0.05, 0.15), (0.1, 0.3)    # 每個 case 再開輔時基
        C._tb_pending_save("6104B", 0.05, 0.15)                         # case 那次不會蓋掉使用者的
        self.assertEqual(C._tb_pending_load()["delay"], 0.2)
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, 0.2))

    def test_margin_already_std(self):
        ss = _L(0.05, 0.0)
        cap = self._cap(ss, "SV10")
        cap._std_slave_timebase()
        self.assertEqual(ss.sent, [])
        cap._restore_timebase()                                         # 沒改過 → 不用改回
        self.assertEqual(ss.sent, [])

    def test_tid11_std(self):
        """0.128（12-15「Test ID 11 on-off-on 要回到 dut 供電電壓」，觸發在 OFF 那一刻）→ 輔 VIN ↓ 觸發，
        標準時基 0.05 s/div、觸發點第 2 格"""
        ss = _L(0.05, 0.2)
        cap = self._cap(ss, "SV11")
        cap._std_slave_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, -0.15))
        self.assertAlmostEqual(5 + ss.dl / ss.td, 2.0)
        self.assertTrue(any("Test ID 11" in x for x in cap.logs))

    def test_tid12_std(self):
        """0.116：Test ID 12 輔改 VIN ↓ 自己觸發 → 標準時基 0.5 s/div、Delay −2 s（觸發點第 1 格：前 0.5 s、後 4.5 s 包住 3 s dip
        ＋PLP 放完再接回），跑完改回"""
        ss = _L(1.0, -1.0)
        cap = self._cap(ss, "SV12")
        cap._std_slave_timebase()
        self.assertEqual((ss.td, ss.dl), (0.5, -2.0))
        self.assertAlmostEqual(5 + ss.dl / ss.td, 1.0)
        self.assertTrue(any("Test ID 12" in x for x in cap.logs))

    def test_other_tid_untouched(self):
        for tpl in ("SV3", "SV4", "SV5"):
            ss = _L(1.0, -1.0)
            self._cap(ss, tpl)._std_slave_timebase()
            self.assertEqual(ss.sent, [], tpl)


if __name__ == "__main__":
    unittest.main()
