# -*- coding: utf-8 -*-
"""Test ID 7 · Noise on VIN（0.144，2026-12-16 使用者：「也把 noise on test id 加入」「功能加入 scope ps UI 內」）

做法、頻點、注入量、判定、報告表都跟 All in Test Test ID 7 一樣（共用 u2core.vinsv／u2core.id7fft）：
  每個頻點一個 case（Case 00 Initial 不注入 → 01 1K … 29 20M，vinsv.ID7_CASES）：
    1. N6705 供 VIN DC（DUT 一直有電；測試主機開著、在 OS 認到碟）
    2. 注入（vinsv.id7_source；M.2、U.2 同一套頻段）：M.2 ≤ 100 kHz 120 mVpp、以上 50 mVpp（0.181 內部暫定）；
       U.2 ≤ 150 kHz N6705 ARB 正弦 960 mVpp（VIN 為偏移）、150 kHz–20 MHz T3AFG 150 mVpp；> 20 MHz 不注入（N/A）
    3. 每頻點停留（預設 5 s）→ 兩台示波器 2 ms/div 強制擷取（Idle）→ 讀 12 路波形（0.171 起輔 C4 = VSTR 也讀、存波形；
       FFT 照 All in Test Test ID 7 只分析 FFT_SIGS 那 11 路，VSTR 不分析）
       → 0.150（12-17 使用者：「Scopewave 同步 all in test」）：示波器數學通道 F1–F8 = FFT(各路)（畫面看得到）讀回注入頻率處振幅，
         本機 FFT 對照；參數「FFT」填 0 = 只用本機 FFT
       → 每路本機 FFT（Hann 窗、V-peak，同 id7fft.pc_spectrum／analyze）注入頻率處振幅、相對 VIN 衰減 dB、
         Vpp／DC Mean／Minimum／Ripple 頻率（同 vinsv.id7_wave_stats）；VIN 實測 Vpp 對注入目標 0.5–1.5 倍（vinsv.id7_inject_check）
    4. Workload（選用，預設開）：測試主機背景跑 fio Seq Write 128K QD32（DUT 裸碟；有分割區／掛載點 = 系統碟 → 不跑）
       → 再擷取一次＋FFT → 停 fio、讀 JSON（vinsv.ID7_WL_STOP／id7_fio_parse）
    5. 噪訊中主機開著 rescan 認碟（PCIe link 速度／寬度、SMART）→ 關注入 → 下一個頻點
  對原始 FFT（0.150；0.161 起 Idle、Workload 各一組沒打 noise 的基準，各比各的）：第一個頻點前各路 FFT 連抓 3 次平均 → 注入後增量 dB（只記錄）
報告用 vinsv.id7_official_tables／_id7_fft_table（results 結構同 All in Test _id7_run）。
"""
from __future__ import annotations

import functools
import re
import time

import numpy as np

TPL = "SV7"
NA = "N/A"
TDIV_S = 2e-3                     # 時基欄位空白時用（同 All in Test _force_shot：TIME_DIV 0.002，20 ms 一張）；0.159 起預設 1 ms/div
DWELL_DEF = "5s"
WARMUP_S = 2.0                    # fio 啟動後等這麼久才擷取：工具預設，非規範值（同 vinsv.ID7_WL_WARMUP_S）
NEAR_PCT = 5.0                    # 注入頻率 ±5 %（至少 ±2 格）找峰（同 id7fft.NEAR_PCT）
FFT_SIGS = ("VIN", "VBUS", "BUSPG", "CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn")
RAILS = ("VBUS", "CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn")   # = vinsv.ID7_RAILS
ATTEN_REF = "VIN"
# 0.170（12-18 使用者：「47K之後加入50/55/58/62/65 Khz test case」）：注入不足 60 mVpp 的分界在 47K–68K 之間；編號接在 29 後面（30–34），原本的編號不變
FREQ_DEF = ("Initial/1K/1.5K/2.2K/3.3K/4.7K/6.8K/10K/15K/22K/33K/47K/50K/55K/58K/62K/65K/68K/100K/150K/220K/330K/470K/680K/"
            "1M/1.5M/2.2M/3.3M/4.7M/6.8M/10M/13M/15M/18M/20M")
WL_NAME = "Seq Write 128K QD32"   # All in Test ID7_WL_FALLBACK（EQ1 Excel「Sequential Write script」）
WL_OUT = "/tmp/u2_id7_wl.json"


def _u2():
    """All in Test 的 u2core 加進 sys.path（tooldir：U2_TOOL_DIR／同層資料夾）"""
    try:
        import u2core  # noqa: F401
    except ImportError:
        from . import tooldir
        tooldir.setup()


def _SV():
    _u2()
    from u2core import vinsv as SV
    return SV


# ------------------------------------------------------------------ 頻點
def _canon_label(f):
    if f >= 1e6:
        return f"{f / 1e6:g}M"
    if f >= 1e3:
        return f"{f / 1e3:g}K"
    return f"{f:g}"


def parse_freq(tok):
    """「1K」「1.5k」「20MHz」「150000」「Initial」→ (Hz or None, 標籤)；看不懂 → ValueError"""
    t = str(tok or "").strip()
    if t.lower() in ("initial", "init", "base", "基準", "原始"):
        return None, "Initial"
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*([kKmM]?)\s*(?:hz)?", t, re.I)
    if not m:
        raise ValueError(f"Test ID 7 頻率看不懂：{tok}（例 1K、1.5K、20M、Initial）")
    f = float(m.group(1)) * {"": 1.0, "k": 1e3, "m": 1e6}[m.group(2).lower()]
    if f <= 0:
        raise ValueError(f"Test ID 7 頻率要 > 0：{tok}")
    return f, _canon_label(f)


def cases(p):
    """→ [(case 編號, Hz or None, 標籤)]；照填的順序。All in Test 表上的頻率用同一個編號（00 Initial、01 1K…），
    表外的頻率接在 29 後面（30、31…）"""
    try:
        std = {(None if f is None else float(f)): int(no) for no, f, _lab in _SV().ID7_CASES}
    except Exception:  # noqa: BLE001
        std = {None: 0}
    nxt = max(std.values()) + 1
    out, seen = [], set()
    for tok in re.split(r"[/,，、;；\s]+", str((p or {}).get("freq") or FREQ_DEF)):
        if not tok.strip():
            continue
        f, lab = parse_freq(tok)
        if f in seen or (f is None and cal_mode(p)):      # 0.154：空載校正沒有基準點（不接 DUT）
            continue
        seen.add(f)
        if f in std:
            no = std[f]
        else:
            no, nxt = nxt, nxt + 1
        out.append((no, f, lab))
    return out


def num(v, d=None):
    try:
        x = float(str(v).strip().lower().replace("mv", "").replace("v", "").replace("s", "") or "x")
        return x
    except (TypeError, ValueError):
        return d


def vin_of(p):
    v = num((p or {}).get("vin"), None)
    return v if v and v > 0 else 3.3


def vpp_over(p):
    """使用者覆寫 (N6705 mVpp or None, T3AFG mVpp or None)；空白 = 預設（同 All in Test 測試參數）"""
    n, f = num((p or {}).get("n_mv"), None), num((p or {}).get("fg_mv"), None)
    return (n if n and n > 0 else None), (f if f and f > 0 else None)


def vin_supply(p, ch_default=1):
    """VIN 誰供電 → ("n6705", ② 輸出通道)；("rb", None) = AC ripple board 單獨供電（0.153，參數「VIN 供電」填 2，只限 M.2）"""
    return ("rb", None) if rb_vin(p) else ("n6705", int(ch_default or 1))


def rb_vin(p):
    """VIN 由 AC ripple board 單獨供電（板子自己就是 3.3 V 電源，12-17 實測 3.294 V）？→ 整輪 relay 保持吸合、N6705 輸出 OFF、
    全頻由 T3AFG 打。只限 M.2：U.2 是 12 V"""
    return str((p or {}).get("sup", "1")).strip() == "2" and vin_of(p) < 6.0


# ---- 0.154（12-17 使用者：「照你建議」）：22 kHz 以上改「空載校正」
# 實測：ripple board（J5）→ 線 → DUT VIN 電容 形成 LC 低通（約 18 kHz 起掉），DUT 接著時 100 kHz 以上不可能在 VIN 量到 120 mVpp
# → 先拔開 DUT，把 ripple out 每個頻點調到 120 mVpp、記下 T3AFG 振幅；接回 DUT 後打同一個振幅，VIN 實測只記錄
CAL_FROM_DEF = ""        # 0.155：預設不用空載校正（改自動補償 Vpp）；要用才填，例 22K
CAL_CH = 4               # 空載校正：輔 6104B C4（平常量 VSTR）探棒改夾 ripple board J5（12-17 接線）；通道名稱還是 VSTR、不改，
#                          校正完探棒夾回 VSTR（0.171 以前 C4 叫 IBUS）
CAL_TOL = 0.05           # 校正目標 ±5 %（工具預設）
CAL_MAX_V = 0.8          # 校正時 T3AFG 上限：J2 是 50 Ω 對地（設高阻 → 實際一半 ±0.2 V），全疊上去 VIN 最高 3.26＋0.2 V < 3.465 V（＋5 %）
CAL_SETTLE_S = 0.5


# ---- 0.155（12-17 使用者：「用補償電壓方式修改」「之前高頻會衰減 也是補償vp-p」）：DUT 接著，每個頻點自動調 T3AFG Vpp 把 VIN 補到目標
COMP_MAX_V = 2.0         # T3AFG 上限（同 fg_out_vpp 安全上限）；J2 是 50 Ω 對地 → 實際一半，ripple out 峰值最高約 3.26＋0.5 V
COMP_TOL = 0.03          # 補到目標 ±3 % 就停
COMP_STEP = 1.6          # 每次最多加大 1.6 倍：每一級都先量 VIN 再往上
COMP_THD = 0.10          # 2、3 次諧波合計 > 10 % → 說明裡寫失真多少；0.156 起只記錄、不停（12-17 使用者：「先試最大打到多少」）
COMP_N = 14
COMP_SETTLE_S = 0.5
VIN_CH = 1               # 輔 6104B C1 VIN


def tdiv_s(p):
    """0.159：兩台時基（欄位 ms/div，預設 1）；空白／填錯 → 2 ms/div（All in Test 的值）"""
    try:
        v = float(str((p or {}).get("tdiv", "1")).strip()) * 1e-3
    except ValueError:
        return TDIV_S
    return v if 1e-6 <= v <= 0.1 else TDIV_S


def zoom_vdiv(p):
    """0.159：VIN／VBUS 放大到幾 V/div（欄位 mV/div，預設 100）；空白／0 → None（示波器現在多少就多少）"""
    try:
        v = float(str((p or {}).get("vdiv", "100")).strip()) * 1e-3
    except ValueError:
        return None
    return v if v > 0 else None


V_SLOT = {"VIN": 1.0, "VBUS": -1.5}          # 兩路錯開 2.5 格，Idle 時 120 mVpp（1.2 格）不會疊在一起
V_LO, V_HI = 0.89, 1.035                    # 要裝得進畫面的範圍（× 標稱）：12-18 實機全速讀＋noise，VBUS 最低 2.964 V；Idle 最高 3.40 V
V_STEPS = [m * 10 ** e for e in range(-3, 2) for m in (1, 2, 5)]


def v_plan(sig, vin, want):
    """→ (V/div, Offset)：從 want 起，第一個裝得下 V_LO–V_HI 的 1-2-5 檔位；畫面中心 = −Offset"""
    mid, half, slot = vin * (V_LO + V_HI) / 2, vin * (V_HI - V_LO) / 2, V_SLOT[sig]
    vd = next((s for s in [want] + [x for x in V_STEPS if x > want * 1.001] if (3.95 - abs(slot)) * s >= half), V_STEPS[-1])
    return vd, round(slot * vd - mid, 6)


def v_fits(vdiv, offset, lo, hi):
    """lo–hi 在畫面內（上下各留 0.05 格）"""
    return -offset - 3.95 * vdiv <= lo and hi <= -offset + 3.95 * vdiv


def comp_on(p):
    """振幅自動補償（預設開）；只有 ripple board 供電（T3AFG 全頻打）才有"""
    return rb_vin(p) and not cal_mode(p) and str((p or {}).get("comp", "1")).strip() not in ("0", "", "off", "關", "否")


def comp_max(p):
    """「振幅自動補償」填 2：不管目標，每個頻點打到最大（VIN 碰到 ±5 % 或 T3AFG 上限），只記錄"""
    return comp_on(p) and str((p or {}).get("comp", "1")).strip() == "2"


def distortion(t, y, f, m1):
    """2、3 次諧波合計 ÷ 基本波（超過取樣率一半的不算）；算不出來 → None"""
    hs = [h for h in (inj_vpp(t, y, f * k) for k in (2, 3)) if h is not None]
    return float(np.sqrt(sum(h * h for h in hs))) / m1 if hs and m1 else None


def comp_room(lo, hi, base, vin, low=None):
    """VIN 現在擺幅 lo–hi（中心 base）→ 再放大幾倍會碰到標稱 ±5 %（按比例估；失真時只會更小，所以每級都重量）；
    low = 低邊放寬到多少（0.166 碟自己在忙時同 Workload −10 %）"""
    up = (vin * (1 + RB_TOL) - base) / max(hi - base, 1e-6)
    dn = (base - vin * (1 - (RB_TOL if low is None else low))) / max(base - lo, 1e-6)
    return min(up, dn)


def comp_next(out, meas_mv, tgt_mv, room=None):
    """這一級量到 meas → 下一級 T3AFG Vpp（按比例，一次最多 ×1.6、最多降一半，不超過上限；room = VIN 還能放大幾倍）"""
    r = tgt_mv / meas_mv if meas_mv and meas_mv > 0 else COMP_STEP
    r = min(COMP_STEP, max(0.5, r))
    if room is not None and r > 1:
        r = max(1.0, min(r, room))
    return min(COMP_MAX_V, float(out) * r)


def cal_mode(p):
    """這輪是「空載校正」（拔開 DUT，只量 ripple out）？只有 VIN 供電 = ripple board 才有"""
    return rb_vin(p) and str((p or {}).get("cal", "0")).strip() == "1"


def cal_from(p):
    """這個頻率（含）以上用空載校正值；空白／0 → None（全部以 DUT VIN 實測為準）"""
    t = str((p or {}).get("cal_from", CAL_FROM_DEF) or "").strip()
    if t in ("", "0"):
        return None
    f, _lab = parse_freq(t)
    return f


def cal_path():
    import os
    base = (os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "scope_wave_saver") if os.name == "nt"
            else os.path.join(os.path.expanduser("~"), ".config", "scope_wave_saver"))
    return os.environ.get("SCOPE_ID7_CAL", "").strip() or os.path.join(base, "id7_ripple_board_cal.json")


def cal_load():
    import json
    try:
        with open(cal_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and isinstance(d.get("points"), dict) else {"points": {}}
    except (OSError, ValueError):
        return {"points": {}}


def cal_save(freq_hz, rec):
    """一個頻點的校正結果存檔（其他頻點保留）；先寫暫存檔再換，免得中途斷電留下半個檔"""
    import json
    import os
    d = cal_load()
    d["points"][f"{float(freq_hz):g}"] = rec
    pth = cal_path()
    os.makedirs(os.path.dirname(pth) or ".", exist_ok=True)
    with open(pth + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(pth + ".tmp", pth)


def cal_point(freq_hz, p):
    """正式測試：這個頻點要不要用空載校正 → None（不用）；{}（要用但沒有合格的校正值）；{"out_v", "meas_mv", "time"…}"""
    if freq_hz is None or not rb_vin(p) or cal_mode(p) or source(freq_hz, p)[0] is None:
        return None
    f0 = cal_from(p)
    if f0 is None or float(freq_hz) < f0 * 0.999:
        return None
    c = cal_load()["points"].get(f"{float(freq_hz):g}") or {}
    tgt = source(freq_hz, p)[1] * 1e3
    try:
        ok = bool(c.get("ok")) and abs(float(c["target_mv"]) - tgt) < 0.5 and 0 < float(c["out_v"]) <= CAL_MAX_V
    except (KeyError, TypeError, ValueError):
        ok = False
    return c if ok else {}


def cal_missing(cs, p):
    """勾選的 case 裡要用空載校正、但沒有校正值的頻點標籤"""
    return [c["freq_label"] for c in cs if cal_point(c["freq_hz"], p) == {}]


def cal_missing_text(labs):
    return (f"Test ID 7：{'、'.join(labs[:6])}{'…' if len(labs) > 6 else ''} 還沒有空載校正值 → 先拔開 DUT，"
            "「空載校正」填 1 跑一次（或把「空載校正起點」清空，改以 DUT VIN 實測為準）")


def inj_vpp(t, y, f_inj):
    """波形裡注入頻率的成分 Vpp（mV）：Hann 窗 FFT，峰值左右兩格內插（頻率落在兩格中間也準）；算不出來 → None。
    不含底噪——12-17 實機 22K 只打進 38 mVpp，整體 Vpp 66 mV 就被判到位"""
    sp = spectrum(t, y)
    if sp is None or not f_inj:
        return None
    f, a = sp
    df = f[1] - f[0]
    if f_inj > f[-1] - 2 * df:
        return None
    w = max(2, int(round(abs(f_inj) * 2e-4 / df)))        # 兩台時脈差（≤ 200 ppm）或 ±2 格
    k0 = int(round(f_inj / df))
    lo, hi = max(1, k0 - w), min(len(a) - 2, k0 + w)
    if hi < lo:
        return None
    k = lo + int(np.argmax(a[lo:hi + 1]))
    r = float(max(a[k + 1], a[k - 1]) / a[k]) if a[k] > 0 else 0.0
    d = min(0.5, max(0.0, (2 * r - 1) / (r + 1)))        # Hann：離格量 0–0.5
    return float(a[k] * (1 - d * d) / np.sinc(d)) * 2e3


# 0.181（12-19 使用者：「高頻再看看是否調小」「尚無dell mrd」）：M.2 100 kHz 以上的注入目標 120 → 50 mVpp，內部暫定，拿到 MRD 再改。
# 數字以 All in Test vinsv.id7_m2_vpp 為準；電腦上的 All in Test 還是舊版 → 用這裡的同一組值
M2_HF_HZ, M2_LF_MV, M2_HF_MV = 100e3, 120.0, 50.0


def m2_vpp(freq_hz):
    """M.2 這個頻率在 VIN 上的注入目標 mVpp（使用者沒有另外填 Vpp 時）"""
    fn = getattr(_SV(), "id7_m2_vpp", None)
    return float(fn(freq_hz)) if fn else (M2_LF_MV if float(freq_hz) <= M2_HF_HZ else M2_HF_MV)


def _over_mv(p, src):
    """使用者在欄位填的 Vpp（這台儀器的）→ mVpp；沒填／無效 → None"""
    S, (n, f) = _SV(), vpp_over(p)
    if src == "fgen":
        return S._mv(f)
    n = S._mv(n)
    return n if n and n <= S.ID7_M2_N6705_MAX_MV else None


def source(freq_hz, p):
    """→ (來源 "n6705"／"fgen"／None, 注入目標 Vpp V)（vinsv.id7_source：≤ 150 kHz N6705、以上 T3AFG）"""
    if rb_vin(p) and freq_hz is not None:                   # 0.153：N6705 沒供電 → ≤ 20 MHz 都由 T3AFG
        S = _SV()
        return ("fgen", (first_mv(p) or _over_mv(p, "fgen") or m2_vpp(freq_hz)) * 1e-3) if float(freq_hz) <= S.ID7_FG_MAX_HZ else (None, None)
    src, v = _SV().id7_source(freq_hz, vin_of(p), *vpp_over(p))
    if src and vin_of(p) < 6.0:
        v = (_over_mv(p, src) or m2_vpp(freq_hz)) * 1e-3
    return src, v


def first_mv(p):
    """0.182「加大找極限」的第一級 mVpp（完整測試用這個目標）；沒開 → None"""
    from . import noise7lim as LM
    lv = LM.levels(p)
    return lv[0] if lv else None


def gain(p):
    g = num((p or {}).get("gain"), 1.0)
    return g if g and g > 0 else 1.0


def fg_out_vpp(p, vpp_v, max_vpp=2.0):
    """VIN 上的注入目標 → T3AFG 輸出 Vpp（÷ 注入增益；同 u2core.fgen.fg_vpp）；超過安全上限 → ValueError"""
    out = float(vpp_v) / gain(p)
    if out > max_vpp + 1e-9:
        raise ValueError(f"T3AFG 輸出 {out:.3g} Vpp 超過安全上限 {max_vpp:g} Vpp（VIN {vpp_v * 1e3:g} mVpp ÷ 增益 {gain(p):g}）")
    return out


def src_text(src, vpp_v):
    if src == "n6705":
        return f"N6705 ARB 正弦 {vpp_v * 1e3:g} mVpp"
    if src == "fgen":
        return f"T3AFG 正弦 {vpp_v * 1e3:g} mVpp"
    return "不注入"


def point_text(freq_hz, label, src, vpp_v, cal=None):
    if freq_hz is None:
        return "不加干擾（基準）"
    if src is None:
        return f"{label} 超出 {_SV().ID7_FG_MAX_HZ / 1e6:g} MHz → 不注入（N/A）"
    if cal == "run":
        return f"空載校正 {label}：ripple out 調到 {vpp_v * 1e3:g} mVpp（DUT 要拔開）"
    if cal is not None:
        return f"注入 {label}：T3AFG 正弦，空載校正 {vpp_v * 1e3:g} mVpp" + ("" if cal else "（還沒校正）")
    return f"注入 {label}：{src_text(src, vpp_v)}"


def freq_line(p):
    """② Test ID 7 參數下面那一行（頻段、振幅、文字同 All in Test 0.334 vinsv.id7_freq_line：
    注入路徑寫 AC ripple board）"""
    try:
        S = _SV()
        vin = vin_of(p)
        n_mv, f_mv = S.id7_vpp(vin, *vpp_over(p))
        fmax, nmax = S.ID7_FG_MAX_HZ / 1e6, S.ID7_N6705_MAX_HZ / 1e3
        m2 = vin < 6.0
        lo, hi, hk = m2_vpp(1e3), m2_vpp(1e6), M2_HF_HZ / 1e3
        fo, no = _over_mv(p, "fgen"), _over_mv(p, "n6705")
        if m2:
            f_mv = fo or hi
        from . import noise7lim as LM
        lv = LM.levels(p)
        tv = f"{lv[0]:g} mVpp" if lv else f"{fo:g} mVpp" if fo else f"{lo:g} mVpp（{hk:g} kHz 以上 {hi:g} mVpp）"        # ripple board 單獨供電：全頻 T3AFG
        fg = f"由 T3AFG 正弦 {f_mv:g} mVpp 經 AC ripple board 疊到 VIN"
        tail = f"> {fmax:g} MHz 不注入（N/A）"
        if cal_mode(p):
            return (f"空載校正（DUT 要拔開）：T3AFG → ripple board J2，輔 6104B C{CAL_CH}（平常量 VSTR）探棒改夾 ripple out（J5），"
                    f"每個頻點調到 {tv} ±{CAL_TOL * 100:g} %，記下 T3AFG 振幅（上限 {CAL_MAX_V:g} Vpp）給正式測試用；"
                    f"校正完 C{CAL_CH} 夾回 VSTR")
        if rb_vin(p):
            f0 = cal_from(p)
            if comp_on(p):
                return (f"M.2（VIN {vin:g} V）：VIN 由 AC ripple board 單獨供電、N6705 不輸出；T3AFG 每個頻點"
                        + (f"打到最大，記錄 DUT VIN 最多能到幾 mVpp（到 VIN ±5 % 或 T3AFG {COMP_MAX_V:g} Vpp 為止，不看 {tv} 目標）" if comp_max(p) else
                           f"自動補償 Vpp，把 DUT VIN 補到 {tv}（上限 T3AFG {COMP_MAX_V:g} Vpp、VIN ±5 %；失真只記錄）")
                        + LM.line(p) + (f"；{_canon_label(f0)} 以上改用空載校正值" if f0 else "") + f"；{tail}")
            if f0 is None:
                return (f"M.2（VIN {vin:g} V）：VIN 由 AC ripple board 單獨供電、N6705 不輸出；1 kHz – {fmax:g} MHz 全頻由 T3AFG 打 "
                        f"{tv}（VIN 上的目標，÷ 注入增益 {gain(p):g}）；{tail}")
            return (f"M.2（VIN {vin:g} V）：VIN 由 AC ripple board 單獨供電、N6705 不輸出；< {_canon_label(f0)} 由 T3AFG 打到 DUT VIN 實測 "
                    f"{tv}（÷ 注入增益 {gain(p):g}）；{_canon_label(f0)} – {fmax:g} MHz 用空載校正值，VIN 實測只記錄；{tail}")
        ff = "M.2" if vin < 6.0 else "U.2"
        return (f"{ff}（VIN {vin:g} V）：1 kHz – {nmax:g} kHz 由 N6705 ARB 正弦 {n_mv:g} mVpp"
                + (f"，{hk:g} kHz 以上 {hi:g} mVpp" if m2 and not no else "") + "（VIN 標稱為偏移）；"
                f"{nmax:g} kHz – {fmax:g} MHz {fg}；{tail}")
    except Exception as e:  # noqa: BLE001
        return f"（頻率說明讀不到：{e}）"


def dwell_s(p):
    try:
        _u2()
        from u2core import arbmodule as AM
        d = float(AM.parse_num(str((p or {}).get("dwell") or DWELL_DEF), "s"))
    except Exception:  # noqa: BLE001
        d = 5.0
    return max(0.0, d)


BRD_GAP_DEF = 0.5        # 12-16 使用者：「test board 跟 T3AG 要有 0.5 時間差」


def board_ch(p):
    """AC ripple board（T3AFG → ripple board → VIN）繼電器通道（1–8）；0／空白／無 → None（不控制）"""
    t = str((p or {}).get("brd", "2")).upper().replace("CH", "").strip()
    try:
        n = int(float(t))
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 8 else None


def board_gap(p):
    """AC ripple board ↔ T3AFG 間隔 s（開：ripple board 先、T3AFG 後；關：T3AFG 先、ripple board 後）"""
    try:
        _u2()
        from u2core import arbmodule as AM
        g = float(AM.parse_num(str((p or {}).get("brd_gap") or f"{BRD_GAP_DEF:g}s"), "s"))
    except Exception:  # noqa: BLE001
        g = BRD_GAP_DEF
    return max(0.0, g)


def wl_on(p):
    return str((p or {}).get("wl", "1")).strip().lower() not in ("0", "off", "no", "n", "否", "不跑", "")


def scope_fft_on(p):
    """0.150：1（預設）= 示波器 F1–F8 開 FFT（同 All in Test 預設）；0 = 只用本機 FFT"""
    return str((p or {}).get("fft", "1")).strip().lower() not in ("0", "off", "no", "n", "否", "本機", "pc")


def atten_limit(p):
    v = num((p or {}).get("att"), None)
    return v if v and v > 0 else None


def arb_cfg(ch, p, freq_hz, src, vpp_v):
    """這個 case 的 N6705 設定（ArbConfig）：N6705 注入 → ARB 正弦（VIN 為偏移、連續）；其他 → VIN DC 一點（停留 = 每頻點停留）"""
    _u2()
    from u2core import arbmodule as AM
    vin = vin_of(p)
    if src == "n6705" and freq_hz:
        c = AM.ArbConfig(channel=ch, shape="SIN", continuous=True, dc_value=vin, last_value=False, name="Test ID 7 noise")
        c.set("v0", float(vpp_v) / 2.0)
        c.set("v1", vin)
        c.set("f", float(freq_hz))
        return c
    return AM.ArbConfig(channel=ch, shape="UDEF", steps=[[vin, max(dwell_s(p), 0.01), 0, f"VIN {vin:g} V DC（Test ID 7）"]],
                        last_value=True, dc_value=vin, repeat=1, name="Test ID 7 VIN")


def tid_cases(p):
    """arbtpl.tid_cases("SV7")：每個頻點一個 case；"case" 用兩位數字串（00 Initial … 跟 All in Test 同編號）"""
    out = []
    for no, f, lab in cases(p):
        src, vpp = source(f, p)
        out.append({"case": f"{int(no):02d}", "label": lab if f is not None else "Initial（不加干擾）",
                    "point": point_text(f, lab, src, vpp, "run" if cal_mode(p) else cal_point(f, p)), "freq_hz": f, "freq_label": lab, "src": src, "vpp_v": vpp,
                    "make": lambda ch, f=f, src=src, vpp=vpp: arb_cfg(ch, p, f, src, vpp)})
    return out


# ------------------------------------------------------------------ 本機 FFT（同 id7fft.pc_spectrum／analyze，numpy 版：點數多也快）
def spectrum(t, y):
    """時域 → (頻率 Hz, 振幅 V-peak)：去平均、Hann 窗、×4/n；點數不足 → None"""
    y = np.asarray(y, float)
    t = np.asarray(t, float)
    if y.ndim != 1 or t.ndim != 1:
        return None
    n = len(y)
    if n < 16 or len(t) != n:
        return None
    dt = (float(t[-1]) - float(t[0])) / (n - 1)
    if dt <= 0:
        return None
    sp = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(n))) * 4.0 / n
    return np.fft.rfftfreq(n, dt), sp


