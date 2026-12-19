# -*- coding: utf-8 -*-
"""產生 ScopeWaveSaver（Dual Scope with Power Supply Remote）架構圖（畫法同 Autotest_tool docs/architecture_gen.py）

  python docs/architecture_gen.py
    → docs/architecture.svg   模組架構（畫面 / 流程 / 儀器 / 資料、報告 / 共用）
    → architecture.svg        系統架構（中控 PC ↔ 兩台示波器、N6705、繼電器 ↔ 測試主機 ↔ DUT）

只用標準函式庫；改了分層、新增 Test ID 或模組就改這支再重跑。
"""
import os
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.o = w, h, []
        self.o.append(f'<rect width="{w}" height="{h}" fill="#f6f8fa"/>')

    def text(self, x, y, s, fs=14, col="#33414e", bold=False, anchor="middle"):
        self.o.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{fs}" '
                      f'font-weight="{"700" if bold else "400"}" fill="{col}">{escape(s)}</text>')

    def box(self, x, y, w, h, title, lines=(), fill="#ffffff", stroke="#1d2733", tcol="#1d2733", fs=15):
        self.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" '
                      f'stroke="{stroke}" stroke-width="1.6"/>')
        self.text(x + w / 2, y + 22, title, fs=fs, col=tcol, bold=True)
        for k, l in enumerate(lines):
            self.text(x + w / 2, y + 42 + k * 17, l, fs=12.5)

    def group(self, x, y, w, h, title, fill, stroke):
        self.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" '
                      f'stroke="{stroke}" stroke-width="2"/>')
        self.text(x + 16, y + 28, title, fs=19, col=stroke, bold=True, anchor="start")

    def arrow(self, x1, y1, x2, y2, label="", dash=False, col="#57606a", lx=None, ly=None, anchor="start"):
        d = ' stroke-dasharray="7,5"' if dash else ""
        self.o.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="2"{d} '
                      f'marker-end="url(#a)"/>')
        if label:
            self.text(lx if lx is not None else (x1 + x2) / 2 + 8,
                      ly if ly is not None else (y1 + y2) / 2 + 4, label, fs=12.5, col=col, anchor=anchor)

    def path(self, pts, col="#57606a", dash=False):
        d = ' stroke-dasharray="7,5"' if dash else ""
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.o.append(f'<polyline points="{p}" fill="none" stroke="{col}" stroke-width="2"{d} marker-end="url(#a)"/>')

    def save(self, path):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" font-family="Microsoft JhengHei, Noto Sans CJK TC, sans-serif">'
                '<defs><marker id="a" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto">'
                '<path d="M0,0 L10,4 L0,8 z" fill="#57606a"/></marker></defs>')
        with open(path, "w", encoding="utf-8") as f:
            f.write(head + "".join(self.o) + "</svg>\n")


def row(s, x, y, w, h, items, stroke, gap=14):
    """一排等寬的方塊：items = [(標題, [說明…])]"""
    n = len(items)
    bw = (w - gap * (n - 1)) / n
    for k, (t, l) in enumerate(items):
        s.box(x + k * (bw + gap), y, bw, h, t, l, stroke=stroke)


