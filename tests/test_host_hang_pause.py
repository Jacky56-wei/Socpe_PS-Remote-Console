# -*- coding: utf-8 -*-
"""0.092（12-09 實機 Test ID 10 第 2 輪：92.5 % 開主機 180 s 沒連回，95 % PS_ON 再重開一樣卡住 → 之後每個 case 都白跑）：
主機沒連回 → 記 FAIL 後暫停、跳提示請長按電源鍵；連回自動繼續；按停止或等太久就結束"""
from __future__ import annotations

import os
import sys
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import nvmecheck as NV  # noqa: E402
from tests.test_host_retry_dut_off import _cap, _hostoff  # noqa: E402


def _fast(cap):
    cap.HANG_POLL_S = 0.01
    cap.HANG_SETTLE_S = 0.0
    ev = []
    cap.emit = lambda k, d: ev.append((k, d))
    return ev


class HangWaitTest(unittest.TestCase):
    def test_waits_until_alive_then_continues(self):
        cap = _cap(lambda *a, **k: (True, ""))
        ev = _fast(cap)
        n = {"k": 0}

        def alive():
            n["k"] += 1
            return n["k"] >= 4                                  # 第 4 次看才連回（使用者按了電源鍵）
        cap.cfg["nvme"]["alive"] = alive
        self.assertTrue(cap._host_hang_wait(13, "第 13 次開主機 180 s 沒連回"))
        self.assertEqual([k for k, _d in ev], ["host_hang", "host_back"])
        self.assertFalse(cap.stop_evt.is_set())

    def test_no_alive_fn_no_wait(self):
        cap = _cap(lambda *a, **k: (True, ""))
        ev = _fast(cap)
        self.assertFalse(cap._host_hang_wait(1, "x"))
        self.assertEqual(ev, [])

    def test_timeout_stops_run(self):
        cap = _cap(lambda *a, **k: (True, ""))
        ev = _fast(cap)
        cap.HANG_WAIT_S = 0.05
        cap.cfg["nvme"]["alive"] = lambda: False
        self.assertFalse(cap._host_hang_wait(2, "x"))
        self.assertTrue(cap.stop_evt.is_set())
        self.assertTrue(ev[-1][1].get("stopped"))

    def test_collect_timeout_pauses_after_fail(self):
        cap = _cap(lambda *a, **k: (True, ""))
        ev = _fast(cap)
        cap.cfg["nvme"]["alive"] = lambda: True
        _hostoff(cap, 13, {"r": (False, "測試主機重開後 180 s 內沒連回來 → 需人工處理")})
        res = cap._nvme_collect(13)
        self.assertEqual(res["result"], NV.DROP)                 # 這個 case 照樣 FAIL
        self.assertEqual([k for k, _d in ev], ["host_hang", "host_back"])

    def test_wait_limit_30min(self):
        from scope_wave_saver.capture import Capture
        self.assertEqual(Capture.HANG_WAIT_S, 1800.0)            # 0.095：「等兩小時太久了吧」→ 30 分

    def test_other_failure_no_pause(self):
        cap = _cap(lambda *a, **k: (True, ""))
        ev = _fast(cap)
        cap.cfg["nvme"]["alive"] = lambda: True
        _hostoff(cap, 4, {"r": (True, "測試主機重開完成")})
        cap._nvme_collect(4)
        self.assertEqual(ev, [])


if __name__ == "__main__":
    unittest.main()