def _trim(spec):
    f, a = spec
    k = f > 0
    f, a = f[k], a[k]
    if len(f) > 1 and f[0] <= (f[1] - f[0]) * 1.01:            # 去第一格（DC 漏出）
        f, a = f[1:], a[1:]
    return f, a


def amp_at(spec, f_inj):
    """注入頻率附近（±5 %，至少 ±2 格）的最大值 → (頻率, 振幅) 或 (None, None)"""
    if spec is None or not f_inj:
        return None, None
    f, a = _trim(spec)
    if len(f) < 2:
        return None, None
    df = (f[-1] - f[0]) / max(1, len(f) - 1)
    m = np.abs(f - f_inj) <= max(abs(f_inj) * NEAR_PCT / 100.0, 2 * df)
    if not m.any():
        return None, None
    i = int(np.argmax(a[m]))
    return float(f[m][i]), float(a[m][i])


def analyze(spec, f_inj=None):
    """→ {f_peak, amp_peak, f_at_inj, amp_at_inj}（同 id7fft.analyze）"""
    out = {"f_peak": None, "amp_peak": None, "f_at_inj": None, "amp_at_inj": None}
    if spec is None or len(spec[0]) < 4:
        return out
    f, a = _trim(spec)
    if not len(f):
        return out
    i = int(np.argmax(a))
    out["f_peak"], out["amp_peak"] = float(f[i]), float(a[i])
    if f_inj:
        out["f_at_inj"], out["amp_at_inj"] = amp_at(spec, f_inj)
    return out


def _canon(n):
    return re.sub(r"[\s_\-]", "", str(n or "")).upper()


def named(waves, chans, master, slave):
    """capture 的 waves {(model, ch): (t, y)} ＋ cfg["chans"] {model: [(ch, 名稱)]} → {訊號: (t, y, "A"／"B", ch)}"""
    out = {}
    for model, sid in ((master, "A"), (slave, "B")):
        for ch, nm in (chans or {}).get(model, []):
            w = (waves or {}).get((model, int(ch)))
            if w is None:
                continue
            for s in FFT_SIGS:
                if _canon(nm) == _canon(s) and s not in out:
                    out[s] = (w[0], w[1], sid, int(ch))
    return out


def drop_bad(cap, sigs, res=None, ph=""):
    """0.160：示波器回的波形整段飽和（不是真的電壓）→ 這一路這次不算（N/A），不能當成「沒有 noise」。
    12-17 實機：8208HD C1 探棒衰減比在跳，多個通道讀到整段同一個值，CORE Vpp 被寫成 0 mV、原始 FFT 也被平均進去"""
    from .lecroy import saturated
    bad = sorted(s for s, w in (sigs or {}).items() if saturated(w[1]))
    if bad:
        cap.log(f"⚠ {ph or '擷取'}：{'、'.join(bad)} 讀到的波形無效 → 這次 N/A，不列入 FFT／Vpp")
        if res is not None:
            res.setdefault("bad_wave", {})[ph] = bad
    return {s: w for s, w in (sigs or {}).items() if s not in bad}


MEAN_JUMP = 0.5


def drop_shift(cap, sigs, ref, res=None, ph=""):
    """0.163：rail 平均比開跑前（沒打 noise）低或高一半以上 → 這一路這次 N/A、講清楚。12-17 實機：8208HD C1 CORE 0.745 V 跑到一半
    變 0.081 V（差 10 倍、V/div 沒變、碟照常寫入）= 探棒問題，波形看起來正常，只有平均看得出來。VIN 不在這裡判（rb_vin_check）"""
    bad = []
    for s, w in (sigs or {}).items():
        m0 = ((ref or {}).get(s) or {}).get("mean")
        if s == "VIN" or m0 is None or abs(m0) < 0.2:
            continue
        m = float(np.mean(w[1]))
        if abs(m / m0 - 1) > MEAN_JUMP:
            bad.append((s, m, m0))
    if bad:
        cap.log(f"⚠ {ph}：" + "、".join(f"{s} 平均 {m:.3f} V（開跑前 {m0:.3f} V）" for s, m, m0 in bad)
                + " → 這次 N/A，不列入 FFT／Vpp。碟還正常的話，檢查這支探棒（接觸、×1／×10 開關）")
        if res is not None:
            res.setdefault("bad_wave", {}).setdefault(ph, []).extend(s for s, _m, _m0 in bad)
    return {s: w for s, w in (sigs or {}).items() if s not in [b[0] for b in bad]}


def gain_jump(cap, model, ch, nm, gain):
    """0.160：沒人改 V/div，波形檔頭的刻度卻差 10／100 倍 → 探棒衰減比辨識在跳（接觸不良／×1×10 開關）→ 說明或 None（同一個方向只講一次）"""
    st = getattr(cap, "_n7", None)
    if st is None or not gain:
        return None
    g0 = st.setdefault("gain0", {}).setdefault((model, ch), gain)
    r = abs(gain / g0)
    k = next((x for x in (10.0, 100.0, 0.1, 0.01) if abs(r / x - 1) < 0.02), None)
    if k is None or (model, ch, k) in st.setdefault("gain_said", set()):
        return None
    st["gain_said"].add((model, ch, k))
    msg = f"{model} C{ch} {nm} 刻度變成開始時的 {k:g} 倍（沒人改 V/div）→ 檢查這支探棒：衰減比辨識接觸、×1／×10 開關；電壓讀值會差 {max(k, 1 / k):g} 倍"
    cap.log("⚠ " + msg)
    return msg


def stats(t, y):
    """同 vinsv.id7_wave_stats 的一根：{vpp_mv, mean, min, ripple_hz}"""
    y = np.asarray(y, float)
    y = y[np.isfinite(y)]
    if len(y) < 2:
        return None
    sp = spectrum(t, y) if len(t) == len(y) else None
    return {"vpp_mv": float(y.max() - y.min()) * 1e3, "mean": float(y.mean()), "min": float(y.min()),
            "ripple_hz": analyze(sp).get("f_peak") if sp is not None else None}


def measure(sigs, f_inj, skip=(), limit_db=None, base=None, scope=None):
    """一次擷取（一段 Idle／Workload）→ {"ffts": [...], "vpp": {電源軌: mVpp}, "stats": {訊號: {...}}}；
    ffts 結構同 id7fft.measure_plan 本機分析模式（給 vinsv 報告表）＋ 相對 VIN 衰減（atten_db／limit_db／verdict）
    ＋ 對原始 FFT（base = id7base.average 的結果）
    scope（0.150）= read_scope() 的結果 {訊號: {"slot", "spec": (f, a) or None, "unit", "err"}}；None = 只用本機 FFT"""
    ffts, vpp, st, specs = [], {}, {}, {}
    for s in FFT_SIGS:
        if s in (skip or ()):
            ffts.append({"src": s, "f_inj": f_inj, "scope": {}, "pc": {}, "unit": "", "skip": True, "err": "不分析（使用者設定）"})
            continue
        w = sigs.get(s)
        if w is None:
            ffts.append({"src": s, "f_inj": f_inj, "scope": {}, "pc": {}, "unit": "",
                         "err": "示波器沒有這個訊號（通道沒開／名稱不同）→ N/A"})
            continue
        t, y, sid, ch = w
        sp = spectrum(t, y)
        specs[s] = sp
        f = {"src": s, "ch": ch, "scope_id": sid, "slot": None, "f_inj": f_inj, "scope": {}, "unit": "", "mode": "pc",
             "pc": analyze(sp, f_inj) if sp is not None else {}}
        if sp is None:
            f["err"] = f"讀回示波器 {sid} C{ch} 波形不足（點數 < 16）→ 本機 FFT N/A"
        if scope is not None:                               # 0.150：示波器 FFT 為主（結構同 id7fft._measure_one）
            f.pop("mode", None)
            x = scope.get(s) or {"err": "示波器 FFT 沒有這個訊號"}
            f["slot"], f["unit"] = x.get("slot"), x.get("unit") or ""
            if x.get("spec") is not None:
                f["scope"] = analyze(x["spec"], f_inj)
                f.pop("err", None)
            else:
                f["err"] = x.get("err") or "示波器 FFT 沒有讀值"
        ffts.append(f)
        x = stats(t, y)
        if x:
            st[s] = x
            if s in RAILS:
                vpp[s] = x["vpp_mv"]
    atten(ffts, limit_db)
    if base:
        compare(ffts, base)
    return {"ffts": ffts, "vpp": vpp, "stats": st}


def atten(ffts, limit_db=None):
    """相對 VIN 衰減：20·log10(A_VIN ÷ A_rail)；limit_db 有設 → PASS／FAIL，沒設 → 只算不判（verdict ""）。
    0.150：VIN 和這一路都有示波器 FFT（單位相同）→ 用示波器的；缺一邊 → 兩邊都用本機 FFT（不混比）"""
    import math
    vin = next((f for f in ffts if f.get("src") == ATTEN_REF), None)
    v_pc = ((vin or {}).get("pc") or {}).get("amp_at_inj")
    v_sc, v_u = ((vin or {}).get("scope") or {}).get("amp_at_inj"), (vin or {}).get("unit") or ""
    bad = []
    for f in ffts:
        f["limit_db"], f["atten_db"], f["verdict"] = limit_db, None, ""
        if f.get("skip") or f.get("src") == ATTEN_REF or not f.get("f_inj"):
            continue
        a, v = (f.get("scope") or {}).get("amp_at_inj"), v_sc
        db = "db" in v_u.lower()
        if a is None or v is None or (f.get("unit") or "") != v_u or (not db and (a <= 0 or v <= 0)):
            a, v, db = (f.get("pc") or {}).get("amp_at_inj"), v_pc, False
        if a is None or v is None or (not db and (a <= 0 or v <= 0)):
            if limit_db is not None:
                f["verdict"] = NA
                f["why"] = f"沒有 {ATTEN_REF} FFT 讀值，無法算衰減" if v is None else "沒有讀值"
            continue
        f["atten_db"] = float(v - a) if db else 20.0 * math.log10(v / a)
        if limit_db is not None:
            f["verdict"] = "PASS" if f["atten_db"] >= limit_db else "FAIL"
            if f["verdict"] == "FAIL":
                bad.append(f"{f['src']} {f['atten_db']:.1f} dB")
    return bad


def _BS():
    """All in Test u2core.id7base（原始 FFT 平均／比對／CSV）；中控的 All in Test 太舊沒有 → None"""
    _u2()
    try:
        from u2core import id7base
        return id7base
    except ImportError:
        return None


def compare(ffts, base):
    """每根 fft 填 f["base"]（All in Test id7base.compare：示波器 FFT 對示波器 FFT、本機對本機，缺一邊 → N/A）"""
    B = _BS()
    if B is not None:
        B.compare(ffts, base)
    return ffts


# ------------------------------------------------------------------ 0.150 示波器 FFT（F1–F8；指令共用 u2core.id7fft）
class _Dev:
    """Link → id7fft 要的裝置介面（write／query／screen_png(path)）"""

    def __init__(self, ln):
        self.ln, self.write, self.query = ln, ln.w, ln.q

    def screen_png(self, path):
        with open(path, "wb") as fh:
            fh.write(self.ln.call(lambda d: d.screen_png()))


_MKEYS = ("MathMode", "Operator1", "Source1", "Source2", "View")


def fft_setup(cap, st):
    """兩台示波器 F 槽位設成 FFT(通道)、讀回確認；原本的 F 設定記下來，結束還原（fft_restore）。
    P 量測功率用的 F（Operator1 = Product）有空位就避開"""
    st["fft"] = None
    if not scope_fft_on(st["p"]):
        cap.log("FFT：只用本機 FFT（參數「FFT」填 0）")
        return
    _u2()
    from u2core import id7fft as F
    ms, ss = cap.links["master"], cap.links["slave"]
    rows = [[{"en": True, "ch": ch, "sig": nm} for ch, nm in (cap.cfg.get("chans") or {}).get(ln.model, [])] for ln in (ms, ss)]
    skip = set(st.get("skip") or ())
    items, _miss = F.plan(rows[0], rows[1], sigs=[x for x in FFT_SIGS if x not in skip])
    devs = {"A": _Dev(ms), "B": _Dev(ss)}
    old = {}
    for sid, d in devs.items():
        its = [it for it in items if it["scope"] == sid]
        for k in range(1, F.MAX_SLOTS + 1):
            try:
                old[(sid, f"F{k}")] = {m: F._vq(d.query, f"app.Math.F{k}.{m}") for m in _MKEYS}
            except Exception as e:  # noqa: BLE001
                cap.log(f"⚠ {d.ln.model} F{k} 原設定讀不到：{e}")
        free = [f"F{k}" for k in range(1, F.MAX_SLOTS + 1)
                if (old.get((sid, f"F{k}")) or {}).get("Operator1", "").upper() != "PRODUCT"]
        if len(free) >= len(its):
            for it, slot in zip(its, free):
                it["slot"] = slot
    for m in F.setup_plan(devs, items):
        cap.log("FFT " + m)
    st["fft"] = {"items": items, "devs": devs, "old": old, "F": F}


def mem_setup(cap, st):
    """0.151：兩台記憶體深度不到 1 M 點就加大（2 ms/div → 50 MS/s；All in Test id7fft.mem_begin），結束 mem_restore 還原。
    12-17 實機：6104B 留在 20 kS → 只有 1 MS/s，500 kHz 以上的 VIN 看不到"""
    st["mem"], st["fs"] = [], {}
    _u2()
    try:
        from u2core import id7fft as F
        begin = F.mem_begin
    except (ImportError, AttributeError):
        cap.log("⚠ 這台的 All in Test 太舊（id7fft 沒有 mem_begin）→ 記憶體深度不改；請更新 All in Test")
        return
    devs = {ln.model: _Dev(ln) for ln in (cap.links["master"], cap.links["slave"])}
    st["mem"] = begin(devs, cap.log)


def mem_restore(cap, st):
    if st.get("mem"):
        from u2core import id7fft as F
        F.mem_end(st["mem"], cap.log)
    st["mem"] = []


def v_setup(cap, st):
    """0.159：輔 6104B 的 VIN、VBUS 放大（1 V/div 時 120 mVpp 只有 0.12 格）。使用者已經調到同一個 V/div、範圍也裝得下 → 完全不動；
    改過的記下來，結束還原（v_restore）"""
    from . import settings as ST
    st["vz"], st["vz_old"] = {}, []
    want = zoom_vdiv(st["p"])
    if want is None:
        return
    ln = cap.links["slave"]
    chs = {nm: ch for ch, nm in (cap.cfg.get("chans") or {}).get(ln.model, []) if nm in V_SLOT}
    units = (cap.cfg.get("units") or {}).get(ln.model) or {}
    try:
        cur = {int(r["ch"]): r for r in ln.call(lambda d: ST.read_vdiv(d.q, ln.model, units))}
        rows = []
        for nm, ch in chs.items():
            c = cur.get(ch) or {}
            vd, off = c.get("vdiv"), c.get("offset")
            if vd and off is not None and abs(vd - want) <= 0.02 * want and v_fits(vd, off, st["vin"] * V_LO, st["vin"] * V_HI):
                st["vz"][nm] = {"ch": ch, "vdiv": vd, "offset": off}
                cap.log(f"{ln.model} C{ch} {nm}：已是 {vd * 1e3:g} mV/div、Offset {off:g} V → 不動")
                continue
            nvd, noff = v_plan(nm, st["vin"], want)
            if vd and off is not None:
                st["vz_old"].append({"ch": ch, "vdiv": vd, "offset": off})
            st["vz"][nm] = {"ch": ch, "vdiv": nvd, "offset": noff}
            rows.append(dict(st["vz"][nm]))
            cap.log(f"{ln.model} C{ch} {nm}：{'?' if not vd else f'{vd * 1e3:g}'} → {nvd * 1e3:g} mV/div、Offset {noff:g} V（跑完還原）")
        if rows:
            bad = ln.call(lambda d: ST.write_vdiv(d.w, d.q, ln.model, rows, units))
            if bad:
                cap.log(f"⚠ {ln.model} V/div 讀回不符：{'；'.join(bad)}")
    except Exception as e:  # noqa: BLE001
        if cap.stop_evt.is_set():
            raise
        cap.log(f"⚠ {ln.model} VIN／VBUS 放大失敗（照原刻度跑）：{type(e).__name__}: {e}")


