# -*- coding: utf-8 -*-
"""PJ2 設計對照圖（每個 rail 的設計電壓、rail→rail 上電時序、soft-start 時間 vs 實測）

2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示方便與實際對照）」

設計值一律從 Autotest_tool 讀（單一來源，不另抄）：
  · 電壓 typ／min／max：dut_power/M2_3V3_PowerIC_DesignSpec.json（PJ2-GW3T84P 4AX schematic＋RT5147WSC-01 POR）
  · 上電時間槽、soft-start、nRESET delay：u2core.designspec 的 M2_START_MS／M2_SOFTSTART_RANGE_MS／M2_RSTN_DELAY_MS
    （RT5147WSC-01 POR；TPS62826 U502／U503 tSS）
讀不到 Autotest_tool 時用下面 FALLBACK（同 2026-12-03 的值），圖上會註明。

圖（PNG）：左 = 上電時序圖（時間以 CORE 開始為 0；每個 rail 一條軌，實線 = 設計斜坡，虛線 = 實測波形
（正規化、對齊實測 CORE 開始）），右 = 對照表（設計電壓 vs 實測穩定平均、開始時間、soft-start），
超出設計範圍標紅、在範圍內標綠。設計值非正式規格，只記錄對照。
"""
from __future__ import annotations

import json
import os

import numpy as np

DUT = "PJ2-GW3T84P（M.2 3.3 V）"
SRC_SCH = "DesignSpec_MD/M2/PJ2-GW3T84P_V4A_0605_Final.md"
SRC_JSON = "dut_power/M2_3V3_PowerIC_DesignSpec.json"
SRC_POR = "RT5147WSC-01 POR（u2core.designspec M2_*）"

# 讀不到 Autotest_tool 時的備用值（2026-12-03 自 u2core.designspec／M2 設計表抄出；以 Autotest_tool 為準）
FALLBACK = {
    "volt": {"VIN": (3.3, 3.135, 3.465), "CORE": (0.78, 0.7683, 0.7917), "PHYIO": (0.91, 0.8963, 0.9236),
             "DDRVPP": (1.8, 1.773, 1.827), "DDRIO": (1.1, 1.0835, 1.1165), "NFCORE": (2.5, 2.4625, 2.5375),
             "NFIO": (1.2, 1.1762, 1.2242), "GPIO": (1.8, 1.7585, 1.8425), "VBUS": (3.3, None, None),
             "BUSPG": (1.8, None, None), "RSTn": (1.8, None, None)},
    "start": {"CORE": 0.75, "PHYIO": 0.75, "DDRVPP": 2.0, "DDRIO": 3.0, "NFCORE": 3.25},
    "ss": {"CORE": (0.25, 0.40), "PHYIO": (0.25, 0.40), "DDRIO": (0.25, 0.40), "NFCORE": (0.25, 0.40),
           "DDRVPP": (0.225, 0.225), "NFIO": (1.0, 1.0), "GPIO": (1.0, 1.0)},
    "rst_ms": 8.0,
}
# 電源來源（PJ2 schematic／設計表 note）
SOURCE = {"CORE": "RT5147 Buck3 · P_SOCCORE_0V75", "PHYIO": "RT5147 Buck2 · P_SOCPHY_0V9",
          "DDRVPP": "RT5147 LDO1 · P_DDRVDD1_1V8", "DDRIO": "RT5147 Buck4 · P_DDRVDD2/VDDQ_1V1",
          "NFCORE": "RT5147 Buck1 · P_NFVCC_2V5", "NFIO": "U502 TPS62826 · P_NFVCCQ_1V2，EN←NFCORE",
          "GPIO": "U503 TPS62826 · P_1V8，EN←P_SB", "VIN": "M.2 3.3 V ±5 %",
          "RSTn": "RT5147 nRESET：CORE POK ＋ 8 ms", "VBUS": "MP5519 PLP", "BUSPG": "MP5519 PG", "IBUS": "MP5519 預充 150 mA"}
ORDER = ("VIN", "CORE", "PHYIO", "DDRVPP", "DDRIO", "NFCORE", "NFIO", "GPIO", "RSTn")
TPS_DELAY_MS = 0.25          # TPS62826 tSS 1.25 ms 含約 250 µs EN 延遲 → 斜坡從 EN 後 0.25 ms 開始


