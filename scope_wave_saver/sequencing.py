# -*- coding: utf-8 -*-
"""上 / 下電時序 ＋ slew rate（PC 端計算，用存下來的波形資料）

兩台的波形時間軸都是「觸發相對」（t = 0 = 觸發點；WAVEDESC HORIZ_OFFSET + i·HORIZ_INTERVAL）。
輔 6104B 由主 8208HD 的 AUX OUT（Trigger Out）觸發 → 兩台 t = 0 是同一個事件（BNC + Trigger Out 延遲約數十 ns，
可用 slave_skew_s 修正），所以可以直接放在同一條時間軸比較。

方向：direction = "up"（上電）/ "down"（下電）/ "auto"（各 rail 比較波形頭尾 5 % 的平均，多數決）。
每條電源（rail）：
  · 低門檻 lo%（預設 10 %）、高門檻 hi%（預設 90 %）× 標稱電壓 → 第一次穿越時間 t_lo、t_hi
      上電 = 往上穿越；下電 = 往下穿越（先過 90 % 再過 10 %）
  · 上升 / 下降時間 = |t_hi − t_lo|；slew rate = (V_hi − V_lo) / (t_hi − t_lo)，V/ms（下電為負值）
  · 0.176 上電 Rise：t_lo 取 90 % 之前「最後一次」往上穿越 10 %（上電前的雜訊、慢慢墊高的位準不算）；
    上電前位準 ≥ 10 % 門檻一半（主機 S5 倒灌：VBUS 0.4 V、GPIO 0.3 V…）→ 10／90 % 改用「上電前位準 → 穩態」的落差（同示波器 RISE）；
    上電時間（Δt）照舊用標稱高門檻穿越
  · 0.176 VBUS、GPIO（GATE_AFTER_REF）：等參考 rail（VIN）到 90 % 之後才判斷 Rise（gated_rise）
  · 邏輯訊號（RSTn、BUSPG）：上 / 下電時間用單一高準位門檻 V（預設 0.7 × 標稱）；slew 一樣用 10 / 90 %
  · 電流（0.171 以前的舊資料 IBUS）：上電 → 峰值、峰值時間、slew = 10 → 90 % 峰值（A/ms）；下電 → 起始電流 90 → 10 %（A/ms）。不排序
  · VSTR（0.171 起輔 C4，PLP 儲能）：當一般電源 rail（標稱 U.2 31.55／M.2 31.2 V）；Boost 充電要數百 ms，畫面短時常常沒到 90 %
  · 「上 / 下電時間」= 高門檻穿越（basis="hi"，預設；上電 = power good，下電 = 掉出 power good）或低門檻（basis="lo"）
  · 「順序」編號 = 依上 / 下電時間（最早 = 1）；延遲 = 該時間 − 參考 rail（預設 VIN）的時間
  · 表格列、時序圖（上到下）、時序 CSV：輔機訊號在前（VIN, VBUS, VSTR, BUSPG），再主機（CORE … RSTn）
  · 可選：每條 rail 的延遲下限 / 上限（ms），上電一組（min_ms / max_ms）、下電一組（dn_min_ms / dn_max_ms）→ PASS / FAIL
"""
from __future__ import annotations

import csv
import math

import numpy as np

from .rails import LOGIC, MASTER_DEF, NAMES, SLAVE_DEF, UNIT_A, VNOM, kind, sort_rails

ROLE = {MASTER_DEF: "主", SLAVE_DEF: "輔"}


RSTN_VIH_K, RSTN_VIL_K = 0.65, 0.35      # 0.140：RSTn 沒給 logic_th 時（同 designref.RSTN_*_K，1.8 V LVCMOS JESD8-7 工具預設）


