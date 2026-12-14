# -*- coding: utf-8 -*-
"""0.126（2026-12-14 使用者：PJ2 Test ID 4「Rise on 的數值錯誤，是要修正哪個軟體」「rise time 數值錯誤是什麼原因」）
實機 TestID4_Power sequence_PJ2_960GB_A1_20261214_3：上電前 rail 就不是 0 V（主機 S5 從 M.2 槽倒灌）
  · VBUS 約 0.4 V、GPIO 約 0.3 V 高過 10 % 門檻 → 「一開始就高於門檻」→ Rise 空白、次數 0（示波器 P5 VBUS Rise 906 µs）
  · PHYIO 約 0.09 V 貼著 10 % 門檻（0.091 V）→ 雜訊先穿越 → Rise 30.5 ms
  · BUSPG 0.1 → 0.3 V 慢慢爬、上電前一刻掉到 0 → 第一次穿越早 340 ms → Rise 343.9 ms
→ 同示波器 RISE：上電前位準 ≥ 低門檻一半 → 10／90 % 用「上電前位準 → 穩態」落差；都取 90 % 之前最後一次穿越 10 %。
Δt（上電時間 = 標稱高門檻穿越）不變；一般從 0 V 上來的 rail 結果不變。"""
from __future__ import annotations

import unittest

import numpy as np

from scope_wave_saver import rails as RL
from scope_wave_saver import sequencing as SQ

DT = 1e-6                                   # 1 MS/s
T = np.arange(-0.050, 0.050, DT)            # −50 … +50 ms，觸發 = 0
EDGE = 0.006                                # 上電邊緣在 +6 ms


def ramp(base, top, t0=EDGE, rise_10_90=0.0008, pre=None):
    """base → top 的線性上升（10–90 % = rise_10_90 s），pre(t) 可改上電前的位準"""
    full = rise_10_90 / 0.8
    y = np.where(T < t0, base if pre is None else pre(T), np.clip(base + (top - base) * (T - t0) / full, base, top))
    y = np.where(T >= t0 + full, top, y)
    return y.astype(float)


def run(name, y, model="6104B", ch=2, nom=None):
    vn = RL.vnom_for(3.3, 3.3)
    rails = [r for r in SQ.default_rails(vn) if r["name"] in ("VIN", name)]
    vin = ramp(0.0, 3.3, t0=0.001, rise_10_90=0.0008)
    m, c = RL.find(name)
    waves = {("6104B", 1): (T, vin), (m, c): (T, y)}
    rows = SQ.analyze(waves, rails, direction="up")
    return next(x for x in rows if x["name"] == name), vn


