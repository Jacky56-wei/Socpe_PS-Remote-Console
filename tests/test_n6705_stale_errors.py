# -*- coding: utf-8 -*-
"""0.125（2026-12-11 實機：PJ2 Test ID 10 第 22/70 次「N6705 ARB 下載（CH1 User Defined）回報錯誤：
-222,"Data out of range"；-420,"Query UNTERMINATED"」整輪停掉）。
前一分鐘 N6705 USB 連斷兩次（14:22:29、14:22:33），重連後對時做到一半失敗 → 錯誤留在 N6705 佇列，
下一次下載 ARB 的 SYST:ERR? 才讀到，被算成下載的錯。
→ 下載前先把舊錯誤讀掉（log 照列）；下載本身報錯 → 清佇列、重下載一次；再錯 → 照舊停止。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scope_wave_saver import n6705, tooldir  # noqa: E402

tooldir.setup()

STALE = ['-222,"Data out of range"', '-420,"Query UNTERMINATED"']


def _cfg():
    from scope_wave_saver import arbtpl as T
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV10"]}
    return T.build("SV10", p, ch=1, idx=7)


class _FlakyN6705(n6705.SimN6705):
    """前 bad 次下載 ARB（ABOR:TRAN 開頭那組）時 N6705 報 -222（模擬 USB 傳到一半的資料）"""

    def __init__(self, bad=1):
        super().__init__()
        self.bad, self.downloads = bad, 0

    def w(self, cmd):
        super().w(cmd)
        if cmd.strip().upper().startswith("ABOR:TRAN"):
            self.downloads += 1
            if self.downloads <= self.bad:
                self.errq.append('-222,"Data out of range"')


class _DeadErr(n6705.SimN6705):
    def q(self, cmd):
        if cmd.strip().upper().startswith("SYST:ERR"):
            raise OSError("VI_ERROR_TMO")
        return super().q(cmd)


class StaleErrorTest(unittest.TestCase):
    def test_stale_errors_cleared_and_logged(self):
        """實機那一次：錯誤是下載前就留著的 → 清掉、log 列出來，這次下載照常成功"""
        d = n6705.SimN6705()
        d.open()
        d.errq[:] = list(STALE)
        logs = []
        cmds = n6705.download(d, _cfg(), log=logs.append)
        self.assertEqual(cmds[-1], "VOLT:MODE ARB,(@1)")
        self.assertEqual(d.errq, [])
        self.assertEqual(len(logs), 1)
        self.assertIn("舊錯誤", logs[0])
        for e in STALE:
            self.assertIn(e, logs[0])                                   # 不藏：錯誤內容照列
        self.assertEqual(n6705.start(d, [1])[-1], "*TRG")

    def test_no_stale_no_log(self):
        d = n6705.SimN6705()
        d.open()
        logs = []
        n6705.download(d, _cfg(), log=logs.append)
        self.assertEqual(logs, [])

    def test_download_error_retried_once(self):
        """下載本身報錯（USB 傳到一半）→ 清佇列、重下載一次 → 成功，不停整輪"""
        d = _FlakyN6705(bad=1)
        d.open()
        logs = []
        cmds = n6705.download(d, _cfg(), log=logs.append)
        self.assertEqual(d.downloads, 2)
        self.assertEqual(cmds[-1], "VOLT:MODE ARB,(@1)")
        self.assertTrue(any("重下載一次" in x and "-222" in x for x in logs), logs)
        self.assertTrue(any("重下載成功" in x for x in logs), logs)
        self.assertEqual(d.errq, [])

    def test_persistent_error_still_stops(self):
        """真的設定／儀器問題（每次都錯）→ 重下載一次後照舊丟錯、停止"""
        from u2core.robust import EnvError
        d = _FlakyN6705(bad=99)
        d.open()
        with self.assertRaises(EnvError) as cm:
            n6705.download(d, _cfg(), log=lambda *_: None)
        self.assertIn("-222", str(cm.exception))
        self.assertEqual(d.downloads, 2)                                # 只重試一次

    def test_no_response_not_retried(self):
        """SYST:ERR? 沒回應（斷線）→ 照舊丟 InstrumentLost，交給斷線重連處理，不重下載"""
        from u2core.robust import InstrumentLost
        d = _DeadErr()
        d.open()
        with self.assertRaises(InstrumentLost):
            n6705.download(d, _cfg(), log=lambda *_: None)

    def test_log_optional(self):
        d = n6705.SimN6705()
        d.open()
        d.errq[:] = list(STALE)
        n6705.download(d, _cfg())                                       # 舊呼叫方式（沒給 log）照用
        self.assertEqual(d.errq, [])


if __name__ == "__main__":
    unittest.main()
