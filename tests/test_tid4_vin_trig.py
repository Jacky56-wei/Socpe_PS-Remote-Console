# -*- coding: utf-8 -*-
"""0.141（12-16 使用者，Test ID 4／5；「Socpe_PS-Remote-Console 從這個 ui 去試」）：
· Test ID 4 Power Off：輔 6104B C1 VIN ↓ 3.0 V 觸發 → AUX OUT → 主 EXT（兩台同一瞬間），50 ms/div、觸發點 15 %
· 示波器確認 armed 才跑 ARB；沒觸發 ARB 重跑，還是沒有 → 缺資料，不強制擷取
· 第二張（選項）：主 RSTn ↓ 觸發、2 ms/div、觸發點畫面中間
· 上電前等 VBUS < 0.1 V；ARB 從 VIN 往下但 DUT 沒電 → 先上電
· Ramp down 分析（PLP 撐住、VBUS 放電）改以主 RSTn 掉下去的時間為 0 量"""
from __future__ import annotations

import os
import sys
import threading
import unittest

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import pmeas as PM  # noqa: E402
from scope_wave_saver.figs import slew_rate  # noqa: E402


class _L:
    def __init__(self, td, dl, model, sim=False, vbus=None):
        self.td, self.dl, self.model, self.sent = td, dl, model, []
        self.dev = type("D", (), {"sim": sim})()
        self.vbus = list(vbus or [])
        self.on = {"C1", "C2", "C3"}

    def q(self, c):
        if c.startswith("VBS?"):
            return "VBS 1" if "WaitUntilIdle" in c else "VBS TriggerOut"
        if c.endswith("PAVA? MEAN"):
            v = self.vbus.pop(0) if len(self.vbus) > 1 else (self.vbus[0] if self.vbus else 0.0)
            return f"{c.split(':')[0]}:PAVA MEAN,{v:E} V,OK"
        if c == "TRIG_MODE?":
            return "TRMD SINGLE"
        if c.endswith(":TRACE?"):
            return f"{c.split(':')[0]}:TRA {'ON' if c.split(':')[0] in self.on else 'OFF'}"
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")

    def w(self, c):
        self.sent.append(c)
        if c.endswith(":TRACE ON"):
            self.on.add(c.split(":")[0])
        if c.endswith(":TRACE OFF"):
            self.on.discard(c.split(":")[0])
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])


class _Ev(threading.Event):
    """stop_evt：wait 不真的等，記下等了多久"""
    def __init__(self):
        super().__init__()
        self.waits = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        return self.is_set()


class _Psu:
    def __init__(self, v_now):
        self.v_now, self.sent = v_now, []

    def call(self, fn):
        return fn(self)

    def w(self, c):
        self.sent.append(c)
        if c.startswith("VOLT ") and "MODE" not in c:
            self.v_now = float(c.split()[1].split(",")[0])

    def q(self, c):
        return f"{self.v_now:E}" if c.startswith("MEAS:VOLT?") else "0.0"


def _cap(tpl="SV4", vin="3.3", vbus=None, sim=False, **p_over):
    cap = C.Capture.__new__(C.Capture)
    cap.logs = []
    cap.log = cap.logs.append
    cap.links = {"slave": _L(0.5, -2.0, "6104B", sim, vbus), "master": _L(0.01, -0.0016, "8208HD", sim)}
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    p.update(vin=vin, **p_over)
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p, "ch": 1}]}, "count": 3, "trig": {"src": "C8", "level": 0.9, "slope": "EITHER"},
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "VSTR")], "8208HD": [(8, "RSTn")]}}
    cap._arb_on = lambda: True
    cap._pm_slots = {"6104B": PM.parse(PM.fixed_rows("6104B", tpl=tpl), "6104B", 4),
                     "8208HD": PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)}
    cap.stop_evt = _Ev()
    cap._arb_end, cap._arb_off_t = {}, {}
    return cap


class _TbTmp(unittest.TestCase):
    def setUp(self):
        self._pend = C._tb_pending_path
        C._tb_pending_path = lambda role="slave": os.path.join(os.path.dirname(__file__), f"_tmp_tb_pending_tid4v_{role}.json")

    def tearDown(self):
        for role in ("slave", "master"):
            try:
                os.remove(C._tb_pending_path(role))
            except OSError:
                pass
        C._tb_pending_path = self._pend


