# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「認碟有 BUG？All in Test 可認到，這個 UI 不行」（Win11 測試主機）
1) Win11：先直接列舉（同 All in Test），有找到就不 rescan；0 顆才 @rescan、再列，還是 0 再等一下列一次
2) ↻ 立刻 rescan 同一時間只跑一個（實機記錄一秒疊幾十個 → w2agent 塞爆）"""
import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import nvmehost as NH  # noqa: E402

DEV = {"Devices": [{"DevicePath": "/dev/nvme0n1", "ModelNumber": "SSSTC CL5", "SerialNumber": "SN1",
                    "Firmware": "F1", "PhysicalSize": 3840755982336}]}


class FakeWin:
    is_windows = True

    def __init__(self, appear_after=0):
        self.cmds, self.lists, self.appear_after = [], 0, appear_after

    def run(self, cmd, timeout=30):
        self.cmds.append(cmd)
        if cmd.startswith("nvme list"):
            self.lists += 1
            return 0, json.dumps(DEV if self.lists > self.appear_after else {"Devices": []}), ""
        if cmd == "@nvme_link":
            return 0, "nvme0 (\\\\.\\PhysicalDrive1, 0000:01:00.0): 16GT/s x4（最大 32GT/s x4）\n", ""
        return 0, "", ""


class WinDetect(unittest.TestCase):
    def test_present_no_rescan(self):
        h = FakeWin()
        rows, note = NH.rescan_and_list(h, wait_s=0)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("@rescan", h.cmds)
        self.assertIn("直接列舉", note)
        self.assertEqual(rows[0]["bdf"], "0000:01:00.0")

    def test_absent_then_rescan(self):
        h = FakeWin(appear_after=1)
        rows, note = NH.rescan_and_list(h, wait_s=0)
        self.assertEqual(len(rows), 1)
        self.assertIn("@rescan", h.cmds)

    def test_late_after_rescan(self):
        h = FakeWin(appear_after=2)
        with mock.patch.object(NH.time, "sleep", lambda s: None):
            rows, note = NH.rescan_and_list(h, wait_s=0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(h.lists, 3)

    def test_linux_unchanged(self):
        h = NH.SimHost()
        rows, note = NH.rescan_and_list(h, wait_s=0)
        self.assertIn("rescan 後", note)


class SingleFlight(unittest.TestCase):
    def test_only_one_rescan_at_a_time(self):
        import tkinter as tk
        try:
            from scope_wave_saver import gui as G
            a = G.WaveSaverUI(demo=True, settings=os.path.join(__import__("tempfile").mkdtemp(), "s.json"))
        except tk.TclError:
            self.skipTest("沒有顯示")
        self.addCleanup(a.destroy)
        a.v["nvme_on"].set(True)
        n = {"k": 0}
        gate = threading.Event()

        def slow(h, wait_s=0):
            n["k"] += 1
            gate.wait(5)
            return [], "rescan 後 0 顆 NVMe（模擬）"
        with mock.patch.object(NH, "rescan_and_list", slow):
            for _ in range(20):
                a._nvme_now()
            time.sleep(0.3)
            self.assertEqual(n["k"], 1)
            self.assertIn("還在跑", a.v_status.get())
            self.assertIn("disabled", a.btn_nvme_now.state())
            gate.set()
            t = time.time()
            while a._nvme_busy and time.time() - t < 5:
                a.update()
                time.sleep(0.05)
        self.assertFalse(a._nvme_busy)
        self.assertNotIn("disabled", a.btn_nvme_now.state())


if __name__ == "__main__":
    unittest.main()
