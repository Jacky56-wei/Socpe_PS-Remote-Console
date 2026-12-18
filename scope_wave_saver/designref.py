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
          "RSTn": "RT5147 nRESET：CORE POK ＋ 8 ms", "VBUS": "MP5519 PLP", "BUSPG": "MP5519 PG",
          "VSTR": "MP5519 STRG 儲能（Boost → C_STR 10 顆 560／470 µF 依容量，31.2 V）"}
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
    "EQ1": {"VIN": (12.0, 11.4, 13.2), "CORE": (0.857, 0.8443, 0.8703), "DDRVPP": (2.5, 2.4629, 2.5439),
            "GPIO": (1.8, 1.772, 1.8298), "DDRIO": (1.2, 1.1874, 1.2126), "PHYIO": (1.24, 1.227, 1.253),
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
    # 0.171（12-18 輔 C4 改量 VSTR）：dut_power JSON 沒有 VSTR → 併進 PLP 儲能設計值（typ, min, max；含 ±1 % R 最差組合），
    #   vnom_for 的 VSTR 標稱、Test ID 10 設計值對照 log 都用這個
    if "VSTR" not in volt:
        lo, ty, hi = vstr_design(key)
        volt["VSTR"] = (ty, lo, hi)
    return {"dut": key, "name": name, "volt": volt, "fallback": fb, "limits": vin_limits(key),
            "src": rel + ("（讀不到 Autotest_tool，用內建備用值）" if fb else "") + "；VSTR = " + VSTR_SRC[key]}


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
        d = P.m2_mp_design() if dut == "PJ2" else _eq1_design(P)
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
    # 0.171 VSTR（輔 C4）：Autotest_tool plpparams.calc(m2_mp_design())（MP5519 FBS 300k／12k × VREF，±1 % R 最差組合）
    "vstr": (30.095842, 31.2, 32.336162), "vstr_vref": (30.68, 31.2, 31.72), "strpg": (27.95, 30.42),
    "c_uf": 560.0, "eff": 88.0, "kc": 0.8, "i_chg": 0.5, "t_chg_ms": 326.97, "str_ovp": 36.0, "cap_v": 35.0,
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
    "vstr": "Autotest_tool plpparams（MP5519 FBS 300k／12k × VREF，Burst；±1 % R 最差組合）；C_STR 560 µF／35 V",
    "strpg": "Autotest_tool plpparams：MP5519 STRG PG（VPGS × FBS 分壓）↑ 充飽、↓ 放電",
    "t_chg": "Autotest_tool plpparams t_chg = t_TPOR ＋ t_DVDT ＋ Boost 充到 STRPG（I_chg 0.5 A 估算）",
    "qpor": MP_DS + " p.19 QPOR、PLP_CTRL3（13h）出廠 MTP 預設 01：VIN 回來 e-fuse 要等 PLP 放完才接回",
}
QPOR_DEFAULT = "01"
PLP_MIN_LOAD_W = 0.3       # 負載 < 0.3 W（0.171 起 N6705 VIN 讀回；DUT 沒在跑、只讀到零點）→ 不算設計 hold-up（不然會算出幾秒，誤判撐太短）
TPOR_CROSS_FRAC = 0.1      # VIN 爬過 PLP IC 開啟門檻範圍（MP5519 UVLO ↑ 2.4→2.6 V）超過開啟延遲的 10 % → 起點不準，不比

