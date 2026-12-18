# -*- coding: utf-8 -*-
"""兩台示波器的通道 / bus name / 標稱值（gui、上電時序、模擬示波器共用）"""
from __future__ import annotations

MASTER_DEF, SLAVE_DEF = "8208HD", "6104B"
# 列表／圖例／CSV／計算遍歷：輔機 6104B 訊號在前，再主機 8208HD（與上下疊圖「輔上主下」一致）
MODELS = (SLAVE_DEF, MASTER_DEF)
ROLE = {MASTER_DEF: "主", SLAVE_DEF: "輔"}
NCH = {"8208HD": 8, "6104B": 4}
# 預設 bus name（示波器實際接線）
# 2026-12-04 上午改過主 C8 = VIN、輔 C1 = RSTn；中午使用者：「主 CH8 改回 RSTN；Slave ch1 改回 VIN」→ 回到原本接線
# 0.171（12-18 使用者：「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」
#   「12根訊號 IBUS 改為VSTR or pwrdis」）：輔 C4 常態 = VSTR（PLP 儲能電壓，電壓探棒、單位 V、通道常開）
NAMES = {"8208HD": ["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"],
         "6104B": ["VIN", "VBUS", "BUSPG", "VSTR"]}
TRIG_NAME = "RSTn"                # 主觸發訊號（預設觸發通道 = 主機上這個名字的通道）
# 列表列序（與示波器 CH 編號分開，只看訊號名）：VIN, VBUS, VSTR, BUSPG，再 CORE … RSTn
# IBUS：0.171 起不量了，留在排序裡只為了 12-18 以前的舊擷取資料（報告照樣打得開、列序不變）
SIGNAL_ORDER = ("VIN", "VBUS", "VSTR", "IBUS", "PWRDIS", "BUSPG",
                "CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn")
LEGACY = {"IBUS"}                 # 舊資料才有的通道名（新擷取不會出現；預設清單不列）
# VSTR 標稱：U.2 EQ1 31.55 V（SGM41664 FBS 680k／27k，0.173）；vnom_for 依 VIN 選 DUT（M.2 PJ2 MP5519 31.2 V），見 designref.vstr_design
VNOM = {"CORE": 0.84, "DDRVPP": 2.5, "GPIO": 1.8, "DDRIO": 1.2, "PHYIO": 1.2, "NFIO": 1.2, "NFCORE": 0.9, "RSTn": 1.8,
        "VIN": 12.0, "VBUS": 12.0, "BUSPG": 3.3, "VSTR": 31.55, "PWRDIS": 3.3}
VSTR_SIG = "VSTR"
# 0.117（12-10 使用者：「PWRDIS 時候 IBUS 改為勾 PWRDIS IO（CH3）」「PWRDIS 頁面說明探棒通道變動」）：
# Test ID 13 跑的時候輔 6104B C4 的探棒改勾 PWRDIS IO（N6705 CH3 輸出，電壓探棒）→ 名稱 PWRDIS、單位 V、邏輯訊號
# 0.171：C4 平常是 VSTR → Test ID 13 換成 PWRDIS，跑完名稱改回 VSTR（探棒夾回 VSTR）
PWRDIS_SIG = "PWRDIS"
PWRDIS_SWAP = {"SV13": {"6104B": {VSTR_SIG: PWRDIS_SIG}}}


def names_for(tpl=None):
    """這個 Test ID 的通道名稱 {model: [C1 名稱, …]}：Test ID 13 → 輔 C4 VSTR 換成 PWRDIS；其他 = NAMES"""
    out = {m: list(v) for m, v in NAMES.items()}
    for m, sw in (PWRDIS_SWAP.get(str(tpl or "").upper()) or {}).items():
        out[m] = [sw.get(n, n) for n in out.get(m, [])]
    return out
