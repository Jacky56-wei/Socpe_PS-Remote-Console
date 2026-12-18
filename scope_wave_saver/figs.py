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


COMBO_COLORS = {"VIN": "#E0457B", "VBUS": "#8250DF", "BUSPG": "#3BB273", "VSTR": "#1B7C83", "PWRDIS": "#1B1F24", "CORE": "#0E9BD8",
                "DDRVPP": "#BC4C00", "GPIO": "#9A6700", "DDRIO": "#0077B3", "PHYIO": "#6E40C9", "NFIO": "#1A7F37",
                "NFCORE": "#CF222E", "RSTn": "#F2A100", "IBUS": "#57606A"}     # IBUS：0.171 以前的舊資料
# 0.171（12-18 輔 C4 改量 VSTR，28–31 V）：合併圖跟其他 rail 同一個電壓軸會被切掉／把其他 rail 壓扁 → 跟電流一樣放下面小圖
SEP_V = {"VSTR"}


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
    · 每條線的名稱標在右邊、上下錯開＋引線，不再擠成一團；電流（A，舊資料的 IBUS）另放下面小圖
    · 0.171：VSTR（PLP 儲能 28–31 V）也放下面小圖（自己的電壓軸），上面的電壓軸照 ARB 最高電壓不變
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
    sep = lambda m, ch, nm: (units.get(m) or {}).get(ch, "V") == "A" or nm in SEP_V   # noqa: E731
    has_a = any(sep(m, ch, nm) for m, ch, nm in rows)
    sub_u = sorted({(units.get(m) or {}).get(ch, "V") for m, ch, nm in rows if sep(m, ch, nm)})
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
        if sep(m, ch, nm) and axi is not None:
            axi.plot(t * k, y, lw=0.6 if u == "A" else 0.9, color=col, alpha=0.6 if u == "A" else 0.9)
            axi.text(0.995, 0.92, f"{nm} ({u})", transform=axi.transAxes, ha="right", va="top", fontsize=7, color=col)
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
        axi.set_ylabel("／".join(sub_u) or "A", fontsize=8)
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


RST_COLOR = "#BC4C00"
RST_WIN_MIN_S = 0.3e-3                          # Reset 觸發放大圖：轉態前「VBUS 開始垮／過門檻」到轉態的時間，最少 0.3 ms
RST_WIN_MAX_S = {"fall": 0.05, "rise": 0.5}     # 最多（拉 low 50 ms：PLP 垮掉很快；拉 high 0.5 s：階梯慢慢爬）


def _rst_window(t, y, t0, v0, kind, thr=None, plat=None):
    """Reset 觸發放大圖的時間窗 (x0, x1)（秒）：
    fall：往前找 VBUS 開始垮的那一刻（最後一次還在 v0 與「垮之前的準位 plat（PLP 穩壓 VBUS_REG min）」之間 95 % 以上）
          → 前留 3 倍、後留 2 倍；沒有 plat → 用轉態前 200 ms 內的最高點
    rise：往前找 VBUS 最後一次往上穿過門檻 typ（thr）→ 前留 1.6 倍、後留 0.5 倍；找不到 → 前後幾 ms"""
    from . import wavecheck as WC
    t, y = np.asarray(t, float), np.asarray(y, float)
    span = None
    if kind == "fall":
        a = int(np.searchsorted(t, t0 - 0.2))
        k = int(np.searchsorted(t, t0))
        if k - a > 10:
            seg = y[a:k]
            top = float(plat) if plat is not None and float(plat) > v0 + 0.05 else float(np.percentile(seg, 99))
            if top - v0 > 0.05:
                idx = np.flatnonzero(seg >= v0 + 0.95 * (top - v0))
                if idx.size:
                    span = t0 - float(t[a + int(idx[-1])])
        span = min(max(span if span else 2e-3, RST_WIN_MIN_S), RST_WIN_MAX_S["fall"])
        return t0 - 3.0 * span, t0 + 2.0 * span
    tc = WC.last_cross_up(t, y, thr, t0) if thr is not None else None
    span = (t0 - tc) if tc is not None and t0 > tc else None
    span = min(max(span if span else 5e-3, RST_WIN_MIN_S), RST_WIN_MAX_S["rise"])
    return t0 - 1.6 * span, t0 + 0.5 * span


