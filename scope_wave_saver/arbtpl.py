# -*- coding: utf-8 -*-
"""N6705 ARB 範本（參數式，不用手動編點）→ Autotest_tool u2core.arbmodule.ArbConfig

使用者（t35u）：「ARB 設定可以直覺設定 ramp；brownout margin；instance on off on」
  RAMP      Ramp：起始 V → 結束 V，延遲、上升時間、停留、下降時間、結束停留
            → N6705 原生 Trapezoid（ARB:FUNC:SHAP TRAP；同 arbmodule.from_powercut 的 TRAP 參數）
  BROWNOUT  Brownout margin：標稱 V、掉到（V 或 % margin，可掃描 "-5%/-10%/-20%"）、掉落時間、下降 / 回升時間、
            間隔、重複次數 → 單一準位 = TRAP ＋ ARB:COUN；「全部放在同一個 ARB」= 各段 TRAP 轉 UDEF 串接（arbmodule.merge）
  ONOFFON   Instant ON-OFF-ON：ON 準位、先 ON 停留、OFF 時間（可掃描 "1ms/2ms/5ms"）、再 ON 停留、重複
            → User Defined 3 點（同 arbmodule ON-OFF-ON 磚、dutpower.cycle_config：ON → 0 V → ON，結束停在最後值）
掃描：每次擷取用下一個值（預設；一次 ARB = 一次擷取，序號對應掃描值）或全部放在同一個 ARB。
數值可帶單位（2ms、100u、12 V），用 arbmodule.parse_num（與 N6705 前面板一樣）。

Test ID（2026-11-29 使用者：「這個 UI tool 定義給 3/5/10/11/12 用即可」）— 波形用 Autotest_tool u2core.vinsv／resetprofile 產生：
  SV3   Voltage ramp：每個 t1（官方 13 個 1.65 ms–5 s）各一次 Ramp up、Ramp down（vinsv.ramp_config）
  SV4   Power sequence（12-09 使用者：「Power sequence 也加入」；All in Test Test ID 4 · Power sequence with Each rail）：
        正常上電／下電各一次（Power On = 0 → VIN、Power Off = VIN → 0，VIN 用 t1 斜率；預設 1 ms），看各 rail 上／下電順序、
        Rise／Fall、Δt（Rail 時序整理）與設計值；流程、波形、報告同 Test ID 3 的一個 t1（標籤也寫「t1 … ms Ramp up／down」）
  SV5   Reset IC：Falling 階梯（VIN → 結束 V）、Rising 階梯（0 → 結束 V），每階 = 步階 V × 停留（STA；預設 resetprofile.PARAMS）
  SV10  Voltage margin：80–120 % 每個準位一次（vinsv.margin_levels；12 V 用表列電壓），停留後維持該準位
  SV11  Instant ON/OFF：0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t
        → 回 3.3 V」）：VIN（DUT 供電電壓）ON 停留 → 0 V OFF t → 回到 VIN 並保持（ARB 結束停在最後值）；t = OFF 時間。
        舊版（0.127 以前）是 0 V 2 s → VIN 維持 t → 0 V 2 s → VIN（t = ON 時間，vinsv.instant_steps）
  SV12  Brownout：intermediate potential 4 個 pattern（vinsv.id12_pattern_steps，6 V／3.3 V 板 1.65 V，cycle 預設 10）
  SV13  PWRDIS（12-09 使用者：「把 pwrdis 加進來這個 UI 內，會透過 6705 ARB 去控制 pwrdis，M.2 會由主板供電」）：
        N6705 的 PWRDIS 通道只打 PWRDIS（L = 0 V 不 disable、H = 3.3 V disable）。
        0.116（12-10 使用者：「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」）→ PWRDIS 通道（pch，預設 CH3）、
        DUT 供電通道（vch，預設 CH1，DC vin；0 = 主機板 M.2 槽供電）都是參數，不吃上面選的輸出通道（排程跟其他 Test ID 共用接線）。
        case = All in Test Test ID 13 的 PWRDIS-1～8（pwrdis.excel_io.SAMPLE_ROWS，pattern 語法同 pwrdis.pattern）；
        一個 pattern 轉成一個 User Defined ARB（L／H 準位＋停留，> 262 s 拆段）。Start＝主機已開機、DUT 有電之後的停留；
        I/O Run／I/O Verify 本工具不跑主機 I/O → 略過（ARB 裡不佔時間，報告註明）。
"""
from __future__ import annotations

import re

TEMPLATES = [("NONE", "不使用"), ("RAMP", "Ramp（上升 / 下降）"), ("BROWNOUT", "Brownout margin（掉電壓）"),
             ("ONOFFON", "Instant ON-OFF-ON"),
             ("SV3", "Test ID 3 · Voltage ramp"), ("SV4", "Test ID 4 · Power sequence"), ("SV5", "Test ID 5 · Reset IC"),
             ("SV7", "Test ID 7 · Noise on VIN"), ("SV10", "Test ID 10 · Voltage margin"),
             ("SV11", "Test ID 11 · Instant ON/OFF"), ("SV12", "Test ID 12 · Brownout"),
             ("SV13", "Test ID 13 · PWRDIS"),
             ("CUSTOM", "自訂 ARB（N6705 全形狀）")]
TPL_NAME = dict(TEMPLATES)

