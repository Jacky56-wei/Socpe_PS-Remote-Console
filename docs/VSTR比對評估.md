# VSTR（輔 6104B C4）各 Test ID 能比對的參考資訊（0.171 評估）

2026-12-18 使用者：「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」「然後評估 VSTR 在各項目能比對哪些參考資訊」。

VSTR 是 PLP 儲能電容（C_STR）上的電壓：上電後 Boost 把它充到穩壓值，斷電時 Buck 從它供 VBUS。設計值都只當參考、不判 FAIL。

## 1. 設計參考值

數值由 All in Test `u2core/plpparams.calc` 算（本工具不另抄；讀不到才用 `designref.py` 內建備用值）。EQ1 的 FBS 是 680k／27k（線路圖 R246／R247；0.171–0.172 曾用 30.1k，12-18 使用者更正「U2 是上27K」，0.173 改回，同 All in Test `Design()` 預設）。

| 項目 | U.2 EQ1（SGM41664） | M.2 PJ2（MP5519） | 說明 |
|---|---|---|---|
| VSTR 穩壓 typ | **31.55 V** | **31.2 V** | EQ1：V_FBS 1.205 V（CV）×（1 ＋ 680k／27k）；PJ2：FBS 300k／12k（Burst） |
| VSTR 範圍（只算 VREF 公差） | 31.11–32.00 V | 30.68–31.72 V | |
| VSTR 範圍（再加 ±1 % R 最差組合） | **30.52–32.62 V** | **30.10–32.34 V** | 報告「VSTR（斷電前）」那一列用這組 |
| STRPG ↑／↓ | 27.49／26.19 V | 30.42／27.95 V | 高於 ↑ 才算充滿；低於 ↓ = 已經放電 |
| C_STR | 1800 µF／35 V（C387 一顆；−20 % = 1440 µF） | **依容量**：960GB／4TB = 10 × 56 µF = 560 µF；240GB／480GB／2TB = 10 × 47 µF = 470 µF（35 V） | PJ2 線路圖 p.1 EC1–EC10 容量表（0.173 起程式依 DUT 容量選；容量不明用 560 µF） |
| 冷開機充到 STRPG ↑ | 約 233 ms | 約 327 ms（470 µF 約 275 ms） | t_DLY ＋ t_SS ＋ Boost；Boost 用 I_chg 0.5 A **估算**（All in Test 也標估算） |
| Hold-up（Eq.9，負載 3 A） | typ 25.6／worst 18.1 ms | 560 µF：typ 27.3／worst 19.7 ms；470 µF：typ 22.9／worst 16.5 ms | worst = 80 % C、VSTR min、VBUS_REG max；報告用 N6705 讀到的負載重算 |
| STR OVP | 36 V | 36 V | SGM41664 REG0x0B 預設 36 V（p.15）；MP5519 VSTRG 36 V |

出處：All in Test `u2core/plpparams.py`（`calc`、`m2_mp_design`）、`DesignSpec_MD/SGM41664_STR_CAP_設計.md`、MP5519 DS Rev.1.0 p.25 Eq.9；
線路圖（12-18 使用者上傳）：`PJ2-GW3T84P_V4A_0605_Final.pdf` p.1、`EQ1_Circuit_20260717_1_PLP_DCN_EVT.pdf` 第 16 頁。

## 2. 每個 Test ID

| Test ID | VSTR 看得到什麼 | 可以比的參考 | 0.171 狀態 |
|---|---|---|---|
| 3 Ramp up | VBUS 上來後 Boost 充電 | 充到 STRPG ↑ 的時間 vs 233／327 ms（估算）；充飽的值 vs 設計範圍 | ✓ 已做：PLP 對比表「VSTR 充到 STRPG ↑」（冷開機、畫面有包到才有）。時基短的 case 看不到充完 |
| 3 Ramp down、4 Power Off | 斷電前的 VSTR、PLP 放電整段 | 斷電前 VSTR vs 設計範圍、vs STRPG ↑（有沒有充滿）；PLP 撐住時間 vs 設計 hold-up（N6705 負載）；**儲能電容估算 C_est** vs C_STR −20 % | ✓ 已做：PLP 對比表「VSTR（斷電前）」「VSTR（PLP 放完那一刻）」「儲能電容估算 C_est」「PLP 撐住」 |
| 4 Power On | 同 Ramp up | 同 Ramp up | ✓ 同上 |
| 5 Reset 階梯／半掉電 | VIN 掉到 VBUS_DET 以下 PLP 接手 → VSTR 開始放；半掉電底部 PLP 放完才 reset | RSTn ↓ 那一刻 VSTR 已經放到底（證明是 PLP 放完才 reset，不是 Reset IC 誤動作）；VIN 回來後回充 | 建議：Reset 觸發表加「RSTn ↓ 時 VSTR」一欄（目前只記波形） |
| 7 Noise on VIN | VSTR 讀進來、存波形 | VSTR 平均 vs 設計範圍（注入 noise／Workload 時儲能有沒有被拉掉） | 部分：「各訊號平均」有 VSTR；FFT 照 All in Test 只分析 11 路，VSTR 不分析 |
| 10 DC margin | 每個 VIN 準位的 VSTR 穩態 | VSTR 是 Boost 穩壓，應該不隨 VIN 變：每個準位對設計範圍、對 STRPG ↑ | ✓ 已做：每個準位的「設計值對照」log 含 VSTR；報告「各訊號平均」有 VSTR |
| 11 Instant ON／OFF | OFF t 期間放電、回到 VIN 後回充 | 放電最低值 vs 設計預期（N6705 負載 × PLP 供電時間）；回復時間 vs Boost 回充估算 | ✓ 已做：「Brownout VSTR」表（Test ID 11、12 都會列） |
| 12 Brownout | dip 期間放電、VIN 回來後回充 | **放電最低值**、**回復時間**（使用者指定的兩項）；回充平均電流 = C_STR × dV/dt | ✓ 已做：「Brownout VSTR」表、結果總表主要實測「VSTR 最低／回復」 |
| 13 PWRDIS | C4 改勾 PWRDIS，沒有 VSTR | — | 不適用 |

