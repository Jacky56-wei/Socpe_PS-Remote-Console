# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者：「PWRDIS 時候 IBUS 改為勾 PWRDIS IO（CH3）」「PWRDIS 頁面說明探棒通道變動」）
Test ID 13 跑的時候輔 6104B C4 的探棒從 IBUS（電流）改勾 PWRDIS IO（N6705 CH3 輸出）→ 名稱 PWRDIS、單位 V、邏輯訊號；
示波器通道名稱跟著改，別的 Test ID 再改回 IBUS。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_pwrdis_probe.py
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import rails as RL  # noqa: E402
from scope_wave_saver import sequencing as SQ  # noqa: E402

HAVE_TOOL = os.path.isdir(os.path.join(_TOOL, "u2core"))


class NamesTest(unittest.TestCase):
    def test_names_for(self):
        n13 = RL.names_for("SV13")
        self.assertEqual(n13["6104B"], ["VIN", "VBUS", "BUSPG", "PWRDIS"])
        self.assertEqual(n13["8208HD"], RL.NAMES["8208HD"])
        for t in ("SV3", "SV4", "SV12", None, "sv13x"):
            self.assertEqual(RL.names_for(t), RL.NAMES, t)
        self.assertEqual(RL.NAMES["6104B"][3], "IBUS")                       # 預設不被改到
        self.assertEqual(RL.kind("PWRDIS"), "logic")
        self.assertNotIn("PWRDIS", RL.UNIT_A)
        self.assertLess(RL.name_rank("PWRDIS"), RL.name_rank("BUSPG"))       # 列表排在 IBUS 那一格附近

    def test_default_rails_with_names(self):
        rows = {(r["model"], r["ch"]): r for r in SQ.default_rails(RL.vnom_for("3.3"), RL.names_for("SV13"))}
        r = rows[("6104B", 4)]
        self.assertEqual((r["name"], r["kind"]), ("PWRDIS", "logic"))
        self.assertAlmostEqual(r["logic_v"], 0.7 * 3.3, places=3)
        self.assertEqual(rows[("6104B", 1)]["name"], "VIN")
        self.assertEqual({(r["model"], r["ch"]): r for r in SQ.default_rails()}[("6104B", 4)]["kind"], "current")


class _Ln:
    """假的輔 6104B：記錄送出的指令；Cn:TRACE? 照 trace（預設 C4 關著 = 使用者實機：IBUS 關閉）"""
    def __init__(self, model="6104B", sim=False, trace=None):
        self.model = model
        self.dev = type("D", (), {"sim": sim})()
        self.sent = []
        self.trace = dict(trace or {1: "ON", 2: "ON", 3: "ON", 4: "OFF"})

    def w(self, c):
        self.sent.append(c)
        m = re.fullmatch(r"C(\d):TRACE (ON|OFF)", c)
        if m:
            self.trace[int(m.group(1))] = m.group(2)

    def q(self, c):
        m = re.fullmatch(r"C(\d):TRACE\?", c)
        if m:
            return f"C{m.group(1)}:TRA {self.trace.get(int(m.group(1)), 'ON')}"
        if c.startswith("VBS? 'return=app.Acquisition.C"):
            ch = int(re.search(r"C(\d)", c).group(1))
            al = [x for x in self.sent if f"C{ch}.Alias" in x]
            return re.search(r'Alias = \\"(.*)\\"', al[-1]).group(1) if al else ""
        return "0"


def _cap(tpl, ss, p=None):
    from scope_wave_saver import capture as C
    cap = C.Capture.__new__(C.Capture)
    cap.links = {"master": _Ln("8208HD", trace={i: "ON" for i in range(1, 9)}), "slave": ss}
    names = RL.names_for(tpl)
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p or {"vin": "3.3", "hv": "3.3"}, "ch": 3}]},
               "chans": {m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names.items()}}
    cap.psu = object()
    cap.logs = []
    cap.log = cap.logs.append
    return cap


