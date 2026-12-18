# -*- coding: utf-8 -*-
"""0.091（12-09 使用者：「Power sequence 也加入」）：Test ID 4 · Power sequence = 正常上電／下電各一次，走 Test ID 3 的 Ramp 流程"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import report as R  # noqa: E402

P = {k: d for k, _l, d, _u, _s in T.FIELDS["SV4"]}


class Template(unittest.TestCase):
    def test_two_cases_ramp_labels(self):
        cs = T.tid_cases("SV4", P)
        # 0.141：預設多一個「Power Off 第二張」（主 RSTn ↓、2 ms/div）；空白 = 不加，回到上／下兩個
        self.assertEqual([c["case"] for c in cs], [1, 2, 3])
        self.assertTrue(cs[0]["label"].startswith("Power On"))
        self.assertTrue(cs[1]["label"].startswith("Power Off"))
        self.assertEqual(cs[2]["label"], "Power Off 第二張（RSTn ↓ 觸發、2 ms/div）")
        self.assertIsNone(R.RAMP_RE.search(cs[2]["label"]))                       # 第二張不走 Ramp 的時基／報告並排
        m = [R.RAMP_RE.search(c["label"]) for c in cs[:2]]
        self.assertEqual([(x.group(1), x.group(2)) for x in m], [("1", "up"), ("1", "down")])   # 報告走 Ramp 那套
        two = T.tid_cases("SV4", dict(P, rstn2=""))
        self.assertEqual([c["case"] for c in two], [1, 2])
        self.assertEqual(len(T.tid_cases("SV4", dict(P, rstn2="0"))), 2)
        self.assertEqual(len(T.tid_cases("SV4", dict(P, dir="上"))), 1)            # 沒有下電 → 不加第二張
        self.assertEqual(T.tid_cases("SV4", dict(P, rstn2="1"))[2]["label"], "Power Off 第二張（RSTn ↓ 觸發、1 ms/div）")
        self.assertEqual(T.TPL_NAME["SV4"], "Test ID 4 · Power sequence")
        self.assertEqual(T.TID_SLOPE["SV4"], "EITHER")

    def test_arb_levels_and_dir(self):
        up = T.build("SV4", P, ch=1, idx=0)
        dn = T.build("SV4", P, ch=1, idx=1)
        self.assertEqual((up.p("v0"), up.p("v1"), up.p("t1")), (0.0, 3.3, 0.001))
        self.assertEqual((dn.p("v0"), dn.p("v1")), (3.3, 0.0))
        self.assertTrue(up.last_value and dn.last_value)
        only = T.tid_cases("SV4", dict(P, dir="上", t1="2"))
        self.assertEqual(len(only), 1)
        self.assertIn("t1 2 ms", only[0]["label"])
        with self.assertRaises(ValueError):
            T.tid_cases("SV4", dict(P, t1="0"))

    def test_capture_treats_as_ramp(self):
        from scope_wave_saver.capture import Capture
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV4", "p": dict(P)}], "off_s": 0.05}}
        cap = Capture({}, cfg, log=lambda *_: None, psu=None)
        self.assertEqual(cap._ramp_t1(1), 0.001)
        self.assertEqual(cap._ramp_t1(2), 0.001)
        self.assertFalse(cap._case_powers_off(1))
        self.assertTrue(cap._case_powers_off(2))
        self.assertIsNone(cap._ramp_t1(3))                                         # 0.141 第二張
        self.assertTrue(cap._case_powers_off(3))

    def test_purpose_text(self):
        self.assertIn("Power sequence", R.m2_purpose({"test_id": 4, "vin": "3.3"}))


if __name__ == "__main__":
    unittest.main()


class SeqOrderTables(unittest.TestCase):
    """12-09「Test ID 4 可自動量測 VIN－Each rail time slot；rise time；fall time，然後按前後排在 report 內」"""
    HEAD = ["rail", "示波器", "CH", "類型", "電壓 平均 V", "電壓 最小 V", "電壓 最大 V", "電壓 次數"] + [
        f"{k} {s}" for k in ("Rise time", "Fall time", "Δt 上電", "Δt 下電") for s in ("平均 ms", "最小 ms", "最大 ms", "次數")]

    def _row(self, name, ch, kind, v, rise, fall, up, dn):
        def q(x):
            return ["參考", "", "", ""] if x == "參考" else (["", "", "", 0] if x is None else [f"{x:.4f}", f"{x - 0.1:.4f}", f"{x + 0.1:.4f}", 3])
        return [name, "8208HD", ch, kind, f"{v:.4f}", "", "", 3] + q(rise) + q(fall) + q(up) + q(dn)

    def test_sorted_by_measured_order(self):
        rows = [self._row("CORE", "C1", "電源", 0.75, 0.5, 2.0, 3.2, 40.0),
                self._row("VIN", "C1", "電源", 3.3, 0.04, 0.05, "參考", "參考"),
                self._row("RSTn", "C8", "邏輯", 1.8, 0.1, 0.1, 9.5, 1.0),
                self._row("GPIO", "C3", "電源", 1.8, 0.4, 1.5, 1.1, None),
                self._row("IBUS (A)", "C4", "電流", 1.0, 0.2, 0.2, None, None)]
        out = R.seq_order_tables(self.HEAD, rows)
        self.assertEqual(len(out), 2)
        on, off = out
        self.assertIn("Power On 順序", on[0])
        self.assertEqual([r[1] for r in on[2]], ["VIN", "GPIO", "CORE", "RSTn"])          # 依 Δt 上電先後
        self.assertEqual([r[0] for r in on[2]], ["1", "2", "3", "4"])
        self.assertEqual(on[2][0][3], "0（參考）")
        self.assertTrue(on[2][1][3].startswith("1.1000（"))
        self.assertTrue(on[2][2][4].startswith("0.5000"))                                 # Rise time
        self.assertEqual([r[1] for r in off[2]], ["VIN", "RSTn", "CORE", "GPIO"])         # 下電先後；GPIO 沒量到排最後
        self.assertEqual(off[2][-1][0], "—")
        self.assertEqual(off[2][-1][3], "—（沒量到）")
        self.assertIn("Fall time ms", off[1])
        self.assertNotIn("IBUS (A)", [r[1] for r in on[2]])                               # 電流不排

    def test_design_column(self):
        """0.139（12-16「Sequence rail 量測時 要有 each rail：delta time／rise／fall 表格數據，並增加一欄 design spec 範圍」）"""
        from scope_wave_saver import designref as DR
        rows = [self._row("CORE", "C1", "電源", 0.75, 0.5, 2.0, 3.2, 40.0),
                self._row("VIN", "C1", "電源", 3.3, 0.04, 0.05, "參考", "參考"),
                self._row("RSTn", "C8", "邏輯", 1.8, 0.1, 0.1, 9.5, 1.0),
                self._row("NFIO", "C6", "電源", 1.2, 0.8, 1.5, 4.0, 12.0),
                self._row("XYZ", "C7", "電源", 1.0, 0.3, 0.3, 5.0, 6.0)]
        on, off = R.seq_order_tables(self.HEAD, rows, DR.rail_design("PJ2"))
        self.assertEqual(on[1][-1], "Design spec 範圍")
        self.assertEqual(off[1][-1], "Design spec 範圍")
        self.assertIn("設計值（非正式規格），只對照、不判", on[0])
        self.assertIn("設計時間以 CORE 開始為 0，Δt 以 VIN 為 0", on[0])
        d = {r[1]: r[-1] for r in on[2]}
        self.assertIn("開始 0 ms（基準，RT5147 time slot）", d["CORE"])
        self.assertRegex(d["CORE"], r"^\d[\d.]*–\d[\d.]* V｜")                       # 電壓範圍在最前面
        self.assertIn("Rise 10–90 %", d["CORE"])
        self.assertIn("開始 NFCORE PG 後", d["NFIO"])
        self.assertIn("release：CORE POK ＋ 8 ms", d["RSTn"])
        self.assertIn("M.2 3.3 V ±5 %", d["VIN"])
        self.assertEqual(d["XYZ"], "—")                                                    # 設計表沒有的 rail
        dd = {r[1]: r[-1] for r in off[2]}
        self.assertIn("下電順序／Fall time：設計沒給", dd["CORE"])
        self.assertEqual(on[3], {"wrap": {6}})
        e = {r[1]: r[-1] for r in R.seq_order_tables(self.HEAD, rows, DR.rail_design("EQ1"))[0][2]}
        self.assertIn("上電第 1 組（VIN 後第一個）", e["CORE"])
        self.assertIn("最後一顆 DC/DC 之後約 14 ms", e["RSTn"])
        self.assertEqual(R._rail_key("CORE（輔）"), "CORE")
        self.assertEqual(R._rail_key("RSTn"), "RSTn")
        self.assertEqual(DR.rail_design(None), {})
        self.assertEqual(len(R.seq_order_tables(self.HEAD, rows)[0][1]), 6)               # 沒給設計 → 跟以前一樣

    def test_report_has_design_column(self):
        """示範模式跑 Test ID 4（上電＋下電）→ HTML 報告兩張順序表都有 Design spec 範圍"""
        import tempfile
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        from scope_wave_saver.rails import names_for
        bus = SimBus(seed=4)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        p = dict(P, vin="3.3")
        cfg = dict(count=2, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="c",
                   chans={m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names_for("SV4").items()},
                   fmt={"png": False, "trc": False, "csv": True, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", force_on_miss=True,
                   autoscale_on_miss=False, autoscale={}, html=True,
                   arb={"chans": [{"ch": 1, "label": "VIN", "tpl": "SV4", "p": p}], "sweep_mode": "each", "nsweep": 2,
                        "off_s": 0.05, "end": "off"})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=180)
        for ln in list(links.values()) + [psu]:
            ln.close()
        rep = R.find_report(cap.run_dir)
        self.assertTrue(rep and os.path.isfile(rep), logs[-8:])
        doc = open(rep, encoding="utf-8").read()
        self.assertTrue("Power On 順序" in doc or "Power Off 順序" in doc)           # 示範模式上電那次 rail 可能沒量到 Δt
        self.assertIn("<th>Design spec 範圍</th>", doc)
        self.assertIn("設計值（非正式規格），只對照、不判", doc)
        self.assertTrue("開始 0 ms（基準，RT5147 time slot）" in doc or "下電順序／Fall time：設計沒給" in doc)

    def test_no_data_no_table(self):
        self.assertEqual(R.seq_order_tables(self.HEAD, [self._row("VIN", "C1", "電源", 3.3, None, None, "參考", "參考")]), [])