def _wunits(text):
    """顯示寬度：全形（中日韓、全形標點）算 2，其他算 1"""
    return sum(2 if ord(ch) >= 0x2E80 else 1 for ch in str(text))


def _wrap_units(text, maxu=100, indent="　　"):
    """結論文字換行：先在「；」斷開（後面的段縮排），太長再在「，」／空白斷，最後才硬斷"""
    segs = str(text).split("；")
    out = []
    for i, seg in enumerate(segs):
        cur = (indent if i else "") + seg
        while _wunits(cur) > maxu:
            cut, w = 0, 0
            for j, ch in enumerate(cur):
                w += 2 if ord(ch) >= 0x2E80 else 1
                if w > maxu:
                    break
                if ch in "，、 →":
                    cut = j + 1
            if cut <= len(indent):
                cut = max(j, len(indent) + 1)
            out.append(cur[:cut].rstrip())
            cur = indent + cur[cut:].lstrip()
        out.append(cur)
    return out


def _rst_conclusion(kinds, sp):
    """Reset 觸發放大圖上方的結論（12-11 使用者：「圖上方要結論：VBus-reset 觸發說明」）→ (行清單, 全部 OK)。
    kinds = [(kind, t0, v0, vin0, delay_ms, edge[, step])]；edge = wavecheck.edge_time（RSTn rise／fall time）或 None；
    step = (最後一階 → RSTn ↑ ms, 跳多少 V)（PJ2 VIN 階梯）或 None"""
    from . import designref as DR
    from . import wavecheck as WC
    nm = sp.get("names") or {}
    ic = nm.get("rst_ic") or "Reset IC"
    ic = ic.replace("（", " ").rstrip("）") if ic.endswith("）") else f"{ic} 看 VBUS"   # RT5147 AVIN 接 VBUS／R3150 看 VBUS
    lines, all_ok = [], True
    for item in kinds:
        kind, _t0, v0, vin0, d_ms, edge = item[:6]
        step = item[6] if len(item) > 6 else None
        spec = sp["rst_fall"] if kind == "fall" else sp["rst_rise"]
        lo, ty, hi = (None if x is None else float(x) for x in spec)
        if kind == "fall":
            ok = DR.in_spec(v0, (lo, ty, hi)) == "in"
            short = nm.get("rst_fall_s") or "拉 low 門檻"
            rng = f"{lo:g}–{hi:g} V" if lo is not None and hi is not None else f"typ {ty:g} V"
            txt = f"RSTn ↓ 拉 low：VBUS {v0:.3f} V，{'在' if ok else '不在'} {short} {rng} {'內 ✓' if ok else '範圍內 ⚠'}"
            if d_ms is not None and ty is not None:                      # reset（detect）delay（EQ1 CR 沒上件；PJ2 不確定）
                txt += f"；reset delay：VBUS 過 {ty:g} V → RSTn ↓ {WC.delay_txt(d_ms)}（{sp.get('rst_det_note') or DR.EQ1_RST_DET_NOTE}）"
            if vin0 is not None:
                txt += f"；當時 VIN {vin0:.3f} V"
                if hi is not None and vin0 > hi:
                    txt += "（高於門檻 → 觸發點是 VBUS：PLP 撐住 VBUS，放完才 reset）"
        else:
            ok = lo is None or v0 >= lo
            short = nm.get("rst_rise_s") or "拉 high 門檻"
            txt = f"RSTn ↑ 拉 high：VBUS {v0:.3f} V，{'已過' if ok else '還沒到'} {short} min {lo:g} V {'✓' if ok else '⚠'}" \
                if lo is not None else f"RSTn ↑ 拉 high：VBUS {v0:.3f} V"
            if d_ms is not None and sp.get("rst_delay_ms"):
                lim = sp.get("rst_delay_lim")
                txt += f"；release delay：VBUS 過 {ty:g} V → RSTn ↑ {d_ms:.1f} ms（設計 {float(sp['rst_delay_ms']):g} ms"
                if lim and lim[0] is not None and lim[2] is not None:
                    dok = lim[0] <= d_ms <= lim[2]
                    ok = ok and dok
                    txt += f"，{lim[0]:g}–{lim[2]:g} ms {'內 ✓' if dok else '外 ⚠'}"
                txt += "）"
            elif step is not None:                                       # PJ2 階梯：最後一階 → RSTn ↑（只記錄）
                txt += (f"；release delay：VBUS 最後一階（+{step[1]:.3f} V）→ RSTn ↑ {step[0]:.3g} ms"
                        f"（{sp.get('rst_rel_note') or '只記錄'}）")
            elif d_ms is not None and ty is not None:                    # PJ2：不確定有沒有 release delay → 只記錄
                txt += (f"；release delay：VBUS 過 {ty:g} V → RSTn ↑ {d_ms:.3g} ms"
                        f"（{sp.get('rst_rel_note') or '只記錄'}；VIN 階梯時含等下一階的時間）")
        if edge:                                                         # 12-11「Reset rise/fall time 也要標記」
            txt += f"；RSTn {WC.edge_txt(edge, kind)}"
        all_ok = all_ok and ok
        lines += _wrap_units(txt)
    head = f"結論：Reset 跟著 VBUS 觸發（{ic}）" + ("，觸發電壓都在設計範圍內" if all_ok else "，有超出設計範圍 ⚠（只記錄，不判 FAIL）")
    return _wrap_units(head) + lines, all_ok