def default_rails(vnom=None, names=None, logic_th=None):
    """→ [{model, ch, name, kind, on, nom, lo_pct, hi_pct, logic_v, logic_v_dn, min_ms, max_ms}]（輔在前：VIN 是預設參考）
    vnom = 各 rail 標稱（12-08：rails.vnom_for 依 DUT 給；None = VNOM）；names = 這輪通道名稱 {model: [C1…]}
    （0.117：Test ID 13 輔 C4 = PWRDIS，邏輯訊號；None = NAMES）。
    0.140（12-16「測試RSTn 時,VIH/VIL 也要報告說明」）：logic_th = {名稱: (VIH, VIL)} → 上電過 VIH（logic_v）、
    下電低於 VIL（logic_v_dn）算轉態；RSTn 沒給 → 0.65／0.35 × 標稱；其他邏輯訊號照舊 0.7 × 標稱（上下電同一個門檻）"""
    vnom = vnom or VNOM
    names = names or NAMES
    logic_th = logic_th or {}
    out = []
    for m in (SLAVE_DEF, MASTER_DEF):
        for i, nm in enumerate(names.get(m) or NAMES[m]):
            nom = vnom.get(nm, 0.0)
            lv = lv_dn = None
            if nm in LOGIC:
                th = logic_th.get(nm) or ((RSTN_VIH_K * nom, RSTN_VIL_K * nom) if nm == "RSTn" else None)
                lv, lv_dn = (round(float(th[0]), 3), round(float(th[1]), 3)) if th else (round(0.7 * nom, 3), None)
            out.append({"model": m, "ch": i + 1, "name": nm, "kind": kind(nm), "on": True, "nom": nom,
                        "lo_pct": 10.0, "hi_pct": 90.0, "logic_v": lv, "logic_v_dn": lv_dn,
                        "min_ms": None, "max_ms": None, "dn_min_ms": None, "dn_max_ms": None})
    return sort_rails(out)


