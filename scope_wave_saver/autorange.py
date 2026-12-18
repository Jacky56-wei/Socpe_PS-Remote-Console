# -*- coding: utf-8 -*-
"""每次擷取後自動 Auto scale（垂直）：看這一筆波形，削頂／出畫面／太小的通道自動重設 V/div＋Offset。

2026-12-07 使用者：「再確定 auto scale 波形要自動化」
- 不用勾選、每次擷取（有觸發或強制擷取）都檢查兩台每個通道；輔沒觸發時輔不看。
- 只動「有問題」的通道，畫面正常的通道不碰（12-04「照目前儀器 H/V 設定值」：人工調好的不會被蓋掉）。
- 判定（LeCroy 垂直 8 格，畫面中心 = −Offset）：
    削頂／出畫面：最大值碰到上緣、或最小值碰到下緣（距邊 1 % 滿刻度內）
    （12-07 起不再處理「太小」：多通道分層排列本來就小，縮放會疊在一起）
- 新的 V/div：保留 0 V 在畫面上的位置（各通道分層不變、label 不疊），V/div 放大到裝得下（1-2-5）；
  0 V 太靠邊才退回 u2core.scopescale.best_vdiv（置中）。舊說明：
    削頂 → 往上放大：max(預期電壓（標稱／這組 ARB 最高電壓）, 量到值＋半個畫面, 量到值 × 1.5)；
    出畫面（下）→ 往下多半個畫面；太小 → 範圍取量到值（0 到最大值）
- 寫完讀回 → 下一次擷取就是新的刻度（這一筆已存的波形不重跑）；跟現在一樣就不送（不會來回跳）。
判定是純函式（tests/test_autorange.py）。
"""
from __future__ import annotations

GRIDS = 8
EDGE = 0.01          # 距上下緣 1 % 滿刻度內 = 碰邊
SMALL_DIV = 2.5      # 訊號高度 < 2.5 格 = 太小
IDLE_FRAC = 0.10     # 最大值 < 預期 10 % = 這段沒上電，不判太小


def _best_vdiv(vmax, vmin=0.0):
    try:
        from u2core.scopescale import best_vdiv
        return best_vdiv(vmax, vmin)
    except Exception:  # noqa: BLE001  （沒有 u2core 時：同算法）
        steps = [m * 10 ** e for e in range(-3, 3) for m in (1, 2, 5)]
        span = (float(vmax) - float(vmin)) * 1.15
        raw = span / (GRIDS * 0.75)
        vd = next((s for s in steps if s >= raw * 0.999), steps[-1])
        return vd, round(-(float(vmax) + float(vmin)) / 2.0, 6)


STEPS = [m * 10 ** e for e in range(-3, 3) for m in (1, 2, 5)]
TOP = 3.6            # 上下各留 0.4 格（不貼邊）
CEIL = 2.0           # 12-07：V/div 上限 = 預期電壓 × 2 要裝得進 TOP 格（CORE 0.84 V → 0.5 V/div）
ABSURD = 10.0        # 現在的 V/div 比上限大 10 倍以上（使用者手動設的 CORE 5 V/div 不動）（之前自動放大失控，例 CORE 100 V/div）→ 拉回預期電壓的刻度


def _flat_frac(y):
    """最大值或最小值佔整段的比例（飽和的波形一大段都是同一個 ADC 頂值）"""
    try:
        import numpy as np
        a = np.asarray(y, float)
        return float(max((a == a.max()).mean(), (a == a.min()).mean())) if a.size else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def ceiling(vplan):
    """這個通道 V/div 的上限（沒有預期電壓 → None = 不限）"""
    try:
        vp = float(vplan or 0.0)
    except (TypeError, ValueError):
        return None
    return _snap_up(vp * CEIL / TOP) if vp > 0 else None


def _snap_up(x):
    return next((s for s in STEPS if s >= x * 0.999), STEPS[-1])


