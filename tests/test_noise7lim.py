# -*- coding: utf-8 -*-
"""Test ID 7 加大找極限（0.182，12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」）
跑法：U2_TOOL_DIR=…/Autotest_tool python -m pytest tests/test_noise7lim.py"""
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import noise7 as NZ  # noqa: E402
from scope_wave_saver import noise7lim as LM  # noqa: E402

try:
    NZ._SV()
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = False


def _p(**kw):
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV7"]}
    p.update(dict(vin="3.3", sup="2"), **kw)
    return p


OK = {"result": "OK", "found": 1, "link": "32.0 GT/s x4", "drives": [{"dev": "/dev/nvme0n1", "link": "32.0 GT/s x4"}]}
DROP = {"result": "掉盤", "found": 0, "link": "", "detail": "rescan 認不到", "drives": []}


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）")
class LimitTest(unittest.TestCase):
    def _run(self, freq="10K", gain=0.5, drop_at=None, err_at=None, perf=10200.0, nv0=OK, mean=3.33, wl_ok=True, live_at=None, raise_out=None,
             sat=None, load=None, dies=False, **kw):
        """假的 DUT：VIN 注入成分 = gain × T3AFG；drop_at：VIN 到這個 mVpp 以上 link 就掉。
        sat：待機時板子拉不下來，注入最多這麼多 mVpp、多出來的把 VIN 平均往上推（12-18 實測）；load：讀寫中的 VIN 平均（V）；
        dies：讀寫停留中 fio 自己停掉。流程同 run_case：第一級補償 → run → 回 (res, 送過的 T3AFG V, log)"""
        p = _p(freq=freq, **dict(dict(lim_s="0"), **kw))
        case = NZ.tid_cases(p)[0]
        f, sent, logs, wl = case["freq_hz"], [], [], {"on": False, "n": 0, "off_v": [], "pk": 0.0}
        fg = SimpleNamespace(call=lambda fn: fn(SimpleNamespace(program=lambda _f, v: sent.append(v), output=lambda _on: None)))
        st = {"p": p, "vin": 3.3, "rb": True, "wl": p.get("wl") != "0", "live_bad": ""}

        def vin_mv():
            v = sent[-1] * gain * 1e3
            return v if wl["on"] or not sat else min(v, sat)

        def vin_dc():
            up = 0 if wl["on"] or not sat else max(0.0, sent[-1] * gain * 1e3 - sat) * 1.3e-3
            return (load if load and wl["on"] else mean) + up
        cap = SimpleNamespace(fg=fg, log=logs.append, stop_evt=threading.Event(), _nv=SimpleNamespace(enabled=True), kicks=[])
        cap._nvme_kick = lambda seq, why, d: cap.kicks.append(why)
        cap._nvme_collect = lambda seq, prog, gate=True: dict(DROP if drop_at and vin_mv() >= drop_at else OK)

        def shot(_c, _s, _ch, _n):
            t = np.arange(20000) / (f * 400)
            if live_at and vin_mv() >= live_at:
                st["live_bad"] = "容量變 0"
            m = vin_dc() if not (raise_out and wl["on"] and vin_mv() >= raise_out) else 2.9
            wl["pk"] = max(wl["pk"], vin_mv() if wl["on"] else 0.0)
            wl["shots"] = wl.get("shots", 0) + 1
            if dies and wl["on"] and vin_mv() > 110:
                wl["on"] = False                                             # 這次還量得到，下一次就沒在讀寫了
                return t, vin_dc() + sent[-1] * gain / 2 * np.sin(2 * np.pi * f * t)
            return t, m + vin_mv() / 2e3 * np.sin(2 * np.pi * f * t)

        def begin(_c):
            wl["on"], wl["n"], wl["pk"] = wl_ok, wl["n"] + 1, 0.0
            return object(), wl_ok, "" if wl_ok else "沒有可寫的碟"

        def stop(_h, err=None):
            wl["off_v"].append(sent[-1])
            wl["on"] = False
            if err_at and wl["pk"] >= err_at:
                err.append("讀寫錯誤 EIO")
            return {"read": perf, "write": None}, "fio JSON"
        sent.append(case["vpp_v"] / NZ.gain(p))
        res = {"case": 7, "freq_hz": f, "freq_label": case["freq_label"], "fg_out_v": sent[-1]}
        with mock.patch.object(NZ, "COMP_SETTLE_S", 0), mock.patch.object(NZ, "WARMUP_S", 0), mock.patch.object(NZ, "_cal_shot", shot), \
                mock.patch.object(NZ, "wl_begin", begin), mock.patch.object(NZ, "wl_stop", stop), mock.patch.object(LM, "HOLD_CHK_S", 0.05):
            NZ.compensate(cap, st, case, res, lambda *a, **k: None, 1, "x")
            res["vin_inj_mv"] = vin_mv()
            self.first = sent[-1]
            LM.run(cap, st, case, res, nv0, lambda *a, **k: None, 1, "x")
        self.assertFalse(wl["on"])                                           # 每一級的 fio 都有停
        self.assertTrue(all(abs(v - self.first) < 1e-3 for v in wl["off_v"]), wl["off_v"])      # 停 fio 之前 T3AFG 已降回第一級
        if wl_ok and st["wl"]:
            self.assertAlmostEqual(sent[-1], self.first, delta=1e-3)
        self.wl_n, self.st, self.cap = wl["n"], st, cap
        return res, sent, logs

    def test_levels(self):
        self.assertEqual(LM.levels(_p())[:3], [50.0, 75.0, 100.0])            # 預設第一級 50
        self.assertEqual(LM.levels(_p(lim_mv="120mVpp, 50、80")), [50.0, 80.0, 120.0])
        for kw in (dict(sup="1"), dict(comp="0"), dict(comp="2"), dict(cal="1"), dict(lim_mv=""), dict(vin="12")):
            self.assertEqual(LM.levels(_p(**kw)), [], kw)
        self.assertEqual(LM.levels(_p(fg_mv="80"))[:2], [80.0, 100.0])        # 有手填 T3AFG Vpp → 從它開始
        self.assertEqual((LM.secs(_p()), LM.secs(_p(lim_s=""))), (30.0, 30.0))

    def test_first_level_is_target_for_all(self):
        cs = {c["freq_label"]: c for c in NZ.tid_cases(_p())}
        for k in ("1K", "100K", "150K", "20M"):
            self.assertAlmostEqual(cs[k]["vpp_v"], 0.05)
        cs = {c["freq_label"]: c for c in NZ.tid_cases(_p(lim_mv=""))}        # 清空 → 照 0.181 的 120／50
        self.assertEqual([round(cs[k]["vpp_v"] * 1e3) for k in ("1K", "150K")], [120, 50])
        self.assertEqual(NZ.tid_cases(_p(vin="12", sup="1"))[1]["src"], "n6705")      # U.2 不受影響
        self.assertIn("找極限", NZ.freq_line(_p()))
        self.assertIn("50 mVpp", NZ.freq_line(_p()))
        self.assertNotIn("找極限", NZ.freq_line(_p(lim_mv="")))

    def test_drive_drops_above_target(self):
        """150 mVpp 掉碟、目標 120 → 極限記 120、不判 FAIL；掉了就不再加大"""
        res, sent, logs = self._run(drop_at=145)
        L = res["limit"]
        self.assertEqual((L["end"], [x["target_mv"] for x in L["steps"]]), (LM.DRIVE, [75, 100, 120, 150]))
        self.assertAlmostEqual(L["ok_mv"], 120, delta=4)
        self.assertAlmostEqual(L["bad_mv"], 150, delta=5)
        self.assertLess(max(sent) * 500, 156)
        self.assertEqual(LM.verdict(res)[0], "")
        self.assertIn("最後正常 12", LM.verdict(res)[1])
        self.assertEqual(LM.cycle(res, "FAIL", "link reset 後認到")[0], NZ.NA)   # 關 noise 後要救 = 加大造成的，不算第一級
        self.assertTrue(any("找極限" in x for x in logs))

    def test_drive_drops_within_target_is_fail(self):
        res, _s, _l = self._run(drop_at=95)
        self.assertIn("加大到 100 mVpp", LM.verdict(res)[0])
        res, _s, _l = self._run(freq="150K", drop_at=95)                      # 100 kHz 以上目標 50 → 100 才掉不算 FAIL
        self.assertEqual(LM.verdict(res)[0], "")
        self.assertEqual(LM.spec_text(res["limit"]), "有到 50")

    def test_equipment_limit(self):
        """T3AFG 2 Vpp 打不上去：實際到多少就測多少，寫「設備先到頂」，不能寫成碟的極限"""
        res, sent, _l = self._run(freq="47K", gain=0.04)                      # 2 Vpp → 80 mVpp
        L = res["limit"]
        self.assertEqual(L["end"], LM.EQUIP)
        self.assertLessEqual(max(sent), NZ.COMP_MAX_V + 1e-9)
        self.assertAlmostEqual(L["ok_mv"], 80, delta=1)
        self.assertEqual([x["target_mv"] for x in L["steps"]], [75, 100])
        self.assertIn("設備先到頂", LM.text(L))
        self.assertEqual(LM.spec_text(L), "設備打不到 120")
        self.assertEqual(LM.verdict(res)[0], "")

    def test_equipment_limit_at_first_level(self):
        res, _s, _l = self._run(freq="1M", gain=0.002)                        # 12-18 實測：2 Vpp 只有 4 mVpp
        self.assertEqual((res["limit"]["end"], res["limit"]["steps"], self.wl_n), (LM.EQUIP, [], 0))
        self.assertAlmostEqual(res["limit"]["ok_mv"], 4, delta=0.5)

    def test_vin_window_kept(self):
        """低頻打得上去 → 停在 VIN 保護範圍：讀寫中 −10 %～+5 %，每一級量到的都沒超出"""
        res, sent, _l = self._run(freq="1K", gain=0.5, load=3.14, lim_mv="50/100/200/300/400")
        L = res["limit"]
        self.assertEqual(L["end"], LM.EQUIP)
        self.assertIn("3.3 V", L["why"])
        self.assertTrue(all(x["vin"][0] >= 2.97 - 1e-3 and x["vin"][1] <= 3.465 + 1e-3 for x in L["steps"]), L["steps"])
        self.assertAlmostEqual(L["ok_mv"], 335, delta=12)

    def test_real_board_idle_saturates(self):
        """12-17／12-18 實測：47K 待機最多 67 mVpp，讀寫中同一個 T3AFG 打得到 115 → 加大要在讀寫中調，不能停在待機的上限"""
        res, sent, _l = self._run(freq="47K", gain=0.117, sat=67, load=3.14)
        L = res["limit"]
        self.assertEqual([x["target_mv"] for x in L["steps"]], [75, 100, 120, 150, 200, 250])
        self.assertTrue(all(x["wl"] for x in L["steps"]))
        self.assertEqual((L["end"], LM.spec_text(L)), (LM.EQUIP, "有到 120"))
        self.assertAlmostEqual(L["ok_mv"], 234, delta=5)                     # 2 Vpp × 0.117
        self.assertIn("2 Vpp", L["why"])
        x120 = next(x for x in L["steps"] if x["target_mv"] == 120)
        self.assertAlmostEqual(x120["out_v"], 1.03, delta=0.04)
        res, _s, _l = self._run(freq="47K", gain=0.117, sat=67, load=3.14, wl="0")     # 不跑 Workload → 只能待機調，停在待機上限
        self.assertEqual(res["limit"]["end"], LM.EQUIP)
        self.assertLess(res["limit"]["ok_mv"], 70)

    def test_base_idle_stop_does_not_end(self):
        """100K 待機補不到 50（停在 VIN +5 %）→ 讀寫中還是要繼續加大"""
        res, _s, _l = self._run(freq="100K", gain=0.047, sat=40, load=3.14, mean=3.40)
        self.assertTrue(res["comp"]["stop"])
        L = res["limit"]
        self.assertGreaterEqual(len(L["steps"]), 1)
        self.assertAlmostEqual(L["ok_mv"], 94, delta=3)

    def test_fio_dies_lowers_noise(self):
        """停留中 fio 自己停了 → VIN 被推高 → T3AFG 馬上降回第一級，算設備，不算碟過關"""
        res, sent, _l = self._run(freq="47K", gain=0.117, sat=67, load=3.14, dies=True, lim_s="0.3", lim_mv="50/100/200")
        L = res["limit"]
        self.assertEqual(L["end"], LM.EQUIP)
        self.assertLess(L["ok_mv"], 130)

    def test_vin_mean_out_under_workload(self):
        """Workload 時板子帶不動（VIN 平均掉出 −10 %）→ 停在這個頻點，算設備，不算碟、不中斷整輪"""
        res, _s, _l = self._run(raise_out=95)
        self.assertEqual(res["limit"]["end"], LM.EQUIP)
        self.assertAlmostEqual(res["limit"]["ok_mv"], 75, delta=3)

    def test_fio_error_and_live_drop(self):
        res, _s, _l = self._run(err_at=195)
        self.assertEqual((res["limit"]["end"], res["limit"]["bad_tgt"]), (LM.DRIVE, 200))
        self.assertIn("EIO", res["limit"]["why"])
        res, _s, _l = self._run(live_at=140)                                  # 加大途中就掉
        self.assertEqual(res["limit"]["end"], LM.DRIVE)
        self.assertAlmostEqual(res["limit"]["ok_mv"], 120, delta=4)
        self.assertEqual(LM.cycle(res, "FAIL", "要重開主機")[0], NZ.NA)

    def test_done_and_drop_after_off(self):
        res, _s, _l = self._run(lim_mv="50/75/100")
        self.assertEqual(res["limit"]["end"], LM.DONE)
        self.assertEqual(LM.cycle(res, "PASS", "認到"), ("PASS", "認到"))
        rec, note = LM.cycle(res, "FAIL", "link reset 後認到")               # 最後一級關 noise 後才認不到 → 那一級不算過
        self.assertEqual((rec, res["limit"]["end"], res["limit"]["bad_tgt"]), (NZ.NA, LM.DRIVE, 100))
        self.assertAlmostEqual(res["limit"]["ok_mv"], 75, delta=3)
        self.assertIn("加大到 100", note)
        self.assertIn("加大到 100", LM.verdict(res)[0])                      # 100 在目標 120 以內 → FAIL

    def test_first_level_bad_or_unknown(self):
        res, sent, _l = self._run(nv0=DROP)
        self.assertEqual((res["limit"]["end"], self.wl_n, sent[-1]), (LM.DRIVE, 0, self.first))      # 第一級就掉 → 不加大
        self.assertEqual(LM.verdict(res)[0], "")                              # 由原本的 link 判定寫 FAIL，不重複
        self.assertEqual(LM.cycle(res, "FAIL", "n"), ("FAIL", "n"))
        res, _s, _l = self._run(nv0=None)                                     # 沒認碟 → 不知道碟好不好，不能加大
        self.assertEqual((res["limit"]["end"], self.wl_n), (LM.ENV, 0))
        res, _s, _l = self._run(wl_ok=False)
        self.assertEqual(res["limit"]["end"], LM.ENV)
        self.assertNotIn("極限：", LM.text(res["limit"]))

    def test_fio_error_parse(self):
        self.assertEqual(NZ.fio_error('{"jobs":[{"error" : 5}]}'), "讀寫錯誤 EIO")
        self.assertEqual(NZ.fio_error('{"jobs":[{"error" : 0}]}'), "")
        self.assertEqual(NZ.fio_error('{"jobs":[{"error" : 4}]}'), "")        # SIGINT 停 fio 不是碟的錯
        self.assertEqual(NZ.fio_error(None), "")

    def test_report(self):
        import json
        rs = [json.loads(json.dumps(NZ._jsonable(self._run(**kw)[0]))) for kw in (dict(drop_at=145), dict(freq="47K", gain=0.04), dict(freq="1M", gain=0.002))]
        for i, r in enumerate(rs):
            r["case"] = i + 7
        t = LM.tables(rs)
        self.assertEqual(len(t), 2)
        self.assertEqual([r[3] for r in t[0][2]], ["碟的極限", "設備先到頂", "設備先到頂"])
        self.assertEqual(len(t[1][2]), 4 + 2)
        for _t, h, rows, _o in t:
            self.assertTrue(all(len(r) == len(h) for r in rows))
        self.assertTrue(t[1][2][3][-1].startswith("碟的極限："))
        self.assertEqual(LM.tables([{"case": 1}]), [])
        c = LM.conclusion(rs)
        self.assertTrue(c[0].startswith("找到碟極限的頻點：10K"), c)
        self.assertIn("2 點", c[1])
        self.assertIn("極限 12", LM.key(rs[:1]))
        self.assertIn("碟至少承受 80", LM.key(rs[1:2]))
        caps = [{"noise7": dict(r, inj_target_mv=50.0)} for r in rs]
        self.assertIn("先 50 mVpp 完整測試", NZ.tgt_note(caps))
        self.assertIn("還沒有 Dell MRD", NZ.tgt_note(caps))

    def test_run_case_order(self):
        """第一級效能先讀完 → 才加大 → finally 關 noise → 才認碟（會救）"""
        import inspect
        src = inspect.getsource(NZ.run_case)
        pos = [src.index(x) for x in ("_nvme_collect(seq, prog, gate=False)", "LM.run(cap", "_inject_off(cap, st", "after = cap._nvme_collect(seq, prog)", "LM.cycle(res")]
        self.assertEqual(pos, sorted(pos))
        self.assertLess(src.rindex("wl_end()", 0, pos[1]), pos[1])


if __name__ == "__main__":
    unittest.main()
