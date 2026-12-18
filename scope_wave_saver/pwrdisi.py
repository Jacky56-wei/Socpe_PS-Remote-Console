# -*- coding: utf-8 -*-
"""0.135 Test ID 13：PWRDIS 通道電流（N6705 讀回）

12-15 使用者問「PWRDIS IOL IOH 是多少」：規格沒有 IOL／IOH（PWRDIS 是 SSD 的輸入腳，host 推），
EDSFF SFF-TA-1009 只給輸入漏電 ±100 µA、裝置端下拉 ≥ 9 kΩ；PJ2 線路圖只寫「weak pull-down」、看不到電阻值
→ 使用者「要」：PWRDIS pattern 跑的時候，直接量 N6705 PWRDIS 通道送出去的電流，H／L 各吃多少。

做法：
· pattern 一開始（N6705 *TRG）就開一條背景執行緒，每 PERIOD_S 秒 MEAS:VOLT? ＋ MEAS:CURR? 一次（N6705 Link.call 有鎖，
  跟其他 N6705 指令輪流），到 pattern 結束（或停止）為止
· 模組是 N6761A／N6762A → 先把電流量測檔設到 n6705.PW_RANGE_A（儀器挑涵蓋這個值的最小檔），量完改回原本的檔
· 依讀回電壓分 H／L（離 H／L 設定值 ≤ 10 % 擺幅＋50 mV；中間的點 = 剛好在換準位，不算），各算平均／最大／最小
· 只記錄、不判 PASS／FAIL（沒有規格值可比）
"""
from __future__ import annotations

import threading
import time

PERIOD_S = 0.2           # 每 0.2 s 量一次（MEAS 一次約數十 ms；pattern 每段至少數秒 → 每段幾十點）
LEVEL_TOL_FRAC = 0.10    # 讀回電壓離 H／L 設定值 ≤ 10 % 擺幅（＋LEVEL_TOL_V）才算那個準位
LEVEL_TOL_V = 0.05
MAX_ERR = 5              # 連續讀失敗 5 次 → 不量了（log 寫原因）
KEEP_MAX = 4000          # 存進 summary 的點數上限（約 13 分鐘；更長的 pattern 只留前面）


class Sampler:
    """背景量 PWRDIS 通道 V／I。call(fn) = 用 N6705 Link 執行 fn(dev)"""

    def __init__(self, call, ch, t_end, stop_evt=None, period=PERIOD_S, model="", log=None):
        self.call, self.ch, self.t_end = call, int(ch), float(t_end)
        self.stop_evt = stop_evt
        self.period = float(period)
        self.model = str(model or "")
        self.log = log or (lambda *_: None)
        self.samples = []            # [(t 相對開始 s, V, A)]
        self.errors = []
        self.rng0 = self.rng = None  # 原本／量測時的電流量測檔（A）
        self.rng_note = ""
        self._quit = threading.Event()
        self._th = None
        self.t0 = time.time()

    def start(self):
        self._th = threading.Thread(target=self._run, name=f"pwrdis-i-ch{self.ch}", daemon=True)
        self._th.start()
        return self

    def _range_low(self):
        from . import n6705 as N
        if self.model.upper() not in N.LOWRANGE_MODS:
            self.rng_note = f"{self.model or '模組不明'} 用目前的量測檔（只有 {'／'.join(N.LOWRANGE_MODS)} 會改小檔）"
            self.rng = self.call(lambda d: N.curr_range(d, self.ch))
            return
        self.rng0 = self.call(lambda d: N.curr_range(d, self.ch))
        try:
            self.rng = self.call(lambda d: N.set_curr_range(d, self.ch, N.PW_RANGE_A))
            self.rng_note = f"{self.model} 電流量測檔設 {N.PW_RANGE_A:g} A → 讀回 {_fa(self.rng)}"
        except Exception as e:  # noqa: BLE001
            self.rng_note = f"{self.model} 電流量測檔設 {N.PW_RANGE_A:g} A 失敗（{e}）→ 用原本的檔"
            self.rng = self.rng0

    def _range_back(self):
        from . import n6705 as N
        if self.rng0 is None or self.rng is None or abs(self.rng - self.rng0) < 1e-12:
            return
        try:
            self.call(lambda d: N.set_curr_range(d, self.ch, self.rng0))
        except Exception as e:  # noqa: BLE001
            self.errors.append(f"電流量測檔改回 {_fa(self.rng0)} 失敗：{e}")

    def _run(self):
        from . import n6705 as N
        try:
            try:
                self._range_low()
            except Exception as e:  # noqa: BLE001
                self.rng_note = f"讀／設電流量測檔失敗（{e}）"
            n_err = 0
            while not self._quit.is_set() and not (self.stop_evt is not None and self.stop_evt.is_set()):
                if time.time() > self.t_end:
                    break
                t = time.time()
                try:
                    v, i = self.call(lambda d: N.meas_vi(d, self.ch))
                    self.samples.append((round(t - self.t0, 3), v, i))
                    n_err = 0
                except Exception as e:  # noqa: BLE001
                    n_err += 1
                    if n_err >= MAX_ERR:
                        self.errors.append(f"連續 {n_err} 次讀不到（{type(e).__name__}: {e}）→ 停止量測")
                        break
                rest = self.period - (time.time() - t)
                if rest > 0 and self._quit.wait(rest):
                    break
        finally:
            self._range_back()

    def stop(self, wait=5.0):
        self._quit.set()
        if self._th is not None:
            self._th.join(wait)
        return self.samples


