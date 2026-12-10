# -*- coding: utf-8 -*-
"""0.116（2026-12-10 使用者）：
- 「Test ID 10 margin 有幾個 PLP UVLO 會讓 BUSPG H to L，這段時間要記錄長度」→ test_wavecheck.py
- 「brown out 要記錄 vbus 掉電後回來上升斜率和彈到最低的電壓、反彈回來數值，同時也要記錄 buspg 行為」
  「假如有開 PLP rebuck mode，可直接恢復供電就不會重開 PLP」「Brown out 預計 10 個 test case」（照建議）
  → wavecheck.brownout、capture._brownout、輔用 VIN ↓ 自己觸發（選「不加線，各自觸發」）、報告關鍵實測
- 「Reset（來自 MP5519）量測，也用半掉電方式去試 release 和 reset 觸發電壓。並記錄拉 high 觸發電壓，和拉 low 觸發電壓」
  → Test ID 5 Case 3、wavecheck.trips、capture._trip_volts

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_brownout_reset.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import wavecheck as WC  # noqa: E402

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"
T = np.linspace(-0.05, 0.45, 200001)
VIN = np.interp(T, [-1, 0, 0.001, 0.004, 0.005, 1], [3.3, 3.3, 2.5, 2.5, 3.3, 3.3])          # 3 ms dip 到 2.5 V
# QPOR = 01：VBUS 先掉到 2.70（最低）→ PLP buck 拉回 2.95（反彈）→ 撐到 0.2 s 放完 → 垮到 0.3 V → e-fuse 接回 → 3.29 V
VB_RESTART = np.interp(T, [-1, 0, 0.0008, 0.0015, 0.002, 0.2, 0.22, 0.222, 0.2235, 1],
                       [3.29, 3.29, 2.85, 2.7, 2.95, 2.95, 0.3, 0.3, 3.29, 3.29])
PG_RESTART = np.where((T > 0.0009) & (T < 0.23), 0.0, 3.3)
# rebuck（QPOR = 00）：VIN 一回來 VBUS 就接回 3.29 V
VB_REBUCK = np.interp(T, [-1, 0, 0.0008, 0.0015, 0.002, 0.0045, 0.0055, 1], [3.29, 3.29, 2.85, 2.7, 2.95, 2.95, 3.29, 3.29])
PG_REBUCK = np.where((T > 0.0009) & (T < 0.006), 0.0, 3.3)


class BrownoutAnalysisTest(unittest.TestCase):
    def test_restart_after_plp(self):
        r = WC.brownout(T, VIN, VB_RESTART, PG_RESTART)
        self.assertTrue(r["dip"])
        self.assertAlmostEqual(r["vin_low"], 2.5, delta=0.01)
        self.assertAlmostEqual(r["dip_ms"], 4.0, delta=0.1)
        vb = r["vbus"]
        self.assertAlmostEqual(vb["min"], 2.70, delta=0.01)                 # 彈到最低
        self.assertAlmostEqual(vb["rebound"], 2.95, delta=0.01)             # 反彈回來
        self.assertAlmostEqual(vb["low_all"], 0.3, delta=0.01)              # PLP 放完垮掉
        self.assertAlmostEqual(vb["rise_vpms"], 2.0, delta=0.1)             # 0.3 → 3.29 V 1.5 ms
        self.assertGreater(vb["rise_lag_ms"], 200)                          # VIN 回來 200 ms 後才接回（PLP 重開）
        pg = r["buspg"]
        self.assertTrue(pg["fell"] and pg["back"])
        self.assertAlmostEqual(pg["fall_ms"], 0.8, delta=0.2)
        self.assertAlmostEqual(pg["low_ms"], 229, delta=1)

    def test_rebuck_direct_recovery(self):
        r = WC.brownout(T, VIN, VB_REBUCK, PG_REBUCK)
        vb = r["vbus"]
        self.assertAlmostEqual(vb["min"], 2.70, delta=0.01)
        self.assertAlmostEqual(vb["rebound"], 2.95, delta=0.01)
        self.assertAlmostEqual(vb["rise_from"], 2.95, delta=0.01)           # 從 PLP 撐住的準位直接接回
        self.assertAlmostEqual(vb["rise_vpms"], 0.34, delta=0.03)
        self.assertLess(vb["rise_lag_ms"], 2)                                # VIN 一回來就接回
        self.assertAlmostEqual(r["buspg"]["low_ms"], 5.1, delta=0.3)

    def test_shallow_no_plp(self):
        v = np.interp(T, [-1, 0, 0.001, 0.101, 0.102, 1], [3.3, 3.3, 3.0, 3.0, 3.3, 3.3])
        r = WC.brownout(T, v, v - 0.01, np.full_like(T, 3.3))
        self.assertIsNone(r["vbus"]["rebound"])                              # 跟著 VIN 掉、沒有反彈
        self.assertAlmostEqual(r["vbus"]["min"], 2.99, delta=0.01)
        self.assertFalse(r["buspg"]["fell"])                                  # BUSPG 一直 H

    def test_no_dip_and_noise(self):
        self.assertFalse(WC.brownout(T, np.full_like(T, 3.3) + 0.01 * np.sin(T * 1e4), None, None)["dip"])
        rng = np.random.default_rng(1)
        r = WC.brownout(T, VIN + rng.normal(0, 0.01, T.size), VB_REBUCK + rng.normal(0, 0.01, T.size), None)
        self.assertAlmostEqual(r["vbus"]["min"], 2.70, delta=0.03)
        self.assertAlmostEqual(r["vbus"]["rebound"], 2.95, delta=0.03)
        self.assertIsNone(WC.brownout(T[:5], VIN[:5]))

    def test_cycles_counted(self):
        pts_t, pts_v = [-1.0], [3.3]
        for k in range(10):                                                   # 3 ms dip ×10，間隔 7 ms
            t0 = k * 0.012
            pts_t += [t0, t0 + 0.001, t0 + 0.004, t0 + 0.005]
            pts_v += [3.3, 1.65, 1.65, 3.3]
        pts_t.append(1.0)
        pts_v.append(3.3)
        r = WC.brownout(T, np.interp(T, pts_t, pts_v))
        self.assertEqual(r["dips"], 10)
        self.assertAlmostEqual(r["vin_low"], 1.65, delta=0.01)


def _stair():
    """3.3 → 2.6 V 每階 20 mV／20 ms、底部停 1 s、再往上；BUSPG 在 < 2.82 V 那一階拉低、> 3.05 V 那一階拉高"""
    pts_t, pts_v, tt = [-0.5, 0.0], [3.3, 3.3], 0.0
    for k in range(1, 36):
        vv = round(3.3 - 0.02 * k, 3)
        pts_t += [tt + 1e-6, tt + 0.02]
        pts_v += [vv, vv]
        tt += 0.02
    pts_t += [tt + 1e-6, tt + 1.0]
    pts_v += [2.6, 2.6]
    tt += 1.0
    for k in range(1, 36):
        vv = round(2.6 + 0.02 * k, 3)
        pts_t += [tt + 1e-6, tt + 0.02]
        pts_v += [vv, vv]
        tt += 0.02
    pts_t.append(tt + 2)
    pts_v.append(3.3)
    ts = np.linspace(-0.5, tt + 0.5, 300001)
    vs = np.interp(ts, pts_t, pts_v)
    i_f = int(np.argmax(vs < 2.82 - 1e-9))
    i_r = i_f + int(np.argmax(vs[i_f:] > 3.05))
    pg = np.full_like(ts, 3.3)
    pg[i_f + 3:i_r + 3] = 0.0                                                # 比 VIN 那一階晚一點點翻
    rst = np.full_like(ts, 1.8)
    j_f = int(np.argmax(ts > ts[i_f] + 0.18))                                # PLP 撐住約 180 ms 才 reset
    j_r = int(np.argmax(ts > ts[i_r] + 0.03))
    rst[j_f:j_r] = 0.0
    return ts, vs, pg, rst


def _stair_vbus(ts, vs, pg, rst):
    """0.119：PJ2 半掉電時的 VBUS。e-fuse 導通時 VBUS = VIN − 20 mV；BUSPG 拉低（PLP 接手）後 VBUS 撐在 2.91 V，
    VSTR 放完以 ~1 V/ms 垮掉、剛好在 RSTn ↓ 那一刻過 2.5 V（RT5147 AVIN UVLO）；VIN 回到 2.62 V 以上 e-fuse 重新接上"""
    vb = vs - 0.02
    i_f = int(np.argmax(pg < 1.0))
    j_f = int(np.argmax(rst < 0.9))
    t_x = ts[j_f]                                                            # RSTn ↓ 那一刻 VBUS = 2.5 V
    hold = (ts >= ts[i_f]) & (ts < t_x - 0.41e-3)
    vb[hold] = 2.91
    dec = ts >= t_x - 0.41e-3
    vb[dec] = np.clip(2.5 - (ts[dec] - t_x) * 1000.0, 0.0, None)
    k_up = int(np.argmax((ts > t_x) & (vs >= 2.62 - 1e-9)))
    vb[k_up:] = vs[k_up:] - 0.02
    return vb


class TripVoltageTest(unittest.TestCase):
    def test_half_power_down(self):
        ts, vs, pg, _rst = _stair()
        r = WC.trips(ts, pg, ts, vs)
        self.assertTrue(r["was_high"])
        self.assertAlmostEqual(r["fall_v"], 2.80, delta=0.005)               # 讓它拉 low 的那一階
        self.assertAlmostEqual(r["rise_v"], 3.06, delta=0.005)               # 讓它拉 high 的那一階
        self.assertAlmostEqual(r["hyst_v"], 0.26, delta=0.01)

    def test_rising_only(self):
        ts = np.linspace(0, 1, 100001)
        vs = np.clip(ts * 3.3, 0, 3.3)
        sig = np.where(vs > 2.0, 1.8, 0.0)
        r = WC.trips(ts, sig, ts, vs)
        self.assertFalse(r["was_high"])
        self.assertNotIn("fall_v", r)                                         # 先 L → H 再沒有拉低：只記拉 high
        self.assertAlmostEqual(r["rise_v"], 2.0, delta=0.01)                  # 0.116：從 L 開始也要記拉 high（Rising 階梯）


class _Ln:
    def __init__(self, model, sim=True):
        self.model = model
        self.dev = type("D", (), {"sim": sim})()
        self.sent = []

    def w(self, c):
        self.sent.append(c)

    def q(self, c):
        return "EDGE,SR,EX10,HT,OFF" if c == "TRIG_SELECT?" else "0"


def _cap(tpl, p=None):
    from scope_wave_saver import capture as C
    cap = C.Capture.__new__(C.Capture)
    cap.links = {"master": _Ln("8208HD"), "slave": _Ln("6104B")}
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p or {"vin": "3.3"}, "ch": 1}]},
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")], "8208HD": [(8, "RSTn")]},
               "units": {"6104B": {4: "A"}}}
    cap._arb_on = lambda: True
    cap.logs = []
    cap.log = cap.logs.append
    return cap


class CaptureHooksTest(unittest.TestCase):
    def _waves(self, vb, pg):
        return {("6104B", 1): (T, VIN), ("6104B", 2): (T, vb), ("6104B", 3): (T, pg), ("6104B", 4): (T, np.zeros_like(T))}

    def test_brownout_reset(self):
        cap = _cap("SV12")
        cap._m_reset = True
        r = cap._brownout(7, self._waves(VB_RESTART, PG_RESTART), True)
        self.assertEqual(r["verdict"], "PLP 重開（DUT reset）")
        txt = "\n".join(cap.logs)
        self.assertIn("第 7 次 VBUS：最低 2.70", txt)
        self.assertIn("反彈到 2.95", txt)
        self.assertIn("全程最低 0.30", txt)
        self.assertIn("回升 1.99", txt)
        self.assertIn("第 7 次 BUSPG：dip 後", txt)
        self.assertIsNone(_cap("SV10")._brownout(7, self._waves(VB_RESTART, PG_RESTART), True))   # 只有 Test ID 12

    def test_brownout_rebuck_and_no_dip(self):
        cap = _cap("SV12")
        cap._m_reset = False
        r = cap._brownout(7, self._waves(VB_REBUCK, PG_REBUCK), True)
        self.assertEqual(r["verdict"], "直接回復（PLP 沒重開，rebuck）")
        w = self._waves(VB_REBUCK, PG_REBUCK)
        w[("6104B", 1)] = (T, np.full_like(T, 3.3))
        r = cap._brownout(8, w, True)
        self.assertFalse(r["dip"])
        self.assertTrue(any("輔畫面內沒有 VIN dip" in x for x in cap.logs))

    def test_trip_volts_with_design_ref(self):
        ts, vs, pg, rst = _stair()
        cap = _cap("SV5")
        w = {("6104B", 1): (ts, vs), ("6104B", 3): (ts, pg), ("8208HD", 8): (ts, rst)}
        r = cap._trip_volts(3, w, True)
        self.assertAlmostEqual(r["BUSPG"]["fall_v"], 2.80, delta=0.005)
        self.assertAlmostEqual(r["BUSPG"]["rise_v"], 3.06, delta=0.005)
        self.assertIn("RSTn", r)
        txt = "\n".join(cap.logs)
        self.assertIn("第 3 次 BUSPG（MP5519 PG）：拉 low 觸發 VIN 2.800 V（設計 VBUS_DET", txt)
        self.assertIn("拉 high 觸發 VIN 3.060 V（設計 release", txt)
        self.assertIn("遲滯 260 mV", txt)
        self.assertIsNone(_cap("SV12")._trip_volts(3, w, True))

    def test_trip_volts_pj2_rstn_on_vbus(self):
        """0.119（12-11「Reset 量測 eq1 是跟著 vbus」）：PJ2 也記 RSTn 轉態那一刻的 VBUS（RT5147 AVIN 接 VBUS）；
        PLP 撐 180 ms 才 reset → 那一刻 VIN 還在 2.62 V（> UVLO max），VBUS 才是 2.5 V；PJ2 不量 release delay"""
        ts, vs, pg, rst = _stair()
        vb = _stair_vbus(ts, vs, pg, rst)
        cap = _cap("SV5")
        w = {("6104B", 1): (ts, vs), ("6104B", 2): (ts, vb), ("6104B", 3): (ts, pg), ("8208HD", 8): (ts, rst)}
        r = cap._trip_volts(3, w, True)
        rs = r["RSTn"]
        self.assertAlmostEqual(rs["fall_v"], 2.62, delta=0.005)
        self.assertAlmostEqual(rs["fall_vbus"], 2.5, delta=0.05)
        self.assertGreater(rs["rise_vbus"], 2.725)
        self.assertNotIn("rise_delay_ms", rs)
        txt = "\n".join(cap.logs)
        self.assertIn("拉 low 時 VBUS 2.", txt)
        self.assertIn("（RT5147 AVIN UVLO ↓ 2.4–2.6 V）", txt)
        self.assertNotIn("設計 delay", txt)
        from scope_wave_saver import report as RP
        js = {"seq": 3, "trips": r, "arb": {"channels": [{"test_id": 5, "case": 3, "case_label": "半掉電", "vin": "3.3",
                                                         "step": "0.02", "cyc": "1"}]}}
        tb, _kp = RP.reset_trip_table([js])
        got = {x[0]: x for x in tb[2]}
        self.assertEqual(got["RSTn 拉 low（VBUS）"][5], "✓ 在 spec 內（1/1）")
        self.assertNotIn("RSTn 拉 low", got)

    def test_slave_self_trigger_and_restore(self):
        cap = _cap("SV12")
        ss = _Ln("6104B", sim=False)
        cap.links["slave"] = ss
        self.assertEqual(cap._slave_self_trig(), (1, 3.135))                 # VIN 標稱 95 %
        cap._apply_slave_trig(ss)
        self.assertEqual(ss.sent[:3], ["TRIG_SELECT EDGE,SR,C1,HT,OFF", "C1:TRIG_LEVEL 3.135", "C1:TRIG_SLOPE NEG"])
        self.assertTrue(any("改用 C1 VIN 下降 3.135 V 自己觸發" in x for x in cap.logs))
        ss.sent.clear()
        cap._restore_slave_sync(ss)                                          # 跑完改回 EX10
        self.assertIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ss.sent)
        self.assertIsNone(getattr(cap, "_slave_own", None))
        cap10 = _cap("SV10")
        cap10.links["slave"] = ss
        ss.sent.clear()
        cap10._apply_slave_trig(ss)                                          # 其他 Test ID 不動輔觸發
        self.assertEqual(ss.sent, [])


class Tid12FlowTest(unittest.TestCase):
    """模擬示波器：Test ID 12 主 RSTn 沒觸發（DUT 沒 reset）、輔用 VIN ↓ 抓到 → 不重跑 ARB、主強制擷取、照存"""
    def test_no_reset_no_retry(self):
        from scope_wave_saver import capture as C
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        orig = C.wait_trig
        n = {"m": 0}

        def fake(link, tmo, stop_evt=None):
            if getattr(link, "model", "") == "8208HD":
                n["m"] += 1
                if n["m"] == 1:
                    return False                                              # ARB 跑完主 RSTn 沒觸發（DUT 沒 reset）
                return orig(link, tmo, stop_evt)                              # 之後 FRTR 強制擷取照模擬器
            orig(link, min(tmo, 0.5), stop_evt)
            return True                                                       # 輔 VIN ↓ 抓到
        C.wait_trig = fake
        self.addCleanup(lambda: setattr(C, "wait_trig", orig))
        bus = SimBus(seed=4)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            assert ln.wait_up(timeout=10)
        cfg = dict(count=1, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="bo",
                   chans={"8208HD": [(i + 1, n) for i, n in enumerate(["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"])],
                          "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")]},
                   units={"6104B": {4: "A"}}, fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "NEG"}, trig_text="", force_on_miss=True,
                   autoscale_on_miss=False, autoscale={}, html=False,
                   arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV12", "p": {"vin": "3.3", "pat": "7", "cyc": "10"}}],
                        "sweep_mode": "each", "nsweep": 1, "cases": [], "end": "off", "off_s": 0.1})
        logs = []
        cap = C.Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=120)
        for ln in list(links.values()) + [psu]:
            ln.close()
        txt = "\n".join(logs)
        self.assertEqual(cap.done, 1, txt[-1500:])
        self.assertEqual(sum("N6705 ARB 啟動" in x for x in logs), 1, txt[-1500:])   # 不重跑 ARB
        self.assertFalse(any("重新 arm 再跑一次" in x for x in logs))
        self.assertIn("主 RSTn 沒觸發 = DUT 沒 reset", txt)
        self.assertIn("改用 C1 VIN 下降 3.135 V 自己觸發", txt)
        self.assertIn("輔 VIN ↓ 觸發；主 沒觸發（DUT 沒 reset）→ 強制擷取", cap._trig_how)
        self.assertIsNone(getattr(cap, "_slave_own", None))                  # 跑完改回 EX10（模擬模式不送指令）


class ReportKeyTest(unittest.TestCase):
    def _sc(self, tid, caps):
        from scope_wave_saver import report as RP
        t_head = ["序號", "Case", "條件", "觸發", "PC recognition", "Notes"]
        s_head = ["序號", "NVMe 判定", "NVMe 說明", "觸發方式"]

        def col(r, name):
            i = {h: k for k, h in enumerate(s_head)}.get(name)
            return r[i] if i is not None and i < len(r) else ""
        t_rows = [[str(c["seq"]), "07", "Dip 2.5V 3ms", "OK", "PASS", ""] for c in caps]
        s_rows = [[str(c["seq"]), "OK", "", "觸發"] for c in caps]
        return RP.case_summary(t_head, t_rows, s_rows, col, caps, {"test_id": tid})

    def test_tid12_key(self):
        bo = [WC.brownout(T, VIN, VB_RESTART, PG_RESTART), WC.brownout(T, VIN, VB_RESTART, PG_RESTART)]
        for b in bo:
            b["verdict"] = "PLP 重開（DUT reset）"
        sc = self._sc(12, [{"seq": 1, "brownout": bo[0]}, {"seq": 2, "brownout": bo[1]}])
        k = sc["rows"][0][5]
        self.assertIn("VBUS 最低 2.70 V→反彈 2.95 V", k)
        self.assertIn("回升 2 V/ms", k)
        self.assertIn("BUSPG L 229 ms", k)
        self.assertIn("PLP 重開（DUT reset）", k)
        self.assertIn("rebuck", sc["criteria"])

    def test_tid5_key(self):
        ts, vs, pg, rst = _stair()
        tr = {"BUSPG": WC.trips(ts, pg, ts, vs), "RSTn": WC.trips(ts, rst, ts, vs)}
        sc = self._sc(5, [{"seq": 1, "trips": tr}])
        self.assertIn("BUSPG ↓ 2.800 V／↑ 3.060 V", sc["rows"][0][5])
        self.assertIn("RSTn ↓", sc["rows"][0][5])                                # 舊資料沒有 VBUS → 照列 VIN
        self.assertIn("半掉電", sc["criteria"])
        self.assertIn("RSTn 由 Reset IC 看 VBUS", sc["criteria"])
        tr["RSTn"] = dict(tr["RSTn"], fall_vbus=2.512, rise_vbus=3.06)          # 0.119：有 VBUS → RSTn 列 VBUS（標明）
        k = self._sc(5, [{"seq": 1, "trips": tr}])["rows"][0][5]
        self.assertIn("RSTn（VBUS） ↓ 2.512 V／↑ 3.060 V", k)
        self.assertIn("BUSPG ↓ 2.800 V", k)


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class ParamFieldsGuiTest(unittest.TestCase):
    """Test ID 5 多三個半掉電欄位、Test ID 12 Pattern 預設 1–10：畫面上真的看得到（winfo_ismapped＋實際大小）"""
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.app = WaveSaverUI(demo=True, layout="-", settings=os.path.join(self.tmp, "settings.json"))
        self._spin(1.0)

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _entries(self):
        par = self.app.arb_par
        out = {}
        labels = [w for w in par.winfo_children() if w.winfo_class() == "TLabel"]
        ents = [w for w in par.winfo_children() if w.winfo_class() == "TEntry"]
        for lb in labels:
            gi = lb.grid_info()
            e = next((x for x in ents if x.grid_info()["row"] == gi["row"] + 1 and x.grid_info()["column"] == gi["column"]), None)
            out[str(lb.cget("text"))] = e
        return out

    def _show(self, tpl):
        a = self.app
        try:
            a._apply_fold(unfold="arb")
        except Exception:  # noqa: BLE001
            pass
        a.v["arb_tpl"].set(tpl)
        a._arb_fields()
        self._spin(0.5)

    def test_sv5_half_fields_shown(self):
        self._show("SV5")
        es = self._entries()
        for nm, want in (("半掉電 底部", "2.6"), ("半掉電 步階", "0.02"), ("半掉電 底部停留", "1s")):
            self.assertIn(nm, es)
            e = es[nm]
            self.assertTrue(e.winfo_ismapped(), nm)
            self.assertGreater(e.winfo_height(), 10, nm)
            self.assertGreater(e.winfo_width(), 30, nm)
            self.assertEqual(e.get(), want)

    def test_sv12_pattern_default_10(self):
        self._show("SV12")
        es = self._entries()
        e = next(v for k, v in es.items() if k.startswith("Pattern"))
        self.assertTrue(e.winfo_ismapped())
        self.assertEqual(e.get(), "1/2/3/4/5/6/7/8/9/10")
        self.assertGreater(e.winfo_width(), 120)

    def test_old_saved_pattern_migrated(self):
        import json
        p = os.path.join(self.tmp, "old.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"arb_params": {"arb_SV12_pat": "1/2/3/4", "arb_SV12_cyc": "5"}}, f)
        from scope_wave_saver.gui import WaveSaverUI
        b = WaveSaverUI(demo=True, layout="-", settings=p)
        try:
            self.assertEqual(b.v["arb_SV12_pat"].get(), "1/2/3/4/5/6/7/8/9/10")   # 舊預設 → 新預設
            self.assertEqual(b.v["arb_SV12_cyc"].get(), "5")                       # 使用者改過的照舊
        finally:
            b._quit()


if __name__ == "__main__":
    unittest.main()