RST_SRC_DEF = "示波器存下的波形 CSV"


def _edge_panel(ax, rw, t0, kind, e):
    """右邊小格：RSTn 邊放大（取樣點＋10 %／90 % 準位＋↔ 時間）"""
    from . import wavecheck as WC
    t, y = np.asarray(rw[0], float), np.asarray(rw[1], float)
    span = max(e["t_b"] - e["t_a"], 2 * e["dt_us"] * 1e-6)
    x0, x1 = e["t_a"] - 2.5 * span - 3 * e["dt_us"] * 1e-6, e["t_b"] + 2.5 * span + 3 * e["dt_us"] * 1e-6
    k, u = _tscale(x1 - x0)
    sel = (t >= x0) & (t <= x1)
    if np.count_nonzero(sel) >= 2:
        tt, yy = _decimate(t[sel], y[sel], n=800)
        ax.plot((tt - t0) * k, yy, lw=1.0, color=RST_COLOR, marker="o" if tt.size <= 80 else None, ms=2.5)
    l10, l90 = e["v_lo"] + 0.1 * (e["v_hi"] - e["v_lo"]), e["v_lo"] + 0.9 * (e["v_hi"] - e["v_lo"])
    for lv, lab in ((l10, "10 %"), (l90, "90 %")):
        ax.axhline(lv, color="#9A6700", lw=0.6, ls="--")
        ax.text(1.0, lv, f"{lab} ", transform=ax.get_yaxis_transform(), ha="right", va="bottom", fontsize=6, color="#9A6700")
    xa, xb = (e["t_a"] - t0) * k, (e["t_b"] - t0) * k
    ax.axvline(xa, color="#8250DF", lw=0.6, ls=":")
    ax.axvline(xb, color="#8250DF", lw=0.6, ls=":")
    ym = 0.5 * (e["v_lo"] + e["v_hi"])
    ax.annotate("", xy=(xb, ym), xytext=(xa, ym), arrowprops={"arrowstyle": "<->", "color": "#8250DF", "lw": 0.9})
    ax.set_xlim((x0 - t0) * k, (x1 - t0) * k)
    ax.set_xlabel(f"時間 ({u})", fontsize=7)
    ax.tick_params(labelsize=6)
    ax.grid(alpha=0.25)
    txt = WC.edge_txt(e, kind)
    ax.set_title("RSTn " + txt.replace("（取樣", "\n（取樣").replace("time（", "time\n（", 1), fontsize=7.5, color="#8250DF")


