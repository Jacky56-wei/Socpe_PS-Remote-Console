# -*- coding: utf-8 -*-
"""2026-12-07 使用者：「Ramp 也可以等同 Test ID 10 抓圖方式，不過有 ramp up／ramp down，這也要有 VIN slew rate」
「Ramp up ＋ 8CH on waveform；Ramp down ＋ 8CH off waveform」「PLP 有放電時間，每次 PC on/off 時間要大於 3~5 秒」"""
import os
import sys
import threading
import time
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver.figs import slew_rate  # noqa: E402


def _ramp(t1, up=True, v=3.3, n=4000, span=None, t0=None):
    span = span or 2.5 * t1
    t = np.linspace(-span / 2, span / 2, n)
    t0 = -t1 / 2 if t0 is None else t0
    frac = np.clip((t - t0) / t1, 0, 1)
    y = v * (frac if up else 1 - frac)
    return t, y


class SlewRate(unittest.TestCase):
    def test_up(self):
        t, y = _ramp(0.01)                                   # 3.3 V / 10 ms = 0.33 V/ms
        r = slew_rate(t, y)
        self.assertAlmostEqual(r["VIN"], 0.33, delta=0.01)
        self.assertAlmostEqual(r["t1090_ms"], 8.0, delta=0.1)
        self.assertAlmostEqual(r["t0100_ms"], 10.0, delta=0.15)       # 0.118：換算 0–100 %，跟設定 t1 10 ms 直接比

    def test_down_negative(self):
        t, y = _ramp(1.0, up=False)
        r = slew_rate(t, y)
        self.assertAlmostEqual(r["VIN"], -0.0033, delta=0.0002)

    def test_ramp_not_in_window(self):
        t, y = _ramp(1.0, span=0.2, t0=-0.9)                 # 畫面只看到中間一段
        self.assertIn("why", slew_rate(t, y, full=3.3))

    def test_flat(self):
        self.assertIn("why", slew_rate(np.linspace(0, 1, 1000), np.full(1000, 3.3)))


class RampTimebase(unittest.TestCase):
    def test_short_ramp_keeps_user(self):
        self.assertEqual(C.ramp_timebase(0.00165, False, 0.01, 0.06), (0.01, 0.06))
        self.assertEqual(C.ramp_timebase(0.00165, True, 0.01, 0.06, 0.05), (0.01, 0.06))   # 觸發前 110 ms 夠包 PLP 50 ms

    def test_up_checks_pre_trigger_not_only_tdiv(self):
        """12-10：Test ID 10 標準時基改觸發點第 3 格（前 150 ms）後接著跑 Test ID 3 → T/div 0.05 夠，觸發前卻包不住 99／165 ms 的 ramp"""
        for t1 in (0.099, 0.165, 0.33, 1.65, 5.0):
            for td0, dl0 in ((0.05, -0.1), (0.05, 0.2), (0.05, 0.15), (0.05, -0.035), (0.01, 0.06)):
                td, dl = C.ramp_timebase(t1, False, td0, dl0)
                pre = (5 + dl / td) * td
                self.assertGreaterEqual(pre, 1.25 * t1 - 1e-9, (t1, td0, dl0, td, dl))
                self.assertGreaterEqual(td, td0)
        self.assertEqual(C.ramp_timebase(0.165, False, 0.05, -0.1), (0.05, 0.125))     # 同 T/div、觸發點移到第 7.5 格
        self.assertEqual(C.ramp_timebase(0.0033, False, 0.05, -0.1), (0.05, -0.1))     # 短 ramp：觸發前 150 ms 夠 → 照用

    def test_long_ramp_fits_up(self):
        for t1 in (0.1, 1.0, 5.0):
            td, dl = C.ramp_timebase(t1, False, 0.01, 0.06)
            self.assertLessEqual(t1 / td, 7.0 + 1e-9)                # 整段 ramp ≤ 7 格
            self.assertAlmostEqual(5 + dl / td, 7.5)
            self.assertIn(round(td / 10 ** np.floor(np.log10(td)), 6), (1.0, 2.0, 5.0))

    def test_down_covers_plp_hold(self):
        """12-07 實機：Ramp down 觸發（RSTn ↓）在 VIN 掉到 0 之後 ≥ 96 ms → 觸發前要包住 t1 ＋ PLP 撐住時間"""
        for t1 in (0.00165, 0.1, 5.0):
            for hold in (0.1, 0.5, 2.0):
                td, dl = C.ramp_timebase(t1, True, 0.02, -0.0036, hold)
                pre = (5 + dl / td) * td
                self.assertGreaterEqual(pre, 1.3 * (t1 + hold) - 1e-9)
                self.assertAlmostEqual(5 + dl / td, 9.0)
        # 使用者時基觸發前已經夠長 → 照用
        self.assertEqual(C.ramp_timebase(0.00165, True, 0.5, 2.0, 0.1), (0.5, 2.0))

    def test_snap(self):
        self.assertEqual(C._snap125(0.17), 0.2)
        self.assertEqual(C._snap125(0.2), 0.2)
        self.assertEqual(C._snap125(0.6), 1.0)


