# -*- coding: utf-8 -*-
"""0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）：
USB 繼電器一路切輔 6104B C4 量的訊號：COM = C4 探棒、NC = VSTR、NO = PWRDIS IO。
Test ID 13 → 吸合（量 PWRDIS），跑完放開；其他 Test ID → 開始時放開（量 VSTR）。"""
from __future__ import annotations

import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scope_wave_saver import rails as RL          # noqa: E402
from scope_wave_saver import wiringspec as WS     # noqa: E402
from tests.test_pwrdis_probe import _Ln, _cap     # noqa: E402


def _mk(tpl, fn=None):
    cap = _cap(tpl, _Ln())
    cap.stop_evt = threading.Event()
    cap.C4_RELAY_SETTLE_S = 0.0
    cap.c4_fn = fn
    cap._c4_on = False
    return cap


class _Relay:
    """假的繼電器：記每次要的狀態；fail = 這幾次呼叫丟例外"""

    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, pwrdis, log):
        self.calls.append(bool(pwrdis))
        if len(self.calls) in self.fail:
            raise OSError("USB 繼電器沒接")
        return f"CH3 {'吸合（COM–NO）' if pwrdis else '放開（COM–NC）'}"


class CaptureRelayTest(unittest.TestCase):
    def test_tid13_energize_then_release(self):
        r = _Relay()
        cap = _mk("SV13", r)
        self.assertTrue(cap._c4_want_pwrdis())
        cap._c4_relay_apply()
        self.assertEqual(r.calls, [True])                                   # 吸合 = COM–NO = PWRDIS
        self.assertTrue(cap._c4_on)
        self.assertIn("輔 C4 量 PWRDIS", cap.logs[-1])
        cap._c4_relay_release()                                             # 整輪跑完（finally）
        self.assertEqual(r.calls, [True, False])
        self.assertFalse(cap._c4_on)
        self.assertIn("回到 VSTR", cap.logs[-1])
        cap._c4_relay_release()                                             # 已經放開 → 不再動
        self.assertEqual(r.calls, [True, False])

    def test_other_tid_release_at_start_only(self):
        for tpl in ("SV3", "SV4", "SV5", "SV7", "SV10", "SV11", "SV12"):
            r = _Relay()
            cap = _mk(tpl, r)
            self.assertFalse(cap._c4_want_pwrdis(), tpl)
            cap._c4_relay_apply()
            self.assertEqual(r.calls, [False], tpl)                         # 放開 = COM–NC = VSTR（上一輪沒放開也救得回來）
            self.assertIn("輔 C4 量 VSTR", cap.logs[-1])
            cap._c4_relay_release()
            self.assertEqual(r.calls, [False], tpl)                         # 跑完不用再動

    def test_not_configured_does_nothing(self):
        cap = _mk("SV13", None)                                             # ④ 選「無」→ 人工換探棒（照舊）
        cap._c4_relay_apply()
        cap._c4_relay_release()
        self.assertEqual(cap.logs, [])

    def test_tid13_switch_fail_stops_run(self):
        cap = _mk("SV13", _Relay(fail={1}))
        with self.assertRaises(RuntimeError) as cm:
            cap._c4_relay_apply()
        self.assertIn("切不到 PWRDIS", str(cm.exception))
        self.assertIn("選「無」", str(cm.exception))
        self.assertFalse(cap._c4_on)

    def test_other_tid_release_fail_only_warns(self):
        cap = _mk("SV10", _Relay(fail={1}))
        cap._c4_relay_apply()                                               # 不丟例外，照跑
        self.assertTrue(cap.logs[-1].startswith("⚠ 繼電器放不開"))
        self.assertIn("VSTR 讀值要確認", cap.logs[-1])

    def test_release_fail_warns(self):
        r = _Relay(fail={2})
        cap = _mk("SV13", r)
        cap._c4_relay_apply()
        cap._c4_relay_release()
        self.assertTrue(cap.logs[-1].startswith("⚠ 繼電器放不開"))
        self.assertTrue(cap._c4_on)                                         # 還沒放開 → 下一輪開始會再放一次

    def test_name_logs_follow_relay(self):
        cap = _mk("SV13", _Relay())
        cap._slave_names_apply()
        self.assertTrue(any("繼電器會把 C4 切到 PWRDIS IO，不用換探棒" in x for x in cap.logs), cap.logs)
        cap._slave_names_restore()
        self.assertIn("繼電器放開後 C4 回到 VSTR", cap.logs[-1])
        cap = _mk("SV13", None)
        cap._slave_names_apply()
        self.assertTrue(any("C4 探棒改勾 PWRDIS IO" in x for x in cap.logs), cap.logs)
        cap._slave_names_restore()
        self.assertIn("C4 探棒要夾回 VSTR", cap.logs[-1])


