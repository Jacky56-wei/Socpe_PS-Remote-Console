# -*- coding: utf-8 -*-
"""溫度環境卡（所有 Test ID 共用；0.184 起放在 ② Test ID 按鈕下面、參數上面，同四個 Lite；0.143–0.183 是左邊最下面的 ⑤）

0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」
「Abnormal vin with 4 corner」「GL840 開 10ch 就可以」「要能輸入溫度通道名」「Smart 溫度可以參 all in test 可開多組 smart」）。
0.174（12-18 使用者：「可跟 plp+misc io ui 一樣」「多一個channel name」「跟plp-misc IO 同步」）：排版與操作同
PLP-MISC-IO-Lite 0.7.2（plp_misc_lite/envbar.py：三張卡片＋GL840「通道…」對話框）；本工具多一張 NVMe SMART 溫度卡（Lite 沒有）。

  ┌ ☐ 🌡 啟動溫箱環溫測試 [人工設溫] ───────────────┐（橘底橘框，0.183）┌ 溫箱 SU-221 [未連線] ─── PV …┐┌ 溫度記錄 GL840 [已連線] ── 另 N 路┐
  │ 溫度點 [25] °C  到溫 ± [1.0] °C，維持 [60] 秒  ☐ 啟動溫箱環溫測試   ││ COM [ ][連線] │ 手動設溫 [25] °C [設溫][待機][進階…] ││ [中斷][通道…] PLP_CAP 28.0 °C …  │
  └─────────────────────────────────────────┘└────────────────────────┘└─────────────────────┘
  ┌ NVMe SMART 溫度 [每個 case 記錄] ───────────────────────────────────── AEN／Warn 一起記┐
  │ [通道…] 綜合 38 °C  SoC 45 °C  NAND CH0 40 °C …                                                          │
  └─────────────────────────────────────────────────────────────┘

  · 啟動溫箱環溫測試：勾 → 每個溫度點 SU-221 設溫、到溫才跑；沒勾 → 溫箱不動，溫度點有多個時每個溫度開始前跳確認窗（人工設溫，
    同 Lite／All in Test）；單一溫度 → 只跑一輪
  · GL840 通道（記錄哪幾路／名稱／熱電偶）跟 PLP-MISC-IO-Lite、All in Test PLP 健康度同一份（shared.json plp_health.temps，20 ch）；
    0.173 以前本工具另存的 scope.gl840_ch 第一次用時搬過去
  · NVMe SMART 溫度（scope.smart_temp_ch）：每個 case 認碟時讀；AEN／Warn 一起記

溫箱 COM／到溫範圍跟 All in Test 同一份（u2core.chamberpanel）；GL840 位址同 All in Test「溫度記錄器」（plp_health.temp_addr，USB）。
每個 case：prepare()（開始時、主執行緒）定好要記哪些 → snapshot()（擷取執行緒）讀溫箱 PV／SV、GL840 勾選通道。
"""
from __future__ import annotations

import json
import re
import threading
import time
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

CHAM_KEY = "scope"                 # 「啟動溫箱環溫測試」勾選（u2core.chamberpanel.on_var；所有 Test ID 共用一個）
TEMPS_DEF = "25"                   # 0.174：同 Lite（4 corner 0/25/38/50 勾啟動溫箱環溫測試時再填；沒勾＋多個溫度 = 每點人工設溫）
TEMPS_OLD_DEF = "0/25/38/50"       # 0.143–0.173 的預設（12-16 4 corner）
CK_NAME = "啟動溫箱環溫測試"       # 勾選的名稱（訊息裡用；畫面上的字 = All in Test chamberpanel.CK_TEXT「🌡 啟動溫箱環溫測試」）
CK_PT, CK_BOX = 15, 18            # 0.183：勾選字 15 pt 粗體、勾選框 18 px（同 PLP-MISC-IO-Lite 0.7.3；顏色用 All in Test chamberpanel.BAR_*）
GL840_N = 20                       # 0.174：跟 Lite／All in Test 同一份 20 ch（12-16「10ch 就可以」→ 預設只勾前 5 路，要幾路勾幾路）
GL_KEY = ("plp_health", "plp_health.temps")       # Lite／All in Test PLP 健康度的 GL840 通道設定
GL_OLD_KEY = ("scope", "gl840_ch")                # 0.143–0.173 本工具另存的 10 ch
SM_KEY = ("scope", "smart_temp_ch")
POLL_S = 5.0                       # GL840 讀值（卡片小方塊、通道視窗「目前 °C」）每幾秒一次
VENDOR_ROWS = range(9, 18)         # SMART SoC／NAND CH0～7 列（同 All in Test analysis.VENDOR_ROWS）
T_RANGE = (-60.0, 150.0)           # 溫度點範圍（同 Lite plpenv.parse）

# 卡片樣式（同 PLP-MISC-IO-Lite envbar）
W, LINE, HEAD, INK, MUT, CHIP = "#FFFFFF", "#C9D3DD", "#0B78B0", "#1F2328", "#57606A", "#F3F5F7"
PILL = {"ok": ("#DAFBE1", "#116329"), "warn": ("#FFF8C5", "#7A4F00"), "bad": ("#FFEBE9", "#B4141F"), "off": ("#EAEEF2", "#57606A")}
GL_NOTE = ("名稱只存在本工具，GL840 機台上的名稱不會變；熱電偶類型也要在機台上設成一樣。\n"
           "跟 PLP-MISC-IO-Lite、All in Test PLP 健康度同一份設定；summary.csv「GL840 名稱 °C」欄、報告「環境溫度」表用這份名稱。")
SM_NOTE = ("每個 case 認碟時讀（同 All in Test ③ 功耗）；感測器碟機沒回報（0）→ 空白。\n"
           "* SoC／NAND 是 SSSTC FW 廠商溫度（Admin 0xF2），量別家碟請取消；Win11 測試主機不送。")
AEN_TIP = ("AEN／Warn：每個 case 認碟時一起記 SMART critical warning、Media errors、Error log、警告／臨界溫度時間、WCTEMP／CCTEMP、"
           "AEN（kernel log「async event」）；AEN 或 SMART 綜合溫度 ≥ WCTEMP → 報告 WARN（只記錄、不判 FAIL）。要 ④ 自動認碟有開")
