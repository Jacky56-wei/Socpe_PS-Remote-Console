# -*- coding: utf-8 -*-
"""2026-12-07 實機 Test ID 10（DUT1_20261207_103817_連續）：
「每次開機波形也都不一樣」「pass 也要有波形」「Test ID 10 每個 case 都要抓一張上電時波形」「這個表格也很怪」
① ARB 跑完沒觸發 → DUT 放電、重新 arm、ARB 再跑（不是直接強制擷取平線）
② 8208HD 讀回整段 0x7FFF（飽和）＋多黏一個 WAVEDESC 區塊 → 只用第一個區塊、重讀；表格用示波器 P Mean
③ Auto scale 不再一路放大（CORE 5 → 20 → 100 V/div）"""
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import autorange as AR  # noqa: E402
from scope_wave_saver.lecroy import encode_wavedesc, first_block, parse_wavedesc, saturated  # noqa: E402


class BlockAndSaturation(unittest.TestCase):
    def test_first_block_drops_trailing_desc(self):
        y = np.linspace(0, 1, 1000)
        raw = encode_wavedesc(y, 1e-6, 0.0, "V", 0, "WR8208HD")
        if not raw.startswith(b"ALL,#9"):
            n = len(raw)
            raw = b"ALL,#9" + f"{n:09d}".encode() + raw
        extra = b"#9000000346" + b"WAVEDESC" + b"\0" * 338 + b"\n"
        self.assertEqual(first_block(raw + extra), raw)
        self.assertEqual(first_block(raw), raw)
        t, v, _m = parse_wavedesc(first_block(raw + extra))
        self.assertAlmostEqual(float(v[-1]), 1.0, places=2)

    def test_saturated(self):
        self.assertTrue(saturated(np.full(1000, 23.06)))
        self.assertFalse(saturated(np.concatenate([np.zeros(500), np.full(500, 3.0)])))   # 正常削頂的上電：不算
        self.assertFalse(saturated(np.random.default_rng(1).normal(0.77, 0.002, 1000)))


class AutoRangeRunaway(unittest.TestCase):
    def test_saturated_not_scaled(self):
        self.assertIsNone(AR.judge(np.full(1000, 23.06), 5.0, -0.2, 0.84))

    def test_absurd_scale_pulled_back(self):
        r = AR.judge(np.random.default_rng(2).normal(0.13, 0.01, 1000), 100.0, -8.0, 0.84)
        self.assertEqual(r["why"], "刻度過大")
        self.assertLessEqual(r["vdiv"], 1.0)

    def test_user_5v_untouched(self):
        self.assertIsNone(AR.judge(np.random.default_rng(3).normal(0.13, 0.01, 1000), 5.0, -0.2, 0.84))

    def test_clip_capped(self):
        # 削頂但預期 0.9 V、實際穩定 2.5 V（通道名稱跟探棒對不上）→ 放大到裝得下，但不會到 200 V/div
        y = np.clip(np.concatenate([np.zeros(500), np.full(500, 2.5)]), -1, 1.0)
        r = AR.judge(y, 0.25, 0.0, 0.9)
        self.assertIsNotNone(r)
        self.assertLessEqual(r["vdiv"], 2.0)


class MeansFromScope(unittest.TestCase):
    def test_scope_mean_used_and_bad_marked(self):
        from scope_wave_saver.capture import Capture
        cap = Capture.__new__(Capture)
        cap._bad_w, logs = set(), []
        cap.log = logs.append
        rows = [{"參數": "MEAN", "訊號": "CORE", "示波器": "8208HD", "示波器值": 0.125, "PC 計算": 23.06},
                {"參數": "MEAN", "訊號": "GPIO", "示波器": "8208HD", "示波器值": 1.7948, "PC 計算": 1.79},
                {"參數": "RISE", "訊號": "VIN", "示波器": "6104B", "示波器值": 0.013, "PC 計算": 0.013}]
        out = cap._means_from_scope(2, {"CORE": 23.06, "GPIO": 1.79, "NFIO": 1.19}, rows, {})
        self.assertEqual(out["CORE"], 0.125)
        self.assertEqual(out["GPIO"], 1.7948)
        self.assertEqual(out["NFIO"], 1.19)
        self.assertIn(("8208HD", 1), cap._bad_w)
        self.assertNotIn(("8208HD", 3), cap._bad_w)
        self.assertTrue(any("不符" in x for x in logs))


