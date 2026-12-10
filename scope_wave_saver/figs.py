# -*- coding: utf-8 -*-
"""每次擷取的報告圖（2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）。

  · arb_png  ：這個 ARB case 下載到 N6705 的波形（arbtpl.preview，跟 ② 預覽同一條）→ <序號>_ARB波形.png
  · wave_png ：兩台示波器這次擷取的各通道波形（PC 用存下來的資料畫，一通道一列、共用時間軸）→ <序號>_波形.png
  · combined_png：主＋輔全部通道疊在同一張圖（12-04 使用者：「波形就要以 master＋slave 一起」）→ <序號>_波形_合併.png
用 matplotlib Figure（不用 pyplot）→ 可以在擷取的背景執行緒畫。
"""
from __future__ import annotations

import numpy as np

COLORS = ("#F2C744", "#E0457B", "#0E9BD8", "#3BB273", "#8250DF", "#BC4C00", "#0077B3", "#CF222E")
MAX_PTS = 4000


def _fig(w_in, h_in, dpi=90):
    from matplotlib.figure import Figure
    from .mplfont import setup
    setup()
    return Figure(figsize=(w_in, h_in), dpi=dpi, facecolor="#FFFFFF")


def _decimate(t, y, n=MAX_PTS):
    """min/max 抽點（保留突波），最多 n 點"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if len(t) <= n:
        return t, y
    k = int(np.ceil(len(t) / (n // 2)))
    m = (len(t) // k) * k
    tt = t[:m].reshape(-1, k)
    yy = y[:m].reshape(-1, k)
    i_mn, i_mx = yy.argmin(1), yy.argmax(1)
    r = np.arange(len(yy))
    first = np.minimum(i_mn, i_mx)
    second = np.maximum(i_mn, i_mx)
    t2 = np.column_stack([tt[r, first], tt[r, second]]).ravel()
    y2 = np.column_stack([yy[r, first], yy[r, second]]).ravel()
    return t2, y2


def arb_png(cfg, path, title=""):
    """ARB case 波形（N6705 下載的那一條；t = 0 → *TRG）"""
    from . import arbtpl as T
    tt, vv = T.preview(cfg)
    fig = _fig(9.0, 2.2)
    ax = fig.add_subplot(111)
    ax.plot([x * 1e3 for x in tt], vv, color="#0E9BD8", lw=1.6, drawstyle="default")
    ax.set_xlabel("時間 (ms)　t = 0 → *TRG", fontsize=8)
    ax.set_ylabel("V", fontsize=8)
    ax.set_title(title, fontsize=9, loc="left")
    ax.grid(alpha=0.3)
    ax.tick_params(labelsize=7)
    fig.subplots_adjust(left=0.07, right=0.99, top=0.86, bottom=0.22)
    fig.savefig(path)
    return path


def pm_text(v, unit):
    if v is None:
        return "—"
    if unit == "s":
        return f"{v * 1e6:.3g} µs" if abs(v) < 1e-3 else f"{v * 1e3:.4g} ms"
    return f"{v:.4g} {unit}"


def wave_png(waves, chans, units, slave, master, path, title="", pm=None):
    """兩台各通道波形：一通道一列（輔在上、主在下），共用時間軸（ms，觸發 = 0）
    waves {(model, ch): (t, y)}；chans {model: [(ch, name)]}；units {model: {ch: "A"}}
    pm {(model, ch): [「P1 Mean 0.84 V」…]}（12-05「抓波形時以上 P 都要顯示一起抓」→ 標在該通道右上）"""
    rows = [(m, ch, nm) for m in (slave, master) for ch, nm in chans.get(m, []) if (m, ch) in waves]
    if not rows:
        return None
    fig = _fig(9.0, 0.62 * len(rows) + 0.7)
    axs = fig.subplots(len(rows), 1, sharex=True)
    axs = np.atleast_1d(axs)
    for i, (ax, (m, ch, nm)) in enumerate(zip(axs, rows)):
        t, y = _decimate(*waves[(m, ch)])
        u = (units.get(m) or {}).get(ch, "V")
        ax.plot(t * 1e3, y, lw=0.9, color=COLORS[(ch - 1) % len(COLORS)])
        ax.axvline(0, color="#9A6700", lw=0.6, ls="--")
        role = "輔" if m == slave else "主"
        ax.text(0.003, 0.82, f"{role} {m} C{ch} {nm} ({u})", transform=ax.transAxes, fontsize=7, va="top",
                bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
        txt = "　".join((pm or {}).get((m, ch)) or [])
        if txt:
            ax.text(0.997, 0.82, txt, transform=ax.transAxes, fontsize=7, va="top", ha="right", color="#0B5394",
                    bbox={"facecolor": "#FFFFFF", "alpha": 0.85, "edgecolor": "#9EC5E8", "pad": 1.5})
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=6)
        if i == 0 or m != rows[i - 1][0]:
            ax.set_facecolor("#F7FBFD" if m == slave else "#FFFFFF")
    axs[-1].set_xlabel("時間 (ms)　觸發 = 0", fontsize=8)
    if title:
        fig.suptitle(title, fontsize=9, x=0.01, ha="left")
    fig.subplots_adjust(left=0.06, right=0.99, top=1 - 0.35 / (0.62 * len(rows) + 0.7), bottom=0.5 / (0.62 * len(rows) + 0.7),
                        hspace=0.08)
    fig.savefig(path)
    return path


COMBO_COLORS = {"VIN": "#E0457B", "VBUS": "#8250DF", "BUSPG": "#3BB273", "IBUS": "#57606A", "PWRDIS": "#1B1F24", "CORE": "#0E9BD8",
                "DDRVPP": "#BC4C00", "GPIO": "#9A6700", "DDRIO": "#0077B3", "PHYIO": "#6E40C9", "NFIO": "#1A7F37",
                "NFCORE": "#CF222E", "RSTn": "#F2A100"}


def _spread(ys, lo, hi, gap):
    """標籤 y 位置：照原本高低排、彼此至少隔 gap、不超出 lo～hi（12-04 使用者：「label 全在一起看不出來」）"""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = [0.0] * len(ys)
    prev = lo - gap
    for i in order:
        prev = max(ys[i], prev + gap)
        out[i] = prev
    over = prev - hi
    if over > 0:                                         # 頂到上面 → 整串往下推，再由上往下保持間距
        nxt = hi + gap
        for i in reversed(order):
            nxt = min(out[i], nxt - gap)
            out[i] = nxt
    return out


def combined_png(waves, chans, units, slave, master, path, title="", xlim=None, ylim=None):
    """主＋輔全部通道疊在同一張（同人工報告的 Power On 圖）：同一時間軸（觸發 = 0）。
    12-04 使用者：「刻度一樣有錯位」「並非每張圖都一樣位置」「label 要調整好位置」→
    · xlim（s）／ylim（V）由呼叫端給整輪固定值，每張圖刻度、位置都一樣（沒給才依資料）
    · 每條線的名稱標在右邊、上下錯開＋引線，不再擠成一團；電流（A）另放下面小圖
    畫面超過 2 s → 時間用 s，否則 ms。"""
    rows = [(m, ch, nm) for m in (slave, master) for ch, nm in chans.get(m, []) if (m, ch) in waves]
    if not rows:
        return None
    if xlim:
        x0, x1 = float(xlim[0]), float(xlim[1])
    else:
        x0 = min(float(np.min(waves[(m, ch)][0])) for m, ch, _ in rows)
        x1 = max(float(np.max(waves[(m, ch)][0])) for m, ch, _ in rows)
    k, unit = (1.0, "s") if (x1 - x0) > 2.0 else (1e3, "ms")
    has_a = any((units.get(m) or {}).get(ch, "V") == "A" for m, ch, _ in rows)
    fig = _fig(9.0, 4.6)
    if has_a:
        gs = fig.add_gridspec(2, 1, height_ratios=[4, 1], hspace=0.08)
        ax, axi = fig.add_subplot(gs[0]), None
        axi = fig.add_subplot(gs[1], sharex=ax)
    else:
        ax, axi = fig.add_subplot(111), None
    labs = []
    for i, (m, ch, nm) in enumerate(rows):
        t, y = waves[(m, ch)]
        t, y = np.asarray(t, float), np.asarray(y, float)
        sel = (t >= x0) & (t <= x1)
        if not np.any(sel):
            continue
        t, y = _decimate(t[sel], y[sel])
        u = (units.get(m) or {}).get(ch, "V")
        col = COMBO_COLORS.get(nm, COLORS[i % len(COLORS)])
        if u == "A" and axi is not None:
            axi.plot(t * k, y, lw=0.6, color=col, alpha=0.6)
            axi.text(0.995, 0.92, f"{nm} (A)", transform=axi.transAxes, ha="right", va="top", fontsize=7, color=col)
        else:
            ax.plot(t * k, y, lw=1.0, color=col)
            n = max(1, len(y) // 20)
            labs.append((f"{nm}（{'輔' if m == slave else '主'}）", col, float(t[-1] * k), float(np.median(y[-n:]))))
    ax.set_xlim(x0 * k, x1 * k)
    if ylim:
        ax.set_ylim(float(ylim[0]), float(ylim[1]))
    for a in (ax, axi):
        if a is None:
            continue
        a.axvline(0, color="#9A6700", lw=0.6, ls="--")
        a.grid(alpha=0.25)
        a.tick_params(labelsize=7)
    ax.set_ylabel("V", fontsize=8)
    if axi is not None:
        axi.set_ylabel("A", fontsize=8)
        axi.set_xlabel(f"時間 ({unit})　觸發 = 0", fontsize=8)
        for lb in ax.get_xticklabels():
            lb.set_visible(False)
    else:
        ax.set_xlabel(f"時間 ({unit})　觸發 = 0", fontsize=8)
    if labs:
        lo, hi = ax.get_ylim()
        ys = _spread([min(max(y, lo), hi) for *_a, y in labs], lo, hi, (hi - lo) * 0.075)
        for (txt, col, xe, ye), yl in zip(labs, ys):
            ax.annotate(txt, xy=(xe, min(max(ye, lo), hi)), xycoords="data",
                        xytext=(1.012, (yl - lo) / (hi - lo)), textcoords="axes fraction",
                        fontsize=6.8, color=col, va="center", ha="left", annotation_clip=False,
                        arrowprops=dict(arrowstyle="-", color=col, lw=0.5, alpha=0.7, shrinkA=0, shrinkB=0))
    if title:
        ax.set_title(title, fontsize=9, loc="left")
    fig.subplots_adjust(left=0.07, right=0.84, top=0.92, bottom=0.11)
    fig.savefig(path)
    return path


def tail_means(waves, chans, frac=0.25):
    """各通道波形最後 frac 段的平均（Test Result 表的電壓；畫面最後一段 = 上電後的穩定值）→ {名稱: 值}"""
    out = {}
    for m, lst in chans.items():
        for ch, nm in lst:
            w = waves.get((m, ch))
            if w is None or len(w[1]) < 4:
                continue
            y = np.asarray(w[1], float)
            n = max(1, int(len(y) * frac))
            from .lecroy import saturated
            if saturated(y):                           # 12-07：飽和讀值（整段 0x7FFF）不算 → 表格顯示「—」
                continue
            out[nm] = round(float(np.mean(y[-n:])), 4)
    return out


def _levels_by_crossing(y):
    """波形的 1 %／99 % 電位取中間值，找第一次交越 → (交越前中位數, 交越後中位數)；沒交越 → None"""
    lo, hi = float(np.percentile(y, 1)), float(np.percentile(y, 99))
    if hi - lo <= 0:
        return None
    mid = 0.5 * (lo + hi)
    s0 = float(np.median(y[:max(2, len(y) // 1000)])) > mid
    hit = np.flatnonzero((y > mid) != s0)
    if not hit.size or hit[0] < 2 or hit[0] > len(y) - 2:
        return None
    i = int(hit[0])
    return float(np.median(y[:i])), float(np.median(y[i:]))


def slew_rate(t, y, edge=0.05, min_dv=0.3, full=None):
    """12-07：VIN slew rate。前 5 %／後 5 % 的中位數當起點／終點電壓，10 %→90 % 交越時間 → V/ms。
    full = 這次 ARB 的電壓擺幅（V）：畫面內的變化不到 70 % → 只看到一段 ramp，不算（斜率會對、10–90 % 時間會錯）。
    → {"VIN": V/ms, "t1090_ms", "v_from", "v_to"}；變化太小或交越點不在畫面內 → {"why": 原因}"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    n = len(y)
    if n < 20:
        return {"why": "點數太少"}
    k = max(2, int(n * edge))
    v0, v1 = float(np.median(y[:k])), float(np.median(y[-k:]))
    dv = v1 - v0
    if abs(dv) < min_dv or (full and abs(dv) < 0.7 * abs(float(full))):
        # 12-08 實機（Ramp down t1 3.3 ms，輔 0.2 s/div 觸發點第 1 格）：VIN 在畫面左緣 22 ms 處就掉到 0，
        # 前 5 % 畫面（20 ms）大半已經是 0 V → 起點電壓抓成 0、算「變化只有 0 V」。→ 改用中間電位第一次交越切成前後兩段，
        # 各取中位數當起點／終點（前後各自的穩定段比 ramp 長就準）
        alt = _levels_by_crossing(y)
        if alt is not None and abs(alt[1] - alt[0]) > abs(dv):
            v0, v1 = alt
            dv = v1 - v0
    if abs(dv) < min_dv:
        return {"why": f"畫面內 VIN 變化只有 {dv:+.2f} V（沒有完整的上升／下降，T/div 可能要拉長）"}
    if full and abs(dv) < 0.7 * abs(float(full)):
        return {"why": f"畫面內 VIN 只變化 {dv:+.2f} V（這次 ARB 擺幅 {float(full):.2f} V）：只看到一段 ramp，T/div 要拉長"}
    a, b = v0 + 0.1 * dv, v0 + 0.9 * dv
    up = dv > 0
    i10 = np.argmax(y >= a) if up else np.argmax(y <= a)
    ok10 = (y[i10] >= a) if up else (y[i10] <= a)
    seg = y[i10:]
    i90r = np.argmax(seg >= b) if up else np.argmax(seg <= b)
    ok90 = (seg[i90r] >= b) if up else (seg[i90r] <= b)
    if not (ok10 and ok90) or i10 == 0:
        return {"why": "10 %／90 % 交越點不在畫面內（T/div 可能要拉長）"}
    t10, t90 = float(t[i10]), float(t[i10 + i90r])
    dt = t90 - t10
    if dt <= 0:
        return {"why": "10 %–90 % 時間為 0"}
    # 0.118（12-11 使用者：「Ramp 打出來跟量測有差異 正常嗎」「所以要取 0-100？」）：設定 t1 是 0→100 %，量的是 10–90 %
    # （起點／終點有雜訊、轉角圓，直接抓 0／100 % 不準）→ 照樣量 10–90 %，另給線性斜坡換算的 0–100 %（÷ 0.8）跟 t1 直接比
    return {"VIN": round(0.8 * dv / (dt * 1e3), 4), "t1090_ms": round(dt * 1e3, 4), "t0100_ms": round(dt * 1e3 / 0.8, 4),
            "v_from": round(v0, 4), "v_to": round(v1, 4), "t10_s": t10, "t90_s": t90}


