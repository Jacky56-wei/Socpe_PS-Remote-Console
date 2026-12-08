# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「進行第二輪測試進度要刷新，有停留在第一輪結果」
→ capture 進度帶 round（第幾輪）；UI 換輪時 case 表「進度」欄清掉上一輪的 ✓／✗"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)
try:
    import u2core.arbmodule  # noqa: F401
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class RoundOfSeqTest(unittest.TestCase):
    def test_round(self):
        from scope_wave_saver import arbtpl as T
        from scope_wave_saver.capture import Capture
        p = {"vin": "3.3", "pct": T.FIELDS["SV10"][1][2], "dwell": "3s"}
        cap = Capture({}, {"arb": {"chans": [{"ch": 1, "tpl": "SV10", "p": p}], "cases": [2, 3, 4], "sweep_mode": "each"}},
                      log=lambda *_: None, psu=object())
        got = [(cap._case_of(s).get("case_idx"), cap._case_of(s).get("round")) for s in range(1, 8)]
        self.assertEqual(got, [(2, 1), (3, 1), (4, 1), (2, 2), (3, 2), (4, 2), (2, 3)])


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class RoundRefreshUiTest(unittest.TestCase):
    def test_second_round_clears_marks(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        a.v["arb_tpl"].set("SV10")
        a._case_fill()
        a.geometry("1920x1080")
        a.update()

        class Cap:
            running = True
            cfg = {"count": 4}
        a.cap = Cap()
        a._run_tpl, a._run_case, a._run_t0, a._run_t00, a._prog_d = "SV10", None, None, G.time.monotonic(), None
        a._run_round = None
        a._case_stat["SV10"] = {}
        tv = a.tv_case
        for seq, ci in ((1, 0), (2, 1)):
            a._on_cap("progress", {"n": seq - 1, "N": 4, "seq": seq, "state": "waiting", "case_idx": ci, "round": 1})
            a._on_cap("captured", {"seq": seq, "N": 4, "missed": False, "time": "t", "pngs": {}, "folder": "/tmp/x",
                                   "files": [], "nvme": {"result": "掉盤" if ci else "OK", "link": ""}})
        self.assertTrue(tv.set("0", "stat").startswith("✓ PASS"))
        self.assertTrue(tv.set("1", "stat").startswith("✗ 掉盤"))
        # 第二輪第一個 case 開始 → 上一輪結果清掉，只剩正在跑的那列
        a._on_cap("progress", {"n": 2, "N": 4, "seq": 3, "state": "waiting", "case_idx": 0, "round": 2})
        self.assertTrue(tv.set("0", "stat").startswith("▶ 等觸發"))
        self.assertEqual(tv.set("1", "stat"), "")
        self.assertNotIn("st_fail", tv.item("1", "tags"))
        self.assertNotIn(1, a._case_stat["SV10"])
        # 同一輪的進度不會清
        a._on_cap("captured", {"seq": 3, "N": 4, "missed": False, "time": "t", "pngs": {}, "folder": "/tmp/x",
                               "files": [], "nvme": {"result": "OK", "link": ""}})
        a._on_cap("progress", {"n": 3, "N": 4, "seq": 4, "state": "waiting", "case_idx": 1, "round": 2})
        self.assertTrue(tv.set("0", "stat").startswith("✓ PASS"))
        a.update()
        self.assertTrue(tv.winfo_ismapped() and tv.winfo_height() > 50)
        a.cap.running = False


if __name__ == "__main__":
    unittest.main()