class Kinds(_TbTmp):
    def test_case_kinds_and_rev(self):
        cap = _cap()
        self.assertEqual([cap._sv4_kind(s) for s in (1, 2, 3, 4)], ["on", "off", "rstn2", "on"])
        for seq, rev in ((1, False), (2, True), (3, False)):
            cap._case_seq = seq
            self.assertEqual(cap._rev_tid(), rev, seq)
            self.assertEqual(cap._rev_sync(), rev, seq)
        cap._case_seq = None
        self.assertFalse(cap._rev_tid())
        self.assertTrue(cap._strict())
        self.assertTrue(_cap("SV5")._strict())
        for tpl in ("SV3", "SV10", "SV11", "SV12", "SV13"):
            self.assertFalse(_cap(tpl)._strict(), tpl)
            self.assertIsNone(_cap(tpl)._sv4_kind(1), tpl)
        sim = _cap(sim=True)                                                      # 示範模式（SimBus 沒有 EXT）→ 照舊
        sim._case_seq = 2
        self.assertFalse(sim._rev_sync())
        self.assertFalse(sim._strict())
        self.assertIsNone(sim._slave_self_trig())
        sim._case_timebase(2)
        self.assertNotEqual((sim.links["slave"].td, sim.links["slave"].dl), (0.05, -0.175))

    def test_slave_vin_trigger_level(self):
        cap = _cap()
        cap._case_seq = 2
        self.assertEqual(cap._slave_self_trig(), (1, 3.0))                      # M.2 3.3 V → 3.0 V
        u2 = _cap(vin="12")
        u2._case_seq = 2
        self.assertEqual(u2._slave_self_trig(), (1, round(12 * 3.0 / 3.3, 3)))  # U.2 同比例 10.909 V
        for seq in (1, 3):
            cap._case_seq = seq
            self.assertIsNone(cap._slave_self_trig(), seq)
        cap._case_seq = 2
        ss, ms = cap.links["slave"], cap.links["master"]
        cap._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,C1,HT,OFF", ss.sent)
        self.assertIn("C1:TRIG_LEVEL 3", ss.sent)
        self.assertIn("C1:TRIG_SLOPE NEG", ss.sent)
        self.assertIn("AUXILIARY_OUTPUT TRIGGER_OUT", ss.sent)
        cap._apply_trig(ms)
        self.assertEqual(ms.sent[-3:], ["TRIG_SELECT EDGE,SR,EX10,HT,OFF", "EX10:TRIG_LEVEL 0.5", "EX10:TRIG_SLOPE POS"])

    def test_second_capture_rstn_fall(self):
        cap = _cap()
        cap._case_seq = 3
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._apply_trig(ms)
        self.assertIn("C8:TRIG_SLOPE NEG", ms.sent)                              # 第二張：主 RSTn ↓（不是 Either）
        self.assertNotIn("EX10:TRIG_SLOPE POS", ms.sent)
        cap._slave_own = (1, 3.0)
        ss.own_trig = (1, 3.0)
        cap._apply_slave_trig(ss)                                                # 輔改回 EX10（主 AUX OUT → 輔 EXT）
        self.assertIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ss.sent)
        cap._case_seq = 1
        cap._apply_trig(ms)
        self.assertNotIn("C8:TRIG_SLOPE NEG", ms.sent[-4:])                       # Power On 照設定（Either）


class Timebase(_TbTmp):
    def test_off_50ms_15pct_master_follows(self):
        cap = _cap()
        ss, ms = cap.links["slave"], cap.links["master"]
        cap._case_seq = 2
        cap._case_timebase(2)
        self.assertEqual((ss.td, ss.dl), (0.05, -0.175))                         # 觸發點第 1.5 格 = 15 %
        self.assertEqual((ms.td, ms.dl), (0.05, -0.175))                         # 主時基跟輔（時間格對齊）
        self.assertTrue(any("Power Off：輔 VIN ↓ 觸發，50 ms/div、觸發點第 1.5 格" in x for x in cap.logs), cap.logs)

    def test_rstn2_and_back_to_on(self):
        cap = _cap()
        ss, ms = cap.links["slave"], cap.links["master"]
        for seq in (2, 3):
            cap._case_seq = seq
            cap._case_timebase(seq)
        self.assertEqual((ss.td, ss.dl), (0.002, 0.0))                           # 第二張 2 ms/div、觸發點畫面中間
        self.assertEqual((ms.td, ms.dl), (0.002, 0.0))
        cap._case_seq = 4                                                         # 下一輪 Power On → Ramp 時基（使用者的包得住就照用）
        cap._case_timebase(4)
        self.assertEqual((ss.td, ss.dl), (0.5, -2.0))
        cap._restore_timebase()
        self.assertEqual((ms.td, ms.dl), (0.01, -0.0016))

    def test_rstn2_option_ms(self):
        cap = _cap(rstn2="1")
        self.assertEqual(cap._rstn2_tdiv(), 0.001)
        self.assertEqual(T.rstn2_ms({"rstn2": "1.5 ms"}), 1.5)
        self.assertIsNone(T.rstn2_ms({"rstn2": ""}))
        self.assertIsNone(T.rstn2_ms({"rstn2": "abc"}))


