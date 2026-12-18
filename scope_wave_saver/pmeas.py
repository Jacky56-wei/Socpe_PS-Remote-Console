# -*- coding: utf-8 -*-
"""量測 P1–P24（示波器 ⇄ 本機）。照 All in Test tool u2core/pmtable.py（parse / setup / readback / read / local）：

每列 {on, src1, src2, level, param}；param：MAX MIN MEAN PKPK RISE FALL WID FREQ DELAY DTLEV W_MEAN W_MAX W_MIN
  示波器：VBS app.Measure.Pn.View / ParamEngine / Source1 / Source2；DTLEV 再送 Operator.LevelType/PercentLevel/Slope；
          V×I（W_*）→ 數學通道 Fk = Product(前 CH, 後 CH)，Pn 量 Fk；最後 app.Measure.ClearSweeps；送完讀回比對
  上限（同 u2core/instruments.MEAS_MAX）：8208HD 示波器 P1–P12、HDO6104B P1–P8；超過的列只在 PC 端用同一筆波形計算
  （工具的做法：「P1–P12 由示波器量測並與程式計算比對，P13–P24 由程式計算」）
  每次存波形：讀 Pn.out.Result.Value（示波器值）＋ 本機值 → 差值 / 差異 %（容許 1 %，工具預設）
"""
from __future__ import annotations

import math
import re

import numpy as np

NP = 24
# 示波器上限（已核對）：
#   WaveRunner 8000HD datasheet：「Display up to 12 measurement parameters」「up to 12 math functions traces (F1-F12)」
#   HDO6104B datasheet（Autotest_tool DesignSpec_MD）：「Display up to 8 measurement parameters」「up to 8 math functions traces (F1-F8)」
#   = u2core/instruments.MEAS_MAX / MATH_MAX（6104B = 8；其他 12）
INST_MAX = {"8208HD": 12, "6104B": 8}
MATH_MAX = {"8208HD": 12, "6104B": 8}
# 兩台 datasheet 都列的參數（Maximum / Minimum / Mean / Peak-to-Peak / Rise / Fall / Width / Frequency / Delay / Δ Time@level；
# V×I 用 Math Product）。Autotest_tool 已在 WR8208HD 實機確認：Rise、Fall、Max、Min、Mean、PkPk、Delay；其餘依手冊（未實機確認）
SUPPORTED = {"8208HD": set(PARAMS_ALL := ["MAX", "MIN", "MEAN", "PKPK", "RISE", "FALL", "WID", "WIDN", "FREQ", "DELAY",
                                          "DTLEV", "W_MEAN", "W_MAX", "W_MIN"]),
             "6104B": set(PARAMS_ALL)}
HW_VERIFIED = {"8208HD": {"MAX", "MIN", "MEAN", "PKPK", "RISE", "FALL", "DELAY"}, "6104B": set()}
PARAMS = ["MAX", "MIN", "MEAN", "PKPK", "RISE", "FALL", "WID", "WIDN", "FREQ", "DELAY", "DTLEV", "W_MEAN", "W_MAX", "W_MIN"]
ENGINE = {"MAX": "Maximum", "MIN": "Minimum", "MEAN": "Mean", "PKPK": "PeakToPeak", "RISE": "Rise", "FALL": "Fall",
          "WID": "Width", "WIDN": "WidthNegative", "FREQ": "Frequency", "DELAY": "Delay", "DTLEV": "DeltaTimeAtLevel",
          "W_MEAN": "Mean", "W_MAX": "Maximum", "W_MIN": "Minimum"}
UNIT = {"MAX": "V", "MIN": "V", "MEAN": "V", "PKPK": "V", "FREQ": "Hz", "W_MEAN": "W", "W_MAX": "W", "W_MIN": "W"}
POWER = ("W_MEAN", "W_MAX", "W_MIN")
# 0.129（12-15 實機 Test ID 11：P7 width(VIN) 顯示 ---）：MAUI Remote Control and Automation Manual 的 PACU 參數表
# 「Width 50% positive slope WID」「Width 50% negative slope WIDN」→ Width 只量正脈衝；負脈衝（VIN OFF）要 WIDN。
# 手冊只給 PACU 代碼 → 設定用 PACU（不猜 ParamEngine 名稱），讀回 ParamEngine 接受下面幾種寫法
PACU_CODE = {"WIDN": "WIDN"}
ENGINE_ALIAS = {"WIDN": {"WIDTHNEGATIVE", "WIDTHN", "WIDN", "NEGATIVEWIDTH", "WIDTHNEG"}}
DEF_LEVEL = {"RISE": "10,90", "FALL": "90,10", "DTLEV": "90,90"}
TOL_PCT = 1.0
NONE = "—"
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SL = {"POS": "Pos", "RISE": "Pos", "UP": "Pos", "NEG": "Neg", "FALL": "Neg", "DOWN": "Neg", "BOTH": "Both", "EITHER": "Both"}


