# -*- coding: utf-8 -*-
"""0.137（12-16 使用者：「6104 aux out to 8208 ext，test id 已經有自動化開啟觸發功能了是嗎」→ 只有 Test ID 11 →
「一起改為實體線觸發」）：Test ID 12 brownout 也改成輔 VIN ↓ 觸發 → 6104B AUX OUT ──BNC── 8208HD EXT 一起觸發，
主時基跟輔一樣（0.5 s/div、觸發點第 1 格），RSTn 有沒有掉看主波形；線沒接 → 第一個 case 主強制擷取，之後改回主 RSTn ↓、主時基改回"""
from __future__ import annotations

import os
import sys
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
from scope_wave_saver import report as R  # noqa: E402


class _L:
    def __init__(self, td, dl, model, sim=False):
        self.td, self.dl, self.model, self.sent = td, dl, model, []
        self.dev = type("D", (), {"sim": sim})()

    def q(self, c):
        if c.startswith("VBS?"):
            return "VBS TriggerOut"
        return {"TIME_DIV?": f"{self.td:E}", "TRIG_DELAY?": f"{self.dl:E}"}.get(c, "")

    def w(self, c):
        self.sent.append(c)
        if c.startswith("TIME_DIV "):
            self.td = float(c.split()[1])
        if c.startswith("TRIG_DELAY "):
            self.dl = float(c.split()[1])


def _cap(tpl="SV12", sim=False):
    cap = C.Capture.__new__(C.Capture)
    cap.logs = []
    cap.log = cap.logs.append
    cap.links = {"slave": _L(0.5, -2.0, "6104B", sim), "master": _L(0.01, -0.0016, "8208HD", sim)}
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    p.update(vin="3.3")
    cap.cfg = {"arb": {"chans": [{"tpl": tpl, "p": p, "ch": 1}], "nsweep": 2}, "count": 2,
               "chans": {"6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG")], "8208HD": [(8, "RSTn")]}}
    cap._arb_on = lambda: True
    cap._pm_slots = {"6104B": PM.parse(PM.fixed_rows("6104B", tpl=tpl), "6104B", 4),
                     "8208HD": PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)}
    return cap


class Tid12RevSync(unittest.TestCase):
    def setUp(self):
        self._pend = C._tb_pending_path
        C._tb_pending_path = lambda role="slave": os.path.join(os.path.dirname(__file__), f"_tmp_tb_pending_tid12_{role}.json")

    def tearDown(self):
        for role in ("slave", "master"):
            try:
                os.remove(C._tb_pending_path(role))
            except OSError:
                pass
        C._tb_pending_path = self._pend

    def test_trigger_cmds(self):
        cap = _cap()
        self.assertTrue(cap._rev_tid())
        self.assertTrue(cap._rev_sync())
        ms, ss = cap.links["master"], cap.links["slave"]
        cap._apply_trig(ms)
        self.assertEqual(ms.sent[-3:], ["TRIG_SELECT EDGE,SR,EX10,HT,OFF", "EX10:TRIG_LEVEL 0.5", "EX10:TRIG_SLOPE POS"])
        cap._apply_slave_trig(ss)
        self.assertIn("TRIG_SELECT EDGE,SR,C1,HT,OFF", ss.sent)                # 輔 C1 VIN ↓
        self.assertIn("AUXILIARY_OUTPUT TRIGGER_OUT", ss.sent)                 # 輔 AUX OUT = Trigger Out
        txt = "\n".join(cap.logs)
        self.assertIn("Test ID 12：輔 6104B AUX OUT 設成 Trigger Out → 主 8208HD 改 EXT 觸發", txt)
        self.assertIn("Test ID 12：輔 6104B 用 C1 VIN 下降", txt)
        self.assertNotIn("各自觸發", txt)

    def test_master_timebase_follows_and_restores(self):
        cap = _cap()
        ms = cap.links["master"]
        cap._case_timebase(1)
        self.assertEqual((ms.td, ms.dl), C.SLAVE_TB_STD["SV12"])               # 主時基 = 輔標準時基
        self.assertTrue(any("第 1 次：主 8208HD 時基跟輔一樣 0.5 s/div、觸發點第 1 格" in x for x in cap.logs), cap.logs)
        n = len(ms.sent)
        cap._case_timebase(2)
        self.assertEqual(len(ms.sent), n)                                      # 一樣就不再送
        cap._restore_timebase()
        self.assertEqual((ms.td, ms.dl), (0.01, -0.0016))                      # 跑完改回使用者時基

    def test_fallback_restores_master(self):
        cap = _cap()
        ms = cap.links["master"]
        cap._case_timebase(1)
        cap._rev_off = True                                                    # 線沒接 → 改回主 RSTn ↓
        self.assertFalse(cap._rev_sync())
        cap._case_timebase(2)
        self.assertEqual((ms.td, ms.dl), (0.01, -0.0016))                      # 主時基也改回
        cap._apply_trig(ms)
        self.assertNotIn("EX10:TRIG_SLOPE POS", ms.sent[-3:])

    def test_demo_and_other_tids(self):
        self.assertFalse(_cap(sim=True)._rev_sync())                          # 示範模式（SimBus 沒有 EXT）不用
        for tpl in ("SV3", "SV4", "SV5", "SV10", "SV13"):
            self.assertFalse(_cap(tpl)._rev_sync(), tpl)                       # 其他 Test ID 照舊主 RSTn → 輔 EXT
        self.assertTrue(_cap("SV11")._rev_sync())

    def test_reset_from_rstn_wave(self):
        """主在 dip 那一刻觸發 → RSTn 有沒有掉 = DUT reset（brownout 判讀）"""
        cap = _cap()
        t = np.linspace(-0.5, 4.5, 50001)
        dip = (t >= 0.0) & (t < 0.003)
        w = {("6104B", 1): (t, np.where(dip, 2.5, 3.3)), ("6104B", 2): (t, np.where(dip, 2.9, 3.27)),
             ("6104B", 3): (t, np.full_like(t, 3.3)), ("8208HD", 8): (t, np.full_like(t, 1.8))}
        cap._m_reset = cap._rstn_dropped(w)
        self.assertFalse(cap._m_reset)
        r = cap._brownout(1, w, True)
        self.assertFalse(r["reset"])
        w[("8208HD", 8)] = (t, np.where((t > 0.2) & (t < 0.25), 0.0, 1.8))
        cap._m_reset = cap._rstn_dropped(w)
        self.assertTrue(cap._brownout(1, w, True)["reset"])

    def test_wiring_note_and_report(self):
        from scope_wave_saver import wiringspec as WS
        sec = WS.guide_sections({"arb": {"chans": [{"tpl": "SV12", "p": {"vin": "3.3"}}]}, "chans": {}})
        txt = "\n".join(x for _h, ls in sec for x in ls)
        self.assertIn("兩條 BNC 都常態接著", txt)
        self.assertIn("6104B 背板 AUX OUT（Trigger Out）──BNC── 8208HD EXT", txt)
        self.assertIn("這個 Test ID 用反向那條", txt)
        self.assertIn("8208HD EXT 一起觸發，兩台時間對齊", R._CRIT[12])


if __name__ == "__main__":
    unittest.main()