# 0.117（12-10 使用者：「spec U2 對比 EQ1，M2 對比 PJ2」「這樣 U2 reset 電壓要改？」「Brown out 也要針對 SGM PLP spec 做調整」）
# EQ1（U.2 12 V）：PLP IC SGM41664（BLKFET＋Boost／Buck）、Reset IC R3150N018A 看 VBUS。數值一律從 Autotest_tool 算：
#   u2core.plpparams.calc(Design())（FBD／FBR 分壓 ±1 % R 最差組合、t_DLY、t_SS、hold-up、R3150 門檻與 delay）、
#   resetprofile.PARAMS["U2"]（Test ID 5 Reset 門檻）。VPORR／VPORF 照 DS 表（OVP floating）。讀不到 → 下面備用值（2026-12-10 算出）。
SGM_DS = "SGM41664 REV.B.3"
PLP_SPEC_FALLBACK_EQ1 = {
    "det": (8.108119, 8.47, 8.828566), "reg": (8.909307, 9.353333, 9.748687), "rel": (9.195248, 9.736667, 10.232997),
    "tdly_ms": 25.0, "tss_ms": 16.470588, "uvlo_r": (None, 8.4, 9.0), "uvlo_f": (7.6, 8.0, None),
    "floor": (5.91, 6.0, 6.09), "rst_fall": (5.91, 6.0, 6.09), "rst_rise": (7.092, 7.2, 7.308), "rst_delay_ms": 22.0,
    "rst_delay_lim": (14.3, 22.0, 30.8),      # release delay（min, typ, max）ms：C_D 2.2 nF × 10⁷，−35 %／+40 %
    "rst_det_delay_ms": None,                 # reset（detect）delay：CR（C491）NC → 沒有外加延遲
    "hold_ref": (28.06, 25.6, 18.1),          # (負載 W, typ ms, worst ms)：3 A × VBUS_REG 9.35 V（0.173：VSTR 31.55 V、FBS 27k）
    # VSTR（輔 C4）：Autotest_tool plpparams.calc(Design())（SGM41664 FBS 680k／27k、CV，±1 % R 最差組合）
    "vstr": (30.515525, 31.553148, 32.62004), "vstr_vref": (31.108, 31.553148, 31.998296), "strpg": (26.185185, 27.494444),
    "c_uf": 1800.0, "eff": 88.0, "kc": 0.8, "i_chg": 0.5, "t_chg_ms": 233.45, "str_ovp": 36.0, "cap_v": 35.0,
}
# U.2 EQ1 FBS 下電阻：0.171 曾照 12-18 使用者先給的 30.1k（VSTR 28.43 V）；同一天使用者更正「U2 是上27K」
#   （EQ1 EVT 線路圖第 16 頁 R247 27K/F，PLP-MISC-IO-Lite 0.6.0 也改回 27k）→ 0.173 改回 27k（= Autotest_tool Design() 預設，VSTR 31.55 V）
EQ1_FBS_B_K = 27.0
# 0.119（12-11 使用者：「EQ1 reset ic 有 release delay time／reset delay time，那段也要標記時間出來」）：
#   R3150 treset（detect output delay）= CR × 10⁷、tdelay（release delay）= CD × 10⁷（DesignSpec_MD/R3150N018A-TR-FE.md p.14／p.17）；
#   EQ1 線路圖（DesignSpec_MD/EQ1_Circuit_20260717_1_PLP DCN_EVT.md）：CR = C491 NC（NC/100p）、CD = C492 2.2 nF。
EQ1_RST_DET_NOTE = "CR（C491）沒上件 → 沒有外加 reset delay"
# 12-11 使用者：「PJ2 reset 輸出不確定有無 release/reset delay」→ PJ2 也量兩段時間，只記錄、不比
PJ2_RST_DET_NOTE = "PJ2 不確定有沒有 reset delay，只記錄"
PJ2_RST_REL_NOTE = "PJ2 不確定有沒有 release delay，只記錄；RT5147 POR 預設 nRESET 在 CORE POK 後 8 ms"
PLP_SPEC_SRC_EQ1 = {
    "det": SGM_DS + " p.5–6 V_FBD falling 0.590–0.619 V × FBD 39k/3k（±1 % R）",
    "reg": SGM_DS + " V_FBR × FBR 43k/3k（±1 % R）",
    "rel": SGM_DS + " p.5 V_FBR rising（BUSPG release）0.611–0.655 V × FBR 43k/3k",
    "tpor": SGM_DS + " p.6／p.25：VIN > VPORR（OVP floating typ 8.4 V）起算 t_DLY = C_DLY ／ 4 µA（100 nF → 25 ms），"
                     "BLKFET 才開始 soft-start；VBUS 到 10 % 再加 t_SS 的 10 %",
    "dvdt": SGM_DS + " p.6／p.19：t_SS = C_SS × 1.4 V ／ 8.5 µA（100 nF → 16.5 ms，VBUS 0→100 %）；10→90 % = × 0.8",
    "pmic": "R3150N018A −VDET（看 VBUS ↓；DesignSpec_MD/ResetIC_Spec.md）",
    "rst_rise": "R3150N018A +VDET（看 VBUS ↑；Autotest_tool resetprofile U2 Reset L→H）＋ release delay C_D 2.2 nF × 10⁷",
    "rst_det": "R3150N018A treset = CR × 10⁷（p.14）；EQ1 線路圖 C491（CR）NC/100p → 沒上件、沒有外加 reset delay",
    "rst_rel": "R3150N018A tdelay = CD × 10⁷（p.17，−35 %／+40 %）；EQ1 C492（CD）2.2 nF → 22 ms（14.3–30.8 ms）",
    "rst_fall": "R3150N018A −VDET（看 VBUS ↓；Autotest_tool resetprofile U2 Reset H→L）",
    "hold": "Autotest_tool plpparams（SGM41664 設計組合，FBS 680k／27k）：t = ½·C_STR·(VSTR² − VBUS_REG²)·η ／ P；"
            "C_STR 1800 µF、VSTR 31.55 V、η 88 %；worst = 80 % C、VSTR min、VBUS_REG max（3 A 約 18–26 ms）",
    "vstr": SGM_DS + " VSTR = V_FBS × (1 ＋ 680k／27k)（CV 1.205 V；EQ1 線路圖 R246 680K／R247 27K）；Autotest_tool plpparams ±1 % R 最差組合；C_STR 1800 µF／35 V",
    "strpg": "Autotest_tool plpparams：SGM41664 STRPG（V_FBS 1.05／1.0 × FBS 分壓）↑ 充飽、↓ 放電",
    "t_chg": "Autotest_tool plpparams t_chg = t_DLY ＋ t_SS ＋ Boost 充到 STRPG（I_chg 0.5 A 估算）",
    "qpor": SGM_DS + " REG0x10 SYS[5] 預設 0：VIN 回來繼續 Buck 到 VSTR < VBUCK_OFF 才 POR；1 = 離開 Buck、由 VIN 充 CBUS",
}
# 表格／log 用的名稱（PJ2 照 0.116 的字，不改）。0.119：rst_ic／rst_fall_s／rst_rise_s = Reset 觸發表「看 VBUS」的說明用字
SPEC_NAMES = {
    "PJ2": {"ic": "MP5519", "dut": "PJ2 M.2", "tpor": "e-fuse 開啟延遲 t_TPOR", "tpor_sym": "t_TPOR",
            "dvdt": "VBUS soft-start t_DVDT", "dvdt_sym": "t_DVDT", "uvlo_r": "MP5519 UVLO ↑",
            "floor": "RT5147 UVLO ↓", "floor_long": "RT5147 AVIN UVLO", "det": "MP5519 VBUS_DET", "rel": "MP5519 BUSPG release",
            "rst_fall": "RT5147 AVIN UVLO ↓", "rst_rise": "RT5147 SYSMON（Reset L→H）",
            "rst_title": "MP5519 BUSPG、RT5147 nRESET", "pg": "MP5519 PG",
            "rst_ic": "RT5147（AVIN 接 VBUS）", "rst_fall_s": "AVIN UVLO", "rst_rise_s": "SYSMON"},
    "EQ1": {"ic": "SGM41664", "dut": "EQ1 U.2", "tpor": "BLKFET 開啟延遲 t_DLY", "tpor_sym": "t_DLY",
            "dvdt": "VBUS soft-start t_SS（10→90 %）", "dvdt_sym": "t_SS 10→90 %", "uvlo_r": "SGM41664 VPORR ↑",
            "floor": "R3150 −VDET", "floor_long": "R3150 Reset IC −VDET", "det": "SGM41664 VBUS_DET",
            "rel": "SGM41664 BUSPG release", "rst_fall": "R3150 −VDET（VBUS ↓）", "rst_rise": "R3150 +VDET（VBUS ↑）",
            "rst_title": "SGM41664 BUSPG、R3150 Reset IC", "pg": "SGM41664 PG",
            "rst_ic": "R3150", "rst_fall_s": "−VDET", "rst_rise_s": "+VDET"},
}
# VIN 在撐住時間內回來時 PLP IC 怎麼接回（PJ2：MP5519 QPOR；EQ1：SGM41664 SYS[5]）
RECOVER = {
    "PJ2": {"key": "QPOR", "default": "01", "both": "QPOR 00／01",
            "c_reset": "QPOR 01（rebuck 沒開）", "c_noreset": "QPOR 00（rebuck 有開）",
            "q_reset": "QPOR 01（rebuck 沒開，出廠預設）", "q_noreset": "QPOR 00（rebuck 有開）",
            "exp": "QPOR 00 直接接回不 reset、01（出廠預設）等 PLP 放完才接回 → reset",
            "noload": "QPOR 00 不 reset、01（出廠預設）reset", "title": "QPOR 00 = rebuck、01 = 出廠預設",
            "kp": "Brownout QPOR 判讀", "mixed": "QPOR 行為不一致"},
    "EQ1": {"key": "SYS[5]", "default": "0", "both": "SYS[5] 0／1",
            "c_reset": "SYS[5]=0（續 Buck 到放完）", "c_noreset": "SYS[5]=1（VIN 回來就接回）",
            "q_reset": "SYS[5]=0（續 Buck 到 VSTR 放完才 POR，預設）", "q_noreset": "SYS[5]=1（VIN 回來就離開 Buck、由 VIN 充 CBUS）",
            "exp": "SYS[5]=1 直接接回不 reset、0（預設）繼續 Buck 到 VSTR 放完才 POR → reset",
            "noload": "SYS[5]=1 不 reset、0（預設）reset", "title": "SYS[5]=0 = 預設續 Buck、1 = VIN 回來接回",
            "kp": "Brownout SYS[5] 判讀", "mixed": "SYS[5] 行為不一致"},
}


def _tri(x):
    return tuple(None if v is None else round(float(v), 6) for v in x)


def _eq1_design(P):
    """Autotest_tool plpparams.Design()（EQ1 SGM41664）；FBS 下電阻 = EQ1_FBS_B_K（0.173 起 27k，同 Autotest_tool 預設）"""
    d = P.Design()
    d.fbs_b = EQ1_FBS_B_K
    return d


VSTR_SRC = {"PJ2": "MP5519 FBS 300k／12k（Autotest_tool plpparams，±1 % R 最差組合）",
            "EQ1": "SGM41664 FBS 680k／27k（Autotest_tool plpparams，±1 % R 最差組合）"}