def inst_max(model):
    return INST_MAX.get(model, 12)


def default_rows(chs, n=NP):
    """沒設定過 → 每個通道 MAX，再每個通道 MIN（pmtable.default_fill，工具預設）；不足 n 列補空白"""
    rows = [{"on": True, "src1": c, "src2": NONE, "level": "", "param": p} for p in ("MAX", "MIN") for c in chs][:n]
    rows += [{"on": False, "src1": "C1", "src2": NONE, "level": "", "param": "MAX"} for _ in range(n - len(rows))]
    return rows


# 2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」
# 12 CH 編號（同 All in Test 12 CH 通道表）：8208HD C1–C8 = CH1–CH8，6104B C1–C4 = CH9–CH12
#   → CH1–CH11 = 主 C1–C8（CORE…RSTn）＋輔 C1–C3（VIN、VBUS、BUSPG）量 Mean；CH12（輔 C4：0.171 起 VSTR、Test ID 13 PWRDIS；
#     之前是 IBUS）不佔 P 欄（6104B P 欄已滿），平均照樣由 PC 從波形算（報告「各訊號平均」有 VSTR）
#   → CH9 VIN、CH10 VBUS 各量 Rise（10–90 %），再加 Δ Time VIN → VBUS（DeltaTimeAtLevel 90 %／90 %，
#      斜率 Both；跟 Rail 時序整理表 Δt 用同一個 90 % 門檻）
CH_BASE = {"8208HD": 0, "6104B": 8}
FIXED_MEAN_CH = range(1, 12)          # CH1–CH11
FIXED_RISE_CH = (9, 10)               # CH9 VIN、CH10 VBUS
FIXED_DT = (9, 10, "90,90")           # Δ Time：CH9 → CH10


# 2026-12-10 使用者：「測試 test id 11 要有 vin 的 on 波形時間 p」→ Test ID 11（Instant ON/OFF）多一列 CH9 VIN Width。
# 0.129（12-15 pattern 改 VIN → OFF t → 回到 VIN；實機 Width 顯示 ---）→ 改 Width−（WIDN，50 % 下降 → 上升）= VIN OFF 時間
# 0.135（12-15 使用者：「VIN-VBUS delta time 也有標嗎」「有多的 p 可以顯示嗎」）：VIN→VBUS 已是 6104B P6；
# BUSPG↑→RSTn↑ 跨兩台（BUSPG 在 6104B、RSTn 在 8208HD），一台的 P 只能量自己的通道 → 6104B 空的 P7 放 C3 BUSPG Delay：
# HDO6000 Operator's Manual「Delay：Measures time between trigger and first 50% crossing of specified signal…
# measure the propagation delay between two signals by triggering on one and determining delay of other」
# → Test ID 3／4／10 輔跟著主 RSTn 觸發（主 AUX OUT → 輔 EXT）→ P7 = BUSPG 第一個 50 % 穿越相對 RSTn 觸發的時間
#   （上電 BUSPG 比 RSTn 早拉高；觸發前的穿越示波器顯示正負號手冊沒寫，實機確認）。PC 的 BUSPG↑→RSTn↑ Δt（> 1 V）照算。
#   Test ID 5 階梯第一個穿越是 BUSPG ↓（不是 L→H）→ 不加
# 0.159（12-17 使用者：「noise on，可以把vin/vbus clk 呈現在示波器p 上嗎?」）：Test ID 7 → P7 VIN、P8 VBUS Frequency
# 同日「把vin vbus rise 拿來抓p vp-p」→ Test ID 7 的 P4／P5 不量 Rise（VIN 一直有電，沒有上升緣），改 VIN／VBUS Vp-p
TPL_RISE = {"SV7": "PKPK"}
# 同日「最後一個p 給BUSPG Vp-p」→ Test ID 7 的 P6 不量 VIN→VBUS Δ Time（沒有上升緣，一直是 ---），改 CH11 BUSPG Vp-p
TPL_DT = {"SV7": (11, "PKPK")}
TPL_EXTRA = {"SV7": [(9, "FREQ"), (10, "FREQ")], "SV11": [(9, "WIDN")], "SV3": [(11, "DELAY")], "SV4": [(11, "DELAY")], "SV10": [(11, "DELAY")]}