class RestoreTrig(_TbTmp):
    def test_master_trigger_back_after_run(self):
        cap = _cap()
        ms = cap.links["master"]
        cap._restore_master_trig()
        self.assertEqual(ms.sent, [])                                             # 沒用到 → 不送
        cap._case_seq = 3
        cap._apply_trig(ms)
        self.assertIn("C8:TRIG_SLOPE NEG", ms.sent)
        n = len(ms.sent)
        cap._restore_master_trig()
        self.assertNotIn("C8:TRIG_SLOPE NEG", ms.sent[n:])                        # 改回 ③ 設定（Either）
        self.assertTrue(any("主觸發改回這輪設定：C8 EITHER 0.9 V" in x for x in cap.logs), cap.logs)


class Tid5Half(_TbTmp):
    """12-16 實機 PJ2：Test ID 5 半掉電底部 2.6 V 不 reset、RSTn 不掉 → 主 RSTn 觸發等不到（以前靠強制擷取）
    → 實機改輔 VIN ↓ 3.0 V → AUX OUT → 主 EXT；Falling／Rising 照舊主 RSTn"""

    def test_half_case_vin_trigger(self):
        cap = _cap("SV5")
        self.assertEqual([cap._half_case(s) for s in (1, 2, 3)], [False, False, True])
        for seq, rev in ((1, False), (2, False), (3, True)):
            cap._case_seq = seq
            self.assertEqual(cap._rev_tid(), rev, seq)
            self.assertEqual(cap._slave_self_trig(), (1, 3.0) if rev else None, seq)
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._case_seq = 3
        cap._case_timebase(3)
        self.assertEqual((ss.td, ss.dl), C.TID5_HALF_TB)
        self.assertEqual((ms.td, ms.dl), C.TID5_HALF_TB)                         # 主跟輔
        self.assertTrue(any("觸發點（輔 VIN ↓ 3.0 V）第 2 格" in x for x in cap.logs), cap.logs)
        cap._apply_trig(ms)
        self.assertEqual(ms.sent[-3:], ["TRIG_SELECT EDGE,SR,EX10,HT,OFF", "EX10:TRIG_LEVEL 0.5", "EX10:TRIG_SLOPE POS"])
        sim = _cap("SV5", sim=True)
        sim._case_seq = 3
        self.assertFalse(sim._rev_tid())                                          # 示範模式照舊


class StackTexts(_TbTmp):
    def test_actual_trigger_and_timebase(self):
        """12-16 實機看圖：上下實圖右上／下面要寫這次實際的觸發、時基（以前寫開跑時 UI 的）"""
        cap = _cap()
        cap.cfg.update(trig_text="觸發：主 C8 EITHER 0.9 V → Aux Out → 輔 EXT",
                       legend="輔：C1 VIN　｜　主：C8 RSTn　｜　主 0.005 s/div  Delay -0.0049 s　輔 0.05 s/div  Delay -0.084 s")
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._case_seq, cap._rev_hit = 2, True
        cap._case_timebase(2)
        right, legend = cap._stack_texts(2, ms, ss)
        self.assertEqual(right, "觸發：輔 C1 VIN ↓ 3 V → Aux Out → 主 EXT")
        self.assertTrue(legend.endswith("　｜　主 0.05 s/div  Delay -0.175 s　輔 0.05 s/div  Delay -0.175 s"), legend)
        self.assertTrue(legend.startswith("輔：C1 VIN　｜　主：C8 RSTn"))
        cap._case_seq, cap._rev_hit = 3, False
        cap._case_timebase(3)
        right, legend = cap._stack_texts(3, ms, ss)
        self.assertEqual(right, "觸發：主 C8 ↓ 0.9 V → Aux Out → 輔 EXT")
        self.assertIn("主 0.002 s/div  Delay 0 s", legend)
        cap._case_seq = 1
        self.assertEqual(cap._stack_texts(1, ms, ss)[0], "觸發：主 C8 EITHER 0.9 V → Aux Out → 輔 EXT")