def _vstr_items(P, o, d):
    """Autotest_tool plpparams.calc 的結果 → VSTR 相關設計值（plp_spec 用；鍵同 PLP_SPEC_FALLBACK）"""
    return {"vstr": _tri(o["str_w"]), "vstr_vref": _tri(o["str"]),
            "strpg": (round(float(o["strpg_f"]), 6), round(float(o["strpg_r"]), 6)),
            "c_uf": float(d.cap_uf), "eff": float(d.eff), "kc": round(float(o["kc"]), 4), "i_chg": float(d.i_chg),
            "t_chg_ms": round(float(o["t_chg"]), 2), "str_ovp": float(d.str_ovp), "cap_v": float(d.cap_v)}


def vstr_design(dut):
    """0.171 VSTR（PLP 儲能電壓）設計值 (min, typ, max) V（±1 % R 最差組合）：PJ2 M.2 MP5519 31.2 V、EQ1 U.2 SGM41664 31.55 V
    （FBS 680k／27k，0.173）；Autotest_tool plpparams 讀不到 → 備用值。dut 不是 PJ2／EQ1 → (None, None, None)"""
    fb = {"PJ2": PLP_SPEC_FALLBACK, "EQ1": PLP_SPEC_FALLBACK_EQ1}.get(dut)
    if fb is None:
        return (None, None, None)
    try:
        from . import tooldir
        tooldir.setup()
        from u2core import plpparams as P
        return _tri(P.calc(P.m2_mp_design() if dut == "PJ2" else _eq1_design(P))["str_w"])
    except Exception:  # noqa: BLE001
        return tuple(fb["vstr"])


def c_est_uf(p_w, t_ms, v1, v2, eff=88.0):
    """0.171：VSTR 從 v1 放到 v2 花 t_ms、負載 p_w（N6705 讀回）→ 儲能電容估算 µF：C = 2·P·t ／ (η·(v1² − v2²))
    （同 Autotest_tool plpflows c_est_uf 的算法，這裡直接用 VSTR 實測頭尾）；資料不夠或沒放電 → None"""
    try:
        p, t, a, b, e = float(p_w), float(t_ms) * 1e-3, float(v1), float(v2), float(eff) / 100.0
    except (TypeError, ValueError):
        return None
    d2 = a * a - b * b
    if p < PLP_MIN_LOAD_W or t <= 0 or d2 <= 0.5 or e <= 0:
        return None
    return 2.0 * p * t / (e * d2) * 1e6


def vstr_after(v_pre, p_w, t_ms, c_uf, eff=88.0):
    """0.171：設計預期——VSTR 從 v_pre 供負載 p_w 共 t_ms 之後剩多少 V（½·C·(V1² − V2²)·η = P·t）；能量不夠 → 0.0；資料不夠 → None"""
    try:
        v, p, t, c, e = float(v_pre), float(p_w), float(t_ms) * 1e-3, float(c_uf) * 1e-6, float(eff) / 100.0
    except (TypeError, ValueError):
        return None
    if p < PLP_MIN_LOAD_W or t < 0 or c <= 0 or e <= 0:
        return None
    x = v * v - 2.0 * p * t / (e * c)
    return x ** 0.5 if x > 0 else 0.0


def recharge_ms(c_uf, v_from, v_to, i_a=0.5):
    """0.171：設計估算——Boost 用 i_a（Autotest_tool plpparams I_chg 0.5 A 估算）把 C_STR 從 v_from 充回 v_to 要多久 ms；不用充 → 0"""
    try:
        c, a, b, i = float(c_uf) * 1e-6, float(v_from), float(v_to), float(i_a)
    except (TypeError, ValueError):
        return None
    if c <= 0 or i <= 0:
        return None
    return max(0.0, c * (b - a) / i * 1e3)


def _hold_fn(calc, ref):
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
        p0, ty, wo = ref
        return round(ty * p0 / p, 1), round(wo * p0 / p, 1)
    return hold


def _finish(sp, key):
    """PJ2／EQ1 共同：遲滯、名稱、接回方式、相容鍵（0.116 的 mp_uvlo_r／pmic_uvlo_f／qpor）"""
    d_, r_ = sp["det"], sp["rel"]
    sp["hyst"] = (round(r_[0] - d_[2], 4), round(r_[1] - d_[1], 4), round(r_[2] - d_[0], 4))
    sp["dut"], sp["ff"] = key, ("M.2" if key == "PJ2" else "U.2")
    sp["names"] = dict(SPEC_NAMES[key])
    sp["recover"] = dict(RECOVER[key])
    sp["qpor"] = RECOVER[key]["default"]
    sp.setdefault("mp_uvlo_r", sp.get("uvlo_r"))
    sp.setdefault("mp_uvlo_f", sp.get("uvlo_f"))
    sp.setdefault("uvlo_r", sp.get("mp_uvlo_r"))
    sp.setdefault("uvlo_f", sp.get("mp_uvlo_f"))
    sp.setdefault("floor", sp.get("pmic_uvlo_f"))
    sp.setdefault("pmic_uvlo_f", sp.get("floor"))
    return sp


def uvlo_span(sp):
    """開啟延遲起點門檻的範圍 (下限, 上限)：DS 沒給 min（SGM41664 VPORR）→ 從 typ 算"""
    lo, ty, hi = sp["uvlo_r"]
    return (lo if lo is not None else ty), (hi if hi is not None else ty)


# 0.173（12-18 使用者上傳 PJ2-GW3T84P_V4A_0605_Final.pdf）：p.1 HV_STORAGE 儲能電容 EC1–EC10 共 10 顆，
#   容量表「56uF：4TB、960GB」「47uF：2TB、480GB、240GB」→ C_STR 依 DUT 容量：560 µF 或 470 µF。
#   Autotest_tool m2_mp_design() 固定 560 µF（Autotest_tool 不動）→ 本工具算 PJ2 時依容量蓋掉
PJ2_CSTR_UF = {"56": 560.0, "47": 470.0}
PJ2_CSTR_SRC = ("PJ2-GW3T84P_V4A_0605_Final p.1：HV_STORAGE EC1–EC10 ×10 顆，56 µF／35 V（4TB、960GB）、"
                "47 µF／35 V（2TB、480GB、240GB）")


def cap_gb(x):
    """DUT 容量 → GB（十進位）：bytes 數字（NVMe 讀回 capacity_b）或文字「960GB」「0.96 TB」「3.84 TB」；讀不出來 → None"""
    if x is None or x == "":
        return None
    if isinstance(x, (int, float)):
        v = float(x)
        return v / 1e9 if v > 1e6 else (v if v > 0 else None)
    import re
    m = re.search(r"([\d.]+)\s*(TB|T|GB|G)\b", str(x).replace(",", ""), re.I)
    if not m:
        m2 = re.fullmatch(r"\s*(\d{7,})\s*(bytes?)?\s*", str(x).replace(",", ""))
        return float(m2.group(1)) / 1e9 if m2 else None
    v = float(m.group(1))
    return v * 1000.0 if m.group(2).upper().startswith("T") else v


def pj2_cstr(cap=None):
    """PJ2 C_STR（µF）依 DUT 容量 → (µF, 說明)：240GB／480GB／2TB = 10 × 47 µF；960GB／4TB = 10 × 56 µF；
    容量不明 → 560 µF（960GB／4TB 那組，同 Autotest_tool m2_mp_design），說明寫「容量不明」"""
    g = cap_gb(cap)
    if g is None:
        return PJ2_CSTR_UF["56"], "容量不明，用 960GB／4TB 的 10 × 56 µF"
    if g < 700 or 1500 <= g < 3000:             # 240GB、480GB、2TB（含 1.92 TB）
        return PJ2_CSTR_UF["47"], f"{_cap_txt(g)} → 10 × 47 µF"
    return PJ2_CSTR_UF["56"], f"{_cap_txt(g)} → 10 × 56 µF"


