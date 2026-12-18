# -*- coding: utf-8 -*-
"""波形完整性檢查（0.109）。

2026-12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms 才能看到 uvlo pg 拉 low 波形」
「全面檢查波形完整抓取」→ 每次擷取後，兩台示波器各通道看畫面左右邊緣：
  · 右緣還在變（最後 10 % 畫面變了 > 全程擺幅 5 %，而且最後 3 % 還在同方向變 > 1.5 %）→ 觸發後不夠長（往左移／加大 T/div）
  · 左緣還在變（同樣看最前 10 %／3 %）→ 觸發前不夠長（往右移）
  轉態在邊緣附近但最後 3 % 已經平了 → 算完整，不報。
用 200 段中位數去雜訊；全程擺幅 < 0.15 V（平的通道）不判；電流通道（舊資料的 IBUS）雜訊大不判；
VSTR（0.171 起輔 C4）充放電時間常數長（數百 ms～秒），畫面邊緣常常還在慢慢變，不代表時基不夠 → 不判。
→ log、info.json「edge」、HTML 報告「需關注」。

限制：只能抓「邊緣還在變」；整段事件都在畫面外（例：觸發後 +250 ms 才掉、畫面只到 +50 ms）邊緣看起來是平的，
要靠各 Test ID 的時基設計（capture.SLAVE_TB_STD、ramp_timebase、tid11_timebase）。

另：pg_fall() 找 PG 類訊號（BUSPG）先拉高再拉低的時間（Test ID 10 PJ2 90 % 已知 UVLO PG 拉低）。
0.116：brownout() 看 Test ID 12 一次 VIN dip 的 VBUS／BUSPG；trips() 找 Test ID 5 半掉電時 BUSPG／RSTn 拉 low／拉 high 那一刻的 VIN。
0.171：brownout() 加 VSTR 放電最低值、VSTR 回復時間；plp_events() 加 VSTR（斷電前、PLP 結束時），負載功率改由 capture 用 N6705 讀回。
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


# 0.117：PWRDIS 是激勵（pattern），不判；0.171：VSTR 時間常數長不判（見最上面說明）；IBUS 只剩舊資料
def edges(waves, chans, units=None, roles=None, skip_names=("PWRDIS", "VSTR", "IBUS")):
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


def nom_v(v):
    """0.134：VBUS 標稱文字（3.3／5／12 V 取最近、差 ≤ 15 %；其他 → 1 位小數；None → None）"""
    if v is None:
        return None
    for n in (3.3, 5.0, 12.0):
        if abs(float(v) - n) <= 0.15 * n:
            return f"{n:g}"
    return f"{float(v):.1f}"


def rise_label(vb):
    """0.134（12-15「Brown out 要量 vin 返回時，VBus 掉電後反彈回來 3.3v 斜率」）：VIN 回來後 VBUS 回標稱的斜率標題"""
    n = nom_v((vb or {}).get("base") or (vb or {}).get("end"))
    return f"VBUS 回 {n} V 斜率" if n else "VBUS 回升斜率"


PG_RST_MIN_HIGH_S = 50e-6     # L→H 之後要維持 H 至少這麼久才算（濾掉毛刺）


def first_lh(t, y, high_v=PG_HIGH_V, low_v=None):
    """0.134：第一次 L→H（之前要先低於 high_v；之後維持 H ≥ PG_RST_MIN_HIGH_S 或到畫面結束）→ 穿越時間（秒，內插）；
    一直 H／一直 L／資料不夠 → None。
    0.140：low_v（RSTn 的 VIL）→ 之前要先低於 low_v 才算 L（遲滯：VIL～VIH 之間不算 L 也不算 H），穿越 high_v（VIH）那一刻 = L→H"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if t.size < 10 or t.size != y.size:
        return None
    hi = y > high_v
    lo_idx = np.flatnonzero(y < low_v) if low_v is not None else np.flatnonzero(~hi)
    if lo_idx.size == 0:
        return None
    i = int(lo_idx[0])
    dt = float(np.median(np.diff(t))) if t.size > 1 else 0.0
    need = max(3, int(PG_RST_MIN_HIGH_S / dt) if dt > 0 else 3)
    while i < hi.size:
        up = np.flatnonzero(hi[i:])
        if up.size == 0:
            return None
        k = i + int(up[0])
        dn = np.flatnonzero(~hi[k:])
        run = int(dn[0]) if dn.size else hi.size - k
        if run >= need or not dn.size:
            y0, y1 = y[k - 1], y[k]
            return float(t[k - 1] + (high_v - y0) * (t[k] - t[k - 1]) / (y1 - y0)) if y1 != y0 else float(t[k])
        i = k + run
    return None


def pg_rst_dt(t_pg, pg, t_rst, rst, high_v=PG_HIGH_V, rst_vih=None, rst_vil=None):
    """0.134（12-15 使用者：「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」）：
    BUSPG 第一次 L→H 到 RSTn 第一次 L→H 的時間差（> 1 V 算 H，同 pg_fall／trips）→
    {"buspg_ms", "rstn_ms", "dt_ms"（RSTn − BUSPG）}；沒有 L→H 的那個 = None。t 相對觸發（秒）；兩台要同步觸發才有意義。
    0.140：RSTn 用 VIH／VIL（rst_vih／rst_vil；先低於 VIL、再過 VIH 才算 L→H）；沒給 → 跟 BUSPG 一樣 > high_v"""
    a = first_lh(t_pg, pg, high_v)
    b = first_lh(t_rst, rst, rst_vih if rst_vih is not None else high_v, rst_vil)
    if a is None and b is None:
        return None
    return {"buspg_ms": None if a is None else round(a * 1e3, 4), "rstn_ms": None if b is None else round(b * 1e3, 4),
            "dt_ms": None if a is None or b is None else round((b - a) * 1e3, 4)}


