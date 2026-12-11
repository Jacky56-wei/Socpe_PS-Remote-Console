# -*- coding: utf-8 -*-
"""0.125（2026-12-11 實機 14:36，使用者：「為何第一個 case 又跑了」）：
第 1 次 arm 時 6104B USB 斷線 → 照設計先讓主機開機、6104B 重連後重做第 1 次（所以第 1 個 case 跑了兩次）。
問題：重做時新的「主機關著」流程看主機沒連著（其實正在開機自檢，上一個開機流程還在等它連回）
→ PWR_SW 長按 10 s 強制關機。→ 新流程先等上一個開機流程做完，再照常 OS 關機。"""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from tests.test_host_retry_dut_off import _cap  # noqa: E402


class RedoWaitsBootTest(unittest.TestCase):
    def _mk(self, boot_s):
        ev = []

        def reboot(log, stop_evt, during_off=None, on_boot=None, **kw):
            n = sum(1 for e in ev if e[0] == "start") + 1
            ev.append(("start", n, time.monotonic()))
            during_off()
            if on_boot:
                on_boot()
            if n == 1:
                stop_evt.wait(boot_s)                       # 第 1 個流程：主機開機自檢中，等它連回
            ev.append(("end", n, time.monotonic()))
            return True, "測試主機重開完成（開機 46 s 後重新連上）"
        cap = _cap(reboot)
        logs = []
        cap.log = logs.append
        cap.cfg["nvme"].update({"gate": True, "dut_on": "boot"})
        return cap, ev, logs

    def test_redo_waits_previous_boot(self):
        cap, ev, logs = self._mk(0.8)
        self.assertTrue(cap._host_off_begin(1))
        cap._host_on_release()                              # 擷取中斷線（capture loop 的 Disconnected 分支）→ 先讓主機開機
        self.assertTrue(cap._host_off_begin(1))             # 6104B 重連 → 重做第 1 次
        s2 = next(e[2] for e in ev if e[:2] == ("start", 2))
        e1 = next(e[2] for e in ev if e[:2] == ("end", 1))
        self.assertGreaterEqual(s2, e1)                     # 第 2 個流程在第 1 個做完（主機連回）之後才開始
        self.assertTrue(any("上一次開機流程還在等主機開機連回" in x for x in logs), logs)
        self.assertTrue(any("上一次開機流程做完（測試主機重開完成" in x for x in logs), logs)
        cap._host_on_release()["th"].join(2)

    def test_normal_flow_no_wait(self):
        """正常流程：開機流程已經做完 → 不多等、不多寫 log"""
        cap, ev, logs = self._mk(0.0)
        self.assertTrue(cap._host_off_begin(1))
        cap._host_on_release()["th"].join(2)
        t0 = time.monotonic()
        self.assertTrue(cap._host_off_begin(2))
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertFalse(any("上一次開機流程" in x for x in logs), logs)
        cap._host_on_release()["th"].join(2)

    def test_stop_while_waiting(self):
        from scope_wave_saver.capture import Stopped
        cap, ev, logs = self._mk(5.0)
        self.assertTrue(cap._host_off_begin(1))
        cap._host_on_release()
        threading.Timer(0.3, cap.stop_evt.set).start()      # 使用者按 ■ 停止
        t0 = time.monotonic()
        with self.assertRaises(Stopped):
            cap._host_off_begin(1)
        self.assertLess(time.monotonic() - t0, 2.0)


if __name__ == "__main__":
    unittest.main()
