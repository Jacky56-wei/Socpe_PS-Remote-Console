# -*- coding: utf-8 -*-
"""⑤ 溫度環境卡（所有 Test ID 共用）

0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」
「Abnormal vin with 4 corner」「GL840 開 10ch 就可以」「要能輸入溫度通道名」「Smart 溫度可以參 all in test 可開多組 smart」）

  溫箱 SU-221　溫度點 [0/25/38/50] °C　☐ 用溫箱自動設溫（u2core.chamberpanel.AutoBar，到溫 ±°C 維持 s）
               控制列（u2core.chamberpanel.CtlBar：COM／連線／PV／SV／設溫／待機…）
  GL840　☐ 每個 case 記錄　[連線]　狀態　讀值
  ┌ GL840 溫度通道 10 ch（量／CH／名稱可改／熱電偶／目前 °C）┐ ┌ NVMe SMART 溫度（綜合＋Sensor 1～8＋* SoC／NAND CH0～7）┐
  └ u2core.health.TempPanel（同 All in Test）               ┘ └ u2core.health.TempPanel（同 All in Test ③ 功耗）          ┘
  AEN／Warn：每個 case 認碟時一起記（nvmehost.attach_aen、SMART critical warning／警告溫度時間、WCTEMP／CCTEMP）

設定存 All in Test 共用設定（shared.json）：溫箱 COM／到溫範圍跟 All in Test 同一份；GL840 位址同 All in Test「溫度記錄器」
（plp_health.temp_addr，USB）；本工具的通道名稱／勾選另存 scope.gl840_ch、scope.smart_temp_ch。
每個 case：prepare()（開始時、主執行緒）定好要記哪些 → snapshot()（擷取執行緒）讀溫箱 PV／SV、GL840 勾選通道。
"""
from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import ttk

CHAM_KEY = "scope"                 # 「用溫箱自動設溫」勾選（u2core.chamberpanel.on_var；所有 Test ID 共用一個）
TEMPS_DEF = "0/25/38/50"           # 12-16：4 corner
GL840_N = 10                       # 12-16：「GL840 開 10ch 就可以」
POLL_S = 5.0                       # GL840 讀值（畫面「目前 °C」）每幾秒一次
VENDOR_ROWS = range(9, 18)         # SMART 表 SoC／NAND CH0～7 列（同 All in Test analysis.VENDOR_ROWS）


def parse_temps(txt):
    """「0/25/38/50」「0, 25」→ [0.0, 25.0, …]；讀不到的略過"""
    out = []
    for x in str(txt or "").replace("，", ",").replace("、", ",").replace("°C", "").replace("/", ",").split(","):
        try:
            out.append(float(x.strip()))
        except ValueError:
            continue
    return out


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


def _wrap_notes(panel, px):
    """TempPanel 底下的說明字（wraplength 1100）→ px，兩張表並排才不會撐寬"""
    for w in panel.grid_slaves():
        try:
            if isinstance(w, ttk.Label) and int(str(w.cget("wraplength")) or 0) > px:
                w.configure(wraplength=px)
        except (tk.TclError, ValueError):
            pass


