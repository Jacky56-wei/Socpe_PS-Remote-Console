# -*- coding: utf-8 -*-
"""0.144 Test ID 7 · Noise on VIN（scope_wave_saver/noise7.py）：頻點／注入來源、本機 FFT（跟 All in Test id7fft 同結果）、
PCIe link 判定、T3AFG 指令、Workload 指令、報告表、接線圖、示範波形。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_noise7.py
"""
from __future__ import annotations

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
    from u2core import id7fft as FFT
    from u2core import vinsv as SV
    HAVE = True
except Exception as _e:  # noqa: BLE001
    HAVE, _WHY = False, str(_e)


def _p(**kw):
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV7"]}
    p.update(kw)
    return p


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class CasesTest(unittest.TestCase):
    def test_template_registered(self):
        self.assertIn("SV7", T.TESTIDS)
        self.assertEqual(T.NOISE, "SV7")
        self.assertIn("Noise on VIN", T.TPL_NAME["SV7"])

    def test_default_30_cases_same_numbers_as_all_in_test(self):
        cs = NZ.tid_cases(_p())
        self.assertEqual(len(cs), len(SV.ID7_CASES))
        for c, (no, f, _lab) in zip(cs, SV.ID7_CASES):
            self.assertEqual(c["case"], f"{int(no):02d}")
            self.assertEqual(c["freq_hz"], None if f is None else float(f))
        self.assertEqual(cs[0]["src"], None)                       # 00 Initial 不注入
        self.assertIn("不加干擾", cs[0]["point"])

    def test_m2_all_t3afg(self):
        """M.2（VIN 3.3 V）：全頻 T3AFG（同 vinsv.id7_source）"""
        for c in NZ.tid_cases(_p(vin="3.3"))[1:]:
            src, vpp = SV.id7_source(c["freq_hz"], 3.3)
            self.assertEqual((c["src"], c["vpp_v"]), (src, vpp))
            self.assertEqual(c["src"], "fgen")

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
        self.assertAlmostEqual(cs[1]["vpp_v"], 0.1)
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
        self.assertEqual(len(rows), 30)
        self.assertTrue(all(abs(r[4] - 3.0) < 1e-9 for r in rows))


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
        base = NZ.base_amps({"VIN": (t, self._sig(amp=0.0)[1], "B", 1)}, [10e3])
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
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "10K")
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
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "10K")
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
        case = next(c for c in NZ.tid_cases(p) if c["freq_label"] == "10K")
        with self.assertRaises(RuntimeError):
            NZ._inject_on(cap, st, case, {})
        self.assertFalse(cap.fg.dev.on)                                    # ripple board 開不了 → T3AFG 不輸出