def stats(samples, hv, lv=0.0):
    """samples [(t, V, A)] → {"H": {...}, "L": {...}, "n": 總點數, "mid": 中間（換準位）點數}；
    每個準位 {"v": 平均 V, "mean": 平均 A, "max": 最大 A, "min": 最小 A, "n": 點數}"""
    hv, lv = float(hv), float(lv or 0.0)
    tol = LEVEL_TOL_FRAC * abs(hv - lv) + LEVEL_TOL_V
    out = {"n": len(samples), "mid": 0, "hv": hv, "lv": lv}
    groups = {"H": [], "L": []}
    for _t, v, i in samples:
        if abs(v - hv) <= tol:
            groups["H"].append((v, i))
        elif abs(v - lv) <= tol:
            groups["L"].append((v, i))
        else:
            out["mid"] += 1
    for k, g in groups.items():
        if not g:
            continue
        ii = [i for _v, i in g]
        out[k] = {"v": round(sum(v for v, _i in g) / len(g), 4), "mean": sum(ii) / len(ii), "max": max(ii),
                  "min": min(ii), "n": len(g)}
    return out


def _fa(a):
    """電流 → 文字（≥ 1 mA 用 mA，否則 µA；3 位有效數字）"""
    if a is None:
        return "—"
    a = float(a)
    return f"{a * 1e3:.3g} mA" if abs(a) >= 1e-3 else f"{a * 1e6:.3g} µA"


fmt_a = _fa


def text(st):
    """log／報告用一行：H 3.30 V 平均 0.33 mA（最大 0.33 mA，25 點）；L 0 V 平均 0.1 µA（…）"""
    parts = []
    for k in ("H", "L"):
        x = st.get(k)
        if not x:
            parts.append(f"{k} 沒量到")
            continue
        parts.append(f"{k} {x['v']:.3g} V 平均 {_fa(x['mean'])}（最大 {_fa(x['max'])}、最小 {_fa(x['min'])}，{x['n']} 點）")
    return "；".join(parts)


def result(smp, hv, lv):
    """Sampler 結束 → summary 存的 dict（點數太多只留前 KEEP_MAX 點）"""
    st = stats(smp.samples, hv, lv)
    st.update({"ch": smp.ch, "model": smp.model, "range_a": smp.rng, "range_note": smp.rng_note,
               "period_s": smp.period, "errors": list(smp.errors),
               "samples": [[t, round(v, 4), i] for t, v, i in smp.samples[:KEEP_MAX]]})
    return st
