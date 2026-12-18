# -*- coding: utf-8 -*-
"""Test ID 3／5／10／11／12 ARB（arbtpl.TESTIDS）＋「沒觸發也存波形＋Auto scale」（capture 強制擷取）。

2026-11-29 使用者：「這個 Ui tool 定義給 3/5/10/11/12 用即可」「沒觸發也可存波形 +auto scale」
離線：SimScope ＋ SimN6705（示範模式），不接實機。
"""
from __future__ import annotations

import csv
import glob
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("U2_TOOL_DIR", os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool")
_TOOL = os.environ["U2_TOOL_DIR"]
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

try:
    from u2core import arbmodule as AM
    from u2core import vinsv as SV
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False

from scope_wave_saver import arbtpl as T


U2_OLD = {"vin": "12", "SV5": {"v1": "4", "rv1": "9", "step": "0.5"},
          "SV10": {"pct": "80/85/90/95/100/105/110/115/120"}}   # 12-04 前的 U.2 預設（預設改成 M.2 3.3 V 之後，這裡照舊測 U.2）


def _defaults(tpl, **kw):
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    if "vin" in p:
        p["vin"] = U2_OLD["vin"]
    p.update(U2_OLD.get(tpl, {}))
    p.update(kw)
    return p


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class TestIdTemplateTest(unittest.TestCase):
    def test_case_counts(self):
        # 0.116：Test ID 5 多 Case 3 半掉電；Test ID 12 規範 4 個＋5–10（T.ID12_EXTRA）
        want = {"SV3": 2 * len(SV.RAMP_T1_MS), "SV5": 3, "SV10": len(SV.MARGIN), "SV11": 6,
                "SV12": len(SV.ID12_PATTERNS) + len(T.ID12_EXTRA)}
        for tpl, n in want.items():
            self.assertEqual(T.n_sweep(tpl, _defaults(tpl)), n, tpl)

    def test_all_cases_validate(self):
        for tpl in T.TESTIDS:
            p = _defaults(tpl)
            for i in range(T.n_sweep(tpl, p)):
                c = T.build(tpl, p, ch=3, idx=i)
                err, _w = AM.validate(c)
                self.assertEqual(err, [], f"{tpl} case {i + 1}: {err}")
                self.assertEqual(c.channel, 3)

    def test_sv3_same_as_vinsv(self):
        p = _defaults("SV3")
        c = T.build("SV3", p, idx=1)                 # 第 2 個 case = 1.65 ms Ramp down
        ref = SV.ramp_config("down", SV.RAMP_T1_MS[0] / 1000.0, vin=12.0, channel=1)
        self.assertEqual(c.shape, "RAMP")
        self.assertEqual(c.params["RAMP"], ref.params["RAMP"])
        self.assertTrue(c.last_value)                 # 停在最後值：上／下交替時不先跳回 DC
        self.assertEqual(T.n_sweep("SV3", _defaults("SV3", dir="上")), len(SV.RAMP_T1_MS))

    def test_sv10_uses_table_voltages_and_vmax(self):
        p = _defaults("SV10", dwell="0.1s")
        got = [T.build("SV10", p, idx=i).steps[-1][0] for i in range(T.n_sweep("SV10", p))]   # 12-04：steps[0] = 0 V（冷開機）
        self.assertEqual(got, [v for _pct, v in SV.MARGIN])
        self.assertAlmostEqual(T.vmax("SV10", p), 14.4)

    def test_sv11_on_off_t_back_to_vin(self):
        """0.128（12-15「Test ID 11 on-off-on 要回到 dut 供電電壓」）：VIN 停留 → 0 V OFF t → 回到 VIN（保持）"""
        c = T.build("SV11", _defaults("SV11"), idx=4)   # case 5：OFF t 150 ms
        self.assertEqual(c.steps[0][0], 12.0)           # DUT 供電電壓
        self.assertAlmostEqual(c.steps[0][1], 2.0)
        self.assertEqual(c.steps[1][0], 0.0)            # OFF t
        self.assertAlmostEqual(c.steps[1][1], 0.150)
        self.assertEqual(c.steps[2][0], 12.0)           # 回到 DUT 供電電壓
        self.assertEqual(len(c.steps), 3)
        self.assertTrue(c.last_value)
        d = T.describe("SV11", _defaults("SV11"), 4)
        self.assertEqual((d["test_id"], d["case"]), (11, 5))
        self.assertIn("OFF t 150 ms", d["point"])

    def test_sv5_steps_cross_reset_threshold(self):
        p = _defaults("SV5")
        f, r = T.build("SV5", p, idx=0), T.build("SV5", p, idx=1)
        self.assertEqual(f.shape, "STA")
        self.assertEqual((f.p("v0"), f.p("v1"), f.p("n")), (12.0, 4.0, 16))       # 0.5 V／階
        self.assertEqual((r.p("v0"), r.p("v1"), r.p("n")), (0.0, 9.0, 18))
        self.assertAlmostEqual(f.p("t1"), 16 * 0.02)
        # 結束電壓要越過 resetprofile 的 H→L／L→H 門檻
        from u2core import resetprofile as RP
        self.assertLess(f.p("v1"), float(RP.PARAMS["U2"]["Reset H→L min (V)"]))
        self.assertGreater(r.p("v1"), float(RP.PARAMS["U2"]["Reset L→H max (V)"]))

    def test_sv12_patterns(self):
        p = _defaults("SV12", pat="2")
        self.assertEqual(T.n_sweep("SV12", p), 1)
        c = T.build("SV12", p)
        self.assertAlmostEqual(min(s[0] for s in c.steps), 6.0)
        with self.assertRaises(ValueError):
            T.n_sweep("SV12", _defaults("SV12", pat="11"))                # 0.116：1–10 有，11 沒有

    def test_sv12_extra_cases(self):
        """0.116（12-10「Brown out 預計 10 個 test case」照建議）：case 5–10 的 dip 電壓／停留，3.3 V 板照寫、12 V 板照比例"""
        p = _defaults("SV12", vin="3.3", pat="5/6/7/8/9/10")
        want = [(5, 3.0, 0.1), (6, 2.8, 0.1), (7, 2.5, 0.003), (8, 2.5, 0.1), (9, 2.5, 0.3), (10, 0.5, 0.01)]
        self.assertEqual(T.n_sweep("SV12", p), 6)
        for i, (no, lo, hold) in enumerate(want):
            c = T.build("SV12", p, idx=i)
            self.assertTrue(c.steps[0][3].startswith(f"id12|{no}|"), c.steps[0][3])
            self.assertAlmostEqual(min(s[0] for s in c.steps), lo)
            h = [s for s in c.steps if str(s[3]).startswith("hold")]
            self.assertEqual(len(h), 1)
            self.assertAlmostEqual(h[0][1], hold)
            self.assertAlmostEqual(c.steps[-1][0], 3.3)                   # 回到標稱
            self.assertEqual(AM.validate(c)[0], [])
        # 0.117（12-10「Brown out 也要針對 SGM PLP spec 做調整」「記得要調整給 EQ1 U.2 用」）：U.2 照 SGM41664／R3150 門檻另一組
        p12 = _defaults("SV12", pat="5/6/7/8/9/10")
        want12 = [(5, 10.8, 0.1, "Shallow dip 10.8V 100ms"), (6, 8.5, 0.1, "Critical dip 8.5V 100ms"),
                  (7, 7.5, 0.003, "Dip 7.5V 3ms"), (8, 7.5, 0.01, "Dip 7.5V 10ms"), (9, 7.5, 0.3, "Dip 7.5V 300ms"),
                  (10, 1.8, 0.01, "Deep dip 1.8V 10ms")]
        rows = T.tid_cases("SV12", p12)
        self.assertEqual([r["label"] for r in rows], [w[3] for w in want12])
        for i, (no, lo, hold, _lab) in enumerate(want12):
            c = T.build("SV12", p12, idx=i)
            self.assertAlmostEqual(min(s[0] for s in c.steps), lo)
            self.assertAlmostEqual(next(s[1] for s in c.steps if str(s[3]).startswith("hold")), hold)
            self.assertAlmostEqual(c.steps[-1][0], 12.0)
            self.assertEqual(AM.validate(c)[0], [])
        self.assertIn("SGM41664", rows[0]["point"])
        self.assertEqual([r["label"] for r in T.tid_cases("SV12", p)][:2], ["Shallow dip 3.0V 100ms", "Critical dip 2.8V 100ms"])
        c5 = T.build("SV12", _defaults("SV12", vin="5", pat="7"))         # 非標稱（M.2 板 5 V）→ 照 M.2 表比例
        self.assertAlmostEqual(min(s[0] for s in c5.steps), round(2.5 * 5 / 3.3, 4))
        self.assertEqual(T.FIELDS["SV12"][1][2], "1/2/3/4/5/6/7/8/9/10")   # 預設跑 10 個

    def test_ff_params(self):
        """0.117（12-10「增加 U2／M2 選單…VIN 電壓要對應不同 form factor」「U2 reset 電壓要改？margin 也是」）"""
        m2, u2 = T.ff_params("M2"), T.ff_params("U2")
        self.assertEqual({k: v["vin"] for k, v in m2.items()}, {k: "3.3" for k in T.TESTIDS})
        self.assertEqual({k: v["vin"] for k, v in u2.items()}, {k: "12" for k in T.TESTIDS})
        self.assertEqual({k: u2["SV5"][k] for k in ("v1", "rv1", "step", "hlo", "hstep")},
                         {"v1": "4", "rv1": "9", "step": "0.5", "hlo": "7.5", "hstep": "0.1"})      # All in Test resetprofile U2
        self.assertEqual({k: m2["SV5"][k] for k in ("v1", "rv1", "step", "hlo", "hstep")},
                         {"v1": "2.3", "rv1": "3.3", "step": "0.1", "hlo": "2.6", "hstep": "0.02"})
        self.assertEqual(u2["SV10"]["pct"], "80/85/90/95/100/105/110/115/120")
        self.assertEqual(m2["SV10"]["pct"], "90/92.5/95/100/105/107.5/110")
        lv = [x["label"] for x in T.tid_cases("SV10", dict(_defaults("SV10"), **u2["SV10"]))]
        self.assertEqual(lv[0], "80 % = 9.6 V")
        self.assertEqual(lv[-1], "120 % = 14.4 V")
        c3 = T.build("SV5", dict(_defaults("SV5"), **u2["SV5"]), idx=2)     # U.2 半掉電 12 → 7.5 → 12 V、0.1 V／階
        self.assertAlmostEqual(min(s[0] for s in c3.steps), 7.5)
        self.assertEqual(sum(1 for s in c3.steps if s[3] == "down"), 45)
        self.assertEqual(T.ff_of_vin("3.3"), "M2")
        self.assertEqual(T.ff_of_vin("12"), "U2")
        with self.assertRaises(ValueError):
            T.ff_params("U3")

    def test_sv5_half_power_down(self):
        """0.116（12-10「Reset（來自 MP5519）也用半掉電方式去試 release 和 reset 觸發電壓」）：Case 3 = 3.3 → 2.6 V 每階 20 mV、
        底部停 1 s、再往上回 3.3 V，每階 20 ms；第一點註記 half|"""
        p = _defaults("SV5", vin="3.3", v1="2.3", rv1="3.3", step="0.1")
        c = T.build("SV5", p, idx=2)
        st = c.steps
        self.assertTrue(st[0][3].startswith("half|"))
        lv = [s[0] for s in st]
        self.assertAlmostEqual(min(lv), 2.6)
        self.assertEqual(sum(1 for s in st if s[3] == "down"), 35)
        self.assertEqual(sum(1 for s in st if s[3] == "up"), 35)
        self.assertAlmostEqual(next(s[1] for s in st if str(s[3]).startswith("hold")), 1.0)
        self.assertTrue(all(abs(s[1] - 0.02) < 1e-12 for s in st if s[3] in ("down", "up")))
        self.assertAlmostEqual(lv[-1], 3.3)
        self.assertEqual(AM.validate(c)[0], [])
        # 12 V 板（U.2 預設底部 2.6 V）→ 步階自動放大，點數 ≤ 511
        c12 = T.build("SV5", _defaults("SV5"), idx=2)
        self.assertLessEqual(len(c12.steps), T.HALF_PTS_MAX)
        self.assertEqual(AM.validate(c12)[0], [])

    def test_m2_vin(self):
        c = T.build("SV10", _defaults("SV10", vin="3.3"), idx=0)
        self.assertAlmostEqual(c.steps[-1][0], 3.3 * 0.8)
        c = T.build("SV12", _defaults("SV12", vin="3.3"), idx=0)
        self.assertAlmostEqual(min(s[0] for s in c.steps), 1.65)


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class ForcedCaptureTest(unittest.TestCase):
    """示範模式整段跑：SimBus ＋ 兩台 SimScope ＋ SimN6705 → Capture"""

    def _run(self, tpl, p, force=True, plan=None, slope=None):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        bus = SimBus(seed=1)
        links = {}
        for role, m in (("master", "8208HD"), ("slave", "6104B")):
            links[role] = Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        base = tempfile.mkdtemp()
        n = T.n_sweep(tpl, p)
        chans = {"8208HD": [(i + 1, nm) for i, nm in enumerate(["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"])],
                 "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "VSTR")]}
        cfg = dict(count=n, trig_timeout_s=0, base=base, prefix="t", chans=chans, fmt={"png": False, "trc": False, "csv": True,
                   "npz": False, "pm": False}, pm={}, rails=None, seq_on=True, legend="", trig={"src": "C8", "level": 0.9,
                   "slope": slope or T.TID_SLOPE[tpl]}, trig_text="", nvme={}, force_on_miss=force, autoscale_on_miss=force,
                   autoscale=plan or {"6104B": [{"ch": 1, "vmax": 14.4}], "8208HD": [{"ch": 1, "vmax": 0.84}]},
                   arb={"chans": [{"ch": 3, "label": "VIN 12V", "tpl": tpl, "p": p, "keep_v": 12.0}], "sweep_mode": "each",
                        "nsweep": n, "end": "off"})
        logs = []
        self._ev = []
        cap = Capture(links, cfg, log=logs.append, psu=psu, emit=lambda k, d: self._ev.append((k, d)))
        cap.start()
        cap.th.join(timeout=120)
        self.assertFalse(cap.running, "擷取沒結束")
        for ln in list(links.values()) + [psu]:
            try:
                ln.close()
            except Exception:  # noqa: BLE001
                pass
        return cap, logs

    def _rows(self, cap, name):
        with open(os.path.join(cap.run_dir, name), encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def test_sv11_vin_on_width(self):
        """12-10 使用者：「測試 test id 11 要有 vin 的 on 波形時間 p」→ 每次擷取 P 量測多一列 VIN WID（0.129 起 WIDN = OFF 時間）"""
        p = _defaults("SV11", t="150")
        cap, logs = self._run("SV11", p)
        rows = self._rows(cap, "P量測整理.csv")
        wid = [r for r in rows if r["參數"] == "WIDN"]
        self.assertTrue(wid, [r["參數"] for r in rows][:12])
        self.assertTrue(all(r["示波器"] == "6104B" and r["訊號"] == "VIN" and r["P"] == "P7" for r in wid), wid[:1])
        self.assertTrue(any("VIN OFF 時間" in x for x in logs), logs[-8:])

    def test_sv10_no_trigger_forced_and_saved(self):
        p = _defaults("SV10", pct="90/110", dwell="0.05s")
        cap, logs = self._run("SV10", p, slope="NEG")      # 12-04 起 Test ID 10 冷開機 RSTn ↑；用 ↓ 造「沒觸發」
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual([r["Case"] for r in rows], ["1", "2"])
        self.assertTrue(all(r["觸發"] == "未觸發 → 強制擷取" for r in rows))
        self.assertTrue(all(r["Test ID"] == "Test ID 10" for r in rows))
        self.assertTrue(all(r["PC recognition"] == "N/A" for r in rows))
        summ = self._rows(cap, "summary.csv")
        self.assertEqual([r["觸發方式"] for r in summ], ["未觸發 → 強制擷取"] * 2)
        # 波形有存（強制擷取）
        self.assertEqual(len(glob.glob(os.path.join(cap.run_dir, "000*_*", "*_輔_6104B_C1_VIN.csv"))), 2)
        # 0.099：波形檔／實圖檔名帶 TID／Case／Loop
        names = sorted(os.path.basename(x) for x in glob.glob(os.path.join(cap.run_dir, "000*_*", "*")))
        self.assertIn("0001_TID10_Case01_Loop1_輔_6104B_C1_VIN.csv", names)
        self.assertIn("0002_TID10_Case02_Loop1_輔_6104B_C1_VIN.csv", names)
        self.assertTrue(any(n.startswith("0001_TID10_Case01_Loop1_主_") and n.endswith("_實圖.png") for n in names), names)
        self.assertIn("0001_TID10_Case01_Loop1_畫面_上下.png", names)               # 波形圖片也帶
        self.assertIn("0002_TID10_Case02_Loop1_波形_合併.png", names)
        self.assertIn("0001_info.json", names)                                            # csv／json 照舊
        self.assertTrue(any("Auto scale" in x for x in logs), logs[-5:])
        # Auto scale 調完讀回 V/div → emit("vdiv") 帶回 GUI ③ 通道表
        # 12-07「label 錯位」起：只放大削頂的通道、0 V 位置不動（輔 VIN 12 V 在 1 V/div 削頂）
        vd = [d for k, d in self._ev if k == "vdiv"]
        self.assertTrue(vd and "6104B" in {d["model"] for d in vd})
        c1 = [r for d in vd if d["model"] == "6104B" for r in d["rows"] if r["ch"] == 1]
        self.assertGreaterEqual(c1[-1]["vdiv"] * 3.6, 14.4)
        self.assertAlmostEqual(c1[-1]["offset"], 0.0, places=6)
        self.assertTrue(any("FRTR" in x for x in logs))

    def test_force_off_keeps_old_behavior(self):
        p = _defaults("SV10", pct="90", dwell="0.05s")
        cap, logs = self._run("SV10", p, force=False, slope="NEG")
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual(rows[0]["觸發"], "未觸發（沒存波形）")
        self.assertEqual(glob.glob(os.path.join(cap.run_dir, "000*_*")), [])
        self.assertFalse(any("Auto scale" in x for x in logs))

    def test_sv11_slave_vin_trigger_no_na_rows(self):
        """0.128：輔 VIN ↓ 自己觸發（OFF 那一刻）；case 編號 = OFF t 順序，不再補舊表 case 7–10 的 N/A 列"""
        p = _defaults("SV11", t="10", on0="0.2s")
        cap, logs = self._run("SV11", p)
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual([r["Case"] for r in rows], ["1"])
        self.assertIn("OFF t 10 ms", rows[0]["Point"])
        self.assertTrue(rows[0]["觸發"].startswith("輔 VIN ↓ 觸發"), rows[0]["觸發"])
        self.assertTrue(any("Test ID 11：輔 6104B 改用 C1 VIN 下降" in x for x in logs), logs[-12:])

if __name__ == "__main__":
    unittest.main()
