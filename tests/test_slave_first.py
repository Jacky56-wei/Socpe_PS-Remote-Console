# -*- coding: utf-8 -*-
"""輔機訊號列在前（VIN, VBUS, VSTR, BUSPG → CORE … RSTn）；「順序」仍依發生時間。
0.171：輔 C4 改 VSTR（電源 rail）；舊資料的 IBUS（電流）照樣排在 VSTR 後面、不編順序。"""
from __future__ import annotations

import unittest

import numpy as np

from scope_wave_saver import rails as R
from scope_wave_saver import sequencing as SQ


WANT = ["VIN", "VBUS", "VSTR", "BUSPG", "CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"]
OLD = {R.MASTER_DEF: list(R.NAMES[R.MASTER_DEF]), R.SLAVE_DEF: ["VIN", "VBUS", "BUSPG", "IBUS"]}    # 0.170 以前的接線


def _wave(t0, t1, v0, v1, n=2000, tmin=-1e-3, tmax=5e-3):
    t = np.linspace(tmin, tmax, n)
    y = np.where(t < t0, v0, np.where(t > t1, v1, v0 + (v1 - v0) * (t - t0) / (t1 - t0)))
    return t, y


def _waves_up():
    """主機 CORE 比輔機 VBUS 更早到（用來證明列序不是時間序）。"""
    # name: (t_lo, t_hi, nom)
    times = {                                   # 通道照 rails.NAMES（照 rails.NAMES）
        "VIN":    (0.10e-3, 0.20e-3, 12.0),
        "VBUS":   (0.80e-3, 0.90e-3, 12.0),
        "BUSPG":  (0.30e-3, 0.35e-3, 3.3),
        "CORE":   (0.40e-3, 0.55e-3, 0.84),
        "DDRVPP": (1.00e-3, 1.20e-3, 2.5),
        "RSTn":   (2.00e-3, 2.05e-3, 1.8),
        "VSTR":   (1.50e-3, 3.00e-3, R.VNOM["VSTR"]),        # 0.171：VBUS 上來後 Boost 才充，最後到
    }
    waves = {}
    for nm, (lo, hi, nom) in times.items():
        waves[R.find(nm)] = _wave(lo, hi, 0.0, nom)
    return waves


def _waves_old():
    """0.170 以前的資料：輔 C4 = IBUS 電流（峰值在中間，無 t_on）"""
    waves = {k: v for k, v in _waves_up().items() if k != R.find("VSTR")}
    t = np.linspace(-1e-3, 5e-3, 2000)
    waves[(R.SLAVE_DEF, 4)] = (t, 0.05 + 0.2 * np.exp(-((t - 0.5e-3) / 0.2e-3) ** 2))
    return waves


class SignalOrderTest(unittest.TestCase):
    def test_signal_order_constant(self):
        self.assertEqual(R.all_names(), WANT)
        self.assertEqual(R.MODELS, (R.SLAVE_DEF, R.MASTER_DEF))
        self.assertEqual([x["name"] for x in SQ.default_rails()], WANT)
        # 12-04 中午改回原本接線：主 C8 = RSTn（主觸發）、輔 C1 = VIN
        self.assertEqual(R.NAMES[R.SLAVE_DEF], ["VIN", "VBUS", "BUSPG", "VSTR"])      # 0.171：C4 = VSTR
        self.assertEqual(R.NAMES[R.MASTER_DEF][7], "RSTn")
        self.assertEqual(R.find("RSTn"), (R.MASTER_DEF, 8))
        self.assertEqual(R.find("VIN"), (R.SLAVE_DEF, 1))
        self.assertEqual(R.TRIG_NAME, "RSTn")
        by = {x["name"]: x["ch"] for x in SQ.default_rails()}
        self.assertEqual(by["VSTR"], 4)
        self.assertEqual(R.find("IBUS"), (None, None))                         # 新接線沒有 IBUS
        self.assertEqual(by["BUSPG"], 3)

    def test_analyze_lists_slave_first_but_numbers_by_time(self):
        rows = SQ.analyze(_waves_up(), SQ.default_rails(), ref="VIN", basis="hi")
        self.assertEqual([x["name"] for x in rows], WANT)
        # t_hi order: VIN, BUSPG, CORE, VBUS, DDRVPP, RSTn, VSTR（VSTR 列在第 3 格，順序照時間排最後）
        by_name = {x["name"]: x for x in rows}
        self.assertEqual(by_name["VIN"]["order"], 1)
        self.assertEqual(by_name["BUSPG"]["order"], 2)
        self.assertEqual(by_name["CORE"]["order"], 3)
        self.assertEqual(by_name["VBUS"]["order"], 4)
        self.assertEqual(by_name["VSTR"]["order"], 7)
        self.assertEqual(by_name["VSTR"]["kind"], "rail")
        self.assertAlmostEqual(by_name["VIN"]["delay"], 0.0)
        self.assertEqual(SQ.sequence_text(rows), "VIN → BUSPG → CORE → VBUS → DDRVPP → RSTn → VSTR")
        table = SQ.table(rows)
        self.assertEqual([r[4] for r in table], WANT)  # rail column

    def test_old_ibus_data_still_sorted(self):
        """12-18 使用者：「舊擷取資料裡有 IBUS，報告要照樣打得開」→ IBUS 照舊排在 VBUS 後面、當電流、不編順序"""
        rows = SQ.analyze(_waves_old(), SQ.default_rails(names=OLD), ref="VIN", basis="hi")
        names = [x["name"] for x in rows]
        self.assertEqual(names[:4], ["VIN", "VBUS", "IBUS", "BUSPG"])
        ib = next(x for x in rows if x["name"] == "IBUS")
        self.assertEqual(ib["kind"], "current")
        self.assertIsNone(ib["order"])
        self.assertGreater(ib["peak"], 0.2)
        self.assertEqual([r[5] for r in SQ.table(rows) if r[4] == "IBUS"], ["電流"])


if __name__ == "__main__":
    unittest.main()