# (key, 顯示, 預設, 單位, 可掃描)
VIN_DEF = "3.3"      # 12-04 使用者：「VIN 標稱 3.3 用來 default」（PJ2 M.2）；U.2 要自己改 12
FIELDS = {
    "RAMP": [("v0", "起始", "0", "V", False), ("v1", "結束", "12", "V", False), ("t0", "延遲", "2ms", "s", False),
             ("tr", "上升時間", "1ms", "s", False), ("th", "停留", "20ms", "s", False), ("tf", "下降時間", "1ms", "s", False),
             ("te", "結束停留", "2ms", "s", False), ("n", "重複", "1", "n", False)],
    "BROWNOUT": [("vn", "標稱", "12", "V", False), ("dip", "掉到（V 或 %）", "-10%/-20%/-50%", "", True),
                 ("td", "掉落時間", "1ms", "s", False), ("te", "下降 / 回升", "100u", "s", False),
                 ("t0", "前段停留", "2ms", "s", False), ("ti", "間隔（回到標稱）", "10ms", "s", False),
                 ("n", "重複", "1", "n", False)],
    "ONOFFON": [("von", "ON 準位", "12", "V", False), ("t0", "先 ON 停留", "2ms", "s", False),
                ("toff", "OFF 時間", "1ms/2ms/5ms", "s", True), ("t1", "再 ON 停留", "20ms", "s", False),
                ("n", "重複", "1", "n", False)],
    # ---- Test ID（2026-11-29 使用者：「這個 UI tool 定義給 3/5/10/11/12 用即可」）
    # 波形直接用 Autotest_tool u2core.vinsv／resetprofile 的函式產生（與 All in Test tool 同一套定義）；
    # 每個 case 一次 ARB ＝ 一次擷取，「⇄」欄位用 / 分隔、逐 case 跑。
    "SV3": [("vin", "VIN 標稱", VIN_DEF, "V", False),
            ("t1", "t1 Ramp 時間（ms）", "1.65/3.3/7.7/16.5/33/49.5/66/99/165/330/1650/3300/5000", "", True),
            ("dir", "方向", "上+下", "", False)],
    # 12-09：Power sequence = 正常上電／下電（VIN 用 t1 斜率；N6705 OUTP ON 的實際斜率約 1 ms 級）
    "SV4": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("t1", "VIN 上升／下降 t1（ms）", "1", "", False),
            ("dir", "方向", "上+下", "", False),
            # 0.141（12-16 使用者：「第二張圖：另加一次用 RSTn 下降沿觸發、時基 1～2 ms/div 的擷取。這項可以做成選項」）
            # → 有下電時多一個 case「Power Off 第二張」：先上電，主 RSTn ↓ 觸發、這個時基（ms/div，觸發點畫面中間）；空白／0 = 不加
            ("rstn2", "第二張 RSTn ↓ 時基（ms/div，空白＝不加）", "2", "", False)],
    # 12-04 起預設 = u2core.resetprofile.PARAMS["M2"]（Falling 3.3 → 2.3 V、Rising 0 → 3.3 V、粗步階 0.1 V）；U.2 改 12／4／9／0.5
    "SV5": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("v1", "Falling 結束", "2.3", "V", False),
            ("rv1", "Rising 結束", "3.3", "V", False), ("step", "步階", "0.1", "V", False), ("dwell", "每階停留", "20ms", "s", False),
            # 0.116（12-10 使用者：「Reset（來自 MP5519）量測，也用半掉電方式去試 release 和 reset 觸發電壓」）→ Case 3：
            # VIN 標稱往下一階一階降到「半掉電 底部」、停「底部停留」讓 PLP 放完，再一階一階回到標稱；記 BUSPG／RSTn 拉 low／拉 high 的 VIN
            ("hlo", "半掉電 底部", "2.6", "V", False), ("hstep", "半掉電 步階", "0.02", "V", False),
            ("hhold", "半掉電 底部停留", "1s", "s", False)],
    # 12-04 使用者人工報告：90／92.5／95／100／105／107.5／110 %，每個準位都是 0 V → 該電壓「冷開機」（Power On）
    "SV10": [("vin", "VIN 標稱", VIN_DEF, "V", False),
             ("pct", "VIN margin %", "90/92.5/95/100/105/107.5/110", "", True),
             ("dwell", "每個準位停留", "3s", "s", False)],
    "SV11": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("t", "t OFF 時間（ms）", "10/20/30/40/150/250", "", True),
             ("on0", "OFF 前 ON 停留", "2s", "s", False)],
    # 0.116（12-10 使用者：「Brown out 預計 10 個 test case」，選「照建議做」）：1–4 規範＋5–10 看 PLP 門檻／撐住時間（ID12_EXTRA）
    "SV12": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("pat", "Pattern", "1/2/3/4/5/6/7/8/9/10", "", True),
             ("cyc", "Cycle 次數", "10", "n", False)],
    # 12-09：PWRDIS（N6705 只打 PWRDIS）。0.116：DUT VIN 由 vch 通道供 vin（DC；0 = 主機板供電，vin 只當標稱）、PWRDIS 在 pch 通道
    "SV13": [("vin", "DUT VIN", VIN_DEF, "V", False), ("vch", "DUT 供電通道（0 = 主機板）", "1", "", False),
             ("pch", "PWRDIS 通道", "3", "", False), ("hv", "PWRDIS High", "3.3", "V", False),
             ("item", "PWRDIS item", "1/2/3/4/5/6/7/8/9", "", True), ("end", "End 沒寫時間停留", "5s", "s", False),
             ("vih", "IO level VIH min（item 9）", "2.1", "V", False), ("vil", "IO level VIL max（item 9）", "0.3", "V", False)],
}
# 0.144（12-16 使用者：「也把 noise on test id 加入」「功能加入 scope ps UI 內」）：Test ID 7 Noise on VIN（noise7.py；
#   每個頻點一個 case，N6705 供 VIN DC、T3AFG／N6705 注入，同 All in Test Test ID 7）
FIELDS["SV7"] = [("vin", "VIN 標稱", VIN_DEF, "V", False),
                 # 0.153（12-17 使用者：「接下來測ripple out 至vin」）：1 = N6705（② 輸出通道，預設）；2 = AC ripple board 單獨供 VIN（只限 M.2）
                 ("sup", "VIN 供電（1 N6705／2 ripple board）", "1", "", False),
                 ("freq", "注入頻率", "Initial/1K/1.5K/2.2K/3.3K/4.7K/6.8K/10K/15K/22K/33K/47K/50K/55K/58K/62K/65K/68K/100K/150K/220K/330K/470K/680K/"
                                    "1M/1.5M/2.2M/3.3M/4.7M/6.8M/10M/13M/15M/18M/20M", "", True),
                 ("fg_mv", "T3AFG Vpp mV（空白＝預設）", "", "", False),
                 ("n_mv", "N6705 Vpp mV（≤150k）", "", "", False),
                 ("gain", "注入增益", "1", "", False),
                 ("dwell", "每頻點停留", "5s", "s", False),
                 # 0.159（12-17 使用者：「波形要放大」「200mV/1ms?」→「改100mv」）
                 ("vdiv", "VIN／VBUS mV/div（空白＝不動）", "100", "", False),
                 ("tdiv", "時基 ms/div", "1", "", False),
                 ("wl", "Workload（1 跑 fio／0 只 Idle）", "1", "", False),
                 # 0.164（12-17 使用者：「用seq 128K read 極速測noise on 5分鐘」）
                 ("wl_rw", "Workload 種類（R 讀／W 寫）", "R", "", False),
                 ("wl_s", "每頻點 Workload 秒數（noise 全程）", "300", "", False),
                 # 0.150（12-17 使用者：「Scopewave 同步 all in test」）：示波器 F1–F8 開 FFT（預設，同 All in Test）
                 ("fft", "FFT（1 示波器 F1–F8／0 本機）", "1", "", False),
                 ("att", "FFT 衰減下限 dB（空白＝只記錄）", "", "", False),
                 # 0.144（12-16 使用者：「Noise on 要再加入一組 relay 去控制 ripple test board 控制 on off」
                 # 「test board 跟 T3AG 要有 0.5 時間差」）：USB 繼電器板另一路（4 路板 CH1 PS_ON#、CH4 PWR_SW → 預設 CH2）
                 ("brd", "AC ripple board relay CH（0＝不控制）", "2", "", False),
                 ("brd_gap", "ripple board ↔ T3AFG 間隔", "0.5s", "s", False),
                 # 0.155（12-17 使用者：「用補償電壓方式修改」）：只有 VIN 供電 = 2 才用；每個頻點自動調 T3AFG Vpp 把 VIN 補到目標
                 ("comp", "自動補償（1 到目標／2 最大／0 關）", "1", "", False),
                 # 0.154：22 kHz 以上另一種做法（拔 DUT 校正）；0.155 起預設不用
                 ("cal", "空載校正（0 測試／1 拔 DUT 校正）", "0", "", False),
                 ("cal_from", "空載校正起點（空白＝不用）", "", "", False),
                 # 0.182（12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」）：只有 VIN 供電 = 2 ＋ 自動補償 = 1 才做
                 ("lim_mv", "找極限 mVpp（第一級完整測；空白＝不做）", "50/75/100/120/150/200/250/300", "", False),
                 ("lim_s", "找極限每級秒數", "30", "", False)]