def v_fix(cap, st, raw):
    """這一張 VIN／VBUS 碰到畫面上下緣（讀值會被切平）或整條在畫面外 → 下一張前修好：
    測試中有人轉過旋鈕 → 調回工具記的位置；沒人動過 → 刻度放寬一檔、重新擺位置。還在畫面內就不管（使用者自己移的照他的）。
    0.168（12-18 實機：VBUS 工具放寬成 200 mV/div、Offset −3.534 V 之後，V/div 被轉回 100，Workload 整條掉到畫面外，33K 起連續沒量到）：
    每次讀示波器現在的 V/div、Offset 來判斷；raw 要給還沒刪掉無效波形的那份，整條在畫面外才看得出來"""
    from . import settings as ST
    from .lecroy import saturated
    vz = {nm: z for nm, z in (st.get("vz") or {}).items() if (raw or {}).get(nm) is not None}
    if not vz:
        return []
    ln, rows = cap.links["slave"], []
    units = (cap.cfg.get("units") or {}).get(ln.model) or {}
    try:
        cur = {int(r["ch"]): r for r in ln.call(lambda d: ST.read_vdiv(d.q, ln.model, units))}
    except Exception as e:  # noqa: BLE001
        if cap.stop_evt.is_set():
            raise
        cap.log(f"⚠ {ln.model} V/div 讀不到，照上次記的判斷：{type(e).__name__}: {e}")
        cur = {}
    for nm, z in vz.items():
        c = cur.get(z["ch"]) or {}
        vd, off = c.get("vdiv") or z["vdiv"], c.get("offset") if c.get("offset") is not None else z["offset"]
        lo, hi = float(np.min(raw[nm][1])), float(np.max(raw[nm][1]))
        if v_fits(vd, off, lo, hi):                        # 在畫面內；整段同一個值但不在邊緣 = 壞讀值，跟位置無關
            continue
        what = "整條在畫面外" if saturated(raw[nm][1]) else f"{lo:.3f}–{hi:.3f} V 碰到畫面邊緣（這張的峰值可能被切掉）"
        if abs(vd - z["vdiv"]) > 0.02 * z["vdiv"] or abs(off - z["offset"]) > 0.05 * z["vdiv"]:
            cap.log(f"⚠ {ln.model} C{z['ch']} {nm} {what}：測試中被改成 {vd * 1e3:g} mV/div、Offset {off:g} V"
                    f" → 下一張調回 {z['vdiv'] * 1e3:g} mV/div、Offset {z['offset']:g} V")
        else:
            z["vdiv"], z["offset"] = v_plan(nm, st["vin"], next(x for x in V_STEPS + [1e9] if x > z["vdiv"] * 1.001))
            cap.log(f"⚠ {nm} {what}→ 下一張改 {z['vdiv'] * 1e3:g} mV/div")
        rows.append(dict(z))
    if rows:
        bad = ln.call(lambda d: ST.write_vdiv(d.w, d.q, ln.model, rows, units))
        if bad:
            cap.log(f"⚠ {ln.model} V/div 讀回不符：{'；'.join(bad)}")
    return [r["ch"] for r in rows]


def v_restore(cap, st):
    from . import settings as ST
    rows, ln = st.get("vz_old") or [], cap.links["slave"]
    if rows:
        try:
            units = (cap.cfg.get("units") or {}).get(ln.model) or {}
            ln.call(lambda d: ST.write_vdiv(d.w, d.q, ln.model, rows, units))
            cap.log(f"{ln.model} VIN／VBUS V/div 已還原")
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ {ln.model} V/div 還原失敗：{e}")
    st["vz_old"] = []


VIEW_CYC = 5                                # 小時基那張至少幾個週期（1-2-5 檔位往上取 → 實際 5–12.5 個）
VIEW_RATE = 1e9                             # 1 MHz 以上：固定取樣率模式拉到這個取樣率（50 MS/s 在 20 MHz 一個週期只有 2.5 點）
TDIV_STEPS = [m * 10 ** e for e in range(-9, 0) for m in (1, 2, 5)]


def view_tdiv(f, tdiv):
    """這個頻率要用的 T/div：畫面（10 格）≥ VIEW_CYC 個週期的最小 1-2-5 檔位；不比原時基小 → None（原本那張就看得清楚）"""
    if not f:
        return None
    td = next((x for x in TDIV_STEPS if x * 10 >= VIEW_CYC / f * 0.999), None)
    return td if td is not None and td < tdiv * 0.999 else None


def view_shot(cap, st, f, folder, stem, seq=0, tag=""):
    """0.162（12-17 使用者：「要把時間軸再調小 頻率越高越密不好確認」）：1 ms/div 那張抓完、FFT 讀完後，輔 6104B 再用小時基強制擷取一次，
    畫面固定 5–12 個週期 → 截圖、讀 P4–P8。示波器停在這張給人看，下一次擷取前 view_end 才還原 → ([png], p_freq 的 dict 或 {})"""
    import os
    from . import settings as ST
    from .capture import SLAVE_WAIT_S, Stopped, arm_single, wait_idle
    td = view_tdiv(f, tdiv_s(st["p"]))
    if td is None:
        return [], {}
    ln = cap.links["slave"]
    try:
        old = {"td": ST._num(ln.q("TIME_DIV?")), "dl": ST._num(ln.q("TRIG_DELAY?")), "sr": None, "fft": []}
        st["view"] = old
        for it in ((st.get("fft") or {}).get("items") or []):      # FFT 疊在上面會擋住波形 → 先收起來
            if it["scope"] == "B" and it.get("slot"):
                ln.w(f"VBS 'app.Math.{it['slot']}.View = False'")
                old["fft"].append(it["slot"])
        ln.w("TRIG_DELAY 0")                                       # Delay −84 ms 在小時基超出範圍；強制擷取不看觸發位置
        ln.w(f"TIME_DIV {td:g}")
        if f > 1e6 and "FIXED" in str(ln.q("VBS? 'return=app.Acquisition.Horizontal.Maximize'")).upper():
            old["sr"] = ST._num(re.sub(r"^\s*VBS\s*", "", str(ln.q("VBS? 'return=app.Acquisition.Horizontal.SampleRate'"))))
            if old["sr"]:
                ln.w(f"VBS 'app.Acquisition.Horizontal.SampleRate = {VIEW_RATE:g}'")
        arm_single(ln, cap.stop_evt)
        if cap.stop_evt.wait(0.2):
            raise Stopped()
        if not cap._force(ln, SLAVE_WAIT_S):
            raise RuntimeError("強制擷取沒完成")
        wait_idle(ln)
        sigs = {}
        for ch, nm in (cap.cfg.get("chans") or {}).get(ln.model, []):
            if nm in V_SLOT:
                t, y, _m, _r = cap._read_wave(ln, ch, nm, seq)
                sigs[nm] = (t, y, "B", ch)
        pf = p_freq(cap, sigs)
        pth = os.path.join(folder, f"{stem}.png")
        with open(pth, "wb") as fh:
            fh.write(ln.call(lambda d: d.screen_png()))
        n, dt = len(sigs["VIN"][0]) if "VIN" in sigs else 0, 0.0
        if n > 1:
            dt = float(sigs["VIN"][0][-1] - sigs["VIN"][0][0]) / (n - 1)
        cap.log(f"{tag}小時基 {fmt_t(td)}/div（{td * 10 * f:.3g} 個週期" + (f"，{1 / dt / 1e6:.4g} MS/s" if dt > 0 else "") + f"）：{freq_text(pf)}")
        return [pth], pf
    except Stopped:
        raise
    except Exception as e:  # noqa: BLE001
        if cap.stop_evt.is_set():
            raise
        cap.log(f"⚠ 小時基擷取失敗（不影響測試，FFT 用 {fmt_t(tdiv_s(st['p']))}/div 那張）：{type(e).__name__}: {e}")
        return [], {}


def view_end(cap, st):
    """小時基 → 還原時基、Delay、取樣率、FFT 顯示（下一次擷取前、整輪結束都會叫；沒切過就不動）"""
    old = (st or {}).pop("view", None)
    if not old:
        return
    ln = cap.links["slave"]
    if old["sr"]:
        ln.w(f"VBS 'app.Acquisition.Horizontal.SampleRate = {old['sr']:g}'")
    if old["td"]:
        ln.w(f"TIME_DIV {old['td']:g}")                            # 先時基再 Delay：小時基放不下 −84 ms
    if old["dl"] is not None:
        ln.w(f"TRIG_DELAY {old['dl']:g}")
    for slot in old["fft"]:
        ln.w(f"VBS 'app.Math.{slot}.View = True'")


def fmt_t(x):
    return next(f"{x * k:.4g} {u}" for k, u in ((1, "s"), (1e3, "ms"), (1e6, "µs"), (1e9, "ns")) if x * k >= 0.999 or u == "ns")


def p_freq(cap, sigs, s_ok=True):
    """0.159：P7／P8 = VIN／VBUS Frequency（Hz）、P4／P5 = Vp-p（V）→ {訊號: {"p", "scope", "pc", "vpp_p", "vpp_scope", "vpp_pc"}}；讀不到 → None"""
    from . import pmeas as PM
    ln = cap.links["slave"]
    nm = {ch: n for ch, n in (cap.cfg.get("chans") or {}).get(ln.model, [])}
    slots = [s for s in (getattr(cap, "_pm_slots", None) or {}).get(ln.model) or [] if s["param"] in ("FREQ", "PKPK")]
    if not slots:
        return {}
    try:
        v = ln.call(lambda d: PM.read(d.q, slots, PM.inst_max(ln.model))) if s_ok else {}
    except Exception as e:  # noqa: BLE001
        if cap.stop_evt.is_set():
            raise
        cap.log(f"⚠ 讀 {ln.model} P Vp-p／Frequency 失敗：{e}")
        v = {}
    out = {}
    for s in slots:
        w = (sigs or {}).get(nm.get(s["ch1"]))
        if w is None:
            continue
        x = out.setdefault(nm[s["ch1"]], {})
        if s["param"] == "FREQ":
            x.update(p=s["p"], scope=v.get(s["p"]), pc=PM.freq_of(w[0], w[1]))
        else:
            x.update(vpp_p=s["p"], vpp_scope=v.get(s["p"]), vpp_pc=float(np.max(w[1]) - np.min(w[1])))
    return out


def freq_text(d):
    """「P4 VIN Vp-p 146 mV（PC 146 mV）、P7 VIN 1 kHz（PC 1 kHz）、…」"""
    mv = lambda x: "—" if x is None else f"{x * 1e3:.1f} mV"   # noqa: E731
    h = lambda x: "—" if x is None else f"{x / 1e6:.4g} MHz" if x >= 1e6 else f"{x / 1e3:.4g} kHz" if x >= 1e3 else f"{x:.4g} Hz"  # noqa: E731
    return "、".join([f"P{x['vpp_p']} {s} Vp-p {mv(x['vpp_scope'])}（PC {mv(x['vpp_pc'])}）" for s, x in (d or {}).items() if "vpp_p" in x]
                    + [f"P{x['p']} {s} {h(x['scope'])}（PC {h(x['pc'])}）" for s, x in (d or {}).items() if "p" in x])


def fs_check(cap, st, waves):
    """擷取後用波形的時間間隔算實際取樣率；低於最高注入頻率的 2 倍 → log 講清楚（每台只講一次）"""
    fs = st.setdefault("fs", {})
    fmax = max(st.get("freqs") or [0])
    for (m, _ch), (t, _y) in (waves or {}).items():
        if m in fs or len(t) < 2:
            continue
        fs[m] = (len(t) - 1) / (float(t[-1]) - float(t[0]))
        ok = fs[m] >= 2 * fmax
        cap.log(f"{'' if ok else '⚠ '}{m} 實際取樣率 {fs[m] / 1e6:.4g} MS/s（看得到 {fs[m] / 2e6:.4g} MHz）"
                + ("" if ok else f"：不到最高注入頻率 {fmax / 1e6:g} MHz 的 2 倍 → 超過的頻點這台頻譜不能用"))


def fft_restore(cap, st):
    """F 槽位還原成開始前的設定（原本沒顯示的關掉）"""
    c = st.get("fft")
    if not c:
        return
    for it in c["items"]:
        d, slot = c["devs"][it["scope"]], it["slot"]
        o = c["old"].get((it["scope"], slot)) or {}
        try:
            c["F"].view_off(d.write, slot)
            getattr(c["F"], "zoom_reset", lambda *_a: None)(d.write, slot)
            for k in _MKEYS:
                v = str(o.get(k) or "").strip()
                if not v:
                    continue
                if k == "View":
                    on = v.lower() in ("true", "-1", "1", "on", "yes")
                    d.write(f"VBS 'app.Math.{slot}.View = {on}'")
                else:
                    d.write(f"VBS 'app.Math.{slot}.{k} = \"{v}\"'")
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ {d.ln.model} {slot} 還原失敗：{e}")
    st["fft"] = None


def read_scope(cap, st, s_ok=True):
    """剛擷取完 → 讀回示波器算好的 FFT → measure 的 scope（沒開示波器 FFT → None）。
    某一根讀不到 → 之後不再讀那一根（免得每個頻點都等逾時），改用本機 FFT，log 寫原因"""
    from .capture import wait_idle
    from .lecroy import ScopeError, first_block, parse_wavedesc
    c = st.get("fft")
    if not c:
        return None
    out = {}
    for it in c["items"]:
        x = out[it["sig"]] = {"slot": it["slot"], "spec": None, "unit": "", "err": it.get("err") or ""}
        ln = c["devs"][it["scope"]].ln
        if x["err"]:
            continue
        if it["scope"] == "B" and not s_ok:
            x["err"] = "輔示波器這次沒擷取到"
            continue
        try:
            for k in (0, 1):                                   # 0.152（12-17 實機）：8208HD 偶爾回空波形／整段飽和（GPIO 讀成 8 V）→ 重讀一次
                try:
                    f, a, meta = parse_wavedesc(first_block(ln.call(lambda d, sl=it["slot"]: d.read_raw_wave(sl))))
                    if len(a) >= 8 and float(np.mean(a >= np.max(a))) > 0.5:   # 一半以上頂在最大值；不可用 saturated()：正常頻譜大多數點都在同一個底噪值
                        raise ScopeError("讀值整段飽和，不是真的振幅")
                    break
                except ScopeError as e:
                    if k:
                        x["err"] = f"示波器 {it['scope']} {it['slot']} FFT 這次讀不到：{e}"
                        break
                    wait_idle(ln)
            if x["err"]:                                       # 偶發：只有這一次改用本機 FFT，下個頻點照讀
                cap.log(f"⚠ Test ID 7 {it['sig']}：{x['err']} → 這次改用本機 FFT")
                continue
            if len(f) < 4:
                raise RuntimeError("頻譜點數不足")
            fs = (st.get("fs") or {}).get(ln.model)
            if fs and float(f[-1]) - float(f[0]) < 0.25 * fs:      # 0.151：Zoom 沒還原 → 讀回只有一小段，不能拿來比
                raise RuntimeError(f"只讀回 {float(f[0]):.4g}–{float(f[-1]):.4g} Hz 一段（不是全頻）")
            x["spec"], x["unit"] = (f, a), meta.get("vunit") or ""
        except Exception as e:  # noqa: BLE001
            if cap.stop_evt.is_set():
                raise
            x["spec"] = None
            it["err"] = x["err"] = f"示波器 {it['scope']} {it['slot']} FFT 讀回失敗：{e}"
            cap.log(f"⚠ Test ID 7 {it['sig']}：{it['err']} → 這一路之後改用本機 FFT")
            ln.wait_up(30.0, cap.stop_evt)
    return out


def spectra(sigs, scope):
    """一次擷取 → id7base 的頻譜格式 {訊號: {"scope", "unit", "pc", "err"}}"""
    out = {}
    for s in FFT_SIGS:
        w, x = (sigs or {}).get(s), (scope or {}).get(s) or {}
        if w is None and not x:
            continue
        out[s] = {"scope": x.get("spec"), "unit": x.get("unit") or "", "err": x.get("err") or "",
                  "pc": spectrum(w[0], w[1]) if w is not None else None}
    return out


def wl_begin(cap, fill=False):
    """找碟（fill：讀的話先寫一段）＋啟動 fio → (host, ok, 說明)"""
    host, why = _host(cap)
    if host is None:
        return None, False, why
    devs = wl_devs(getattr(cap, "_n7_nv", None) or getattr(cap, "_pre_nvme", None))
    if not devs:                                           # 還沒認過碟（開始前沒認碟）→ 直接列一次
        try:
            from . import nvmehost as NH
            devs = wl_devs({"drives": NH.list_drives(host)})
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ Workload 找碟失敗：{e}")
    if fill:
        cap._n7_fill = wl_fill(cap, host, devs)            # 寫不成 → 已提醒，讀照跑；報告「Workload 條件」照實寫
    p = (getattr(cap, "_n7", None) or {}).get("p")
    ok, why = wl_start(host, devs, log=cap.log, p=p)
    dev = re.search(r"/dev/nvme\d+n\d+", str(why)) if ok else None
    cap._n7_cmd = wl_cmd(dev.group(), p is not None and wl_read(p)) if dev else None      # 0.167：報告寫實際下的指令
    return host, ok, why


def levels(sigs):
    """一次擷取 → {訊號: {"vpp_mv", "mean", "min"}}（有／無 noise 比對用，不算頻譜）"""
    out = {}
    for s, w in (sigs or {}).items():
        y = np.asarray(w[1], float)
        if len(y) >= 2 and np.isfinite(y).all():
            out[s] = {"vpp_mv": float(y.max() - y.min()) * 1e3, "mean": float(y.mean()), "min": float(y.min())}
    return out


def levels_avg(rows):
    """幾次沒打 noise 的 levels → 一份：Vp-p、平均取平均，最低取最低"""
    out = {}
    for s in dict.fromkeys(k for r in rows for k in r):
        v = [r[s] for r in rows if s in r]
        out[s] = {"vpp_mv": float(np.mean([x["vpp_mv"] for x in v])), "mean": float(np.mean([x["mean"] for x in v])),
                  "min": min(x["min"] for x in v), "n": len(v)}
    return out


def _base_shots(cap, st, seq, prog, B, folder, name, wpre):
    """沒打 noise 連抓 B.SHOTS 次 → (原始 FFT 平均, levels 平均)"""
    from .capture import Stopped
    ms, ss = cap.links["master"], cap.links["slave"]
    shots, lv = [], []
    for k in range(B.SHOTS):
        try:
            waves, _f, _p, _s, _t, s_ok = _shot(cap, seq, f"{name} {k + 1}／{B.SHOTS}", folder, wpre, prog, main=True, save=k == 0)
            fs_check(cap, st, waves)
            sigs = named(waves, cap.cfg["chans"], ms.model, ss.model)
            if st.get("rb"):
                vm = rb_vin_check(st, sigs, wl="Workload" in name)
                if vin_low(st, vm):
                    cap.log(f"⚠ {name}：{vin_low(st, vm)} → 只警告，不停")
                elif k == 0:
                    cap.log(f"ripple board 供電（{name}）：VIN 平均 {vm:.3f} V（{st['vin']:g} V ±{RB_TOL * 100:g} % 內）")
            sigs = drop_bad(cap, sigs, ph=f"{name} {k + 1}")
            lv.append(levels(sigs))
            shots.append(spectra(sigs, read_scope(cap, st, s_ok)))
        except Stopped:
            raise
        except Exception as e:  # noqa: BLE001
            if cap.stop_evt.is_set() or (st.get("rb") and "ripple board 供" in str(e)):
                raise
            cap.log(f"⚠ {name} 第 {k + 1} 次擷取失敗：{type(e).__name__}: {e}")
            for ln in (ms, ss):
                ln.wait_up(30.0, cap.stop_evt)
    base = B.average(shots)
    ok = [s for s, d in base.items() if d["scope"] is not None or d["pc"] is not None]
    cap.log(f"{name}：{len(shots)} 次平均，讀到 {len(ok)} 路（{'、'.join(ok) or '無'}）")
    try:
        B.save_spectra(folder, base)
    except OSError as e:
        cap.log(f"⚠ {name} CSV 存檔失敗：{e}")
    return base, levels_avg(lv)


def baseline(cap, st, seq, prog):
    """0.150（同 All in Test id7base）：第一個頻點前，T3AFG OFF、VIN 只有 DC → 各路 FFT 連抓 3 次平均，存「原始FFT」。
    0.161（12-17 使用者：「workload也要有無noise on ，才可比對」）：要跑 Workload 時，再抓一組「有跑 Workload、沒打 noise」
    （存「原始FFT_Workload」＋寫入速度）→ 之後 Idle 比 Idle、Workload 比 Workload。抓不到 → 比對 N/A，測試照跑"""
    import os
    from .capture import Stopped
    if st.get("base") is not None:
        return
    st["base"], st["base_wl"], st["ref"], st["wl_perf0"] = {}, {}, {}, None
    B = _BS()
    if B is None:
        cap.log("⚠ 這台的 All in Test 太舊（沒有 u2core/id7base）→ 原始 FFT 比對 N/A；請更新 All in Test")
        return
    folder = os.path.join(cap.run_dir, "原始FFT")
    os.makedirs(folder, exist_ok=True)
    prog("waiting", msg=f"原始 FFT：沒注入、沒跑 Workload，停留 {st['dwell']:g} s")
    if cap.stop_evt.wait(st["dwell"]):
        raise Stopped()
    st["base"], st["ref"]["Idle"] = _base_shots(cap, st, seq, prog, B, folder, "原始 FFT（Idle，沒打 noise）", "ID07_Baseline_")
    if not st.get("wl"):
        return
    host, ok, why = wl_begin(cap, fill=wl_read(st.get("p")))
    if not ok:
        cap.log(f"⚠ 原始 FFT（Workload，沒打 noise）抓不到：{why} → Workload 段比對 N/A")
        return
    t0 = time.monotonic()
    try:
        if cap.stop_evt.wait(WARMUP_S):
            raise Stopped()
        fw = os.path.join(cap.run_dir, "原始FFT_Workload")
        os.makedirs(fw, exist_ok=True)
        st["base_wl"], st["ref"]["Workload"] = _base_shots(cap, st, seq, prog, B, fw, "原始 FFT（Workload，沒打 noise）", "ID07_BaselineWL_")
    finally:
        st["wl_s0"] = round(time.monotonic() - t0, 1)
        st["wl_perf0"], note = wl_stop(host)
        cap.log(f"Workload（沒打 noise）結束 → {st['wl_perf0'] if st['wl_perf0'] else note}")


def ref_text(ph, lv, ref):
    """log：「Workload 有／無 noise：VIN 平均 3.190／3.195 V、最低 …；Vp-p mV VBUS 160／117、…」"""
    if not ref or not lv:
        return ""
    v0, v1 = ref.get("VIN"), lv.get("VIN")
    a = [f"VIN 平均 {v1['mean']:.3f}／{v0['mean']:.3f} V、最低 {v1['min']:.3f}／{v0['min']:.3f} V"] if v0 and v1 else []
    b = [f"{s} {lv[s]['vpp_mv']:.0f}／{ref[s]['vpp_mv']:.0f}" for s in ("VIN",) + RAILS if s in lv and s in ref]
    return f"{ph} 有／無 noise：" + "；".join(a + (["Vp-p mV " + "、".join(b)] if b else []))


REF_HEAD = ["Case", "Frequency", "狀態", "VIN 平均 V", "VIN 最低 V", "VIN Vp-p"] + [f"{s} Vp-p" for s in RAILS] + ["Workload MB/s"]


def ref_rows(results):
    """報告表「有／無 noise 比對」：每個頻點 Idle、Workload 各一列，格子 = 無 noise → 有 noise（Vp-p 單位 mV）"""
    SV, rows = _SV(), []
    for r in results or []:
        if r.get("freq_hz") is None or r.get("na"):
            continue
        for ph in ("Idle", "Workload"):
            lv, ref = (r.get("levels") or {}).get(ph), (r.get("ref") or {}).get(ph)
            if not lv or not ref:
                continue

            def c(sig, k, fmt, lv=lv, ref=ref):
                a, b = (ref.get(sig) or {}).get(k), (lv.get(sig) or {}).get(k)
                return f"{'—' if a is None else format(a, fmt)} → {'—' if b is None else format(b, fmt)}"
            k_ = "write" if (r.get("wl_perf") or {}).get("write") else "read"
            p0, p1 = (r.get("wl_perf0") or {}).get(k_), (r.get("wl_perf") or {}).get(k_)
            rows.append([f"{int(r['case']):02d}" if r.get("case") is not None else NA, SV.id7_freq_text(r["freq_hz"], r.get("freq_label")), ph,
                         c("VIN", "mean", ".3f"), c("VIN", "min", ".3f"), c("VIN", "vpp_mv", ".0f")]
                        + [c(s, "vpp_mv", ".0f") for s in RAILS]
                        + [f"{p0:.0f} → {p1:.0f}（{(p1 / p0 - 1) * 100:+.1f} %）" if ph == "Workload" and p0 and p1 else "—"])
    return rows


