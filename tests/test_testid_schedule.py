# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「可以多一個功能加入 test id 排程嗎」「UI 給我一個可以加入 test id 的功能，晚上可以放下去跑」
→ ② 下方「Test ID 排程」：10×3, 3×3, 11×3 依序跑，一個跑完自動下一個；停止／出錯／掉盤停止 → 排程結束。"""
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


class FakeCap:
    def __init__(self, n):
        self.running = True
        self.cfg = {"count": n}
        self.run_dir = tempfile.mkdtemp()

    def stop(self):
        pass


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class ScheduleTest(unittest.TestCase):
    def setUp(self):
        from scope_wave_saver import gui as G
        self.a = a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        a.geometry("1920x1080")
        a.update()
        self.started = []

        def fake_start(loops=None):
            self.started.append((a.v["arb_tpl"].get(), loops))
            a.cap = FakeCap(loops)
            a._run_case, a._run_t0, a._run_t00, a._prog_d, a._run_tpl = None, None, None, None, None
        a.start_arb_capture = fake_start
        a.after = lambda ms, fn=None, *args: fn(*args) if fn and ms == 3000 else a.tk.call("after", ms, a.register(fn)) if fn else None

    def _finish(self, kind="finished"):
        a = self.a
        a.cap.running = False
        a._on_cap(kind, {"n": 1, "dir": a.cap.run_dir, "msg": "x"})

    def test_parse(self):
        a = self.a
        self.assertEqual(a._sched_parse("10×3, 3x3；TID11*2 → Test ID 12, 5×1次"),
                         [("SV10", 3), ("SV3", 3), ("SV11", 2), ("SV12", 1), ("SV5", 1)])
        self.assertEqual(a._sched_parse(""), [])
        self.assertEqual(a._sched_parse("7×3"), [("SV7", 3)])     # 0.144 Test ID 7 Noise on VIN 可以排
        with self.assertRaises(ValueError):
            a._sched_parse("8×3")
        with self.assertRaises(ValueError):
            a._sched_parse("10×0")

    def test_add_current(self):
        a = self.a
        a.v["sched"].set("")
        a._pick_tpl("SV10")
        a.v["arb_loops"].set("3")
        a._sched_add()
        a._pick_tpl("SV3")
        a._sched_add()
        self.assertEqual(a.v["sched"].get(), "10×3, 3×3")
        self.assertIn("Test ID 10 ×3", a.v_sched_sum.get())
        self.assertIn("共約", a.v_sched_sum.get())

    def test_runs_in_order(self):
        a = self.a
        a.v["sched"].set("10×3, 3×2, 11×1")
        a.sched_start()
        self.assertEqual(self.started, [("SV10", 3)])
        self.assertIn("排程跑中 1/3", a.v_sched_sum.get())
        self.assertEqual(str(a.btn_sched.cget("state")), "disabled")
        self._finish()
        self.assertEqual(self.started[-1], ("SV3", 2))
        self.assertEqual(a.v["arb_loops"].get(), "2")
        self._finish()
        self.assertEqual(self.started[-1], ("SV11", 1))
        self._finish()
        self.assertIsNone(a._sched)
        self.assertEqual(len(self.started), 3)
        self.assertIn("全部 3 項跑完", a.v_status.get())
        self.assertEqual(str(a.btn_sched.cget("state")), "normal")

    def test_stop_ends_schedule(self):
        a = self.a
        a.v["sched"].set("10×1, 3×1")
        a.sched_start()
        a.stop_capture()
        self._finish()
        self.assertEqual(len(self.started), 1)
        self.assertIsNone(a._sched)
        self.assertIn("已停止", a.v_status.get())

    def test_error_ends_schedule(self):
        a = self.a
        a.v["sched"].set("10×1, 3×1")
        a.sched_start()
        self._finish("error")
        self.assertEqual(len(self.started), 1)
        self.assertIsNone(a._sched)

    def test_drop_stop_ends_schedule(self):
        a = self.a
        a.v["sched"].set("10×1, 3×1")
        a.sched_start()
        a._drop_seq = 2
        self._finish()
        self.assertEqual(len(self.started), 1)
        self.assertIn("掉盤停止", a.v_status.get())

    def test_not_started_ends(self):
        a = self.a
        a.start_arb_capture = lambda loops=None: None      # 例：N6705 沒連線 → 沒開始
        a.v["sched"].set("10×1")
        a.sched_start()
        self.assertIsNone(a._sched)
        self.assertIn("沒開始", a.v_status.get())

    def test_eta_each_testid(self):
        # 12-08 使用者：「每個 test id 要有預估完成時間」
        import re
        a = self.a
        a.v["nvme_on"].set(True)
        a.v["nvme_reboot"].set(True)
        a.v["sched"].set("10×3, 11×1")
        txt = a.v_sched_sum.get()
        self.assertEqual(len(re.findall(r"預計 (?:明天 )?\d\d:\d\d 完成", txt)), 3, txt)   # 兩項各一個＋全部
        self.assertIn("每次擷取預估 80 s", txt)
        eta = a._sched_eta(a._sched_parse())
        c10, arb10 = a._sched_info("SV10")
        self.assertAlmostEqual(eta[0][0], (c10 * 80.0 + arb10) * 3, delta=1.0)
        self.assertGreater(eta[1][1], eta[0][1])                       # 第二項接在第一項後面
        a.v["nvme_reboot"].set(False)
        self.assertEqual(a._sched_per_cap(), 15.0)

    def test_eta_uses_measured_avg(self):
        a = self.a
        a.v["sched"].set("10×1, 3×1")
        a.sched_start()
        a._run_t00 = __import__("time").monotonic() - 200.0        # 跑了 200 s、完成 2 次 → 每次 100 s
        a.cap.done = 2
        a.cap.cfg["count"] = a._sched_info("SV10")[0]
        a._run_t0 = None
        a._on_cap("captured", {"seq": 2, "N": 7, "missed": True, "msg": "x", "arb": "", "nvme": None})
        self.assertAlmostEqual(a._sched["avg"], 100.0, delta=1.0)
        txt = a.v_sched_sum.get()
        self.assertIn("實測 100 s", txt)
        self.assertIn("▶ Test ID 10", txt)
        c10, _ = a._sched_info("SV10")
        eta = a._sched_eta(a._sched["items"])
        self.assertAlmostEqual(eta[0][1] - __import__("time").time(), (c10 - 2) * 100.0, delta=2.0)
        self._finish()
        self.assertIn("✓ Test ID 10", a.v_sched_sum.get())

    def test_visible(self):
        a = self.a
        a.update()
        self.assertTrue(a.btn_sched.winfo_ismapped())
        self.assertGreater(a.btn_sched.winfo_height(), 10)
        # 12-10 使用者：「文字面改這樣：排程開始（ARB+截取）」；0.175（12-18 排程列排版同 PLP-MISC-IO-Lite）→「▶ 排程開始」
        # 按鈕文字完整、不被同一列擠掉（右緣在列內、寬度夠放文字）
        b = a.btn_sched
        self.assertEqual(b.cget("text"), "▶ 排程開始")
        self.assertIn("sched_loop", __import__("scope_wave_saver.gui", fromlist=["x"]).SAVE_KEYS)
        self.assertLessEqual(b.winfo_x() + b.winfo_width(), b.master.winfo_width())
        self.assertGreaterEqual(b.winfo_width(), b.winfo_reqwidth())
        self.assertIn("sched", __import__("scope_wave_saver.gui", fromlist=["x"]).SAVE_KEYS)


if __name__ == "__main__":
    unittest.main()