@unittest.skipUnless(HAVE, "需要 All in Test u2core（U2_TOOL_DIR）＋ numpy")
class VinSupplyTest(unittest.TestCase):
    """0.146（12-16「Test id 7 vin 一樣是 6705 ch1 給電，t3ag 透過 ac ripple board 接 vin」「驗證 m2 時，還是 vin 要來自主機板」）"""

    def test_auto_m2_motherboard_u2_n6705(self):
        self.assertEqual(NZ.vin_supply(_p(vin="3.3")), ("mb", None))
        self.assertEqual(NZ.vin_supply(_p(vin="12"), 1), ("n6705", 1))
        self.assertEqual(NZ.vin_supply(_p(vin="12"), 3), ("n6705", 3))     # 自動 = ② 輸出通道
        self.assertTrue(NZ.mb_vin(_p(vin="3.3")))
        self.assertFalse(NZ.mb_vin(_p(vin="12")))

    def test_explicit(self):
        self.assertEqual(NZ.vin_supply(_p(vin="3.3", vsrc="CH1")), ("n6705", 1))
        self.assertEqual(NZ.vin_supply(_p(vin="12", vsrc="主機板")), ("mb", None))
        self.assertEqual(NZ.vin_supply(_p(vin="12", vsrc="0")), ("mb", None))
        self.assertEqual(NZ.vin_supply(_p(vin="12", vsrc="3")), ("n6705", 3))
        with self.assertRaises(ValueError):
            NZ.vin_supply(_p(vsrc="CH2"))

    def test_freq_line(self):
        """參數下面那一行：頻段振幅同 All in Test，注入路徑寫 AC ripple board、主機板供電寫清楚"""
        m2 = NZ.freq_line(_p(vin="3.3"))
        self.assertIn("全頻由 T3AFG 正弦 120 mVpp 經 AC ripple board 疊到 VIN", m2)
        self.assertIn("VIN 由主機板供電、N6705 不輸出", m2)
        self.assertNotIn("N6705 只供電", m2)
        self.assertIn("N6705 只供電不注入", NZ.freq_line(_p(vin="3.3", vsrc="CH1")))
        u2 = NZ.freq_line(_p(vin="12"))
        self.assertIn("1 kHz – 150 kHz 由 N6705 ARB 正弦 960 mVpp", u2)
        self.assertIn("150 kHz – 20 MHz 由 T3AFG 正弦 150 mVpp 經 AC ripple board", u2)
        self.assertIn("1 kHz – 150 kHz 由 T3AFG 正弦 960 mVpp", NZ.freq_line(_p(vin="12", vsrc="主機板")))
        for vin in ("3.3", "12"):                                           # 頻段、振幅跟 All in Test 同一組數字
            at = SV.id7_freq_line(float(vin))
            for tok in ("120 mVpp", "150 mVpp", "960 mVpp", "20 MHz", "150 kHz"):
                self.assertEqual(tok in at, tok in NZ.freq_line(_p(vin=vin)), (vin, tok))

    def test_u2_motherboard_low_freq_moves_to_t3afg(self):
        """VIN 主機板供電時 N6705 沒接 DUT → U.2 ≤ 150 kHz 原本 N6705 打的改 T3AFG 打同樣振幅"""
        cs = {c["freq_label"]: c for c in NZ.tid_cases(_p(vin="12", vsrc="主機板"))}
        self.assertEqual(cs["1K"]["src"], "fgen")
        self.assertAlmostEqual(cs["1K"]["vpp_v"], SV.id7_source(1e3, 12.0)[1])
        self.assertEqual({c["src"] for c in NZ.tid_cases(_p(vin="3.3"))[1:]}, {"fgen"})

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
        cap.vsel_fn, cap._vsel_on, cap._vsel_back, cap._hold_output = None, False, False, False
        return cap

    def test_run_begin_motherboard_keeps_n6705_off(self):
        cap = self._cap("3.3")
        p = cap.cfg["arb"]["chans"][0]["p"]
        p["freq"] = "Initial"                                             # 只有 Initial：不用 T3AFG
        NZ.run_begin(cap)
        self.assertTrue(cap._n7["mb"])
        self.assertIn("OUTP OFF,(@1)", cap.psu.sent)
        self.assertFalse(any(c.startswith("VOLT ") or c == "OUTP ON,(@1)" for c in cap.psu.sent), cap.psu.sent)
        self.assertEqual(cap._arb_end, {})
        self.assertTrue(any("VIN 由主機板供電" in x for x in cap.logs), cap.logs)
        self.assertTrue(cap._n7_mb())
        self.assertEqual(cap._end_nominal(), {})                          # 結束：不回標稱（N6705 不輸出）
        self.assertIsNone(cap._dut_cycle_fn())                            # 重開主機：N6705 不動
        cap.psu.sent.clear()
        cap._arb_safe("結束")
        self.assertIn("OUTP OFF,(@1)", cap.psu.sent)
        self.assertFalse(any(c.startswith("VOLT ") for c in cap.psu.sent), cap.psu.sent)

    def test_rescue_motherboard_no_zero(self):
        """PWR_SW 救主機時 DUT 先斷電（_dut_zero_now）：主機板供電 → N6705 不設 0 V ON"""
        cap = self._cap("3.3")
        cap.cfg["arb"]["chans"][0]["p"]["freq"] = "Initial"
        NZ.run_begin(cap)
        cap.psu.sent.clear()
        self.assertIn("主機板供電", cap._dut_zero_now())
        self.assertFalse(any(c.startswith("VOLT ") or c.startswith("OUTP ON") for c in cap.psu.sent), cap.psu.sent)
        self.assertFalse(NZ._vin_back(cap, cap._n7, 1))                     # 主機板供電：頻點開始前也不補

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

    # ---- 0.147（12-16「Relay 3 控制 VIN 來源：dut(COM)，NC from 6705，NO from motherboard」）
    class Vsel:
        """VIN 來源繼電器替身：記每次呼叫、切之前回 prev（on=None 只讀回）"""

        def __init__(self, cap, prev=False, fail=None):
            self.cap, self.state, self.calls, self.fail, self.ch = cap, prev, [], fail, 3
            self.at_psu = []                                              # 每次切換時 N6705 已經送了幾道指令

        def __call__(self, on, log):
            if self.fail is not None and (on is None or self.fail == "set"):
                raise RuntimeError("繼電器沒接")
            prev = self.state
            self.calls.append(on)
            if on is not None:
                self.state = bool(on)
                self.at_psu.append(len(self.cap.psu.sent))
            return ("" if on is None else f"CH3 {'吸合' if on else '釋放'}"), prev

    def _vcap(self, vin, prev=False, tpl="SV7", fail=None):
        cap = self._cap(vin)
        cap.cfg["arb"]["off_s"] = 0
        cap.cfg["arb"]["chans"][0]["tpl"] = tpl
        cap.vsel_fn = self.Vsel(cap, prev, fail)
        return cap

    def test_vsel_ch(self):
        self.assertEqual(NZ.vsel_ch({}), 3)                               # 預設 CH3
        self.assertEqual(NZ.vsel_ch({"vrel": "CH2"}), 2)
        for v in ("0", "", "無", None):
            self.assertIsNone(NZ.vsel_ch({"vrel": v}), v)

    def test_route_mb_off_then_switch(self):
        """主機板供電：N6705 先關、等放電、relay 吸合（NO 主機板）、等 DUT 上電"""
        from unittest import mock
        cap = self._vcap("3.3")
        with mock.patch.object(NZ, "VIN_BACK_S", 0):
            self.assertTrue(cap._vin_route())
        fn = cap.vsel_fn
        self.assertEqual(fn.calls, [None, True])
        off = cap.psu.sent.index("OUTP OFF,(@1)")
        self.assertLess(off, fn.at_psu[0])                                 # 先關 N6705 才切
        self.assertTrue(cap._vsel_on)
        self.assertTrue(cap._n7_mb())
        self.assertTrue(any("讓 DUT 放電" in x for x in cap.logs), cap.logs)
        self.assertTrue(any("吸合 → DUT VIN 接主機板" in x for x in cap.logs), cap.logs)

    def test_route_mb_already_on(self):
        from unittest import mock
        cap = self._vcap("3.3", prev=True)
        with mock.patch.object(NZ, "VIN_BACK_S", 0):
            cap._vin_route()
        self.assertEqual(cap.vsel_fn.calls, [None, True])
        self.assertFalse(any("讓 DUT 放電" in x for x in cap.logs), cap.logs)
        self.assertTrue(any("本來就吸合" in x for x in cap.logs), cap.logs)

    def test_route_n6705_left_on_released(self):
        """N6705 供電（U.2、別的 Test ID）開始前讀回還吸合（上次沒切回）→ N6705 先關、放開、等放電"""
        for vin, tpl in (("12", "SV7"), ("3.3", "SV3")):
            cap = self._vcap(vin, prev=True, tpl=tpl)
            self.assertFalse(cap._vin_route())
            fn = cap.vsel_fn
            self.assertEqual(fn.calls, [None, False], tpl)
            self.assertLess(cap.psu.sent.index("OUTP OFF,(@1)"), fn.at_psu[0])
            self.assertTrue(any("還吸合" in x for x in cap.logs), cap.logs)
            self.assertFalse(cap._vsel_on)

    def test_route_n6705_already_released(self):
        cap = self._vcap("12", prev=False)
        self.assertFalse(cap._vin_route())
        self.assertEqual(cap.vsel_fn.calls, [None])                        # 只讀回、不切
        self.assertEqual(cap.psu.sent, [])
        cap = self._vcap("12", prev=None)                                   # 不能讀回的板子 → 送一次放開
        cap._vin_route()
        self.assertEqual(cap.vsel_fn.calls, [None, False])
        self.assertTrue(any("不能讀回" in x for x in cap.logs), cap.logs)

    def test_route_relay_missing(self):
        cap = self._vcap("3.3", fail="read")
        with self.assertRaises(RuntimeError):                               # 主機板供電切不了 → 不開始
            cap._vin_route()
        cap = self._vcap("12", fail="read")
        self.assertIsNone(cap._vin_route())                                 # N6705 供電 → 寫一行照跑
        self.assertTrue(any("讀不到" in x for x in cap.logs), cap.logs)

    def test_release_then_end_nominal(self):
        """結束：relay 放開切回 N6705、等放電 → 照「結束後」（回標稱）由 N6705 供電"""
        from unittest import mock
        cap = self._vcap("3.3")
        with mock.patch.object(NZ, "VIN_BACK_S", 0):
            cap._vin_route()
        self.assertEqual(cap._end_nominal(), {})                            # 主機板供電中：不回標稱
        cap.psu.sent.clear()
        self.assertTrue(cap._vsel_release("結束"))
        self.assertEqual(cap.vsel_fn.calls[-1], False)
        self.assertFalse(cap._vsel_on)
        self.assertFalse(cap._n7_mb())
        self.assertEqual(cap._end_nominal(), {1: 3.3})
        cap._arb_safe("結束")
        self.assertIn("VOLT 3.3,(@1)", cap.psu.sent)
        self.assertIn("OUTP ON,(@1)", cap.psu.sent)
        self.assertTrue(any("切回 N6705（NC）" in x for x in cap.logs), cap.logs)

    def test_release_fail_keeps_n6705_off(self):
        cap = self._vcap("3.3", fail="set")
        cap._vsel_on = True
        self.assertFalse(cap._vsel_release("結束"))
        self.assertTrue(cap._n7_mb())                                       # 還在主機板 → N6705 維持 OFF
        self.assertEqual(cap._end_nominal(), {})
        self.assertTrue(any("放開失敗" in x for x in cap.logs), cap.logs)

    def test_pwrdis_motherboard_also_switches(self):
        """Test ID 13 DUT 供電通道填 0（主機板供電）→ 一樣吸合；填 1（N6705 CH1）→ 確認放開"""
        from unittest import mock
        cap = self._vcap("3.3", tpl="SV13")
        cap.cfg["arb"]["chans"][0]["p"] = {"vin": "3.3", "vch": "0", "pch": "3"}
        cap.cfg["arb"]["chans"][0]["ch"] = 3
        self.assertTrue(cap._vin_mb())
        with mock.patch.object(NZ, "VIN_BACK_S", 0):
            self.assertTrue(cap._vin_route())
        self.assertEqual(cap.vsel_fn.calls, [None, True])
        self.assertLess(cap.psu.sent.index("OUTP OFF,(@3)"), cap.vsel_fn.at_psu[0])
        self.assertTrue(cap._vsel_release("結束"))
        self.assertFalse(cap._vin_mb())
        cap = self._vcap("3.3", prev=True, tpl="SV13")
        cap.cfg["arb"]["chans"][0]["p"] = {"vin": "3.3", "vch": "1", "pch": "3"}
        cap.cfg["arb"]["chans"][0]["ch"] = 3
        self.assertFalse(cap._vin_mb())
        cap._vin_route()
        self.assertEqual(cap.vsel_fn.calls, [None, False])
        for c in ("OUTP OFF,(@3)", "OUTP OFF,(@1)"):                         # PWRDIS 通道＋DUT VIN 通道先關
            self.assertLess(cap.psu.sent.index(c), cap.vsel_fn.at_psu[0])

    def test_wiring_other_tid(self):
        """別的 Test ID：接線圖 USB 繼電器也畫 CH3（VIN 來源），說明寫開始前確認放開；Test ID 13 主機板供電寫吸合"""
        from scope_wave_saver import wiringspec as WS
        relay = {"ch": "4", "wr": "NO", "pson": "1", "vsel": "3"}
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV3", "p": {"vin": "3.3"}}], "nsweep": 3}}
        rl = next(g for g in WS.build_spec(cfg, relay=relay)["groups"] if g.get("name") == "USB 繼電器")
        self.assertTrue(any(x[0] == "CH3 COM／NC／NO" for x in rl["lines"]), rl["lines"])
        txt = "\n".join(x for _t, lines in WS.guide_sections(cfg, relay) for x in lines)
        self.assertIn("這一輪用 N6705 → 開始前確認 CH3 放開", txt)
        cap_only = {"arb": None}
        rl2 = next(g for g in WS.build_spec(cap_only, relay=relay)["groups"] if g.get("name") == "USB 繼電器")
        self.assertFalse(any("VIN 來源" in str(x[1]) for x in rl2["lines"]))     # 只擷取：不畫
        pw = {"arb": {"chans": [{"ch": 3, "tpl": "SV13", "p": {"vin": "3.3", "vch": "0", "pch": "3"}}], "nsweep": 2}}
        sp = WS.build_spec(pw, relay=relay)
        self.assertTrue(any("CH3 吸合（NO 主機板）" in n for n in sp["notes"]), sp["notes"])
        txt = "\n".join(x for _t, lines in WS.guide_sections(pw, relay) for x in lines)
        self.assertIn("這一輪 DUT VIN 由主機板供電 → 開始時 CH3 吸合", txt)

    def test_vin_src_text(self):
        cap = self._vcap("3.3")
        cap.cfg["arb"]["chans"][0]["p"]["freq"] = "Initial"
        NZ.run_begin(cap)
        self.assertEqual(cap._n7["vsel"], 3)
        self.assertTrue(any("relay CH3 吸合 → NO 主機板" in x for x in cap.logs), cap.logs)

    def test_wiring_relay(self):
        from scope_wave_saver import wiringspec as WS
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3")}], "nsweep": 30}}
        sp = WS.build_spec(cfg, relay={"ch": "4", "wr": "NO", "pson": "1"})
        psu = next(g for g in sp["groups"] if g.get("name") == "N6705C")
        self.assertEqual(psu["lines"], [("CH1 輸出 OFF（接 relay CH3 NC）", "—", "")])
        rl = next(g for g in sp["groups"] if g.get("name") == "USB 繼電器")
        self.assertIn(("CH3 COM／NC／NO", "DUT VIN 來源（NC ← N6705、NO ← 主機板）", "吸合 = 主機板"), rl["lines"])
        self.assertTrue(any("USB 繼電器 CH3 切換" in n for n in sp["notes"]), sp["notes"])
        txt = "\n".join(x for _t, lines in WS.guide_sections(cfg, {"ch": "4", "wr": "NO", "pson": "1"}) for x in lines)
        self.assertIn("CH1 ＋ → USB 繼電器 CH3 NC", txt)
        self.assertIn("CH3 切 DUT VIN 來源", txt)
        u2 = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="12")}], "nsweep": 30}}
        psu2 = next(g for g in WS.build_spec(u2)["groups"] if g.get("name") == "N6705C")
        self.assertIn("經 relay CH3 NC", psu2["lines"][0][2])
        off = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3", vrel="0")}], "nsweep": 30}}
        psu3 = next(g for g in WS.build_spec(off)["groups"] if g.get("name") == "N6705C")
        self.assertEqual(psu3["lines"], [("CH1 輸出 OFF（不接 DUT）", "—", "")])    # 0：轉接板自己切（同 0.146）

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

    def test_wiring_motherboard(self):
        """0.146 轉接板自己切（VIN 來源 relay CH 填 0）；relay 切的見 test_wiring_relay"""
        from scope_wave_saver import wiringspec as WS
        cfg = {"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="3.3", vrel="0")}], "nsweep": 30}}
        sp = WS.build_spec(cfg)
        psu = next(g for g in sp["groups"] if g.get("name") == "N6705C")
        self.assertEqual(psu["lines"], [("CH1 輸出 OFF（不接 DUT）", "—", "")])      # 不畫到 DUT 的線
        self.assertTrue(any("DUT VIN 由主機板供電" in n for n in sp["notes"]), sp["notes"])
        g = next(g for g in sp["groups"] if "T3AFG" in g.get("name", ""))
        self.assertIn("主機板", g["lines"][0][1])
        txt = "\n".join(x for _t, lines in WS.guide_sections(cfg) for x in lines)
        self.assertIn("DUT VIN 由主機板供電", txt)
        sp2 = WS.build_spec({"arb": {"chans": [{"ch": 1, "tpl": "SV7", "p": _p(vin="12")}], "nsweep": 30}})
        psu2 = next(g for g in sp2["groups"] if g.get("name") == "N6705C")
        self.assertEqual(psu2["lines"][0][0], "CH1 +")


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
        self.assertEqual(rows[1][8], "PASS")

    def test_no_results_no_tables(self):
        self.assertEqual(NZ.report_tables([{"seq": 1}]), [])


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