### 量法（0.171）

- **斷電前 VSTR**：VIN 開始掉之前 10 ms 的中位數（0.1 ms 移動平均去 Boost ripple）。
- **PLP 放完那一刻**：BUSPG ↓ 之後 VBUS 掉出穩壓（−0.15 V）那一點的 VSTR。
- **儲能電容估算 C_est**：C = 2·P·t ／（η·(V_斷電前² − V_放完²)），P = N6705 VIN 讀回負載、t = PLP 撐住時間、η 88 %（同 All in Test `plpflows` 的 C_est，這裡直接用 VSTR 頭尾）。
- **放電最低值**：dip 開始後 VSTR 最低點；設計預期 = √(V_斷電前² − 2·P·t／(η·C))，C 用 typ 與 −20 %，t = BUSPG ↓ 到 VIN 接回。
- **回復時間**：VIN 回到 90 % → VSTR 回到 dip 前 − max(0.2 V, 2 %)。SGM41664 接近目標值時 Boost 會 current foldback，所以不等到 100 %。
- **回充平均電流**：最低點到回復門檻的斜率 × C_STR，可以回填 All in Test 的 I_chg（現在是 0.5 A 估算；`SGM41664_STR_CAP_設計.md` 第 15 列也寫「應填入示波器量測到的 STR 電容平均充電電流」）。

## 3. 用 VSTR 實測確認的設計疑點

All in Test `plpparams` 的設計餘裕表有幾項標 ⚠，有 VSTR 實測後可以直接確認（12-18 對過兩份線路圖，結果寫在每一項）：

1. **PJ2：STRPG ↑ 30.42 V 高於 VSTR 最低 30.10 V**（最差組合）。線路圖 p.1：FBS R117 300K／R118 12K（標「HV_storage Max = 31.2V」），STRPG ↑ = 1.17 ×（1 ＋ 300／12）= 30.42 V、↓ = 1.075 × 26 = 27.95 V，跟工具一樣。VSTR typ 31.2 V 只比 STRPG ↑ 高 0.78 V（2.5 %），疑點還在：實測 VSTR 要高於 30.42 V，STRPG 才拉得起來；PLP 對比表「VSTR（斷電前）」低於 STRPG ↑ 會標 ⚠。
2. **電容額定 35 V vs 1.2 × VSTR max**：PJ2 EC1–EC10 都是 35 V；EQ1 C387 1800 µF／35 V。PJ2 1.2 × 31.2 = 37.4 V（typ 就超過）；EQ1 27k 是 1.2 × 31.55 = 37.9 V（typ 就超過）。看實測 VSTR 最高值：≤ 29.17 V 才有 20 % 餘裕；兩個案子目前設計都不到 20 %。
3. **EQ1 FBS 下電阻：27k（已確認，0.173 改回）**：
   - EVT 線路圖第 16 頁：R246 680K／F、**R247 27K／F**，旁邊註記「SGM41664 → 27k ohm、CV Mode_PLP_STR = 31.55V、Burst 31.42V」；STRPG ↑ 27.494 V、↓ 26.185 V。
   - 30.1k 只出現在 `DesignSpec_MD/SGM41664_STR_CAP_設計.md` 第 76–77 列（設計計算：680k／30.1k Burst 28.31 V、690k／30.1k CV 28.83 V，目標 28.8 V 配 35 V 電容）；690k 是筆誤（12-18 使用者：上電阻是 680k）。
   - 0.171–0.172 照使用者先給的 30.1k（28.43 V，hold-up 3 A 約 14–20 ms）；同一天使用者更正「U2 是上27K」（PLP-MISC-IO-Lite 0.6.0 也改回 27k）→ 0.173 改回 27k：VSTR 31.55 V（30.52–32.62 V），hold-up 3 A 約 18–26 ms。

## 4. 限制

- 6104B 只有 C4 一路給 VSTR；Test ID 13 換成 PWRDIS 時量不到 VSTR。
- 回復時間、充電時間要畫面包得住（數十～數百 ms）；時基短的 case 會寫「畫面內沒回到」。
- I_chg 0.5 A、η 88 % 是 All in Test 的估算／設計值，不是 datasheet 保證值；相關的「設計預期」只當參考。
- 負載功率用 N6705 VIN 通道每 0.2 s 的讀回（VIN 在準位那幾點的中位數）× 示波器 VIN；VIN 在準位的時間太短（< 0.2 s）會讀不到，報告寫原因、不算設計值。