def _sv3_cap(t1_list="1.65/1000", dirs="上+下"):
    cap = C.Capture.__new__(C.Capture)
    p = {k: v for k, _lb, v, *_r in T.FIELDS["SV3"]} if hasattr(T, "FIELDS") else {}
    p.update({"vin": "3.3", "t1": t1_list, "dir": dirs})
    ns = T.n_sweep("SV3", p)
    cap.cfg = {"arb": {"chans": [{"tpl": "SV3", "p": p, "ch": 1, "label": "VIN"}], "sweep_mode": "each", "cases": []}}
    return cap, p, ns


class CasePowersOff(unittest.TestCase):
    def test_up_down(self):
        cap, p, ns = _sv3_cap()
        labs = [c["label"] for c in T.tid_cases("SV3", p)]
        self.assertEqual(len(labs), ns)
        for seq in range(1, ns + 1):
            lab = labs[seq - 1]
            self.assertEqual(cap._case_powers_off(seq), "down" in lab.lower(), lab)
            t1 = cap._ramp_t1(seq)
            self.assertIsNotNone(t1, lab)

    def test_not_ramp(self):
        cap = C.Capture.__new__(C.Capture)
        cap.cfg = {"arb": {"chans": [{"tpl": "SV10", "p": {"vin": "3.3"}, "ch": 1}], "sweep_mode": "each", "cases": []}}
        self.assertIsNone(cap._ramp_t1(1))


class CaseTimebase(unittest.TestCase):
    def _cap(self):
        cap, p, ns = _sv3_cap("1.65/1000")
        sent = {"slave": [], "master": []}

        class L:
            def __init__(self, role, model, td, dl):
                self.role, self.model, self.td, self.dl = role, model, td, dl

            def w(self, c):
                sent[self.role].append(c)
                if c.startswith("TIME_DIV "):
                    self.td = float(c.split()[1])
                if c.startswith("TRIG_DELAY "):
                    self.dl = float(c.split()[1])

            def q(self, c):
                return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")
        cap.links = {"slave": L("slave", "6104B", 0.01, 0.0), "master": L("master", "8208HD", 0.01, 0.0)}
        cap._plp_hold = 0.1
        cap._pm_slots = {"8208HD": [{"p": 1, "param": "MEAN", "where": "scope", "ch1": 1}],
                         "6104B": [{"p": 1, "param": "MEAN", "where": "scope", "ch1": 1}]}
        cap.log = lambda *_a: None
        labs = [c["label"] for c in T.tid_cases("SV3", p)]
        return cap, sent, labs

    def test_long_ramp_then_restore(self):
        cap, sent, labs = self._cap()
        seq = next(i + 1 for i, lb in enumerate(labs) if "1000" in lb and "down" in lb.lower())
        cap._case_timebase(seq)
        # 12-08：觸發前 1.3 ×（1 s ＋ PLP 0.1 s）＝ 1.43 s ＋ 穩態 0.8 格、觸發後 1.3 × VBUS 放電 2 s（猜）＝ 2.6 s
        # → 0.5 s/div、觸發點第 4 格
        self.assertIn("TIME_DIV 0.5", sent["slave"])
        self.assertIn("TRIG_DELAY -0.5", sent["slave"])
        # 輔 Mean 在 VIN 開始掉之前（觸發前 1.15 ×（t1 ＋ PLP）＝ 1.265 s ＝ 2.53 格 → 第 1.47 格前 0.3 格）
        g = [float(c.split("=")[1].strip(" '")) for c in sent["slave"] if "GateStop" in c]
        self.assertTrue(g and g[-1] <= 4.0 - 1.1 / 0.5)
        self.assertFalse(any(c.startswith("TIME_DIV") for c in sent["master"]))   # 主（8 CH）照使用者時基
        # 下電 → Mean 在觸發前
        g = [c for c in sent["master"] if "GateStart" in c]
        self.assertTrue(g and float(g[-1].split("=")[1].strip(" '")) < 5)
        cap._restore_timebase()
        self.assertEqual(sent["slave"][-2:], ["TIME_DIV 0.01", "TRIG_DELAY 0"])

    def test_short_up_no_change(self):
        cap, sent, labs = self._cap()
        seq = next(i + 1 for i, lb in enumerate(labs) if "1.65" in lb and "up" in lb.lower())
        cap._case_timebase(seq)
        self.assertFalse(any(c.startswith("TIME_DIV") or c.startswith("TRIG_DELAY") for c in sent["slave"]))
        self.assertFalse(sent["master"])                     # 上電 Gate 跟開跑時一樣 → 不重送
        cap._restore_timebase()
        self.assertFalse(sent["slave"])