class WaitTrigLow(unittest.TestCase):
    """12-07 實機：DUT PLP 撐著 RSTn，放電 1 s 後還在高電位 → 第 1 次 ARB 都沒觸發。arm 前先等 RSTn 真的掉下來"""
    def _cap(self, vals):
        from scope_wave_saver.capture import Capture
        cap = Capture.__new__(Capture)
        import threading
        cap.stop_evt = threading.Event()
        cap.cfg = {"trig": {"src": "C8", "level": 0.68, "slope": "EITHER"}}
        logs, sent = [], []
        cap.log = logs.append
        it = iter(vals)

        class L:
            model = "8208HD"

            def w(self, c):
                sent.append(c)

            def q(self, c):
                if "PAVA" in c:
                    return f"C8:PAVA MEAN,{next(it)} V,OK"
                return "1"
        cap.links = {"master": L()}
        cap.DUT_OFF_POLL_S = 0.0
        return cap, logs, sent

    def test_waits_until_low(self):
        cap, logs, sent = self._cap(["1.76E+00", "1.70E+00", "0.80E+00", "0.05E+00"])
        cap._wait_trig_low(1)
        self.assertEqual(sum(c == "FRTR" for c in sent), 4)
        self.assertIn("CLEAR_SWEEPS", sent)

    def test_already_low_no_wait(self):
        cap, logs, sent = self._cap(["0.01E+00"])
        cap._wait_trig_low(1)
        self.assertEqual(sum(c == "FRTR" for c in sent), 1)
        self.assertFalse(logs)

    def test_ibus_not_pulled(self):
        # 電流通道沒有預期電壓 → 不做「刻度過大」
        self.assertIsNone(AR.judge(np.random.default_rng(5).normal(0.0002, 0.00005, 1000), 0.02, -0.06, None))


class DropOffTraces(unittest.TestCase):
    def test_ibus_off_not_read(self):
        """12-07 使用者：「slave 我把 IBUS disable」→ 關掉的通道不讀"""
        from scope_wave_saver.capture import Capture
        cap = Capture.__new__(Capture)
        logs = []
        cap.log = logs.append

        class L:
            def __init__(self, m, off):
                self.model, self.off = m, off

            def q(self, c):
                return "C4:TRA OFF" if c.startswith(f"C{self.off}:") else "ON"
        cap.links = {"master": L("8208HD", 0), "slave": L("6104B", 4)}
        cap.cfg = {"chans": {"8208HD": [(1, "CORE"), (8, "RSTn")],
                             "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")]}}
        cap._drop_off_traces()
        self.assertEqual(cap.cfg["chans"]["6104B"], [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")])
        self.assertEqual(len(cap.cfg["chans"]["8208HD"]), 2)
        self.assertTrue(any("C4 IBUS" in x for x in logs))


class LabelSpread(unittest.TestCase):
    def test_positions_spread_on_screen(self):
        """12-07 使用者：「這個 label 要分開點（all test id）」→ 各通道 Label 水平錯開、都在畫面內"""
        from scope_wave_saver import busname as BN
        td, dl = 0.002, -0.00032
        pos = BN.label_positions(8, td, dl)
        self.assertEqual(len(pos), 8)
        left, right = (-5 * td - dl), (5 * td - dl)
        self.assertTrue(all(left < x < right for x in pos), pos)
        gaps = [b - a for a, b in zip(pos, pos[1:])]
        self.assertTrue(all(g > td for g in gaps), gaps)               # 至少隔 1 格
        cmds = BN.label_pos_cmds([(1, "CORE"), (8, "RSTn")], td, dl)
        self.assertIn("app.Acquisition.C8.LabelsPosition", cmds[1])


HAVE_U2 = os.path.isdir(os.path.join(_TOOL, "u2core"))


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class TriggerRetry(unittest.TestCase):
    def _run(self, miss_first):
        from scope_wave_saver import capture as C
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        orig = C.wait_trig
        calls = {"m": 0}

        def fake(link, tmo, stop_evt=None):
            if getattr(link, "model", "") == "8208HD":
                calls["m"] += 1
                if calls["m"] <= miss_first:
                    return False
            return orig(link, tmo, stop_evt)
        C.wait_trig = fake
        self.addCleanup(lambda: setattr(C, "wait_trig", orig))
        bus = SimBus(seed=4)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            assert ln.wait_up(timeout=10)
        p = {"vin": "3.3", "pct": "100", "dwell": "0.02s"}
        cfg = dict(count=1, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="rt",
                   chans={"8208HD": [(i + 1, n) for i, n in enumerate(["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"])],
                          "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")]},
                   units={"6104B": {4: "A"}}, fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", force_on_miss=True,
                   autoscale_on_miss=False, autoscale={}, html=False,
                   arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV10", "p": p}], "sweep_mode": "each",
                        "nsweep": 1, "cases": [], "end": "off", "off_s": 0.1})
        logs = []
        cap = C.Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=120)
        for ln in list(links.values()) + [psu]:
            ln.close()
        return cap, logs

    def test_miss_then_retry_triggers(self):
        """第一次 ARB 主沒觸發 → 放電、重新 arm、觸發準位拉到 75 %、ARB 再跑 → 這次有觸發（不是強制擷取）"""
        cap, logs = self._run(1)
        self.assertEqual(cap.done, 1, "\n".join(logs[-10:]))
        self.assertTrue(any("重新 arm 再跑一次" in x for x in logs), logs[-12:])
        self.assertTrue(any("重試觸發準位" in x and "1.35" in x for x in logs), logs[-12:])
        self.assertFalse(any("強制擷取（FRTR）" in x for x in logs), "\n".join(logs))
        self.assertEqual(sum("N6705 ARB 啟動" in x for x in logs), 2)

    def test_still_miss_then_forced(self):
        cap, logs = self._run(3)
        self.assertEqual(sum("N6705 ARB 啟動" in x for x in logs), 3)             # 原本 1 次 ＋ 重試 2 次
        self.assertTrue(any("強制擷取（FRTR）" in x for x in logs))


if __name__ == "__main__":
    unittest.main()