class Vbus(_TbTmp):
    def test_vbus_now_reads_mean_without_saving(self):
        cap = _cap(vbus=[0.045])
        ss = cap.links["slave"]
        self.assertAlmostEqual(cap._vbus_now(), 0.045)
        self.assertEqual(ss.sent[:2], ["TRIG_MODE SINGLE", "FRTR"])
        self.assertIsNone(_cap(sim=True)._vbus_now())                            # 示範模式不讀

    def test_wait_until_below(self):
        cap = _cap(vbus=[0.9, 0.4, 0.08])
        cap._wait_vbus_low(1)
        self.assertEqual(cap.stop_evt.waits, [0.5, 0.5])
        self.assertTrue(any("上電前 VBUS 0.080 V < 0.1 V" in x for x in cap.logs), cap.logs)

    def test_wait_gives_up(self):
        cap = _cap(vbus=[0.9])
        old = C.VBUS_WAIT_S
        C.VBUS_WAIT_S = 0.0
        try:
            cap._wait_vbus_low(1)
        finally:
            C.VBUS_WAIT_S = old
        self.assertTrue(any("VBUS 還有 0.900 V" in x and "照跑" in x for x in cap.logs), cap.logs)

    def test_plateau_host_backfeed(self):
        """12-16 實機：主機開著 VBUS 停在 0.103 V（回灌）→ 8 s 內不變就不再等（不用等滿 60 s）"""
        cap = _cap(vbus=[0.103])
        clk = [0.0]

        def mono():
            clk[0] += 1.0
            return clk[0]
        old = C.time.monotonic
        C.time.monotonic = mono
        try:
            cap._wait_vbus_low(3)
        finally:
            C.time.monotonic = old
        self.assertTrue(any("VBUS 停在 0.103 V 不再降" in x for x in cap.logs), cap.logs)
        self.assertLess(clk[0], 20)
        self.assertFalse(any("等 60 s" in x for x in cap.logs))

    def test_no_vbus_channel(self):
        cap = _cap()
        cap.cfg["chans"]["6104B"] = [(1, "VIN"), (3, "BUSPG")]
        cap._wait_vbus_low(1)
        cap._wait_vbus_low(2)
        self.assertEqual(sum("沒有 VBUS" in x for x in cap.logs), 1)


class PowerOnFirst(_TbTmp):
    def test_off_case_with_dut_off_powers_on(self):
        cap = _cap(vbus=[0.05])
        cap.psu = _Psu(0.0)
        cap._power_on_first(2)
        self.assertIn("VOLT 3.3,(@1)", cap.psu.sent)
        self.assertIn("OUTP ON,(@1)", cap.psu.sent)
        self.assertIn(C.ON_HOLD_S, cap.stop_evt.waits)
        self.assertTrue(any("上電前 VBUS" in x for x in cap.logs), cap.logs)    # 先等 VBUS 才上電
        self.assertTrue(any("先上電 3.3 V" in x for x in cap.logs), cap.logs)
        self.assertEqual(cap._arb_end[1], 3.3)

    def test_already_on_or_up_case(self):
        cap = _cap()
        cap.psu = _Psu(3.3)
        cap._power_on_first(2)                                                    # 已經在 VIN → 不動
        self.assertEqual(cap.psu.sent, [])
        cap.psu = _Psu(0.0)
        cap._power_on_first(1)                                                    # Power On case（ARB 從 0 V 上）→ 不動
        self.assertEqual(cap.psu.sent, [])


class Vstr(_TbTmp):
    def test_c4_vstr_opened_and_kept_on(self):
        """0.171（12-18 使用者：「VSTR 要常開，C4 關著就打開，跑完只改回名稱 VSTR」）：0.141 的「Test ID 4／5 打開 IBUS、
        跑完關回去」拿掉 → 每個 Test ID 都一樣：C4 VSTR 關著就打開、跑完不關"""
        cap = _cap()
        ss = cap.links["slave"]
        cap._slave_names_apply()
        self.assertIn("C4:TRACE ON", ss.sent)
        self.assertTrue(any("C4 關著 → 打開給 VSTR" in x for x in cap.logs), cap.logs)
        cap._slave_names_restore()
        self.assertNotIn("C4:TRACE OFF", ss.sent)
        other = _cap("SV10")                                                      # 其他 Test ID 也一樣常開
        other._slave_names_apply()
        self.assertIn("C4:TRACE ON", other.links["slave"].sent)


