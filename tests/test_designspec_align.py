# -*- coding: utf-8 -*-
"""0.177（2026-12-13 使用者：「PJ2 designspec」「實際量測需與 designspec 對齊」→ 選「修正不一致」「超出 spec 判 WARN」
「測試條件從 designspec 算」）：
- designref.pj2_conditions：PJ2 Test ID 12 case 5–9 dip／停留、Test ID 5 半掉電底部從 designspec 算（今天的設計值 = 原本的值）
- designspec 變了 → 條件跟著變；舊資料重出報告照當時 case 名稱
- report.spec_warns：每一次擷取對 designspec（附錄 spec 對比表同一套比法；Test ID 10 各 rail 穩態）→ 認到碟的 PASS 改 WARN"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import designref as DR  # noqa: E402
from scope_wave_saver import report as RP  # noqa: E402

HAVE_TOOL = os.path.isdir(os.path.join(_TOOL, "u2core"))


class Pj2ConditionsTest(unittest.TestCase):
    def test_same_as_before(self):
        c = DR.pj2_conditions()
        if HAVE_TOOL:
            self.assertFalse(c["fallback"])
        got = {k: v[:2] for k, v in c["id12"].items()}
        self.assertEqual(got, {5: (3.0, None), 6: (2.8, None), 7: (2.5, None), 8: (2.5, 0.1), 9: (2.5, 0.3)})
        self.assertEqual(c["half_lo"], 2.6)
        self.assertEqual([r[1] for r in T.id12_extra("3.3")],
                         ["Shallow dip 3.0V 100ms", "Critical dip 2.8V 100ms", "Dip 2.5V 3ms", "Dip 2.5V 100ms",
                          "Dip 2.5V 300ms", "Deep dip 0.5V 10ms"])
        self.assertIn("VBUS_DET", T.id12_extra("3.3")[0][4])
        self.assertEqual(T.ff_params("M2")["SV5"]["hlo"], "2.6")

    def test_follows_designspec(self):
        sp = DR.plp_spec(dut="PJ2")
        sp2 = dict(sp, det=(2.60, 2.70, 2.78), rst_fall=(2.3, 2.4, 2.5), hold=lambda p: (200.0, 150.0))
        with mock.patch.object(DR, "plp_spec", return_value=sp2):
            c = DR.pj2_conditions()
            ex = {r[0]: r for r in T.id12_extra("3.3")}
            hlo = T.ff_params("M2")["SV5"]["hlo"]
        self.assertEqual(c["id12"][5][0], 2.9)                 # 2.78 往上取 0.1 → 2.8，離 max < 0.05 → 2.9
        self.assertEqual(c["id12"][6][0], 2.7)
        self.assertEqual(c["id12"][7][0], 2.4)                 # 2.60 − 0.2 = 2.40
        self.assertEqual(c["id12"][8][1], 0.13)                # 150 × 0.9 = 135 → 130 ms
        self.assertEqual(c["id12"][9][1], 0.3)                 # 200 × 1.5 = 300 ms
        self.assertEqual(ex[8][2:4], (2.4, 0.13))
        self.assertEqual(ex[8][1], "Dip 2.4V 130ms")
        self.assertEqual(hlo, "2.5")
        self.assertEqual(ex[10][2], 0.5)                       # deep dip 不是門檻，照舊

    def test_eq1_unchanged(self):
        self.assertEqual([r[2:4] for r in T.id12_extra("12")],
                         [(10.8, 0.1), (8.5, 0.1), (7.5, 0.003), (7.5, 0.01), (7.5, 0.3), (1.8, 0.01)])
        self.assertEqual(T.ff_params("U2")["SV5"]["hlo"], "7.5")

    def test_old_report_uses_case_label(self):
        self.assertEqual(RP._bo_case_def(8, 3.3, 1, "Dip 2.5V 100ms"), (2.5, 0.1, 1))
        self.assertEqual(RP._bo_case_def(8, 5.0, 1, "Dip 2.5V 100ms（3.788 V）"), (3.788, 0.1, 1))
        with mock.patch.object(T, "id12_extra", return_value=[(8, "x", 2.4, 0.13, "")]):
            self.assertEqual(RP._bo_case_def(8, 3.3, 1, "Dip 2.5V 100ms"), (2.5, 0.1, 1))   # 舊資料照名稱，不重算
            self.assertEqual(RP._bo_case_def(8, 3.3), (2.4, 0.13, 1))


def _cap(seq, core_v, tid=4, means=None):
    js = {"seq": seq, "arb": {"channels": [{"test_id": tid, "vin": "3.3", "case": 1, "case_label": "x"}]},
          "rail_spec": {"dut": "PJ2", "dir": "up", "rails": {"CORE": {"v": core_v}, "DDRIO": {"v": 1.1}}}}
    if means is not None:
        js["means"] = means
        js.pop("rail_spec")
    return js


class SpecWarnTest(unittest.TestCase):
    T_HEAD = ["序號", "Case", "條件", "觸發", "PC recognition", "Notes"]
    S_HEAD = ["序號", "NVMe 判定", "NVMe 說明", "NVMe 速度", "NVMe 寬度", "輔觸發", "觸發方式"]

    def _col(self, r, name):
        i = {h: k for k, h in enumerate(self.S_HEAD)}.get(name)
        return r[i] if i is not None and i < len(r) else ""

    def test_rail_out_of_spec(self):
        w = RP.spec_warns([_cap(1, 0.78), _cap(2, 0.80)])
        self.assertNotIn("1", w)
        self.assertEqual(len(w["2"]), 1)
        self.assertIn("CORE", w["2"][0])
        self.assertIn("高於 spec", w["2"][0])

    def test_tid10_means(self):
        w = RP.spec_warns([_cap(1, None, 10, {"VIN": 2.9, "CORE": 0.75, "DDRIO": 1.1})])
        self.assertEqual(w, {"1": ["CORE 0.75 V 低於 0.7683–0.7917 V"]})     # VIN 刻意偏離，不比

    def test_pass_becomes_warn(self):
        t = [["1", "01", "a", "OK", "PASS", ""], ["2", "01", "a", "OK", "PASS", ""], ["3", "02", "b", "OK", "FAIL", ""]]
        s = [["1", "OK", "", "5", "4", "Y", "觸發"], ["2", "OK", "", "5", "4", "Y", "觸發"],
             ["3", "掉盤", "", "", "", "Y", "觸發"]]
        caps = [_cap(1, 0.78), _cap(2, 0.80), _cap(3, 0.70)]
        sc = RP.case_summary(self.T_HEAD, t, s, self._col, caps, {"test_id": 4})
        self.assertEqual([r[2] for r in sc["rows"]], ["WARN", "FAIL"])       # FAIL 不會被蓋成 WARN
        self.assertEqual(sc["rows"][0][3], "✓⚠")
        cnt = {lab: k for lab, k, _c in sc["counts"]}
        self.assertEqual(cnt["WARN（AER／SMART／超出 designspec）"], 1)
        att = {h: x for _k, h, x in sc["attention"]}
        self.assertIn("超出 designspec：CORE", att["⚠ Case 01 第 2 輪"])
        self.assertIn("超出 designspec", sc["criteria"])

    def test_in_spec_stays_pass(self):
        t = [["1", "01", "a", "OK", "PASS", ""]]
        s = [["1", "OK", "", "5", "4", "Y", "觸發"]]
        sc = RP.case_summary(self.T_HEAD, t, s, self._col, [_cap(1, 0.78)], {"test_id": 4})
        self.assertEqual(sc["rows"][0][2], "PASS")


if __name__ == "__main__":
    unittest.main()