TESTIDS = ("SV3", "SV4", "SV5", "SV7", "SV10", "SV11", "SV12", "SV13")
NOISE = "SV7"
RAMP_TIDS = ("SV3", "SV4")     # 上／下電 case 標籤「t1 … ms Ramp up／down」，擷取／報告走 Ramp 那套
PWRDIS = "SV13"
UDEF_DWELL_MAX = 262.0     # N6705 User Defined 每點停留上限 262.144 s → 長的停留拆成幾點
SV10_OFF_S = 0.1     # Test ID 10 每個 case 開頭的 0 V（之後直接上到 margin 電壓）
# 2026-12-02 使用者：「做一個 6705 ARB 設定頁面 不局限 test id」→ CUSTOM：參數 p = {"cfg": ArbConfig.to_dict()}，
#   由 GUI 的 N6705 ARB 設定頁（u2core.arbmodule.ArbPanel：Step／Ramp／Staircase／Pulse／Trapezoid／Sine／Exp／
#   User Defined／Constant Dwell／Sequence，與 N6705 前面板 Arb Selection 相同）編輯；一次 ARB = 一次擷取。
FIELDS["CUSTOM"] = []
# 主觸發斜率（12-04 起主 C8 VIN）：Ramp／Reset 階梯上下都有 → Either；其他 → Falling
# 0.116 Test ID 12 case 5–10（12-10 使用者：「Brown out 預計 10 個 test case」，選「照建議做」）：
# 規範 1–4 都是 50 %（3.3 V 板 1.65 V）；另外 6 個看 PLP IC 門檻（VBUS_DET = PLP 接手、BUSPG ↓；BUSPG release）與 PLP 撐住時間。
# 0.117（12-10 使用者：「Brown out 也要針對 SGM PLP spec 做調整」「記得要調整給 EQ1 U.2 用」）→ dip 電壓、停留依 DUT 規格：
#   M.2（PJ2 MP5519）：VBUS_DET 2.74–2.91 V、release 2.96–3.15 V、撐住約 114–158 ms（1.5 W）
#   U.2（EQ1 SGM41664）：VBUS_DET 8.11–8.83 V、release 9.20–10.23 V、撐住約 18–26 ms（3 A、C_STR 1800 µF、VSTR 31.55 V、FBS 27k；
#     0.171–0.172 曾用 30.1k／VSTR 28.43 V、約 14–20 ms，0.173 照使用者更正改回 27k）→ 「短於撐住」10 ms；
#     dip 要高過 R3150 Reset IC −VDET（VBUS ↓ 5.91–6.09 V），PLP 接手的 case 用 7.5 V（同 Test ID 5 半掉電底部）
#   (case, 種類, {DUT 規格: dip 電壓 V}, {DUT 規格: 停多久 s}, {DUT 規格: 看什麼})
ID12_EXTRA = (
    (5, "Shallow dip", {"M2": 3.0, "U2": 10.8}, {"M2": 0.1, "U2": 0.1},
     {"M2": "高於 VBUS_DET：PLP 不該接手，BUSPG 要一直 H",
      "U2": "高於 SGM41664 VBUS_DET 與 BUSPG release：PLP 不該接手，BUSPG 要一直 H"}),
    (6, "Critical dip", {"M2": 2.8, "U2": 8.5}, {"M2": 0.1, "U2": 0.1},
     {"M2": "VBUS_DET 範圍內：臨界，BUSPG 會不會掉／抖",
      "U2": "SGM41664 VBUS_DET 範圍內：臨界，BUSPG 會不會掉／抖（接手的話 100 ms 長於撐住時間 → 會 reset）"}),
    (7, "Dip", {"M2": 2.5, "U2": 7.5}, {"M2": 0.003, "U2": 0.003},
     {"M2": "PLP 接手後 VIN 馬上回來：rebuck 開 → 直接回復不 reset；沒開 → PLP 放完才重開",
      "U2": "PLP 接手後 VIN 馬上回來：SYS[5]=1 → 直接接回不 reset；SYS[5]=0（預設）→ 繼續 Buck 到 VSTR 放完才 POR"}),
    (8, "Dip", {"M2": 2.5, "U2": 7.5}, {"M2": 0.1, "U2": 0.01},
     {"M2": "短於 PLP 撐住時間：撐住期間 VBUS 最低／反彈",
      "U2": "短於 PLP 撐住時間（EQ1 約 18–26 ms @3 A）：撐住期間 VBUS 最低／反彈"}),
    (9, "Dip", {"M2": 2.5, "U2": 7.5}, {"M2": 0.3, "U2": 0.3},
     {"M2": "長於 PLP 撐住時間：一定 reset，看重開後 VBUS 回升斜率、BUSPG",
      "U2": "長於 PLP 撐住時間：一定 reset（VBUS 掉到 R3150 −VDET），看重開後 VBUS 回升斜率、BUSPG"}),
    (10, "Deep dip", {"M2": 0.5, "U2": 1.8}, {"M2": 0.01, "U2": 0.01},
     {"M2": "幾乎全掉的短 dip：PLP 切換最嚴苛", "U2": "幾乎全掉的短 dip：PLP 切換最嚴苛"}),
)
ID12_EXTRA_VREF = {"M2": 3.3, "U2": 12.0}


def ff_of_vin(vin):
    """VIN 標稱 → DUT 規格 "M2"（< 6 V）／"U2"（同 designref.dc_dut 的分界）"""
    try:
        return "M2" if float(str(vin).split("/")[0]) < M2_MAX_V else "U2"
    except (TypeError, ValueError):
        return "M2"