def fixed_rows(model, nch=None, tpl=None):
    """這台示波器固定要開的 P 列（12 CH 編號換成這台的 C 編號）：先 Mean，再 Rise，再 Δ Time；
    tpl 有給 → 再加這個 Test ID 的額外列（TPL_EXTRA，例 Test ID 11 VIN Width）；不在這台的通道跳過"""
    base = CH_BASE.get(model, 0)
    n = nch or {"8208HD": 8, "6104B": 4}.get(model, 8)
    loc = lambda g: g - base if 1 <= g - base <= n else None   # noqa: E731
    rows = [{"on": True, "src1": f"C{loc(g)}", "src2": NONE, "level": "", "param": "MEAN"}
            for g in FIXED_MEAN_CH if loc(g)]
    rows += [{"on": True, "src1": f"C{loc(g)}", "src2": NONE, "level": "", "param": TPL_RISE.get(tpl or "", "RISE")}
             for g in FIXED_RISE_CH if loc(g)]
    a, b, lv = FIXED_DT
    alt = TPL_DT.get(tpl or "")
    if alt:
        if loc(alt[0]):
            rows.append({"on": True, "src1": f"C{loc(alt[0])}", "src2": NONE, "level": "", "param": alt[1]})
    elif loc(a) and loc(b):
        rows.append({"on": True, "src1": f"C{loc(a)}", "src2": f"C{loc(b)}", "level": lv, "param": "DTLEV"})
    rows += [{"on": True, "src1": f"C{loc(g)}", "src2": NONE, "level": "", "param": prm}
             for g, prm in TPL_EXTRA.get(tpl or "", []) if loc(g)]
    return rows


GATE_MARGIN_DIV = 0.3     # 觸發點往穩定段多讓 0.3 格（避開觸發附近的轉態）
GATE_MIN_DIV = 0.5        # 穩態段至少 0.5 格才用 Gate
GATE_MARGIN_MIN_DIV = 0.1 # 不夠 0.5 格 → 讓開距離縮到 0.1 格
GATE_LAST_DIV = 0.3       # 還是不到 0.3 格 → 不設 Gate（整個畫面）
GATE_SPAN_DIV = 2.0       # 穩態段只取 2 格（12-07 實機：輔 6104B 觸發後 +250 ms BUSPG／IBUS（當時的 C4）又掉下來，取到右緣會被拉低）


def trig_div(tdiv, delay):
    """LeCroy：畫面左緣時間 = −5·T/div − Delay → 觸發點在第幾格（0–10）"""
    return 5.0 + float(delay) / float(tdiv)


def mean_gate(tdiv, delay, slope="POS", lead_s=0.0):
    """2026-12-07 使用者：「每個 case 抓的波形 P 都有問題，非 ARB 電壓」
    （VIN 90 % = 2.97 V 的 case，整個畫面平均含上電前 0 V → Mean 2.19 V）→ Mean 只算穩定段：
    使用者：「Mean 是穩態後的值」→ 上電（觸發 ↑）= 觸發點後 0.3 格起取 2 格；下電（觸發 ↓）= 觸發點前 0.3 格往前 2 格。
    → (示波器 Gate 起, 止（格）, PC 用的 (t0, t1) 秒，相對觸發)；觸發點太靠邊（剩不到 0.3 格）→ None（整個畫面）"""
    try:
        tdiv, delay = float(tdiv), float(delay)
    except (TypeError, ValueError):
        return None
    if tdiv <= 0:
        return None
    td = td_trig = trig_div(tdiv, delay)
    if not 0.0 <= td <= 10.0:
        # 0.160（12-17 實機：輔 1 ms/div、Delay −84 ms → 觸發點在第 −79 格，Gate 設到 −78.9 格，6104B Mean 全部量不到）
        return None
    if str(slope or "POS").upper().startswith("NEG") and lead_s:
        # 12-08 Ramp down：觸發（RSTn ↓）前 lead_s 秒 VIN 已經開始掉（t1 ＋ PLP 撐住）→ 下電前穩態要在那之前
        td -= float(lead_s) / tdiv
    if str(slope or "POS").upper().startswith("NEG"):
        g0, g1 = td - GATE_MARGIN_DIV - GATE_SPAN_DIV, td - GATE_MARGIN_DIV
    else:
        g0, g1 = td + GATE_MARGIN_DIV, td + GATE_MARGIN_DIV + GATE_SPAN_DIV
    g0, g1 = max(0.0, g0), min(10.0, g1)
    if g1 - g0 < GATE_MIN_DIV:
        # 12-08 實機（Test ID 10 輔 0.05 s/div、觸發點第 9 格）：觸發後只剩 0.7 格就放棄 Gate → 整個畫面平均，
        # VIN 3.3 V 平均成 0.45 V，「VIN 對 ARB」全部 FAIL。→ 剩 ≥ 0.5 格照用；不夠就把讓開的距離縮到 0.1 格再試
        if str(slope or "POS").upper().startswith("NEG"):
            g0, g1 = max(0.0, td - GATE_MARGIN_MIN_DIV - GATE_SPAN_DIV), td - GATE_MARGIN_MIN_DIV
        else:
            g0, g1 = td + GATE_MARGIN_MIN_DIV, min(10.0, td + GATE_MARGIN_MIN_DIV + GATE_SPAN_DIV)
        if g1 - g0 < GATE_LAST_DIV:
            return None
    return round(g0, 3), round(g1, 3), ((g0 - td_trig) * tdiv, (g1 - td_trig) * tdiv)