def load():
    """→ dict(volt={rail: (typ, min, max)}, start={rail: ms 以 CORE 開始為 0}, ss={rail: (typ, max) ms, 0–100 %},
    rst=ms 以 CORE 開始為 0, src=說明, fallback=bool)"""
    fb = False
    volt = dict(FALLBACK["volt"])
    import sys
    from . import tooldir
    roots = [tooldir.setup() or os.environ.get("U2_TOOL_DIR", ""), getattr(sys, "_MEIPASS", "")]   # exe：打包在 _internal
    p = next((os.path.join(r, SRC_JSON) for r in roots if r and os.path.isfile(os.path.join(r, SRC_JSON))), None)
    try:
        with open(p, encoding="utf-8") as f:
            for r in json.load(f)["rails"]:
                volt[r["ch"]] = (r.get("nom"), r.get("min"), r.get("max"))
    except Exception:  # noqa: BLE001
        fb = True
    try:
        from u2core import designspec as DS
        st, ss, rst = dict(DS.M2_START_MS), dict(DS.M2_SOFTSTART_RANGE_MS), float(DS.M2_RSTN_DELAY_MS)
    except Exception:  # noqa: BLE001
        st, ss, rst, fb = dict(FALLBACK["start"]), dict(FALLBACK["ss"]), FALLBACK["rst_ms"], True
    c0 = st.get("CORE", 0.75)
    start = {k: v - c0 for k, v in st.items()}
    nfc_pg = start.get("NFCORE", 2.5) + ss.get("NFCORE", (0.25,))[0]
    start["NFIO"] = nfc_pg + TPS_DELAY_MS                       # U502 EN = P_NFVCC_2V5 → NFCORE PG 後
    core_pok = start.get("CORE", 0.0) + ss.get("CORE", (0.25,))[0]
    return {"volt": volt, "start": start, "ss": ss, "rst": core_pok + rst, "fallback": fb,
            "src": f"{SRC_SCH}；{SRC_JSON}；{SRC_POR}" + ("（讀不到 Autotest_tool，用內建備用值）" if fb else "")}


# 2026-12-07 使用者：「DC margin 帶入 EQ1／PJ2 比較」→ 各 rail 穩態電壓的設計範圍（DUT 依 VIN 標稱自動選）
DC_DUT = {"PJ2": ("PJ2-GW3T84P（M.2 3.3 V）", "dut_power/M2_3V3_PowerIC_DesignSpec.json"),
          "EQ1": ("EQ1（U.2 12 V）", "dut_power/U2_12V_PowerIC_DesignSpec.json")}
DC_FALLBACK = {   # 讀不到 Autotest_tool 時的備用值（2026-12-07 自 dut_power/*.json 抄出；以 Autotest_tool 為準）
    "PJ2": FALLBACK["volt"],
    "EQ1": {"VIN": (12.0, 11.4, 13.2), "CORE": (0.84, 0.8443, 0.8703), "DDRVPP": (2.5, 2.4629, 2.5439),
            "GPIO": (1.8, 1.772, 1.8298), "DDRIO": (1.2, 1.1874, 1.2126), "PHYIO": (1.2, None, None),
            "NFIO": (1.2, 1.1874, 1.2126), "NFCORE": (2.5, 2.4632, 2.5168), "VBUS": (12.0, None, None),
            "BUSPG": (1.8, None, None), "RSTn": (1.8, None, None)},
}


def dc_dut(vin):
    """VIN 標稱 → "PJ2"（M.2，< 6 V）／"EQ1"（U.2 12 V）；讀不到 → None"""
    try:
        v = float(str(vin).split("/")[0])
    except (TypeError, ValueError):
        return None
    return "PJ2" if v < 6.0 else "EQ1"