class EnvCard:
    """⑤ 卡片內容（app = WaveSaverUI；parent = FoldCard body）"""

    def __init__(self, app, parent):
        from u2core import chamberpanel as CP
        from u2core import health as H
        self.app, self.CP, self.H = app, CP, H
        self.S = app._chamS()
        self.dev = None                                  # GL840（health.GL840）；None = 沒連
        self._lock = threading.Lock()                    # GL840 一問一答（畫面輪詢與擷取執行緒共用）
        self._busy = False
        self._plan = {"cham": None, "gl840": []}         # prepare() 定：這一輪要記的
        self._last_vals = []
        self._cham_last = None                           # (PV, SV)：頂列「目前溫箱溫度」（背景每 5 s 讀）
        self._smart_last = None                          # SMART 綜合溫度（最近一次認碟）
        self._live_n, self._live_busy = 0, False
        busy = lambda: bool(app._temp_active or (app.cap is not None and app.cap.running))   # noqa: E731
        # ---- 溫箱 SU-221（4 corner）
        # 12-16 使用者：「用溫箱…改為啟動溫箱環溫測試要明顯直覺設定」→ 淺橘底大字一列：
        #   ☐ 🌡 啟動溫箱環溫測試　溫度點 [0/25/38/50] °C　到溫 ± [1] °C 維持 [60] s
        #   下面一行寫「按開始後會怎麼跑」（沒勾／勾了但溫箱沒連／勾了且連著），頂列也出現「🌡 溫箱環溫測試」標籤
        SB, SBD = "#FFF1E5", "#FB8F44"
        st = ttk.Style(app)
        st.configure("Cham.TFrame", background=SB)
        st.configure("Cham.TLabel", background=SB)
        st.configure("ChamBig.TLabel", background=SB, font=(app.fam, 11, "bold"))
        st.configure("Cham.TCheckbutton", background=SB, font=(app.fam, 13, "bold"), foreground="#BC4C00")
        st.map("Cham.TCheckbutton", background=[("active", SB)])
        bar = tk.Frame(parent, bg=SB, highlightthickness=2, highlightbackground=SBD, padx=10, pady=6)
        bar.pack(fill="x", pady=(2, 0))
        self.cham_bar = bar
        self.auto = CP.AutoBar(bar, self.S, CHAM_KEY, "")
        self.auto.configure(style="Cham.TFrame")
        for w in self.auto.winfo_children():              # 共用元件 AutoBar 換本頁的底色／字
            if isinstance(w, ttk.Label):
                w.configure(style="Cham.TLabel")
        ck = self.auto.ck
        ck.configure(text="🌡 啟動溫箱環溫測試", style="Cham.TCheckbutton")
        ck.unbind("<Enter>")                              # AutoBar 原本的提示寫 All in Test 的「人工確認」→ 換本頁的說明
        app.Tip(ck, "勾選 + 溫箱 SU-221 連著 → 按「⚡ ARB＋擷取」：每個溫度點 SU-221 設溫、到溫（± 範圍維持 N 秒）才跑勾選的 case，"
                    "每個溫度一個資料夾、一份報告（標題帶溫度）；按「▶ 排程開始」：每個溫度跑完整個排程再換下一個溫度。\n"
                    "全部跑完溫箱轉待機。沒勾或溫箱沒連 → 只在目前溫度跑一輪（溫箱不動）")
        self.auto.lbl.pack_forget()                       # 狀態改寫在下面一行（AutoBar 的「→ 人工確認」不適用本工具）
        lt = ttk.Label(self.auto, text="　溫度點", style="ChamBig.TLabel")
        lt.pack(side="left", after=ck)
        e = ttk.Entry(self.auto, textvariable=app._sv("cham_temps", TEMPS_DEF), width=14, font=(app.fam, 12))
        e.pack(side="left", padx=(4, 2), after=lt)
        self.ent_temps = e
        lc = ttk.Label(self.auto, text="°C　", style="ChamBig.TLabel")
        lc.pack(side="left", after=e)
        app.Tip(e, "4 corner（12-16 使用者：0／25／38／50 °C），用 / 分隔")
        self.auto.pack(side="left")
        self.row_cham = bar
        self.v_cham_st = tk.StringVar(app, value="")
        ls = tk.Label(parent, textvariable=self.v_cham_st, font=(app.fam, 10, "bold"), anchor="w", justify="left", fg="#57606a")
        ls.pack(fill="x", pady=(2, 0))
        self.lb_cham_st = ls
        try:
            from . import tkfit as TF
            TF.autowrap(ls, pad=16)
        except Exception:  # noqa: BLE001
            pass
        r2 = ttk.Frame(parent)
        r2.pack(fill="x", pady=(2, 0))
        self.ctl = CP.CtlBar(r2, self.S, busy=busy)
        self.ctl.pack(side="left")
        # ---- GL840
        r3 = ttk.Frame(parent)
        r3.pack(fill="x", pady=(8, 0))
        self.row_gl = r3
        ttk.Label(r3, text="GL840 溫度記錄器", font=(app.fam, 10, "bold")).pack(side="left")
        self.v_on_s = self.S.tab_var("scope", "gl840_on", "1")
        self.v_on = tk.BooleanVar(app, value=self.v_on_s.get() == "1")
        self.v_on.trace_add("write", lambda *_: self.v_on_s.set("1" if self.v_on.get() else "0"))
        cb = ttk.Checkbutton(r3, text="每個 case 記錄（勾選的通道）", variable=self.v_on)
        cb.pack(side="left", padx=(10, 0))
        self.cb_gl_on = cb
        self.btn_gl = ttk.Button(r3, text="連線", style="U.Small.TButton", command=self.toggle)
        self.btn_gl.pack(side="left", padx=(10, 0))
        bd = ttk.Button(r3, text="安裝 USB 驅動", style="U.Small.TButton", command=self.install_driver)
        bd.pack(side="left", padx=(6, 0))
        self.btn_drv = bd
        app.Tip(bd, "12-16：同 All in Test「安裝 USB 驅動」（u2core.usbdriver，§0.138）：GL840 走 USB 要 libusbK 驅動\n"
                    "・已是 libusbK → 免裝\n・接著但還是原廠驅動 → 用 wdi-simple.exe 換成 libusbK（不是系統管理員會跳一次 UAC）\n"
                    "・沒偵測到 → 接 USB、機台切 USB 模式\n裝好再按「連線」")
        self.v_gl_st = tk.StringVar(app, value="未連線")
        ttk.Label(r3, textvariable=self.v_gl_st, style="U.Muted.TLabel").pack(side="left", padx=(8, 0))
        app.Tip(self.btn_gl, "GRAPHTEC GL840（USB；位址同 All in Test「溫度記錄器」）。示範模式 = 模擬讀值。\n"
                             "連著時每 5 秒讀一次（下面表格「目前 °C」）；每個 case 擷取完讀一次寫進 summary.csv、報告")
        self.v_gl_vals = tk.StringVar(app, value="")
        lv = ttk.Label(parent, textvariable=self.v_gl_vals, style="U.Muted.TLabel", justify="left")
        lv.pack(anchor="w", fill="x")
        self.lb_gl_vals = lv
        # ---- 兩張溫度表（左 GL840 10 ch、右 NVMe SMART 多組）
        tb = ttk.Frame(parent)
        tb.pack(fill="x", pady=(4, 0), anchor="w")
        self.tables = tb
        defs = list(H.DEF_CH[:GL840_N])
        self.gl_panel = H.TempPanel(tb, self.S.tab_var("scope", "gl840_ch", ""), defaults=defs,
                                    title=f"GL840 溫度通道（{GL840_N} ch；名稱可改）",
                                    note="勾「量」= 每個 case 記錄該通道（summary.csv「GL840 名稱 °C」欄、報告「環境溫度」表）；"
                                         "名稱直接改，下一輪起欄名跟著換。溫度只記錄、不判定。")
        self.gl_panel.pack(side="left", anchor="n", padx=(0, 24))
        self.sm_panel = H.TempPanel(tb, self.S.tab_var("scope", "smart_temp_ch", ""), defaults=H.SMART_DEF_CH,
                                    labels=H.SMART_LABELS, tc=False,
                                    title="NVMe SMART 溫度（綜合＋Temperature Sensor 1～8；* SSSTC 廠商 SoC＋NAND CH0～7）",
                                    note="每個 case 認碟時讀（同 All in Test ③ 功耗）；勾「量」的寫進 summary.csv、報告。"
                                         "感測器碟機沒回報（0）→ 空白。* SoC／NAND 是 SSSTC FW 廠商指令（Admin 0xF2），"
                                         "量別家碟請取消；Win11 測試主機不送。")
        self.sm_panel.pack(side="left", anchor="n")
        for p in (self.gl_panel, self.sm_panel):          # 兩張並排：說明字換行寬度縮小（TempPanel 預設 1100 px）
            _wrap_notes(p, 560)
        # ---- AEN／Warn
        lb = ttk.Label(parent, style="U.Muted.TLabel", justify="left", text=(
            "AEN／Warn：每個 case 認碟時一起記 SMART critical warning、Media errors、Error log、警告／臨界溫度時間、WCTEMP／CCTEMP、"
            "AEN（kernel log「async event」）；AEN 或 SMART 綜合溫度 ≥ WCTEMP → 報告 WARN（只記錄、不判 FAIL）"))
        lb.pack(anchor="w", fill="x", pady=(6, 0))
        self.lb_aen = lb
        try:
            from . import tkfit as TF
            TF.autowrap(lb, pad=16)
            TF.autowrap(lv, pad=16)
        except Exception:  # noqa: BLE001
            pass
        app.after(1500, self._poll)
        app.after(300, self._cham_tick)

    # ------------------------------------------------------------------ 溫箱
    def temps(self):
        return parse_temps(self.app.v["cham_temps"].get() if "cham_temps" in self.app.v else "")

    def chamber(self):
        """勾「用溫箱自動設溫」且溫箱連著 → EspecChamber；否則 None"""
        try:
            return self.CP.get(self.S) if self.CP.enabled(self.S, CHAM_KEY) else None
        except Exception:  # noqa: BLE001
            return None

    def cham_state(self):
        """→ (狀態, 說明)：off（沒勾）／wait（勾了但溫箱沒連）／ready（勾了且連著）"""
        on = bool(self.auto.on.get())
        ch = None
        try:
            ch = self.CP.get(self.S)
        except Exception:  # noqa: BLE001
            ch = None
        ts = self.temps()
        tt = " → ".join(f"{t:g}" for t in ts) + " °C" if ts else "（溫度點空白）"
        if not on:
            return "off", "沒勾：按開始只在目前溫度跑一輪（溫箱不動）"
        if ch is None:
            return "wait", "⚠ 已勾「啟動溫箱環溫測試」但溫箱 SU-221 還沒連線 → 在下面「溫箱 SU-221」按「連線」（COM 空白 = 模擬）；沒連就只在目前溫度跑"
        if not ts:
            return "wait", "⚠ 溫度點空白 → 填 0/25/38/50"
        tol, hold = self.tol_hold()
        return "ready", (f"✓ 溫箱環溫測試已啟動：{tt}。按「⚡ ARB＋擷取」→ 每個溫度設溫、到溫（±{tol:g} °C 維持 {hold:g} s）才跑勾選的 case；"
                         f"按「▶ 排程開始」→ 每個溫度跑完整個排程。全部跑完溫箱轉待機")

    def _live_read(self):
        """背景：溫箱連著 → 讀 PV／SV（溫箱驅動有鎖，跟控制列／等到溫的讀值不打架）"""
        try:
            ch = self.CP.get(self.S)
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
        「🌡 環溫測試 0/25/38/50 °C｜溫箱 25.1 °C（設 25）｜SMART 41 °C」；什麼都沒有 → ""（不顯示）"""
        k = k or self.cham_state()[0]
        parts = []
        if k != "off":
            ts = self.temps()
            parts.append("環溫測試 " + "/".join(f"{t:g}" for t in ts) + " °C" + ("" if k == "ready" else "（溫箱未連線）"))
        if self._cham_last is not None and self.CP.get(self.S) is not None:
            pv, sv = self._cham_last
            parts.append(f"溫箱 {'—' if pv is None else f'{pv:.1f}'} °C" + (f"（設 {sv:g}）" if isinstance(sv, (int, float)) else ""))
        if self._smart_last is not None:
            parts.append(f"SMART {self._smart_last:g} °C")
        return ("🌡 " + "｜".join(parts)) if parts else ""

    def _cham_tick(self):
        try:
            if not self.cham_bar.winfo_exists():
                return
            k, txt = self.cham_state()
            self.v_cham_st.set(txt)
            self.lb_cham_st.configure(fg={"off": "#57606a", "wait": "#9a6700", "ready": "#1a7f37"}[k])
            self._live_n += 1
            if self._live_n % int(POLL_S) == 1 and not self._live_busy and self.CP.get(self.S) is not None:
                self._live_busy = True
                threading.Thread(target=self._live_read, daemon=True, name="cham-live").start()
            chip = getattr(self.app, "lb_cham_chip", None)
            if chip is not None:                          # 頂列：環溫測試溫度點／目前溫箱溫度／SMART 溫度（有才出現）
                txt2 = self.live_text(k)
                self.app.v_cham_chip.set(txt2)
                chip.configure(fg="#9a6700" if k == "wait" else "#BC4C00")
                if not txt2 and chip.winfo_ismapped():
                    chip.pack_forget()
                elif txt2 and not chip.winfo_ismapped():
                    chip.pack(side="left", padx=(6, 0), after=self.app.btn_html)
            self.app.after(1000, self._cham_tick)
        except tk.TclError:
            pass

    def tol_hold(self):
        return self.CP._num(self.CP.tol_var(self.S), 1.0), self.CP._num(self.CP.hold_var(self.S), 60.0)

    # ------------------------------------------------------------------ GL840
    def toggle(self):
        if self.dev is not None:
            self.close()
            return
        self.connect()

    def connect(self, wait=False):
        """背景連 GL840（示範 = 模擬）；wait=True 同步（開始擷取前用）→ 成功?"""
        if self.dev is not None:
            return True
        addr = self.S.tab_var("plp_health", "temp_addr", "USB").get() or "USB"
        d = self.H.GL840(addr, sim=bool(self.app.demo))
        box = {}

        def job():
            try:
                box["idn"] = d.connect()
                box["ok"] = True
            except Exception as e:  # noqa: BLE001
                box["err"] = f"{type(e).__name__}: {e}"

        def done():
            if box.get("ok"):
                self.dev = d
                self.v_gl_st.set(("模擬：" if d.sim else "已連線：") + str(box.get("idn") or "GL840")[:40])
                self.btn_gl.configure(text="中斷")
                self.app.log(f"GL840 溫度記錄器：{box.get('idn')}")
            else:
                self.v_gl_st.set("連線失敗：" + str(box.get("err", ""))[:80] + "（驅動不對 → 按「安裝 USB 驅動」）")
                self.app.log(f"⚠ GL840 連線失敗：{box.get('err')}（USB 驅動要 libusbK → 按「安裝 USB 驅動」）")
        if wait:
            job()
            done()
            return self.dev is not None
        self.v_gl_st.set("連線中…")

        def run():
            job()
            self.app.q_ui.put(("call", done))
        threading.Thread(target=run, daemon=True, name="gl840-connect").start()
        return None

    DRV_TXT = {"already": "已是 libusbK（免裝）", "absent": "沒偵測到 GL840（請接 USB、機台切 USB 模式）"}

    def install_driver(self):
        """12-16 使用者：「GL840 UI 要多一個安裝 USB driver」→ 同 All in Test（u2core.usbdriver.ensure）：
        已是 libusbK → 免裝；接著但驅動不對 → 換 libusbK（非管理員跳一次 UAC）；沒接 → 提示。背景跑，不卡畫面"""
        self.v_gl_st.set("安裝／檢查 GL840 USB（libusbK）驅動…")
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
                self.app.log(f"GL840 USB 驅動：{txt}")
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
        self.v_gl_st.set("未連線")
        self.btn_gl.configure(text="連線")
        self.gl_panel.show([])
        self.v_gl_vals.set("")

    def _read(self):
        d = self.dev
        if d is None:
            return None
        with self._lock:
            try:
                return d.read(20)
            except Exception:  # noqa: BLE001
                return None

    def _poll(self):
        """連著 → 背景讀一次 → 表格「目前 °C」、讀值列（主執行緒更新）"""
        try:
            if not self.tables.winfo_exists():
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
                    self.gl_panel.show(vals[:GL840_N])
                    names = [(i, n) for i, n, _l in self.gl_panel.channels()]
                    self.v_gl_vals.set("讀值：" + "、".join(f"{n} {'—' if vals[i] is None else f'{vals[i]:.1f}'}"
                                                         for i, n in names if i < len(vals)) + " °C" if names else "")
                self.app.q_ui.put(("call", show))
            threading.Thread(target=run, daemon=True, name="gl840-poll").start()
        try:
            self.app.after(int(POLL_S * 1000), self._poll)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ SMART
    def smart_sel(self):
        """[(鍵, 名稱)]：SMART 表勾的列（鍵同 nvmehost.SMART_T_KEYS）"""
        from .nvmehost import SMART_T_KEYS
        return [[SMART_T_KEYS[i], n] for i, n, _l in self.sm_panel.channels() if i < len(SMART_T_KEYS)]

    def vendor_on(self):
        """SMART 表勾了 SoC／NAND（SSSTC 廠商溫度）任一列 → 認碟時一併送 Admin 0xF2"""
        return any(self.sm_panel.rows[i]["en"].get() for i in VENDOR_ROWS if i < len(self.sm_panel.rows))

    def show_smart(self, res):
        """認碟結果 → SMART 表「目前 °C」"""
        from .nvmehost import SMART_T_KEYS
        sm = ((res or {}).get("health") or {}).get("smart") or {} if isinstance(res, dict) else {}
        if sm.get("temp") is not None:                    # 頂列「SMART 溫度」
            self._smart_last = sm["temp"]
        try:
            self.sm_panel.show([sm.get(k) for k in SMART_T_KEYS])
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 每個 case
    def prepare(self):
        """開始擷取（主執行緒）：定這一輪要記哪些 → cfg["env"]（存進 run_info、決定 summary.csv 欄）"""
        ch = None
        try:
            ch = self.CP.get(self.S)
        except Exception:  # noqa: BLE001
            ch = None
        on = bool(self.v_on.get())
        if on and self.dev is None:
            self.connect(wait=True)                      # 勾了記錄但還沒連 → 開始前連一次（連不上照跑、不記）
        gl = [(i, n) for i, n, _l in self.gl_panel.channels()] if (on and self.dev is not None) else []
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