def _cap_txt(g):
    return f"{g / 1000:.3g} TB" if g >= 1000 else f"{g:.0f} GB"


def plp_spec(vin=None, dut=None, cap=None):
    """PLP／Reset spec → dict（det／reg／rel／hyst：(min, typ, max) V；tpor_ms、dvdt_ms：typ；uvlo_r／uvlo_f、floor、
    rst_rise、rst_fall：(min, typ, max) V（DS 沒給的是 None）；rst_node：RSTn 門檻看哪個點（0.119 起 PJ2、EQ1 都是 VBUS：
    RT5147 AVIN 接 VBUS、R3150 看 VBUS）；rst_delay_ms：VBUS 過拉 high 門檻 typ → RSTn ↑ 的設計延遲（只有 EQ1 R3150 有）；
    hold(p_w) → (typ, worst) ms；names（表格名稱）；recover（VIN 回來怎麼接回）；src；fallback）。
    PJ2 = M.2 3.3 V（MP5519＋RT5147 nRESET）；EQ1 = U.2 12 V（SGM41664＋R3150N018A，0.117）；其他 → None。
    0.173：cap = DUT 容量（手動欄位文字或 NVMe 讀回 bytes）→ PJ2 C_STR 560／470 µF（pj2_cstr），hold-up、C_est 都跟著"""
    key = dut or dc_dut(vin)
    if key == "EQ1":
        return _plp_spec_eq1()
    if key != "PJ2":
        return None
    sp = {k: v for k, v in PLP_SPEC_FALLBACK.items()}
    sp["fallback"] = True
    c_uf, c_note = pj2_cstr(cap)                # 0.173：C_STR 依容量（線路圖 EC1–EC10）
    k_c = c_uf / PLP_SPEC_FALLBACK["c_uf"]
    sp["c_uf"], sp["c_note"] = c_uf, c_note
    sp["hold_ref"] = (PLP_SPEC_FALLBACK["hold_ref"][0], round(PLP_SPEC_FALLBACK["hold_ref"][1] * k_c, 1),
                      round(PLP_SPEC_FALLBACK["hold_ref"][2] * k_c, 1))
    t0 = PLP_SPEC_FALLBACK["tpor_ms"] + PLP_SPEC_FALLBACK["dvdt_ms"]         # 備用值：t_chg 只有 Boost 充電那段跟 C 成正比
    sp["t_chg_ms"] = round(t0 + (PLP_SPEC_FALLBACK["t_chg_ms"] - t0) * k_c, 2)
    calc = []                                  # Autotest_tool plpparams 可用 → [fn(p_w) → (typ, worst)]

    def _pj2(P):
        d = P.m2_mp_design()
        d.cap_uf = c_uf
        return d
    try:
        from u2core import plpparams as P
        o = P.calc(_pj2(P))
        sp.update(det=_tri(o["det_w"]), reg=_tri(o["reg_w"]), rel=_tri(o["rel_w"]),
                  tpor_ms=round(float(o["tdly"]), 3), dvdt_ms=round(float(o["tss"]), 3), fallback=False)
        sp.update(_vstr_items(P, o, _pj2(P)))
        for r in P.MP_DS_ROWS:
            if "VIN UVLO" in r[0] and "/" in r[1]:
                lo, ty, hi = ([float(x) for x in str(c).split("/")] for c in r[1:4])
                sp["mp_uvlo_r"], sp["mp_uvlo_f"] = (lo[0], ty[0], hi[0]), (lo[1], ty[1], hi[1])

        def _hold_at(p_w):
            d = _pj2(P)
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
    sp["uvlo_r"], sp["uvlo_f"], sp["floor"] = sp["mp_uvlo_r"], sp["mp_uvlo_f"], sp["pmic_uvlo_f"]
    # 0.119（12-11 使用者：「Reset 量測 eq1 是跟著 vbus」）：PJ2 的 nRESET 也一樣 —— RT5147 AVIN 接 VBUS（P_VIN_3V3 = MP5519 BUS）。
    #   VIN 往下會先過 MP5519 VBUS_DET（2.74–2.91 V）→ PLP 接手撐住 VBUS，RSTn 要等 VBUS 掉到 AVIN UVLO 才拉 low，
    #   那一刻的 VIN 不是門檻（0.116 用 VIN 比，PLP 先接手時只能看 ≤ UVLO max，常常誤標 ⚠）→ 改用那一刻的 VBUS 比。
    #   拉 high 不比延遲：SYSMON 範圍寬（2.725–3.1 V），nRESET 是上電完（CORE POK）後再等 8 ms，不是固定從某個電壓算起。
    #   12-11「PJ2 reset 輸出不確定有無 release/reset delay」→ 兩段時間照量（VBUS 過門檻 typ → RSTn），只記錄、不判。
    sp["rst_node"], sp["rst_delay_ms"] = "VBUS", None
    sp["rst_det_note"], sp["rst_rel_note"] = PJ2_RST_DET_NOTE, PJ2_RST_REL_NOTE     # delay 照量、只記錄
    sp["hold"] = _hold_fn(calc, sp["hold_ref"])
    sp["src"] = dict(PLP_SPEC_SRC)
    sp["src"]["hold"] = sp["src"]["hold"].replace("C_STR 560 µF", f"C_STR {c_uf:g} µF（{c_note}）")
    sp["src"]["vstr"] = sp["src"]["vstr"].replace("C_STR 560 µF／35 V", f"C_STR {c_uf:g} µF／35 V（{c_note}）")
    sp["src"]["cstr"] = PJ2_CSTR_SRC
    return _finish(sp, "PJ2")


def _plp_spec_eq1():
    """EQ1（U.2 12 V）：SGM41664＋R3150N018A（0.117）。開啟延遲 = t_DLY＋t_SS 的 0→10 %（VBUS 量到 10 % 才算開始）、
    soft-start 10→90 % = t_SS × 0.8；PLP 接手時 VBUS 不能掉到 R3150 −VDET（會 reset）"""
    sp = {k: v for k, v in PLP_SPEC_FALLBACK_EQ1.items()}
    sp["fallback"] = True
    calc = []
    try:
        from u2core import plpparams as P
        o = P.calc(_eq1_design(P))
        sp.update(det=_tri(o["det_w"]), reg=_tri(o["reg_w"]), rel=_tri(o["rel_w"]), tdly_ms=round(float(o["tdly"]), 3),
                  tss_ms=round(float(o["tss"]), 3), fallback=False)
        sp.update(_vstr_items(P, o, _eq1_design(P)))
        rr = o.get("rst") or {}
        if rr.get("det"):
            sp["floor"] = _tri(rr["det"])
        if o.get("rst_delay"):
            sp["rst_delay_ms"] = round(float(o["rst_delay"]), 3)
        try:                                       # release delay 範圍（Autotest_tool plpparams.delay_lim，同一條公式）
            d0 = P.Design()
            sp["rst_delay_lim"] = tuple(round(float(x), 3) for x in P.delay_lim(d0.reset_ic, d0.reset_c_nf))
        except Exception:  # noqa: BLE001
            pass

        def _hold_at(p_w):
            d = _eq1_design(P)
            d.ibus_src, d.ibus = "手動", float(p_w) / P.calc_reg_typ(d)
            oo = P.calc(d)
            return round(float(oo["hold"]), 1), round(float(oo["hold_w"]), 1)
        calc.append(_hold_at)
    except Exception:  # noqa: BLE001
        pass
    try:
        from u2core import resetprofile as R
        m = R.PARAMS["U2"]
        sp["rst_rise"] = tuple(float(m[f"Reset L→H {k} (V)"]) for k in ("min", "typ", "max"))
        sp["rst_fall"] = tuple(float(m[f"Reset H→L {k} (V)"]) for k in ("min", "typ", "max"))
    except Exception:  # noqa: BLE001
        pass
    sp["tpor_ms"] = round(sp["tdly_ms"] + 0.1 * sp["tss_ms"], 2)
    sp["dvdt_ms"] = round(0.8 * sp["tss_ms"], 2)
    sp["rst_node"] = "VBUS"
    sp["rst_det_note"], sp["rst_rel_note"] = EQ1_RST_DET_NOTE, None      # release delay 有設計值（rst_delay_ms／lim）
    sp["hold"] = _hold_fn(calc, PLP_SPEC_FALLBACK_EQ1["hold_ref"])
    sp["src"] = dict(PLP_SPEC_SRC_EQ1)
    return _finish(sp, "EQ1")


