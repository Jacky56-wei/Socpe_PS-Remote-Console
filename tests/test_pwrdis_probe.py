# -*- coding: utf-8 -*-
"""0.117（2026-12-10 使用者：「PWRDIS 時候 IBUS 改為勾 PWRDIS IO（CH3）」「PWRDIS 頁面說明探棒通道變動」）
Test ID 13 跑的時候輔 6104B C4 的探棒改勾 PWRDIS IO（N6705 CH3 輸出）→ 名稱 PWRDIS、單位 V、邏輯訊號；
示波器通道名稱跟著改，別的 Test ID 再改回預設。
0.171（12-18 使用者：「6104B 的 CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」）：預設 C4 = VSTR、通道常開、
跑完只改回名稱；C4 刻度看不到該訊號才設（VSTR 26–33 V、PWRDIS 0–High）。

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
        self.assertEqual(RL.NAMES["6104B"], ["VIN", "VBUS", "BUSPG", "VSTR"])   # 0.171：C4 平常 = VSTR，不再量 IBUS
        self.assertEqual(RL.kind("PWRDIS"), "logic")
        self.assertEqual(RL.kind("VSTR"), "rail")
        self.assertNotIn("PWRDIS", RL.UNIT_A)
        self.assertNotIn("VSTR", RL.UNIT_A)
        self.assertEqual(RL.kind("IBUS"), "current")                         # 舊資料照樣當電流
        self.assertLess(RL.name_rank("PWRDIS"), RL.name_rank("BUSPG"))       # 列表排在 C4 那一格附近
        self.assertLess(RL.name_rank("VSTR"), RL.name_rank("IBUS"))
        self.assertLess(RL.name_rank("IBUS"), RL.name_rank("BUSPG"))
        self.assertIn("VSTR", RL.all_names())
        self.assertNotIn("IBUS", RL.all_names())
        self.assertNotIn("PWRDIS", RL.all_names())

    def test_default_rails_with_names(self):
        rows = {(r["model"], r["ch"]): r for r in SQ.default_rails(RL.vnom_for("3.3"), RL.names_for("SV13"))}
        r = rows[("6104B", 4)]
        self.assertEqual((r["name"], r["kind"]), ("PWRDIS", "logic"))
        self.assertAlmostEqual(r["logic_v"], 0.7 * 3.3, places=3)
        self.assertEqual(rows[("6104B", 1)]["name"], "VIN")
        d = {(r["model"], r["ch"]): r for r in SQ.default_rails()}[("6104B", 4)]
        self.assertEqual((d["name"], d["kind"]), ("VSTR", "rail"))

    def test_vstr_nominal_by_dut(self):
        """12-18 使用者：「VSTR 標稱：U.2 28.43 V（FBS 680k／30.1k，範圍 27.50–29.39）、M.2 31.2 V；vnom_for 要跟著 VIN 選」"""
        self.assertAlmostEqual(RL.vnom_for("12")["VSTR"], 28.43, places=2)
        self.assertAlmostEqual(RL.vnom_for("3.3")["VSTR"], 31.2, places=2)
        self.assertAlmostEqual(RL.VNOM["VSTR"], 28.43, places=2)


class _Ln:
    """假的輔 6104B：記錄送出的指令；Cn:TRACE? 照 trace（預設 C4 關著）；Cn:VOLT_DIV?／OFFSET? 照 vdiv／ofs（寫了會記住）"""
    def __init__(self, model="6104B", sim=False, trace=None, vdiv=None, ofs=None, alias=None):
        self.model = model
        self.dev = type("D", (), {"sim": sim})()
        self.sent = []
        self.trace = dict(trace or {1: "ON", 2: "ON", 3: "ON", 4: "OFF"})
        self.vdiv = dict(vdiv or {1: 1.0, 2: 1.0, 3: 1.0, 4: 5.0})
        self.ofs = dict(ofs or {1: -2.0, 2: 1.0, 3: 2.0, 4: -17.0})
        self.alias0 = dict(alias or {1: "VIN", 2: "VBUS", 3: "BUSPG", 4: "VSTR"})   # 連線時寫好的名稱

    def w(self, c):
        self.sent.append(c)
        m = re.fullmatch(r"C(\d):TRACE (ON|OFF)", c)
        if m:
            self.trace[int(m.group(1))] = m.group(2)
        m = re.fullmatch(r"C(\d):(VOLT_DIV|OFFSET) ([-+0-9.eE]+)V", c)
        if m:
            (self.vdiv if m.group(2) == "VOLT_DIV" else self.ofs)[int(m.group(1))] = float(m.group(3))
        m = re.search(r'C(\d)\.Alias = "(.*)"', c)                         # 寫了通道名稱 → 示波器記住
        if m:
            self.alias0[int(m.group(1))] = m.group(2)

    def alias(self, ch):
        return self.alias0.get(ch, "")

    def q(self, c):
        m = re.fullmatch(r"C(\d):TRACE\?", c)
        if m:
            return f"C{m.group(1)}:TRA {self.trace.get(int(m.group(1)), 'ON')}"
        m = re.fullmatch(r"C(\d):(VOLT_DIV|OFFSET)\?", c)
        if m:
            return f"{(self.vdiv if m.group(2) == 'VOLT_DIV' else self.ofs).get(int(m.group(1)), 0.0):g}"
        m = re.fullmatch(r"VBS\? 'return=Len\(app\.Acquisition\.C(\d)\.Alias\)'", c)
        if m:
            return f"VBS {len(self.alias(int(m.group(1))))}"
        if c.startswith("VBS? 'return=app.Acquisition.C"):
            ch = int(re.search(r"C(\d)", c).group(1))
            return f"VBS {self.alias(ch)}"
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
    def test_tid13_rename_then_restore_name_only(self):
        """0.171（12-18 使用者：「只有 Test ID 13 換成 PWRDIS，跑完改回 VSTR」「VSTR 要常開，C4 關著就打開，跑完只改回名稱 VSTR」）"""
        ss = _Ln()
        c13 = _cap("SV13", ss)
        c13._slave_names_apply()
        self.assertTrue(any("C4.Alias" in x and "PWRDIS" in x for x in ss.sent), ss.sent)   # 通道名稱（Alias）
        self.assertTrue(any("C4" in x and "Label" in x and "PWRDIS" in x for x in ss.sent), ss.sent)   # Label
        self.assertIn("C4:TRACE ON", ss.sent)                                    # 關著 → 打開
        self.assertEqual(ss.trace[4], "ON")
        self.assertFalse(any(x.startswith(("C1", "C2", "C3")) or ".C1." in x or ".C2." in x or ".C3." in x
                             for x in ss.sent), ss.sent)                          # 只動 C4
        self.assertEqual(ss.names_set, {4: "PWRDIS"})
        self.assertEqual(ss.trace_forced, {})
        self.assertTrue(any("C4 → PWRDIS" in x and "探棒改勾 PWRDIS IO" in x and "不是 VSTR" in x for x in c13.logs))
        self.assertIn("C4:VOLT_DIV 1V", ss.sent)                                # VSTR 的 5 V/div 看不清楚 PWRDIS → 1 V/div
        self.assertTrue(any("C4 PWRDIS" in x and "2 格高" in x for x in c13.logs), c13.logs)
        ss.sent.clear()
        c13._slave_names_restore()                                               # 整輪跑完（finally）
        self.assertTrue(any("C4.Alias" in x and "VSTR" in x for x in ss.sent), ss.sent)
        self.assertNotIn("C4:TRACE OFF", ss.sent)                                # 0.171：跑完不關
        self.assertEqual(ss.trace[4], "ON")
        self.assertEqual((ss.names_set, ss.trace_forced), ({}, {}))
        self.assertTrue(any("改回預設" in x and "通道照開" in x and "夾回 VSTR" in x for x in c13.logs), c13.logs)
        ss.sent.clear()
        c3 = _cap("SV3", ss)                                                     # 下一個 Test ID：名稱已是預設 → 不改名
        c3._slave_names_apply()
        self.assertFalse(any("Alias" in x for x in ss.sent), ss.sent)
        self.assertIn("C4:VOLT_DIV 5V", ss.sent)                                 # PWRDIS 的 1 V/div 看不到 VSTR → 改回 VSTR 刻度
        self.assertIn("C4:OFFSET -17V", ss.sent)

    def test_stale_ibus_name_renamed(self):
        """12-18 使用者：「要更新UI 接線訊號名」→ 示波器上 C4 還叫 IBUS（0.170 以前寫的）→ 開始時改成 VSTR"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"}, alias={1: "VIN", 2: "VBUS", 3: "BUSPG", 4: "IBUS"})
        c3 = _cap("SV10", ss)
        c3._slave_names_apply()
        self.assertTrue(any("C4.Alias" in x and "VSTR" in x for x in ss.sent), ss.sent)
        self.assertTrue(any("C4" in x and "Label" in x and "VSTR" in x for x in ss.sent), ss.sent)
        self.assertFalse(any(".C1." in x or ".C2." in x or ".C3." in x for x in ss.sent if "Alias =" in x or "LabelsText =" in x))
        self.assertTrue(any("C4 是「IBUS」→ 改成 VSTR" in x for x in c3.logs), c3.logs)
        self.assertEqual(ss.names_set, {})                                      # 是預設名稱 → 不用跑完改回
        ss.sent.clear()
        _cap("SV10", ss)._slave_names_apply()                                    # 已經是 VSTR → 不再寫
        self.assertFalse(any("Alias =" in x for x in ss.sent), ss.sent)

    def test_vstr_always_on(self):
        """其他 Test ID：C4 VSTR 關著 → 打開，跑完也不關（不再「留給其他 Test ID」）"""
        ss = _Ln()
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        self.assertIn("C4:TRACE ON", ss.sent)
        self.assertTrue(any("C4 關著 → 打開給 VSTR" in x and "常開" in x for x in c3.logs), c3.logs)
        c3._slave_names_restore()
        self.assertNotIn("C4:TRACE OFF", ss.sent)
        self.assertEqual(ss.trace[4], "ON")

    def test_vstr_view_set_when_not_visible(self):
        """12-18 使用者：「設定 V/div 與 Offset，要看得到約 28–31 V」→ 原本的刻度（例：IBUS 時代 0.1 V/div）看不到 → 5 V/div、−17 V"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"}, vdiv={4: 0.1}, ofs={4: -0.3})
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        self.assertIn("C4:VOLT_DIV 5V", ss.sent)
        self.assertIn("C4:OFFSET -17V", ss.sent)
        self.assertEqual((ss.vdiv[4], ss.ofs[4]), (5.0, -17.0))
        self.assertTrue(any("C4 VSTR" in x and "看不到 26–33 V" in x for x in c3.logs), c3.logs)

    def test_vstr_view_updates_vhold(self):
        """GUI 記的最後 V/div（vhold）也換成新刻度：不然強制擷取後「還原 V/div」又會把 C4 改回看不到 VSTR 的刻度"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"}, vdiv={4: 0.1}, ofs={4: -0.3})
        c3 = _cap("SV3", ss)
        c3.cfg["vhold"] = {"6104B": [{"ch": 1, "vdiv": 1.0, "offset": -2.0}, {"ch": 4, "vdiv": 0.1, "offset": -0.3}]}
        ev = []
        c3.emit = lambda k, d: ev.append((k, d))
        c3._slave_names_apply()
        h = {r["ch"]: r for r in c3.cfg["vhold"]["6104B"]}
        self.assertEqual((h[4]["vdiv"], h[4]["offset"]), (5.0, -17.0))
        self.assertEqual((h[1]["vdiv"], h[1]["offset"]), (1.0, -2.0))                # 其他通道不動
        self.assertEqual(ev[-1][0], "vdiv")
        self.assertEqual(ev[-1][1]["auto"], [4])

    def test_vstr_view_kept_when_visible(self):
        """使用者自己調的（2 V/div、Offset −29 V：21.8–36.2 V）看得到 28–31 V → 不動"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"}, vdiv={4: 2.0}, ofs={4: -29.0})
        _cap("SV10", ss)._slave_names_apply()
        self.assertFalse(any("VOLT_DIV" in x or "OFFSET" in x for x in ss.sent), ss.sent)

    def test_not_restored_then_next_tid(self):
        """Test ID 13 沒跑到 finally 改回（斷線）→ 下一個 Test ID 開始時名稱改回 VSTR（不關通道）"""
        ss = _Ln()
        _cap("SV13", ss)._slave_names_apply()
        ss.sent.clear()
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        self.assertTrue(any("C4.Alias" in x and "VSTR" in x for x in ss.sent), ss.sent)
        self.assertNotIn("C4:TRACE OFF", ss.sent)
        self.assertEqual((ss.names_set, ss.trace_forced), ({}, {}))
        self.assertTrue(any("改回預設" in x for x in c3.logs))

    def test_old_forced_record_cleared_without_off(self):
        """0.170 以前記的 trace_forced（為了 PWRDIS／IBUS 打開、要關回去）→ 0.171 清掉、不送 TRACE OFF"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"})
        ss.trace_forced = {4: True}
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        self.assertNotIn("C4:TRACE OFF", ss.sent)
        self.assertEqual(ss.trace_forced, {})
        ss.trace_forced = {4: True}
        c3._slave_names_restore()
        self.assertNotIn("C4:TRACE OFF", ss.sent)
        self.assertEqual(ss.trace_forced, {})

    def test_drop_off_traces_keeps_c4(self):
        """打開之後 _drop_off_traces 不會把 C4（PWRDIS／VSTR）當關掉的通道略過"""
        ss = _Ln()
        c13 = _cap("SV13", ss)
        c13._slave_names_apply()
        c13._drop_off_traces()
        self.assertIn((4, "PWRDIS"), c13.cfg["chans"]["6104B"])
        c13._slave_names_restore()
        c3 = _cap("SV3", ss)
        c3._slave_names_apply()
        c3._drop_off_traces()
        self.assertIn((4, "VSTR"), c3.cfg["chans"]["6104B"])
        self.assertFalse(any("關掉的通道這次不讀" in x for x in c3.logs), c3.logs)

    def test_noise7_cal_keeps_c4_scale(self):
        """Test ID 7 空載校正：C4 探棒改夾 ripple board J5 → 刻度不動（名稱還是 VSTR）"""
        ss = _Ln(trace={1: "ON", 2: "ON", 3: "ON", 4: "ON"}, vdiv={4: 0.05}, ofs={4: -3.3})
        c7 = _cap("SV7", ss, {"vin": "3.3", "sup": "2", "cal": "1"})     # ripple board 供電＋空載校正
        c7._noise7 = lambda: True
        c7._slave_names_apply()
        self.assertFalse(any("VOLT_DIV" in x or "OFFSET" in x for x in ss.sent), ss.sent)
        self.assertTrue(any("空載校正" in x and "夾回 VSTR" in x for x in c7.logs), c7.logs)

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

    def test_old_data_with_ibus_still_builds(self):
        """12-18 使用者：「注意：舊擷取資料裡有 IBUS，報告要照樣打得開」"""
        from PIL import Image
        from scope_wave_saver import report as RP
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        old = {"8208HD": RL.NAMES["8208HD"], "6104B": ["VIN", "VBUS", "BUSPG", "IBUS"]}
        js = {"seq": 1, "arb": {"channels": [{"test_id": 12, "case": 7, "case_label": "Dip", "vin": "3.3"}]},
              "channels": {m: [[i + 1, n] for i, n in enumerate(v)] for m, v in old.items()},
              "means": {"VIN": 3.3, "VBUS": 3.29, "BUSPG": 1.8, "IBUS": 0.45},
              "plp": {"pre": {"vin": 3.3, "ibus": 0.45, "p_w": 1.485}},
              "brownout": {"dip": True, "vin_base": 3.3, "vin_low": 2.5, "vbus": {"min": 2.9}, "buspg": {"was_high": True}}}
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-15 21:00:00", "test_id": 12, "arb": {"name": "Test ID 12 · Brownout"}}, f,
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
        self.assertIn("C4　<b>IBUS</b>", html)                                  # 舊資料的名稱照樣列
        self.assertNotIn("VSTR 最低", html)                                      # 舊資料沒有 VSTR → 不會多出 VSTR 欄位


if __name__ == "__main__":
    unittest.main()