class PlpLearn(unittest.TestCase):
    def _cap(self):
        cap = C.Capture.__new__(C.Capture)
        logs = []
        cap.log = logs.append
        return cap, logs

    def test_measured(self):
        cap, logs = self._cap()
        t = np.linspace(-0.5, 0.5, 20001)
        y = np.where(t < -0.3, 3.3, np.where(t < -0.29, 3.3 * (-0.29 - t) / 0.01, 0.0))   # 10 ms 下降，-290 ms 到 0
        r = slew_rate(t, y, full=3.3)
        self.assertLess(r["VIN"], 0)
        h = cap._plp_learn(2, (t, y), r)
        self.assertAlmostEqual(h, 291, delta=2)
        self.assertAlmostEqual(cap._plp_hold, 0.291, delta=0.002)

    def test_flat_zero_doubles(self):
        cap, logs = self._cap()
        t = np.linspace(-0.0964, 0.1036, 1000)
        cap._plp_learn(2, (t, np.full(1000, 0.02)), None)
        self.assertGreaterEqual(cap._plp_hold, 2 * 0.0964)
        self.assertGreaterEqual(cap._plp_hold, 2 * C.PLP_HOLD_GUESS_S)
        self.assertTrue(any("PLP" in s for s in logs))


class ReportDownPlp(unittest.TestCase):
    def test_down_not_fail(self):
        import html as H
        from scope_wave_saver import report as R

        def it(seq, pg):
            return {"seq": seq, "means": {"VIN": 3.3, "BUSPG": pg}, "img": None, "how": "", "nv": "", "link": ""}
        g = [("Case 1 t1 1.65 ms Ramp up", "up", 3.3, [it(1, 3.3)]),
             ("Case 2 t1 1.65 ms Ramp down", "down", 3.3, [it(2, 0.0)])]
        out = R._result_html(g, H.escape, lambda p: p, "Test ID 3", "3.3", "")
        self.assertIn("<td>—（下電）</td>", out)
        self.assertNotIn("Fail", out)


class RampWaveGrid(unittest.TestCase):
    def test_t1_rows_up_down_side_by_side(self):
        import html as H
        from scope_wave_saver import report as R

        def it(seq, lab):
            return {"seq": seq, "label": lab, "img": f"/x/{seq}.png", "how": "主觸發", "nv": "OK" if "up" in lab else ""}
        ramp = {0.00165 * 1e3: {"up": [it(1, "t1 1.65 ms Ramp up")], "down": [it(2, "t1 1.65 ms Ramp down")]},
                165.0: {"up": [it(3, "t1 165 ms Ramp up")], "down": []}}
        out = R._ramp_wave_grid(ramp, H.escape, lambda p: p)
        self.assertIn("<th>Power On（Ramp up）</th><th>Power Off（Ramp down）</th>", out)
        self.assertLess(out.index("t1 1.65 ms"), out.index("t1 165 ms"))
        row = out[out.index("t1 1.65 ms"):out.index("t1 165 ms")]
        self.assertLess(row.index("/x/1.png"), row.index("/x/2.png"))         # 同一列：up 在左、down 在右
        self.assertIn("沒有這個 case", out[out.index("t1 165 ms"):])