def tpor_ok(on, sp):
    """冷開機實測點能不能拿來比開啟延遲：VIN 爬過開啟門檻範圍（MP5519 UVLO ↑／SGM41664 VPORR）要夠快（≤ 延遲的 10 %）；
    階梯、慢斜坡 → False"""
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


RT5147_SEQ = ("CORE", "PHYIO", "DDRVPP", "DDRIO", "NFCORE")   # RT5147 POR time slot 排的 rail
RAIL_SLOT_MS = 0.25        # RT5147 time slot 解析度（0.25 ms／格）：開始時間跟設計差 ≤ 1 格算對得上


def rail_points(rows):
    """0.117（12-10 使用者：PJ2 rail 設計對照「要」做成實測／spec 表格）sequencing.analyze 的列 → 數值
    {rail: {"v": 穩態 V, "start_ms": 開始（以 CORE 開始為 0，上電才有）, "ss_ms": soft-start 0–100 % 換算}}；
    算法同 compare_rows（實測開始 = 10 % 穿越換回 0 % 起點；RSTn 用邏輯門檻那一刻），存進 info.json 給報告跨次彙整"""
    meas = measured(rows)
    c = meas.get("CORE", {})
    c0 = c["t0"] - 0.1 * (c.get("ss") or 0.0) / 1e3 if c.get("t0") is not None else None
    out = {}
    for n in ORDER:
        m = meas.get(n)
        if not m:
            continue
        d = {}
        if m.get("v") is not None:
            d["v"] = round(float(m["v"]), 5)
        if c0 is not None and m.get("t0") is not None:
            ts = m["t0"] - (0.1 * (m.get("ss") or 0.0) / 1e3 if n != "RSTn" else 0.0)
            d["start_ms"] = round((ts - c0) * 1e3, 4)
        if m.get("ss") is not None:
            d["ss_ms"] = round(float(m["ss"]), 4)
        if d:
            out[n] = d
    return out


# 0.117（12-10 使用者：「spec U2 對比 EQ1」）EQ1（U.2）上電設計：PG 串接（沒有絕對時間）＋ soft-start 範圍 ＋ 元件。
#   Autotest_tool u2core.designspec 的 SEQ_ORDER_UP／SOFTSTART_RANGE_MS／RIPPLE_DESIGN_V（元件）／RSTN_RELEASE_TXT 為準，
#   讀不到用下面備用值（2026-12-10 抄出）。設計值非正式規格，只當參考。
EQ1_SEQ_FALLBACK = [["CORE"], ["DDRVPP"], ["GPIO"], ["DDRIO", "NFIO", "NFCORE", "PHYIO"]]
EQ1_SS_FALLBACK = {"CORE": (0.86, 1.02), "DDRVPP": (1.10, 1.10), "GPIO": (1.10, 1.10), "DDRIO": (1.5, 1.5),
                   "NFIO": (1.7, 1.7), "NFCORE": (1.7, 1.7), "PHYIO": (2.2, 2.2)}
EQ1_SOURCE_FALLBACK = {"CORE": "U502 P_SOCVDD_0V8", "DDRVPP": "U505 P_DDRVPP_2V5", "GPIO": "U503 P_1V8",
                       "DDRIO": "U504 DDR1V2", "NFIO": "U508 NF1V2", "NFCORE": "U509 NF2V5", "PHYIO": "U504 SOC_AVDD",
                       "RSTn": "R3150N018A Reset IC（看 VBUS）", "VIN": "U.2 12 V"}
EQ1_RST_AFTER_MS = 14.0     # 設計圖：最後一顆 DC/DC 之後 RESET_N release（標示 ~14 ms）
EQ1_SEQ_SRC = "Autotest_tool u2core.designspec（上電時序設計圖 11-09：SEQ_ORDER_UP、SOFTSTART_RANGE_MS）"


def eq1_seq():
    """EQ1 上電設計 → {"groups": [[rail…]…]（CORE 起，同組同時開始）, "ss": {rail: (min, max) ms}, "source": {rail: 元件},
    "rst_after_ms", "src", "fallback"}"""
    import re
    out = {"groups": [list(g) for g in EQ1_SEQ_FALLBACK], "ss": dict(EQ1_SS_FALLBACK), "source": dict(EQ1_SOURCE_FALLBACK),
           "rst_after_ms": EQ1_RST_AFTER_MS, "src": EQ1_SEQ_SRC, "fallback": True}
    try:
        from u2core import designspec as D
        out["groups"] = [list(g) for g in D.SEQ_ORDER_UP if list(g) != ["VIN"]]
        out["ss"] = {k: (float(a), float(b)) for k, (a, b) in D.SOFTSTART_RANGE_MS.items()}
        out["source"].update({k: str(v[2]) for k, v in D.RIPPLE_DESIGN_V.items() if len(v) > 2})
        m = re.search(r"~\s*([\d.]+)\s*ms", str(getattr(D, "RSTN_RELEASE_TXT", "")))
        if m:
            out["rst_after_ms"] = float(m.group(1))
        out["fallback"] = False
    except Exception:  # noqa: BLE001
        out["src"] += "（讀不到 Autotest_tool，用內建備用值）"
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


RISE_FRAC = 0.8            # 設計 soft-start = 0 → 100 %（線性斜坡）；表格量 10 → 90 % → ≈ 0.8 × soft-start
DESIGN_NOTE = "Design spec 範圍 = 設計值（非正式規格），只對照、不判 PASS／FAIL"


def _vr(v):
    """(typ, min, max) → 'min–max V'；沒有範圍 → ''"""
    try:
        return f"{float(v[1]):.4g}–{float(v[2]):.4g} V" if v and v[1] is not None and v[2] is not None else ""
    except (TypeError, ValueError, IndexError):
        return ""


def _rise_txt(ss, note=""):
    """soft-start (typ／min, max) ms（0–100 %）→ 'Rise 10–90 % a–b ms（SS …）'"""
    if not ss:
        return ""
    a, b = float(ss[0]), float(ss[1])
    if b > a:
        return f"Rise 10–90 % {RISE_FRAC * a:.3g}–{RISE_FRAC * b:.3g} ms（SS {a:g}–{b:g} ms{note}）"
    return f"Rise 10–90 % ≈ {RISE_FRAC * a:.3g} ms（SS {a:g} ms{note}）"