def module_diagram():
    s = Svg(1600, 1250)
    s.text(800, 40, "ScopeWaveSaver 模組架構：雙示波器 ＋ N6705 ARB ＋ 自動認碟", fs=26, col="#0b3d66", bold=True)
    s.text(800, 66, "主 8208HD（MASTER）＋ 輔 6104B（SLAVE）；報告版面用 Autotest_tool 的 u2core.htmlreport。"
                    "instrow／flowbar／dutinfo 五個工具同一份。", fs=14, col="#57606a")
    s.group(30, 86, 1540, 196, "畫面（Tk，1920×1080）", "#eaf2fb", "#0969da")
    row(s, 50, 126, 1500, 136, [
        ("gui.py", ["工具列 → 流程條 → 待測物列（待測 SSD）", "① 儀器 → ② Test ID／ARB → 溫度卡", "→ ③ 觸發＋擷取 → ④ 自動認碟", "示波器通道小卡、右欄實圖"]),
        ("foldui · tkfit · screenfit", ["收合、拖曳排序、分隔條、⧉ 視窗", "字不截斷、LCD 大小自動偵測"]),
        ("envcard.py", ["溫度環境卡：SU-221、GL840", "NVMe SMART（FW 讀）＋ GL840（IC 表面）"]),
        ("wiringspec · waveview", ["每個 Test ID 的接線圖", "（兩條觸發線常態接著）", "波形檢視、自動觀察區"])], "#0969da")
    s.group(30, 312, 1540, 196, "流程（背景執行緒）", "#eefbf1", "#1a7f37")
    row(s, 50, 352, 1500, 136, [
        ("capture.py", ["ARB＋兩台擷取、強制擷取", "存檔、summary.csv、TestID_結果.csv", "排程、LOOP、溫度點"]),
        ("noise7 · noise7lim", ["Test ID 7 Noise on VIN", "T3AFG 注入、FFT、加大找極限"]),
        ("hostpower · nvmecheck", ["測試主機開關機（PWR_SW）", "上電後 rescan 認碟、判定"]),
        ("autorange · settings", ["擷取後自動 Auto scale", "讀回／寫入儀器設定、主輔同步"]),
        ("cdm · vinload · pwrdisi", ["CDM 測試（Linux／Win）", "N6705 讀 VIN 電流（hold-up）", "Test ID 13 PWRDIS 電流"])], "#1a7f37")
    s.group(30, 538, 1540, 196, "儀器", "#fff5f5", "#cf222e")
    row(s, 50, 578, 1500, 136, [
        ("lecroy.py", ["8208HD／6104B 讀取：*IDN?、", "波形（WAVEDESC）、螢幕 PNG", "示範模式 SimScope"]),
        ("n6705.py", ["ARB 下載／啟動／安全中止", "示範模式 SimN6705"]),
        ("link · visa", ["一台儀器一把鎖、心跳", "USB 自動重連、依 *IDN? 找位址"]),
        ("busname · pmeas", ["通道 bus name → 示波器", "量測 P1–P24"]),
        ("nvmehost.py", ["測試主機 agent（w2agent／u2agent）", "rescan、認碟（選用）"])], "#cf222e")
    s.group(30, 764, 1540, 216, "資料、報告", "#fffbeb", "#9a6700")
    row(s, 50, 804, 1500, 156, [
        ("arbtpl · arbxlsx", ["Test ID 3／4／5／10／11／12／13", "＋ CUSTOM 自訂 ARB", "ARB ↔ Excel 匯入匯出"]),
        ("rails · railstat · sequencing", ["通道名、標稱值", "Rise／Fall time、Δt、平均", "上下電時序、slew rate"]),
        ("wavecheck · designref", ["波形完整性檢查", "PJ2／EQ1 設計對照（spec 判 WARN）"]),
        ("report · figs · composite", ["HTML 報告（u2core.htmlreport）", "每個 case 的波形圖、實圖上下接合", "不放本機檔案連結"])], "#9a6700")
    s.group(30, 1010, 1540, 216, "共用", "#f5f0ff", "#8250df")
    row(s, 50, 1050, 1500, 156, [
        ("instrow · flowbar · dutinfo", ["五個工具同一份（tests 比對雜湊）", "① 儀器 12 項｜流程條、測試時間、", "測試中收合、字放不下｜待測 SSD"]),
        ("tooldir · naming · mplfont", ["找 Autotest_tool 路徑", "資料夾、報告檔名", "matplotlib 中文字型"]),
        ("Autotest_tool u2core", ["htmlreport、arbmodule、vinsv、usbrelay", "pclink、osswitch、timesync、envphoto", "chamberpanel（SU-221）、health"])], "#8250df")
    s.arrow(800, 282, 800, 310, "畫面叫流程", col="#1a7f37")
    s.arrow(800, 508, 800, 536, "流程叫儀器", col="#cf222e")
    s.arrow(800, 734, 800, 762, "擷取資料 → 整理、報告", col="#9a6700")
    s.arrow(800, 980, 800, 1008, "共用元件", col="#8250df")
    s.save(os.path.join(HERE, "architecture.svg"))


