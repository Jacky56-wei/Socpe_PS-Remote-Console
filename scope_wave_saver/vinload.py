# -*- coding: utf-8 -*-
"""0.171 PLP 設計 hold-up 用的負載功率：N6705 DUT VIN 通道讀回（取代 IBUS）

12-18 使用者：「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」
「_plp_events：負載功率原本用 IBUS 算，拿掉後沒有負載電流，設計 hold-up 要改寫法（例如讀 N6705 電流），不可以留空或算錯」

做法：
· ARB pattern 一開始（N6705 *TRG）就開一條背景執行緒，每 PERIOD_S 秒 MEAS:VOLT? ＋ MEAS:CURR? 一次（DUT VIN 通道 = ARB 通道；
  N6705 Link.call 有鎖，跟其他 N6705 指令輪流），到 pattern 結束（或停止、或擷取完收掉）為止。不改量測檔（用原本的檔）
· 擷取完：VIN 開始掉之前的準位（輔示波器 C1 實測，wavecheck.plp_events 的 pre["vin"]）± 3 % 內的讀回點
  （開機前、ramp、dip 中間的點不在準位內，不算）→ 電流中位數（Boost 充電、開機那幾點被中位數蓋掉）× 示波器 VIN
  （DUT 端電壓，不含線損）= 負載功率 p_w
· 讀不到（沒有 N6705、讀失敗、沒有點在準位內、電流 ≈ 0）→ 不給 p_w、寫原因；報告設計 hold-up 那格寫「—（原因）」，不亂算
只記錄、不判（設計 hold-up 本來就只當參考）。
"""
from __future__ import annotations

import threading
import time

PERIOD_S = 0.2           # 每 0.2 s 量一次（MEAS 一次約數十 ms）
LEVEL_TOL_FRAC = 0.03    # 讀回電壓在 VIN 準位 ± 3 %（＋ LEVEL_TOL_V）內才算「在準位」
LEVEL_TOL_V = 0.05
MAX_ERR = 5              # 連續讀失敗 5 次 → 不量了（原因記在 errors）
KEEP_MAX = 4000          # 點數上限（約 13 分鐘）


class Sampler:
    """背景量 DUT VIN 通道 V／I。call(fn) = 用 N6705 Link 執行 fn(dev)"""

    def __init__(self, call, ch, t_end, stop_evt=None, period=PERIOD_S):
        self.call, self.ch, self.t_end = call, int(ch), float(t_end)
        self.stop_evt = stop_evt
        self.period = float(period)
        self.samples = []            # [(t 相對開始 s, V, A)]
        self.errors = []
        self._quit = threading.Event()
        self._th = None
        self.t0 = time.time()

    def start(self):
        self._th = threading.Thread(target=self._run, name=f"vin-load-ch{self.ch}", daemon=True)
        self._th.start()
        return self

    def _run(self):
        from . import n6705 as N
        n_err = 0
        while not self._quit.is_set() and not (self.stop_evt is not None and self.stop_evt.is_set()):
            if time.time() > self.t_end:
                break
            try:
                v, i = self.call(lambda d: N.meas_vi(d, self.ch))
                if len(self.samples) < KEEP_MAX:
                    self.samples.append((round(time.time() - self.t0, 3), float(v), float(i)))
                n_err = 0
            except Exception as e:  # noqa: BLE001
                n_err += 1
                if n_err >= MAX_ERR:
                    self.errors.append(f"連續 {MAX_ERR} 次讀不到（{type(e).__name__}: {e}），停止量測")
                    break
            self._quit.wait(self.period)

    def stop(self, timeout=2.0):
        self._quit.set()
        if self._th is not None and self._th.is_alive() and self._th is not threading.current_thread():
            self._th.join(timeout)


def load_w(samples, v_level, min_w=0.3):
    """samples [(t, V, A)]、v_level = 示波器量到的 VIN 準位（VIN 開始掉之前）→
    {"p_w", "i_a", "v_n6705", "n", "n_all", "i_min", "i_max"}；算不出來 → {"n", "n_all", "why"}（沒有 p_w）"""
    try:
        lv = float(v_level)
    except (TypeError, ValueError):
        return {"n": 0, "n_all": len(samples or []), "why": "示波器沒量到 VIN 準位"}
    pts = list(samples or [])
    if not pts:
        return {"n": 0, "n_all": 0, "why": "N6705 沒讀到 VIN 電流"}
    tol = max(LEVEL_TOL_V, LEVEL_TOL_FRAC * abs(lv))
    sel = [(v, i) for _t, v, i in pts if abs(v - lv) <= tol]
    if not sel:
        return {"n": 0, "n_all": len(pts),
                "why": f"N6705 讀回 {len(pts)} 點都不在 VIN {lv:.2f} V ±{tol:.2f} V 內（VIN 在準位的時間太短）"}
    cur = sorted(abs(i) for _v, i in sel)
    i_med = cur[len(cur) // 2] if len(cur) % 2 else 0.5 * (cur[len(cur) // 2 - 1] + cur[len(cur) // 2])
    vn = sorted(v for v, _i in sel)[len(sel) // 2]
    out = {"n": len(sel), "n_all": len(pts), "i_a": round(i_med, 5), "v_n6705": round(vn, 4),
           "i_min": round(cur[0], 5), "i_max": round(cur[-1], 5)}
    p = i_med * lv
    if p < min_w:
        out["why"] = f"N6705 讀回負載只有 {p:.3f} W（< {min_w:g} W，DUT 沒在跑或讀到零點）"
        return out
    out["p_w"] = round(p, 4)
    return out


def text(r):
    """load_w 的結果 → log／報告用一句話"""
    if not r:
        return "沒有 N6705 讀回"
    if r.get("p_w") is None:
        return r.get("why") or "N6705 沒讀到負載電流"
    return (f"N6705 VIN 讀回 {r['i_a']:.3f} A（{r['n']}/{r['n_all']} 點在準位，{r['i_min']:.3f}–{r['i_max']:.3f} A）"
            f" × VIN → 負載 {r['p_w']:.2f} W")