def id12_extra(vin):
    """VIN 標稱 → [(case, 名稱, dip V, 停多久 s, 看什麼)]；dip 照這個 DUT 規格的表，VIN 不是標稱（例 M.2 板 5 V）→ 照比例"""
    ff = ff_of_vin(vin)
    try:
        v = float(vin)
    except (TypeError, ValueError):
        v = ID12_EXTRA_VREF[ff]
    dyn = m2_conditions()["id12"] if ff == "M2" else {}       # 0.177：PJ2 dip／停留從 designspec 算
    out = []
    for no, kind, lv, hold, why in ID12_EXTRA:
        base, hs, w = lv[ff], hold[ff], why[ff]
        if no in dyn:
            base = dyn[no][0]
            hs = dyn[no][1] if dyn[no][1] is not None else hs
            w = f"{w}（{dyn[no][2]}）"
        lo = base if abs(v - ID12_EXTRA_VREF[ff]) < 1e-6 else round(base * v / ID12_EXTRA_VREF[ff], 4)
        out.append((no, f"{kind} {base:.1f}V {hs * 1e3:g}ms" if abs(base - round(base, 1)) < 1e-9 else f"{kind} {base:.2f}V {hs * 1e3:g}ms", lo, hs, w))
    return out


def m2_conditions():
    """0.177：PJ2（M.2）跟 PLP／Reset 門檻有關的條件（designref.pj2_conditions；讀不到 → 跟原本寫死的值一樣）"""
    try:
        from . import designref as DR
        return DR.pj2_conditions()
    except Exception:  # noqa: BLE001
        return {"id12": {}, "half_lo": float(FF_HALF["M2"][0]), "half_note": "", "fallback": True}


# 0.117（12-10 使用者：「把這個 UI 增加 U2 M2 選單，內容 spec U2 對比 EQ1、M2 對比 PJ2，記得 VIN 電壓要對應不同 form factor 輸入」
#   「可參考 All in Test」「這樣 U2 reset 電壓要改？margin 也是」）：DUT 規格 → 各 Test ID 跟 form factor 有關的欄位一次套用。
#   數值照 All in Test（u2core.dutspec／resetprofile.PARAMS／vinsv.MARGIN_TEXT），讀不到用下面同值的備用。
FF_ORDER = ("M2", "U2")
FF_NAMES = {"M2": "M.2（PJ2，VIN 3.3 V）", "U2": "U.2（EQ1，VIN 12 V）"}
FF_BTN_TEXT = {"M2": "M.2\nPJ2 · VIN 3.3 V", "U2": "U.2\nEQ1 · VIN 12 V"}     # ② DUT 規格按鈕（兩行大字）
FF_DUT = {"M2": "PJ2", "U2": "EQ1"}
FF_VIN = {"M2": "3.3", "U2": "12"}
M2_MAX_V = 6.0              # M.2 安全鎖：N6705 任何設定 > 6 V 一律拒絕（同 u2core.dutspec.M2_MAX_V）
FF_RESET = {"M2": ("2.3", "3.3", "0.1"), "U2": ("4", "9", "0.5")}       # Test ID 5 Falling 結束／Rising 結束／步階（resetprofile 備用）
FF_HALF = {"M2": ("2.6", "0.02"), "U2": ("7.5", "0.1")}                 # Test ID 5 半掉電 底部／步階
FF_MARGIN = {"M2": "90/92.5/95/100/105/107.5/110",                      # 12-04 使用者人工報告（PJ2）
             "U2": "80/85/90/95/100/105/110/115/120"}                   # All in Test vinsv.MARGIN_TEXT（EQ1 Excel 9.6–14.4 V）


def ff_params(ff):
    """DUT 規格 → {Test ID: {欄位: 值}}：只放跟 form factor 有關的欄位（VIN、Test ID 5 門檻／步階、Test ID 10 margin %），其他不動"""
    if ff not in FF_NAMES:
        raise ValueError(f"DUT 規格只能是 {'／'.join(FF_ORDER)}：{ff}")
    vin = FF_VIN[ff]
    v1, rv1, step = FF_RESET[ff]
    margin = FF_MARGIN[ff]
    try:
        from u2core import dutspec as DS, resetprofile as RP, vinsv as VS
        vin = f"{DS.SPECS[ff][0]:g}"
        pr = RP.PARAMS[ff]
        v1, rv1, step = pr["Falling 結束 V"], pr["Rising 結束 V"], pr["粗步階"]
        if ff == "U2":
            margin = "/".join(x.strip() for x in VS.MARGIN_TEXT.split(","))
    except Exception:  # noqa: BLE001
        pass
    out = {t: {"vin": vin} for t in TESTIDS}
    hlo = FF_HALF[ff][0]
    if ff == "M2":                                        # 0.177：半掉電底部 = RT5147 nRESET 拉 low 門檻 max（designspec）
        hlo = f"{m2_conditions()['half_lo']:g}"
    out["SV5"].update(v1=v1, rv1=rv1, step=step, hlo=hlo, hstep=FF_HALF[ff][1])
    out["SV10"]["pct"] = margin
    return out


HALF_PTS_MAX = 511         # N6705 User Defined 點數上限


def id12_extra_steps(no, name, lo, hold_s, vin):
    """case 5–10 的 User Defined 點：同 vinsv.id12_pattern_steps（VIN 停留 → 1 ms 降到 lo → 停 hold → 1 ms 升回 → VIN），
    lo 不是固定 50 %。第一點的註記 id12|case|名稱|1 → 標題／檔名（vinsv.arb_tag）"""
    SV = _SV()
    v, e = float(vin), SV.ID12_EDGE_S
    out = [[v, SV.TOOL_DWELL_S, 0, f"id12|{int(no)}|{name}|1"]]
    out += SV._slices(v, lo, e, note="edge 1 ms") + [[lo, float(hold_s), 0, f"hold {hold_s * 1e3:g} ms {lo:g} V"]]
    out += SV._slices(lo, v, e, note="edge 1 ms")
    out.append([v, SV.TOOL_DWELL_S, 0, f"ON {v:g} V"])
    return out


def half_steps(vin, lo, step, dwell, hold):
    """0.116 Test ID 5 半掉電：VIN → 每階 step 往下到 lo（每階 dwell）→ 停 hold → 每階往上回到 VIN → VIN。
    第一點註記 half|… → capture 認得是半掉電 case（輔時基包住整段）"""
    import math
    v0, v1 = float(vin), float(lo)
    n = max(1, int(math.ceil((v0 - v1) / step - 1e-9)))
    down = [round(max(v1, v0 - step * k), 4) for k in range(1, n + 1)]
    up = [round(min(v0, v1 + step * k), 4) for k in range(1, n + 1)]
    out = [[v0, 0.002, 0, f"half|{v0:g}|{v1:g}|{step:g}"]]
    out += [[x, float(dwell), 0, "down"] for x in down]
    out.append([v1, float(hold), 0, f"hold {v1:g} V"])
    out += [[x, float(dwell), 0, "up"] for x in up]
    out.append([v0, 0.002, 0, f"ON {v0:g} V"])
    return out