def pg_fall(t, y, high_v=PG_HIGH_V):
    """PG 類訊號（BUSPG）→ {"high": 有沒有拉高過, "rise_ms": 第一次拉高（相對觸發）, "fall_ms": 拉高後第一次拉低（維持 ≥ 1 % 畫面）,
    "high_ms": H 維持多久（fall − rise，有拉低才有）, "max_v": 最高}；t 相對觸發（秒）。資料不夠 → None"""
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
            # 12-10 使用者：「Test ID 10 margin 有幾個 PLP UVLO 會讓 BUSPG H to L，這段時間要記錄長度」→ H 維持多久（拉高 → 被拉低）
            out["high_ms"] = round(out["fall_ms"] - out["rise_ms"], 3)
            break
    return out


# ---------------------------------------------------------------- 0.116 Test ID 12 Brownout／Test ID 5 半掉電
# 12-10 使用者：「brown out 要記錄 vbus 掉電後回來上升斜率和彈到最低的電壓、反彈回來數值，同時也要記錄 buspg 行為」
# 「假如有開 PLP rebuck mode，可直接恢復供電就不會重開 PLP」
# 「Reset（來自 MP5519）量測，也用半掉電方式去試 release 和 reset 觸發電壓。並記錄拉 high 觸發電壓，和拉 low 觸發電壓」
BO_MIN_DIP_V = 0.1      # VIN 掉不到 0.1 V → 畫面內沒有 dip
BO_SMOOTH_S = 50e-6     # 先 50 µs 移動平均去雜訊
BO_BOUNCE_V = 0.02      # VBUS 從最低點回升超過 20 mV（且 ≥ 5 % 掉幅）才算「反彈」
BO_REBOUND_S = 5e-3     # 反彈值 = 最低點之後 5 ms 內的最高（VIN 先回來就到 VIN 回來為止）
BO_RUN_S = 20e-6        # BUSPG 轉態要維持 ≥ 20 µs（也至少 3 點）才算
# 0.171（12-18 使用者：「Test ID 12 Brown-out 加 VSTR 放電最低值、VSTR 回復時間（design spec 有這兩項，之前沒接 VSTR 量不到）」）
BO_VSTR_TOL_V = 0.2     # VSTR 回到 dip 前準位 − max(0.2 V, 2 %) 以內 = 回復（Boost 穩壓有 ripple，不要求回到一模一樣）
BO_VSTR_TOL_F = 0.02
BO_VSTR_SMOOTH_S = 0.1e-3   # VSTR 先 0.1 ms 移動平均（Boost 切換 ripple；再長最低點會被墊高）
TRIP_PRE_S = 0.5e-3     # 拉 low／拉 high 那一刻的 VIN = 轉態起 0.5 ms 的中位數（= 讓它翻過去的那一階）


