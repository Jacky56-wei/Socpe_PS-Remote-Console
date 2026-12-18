# -*- coding: utf-8 -*-
"""0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t → 回 3.3 V」，
觸發在 OFF 那一刻）→ ARB = VIN 停留 → 0 V OFF t → 回到 VIN（保持）；輔 6104B 用 VIN ↓ 自己觸發、觸發點第 2 格，
每個 case 依 OFF t 開輔時基；Mean 取 OFF 前；VIN Width = OFF 時間（LeCroy：第一個轉態是下降 → 量下降到上升）；
舊 pattern 匯入／編輯過的 case 不再套用；UI 開始前讀回示波器的斜率不再蓋掉 Test ID 規定的斜率"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import arbtpl as T  # noqa: E402
from scope_wave_saver import capture as C  # noqa: E402
from scope_wave_saver import pmeas as PM  # noqa: E402


class Pattern(unittest.TestCase):
    def test_steps_on_off_on(self):
        p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV11"]}
        p.update(t="10/730", vin="3.3", on0="2s")
        cs = T.tid_cases("SV11", p)
        self.assertEqual([c["label"] for c in cs], ["OFF t 10 ms", "OFF t 730 ms"])
        cfg = cs[1]["make"](1)
        st = [s_[:2] for s_ in cfg.steps]
        self.assertEqual(st[0], [3.3, 2.0])                                   # DUT 供電電壓先停 2 s
        self.assertEqual(st[1][0], 0.0)
        self.assertAlmostEqual(st[1][1], 0.73)                                # OFF t
        self.assertEqual(st[2][0], 3.3)                                       # 回到 DUT 供電電壓
        self.assertTrue(cfg.last_value)                                       # ARB 結束停在 VIN（DUT 繼續有電）
        v0, v1, top = C._arb_levels(cfg)
        self.assertEqual((v0, v1, top), (3.3, 3.3, 3.3))

    def test_old_override_ignored(self):
        old = {"name": "SV11", "shape": "UDEF", "steps": [[0.0, 2.0, 0, "OFF（t 計時起點前）"], [3.3, 0.01, 1, "ON"],
                                                           [0.0, 2.0, 0, "OFF 2 s"], [3.3, 0.002, 1, "ON"]]}
        new = {"name": "SV11", "shape": "UDEF", "steps": [[3.3, 1.0, 0, "ON"], [0.0, 0.01, 0, "OFF"], [3.3, 0.002, 0, "ON"]]}
        self.assertIsNone(T.case_override({"override": {"0": old}}, 0))
        self.assertEqual(T.case_override({"override": {"0": new}}, 0), new)


class Timebase(unittest.TestCase):
    def test_covers_off_and_back(self):
        for t_off in (0.01, 0.04, 0.25, 0.73, 1.0, 5.0):
            td, dl = C.tid11_timebase(t_off, 0.05)
            d = 5 + dl / td
            self.assertAlmostEqual(d, C.TID11_TRIG_DIV)
            self.assertGreaterEqual(td, 0.05)
            self.assertGreaterEqual((10 - d) * td, 1.3 * t_off + C.TID11_AFTER_S - 1e-9, (t_off, td))
            m = td / 10 ** np.floor(np.log10(td) + 1e-9)
            self.assertTrue(any(abs(m - k) < 1e-6 for k in (1, 2, 5)), td)

    def test_real(self):
        self.assertEqual(C.tid11_timebase(0.01, 0.05), (0.05, -0.15))         # 觸發後 400 ms 夠
        self.assertEqual(C.tid11_timebase(0.73, 0.05), (0.2, -0.6))           # OFF 730 ms → 0.2 s/div、觸發後 1.6 s
        self.assertEqual(C.tid11_timebase(1.0, 0.05), (0.2, -0.6))

    def test_std(self):
        self.assertEqual(C.SLAVE_TB_STD["SV11"], (0.05, -0.15))
        self.assertEqual(T.TID_SLOPE["SV11"], "NEG")


class _L:
    def __init__(self, td, dl, model="6104B"):
        self.td, self.dl, self.model, self.sent = td, dl, model, []

    def q(self, c):
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")

    def w(self, c):
        self.sent.append(c)
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])


def _cap(t_list="40/730"):
    cap = C.Capture.__new__(C.Capture)
    cap.logs = []
    cap.log = cap.logs.append
    cap.links = {"slave": _L(0.05, -0.15), "master": _L(0.01, -0.0016, "8208HD")}
    p = {k: d for k, _l, d, _u, _s in T.FIELDS["SV11"]}
    p.update(t=t_list, vin="3.3")
    cap.cfg = {"arb": {"chans": [{"tpl": "SV11", "p": p, "ch": 1}], "nsweep": 2}, "count": 2,
               "chans": {"6104B": [(1, "VIN")], "8208HD": [(8, "RSTn")]}}
    cap._pm_slots = {"6104B": PM.parse(PM.fixed_rows("6104B", tpl="SV11"), "6104B", 4),
                     "8208HD": PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)}
    return cap


class CaseFlow(unittest.TestCase):
    def setUp(self):
        self._pend = C._tb_pending_path
        C._tb_pending_path = lambda role="slave": os.path.join(os.path.dirname(__file__), f"_tmp_tb_pending_tid11_{role}.json")

    def tearDown(self):
        for role in ("slave", "master"):
            try:
                os.remove(C._tb_pending_path(role))
            except OSError:
                pass
        C._tb_pending_path = self._pend

    def test_t_off_and_timebase(self):
        cap = _cap()
        cap._arb_on = lambda: True                                            # 實機（不是示範模式）→ 主收輔 AUX OUT
        self.assertAlmostEqual(cap._tid11_t(1), 0.04)
        self.assertAlmostEqual(cap._tid11_t(2), 0.73)
        ss = cap.links["slave"]
        cap._case_timebase(1)
        self.assertEqual((ss.td, ss.dl), (0.05, -0.15))
        cap._case_timebase(2)
        self.assertEqual((ss.td, ss.dl), (0.2, -0.6))
        ms = cap.links["master"]
        self.assertEqual((ms.td, ms.dl), (0.2, -0.6))                         # 0.130：主時基跟輔一樣（OFF 那一刻對齊）
        self.assertTrue(any("OFF t 730 ms" in x for x in cap.logs), cap.logs)
        cap._restore_timebase()
        self.assertEqual((ss.td, ss.dl), (0.05, -0.15))
        self.assertEqual((ms.td, ms.dl), (0.01, -0.0016))                     # 主改回使用者時基

    def test_gate_before_off(self):
        cap = _cap()
        cap._case_timebase(2)
        for m in ("6104B", "8208HD"):
            g = [s for s in cap._pm_slots[m] if s["param"] == "MEAN"][0]["tgate"]
            self.assertLess(g[1], 0, m)                                       # Mean 取 OFF（觸發）前 = DUT 供電電壓
        self.assertIsNone([s for s in cap._pm_slots["6104B"] if s["param"] == "WIDN"][0].get("gate"))

    def test_slave_self_trigger(self):
        cap = _cap()
        cap._arb_on = lambda: True
        self.assertEqual(cap._slave_self_trig(), (1, 3.135))                  # 輔 C1 VIN 下降 95 %

    def test_width_is_off_time(self):
        t = np.linspace(-0.1, 0.4, 50001)
        y = np.where((t >= 0.0) & (t < 0.04), 0.0, 3.3)                      # OFF 40 ms 後回到 3.3 V
        self.assertAlmostEqual(PM.local({"param": "WIDN", "ch1": 1}, {1: (t, y)}), 0.04, delta=1e-4)   # 下降 → 上升
        y2 = np.where((t >= 0.0) & (t < 0.04), 3.3, 0.0)                     # 舊 pattern：正脈衝 → 上升到下降
        self.assertAlmostEqual(PM.local({"param": "WID", "ch1": 1}, {1: (t, y2)}), 0.04, delta=1e-4)
        self.assertIsNone(PM.local({"param": "WID", "ch1": 1}, {1: (t, y)}))   # 同示波器：Width 不量負脈衝


class OffAnalysis(unittest.TestCase):
    """0.128：Test ID 11 VIN OFF 到 0 V 也跑 VIN dip 分析（VBUS／BUSPG／DUT reset）→ 報告「關鍵實測」VIN OFF＋判讀"""
    def test_brownout_hook_and_key(self):
        cap = _cap("10")
        cap._arb_on = lambda: True
        cap._m_reset = False
        cap.cfg["chans"]["6104B"] = [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]
        t = np.linspace(-0.1, 0.4, 5001)
        off = (t >= 0.0) & (t < 0.01)
        vin = np.where(off, 0.0, 3.3)
        vbus = np.where(off, 2.91, 3.25)                                      # PLP 接手穩壓
        pg = np.where(off, 0.0, 3.3)
        w = {("6104B", 1): (t, vin), ("6104B", 2): (t, vbus), ("6104B", 3): (t, pg)}
        r = cap._brownout(3, w, True)
        self.assertTrue(r["dip"])
        self.assertAlmostEqual(r["dip_ms"], 10.0, delta=0.5)
        self.assertEqual(r["verdict"], "直接回復（PLP 沒重開，rebuck）")
        self.assertTrue(any(x.startswith("第 3 次 Test ID 11 ON-OFF-ON：") for x in cap.logs), cap.logs)
        from scope_wave_saver import report as R
        js = {"brownout": r, "pmeas": [{"示波器": "6104B", "訊號": "VIN", "參數": "WIDN", "示波器值": 0.01, "PC 計算": 0.01}]}
        k = R._key_of(11, "OFF t 10 ms", [js])
        self.assertIn("VIN OFF 10.00 ms", k)
        self.assertIn("直接回復", k)
        self.assertNotIn("VIN ON", k)


class HostOnFlow(unittest.TestCase):
    """0.129（12-15「test id 11 進入 os 後，認到 disk，再做 arb 控制，再做認碟」「目的為 os 認到 disk 後，vin 不穩定再回復，
    驗證能否再認到 disk」）→ 主機一直開著、ARB 後主機開著 rescan；認不到 = FAIL（重開只為下一個 case）"""
    def _cap(self, tpl="SV11", gate_fail="next"):
        import threading
        from scope_wave_saver import nvmecheck as NV
        cap = _cap()
        cap.cfg["arb"]["chans"][0]["tpl"] = tpl
        cap._arb_on = lambda: True
        cap._is_pwrdis = lambda: False
        cap.psu = None
        cap.stop_evt = threading.Event()
        cap._nohot = None
        cap.gate_fails = []
        cap.reboots = []
        cap.emit = lambda *a, **k: None

        def reboot(log, stop_evt, **kw):
            cap.reboots.append(kw)
            cap._nv.after = True
            return True, "重開 OK"
        cap.lr_after = NV.DROP
        cap.cfg["nvme"] = {"gate": True, "gate_s": 0.2, "gate_fail": gate_fail, "reboot": reboot,
                           "reboot_each": reboot}

        class _NV:
            enabled = True
            after = False
            kicks = []

            def kick(self, seq, phase, delay):
                self.kicks.append(phase)
                return True

            def wait(self, seq):
                return {"result": NV.OK, "found": 1} if self.after else {"result": NV.DROP, "found": 0}

            def link_reset_check(self, seq, bdfs=None):
                self.kicks.append("link reset")
                ok = cap.lr_after == NV.OK
                return True, "0000:01:00.0 上一層 0000:00:01.1 Secondary Bus Reset → rescan", (
                    {"result": NV.OK, "found": 1, "link": "32GT/s x4"} if ok else {"result": NV.DROP, "found": 0})
        cap._nv = _NV()
        cap._nv.kicks = []
        return cap, NV

    def test_no_hotplug_off_for_tid11(self):
        cap, _NV = self._cap()
        self.assertTrue(cap._hoston_tid())
        self.assertFalse(cap._no_hotplug())                                   # M.2 3.3 V，但 Test ID 11 主機開著
        cap10, _NV = self._cap("SV10")
        self.assertTrue(cap10._no_hotplug())                                  # 其他 M.2 Test ID 照舊主機關著上電

    def test_kick_rescans_with_host_on(self):
        cap, _NV = self._cap()
        cap._nvme_kick(1, "Test ID 11 回到 VIN 之後", 0.5)
        self.assertEqual(cap._nv.kicks, ["Test ID 11 回到 VIN 之後"])
        self.assertIsNone(getattr(cap, "_nohot_seq", None))

    def test_drop_is_fail_even_if_reboot_finds(self):
        cap, NV = self._cap()
        res = cap._nvme_gate(2, {"result": NV.DROP, "found": 0})
        self.assertEqual(res["result"], NV.DROP)                              # 主機開著認不到 = FAIL
        self.assertEqual(cap.gate_fails, [2])
        self.assertEqual(res["reboot"]["after"], NV.OK)                       # 重開後認到（給下一個 case）
        self.assertIn("主機沒重開，VIN 回復後", res["detail"])
        self.assertFalse(cap._nohot)                                          # 不切成「主機關著上電」
        self.assertEqual(cap._nv.kicks[0], "link reset")                     # 0.130：先 link reset 再認碟
        self.assertEqual(res["link_reset"]["after"], NV.DROP)
        self.assertIn("link reset（Secondary Bus Reset）後仍認不到", res["detail"])
        self.assertIn("重開測試主機後認到 OK", res["detail"])

    def test_link_reset_recovers_no_reboot(self):
        """12-15 使用者：「認到：記 pass，註明『link reset 後認到、不用重開主機』」"""
        cap, NV = self._cap()
        cap.lr_after = NV.OK
        res = cap._nvme_gate(4, {"result": NV.DROP, "found": 0, "attempts": 2})
        self.assertEqual(res["result"], NV.OK)                                # link reset 後認到 = PASS
        self.assertEqual(cap.gate_fails, [])
        self.assertEqual(res["link_reset"]["first"], NV.DROP)
        self.assertIn("自動認碟 2 次認不到 → link reset 後認到、不用重開主機", res["detail"])
        self.assertEqual(cap.reboots, [])                                     # link reset 就回來 → 不重開主機

    def test_stop_still_link_resets(self):
        """0.131（12-15 實機：「認不到時」= 停止 → 第 1 個 case 沒 link reset 就停）：link reset 是 Test ID 11 流程，「停止」也做"""
        cap, NV = self._cap(gate_fail="stop")
        cap.lr_after = NV.OK
        res = cap._nvme_gate(5, {"result": NV.DROP, "found": 0})
        self.assertEqual(res["result"], NV.OK)                                # link reset 後認到 = PASS、不停
        self.assertFalse(cap.stop_evt.is_set())
        cap2, NV = self._cap(gate_fail="stop")
        res2 = cap2._nvme_gate(6, {"result": NV.DROP, "found": 0})
        self.assertEqual(cap2._nv.kicks[0], "link reset")
        self.assertIn("link reset 後仍認不到 → 停止", res2["detail"])
        self.assertEqual(cap2.reboots, [])                                    # 停止 = 不重開主機，留現場
        self.assertTrue(cap2.stop_evt.is_set())

    def test_found_after_arb_is_pass(self):
        cap, NV = self._cap()
        res = cap._nvme_gate(3, {"result": NV.OK, "found": 1})
        self.assertEqual(res["result"], NV.OK)
        self.assertEqual(cap.reboots, [])

    def test_no_reboot_between_cases(self):
        cap, _NV = self._cap()
        cap._reboot_between(1, 5)
        self.assertEqual(cap.reboots, [])


class RevSync(unittest.TestCase):
    """0.130（12-15「直接做」「6104 aux out to 8208 ext 明天 cable 加上」）：輔 VIN ↓ → AUX OUT → 主 EXT，兩台在 OFF 那一刻對齊"""
    def _cap(self):
        cap = _cap()
        cap._arb_on = lambda: True
        cap.links["slave"].dev = type("D", (), {"sim": False})()
        cap.links["master"].dev = type("D", (), {"sim": False})()
        return cap

    def test_trigger_cmds(self):
        cap = self._cap()
        self.assertTrue(cap._rev_sync())
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._apply_trig(ms)
        self.assertEqual(ms.sent[-3:], ["TRIG_SELECT EDGE,SR,EX10,HT,OFF", "EX10:TRIG_LEVEL 0.5", "EX10:TRIG_SLOPE POS"])
        cap._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,C1,HT,OFF", ss.sent)                # 輔 C1 VIN ↓
        self.assertIn("AUXILIARY_OUTPUT TRIGGER_OUT", ss.sent)                 # 輔 AUX OUT = Trigger Out
        self.assertTrue(any("6104B 背板 AUX OUT ──BNC── 8208HD EXT" in x for x in cap.logs), cap.logs)

    def test_fallback_and_demo(self):
        cap = self._cap()
        cap._rev_off = True                                                    # 線沒接 → 之後主改回 RSTn ↓
        self.assertFalse(cap._rev_sync())
        ms = cap.links["master"]
        cap._apply_trig(ms)
        self.assertNotIn("TRIG_SELECT EDGE,SR,EX10,HT,OFF", ms.sent)
        demo = _cap()
        demo._arb_on = lambda: True
        demo.links["master"].dev = type("D", (), {"sim": True})()
        self.assertFalse(demo._rev_sync())                                     # 示範模式不用

    def test_rstn_dropped(self):
        cap = self._cap()
        cap.cfg["chans"]["8208HD"] = [(8, "RSTn")]
        t = np.linspace(-0.1, 0.4, 5001)
        hi = np.full_like(t, 1.8)
        self.assertFalse(cap._rstn_dropped({("8208HD", 8): (t, hi)}))         # 一直 H = 沒 reset
        lo = np.where((t > 0.2) & (t < 0.25), 0.0, 1.8)
        self.assertTrue(cap._rstn_dropped({("8208HD", 8): (t, lo)}))          # OFF 後拉低 = reset
        self.assertIsNone(cap._rstn_dropped({}))

    def test_brownout_reset_unknown(self):
        cap = self._cap()
        cap._m_reset = None
        cap.cfg["chans"]["6104B"] = [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")]
        t = np.linspace(-0.1, 0.4, 5001)
        off = (t >= 0.0) & (t < 0.01)
        w = {("6104B", 1): (t, np.where(off, 0.0, 3.3)), ("6104B", 2): (t, np.where(off, 2.91, 3.25)),
             ("6104B", 3): (t, np.where(off, 0.0, 3.3))}
        r = cap._brownout(1, w, True)
        self.assertIsNone(r["reset"])
        self.assertIn("不確定", r["verdict"])

    def test_wiring_note(self):
        from scope_wave_saver import wiringspec as WS
        sec = WS.guide_sections({"arb": {"chans": [{"tpl": "SV11", "p": {"vin": "3.3"}}]}, "chans": {}})
        txt = "\n".join(x for _h, ls in sec for x in ls)
        self.assertIn("6104B 背板 AUX OUT（Trigger Out）──BNC── 8208HD EXT", txt)


class LinkResetHost(unittest.TestCase):
    """0.130 nvmehost.link_reset：Linux 測試主機對碟上一層 PCIe 埠做 Secondary Bus Reset 再 rescan"""
    class _H:
        def __init__(self, out="RP=0000:00:01.1", rc=0, win=False):
            self.out, self.rc, self.cmds, self.is_windows = out, rc, [], win

        def run(self, cmd, timeout=30):
            self.cmds.append((cmd, timeout))
            return self.rc, self.out, ""

    def test_ok(self):
        from scope_wave_saver import nvmehost as NH
        h = self._H()
        ok, msg = NH.link_reset(h, ["0000:01:00.0"])
        self.assertTrue(ok, msg)
        self.assertIn("0000:00:01.1 Secondary Bus Reset", msg)
        cmd = h.cmds[0][0]
        self.assertIn("bdf=0000:01:00.0; bus=1", cmd)
        self.assertIn("setpci -s $rp 3e.w=40:40", cmd)                         # Bridge Control bit 6 = 1
        self.assertIn("setpci -s $rp 3e.w=00:40", cmd)                         # 再放 0
        self.assertIn("/sys/bus/pci/rescan", cmd)
        self.assertGreaterEqual(h.cmds[0][1], 60)

    def test_errors(self):
        from scope_wave_saver import nvmehost as NH
        self.assertFalse(NH.link_reset(self._H("NO_ROOT_PORT", 3), ["0000:01:00.0"])[0])
        self.assertIn("setpci 失敗", NH.link_reset(self._H("SETPCI_FAIL", 4), ["0000:01:00.0"])[1])
        self.assertFalse(NH.link_reset(self._H(), [])[0])                      # 不知道 BDF
        self.assertFalse(NH.link_reset(self._H(win=True), ["0000:01:00.0"])[0])   # Windows 不支援

    def test_auto_rescan_demo(self):
        from scope_wave_saver import nvmecheck as NC
        ar = NC.AutoRescan({"on": True, "auto": True, "sim": True}, log=lambda *_: None)
        ok, msg, res = ar.link_reset_check(1, ["0000:01:00.0"])
        self.assertTrue(ok, msg)
        self.assertEqual(res["phase"], "link reset 後")


class GuiSlope(unittest.TestCase):
    """UI：Test ID 規定的斜率優先；示波器讀回不算使用者設定；使用者在這個 Test ID 點過才不覆蓋"""
    def _fake(self, tpl):
        from scope_wave_saver import gui as G

        class V:
            def __init__(self, v):
                self.v = v

            def get(self):
                return self.v

            def set(self, v):
                self.v = v
        a = G.WaveSaverUI.__new__(G.WaveSaverUI)
        a._T = T
        a.v = {"arb_tpl": V(tpl), "trig_slope": V("EITHER")}
        a._sync_trig_level = lambda: None
        a._trig_slope_user, a._trig_slope_user_tpl = False, None
        return a

    def test_tid_slope_wins(self):
        try:
            a = self._fake("SV11")
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"gui 載入不了：{e}")
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "NEG")
        a.v["trig_slope"].set("EITHER")
        a._on_slope_click()                                  # 使用者在 Test ID 11 點了 Either → 保留
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "EITHER")
        a.v["arb_tpl"].set("SV10")                           # 換 Test ID → 回到 Test ID 10 的 ↑
        a._sync_trig_from_tpl()
        self.assertEqual(a.v["trig_slope"].get(), "POS")
        a.v["arb_tpl"].set("CUSTOM")
        self.assertIsNone(a._tid_slope())


if __name__ == "__main__":
    unittest.main()