def judge(y, vdiv, offset, vplan=None):
    """一個通道 → None（不用動）或 {"why", "vdiv", "offset", "ymax", "ymin"}

    12-07 使用者：「label 錯位了」→ 不再把波形置中（各通道原本排在不同高度，置中會全部疊在一起、label 擠成一團）：
    只處理削頂／出畫面，而且**保留 0 V 在畫面上的位置**（Offset/V/div 不變），只把 V/div 放大到裝得下；
    「太小」不再自動縮（多通道分層排列本來就是小的）。0 V 位置太靠邊、放大也裝不下 → 才退回置中。"""
    try:
        vdiv, offset = float(vdiv), float(offset or 0.0)
    except (TypeError, ValueError):
        return None
    if not vdiv or vdiv <= 0 or y is None or len(y) == 0:
        return None
    ymax, ymin = float(max(y)), float(min(y))
    fs = GRIDS * vdiv
    top, bot = -offset + fs / 2, -offset - fs / 2
    hi, lo = ymax >= top - EDGE * fs, ymin <= bot + EDGE * fs
    vp = float(vplan) if vplan else 0.0
    sat = ymax == ymin or _flat_frac(y) >= 0.95                 # 整段（≥ 95 %）都是同一個 ADC 頂值：讀值無效
    # 上限看「預期電壓」和「這次量到的穩定值」較大者（通道名稱跟實際探棒對不上時，例 NFCORE 量到 2.5 V，不會被卡死）
    # 沒有預期電壓（電流通道，例：0.171 以前的 IBUS）→ 不設上限、不做「刻度過大」（12-07 實機：IBUS 20 mA/div 被拉成 1 mA/div）
    cap = ceiling(max(vp, 0.0 if (sat or hi or lo) else max(abs(ymax), abs(ymin)))) if vp > 0 else None
    if cap and (hi or lo) and not sat:
        cap = max(cap, ceiling(max(abs(ymax), abs(ymin))) or cap)
    pos0 = offset / vdiv
    if cap and vdiv > ABSURD * cap:                     # 12-07 實機：自動放大失控（5 → 20 → 100 V/div）→ 拉回來
        nvd = cap
        noff = round(pos0 * nvd, 6) if TOP - pos0 > 0.5 else _best_vdiv(vp)[1]
        return {"why": "刻度過大", "vdiv": nvd, "offset": noff, "ymax": ymax, "ymin": ymin}
    if not (hi or lo):
        return None
    if sat:                                             # 飽和／讀值無效（不是真的電壓）→ 不動（以前會一直放大）
        return None
    why = "削頂" if hi and not lo else ("出畫面（下）" if lo and not hi else "超出上下")
    want_max = max(vp, ymax + fs / 2, ymax * 1.5) if hi else ymax       # 削頂：真正的最大值比看到的大
    want_min = min(ymin - fs / 2, ymin * 1.5) if lo else ymin
    need = []
    if want_max > 0:
        need.append(want_max / max(TOP - pos0, 1e-9) if TOP - pos0 > 0.5 else None)
    if want_min < 0:
        need.append(-want_min / max(TOP + pos0, 1e-9) if TOP + pos0 > 0.5 else None)
    if need and None not in need:
        nvd = _snap_up(max(need))
        noff = round(pos0 * nvd, 6)                                      # 0 V 位置不動
    else:
        nvd, noff = _best_vdiv(want_max, min(0.0, want_min))            # 0 V 太靠邊 → 退回置中
    if cap and nvd > cap:                               # 12-07：不超過預期電壓 × 2 的刻度（不再一路放大到 200 V/div）
        nvd = max(cap, vdiv)
        noff = round(pos0 * nvd, 6) if TOP - pos0 > 0.5 else noff
    if abs(nvd - vdiv) <= 0.02 * vdiv and abs(noff - offset) <= 0.5 * vdiv:
        return None
    return {"why": why, "vdiv": nvd, "offset": noff, "ymax": ymax, "ymin": ymin}


def plan_changes(waves, state, plan, model, names=None):
    """一台示波器 → [{"ch","name","why","from","vdiv","offset"}]
    waves {(model, ch): (t, y)}；state {ch: {"vdiv","offset"}}（目前刻度）；plan {ch: 預期最大值}"""
    out = []
    for (m, ch), (_t, y) in sorted(waves.items()):
        if m != model:
            continue
        cur = state.get(ch) or {}
        r = judge(y, cur.get("vdiv"), cur.get("offset"), (plan or {}).get(ch))
        if r:
            out.append({"ch": ch, "name": (names or {}).get(ch, f"C{ch}"), "why": r["why"],
                        "from": cur.get("vdiv"), "vdiv": r["vdiv"], "offset": r["offset"]})
    return out


# 0.171（12-18 使用者：「6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13）」「設定 V/div 與 Offset，要看得到約 28–31 V」）
#   輔 C4 開始擷取時檢查一次（capture._c4_view）：看得到就不動（使用者自己調的照他的），看不到才設
VSTR_SEE = (26.0, 33.0)      # 要看得到的範圍：約 28–31 V 再各放 2 V（U.2 EQ1 27.50–29.39 V、M.2 PJ2 30.10–32.34 V 都在裡面）
VSTR_VIEW = (5.0, -17.0)     # 看不到 → 5 V/div、Offset −17 V：畫面 −3～37 V（充電從 0 V 起、放電到底、STR OVP 36 V 都看得到）
PWRDIS_MIN_DIV = 2.0         # PWRDIS 0 → High 至少要 2 格高（VSTR 的 5 V/div 下 3.3 V 只有 0.7 格，看不清楚）


def c4_view(name, vdiv, offset, hv=None):
    """輔 C4 的刻度 → None（看得到，不動）或 {"vdiv", "offset", "why"}。
    VSTR：VSTR_SEE 要在畫面內（上下各留 0.4 格）；PWRDIS（Test ID 13）：−0.2 V～High＋0.3 V 在畫面內、而且至少 2 格高。
    讀不到目前刻度 → 照預設設"""
    if name == "VSTR":
        lo, hi = VSTR_SEE
        nvd, noff = VSTR_VIEW
        need = f"看不到 {lo:g}–{hi:g} V"
    elif name == "PWRDIS":
        h = float(hv or 3.3)
        lo, hi = -0.2, h + 0.3
        nvd = _snap_up((hi - lo) / 6.0)
        noff = -round((lo + hi) / 2.0, 3)
        need = f"看不到 0–{h:g} V 或不到 {PWRDIS_MIN_DIV:g} 格高"
    else:
        return None
    try:
        vd, of = float(vdiv), float(offset)
    except (TypeError, ValueError):
        return {"vdiv": nvd, "offset": noff, "why": "讀不到目前刻度"}
    if vd <= 0:
        return {"vdiv": nvd, "offset": noff, "why": "讀不到目前刻度"}
    see = -of - TOP * vd <= lo and hi <= -of + TOP * vd
    if see and name == "PWRDIS" and (hi - lo) < PWRDIS_MIN_DIV * vd:
        see = False
    if see:
        return None
    return {"vdiv": nvd, "offset": noff, "why": need}


def fmt_v(v):
    if v is None:
        return "?"
    return f"{v * 1e3:g} m" if abs(v) < 1 else f"{v:g} "
