# 目錄清單（ScopeWaveSaver／Dual Scope with Power Supply Remote）

更新：2026-12-19（`main`，0.187）。每個進版控的檔案一行用途；`.py` 的說明取自檔案開頭 docstring 第一行。圖片資料夾只列一行。
待辦見 [TODO.md](TODO.md)；架構圖：[系統](architecture.svg)、[模組](docs/architecture.svg)（`python docs/architecture_gen.py` 產生）；架構與儀器通道見 [README.md](README.md#架構)；操作見 [docs/操作手冊.md](docs/操作手冊.md)。

## 分層總覽

```text
Socpe_PS-Remote-Console/             repo 根目錄（Jacky56-wei/Socpe_PS-Remote-Console）
├─ run.bat · run_gui.py · build.bat · ScopeWaveSaver.spec   啟動、打包（同一層要有 Autotest_tool）
├─ scope_wave_saver/
│  ├─ 【畫面】
│  │  ├─ gui.py                      主視窗：工具列 → 流程條 → 待測物列 → ① 儀器 → ② Test ID／ARB → 溫度卡 → ③ 觸發＋擷取 → ④ 自動認碟
│  │  ├─ foldui.py · tkfit.py · screenfit.py   收合／拖曳／分隔條、字不截斷、LCD 大小
│  │  ├─ envcard.py                  溫度環境卡（SU-221、GL840、NVMe SMART）
│  │  └─ wiringspec.py · waveview.py  接線圖、波形檢視
│  ├─ 【流程】
│  │  ├─ capture.py                  ARB＋兩台擷取、強制擷取、存檔、排程
│  │  ├─ noise7.py · noise7lim.py    Test ID 7 Noise on VIN、加大找極限
│  │  ├─ hostpower.py · nvmecheck.py  測試主機開關機、上電後認碟判定
│  │  ├─ autorange.py · settings.py   擷取後 Auto scale、讀回／寫入儀器設定
│  │  └─ cdm.py · vinload.py · pwrdisi.py  CDM、N6705 讀 VIN 電流、PWRDIS 電流
│  ├─ 【儀器】
│  │  ├─ lecroy.py · n6705.py        8208HD／6104B 讀取、N6705 ARB（示範模式各有模擬）
│  │  ├─ link.py · visa.py           一台一把鎖、USB 自動重連、VISA 位址
│  │  ├─ busname.py · pmeas.py       通道 bus name、量測 P1–P24
│  │  └─ nvmehost.py                 測試主機 agent 認碟
│  ├─ 【資料、報告】
│  │  ├─ arbtpl.py · arbxlsx.py      Test ID ARB 範本、ARB ↔ Excel
│  │  ├─ rails.py · railstat.py · sequencing.py   通道名與標稱、Rise／Fall／Δt、上下電時序
│  │  ├─ wavecheck.py · designref.py  波形完整性、PJ2／EQ1 設計對照
│  │  └─ report.py · figs.py · composite.py · naming.py · demo_screens.py · mplfont.py
│  └─ 【共用】
│     ├─ instrow.py · flowbar.py · dutinfo.py   五個工具同一份（tests 比對雜湊）
│     └─ tooldir.py                  找 Autotest_tool
├─ tests/                            單元測試（test_*.py）＋ GUI 測試（gui_*.py，要有畫面）
├─ docs/                             操作手冊（md／pdf）、截圖、架構圖產生器、VSTR 評估
├─ samples/                          示範輸出
└─ screenshots/                      README 截圖
```

## 檔案清單

### （根目錄）

| 檔案 | 用途 |
|---|---|
| `.gitignore` | 不進版控的檔案 |
| `DIRECTORY.md` | 本檔：目錄清單＋分層總覽 |
| `README.md` | repo 首頁：更新紀錄、架構、儀器與通道、執行、輸出、測試、打包 |
| `README_zh-TW.md` | 說明（指向 README.md） |
| `ScopeWaveSaver.spec` | PyInstaller 設定（從 Autotest_tool 收 u2core） |
| `TODO.md` | 待辦表格（實機驗證、打包、設計疑點） |
| `architecture.svg` | 系統架構圖（由 docs/architecture_gen.py 產生） |
| `build.bat` | 打包 exe（保留 portable） |

### docs/

| 檔案 | 用途 |
|---|---|
| `docs/VSTR比對評估.md` | 輔 C4 VSTR 在各 Test ID 能比的參考資訊（0.171） |
| `docs/architecture.svg` | 模組架構圖（由 docs/architecture_gen.py 產生） |
| `docs/architecture_gen.py` | 產生 ScopeWaveSaver（Dual Scope with Power Supply Remote）架構圖（畫法同 Autotest_tool docs/architecture_gen.py） |
| `docs/build_pdf.py` | 把 docs/操作手冊.md 轉成 docs/操作手冊.pdf（圖、表、中文字型都嵌入）。 |
| `docs/img/` | 操作手冊截圖（docs/make_images.py 產生） |
| `docs/make_images.py` | 重產操作手冊與 README 用的截圖（示範模式，Linux 用 Xvfb 1920×1080）。 |
| `docs/操作手冊.md` | 圖文版操作手冊 |
| `docs/操作手冊.pdf` | 操作手冊 PDF（docs/build_pdf.py 產生） |

### （根目錄）

| 檔案 | 用途 |
|---|---|
| `requirements.txt` | 執行依賴（numpy、matplotlib、pillow、pyvisa、pyserial、paramiko） |
| `run.bat` | Windows 啟動（第一次建 .venv；--demo 示範模式、--console 除錯） |
| `run_gui.py` | PyInstaller / 直接執行的入口：python run_gui.py（等同 python -m scope_wave_saver.gui） |

### samples/

| 檔案 | 用途 |
|---|---|
| `samples/` | 示範輸出（Test ID 11 自動認碟，含報告、rail 時序整理） |

### scope_wave_saver/

| 檔案 | 用途 |
|---|---|
| `scope_wave_saver/__init__.py` | 8208HD（MASTER）＋ 6104B（SLAVE）雙示波器波形工具＋ N6705 ARB ＋ 自動認碟（v2.0 簡化版） |
| `scope_wave_saver/__main__.py` | python -m scope_wave_saver  → 同 python -m scope_wave_saver.gui |
| `scope_wave_saver/arbtpl.py` | N6705 ARB 範本（參數式，不用手動編點）→ Autotest_tool u2core.arbmodule.ArbConfig |
| `scope_wave_saver/arbxlsx.py` | Test ID case 的 N6705 ARB ↔ Excel。 |
| `scope_wave_saver/assets/` | 示範 PLACEHOLDER 實圖 |
| `scope_wave_saver/autorange.py` | 每次擷取後自動 Auto scale（垂直）：看這一筆波形，削頂／出畫面／太小的通道自動重設 V/div＋Offset。 |
| `scope_wave_saver/busname.py` | 通道 bus name（訊號名稱）→ 示波器。照 All in Test tool u2core/scopesync.py（set_names / set_alias / label_cmds）： |
| `scope_wave_saver/capture.py` | 連續擷取（觸發次數 N 或一直到 ■ 停止）：每次觸發自動存一組，帶序號，外加跨次數的 summary.csv。 |
| `scope_wave_saver/cdm.py` | CDM 測試（CrystalDiskMark 同條件）：測試主機 Linux／Windows 都能跑。 |
| `scope_wave_saver/composite.py` | 存檔畫面：上下無縫實圖 → 一張 PNG（PIL，不需要 Tk，可單獨測試）（使用者：「排列只留上下即可」） |
| `scope_wave_saver/demo_screens.py` | 示意用「示波器實圖」佔位圖（沒接實機時顯示；實機改用 SCREEN_DUMP 抓到的 PNG）。 |
| `scope_wave_saver/designref.py` | PJ2 設計對照圖（每個 rail 的設計電壓、rail→rail 上電時序、soft-start 時間 vs 實測） |
| `scope_wave_saver/dutinfo.py` | 待測 SSD（NVMe）即時資訊：五個工具同一個位置、同一個樣子（PLP／MISC IO Lite、Power Consumption Lite、 |
| `scope_wave_saver/envcard.py` | 溫度環境卡（所有 Test ID 共用；0.184 起放在 ② Test ID 按鈕下面、參數上面，同四個 Lite；0.143–0.183 是左邊最下面的 ⑤） |
| `scope_wave_saver/figs.py` | 每次擷取的報告圖（2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）。 |
| `scope_wave_saver/flowbar.py` | 流程進度條＋測試時間（五個工具同一份：PLP／MISC IO Lite、Power Consumption Lite、Wind tunnel test UI lite、 |
| `scope_wave_saver/foldui.py` | 子視窗：收合（▾/▸）、拖標題排序、拖分隔條改大小、⧉ 獨立視窗；版面寫入 ui_layout.json。 |
| `scope_wave_saver/gui.py` | 雙示波器 ＋ N6705 ARB 波形工具（簡化版，2026-12-02） |
| `scope_wave_saver/hostpower.py` | 測試主機重開（PS_ON# USB 繼電器）。 |
| `scope_wave_saver/instrow.py` | ① 儀器連線：所有 Lite 與 ScopeWaveSaver 列同一份儀器、同一個順序。 |
| `scope_wave_saver/lecroy.py` | LeCroy MAUI（WaveRunner 8208HD / HDO6104B）只讀取：*IDN?、通道開關、波形（WAVEDESC）、螢幕 PNG。 |
| `scope_wave_saver/link.py` | USB 自動重連：一台示波器一個 Link。 |
| `scope_wave_saver/mplfont.py` | matplotlib 中文字型：只回傳這台電腦「真的有裝」的字型。 |
| `scope_wave_saver/n6705.py` | Keysight N6705 DC Power Analyzer：ARB 下載 / 啟動 / 安全中止（走 link.Link 背景自動連線 ＋ USB 自動重連） |
| `scope_wave_saver/naming.py` | 整輪資料夾名稱、HTML 報告檔名（0.112）。 |
| `scope_wave_saver/noise7.py` | Test ID 7 · Noise on VIN（0.144，2026-12-16 使用者：「也把 noise on test id 加入」「功能加入 scope ps UI 內」） |
| `scope_wave_saver/noise7lim.py` | Test ID 7 加大找極限（0.182，12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」） |
| `scope_wave_saver/nvmecheck.py` | 上電後自動 rescan 認盤＋判定（純邏輯，可單元測試；SSH 由 nvmehost 提供）。 |
| `scope_wave_saver/nvmehost.py` | 測試主機 NVMe rescan ＋ 認碟（選用，預設關閉）。 |
| `scope_wave_saver/pmeas.py` | 量測 P1–P24（示波器 ⇄ 本機）。照 All in Test tool u2core/pmtable.py（parse / setup / readback / read / local）： |
| `scope_wave_saver/pwrdisi.py` | 0.135 Test ID 13：PWRDIS 通道電流（N6705 讀回） |
| `scope_wave_saver/rails.py` | 兩台示波器的通道 / bus name / 標稱值（gui、上電時序、模擬示波器共用） |
| `scope_wave_saver/railstat.py` | 各 rail 時序整理表：Rise time／Fall time／Δt（對參考 rail）＋ 跨次數平均。 |
| `scope_wave_saver/report.py` | HTML 報告：版面跟 All in Test tool 一樣（原樣呼叫 Autotest_tool 共用的 u2core.htmlreport.write_summary， |
| `scope_wave_saver/screenfit.py` | 螢幕（LCD）大小自動偵測（2026-11-30 使用者：「LCD 大小改為自動偵測」） |
| `scope_wave_saver/sequencing.py` | 上 / 下電時序 ＋ slew rate（PC 端計算，用存下來的波形資料） |
| `scope_wave_saver/settings.py` | ⤓ 讀回儀器設定 / ⤒ 寫入儀器設定（兩台：主 MASTER、輔 SLAVE）— 草稿，尚未實機測試 |
| `scope_wave_saver/tkfit.py` | 文字不被截斷的共用小工具（2026-11-28 使用者：「檢查 UI 文字是否有不完整顯示」）。 |
| `scope_wave_saver/tooldir.py` | 找 Autotest_tool（All in Test tool）路徑，讓本工具能 import 它的 u2core。 |
| `scope_wave_saver/vinload.py` | 0.171 PLP 設計 hold-up 用的負載功率：N6705 DUT VIN 通道讀回（取代 IBUS） |
| `scope_wave_saver/visa.py` | VISA 共用：開 ResourceManager（NI-VISA / Keysight IO → pyvisa-py）、位址找不到時依 *IDN? 自動找同型號。 |
| `scope_wave_saver/wavecheck.py` | 波形完整性檢查（0.109）。 |
| `scope_wave_saver/waveview.py` | 波形檢視（PC 用擷取下來的 raw data 畫，自動縮放到正確的觀察區域）。 |
| `scope_wave_saver/wiringspec.py` | 每個 Test ID 的環境儀器連線圖（0.117） |

### screenshots/

| 檔案 | 用途 |
|---|---|
| `screenshots/` | README 截圖 |

### tests/

| 檔案 | 用途 |
|---|---|
| `tests/gui_audit_text_clip.py` | 文字被切掉檢查（2026-12-02 使用者：「全面檢查是否有流程問題？文字顯示不完整」） |
| `tests/gui_dut_fields.py` | 12-07 使用者：「Dual scope 多一個案子 容量 版本輸入（跟 All in Test 一樣）爾後帶入報告內 |
| `tests/gui_env_card.py` | 0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」 |
| `tests/gui_host_card_simple.py` | 0.142（12-16 使用者：「可以把底下電腦控制選單簡化 重開機/關機/PWRSW 都可以留，留這幾次常用的即可」 |
| `tests/gui_smoke_envphoto.py` | 0.089（12-09 使用者：「請把環境照片改進去」「照片加入html」）： |
| `tests/gui_smoke_ff_banner.py` | 0.117（2026-12-10 使用者）： |
| `tests/gui_smoke_progress_wiring.py` | 0.117（2026-12-10 使用者，21:34–21:39）： |
| `tests/gui_smoke_simple.py` | GUI 煙霧測試（需要 DISPLAY；CI 用 xvfb）：簡化版畫面真的有顯示出來（winfo_ismapped ＋ 實際高度）。 |
| `tests/gui_smoke_tid4_13.py` | 0.091：② 多「Test ID 4 Power sequence」「Test ID 13 PWRDIS」；13，選了 case 表 8 列（PWRDIS-1～8）、接線／觸發提醒有顯示、觸發斜率 Falling；排程吃 13×n |
| `tests/gui_smoke_tid4_rstn2.py` | 0.141：② Test ID 4 多一個欄位「第二張 RSTn ↓ 時基（ms/div，空白＝不加）」（預設 2），case 表多一列 |
| `tests/gui_tid10_chamber.py` | 12-07 使用者：「在 DC margin 加入 SU-221 0/25/50 degree 控制，會量三種溫度下的 DC margin」 |
| `tests/gui_tid7_noise.py` | 0.144（12-16 使用者：「也把 noise on test id 加入」「功能加入 scope ps Ui 內」）： |
| `tests/gui_wiring_report.py` | 0.117（2026-12-10 使用者：「每個 test id 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」） |
| `tests/gui_wiring_rev.py` | 0.138（12-16 使用者：「接線圖要更新」）：Test ID 11／12 接線圖多畫反向那條 BNC |
| `tests/test_aer_smart_compare.py` | 0.094（12-09 使用者：「PCIe 還要多 case 前後 AER／warn 值比較」）： |
| `tests/test_arb_xlsx.py` | 0.100（12-10「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）→ 0.132（12-15「每個 case 要在同一個 sheet」 |
| `tests/test_arb_xlsx_all.py` | 0.132（12-15「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」「每個 case 要在同一個 sheet」 |
| `tests/test_autorange.py` | 2026-12-07 使用者：「再確定 auto scale 波形要自動化」：每次擷取後削頂／出畫面／太小的通道自動重設 V/div＋Offset |
| `tests/test_brownout_reset.py` | 0.116（2026-12-10 使用者）： |
| `tests/test_busname_alias.py` | 2026-12-07 使用者：「示波器底下 ch name 沒改？」 |
| `tests/test_c4_relay.py` | 0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）： |
| `tests/test_case_arb_io.py` | 每個 test case 的 ARB 匯出／匯入（arbtpl 覆寫）＋ ④ 碟機資訊（nvmehost.info_rows） |
| `tests/test_case_folder_name.py` | 12-09 使用者：「輸出結果資料夾可以有 test case 編號嗎 不要用時間」 |
| `tests/test_case_round_refresh.py` | 2026-12-08 使用者：「進行第二輪測試進度要刷新，有停留在第一輪結果」 |
| `tests/test_cdm.py` | 2026-12-06 使用者：「多一個 CDM 選單測試（Linux/Windows）」：組指令、解析、判定、Linux／Win 執行流程（假主機） |
| `tests/test_custom_arb.py` | 自訂 ARB（arbtpl CUSTOM，不限 Test ID）＋ 簡化版擷取輸出 ＋ ⤒ 套用觸發指令。 |
| `tests/test_dcmargin_design.py` | 2026-12-07 使用者：「DC margin 帶入 EQ1／PJ2 比較」 |
| `tests/test_designref.py` | PJ2 設計對照（2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示）」） |
| `tests/test_designspec_align.py` | 0.177（2026-12-13 使用者：「PJ2 designspec」「實際量測需與 designspec 對齊」→ 選「修正不一致」「超出 spec 判 WARN」 |
| `tests/test_dut_on_boot.py` | 0.093（12-09 使用者：「這可以試」）：④「M.2 DUT 上電時機」= 主機開機瞬間上電： |
| `tests/test_env_4corner.py` | 0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」 |
| `tests/test_fmt_csv_default.py` | 0.097（12-09 使用者：「整個測試資料檔案太大，需調整」→ 選「預設不存 CSV」）： |
| `tests/test_hang_popup_pwrsw.py` | 0.107（2026-12-10 實機 Test ID 11 第 2 輪 Case 19：主機卡 Q-code 31，PWR_SW 自動救 2 次都沒回來）： |
| `tests/test_host_graceful_off.py` | 2026-12-08 實機：DUT 斷電再 PS_ON 重開主機也回不來（主機本身卡在 Q-Code 31／32）。 |
| `tests/test_host_hang_pause.py` | 0.092（12-09 實機 Test ID 10 第 2 輪：92.5 % 開主機 180 s 沒連回，95 % PS_ON 再重開一樣卡住 → 之後每個 case 都白跑）： |
| `tests/test_host_off_guard.py` | 0.122（2026-12-11 實機 PJ2 Test ID 10 第 1 輪 Case 6 100 %）： |
| `tests/test_host_reboot.py` | 2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」 |
| `tests/test_host_retry_dut_off.py` | 2026-12-08 實機（Test ID 10 ×3，107.5 % 起）：主機關著上電 → 開主機 4 分鐘沒回來，PS_ON 再重開一次也一樣， |
| `tests/test_html_no_file_links.py` | 2026-12-08 使用者：「HTML 不要點 csv … 那些檔案，因為只會提供 html 出去，點了會沒檔案」 |
| `tests/test_hv_save.py` | 12-04 使用者：「示波器 SCALE H/V 請吃 ScopeWaveSaver 最後設定」→ 本工具把最後讀回／Auto scale 的每通道 V/div、Offset |
| `tests/test_instrow.py` | 0.184（12-19 使用者：「一起把所有的lite 這面排列方式統一」→「全部列一樣的儀器」）： |
| `tests/test_lightbar.py` | 狀態列燈條：N6705 各通道輸出狀態（n6705.output_states）＋ 觸發燈條流動時機。 |
| `tests/test_master_follow.py` | 0.138（12-16 使用者：「確認上下疊圖時 輔波形要在主波形前 這樣時序才一致，不是只有記錄」）： |
| `tests/test_movavg_speed.py` | 12-04 實機：rail 平均（steady_mean）用 np.convolve，1–2 M 點、視窗 1 % → 一個 case 算好幾分鐘。 |
| `tests/test_n6705_stale_errors.py` | 0.125（2026-12-11 實機：PJ2 Test ID 10 第 22/70 次「N6705 ARB 下載（CH1 User Defined）回報錯誤： |
| `tests/test_noise7.py` | 0.144 Test ID 7 · Noise on VIN（scope_wave_saver/noise7.py）：頻點／注入來源、本機 FFT（跟 All in Test id7fft 同結果）、 |
| `tests/test_noise7lim.py` | Test ID 7 加大找極限（0.182，12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」） |
| `tests/test_nvme_gate.py` | 認到 NVMe 才跑下一個 case（2026-12-02 使用者：「每個 test case loop 認到 nvme 後再跑下個 test case loop 一直重複， |
| `tests/test_nvme_line.py` | 自動認碟（nvmehost）一行顯示、Linux 連線；版面設定 v3 重設。 |
| `tests/test_nvme_win_detect.py` | 2026-12-07 使用者：「認碟有 BUG？All in Test 可認到，這個 UI 不行」（Win11 測試主機） |
| `tests/test_nvmecheck.py` | 上電後自動 rescan 認盤：判定邏輯、link 解析、重試／輪詢、背景結果、掉盤停止。 |
| `tests/test_pg_rst_dt.py` | 0.134（12-15 使用者：「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」 |
| `tests/test_pj2_rail_compare.py` | 0.117（2026-12-10 使用者：PJ2 rail（RT5147／TPS62826）設計對照現在只有圖 → 「PJ2 要」做成實測／spec 表格； |
| `tests/test_pmeas_fixed.py` | 2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」 |
| `tests/test_pwrdis_current.py` | 0.135（12-15 使用者問「PWRDIS IOL IOH 是多少」→ 規格沒有 →「要」實際量）： |
| `tests/test_pwrdis_probe.py` | 0.117（2026-12-10 使用者：「PWRDIS 時候 IBUS 改為勾 PWRDIS IO（CH3）」「PWRDIS 頁面說明探棒通道變動」） |
| `tests/test_pwrsw_relay.py` | 0.094（12-09 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」「不確定 relay map 是哪顆」）： |
| `tests/test_quit_hang.py` | 關程式不卡死（2026-12-04 本機：6104B 重連卡在 VISA，按 ✕ 整個畫面卡住，只能工作管理員結束） |
| `tests/test_railstat.py` | 各 rail Rise／Fall time、Δt（對 VIN）＋ 平均整理表（railstat）。 |
| `tests/test_ramp_discharge.py` | 2026-12-04 實機 Test ID 3 case 1（Ramp up）：輸出原本開在 3.3 V，ARB 前面只有 2 ms 0 V → |
| `tests/test_ramp_down_fall.py` | 0.090（12-09 使用者：「ramp down VIN／VBUS fall time（SS）也要抓一張圖跟數字」）： |
| `tests/test_ramp_down_vbus.py` | 2026-12-08 使用者：「960GB_20261208_091752_連續 ramp down 波形不完整，沒有完整 ramp down slew time（6104）」 |
| `tests/test_real_default.py` | 2026-12-02 使用者「8208 6104 連線控制問題」：紀錄全是「模擬示波器」→ 原本預設示範模式，實機沒收到任何指令。 |
| `tests/test_redo_waits_boot.py` | 0.125（2026-12-11 實機 14:36，使用者：「為何第一個 case 又跑了」）： |
| `tests/test_relay_note_log.py` | 0.087：hostpower.cycle 把 USB 繼電器掉線恢復的經過（relay.on_note）接到 log |
| `tests/test_relay_state_guard.py` | 0.113（2026-12-10 16:10 實機：Test ID 10 Case 9 第 2 輪開機卡 Q-code 31；PWR_SW 自動救 2 次＋手動按程式都「已按」， |
| `tests/test_report_glance.py` | 0.108（2026-12-10 擁有者：「評估測報 html 重點結論排版調整，pm/rd/dqa 等都會看，要一目了然」→「這種方式呈現」「全改」； |
| `tests/test_report_power_seq.py` | 2026-12-04 使用者貼人工報告（Power Sequence）→「改為上下圖合在一起」： |
| `tests/test_rescue_takeover.py` | 0.114（2026-12-10 17:03 實機 Test ID 10 Case 4 92.5 %：開機卡 Q-code 31，PWR_SW 自動救 2 次中）： |
| `tests/test_rise_prebias.py` | 0.176（2026-12-14 使用者：PJ2 Test ID 4「Rise on 的數值錯誤，是要修正哪個軟體」「rise time 數值錯誤是什麼原因」） |
| `tests/test_rstn_vihvil.py` | 0.140 RSTn VIH／VIL、VBUS → RSTn release／reset delay（PJ2／EQ1 各自對設計），Test ID 5 報告一定有 |
| `tests/test_run_folder_name.py` | 12-09 使用者：「主資料夾名稱：Test ID sv item_日期」→ 12-10：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」「HTML 也是如此 rule」 |
| `tests/test_screenfit.py` | LCD 大小自動偵測（2026-11-30 使用者：「LCD 大小改為自動偵測」） |
| `tests/test_shared.py` | 五個工具共用、內容一模一樣的三個檔（2026-12-19 使用者：「一起把所有的lite 這面排列方式統一」「測試時間+預估完成時間」 |
| `tests/test_slave_first.py` | 輔機訊號列在前（VIN, VBUS, VSTR, BUSPG → CORE … RSTn）；「順序」仍依發生時間。 |
| `tests/test_slave_tb_pending.py` | 2026-12-08 使用者：「6104 波形怪」——Test ID 3 中途停止、程式被關，輔 6104B 停在 Ramp 的 1 s/div、Delay −1 s， |
| `tests/test_spec_compare.py` | 0.116（2026-12-10 使用者）： |
| `tests/test_summary_case_table.py` | 12-08 使用者「HTML 一頁式總結 test case result 能否簡化」→「全部 case 一張表」： |
| `tests/test_summary_wiring.py` | 0.124（2026-12-11 使用者：「接線圖也要附到 html 內」→ 問放哪裡 → 選「摘要頁表頭下方」：一打開就看得到） |
| `tests/test_testid_arb.py` | Test ID 3／5／10／11／12 ARB（arbtpl.TESTIDS）＋「沒觸發也存波形＋Auto scale」（capture 強制擷取）。 |
| `tests/test_testid_schedule.py` | 2026-12-08 使用者：「可以多一個功能加入 test id 排程嗎」「UI 給我一個可以加入 test id 的功能，晚上可以放下去跑」 |
| `tests/test_tid10_m2_nominal.py` | 2026-12-08 使用者：「Test ID 10 · 25 °C report 有些不合理」（PJ2 M.2 實機 960GB_20261208_083355） |
| `tests/test_tid10_report.py` | 2026-12-04 使用者人工報告（Test ID 10）→「照這樣方式做」「波形就要以 master＋slave 一起」「BUSPG OK」： |
| `tests/test_tid10_waveform_fix.py` | 2026-12-07 實機 Test ID 10（DUT1_20261207_103817_連續）： |
| `tests/test_tid11_off_trigger.py` | 0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」「pattern 要改」→ 選「3.3 V → OFF t → 回 3.3 V」， |
| `tests/test_tid12_rev_sync.py` | 0.137（12-16 使用者：「6104 aux out to 8208 ext，test id 已經有自動化開啟觸發功能了是嗎」→ 只有 Test ID 11 → |
| `tests/test_tid13_pwrdis.py` | 0.091（12-09 使用者：「把 pwrdis 加進來這個 UI 內，會透過 6705 ARB 去控制 pwrdis，M.2 會由主板供電」 |
| `tests/test_tid3_dual_trig.py` | 0.145（12-16 使用者：「主輔示波器都有觸發線，所有 test id 確認這個功能都能正常」「Test id 3 兩條觸發線需確認」）： |
| `tests/test_tid3_ramp_capture.py` | 2026-12-07 使用者：「Ramp 也可以等同 Test ID 10 抓圖方式，不過有 ramp up／ramp down，這也要有 VIN slew rate」 |
| `tests/test_tid4_powerseq.py` | 0.091（12-09 使用者：「Power sequence 也加入」）：Test ID 4 · Power sequence = 正常上電／下電各一次，走 Test ID 3 的 Ramp 流程 |
| `tests/test_tid4_vin_trig.py` | 0.141（12-16 使用者，Test ID 4／5；「Socpe_PS-Remote-Console 從這個 ui 去試」）： |
| `tests/test_tkfit.py` | 文字不被截斷（2026-11-28 使用者：「檢查 UI 文字是否有不完整顯示」）：FitTree 欄寬、autowrap、fig_margins。 |
| `tests/test_tooldir.py` | Autotest_tool 路徑自動尋找（scope_wave_saver.tooldir）。 |
| `tests/test_trig_vin.py` | 主觸發接線（2026-12-04）：上午改成主 C8 = VIN、輔 C1 = RSTn；中午使用者「主 CH8 改回 RSTN；Slave ch1 改回 VIN」 |
| `tests/test_trip_labels.py` | 0.136（12-15 使用者：「實際波形 BUSPG／RSTn 可以 label vin 轉態觸發電壓嗎」）： |
| `tests/test_vdiv_rw.py` | V/div、Offset 讀回 / 寫入（settings.read_vdiv / write_vdiv）＋ Auto scale 後自動讀回。 |
| `tests/test_vstr_c4.py` | 0.171（2026-12-18 使用者：「ScopeWave 的 6104B CH4 改成 VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」 |
| `tests/test_wave_filename_tag.py` | 0.099（12-10 使用者：「主輔機每個 case 波形檔名可以有 test id、test case、loop 檔名嗎？」）： |
| `tests/test_wave_grid_tries.py` | 2026-12-08 使用者：「每個 loop 測 3 次」→ 3 張並排； |
| `tests/test_wavecheck.py` | 0.109（2026-12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300ms 才能看到 uvlo pg 拉 low 波形」 |
| `tests/test_waveview.py` | 波形檢視的自動觀察區（2026-12-02 使用者：「把整個 waveform 放至整個頁面，正確觀察區域（auto scale）」） |