class SlaveNamesApplyTest(unittest.TestCase):
    def test_tid13_on_then_restore(self):
        """21:04 使用者：「目前 IBUS 是關閉通道的，我想預設給測 PWRDIS 再打開用通道名＋Label：PWRDIS，
        其他時候留給其他 Test ID IBUS 預料用」"""
        ss = _Ln()
        c13 = _cap("SV13", ss)
        c13._slave_names_apply()
        self.assertTrue(any("C4.Alias" in x and "PWRDIS" in x for x in ss.sent), ss.sent)   # 通道名稱（Alias）
        self.assertTrue(any("C4" in x and "Label" in x and "PWRDIS" in x for x in ss.sent), ss.sent)   # Label
        self.assertIn("C4:TRACE ON", ss.sent)                                    # 平常關著 → 打開
        self.assertEqual(ss.trace[4], "ON")
        self.assertFalse(any(x.startswith(("C1", "C2", "C3")) or ".C1." in x or ".C2." in x or ".C3." in x
                             for x in ss.sent), ss.sent)                          # 只動 C4
        self.assertEqual(ss.names_set, {4: "PWRDIS"})
        self.assertEqual(ss.trace_forced, {4: True})
        self.assertTrue(any("C4 → PWRDIS" in x and "探棒改勾 PWRDIS IO" in x for x in c13.logs))
        self.assertTrue(any("C4（平常 IBUS 關閉）→ 打開給 PWRDIS" in x for x in c13.logs), c13.logs)
        ss.sent.clear()
        c13._slave_names_restore()                                               # 整輪跑完（finally）
        self.assertTrue(any("C4.Alias" in x and "IBUS" in x for x in ss.sent), ss.sent)
        self.assertIn("C4:TRACE OFF", ss.sent)
        self.assertEqual(ss.trace[4], "OFF")
        self.assertEqual((ss.names_set, ss.trace_forced), ({}, {}))
        self.assertTrue(any("改回預設" in x and "IBUS 留給其他 Test ID" in x for x in c13.logs), c13.logs)
        ss.sent.clear()
        _cap("SV3", ss)._slave_names_apply()                                    # 下一個 Test ID：已是預設 → 不送
        self.assertEqual(ss.sent, [])

    def test_not_restored_then_next_tid(self):
        """Test ID 13 沒跑到 finally 改回（斷線）→ 下一個 Test ID 開始時改回 IBUS 並關閉"""
        ss = _Ln()
        _cap("SV13", ss)._slave_names_apply()
        ss.sent.clear()
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        self.assertTrue(any("C4.Alias" in x and "IBUS" in x for x in ss.sent), ss.sent)
        self.assertIn("C4:TRACE OFF", ss.sent)
        self.assertEqual((ss.names_set, ss.trace_forced), ({}, {}))
        self.assertTrue(any("改回預設" in x for x in c3.logs))

    def test_already_on_not_touched(self):
        """C4 本來就開著（之後接了 IBUS 電流探棒）→ Test ID 13 不送 TRACE ON、跑完也不關"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"})
        c13 = _cap("SV13", ss)
        c13._slave_names_apply()
        self.assertFalse(any(":TRACE ON" in x or ":TRACE OFF" in x for x in ss.sent), ss.sent)
        c13._slave_names_restore()
        self.assertFalse(any(":TRACE OFF" in x for x in ss.sent), ss.sent)
        self.assertEqual(ss.trace[4], "ON")

    def test_drop_off_traces_keeps_pwrdis(self):
        """打開之後 _drop_off_traces 不會把 PWRDIS 當關掉的通道略過；其他 Test ID 的 IBUS 關著照舊略過"""
        ss = _Ln()
        c13 = _cap("SV13", ss)
        c13._slave_names_apply()
        c13._drop_off_traces()
        self.assertIn((4, "PWRDIS"), c13.cfg["chans"]["6104B"])
        c13._slave_names_restore()
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        c3._drop_off_traces()
        self.assertNotIn((4, "IBUS"), c3.cfg["chans"]["6104B"])
        self.assertTrue(any("關掉的通道這次不讀" in x and "C4 IBUS" in x for x in c3.logs), c3.logs)

    @unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
    def test_vnom_pwrdis(self):
        from scope_wave_saver import arbtpl as T
        p = dict({k: d for k, _l, d, _u, _s in T.FIELDS["SV13"]}, item="9")   # item 9 IO level：H = VIH min 2.1 V
        c13 = _cap("SV13", _Ln(), p)
        c13.cfg["arb"].update(sweep_mode="each", cases=[])
        c13._arb_on = lambda: True
        vn = c13._vnom(1)
        self.assertEqual(vn["VIN"], 3.3)                                        # VIN 是 CH1 DUT VIN，不是 PWRDIS 準位
        self.assertEqual(vn["PWRDIS"], 2.1)                                     # PWRDIS = ARB 最高（item 9 VIH min）


@unittest.skipUnless(HAVE_TOOL, "需要 Autotest_tool（U2_TOOL_DIR）")
class ReportChannelMapTest(unittest.TestCase):
    def test_channel_map_shows_pwrdis(self):
        from PIL import Image
        from scope_wave_saver import report as RP
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        names = RL.names_for("SV13")
        js = {"seq": 1, "arb": {"channels": [{"test_id": 13, "case": 2, "case_label": "PWRDIS-2", "vin": "3.3"}]},
              "channels": {m: [[i + 1, n] for i, n in enumerate(v)] for m, v in names.items()}}
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-10 21:00:00", "test_id": 13, "arb": {"name": "Test ID 13 · PWRDIS"}}, f,
                      ensure_ascii=False)
        with open(os.path.join(d, "summary.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["序號", "觸發方式", "NVMe 判定"])
            w.writerow([1, "主觸發", "OK"])
        sub = os.path.join(d, "0001_x")
        os.makedirs(sub)
        with open(os.path.join(sub, "0001_info.json"), "w", encoding="utf-8") as f:
            json.dump(js, f, ensure_ascii=False)
        Image.new("RGB", (40, 20), "white").save(os.path.join(sub, "0001_波形_合併.png"))
        html = open(RP.build(d), encoding="utf-8").read()
        self.assertIn("C4　<b>PWRDIS</b>", html)                                # 通道對照照這輪名稱
        self.assertNotIn("C4　<b>IBUS</b>", html)


if __name__ == "__main__":
    unittest.main()