def window_gate(tdiv, delay, t0, t1):
    """指定時間窗（秒，相對觸發）→ 示波器 Gate（格）。12-10 Test ID 11：VIN ON 那段（觸發 RSTn ↓ 之前）。
    → (起格, 止格, (t0, t1))；窗太窄（< 0.02 格）或在畫面外 → None（整個畫面）"""
    try:
        tdiv, delay = float(tdiv), float(delay)
    except (TypeError, ValueError):
        return None
    if tdiv <= 0 or t1 <= t0:
        return None
    td = trig_div(tdiv, delay)
    g0, g1 = max(0.0, td + t0 / tdiv), min(10.0, td + t1 / tdiv)
    if g1 - g0 < 0.02:
        return None
    return round(g0, 3), round(g1, 3), ((g0 - td) * tdiv, (g1 - td) * tdiv)


def apply_gate(slots, gate):
    """Mean 列加上 Gate（gate = mean_gate() 的結果；None → 清掉、整個畫面）"""
    for sl in slots:
        if sl["param"] == "MEAN":
            sl["gate"] = (gate[0], gate[1]) if gate else None
            sl["tgate"] = gate[2] if gate else None
    return slots


FREQ_HYST = 0.22      # 0.159：50 % 穿越加 ±22 % 遲滯；沒有遲滯時 12-17 實測 1 kHz 120 mVpp ripple 會被底噪算成 417 kHz


def freq_of(t, y, hyst=FREQ_HYST):
    """波形頻率 Hz：中間準位加遲滯後的上升次數 ÷ 時間；不到 2 個上升 → None"""
    t, y = np.asarray(t, float), np.asarray(y, float)
    if len(y) < 4:
        return None
    lo, hi = float(y.min()), float(y.max())
    mid, b = (lo + hi) / 2.0, hyst * (hi - lo)
    if not b > 0:
        return None
    s = np.where(y > mid + b, 1, np.where(y < mid - b, -1, 0))
    i = np.nonzero(s)[0]
    up = i[1:][(s[i][:-1] == -1) & (s[i][1:] == 1)]
    return float((len(up) - 1) / (t[up[-1]] - t[up[0]])) if len(up) >= 2 and t[up[-1]] > t[up[0]] else None


def global_ch(model, ch):
    return CH_BASE.get(model, 0) + int(ch)


def ch_of(s):
    m = re.match(r"\s*C(\d+)", str(s or ""))
    return int(m.group(1)) if m else None


def level_parts(row):
    txt = str(row.get("level") or "").strip() or DEF_LEVEL.get(str(row.get("param") or "").upper(), "50,50")
    parts = [x for x in re.split(r"[,/ ]+", txt) if x]
    try:
        nums = [float(x.rstrip("%")) for x in parts[:2]]
        if len(nums) == 1:
            nums *= 2
        a, b = nums[:2]
    except (ValueError, IndexError):
        raise ValueError(f"準位 % 格式錯誤：{txt}（例 90,90 或 90,90,pos,neg）")
    sl = []
    for x in parts[2:4]:
        k = _SL.get(x.strip().upper())
        if k is None:
            raise ValueError(f"準位斜率 {x} 無法辨識（pos / neg / both）")
        sl.append(k)
    sl += [None] * (2 - len(sl))
    return a, b, sl[0], sl[1]