def dc_ref(vin=None, dut=None):
    """DC 穩態電壓設計值 → {"dut": "PJ2"/"EQ1", "name", "volt": {rail: (typ, min, max)}, "src", "fallback"}；
    設計值從 Autotest_tool dut_power/*.json 讀（單一來源），讀不到用 DC_FALLBACK。設計值非正式規格。"""
    import sys
    from . import tooldir
    key = dut or dc_dut(vin)
    if key not in DC_DUT:
        return None
    name, rel = DC_DUT[key]
    volt, fb = dict(DC_FALLBACK[key]), False
    roots = [tooldir.setup() or os.environ.get("U2_TOOL_DIR", ""), getattr(sys, "_MEIPASS", "")]
    p = next((os.path.join(r, rel) for r in roots if r and os.path.isfile(os.path.join(r, rel))), None)
    try:
        with open(p, encoding="utf-8") as f:
            volt = {r["ch"]: (r.get("nom"), r.get("min"), r.get("max")) for r in json.load(f)["rails"]}
    except Exception:  # noqa: BLE001
        fb = True
    return {"dut": key, "name": name, "volt": volt, "fallback": fb, "limits": vin_limits(key),
            "src": rel + ("（讀不到 Autotest_tool，用內建備用值）" if fb else "")}


# 12-07 使用者：「OVP／UVLO spec in」→ DC margin 的 VIN 準位對 DUT 上各 IC 的 VIN 保護／偵測門檻。
#   kind "uv"：VIN 要高於這個門檻才正常（UVLO、VBUS_DET、BUSPG release、Reset IC）；"ov"：要低於（OVP、VCLAMP、AVIN OV）
#   PLP IC 門檻（VBUS_DET／BUSPG release／Input OVP）由 Autotest_tool u2core.plpparams.calc 依線路圖分壓算（最差組合），
#   其他照 datasheet 表（出處寫在 src）。M.2 上 VBUS ≈ VIN（MP5519 eFuse 導通），RT5147 AVIN 接 VBUS。
VIN_LIMITS_FALLBACK = {
    "PJ2": [("MP5519 VIN UVLO ↓（MODE LOW）", "uv", 2.1, 2.2, 2.3, "MP5519 Rev.1.0 p.7"),
            ("RT5147 AVIN UVLO ↓", "uv", 2.4, 2.5, 2.6, "RT5147 DS-P00 p.9"),
            ("MP5519 VBUS_DET（BUSPG ↓，PLP 接手）", "uv", 2.7365, 2.8222, 2.9101, "MP5519 p.8 × FBD 100k/27k"),
            ("MP5519 BUSPG release ↑", "uv", 2.9622, 3.0531, 3.1463, "MP5519 p.7 VPGB_RISING × FBR(FBB) 150k/39k"),
            ("RT5147 AVIN POK OV ↑（旗標，REG0x10 b7=0）", "ov", 3.38, 3.5, 3.62, "RT5147 DS-P00 p.9"),
            ("MP5519 VCLAMP（Input OVP，MODE LOW）", "ov", 3.7, 3.7, 3.95, "MP5519 Rev.1.0 p.7"),
            ("RT5147 AVIN OV ↑", "ov", 3.8, 3.9, 4.0, "RT5147 DS-P00 p.9")],
    "EQ1": [("Reset IC R3150N018A −VDET（VBUS ↓）", "uv", 5.91, 6.0, 6.09, "DesignSpec_MD/ResetIC_Spec.md"),
            ("SGM41664 VBUS_DET（BUSPG ↓，PLP 接手）", "uv", 8.1081, 8.47, 8.8286, "SGM41664 p.5–6 × FBD 分壓"),
            ("SGM41664 BUSPG release ↑", "uv", 9.1952, 9.7367, 10.233, "SGM41664 p.5 × FBR 分壓"),
            ("SGM41664 Input OVP（OVP pin float = 12 V）", "ov", 13.77, 14.10, 14.45, "SGM41664 p.5")],
}