TID_SLOPE = {"SV3": "EITHER", "SV4": "EITHER", "SV5": "EITHER", "SV7": "EITHER", "SV10": "POS", "SV11": "NEG", "SV12": "NEG", "SV13": "NEG"}   # 12-04：Test ID 10 改 Power On → RSTn ↑
ID11_NA_NOTE = "N/A：case 7–10（127 s 級）要從 DUT UART 下「CAP test」，本工具沒有 DUT UART → 請用 All in Test tool 跑"


def _AM():
    from u2core import arbmodule as AM
    return AM


def num(text, unit=""):
    return _AM().parse_num(text, unit)


def values(text):
    """'1ms/2ms/5ms' 或 '1ms,2ms' → 字串清單"""
    s = str(text or "").replace("，", "/").replace(",", "/").replace(";", "/")
    return [x.strip() for x in s.split("/") if x.strip()]


def dip_volts(tok, vn):
    """'-10%' / '10%' → 標稱 × (1 − 10 %)；'90%' 以上也當 margin（|%|）；'10.8' → 10.8 V"""
    t = str(tok).strip()
    if t.endswith("%"):
        p = abs(float(t[:-1]))
        return vn * (1 - p / 100.0)
    return num(t, "V")


def rstn2_ms(p):
    """0.141 Test ID 4「第二張 RSTn ↓ 時基」ms/div；空白／0／看不懂 → None（不加第二張）"""
    t = str((p or {}).get("rstn2", "") or "").replace("ms/div", "").replace("ms", "").strip()
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v > 0 else None


def _SV():
    from u2core import vinsv as SV
    return SV


def _ms_list(text):
    return [float(x.replace("ms", "").strip()) / 1000.0 for x in values(text)]


def _keep_last(c):
    """ARB 結束停在最後值（Ramp down 停 0 V、Ramp up 停 VIN）→ 上／下交替跑時下一個 case 從對的電壓開始，
    不會先跳回 DC 準位（N6705 預設 ARB 結束回 DC = 一次多餘的瞬間上電）"""
    c.last_value = True
    return c