class OnceStrict(_TbTmp):
    """once()：沒 armed 不跑 ARB；沒觸發 ARB 重跑 → 缺資料、不強制擷取"""

    def _cap_once(self, armed, hit):
        cap = _cap()
        cap.cfg.update(arb_retry=2, trig_timeout_s=1.0)
        cap.done, cap._nv, cap._arb_off, cap._arb_txt = 0, None, True, "SV4"
        cap.emit = lambda *a, **k: None
        for nm in ("_arb_prepare", "_pm_show", "_apply_slave_trig"):
            setattr(cap, nm, lambda *a, **k: None)
        cap._is_pwrdis = lambda: False
        cap._no_hotplug = lambda: False
        cap._wait_boot_edge = lambda *a: False
        cap.n_go, cap.n_force = 0, 0

        def go(seq):
            cap.n_go += 1
            return {"channels": []}, 0.01

        def force(link, wait_s=0):
            cap.n_force += 1
            return True
        cap._arb_go, cap._force = go, force
        self._arm, self._wt = C.arm_single, C.wait_trig
        cap.tmos = []
        C.arm_single = lambda link, stop_evt=None: armed

        def wt(link, t, stop_evt=None):
            cap.tmos.append((link.model, t))
            return hit
        C.wait_trig = wt
        return cap

    def tearDown(self):
        C.arm_single, C.wait_trig = self._arm, self._wt
        super().tearDown()

    def test_not_armed_no_arb(self):
        cap = self._cap_once(armed=None, hit=False)
        with self.assertRaises(C.TriggerTimeout) as cm:
            cap.once(2, 3)
        self.assertIn("沒確認 armed", str(cm.exception))
        self.assertIn("缺資料", str(cm.exception))
        self.assertEqual(cap.n_go, 0)                                             # ARB 沒跑

    def test_no_trigger_reruns_then_missing(self):
        cap = self._cap_once(armed=True, hit=False)
        with self.assertRaises(C.TriggerTimeout) as cm:
            cap.once(2, 3)
        self.assertEqual(cap.n_go, 3)                                             # ARB 跑 1 ＋ 重跑 2
        self.assertEqual(cap.n_force, 0)                                          # 不強制擷取
        self.assertIn("ARB 跑 3 次主都沒觸發", str(cm.exception))
        self.assertIn("AUX OUT", str(cm.exception))                               # Power Off 走反向線 → 提示線
        self.assertIn("缺資料（不強制擷取）", str(cm.exception))

    def test_wait_includes_post_trigger(self):
        """12-16 實機 Test ID 5 半掉電：0.5 s/div、觸發點第 2 格 → 觸發後還要收 4 s；以前只等 ARB ＋ 1 s 就判沒觸發"""
        cap = self._cap_once(armed=True, hit=False)
        ms = cap.links["master"]
        cap._case_timebase = lambda seq: None
        ms.td, ms.dl = 0.5, -1.5
        with self.assertRaises(C.TriggerTimeout):
            cap.once(2, 3)
        t = [x for m, x in cap.tmos if m == "8208HD"]
        self.assertAlmostEqual(t[0], 0.01 + 1.0 + 4.0, places=6)


class DownLearn(_TbTmp):
    def _waves(self, t_rst=0.1, rst_falls=True):
        t = np.linspace(-0.075, 0.425, 50001)
        t1 = 0.001
        t_s = -t1 * 0.3 / 3.3                                                     # VIN 在 t = 0 掉到 3.0 V
        vin = np.clip(3.3 * (1 - (t - t_s) / t1), 0, 3.3)
        rst = np.where((t < t_rst) | (not rst_falls), 1.8, 0.0)
        vbus = np.where(t < t_rst, 2.95, 2.95 * np.exp(-np.clip(t - t_rst, 0, None) / 0.02))
        return {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("8208HD", 8): (t, rst)}

    def test_shift_to_rstn(self):
        cap = _cap()
        cap._case_seq, cap._rev_hit = 2, True
        w = self._waves()
        self.assertAlmostEqual(cap._rstn_fall_t(w), 0.1, delta=2e-5)
        r = slew_rate(*w[("6104B", 1)], full=3.3)
        out = cap._down_learn(2, w[("6104B", 1)], r, w)
        self.assertAlmostEqual(out["rstn_after_trig_ms"], 100.0, delta=0.05)
        self.assertAlmostEqual(out["hold_ms"], 100.0 - 0.9 + 0.0909, delta=0.1)    # VIN 掉到 10 % → RSTn ↓
        self.assertAlmostEqual(out["vbus_dis_ms"], 0.02 * np.log(2.95 / C.VBUS_ZERO_V) * 1e3, delta=0.5)
        self.assertTrue(any("VIN ↓ 觸發後 100.0 ms 主 RSTn 拉低" in x for x in cap.logs), cap.logs)

    def test_rstn_not_in_window(self):
        cap = _cap()
        cap.links["slave"].td, cap.links["slave"].dl = 0.05, -0.175
        cap._case_seq, cap._rev_hit = 2, True
        w = self._waves(rst_falls=False)
        out = cap._down_learn(2, w[("6104B", 1)], slew_rate(*w[("6104B", 1)], full=3.3), w)
        self.assertNotIn("hold_ms", out)
        self.assertNotIn("vbus_dis_ms", out)
        self.assertIn("falls", out)                                               # fall time 照量
        self.assertTrue(any("畫面內主 RSTn 沒有拉低" in x for x in cap.logs), cap.logs)