def vin_vpp(sigs):
    w = (sigs or {}).get("VIN")
    if w is None:
        return None
    y = np.asarray(w[1], float)
    y = y[np.isfinite(y)]
    return float(y.max() - y.min()) * 1e3 if len(y) >= 10 else None


def inject_check(meas_mv, target_mv):
    """→ (到位?, 說明)；同 vinsv.id7_inject_check（0.5–1.5 倍：工具預設，非規範值）"""
    return _SV().id7_inject_check(meas_mv, target_mv)


def worst_atten(ffts):
    c = [(f["atten_db"], f["src"]) for f in ffts or [] if f.get("atten_db") is not None]
    return min(c) if c else None


def phase_text(ph, d):
    """log 一行：「Idle：VIN 118 mVpp；最小衰減 VBUS 0.8 dB」"""
    if not d.get("ffts"):
        return f"{ph}：{d.get('note') or 'N/A'}"
    parts = []
    v = (d.get("vpp") or {})
    if any(f.get("slot") for f in d["ffts"]):
        n_ = sum(1 for f in d["ffts"] if (f.get("scope") or {}).get("amp_peak") is not None)
        parts.append(f"示波器 FFT {n_} 路")
    B = _BS()
    if B is not None and any(f.get("base") for f in d["ffts"]):
        x = B.worst(d["ffts"])
        if x:
            parts.append(f"對原始 FFT 增量最大 {x[0]} {x[1]:+.1f} dB")
    w = worst_atten(d["ffts"])
    if w:
        parts.append(f"相對 VIN 衰減最小 {w[1]} {w[0]:.1f} dB")
    amps = [f"{f['src']} {(f.get('pc') or {}).get('amp_at_inj') * 1e3:.3g}" for f in d["ffts"]
            if (f.get("pc") or {}).get("amp_at_inj") is not None]
    if amps:
        parts.append("注入頻率處 mVpk：" + "、".join(amps[:6]) + ("…" if len(amps) > 6 else ""))
    elif v:
        parts.append("Vpp mV：" + "、".join(f"{k} {x:.1f}" for k, x in list(v.items())[:5]))
    return f"{ph}：" + ("；".join(parts) or "沒有讀值")


# ------------------------------------------------------------------ 認碟／PCIe link（噪訊中，主機開著）
def link_of(nv):
    """認碟結果 → All in Test link 字串「32.0 GT/s x4 · bound」（vinsv.id7_link_parts 看得懂）；沒有結果 → None"""
    from . import nvmecheck as NV
    if not nv:
        return None
    ds = nv.get("drives") or []
    if not ds:
        return " · unbound" if nv.get("result") not in (None, "", NV.ERR) and not nv.get("found") else None
    lk = str(ds[0].get("link") or nv.get("link") or "")
    m_s = re.search(r"([\d.]+)\s*GT/s", lk)
    m_w = re.search(r"\bx\s*(\d+)", lk, re.I)
    core = " ".join(x for x in ((f"{m_s.group(1)} GT/s" if m_s else ""), (f"x{m_w.group(1)}" if m_w else "")) if x)
    return f"{core or lk or '?'} · bound"


def link_verdict(nv):
    """→ (link_rec, link_disp, 說明)：噪訊中主機開著 rescan 認到、link 沒降、沒做 link reset = PASS"""
    from . import nvmecheck as NV
    SV = _SV()
    if not nv:
        return NA, NA, "沒有啟用自動認碟（④）→ 噪訊中 link N/A"
    rec, disp, note = SV.id7_format_link(link_of(nv))
    r = nv.get("result")
    if nv.get("link_reset"):
        return "FAIL", "FAIL — 噪訊中掉碟（link reset 後才認到）", f"噪訊中 rescan 認不到，PCIe link reset 後才認到（{nv.get('link') or '—'}）"
    if r == NV.ERR:
        return NA, NA, f"認碟指令失敗：{nv.get('detail') or ''}"
    if r and r != NV.OK:
        return "FAIL", f"FAIL — {r}", f"噪訊中認碟 {r}（{nv.get('detail') or nv.get('link') or '—'}）"
    return rec, disp, note


def cycle_verdict(after, noise=None):
    """0.149 注入關掉後認碟（同 All in Test _id7_recognize）→ (cycle_rec, 說明)：
    rescan 認到 = PASS；要 link reset 才認到、要重開主機、或認不到 = FAIL（碟在噪訊中掉了；重開只為了下一個頻點）"""
    from . import nvmecheck as NV
    if not after:
        return (NA, "注入關掉後沒有認碟（沒啟用 ④ 自動認碟）") if noise is None else (NA, "注入關掉後沒認碟（使用者停止）")
    r = after.get("result")
    lr, rb = after.get("link_reset"), after.get("reboot")
    if r == NV.ERR:
        return NA, f"注入關掉後認碟指令失敗：{after.get('detail') or ''}"
    if lr and r == NV.OK:
        after["_recover"] = "link reset"
        return "FAIL", "注入關掉後 rescan 認不到；link reset 後認到（碟在噪訊中掉了，不用重開主機）"
    if rb is not None:
        after["_recover"] = "PWR_SW 重開主機"
        back = rb.get("ok") and rb.get("after") == NV.OK
        return "FAIL", ("注入關掉後 rescan／link reset 都認不到；PWR_SW 重開主機（OS 關機 → PWR_SW 開機）後"
                        + ("認到（碟在噪訊中掉了；重開只為了下一個頻點）" if back else
                           f"也認不到（{rb.get('msg') or rb.get('after') or '—'}）"))
    if r == NV.OK:
        return "PASS", "注入關掉後重掃認到碟"
    return "FAIL", f"注入關掉後認不到碟（{r}；{after.get('detail') or after.get('link') or '—'}）"


# ------------------------------------------------------------------ Workload（fio，Linux 測試主機）
WL_FALLBACK_CMD = ("sudo -n mkdir -p /var/lib/u2agent && cd /var/lib/u2agent && sudo -n fio --name=wl --filename={dev} --rw=write "
                   "--bs=128k --ioengine=libaio --iodepth=32 --direct=1 --time_based --runtime=3600 --output=/tmp/plp_wl.log")


WL_READ_NAME = "Seq Read 128K QD64"
WL_FILL_GB = 40          # 讀之前先寫這麼多：沒寫過的區域，SSD 直接回 0、不讀 NAND，速度和耗電都不是真的
WL_READ_CMD = ("sudo -n mkdir -p /var/lib/u2agent && cd /var/lib/u2agent && sudo -n fio --name=wl --filename={dev} --rw=read "
               f"--bs=128k --ioengine=libaio --iodepth=64 --direct=1 --size={WL_FILL_GB}G --time_based --runtime=7200 --output=/tmp/plp_wl.log")
WL_FILL_CMD = ("cd /tmp && sudo -n fio --name=fill --filename={dev} --rw=write --bs=128k --ioengine=libaio --iodepth=32 --direct=1 "
               f"--size={WL_FILL_GB}G --output=/tmp/u2_id7_fill.log; echo RC=$?")


def wl_read(p):
    """Workload 種類：R（預設）= Seq Read 128K 全速；W = 以前的 Seq Write 128K QD32"""
    return not str((p or {}).get("wl_rw", "R")).strip().upper().startswith(("W", "寫"))


def wl_name(p):
    return WL_READ_NAME if wl_read(p) else WL_NAME


def wl_secs(p):
    """每個頻點 Workload 跑幾秒（noise 全程蓋住）；空白／0 → 擷取＋FFT＋查 link 做完就停（以前的做法，約 35 s）"""
    try:
        return min(max(float(str((p or {}).get("wl_s", "300")).strip() or 0), 0.0), 7000.0)
    except ValueError:
        return 0.0


def wl_cmd(dev, read=False):
    """Workload 指令 ＋ JSON 輸出（vinsv.id7_wl_cmd → /tmp/u2_id7_wl.json）。寫：All in Test 共用清單的「Seq Write 128K QD32」；
    讀（0.164）：Seq Read 128K QD64，只讀開頭 WL_FILL_GB（wl_fill 先寫過），time_based 一直繞"""
    if not re.fullmatch(r"/dev/nvme\d+n\d+", str(dev or "")):
        raise ValueError(f"Workload 碟要是 /dev/nvmeXnY：{dev}")
    SV = _SV()
    from u2core import scripts as SC
    if read:
        cmd = WL_READ_CMD
    else:
        try:
            cmd = dict(SC.workloads()).get(WL_NAME) or WL_FALLBACK_CMD
        except Exception:  # noqa: BLE001
            cmd = WL_FALLBACK_CMD
    c = SC.fmt(cmd, {"dev": dev})
    return SV.id7_wl_cmd(c) or c


def wl_pick(host, devs):
    """→ (碟, 略過的原因 list)；系統碟保護：有分割區或掛載點不碰（cdm.guard_cmd）"""
    from . import cdm as CD
    why_all = []
    for dev in [devs] if isinstance(devs, str) else [d for d in (devs or []) if d]:
        try:
            _rc, out, _e = host.run(CD.guard_cmd(dev), 20)
            ok, why = CD.guard_ok(out)
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"系統碟檢查失敗：{e}"
        if ok:
            return dev, why_all
        why_all.append(f"{dev}：{why}")
    return None, why_all


def wl_fill(cap, host, devs):
    """讀 Workload 開跑前：先把要讀的區域寫一次（約 30 s）→ 成功?"""
    dev, why = wl_pick(host, devs)
    if dev is None:
        cap.log(f"⚠ 讀之前要先寫 {WL_FILL_GB} GB，沒有可寫的碟：{'；'.join(why) or '沒認到碟'}")
        return False
    cap.log(f"先寫 {WL_FILL_GB} GB 到 {dev} 開頭（之後 {WL_READ_NAME} 讀這一段，才會真的讀 NAND）")
    try:
        _rc, out, _e = host.run(WL_FILL_CMD.format(dev=dev), 300)
    except Exception as e:  # noqa: BLE001
        cap.log(f"⚠ 寫入失敗：{e}")
        return False
    ok = "RC=0" in str(out)
    cap.log("寫完，開始抓基準" if ok else f"⚠ 寫入沒有成功（{str(out).strip()[-160:]}）→ 讀取速度可能不是真的")
    return ok


# ------------------------------------------------------------------ 0.164 掉碟即時同步（12-17 使用者：「Disk lose 上方資訊沒跟著同步更新」「要同步」）
WATCH_S = 3.0


def live_cmd(dev):
    c = re.sub(r"n\d+$", "", str(dev).rsplit("/", 1)[-1])
    n = str(dev).rsplit("/", 1)[-1]
    return (f"echo S=$(cat /sys/class/nvme/{c}/state 2>/dev/null); echo V=$(cat /sys/class/nvme/{c}/device/current_link_speed 2>/dev/null); "
            f"echo W=$(cat /sys/class/nvme/{c}/device/current_link_width 2>/dev/null); echo B=$(cat /sys/class/block/{n}/size 2>/dev/null)")


def live_judge(out):
    """live_cmd 的輸出 → 掉碟原因；正常 → ""；看不懂（agent 沒回完整）→ None"""
    v = dict(m.groups() for m in re.finditer(r"^([SVWB])=(.*)$", str(out or ""), re.M))
    if set(v) != set("SVWB"):
        return None
    v = {k: x.strip() for k, x in v.items()}
    if not v["S"] and not v["B"]:
        return "裝置不見了（/sys/class/nvme 沒有）"
    if v["W"].lstrip("x").isdigit() and int(v["W"].lstrip("x")) > 32 or "unknown" in v["V"].lower():
        return f"PCIe 讀不到（link {v['V'] or '?'} x{v['W'].lstrip('x') or '?'}）"
    if v["S"] and v["S"] != "live":
        return f"控制器狀態 {v['S']}"
    if v["B"] in ("", "0"):
        return "容量變 0"
    return ""


def watch_start(cap, st):
    """整輪測試背景每 WATCH_S 秒看一次碟（只讀 sysfs，不 rescan）→ 掉了／回來就 emit("nvme_live")，上方橫幅馬上更新"""
    import threading
    st["live_bad"], st["watch_stop"] = "", threading.Event()
    if _host(cap)[0] is None:
        return
    stop = st["watch_stop"]

    def work():
        while not stop.wait(WATCH_S):
            dev = next(iter(wl_devs(getattr(cap, "_n7_nv", None) or getattr(cap, "_pre_nvme", None))), None)
            if dev is None:
                continue
            try:
                h = _host(cap)[0]
                why = live_judge(h.run(live_cmd(dev), 8)[1]) if h is not None else None
            except Exception:  # noqa: BLE001      測試主機斷線／忙 → 這次不判
                why = None
            if why is None or why == st["live_bad"] or stop.is_set():
                continue
            if bool(why) != bool(st["live_bad"]):
                cap.log(f"✗ 掉碟（即時）：{dev} {why}" if why else f"✓ 碟回來了（即時）：{dev}")
            st["live_bad"] = why
            cap.emit("nvme_live", {"ok": not why, "dev": dev, "why": why})
    st["watch"] = threading.Thread(target=work, name="id7-watch", daemon=True)
    st["watch"].start()


def watch_stop(st):
    if (st or {}).get("watch_stop") is not None:
        st["watch_stop"].set()


def wl_hold(cap, st, t0, prog, tag):
    """Workload 從 t0 起跑滿 wl_secs（noise 一直開著）；掉碟 → 提早結束，讓後面的認碟去判 → 實際秒數"""
    from .capture import Stopped
    want = wl_secs(st["p"])
    while time.monotonic() - t0 < want:
        if st.get("live_bad"):
            cap.log(f"⚠ {tag}：Workload 第 {time.monotonic() - t0:.0f} s 掉碟（{st['live_bad']}）→ 不等滿 {want:g} s")
            break
        prog("waiting", msg=f"{tag}：noise ＋ Workload {time.monotonic() - t0:.0f}／{want:g} s")
        if cap.stop_evt.wait(min(1.0, max(0.05, want - (time.monotonic() - t0)))):
            raise Stopped()
    return time.monotonic() - t0


def wl_dev(nv):
    """認碟結果裡第一顆碟的裝置節點（/dev/nvmeXnY）"""
    for d in (nv or {}).get("drives") or []:
        dev = str(d.get("dev") or "")
        if re.fullmatch(r"/dev/nvme\d+n\d+", dev):
            return dev
    return None


def wl_devs(nv):
    """認碟結果裡所有 NVMe 裝置節點（/dev/nvmeXnY，照順序）"""
    out = []
    for d in (nv or {}).get("drives") or []:
        dev = str(d.get("dev") or "")
        if re.fullmatch(r"/dev/nvme\d+n\d+", dev) and dev not in out:
            out.append(dev)
    return out


def wl_start(host, devs, log=None, p=None):
    """→ (True, 名稱（碟）) 已在背景跑；(False, 原因)。devs 照順序試，系統碟保護沒過就試下一顆
    （測試主機的系統碟也是 NVMe 時不會挑到它）"""
    rd = p is not None and wl_read(p)
    name = WL_READ_NAME if rd else WL_NAME
    if host is None:
        return False, "沒有測試主機連線"
    if getattr(host, "is_windows", False):
        return False, "Win11 測試主機：Workload 用 Linux fio，這版不跑（Idle 照量）"
    h = getattr(host, "h", None)
    if h is None or not hasattr(h, "start_bg"):
        return False, "測試主機 agent 不支援背景工作（模擬／舊版）"
    if not ([devs] if isinstance(devs, str) else [d for d in (devs or []) if d]):
        return False, "沒認到 DUT 碟（/dev/nvmeXnY）"
    dev, why_all = wl_pick(host, devs)
    if dev is None:
        return False, "；".join(why_all)
    try:
        h.start_bg(wl_cmd(dev, rd), 7200)
    except Exception as e:  # noqa: BLE001
        return False, f"Workload 啟動失敗（{dev}）：{e}"
    if log:
        log(f"Workload「{name}」背景開始：{dev}" + (f"（略過 {'；'.join(why_all)}）" if why_all else ""))
    return True, f"{name}（{dev}）"


FIO_IO_ERR = {5: "EIO", 6: "ENXIO", 19: "ENODEV", 61: "ENODATA", 84: "EILSEQ", 110: "ETIMEDOUT", 121: "EREMOTEIO"}


def fio_error(out):
    """fio JSON 的 job error → 碟的 I/O 錯誤（「讀寫錯誤 EIO」）；沒有／不是碟的（例如 SIGINT 停下來）→ ''"""
    for m in re.finditer(r'"error"\s*:\s*(\d+)', str(out or "")):
        if int(m.group(1)) in FIO_IO_ERR:
            return f"讀寫錯誤 {FIO_IO_ERR[int(m.group(1))]}"
    return ""


def wl_stop(host, err=None):
    """SIGINT 停 fio → 等背景結束 → 讀 JSON → (perf dict or None, 說明)；err 給 list → 有 I/O 錯誤就放進去"""
    SV = _SV()
    h = getattr(host, "h", None)
    try:
        host.run(SV.ID7_WL_STOP, 15)
        r = h.wait_bg(30) if h is not None and hasattr(h, "wait_bg") else None
        note = "fio 停止逾時（已強制終止）" if r is not None and getattr(r, "rc", 0) == -1 else ""
        _rc, out, _e = host.run(SV.ID7_WL_READ, 20)
        if err is not None and fio_error(out):
            err.append(fio_error(out))
        perf = SV.id7_fio_parse(out)
        if perf:                                           # 只讀／只寫：另一邊是 0 → 當成沒有（報告才不會拿 0 去比）
            perf = {k: (v or None) for k, v in perf.items()}
            if not (perf.get("write") or perf.get("read")):
                perf = None
    except Exception as e:  # noqa: BLE001
        return None, f"讀 fio 結果失敗：{e}"
    if perf is None:
        return None, note or "fio JSON 讀不到 bw → N/A"
    return perf, note or "fio JSON bw_bytes（Workload 擷取期間平均）"


# ------------------------------------------------------------------ 結果（info.json → All in Test results 結構 → 報告表）
def result_for_report(n7):
    """info.json["noise7"] → All in Test _id7_run 的一個 result（vinsv.id7_official_tables 用）"""
    r = dict(n7 or {})
    try:
        r["case"] = int(r.get("case"))
    except (TypeError, ValueError):
        r["case"] = None
    return r


def results_from_caps(caps):
    """各次 info.json 的 noise7 → results（照頻率、序號排：50K–65K 編號是 30–34，要接在 47K 後面；同一個 case 跑多輪 → 每輪一列）"""
    out, after = [], {js.get("seq"): js.get("nvme_after") for js in caps or []}
    for js in caps or []:
        n7 = js.get("noise7")
        if n7:
            r = result_for_report(n7)
            r["ssd_temp"], r["ssd_hot"] = ssd_heat(js.get("nvme"))          # 0.167：效能要跟碟溫一起看
            a = after.get((js.get("seq") or 0) - 1)
            if r.get("pre") is None and a and a.get("result"):              # 0.168 以前沒有這一步 → 上一個頻點關 noise 後那次（隔約 1 s）
                r["pre"] = f"{a['result']} {a.get('link') or ''}".strip() + "（上一個頻點結束時）"
            out.append((n7.get("case") if n7.get("case") is not None else 999, js.get("seq") or 0, r))
    return [r for _c, _s, r in sorted(out, key=lambda x: (x[2].get("freq_hz") or 0.0, int(x[0]) if str(x[0]).isdigit() else 999, x[1]))]


def ssd_heat(nv):
    """認碟時的 SMART → (碟溫 °C, 過熱？)；過熱 = critical_warning 溫度 bit，或這次「警告溫度時間」比上次多（Workload 中超過 WCTEMP）"""
    h = (nv or {}).get("health") or {}
    a, b = h.get("smart") or {}, ((nv or {}).get("health_prev") or {}).get("smart") or {}
    up = a.get("warn_temp") is not None and b.get("warn_temp") is not None and a["warn_temp"] > b["warn_temp"]
    return a.get("temp"), bool(up or (int(a.get("crit_warn") or 0) & 0x02))


def wl_side(r):
    """這次 Workload 看哪一邊 → "write"／"read"；沒有效能 → None"""
    p = (r or {}).get("wl_perf") or {}
    return "write" if p.get("write") else "read" if p.get("read") else None


def wl_text(r):
    """報告「Workload」：「Read 10217 MB/s」；沒有數字 → 原因"""
    k = wl_side(r)
    return f"{k.capitalize()} {r['wl_perf'][k]:.0f} MB/s" if k else ((r or {}).get("wl_note") or NA)


def perf_base(results):
    """沒打 noise 的效能基準 = 開跑前那一次（wl_perf0）。不用 Initial：第 1 個跑滿 300 s 的 case，可能過熱降速
    （12-18 實測 8813 MB/s，開跑前 10217 MB/s）→ 拿它當基準會把衰減看成變快。沒有 → {}"""
    return next((r["wl_perf0"] for r in results or [] if r.get("wl_perf0")), None) or {}


WL_COND_HEAD = ["項目", "設定", "說明"]


def fio_opts(cmd):
    """fio 指令 → {"rw": "read", "bs": "128k", …}（只看最後一個 fio；重複的參數後面蓋前面，同 fio）"""
    c = str(cmd or "")
    return {m.group(1): m.group(2) if m.group(2) is not None else "1"
            for m in re.finditer(r"--([\w-]+)(?:=(\S+))?", c[c.rfind("fio --"):] if "fio --" in c else "")}