def tid_cases(tpl, p):
    """Test ID → [{"case", "label", "point", "make": fn(ch) → ArbConfig}]（每個 case 一次 ARB）"""
    if tpl == NOISE:                                  # 0.144 Test ID 7：頻點、注入來源／振幅在 noise7（同 All in Test vinsv）
        from . import noise7 as NZ
        return NZ.tid_cases(p)
    SV = _SV()
    vin = num(p.get("vin", 12), "V") or 12.0
    out = []
    if tpl == "SV3":
        dirs = {"上": ["up"], "下": ["down"]}.get(str(p.get("dir", "")).strip(), ["up", "down"])
        k = 0
        for t1 in _ms_list(p.get("t1", "")):
            for d in dirs:
                k += 1
                lab = f"t1 {t1 * 1e3:g} ms {'Ramp up' if d == 'up' else 'Ramp down'}"
                out.append({"case": k, "label": lab, "point": f"0 V {'→' if d == 'up' else '←'} {vin:g} V",
                            "make": lambda ch, t1=t1, d=d: _keep_last(SV.ramp_config(d, t1, vin=vin, channel=ch))})
        return out
    if tpl == "SV4":
        dirs = {"上": ["up"], "下": ["down"]}.get(str(p.get("dir", "")).strip(), ["up", "down"])
        t1 = num(str(p.get("t1", "1")).replace("ms", "").strip() or "1", "") / 1000.0
        if t1 <= 0:
            raise ValueError("Test ID 4 t1 要 > 0 ms")
        for k, d in enumerate(dirs, 1):
            on = d == "up"
            out.append({"case": k, "label": f"{'Power On' if on else 'Power Off'}（t1 {t1 * 1e3:g} ms Ramp {d}）",
                        "point": f"VIN {'0 V → ' if on else ''}{vin:g} V{'' if on else ' → 0 V'}（各 rail 上／下電順序）",
                        "make": lambda ch, d=d: _keep_last(SV.ramp_config(d, t1, vin=vin, channel=ch))})
        r2 = rstn2_ms(p)
        if r2 and "down" in dirs:                                  # 0.141 第二張：label 不帶「t1 … ms」（不走 Ramp 的時基／分析）
            out.append({"case": len(out) + 1, "label": f"Power Off 第二張（RSTn ↓ 觸發、{r2:g} ms/div）",
                        "point": f"VIN {vin:g} V → 0 V（RSTn 拉低前後各 rail 細節）",
                        "make": lambda ch: _keep_last(SV.ramp_config("down", t1, vin=vin, channel=ch))})
        return out
    if tpl == "SV5":
        import math
        AM = _AM()
        step = abs(num(p.get("step", 0.5), "V")) or 0.5
        dwell = num(p.get("dwell", "20ms"), "s")
        if dwell <= 0:
            raise ValueError("Test ID 5 每階停留要 > 0")

        def stair(ch, v0, v1):
            n = max(1, int(math.ceil(abs(v1 - v0) / step - 1e-9)))
            c = AM.ArbConfig(channel=ch, shape="STA", name="SV5", dc_value=vin, repeat=1, last_value=True)
            for k_, v_ in (("v0", v0), ("v1", v1), ("t0", SV.TOOL_DWELL_S), ("t1", n * dwell), ("t2", SV.TOOL_DWELL_S), ("n", n)):
                c.set(k_, v_)
            return c
        v1, rv1 = num(p.get("v1", 4), "V"), num(p.get("rv1", 9), "V")
        nf = max(1, int(math.ceil(abs(vin - v1) / step - 1e-9)))
        nr = max(1, int(math.ceil(abs(rv1) / step - 1e-9)))
        out.append({"case": 1, "label": f"Falling {vin:g} → {v1:g} V（{nf} 階）", "point": "RSTn H→L（PRST falling）",
                    "make": lambda ch: stair(ch, vin, v1)})
        out.append({"case": 2, "label": f"Rising 0 → {rv1:g} V（{nr} 階）", "point": "RSTn L→H（PRST rising）",
                    "make": lambda ch: stair(ch, 0.0, rv1)})
        hlo = num(p.get("hlo", "2.6"), "V")
        hstep = abs(num(p.get("hstep", "0.02"), "V")) or 0.02
        hhold = num(p.get("hhold", "1s"), "s")
        if 0 < hlo < vin and hhold >= 0:
            import math
            fit = ""
            n_max = (HALF_PTS_MAX - 3) // 2                 # 往下 n 階＋底部＋往上 n 階＋頭尾 ≤ N6705 User Defined 511 點
            if math.ceil((vin - hlo) / hstep - 1e-9) > n_max:
                hstep = math.ceil((vin - hlo) / n_max * 1e4) / 1e4
                fit = f"；步階放大到 {hstep * 1e3:g} mV 才放得進 {HALF_PTS_MAX} 點"
            pts = half_steps(vin, hlo, hstep, dwell, hhold)
            out.append({"case": 3, "label": f"半掉電 {vin:g} → {hlo:g} → {vin:g} V（{hstep * 1e3:g} mV／階、底部停 {hhold:g} s{fit}）",
                        "point": ("SGM41664" if ff_of_vin(vin) == "U2" else "MP5519")    # 0.119：U.2 不寫 MP5519
                                 + " BUSPG／RSTn（VBUS）拉 low、拉 high 觸發電壓",
                        "make": lambda ch, pts=pts: SV._udef("SV5", pts, ch, vin, True)})
        return out
    if tpl == "SV10":
        dwell = num(p.get("dwell", "3s"), "s")
        for k, lv in enumerate(SV.margin_levels(",".join(values(p.get("pct", ""))), vin), 1):
            v = float(lv["vin"])
            # 12-04：0 V（100 ms）→ 該電壓停 dwell（Power On 冷開機）；前一個 case 停在高電壓 → 擷取前自動先放電 1 s
            out.append({"case": k, "label": f"{lv['pct']:g} % = {v:g} V", "point": f"VIN {lv['label']}（0 V → Power On）",
                        "make": lambda ch, v=v, pct=lv["pct"]: SV._udef("SV10", [[0.0, SV10_OFF_S, 0, "OFF"],
                                                                                [v, dwell, 0, f"VIN {pct:g} %"]], ch, v, True)})
        return out
    if tpl == "SV11":
        # 0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t → 回 3.3 V」）：
        # VIN（DUT 供電電壓）ON 停留 on0 → 0 V OFF t → 回到 VIN 並保持（ARB 結束停在最後值）。t = OFF 時間；
        # 輔 6104B 用 VIN ↓ 自己觸發（OFF 那一刻），主照舊 RSTn ↓（OFF 比 PLP 撐住久才 reset）
        on0 = num(p.get("on0", "2s"), "s")
        for k, t in enumerate(_ms_list(p.get("t", "")), 1):
            pt = f"VIN {vin:g} V → OFF t {t * 1e3:g} ms → 回到 {vin:g} V"
            steps = lambda t=t: [[vin, on0, 0, f"ON {vin:g} V（DUT 供電電壓）"],
                                 [0.0, t, 0, f"OFF t {t * 1e3:g} ms"],
                                 [vin, SV.TOOL_DWELL_S, 0, f"回到 {vin:g} V（保持）"]]
            out.append({"case": k, "label": f"OFF t {t * 1e3:g} ms", "point": pt,
                        "make": lambda ch, steps=steps: SV._udef("SV11", steps(), ch, vin, True)})
        return out
    if tpl == "SV12":
        cyc = SV.id12_cycles(p.get("cyc", ""))
        pats = {no: (nm, hold, c) for no, nm, hold, c in SV.ID12_PATTERNS}
        ff = ff_of_vin(vin)
        extra = {no: (nm, lo, hold, why) for no, nm, lo, hold, why in id12_extra(vin)}   # 0.117：dip 依 DUT 規格
        for tok in values(p.get("pat", "")):
            no = int(float(tok))
            if no in extra:                                   # 0.116：case 5–10
                nm, lo, hold, why = extra[no]
                out.append({"case": no, "label": nm if abs(vin - ID12_EXTRA_VREF[ff]) < 1e-6 else f"{nm}（{lo:g} V）",
                            "point": why,
                            "make": lambda ch, no=no, nm=nm, lo=lo, hold=hold: SV._udef(
                                "SV12", id12_extra_steps(no, nm, lo, hold, vin), ch, vin, True)})
                continue
            if no not in pats:
                raise ValueError(f"Test ID 12 pattern 只有 1–{max(list(pats) + list(extra))}：{tok}")
            nm, hold, c = pats[no]
            out.append({"case": no, "label": nm, "point": nm,
                        "make": lambda ch, no=no, nm=nm, hold=hold, c=c: SV._udef(
                            "SV12", SV.id12_pattern_steps(no, nm, hold, c, cyc, vin=vin), ch, vin, True)})
        return out
    if tpl == "SV13":
        AM = _AM()
        hv = num(p.get("hv", 3.3), "V") or 3.3
        end_s = num(p.get("end", "5s"), "s")
        vih, vil = num(p.get("vih", 2.1), "V"), num(p.get("vil", 0.3), "V")
        if not 0 <= vil < vih:
            raise ValueError(f"Test ID 13 IO level：VIL max {vil:g} V 要小於 VIH min {vih:g} V")
        items = {no: (pat, title) for no, pat, title, _d in pwrdis_items()}
        for tok in values(p.get("item", "")):
            no = int(float(tok))
            if no not in items:
                raise ValueError(f"Test ID 13 PWRDIS item 只有 {min(items)}–{max(items)}：{tok}")
            pat, title = items[no]
            h_, l_ = (vih, vil) if no == IOLVL_NO else (hv, 0.0)
            steps, skip, end = pwrdis_steps(pat, h_, end_s, lv=l_)
            pt = pat + ("（I/O 步驟略過）" if skip else "") + (f"（H = VIH min {vih:g} V、L = VIL max {vil:g} V）"
                                                              if no == IOLVL_NO else "")
            out.append({"case": no, "label": f"PWRDIS-{no} {title}", "point": pt,
                        "end": end, "io_skip": skip, "hv": h_, "lv": l_,
                        "make": lambda ch, steps=steps, no=no: AM.ArbConfig(
                            channel=ch, shape="UDEF", steps=[list(x) for x in steps], last_value=True, dc_value=0.0,
                            repeat=1, name=f"PWRDIS-{no}")})
        return out
    return out


# 12-09 使用者：「Pwrdis 增加一個 M.2 IO level VIH／VIL test case」→ item 9：PWRDIS-2 的 pattern，但 H = VIH min、L = VIL max
# （預設同 All in Test pwrdis_vih_min 2.1 V／pwrdis_vil_max 0.3 V，可改）；case 結束重開主機時 PWRDIS 也停在 VIL max
# → VIH min 時碟要被 disable（VBUS／RSTn 掉下來）、VIL max 時碟要正常認到
IOLVL_NO = 9
IOLVL_ITEM = (IOLVL_NO, "L:Start 12 s → H:5 s → L:30 s → H:End 20 s → H", "M.2 IO level VIH／VIL",
              "H = VIH min、L = VIL max：VIH min 要 disable、VIL max 要正常認碟")


