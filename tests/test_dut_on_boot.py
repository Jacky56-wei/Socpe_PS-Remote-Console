# -*- coding: utf-8 -*-
"""0.093（12-09 使用者：「這可以試」）：④「M.2 DUT 上電時機」= 主機開機瞬間上電：
主機關著時 DUT 只放電＋示波器 arm，PS_ON 一拉低（on_boot）馬上 ARB 上電；不重跑 ARB"""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import hostpower as HP  # noqa: E402
from tests.test_host_retry_dut_off import Clock, FakeRelay, _cap  # noqa: E402


class CycleOnBootTest(unittest.TestCase):
    def test_on_boot_right_after_ps_on_low(self):
        clk, r = Clock(), FakeRelay()
        seen = []

        def state():
            return "off" if r.host_state is False else ("ok" if clk.t > 40 else "lost")
        ok, _ = HP.cycle(r, state, log=lambda *_: None, sleep=clk.sleep, now=clk.now, settle_s=0,
                         during_off=lambda: seen.append(("off", list(r.seq))),
                         on_boot=lambda: seen.append(("on", list(r.seq))))
        self.assertTrue(ok)
        self.assertEqual(seen, [("off", [False]), ("on", [False, True])])   # 放開後做 during_off、拉低後馬上 on_boot


class FlowTest(unittest.TestCase):
    def _cap(self, mode):
        order = []

        def reboot(log, stop_evt, during_off=None, on_boot=None, **kw):
            order.append("relay_off")
            order.append(during_off())
            order.append("relay_on")
            if on_boot:
                on_boot()
            time.sleep(0.05)
            return True, "測試主機重開完成"
        cap = _cap(reboot)
        cap.cfg["nvme"].update({"gate": True, "dut_on": mode})
        return cap, order

    def test_boot_mode_waits_for_ps_on_low(self):
        cap, order = self._cap("boot")
        self.assertTrue(cap._dut_on_boot())
        self.assertTrue(cap._host_off_begin(5))
        time.sleep(0.05)
        self.assertNotIn("relay_on", order)                      # arm 好之前不開機
        self.assertTrue(cap._wait_boot_edge(5))                  # arm 好 → 開機 → 拉低那一刻才回來
        self.assertIn("relay_on", order)
        self.assertIn("DUT 不上電", order[1])
        res = cap._nvme_collect(5)
        self.assertTrue(res["gate"]["boot_edge"])
        rec, note = cap._rec(res)
        self.assertEqual(rec, "PASS")
        self.assertIn("開機瞬間", note)

    def test_off_mode_parks_dut_until_boot(self):
        # 0.107（12-10 使用者：「改這個擷取完 DUT 先回 0 V，PWR_SW 按下開機那一刻才上電」）
        cap, order = self._cap("off")
        self.assertFalse(cap._dut_on_boot())
        self.assertTrue(cap._host_off_begin(6))
        self.assertFalse(cap._wait_boot_edge(6))                 # 原本模式：不等開機，主機關著就跑 ARB
        self.assertNotIn("relay_on", order)
        cap._arb_end[1] = 3.3                                    # ARB 跑完停在 3.3 V（DUT 有電）
        ho = cap._host_on_release()                              # 擷取完才開主機
        ho["th"].join(2)
        self.assertIn("relay_on", order)
        self.assertIn("示波器擷取完成", order[1])
        self.assertIn("DUT 先回 0 V", order[1])                  # 主機 S5 時 DUT 0 V
        self.assertIn("按下開機那一刻 DUT 才上電", order[1])
        self.assertEqual(cap._arb_end[1], 3.3)                   # 開機瞬間回到 3.3 V
        self.assertNotIn("park", ho["box"])

    def test_off_mode_dut_already_zero(self):
        cap, order = self._cap("off")
        self.assertTrue(cap._host_off_begin(8))
        cap._arb_end[1] = 0.0                                    # Ramp down：ARB 停在 0 V → 不用動
        cap._host_on_release()["th"].join(2)
        self.assertIn("DUT 已是 0 V", order[1])

    def test_off_mode_park_disabled(self):
        cap, order = self._cap("off")
        cap.cfg["nvme"]["dut_park"] = False
        self.assertTrue(cap._host_off_begin(9))
        cap._arb_end[1] = 3.3
        cap._host_on_release()["th"].join(2)
        self.assertIn("DUT 上電、示波器擷取完成", order[1])      # 關掉 → 照舊

    def test_old_reboot_without_on_boot_falls_back(self):
        def reboot(log, stop_evt, during_off=None, **kw):
            if "on_boot" in kw:
                raise TypeError("unexpected on_boot")
            during_off()
            return True, "ok"
        cap = _cap(reboot)
        cap.cfg["nvme"].update({"gate": True, "dut_on": "boot"})
        cap._host_off_begin(7)
        t0 = time.monotonic()
        self.assertFalse(cap._wait_boot_edge(7))
        self.assertLess(time.monotonic() - t0, 5)
        cap._host_on_release()["th"].join(2)


if __name__ == "__main__":
    unittest.main()


class NotReachedMeasured(unittest.TestCase):
    def test_first_cross_reason_has_measured(self):
        """12-09「HTML 未到都改為實測數值」：沒穿越門檻 → 寫實測最高／最低＋門檻"""
        import numpy as np
        from scope_wave_saver.sequencing import first_cross
        t = np.linspace(0, 1, 2000)
        y = np.concatenate([np.zeros(500), np.full(1500, 0.53)])
        tt, why = first_cross(t, y, 0.75, True)
        self.assertIsNone(tt)
        self.assertIn("實測最高 0.53 V", why)
        self.assertIn("門檻 0.75 V", why)
        self.assertNotIn("未到", why)
        tt, why = first_cross(t, 3.3 - y, 1.0, False)
        self.assertIn("實測最低 2.77 V", why)