def rail_design(dut):
    """0.139（12-16 使用者：「Sequence rail 量測時 要有 each rail：delta time／rise／fall 表格數據，並增加一欄 design spec 範圍」）
    → {rail: {"up": 上電設計範圍文字, "down": 下電設計範圍文字}}；dut 不是 PJ2／EQ1 → {}。設計值非正式規格、只對照。
      PJ2：電壓 = dut_power JSON；開始 = RT5147 POR time slot（以 CORE 開始為 0，±1 slot 0.25 ms）；soft-start = RT5147／TPS62826
           （designref.load，同「PJ2 rail 上電時序 實測／spec」表）；RSTn = CORE POK ＋ 8 ms
      EQ1：電壓 = dut_power JSON；上電 = PG 串接順序（第幾組）＋ soft-start 範圍；RSTn = 最後一顆 DC/DC 後約 14 ms（designref.eq1_seq）
      下電：兩個 DUT 的設計都沒給下電順序／Fall time → 只寫電壓、「設計沒給」
    表格的 Δt 以 VIN 為基準、設計時間以 CORE 開始為基準（設計沒有 VIN → CORE 的時間）→ 文字寫明基準"""
    out = {}
    if dut == "PJ2":
        ref = load()
        volt, start, ss = ref["volt"], ref["start"], ref["ss"]
        for n in ORDER + ("VBUS", "BUSPG"):
            vt = _vr(volt.get(n))
            if n == "VIN":
                up = f"{vt}（M.2 3.3 V ±5 %）" if vt else "M.2 3.3 V ±5 %"
            elif n == "RSTn":
                up = f"release：CORE POK ＋ {ref['rst'] - start.get('CORE', 0.0) - (ss.get('CORE') or (0.25,))[0]:g} ms" \
                     f"（約 CORE 開始後 {ref['rst']:.2f} ms，RT5147 nRESET）"
            elif n in ("VBUS", "BUSPG"):
                up = "VBUS ≈ VIN（MP5519 e-fuse）；門檻見 MP5519 spec 對比表" if n == "VBUS" else "MP5519 PG；門檻見 MP5519 spec 對比表"
            else:
                if n == "CORE":
                    st = "開始 0 ms（基準，RT5147 time slot）"
                elif n == "NFIO":
                    st = f"開始 NFCORE PG 後（約 CORE ＋{start.get('NFIO', 0):.2f} ms，TPS62826 EN）"
                elif n == "GPIO":
                    st = "開始依 P_SB（TPS62826 EN ← 主機 3.3 V aux）"
                elif n in start:
                    st = f"開始 CORE ＋{start[n]:.2f} ms（±{RAIL_SLOT_MS:g} ms，RT5147 time slot）"
                else:
                    st = ""
                note = ("，TPS62826 tSS 1.25 ms 扣 EN 延遲 0.25 ms，估算" if n in ("NFIO", "GPIO")
                        else "，LDO" if n == "DDRVPP" else "")
                up = "｜".join(x for x in (vt, st, _rise_txt(ss.get(n), note)) if x)
            down = "｜".join(x for x in ((vt if n not in ("RSTn", "VBUS", "BUSPG") else ""), "下電順序／Fall time：設計沒給") if x)
            out[n] = {"up": up or "—", "down": down}
        return _rstn_design(out, dut)
    if dut == "EQ1":
        volt = (dc_ref(dut="EQ1") or {}).get("volt") or {}
        seq = eq1_seq()
        grp = {n: i + 1 for i, g in enumerate(seq["groups"]) for n in g}
        for n in ("VIN", "CORE", "DDRVPP", "GPIO", "DDRIO", "NFIO", "NFCORE", "PHYIO", "RSTn", "VBUS", "BUSPG"):
            vt = _vr(volt.get(n))
            if n == "VIN":
                up = vt or "U.2 12 V"
            elif n == "RSTn":
                up = f"release：最後一顆 DC/DC 之後約 {seq['rst_after_ms']:g} ms（R3150 Reset IC 看 VBUS）"
            elif n in ("VBUS", "BUSPG"):
                up = "SGM41664 PLP；門檻見 PLP spec 對比表"
            else:
                g = grp.get(n)
                st = ("上電第 1 組（VIN 後第一個）" if g == 1 else f"上電第 {g} 組（第 {g - 1} 組 PG 後才開始）" if g else "")
                up = "｜".join(x for x in (vt, st, _rise_txt(seq["ss"].get(n))) if x)
            down = "｜".join(x for x in ((vt if n not in ("RSTn", "VBUS", "BUSPG") else ""), "下電順序／Fall time：設計沒給") if x)
            out[n] = {"up": up or "—", "down": down}
        return _rstn_design(out, dut)
    return out


def _rstn_design(out, dut):
    """0.140：Design spec 欄的 RSTn 加上 VIH／VIL（上電 = 過 VIH 算放開、下電 = 低於 VIL 算 reset）"""
    io = rstn_io(dut)
    if "RSTn" in out:
        tag = "JESD8-7 工具預設" if io["vih_src"] == RSTN_STD else io["vih_src"]
        if io.get("rel_from") == "VBUS" and io.get("rel_txt"):
            out["RSTn"]["up"] += f"；{io['rel_txt']}"
        out["RSTn"]["up"] += f"｜過 VIH {io['vih']:.2f} V 算放開（{tag}）"
        out["RSTn"]["down"] = f"低於 VIL {io['vil']:.2f} V 算 reset（{tag}）｜" + out["RSTn"]["down"]
    return out