def _smooth(y, n=5):
    if len(y) < n * 2:
        return y
    # 12-02：頭尾用端點值補齊再平滑（原本 mode="same" 補 0 → 一開始就在高電位的 rail 頭幾點被拉低，
    #   誤判成在第一個取樣點「穿越」高門檻 → Δt ≈ 0、Rise 空白）
    yp = np.pad(np.asarray(y, float), (n // 2, n - 1 - n // 2), mode="edge")
    return movavg_valid(yp, n)


def movavg_valid(yp, n):
    """移動平均（= np.convolve(yp, ones(n)/n, "valid")），用累加和 O(N)。
    12-04 實機：steady_mean 視窗 = 1 % 長度（1–2 M 點 → 1–2 萬點），convolve 是 O(N×n)，
    一個 case 算 rail 平均卡好幾分鐘（擷取停在「讀波形／存檔」）。"""
    yp = np.asarray(yp, float)
    n = int(n)
    if n <= 1:
        return yp.copy()
    c = np.cumsum(np.concatenate([[0.0], yp]))
    return (c[n:] - c[:-n]) / n


def first_cross(t, y, thr, rising=True):
    """第一次穿越 thr 的時間（線性內插；rising = 由下往上，否則由上往下）
    一開始就在終點那側 → (None, "一開始就高 / 低於門檻")；沒穿越 → (None, "實測最高／最低 … V（門檻 … V）")"""
    t = np.asarray(t, float)
    ys = _smooth(np.asarray(y, float))
    if len(ys) < 2:
        return None, "波形太短"
    side = ys >= thr if rising else ys <= thr
    if side[: max(3, len(ys) // 200)].all():
        return None, "一開始就" + ("高" if rising else "低") + "於門檻"
    idx = np.where(~side[:-1] & side[1:])[0]
    if not len(idx):                     # 12-09 使用者：「HTML 未到都改為實測數值」→ 寫實測最高／最低與門檻
        return None, (f"實測最高 {float(np.max(ys)):.4g} V（門檻 {thr:.4g} V）" if rising
                      else f"實測最低 {float(np.min(ys)):.4g} V（門檻 {thr:.4g} V）")
    i = int(idx[0])
    y0, y1 = ys[i], ys[i + 1]
    return (float(t[i] + (thr - y0) * (t[i + 1] - t[i]) / (y1 - y0)) if y1 != y0 else float(t[i])), ""


def first_rise(t, y, thr):
    return first_cross(t, y, thr, True)


PRE_FRAC = 0.5      # 上電前位準 ≥ 低門檻 × 0.5 → 算「上電前就墊高」，10／90 % 改用「上電前位準 → 穩態」的落差
PRE_MIN_SWING = 0.3  # 落差至少標稱的 30 %（且 ≥ 0.05 V）才算一段上電


def last_rise(t, y, lo, hi):
    """0.176 上電 Rise 的 10／90 % 穿越 → (t_lo, t_hi)；抓不到 → (None, None)。
    t_hi = 第一次往上到 hi；t_lo = 那之前「最後一次」往上穿越 lo（同示波器 RISE：量最後那一段上升）。
    原本取「第一次」穿越 lo：上電前的雜訊或慢慢墊高的位準先碰到 lo → t_lo 早好幾十～幾百 ms（12-14 實機 PHYIO 30.5 ms、BUSPG 343.9 ms）"""
    t = np.asarray(t, float)
    ys = _smooth(np.asarray(y, float))
    if len(ys) < 2:
        return None, None
    up_hi = np.where((ys[:-1] < hi) & (ys[1:] >= hi))[0]
    if not len(up_hi):
        return None, None
    i = int(up_hi[0])                                  # ys[i] < hi <= ys[i + 1]
    below = np.where(ys[: i + 1] < lo)[0]
    if not len(below):
        return None, None
    j = int(below[-1])                                 # ys[j] < lo，j+1 … i+1 都 ≥ lo

    def at(k, thr):
        y0, y1 = ys[k], ys[k + 1]
        return float(t[k] + (thr - y0) * (t[k + 1] - t[k]) / (y1 - y0)) if y1 != y0 else float(t[k])
    return at(j, lo), at(i, hi)


def _ends(y):
    n = max(3, len(y) // 20)
    return float(np.mean(y[:n])), float(np.mean(y[-n:]))


STEADY_TOL_PCT = 3.0        # 穩定：與 ON 端位準相差 ≤ 3 %（且至少 ±20 mV／電流 ±5 mA）
STEADY_MIN_PCT = 5.0        # 穩定段至少佔整段波形 5 %


def steady_mean(t, y, up, thr=None, tol_abs=0.02):
    """穩態平均（2026-12-02 使用者：「要穩定值才抓」）：從 ON 那一端（上電 = 波形尾、下電 = 波形頭）往裡走，
    移動平均後的值一直在 ON 端位準 ±max(3 %, tol_abs) 內的那一段才算穩定；穩定段 < 整段 5 %（還在爬升／振盪、
    或擷取視窗太短）、穩定段頭尾位準差 > 1 %（還在慢慢變化）、或位準沒過高門檻 thr（rail 沒上電到位）→ None（不抓）。
    → (平均, 穩定段秒數) 或 (None, 原因)"""
    y = np.asarray(y, float)
    t = np.asarray(t, float)
    n = len(y)
    if n < 20:
        return None, "波形太短"
    m = max(5, n // 100)
    ys = _smooth(y, m)                                 # 用約 1 % 長度的移動平均看「位準」，雜訊單點不算不穩
    seg = ys[::-1] if up else ys
    n0 = max(5, n // 50)
    ref = float(np.median(seg[:n0]))
    if thr is not None and ref < float(thr):
        return None, "ON 端沒到高門檻（未上電到位）"
    tol = max(abs(ref) * STEADY_TOL_PCT / 100.0, tol_abs)
    h = m // 2 + 1                                     # 最端點半個視窗是補邊算出來的，不拿來判斷
    out = np.abs(seg[h:] - ref) > tol
    k = h + int(np.argmax(out)) if out.any() else n
    if k < max(n0, int(n * STEADY_MIN_PCT / 100.0)):
        return None, "未穩定（ON 端穩定段不到 5 %）"
    q = max(1, k // 5)                                  # 穩定段頭尾 20 % 的位準差 > 1 %（還在慢慢爬／掉）→ 不算穩定
    if abs(float(np.mean(seg[:q])) - float(np.mean(seg[k - q:k]))) > max(abs(ref) * 0.01, tol_abs):
        return None, "未穩定（還在慢慢變化）"
    idx = slice(n - k, n) if up else slice(0, k)
    dur = abs(float(t[idx][-1] - t[idx][0]))
    return float(np.mean(y[idx])), dur


def detect_direction(waves, rails=None):
    """各電壓 rail 頭尾平均比較 → "up" / "down"（多數決；沒得比 → "up"）。頭尾一樣但中間掉下去 / 升上來 → 看第一個事件"""
    up = down = 0
    for r in rails or default_rails():
        if r["kind"] == "current" or not r.get("on", True):
            continue
        w = waves.get((r["model"], int(r["ch"])))
        nom = float(r.get("nom") or 0.0)
        if w is None or nom <= 0:
            continue
        y = _smooth(np.asarray(w[1], float))
        a, b = _ends(y)
        if b - a > 0.3 * nom:
            up += 1
        elif a - b > 0.3 * nom:
            down += 1
        elif a > 0.7 * nom and float(np.min(y)) < 0.3 * nom:     # 高 → 掉 → 回來（ARB ON-OFF-ON / Brownout）：先下電
            down += 1
        elif a < 0.3 * nom and float(np.max(y)) > 0.7 * nom:     # 低 → 上 → 掉（Ramp 整段都在畫面內）：先上電
            up += 1
    return "down" if down > up else "up"


def _slew(v_lo, v_hi, t_lo, t_hi):
    if t_lo is None or t_hi is None or t_hi == t_lo:
        return None
    return (v_hi - v_lo) / ((t_hi - t_lo) * 1e3)          # V/ms（下電：t_lo > t_hi → 負值）


GATE_AFTER_REF = ("VBUS", "GPIO")   # 0.176：這兩個 rail 的上電 Rise 等參考 rail（VIN）到 90 % 之後才判斷


def gated_rise(t, y, t_gate, lo_n, hi_n, top=None, lo_p=0.1, hi_p=0.9, nom=0.0):
    """0.176（12-14 使用者：「修改 VBUS、GPIO 的 Rise time 判斷條件，VBUS、GPIO 在 VIN（rail）的 Voltage ≥ 90 % 的條件
    達成之後，才開始判斷 Rise time」）只看 t ≥ t_gate（VIN 到 90 % 那一刻）之後的波形：
      ① 標稱 10／90 %：90 % 之前最後一次往上穿越 10 % → (t_lo, t_hi, lo_n, hi_n, None)
      ② VIN 90 % 之後一直沒掉到標稱 10 % 以下（上電前墊高、沒被放電到 0）→ 用「VIN 90 % 之後、上升前的最低點 → 穩態」
         的落差算 10／90 % → (t_lo, t_hi, lo, hi, 最低點)
    抓不到 → None"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    m = t >= t_gate
    if int(m.sum()) < 20:
        return None
    tg, yg = t[m], y[m]
    a, b = last_rise(tg, yg, lo_n, hi_n)
    if a is not None and b is not None:
        return a, b, lo_n, hi_n, None
    ys = _smooth(yg)
    top = float(top) if top is not None else _ends(ys)[1]
    k = np.where(ys >= 0.5 * (float(ys[0]) + top))[0]           # 上升前那段 = 到「起點和穩態中間」之前
    if not len(k) or int(k[0]) < 2:
        return None
    base = float(np.min(ys[: int(k[0])]))
    if top - base < max(0.05, PRE_MIN_SWING * float(nom or 0.0)):
        return None
    lo, hi = base + (top - base) * lo_p, base + (top - base) * hi_p
    a, b = last_rise(tg, yg, lo, hi)
    if a is None or b is None:
        return None
    return a, b, lo, hi, base


def analyze(waves, rails=None, ref="VIN", basis="hi", slave_skew_s=0.0, direction="auto"):
    """waves: {(model, ch): (t, y)} → rows。

    「順序」編號依上 / 下電時間；回傳列序是 VIN, VBUS, VSTR, BUSPG，再 CORE … RSTn；沒穿越的仍留在原列位。
    每列帶 direction。
    """
    rails = rails or default_rails()
    d = detect_direction(waves, rails) if direction in (None, "", "auto") else direction
    up = d == "up"
    t_gate = None                                             # 0.176：參考 rail（VIN）上電到 90 % 的時間
    if up:
        rv = next((r for r in rails if r.get("name") == ref and r.get("on", True)), None)
        wv = waves.get((rv["model"], int(rv["ch"]))) if rv else None
        if wv is not None and float(rv.get("nom") or 0.0) > 0:
            tv = np.asarray(wv[0], float) + (slave_skew_s if rv["model"] == SLAVE_DEF else 0.0)
            t_gate, _ = first_cross(tv, np.asarray(wv[1], float),
                                    float(rv["nom"]) * float(rv.get("hi_pct", 90)) / 100.0, True)
    rows = []
    for r in rails:
        if not r.get("on", True):
            continue
        if not up:                                            # 下電用下電那組限制
            r = dict(r, min_ms=r.get("dn_min_ms"), max_ms=r.get("dn_max_ms"))
        w = waves.get((r["model"], int(r["ch"])))
        row = dict(r, role=ROLE.get(r["model"], ""), direction=d, t_lo=None, t_hi=None, rise=None, t_on=None,
                   delay=None, order=None, peak=None, t_peak=None, thr_lo=None, thr_hi=None, slew=None, note="",
                   verdict="", v_on=None)
        if w is None:
            row["note"] = "沒有波形"
            rows.append(row)
            continue
        t = np.asarray(w[0], float) + (slave_skew_s if r["model"] == SLAVE_DEF else 0.0)
        y = np.asarray(w[1], float)
        # 穩態電壓（電流 rail = A）：ON 那一端「穩定段」的平均（2026-12-02 使用者：「結果有每個 rail voltage mean 值嗎」
        # 「要穩定值才抓」）；沒穩定 → 空白，原因放 v_note
        cur = r["kind"] == "current" or r["name"] in UNIT_A
        nom_ = float(r.get("nom") or 0.0)
        thr_ = None if cur or nom_ <= 0 else nom_ * float(r.get("hi_pct", 90)) / 100.0
        v_, info_ = steady_mean(t, y, up, thr_, tol_abs=0.005 if cur else 0.02)
        row["v_on"] = v_
        if v_ is None:
            row["v_note"] = info_
        else:
            row["v_steady_s"] = info_
        if r["kind"] == "current" or r["name"] in UNIT_A:
            if up:
                k = int(np.argmax(y))
                row.update(peak=float(y[k]), t_peak=float(t[k]), note="電流：峰值")
                ref_i = float(y[k])
            else:
                ref_i = _ends(y)[0]
                row["note"] = f"電流：起始 {ref_i:.3g} A"
            if ref_i > 0:
                lo_i, hi_i = ref_i * float(r["lo_pct"]) / 100.0, ref_i * float(r["hi_pct"]) / 100.0
                row["thr_lo"], row["thr_hi"] = lo_i, hi_i
                row["t_lo"], _n1 = first_cross(t, y, lo_i, up)
                row["t_hi"], _n2 = first_cross(t, y, hi_i, up)
                row["slew"] = _slew(lo_i, hi_i, row["t_lo"], row["t_hi"])       # A/ms
                if row["t_lo"] is not None and row["t_hi"] is not None:
                    row["rise"] = abs(row["t_hi"] - row["t_lo"])
            rows.append(row)
            continue
        nom = float(r.get("nom") or 0.0)
        if nom <= 0:
            row["note"] = "沒有標稱電壓"
            rows.append(row)
            continue
        row["thr_lo"], row["thr_hi"] = nom * float(r["lo_pct"]) / 100.0, nom * float(r["hi_pct"]) / 100.0
        row["t_lo"], n1 = first_cross(t, y, row["thr_lo"], up)
        row["t_hi"], n2 = first_cross(t, y, row["thr_hi"], up)
        t_hi_nom = row["t_hi"]                                  # 上電時間（Δt）照舊用標稱高門檻的穿越
        if row["t_lo"] is not None and row["t_hi"] is not None:
            row["rise"] = abs(row["t_hi"] - row["t_lo"])
            row["slew"] = _slew(row["thr_lo"], row["thr_hi"], row["t_lo"], row["t_hi"])
        pre_note = ""
        if up:
            # 0.176（12-14 使用者：Test ID 4「Rise on 的數值錯誤」）：上電前 rail 就不是 0 V（主機 S5 從 M.2 槽倒灌：
            # VBUS 約 0.4 V、GPIO 約 0.3 V 高過 10 % 門檻 → 「一開始就高於門檻」Rise 空白；PHYIO 約 0.09 V 貼著門檻、
            # BUSPG 0.1→0.3 V 慢慢爬 → 第一次穿越早幾十～幾百 ms）→ 改同示波器 RISE：
            # 上電前位準 ≥ 低門檻一半 → 10／90 % 用「上電前位準 → 穩態」的落差；都取 90 % 之前最後一次穿越 10 %
            ys_ = _smooth(y)
            v0, v1 = _ends(ys_)
            top = v_ if v_ is not None else v1
            lo_p, hi_p = float(r["lo_pct"]) / 100.0, float(r["hi_pct"]) / 100.0
            if r["name"] in GATE_AFTER_REF and t_gate is not None:
                # 12-14 使用者：VBUS、GPIO 等 VIN ≥ 90 % 之後才判斷 Rise（之前的位準、突波都不算）
                row["t_gate"] = t_gate
                g = gated_rise(t, y, t_gate, row["thr_lo"], row["thr_hi"], top, lo_p, hi_p, nom)
                gate_txt = f"{ref} ≥ 90 %（{t_gate * 1e3:.3f} ms）之後才判斷 Rise"
                if g:
                    e_lo, e_hi, lo_e, hi_e, base = g
                    row.update(thr_lo=lo_e, thr_hi=hi_e, t_lo=e_lo, t_hi=e_hi, rise=abs(e_hi - e_lo),
                               slew=_slew(lo_e, hi_e, e_lo, e_hi))
                    pre_note = gate_txt
                    if base is not None:
                        row["v_pre"] = base
                        pre_note += f"；之後最低 {base:.3g} V（沒掉到 10 % 以下）→ 用 {base:.3g}→{top:.3g} V 的 10–90 %"
                else:
                    row.update(t_lo=None, rise=None, slew=None)
                    pre_note = gate_txt + "：之後抓不到 10 → 90 % 的上升"
            else:
                pre = v0 >= PRE_FRAC * row["thr_lo"] and top - v0 >= max(0.05, PRE_MIN_SWING * nom)
                lo_e, hi_e = ((v0 + (top - v0) * lo_p, v0 + (top - v0) * hi_p) if pre else (row["thr_lo"], row["thr_hi"]))
                e_lo, e_hi = last_rise(t, y, lo_e, hi_e)
                if e_lo is not None and e_hi is not None:
                    row.update(thr_lo=lo_e, thr_hi=hi_e, t_lo=e_lo, t_hi=e_hi, rise=abs(e_hi - e_lo),
                               slew=_slew(lo_e, hi_e, e_lo, e_hi))
                    if pre:
                        row["v_pre"] = v0
                        pre_note = f"上電前已有 {v0:.3g} V → Rise 用 {v0:.3g}→{top:.3g} V 的 10–90 %"
        if r["kind"] == "logic":
            thr = float((None if up else r.get("logic_v_dn")) or r.get("logic_v") or 0.7 * nom)   # 0.140 RSTn 下電：VIL
            row["t_logic"], row["note"] = first_cross(t, y, thr, up)
            row["t_on"] = row["t_logic"]
            if pre_note and not row["note"]:
                row["note"] = pre_note
        else:
            row["note"] = pre_note or n1 or n2
            row["t_on"] = row["t_lo"] if basis == "lo" else t_hi_nom
        rows.append(row)
    ref_row = next((x for x in rows if x["name"] == ref and x["t_on"] is not None), None)
    timed = sorted([x for x in rows if x["t_on"] is not None], key=lambda x: x["t_on"])
    for k, x in enumerate(timed, 1):
        x["order"] = k
        if ref_row is not None:
            x["delay"] = x["t_on"] - ref_row["t_on"]
            lo, hi = x.get("min_ms"), x.get("max_ms")
            if lo is not None or hi is not None:
                ms = x["delay"] * 1e3
                ok = (lo is None or ms >= lo) and (hi is None or ms <= hi)
                x["verdict"] = "PASS" if ok else "FAIL"
    for x in rows:
        if x["t_on"] is None and x["kind"] != "current" and (x.get("min_ms") is not None or x.get("max_ms") is not None):
            x["verdict"] = "FAIL"
    return sort_rails(rows)


DIR_TXT = {"up": "上電", "down": "下電"}


def direction_of(rows):
    return rows[0]["direction"] if rows else "up"


def overall(rows):
    v = [x["verdict"] for x in rows if x.get("verdict")]
    return "" if not v else ("FAIL" if "FAIL" in v else "PASS")


def sequence_text(rows):
    """上 / 下電發生順序（依「順序」編號，不是列表列序）。"""
    timed = sorted((x for x in rows if x.get("order")), key=lambda x: x["order"])
    return " → ".join(x["name"] for x in timed)


def _ms(v, nd=3):
    return "" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v * 1e3:.{nd}f}"


COLS = ("方向", "順序", "示波器", "CH", "rail", "類型", "標稱", "門檻低", "門檻高", "t 低 ms", "t 高 ms", "上 / 下電時間 ms",
        "上升 / 下降 ms", "slew rate", "延遲 ms（對參考）", "下限 ms", "上限 ms", "判定", "峰值", "備註")


def slew_txt(x):
    if x.get("slew") is None:
        return ""
    return f"{x['slew']:+.4g} {'A' if x['kind'] == 'current' else 'V'}/ms"


def table(rows):
    """→ 顯示 / CSV 用的字串列"""
    out = []
    for x in rows:
        u = "A" if x["kind"] == "current" else "V"
        out.append([DIR_TXT.get(x.get("direction"), ""), x["order"] or "", f"{x['role']} {x['model']}", f"C{x['ch']}",
                    x["name"], {"rail": "電源", "logic": "邏輯", "current": "電流"}[x["kind"]],
                    f"{x['nom']:g}" if x.get("nom") else "",
                    "" if x["thr_lo"] is None else f"{x['thr_lo']:.4g} {u}", "" if x["thr_hi"] is None else f"{x['thr_hi']:.4g} {u}",
                    _ms(x["t_lo"]), _ms(x["t_hi"]), _ms(x["t_on"]), _ms(x["rise"]), slew_txt(x),
                    _ms(x["delay"]), "" if x.get("min_ms") is None else f"{x['min_ms']:g}",
                    "" if x.get("max_ms") is None else f"{x['max_ms']:g}", x.get("verdict", ""),
                    "" if x["peak"] is None else f"{x['peak']:.4g} A @ {_ms(x['t_peak'])} ms", x["note"]])
    return out


def save_csv(rows, path, ref="VIN", basis="hi"):
    d = DIR_TXT.get(direction_of(rows), "")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([f"# {d}時序；參考 rail = {ref}；{d}時間 = {'高門檻' if basis == 'hi' else '低門檻'}穿越（邏輯訊號 = 邏輯門檻）；"
                    "slew rate = 10 % ↔ 90 %（V/ms，電流 A/ms；下電為負）；時間 = 觸發相對（t = 0 = 主觸發，輔由 AUX OUT → EXT 觸發）"])
        w.writerow(COLS)
        w.writerows(table(rows))
    return path


def draw(fig, rows, waves, ref="VIN", fam=None, title=""):
    """時序圖：每條 rail 一列（波形正規化到 0–1 = 0–標稱），標 t 低 / t 高，紅線 = 觸發 t = 0，藍虛線 = 參考上電時間"""
    from .mplfont import families
    fam = fam or families()
    fig.clear()
    ax = fig.add_subplot(111)
    show = [x for x in rows]
    n = len(show)
    ref_t = next((x["t_on"] for x in rows if x["name"] == ref and x["t_on"] is not None), None)
    for k, x in enumerate(show):
        base = n - 1 - k
        w = waves.get((x["model"], int(x["ch"])))
        col = "#cf222e" if x.get("verdict") == "FAIL" else "#0E9BD8" if x["model"] == SLAVE_DEF else "#1a7f37"
        if w is not None:
            t, y = np.asarray(w[0], float), np.asarray(w[1], float)
            sc = (float(x["nom"]) if x.get("nom") else (float(np.max(np.abs(y))) or 1.0))
            yy = np.clip(y / sc, -0.1, 1.15) * 0.8 + base
            step = max(1, len(t) // 3000)
            ax.plot(t[::step] * 1e3, yy[::step], lw=1.1, color=col)
        if x["kind"] != "current":
            for key, mk in (("t_lo", "|"), ("t_hi", "o")):
                if x.get(key) is not None:
                    lv = (x["lo_pct"] if key == "t_lo" else x["hi_pct"]) / 100.0
                    ax.plot([x[key] * 1e3], [base + 0.8 * lv], mk, color=col, ms=5)
        lab = f"{x['role']} C{x['ch']} {x['name']}"
        ax.text(-0.01, base + 0.4, lab, transform=ax.get_yaxis_transform(), ha="right", va="center", fontsize=8,
                family=fam, color=col)
        sl = slew_txt(x)
        if x.get("delay") is not None:
            ax.text(1.005, base + 0.4, f"#{x['order']}  {x['delay'] * 1e3:+.3f} ms" + (f"  {x['verdict']}" if x.get("verdict") else "")
                    + (f"\n{sl}" if sl else ""),
                    transform=ax.get_yaxis_transform(), ha="left", va="center", fontsize=8, family=fam, color=col)
        elif x.get("peak") is not None or sl:
            ax.text(1.005, base + 0.4, (f"峰值 {x['peak']:.3g} A" if x.get("peak") is not None else "") + (f"\n{sl}" if sl else ""),
                    transform=ax.get_yaxis_transform(), ha="left", va="center", fontsize=8, family=fam, color=col)
    ax.axvline(0, color="#cf222e", lw=0.8)
    if ref_t is not None:
        ax.axvline(ref_t * 1e3, color="#0969da", lw=0.8, ls="--")
    ax.set_yticks([])
    ax.set_ylim(-0.3, n + 0.1)
    ax.grid(axis="x", alpha=0.3)
    ax.set_xlabel("時間 (ms)，t = 0 = 主觸發", family=fam, fontsize=9)
    dtx = DIR_TXT.get(direction_of(rows), "上電")
    ax.set_title(title or f"{dtx}時序（參考 {ref}，藍虛線 = 參考{dtx}時間；● = 高門檻、| = 低門檻；右側 = 延遲 / slew rate）",
                 family=fam, fontsize=10, color="#0E9BD8")
    fig.subplots_adjust(left=0.13, right=0.84, top=0.94, bottom=0.08)
    return fig


def save_png(rows, waves, path, ref="VIN", title=""):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(12, 7.5), dpi=110, facecolor="#FFFFFF")
    FigureCanvasAgg(fig)
    draw(fig, rows, waves, ref=ref, title=title)
    fig.savefig(path)
    return path