def wl_cond_table(caps, results):
    """0.167（12-18 使用者「Workload 條件/設定，也要加入報告說明」）：這輪 Workload 怎麼跑 → (標題, 表頭, 列, 選項)；沒跑 → None。
    設定值從實際下的 fio 指令拆出來（改指令時報告自動跟著變）；0.166 以前沒存指令 → 用當輪參數還原，說明欄註明"""
    ran = [(js, js["noise7"]) for js in caps or [] if wl_side(js.get("noise7"))]
    if not ran:
        return None
    js, n7 = ran[0]
    k, rd = wl_side(n7), wl_side(n7) == "read"
    ch = (((js.get("arb") or {}).get("channels") or [{}]) or [{}])[0]
    cmd, saved = next((n["wl_cmd"] for _j, n in ran if n.get("wl_cmd")), None), True
    if not cmd:
        dev = next(iter(wl_devs(js.get("nvme"))), "/dev/nvme0n1")
        cmd, saved = wl_cmd(dev, rd), False
    o = fio_opts(cmd)
    show = " ".join(x for x in cmd[cmd.rfind("fio --"):].split() if not x.startswith("--output"))
    size = str(o.get("size") or "").rstrip("Gg")
    secs = [n["wl_s"] for _j, n in ran if n.get("wl_s")]
    want = wl_secs(ch) if "wl_s" in ch else None
    base, s0 = perf_base(results).get(k), next((n["wl_s0"] for _j, n in ran if n.get("wl_s0")), None)
    fill = next((n["wl_fill_ok"] for _j, n in ran if n.get("wl_fill_ok") is not None), None)
    rows = [["Workload", n7.get("wl_name") or NA, "循序讀，100 % 讀" if rd else "循序寫，100 % 寫"],
            ["fio 指令", show, ("測試時實際下的指令" if saved else "這輪沒有另存指令，用當輪設定還原") + "；省略輸出檔參數"
             + (f"；runtime {o['runtime']} s 只是上限，時間到由工具停止" if o.get("runtime") and want else "")],
            ["Block size", o.get("bs") or NA, "每筆 I/O 大小"],
            ["Queue depth", o.get("iodepth") or NA, f"numjobs {o.get('numjobs') or '1（沒指定 = fio 預設）'}"],
            ["I/O 引擎", f"{o.get('ioengine') or NA}，direct={o.get('direct') or '0'}",
             "direct=1：不經過主機的檔案快取，量到的是碟" if o.get("direct") == "1" else ""],
            ["範圍", f"{o.get('filename') or NA} 開頭 {size} GiB，重複跑" if size else f"{o.get('filename') or NA} 整顆（沒指定 size）",
             "直接對碟讀寫，不經過檔案系統"]]
    if rd:
        rows.append(["開跑前準備", f"先循序寫 {WL_FILL_GB} GiB（128K、QD32）一次" + ("" if fill is not False else " → 沒有成功"),
                     "沒寫過的區域碟會直接回 0、不讀 NAND，速度和耗電都不是真的" if fill is not False else "讀取速度可能不是真的"])
    if secs:
        rows.append(["每頻點時間", (f"設定 {want:g} s；" if want else "") + "實際 " + "–".join(dict.fromkeys(f"{x:.0f}" for x in (min(secs), max(secs)))) + " s",
                     "noise 在 Workload 開始前就打開、停止後才關，全程都有 noise（Initial 不打）"])
    rows += [["跟 Idle 的順序", "先 Idle（不跑 fio）擷取，再跑 Workload", f"fio 啟動後等 {WARMUP_S:g} s 才擷取波形和 FFT"],
             ["效能怎麼算", "fio JSON 讀回：MB/s、IOPS、平均完成延遲", "整段 Workload 的平均；1 MB = 10^6 bytes"],
             ["比較基準", (f"開跑前沒打 noise：{base:.0f} MB/s" + (f"（跑 {s0:.0f} s）" if s0 else "")) if base else "Initial（不打 noise）",
              "不用 Initial 當基準：它跑滿整段時間，可能過熱降速" if base else "這輪沒有開跑前的基準"]]
    return ("Test ID 7 · Workload 條件／設定（工具設定，非規範值）", list(WL_COND_HEAD), rows, {"wrap": {1, 2}})


def tgt_note(caps):
    """0.181：報告「測試說明」寫注入目標是多少、從哪來（M.2）。數字用這輪實際記下的，舊資料（全頻 120）照舊寫；沒有 → ''"""
    t = [(float(n["freq_hz"]), float(n["inj_target_mv"])) for n in ((js.get("noise7") or {}) for js in caps or [])
         if n.get("freq_hz") and n.get("inj_target_mv")]
    if not t or max(v for _f, v in t) >= 500:                 # U.2（960／150 mVpp）不在這裡寫
        return ""
    lo, hi = (sorted({v for f, v in t if (f <= M2_HF_HZ) is k}) for k in (True, False))
    txt = "、".join(f"{a} {'／'.join(f'{x:g}' for x in v)} mVpp" for a, v in
                   ((f"{M2_HF_HZ / 1e3:g} kHz 以下", lo), (f"{M2_HF_HZ / 1e3:g} kHz 以上", hi)) if v)
    if any((js.get("noise7") or {}).get("limit") for js in caps or []):
        txt = f"每個頻點先 {'／'.join(f'{x:g}' for x in sorted(set(lo + hi)))} mVpp 完整測試，碟正常再加大找極限（內部暫定目標 {M2_LF_MV:g} mVpp、{M2_HF_HZ / 1e3:g} kHz 以上 {M2_HF_MV:g} mVpp）"
    return f"VIN 注入目標：{txt}。內部暫定，還沒有 Dell MRD；VIN 實測在目標的 0.5–1.5 倍算到位（工具預設），不到位判 ERROR（測試環境）"


def wl_guide(caps):
    """0.167：首頁「測試說明」的流程／注意（共用版面本來就有這兩格）→ [(鍵, 句子)]；Workload 沒跑 → []"""
    t = wl_cond_table(caps, results_from_caps(caps))
    if not t:
        return []
    c = {r[0]: r[1] for r in t[2]}
    pre = [f"開跑前：{c['開跑前準備']}，再抓一組沒打 noise 的基準"] if "開跑前準備" in c else []
    flow = pre + ["每個頻點：先認碟，碟正常（link 沒降、SMART 沒警告）→ 打 noise → Idle（不跑 fio）擷取波形和 FFT",
                  f"noise 不關，跑 Workload「{c['Workload']}」（block size {c['Block size']}、QD {c['Queue depth']}、{c['I/O 引擎']}；{c['範圍']}）"
                  + (f"，{c['每頻點時間']}" if "每頻點時間" in c else "") + f"；fio 啟動 {WARMUP_S:g} s 後再擷取一次",
                  "Workload 還在跑時查 PCIe link 和 SMART → 停 fio、讀效能 → 關 noise → 再認碟"]
    return [(f"流程 {i}", x) for i, x in enumerate(flow, 1)] + [
        ("注意 1", f"Workload 效能只記錄、不判定。比較基準：{c['比較基準']}"),
        ("注意 2", "碟溫超過 WCTEMP 會降速，變慢不一定是 noise 造成；看「每頻點 Workload 效能」表的過熱欄")]


def perf_key(n7s):
    """首頁「關鍵實測」：「Read 9764–10217 MB/s（最低 -4.4 %）」；同一頻點各輪的範圍，跟開跑前沒打 noise 比"""
    k = next((wl_side(r) for r in n7s or [] if wl_side(r)), None)
    v = [r["wl_perf"][k] for r in n7s or [] if wl_side(r) == k] if k else []
    if not v:
        return ""
    b = perf_base(n7s).get(k)
    return (f"{k.capitalize()} " + "–".join(dict.fromkeys(f"{x:.0f}" for x in (min(v), max(v)))) + " MB/s"
            + (f"（{'最低 ' if len(v) > 1 else ''}{(min(v) / b - 1) * 100:+.1f} %）" if b else ""))


PERF_ROUNDS = 10          # 每頻點效能表：10 輪以內每輪一欄，再多只列平均／最低（表才不會太寬）


def perf_freq_table(results):
    """0.167（12-18 使用者「報告會記錄每頻點 效能」）：一個頻點一列，各輪 MB/s、平均、最低、跟沒打 noise 比、延遲、碟溫
    → (標題, 表頭, 列, 選項)；沒有效能 → None"""
    SV, by = _SV(), {}
    for r in results or []:
        if wl_side(r):
            by.setdefault((r.get("case"), r.get("freq_label")), []).append(r)
    if not by:
        return None
    k = wl_side(next(iter(by.values()))[0])
    base, n = perf_base(results).get(k), max(len(v) for v in by.values())
    rounds = n if n <= PERF_ROUNDS else 0
    head = (["Case", "Frequency"] + [f"第 {i + 1} 輪" for i in range(rounds)] + (["次數"] if not rounds else [])
            + ["平均", "最低", "最低比沒打 noise", "平均延遲 µs", "結束時碟溫 °C（最高）", "過熱"])
    rows = []
    for (case, lab), rs in by.items():
        v = [(r.get("wl_perf") or {}).get(k) for r in rs]
        ok = [x for x in v if x]
        if not ok:
            continue
        lat = [x for x in ((r.get("wl_perf") or {}).get(f"{k}_lat_us") for r in rs) if x]
        tmp = [r["ssd_temp"] for r in rs if r.get("ssd_temp") is not None]
        hot = [str(i + 1) for i, r in enumerate(rs) if r.get("ssd_hot")]
        rows.append([f"{case:02d}" if case is not None else NA, SV.id7_freq_text(rs[0].get("freq_hz"), lab)]
                    + ([f"{x:.0f}" if x else "—" for x in v] + ["—"] * (rounds - len(v)) if rounds else [len(ok)])
                    + [f"{sum(ok) / len(ok):.0f}", f"{min(ok):.0f}", f"{(min(ok) / base - 1) * 100:+.1f} %" if base else NA,
                       f"{sum(lat) / len(lat):.0f}" if lat else NA, f"{max(tmp):g}" if tmp else NA,
                       ("第 " + "、".join(hot) + " 輪") if hot else "無"])
    name = next((r.get("wl_name") for r in results if wl_side(r) and r.get("wl_name")), "")
    return (f"Test ID 7 · 每頻點 Workload 效能（{name}；{k.capitalize()} MB/s；"
            + (f"沒打 noise = 開跑前 {base:.0f} MB/s；" if base else "")
            + "過熱 = 那一輪碟溫超過 WCTEMP，變慢可能是降速、不一定是 noise；只記錄不判定）", head, rows, {})


def fix_perf_tables(tables, results):
    """0.167：All in Test 正式表是照「寫」做的、基準用 Initial → 讀的時候「Sequential」表整張 N/A、降幅跟過熱的 Initial 比。
    這裡只換這三張的內容（All in Test 的報告格式不動）：讀就填讀的數字；有開跑前基準就跟它比"""
    base, k = perf_base(results), next((wl_side(r) for r in results or [] if wl_side(r)), None)
    if not k:
        return tables
    SV, b, out = _SV(), base.get(k), []
    for t, h, rows, o in tables:
        if [x.replace("Read", "Write") for x in h] == SV.ID7_XL_SW_HEAD and k == "read":   # All in Test 0.344 起讀的時候表頭已經是 Read
            h, new = [x.replace("Write", "Read") for x in h], []
            b_ = b or next(((r.get("wl_perf") or {}).get(k) for r in results if r.get("case") == 0), None)
            for r, old in zip(results, rows):
                v = (r.get("wl_perf") or {}).get(k)
                bad = r.get("link_rec") == "FAIL" or r.get("cycle_rec") == "FAIL" or "失敗" in str(r.get("wl_note") or "")
                new.append(list(old[:2]) + [round(v) if v else NA, f"{(v / b_ - 1) * 100:+.2f} %" if v and b_ else NA,
                                            NA if not v else "Error" if bad else "No Error"])
            rows = new
            if b:
                t = t.replace("fio JSON 讀回", "fio JSON 讀回；Degradation 跟開跑前沒打 noise 比")
        elif h == SV.ID7_PERF_HEAD and b:
            i = h.index("與 Initial 差 %")
            h = [x if j != i else "與沒打 noise 差 %" for j, x in enumerate(h)]
            rows = [[x if j != i else (f"{((r.get('wl_perf') or {})[k] / b - 1) * 100:+.1f} %" if (r.get("wl_perf") or {}).get(k) else NA)
                     for j, x in enumerate(row)] for r, row in zip(results, rows)]
        elif h == SV.ID7_PERF_SUM_HEAD and b:
            h = [x.replace("Initial（不加干擾）", "沒打 noise（開跑前）") for x in h]
            t = t.replace("Initial 對注入雜訊各 case", "開跑前沒打 noise 對注入雜訊各 case")
            rows = SV.id7_perf_summary_rows([{"case": 0, "wl_perf": base}] + [r for r in results if r.get("case") != 0])
        out.append((t, h, rows, o))
    return out


SUM_HEAD = ["Case", "Frequency", "打 noise 前認碟", "注入", "VIN 實測 Vpp", "注入到位", "噪訊中 PCIe link", "Idle 相對 VIN 衰減最小",
            "Workload", "判定", "說明"]


def inj_desc(r):
    """報告「注入」：自動補償過的寫 T3AFG 實際輸出（不是寫目標 120 mVpp）"""
    c = (r or {}).get("comp") or {}
    if not c.get("out_v"):
        return (r or {}).get("inj_text") or NA
    return f"T3AFG 正弦 {c['out_v'] * 1e3:.0f} mVpp → VIN " + ("打到最大" if c.get("max") else f"目標 {r.get('inj_target_mv') or 0:g} mVpp")


def vin_desc(r):
    """報告「VIN 實測」：注入頻率成分（不含底噪）＋整體 max−min；舊資料沒有成分 → 只有整體"""
    inj, vpp = (r or {}).get("vin_inj_mv"), (r or {}).get("vin_vpp_mv")
    if inj is None:
        return NA if vpp is None else f"{vpp:.1f} mVpp"
    return f"{inj:.1f} mVpp" + ("" if vpp is None else f"（整體含底噪 {vpp:.0f}）")


def conclusion_notes(results):
    """報告結論要補的話（PASS 只代表 link／認碟沒掉，不代表注入量夠、也不代表跑過 Workload）→ [句子]"""
    res = [r for r in results or [] if r.get("rec") != NA or r.get("comp")]
    if not res:
        return []
    out = []
    low = {}
    for r in res:
        v, t = r.get("vin_inj_mv"), r.get("inj_target_mv")
        if v is not None and t and v < 0.9 * t:
            low.setdefault((r.get("freq_label"), t), []).append(v)
    if low:
        t = next(iter(low))[1]
        out.append(f"VIN 注入不到 {t:g} mVpp 的有 {len(low)} 個頻點（" + "、".join(f"{f} {min(v):.0f}" for (f, _t), v in low.items()) + " mVpp）")
    fix = [r for r in res if r.get("pre_fix")]
    if fix:
        out.append(f"打 noise 前碟不正常、救回後才打的有 {len(fix)} 次（" + "、".join(dict.fromkeys(str(r.get("freq_label")) for r in fix)) + "）")
    lows = [r for r in res if r.get("vin_low")]
    if lows:
        v = min((r.get("vin_dc") or {}).get("Workload", {}).get("mean") or 99 for r in lows)
        out.append(f"Workload 時 VIN 平均低於 −5 % 的有 {len(lows)} 點（最低 {v:.3f} V，供電線壓降）")
    from . import noise7lim as LM
    out += LM.conclusion(res)
    if not any(r.get("wl_perf") for r in res):
        why = next((str(r["wl_note"]).split("：", 1)[-1] for r in res if r.get("wl_note")), "")
        out.append("只驗證 Idle，Workload 沒有跑" + (f"（{why}）" if why else ""))
    return out


def summary_rows(results):
    """本工具的一頁總表：每個 case 一列（注入、VIN 實測、link、最差衰減、Workload 效能、判定）"""
    SV = _SV()
    rows = []
    for r in results:
        idle = (r.get("phases") or {}).get("Idle") or {}
        w = worst_atten(idle.get("ffts"))
        wl = wl_text(r)
        if r.get("wl_s") and wl_side(r):
            wl += f"（{r['wl_s']:.0f} s）"
        rows.append([f"{int(r['case']):02d}" if r.get("case") is not None else NA,
                     SV.id7_freq_text(r.get("freq_hz"), r.get("freq_label")),
                     (r.get("pre") or NA) + ("（救回）" if r.get("pre_fix") else ""), inj_desc(r), vin_desc(r),
                     r.get("inj_ok") or NA, r.get("link_disp") or NA,
                     NA if w is None else f"{w[1]} {w[0]:.1f} dB", wl, r.get("rec") or NA, r.get("notes") or ""])
    return rows


def report_tables(caps, log=None):
    """報告：本工具總表 ＋ All in Test Test ID 7 正式表（vinsv.id7_official_tables、_id7_fft_table）→ [(標題, 表頭, 列, 選項)]"""
    res = results_from_caps(caps)
    if not res:
        return []
    out = [("Test ID 7 · Noise on VIN 總表（每個頻點：注入、VIN 實測、噪訊中 PCIe link、各 rail 相對 VIN 衰減、Workload）",
            list(SUM_HEAD), summary_rows(res), {"verdict_col": 9, "wrap": {3, 10}})]
    from . import noise7lim as LM
    out += [t for t in (*LM.tables(res), wl_cond_table(caps, res), perf_freq_table(res)) if t]
    rr_ = ref_rows(res)
    if rr_:
        out.append(("Test ID 7 · 有／無 noise 比對（無 noise → 有 noise；Idle 比 Idle、Workload 比 Workload；無 noise = 開跑前 3 次平均，最低取 3 次最低；Vp-p 單位 mV；只記錄不判定）",
                    list(REF_HEAD), rr_, {}))
    try:                                                # 同 All in Test plpspecs 報告：正式表 → 結果表前兩張 → FFT 表
        SV = _SV()
        out += [(t, h, rr, {}) for t, h, rr in SV.id7_official_tables(res)]
        out += [tuple(x) if len(x) == 4 else tuple(x) + ({},) for x in SV.id7_report_tables(res)[:2]]
        out += [tuple(x) if len(x) == 4 else tuple(x) + ({},) for x in SV._id7_fft_table(res)]
        if any("Read" in str(r.get("wl_name")) for r in res):  # 0.164：Workload 是讀 → 「Sequential Write script」標題照實寫
            out = [(t.replace("Sequential Write script", WL_READ_NAME).replace("Sequential Read script", WL_READ_NAME), h, rr, o) for t, h, rr, o in out]
        out = fix_perf_tables(out, res)
        if any(r.get("base_wl") for r in res):                # 0.161：Workload 段的基準不再是「沒跑 Workload」那一份 → 標題照實寫
            fix = (("打 noise 前、沒跑 Workload；", "打 noise 前、Idle；"),
                   ("Workload 段含 Workload 本身的漣波", "Workload 段跟「有跑 Workload、沒打 noise」的原始 FFT 比"))
            out = [(functools.reduce(lambda t_, ab: t_.replace(*ab), fix, t), h, rr, o) for t, h, rr, o in out]
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ Test ID 7 All in Test 正式表失敗：{type(e).__name__}: {e}")
    return out


# ------------------------------------------------------------------ T3AFG 訊號產生器（Link 用的裝置：open／w／q／close）
FG_VIDS = ("0xF4EC", "0xF4ED")          # Siglent（Teledyne T3AFG 同一家代工）；不掃 LeCroy 0x05FF（示波器在用）
FG_IDN_KEYS = ("T3AFG", "SDG")


class T3AFG:
    """Teledyne T3AFG120（Siglent SDG 語法；指令用 u2core.fgen.siglent_commands／output_cmd）"""
    sim = False
    model = "T3AFG"

    def __init__(self, addr="", log=print, ch=1, load="INF", timeout_ms=5000):
        self.addr, self.log, self.ch, self.load = str(addr or "").strip(), log or (lambda *_: None), int(ch or 1), load
        self.timeout_ms, self.inst, self.idn = int(timeout_ms), None, ""
        self.prog = None

    def open(self):
        from . import visa as VI
        rm = VI.rm()
        addr = self.addr
        if not addr or addr.upper() == "AUTO":
            addr = VI.find(FG_VIDS, lambda idn: any(k in idn.upper() for k in FG_IDN_KEYS),
                           log=lambda t: self.log(f"[T3AFG] {t}"))
            if not addr:
                raise ConnectionError("USB 上找不到 T3AFG（確認開機、USB 線；或在 ⚙ 位址填 VISA）")
        try:
            inst = rm.open_resource(addr)
        except Exception as e:  # noqa: BLE001
            if not VI.is_not_found(e):
                raise
            got = VI.find(FG_VIDS, lambda idn: any(k in idn.upper() for k in FG_IDN_KEYS),
                          log=lambda t: self.log(f"[T3AFG] {addr} 找不到，{t}"))
            if not got:
                raise ConnectionError(f"USB 上找不到 T3AFG（{addr}）") from e
            addr = got
            inst = rm.open_resource(addr)
        inst.timeout = self.timeout_ms
        inst.read_termination = inst.write_termination = "\n"
        self.inst, self.addr = inst, addr
        self.idn = self.q("*IDN?")
        if not any(k in self.idn.upper() for k in FG_IDN_KEYS):
            self.close()
            raise RuntimeError(f"{addr} 回應 *IDN? = {self.idn!r}，不是 T3AFG")
        self.output(False)                          # 連線先確保輸出關（安全）
        return self.idn

    def close(self):
        if self.inst is not None:
            try:
                self.inst.close()
            except Exception:  # noqa: BLE001
                pass
        self.inst = None

    def w(self, cmd):
        self.inst.write(cmd)

    def q(self, cmd):
        return str(self.inst.query(cmd)).strip()

    write, query = w, q

    def program(self, freq_hz, vpp, wave="sine"):
        """設定（輸出保持 OFF）→ 讀回 BSWV? 確認頻率／振幅（差 > 1 % → RuntimeError）→ 送出的指令"""
        _u2()
        from u2core import fgen as FG
        cmds = FG.siglent_commands(self.ch, wave, float(freq_hz), float(vpp), self.load)
        for c in cmds:
            self.w(c)
        rb = self.q(f"C{self.ch}:BSWV?")
        got = parse_bswv(rb)
        for k, want in (("FRQ", float(freq_hz)), ("AMP", float(vpp))):
            if got.get(k) is not None and abs(got[k] - want) > 0.01 * abs(want):
                raise RuntimeError(f"T3AFG 讀回 {k} {got[k]:g}（設定 {want:g}）＝ 超出儀器能力被限制")
        self.prog = (float(freq_hz), float(vpp))
        return cmds

    def output(self, on):
        _u2()
        from u2core import fgen as FG
        self.w(FG.output_cmd("T3AFG", self.ch, on))

    def output_state(self):
        _u2()
        from u2core import fgen as FG
        return FG.parse_output_state(self.q(FG.output_query_cmd("T3AFG", self.ch)))


def parse_bswv(text):
    """「C1:BSWV WVTP,SINE,FRQ,1000HZ,…,AMP,0.12V,…」→ {"FRQ": Hz, "AMP": Vpp}"""
    out = {}
    for k in ("FRQ", "AMP"):
        m = re.search(rf"\b{k},\s*([-+0-9.eE]+)", str(text or ""))
        if m:
            try:
                out[k] = float(m.group(1))
            except ValueError:
                pass
    return out


class SimT3AFG(T3AFG):
    """示範模式：輸出 ON → 模擬示波器（lecroy.SimBus.noise）在 VIN 疊這個頻率／振幅（× 注入增益 1）"""
    sim = True

    def __init__(self, addr="", log=print, bus=None, ch=1, load="INF"):
        super().__init__(addr or "USB0::0xF4EC::0x1101::SIMT3AFG::0::INSTR", log, ch, load)
        self.bus = bus
        self.on, self.bswv, self.clock, self.events = False, {}, {}, []

    def open(self):
        self.idn = "Teledyne LeCroy,T3AFG120,SIM00000,1.00"
        self.inst = True
        self.output(False)
        return self.idn

    def close(self):
        self.inst = None

    def w(self, cmd):
        c = str(cmd).strip().upper()
        m = re.match(r"SYST:(DATE|TIME)\s+(\d+)$", c)          # 對時（u2core.timesync Siglent：SYST:DATE yyyymmdd／TIME hhmmss）
        if m:
            self.clock[m.group(1)] = m.group(2)
            return
        m = re.match(r"C\d:BSWV\s+(.*)", c)
        if m:
            self.bswv = parse_bswv(m.group(1))
        m = re.match(r"C\d:OUTP\s+(ON|OFF)$", c)
        if m:
            self.on = m.group(1) == "ON"
            self.events.append((time.monotonic(), self.on))        # 測試用：輸出 ON／OFF 的時間（對 ripple board 繼電器的間隔）
            if self.bus is not None:
                f, a = self.bswv.get("FRQ"), self.bswv.get("AMP")
                self.bus.noise = (f, a) if self.on and f and a else None

    def q(self, cmd):
        c = str(cmd).strip().upper()
        if c == "*IDN?":
            return self.idn
        if c.endswith(":BSWV?"):
            b = self.bswv
            return f"C{self.ch}:BSWV WVTP,SINE,FRQ,{b.get('FRQ', 1000):g}HZ,AMP,{b.get('AMP', 0.1):g}V,OFST,0V"
        if c.endswith(":OUTP?"):
            return f"C{self.ch}:OUTP {'ON' if self.on else 'OFF'},LOAD,HZ,PLRT,NOR"
        m = re.match(r"SYST:(DATE|TIME)\?$", c)
        if m:
            return self.clock.get(m.group(1), "")
        return ""