def parse(rows, model="8208HD", nch=8):
    """列 → 啟用的 P [{p, ch1, ch2, param, lv1, lv2, sl1, sl2, label, where, why}]
    where = "scope"（寫到示波器 Pn）/ "pc"（PC 用同一筆波形計算）；why = 為什麼改 PC 計算"""
    im = inst_max(model)
    fmax = MATH_MAX.get(model, 12)
    pairs = []
    out = []
    for i, r in enumerate(rows or [], 1):
        if i > NP or not r.get("on"):
            continue
        prm = str(r.get("param") or "").upper()
        if prm not in PARAMS:
            raise ValueError(f"P{i}：參數 {prm} 不支援")
        c1, c2 = ch_of(r.get("src1")), ch_of(r.get("src2"))
        if c1 is None or c1 > nch:
            raise ValueError(f"P{i}：前 CH {r.get('src1')} 不在 C1–C{nch}")
        if prm == "DTLEV" and c2 is None:
            raise ValueError(f"P{i}：DTLEV 需要後 CH")
        if prm in POWER and (c2 is None or c2 == c1):
            raise ValueError(f"P{i}：{prm}（V×I）前 CH 選電壓、後 CH 選電流")
        if c2 is not None and c2 > nch:
            raise ValueError(f"P{i}：後 CH C{c2} 不在 C1–C{nch}")
        lv1, lv2, s1, s2 = level_parts(r) if prm in ("RISE", "FALL", "DTLEV") else (50.0, 50.0, None, None)
        lab = f"P{i} {prm} C{c1}" + (f"→C{c2} {lv1:g}/{lv2:g}%" if prm == "DTLEV" else f"×C{c2}" if prm in POWER else
                                     f" {lv1:g}-{lv2:g}%" if prm in ("RISE", "FALL") else "")
        where, why = "scope", ""
        if i > im:
            where, why = "pc", f"{model} 示波器只有 P1–P{im}"
        elif prm not in SUPPORTED.get(model, set()):
            where, why = "pc", f"{model} 不支援 {prm}"
        elif prm in POWER:
            key = (c1, c2)
            if key not in pairs:
                if len(pairs) >= fmax:
                    where, why = "pc", f"{model} 數學通道只有 F1–F{fmax}"
                else:
                    pairs.append(key)
        out.append({"p": i, "ch1": c1, "ch2": c2 if prm in ("DTLEV",) + POWER else None, "param": prm,
                    "lv1": lv1, "lv2": lv2, "sl1": s1, "sl2": s2, "label": lab, "where": where, "why": why,
                    "hw_verified": prm in HW_VERIFIED.get(model, set())})
    return out


def warnings(slots):
    """寫入前的提醒（不送無效指令）：改 PC 計算的列、未實機確認的參數"""
    groups = {}
    for sl in slots:
        if sl["where"] == "pc" and sl.get("why"):
            groups.setdefault(sl["why"], []).append(sl["p"])
    w = [f"P{f'{ps[0]}–P{ps[-1]}' if len(ps) >= 3 and ps[-1] - ps[0] == len(ps) - 1 else ',P'.join(map(str, ps))}：{why} → PC 計算（不送示波器）"
         for why, ps in groups.items()]
    nv = sorted({sl["param"] for sl in slots if sl["where"] == "scope" and not sl.get("hw_verified")})
    if nv:
        w.append("未實機確認（依手冊，寫入後讀回比對）：" + "、".join(nv))
    return w


# ---------------------------------------------------------------- 本機計算（pmtable.local）
def _bt(y):
    """PC 用的 base／top：2 %／98 % 分位。0.129（12-15 實機 Test ID 11 OFF 10 ms 只佔畫面 2 %：2 % 分位落在邊緣上，
    VIN Rise PC 214 µs vs 示波器 35.65 µs）→ 一群（中點以下或以上）不到 5 % 的窄脈衝，改用兩群各自的中位數
    （接近示波器 top／base 直方圖取兩個最常見準位）"""
    lo, hi = float(np.percentile(y, 2)), float(np.percentile(y, 98))
    mn, mx = float(np.min(y)), float(np.max(y))
    if mx - mn <= 0:
        return lo, hi
    mid = 0.5 * (mn + mx)
    below = y < mid
    nb = int(np.count_nonzero(below))
    if 0 < nb < 0.05 * y.size or 0 < y.size - nb < 0.05 * y.size:
        return float(np.median(y[below])), float(np.median(y[~below]))
    return lo, hi


def _cross(t, y, lv, rising, start=0):
    if rising:
        idx = np.nonzero((y[start:-1] < lv) & (y[start + 1:] >= lv))[0]
    else:
        idx = np.nonzero((y[start:-1] > lv) & (y[start + 1:] <= lv))[0]
    if not len(idx):
        return None
    i = int(idx[0]) + start
    y0, y1 = y[i], y[i + 1]
    return float(t[i] + (lv - y0) * (t[i + 1] - t[i]) / (y1 - y0)) if y1 != y0 else float(t[i])


