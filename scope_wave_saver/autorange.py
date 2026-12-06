# -*- coding: utf-8 -*-
"""每次擷取後自動 Auto scale（垂直）：看這一筆波形，削頂／出畫面／太小的通道自動重設 V/div＋Offset。

2026-12-07 使用者：「再確定 auto scale 波形要自動化」
- 不用勾選、每次擷取（有觸發或強制擷取）都檢查兩台每個通道；輔沒觸發時輔不看。
- 只動「有問題」的通道，畫面正常的通道不碰（12-04「照目前儀器 H/V 設定值」：人工調好的不會被蓋掉）。
- 判定（LeCroy 垂直 8 格，畫面中心 = −Offset）：
    削頂／出畫面：最大值碰到上緣、或最小值碰到下緣（距邊 1 % 滿刻度內）
    太小：訊號高度 < 2.5 格（約 30 % 畫面），且訊號不是「這段時間沒上電」（最大值 < 預期 10 % → 不算，不動）
- 新的 V/div、Offset 用 All in Test 同一個 u2core.scopescale.best_vdiv（波形範圍 ×1.15 佔 6/8 格、置中）：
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


def judge(y, vdiv, offset, vplan=None):
    """一個通道 → None（不用動）或 {"why", "vdiv", "offset", "ymax", "ymin"}"""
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
    if hi or lo:
        why = "削頂" if hi and not lo else ("出畫面（下）" if lo and not hi else "超出上下")
        vmax, vmin = ymax, min(0.0, ymin)
        if hi:                                         # 真正的最大值比看到的大 → 往上放大（至少多半個畫面），不低於預期電壓
            vmax = max(vp, ymax + fs / 2, ymax * 1.5)
        if lo:
            vmin = min(vmin, ymin - fs / 2)
    else:
        h = ymax - min(0.0, ymin)
        if h >= SMALL_DIV * vdiv:
            return None
        if ymax < max(IDLE_FRAC * vp, 0.02):          # 這段時間沒上電（或電流 ~0）→ 不判太小
            return None
        why = "太小"
        vmax, vmin = ymax, min(0.0, ymin)
    nvd, noff = _best_vdiv(vmax, vmin)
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


def fmt_v(v):
    if v is None:
        return "?"
    return f"{v * 1e3:g} m" if abs(v) < 1 else f"{v:g} "