# ------------------------------------------------------------------ 頻譜圖（本機 FFT；報告每個 case 一張／段）
SPEC_COLORS = {"VIN": "#cf222e", "VBUS": "#bc4c00", "BUSPG": "#8250df", "CORE": "#1a7f37", "DDRVPP": "#0969da",
               "GPIO": "#9a6700", "DDRIO": "#1f6feb", "PHYIO": "#0550ae", "NFIO": "#6639ba", "NFCORE": "#116329",
               "RSTn": "#57606a"}


def _decim(f, a, n=4000):
    """頻譜點太多 → 等比例分段取最大值（峰不會漏），畫圖用"""
    if len(f) <= n:
        return f, a
    edges = np.unique(np.geomspace(max(f[0], 1.0), f[-1], n + 1))
    ix = np.searchsorted(f, edges)
    xs, ys = [], []
    for i0, i1 in zip(ix[:-1], ix[1:]):
        if i1 > i0:
            k = i0 + int(np.argmax(a[i0:i1]))
            xs.append(f[k])
            ys.append(a[k])
    return np.asarray(xs), np.asarray(ys)


def spectrum_png(path, sigs, f_inj, title="", ffts=None):
    """各路本機 FFT 疊一張（log-log；注入頻率畫直線、每路標注入頻率處 mVpk）→ path；失敗 → None"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib.figure import Figure
        from .mplfont import setup as _mf
        _mf()
    except Exception:  # noqa: BLE001
        return None
    try:
        fig = Figure(figsize=(12, 5.2), dpi=100)
        ax = fig.add_subplot(111)
        got = {f.get("src"): f for f in ffts or []}
        for s in FFT_SIGS:
            w = (sigs or {}).get(s)
            if w is None:
                continue
            sp = spectrum(w[0], w[1])
            if sp is None:
                continue
            f, a = _trim(sp)
            f, a = _decim(f, a)
            if not len(f):
                continue
            amp = ((got.get(s) or {}).get("pc") or {}).get("amp_at_inj")
            lab = s + (f"  {amp * 1e3:.3g} mVpk" if amp is not None and f_inj else "")
            ax.loglog(f, np.maximum(a * 1e3, 1e-4), lw=0.9 if s != "VIN" else 1.4, color=SPEC_COLORS.get(s), label=lab)
        if f_inj:
            ax.axvline(float(f_inj), color="#cf222e", ls="--", lw=1.0)
        ax.set_xlabel("頻率 (Hz)")
        ax.set_ylabel("振幅 (mVpk，本機 Hann 窗 FFT)")
        ax.grid(True, which="both", alpha=0.25)
        ax.legend(fontsize=8, ncol=2, loc="upper right")
        ax.set_title(title, fontsize=10)
        fig.tight_layout()
        fig.savefig(path)
        return path
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ 擷取流程（capture.Capture 呼叫；cap = Capture 物件）
def sim_bus(cap):
    """示範模式的 SimBus（實機 → None）"""
    for ln in (cap.links or {}).values():
        dev = getattr(ln, "dev", None)
        if getattr(dev, "sim", False) and getattr(dev, "bus", None) is not None:
            return dev.bus
    return None


def _x(cap):
    return ((cap.cfg.get("arb") or {}).get("chans") or [{}])[0]


def run_begin(cap):
    """第一個 case 前：兩台時基 2 ms/div（記原值，結束還原）、T3AFG 輸出關、N6705 VIN DC ON（DUT 有電；M.2 不支援熱插拔
    → 主機要在 DUT 有電時開機，開始前認碟的關卡會處理）；記下要用 T3AFG 的頻點"""
    from . import n6705 as N
    x = _x(cap)
    p, ch0 = x.get("p") or {}, int(x.get("ch") or 1)
    vin = vin_of(p)
    sup, ch = vin_supply(p, ch0)
    ch = ch or ch0
    st = {"p": p, "ch": ch, "vin": vin, "mb": sup == "rb", "rb": sup == "rb", "tb": {}, "base": None, "skip": tuple(), "lim": atten_limit(p),
          "freqs": [f for _n, f, _l in cases(p) if f], "dwell": dwell_s(p), "wl": wl_on(p), "fg_on": False, "n6705_sin": False,
          "brd": board_ch(p), "brd_gap": board_gap(p), "brd_on": None, "fft": None, "results": []}
    cap._n7 = st
    sel = [int(i) for i in ((cap.cfg.get("arb") or {}).get("cases") or [])]
    cs = tid_cases(p)
    use = [cs[i] for i in sel if 0 <= i < len(cs)] or cs
    st["cal"] = cal_mode(p)
    miss = cal_missing(use, p)
    if miss:
        raise RuntimeError(cal_missing_text(miss))
    srcs = {c["src"] for c in use} - {None}
    cap.log(f"〰 Test ID 7 Noise on VIN：{len(use)} 個頻點（{'、'.join(c['freq_label'] for c in use[:8])}"
            f"{'…' if len(use) > 8 else ''}）；{freq_line(p)}；每頻點停留 {st['dwell']:g} s；"
            f"{'每個頻點 Idle 後再跑 Workload（fio ' + wl_name(p) + (f'，noise 全程 {wl_secs(p):g} s' if wl_secs(p) else '') + '）' if st['wl'] else '只量 Idle（不跑 Workload）'}；"
            + (f"FFT 相對 VIN 衰減下限 {st['lim']:g} dB" if st['lim'] else "FFT 只記錄不判定"))
    from . import noise7lim as LM
    if len(LM.levels(p)) > 1 and not getattr(getattr(cap, "_nv", None), "enabled", False):
        cap.log("⚠ 加大找極限要看碟好不好：④「自動認碟」沒開 → 每個頻點只做第一級，不加大")
    fg = getattr(cap, "fg", None)
    if "fgen" in srcs:
        if fg is None or not fg.wait_up(15.0, cap.stop_evt):
            raise RuntimeError("Test ID 7：這些頻點要用訊號產生器 T3AFG 注入，但 T3AFG 沒有連線（① 儀器連線 → T3AFG）")
    if st["rb"] and st["brd"] is None:
        raise RuntimeError("Test ID 7：VIN 由 ripple board 供電時，「AC ripple board relay CH」不能填 0（要用它開 DUT 的電）")
    if fg is not None and fg.up:
        try:
            fg.call(lambda d: d.output(False))
            cap.log("T3AFG 輸出確認 OFF（開始前）")
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ T3AFG 關輸出失敗：{e}")
    if st["brd"] is not None:
        if getattr(cap, "board_fn", None) is None:
            raise RuntimeError(f"Test ID 7：AC ripple board relay 設 CH{st['brd']}，但沒有 USB 繼電器可用（④ 測試主機／繼電器沒連；"
                               "不控制請把「AC ripple board relay CH」填 0）")
        cap.log(f"AC ripple board relay CH{st['brd']}（COM–NO，吸合 = ON）：" + ("整輪保持吸合供 DUT VIN，只開關 T3AFG" if st["rb"] else f"T3AFG 注入的頻點 ripple board 先開、{st['brd_gap']:g} s 後 "
                f"T3AFG 輸出 ON；關的時候 T3AFG 先關、{st['brd_gap']:g} s 後 ripple board 關；N6705 注入、Initial 不開"))
        if cap.stop_evt.wait(st["brd_gap"]):              # 剛關 T3AFG → 隔一段再關 ripple board（同關的順序）
            pass
        if not st["rb"]:                                  # ripple board 供電：可能正在供 DUT，不先關
            _board(cap, st, False, why="開始前確認 OFF")
    else:
        cap.log("AC ripple board relay：0（不控制）")
    if "fgen" in srcs and not st["rb"]:
        cap.log("⚠ " + getattr(_SV(), "ID7_BOARD_DC_NOTE", "AC ripple board 輸出自帶 DC，跟 N6705 並聯會把 ripple 壓小"))
    for ln in (cap.links["master"], cap.links["slave"]):
        try:
            st["tb"][ln.model] = (ln.q("TIME_DIV?"), ln.q("TRIG_DELAY?"))
            ln.w(f"TIME_DIV {tdiv_s(p):g}")
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ {ln.model} 時基設定失敗：{e}")
    cap.log(f"兩台示波器時基 {tdiv_s(p) * 1e3:g} ms/div（畫面 {tdiv_s(p) * 10 * 1e3:g} ms；"
            "要看到 20 MHz 取樣率要 ≥ 40 MS/s）")
    mem_setup(cap, st)
    if not st["cal"]:
        v_setup(cap, st)
        fft_setup(cap, st)
    _run_info_fix(cap)
    if st["rb"]:
        _rb_on(cap, st, ch0)
    elif cap.psu is not None and cap.psu.up:
        v = cap.psu.call(lambda d: N.set_dc(d, ch, vin, output=True))
        cap._arb_end[ch] = vin
        cap.log(f"N6705 CH{ch} VIN {vin:g} V DC 輸出 ON" + (f"（讀回 {v:.3f} V）" if v is not None else "")
                + "：Test ID 7 整輪 DUT 一直有電、測試主機開著；T3AFG 經 AC ripple board 把正弦疊到 VIN 上")
    nv = getattr(cap, "_nv", None)
    if st["cal"] and nv is not None:                      # DUT 拔開：不認碟、不救主機
        nv.cfg = dict(nv.cfg or {}, on=False)
        cap.log("空載校正：DUT 拔開 → 這一輪不認碟、不碰測試主機")
    if nv is not None and (getattr(nv, "n", None) or {}).get("remove_first"):
        nv.n["remove_first"] = False                  # 噪訊中認碟：fio 可能在跑、DUT 一直有電 → 不先把碟從 PCIe 樹移除
        cap.log("Test ID 7：噪訊中主機開著認碟不勾「rescan 前先移除」（Workload 在跑，只 rescan＋讀 link）")
    bus = sim_bus(cap)
    if bus is not None:
        bus.steady = {"vin": vin, "noise": None, "ripple_out": st["cal"]}
    if not st["cal"]:
        watch_start(cap, st)


def _rb_on(cap, st, ch):
    """0.153 VIN 由 ripple board 供電：N6705 輸出 OFF → 等 1 s → relay 吸合（兩路 3.3 V 不能並聯）"""
    from . import n6705 as N
    if cap.psu is None or not cap.psu.up:
        raise RuntimeError("Test ID 7：VIN 由 ripple board 供電，但 N6705 沒連線 → 無法確認它已經關掉（兩路 3.3 V 不能並聯）")
    cap.psu.call(lambda d: N.abort(d, [ch], output_off=True))
    cap._arb_end.pop(ch, None)
    cap.stop_evt.wait(RB_CHECK_S)                         # N6705 輸出電容放掉再接另一路
    cap.log(f"N6705 CH{ch} 輸出 OFF（整輪不輸出）→ AC ripple board 單獨供 DUT VIN；N6705 的線不要再接在 VIN 上，轉接板不要切到主機板供電")
    if not _board(cap, st, True, why="空載校正，DUT 要拔開" if st.get("cal") else "供 DUT VIN，整輪保持吸合"):
        raise RuntimeError("Test ID 7：AC ripple board relay 開不了 → DUT 沒有電")


RB_CHECK_S = 1.0
RB_TOL = 0.05            # VIN 平均超出標稱 ±5 % → 停止（M.2 3.3 V ±5 %；ripple board 帶不動或設錯電壓）


RB_LOW_WL = 0.10         # 0.165（12-17 使用者同意）：Workload 時低邊放寬到 −10 % 才停，−5～−10 % 只警告、記在結果；高邊照舊 +5 %


def vin_low(st, m):
    """Workload 時 VIN 平均低於標稱 −5 %（還沒到停止線）→ 說明；沒有 → None"""
    if m is None or m >= st["vin"] * (1 - RB_TOL):
        return None
    return f"VIN 平均 {m:.3f} V 低於 {st['vin']:g} V −{RB_TOL * 100:g} %（{st['vin'] * (1 - RB_TOL):.3f} V）：ripple board 到 DUT 的線壓降，供電低於規格"


class VinOut(RuntimeError):
    """ripple board 供的 VIN 平均超出保護範圍（找極限時 = 設備到頂；其他時候照舊整輪停止）"""


def rb_vin_check(st, waves_named, wl=False):
    """ripple board 供電：這次擷取的 VIN 平均在標稱 ±5 % 內？→ 說明；不合 → RuntimeError（停止，保護 DUT）；量不到 VIN → RuntimeError"""
    w = (waves_named or {}).get("VIN")
    if w is None:
        raise RuntimeError("Test ID 7：VIN 由 ripple board 供電，但 6104B C1 VIN 沒開 → 看不到電壓，停止")
    m = float(np.mean(w[1]))
    low = RB_LOW_WL if wl else RB_TOL
    if m > st["vin"] * (1 + RB_TOL) or m < st["vin"] * (1 - low):
        raise VinOut(f"Test ID 7：ripple board 供的 VIN 平均 {m:.3f} V，超出 {st['vin']:g} V +{RB_TOL * 100:g}／−{low * 100:g} % → 停止"
                           "（板子帶不動 DUT 電流，或輸出電壓不對）")
    return m


def rb_cycle(cap):
    """重開主機時 DUT 也斷電再上電：ripple board OFF → 停 off_s（PLP 放電）→ ON"""
    st = cap._n7
    hold = float((cap.cfg.get("arb") or {}).get("off_s", 5.0))
    if not _board(cap, st, False, why="重開主機：DUT 斷電"):
        return "ripple board 關不掉，DUT 沒斷電"
    cap.stop_evt.wait(hold)
    _board(cap, st, True, why="重開主機：DUT 上電")
    return f"⏬ 主機斷電期間 DUT 也上下電：ripple board OFF {hold:g} s → ON"


def _run_info_fix(cap):
    """run_info.json（報告「ARB 與擷取設定」）：Test ID 7 不等觸發、時基固定 → 照實寫"""
    import json
    import os
    try:
        p = os.path.join(cap.run_dir, "run_info.json")
        with open(p, encoding="utf-8") as f:
            ri = json.load(f)
        ri["trig"] = "不等觸發：每個頻點注入中兩台 arm → 主強制擷取（FRTR，AUX OUT 帶輔一起）"
        ri["timebase"] = f"{tdiv_s(cap._n7['p']) * 1e3:g} ms/div（兩台；Test ID 7 欄位「時基」，跑完還原）"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(ri, f, ensure_ascii=False, indent=1)
    except Exception:  # noqa: BLE001
        pass


def run_end(cap):
    """結束（含停止／錯誤）：T3AFG 輸出 OFF、（0.153 ripple board 供電：relay 保持吸合，DUT 繼續有電）N6705 停正弦回 VIN DC、時基還原、示範 SimBus 回一般模式"""
    from .capture import _num
    st = getattr(cap, "_n7", None) or {}
    watch_stop(st)
    _inject_off(cap, st, why="結束")
    if st.get("cal"):                                     # 空載校正完 → 關 ripple board，才可以把線接回 DUT
        time.sleep(st.get("brd_gap", BRD_GAP_DEF))
        if _board(cap, st, False, why="空載校正結束"):
            cap.log("空載校正結束：ripple board 已關 → 可以把 ripple out 接回 DUT VIN；「空載校正」改回 0 再跑正式測試")
    elif st.get("rb"):
        if st.get("brd_on"):
            cap.log(f"AC ripple board relay CH{st['brd']} 保持吸合：DUT 繼續有電（要斷電或改線前，請先關主機、再關 ripple board）")
    elif st.get("brd") is not None and st.get("brd_on") is not False:   # 狀態不確定（開始前關失敗等）→ 結束再關一次
        _board(cap, st, False, why="結束確認 OFF")
    try:
        view_end(cap, st)
    except Exception as e:  # noqa: BLE001
        cap.log(f"⚠ 6104B 小時基還原失敗：{e}")
    fft_restore(cap, st)
    mem_restore(cap, st)
    v_restore(cap, st)
    for ln in (cap.links["master"], cap.links["slave"]):
        tb = (st.get("tb") or {}).get(ln.model)
        if not tb:
            continue
        try:
            td, dl = _num(tb[0]), _num(tb[1])
            if td:
                ln.w(f"TIME_DIV {td:g}")
            if dl is not None:
                ln.w(f"TRIG_DELAY {dl:g}")
        except Exception:  # noqa: BLE001
            pass
    bus = sim_bus(cap)
    if bus is not None:
        bus.steady, bus.noise = None, None


def _board(cap, st, on, why=""):
    """AC ripple board 繼電器 ON／OFF（GUI 給的 cap.board_fn：同一時間只跑一個繼電器動作、讀回確認）→ 成功?"""
    fn = getattr(cap, "board_fn", None)
    if st.get("brd") is None or fn is None:
        return False
    try:
        msg = fn(bool(on), cap.log)
    except Exception as e:  # noqa: BLE001
        if on:
            raise RuntimeError(f"AC ripple board relay CH{st['brd']} 開不了（{why}）：{e}") from e
        cap.log(f"⚠ AC ripple board relay CH{st['brd']} 關不了（{why}）：{e} — 請手動關 ripple board")
        return False
    st["brd_on"] = bool(on)
    cap.log(f"AC ripple board relay CH{st['brd']} {'ON' if on else 'OFF'}（{why}）" + (f"：{msg}" if msg else ""))
    return True


SIN_STOP_S = 0.3         # ABOR:TRAN 後等多久再改電壓（12-17 實機：馬上改 → +308 Cannot change while transient trigger is initiated）


def _sin_stop(cap, ch, vin):
    """N6705 停正弦 → 回 VIN DC：ABOR:TRAN → 等 ARB 真的停 → 設 DC；儀器還回 +308 → 再等再設（最多 3 次），仍不行 → RuntimeError"""
    from . import n6705 as N
    _u2()
    from u2core.robust import syst_err
    errs = []
    for _k in range(3):
        cap.psu.call(lambda d: d.w(f"ABOR:TRAN (@{ch})"))
        time.sleep(SIN_STOP_S)
        cap.psu.call(lambda d: N.set_dc(d, ch, vin, output=True))
        errs = [e for e in (cap.psu.call(syst_err) or []) if "308" in str(e)]
        if not errs:
            return
    raise RuntimeError("；".join(str(e) for e in errs))


def _inject_off(cap, st, why="", res=None):
    from . import n6705 as N
    fg = getattr(cap, "fg", None)
    t_fg_off = None
    if st.get("fg_on") and fg is not None:
        try:
            fg.call(lambda d: d.output(False))
            st["fg_on"] = False
            t_fg_off = time.monotonic()
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ T3AFG 關輸出失敗（{why}）：{e} — 請手動關 T3AFG 輸出")
    if st.get("brd_on") and not st.get("rb"):              # 0.153：ripple board 供電時不能關；12-16：T3AFG 先關 → 間隔 → ripple board 關（停止中也照等，不搶快）
        if t_fg_off is not None:
            time.sleep(max(0.0, st.get("brd_gap", BRD_GAP_DEF) - (time.monotonic() - t_fg_off)))
        if _board(cap, st, False, why=why) and res is not None and t_fg_off is not None:
            res.setdefault("board", {})["off_gap_s"] = round(time.monotonic() - t_fg_off, 3)
    if st.get("n6705_sin") and cap.psu is not None:
        ch, vin = st.get("ch", 1), st.get("vin", 3.3)
        try:
            _sin_stop(cap, ch, vin)
            st["n6705_sin"] = False
        except Exception as e:  # noqa: BLE001
            cap.log(f"⚠ N6705 停正弦失敗（{why}）：{e}")
    bus = sim_bus(cap)
    if bus is not None and bus.steady is not None:
        bus.steady["noise"] = None


def _inject_on(cap, st, case, res):
    """→ True 已注入；False（Initial／不支援 → res["skip"] 寫原因）"""
    from . import n6705 as N
    f, src, vpp = case["freq_hz"], case["src"], case["vpp_v"]
    if f is None:
        return False
    if src is None:
        res["na"] = f"{case['freq_label']} 超出 {_SV().ID7_FG_MAX_HZ / 1e6:g} MHz → 不注入（N/A）"
        return False
    p = st["p"]
    if src == "fgen":
        cp = cal_point(f, p)
        if cp == {}:                                  # run_begin 已擋；跑到一半校正檔被刪／改 → 不亂打
            res["na"] = f"{case['freq_label']} 沒有空載校正值 → 不注入（N/A）"
            return False
        try:
            learned = (st.get("comp_out") or {}).get(f) if comp_on(p) else None      # 第 2 輪起直接從上一輪補好的振幅開始
            out = float(cp["out_v"]) if cp else learned or fg_out_vpp(p, vpp)
        except ValueError as e:                      # 注入增益太小 → 要的輸出超過 T3AFG 安全上限：這個頻點不注入
            res["na"] = f"{e} → 不注入（N/A）"
            return False
        cap.fg.call(lambda d: d.program(f, out))
        if st.get("brd") is not None and not st.get("rb"): # 12-16：ripple board 先開 → 間隔 0.5 s → T3AFG 輸出 ON
            _board(cap, st, True, why=f"{case['freq_label']} 注入前")
            t_b = time.monotonic()
            if cap.stop_evt.wait(st["brd_gap"]):
                from .capture import Stopped
                raise Stopped()
        cap.fg.call(lambda d: d.output(True))
        st["fg_on"] = True
        res["fg_out_v"] = out
        if st.get("brd") is not None and not st.get("rb"):
            res["board"] = {"ch": st["brd"], "gap_s": st["brd_gap"], "on_gap_s": round(time.monotonic() - t_b, 3)}
        cap.log(f"T3AFG 正弦 {case['freq_label']}（{f:g} Hz）{out * 1e3:g} mVpp 輸出 ON（"
                + (f"空載校正 {cp['meas_mv']:.1f} mVpp，{cp.get('time', '')}" if cp else f"VIN 目標 {vpp * 1e3:g} mVpp ÷ 增益 {gain(p):g}") + "）")
        if cp:
            res["cal"] = dict(cp)
        return True
    cfg = arb_cfg(st["ch"], p, f, "n6705", vpp)
    from u2core.robust import EnvError, InstrumentLost
    try:
        cap.psu.call(lambda d: N.download(d, cfg, "Test ID 7 noise", log=cap.log))
    except InstrumentLost:
        raise
    except EnvError as e:                             # 0.152（12-17 實機：N6754A 正弦上限 10 kHz，150K 回 -222）→ 這個頻點 N/A，繼續下一個
        if "out of range" not in str(e).lower():
            raise
        _sin_stop(cap, st["ch"], st["vin"])
        res["na"] = f"N6705 不支援 {case['freq_label']} 正弦（{e}）→ 不注入（N/A）"
        return False
    bad = ""
    for node, want in (("FREQ", float(f)), ("AMPL", float(vpp) / 2.0)):
        try:
            got = float(str(cap.psu.q(f"ARB:VOLT:SIN:{node}? (@{st['ch']})")).strip().split(",")[0])
        except Exception:  # noqa: BLE001
            continue
        if want and abs(got - want) > 0.01 * abs(want):
            bad = f"讀回 {node} {got:g}（設定 {want:g}）＝ 超出模組能力被限制"
    if bad:
        cap.psu.call(lambda d: d.w(f"ABOR:TRAN (@{st['ch']})"))
        cap.psu.call(lambda d: N.set_dc(d, st["ch"], st["vin"], output=True))
        res["na"] = f"N6705 不支援 {case['freq_label']} 正弦：{bad} → 不注入（N/A）"
        return False
    cap.psu.call(lambda d: N.start(d, [st["ch"]]))
    st["n6705_sin"] = True
    bus = sim_bus(cap)
    if bus is not None and bus.steady is not None:
        bus.steady["noise"] = (f, vpp)
    cap.log(f"N6705 CH{st['ch']} ARB 正弦 {case['freq_label']} {vpp * 1e3:g} mVpp（偏移 VIN {st['vin']:g} V）啟動")
    return True


def _shot(cap, seq, phase, folder, wpre, prog, main=False, save=True):
    """兩台 arm → 主強制擷取（AUX OUT 帶輔）→ 讀各通道 → 實圖存檔 → (waves, files, pngs, stack, t_trig, s_ok)；
    save=False → 只讀波形（原始 FFT 第 2 次起）"""
    import datetime as _dt
    import os
    from . import composite as CPS
    from .capture import SLAVE_WAIT_S, Stopped, TriggerTimeout, arm_single, pretrig_s, wait_idle, wait_trig
    c = cap.cfg
    ms, ss = cap.links["master"], cap.links["slave"]
    view_end(cap, getattr(cap, "_n7", None))
    prog("arming", msg=f"{phase}：兩台 arm → 強制擷取")
    arm_single(ss, cap.stop_evt)
    arm_single(ms, cap.stop_evt)
    settle = max(pretrig_s(ms), pretrig_s(ss))
    if cap.stop_evt.wait(settle + max(0.2, 0.05 * settle)):
        raise Stopped()
    if not cap._force(ms):
        raise TriggerTimeout(f"Test ID 7 {phase}：主強制擷取（FRTR）沒完成")
    s_line = wait_trig(ss, SLAVE_WAIT_S, cap.stop_evt)   # 主 FRTR → AUX OUT ──BNC── 輔 EXT：同一瞬間
    s_ok = s_line or cap._force(ss, SLAVE_WAIT_S)       # 輔沒收到 → 輔自己強制擷取（時間不對齊，FFT 照算）
    cap._unsync = bool(s_ok and not s_line)             # 上下實圖標題照實寫（capture._stack_title）
    st_ = getattr(cap, "_n7", None) or {}
    if st_.get("sync_logged") is not s_line:
        st_["sync_logged"] = s_line
        cap.log(f"Test ID 7 {phase}：" + ("主強制擷取 → AUX OUT → 輔 EXT 一起觸發（兩台同一瞬間）" if s_line else
                                          f"輔 {SLAVE_WAIT_S:g} s 內沒收到主的 AUX OUT → 輔自己強制擷取（兩台時間不對齊；FFT 照算）"))
    cap._n7_sync = "AUX OUT → 輔 EXT（同一瞬間）" if s_line else ("輔各自強制擷取（時間不對齊）" if s_ok else "輔沒擷取")
    t_trig = _dt.datetime.now()
    prog("reading", last=t_trig.strftime("%H:%M:%S"), msg=f"{phase}：讀波形")
    wait_idle(ms)
    if s_ok:
        wait_idle(ss)
    waves, raws, files, pngs = {}, {}, [], {}
    for ln in (ss, ms):
        if ln is ss and not s_ok:
            continue
        for ch, nm in c["chans"][ln.model]:
            t, y, meta, raw = cap._read_wave(ln, ch, nm, seq)
            waves[(ln.model, ch)] = (t, y)
            raws[(ln.model, ch)] = (raw, meta, nm)
            if not getattr(getattr(ln, "dev", None), "sim", False):
                gain_jump(cap, ln.model, ch, nm, (meta or {}).get("gain"))
    if not save:
        return waves, files, pngs, None, t_trig, s_ok
    tag = "" if main else f"{phase}_"
    for role, ln in (("輔", ss), ("主", ms)):
        pth = os.path.join(folder, f"{wpre}{tag}{role}_{ln.model}_實圖.png")
        with open(pth, "wb") as fh:
            fh.write(ln.call(lambda d: d.screen_png()))
        pngs[ln.model] = pth
        files.append(pth)
    stack = os.path.join(folder, f"{wpre}{tag}畫面_上下.png")
    _right, legend = cap._stack_texts(seq, ms, ss)
    CPS.save(stack, "stack", pngs[ss.model], pngs[ms.model], right=f"Test ID 7 · {phase}（強制擷取）　#{seq}  {t_trig:%H:%M:%S}",
             legend=legend, slave_model=ss.model, master_model=ms.model, title=cap._stack_title(ms, ss, s_ok))
    files.insert(0, stack)
    if (c.get("fmt") or {}).get("trc", True):
        for (m, ch), (raw, _meta, nm) in raws.items():
            role = "主" if m == ms.model else "輔"
            pth = os.path.join(folder, f"{wpre}{tag}{role}_{m}_C{ch}_{nm}.trc")
            with open(pth, "wb") as fh:
                fh.write(raw)
            files.append(pth)
    return waves, files, pngs, stack, t_trig, s_ok


VIN_BACK_S = 3.0          # N6705 VIN 被關掉後補回 → 等 DUT 上電再注入


def _vin_back(cap, st, seq):
    """0.146：N6705 供 VIN 時（U.2），中途 PWR_SW 救主機會把 N6705 設 0 V（_dut_zero_now，主機斷電時 DUT 先斷電）
    → 之後的頻點 DUT 都沒電。每個頻點開始前看 N6705 該通道是不是還在 VIN，不是就補回 DC、等 VIN_BACK_S。ripple board 供電不動"""
    if st.get("mb") or cap.psu is None or not getattr(cap.psu, "up", True):
        return False
    ch, vin = st["ch"], st["vin"]
    v = cap._arb_end.get(ch)
    if v is not None and abs(float(v) - vin) <= 0.02 * vin:
        return False
    from . import n6705 as N
    rb = cap.psu.call(lambda d: N.set_dc(d, ch, vin, output=True))
    cap._arb_end[ch] = vin
    cap.log(f"⏫ 第 {seq} 次：N6705 CH{ch} 現在不在 VIN（{'—' if v is None else f'{float(v):g} V'}，救主機時斷過電）→ 補回 DC {vin:g} V"
            + (f"（讀回 {rb:.3f} V）" if rb is not None else "") + f"、等 {VIN_BACK_S:g} s 再注入")
    cap.stop_evt.wait(VIN_BACK_S)
    return True


PRE_COOL_S, PRE_POLL_S = 300.0, 10.0       # 0.169：打 noise 前碟過熱 → 最多等這麼久降溫、每幾秒看一次（工具預設，非規範值）
PRE_REBOOTS = 2                            # 打 noise 前救碟：PWR_SW 重開主機最多幾次


def _cw(nv):
    """認碟結果的 SMART critical_warning（讀不到 → 0）"""
    from . import nvmecheck as NV
    return max([NV._smart_cw(d) or 0 for d in (nv or {}).get("drives") or []] or [0])


def pre_bad(nv, cw0=0):
    """打 noise 前這次認碟 → 哪裡不正常；正常 → ''。正常 = 認到碟、link 沒降速／降寬、SMART 沒有警告（開跑前就有的非溫度警告不算）"""
    from . import nvmecheck as NV
    r = (nv or {}).get("result")
    if r is None:
        return "認碟沒有結果"
    if r == NV.OK or (r == NV.SMART_WARN and not _cw(nv) & ~(int(cw0) & ~0x02)):
        return ""
    return f"{r}（{nv.get('detail') or nv.get('link') or '—'}）"


def pre_check(cap, st, seq, prog, tag):
    """0.169（12-18 使用者：「進行每個test case 前正常認碟後，才開始noise on 這樣才有意義」）→ (開頭那次認碟的結果文字, 救回的說明)
    每個 case 打 noise 前主機開著 rescan 一次，碟正常才往下。以前只看「認到就好」：降速、SMART 警告、重開後還認不到都照打。
      過熱（SMART 溫度 bit）→ 等降溫；其他不正常 → link reset → 還是不正常 →「認不到時」選繼續的話 PWR_SW 重開主機（最多 PRE_REBOOTS 次）
      救不回來 → 這個 case 不打、整輪停（DUT 繼續有電、留現場）：後面的頻點打了也沒有意義"""
    from . import nvmecheck as NV
    from .capture import Stopped
    if cap._nv is None or not cap._nv.enabled:
        if not st.get("pre_warned"):
            st["pre_warned"] = True
            cap.log("⚠ 沒啟用自動認碟（④）→ 打 noise 前沒辦法確認碟正常")
        return NA, ""
    cfg = cap.cfg.get("nvme") or {}
    cw0 = _cw(getattr(cap, "_pre_nvme", None))

    def look(ph="打 noise 前（主機開著）"):
        prog("nvme", msg=f"{tag}：打 noise 前先認碟")
        cap._nvme_kick(seq, ph, 0.0)
        r = cap._nvme_collect(seq, prog, gate=False)
        if cap.stop_evt.is_set():
            raise Stopped()
        return r

    nv = look()
    bad = first = pre_bad(nv, cw0)
    how = ""
    if bad:
        cap.log(f"⚠ 第 {seq} 次 {tag}：打 noise 前碟不正常：{bad} → 先不打")
    if bad and nv and nv.get("result") == NV.SMART_WARN and _cw(nv) & 0x02:
        t0 = time.monotonic()
        while bad and nv and nv.get("result") == NV.SMART_WARN and _cw(nv) & 0x02 and time.monotonic() - t0 < PRE_COOL_S:
            prog("waiting", msg=f"{tag}：碟過熱，等降溫 {time.monotonic() - t0:.0f}／{PRE_COOL_S:g} s")
            if cap.stop_evt.wait(PRE_POLL_S):
                raise Stopped()
            nv = look("等降溫（主機開著）")
            bad = pre_bad(nv, cw0)
        how = f"等降溫 {time.monotonic() - t0:.0f} s"
    if bad and (nv or {}).get("result") in (None, NV.ERR):                  # 主機剛好斷線 → 等它自己連回來
        try:
            lim = max(float(cfg.get("gate_s") or 120.0), 0.0)
        except (TypeError, ValueError):
            lim = 120.0
        t0 = time.monotonic()
        while bad and (nv or {}).get("result") in (None, NV.ERR) and time.monotonic() - t0 < lim:
            prog("waiting", msg=f"{tag}：測試主機沒連線，等連回 {time.monotonic() - t0:.0f}／{lim:g} s")
            if cap.stop_evt.wait(min(PRE_POLL_S, lim)):
                raise Stopped()
            nv = look("等測試主機連回（主機開著）")
            bad = pre_bad(nv, cw0)
        how = f"等測試主機連回 {time.monotonic() - t0:.0f} s"
    if bad and (nv or {}).get("result") not in (None, NV.SMART_WARN, NV.ERR):     # SMART 警告、主機沒連線：link reset 沒用
        lr = cap._link_reset(seq, prog)
        if lr.get("ok"):
            nv, how = lr.get("res"), "link reset"
            bad = pre_bad(nv, cw0)
    if callable(cfg.get("reboot")) and str(cfg.get("gate_fail") or "stop") == "next":
        for k in range(PRE_REBOOTS):
            if not bad or (nv or {}).get("result") == NV.SMART_WARN or cap.stop_evt.is_set():
                break
            rb = cap._reboot_rescan(seq, prog)
            if rb.get("ok"):
                nv, how = rb.get("res"), "PWR_SW 重開主機" + (f" {k + 1} 次" if k else "")
                bad = pre_bad(nv, cw0)
    if cap.stop_evt.is_set():
        raise Stopped()
    if bad:
        txt = f"第 {seq} 次 {tag}：打 noise 前碟不正常、救不回來（{bad}）→ 這個頻點沒打，整輪停止"
        cap.log(f"■ {txt}（DUT 繼續有電，留現場）")
        _stop_note(cap, txt)
        cap._hold_output = True
        cap.emit("nvme_drop", {"seq": seq, "nvme": nv or {}, "pre": False})
        cap.stop_evt.set()
        raise Stopped()
    cap._n7_nv = nv
    if first:
        _vin_back(cap, st, seq)                             # 重開主機時 N6705 的 VIN 可能斷過電（U.2）
        cap.log(f"✓ 第 {seq} 次 {tag}：{how} 後碟正常（link {nv.get('link') or '—'}）→ 開始")
        return f"OK {nv.get('link') or ''}".strip(), f"打 noise 前碟不正常：{first}，{how} 後正常才打"
    return f"OK {nv.get('link') or ''}".strip(), ""


def _stop_note(cap, txt):
    """整輪因為碟不正常停下來 → 記進 run_info.json（這個頻點沒有擷取資料，報告結論要寫得出來）"""
    import json
    import os
    p = os.path.join(cap.run_dir, "run_info.json")
    try:
        with open(p, encoding="utf-8") as f:
            info = json.load(f)
        info["n7_stop"] = txt
        with open(p, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
    except (OSError, ValueError) as e:
        cap.log(f"⚠ run_info.json 寫入失敗：{type(e).__name__}: {e}")


def run_case(cap, seq, n_tot):
    """一個頻點（= capture.once 的 Test ID 7 版本）→ captured 事件的 dict"""
    import json
    import os
    from . import arbtpl as T
    from . import noise7lim as LM
    from .capture import Stopped
    c = cap.cfg
    st = cap._n7
    x, p = _x(cap), st["p"]
    ms, ss = cap.links["master"], cap.links["slave"]
    cap._cur_case = cap._case_of(seq)
    cap._case_seq = seq
    cap._bad_w = set()
    prog = lambda s_, **kw: cap.emit("progress", dict({"n": cap.done, "N": n_tot, "seq": seq, "state": s_},  # noqa: E731
                                                      **dict(cap._cur_case, **kw)))
    idx, _cfg = cap._arb_build(seq, x)
    cs = tid_cases(p)
    case = cs[(idx or 0) % len(cs)]
    de = T.describe(T.NOISE, p, idx)
    cap._arb_info = {"sweep_mode": "each", "channels": [dict(de, ch=st["ch"], label=x.get("label", ""),
                                                             shape="SIN" if case["src"] == "n6705" else "DC",
                                                             duration_s=st["dwell"], repeat=1, scpi=[])]}
    cap._arb_txt = f"CH{st['ch']} {de['template_name']} [Case {de['case']} {de['case_label']}]"
    cap._trig_how = "強制擷取（雜訊注入中）" if case["freq_hz"] else "強制擷取（不注入，基準）"
    tgt = case["vpp_v"] * 1e3 if case["vpp_v"] else None
    res = {"case": int(case["case"]), "freq_hz": case["freq_hz"], "freq_label": case["freq_label"], "point": case["point"],
           "rec": NA, "notes": "", "phases": {}, "skip": list(st.get("skip") or ()), "inj_src": case["src"],
           "inj_target_mv": tgt, "inj_text": "不注入（基準）" if case["freq_hz"] is None else src_text(case["src"], case["vpp_v"] or 0)
           + ("（自動補償到最大）" if comp_max(p) and case["src"] == "fgen" else "") + ("（空載校正）" if st.get("cal") or cal_point(case["freq_hz"], p) else ""),
           "vin_src": ("DUT 拔開（空載校正，只量 ripple out）" if st.get("cal") else "AC ripple board 單獨供電（N6705 不輸出）" if st.get("rb") else f"N6705 CH{st['ch']} DC {st['vin']:g} V"),
           "wl_name": wl_name(p) if st["wl"] else "Idle"}
    folder = os.path.join(cap.run_dir, cap._seq_folder(seq))
    os.makedirs(folder, exist_ok=True)
    if st.get("cal"):
        return cal_case(cap, seq, n_tot, case, de, res, folder, prog)
    pre = f"{seq:04d}_"
    wpre = pre + cap._file_tag(seq)
    tag = f"Case {de['case']} {de['case_label']}"
    files, out_main, waves_main, pngs_main, t0, s_ok0 = [], None, {}, {}, None, False
    host, nvme_res = None, None

    def wl_end():                                          # 停 fio、讀效能（找極限前先做；正常結束／中途停止在 finally 做）
        if not res.get("wl_started"):
            return
        h_ = host or _host(cap)[0]
        perf, note = wl_stop(h_) if h_ is not None else (None, "測試主機斷線，讀不到 fio 結果")
        res["wl_perf"], res["wl_note"] = perf, note
        res["wl_perf0"], res["wl_s0"] = st.get("wl_perf0"), st.get("wl_s0")
        res["wl_cmd"], res["wl_fill_ok"] = getattr(cap, "_n7_cmd", None), getattr(cap, "_n7_fill", None)
        res.pop("wl_started", None)
        sec = time.monotonic() - res.pop("_t_wl", time.monotonic())
        cap.log(f"〰 第 {seq} 次 {tag} · Workload 結束（跑了 {sec:.0f} s{'，noise 全程開著' if st.get('fg_on') else ''}）→ {perf if perf else note}")
    try:
        _vin_back(cap, st, seq)
        baseline(cap, st, seq, prog)                        # 0.150：第一個頻點前抓原始 FFT（之後直接回）
        res["ref"], res["base_wl"] = st.get("ref") or {}, bool(st.get("base_wl"))
        res["pre"], res["pre_fix"] = pre_check(cap, st, seq, prog, tag)        # 0.169：碟正常才打 noise
        res["busy"] = idle_wait(cap, st, prog, seq, tag) if case["freq_hz"] and not res.get("cal") else ""      # 0.166
        injected = _inject_on(cap, st, case, res)
        if res.get("na"):
            cap.log(f"〰 第 {seq} 次 {tag}：{res['na']}")
        if injected and case["src"] == "fgen" and comp_on(p) and not res.get("cal"):
            compensate(cap, st, case, res, prog, seq, tag)
        prog("waiting", msg=f"{tag}：{'注入中，' if injected else ''}停留 {st['dwell']:g} s")
        if cap.stop_evt.wait(st["dwell"]):
            raise Stopped()
        phases = [("Idle", True)] + ([("Workload", False)] if st["wl"] else [])
        for ph, main in phases:
            if ph == "Workload":
                host, ok, why = wl_begin(cap)
                if not ok:
                    res["wl_note"] = why
                    res["phases"][ph] = {"note": why}
                    cap.log(f"〰 第 {seq} 次 {tag} · Workload：{why} → Workload 段 N/A")
                    continue
                res["wl_started"], res["_t_wl"] = True, time.monotonic()
                if cap.stop_evt.wait(WARMUP_S):
                    raise Stopped()
            waves, fl, pngs, stack, t_trig, s_ok = _shot(cap, seq, ph, folder, wpre, prog, main=main)
            fs_check(cap, st, waves)
            files += fl
            raw = named(waves, c["chans"], ms.model, ss.model)
            sigs = drop_bad(cap, raw, res, ph)
            sigs = drop_shift(cap, sigs, (st.get("ref") or {}).get(ph) or (st.get("ref") or {}).get("Idle"), res, ph)
            if sigs.get("VIN") is not None:                     # 0.158：DUT 寫入時 VIN 會被拉低，記下來才看得出餘量
                y_ = np.asarray(sigs["VIN"][1], float)
                vdc = {"mean": round(float(y_.mean()), 4), "min": round(float(y_.min()), 4), "max": round(float(y_.max()), 4)}
                res.setdefault("vin_dc", {})[ph] = vdc
                cap.log(f"第 {seq} 次 {tag} · {ph}：DUT VIN 平均 {vdc['mean']:.3f} V（{vdc['min']:.3f}–{vdc['max']:.3f} V）")
            if st.get("rb"):
                low_ = vin_low(st, rb_vin_check(st, sigs, wl=ph == "Workload" or bool(st.get("busy"))))
                if low_:
                    res["vin_low"] = low_
                    cap.log(f"⚠ 第 {seq} 次 {tag} · {ph}：{low_} → 只警告，不停")
            pf = p_freq(cap, sigs, s_ok)
            d = measure(sigs, case["freq_hz"] if injected else None, skip=st.get("skip"), limit_db=st.get("lim"),
                        base=(st.get("base_wl") if ph == "Workload" else st.get("base")) if injected else None,
                        scope=read_scope(cap, st, s_ok))
            res.setdefault("levels", {})[ph] = levels(sigs)
            if st.get("fft"):                                         # 示波器 FFT 疊圖（Zoom 到注入頻率；All in Test 同一張）
                c_ = st["fft"]
                files += [x for _c, x in c_["F"].shot_plan(c_["devs"], c_["items"], d["ffts"], case["freq_hz"] if injected else None,
                                                           folder, f"{wpre}{ph}", log=cap.log)]
            if injected:                                              # FFT 都讀完了才切小時基（示波器停在這張給人看）
                vp, vf = view_shot(cap, st, case["freq_hz"], folder, f"{wpre}{ph}_VIN_VBUS放大", seq, f"第 {seq} 次 {tag} · {ph}：")
                files += vp
                d["freq_view"] = vf
            spng = spectrum_png(os.path.join(folder, f"{wpre}FFT_{ph}.png"), sigs, case["freq_hz"] if injected else None,
                                title=f"#{seq} Test ID 7 {tag} · {ph}（本機 FFT）", ffts=d["ffts"])
            if spng:
                files.append(spng)
            d["sync"] = getattr(cap, "_n7_sync", "")
            d["freq"] = pf
            if pf:
                cap.log(f"第 {seq} 次 {tag} · {ph}：{freq_text(pf)}")
            v_fix(cap, st, raw)
            res["phases"][ph] = d
            cap.log(f"〰 第 {seq} 次 {tag} · " + phase_text(ph, d))
            if injected and (st.get("ref") or {}).get(ph):
                cap.log(f"第 {seq} 次 {tag} · " + ref_text(ph, res["levels"][ph], st["ref"][ph]))
            if main:
                out_main, waves_main, pngs_main, t0, s_ok0 = stack, waves, pngs, t_trig, s_ok
                res["vin_vpp_mv"] = vin_vpp(sigs)
                if injected and sigs.get("VIN") is not None:
                    res["vin_inj_mv"] = inj_vpp(sigs["VIN"][0], sigs["VIN"][1], case["freq_hz"])
                try:
                    from . import figs as FG
                    wp = os.path.join(folder, f"{wpre}波形.png")
                    FG.wave_png(waves, c["chans"], c.get("units") or {}, ss.model, ms.model, wp,
                                title=f"#{seq}　Test ID 7 {tag}　Idle　{t_trig:%H:%M:%S}")
                    files.append(wp)
                except Exception as e:  # noqa: BLE001
                    cap.log(f"⚠ 第 {seq} 次波形圖失敗：{type(e).__name__}: {e}")
        if res.get("wl_started"):                          # 0.164：noise 開著把 Workload 跑滿，最後才查 link
            res["wl_s"] = round(wl_hold(cap, st, res["_t_wl"], prog, tag), 1)
        # 噪訊中（關注入前）主機開著 rescan 認碟：PCIe link、SMART——只看、不救（0.149：同 All in Test 噪訊中查 link）
        cap._env_snap(seq)
        if cap._nv is not None and cap._nv.enabled:
            cap._nvme_kick(seq, "雜訊注入中（主機開著）" if injected else "不注入（基準）", 0.0)
        nvme_res = cap._nvme_collect(seq, prog, gate=False)
        if nvme_res is not None and nvme_res.get("result") == "OK":
            cap._n7_nv = nvme_res
        if injected and LM.levels(p) and not res.get("cal"):
            wl_end()                                       # 第一級的效能先讀，不混到後面加大的
            LM.run(cap, st, case, res, nvme_res, prog, seq, tag)
    finally:
        wl_end()
        _inject_off(cap, st, why=f"第 {seq} 次", res=res)
    # ---- 0.149（12-17 使用者：「其他流程統一」，同 All in Test 0.334）：注入關掉後主機開著 rescan 認碟；
    # 認不到 → link reset → 還是認不到 → 照「認不到時」：PWR_SW 重開主機（OS 關機 → PWR_SW 開機）跑下一個頻點／停止
    after = None
    if cap._nv is not None and cap._nv.enabled and not cap.stop_evt.is_set():
        cap._nvme_kick(seq, "注入關掉後（主機開著）", 0.0)
        after = cap._nvme_collect(seq, prog)
        if after is not None and after.get("result") == "OK":
            cap._n7_nv = after
        cap._nvme_last = nvme_res                          # summary.csv／SMART 溫度／case 表照「噪訊中」那次（同 0.148）
    cyc, cyc_note = LM.cycle(res, *cycle_verdict(after, nvme_res))      # 加大到碟掉之後才要救的 → 算極限，不算第一級 FAIL
    # ---- 判定（同 All in Test：噪訊中 link、注入關掉後認碟；要 link reset／重開才認到 = FAIL；
    # 注入不到位 = 環境問題 ERROR，不是 DUT FAIL；FFT 衰減不足 → FAIL）
    link_rec, link_disp, link_note = link_verdict(nvme_res)
    res.update(link=link_of(nvme_res), link_rec=link_rec, link_disp=link_disp, link_note=link_note,
               cycle_rec=cyc, cycle_note=cyc_note, recover=(after or {}).get("_recover", ""))
    rec = _SV().id7_merge_verdict(link_rec, cyc)
    notes, fails = [link_note, cyc_note], []
    if res.get("na"):
        rec = NA
        notes.insert(0, res["na"])
    elif rec == "FAIL":
        if link_rec == "FAIL":
            fails.append(f"噪訊中 {link_disp.replace('FAIL — ', '')}")
        if cyc == "FAIL":
            fails.append(cyc_note)
    lf, ln_ = LM.verdict(res)                              # 0.182：目標以內就掉 = FAIL；超過目標才掉 = 極限，只記錄
    if ln_:
        notes.append(ln_)
    if lf:
        rec = "FAIL"
        fails.append(lf)
    vmv = res.get("vin_inj_mv")                            # 0.154：看注入頻率的成分，不看整體 Vpp（底噪 30–50 mVpp 會讓沒打進去的也算到位）
    if tgt is not None and not res.get("na"):
        if vmv is None:                                    # 0.152（12-17 實機：C1–C3 關掉還判 PASS）：量不到 VIN = 不知道有沒有打進去
            res["inj_ok"] = "ERROR（VIN 量不到：示波器通道沒開）"
            res["env"] = "VIN 量不到（6104B C1 沒開），無法確認注入有沒有到位"
            notes.append(res["env"] + "（測試環境，不是 DUT FAIL）")
        elif res.get("cal"):                               # 0.154：空載校正的頻點，VIN 上剩多少由 DUT 電容決定 → 只記錄
            res["inj_ok"] = f"空載校正 {res['cal']['meas_mv']:.0f} mVpp（接 DUT 後 VIN 注入成分 {vmv:.1f} mVpp，只記錄）"
            notes.append(res["inj_ok"])
        elif (res.get("comp") or {}).get("max"):            # 0.156 打到最大：沒有目標，只記錄
            res["inj_ok"] = f"最大 {vmv:.1f} mVpp（整體 {res.get('vin_vpp_mv') or 0:.0f} mVpp；{res['comp']['text']}）"
            notes.append(res["inj_ok"])
        else:
            ok_i, why = inject_check(vmv, tgt)
            cm = res.get("comp")
            res["inj_ok"] = ("到位" if ok_i else "ERROR") + f"（{why}" + (f"；{cm['text']}" if cm else "") + "）"
            if cm and cm.get("stop"):
                notes.append(f"補償沒到 {tgt:g} mVpp：{cm['stop']}，VIN 注入成分 {vmv:.1f} mVpp")
            if not ok_i:
                notes.append(f"VIN 實測 注入成分 {vmv:.1f} mVpp：{why}（測試環境，不是 DUT FAIL）")
                res["env"] = f"VIN 注入成分 {vmv:.0f} mVpp，注入不到位（目標 {tgt:g} mVpp）"
    elif case["freq_hz"] is None:
        res["inj_ok"] = "基準（不注入）"
    bad = [f"{ph}：" + "、".join(f"{f['src']} {f['atten_db']:.1f} dB" for f in d.get("ffts") or [] if f.get("verdict") == "FAIL")
           for ph, d in res["phases"].items() if any(f.get("verdict") == "FAIL" for f in d.get("ffts") or [])]
    if bad:
        rec = "FAIL"
        res["fft_fail"] = bad
        notes.append(f"FFT 相對 VIN 衰減 < {st['lim']:g} dB：" + "；".join(bad))
        fails.append(f"FFT 衰減 < {st['lim']:g} dB（" + "；".join(bad) + "）")
    if res.get("wl_note") and not res.get("wl_perf"):
        notes.append(f"Workload：{res['wl_note']}")
    if res.get("pre_fix"):
        notes.append(res["pre_fix"])
    if res.get("busy"):
        notes.append(res["busy"])
    if res.get("vin_low"):
        notes.append(f"Workload {res['vin_low']}")
    for ph, b_ in (res.get("bad_wave") or {}).items():
        notes.append(f"{ph} {'、'.join(b_)} 讀值無效（探棒／示波器），這次 N/A")
    res["rec"], res["notes"] = rec, "；".join(n for n in notes if n)
    # 本工具的 case 判定（TestID_結果.csv、case 表、HTML 一頁總結）：注入不到位又沒 FAIL → ERROR（測試環境，不計入 DUT；
    # 同 All in Test 這一列標 ERROR）；All in Test 正式表照 rec（噪訊中 link）
    res["verdict"] = "ERROR" if res.get("env") and rec == "PASS" else rec
    res["why"] = "；".join(fails) if rec == "FAIL" else (res.get("env") or "")
    st.setdefault("results", []).append(res)                # 0.150：跟原始 FFT 比對明細 CSV，每個頻點後更新
    B = _BS()
    if B is not None:
        try:
            B.save_detail(cap.run_dir, st["results"])
        except OSError as e:
            cap.log(f"⚠ ID07_FFT_compare.csv 存檔失敗：{e}")
    # ---- 存檔（info.json noise7 = All in Test result 結構）、summary、TestID_結果.csv
    info = {"seq": seq, "time": (t0 or __import__("datetime").datetime.now()).isoformat(timespec="milliseconds"),
            "slave_triggered": s_ok0, "idn": {ln.model: getattr(ln.dev, "idn", "") if ln.dev is not None else "" for ln in (ms, ss)},
            "trig": cap._trig_how, "gap_before": cap._gap_note,
            "channels": {m: c["chans"][m] for m in c["chans"]}, "direction": "", "means": {}, "arb": cap._arb_info,
            "noise7": _jsonable(res)}
    if nvme_res is not None:
        info["nvme"] = {k: v for k, v in nvme_res.items() if k != "drives"}
        info["nvme"]["drives"] = nvme_res.get("drives", [])
    if after is not None:                                  # 0.149：注入關掉後認碟（含 link reset／重開主機）
        info["nvme_after"] = {k: v for k, v in after.items() if k != "drives"}
    env_i = cap._env_info(seq)
    if env_i:
        info["env"] = env_i
    pth = os.path.join(folder, f"{pre}info.json")
    with open(pth, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    files.append(pth)
    cap._summary(seq, t0 or __import__("datetime").datetime.now(), s_ok0, folder, "", len(files))
    _tid_row(cap, seq, folder, res)
    cap._gap_note = ""
    cap.log(f"✓ 第 {seq}{'' if n_tot <= 0 else f'/{n_tot}'} 次 Test ID 7 {tag}：{res['verdict']}（{res['notes'][:160]}）→ {folder}")
    return {"forced": True, "seq": seq, "N": n_tot, "time": (t0.strftime("%H:%M:%S") if t0 else ""), "folder": folder,
            "files": files, "stack": out_main, "pngs": pngs_main or {}, "waves": waves_main, "slave_ok": s_ok0, "direction": "",
            "rail_rows": None, "design_png": None, "pmeas": [], "nvme": nvme_res, "verdict": res["verdict"]}


IDLE_DROP_V = 0.06        # 0.166：打 noise 前 VIN 平均比 Idle 基準低這麼多 → 碟自己在忙（12-18 實測：忙 3.21 V、閒 3.33 V；工具預設）
IDLE_WAIT_S = 60.0       # 最多等碟忙完這麼久；忙不完 → 低邊照 Workload 放寬到 −10 %，照打、記在結果
IDLE_POLL_S = 5.0


def idle_wait(cap, st, prog, seq, tag):
    """0.166（12-18 整晚 147 次有 23 次、每 9 個頻點一次：沒跑 fio，碟自己忙、VIN 掉 120 mV → 補償誤判超出 −5 %、注入不足 ERROR）
    打 noise 前先看 VIN：比 Idle 基準低 > IDLE_DROP_V → 等它忙完。→ 說明；碟是閒的／沒有基準／不是 ripple board 供電 → ''"""
    from .capture import Stopped
    st["busy"] = False
    ref = (((st.get("ref") or {}).get("Idle") or {}).get("VIN") or {}).get("mean")
    if not st.get("rb") or ref is None:
        return ""
    n, m0 = int(IDLE_WAIT_S / IDLE_POLL_S), None
    for k in range(n + 1):
        t, y = _cal_shot(cap, seq, VIN_CH, "VIN")
        m = rb_vin_check(st, {"VIN": (t, y)}, wl=True)
        if ref - m <= IDLE_DROP_V:
            if k:
                cap.log(f"{tag}：等 {k * IDLE_POLL_S:g} s 碟忙完，VIN 平均 {m0:.3f} → {m:.3f} V（Idle 基準 {ref:.3f} V）→ 開始打 noise")
            return ""
        if m0 is None:
            m0 = m
            cap.log(f"⏳ {tag}：沒跑 Workload，VIN 平均卻只有 {m:.3f} V（Idle 基準 {ref:.3f} V）→ 碟自己在忙，最多等 {IDLE_WAIT_S:g} s")
        if k < n:
            prog("waiting", msg=f"{tag}：碟自己在忙（VIN {m:.3f} V），等它閒下來 {k * IDLE_POLL_S:g}／{IDLE_WAIT_S:g} s")
            if cap.stop_evt.wait(IDLE_POLL_S):
                raise Stopped()
    st["busy"] = True
    txt = f"Idle 時碟自己在忙：VIN 平均 {m:.3f} V，比 Idle 基準 {ref:.3f} V 低 {(ref - m) * 1e3:.0f} mV"
    cap.log(f"⚠ {tag}：等了 {IDLE_WAIT_S:g} s 還在忙 → 照打，補償低邊放寬到 −{RB_LOW_WL * 100:g} %（同 Workload）")
    return txt


def compensate(cap, st, case, res, prog, seq, tag):
    """0.155 振幅自動補償：DUT 接著，量 VIN（6104B C1）注入成分 → 按比例調 T3AFG → 再量，到目標 ±3 % 為止（0.156 填 2 → 一直加到最大）。
    每一級先檢查再往上：VIN 峰值超出標稱 ±5 % → 退回前一級（第一級就超出 → 減半再量）；失真只記錄"""
    f, mx = case["freq_hz"], comp_max(st["p"])
    out, good, tr, stop = comp_to(cap, st, case, float("inf") if mx else case["vpp_v"] * 1e3, float(res["fg_out_v"]), prog, seq, tag)
    res["fg_out_v"] = out
    if good is not None:
        st.setdefault("comp_out", {})[f] = out
    thd = (good or {}).get("thd")
    dist = f"，失真 {thd * 100:.0f} %" if thd is not None and thd > COMP_THD else ""
    res["comp"] = {"steps": tr, "out_v": round(out, 4), "stop": stop, "max": mx, "thd": thd,
                   "text": f"T3AFG 補償到 {out * 1e3:.0f} mVpp{dist}" + (f"，{stop}" if stop else "")}
    cap.log(f"補償 {case['freq_label']} 完成：T3AFG {out * 1e3:.0f} mVpp" + (f"（{stop}）" if stop else ""))


def comp_to(cap, st, case, tgt, out, prog, seq, tag, wl=False):
    """T3AFG 從 out（V，已在輸出）調到 VIN 注入成分 = tgt mVpp → (最後的 T3AFG V, 最後合格那級 or None, 每一級, 停的原因)；
    wl = 正在跑 Workload（0.185 找極限）：低邊用 Workload 的 −10 %"""
    from .capture import Stopped
    f, vin = case["freq_hz"], st["vin"]
    tr, stop, good, base = [], "", None, None
    low = RB_LOW_WL if wl or st.get("busy") else RB_TOL          # 0.166：碟自己在忙 → 低邊同 Workload
    lim = f"{vin:g} V ±{RB_TOL * 100:g} %" if low == RB_TOL else f"{vin:g} V +{RB_TOL * 100:g}／−{low * 100:g} %"

    def drive(v):
        cap.fg.call(lambda d: d.program(f, v))
        cap.fg.call(lambda d: d.output(True))
        st["fg_on"] = True
    for k in range(COMP_N):
        prog("waiting", msg=f"{tag}：補償第 {k + 1} 級，T3AFG {out * 1e3:.0f} mVpp")
        if cap.stop_evt.wait(COMP_SETTLE_S):
            raise Stopped()
        t, y = _cal_shot(cap, seq, VIN_CH, "VIN")
        rb_vin_check(st, {"VIN": (t, y)}, wl=bool(wl or st.get("busy")))
        m = inj_vpp(t, y, f)
        if not m:
            stop = "這個頻率算不出 VIN 注入成分（取樣率不夠或讀值無效）"
            break
        d, lo, hi = distortion(t, y, f, m), float(y.min()), float(y.max())
        base = float(np.mean(y)) if base is None else base
        x = {"out_v": round(out, 4), "meas_mv": round(m, 2), "vpp_mv": round((hi - lo) * 1e3, 1), "thd": None if d is None else round(d, 4), "min_v": round(lo, 4), "max_v": round(hi, 4)}
        tr.append(x)
        cap.log(f"補償 {case['freq_label']} 第 {k + 1} 級：T3AFG {out * 1e3:.0f} mVpp → VIN 注入成分 {m:.1f} mVpp、整體 {(hi - lo) * 1e3:.0f} mVpp"
                + (f"、失真 {d * 100:.1f} %" if d is not None else "") + f"、{lo:.3f}–{hi:.3f} V")
        bad = f"VIN {lo:.3f}–{hi:.3f} V 超出 {lim}" if hi > vin * (1 + RB_TOL) or lo < vin * (1 - low) else ""
        if bad:
            if good is None and out > 0.02:                 # 第一級就超出 → 減半再量
                out /= 2
                drive(out)
                stop = bad
                continue
            stop = bad + "，退回前一級"
            if good is not None:
                out = good["out_v"]
                drive(out)
            break
        if stop and good is None:                           # 減半後才合格：不再往上加
            good = x
            break
        good = x
        if abs(m / tgt - 1) <= COMP_TOL:
            break
        room = comp_room(lo, hi, base, vin, low)
        if m < tgt and room < 1.03:
            stop = f"VIN {lo:.3f}–{hi:.3f} V，已到 {lim} 邊界"
            break
        new = comp_next(out, m, tgt, room)
        if new <= out * 1.001 and m < tgt:
            stop = f"T3AFG 已到上限 {COMP_MAX_V:g} Vpp"
            break
        if k == COMP_N - 1:
            stop = f"補了 {COMP_N} 級還沒到"
            break
        out = new
        drive(out)
    return out, good, tr, stop


def _cal_shot(cap, seq, ch=CAL_CH, name="ripple out"):
    """空載校正／自動補償：只用輔 6104B，強制擷取、只讀一個通道 → (t, y)"""
    from .capture import SLAVE_WAIT_S, TriggerTimeout, Stopped, arm_single, pretrig_s, wait_idle
    ss = cap.links["slave"]
    view_end(cap, getattr(cap, "_n7", None))
    arm_single(ss, cap.stop_evt)
    if cap.stop_evt.wait(pretrig_s(ss) + 0.2):
        raise Stopped()
    if not cap._force(ss, SLAVE_WAIT_S):
        raise TriggerTimeout("空載校正：輔 6104B 強制擷取沒完成")
    wait_idle(ss)
    t, y, _m, _raw = cap._read_wave(ss, ch, name, seq)
    return np.asarray(t, float), np.asarray(y, float)


def cal_case(cap, seq, n_tot, case, de, res, folder, prog):
    """0.154 空載校正一個頻點：T3AFG 由（目標 ÷ 注入增益）開始 → 量 ripple out 注入成分 → 按比例調 → 再量，到 ±5 % 內為止（最多 4 次）"""
    import datetime as _dt
    import json
    import os
    from .capture import Stopped
    st, f, lab = cap._n7, case["freq_hz"], case["freq_label"]
    tag = f"Case {de['case']} {lab}"
    t0, tr, png = _dt.datetime.now(), [], None
    cap._bad_w = set()
    if case["src"] is None:
        res["na"] = case["point"]
    else:
        tgt = case["vpp_v"] * 1e3
        out = min(CAL_MAX_V, case["vpp_v"] / gain(st["p"]))
        try:
            for k in range(4):
                cap.fg.call(lambda d, o=out: d.program(f, o))
                cap.fg.call(lambda d: d.output(True))
                st["fg_on"] = True
                prog("waiting", msg=f"{tag}：空載校正第 {k + 1} 次，T3AFG {out * 1e3:.0f} mVpp")
                if cap.stop_evt.wait(CAL_SETTLE_S):
                    raise Stopped()
                t, y = _cal_shot(cap, seq)
                dc, m = float(np.mean(y)), inj_vpp(t, y, f)
                if abs(dc - st["vin"]) > RB_TOL * st["vin"]:
                    raise RuntimeError(f"空載校正：6104B C{CAL_CH} 平均 {dc:.3f} V，不是 ripple out 的 {st['vin']:g} V → 停止"
                                       f"（C{CAL_CH} 要夾在 ripple board J5、GND 夾 J5 GND；ripple board 要有電）")
                if m is None or m <= 0:
                    raise RuntimeError(f"空載校正 {lab}：取樣率不夠或波形讀值無效，算不出注入成分")
                tr.append({"out_v": round(out, 5), "meas_mv": round(m, 2), "dc_v": round(dc, 4)})
                cap.log(f"空載校正 {lab} 第 {k + 1} 次：T3AFG {out * 1e3:.1f} mVpp → ripple out {m:.1f} mVpp（平均 {dc:.3f} V）")
                if 20e3 <= f <= 200e3 and m / (out * 1e3) < 0.35:     # 空載應該約 0.5；接著 DUT：22K 0.32、33K 0.17
                    raise RuntimeError(f"空載校正 {lab}：ripple out 只有 T3AFG 的 {m / (out * 1e3):.2f} 倍（空載約 0.5）→ DUT 好像還接著，停止。"
                                       "請關主機、關 ripple board、從 J5 拔開 DUT 的線")
                if abs(m / tgt - 1) <= 0.01 or (k and out >= CAL_MAX_V):
                    break
                if k < 3:
                    out = min(CAL_MAX_V, out * tgt / m)
            png = os.path.join(folder, f"{seq:04d}_空載校正_{lab}_6104B_實圖.png")
            with open(png, "wb") as fh:
                fh.write(cap.links["slave"].call(lambda d: d.screen_png()))
        finally:
            _inject_off(cap, st, why=f"空載校正 {lab}")
        last = min(tr, key=lambda x: abs(x["meas_mv"] - tgt))
        ok = abs(last["meas_mv"] / tgt - 1) <= CAL_TOL
        rec = dict(last, target_mv=tgt, ok=ok, time=f"{_dt.datetime.now():%Y-%m-%d %H:%M}", label=lab)
        cal_save(f, rec)
        res["cal"] = dict(rec, tries=tr)
        res["inj_ok"] = (f"{'校正 OK' if ok else '校正不到位'}：ripple out {last['meas_mv']:.1f} mVpp（目標 {tgt:g} ±{CAL_TOL * 100:g} %），"
                         f"T3AFG {last['out_v'] * 1e3:.1f} mVpp")
        if not ok:
            res["env"] = res["inj_ok"] + f"（T3AFG 上限 {CAL_MAX_V:g} Vpp）"
    res["rec"] = NA                                        # 沒接 DUT，不能寫 PASS
    res["verdict"] = "ERROR" if res.get("env") else NA
    res["why"] = res.get("env") or ""
    res["notes"] = "空載校正，沒有接 DUT，不是測試結果：" + (res.get("na") or res.get("inj_ok") or "")
    res["wl_name"], res["wl_note"], res["link_disp"] = "—", "空載校正不跑", NA
    files = [png] if png else []
    info = {"seq": seq, "time": t0.isoformat(timespec="milliseconds"), "slave_triggered": True, "trig": cap._trig_how,
            "gap_before": cap._gap_note, "channels": {m: cap.cfg["chans"][m] for m in cap.cfg["chans"]}, "direction": "", "means": {},
            "arb": cap._arb_info, "noise7": _jsonable(res)}
    pth = os.path.join(folder, f"{seq:04d}_info.json")
    with open(pth, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    files.append(pth)
    cap._summary(seq, t0, True, folder, "", len(files))
    _tid_row(cap, seq, folder, res)
    cap._gap_note = ""
    cap.log(f"{'⚠' if res.get('env') else '✓'} 第 {seq}／{n_tot} 次 {tag}：{res['notes']}")
    return {"forced": True, "seq": seq, "N": n_tot, "time": t0.strftime("%H:%M:%S"), "folder": folder, "files": files, "stack": None,
            "pngs": {}, "waves": {}, "slave_ok": True, "direction": "", "rail_rows": None, "design_png": None, "pmeas": [],
            "nvme": None, "verdict": res["verdict"]}


def _tid_row(cap, seq, folder, res):
    import os
    x = cap._tid_info()
    if x is None:
        return
    cap._tid_rows.append([seq, "Test ID 7", x.get("case", ""), x.get("case_label", ""), x.get("point", ""),
                          cap._trig_how, res.get("verdict") or res.get("rec") or NA, res.get("notes") or "",
                          os.path.basename(folder) if folder else ""])
    cap._tid_write()


def _host(cap):
    """Workload 用的測試主機（共用 pclink 連線）→ (AgentNvme or None, 原因)"""
    from . import nvmehost as NH
    n = cap.cfg.get("nvme") or {}
    if not n.get("on"):
        return None, "沒勾 ④ 自動認碟（沒有測試主機）→ 不跑 Workload"
    if n.get("sim", True):
        return None, "示範模式（模擬測試主機）→ 不跑 Workload"
    try:
        return NH.agent_host(n.get("agent")), ""
    except Exception as e:  # noqa: BLE001
        return None, f"測試主機沒有連線：{e}"


def _jsonable(o):
    """info.json 用：numpy 數字換成一般數字"""
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o