def reset_zoom_png(named, trips, sp, path, title="", src=""):
    """0.119 Test ID 5 Reset 觸發放大圖（12-11 使用者：「會有 VBus reset 觸發電壓說明嗎」→「要」→「圖上方要結論：VBus-reset 觸發說明」
    →「EQ1 reset ic 有 release delay time／reset delay time，那段也要標記時間出來」→「Reset rise/fall time 也要標記」
    →「所以可以說明使用示波器 csv 畫出來」）：
      · 最上面：case 名稱、資料來源（示波器存下的波形 CSV，PC 繪圖，不是示波器實圖）、結論框
        （Reset 跟著 VBUS 觸發、每個轉態的 VBUS 值在不在 Reset IC 門檻內、delay、RSTn rise／fall time、當時 VIN；
        全部 OK 綠框、有超出橘框）
      · 下面 RSTn 每個轉態（↓ 拉 low、↑ 拉 high）一列（上下排）：
        左：VBUS（＋VIN 淡色）疊 RSTn（右軸），圓點標 RSTn 轉態那一刻的 VBUS（數值、當時 VIN）、Reset IC 門檻（色帶＋typ 虛線）；
            EQ1 另標 reset delay（VBUS 過 −VDET typ → RSTn ↓）、release delay（VBUS 過 +VDET typ → RSTn ↑）
        右：RSTn 邊放大，標 10 %／90 % 與 rise／fall time
    named {"VIN": (t, y), "VBUS": …, "RSTn": …}（t：秒，觸發 = 0）；trips = capture._trip_volts 的結果；
    sp = designref.plp_spec；src = 資料來源說明（哪一台示波器的哪個通道）。一列都畫不出來 → None"""
    from matplotlib.gridspec import GridSpec
    from . import designref as DR
    from . import wavecheck as WC
    vb_w = named.get("VBUS")
    rs = (trips or {}).get("RSTn") or {}
    if vb_w is None or not sp:
        return None
    tv, yv = np.asarray(vb_w[0], float), np.asarray(vb_w[1], float)
    rw = named.get("RSTn")
    kinds = []
    for kind in ("fall", "rise"):
        if rs.get(f"{kind}_ms") is None:
            continue
        t0 = float(rs[f"{kind}_ms"]) / 1e3
        v0 = rs.get(f"{kind}_vbus")
        v0 = float(v0) if v0 is not None else WC.level_at(tv, yv, t0)
        if v0 is None:
            continue
        vin0 = rs.get(f"{kind}_v")
        edge = WC.edge_time(rw[0], rw[1], t0, kind) if rw is not None else None       # RSTn rise／fall time
        tref = WC.edge_mid(edge) if edge else t0                             # delay 算到 RSTn 邊 50 %
        lv = sp[f"rst_{kind}"][1]
        dly = WC.rst_delay(tv, yv, float(lv), tref, kind) if lv is not None else None   # reset／release delay
        d_ms = None if dly is None else dly * 1e3
        step = None
        if kind == "rise" and not sp.get("rst_delay_ms"):                   # PJ2 階梯：最後一階 → RSTn ↑
            st = WC.last_step_up(tv, yv, tref)
            step = ((tref - st[0]) * 1e3, st[1]) if st and tref > st[0] else None
        kinds.append((kind, t0, float(v0), None if vin0 is None else float(vin0), d_ms, edge, step))
    if not kinds:
        return None
    nm = sp.get("names") or {}
    concl, all_ok = _rst_conclusion(kinds, sp)
    n = len(kinds)
    head_in = 0.5 + 0.2 * len(concl) + (0.22 if title else 0.0)      # 上方：case 名稱＋資料來源＋結論框
    h_in = head_in + 2.35 * n + 0.15
    fig = _fig(8.2, h_in)
    y_top = 1.0 - 0.08 / h_in
    if title:
        fig.text(0.01, y_top, title, fontsize=9, ha="left", va="top", color="#1F2328")
        y_top -= 0.24 / h_in
    fig.text(0.01, y_top, f"資料：{src or RST_SRC_DEF}，PC 繪圖（不是示波器實圖）", fontsize=7.5, ha="left", va="top",
             color="#57606A")
    y_top -= 0.22 / h_in
    fig.text(0.012, y_top - 0.04 / h_in, "\n".join(concl), fontsize=8.5, ha="left", va="top", linespacing=1.45,
             color="#1A7F37" if all_ok else "#9A3412",
             bbox={"facecolor": "#DAFBE1" if all_ok else "#FFF1E5", "edgecolor": "#1A7F37" if all_ok else "#BC4C00",
                   "boxstyle": "round,pad=0.45", "lw": 1.0})
    gs = GridSpec(n, 2, figure=fig, width_ratios=[3.0, 1.05], left=0.075, right=0.985,
                  top=1.0 - (head_in + 0.28) / h_in, bottom=0.55 / h_in, hspace=0.62 if n > 1 else 0.2, wspace=0.42)
    for row, (kind, t0, v0, vin0, d_ms, edge, step) in enumerate(kinds):
        ax = fig.add_subplot(gs[row, 0])
        spec = sp["rst_fall"] if kind == "fall" else sp["rst_rise"]
        lo, ty, hi = (None if x is None else float(x) for x in spec)
        sname = nm.get("rst_fall" if kind == "fall" else "rst_rise") or ("Reset H→L" if kind == "fall" else "Reset L→H")
        plat = (sp.get("reg") or (None,))[0] if kind == "fall" else None     # 垮之前是 PLP 穩壓（VBUS_REG）
        x0, x1 = _rst_window(tv, yv, t0, v0, kind, thr=ty, plat=plat)
        if step is None and d_ms is not None:                                # 時間窗包住「過門檻 → 轉態」整段
            x0 = min(x0, t0 - d_ms / 1e3 * 1.3)
        k, u = _tscale(x1 - x0)
        for key, lw, al in (("VIN", 0.9, 0.55), ("VBUS", 1.5, 1.0)):
            w = named.get(key)
            if w is None:
                continue
            t, y = np.asarray(w[0], float), np.asarray(w[1], float)
            sel = (t >= x0) & (t <= x1)
            if np.count_nonzero(sel) < 2:
                continue
            tt, yy = _decimate(t[sel], y[sel])
            ax.plot((tt - t0) * k, yy, lw=lw, alpha=al, color=COMBO_COLORS.get(key, "#57606A"), label=key)
        rng = f"{lo:g}–{hi:g} V" if lo is not None and hi is not None else (f"typ {ty:g} V" if ty is not None else "")
        if lo is not None and hi is not None:                                # 門檻範圍放圖例（短名稱，圖例不要太寬）
            short = nm.get("rst_fall_s" if kind == "fall" else "rst_rise_s") or sname
            ax.axhspan(lo, hi, color="#9A6700", alpha=0.13, lw=0, label=f"{short} {rng}")
        if ty is not None:
            ax.axhline(ty, color="#9A6700", lw=0.7, ls="--")
        ok = (DR.in_spec(v0, (lo, ty, hi)) == "in") if kind == "fall" else (lo is None or v0 >= lo)
        ax.axvline(0, color=RST_COLOR, lw=0.8, ls="--")
        ax.plot([0], [v0], "o", ms=6, color="#CF222E" if not ok else "#1A7F37", zorder=5)
        lab = f"VBUS {v0:.3f} V" + (f"\n當時 VIN {vin0:.3f} V" if vin0 is not None else "")
        # 數值框放轉態後（右邊）：拉 low 放右上（VBUS 往下掉、上面空）、拉 high 放右下（VBUS 在上、RSTn 在下半）
        ax.annotate(lab, (0, v0), xytext=(10, 8 if kind == "fall" else -42), textcoords="offset points",
                    ha="left", fontsize=8, color="#0B5394",
                    bbox={"facecolor": "#FFFFFF", "alpha": 0.9, "edgecolor": "#9EC5E8", "pad": 2})
        arrow = "↓" if kind == "fall" else "↑"
        if step is not None:                                 # PJ2 階梯：最後一階 → RSTn ↑ 才是 release delay
            xs = -step[0] / 1e3 * k
            yarr = v0 - 0.35 * (v0 - (lo if lo is not None else v0 * 0.9))
            ax.axvline(xs, color="#8250DF", lw=0.7, ls=":")
            ax.annotate("", xy=(0, yarr), xytext=(xs, yarr), arrowprops={"arrowstyle": "<->", "color": "#8250DF", "lw": 0.9})
            stxt = f"最後一階 → RSTn ↑ {step[0]:.3g} ms\n（不確定有沒有 release delay，只記錄）"
            span_x = (x1 - x0) * k
            if abs(xs) < 0.12 * span_x:                      # 箭頭太短 → 字放左邊（不疊到右邊的數值框）
                ax.text(xs - 0.02 * span_x, yarr, stxt + " →", ha="right", va="center", fontsize=7, color="#8250DF",
                        bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
            else:
                ax.text(xs / 2, yarr, stxt, ha="center", va="top", fontsize=7, color="#8250DF",
                        bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
        elif d_ms is not None and ty is not None:            # VBUS 過 −VDET／+VDET（PJ2 AVIN UVLO／SYSMON）typ → RSTn
            xc = -d_ms / 1e3 * k
            ax.axvline(xc, color="#8250DF", lw=0.7, ls=":")
            ax.annotate("", xy=(0, ty), xytext=(xc, ty), arrowprops={"arrowstyle": "<->", "color": "#8250DF", "lw": 0.9})
            if kind == "rise" and sp.get("rst_delay_ms"):
                lim = sp.get("rst_delay_lim") or (None, None, None)
                dtxt = f"release delay {d_ms:.1f} ms\n（設計 {float(sp['rst_delay_ms']):g} ms" + (
                    f"，{lim[0]:g}–{lim[2]:g}）" if lim[0] is not None and lim[2] is not None else "）")
            elif kind == "rise":
                dtxt = f"release delay {d_ms:.3g} ms\n（不確定有沒有，只記錄）"
            elif sp.get("rst_delay_ms"):
                dtxt = f"reset delay {WC.delay_txt(d_ms)}\n（CR 沒上件）"
            else:
                dtxt = f"reset delay {WC.delay_txt(d_ms)}\n（不確定有沒有，只記錄）"
            span_x = (x1 - x0) * k
            if abs(xc) < 0.12 * span_x:                      # 箭頭太短（µs 級 delay 在 ms 軸上）→ 字放左邊、不疊在轉態點上
                ax.text(-0.03 * span_x, ty, dtxt + " →", ha="right", va="top", fontsize=7, color="#8250DF",
                        bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
            else:
                ax.text(xc / 2, ty, dtxt, ha="center", va="top", fontsize=7, color="#8250DF",
                        bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
        h, l_ = ax.get_legend_handles_labels()
        if rw is not None:
            t, y = np.asarray(rw[0], float), np.asarray(rw[1], float)
            sel = (t >= x0) & (t <= x1)
            if np.count_nonzero(sel) >= 2:
                ax2 = ax.twinx()
                tt, yy = _decimate(t[sel], y[sel])
                ax2.plot((tt - t0) * k, yy, lw=1.0, color=RST_COLOR, label="RSTn（右軸）")
                top = max(float(np.nanmax(yy)), 1.0)
                ax2.set_ylim(-0.1 * top, 2.6 * top)                         # RSTn 壓在下半部，不蓋住 VBUS 標示
                ax2.tick_params(labelsize=6, colors=RST_COLOR)
                ax2.set_ylabel("RSTn V", fontsize=7, color=RST_COLOR)
                h2, l2 = ax2.get_legend_handles_labels()
                h, l_ = h + h2, l_ + l2
        if h:                                                # 圖例：拉 low 放左下（VBUS 在上）、拉 high 放左上（VBUS 在下）
            ax.legend(h, l_, fontsize=6.5, loc="lower left" if kind == "fall" else "upper left", framealpha=0.85)
        ax.text(0, 1.0, f" RSTn {arrow}", transform=ax.get_xaxis_transform(), fontsize=7, va="top", color=RST_COLOR)
        ax.set_xlim((x0 - t0) * k, (x1 - t0) * k)
        ax.set_ylabel("V", fontsize=8)
        ax.set_xlabel(f"時間 ({u})　RSTn {arrow} = 0", fontsize=8)
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=7)
        ax.set_title(f"RSTn {'拉 low' if kind == 'fall' else '拉 high'}（{arrow}）放大：VBUS {v0:.3f} V {'✓' if ok else '⚠'}",
                     fontsize=9, color="#0B5394" if ok else "#CF222E")
        axe = fig.add_subplot(gs[row, 1])                                    # 右：RSTn 邊放大（rise／fall time）
        if edge and rw is not None:
            _edge_panel(axe, rw, t0, kind, edge)
        else:
            axe.axis("off")
            axe.text(0.5, 0.5, f"RSTn {'fall' if kind == 'fall' else 'rise'} time\n量不到", ha="center", va="center",
                     fontsize=8, color="#57606A", transform=axe.transAxes)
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