def vnom_for(vin=None, top=None):
    """12-08 使用者：「Test ID 10 · 25 °C report 有些不合理」→ VNOM 是 U.2（EQ1：VIN 12 V、DDRVPP 2.5、PHYIO 1.2、BUSPG 3.3）的值，
    PJ2 M.2 拿來算 10–90 % 門檻：VIN／VBUS／BUSPG／DDRVPP／PHYIO 永遠到不了 90 % → Rail 時序整理整列空白、Δt 對 VIN 算不出來。
    → 照 VIN 標稱選 DUT 設計表（designref.dc_ref：< 6 V = PJ2、否則 EQ1）的 typ 蓋過去；VIN／VBUS 用這個 case ARB 的最高電壓
    （top；Test ID 10 = 這個 margin 準位），沒有 top 用 VIN 標稱。vin 沒給 → 原本的 VNOM。
    0.171：VSTR 也從 dc_ref 拿（designref 把 PLP 儲能設計值併進去：U.2 EQ1 31.55 V、M.2 PJ2 31.2 V）"""
    out = dict(VNOM)
    if not vin:
        return out
    try:
        from . import designref as DR
        ref = DR.dc_ref(vin)
    except Exception:  # noqa: BLE001
        ref = None
    for nm, val in ((ref or {}).get("volt") or {}).items():
        typ = val[0] if isinstance(val, (list, tuple)) else val
        if nm in out and typ:
            out[nm] = float(typ)
    try:
        v = float(top) if top else float(str(vin).split("/")[0])
    except (TypeError, ValueError):
        v = 0.0
    if v > 0:
        out["VIN"] = out["VBUS"] = v
    return out


# 電流通道（單位 A；Auto scale 不動；上電時序只報峰值）。0.171 起 C4 = VSTR（電壓），新擷取沒有電流通道；
# 留著只給 12-18 以前的舊資料（輔 C4 IBUS 電流探棒）判單位、類型，報告照樣打得開
UNIT_A = set(LEGACY)
LOGIC = {"RSTn", "BUSPG", "PWRDIS"}   # 邏輯訊號：上電時序用單一「高準位門檻」（預設 0.7 × 標稱 = CMOS V_IH）


def find(name):
    """訊號名 → (model, ch)；找不到 → (None, None)"""
    for m, names in NAMES.items():
        if name in names:
            return m, names.index(name) + 1
    return None, None


def kind(name):
    return "current" if name in UNIT_A else "logic" if name in LOGIC else "rail"


def all_names():
    """列表用通道名：輔機 VIN / VBUS / VSTR / BUSPG，再主機 CORE … RSTn。
    0.119：PWRDIS 只在 Test ID 13 換掉 C4（PWRDIS_SWAP），SIGNAL_ORDER 裡留著給 name_rank 排序用，預設清單不列；
    0.171：IBUS（舊資料）也不列"""
    swap = {v for per in PWRDIS_SWAP.values() for sw in per.values() for v in sw.values()}
    return [n for n in SIGNAL_ORDER if n not in swap and n not in LEGACY]


def name_rank(name):
    """通道名在 SIGNAL_ORDER 的位置（未知名排最後）。"""
    key = str(name or "").strip()
    try:
        return SIGNAL_ORDER.index(key)
    except ValueError:
        up = key.upper()
        for i, nm in enumerate(SIGNAL_ORDER):
            if nm.upper() == up:
                return i
        return len(SIGNAL_ORDER)


def sort_key(row):
    """dict（含 name 或 ch）或通道名 → 依 SIGNAL_ORDER。"""
    if isinstance(row, dict):
        nm = row.get("name") or row.get("ch") or row.get("rail")
        # ch 若是數字，改用 name
        if nm is not None and not isinstance(nm, str):
            nm = row.get("name")
        if not nm and row.get("model") and row.get("ch"):
            m, c = row["model"], int(row["ch"])
            names = NAMES.get(m) or []
            if 1 <= c <= len(names):
                nm = names[c - 1]
        return (name_rank(nm),)
    return (name_rank(row),)


def sort_rails(rows):
    """列表／圖例／時序 CSV：VIN, VBUS, VSTR, BUSPG，再 CORE … RSTn（舊資料的 IBUS 排在 VSTR 後面）。"""
    return sorted(list(rows or []), key=sort_key)