def _smooth(t, y, win_s=BO_SMOOTH_S):
    y = np.asarray(y, float)
    n = y.size
    if n < 5:
        return y
    dt = (float(t[-1]) - float(t[0])) / (n - 1)
    k = int(round(win_s / dt)) if dt > 0 else 1
    k = min(max(1, k), max(1, n // 20))
    if k <= 1:
        return y
    yp = np.pad(y, (k // 2, k - 1 - k // 2), mode="edge")
    # 0.116：累加和 O(N)（= np.convolve(yp, ones(k)/k, "valid")；MP5519 實測點每個 Test ID 都算，實機 1–10 M 點 × 視窗上千點
    # 用 convolve 是 O(N×k)，會拖慢每次擷取；同 sequencing.movavg_valid）
    c = np.cumsum(np.concatenate([[0.0], yp]))
    return (c[k:] - c[:-k]) / k


def _run_n(t, run_s=BO_RUN_S):
    n = len(t)
    dt = (float(t[-1]) - float(t[0])) / (n - 1) if n > 1 else 0.0
    return max(3, int(round(run_s / dt)) if dt > 0 else 3)


def _first_run(mask, start, need):
    """mask 從 start 起第一段連續 True 且長度 ≥ need 的起點；沒有 → None"""
    m = np.asarray(mask[start:], bool)
    if not m.any():
        return None
    idx = np.flatnonzero(m)
    starts = idx[np.r_[True, np.diff(idx) > 1]]
    ends = idx[np.r_[np.diff(idx) > 1, True]]
    for s0, e0 in zip(starts, ends):
        if e0 - s0 + 1 >= need or e0 == m.size - 1:
            return start + int(s0)
    return None


def _r(x, nd=3):
    return None if x is None else round(float(x), nd)


def brownout(t, vin, vbus=None, pg=None, high_v=PG_HIGH_V, vstr=None):
    """一次 VIN dip（第一個；cycle 會數幾個）→ dict。t 相對觸發（秒）。
    VIN：base（dip 前）、low（dip 中位數）、min、t_dip_ms（dip 開始，相對觸發）、dip_ms（掉到 50 % 以下多久）、
         up_ms（開始回升，相對 dip 開始）、vin_back_ms（回到 90 %，相對 dip 開始）、dips（畫面內幾次掉到 50 % 以下）
    VBUS：base、min（dip 後第一個最低點 = 掉到最低）、t_min_ms（相對 dip 開始）、rebound（VIN 還沒回來前，最低點後 5 ms 內
          最高 = 反彈回來的值；沒反彈 → None）、low_all（dip 後全程最低，例：PLP 放完 VBUS 垮掉）、end（畫面最後）、
          rise_vpms（VIN 回來後最後一次回升 10–90 % 斜率 V/ms）、rise_t1090_ms、rise_from（從多少開始回升）、
          rise_lag_ms（VIN 開始回升 → VBUS 開始回升；直接回復很短，PLP 放完才接回會很長）
    BUSPG：was_high、fell、fall_ms（相對 dip 開始）、rise_ms（相對 VIN 開始回升）、low_ms、back（畫面內有回 H）
    VSTR（0.171）：base（dip 前）、min（dip 開始後最低 = 放電最低值）、t_min_ms（相對 dip 開始）、drop（base − min）、
          end（畫面最後）、thr（回復門檻 = base − max(0.2 V, 2 %)）、moved（有掉到門檻以下）、
          rec_ms（VSTR 回復時間：VIN 回到 90 % → VSTR 回到門檻；畫面內沒回到 → None、rec_note）、
          chg_vpms（最低點 → 門檻的回充斜率 V/ms）
    資料不夠 → None；畫面內沒有 dip → {"dip": False, …}"""
    t = np.asarray(t, float)
    vin = np.asarray(vin, float)
    if t.size < 20 or vin.size != t.size:
        return None
    v = _smooth(t, vin)
    n = v.size
    base = float(np.median(v[:max(3, n // 20)]))
    vmin = float(np.min(v))
    drop = base - vmin
    out = {"vin_base": _r(base), "vin_min": _r(vmin)}
    if drop < BO_MIN_DIP_V:
        out["dip"] = False
        return out
    out["dip"] = True
    lv10, lv50 = base - 0.1 * drop, base - 0.5 * drop
    below10 = v < lv10
    i_ds = int(np.argmax(below10))
    back = np.flatnonzero(~below10[i_ds:])
    i_de = i_ds + int(back[0]) if back.size else None
    j1 = i_de if i_de is not None else n
    seg = v[i_ds:j1]
    low = seg[seg < lv50]
    v_low = float(np.median(low)) if low.size else float(np.min(seg))
    i_up = None                                        # VIN 開始回升：最後一次還在 dip 準位（low ＋ 10 % 回升量）以下
    if i_de is not None:
        lvu = v_low + 0.1 * (base - v_low)
        under = np.flatnonzero(seg < lvu)
        i_up = i_ds + int(under[-1]) if under.size else i_de
    b50 = (v < lv50).astype(int)
    t_ds = float(t[i_ds])
    out.update({"vin_low": _r(v_low), "vin_min": _r(np.min(seg)), "t_dip_ms": _r(t_ds * 1e3),
                "dips": int(np.sum(np.diff(np.r_[0, b50]) == 1)),
                "dip_ms": _r((t[i_ds + int(np.flatnonzero(seg < lv50)[-1])] - t[i_ds + int(np.argmax(seg < lv50))]) * 1e3)
                if low.size else None,
                "up_ms": _r((t[i_up] - t_ds) * 1e3) if i_up is not None else None,
                "vin_back_ms": _r((t[i_de] - t_ds) * 1e3) if i_de is not None else None})
    t_up = float(t[i_up]) if i_up is not None else None
    if vbus is not None and np.asarray(vbus).size == n:
        b = _smooth(t, vbus)
        b_base = float(np.median(b[:i_ds])) if i_ds >= 3 else float(np.median(b[:max(3, n // 20)]))
        b_end = float(np.median(b[-max(3, n // 20):]))
        rest = b[i_ds:]
        low_all = float(np.min(rest))
        thr = max(BO_BOUNCE_V, 0.05 * max(b_base - low_all, 0.0))
        # 掉到最低：dip 開始後的最低點，直到第一次從最低點回升超過 thr（反彈）為止；VIN 已經開始回升後的回升不算反彈
        k_lim = (i_up - i_ds + 1) if i_up is not None else rest.size
        run_min = np.minimum.accumulate(rest)
        flat = v[i_ds:] < v_low + 0.05 * (base - v_low)          # VIN 還在 dip 準位（還沒開始回升）
        bounce = np.flatnonzero(((rest - run_min > thr) & flat)[:k_lim])
        k_b = int(bounce[0]) if bounce.size else k_lim
        k_min = int(np.argmin(rest[:max(1, k_b)]))
        i_min = i_ds + k_min
        vb = {"base": _r(b_base), "min": _r(b[i_min]), "t_min_ms": _r((t[i_min] - t_ds) * 1e3),
              "low_all": _r(low_all), "end": _r(b_end), "rebound": None}
        if bounce.size:
            t_lim = t[i_min] + BO_REBOUND_S
            if t_up is not None and t_up > t[i_min]:
                t_lim = min(t_lim, t_up)
            j = int(np.searchsorted(t, t_lim))
            if j > i_min + 1:
                vb["rebound"] = _r(np.max(b[i_min:j]))
        # VIN 回來後最後一次回升到 end：VIN 開始回升之後的最低點當起點，倒著找最後一次低於 50 % 的點，再量 10–90 %
        i0 = i_up if i_up is not None else i_ds
        lo_r = float(np.min(b[i0:]))
        if b_end - lo_r > BO_MIN_DIP_V / 4:
            l50 = lo_r + 0.5 * (b_end - lo_r)
            under = np.flatnonzero(b[i0:] < l50)
            if under.size:
                i50 = i0 + int(under[-1])
                w = max(i0, int(np.searchsorted(t, t[i50] - 2e-3)))
                lo = float(np.min(b[w:i50 + 1]))
                l10, l90 = lo + 0.1 * (b_end - lo), lo + 0.9 * (b_end - lo)
                k10 = np.flatnonzero(b[:i50 + 1] < l10)
                i10 = int(k10[-1]) if k10.size else i50
                k90 = np.flatnonzero(b[i50:] >= l90)
                if k90.size:
                    i90 = i50 + int(k90[0])
                    dt_ms = (t[i90] - t[i10]) * 1e3
                    if dt_ms > 0:
                        vb["rise_vpms"] = _r(0.8 * (b_end - lo) / dt_ms, 4)
                        vb["rise_t1090_ms"] = _r(dt_ms)
                        vb["rise_from"] = _r(lo)
                        if t_up is not None:
                            vb["rise_lag_ms"] = _r((t[i10] - t_up) * 1e3)
        out["vbus"] = vb
    if pg is not None and np.asarray(pg).size == n:
        g = _smooth(t, pg)
        hi = g > high_v
        need = _run_n(t)
        pre = hi[:i_ds]
        p = {"was_high": bool(pre.size and np.mean(pre) > 0.5), "fell": False, "back": False}
        i_f = _first_run(~hi, i_ds, need) if p["was_high"] else None
        if i_f is not None:
            p["fell"] = True
            p["fall_ms"] = _r((t[i_f] - t_ds) * 1e3)
            i_r = _first_run(hi, i_f, need)
            if i_r is not None:
                p["back"] = True
                p["low_ms"] = _r((t[i_r] - t[i_f]) * 1e3)
                p["rise_ms"] = _r((t[i_r] - (t_up if t_up is not None else t_ds)) * 1e3)
        out["buspg"] = p
    if vstr is not None and np.asarray(vstr).size == n:
        out["vstr"] = _bo_vstr(t, _smooth(t, vstr, BO_VSTR_SMOOTH_S), i_ds, i_de, t_ds)
    return out


def _bo_vstr(t, s, i_ds, i_de, t_ds):
    """brownout 的 VSTR 部分（s = 平滑後；i_ds = dip 開始、i_de = VIN 回到 90 %（None = 畫面內沒回來））"""
    n = s.size
    base = float(np.median(s[:i_ds])) if i_ds >= 3 else float(np.median(s[:max(3, n // 20)]))
    rest = s[i_ds:]
    k_min = int(np.argmin(rest))
    i_min = i_ds + k_min
    thr = base - max(BO_VSTR_TOL_V, BO_VSTR_TOL_F * abs(base))
    v = {"base": _r(base), "min": _r(s[i_min]), "t_min_ms": _r((t[i_min] - t_ds) * 1e3), "drop": _r(base - float(s[i_min])),
         "end": _r(np.median(s[-max(3, n // 50):])), "thr": _r(thr), "moved": bool(float(s[i_min]) < thr), "rec_ms": None}
    if not v["moved"]:
        v["rec_note"] = f"VSTR 沒掉到 {thr:.2f} V 以下（掉 {base - float(s[i_min]):.2f} V），不算回復時間"
        return v
    if i_de is None:
        v["rec_note"] = "畫面內 VIN 沒回來，量不到回復時間"
        return v
    j0 = max(i_min, i_de)
    back = np.flatnonzero(s[j0:] >= thr)
    if not back.size:
        v["rec_note"] = f"畫面內 VSTR 沒回到 {thr:.2f} V（最後 {v['end']:.2f} V）→ 時基要再長"
        return v
    i_b = j0 + int(back[0])
    v["rec_ms"] = _r((t[i_b] - t[i_de]) * 1e3)
    dt_ms = (t[i_b] - t[i_min]) * 1e3
    if dt_ms > 0:
        v["chg_vpms"] = _r((thr - float(s[i_min])) / dt_ms, 4)
    return v


def _hl_idx(ts, g, high_v, low_v=None):
    """trips／rstn_trans 共用：平滑後的 g 先 H → L、再 L → H（或從 L 開始：先 ↑ 再 ↓）的起點 index。
    low_v（0.140 RSTn VIL）：低於 low_v 才算 L、高於 high_v 才算 H（遲滯）；None → 不是 H 就是 L（單一門檻）
    → (was_high, i_f, i_r)"""
    hi = g > high_v
    lo = g < low_v if low_v is not None else ~hi
    need = _run_n(ts)
    was_high = bool(hi[:max(3, ts.size // 50)].mean() > 0.5)
    if was_high:                                 # 從 H 開始（Falling 階梯、半掉電）：先拉 low，之後拉回 high
        i_f = _first_run(lo, 0, need)
        i_r = _first_run(hi, i_f, need) if i_f is not None else None
    else:                                        # 從 L 開始（Rising 階梯 0 → 3.3 V）：先拉 high，之後有拉 low 再記
        i_r = _first_run(hi, 0, need)
        i_f = _first_run(lo, i_r, need) if i_r is not None else None
    return was_high, i_f, i_r


def trips(t_sig, sig, t_vin, vin, high_v=PG_HIGH_V, pre_s=TRIP_PRE_S, low_v=None):
    """Test ID 5 半掉電：sig（BUSPG／RSTn）先 H → L、再 L → H 的那一刻 VIN 是多少。
    → {"was_high", "fall_v", "fall_ms", "rise_v", "rise_ms", "hyst_v"}（沒有的鍵 = 畫面內沒發生）；資料不夠 → None。
    那一刻的 VIN = 轉態起 pre_s（0.5 ms）內 VIN 的中位數（= 讓它翻過去的那一階；真正門檻在上一階和這一階之間）。
    0.140：RSTn 給 high_v = VIH、low_v = VIL（遲滯：低於 VIL 才算拉 low、高於 VIH 才算拉 high）；BUSPG 照舊 > 1 V"""
    ts, y = np.asarray(t_sig, float), np.asarray(sig, float)
    tv, v = np.asarray(t_vin, float), np.asarray(vin, float)
    if ts.size < 10 or ts.size != y.size or tv.size < 10 or tv.size != v.size:
        return None
    g = _smooth(ts, y)

    def vin_at(tx):
        # 轉態那一刻起 pre_s 內的中位數 = 讓它翻過去的那一階（階梯一階 20 ms；轉態前那一段是上一階，會差一階）
        a, b = int(np.searchsorted(tv, tx)), int(np.searchsorted(tv, tx + pre_s))
        if b - a >= 3:
            return float(np.median(v[a:b]))
        return float(np.interp(tx, tv, v))
    was_high, i_f, i_r = _hl_idx(ts, g, high_v, low_v)
    out = {"was_high": was_high}
    if i_f is not None:
        out["fall_ms"], out["fall_v"] = _r(ts[i_f] * 1e3), _r(vin_at(ts[i_f]))
    if i_r is not None:
        out["rise_ms"], out["rise_v"] = _r(ts[i_r] * 1e3), _r(vin_at(ts[i_r]))
    if i_f is not None and i_r is not None:
        out["hyst_v"] = _r(out["rise_v"] - out["fall_v"])
    return out


def level_at(t, y, tx, half_s=5e-6):
    """tx（秒）那一刻 y 的值：前後 half_s 原始點中位數（點太少 → 內插）；資料不夠 → None。
    0.117 EQ1 Test ID 5：RSTn 轉態那一刻的 VBUS（R3150 看 VBUS；VBUS 是連續變化，不是 VIN 那種階梯）"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 3 or t.size != y.size or tx is None:
        return None
    a, z = int(np.searchsorted(t, tx - half_s)), int(np.searchsorted(t, tx + half_s, side="right"))
    if z - a >= 3:
        return _r(float(np.median(y[a:z])))
    return _r(float(np.interp(tx, t, y)))


def last_cross_up(t, y, level, t_before):
    """t_before（秒）之前 y 最後一次由下往上穿過 level 的時間（秒；平滑後找，線性內插）；沒有 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t.size != y.size or t_before is None:
        return None
    g = _smooth(t, y)
    k = int(np.searchsorted(t, t_before))
    if k < 2:
        return None
    above = g[:k] >= level
    idx = np.flatnonzero(above[1:] & ~above[:-1])
    if not idx.size:
        return None
    i = int(idx[-1])
    y0, y1 = float(g[i]), float(g[i + 1])
    f = (level - y0) / (y1 - y0) if y1 != y0 else 0.0
    return float(t[i] + f * (t[i + 1] - t[i]))


def last_cross_down(t, y, level, t_before):
    """0.119：t_before（秒）之前 y 最後一次由上往下穿過 level 的時間（秒；平滑後找，線性內插）；沒有 → None
    （EQ1 Test ID 5：VBUS 過 R3150 −VDET typ → RSTn ↓ 的 reset delay）"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t.size != y.size or t_before is None:
        return None
    g = _smooth(t, y)
    k = int(np.searchsorted(t, t_before))
    if k < 2:
        return None
    below = g[:k] < level
    idx = np.flatnonzero(below[1:] & ~below[:-1])
    if not idx.size:
        return None
    i = int(idx[-1])
    y0, y1 = float(g[i]), float(g[i + 1])
    f = (level - y0) / (y1 - y0) if y1 != y0 else 0.0
    return float(t[i] + f * (t[i + 1] - t[i]))


def edge_time(t, y, t0, kind, min_dv=0.3):
    """0.119（12-11 使用者：「Reset rise/fall time 也要標記」）：RSTn 在 t0（秒）附近那一個邊的 rise（10→90 %）／fall（90→10 %）時間。
    高／低準位 = 轉態前／後各 30 % 時間窗的中位數；在 t0 附近找 90 %／10 % 交越（線性內插）。時間窗從 200 個取樣（至少 100 µs）
    開始，邊太慢（> 窗的 1/4）就放大再找。邊只跨不到 2 個取樣 → lt = True（取樣不夠細，只能說 ≤ 2 個取樣間隔）。
    → {"us", "dt_us", "lt", "v_lo", "v_hi", "t_a", "t_b"}（t_a／t_b：秒，fall = 90 %→10 %、rise = 10 %→90 %）；量不到 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t.size != y.size or t0 is None:
        return None
    k = int(np.searchsorted(t, t0))
    d = np.diff(t[max(0, k - 50):min(t.size, k + 50)])
    dt = float(np.median(d)) if d.size else 0.0
    if not dt > 0:
        return None
    win = max(200 * dt, 100e-6)
    for _ in range(8):
        a, z = int(np.searchsorted(t, t0 - win)), int(np.searchsorted(t, t0 + win))
        if z - a < 8:
            return None
        tt, yy = t[a:z], y[a:z]
        n3 = max(2, int(0.3 * tt.size))
        v_pre, v_post = float(np.median(yy[:n3])), float(np.median(yy[-n3:]))
        v_hi, v_lo = (v_pre, v_post) if kind == "fall" else (v_post, v_pre)
        if v_hi - v_lo < min_dv:
            return None
        l10, l90 = v_lo + 0.1 * (v_hi - v_lo), v_lo + 0.9 * (v_hi - v_lo)
        i0 = int(np.searchsorted(tt, t0))

        def cross(level, down, start, forward):
            """從 start 往前／往後找第一個跨過 level 的取樣對 → 內插時間"""
            rng = range(max(start, 1), tt.size) if forward else range(min(start, tt.size - 1), 0, -1)
            for i in rng:
                y0, y1 = yy[i - 1], yy[i]
                if (down and y0 >= level > y1) or (not down and y0 <= level < y1):
                    f = (level - y0) / (y1 - y0) if y1 != y0 else 0.0
                    return float(tt[i - 1] + f * (tt[i] - tt[i - 1])), i
            return None, None
        down = kind == "fall"
        first, second = (l90, l10) if down else (l10, l90)
        ta, ia = cross(first, down, i0, False)                 # 從 t0 往回找邊的起點（fall 90 %／rise 10 %）
        if ta is None:
            ta, ia = cross(first, down, i0, True)
        if ta is None:
            return None
        tb, _ib = cross(second, down, ia, True)                # 起點之後找終點
        if tb is None or tb < ta:
            return None
        edge = tb - ta
        if edge <= win / 4 or win >= 0.05:
            return {"us": edge * 1e6, "dt_us": dt * 1e6, "lt": edge < 2 * dt, "v_lo": v_lo, "v_hi": v_hi,
                    "t_a": ta, "t_b": tb}
        win *= 4
    return None


def rst_delay(t, y, level, t_ref, kind):
    """0.119：Reset IC delay（秒）= RSTn 轉態（t_ref：RSTn 邊 50 % 那一刻）− VBUS 最後一次過 level 的時間。
    fall（reset delay）：VBUS 往下過 level；允許 VBUS 晚一點點才過（兩台示波器時間對齊誤差，至多 3 個取樣或 20 µs）→ 算 0；
    rise（release delay）：VBUS 往上過 level，一定要在 RSTn ↑ 之前。找不到 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t_ref is None or level is None:
        return None
    if kind == "fall":
        k = int(np.searchsorted(t, t_ref))
        d = np.diff(t[max(0, k - 20):min(t.size, k + 20)])
        dt = float(np.median(d)) if d.size else 0.0
        tc = last_cross_down(t, y, level, t_ref + max(3 * dt, 20e-6))
        return None if tc is None else max(0.0, t_ref - tc)
    tc = last_cross_up(t, y, level, t_ref)
    return None if tc is None or tc > t_ref else t_ref - tc


def last_step_up(t, y, t_ref, look_s=0.2, lag_s=0.2e-3):
    """0.119（12-11「PJ2 reset 輸出不確定有無 release/reset delay」）：t_ref 之前 look_s 內，y 最後一次「往上跳一階」的時間。
    VIN 階梯往上時，讓 RSTn 放開的是最後那一階 → 最後一階 → RSTn ↑ 的時間才是 release delay
    （從門檻 typ 算會把等下一階的時間也算進去）。一階 = 50 µs 平滑後 lag_s 內上升超過雜訊 6 倍（至少 4 mV）、
    而且只持續一下下（< 3 × lag_s；連續爬升的斜坡不算階梯）。→ (時間 秒, 跳多少 V)；不是階梯／找不到 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 20 or t.size != y.size or t_ref is None:
        return None
    a, k = int(np.searchsorted(t, t_ref - look_s)), int(np.searchsorted(t, t_ref))
    if k - a < 20:
        return None
    tt = t[a:k]
    g = _smooth(tt, y[a:k])
    dt = float(np.median(np.diff(tt)))
    if not dt > 0:
        return None
    lag = max(2, int(round(lag_s / dt)))
    if g.size <= 3 * lag:
        return None
    dy = g[lag:] - g[:-lag]
    noise = 1.4826 * float(np.median(np.abs(dy - np.median(dy))))
    thr = max(6.0 * noise, 0.004)
    idx = np.flatnonzero(dy > thr)
    if not idx.size:
        return None
    last = int(idx[-1])
    j = last
    while j - 1 >= 0 and dy[j - 1] > thr:
        j -= 1
    if (last - j + 1) > 3 * lag or j == 0:                # 太長（斜坡）或一路從頭在升 → 不是階梯
        return None
    ipk = j + int(np.argmax(dy[j:last + 1]))
    return float(tt[min(ipk + lag // 2, tt.size - 1)]), float(dy[ipk])


def delay_txt(ms):
    """delay（ms）→ 「≈ 0 ms」（< 1 µs）／「20.3 µs」／「9.4 ms」"""
    if ms is None:
        return "—"
    ms = float(ms)
    if ms < 1e-3:
        return "≈ 0 ms"
    return f"{ms * 1e3:.3g} µs" if ms < 1.0 else f"{ms:.3g} ms"


def edge_mid(e):
    """edge_time 結果 → RSTn 邊 50 % 那一刻（秒）；沒有 → None"""
    return None if not e else 0.5 * (float(e["t_a"]) + float(e["t_b"]))


def edge_txt(e, kind):
    """edge_time 的結果 → 「fall time（90→10 %）0.85 µs」／「≤ 1 µs（取樣 0.5 µs，量不出來）」"""
    if not e:
        return ""
    lab = "fall time（90→10 %）" if kind == "fall" else "rise time（10→90 %）"

    def fmt(us):
        return f"{us / 1e3:.3g} ms" if us >= 1000 else f"{us:.3g} µs" if us >= 0.1 else f"{us * 1e3:.3g} ns"
    if e.get("lt"):
        return f"{lab} ≤ {fmt(2 * e['dt_us'])}（取樣 {fmt(e['dt_us'])}，量不出更細）"
    return f"{lab} {fmt(e['us'])}"


# ---------------------------------------------------------------- 0.140 RSTn VIH／VIL、VBUS → RSTn delay（每一次擷取）
def rstn_levels(t, y, vih, vil):
    """0.140（12-16「測試RSTn 時,VIH/VIL 也要報告說明」）：RSTn 的 H／L 準位（50 µs 平滑後；> (VIH＋VIL)/2 算 H 段、其餘 L 段，
    每段至少 3 點才算）→ {"h_v": H 段中位數, "h_min": H 段 1 % 分位, "l_v": L 段中位數, "l_max": L 段 99 % 分位,
    "h_ok": h_v ≥ VIH, "l_ok": l_v ≤ VIL}（沒有那一段的鍵 = None）；資料不夠 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t.size != y.size or vih is None or vil is None:
        return None
    g = _smooth(t, y)
    mid = 0.5 * (float(vih) + float(vil))
    hi = g > mid
    out = {"h_v": None, "h_min": None, "l_v": None, "l_max": None, "h_ok": None, "l_ok": None}
    if int(hi.sum()) >= 3:
        out["h_v"], out["h_min"] = _r(float(np.median(g[hi]))), _r(float(np.percentile(g[hi], 1)))
        out["h_ok"] = bool(out["h_v"] >= float(vih))
    if int((~hi).sum()) >= 3:
        out["l_v"], out["l_max"] = _r(float(np.median(g[~hi]))), _r(float(np.percentile(g[~hi], 99)))
        out["l_ok"] = bool(out["l_v"] <= float(vil))
    return out


def rstn_trans(t, y, vih, vil):
    """0.140：RSTn 第一次拉 low（低於 VIL）／拉 high（高於 VIH）的時間，同 trips 的找法（遲滯）＋ 那個邊的 10–90 % 時間與 50 % 那一刻。
    → {"was_high", "fall_ms", "rise_ms", "fall_edge", "rise_edge", "fall_mid", "rise_mid"（秒）}；資料不夠 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.size < 10 or t.size != y.size or vih is None or vil is None:
        return None
    g = _smooth(t, y)
    was_high, i_f, i_r = _hl_idx(t, g, float(vih), float(vil))
    out = {"was_high": was_high}
    for k, i in (("fall", i_f), ("rise", i_r)):
        if i is None:
            continue
        out[f"{k}_ms"] = _r(float(t[i]) * 1e3)
        try:
            e = edge_time(t, y, float(t[i]), k)
        except Exception:  # noqa: BLE001
            e = None
        if e:
            out[f"{k}_edge"] = {"us": round(e["us"], 4), "dt_us": round(e["dt_us"], 4), "lt": bool(e["lt"])}
            out[f"{k}_mid"] = edge_mid(e)
    return out


# ---------------------------------------------------------------- 0.116 MP5519 實測點（spec 對比表用）
# 12-10 使用者：「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」→ 輔 6104B 的 VIN／VBUS／BUSPG（＋ 0.171 起 VSTR）在同一台、
# 同一條時間軸，MP5519 的 e-fuse（開啟延遲 t_TPOR、VBUS soft-start t_DVDT）、BUSPG（VDET／VFBB 門檻）、PLP 接手（VBUS_REG）
# 都看得到，不受主／輔對不對齊影響。
PLP_OFF_V = 0.3          # 畫面一開始 VIN、VBUS 都 < 0.3 V → 冷開機
PLP_UVLO_V = 2.5         # VIN 過 MP5519 VIN UVLO ↑ typ（MODE 接 GND：2.4／2.5／2.6 V）當 e-fuse 開啟延遲起點
PLP_UNDER_S = 5e-3       # PLP 接手瞬間 VBUS 最低：BUSPG ↓ 後 5 ms 內
PLP_SETTLE_S = 2e-3      # PLP 接手穩壓：BUSPG ↓ 後 2 ms 起（先過接手瞬間的下衝）
PLP_LEVEL_S = 1e-3       # 穩壓準位 = 起點後 1 ms 的中位數
PLP_OUT_V = 0.15         # VBUS 離開穩壓準位 ±0.15 V = 穩壓結束（往下 = PLP 放完、往上 = VIN 接回）
PLP_PRE_S = 10e-3        # VIN 開始掉之前 10 ms 的 VIN（＋ VSTR）中位數；負載功率 0.171 起由 capture 用 N6705 讀回（設計 hold-up 用）
PLP_FLAT_V = 0.01        # BUSPG 轉態前 0.5 ms VBUS 變化 < 10 mV → VBUS 早就穩了（BUSPG 晚放開，不是門檻點）
PLP_NEAR_V = 0.05        # 0.122：BUSPG ↑ 前 VBUS 已經在「那一刻的 VBUS」± max(0.05 V, 3 %) 內待了 PLP_LATE_S 以上
PLP_NEAR_F = 0.03        #        → VBUS 早就到頂，BUSPG 是延遲後才放開（12-11 實機 PJ2：上電 BUSPG 都在 VBUS 到頂後 ~3 ms 才 ↑）
PLP_LATE_S = 0.5e-3
PLP_VIN_MORE_V = 0.05    # 0.122：BUSPG ↑ 之後 VIN 還會再往上 > max(0.05 V, 2 %)（慢斜坡／階梯往上）→ 那一刻還在爬，是門檻點
PLP_VIN_MORE_F = 0.02
PLP_AT_S = 5e-6          # BUSPG 轉態那一刻的 VBUS／VIN = 前後 5 µs 原始點的中位數（50 µs 平滑在轉折處會偏）
PLP_AHEAD_S = 20e-3      # VBUS 到 90 % 之後 20 ms 內 VIN 還在往上 → VIN 慢斜坡（不是 soft-start）


def plp_events(t, vin, vbus, pg=None, vstr=None, uvlo_v=PLP_UVLO_V, high_v=PG_HIGH_V, uvlo_span=(2.4, 2.6), vstr_full=None):
    """輔示波器 VIN／VBUS（＋BUSPG、VSTR）→ MP5519 相關實測點；t 相對觸發（秒）。畫面內有發生的才有鍵：
      on：冷開機（一開始 VIN、VBUS 都 < 0.3 V）→ tpor_ms（VIN 過 uvlo_v ↑ → VBUS 到 VIN 的 10 %）、uvlo_cross_ms
          （VIN 從 uvlo_span 下限爬到上限花多久；階梯、慢斜坡很久 → 不知道 e-fuse 在哪一刻開始算，t_TPOR 不能比）、
          dvdt_ms（VBUS 10 → 90 %）、vin_settled（VBUS 開始上升時 VIN 已經到位 → dvdt 是 e-fuse soft-start 不是 VIN 斜坡）
      pg_rise：BUSPG 從 L 第一次拉高那一刻的 VBUS、VIN、ms、settled（VBUS 早就穩了才拉高 → 不是門檻點）
      pg_fall：BUSPG 從 H 第一次拉低那一刻的 VBUS、VIN、ms；接手 5 ms 內 VBUS 最低（vbus_min）；PLP 接手穩壓 reg
               （BUSPG ↓ 後 2 ms 起 1 ms 中位數）、plp_ms（BUSPG ↓ → VBUS 離開穩壓 ±0.15 V）、plp_end
               （"down" PLP 放完、"up" VIN 接回（VBUS 往上離開穩壓或 BUSPG 先回 H）、"end" 畫面結束還在穩壓）
      pg_back：pg_fall 之後 BUSPG 拉回 H 那一刻的 VBUS、VIN、ms、settled
      pre：一開始 VIN 在準位（≥ 1 V）→ VIN 開始掉之前 10 ms 的 VIN（＋ VSTR）中位數。
           0.171：IBUS 不量了 → 負載功率 p_w 由 capture 用 N6705 VIN 通道讀回補上（這裡不算）
      0.171 VSTR（有給才有）：on 加 vstr_end（畫面最後）、chg_ms（VIN 過 uvlo_v → VSTR 到 vstr_full（STRPG ↑）；畫面內有到才有）；
           pg_fall 加 vstr_at（BUSPG ↓ 那一刻）、vstr_end（PLP 結束那一刻：PLP 放完／VIN 接回／畫面結束）、vstr_min（這段最低）
    資料不夠 → None"""
    t = np.asarray(t, float)
    n = t.size
    if n < 20 or np.asarray(vin).size != n or np.asarray(vbus).size != n:
        return None
    v, b = _smooth(t, vin), _smooth(t, vbus)
    st = _smooth(t, vstr, BO_VSTR_SMOOTH_S) if vstr is not None and np.asarray(vstr).size == n else None
    head = max(3, n // 50)
    out = {}
    v0, b0 = float(np.median(v[:head])), float(np.median(b[:head]))
    if v0 < PLP_OFF_V and b0 < PLP_OFF_V:
        up = np.flatnonzero(v >= uvlo_v)
        if up.size:
            k_u = int(up[0])
            k10 = np.flatnonzero(b[k_u:] >= 0.1 * np.maximum(v[k_u:], uvlo_v))
            if k10.size:
                i10 = k_u + int(k10[0])
                k90 = np.flatnonzero(b[i10:] >= 0.9 * v[i10:])
                on = {"t_ms": _r(t[k_u] * 1e3), "tpor_ms": _r((t[i10] - t[k_u]) * 1e3)}
                a_, b_ = np.flatnonzero(v >= uvlo_span[0]), np.flatnonzero(v >= uvlo_span[1])
                if a_.size and b_.size:
                    on["uvlo_cross_ms"] = _r((t[int(b_[0])] - t[int(a_[0])]) * 1e3, 4)
                if k90.size:
                    i90 = i10 + int(k90[0])
                    on["dvdt_ms"] = _r((t[i90] - t[i10]) * 1e3)
                    on["vin"] = _r(v[i90])
                    # VIN 要已經到位：VBUS 上升期間 VIN 變化 ≤ 3 %，而且之後 20 ms 內 VIN 不再往上（慢斜坡 → VBUS 只是跟著 VIN）
                    ahead = float(np.max(v[i90:max(i90 + 1, int(np.searchsorted(t, t[i90] + PLP_AHEAD_S)))]))
                    on["vin_settled"] = bool(abs(float(v[i90]) - float(v[i10])) <= 0.03 * max(float(v[i90]), 0.1)
                                             and float(v[i90]) >= 0.97 * ahead)
                if st is not None:
                    on["vstr_end"] = _r(np.median(st[-max(3, n // 50):]))
                    if vstr_full:
                        full = np.flatnonzero(st[k_u:] >= float(vstr_full))
                        if full.size:
                            on["chg_ms"] = _r((t[k_u + int(full[0])] - t[k_u]) * 1e3)
                out["on"] = on
    if v0 >= 1.0:
        drop = np.flatnonzero(v < 0.97 * v0)
        if drop.size:
            a, z = 0, int(np.searchsorted(t, t[int(drop[0])] - 0.2e-3))
            a = max(a, int(np.searchsorted(t, t[z] - PLP_PRE_S))) if z > 0 else 0
            if z - a >= 5:
                pre = {"vin": _r(np.median(v[a:z]))}
                if st is not None:
                    pre["vstr"] = _r(np.median(st[a:z]))
                out["pre"] = pre
    if pg is None or np.asarray(pg).size != n:
        return out
    g = _smooth(t, pg)
    hi = g > high_v
    need = _run_n(t)

    rb, rv = np.asarray(vbus, float), np.asarray(vin, float)

    def raw(y, ys, i):
        a, z = int(np.searchsorted(t, t[i] - PLP_AT_S)), int(np.searchsorted(t, t[i] + PLP_AT_S, side="right"))
        return float(np.median(y[a:z])) if z - a >= 3 else float(ys[i])

    def vin_more(i):
        """BUSPG 轉態之後 VIN 還會再往上（慢斜坡、階梯往上）→ True"""
        rest = v[i:]
        if rest.size < 5:
            return False
        end = float(np.median(rest[-max(3, rest.size // 5):]))
        return end - float(v[i]) > max(PLP_VIN_MORE_V, PLP_VIN_MORE_F * abs(float(v[i])))

    def late(i):
        """BUSPG 轉態前 VBUS 已經在那一刻的值附近待了 PLP_LATE_S 以上 → True（VBUS 早就到頂，BUSPG 是延遲後才放開）"""
        near = max(PLP_NEAR_V, PLP_NEAR_F * abs(float(b[i])))
        out_ = np.flatnonzero(np.abs(b[:i] - float(b[i])) > near)
        t_in = t[int(out_[-1]) + 1] if out_.size else t[0]
        return bool(t[i] - t_in >= PLP_LATE_S)

    def at(i):
        # 0.122（12-11 實機 PJ2 Test ID 10 Case 6 100 %：BUSPG ↑ 時 VBUS 3.311 V 被標「release ⚠ 偏高」——
        #   BUSPG 在 VBUS 到頂後 ~3 ms 才 ↑，那一刻 VBUS 只是 ≈ VIN，不是門檻；原本「0.5 ms 內變化 < 10 mV」被 VBUS 小爬升騙過，
        #   慢斜坡／階梯反而會被誤判成穩了）→ VBUS 早就在附近（late）而且之後 VIN 不再往上，才當「不是門檻點」
        k = int(np.searchsorted(t, t[i] - 0.5e-3))
        flat = bool(i - k >= 3 and abs(float(b[i]) - float(b[k])) < PLP_FLAT_V)
        return {"ms": _r(t[i] * 1e3), "vbus": _r(raw(rb, b, i)), "vin": _r(raw(rv, v, i)),
                "settled": bool((flat or late(i)) and not vin_more(i))}
    was_high = bool(hi[:head].mean() > 0.5)
    i_r0 = None if was_high else _first_run(hi, 0, need)
    if i_r0 is not None:
        out["pg_rise"] = at(i_r0)
    i_f = _first_run(~hi, 0 if was_high else i_r0, need) if (was_high or i_r0 is not None) else None
    if i_f is None:
        return out
    f = at(i_f)
    f.pop("settled", None)
    j5 = max(i_f + 1, int(np.searchsorted(t, t[i_f] + PLP_UNDER_S)))
    f["vbus_min"] = _r(np.min(b[i_f:j5]))
    i_back = _first_run(hi, i_f, need)
    s0 = int(np.searchsorted(t, t[i_f] + PLP_SETTLE_S))
    s1 = int(np.searchsorted(t, t[i_f] + PLP_SETTLE_S + PLP_LEVEL_S))
    if s1 - s0 >= 3 and s1 < n and (i_back is None or i_back > s1):
        lvl = float(np.median(b[s0:s1]))
        f["reg"] = _r(lvl)
        off = np.flatnonzero(np.abs(b[s1:] - lvl) > PLP_OUT_V)
        ends = [(s1 + int(off[0]), "up" if b[s1 + int(off[0])] > lvl else "down")] if off.size else []
        if i_back is not None:                   # BUSPG 先回 H = VBUS 已經回到 release 以上（VIN 接回）
            ends.append((i_back, "up"))
        i_e, why = min(ends) if ends else (n - 1, "end")
        f["plp_ms"], f["plp_end"] = _r((t[i_e] - t[i_f]) * 1e3), why
        if st is not None:
            f["vstr_end"] = _r(st[i_e])
            f["vstr_min"] = _r(np.min(st[i_f:i_e + 1]))
    if st is not None:
        f["vstr_at"] = _r(st[i_f])
    out["pg_fall"] = f
    if i_back is not None:
        out["pg_back"] = at(i_back)
    return out