ASK_TXT = "請把溫箱設到 {t:g} °C，等溫度穩定後按「確定」繼續"     # 同 Lite plpenv.temp_flow
ASK_HINT = "（只在目前溫度跑一輪：按「取消」，把「溫度點」改成一個溫度）"


def parse_temps(txt):
    """「0/25/38/50」「0, 25」→ [0.0, 25.0, …]；讀不到的略過"""
    out = []
    for x in str(txt or "").replace("，", ",").replace("、", ",").replace("°C", "").replace("/", ",").split(","):
        try:
            out.append(float(x.strip()))
        except ValueError:
            continue
    return out


def check_temps(txt):
    """溫度點文字 → (溫度點, 錯誤)：有寫錯的字、超出 -60～150 °C → 錯誤字串（同 Lite plpenv.parse）"""
    toks = [x for x in re.split(r"[/,，、\s]+", str(txt or "").replace("°C", "").strip()) if x]
    try:
        v = [float(x) for x in toks]
    except ValueError:
        return [], "溫度點寫錯（例 25 或 0/25/38/50，用 / 分隔）"
    if any(not T_RANGE[0] <= x <= T_RANGE[1] for x in v):
        return v, f"溫度點要在 {T_RANGE[0]:g}～{T_RANGE[1]:g} °C 之間"
    return v, ""


def env_text(e):
    """snapshot() 結果 → log 一行：「溫箱 PV 25.1 °C（SV 25）；GL840 PLP_CAP 27.3、Controller 30.1 °C」"""
    e = e or {}
    out = []
    if e.get("cham_pv") is not None or e.get("cham_sv") is not None:
        sv = e.get("cham_sv")
        out.append(f"溫箱 PV {e.get('cham_pv')} °C" + (f"（SV {sv:g}）" if isinstance(sv, (int, float)) else ""))
    g = e.get("gl840") or {}
    if g:
        out.append("GL840 " + "、".join(f"{k} {'—' if v is None else f'{v:.1f}'}" for k, v in g.items()) + " °C")
    return "；".join(out)


def merge_rows(saved, defaults):
    """存檔的通道設定（JSON 字串或 list）＋預設 [(名稱, 熱電偶, 上限, 勾)] → [{en, name, tc}]（數量照預設）"""
    if isinstance(saved, str):
        try:
            saved = json.loads(saved) if saved.strip() else None
        except ValueError:
            saved = None
    base = [{"en": bool(e), "name": n, "tc": t} for n, t, _l, e in defaults]
    saved = saved if isinstance(saved, list) else []
    return [dict(b, **{k: x[k] for k in b if isinstance(x, dict) and k in x})
            for b, x in zip(base, saved + [{}] * len(base))]


def dup_names(rows, labels=None):
    """勾選的通道裡名稱重複的（同名在報告分不出來）"""
    names = [str(r.get("name") or "").strip() or (labels[i] if labels and i < len(labels) else f"CH{i + 1}")
             for i, r in enumerate(rows) if r.get("en")]
    return sorted({n for n in names if names.count(n) > 1})


class Card(tk.Frame):
    """一張卡片：左邊細條、標題＋狀態標籤＋右邊小字、下面一列操作（同 PLP-MISC-IO-Lite envbar.Card）。
    bg／edge／bar 可換顏色（0.183 溫度條件卡 = All in Test 溫箱列的橘底、橘框）；title 空白 → 不放標題字（換成別的元件放 head）"""

    def __init__(self, master, font, title, bg=W, edge=LINE, bar=HEAD):
        super().__init__(master, bg=bg, highlightthickness=1 if edge == LINE else 2, highlightbackground=edge)
        self.font, self.bg = font, bg
        tk.Frame(self, bg=bar, width=4).pack(side="left", fill="y")
        box = tk.Frame(self, bg=bg)
        box.pack(side="left", fill="both", expand=True, padx=10, pady=5)
        h = self.head = tk.Frame(box, bg=bg)
        h.pack(fill="x")
        self.title = None
        if title:
            self.title = tk.Label(h, text=title, bg=bg, fg=INK, font=(font, 11, "bold"))
            self.title.pack(side="left")
        self.pill = tk.Label(h, font=(font, 9, "bold"), padx=8)
        self.pill.pack(side="left", padx=(8, 0))
        self.right = tk.Label(h, bg=bg, fg=MUT, font=(font, 10))
        self.right.pack(side="right")
        self.body = tk.Frame(box, bg=bg)
        self.body.pack(fill="x", pady=(4, 0))
        self._st = None

    def state(self, kind, text, right=""):
        if (kind, text, right) == self._st:
            return
        self._st = (kind, text, right)
        bg, fg = PILL[kind]
        self.pill.configure(text=text, bg=bg, fg=fg)
        self.right.configure(text=right)

    def text(self, s, master=None, **pk):
        w = tk.Label(master or self.body, text=s, bg=self.bg if master is None else W, fg=MUT, font=(self.font, 10))
        w.pack(**{"side": "left", "padx": (0, 4), **pk})
        return w

    def entry(self, var, width, master=None, gap=0):
        w = ttk.Entry(master or self.body, textvariable=var, width=width, justify="center")
        w.pack(side="left", padx=(0, 4 + gap))
        return w


class Chips(tk.Frame):
    """一排「名稱 °C」小方塊；放不下的不切一半，卡片右上改寫「另 N 路」（同 Lite 0.7.2）"""

    def __init__(self, master, font, n=4, cell=0):
        """cell > 0：每個小方塊固定寬（px）→ 上下兩排同一欄對齊（0.184 SMART／GL840 兩排，12-19「上下溫度可以 ALIGN 位置嗎」）"""
        super().__init__(master, bg=W)
        self.items, self._shown, self.more, self.cell = [], None, "", cell
        for _i in range(n):
            f = tk.Frame(self, bg=CHIP, width=cell or 1, height=26)
            if cell:
                f.pack_propagate(False)
            nm = tk.Label(f, bg=CHIP, fg=MUT, font=(font, 9))
            nm.pack(side="left", padx=(6, 3))
            x = tk.Label(f, bg=CHIP, fg=INK, font=(font, 11, "bold"))
            (x.pack(side="right", padx=(0, 6)) if cell else x.pack(side="left", padx=(0, 6)))
            self.items.append((f, nm, x))

    def show(self, v, fmt="{:.1f} °C"):
        """v = [(名稱, °C)] → 照順序放得下的才放 → 「另 N 路」或 """""
        room = self.winfo_width()
        key = (tuple(v), room)
        if key == self._shown:
            return self.more
        self._shown = key
        used, n = 0, 0
        for i, (f, nm, x) in enumerate(self.items):
            f.pack_forget()
            if i < len(v) and n == i:                    # 放得下才放，不要切掉一半
                nm.configure(text=v[i][0])
                x.configure(text=fmt.format(v[i][1]))
                f.update_idletasks()
                used += (self.cell or f.winfo_reqwidth()) + 6
                if used <= room or not i:
                    f.pack(side="left", padx=(0, 6))
                    n += 1
        self.more = f"另 {len(v) - n} 路" if len(v) > n else ""
        return self.more

    def shown(self):
        return [nm.cget("text") for f, nm, _x in self.items if f.winfo_manager()]