# ---------------------------------------------------------------- 0.140 RSTn VIH／VIL、VBUS → RSTn delay（PJ2／EQ1 各自對設計）
# 12-16 使用者：「測試RSTn 時,VIH/VIL 也要報告說明」「VBUS-RSTn release/reset delay time 如果有也要量測並記錄」
#   「PJ2/EQ1 各自對比designspec」。
#   RSTn = Reset 來源（open drain）上拉 1.8 V（dut_power JSON RSTn nom）→ SoC reset 輸入。VIH／VIL 是 SoC 輸入腳的規格，
#   兩個 SoC 的 datasheet 都不在 design kit（Autotest_tool DesignSpec_MD：PJ2 只有線路圖、MV-SS1333 那份沒內容）
#   → 用 All in Test u2tools/timing/gpiocheck 的工具預設（1.8 V LVCMOS JESD8-7：VIH 0.65·VDD、VIL 0.35·VDD，非規範值）；
#   拿到 SoC datasheet → 填 RSTN_IO[dut]["vih"／"vil"] 就換掉（報告來源欄跟著改）。
#   Reset 來源那一端（VOL、release／reset delay）照各自 datasheet：
#     PJ2 RT5147 GPIO1 nRESET：open drain，VOL ≤ 0.55 V（DS-P00 Digital I/O）；release = Buck3（CORE）PG 後 Tdelay 8 ms
#       （POR 預設，0.5–64 ms 可設、DS 沒給誤差；不是從 VBUS 算）；AVIN（= VBUS）掉到 UVLO ↓ → 立即關（DS 沒給 delay）。
#     EQ1 R3150N018A：Nch open drain（L 輸出），DS 沒給 VOL；release = VBUS 過 +VDET 後 tdelay = CD × 10⁷（C492 2.2 nF）；
#       reset = VBUS 過 −VDET 後 treset = CR × 10⁷（C491 沒上件 → 沒有外加 delay）；tdelay／treset 量到輸出 50 %（DS：5 V 上拉到 2.5 V）。
RSTN_VIH_K, RSTN_VIL_K = 0.65, 0.35
RSTN_STD = "1.8 V LVCMOS JESD8-7：VIH 0.65·VDD、VIL 0.35·VDD（All in Test gpiocheck 工具預設，非規範值）"
RSTN_IO = {
    "PJ2": {"drv": "RT5147 GPIO1 nRESET（open drain）", "net": "V_RST_N", "rx": "SoC EXRSTN",
            "vol_max": 0.55, "vol_src": "RT5147 DS-P00 Digital I/O：GPIOs Output Low（Open Drain）max 0.55 V",
            "rx_src": "SoC datasheet 不在 design kit（DesignSpec_MD 只有 PJ2 線路圖）",
            "mon": "P_VIN_3V3（MP5519 BUS 輸出＝工具 VBUS，輔 C2）",
            "mon_src": "PJ2 線路圖 p.1：RT5147 AVIN 在 P_VIN_3V3（M.2 輸入 P_M2_3V3 → MP5519 IN／BUS）；All in Test designspec：RT5147 AVIN 接 VBUS",
            "rel_ms": 8.0, "rel_src": "RT5147 nRESET Tdelay：Buck3 PG ↑ → nRESET ↑，POR 預設 8 ms，DS 沒給誤差",
            "pok_frac": 0.9, "pok_src": "CORE 到 90 %（RT5147 Buck3 PG ↑ 門檻 typ 85／93 %，換算差 < 0.05 ms）"},
    "EQ1": {"drv": "R3150N018A DOUT（Nch open drain，L 輸出）", "net": "SOC_RST_N1V8", "rx": "SS1333 SOC_RST_N（D4）",
            "vol_max": None, "vol_src": "R3150N018A datasheet 沒給 VOL（只給 IOUT ≥ 0.5 mA @ VDS 0.05 V）",
            "rx_src": "MV-SS1333 datasheet 不在 design kit（DesignSpec_MD 那份沒內容）",
            # 12-16 使用者：「EQ1 vin-restn 對比，(但) reset ic vcc 是偵測 vin 12V」「你先看 pj2/eq1 線路設計」→ 看線路圖：
            #   U510 R3150 在 p.17，這頁唯一的 12 V 是 P_12V；p.16 SGM41664 IN = P_VIN_12V、BUS = P_12V（全部 DC/DC 吃 P_12V）
            #   → R3150 VDD = P_12V = SGM41664 BUS = 工具的 VBUS（輔 C2）；VIN（輔 C1）= U.2 輸入 P_HOST_12V → F1 → P_VIN_12V。
            #   → 使用者確認「VBus」：EQ1 照線路圖用 VBUS → RSTn 比 R3150 設計
            "mon": "P_12V（SGM41664 BUS 輸出＝工具 VBUS，輔 C2）",
            "mon_src": "EQ1 線路圖 p.16 SGM41664 IN＝P_VIN_12V、BUS＝P_12V；p.17 U510 R3150 這頁只有 P_12V；"
                       "EQ1_PLP+Power_IC_DesignSpec Reset IC 測試：CH2 PLP VBUS < 5.91–6.09 V → Reset H→L"},
}


def rstn_io(dut):
    """0.140 → RSTn 的設計對照 dict：
      vdd（上拉，dut_power JSON RSTn nom）、vih／vil（V）、vih_src（來源）、drv／net／rx（線路）、vol_max／vol_src（Reset 來源 VOL）、
      rel_ms／rel_lim（release delay 設計，ms；PJ2 = CORE POK → RSTn ↑、EQ1 = VBUS 過 +VDET typ → RSTn ↑）、rel_from（"CORE"／"VBUS"）、
      rel_txt、det_txt（reset delay 設計文字）、sp（plp_spec：rst_rise／rst_fall 門檻）；dut 不是 PJ2／EQ1 → 只有 vdd／vih／vil"""
    from .rails import VNOM
    d = dict(RSTN_IO.get(dut) or {})
    vdd = None
    try:
        vdd = float(((dc_ref(dut=dut) or {}).get("volt") or {}).get("RSTn", (None,))[0] or 0) or None
    except (TypeError, ValueError):
        vdd = None
    vdd = vdd or float(VNOM.get("RSTn") or 1.8)
    vih, vil = d.get("vih"), d.get("vil")
    d.update(dut=dut, vdd=vdd, vih=round(float(vih if vih is not None else RSTN_VIH_K * vdd), 3),
             vil=round(float(vil if vil is not None else RSTN_VIL_K * vdd), 3))
    d["vih_src"] = "SoC datasheet" if vih is not None else RSTN_STD
    if dut not in RSTN_IO:
        return d
    sp = plp_spec(dut=dut) or {}
    d["sp"] = sp
    if dut == "PJ2":
        d["rel_from"], d["rel_lim"] = "CORE", None
        d["rel_txt"] = f"CORE POK → RSTn ↑ 設計 {d['rel_ms']:g} ms（{d['rel_src']}）"
        d["vbus_rel_txt"] = PJ2_RST_REL_NOTE
        d["det_txt"] = "RT5147 AVIN（= VBUS）掉到 UVLO ↓ 立即關（DS-P00 15.9，沒給 delay）；" + PJ2_RST_DET_NOTE
    else:
        ms, lim = sp.get("rst_delay_ms"), sp.get("rst_delay_lim")
        d["rel_from"], d["rel_ms"], d["rel_lim"] = "VBUS", ms, (tuple(lim) if lim else None)
        d["rel_txt"] = (f"VBUS 過 +VDET → RSTn ↑ 設計 {float(ms):g} ms" if ms else "VBUS 過 +VDET → RSTn ↑ 設計沒給") \
            + (f"（{lim[0]:g}–{lim[2]:g} ms，" if lim else "（") + "R3150 tdelay = CD × 10⁷，C492 2.2 nF）"
        d["det_txt"] = "R3150 treset = CR × 10⁷：" + EQ1_RST_DET_NOTE
    return d


def rel_judge(io, ms):
    """release delay 實測（ms）對設計 → "in"／"low"／"high"；設計沒有範圍（PJ2：DS 沒給誤差）→ None（只顯示差多少）"""
    lim = io.get("rel_lim")
    if ms is None or not lim or lim[0] is None or lim[2] is None:
        return None
    return "in" if lim[0] <= float(ms) <= lim[2] else ("low" if float(ms) < lim[0] else "high")


