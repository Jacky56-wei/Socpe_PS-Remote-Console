# -*- coding: utf-8 -*-
"""2026-12-08 實機：DUT 斷電再 PS_ON 重開主機也回不來（主機本身卡在 Q-Code 31／32）。
使用者選「關主機前先正常關機」→ hostpower.cycle(shutdown=…)：PS_ON 放開前先叫 OS 關機，等連線斷再斷電。"""
from __future__ import annotations

import unittest

from scope_wave_saver import hostpower as HP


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


class GracefulOffTest(unittest.TestCase):
    def _run(self, os_down_after=None, fail=False):
        clk, r = Clock(), FakeRelay()
        st = {"sd": None, "relay_at_sd": None, "on_t": None}

        def shutdown():
            if fail:
                raise RuntimeError("沒連線")
            st["sd"] = clk.t
            st["relay_at_sd"] = list(r.seq)
            return "Linux systemctl poweroff"

        def state():
            if r.host_state is True:
                if st["on_t"] is None:
                    st["on_t"] = clk.t
                return "ok" if clk.t - st["on_t"] >= 40 else "lost"
            if r.host_state is False:
                return "off"
            if st["sd"] is not None and os_down_after is not None and clk.t - st["sd"] >= os_down_after:
                return "lost"
            return "ok"
        logs = []
        ok, msg = HP.cycle(r, state, log=logs.append, sleep=clk.sleep, now=clk.now, settle_s=0, shutdown=shutdown)
        return ok, msg, logs, st, r

    def test_shutdown_before_relay(self):
        ok, msg, logs, st, r = self._run(os_down_after=6)
        self.assertTrue(ok, msg)
        self.assertEqual(st["relay_at_sd"], [])                  # 關機指令在 PS_ON 放開之前
        self.assertEqual(r.seq[:2], [False, True])
        self.assertTrue(any("先正常關機" in x and "連線斷了" in x for x in logs), logs)

    def test_os_not_down_still_cuts(self):
        ok, msg, logs, st, r = self._run(os_down_after=None)
        self.assertTrue(ok, msg)
        self.assertTrue(any("內連線沒斷" in x for x in logs), logs)
        self.assertEqual(r.seq[:2], [False, True])

    def test_shutdown_error_falls_back(self):
        ok, msg, logs, st, r = self._run(fail=True)
        self.assertTrue(ok, msg)
        self.assertTrue(any("關機指令送不出去" in x for x in logs), logs)

    def test_no_shutdown_when_host_not_ok(self):
        clk, r = Clock(), FakeRelay()
        called = []
        HP.cycle(r, lambda: "lost" if r.host_state is not False else "off", log=lambda *_: None, sleep=clk.sleep,
                 now=clk.now, settle_s=0, boot_s=10, retry_after_s=0, shutdown=lambda: called.append(1))
        self.assertEqual(called, [])

    def test_os_shutdown_cmd(self):
        class H:
            def __init__(self, win):
                self.win, self.cmds = win, []

            def is_windows(self):
                return self.win

            def run(self, cmd, timeout=30):
                self.cmds.append(cmd)

        class L:
            def __init__(self, h):
                self.h = h

            def host(self):
                return self.h
        h = H(False)
        self.assertIn("Linux", HP.os_shutdown(L(h)))
        self.assertIn("systemctl poweroff", h.cmds[0])
        self.assertTrue(h.cmds[0].rstrip().endswith("&"))        # 背景執行，指令馬上回來
        h = H(True)
        HP.os_shutdown(L(h))
        self.assertEqual(h.cmds, ["@poweroff"])


if __name__ == "__main__":
    unittest.main()


class NoGracefulInGuiTest(unittest.TestCase):
    """12-09 實機：先 OS 正常關機 → 主機板停在 S5，PS_ON# 拉起 PSU 也不開機（120 s 沒連回）→ GUI 不再傳 shutdown"""

    def test_gui_reboot_does_not_pass_shutdown(self):
        import inspect
        from scope_wave_saver import gui as G
        src = inspect.getsource(G)
        self.assertNotIn("shutdown=lambda: HP.os_shutdown(L)", src)
