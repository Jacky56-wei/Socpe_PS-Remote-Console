# Dual Scope with Power Supply Remote（ScopeWaveSaver）v2.0

雙示波器（主 WaveRunner 8208HD ＋ 輔 HDO6104B）＋ Keysight N6705 ARB ＋ 測試主機自動認碟（Windows w2agent／Linux u2agent）。
**v2.0 簡化版只做三件事：控制 N6705 ARB、兩台示波器抓波形、自動認碟（NVMe rescan）**；每次擷取後整理一張各 rail Rise／Fall time、Δt、平均的表，全部結束自動匯出 HTML 報告（All in Test 同版面）。

> **📘 操作手冊（圖文版）：[docs/操作手冊.md](docs/操作手冊.md)　｜　[PDF](docs/操作手冊.pdf)**

> **主機開關機（2026-12-17 使用者：「Read me：pson 只用在 SPoR，其他 TId 都用正常開關機 PWRSW」）：PS_ON# 只用在 SPOR（FW 穩定後，All in Test）；本工具所有 Test ID 的測試主機開關機都用 PWR_SW 正常開關機——OS 關機 → PWR_SW 短按開機；主機沒回應才 PWR_SW 長按強制關機。4 路 USB 繼電器板：CH1 PS_ON#（COM–NC，只給 SPOR，本工具不切）、CH2 AC ripple board（Test ID 7，COM–NO）、CH4 PWR_SW（COM–NO）。All in Test 同一條規則。**

![主畫面（示範模式，Test ID 11 跑完）](screenshots/ui_main.png)

## 更新紀錄

## 0.185 Test ID 7 找極限改成「碟讀寫中」加大 T3AFG（2026-12-19）

12-19 使用者：「如果t3ag 加大到vin 是120mv 是可行嗎」→ 重算 12-17／12-18 機台 log：**讀寫中可以，待機不行**。

- **原因**：ripple board 幾乎不能把 VIN 往下拉，往下那半週要靠碟吃電流。待機時 47K 最多約 67 mVpp，再加大只會把 VIN 往上推
  （T3AFG 1.37 Vpp：注入 74 mVpp、VIN 最高 3.509 V，超出 +5 %）；讀寫中 T3AFG 983 mVpp 就有約 115 mVpp，碟在吃電流時量到的失真 0.2 %。
- **讀寫中 VIN 到 120 mVpp 需要的 T3AFG**（Workload 段實測按比例算）：

| 頻率 | 要多少 | 2 Vpp 上限內 |
|---|---|---|
| 22K | 0.43 Vpp | 可以 |
| 33K | 0.67 Vpp | 可以 |
| 47K | 1.05 Vpp | 可以 |
| 68K | 1.65 Vpp | 可以 |
| 100K | 2.6 Vpp | 不行（2 Vpp 約 94 mVpp） |
| 150K | 4.3 Vpp | 不行（2 Vpp 約 57 mVpp） |
| 220K | 7.5 Vpp | 不行（2 Vpp 約 33 mVpp） |
| 330K 以上 | 約 13–150 Vpp | 不行（2 Vpp 約 1.5–19 mVpp） |

- **0.182 的問題**：加大是在待機時調，33K 以上會停在待機的上限、太早寫「設備先到頂」。
- **改成**：每一級先跑 Workload → 讀寫中調到位 → 停留（每 5 s 量一次 VIN）→ noise 開著查 link → **T3AFG 先降回第一級 → 才停 fio**。
  順序不能反：碟一回待機，VIN 會被推高。停留中 VIN 最高超出 +5 %（碟沒在讀寫了）→ 馬上降回第一級，算設備、不算碟過關。
- 第一級（50 mVpp 完整測試）不變；待機補不到 50 也會繼續在讀寫中加大。Workload 填 0 → 照舊在待機加大。
- 保護沒有放寬：T3AFG 上限 2 Vpp，VIN +5 %／讀寫中 −10 %（0.165 起的值）。
- 報告：每一級明細多「量測時」（讀寫中／待機），VIN 最低–最高含停留期間。「碟正常到」是讀寫中的 VIN 注入成分。
- 測試：`tests/test_noise7lim.py` 17 項（加：待機飽和的板子、待機補不到、fio 中途停掉、停 fio 前 T3AFG 已降回）。**未實機**。

## 0.184 五個工具排版統一：① 儀器 12 項、流程條＋測試時間、待測 SSD、溫度卡上移、測試中自動收合、示波器通道（2026-12-19）

12-19 使用者（四個 Lite 一起統一）：

- **① 儀器連線**（「一起把所有的lite 這面排列方式統一」「全部列一樣的儀器」）：五個工具同一份 12 項、同順序（8208HD、第二台示波器、測試主機、GL840、N6705、SU-221、USB 繼電器、LW-9642、T3AFG、LCR、Binho、DUT UART），一列放得下；綠點已連線、黃點連線中／未連線、紅點斷線、灰點「不用」。滑鼠停留看型號、IDN、角色。⚙ 位址… 改 VISA 位址。
- **溫度卡移到 ②**（「把溫度移到上方」→「照功耗 Lite 那張」）：⑤ 拿掉，溫度卡放在 ② Test ID 按鈕下面、參數上面（同四個 Lite）。**沒勾「🌡 啟動溫箱環溫測試」只留溫度條件卡（補滿整列）**，勾了才出現溫箱 SU-221、GL840（「勾了啟動溫度，才跳出 su-221/GL840 設定頁面，這樣版面可以大點」）；GL840 還連著卡片留著。
- **第二列 = 流程條＋測試時間**（「測試時間+預估完成時間」「統一測試流水bar（含各phase test status）」）：左邊「第 3／20 個 case」，流程條是一個 case 的幾段（arm → ARB＋觸發 → 存檔 → 認碟〔→ 重開主機〕），每段 ✓ 完成／▶ 進行中／待測／✗ 出錯／■ 停止，有認碟 FAIL 最後一段 ✗；右邊「測試時間 12:34　預估完成 15:46（剩 27:10）」，跑完「✓ 測試時間 …　結束 hh:mm」。0.133 DUT 選項旁的「⏱ 預估完成」、「觸發：…」燈條拿掉（不重複）；N6705 輸出燈條留著。狀態字固定寬度（長路徑看滑鼠提示）。
- **待測 SSD**（「統一待測物 nvme ssd 資訊位置」「若有出現 fail，待測物即時資訊也會跟著變，非 fail 還出現認到碟資訊」）：待測物那一列最右邊（五個工具同一個位置）：綠點＋型號、序號、容量、FW、Gen×Lane；掉碟／認碟 FAIL 整塊紅底＋原因，之後又認到 → 回到碟的資訊；「檢查」= 立刻 rescan。頂列橫幅只寫判定與測試中目前的 case（0.117 黃底「測試進度條」、case 表標題「▶ 目前 Case」併進橫幅，不重複寫碟的資訊）。
- **測試中自動收合**（「開始測試後 dut 底下設定頁面自動收合」「示波器通道子頁也要自動收合」「全面思考那些是可以開始測試後，收合起來的」）：② 的輸出通道、電源手動、Test ID 參數、示波器通道、排程列，以及 ③ 觸發＋擷取、④ 測試主機兩張卡收起來，case 表拿到高度；溫度在控或 GL840 連著時溫度卡留著看狀態；結束、停止、出錯放回原位（卡片原本開著才打開）。
- **示波器通道**（「scopewave 也要有這個示波器 channel 說 6104+8208 channel name 對應，可以給操作人員看並接好訊號線」）：② 排程列上面一列 12 張小卡（排法同 PLP-MISC-IO-Lite 的 ③）：輔 6104B C1–C4（VIN、VBUS、BUSPG、VSTR）、主 8208HD C1–C8（CORE…RSTn，RSTn 標「觸發」），第二行是最後一次讀回的 V/div・Offset；Test ID 13 輔 C4 寫 PWRDIS、黃底。
- **NVMe SMART 溫度卡多一排 GL840**（「底下可以再多一排 GL840 EACH 溫度，這樣可即時看差異」「SMART 是 FW 讀溫度，GL840 是貼於 IC 表面讀溫度」「上下溫度可以 ALIGN 位置嗎」）：卡片標題改「NVMe SMART 溫度（FW 讀）」，下面一排「GL840（IC 表面）」每一路即時讀值（GL840 卡放不下的「另 N 路」這裡也看得到）；兩排左邊同寬、小方塊固定寬，上下同一欄對齊；GL840 沒連 → 一行灰字提示。
- **兩條觸發線常態接著**（「現在 6104-8208 外部都有各接 AUX OUT-EXT trigger，有用到的，就要吃這個功能」）：主 AUX OUT → 輔 EXT 每個 Test ID 都用（照舊）；輔 AUX OUT → 主 EXT 照舊給 Test ID 3 Ramp down／4 Power Off／5 半掉電／11／12（輔 VIN ↓ 觸發、同時觸發主）。接線圖、接線說明、示波器通道小卡都寫兩條都接著；其他 Test ID 主的觸發來源不是 EXT，這條接著不影響。觸發邏輯沒改。
- 共用檔 `instrow.py`、`flowbar.py`、`dutinfo.py` 五個工具內容一樣（`tests/test_shared.py` 比對雜湊）。
- 測試：單元測試 926 項全部通過；GUI 測試 14 個檔全部通過（`gui_audit_text_clip` 1920×1080 沒有被切的字、`gui_env_card` 15 項含 GL840 那排對齊、`gui_smoke_simple` 流程條／測試時間／測試中收合／示波器通道小卡、`gui_smoke_ff_banner` 待測 SSD 掉碟變紅又回來、`gui_wiring_rev` 兩條觸發線）；手冊圖 1、圖 7b 重拍、PDF 重產。示範模式驗證，實機還沒跑。

## 0.183 ⑤ 溫度條件卡改成 All in Test 溫箱列的橘底大字（2026-12-19）

12-19 使用者貼 PLP-MISC-IO-Lite 0.7.3 的溫度條件卡：「改為這樣」。

- ⑤ 第一張卡改成橘底（#FFF1E5）、橘框（2 px），左邊細條也是橘色；顏色直接用 All in Test `chamberpanel.BAR_*`。
- 標題「溫度條件」換成大字勾選「☐ 🌡 啟動溫箱環溫測試」（橘色粗體 15 pt、勾選框 18 px），旁邊是狀態標籤（人工設溫／自動控溫／溫箱未連線）；下一列溫度點、到溫 ±、維持秒數。跟 Lite 0.7.3 一樣。
- 功能、設定、另外兩張卡（溫箱 SU-221、GL840）和 NVMe SMART 溫度卡都不變。
- 測試：`gui_env_card`（1920×1080 勾選在標題列、字 15 pt 粗體沒被切、卡片橘底橘框、溫度點在下一列）；手冊圖 20 重拍、PDF 重產。

## 0.182 Test ID 7 加大找極限：先 50 mVpp 完整測試，碟正常再一級一級加大（2026-12-19）

12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」。

- **流程**（每個頻點）：50 mVpp 照原本的完整測試（Idle、Workload、噪訊中認碟）→ 碟正常 → noise 不關，依序加大 75／100／120／150／200／250／300 mVpp。
  每一級：T3AFG 自動調到 VIN 實測到位 → 跑 Workload 30 s、同時量 VIN → 查 PCIe link／SMART → 停 fio 讀效能 → 正常才下一級。
- **停下來的原因分開寫**：
  - 碟的極限：掉碟、link 降速／降寬、fio 讀寫錯誤。記最後正常、第一個不正常各是幾 mVpp。
  - 設備先到頂：T3AFG 到 2 Vpp，或 VIN 到 ±5 %（Workload 低邊 −10 %）。碟還正常，寫「碟到 X mVpp 都正常」，不能當成碟的極限。
  - 級數打完、沒測完（沒認碟、fio 沒跑起來）。
- **判定**：在內部目標以內（100 kHz 以下 120、以上 50 mVpp）碟就不正常 → FAIL；超過目標才不正常 → 只記錄。
  加大到碟掉之後，關 noise 才認回／重開主機，算那一級造成的，不算 50 mVpp 那級 FAIL。
- **VIN 保護和 T3AFG 2 Vpp 上限都沒有放寬。**
- 參數（VIN 供電 = 2、自動補償 = 1 才有）：「找極限 mVpp」填各級，第一級就是完整測試的目標；清空 = 不做，目標回到 0.181 的 120／50。「找極限每級秒數」預設 30 s（工具預設）。有填「T3AFG Vpp mV」→ 從它開始。
- ④「自動認碟」要開；沒開就只做第一級（不知道碟好不好，不能加大），開跑時 log 提醒。
- 報告：「加大找極限」總表、每一級明細；首頁結論、關鍵實測、case 段也會寫。
- 時間：每多一級約 1 分鐘（30 s Workload ＋ 調振幅、認碟，估算）。
- （0.185 更正：這是**待機**的數字，讀寫中打得比較上去）照 12-17、12-18 實測，33K 以上設備會先到頂（33K 最多約 89、100K 約 47、330K 以上只有 2–20 mVpp），這一段只能知道「碟至少承受多少」。
- 測試：`tests/test_noise7lim.py` 14 項（掉碟、目標內／外、T3AFG 到頂、VIN 邊界、Workload 帶不動、fio 錯誤、關 noise 後才掉）、`tests/gui_tid7_noise.py` 示範模式跑完一輪（1920×1080 兩個新欄位有顯示、字沒切）。
- **未實機**。

## 0.181 Test ID 7 M.2 注入目標：100 kHz 以上 120 → 50 mVpp（內部暫定，2026-12-19）

12-19 使用者「高頻再看看是否調小」「尚無dell mrd」。

- M.2：1K–100K 120 mVpp 不變；150K–20M 改 50 mVpp（N6705 供電、ripple board 單獨供電都一樣）。U.2 不變。
- 依據：同類企業級 M.2 的 3.3 V noise 規格（Samsung PM9A3 M.2、Intel DC P3608）100 kHz–20 MHz 都是 50 mVpp。拿到 Dell MRD 再照 MRD 改。
- 數字以 All in Test `u2core/vinsv.py` 為準（0.348）；電腦上的 All in Test 還是舊版時用同一組值。
- 到位門檻不變（目標的 0.5–1.5 倍）。照 12-18 實測，150K、220K 會變到位；330K 以上只有 2–20 mVpp，還是不足。
- 報告「測試說明」寫注入目標和「內部暫定」。舊資料重新匯出，目標和判定照當時的，不會改。
- **未實機**。

## 0.180 Test ID 7 讀取表降幅改回跟開跑前沒打 noise 比；EQ1 備用設計值對齊（2026-12-18）

- All in Test 0.344 改了 Test ID 7 讀取表的表頭，本工具認不出來，降幅變成跟 Initial 比 → 兩種表頭都認得，改回跟開跑前沒打 noise 比。
- 讀不到 Autotest_tool 時用的 EQ1 備用設計值：CORE 0.857 V、PHYIO 1.24 V，跟 All in Test 一致。
- 測試：`test_noise7`、`test_dcmargin_design`（改之前這兩支是失敗的）。

## 0.179 繼電器 CH3 自動切輔 6104B C4 訊號：VSTR ↔ PWRDIS（2026-12-18）

12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」。

- **接線**：4 路 USB 繼電器板 CH3 — COM 接輔 6104B C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO。接一次，之後不用換探棒。
- **程式依 Test ID 切**：
  - Test ID 13：開始時 CH3 吸合（COM–NO，C4 量 PWRDIS），整輪跑完（含停止、出錯）放開。
  - 其他 Test ID、只擷取：開始時放開（COM–NC，C4 量 VSTR）；上一輪沒放開也會在這裡放開。繼電器板沒電 = VSTR。
  - 排程裡 13 跟其他 Test ID 混著排，中間不用人。C4 的通道名稱、刻度照 0.171 一起換。
- **④ 新的一列「繼電器 C4 訊號」**：通道（預設 CH3；「無」= 沒接，照舊人工換探棒）、「💡 C4 切換」（吸合 3 秒再放開，確認接線，不動測試主機）。
- **保護**：
  - 這一路跟 PWR_SW、PS_ON#、Test ID 7 的 AC ripple board 同一路 → 不給開始（不然切 C4 會變成按電源鍵／斷主機電）。
  - Test ID 13 繼電器切不過去 → 這輪不跑（C4 還在 VSTR，PWRDIS 判定會錯）。其他 Test ID 放不開 → log 警告、照跑。
  - 繼電器動作跟 PWR_SW 同一套規則：一次只做一個、不同路間隔 5 秒、切完讀回。
- 接線圖／接線視窗／Test ID 13 參數區的說明跟著設定寫（有接：CH3 COM／NC／NO 三條線、「不用換探棒」；沒接：照舊「探棒改勾、跑完夾回」）。NC 接點上有 VSTR 約 31 V，接線要包好。
- 測試：`tests/test_c4_relay.py`（吸合／放開時機、失敗處理、接線文字）、`tests/gui_smoke_tid4_13.py` C4RelayGuiTest（1920×1080 那一列真的顯示、字沒切；通道衝突不給開始；示範模式 Test ID 13 吸合 → 放開、Test ID 10 只放開）。

## 0.178 ⑤ 勾選改回 All in Test 的「🌡 啟動溫箱環溫測試」，字放大（2026-12-18）

12-18 使用者：「改成 All in Test 的「🌡 啟動溫箱環溫測試」，放大一點」。

- ⑤「溫度條件」卡的勾選：0.174 照 PLP-MISC-IO-Lite 叫「溫箱自動控溫」→ 改回「🌡 啟動溫箱環溫測試」（字直接用 All in Test `chamberpanel.CK_TEXT`，兩邊不會不一樣）。
- 字放大：橘色粗體 13 pt（All in Test 是 12 pt；0.174 是一般 10 pt 黑字）。位置、功能、設定都不變；三張卡片排版照舊。
- log／提示／操作手冊裡的「溫箱自動控溫」一起改名。
- 測試：`gui_env_card`（1920×1080 字同 All in Test、13 pt 粗體、沒被切、沒超出卡片）。

## 0.177 PJ2 實際量測對齊 designspec：超出 spec 的 case 判 WARN；Test ID 12／Test ID 5 的 PJ2 條件改由 designspec 算（2026-12-13）

使用者：「PJ2 designspec」「實際量測需與 designspec 對齊」→ 選「修正不一致的地方」「超出 spec 判 WARN」「測試條件從 designspec 算」。

- **盤點**：ScopeWaveSaver 的 PJ2 數值（rail 電壓、上電時序、soft-start、MP5519／RT5147 門檻、hold-up）本來就從 Autotest_tool 讀（`dut_power/M2_3V3_PowerIC_DesignSpec.json`、`u2core.designspec`／`plpparams`／`resetprofile`），逐項比對全部一致（備用值只差小數位）。不一致的是：
  - 報告寫「spec 只當參考、不判」，量到超出 designspec 也還是 PASS，總結看不出來。
  - Test ID 12 case 5–9 的 dip 電壓／停留時間、Test ID 5 半掉電底部是寫死的數字（3.0／2.8／2.5 V、100／300 ms、2.6 V），designspec 改了也不會跟著改。
- **超出 designspec → 該 case WARN**（`report.spec_warns`）：
  - 每一次擷取各自跟附錄 spec 對比表用同一套比法（`spec_tables([這一次])`），對比欄有 ⚠ 的項目就記下來；Test ID 10 另外比各 rail 穩態平均 vs 設計範圍（VIN 刻意偏離，不比）。
  - 認到碟的 PASS → WARN（⚠），需關注列「超出 designspec：…」；FAIL、環境異常照舊，**不判 FAIL**。
  - 計數「WARN（AER／SMART／超出 designspec）」、圖例、判定依據、spec 對比表標題／欄名（「對比（超出 → WARN）」）跟著改；Test ID 10 每次的 log 也寫「超出 → 報告這個 case 認到碟也標 WARN」。
  - RSTn release delay（RT5147 nRESET 8 ms）照 12-11「不確定有沒有 delay」：只列 Δ，不判 WARN。
- **PJ2 測試條件從 designspec 算**（`designref.pj2_conditions`、`arbtpl.m2_conditions`）：
  - Test ID 12 case 5 Shallow = VBUS_DET max 往上取 0.1 V；case 6 Critical = VBUS_DET typ 取 0.05 V；case 7–9 Dip = VBUS_DET min − 0.2 V 往下取 0.1 V；case 8 停留 = 設計 hold-up worst（1.5 W）× 0.9 往下取 10 ms；case 9 停留 = hold-up typ × 1.5 往上取 100 ms。
  - Test ID 5 半掉電底部 = RT5147 nRESET 拉 low 門檻 max（resetprofile M2）。
  - 今天的 designspec 算出來跟原本的值完全一樣（3.0／2.8／2.5 V、100／300 ms、2.6 V），case 名稱不變；每個 case 的「看什麼」後面加上怎麼算的。case 7 的 3 ms、case 10 的 0.5 V 不是門檻，照舊。EQ1（U.2）不動。Test ID 10 的 margin % 是使用者選的，不動。
  - 舊資料重出報告：Test ID 12 case 5–10 先照當時的 case 名稱（「Dip 2.5V 100ms」），不用現在的 designspec 重算。
- 測試：`tests/test_designspec_align.py`（新，8 項）：條件今天 = 原本值、designspec 改了條件跟著改、EQ1 不動、舊資料照名稱；rail 超出 → WARN、Test ID 10 means 超出 → WARN（VIN 不比）、FAIL 不會被蓋成 WARN、在 spec 內照舊 PASS。舊測試改新字串。全套 600 passed、`gui_dut_fields`／`gui_smoke_simple` OK。**實機未驗證。**
- All in Test 還沒動（照之前：ScopeWaveSaver 實機 OK 再移植）。
- 合併到 0.177 時：0.140 的 RSTn 表、0.171 的 Brownout VSTR 表維持「只當參考」，不會讓 case 變 WARN；只有表頭寫「超出 → WARN」的表才算（Reset 觸發、PLP IC、Brownout case、rail 電壓／時序、Test ID 10 各 rail 穩態）。
## 0.176 上電 Rise time 修正：VBUS、GPIO 等 VIN ≥ 90 % 之後才判斷；上電前墊高的 rail 用落差、取最後一次穿越（2026-12-14）

使用者：「Rise on 的數值錯誤，是要修正哪個軟體」「rise time 數值錯誤是什麼原因」。

- 實機報告 `TestID4_Power sequence_PJ2_960GB_A1_20261214_3`（Rail 時序整理）：
  - 數值是本工具 `sequencing.analyze` 在中控電腦算的；All in Test 只負責報告排版，不用改。
  - 原本算法：標稱電壓的 10 %、90 % 各取「第一次」穿越的時間。上電前 rail 不是 0 V（主機 S5 從 M.2 槽倒灌）就會錯：
    - VBUS 約 0.4 V、GPIO 約 0.3 V，比 10 % 門檻（0.33／0.18 V）高 →「一開始就高於門檻」→ Rise 空白、次數 0。示波器 P5 量 VBUS Rise 906 µs。
    - PHYIO 約 0.09 V，貼著 10 % 門檻（0.091 V）→ 雜訊先穿越 → Rise 30.5 ms；PJ2 rail 表「開始 −34 ms、soft-start 38 ms」也跟著錯。
    - BUSPG 0.1 → 0.3 V 慢慢爬，比 0.18 V 早 340 ms → Rise 343.9 ms。
- 改法（同示波器 RISE，只改上電）：
  - t_lo 取 90 % 之前「最後一次」往上穿越 10 % 的時間（`sequencing.last_rise`）。
  - 上電前位準 ≥ 10 % 門檻的一半 → 10／90 % 改用「上電前位準 → 穩態」的落差。該列備註「上電前已有 x V → Rise 用 x→y V 的 10–90 %」。
  - 不變：上電時間（Δt，標稱高門檻穿越）、電壓、下電 Fall；一般從 0 V 上來的 rail 結果跟以前一樣。
- **VBUS、GPIO 等 VIN ≥ 90 % 之後才判斷 Rise**（16:33 使用者：「修改 VBUS、GPIO 的 Rise time 判斷條件，VBUS、GPIO 在 VIN（rail）的 Voltage ≥ 90 % 的條件達成之後，才開始判斷 Rise time」）：
  - 只看 VIN 到 90 %（標稱 3.3 V × 90 % = 2.97 V）那一刻之後的波形；之前的墊高位準、突波都不算。
  - 之後有掉到標稱 10 % 以下（例如被放電到 0）→ 照標稱 10／90 %（VBUS 0.33／2.97 V、GPIO 0.18／1.62 V）。
  - 一直沒掉下去 → 用「VIN 90 % 之後、上升前的最低點 → 穩態」的落差算 10／90 %。
  - 備註「VIN ≥ 90 %（x ms）之後才判斷 Rise」；抓不到就空白並寫原因。
  - 其他 rail 照上面的一般判斷。沒有 VIN 波形就不卡。`sequencing.gated_rise`、`GATE_AFTER_REF`。
- 這份報告的原始波形沒有存（只有圖），要重跑 Test ID 4 才會是新數值。
- 測試：`tests/test_rise_prebias.py`（新，12 項）：
  - 一般判斷：VBUS 0.4 V 墊高 → 0.9 ms、Δt 不變；PHYIO 門檻附近雜訊 → 0.07 ms；BUSPG 慢爬＋掉到 0 → < 1.5 ms；乾淨 rail 跟以前一字不差；下電不動；`last_rise` 基本。
  - VIN 90 %：VBUS 被放電到 0 → 用標稱門檻；VIN 90 % 前的 3 V 突波不算；GPIO 掉到 0 再上；一直沒掉 → 用落差；其他 rail 不卡；沒 VIN 波形不卡。

## 0.175 Test ID 排程列排版同 PLP-MISC-IO-Lite，加 LOOP（2026-12-18）

12-18 使用者貼 PLP-MISC-IO-Lite 的排程列（接續「要統一」）。

- 排程列改成跟 Lite 一樣：淺藍底細框，「Test ID 排程｜輸入｜＋ 加入目前 Test ID｜清除｜LOOP｜▶ 排程開始」，右邊一句說明。0.117 的大字粗框拿掉，按鈕字「▶ 排程開始（ARB＋擷取）」改成 Lite 的「▶ 排程開始」；位置不變（② case 表下面），下面的預估完成時間照舊。
- **LOOP（新）**：整個排程跑幾輪（1～99，預設 1）。例 排程 `10×1, 11×1`、LOOP 2 → 10、11、10、11，每一輪每個 Test ID 各存一份報告；預估完成時間含 LOOP。填錯不開始。原本的「10×3」寫法照用（單一 Test ID 的循環）。
- 測試：`gui_smoke_progress_wiring`（1920×1080 各元件顯示、不重疊、字沒切；LOOP 展開、填錯不開始）。

## 0.174 ⑤ 溫度環境改成跟 PLP-MISC-IO-Lite 一樣的卡片排版；GL840「通道…」（2026-12-18）

12-18 使用者：「可跟 plp+misc io ui 一樣」「多一個channel name」「跟plp-misc IO 同步」「su-221/gl840 可參考PLP+MISC IO UI Lite ui 排版，要統一」。照 PLP-MISC-IO-Lite 0.7.2（`plp_misc_lite/envbar.py`）。

- **排版**：一列三張卡片「溫度條件｜溫箱 SU-221｜溫度記錄 GL840」，標題旁邊是狀態標籤（人工設溫／自動控溫、未連線／已連線／模擬連線／連線失敗）。淺橘底大列、兩張大表格、說明文字都拿掉，⑤ 高度從約 520 px 變約 200 px。本工具多一張「NVMe SMART 溫度」卡（Lite 沒有），樣式相同。
- **GL840「通道…」**：對話框勾要記錄的通道、改名稱、選熱電偶、看目前溫度；名稱重複不給存。卡片上直接顯示各通道溫度，放不下寫「另 N 路」。
  - 通道設定改成跟 Lite、All in Test PLP 健康度**同一份**（20 ch）；以前本工具另存的 10 ch 第一次會搬過去。
  - 「每個 case 記錄」勾選拿掉：GL840 連著就記；跑溫度點流程時沒連會先自動連一次。「安裝 USB 驅動」只在連線失敗時出現。
- **操作同 Lite**：
  - 「🌡 啟動溫箱環溫測試」改名「溫箱自動控溫」（同一個設定）。
  - 沒勾、溫度點有多個 → 每個溫度開始前跳確認窗（人工設溫）；以前是只跑一輪。溫度點預設改 25；存檔是舊預設 0/25/38/50 又沒勾的，自動換成 25 一次（跑法不變）。
  - 實機勾了自動控溫但溫箱沒連、或是模擬連線 → 不開始並寫原因；以前是照跑一輪。
  - 溫度點寫錯或超出 −60～150 °C → 不開始。
- **NVMe SMART 溫度**：「通道…」同一個對話框（沒有熱電偶欄）；卡片顯示最近一次認碟的各組溫度。
- summary.csv、info.json、報告的環境欄不變。
- 測試：`tests/gui_env_card.py`（1920×1080 卡片與對話框真的顯示、不超出、按鈕字沒切；通道改名／重複名稱；舊設定搬移；人工設溫每點確認／取消；實機沒連不開始）、`tests/test_env_4corner.py`、文字裁切檢查加兩個對話框。

## 0.173 PJ2 儲能電容依容量（560／470 µF）；U.2 FBS 改回 27k（VSTR 31.55 V）；對過 PJ2、EQ1 線路圖（2026-12-18）

12-18 使用者上傳 `PJ2-GW3T84P_V4A_0605_Final.pdf`、`EQ1_Circuit_20260717_1_PLP_DCN_EVT.pdf`，對 0.171 的 VSTR 設計值。

- **PJ2 C_STR 依容量**：線路圖 p.1 HV_STORAGE EC1–EC10 共 10 顆，容量表寫 56 µF（4TB、960GB）、47 µF（2TB、480GB、240GB）。以前固定 560 µF，480GB 的設計 hold-up 會多算 19 %（3 A：27.3 → 22.9 ms），C_est 下限也偏高。
  - 容量：④ 手動「容量」欄優先；沒填用最近一次認碟（NVMe）讀到的容量；都沒有用 560 µF，報告寫「容量不明」。
  - 影響：PLP 對比表「PLP 撐住」設計值、「儲能電容估算 C_est」下限、「Brownout VSTR」設計預期最低值與回充估算。U.2 EQ1 不變（C387 一顆 1800 µF）。
  - 擷取時把容量記在 info.json（`plp.dut_cap`、`plp.c_str_uf`），報告重產用同一個值。
- **對過線路圖，工具值一致**：PJ2 FBS R117 300K／R118 12K（VSTR 31.2 V、STRPG ↑ 30.42／↓ 27.95 V）、FBR 150K／39K、FBD 100K／27K、OVP = GND、SS／DLY 10 nF；EQ1 FBR 43K／3K、FBD 39K／3K、C387 1800 µF／35 V、SS／DLY 100 nF（C390／C391）。
- ④ 容量欄的提示文字加上「PJ2 依容量選儲能電容」。
- **U.2 EQ1 FBS 改回 680k／27k**：EVT 線路圖第 16 頁 R247 是 **27K**；12-18 使用者也更正「U2 是上27K」（0.171 用的 30.1k 是同一天先給的值，PLP-MISC-IO-Lite 0.6.0 已改回）。
  - VSTR 標稱 28.43 → **31.55 V**（最差組合 30.52–32.62 V），STRPG ↑／↓ 27.49／26.19 V，冷開機充到 STRPG ↑ 約 233 ms。
  - Hold-up（3 A、1800 µF）約 14–20 → **18–26 ms**（typ 25.6／worst 18.1 ms）；Test ID 12 case 8 說明跟著改。
  - 示波器 C4 標稱、VSTR 刻度、接線說明、PLP 對比表、Brownout VSTR 表都跟著；舊資料重產報告也用新設計值。說明在 `docs/VSTR比對評估.md` 第 3 節。

## 0.172 示波器上的接線訊號名跟著改 VSTR（2026-12-18）

12-18 使用者「要更新UI 接線訊號名」。

- **示波器畫面上的 C4 名稱**：以前只有連線那一刻寫通道名稱（Alias＋Label）。0.170 以前寫的 IBUS 如果還留在 6104B 上（連線時寫失敗、前面板被改過），0.171 開始擷取時不會再改。
  - 現在每次開始擷取都讀回 C4 的名稱。跟這輪接線不一樣 → 改成 VSTR（Test ID 13 是 PWRDIS），log 寫「C4 是「IBUS」→ 改成 VSTR」。
  - 只讀 C4，C1–C3 連線時已經寫好。示範模式不讀。
- **示範用 6104B 實圖**（`assets/placeholder_6104B.png`，示範模式的上下實圖、報告實圖）：C4 從「IBUS 200 mA/div」改成「VSTR 5.00 V/div、−17.0 V」，波形改成 Boost 充電斜坡。
- 檢查：示範模式開 GUI，Test ID 3／4／5／7／10／11／12／13／自訂、三個 Test ID 的接線說明視窗、擷取完的畫面，逐個掃元件文字（含接線圖 Canvas），都沒有 IBUS。

## 0.171 輔 6104B C4 改量 VSTR（Test ID 13 換 PWRDIS），不再量 IBUS；Brownout 加 VSTR 最低值、回復時間（2026-12-18）

12-18 使用者「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」「12根訊號 IBUS 改為VSTR or pwrdis」「然後評估VSTR 在各項目能比對哪些參考資訊」。

- **通道**：輔 6104B C1 VIN、C2 VBUS、C3 BUSPG、**C4 VSTR**（PLP 儲能電壓，電壓探棒、單位 V）。只有 Test ID 13 換成 PWRDIS，跑完名稱改回 VSTR。
  - C4 常開：開始擷取時關著就打開，跑完不關（以前 IBUS 平常關閉、Test ID 4／5／13 才打開、跑完關回去）。
  - C4 刻度：開始時看不到 26–33 V（約 28–31 V）→ 自動設 5 V/div、Offset −17 V（畫面 −3～37 V）；看得到就不動。Test ID 13 PWRDIS 看不清楚 0–High → 1 V/div。Test ID 7 空載校正（C4 探棒改夾 ripple board J5）不動。
  - VSTR 標稱：U.2 EQ1 28.43 V（SGM41664 FBS 680k／30.1k，最差組合 27.50–29.39 V）、M.2 PJ2 31.2 V，依 VIN 自動選。
- **IBUS 拿掉**：通道名稱、單位 A、Auto scale、示範模式、接線圖、說明都改成 VSTR。**舊資料有 IBUS 照樣打得開**（排序、單位 A、電流列照舊）。
- **PLP 設計 hold-up 的負載改用 N6705 讀**：ARB 跑的時候每 0.2 s 讀 N6705 VIN 通道 V／I，取 VIN 開始掉之前那個準位的電流中位數 × 輔 VIN。讀不到（VIN 在準位太短、沒連線、讀到零點）→ 報告寫原因、不算設計值。
- **U.2 hold-up 改正**：舊的是 27k（VSTR 31.6 V、約 18–26 ms）→ 28.43 V、3 A 約 **14–20 ms**（1800 µF）。All in Test 不動，本工具算 EQ1 時把 FBS 下電阻蓋成 30.1k。
- **PLP 實測／spec 對比表加 VSTR**：斷電前 VSTR 對設計範圍（低於 STRPG ↑ 標 ⚠ 沒充滿）、PLP 放完那一刻的 VSTR、儲能電容估算 C_est 對 C_STR −20 %、冷開機 VSTR 充到 STRPG ↑ 的時間對設計估算。
- **Test ID 12 Brownout（Test ID 11 也算）**：新表「Brownout VSTR：放電最低值／回復時間」——放電最低值對設計預期（N6705 負載 × PLP 供電時間）、回復時間（VIN 回到 90 % → VSTR 回到 dip 前 − 2 %）對 Boost 回充估算、回充平均電流 = C_STR × dV/dt。結果總表主要實測多「VSTR 最低／回復」。
- 合併波形圖：VSTR 放下面小圖（自己的電壓軸），上面 rail 的刻度不變。波形完整檢查不判 VSTR（充放電本來就慢）。
- 評估文件：[docs/VSTR比對評估.md](docs/VSTR比對評估.md)（每個 Test ID 能比什麼、設計參考值、3 個設計疑點）。
- 驗證：Linux Xvfb 1920×1080 示範模式；`tests/test_vstr_c4.py` 等。**實機（6104B C4 換電壓探棒後的 V/div 讀寫、N6705 ARB 中 MEAS:CURR?）未驗證。**

## 0.170 Test ID 7：標準頻點加 50K、55K、58K、62K、65K（2026-12-18）

12-18 使用者「再把47K之後加入50/55/58/62/65 Khz test case」。47K 的 VIN 注入是 66 mVpp（PASS），68K 是 50 mVpp（ERROR），60 mVpp 的分界在中間，加密來找。

- 標準頻點 30 → 35 個。新頻點編號 30–34，排在 47K 後面跑；原本 00–29 的編號不變（跟 All in Test 一樣）。
- 電腦上存的是舊的標準頻點 → 開工具時自動換成新的；自己改過的頻點不動。
- 報告照頻率排，50K–65K 接在 47K 後面。
- 每點跑 300 秒 Workload 時，一輪從約 2 小時 50 分變成約 3 小時 20 分。

## 0.169 Test ID 7：每個頻點先認碟，碟正常才打 noise（2026-12-18）

12-18 使用者「進行每個test case 前正常認碟後，才開始noise on 這樣才有意義」。以前只在上一個頻點結束時認碟，而且「認到就好」：降速、SMART 警告、重開主機後還認不到，都會照打下一個頻點。

- 打 noise 前主機開著 rescan 一次。正常 = 認到碟、link 沒降速／降寬、SMART 沒有警告（開跑前就有的非溫度警告不算）。
- 不正常 → 先不打：
  - 過熱 → 等降溫，最多 300 秒（工具預設，非規範值）。
  - 測試主機斷線 → 等連回，最多等「最多等」那個秒數。
  - 掉碟、降速 → link reset；還是不正常，④ 選「記 FAIL、繼續下一個」的話用 PWR_SW 重開主機，最多 2 次。選「停止（留現場）」就不重開。
- 救不回來 → 這個頻點不打，整輪停止、留現場，報告結論會寫。
- 報告總表多一欄「打 noise 前認碟」；救回後才打的會標出來。舊資料用上一個頻點結束時那次認碟（隔約 1 秒），並註明。

## 0.168 Test ID 7：VIN／VBUS 跑出示波器畫面 → 自己調回來（2026-12-18）

12-18 測試中兩件事接在一起，33K 起 Workload 的 VBUS 連續沒量到：

1. 開始時 VBUS 擺太高（畫面下緣 3.00 V），1K 就碰到邊緣 → 工具放寬成 200 mV/div、Offset −3.534 V（正常）。
2. 33K 的 Idle 和 Workload 之間，V/div 變回 100（工具 log 沒有這個動作，推測是旋鈕）→ 畫面下緣變 3.134 V，Workload 時 VBUS 整條在畫面外。工具只寫警告、沒有處理。

- 每次擷取後讀示波器現在的 V/div、Offset。跑出畫面：被改過 → 調回原來的位置；沒被改過 → 照舊放寬一檔。
- 使用者自己移、波形還在畫面內 → 不動。
- 開跑前要裝得下的範圍，低邊從 0.925 倍改 0.89 倍（實測 VBUS 最低 2.964 V），100 mV/div 一開始就擺得下。
- 跑出畫面的那一次還是 N/A，下一張開始恢復。

## 0.167 Test ID 7：報告加「Workload 條件／設定」和「每頻點效能」（2026-12-18）

12-18 使用者「報告會記錄每頻點 效能」「Workload 條件/設定，也要加入報告說明」。

- 新表「Workload 條件／設定」：fio 指令、block size、QD、範圍、開跑前先寫 40 GiB、每頻點秒數、noise 蓋住的時間、效能怎麼算、比較基準。數值從實際下的指令拆出來；舊資料沒存指令 → 用當輪設定還原並註明。
- 新表「每頻點 Workload 效能」：一個頻點一列，各輪 MB/s 並排，加平均、最低、比沒打 noise 差多少、延遲、碟溫、哪一輪過熱。
- 首頁：「測試說明」加 Workload 流程和注意事項；結果表「關鍵實測」加每頻點 MB/s。
- 修正：Workload 是讀的時候，「Seq Read」表整張 N/A、每個 case 段只寫「fio JSON…」沒有數字 → 改成讀的數字。
- 修正：降幅改跟「開跑前沒打 noise」比。以前跟 Initial 比，12-18 的 Initial 過熱降速（8813 MB/s），衰減 4.4 % 會被寫成 +10.8 %。
- 已經跑完的資料重新匯出 HTML 就有，不用重測。

## 0.166 Test ID 7：碟自己在忙時先等它閒下來，再打 noise（2026-12-18）

12-18 整晚 147 次裡有 23 次，沒跑 fio 時 VIN 平均只有 3.21 V（平常 3.33 V）。大約每 9 個頻點（51 分鐘）出現一次，忙的時間超過 40 秒，是碟自己在做背景工作（推測，FW 沒確認）。工具把這個壓降當成「超出 −5 %」，T3AFG 減半 → 注入不足、1.5K–47K 偶爾誤判 ERROR。

- 打 noise 前先量 VIN：比 Idle 基準低超過 60 mV → 等碟忙完，最多 60 秒（工具預設，非規範值）。
- 60 秒還在忙 → 照打，補償的低邊放寬到 −10 %（同 0.165 的 Workload），備註寫「Idle 時碟自己在忙」。
- 高邊照舊 +5 % 就停。

## 0.165 Test ID 7：Workload 時 VIN 低於 −5 % 只警告，−10 % 才停（2026-12-17）

全速讀時 DUT VIN 平均 3.140 V，離 −5 %（3.135 V）只差 5 mV，overnight 可能半夜自己停（12-17 使用者同意放寬）。

- 只放寬 Workload 的低邊：−5～−10 % 寫警告、記在備註和報告結論；低於 −10 %（2.97 V）才停。
- Idle、補償、所有高邊照舊 ±5 % 就停。

## 0.164 Test ID 7：Seq Read 128K 全速、每點 300 秒；掉碟即時同步到上方（2026-12-17）

12-17 使用者「用seq 128K read 極速測noise on 5分鐘」「Disk lose 上方資訊沒跟著同步更新」「要同步」。

- 新欄位「Workload 種類」預設 R：Seq Read 128K QD64 全速；W = 以前的 Seq Write 128K QD32。
- 新欄位「每頻點 Workload 秒數」預設 300：noise 一直開著，Workload 跑滿才查 link、停 fio、關 noise。空白 = 以前的做法（約 35 秒）。
- 讀之前先寫 40 GB（約 30 秒，只在開跑前一次），之後只讀這一段。沒寫過的區域 SSD 直接回 0、不讀 NAND，速度和耗電都不是真的。一樣有系統碟保護。
- 測試中每 3 秒看一次碟（只讀 sysfs，不 rescan）：裝置不見、link x63／Unknown、控制器不是 live、容量變 0 → 上方橫幅馬上變紅、log 寫時間；回來就換回綠色。Workload 中掉碟 → 不等滿秒數，直接進認碟判定。

## 0.163 Test ID 7：rail 平均跳掉 → 警告、這次 N/A（2026-12-17）

12-17 實機：8208HD C1 CORE 跑到一半從 0.745 V 變 0.081 V，V/div 沒變、碟照常寫入，是探棒問題。波形看起來正常，0.160 的檢查抓不到。

- 每張 rail 的平均跟開跑前的基準差一半以上 → log 警告、這一路這次 N/A，備註寫明，不影響 PASS／FAIL。
- VIN 不在這裡判，照舊用 ±5 % 保護。

## 0.162 Test ID 7：時基隨頻率縮小，看得到單一週期（2026-12-17）

12-17 使用者「要把時間軸再調小 頻率越高越密不好確認」。1 ms/div 在 10 kHz 以上會擠成一條帶子；0.159 的 Zoom 截圖實機沒有展開，拿掉。

- 每個頻點 Idle、Workload 各多抓一張小時基：輔 6104B 的 T/div 自動選到畫面有 5–12 個週期（1K = 500 µs/div、10K = 50 µs/div、1M = 500 ns/div、20M = 50 ns/div）。
- 1 MHz 以上，取樣率暫時拉到 1 GS/s（50 MS/s 在 20 MHz 一個週期只有 2.5 點）。
- 示波器停在這張，下一次擷取前才還原時基、Delay、取樣率、FFT 顯示。log 另寫這張的 P4–P8。
- FFT、有／無 noise 比對仍用「時基 ms/div」那張，跟以前一樣。
- 報告每個頻點加這兩張圖。抓不到只提醒，不影響測試。

## 0.161 Test ID 7：Workload 也有「沒打 noise」的基準（2026-12-17）

12-17 使用者「workload也要有無noise on ，才可比對」。以前 Workload 段是跟「Idle、沒打 noise」比，分不出是寫入還是 noise 造成的。

- 開跑前多抓一組：跑 Workload、不打 noise，3 次平均，存「原始FFT_Workload」，並記寫入速度。每輪測試多約 1 分鐘，只抓一次。
- 每個頻點 Idle 比 Idle、Workload 比 Workload（FFT 增量）。
- 報告新增「有／無 noise 比對」表：VIN 平均／最低／Vp-p、各 rail Vp-p、寫入 MB/s，格子寫「無 noise → 有 noise」。只記錄，不判定。
- 沒有測試主機或 fio 起不來 → Workload 段比對 N/A。

## 0.160 6104B Mean 量不到；無效波形不再算成 0 mV（2026-12-17）

- 12-17 使用者「6104 mean 卻量不到」：輔 1 ms/div、Delay −84 ms 時，觸發點在第 −79 格，Mean 的量測範圍跟著跑到畫面外。改成觸發點不在畫面內 → 量整個畫面；Test ID 7 一律量整個畫面。
- 示波器回整段同一個值（無效）的通道，這次寫 N/A，不列入 Vpp／FFT／原始 FFT。以前 CORE 會被寫成 0 mV。
- 波形刻度在沒人改 V/div 的情況下差 10／100 倍 → log 提醒檢查那支探棒（12-17 實機：8208HD C1 CORE 742 mV 變成 74 mV）。

## 0.159 Test ID 7：VIN／VBUS 波形放大、頻率顯示在示波器 P7／P8（2026-12-17）

以前 VIN、VBUS 是 1 V/div，120 mVpp ripple 只有 0.12 格。

- 新欄位「VIN／VBUS mV/div」預設 100：兩路錯開 2.5 格，裝得下 3.05–3.42 V（Workload 最低到 Idle 最高）。示波器上已經調成同一個值、範圍也裝得下 → 不動。波形碰到畫面邊緣 → 下一張自動放寬一檔。跑完還原。空白 = 不動。
- 新欄位「時基 ms/div」預設 1（兩台；以前固定 2）：取樣率 50 → 100 MS/s。空白 = 2。
- 6104B P4／P5（原本 Rise）、P6（原本 VIN→VBUS Δt）改成 VIN／VBUS／BUSPG Vp-p（整體，含底噪）；只有 Test ID 7 改，其他 Test ID 照舊。
- 6104B P7 = VIN Frequency、P8 = VBUS Frequency；每張 log 寫示波器值和 PC 值，存 info.json。PC 的 Frequency 加 ±22 % 遲滯（沒有遲滯時，1 kHz ripple 會被底噪算成 417 kHz）。
- 每個頻點多存一張「VIN_VBUS放大」實圖：6104B Zoom 展開約 5 個週期。
- 示波器的 Frequency 在小 ripple（高頻注入不到、Workload）會受底噪影響，只記錄、不判定。

## 0.158 認碟：節點還在、PCIe 讀不到 → 判掉碟；Test ID 7 記錄 Workload 時的 VIN（2026-12-17）

12-17 實機：ripple board 供電跑 Workload，沒打 ripple 碟就掉了，`/dev/nvme0n1` 還在，link 讀回「Unknown x63」，**工具判成 PASS**。

- `nvmecheck.judge`（所有 Test ID 共用）：link 寬度 > x32、速度 Unknown，或之前讀得到 link、現在 link 和容量都空白 → 一律判「掉盤」（只有 link 偶爾讀不到不算），照原流程 link reset／重開主機。
- Test ID 7 每段（Idle／Workload）在 log 和 info.json 記 DUT VIN 平均、最低、最高。

## 0.157 Test ID 7 報告文字修正（2026-12-17）

- 「注入」寫 T3AFG 實際輸出（不再一律 120 mVpp）；「VIN 實測」「關鍵實測」改用注入頻率成分，整體 Vpp（含底噪）放括號。
- 結論補兩句：哪些頻點 VIN 注入不到目標、Workload 有沒有跑；有這些情況時結論框用提醒色。
- 測試目的改成 Noise on VIN 的說明；T3AFG 列為「訊號產生器」；N6705 沒輸出時照實寫。

## 0.156 Test ID 7：自動補償加「打到最大」，失真只記錄（2026-12-17）

使用者 12-17：「Ripple board 硬體不動，之前在其他 M.2 案子有打過 160 mV each freq」「先試最大打到多少」。

- 「自動補償」填 **2**：每個頻點一直加大 T3AFG，到 VIN 峰值碰到 3.3 V ±5 % 或 T3AFG 2 Vpp 為止，記錄 VIN 注入成分、整體 Vpp、失真；不跟 120 mVpp 比，不會因注入量判 ERROR。
- 填 1（預設）照舊補到目標；0.155 的「失真 > 10 % 就停」拿掉，改成只在說明寫失真多少。
- 接近 ±5 % 時按剩餘空間縮小每一級，過程中不超出。

## 0.155 Test ID 7：高頻衰減改用「自動補償 Vpp」，DUT 不用拔（2026-12-17）

使用者 12-17：「用補償電壓方式修改」「之前高頻會衰減 也是補償vp-p」。

- 新參數「**振幅自動補償**（1 開／0 關）」，預設開；只有 VIN 供電＝2（ripple board）才有作用。
- 每個頻點：T3AFG 輸出 → 量 6104B C1 VIN 的注入成分 → 按比例調 T3AFG → 再量，補到目標 ±3 % 才正式擷取。每級最多加大 1.6 倍，上限 2 Vpp；跑多輪時從上一輪補好的振幅開始。
- 停在前一級的條件：VIN 峰值超出標稱 ±5 %、2／3 次諧波合計 > 10 %（ripple board 拉不動 DUT 電容，工具預設值）、T3AFG 到上限。沒補到 120 mVpp 會寫原因和實際值；低於目標 0.5 倍照舊判測試環境 ERROR，不算 DUT FAIL。
- 0.154 的空載校正保留但**預設不用**（「空載校正起點」空白）；填了起點的頻點用校正值、不補償。
- 測試：`tests/test_noise7.py` 多 4 個，示範模式那個 GUI 測試一起驗。

## 0.154 Test ID 7：22 kHz 以上改用「空載校正」，注入到位改看 FFT 成分（2026-12-17）

使用者 12-17：「照你建議」（22 kHz 以上先拔開 DUT 校正 120 mVpp，再接回 DUT 測，VIN 實測只記錄）。

- **原因（實測＋線路圖）**：ripple board J5 的線電感和 DUT 輸入電容形成 LC 低通，約 18 kHz 起掉；22K 加大 T3AFG 到 0.38 Vpp，VIN 只有 100 mVpp 而且開始失真。假設 DUT 電容 100 µF，100 kHz 要 120 mVpp 約需 3.8 A 峰值，接著 DUT 不可能打到。
- 新參數「**空載校正**（0 測試／1 拔 DUT 校正）」、「**空載校正起點**」（空白＝不用；0.155 起預設空白）。只有 VIN 供電＝2（ripple board）才有作用。
- **校正（填 1）**：關主機 → 關 ripple board → 從 J5 拔開 DUT 的線 → 6104B C4／GND 夾 J5 → 開始。每個頻點量 C4 注入成分，自動把 ripple out 調到 120 mVpp ±5 %，存 `%APPDATA%\scope_wave_saver\id7_ripple_board_cal.json`。這一輪不認碟、結果寫 N/A（不是測試結果），跑完自動關 ripple board。
- **正式測試（填 0）**：起點以下照舊以 DUT VIN 實測 120 mVpp 為準；起點（含）以上打校正過的振幅，VIN 注入成分只記錄，不會因為量少判 ERROR。
- **保護**：沒有校正值不開始；校正時發現 DUT 還接著（20–200 kHz 增益 < 0.35）、C4 不是 3.3 V → 停止；T3AFG 上限 0.8 Vpp（全部疊上去 VIN 仍在 +5 % 內）。
- **注入到位判定**（所有供電方式）：改看 VIN 在注入頻率的成分，不再用整體 Vpp。原本底噪 30–50 mVpp 也算進去，22K 實際只有 38 mVpp 卻判到位。All in Test 還是舊算法，要另外更新。
- ripple board 供電時，參數下面的說明拿掉「> 150 kHz 才用 T3AFG、要串隔直電容」的舊句子。
- 測試：`tests/test_noise7.py` 多 7 個、`tests/gui_tid7_noise.py` 多 1 個（示範模式：沒校正不准跑 → 校正 → 測試）。

## 0.153 Test ID 7：新增「AC ripple board 單獨供 VIN」（2026-12-17）

使用者 12-17：「接下來測ripple out 至vin」「ripple board 是self power supply」。N6754A 正弦只到 10 kHz → 10 kHz 以上改由 ripple board 供電＋T3AFG。

- 新參數「VIN 供電（1 N6705／2 ripple board）」，預設 1；2 只限 M.2（3.3 V）。
- 選 2：開始先關 N6705 ② 通道 → ripple board relay 吸合供 DUT，**整輪不放開**；每個頻點只開關 T3AFG，1 kHz–20 MHz 全由 T3AFG 打。結束後 relay 保持吸合（DUT 繼續有電）。
- 重開主機時用 relay 讓 DUT 斷電 → 停 → 上電。
- 保護：N6705 沒連線、relay CH 填 0 → 不開始；VIN 平均超出 3.3 V ±5 %、或量不到 VIN → 停止。
- 「注入增益」：12-17 空載 1K 量到約 0.49，其他頻率要實測。
- 測試：`tests/test_noise7.py` 多 4 個。**未實機**；All in Test 還沒有這個模式。

## 0.152 Test ID 7：M.2 VIN 改由 N6705 外供，流程跟 U.2 一樣（2026-12-17）

使用者 12-17：「改為外供6705 跟u2 一樣」（取消 0.149「M2 一律主版供電」）。同 All in Test 0.339，**兩邊要一起更新**。

- **原因（實測）**：ripple board 輸出自帶約 3.3 V DC（CH2 吸合空載 3.294 V、1K 58 mVpp），接到主機板供的 VIN 等於兩路電源並聯，VIN 上 1K 只剩約 5 mVpp。
- **M.2**：開始時 N6705 ② 輸出通道供 3.3 V DC、整輪不關；≤ 150 kHz N6705 ARB 正弦、150 kHz–20 MHz T3AFG，兩段都 **120 mVpp**。轉接板要切到外部供電。
- **> 150 kHz 仍有問題**：T3AFG 經 ripple board 一樣會跟 N6705 並聯；要先串隔直電容（log、接線說明都會提醒）。只跑 ≤ 150 kHz 時 ripple board 不要接 VIN。
- 修正：有注入但量不到 VIN（6104B C1 關掉）→ 判 ERROR（以前會判 PASS）。
- **12-17 實機試跑**（PJ2 480GB、Initial／1K／10K／150K）：認不到碟 → 自動重開主機後 OK；6104B 取樣率 50 MS/s；VIN 注入成分 1K 約 113 mVpp、10K 約 69 mVpp；**N6754A 正弦上限 10 kHz**，150K 儀器拒絕（-222）。
- 試跑後再修：N6705 打不出的頻率 → 這點 N/A、繼續下一個（原本整輪停掉）；停正弦後等 0.3 s 再改電壓、查 +308 重試；8208HD FFT 偶發空波形／整段飽和（GPIO 讀成 8 V）→ 重讀一次，還是壞只有這次改用本機 FFT。

## 0.151 Test ID 7 實機修正：FFT 疊圖後 Zoom 還原、6104B 取樣率不足（2026-12-17）

12-17 實機第一輪（PJ2 480GB，跑到第 5 次停止）看到的問題：

- **示波器 FFT 讀回只剩一小段**：疊圖把 FFT Zoom 到注入頻率 ±20 % 後沒還原，下一個頻點 `WAVEFORM?` 只回 Zoom 後那一段 → VBUS／BUSPG／DDRVPP「頻譜點數不足」、其他路讀不到注入頻率。改成設定後與每次疊圖截完都還原全頻（All in Test `u2core/id7fft.zoom_reset`，**All in Test 要一起更新**）；另外讀回不到 1/4 取樣頻寬 → 不採用，改用本機 FFT 並寫原因。
- **6104B 取樣率只有 1 MS/s**（記憶體 20 kS），500 kHz 以上的 VIN 看不到。開始時兩台記憶體深度不到 1 M 點就加大到 1 M（2 ms/div → 50 MS/s），讀回確認、跑完還原；log 寫每台實際取樣率，不足最高注入頻率 2 倍會警告。
- 未改：VIN 注入量只有 37–41 mVpp（目標 120）是注入路徑的問題，先查接線／ripple board 增益。
- 測試：`tests/test_noise7.py` 多 4 個。**未實機**：Zoom 還原指令（HorZoom／HorPos）與記憶體深度要在機台上確認。

## 0.150 Test ID 7：示波器開 FFT（F1–F8）、打 noise 前先抓原始 FFT，跟 All in Test 同步（2026-12-17）

使用者 12-17：「Scopewave 同步 all in test」（前一題：TID7 測試示波器會不會開 FFT）。

- **示波器 FFT**：開始時兩台數學通道設成 FFT(通道)、讀回確認（指令共用 All in Test `u2core/id7fft`）——8208HD 8 路（CORE…RSTn）、6104B 3 路（VIN、VBUS、BUSPG）。畫面看得到頻譜，注入頻率處振幅以示波器讀回為主，本機 FFT 對照。每段（Idle／Workload）多存兩台 FFT 疊圖（`…_A_FFT.png`／`…_B_FFT.png`）。P 量測功率用的 F（Product）有空位就避開；跑完或停止都還原原本的 F 設定。
- **新參數「FFT（1 示波器 F1–F8／0 本機）」**：預設 1；填 0 = 同 0.149 只用本機 FFT。
- **原始 FFT**：第一個頻點前（T3AFG、ripple board OFF、沒跑 Workload）連抓 3 次平均（共用 `u2core/id7base`），存 run 資料夾 `原始FFT/`；每個頻點 Idle／Workload 跟它比增量 dB，明細 `ID07_FFT_compare.csv`。取代原本用 Case 00 當基準，頻率沒填 Initial 也有基準。只記錄不判定。
- 某一路示波器 FFT 讀不到 → 那一路之後改用本機 FFT（log 寫原因），不重複等逾時；衰減與比對都不混用兩種 FFT。
- HTML 報告版面不變：原本的 FFT 表多了示波器讀值。**每個 case 段多放示波器 FFT 疊圖**（Idle／Workload × 主／輔；使用者 12-17 同意「加入」，同 All in Test）；內嵌前壓成 JPEG（寬 ≤ 1280），原圖照存。判定 N/A 的 case 照共用報告規則不放圖。中控的 All in Test 要更新到有 `u2core/id7base.py` 的版本，太舊 → 比對 N/A 並寫 log。
- 測試：`tests/test_noise7.py` 多 4 個、`tests/gui_tid7_noise.py` 示範模式跑完整流程。**未實機**：要確認每個頻點多花的時間、F 槽位還原。

## 0.149 Test ID 7：M.2 一律主機板供電、流程跟 All in Test 統一；PS_ON# 只用在 SPOR（2026-12-17）

使用者 12-17：「M2 一律主版供電，其他流程統一」「都用 PWRSW 正常開關機」「PSON 只用在 SPOR（FW 穩定後）」「Read me：pson 只用在 SPoR，其他 TId 都用正常開關機 PWRSW」。

- **M.2 一律主機板供電**：拿掉 0.146 的「VIN 供電」參數（不給選）。M.2（VIN < 6 V）→ 主機板供電（N6705 ② 輸出通道開始時關掉、整輪不輸出）；U.2 → N6705 ② 輸出通道整輪供 DC，≤ 150 kHz 由 N6705 ARB 疊正弦（注入來源同 All in Test `vinsv.id7_source`）。舊設定檔留下的值不讀、不擋。參數下面橘字、接線說明、接線圖第 6 步都寫「M.2 DUT VIN 一律由主機板供電」。
- **流程跟 All in Test（0.334）統一**：每個頻點 **噪訊中** 主機開著 rescan 認碟只看（link、SMART；不 link reset、不重開、勾「掉盤時停止」也不停——注入還沒關）→ 停 fio → 關注入（T3AFG OFF → 0.5 s → AC ripple board OFF）→ **注入關掉後** 主機開著再 rescan：認不到 → link reset（Secondary Bus Reset）再認 → 還是認不到 → 照 ④「認不到時」：PWR_SW 重開主機（OS 關機 → PWR_SW 開機）跑下一個頻點／停止。`capture._nvme_collect(gate=False)` = 只看。
- **判定**：噪訊中 link 掉／降速 = FAIL（照舊）；**注入關掉後要 link reset 或重開主機才認到 = FAIL**（`noise7.cycle_verdict`，同 All in Test「上下電認碟」那欄；重開只為了下一個頻點）；總判 `vinsv.id7_merge_verdict`。報告每個 case 段多一列「注入關掉後認碟」，info.json 多 `nvme_after`；case 表、summary.csv 的 NVMe 欄、SMART 溫度照「噪訊中」那次。
- **PS_ON# 只用在 SPOR**：本工具 0.115 起就不切 PS_ON#；這版把字面寫清楚——④ 繼電器旁標「（CH1 = PS_ON# COM–NC，只給 SPOR）」、PWR_SW 通道提示、接線說明第 5 步、`_reboot_rescan`／`_no_hotplug` 說明改寫 PWR_SW。開機前仍會讀回 PS_ON#（`pson_check`），不是開機狀態才改回（保護，不是開關機）。README 開頭加這條規則。
- 測試：`tests/test_noise7.py` 多 7 個（噪訊中只看不救不停、關注入後自己回來 PASS、link reset 才回來 FAIL、PWR_SW 重開才回來 FAIL、噪訊中掉／關注入後回來總判 FAIL、沒認碟 N/A、run_case 順序）、改 3 個（舊「VIN 供電」不讀、注入來源同 All in Test、接線第 6 步寫主機板供電），`tests/gui_tid7_noise.py`（1920×1080：說明寫「一律由主機板供電」、「VIN 供電」欄不見、舊值不擋）。

## 0.148 拿掉 0.147 的繼電器 CH3 切 VIN 來源（2026-12-16）

使用者 12-16 22:17：「這刪除好了」「Relay Ch3 不用控制」→ 整個 0.147（PR #141）還原，程式完全不碰繼電器 CH3：沒有「VIN 來源 relay CH」參數、開始前不讀回／不切 CH3、④ 旁邊不標、接線圖不畫 CH3。
Test ID 7 回到 0.146：M.2 VIN 由主機板供電（轉接板自己切，N6705 開始時關掉、整輪不輸出），U.2 由 N6705 CH1 供電；AC ripple board（CH2）照舊。程式碼跟 0.146（PR #140 merge 後）完全一樣。

## 0.146 Test ID 7：M.2 VIN 由主機板供電（N6705 不輸出）；治具名稱改「AC ripple board」（2026-12-16）

使用者 12-16：「Test id 7 vin 一樣是 6705 ch1 給電，t3ag 透過 ac ripple board 接 vin」、「驗證 m2 時，還是 vin 要來自主機板」。

- **新參數「VIN 供電」**（預設「自動」）：**M.2（VIN < 6 V）→ 主機板供電**——開始時把 N6705 ② 輸出通道關掉（ABOR ＋ OUTP OFF），整輪不輸出、不記結束電壓；重開主機不動 N6705（`_dut_cycle_fn` 回 None）、結束不回標稱（`_end_nominal` 空）、`_arb_safe` 只關輸出。**U.2 → N6705 ② 輸出通道（CH1）** 整輪供 DC（跟 0.144 一樣）。可填 主機板／0、CH1／1、CH3／3 指定；看不懂 → 不開始、寫原因。
- 主機板供電時 N6705 沒接 DUT → U.2 ≤ 150 kHz 原本 N6705 ARB 打的頻點改由 T3AFG 打同樣振幅（`noise7.source`）。
- **治具名稱統一「AC ripple board」**：T3AFG CH1 → AC ripple board（AC 耦合）→ DUT VIN；relay CH2 控制的就是這塊板（參數「AC ripple board relay CH」「ripple board ↔ T3AFG 間隔」，順序同 0.144）。接線圖 T3AFG 方塊的治具寫「AC ripple board」、目標寫「M.2 VIN（主機板 3.3 V）」；N6705 方塊 M.2 寫「VIN 由主機板供電，N6705 輸出 OFF」；接線說明第 1 步改成轉接板切主機板供電。
- 參數下面橘字、報告每個 case 段多「VIN 供電」（主機板供電／N6705 CHx DC）；注入那一行改寫「經 AC ripple board 疊到 VIN」，主機板供電寫「VIN 由主機板供電、N6705 不輸出」（頻段、振幅照 All in Test 同一組數字）。
- PWR_SW 自動救主機（主機斷電時 DUT 先斷電，`_dut_zero_now`）：主機板供電 → 不把 N6705 設 0 V ON（不跟主機板搶）；**U.2 N6705 供電 → 救完下一個頻點開始前看 N6705 是不是還在 VIN，不是就補回 DC、等 3 s 再注入**（以前救過一次之後的頻點 DUT 都沒電）。
- 「VIN 供電」填了看不懂的值（例 CH2）→ 按開始時擋下、寫原因。
- 操作手冊：接線表（T3AFG → AC ripple board、Test ID 7 的 VIN、AC ripple board 開關）、Test ID 7 段（VIN 供電）、新圖 4e Test ID 7 M.2 接線圖（`docs/img/19_TestID7_接線圖.png`）、PDF 重產。
- 測試：`tests/test_noise7.py` 多 9 個（自動／指定／U.2 主機板低頻改 T3AFG／注入說明那一行／run_begin 主機板只送 OUTP OFF、不設結束電壓、重開與結束不碰 N6705／救主機不設 0 V／U.2 N6705 ON、救主機後補回 VIN／接線圖）、`tests/gui_tid7_noise.py`（1920×1080：M.2 說明寫主機板供電、U.2 寫 N6705 CH → DUT VIN、「VIN 供電」欄顯示、看不懂的值擋下）。

## 0.145 Test ID 3 兩條觸發線都用：Ramp up 主 RSTn ↑ → 輔 EXT、Ramp down 輔 VIN ↓ 3.0 V → 主 EXT；慢時基強制擷取等收完（2026-12-16）

使用者：「主輔示波器都有觸發線 所有 test id 確認這個功能都能正常」「Test id 3 兩條觸發線需確認」

- **12-16 實機 Test ID 3（PJ2，52 case × 5 輪，跑到第 106 次）確認**：主 → 輔那條（8208HD AUX OUT → 6104B EXT）每次主觸發輔都跟著觸發（上電 50／50、下電 47／47，輔觸發 Y）；但 **反向那條（6104B AUX OUT → 8208HD EXT）Test ID 3 以前沒用到**，Ramp down 一律等主 RSTn ↓——前一個 Ramp up DUT 沒起來（t1 ≥ 990 ms 掉盤）時 RSTn 沒有下降沿，主等不到（#96、#98 ARB 重跑 3 次都沒觸發），慢時基強制擷取又只等 3 s（5 s/div、觸發點第 1.5 格，觸發後要收 42 s）→ 判「強制擷取也沒完成」、整次沒存波形（#8、#10、#96、#98、#99 共 5 次）。
- **Test ID 3 Ramp down 改輔 VIN ↓ 觸發**（實機；同 Test ID 4 Power Off）：輔 6104B C1 VIN ↓ 3.0 V（U.2 同比例 10.9 V）→ 輔 AUX OUT ──BNC── 主 8208HD EXT，兩台同一瞬間觸發。VIN 一定會掉，DUT 有沒有起來都抓得到。
  - 時基（新 `ramp_down_vin_timebase`）：觸發點靠左（0.5 格刻度、至少第 1 格），觸發前包住 VIN 穩態 0.8 格 ＋ ramp 開始那段（1.3 × 9 % t1），觸發後包住剩下的 ramp ＋ PLP 撐住 ＋ RSTn ↓ 後 VBUS 放電（1.3 倍，PLP／VBUS 照前幾次量到的學）；主時基跟輔一樣（時間格對齊）。輔 P Mean 量 VIN 開始掉之前那段。
  - 分析：PLP 撐住時間、RSTn ↓ 後 VBUS 放電改以主 RSTn 掉下去的時間為 0 量（同 Test ID 4 Power Off）；畫面內 RSTn 沒掉（DUT 沒起來）→ 只量 fall time，log 寫原因。
  - 反向那條線沒接（主沒收到輔 AUX OUT）→ 第一個 Ramp down 主強制擷取、log 提示，之後的 Ramp down 照舊主 RSTn ↓（時基、分析都舊做法）；兩台各自觸發的那次不學 PLP／VBUS 放電。
  - **Ramp up 照舊**主 RSTn ↑ → 主 AUX OUT → 輔 EXT（RSTn 是上電要看的事件，觸發點第 7.5 格、前面整段 ramp）。
  - 整輪結束主觸發改回 ③ 設定（同 Test ID 4）；Ramp up／down 交錯時每次 arm 前輔觸發在 EX10 ↔ VIN ↓ 之間切換。
- **強制擷取（所有 Test ID）**：主 FRTR 後等「觸發後那段收完」（觸發後時間 × 1.3 ＋ 5 s，以前固定 3 s）；輔也一樣（主 FRTR → AUX OUT → 輔 EXT），沒觸發再強制擷取輔時也等收完。慢時基的 Ramp up DUT 沒起來（RSTn 不會升）時強制擷取的波形現在存得下來。
- 接線圖／接線說明：反向那條 BNC 改寫「Test ID 3／4／5／11／12」，Test ID 3 的接線圖也畫出這條線。
- P Mean Gate：0.138 起比對用的 key 多了主時基（第 4 欄），開跑設的上電 Gate 還是 3 欄 → 第一個 case 一定重送一次 Gate（`test_short_up_no_change` 從 0.138 起一直失敗）→ 改成 4 欄。
- 示範模式（SimBus 沒有 EXT）照舊主 RSTn ↓。
- 測試：`tests/test_tid3_dual_trig.py`（Ramp down 走反向線、U.2 準位、示範／線沒接照舊、Ramp up／down／up 觸發指令切換、新時基包住 ramp＋PLP＋VBUS、Mean gate、RSTn 時間平移、DUT 沒起來、各自觸發不學、強制擷取等 60 s、接線圖）；`test_tid4_vin_trig`／`test_tid12_rev_sync`／`gui_wiring_rev` 的反向線文字改成 3／4／5／11／12。

## 0.144 Test ID 7 · Noise on VIN 加進本工具：T3AFG／N6705 正弦注入 VIN、每個頻點 Idle＋Workload 強制擷取＋本機 FFT、噪訊中主機開著認碟（2026-12-16）

使用者：「也把 noise on test id 加入」「功能加入 scope ps Ui 內」「Noise on 要再加入一組 relay 去控制 ripple test board 控制 on off／test board 跟 T3AG 要有 0.5 時間差」

- **② 新按鈕「∿ Test ID 7　Noise on VIN」**（在 Test ID 5 後面；`scope_wave_saver/noise7.py`）：做法、頻點、注入量、判定、報告表都跟 All in Test Test ID 7 一樣（共用 `u2core.vinsv`：`ID7_CASES`、`id7_source`、`id7_inject_check`、`id7_format_link`、`id7_merge_verdict`、`id7_fio_parse`、`id7_official_tables`／`id7_report_tables`、`_id7_fft_table`）。
  - **頻點**：預設 30 個（Case 00 Initial 不注入、01 1K … 29 20M，編號同 All in Test），「注入頻率」欄 `/` 分隔可增減（1K、1.5K、20M、Initial；表外的頻率接在 30 以後）；> 20 MHz 不注入（N/A）。
  - **注入來源（依 VIN 自動分）**：M.2（VIN < 6 V）全頻 **T3AFG 正弦 120 mVpp** 經 AC 耦合治具疊到 VIN；U.2 **≤ 150 kHz N6705 ARB 正弦 960 mVpp**（VIN 標稱為偏移）、**150 kHz–20 MHz T3AFG 150 mVpp**。參數「T3AFG Vpp mV」「N6705 Vpp mV」空白 = 預設；「注入增益」= 治具增益（T3AFG 輸出 = VIN 目標 ÷ 增益，> 2 Vpp 不送、這個頻點 N/A）。參數下面一行寫目前 VIN 用哪個來源（VIN 改了跟著換）。
  - **每個頻點**：注入（T3AFG：設定後讀回 `BSWV?` 頻率／振幅差 > 1 % 不輸出；N6705：下載後讀回 `ARB:VOLT:SIN:FREQ?／AMPL?`，被模組限制 → 這個頻點 N/A、回 DC）→ 停留（預設 5 s）→ **Idle 強制擷取**（兩台 arm、主 FRTR、AUX OUT 帶輔；兩台時基 2 ms/div，跑完還原）→ 勾 Workload 再背景跑 **fio Seq Write 128K QD32**（All in Test 共用 Workload 清單；認碟結果裡的 NVMe 照順序試，有分割區／掛載點的（系統碟）略過，同 CDM 的保護）→ **Workload 強制擷取** → **噪訊中主機開著 rescan**（PCIe link、SMART；不先移除碟）→ 停 fio、讀 JSON 效能 → 關注入。DUT VIN 整輪一直有電、主機不重開（同 Test ID 11 的主機開著模式；認不到 → link reset，噪訊中要 link reset 才認到 = FAIL）。
  - **本機 FFT**（同 All in Test `id7fft` 本機分析：去平均、Hann 窗、×4/n V-peak、注入頻率 ±5 %（至少 ±2 格）找峰，numpy 版、跟 `id7fft.pc_spectrum／analyze` 結果相同）：11 根（VIN、VBUS、BUSPG、CORE、DDRVPP、GPIO、DDRIO、PHYIO、NFIO、NFCORE、RSTn）注入頻率處振幅、相對 VIN 衰減 dB、對 Case 00 原始 FFT 的差；每段一張頻譜圖（`FFT_Idle.png`／`FFT_Workload.png`，紅虛線 = 注入頻率）。
  - **判定**：噪訊中 link 掉／降速／要 link reset = FAIL；VIN 實測 Vpp（波形 max − min）在注入目標 0.5–1.5 倍外 = 注入不到位，**測試環境 ERROR**（不計入 DUT，case 表「! 環境 ERROR」）；「FFT 衰減下限 dB」有填才判 FFT（相對 VIN 衰減 < 下限 = FAIL），空白只記錄。
- **Ripple 測試板繼電器（新參數「Ripple 測試板 relay CH」預設 CH2、「測試板 ↔ T3AFG 間隔」預設 0.5 s）**：USB 繼電器板另一路（4 路板 CH1 = All in Test PS_ON#、CH4 = PWR_SW → 預設 CH2；接 COM–NO，吸合 = 測試板 ON、繼電器板沒電 = OFF）。T3AFG 注入的頻點：T3AFG 先設定好（輸出還關著）→ **測試板 ON → 0.5 s → T3AFG 輸出 ON**；關的時候 **T3AFG 輸出 OFF → 0.5 s → 測試板 OFF**（按停止也照這個順序、等滿間隔）。N6705 注入、Case 00 Initial 測試板不開；開始前、結束都確認 T3AFG OFF → 測試板 OFF。填 0 = 不控制。跟 PWR_SW／PS_ON 同一路 → 不開始、寫原因；同一時間只跑一個繼電器動作、跟 PWR_SW 至少隔 5 s（同 PWR_SW 的規則），切完讀回整塊板。實際間隔寫進 info.json（`noise7.board`）與報告每個 case 段；接線圖的 USB 繼電器方塊多一行「CH2 COM／NO → Ripple 測試板 ON／OFF」。
- **① 新增 T3AFG（雜訊）連線**：選 Test ID 7 才連（USB 自動找 Siglent／Teledyne VID，不掃 LeCroy）；連線先關輸出、對時（`u2core.timesync` Siglent SYST:DATE／TIME，讀回對得上才算成功）；⚙ 位址可填 VISA、按「連線」。開始前：要用 T3AFG 的頻點而 T3AFG 沒連 → 不開始、寫原因；結束／停止／錯誤一律關 T3AFG 輸出、N6705 停正弦回 VIN DC、時基還原。
- **排程**可加 Test ID 7（`7×1`）；case 表「進度」欄寫 ✓ PASS／✗ FAIL／! 環境 ERROR／— N/A；case ARB 匯出／匯入／雙擊編輯不含 Test ID 7（正弦注入，沒有 ARB 點）。
- **接線圖**：Test ID 7 多畫「訊號產生器 T3AFG120 → AC coupling fixture → 電源輸入（P_VIN）」（同 All in Test 接線圖方塊 `u2core.wiring.fg_group`）、接線說明第 1 步寫 T3AFG 接法與注入來源。
- **記錄／報告**：info.json `noise7`（All in Test Test ID 7 result 同結構）；TestID_結果.csv 每個頻點一列；HTML 報告加「Test ID 7 · Noise on VIN 總表」（注入、VIN 實測、注入到位、噪訊中 link、Idle 衰減最小、Workload、判定）＋ All in Test Test ID 7 正式表（Test command、Sequential Write、Ripple Idle／Workload、PCIe 認碟明細、Workload performance、Ripple Vp-p／FFT、Noise on power rail with VIN、11 根 FFT），每個 case 段多 FFT 圖、Workload 實圖與注入／VIN 實測／衰減欄；一頁式總結的判定依據、關鍵實測（VIN 實測 Vpp／目標、最小衰減）改成 Test ID 7 的寫法。
- 示範模式：模擬 T3AFG（輸出 ON 時模擬示波器 VIN 疊正弦）、模擬 N6705 讀回正弦參數、DC 穩態波形（各 rail 依示範增益帶一點注入）。
- 測試：`tests/test_noise7.py`（頻點／來源／M.2 U.2、numpy FFT 跟 All in Test 同結果、衰減與原始 FFT、link 判定、fio 指令與系統碟保護、T3AFG 指令與讀回、**測試板繼電器順序與間隔（開：測試板先；關：T3AFG 先；繼電器開不了 → T3AFG 不輸出）**、報告表、接線圖、示範波形）、`tests/gui_tid7_noise.py`（1920×1080 按鈕／T3AFG／說明列真的顯示、VIN 換 U.2 說明跟著換、測試板通道跟 PWR_SW／PS_ON 同一路擋下、排程可加；示範跑 4 個頻點 → info.json、FFT 圖、TestID_結果.csv、HTML 表、每次 T3AFG ON 前 ≥ 0.5 s 測試板已開、OFF 後 ≥ 0.5 s 才關、跑完 T3AFG 輸出與測試板都關）；`test_testid_schedule` 改成 `7×3` 可以排。

## 0.143 Abnormal VIN 4 corner：⑤ 溫度環境卡（溫箱 SU-221 0/25/38/50 °C、GL840 10 ch、SMART 多組溫度、AEN），所有 Test ID 與排程共用（2026-12-16）

使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」「Abnormal vin with 4 corner」「GL840 開 10ch 就可以」「要能輸入溫度通道名」「Smart 溫度可以參 all in test 可開多組 smart」「GL840 UI 要多一個安裝 USB driver」「用溫箱…改為啟動溫箱環溫測試要明顯直覺設定」「測試過程多一個目前溫箱溫度/SMART溫度」

- **⑤ 溫度環境卡（新，所有 Test ID 共用；`scope_wave_saver/envcard.py`）**：
  - **🌡 啟動溫箱環溫測試**（淺橘底大字一列）：溫度點預設 **0/25/38/50 °C**、到溫 ± °C 維持 s（共用元件 `u2core.chamberpanel.AutoBar`，到溫範圍跟 All in Test 同一份）；下面一行寫按開始後會怎麼跑（沒勾／勾了但溫箱沒連／已啟動）；下一列 SU-221 控制列（`CtlBar`）。溫箱從 Test ID 10 參數搬過來，`_tid10_temps` 留成轉呼叫。
  - **單一 Test ID**：每個溫度點設溫、到溫才跑勾選的 case，每個溫度一個資料夾、一份報告（標題帶溫度）。**Test ID 排程**：每個溫度跑完整個排程再換下一個溫度（一個溫度只等一次到溫）；全部跑完／停止 → 溫箱轉待機。排程摘要寫溫度點進度。
  - **GL840 10 ch**：通道表（量／CH／名稱可改／熱電偶／目前 °C）用 All in Test 的 `u2core.health.TempPanel`；「連線」（示範 = 模擬）、**「安裝 USB 驅動」**（同 All in Test `u2core.usbdriver.ensure`：libusbK，非管理員跳一次 UAC；連線失敗也提示按它）；連著每 5 s 讀一次；勾「每個 case 記錄」→ 開始前自動連、每個 case 讀一次。
  - **NVMe SMART 溫度（多組，同 All in Test ③ 功耗）**：綜合＋Temperature Sensor 1～8＋* SSSTC 廠商 SoC／NAND CH0～7（Admin 0xF2，勾了才送、跟 smart-log 同一次往返、Win11 不送）；名稱可改、勾的才記；表格「目前 °C」跟著每次認碟更新。
  - **AEN／Warn**：每個 case 認碟時一起記 WCTEMP／CCTEMP（id-ctrl，同一條連線讀一次）、AEN（kernel log async event，只列新出現的；解碼同 All in Test spor17）；SMART critical warning／Media errors／Error log／警告／臨界溫度時間原本就有。
- **頂列溫度標籤**：「🌡 環溫測試 0/25/38/50 °C｜溫箱 25.1 °C（設 25）｜SMART 41 °C」——勾了環溫測試、溫箱連著、認過碟才出現，測試中一直更新（溫箱每 5 s 讀；SMART = 最近一次認碟）；點一下打開 ⑤。
- **記錄**：summary.csv 加「溫箱 PV／SV °C」「GL840 名稱 °C」、SMART 勾的各組溫度（例「SSD 溫度 (SMART) °C」「SMART SoC °C」）、「WCTEMP °C」「CCTEMP °C」「AEN」；info.json 加 `env`；log 每個 case 一行溫度；「AER／SMART」欄後面加 SMART 溫度（≥ WCTEMP 標 ⚠）與 AEN。
- **報告**：新表「環境溫度／AEN 每個 case」（放在 AER／SMART 表後面）；一頁式總結 AEN 或 SMART 綜合溫度 ≥ WCTEMP → WARN（只記錄、不判 FAIL）。
- 測試：`tests/test_env_4corner.py`（SMART 多組／廠商溫度／WCTEMP／AEN 解析與讀法、summary 欄、報告表與 WARN、溫度點）、`tests/gui_env_card.py`（1920×1080 卡片真的顯示、兩張表並排不超出、名稱可改、啟動狀態與頂列標籤、廠商溫度開關、安裝 USB 驅動、排程溫度外圈、示範跑一輪 summary／報告有環境欄）；`gui_tid10_chamber` 改成所有 Test ID 都看得到；`gui_audit_text_clip` 加 ④ 更多、⑤（1920×1080 沒有被切掉的字）。

## 0.142 ④ 測試主機卡簡化：只留常用的（重開主機／關機／PWR_SW），其他收進「▸ 更多」；碟機資訊框拿掉；主機列只寫作業系統；繼電器改 4 路板 PWR_SW = CH4（2026-12-16）

使用者：「可以把底下電腦控制選單簡化 重開機/關機/PWRSW 都可以留，留這幾次常用的即可」「碟機資訊上面有顯示了 底下是不用了」「電腦主機資訊只要顯示作業系統是那個即可（連線成功顯示）」「PSON 會用 ch1；PWRSW 會用 ch4」「要變更控制 channel 連同 all in test／SPOR UI」「PSON:COM-NC; PWRSW:COM-NO」「未來都是用這顆 relay」（附 4 路 USB 繼電器板照片）

- **④ 主區只放這幾次實機常用的**：啟用自動認碟；測試主機列 **↻ 立刻 rescan、⏻ 重開主機…、⏻ 關機…**；繼電器 **PWR_SW**（CH／NO、💡 PWR_SW、卡住 → 自動救）；開始前／每個 case 後認到才跑（最多等、認不到 →）；每個 case 完重開主機＋DUT 上電；預期 link。卡片標題改「測試主機：自動認碟＋重開／關機（PWR_SW）」。
- **最下面「▸ 更多」（預設收起，收起時整塊不佔空間）**：測試主機 OS（下次開機 Linux／Win11、設為預設 OS、切換並重開、重新讀取、Win11 狀態…、Windows 更新…）、CDM 測試…、配對／帳密…、ARB／上電擷取後自動 rescan 判定＋等／逾時／重試／列舉等、認不到 → 重開主機再認、重開方式說明、掉盤時停止、rescan 前先 remove。**設定照存照用**，只是不顯示；自動認碟沒勾也打得開（OS 切換、CDM 以前就不管勾不勾都看得到）。測試主機還沒連上的提示改寫「最下面 ▸ 更多 → 配對／帳密…」。
- **碟機資訊框拿掉**：④ 右邊的碟機資訊（作業系統、版本、CPU、主機板＋型號／序號／韌體／Link）不顯示——最上面「NVMe 認碟」橫幅已經有；④ 不再分左右（分隔條一起拿掉），設定列佔整個寬度。元件照建、照填（CDM 選碟用的認碟結果、報告「測試主機」段的作業系統資訊都不變）。
- **主機列只寫作業系統**：連上 →「✓ Ubuntu 24.04.1 LTS」／「✓ Windows 11 Pro 24H2」（讀到 os-release／@sysinfo 前先寫 Linux／Win11）；沒連上 →「等開機／自動連線中…」／「⚠ 斷線，重新連線中…」。agent 版本、連線方式（ETH／USB、IP）、核心、主機名稱、CPU、主機板 → 滑鼠移到主機列上看提示。① 頂列測試主機燈不變。
- **繼電器改 4 路板**：PWR_SW 預設 **CH4、COM–NO**（舊設定檔存的 CH2／NC 開程式一次改過來，設定檔記 `relay_map`，之後自己改的照存）；同一塊板 **CH1 = ATX PS_ON#（COM–NC）**，是 All in Test SPOR／PWRDIS／主機當機救回用，本工具不切——④ 繼電器那列旁邊標「（CH1 = PS_ON# COM–NC，All in Test 用）」，PWR_SW 通道選單不放 CH1（PS_ON# 那一路讀 All in Test 共用設定 `spor.relay_ch`，舊版 All in Test 沒有就當 CH1）；設定檔手改成同一路 → 開始前 log ⚠。接線圖／接線說明多標 CH1 接 PS_ON#。All in Test 0.328 一起改（SPOR 等頁「PS_ON# 通道」、舊存檔一次改 CH1、連線中心照片換 4 路板）。
- 測試：`tests/gui_host_card_simple.py`（1920×1080：主區按鈕只有 rescan／重開主機／關機／PWR_SW＋更多、不常用的收起不顯示、收起底下不留白、展開多出的高度＝更多內容高度、收回原高、沒勾自動認碟也打得開、碟機資訊不顯示、主機列只寫作業系統／斷線寫狀態；舊設定檔 PWR_SW 一次改 CH4／COM–NO、改過之後照存、接線圖標 CH1 PS_ON#）；`gui_smoke_simple`、`gui_smoke_tid4_13` 跟著改（OS 列／CDM／重開方式先展開「更多」；碟機資訊改成照填不顯示）；`gui_smoke_tid4_13` 繼電器列改驗 CH4／NO、CH1 不在選單、PS_ON# 標示；順便修 0.141 後 `test_tid4_button` 還寫 2 列（第二張預設開 → 3 列）。全部測試 690 通過（`test_tid3_ramp_capture::test_short_up_no_change` main 上本來就失敗）。

## 0.141 Test ID 4 Power Off 改輔 VIN ↓ 3.0 V 觸發、50 ms/div；armed 才跑 ARB、沒觸發判缺資料；第二張 RSTn ↓；上電前等 VBUS（2026-12-16）

使用者（Test ID 4／5）：「觸發：來源改成 6104B C1 VIN，下降沿，位準 3.0 V，模式 Single。要等示波器確認 armed 之後，才讓 ARB 開始下電。逾時沒觸發就判這輪缺資料並重跑，不要強制擷取」「時基：改成 50 ms/div，觸發點 10～20 %，取樣率至少 1 MS/s」「第二張圖：另加一次用 RSTn 下降沿觸發、時基 1～2 ms/div 的擷取。這項可以做成選項」「VBUS 放電：下電後讀 VBUS，降到 0.1 V 以下才進下一輪上電，不要只等固定時間」「IBUS：6104B C4 接電流探棒，程式只要把通道名稱和單位加上去」「現在 2 部 aux-ext 都接上了」「Socpe_PS-Remote-Console 從這個 ui 去試」

- **Test ID 4 Power Off（實機）**：輔 6104B C1 VIN ↓ 觸發，準位 = VIN 標稱 × 3.0／3.3（M.2 3.0 V；U.2 12 V → 10.909 V）→ 輔背板 AUX OUT（Trigger Out）──BNC── 主 8208HD EXT，兩台同一瞬間觸發（同 Test ID 11／12 的反向線，`_rev_tid`、`_slave_self_trig`）。時基 50 ms/div、觸發點第 1.5 格（15 %，Delay −0.175 s），主時基跟輔（上下實圖時間格對齊）；log 寫輔取樣率讀回（< 1 MS/s 加 ⚠）。Power On 照舊主 RSTn 觸發、Ramp 時基。
- **armed 才跑 ARB、不強制擷取**（Test ID 4／5，實機，`STRICT_TIDS`）：兩台 arm 後 `TRIG_MODE?` 都讀到 SINGLE 才跑 ARB，沒確認再 arm 2 次，還是沒有 → 這次缺資料、不跑 ARB。ARB 跑完主沒觸發 → 照舊重跑（`arb_retry` 預設 2，共 3 次），還是沒有 → 判缺資料（結果表「缺資料（沒觸發、沒存波形）」），**不送 FRTR 強制擷取**；走反向線的那次訊息提示檢查 AUX OUT ──BNC── EXT。Test ID 12 那種「輔抓到就不重跑」不適用。
- **第二張（選項）**：② Test ID 4 多一欄「第二張 RSTn ↓ 時基（ms/div，空白＝不加）」預設 2 → case 表多一列「Power Off 第二張（RSTn ↓ 觸發、2 ms/div）」：先上電、主 C8 RSTn ↓ 觸發（不是 Either）、輔照舊主 AUX OUT → 輔 EXT，時基 2 ms/div、觸發點畫面中間，看 RSTn 拉低前後各 rail。判定「記錄」不判；畫面只有 RSTn 前後（VIN 早就掉完）→ 不算進 rail_時序整理.csv 的 Power Off 平均。報告這時 Test ID 4 一個 case 一欄（Power On／Power Off／第二張）。
- **上電前等 VBUS < 0.1 V**（Test ID 4／5，實機）：這次 ARB 從 0 V 上電 → 讀輔 VBUS（同主觸發通道讀法：SINGLE → FRTR 一筆 → `C2:PAVA? MEAN`，只讀電壓、不存波形），每 0.5 s 一次，< 0.1 V 才往下；停住不降（< 0.2 V、8 s 內變化 < 5 mV，主機回灌）→ log ⚠ 不再等；最多 60 s，還沒到 log ⚠ 照跑。沒有 VBUS 通道 → log 一次、不等。
- **ARB 從 VIN 往下但 DUT 沒電 → 先上電**（Test ID 4 Power Off／第二張、Test ID 5 Falling／半掉電）：量 N6705 輸出，0 V（上一個 case 停在 0 V、ARB 重跑、只勾下電 case）→ 等 VBUS → 設 VIN、輸出 ON、停 5 s（DUT 開機、PLP 充飽）才 arm、ARB 下電。以前直接跑 ARB：0 V 跳到 VIN 停 2 ms 就往下，DUT 根本沒開機。
- **Ramp down 分析改以 RSTn ↓ 為 0**：PLP 撐住（VIN 掉到 0 → RSTn ↓）、RSTn ↓ 後 VBUS 放電以前靠主 RSTn ↓ 觸發 = t 0；改 VIN ↓ 觸發後先從主 RSTn 波形找拉低時間（觸發準位、沒設用 50 %），時間軸平移再量；畫面內 RSTn 沒掉（PLP 撐超過觸發後 425 ms）→ 這兩項這次不量、fall time 照量。log 多「VIN ↓ 觸發後 x ms 主 RSTn 拉低」。
- **IBUS**：6104B C4 名稱 IBUS、單位 A 原本就有（`rails.UNIT_A`）。實機 Test ID 4／5 時 C4 在示波器上關著 → 這輪自動打開（`C4:TRACE ON`），跑完關回去（平常留給其他 Test ID，同 Test ID 13 PWRDIS 的做法）。
- **實機試跑（中控 UI，Test ID 4 一圈 3 case）**：Power On 上電前 VBUS 0.095 V（主機關著，等 13.8 s）；Power Off 輔 VIN ↓ 觸發、主 EXT 跟著觸發，VIN ↓ 後 109.8 ms RSTn 拉低（PLP 撐住），BUSPG ↓ 時 VBUS 2.814 V；第二張主 RSTn ↓ 2 ms/div；取樣率讀回 1 MS/s。看到兩件事一起改：① 主機開著時 VBUS 停在 0.103 V（pull-up 回灌）等滿 60 s 也到不了 0.1 V → VBUS < 0.2 V 且 8 s 內變化 < 5 mV 就判停住、不再等（log ⚠ 寫值）；② C4 IBUS 關著沒讀 → 如上自動打開。Power Off 的 VBUS 放電 log 不再說「下一個畫面拉長」（時基固定 50 ms/div）。③ 上下實圖右上的觸發、下面的時基原本寫開跑時 UI 的（「主 C8 EITHER → 輔 EXT」、0.005／0.05 s/div）→ 改寫這次實際的（Power Off「輔 C1 VIN ↓ 3 V → Aux Out → 主 EXT」、第二張「主 C8 ↓」；時基讀兩台現在的 T/div、Delay；Test ID 11／12 也一樣），波形圖標題、info.json 的 trig 同步。第二張把主觸發改成 RSTn ↓、Power Off 改成 EXT，整輪結束把主觸發改回 ③ 的設定（以前留在示波器上，下次開程式讀回 UI 變 Falling）。
- **實機第二輪（中控 UI，Test ID 4 一圈）**：C4 IBUS 打開、跑完關回去 ✓；VBUS 停在 0.106 V（主機開著）32.8 s 判停住、不用等滿 60 s ✓；上下實圖右上「觸發：輔 C1 VIN ↓ 3 V → Aux Out → 主 EXT」、下面「主 0.05 s/div Delay −0.175 s」✓；Power Off VIN ↓ 後 108.5 ms RSTn 拉低。**IBUS 讀值約 −1 mA**（6104B C4 認得電流探棒：200 mA/div、單位 mA，但 DUT 開著時也沒有電流，示波器左下「Problem detected and logged」）→ 探棒硬體要確認（夾的線、鉗口、degauss），程式這邊名稱／單位／打開都好了。
- **實機 Test ID 5 第一輪**：Case 1 主沒觸發（主觸發停在舊版第二張留下的 RSTn ↓，開程式讀回 UI 變 Falling；上面已改成跑完改回）→ 判缺資料 ✓，但接著認碟找不到這次的開機流程（handler 先放開主機），主機還在開機就判「掉盤」停止擷取 → 沒觸發那條路改成先認碟（等這次開機連回、rescan）再放開主機（`tests` 加 `MissWaitsBoot`）。
- **實機 Test ID 5 第二輪**：Case 1 Falling 主 RSTn ↓ 觸發（VIN 2.291 V，VBUS 2.580 V）✓；Case 2 Rising 上電前 VBUS 0.000 V、RSTn ↑ VIN 2.801 V、認碟 OK ✓；**Case 3 半掉電**：PJ2 底部 2.6 V 不 reset、RSTn 不掉 → 主 RSTn 觸發等不到（今早靠強制擷取）→ 不強制擷取後每次缺資料。改：
  - 實機 Test ID 5 半掉電也用輔 VIN ↓ 3.0 V → AUX OUT → 主 EXT（`_sv5_half_vin`），時基照舊 0.5 s/div、觸發點第 2 格（觸發後 4 s 包住往下／底部／往上），有沒有 reset 都抓得到；Falling／Rising 照舊主 RSTn。接線圖反向 BNC 改寫「Test ID 4／5／11／12」。
  - 「主機開機瞬間 DUT 上電」的 case（ARB 跟著主機開機跑，迴圈裡不能重跑 ARB）缺資料 → 整個 case 重做（放開主機、下一次關機前先等開機做完），最多 `arb_retry`（2）次，還是沒有才記缺資料（`_redo_miss`）。
  - 實機重跑半掉電：VIN ↓ 反向觸發後還是判「主沒觸發」、重做 2 次——**等觸發的時間沒算觸發後的畫面**：`wait_trig` 看「收完一筆」（INR new signal／STOP），半掉電 0.5 s/div、觸發點第 2 格觸發後還要收 4 s，以前只等 ARB 2.4 s ＋ 1 s。→ 等待時間加上主示波器觸發後的長度（`posttrig_s`）。Test ID 11／12（0.5 s/div、觸發點第 1 格，觸發後 4.5 s）同一個問題，一起好。Test ID 4 Power Off（50 ms/div，觸發後 0.425 s）本來就等得到。
- **接線圖／說明**：反向那條 BNC 改寫「反向觸發 Test ID 4／11／12」，Test ID 4 也畫出來；報告 Test ID 4 測量目的寫觸發／時基／armed／VBUS 做法。
- 示範模式（SimBus 沒有 EXT）照舊：Power Off 主 RSTn 觸發、Ramp 時基、沒觸發強制擷取。
- 測試：`tests/test_tid4_vin_trig.py`（26 項：case 種類、反向觸發指令與準位、時基與主跟隨、第二張觸發、VBUS 讀法／等待／停住／放棄／沒通道、先上電、IBUS 打開／關回、上下實圖觸發／時基文字、主觸發改回、沒觸發時先等開機認碟、Test ID 5 半掉電 VIN ↓ 觸發、開機瞬間上電 case 重做、等觸發含觸發後畫面、once 沒 armed 不跑 ARB、沒觸發重跑 3 次不強制、RSTn 平移量 PLP／VBUS、接線說明）、`tests/gui_smoke_tid4_rstn2.py`（欄位與 case 列真的顯示、清空回 2 列）；`gui_audit_text_clip` 加 Test ID 4。

## 0.140 RSTn VIH／VIL、VBUS → RSTn release／reset delay：PJ2／EQ1 各自對設計，Test ID 5 報告全部列出（2026-12-16）

使用者：「測試RSTn 時,VIH/VIL 也要報告說明」「VBUS-RSTn release/reset delay time 如果有也要量測並記錄」「PJ2/EQ1 各自對比designspec」「有關 RSTn 新數據都要加入 Test ID 5 報告內」；「EQ1 vin-restn 對比，(但) reset ic vcc 是偵測 vin 12V」→「你先看 pj2/eq1 線路設計」→ 看完回報 →「VBus」

- **線路圖確認 Reset 來源看哪一點**（Autotest_tool DesignSpec_MD）：
  - PJ2：RT5147 AVIN 在 P_VIN_3V3（M.2 輸入 P_M2_3V3 → MP5519 IN／BUS 之後）＝工具量的 VBUS（輔 C2）；nRESET（GPIO1，open drain）→ V_RST_N → SoC EXRSTN，上拉 1.8 V。
  - EQ1：U510 R3150 在 p.17，這頁唯一的 12 V 是 P_12V；p.16 SGM41664 IN＝P_VIN_12V、BUS＝P_12V（P_HOST_12V → F1 → P_VIN_12V → SGM41664 → P_12V → 全部 DC/DC）→ R3150 VDD＝P_12V＝工具的 VBUS；EQ1 PLP 設計表的 Reset IC 測試也是「CH2 PLP VBUS < 5.91–6.09 V → Reset H→L」。使用者確認「VBus」→ EQ1 照 VBUS → RSTn 比設計。
- **RSTn VIH／VIL**（`designref.rstn_io(dut)`）：上拉 1.8 V（dut_power JSON RSTn nom）→ VIH 1.17 V、VIL 0.63 V。VIH／VIL 是 SoC 輸入腳的規格，兩個 SoC datasheet 都不在 design kit（PJ2 只有線路圖、MV-SS1333 那份沒內容）→ 用 All in Test gpiocheck 的工具預設（1.8 V LVCMOS JESD8-7：0.65／0.35 × VDD，非規範值），報告寫明出處；拿到 SoC datasheet 填 `RSTN_IO[dut]["vih"／"vil"]` 就換掉。Reset 來源那一端：PJ2 RT5147 VOL ≤ 0.55 V（DS-P00 Digital I/O）；EQ1 R3150 DS 沒給 VOL（只給 IOUT）。
- **RSTn 轉態一律用 VIH／VIL（遲滯）**：低於 VIL 才算拉 low、高於 VIH 才算拉 high（`wavecheck.trips(low_v=)`、`first_lh(low_v=)`、`pg_rst_dt(rst_vih=, rst_vil=)`、新的 `rstn_trans`）——Test ID 5 觸發電壓、實圖 Label、BUSPG↑→RSTn↑、Sequence rail（RSTn 上電過 VIH、下電低於 VIL；`sequencing.default_rails(logic_th=)`）全部一致。以前各處門檻不一樣（> 1 V、0.7 × 標稱、50 %）。BUSPG 照舊 > 1 V。
- **主 EXT 觸發時 RSTn 有沒有掉**（Test ID 11／12，`_rstn_dropped`）：最低 < VIL = reset、一直 ≥ VIH = 沒掉、掉到 VIL～VIH 之間 = 不確定（log 寫最低值；原本 < 觸發前 50 % 就算 reset）。
- **每一次擷取量 RSTn**（`capture._rstn_check` → info.json `rstn`、log 一行）：H／L 準位對 VIH／VIL（PJ2 L 另比 VOL）、拉 low／拉 high 時間與 rise／fall time；release delay：EQ1 = VBUS 過 +VDET typ → RSTn ↑ 對 R3150 tdelay 22 ms（14.3–30.8 ms）、PJ2 = CORE POK（CORE 到 90 %）→ RSTn ↑ 對 RT5147 nRESET 8 ms（同一台示波器；PJ2 的 VBUS → RSTn ↑ 只記錄，設計不是從 VBUS 算）；reset delay = VBUS 過 −VDET／UVLO ↓ typ → RSTn ↓（只記錄：EQ1 CR 沒上件、PJ2 RT5147 UVLO 立即關）。delay 終點是 RSTn 邊 50 %（R3150 tdelay／treset 定義）。VBUS 在輔、RSTn 在主 → 兩台同步觸發才量；Test ID 5 直接用觸發電壓那段量好的數字。
- **報告**：spec 對比多一張「RSTn VIH／VIL 與 release／reset delay 實測／{PJ2／EQ1} design spec 對比」（第一列寫 VIH／VIL 出處、Reset 來源、看哪一點、release／reset 設計；每個 case 列 H、L、↑、↓、release、reset；⚠ = 超出設計，只記錄不判 FAIL）。**Test ID 5 一定有**，另外：結果總表關鍵實測加「CORE POK→RSTn↑」（PJ2）或「VBUS→RSTn↑」（EQ1），判定依據加這輪 DUT 的 RSTn 設計一句。其他 Test ID 有 RSTn 波形也列這張表。Test ID 4 的 Design spec 欄 RSTn 加 VIH／VIL；Reset 觸發表 RSTn 列寫「低於 VIL／高於 VIH 那一刻」。
- 測試：`tests/test_rstn_vihvil.py`（設計值、遲滯、準位、PJ2／EQ1 delay、沒同步不量、`_rstn_dropped`、Sequence rail 門檻、報告表／關鍵實測／判定依據、示範模式跑 Test ID 5 報告有 RSTn 表）。

## 0.139 Test ID 4 上／下電順序表加「Design spec 範圍」欄（2026-12-16）

使用者：「Sequence rail 量測時 要有 each rail：delta time／rise／fall 表格數據，並增加一欄 design spec 範圍」

- Test ID 4 報告的「Power On 順序」（每個 rail Δt 上電＋Rise time＋電壓）、「Power Off 順序」（Δt 下電＋Fall time＋電壓）兩張表最後多一欄 **Design spec 範圍**（`designref.rail_design(dut)`；DUT 依 VIN 標稱自動選 PJ2／EQ1，其他 DUT 不加欄）：
  - PJ2：電壓範圍（dut_power JSON）｜開始時間（RT5147 POR time slot，以 CORE 開始為 0，±0.25 ms；NFIO = NFCORE PG 後、GPIO 依 P_SB）｜Rise 10–90 % = 設計 soft-start（0–100 %）× 0.8，括號寫原本 SS｜RSTn = CORE POK ＋ 8 ms。
  - EQ1：電壓範圍｜上電第幾組（PG 串接）｜Rise 10–90 % 換算｜RSTn = 最後一顆 DC/DC 之後約 14 ms。
  - 下電那張：電壓範圍＋「下電順序／Fall time：設計沒給」（兩個 DUT 設計都沒有下電時序，不自己編）。
  - 表題註明：設計值（非正式規格），只對照、不判；設計時間以 CORE 開始為 0、Δt 以 VIN 為 0（設計沒有 VIN → CORE 的時間）。
  - 設計值跟「PJ2／EQ1 rail 實測／spec」表同一個來源（designref.load／eq1_seq／dc_ref → All in Test u2core.designspec、dut_power JSON）。
- 測試：`tests/test_tid4_powerseq.py` 加設計欄內容（PJ2／EQ1、沒在設計表的 rail、沒給設計時跟以前一樣）、示範模式整段跑 Test ID 4 報告有這一欄。

## 0.138 上下實圖時間格對齊（主時基跟輔）；接線圖畫出 Test ID 11／12 反向觸發線（2026-12-16）

使用者：「接線圖要更新」「確認上下疊圖時 輔波形要在主波形前 這樣時序才一致，不是只有記錄」

- **上下實圖時間格對齊**：
  - 每個 case arm 前（`_case_timebase` → `_master_follow_slave`），主 8208HD 的 T/div、Delay 一律設成跟輔 6104B 一樣；兩台本來就同一瞬間觸發（主 RSTn → AUX OUT → 輔 EXT；Test ID 11／12 輔 → AUX OUT → 主 EXT）→ 上下圖同一條直線 = 同一時間，輔的 VIN／VBUS／BUSPG 畫在主的 rail／RSTn 前面，跟實際上電順序一樣。
  - 以前只改輔時基（Test ID 3 Ramp、5 半掉電、10／12 標準時基、11 OFF t），主照使用者時基 → 兩張圖刻度、觸發點不一樣，上下對看時序是錯的，只有 log／報告數字對。
  - 主原本的記下來（`_master_tb0`＋pending 檔 role master，程式中途被關下次開始先改回），整輪跑完改回。一樣就不送。
  - 輔自己觸發、主沒跟著（Test ID 11／12 線沒接、改回各自觸發）→ 兩台時間本來就對不齊 → 主改回原本的。
  - 主時基改了 → 主的 P Mean Gate 依新時基重算（Gate key 加主時基）。
  - 上下圖標題照實寫：對齊 →「時間格對齊：x s/div、觸發點第 n 格」；各自觸發／時基不同 →「⚠ …時間格沒對齊」（以前一律寫「時間格對齊」）。
  - Test ID 11／12 原本的主時基跟輔（0.130／0.137）併進同一個做法（`_rev_master_tb` 拿掉）。
  - Test ID 3 Ramp 主畫面跟輔一樣寬（整段 ramp），rail 細節看 PC 畫的波形／放大圖。
- **接線圖**（報告的接線圖.svg、🔌 接線圖視窗）：Test ID 11／12 多畫一條反向 BNC：SLAVE 6104B 背板 AUX OUT（Trigger Out）→ MASTER 8208HD EXT（藍色，主方塊最上面多 EXT 端子、輔方塊最下面多 AUX OUT 端子，走外側不跟主 → 輔那條交叉）；注意事項多一行說明。
  - All in Test `u2core.wiring` 線兩端的字寫死「→ SLAVE」「← MASTER」→ 本 repo 畫完把反向那條的字改對（`fix_rev_svg`／`fix_rev_canvas`），All in Test 不動（等實機驗完再搬回 u2core）。
- 測試：新 `tests/test_master_follow.py`（Test ID 10 標準時基、3 Ramp、已經一樣不送、沒 ARB 不動、各自觸發改回、標題、時基比對）；新 `tests/gui_wiring_rev.py`（只有 Test ID 11／12 有反向線、端子、路線不交叉、SVG／視窗的字、視窗真的顯示）；`tests/test_tid12_rev_sync.py` 改 log 文字。

## 0.137 Test ID 12 也改用 6104B AUX OUT → 8208HD EXT 實體線觸發（2026-12-16）

使用者：「6104 aux out to 8205 ext，test id 已經有自動化開啟觸發功能了是嗎」（只有 Test ID 11）→「一起改為實體線觸發」

- Test ID 12 brownout 跟 Test ID 11 一樣：6104B C1 VIN ↓ 觸發 → 背板 AUX OUT（Trigger Out）──BNC── 8208HD EXT（EX10 0.5 V ↑），兩台在 dip 那一刻一起觸發、時間對齊。以前輔 VIN ↓、主 RSTn ↓ 各自觸發，兩台時間不對齊。
- 主時基跟輔標準時基一樣（0.5 s/div、觸發點第 1 格；原本的記下來＋pending 檔，跑完改回），整段 dip ＋ PLP 放完接回都看得到 RSTn。
- DUT reset：改看主 RSTn 波形有沒有掉到觸發前的 50 % 以下（同 Test ID 11 `_rstn_dropped`）；以前是「主 RSTn ↓ 有觸發」。看不出來 → 「DUT 有沒有 reset 不確定」。
- 線沒接（主收不到）：第一個 case 主強制擷取、log ⚠；同一輪後面的 case 改回主 RSTn ↓（主時基也改回）；下一輪再試。示範模式不用（SimBus 沒有 EXT）。
- 兩台對齊後：實圖 RSTn 也會標轉態 VIN（0.136）、合併圖標題不再寫「時間不對齊」、`info.json` 沒有 `sync: false`。
- `capture._rev_tid()`（Test ID 11／12）取代原本只看 Test ID 11 的判斷；主時基跟輔的程式收成 `_rev_master_tb()`（Test ID 11 每個 case 依 OFF t、Test ID 12 固定）。log 文字改成「Test ID {n}」「VIN 掉下去那一刻」。
- 接線確認、接線圖注意事項：Test ID 11／12 都提醒另接這條 BNC；報告 Test ID 12 判定說明改寫。
- 測試：新 `tests/test_tid12_rev_sync.py`（主 EX10、輔 C1 ↓ ＋ AUX OUT、主時基跟輔再改回、線沒接改回、示範模式／其他 Test ID 不用、RSTn 波形判 reset、接線提醒、報告文字）。

## 0.136 實圖 BUSPG／RSTn 轉態處標當時的 VIN（2026-12-15）

使用者：「實際波形 BUSPG /RSTn 可以 label vin 轉態觸發電壓嗎」

- 每次擷取改成**先讀兩台波形、再截實圖**（以前先截圖再讀波形）。中間算 BUSPG（輔 C3）、RSTn（主 C8）拉 low／拉 high 那一刻的 VIN（輔 C1），寫成示波器 Label：
  - 轉態抓法同 Test ID 5 觸發電壓（`wavecheck.trips`：> 1 V 算 H，維持夠久才算）。
  - 當時的 VIN：Test ID 5 階梯用 trips 的值（讓它翻過去的那一階，同報告）；其他用轉態那一刻 ±5 µs 的中位數（`wavecheck.level_at`）。
  - Label 文字 `BUSPG ^ VIN 3.05V`、`RSTn v VIN 2.50V`（^ 拉 high、v 拉 low；示波器只吃 ASCII），位置 = 轉態時間（相對觸發）。
  - 寫法用 All in Test `u2core.scopelabel.write_labels`（`LabelsText`／`LabelsPosition`／`ViewLabels`，太近自動往右錯開）。
  - 截完圖：那幾個通道 Label 改回通道名稱、位置重新錯開。
  - 兩台各自觸發（Test ID 12、Test ID 11 沒收到輔 AUX OUT）→ RSTn 跟 VIN 時間對不齊，RSTn 不標；輔沒觸發 → 不標。
  - Label 寫入失敗只 log，實圖照存。
- log：「第 N 次 實圖 Label（轉態那一刻的 VIN）：BUSPG ↑ VIN 3.047 V（−0.766 ms）、RSTn ↑ VIN 3.136 V（−0.496 ms）」；`info.json` 存 `vin_at`。
- 測試：新 `tests/test_trip_labels.py`（上電斜坡、階梯拉 low、不同步不標 RSTn、沒觸發／沒 VIN 不標、寫入的 VBS 指令、截圖後改回、示範模式整段跑 info 有 `vin_at`）。

## 0.135 Test ID 13 量 PWRDIS 電流（H／L）；Test ID 3／4／10 6104B P7 = BUSPG Delay（2026-12-15）

使用者：「PWRDIS IOL IOH 是多少」（規格沒有 IOL／IOH）→「要」（量 N6705 PWRDIS 通道電流）；「VIN-VBUS delta time 也有標嗎」「有多的 p 可以顯示嗎」

- **PWRDIS 電流**（Test ID 13）：
  - pattern 開始（N6705 *TRG）就開背景執行緒，每 0.2 s 讀 PWRDIS 通道 `MEAS:VOLT?`／`MEAS:CURR?`（N6705C Operating and Service Guide：Takes a measurement; returns the averaged voltage／current），到 pattern 結束。
  - 依讀回電壓分 H／L（離設定值 ≤ 10 % 擺幅＋50 mV；換準位中間的點不算）→ 各準位平均、最大、最小、點數。
  - 模組是 N6761A／N6762A → 先 `SENS:CURR:RANG 0.01,(@ch)`（只有這兩型有多個電流量測檔；儀器挑涵蓋 10 mA 的最小檔），設完 `SYST:ERR?`、讀回；量完改回原本的檔（停止、出錯也會改回）。其他模組用原本的檔。
  - log：「第 N 次 PWRDIS 電流（N6705 CH3；…量測檔…）：H 3.3 V 平均 x（最大、最小，n 點）；L …」；summary JSON 存 `pwrdis_i`（含每一點）。
  - 報告結果總表主要實測「PWRDIS H 電流 x｜L 電流 y」（多輪寫範圍）；判定說明補定義。只記錄不判（規格沒有 IOL／IOH）。
  - `cfg["pw_curr"] = False` 可關。示範模式 PWRDIS 通道當成 10 kΩ 負載（模擬值）。
- **6104B P7 = C3 BUSPG Delay**（Test ID 3／4／10）：
  - VIN→VBUS Δt 本來就有：6104B P6 = Δ Time VIN → VBUS（90 %／90 %），rail 時序表 VBUS 列「Δt 上電」也是。
  - BUSPG（6104B）跟 RSTn（8208HD）在不同台，一台的 P 量不到兩台之間的 Δt → 用 6104B 空的 P7 量 BUSPG Delay。HDO6000 手冊：Delay = 觸發 → 第一個 50 % 穿越；這三個 Test ID 輔跟著主 RSTn 觸發 → P7 = BUSPG 相對 RSTn 的時間。觸發前的穿越畫面上是不是負值，手冊沒寫，實機確認。
  - Test ID 5 階梯第一個穿越是 BUSPG ↓，不加；Test ID 11 P7 照舊 VIN Width−。
  - PC 的 Delay 改成「第一個 50 % 穿越」（往上、往下取先到的），跟手冊一致（以前依頭尾猜方向，BUSPG 先拉高又被 UVLO 拉低時會量到後面的 ↓）。
  - 空著的 P：8208HD P9–P12、6104B P8。
- 測試：新 `tests/test_pwrdis_current.py`（H／L 分組、N6762A 改小檔再改回、其他模組不動、連續讀失敗停止、停止事件、capture 接上、報告文字、P7 Delay 列、第一個穿越）；`tests/test_pmeas_fixed.py` 改 Test ID 5 列數。

## 0.134 Test ID 3／4／5／10 加 BUSPG↑→RSTn↑ Δt；Test ID 12 列 VBUS 回 3.3 V 斜率（2026-12-15）

使用者：「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」「Brown out 要量 vin 返回時，VBus 掉電後反彈回來 3.3v 斜率」

- **BUSPG↑→RSTn↑ Δt**（Test ID 3 Ramp、4 Power Sequence、5 Reset、10 Margin）：
  - 每次擷取算輔 BUSPG 第一次 L→H、主 RSTn 第一次 L→H，Δt = RSTn − BUSPG（正值 = RSTn 晚拉高）。
  - > 1 V 算 H（同 BUSPG 拉低判讀）；拉高後要維持 ≥ 50 µs 才算，毛刺不算；Test ID 5 半掉電（一開始 H → 掉 L → 再拉 H）取再拉 H 那次。
  - log：「第 N 次 BUSPG L→H → RSTn L→H：Δt +x ms（BUSPG ↑ a ms、RSTn ↑ b ms，相對觸發）」；summary JSON 存 `pg_rst`。
  - 報告結果總表主要實測後面接「BUSPG↑→RSTn↑ +x ms」（多輪寫範圍）；判定說明補一句定義。只記錄不判。
  - 兩台各自觸發（時間不對齊）或輔沒觸發 → 不算；Ramp down／Power Off 沒有拉高 → 不列。
- **Test ID 12 VBUS 回 3.3 V 斜率**：原本的「回升」改名寫清楚 = VIN 回來後 VBUS 從低點回到標稱的 10–90 % 斜率（V/ms）。
  - 結果總表主要實測：「VBUS 回 3.3 V 斜率 x V/ms」（3 位有效數字）。
  - Brownout 各 case 預期 vs 實測表的實測欄也加上（含從幾 V 回到幾 V、10–90 % 時間）；log 同名。
  - U.2（EQ1）自動寫「回 12 V」。
- 測試：`tests/test_pg_rst_dt.py`（L→H 抓法、毛刺、半掉電、只算 Test ID 3／4／5／10、不同步不算、報告文字、12 V 標題）；`tests/test_brownout_reset.py` 改新名稱。

## 0.133 測試預估完成時間：開始後顯示在 DUT 規格按鈕旁（2026-12-15）

使用者：「測試進度預估完成時間，開始測試後，出現並放在 DUT 選項旁空白處」

- ② DUT 規格那一列：M.2／U.2 大按鈕、規格說明右邊的空白處，新增藍框，例如「⏱ 預估完成 20:49（剩約 27 分）　第 3 / 20 次」。
  - 還沒開始：不顯示、不佔空間。
  - 按 ⚡ ARB＋擷取 或「▶ 排程開始」後出現，每秒更新。
- 怎麼估：
  - 單次測試：剩下的次數 × 每次擷取時間。每次擷取時間先用排程同一套預估（有勾重開主機的估比較長），跑完第一個之後改用這次實際平均。
  - 排程：全部 Test ID 跑完的時間（同排程摘要的「全部預計 … 完成」），顯示「排程 1/2 · 第 3 / 20 次」。
  - 次數設 0（一直跑到停止）：顯示「沒有預估完成時間」。
- 結束：跑完變綠框「✓ 完成 21:15（共 27 分）」；按停止、掉盤停止、出錯變灰框「■ 已停止 21:10」；下次開始重新估。
- 測試：`tests/gui_smoke_simple.py` test_eta_next_to_dut，用 Xvfb 1920×1080 檢查：
  - 開始前沒顯示；開始後真的有顯示（winfo_ismapped＋寬 > 100）。
  - 跟 DUT 按鈕同一列、在按鈕右邊、沒超出那一列。
  - 文字有「預估完成／剩約／第 1 / 1 次」；跑完「✓ 完成」；排程「排程 1/1」；停止「■ 已停止」。

## 0.132 case ARB 的 Excel：每個 Test ID 一張工作表、case 都在同一張（一列一個點），全部 Test ID 一次匯入（2026-12-15）

使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」「每個 case 要在同一個 sheet」「Test id test case 分 sheet」

- 以前：
  - 「⇩ 匯出…」每個 case 一張工作表（Case01、Case02…）。
  - 一次只處理目前的 Test ID，改 7 個 Test ID 要匯出、匯入 7 次。
- Excel 格式改成每個 Test ID 一張工作表（「Test ID 3」「Test ID 11」…），那個 Test ID 的所有 case 在同一張，一列 = 一個 ARB 點：
  - 欄位：`Test ID｜Case｜條件｜Point｜步驟｜電壓 V｜停留 s｜Trigger｜已編輯`。
  - 同一個 Test ID＋Case 的列，就是那個 case 的 ARB，由上往下照順序跑。
  - 條件／Point／已編輯只寫在每個 case 的第一列（粗體）；case 一個淺底、一個白底。
  - 第 4 列表頭有篩選、凍結窗格；Test ID 欄留空 → 用工作表名稱的 Test ID。
  - 可以改電壓、停留、Trigger，也可以插入／刪除列。插入的列 Test ID、Case 留空 = 跟上一列同一個 case；停留可以帶單位（例 `3 ms`）。
- 新按鈕「⇩ 全部 Test ID…」（在「⇩ 匯出…」旁邊）：Test ID 3／4／5／10／11／12／13 的每個 case 存成同一個 Excel（`全部TestID_ARB.xlsx`），7 張工作表。
- 「⇧ 匯入…」：
  - 依每列的 Test ID＋Case，一次套回所有 Test ID 的各 case，同樣檢查 N6705 限制。
  - 沒改的 case 不標「已編輯」；log 列出各 Test ID 套了幾個。
  - 切到別的 Test ID，剛匯入的覆寫還在。
  - 舊格式照樣能匯入：0.100 每個 case 一張工作表 Case01…，套到目前的 Test ID。
- 「⇩ 匯出…」（單一 Test ID）也改成同一個格式（一張「Test ID 11」工作表）。
- 測試：
  - `tests/test_arb_xlsx.py`：一張「Test ID 11」、一列一個點、匯出再匯入點一樣、改格子讀到新值、插入列（Test ID／Case 留空、帶單位）接在上一個 case、Test ID 欄清空用工作表名稱、舊格式照讀。
  - `tests/test_arb_xlsx_all.py`：每個 Test ID 一張工作表、case 順序、讀回跟 CSV 一樣。
  - `tests/gui_smoke_simple.py`：「⇩ 全部 Test ID…」按鈕真的有顯示、同一列按鈕沒被擠掉；全部匯出 → 改 Test ID 5、11 各一個 case → 一次匯入兩個都套上 → 切到 Test ID 5 還在。

## 0.131 Test ID 11：「認不到時」設「停止」也先 link reset 再判（2026-12-15）

使用者：「check 現在測試」

- 實機 09:49（0.130）：
  - Case 1 OFF 10 ms：P7 VIN OFF 9.968 ms；BUSPG 拉低 14.2 ms 後回 H。
  - 8208 EXT 線還沒接 → 主強制擷取、reset 不確定（照設計）。
  - 主機開著認碟：u2agent 指令 30 s 逾時（碟沒回應）。
  - 「認不到時」= 停止 → 沒做 link reset 就停在第 1 個 case。
- 改：link reset 是 Test ID 11 流程的一部分，「停止」也做。
  - link reset 後認到 → PASS，繼續下一個 case。
  - 仍認不到 → 照「認不到時」處理：停止 = 留現場、不重開主機；記 FAIL、繼續 = 重開主機恢復。
- log／detail：Test ID 11 停止時改寫「VIN 回復後主機開著自動認碟 N 次認不到、link reset 後仍認不到 → 停止」，不再寫「等 0 s、rescan 0 次」。
- 輔觸發 log：主收輔 AUX OUT 時改寫「→ AUX OUT → 主 EXT 一起觸發」，不再寫「主照舊 RSTn ↓、兩台時間不對齊」。
- 測試：`tests/test_tid11_off_trigger.py`「停止」也 link reset：認到 PASS 不停；認不到停止、不重開主機。

## 0.130 Test ID 11：認不到先 link reset 再認碟；輔 AUX OUT → 主 EXT，兩台都在 OFF 那一刻觸發（2026-12-15）

使用者：（看到主機畫面 `nvme 0000:01:00.0: Unable to change power state from D3cold to D0, device inaccessible`）→ 兩個建議都「直接做」；「6104 aux out to 8208 ext 明天 cable 加上」

- **認不到先 link reset**（`nvmehost.link_reset`、`nvmecheck.AutoRescan.link_reset_check`、`capture._link_reset`）：
  - 實機 09:17：OFF 10 ms 後 DUT 沒 reset（RSTn 沒掉、PLP 接手），但主機讀碟的 PCIe config 全是 FF（device inaccessible）。
  - VIN 回復後主機自動認碟（含重試）認不到 → 測試主機對碟上一層 PCIe 埠做 Secondary Bus Reset（Bridge Control 3Eh bit 6 = 1 → 0，PCIe hot reset）。
  - 做法：先把碟從 PCIe 樹移除，再 setpci，等 1 s，然後 rescan、認碟。
  - 碟已從 sysfs 消失時，用 secondary_bus_number 找上一層 PCIe 埠。碟的位址用最近一次認到的。
  - link reset 後認到 → 記 PASS（12-15 使用者：「認到：記 pass，註明『link reset 後認到、不用重開主機』」），detail 註明，不重開主機就跑下一個 case；link 比開始前低照樣算降速／降寬 FAIL。
  - 仍認不到 → 照舊重開主機恢復。
  - 「認不到時」選「停止」→ 不 link reset、不重開，留現場。
  - Windows 測試主機不支援（只有 Linux u2agent）。
- **輔 AUX OUT → 主 EXT**（要多接一條 BNC：6104B 背板 AUX OUT ──BNC── 8208HD EXT；原本 8208 AUX OUT → 6104 EXT 照留）：
  - Test ID 11 輔 6104B 用 VIN ↓ 觸發，並把 AUX OUT 設成 Trigger Out。
  - 主 8208HD 改 EX10 0.5 V ↑ 觸發（8208HD datasheet：觸發來源有 Ext、Ext/10；HDO6000 操作手冊：AUX OUT 的 Trigger Out 可觸發另一台示波器）。
  - 兩台都在 OFF 那一刻觸發、時間對齊。主時基每個 case 跟輔一樣，跑完改回；程式中途關掉的話，下次開始擷取時改回。
  - DUT 有沒有 reset：看主 RSTn 觸發後有沒有掉到觸發前的 50 % 以下。
  - 線沒接（主收不到觸發）→ 第一個 case 主強制擷取、「reset 不確定」，log 提醒接線；之後的 case 主改回 RSTn ↓（同 0.129）。
  - 示範模式照舊。
  - 接線圖、接線步驟第 4 項加這條線。
- 報告：Test ID 11 判定說明加 link reset。
- 測試：`tests/test_tid11_off_trigger.py` 26 項。新增：
  - link reset 後認到記 PASS、不重開主機；「停止」不動現場；
  - 主 EX10、輔 AUX OUT 指令；線沒接改回 RSTn ↓；示範模式不用；
  - RSTn 判 reset；reset 不確定；
  - link reset 指令、錯誤、Windows 不支援；接線說明。

## 0.129 Test ID 11：主機在 OS 認到碟 → ARB → 主機不重開直接認碟；P7 改 Width−（VIN OFF 時間）（2026-12-15）

使用者：「P7 數值沒有抓到」「test id 11 進入 os 後，認到 disk，再做 arb 控制，再做認碟」「目的為 os 認到 disk 後，vin 不穩定再回復，驗證能否再認到 disk」

- **P7 沒抓到**（實機 08:57 Case 1 OFF 10 ms：6104B 畫面 P7 width(VIN) 顯示 ---、num 0；PC 算 10.01 ms）：
  - MAUI Remote Control and Automation Manual 的 PACU 參數表：「Width 50% positive slope WID」「Width 50% negative slope WIDN」→ Width 只量正脈衝。0.128 的 VIN 是負脈衝（3.3 V → 0 V → 3.3 V），所以量不到。
  - P7 改 Width−：用手冊的 `PACU 7,WIDN,C1` 設定（手冊只給 PACU 代碼，不猜 VBS ParamEngine 名稱）；讀回 ParamEngine 接受 WidthNegative／WidthN／WIDN。
  - PC 計算：WIDN = 50 % 下降 → 上升；WID 改回只量正脈衝（跟示波器一樣）。
  - 同一次 P4 VIN Rise PC 214 µs、示波器 35.65 µs（不一致）：OFF 10 ms 只佔畫面 2 %，PC 用的 2 % 分位落在邊緣上。→ 一群（中點以下或以上）不到 5 % 的窄脈衝，base／top 改用兩群各自的中位數（接近示波器直方圖取 top／base）；一般波形照舊。
- **Test ID 11 流程**：
  - 主機一直開著：不走 M.2「主機關著上電」，case 之間也不重開。
  - 每個 case：主機在 OS、認到碟 → ARB（VIN → OFF t → 回到 VIN）→ 主機開著 rescan 認碟。
  - 認到、link 不低於開始前 = PASS。
  - 認不到 = FAIL，不再算「重開後認到」PASS。「認不到時」設「記 FAIL、繼續」時，會重開主機恢復（DUT 一起重新上電），下一個 case 再從「在 OS、認到碟」開始；設「停止」就停在現場。
  - 其他 M.2 Test ID 照舊。
- 報告：Test ID 11 說明、判定說明改成上面流程。
- 測試：
  - `tests/test_tid11_off_trigger.py`（16 項）：新增主機開著流程 5 項（不走主機關著上電、ARB 後主機開著 rescan、認不到記 FAIL 不切換流程、認到 PASS、case 間不重開）。
  - `tests/test_pmeas_fixed.py`：P7 = PACU 7,WIDN,C1、讀回別名、PC Width−、窄脈衝 Rise 對得上示波器。

## 0.128 Test ID 11 ON-OFF-ON 改成 DUT 供電電壓 → OFF t → 回到供電電壓，觸發在 OFF 那一刻（2026-12-15）

使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t → 回 3.3 V（觸發在 OFF 那一刻）」

- ARB pattern（`arbtpl` SV11）：
  - 新：VIN（DUT 供電電壓）停「OFF 前 ON 停留」（預設 2 s）→ 0 V 停 OFF t → 回到 VIN 並保持（ARB 結束停在 VIN，DUT 繼續有電）。
  - 舊（0.127 以前）：0 V 2 s → VIN 維持 t → 0 V 2 s → VIN。
  - 參數「t ON 時間」改成「t OFF 時間（ms）」，值照用（例 10/20/…/1000）；「OFF 時間」改成「OFF 前 ON 停留」。
  - case 名稱改「OFF t 10 ms」等；舊 pattern 匯入／編輯過的 case（第一段是 0 V）不再套用，改用新 pattern。
- 觸發（`capture`）：
  - 輔 6104B 改用 C1 VIN 下降（標稱 95 %）自己觸發 = OFF 那一刻（同 Test ID 12）；主照舊 RSTn ↓。
  - OFF 比 PLP 撐住短 → DUT 不 reset、主不觸發 → 主強制擷取，輔波形照存（兩台時間不對齊，報告圖標註）。
  - 輔觸發點第 2 格（標準 0.05 s/div、Delay −0.15 s：前 100 ms、後 400 ms）；每個 case 依 OFF t 開時基，觸發後包住 1.3 × OFF t ＋ 100 ms（例 OFF 730 ms → 0.2 s/div）。
  - P Mean 兩台都取觸發前（OFF 前的 DUT 供電電壓）。
  - 拿掉舊的「學 OFF → RSTn ↓ 時間」與「Mean 取 VIN ON 那段」。
- 量測：
  - 輔 VIN Width 照留：LeCroy Width 看第一個轉態（HDO6000 操作手冊：第一個是下降 → 量下降到上升）→ 量到的就是 VIN OFF 時間；PC 計算改成同一規則。
  - 跑 Test ID 12 的 VIN dip 分析（VBUS 最低／反彈／回升、BUSPG、DUT 有沒有 reset、判讀）。
- 報告：Test ID 11 說明、判定說明改新 pattern；摘要「關鍵實測」改「VIN OFF x ms｜判讀」（舊資料照舊顯示 VIN ON／OFF→RSTn↓）。
- 測試：`tests/test_tid11_off_trigger.py` 改寫（pattern 三段、舊匯入不套用、時基、Mean 在 OFF 前、輔 VIN ↓ 觸發、Width = OFF 時間）。

## 0.125 N6705 下載 ARB 前先清掉舊錯誤、下載報錯自動重下載一次；斷線重做 case 時先等主機開機連回，不在開機自檢中途強制關機（2026-12-11）

使用者：「中止?」「為何第一個 case 又跑了」「示波器圖」

- 實機 log（PJ2 Test ID 10，第 22/70 次 = 第 2 輪 Case 8）：
  - 14:23:36「✗ 擷取停止（錯誤）：N6705 ARB 下載（CH1 User Defined）回報錯誤：-222 Data out of range；-420 Query UNTERMINATED」→ 整輪停掉。
  - 前一分鐘 N6705 USB 連斷兩次（14:22:29、14:22:33，VI_ERROR_NCIC），重連後對時做到一半失敗（VI_ERROR_RSRC_LOCKED）。
  - 錯誤留在 N6705 錯誤佇列，下一次下載的 SYST:ERR? 才讀到，被算成下載的錯。同樣的 Case 8 第 1 輪下載正常。
  - 13:18 儀器改接 USB hub 之後，35 分鐘 N6705 斷 9 次、6104B 也斷好幾次。
- `n6705.download`：
  - 下載前先把錯誤佇列的舊錯誤讀掉，log 照列（「⚠ N6705 下載 ARB 前，錯誤佇列有舊錯誤…→ 已清掉」），不藏。
  - 下載本身報錯 → 清佇列、重下載一次（ABOR:TRAN 起整組重送）；成功 log「✓ … ARB 重下載成功」。再錯 → 照舊停止（真的設定／儀器問題）。
  - SYST:ERR? 沒回應（斷線）→ 照舊交給斷線重連，不重下載。
- **斷線重做 case 時先等主機開機連回**（實機 14:36，重跑的第 1 個 case）：
  - 14:36:42 第 1 次 arm 時 6104B USB 斷線 → 照設計先讓主機開機，6104B 重連後重做第 1 次（所以第 1 個 case 跑了兩次）。
  - 14:36:50 重做時，新的「主機關著」流程看主機沒連著（其實剛按開機 4 s、正在開機自檢，上一個開機流程還在等它連回）→ PWR_SW 長按 10 s 強制關機。開機自檢中途斷電，容易卡 Q-code（記憶體 training）。
  - `capture._wait_prev_boot`：開始新的關主機流程前，上一個開機流程還沒做完 → 先等它做完（主機連回，最多 420 s；按 ■ 停止馬上停），之後照常 OS 關機。log「⏳ 第 N 次：上一次開機流程還在等主機開機連回 → 等它做完再關主機」。
  - 擷取中斷線、未觸發換下一個，這兩條路會留下還在跑的開機流程；正常流程認碟時已經等完，不會多等。
- 示波器圖（第 1 個 case 85 % = 2.805 V，看不到 VIN 上電）：不是時基跑掉。6104B 是 Timebase 0 ms、50 ms/div，觸發點在正中間，跟設定一樣。
  - 8208HD 觸發前，各 rail 每約 5 ms 開關一次（DUT 反覆重啟），約 −14 ms 才穩住，接著 RSTn ↑。
  - 觸發是 RSTn ↑：ARB 14:37:07 上電，觸發在 14:37:09.9，VIN 上電在觸發前約 2.6 s，超出 6104 前 250 ms 的畫面。所以整段 VIN 都是高的，前段還有跟 rail 開關同步的突波。
  - 程式不改。
- 操作手冊「常見問題」加一列：儀器常斷線 → N6705、兩台示波器直接插中控電腦 USB，不要經過 hub。
- 測試：
  - `tests/test_n6705_stale_errors.py`（新，6 項）：實機那次的舊錯誤（-222、-420）清掉、log 列出、照常下載＋啟動；下載報錯一次 → 重下載成功；每次都錯 → 只重試一次就停；沒回應不重試；沒給 log 的舊呼叫方式照用。
  - `tests/test_redo_waits_boot.py`（新，3 項）：斷線重做時，第 2 個關主機流程在第 1 個開機流程做完後才開始；正常流程不多等；等的時候按停止馬上停。

## 0.124 HTML 檔名跟資料夾一樣（含同天再跑的 `_2`）；接線圖放摘要頁表頭下方；Test ID 10 輔 6104B 觸發點置中（2026-12-11）

使用者：「為何資料夾／html 檔名沒照 rule」「接線圖也要附到 html 內」「Test ID 10 · 25 °C 這個 6104 波形都偏右了」。

- **HTML 檔名 = 資料夾名 ＋ `.html`**：同一天再跑，資料夾是 `…_20261211_2`，HTML 以前還是 `…_20261211.html`（兩輪報告同名，放一起會互蓋）→ 現在是 `…_20261211_2.html`。
  - 資料夾名不是這條規則（舊資料夾、自己改過名）→ 照舊用規則名。
  - 重產（📄 匯出 HTML）時，0.124 前在 `_2` 資料夾產生的舊名報告會改成新檔名，不會留兩份。
  - `report.report_path()`。
- **接線圖放摘要頁表頭下方**（使用者選的位置，一打開就看得到）：標題＋判定、DUT 那一行下面，結論、結果之前。
  - 跟附錄「測試環境照片」第一張同一張圖、同一句圖說；附錄照舊。可點圖放大。
  - All in Test 共用的 `write_summary` 沒有「摘要放圖」的參數，All in Test 要等本工具實機驗證完才改 → 報告寫好後插進摘要段，用既有的 `figure.tblimg` 樣式。
  - CSS、其他段落、表格、收合、列印都不動（測試比對：拿掉這段之後跟原本一字不差）。
  - 這一輪沒有接線圖（0.117 以前的 run）→ 不放。`report.summary_wiring()`。
- **Test ID 10 輔 6104B 觸發點改到正中間**：0.05 s/div 不變，Delay −0.1 → 0 s。
  - 觸發點第 3 格 → 第 5 格：觸發前、後各 250 ms（原本前 150 ms、後 350 ms；實機兩輪觸發後 350 ms 幾乎都是平的）。
  - BUSPG 在 RSTn ↑ 後超過 250 ms 才拉低，會落在畫面外。
  - 主 8208HD 不動；跑完照舊改回原本的時基。`capture.SLAVE_TB_STD["SV10"]`。
- 測試：
  - `tests/test_summary_wiring.py`（新，5 項）：位置在表頭下、結果前；跟資料夾的接線圖同一張；附錄照舊；重產不會插兩次；沒有接線圖不放；其他內容一字不差；有資料來源提醒時排在提醒後面。
  - `tests/test_run_folder_name.py` 加 4 項：`_2` 檔名、第一輪不變、舊名改名、非規則資料夾。
  - `tests/test_slave_tb_pending.py`：Test ID 10 標準時基改 Delay 0（觸發點第 5 格、前後各 250 ms）。

## 0.123 主機列加「⏻ 關機…」；重開流程知道主機關著就不長按；💡 PWR_SW 按「是」那一刻再確認主機連線（2026-12-11）

使用者：「現在relay 開不了機」（換 Intel 主機 ASUS ROG STRIX Z890-A＋Core Ultra 7 265K 之後）、「再加一個關機」。

- 實機 log：
  - 10:56:40 💡 PWR_SW：問「要點嗎？」的時候主機還連著，就定成按住 5 s；使用者按「是」之前（10:56:35）主機已經斷線 → 按住 5 s 把主機強制關掉。
  - 10:57:13 重開流程看主機沒連著，先長按 10 s。但主機已經關著，電源鍵按住 = 先開機、約 4 s 後又被強制關。
  - 10:57:28 短按才開機成功（10:58:39 連回）。
- `hostpower.pwrsw_reboot_cycle`：主機沒連著時，如果程式知道主機關著（`host_known_off()`：長按、💡 按住 5 s、OS 關機做完之後還沒開機）→ 不長按，直接短按開機。
  - 其實開著卡住的話，`retry_after_s` 之後照樣長按＋短按重開，救得回來。
- `gui`：
  - 💡 PWR_SW：按「是」那一刻再看一次。主機已經沒連線、或程式知道主機關著 → 改短按 0.5 s，log 寫原因。
  - GUI 看到主機連上就清掉「主機關著」（使用者自己按電源鍵開機也算）。
- 「⏻ 關機…」（④ 主機列，「⏻ 重開主機…」右邊）：只關機、不開機。
  - 主機連著 → OS 正常關機（Linux systemctl poweroff／Win11 shutdown），等連線斷、再等 15 s 關完。
  - 關機指令送不出去、或 60 s 連線還沒斷 → PWR_SW 長按強制關機。
  - 主機沒連著 → 程式知道已經關著就只跳說明、不按；不知道 → 問過再長按強制關機。
  - 要開機 → 💡 PWR_SW（主機關著時是短按）或「⏻ 重開主機…」（知道關著時直接短按）。
  - `hostpower.pwrsw_shutdown_cycle`／`pwrsw_shutdown`；沒設 PWR_SW 也能做 OS 關機。
- 測試：`tests/test_host_off_guard.py` 加 14 項（關機 6 項、關機按鈕 3 項，含按鈕真的顯示：`winfo_ismapped`、實際大小、在「⏻ 重開主機…」右邊）。
  - 重開流程：知道關著只短按；狀態不明照舊長按＋短按；以為關著其實卡住時，retry 救回。
  - 💡：按「是」時已斷線改短按；連著照樣按住 5 s。
  - 既有重開測試每次先清掉「主機關著」（全域狀態，避免測試順序影響）。

## 0.122 主機關著時按「長按」先問；繼電器讀回不在按鍵中途讀；BUSPG 晚放開不再標「release ⚠ 偏高」（2026-12-11）

使用者：「case6 有問題」「主機沒反應」「發現都會停在29」「一樣停在29」（換系統碟）。

- 實機 log（PJ2 Test ID 10 第 1 輪 Case 6 100 % = 3.3 V）：
  - 08:53:27 PWR_SW 短按開機後 180 s 都連不上。ETH SSH 一直回「Error reading SSH protocol banner」：port 22 有接、sshd 沒回應 = 已經進 Linux、卡在開機途中（不是卡 BIOS）。08:56:28 判 FAIL，自動救長按 10 s 關機。
  - 08:56:41 又手動按「PWR_SW 長按 10 s」，但主機那時已經關著：電源鍵按住 = 先開機、約 4 s 後被強制關，AM5 記憶體 training 被打斷。之後開機都停在 Q-code 29（換系統碟也一樣：29 在讀硬碟之前）。
  - 08:56:42「⚠ PWR_SW（CH1）讀回吸合（= 電源鍵一直按著）→ 先拔插繼電器 USB」是手動長按正按著時讀的 → 誤報。
  - 08:53:25「BUSPG ↑ 時 VBUS 3.311 V（release ⚠ 偏高）」：BUSPG 在 VBUS 到頂後約 3 ms 才 ↑（Case 4、5 也一樣，只是 VIN 剛好落在 release 範圍內，所以顯示 ✓）→ 那一刻的 VBUS ≈ VIN，不是門檻點。
- `hostpower`：
  - 記住主機關著：長按（自動救、手動、💡 按住 5 s）放開、OS 正常關機做完 → `host_known_off()`；短按開機就清掉（GUI 看到主機連著也清掉）。
  - `relay_health` 先等正在做的繼電器動作做完（最多 20 s）才讀，按鍵中途不讀；一直在動作就這次不報。
- `gui`：暫停視窗按「PWR_SW 長按」時，如果程式知道主機關著、又沒連線 → 先問：
  - 是：改短按開機（建議）
  - 否：照樣長按（主機其實開著卡住）
  - 取消：都不按
  - 問的時候暫停視窗（topmost）先放下來，問題視窗不會被蓋住；答完再放回最上層。
- `wavecheck.plp_events`：BUSPG 轉態「不是門檻點（settled）」的判斷改成兩個條件都要成立：
  - 轉態前 VBUS 已經在那一刻的值 ± max(0.05 V, 3 %) 內待了 ≥ 0.5 ms；
  - 之後 VIN 不再往上（漲幅不超過 max(0.05 V, 2 %)）。
  - 結果：
    - 上電步階、brown-out 回來（BUSPG 晚放開）→ 報告這一列歸到「VBUS 早就穩了才拉高 = BUSPG 晚放開，不是門檻點，不比」，不再標 ⚠ 偏高。
    - 慢斜坡（Test ID 3）、階梯往上（Test ID 5 半掉電回升）：轉態時 VIN 還在爬 → 照舊當門檻點比對。以前「0.5 ms 內變化 < 10 mV」的規則反而會把 200 ms 慢斜坡誤判成「早就穩了」。
  - 報告版面沒動，只是數值改歸到「不比」那一欄。
- 「主機關著上電」case 的 180 s FAIL（使用者 12-08）、自動救流程都沒改。
- 測試：新增 `tests/test_host_off_guard.py`（16 項）。其中一項真的跳出問題視窗，確認 `winfo_ismapped`、408×350、疊在暫停視窗上面（`wm stackorder`）；拿掉「放下來」那行，這項就會失敗。

## 0.121 測試主機開機慢（AM5 記憶體 training）時，不要太早強制重開（2026-12-11）

使用者：「bios=29」「現在bios=29/30」「可以連上比較久」。

- 實機 log：測試主機是 ASUS ROG STRIX X870E-E＋Ryzen 7 9700X（AM5、DDR5）。08:26「⏻ 重開主機」開機 120 s 沒連回 → 長按強制關機再開 → BIOS 停在 Q-code 29／30（記憶體 training）。
  - 開機被強制中斷後，下一次開機 BIOS 會整套重做記憶體 training，要好幾分鐘。120 s 就再強制關機 = 又打斷 training，越救越久。
- `hostpower`：
  - `RETRY_AFTER_S` 120 → 240 s：開機 4 分還沒連回才強制重開。
  - `BOOT_S` 240 → 300 s、`PWRSW_BOOT_S` 180 → 300 s：強制關機後那次開機最多等 5 分（同使用者 12-09「最多等 5 分」）。
- 「主機關著上電」case 的「180 s 沒認到碟 = FAIL」（使用者 12-08）沒改。
- 測試：`test_hang_popup_pwrsw`、`test_rescue_takeover`、`test_relay_state_guard`、`test_reboot_*` 照常通過（用參數帶時間，不受預設值影響）。

## 0.120 單 port 繼電器：PWR_SW 通道超過板子路數直接講清楚／自動改 CH1；💡 主機關著只短按（2026-12-11）

使用者：「等會安排單 port pwrsw relay 接法測試」「PWR SW 沒反應」「起來後，又馬上 power off」。

- 實機 log：換成單 port 板（USBRelay1）後 UI 還選 CH2 → 「USBRelay CH2 讀回與設定不符」，再空等 45 s 掉線重連才報錯。
  - `hostpower.open_relay` 連上先看板子有幾路（`relay_channels`：USBRelay1／2／4／8 看產品名、DLL 看裝置類型；讀不到 = 不擋），通道太大 → `RelayChannelError`，不送指令。
  - 💡 PWR_SW 遇到板子只有 1 路 → 自動改 CH1，log／狀態列寫「再點一次 💡」；開始擷取前也檢查一次（`_relay_ch_check`）。
- 開了又關：
  - 有一次「接法」選 NC，測完 relay 停在吸合 = 電源鍵一直按著，主機開機約 4 秒後被強制關機。
  - 💡 一律按住 5 秒，主機關著時也會開機後又被強制關機（電源鍵按住 4 秒以上）。
  - 改成：主機開著（有連線）才按住 5 s；沒連線（關著）只短按 0.5 s（同「PWR_SW 短按（開機）」）。確認視窗寫清楚會怎樣。
  - 接法選 NC → 確認視窗先警告（繼電器板沒通電時等於一直按著電源鍵；PWR_SW 請接 NO）。
- 測試：`test_relay_state_guard.py` 新增 `RelayChannelCountTest`（單 port 擋 CH2、不送指令；4 路擋 CH5；讀不到路數不擋）、`test_blink_host_off_short_press`；`test_blink_5s_texts` 改新文字。

## 0.119 Test ID 5 Reset 觸發：M.2（PJ2）的 RSTn 也改用 VBUS 比，跟 U.2（EQ1）一樣（2026-12-11）

使用者：「Reset 量測 eq1 是跟著 vbus」。

- PJ2 的 nRESET 來自 RT5147，它的 AVIN 接在 VBUS（P_VIN_3V3 = MP5519 BUS）上，所以跟 EQ1 的 R3150 一樣是看 VBUS。
  - VIN 往下會先過 MP5519 VBUS_DET（2.74–2.91 V），PLP 接手把 VBUS 撐住；要等 PLP 放完、VBUS 掉到 AVIN UVLO（2.4–2.6 V）才 reset。
  - 0.116 用那一刻的 VIN 比，PLP 先接手時只能看「≤ UVLO max」；PLP 撐得比較久時 VIN 還在 2.6 V 以上，會誤標「⚠ VIN 還在 UVLO 以上就 reset」。
- 改法（`designref.plp_spec` PJ2 `rst_node = "VBUS"`；`report.reset_trip_table` 兩個 DUT 共用）：
  - RSTn 拉 low 用轉態那一刻的 VBUS 比 AVIN UVLO ↓；拉 high 看 VBUS 有沒有過 SYSMON min。
  - PJ2 不比 release delay：SYSMON 範圍寬（2.725–3.1 V），nRESET 是上電完（CORE POK）再等 8 ms，不是從固定電壓算起。
  - 實測欄多列「當時 VIN」（兩個 DUT 都是），12-10 要的 VIN 紀錄還在。
  - 一頁式關鍵實測：有 VBUS 時寫「RSTn（VBUS） ↓ …／↑ …」。
  - **Reset 觸發放大圖**（使用者：「會有 VBus reset 觸發電壓說明嗎」→「要」；`figs.reset_zoom_png`、`capture._reset_zoom`）：
    - Test ID 5 每個 case 一張 `<序號>_Reset觸發_VBUS.png`，RSTn ↓／↑ 各一格（上下排；Falling／Rising case 只有一格）。
    - 圖最上面是結論（使用者：「圖上方要結論：VBus-reset 觸發說明」）：「結論：Reset 跟著 VBUS 觸發（RT5147 AVIN 接 VBUS／R3150 看 VBUS）」，每個轉態一行寫 VBUS 值在不在門檻內、當時 VIN（VIN 還在門檻以上就註明觸發點是 VBUS）；全部在範圍內綠框，有超出橘框（只記錄，不判 FAIL）。
    - VBUS（＋VIN 淡色）疊 RSTn（右軸），圓點標 RSTn 轉態那一刻的 VBUS 與當時 VIN，色帶＋虛線是 Reset IC 門檻（AVIN UVLO／SYSMON、−VDET／+VDET），標題寫 ✓／⚠。
    - 拉 low 自動放大到 VBUS 從 PLP 穩壓垮下來那一段。
    - 圖上寫資料來源（使用者：「所以可以說明使用示波器 csv 畫出來」）：「資料：示波器存下的波形 CSV（輔 6104B C1 VIN／C2 VBUS、主 8208HD C8 RSTn），PC 繪圖（不是示波器實圖）」。
    - **delay 兩段都標時間**（使用者：「EQ1 reset ic 有 release delay time／reset delay time，那段也要標記時間出來」「PJ2 reset 輸出不確定有無 release/reset delay」）：
      - reset delay = VBUS 過拉 low 門檻 typ → RSTn ↓；release delay = VBUS 過拉 high 門檻 typ → RSTn ↑（RSTn 時間取邊的 50 %）。
      - EQ1（R3150，DesignSpec_MD 線路圖 CR = C491 沒上件、CD = C492 2.2 nF）：reset delay 只記錄（沒有外加延遲）；release delay 對設計 22 ms（14.3–30.8 ms，`plpparams.delay_lim`）標 ✓／⚠。
      - PJ2：不確定有沒有 delay → 兩段都只記錄、不比。VIN 階梯往上時從「VBUS 最後一階」算到 RSTn ↑（`wavecheck.last_step_up`；從 SYSMON typ 算會把等下一階的時間也算進去）。
    - **RSTn rise／fall time**（使用者：「Reset rise/fall time 也要標記」；`wavecheck.edge_time`）：每一列右邊一格 RSTn 邊放大，標 10 %／90 % 與時間；邊只跨不到 2 個取樣時寫「≤ 2 個取樣間隔（量不出更細）」。
    - 報告 Test Result Waveform 每格在合併圖下面多這張；每一次擷取的附圖也有。
  - 0.116 以前沒有 VBUS 的資料，退回用 VIN 舊比法，量法欄註明「退回用 VIN」。
  - Case 3 量測重點改寫成「BUSPG／RSTn（VBUS）拉 low、拉 high 觸發電壓」，U.2 寫 SGM41664（原本 U.2 也寫 MP5519）。
- capture 本來就每次記 `fall_vbus`／`rise_vbus`（0.117 起），0.117／0.118 的資料重產報告就會用 VBUS 比。
- 測試：`test_spec_compare.py` 新增 `test_pj2_rstn_on_vbus`；`test_brownout_reset.py` 新增 `test_trip_volts_pj2_rstn_on_vbus`、關鍵實測 VBUS、`test_reset_zoom_png`（一格／兩格、沒 VBUS 不畫、報告兩處都有）、`test_reset_zoom_conclusion`（圖上方結論）、`test_edge_time`（RSTn rise／fall time）、`test_eq1_reset_delay`（EQ1 reset delay）、`test_reset_zoom_png_eq1_delay`；PJ2 階梯 release delay（最後一階 → RSTn ↑ 10 ms）。
- 順手把一直沒過的舊測試修好，全套測試 0 失敗：
  - `test_slave_first.py`：0.117 把 PWRDIS 加進 `SIGNAL_ORDER`（排序用），`rails.all_names()` 預設清單改成不列只在 Test ID 13 換上的 PWRDIS。
  - `test_summary_case_table.py`：期望值還是 0.083 的「認碟」一欄，改成 12-10 現行版面（N 輪認碟符號／PCIe link／關鍵實測）。
  - `gui_smoke_simple.py`、`gui_dut_fields.py`、`gui_tid10_chamber.py`：直接 `python tests/xxx.py` 跑時找不到 `scope_wave_saver`，補 repo 路徑（同 `gui_wiring_report.py`）。

## 0.118 Test ID 3 Ramp：量 10–90 %、另給換算 0–100 % 跟設定 t1 直接比（2026-12-11）

使用者：「Ramp 打出來跟量測有差異 正常嗎」「所以要取 0-100？」。

- 設定 t1 是 0 → 100 %，工具量的是 VIN 10–90 %，線性斜坡本來就約 0.8 × t1。
  - 不改成直接抓 0／100 %：起點、終點有雜訊、轉角會圓，抓起來不準。
- 照樣量 10–90 %，另給換算 0–100 %（÷ 0.8）跟設定 t1 的差（`figs.slew_rate` 多 `t0100_ms`；info.json 多 `t1_ms`、`t1_dev_pct`）：
  - log：「10–90 % 2.64 ms → 換算 0–100 % 3.3 ms，設定 t1 3.3 ms，差 +0 %」。
  - 報告一頁式關鍵實測：「VIN 0–100 % 換算 …（10–90 % …）」。
  - Rail 時序整理多一列「VIN 0–100 % 換算 (ms)」。
  - 舊資料重產時用 10–90 % ÷ 0.8。
- 「模組跟不上斜坡」的 ⚠ 也改用換算值說明，並提醒 ② 輸出通道改選高效能模組那一個（例 N6754A）、限流不要設太低。
- 測試：`test_ramp_down_vbus.py` 新增 `Ramp0100`（對得上 t1／模組太慢）；`test_tid3_ramp_capture.py` 加換算值。

## 0.117 主畫面給非工程人員用：右半部拿掉、大字認碟結果與測試進度、DUT 規格 M.2／U.2（對 PJ2／EQ1）、接線圖進報告；Test ID 13 C4 自動改 PWRDIS（2026-12-10）

使用者：「這個程式會給非工程人員使用，很多地方要直覺操作」。

- **主畫面**
  - 右半部（波形／實機畫面、Rail 時序表、NVMe 認碟表）拿掉，左邊設定佔滿整個寬度（使用者：「UI 右半部可以全部拿掉。不會仔細看！主要認碟資訊要明顯」）。
    - 元件照建，報告、存檔照舊。不再抓即時截圖，只留 3 秒一次心跳；波形縮圖、設計對照圖也不畫。
    - 要恢復右半部：`gui.RIGHT_PANE = True`。
  - **頂列大字認碟橫幅**：判定上色（✓ 認碟 OK 綠、⚠ WARN 黃、✗ FAIL 紅），顯示型號／序號／容量／FW／Gen×Lane、第幾次、更新時間。
  - **測試進度條**（使用者：「測試時 test case 可以自動滾動往下拉並顯示目前測試 case」「不然不知當下測試進度到哪」）：測試中才出現，在認碟橫幅下面。
    - 內容：排程第幾項、Test ID、Case 第幾個／共幾個、條件、第幾輪、狀態與經過時間。
    - case 表會捲到目前那一列，整頁也會捲到看得到那一列；目前那列放在表的上 1/3，接下來的 case 也看得到。
    - 只在換 case 時捲動，不會跟手動捲動搶。case 表標題列也有大字「▶ 目前 Case n（第 k／N 個）」。
  - 「Test ID 排程」那一排改成淺藍底框、大字，「▶ 排程開始」改用主要按鈕樣式（使用者：「加入排程那排也要明顯」）。
  - 點 Test ID 按鈕時 case 表馬上換（不等 250 ms 參數刷新）。
  - 「循環 N 次」移到 case 表標題列（使用者：「循環次數可以移至 test case 那行」）；自訂 ARB 沒有 case 表 → 循環留在「結束 / 停止」那一行。
  - 「結束 / 停止 →」三個選項（使用者：「這個要改為 ON 嗎？」「或回到板子電壓預設」「好 照你建議」）：
    - **輸出 OFF（建議）**：預設，照舊。
    - **回到標稱 VIN（DUT 繼續有電）**：新的；M.2 3.3 V／U.2 12 V，Test ID 13 是 DUT VIN 照供、PWRDIS 回 L（`capture._end_nominal`）。
    - **維持最後電壓（工程用）**。
    - 選單有滑鼠提示說明三個差在哪；舊設定檔的「輸出 OFF」「維持最後電壓」自動對應。
  - ④ 自動認碟的說明文字放不下就換行（以前在 1920 寬會被切掉一段）；`gui_audit_text_clip` 現在 0 處。
  - 輸出通道按鈕改小（一行「CH3 N6762A」），DUT 規格按鈕改大（使用者：「輸出通道可以改小，formfactor 改大」）。
  - **CH2／CH4 刪除**（使用者：「目前 6705B/C 都只有 CH1/CH3」）。
    - 輸出通道只有 CH1、CH3；舊設定存 CH2／CH4 → 當 CH3。
    - Test ID 13 的 PWRDIS 通道、DUT 供電通道也只接受 CH1／CH3（`gui.ARB_CHANS`）。
  - 「加入實測環境圖…」只留頂列那一組（使用者：「有兩處重複」「留上面那個」「加入圖片不用顯示太大區域，不然底下會變很擠」）。
    - ① 裡的照片面板拿掉。
    - 點「已選 N 張」另開小視窗：看縮圖、改說明、移除單張（同一份清單）。
- **DUT 規格選單**（② 最上面兩顆大按鈕）：使用者「增加 U2／M2 選單，spec U2 對比 EQ1、M2 對比 PJ2，記得 VIN 電壓要對應不同 form factor 輸入」「可參考 All in Test」「這樣 U2 reset 電壓要改？margin 也是」。
  - 選了一次換掉各 Test ID 跟 form factor 有關的欄位（`arbtpl.ff_params`；數值照 All in Test `dutspec`／`resetprofile.PARAMS`／`vinsv.MARGIN_TEXT`）。
    - **M.2（PJ2）**：
      - VIN 3.3 V
      - Test ID 5：Falling 3.3→2.3 V、Rising 0→3.3 V、0.1 V／階；半掉電 3.3→2.6→3.3 V、20 mV／階
      - Test ID 10 margin：90／92.5／95／100／105／107.5／110 %
    - **U.2（EQ1）**：
      - VIN 12 V
      - Test ID 5：Falling 12→4 V、Rising 0→9 V、0.5 V／階；半掉電 12→7.5→12 V、0.1 V／階
      - Test ID 10 margin：80–120 %，每 5 %（9.6–14.4 V）
  - 每次開程式預設 M.2。上次是 U.2 → 參數改回 M.2；本來就是 M.2 → 不動（保留改過的欄位）。All in Test 的 `u2core.dutspec` 也設成同一個。
  - **M.2 安全鎖**：選 M.2 時，下面兩種都拒絕：
    - ARB 任何一點、Test ID 13 DUT VIN 或電源手動 > 6 V
    - 選了 M.2 但參數還是 12 V
    - 錯誤寫在 ② 紅字。
  - 擷取中不能換。
- **Test ID 12 Brownout case 5–10 依 DUT 規格**（使用者：「Brown out 也要針對 SGM PLP spec 做調整」「記得要調整給 EQ1 U.2 用」）：`arbtpl.ID12_EXTRA` 改成兩組、`id12_extra(vin)`。

  | Case | M.2（PJ2 MP5519） | U.2（EQ1 SGM41664） |
  |---|---|---|
  | 5 | 3.0 V 100 ms：高於 VBUS_DET | 10.8 V 100 ms：高於 VBUS_DET 與 release |
  | 6 | 2.8 V 100 ms：VBUS_DET 內，臨界 | 8.5 V 100 ms：VBUS_DET 8.11–8.83 V 內，臨界 |
  | 7 | 2.5 V 3 ms | 7.5 V 3 ms：高於 R3150 −VDET |
  | 8 | 2.5 V 100 ms：短於撐住（約 114–158 ms） | 7.5 V **10 ms**：短於撐住（EQ1 約 18–26 ms @3 A） |
  | 9 | 2.5 V 300 ms | 7.5 V 300 ms |
  | 10 | 0.5 V 10 ms | 1.8 V 10 ms |

  - VIN 不是標稱（例 M.2 板 5 V）→ 照那組比例。
- **spec 對比：U.2 對 EQ1**（`designref.plp_spec(12)`；數值從 All in Test `plpparams.calc(Design())`、`resetprofile.PARAMS["U2"]` 算，讀不到用備用值）。
  - **SGM41664 實測／spec 對比**（M.2 照舊是 MP5519 表；`mp5519_tables` 名稱沿用）：
    - VBUS_DET 8.108–8.829 V、VBUS_REG 8.909–9.749 V、BUSPG release 9.195–10.233 V
    - PLP 接手瞬間 VBUS 最低要高於 R3150 −VDET 6.09 V
    - BLKFET 開啟延遲 t_DLY：VIN 過 VPORR 8.4 V 起算，25 ms ＋ soft-start 的 0→10 % = 26.65 ms
    - VBUS soft-start t_SS 16.47 ms × 0.8 = 10→90 % 13.18 ms
    - 撐住時間照 EQ1 設計（C_STR 1800 µF）
  - **Reset 觸發表**：BUSPG 比 SGM41664 門檻。R3150 Reset IC 看的是 VBUS，所以 RSTn 改用轉態那一刻的 VBUS 比：
    - 拉 low 比 −VDET 5.91–6.09 V
    - 拉 high 要等 release delay，另列「VBUS 過 +VDET 7.2 V → RSTn ↑」的時間，對設計 22 ms（C_D 2.2 nF）
    - capture 每次多記 `fall_vbus`／`rise_vbus`／`rise_delay_ms`（`wavecheck.level_at`、`last_cross_up`）。
  - **Brownout 各 case**：U.2 改用 SGM41664 的 SYS[5]（REG0x10）判讀：
    - 0（預設）＝ VIN 回來繼續 Buck 到 VSTR 放完才 POR → reset
    - 1 ＝ 離開 Buck、由 VIN 充 CBUS → 不 reset
    - M.2 照舊 QPOR 00／01。
  - **EQ1 rail 實測／spec 表**（`report.rail_spec_tables`；PJ2 那兩張照舊）：
    - 穩態電壓照 `dut_power/U2_12V_PowerIC_DesignSpec.json`
    - 上電順序照 All in Test `designspec.SEQ_ORDER_UP`（PG 串接：CORE → DDRVPP → GPIO → DDRIO／NFIO／NFCORE／PHYIO 同時），每個 rail 要在前一組之後開始
    - soft-start 對 `SOFTSTART_RANGE_MS`
    - RSTn 列最後一組 DC/DC 之後多久（設計圖標示 ~14 ms，只參考）
    - info.json 改存 `rail_spec`（含 DUT）。
- **PJ2 rail 實測／spec 表**（使用者：「PJ2 要」）：
  - 穩態電壓對 RT5147／TPS62826 設計範圍（Test ID 10 已有 DC 表 → 不重複）
  - 上電時序以 CORE 開始為 0：RT5147 time slot 差 ≤ 1 格（0.25 ms）算對得上；NFIO、RSTn 列 Δ
  - soft-start 對設計 max
- **Test ID 13：輔 C4 改 PWRDIS**（使用者：「Pwrdis 時候 IBUS 改為勾 pwrdis io（ch3）」「Pwrdis 頁面說明探棒通道變動」；21:04「目前 IBUS 是關閉通道的，我想預設給測 PWRDIS 再打開用通道名＋Label：PWRDIS，其他時候留給其他 Test ID IBUS 預料用」）。
  - 擷取設定 C4 名稱 PWRDIS、單位 V；`rails.names_for`。
  - 開始時：
    - 輔示波器 C4 關著 → 打開（`C4:TRACE ON`，讀回確認）
    - 通道名稱＋Label 寫 PWRDIS
  - 整輪跑完（含停止、出錯）改回 IBUS＋關閉（`capture._slave_names_restore`）。斷線沒改回 → 下一個 Test ID 開始時改回。C4 本來就開著（接了 IBUS 電流探棒）→ 不動開關。
  - 報告通道對照、合併波形、邏輯門檻都用 PWRDIS。Test ID 13 頁面多一行黃字說明探棒變動。
- **每個 Test ID 的報告多一張環境儀器連線圖**（使用者：「每個 test id 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」）。
  - 依這輪設定畫（新 `wiringspec.py`，用 All in Test 共用 `u2core.wiring`）：
    - N6705 哪個通道打什麼（Test ID 13：CH1 DUT VIN、CH3 PWRDIS）
    - 主 8208HD／輔 6104B 各通道與 MASTER → SLAVE BNC
    - USB 繼電器 PWR_SW
    - 中控 PC ⇄ 測試主機 ⇄ PCIe
  - 開始擷取時在主執行緒畫成 SVG，存進整輪資料夾（`接線圖.svg`、run_info.json `wiring`）。
  - HTML 報告「測試環境照片」第一張就是它，「加入實測環境圖…」加的實拍照片接在後面。
    - 報告版面不動（write_summary 本來就有這段）。
    - 重產舊資料夾用那一輪自己的圖；0.117 以前的資料夾沒有圖 → 不放。
- **連線接線圖操作說明**（使用者：「實測環境圖旁多一個連線接線圖操作說明，點開後彈開視窗說明」）：頂列「加入實測環境圖…」旁邊的按鈕，開視窗：
  - 上面：目前設定的接線圖。
  - 下面：1–7 步接線說明（N6705、主／輔示波器、BNC、USB 繼電器、測試主機、實拍照片與報告）。
  - 中間可拖曳分隔（`u2core.panesplit`）。
- 修正：All in Test `u2core.wiringart` 的儀器照片快取用 Canvas 路徑當鍵，同一個程式重開過視窗時會拿到舊 Tk 的圖、整張接線圖畫不出來。這邊畫之前先清掉不屬於目前 Tk 的快取；All in Test 那邊之後再修。
- 測試：
  - 新增：
    - `test_pj2_rail_compare.py`（PJ2／EQ1 rail 表）
    - `test_pwrdis_probe.py`（C4 打開／改回／沒改回下一輪補／本來開著不動）
    - `gui_smoke_ff_banner.py`（右半部拿掉、橫幅、DUT 規格、安全鎖、重開回 M.2、按鈕大小）
    - `gui_wiring_report.py`（接線圖 spec、登記、報告圖在照片前面、舊資料夾不放）
    - `gui_smoke_progress_wiring.py`（照片按鈕只一組、說明視窗、排程列、自動捲動與進度條）
  - 修改：
    - `test_spec_compare.py`：EQ1 數值、U.2 Reset 用 VBUS、SYS[5] 判讀
    - `test_testid_arb.py`：U.2 case 5–10、`ff_params`
    - `test_tid3_ramp_capture.py`：接線圖存檔、報告
    - `test_tid13_pwrdis.py`：只有 CH1／CH3
    - GUI 測試改成右半部不顯示

## 0.116 Brownout 10 個 case＋VBUS／BUSPG 記錄、輔用 VIN ↓ 自己觸發；Test ID 5 半掉電量 BUSPG／RSTn 觸發電壓；Test ID 10 記 BUSPG H 長度；MP5519／Reset 觸發 實測／spec 對比表；Test ID 13 改 CH3 打 PWRDIS、CH1 供 M.2（2026-12-10）

- **Test ID 10**：使用者「margin 有幾個 PLP UVLO 會讓 BUSPG H to L，這段時間要記錄長度」→ 每次擷取多記「H 維持多久」（BUSPG 拉高 → 被 UVLO 拉低，`wavecheck.pg_fall` 的 `high_ms`）。
  - log 例：「BUSPG：−6 ms 拉高 → +26 ms 拉低（相對 RSTn ↑；UVLO PG），H 維持 32 ms」
  - 報告關鍵實測：「BUSPG ↓ +26 ms（H 32 ms）」
- **Test ID 12 Brownout 改成 10 個 case**：使用者「Brown out 預計 10 個 test case」，選「照建議做」。Pattern 預設 1–10；設定檔存的是舊預設「1/2/3/4」就換成新的，使用者改過的照舊。
  - 1–4：規範（50 % = 1.65 V，3 ms／3 s、cycle ×10）
  - 5：3.0 V 100 ms（高於 VBUS_DET，PLP 不該接手）
  - 6：2.8 V 100 ms（落在 VBUS_DET 2.74–2.91 V 內，臨界）
  - 7：2.5 V 3 ms（PLP 接手後 VIN 馬上回來，看 rebuck）
  - 8：2.5 V 100 ms（短於 PLP 撐住約 180 ms）
  - 9：2.5 V 300 ms（長於撐住時間）
  - 10：0.5 V 10 ms（幾乎全掉）
  - 電壓寫 3.3 V 板的值，其他標稱照比例（`arbtpl.ID12_EXTRA`）。
- **Test ID 12 記錄**：使用者「brown out 要記錄 vbus 掉電後回來上升斜率和彈到最低的電壓、反彈回來數值，同時也要記錄 buspg 行為」「假如有開 PLP rebuck mode，可直接恢復供電就不會重開 PLP」→ `wavecheck.brownout`＋`capture._brownout`，寫進 log、`info.json`「brownout」、報告關鍵實測：
  - **VIN**：dip 前、dip 準位、< 50 % 多久、cycle 幾次
  - **VBUS**：
    - 最低（dip 後掉到最低）
    - 反彈（最低點後、VIN 還沒回來前回升到的值）
    - 全程最低（PLP 放完垮掉）
    - 回升斜率（VIN 回來後 VBUS 10–90 %，V/ms）
    - VIN 回升後多久 VBUS 才開始回升
  - **BUSPG**：dip 後多久拉低、VIN 回升後多久拉高、L 多久
  - **判讀**：主 RSTn ↓ 有觸發 = DUT reset（PLP 重開）；沒觸發 = 直接回復（rebuck）；BUSPG 一直 H = PLP 沒接手。MP5519 QPOR：00 = VIN 回來 e-fuse 直接接回；01（這顆料出廠預設）= 等 PLP 放完才接回。
  - 只記錄不判。
- **Test ID 12 觸發**：DUT 沒 reset 時主 RSTn 不會觸發，以前抓不到 dip。使用者選「不加線，各自觸發」：
  - 輔 6104B 改用 C1 VIN 下降（標稱 95 % = 3.135 V）自己觸發，主照舊 RSTn ↓。
  - 主沒觸發但輔已抓到 dip → 不重跑 ARB，主強制擷取、照存。
  - 輔時基標準 0.5 s/div、Delay −2 s：前 0.5 s、後 4.5 s，包住 3 s dip 和 PLP 放完再接回。
  - 跑完輔觸發改回 EX10（主觸發同步），時基改回使用者設定。
  - 兩台時間不對齊：合併波形圖標題註明；rail 時序只算輔（不算跨台 Δt）；「觸發方式」寫「輔 VIN ↓ 觸發；主 沒觸發（DUT 沒 reset）→ 強制擷取」。
- **Test ID 5 Case 3 半掉電**：使用者「Reset（來自 MP5519）量測，也用半掉電方式去試 release 和 reset 觸發電壓。並記錄拉 high 觸發電壓，和拉 low 觸發電壓」，照預設。
  - 3.3 V 每階 20 mV（停 20 ms）降到 2.6 V、底部停 1 s 讓 PLP 放完，再一階一階回 3.3 V。新欄位：半掉電 底部／步階／底部停留；超過 N6705 511 點時步階自動放大。
  - 記 MP5519 BUSPG（輔）與 RSTn（主）拉 low／拉 high 那一刻的 VIN、遲滯（`wavecheck.trips`、`capture._trip_volts`）。VIN 取轉態起 0.5 ms 的中位數，也就是讓它翻過去的那一階；真正門檻在上一階和這一階之間。
  - 對照設計 VBUS_DET／BUSPG release（只列參考）。
  - 這個 case 輔時基 0.5 s/div、觸發點第 2 格，整段階梯在畫面內。主照使用者時基，RSTn ↑ 在畫面外就不記。
- **spec 對比表**：使用者「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」「Reset 觸發也要有實際量測表格跟 spec 對比」。
  - 報告多兩張表（PJ2 M.2 才有），用 write_summary 既有的表格，不改 CSS、版面。spec 一律從 All in Test 算（單一來源）：`plpparams.calc(m2_mp_design())`、`designspec.VIN_LIMITS["M2"]`、`resetprofile.PARAMS["M2"]`，由 `designref.plp_spec` 取用。對比欄只標在不在 spec 內，不改 PASS／FAIL。
  - **Reset 觸發 實測／spec 對比**（Test ID 5，`report.reset_trip_table`）：每個 case 分開列。
    - BUSPG 拉 low 對 MP5519 VBUS_DET 2.737–2.910 V，拉 high 對 BUSPG release 2.962–3.146 V，遲滯對 0.052–0.410 V。
    - RSTn 拉 low 對 RT5147 AVIN UVLO ↓ 2.4–2.6 V，拉 high 對 SYSMON 2.725–3.1 V。
    - 「門檻範圍」把步階算進去：拉 low 在 [v, v＋步階)，拉 high 在 (v−步階, v]。
    - RSTn 拉低前 BUSPG 已經拉低（PLP 接手撐住 VBUS）→ 量到的 VIN 不是門檻，只看有沒有 ≤ UVLO max。
    - VIN = N6705 直接供給 M.2 的輸入（輔 C1，不經主機板）。Reset、Rail Sequence 跟 Abnormal VIN 同一套接線，可以排在同一個排程。
  - **MP5519 實測／spec 對比**（`report.mp5519_tables`；畫面內有量到才列）。實測點由 `wavecheck.plp_events` 從輔 VIN／VBUS／BUSPG／IBUS 算，同一台示波器，不受主／輔對不對齊影響；`capture._plp_events` 每次擷取寫一行 log，存進 info.json「plp」。
    - BUSPG 拉 low 時的 VBUS（VBUS_DET）
    - PLP 接手瞬間 VBUS 最低（要高於 RT5147 UVLO ↓ max 2.6 V）
    - 接手後穩壓（VBUS_REG 2.819–2.999 V）
    - PLP 撐住（BUSPG ↓ → VBUS 掉出穩壓）對設計 hold-up（Eq.9，用 VIN 掉之前 10 ms 的 VIN × IBUS 當負載）
    - BUSPG 拉 high 時的 VBUS（release）：VBUS 早就穩了才拉高的不比
    - e-fuse 開啟延遲 t_TPOR（VIN 過 2.5 V → VBUS 10 %，typ 3.4 ms）
    - VBUS soft-start t_DVDT（10→90 %，typ 1.2 ms；VIN 慢斜坡不算）
    - t_TPOR、t_DVDT 兩項 DS 只給 typ，列偏差 %。
  - **Brownout 各 case：MP5519 spec 預期 vs 實測**（Test ID 12，`report.brownout_case_table`）：
    - dip 準位對 VBUS_DET → PLP 該不該接手。
    - dip 時間對設計撐住時間 → VIN 先回來時，QPOR 00 直接接回不 reset，01（出廠預設）等 PLP 放完才接回 → reset。
    - 實測寫「符合 QPOR 00／01」，摘要彙總一句。
  - 一頁式總結的判定依據後面加一句 spec 對比結果（`report._spec_note`），附錄關鍵量測也有。
- **Test ID 5 Rising 階梯也記拉 high**：`wavecheck.trips` 原本只處理從 H 開始（Falling、半掉電）。Case 2 Rising 0 → 3.3 V 從 L 開始，拉 high 的 VIN 沒記到，現在先記拉 high、之後有拉 low 再記。
- **排程 Test ID 12 → 下一個 Test ID 一定改回 EX10**：使用者「Rail Sequence 我有打算一起排程測試」。
  - 輔改 VIN ↓ 自己觸發的狀態同時記在連線物件（`own_trig`，連線跨 run 保留）。
  - Test ID 12 跑完改回 EX10 失敗（例 VISA timeout）→ 下一個 Test ID 第一次擷取前再改一次，Rail Sequence 的跨台 Δt 才對得上。
- **Test ID 13 PWRDIS：CH3 打 PWRDIS、CH1 供 M.2 3.3 V**：使用者「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」「這樣量測環境統一了，差異在 6705 ARB 行為」。原本（0.091）是 DUT 吃主機板 M.2 槽電、PWRDIS 打在上面選的輸出通道，跟現在的接線不同；排程時前一個 Test ID 用 CH1，13 也會在 CH1 打 PWRDIS。
  - 參數多「DUT 供電通道」（預設 1；0 = 主機板供電，照舊）、「PWRDIS 通道」（預設 3）；「DUT 標稱」改「DUT VIN」（CH1 的 DC 電壓）。13 用自己的通道（`gui.pwrdis_chans`），不吃上面選的輸出通道；兩個同一通道 → 不讓跑。
  - 開始前：PWRDIS L、CH1 DUT VIN 3.3 V 輸出 ON（`capture._pw_power`）。
  - 每次重開主機（Start 準位、pattern 跑完）：主機關著那段 CH1 先放電到 0 V、停 off_s，PWRDIS 設準位，**按下開機那一刻 CH1 才回 3.3 V**（同 12-10「主機 S5 時 DUT 不要有電」；DUT 在 PWRDIS 準位下跟主機一起上電，同以前主機板供電）。重開函式不收 on_boot（舊版）→ 關機期間最後就回 VIN。
  - 開機重試時「DUT 先斷電」斷的是 CH1（`_dut_zero_fn`），不是 PWRDIS 通道；結束後＝輸出 OFF → CH1 也關（`_arb_safe`）。
- 操作手冊：Test ID 表補 4／13、更新 5（3 個 case）與 12（10 個 case）、13 的通道；註明 3～13 共用同一套接線、差別只在 N6705 ARB；§5.8 HTML 報告加 spec 對比表說明。
- 測試：
  - `tests/test_tid13_pwrdis.py`：DUT VIN 從 N6705 CH1（預設通道、通道檢查、重開時先放電開機瞬間上電、舊版重開函式、開始前只開一次、主機板供電照舊、重試斷 CH1、結束後關 CH1）；`gui_smoke_tid4_13.py`：兩個通道欄位真的顯示、上面選 CH1 時 PWRDIS 照樣打 CH3
  - `tests/test_slave_tb_pending.py`：Test ID 12 標準時基 0.5 s/div、Delay −2 s
  - `tests/test_spec_compare.py`（新，20 項）：plp_events（冷開機 t_TPOR／t_DVDT、慢斜坡不算 DVDT、Power Off 接手／穩壓／撐住、brownout VIN 接回）、Rising 階梯拉 high、spec 值跟 All in Test 一致（備用值同步）、三張表的列與對比文字、capture log、排程改回 EX10、HTML 有表格與摘要一句
  - `tests/test_brownout_reset.py`（新）：分析（PLP 重開／rebuck／淺 dip／沒 dip／雜訊／cycle）、半掉電觸發電壓、capture 判讀與 log、輔自己觸發與改回 EX10、模擬器主沒觸發不重跑 ARB、報告關鍵實測、GUI 新欄位真的顯示、舊設定換新預設
  - `test_testid_arb.py`：Test ID 5 三個 case、Test ID 12 十個 case、case 5–10 電壓／停留、半掉電點數
  - `test_wavecheck.py`：BUSPG H 長度

## 0.115 PS_ON 不控制：重開主機、自動救一律用 PWR_SW（2026-12-10）

- 使用者：「明天直接改回 pwrsw 控制好了，pson 就不控制」「直接先改 code」「Pson 只留給 SPOR host power on 用」。背景（12-10 log）：
  - 14:10:52 程式按 PWR_SW 那一刻，USB 繼電器板從 USB 消失（45 s 沒回來）。
  - 16:23 讀到 PS_ON（CH1）自己吸合，程式沒叫它。
  - 繼電器板會自己亂切；PS_ON 串在 PSU 的 PS_ON# 線上，被亂切就是整台主機斷電。本工具的流程本來就用不到 PS_ON。
- **④ 只剩 PWR_SW**：
  - 拿掉 PS_ON 通道／接法、💡 PS_ON、「重開主機」下拉。
  - 改成一行「重開主機：OS 關機 → PWR_SW 開機（PS_ON 不控制）」。
  - 「卡住 → 自動救」移到繼電器那一列。
  - 舊設定檔的 `rl_ps_ch`／`rl_ps_wr`／`nvme_reboot_how` 不讀、不存。
- **程式完全不動 PS_ON**：
  - 每個 case 重開、Test ID 13 PWRDIS 重開、「⏻ 重開主機…」：一律 OS 關機 → PWR_SW 短按開機（OS 關不掉 → PWR_SW 長按強制關機）。
  - PWR_SW 設「無」時，不再退回 PS_ON 斷電重開，改成 log「不能自動重開測試主機」。
  - PWR_SW 短按前不再讀／改 PS_ON（0.113 的 `pson_check` 不用）。
  - 暫停時讀回繼電器只看 PWR_SW。
  - 不再檢查「PWR_SW 跟 PS_ON 同一顆」，CH1 也可以設成 PWR_SW。
- log、狀態列、結果說明裡的「PS_ON 放開／PS_ON 拉低／PS_ON 重開測試主機」改成「主機關著／開機／重開測試主機」。HTML 版面不變。
- 硬體建議：不跑 All in Test SPOR 時，PS_ON# 接回直通。只是程式不動它的話，繼電器板自己亂切 CH1 一樣會讓 PSU 斷電。
- 測試：
  - `gui_smoke_tid4_13.py`（繼電器列只有 PWR_SW、2 個下拉、1 顆 💡、勾選真的顯示；重開列是文字、沒有下拉；PWR_SW 無 → 不重開）
  - `test_relay_state_guard.py`（💡 只剩 PWR_SW）
  - `test_rescue_takeover.py`、`test_hang_popup_pwrsw.py`
  - `test_host_reboot.py`、`test_nvme_gate.py`、`test_tid13_pwrdis.py`（文字）

## 0.114 自動救主機時也能手動接手：一開始救就跳「測試主機沒連回」視窗、可停止自動救、等主機時 log 不再空白（2026-12-10）

- 實機 17:03（Test ID 10 Case 4 92.5 % = 3.0525 V）：PWR_SW 短按開機後主機卡 Q-code 31，PWR_SW 自動救 2 次（17:06、17:09）。使用者：「都沒反應」「重上 usb relay 也沒反應」「UI 重開又可以控制 usb relay」「是 ui 當了?」
  - log 對照：17:10:06 第 2 次自動救短按後在等主機 180 s，下一行本來就在 17:13:06；這段時間 💡 被擋（擷取中不能點）、有 PWR_SW 按鈕的暫停視窗要 2 次都救不回才跳 → 自動救的 6 分多鐘手動什麼都不能按、log 又整段空白，看起來像當掉。重開程式 = 擷取停了，💡 才能點。
- **一開始自動救就跳「測試主機沒連回」視窗**（以前 2 次都救不回才跳）：標題「PWR_SW 自動救中（第 1/2 次）」，說明程式正在做什麼；第 2 次只更新內容（按了「知道了」不會硬跳出來）；救不回 → 同一個視窗改成「擷取暫停中」叫回前面、重新計時（最多 5 分）。自動救中計時寫「已等 m:ss（PWR_SW 自動救中）」。
- **可以手動接手**：視窗多一顆「✋ 停止自動救」（自動救中才顯示）；自動救中直接按「PWR_SW 長按／短按」也會停掉自動救（`capture.take_over`）→ 自動救這一步做完就停、改等人處理，不會跟手動按的疊在一起（正在按 → 提示「繼電器正在動作」等做完再按）。log：「✋ 手動按 PWR_SW … → 停止 PWR_SW 自動救」「✋ 手動接手：停止 PWR_SW 自動救（做了 1 次）」；暫停說明改「已停止 PWR_SW 自動救（手動處理）」。下一次卡住照樣自動救。
- **等主機時 log 不再空白**：PWR_SW 短按開機後每 30 s 寫「… PWR_SW 短按開機後 30 s 還沒連回（最多等 180 s）」；暫停等人每 1 分寫「… 暫停等測試主機 1 分還沒連回（最多 5 分）」→ 看 log 就知道程式還活著。
- 擷取中點 💡 也寫一行 log（「💡 擷取中點 PWR_SW → 叫出「測試主機沒連回」視窗」／「→ 不能點」），以後看 log 分得出是程式沒收到還是被擋。
- 測試：`tests/test_rescue_takeover.py`（新：每 30 s／每 1 分 log、每次自動救一開始就跳、接手停自動救、下一次照樣救、視窗同一個只更新內容、停止鈕真的顯示／停了收起來、💡 寫 log）；`test_pwrsw_relay.py` 救回時改成「有跳自動救視窗、最後 host_back 關掉」。

## 0.113 繼電器卡住看得出來：PWR_SW 開機前確認 PS_ON、同一時間只跑一個繼電器動作、PS_ON／PWR_SW 至少隔 5 s、💡 改 5 秒、長按改 10 秒（2026-12-10）

- 實機 16:10（Test ID 10 Case 9 第 2 輪 110 % = 3.63 V）：PWR_SW 短按開機後主機卡 Q-code 31；之後 PWR_SW 自動救 2 次、暫停視窗手動按，程式都記「已按」、繼電器板也回報已切換，但**繼電器實際沒動作**；重開程式還是不行，**拔插繼電器 USB 才恢復**（16:26 主機連回）。重開程式後第一次 💡 PS_ON 讀回 **CH1 吸合**——整輪沒有叫 CH1 吸合（板子狀態亂掉）；💡 原本「回到讀到的狀態」又把它設回吸合。早上 11:03／11:46／13:01 三次救不回也是同一個樣子；09:08、09:15 繼電器正常時，PWR_SW 長按 1 分鐘內就救回。使用者：「usb 只有一塊 2 RELAY」「usb relay 是接到 hub」→ 改插 PC 的 USB。
- **PWR_SW 開機前先確認 PS_ON 在開機狀態**（`hostpower.pson_check`）：自動流程（OS 關機 → PWR_SW 開機、PWR_SW 自動救、PWR_SW 再重開）每次短按開機前、暫停視窗「PWR_SW 短按」前，讀回 PS_ON；不是開機狀態（NC 接法讀回吸合 = PSU 斷電）→ 改回開機，log「⚠ PS_ON（CH1）讀回吸合 = PSU 斷電狀態（程式沒叫它）→ 已改回開機…」。
- **同一時間只跑一個繼電器動作**（`hostpower.acting`）：16:22 重開程式後兩次「重開測試主機」疊在 CH2、💡 又插進來把長按切斷 → 自動流程排隊等；手動按鈕（💡、暫停視窗 PWR_SW）遇到正在動作就提示「繼電器正在動作：…→ 等做完再按」，不排隊；「⏻ 重開主機…」重開中再按不會再開一次。
- 使用者：「**PS_ON；PWR_SW 要差 5 秒才能動其中一個**」→ 一路動完，另一路至少隔 5 s（`RELAY_GAP_S`）才動，不夠就自動等滿並寫 log（同一路照原本：PS_ON 斷電至少 3 s、PWR_SW 長按放開到短按至少 3 s）。
- 使用者：「**💡 PS_ON、💡 PWR_SW 改到 5 秒**」→ 兩個都切換 5 s，測完**回到正常狀態**（PS_ON 開機、PWR_SW 沒按），讀到的不是正常狀態就在 log 寫出來；確認視窗、滑鼠提示照使用者實測改：「PWR_SW 按住 5 秒：主機開著 → 5 秒多後關機；關著 → 開機」「PS_ON 斷電 5 秒再通電，主機關著不會因此開機，開機要按 PWR_SW」。
- 使用者實測：「**pwr_sw 按了之後，要 5 秒以上主機才會 off**」→ 長按（強制關機）`PWRSW_LONG_S` 6 → **10 s**（自動救、暫停視窗「PWR_SW 長按 10 s」）。
- **救不回時的提示**：暫停視窗、log 改成先確認繼電器——按「PWR_SW 短按」看有沒有「喀」一聲／燈有沒有亮；沒動作 → 拔插繼電器 USB（不用關程式）再按；繼電器有動作主機還是沒反應 → 才拔測試主機 AC。暫停時順便讀回繼電器板（`hostpower.relay_health`），PS_ON 不在開機狀態、PWR_SW 一直按著 → 寫在視窗與 log。log 寫出用的是哪塊板（「USBRelay2 序號 …」）。
- 搭配 Autotest_tool 0.325（`u2core/usbrelay`）：每次切換前後讀回整塊板，只切一路別路也跟著變 → 馬上改回、寫 log；程式設過的通道讀回不一樣 → 提醒拔插 USB。沒有 0.325 照樣能跑，只是少這兩個檢查。
- 測試：`tests/test_relay_state_guard.py`（新：一次一個動作、手動忙碌提示、PS_ON／PWR_SW 隔 5 s、開機前確認 PS_ON、💡 5 s 回正常狀態、relay_health、確認視窗文字、重開不重複）；`test_hang_popup_pwrsw.py`、`test_pwrsw_relay.py` 長按改 10 s。

## 0.112 整輪資料夾、HTML 報告檔名：TestID_SV Item_案子_容量_版本_日期（2026-12-10）

- 使用者：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」「HTML 也是如此 rule」→ 兩個用同一條規則（新模組 `naming.py`）：
  - 資料夾：`TestID10_Voltage margin_PJ2_960G_A1_20261210`（原 `TestID10_Voltage margin_20261210`）
  - HTML：`TestID10_Voltage margin_PJ2_960G_A1_20261210.html`（取代 0.108 的「PJ2 960G A1-TestID…」）
  - 案子／容量／版本取 ④ DUT 欄位（型號、容量、PCBA 版本），空的省略；溫箱溫度點多 `_25C`（日期前）；日期 = 測試開始日；`/` 等檔名不能用的字換 `-`；同一天再跑資料夾照舊加 `_2`。
  - 舊的 `報告.html`、舊資料夾照樣找得到、重產。GUI 提示、操作手冊同步。
- 測試：`tests/test_run_folder_name.py`（DUT 欄位、溫度點、HTML 跟資料夾同規則）、`tests/test_report_glance.py`。

## 0.111 報告摘要多 WARN 狀態（AER／SMART）＋ PCIe link 欄（2026-12-10）

- 使用者（附圖 Test case 結果表）：「是否多一個 nvme 狀態值比如說 AEN (WARN)」「沒說明到 GEN5/4LANE result」：
  - **WARN（⚠）**：認到碟、link 正常，但健康值不乾淨 → PCIe AER corr／nonfatal／fatal（本次上電後）≠ 0，或 SMART Media errors／Error log 比前一次增加（第一次跟 `nvme_開始前.json` 比）。只記錄、不判 FAIL（`TestID_結果.csv` 的 PC recognition 照舊 PASS）。SMART critical warning ≠ 0 本來就判「SMART 警告」FAIL，不變。
    - N 輪認碟欄符號 ⚠、結果 WARN、列淡黃；計數多「WARN（AER／SMART）」；一句結論寫「WARN n：Case 05 第 2 輪（AER corr 3）」；需關注一行一個（認到的 link＋哪個計數）。
    - 本工具量的是 PCIe AER＋SMART；NVMe AEN（非同步事件）沒有另外收。
  - **PCIe link 欄**：每個 case 每輪認到的 link（Gen5 x4；掉碟；降速／降寬寫實際「Gen4 x4（降速）」），每輪一樣寫一次、不一樣照輪次「Gen5 x4／掉碟」；環境異常（主機沒連回）寫「—」。DUT 資訊行、圖例的 link 也改寫成 Gen5 x4（原本 32GT/s x4）。
  - 需關注、一句結論：同一個 case 每輪同樣原因合成一行（「✗ Case 1 第 1、2、3 輪｜85 % = 2.805 V｜掉碟」，原本 3 行）。
- 測試：`tests/test_report_glance.py`（PCIe link 欄、降速寫實際 link、WARN：AER／Error log 增加、乾淨照舊 PASS、輪次合併）；用今天早上 Test ID 10 實機 3 輪資料重產報告確認（Case 1／2／10 掉碟各一行、其他 Gen5 x4、WARN 0）。

## 0.110 ② case 表下面的 ARB 預覽圖拿掉（2026-12-10）

- 使用者（附圖 ② 的 ARB 預覽「Case 1 85 % = 2.805 V／Case 14 120 % = 3.96 V」）：「UI 這裡都可刪了」→ Test ID 的 ARB 預覽圖拿掉；case 表跟預覽圖中間的分隔條也拿掉（只剩一個顯示窗）。
- 空出來的高度給 case 表：6 → 12 列（Test ID 10 的 case 不用捲），② 總高度沒有變高（1920×1080 實測 515 → 486 px）。
- 參數改了照常：存設定、刷新 case 表、檢查每個 case 的 ARB 建不建得出來（錯誤寫在下面訊息列）、更新摘要。自訂 ARB（ArbPanel）自己的預覽不變。
- 測試：`gui_smoke_tid4_13`（預覽圖、分隔條拿掉；case 表 12 列真的顯示、② 不比以前高）、`gui_smoke_simple`（改看 case 表）。

## 0.109 Test ID 10 輔時基往左移 300 ms（看得到 BUSPG 拉低）＋每次擷取檢查波形有沒有抓完整（2026-12-10）

- 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms 才能看到 uvlo pg 拉 low 波形」→ 實機 14:17 Case 2（90 % = 2.97 V）輔畫面 −450～+50 ms：BUSPG 在 RSTn ↑ 前 5 ms 拉高，之後的拉低在畫面外。
  → **Test ID 10 輔 6104B 標準時基 Delay 0.2 → −0.1 s**（0.05 s/div 不變）：觸發點第 9 格 → 第 3 格，觸發前 150 ms（VIN 上電到 RSTn ↑ 實測約 18 ms）、觸發後 350 ms。主 8208HD 不動。
  - P Mean 量測範圍跟著觸發點（觸發後 15～115 ms，VIN 穩態、在 BUSPG 拉低之前）。
  - **新增 BUSPG 拉低時間**：Test ID 10 每次擷取找 BUSPG 先拉高、RSTn ↑ 後多久又拉低 → log「BUSPG：RSTn ↑ 後 +252 ms 拉低（UVLO PG）」、info.json `buspg`、報告摘要「關鍵實測」多寫「BUSPG ↓ +250 ms」（只記錄不判）；整段沒拉高寫「BUSPG 沒拉高」。
- 使用者：「全面檢查波形完整抓取」：
  - **每次擷取自動檢查波形邊緣**（新模組 `wavecheck.py`）：兩台各通道看畫面最左／最右——最後 10 % 畫面變了 > 全程擺幅 5 %、而且最後 3 % 還在同方向變 → 「右緣還在變」（觸發後不夠長，時基要往左移或加大 T/div）；左邊同理（觸發前不夠長）。轉態靠近邊緣但最後已經平了 → 算完整。200 段中位數去雜訊；平的通道、電流（IBUS）不判。
    → log「⚠ 第 N 次波形可能沒抓完整（畫面邊緣還在變）：輔 VBUS 右緣 1.20 → 0.74 V（…往左移…）」、info.json `edge`、報告「需關注」同一個通道／邊合成一行（哪些 Case、幾次、怎麼調）。
    用今天早上 Test ID 10 實機 10 次輔波形驗過：不誤報。限制：事件整段在畫面外（像 BUSPG +250 ms、畫面只到 +50 ms）邊緣是平的抓不到，要靠各 Test ID 的時基設計。
  - **標準時基只用在那個 Test ID，跑完改回原本的**：以前 Test ID 10／11 套完標準時基就留著，下一個 Test ID（3／4／12／13）拿到的是上一個的觸發點。現在套之前記下來（也寫進 pending 檔，程式中途被關下次開始會改回），整輪跑完改回。
  - **Ramp up（Test ID 3／4）也看觸發前長度**：以前只看 T/div 夠不夠，觸發點留在上一個設定（例：觸發點第 3 格只有 150 ms），165 ms 的 ramp 前段會被切掉 → 觸發前要包住 1.25 × t1 ＋ 0.5 格，不夠就同 T/div 觸發點移到第 7.5 格。
- 測試：`tests/test_wavecheck.py`（新）、`test_slave_tb_pending.py`（Test ID 10 新標準、跑完改回）、`test_tid3_ramp_capture.py`（Ramp up 觸發前長度）。

## 0.108 HTML 報告一目了然＋檔名「案子 容量 版本-TestIDn SV item_日期」（2026-12-10）

- 擁有者：「評估測報 html 重點結論排版調整，pm/rd/dqa 等都會看，要一目了然」→ 看過排版場景「這種方式呈現」「全改」「這樣一目了然」。摘要頁（All in Test 0.321 同一套 `summary_cases` 欄位）：
  - **一句結論框**：「認碟 N 次，x PASS；DUT FAIL y：Case 03 第 1 輪（掉碟）；環境異常 z：Case 02 第 2 輪（不計入 DUT）；只記錄 k 次（下電／不認碟）。」紅＝有 DUT FAIL、黃＝只有環境異常、綠＝全 PASS。
  - **DUT 一行**：型號 容量 版本｜FW｜SN｜PCIe link｜N 輪｜開始時間｜測試人員｜ScopeWaveSaver 版本。
  - **計數**：PASS／DUT FAIL／環境異常（測試主機沒連回、連線失敗、需人工處理——不是 DUT）／記錄（不認碟）／強制擷取。
  - **需關注（只列不是 ✓ 的）**：✗ DUT FAIL、! 環境異常、! 輔示波器沒觸發，一行一個、帶原因。
  - **Test case 結果表**：每個 case 一列（Case、條件、結果、N 輪認碟 ✓✗!—、關鍵實測 N 輪範圍），DUT FAIL 列淡紅、環境異常列淡黃；表下圖例＋判定依據。關鍵實測：Test ID 3 Ramp up「VIN 10–90 %」、Ramp down「PLP 撐住」；Test ID 11「VIN ON（P7 Width）｜OFF→RSTn↓」（info.json 多存 `off_hold_ms`）；Test ID 10「VIN 實測」；其他 VIN rise／fall。
- 使用者：「HTML 檔名：案子 容量 版本-test id sv item_日期」→ `report.report_name()`：例 `PJ2 960G A1-TestID3 Voltage ramp_20261210.html`（案子／容量／版本取 ④ DUT 欄位 model／cap／pcba_rev，空的省略；溫箱多 `_25C`；日期＝測試開始日；`/` 等檔名不能用的字換 `-`）。舊的 `報告.html` 照樣找得到（`find_report`）。GUI 提示、操作手冊同步。
- 量測、判定、附錄、明細、段落順序不變。測試：`tests/test_report_glance.py`（新）＋既有報告測試改用 `find_report`。

## 0.107 擷取完 DUT 先回 0 V、開機那一刻才上電；PS_ON／PWR_SW 斷電到再開機至少 3 s；暫停視窗可按 PWR_SW（2026-12-10）

- 實機：今天約 95 次「OS 關機 → PWR_SW 開機」卡 3 次（11:03 Test ID 3 Case 17、11:46 Test ID 11 Case 14、13:01 Test ID 11 Case 19），主機板停 Q-code 31；PWR_SW 長按＋DUT 0 V 都救不回，只有拔 AC 才好。每次開機前 DUT 都是「主機 S5 時已由 N6705 供電」→ 懷疑 DUT pull-up 倒灌沒電的主機。
- 使用者：「改這個擷取完 DUT 先回 0 V，PWR_SW 按下開機那一刻才上電」→ ④「DUT 上電 = 主機關著時上電」流程改成：主機關著 → ARB 上電＋擷取存檔 → **DUT 先回 0 V**（N6705 主動下拉、等讀回降下來）→ 等 5 s → **PWR_SW 短按（或 PS_ON 拉低）那一刻 DUT 回到這個 case ARB 結束的電壓** → 認碟。ARB 停在 0 V 的（Ramp down）不動；PWRDIS（M.2 由主機板供電）照舊。log：「主機關著：示波器擷取完成 → DUT 先回 0 V：CH1 3.3 V → 0 V（讀回 …）」「⚡ 開機瞬間 DUT 上電：CH1 → 3.3 V（讀回 …）」。
- 使用者：「PS_ON 不能馬上 on-off-on，要有 interval，不然會停在 00」「SPOR ps on 至少是 3 秒以上」「PWR_SW 也要有」（12:04 點 💡 PS_ON 斷 0.6 s 就開 → Q-code 00）→ `hostpower.PSON_MIN_OFF_S`／`PWRSW_MIN_OFF_S` = 3 s：PS_ON# 放開 → 拉低、PWR_SW 長按（強制關機）放開 → 短按，中間一律至少 3 s；正常流程、按 ■ 停止、出錯、PS_ON 再重開、PWR_SW 自動救、暫停視窗手動按鈕都算（未滿先等滿，log 寫「再等 x s 才拉低開機」）。💡 PS_ON 改成斷電 5 s 再回原狀（原 0.6 s）；💡 PWR_SW 照舊 0.6 s（確認視窗提醒：如果其實接 PS_ON 會卡 00）。All in Test 0.322 SPOR 同一規則。
- 使用者：「下了 pwr_sw 也沒反應，似乎是 ui 當了」「按了沒跳出」→ UI 沒當，是擷取中 💡 PWR_SW 被擋、只寫在狀態列。改：
  - 暫停等主機的視窗加「⏻ PWR_SW 長按 6 s（強制關機）」「⏻ PWR_SW 短按（開機）」（`hostpower.pwrsw_press`），顯示「已等 m:ss／最多 5 分」。
  - PWR_SW 自動救過還是沒回來 → 文字改「拔測試主機 AC（PSU 開關關 10 秒）再開機」，不再寫 Q-code 00／長按電源鍵。
  - 擷取中按 💡 PS_ON／PWR_SW：暫停等主機 → 叫回暫停視窗；其他時候跳視窗說明（不再只寫狀態列）。
- 測試：`tests/test_hang_popup_pwrsw.py`（按下一定放開、長按後馬上短按會等滿 3 s、PS_ON 按停止也斷滿 3 s、PWR_SW 自動救／重開間隔 ≥ 3 s、暫停文字、視窗按鈕真的顯示、💡 叫回視窗）、`tests/test_dut_on_boot.py`（DUT 停 0 V → 開機瞬間回 3.3 V；Ramp down 不動；`dut_park` 關掉照舊）。

## 0.102–0.106（2026-12-10，補記）

- 0.102 OS 關機前先移除已掉線的 NVMe（Ramp down 後開機卡住）；0.103 關機前每顆 NVMe 狀態寫 log；0.104 Ramp down 輔機等觸發時間 = posttrig×1.3＋5 s；0.105 Test ID 11 P7 VIN ON 時間（Width）、輔 6104B 時基左移 300 ms；0.106 Test ID 11 觸發改抓 ARB OFF（RSTn ↓），輔時基每個 case 包住整段 VIN ON。

## 0.101 排程按鈕文字改「▶ 排程開始（ARB＋擷取）」（2026-12-10）

- 使用者：「文字面改這樣：排程開始（ARB+截取）」→ ② Test ID 排程的按鈕改成「▶ 排程開始（ARB＋擷取）」（「擷取」跟「⚡ ARB＋擷取」按鈕同一個詞）。功能不變：按下去馬上依序跑排程，每項等於按一次 ⚡ ARB＋擷取。
- 測試：`tests/test_testid_schedule.py` 檢查按鈕文字、右緣在同一列內、寬度放得下整段文字（1920×1080）。

## 0.100 ② ARB 匯入／匯出改成一個 Excel（每個 case 一張工作表）（2026-12-10）

- 使用者：「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」→ ② case 表按鈕改「⇩ 匯出…」「⇧ 匯入…」：
  - **匯出（預設 Excel）**：一個檔 `TestID11_ARB.xlsx`。「總表」列出所有 case（Case、條件、Point、長度 s、是否已編輯）；每個 case 一張工作表 `Case01`、`Case02`…，內容 = 那個 case 的 N6705 ARB CSV（`%arbtype`、`VALUE,TIME,TRIGGER`、點表），一個值一格、數字存數字，可直接在 Excel 改。
  - 存檔類型選 **CSV** → 照舊每個 case 一個 N6705 CSV（可直接給 N6705 前面板讀）。
  - **匯入**：選 Excel → 依工作表名稱的 Case 編號套回（總表不讀），解析跟匯入 CSV 同一套（`arbmodule.parse_csv`）、一樣檢查 N6705 限制；CSV 匯入照舊。點表跟 Test ID 定義一樣的 case 不標「✎ 已編輯」（改回定義的會清掉覆寫），log 寫匯入幾個／相同幾個。
- `openpyxl` 加進 requirements、exe 打包不再排除（`ScopeWaveSaver.spec`）。新模組 `scope_wave_saver/arbxlsx.py`；操作手冊 ② 同步。
- 測試：`tests/test_arb_xlsx.py`（匯出→匯入點表一樣、改格子讀到新值）、`gui_smoke_simple` 匯出 Excel→改 Case01→匯入（按鈕有顯示、只標改過的 case）；`test_custom_arb`、`test_report_power_seq` 在有 tkinter 的環境通過。

## 0.099 主／輔波形檔名帶 Test ID、Test case、Loop（2026-12-10）

- 使用者：「主輔機每個 case 波形檔名可以有 test id、test case、loop 檔名嗎？」→「我說的是波形圖片檔名」→ 每次擷取的**波形圖片**（畫面_上下、兩台實圖、波形、波形_合併、ARB 波形、VIN ramp 放大、下電 fall time、設計對照）和波形資料（.trc／CSV／NPZ），檔名在序號後面加 `TID<n>_Case<nn>_Loop<n>_`：
  - `0001_TID10_Case01_Loop1_畫面_上下.png`、`0001_TID10_Case01_Loop1_波形_合併.png`、`0001_TID10_Case01_Loop1_主_WR8208HD_C1_CORE.trc`
  - 自訂 ARB（不是 Test ID）→ 不帶 TID：`0001_Case01_Loop1_…`；只擷取（沒有 ARB case）→ 照舊 `0001_…`。
  - Loop = 第幾輪（單輪也寫 Loop1）。
- 序號照舊放最前面（排序不變）；`P量測.csv`、`info.json` 檔名不變。
- 報告找圖片、讀 .trc／CSV 新舊檔名都認得（舊資料重產 HTML 照常）。測試：`tests/test_wave_filename_tag.py`、`test_testid_arb` 檢查新檔名。

## 0.098 HTML 報告 AER 欄改「本次值，不是 0 就 ⚠」（2026-12-09）

- 使用者問「HTML ARB warn 值如何欄位呈現／AER 值」→ 發現 AER 計數每次 DUT 上電／主機開機重新列舉就歸零，但報告還拿這次跟前一次比：前一個 case 3、這次 1 只寫「1」沒 ⚠（新錯誤漏標）→ 使用者：「好修改」。
- HTML「PCIe AER／SMART 每個 case 前後比較」表：AER corr／nonfatal／fatal 只寫本次值，不算（+Δ），不是 0 就加 ⚠；SMART CW 照舊（不是 0 就 ⚠）；Media errors／Error log／溫度時間是碟內累計，照舊跟前一次比（+Δ）⚠。表標題同步改。
- 執行監看／nvme_check.log 的 AER／SMART 那行同規則：AER 不帶（+Δ），corr 不是 0 開頭也變 ⚠。
- 只記錄、不判，認碟判定不變。測試：`tests/test_aer_smart_compare.py` 多一項（3 → 1 → 0 依序 ⚠／⚠／✔）。

## 0.097 UI 名稱改 Abnormal VIN test；右欄簡化；④／② 可拖曳分隔；多圈波形每圈一段（2026-12-09）

- 使用者：「這個 UI name 改為 Abnormal VIN test」→ 視窗標題「Abnormal VIN test v2.0（8208HD 主 ＋ 6104B 輔 ＋ N6705）」、執行監看標題、HTML 報告表頭「工具」= Abnormal VIN test（ScopeWaveSaver）。執行檔名稱、資料夾、設定不變。
- 使用者：「底下系統資訊變很小格」「有文字太長造成錯位」「所有子視窗都可以手動縮放」：
  - ④ 繼電器列文字縮短（「繼電器 PS_ON [1][NC]　PWR_SW [2][NO]　💡 PS_ON　💡 PWR_SW」），「卡住 → PWR_SW 自動救」移到「重開主機 [OS 關機 → PWR_SW 開機（保險）]」那列；「認不到 → 重開主機再認」「每個 case 完 → 重開主機再跑下一個 ARB」「DUT 上電」不再寫死 PS_ON。左欄不再撐寬，碟機資訊（OS／CPU／主機板）恢復寬度。
  - ④ 設定／碟機資訊中間、② case 表／ARB 預覽圖中間改成可拖曳分隔條（共用元件 `u2core.panesplit`）；右欄本來就可拖。
- 使用者：「多圈以上排版方式不要用累加呈現」→ AskUserQuestion 選「每圈分開一段」：HTML 報告 Test Result Waveform 同一個 case 跑多圈時，不再把每圈並排在同一列，改成「Test Result Waveform — 第 1 圈」「— 第 2 圈」…各一段，每段照單圈排法（一列三個 case；Test ID 3 每個 t1 一列 Power On／Power Off 大圖）。
- 使用者：「整個測試資料檔案太大，需調整」→ AskUserQuestion 選「預設不存 CSV」：③「波形資料」的 CSV 預設不勾（每通道 CSV 是 .trc 同一份資料的文字檔，約 10 倍大；實機幾百萬點時一次擷取可到 1 GB 以上）。設定鍵改 `fmt_csv_v2`（舊的「有勾」不沿用）；原始 .trc 照存，報告、Rail 時序、重算都讀 .trc；要給 Excel 用再勾 CSV。
- HTML 表格格線在 All in Test 0.319 改（共用 `u2core.reportlayout`）。

- 使用者：「可以把右側視窗再簡化」：
  - 卡片標題縮短：「波形」「Rail 時序（平均）」。
  - 波形卡：「更新／即時更新」只在 📷 實機畫面時顯示；波形上方說明列拿掉開頭的重複提示（畫布中間已有），擷取後只寫「#n 時間　起 → 迄」，不再寫寬度。
  - Rail 時序表只顯示平均（rail、CH、V、Rise、Fall、Δt 上電、Δt 下電、次數），本次值欄藏起來 → 1920×1080 右欄不用橫捲；說明縮成「V、ms；平均 上電 n／下電 n 次」，細節放滑鼠提示。資料照填，rail_時序整理.csv、HTML 報告都不變。
- 測試：`tests/gui_smoke_tid4_13.py` 多三項（右欄只顯示平均欄／不用橫捲／更新選項只在實機畫面；④、② 分隔條拖得動、碟機資訊寬度、繼電器列不超過左欄）、`gui_smoke_simple` 表頭改 V、`test_wave_grid_tries` 改每圈一段、`test_fmt_csv_default`（CSV 預設不存）；全部 `tests/test_*.py`、GUI 煙霧／文字截切通過。

## 0.096 ④「每個 case 重開測試主機」可選 OS 關機 → PWR_SW 開機（保險，預設）（2026-12-09）

- 使用者問 BIOS 卡住（Q-code 00）原因 → 推測 PS_ON 繼電器硬切 PSU、5VSB 一直在，主機板 PCH 電源狀態機偶爾跟實際電對不上（不放 reset，CPU 沒開始跑 BIOS）；長按電源鍵會讓 PCH 回 S5 歸零所以救得回來 → 使用者：「保險做法做選單 OS 關機 → PWR_SW 短按開機」。
- ④ 多一列「每個 case 重開測試主機：[OS 關機 → PWR_SW 開機（保險）／PS_ON 斷電重開]」（預設保險、記住上次）：
  - **OS 關機 → PWR_SW 開機**（`hostpower.pwrsw_reboot`）：叫 OS 正常關機（Linux systemctl poweroff／Windows shutdown）→ 連線斷了再等 15 s 關完 → DUT 放電／ARB（主機關著時上電模式在這時擷取）→ PWR_SW 短按 0.5 s 開機（開機瞬間上電模式在這時 ARB）→ 等連回。PS_ON 繼電器完全不動，跟人手按電源鍵一樣由主機板自己控 PS_ON。
  - OS 關不掉（60 s 連線沒斷）、主機沒連著、關機指令送不出去 → PWR_SW 長按 6 s 強制關機再走下去。
  - 開機 120 s 還沒連回 → PWR_SW 長按關機、DUT 斷電、再短按一次（同原本 PS_ON 重試）；還是沒回來 → 0.094 自動救主機 → 0.095 等人 5 分。
  - PWR_SW CH =「無」或跟 PS_ON 同一 CH → 自動改用 PS_ON 斷電重開（log 記一行）。
  - 每個 case 多花約 20–30 s（OS 關機＋等關完）。
- 測試：`tests/test_pwrsw_relay.py` 多 6 項（關機→短按、關不掉→長按、沒連著→長按、重試、沒回來、沒設通道）、`tests/gui_smoke_tid4_13.py` 下拉真的顯示（ismapped、寬度）；全部 365 passed（`test_screenfit` 在 main 上 xvfb 也失敗，與本次無關）。

## 0.095 主機卡住等人最多 5 分（原 2 小時）（2026-12-09）

- 使用者：「最長等五分鐘，不然測試拉太長」→ PWR_SW 自動救 2 次都沒連回後跳提示等人，最多等 **5 分**（`Capture.HANG_WAIT_S` 300 s），沒連回就停止擷取（已存的波形、結果保留）；連回照樣自動繼續。
- 測試：`tests/test_host_hang_pause.py` 多一項（等待上限 5 分）；全部 `tests/test_*.py` 通過。

## 0.094 PCIe AER／SMART 每個 case 前後比較；DUT 上電時機預設改「主機開機瞬間上電」；2 port 繼電器 PWR_SW 自動救主機（2026-12-09）

- 12-09 16:06 實機 Test ID 3（主機關著時上電）：第 11 次 t1 49.5 ms Ramp up 開主機 180 s 沒連回（前 10 次都 48–53 s 連回）→ 使用者問能否全自動，選「**採用 1 方式**」→ ④「M.2 DUT 上電時機」預設改「主機開機瞬間上電」（設定鍵改 `nvme_dut_on_v2`，舊的存值不沿用）；要回原本做法自己選「主機關著時上電」。
- 使用者：「**PCIe 還要多 case 前後 AER／warn 值比較**」：
  - 每次認到碟（開始前、每個 case）除了 SMART critical warning，再讀 PCIe AER 計數（Linux sysfs `aer_dev_{correctable,nonfatal,fatal}`，`u2core.aerhealth`）＋ SMART media errors、error log 筆數、警告／臨界溫度時間（`nvmehost.attach_aer`、`parse_smart_health`）。
  - 跟前一次認到碟比（`AutoRescan.compare_health`）：nvme_check.log 每列多「AER／SMART ✔／⚠ AER corr=… nonfatal=… fatal=…｜SMART CW=… ME=… EL=…｜警告溫度時間=…」，增加的標 (+Δ)。
  - summary.csv 多欄 AER corr／nonfatal／fatal、SMART CW／ME／EL／警告溫度時間／臨界溫度時間、AER／SMART。
  - HTML 報告多一張「PCIe AER／SMART 每個 case 前後比較」：開始前一列＋每個有認碟的 case 一列，每格本次值（比前一次增加 → （+Δ）⚠）；只記錄、不判。AER 計數每次開機歸零（M.2 每個 case 都重開），所以 AER 看的是那次開機以來的錯誤數。
  - Windows 測試主機沒有 sysfs AER → AER 欄空白，SMART 照記。
- 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」「黑 PS_ON、白 PWR_SW」「relay 是接 NO-NC」→ 主機卡住（Q-code 00、PS_ON 救不回來）改成全自動救：
  - ④ 多一列「USB 繼電器：PS_ON CH [1] [NC]　PWR_SW CH [2] [NO]　💡 點 PS_ON　💡 點 PWR_SW　☑ 主機卡住 → PWR_SW 自動長按關機再開機」（記住上次設定）。PS_ON 的通道／接法改由這裡指定（原本讀 All in Test 共用設定 `spor.relay_ch`／`relay_wiring`，USB 繼電器裝置序號仍用共用設定）。
  - 💡 點一下：選的 CH 反轉 0.6 s 再回原狀（先跳確認：點到 PS_ON 那顆主機會斷電一下、點到 PWR_SW 那顆 = 按一下電源鍵），用來確認哪顆繼電器接哪裡；擷取中不能點。
  - 開主機 180 s 沒連回 → 先 **PWR_SW 自動救**（`hostpower.pwrsw_cycle`）：長按 6 s 強制關機 → N6705 ARB 通道設 0 V（DUT 斷電）→ 等 5 s → 短按 0.5 s 開機 → 等連回（最多 180 s）再等 20 s 驅動，最多 2 次；救回就繼續下一個 case，不跳提示。救不回（或 PWR_SW CH =「無」、沒勾、跟 PS_ON 同一 CH）才照 0.092 跳提示等人。
  - PWR_SW 接 COM–NO（平常開路，吸合 = 按下電源鍵）；PS_ON 接 COM–NC（平常拉低開機，吸合 = 放開關主機）。接法選錯會變成一直按住電源鍵 → 用 💡 點一下確認。
- 測試：`tests/test_aer_smart_compare.py`（5）、`tests/test_pwrsw_relay.py`（9）、`tests/gui_smoke_tid4_13.py` 繼電器列真的顯示（ismapped、寬度、沒超出框）；全部 `tests/test_*.py` 通過。

## 0.093 ④「M.2 DUT 上電時機」可選主機開機瞬間上電；Test ID 4 上／下電順序表；報告「未到」改寫實測數值（2026-12-09）

- 使用者問「主機 off 後 PS 多久輸出下一個 test case 電壓」（原本：PS_ON 放開約 6 s DUT 就上電，主機斷電約 22 s、DUT 有電約 16 s）→ 懷疑 DUT 有電時 sideband（PERST#／CLKREQ#／SMBus pull-up）倒灌已斷電的主機、主機板上電時序亂掉卡 Q-code 00 → 使用者：「這可以試」。
- ④ 多一個下拉「M.2 DUT 上電時機」：
  - **主機關著時上電**（預設，原本）：主機還關著就 ARB 上這個 case 的電壓、擷取存檔，再開主機認碟。
  - **主機開機瞬間上電**：主機關著時 DUT 只放電到 0 V、示波器 arm 好（DUT 不上電）→ PS_ON 一拉低（`hostpower.cycle(on_boot=…)`）馬上 ARB 上電＋擷取；主機到 BIOS PCIe link training 還要好幾秒，DUT 趕得上被認到。這種模式不重跑 ARB（主機已在開機）。報告備註「PS_ON 拉低開機瞬間 DUT 在這個 case 的 VIN 上電 → 主機開機後認到」。
- 使用者：「HTML 未到都改為實測數值」：Rail 時序沒穿越門檻的說明「未到門檻」→「實測最高／最低 x V（門檻 y V）」（`sequencing.first_cross`）；IO 結果摘要的「未到：…」在 All in Test 0.318 改（ScopeWaveSaver 共用）。
- 使用者：「Test ID 4 可自動量測 VIN－Each rail time slot；each rail rise time；fall time 嗎？然後按前後排在 report 內」→ Test ID 4 報告多兩張表（`report.seq_order_tables`，資料 = Rail 時序整理）：**Power On 順序**（依 Δt 上電由小到大：VIN → 各 rail time slot、Rise time 10→90 %、穩態電壓）、**Power Off 順序**（依 Δt 下電：time slot、Fall time 90→10 %）；每格「平均（最小～最大）」ms，VIN（參考）排第一、沒量到的排最後，IBUS 不排。
- 測試：`tests/test_dut_on_boot.py`（6）、`tests/test_tid4_powerseq.py`（6）、`tests/gui_smoke_tid4_13.py` 下拉真的顯示（ismapped、寬度）；全部 `tests/test_*.py` 343 passed。

## 0.092 測試主機開機沒連回 → 暫停等人按電源鍵，連回自動繼續（2026-12-09 實機）

- 12-09 13:37 實機（Test ID 10 第 2 輪）：92.5 % 開主機 180 s 沒連回，95 % PS_ON 再重開一樣卡住 → 之後每個 case 都白跑 FAIL。主機板卡住時 5VSB 一直在，PS_ON 救不回來（早上 Q-code 00 也是長按電源鍵才好）。
- 開主機 180 s 沒連回（主機關著上電、case 間重開、Test ID 13 PWRDIS 重開）：這個 case 照樣記 FAIL，然後**暫停**：UI 跳提示「請長按測試主機電源鍵 5 秒關機、再按一下開機」（響一聲、狀態列紅字），每 5 s 看測試主機連線，連回（再等 20 s 驅動）就自動關提示、繼續下一個 case；最多等 2 小時，按 ■ 停止也會結束。
- 開機有連回、只是沒認到碟 → 照舊 FAIL、繼續，不暫停。
- 測試：`tests/test_host_hang_pause.py`（5）、`tests/gui_smoke_tid4_13.py` 提示視窗真的顯示／自動關；全部 `tests/test_*.py` 通過。

## 0.091 新增 Test ID 4 Power sequence、Test ID 13 PWRDIS（含 M.2 IO level VIH／VIL）（2026-12-09）

### Test ID 4 · Power sequence（使用者：「Power sequence 也加入」）

- ② 多一顆「⇅ Test ID 4 Power sequence」：正常上電（Power On：0 → VIN）／下電（Power Off：VIN → 0）各一個 case，VIN 用 t1 斜率（預設 1 ms，≈ N6705 OUTP ON），方向可選上／下／上+下；循環次數照「循環」。
- 標籤寫成「Power On（t1 1 ms Ramp up）」，擷取／報告走 Test ID 3 Ramp 那套：上電主機關著上電＋認碟、下電只記錄（「記錄」不判）、Rail 時序整理（Rise／Fall、Δt）、PJ2 設計對照、VIN slew、下電 VIN／VBUS fall time 圖；波形表 Power On／Power Off 並排。觸發 Either。
- 報告測量目的：Power sequence with Each rail（M.2）。排程吃 `4×n`。測試：`tests/test_tid4_powerseq.py`。

### Test ID 13 · PWRDIS（使用者：「把 pwrdis 加進來這個 UI 內，會透過 6705 ARB 去控制 pwrdis，M.2 會由主板供電」）

- **M.2 IO level VIH／VIL（item 9，使用者：「PWRDIS 增加一個 M.2 IO level VIH／VIL test case」）**：PWRDIS-2 的 pattern，但 H = VIH min、L = VIL max（預設同 All in Test 2.1 V／0.3 V，可改）；開機與 case 結束重開主機時 PWRDIS 停在 VIL max → VIH min 時碟要被 disable、VIL max 時碟要正常認到。

- 使用者選：**主機板供 M.2、N6705 只打 PWRDIS**；case **沿用 All in Test Test ID 13 的 PWRDIS-1～8**（`pwrdis.excel_io.SAMPLE_ROWS`，pattern 語法同 `pwrdis.pattern`）；**每個 case 都 PS_ON 重開主機認碟**。
- ② 多一顆「⏻ Test ID 13 PWRDIS」：參數 DUT 標稱（主機板供電，設計值對照用）、PWRDIS High（預設 3.3 V）、PWRDIS item（逐 case，預設 1–9）、End 沒寫時間停留（5 s）、IO level VIH min／VIL max（item 9）。N6705 用上面選的輸出通道打 PWRDIS（L = 0 V、H = PWRDIS High）。
- 一個 pattern 轉成一個 User Defined ARB（L／H 準位＋停留；> 262 s 拆段；PWRDIS-7 ×100 = 202 點）。I/O Run／Verify 本工具不跑主機 I/O → 略過，報告備註寫明。
- 每個 case：
  1. 主機在這個 case 的 Start 準位開好機（H:Start 或主機還沒在 L 開好 → PS_ON 重開，斷電期間 PWRDIS 設 Start 準位；L:Start 且上一個 case 已在 L 開好 → 不重開）。
  2. arm → ARB 跑 pattern，擷取第一個觸發（觸發斜率預設 Falling；VIN 是主機板 3.3 V 不會動 → ③ 主觸發請改 RSTn 或 VBUS）。不重跑 ARB（pattern 長）。
  3. 等 pattern 跑完 → 主機開著 rescan（只記錄）→ PS_ON 重開主機（斷電期間 PWRDIS L）→ 認碟 = 這個 case 的結果（PASS／FAIL；180 s 沒連回 = FAIL）。
- 開始前先把 PWRDIS 設 L（0 V、輸出 ON）再認碟；case 間不另外重開（`_reboot_between` 略過）；沒開自動認碟 → 跑完 PWRDIS 回 L、不判。
- Test ID 排程吃 `13×n`。
- 測試：`tests/test_tid13_pwrdis.py`（12）、`tests/gui_smoke_tid4_13.py`（兩顆按鈕、case 數、提醒文字真的顯示）；全部 `tests/test_*.py` 333 passed。

## 0.090 Ramp down：VIN／VBUS fall time 90→10 % 圖＋數字（2026-12-09 使用者：「ramp down vin/vbus fall time（SS）也要抓一張圖跟數字」）

- 每個 Ramp down case 用輔示波器的 VIN、VBUS 波形量 90 %→10 % 時間（起點／終點電壓 = 畫面前後穩定段；VBUS 停在主機板漏電的電壓也照實算到那裡），log 記一行「Ramp down fall time 90→10 %：VIN … ms；VBUS … ms」。
- 每次擷取多一張 `NNNN_下電_fall_time.png`（PC 繪圖）：VIN、VBUS 各一格，放大到 90→10 %，標準位、交越時間、fall time、slew（V/ms）。
- HTML：Test Result 表多「VIN fall 90→10 % (ms)」「VBUS fall 90→10 % (ms)」兩列（多次取平均）；波形總表、各次明細都放這張圖。
- VBUS 的 90→10 % 包含 PLP 撐住的時間（VBUS 先停在 VBUS_REG 約 2.9 V，RSTn ↓ 後才放電），單看放電段請對照「RSTn ↓ → VBUS ≤ 0.2 V」那列。
- 測試：`tests/test_ramp_down_fall.py`；`tests/test_report_power_seq.py` 圖數計算排除 fall time 圖。
## 0.089 測試環境照片帶進 HTML 報告；匯出 HTML 可選資料夾重產（2026-12-09 使用者：「請把環境照片改進去」「照片加入html」）

- 待測物列（測試人員後面）加「加入實測環境圖…」「全部清除」「已選 N 張」：All in Test 共用元件 `u2core.envphoto.controls`（0.317），跟 All in Test 主視窗同一組。照片 base64 內嵌進報告「測試環境照片」段落（`write_summary` 本來就有這段，之前沒地方加照片 → 顯示占位框）。
- ① 儀器連線區也放一個照片面板（12-09 使用者：「再多一個測試環境照片輸入」→「放在儀器連線區」）：All in Test 儀器連線中心同一個 `envphoto.panel`（縮圖＋說明＋移除），跟待測物列那組共用同一份清單。
- 「📄 匯出 HTML」一開程式就能按：先選整輪資料夾（預設最近一次擷取；要有 `run_info.json`），搬到別處的舊資料夾也能重產（例 `PJ2_EVT_test_2026\960GB\TestID10_…`）。
- 照片只在這次程式執行期間保留（同 All in Test）。要 PC 上 All in Test 也拉到 0.317，按鈕才會出現。
- 測試：`tests/gui_smoke_envphoto.py`（按鈕真的顯示、位置在測試人員後面、選資料夾、報告內嵌照片）；`tests/gui_smoke_simple.py` 11 passed。

## 0.088 PJ2 保護門檻：BUSPG release 出處改正（2026-12-09 使用者：「MP5519 去看一下設計」）

- `designref.VIN_LIMITS_FALLBACK["PJ2"]` 的「MP5519 BUSPG release ↑ 2.96–3.15 V」出處原寫「× FBD 100k/27k」→ 改為「VPGB_RISING × FBR(FBB) 150k/39k」（數值本來就是用 FBR 分壓算的：0.63 V × 4.846 = 3.053 V，只改說明文字）。

## 0.087 USB 繼電器中途掉線 → 自動重新連上再切換（2026-12-09 實機）

- 12-09 09:04 實機 log（Test ID 10 Case 1 85 %）：擷取完要拉低 PS_ON# 開主機 →「✗ 測試主機重開失敗：RelayError: 寫入繼電器失敗」；09:04:25 第 2 次要放開 PS_ON 時 Windows 已找不到 USBRelay（16C0:05DF），09:04:58 又出現。
- 繼電器程式在 All in Test 的 `u2core/usbrelay`（0.316）：寫入失敗 → 每 2 s 重新列舉、連線再寫，最多 45 s。本程式 `hostpower.cycle` 把恢復經過寫進 log（`relay.on_note = log`）。
- 要 PC 上 All in Test 也拉到 0.316 才有效。

## 0.086 拿掉「斷電前先讓 OS 正常關機」，改回硬斷電（2026-12-09 實機）

- 12-09 08:40 實機 log：08:40:08「⏻ 測試主機先正常關機（Linux systemctl poweroff）：10 s 後連線斷了 → 再放開 PS_ON」→ 08:41:01 PS_ON# 拉低開機 → 60 s、120 s 都沒連回（以前硬斷電約 50 s 連回）。繼電器沒有錯誤（讀回一致），不是 USB 問題。
- 原因：OS 關機後主機板停在 S5（軟關機）；PS_ON# 繼電器只是強制拉起 PSU，主機板不會自己開機（要按電源鍵）。
- 0.078 的 `hostpower.cycle(shutdown=…)` 保留，但 GUI 不再傳 `shutdown` → 改回 PS_ON# 直接斷電。180 s 沒認到碟就 FAIL（0.079）不變。
- 測試：`tests/test_host_graceful_off.py` 加 `NoGracefulInGuiTest`。

## 0.085 整輪資料夾名稱：Test ID＋SV item＋日期（2026-12-09 使用者：「主資料夾名稱：Test ID sv item_日期」）

- 以前：`<前綴>_<日期時間>_連續`（例 `960GB_20261208_145906_連續`）。現在（`capture.run_name`）：
  - Test ID → `TestID10_Voltage margin_20261209`、`TestID3_Voltage ramp_20261209`、`TestID11_Instant ON-OFF_20261209`（`/` 不能當資料夾名稱，改 `-`）；
  - 溫箱溫度點 → `TestID10_Voltage margin_25C_20261209`；
  - 其他 ARB 範本 → 範本名稱（例 `自訂 ARB（N6705 全形狀）_20261209`）；沒有 ARB（只擷取）→ `擷取_20261209`。
- 同一天同一個 Test ID 再跑 → 後面加 `_2`、`_3`（`capture.unique_dir`），不會蓋掉前一次。
- 「前綴」欄位不再用在整輪資料夾（只剩工具列「📷 存上下實圖」手動存檔的資料夾名稱用）。
- 測試：`tests/test_run_folder_name.py`；`tests/gui_tid10_chamber.py` 改成從新名稱讀溫度。

## 0.084 每次擷取的資料夾用 Test case 編號，不用時間（2026-12-09 使用者：「輸出結果資料夾可以有 test case 編號嗎 不要用時間」）

- 以前：`0001_145945`（序號＋觸發時間）。現在：
  - `0001_Case01`（序號＋這次跑的 Test case 編號）；
  - 循環多輪 → `0011_Case01_第2輪`；
  - 沒有 ARB case（只擷取）→ `0001_擷取`。
- 序號照舊放最前面：資料夾排序、檔名前綴 `0001_`、報告用 `0001_*` 找資料夾都不變；觸發時間照舊記在 summary.csv「觸發時間」。
- 整輪的資料夾（`<前綴>_<日期時間>_連續`）照舊帶日期時間，同一天跑多次才不會蓋掉。
- 測試：`tests/test_case_folder_name.py`。

## 0.083 HTML 一頁式總結：全部 case 一張表（2026-12-08 使用者：「HTML 一頁式總結 test case result 能否簡化」→ 選「全部 case 一張表」「兩個都改」）

- 一頁式摘要的「關鍵量測」（自動認碟／PC recognition／觸發／Rail 時序 4 列）換成 **Test case 結果** 表：Case／條件／結果／認碟，每個 case 一列。
  - 循環多次 → 合成一列：結果取最差（FAIL > N/A > 記錄 > PASS）；認碟每一次都列出（使用者：「認碟結果也要都有」）：「第 1 次 Gen5 x4、第 2 次 掉碟、第 3 次 Gen5 x4」；Test ID 11 沒跑的 case 寫「未執行」。
  - `report.case_summary` → All in Test `htmlreport.write_summary(summary_cases=)`（All in Test §0.313）；All in Test 還沒更新時自動退回原本的關鍵量測。
  - 觸發次數、Rail 時序仍在完整附錄（數字卡、Rail 時序整理表）。
- 測試：`tests/test_summary_case_table.py`。

## 0.082 Test ID 排程：每個 Test ID 的預估完成時間（2026-12-08 使用者：「每個 test id 要有預估完成時間」）

- 排程下面改成一行一個 Test ID：`1. Test ID 10 ×3　10 case → 30 次，約 40 分，預計 19:30 完成`；第一行是總數與「全部預計 hh:mm 完成」（跨日顯示「明天 01:20」）。
- 估法：每次擷取秒數 × 次數 ＋ ARB 長度。還沒跑時：勾「主機關著上電／重開主機」→ 每次 80 s（12-08 實機一個 case 1:18～1:20），沒勾 → 15 s；
  排程跑起來後改用這次實測的平均（含開機、認碟），標「實測」。跑中的那項用剩下的次數算，跑完的顯示實際完成時間。
- 測試：`tests/test_testid_schedule.py` 加 `test_eta_each_testid`、`test_eta_uses_measured_avg`。

## 0.081 Test ID 排程（2026-12-08 使用者：「可以多一個功能加入 test id 排程嗎」「UI 給我一個可以加入 test id 的功能，晚上可以放下去跑」）

- ② ARB 設定「循環」下面多一列 **Test ID 排程**：輸入 `10×3, 3×3, 11×3`（Test ID ×循環次數，逗號分隔；`10x3`、`TID11*2`、只寫 `10` = 1 次都可以），
  或選好 Test ID 與循環後按「＋ 加入目前 Test ID」；「清除」清空；按「▶ 排程開始（ARB＋擷取）」。
- 依序：切到那個 Test ID → 循環設成指定次數 → ⚡ ARB＋擷取；跑完（含報告）3 s 後自動下一個。每個 Test ID 用它自己目前的參數（例 Test ID 3 的 t1）與 case 勾選，各出一個資料夾與 HTML 報告。
- 下面一行顯示每項幾個 case、幾次擷取與總數（跑中標 ▶／✓），開始前可以先確認 case 數對不對（例 Test ID 3 完整 13 個 t1 = 26 case）。
- 按「■ 停止」→ 這個 Test ID 停完就結束排程；擷取出錯、掉盤停止（留現場）、沒開始（例 N6705 沒連線）→ 排程結束，log 列出已跑完的資料夾。
- Test ID 10 有溫箱溫度點時，整個溫度點流程跑完才換下一項。排程文字會自動存。
- 測試：`tests/test_testid_schedule.py`。

## 0.080 循環跑第二輪：case 表進度欄刷新（2026-12-08 使用者：「進行第二輪測試進度要刷新，有停留在第一輪結果」）

- 以前循環 3 次時，case 表「進度」欄一直留著第一輪的 ✓／✗，看不出這一輪跑到哪。
- capture 進度多帶 `round`（第幾輪 = (序號−1) ÷ 勾選 case 數 + 1）；UI 換輪時清掉整欄（`_case_clear_marks`），只顯示這一輪的結果。
- 測試：`tests/test_case_round_refresh.py`。

## 0.079 主機關著上電的 case：開機 180 s 沒認到碟就 FAIL（2026-12-08 使用者：「180 秒沒認到碟就 fail」「不用一直累加秒數去一定要認到碟，不然有些 case 時間花太久」）

- 以前：開主機最多等 240 s、120 s 還沒回來 PS_ON 再重開一次（重新計時），回來沒認到還要再重開主機確認 → 一個 case 最多花 6～7 分鐘，記「連線失敗」N/A。
- 現在（主機關著上電的 case，`capture.HOSTOFF_FAIL_S`＝180 s，設定 `nvme.fail_s` 可改）：
  - PS_ON 拉低開機起 180 s 內主機沒連回 → **FAIL**「開主機 180 s 內沒認到碟」，不再 PS_ON 重試，直接跑下一個 case；
  - 主機回來但沒認到碟（掉盤／降速…）→ **FAIL**，不再重開主機確認；
  - 只有認碟指令本身失敗（連線問題）才照舊處理。
- 主機關著上電的 case 不再 PS_ON 重試，所以 0.077「重試時 DUT 先斷電」不會再觸發（程式保留）。
- 測試：`tests/test_host_retry_dut_off.py` 加 `test_host_not_back_in_180s_is_fail`、`test_back_but_no_drive_fail_no_reboot`、`test_host_off_case_limits_boot`。

## 0.078 斷主機電前先讓 OS 正常關機（2026-12-08 使用者：「the same fail」→ 選「關主機前先正常關機」）

- 實機 Test ID 10 ×3 第二輪（含 0.077）：110 % 主機開機卡住，DUT 斷電再 PS_ON 重開也回不來（「DUT 斷電也一樣」）→ 不是 DUT，是主機本身卡住（Q-Code 31／32），之後每個 case 都回不來。
  懷疑：每個 case 都在 OS 開著時直接斷 PS_ON（硬斷電），AM5 主機板重新做記憶體訓練，又被 120 s 重試／下一個 case 斷電打斷。
- `hostpower.cycle(shutdown=…)`：PS_ON 放開前先叫 OS 關機（`hostpower.os_shutdown`：Linux `sudo -n systemctl poweroff`、Windows `@poweroff`），
  等連線斷（最多 30 s）再等 8 s 才放開 PS_ON；log「⏻ 測試主機先正常關機（…）：x s 後連線斷了 → 再放開 PS_ON」。
  主機沒連著或指令送不出去 → 照舊直接斷電。開機那段不變（PS_ON 拉低開機）。
- 測試：`tests/test_host_graceful_off.py`。

## 0.077 開機卡住重試時 DUT 先斷電（2026-12-08 使用者：「一樣存在主機問題」「這樣不對」→ 選「重試時 DUT 先斷電」）

- 實機 Test ID 10 ×3：105 % 以前都 PASS；107.5 % 起主機關著上電 → 開主機 4 分鐘沒回來，PS_ON 再重開一次也一樣，
  之後每個 case 都等 6.5 分鐘、記「連線失敗」（N/A），連 85 % 也回不來。
- `hostpower.cycle(retry_off=…)`：開機 120 s 沒回來、PS_ON 再重開那次，主機斷電期間先把 DUT VIN 放電到 0 V、停在 0 V（`Capture._dut_zero_fn`），只開主機。
- 主機在 DUT 斷電時才開起來（主機本身正常）→ `Capture._dut_back_boot`：PS_ON 放開 → DUT 回到這個 case 的 VIN → 再開一次主機認碟：
  - 開得起來、認到 → PASS（說明寫「第一次開主機沒回來；DUT 斷電主機開得起來 → DUT 回到 VIN 再開機後認到」）；
  - 又要 DUT 斷電才開得起來 → **FAIL**（「DUT 在這個 case 的 VIN 上電時測試主機開不了機」），主機已經開好，下一個 case 照常跑；
  - DUT 斷電也開不起來 → 主機本身卡住，照舊 N/A「需人工處理」。
- 測試：`tests/test_host_retry_dut_off.py`。

## 0.076 波形總表：每個 case 跑多次 → 每次擷取並排（2026-12-08 使用者：「每個 loop 測 3 次，report 是用疊圖嗎？還是各別抓？」「3 張並排：波形總表每格放 3 張小圖」）

- 以前每格只放第 1 次有抓到的那張，其他次只在後面各次段落。
- 現在任一格有 2 次以上：
  - Test ID 10／11 等（`_wave_grid`）：改一列一個 case（整列寬），第 1、2、3… 次並排；
  - Test ID 3（`_ramp_wave_grid`）：每個 t1 兩列（Power On／Power Off），每次擷取並排，VIN ramp 放大圖跟在各自下面。
  只有一次 → 版面跟以前一樣。圖說寫序號與認碟結果。
- 測試：`tests/test_wave_grid_tries.py`；`test_report_power_seq`、`test_tid10_report` 更新預期。
## 0.075 測試主機開機卡住 → PS_ON 自動再重開一次（2026-12-08 使用者：「100 % 不可能有問題」「bios = 31／32」「改成 PS_ON 重開」）

- 實機 Test ID 10 100 %／105 %：主機 PS_ON 開機後 4 分鐘都沒回來，主機板 Q-Code 停在 31／32（BIOS 早期初始化卡住；主機沒接螢幕），被記成「連線失敗」——不是 DUT 問題。
- `hostpower.cycle`：開機後 `RETRY_AFTER_S`（120 s，平常 50 s 就回來）還沒連回 → PS_ON 放開 5 s 再拉低，重新計時（`RETRIES` = 1 次）；
  回來了說明寫「第一次開機沒回來，PS_ON 再重開 1 次」，還是沒回來才記「需人工處理」。
- 測試：`tests/test_host_reboot.py` 加 `test_first_boot_hangs_retry`、`test_retry_disabled`。

## 0.074 輔時基中途沒還原 → 下次開始擷取先改回（2026-12-08 使用者：「6104 波形怪」「VIN／VBUS」）

- 實機：Test ID 3 補跑到一半停止、程式重開（關程式時 VISA 卡住直接結束，`_restore_timebase` 沒跑到），輔 6104B 停在 Ramp 用的 1 s/div、Delay −1 s；
  重開後讀回當成使用者設定，Test ID 10 輔畫面 10 s 寬，VIN／VBUS 上電看起來是平線。
- Ramp 第一次改輔時基前，把使用者原本的時基寫到 `%APPDATA%\scope_wave_saver\slave_timebase_restore.json`；正常還原後刪掉。
  開始擷取時這個檔還在 = 上次沒還原 → 先把輔時基改回去、log 註明。
- 12-08 使用者：「我有調到 6104 水平，跑 margin 要調回來正確」→ **Test ID 10 開始前輔 6104B 時基一律設成標準 0.05 s/div、Delay 0.2 s**
  （`SLAVE_TB_STD`；觸發點第 9 格：前面 450 ms 看上電前、後面 50 ms 量穩態），手動調過也會改回，log 寫原本的值。其他 Test ID 照舊用示波器目前設定。
  （0.109 起 Delay −0.1 s、觸發點第 3 格，跑完改回原本的。）
- 測試：`tests/test_slave_tb_pending.py`（含 `StdTimebase`）。

## 0.073 VBUS「放電到 0 V」門檻 0.1 → 0.2 V（2026-12-08 使用者：「VBUS 現在是 100 mV」）

- 主機板漏電改善後，Ramp down 後 VBUS 殘留約 100 mV，剛好卡在舊門檻 0.1 V → 有時算放到 0 V、有時寫「停在 0.10 V」，報告不一致。
- `VBUS_ZERO_V` 改 0.2 V：100 mV 一律算放電到 0 V，記 RSTn ↓ 後多久降到 0.2 V；報告列名、放大圖標註跟著改「≤ 0.2 V」。仍只記錄、不判。
- 測試：`tests/test_ramp_down_vbus.py` 加 `test_100mv_residual_counts_as_zero`。

## 0.072 Ramp down t1 長（≥ 數百 ms）：觸發後也包住整段 t1（2026-12-08 實機 Test ID 3 #26）

- #26（t1 5000 ms down）：PLP 撐不到 VIN 掉完，RSTn 在 ramp 中間就拉低（= 觸發），觸發後 VIN 還要再掉約 3–4 s；輔畫面觸發後只留了 VBUS 放電的 1.3 × 1.4 s
  → 只看到一段 ramp（slew 沒算到：「畫面內 VIN 只變化 −2.02 V」）。
- `ramp_timebase` Ramp down：觸發後長度 = 1.3 × max（VBUS 放電時間, t1）。
- 測試：`tests/test_ramp_down_vbus.py` 加 `LongDownPost`。

## 0.071 主機關著上電流程：測試主機開機後連不回來（2026-12-08 實機 Test ID 3 #21／#23／#25、Test ID 10 #4／#5）

- 現象：PS_ON 拉低開機後 240 s 都沒連回（log 連「測試主機：」狀態變化都沒有），但使用者重開 ScopeWaveSaver 後 1 分鐘內就連上 → 主機本身有開機，是程式的自動重連卡住。
- 最可能的原因（Autotest_tool §0.307 修）：自動連線走 ETH／SSH，主機開機中 sshd 已經能登入、但開 session 通道卡住；paramiko `exec_command` 沒給 timeout
  → 最多等 3600 s，自動連線整個卡死。Autotest_tool `plp5/agent.py` 改成開通道最多等 20 s，逾時下一輪再試。
- 本 repo：`hostpower.cycle(note=…)`：等開機時每 60 s 記一次自動連線的狀況（`pclink.autolink_note`），逾時說明也帶上，下次發生看得出卡在哪。
- 測試：`tests/test_host_reboot.py` 加 `test_never_back_logs_autolink_note`。

## 0.070 Ramp down：VIN 下降前多留穩態、slew 起點電壓、輔 P Mean 避開 ramp（2026-12-08 實機 Test ID 3 `960GB_20261208_100900_連續`）

- **#4（t1 3.3 ms down）slew 沒算到**：PLP 這次撐 175 ms（#2 量到 134 ms）→ VIN 在輔畫面左緣 22 ms 就掉完；`slew_rate` 用前 5 % 畫面（20 ms）的中位數當起點，
  大半已經是 0 V → 「變化只有 0 V」。→ 前後 5 % 算不出完整擺幅時，改用中間電位第一次交越切成前後兩段各取中位數（實機 #4 重算 −1.00 V/ms、10–90 % 2.61 ms）。
- **輔時基**：Ramp down 觸發前除了 1.3 ×（t1 ＋ PLP 撐住）再多留 0.8 格穩態（`PRE_STEADY_DIV`）。實機 t1 1.65 ms → 0.5 s/div、觸發點第 1.5 格。
- **輔 P Mean（下電前 VIN／VBUS／BUSPG）**：以前取觸發點前 0.3–2.3 格，Ramp down 時 VIN 早已在掉／是 0 V（實機 #4 VIN 0.055 V、#6 0.12 V、#10 2.39 V）。
  → `pmeas.mean_gate(…, lead_s)`：輔的 Gate 再往前讓 1.15 ×（t1 ＋ PLP 撐住），取 VIN 開始掉之前的穩態；主（8 CH）照舊（觸發前各 rail 還在）。
- 測試：`tests/test_ramp_down_vbus.py` 加 `SlewLeftEdge`、`MeanGateLead`；`test_tid3_ramp_capture` 更新輔時基預期。

## 0.069 HTML 報告不放 .csv／.trc 檔案連結（2026-12-08 使用者：「HTML 不要點 csv … 那些檔案，因為只會提供 html 出去，點了會沒檔案」）

- 以前每個 case 段落最後有「原始波形：P量測.csv · 主_8208HD_C1_CORE.csv …」連結（相對路徑），只把 `報告.html` 寄出去時全部點不開。
  → 拿掉連結；報告裡的圖本來就內嵌（data URI），單獨一個 HTML 就看得完整。原始波形檔照樣存在每次擷取的資料夾。
- 測試：`tests/test_html_no_file_links.py`。

## 0.068 Ramp down VBUS 停在約 0.9 V 註明「主機板漏電」（2026-12-08 使用者：「VBUS 停在 0.89 V，沒錯是 DUT 斷電後，主板漏電」）

- 實機 `960GB_20261208_100900_連續` #2：RSTn ↓ 後 VBUS 放到約 1.5 s 停在 0.89 V（主機開著，PERST# 等經 DUT pull-up 反灌）。使用者確認是主機板漏電、正常現象。
- log 改成一般訊息（不再 ⚠、不再打問號）；報告 Test Result「RSTn ↓ → VBUS ≤ 0.1 V」寫「停在 0.89 V（主機板漏電）」，
  畫面結束還在降的寫「停在 x V（還在放電）」；放大圖標「停住：主機板漏電」。

## 0.067 P Mean Gate：觸發點靠右邊緣時不再退回整個畫面（2026-12-08 實機 Test ID 10 `960GB_20261208_094127_連續`）

- 現象：IO 結果摘要「VIN 對 ARB」有觸發的 7 個準位全 FAIL（VIN 0.40–0.47 V／ARB 2.97–3.63 V，−86 %）；「VIN 對保護門檻」也拿這個值寫「越過 UVLO」。
  強制擷取的 3 個（85 %、115 %、120 %）反而對（畫面整段都是同一個電壓）。
- 原因：輔 6104B 0.05 s/div、Delay 0.2 s → 觸發點第 9 格，觸發後穩態段只剩 0.7 格；`pmeas.mean_gate` 以前「不到 1 格就不設 Gate」
  → 示波器 P Mean 算整個畫面（9 格是上電前 0 V）→ VIN 3.3 V 平均成 0.45 V。
- 修正：穩態段 ≥ 0.5 格就照用（這個例子 9.3–10 格 = 觸發後 15–50 ms）；不夠就把讓開觸發點的距離從 0.3 格縮到 0.1 格再試，還不到 0.3 格才不設 Gate。
  上電／下電（觸發前）都一樣。**這次的報告是擷取當下的 P Mean，要重跑 Test ID 10 才會更新。**
- 測試：`tests/test_pmeas_fixed.py` 加 `test_trigger_near_right_edge`。

## 0.066 Test ID 3 Ramp down：輔（6104B）抓到 VBUS 放電到 0 V、VIN ramp 放大圖（2026-12-08 使用者：「960GB_20261208_091752_連續 ramp down 波形不完整，沒有完整 ramp down slew time（6104）」「VBUS 也要抓到放電 0 V 波形」）

實機 #2（t1 1.65 ms Ramp down）：輔 0.1 s/div、觸發點第 9 格——VIN 1.65 ms 的下降在畫面上只是一條直線（slew 有算到 −1.98 V/ms，但看不到）；
觸發（RSTn ↓，PLP 撐住 138 ms）之後只剩 1 格（100 ms），VBUS 從 PLP 撐住的約 2.9 V 才剛開始放電就沒了。
- **輔時基觸發後也要包住 VBUS 放電**：`ramp_timebase(t1, down, …, hold, dis)`——觸發前 1.3 ×（t1 ＋ PLP 撐住 hold）、觸發後 1.3 × VBUS 放電時間 dis，
  T/div 取 1-2-5、觸發點放 0.5 格刻度（至少第 1 格，看得到 VIN 穩態）；使用者時基前後都夠就照用。
  實機那組（hold 138 ms、dis 先猜 2 s）→ 0.5 s/div、觸發點第 1 格。主觸發後等輔的時間改成「輔觸發後的長度 ＋ 1 s」。
- **學 VBUS 放電時間**（`_vbus_learn`，同 PLP hold 的學法）：RSTn ↓ 後 VBUS ≤ 0.1 V 的時間 → 下一個 Ramp down 照用；
  畫面結束還在降 → 用後半段估指數放電、算到 0.1 V 的時間拉長（最多 20 s）；停在某個電壓不再降（主機開著 PERST#／CLKREQ# 反灌，同 0.038「VBUS 殘留 1 V」）
  → log 寫停在幾 V、不再拉長。
- **VIN ramp 放大圖** `<序號>_VIN_ramp放大.png`（PC 用輔存下來的資料畫，Ramp up／down 都有）：左 = VIN 10 %–90 % 放大，標 10 %／90 % 準位與交越時間、標題寫 slew 與 10–90 % 時間；
  右（只有 Ramp down）= VIN 0 V → RSTn ↓ → VBUS 放電整段，標 PLP 撐住時間、VBUS 到 0.1 V 的時間。
- **報告**：Test ID 3 波形表 Power On／Power Off 每格下面加放大圖；Test Result 表多一列「RSTn ↓ → VBUS ≤ 0.1 V (ms)」（沒到 0 V 寫「未到 0 V（x V）」）；
  每個 case 段落多放大圖。合併圖（主＋輔同一張）Test ID 3 的時間軸照這個 case 的時基（以前整輪固定第一個 case 的，Ramp down 放長的時基會被切掉）。
- 測試：`tests/test_ramp_down_vbus.py`。

## 0.065 Test ID 10 報告修正（PJ2 M.2）：Rail 時序整理空白、VIN 對 ARB 全 N/A、PHYIO 被雜訊判未到（2026-12-08 使用者：「Test ID 10 · 25 °C report 有些不合理」）

實機 `960GB_20261208_083355_連續`（PJ2 M.2、10 個準位）：
- **Rail 時序整理 VIN／VBUS／IBUS／BUSPG／DDRVPP／PHYIO 整列空白、Δt 寫「參考」**：rail 標稱 `VNOM` 是 U.2（EQ1）的值
  （VIN／VBUS 12 V、DDRVPP 2.5、PHYIO 1.2、BUSPG 3.3），M.2 永遠到不了 90 % 門檻。→ `rails.vnom_for(vin, top)`：照 VIN 標稱選 DUT 設計表
  （PJ2：DDRVPP 1.8、PHYIO 0.91、CORE 0.78、BUSPG 1.8…）的 typ，VIN／VBUS 用這個 case ARB 的最高電壓（Test ID 10 = 該 margin 準位）。
  上電時序（`sequencing.default_rails(vnom)`）、觸發重試準位、Auto scale 計畫都改用它。**已存的 run 資料夾 Rail 表是擷取當下算的，要重跑才會更新。**
- **IO 結果摘要「VIN 對 ARB」整欄 N/A**：改用 VIN 穩態（示波器 P Mean）對這個準位的 ARB 電壓，容許同 All in Test arbcheck ±5 %（至少 0.3 V）；
  輔畫面只有 200 ms、放不下 3 s 的 ARB，只比準位、不比時間。
- **「到正常輸出」PHYIO 每個準位都「未到」**：P Mean 0.921 V 在設計 0.8963–0.9236 內，但波形等距抽點帶高頻雜訊（最高 0.946）→
  改成分段平均（每段 = 原始 n 點的平均）。實機 #5 重算：PHYIO「是」（294 點連續在範圍內）。
  **DDRVPP 仍「未到」是實測**：穩態 1.766 V 比設計 min 1.773 V 低 7 mV（−0.4 %），log 也寫「偏低」。
- 測試：`tests/test_tid10_m2_nominal.py`。

## 0.064 Test ID 3 Ramp down 只記錄、不判（2026-12-08 使用者：「Ramp down 不判 fail 只記錄」）

- `TestID_結果.csv` 的 PC recognition：Ramp down（下電）case 寫「**記錄**」（原本是 N/A＋「沒有啟用自動認碟」），備註寫只記錄哪些
  （8 CH 下電波形、VIN slew rate、VIN 0 V → RSTn ↓）、下電後 DUT 沒電不認碟。
- 報告：「記錄」不是 N/A，Test ID 結果表不會被拿掉；總判定只看 PASS／FAIL（down 不會把整份拉成 FAIL）；關鍵量測寫「只記錄 n」；
  每個 case 段落的判定欄空白、明細多一列「判定：只記錄（Ramp down 下電，不判）」。PLP 列 0.063 已改「—（下電）」。
- 測試：`tests/test_tid3_ramp_capture.py` 加 `DownRecordOnly`（模擬跑 up＋down）。

## 0.063 Test ID 3 報告：波形每個 t1 一列、Power On／Power Off 並排；Ramp down 的 PLP 列不判 Fail（2026-12-07 看示範報告後使用者「改成你建議」）

- **Test Result Waveform**：Test ID 3 改照 12-04 人工報告——每個 t1 一列，左 Power On（Ramp up：VIN 上升＋8 CH 上電）、
  右 Power Off（Ramp down：VIN 下降＋8 CH 下電），主＋輔同一張；缺的 case 寫「—（沒有這個 case）」。其他 Test ID 照舊一列三張。

- Test Result 表「PLP（BUSPG > 1 V）」：Ramp down 是下電，BUSPG 本來就會掉，原本顯示紅色 Fail 會被誤會 → 改成「—（下電）」、不判。
  Ramp up 照舊判。測試：`tests/test_tid3_ramp_capture.py` 加 `ReportDownPlp`。

## 0.062 CDM 顯示 w2agent 背後診斷（2026-12-07 使用者：「CDM Linux／Win11 有落差」「Agent 不能看出問題嗎」「背後診斷就好」）

- All in Test w2agent 2.3（Autotest_tool 0.305）每次 `@cdm` 跑完自動診斷：環境（I/O 優先順序、電源計畫、ASPM、link、驅動）、
  佇列有沒有並行（RND4K Q32T16 ÷ Q1T1 讀 < 4 倍算沒並行），疑似才用 w2agent 子行程／WMI 獨立行程各重跑 3 s 比對，
  給結論：w2agent 的問題／Win11 本身（列出可疑設定）／當時暫時現象／正常。
- 這裡（Win11 測試主機）：CDM 視窗記錄框多一行「🔎／⚠ 背後診斷：…」，存 CSV／複製文字開頭多一列「背後診斷」。不加按鈕。
  舊版 w2agent 沒有這行 → 照常。Linux（fio）不做這個診斷。
- 要 Win11 升到 2.3：中控 PC 的 Autotest_tool pull 到含 0.305 的 main，連上 Win11 時自動升級。
- 測試：`tests/test_cdm.py` 加 `test_win_background_diag`。

## 0.061 型號／容量／PCBA 版本／測試人員輸入（同 All in Test）帶入報告；沒進溫箱一律標 25 °C 室溫（2026-12-07 使用者）

使用者：「Dual scope 多一個案子 容量 版本輸入（跟 All in Test 一樣）爾後帶入報告內，還有沒有進溫箱的一律標 25 度室溫」

- **主視窗上方一排**（工具列、狀態列下面，跟 All in Test 主視窗最上方同一排、同字級）：型號（案子，例 PJ2）／容量（例 960G）／
  PCBA 版本（下拉讀 All in Test `pcba_matrix`，也可手打）／測試人員（第一次 = Windows 使用者名稱）；記住上次輸入（settings）。
- **報告**：開始擷取時寫進 `run_info.json`（`dut_manual`）；表頭「受測裝置」最前面列「型號（人工輸入）／容量（人工輸入）／PCBA 版本」
  （欄名同 All in Test `reporthdr.MANUAL_FIELDS`，空白不列），「測試資訊」加「測試人員」「溫度」。
- **溫度**：有 SU-221 溫度點 → 用溫箱溫度；沒進溫箱一律 **25 °C（室溫）**——報告標題「Test ID n · 25 °C」、測試資訊「溫度 25 °C（室溫（沒進溫箱））」、
  Test ID 10 IO 表的輸入變因「… @ 25 °C」。舊的 run 資料夾重產報告也照這個規則。
- 測試：`tests/gui_dut_fields.py`（欄位真的有顯示＋寬高、存檔、擷取後報告表頭）。

## 0.060 Test ID 10 報告對齊 All in Test：直接用 All in Test 的 IO Measurement 統一表（2026-12-07 使用者選「全部對齊 All in Test」）

- All in Test 的 Test ID 10 報告實際是 `u2core.iotable.report_parts`（11-12 使用者核准的 IO Measurement 統一表），這裡直接呼叫同一份程式：
  ① **結果摘要**（一個準位一列：判定、VIN 對 ARB、到正常輸出 = DesignSpec min／max「是 n／判 m」、沒到／缺的通道、備註）
  ② **VIN 對保護門檻（OVP／UVLO）**（Autotest_tool 0.304 才有；舊版 Autotest_tool → 不放、log 提醒）
  ③ **IO Measurement 明細**（一個準位 × 一根通道：示波器 · CH、訊號名、正常值（DesignSpec）、實測 mean／min／max、到正常輸出；收合）
  ④ **VIN 保護門檻定義**（收合）
- 每一次擷取 = 一筆 IO 紀錄：各通道波形讀這次存的 .trc（沒有讀 .csv，等距抽 5000 點）、P Mean 放 means、認碟結果照原判定。
- DUT 設計表照 VIN 標稱選（`powerprofile.match_vin`：M.2 → M2_3V3、U.2 → U2_12V），出完表改回原本的設計表。
- 0.059 的自組 Test Result 表、設計值欄、底色、設計範圍 Pass／Fail 列拿掉（改由 All in Test 的「到正常輸出」）；通道對照＋波形一列三張照舊。
  其他 Test ID（3／5／11／12）的 Test Result 表不變。擷取 log 文字改「設計值對照（參考，不判）」。
- 之後流程（使用者 12-07）：先在這個小 UI 確認 Abnormal VIN，再移植到 All in Test。

## 0.059 DC margin（Test ID 10）帶入 EQ1／PJ2 設計值比較，加 OVP／UVLO 門檻（2026-12-07 使用者）

使用者：「DC margin 帶入 EQ1／PJ2 比較」「OVP／UVLO spec in」

- **DUT 自動選**：VIN 標稱 < 6 V → PJ2-GW3T84P（M.2 3.3 V）、否則 EQ1（U.2 12 V）。各 rail 設計值從 Autotest_tool
  `dut_power/M2_3V3_PowerIC_DesignSpec.json`／`U2_12V_PowerIC_DesignSpec.json` 讀（單一來源；讀不到用內建備用值並註明）。
- **報告 Test Result 表**（Test ID 10）：多一欄「設計值（PJ2／EQ1）」= typ 與 min–max；各 rail 平均在範圍內標綠、超出標紅
  （有設計範圍時電壓顯示到 3 位小數）；加一列「PJ2／EQ1 設計範圍」：每個準位全部 rail 在範圍內 = Pass，否則 Fail＋列出偏高／偏低的 rail。
  VIN 是 margin 設定本身、不判；設計檔沒有範圍的 rail（RSTn、VBUS…）只列 typ。
- **VIN 保護／偵測門檻（OVP／UVLO）**：VIN 設定那列下面每個門檻一列，用實測 VIN 平均（沒量到用設定值）比門檻 min–max：
  綠 未觸發、黃 臨界（落在 min–max 之間，看個體）、紅 越過。
  - PJ2：MP5519 VIN UVLO ↓ 2.1–2.3、RT5147 AVIN UVLO ↓ 2.4–2.6、MP5519 VBUS_DET 2.74–2.91、BUSPG release ↑ 2.96–3.15、
    RT5147 AVIN POK OV ↑（旗標）3.38–3.62、MP5519 VCLAMP（Input OVP，MODE LOW）3.7–3.95、RT5147 AVIN OV ↑ 3.8–4.0 V
  - EQ1：Reset IC R3150N018A −VDET 5.91–6.09、SGM41664 VBUS_DET 8.11–8.83、BUSPG release ↑ 9.20–10.23、Input OVP（float 12 V）13.77–14.45 V
  - PLP IC 的 VBUS_DET／BUSPG release／Input OVP 由 Autotest_tool `u2core.plpparams.calc` 依線路圖分壓算（最差組合）；RT5147 取 DS-P00 p.9。
  - 對照 12-07 實機 PJ2：85 % 低於 BUSPG release、90／92.5 % 臨界（都 FAIL）；95–110 % 未觸發（PASS）；115 % VCLAMP 臨界、120 % 越過（沒觸發）。
- **擷取 log**：Test ID 10 每個準位一行「PJ2 設計對照：全部在設計範圍內／⚠ 超出 …」，VIN 碰到門檻再一行「碰到保護門檻：…（臨界／越過）」。
- 打包：`ScopeWaveSaver.spec` 加 `U2_12V_PowerIC_DesignSpec.json`。
- 測試：`tests/test_dcmargin_design.py`；`tests/test_tid10_report.py` 更新表頭／VIN 列斷言。

## 0.058 Test ID 3 Ramp：跟 Test ID 10 一樣抓上電／下電波形、VIN slew rate、PLP 放電 5 s（2026-12-07 使用者）

使用者：「Ramp 也可以等同 Test ID 10 抓圖方式，不過有 ramp up／ramp down，這也要有 VIN slew rate」
「Ramp up ＋ 8CH on waveform；Ramp down ＋ 8CH off waveform」「PLP 有放電時間，所以每次 PC on/off 時間要大於 3~5 秒」

- **Ramp up**：跟 Test ID 10 一樣——主機關著、DUT 放電到 0 V、等 RSTn 掉下來才 arm → ARB ramp up → 主（8 CH）抓上電波形 → 開主機認碟。
- **Ramp down**：不關主機（DUT 停在上一個 Ramp up 的 VIN），直接 arm → ARB ramp down → 主抓 8 CH 下電波形；下電後 DUT 沒電、不認碟。
- **輔（VIN）時基每個 case 自動調**：使用者設的時基包得住整段 ramp（t1 ≤ 5.6 格）就照使用者的；包不住（長 ramp，例 1000／5000 ms）
  → T/div 取 1-2-5 刻度讓 ramp 約佔 5.6 格；Ramp up 觸發點放第 7.5 格（前面看整段上升）、Ramp down 放第 3.5 格（後面看到降到 0）。
  主（8 CH）照使用者時基（10 ms/div）。整輪跑完把輔時基改回使用者設的。
- **P Mean 量測範圍每個 case 依方向**：上電 = 觸發後的穩定段、下電 = 觸發前的穩定段（兩台都改；方向沒變就不重送）。
- **VIN slew rate**：輔示波器 VIN 波形，前後 5 % 的中位數當起點／終點，10 %→90 % 交越時間 → V/ms（上升 +、下降 −）。
  畫面內的變化不到這次 ARB 擺幅 70 %（只看到一段 ramp）或交越點不在畫面內 → 不算、log 提醒。
  寫進 log、每次的 info.json（`slew`），報告 Test Result 表加一列「VIN slew rate (V/ms)」（各 case 平均）。
- **Ramp down 觸發前要包住 PLP 撐住的時間**（12-07 實機 case 2／4：VIN 掉到 0 V 之後 DUT PLP 還撐住 RSTn ≥ 96 ms，觸發時 VIN 早就是 0，
  畫面看不到下降）→ Ramp down 觸發點放第 9 格，觸發前包住 1.3 ×（t1 ＋ PLP 撐住時間）；第一次先猜 0.5 s，
  之後每個 Ramp down 從波形量「VIN 降到 0 → RSTn ↓」更新（量不到 = 畫面還不夠長 → 加倍）。報告 Test Result 表加「VIN 0 V → RSTn ↓ (ms)」。
- **N6705 模組跟不上提醒**：12-07 實機 CH3 N6773A，t1 1.65／3.3 ms 的 VIN 10–90 % 都量到約 13 ms（模組本身的反應，不是 ARB 斜坡）
  → 量到的 10–90 % 時間 > 2 × 0.8·t1 ＋ 1 ms 就 log「這個通道的模組跟不上這個斜坡」。實機改用 CH1 N6754A（高效能，上升 < 1 ms）。
- **PLP 放電時間**：DUT 0 V 停留由 1 s 改 **5 s**（`OFF_S_DEF`；ARB 前下電、主機斷電期間 DUT 上下電、case 間重開都一樣）；
  上一個 case 已經停在 0 V（Ramp down）→ 從 ARB 跑完起算，停滿 5 s 才跑下一個 Ramp up。PS_ON 斷電原本就至少 5 s（`hostpower.OFF_S`）。
- 測試：`tests/test_tid3_ramp_capture.py`（slew rate 上／下／只看到一段、時基計算、上下電判斷、每 case 時基與還原、PLP 停滿）。

## 0.057 示波器 Label 水平錯開、關掉的通道不讀（2026-12-07 使用者：「這個 label 要分開點（all test id）」「slave 我把 IBUS disable」）

- 各通道 Label 以前都在觸發點（LabelsPosition 0），電壓接近的 rail（DDRVPP／GPIO、NFIO／PHYIO…）疊成一團。
  → 每次 arm 前依目前時基把兩台各通道 Label 平均排在畫面 0.6～9.4 格（`busname.label_pos_cmds`），所有 Test ID 都適用。
- 示波器上關掉的通道（`Cn:TRACE?` = OFF，例 6104B C4 IBUS）這次不讀、不存、不畫，log 記一行。
- 測試：`test_tid10_waveform_fix.LabelSpread`、`DropOffTraces`。

## 0.056 Test ID 10 每個 case 第 1 次都沒觸發：等 RSTn 真的掉下來才 arm（2026-12-07 交給 Claude 實機操作 DC margin）

- 實機（case 4 100 % 連跑 3 輪，主觸發 C8 RSTn Either 0.68 V）：**每一輪第 1 次 ARB 都沒觸發**，重試 1～2 次才觸發；
  DUT 已經在 0 V 停很久的那次第 1 次就觸發。原因：DUT 有 PLP，VIN 放電到 0 V 只停 1 s，RSTn 還被撐在高電位，ARB 上電時沒有上升沿。
- 修正：ARB 從 0 V 開始的 case，arm 之前先用主示波器強制擷取讀觸發通道的 Mean（`C8:PAVA? MEAN`），
  **掉到觸發準位一半以下才 arm、跑 ARB**（最多等 30 s，等超過照跑並記 log）；讀完清掉 P 量測統計（`CLEAR_SWEEPS`），不影響 P Mean。
- 開始前認碟時 DUT 沒電（例如上一次停止後輸出 0 V）：主機重開期間 DUT 開到 VIN 標稱再認碟（以前沒開，開始前一定認不到、不開始）。
- Auto scale：沒有預期電壓的通道（IBUS 電流）不做上限／「刻度過大」（以前 IBUS 20 mA/div 被拉成 1 mA/div）。
- 輔 6104B：實機改成 0.02 s/div、Delay 0.06 s（觸發點在右邊 80 %，VIN 上升整段在畫面左半邊；使用者：「輔視窗往前移」）。
- 測試：`test_tid10_waveform_fix.WaitTrigLow`。

## 0.055 Test ID 10 溫度點：SU-221 0／25／50 °C 自動控溫（2026-12-07 使用者：「在 DC margin 加入 SU-221 0/25/50 degree 控制，會量三種溫度下的 DC margin」）

- ② Test ID 10 參數下多兩列（共用元件 `u2core.chamberpanel`，跟 All in Test Test ID 10 同一個樣子、同一份溫箱設定）：
  - **溫度點** `0/25/50` °C ＋「用溫箱自動設溫（每個溫度點自動設溫、到溫才跑全部 case）」＋ 到溫 ±°C、維持 s
  - **溫箱 SU-221**：COM／連線、PV／SV／模式即時讀值、設溫定值運轉、待機、SU-221 設定…（測試中鎖住手動控溫）
- 勾選且溫箱連著，按「⚡ ARB＋擷取」：每個溫度點 SU-221 設溫 → 量測溫度進入 ± 範圍並維持 N 秒 → 跑完全部勾選的 case → 下一個溫度。
  每個溫度一個資料夾（`DUT1_0C_…`、`DUT1_25C_…`、`DUT1_50C_…`）、一份報告（標題「Test ID 10 · 0 °C」）。全部跑完（或停止、2 小時等不到溫）溫箱轉待機（不關冷凍機）。
- 沒勾或溫箱沒連 → 照舊只在目前溫度跑一輪。「■ 停止」在等到溫時也能停。
- 測試：`tests/gui_tid10_chamber.py`（兩列真的有顯示、模擬溫箱 0／25／50 °C 各跑一輪、報告標題帶溫度、跑完轉待機）。

## 0.054 Voltage margin case 間縮短：M.2 主機關著上電，每個 case 只開機一次（2026-12-07 使用者：「Voltage margin case-case 間太久了」「每個 case 是 power supply enable → Scope trigger stop → NVMe 認碟 → 結果」，選「主機關著上電」）

- 以前每個 case 約 4 分鐘：ARB＋存檔 20 s → **主機開著 rescan 4 次約 55 s（M.2 槽不支援熱插拔，一定認不到）** → PS_ON 重開認碟約 85 s → **case 間再重開主機約 57 s**。
- 現在 M.2（ARB VIN 標稱 < 6 V），或已經有 case 是重開主機才認到，每個 case：
  1. PS_ON 放開（主機關著，PERST# 等訊號的反灌也沒了）→ DUT 放電到 0 V
  2. **power supply enable**：ARB 在這個 case 的 VIN 上電 → **示波器觸發、停止**、存檔（主機關著）
  3. PS_ON 拉低開機（DUT 停在這個 case 的 VIN）→ **NVMe 認碟** → **結果**（PASS 備註「主機關著時 DUT 在這個 case 的 VIN 上電 → 開主機後認到」）
  - 開機後還認不到 → 照舊再重開一次確認、記 FAIL；主機沒回來 → N/A。case 間不再另外重開。
  - 每個 case 少一次重開＋少 55 s rescan，預計約 4 分鐘 → 約 2 分鐘（主機開機時間不變）。
- 注意：主機關著時如果 RSTn 不會拉高（跟著主機 PERST#），主觸發會等不到 → 重試後強制擷取，log 看得出來，請實機確認。
- 測試：`test_host_reboot.GateRebootTest`（主機關著 → ARB → 開主機 → 認碟的順序、case 間不重開、主機沒回來 N/A）。

## 0.053 Test ID 10 每個 case 都抓到上電波形、表格數值修正、報告標題（2026-12-07 使用者：「每次開機波形也都不一樣」「pass 也要有波形」「每個 case 都要抓一張上電時波形」「這個表格也很怪」）

實機 DUT1_20261207_103817_連續 七個 case 查到三個問題：
- **只有 case 4 真的觸發**，其他 6 個都是「ARB 跑完沒觸發 → 強制擷取」，抓到的是上電後的平線。
  → 修正：ARB 跑完主沒觸發，不直接強制擷取：DUT 放電到 0 V、停住，兩台重新 arm，觸發準位拉到觸發通道標稱的 75 %（RSTn 1.8 V → 1.35 V；主機開著時 PERST# 等訊號經 DUT pull-up 反灌約 0.9–1 V，可能比 50 % 的 0.89 V 還高、等不到上升沿），ARB 再跑。最多重試 2 次，還是沒觸發才強制擷取（summary 仍標「未觸發 → 強制擷取」）。
- **表格 CORE 23.06 V、465 V、DDRIO 110 V**：8208HD 有時回整段 0x7FFF（飽和，不是真的電壓；示波器畫面自己量的 CORE 是 0.13 V），而且後面多黏一個只有 WAVEDESC 的區塊。
  → 修正：只用第一個區塊；整段飽和 → 等示波器閒下來重讀一次，還是飽和就不算平均。Test Result 表各訊號電壓改用**示波器 P Mean**（穩態量測範圍，跟實圖上的 P 一致）；PC 從波形算的跟示波器差 > 20 % 且 > 0.1 V → 記 log、這個通道不做 Auto scale。
- **Auto scale 失控**（CORE 5 → 20 → 100 V/div、DDRIO 50 V/div）：被飽和讀值騙了，一直以為削頂。
  → 修正：整段飽和不動；放大有上限（預期電壓 × 2 要裝得進畫面，量到的穩定值比預期大就用量到的）；已經大到上限 10 倍以上（之前失控留下的）→ 拉回來。使用者手動設的 CORE 5 V/div 不動。
- 報告標題拿掉「雙示波器 ＋ N6705 波形擷取」，只留「Test ID 10」（下一行已有 Test ID · 名稱、型號、序號）。
- 測試：`tests/test_tid10_waveform_fix.py`（區塊／飽和、Auto scale 上限、表格用示波器 Mean、沒觸發重試成功／重試完才強制擷取）。

## 0.052 case 表「進度」欄修正：跑完的 case 不再卡「▶ 認碟中 0:00」（2026-12-07 使用者：「這要update」）

- 原因：每個 case 跑完、要重開主機（PS_ON，DUT VIN 0 V）時送出的進度沒帶 case，UI 就把**剛跑完那列**的 ✓ PASS／✗ 蓋成「▶ 認碟中」，而且計時已停 → 一直顯示 0:00；同一個 case 循環再跑也不會重新計時。
- 修正：
  - 重開主機的進度帶**下一個** case、狀態「重開主機」→ 標在下一列，每秒更新已花時間（例「▶ 重開主機 1:21」→「▶ arm」→「▶ 等觸發」…）。
  - 跑完的列保留最終結果（✓ PASS／✗ FAIL／✗ 未觸發 ＋ link ＋ 花費時間）；沒帶 case 的進度（開始前認碟）不動 case 表。
  - 同一個 case 再跑一輪（次數 > case 數）會重新計時。
- 測試：`test_tid10_report.CaseProgressAfterRebootTest`（含表格真的有顯示）、`test_nvme_gate.RebootEachCaseTest` 驗證重開主機進度帶的是接著跑的 case。

## 0.051 exe 版也會自動更新 Win11 的 w2agent（2026-12-07 使用者：「我現在用 scope_ps 這個 tool」）

- Autotest_tool §0.302 把 w2agent 升到 2.2（量測子行程 I/O 優先順序拉回 Normal，修 Win11 CDM Q32T16 ＝ Q1T1）。共用連線 `u2core.pclink` 連上 Win11 會比對 `<u2core 上一層>/w2agent` 的檔案、不同就自動推過去重啟。
- `run.bat` 版直接讀 `C:\SSD_Tool\Autotest_tool`，pull 後重開就會更新。exe 版之前沒打包 `w2agent/` → 不會自動更新。
- 修正：`ScopeWaveSaver.spec` 把 Autotest_tool 的 `w2agent/`（不含 tests、__pycache__）收進 exe 的 `w2agent/`，exe 版連上 Win11 一樣自動更新。重新 `build.bat` 前先 pull Autotest_tool。
- **未實機打包**（PyInstaller 只能在 Windows 跑）。

## 0.050 重開主機後認到碟 → 判 OK（2026-12-07 使用者：「這有問題測試結果」「不可能全都認不到碟」）

- 實機 `DUT1_20261207_093928_連續`（Test ID 10，M.2 PJ2-GW960GP，Linux 測試主機）：7 個 case 全部 FAIL「掉盤」。`nvme_check.log` 每個 case 都一樣：ARB 上電後主機開著 rescan 認不到 → **PS_ON 重開測試主機（主機斷電期間 DUT 也放電、再回到這個 case 的 VIN）後認到 Gen5 x4**（case 3–7），可是結果還是記 FAIL。case 1（2.97 V）、2（3.0525 V）重開後仍認不到。
- 原因：這台主機的 M.2 槽不支援熱插拔，DUT 在主機開著時上電，PCIe 不會重新訓練，rescan 永遠看不到——不是 DUT 在這個 VIN 不行。舊邏輯只看「重開前」的結果。
- 修正：認碟關卡（`_nvme_gate`）重開後在這個 case 的 VIN 認到 → **判 OK（PASS）**，TestID_結果 Notes 寫「PS_ON 重開測試主機、DUT 一起在這個 case 的 VIN 重新上電後認到（主機開著 rescan 認不到：M.2 槽不支援熱插拔）」；重開後仍認不到、或重開失敗 → 照舊 FAIL。
- 依這次記錄重判：case 1、2 FAIL（低 VIN 重開後仍認不到），case 3–7 PASS。
- 測試：`tests/test_host_reboot.py` 改成新行為（重開後認到 → PASS、不進 gate_fails；重開失敗仍 FAIL）。**未實機**。

## 0.049 CDM：讀取前先寫滿測試範圍（2026-12-07 使用者：「CDM 在 Linux／Win11 分數會一樣？」「發現 Win11 只有一半分數」）

- 實機（中控記錄 09:33–09:39，同一顆碟、1G、1 次 × 5 s）：

  | 測項 | Win11（DiskSpd） | Linux（fio） |
  |---|---|---|
  | SEQ1M Q8T1 讀／寫 | 3,932～6,120／2,731 MB/s | 14,920／2,741 MB/s |
  | SEQ1M Q1T1 讀／寫 | 5,913／2,725 | 5,861／2,739 |
  | RND4K Q32T16 讀／寫 | **79**／360 | 6,273／2,741 |
  | RND4K Q1T1 讀／寫 | 80／347 | 83／319 |

- 寫入兩邊一致，差在讀取：Linux SEQ1M Q8T1 讀 14.9 GB/s 已超過 Gen5 x4 實際上限 → 讀的是**沒寫過的 LBA**（控制器不讀 NAND、直接回 0），數字灌水，而且跟 OS／工具行為有關，兩邊沒得比。
- 修正：照 CrystalDiskMark「先建測試檔（寫入資料）再量讀取」——讀＋寫模式在量測前先把前「測試大小」循序寫滿一次（結果不記）：Linux 用 fio `--rw=write`（不 time_based，剛好寫一遍）；Win11 借 w2agent `@cdm --mode write --tests 0` 寫 SEQ1M Q8T1（秒數依大小估，1G = 4 s）。只讀模式不寫（碟上可能有資料）。
- ⚠ Win11 的 RND4K Q32T16 讀（79 MB/s）跟 Q1T1（80 MB/s）幾乎一樣、SEQ1M Q8T1 比 Q1T1 還低：像是佇列深度／執行緒沒有並行起來，不是「沒寫過」能解釋。w2agent 的 DiskSpd 參數本身有帶 `-o`／`-t`（All in Test 的 `w2agent/perftools.py`），要在 Win11 上直接開一次 CrystalDiskMark 同一顆碟比對，才能確定是 w2agent 還是 Win11 本身（省電模式、驅動）的問題。
- 測試：`tests/test_cdm.py` 加先寫滿（Linux／Win11 指令、只讀不寫、大小換算）。**未實機**。

## 0.048 Auto scale 不再打亂分層（label 疊在一起）（2026-12-07 使用者：「label 錯位了」）

- 實機（09:25 實圖）：主 8208HD 的 NFCORE／PHYIO、DDRVPP／GPIO、NFIO／DDRIO 波形與 label 疊在一起；輔 VBUS／BUSPG／IBUS 也疊。
- 原因：0.044 的自動 Auto scale 遇到「太小」會把波形**置中**（u2core best_vdiv，佔 6/8 格置中）→ 原本一條一條分層排的通道被移到同一個高度。
- 修正（`autorange.py`）：
  - 「太小」**不再自動縮**（分層排列本來就小）。
  - 只處理削頂／出畫面，而且**保留 0 V 在畫面上的位置**（Offset ÷ V/div 不變），只把 V/div 放大到裝得下（1-2-5，上下各留 0.4 格）；0 V 太靠邊、放大也裝不下才退回置中。
- ⚠ 之前已經被置中的通道不會自己回去：請在示波器上把各通道 Offset 調回原本的分層一次，按 ▶／⚡ 開始時會讀回記住，之後 Auto scale 不會再動到。
- 測試：`tests/test_autorange.py` 改成新行為（比較小不動、削頂放大且 0 V 位置不變、0 V 太靠邊退回置中、不來回跳、模擬擷取削頂 → 放大、Offset 不變）。**未實機**。

## 0.047 P 量測 Mean = 穩態值、M.2 報告目的不再寫 12 V（2026-12-07 使用者：「每個 case 抓的波形 P 都有問題，非 ARB 電壓」「Mean 是穩態後的值」「是 M.2 為何還有 12 V」）

- 實機（12-07 09:07，Test ID 10 case 1 VIN 90 % = 2.97 V）：P1 Mean(VIN) = 2.19 V、Mean(CORE) = 0.57 V——Mean 算的是**整個畫面**，觸發前還沒上電的 0 V 那段也平均進去。
- 修正：Mean 加 **Gate**（`app.Measure.Pn.GateStart／GateStop`，水平格 0–10），只算穩定段：
  - 上電（觸發 ↑）：觸發點後 0.3 格起取 **2 格**；下電（觸發 ↓）：觸發點前 0.3 格往前 2 格。只取 2 格是因為實機輔 6104B 觸發後約 +250 ms BUSPG／IBUS 又掉下來，取到右緣會被拉低。
  - 觸發點位置用這台示波器目前的 T/div、Delay 算（第 5 + Delay/T/div 格）；剩不到 1 格就用整個畫面。
  - PC 計算用同一段（相對觸發的秒數），示波器值和 PC 值照樣比對；Rise、Δt 仍用整個畫面。
  - 記錄列每台寫一行「P Mean 量測範圍：第 a–b 格（觸發後穩定段 +x～+y ms）」。
- 用這次實機存下的波形重算：VIN 2.19 → **2.940 V**（ARB 2.97 V，帶載壓降約 30 mV）、CORE 0.569 → **0.771 V**。
- 報告 case「目的」：All in Test 的 Test ID 目的（`u2core.vinsv.PURPOSE`）寫的是 U.2 12 V。這組 ARB 的 VIN 標稱 < 6 V（M.2）時改用 M.2 說明（Test ID 3／5／10／11／12，數值取這次 ARB 設定，例：「Voltage margin With VIN（M.2，VIN 標稱 3.3 V）。本次 ARB 準位 = 標稱 × 90／92.5／…／110 %…」）；U.2 照 All in Test 原文。
- 測試：`tests/test_pmeas_fixed.py` 加 Gate 格數（主 8208HD 實機時基、下電、太靠邊、夾到右緣）、指令、PC 計算（上電前 0 V、後面又掉下來都不拉低 Mean）、M.2 目的（不含 12 V；U.2／自訂 ARB 不改）。**未實機**：示波器上 Gate 範圍與數值要再看一次實圖。

## 0.046 認碟修正：Win11 認不到、rescan 疊一堆（2026-12-07 使用者：「認碟有 BUG？All in Test 可認到，這個 UI 不行」）

- 實機記錄（中控電腦 `scope_wave_saver.log`，Win11 測試主機）：一秒內疊了幾十個「測試主機 NVMe rescan」，w2agent 被 pnputil／PowerShell 塞爆 → 「無回應 (run, 40s)」、斷線重連，列舉結果 0 顆；疊的請求清完後（08:52）就認到 1 顆。
- **修 1：↻ 立刻 rescan 同一時間只跑一個**：跑的時候按鈕變灰、文字「認碟中…」，再按只提示「還在跑」，不再疊請求。
- **修 2：Win11 手動認碟跟 All in Test 一樣先直接列舉**（w2agent NVMe 清單，同 `@nvme_sys_list` 來源），有找到就不做 PCIe rescan；0 顆才 `@rescan`（pnputil /scan-devices）再列，還是 0 顆再等 3 s 列一次。記錄寫「找到 N 顆 NVMe（Win11 直接列舉，同 All in Test）」。
- ARB／上電後的自動認碟關卡（`nvmecheck`）不變：照舊先 rescan 再輪詢（電源循環後要 rescan 才會回來）。Linux 不變。
- 另外看到：主機是 Win11 時錯誤訊息仍寫「Linux 主機（u2agent）無回應」——那是 All in Test 共用連線（u2core.pclink）的固定字樣，不影響功能，這次沒改。
- 測試：新增 `tests/test_nvme_win_detect.py`（有碟不 rescan、0 顆才 rescan、rescan 後晚出現、Linux 不變、連按 20 次只跑 1 個且按鈕變灰／恢復）；`test_nvme_line.py` Win11 那項改成新行為。**未實機**。

## 0.045 示波器通道名稱（Alias）沒改 修正（2026-12-07 使用者：「示波器底下 ch name 沒改？」）

- 實機截圖（12-04 擷取）：主 8208HD 波形 Label 是對的（CORE、DDRVPP…），但 P 量測顯示 `max(VIN)`、`max(IVIN)` —— 主 C1／C2 的**通道名稱（Alias）還是 All in Test Test ID 1 留下的 VIN／IVIN**，連線背景設定卻一律顯示「bus name：OK」。
- 原因：判斷支不支援 Alias 時讀 `CMR?`，讀到前面步驟留下的舊錯誤碼 → 誤判「不支援」→ 只寫 Label、不寫 Alias。
- 修正（`busname.py`）：判斷前先讀一次 `CMR?` 清掉舊錯誤；連線時 Alias＋Label 兩個都寫（mode both）；**寫完讀回每個 CH 的 Alias**，對不上 → 背景設定那步顯示紅字（哪一 CH 讀回什麼），不再一律 OK；成功時顯示「C1=CORE、C2=DDRVPP…」。
- 改完後 P 量測來源也會顯示訊號名稱（例：`mean(CORE)`）。
- 測試：新增 `tests/test_busname_alias.py`（舊錯誤碼不再擋 Alias、讀回不符會回報）。**未實機**：重開程式連上後看示波器底下名稱與 ① 背景設定那行。

## 0.044 Auto scale 全自動（2026-12-07 使用者：「再確定 auto scale 波形要自動化」）

- **不用勾選**：② 的「沒觸發也存波形＋Auto scale」勾選框拿掉，改成一行「Auto scale：自動（每次擷取後）」。沒觸發一律強制擷取存波形。
- **每次擷取後都自動檢查兩台每個通道**（有觸發、強制擷取都算；輔沒觸發時輔不看），新模組 `autorange.py`：
  - 削頂／出畫面：最大值碰到上緣、或最小值碰到下緣（垂直 8 格、距邊 1 % 內）→ 放大（不低於預期電壓：標稱，VIN／VBUS = 這組 ARB 最高電壓）。
  - 太小：訊號高度 < 2.5 格 → 縮到波形佔 6/8 格置中（同 All in Test `u2core.scopescale.best_vdiv`）。
  - 這段時間沒上電（最大值 < 預期 10 %）的通道不判太小；畫面正常的通道**不動**（儀器上人工調好的不會被蓋掉）；調完再看一次不會再動（不會來回跳）。
- 調完寫入、讀回 → 記成最後的 H/V 設定（存檔），記錄列一行，例：「Auto scale（第 1 次後，自動）：8208HD C1 CORE 太小 5 V→200 mV/div（下一次擷取起生效）」。這一筆已存的波形不重跑。
- 只動垂直（V/div、Offset）；時基 T/div／Delay 照 ③ 設定。
- 測試：新增 `tests/test_autorange.py`（判定：正常不動、削頂、出畫面下緣、太小、沒上電不判、不來回跳、只列有問題通道；模擬擷取後自動縮、讀回、通知 GUI、其他通道不變）。**未實機**。

## 0.043 CDM 測試（Linux／Win11）＋碟機資訊（2026-12-06 使用者：「多一個 CDM 選單測試（Linux/Windows）」「效能表單要有碟機資訊」）

- ④ 測試主機 OS 列下面多一列「效能測試　**CDM 測試…**」，開 CrystalDiskMark 同條件的測試視窗：
  - 設定：測試碟（④ 認碟清單）、設定組 Default（SEQ1M Q8T1／SEQ1M Q1T1／RND4K Q32T16／RND4K Q1T1）或 NVMe SSD（SEQ128K Q32T1 取代 SEQ1M Q1T1）、讀＋寫／只讀／只寫、測試大小、次數（取最好一次）、每次秒數、間隔。
  - **Win11**：送 All in Test 同一個 w2agent `@cdm`（DiskSpd，CDM 本身也是 DiskSpd），逐項即時更新。
  - **UI 都叫 CDM，實際執行的工具依測試主機 OS 不同**（2026-12-06 使用者確認後要求說明補充）：視窗標題、上方說明列、底下備註、CSV「測試主機」欄都會寫出這次實際用的工具。
  - **Linux**：CrystalDiskMark 沒有 Linux 版，所以**不是跑 CDM 程式**，而是由 u2agent 直接呼叫 fio，一個測項的一次就是一條 `sudo -n fio … --output-format=json`（同 KDiskMark 做法）；fio 跑相同測項（O_DIRECT、libaio、限制在測試大小範圍、time_based、JSON 輸出），MB/s 以 10^6 計。寫入前 `lsblk` 檢查：有分割區或掛載點（系統碟）就不寫。
  - ▶ All 跑全部、左邊測項鈕只跑那一項；執行中 All 變「■ 停止」。結果格：大字 MB/s，下面 IOPS／平均延遲。
  - Linux 測試主機需要：裝 fio（`sudo apt install fio`／`dnf install fio`），u2agent 帳號 `sudo` 免密碼（`sudo -n`，要密碼會直接失敗並顯示在記錄框）。
  - Win11（DiskSpd）與 Linux（fio）數字可以比，但工具、驅動、OS 不同，差幾 % 屬正常。
- **碟機資訊**：視窗上方顯示測試碟的型號／序號／韌體／容量／Link（Gen）／PCIe BDF＋作業系統／主機名稱（④ 認碟結果）；沒認碟時提示先認碟，Win11 會用 `@CDM_RESULT` 的型號／序號／韌體補上。「存 CSV」（`CDM結果.csv`，存到擷取資料夾位置）與「複製文字」開頭都有碟機資訊與測試條件。
- 寫入測試會跳確認（裸碟資料會被蓋掉）；擷取中不能開 CDM，CDM 跑的時候不能開始擷取。
- 測試：新增 `tests/test_cdm.py`（10 項：參數檢查、fio／@cdm 指令、解析、系統碟保護、Linux／Win 流程、停止、CSV／文字）；`gui_smoke_simple.py` 新增 CDM 視窗（各控制項與碟機資訊有顯示、最下面一列不被記錄框蓋住、設定列沒被切、示範跑 All 填滿、CSV 有碟機資訊）。**未實機**。

## 0.042 實圖要開 P 一起抓（2026-12-05 使用者：「抓波形是以上 P 都要顯示一起抓」「我是說實圖波形要開 P 一起抓」）

- **一連上（含重連）就把固定 P 開在兩台**（連線後背景設定新增一步「P 量測（實圖一起顯示）」）：不用等按 ▶／⚡，📷 存上下實圖、實機畫面、擷取存的實圖，示波器畫面下面都有 P 量測列（含統計）。
- 每次 arm 前兩台補送 `app.Measure.ShowMeasure = True`（重連或有人按掉量測列也會補回來）。
- 觸發、等擷取完成後**先讀兩台 Pn 值、再截實圖**：示波器把這一筆的量測算完才截圖，`主／輔_實圖.png`、`畫面_上下.png` 上就有這次的 P1–P8（8208HD Mean CH1–CH8）與 P1–P6（6104B Mean CH9–CH11、Rise VIN／VBUS、Δt VIN→VBUS）。
- `波形.png`（每通道一列）在各通道右上標出這次的 P 值（示波器值優先、讀不到用 PC 計算），例：VIN「P1 Mean 12 V　P4 Rise 4.65 µs　P6 Δt→VBUS 7.57 µs」。CSV（`P量測.csv`／`P量測整理.csv`）照舊。HTML 報告版面不動。
- 測試：`tests/test_pmeas_fixed.py` 加檢查：ShowMeasure 在每次 TRIG_MODE SINGLE 之前、波形圖各通道的 P 標籤（VIN = Mean／Rise／Δt→VBUS、VBUS = Mean／Rise）。**未實機**（實圖上的量測列要上實機看）。

## 0.041 測試主機 Linux／Win11 切換＋Windows 更新（2026-12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「我說的是 Linux Windows 切換設定」「然後把 Windows 更新也加入」）

- ④ 卡改名「測試主機：Linux／Win11 切換＋自動認碟」，最上面加「測試主機 OS」一列（不管有沒有啟用自動認碟都顯示）：目前 OS（u2agent／w2agent 版本）、下次開機 Linux／Win11、設為預設 OS、**切換並重開**、重新讀取、Win11 狀態…。直接用 All in Test 的 `u2core.osswitch.row`（同一份元件、同一條 pclink；Token 依 OS 自動換）。
- 同一列加「**Windows 更新…**」：開 All in Test「Windows 效能工具 → Windows Update」同一個面板（`lrc_win/win_update_ui.WinUpdatePanel`，經 `win11host.WinLink` 接到同一條 pclink）：① 開始轉送（測試主機不能上網時經中控 PC 連 Microsoft）→ ② 檢查更新 → ③ 安裝勾選的 → 重新開機。只有連著 Win11（w2agent）時能按；關視窗／關程式會先停轉送（w2agent 還原 proxy）。
- 防呆：擷取中不能切 OS、不能開 Windows 更新；切 OS 重開中按 ▶／⚡ 會擋下（「測試主機正在切換 OS／重開」）。pclink 的自動重連不受影響（擷取中照樣重連）。
- 打包：`ScopeWaveSaver.spec` 加 `u2core.pilltoggle／boottime／wininspect`、`win11host`、`lrc_win` 的 `hostcmd／ssst_theme／win_update／win_update_ui`。
- 測試：`tests` 151 passed；`gui_smoke_simple.py` 9 passed（新增：OS 列各控制項 `winfo_ismapped` 且高度 > 4、示範模式切換鈕停用、沒連 Win11 時 Windows 更新擋下並說原因、假 Win11 連線時視窗打得開、面板按鈕與記錄框都有顯示、再按不開第二個）。**未實機（實際切換重開、Windows Update 轉送／安裝）。**
## 0.040 示波器 P 量測：CH1–CH11 Mean、CH9／CH10 Rise＋Δ Time（2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」）

- 12 CH 編號同 All in Test 通道表：主 8208HD C1–C8 = CH1–CH8（CORE…RSTn），輔 6104B C1–C4 = CH9–CH12（VIN、VBUS、BUSPG、IBUS）。
- 每次「▶／⚡ 開始」時寫到兩台（`pmeas.fixed_rows` → `pmeas.setup`，送完讀回比對，不一致寫記錄）：
  - **8208HD** P1–P8 = Mean C1–C8（CH1–CH8）；P9–P12 關閉。
  - **6104B** P1–P3 = Mean C1–C3（CH9 VIN、CH10 VBUS、CH11 BUSPG）；P4／P5 = Rise C1 VIN／C2 VBUS（10–90 %）；P6 = **Δ Time VIN → VBUS**（DeltaTimeAtLevel 90 %／90 %、斜率 Both，跟 Rail 時序整理表 Δt 同門檻）；P7–P8 關閉。CH12 IBUS 不量。
  - 兩台都開統計（`app.Measure.StatsOn`），畫面上每個 P 下面有 mean／min／max。
- 每次擷取讀回示波器 Pn 值，並用同一筆波形 PC 計算比對（容許 1 %）→ 各次資料夾 `####_P量測.csv`、整輪 `P量測整理.csv`、`info.json` 的 `pmeas`；記錄列一行「VIN Rise／VBUS Rise／VIN → VBUS Δt」。HTML 報告版面不動。
- 測試：新增 `tests/test_pmeas_fixed.py`（P 列配置、送出指令、模擬擷取存出 14 列：Mean CH1–CH11、Rise VIN／VBUS、Δt CH9→CH10）。**未實機**：`StatsOn`、6104B 的 Rise／DeltaTimeAtLevel 依手冊（8208HD 的 Mean／Rise 已在 All in Test 實機確認過）。

## 0.038 每個 case 完 PS_ON 重開主機再跑下一個 ARB（2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 vbus 存在 1v 問題」）

- 原因（使用者分析）：Host 開著時 PERST#（Host 推挽，主要來源）／CLKREQ#／PEWAKE# 經 DUT 端 10 kΩ pull-up 反灌到 P_SB＝VBUS，DUT VIN 關了 VBUS 還停在約 1 V，DUT 沒真的斷電 → 第二次熱上下電認不到碟。
- ④ 自動認碟加「每個 case 完 → PS_ON 重開主機再跑下一個 ARB」（預設勾）：每個 case 結束（最後一個除外）→ PS_ON 放開（主機整機斷電、反灌來源消失），斷電期間 DUT VIN 放電到 0 V 並停在 0 V → 主機開機、看到斷線再連回 → 下一個 ARB。重開失敗只記錄、照樣跑下一個。
- 檔案：`capture._reboot_between`、`gui.py`（選項、設定存檔）。
- 測試：`tests/test_nvme_gate.py::RebootEachCaseTest`（3 個 case 中間重開 2 次、DUT 放電到 0 V、沒勾不重開）；全部 151 passed、GUI 煙霧 OK、勾選框開啟自動認碟後有顯示。**未實機。**

## 0.037 最後的示波器 H/V 存檔給 All in Test tool 用（2026-12-04 使用者：「示波器 SCALE H/V 請吃 Scopewavesaver 最後設定」）

- 設定檔（`%APPDATA%\scope_wave_saver\settings.json`）多存：每次「讀回儀器設定」或強制擷取後 Auto scale 讀回的每通道 **V/div、Offset**（主 8208HD、輔 6104B，`scope_vdiv`）、通道名稱、存的時間。H（主／輔各自 T/div、Delay）原本就有存（`tdiv`、`delay`、`tdiv_s`、`delay_s`）。
- 這次開程式還沒讀回 → 保留上次存的，不會被蓋掉。
- All in Test tool 的 Abnormal VIN（Test ID 3／10／11／12）讀這份檔套用 H/V（見 All in Test README §0.291）。
- 測試：`tests/test_hv_save.py`。`gui_smoke_simple.py::test_rail_table_after_capture` main 上就失敗（跟這次無關）。

## 0.036 合併圖刻度固定、標籤錯開；讀回儀器設定；輔收滿觸發前才啟動 ARB（2026-12-04 使用者：「看 report 刻度一樣有錯位」「6104 都不一樣」「label 要調整好位置」「做一個讀回儀器設定，因為會人工設好」）

- 合併圖（`figs.combined_png`）：時間、電壓刻度整輪固定（時間 = 兩台示波器設定畫面的聯集；電壓 = 這輪 ARB 最高電壓 × 1.1、取 0.5 V 整數倍），每張圖位置一樣；每條線的名稱標在右邊、上下錯開＋引線；電流（IBUS）改放下面小圖。
- 頂列加「⇩ 讀回儀器設定」（③ 的按鈕也改這個名字）：主／輔 T/div、Delay，主觸發通道／準位／斜率，各通道 V/div／Offset 都讀回 UI；按 ▶ 開始時也先自動讀回一次，人工在示波器上調好的不會被 UI 舊值蓋掉。
- 15:47 那輪 7 次只有 3 次輔有觸發（1～4 沒有 6104 資料）：輔 50 ms/div、Delay 0.719 s，觸發前要收 0.969 s，但 arm 後只等 10 格（0.5 s）就啟動 ARB。`capture.pretrig_s` 改成照實際觸發前長度等（最多 30 s）。
- 測試：`ComboAxesTest`、`ReadBackTriggerTest`、`PretrigTest`；全部 148 passed、GUI 煙霧 OK、頂列按鈕有顯示。未實機。

## 0.035 進度計時器會走（2026-12-04 本機 Test ID 10）

- 0.034 實機：「已 m:ss／總計」停在收到上一個訊息的時間不動。原因是計時器在 `cap.start()` 之前啟動，那時 running 還是 False 就停了；改到 start 之後。開始前認碟（還沒有 case）也會更新總計。
- 進度列「等測試主機 rescan 認盤：等測試主機 rescan 認盤」重複的字拿掉。
- 檔案：`gui.py`；測試 `tests/test_tid10_report.py::ProgTickTest`。全部 144 passed、GUI 煙霧 OK。

## 0.034 每個 test case 的進度；link 降速不再一直 rescan／重開主機（2026-12-04 使用者：「每個在跑test case 沒有進度嗎?」）

- ① case 表多一欄「進度」：跑中顯示「▶ 認碟中／ARB 跑中／等觸發／存檔中 + 已花時間」（底色標出目前那列），跑完「✓ PASS Gen5 x4 1:23」或「✗ 降速／未觸發／中止」。
- 上方進度列：「n / N · 跑第 k / N 個（Case 3 95 %）已 m:ss · 目前步驟：說明 · 總計 m:ss」，每秒更新（等認碟、重開主機時也會動）。
- 實機 15:21 看到碟是 Gen4 x4、預期設 Gen5 x4 → 判「降速」，認碟關卡把它當「沒認到」一直 rescan、PS_ON 重開主機。改成：碟有認到（降速／降寬／SMART 警告）就不再 rescan、不重開，照樣判 FAIL、繼續下一個 case；只有真的沒認到（掉盤／連線失敗）才 rescan／重開。
- 檔案：`gui.py`（進度欄、`_prog_text`、`_prog_tick`、`_case_mark`）、`capture.py`（`_case_of`、`_nvme_gate` 的 `seen`）。
- 測試：`tests/test_tid10_report.py::CaseProgressTest`、`tests/test_nvme_gate.py::DowngradeNoLoopTest`；全部 143 passed、GUI 煙霧 OK、進度欄 1456×819 下寬 150 px 有顯示。未實機。

## 0.033 預期 link 預設 Gen5 x4（2026-12-04 使用者：「正常要gen5 4lane」）

- ④「預期 link」預設 Gen5 x4：認到但低於 Gen5 或少於 x4 → 判降速／降寬 FAIL（認碟關卡也會繼續 rescan、逾時照設定處理）；改空白才回到「以第一次 OK 為基準」。
- 報告 Test Result 表的「NVMe 認碟 #i」格子下面加上實際 link（例 Gen5 x4）。
- 檔案：`gui.py`、`report.py`；測試 `tests/test_tid10_report.py::ExpectGen5Test`。全部 141 passed。未實機。

## 0.032 輔 Delay 預設改 +30 ms（2026-12-04 使用者：「slave 要在 master 前」）

- LeCroy `TRIG_DELAY` 正值＝畫面中心在觸發前（實機讀回輔 0.0026 → 畫面中心 -2.6 ms），0.031 的預設 -30 ms 方向反了；改成 +0.03（輔 10 ms/div 看 -80～+20 ms）。
- 檔案：`scope_wave_saver/gui.py`。全部測試照過。

## 0.031 Test ID 報告照人工格式、VIN 預設 3.3、讀回儀器 H/V、主輔各自時基（2026-12-04 使用者：「這是人工整理report，讓你照這樣方式做」「master:2.0ms;slave:10ms」）

- Test ID 10 改成冷開機：每個 case 先 OFF 0.1 s 再上到 VIN×pct；預設 pct 90/92.5/95/100/105/107.5/110（`arbtpl.py`）。
- 波形主＋輔畫在同一張（`figs.combined_png` → `波形_合併.png`），每個訊號取末 25 % 平均（`figs.tail_means`）。
- 報告（Test ID 3/5/10/11/12 共用，`report._result_html`）：Test Result 表一欄一個 case，列出 VIN 設定、各訊號平均、NVMe 認碟 #i、PLP（BUSPG > 1 V）；下面波形 3 張一排。
- VIN 標稱預設 3.3 V；ARB 參數自動儲存，重開不會變回 12。
- 連線時改成「讀回 H/V → UI」，不再 Auto scale；強制擷取後還原成讀回的 V/div（`capture._autoscale` 看 `vhold`）。③ 多「⇩ 讀回兩台」。
- 主、輔各自的 T/div／Delay（主 2 ms、輔 10 ms；輔 Delay 預設 -30 ms（方向錯，0.032 改 +30 ms），觸發點靠右，輔的視窗多看觸發前，VIN 上升在主的電源前面）；讀回、套用、畫面圖說都分開。
- 測試：`tests/test_tid10_report.py`（冷開機 case、預設與儲存、還原 V/div、主輔時基讀回／套用與畫面顯示）、`test_report_power_seq.py`、`test_testid_arb.py`；全部 139 passed、GUI 煙霧 8 OK。**未實機。**

## 0.030 認碟救回：主機斷電期間 DUT VIN 也上下電（2026-12-04 本機 Test ID 10）

- 實機 Test ID 10（VIN 3.3 V，80～120 %）：80 %（2.64 V）就掉碟；之後 85 %、90 %、95 % 即使 PS_ON 重開測試主機也都認不到。原因：VIN 一直沒回到 0 V，SSD 沒有 POR（主機重開不會重開 SSD）。
- `hostpower.cycle(during_off=…)`：PS_ON 放開後、拉低開機前先做 `during_off()`。
- `capture._dut_cycle_fn`：ARB 測試認碟救回時，主機斷電期間 N6705 把 DUT VIN 放電到 0 V、停 1 s，再回到這個 case 結束時的電壓（例 margin 的 2.97 V），SSD 跟主機一起重新開機，下一個 case 從乾淨狀態開始。
- 測試：`tests/test_host_reboot.py` 加 2 項（順序：放開之後、拉低之前；log 有「回到 3.3 V」）；134 passed。

## 0.029 每個 Test ID 報告都加 Power Sequence 總表（2026-12-04 使用者貼人工報告：「改為上下圖合在一起」「這個 UI 內 Test ID report 都改這樣子，因為訊號都量一樣，但 test case 要變動」）

- HTML 報告新增「Power Sequence · Test ID…（VIN x V）」段落，照人工報告的排法：
  - Test ID 3（Voltage ramp）：
  - 通道對照：一台示波器一列（輔 6104B C1–C4、主 8208HD C1–C8），rail 名用工具現在的名稱。
  - 每個 t1 一列：Power On（Ramp up）／Power Off（Ramp down）各放那一次的兩台實圖（輔上／主下合成一張 `畫面_上下.png`）＋觸發方式；最後一欄是 Ramp up 後的認碟結果。
  - 其他 Test ID（5／10／11／12／自訂 ARB）：一樣的通道對照，下面每個 test case 一列（Case 名稱照該 Test ID 的定義），一欄實圖＋認碟；同一個 case 跑好幾次就疊在同一格。
- 用 `u2core.htmlreport.write_summary` 既有的 `extra_html`，只用既有的 table／`figure.tblimg` class，共用 CSS 沒動。
- 測試：新增 `tests/test_report_power_seq.py`；用實機截圖確認圖片在表格裡正常顯示（每格 42 % 寬）。

## 0.028 接線改回主 C8 RSTn／輔 C1 VIN；PS_ON 放開 5 秒就開機（2026-12-04 使用者：「主 CH8 改回 RSTN；Slave ch1 改回 VIN」「USB relay … 改為 5 秒開機」）

- `rails.NAMES`：主 8208HD C8 = **RSTn**（主觸發，預設準位 0.9 V）、輔 6104B C1 = **VIN**；`rails.TRIG_NAME = "RSTn"`。上午存的「C8  VIN 1.65 V」設定讀回自動變「C8  RSTn 0.9 V」（通道換了訊號 → 準位改新訊號標稱的 50 %）。觸發改到 VIN／VBUS 時準位跟 ARB 電壓走的功能保留。
- `hostpower`：PS_ON# 放開 5 s 就拉低開機（不再等 pclink 偵測斷線）；開機後照樣要看到「斷線 → 連上」才算完成。
- 模擬：DUT UVLO 照 ARB 最高電壓等比例（3.3 V 的 M.2 也模擬得起來）。
- 測試：`test_trig_vin.py` 改成新接線（含舊設定轉換）；130 passed、gui_smoke_simple OK。

## 0.027 PS_ON 重開：要先看到斷線再連上才算開機完成（2026-12-04 本機）

- 實機兩次 PS_ON 重開：繼電器（USBRelay1 序號 959BI，CH1、NC）放開 40 s 內 pclink 一直顯示已連線（斷線偵測要 1 分多鐘），拉低後 35 s 才看到斷線，緊接著又短暫顯示已連線 → 被當成「開機完成」，馬上 rescan 失敗（主機其實 12:16:55 之後才連回）。
- `hostpower.cycle`：開機後一定要先看到「斷線」、再看到「連上」才算完成；一直沒斷 → 回報「繼電器可能沒接到 PS_ON#，或接法（NC／NO）設反」。
- 測試：`tests/test_host_reboot.py` 加「斷線偵測很慢」、「一直沒斷」兩項。

## 0.026 認不到 NVMe → PS_ON 繼電器重開測試主機（2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」）

- 實機發現：測試主機重開後第一次斷電再上電（1.65／2.2／5 ms）認得回來，第二次（3.3／3.3／6 ms）rescan 就救不回來，跟 ramp 時間無關，要重開主機。
- 新增 `scope_wave_saver/hostpower.py`：用 All in Test 共用的 USB 繼電器設定（`usbrelay.backend／serial`、`spor.relay_ch／relay_wiring`，預設 CH1、NC）把 PS_ON# 放開 → 等主機連線斷掉（至少 10 s）→ 拉低開機 → 等 w2agent／u2agent 連回（最多 240 s）。DUT VIN 不動；任何情況結束前都把 PS_ON# 拉回開機。
- ④ 新增「⏻ 重開主機…」按鈕（確認後重開，回來自動 rescan）、「認不到 → PS_ON 繼電器重開測試主機再認」勾選（預設開）：
  - 開始前 rescan 認不到 → 重開主機再認，認到才開始。
  - case 後超過「最多等」還認不到（選「記 FAIL、繼續下一個」時）→ 這個 case 記 FAIL（說明加「PS_ON 重開測試主機後認到 OK／仍認不到」），重開後下一個 case 從乾淨狀態開始。
- 測試：新增 `tests/test_host_reboot.py`（繼電器順序、主機沒回來、例外時一定拉回開機；開始前／case 後重開流程）。

## 0.025 下電移到 arm 示波器之前；主觸發 Either 讀回不對改送 VBS（2026-12-04 本機 Test ID 3）

- 實機（0.024 之後）：case 1 先下電到 0.030 V、停 1 s，再 ramp up 到 3.3 V，DUT 真的斷電再上電，NVMe 認回 Gen5 x4 OK；但主還是沒觸發（強制擷取）。原因：下電是在 arm 兩台示波器**之後**才做，示波器先看到放電的下降沿。改成 arm 之前先下電（`capture._arb_prepare`），示波器抓的是 ARB 的 ramp。
- `_apply_trig`：斜率 Either 送 `TRIG_SLOPE WINDOW` 後讀回不是 Either → 改送 `VBS ... Slope = "Either"`（跟 `settings.write_trigger` 一樣）；還是不對就記一次警告。
- 測試：`tests/test_ramp_discharge.py` 加「下電在 arm 之前、ramp 有觸發（不是強制擷取）」，舊程式會失敗。

## 0.024 rail 平均算太久、Ramp up 前沒真的下電（2026-12-04 本機 Test ID 3 case 1）

- 實機跑 Test ID 3 case 1：波形 10:52 存完，之後 5 分鐘以上沒動（沒寫 summary、沒進認碟）。原因：`sequencing.steady_mean` 用「1 % 長度」的移動平均（1–2 M 點 → 1–2 萬點視窗），`np.convolve` 是 O(N×n)，12 個通道要算好幾分鐘。
- 改成累加和 O(N)（`sequencing.movavg_valid`，結果跟 convolve 一樣）；`waveview._movavg` 一起改。1 M／2 M 點 × 12 通道：約 40 s → 0.5 s（雲端機）。
- 強制擷取後 Auto scale：VIN／VBUS 範圍改成這組 ARB 的最高電壓（原本取 max(ARB, 12 V)，3.3 V 的 VIN 被設成 5 V/div）。
- **Ramp up 前先下電**：實機 case 1（Ramp up 1.65 ms）輸出原本開在 3.3 V，ARB 前只有 2 ms 0 V，DUT 電容放不掉：C8 VIN 只掉到 2.4 V、CORE 一直 0.745 V（DUT 沒斷電），主觸發 1.65 V 也沒過 → 強制擷取。現在 ARB 從 0 V 開始、而輸出可能還在高電壓時（第一個 case、上一個 case 停在 VIN），先設 0 V（輸出保持 ON 讓 N6705 主動放電）、讀回 ≤ 10 % 後再停 1 s（`n6705.discharge`），才跑 ARB。
- **Ramp down 之後不認碟**：ARB 停在 0 V 的 case（DUT 沒電）不做 NVMe rescan，不會被認碟關卡卡住。
- 測試：新增 `tests/test_movavg_speed.py`（結果跟 convolve 一致、全尺寸 analyze < 8 s）、`tests/test_ramp_discharge.py`（下電順序、Ramp down 不認碟）。

## 0.023 主 C8 改 VIN 當觸發、輔 C1 改 RSTn；認不到 NVMe 可記 FAIL 繼續（2026-12-04 使用者：「主 ch8 改 VIN 當 trigger，slave ch1 改為 rstn」「會看到 ramp 超出一定值就會認不到 nvme」）

- 接線（`rails.NAMES`）：主 8208HD C8 = **VIN**（主觸發）、輔 6104B C1 = **RSTn**；bus name、圖例、時序表、CSV、報告都照新接線。新增 `rails.TRIG_NAME`、`rails.find(name)`。
- 觸發準位：觸發在 VIN／VBUS 時跟 ARB 最高電壓走（PJ2 M.2 3.3 V → 1.65 V、12 V → 6 V）。開始擷取、開程式讀設定時檢查：準位不在 ARB 範圍 5–95 % 內就改成 50 %（例：舊設定 C8 RSTn 0.9 V、VIN 12 → 3.3 V 後的 6 V）。舊設定「C8  RSTn」自動換成「C8  VIN」。
- ④ 認碟關卡多一個選項「認不到 →」：**記 FAIL、繼續下一個**（預設）／停止（留現場）。ramp 太慢 DUT 認不到 NVMe 時可以一次跑完 26 個 case，找出界線；開始前沒認到一樣不開始。
- 模擬示波器（`lecroy.sim_*`）改成依訊號名產生波形再照接線放到通道。
- 測試：新增 `tests/test_trig_vin.py`；`test_nvme_gate.py` 加「記 FAIL、繼續」2 項；`test_slave_first.py` 改照 `rails.find` 放通道。
- 實機：未驗證（改完要重開程式，bus name 會重寫到兩台示波器）。

## 0.022 ARB 下載後切 VOLT:MODE ARB（2026-12-04 本機：+309 Cannot initiate … FIXed mode，26 個 case 一個都沒跑）

- 現象：Test ID 3（VIN 3.3 V）開始前認碟 OK，第一個 case 就停：`+309,"Cannot initiate, voltage and current in FIXed mode; No transient has been configured for group 3."`，N6705 安全中止、0／26。
- 原因：`u2core.arbmodule.download` 只下 ARB 參數（ARB:FUNC:TYPE／SHAP、形狀、ARB:COUN…），沒下 `[SOUR:]VOLT:MODE ARB`；通道還在 FIXed（電源手動 `set_dc` 會設 `VOLT:MODE FIX`、或前面板 DC）時 `INIT:TRAN` 就失敗。
- 修正（`n6705.download`）：下載完補 `VOLT:MODE ARB,(@ch)`（電流 ARB → `CURR:MODE ARB`），再讀 `SYST:ERR?`；模擬 N6705 也照實機：沒切 ARB 就 INIT → 回 +309。
- 測試：`test_real_default.ArbModeTest`（電源手動設過 FIX → 下載 → 啟動不再 +309；舊流程重現 +309）；`tests` 109 passed、`gui_smoke_simple` 8 passed。**實機未驗證。**
- All in Test（`u2core.arbmodule`）也沒下 `VOLT:MODE ARB`，那邊的 ARB 頁若通道在 FIXed 會一樣失敗，另外處理。

## 0.021 N6705 每 11 秒斷線一次：改成逐一偵測有模組的通道（2026-12-04 本機）

- 現象：N6705 連上約 11 秒就 `VI_ERROR_TMO` → 斷線 → 重連 → 再 11 秒斷線，一直循環，ARB 跑不了。紀錄每次都寫「模組通道：CH1、CH2、CH3、CH4」、模組型號是空的。
- 原因：12-02 用 `SYST:CHAN:LIST?` 找有模組的通道，實機讀不到 → 當成 4 個通道都有；燈條每 0.5 s 問 `OUTP? (@2)`／`(@4)`（沒插模組）不回應 → 10 s 逾時 → 斷線。
- 修正（`n6705.probe_channels`）：連上時逐一問 CH1–CH4 的 `SYST:CHAN:MOD? (@n)`（手冊 SYSTem:CHANnel:MODel?），讀不到再問 `OUTP? (@n)`；每個都用 1.5 s 短逾時，沒回應 = 沒插模組，逾時後 viClear＋`*CLS` 清掉卡住的讀取。之後燈條只問有模組的通道；模組型號也一起讀到（CH 按鈕顯示）。都沒回應才退回 4 個通道。
- 測試：`test_real_default.py` 改成實機情境（CH1、CH3 有模組，CH2／CH4 逾時）＋ `SYST:CHAN:MOD?` 不支援時改用 `OUTP?`；`tests` 107 passed、`gui_smoke_simple` 8 passed。**實機未驗證。**

## 0.020 關程式不卡死（2026-12-04 本機：6104B 重連卡在 VISA，按 ✕ 整個畫面卡住）

- 現象：N6705／6104B USB 反覆斷線（同時開著 Keysight Connection Expert 掃描），6104B 背景重連卡在 VISA；按 ✕ 關程式，主執行緒在 `close()` 等那條卡住的連線 → 畫面不動，只能工作管理員結束。
- 修正：關程式時關儀器、放開測試主機改在背景做，最多等 4 秒（`QUIT_WAIT_S`）；卡住也照樣關視窗，`mainloop` 結束後直接結束行程，紀錄檔寫一行原因。
- 測試：新增 `tests/test_quit_hang.py`（儀器 close 卡住 30 s，關程式 3 秒內回來）；`tests` 106 passed。**實機未驗證。**

## 0.019 PJ2 設計對照圖：各 rail 電壓、rail→rail 時序、SS time（2026-12-03 使用者：「把PJ2 each Vol mean/rail-rail時序/SS time 帶入ＵＩ說明（用圖片表示方便與實際對照)」）

- 右欄最上面多一個「**📐 PJ2 設計對照**」（跟〰 波形、📷 實機畫面切換）：一張圖，左邊是上電時序圖（時間以 CORE 開始為 0；實線 = 設計斜坡、虛線 = 實測波形，正規化後對齊實測 CORE 開始），右邊是對照表（設計 V typ／min–max vs **實測穩定平均 V**，在範圍內綠、超出紅；**開始時間** 設計｜實測；**SS（0–100 %）** 設計｜實測；電源來源）。
- 設計值一律從 Autotest_tool 讀（單一來源）：電壓 = `dut_power/M2_3V3_PowerIC_DesignSpec.json`（PJ2-GW3T84P 4AX schematic＋RT5147WSC-01 POR）；時間槽／soft-start／nRESET = `u2core.designspec` 的 `M2_START_MS`、`M2_SOFTSTART_RANGE_MS`、`M2_RSTN_DELAY_MS`。換算：CORE／PHYIO 0、DDRVPP +1.25、DDRIO +2.25、NFCORE +2.50、NFIO +3.00（NFCORE PG 後＋TPS62826 延遲）、RSTn +8.25 ms（CORE POK＋8 ms）；GPIO EN = P_SB，不在 RT5147 POR，看實測。讀不到 Autotest_tool 時用內建備用值並在圖上註明。
- 每次擷取存 `<序號>_PJ2設計對照.png`（在該次資料夾）；還沒擷取時只畫設計值。設計值非正式規格，只記錄對照、不判 PASS／FAIL。
- 新模組 `designref.py`（`load`、`measured`、`compare_rows`、`png`）。
- 測試：新增 `test_designref.py`（設計值讀自 Autotest_tool、時間換算、對照表在／超出範圍、開始時間與 SS 換算、出圖 1600×900）；`gui_smoke_simple.py`：擷取後對照圖是這次的、切到「📐 PJ2 設計對照」真的顯示；`gui_audit_text_clip.py` 1920×1080 → 0 處。`tests` 105 passed、GUI 8 passed。**示範模式的波形是 EQ1 12 V 模擬，實測欄會跟 PJ2 設計對不上（圖上標 DEMO）；實機未驗證。**

## 0.018 全面檢查：文字顯示不完整、流程問題（2026-12-02 使用者：「全面檢查是否有流程問題？文字顯示不完整」）

- **新增 `tests/gui_audit_text_clip.py`**（做法同 All in Test 的同名檢查）：走過開程式、每個 Test ID／自訂 ARB、CH2／CH4 展開、④ 認碟、擷取中、擷取完成、疊圖、實機畫面、case ARB 編輯對話框，找 Label／按鈕／勾選字被切掉、被外框切掉、表格表頭與內容放不下、唯讀欄位值放不下。修完 **1920×1080、1600×900 都 0 處**（1366×768 右欄太窄仍有幾處，主要解析度是 1920×1080）。
- 文字修正：
  - ② 自訂 ARB 面板改「預覽放下面、整寬」（ArbPanel `layout="narrow"`）：原本右邊預覽太窄，資訊列「峰值 0 V · 最低 0 V」「Last Arb Value」「Total Duration」等被切、「⤢ 放大」按鈕被外框切掉。
  - case ARB 編輯對話框：開成 1400×960（不超過螢幕）、同樣預覽放下面；點表「備註」欄加寬（「ON t · Immediate after ON (1)」放得下）。
  - 波形檢視資訊列縮短（操作說明移到滑鼠提示），窄時自動換行；NVMe 認碟一行、Rail 表說明窄時換行；「即時更新（擷取中自動暫停）」→「即時更新」＋提示。
- 流程修正：
  - ④ 只勾「開始前、每個 case 後都要認到 NVMe 才跑」、沒勾「ARB／上電擷取後自動 rescan 判定」→ 以前**認碟關卡整個被跳過**（開始前、每個 case 後都沒 rescan）；現在勾「認到才跑」就一定 rescan。
  - HTML 報告「測試主機」段以前只有 SSH 時代的主機名稱（w2agent 後常是空的 → N/A），現在加**作業系統、版本／核心、主機名稱、CPU、主機板**（w2agent `@sysinfo`／u2agent）。
  - 紀錄、進度、報告說明裡的「Linux 自動 rescan／Linux 認盤」改成「測試主機／自動 rescan」（Windows w2agent 也適用）。
- 測試：`tests` 102 passed；`gui_smoke_simple.py` 8 passed（新增：只勾認到才跑也會 rescan、每個 case 認碟 PASS、有 `nvme_開始前.json`、報告有測試主機作業系統）；`gui_audit_text_clip.py` 1920×1080、1600×900 → 0 處。**實機未驗證**（Windows 字型寬度跟 Linux 測試環境略有差異，實機請再看一次）。

## 0.017 波形檢視：整頁、自動縮放到觀察區（2026-12-02 使用者：「這個UI 要把整個waveform 放至整個頁面，正確觀察區域（auto scale)」「Wr8208 那支GitHub 程式有這個波形呈現功能」）

- 右欄最上面的卡改成「**〰 波形**／📷 實機畫面」切換，預設看波形：每次擷取後用 raw data 在 PC 畫（參考 WR8208_remote 的波形檢視 Viewer：示波器深色螢幕、全部通道、Fit、滾輪縮放、拖曳平移、概覽條），波形填滿整塊區域。
- **分軌**（預設，每個通道一條軌、各自自動縮放，左邊標名稱與範圍）／**疊圖**（真實電壓同一軸）。
- **⌖ 觀察區**（每次擷取自動套用）：找所有通道開始變化 → 最後變化的區間，前後留 25 %；**全部** = 整段。滾輪縮放、拖曳平移、雙擊 = 觀察區、點概覽條跳過去。
- 新模組 `waveview.py`（`WaveView`、`observe_window`、`change_span`、min/max 抽點保留突波）。實機畫面（SCREEN_DUMP）功能不變。
- 測試：新增 `test_waveview.py`（觀察區找得到 -2 ms 上電到 2 ms ramp 結束、沒變化 → 整段、抽點保留突波）；`gui_smoke_simple.py`：預設顯示波形、切實機畫面、擷取後 12 條軌、觀察區比整段窄、畫布真的填滿。`tests` 102 passed、GUI 8 passed。**實機未驗證。**

## 0.016 Rail 表加每個 rail 的電壓平均（只抓穩定值）（2026-12-02 使用者：「結果有每個rail voltage mean 值嗎」「要穩定值才抓」）

- 以前 Rail 時序整理只有 Rise／Fall time、Δt，沒有電壓。現在每次擷取多算各 rail **電壓**：**只抓穩定值**（使用者：「要穩定值才抓」）——ON 那一端（上電 = 波形後段、下電 = 前段）位準在 ±3 % 內、至少佔整段 5 %、頭尾差 ≤ 1 % 的穩定段才取平均；還在爬升／振盪／沒上電到位 → 空白、不算進平均（IBUS 是電流 A）。`sequencing.steady_mean`、`analyze` 的 `v_on`／`v_note`。
- 右欄 Rail 表多兩欄「V」（本次）、「平均 V」（這次連續擷取所有次數平均）；`rail_時序整理.csv` 多「電壓 平均／最小／最大 V、次數」；HTML 報告 Rail 表多「電壓 V」欄（平均（最小～最大））。
- 測試：`test_railstat.py` 新增電壓平均（VIN ≈ 12 V、跨次數平均＝各次平均、CORE 在標稱附近）＋只抓穩定值（一路爬升、慢慢爬、振盪、沒到門檻 → 不抓；穩定 → 抓 12.00 V）；`gui_smoke_simple.py` 擷取後 Rail 表 VIN 平均 V、報告有「電壓 V」。`tests` 100 passed、GUI 8 passed。**實機未驗證。**

## 0.015 開始前先認碟（2026-12-02 使用者：「每個test case跑前後都會認碟pass，再跑下個test case?」「開始前先認碟」）

- ④「認到 NVMe 才跑下一個 case」改成「**開始前、每個 case 後都要認到 NVMe 才跑**」：按 ⚡ ARB＋擷取 後先 rescan，認到（OK）才跑第一個 case；沒認到照同樣規則一直 rescan，超過「最多等」→ **不開始**（N6705 不下載 ARB、輸出不動），狀態列顯示「開始前認不到 NVMe → 沒有開始」。開始前的結果存 `nvme_開始前.json`，也當 link 基準。之後每個 case 跑完照舊認到才跑下一個。
- 程式：`capture._nvme_precheck`（cfg `nvme.pre`，GUI 跟著「認到才跑」勾選）、`_nvme_gate(pre=True)`。
- 測試：`test_nvme_gate.py` 新增 2 項（開始前第一次掉盤 → 再 rescan 認到才跑 case 1、2；開始前一直認不到 → 一個 case 都沒跑、N6705 沒下載）。`tests` 98 passed、`gui_smoke_simple.py` 8 passed。**實機未驗證。**

## 0.014 每個 case 的 ARB 匯出／編輯／匯入；④ 碟機資訊＋作業系統；CH 按鈕帶模組型號；拿掉擷取結果卡（2026-12-02 使用者：「每個test case arb 可匯出編輯跟匯入」「認碟後，碟機資訊show 在空白地方」「這個可以刪了」「不用在ui show」「CH1/Ch2/CH3/Ch4 那個輸出，模組名也要有」「作業系統資訊也要show」）

- **② case 表 ARB 匯出／編輯／匯入**：新按鈕「⇩ 匯出 CSV…」（每個 case 一個 N6705 CSV：`TestID11_Case01.csv`…）、「⇧ 匯入 CSV…」（可多選，用檔名的 Case 編號對回去；沒有編號 → 套到點選的那列）、「還原全部」；**雙擊一列**開對話框（u2core `ArbPanel`）直接編輯那個 case。表格多一欄「ARB」（Test ID 定義／✎ 已編輯，黃底）。匯入與編輯都過 `arbmodule.validate`。編輯內容存在 settings.json（`case_ovr`），跑 ARB 時 `arbtpl.build` 套用覆寫，`info.json` 註明 `edited`。新函式 `arbtpl.case_override`、`case_csv_name`、`case_no_from_name`；`case_rows` 多回傳「已編輯」。
- **④ 碟機資訊**：設定列右邊空白處放「碟機資訊」框：測試主機作業系統（OS、版本／核心、主機名稱、CPU、主機板；Windows `@sysinfo`、Linux os-release／uname／cpuinfo／DMI，連上就讀一次）＋每顆碟的型號、序號、韌體、容量、Link（Gen 寫法）、PCIe BDF、裝置，自動 rescan 時多「判定」。新函式 `nvmehost.host_os`、`os_rows`、`info_rows`。
- **② 輸出通道按鈕帶模組型號**：N6705 連上後讀 `SYST:CHAN:MOD?`（只問有模組的通道）→ 按鈕「CH3／N6762A」，沒插模組顯示「無模組」；「N6705 輸出」燈條也帶型號。新函式 `n6705.module_models`。
- **拿掉右欄「擷取結果」卡**：畫面不再顯示，存檔、summary、報告不變。
- 測試：`tests` 96 passed（新增 `test_case_arb_io.py`：檔名對應、覆寫只影響該 case、describe 標 edited、碟機資訊列、Windows／Linux 作業系統解析、模組型號）＋ `gui_smoke_simple.py` 8 項（新增：匯出 6 個 CSV → 改 Case 2 匯入 → 表格「✎ 已編輯」、雙擊對話框有顯示、autosave 存 case_ovr；碟機資訊與作業系統真的顯示在 ④ 右邊；CH 按鈕「CH3／N6762A」、沒插模組「無模組」；擷取結果卡不在畫面）。**實機（N6705 SYST:CHAN:MOD?、w2agent @sysinfo、匯入的 CSV 下載到 N6705）未驗證。**

## 0.013 認到 NVMe 才跑下一個 case（2026-12-02 使用者：「每個test case loop 認到nvme 後再跑下個test case loop 一直重復，並紀錄波形和report 可行嗎?」）

- ④ 新增「**認到 NVMe 才跑下一個 case**」（預設勾）＋「最多等 120 s」：每個 case 跑完照舊擷取、存波形，接著自動 rescan；判定不是 OK（掉盤／降速…）就一直再 rescan，**認到才跑下一個 case**，循環一直重複。超過最多等的秒數還認不到 → 停止擷取（波形與檔案保留、N6705 輸出不關，留現場），一樣產生 報告.html。
- 等待過程記錄：`summary.csv`／`報告.html` 的 NVMe 說明寫「第一次 掉盤，再 rescan k 次、等 x s 才認到」；`info.json` 的 `nvme.gate`（第一次結果、rescan 次數、等待秒數、是否逾時）。
- 測試：新增 `test_nvme_gate.py` 2 項（模擬：第一次掉盤 → 再 rescan 2 次認到 → 跑下一個 case；一直認不到 → 2 s 後停止、case 2 沒跑、報告照產生）。

## 0.012 Test ID case 表（勾選要跑的 case）；cmd 不再跳 findfont 警告（2026-12-02 使用者：「這個不是很多個test case」「不該跳出這個」）

- **② case 表**：選 Test ID 後下面列出每一個 case（跑｜Case｜條件｜Point｜ARB 長度 ms）。點「跑」欄 ☑／☐ 切換、「全選／全不選」；點一列 → 預覽只畫那個 case（再點一次回到全部）。⚡ ARB＋擷取只跑勾選的 case（循環 N 次 × 勾選數），TestID_結果.csv 的 Case 編號照原本；全部不勾會擋下來。新函式 `arbtpl.case_rows`、Capture `cfg["arb"]["cases"]`。
- **findfont 警告**：程式寫死 Linux 的「Noto Sans CJK JP」，Windows 沒有就每畫一次圖在 cmd 印一行。新模組 `mplfont.py`：只用這台電腦已安裝的字型（Microsoft JhengHei 優先），matplotlib 字型 logger 調到 ERROR。
- **run.bat 改用 pythonw 啟動**，cmd 視窗不再留著（紀錄照寫 `桌面\scope waveform\scope_wave_saver.log`）；要看主控台輸出用 `run.bat --console`。
- 測試：`tests` 89 passed（新增只用已安裝字型）＋ `gui_smoke_simple.py` 7 項（新增：Test ID 11 case 表 6 列、勾 1、3 → 實際只跑 Case 1、3）。

## 0.011 測試主機改用 w2agent／u2agent 自動連線；CH3 不帶電壓＋電源手動預設 0 V；HTML 放每個 ARB case 的實圖與波形（2026-12-02 使用者：「這裡用w2agent」「OS自動連線」「改CH3 不帶電壓，用人工去設定ARB或調整POWER SUPPLY VOLTAGE，DEFAULT 0V」「波形和實圖要放進HTML，且ARB CASE 也要有單一張波形」）

- **④ 自動認碟改走測試主機 agent**：拿掉 SSH 主機／埠／帳號／密碼欄。開程式就用 All in Test 共用的 `u2core.pclink` 背景自動連線（RJ45 優先 → USB 序列；Token 配對；設定在 `%APPDATA%\U2TestSuite\shared.json`，跟 All in Test 共用），Windows 走 **w2agent**、Linux 走 **u2agent**，自動判斷。① 多一個「測試主機」燈（顯示「Win11 · w2agent x.x」／「Linux · u2agent x.x」），④ 有「配對／帳密…」。
  - `nvmehost.AgentNvme`：Windows → `@rescan`（pnputil /scan-devices）、`nvme list -o json`、`@nvme_link`（BDF／link）、`nvme smart-log`、rescan 前 remove → `@remove_rescan nvmeK`；Linux → 原本的 `/sys/bus/pci/rescan`、`nvme list`、lspci。拿掉 SSH 連線（`connect`、`LinuxLink`、`probe`）。
  - requirements 加 `pyserial`；exe 收 `u2core.pclink`、`plp5.agent`、`lrc_win`、`serial`。
- **② CH3 不帶電壓**：按鈕、標籤只寫「CH3」（舊設定存的「VIN 12V」開程式改回 CH3）。新增「**電源手動**」列：電壓（**預設 0 V**，每次開程式從 0 V 開始）、限流 5 A、⤒ 設定／⏻ 輸出 ON／輸出 OFF、讀回電壓（`n6705.set_dc`：ABOR:TRAN → VOLT:MODE FIX → VOLT → CURR → OUTP → MEAS:VOLT?）。擷取中不能手動調；開程式、連線都不動輸出。自訂 ARB 預設電壓改 0 V。Test ID 的 VIN 標稱照 Test ID 定義（12 V）不變。
- **HTML 報告放回每一次擷取（每個 ARB case）一段**：判定（PC recognition 或認碟）、明細、兩台實圖、**這個 case 的 ARB 波形（單張）**、**各通道波形**（PC 用存下來的資料畫）、原始 CSV／.trc 連結；版面仍是 All in Test 的 `write_summary` 原樣呼叫。擷取時每次多存 `<序號>_ARB波形.png`、`<序號>_波形.png`（新模組 `figs.py`）。
- 測試：`tests` 88 passed（新增 `test_nvme_line.py` w2agent／u2agent 假 agent 5 項、電源手動指令與讀回；`test_custom_arb.py` 報告每個 case 3 張圖）＋ `gui_smoke_simple.py` 6 項（CH3 標籤、電源手動 ON／OFF 指令、自訂 ARB 預設 0 V、測試主機燈一直顯示、舊標籤改回 CH3）。實機模式在沒有儀器／測試主機的環境開過：測試主機顯示「等開機／自動連線中…」、不卡畫面。**實機（w2agent／u2agent 認碟、N6705 電源手動）未驗證。**

## 0.010 結束自動匯出 HTML 報告（All in Test 同版面）（2026-12-02 使用者：「最後export html」「Follow all in test report 排版方式」「每次截取不用秀到html」）

- 擷取全部結束（含 ■ 停止）→ run 資料夾自動產生 **`報告.html`**（單一檔）；工具列新增 **📄 匯出 HTML**（重產最近一次並用瀏覽器打開）。
- 版面＝All in Test：**原樣呼叫** Autotest_tool 共用的 `u2core.htmlreport.write_summary`（＋`reportlayout` 摘要頁），不改它的格式、不另寫渲染器。新模組 `scope_wave_saver/report.py` 只負責準備內容：
  - 報告表頭：受測裝置（最後一次認到的 NVMe 型號／序號／韌體／容量／Link）、陪測儀器（8208HD 主、6104B 輔、N6705＋ARB 通道）、Linux 測試主機、中控電腦（主機板／CPU／記憶體／OS）、Test ID 與開始／結束時間、模式（實機／DEMO）。
  - 數字卡（存波形、主觸發、強制擷取、沒存波形、認盤 OK／異常）→ ARB 與擷取設定 → Test ID 結果表（PC recognition 判定標籤、可只看 FAIL）→ Rail 時序整理（平均（最小～最大））。
  - 摘要頁關鍵量測：自動認碟、PC recognition、觸發次數、Rail 時序最慢／最大。總判定：認盤全 OK／PC recognition 全 PASS = PASS、有異常 = FAIL、都沒有 = N/A。
  - **不放每一次擷取的段落與實圖**（使用者要求；波形與實圖在各序號資料夾）。
- 開始擷取時寫 `run_info.json`（儀器 `*IDN?`、中控電腦資訊、ARB、觸發、時基），報告全部從 run 資料夾讀，事後可重產。
- `ScopeWaveSaver.spec` 收進 `u2core.htmlreport` 等報告模組與 logo（`assets/ssstc_logo_28.png`）。
- 測試：`tests` 83 passed（`test_custom_arb.py` 示範整段擷取後檢查 報告.html：All in Test 版面標記、報告表頭、陪測儀器、中控電腦、Rail 表、沒有每次擷取的實圖）＋ `gui_smoke_simple.py` 5 項（擷取後 📄 匯出 HTML 可按、看得到、報告有產生）。Chrome 無頭截圖確認摘要頁與附錄排版（`docs/img/10_HTML報告.png`）。**實機（真實 `*IDN?`、Windows 主機板／CPU 讀取）未驗證。**

## 0.009 Rail 時序整理表：各 rail Rise／Fall time、Δt、平均（2026-12-02 使用者：「再多一個表格整理：各rail rise/fall time/each rail delta time,mean」）

- 右欄新增「Rail 時序整理」表（每次擷取後更新，單位 ms）：每條 rail 一列（輔 VIN、VBUS、IBUS、BUSPG 在前，再主 CORE…RSTn），欄 = Rise（本次｜平均）、Fall（本次｜平均）、Δt 上電（本次｜平均）、Δt 下電（本次｜平均）、次數↑／↓。Δt = 該 rail 上／下電時間（高門檻 90 % 穿越；RSTn／BUSPG 用邏輯門檻 0.7 × 標稱）− 參考 rail（預設 VIN，表格左上可改）。IBUS 只有 Rise／Fall（峰值／起始電流 10–90 %）。
- 每次擷取後覆寫 `rail_時序整理.csv`（run 資料夾）：每條 rail 的 Rise／Fall／Δt 上電／Δt 下電 各自 平均、最小、最大、次數。
- 新模組 `scope_wave_saver/railstat.py`（`RailStats`）；計算沿用 `sequencing.analyze`（同一筆波形，PC 端）。
- **修正 `sequencing._smooth`**：平滑時頭尾補 0 → 一開始就在高電位的 rail 前幾點被拉低，誤判「第一個取樣點就穿越高門檻」→ Δt ≈ 0、Rise 空白。改成用端點值補齊；事件不在畫面內時改成空白（不是 0）。
- 示範新增 `--sim-window=-8,10`（上電、下電整段都在畫面內）；截圖、手冊（5.7 節、圖 9）、`samples/` 加 `rail_時序整理.csv`。
- 測試：`tests` 83 passed（新增 `test_railstat.py` 3 項：平均＝各次平均、輔機列在前、VIN 標參考、IBUS 沒有 Δt、CSV 欄位、畫面外事件空白不是 0；`test_custom_arb.py` 檢查 CSV 有產生）＋ `gui_smoke_simple.py` 5 項（新增：示範擷取 2 次後表格 12 列、`winfo_ismapped` = 1）。**實機未驗證**（示波器時基要涵蓋整段上／下電，否則該格空白）。

## 0.008 再簡化：只留 ARB＋兩台擷取＋自動認碟；新增 N6705 ARB 設定頁（不限 Test ID）（2026-12-02 使用者：「把雙示波器+6705 再簡化」「控制ARB 加兩台示波器波形抓取」「多一個自動認碟功能，因為Nvme rescan」「做一個6705 ARB 設定頁面 不局限test id」）

- **畫面只剩四塊**：① 儀器連線、② N6705 ARB 設定、③ 觸發＋擷取、④ 自動認碟；右欄 兩台實機畫面、Rail 時序整理、NVMe 認碟（啟用時；擷取結果卡 0.014 拿掉）。工具列主要按鈕改成 **⚡ ARB＋擷取**，另有 ■ 停止、▶ 只擷取（不跑 ARB）、⛔ N6705 安全中止、📷 存上下實圖。
- **② N6705 ARB 設定頁不限 Test ID**：Test ID 3／5／10／11／12 照舊，加「✎ 自訂 ARB」= Autotest_tool 共用的 N6705 ARB 模組（`u2core.arbmodule.ArbPanel`）：Step／Ramp／Staircase／Staircase Down＋Up／User Defined 點表／Sine／Pulse／Trapezoid／Exponential／Constant Dwell／Sequence，加 ON-OFF-ON、OFF-ON-OFF；參數同 N6705 前面板、可匯入／匯出 N6705 CSV、存預設集、看 SCPI。新範本 `arbtpl` `CUSTOM`（Continuous 不能配擷取 → 擋下）。CH 跟上方輸出通道連動。
- **④ 自動認碟**：原本藏在 ⑧ 裡的 Linux NVMe rescan 獨立成一塊；勾啟用後「ARB／上電擷取後自動 rescan 判定」預設開。`paramiko` 加進 `requirements.txt` 與 exe（原本排除，exe 不能 SSH）；`run.bat`／`build.bat` 舊 `.venv` 沒有 `paramiko` 會自動補裝。
- **拿掉**：DUT 規格／電源設計表判比（`speccmp.py`、`specs/`）、通道＋bus name 表與 V/div 讀寫、P1–P24、上電時序、突波雜訊（`noise.py`）、合一張、讀回／寫入儀器設定。擷取不再存 pmeas／時序／突波檔；`summary.csv` 只留 序號、時間、方向、觸發方式、輔觸發、檔案數、資料夾、備註、ARB、NVMe 欄。bus name、對時、主輔同步、Auto scale 仍在連線後背景自動做。
- ③ 新增「⤒ 套用到兩台」（`settings.write_trigger`：只寫時基＋主觸發＋主輔同步，不動通道 V/div、P）。
- **設定自動儲存**（`%APPDATA%\scope_wave_saver\settings.json`，密碼不存），包含自訂 ARB 波形。版面檔升 v3，舊的收合／順序／分隔條重設。
- 修正：Linux SSH 背景執行緒原本直接讀 Tk 變數（`RuntimeError: main thread is not in main loop`）→ 改讀主執行緒快照；擷取完成後進度條被 `stop()` 歸零。
- 文件：README、操作手冊（13 頁 PDF）、截圖全部重產；`docs/make_images.py` 改成真的開 GUI 截圖＋依 widget 座標裁切；`samples/` 換成 Test ID 11＋自動認碟的示範輸出。
- 測試：`python -m pytest tests` 80 passed（新增 `test_custom_arb.py` 7 項：自訂 ARB 各形狀、Continuous 擋下、示範模式整段 ARB＋擷取＋自動認碟、summary 不再有時序／規格欄、套用觸發不動 V/div；`test_nvme_line.py` 版面 v3 重設）＋ `tests/gui_smoke_simple.py` 4 項（Xvfb 1920×1080：四塊卡片、六個 ARB 按鈕、自訂 ARB 頁 `winfo_ismapped` = 1 且高度 > 0；切回 Test ID 自訂頁隱藏；④ 關閉時不佔空間；設定自動儲存往返）。示範模式 GUI 跑過自訂 ARB × 2、Test ID 11（6 case＋認盤 PASS／FAIL）。**實機（N6705 下載自訂波形、兩台擷取、Linux SSH 認碟）未驗證。**


## 0.007 實機試接修正：N6705 一直逾時斷線、畫面不再顯示假資料（2026-12-02）

- 實機模式一開始「合一張」不畫示範波形，改寫「尚未擷取」（原本實機也畫假波形，看起來像有量到）。
- 「兩台實機畫面」只要有一台連上就更新那一台的 SCREEN_DUMP（原本要兩台都連上才更新，另一台斷線時兩張都停在示意圖）。
- 右上「主 / 輔觸發」：實機要兩台都連上才顯示「已同步」；否則顯示「未連線」或「6104 未連」（原本固定寫已同步）。
- **N6705 每 11 秒逾時斷線（實機）**：右上「N6705 輸出」燈條每 0.5 s 問 CH1–CH4 的 `OUTP?`，但 N6705C 只有 CH1、CH3 有模組，問沒插模組的通道不會回應 → 10 s VISA 逾時 → 標成斷線重連，一直循環；擷取每次在 arm 時被打斷，ARB 從沒跑、DUT 沒上電，所以兩台都沒有波形。改成連線時先問 `SYST:CHAN:LIST?`，燈條只問有模組的通道（讀不到才問全部）；紀錄多一行「模組通道：CH 1、3」。
- 示波器 Date/Time 被鎖（SNTP 或權限）時，對時不再記成「失敗」，改記「示波器時鐘鎖住（差 N s），不改；存檔時間一律用中控電腦」（存檔時間本來就用中控電腦）。
- 測試：100 項通過（新增 N6705 只問有模組通道 2 項）；Xvfb 截圖確認實機模式未連線時顯示「未連線」、合一張無假波形。

## 0.006 預設改接實機、VISA 位址自動找（2026-12-02 使用者：「交給你去確認 8208 6104 連線控制問題」）

- **原因**：程式原本**預設是示範模式**，雙擊 `ScopeWaveSaver.exe` 或 `run.bat` 都只連模擬示波器，8208HD／6104B／N6705 實機**完全沒收到指令**。使用者的紀錄每一行都是「模擬示波器：DATE 略過」「SIM0000」；8208HD 螢幕上時鐘比中控電腦快約 20 分鐘、bus name 沒寫，也對得上。
- **改法**：
  - 預設接實機；`--demo` 才是示範模式（舊的 `--real` 照樣接受，等於預設）。`docs/make_images.py` 截圖改加 `--demo`。
  - 新增 `scope_wave_saver/visa.py`：先 NI-VISA／Keysight IO，沒有再 pyvisa-py；兩個都沒有 → 紀錄寫「找不到 VISA：請安裝 NI-VISA…」，不再只顯示 `Wrapper not found`。
  - 示波器／N6705 的 VISA 位址（USB 序號）找不到時，列出 USB 上同廠牌的儀器、用 `*IDN?` 找同型號（8208HD 與 6104B 同 VID／PID，只能靠 `*IDN?` 分辨），找到就用並寫進紀錄；USB 上沒有 → 寫清楚要檢查開機、USB 線、Remote 設成 USBTMC。連線失敗照舊背景每 1、2、4…30 s 重試。
  - `ScopeWaveSaver.spec` 補 `scope_wave_saver.visa`、`lecroy`（**exe 要重新打包**：`build.bat`）。
- 測試：新增 `tests/test_real_default.py` 7 項（預設實機、`--demo`、`--real` 舊參數；序號不同時依 `*IDN?` 找到 8208HD／6104B／N6705；USB 上沒有的錯誤訊息；沒有 VISA 的錯誤訊息）。全部 98 項通過。Xvfb 截圖確認不帶參數啟動時沒有「示範模式」字樣，① 顯示三台斷線＋原因並背景重試。
- **實機未驗證**：請在測試站用新版確認 ① 三個點變綠、8208HD 時鐘被對成中控電腦時間。

## 0.005 run.bat／build.bat 只用 ASCII（2026-11-30 使用者：「run/build 一樣有問題交給你修」）

- 原本 bat 裡有中文註解和訊息（UTF-8）。cmd.exe 是用位元組位置讀 bat，遇到中文會讀錯位置，把半行文字當指令執行，畫面出現一堆「'1' 不是內部或外部命令…」。
- run.bat／build.bat 改成全英文 ASCII，流程不變（自動找 Autotest_tool → 第一次建 .venv 裝套件 → 執行／打包）；失敗時停在畫面上顯示錯誤。
- **Windows 實機未驗證**。
## 0.004 LCD 大小改為自動偵測（2026-11-30 使用者：「lcd 大小改為自動偵測」）

- 以前視窗寫死 1920×1040、字型固定點數；螢幕不是 1920×1080，或 Windows 顯示比例不是 100 % 時版面會跑掉。
- 現在開程式時（新模組 `scope_wave_saver/screenfit.py`，做法同 All in Test tool 的 `u2core/uiscale`）：
  1. 建視窗前宣告 Windows DPI aware → 偵測到的是 LCD 實際像素（125 %／150 % 顯示比例不會被當成 1536×864）。
  2. UI 縮放 = 實際像素 ÷ 1920×1080（取寬高較小者），夾在 80 %～150 %：1920×1080 = 100 %、2560×1440 = 133 %、4K = 150 %、1366×768 = 80 %（其餘捲動）。
  3. 視窗大小跟著偵測到的螢幕（寬度用滿、高度留工作列），最小尺寸不超過螢幕；Windows 開最大化。
- 工具列右邊加「UI 縮放 ▾」（同 All in Test tool 的共用選單）：自動／80…150 %，存 `%APPDATA%\scope_wave_saver\ui_scale.json`，重新開啟後生效；滑鼠停留顯示「偵測到螢幕 W×H → UI xx %」。
- 驗證：`tests/test_screenfit.py`（倍數、視窗尺寸、手動設定存讀、Tk scaling）；`python -m pytest tests` 91 passed；Xvfb 三種螢幕實際開 GUI：1920×1080 → 100 %、視窗 1920×1040；2560×1440 → 133 %、2560×1387；1366×768 → 80 %、1366×728，三種「UI 縮放 ▾」「▶ 擷取＋存檔」「已同步」都 `winfo_ismapped` = 1、高度 > 0、沒有超出螢幕右緣。**實機 Windows（DPI aware、125 % 顯示比例）未驗證。**

## 0.003 觸發中、N6705 輸出中顯示流水燈條（2026-11-29 使用者：「Trigger 中 可以UI 秀bar lighting 流水燈」「6705 輸出時也要有bar lighting indicator」）

- 狀態列中間加兩條燈條（用 Autotest 共用元件 `u2core.breathbar.BreathBar`，跟 All in Test tool 同一條）：
  - **觸發**：已 arm 等觸發、N6705 ARB 跑中 → 青色光帶由左往右流動；左邊文字跟著狀態（arm 中／等觸發／ARB 跑中，等觸發／讀波形／存檔／等認盤／待命）。斷線暫停灰、錯誤停止橘。
  - **N6705 輸出**：每 0.5 s 讀一次各通道 `OUTP?`，任一通道 ON → 流動並標「ON CH3」；全部 OFF 淡灰；N6705 沒連線灰。
- 放在原本的狀態列同一行，不多佔一列，版面高度不變（截圖座標不受影響）。
- 檔案：`scope_wave_saver/gui.py`、`n6705.py`（`output_states`）；`tests/test_lightbar.py`（3 項）；操作手冊工具列表（新增 9、10）、`09_toolbar.png`、`01_overview.png` 與 PDF 更新。
- 驗證：Linux Xvfb 1920×1080 示範模式 `python -m pytest tests` 82 passed；兩條燈條 `winfo_ismapped` = 1、629×10 px；示範模式跑 Test ID 11 ARB，觸發燈條依序「arm 中 → ARB 跑中，等觸發 → 讀波形／存檔 → 待命」，N6705 燈條在輸出期間「ON CH3」流動、結束「全部 OFF」。**實機 N6705 `OUTP? (@n)` 回應格式未驗證。**

## 0.002 V/div 讀回／寫入（2026-11-29 使用者：「Auto scale 調出來的 V/div 弄一個讀回儀器設定跟寫入儀器」）

- **③ 通道表的 V/div、Offset 改成可編輯**（原本是寫死的示意文字），初值 = Auto scale 會設的值（`u2core.scopescale.best_vdiv`）。
- **③ 新增「⤓ 讀回 V/div」「⤒ 寫入 V/div」**（取代沒接功能的「⤒ 寫入 bus name」「⤓ 讀回」）：只讀／只寫每個通道的 V/div、Offset，寫完讀回比對，不一致列在狀態結果；電流通道（IBUS）走 VBS `VerScale`／`VerOffset`。對象跟工具列「兩台／主／輔」一樣。
- **Auto scale 做完自動讀回**：連線後的 Auto scale、⑧ ARB 強制擷取後的 Auto scale，調完都讀回 V/div、Offset 填進 ③ 表（capture 新增 `emit("vdiv")`）。
- 工具列 **⤒ 寫入儀器設定／⤓ 讀回儀器設定** 也帶 V/div、Offset（原本讀回有讀但沒填回畫面、寫入沒送）；寫 V/div 後「重連後重新套用」的設定一起更新。
- 示範模式：`SimScope` 記住寫入的 V/div、Offset 並可讀回；連線 Auto scale 在示範模式也真的送到模擬示波器。
- 檔案：`scope_wave_saver/settings.py`（`read_vdiv`、`write_vdiv`）、`gui.py`、`capture.py`、`lecroy.py`；刪除不再使用的 `demo_scale.py`；新增 `tests/test_vdiv_rw.py`（3 項）、`tests/test_testid_arb.py` 加 Auto scale 讀回檢查；操作手冊 5.4、圖 5-16（`05_channels_p.png`）、工具列表與 PDF 更新。
- 驗證：Linux Xvfb 1920×1080 示範模式 `python -m pytest tests` 79 passed；GUI 量測兩顆按鈕與 ③ 兩個分頁的 V/div、Offset 欄 `winfo_ismapped` = 1、高度 29 px；示範模式連線後表格自動填入 Auto scale 結果（CORE 0.2 V/div、−0.42 V），改值 → 寫入 → 讀回一致，填非數字會擋下並標失敗。**實機（兩台示波器的 `VOLT_DIV?`／`OFFSET?`、IBUS 的 VBS 讀寫）未驗證。**

## 0.001 ARB 只做 Test ID 3／5／10／11／12、沒觸發也存波形＋Auto scale、拿掉不需要的 UI（2026-11-29 使用者：「這個 Ui tool 定義給 3/5/10/11/12 用即可」「沒觸發也可存波形 +auto scale」「左下角記錄視窗可刪除 沒必要UI 呈現都可以刪除」）

- **⑧ ARB 改成五個 Test ID 按鈕**（取代 Ramp／Brownout margin／Instant ON-OFF-ON 三個範本按鈕；舊範本仍留在 `arbtpl.py`，`--arb-tpl RAMP` 等還能用）。波形直接呼叫 Autotest_tool `u2core.vinsv`／`resetprofile`，與 All in Test tool 同一套定義；每個 case 一次 ARB＝一次擷取：
  - Test ID 3：官方 13 個 t1（1.65 ms–5 s）× Ramp up／down = 26 case（`vinsv.ramp_config`；結束停在最後電壓，上／下交替不會先跳回 DC）
  - Test ID 5：Falling 階梯 12 → 4 V、Rising 階梯 0 → 9 V，0.5 V／階、每階 20 ms（STA；選 M.2 自動換 `resetprofile.PARAMS["M2"]`）
  - Test ID 10：80–120 % 九個準位（12 V 用表列 9.6–14.4 V），每準位停 3 s
  - Test ID 11：表上 case 1–6（t = 10／20／30／40／150／250 ms），每個 case 先 0 V 再 ON（t 從 ON 起算）→ 0 V 2 s → VIN；case 7–10 需 DUT UART 下 CAP test，本工具不跑，結果表列 N/A
  - Test ID 12：intermediate potential 4 個 pattern（6 V 維持 3 ms／3 s，含 cycle 10 次）
  - 主觸發斜率跟 Test ID：3、5 = Either，10、11、12 = Falling；Test ID 模式下「掃描」固定逐 case（選單停用）
- **`TestID_結果.csv`**：每個 case 一列（序號｜Test ID｜Case｜條件｜Point｜觸發｜PC recognition｜Notes｜資料夾）；PC recognition = 上電後自動 rescan 認盤（OK → PASS、掉盤／降速… → FAIL、沒啟用或 SSH 失敗 → N/A）。
- **沒觸發也存波形＋Auto scale**（⑧ 勾選框，預設開）：ARB 跑完主（C8 VIN）沒觸發 → 主送 `FRTR` 強制擷取（輔沒跟也送），照常存波形、算時序／突波；`summary.csv` 新增「觸發方式」欄（主觸發／未觸發 → 強制擷取／未觸發（沒存波形））；存完兩台 Auto scale（`u2core.scopescale.auto_scale_channels`，VIN／VBUS 範圍 = 這組 ARB 最高電壓，例如 Test ID 10 = 14.4 V）。取消勾選 = 舊行為。示範模式 `SimScope` 支援 `FRTR`。
- **拿掉不需要的 UI**：右欄「紀錄」面板（紀錄只寫 `桌面\scope waveform\scope_wave_saver.log`）、工具列沒接功能的「⟳ 實圖即時更新」「結果資料夾」「匯出 CSV／報告」、狀態列「子視窗：點 ▾/▸…」提示，以及各卡片裡的長說明文字（ARB 流程改成 ⚡ 按鈕的滑鼠提示）。左欄不再被長說明撐寬 → `left_ratio` 固定 1125／1920，版面同改版前。
- 檔案：`scope_wave_saver/arbtpl.py`（`TESTIDS`、`tid_cases`、`vmax`）、`capture.py`（強制擷取、Auto scale、Test ID 結果表）、`gui.py`、`lecroy.py`（`FRTR`）、`tests/test_testid_arb.py`（11 項，含示範模式整段擷取）；`docs/make_images.py` 跟新版面、28 張截圖與操作手冊 PDF（41 頁）重產；新截圖 `screenshots/ui_arb_testid.png`。
- 驗證：Linux Xvfb 1920×1080 示範模式，`python -m pytest tests` 76 passed；GUI 量測五個 Test ID 按鈕、參數欄、勾選框 `winfo_ismapped` = 1 且高度 > 0；示範模式 `--arb-tpl SV10／SV11／SV12 --arb 1` 整段跑完（Test ID 10 九個 case 全部「未觸發 → 強制擷取」並存波形）。**實機（N6705、兩台示波器 `FRTR`、Auto scale）未驗證。**


> 2026-11-29 使用者：GitHub repo 由 `8208-6104-Remote-Console` 改名為 `Dual-Scope-with-Power-Supply-Remote`。舊網址 GitHub 會自動轉址。

## 這個工具做什麼

| 功能 | 說明 |
|---|---|
| ① 儀器連線 | 8208HD（主）、6104B（輔）、N6705（ARB）USB VISA 背景自動連線、斷線重連；連上後自動對時、主 Aux Out → 輔 EXT 同步、bus name、Auto scale。N6705 不動輸出 |
| ② N6705 ARB 設定 | 輸出通道（預設 CH3，不帶電壓）＋ **電源手動**（預設 0 V）＋ Test ID 3／5／10／11／12 或 **自訂 ARB**（N6705 前面板全部形狀）；循環、結束後關輸出或維持、沒觸發也存波形 |
| ③ 觸發＋擷取 | 主觸發（預設 C8 VIN，準位 = ARB 最高電壓 50 %，斜率跟 Test ID）、T/div、Delay、只擷取次數、存檔位置、波形格式 |
| ④ 自動認碟 | 測試主機（開程式自動連線：Windows w2agent／Linux u2agent，同 All in Test）：PCIe rescan → `nvme list`／link／SMART → OK／掉盤／降速／降寬；ARB 每個 case 後自動跑 |
| 右欄 | 兩台 SCREEN_DUMP 上下接合（輔上主下）、**Rail 時序整理**（各 rail Rise／Fall time、Δt 對 VIN，本次＋平均）、擷取結果、NVMe 認碟表 |

| HTML 報告 | 結束自動產生 HTML 報告（檔名同資料夾 `TestIDn_SV item_案子_容量_版本_日期.html`；All in Test 同版面：摘要頁＋完整附錄；表頭、Test ID 結果、Rail 時序整理、每個 ARB case 的實圖＋ARB 波形＋各通道波形） |

![Rail 時序整理表](screenshots/ui_rail_table.png)

![HTML 報告摘要頁](screenshots/report_html.png)

![自訂 ARB 設定頁（User Defined）＋ 自動認碟](screenshots/ui_arb_nvme.png)

### 一次 ⚡ ARB＋擷取

1. 套用主觸發 → 輔 arm → 主 arm（等 pre-trigger 填滿）。
2. N6705 下載這個 case 的 ARB → `OUTP ON` → `INIT:TRAN` → `*TRG`。
3. 等主觸發（逾時 = ARB 長度 + 1 s）；沒觸發且勾「沒觸發也存波形」→ 主送 `FRTR`（輔沒跟也送），存完兩台 Auto scale。
4. 讀兩台 SCREEN_DUMP、每通道 `Cn:WAVEFORM? ALL` → 存檔。
5. 啟用自動認碟 → ARB 跑完 settle 後背景 rescan → 判定寫進 `summary.csv`、`TestID_結果.csv`（PC recognition）、`info.json`、`nvme_check.log`。
6. ■ 停止／錯誤／關視窗 → N6705 `ABOR:TRAN` → `OUTP OFF`（或維持最後電壓）。

## 架構

```mermaid
flowchart TB
  subgraph ui ["介面"]
    GUI["gui.py　工具列／① 連線／② ARB 設定／③ 觸發＋擷取／④ 自動認碟／右欄實圖"]
    FOLD["foldui.py　收合／拖移／分隔條"]
    PANEL["u2core.arbmodule.ArbPanel　自訂 ARB（N6705 全形狀）"]
  end
  subgraph ctrl ["流程"]
    CAP["capture.py　ARB＋擷取／強制擷取／存檔／summary.csv／TestID_結果.csv"]
    TPL["arbtpl.py　Test ID 3／5／10／11／12 ＋ CUSTOM"]
    SET["settings.py　套用觸發、主輔同步"]
    LNK["link.py　每台一把鎖、心跳、USB 重連"]
    NVC["nvmecheck.py　自動認碟判定（背景）"]
  end
  subgraph inst ["儀器"]
    LEC["lecroy.py　8208HD／6104B（示範 SimScope）"]
    N67["n6705.py　N6705（示範 SimN6705）"]
    NVH["nvmehost.py　測試主機 agent（w2agent／u2agent）"]
    PCL["u2core.pclink　測試主機自動連線（RJ45／USB）"]
  end
  CMP["composite.py　兩台實圖上下接合"]
  U2["Autotest_tool u2core（theme／ui／arbmodule／vinsv／scopescale／timesync）"]
  GUI --- FOLD
  GUI --> PANEL
  GUI --> TPL
  GUI --> CAP
  GUI --> SET
  GUI --> LNK
  GUI --> PCL
  NVH --> PCL
  CAP --> TPL
  CAP --> LNK
  CAP --> CMP
  CAP --> NVC --> NVH
  CAP --> RST["railstat.py　Rise／Fall／Δt 平均"]
  CAP --> REP["report.py　報告.html"] -.-> U2
  LNK --> LEC
  LNK --> N67
  TPL -.-> U2
  PANEL -.-> U2
```

## 儀器與通道

| 角色 | 機型 | 通道 |
|---|---|---|
| MASTER | WaveRunner 8208HD | C1–C8 = CORE、DDRVPP、GPIO、DDRIO、PHYIO、NFIO、NFCORE、**VIN（主觸發）** |
| SLAVE | HDO6104B | C1 RSTn、C2 VBUS、C3 BUSPG、C4 IBUS（電流 A） |
| 主 → 輔 | BNC | 8208HD Aux Out（TriggerOut）→ 6104B EXT（EX10、0.5 V、↑） |
| ARB 電源 | N6705 | 預設 CH3 = DUT VIN；CH1 可選，CH2／CH4 在進階 |

## 執行（Windows）

需要：Python 3.10–3.13（64 位元）、NI-VISA 或 Keysight IO Libraries、Autotest_tool（放同一層會自動找到，例 `C:\SSD_Tool\Autotest_tool`）。套件見 `requirements.txt`（numpy、matplotlib、pillow、pyvisa、pyvisa-py、pyserial、paramiko）。測試主機要裝 w2agent（Windows）或 u2agent（Linux），配對設定跟 All in Test 共用。

**雙擊 `run.bat`**（第一次建 `.venv` 裝套件；舊 `.venv` 缺 paramiko／pyserial 會補裝；用 pythonw 啟動、不留 cmd 視窗，除錯用 `run.bat --console`）。預設接實機；示範模式：`run.bat --demo`。本機 clone 只要 `git pull`。

```bat
py -3 -m pip install -r requirements.txt
py -3 -m scope_wave_saver.gui            REM 接實機
py -3 -m scope_wave_saver.gui --demo     REM 示範（模擬示波器＋N6705＋測試主機）
```

### 啟動參數

| 參數 | 說明 |
|---|---|
| `--demo` | 示範模式（舊參數 `--real` 照樣接受，等於預設） |
| `--arb-tpl SV3\|SV5\|SV10\|SV11\|SV12\|CUSTOM` | 開啟時選好 ARB |
| `--arb-ch 1\|2\|3\|4` | ARB 輸出通道（預設 3） |
| `--arb N` | 開啟後自動 ⚡ ARB＋擷取，循環 N 次 |
| `--capture N` | 開啟後自動只擷取 N 次（0 = 直到停止） |
| `--nvme` | 開啟時啟用自動認碟 |
| `--nvme-fail-rate 0.2`、`--nvme-sim-seq ok,drop,…` | 示範：認碟情境 |
| `--folder <資料夾>` | 存檔位置 |
| `--settings <檔或 ->`、`--layout <檔或 ->` | 設定檔／版面檔；`-` = 不讀不寫 |
| `--fold`、`--unfold` | 測試／截圖：強制收合／展開（`conn,arb,trig,nvme_cfg,shots,saved,nvme`） |
| `--unplug 6104B:4@3` | 示範：模擬拔 USB |
| `--sim-window=-8,10` | 示範：模擬波形時間窗（ms）；預設 -2,8 只看得到 RSTn 前後 |
| `--shot <png>`、`--shot-after 秒` | 截圖後關閉 |

## 輸出

```
桌面\scope waveform\<前綴>_<日期時間>_連續\
├── summary.csv          序號、觸發時間、方向、觸發方式、輔觸發、檔案數、資料夾、備註、ARB 欄、NVMe 欄
├── TestID_結果.csv      Test ID：Case｜條件｜Point｜觸發｜PC recognition｜Notes
├── rail_時序整理.csv    各 rail Rise／Fall／Δt 上電／Δt 下電 的平均、最小、最大、次數（ms）
├── TestID10_Voltage margin_PJ2_960G_A1_20261210.html   HTML 報告（同資料夾名；u2core.htmlreport 版面；結束自動產生）
├── run_info.json        報告用：儀器型號、中控電腦、ARB、觸發
├── nvme_check.log       啟用自動認碟才有
└── 0001_<時分秒>\        畫面_上下.png、兩台實圖、每通道 .trc／CSV（／NPZ）、info.json
```

範例：`samples/ARB_TestID11_自動認碟_示範/`（示範模式；case 3、6 模擬掉盤；含 `報告.html`、`rail_時序整理.csv`）。

## 測試

```bat
py -3 -m pytest tests
REM GUI 煙霧測試（要有畫面；Linux 用 Xvfb）：
py -3 -m pytest tests/gui_smoke_simple.py
```

目前 `tests` 83 項＋ GUI 5 項。

## 打包 exe

雙擊 **`build.bat`** → `dist\ScopeWaveSaver\ScopeWaveSaver.exe`（打包前後保留 `portable`）。`ScopeWaveSaver.spec` 從 Autotest_tool 收 `u2core`（含 `arbview` 給自訂 ARB 頁），測試主機自動連線（`u2core.pclink`、`plp5.agent`、`lrc_win`、pyserial、paramiko）一起打包。**exe 要重新打包**。

## 目錄清單

```
.
├── README.md / README_zh-TW.md        說明（後者指向本檔）
├── requirements.txt                   執行依賴（含 pyserial、paramiko）
├── run.bat / build.bat                啟動／打包（只用 ASCII）
├── run_gui.py / ScopeWaveSaver.spec   exe 入口／PyInstaller 設定
├── scope_wave_saver/
│   ├── gui.py                         主視窗：工具列、① 連線、② ARB 設定、③ 觸發＋擷取、④ 自動認碟、右欄
│   ├── capture.py                     ARB＋擷取流程、強制擷取＋Auto scale、存檔、summary.csv、TestID_結果.csv
│   ├── arbtpl.py                      Test ID 3／5／10／11／12（u2core.vinsv）＋ CUSTOM 自訂 ARB
│   ├── n6705.py                       N6705 下載／啟動／安全中止、SimN6705
│   ├── lecroy.py                      LeCroy VISA、SimScope
│   ├── link.py                        每台儀器一把鎖、心跳、USB 自動重連
│   ├── visa.py                        NI-VISA／pyvisa-py 後端、依 *IDN? 找位址
│   ├── settings.py                    主輔同步、套用觸發（write_trigger）、讀寫 V/div（Auto scale 讀回用）
│   ├── busname.py / pmeas.py          bus name 寫入；觸發通道解析（P 量測 UI 已拿掉）
│   ├── sequencing.py / rails.py       上／下電方向、各 rail 10–90 % 與上／下電時間；通道名與標稱
│   ├── railstat.py                    Rail 時序整理表：Rise／Fall time、Δt、平均（rail_時序整理.csv）
│   ├── vinload.py                     PLP 設計 hold-up 的負載：ARB 跑的時候背景讀 N6705 VIN 電流（0.171，取代 IBUS）
│   ├── report.py                      HTML 報告內容（交給 u2core.htmlreport.write_summary 排版）、中控電腦資訊
│   ├── nvmehost.py / nvmecheck.py     測試主機 agent（w2agent／u2agent）NVMe rescan；自動認碟判定
│   ├── figs.py                        報告圖：每個 ARB case 的 ARB 波形、各通道波形
│   ├── composite.py / demo_screens.py 兩台實圖上下接合；示範示意圖
│   ├── foldui.py / tkfit.py / screenfit.py  收合版面；文字不截斷；LCD 自動縮放
│   ├── tooldir.py                     找 Autotest_tool
│   └── assets/                        示範 PLACEHOLDER 實圖
├── tests/                             離線測試（假儀器、假主機）＋ gui_smoke_simple.py
├── docs/
│   ├── 操作手冊.md / 操作手冊.pdf      圖文版操作手冊
│   ├── VSTR比對評估.md                 輔 C4 VSTR 在各 Test ID 能比的參考資訊（0.171）
│   ├── img/                           手冊截圖（make_images.py 產生）
│   ├── make_images.py                 開 GUI（示範模式）截圖、依 widget 座標裁切
│   └── build_pdf.py                   Markdown → PDF（Chrome 無頭列印）
├── samples/                           示範輸出
└── screenshots/                       README 截圖
```

程式紀錄寫在 `桌面\scope waveform\scope_wave_saver.log`。

## 待辦事項

| # | 優先 | 項目 | 要做什麼 | 狀態 |
|---|---|---|---|---|
| 1 | 高 | 實機：自訂 ARB 下載 | N6705 實機確認各形狀（User Defined、Staircase、Pulse…）下載與輸出波形一致 | 未實機（只在模擬 N6705 驗證過） |
| 2 | 高 | 實機：兩台擷取 | arm 順序、主觸發、輔跟隨、`FRTR` 強制擷取、SCREEN_DUMP 格線區（`composite.GRID_FRAC`） | 未實機 |
| 3 | 高 | 實機：測試主機自動認碟 | Win11 w2agent：`@rescan`、`nvme list`、`@nvme_link`、`@remove_rescan`；Linux u2agent：rescan、`nvme list`／`smart-log`；settle／逾時是否夠；跟 All in Test 同時開時 COM 不要互搶 | 未實機（只在假 agent／模擬驗證過） |
| 3b | 高 | 實機：電源手動 | N6705 CH3 設 0 V／其他電壓、輸出 ON／OFF、MEAS:VOLT? 讀回 | 未實機 |
| 4 | 中 | exe 重新打包 | `build.bat`，確認 paramiko、`u2core.arbview`、`u2core.htmlreport` 與 logo 有收進去，自訂 ARB 頁、HTML 報告可用 | 未打包 |
| 5 | 中 | Windows 畫面 | 微軟正黑體字寬、最大化、125 %／150 % 顯示比例下 ② 自訂 ARB 頁排版 | 只在 Linux Xvfb 1920×1080 驗證過 |
| 6 | 中 | 時基涵蓋 ARB 事件 | Test ID 3（最長 5 s ramp）、Test ID 12（3 s hold）、長的自訂 ARB 要調 T/div、Delay | 使用者確認 |
| 7 | 低 | Test ID 11 case 7–10 | 需 DUT UART 下 CAP test，本工具不跑，結果表 N/A | 不做（用 All in Test tool） |
| 8 | 低 | Test ID 5 階梯 | 實機確認 RSTn 有越過、每階 20 ms 夠 reset IC 反應 | 未實機 |
| 9 | 高 | 實機：輔 C4 VSTR（0.171） | C4 換電壓探棒夾 VSTR；開始時 V/div、Offset 讀回與 5 V/div、−17 V 寫入；N6705 ARB 跑的時候 MEAS:CURR? 讀得到 DUT 電流；Test ID 13 換 PWRDIS 後探棒夾回 VSTR | 未實機 |
| 10 | 中 | VSTR 設計疑點（0.171） | EQ1 FBS 上電阻 680k 還是 690k（設計檔第 77 列寫 690k → 28.83 V）；PJ2 STRPG ↑ 30.42 V 高於 VSTR 最低 30.10 V；電容額定 35 V vs 1.2 × VSTR max（見 docs/VSTR比對評估.md 第 3 節） | 待實測／確認 BOM |

## 參考（Autotest_tool）

| 功能 | 模組 |
|---|---|
| ARB 設定頁、驗證、SCPI、CSV | `u2core.arbmodule`（`ArbPanel`、`validate`、`download`）、`u2core.arbview` |
| Test ID 波形 | `u2core.vinsv`、`u2core.resetprofile` |
| 實圖／波形 | `u2core/scope8208.py`（`SCREEN_DUMP`）、`u2tools/timing/scope_hdo.py`（`Cn:WAVEFORM? ALL`） |
| 主從觸發 | `u2core/scope2.py`（`AUXILIARY_OUTPUT TRIGGER_OUT`、`EX10`） |
| Auto scale／對時 | `u2core/scopescale.py`、`u2core/timesync.py`／`scopeext.py` |
| HTML 報告版面 | `u2core/htmlreport.py`（`write_summary`）、`u2core/reportlayout.py`（原樣呼叫，不改） |
