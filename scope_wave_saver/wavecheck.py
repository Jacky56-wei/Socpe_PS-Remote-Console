# -*- coding: utf-8 -*-
"""波形完整性檢查（0.109）。

2026-12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms 才能看到 uvlo pg 拉 low 波形」
「全面檢查波形完整抓取」→ 每次擷取後，兩台示波器各通道看畫面左右邊緣：
  · 右緣還在變（最後 10 % 畫面變了 > 全程擺幅 5 %，而且最後 3 % 還在同方向變 > 1.5 %）→ 觸發後不夠長（往左移／加大 T/div）
  · 左緣還在變（同樣看最前 10 %／3 %）→ 觸發前不夠長（往右移）
  轉態在邊緣附近但最後 3 % 已經平了 → 算完整，不報。
用 200 段中位數去雜訊；全程擺幅 < 0.15 V（平的通道）不判；電流通道（IBUS）雜訊大不判。
→ log、info.json「edge」、HTML 報告「需關注」。

限制：只能抓「邊緣還在變」；整段事件都在畫面外（例：觸發後 +250 ms 才掉、畫面只到 +50 ms）邊緣看起來是平的，
要靠各 Test ID 的時基設計（capture.SLAVE_TB_STD、ramp_timebase、tid11_timebase）。

另：pg_fall() 找 PG 類訊號（BUSPG）先拉高再拉低的時間（Test ID 10 PJ2 90 % 已知 UVLO PG 拉低）。
"""
from __future__ import annotations

import numpy as np

SEGS = 200            # 整段分 200 段取中位數（去雜訊、去突波）
WIDE_FRAC = 0.10      # 看邊緣最前／最後 10 % 畫面
WIDE_MOVE = 0.05      # 這 10 % 內變化 > 全程擺幅 5 %（且 ≥ 0.05 V）
NEAR_FRAC = 0.03      # 而且最邊上 3 % 畫面
NEAR_MOVE = 0.015     # 還在同方向變 > 全程擺幅 1.5 % → 還在變（沒到穩態）
MIN_SWING_V = 0.15    # 全程擺幅（1 %～99 %）小於這個 → 平的通道，不判
PG_HIGH_V = 1.0       # PG 類訊號 > 1.0 V 算拉高（同 report.PLP_PG_V）
PG_MIN_LOW_FRAC = 0.01  # 拉低要維持至少 1 % 畫面（不算毛刺）
HINT_R = "右緣還在變 → 觸發後不夠長：時基往左移（Delay 減小）或加大 T/div"
HINT_L = "左緣還在變 → 觸發前不夠長：時基往右移（Delay 加大）或加大 T/div"


def _seg_medians(y, k=SEGS):
    y = np.asarray(y, float)
    seg = y.size // k
    if seg < 1:
        return None
    return np.median(y[:seg * k].reshape(k, seg), axis=1)


def edge_of(y, min_swing=MIN_SWING_V):
    """一個通道 → [(邊, 起, 止, 擺幅)]；邊 = "右"／"左"；起／止 = 邊緣 10 % 那段頭尾的電壓（右：10 % 前 → 右緣；左：左緣 → 10 % 處）；
    沒問題 → []"""
    from .lecroy import saturated
    y = np.asarray(y, float)
    if y.size < 2 * SEGS or saturated(y):
        return []
    med = _seg_medians(y)
    if med is None:
        return []
    lo, hi = float(np.percentile(med, 1)), float(np.percentile(med, 99))
    swing = hi - lo
    if swing < min_swing:
        return []
    nw = max(3, int(round(WIDE_FRAC * SEGS)))
    nn = max(2, int(round(NEAR_FRAC * SEGS)))
    wide_lim = max(WIDE_MOVE * swing, 0.05)
    out = []
    # 右：10 % 前 → 右緣；最後 3 %
    w_r, n_r = float(med[-1] - med[-nw]), float(med[-1] - med[-nn])
    if abs(w_r) > wide_lim and abs(n_r) > NEAR_MOVE * swing and w_r * n_r > 0:
        out.append(("右", float(med[-nw]), float(med[-1]), swing))
    # 左：左緣 → 10 % 處；最前 3 %
    w_l, n_l = float(med[nw - 1] - med[0]), float(med[nn - 1] - med[0])
    if abs(w_l) > wide_lim and abs(n_l) > NEAR_MOVE * swing and w_l * n_l > 0:
        out.append(("左", float(med[0]), float(med[nw - 1]), swing))
    return out


def edges(waves, chans, units=None, roles=None, skip_names=("IBUS",)):
    """waves {(model, ch): (t, y)}、chans {model: [(ch, 名稱)]} → [{role, model, ch, name, side, from, to, swing}]"""
    out = []
    for m, lst in (chans or {}).items():
        for ch, nm in lst:
            if nm in skip_names or str(((units or {}).get(m) or {}).get(ch, "")).upper() == "A":
                continue
            w = waves.get((m, ch))
            if w is None:
                continue
            for side, a, b, sw in edge_of(w[1]):
                out.append({"role": (roles or {}).get(m, ""), "model": m, "ch": ch, "name": nm, "side": side,
                            "from": round(a, 3), "to": round(b, 3), "swing": round(sw, 3)})
    return out


def text(e):
    """一筆 → 「輔 VBUS 右緣 1.20 → 0.85 V」"""
    who = f"{e.get('role') or e.get('model', '')} {e.get('name', '')}".strip()
    return f"{who} {e.get('side', '')}緣 {e.get('from', 0):.2f} → {e.get('to', 0):.2f} V"


def hint(es):
    sides = {e.get("side") for e in es or []}
    return "；".join(h for s, h in (("右", HINT_R), ("左", HINT_L)) if s in sides)


def pg_fall(t, y, high_v=PG_HIGH_V):
    """PG 類訊號（BUSPG）→ {"high": 有沒有拉高過, "rise_ms": 第一次拉高（相對觸發）, "fall_ms": 拉高後第一次拉低（維持 ≥ 1 % 畫面）,
    "max_v": 最高}；t 相對觸發（秒）。資料不夠 → None"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if t.size < 10 or t.size != y.size:
        return None
    hi = y > high_v
    out = {"high": bool(hi.any()), "rise_ms": None, "fall_ms": None, "max_v": round(float(np.max(y)), 3)}
    if not hi.any():
        return out
    i0 = int(np.argmax(hi))
    out["rise_ms"] = round(float(t[i0]) * 1e3, 3)
    need = max(3, int(PG_MIN_LOW_FRAC * y.size))
    low = ~hi[i0:]
    if not low.any():
        return out
    # 第一段連續拉低 ≥ need 點的起點
    idx = np.flatnonzero(low)
    starts = idx[np.r_[True, np.diff(idx) > 1]]
    ends = idx[np.r_[np.diff(idx) > 1, True]]
    for s0, e0 in zip(starts, ends):
        if e0 - s0 + 1 >= need or e0 == low.size - 1 and e0 - s0 + 1 >= 3:
            out["fall_ms"] = round(float(t[i0 + s0]) * 1e3, 3)
            break
    return out