def system_diagram():
    s = Svg(1600, 760)
    s.text(800, 40, "ScopeWaveSaver 系統架構：中控 PC ↔ 兩台示波器、N6705、繼電器 ↔ 測試主機 ↔ DUT", fs=26, col="#0b3d66", bold=True)
    s.text(800, 66, "一台 Windows 中控 PC 跑 run.bat（同一層要有 Autotest_tool）；儀器走 USB-VISA／LAN；測試主機走 u2core.pclink（ETH／USB 序列）。",
           fs=14, col="#57606a")
    s.group(30, 90, 520, 610, "中控 PC（Windows）", "#eaf2fb", "#0969da")
    s.box(60, 140, 460, 120, "ScopeWaveSaver（run_gui.py）", ["兩台擷取、ARB、自動認碟、HTML 報告", "示範模式：模擬示波器＋N6705＋測試主機"])
    s.box(60, 280, 460, 120, "Autotest_tool u2core", ["htmlreport（報告版面）、arbmodule、vinsv", "pclink、osswitch、usbrelay、chamberpanel"])
    s.box(60, 420, 460, 120, "u2core.pclink · nvmehost", ["測試主機連線（ETH／USB 序列）", "rescan、認碟（型號／SN／FW／Gen×Lane）"])
    s.box(60, 560, 460, 110, "SU-221 溫箱 · GL840（COM／LAN）", ["溫度點；GL840 貼 IC 表面", "跟 SMART（FW 讀）對照"])
    s.group(620, 90, 450, 610, "儀器、繼電器", "#fff5f5", "#cf222e")
    s.box(650, 140, 390, 110, "主 WaveRunner 8208HD", ["C1–C7 rail、C8 RSTn（主觸發）", "AUX OUT ⇄ 6104B EXT：兩條觸發線常態接著", "（Test ID 3／4／5／11／12 反向：6104B → 8208HD）"], stroke="#cf222e")
    s.box(650, 266, 390, 110, "輔 HDO6104B", ["C1 VIN、C2 VBUS、C3 BUSPG", "C4 VSTR（Test ID 13 換 PWRDIS）"], stroke="#cf222e")
    s.box(650, 392, 390, 96, "N6705", ["ARB 輸出 DUT VIN（預設 CH3）"], stroke="#cf222e")
    s.box(650, 504, 390, 76, "T3AFG（Test ID 7）", ["VIN 雜訊注入"], stroke="#cf222e")
    s.box(650, 596, 390, 90, "USB 繼電器（4 路）", ["CH1 PS_ON#（只給 SPOR）、CH2 AC ripple", "CH3 輔 C4 VSTR／PWRDIS、CH4 PWR_SW"], stroke="#cf222e")
    s.group(1140, 90, 430, 610, "測試主機與 DUT", "#eefbf1", "#1a7f37")
    s.box(1170, 140, 370, 120, "測試主機（Linux／Win11）", ["u2agent／w2agent", "PWR_SW 正常開關機", "CDM、rescan"], stroke="#1a7f37")
    s.box(1170, 300, 370, 140, "U.2／M.2 SSD（DUT）", ["VIN 由 N6705 ARB 供電", "rail、RSTn、BUSPG、VSTR 探棒", "M.2 PJ2 MP5519／U.2 EQ1 SGM41664"], stroke="#1a7f37")
    s.arrow(520, 320, 648, 320, "USB-VISA／LAN", col="#cf222e", lx=530, ly=310)
    s.path([(1040, 195), (1100, 195), (1100, 340), (1168, 340)], col="#cf222e", dash=True)
    s.path([(1040, 320), (1085, 320), (1085, 370), (1168, 370)], col="#cf222e", dash=True)
    s.text(1100, 395, "探棒", fs=12.5, col="#cf222e")
    s.path([(1040, 440), (1120, 440), (1120, 410), (1168, 410)], col="#cf222e")
    s.text(1134, 456, "VIN", fs=12.5, col="#cf222e")
    s.path([(1040, 640), (1555, 640), (1555, 230), (1542, 230)], col="#cf222e")
    s.text(1300, 634, "PWR_SW／PS_ON#（主機）", fs=12.5, col="#cf222e")
    s.path([(520, 480), (585, 480), (585, 725), (1585, 725), (1585, 170), (1542, 170)], col="#1a7f37")
    s.text(1000, 719, "pclink：ETH（u2agent／w2agent）或 USB 序列", fs=12.5, col="#1a7f37")
    s.save(os.path.join(ROOT, "architecture.svg"))


if __name__ == "__main__":
    module_diagram()
    system_diagram()
    print("已產生 docs/architecture.svg、architecture.svg")