class MissWaitsBoot(unittest.TestCase):
    """12-16 實機 Test ID 5：主機關著上電的 case 沒觸發（缺資料）→ 以前先放開主機再認碟，認碟找不到這次的開機流程，
    主機還在開機就判「掉盤」停止擷取 → 現在先認碟（等這次的開機流程、rescan），之後才放開"""

    def test_summary_miss_waits_this_boot(self):
        from tests.test_host_retry_dut_off import NV, _cap as _hcap, _hostoff
        cap = _hcap(lambda *a, **k: (True, "ok"))
        logs = []
        cap.log = logs.append
        cap._nohot_seq = 1                                                        # _nvme_kick（M.2 不熱插拔）記的
        _hostoff(cap, 1, {"r": (True, "測試主機重開完成（開機 44 s 後重新連上）")})
        cap._summary_miss(1, "ARB 跑 1 次主都沒觸發 → 這次缺資料（不強制擷取）")
        self.assertEqual(cap._nvme_last["result"], NV.OK, logs)
        self.assertTrue(any("測試主機重開完成" in x for x in logs), logs)
        self.assertFalse(any("M.2 不支援熱插拔" in x for x in logs), logs)
        self.assertIsNone(cap._host_on_release())                                # 認碟已經放開過

    def test_redo_boot_edge_case(self):
        """主機開機瞬間上電的 case（ARB 跟著開機跑、迴圈裡不能重跑）缺資料 → 整個 case 重做，最多 arb_retry 次"""
        cap = _cap("SV5")
        cap.cfg["arb_retry"] = 2
        cap._hostoff, cap._boot_edge_seq = None, 3
        e = C.TriggerTimeout("ARB 跑 1 次主都沒觸發 → 這次缺資料（不強制擷取）")
        self.assertTrue(cap._redo_miss(3, e))
        self.assertTrue(cap._redo_miss(3, e))
        self.assertFalse(cap._redo_miss(3, e))                                   # 用完 → 照舊記缺資料
        self.assertEqual(sum("整個重做" in x for x in cap.logs), 2)
        cap._boot_edge_seq = None
        self.assertFalse(cap._redo_miss(4, e))                                   # 不是開機瞬間上電（迴圈裡已經重跑過 ARB）
        cap._boot_edge_seq = 5
        self.assertFalse(cap._redo_miss(5, C.TriggerTimeout("等主觸發逾時 3 s")))   # 不是缺資料
        sim = _cap("SV5", sim=True)
        sim._hostoff, sim._boot_edge_seq = None, 3
        self.assertFalse(sim._redo_miss(3, e))                                   # 示範模式照舊

    def test_handler_order_in_source(self):
        import inspect
        src = inspect.getsource(C.Capture)
        i = src.index("except TriggerTimeout as e:")
        blk = src[i:i + 1200]
        self.assertLess(blk.index("self._summary_miss(seq, str(e))"), blk.index("self._host_on_release()"))


class Wiring(unittest.TestCase):
    def test_rev_cable_for_tid4(self):
        from scope_wave_saver import wiringspec as WS
        self.assertIn("SV4", WS.REV_TIDS)
        sec = WS.guide_sections({"arb": {"chans": [{"tpl": "SV4", "p": {"vin": "3.3"}}]}, "chans": {}})
        txt = "\n".join(x for _h, ls in sec for x in ls)
        self.assertIn("Test ID 3／4／5／11／12 另接一條 BNC", txt)
        self.assertIn("Test ID 4 Power Off／5 半掉電不強制擷取", txt)


if __name__ == "__main__":
    unittest.main()
