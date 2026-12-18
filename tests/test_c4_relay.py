# -*- coding: utf-8 -*-
"""0.178 輔 6104B C4 繼電器：COM = C4、NC = VSTR、NO = PWRDIS，依 Test ID 切換"""
import os
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scope_wave_saver import c4relay as R  # noqa: E402
from scope_wave_saver.rails import names_for  # noqa: E402


def cap(tpl, ss=None, fail=False, fn=True):
    c = NS(links={"slave": ss if ss is not None else NS()}, logs=[], sw=[])
    c.cfg = {"c4_relay": 3, "chans": {m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names_for(tpl).items()}}
    c.log = c.logs.append

    def f(on, log):
        c.sw.append(on)
        if fail:
            raise RuntimeError("USB 掉線")
        return "OK"
    if fn:
        c.c4_fn = f
    return c


class T(unittest.TestCase):
    def test_by_test_id(self):
        for tpl, on in (("SV13", True), ("SV3", False), ("SV4", False), ("SV5", False), ("SV7", False), ("SV10", False),
                        ("SV11", False), ("SV12", False), (None, False)):
            c = cap(tpl)
            R.apply(c)
            self.assertEqual(c.sw, [on], tpl)
            self.assertIn("PWRDIS" if on else "VSTR", c.logs[-1])

    def test_back_to_vstr_after_run(self):
        ss = NS()
        c = cap("SV13", ss)
        R.apply(c)
        R.apply(c, end=True)
        self.assertEqual((c.sw, ss.c4_on), ([True, False], False))
        v = cap("SV10", ss)
        R.apply(v)
        R.apply(v, end=True)
        self.assertEqual(v.sw, [False])                                  # 本來就在 VSTR → 結束不用再切

    def test_pwrdis_fail_stops(self):
        with self.assertRaisesRegex(RuntimeError, "不開始"):
            R.apply(cap("SV13", fail=True))

    def test_vstr_fail(self):
        c = cap("SV10", fail=True)
        R.apply(c)                                                       # 沒吸合過 → 提醒、照跑
        self.assertIn("照跑", c.logs[-1])
        with self.assertRaisesRegex(RuntimeError, "不開始"):              # 上一輪還吸合著 → C4 是 PWRDIS，不能當 VSTR
            R.apply(cap("SV10", NS(c4_on=True), fail=True))
        ss = NS(c4_on=True)
        c = cap("SV13", ss, fail=True)
        R.apply(c, end=True)                                             # 結束時失敗不丟例外，記住、下一輪再切
        self.assertTrue(ss.c4_on)
        self.assertIn("下一輪", c.logs[-1])

    def test_manual(self):
        c = cap("SV13", fn=False)
        R.apply(c)
        self.assertEqual(c.logs, [])

    def test_conflict(self):
        self.assertEqual(R.conflict(3, 4, 1, 2), "")
        self.assertEqual(R.conflict(None, 4, 1, 2), "")
        for kw, w in (({"sw": 3}, "PWR_SW"), ({"pson": 3}, "PS_ON"), ({"board": 3}, "ripple")):
            self.assertIn(w, R.conflict(3, **kw))


if __name__ == "__main__":
    unittest.main()