def vin_limits(dut):
    """DUT（"PJ2"／"EQ1"）→ [{"name","kind","lo","typ","hi","src"}]；PLP IC 門檻優先用 Autotest_tool plpparams 算"""
    rows = [dict(zip(("name", "kind", "lo", "typ", "hi", "src"), r)) for r in VIN_LIMITS_FALLBACK.get(dut, [])]
    try:
        from u2core import plpparams as P
        d = P.m2_mp_design() if dut == "PJ2" else P.Design()
        o = P.calc(d)
        live = {"VBUS_DET": o["det_w"], "BUSPG release": o["rel_w"], "Input OVP": o["ovp_in"], "VCLAMP": o["ovp_in"]}
        for r in rows:
            for k, w in live.items():
                if k in r["name"] and r["name"].startswith(("MP5519", "SGM41664")):
                    r["lo"], r["typ"], r["hi"] = (float(x) for x in w)
    except Exception:  # noqa: BLE001
        pass
    return rows


# ---------------------------------------------------------------- 0.116 MP5519／Reset spec（實測對比表用）
# 12-10 使用者：「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」「Reset 觸發也要有實際量測表格跟 spec 對比」
# → 數值一律從 Autotest_tool 算（單一來源）：u2core.plpparams.calc(m2_mp_design())（線路圖分壓 ±1 % R 最差組合、t_TPOR、t_DVDT、
#   hold-up Eq.9）、designspec.VIN_LIMITS["M2"]（RT5147 AVIN UVLO）、resetprofile.PARAMS["M2"]（Test ID 5 Reset 門檻）。
#   讀不到 Autotest_tool 用下面備用值（2026-12-10 由上述模組算出；以 Autotest_tool 為準）。設計值非正式規格，只當對比參考。
MP_DS = "MP5519 DS Rev.1.0"
PLP_SPEC_FALLBACK = {
    "det": (2.736545, 2.822222, 2.910122), "reg": (2.819065, 2.907692, 2.998627), "rel": (2.962165, 3.053077, 3.146343),
    "tpor_ms": 3.4, "dvdt_ms": 1.2, "mp_uvlo_r": (2.4, 2.5, 2.6), "mp_uvlo_f": (2.1, 2.2, 2.3),
    "pmic_uvlo_f": (2.4, 2.5, 2.6), "rst_rise": (2.725, 2.725, 3.1), "rst_fall": (2.4, 2.5, 2.6),
    "hold_ref": (1.5, 158.5, 114.3),          # (負載 W, typ ms, worst ms)：沒有 Autotest_tool 時照 E·η/P 等比換算
}
PLP_SPEC_SRC = {
    "det": MP_DS + " p.8 VDET_REF 0.591–0.609 V × FBD 100k/27k（±1 % R）",
    "reg": MP_DS + " p.8 VFBB_REF 0.591–0.609 V × FBR 150k/39k（±1 % R）",
    "rel": MP_DS + " p.7 VPGB_RISING 0.621–0.639 V × FBR 150k/39k（VDET、VFBB 都要過）",
    "tpor": MP_DS + " p.7／p.17 Eq.1：t_TPOR = 0.34 × C_TPOR（10 nF）",
    "dvdt": MP_DS + " p.7：C_DVDT 10 nF、VBUS 10→90 %（DS 條件 MODE high；PJ2 MODE 接 GND）；p.17 Eq.2 0.14 × C = 1.4 ms",
    "pmic": "RT5147 DS-P00 p.9 AVIN UVLO falling（AVIN 接 VBUS）",
    "rst_rise": "RT5147 SYSMON（AVIN 過才開始上電；Autotest_tool resetprofile M2 Reset L→H）",
    "rst_fall": "RT5147 AVIN UVLO falling（Autotest_tool resetprofile M2 Reset H→L）",
    "hold": MP_DS + " p.25 Eq.9：t = ½·C_STR·(VSTR² − VBUS_REG²)·η ／ P；C_STR 560 µF、VSTR 31.2 V、η 88 %；"
                    "worst = 80 % C、VSTR min、VBUS_REG max",
    "qpor": MP_DS + " p.19 QPOR、PLP_CTRL3（13h）出廠 MTP 預設 01：VIN 回來 e-fuse 要等 PLP 放完才接回",
}
QPOR_DEFAULT = "01"
PLP_MIN_LOAD_W = 0.3       # 負載 < 0.3 W（IBUS 沒接、只量到探棒零點）→ 不算設計 hold-up（不然會算出幾秒，誤判撐太短）
TPOR_CROSS_FRAC = 0.1      # VIN 爬過 MP5519 UVLO ↑ 範圍（2.4→2.6 V）超過 t_TPOR 的 10 % → 起點不準，t_TPOR 不比