class ChannelDlg(tk.Toplevel):
    """通道設定：要不要記錄、名稱、熱電偶類型、目前 °C（同 PLP-MISC-IO-Lite 0.7.2 envbar.ChannelDlg；
    NVMe SMART 溫度用同一個，沒有熱電偶欄、CH 改感測器名稱）。按「儲存」才寫回；名稱重複不給存"""

    def __init__(self, master, font, title, rows, now, on_save, labels=None, tc=True, note=""):
        super().__init__(master, bg=W)
        from u2core import health as H
        self.v, self.cur, self.on_save, self.labels = [], [], on_save, list(labels or [])
        self.title(title)
        self.transient(master.winfo_toplevel())
        self.bind("<Escape>", lambda _e: self.destroy())
        tk.Label(self, text="勾選要記錄的通道，名稱直接改", bg=W, fg=INK, font=(font, 12, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        self.lb_note = tk.Label(self, text=note, bg=W, fg=MUT, font=(font, 10), justify="left")
        self.lb_note.pack(anchor="w", padx=16, pady=(0, 8))
        bar = tk.Frame(self, bg=W)
        bar.pack(side="bottom", fill="x", padx=16, pady=12)
        self.msg = tk.Label(bar, bg=W, fg="#B4141F", font=(font, 10))
        self.msg.pack(side="left")
        self.b_ok = ttk.Button(bar, text="儲存", style="Start.TButton", command=self.save)
        self.b_ok.pack(side="right")
        self.b_cancel = ttk.Button(bar, text="取消", command=self.destroy)
        self.b_cancel.pack(side="right", padx=8)
        g = tk.Frame(self, bg=W)
        g.pack(fill="both", expand=True, padx=16)
        self.grid_box = g
        n = (len(rows) + 1) // 2
        heads = ("量", "CH", "名稱", "熱電偶", "目前 °C") if tc else ("量", "感測器", "名稱", "", "目前 °C")
        for h in (0, 1):
            for j, t in enumerate(heads):
                if t:
                    tk.Label(g, text=t, bg=W, fg=HEAD, font=(font, 10, "bold")).grid(row=0, column=h * 6 + j, sticky="w", padx=4)
        g.columnconfigure(5, minsize=28)
        for i, r in enumerate(rows):
            v = {"en": tk.BooleanVar(self, bool(r.get("en"))), "name": tk.StringVar(self, str(r.get("name") or "")),
                 "tc": tk.StringVar(self, str(r.get("tc") or "K"))}
            self.v.append(v)
            y, x = i % n + 1, i // n * 6
            ttk.Checkbutton(g, variable=v["en"]).grid(row=y, column=x, padx=4, pady=2)
            tk.Label(g, text=self._lab(i), bg=W, fg=INK, font=(font, 10)).grid(row=y, column=x + 1, sticky="w", padx=4)
            e = ttk.Entry(g, textvariable=v["name"], width=18)
            e.grid(row=y, column=x + 2, padx=4)
            if tc:
                ttk.Combobox(g, textvariable=v["tc"], values=H.TC_TYPES, width=3, state="readonly").grid(row=y, column=x + 3, padx=4)
            c = tk.Label(g, text="—", bg=W, fg=MUT, font=(font, 10), width=7, anchor="e")
            c.grid(row=y, column=x + 4, padx=4)
            self.cur.append(c)
            if not i:
                e.focus_set()
        self.show(now)
        self.update_idletasks()
        t = master.winfo_toplevel()
        self.geometry(f"+{t.winfo_rootx() + max(0, (t.winfo_width() - self.winfo_reqwidth()) // 2)}"
                      f"+{t.winfo_rooty() + max(0, (t.winfo_height() - self.winfo_reqheight()) // 3)}")

    def _lab(self, i):
        return self.labels[i] if i < len(self.labels) else f"CH{i + 1}"

    def show(self, now):
        """目前 °C（開著時 GL840 每 5 秒、SMART 每次認碟更新）"""
        try:
            for i, c in enumerate(self.cur):
                x = now[i] if now and i < len(now) else None
                c.configure(text="—" if x is None else f"{x:.1f}")
        except tk.TclError:
            pass

    def rows(self):
        return [{k: (x.get().strip() if k == "name" else x.get()) for k, x in v.items()} for v in self.v]

    def save(self):
        rows = self.rows()
        dup = dup_names(rows, self.labels)
        if dup:                                          # 同名的溫度在 summary／報告裡會分不出來
            return self.msg.configure(text="名稱重複：" + "、".join(dup))
        self.on_save(rows)
        self.destroy()
        return None


class EnvCard:
    """溫度卡內容（app = WaveSaverUI；parent = ② 裡的 env_box）"""

    def __init__(self, app, parent):
        from u2core import chamberpanel as CP
        from u2core import health as H
        self.app, self.CP, self.H = app, CP, H
        self.S = app._chamS()
        self.dev = None                                  # GL840（health.GL840）；None = 沒連
        self._lock = threading.Lock()                    # GL840 一問一答（畫面輪詢與擷取執行緒共用）
        self._busy = False
        self._gl_busy, self._gl_err, self._gl_note = False, "", ""
        self._plan = {"cham": None, "gl840": []}         # prepare() 定：這一輪要記的
        self._last_vals = []
        self._sm_vals = []                               # 最近一次認碟的 SMART 各組溫度（nvmehost.SMART_T_KEYS 順序）
        self._cham_last = None                           # (PV, SV)：頂列「目前溫箱溫度」（背景每 5 s 讀）
        self._smart_last = None                          # SMART 綜合溫度（最近一次認碟）
        self._live_n, self._live_busy = 0, False
        self.dlg = {}                                    # 開著的通道視窗 {"gl"／"sm": ChannelDlg}
        self.v_gl_st = tk.StringVar(app, value="未連線")   # GL840 狀態文字（log／測試用；畫面看卡片標籤）
        self._migrate_gl()
        self.busy = lambda: bool(app._temp_active or (app.cap is not None and app.cap.running))   # noqa: E731
        F = app.fam
        box = tk.Frame(parent, bg=W)
        box.pack(fill="x", pady=(2, 0))
        self.box = self.cham_bar = self.tables = box     # 舊名（0.143 測試／輪詢判斷用）
        # 0.183（12-19 使用者貼 PLP-MISC-IO-Lite 0.7.3 的溫度條件卡：「改為這樣」）：第一張卡 = All in Test 溫箱列的橘底橘框，
        #   標題「溫度條件」換成大字勾選「🌡 啟動溫箱環溫測試」＋狀態標籤，下一列溫度點／到溫／維持
        a, b, c = self.cards = [Card(box, F, "", CP.BAR_BG, CP.BAR_BD, CP.BAR_BD), Card(box, F, "溫箱 SU-221"),
                                Card(box, F, "溫度記錄 GL840")]
        for i, (x, w) in enumerate(zip(self.cards, (0, 0, 1))):
            x.grid(row=0, column=i, sticky="nsew", padx=(0, 0 if i == 2 else 8))
            box.columnconfigure(i, weight=w)
        # ---- 溫度條件（同 Lite）
        a.text("溫度點")
        self.v_temps = app._sv("cham_temps", TEMPS_DEF)
        self.ent_temps = a.entry(self.v_temps, 14)
        a.text("°C", padx=(0, 16))
        a.text("到溫 ±")
        self.ent_tol = a.entry(CP.tol_var(self.S), 4)
        a.text("°C，維持")
        self.ent_hold = a.entry(CP.hold_var(self.S), 4)
        a.text("秒")
        self.v_on = CP.on_var(self.S, CHAM_KEY)
        # 0.178（12-18「改成 All in Test 的「🌡 啟動溫箱環溫測試」，放大一點」）→ 0.183 同 Lite 0.7.3：放在卡片標題位置，
        #   字用 All in Test 同一個（chamberpanel.CK_TEXT）、橘色粗體 15 pt、勾選框 18 px
        st = ttk.Style(app)
        st.configure("EnvCk.TCheckbutton", background=CP.BAR_BG, foreground=CP.BAR_FG, font=(F, CK_PT, "bold"), indicatorsize=CK_BOX)
        st.map("EnvCk.TCheckbutton", background=[("active", CP.BAR_BG)], foreground=[("active", CP.BAR_FG), ("disabled", MUT)])
        self.ck = ttk.Checkbutton(a.head, text=CP.CK_TEXT, variable=self.v_on, onvalue="1", offvalue="0", style="EnvCk.TCheckbutton",
                                  command=self.refresh)  # 0.184：勾了馬上出現 SU-221／GL840，不等下一次輪詢
        self.ck.pack(side="left", before=a.pill)
        self.on = tk.BooleanVar(app, value=self.v_on.get() == "1")      # 舊介面（0.143 AutoBar.on）：兩邊同步

        def _b2s(*_a):
            s = "1" if self.on.get() else "0"
            if self.v_on.get() != s:
                self.v_on.set(s)

        def _s2b(*_a):
            on = self.v_on.get() == "1"
            if self.on.get() != on:
                self.on.set(on)
        self.on.trace_add("write", _b2s)
        self.v_on.trace_add("write", _s2b)
        self.auto = SimpleNamespace(on=self.on, ck=self.ck)
        app.Tip(self.ent_temps, "所有 Test ID 共用。多個溫度用 / 分隔，例 0/25/38/50（4 corner）")
        app.Tip(self.ck, "勾選：每個溫度點 SU-221 自動設溫，到溫（± 範圍維持 N 秒）才跑勾選的 case；每個溫度一個資料夾、一份報告。\n"
                         "沒勾：溫箱不動；有多個溫度點時，每個溫度開始前跳確認窗，由人工設溫。只有一個溫度 → 只跑一輪。\n"
                         "按「▶ 排程開始」：每個溫度跑完整個排程再換下一個溫度。全部跑完溫箱轉待機。")
        # ---- 溫箱 SU-221：All in Test CtlBar 的元件重新排位（功能不變，同 Lite）
        self.ctl = k = CP.CtlBar(b.body, self.S, busy=self.busy)
        k.pack(side="left")
        ttk.Style(app).configure("EnvW.TFrame", background=W)
        k.configure(style="EnvW.TFrame")
        for w in k.winfo_children():
            w.pack_forget()
        b.text("COM", k)
        k.e_com.pack(side="left", padx=(0, 6))
        k.b_conn.pack(side="left", padx=(0, 14))
        tk.Frame(k, bg=LINE, width=1, height=24).pack(side="left", padx=(0, 14))
        b.text("手動設溫", k)
        k.e_sv.pack(side="left", padx=(0, 4))
        b.text("°C", k, padx=(0, 6))
        k.b_run.configure(text="設溫", width=6)
        for w in (k.b_run, k.b_stby, k.b_tool):
            w.pack(side="left", padx=(0, 6))
        k.b_tool.configure(text="進階…", width=7)
        for w in (k.e_com, k.e_sv, k.b_conn, k.b_run, k.b_stby, k.b_tool):
            w.lift()
        # ---- 溫度記錄 GL840（同 Lite 0.7.2：連線／中斷、通道…、小方塊）
        self.btn_gl = ttk.Button(c.body, text="連線", width=6, command=self.toggle)
        self.btn_gl.pack(side="left", padx=(0, 6))
        self.btn_names = ttk.Button(c.body, text="通道…", width=7, command=self.open_gl_names)
        self.btn_names.pack(side="left", padx=(0, 12))
        self.btn_drv = ttk.Button(c.body, text="安裝 USB 驅動", command=self.install_driver)   # 連線失敗才出現
        self.chips = Chips(c.body, F, n=4)
        self.chips.pack(side="left", fill="x", expand=True)
        app.Tip(self.btn_gl, "GRAPHTEC GL840（USB；位址同 All in Test「溫度記錄器」）。示範模式 = 模擬讀值。\n"
                             "連著時每 5 秒讀一次；每個 case 擷取完讀一次寫進 summary.csv、報告")
        app.Tip(self.btn_names, "改 GL840 的通道名稱、要記錄哪幾路、熱電偶類型（跟 PLP-MISC-IO-Lite 同一份）")
        app.Tip(self.btn_drv, "同 All in Test「安裝 USB 驅動」（u2core.usbdriver）：GL840 走 USB 要 libusbK 驅動\n"
                              "・已是 libusbK → 免裝\n・接著但還是原廠驅動 → 換成 libusbK（不是系統管理員會跳一次 UAC）\n"
                              "・沒偵測到 → 接 USB、機台切 USB 模式\n裝好再按「連線」")
        # ---- NVMe SMART 溫度（本工具多的；樣式同上面三張）
        d = self.card_sm = Card(box, F, "NVMe SMART 溫度（FW 讀）")   # 0.184（12-19「SMART 是 FW 讀溫度，GL840 是貼於 IC 表面讀溫度」）
        d.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        # 0.184（12-19「上下溫度可以 ALIGN 位置嗎」）：SMART、GL840 兩排左邊同寬、小方塊固定寬 → 同一欄上下對齊
        from tkinter import font as tkfont
        lw = max(tkfont.Font(root=app, family=F, size=10, weight="bold").measure("GL840（IC 表面）") + 12, 96)
        cell = max(tkfont.Font(root=app, family=F, size=9).measure("SSD 溫度 (SMART)") + tkfont.Font(root=app, family=F, size=11, weight="bold").measure("100.0 °C") + 24, 150)
        left = tk.Frame(d.body, bg=W, width=lw)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.btn_sm = ttk.Button(left, text="通道…", width=7, command=self.open_sm_names)
        self.btn_sm.pack(side="left")
        left.configure(height=max(self.btn_sm.winfo_reqheight(), 34))   # 按鈕整顆看得到（不切高度）
        self.chips_sm = Chips(d.body, F, n=12, cell=cell)
        self.chips_sm.pack(side="left", fill="x", expand=True)
        app.Tip(self.btn_sm, "要記哪幾組 SMART 溫度、名稱（綜合＋Temperature Sensor 1～8＋* SSSTC 廠商 SoC／NAND CH0～7）")
        # 0.184（12-19 使用者：「底下可以再多一排 GL840 EACH 溫度，這樣可即時看差異」）：SMART 下面一排 GL840 每一路（勾了「量」的通道），
        #   跟上面的 SMART 對著看；GL840 沒連 → 一行灰字提示
        r2 = self.row_gl2 = tk.Frame(d.body.master, bg=W)
        r2.pack(fill="x", pady=(4, 0))
        lab = tk.Frame(r2, bg=W, width=lw, height=26)    # 跟上一排左邊同寬
        lab.pack(side="left")
        lab.pack_propagate(False)
        tk.Label(lab, text="GL840（IC 表面）", bg=W, fg=HEAD, font=(F, 10, "bold"), anchor="w").pack(fill="both", expand=True)
        self.lb_gl2_more = tk.Label(r2, bg=W, fg=MUT, font=(F, 10))
        self.lb_gl2_more.pack(side="right")
        self.chips_gl2 = Chips(r2, F, n=20, cell=cell)
        self.chips_gl2.pack(side="left", fill="x", expand=True)
        self.lb_gl2_off = tk.Label(r2, text="GL840 沒連線：勾「🌡 啟動溫箱環溫測試」後在溫度記錄 GL840 卡按「連線」", bg=W, fg=MUT, font=(F, 10))
        app.Tip(lab, "GL840 熱電偶貼在 IC 表面量的溫度（每一路即時讀值；勾了「量」的通道，名稱在 GL840 卡「通道…」改）。\n"
                     "上一排 SMART 是 SSD 韌體自己讀的溫度（感測器在晶片裡）；兩排對著看溫差")
        for w in (d.title, d.pill, d.right):
            app.Tip(w, AEN_TIP)
        self.lb_aen = d.right
        app.after(1500, self._poll)
        app.after(300, self._tick)

    # ------------------------------------------------------------------ 溫箱／溫度點
    def temps(self):
        return parse_temps(self.v_temps.get())

    def chamber(self):
        """勾「啟動溫箱環溫測試」且溫箱連著 → EspecChamber；否則 None"""
        try:
            return self.CP.get(self.S) if self.CP.enabled(self.S, CHAM_KEY) else None
        except Exception:  # noqa: BLE001
            return None

    def _ch(self):
        try:
            return self.CP.get(self.S)
        except Exception:  # noqa: BLE001
            return None

    def plan(self, demo=False):
        """按開始 → (模式, 溫箱, 溫度點, 不能開始的原因)（同 Lite plpenv.begin／temp_flow）：
        "auto"   勾啟動溫箱環溫測試且溫箱連著 → 每個溫度點設溫、到溫才跑
        "manual" 沒勾（示範模式：勾了但沒連也算）、溫度點 ≥ 2 → 每個溫度開始前跳確認窗（示範模式不跳）
        None     只有一個溫度 → 只跑一輪
        實機：勾了但溫箱沒連、或溫箱是模擬連線（COM 空白）→ 不能開始"""
        txt = self.v_temps.get()
        temps, err = check_temps(txt)
        on, ch = self.v_on.get() == "1", self._ch()
        if err:
            return None, None, temps, f"溫度點填錯：{err}"
        if on and not demo:
            if ch is None:
                return None, None, temps, "已勾「啟動溫箱環溫測試」，但溫箱 SU-221 沒有連線 → 先按「連線」，或取消勾選"
            if getattr(ch, "simulate", False):
                return None, None, temps, "溫箱是模擬連線（COM 空白），實機測試不能用。請填 COM 後重新連線"
        if on and ch is not None:
            if not temps:
                return None, None, temps, "溫度點空白（例 25 或 0/25/38/50）"
            return "auto", ch, temps, ""
        if len(temps) > 1:
            return "manual", None, temps, ""
        return None, None, temps, ""

    def cham_state(self):
        """→ (狀態, 說明)：off（沒勾、一個溫度）／manual（沒勾、多個溫度 → 每點人工設溫）／wait（勾了但溫箱沒連）／ready（勾了且連著）"""
        on, ch, ts = self.v_on.get() == "1", self._ch(), self.temps()
        tt = " → ".join(f"{t:g}" for t in ts) + " °C" if ts else "（溫度點空白）"
        if not on:
            if len(ts) > 1:
                return "manual", f"人工設溫：溫箱不動，每個溫度（{tt}）開始前跳確認窗"
            return "off", "人工設溫：溫箱不動，只在目前溫度跑一輪"
        if ch is None:
            return "wait", "⚠ 已勾「啟動溫箱環溫測試」但溫箱 SU-221 還沒連線 → 按「連線」（COM 空白 = 模擬，實機不能用）"
        tol, hold = self.tol_hold()
        return "ready", (f"✓ 啟動溫箱環溫測試：{tt}，每個溫度設溫、到溫（±{tol:g} °C 維持 {hold:g} s）才跑；全部跑完溫箱轉待機")

    def _live_read(self):
        """背景：溫箱連著 → 讀 PV／SV（溫箱驅動有鎖，跟控制列／等到溫的讀值不打架）"""
        try:
            ch = self._ch()
            if ch is None:
                self._cham_last = None
                return
            pv, sv = ch.read_temp()
            self._cham_last = (pv, sv)
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._live_busy = False

    def live_text(self, k=None):
        """頂列標籤文字（12-16 使用者：「測試過程多一個目前溫箱溫度/SMART溫度」）：
        「🌡 環溫測試 0/25/38/50 °C｜溫箱 25.1 °C（設 25）｜SMART 41 °C」；人工設溫多個溫度 →「🌡 人工設溫 0/25/38/50 °C」；
        什麼都沒有 → ""（不顯示）"""
        k = k or self.cham_state()[0]
        parts = []
        ts = "/".join(f"{t:g}" for t in self.temps()) + " °C"
        if k == "manual":
            parts.append("人工設溫 " + ts)
        elif k in ("wait", "ready"):
            parts.append("環溫測試 " + ts + ("" if k == "ready" else "（溫箱未連線）"))
        if self._cham_last is not None and self._ch() is not None:
            pv, sv = self._cham_last
            parts.append(f"溫箱 {'—' if pv is None else f'{pv:.1f}'} °C" + (f"（設 {sv:g}）" if isinstance(sv, (int, float)) else ""))
        if self._smart_last is not None:
            parts.append(f"SMART {self._smart_last:g} °C")
        return ("🌡 " + "｜".join(parts)) if parts else ""

    def tol_hold(self):
        return self.CP._num(self.CP.tol_var(self.S), 1.0), self.CP._num(self.CP.hold_var(self.S), 60.0)

    # ------------------------------------------------------------------ 畫面更新（每秒）
    def _tick(self):
        try:
            if not self.box.winfo_exists():
                return
            self.refresh()
            self._live_n += 1
            if self._live_n % int(POLL_S) == 1 and not self._live_busy and self._ch() is not None:
                self._live_busy = True
                threading.Thread(target=self._live_read, daemon=True, name="cham-live").start()
            chip = getattr(self.app, "lb_cham_chip", None)
            if chip is not None:                          # 頂列：溫度點／目前溫箱溫度／SMART 溫度（有才出現）
                k = self.cham_state()[0]
                txt2 = self.live_text(k)
                if self.app.v_cham_chip.get() != txt2:
                    self.app.v_cham_chip.set(txt2)
                chip.configure(fg="#9a6700" if k == "wait" else "#BC4C00")
                if not txt2 and chip.winfo_ismapped():
                    chip.pack_forget()
                elif txt2 and not chip.winfo_ismapped():
                    chip.pack(side="left", padx=(6, 0), after=self.app.btn_html)
            self.app.after(1000, self._tick)
        except tk.TclError:
            pass

    _cham_tick = _tick                                     # 舊名

    def fold(self, on, gl=False):
        """0.184（12-19 使用者：「勾了啟動溫度，才跳出 SU-221／GL840 設定頁面，這樣版面可以大點」，同 Lite）：
        沒勾 → 溫箱 SU-221、溫度記錄 GL840 兩張收起，溫度條件卡補滿整列；勾了再出現。
        GL840 還連著（勾的時候連上、之後取消勾）→ GL840 卡片留著：照樣在記錄，也要能按「中斷」。NVMe SMART 溫度卡不受影響"""
        a, b, c = self.cards
        want = (on, on or gl)
        if want == (bool(b.winfo_manager()), bool(c.winfo_manager())):
            return
        for x, w in zip((b, c), want):
            if w != bool(x.winfo_manager()):
                x.grid() if w else x.grid_remove()
        alone = not any(want)
        a.grid_configure(padx=(0, 0 if alone else 8))
        self.box.columnconfigure(0, weight=1 if alone else 0)
        self.box.columnconfigure(2, weight=0 if alone else 1)

    def refresh(self):
        """四張卡片的狀態標籤、按鈕、小方塊（同 Lite envbar.refresh）"""
        a, b, c = self.cards
        run, ch, on = self.busy(), self._ch(), self.v_on.get() == "1"
        self.fold(on, self.dev is not None)
        a.state(*(("off", "人工設溫") if not on else ("ok", "自動控溫") if ch is not None else ("warn", "溫箱未連線")))
        st = "disabled" if run else "normal"
        for w in (self.ck, self.ent_temps):
            if str(w.cget("state")) != st:
                w.configure(state=st)
        live = self.ctl.v_live.get()
        bad = live.startswith(("失敗", "錯誤"))
        sim = getattr(ch, "simulate", False)
        b.state("bad" if bad else "ok" if ch is not None and not sim else "warn" if ch is not None or live.startswith("連線中") else "off",
                "連線失敗" if bad else "模擬連線" if sim else "已連線" if ch is not None else "連線中" if live.startswith("連線中") else "未連線",
                "" if live in ("未連線", "連線中…") else live[:40])
        fail = bool(self._gl_err) and self.dev is None and not self._gl_busy
        more = self.chips.show(self._gl_now()) if self.dev is not None else self.chips.show([])
        c.state("bad" if fail else "ok" if self.dev is not None else "warn" if self._gl_busy else "off",
                "連線失敗" if fail else "已連線" if self.dev is not None else "連線中" if self._gl_busy else "未連線",
                more if self.dev is not None else (self._gl_note or (self._gl_err[:40] if fail else "")))
        self.btn_gl.configure(text="中斷" if self.dev is not None else "連線", state="disabled" if run or self._gl_busy else "normal")
        self.btn_names.configure(state="disabled" if run else "normal")
        want = fail or bool(self._gl_note)                   # 連線失敗（多半是驅動）→ 多一顆「安裝 USB 驅動」
        if want and not self.btn_drv.winfo_manager():
            self.btn_drv.pack(side="left", padx=(0, 12), before=self.chips)
        elif not want and self.btn_drv.winfo_manager():
            self.btn_drv.pack_forget()
        if self.dev is not None:                             # 0.184：SMART 下面那排 GL840 每一路
            if self.lb_gl2_off.winfo_manager():
                self.lb_gl2_off.pack_forget()
            if not self.chips_gl2.winfo_manager():
                self.chips_gl2.pack(side="left", fill="x", expand=True, before=self.lb_gl2_more)
            more2 = self.chips_gl2.show(self._gl_now())
            self.lb_gl2_more.configure(text=more2)
        else:
            self.chips_gl2.show([])
            if self.chips_gl2.winfo_manager():
                self.chips_gl2.pack_forget()
            if not self.lb_gl2_off.winfo_manager():
                self.lb_gl2_off.pack(side="left")
            self.lb_gl2_more.configure(text="")
        d = self.card_sm
        nv = bool(self.app.v["nvme_on"].get()) if "nvme_on" in self.app.v else False
        more_sm = self.chips_sm.show(self._sm_now())
        d.state("ok" if nv else "off", "每個 case 記錄" if nv else "自動認碟沒開",
                more_sm or "AEN／Warn 一起記")
        self.btn_sm.configure(state="disabled" if run else "normal")

    # ------------------------------------------------------------------ GL840 通道設定（跟 Lite／All in Test 同一份）
    def _migrate_gl(self):
        """0.143–0.173 本工具另存的 GL840 10 ch（scope.gl840_ch）→ 共用設定（plp_health.temps）還沒設過才搬（只搬一次）"""
        try:
            v = self.S.tab_var(*GL_KEY, "")
            old = self.S.tab_var(*GL_OLD_KEY, "").get()
            if not str(v.get()).strip() and str(old).strip():
                v.set(json.dumps(merge_rows(old, self.H.DEF_CH), ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass

    def gl_rows(self):
        """GL840 20 個通道 [{en, name, tc}]（同 Lite plpenv.Env.rows）"""
        return merge_rows(self.S.tab_var(*GL_KEY, "").get(), self.H.DEF_CH)[:GL840_N]

    def gl_save(self, rows):
        cur = merge_rows(self.S.tab_var(*GL_KEY, "").get(), self.H.DEF_CH)
        cur[:len(rows)] = [dict(en=bool(r["en"]), name=str(r["name"]).strip(), tc=str(r.get("tc") or "K")) for r in rows]
        self.S.tab_var(*GL_KEY, "").set(json.dumps(cur, ensure_ascii=False))
        self.app.log("GL840 通道：" + ("、".join(n for _i, n in self.gl_channels()) or "（都沒勾）"))

    def gl_channels(self):
        """有勾「量」的 GL840 通道 [(index, 名稱)]"""
        return [(i, str(r["name"]).strip() or f"CH{i + 1}") for i, r in enumerate(self.gl_rows()) if r["en"]]

    def _gl_now(self):
        """卡片小方塊：勾選通道的最近讀值 [(名稱, °C)]（讀不到的不放）"""
        v = self._last_vals
        return [(n, v[i]) for i, n in self.gl_channels() if i < len(v) and v[i] is not None]

    def open_gl_names(self):
        old = self.dlg.get("gl")
        if old is not None and old.winfo_exists():
            old.lift()
            return old
        w = ChannelDlg(self.app, self.app.fam, "GL840 通道設定", self.gl_rows(), self._last_vals, self.gl_save, note=GL_NOTE)
        self.dlg["gl"] = w
        return w

    # ------------------------------------------------------------------ GL840 連線
    def toggle(self):
        if self.busy():
            return
        if self.dev is not None:
            self.close()
            return
        self.connect()

    def connect(self, wait=False):
        """背景連 GL840（示範 = 模擬）；wait=True 同步（開始擷取前用）→ 成功?"""
        if self.dev is not None:
            return True
        if self._gl_busy and not wait:
            return None
        addr = self.S.tab_var("plp_health", "temp_addr", "USB").get() or "USB"
        d = self.H.GL840(addr, sim=bool(self.app.demo))
        box = {}
        self._gl_note = ""

        def job():
            try:
                box["idn"] = d.connect()
                box["ok"] = True
            except Exception as e:  # noqa: BLE001
                box["err"] = f"{type(e).__name__}: {e}"

        def done():
            self._gl_busy = False
            if box.get("ok"):
                self.dev, self._gl_err = d, ""
                self.v_gl_st.set(("模擬：" if d.sim else "已連線：") + str(box.get("idn") or "GL840")[:40])
                self.app.log(f"GL840 溫度記錄器：{box.get('idn')}")
            else:
                self._gl_err = str(box.get("err", ""))
                self.v_gl_st.set("連線失敗：" + self._gl_err[:80] + "（驅動不對 → 按「安裝 USB 驅動」）")
                self.app.log(f"⚠ GL840 連線失敗：{box.get('err')}（USB 驅動要 libusbK → 按「安裝 USB 驅動」）")
            self._refresh_soon()
        self._gl_busy = True
        if wait:
            job()
            done()
            return self.dev is not None
        self.v_gl_st.set("連線中…")
        self._refresh_soon()

        def run():
            job()
            self.app.q_ui.put(("call", done))
        threading.Thread(target=run, daemon=True, name="gl840-connect").start()
        return None

    def _refresh_soon(self):
        try:
            self.refresh()
        except tk.TclError:
            pass

    DRV_TXT = {"already": "已是 libusbK（免裝）", "absent": "沒偵測到 GL840（請接 USB、機台切 USB 模式）"}

    def install_driver(self):
        """12-16 使用者：「GL840 UI 要多一個安裝 USB driver」→ 同 All in Test（u2core.usbdriver.ensure）：
        已是 libusbK → 免裝；接著但驅動不對 → 換 libusbK（非管理員跳一次 UAC）；沒接 → 提示。背景跑，不卡畫面"""
        self.v_gl_st.set("安裝／檢查 GL840 USB（libusbK）驅動…")
        self._gl_note = "安裝／檢查 USB 驅動…"
        self.app.log("安裝 / 檢查 GL840 USB（libusbK）驅動…（非管理員會跳一次 UAC）")
        ui = lambda fn: self.app.q_ui.put(("call", fn))  # noqa: E731

        def job():
            try:
                from u2core import usbdriver as DRV
                _ok, msg = DRV.ensure(log=lambda m: ui(lambda m=m: self.app.log(m)))
                txt = self.DRV_TXT.get(msg, msg)
            except Exception as e:  # noqa: BLE001
                txt = f"失敗：{type(e).__name__}: {e}"

            def done():
                self.v_gl_st.set(f"USB 驅動：{txt}")
                self._gl_note = f"USB 驅動：{txt}"[:40]
                self.app.log(f"GL840 USB 驅動：{txt}")
                self._refresh_soon()
            ui(done)
        threading.Thread(target=job, daemon=True, name="gl840-drv").start()

    def close(self):
        d, self.dev = self.dev, None
        if d is not None:
            with self._lock:
                try:
                    d.close()
                except Exception:  # noqa: BLE001
                    pass
        self._gl_err, self._gl_note, self._last_vals = "", "", []
        self.v_gl_st.set("未連線")
        self._refresh_soon()

    def _read(self):
        d = self.dev
        if d is None:
            return None
        with self._lock:
            try:
                return d.read(GL840_N)
            except Exception:  # noqa: BLE001
                return None

    def _poll(self):
        """連著 → 背景讀一次 → 卡片小方塊、通道視窗「目前 °C」（主執行緒更新）"""
        try:
            if not self.box.winfo_exists():
                return
        except tk.TclError:
            return
        if self.dev is not None and not self._busy:
            self._busy = True

            def run():
                vals = self._read()

                def show():
                    self._busy = False
                    if vals is None:
                        return
                    self._last_vals = list(vals)
                    w = self.dlg.get("gl")
                    if w is not None and w.winfo_exists():
                        w.show(self._last_vals)
                    self._refresh_soon()
                self.app.q_ui.put(("call", show))
            threading.Thread(target=run, daemon=True, name="gl840-poll").start()
        try:
            self.app.after(int(POLL_S * 1000), self._poll)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ SMART
    def sm_rows(self):
        """NVMe SMART 溫度 18 組 [{en, name, tc}]（綜合＋感測器 1～8＋SoC＋NAND CH0～7）"""
        return merge_rows(self.S.tab_var(*SM_KEY, "").get(), self.H.SMART_DEF_CH)

    def sm_save(self, rows):
        self.S.tab_var(*SM_KEY, "").set(json.dumps(
            [dict(en=bool(r["en"]), name=str(r["name"]).strip(), tc="K") for r in rows], ensure_ascii=False))
        self.app.log("NVMe SMART 溫度：" + ("、".join(n for _k, n in self.smart_sel()) or "（都沒勾）"))

    def smart_sel(self):
        """[(鍵, 名稱)]：SMART 勾的組（鍵同 nvmehost.SMART_T_KEYS）"""
        from .nvmehost import SMART_T_KEYS
        return [[SMART_T_KEYS[i], str(r["name"]).strip() or self.H.SMART_LABELS[i]]
                for i, r in enumerate(self.sm_rows()) if r["en"] and i < len(SMART_T_KEYS)]

    def vendor_on(self):
        """SMART 勾了 SoC／NAND（SSSTC 廠商溫度）任一組 → 認碟時一併送 Admin 0xF2"""
        rows = self.sm_rows()
        return any(rows[i]["en"] for i in VENDOR_ROWS if i < len(rows))

    def _sm_now(self):
        v = self._sm_vals
        return [(n, v[i]) for i, (_k, n) in self._sm_idx() if i < len(v) and v[i] is not None]

    def _sm_idx(self):
        from .nvmehost import SMART_T_KEYS
        idx = {k: i for i, k in enumerate(SMART_T_KEYS)}
        return [(idx[k], (k, n)) for k, n in self.smart_sel() if k in idx]

    def show_smart(self, res):
        """認碟結果 → 卡片小方塊、SMART 通道視窗「目前 °C」、頂列 SMART 溫度"""
        from .nvmehost import SMART_T_KEYS
        sm = ((res or {}).get("health") or {}).get("smart") or {} if isinstance(res, dict) else {}
        if sm.get("temp") is not None:
            self._smart_last = sm["temp"]
        self._sm_vals = [sm.get(k) for k in SMART_T_KEYS]
        w = self.dlg.get("sm")
        try:
            if w is not None and w.winfo_exists():
                w.show(self._sm_vals)
        except tk.TclError:
            pass
        self._refresh_soon()

    def open_sm_names(self):
        old = self.dlg.get("sm")
        if old is not None and old.winfo_exists():
            old.lift()
            return old
        w = ChannelDlg(self.app, self.app.fam, "NVMe SMART 溫度設定", self.sm_rows(), self._sm_vals, self.sm_save,
                       labels=self.H.SMART_LABELS, tc=False, note=SM_NOTE)
        self.dlg["sm"] = w
        return w

    # ------------------------------------------------------------------ 每個 case
    def prepare(self, temp_mode=False):
        """開始擷取（主執行緒）：定這一輪要記哪些 → cfg["env"]（存進 run_info、決定 summary.csv 欄）。
        GL840 連著才記（同 Lite）；溫度點流程（自動控溫／人工設溫）還沒連 → 開始前連一次，連不上照跑、不記"""
        ch = self._ch()
        if temp_mode and self.dev is None:
            if not self.connect(wait=True):
                self.app.log("GL840 沒有連上：照樣測試，報告不會有 GL840 溫度")
        gl = self.gl_channels() if self.dev is not None else []
        self._plan = {"cham": ch, "gl840": gl}
        return {"cham": ch is not None, "gl840": [n for _i, n in gl], "smart": self.smart_sel()}

    def snapshot(self):
        """擷取執行緒呼叫：→ {"cham_pv", "cham_sv", "gl840": {名稱: °C}}（只讀 prepare() 定的）"""
        out = {}
        ch = self._plan.get("cham")
        if ch is not None:
            try:
                pv, sv = ch.read_temp()
                out["cham_pv"], out["cham_sv"] = pv, sv
            except Exception:  # noqa: BLE001
                out["cham_pv"] = out["cham_sv"] = None
        gl = self._plan.get("gl840") or []
        if gl:
            vals = self._read() or []
            out["gl840"] = {n: (round(vals[i], 1) if i < len(vals) and vals[i] is not None else None) for i, n in gl}
        out["t"] = time.strftime("%H:%M:%S")
        return out
