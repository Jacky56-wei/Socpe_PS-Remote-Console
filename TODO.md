# 待辦清單（ScopeWaveSaver／Dual Scope with Power Supply Remote）

更新：2026-12-19（`main`，0.187）。從 README 的「待辦事項」搬出來，README 只留連結。**實機項目沒有結案**；模擬（示範模式）通過不等於實機通過。
架構圖：[系統](architecture.svg)、[模組](docs/architecture.svg)；檔案見 [DIRECTORY.md](DIRECTORY.md)。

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
| 11 | 高 | 實機：繼電器 CH3 切輔 C4（0.179） | CH3 COM 接 6104B C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO；「💡 C4 切換」吸合 3 秒；Test ID 13 開始吸合、跑完放開；其他 Test ID 量 VSTR | 未實機 |
| 12 | 高 | 實機：Test ID 7 加大找極限（0.182） | 50 mVpp 完整測試 → 一級一級加大；停下來的原因（碟的極限／設備先到頂／沒測完）寫對；每多一級約 1 分鐘 | 未實機 |
| 13 | 中 | Test ID 7 M.2 注入目標（0.181） | 100 kHz 以上 50 mVpp 是內部暫定；拿到 Dell MRD 照 MRD 改 | 等 Dell MRD |
| 14 | 高 | 實機：兩條觸發線常態接著（0.184） | 8208HD AUX OUT → 6104B EXT、6104B AUX OUT → 8208HD EXT 兩條都接著；Test ID 3／4／5／11／12 走反向，其他走正向，主輔波形對得上 | 未實機 |
| 15 | 中 | 實機：待測 SSD（0.185） | 開 ④ 自動認碟後，待測物列最右邊顯示型號／SN／FW／容量、Gen×Lane；掉碟整塊變紅、認回變綠 | 未實機 |
| 16 | 中 | 實機：Windows 畫面（0.184–0.186） | 五個工具統一後的排版、示波器通道小卡、GL840 對齊 SMART、右上狀態縮短在微軟正黑體下字沒被切 | 只在 Linux Xvfb 1920×1080 驗證過 |
| 17 | 低 | 操作手冊截圖 | `docs/make_images.py` 拍到圖 4（③ 觸發卡）會當掉（裁切座標上下顛倒，2026-12-19 發現）；圖 1 已重拍，其他圖還是較舊的畫面 | 待修 |
| 18 | 中 | 操作手冊 PCBA 量測點圖 | EQ1 精確到焊盤的位置圖（Allegro 開 `AAD2-009-MB-0B_0707_EVT.brd` 跑 `pcba_loc/dump_place.il` 讀零件／腳位座標與 net）；PJ2 標到焊盤哪一端（非 GND 那一端）。2026-12-20 用 Allegro X 25.1 開 PJ2 板檔時停住，沒讀到 | 待補 |

## 最近完成（2026-12-19，模擬驗證、未實機）

| 版本 | 項目 |
|---|---|
| 0.187 | 文件：TODO.md、DIRECTORY.md、架構圖（`docs/architecture_gen.py`）；README 架構、儀器與通道、測試、目錄清單更新 |
| 0.186 | 文字顯示不完整：右上狀態先寫在做什麼 |
| 0.185 | 待測 SSD 整塊上色、狀態字、PCIe Gen×Lane 獨立一格 |
| 0.184 | 五個工具排版統一：① 儀器 12 項、流程條＋測試時間、待測 SSD、溫度卡上移、測試中自動收合、示波器通道小卡、兩條觸發線常態接著 |