class WiringTest(unittest.TestCase):
    def _cfg(self, tpl):
        names = RL.names_for(tpl)
        return {"arb": {"chans": [{"tpl": tpl, "p": {"vin": "3.3", "hv": "3.3", "ch": "3", "vch": "1"}, "ch": 1}]},
                "chans": {m: [(i + 1, n) for i, n in enumerate(v)] for m, v in names.items()}}

    def _relay_lines(self, spec):
        return [ln for g in spec["groups"] if g.get("name") == "USB 繼電器" for ln in g["lines"]]

    def test_ch(self):
        self.assertEqual(WS.c4_relay_ch({"c4": "3"}), "3")
        self.assertEqual(WS.c4_relay_ch({"c4": "CH3"}), "3")
        for v in ("", "無", "0", None, "9"):
            self.assertEqual(WS.c4_relay_ch({"c4": v}), "", v)

    def test_spec_shows_com_nc_no(self):
        relay = {"ch": "4", "wr": "NO", "pson": "1", "c4": "3"}
        for tpl in ("SV13", "SV10"):
            spec = WS.build_spec(self._cfg(tpl), relay=relay, sim=True)
            ports = {p: (sig, note) for p, sig, note in self._relay_lines(spec)}
            self.assertIn("6104B C4 探棒", ports["CH3 COM"][0])
            self.assertIn("VSTR", ports["CH3 NC"][0])
            self.assertIn("PWRDIS", ports["CH3 NO"][0])
            self.assertIn("CH4 COM", ports)                                 # PWR_SW 照舊
            self.assertTrue(any("CH3 切輔 6104B C4" in n and "31 V" in n for n in spec["notes"]), spec["notes"])
            c4 = [ln for g in spec["groups"] if "6104" in str(g.get("name")) for ln in g["lines"] if ln[1] in ("VSTR", "PWRDIS")]
            self.assertEqual(len(c4), 1)
            self.assertIn("繼電器 CH3", c4[0][2])
        spec = WS.build_spec(self._cfg("SV13"), relay=relay, sim=True)
        self.assertTrue(any("不用換探棒" in n for n in spec["notes"]))
        self.assertFalse(any("探棒要夾回 VSTR" in n for n in spec["notes"]))

    def test_spec_without_relay_keeps_manual_text(self):
        relay = {"ch": "4", "wr": "NO", "pson": "1", "c4": ""}
        spec = WS.build_spec(self._cfg("SV13"), relay=relay, sim=True)
        self.assertNotIn("CH3 COM", [p for p, _s, _n in self._relay_lines(spec)])
        self.assertTrue(any("探棒要夾回 VSTR" in n for n in spec["notes"]))

    def test_relay_only_c4(self):
        """PWR_SW 選「無」、只有 C4 訊號那一路 → USB 繼電器那一格還是要畫"""
        spec = WS.build_spec(self._cfg("SV13"), relay={"ch": "無", "c4": "3"}, sim=True)
        self.assertEqual([p for p, _s, _n in self._relay_lines(spec)][:3], ["CH3 COM", "CH3 NC", "CH3 NO"])

    def test_guide(self):
        txt = lambda relay, tpl: "\n".join(x for _t, rows in WS.guide_sections(self._cfg(tpl), relay=relay) for x in rows)  # noqa: E731
        t13 = txt({"ch": "4", "wr": "NO", "pson": "1", "c4": "3"}, "SV13")
        self.assertIn("C4 探棒（電壓探棒）接 USB 繼電器 CH3 COM", t13)
        self.assertIn("程式自動吸合 → C4 量 PWRDIS", t13)
        self.assertNotIn("探棒要夾回 VSTR", t13)
        t10 = txt({"ch": "4", "wr": "NO", "pson": "1", "c4": "3"}, "SV10")
        self.assertIn("這輪 C4 = VSTR", t10)
        man = txt({"ch": "4", "wr": "NO", "pson": "1"}, "SV13")
        self.assertIn("探棒要夾回 VSTR", man)
        self.assertIn("④「繼電器 C4 訊號」選「無」", man)


if __name__ == "__main__":
    unittest.main()
