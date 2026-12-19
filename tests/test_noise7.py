# -*- coding: utf-8 -*-
"""0.144 Test ID 7 · Noise on VIN（scope_wave_saver/noise7.py）：頻點／注入來源、本機 FFT（跟 All in Test id7fft 同結果）、
PCIe link 判定、T3AFG 指令、Workload 指令、報告表、接線圖、示範波形。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_noise7.py
"""
from __future__ import annotations

import re
import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import tooldir  # noqa: E402

tooldir.setup()
try:
    import numpy as np
    from scope_wave_saver import arbtpl as T
    from scope_wave_saver import noise7 as NZ
    from scope_wave_saver import nvmecheck as NV
    from u2core import id7base as B7
    from u2core import id7fft as FFT
    from u2core import vinsv as SV
    HAVE = True
except Exception as _e:  # noqa: BLE001
    HAVE, _WHY = False, str(_e)


def _p(**kw):
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV7"]}
    p["lim_mv"] = ""                 # 0.182 找極限另外測（LimitTest）；這裡大多在測「補到目標」
    p.update(kw)
    return p


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class CasesTest(unittest.TestCase):
    def test_template_registered(self):
        self.assertIn("SV7", T.TESTIDS)
        self.assertEqual(T.NOISE, "SV7")
        self.assertIn("Noise on VIN", T.TPL_NAME["SV7"])

    def test_default_cases_same_numbers_as_all_in_test(self):
        """All in Test 的 30 個標準頻點編號一樣（0.170 多的 50K–65K 是 30–34，見 test_new_points_50_to_65k）"""
        cs = [c for c in NZ.tid_cases(_p()) if int(c["case"]) < 30]
        self.assertEqual(len(cs), len(SV.ID7_CASES))
        for c, (no, f, _lab) in zip(cs, SV.ID7_CASES):
            self.assertEqual(c["case"], f"{int(no):02d}")
            self.assertEqual(c["freq_hz"], None if f is None else float(f))
        self.assertEqual(cs[0]["src"], None)                       # 00 Initial 不注入
        self.assertIn("不加干擾", cs[0]["point"])

    def test_m2_same_bands_120_50(self):
        """0.152 M.2（VIN 3.3 V）：儀器分段同 U.2；0.181 振幅 ≤ 100 kHz 120、以上 50 mVpp（內部暫定，同 vinsv.id7_source）"""
        for c in NZ.tid_cases(_p(vin="3.3"))[1:]:
            src, vpp = SV.id7_source(c["freq_hz"], 3.3)
            self.assertEqual((c["src"], c["vpp_v"]), (src, vpp))
            self.assertEqual(c["src"], "n6705" if c["freq_hz"] <= 150e3 else "fgen")
            self.assertAlmostEqual(c["vpp_v"], 0.12 if c["freq_hz"] <= 100e3 else 0.05)      # 不可用 U.2 的 960 mVpp

    def test_m2_target_ripple_board_and_override(self):
        """ripple board 單獨供電：全頻 T3AFG，目標一樣分 100 kHz；欄位有填 → 照填的；All in Test 舊版沒有這個函式 → 同一組值"""
        from unittest import mock
        want = {"1K": 120, "100K": 120, "150K": 50, "20M": 50}
        for sup in ("1", "2"):
            got = {c["freq_label"]: round(c["vpp_v"] * 1e3) for c in NZ.tid_cases(_p(vin="3.3", sup=sup)) if c["freq_label"] in want}
            self.assertEqual(got, want, sup)
        self.assertTrue(all(abs(c["vpp_v"] - 0.08) < 1e-9 for c in NZ.tid_cases(_p(vin="3.3", sup="2", fg_mv="80"))[1:]))
        self.assertEqual((NZ.M2_LF_MV, NZ.M2_HF_MV, NZ.M2_HF_HZ), (SV.ID7_M2_VPP_MV, SV.ID7_M2_HF_VPP_MV, SV.ID7_M2_HF_HZ))
        with mock.patch.object(SV, "id7_m2_vpp", None):
            self.assertEqual([NZ.m2_vpp(f) for f in (1e3, 100e3, 150e3, 20e6)], [120, 120, 50, 50])
        for mv, ok in ((38, True), (27.3, True), (13.6, False)):     # 12-18 實機 150K、220K、330K
            self.assertEqual(NZ.inject_check(mv, 50)[0], ok, mv)
        t = NZ.freq_line(_p(vin="3.3", sup="2", comp="1"))
        self.assertIn("120 mVpp（100 kHz 以上 50 mVpp）", t)

    def test_target_note(self):
        def js(f, t):
            return {"noise7": {"freq_hz": f, "inj_target_mv": t}}
        self.assertIn("100 kHz 以下 120 mVpp、100 kHz 以上 50 mVpp。內部暫定", NZ.tgt_note([js(1e3, 120), js(1e6, 50), js(None, None)]))
        self.assertIn("100 kHz 以上 120 mVpp", NZ.tgt_note([js(1e3, 120), js(1e6, 120)]))       # 舊資料照舊寫
        self.assertEqual((NZ.tgt_note([]), NZ.tgt_note([js(1e3, 960), js(1e6, 150)])), ("", ""))

    def test_u2_split_150k(self):
        cs = {c["freq_label"]: c for c in NZ.tid_cases(_p(vin="12"))}
        self.assertEqual(cs["1K"]["src"], "n6705")
        self.assertEqual(cs["150K"]["src"], "n6705")
        self.assertEqual(cs["220K"]["src"], "fgen")
        self.assertAlmostEqual(cs["1K"]["vpp_v"], SV.id7_source(1e3, 12.0)[1])
        self.assertAlmostEqual(cs["220K"]["vpp_v"], SV.id7_source(220e3, 12.0)[1])

    def test_overrides_and_extra_freq(self):
        cs = NZ.tid_cases(_p(vin="3.3", freq="Initial/1K/25K/20M", fg_mv="100"))
        self.assertEqual([c["case"] for c in cs], ["00", "01", "30", "29"])   # 表外 25K 接在 29 後
        self.assertAlmostEqual(cs[3]["vpp_v"], 0.1)                 # 20M T3AFG 覆寫
        with self.assertRaises(ValueError):
            NZ.parse_freq("abc")

    def test_fg_out_vpp_gain_and_limit(self):
        self.assertAlmostEqual(NZ.fg_out_vpp(_p(gain="0.5"), 0.12), 0.24)
        with self.assertRaises(ValueError):
            NZ.fg_out_vpp(_p(gain="0.01"), 0.12)               # 12 Vpp > 2 Vpp 安全上限

    def test_n6705_sin_config(self):
        c = NZ.arb_cfg(1, _p(vin="12"), 2200.0, "n6705", 0.96)
        self.assertEqual(c.shape, "SIN")
        self.assertTrue(c.continuous)
        self.assertEqual(c.params["SIN"], {"v0": 0.48, "v1": 12.0, "f": 2200.0})
        d = NZ.arb_cfg(1, _p(vin="3.3", dwell="2s"), 2200.0, "fgen", 0.12)
        self.assertEqual(d.shape, "UDEF")
        self.assertAlmostEqual(d.steps[0][0], 3.3)

    def test_case_rows_length_is_dwell(self):
        rows = T.case_rows("SV7", _p(dwell="3s"))
        self.assertEqual(len(rows), 35)
        self.assertTrue(all(abs(r[4] - 3.0) < 1e-9 for r in rows))

    def test_new_points_50_to_65k(self):
        """0.170（12-18 使用者）：47K 後面加 50／55／58／62／65K；編號接在 29 後面，All in Test 原本 00–29 不變"""
        cs = NZ.tid_cases({})
        lab = [c["freq_label"] for c in cs]
        i = lab.index("47K")
        self.assertEqual(lab[i:i + 7], ["47K", "50K", "55K", "58K", "62K", "65K", "68K"])
        no = {c["freq_label"]: c["case"] for c in cs}
        self.assertEqual([no[x] for x in ("47K", "50K", "55K", "58K", "62K", "65K", "68K", "20M")], ["11", "30", "31", "32", "33", "34", "12", "29"])
        self.assertEqual(next(f[2] for f in T.FIELDS["SV7"] if f[0] == "freq"), NZ.FREQ_DEF)
        from scope_wave_saver import gui as G
        old = G.ARB_OLD_DEFAULTS["arb_SV7_freq"].split("/")
        self.assertEqual([x for x in NZ.FREQ_DEF.split("/") if x not in old], ["50K", "55K", "58K", "62K", "65K"])
        self.assertEqual([x for x in old if x not in NZ.FREQ_DEF.split("/")], [])
        caps = [{"seq": k, "noise7": {"case": c, "freq_hz": f, "freq_label": l}} for k, (c, f, l) in
                enumerate([(0, None, "Initial"), (11, 47e3, "47K"), (30, 50e3, "50K"), (12, 68e3, "68K"), (29, 20e6, "20M")], 1)]
        self.assertEqual([r["freq_label"] for r in NZ.results_from_caps(caps)], ["Initial", "47K", "50K", "68K", "20M"])


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class FftTest(unittest.TestCase):
    def _sig(self, f=10e3, amp=0.06, n=4096, fs=2e6, dc=3.3, seed=1):
        rng = np.random.default_rng(seed)
        t = np.arange(n) / fs
        y = dc + amp * np.sin(2 * np.pi * f * t) + rng.normal(0, 0.002, n)
        return t, y

    def test_same_as_all_in_test(self):
        """numpy 版 spectrum／analyze 跟 All in Test id7fft.pc_spectrum／analyze 同結果"""
        for f in (1e3, 10e3, 150e3, 470e3):
            t, y = self._sig(f=f)
            mine = NZ.analyze(NZ.spectrum(t, y), f)
            fr, mg = FFT.pc_spectrum(list(t), list(y))
            ref = FFT.analyze(fr, mg, f)
            for k in ("f_peak", "amp_peak", "f_at_inj", "amp_at_inj"):
                self.assertIsNotNone(mine[k], k)
                self.assertAlmostEqual(mine[k], ref[k], delta=abs(ref[k]) * 1e-9 + 1e-12, msg=f"{k} @ {f:g} Hz")

    def test_amplitude_close_to_injected(self):
        t, y = self._sig(f=22e3, amp=0.06)
        a = NZ.analyze(NZ.spectrum(t, y), 22e3)["amp_at_inj"]
        self.assertAlmostEqual(a, 0.06, delta=0.06 * 0.1)

    def test_measure_atten_and_base(self):
        t, vin = self._sig(f=10e3, amp=0.06)
        _t, vbus = self._sig(f=10e3, amp=0.006, dc=12.0, seed=2)
        sigs = {"VIN": (t, vin, "B", 1), "VBUS": (t, vbus, "B", 2)}
        base = B7.average([NZ.spectra({"VIN": (t, self._sig(amp=0.0)[1], "B", 1)}, None)])
        d = NZ.measure(sigs, 10e3, limit_db=10.0, base=base)
        f = {x["src"]: x for x in d["ffts"]}
        self.assertAlmostEqual(f["VBUS"]["atten_db"], 20.0, delta=1.0)
        self.assertEqual(f["VBUS"]["verdict"], "PASS")
        self.assertIn("err", f["CORE"])                         # 沒有這個訊號 → N/A
        self.assertIsNotNone(f["VIN"]["base"]["delta_db"])
        self.assertIn("VBUS", d["vpp"])                         # Ripple Vp-p 表的電源軌（vinsv.ID7_RAILS）
        self.assertAlmostEqual(NZ.vin_vpp(sigs), 120.0, delta=15.0)
        d2 = NZ.measure(sigs, 10e3, limit_db=30.0)
        self.assertEqual({x["src"]: x for x in d2["ffts"]}["VBUS"]["verdict"], "FAIL")

    def test_rows_multi_accepts_measure(self):
        """measure 的 ffts 結構 All in Test 報告表看得懂（id7fft.rows_multi）"""
        t, vin = self._sig(f=10e3)
        d = NZ.measure({"VIN": (t, vin, "B", 1)}, 10e3)
        rows = FFT.rows_multi([{"case": 7, "freq_hz": 10e3, "freq_label": "10K", "ffts": d["ffts"]}])
        self.assertTrue(rows)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class LinkTest(unittest.TestCase):
    def _nv(self, result=None, link="32.0 GT/s PCIe x4", **kw):
        r = {"result": result or NV.OK, "found": 1, "link": link,
             "drives": [{"dev": "/dev/nvme1n1", "link": link, "bdf": "0000:01:00.0"}]}
        r.update(kw)
        return r

    def test_link_string_for_vinsv(self):
        self.assertEqual(NZ.link_of(self._nv()), "32.0 GT/s x4 · bound")
        rec, disp, _n = NZ.link_verdict(self._nv())
        self.assertEqual(rec, SV.id7_format_link("32.0 GT/s x4 · bound")[0])

    def test_fail_cases(self):
        self.assertEqual(NZ.link_verdict(self._nv(NV.DOWN_SPEED, "16.0 GT/s PCIe x4"))[0], "FAIL")
        self.assertEqual(NZ.link_verdict(self._nv(NV.DROP, found=0, drives=[]))[0], "FAIL")
        self.assertEqual(NZ.link_verdict(self._nv(link_reset={"ok": True}))[0], "FAIL")   # 噪訊中要 link reset 才認到
        self.assertEqual(NZ.link_verdict(self._nv(NV.ERR, drives=[]))[0], NZ.NA)
        self.assertEqual(NZ.link_verdict(None)[0], NZ.NA)

    def test_wl_dev(self):
        self.assertEqual(NZ.wl_dev(self._nv()), "/dev/nvme1n1")
        self.assertIsNone(NZ.wl_dev({"drives": [{"dev": "nvme1n1"}]}))


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class WorkloadTest(unittest.TestCase):
    def test_cmd(self):
        c = NZ.wl_cmd("/dev/nvme1n1")
        self.assertIn("fio", c)
        self.assertIn("--filename=/dev/nvme1n1", c)
        self.assertIn(SV.ID7_WL_OUT, c)                          # vinsv.ID7_WL_STOP／READ 找得到
        self.assertIn("u2_id7_wl", c)
        with self.assertRaises(ValueError):
            NZ.wl_cmd("/dev/sda")

    def test_start_guards(self):
        class H:
            is_windows = True
        self.assertFalse(NZ.wl_start(H(), "/dev/nvme1n1")[0])
        self.assertFalse(NZ.wl_start(None, "/dev/nvme1n1")[0])

        class BG:
            def __init__(self):
                self.started = []

            def start_bg(self, cmd, t):
                self.started.append(cmd)

        class Host:
            is_windows = False

            def __init__(self, guard_out):
                self.h, self.out = BG(), guard_out

            def run(self, cmd, timeout=30):
                return 0, self.out, ""
        from scope_wave_saver import cdm as CD
        ok_out = next((o for o in ("OK", "GUARD_OK", "SAFE") if CD.guard_ok(o)[0]), None)
        if ok_out is not None:
            h = Host(ok_out)
            self.assertTrue(NZ.wl_start(h, "/dev/nvme1n1")[0])
            self.assertEqual(len(h.h.started), 1)
        h = Host("MOUNTED /dev/nvme1n1p1 /")
        ok, why = NZ.wl_start(h, "/dev/nvme1n1")
        if not CD.guard_ok("MOUNTED /dev/nvme1n1p1 /")[0]:
            self.assertFalse(ok)
            self.assertEqual(h.h.started, [])

    def test_skip_system_disk(self):
        """測試主機系統碟也是 NVMe：第一顆有分割區 → 略過、寫第二顆（DUT 裸碟）"""
        class BG:
            def __init__(self):
                self.started = []

            def start_bg(self, cmd, t):
                self.started.append(cmd)

        class Host:
            is_windows = False

            def __init__(self):
                self.h = BG()

            def run(self, cmd, timeout=30):
                if "nvme0n1" in cmd:
                    return 0, "disk\npart /\npart /boot/efi", ""
                return 0, "disk", ""
        h = Host()
        ok, name = NZ.wl_start(h, ["/dev/nvme0n1", "/dev/nvme1n1"])
        self.assertTrue(ok)
        self.assertIn("/dev/nvme1n1", name)
        self.assertEqual(len(h.h.started), 1)
        self.assertIn("--filename=/dev/nvme1n1", h.h.started[0])
        self.assertEqual(NZ.wl_devs({"drives": [{"dev": "/dev/nvme0n1"}, {"dev": "/dev/nvme1n1"}, {"dev": "x"}]}),
                         ["/dev/nvme0n1", "/dev/nvme1n1"])


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class T3afgTest(unittest.TestCase):
    class Inst:
        def __init__(self, clip=None):
            self.sent, self.clip, self.bswv = [], clip, {}

        def write(self, c):
            self.sent.append(c)
            m = NZ.parse_bswv(c)
            if m:
                self.bswv.update(m)

        def query(self, c):
            if c.endswith("BSWV?"):
                f = self.bswv.get("FRQ", 0)
                a = self.clip if self.clip is not None else self.bswv.get("AMP", 0)
                return f"C1:BSWV WVTP,SINE,FRQ,{f:g}HZ,PERI,1S,AMP,{a:g}V,OFST,0V"
            if c.endswith("OUTP?"):
                return "C1:OUTP OFF,LOAD,HZ,PLRT,NOR"
            return "Teledyne LeCroy,T3AFG120,X,1.0"

    def test_program_commands_and_readback(self):
        d = NZ.T3AFG("USB0::X")
        d.inst = self.Inst()
        cmds = d.program(10e3, 0.12)
        self.assertTrue(any("BSWV" in c and "SINE" in c for c in cmds))
        self.assertTrue(any("LOAD" in c for c in cmds))            # 高阻負載（AC 耦合治具）
        d.output(True)
        d.output(False)
        self.assertEqual([c for c in d.inst.sent if "OUTP" in c and ("ON" in c or "OFF" in c)][-2:],
                         ["C1:OUTP ON", "C1:OUTP OFF"])
        self.assertFalse(d.output_state())

    def test_readback_mismatch_raises(self):
        d = NZ.T3AFG("USB0::X")
        d.inst = self.Inst(clip=0.05)
        with self.assertRaises(RuntimeError):
            d.program(10e3, 0.12)

    def test_parse_bswv(self):
        self.assertEqual(NZ.parse_bswv("C1:BSWV WVTP,SINE,FRQ,1000HZ,AMP,0.12V,OFST,0V"), {"FRQ": 1000.0, "AMP": 0.12})

    def test_sim_sets_bus_noise(self):
        class Bus:
            noise = None
        b = Bus()
        d = NZ.SimT3AFG(bus=b)
        d.open()
        d.program(22e3, 0.12)
        d.output(True)
        self.assertEqual(b.noise, (22e3, 0.12))
        d.output(False)
        self.assertIsNone(b.noise)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class BoardRelayTest(unittest.TestCase):
    """12-16 使用者：「Noise on 要再加入一組 relay 去控制 ripple test board 控制 on off」「test board 跟 T3AG 要有 0.5 時間差」
    → 開：AC ripple board 繼電器先吸合、間隔後 T3AFG 輸出 ON；關：T3AFG 先 OFF、間隔後 ripple board 釋放"""

    class Link:
        def __init__(self, dev):
            self.dev, self.up = dev, True

        def call(self, fn, *a, **kw):
            return fn(self.dev, *a, **kw)

    class Cap:
        def __init__(self):
            import threading
            self.stop_evt = threading.Event()
            self.logs, self.board, self.links, self.psu = [], [], {}, None
            self.fg = BoardRelayTest.Link(NZ.SimT3AFG())
            self.fg.dev.open()

        def log(self, t):
            self.logs.append(t)

        def board_fn(self, on, log):
            import time as _t
            self.board.append((_t.monotonic(), bool(on)))
            return ""

    def test_params(self):
        self.assertEqual(NZ.board_ch({"brd": "2"}), 2)
        self.assertEqual(NZ.board_ch({"brd": "CH3"}), 3)
        self.assertIsNone(NZ.board_ch({"brd": "0"}))
        self.assertIsNone(NZ.board_ch({"brd": ""}))
        self.assertIsNone(NZ.board_ch({"brd": "9"}))
        self.assertEqual(NZ.board_ch({}), 2)                      # 預設 CH2（4 路板 CH1 PS_ON#、CH4 PWR_SW）
        self.assertAlmostEqual(NZ.board_gap({}), 0.5)
        self.assertAlmostEqual(NZ.board_gap({"brd_gap": "1s"}), 1.0)
        self.assertIn("brd", [k for k, *_r in T.FIELDS["SV7"]])

    def test_order_and_gap(self):
        import time as _t
        p = _p(vin="3.3", brd="2", brd_gap="0.3s")
        cap = self.Cap()
        st = {"p": p, "ch": 1, "vin": 3.3, "brd": NZ.board_ch(p), "brd_gap": NZ.board_gap(p), "brd_on": None,
              "fg_on": False, "n6705_sin": False}
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "1M")
        res = {}
        self.assertTrue(NZ._inject_on(cap, st, case, res))
        ev = cap.fg.dev.events
        self.assertEqual(cap.board[-1][1], True)
        t_on = next(t for t, on in ev if on)
        self.assertGreaterEqual(t_on - cap.board[-1][0], 0.3 - 0.02)       # ripple board 先開，間隔後 T3AFG ON
        self.assertAlmostEqual(res["board"]["on_gap_s"], 0.3, delta=0.1)
        _t.sleep(0.05)
        NZ._inject_off(cap, st, why="t", res=res)
        t_off = [t for t, on in cap.fg.dev.events if not on][-1]
        self.assertEqual(cap.board[-1][1], False)
        self.assertGreaterEqual(cap.board[-1][0] - t_off, 0.3 - 0.02)      # T3AFG 先關，間隔後 ripple board 關
        self.assertAlmostEqual(res["board"]["off_gap_s"], 0.3, delta=0.1)
        self.assertFalse(cap.fg.dev.on)
        self.assertFalse(st["brd_on"])

    def test_initial_and_no_board(self):
        p = _p(vin="3.3", brd="2")
        cap = self.Cap()
        st = {"p": p, "ch": 1, "vin": 3.3, "brd": 2, "brd_gap": 0.1, "brd_on": None, "fg_on": False, "n6705_sin": False}
        self.assertFalse(NZ._inject_on(cap, st, NZ.tid_cases(p)[0], {}))   # Initial：不注入、ripple board 不動
        self.assertEqual(cap.board, [])
        st0 = dict(st, brd=None)
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "1M")
        self.assertTrue(NZ._inject_on(cap, st0, case, {}))                # 填 0 = 不控制：T3AFG 直接開
        self.assertEqual(cap.board, [])
        NZ._inject_off(cap, st0)

    def test_board_fail_keeps_t3afg_off(self):
        p = _p(vin="3.3")
        cap = self.Cap()

        def bad(on, log):
            raise OSError("USB 繼電器沒接")
        cap.board_fn = bad
        st = {"p": p, "ch": 1, "vin": 3.3, "brd": 2, "brd_gap": 0.1, "brd_on": None, "fg_on": False, "n6705_sin": False}
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "1M")
        with self.assertRaises(RuntimeError):
            NZ._inject_on(cap, st, case, {})
        self.assertFalse(cap.fg.dev.on)                                    # ripple board 開不了 → T3AFG 不輸出


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class VinSupplyTest(unittest.TestCase):
    """0.146（12-16「Test id 7 vin 一樣是 6705 ch1 給電，t3ag 透過 ac ripple board 接 vin」「驗證 m2 時，還是 vin 要來自主機板」）"""

    def test_both_from_n6705(self):
        """0.152（12-17「改為外供6705 跟u2 一樣」）：M.2、U.2 都由 N6705 ② 輸出通道供電；舊設定檔的「VIN 供電」欄位不讀"""
        for vin in ("3.3", "12"):
            self.assertEqual(NZ.vin_supply(_p(vin=vin, vsrc="主機板"), 1), ("n6705", 1))
            self.assertEqual(NZ.vin_supply(_p(vin=vin), 3), ("n6705", 3))
            self.assertFalse(NZ.rb_vin(_p(vin=vin)))
        from scope_wave_saver import arbtpl as AT
        self.assertNotIn("vsrc", [f[0] for f in AT.FIELDS["SV7"]])

    def test_freq_line(self):
        """參數下面那一行：頻段振幅同 All in Test，注入路徑寫 AC ripple board"""
        m2 = NZ.freq_line(_p(vin="3.3"))
        self.assertIn("1 kHz – 150 kHz 由 N6705 ARB 正弦 120 mVpp，100 kHz 以上 50 mVpp", m2)
        self.assertIn("150 kHz – 20 MHz 由 T3AFG 正弦 50 mVpp 經 AC ripple board", m2)
        self.assertNotIn("主機板", m2)
        u2 = NZ.freq_line(_p(vin="12"))
        self.assertIn("1 kHz – 150 kHz 由 N6705 ARB 正弦 960 mVpp", u2)
        self.assertIn("150 kHz – 20 MHz 由 T3AFG 正弦 150 mVpp 經 AC ripple board", u2)
        self.assertIn("1 kHz – 150 kHz 由 N6705 ARB 正弦 960 mVpp", NZ.freq_line(_p(vin="12", vsrc="主機板")))
        for vin in ("3.3", "12"):                                           # 頻段、振幅跟 All in Test 同一組數字
            at = SV.id7_freq_line(float(vin))
            for tok in ("120 mVpp", "150 mVpp", "960 mVpp", "20 MHz", "150 kHz"):
                self.assertEqual(tok in at, tok in NZ.freq_line(_p(vin=vin)), (vin, tok))

    def test_sources_same_as_all_in_test(self):
        """注入來源同 All in Test vinsv.id7_source——≤ 150 kHz N6705、以上 T3AFG"""
        cs = {c["freq_label"]: c for c in NZ.tid_cases(_p(vin="12", vsrc="主機板"))}
        self.assertEqual(cs["1K"]["src"], "n6705")
        self.assertAlmostEqual(cs["1K"]["vpp_v"], SV.id7_source(1e3, 12.0)[1])
        self.assertEqual({c["src"] for c in NZ.tid_cases(_p(vin="3.3"))[1:]}, {"n6705", "fgen"})

    class Psu:
        def __init__(self):
            self.sent, self.up = [], True

        def call(self, fn, *a, **kw):
            return fn(self, *a, **kw)

        def w(self, c):
            self.sent.append(c)

        def q(self, c):
            return "3.3" if c.startswith("MEAS") else '+0,"No error"'

        write, query = w, q

    def _cap(self, vin):
        import threading
        from scope_wave_saver import capture as C

        class L:
            model = "x"

            def q(self, c):
                return "1E-3"

            def w(self, c):
                pass
        cap = C.Capture.__new__(C.Capture)
        cap.logs = []
        cap.log = cap.logs.append
        cap.links = {"master": L(), "slave": L()}
        cap.cfg = {"arb": {"chans": [{"tpl": "SV7", "ch": 1, "p": _p(vin=vin, brd="0")}], "end": "nominal"}}
        cap._arb_on = lambda: True
        cap.stop_evt = threading.Event()
        cap.psu = self.Psu()
        cap._arb_end = {}
        cap.fg = None
        cap.run_dir = None
        return cap

    def test_run_begin_m2_n6705_on(self):
        """0.152：M.2 開始就由 N6705 供 3.3 V、不關輸出；結束回標稱；救主機時 DUT 先斷電、之後補回"""
        cap = self._cap("3.3")
        cap.cfg["arb"]["chans"][0]["p"]["freq"] = "Initial"
        NZ.run_begin(cap)
        self.assertFalse(cap._n7["mb"])
        self.assertIn("VOLT 3.3,(@1)", cap.psu.sent)
        self.assertIn("OUTP ON,(@1)", cap.psu.sent)
        self.assertNotIn("OUTP OFF,(@1)", cap.psu.sent)
        self.assertEqual(cap._arb_end, {1: 3.3})
        self.assertFalse(any("主機板" in x for x in cap.logs), cap.logs)
        self.assertEqual(cap._end_nominal(), {1: 3.3})
        cap._dut_zero_now()
        self.assertEqual(cap._arb_end, {1: 0.0})
        cap.stop_evt.set()                                                  # 不真的等 3 s
        self.assertTrue(NZ._vin_back(cap, cap._n7, 2))
        self.assertEqual(cap._arb_end, {1: 3.3})

    def test_u2_vin_back_after_rescue(self):
        """U.2 N6705 供電：救主機設過 0 V → 下一個頻點開始前補回 DC VIN"""
        cap = self._cap("12")
        cap.cfg["arb"]["chans"][0]["p"]["freq"] = "Initial"
        NZ.run_begin(cap)
        self.assertFalse(NZ._vin_back(cap, cap._n7, 1))                     # 還在 VIN：不動
        cap._dut_zero_now()
        self.assertEqual(cap._arb_end, {1: 0.0})
        cap.psu.sent.clear()
        cap.stop_evt.set()                                                  # 不真的等 3 s
        self.assertTrue(NZ._vin_back(cap, cap._n7, 2))
        self.assertIn("VOLT 12,(@1)", cap.psu.sent)
        self.assertIn("OUTP ON,(@1)", cap.psu.sent)
        self.assertEqual(cap._arb_end, {1: 12.0})
        self.assertTrue(any("補回 DC 12 V" in x for x in cap.logs), cap.logs)

    def test_run_begin_u2_n6705_on(self):
        cap = self._cap("12")
        p = cap.cfg["arb"]["chans"][0]["p"]
        p["freq"] = "Initial"
        NZ.run_begin(cap)
        self.assertFalse(cap._n7["mb"])
        self.assertIn("VOLT 12,(@1)", cap.psu.sent)
        self.assertIn("OUTP ON,(@1)", cap.psu.sent)
        self.assertEqual(cap._arb_end, {1: 12.0})
        self.assertFalse(cap._n7_mb())
        self.assertEqual(cap._end_nominal(), {1: 12.0})

    # ---- 0.153（12-17 使用者：「接下來測ripple out 至vin」）：AC ripple board 單獨供 VIN
    def _rb(self, **kw):
        from unittest import mock
        cap = self._cap("3.3")
        p = cap.cfg["arb"]["chans"][0]["p"]
        p.update(dict(sup="2", brd="2", freq="Initial/1K/20M/30M", gain="0.5", cal_from=""), **kw)
        cap.board, cap._env_snap = [], lambda *_a: None
        cap.board_fn = lambda on, log: cap.board.append((on, "OUTP OFF,(@1)" in cap.psu.sent)) or "CH2"
        cap.fg = mock.Mock(up=True)
        cap.fg.wait_up.return_value = True
        return cap, p

    def test_rb_sources_and_text(self):
        p = _p(vin="3.3", sup="2", gain="0.5")
        self.assertEqual(NZ.vin_supply(p, 1), ("rb", None))
        cs = {c["freq_label"]: c for c in NZ.tid_cases(p)}
        for k in ("1K", "10K", "150K", "20M"):                              # 全頻 T3AFG（N6705 沒供電，不能由它打）
            self.assertEqual((cs[k]["src"], round(cs[k]["vpp_v"], 3)), ("fgen", 0.12 if cs[k]["freq_hz"] <= 100e3 else 0.05), k)
        self.assertIsNone(NZ.source(30e6, p)[0])
        self.assertIn("AC ripple board 單獨供電", NZ.freq_line(p))
        self.assertFalse(NZ.rb_vin(_p(vin="12", sup="2")))                 # U.2 12 V 不可用 3.3 V 的板子供電
        self.assertEqual(NZ.tid_cases(_p(vin="12", sup="2"))[1]["src"], "n6705")

    def test_rb_run_holds_relay_and_n6705_off(self):
        from unittest import mock
        cap, p = self._rb()
        with mock.patch.object(NZ, "RB_CHECK_S", 0):
            NZ.run_begin(cap)
        self.assertEqual(cap.board, [(True, True)])                        # 先關 N6705 才吸合；開始前不先關板子
        self.assertFalse([c for c in cap.psu.sent if c.startswith(("VOLT ", "OUTP ON"))], cap.psu.sent)
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "1K")
        res = {}
        self.assertTrue(NZ._inject_on(cap, cap._n7, case, res))
        NZ._inject_off(cap, cap._n7, why="t", res=res)
        self.assertEqual(cap.board, [(True, True)])                        # 每個頻點只開關 T3AFG，DUT 不斷電
        self.assertFalse(NZ._vin_back(cap, cap._n7, 2))
        self.assertEqual(cap._end_nominal(), {})                           # 結束 N6705 不可回 3.3 V（會並聯）
        self.assertIsNone(cap._dut_park_chans())
        cap.cfg["arb"]["off_s"] = 0
        self.assertIn("ripple board OFF", cap._dut_cycle_fn()())           # 重開主機：DUT 用 relay 上下電
        self.assertEqual([b[0] for b in cap.board], [True, False, True])
        self.assertIn("ripple board OFF", cap._dut_zero_now())
        NZ.run_end(cap)
        self.assertTrue(cap.board[-1][0])                                  # 結束 DUT 繼續有電
        self.assertFalse([c for c in cap.psu.sent if c.startswith(("VOLT ", "OUTP ON"))], cap.psu.sent)

    def test_rb_refuses_unsafe(self):
        from unittest import mock
        cap, _p1 = self._rb(brd="0")
        with self.assertRaisesRegex(RuntimeError, "不能填 0"):
            NZ.run_begin(cap)
        cap, _p1 = self._rb()
        cap.psu.up = False                                                # N6705 沒連線 → 不知道有沒有關
        with mock.patch.object(NZ, "RB_CHECK_S", 0), self.assertRaisesRegex(RuntimeError, "不能並聯"):
            NZ.run_begin(cap)
        self.assertEqual(cap.board, [])
        t = [0.0, 1.0]
        self.assertAlmostEqual(NZ.rb_vin_check({"vin": 3.3}, {"VIN": (t, [3.29, 3.30], "B", 1)}), 3.295)
        for bad in ({"VIN": (t, [3.0, 3.1], "B", 1)}, {"VIN": (t, [3.6, 3.6], "B", 1)}, {}):
            with self.assertRaises(RuntimeError):
                NZ.rb_vin_check({"vin": 3.3}, bad)

    def test_rb_wiring(self):
        from scope_wave_saver import wiringspec as WS
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3", sup="2")}], "nsweep": 30}}
        sp = WS.build_spec(cfg)
        self.assertIn("輸出 OFF", next(g for g in sp["groups"] if g.get("name") == "N6705C")["lines"][0][0])
        self.assertTrue(any("兩路 3.3 V 不能並聯" in n for n in sp["notes"]), sp["notes"])
        txt = "\n".join(x for _t, ls in WS.guide_sections(cfg) for x in ls)
        self.assertIn("ripple out → ", txt)
        self.assertNotIn("隔直電容", txt)

    def test_n6705_sine_limits(self):
        """12-17 實機：N6754A 正弦上限 10 kHz → 150K 回 -222 → 這點 N/A、回 VIN DC，不整輪停掉；別的錯誤照丟"""
        from unittest import mock
        from u2core.robust import EnvError
        from scope_wave_saver import n6705 as N
        cap = self._cap("3.3")
        p = _p(vin="3.3")
        st = {"p": p, "ch": 1, "vin": 3.3, "brd": None, "brd_gap": 0.1, "brd_on": None, "fg_on": False, "n6705_sin": False}
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "150K")
        res = {}
        with mock.patch.object(NZ, "SIN_STOP_S", 0), mock.patch.object(N, "download", side_effect=EnvError(
                '-222,"Data out of range; chan 1 sine frequency is 1.5000e+005"')):
            self.assertFalse(NZ._inject_on(cap, st, case, res))
        self.assertIn("N6705 不支援 150K", res["na"])
        self.assertIn("VOLT 3.3,(@1)", cap.psu.sent)
        self.assertFalse(st["n6705_sin"])
        with mock.patch.object(N, "download", side_effect=EnvError("-113,Undefined header")):
            self.assertRaises(EnvError, NZ._inject_on, cap, st, case, {})

    def test_sine_stop_retries_308(self):
        """12-17 實機：ABOR 後馬上改電壓 → +308，電壓沒改到 → 等一下再設"""
        from unittest import mock
        cap = self._cap("3.3")
        errs = ['+308,"Cannot change while transient trigger is initiated"', '+0,"No error"']
        cap.psu.query = lambda c: (errs.pop(0) if errs else '+0,"No error"') if c == "SYST:ERR?" else "3.3"
        with mock.patch.object(NZ, "SIN_STOP_S", 0):
            NZ._sin_stop(cap, 1, 3.3)
        self.assertEqual(cap.psu.sent.count("VOLT 3.3,(@1)"), 2)
        cap.psu.query = lambda c: '+308,"Cannot change"'
        with mock.patch.object(NZ, "SIN_STOP_S", 0), self.assertRaises(RuntimeError):
            NZ._sin_stop(cap, 1, 3.3)

    def test_wiring_n6705(self):
        from scope_wave_saver import wiringspec as WS
        for vin in ("3.3", "12"):
            cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin=vin)}], "nsweep": 30}}
            sp = WS.build_spec(cfg)
            psu = next(g for g in sp["groups"] if g.get("name") == "N6705C")
            self.assertEqual(psu["lines"][0][0], "CH1 +")
            self.assertTrue(any("自帶約 3.3 V DC" in n for n in sp["notes"]), sp["notes"])     # ripple board 不可直接並聯
            txt = "\n".join(x for _t, lines in WS.guide_sections(cfg) for x in lines)
            self.assertIn("不吃主機板的電", txt)
            self.assertIn("隔直電容", txt)
        self.assertTrue(any("轉接板切到外部供電" in n for n in WS.build_spec(
            {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3")}], "nsweep": 30}})["notes"]))


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class BoardCalTest(VinSupplyTest):
    """0.154（12-17 使用者：「照你建議」）：22 kHz 以上用空載校正；15 kHz 以下看 VIN 注入成分（不含底噪）"""
    __test__ = True

    def setUp(self):
        import tempfile
        from unittest import mock
        self.dir = tempfile.mkdtemp()
        e = mock.patch.dict(os.environ, SCOPE_ID7_CAL=os.path.join(self.dir, "sub", "cal.json"))
        e.start()
        self.addCleanup(e.stop)

    def _sig(self, f, vpp, ppm=0.0, noise=0.0, dc=3.26, n=200000, win=20e-3):
        t = np.arange(n) * (win / n)
        rng = np.random.default_rng(1)
        return t, dc + vpp / 2 * np.sin(2 * np.pi * f * (1 + ppm * 1e-6) * t + 0.7) + noise * rng.standard_normal(n)

    def test_inj_vpp(self):
        for f in (1e3, 1.5e3, 22e3, 33e3, 1e6):
            for ppm in (0, 13, 50):
                self.assertAlmostEqual(NZ.inj_vpp(*self._sig(f, 0.120, ppm), f), 120, delta=1.0, msg=(f, ppm))
        t, y = self._sig(20e6, 0.120, 30, n=1000000)                          # 實機 1 M 點、50 MS/s
        self.assertAlmostEqual(NZ.inj_vpp(t, y, 20e6), 120, delta=1.0)
        t, y = self._sig(22e3, 0.038, noise=0.006)                            # 12-17 實機 22K：整體 Vpp 66 mV 判到位，其實只有 38
        self.assertGreater(NZ.vin_vpp({"VIN": (t, y)}), 60)
        self.assertAlmostEqual(NZ.inj_vpp(t, y, 22e3), 38, delta=1.0)
        self.assertFalse(NZ.inject_check(NZ.inj_vpp(t, y, 22e3), 120)[0])
        self.assertIsNone(NZ.inj_vpp(*self._sig(1e3, 0.1), 9e6))              # 超過取樣率一半 → 不亂猜

    def test_which_points_use_cal(self):
        self.assertEqual(NZ.cal_missing(NZ.tid_cases(_p(vin="3.3", sup="2")), _p(vin="3.3", sup="2")), [])   # 0.155 預設不用空載校正
        p = _p(vin="3.3", sup="2", cal_from="22K")
        self.assertIsNone(NZ.cal_point(15e3, p))
        self.assertEqual(NZ.cal_point(22e3, p), {})                           # 要用、還沒校正
        self.assertIsNone(NZ.cal_point(22e3, _p(vin="3.3")))                  # N6705 供電不受影響
        self.assertIsNone(NZ.cal_point(22e3, dict(p, cal_from="")))
        self.assertIsNone(NZ.cal_point(30e6, p))                              # > 20 MHz 本來就不注入
        NZ.cal_save(22e3, {"out_v": 0.24, "meas_mv": 120.2, "target_mv": 120.0, "ok": True, "time": "t"})
        self.assertEqual(NZ.cal_point(22e3, p)["out_v"], 0.24)
        self.assertEqual(NZ.cal_point(22e3, dict(p, fg_mv="100")), {})        # 目標改了 → 舊校正不能用
        NZ.cal_save(33e3, {"out_v": 0.8, "meas_mv": 90, "target_mv": 120.0, "ok": False})
        self.assertEqual(NZ.cal_point(33e3, p), {})
        self.assertEqual(NZ.cal_point(22e3, p)["out_v"], 0.24)                # 存別的頻點不會洗掉
        self.assertIn("33K", NZ.cal_missing_text(NZ.cal_missing(NZ.tid_cases(dict(p, freq="15K/22K/33K")), p)))
        cp = dict(p, cal="1", freq="Initial/22K")
        self.assertEqual([c["freq_label"] for c in NZ.tid_cases(cp)], ["22K"])
        self.assertIn("DUT 要拔開", NZ.tid_cases(cp)[0]["point"])
        self.assertFalse(NZ.cal_mode(_p(vin="3.3", cal="1")))                 # 只有 ripple board 供電才有

    def test_run_refuses_without_cal(self):
        cap, p = self._rb(freq="15K/22K", cal_from="22K")
        with self.assertRaisesRegex(RuntimeError, "22K 還沒有空載校正值"):
            NZ.run_begin(cap)
        self.assertEqual(cap.board, [])
        cap.fg.call.assert_not_called()

    def _cal(self, freq, ratio):
        """假的 ripple board：ripple out = T3AFG × ratio(f)"""
        from unittest import mock
        cap, p = self._rb(freq=freq, cal="1", cal_from="22K")
        cap.run_dir, cap._cur_case, cap._trig_how, cap._gap_note, cap._arb_info = self.dir, {}, "", "", {}
        cap.cfg["chans"], cap._nv = {}, mock.Mock(cfg={"on": True}, n={})
        cap._summary, cap._tid_info = mock.Mock(), lambda: None
        cap.links["slave"].call = lambda fn: b"png"
        sent = []
        cap.fg.call = lambda fn: fn(mock.Mock(program=lambda f, v: sent.append(v)))
        with mock.patch.object(NZ, "RB_CHECK_S", 0):
            NZ.run_begin(cap)
        self.assertFalse(cap._nv.cfg["on"])                                  # 沒接 DUT：不認碟
        case = NZ.tid_cases(p)[0]

        def go():
            with mock.patch.object(NZ, "CAL_SETTLE_S", 0), mock.patch.object(
                    NZ, "_cal_shot", lambda c, s: self._sig(case["freq_hz"], sent[-1] * ratio)):
                return NZ.cal_case(cap, 1, 1, case, {"case": "x"}, {"freq_label": case["freq_label"]}, self.dir, lambda *a, **k: None)
        return cap, p, sent, go

    def test_cal_case_converges_and_is_used(self):
        cap, p, sent, go = self._cal("22K", 0.43)
        r = go()
        self.assertEqual(r["verdict"], "N/A")                                # 沒接 DUT，不能寫 PASS
        self.assertAlmostEqual(sent[0], 0.24)
        self.assertAlmostEqual(sent[-1], 0.12 / 0.43, delta=0.003)
        self.assertFalse(cap._n7["fg_on"])
        NZ.run_end(cap)
        self.assertEqual(cap.board[-1][0], False)                            # 校正完關 ripple board 才能接回 DUT
        q = dict(p, cal="0")
        self.assertAlmostEqual(NZ.cal_point(22e3, q)["meas_mv"], 120, delta=1.5)
        case = NZ.tid_cases(q)[0]
        self.assertIn("空載校正 120 mVpp", case["point"])
        res = {}
        self.assertTrue(NZ._inject_on(cap, dict(cap._n7, p=q), case, res))
        self.assertAlmostEqual(sent[-1], NZ.cal_point(22e3, q)["out_v"])     # 正式測試打校正過的振幅
        self.assertAlmostEqual(res["cal"]["target_mv"], 120)

    def test_cal_stops_when_dut_connected(self):
        cap, p, sent, go = self._cal("33K", 0.14)                            # 12-17 實機接著 DUT：33K 只有 0.14 倍
        with self.assertRaisesRegex(RuntimeError, "DUT 好像還接著"):
            go()
        self.assertEqual(len(sent), 1)                                       # 不會一直加大
        self.assertFalse(cap._n7["fg_on"])
        self.assertEqual(NZ.cal_point(33e3, dict(p, cal="0")), {})

    def test_cal_limit(self):
        cap, p, sent, go = self._cal("2.2M", 0.05)                            # 高頻推不上去：停在上限、記 ERROR、不給正式測試用
        self.assertEqual(go()["verdict"], "ERROR")
        self.assertLessEqual(max(sent), NZ.CAL_MAX_V)
        self.assertEqual(NZ.cal_point(2.2e6, dict(p, cal="0")), {})


    # ---- 0.155（12-17 使用者：「用補償電壓方式修改」）：DUT 接著，自動補 T3AFG Vpp
    def _comp(self, freq, vin_of, start=0.24, busy=False, **kw):
        """假的 DUT：VIN 波形 = vin_of(T3AFG Vpp) → (基本波 Vpp, 2 次諧波比例)"""
        from unittest import mock
        cap, p = self._rb(freq=freq, **kw)
        case = NZ.tid_cases(p)[0]
        sent = []
        cap.fg.call = lambda fn: fn(mock.Mock(program=lambda f, v: sent.append(v)))
        st = {"p": p, "vin": 3.3, "rb": True, "busy": busy}
        res = {"fg_out_v": start}
        sent.append(start)

        def shot(_c, _s, ch, _n):
            self.assertEqual(ch, 1)                                          # 看 VIN，不是 ripple out
            v, h2 = vin_of(sent[-1])
            t, y = self._sig(case["freq_hz"], v)
            return t, y + v * h2 / 2 * np.sin(4 * np.pi * case["freq_hz"] * t)
        with mock.patch.object(NZ, "COMP_SETTLE_S", 0), mock.patch.object(NZ, "_cal_shot", shot):
            NZ.compensate(cap, st, case, res, lambda *a, **k: None, 1, "x")
        return res, sent, st

    def test_comp_reaches_target(self):
        res, sent, st = self._comp("22K", lambda v: (v * 0.27, 0.01))        # 只剩 0.27 倍 → 要補到 0.44 Vpp
        self.assertAlmostEqual(sent[-1] * 0.27, 0.12, delta=0.004)
        self.assertEqual(res["comp"]["stop"], "")
        self.assertTrue(all(b <= a * NZ.COMP_STEP + 1e-6 for a, b in zip(sent, sent[1:])), sent)     # 一級一級加
        self.assertEqual(st["comp_out"][22e3], sent[-1])                     # 下一輪從這裡開始

    def test_comp_overshoot_goes_down(self):
        res, sent, _st = self._comp("6.8K", lambda v: (v * 0.65, 0.01))      # 諧振變大 → 往下補
        self.assertLess(sent[-1], sent[0])
        self.assertAlmostEqual(res["comp"]["steps"][-1]["meas_mv"], 120, delta=4)

    def test_comp_stops(self):
        res, sent, _st = self._comp("100K", lambda v: (v * 0.026, 0.0))      # 12-17 實機 100K：0.026 倍 → 到 T3AFG 上限
        self.assertAlmostEqual(max(sent), NZ.COMP_MAX_V)
        self.assertIn("上限 2 Vpp", res["comp"]["stop"])
        res, sent, _st = self._comp("22K", lambda v: (v * 0.26, 0.02 if v < 0.4 else 0.2))      # 0.156：失真只記錄、照補到目標
        self.assertEqual(res["comp"]["stop"], "")
        self.assertIn("失真 20 %", res["comp"]["text"])
        self.assertEqual(res["fg_out_v"], sent[-1])
        res, sent, _st = self._comp("1K", lambda v: (v * 2.5, 0.0))          # 第一級就超出 ±5 % → 減半，不再加
        self.assertIn("超出 3.3 V", res["comp"]["stop"])
        self.assertLess(sent[-1], sent[0])

    # ---- 0.166（12-18 整晚：每 9 個頻點一次，沒跑 fio 碟自己忙、VIN 掉 120 mV → 補償誤判、注入不足 ERROR）
    def _idle(self, means, ref=3.332):
        """假 VIN：每量一次換下一個平均（用完停在最後一個）→ (說明, st, 等了幾次)"""
        from unittest import mock
        cap, p = self._rb(freq="1.5K")
        st = {"p": p, "vin": 3.3, "rb": True, "ref": {"Idle": {"VIN": {"mean": ref}}} if ref else {}}
        seq, waits = list(means), []
        cap.stop_evt = mock.Mock(wait=lambda s: waits.append(s) and False)

        def shot(*_a):
            m = seq.pop(0) if len(seq) > 1 else seq[0]
            t = np.arange(1000) * 2e-8
            return t, np.full(1000, m)
        with mock.patch.object(NZ, "_cal_shot", shot):
            return NZ.idle_wait(cap, st, lambda *a, **k: None, 1, "x"), st, len(waits)

    def test_idle_wait(self):
        self.assertEqual(self._idle([3.33])[0::2], ("", 0))                  # 碟閒著 → 馬上打
        txt, st, n = self._idle([3.212, 3.212, 3.33])                        # 忙完再打
        self.assertEqual((txt, st["busy"], n), ("", False, 2))
        txt, st, n = self._idle([3.212])                                     # 一直忙 → 等滿 60 s 照打、記下來
        self.assertTrue(st["busy"])
        self.assertEqual(n, 12)
        self.assertIn("低 120 mV", txt)
        self.assertEqual(self._idle([3.212], ref=None)[0::2], ("", 0))       # 沒有基準 → 不等
        with self.assertRaises(RuntimeError):
            self._idle([3.52])                                               # 12-18 08:27 實機 VR3 調太高 → 照樣停

    def test_comp_busy_low_side(self):
        """12-18 00:01 實機 1.5K：忙的時候 VIN 中心 3.21 V、120 mVpp ＋ 碟自己的抖動 → 不再減半；高邊不放寬"""
        from unittest import mock
        real = self._sig

        def low(f, v, *a, **k):
            t, y = real(f, v, *a, **k)
            return t, y - y.mean() + 3.18
        for busy, n in ((False, 1), (True, 0)):
            with mock.patch.object(self, "_sig", low):
                res, sent, _st = self._comp("1.5K", lambda v: (v * 0.5, 0.0), busy=busy)
            self.assertEqual("超出" in res["comp"]["stop"], bool(n), res["comp"])
        self.assertAlmostEqual(res["comp"]["steps"][-1]["meas_mv"], 120, delta=4)

    def test_comp_max(self):
        """0.156（12-17 使用者：「先試最大打到多少」）：填 2 → 加到 VIN ±5 % 邊界或 T3AFG 2 Vpp"""
        res, sent, _st = self._comp("1K", lambda v: (v * 0.5, 0.0), comp="2")
        self.assertIn("±5 % 邊界", res["comp"]["stop"])
        x = res["comp"]["steps"]
        self.assertTrue(all(3.135 <= s["min_v"] and s["max_v"] <= 3.465 for s in x), x)      # 過程中也不超出 ±5 %
        self.assertGreater(x[-1]["meas_mv"], 235)                            # 中心 3.26 V → 往下只剩 125 mV
        self.assertTrue(res["comp"]["max"])
        res, sent, _st = self._comp("100K", lambda v: (v * 0.026, 0.0), comp="2")
        self.assertAlmostEqual(sent[-1], 2.0)
        self.assertFalse(NZ.comp_max(_p(vin="3.3", sup="2")))
        self.assertIn("打到最大", NZ.freq_line(_p(vin="3.3", sup="2", comp="2")))

    def test_comp_only_for_ripple_board(self):
        self.assertTrue(NZ.comp_on(_p(vin="3.3", sup="2")))
        for kw in (dict(vin="3.3"), dict(vin="12", sup="2"), dict(vin="3.3", sup="2", comp="0"), dict(vin="3.3", sup="2", cal="1")):
            self.assertFalse(NZ.comp_on(_p(**kw)), kw)


for _n in [n for n in dir(VinSupplyTest) if n.startswith("test_")]:          # 只借 _rb／_cap，不重跑父類別的測試
    setattr(BoardCalTest, _n, None)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class ScopeFftTest(unittest.TestCase):
    """0.150（12-17 使用者：「Scopewave 同步 all in test」）：示波器 F1–F8 開 FFT、打 noise 前 3 次平均原始 FFT"""

    def _cap(self, fft="1"):
        import tempfile
        import threading
        from types import SimpleNamespace
        from scope_wave_saver import lecroy as L
        bus = L.SimBus()
        bus.steady = {"vin": 3.3, "noise": None}

        class _Ln:
            def __init__(self, model):
                self.model, self.dev, self.fail = model, L.SimScope("SIM", model, bus=bus), set()
                self.dev.open()

            def call(self, fn, *a):
                return fn(self) if self.fail else fn(self.dev, *a)

            def w(self, c):
                return self.dev.w(c)

            def q(self, c):
                return self.dev.q(c)

            def read_raw_wave(self, tr):                     # fail：這些軌跡讀不到
                if tr in self.fail:
                    raise RuntimeError("逾時")
                return self.dev.read_raw_wave(tr)

            def screen_png(self):
                return self.dev.screen_png()

            def wait_up(self, *_a):
                return True
        logs = []
        ln = {"master": _Ln("8208HD"), "slave": _Ln("6104B")}
        bus.dir = "steady"
        chans = {"8208HD": list(enumerate(("CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"), 1)),
                 "6104B": list(enumerate(("VIN", "VBUS", "BUSPG", "VSTR"), 1))}
        cap = SimpleNamespace(links=ln, cfg={"chans": chans}, log=logs.append, stop_evt=threading.Event(), run_dir=tempfile.mkdtemp())
        st = {"p": _p(fft=fft), "skip": (), "dwell": 0.0, "base": None}
        return cap, st, logs, bus

    def _sigs(self, cap):
        from scope_wave_saver.lecroy import parse_wavedesc
        w = {}
        for ln in cap.links.values():
            for ch, _nm in cap.cfg["chans"][ln.model]:
                w[(ln.model, ch)] = parse_wavedesc(ln.read_raw_wave(f"C{ch}"))[:2]
        return NZ.named(w, cap.cfg["chans"], "8208HD", "6104B")

    def test_setup_all_11_and_restore(self):
        cap, st, logs, _bus = self._cap()
        b = cap.links["slave"]
        for c in ('F1.MathMode = "OneOperator"', 'F1.Operator1 = "Product"', 'F1.Source1 = "C1"', 'F1.Source2 = "C4"', "F1.View = True"):
            b.w(f"VBS 'app.Math.{c}'")
        NZ.fft_setup(cap, st)
        its = st["fft"]["items"]
        self.assertEqual([i["sig"] for i in its], list(NZ.FFT_SIGS))
        self.assertFalse([i for i in its if i.get("err") or i.get("warn")], logs)
        self.assertNotIn("F1", [i["slot"] for i in its if i["scope"] == "B"])       # 功率 P 用的 F1 不動
        self.assertEqual(cap.links["master"].dev.math[("F1", "OPERATOR1")], "FFT")
        self.assertEqual(cap.links["master"].dev.math[("F8", "VIEW")], "True")       # 畫面上看得到
        NZ.fft_restore(cap, st)
        self.assertIsNone(st["fft"])
        self.assertEqual(cap.links["master"].dev.math[("F1", "VIEW")], "False")
        self.assertEqual(b.dev.math[("F1", "OPERATOR1")], "Product")
        self.assertEqual(b.dev.math[("F1", "VIEW")], "True")

    def test_param_0_pc_only(self):
        cap, st, _l, _b = self._cap(fft="0")
        NZ.fft_setup(cap, st)
        self.assertIsNone(st["fft"])
        self.assertIsNone(NZ.read_scope(cap, st))
        self.assertEqual(cap.links["master"].dev.math, {})
        self.assertTrue(NZ.scope_fft_on({}))                                         # 舊設定檔沒有這欄 → 開（同 All in Test 預設）

    def _base(self, cap, st):
        n = []

        def shot(_c, _s, _ph, _f, _w, _p_, main=False, save=True):
            n.append(save)
            from scope_wave_saver.lecroy import parse_wavedesc
            w = {(ln.model, ch): parse_wavedesc(ln.read_raw_wave(f"C{ch}"))[:2]
                 for ln in cap.links.values() for ch, _nm in cap.cfg["chans"][ln.model]}
            return w, [], {}, None, None, True
        from unittest import mock
        with mock.patch.object(NZ, "_shot", side_effect=shot):
            NZ.baseline(cap, st, 1, lambda *_a, **_k: None)
            NZ.baseline(cap, st, 2, lambda *_a, **_k: None)                          # 只抓一次
        return n

    def test_workload_has_own_baseline(self):
        """0.161（12-17 使用者：「workload也要有無noise on ，才可比對」）：Idle、Workload 各 3 次沒打 noise；Workload 抓完一定停 fio"""
        from unittest import mock
        cap, st, logs, _bus = self._cap()
        st["wl"] = True
        NZ.fft_setup(cap, st)
        with mock.patch.object(NZ, "wl_begin", return_value=("H", True, "Seq")), mock.patch.object(NZ, "WARMUP_S", 0.0), \
                mock.patch.object(NZ, "wl_stop", return_value=({"write": 1595.5}, "")) as stop:
            self.assertEqual(self._base(cap, st), [True, False, False] * 2)
        stop.assert_called_once_with("H")
        for d in ("原始FFT", "原始FFT_Workload"):
            self.assertEqual(len([x for x in os.listdir(os.path.join(cap.run_dir, d)) if x.endswith(".csv")]), 11)
        self.assertEqual((set(st["ref"]), st["wl_perf0"]["write"]), ({"Idle", "Workload"}, 1595.5))
        self.assertIsNot(st["base_wl"], st["base"])
        self.assertAlmostEqual(st["ref"]["Workload"]["VIN"]["mean"], 3.3, delta=0.02)
        cap, st, logs, _bus = self._cap()                                            # 沒有測試主機 → Idle 照抓、Workload N/A
        st["wl"] = True
        with mock.patch.object(NZ, "wl_begin", return_value=(None, False, "沒有測試主機")):
            self.assertEqual(self._base(cap, st), [True, False, False])
        self.assertEqual(st["base_wl"], {})
        self.assertTrue(any("Workload 段比對 N/A" in x for x in logs), logs)

    def test_ref_table(self):
        lv = lambda m, lo, v: {"VIN": {"mean": m, "min": lo, "vpp_mv": v}, "CORE": {"mean": 0.74, "min": 0.7, "vpp_mv": v / 2}}   # noqa: E731
        r = {"case": 1, "freq_hz": 1e3, "freq_label": "1K", "rec": "PASS", "base_wl": True,
             "levels": {"Idle": lv(3.325, 3.25, 146), "Workload": lv(3.19, 3.05, 230)},
             "ref": {"Idle": lv(3.331, 3.31, 40), "Workload": lv(3.192, 3.126, 103)},
             "wl_perf": {"write": 1580.0}, "wl_perf0": {"write": 1595.0}}
        rows = NZ.ref_rows([r, {"case": 0, "freq_hz": None}])
        self.assertEqual([x[2] for x in rows], ["Idle", "Workload"])
        self.assertEqual(rows[1][3:6], ["3.192 → 3.190", "3.126 → 3.050", "103 → 230"])
        self.assertEqual((rows[0][-1], rows[1][-1]), ("—", "1595 → 1580（-0.9 %）"))
        self.assertEqual({len(x) for x in rows}, {len(NZ.REF_HEAD)})
        self.assertIn("VIN 最低", "".join(NZ.REF_HEAD))
        self.assertIn("最低 3.050／3.126 V", NZ.ref_text("Workload", r["levels"]["Workload"], r["ref"]["Workload"]))
        self.assertEqual(NZ.ref_rows([dict(r, ref={})]), [])                        # 舊結果沒有基準 → 不出這張表

    def test_baseline_then_compare_scope_to_scope(self):
        cap, st, logs, bus = self._cap()
        NZ.fft_setup(cap, st)
        self.assertEqual(self._base(cap, st), [True, False, False])
        self.assertEqual(len([x for x in os.listdir(os.path.join(cap.run_dir, "原始FFT")) if x.endswith(".csv")]), 11)
        bus.noise = (10e3, 0.12)
        bus.steady["noise"] = (10e3, 0.12)
        d = NZ.measure(self._sigs(cap), 10e3, base=st["base"], scope=NZ.read_scope(cap, st))
        f = {x["src"]: x for x in d["ffts"]}
        self.assertEqual({x["base"]["by"] for x in d["ffts"]}, {"示波器 FFT"}, logs)
        self.assertAlmostEqual(f["VIN"]["scope"]["amp_at_inj"], 0.06, delta=0.015)
        self.assertGreater(f["VIN"]["base"]["delta_db"], 20)
        self.assertIsNotNone(f["VBUS"]["atten_db"])
        self.assertEqual(len(FFT.rows_multi([{"case": 7, "freq_hz": 10e3, "ffts": d["ffts"]}])), 11)
        self.assertIn("示波器 FFT 11 路", NZ.phase_text("Idle", d))

    def test_zoom_restored_after_overlay(self):
        """12-17 實機：疊圖 Zoom 沒還原 → 下一個頻點「頻譜點數不足」、讀不到注入頻率"""
        cap, st, logs, bus = self._cap()
        NZ.fft_setup(cap, st)
        self._base(cap, st)
        for hz in (1e3, 10e3, 50e3):
            bus.steady["noise"] = (hz, 0.12)
            d = NZ.measure(self._sigs(cap), hz, base=st["base"], scope=NZ.read_scope(cap, st))
            for f in d["ffts"]:
                self.assertFalse(f.get("err"), (hz, f["src"], f.get("err")))
                self.assertIsNotNone(f["scope"]["amp_at_inj"], (hz, f["src"]))
            c = st["fft"]
            c["F"].shot_plan(c["devs"], c["items"], d["ffts"], hz, cap.run_dir, f"z{hz:g}")
        self.assertFalse([x for x in logs if "讀回失敗" in x])

    def test_zoomed_segment_is_never_used(self):
        cap, st, logs, _bus = self._cap()
        NZ.fft_setup(cap, st)
        st["freqs"] = [1e3]
        NZ.fs_check(cap, st, {(ln.model, 1): __import__("scope_wave_saver.lecroy", fromlist=["x"]).parse_wavedesc(
            ln.read_raw_wave("C1"))[:2] for ln in cap.links.values()})
        it = next(i for i in st["fft"]["items"] if i["sig"] == "VIN")
        b = cap.links["slave"]
        b.w(f"VBS 'app.Math.{it['slot']}.Zoom.HorScale = 400'")
        b.w(f"VBS 'app.Math.{it['slot']}.Zoom.HorCenter = 10000'")
        x = NZ.read_scope(cap, st)["VIN"]
        self.assertIsNone(x["spec"])
        self.assertIn("不是全頻", x["err"])

    def test_saturated_fft_reread_then_dropped(self):
        """12-17 實機：8208HD 偶爾整段飽和（GPIO FFT 讀成 8 V）→ 重讀；還是壞 → 只有這次不用，下次照讀"""
        import numpy as np
        from scope_wave_saver.lecroy import encode_wavedesc
        for n_bad in (1, 2):
            cap, st, logs, _bus = self._cap()
            NZ.fft_setup(cap, st)
            it = next(i for i in st["fft"]["items"] if i["sig"] == "GPIO")
            dev = cap.links["master"].dev
            good, left = dev.read_raw_wave, [n_bad]

            def rd(tr):
                if tr == it["slot"] and left[0]:
                    left[0] -= 1
                    return encode_wavedesc(np.full(2000, 8.0), 50.0, 0.0, "V", 0, "8208HD")
                return good(tr)
            dev.read_raw_wave = rd
            x = NZ.read_scope(cap, st)["GPIO"]
            self.assertEqual(x["spec"] is None, n_bad == 2, x["err"])
            self.assertIsNotNone(NZ.read_scope(cap, st)["GPIO"]["spec"])
            self.assertFalse(it.get("err"))

    def test_flat_noise_floor_is_not_saturation(self):
        """12-17 實機第 7 輪：1 V/div 的頻譜 99 % 的點都是同一個底噪碼 → 是正常讀值，不能當飽和丟掉"""
        import numpy as np
        from scope_wave_saver.lecroy import encode_wavedesc
        cap, st, logs, _bus = self._cap()
        NZ.fft_setup(cap, st)
        a = np.full(20000, 1.4e-4)
        a[20] = 0.0566
        for ln in cap.links.values():
            ln.dev.read_raw_wave = lambda tr: encode_wavedesc(a, 50.0, 0.0, "V", 0, "x")
        out = NZ.read_scope(cap, st)
        self.assertEqual([s for s, x in out.items() if x["spec"] is None], [], logs)

    def test_memory_depth_raised_and_restored(self):
        cap, st, logs, _bus = self._cap()
        a, b = cap.links["master"].dev, cap.links["slave"].dev
        b.mem = 20e3
        NZ.mem_setup(cap, st)
        self.assertEqual((a.mem, b.mem), (1e6, 1e6))
        self.assertEqual(len([x for x in logs if "記憶體深度" in x]), 1)                 # 本來就夠的那台不動
        NZ.mem_restore(cap, st)
        self.assertEqual((a.mem, b.mem), (1e6, 20e3))

    def test_low_sample_rate_is_reported(self):
        cap, st, logs, _bus = self._cap()
        st["freqs"] = [1e3, 20e6]
        t = [i * 1e-6 for i in range(100)]
        NZ.fs_check(cap, st, {("6104B", 1): (t, t), ("6104B", 2): (t, t)})
        self.assertEqual(len(logs), 1)
        self.assertIn("⚠ 6104B 實際取樣率 1 MS/s", logs[0])

    def test_one_slot_unreadable_falls_back_to_pc(self):
        cap, st, logs, bus = self._cap()
        NZ.fft_setup(cap, st)
        self._base(cap, st)
        slot = next(i["slot"] for i in st["fft"]["items"] if i["sig"] == "VBUS")
        cap.links["slave"].fail = {slot}
        bus.steady["noise"] = (10e3, 0.12)
        sigs = self._sigs(cap)
        d = NZ.measure(sigs, 10e3, base=st["base"], scope=NZ.read_scope(cap, st), limit_db=1.0)
        f = {x["src"]: x for x in d["ffts"]}
        self.assertEqual(f["VBUS"]["base"]["by"], "本機 FFT")
        self.assertIn("讀回失敗", f["VBUS"]["err"])
        self.assertIsNotNone(f["VBUS"]["atten_db"])                                  # 兩邊都用本機 FFT
        self.assertEqual(f["VIN"]["base"]["by"], "示波器 FFT")
        n = len(logs)
        NZ.read_scope(cap, st)                                                       # 壞掉的槽位不再讀（不重複等逾時）
        self.assertEqual(len(logs), n)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class UnifyFlowTest(unittest.TestCase):
    """0.149（12-17 使用者：「M2 一律主版供電，其他流程統一」「都用 PWRSW 正常開關機」）：同 All in Test 0.334——
    噪訊中主機開著 rescan 只看（不 link reset、不重開、不停止）；注入關掉後再 rescan，認不到 → link reset →
    還是認不到 → 照「認不到時」PWR_SW 重開主機；要 link reset／重開才認到 = FAIL"""

    def _cap(self, during, after_first, lr_after, gate_fail="next", stop_on_drop=True):
        import threading
        from scope_wave_saver import capture as C
        from scope_wave_saver import nvmecheck as NVC
        cap = C.Capture.__new__(C.Capture)
        cap.logs = []
        cap.log = cap.logs.append
        cap.cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": {"vin": "3.3"}}]}}
        cap._arb_on = lambda: True
        cap._is_pwrdis = lambda: False
        cap.psu = None
        cap.stop_evt = threading.Event()
        cap._nohot, cap._nohot_seq, cap._hostoff, cap._pw = None, None, None, None
        cap.gate_fails, cap.reboots, cap.events = [], [], []
        cap.emit = lambda k, d: cap.events.append(k)
        cap._hold_output = False

        def reboot(log, stop_evt, **kw):
            cap.reboots.append(kw)
            nv.state = NVC.OK
            return True, "OS 關機 → PWR_SW 開機，測試主機連回"
        cap.cfg["nvme"] = {"gate": True, "gate_s": 0.2, "gate_fail": gate_fail, "reboot": reboot, "reboot_each": reboot}

        class _NV:
            enabled = True
            n = {"stop_on_drop": stop_on_drop}

            def __init__(self):
                self.kicks, self.job, self.state = [], None, during

            def kick(self, seq, phase, delay=0.0):
                self.kicks.append(phase)
                self.job = seq
                return True

            def pending(self, seq=None):
                return self.job is not None and (seq is None or self.job == seq)

            def wait(self, seq):
                self.job = None
                r = self.state
                ok = r == NVC.OK
                return {"result": r, "found": int(ok), "link": "32.0 GT/s x4" if ok else "",
                        "drives": [{"link": "32.0 GT/s x4"}] if ok else [], "attempts": 1, "seq": seq}

            def link_reset_check(self, seq, bdfs=None):
                self.kicks.append("link reset")
                self.state = lr_after
                return True, "Secondary Bus Reset → rescan", self.wait(seq)
        nv = _NV()
        cap._nv = nv
        cap._after_first = after_first
        return cap, NVC

    def _run(self, cap):
        """run_case 裡的順序：噪訊中 kick → collect(gate=False) → 關注入 → kick → collect（含 link reset／重開）"""
        cap._nvme_kick(1, "雜訊注入中（主機開著）", 0.0)
        during = cap._nvme_collect(1, None, gate=False)
        cap._nv.state = cap._after_first                     # 關注入後碟自己回來了沒
        cap._nvme_kick(1, "注入關掉後（主機開著）", 0.0)
        after = cap._nvme_collect(1, None)
        return during, after

    # ---- 0.169（12-18 使用者：「進行每個test case 前正常認碟後，才開始noise on 這樣才有意義」）
    def _pre(self, states, gate_fail="next", lr=None, rb=None, cw0=0):
        """states = 依序每次認碟的結果；lr／rb = link reset／重開主機後變成什麼 → (cap, pre_check 回傳 或 "停")"""
        import tempfile
        from unittest import mock
        from scope_wave_saver.capture import Stopped
        cap, NVC = self._cap(NVC_OK, NVC_OK, NVC_OK, gate_fail=gate_fail)
        q, nv = list(states), cap._nv

        def one(seq, r=None):
            r = r or (q.pop(0) if len(q) > 1 else q[0])
            cw = {"hot": 2, "ro": 8}.get(r, 0)
            res = {"hot": NVC.SMART_WARN, "ro": NVC.SMART_WARN}.get(r, r)
            n = int(res not in (NVC.DROP, NVC.ERR))
            return {"result": res, "found": n, "link": {NVC.DOWN_SPEED: "Gen4 x4"}.get(res, "Gen5 x4") if n else "", "attempts": 1,
                    "seq": seq, "detail": "", "drives": [{"smart_cw": cw, "dev": "/dev/nvme0n1"}] if n else []}

        def wait(seq):
            nv.job = None
            return one(seq)

        def link_reset(seq, bdfs=None):
            nv.kicks.append("link reset")
            q[:] = [lr or q[0]]
            return True, "SBR", one(seq)

        def reboot(log, stop_evt, **kw):
            cap.reboots.append(kw)
            q[:] = [rb or q[0]]
            return True, "PWR_SW 開機"
        nv.wait, nv.link_reset_check = wait, link_reset
        cap.cfg["nvme"]["reboot"] = reboot
        cap._pre_nvme = {"drives": [{"smart_cw": cw0}]}
        cap.run_dir = tempfile.mkdtemp()
        with open(os.path.join(cap.run_dir, "run_info.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with mock.patch.object(NZ, "PRE_POLL_S", 0.01), mock.patch.object(NZ, "PRE_COOL_S", 0.3), mock.patch.object(NZ, "_vin_back", lambda *a: False):
            try:
                r = NZ.pre_check(cap, {}, 2, lambda *a, **k: None, "Case 01 1K")
            except Stopped:
                r = "停"
        return cap, r

    def test_pre_ok(self):
        cap, r = self._pre([NVC_OK])
        self.assertEqual(r, ("OK Gen5 x4", ""))
        self.assertEqual((cap._nv.kicks, cap.reboots), (["打 noise 前（主機開著）"], []))

    def test_pre_drop_link_reset(self):
        cap, r = self._pre([NVC_DROP], lr=NVC_OK)
        self.assertEqual(r[0], "OK Gen5 x4")
        self.assertIn("link reset 後正常才打", r[1])
        self.assertEqual(cap.reboots, [])

    def test_pre_drop_reboot(self):
        cap, r = self._pre([NVC_DROP], rb=NVC_OK)
        self.assertIn("PWR_SW 重開主機 後正常才打", r[1])
        self.assertEqual(len(cap.reboots), 1)

    def test_pre_speed_down_not_accepted(self):
        """以前「降速」算認到、照打；現在要救到 Gen5 才打"""
        from scope_wave_saver import nvmecheck as NVC
        cap, r = self._pre([NVC.DOWN_SPEED], lr=NVC_OK)
        self.assertIn("降速", r[1])
        self.assertIn("link reset", cap._nv.kicks)

    def test_pre_cannot_recover_stops(self):
        import json
        cap, r = self._pre([NVC_DROP])
        self.assertEqual(r, "停")
        self.assertEqual(len(cap.reboots), NZ.PRE_REBOOTS)
        self.assertTrue(cap.stop_evt.is_set() and cap._hold_output)
        with open(os.path.join(cap.run_dir, "run_info.json"), encoding="utf-8") as f:
            self.assertIn("這個頻點沒打", json.load(f)["n7_stop"])

    def test_pre_keep_scene_no_reboot(self):
        """「認不到時」= 停止（留現場）→ link reset 照做，不重開主機"""
        cap, r = self._pre([NVC_DROP], gate_fail="stop", rb=NVC_OK)
        self.assertEqual((r, cap.reboots), ("停", []))

    def test_pre_hot_waits(self):
        cap, r = self._pre(["hot", "hot", NVC_OK])
        self.assertIn("等降溫", r[1])
        self.assertNotIn("link reset", cap._nv.kicks)
        cap, r = self._pre(["hot"])                                   # 一直降不下來 → 停，不重開主機
        self.assertEqual((r, cap.reboots), ("停", []))

    def test_pre_old_warning_accepted(self):
        """開跑前就有的非溫度警告 → 不擋；測試中才出現的 → 停"""
        self.assertEqual(self._pre(["ro"], cw0=8)[1][1], "")
        self.assertEqual(self._pre(["ro"])[1], "停")

    def test_pre_host_offline_waits(self):
        from scope_wave_saver import nvmecheck as NVC
        cap, r = self._pre([NVC.ERR, NVC.ERR, NVC_OK])
        self.assertIn("等測試主機連回", r[1])
        self.assertEqual(cap.reboots, [])

    def test_pre_before_noise_on(self):
        """順序：基準 → 認碟 → 等碟閒 → 打 noise"""
        import inspect
        src = inspect.getsource(NZ.run_case)
        pos = [src.index(x) for x in ("baseline(cap", "pre_check(cap", "idle_wait(cap", "_inject_on(cap")]
        self.assertEqual(pos, sorted(pos))

    def test_during_noise_drop_only_observed(self):
        cap, NVC = self._cap(NVC_DROP, NVC_DROP, NVC_DROP)
        cap._nvme_kick(1, "雜訊注入中（主機開著）", 0.0)
        d = cap._nvme_collect(1, None, gate=False)
        self.assertEqual(d["result"], NVC.DROP)
        self.assertEqual(cap._nv.kicks, ["雜訊注入中（主機開著）"])          # 沒 link reset
        self.assertEqual(cap.reboots, [])                                     # 沒重開主機
        self.assertFalse(cap.stop_evt.is_set())                               # 勾「掉盤停止」也不停（注入還沒關）
        self.assertNotIn("nvme_drop", cap.events)
        self.assertFalse(cap._hold_output)

    def test_back_by_itself_after_noise_pass(self):
        cap, NVC = self._cap(NVC_OK, NVC_OK, NVC_OK)
        during, after = self._run(cap)
        self.assertEqual(NZ.cycle_verdict(after, during), ("PASS", "注入關掉後重掃認到碟"))
        self.assertEqual(NZ.link_verdict(during)[0], "PASS")
        self.assertEqual(cap.reboots, [])

    def test_link_reset_recovers_fail(self):
        cap, NVC = self._cap(NVC_DROP, NVC_DROP, NVC_OK)
        during, after = self._run(cap)
        self.assertEqual(NZ.link_verdict(during)[0], "FAIL")
        rec, note = NZ.cycle_verdict(after, during)
        self.assertEqual(rec, "FAIL")
        self.assertIn("link reset 後認到", note)
        self.assertEqual(after["_recover"], "link reset")
        self.assertEqual(cap.reboots, [])                                     # link reset 就回來 → 不重開主機
        self.assertEqual(cap._nv.kicks, ["雜訊注入中（主機開著）", "注入關掉後（主機開著）", "link reset"])
        self.assertEqual(SV.id7_merge_verdict(NZ.link_verdict(during)[0], rec), "FAIL")

    def test_pwrsw_reboot_recovers_fail(self):
        cap, NVC = self._cap(NVC_DROP, NVC_DROP, NVC_DROP, stop_on_drop=False)    # ④「掉盤時停止」預設不勾
        during, after = self._run(cap)
        rec, note = NZ.cycle_verdict(after, during)
        self.assertEqual(rec, "FAIL")
        self.assertIn("PWR_SW 重開主機", note)
        self.assertIn("認到", note)
        self.assertEqual(len(cap.reboots), 1)                                 # 照「認不到時」= 記 FAIL、繼續 → 重開
        self.assertEqual(after["reboot"]["after"], NVC.OK)
        self.assertEqual(cap.gate_fails, [1])
        self.assertEqual(after["_recover"], "PWR_SW 重開主機")
        self.assertFalse(cap.stop_evt.is_set())

    def test_link_down_during_noise_but_back_after_is_still_fail(self):
        """噪訊中認不到、關注入後自己回來：噪訊中 link FAIL → 總判 FAIL（同 All in Test 噪訊中 link 為主）"""
        cap, NVC = self._cap(NVC_DROP, NVC_OK, NVC_OK)
        during, after = self._run(cap)
        self.assertEqual(NZ.cycle_verdict(after, during)[0], "PASS")
        self.assertEqual(SV.id7_merge_verdict(NZ.link_verdict(during)[0], "PASS"), "FAIL")

    def test_no_check_na(self):
        self.assertEqual(NZ.cycle_verdict(None, None)[0], NA_)
        self.assertEqual(NZ.cycle_verdict(None, {"result": "OK"})[0], NA_)
        self.assertEqual(NZ.cycle_verdict({"result": "連線失敗", "detail": "x"}, None)[0], NA_)

    def test_run_case_order(self):
        """run_case：噪訊中 collect(gate=False) 在 finally 關注入之前；注入關掉後才 collect（會救）"""
        import inspect
        src = inspect.getsource(NZ.run_case)
        i_nf = src.index("_nvme_collect(seq, prog, gate=False)")
        i_off = src.index("_inject_off(cap, st")
        i_af = src.index("after = cap._nvme_collect(seq, prog)")
        self.assertLess(i_nf, i_off)
        self.assertLess(i_off, i_af)


NVC_OK, NVC_DROP, NA_ = "OK", "掉盤", "N/A"


class FftShotReportTest(unittest.TestCase):
    """0.150（12-17 使用者「加入」）：示波器 FFT 疊圖放進報告的 case 段"""

    def test_case_section_has_fft_shots(self):
        import tempfile
        from PIL import Image
        from scope_wave_saver import report as RP
        from u2core import htmlreport as HR
        run = tempfile.mkdtemp()
        d = os.path.join(run, "0002_Case07")
        os.makedirs(d)
        rng = np.random.default_rng(0)
        for fn in ("畫面_上下", "Idle_A_FFT", "Idle_B_FFT", "Workload_A_FFT"):
            Image.fromarray(rng.integers(0, 255, (400, 1600, 3), dtype=np.uint8)).save(os.path.join(d, f"0002_TID7_Case07_Loop1_{fn}.png"))
        js = {"seq": 2, "noise7": {"verdict": "PASS"}, "arb": {"channels": [{"case": "07", "case_label": "10K"}]}}
        cs = RP._cases(run, [js], [], lambda r, n: "", [[2, "Test ID 7", "07", "10K", "", "", "PASS"]])
        ex = [(c, p) for c, p in cs[0]["extra_images"] if c.startswith("示波器 FFT 實圖")]
        self.assertEqual([c.split("（")[0] for c, _p2 in ex],
                         ["示波器 FFT 實圖 · Idle · 主 8208HD", "示波器 FFT 實圖 · Idle · 輔 6104B",
                          "示波器 FFT 實圖 · Workload · 主 8208HD"])                  # 沒有的那張（Workload 輔）不放
        for _c, p in ex:
            with Image.open(p) as im:
                self.assertLessEqual(im.width, 1280)
        out = os.path.join(run, "r.html")
        HR.write_summary(out, "Test ID 7", embed=True, cases=cs, header=False)
        html = open(out, encoding="utf-8").read()
        self.assertEqual(html.count("<figcaption>示波器 FFT 實圖"), 3)
        self.assertEqual(html.count("data:image/jpeg"), 3)
        self.assertTrue(os.path.getsize(os.path.join(d, "0002_TID7_Case07_Loop1_Idle_A_FFT.png")) > 0)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class ReportTest(unittest.TestCase):
    def _res(self, case, f, lab, rec="PASS"):
        t = np.arange(4096) / 2e6
        y = 3.3 + (0.06 * np.sin(2 * np.pi * f * t) if f else np.zeros_like(t))
        d = NZ.measure({"VIN": (t, y, "B", 1)}, f)
        return {"seq": case + 1, "noise7": NZ._jsonable({
            "case": case, "freq_hz": f, "freq_label": lab, "point": "x", "rec": rec, "notes": "n",
            "link": "32.0 GT/s x4 · bound", "link_rec": "PASS", "link_disp": "PASS", "cycle_rec": "PASS",
            "phases": {"Idle": d}, "skip": [], "inj_text": "T3AFG 正弦 120 mVpp", "vin_vpp_mv": 120.0, "inj_ok": "到位",
            "wl_name": "Idle"})}

    def test_tables(self):
        caps = [self._res(7, 10e3, "10K"), self._res(0, None, "Initial")]
        tabs = NZ.report_tables(caps)
        titles = [t[0] for t in tabs]
        self.assertTrue(titles[0].startswith("Test ID 7 · Noise on VIN 總表"))
        self.assertTrue(any("Noise on power rail with VIN" in x for x in titles), titles)
        self.assertTrue(any("FFT" in x for x in titles))
        self.assertTrue(all(len(t) == 4 for t in tabs))
        rows = tabs[0][2]
        self.assertEqual([r[0] for r in rows], ["00", "07"])        # 照 case 編號排
        self.assertEqual(rows[1][9], "PASS")

    def test_report_wording(self):
        """0.157：注入寫實際輸出、VIN 寫注入成分、結論寫注入不足與 Workload 沒跑"""
        r = dict(self._res(13, 100e3, "100K")["noise7"], inj_target_mv=120.0, vin_inj_mv=40.6, vin_vpp_mv=84.0,
                 comp={"out_v": 2.0, "max": True}, wl_note="/dev/nvme0n1：這顆碟有分割區")
        self.assertEqual(NZ.inj_desc(r), "T3AFG 正弦 2000 mVpp → VIN 打到最大")
        self.assertEqual(NZ.inj_desc(dict(r, comp={"out_v": 0.24})), "T3AFG 正弦 240 mVpp → VIN 目標 120 mVpp")
        self.assertEqual(NZ.inj_desc({"inj_text": "不注入（基準）"}), "不注入（基準）")
        self.assertEqual(NZ.vin_desc(r), "40.6 mVpp（整體含底噪 84）")
        self.assertEqual(NZ.vin_desc({"vin_vpp_mv": 120.0}), "120.0 mVpp")
        n = NZ.conclusion_notes([r])
        self.assertIn("100K 41 mVpp", n[0])
        self.assertIn("Workload 沒有跑（這顆碟有分割區）", n[1])
        self.assertEqual(NZ.conclusion_notes([dict(r, vin_inj_mv=119.0, wl_perf={"write": 1600.0})]), [])
        from scope_wave_saver import report as RP
        k = RP._key_of_base(7, "100K", [{"noise7": r}])
        self.assertTrue(k.startswith("VIN 41 mVpp（打到最大）"), k)

    # ---- 0.167（12-18 使用者「報告會記錄每頻點 效能」「Workload 條件/設定，也要加入報告說明」）
    def _rd(self, seq, case, f, lab, mb, temp=60, crit=0, wt=(5, 5), **kw):
        js = self._res(case, f, lab)
        js["seq"] = seq
        js["noise7"].update({"wl_name": NZ.WL_READ_NAME, "wl_s": 300.4, "wl_note": "fio JSON bw_bytes（Workload 擷取期間平均）",
                             "wl_perf": {"write": None, "read": mb, "read_iops": mb * 7.63, "read_lat_us": 8.36e6 / mb},
                             "wl_perf0": {"write": None, "read": 10217.0, "read_iops": 77947.0, "read_lat_us": 818.0}}, **kw)
        js["nvme"] = {"health": {"smart": {"temp": temp, "crit_warn": crit, "warn_temp": wt[1]}},
                      "health_prev": {"smart": {"warn_temp": wt[0]}}, "drives": [{"dev": "/dev/nvme0n1"}]}
        js["arb"] = {"channels": [{"wl": "1", "wl_rw": "R", "wl_s": "300"}]}
        return js

    def _caps_rd(self):
        return [self._rd(1, 0, None, "Initial", 8813.0, 76, 2, (0, 4)), self._rd(2, 1, 1e3, "1K", 9764.0, 61, 0, (4, 5)),
                self._rd(3, 0, None, "Initial", 10210.0), self._rd(4, 1, 1e3, "1K", 10215.0)]

    def _tab(self, caps, key):
        t = [x for x in NZ.report_tables(caps) if key in x[0]]
        self.assertEqual(len(t), 1, key)
        return t[0]

    def test_perf_per_freq(self):
        """一個頻點一列、各輪並排；基準 = 開跑前沒打 noise，不是過熱的 Initial；過熱的那一輪標出來"""
        _t, h, rows, _o = self._tab(self._caps_rd(), "每頻點 Workload 效能")
        self.assertEqual(h[2:4], ["第 1 輪", "第 2 輪"])
        self.assertEqual([r[2:4] for r in rows], [["8813", "10210"], ["9764", "10215"]])
        self.assertEqual(rows[1][h.index("最低比沒打 noise")], "-4.4 %")
        self.assertEqual([r[-1] for r in rows], ["第 1 輪", "第 1 輪"])

    def test_perf_many_rounds(self):
        caps = [self._rd(i + 1, 1, 1e3, "1K", 10000.0 + i) for i in range(NZ.PERF_ROUNDS + 1)]
        _t, h, rows, _o = self._tab(caps, "每頻點 Workload 效能")
        self.assertNotIn("第 1 輪", h)
        self.assertEqual(rows[0][h.index("次數")], NZ.PERF_ROUNDS + 1)

    def test_read_tables_not_na(self):
        """讀的時候 All in Test「Sequential」表以前整張 N/A；摘要的降幅以前跟過熱的 Initial 比，衰減變成 +10.8 %"""
        caps = self._caps_rd()
        _t, h, rows, _o = self._tab(caps, "Test ID 7 · " + NZ.WL_READ_NAME)
        self.assertEqual(h[2], "Read Performance MB/s")
        self.assertEqual([r[2] for r in rows], [8813, 10210, 9764, 10215])
        self.assertEqual(rows[2][3], "-4.43 %")
        _t, h, rows, _o = self._tab(caps, "Workload performance")
        self.assertEqual(rows[2][h.index("與沒打 noise 差 %")], "-4.4 %")
        _t, h, rows, _o = self._tab(caps, "效能報告摘要")
        self.assertEqual((rows[0][1], rows[0][4]), (10217.0, "-4.4 %"))
        from scope_wave_saver import report as RP
        self.assertEqual(dict(RP._n7_kvs(caps[1]["noise7"]))["Workload"], "Seq Read 128K QD64　Read 9764 MB/s")

    def test_write_tables_unchanged(self):
        """寫、沒有開跑前基準（舊資料）→ All in Test 正式表原樣"""
        js = self._rd(1, 1, 1e3, "1K", 1.0)
        js["noise7"].update(wl_name=NZ.WL_NAME, wl_perf={"write": 1605.0, "read": None}, wl_perf0=None)
        _t, h, rows, _o = self._tab([js], "Sequential Write script")
        self.assertEqual((h[2], rows[0][2]), ("Write Performance MB/s", 1605))
        c = {r[0]: r[1:] for r in self._tab([js], "Workload 條件／設定")[2]}
        self.assertEqual(c["Queue depth"][0], "32")
        self.assertNotIn("開跑前準備", c)                              # 寫不用先填
        self.assertIn("整顆", c["範圍"][0])

    def test_wl_conditions(self):
        caps = self._caps_rd()
        c = {r[0]: r[1:] for r in self._tab(caps, "Workload 條件／設定")[2]}
        self.assertIn("--rw=read --bs=128k", c["fio 指令"][0])
        self.assertNotIn("--output", c["fio 指令"][0])
        self.assertIn("還原", c["fio 指令"][1])                         # 舊資料沒存指令 → 註明
        self.assertEqual((c["Block size"][0], c["Queue depth"][0]), ("128k", "64"))
        self.assertIn("40 GiB", c["範圍"][0])
        self.assertEqual(c["每頻點時間"][0], "設定 300 s；實際 300 s")
        self.assertIn("10217", c["比較基準"][0])
        for js in caps:                                               # 新資料：照存下來的指令寫
            js["noise7"].update(wl_cmd=NZ.wl_cmd("/dev/nvme1n1", True).replace("--iodepth=64", "--iodepth=8 --numjobs=2"),
                                wl_fill_ok=False, wl_s0=26.0)
        c = {r[0]: r[1:] for r in self._tab(caps, "Workload 條件／設定")[2]}
        self.assertEqual((c["Queue depth"][0], c["Queue depth"][1]), ("8", "numjobs 2"))
        self.assertIn("nvme1n1", c["範圍"][0])
        self.assertIn("沒有成功", c["開跑前準備"][0])
        self.assertIn("實際下的指令", c["fio 指令"][1])
        self.assertIn("跑 26 s", c["比較基準"][0])

    def test_front_page(self):
        """首頁：測試說明有 Workload 流程；關鍵實測有每頻點 MB/s"""
        from scope_wave_saver import report as RP
        caps = self._caps_rd()
        g = dict(dict(RP._header({"test_id": 7, "arb": {"params": "sup=2"}}, caps, ""))["測試說明"])
        self.assertIn("先循序寫 40 GiB", g["流程 1"])
        self.assertIn("block size 128k、QD 64", g["流程 3"])
        self.assertIn("設定 300 s", g["流程 3"])
        self.assertIn("10217 MB/s", g["注意 1"])
        self.assertIn("Read 9764–10215 MB/s（最低 -4.4 %）", RP._key_of_base(7, "1K", [caps[1], caps[3]]))
        self.assertEqual(list(dict(dict(RP._header({"test_id": 7}, [], ""))["測試說明"])), ["目的"])

    def test_pre_column(self):
        """總表「打 noise 前認碟」：新資料用那一次；舊資料用上一個頻點結束時那次、註明"""
        caps = self._caps_rd()
        caps[0]["nvme_after"] = {"result": "OK", "link": "Gen5 x4"}
        caps[3]["noise7"].update(pre="OK Gen5 x4", pre_fix="打 noise 前碟不正常：掉盤，link reset 後正常才打")
        _t, h, rows, o = self._tab(caps, "Noise on VIN 總表")
        i = h.index("打 noise 前認碟")
        self.assertEqual([r[i] for r in rows], ["N/A", "N/A", "OK Gen5 x4（上一個頻點結束時）", "OK Gen5 x4（救回）"])
        self.assertEqual(h[o["verdict_col"]], "判定")
        self.assertTrue(any("救回後才打的有 1 次（1K）" in x for x in NZ.conclusion_notes(NZ.results_from_caps(caps))))

    def test_no_workload_no_table(self):
        t = [x[0] for x in NZ.report_tables([self._res(7, 10e3, "10K")])]
        self.assertFalse([x for x in t if "條件／設定" in x or "每頻點" in x])

    def test_no_results_no_tables(self):
        self.assertEqual(NZ.report_tables([{"seq": 1}]), [])


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class ZoomTest(unittest.TestCase):
    """0.159（12-17 使用者）：「noise on，可以把vin/vbus clk 呈現在示波器p 上嗎?」「波形要放大」「改100mv」"""

    def _cap(self, rows):
        from types import SimpleNamespace as NS
        sent = []
        cur = {r["ch"]: dict(r) for r in rows}

        def w(c):
            sent.append(c)
            m = re.match(r"C(\d):(VOLT_DIV|OFFSET) (\S+)V", c)
            if m:
                cur[int(m.group(1))]["vdiv" if m.group(2) == "VOLT_DIV" else "offset"] = float(m.group(3))
        ln = NS(model="6104B", call=lambda fn: fn(NS(w=w, q=None)))
        cap = NS(links={"slave": ln}, log=lambda s: logs.append(s), stop_evt=NS(is_set=lambda: False),
                 cfg={"chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]}})
        logs = []
        return cap, sent, cur, logs

    def _run(self, rows, p=None, fn=None):
        from unittest import mock
        from scope_wave_saver import settings as ST
        cap, sent, cur, logs = self._cap(rows)
        st = {"p": p or {}, "vin": 3.3}
        with mock.patch.object(ST, "read_vdiv", lambda q, m, u: [dict(r) for r in cur.values()]):
            NZ.v_setup(cap, st)
            if fn:
                fn(cap, st)
        return st, sent, cur, logs

    def test_plan_fits_measured_range(self):
        for sig in ("VIN", "VBUS"):
            vd, off = NZ.v_plan(sig, 3.3, 0.1)
            self.assertEqual(vd, 0.1)
            self.assertTrue(NZ.v_fits(vd, off, 2.964, 3.415), (sig, off))                # 12-18 實機 VBUS 最低 2.964 V
            self.assertTrue(NZ.v_fits(*NZ.v_plan(sig, 12.0, 0.1), 11.1, 12.4))        # U.2：自動換大檔位
        a, b = NZ.v_plan("VIN", 3.3, 0.1)[1], NZ.v_plan("VBUS", 3.3, 0.1)[1]
        self.assertAlmostEqual((a - b) / 0.1, 2.5)                                     # 兩路錯開

    def test_setup_from_1v(self):
        old = [{"ch": 1, "vdiv": 1.0, "offset": -1.02}, {"ch": 2, "vdiv": 1.0, "offset": -2.035}, {"ch": 3, "vdiv": 1.0, "offset": -1.475}]
        st, sent, cur, logs = self._run(old)
        self.assertEqual((cur[1]["vdiv"], cur[2]["vdiv"], cur[3]["vdiv"]), (0.1, 0.1, 1.0))          # BUSPG 不動
        self.assertFalse(any(c.startswith("C3") for c in sent))
        _st, _s, cur, _l = self._run(old, fn=NZ.v_restore)
        self.assertEqual([cur[1], cur[2]], old[:2])                                                   # 跑完還原

    def test_user_setting_kept(self):
        """使用者在示波器上已經調好 100 mV/div → 不動、結束也不改"""
        st, sent, _cur, logs = self._run([{"ch": 1, "vdiv": 0.1, "offset": -3.1}, {"ch": 2, "vdiv": 0.1, "offset": -3.3}], fn=NZ.v_restore)
        self.assertEqual(sent, [])
        self.assertTrue(all("不動" in x for x in logs), logs)
        self.assertEqual(self._run([{"ch": 1, "vdiv": 1.0, "offset": 0.0}], p={"vdiv": ""})[1], [])    # 欄位空白 = 不管

    def test_clipped_goes_wider(self):
        t = np.arange(100) / 1e6
        cap_rows = [{"ch": 1, "vdiv": 0.1, "offset": -3.1}]
        st, sent, cur, logs = self._run(cap_rows, fn=lambda c, s: NZ.v_fix(c, s, {"VIN": (t, np.linspace(2.70, 3.3, 100))}))
        self.assertEqual(cur[1]["vdiv"], 0.2)
        self.assertTrue(any("碰到畫面邊緣" in x for x in logs), logs)

    def _moved(self, vd, y):
        """工具記的是 200 mV/div、Offset −3.534 V，跑到一半 V/div 被轉成 vd，接著抓到 y → (VBUS 現在的設定, 送出的指令, log)"""
        rows = [{"ch": 1, "vdiv": 0.1, "offset": -3.1}, {"ch": 2, "vdiv": 0.1, "offset": -3.3}]
        t = np.arange(len(y)) / 1e6

        def fn(c, s):
            s["vz"]["VBUS"].update(vdiv=0.2, offset=-3.534)
            c.links["slave"].call(lambda d: (d.w(f"C2:VOLT_DIV {vd}V"), d.w("C2:OFFSET -3.534V")))
            NZ.v_fix(c, s, {"VIN": (t, np.linspace(3.2, 3.4, len(t))), "VBUS": (t, np.asarray(y, float))})
        _st, sent, cur, logs = self._run(rows, fn=fn)
        return cur[2], sent[2:], logs

    def test_knob_moved_restored(self):
        """0.168（12-18 實機數字）：200 → 100 mV/div、Offset −3.534 V，Workload 的 VBUS 整條在畫面下面 → 調回 200，不再放寬"""
        c, sent, logs = self._moved(0.1, np.full(100, 3.134))
        self.assertEqual((c["vdiv"], c["offset"]), (0.2, -3.534))
        self.assertTrue(all(x.startswith("C2") for x in sent), sent)                # VIN 正常 → 不碰
        self.assertTrue(any("整條在畫面外" in x and "被改成" in x for x in logs), logs)
        c, _s, _l = self._moved(0.1, np.clip(np.linspace(3.06, 3.2, 100), 3.134, None))      # 只切到一半
        self.assertEqual(c["vdiv"], 0.2)

    def test_knob_moved_still_visible(self):
        """使用者自己移、還在畫面內 → 照他的；整段同一個值但在畫面中間 = 壞讀值，也不動"""
        self.assertEqual(self._moved(0.1, np.linspace(3.25, 3.45, 100))[1], [])
        self.assertEqual(self._moved(0.2, np.full(100, 3.4))[1], [])

    def test_start_too_high_is_replanned(self):
        """12-18：開始時 VBUS 在 −3.402 V，畫面下緣 3.00 V，1K Workload 就碰到邊緣 → 開跑前就擺好"""
        _st, _sent, cur, _l = self._run([{"ch": 1, "vdiv": 0.1, "offset": -3.1}, {"ch": 2, "vdiv": 0.1, "offset": -3.402}])
        self.assertEqual(cur[2]["vdiv"], 0.1)
        self.assertTrue(NZ.v_fits(0.1, cur[2]["offset"], 2.964, 3.415), cur[2])

    def test_freq(self):
        from scope_wave_saver import pmeas as PM
        rng = np.random.default_rng(7)
        t = np.arange(500000) / 50e6
        for f in (1e3, 10e3, 100e3):
            y = 3.3 + 0.06 * np.sin(2 * np.pi * f * t) + rng.normal(0, 0.005, len(t))
            self.assertAlmostEqual(PM.freq_of(t, y) / f, 1.0, delta=0.01)
        self.assertIsNone(PM.freq_of(t, np.full(len(t), 3.3)))
        r = PM.fixed_rows("6104B", tpl="SV7")
        self.assertEqual([(x["src1"], x["param"]) for x in r[6:]], [("C1", "FREQ"), ("C2", "FREQ")])   # P7、P8，沒超過 6104B 的 8 個
        self.assertEqual([(x["src1"], x["param"]) for x in r[3:6]], [("C1", "PKPK"), ("C2", "PKPK"), ("C3", "PKPK")])   # 「把vin vbus rise 拿來抓p vp-p」「最後一個p 給BUSPG Vp-p」
        self.assertEqual(len(r), 8)
        self.assertEqual(PM.fixed_rows("6104B", tpl="SV4")[5]["param"], "DTLEV")
        self.assertEqual(PM.fixed_rows("8208HD", tpl="SV7"), PM.fixed_rows("8208HD"))                  # 主機不變
        self.assertEqual([x["param"] for x in PM.fixed_rows("6104B", tpl="SV4")[3:5]], ["RISE", "RISE"])   # 其他 Test ID 照舊
        self.assertEqual(NZ.freq_text({"VIN": {"vpp_p": 4, "vpp_scope": 0.146, "vpp_pc": 0.1462, "p": 7, "scope": 1e3, "pc": 1e3}}),
                         "P4 VIN Vp-p 146.0 mV（PC 146.2 mV）、P7 VIN 1 kHz（PC 1 kHz）")
        self.assertEqual(NZ.freq_text({"VIN": {"p": 7, "scope": 1000.0, "pc": 1000.2}, "VBUS": {"p": 8, "scope": None, "pc": 2.2e6}}),
                         "P7 VIN 1 kHz（PC 1 kHz）、P8 VBUS —（PC 2.2 MHz）")

    def test_view_tdiv(self):
        """0.162（12-17 使用者：「要把時間軸再調小 頻率越高越密不好確認」）：每個頻點畫面 5–12.5 個週期"""
        for lab in ("1.5K", "3.3K", "10K", "22K", "68K", "150K", "470K", "1M", "4.7M", "13M", "20M"):
            f = float(lab[:-1]) * {"K": 1e3, "M": 1e6}[lab[-1]]
            n = NZ.view_tdiv(f, 1e-3) * 10 * f
            self.assertTrue(4.9 <= n <= 12.6, (lab, n))
        self.assertEqual(NZ.view_tdiv(1e3, 1e-3), 5e-4)
        self.assertEqual(NZ.view_tdiv(20e6, 1e-3), 5e-8)
        self.assertIsNone(NZ.view_tdiv(None, 1e-3))
        self.assertIsNone(NZ.view_tdiv(100.0, 1e-3))                                     # 原時基就看得清楚 → 不多抓
        self.assertEqual([NZ.fmt_t(x) for x in (5e-8, 2e-5, 1e-3)], ["50 ns", "20 µs", "1 ms"])

    def _view(self, f, fail=False):
        import tempfile
        from types import SimpleNamespace as NS
        sent, logs, t = [], [], np.arange(500) / 1e9
        ans = {"TIME_DIV?": "1E-3", "TRIG_DELAY?": "-84E-3", "TRIG_MODE?": "SINGLE", "INR?": "0"}

        def q(c):
            return ans.get(c) or ("VBS FixedSampleRate" if "Maximize" in c else "VBS 50000000" if "SampleRate" in c else "VBS -1")
        ln = NS(model="6104B", w=sent.append, q=q, call=lambda fn: fn(NS(q=q, w=sent.append, screen_png=lambda: b"png")))
        st = {"p": {}, "fft": {"items": [{"scope": "A", "slot": "F1"}, {"scope": "B", "slot": "F1"}, {"scope": "B", "slot": "F2"}]}}
        cap = NS(links={"slave": ln}, log=logs.append, cfg={"chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]}}, _n7=st, _pm_slots={},
                 stop_evt=NS(is_set=lambda: False, wait=lambda _s: False), _force=lambda _l, _w: not fail,
                 _read_wave=lambda _l, _c, _n, _s: (t, 3.3 + 0.06 * np.sin(2 * np.pi * f * t), {}, b""))
        out = NZ.view_shot(cap, st, f, tempfile.mkdtemp(), "x")
        n0 = len(sent)
        NZ.view_end(cap, st)
        NZ.view_end(cap, st)                                                              # 第二次不動
        return out, sent[:n0], sent[n0:], logs

    def test_view_shot_and_restore(self):
        (pngs, _pf), a, b, logs = self._view(20e6)
        self.assertEqual(len(pngs), 1)
        self.assertTrue(os.path.isfile(pngs[0]))
        self.assertLess(a.index("TRIG_DELAY 0"), a.index("TIME_DIV 5e-08"))
        self.assertIn("VBS 'app.Acquisition.Horizontal.SampleRate = 1e+09'", a)
        self.assertEqual(b, ["VBS 'app.Acquisition.Horizontal.SampleRate = 5e+07'", "TIME_DIV 0.001", "TRIG_DELAY -0.084",
                             "VBS 'app.Math.F1.View = True'", "VBS 'app.Math.F2.View = True'"])
        self.assertTrue(any("50 ns/div（10 個週期" in x for x in logs), logs)
        _o, a, b, _l = self._view(10e3)                                                   # 1 MHz 以下：50 MS/s 就夠，取樣率不動
        self.assertFalse(any("SampleRate" in x for x in a + b))
        (pngs, pf), _a, b, logs = self._view(10e3, fail=True)                             # 抓不到 → 測試照跑、設定一樣還原
        self.assertEqual((pngs, pf), ([], {}))
        self.assertIn("TIME_DIV 0.001", b)
        self.assertTrue(any("小時基擷取失敗" in x for x in logs), logs)

    def test_read_workload_300s(self):
        """0.164（12-17 使用者：「用seq 128K read 極速測noise on 5分鐘」）"""
        self.assertEqual((NZ.wl_read({}), NZ.wl_secs({}), NZ.wl_name({})), (True, 300.0, "Seq Read 128K QD64"))
        self.assertEqual((NZ.wl_read({"wl_rw": "W"}), NZ.wl_secs({"wl_s": ""}), NZ.wl_name({"wl_rw": "w"})), (False, 0.0, NZ.WL_NAME))
        c = NZ.wl_cmd("/dev/nvme0n1", True)
        self.assertIn("--rw=read --bs=128k", c)
        self.assertIn("u2_id7_wl", c)                                                     # 停 fio 靠這個字認
        self.assertNotIn("rw=write", c)
        self.assertIn("--rw=write", NZ.wl_cmd("/dev/nvme0n1"))

    def test_workload_low_vin_only_warns(self):
        """0.165（12-17 使用者同意）：全速讀 VIN 平均 3.140 V，離 −5 % 只差 5 mV → Workload 低邊 −10 % 才停"""
        st, t = {"vin": 3.3}, np.arange(100) / 1e6
        w = lambda v: {"VIN": (t, np.full(100, v), "B", 1)}   # noqa: E731
        self.assertIsNone(NZ.vin_low(st, NZ.rb_vin_check(st, w(3.140), wl=True)))
        self.assertIn("3.120 V 低於", NZ.vin_low(st, NZ.rb_vin_check(st, w(3.120), wl=True)))
        for v, wl in ((3.120, False), (2.96, True), (3.47, True), (3.47, False)):            # Idle 低邊、Workload −10 %、高邊都照停
            with self.assertRaises(RuntimeError):
                NZ.rb_vin_check(st, w(v), wl=wl)
        r = {"rec": "PASS", "vin_low": "x", "vin_dc": {"Workload": {"mean": 3.121}}, "wl_perf": {"read": 1.0}}
        self.assertIn("最低 3.121 V", NZ.conclusion_notes([r])[0])

    def test_live_judge(self):
        """0.164（12-17 使用者：「Disk lose 上方資訊沒跟著同步更新」「要同步」）"""
        ok = "S=live\nV=32.0 GT/s PCIe\nW=4\nB=937703088\n"
        self.assertEqual(NZ.live_judge(ok), "")
        self.assertIn("不見了", NZ.live_judge("S=\nV=\nW=\nB=\n"))
        self.assertIn("PCIe 讀不到", NZ.live_judge("S=live\nV=Unknown\nW=63\nB=937703088\n"))
        self.assertIn("dead", NZ.live_judge("S=dead\nV=32.0 GT/s PCIe\nW=4\nB=937703088\n"))
        self.assertIn("容量", NZ.live_judge("S=live\nV=32.0 GT/s PCIe\nW=4\nB=0\n"))
        self.assertIsNone(NZ.live_judge("AGENT: busy"))                                   # 主機沒回 → 不判
        self.assertIn("/sys/class/nvme/nvme1/state", NZ.live_cmd("/dev/nvme1n1"))

    def test_watch_emits_on_change_and_hold_ends_early(self):
        import threading
        import time
        from types import SimpleNamespace as NS
        from unittest import mock
        good, bad = "S=live\nV=32.0 GT/s PCIe\nW=4\nB=9\n", "S=live\nV=Unknown\nW=63\nB=9\n"
        seq, ev, logs = [good, good, bad, bad, "AGENT: x", good], [], []
        host = NS(run=lambda _c, _t: (0, seq.pop(0) if len(seq) > 1 else seq[0], ""))
        cap = NS(log=logs.append, emit=lambda k, d: ev.append((k, d["ok"])), stop_evt=threading.Event(),
                 _n7_nv={"drives": [{"dev": "/dev/nvme0n1"}]})
        st = {"p": {"wl_s": "5"}}
        with mock.patch.object(NZ, "_host", return_value=(host, "")), mock.patch.object(NZ, "WATCH_S", 0.03):
            NZ.watch_start(cap, st)
            time.sleep(0.6)
            NZ.watch_stop(st)
            st["watch"].join(2)
        self.assertEqual(ev, [("nvme_live", False), ("nvme_live", True)])                 # 只在變化時更新
        self.assertTrue(any("掉碟（即時）" in x for x in logs), logs)
        st["live_bad"] = "PCIe 讀不到"
        t0 = time.monotonic()
        NZ.wl_hold(cap, st, t0, lambda *_a, **_k: None, "Case 01")
        self.assertLess(time.monotonic() - t0, 1.0)                                       # 掉碟 → 不等滿
        st["live_bad"], st["p"] = "", {"wl_s": "0.3"}
        self.assertGreaterEqual(NZ.wl_hold(cap, st, time.monotonic(), lambda *_a, **_k: None, "Case 01"), 0.3)

    def test_mean_gate_offscreen(self):
        """0.160（12-17 使用者：「6104 mean 卻量不到」）：1 ms/div、Delay −84 ms → 觸發點不在畫面內 → 不設 Gate（整個畫面）"""
        from scope_wave_saver import pmeas as PM
        self.assertIsNone(PM.mean_gate(0.001, -0.084, "EITHER"))
        self.assertIsNone(PM.mean_gate(0.001, 0.084, "NEG"))
        self.assertEqual(PM.mean_gate(0.05, -0.084, "EITHER")[:2], (3.62, 5.62))                 # 畫面內照舊

    def test_bad_wave_dropped(self):
        """0.160（12-17 實機）：8208HD 整段同一個值 → N/A，不能寫成 Vpp 0 mV"""
        from types import SimpleNamespace as NS
        logs, t = [], np.arange(4096) / 2e6
        cap = NS(log=logs.append, _n7={})
        res = {}
        s = NZ.drop_bad(cap, {"VIN": (t, 3.3 + 0.06 * np.sin(2e4 * np.pi * t), "B", 1), "CORE": (t, np.full(4096, 3.0), "A", 1)}, res, "Idle")
        self.assertEqual(list(s), ["VIN"])
        self.assertEqual(res["bad_wave"], {"Idle": ["CORE"]})
        d = NZ.measure(s, 1e4)
        self.assertNotIn("CORE", d["vpp"])
        for g in (1.4e-4, 1.4e-4, 1.4e-3, 1.4e-3, 1.4e-5):
            NZ.gain_jump(cap, "8208HD", 1, "CORE", g)
        j = [x for x in logs if "刻度變成" in x]
        self.assertEqual(len(j), 2, j)
        self.assertIn("10 倍", j[0])

    def test_mean_shift_dropped(self):
        """0.163（12-17 實機）：CORE 0.745 → 0.081 V，波形不飽和、刻度沒變 → 只有平均看得出來"""
        from types import SimpleNamespace as NS
        logs, res, t = [], {}, np.arange(1000) / 1e6
        ref = {"VIN": {"mean": 3.33}, "CORE": {"mean": 0.742}, "GPIO": {"mean": 1.784}, "X": {"mean": 0.01}}
        w = lambda v: (t, np.full(1000, v), "A", 1)   # noqa: E731
        s = NZ.drop_shift(NS(log=logs.append), {"VIN": w(1.0), "CORE": w(0.081), "GPIO": w(1.75), "X": w(0.05)}, ref, res, "Idle")
        self.assertEqual(sorted(s), ["GPIO", "VIN", "X"])
        self.assertEqual(res["bad_wave"], {"Idle": ["CORE"]})
        self.assertIn("CORE 平均 0.081 V（開跑前 0.742 V）", logs[0])
        self.assertEqual(len(NZ.drop_shift(None, {"CORE": w(0.081)}, {}, {}, "Idle")), 1)                # 沒有基準 → 不判

    def test_fields(self):
        self.assertEqual((NZ.tdiv_s({}), NZ.tdiv_s({"tdiv": "2"}), NZ.tdiv_s({"tdiv": ""})), (1e-3, 2e-3, 2e-3))
        self.assertEqual((NZ.zoom_vdiv({}), NZ.zoom_vdiv({"vdiv": "200"}), NZ.zoom_vdiv({"vdiv": "0"})), (0.1, 0.2, None))


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class SimWaveTest(unittest.TestCase):
    def test_steady_waves_carry_noise(self):
        from scope_wave_saver import lecroy as L
        rng = np.random.default_rng(3)
        w = L.sim_steady_waves("6104B", {"vin": 3.3, "noise": None}, (10e3, 0.12), rng=rng)
        t, y = w[1]                                              # 6104B C1 = VIN
        a = NZ.analyze(NZ.spectrum(t, y), 10e3)["amp_at_inj"]
        self.assertAlmostEqual(a, 0.06 * L.NOISE_GAIN.get("VIN", 1.0), delta=0.01)
        self.assertAlmostEqual(float(np.mean(y)), 3.3, delta=0.05)


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class WiringTest(unittest.TestCase):
    def test_fg_group_and_guide(self):
        from scope_wave_saver import wiringspec as WS
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3")}], "nsweep": 30}}
        sp = WS.build_spec(cfg, addr={"T3AFG": "USB0::0xF4EC::X"})
        g = next(g for g in sp["groups"] if "T3AFG" in g.get("name", ""))
        self.assertIn("fixture", g)
        self.assertIn("USB0::0xF4EC::X", g["sub"])
        self.assertEqual(g["fixture"]["name"], "AC ripple board")          # 12-16「t3ag 透過 ac ripple board 接 vin」
        self.assertIn("relay CH2", g["fixture"]["sub"])
        self.assertTrue(any("AC ripple board" in n for n in sp["notes"]))
        txt = "\n".join(x for _t, lines in WS.guide_sections(cfg) for x in lines)
        self.assertIn("T3AFG", txt)
        self.assertIn("AC ripple board", txt)
        self.assertNotIn("測試板", txt)
        rl = next(g for g in sp["groups"] if g.get("name") == "USB 繼電器")
        self.assertTrue(any("AC ripple board" in str(x[1]) for x in rl["lines"]))
        sp2 = WS.build_spec(cfg, relay={"ch": "4", "wr": "NO", "pson": "1"})
        rl2 = next(g for g in sp2["groups"] if g.get("name") == "USB 繼電器")
        self.assertEqual([x[0] for x in rl2["lines"]][:4], ["CH4 COM", "CH4 NO", "CH1 COM／NC", "CH2 COM／NO"])


if __name__ == "__main__":
    unittest.main()