def pwrdis_items():
    """All in Test Test ID 13 的 PWRDIS-1～8（Autotest_tool pwrdis.excel_io.SAMPLE_ROWS）＋ item 9 M.2 IO level VIH／VIL
    → [(編號, pattern, 名稱, 說明)]"""
    from pwrdis.excel_io import SAMPLE_ROWS
    out = []
    for nm, pat, title, desc in SAMPLE_ROWS:
        m = re.search(r"(\d+)$", nm)
        out.append((int(m.group(1)) if m else len(out) + 1, pat, title, desc))
    out.append(IOLVL_ITEM)
    return out


def pwrdis_steps(pattern, hv=3.3, end_s=5.0, lv=0.0):
    """PWRDIS pattern → (UDEF steps [[V, dwell, trig, note]], 略過的 I/O 步驟數, 結束準位 'L'／'H')。
    L = 0 V、H = hv；Start／level／End／Wait = 停留；End 沒寫時間 → end_s；最後的「H」「L」標記 = 設準位、停 10 ms；
    > 262 s 的停留拆成幾點（N6705 User Defined 每點上限）"""
    from pwrdis.pattern import parse
    steps, skip, lvl = [], 0, "L"

    def add(level, dur, note):
        v = hv if level == "H" else lv
        left = max(float(dur), 0.0)
        while True:
            d = min(left, UDEF_DWELL_MAX)
            steps.append([v, max(d, 0.01), 0, note])
            left -= d
            if left <= 1e-9:
                break
    for st in parse(pattern):
        if st.kind in ("io_run", "io_verify"):
            skip += 1
            continue
        if st.kind == "wait":
            add(lvl, st.duration or 0.0, st.text or "Wait")
            continue
        lvl = st.level or lvl
        if st.kind == "end":
            add(lvl, st.duration if st.duration is not None else end_s, st.text or f"{lvl}:End")
        elif st.kind == "final":
            add(lvl, 0.01, st.text or lvl)
        else:
            add(lvl, st.duration or 0.0, st.text or lvl)
    if not steps:
        raise ValueError(f"PWRDIS pattern 沒有任何步驟：{pattern}")
    if len(steps) > 511:
        raise ValueError(f"PWRDIS pattern 轉成 {len(steps)} 點，超過 N6705 User Defined 511 點")
    return steps, skip, lvl


def pwrdis_end(p, idx):
    """這個 case 的 PWRDIS 結束準位 'L'／'H'（報告用：H 結束 = 碟應該已 disable）"""
    cs = tid_cases(PWRDIS, p)
    return cs[(idx or 0) % len(cs)]["end"] if cs else "L"


def custom_cfg(p, ch=None, name=""):
    """CUSTOM 參數 → ArbConfig（通道以 GUI 選的輸出通道為準；連續模式不能配擷取 → ValueError）"""
    AM = _AM()
    d = (p or {}).get("cfg")
    if not d:
        raise ValueError("自訂 ARB 還沒設定")
    c = d.copy() if isinstance(d, AM.ArbConfig) else AM.ArbConfig.from_dict(d)
    if c.shape == "NONE":
        raise ValueError("自訂 ARB 形狀是「不使用」")
    if c.continuous:
        raise ValueError("自訂 ARB 是 Continuous（連續）：擷取要知道 ARB 長度，請改 Repeat Count")
    if ch is not None:
        c.channel = int(ch)
    if name:
        c.name = name
    return c


def n_sweep(tpl, p):
    if tpl == "CUSTOM":
        return 1
    if tpl in TESTIDS:
        return max(1, len(tid_cases(tpl, p)))
    for k, _lb, _d, _u, sw in FIELDS.get(tpl, []):
        if sw:
            return max(1, len(values(p.get(k, ""))))
    return 1


OLD_SV11_MARK = "OFF（t 計時起點前）"   # 0.127 以前 Test ID 11 pattern 第一段的註記（0 V → ON t → 0 V → ON）


def case_override(p, idx):
    """2026-12-02 使用者：「每個 test case ARB 可匯出編輯跟匯入」→ p["override"] = {"<idx>": ArbConfig.to_dict()}
    0.128：Test ID 11 pattern 改成 ON → OFF t → ON；舊 pattern（第一段 0 V「OFF（t 計時起點前）」）改的 case 不再套用"""
    d = (p or {}).get("override") or {}
    o = d.get(str(idx)) or d.get(idx)
    if o and _old_sv11(o):
        return None
    return o


def _old_sv11(o):
    try:
        st = (o or {}).get("steps") or []
        return (o or {}).get("name") == "SV11" and bool(st) and float(st[0][0]) == 0.0 and \
            len(st[0]) > 3 and str(st[0][3]).startswith(OLD_SV11_MARK)
    except (TypeError, ValueError, IndexError):
        return False


def case_rows(tpl, p):
    """② case 表：[(idx, Case 編號, 條件, Point, 長度 s, 已匯入／編輯)]；不是 Test ID／自訂 → 依掃描欄位一個值一列"""
    AM = _AM()
    out = []
    if tpl in TESTIDS:
        for i, c in enumerate(tid_cases(tpl, p)):
            try:
                if tpl == NOISE:                     # 0.144 Test ID 7：每頻點停留（正弦是連續輸出，ARB 長度沒意義）
                    from . import noise7 as NZ
                    d = NZ.dwell_s(p)
                else:
                    d = float(AM.duration(build(tpl, p, ch=1, idx=i)) or 0.0)
            except Exception:  # noqa: BLE001
                d = None
            out.append((i, c["case"], c["label"], c.get("point", ""), d, bool(case_override(p, i))))
        return out
    for i in range(n_sweep(tpl, p)):
        try:
            d = float(AM.duration(build(tpl, p, ch=1, idx=i)) or 0.0)
        except Exception:  # noqa: BLE001
            d = None
        out.append((i, i + 1, sweep_label(tpl, p, i) or TPL_NAME.get(tpl, tpl), "", d, False))
    return out


def case_csv_name(tpl, case_no):
    """匯出檔名：TestID11_Case03.csv（匯入時用檔名的 Case 編號對回去）"""
    tid = TPL_NAME.get(tpl, tpl).split("·")[0].replace("Test ID", "TestID").replace(" ", "")
    return f"{tid}_Case{int(case_no):02d}.csv"


def case_no_from_name(path):
    import os as _os
    m = re.search(r"case[ _-]*0*(\d+)", _os.path.basename(str(path)), re.I)
    return int(m.group(1)) if m else None