def _tscale(span_s):
    """時間軸單位：(倍率, 單位)"""
    if span_s >= 2.0:
        return 1.0, "s"
    if span_s >= 2e-3:
        return 1e3, "ms"
    return 1e6, "µs"


def ramp_zoom_png(named, r, path, title="", down=False, vbus=None):
    """12-08 使用者：「ramp down 波形不完整，沒有完整 ramp down slew time（6104）」「VBUS 也要抓到放電 0 V 波形」→
    Ramp 的 VIN 放大圖（PC 用輔示波器存下來的資料畫；示波器畫面要包住 PLP／VBUS 放電，1.65 ms 的 ramp 只剩一條直線）：
      · 左：VIN 10 %–90 % 放大（前後各留 1 倍 10–90 % 時間），標 10 %／90 % 準位、交越時間、slew（V/ms）；VBUS 疊在一起
      · 右（只有 Ramp down）：VIN 掉到 0 → RSTn ↓（t = 0，PLP 撐住）→ VBUS 放電到 0 V 的整段，標三個時間點
    named {"VIN": (t, y), "VBUS": …, "RSTn": …}（t：秒，觸發 = 0）；r = capture._vin_slew 的結果；
    vbus = {"vbus_dis_ms", "vbus_end_v", "vbus_stuck"}。兩張都畫不出來 → None"""
    vin = named.get("VIN")
    has_slew = bool(r) and r.get("t10_s") is not None and r.get("t90_s") is not None and vin is not None
    has_dis = bool(down) and named.get("VBUS") is not None
    if not (has_slew or has_dis):
        return None
    n = int(has_slew) + int(has_dis)
    fig = _fig(9.0 if n == 2 else 6.0, 3.2)
    axs = fig.subplots(1, n, squeeze=False)[0]
    i = 0

    def plot(ax, nm, x0, x1, k, lw=1.2):
        w = named.get(nm)
        if w is None:
            return
        t, y = np.asarray(w[0], float), np.asarray(w[1], float)
        sel = (t >= x0) & (t <= x1)
        if np.count_nonzero(sel) < 2:
            return
        tt, yy = _decimate(t[sel], y[sel])
        ax.plot(tt * k, yy, lw=lw, color=COMBO_COLORS.get(nm, "#57606A"), label=nm)

    if has_slew:
        ax = axs[i]
        i += 1
        t10, t90 = float(r["t10_s"]), float(r["t90_s"])
        dt = abs(t90 - t10)
        x0, x1 = min(t10, t90) - max(dt, 1e-6), max(t10, t90) + max(dt, 1e-6)
        k, u = _tscale(x1 - x0)
        for nm in ("VBUS", "VIN"):
            plot(ax, nm, x0, x1, k)
        v0, v1 = float(r.get("v_from", 0.0)), float(r.get("v_to", 0.0))
        for frac, tx in ((0.1, t10), (0.9, t90)):
            lv = v0 + frac * (v1 - v0)
            ax.axhline(lv, color="#9A6700", lw=0.6, ls="--")
            ax.axvline(tx * k, color="#9A6700", lw=0.6, ls=":")
            ax.text(x0 * k, lv, f" {int(frac * 100)} % {lv:.2f} V", fontsize=7, va="bottom", color="#9A6700")
        ax.set_xlim(x0 * k, x1 * k)
        ax.set_xlabel(f"時間 ({u})　觸發 = 0", fontsize=8)
        ax.set_ylabel("V", fontsize=8)
        ax.set_title(f"VIN ramp 放大：slew {r['VIN']:+.3g} V/ms、10–90 % {r['t1090_ms']:.3g} ms（{v0:.2f} → {v1:.2f} V）",
                     fontsize=9, color="#0B5394")
    if has_dis:
        ax = axs[i]
        tv, yv = np.asarray(named["VBUS"][0], float), np.asarray(named["VBUS"][1], float)
        x1 = float(tv[-1])
        t_start = float(r["t10_s"]) if has_slew else float(tv[0])
        x0 = max(float(tv[0]), t_start - 0.1 * (x1 - t_start))
        k, u = _tscale(x1 - x0)
        for nm in ("RSTn", "VBUS", "VIN"):
            plot(ax, nm, x0, x1, k)
        ax.axvline(0, color="#F2A100", lw=0.8, ls="--")
        ax.text(0, ax.get_ylim()[1], " RSTn ↓", fontsize=7, va="top", color="#BC4C00")
        if has_slew:
            ax.axvline(float(r["t90_s"]) * k, color="#E0457B", lw=0.6, ls=":")
        notes = []
        if r and r.get("hold_ms") is not None:
            notes.append(f"VIN 0 V → RSTn ↓ {r['hold_ms']:.1f} ms")
        vb = vbus or {}
        if vb.get("vbus_dis_ms") is not None:
            td_ = float(vb["vbus_dis_ms"]) / 1e3
            ax.axvline(td_ * k, color="#8250DF", lw=0.8, ls="--")
            notes.append(f"RSTn ↓ → VBUS ≤ 0.2 V {vb['vbus_dis_ms']:.0f} ms")
        elif vb.get("vbus_end_v") is not None:
            notes.append(f"VBUS 畫面結束 {vb['vbus_end_v']:.2f} V" + ("（停住：主機板漏電）" if vb.get("vbus_stuck") else "（還在放電）"))
        if notes:
            ax.text(0.98, 0.97, "\n".join(notes), transform=ax.transAxes, ha="right", va="top", fontsize=8, color="#0B5394",
                    bbox={"facecolor": "#FFFFFF", "alpha": 0.9, "edgecolor": "#9EC5E8", "pad": 2})
        ax.set_xlim(x0 * k, x1 * k)
        ax.set_xlabel(f"時間 ({u})　觸發（RSTn ↓）= 0", fontsize=8)
        ax.set_title("Ramp down：VIN 0 V → RSTn ↓ → VBUS 放電", fontsize=9)
    for ax in axs:
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=7)
        ax.legend(fontsize=7, loc="lower left" if not down else "center right")
    if title:
        fig.suptitle(title, fontsize=9, x=0.01, ha="left")
    fig.subplots_adjust(left=0.07 if n == 2 else 0.1, right=0.98, top=0.82, bottom=0.17, wspace=0.18)
    fig.savefig(path)
    return path