def rstn_log_txt(r, io):
    """capture._rstn_check 的結果 → 一行 log：
    「RSTn（PJ2，VIH 1.17／VIL 0.63 V）：H 1.800 V ✓、L 0.020 V ✓（VOL ≤ 0.55 V ✓）｜↑ +5.300 ms：CORE POK → RSTn ↑ 8.05 ms
    （設計 8 ms）、VBUS 過 2.725 V → RSTn ↑ 9.40 ms（只記錄）｜↓ …」"""
    from .wavecheck import delay_txt, edge_txt
    ok = lambda b: "" if b is None else (" ✓" if b else " ⚠")          # noqa: E731
    head = f"RSTn（{r.get('dut') or '—'}，VIH {r['vih']:.2f}／VIL {r['vil']:.2f} V）："
    lv = []
    if r.get("h_v") is not None:
        lv.append(f"H {r['h_v']:.3f} V{ok(r.get('h_ok'))}")
    if r.get("l_v") is not None:
        lv.append(f"L {r['l_v']:.3f} V{ok(r.get('l_ok'))}"
                  + (f"（VOL ≤ {r['vol_max']:g} V{ok(r.get('vol_ok'))}）" if r.get("vol_max") is not None else ""))
    parts = ["、".join(lv) or "沒有 H／L 段"]
    for k, arrow in (("rise", "↑"), ("fall", "↓")):
        if r.get(f"{k}_ms") is None:
            continue
        seg = [f"{arrow} {r[f'{k}_ms']:+.3f} ms" + (f"（{edge_txt(r[f'{k}_edge'], k)}）" if r.get(f"{k}_edge") else "")]
        if k == "rise" and r.get("pok_rst_ms") is not None:
            seg.append(f"CORE POK → RSTn ↑ {r['pok_rst_ms']:.2f} ms（設計 {io.get('rel_ms') or 0:g} ms，"
                       f"差 {r['pok_rst_ms'] - float(io.get('rel_ms') or 0):+.2f} ms）")
        if r.get(f"{k}_delay_ms") is not None:
            lvl = r.get(f"{k}_level")
            t = f"VBUS 過 {lvl:g} V → RSTn {arrow} {delay_txt(r[f'{k}_delay_ms'])}" if lvl is not None else \
                f"VBUS → RSTn {arrow} {delay_txt(r[f'{k}_delay_ms'])}"
            if k == "rise" and io.get("rel_from") == "VBUS":
                j = rel_judge(io, r["rise_delay_ms"])
                lim = io.get("rel_lim")
                t += (f"（設計 {io.get('rel_ms') or 0:g} ms" + (f"，{lim[0]:g}–{lim[2]:g} ms " if lim else "")
                      + ("" if j is None else "內 ✓" if j == "in" else "外 ⚠") + "）")
            else:
                t += "（只記錄）"
            seg.append(t)
        parts.append("：".join((seg[0], "、".join(seg[1:]))) if len(seg) > 1 else seg[0])
    if r.get("sync") is False and (r.get("rise_ms") is not None or r.get("fall_ms") is not None):
        parts.append("主／輔沒同步觸發 → VBUS → RSTn delay 不量")
    return head + "｜".join(parts)


def rstn_io_txt(io):
    """rstn_io → 一行說明（報告註解／log）：「RSTn（PJ2：RT5147 GPIO1 nRESET（open drain）→ SoC EXRSTN，上拉 1.8 V）：
    VIH ≥ 1.17 V、VIL ≤ 0.63 V（…）；Reset 來源 VOL ≤ 0.55 V（…）」"""
    if not io:
        return ""
    who = (f"{io['dut']}：{io['drv']} → {io['rx']}，" if io.get("drv") else f"{io['dut']}，" if io.get("dut") else "")
    line = f"RSTn（{who}上拉 {io['vdd']:g} V）：VIH ≥ {io['vih']:.2f} V、VIL ≤ {io['vil']:.2f} V（{io['vih_src']}"
    if io.get("rx_src"):
        line += f"；{io['rx_src']}"
    line += "）"
    if io.get("mon"):
        line += f"；Reset IC 看 {io['mon']}"
    if io.get("vol_max") is not None:
        line += f"；Reset 來源 VOL ≤ {io['vol_max']:g} V（{io['vol_src']}）"
    elif io.get("vol_src"):
        line += f"；{io['vol_src']}"
    return line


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


# ---------------------------------------------------------------- 0.177 測試條件從 designspec 算（PJ2）
# 12-13 使用者：「實際量測需與 designspec 對齊」→ 選「修正不一致」「超出 spec 判 WARN」「測試條件從 designspec 算」。
#   PJ2（M.2）跟 PLP／Reset 門檻有關的 ARB 條件改由 plp_spec（Autotest_tool plpparams／designspec／resetprofile，單一來源）算，
#   不再寫死；規則照 0.116／0.117 選值的原意，今天的設計值算出來跟原本的值一樣（3.0／2.8／2.5 V、100／300 ms、2.6 V）：
#     Test ID 12 case 5  Shallow dip  = VBUS_DET max 往上取 0.1 V（高過 VBUS_DET，PLP 不該接手）
#                case 6  Critical dip = VBUS_DET typ 取 0.05 V（落在 VBUS_DET 範圍內，臨界）
#                case 7–9 Dip         = VBUS_DET min − 0.2 V 往下取 0.1 V（一定低過 VBUS_DET，PLP 一定接手）
#                case 8  停留         = 設計 hold-up worst × 0.9 往下取 10 ms（短於撐住時間）
#                case 9  停留         = 設計 hold-up typ × 1.5 往上取 100 ms（長於撐住時間，一定 reset）
#                （hold-up 用 hold_ref 的負載 1.5 W 算；case 7 的 3 ms、case 10 的 0.5 V 不是門檻，照舊）
#     Test ID 5  半掉電底部     = RT5147 nRESET 拉 low 門檻（resetprofile M2 Reset H→L）max
#   EQ1（U.2）照舊（使用者這次問的是 PJ2）。讀不到 Autotest_tool → plp_spec 用備用值，算出來一樣。
ID12_HOLD_REF_W = 1.5      # case 8／9 停留時間用的設計負載（W；同 PLP_SPEC_FALLBACK hold_ref）


def _q(x, step, how):
    import math
    k = x / step
    k = math.ceil(k - 1e-9) if how == "up" else math.floor(k + 1e-9) if how == "down" else round(k)
    return round(k * step, 4)


def pj2_conditions():
    """→ {"id12": {case: (dip V, 停留 s 或 None（照舊）, 說明)}, "half_lo": V, "half_note": 說明, "fallback": bool}"""
    try:
        from . import tooldir
        tooldir.setup()
    except Exception:  # noqa: BLE001
        pass
    sp = plp_spec(dut="PJ2")
    det = sp["det"]
    hold = sp["hold"](ID12_HOLD_REF_W) or (PLP_SPEC_FALLBACK["hold_ref"][1], PLP_SPEC_FALLBACK["hold_ref"][2])
    h_typ, h_wo = float(hold[0]), float(hold[1])
    shallow = _q(det[2], 0.1, "up")
    if shallow - det[2] < 0.05:
        shallow = round(shallow + 0.1, 4)
    crit = _q(det[1], 0.05, "near")
    dip = _q(det[0] - 0.2, 0.1, "down")
    short_s = max(0.01, _q(h_wo * 0.9, 10.0, "down") / 1e3)
    long_s = _q(h_typ * 1.5, 100.0, "up") / 1e3
    dt = f"VBUS_DET {det[0]:.2f}–{det[2]:.2f} V"
    hl = f"設計 hold-up typ {h_typ:.0f}／worst {h_wo:.0f} ms @ {ID12_HOLD_REF_W:g} W"
    rf = sp["rst_fall"]
    return {"id12": {5: (shallow, None, f"dip = {dt} 的 max 往上取 0.1 V"),
                     6: (crit, None, f"dip = VBUS_DET typ {det[1]:.3f} V 取 0.05 V"),
                     7: (dip, None, f"dip = VBUS_DET min {det[0]:.2f} V − 0.2 V 往下取 0.1 V"),
                     8: (dip, short_s, f"停留 = {hl} 的 worst × 0.9"),
                     9: (dip, long_s, f"停留 = {hl} 的 typ × 1.5")},
            "half_lo": round(float(rf[2]), 4),
            "half_note": f"半掉電底部 = RT5147 nRESET 拉 low 門檻 max（{rf[0]:g}–{rf[2]:g} V）",
            "fallback": bool(sp.get("fallback")), "src": "Autotest_tool designspec／plpparams／resetprofile（designref.plp_spec）"}