def _tri(x):
    return tuple(round(float(v), 6) for v in x)


def plp_spec(vin=None, dut=None):
    """PJ2（M.2 3.3 V，MP5519＋RT5147）的 spec → dict（det／reg／rel／hyst：(min, typ, max) V；tpor_ms、dvdt_ms：typ；
    pmic_uvlo_f、rst_rise、rst_fall、mp_uvlo_r／f：(min, typ, max) V；hold(p_w) → (typ, worst) ms；src；fallback）。
    不是 PJ2（EQ1 U.2 是 SGM41664）→ None"""
    key = dut or dc_dut(vin)
    if key != "PJ2":
        return None
    sp = {k: v for k, v in PLP_SPEC_FALLBACK.items()}
    sp["fallback"] = True
    calc = []                                  # Autotest_tool plpparams 可用 → [fn(p_w) → (typ, worst)]
    try:
        from u2core import plpparams as P
        o = P.calc(P.m2_mp_design())
        sp.update(det=_tri(o["det_w"]), reg=_tri(o["reg_w"]), rel=_tri(o["rel_w"]),
                  tpor_ms=round(float(o["tdly"]), 3), dvdt_ms=round(float(o["tss"]), 3), fallback=False)
        for r in P.MP_DS_ROWS:
            if "VIN UVLO" in r[0] and "/" in r[1]:
                lo, ty, hi = ([float(x) for x in str(c).split("/")] for c in r[1:4])
                sp["mp_uvlo_r"], sp["mp_uvlo_f"] = (lo[0], ty[0], hi[0]), (lo[1], ty[1], hi[1])

        def _hold_at(p_w):
            d = P.m2_mp_design()
            d.ibus_src, d.ibus = "手動", float(p_w) / P.calc_reg_typ(d)
            oo = P.calc(d)
            return round(float(oo["hold"]), 1), round(float(oo["hold_w"]), 1)
        calc.append(_hold_at)
    except Exception:  # noqa: BLE001
        pass
    try:
        from u2core import designspec as D
        for nm, _k, lo, ty, hi, _src in D.VIN_LIMITS["M2"]:
            if nm.startswith("RT5147 AVIN UVLO"):
                sp["pmic_uvlo_f"] = (float(lo), float(ty), float(hi))
    except Exception:  # noqa: BLE001
        pass
    try:
        from u2core import resetprofile as R
        m = R.PARAMS["M2"]
        sp["rst_rise"] = tuple(float(m[f"Reset L→H {k} (V)"]) for k in ("min", "typ", "max"))
        sp["rst_fall"] = tuple(float(m[f"Reset H→L {k} (V)"]) for k in ("min", "typ", "max"))
    except Exception:  # noqa: BLE001
        pass
    d_, r_ = sp["det"], sp["rel"]
    sp["hyst"] = (round(r_[0] - d_[2], 4), round(r_[1] - d_[1], 4), round(r_[2] - d_[0], 4))

    def hold(p_w):
        """負載功率 W → 設計 hold-up (typ, worst) ms；沒有負載 → None"""
        try:
            p = float(p_w)
        except (TypeError, ValueError):
            return None
        if not p or p < PLP_MIN_LOAD_W:
            return None
        if calc:
            try:
                return calc[0](p)
            except Exception:  # noqa: BLE001
                pass
        p0, ty, wo = PLP_SPEC_FALLBACK["hold_ref"]
        return round(ty * p0 / p, 1), round(wo * p0 / p, 1)
    sp["hold"] = hold
    sp["qpor"] = QPOR_DEFAULT
    sp["src"] = dict(PLP_SPEC_SRC)
    return sp


def tpor_ok(on, sp):
    """冷開機實測點能不能拿來比 t_TPOR：VIN 爬過 MP5519 UVLO ↑ 範圍要夠快（≤ t_TPOR 的 10 %）；階梯、慢斜坡 → False"""
    x = (on or {}).get("uvlo_cross_ms")
    return x is not None and float(x) <= TPOR_CROSS_FRAC * float(sp["tpor_ms"])