def _rising(y):
    n = max(3, len(y) // 20)
    return float(np.mean(y[-n:])) >= float(np.mean(y[:n]))


def local(sl, waves):
    """waves: {ch: (t, y)} → 數值 / None"""
    w1 = waves.get(sl["ch1"])
    if w1 is None:
        return None
    t, y = np.asarray(w1[0], float), np.asarray(w1[1], float)
    if len(y) < 3:
        return None
    p = sl["param"]
    if p in POWER:
        w2 = waves.get(sl.get("ch2"))
        if w2 is None:
            return None
        t2, y2 = np.asarray(w2[0], float), np.asarray(w2[1], float)
        if len(t2) != len(t) or not np.allclose(t2, t):
            y2 = np.interp(t, t2, y2)
        pw = y * y2
        return float({"W_MEAN": pw.mean, "W_MAX": pw.max, "W_MIN": pw.min}[p]())
    if p == "MAX":
        return float(y.max())
    if p == "MIN":
        return float(y.min())
    if p == "MEAN":
        tg = sl.get("tgate")                       # 12-07：跟示波器 Gate 同一段（相對觸發的秒數）
        if tg:
            m = (t >= tg[0]) & (t <= tg[1])
            if m.sum() >= 3:
                return float(y[m].mean())
        return float(y.mean())
    if p == "PKPK":
        return float(y.max() - y.min())
    lo, hi = _bt(y)
    if hi - lo <= 0:
        return None

    def lvl(pct, b=None):
        bb = b or (lo, hi)
        return bb[0] + (bb[1] - bb[0]) * pct / 100.0
    if p in ("RISE", "FALL"):
        a, b = sorted((sl["lv1"], sl["lv2"]))
        up = p == "RISE"
        ta = _cross(t, y, lvl(a if up else b), up)
        if ta is None:
            return None
        tb = _cross(t, y, lvl(b if up else a), up, max(0, int(np.searchsorted(t, ta)) - 1))
        return None if tb is None else tb - ta
    if p in ("WID", "WIDN"):
        # WID = 正脈衝（50 % 上升 → 下降）；WIDN = 負脈衝（50 % 下降 → 上升，0.129 Test ID 11 VIN OFF），同 MAUI 手冊
        up = p == "WID"
        ta = _cross(t, y, lvl(50), up)
        if ta is None:
            return None
        tb = _cross(t, y, lvl(50), not up, max(0, int(np.searchsorted(t, ta)) - 1))
        return None if tb is None else tb - ta
    if p == "FREQ":
        return freq_of(t, y)
    if p == "DELAY":
        # 0.135：MAUI 手冊「觸發 → 第一個 50 % 穿越」→ 往上、往下取先到的那個（以前只找頭尾比較出來的方向，
        # Test ID 10 BUSPG 先拉高又被 UVLO 拉低、頭尾都 L → 方向猜錯會量到後面的 ↓）
        c = [x for x in (_cross(t, y, lvl(50), True), _cross(t, y, lvl(50), False)) if x is not None]
        return min(c) if c else None
    if p == "DTLEV":
        w2 = waves.get(sl["ch2"])
        if w2 is None:
            return None
        t2, y2 = np.asarray(w2[0], float), np.asarray(w2[1], float)
        d1 = _rising(y) if sl.get("sl1") in (None, "Both") else sl["sl1"] == "Pos"
        d2 = _rising(y2) if sl.get("sl2") in (None, "Both") else sl["sl2"] == "Pos"
        ta = _cross(t, y, lvl(sl["lv1"]), d1)
        tb = _cross(t2, y2, lvl(sl["lv2"], b=_bt(y2)), d2)
        return None if ta is None or tb is None else tb - ta
    return None


# ---------------------------------------------------------------- 示波器（pmtable.setup / readback / read）
def dtlev_ops(sl):
    op = {}
    for n, (lv, s_) in enumerate(((sl["lv1"], sl.get("sl1")), (sl["lv2"], sl.get("sl2"))), 1):
        op[f"LevelType{n}"] = "Percent"
        op[f"PercentLevel{n}"] = f"{float(lv):g}"
        op[f"Slope{n}"] = s_ or "Both"
    return op


def math_map(slots, im):
    out = {}
    for sl in slots or []:
        if sl["param"] in POWER and sl["p"] <= im:
            key = (sl["ch1"], sl["ch2"])
            if key not in out:
                out[key] = f"F{len(out) + 1}"
    return out


def setup_cmds(slots, im):
    """→ [VBS 指令]（示波器 P1–P{im}；超過上限的列不送）"""
    cmds = []
    slots = [sl for sl in slots if sl.get("where", "scope") == "scope"]
    on = {sl["p"]: sl for sl in slots if sl["p"] <= im}
    fm = math_map(slots, im)
    for (c1, c2), fk in fm.items():
        cmds += [f"VBS 'app.Math.{fk}.MathMode = \"OneOperator\"'", f"VBS 'app.Math.{fk}.Operator1 = \"Product\"'",
                 f"VBS 'app.Math.{fk}.Source1 = \"C{c1}\"'", f"VBS 'app.Math.{fk}.Source2 = \"C{c2}\"'",
                 f"VBS 'app.Math.{fk}.View = True'"]
    cmds.append("VBS 'app.Measure.ShowMeasure = True'")
    cmds.append("VBS 'app.Measure.StatsOn = True'")         # 12-05：每個 P 下面顯示統計（mean／min／max／sdev／num）
    for i in range(1, im + 1):
        sl = on.get(i)
        cmds.append(f"VBS 'app.Measure.P{i}.View = {'True' if sl else 'False'}'")
        if not sl:
            continue
        if sl["param"] in PACU_CODE:                         # 0.129：手冊只有 PACU 代碼（WIDN）
            cmds.append(f"PACU {i},{PACU_CODE[sl['param']]},C{sl['ch1']}")
        else:
            cmds.append(f'VBS \'app.Measure.P{i}.ParamEngine = "{ENGINE[sl["param"]]}"\'')
        if sl["param"] in POWER:
            cmds.append(f'VBS \'app.Measure.P{i}.Source1 = "{fm[(sl["ch1"], sl["ch2"])]}"\'')
            continue
        cmds.append(f'VBS \'app.Measure.P{i}.Source1 = "C{sl["ch1"]}"\'')
        g0, g1 = sl.get("gate") or (0.0, 10.0)               # 12-07：Mean 只算穩定段（Gate，水平格 0–10）；其他參數整個畫面
        cmds.append(f"VBS 'app.Measure.P{i}.GateStart = {g0:.4g}'")
        cmds.append(f"VBS 'app.Measure.P{i}.GateStop = {g1:.4g}'")
        if sl.get("ch2"):
            cmds.append(f'VBS \'app.Measure.P{i}.Source2 = "C{sl["ch2"]}"\'')
        if sl["param"] == "DTLEV":
            for k, v in dtlev_ops(sl).items():
                vv = f'"{v}"' if k.startswith(("LevelType", "Slope")) else v
                cmds.append(f"VBS 'app.Measure.P{i}.Operator.{k} = {vv}'")
    cmds.append("VBS 'app.Measure.ClearSweeps'")
    return cmds


def setup(write, query, slots, im, log=print):
    for w_ in warnings(slots):
        if log:
            log("⚠ " + w_)
    slots_sc = [sl for sl in slots if sl.get("where", "scope") == "scope"]
    for c in setup_cmds(slots_sc, im):
        write(c)
    bad = readback(query, slots_sc, im) if query else []
    if log:
        n_sc = len(slots_sc)
        log(f"量測 P：示波器 {n_sc} 個（上限 P1–P{im}）、PC 計算 {len(slots) - n_sc} 個"
            + (f"；⚠ 讀回不符：{'；'.join(bad)}" if bad else "；讀回一致"))
    return bad


def _vq(query, expr):
    r = str(query(f"VBS? 'return={expr}'")).strip()
    return (r[3:].strip() if r.upper().startswith("VBS") else r).strip('"')


def readback(query, slots, im):
    bad = []
    fm = math_map(slots, im)
    for (c1, c2), fk in fm.items():
        try:
            for k, v in (("Operator1", "Product"), ("Source1", f"C{c1}"), ("Source2", f"C{c2}")):
                got = _vq(query, f"app.Math.{fk}.{k}")
                if got.upper() != v.upper():
                    bad.append(f"{fk} {k}：要 {v} / 示波器 {got or '?'}")
        except Exception as e:  # noqa: BLE001
            bad.append(f"{fk} 讀回失敗：{e}")
    for sl in slots:
        i = sl["p"]
        if i > im:
            continue
        try:
            want = {"ParamEngine": ENGINE[sl["param"]], "Source1": f"C{sl['ch1']}"}
            if sl["param"] in POWER:
                want["Source1"] = fm[(sl["ch1"], sl["ch2"])]
            elif sl.get("ch2"):
                want["Source2"] = f"C{sl['ch2']}"
            if sl["param"] == "DTLEV":
                want.update({f"Operator.{k}": v for k, v in dtlev_ops(sl).items()})
            for k, v in want.items():
                got = _vq(query, f"app.Measure.P{i}.{k}")
                a = _NUM.search(got) if k.startswith("Operator.Percent") else None
                ok = (abs(float(a.group()) - float(v)) < 1e-6) if a else got.upper() == str(v).upper()
                if k == "ParamEngine" and sl["param"] in ENGINE_ALIAS:
                    ok = got.upper() in ENGINE_ALIAS[sl["param"]]
                if not ok:
                    bad.append(f"P{i} {k}：要 {v} / 示波器 {got or '?'}")
        except Exception as e:  # noqa: BLE001
            bad.append(f"P{i} 讀回失敗：{e}")
    return bad


def read(query, slots, im):
    """→ {p: 示波器值 / None}"""
    out = {}
    for sl in slots:
        if sl["p"] > im or sl.get("where") == "pc":
            out[sl["p"]] = None
            continue
        try:
            r = str(query(f"VBS? 'return=app.Measure.P{sl['p']}.out.Result.Value'"))
            r = r[4:] if r.upper().startswith("VBS ") else r
            m = _NUM.search(r)
            v = float(m.group()) if m else None
            if v is not None and (not math.isfinite(v) or abs(v) > 1e30):
                v = None
            out[sl["p"]] = v
        except Exception:  # noqa: BLE001
            out[sl["p"]] = None
    return out


_REV = {v.upper(): k for k, v in ENGINE.items() if k not in POWER}
_REV.update({a: k for k, al in ENGINE_ALIAS.items() for a in al})


def read_setup(query, model):
    """讀回示波器 P1–P{上限} → 列 [{on, src1, src2, level, param, engine}]（pmtable.read_setup；P 上限之後補空白列）"""
    im = inst_max(model)
    rows = []
    for i in range(1, im + 1):
        try:
            view = _vq(query, f"app.Measure.P{i}.View").lower() in ("-1", "1", "true")
            eng = _vq(query, f"app.Measure.P{i}.ParamEngine")
            prm = _REV.get(eng.upper())
            s1 = _vq(query, f"app.Measure.P{i}.Source1")
            row = {"on": bool(view and prm), "src1": s1 if re.match(r"C\d", s1) else "C1", "src2": NONE,
                   "level": "", "param": prm or "MAX", "engine": eng}
            if prm == "DTLEV":
                s2 = _vq(query, f"app.Measure.P{i}.Source2")
                row["src2"] = s2 if re.match(r"C\d", s2) else NONE
                lv = [_NUM.search(_vq(query, f"app.Measure.P{i}.Operator.PercentLevel{n}")) for n in (1, 2)]
                if all(lv):
                    row["level"] = ",".join(f"{float(m.group()):g}" for m in lv)
            if re.match(r"F\d", s1) and prm in ("MEAN", "MAX", "MIN"):
                op = _vq(query, f"app.Math.{s1}.Operator1")
                a, b = _vq(query, f"app.Math.{s1}.Source1"), _vq(query, f"app.Math.{s1}.Source2")
                if op.upper() == "PRODUCT" and re.match(r"C\d", a) and re.match(r"C\d", b):
                    row.update(on=bool(view), src1=a, src2=b, param="W_" + prm)
            rows.append(row)
        except Exception:  # noqa: BLE001
            rows.append({"on": False, "src1": "C1", "src2": NONE, "level": "", "param": "MAX", "engine": "?"})
    return rows


def judge(local_v, inst_v, tol=TOL_PCT):
    if local_v is None or inst_v is None:
        return None, None, None
    d = local_v - inst_v
    pct = abs(d) / abs(inst_v) * 100.0 if inst_v else (0.0 if d == 0 else float("inf"))
    return d, pct, pct <= tol


def measure(slots, waves, inst=None, tol=TOL_PCT):
    rows = []
    for sl in slots or []:
        lv, iv = local(sl, waves), (inst or {}).get(sl["p"])
        d, pct, ok = judge(lv, iv, tol)
        rows.append({"p": sl["p"], "label": sl["label"], "param": sl["param"], "unit": UNIT.get(sl["param"], "s"),
                     "where": sl["where"], "scope": iv, "pc": lv, "diff": d, "pct": pct,
                     "ok": "" if ok is None else ("一致" if ok else "不一致")})
    return rows