def fall_time(t, y, min_dv=0.3):
    """12-09 使用者：「ramp down VIN／VBUS fall time（SS）也要抓一張圖跟數字」→ 下電 90 %→10 % 時間。
    起點／終點電壓同 slew_rate（前後 5 % 中位數，不夠再用中間電位交越切兩段）；終點是畫面結束的電壓
    （VBUS 停在主機板漏電的 0.9 V 也照實算到那裡）。→ {"fall_ms", "slew", "v_from", "v_to", "t90_s", "t10_s"}／{"why"}"""
    r = slew_rate(t, y, min_dv=min_dv)
    if r.get("why"):
        return {"why": r["why"]}
    if r["v_to"] >= r["v_from"]:
        return {"why": "不是下降（終點電壓比起點高）"}
    return {"fall_ms": r["t1090_ms"], "slew": r["VIN"], "v_from": r["v_from"], "v_to": r["v_to"],
            "t90_s": r["t10_s"], "t10_s": r["t90_s"]}       # 下降：先過 90 %（slew_rate 的 10 % 交越）再到 10 %


def fall_png(named, falls, path, title=""):
    """12-09：Ramp down 的 VIN／VBUS fall time 圖（PC 用輔示波器存下來的資料畫）：每個 rail 一格，
    放大到 90 %→10 %（前後各留 0.5 倍 fall time），標 90 %／10 % 準位、交越時間、fall time、slew。
    named {"VIN": (t, y), "VBUS": …}；falls {"VIN": fall_time(...), "VBUS": …}。一格都畫不出來 → None"""
    keys = [k for k in ("VIN", "VBUS") if named.get(k) is not None and (falls.get(k) or {}).get("fall_ms") is not None]
    if not keys:
        return None
    n = len(keys)
    fig = _fig(9.0 if n == 2 else 6.0, 3.2)
    axs = fig.subplots(1, n, squeeze=False)[0]
    for ax, nm in zip(axs, keys):
        r = falls[nm]
        t, y = np.asarray(named[nm][0], float), np.asarray(named[nm][1], float)
        t90, t10 = float(r["t90_s"]), float(r["t10_s"])
        dt = max(t10 - t90, 1e-6)
        x0, x1 = t90 - 0.5 * dt, t10 + 0.5 * dt
        k, u = _tscale(x1 - x0)
        sel = (t >= x0) & (t <= x1)
        if np.count_nonzero(sel) >= 2:
            tt, yy = _decimate(t[sel], y[sel])
            ax.plot(tt * k, yy, lw=1.2, color=COMBO_COLORS.get(nm, "#57606A"), label=nm)
        v0, v1 = float(r["v_from"]), float(r["v_to"])
        for frac, tx in ((0.9, t90), (0.1, t10)):
            lv = v1 + frac * (v0 - v1)
            ax.axhline(lv, color="#9A6700", lw=0.6, ls="--")
            ax.axvline(tx * k, color="#9A6700", lw=0.6, ls=":")
            ax.text(x0 * k, lv, f" {int(frac * 100)} % {lv:.2f} V", fontsize=7, va="bottom", color="#9A6700")
        ax.annotate("", xy=(t10 * k, v1 + 0.5 * (v0 - v1)), xytext=(t90 * k, v1 + 0.5 * (v0 - v1)),
                    arrowprops={"arrowstyle": "<->", "color": "#CF222E", "lw": 0.8})
        ax.set_xlim(x0 * k, x1 * k)
        ax.set_xlabel(f"時間 ({u})　觸發 = 0", fontsize=8)
        ax.set_ylabel("V", fontsize=8)
        ax.set_title(f"{nm} fall 90→10 %：{r['fall_ms']:.4g} ms、slew {r['slew']:+.3g} V/ms（{v0:.2f} → {v1:.2f} V）",
                     fontsize=9, color="#0B5394")
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=7)
        ax.legend(fontsize=7, loc="upper right")
    if title:
        fig.suptitle(title, fontsize=9, x=0.01, ha="left")
    fig.subplots_adjust(left=0.07 if n == 2 else 0.1, right=0.98, top=0.82, bottom=0.17, wspace=0.18)
    fig.savefig(path)
    return path
