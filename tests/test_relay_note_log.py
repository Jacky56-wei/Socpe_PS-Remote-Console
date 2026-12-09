"""0.087：hostpower.cycle 把 USB 繼電器掉線恢復的經過（relay.on_note）接到 log"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scope_wave_saver import hostpower as HP  # noqa: E402


class FakeRelay:
    def __init__(self):
        self.on_note = None
        self.host_state = None

    def host(self, on):
        if on and self.on_note:
            self.on_note("✓ USB 繼電器 30 s 後重新連上、切換成功（重試 15 次）")
        self.host_state = on


class RelayNoteTest(unittest.TestCase):
    def test_note_goes_to_log(self):
        t = [0.0]
        seq = iter(["lost"] * 5 + ["ok"] * 100)
        logs = []
        ok, _ = HP.cycle(FakeRelay(), lambda: next(seq), log=logs.append, off_s=1, drop_s=2, boot_s=60,
                         settle_s=0, poll_s=1, sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0])
        self.assertTrue(ok)
        self.assertTrue(any("重新連上、切換成功" in x for x in logs))


if __name__ == "__main__":
    unittest.main()