class DownRecordOnly(unittest.TestCase):
    """12-08 使用者：「Ramp down 不判 fail 只記錄」→ 模擬跑 t1 1.65 ms up＋down：TestID_結果 down 列判定「記錄」，
    報告總判定不被 down 拉成 FAIL、down 列不會被當 N/A 拿掉"""
    def test_sim_run(self):
        import csv
        import glob
        import tempfile
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        from scope_wave_saver import report as R
        bus = SimBus(seed=4)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        base = tempfile.mkdtemp()
        cfg = dict(count=2, trig_timeout_s=0, base=base, prefix="T3",
                   chans={"8208HD": [(1, "CORE"), (8, "RSTn")], "6104B": [(1, "VIN"), (3, "BUSPG")]},
                   units={}, fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "EITHER"}, trig_text="",
                   nvme={"on": True, "sim": True, "host": "sim", "auto": True, "settle_s": "0.1", "timeout_s": "1",
                         "retries": "0", "wait_s": 0.1, "gate": False, "sim_seq": "ok"},
                   force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
                   arb={"chans": [{"ch": 1, "label": "CH1", "tpl": "SV3", "p": {"vin": "3.3", "t1": "1.65", "dir": "上+下"}}],
                        "sweep_mode": "each", "nsweep": 2, "cases": [], "end": "off", "off_s": 0.2},
                   # 0.117：GUI 主執行緒畫好的接線圖（這裡用小 SVG 代替）→ 存進資料夾、報告「測試環境照片」第一張
                   wiring_svg="<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'><text>TID3 wiring</text></svg>",
                   wiring={"page": "Dual Scope ＋ N6705 · Test ID 3 Voltage ramp（依本輪設定自動產生）",
                           "when": "2026-12-10 21:00:00", "sim": True})
        cap = C.Capture(links, cfg, log=lambda *_: None, psu=psu)
        cap.start()
        cap.th.join(timeout=300)
        for ln in list(links.values()) + [psu]:
            ln.close()
        run = glob.glob(os.path.join(base, "*", "TestID_結果.csv"))[0]
        rows = list(csv.reader(open(run, encoding="utf-8-sig")))[1:]
        self.assertEqual([r[6] for r in rows], ["PASS", "記錄"])
        self.assertIn("不判", rows[1][7])
        html = open(R.build(os.path.dirname(run)), encoding="utf-8").read()
        # 12-08：一頁式總結改「Test case 結果」表（All in Test §0.313）→ Ramp down 那列寫「記錄」；舊版 All in Test → 關鍵量測「只記錄 1」
        self.assertTrue("只記錄 1" in html or "<td>t1 1.65 ms Ramp down</td><td>記錄</td>" in html)
        self.assertIn("只記錄（Ramp down 下電，不判）", html)
        self.assertNotIn(">FAIL<", html)
        # 0.117：每次擷取存 PJ2 rail 實測點（VIN 3.3 V = PJ2），報告多 PJ2 rail 穩態電壓 實測／spec 表
        # （模擬器的主畫面只有 RSTn ↑ 前後一小段、CORE 一開始就高 → 沒有開始時間，上電時序表在 test_pj2_rail_compare 驗）
        import json as _json
        infos = [_json.load(open(p, encoding="utf-8")) for p in glob.glob(os.path.join(os.path.dirname(run), "*", "*_info.json"))]
        self.assertEqual(sorted((j.get("rail_spec") or {}).get("dir") for j in infos), ["down", "up"])
        up = next(j for j in infos if j["rail_spec"]["dir"] == "up")
        self.assertIn("v", up["rail_spec"]["rails"]["CORE"])
        self.assertIn("PJ2 rail 穩態電壓 實測／spec", html)
        # 0.118（12-11「Ramp 打出來跟量測有差異 正常嗎」「所以要取 0-100？」）：上電那次存換算 0–100 % 與設定 t1 的差
        sl = up.get("slew") or {}
        if sl.get("t1090_ms") is not None:
            self.assertAlmostEqual(sl["t0100_ms"], sl["t1090_ms"] / 0.8, places=3)
            self.assertEqual(sl["t1_ms"], 1.65)
            self.assertIn("t1_dev_pct", sl)
            self.assertIn("VIN 0–100 % 換算 (ms)", html)
            self.assertIn("VIN 0–100 % 換算", html)
        # 0.117（12-10「每個 Test ID 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」）
        rd = os.path.dirname(run)
        self.assertTrue(os.path.isfile(os.path.join(rd, "接線圖.svg")))
        ri = _json.load(open(os.path.join(rd, "run_info.json"), encoding="utf-8"))
        self.assertEqual(ri["wiring"]["when"], "2026-12-10 21:00:00")
        self.assertIn("接線確認圖（Dual Scope ＋ N6705 · Test ID 3 Voltage ramp（依本輪設定自動產生）", html)
        self.assertIn("data:image/svg+xml;base64,", html)
        self.assertIn("未提供測試環境照片", html)                            # 沒加實拍照片 → 照舊占位框


class PlpHold(unittest.TestCase):
    def test_default_5s(self):
        self.assertGreaterEqual(C.OFF_S_DEF, 5.0)

    def test_after_ramp_down_waits_remaining(self):
        """上一個 case 停在 0 V（Ramp down）→ 0 V 要停滿 off_s 才下一個 Ramp up"""
        cap, p, ns = _sv3_cap()
        cap.cfg["arb"]["off_s"] = 0.3
        cap.stop_evt = threading.Event()
        logs = []
        cap.log = logs.append
        cap._arb_end = {1: 0.0}
        cap._arb_off_t = {1: time.monotonic() - 0.1}
        up = next(i + 1 for i, c in enumerate(T.tid_cases("SV3", p)) if "up" in c["label"].lower())
        x = cap.cfg["arb"]["chans"][0]
        _i, cfg = cap._arb_build(up, x)
        t0 = time.monotonic()
        cap._pre_discharge(up, x, cfg)
        self.assertGreaterEqual(time.monotonic() - t0, 0.15)
        self.assertTrue(any("PLP" in s for s in logs))


if __name__ == "__main__":
    unittest.main()