class PreBiasRiseTest(unittest.TestCase):
    def test_vbus_prebias_above_10pct(self):
        """VBUS 上電前 0.4 V（> 10 % = 0.33 V）→ 以前 Rise 空白；現在 0.4→3.26 V 的 10–90 % ≈ 0.9 ms"""
        row, vn = run("VBUS", ramp(0.4, 3.26, rise_10_90=0.0009))
        self.assertAlmostEqual(row["rise"] * 1e3, 0.9, delta=0.02)
        self.assertIn("VIN ≥ 90 %", row["note"])                          # 12-14：等 VIN 到 90 % 之後才判斷
        self.assertIn("沒掉到 10 % 以下", row["note"])
        self.assertAlmostEqual(row["v_pre"], 0.4, delta=0.01)
        self.assertGreater(row["thr_lo"], 0.4)                          # 10 % 門檻跟著墊高
        # Δt（上電時間）照舊：標稱 90 %（2.97 V）那一刻
        full = 0.0009 / 0.8
        t_nom = EDGE + (0.9 * 3.3 - 0.4) / (3.26 - 0.4) * full
        self.assertAlmostEqual(row["t_on"], t_nom, delta=5e-6)

    def test_gpio_prebias(self):
        row, _ = run("GPIO", ramp(0.3, 1.79, rise_10_90=0.0001), model="8208HD", ch=3)
        self.assertAlmostEqual(row["rise"] * 1e3, 0.1, delta=0.01)
        self.assertIn("VIN ≥ 90 %", row["note"])

    def test_phyio_noise_near_threshold(self):
        """PHYIO 上電前 0.085 V、偶爾有雜訊碰到 0.12 V（> 0.091 V）→ 以前 Rise ≈ 30 ms；現在取最後一次穿越 ≈ 0.07 ms"""
        y = ramp(0.085, 0.92, rise_10_90=0.00007)
        for k in (-0.024, -0.010):                                       # 上電前 24 ms、10 ms 兩根雜訊（各 20 µs）
            y[(T >= k) & (T < k + 20e-6)] = 0.12
        row, _ = run("PHYIO", y)
        self.assertAlmostEqual(row["rise"] * 1e3, 0.07, delta=0.01)
        self.assertGreater(row["t_lo"], EDGE - 1e-4)                    # 起點在真正上升那一段

    def test_buspg_creep_and_notch(self):
        """BUSPG 0.1 → 0.3 V 慢慢爬，上電前 2 ms 掉到 0，再上到 1.8 V → 以前 Rise 343.9 ms；現在 ≈ 1 ms"""
        def pre(t):
            v = 0.1 + 0.2 * (t - T[0]) / (EDGE - T[0])
            return np.where(t >= EDGE - 0.002, 0.0, v)
        row, _ = run("BUSPG", ramp(0.1, 1.8, rise_10_90=0.001, pre=pre))
        self.assertLess(row["rise"] * 1e3, 1.5)
        self.assertGreater(row["t_lo"], EDGE - 1e-3)
        self.assertIsNotNone(row["t_on"])                               # 邏輯門檻上電時間照舊

    def test_clean_rail_unchanged(self):
        """一般從 0 V 上來的 rail：跟以前一樣（標稱 10／90 %、第一次＝最後一次穿越）"""
        y = ramp(0.0, 0.78, rise_10_90=0.00007)
        row, vn = run("CORE", y)
        t_lo, _ = SQ.first_cross(T, y, 0.1 * vn["CORE"], True)
        t_hi, _ = SQ.first_cross(T, y, 0.9 * vn["CORE"], True)
        self.assertAlmostEqual(row["t_lo"], t_lo, places=9)
        self.assertAlmostEqual(row["t_hi"], t_hi, places=9)
        self.assertAlmostEqual(row["rise"], t_hi - t_lo, places=9)
        self.assertNotIn("v_pre", row)
        self.assertEqual(row["note"], "")

    def test_down_unchanged(self):
        """下電不動"""
        y = ramp(0.0, 3.26, rise_10_90=0.0009)[::-1].copy()
        vn = RL.vnom_for(3.3, 3.3)
        rails = [r for r in SQ.default_rails(vn) if r["name"] == "VBUS"]
        rows = SQ.analyze({("6104B", 2): (T, y)}, rails, direction="down")
        row = rows[0]
        self.assertAlmostEqual(row["thr_lo"], 0.33, places=6)
        self.assertNotIn("v_pre", row)

    # ---- 12-14 使用者：「VBUS、GPIO 在 VIN（rail）的 Voltage ≥ 90 % 的條件達成之後，才開始判斷 Rise time」 ----
    def test_vbus_dips_after_vin90_uses_nominal(self):
        """VIN 到 90 % 之後 VBUS 先被放電到 0、再上電 → 用標稱 10／90 %（0.33／2.97 V），從 0 V 那段上升算"""
        def pre(t):
            return np.where(t >= EDGE - 0.001, 0.0, 0.4)                 # 上電前 0.4 V，上升前 1 ms 掉到 0
        full = 0.0009 / 0.8
        row, vn = run("VBUS", ramp(0.0, 3.26, rise_10_90=0.0009, pre=pre))
        exp = (0.9 * 3.3 - 0.1 * 3.3) / 3.26 * full
        self.assertAlmostEqual(row["rise"], exp, delta=3e-6)
        self.assertAlmostEqual(row["thr_lo"], 0.33, places=6)
        self.assertNotIn("v_pre", row)
        self.assertIn("VIN ≥ 90 %", row["note"])
        self.assertNotIn("沒掉到", row["note"])

    def test_glitch_before_vin90_ignored(self):
        """VIN 到 90 % 之前 VBUS 有一根到 3 V 的突波 → 不算；Rise 量 +6 ms 真正那段"""
        def pre(t):
            return np.where((t >= -0.020) & (t < -0.0199), 3.0, 0.0)
        row, _ = run("VBUS", ramp(0.0, 3.26, rise_10_90=0.0009, pre=pre))
        self.assertGreater(row["t_lo"], EDGE - 1e-4)
        self.assertLess(row["rise"] * 1e3, 1.0)
        self.assertGreater(row["t_gate"], 0.001)

    def test_gpio_gated_dip(self):
        def pre(t):
            return np.where(t >= EDGE - 0.0005, 0.02, 0.3)
        row, _ = run("GPIO", ramp(0.02, 1.79, rise_10_90=0.0001, pre=pre), model="8208HD", ch=3)
        self.assertLess(row["rise"] * 1e3, 0.12)
        self.assertGreater(row["t_lo"], EDGE - 1e-4)

    def test_other_rails_not_gated(self):
        row, _ = run("CORE", ramp(0.0, 0.78, rise_10_90=0.00007), model="8208HD", ch=1)
        self.assertNotIn("t_gate", row)
        self.assertNotIn("VIN ≥ 90 %", row["note"])

    def test_no_vin_wave_no_gate(self):
        """沒有 VIN 波形 → 不卡 VIN 90 %，照 0.126 一般判斷"""
        vn = RL.vnom_for(3.3, 3.3)
        rails = [r for r in SQ.default_rails(vn) if r["name"] in ("VIN", "VBUS")]
        rows = SQ.analyze({("6104B", 2): (T, ramp(0.4, 3.26, rise_10_90=0.0009))}, rails, direction="up")
        row = next(x for x in rows if x["name"] == "VBUS")
        self.assertNotIn("t_gate", row)
        self.assertAlmostEqual(row["rise"] * 1e3, 0.9, delta=0.02)
        self.assertIn("上電前已有", row["note"])

    def test_last_rise_basic(self):
        y = np.repeat(np.array([0, 0.2, 0, 0.5, 1, 2, 3, 3, 3, 3], float), 20)   # 每點 20 個取樣（不被 5 點平滑抹掉）
        t = np.arange(len(y), dtype=float)
        lo, hi = SQ.last_rise(t, y, 0.15, 2.7)                           # 第一次碰 0.15 在 20 附近，掉回去，真正上升在 60 之後
        self.assertGreater(lo, 55)
        self.assertLess(lo, hi)
        self.assertEqual(SQ.last_rise(t, np.zeros(10), 0.1, 0.9), (None, None))


if __name__ == "__main__":
    unittest.main()