def sweep_label(tpl, p, idx):
    if tpl in TESTIDS:
        cs = tid_cases(tpl, p)
        if not cs or idx is None:
            return ""
        c = cs[idx % len(cs)]
        return f"Case {c['case']} {c['label']}"
    for k, lb, _d, _u, sw in FIELDS.get(tpl, []):
        if sw:
            vs = values(p.get(k, ""))
            if vs:
                return f"{lb} {vs[idx % len(vs)]}"
    return ""


def build(tpl, p, ch=1, idx=None, name=""):
    """範本 ＋ 參數 → ArbConfig。idx = 掃描第幾個值（None = 全部串在同一個 ARB）"""
    AM = _AM()
    if tpl == "CUSTOM":
        return custom_cfg(p, ch=ch, name=name)
    if tpl in TESTIDS:                                 # Test ID：一個 case 一次 ARB（idx None → 第 1 個 case）
        cs = tid_cases(tpl, p)
        if not cs:
            raise ValueError(f"{TPL_NAME[tpl]}：沒有任何 case")
        i = (idx or 0) % len(cs)
        o = case_override(p, i)
        if o:                                          # 這個 case 的 ARB 已匯入／編輯過（N6705 CSV 或設定頁）
            return custom_cfg({"cfg": o}, ch=ch, name=name or f"{TPL_NAME[tpl]} Case {cs[i]['case']}")
        c = cs[i]["make"](ch)
        c.name = name or c.name
        return c
    if tpl == "RAMP":
        c = AM.ArbConfig(channel=ch, shape="TRAP", last_value=True, dc_value=num(p["v0"], "V"),
                         repeat=max(1, int(num(p.get("n", 1)))), name=name or "Ramp")
        c.params["TRAP"] = {"v0": num(p["v0"], "V"), "v1": num(p["v1"], "V"), "t0": num(p["t0"], "s"),
                            "t1": num(p["tr"], "s"), "t2": num(p["th"], "s"), "t3": num(p["tf"], "s"), "t4": num(p["te"], "s")}
        return c
    if tpl == "BROWNOUT":
        vn = num(p["vn"], "V")
        dips = [dip_volts(x, vn) for x in values(p["dip"])] or [vn]
        use = dips if idx is None else [dips[idx % len(dips)]]
        rep = max(1, int(num(p.get("n", 1))))
        segs = []
        for v in use:
            c = AM.from_powercut(vn, v, num(p["te"], "s"), num(p["td"], "s"), t_start=num(p["t0"], "s"),
                                 t_end=num(p["ti"], "s"), ch=ch, name=f"Brownout {v:g} V")
            segs.append((f"{v:g} V（{(v / vn - 1) * 100:+.0f} %）" if vn else f"{v:g} V", c, 1))
        if len(segs) == 1:
            c = segs[0][1]
            c.repeat, c.name = rep, name or c.name
            return c
        m = AM.merge(segs * rep, ch=ch, name=name or "Brownout margin")
        m.last_value, m.dc_value = True, vn
        return m
    if tpl == "ONOFFON":
        von = num(p["von"], "V")
        offs = [num(x, "s") for x in values(p["toff"])] or [1e-3]
        use = offs if idx is None else [offs[idx % len(offs)]]
        steps = []
        for t in use:
            steps += [[von, num(p["t0"], "s"), 0, "ON"], [0.0, t, 0, f"OFF {t * 1e3:g} ms"], [von, num(p["t1"], "s"), 0, "ON"]]
        c = AM.ArbConfig(channel=ch, shape="UDEF", steps=steps, last_value=True, dc_value=von,
                         repeat=max(1, int(num(p.get("n", 1)))), name=name or "Instant ON-OFF-ON")
        return c
    return None


def describe(tpl, p, idx=None):
    """info.json / summary 用的參數說明"""
    d = {"template": tpl, "template_name": TPL_NAME.get(tpl, tpl)}
    d.update({k: str(p.get(k, "")) for k, *_r in FIELDS.get(tpl, [])})
    if tpl == "CUSTOM":
        try:
            AM = _AM()
            c = custom_cfg(p)
            d["shape"] = AM.SHAPE_NAME.get(c.shape, c.shape)
            if c.shape in AM.PARAMS:
                d["params"] = " ".join(f"{k}={v:g}" if isinstance(v, (int, float)) else f"{k}={v}"
                                       for k, v in c.shape_params().items())
            else:
                d["points"] = len(AM.to_udef(c))
            d.update({"repeat": c.repeat, "after": "Last Arb Value" if c.last_value else f"DC {c.dc_value:g}"})
        except Exception as e:  # noqa: BLE001
            d["error"] = str(e)
    if idx is not None and n_sweep(tpl, p) > 1:
        d["sweep"] = sweep_label(tpl, p, idx)
    if tpl in TESTIDS:
        cs = tid_cases(tpl, p)
        c = cs[(idx or 0) % len(cs)] if cs else {}
        d.update({"test_id": int(tpl[2:]), "case": c.get("case"), "case_label": c.get("label", ""),
                  "point": c.get("point", "")})
        if idx is not None and cs and case_override(p, (idx or 0) % len(cs)):
            d["edited"] = "ARB 已匯入／編輯（不是 Test ID 預設）"
    return d


def vmax(tpl, p):
    """所有 case 的最高輸出電壓（Auto scale 的 VIN 範圍；Test ID 10 120 % = 14.4 V）"""
    best = 0.0
    for idx in range(n_sweep(tpl, p)):
        try:
            _t, v = preview(build(tpl, p, idx=idx))
            best = max(best, max(v) if v else 0.0)
        except Exception:  # noqa: BLE001
            pass
    return best


def preview(cfg):
    """→ (t[], v[]) 用 arbmodule.expand（含重複；最多畫 2 個循環）"""
    e = _AM().expand(cfg, tail=True)
    pts = list(e["points"])
    if e.get("tail"):
        t0, t1, v, _txt = e["tail"]
        pts += [(t0, v), (t1, v)]
    return [x for x, _v in pts], [v for _x, v in pts]


def profile(cfg, cycles=None):
    """實際輸出（給模擬）：(t[], v[])，包含 repeat 次數（最多 20 次）"""
    AM = _AM()
    n = 1 if cfg.continuous else min(max(int(cfg.repeat), 1), 20)
    e = AM.expand(cfg, tail=False, cycles=n if cycles is None else cycles)
    if e["shown"] < n:                                # expand 最多畫 2 個 → 自己接
        pts = AM.expand(cfg, tail=False, cycles=1)["points"]
        cyc = pts[-1][0] - pts[0][0]
        out = []
        for k in range(n):
            out += [(x + k * cyc, v) for x, v in pts]
        return [x for x, _v in out], [v for _x, v in out]
    return [x for x, _v in e["points"]], [v for _x, v in e["points"]]