def in_spec(v, rng):
    """v（或 (a, b) 區間）對 (min, typ, max) → "in"／"high"／"low"；沒有 → None。區間：跟 spec 有重疊就算 in"""
    if v is None or rng is None:
        return None
    a, b = (v, v) if not isinstance(v, (tuple, list)) else (min(v), max(v))
    lo, hi = rng[0], rng[2]
    if a > hi:
        return "high"
    if b < lo:
        return "low"
    return "in"


def vin_judge(lim, v):
    """VIN 對一個門檻 → "ok"（離門檻夠遠）／"edge"（落在 min–max 之間，看個體）／"hit"（一定越過）；v 沒有 → None"""
    if v is None:
        return None
    lo, hi = lim["lo"], lim["hi"]
    if lim["kind"] == "uv":
        return "ok" if v > hi else ("edge" if v >= lo else "hit")
    return "ok" if v < lo else ("edge" if v <= hi else "hit")


def dc_judge(ref, rail, v):
    """實測穩態 v 對設計範圍 → "in"／"low"／"high"；沒有範圍（或 VIN：DC margin 刻意偏離）→ None"""
    if not ref or v is None or rail == "VIN":
        return None
    typ, lo, hi = ref["volt"].get(rail) or (None, None, None)
    if lo is None or hi is None:
        return None
    return "low" if v < lo else ("high" if v > hi else "in")


def measured(rows, rf_lo=10.0, rf_hi=90.0):
    """sequencing.analyze 的列 → {rail: {v, t0(10 % 時間 s), ss(0–100 % 換算 ms), dir}}；只取上電"""
    out = {}
    span = max((rf_hi - rf_lo) / 100.0, 1e-6)
    for r in rows or []:
        n = r.get("name")
        if not n:
            continue
        d = {"v": r.get("v_on"), "dir": r.get("direction")}
        out[n] = d
        if r.get("direction") == "down":                 # 下電：只取電壓，時序是上電的設計
            continue
        if r.get("t_lo") is not None:
            d["t0"] = r["t_lo"]
        if r.get("t_on") is not None and r.get("kind") == "logic":
            d["t0"] = r["t_on"]
        if r.get("rise") is not None and r.get("kind") != "logic":
            d["ss"] = r["rise"] / span * 1e3
    return out


def compare_rows(ref, meas=None):
    """對照表 → [(rail, 來源, 設計 V, 實測 V, V 判定, 開始 設計, 開始 實測, SS 設計, SS 實測)]；時間 ms、以 CORE 開始為 0。
    實測開始 = 10 % 穿越時間換回 0 % 起點（減 0.1 × 實測 SS）。V 判定：in／out／""（沒有範圍或沒實測）"""
    meas = meas or {}
    c = meas.get("CORE", {})
    c0 = None
    if c.get("t0") is not None:
        c0 = c["t0"] - 0.1 * (c.get("ss") or 0.0) / 1e3
    rows = []
    for n in ORDER:
        typ, lo, hi = (ref["volt"].get(n) or (None, None, None))
        m = meas.get(n, {})
        v = m.get("v")
        vd = ""
        if v is not None and lo is not None and hi is not None:
            vd = "in" if lo <= v <= hi else "out"
        dv = "—" if typ is None else (f"{typ:g}" + (f"（{lo:g}–{hi:g}）" if lo is not None and hi is not None else ""))
        mv = "" if v is None else f"{v:.4g}"
        if n == "RSTn":
            st_d = f"{ref['rst']:.2f}"
        elif n in ref["start"]:
            st_d = f"{ref['start'][n]:.2f}"
        elif n == "GPIO":
            st_d = "依 P_SB"
        else:
            st_d = "—"
        st_m = ""
        if c0 is not None and m.get("t0") is not None:
            t_start = m["t0"] - 0.1 * (m.get("ss") or 0.0) / 1e3 if n != "RSTn" else m["t0"]
            st_m = f"{(t_start - c0) * 1e3:.2f}"
        ss = ref["ss"].get(n)
        ss_d = "—" if not ss else (f"{ss[0]:g}" + (f"（≤{ss[1]:g}）" if ss[1] != ss[0] else ""))
        ss_m = "" if m.get("ss") is None else f"{m['ss']:.3g}"
        rows.append((n, SOURCE.get(n, ""), dv, mv, vd, st_d, st_m, ss_d, ss_m))
    return rows


