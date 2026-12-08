# -*- coding: utf-8 -*-
"""2026-12-08 實機（Test ID 10 ×3，107.5 % 起）：主機關著上電 → 開主機 4 分鐘沒回來，PS_ON 再重開一次也一樣，
後面每個 case 都「連線失敗」。使用者：「重試時 DUT 先斷電」：
- hostpower.cycle(retry_off=…)：PS_ON 再重開那次，主機斷電期間先做 retry_off（DUT VIN 放電到 0 V）
- 主機在 DUT 斷電時才開起來 → DUT 回到這個 case 的 VIN 再開一次主機認碟；
  又要 DUT 斷電才開得起來 → 判 FAIL（DUT 在這個 VIN 讓主機開不了機），不是 N/A"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP
from scope_wave_saver import nvmecheck as NV


class FakeRelay:
    def __init__(self):
        self.seq, self.host_state = [], None

    def host(self, on):
        self.seq.append(bool(on))
        self.host_state = bool(on)


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class CycleRetryOffTest(unittest.TestCase):
    def test_retry_off_runs_while_host_off(self):
        clk, r = Clock(), FakeRelay()
        seen = {}

        def state():
            # 第一次開機一直沒回來；retry_off 做過之後（DUT 斷電）開機 30 s 回來
            if r.host_state is False:
                return "off"
            if "t" in seen and clk.t - seen["t"] >= 30:
                return "ok"
            return "lost"

        def retry_off():
            seen["relay"] = list(r.seq)
            seen["t"] = clk.t
            return "DUT 斷電"
        logs = []
        ok, msg = HP.cycle(r, state, log=logs.append, sleep=clk.sleep, now=clk.now, settle_s=0, retry_off=retry_off)
        self.assertTrue(ok, msg)
        self.assertEqual(seen["relay"], [False, True, False])    # 第一次開機後、再放開 PS_ON 之後才斷 DUT
        self.assertEqual(r.seq[-1], True)
        self.assertIn("DUT 斷電", logs)
        self.assertIn("DUT 斷電", msg)
        self.assertTrue(any("DUT 先斷電" in x for x in logs))

    def test_retry_off_not_called_when_boot_ok(self):
        clk, r = Clock(), FakeRelay()
        called = []

        def state():
            return "off" if r.host_state is False else ("ok" if clk.t > 40 else "lost")
        ok, _ = HP.cycle(r, state, log=lambda *_: None, sleep=clk.sleep, now=clk.now, settle_s=0,
                         retry_off=lambda: called.append(1))
        self.assertTrue(ok)
        self.assertEqual(called, [])

    def test_retry_off_still_stuck(self):
        clk, r = Clock(), FakeRelay()
        ok, msg = HP.cycle(r, lambda: "off" if r.host_state is False else "lost", log=lambda *_: None,
                           sleep=clk.sleep, now=clk.now, settle_s=0, retry_off=lambda: "")
        self.assertFalse(ok)
        self.assertIn("DUT 斷電也一樣", msg)


class FakeDev:
    def w(self, c):
        pass

    def q(self, c):
        return "0.0"


class FakePsu:
    def call(self, f):
        return f(FakeDev())


class FakeNv:
    enabled = True
    n = {}

    def __init__(self):
        self.kicks = []

    def kick(self, seq, phase, delay):
        self.kicks.append(phase)
        return True

    def wait(self, seq):
        return {"result": NV.OK, "found": 1, "link": "Gen5 x4", "drives": [], "attempts": 1, "seq": seq}

    def pending(self, seq):
        return False


def _cap(reboot):
    from scope_wave_saver.capture import Capture
    cfg = {"nvme": {"reboot": reboot}, "arb": {"chans": [{"ch": 1, "tpl": "SV10", "p": {}}], "off_s": 0.05}}
    cap = Capture({}, cfg, log=lambda *_: None, psu=FakePsu())
    cap.run_dir = tempfile.mkdtemp()
    cap._nv = FakeNv()
    cap._arb_end = {1: 3.5475}
    return cap


def _hostoff(cap, seq, box):
    th = threading.Thread(target=lambda: None)
    th.start()
    th.join()
    cap._hostoff = {"seq": seq, "done": threading.Event(), "th": th, "box": box}


class CollectDutOffTest(unittest.TestCase):
    def test_first_boot_needs_dut_off_then_back_ok_pass(self):
        calls = []

        def reboot(log, stop_evt, during_off=None, retry_off=None):
            calls.append((during_off is not None, retry_off is not None))
            if during_off:
                during_off()
            return True, "測試主機重開完成"
        cap = _cap(reboot)
        _hostoff(cap, 7, {"r": (True, "測試主機重開完成（DUT 斷電）"), "dut_off": True})
        res = cap._nvme_collect(7)
        self.assertEqual(res["result"], NV.OK)
        self.assertTrue(res["gate"]["dut_off_retry"])
        self.assertEqual(calls, [(True, True)])                  # DUT 回到 VIN 再開一次（重試時一樣先斷 DUT）
        rec, note = cap._rec(res)
        self.assertEqual(rec, "PASS")
        self.assertIn("DUT 回到這個 case 的 VIN 再開機後認到", note)

    def test_host_hangs_again_with_dut_on_fail(self):
        def reboot(log, stop_evt, during_off=None, retry_off=None):
            if during_off:
                during_off()
            if retry_off:
                retry_off()                                      # 又是 DUT 斷電才開得起來
            return True, "測試主機重開完成"
        cap = _cap(reboot)
        _hostoff(cap, 8, {"r": (True, "ok"), "dut_off": True})
        res = cap._nvme_collect(8)
        self.assertEqual(res["result"], NV.DROP)
        self.assertEqual(cap._nv.kicks, [])                      # 不認碟、也不再進關卡重開
        rec, note = cap._rec(res)
        self.assertEqual(rec, "FAIL")
        self.assertIn("開不了機", note)

    def test_normal_boot_unchanged(self):
        cap = _cap(lambda *a, **k: (True, "x"))
        _hostoff(cap, 3, {"r": (True, "測試主機重開完成")})
        res = cap._nvme_collect(3)
        self.assertEqual(res["result"], NV.OK)
        self.assertNotIn("dut_off_retry", res["gate"])
        self.assertIn("開主機後認到", cap._rec(res)[1])

    def test_host_not_back_in_180s_is_fail(self):
        # 12-08 使用者：「180 秒沒認到碟就 fail」
        cap = _cap(lambda *a, **k: (True, "x"))
        _hostoff(cap, 9, {"r": (False, "測試主機重開後 180 s 內沒連回來 → 需人工處理")})
        res = cap._nvme_collect(9)
        rec, note = cap._rec(res)
        self.assertEqual(rec, "FAIL")
        self.assertIn("180 s 內沒認到碟", note)
        self.assertEqual(cap._nv.kicks, [])

    def test_back_but_no_drive_fail_no_reboot(self):
        # 12-08 使用者：「不用一直累加秒數去一定要認到碟」→ 開機回來沒認到 → FAIL，不再重開主機確認
        reboots = []
        cap = _cap(lambda *a, **k: reboots.append(1) or (True, "x"))
        cap._nv.wait = lambda seq: {"result": NV.DROP, "found": 0, "link": "", "drives": [], "attempts": 1, "seq": seq}
        _hostoff(cap, 1, {"r": (True, "測試主機重開完成")})
        res = cap._nvme_collect(1)
        self.assertEqual(cap._rec(res)[0], "FAIL")
        self.assertEqual(reboots, [])

    def test_host_off_case_limits_boot(self):
        seen = {}

        def reboot(log, stop_evt, during_off=None, **kw):
            seen.update(kw)
            return True, "x"
        cap = _cap(reboot)
        cap._call_reboot(reboot, None, {}, limit=True)
        self.assertEqual(seen, {"boot_s": 180.0, "retries": 0})
        cap.cfg["nvme"]["fail_s"] = "120"
        cap._call_reboot(reboot, None, {}, limit=True)
        self.assertEqual(seen["boot_s"], 120.0)

    def test_call_reboot_old_fn_without_retry_off(self):
        cap = _cap(None)

        def old(log, stop_evt, during_off=None):
            return True, "舊"
        self.assertEqual(cap._call_reboot(old, None, {}), (True, "舊"))


if __name__ == "__main__":
    unittest.main()