def _design_curve(ref, n, t):
    """設計斜坡（0–1 正規化）：開始前 0、soft-start 內線性、之後 1；RSTn = release 時跳 1；VIN = 0 之前就在"""
    if n == "VIN":
        return np.ones_like(t)
    if n == "RSTn":
        return (t >= ref["rst"]).astype(float)
    if n not in ref["start"]:
        return None
    s0 = ref["start"][n]
    ss = (ref["ss"].get(n) or (0.25,))[0]
    return np.clip((t - s0) / max(ss, 1e-6), 0, 1)


def png(path, waves=None, rows=None, title="", demo=False, size=(16, 9), dpi=100):
    """畫 PJ2 設計對照圖 → path。waves = {(model, ch): (t, y)}（擷取的 raw）、rows = sequencing.analyze 的列；
    兩個都沒有 → 只畫設計。回傳 path"""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.patches import Rectangle
    from .mplfont import families
    from .rails import NAMES
    fam = families()
    ref = load()
    meas = measured(rows)
    tab = compare_rows(ref, meas)
    fig = Figure(figsize=size, dpi=dpi, facecolor="#FFFFFF")
    FigureCanvasAgg(fig)
    head = f"{DUT} 上電設計 vs 實測" + (f"　{title}" if title else "") + ("　（DEMO 模擬波形，非實機）" if demo else "")
    fig.text(0.012, 0.975, head, fontsize=15, fontweight="bold", color="#0077B3", va="top", family=fam)
    fig.text(0.012, 0.935, "時間以 CORE 開始為 0（ms）；實線 = 設計（RT5147 POR 時間槽＋soft-start）、虛線 = 實測（正規化、"
             "對齊實測 CORE 開始）；設計值非正式規格，只記錄對照", fontsize=9.5, color="#57606A", va="top", family=fam)
    ax = fig.add_axes([0.07, 0.07, 0.40, 0.84])
    lanes = [n for n in ORDER]
    nl = len(lanes)
    t = np.linspace(-1.5, 11.0, 2500)
    cols = ["#6E7781", "#0077B3", "#00A0E0", "#B07CFF", "#3BB273", "#FF8A3D", "#E0457B", "#9A6700", "#CF222E"]
    # 實測波形：名稱 → (t, y)
    by_name = {}
    for (m, ch), (tt, yy) in (waves or {}).items():
        try:
            by_name[NAMES[m][int(ch) - 1]] = (np.asarray(tt, float), np.asarray(yy, float))
        except (KeyError, IndexError, ValueError):
            pass
    c0 = None
    cm = meas.get("CORE", {})
    if cm.get("t0") is not None:
        c0 = cm["t0"] - 0.1 * (cm.get("ss") or 0.0) / 1e3
    for i, n in enumerate(lanes):
        base = nl - 1 - i
        col = cols[i % len(cols)]
        ax.axhline(base, color="#D0D7DE", lw=0.6)
        y = _design_curve(ref, n, t)
        if y is not None:
            ax.plot(t, base + 0.1 + 0.75 * y, color=col, lw=2.0)
        if n in ref["start"] and n != "VIN":
            s0 = ref["start"][n]
            ss = (ref["ss"].get(n) or (0.25,))[0]
            ax.annotate("", xy=(s0 + ss, base + 0.93), xytext=(s0, base + 0.93),
                        arrowprops=dict(arrowstyle="<->", color=col, lw=0.9))
            ax.text(s0 + ss + 0.08, base + 0.93, f"SS {ss:g}", fontsize=7.5, color=col, va="center", family=fam)
            ax.text(s0, base + 0.03, f"{s0:.2f}", fontsize=7.5, color=col, ha="center", va="bottom", family=fam)
        if n == "RSTn":
            ax.text(ref["rst"], base + 0.03, f"{ref['rst']:.2f}", fontsize=7.5, color=col, ha="center", va="bottom",
                    family=fam)
        if n == "GPIO":
            ax.text(-1.4, base + 0.5, "EN = P_SB（時間不在 RT5147 POR，看實測）", fontsize=7.5, color=col, va="center",
                    family=fam)
        w = by_name.get(n)
        if w is not None and c0 is not None:
            tt, yy = w
            lo, hi = np.percentile(yy, 1), np.percentile(yy, 99)
            if hi - lo > 1e-6:
                ax.plot((tt - c0) * 1e3, base + 0.1 + 0.75 * np.clip((yy - lo) / (hi - lo), -0.1, 1.1),
                        color="#24292F", lw=1.0, ls="--", alpha=0.85)
        typ = (ref["volt"].get(n) or (None,))[0]
        ax.text(-0.01, base + 0.55, n, transform=ax.get_yaxis_transform(), ha="right", va="center", fontsize=10,
                fontweight="bold", color=col, family=fam)
        if typ is not None:
            ax.text(-0.01, base + 0.2, f"{typ:g} V", transform=ax.get_yaxis_transform(), ha="right", va="center",
                    fontsize=8, color="#57606A", family=fam)
    ax.axvline(0, color="#0077B3", lw=0.8, ls=":")
    ax.set_xlim(t[0], t[-1])
    ax.set_ylim(0, nl)
    ax.set_yticks([])
    ax.set_xlabel("時間（ms，CORE 開始 = 0）", family=fam, fontsize=9)
    ax.grid(axis="x", color="#EAEEF2")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    # 右：對照表
    tx = fig.add_axes([0.50, 0.07, 0.49, 0.84])
    tx.axis("off")
    hdr = ["rail", "設計 V（min–max）", "實測 平均 V", "開始 ms\n設計｜實測", "SS ms（0–100 %）\n設計｜實測", "來源"]
    cw = [0.075, 0.185, 0.085, 0.125, 0.17, 0.36]
    xs = np.cumsum([0] + cw[:-1])
    rh = 1.0 / (len(tab) + 1.6)
    for j, h in enumerate(hdr):
        tx.add_patch(Rectangle(
            (xs[j], 1 - rh * 1.4), cw[j], rh * 1.4, color="#0077B3", transform=tx.transAxes, clip_on=False))
        tx.text(xs[j] + 0.006, 1 - rh * 0.7, h, color="#FFFFFF", fontsize=8.5, fontweight="bold", va="center",
                transform=tx.transAxes, family=fam)
    for i, (n, src, dv, mv, vd, sd, sm, ssd, ssm) in enumerate(tab):
        y0 = 1 - rh * (i + 2.4)
        if i % 2:
            tx.add_patch(Rectangle(
                (0, y0), 1, rh, color="#F6F8FA", transform=tx.transAxes, clip_on=False))
        vals = [n, dv, mv or "—", f"{sd}｜{sm or '—'}", f"{ssd}｜{ssm or '—'}", src]
        for j, v in enumerate(vals):
            colr, bg = "#24292F", None
            if j == 2 and vd:
                colr, bg = ("#1A7F37", "#DAFBE1") if vd == "in" else ("#CF222E", "#FFEBE9")
            if bg:
                tx.add_patch(Rectangle(
                    (xs[j], y0 + rh * 0.08), cw[j] - 0.004, rh * 0.84, color=bg, transform=tx.transAxes, clip_on=False))
            tx.text(xs[j] + 0.006, y0 + rh / 2, v, color=colr, fontsize=8.5 if j < 5 else 7.2,
                    fontweight="bold" if j == 0 else "normal", va="center", transform=tx.transAxes, family=fam,
                    clip_on=False, wrap=False)
    fig.text(0.50, 0.035, "出處：" + ref["src"], fontsize=7.2, color="#57606A", family=fam, wrap=True)
    fig.text(0.50, 0.012, "判定只記錄：實測平均 V 在設計 min–max 內 = 綠、超出 = 紅；開始時間／SS 只列對照，不判定"
             "（實測開始 = 10 % 穿越換回 0 %；SS = 10–90 % 上升時間 ÷ 0.8）", fontsize=7.2, color="#57606A", family=fam)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path, dpi=dpi, facecolor="#FFFFFF")
    return path
