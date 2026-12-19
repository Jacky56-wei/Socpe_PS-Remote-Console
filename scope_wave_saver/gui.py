# -*- coding: utf-8 -*-
"""雙示波器 ＋ N6705 ARB 波形工具（簡化版，2026-12-02）

2026-12-02 使用者：「把雙示波器+6705 再簡化」「控制 ARB 加兩台示波器波形抓取」「多一個自動認碟功能，因為 NVMe rescan」
「做一個 6705 ARB 設定頁面 不局限 test id」→ 只留：
  ① 儀器連線（8208HD 主／6104B 輔／N6705；背景自動連線、對時、主輔同步、Auto scale）
  ② N6705 ARB 設定：Test ID 3／5／10／11／12，或「自訂 ARB」（u2core.arbmodule.ArbPanel，N6705 前面板全部形狀）
  ③ 觸發＋擷取：主觸發通道／準位／斜率、時基、次數、存檔位置
  ④ 自動認碟：測試主機 agent（Windows w2agent／Linux u2agent，u2core.pclink 開程式自動連線）NVMe rescan；
     測試主機 OS 切換（Linux／Win11 雙系統，u2core.osswitch：下次開機、設為預設、切換並重開）；
     CDM 測試…（CrystalDiskMark 同條件：Win11 → w2agent @cdm DiskSpd、Linux → fio；cdm.py）
     （手動 ↻、上電／ARB 後自動 rescan 判定）
  右欄：兩台實機畫面（SCREEN_DUMP 上下接合）、Rail 時序整理、NVMe 認碟表（擷取結果卡 12-02 拿掉）
拿掉：DUT 規格／設計表判比、通道＋bus name 表、P1–P24 設定表（12-05 起改固定 P：CH1–CH11 Mean、CH9／CH10 Rise、Δt VIN→VBUS）、上電時序、突波雜訊、合一張、讀回／寫入儀器設定。

    U2_TOOL_DIR=<Autotest_tool 路徑> python -m scope_wave_saver.gui            ← 接實機（預設）
    U2_TOOL_DIR=<Autotest_tool 路徑> python -m scope_wave_saver.gui --demo     ← 示範（模擬示波器＋模擬 N6705）
"""
from __future__ import annotations

import datetime as _dt
import time
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import ttk

from .tooldir import setup as _tool_setup  # noqa: E402
_TOOL = _tool_setup() or os.environ.get("U2_TOOL_DIR") or ""   # 自動找 Autotest_tool（見 tooldir.py）

from . import tkfit as TF  # noqa: E402
from .rails import MASTER_DEF, NAMES, NCH, SLAVE_DEF, TRIG_NAME, UNIT_A, VNOM, names_for  # noqa: E402

PASS_C, FAIL_C, ERR_C = ("#1a7f37", "#dafbe1"), ("#cf222e", "#ffebe9"), ("#9a6700", "#fff8c5")
# 0.117（12-10 使用者：「UI 右半部可以全部拿掉。不會仔細看！主要認碟資訊要明顯」）→ 右半部（波形／實圖、Rail 時序、NVMe 認碟表）
#   不顯示（元件照建，報告／存檔照舊；即時截圖、縮圖不做）；認碟結果放頂列大字橫幅。要回來看右半部 → 改 True
RIGHT_PANE = False
# 0.117（12-10 使用者：「CH2/CH4 刪除。目前 6705B/C 都只有 CH1/CH3」）：輸出通道、Test ID 13 通道都只有這兩個
ARB_CHANS = (1, 3)
END_OPTS = ("輸出 OFF（建議）", "回到標稱 VIN（DUT 繼續有電）", "維持最後電壓（工程用）")


def end_key(text):
    """② 結束 / 停止 → 的選項文字（含舊設定檔「輸出 OFF」「維持最後電壓」）→ off／nominal／keep"""
    t = str(text or "")
    return "keep" if t.startswith("維持") else "nominal" if t.startswith("回到") else "off"
TITLE_M = {"8208HD": "WaveRunner 8208HD（8 CH）", "6104B": "HDO6104B（4 CH）"}
ADDR = {"8208HD": "USB0::0x05FF::0x1023::5003N60268::0::INSTR", "6104B": "USB0::0x05FF::0x1023::5108N13350::0::INSTR"}
APP_TITLE = "Abnormal VIN test v2.0（8208HD 主 ＋ 6104B 輔 ＋ N6705）"   # 12-09 使用者：「這個 UI name 改為 Abnormal VIN test」


def _cfg_dir():
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "scope_wave_saver")
    return os.path.join(os.path.expanduser("~"), ".config", "scope_wave_saver")


def settings_path():
    return os.environ.get("SCOPE_SETTINGS", "").strip() or os.path.join(_cfg_dir(), "settings.json")


# 自動儲存的欄位（密碼不存）
GATE_FAIL = ("記 FAIL、繼續下一個", "停止（留現場）")     # 認碟關卡逾時（12-04 使用者：ramp 超出一定值就會認不到 NVMe）
CASE_ROWS = 12          # 12-10：② case 表列數（ARB 預覽圖拿掉後 6 → 12）
DUT_ON = ("主機關著時上電", "主機開機瞬間上電")     # 12-09：M.2 每個 case DUT 什麼時候上這個 case 的電壓
# 12-09 右欄 Rail 時序表只顯示平均（railstat.COLS 照填）
RAIL_SHOW = ("rail", "示波器", "電壓 平均", "Rise 平均", "Fall 平均", "Δt 上電 平均", "Δt 下電 平均", "次數 上／下")
RAIL_HEAD = {"電壓 平均": "V", "Rise 平均": "Rise", "Fall 平均": "Fall", "Δt 上電 平均": "Δt 上電", "Δt 下電 平均": "Δt 下電",
             "次數 上／下": "次數"}
def HP_LONG_S():
    """PWR_SW 長按秒數（hostpower.PWRSW_LONG_S；12-10 改 10 s）"""
    from . import hostpower as _HP
    return _HP.PWRSW_LONG_S


def HP_BOOT_S():
    """PWR_SW 自動救後等主機連回的秒數（hostpower.PWRSW_BOOT_S；0.121 改 300 s）"""
    from . import hostpower as _HP
    return _HP.PWRSW_BOOT_S


# 0.115（12-10 使用者：「明天直接改回 pwrsw 控制好了，pson 就不控制」「直接先改 code」）：每個 case 一律「OS 關機 → PWR_SW 開機」，
# PS_ON 繼電器完全不動（拿掉 ④ PS_ON 通道／接法、💡 PS_ON、「重開主機」選單；舊設定檔的 rl_ps_*／nvme_reboot_how 不讀）
REBOOT_TXT = "OS 關機 → PWR_SW 開機"
# 0.142（12-16 使用者：「PSON 會用 ch1；PWRSW 會用 ch4」「要變更控制 channel 連同 all in test／SPOR UI」
#   「PSON:COM-NC; PWRSW:COM-NO」）：4 路 USB 繼電器板
#   CH1 = ATX PS_ON#（COM–NC；All in Test SPOR／PWRDIS／主機當機救回用，本工具不切）、CH4 = PWR_SW（COM–NO；本工具開／關機）
PWRSW_CH_DEF, PWRSW_WR_DEF, PSON_CH_DEF = "4", "NO", 1
C4_RELAY_CH_DEF = "3"           # 0.179（12-18 使用者）：繼電器 CH3 切輔 6104B C4 訊號：COM = C4 探棒、NC = VSTR、NO = PWRDIS
C4_BLINK_S = 3.0                # 「💡 C4 切換」吸合幾秒再放開
RELAY_MAP_V = "1216"            # 設定檔標記：舊存檔的 PWR_SW 通道／接法（以前預設 CH2）一次改成 CH4、COM–NO
ENV_TEMPS_V = "1218"            # 0.174：⑤ 溫度點舊預設 0/25/38/50（沒勾啟動溫箱環溫測試）一次改成 25（同 PLP-MISC-IO-Lite）
# 0.116（12-10 使用者：「Brown out 預計 10 個 test case」，選「照建議做」→ Pattern 預設改 1–10）：設定檔存的是舊預設 → 換新預設
ARB_OLD_DEFAULTS = {"arb_SV12_pat": "1/2/3/4",
                    # 0.170：Test ID 7 標準頻點加 50K、55K、58K、62K、65K
                    "arb_SV7_freq": "Initial/1K/1.5K/2.2K/3.3K/4.7K/6.8K/10K/15K/22K/33K/47K/68K/100K/150K/220K/330K/470K/680K/"
                                    "1M/1.5M/2.2M/3.3M/4.7M/6.8M/10M/13M/15M/18M/20M"}
# 12-09 使用者：「採用 1 方式」→ 預設改「主機開機瞬間上電」；設定鍵改 nvme_dut_on_v2（舊鍵存的是之前的預設，不沿用）
SAVE_KEYS = ("addr_8208HD", "addr_6104B", "addr_N6705", "addr_T3AFG", "trig_src", "trig_level", "trig_slope", "trig_mode", "tdiv", "delay", "tdiv_s", "delay_s",
             "cap_n", "cap_to", "folder", "prefix", "fmt_trc", "fmt_csv_v2", "fmt_npz", "arb_ch", "arb_lb", "arb_tpl",
             "arb_loops", "arb_end", "nvme_on", "nvme_wait", "nvme_gate", "nvme_gate_s", "nvme_gate_fail", "nvme_reboot", "nvme_reboot_each", "nvme_dut_on_v2",
             "rl_sw_ch", "rl_sw_wr", "rl_sw_auto", "rl_c4_ch",
             "nvme_auto", "nvme_settle", "nvme_timeout", "nvme_retries", "nvme_expect", "nvme_stop_drop", "nvme_remove",
             "shot_every", "live", "ref", "ps_volt", "ps_curr", "cham_temps",
             "dut_model", "dut_cap", "dut_rev", "operator",
             "sched", "sched_loop", "ff_applied")   # 12-07 型號／容量／PCBA 版本／測試人員（同 All in Test）；12-08 Test ID 排程；0.117 上次套用的 DUT 規格


def pwrdis_chans(p):
    """0.116 Test ID 13 參數 → (PWRDIS 通道, DUT 供電通道 或 None＝主機板供電)；不合法 → ValueError（12-10 使用者：
    「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」）"""
    def one(k, dflt):
        try:
            return int(float(str(p.get(k) if p.get(k) not in (None, "") else dflt)))
        except ValueError:
            raise ValueError(f"Test ID 13 {k}：通道要填 1 或 3（N6705B／C 只有 CH1、CH3）") from None
    pch, vch = one("pch", 3), one("vch", 1)
    if pch not in ARB_CHANS:                              # 0.117（12-10「目前 6705B/C 都只有 CH1/CH3」）
        raise ValueError("Test ID 13 PWRDIS 通道只能 CH1 或 CH3（N6705B／C 只有 CH1、CH3）")
    if vch not in (0,) + ARB_CHANS:
        raise ValueError("Test ID 13 DUT 供電通道只能 0（主機板）、CH1 或 CH3（N6705B／C 只有 CH1、CH3）")
    if vch == pch:
        raise ValueError(f"Test ID 13 PWRDIS 通道跟 DUT 供電通道不能都是 CH{pch}")
    return pch, (vch or None)

class _HostS:
    """給 u2core.osswitch.row 用的 S：其他都交給 All in Test 共用的 shared S，只有
    test_running（擷取中不能切 OS）與 sim（示範模式）換成這支工具的。pclink 本身的 any_running 不動（擷取中照樣自動重連）"""

    def __init__(self, S, busy, sim):
        self._S, self._busy, self.sim = S, busy, sim

    def test_running(self):
        try:
            return bool(self._busy())
        except Exception:  # noqa: BLE001
            return True

    def __getattr__(self, k):
        return getattr(self._S, k)


class WaveSaverUI(tk.Tk):
    TRIG_RUN_STATES = ("waiting", "arb")          # 觸發燈條流水的時機：已 arm 等觸發、N6705 ARB 跑中
    STATE_SHORT = {"nvme": "認碟中", "reboot": "重開主機", "arb": "ARB 跑中", "arming": "arm", "waiting": "等觸發", "reading": "存檔中",
                   "paused": "暫停"}                    # case 表「進度」欄用的短字
    STATE_TXT = {"nvme": "等測試主機 rescan 認盤", "reboot": "重開測試主機（OS 關機 → PWR_SW 開機）", "arb": "N6705 ARB 啟動", "arming": "arm 中（輔 → 主）",
                 "waiting": "已 arm，等觸發", "reading": "讀取 / 存檔中", "paused": "⏸ 暫停"}

    def __init__(self, demo=True, layout="", settings=None):
        super().__init__()
        self.title(APP_TITLE + ("　— 示範（模擬示波器）" if demo else ""))
        self.demo = demo
        self._place_window()
        self._style()
        self.v = {}
        self.q_ui = queue.Queue()                 # 背景執行緒 → UI（Tk 只在主執行緒更新）
        self.cap = None
        self.last_trig = {}                       # 上次「套用觸發」的內容（重連後重新套用）
        self.snap = {}
        self.master_model = tk.StringVar(self, value=MASTER_DEF)
        self.bus = None
        self.links = {}
        self.psu = None                           # N6705 Link（ARB）
        self.pclink = None                        # 測試主機（w2agent／u2agent）：All in Test 共用連線 u2core.pclink
        self._settings_file = settings_path() if settings is None else settings
        from .foldui import LayoutStore
        self.ui_store = LayoutStore(layout)
        self.folds = {}
        self.nvme_tab = None
        self._build()
        self._load_settings()
        if not (self.v.get("ff_applied") and self.v["ff_applied"].get()):
            try:                                          # 0.117：沒有設定檔也一樣預設 M.2（All in Test dutspec 安全鎖同步）
                self._ff_pick("M2", init=True)
            except Exception:  # noqa: BLE001
                pass
        self._make_links()
        self.after(100, self._pump)
        self.protocol("WM_DELETE_WINDOW", self._quit)

    # ------------------------------------------------------------------ 樣式 / 視窗
    def _style(self):
        from .mplfont import setup as _mpl_font
        _mpl_font()                                   # matplotlib 只用已安裝的中文字型（不再刷 findfont 警告）
        try:
            from u2core.theme import FAM, apply as _theme
            st = _theme(self)
        except Exception:  # noqa: BLE001
            FAM, st = "Noto Sans CJK TC", ttk.Style(self)
        import tkinter.font as tkfont
        for n in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(n).configure(family=FAM, size=10)
            except tk.TclError:
                pass
        self.fam = FAM
        try:
            from u2core.theme import BLUE as _HEAD
        except Exception:  # noqa: BLE001
            _HEAD = "#00A0E0"
        self.head_c = _HEAD
        st.configure("Trig.TLabel", font=(FAM, 11, "bold"), foreground=_HEAD)

    def _place_window(self):
        """LCD 大小自動偵測（screenfit）：依螢幕設 UI 縮放與視窗大小；Windows 開最大化。"""
        from . import screenfit as SF
        f, _s, (sw, sh) = SF.apply(self)
        self.update_idletasks()
        w, h, mw, mh = SF.geometry(sw, sh, f)
        self.geometry(f"{w}x{h}+0+0")
        self.minsize(mw, mh)
        try:
            if sys.platform == "win32":
                self.state("zoomed")
        except tk.TclError:
            pass

    def _sv(self, k, d):
        if k not in self.v:
            self.v[k] = tk.StringVar(self, value=str(d))
        return self.v[k]

    def _bv(self, k, d):
        if k not in self.v:
            self.v[k] = tk.BooleanVar(self, value=bool(d))
        return self.v[k]

    # ------------------------------------------------------------------ 受測物手動欄位（同 All in Test）
    def _nvme_banner(self):
        """0.117（12-10 使用者：「UI 右半部可以全部拿掉。不會仔細看！主要認碟資訊要明顯」）→ 頂列大字橫幅：
        認碟結果（判定 PASS 綠／WARN 黃／FAIL 紅）＋型號／序號／容量／FW／Gen×Lane／顆數，右邊是更新時間"""
        fr = tk.Frame(self, bg="#F6F8FA", highlightthickness=1, highlightbackground="#D0D7DE")
        fr.pack(fill="x", padx=10, pady=(2, 4))
        self.banner = fr
        big = (self.fam, 16, "bold")
        self.lb_banner_tag = tk.Label(fr, text="NVMe 認碟", font=big, fg="#FFFFFF", bg="#57606A", padx=14, pady=6)
        self.lb_banner_tag.pack(side="left", fill="y")
        self.v_banner_t = tk.StringVar(self, value="")
        self.lb_banner_t = tk.Label(fr, textvariable=self.v_banner_t, font=(self.fam, 11), fg="#57606A", bg="#F6F8FA", padx=10)
        self.lb_banner_t.pack(side="right")
        self.v_banner = tk.StringVar(self, value="")
        self.lb_banner = tk.Label(fr, textvariable=self.v_banner, font=big, fg="#24292f", bg="#F6F8FA",
                                  anchor="w", justify="left", padx=12, pady=6)
        self.lb_banner.pack(side="left", fill="x", expand=True)
        TF.autowrap(self.lb_banner, pad=40)                  # 一行放不下就換行（不切字）
        self._banner_tip = ""
        self.Tip(self.lb_banner, lambda: self._banner_tip or "認碟結果（④ 自動認碟每個 case 後 rescan；或按 ↻ 立刻 rescan）")
        self._banner_set(None)

    def _run_strip(self):
        """0.117 頂列大字進度 → 0.184 併進橫幅（同四個 Lite：橫幅一條就有判定＋目前 case，不另外多一列重複的進度）"""
        self.run_strip, self._run_txt = None, ""
        self.v_run_now = tk.StringVar(self, value="")

    def _run_strip_set(self, text):
        self._run_txt = text or ""
        self.v_run_now.set(self._run_txt)
        self._banner_paint()

    def _banner_set(self, text, tip="", verdict=None, ident=None):
        """認碟結果。0.184（12-19「統一待測物 nvme ssd 資訊位置」「若有出現 fail，待測物即時資訊也會跟著變，非 fail 還出現認到碟資訊」）：
        碟的資訊（型號／SN／容量／FW／速度）→ 待測物那一列最右邊的「待測 SSD」（五個工具同一個位置：dutinfo.py；
        FAIL／掉碟整塊紅、之後又認到 → 回到碟的資訊）；頂列橫幅 = 判定標籤＋判定（測試中前面加目前 case），不重複寫碟的資訊。
        text None → 還沒認碟（依 ④ 自動認碟開／關給提示）"""
        if getattr(self, "lb_banner", None) is None:
            return
        from .nvmehost import LINE_SEP
        hint = None
        if text is None:
            on = bool(self.v["nvme_on"].get()) if "nvme_on" in self.v else False
            hint = "尚未認碟（跑 ARB 後自動 rescan，或按「檢查」立刻 rescan）" if on else "自動認碟沒開（④ 勾「自動認碟」才會每個 case 認碟）"
            verdict, tip = None, ""
        di = getattr(self, "dutinfo", None)
        if di is not None:
            if text is None:
                di.show("off", hint)
            elif verdict == "FAIL":                      # 原因整句（掉盤、未認到碟…）
                di.show("fail", text.replace(LINE_SEP, " · "), tip)
            else:                                        # 碟的資訊（判定寫在橫幅，不重複）
                di.show("ok", ident or text.replace(LINE_SEP, " · "), tip)
        if verdict == "FAIL" and self.cap is not None and self.cap.running:
            self._flow_bad = True                        # 流程條最後標 ✗
        short = hint if text is None else (text.split(LINE_SEP)[-1].strip() if LINE_SEP in text else text)
        self._banner_verdict, self._banner_tip = (short, verdict), tip or text or hint
        self.v_banner_t.set(_dt.datetime.now().strftime("%H:%M:%S") if verdict else "")
        self._banner_paint()

    def _banner_paint(self):
        if getattr(self, "lb_banner", None) is None:
            return
        short, verdict = getattr(self, "_banner_verdict", ("", None))
        run = getattr(self, "_run_txt", "")
        text = (run + (f"｜{short}" if verdict == "FAIL" and short else "")) if run else short
        fg, bg = {"PASS": PASS_C, "FAIL": FAIL_C, "WARN": ("#7d4e00", "#fff8c5")}.get(verdict, ("#24292f", "#F6F8FA"))
        tag = {"PASS": PASS_C[0], "FAIL": FAIL_C[0], "WARN": "#9a6700"}.get(verdict, "#57606A")
        self.v_banner.set(text)
        self.lb_banner.configure(fg=fg, bg=bg)
        self.lb_banner_t.configure(bg=bg)
        self.banner.configure(bg=bg, highlightbackground=tag)
        self.lb_banner_tag.configure(bg=tag, text={"PASS": "✓ 認碟 OK", "FAIL": "✗ 認碟 FAIL", "WARN": "⚠ 認碟 WARN"}.get(verdict, "測試中" if run else "NVMe 認碟"))

    def _dut_bar(self):
        """12-07 使用者：「Dual scope 多一個案子 容量 版本輸入（跟 All in Test 一樣）爾後帶入報告內」→
        跟 All in Test 主視窗最上方同一排：型號（案子）／容量／PCBA 版本（下拉讀 pcba_matrix，可手打）／測試人員，
        記住上次輸入；開始擷取時寫進 run_info.json，報告表頭「受測裝置」「測試資訊」帶出（欄名同 All in Test reporthdr）。"""
        eqb = ttk.Frame(self, padding=(10, 0, 10, 4))
        eqb.pack(fill="x")
        self.dut_bar = eqb
        big = (self.fam, 12)                                       # All in Test 11-14：這排字「要大點」
        try:
            who = os.getlogin()
        except Exception:  # noqa: BLE001
            who = os.environ.get("USERNAME", "")
        for k, default in (("dut_model", ""), ("dut_cap", ""), ("dut_rev", ""), ("operator", who)):
            self.v.setdefault(k, tk.StringVar(self, value=default))
        self.ent_dut = {}
        for k, lab, w in (("dut_model", "型號", 16), ("dut_cap", "容量", 7), ("dut_rev", "PCBA 版本", 5), ("operator", "測試人員", 10)):
            ttk.Label(eqb, text=lab, foreground="#57606a", font=big).pack(side="left", padx=(8 if k == "dut_model" else 10, 2))
            if k == "dut_rev":
                ent = ttk.Combobox(eqb, textvariable=self.v[k], width=w, font=big)

                def _revs(ent=ent):
                    try:
                        from u2core import pcbamatrix as PMX
                        ent["values"] = PMX.revisions()
                    except Exception:  # noqa: BLE001
                        pass
                _revs()
                ent["postcommand"] = _revs
            else:
                ent = ttk.Entry(eqb, textvariable=self.v[k], width=w, font=big)
            ent.pack(side="left")
            self.ent_dut[k] = ent
            self.v[k].trace_add("write", lambda *_a: self.after_idle(self.autosave))
        # 12-09 使用者：「請把環境照片改進去」→ 跟 All in Test 主視窗同一組（共用元件 u2core.envphoto.controls，
        # 放在測試人員後面）；照片 base64 內嵌進報告「測試環境照片」段落（write_summary 本來就有這段）
        try:
            from u2core import envphoto as _EP
            self.envphoto_ctl = _EP.controls(eqb, font=big)
            self.envphoto_ctl.pack(side="left", padx=(12, 0))
            self.Tip(self.envphoto_ctl, "加入測試環境照片（jpg／png／bmp，可多張）→ 擷取完的報告、或按「📄 匯出 HTML」重產時帶入。\n"
                                        "照片只在這次程式執行期間保留；點「已選 N 張」看縮圖、改說明、移除單張。")
            nl = getattr(self.envphoto_ctl, "nlab", None)
            if nl is not None:                            # 0.117：① 的照片面板拿掉 → 縮圖／說明／移除改由這裡開
                nl.configure(cursor="hand2")
                nl.bind("<Button-1>", lambda _e: self.photo_manager())
        except Exception:  # noqa: BLE001  （All in Test 版本太舊沒有 controls）
            self.envphoto_ctl = None
        # 0.117（12-10 使用者：「實測環境圖旁多一個連線接線圖操作說明，點開後彈開視窗說明」）
        self.btn_wiring = ttk.Button(eqb, text="連線接線圖操作說明…", command=self.show_wiring)
        self.btn_wiring.pack(side="left", padx=(8, 0))
        # 0.184（12-19「統一待測物 nvme ssd 資訊位置」）：待測 SSD 放在待測物這一列最右邊（五個工具同一個位置、同一個樣子：dutinfo.py）；
        #   「檢查」= 立刻 rescan（同 ④ 的 ↻）
        from . import dutinfo as DI
        self.dutinfo = DI.DutInfo(eqb, self.fam, bg=ttk.Style(self).lookup("TFrame", "background") or "#FFFFFF", check=self._dut_check)
        self.dutinfo.pack(side="right", fill="x", expand=True, padx=(16, 0))
        self.Tip(self.btn_wiring, "開視窗：依目前 ② Test ID／DUT 規格、③ 通道、④ PWR_SW 設定畫的儀器連線圖＋一步一步接線說明。\n"
                                  "每次 ⚡ ARB＋擷取 也會畫一張存進整輪資料夾（接線圖.svg），HTML 報告「測試環境照片」第一張就是它，"
                                  "「加入實測環境圖…」加的實拍照片接在後面。")
        self.Tip(self.ent_dut["dut_model"], "案子／型號（例 PJ2、EQ1），帶進報告表頭「受測裝置」")
        self.Tip(self.ent_dut["dut_cap"], "容量（例 960G、32T），帶進報告表頭「受測裝置」；PJ2 的 PLP 設計值依容量選儲能電容"
                 "（960G／4T 10 × 56 µF、240G／480G／2T 10 × 47 µF），空白用認碟讀到的容量")
        self.Tip(self.ent_dut["dut_rev"], "PCBA 版本（例 A1；下拉讀 All in Test 的 pcba_matrix，也可以手打）")

    def dut_manual(self):
        """→ {"model", "cap", "pcba_rev", "operator"}（報告用；空白照存）"""
        g = lambda k: (self.v[k].get().strip() if k in self.v else "")   # noqa: E731
        return {"model": g("dut_model"), "cap": g("dut_cap"), "pcba_rev": g("dut_rev"), "operator": g("operator")}

    # ------------------------------------------------------------------ 設定自動儲存
    def _env_temps_mig(self, saved):
        """0.174：存檔的溫度點是 0.143–0.173 的舊預設 0/25/38/50、又沒勾「啟動溫箱環溫測試」→ 改成 25（只做一次）。
        0.174 起沒勾＋多個溫度點 = 每個溫度開始前跳確認窗（人工設溫，同 PLP-MISC-IO-Lite）；以前沒勾只跑一輪 → 換成 25 跑法不變。
        有勾自動控溫、或使用者自己改過的溫度點 → 不動"""
        from .envcard import TEMPS_DEF, TEMPS_OLD_DEF, parse_temps
        env = getattr(self, "env", None)
        if env is None or saved is None or parse_temps(saved) != parse_temps(TEMPS_OLD_DEF) or env.v_on.get() == "1":
            return
        self.v["cham_temps"].set(TEMPS_DEF)
        self.after(1500, lambda: self.log(
            f"🌡 溫度點 {TEMPS_OLD_DEF} → {TEMPS_DEF}（0.174：沒勾「啟動溫箱環溫測試」時，多個溫度點會每點跳確認窗、人工設溫，"
            f"同 PLP-MISC-IO-Lite；4 corner 用溫箱時再填 {TEMPS_OLD_DEF}）"))

    def _load_settings(self):
        p = self._settings_file
        if not p or p == "-":
            return
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self._hv_saved = {k: d[k] for k in ("scope_vdiv", "scope_names", "scope_roles", "scope_hv_time") if k in d}
        for k in SAVE_KEYS:
            if k in d and k in self.v:
                try:
                    self.v[k].set(d[k])
                except (tk.TclError, ValueError):
                    pass
        for k, val in (d.get("arb_params") or {}).items():
            if k in self.v:
                if str(val).strip() == ARB_OLD_DEFAULTS.get(k):    # 0.116：存的是舊預設 → 用新預設（使用者沒改過）
                    continue
                try:
                    self.v[k].set(val)
                except (tk.TclError, ValueError):
                    pass
        if d.get("env_temps") != ENV_TEMPS_V and "cham_temps" in self.v:   # 0.174：沒勾自動控溫＋多個溫度 = 每點人工設溫（同 Lite）
            self._env_temps_mig(d.get("cham_temps"))
        if d.get("relay_map") != RELAY_MAP_V and "rl_sw_ch" in self.v:   # 0.142：繼電器板改 CH1 PS_ON#／CH4 PWR_SW（COM–NO）
            self.v["rl_sw_ch"].set(PWRSW_CH_DEF)
            if "rl_sw_wr" in self.v:
                self.v["rl_sw_wr"].set(PWRSW_WR_DEF)
        if "arb_end" in self.v:                          # 0.117：舊設定「輸出 OFF」「維持最後電壓」→ 新選項文字
            self.v["arb_end"].set(END_OPTS[{"off": 0, "nominal": 1, "keep": 2}[end_key(self.v["arb_end"].get())]])
        mt = re.match(r"\s*C(\d+)\s*(\S*)", str(d.get("trig_src", "")))
        if mt and 1 <= int(mt.group(1)) <= NCH[MASTER_DEF]:          # 12-04 接線改過：名字跟現在接線走
            c = int(mt.group(1))
            now = NAMES[MASTER_DEF][c - 1]
            self.v["trig_src"].set(f"C{c}  {now}")
            if mt.group(2) and mt.group(2) != now:                   # 這個通道換了訊號 → 準位改成新訊號的 50 %
                vn = self._trig_vnom(now)
                if vn:
                    self.v["trig_level"].set(f"{vn * 0.5:g}")
        if str(d.get("arb_lb", "")).strip().upper() in ("VIN 12V", "VIN"):   # 12-02 起 CH3 標籤不帶電壓
            self.v["arb_lb"].set(f"CH{self._arb_sel_ch()}")
        self.v["ps_volt"].set("0")                    # 電源手動每次開程式都從 0 V 開始（不沿用上次）
        if isinstance(d.get("arb_custom"), dict):
            self._custom_set(d["arb_custom"])
        if isinstance(d.get("case_ovr"), dict):
            self._case_ovr = {k: dict(v) for k, v in d["case_ovr"].items() if isinstance(v, dict) and v}
            self._case_n.update({k: d.get("case_n", {}).get(k) for k in self._case_ovr})
        try:
            self._ff_pick("M2", init=True)                    # 0.117：每次開程式預設 M.2（上次 U.2 → 參數改回 M.2）
        except Exception:  # noqa: BLE001
            pass
        try:
            self._style_ch_btns()
            self._pick_tpl(self.v["arb_tpl"].get() or "SV3", keep_slope=True)
            self._sync_trig_level()
            self._nvme_toggle(start=False)
        except Exception:  # noqa: BLE001
            pass

    def autosave(self):
        p = self._settings_file
        if not p or p == "-":
            return
        d = {}
        for k in SAVE_KEYS:
            if k in self.v:
                try:
                    d[k] = self.v[k].get()
                except tk.TclError:
                    pass
        try:
            d["arb_custom"] = self._custom_get().to_dict()
        except Exception:  # noqa: BLE001
            pass
        # 12-04：Test ID 參數（VIN 標稱、t1、margin %…）也存，重開程式不再變回預設（之前 VIN 每次回到 12）
        d["arb_params"] = {k: var.get() for k, var in self.v.items()
                           if k.startswith("arb_") and k.count("_") >= 2 and k.split("_")[1] in self._T.FIELDS}
        # 12-04 使用者：「示波器 SCALE H/V 請吃 ScopeWaveSaver 最後設定」→ All in Test tool（u2core.swshv）讀這份：
        #   最後讀回／Auto scale 後的每通道 V/div、Offset（主、輔）＋通道名稱；H（T/div、Delay）在上面的 tdiv／delay／tdiv_s／delay_s
        vh = getattr(self, "scope_vhold", {}) or {}
        if vh:
            d["scope_vdiv"] = {m: [{k: r.get(k) for k in ("ch", "vdiv", "offset")} for r in rows]
                               for m, rows in vh.items()}
            d["scope_names"] = {m: list(NAMES.get(m, [])) for m in vh}
            d["scope_roles"] = {"master": self.master_model.get(), "slave": SLAVE_DEF}
            d["scope_hv_time"] = getattr(self, "_vhold_time", "") or time.strftime("%Y-%m-%d %H:%M:%S")
        else:                                            # 這次開程式還沒讀回 → 保留上次存的（不要被蓋掉）
            d.update(getattr(self, "_hv_saved", {}) or {})
        d["relay_map"] = RELAY_MAP_V                    # 0.142：PWR_SW 通道已照新接法（之後使用者改的照存）
        d["env_temps"] = ENV_TEMPS_V                    # 0.174：溫度點舊預設已換過（之後使用者改的照存）
        d["case_ovr"] = {k: v for k, v in getattr(self, "_case_ovr", {}).items() if v}
        d["case_n"] = {k: self._case_n.get(k) for k in d["case_ovr"]}
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    # ------------------------------------------------------------------ 版面
    def _build(self):
        try:
            from u2core.ui import Tip, UnifiedBody
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"需要 All in Test tool 的 u2core（設 U2_TOOL_DIR）：{e}")
        self.Tip = Tip
        # ---- 工具列：每頁一個主要按鈕（⚡ ARB＋擷取），停止白底紅字
        bar = ttk.Frame(self, padding=(10, 8, 10, 4))
        bar.pack(fill="x")
        self.btn_arb = ttk.Button(bar, text="⚡ ARB＋擷取", style="Start.TButton", width=14, command=self.start_arb_capture)
        self.btn_arb.pack(side="left")
        self.btn_stop = ttk.Button(bar, text="■ 停止", style="Stop.TButton", state="disabled", width=10, command=self.stop_capture)
        self.btn_stop.pack(side="left", padx=6)
        self.btn_go = ttk.Button(bar, text="▶ 只擷取（不跑 ARB）", width=18, command=self.start_capture)
        self.btn_go.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="⛔ N6705 安全中止", style="Stop.TButton", width=16, command=self.psu_abort).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="📷 存上下實圖", width=13, command=lambda: self.do_save()).pack(side="left", padx=(0, 6))
        # 12-04 使用者：「做一個讀回儀器設定，因為會人工設好」→ 頂列也放一顆；開始擷取前也會自動讀回一次
        b_rd = ttk.Button(bar, text="⇩ 讀回儀器設定", width=14, command=lambda: self.read_hv())
        b_rd.pack(side="left", padx=(0, 6))
        self.Tip(b_rd, "兩台示波器目前的設定讀回 UI：主／輔 T/div、Delay，主觸發通道／準位／斜率，各通道 V/div／Offset"
                       "（擷取後照這組還原，不做 Auto scale）。按 ▶ 開始時也會先自動讀回一次，人工在示波器上調好的不會被蓋掉。")
        self.btn_html = ttk.Button(bar, text="📄 匯出 HTML", width=13, command=self.export_html)
        self.btn_html.pack(side="left", padx=(0, 6))
        # 0.143（12-16「啟動溫箱環溫測試要明顯直覺設定」「測試過程多一個目前溫箱溫度/SMART溫度」）：頂列溫度標籤——
        #   勾了「啟動溫箱環溫測試」的溫度點、目前溫箱 PV（設定值）、最近一次認碟的 SMART 溫度；有才出現，點一下打開 ②（0.184 起溫度卡在 ② 裡）
        self.v_cham_chip = tk.StringVar(self, value="")
        self.lb_cham_chip = tk.Label(bar, textvariable=self.v_cham_chip, font=(self.fam, 11, "bold"), fg="#BC4C00", bg="#FFF1E5",
                                     padx=8, pady=3, cursor="hand2", highlightthickness=1, highlightbackground="#FB8F44")
        self.lb_cham_chip.bind("<Button-1>", lambda _e: self._apply_fold(unfold="env"))
        self.Tip(self.btn_html, "重產 HTML 報告（檔名同資料夾「TestIDn_SV item_案子_容量_版本_日期.html」，含目前加入的測試環境照片）：先選要重產的整輪資料夾（預設最近一次擷取），\n"
                                "可以選搬到別處的舊資料夾（例 PJ2_EVT_test_2026\\960GB\\TestID10_…）。")
        self._last_run = ""
        self.lb_v = tk.Label(bar, text="已同步" if self.demo else "未連線", font=(self.fam, 15, "bold"),
                             fg=(PASS_C if self.demo else ERR_C)[0], bg=(PASS_C if self.demo else ERR_C)[1], width=8)
        self.lb_v.pack(side="right")
        ttk.Label(bar, text="主 / 輔觸發", style="U.Muted.TLabel").pack(side="right", padx=4)
        from . import screenfit as SF
        self.btn_scale = SF.menubutton(bar, self)
        self.btn_scale.pack(side="right", padx=(0, 12))
        Tip(self.btn_scale, lambda: SF.describe(self) + "\n選「自動」= 依螢幕實際像素縮放（1920×1080 = 100 %）；改了重新開啟後生效")
        Tip(self.btn_arb, "輔 arm → 主 arm → N6705 下載 ② 的 ARB → OUTP ON → *TRG → 等主觸發 → 讀 / 存；"
                          "Test ID 逐 case 一次 ARB、自訂 ARB 每次擷取跑一次。沒觸發 → 強制擷取存波形；每次擷取後自動 Auto scale")
        Tip(self.btn_go, "不動 N6705，兩台 arm 後等 DUT 上／下電觸發；次數在 ③")
        Tip(self.btn_html, "每次擷取結束會自動在 run 資料夾產生 HTML 報告（例「TestID3_Voltage ramp_PJ2_960G_A1_20261210.html」，單一檔、圖內嵌）；"
                           "這顆重產最近一次的報告並用瀏覽器打開")
        bar2 = ttk.Frame(self, padding=(10, 0, 10, 2))
        bar2.pack(fill="x")
        self.v_status = tk.StringVar(self, value="連線中…")
        lb_st = ttk.Label(bar2, anchor="e", foreground="#0969da", width=44)   # 0.184：固定寬（長路徑不把流程條、測試時間擠掉）
        from .flowbar import fit_label
        fit_label(lb_st, self.v_status, hover=False)    # 0.186（12-19「文字顯示不完整」）：放不下 → 長路徑縮短、後面「…」
        lb_st.pack(side="right")
        self.lb_status = lb_st
        self.Tip(lb_st, lambda: (self.v_prog.get() or self.v_status.get()) if self._testing() else self.v_status.get())   # 擷取中：完整進度
        if self.demo:
            ttk.Label(bar2, text="【示範模式 · 模擬示波器】", foreground="#9a6700").pack(side="left")
        # 0.184（12-19 使用者：「統一測試流水bar（含各phase test status）」「測試時間+預估完成時間」）：同四個 Lite 的第二列——
        #   流程條（flowbar.py，五個工具同一份：每一段 ✓ 完成／▶ 進行中／待測／✗ 出錯／■ 停止）＋測試時間／預估完成；
        #   「觸發：…」燈條拿掉（就是流程條的「arm／等觸發」那段），N6705 輸出燈條留著（輸出 ON 要一眼看到）
        from .flowbar import FlowBar
        self._trig_state, self._psu_state = "idle", "—"
        self.v_trig_bar, self.v_psu_bar = tk.StringVar(self, value="觸發：待命"), tk.StringVar(self, value="N6705：未連線")
        self.trig_bar = self.psu_bar = None
        lit = ttk.Frame(bar2)
        lit.pack(side="right", padx=(12, 16))
        try:
            from u2core.breathbar import BreathBar
            ttk.Label(lit, textvariable=self.v_psu_bar, style="U.Muted.TLabel").pack(side="left", padx=(0, 6))
            bb = BreathBar(lit, state=lambda: self._psu_state)
            bb.configure(width=110)
            bb.pack(side="left")
            self.psu_bar = bb
        except Exception as e:  # noqa: BLE001
            print(f"⚠ 燈條載入失敗（u2core.breathbar）：{e}")
        self.v_time = tk.StringVar(self, value="")
        self.lb_time = ttk.Label(bar2, textvariable=self.v_time, foreground="#0B78B0", font=(self.fam, 11, "bold"))
        self.lb_time.pack(side="right", padx=8)
        self.Tip(self.lb_time, "測試時間＋預估完成時間：每個 case 先用預估值，跑完第一個之後改用這次實際的平均；排程 → 全部 Test ID 跑完的時間")
        self.v_flow_cnt = tk.StringVar(self, value="")
        ttk.Label(bar2, textvariable=self.v_flow_cnt, font=(self.fam, 10, "bold")).pack(side="left", padx=(8, 0))
        self.flow = FlowBar(bar2, (self.fam, 10, "bold"))
        self.flow.pack(side="left", fill="x", expand=True, padx=10)
        self._flow_seen = set()
        self.after(1500, self._psu_out_tick)
        self._nvme_banner()
        self._run_strip()
        self._dut_bar()
        self._banner_set(None)                            # 0.184：待測 SSD 一開始就有提示

        # 版型例外：左設定 / 右兩台實圖並排（不用 v9 切換列）
        from u2core import pagetpl
        if not getattr(pagetpl, "_ws_patched", False):
            _orig = pagetpl.install
            pagetpl.install = lambda b, _o=_orig: None if getattr(b, "_no_tpl", False) else _o(b)
            pagetpl._ws_patched = True
        body = UnifiedBody(self, left_ratio=1125 / 1920, monitor=True, monitor_title="Abnormal VIN test 執行監看")
        body._no_tpl = True
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.body = body
        self._conn(body)
        self._fold_conn(body)
        page = body.page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        from .foldui import FoldStack
        stack = FoldStack(page, store=self.ui_store, group="left")
        stack.grid(row=0, column=0, sticky="nsew")
        self.left_stack = stack
        self._arb_card(self._left_card("arb", "N6705 ARB 設定（Test ID 或自訂）", 2))
        self._trigger(self._left_card("trig", "觸發＋擷取（主觸發、時基、次數、存檔）", 3))
        self._nvme_card(self._left_card("nvme_cfg", "測試主機：自動認碟＋重開／關機（PWR_SW）", 4))   # 0.142：OS 切換等收進「更多」
        self._env_card(self.env_box)                      # 0.184：溫度卡在 ② Test ID 下面（以前是 ⑤）
        self.folds["env"] = self.folds["arb"]             # 舊名：展開「env」= 展開 ②
        self.after(1200, self._inst_tick)                 # 0.184：① 12 項的燈與短狀態
        self._monitor(body)
        self._right_off = not RIGHT_PANE                  # 0.117：右半部拿掉，左邊設定佔滿整個寬度
        if self._right_off:
            try:
                body.pw.forget(body.right)
            except tk.TclError:
                pass
            body._sash_done = True
        self.after(200, self._restore_sashes)
        self.after(400, lambda: self.body.pw.bind("<ButtonRelease-1>", lambda _e: self._persist_sash(), add="+"))

    def _left_card(self, key, title, num, default_open=True):
        from .foldui import FoldCard, numbered
        c = FoldCard(self.left_stack, key, numbered(num, title), store=self.ui_store,
                     default_open=default_open, tip=getattr(self, "Tip", None))
        self.left_stack.add(c)
        self.folds[key] = c
        return c.body

    def _fold_conn(self, body):
        from .foldui import adapt_section
        box = getattr(body.conn, "master", None)
        if box is None:
            return
        st = adapt_section(box, "conn", "① 儀器連線", store=self.ui_store, tip=getattr(self, "Tip", None))
        if st:
            self.folds["conn"] = st

    def _restore_sashes(self):
        sp = self.ui_store.sash("left_right")
        if not sp or not hasattr(self, "body") or getattr(self, "_right_off", False):
            return
        self.body._sash_done = True
        try:
            self.body.pw.sashpos(0, int(sp))
        except tk.TclError:
            pass

    def _persist_sash(self):
        if getattr(self, "_right_off", False):
            return
        try:
            self.ui_store.set_sash("left_right", self.body.pw.sashpos(0))
        except tk.TclError:
            pass

    def _apply_fold(self, fold="", unfold=""):
        """測試 / 截圖：強制收合或展開（key：conn,arb,trig,nvme_cfg,shots,railt,saved,nvme）"""
        for s, on in ((fold, False), (unfold, True)):
            for k in [x.strip() for x in (s or "").split(",") if x.strip()]:
                f = self.folds.get(k)
                if f is None:
                    continue
                if hasattr(f, "set_open"):
                    f.set_open(on)
                elif isinstance(f, dict) and "set_open" in f:
                    f["set_open"](on)

    # ------------------------------------------------------------------ ① 儀器連線
    def _conn(self, body):
        """① 單列狀態條：色點＋型號；位址收進 ⚙。測試主機（w2agent／u2agent）開程式就自動連線。"""
        from u2core.ui import Dot
        from .n6705 import DEF_ADDR
        self.rows, self.st_var, self.idn_var, self.bg_warn = {}, {}, {}, {}
        for m in (MASTER_DEF, SLAVE_DEF):
            self._sv(f"addr_{m}", ADDR[m])
        self._sv("addr_N6705", DEF_ADDR)
        self._sv("addr_T3AFG", "AUTO")                   # 0.144 Test ID 7 雜訊注入（AUTO = USB 自動找）
        # 0.184（12-19 使用者：「一起把所有的lite 這面排列方式統一」，選「全部列一樣的儀器」、範圍含 ScopeWaveSaver）：
        #   五個工具同一份 12 項、同順序（instrow.INST）；這個工具用不到的灰點灰字「不用」。狀態字短寫（12 項放一列），
        #   完整說明（型號、IDN、角色、斷線原因）在滑鼠提示；原本的長狀態照樣存在 st_var（log／測試用）
        from .instrow import INST, OFF_FG
        strip = ttk.Frame(body.conn)
        strip.pack(fill="x", pady=(0, 2))
        self.inst_strip = strip
        items = ((MASTER_DEF, "主"), (SLAVE_DEF, "輔"), ("N6705", "ARB"), ("T3AFG", "雜訊"))
        for m, _r in items:
            self.st_var[m] = tk.StringVar(self, value="連線中…")
            self.idn_var[m] = tk.StringVar(self, value="")
        self.v_host_name = tk.StringVar(self, value="測試主機")
        self.st_var["Host"] = tk.StringVar(self, value="連線中…")
        # 0.144：T3AFG 只有 Test ID 7（Noise on VIN）用 → 選 Test ID 7 才連線（平常不在背景一直重試）
        self.st_var["T3AFG"].set("Test ID 7 才連")
        model = {"scope": MASTER_DEF, "scope2": SLAVE_DEF, "linux": "Host", "n6705": "N6705", "fg": "T3AFG"}
        self.inst_chip, self.inst_name, self.inst_txt = {}, {}, {}
        for k, name in INST:
            chip = ttk.Frame(strip)
            chip.pack(side="left", padx=(0, 12))
            dot = Dot(chip, size=12)
            dot.pack(side="left", padx=(0, 4))
            nm = tk.Label(chip, text=name, font=(self.fam, 10, "bold"), bg=ttk.Style(self).lookup("TFrame", "background") or "#FFFFFF")
            nm.pack(side="left")
            self.inst_txt[k] = tk.StringVar(self, value="")
            tk.Label(chip, textvariable=self.inst_txt[k], font=(self.fam, 10), fg=OFF_FG,
                     bg=nm.cget("bg")).pack(side="left", padx=(4, 0))
            self.inst_chip[k], self.inst_name[k] = chip, nm
            m = model.get(k, k)
            self.rows[m] = type("Chip", (), {"dot": dot, "model": m})()
            self.Tip(chip, lambda k=k: self._inst_tip(k))
        self.host_chip = self.inst_chip["linux"]
        ttk.Button(strip, text="⚙ 位址…", style="U.Small.TButton", command=self._conn_dialog).pack(side="right")
        warn = ttk.Frame(body.conn)
        warn.pack(fill="x")
        for m, _r in items:
            self.bg_warn[m] = tk.Label(warn, text="", fg=FAIL_C[0], bg=FAIL_C[1], font=(self.fam, 9), padx=5)
        # 0.117（12-10 使用者：「加入實測環境圖 有兩處重複」「留上面那個」）：① 裡的照片面板拿掉，只留頂列（待測物列）那組；
        # 縮圖／說明／移除單張 → 點頂列「已選 N 張」開視窗（同一個 u2core.envphoto.panel、同一份清單）
        self.envphoto_panel = None

    INST_ROLE = {MASTER_DEF: "MASTER 主（觸發）", SLAVE_DEF: "SLAVE 輔", "N6705": "ARB 電源",
                 "T3AFG": "Test ID 7 Noise on VIN 雜訊注入（經 AC ripple board 把正弦疊到 VIN；選 Test ID 7 才自動連線）"}

    def _inst_state(self, k):
        """① 一項的狀態 → (used, 短字)：used None = 這個工具／這個 Test ID 用不到（灰「不用」）；True／False = 綠／黃燈"""
        from u2core import chamberpanel as CP
        demo = bool(self.demo)
        link = {"scope": MASTER_DEF, "scope2": SLAVE_DEF, "n6705": "N6705", "fg": "T3AFG"}.get(k)
        if link is not None:
            if k == "fg" and not (self.v.get("arb_tpl") is not None and self.v["arb_tpl"].get() == "SV7"):
                ln = self.links.get("T3AFG") if hasattr(self, "links") else None
                if not (ln is not None and getattr(ln, "up", False)):
                    return None, ""                      # 只有 Test ID 7 用
            st = self.st_var[link].get()
            if st.startswith("已連線"):
                return True, "模擬" if demo else "已連線"
            if "斷線" in st:
                return False, "斷線"
            return False, "連線中"
        if k == "linux":
            if demo:
                return True, "模擬"
            L = getattr(self, "pclink", None)
            st = L.linux_state() if L is not None else "off"
            return (True, "已連線") if st == "ok" else (False, "斷線") if st == "lost" else (False, "等開機")
        env = getattr(self, "env", None)
        if k == "temp":
            if env is None:
                return False, "未連線"
            if env.dev is not None:
                return True, "模擬" if getattr(env.dev, "sim", False) else "已連線"
            if env.v_on.get() != "1" and not env._gl_busy:
                return None, ""                          # 0.184：沒勾溫箱、GL840 也沒連 → 卡片收起，這項不用
            return False, "連線中" if env._gl_busy else "未連線"
        if k == "cham":
            if env is None or env.v_on.get() != "1":
                return None, ""                          # 沒勾「啟動溫箱環溫測試」
            ch = env._ch()
            return (True, "模擬" if getattr(ch, "simulate", False) else "已連線") if ch is not None else (False, "未連線")
        if k == "relay":
            from . import hostpower as HP
            sw = HP.ch_override(self.v["rl_sw_ch"].get()) if "rl_sw_ch" in self.v else None
            if sw is None and self._c4_relay_ch() is None:
                return None, ""                          # PWR_SW、C4 訊號都選「無」
            return (True, "模擬") if demo else (False, "動作時連")
        return None, ""                                  # LW-9642、LCR、Binho、DUT UART：這個工具沒有

    def _inst_tip(self, k):
        from .instrow import FULL, off_tip
        used, _t = self._inst_state(k)
        if used is None:
            why = {"fg": "（只有 Test ID 7 用）", "cham": "（沒勾「🌡 啟動溫箱環溫測試」）",
                   "relay": "（④ PWR_SW、C4 訊號都選「無」）"}.get(k, "")
            return off_tip(k, "Abnormal VIN Test ") + why
        m = {"scope": MASTER_DEF, "scope2": SLAVE_DEF, "n6705": "N6705", "fg": "T3AFG"}.get(k)
        if m is not None:
            return "　".join(x for x in (f"{FULL[k]}（{m}）", self.INST_ROLE.get(m, ""), self.st_var[m].get(), self.idn_var[m].get()) if x)
        if k == "linux":
            return self._host_tip_text()
        if k == "relay":
            return ("USB 繼電器板：每次動作（PWR_SW 開關機、C4 訊號切換）才開，平常不佔著；"
                    "有沒有接好按 ④「💡 PWR_SW」或「💡 C4 切換」確認")
        if k == "temp" and getattr(self, "env", None) is not None:
            return FULL[k] + "　" + self.env.v_gl_st.get()
        return FULL[k]

    def _fold_rows(self):
        """測試中收起來的設定列：② 的輸出通道、電源手動、溫度卡、Test ID 參數、示波器通道、Test ID 排程
        （DUT 規格、Test ID 按鈕、case 表留著）"""
        env = getattr(self, "env", None)                  # 溫度在控或 GL840 連著 → 溫度卡是看狀態用的，測試中留著
        live = env is not None and (env.v_on.get() == "1" or env.dev is not None)
        return [w for w in (getattr(self, "arb_chrow", None), getattr(self, "arb_pr", None), None if live else getattr(self, "env_box", None),
                            getattr(self, "arb_par", None), getattr(self, "lb_end", None) and self.lb_end.master,   # 結束／停止 → 那一列
                            getattr(self, "scope_strip", None), getattr(self, "sched_bar", None), getattr(self, "lb_sched_sum", None)) if w is not None]

    def _fold(self, run):
        """0.184（12-19 使用者：「開始測試後 dut 底下設定頁面自動收合，底下就可以放大點」，五個工具同一個做法：flowbar.fold_rows）：
        測試中（含排程中間、溫度點流程）② DUT 規格下面的設定收起來，case 表拿到高度；結束、停止、出錯 → 放回原位"""
        from .flowbar import fold_rows
        on = bool(run)
        if on == getattr(self, "_set_folded", False):
            return
        self._set_folded = on
        # ③ 觸發＋擷取（示波器）、④ 測試主機（自動認碟＋PWR_SW 設定）兩張卡也收（12-19「示波器通道子頁也要自動收合」
        #   「全面思考那些是可以開始測試後，收合起來的」）；① 儀器連線（看狀態）不收
        cards = [c for c in (self.folds.get("trig"), self.folds.get("nvme_cfg")) if c is not None]
        if on:
            self._set_saved = fold_rows(self._fold_rows(), True)
            self._cards_was_open = [c for c in cards if c.opened and c.win is None]
            for c in self._cards_was_open:
                c.set_open(False, notify=False)
        else:
            fold_rows(None, False, getattr(self, "_set_saved", None) or [])
            self._set_saved = []
            for c in getattr(self, "_cards_was_open", []):
                if not c.opened:
                    c.set_open(True, notify=False)
            self._cards_was_open = []

    def _testing(self):
        return bool((self.cap is not None and self.cap.running) or getattr(self, "_sched", None) is not None or getattr(self, "_temp_active", False))

    def _inst_tick(self):
        """每秒：① 12 項的燈與短狀態（只讀狀態，不做 I/O）"""
        from .instrow import DOT_OFF, DOT_OK, DOT_WAIT, INK, OFF, OFF_FG
        try:
            for k, chip in self.inst_chip.items():
                used, txt = self._inst_state(k)
                m = getattr(self.rows.get({"scope": MASTER_DEF, "scope2": SLAVE_DEF, "linux": "Host", "n6705": "N6705",
                                           "fg": "T3AFG"}.get(k, k)), "dot", None)
                if used is None:
                    txt, col, fg = OFF, DOT_OFF, OFF_FG
                else:
                    col, fg = (DOT_OK if used else (FAIL_C[0] if txt == "斷線" else DOT_WAIT)), INK
                if self.inst_txt[k].get() != txt:
                    self.inst_txt[k].set(txt)
                if self.inst_name[k].cget("fg") != fg:
                    self.inst_name[k].configure(fg=fg)
                if m is not None:
                    m.set(col)
            self._fold(self._testing())                   # 0.184：測試中 ② 設定列收合
            fl = getattr(self, "flow", None)              # 0.184：還沒測試也看得到流程（灰色，同 Lite；勾／不勾自動認碟跟著變）
            if fl is not None and not self._testing() and fl.now is None and tuple(self._flow_steps()) != fl.steps:
                fl.show(self._flow_steps(), None, False)
            self._scope_strip_paint()                     # 0.184：示波器通道小卡（換 Test ID 13 → 輔 C4 PWRDIS）
            self.after(1000, self._inst_tick)
        except tk.TclError:
            pass

    def _conn_dialog(self):
        if getattr(self, "_conn_win", None) is not None:
            try:
                if self._conn_win.winfo_exists():
                    self._conn_win.deiconify()
                    self._conn_win.lift()
                    return
            except tk.TclError:
                pass
        w = tk.Toplevel(self)
        w.title("儀器位址")
        w.transient(self)
        w.geometry(f"{min(1400, self.winfo_screenwidth() - 80)}x{min(960, self.winfo_screenheight() - 80)}+40+20")
        self._conn_win = w
        for m, title in ((MASTER_DEF, TITLE_M[MASTER_DEF]), (SLAVE_DEF, TITLE_M[SLAVE_DEF]),
                         ("N6705", "Keysight N6705（ARB 電源）"), ("T3AFG", "Teledyne T3AFG120（Test ID 7 雜訊注入）")):
            lf = ttk.LabelFrame(w, text=f" {title} ", padding=8)
            lf.pack(fill="x", padx=12, pady=4)
            r = ttk.Frame(lf)
            r.pack(fill="x")
            ttk.Label(r, text="VISA").pack(side="left")
            ttk.Entry(r, textvariable=self.v[f"addr_{m}"], width=56, font=("Consolas", 9)).pack(
                side="left", padx=6, fill="x", expand=True)
            if m == "T3AFG":                                 # 0.144：平常不連，這裡可以先連
                ttk.Button(r, text="連線", style="U.Small.TButton", command=lambda: self._fg_start(restart=True)).pack(side="left")
                ttk.Label(lf, text="AUTO = USB 自動找（Siglent／Teledyne T3AFG）；只有 Test ID 7 用，選 Test ID 7 時自動連線。"
                                   "連線時先關輸出（安全）",
                          style="U.Muted.TLabel").pack(anchor="w", pady=(4, 0))
            ttk.Label(lf, textvariable=self.idn_var[m], style="U.Muted.TLabel").pack(anchor="w", pady=(4, 0))
            if self.demo:
                ttk.Button(lf, text="模擬拔 USB 5 s（示範）", style="U.Small.TButton",
                           command=lambda m=m: self.sim_unplug(m, 5.0)).pack(anchor="w", pady=(4, 0))
        ttk.Button(w, text="關閉", command=w.destroy).pack(pady=10)

    def bg_result(self, model, task, ok, msg=""):
        """背景工作（對時 / Auto scale…）結果：成功只寫紀錄；失敗 → 紀錄 ＋ ① 該台下方紅字"""
        self.log(f"[{model}] {task}：{'OK' if ok else '失敗'}{('　' + msg) if msg else ''}")
        lb = self.bg_warn.get(model)
        if lb is None:
            return
        if ok:
            lb.pack_forget()
        else:
            lb.configure(text=f"⚠ {task}失敗：{msg}")
            lb.pack(side="left", padx=(8, 0))

    def log(self, text):
        line = f"{_dt.datetime.now():%H:%M:%S}  {text}"
        if threading.current_thread() is not threading.main_thread():
            self.q_ui.put(("log_line", line))
            return
        self._log_line(line)

    def _log_line(self, line):
        """紀錄只寫檔（桌面\\scope waveform\\scope_wave_saver.log），畫面不放紀錄視窗"""
        try:
            d = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "scope_wave_saver.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # ------------------------------------------------------------------ ② N6705 ARB 設定
    # 2026-12-02 使用者：「改 CH3 不帶電壓，用人工去設定 ARB 或調整 POWER SUPPLY VOLTAGE，DEFAULT 0V」→ 標籤只寫通道
    ARB_CH_LABEL = {1: "CH1", 2: "CH2", 3: "CH3", 4: "CH4"}
    ARB_TPL_BTNS = (
        ("SV3", "Test ID 3", "Voltage ramp", "▲", "#1a7f37"),
        ("SV4", "Test ID 4", "Power sequence", "⇅", "#1f6feb"),      # 12-09 使用者：「Power sequence 也加入」
        ("SV5", "Test ID 5", "Reset IC 階梯", "▤", "#8250df"),
        ("SV7", "Test ID 7", "Noise on VIN", "∿", "#9a6700"),     # 0.144：T3AFG／N6705 正弦注入 ＋ FFT
        ("SV10", "Test ID 10", "Voltage margin", "≡", "#0969da"),
        ("SV11", "Test ID 11", "Instant ON/OFF", "⚡", "#0550ae"),
        ("SV12", "Test ID 12", "Brownout", "▼", "#bc4c00"),
        ("SV13", "Test ID 13", "PWRDIS", "⏻", "#cf222e"),     # 12-09：N6705 打 PWRDIS；0.116：PWRDIS CH3、DUT VIN CH1
        ("CUSTOM", "自訂 ARB", "N6705 全部形狀", "✎", "#0077B3"),
    )

    def _arb_card(self, f):
        """② 輸出通道（CH1／CH3，進階 CH2／CH4）＋ Test ID 3／5／10／11／12 或自訂 ARB（ArbPanel）。"""
        from . import arbtpl as T
        self._T = T
        self._sv("arb_ch", "3")
        self._sv("arb_tpl", "SV3")
        self._arb_lb_by_ch = dict(self.ARB_CH_LABEL)
        self._sv("arb_lb", self._arb_lb_by_ch[3])
        for key, *_r in T.TEMPLATES:
            for k, _lbl, d, _u, _sw in T.FIELDS.get(key, []):
                self._sv(f"arb_{key}_{k}", d).trace_add("write", lambda *_: self._arb_changed())
        # -- DUT 規格（0.117，12-10 使用者：「增加 U2／M2 選單，spec U2 對比 EQ1、M2 對比 PJ2；VIN 電壓要對應不同 form factor」）
        #    每次開程式預設 M.2（不沿用上次：上次 U.2、這次插 M.2 會上 12 V）；選 M.2 時 N6705 任何設定 > 6 V 一律拒絕
        self._sv("ff_applied", "")
        self.v_ff = tk.StringVar(self, value="M2")
        ffr = ttk.Frame(f)
        ffr.pack(fill="x", pady=(0, 4))
        ttk.Label(ffr, text="DUT 規格", style="Trig.TLabel").pack(side="left", padx=(0, 8))
        self.ff_btns = {}
        for k in T.FF_ORDER:                              # 12-10 21:28「formfactor 改大」：兩行大字
            b = tk.Button(ffr, text=T.FF_BTN_TEXT[k], justify="center", font=(self.fam, self.FF_BTN_FONT, "bold"), width=16,
                          height=2, cursor="hand2", bd=3, relief="raised", padx=10, pady=4, command=lambda k=k: self._ff_pick(k))
            b.pack(side="left", padx=4, pady=3)
            self.ff_btns[k] = b
        self.v_ff_note = tk.StringVar(self, value="")
        self.lb_ff_note = ttk.Label(ffr, textvariable=self.v_ff_note, foreground="#57606a")
        self.lb_ff_note.pack(side="left", padx=(10, 0))
        # 0.133 的「⏱ 預估完成」（DUT 選項旁）→ 0.184 併進第二列的「測試時間＋預估完成」（同四個 Lite，不重複顯示）
        self.v_eta = tk.StringVar(self, value="")
        self.Tip(ffr, "選 DUT 規格 → 各 Test ID 的 VIN、Test ID 5 Reset 門檻／步階（含半掉電）、Test ID 10 margin %、"
                      "Test ID 12 case 5–10 dip 一次換好；報告 spec 對比 M.2 對 PJ2（MP5519／RT5147）、U.2 對 EQ1（SGM41664／R3150）。\n"
                      f"每次開程式預設 M.2；選 M.2 時 N6705 任何設定 > {T.M2_MAX_V:g} V 一律拒絕。")
        self._ff_style()
        # -- 輸出通道
        chrow = self.arb_chrow = ttk.Frame(f)
        chrow.pack(fill="x", pady=(2, 0))
        ttk.Label(chrow, text="輸出通道", style="Trig.TLabel").pack(side="left", padx=(0, 8))
        self.arb_ch_btns = {}
        for ch, sub in ((1, "CH1"), (3, "CH3")):
            self._arb_mk_ch_btn(chrow, ch, sub)
        ttk.Label(chrow, text="　標籤").pack(side="left", padx=(12, 0))
        ttk.Entry(chrow, textvariable=self.v["arb_lb"], width=12).pack(side="left", padx=4)
        # -- 電源手動（DC）：人工設定 N6705 輸出電壓，預設 0 V；開程式不動輸出
        pr = self.arb_pr = ttk.Frame(f)
        pr.pack(fill="x", pady=(6, 0))
        ttk.Label(pr, text="電源手動", style="Trig.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(pr, text="電壓").pack(side="left")
        ttk.Spinbox(pr, textvariable=self._sv("ps_volt", "0"), from_=0, to=60, increment=0.1, width=7,
                    font=("Consolas", 10)).pack(side="left", padx=(4, 2))
        ttk.Label(pr, text="V　限流").pack(side="left")
        ttk.Spinbox(pr, textvariable=self._sv("ps_curr", "5"), from_=0, to=20, increment=0.1, width=6,
                    font=("Consolas", 10)).pack(side="left", padx=(4, 2))
        ttk.Label(pr, text="A").pack(side="left")
        bset = ttk.Button(pr, text="⤒ 設定", style="U.Small.TButton", command=lambda: self.psu_dc(None))
        bset.pack(side="left", padx=(10, 0))
        self.Tip(bset, "停掉這個通道的 ARB（ABOR:TRAN）→ 設定電壓／限流，輸出狀態不變")
        bon = ttk.Button(pr, text="⏻ 輸出 ON", style="U.Small.TButton", command=lambda: self.psu_dc(True))
        bon.pack(side="left", padx=(6, 0))
        self.Tip(bon, "設定電壓／限流後打開輸出（選中的輸出通道）")
        ttk.Button(pr, text="輸出 OFF", style="U.Small.TButton", command=lambda: self.psu_dc(False)).pack(side="left", padx=(6, 0))
        self.v_ps_read = tk.StringVar(self, value="")
        ttk.Label(pr, textvariable=self.v_ps_read, font=("Consolas", 9), foreground="#0958d9").pack(side="left", padx=(10, 0))
        # -- 範本按鈕：5 個 Test ID ＋ 自訂
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(8, 2))
        self.arb_tpl_btns = {}
        for key, title, sub, icon, col in self.ARB_TPL_BTNS:
            b = tk.Button(bf, text=f"{icon}  {title}\n{sub}", justify="center", font=(self.fam, 11, "bold"), width=12,
                          height=2, cursor="hand2", wraplength=150, bd=3, relief="raised",
                          command=lambda key=key: self._pick_tpl(key))
            b.pack(side="left", padx=3, pady=2, fill="x", expand=True)
            b._sel_color = col
            self.arb_tpl_btns[key] = b
        self.Tip(self.arb_tpl_btns["CUSTOM"], "不限 Test ID：Step／Ramp／Staircase／Pulse／Trapezoid／Sine／Exponential／"
                                              "User Defined（點表）／Constant Dwell／Sequence，參數同 N6705 前面板；"
                                              "可匯入／匯出 N6705 CSV、存預設集")
        # -- 0.184（12-19 使用者：「把溫度移到上方」、選「照功耗 Lite 那張」）：溫度卡放在 Test ID 下面、參數上面（同四個 Lite）；
        #    0.143–0.183 是左邊最下面的 ⑤。內容在 _env_card 建（等 ④ 建好）
        self.env_box = ttk.Frame(f)
        self.env_box.pack(fill="x", pady=(6, 2))
        # -- 依範本切換：Test ID 參數＋case 表 ／ 自訂 ArbPanel
        self.arb_body = ttk.Frame(f)
        self.arb_body.pack(fill="x")
        self.arb_tid = ttk.Frame(self.arb_body)
        self.arb_par = ttk.Frame(self.arb_tid)
        self.arb_par.pack(fill="x", pady=(4, 0))
        self.v_n7 = tk.StringVar(self, value="")         # 0.144 Test ID 7 說明列（選 Test ID 7 才 pack）
        self.lb_n7 = ttk.Label(self.arb_tid, textvariable=self.v_n7, foreground="#9a6700", justify="left")
        TF.autowrap(self.lb_n7, pad=16)
        # -- case 表（2026-12-02 使用者：「這個不是很多個 test case」→ 每個 Test ID 的 case 一列，可勾選要跑哪些）
        cb_bar = ttk.Frame(self.arb_tid)
        cb_bar.pack(fill="x", pady=(4, 0))
        ttk.Label(cb_bar, text="Test case", style="Trig.TLabel").pack(side="left")
        self.v_case_sum = tk.StringVar(self, value="")
        ttk.Label(cb_bar, textvariable=self.v_case_sum, style="U.Muted.TLabel").pack(side="left", padx=(8, 0))
        self._loop_box(cb_bar)
        # 0.117（12-10 使用者：「測試時 test case 可以自動滾動往下拉並顯示目前測試 case」）：測試中這裡大字寫目前的 case
        self.v_case_now = tk.StringVar(self, value="")
        self.lb_case_now = tk.Label(cb_bar, textvariable=self.v_case_now, font=(self.fam, 12, "bold"),
                                    fg=ERR_C[0], bg=ERR_C[1], padx=8)
        self._case_revealed = None
        ttk.Button(cb_bar, text="全不選", style="U.Small.TButton", command=lambda: self._case_all(False)).pack(side="right")
        ttk.Button(cb_bar, text="全選", style="U.Small.TButton", command=lambda: self._case_all(True)).pack(side="right", padx=4)
        # 2026-12-02 使用者：「每個 test case arb 可匯出編輯跟匯入」
        bi = ttk.Button(cb_bar, text="還原全部", style="U.Small.TButton", command=self._case_ovr_clear)
        bi.pack(side="right", padx=(4, 12))
        self.Tip(bi, "所有 case 的 ARB 改回 Test ID 定義（清掉匯入／編輯）")
        # 0.100（12-10 使用者：「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）→ 預設 Excel 一個檔
        self.btn_case_imp = ttk.Button(cb_bar, text="⇧ 匯入…", style="U.Small.TButton", command=self._case_import)
        self.btn_case_imp.pack(side="right", padx=4)
        self.Tip(self.btn_case_imp, "選 Excel（每個 Test ID 一張工作表、一列一個點，依 Test ID＋Case 套回；全部 Test ID 的檔一次全部套回；"
                                    "舊的每個 case 一張工作表 Case01…也可以）；\n"
                                    "也可以選一個或多個 N6705 ARB CSV：檔名有 Case 編號（例 TestID11_Case03.csv）就套到那個 case，"
                                    "沒有編號時只選一個檔 → 套到目前點選的那一列")
        # 0.132（12-15 使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」）
        self.btn_case_exp_all = ttk.Button(cb_bar, text="⇩ 全部 Test ID…", style="U.Small.TButton",
                                           command=self._case_export_all)
        self.btn_case_exp_all.pack(side="right", padx=4)
        self.Tip(self.btn_case_exp_all, "全部 Test ID（3／4／5／10／11／12／13）的每個 case 存成一個 Excel：每個 Test ID 一張工作表，"
                                        "那個 Test ID 的所有 case 在同一張，一列 = 一個點（Test ID、Case、電壓 V、停留 s、Trigger）；\n"
                                        "改好後按「⇧ 匯入…」選這個檔 → 一次全部套回各 Test ID 的各 case（沒改的不標已編輯）")
        self.btn_case_exp = ttk.Button(cb_bar, text="⇩ 匯出…", style="U.Small.TButton", command=self._case_export)
        self.btn_case_exp.pack(side="right", padx=4)
        self.Tip(self.btn_case_exp, "預設存成一個 Excel：這個 Test ID 的所有 case 在同一張工作表，一列 = 一個點（電壓 V、停留 s、Trigger），"
                                    "改好後按「⇧ 匯入…」選回來；\n存檔類型選 CSV → 照舊每個 case 各存一個 N6705 CSV（可直接給 N6705 面板讀）。"
                                    "雙擊一列 → 直接在對話框編輯那個 case")
        cols = ("run", "case", "cond", "point", "dur", "src", "stat")
        # 12-10 使用者：「UI 這裡都可刪了」→ case 表下面的 ARB 預覽圖拿掉（12-09 起兩者中間的分隔條也不用了，只剩一個顯示窗）；
        # 空出來的高度給 case 表：6 → CASE_ROWS 列（② 總高度不變，Test ID 10 的 case 不用捲）
        tbox, tv = TF.scrolled(self.arb_tid, columns=cols, show="headings", height=CASE_ROWS, selectmode="browse",
                              fit_min={"stat": 150})
        for c, h, w, anc in (("run", "跑", 40, "center"), ("case", "Case", 50, "center"), ("cond", "條件", 200, "w"),
                             ("point", "Point", 170, "w"), ("dur", "ARB 長度 ms", 90, "e"), ("src", "ARB", 100, "center"),
                             ("stat", "進度", 150, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, minwidth=140 if c == "stat" else 36, anchor=anc, stretch=c in ("cond", "point"))
        tv.tag_configure("off", foreground="#8C959F")
        tv.tag_configure("edit", background="#FFF8C5")
        # 12-04 使用者：「每個在跑 test case 沒有進度嗎?」→「進度」欄：▶ 跑中（已花時間、目前步驟）／✓ PASS／✗ FAIL
        tv.tag_configure("st_run", foreground=ERR_C[0], background=ERR_C[1], font=(self.fam, 10, "bold"))
        tv.tag_configure("st_pass", foreground=PASS_C[0])
        tv.tag_configure("st_fail", foreground=FAIL_C[0])
        tv.tag_configure("st_na", foreground="#57606a")              # 0.144 Test ID 7：N/A（不注入／超出範圍）
        tv.tag_configure("st_env", foreground="#9a6700")             # 0.144 Test ID 7：注入不到位（測試環境 ERROR）
        tbox.pack(fill="both", expand=True, pady=(2, 0))
        tv.bind("<Button-1>", self._case_click, add="+")
        tv.bind("<<TreeviewSelect>>", lambda _e: self._arb_changed())
        tv.bind("<Double-1>", self._case_dbl, add="+")
        self.tv_case = tv
        self._case_off = {}                               # tpl → 不跑的 case idx
        self._case_n = {}
        self._case_ovr = {}                               # tpl → {str(idx): ArbConfig.to_dict()}（匯入／編輯過的 case）
        self._case_stat = {}
        self._temp_active, self._temp_done, self._temp_stop = False, None, None   # 12-07 Test ID 10 溫度點（SU-221）                              # tpl → {idx: (進度文字, tag)}（擷取中更新）
        self.arb_custom = ttk.Frame(self.arb_body)
        self.arb_panel = None
        self._custom_pending = None
        # -- 共用：循環、結束後、沒觸發強制擷取
        r = ttk.Frame(f)
        r.pack(fill="x", pady=(6, 0))
        # 0.117（12-10 使用者：「循環次數可以移至 test case 那行」）：Test ID → 循環在 case 表標題列（_loop_box）；
        # 自訂 ARB 沒有 case 表 → 循環留在這一行（loop_cus，選自訂才顯示；兩個不會同時出現，同一個變數）
        self.loop_cus = ttk.Frame(r)
        ttk.Label(self.loop_cus, text="循環").pack(side="left")
        ttk.Spinbox(self.loop_cus, textvariable=self._sv("arb_loops", "1"), from_=0, to=10000, width=5,
                    command=self._arb_changed).pack(side="left", padx=4)
        ttk.Label(self.loop_cus, text="次　").pack(side="left")
        self.lb_end = ttk.Label(r, text="結束 / 停止 →")
        self.lb_end.pack(side="left")
        # 0.117（12-10 使用者：「這個要改為 ON 嗎？」「或回到板子電壓預設」「好 照你建議」）：預設輸出 OFF（建議），
        # 多一個「回到標稱 VIN」（M.2 3.3 V／U.2 12 V，DUT 繼續有電）；「維持最後電壓」標工程用
        cb_end = ttk.Combobox(r, textvariable=self._sv("arb_end", END_OPTS[0]), values=END_OPTS, state="readonly", width=24)
        cb_end.pack(side="left", padx=4)
        self.cb_end = cb_end
        self.Tip(cb_end, "測試跑完或按 ■ 停止後 N6705 怎麼處理：\n"
                         "・輸出 OFF（建議）：停 ARB、關輸出，DUT 斷電；晚上排程沒人顧也安全，下一輪按 PWR_SW 開機那一刻自動上電。\n"
                         "・回到標稱 VIN：DUT 回到板子標準電壓（M.2 3.3 V／U.2 12 V；Test ID 13 PWRDIS 回 L），繼續有電，"
                         "要在測試主機上接著看碟時用。\n"
                         "・維持最後電壓（工程用）：停在 ARB 最後一點，可能是 margin 120 %、階梯底部這種不正常電壓。\n"
                         "掉盤停止一律保留現場、不關輸出（不受這裡影響）。")
        # 12-07 使用者：「再確定 auto scale 波形要自動化」→ 勾選框拿掉：沒觸發一律強制擷取存波形；
        # 每次擷取後自動 Auto scale（削頂／出畫面的通道；12-07「label 錯位」起保留 0 V 位置、不再縮小），不用勾
        lba = ttk.Label(r, text="Auto scale：自動（每次擷取後）", style="U.Muted.TLabel")
        lba.pack(side="left", padx=(12, 0))
        self.Tip(lba, "不用勾選，全自動：\n"
                      "・ARB 跑完主沒觸發 → 主送 FRTR 強制擷取（輔沒跟也送），一樣存波形。\n"
                      "・每次擷取後檢查兩台每個通道：削頂／出畫面 → 自動放大 V/div（保留 0 V 在畫面上的位置，"
                      "各通道分層、label 不會疊在一起；VIN／VBUS 預期 = 這組 ARB 最高電壓），下一次擷取起生效。\n"
                      "・畫面正常、或比較小的通道都不動（分層排列本來就小；儀器上人工調好的不會被蓋掉）。")
        self.v["arb_loops"].trace_add("write", lambda *_: self._arb_changed())
        self._scope_strip(f)
        self._sched_row(f)
        self.v_arb_sum = tk.StringVar(self, value="")
        ttk.Label(f, textvariable=self.v_arb_sum, font=(self.fam, 10, "bold"), foreground="#0958d9").pack(anchor="w", pady=(4, 0))
        self.v_arb_msg = tk.StringVar(self, value="")
        self.lb_arb_msg = ttk.Label(f, textvariable=self.v_arb_msg, foreground="#cf222e", justify="left")
        self.lb_arb_msg.pack(anchor="w")
        TF.autowrap(self.lb_arb_msg, pad=16)
        self._arb_job = None
        self._pick_tpl("SV3")
        self._style_ch_btns()

    # ---- Test ID 排程（2026-12-08 使用者：「可以多一個功能加入 test id 排程嗎」「UI 給我一個可以加入 test id 的功能，晚上可以放下去跑」）
    SCHED_TIDS = ("SV3", "SV4", "SV5", "SV7", "SV10", "SV11", "SV12", "SV13")
    # 12-08 使用者：「每個 test id 要有預估完成時間」→ 每次擷取估多久（還沒實測時用；跑起來後改用這次實測的平均）
    SCHED_CAP_HOST_S = 80.0     # 主機關著上電：OS 關機＋斷電＋DUT 放電＋ARB／擷取／存檔＋開機約 50 s＋認碟（12-08 實機 1:18～1:20）
    SCHED_CAP_S = 15.0          # 不重開主機：ARB／擷取／存檔＋rescan
    SCHED_GAP_S = 3.0           # 換下一個 Test ID

    def _scope_strip(self, f):
        """0.184（12-19 使用者貼 PLP-MISC-IO-Lite 的「③ 示波器通道」：「scopewave 也要有這個示波器 channel 說 6104+8208 channel name 對應，
        可以給操作人員看並接好訊號線」）：輔 6104B C1–C4、主 8208HD C1–C8 一列 12 張小卡（排法同 Lite）：
        第一行「輔 C1　VIN」、第二行 V/div・Offset（最後一次讀回儀器設定的值；還沒讀回寫「—」）。
        Test ID 13 輔 C4 寫 PWRDIS、黃底（要切繼電器或換探棒）。測試中跟其他設定一起收合（12-19「示波器通道子頁也要自動收合」）"""
        W, LINE, HEAD = "#FFFFFF", "#C9D3DD", "#E7ECF2"
        r = tk.Frame(f, bg=W)
        r.pack(fill="x", pady=(8, 0))
        self.scope_strip = r
        hd = tk.Frame(r, bg=HEAD, highlightthickness=1, highlightbackground=LINE)
        hd.pack(fill="x")
        tk.Label(hd, text="示波器通道（照這個接訊號線）：輔 6104B C1–C4 ＋ 主 8208HD C1–C8", font=(self.fam, 10, "bold"), bg=HEAD,
                 fg="#1F2328").pack(side="left", padx=6, pady=3)
        # 12-19「現在 6104-8208 外部都有各接 AUX OUT-EXT trigger」：兩條觸發線也寫在這裡（接線時一起看）
        self.lb_trig_cable = tk.Label(hd, text="觸發線（BNC，兩條都接）：主 AUX OUT → 輔 EXT　｜　輔 AUX OUT → 主 EXT（Test ID 3／4／5／11／12 用）",
                                      font=(self.fam, 9), bg=HEAD, fg="#0B78B0")
        self.lb_trig_cable.pack(side="left", padx=(12, 0))
        self.lb_scope_note = tk.Label(hd, text="", font=(self.fam, 9), bg=HEAD, fg="#4A535E")
        self.lb_scope_note.pack(side="right", padx=6)
        g = tk.Frame(r, bg=W)
        g.pack(fill="x", pady=(4, 0))
        self.scope_cards = {}
        chans = [(SLAVE_DEF, c) for c in range(1, NCH[SLAVE_DEF] + 1)] + [(MASTER_DEF, c) for c in range(1, NCH[MASTER_DEF] + 1)]
        for i, (m, ch) in enumerate(chans):
            c = tk.Frame(g, bg=W, highlightthickness=1, highlightbackground="#5CB8E0")
            gap = 14 if (m, ch) == (SLAVE_DEF, NCH[SLAVE_DEF]) else 0 if i == len(chans) - 1 else 4   # 輔／主之間空大一點
            c.grid(row=0, column=i, sticky="nsew", padx=(0, gap))
            g.columnconfigure(i, weight=1, uniform="sc")
            a = tk.Label(c, font=(self.fam, 10, "bold"), bg=W, fg="#1F2328", anchor="w")
            a.pack(fill="x", padx=6, pady=(3, 0))
            b = tk.Label(c, font=(self.fam, 9), bg=W, fg="#4A535E", anchor="w")
            b.pack(fill="x", padx=6, pady=(0, 3))
            self.scope_cards[(m, ch)] = (c, a, b)
            self.Tip(c, lambda m=m, ch=ch: self._scope_card_tip(m, ch))
        self._scope_sig = None
        self._scope_strip_paint()

    def _scope_vdiv_rows(self, m):
        rows = (getattr(self, "scope_vhold", {}) or {}).get(m)
        if not rows:
            rows = ((getattr(self, "_hv_saved", {}) or {}).get("scope_vdiv") or {}).get(m) or []
        return {int(r.get("ch") or 0): r for r in rows if isinstance(r, dict)}

    def _scope_card_tip(self, m, ch):
        nm = names_for(self.v["arb_tpl"].get() if "arb_tpl" in self.v else None).get(m, NAMES.get(m, []))
        n = nm[ch - 1] if ch - 1 < len(nm) else "—"
        role = "輔" if m == SLAVE_DEF else "主"
        extra = ("\nTest ID 13：繼電器吸合（或人工把 C4 探棒改勾 PWRDIS IO），跑完回到 VSTR" if (m, n) == (SLAVE_DEF, "PWRDIS") else
                 "\n平常量 VSTR（PLP 儲能電壓）；Test ID 13 換 PWRDIS" if (m, n) == (SLAVE_DEF, "VSTR") else
                 "\n主觸發訊號" if n == TRIG_NAME and m == MASTER_DEF else "")
        return f"{role} {m} C{ch} = {n}（{'電流探棒' if n in UNIT_A else '電壓探棒'}）{extra}"

    def _scope_strip_paint(self):
        """名稱跟著 Test ID（13 → 輔 C4 PWRDIS）；V/div・Offset 跟著最後一次讀回。內容沒變不重畫"""
        cards = getattr(self, "scope_cards", None)
        if not cards:
            return
        names = names_for(self.v["arb_tpl"].get() if "arb_tpl" in self.v else None)
        vd = {m: self._scope_vdiv_rows(m) for m in (SLAVE_DEF, MASTER_DEF)}
        sig = (tuple(tuple(v) for v in names.values()), repr(vd))
        if sig == self._scope_sig:
            return
        self._scope_sig = sig
        for (m, ch), (c, a, b) in cards.items():
            nm = names.get(m, NAMES.get(m, []))
            n = nm[ch - 1] if ch - 1 < len(nm) else "—"
            r = vd[m].get(ch) or {}
            u = "A" if n in UNIT_A else "V"
            try:
                txt = f"{float(r['vdiv']):g} {u}/div" + (f" · Offset {float(r['offset']):g} {u}" if r.get("offset") not in (None, "") else "")
            except (KeyError, TypeError, ValueError):
                txt = "—（還沒讀回儀器設定）"
            warn = (m, n) == (SLAVE_DEF, "PWRDIS")
            bg = "#FFF8C5" if warn else "#FFFFFF"
            for w in (c, a, b):
                w.configure(bg=bg)
            a.configure(text=f"{'輔' if m == SLAVE_DEF else '主'} C{ch}　{n}" + ("　觸發" if n == TRIG_NAME and m == MASTER_DEF else ""))
            b.configure(text=("Test ID 13 換探棒／繼電器　" if warn else "") + txt)
        t = getattr(self, "_vhold_time", "") or (getattr(self, "_hv_saved", {}) or {}).get("scope_hv_time", "")
        self.lb_scope_note.configure(text=f"V/div、Offset = 最後一次讀回儀器設定（{t}）" if t else "V/div、Offset：按「讀回儀器設定」後顯示")

    def _sched_row(self, f):
        """② 下方「Test ID 排程」：Test ID ×循環 依序跑（每個 Test ID 用它自己目前的參數與勾選的 case，各出一份報告）"""
        # 0.175（12-18 使用者貼 PLP-MISC-IO-Lite 的排程列）：排版同 Lite（淺藍底細框：標題｜輸入｜＋ 加入目前 Test ID｜清除｜LOOP｜
        #   ▶ 排程開始｜右邊一句說明）；多 LOOP（整個排程跑幾輪）。0.117「加入排程那排也要明顯」的大字粗框改成跟 Lite 一樣
        SB = "#EAF6FD"
        r = tk.Frame(f, bg=SB, highlightthickness=1, highlightbackground="#8CCBEA")
        r.pack(fill="x", pady=(8, 0))
        self.sched_bar = r
        tk.Label(r, text="Test ID 排程", font=(self.fam, 11, "bold"), fg="#0B78B0", bg=SB).pack(side="left", padx=(8, 6), pady=4)
        e = ttk.Entry(r, textvariable=self._sv("sched", ""), width=30)
        e.pack(side="left", padx=(0, 6))
        self.ent_sched = e
        self.Tip(e, "依序跑的 Test ID ×循環次數，逗號分隔，例：10×3, 3×3, 11×3\n"
                    "每個 Test ID 用它自己目前的參數（例 Test ID 3 的 t1）與 case 勾選，各出一個資料夾與 HTML 報告；\n"
                    "上一個跑完（含報告）就自動切下一個。按「■ 停止」整個排程一起停。")
        b = ttk.Button(r, text="＋ 加入目前 Test ID", command=self._sched_add)
        b.pack(side="left", padx=(0, 6))
        self.btn_sched_add = b
        self.Tip(b, "把目前選的 Test ID 與「循環」次數加到排程最後面")
        self.btn_sched_clr = ttk.Button(r, text="清除", command=lambda: self.v["sched"].set(""))
        self.btn_sched_clr.pack(side="left", padx=(0, 6))
        tk.Label(r, text="LOOP", font=(self.fam, 10), fg="#1F2328", bg=SB).pack(side="left", padx=(0, 4))
        el = ttk.Entry(r, textvariable=self._sv("sched_loop", "1"), width=4, justify="center")
        el.pack(side="left", padx=(0, 6))
        self.ent_sched_loop = el
        self.Tip(el, "整個排程跑幾輪（例 排程 10×1, 11×1、LOOP 2 → 10、11、10、11）。每一輪每個 Test ID 各存一份報告")
        self.btn_sched = ttk.Button(r, text="▶ 排程開始", command=self.sched_start)
        self.btn_sched.pack(side="left", padx=(0, 6))
        hint = tk.Label(r, text="照順序跑，每個 Test ID 各存一份報告；LOOP = 整個排程跑幾輪；有多個溫度點時每個溫度跑完整個排程",
                        font=(self.fam, 10), fg="#4A535E", bg=SB)
        hint.pack(side="right", padx=8)
        self.lb_sched_hint = hint
        self.v_sched_sum = tk.StringVar(self, value="")
        lb = self.lb_sched_sum = tk.Label(f, textvariable=self.v_sched_sum, font=(self.fam, 11, "bold"), fg="#0969DA", anchor="w", justify="left")
        lb.pack(anchor="w", fill="x", pady=(2, 0))
        self.lb_sched_sum = lb
        TF.autowrap(lb, pad=16)
        self._sched = None
        for k in ("sched", "sched_loop"):
            self.v[k].trace_add("write", lambda *_: self._sched_show())
        self._sched_show()

    def _sched_loops(self):
        """LOOP：整個排程跑幾輪；空白 → 1；不是 1～99 的整數 → ValueError"""
        t = str(self.v["sched_loop"].get() if "sched_loop" in self.v else "1").strip() or "1"
        try:
            n = int(t)
        except ValueError:
            n = 0
        if not 1 <= n <= 99:
            raise ValueError(f"LOOP 要填 1～99 的整數（現在是「{t}」）")
        return n

    def _sched_items(self):
        """排程 × LOOP → 依序要跑的 [(Test ID, 循環)]"""
        return self._sched_parse() * self._sched_loops()

    def _sched_parse(self, text=None):
        """「10×3, 3×3, 11」→ [("SV10", 3), ("SV3", 3), ("SV11", 1)]；看不懂的 → ValueError"""
        import re
        txt = self.v["sched"].get() if text is None else text
        out = []
        for tok in re.split(r"[,，;；→\n]+", str(txt or "")):
            tok = tok.strip()
            if not tok:
                continue
            m = re.fullmatch(r"(?:SV|TID|Test\s*ID)?\s*(\d+)\s*(?:[×xX*]\s*(\d+)\s*(?:次)?)?", tok, re.I)
            key = f"SV{int(m.group(1))}" if m else None
            if key not in self.SCHED_TIDS:
                raise ValueError(f"看不懂「{tok}」（Test ID 只能是 3／4／5／7／10／11／12／13，例 10×3）")
            n = int(m.group(2)) if m.group(2) else 1
            if n <= 0:
                raise ValueError(f"「{tok}」循環次數要 ≥ 1")
            out.append((key, n))
        return out

    def _sched_count(self, key):
        """這個 Test ID 目前勾選幾個 case（用它自己的參數）；算不出來 → None"""
        return self._sched_info(key)[0]

    def _sched_info(self, key):
        """→ (勾選 case 數, 這些 case 的 ARB 長度合計 s)；算不出來 → (None, 0)"""
        try:
            p = {k: self.v[f"arb_{key}_{k}"].get() for k, *_r in self._T.FIELDS.get(key, [])}
            off = self._case_off.get(key, set())
            rows = [r for r in self._T.case_rows(key, p) if r[0] not in off]
            return len(rows), sum(float(r[4] or 0.0) for r in rows)
        except Exception:  # noqa: BLE001
            return None, 0.0

    def _sched_per_cap(self):
        """每次擷取估幾秒：排程跑起來有實測平均就用實測，不然看有沒有勾「主機關著上電／重開主機」"""
        s = getattr(self, "_sched", None)
        if s is not None and s.get("avg"):
            return float(s["avg"])
        try:
            host = bool(self.v["nvme_on"].get()) and bool(self.v["nvme_reboot"].get())
        except Exception:  # noqa: BLE001
            host = True
        return self.SCHED_CAP_HOST_S if host else self.SCHED_CAP_S

    @staticmethod
    def _dur_txt(sec):
        m = int(round(max(sec, 0) / 60.0))
        return f"{m // 60} h {m % 60:02d} 分" if m >= 60 else f"{max(m, 1)} 分"

    @staticmethod
    def _at_txt(ts):
        """完成時刻：今天 → 19:05；明天以後 → 明天 01:20／12/10 01:20"""
        import datetime as _dt
        t, today = _dt.datetime.fromtimestamp(ts), _dt.date.today()
        d = (t.date() - today).days
        return t.strftime("%H:%M") if d <= 0 else ("明天 " if d == 1 else t.strftime("%m/%d ")) + t.strftime("%H:%M")

    def _eta_text(self):
        """0.133 → 「⏱ 預估完成 10:46（剩約 27 分）　排程 1/2 · 第 3 / 20 次」；沒在測試 → None"""
        cap = self.cap
        running = cap is not None and cap.running
        s = getattr(self, "_sched", None)
        now = time.time()
        N = int(((cap.cfg or {}) if cap is not None else {}).get("count") or 0)
        done = int(getattr(cap, "done", 0) or 0) if cap is not None else 0
        where = f"第 {min(done + 1, N)} / {N} 次" if running and N > 0 else ""
        if s is not None:
            eta = self._sched_eta(s["items"])
            if not eta:
                return None
            at = eta[-1][1]
            where = f"排程 {s['i'] + 1}/{len(s['items'])}" + (f" · {where}" if where else "")
        elif running:
            if N <= 0:
                return "⏱ 一直跑到按停止（沒有預估完成時間）"
            t00 = getattr(self, "_run_t00", None)
            per = ((time.monotonic() - t00) / done) if done and t00 is not None else self._sched_per_cap()
            at = now + max(N - done, 0) * per
        else:
            return None
        return f"⏱ 預估完成 {self._at_txt(at)}（剩約 {self._dur_txt(max(at - now, 0))}）" + (f"　{where}" if where else "")

    def _eta_left(self):
        """預估剩幾秒；一直跑到按停止 → -1；還估不出來／沒在測試 → None（排程 → 全部 Test ID 跑完）"""
        cap = self.cap
        running = cap is not None and cap.running
        s = getattr(self, "_sched", None)
        now = time.time()
        if s is not None:
            eta = self._sched_eta(s["items"])
            return max(eta[-1][1] - now, 0) if eta else None
        if not running:
            return None
        N = int((getattr(cap, "cfg", None) or {}).get("count") or 0)
        if N <= 0:
            return -1
        done = int(getattr(cap, "done", 0) or 0)
        t00 = getattr(self, "_run_t00", None)
        per = ((time.monotonic() - t00) / done) if done and t00 is not None else self._sched_per_cap()
        return max(N - done, 0) * per

    def _run_start_mono(self):
        s = getattr(self, "_sched", None)
        return (s or {}).get("t0") or getattr(self, "_run_t00", None)

    def _eta_show(self, final=None):
        """0.184（12-19「測試時間+預估完成時間」，同四個 Lite：flowbar.clock_text）：第二列「測試時間 12:34　預估完成 15:46（剩 27:10）」。
        final = 結束時的字（_eta_final 給）；沒在測試又沒有 final → 不動"""
        from .flowbar import clock_text
        if final is not None:
            self.v_eta.set(final)
            return self.v_time.set(final)
        try:
            self.v_eta.set(self._eta_text() or "")      # 舊的一行字（log／相容用；畫面不再另外顯示）
        except Exception:  # noqa: BLE001
            pass
        t0 = self._run_start_mono()
        if t0 is None or not ((self.cap is not None and self.cap.running) or getattr(self, "_sched", None) is not None):
            return None
        el, left = time.monotonic() - t0, self._eta_left()
        s = getattr(self, "_sched", None)
        head = f"排程 {s['i'] + 1}／{len(s['items'])}　" if s is not None else ""
        if left is not None and left >= 0 and el + left > 0:
            head += f"{100 * el / (el + left):.0f} %　"
        if left == -1:
            return self.v_time.set(clock_text(el, head=head).replace("預估完成 估算中…", "一直跑到按停止"))
        return self.v_time.set(clock_text(el, left, head=head))

    def _eta_final(self, ok, t0_mono=None):
        """測試結束（沒有下一個排程項）→「✓ 測試時間 27:03　結束 15:46」／「■ 已停止　測試時間 …」；流程條標完成／停止／FAIL"""
        from .flowbar import clock_text
        el = time.monotonic() - t0_mono if t0_mono is not None else 0
        self._eta_show(final=("✓ " if ok else "■ 已停止　") + clock_text(el, end=time.time()))
        bad = getattr(self, "_flow_bad", False)
        self._flow_paint(final=("fail" if bad else "stop") if not ok else "result" if bad else "ok")

    # ---- 0.184 流程條（flowbar.py，五個工具同一份）：一個 case 的幾段
    FLOW_OF = {"arming": "arm", "waiting": "ARB＋觸發", "arb": "ARB＋觸發", "reading": "存檔", "nvme": "認碟", "reboot": "重開主機"}

    def _flow_steps(self):
        st = ["arm", "ARB＋觸發", "存檔"]
        if "nvme_on" in self.v and self.v["nvme_on"].get():
            st.append("認碟")
        if "重開主機" in getattr(self, "_flow_seen", ()):
            st.append("重開主機")
        return st

    def _flow_paint(self, state=None, final=None):
        """測試中：目前在哪一段（第二列左邊寫第幾個 case）；final：ok／stop／fail／result（FAIL）"""
        fl = getattr(self, "flow", None)
        if fl is None:
            return
        steps = self._flow_steps()
        if final is not None:
            now = getattr(self, "_flow_now", None)
            if final == "ok":
                return fl.show(steps, "完成", False)
            if final == "result":
                return fl.show(steps, "完成", False, "result")
            return fl.show(steps, now, False, final)
        ph = self.FLOW_OF.get(state or "")
        if ph:
            self._flow_seen.add(ph)
            steps, self._flow_now = self._flow_steps(), ph
        cap = self.cap
        N = int((getattr(cap, "cfg", None) or {}).get("count") or 0)
        done = int(getattr(cap, "done", 0) or 0) if cap is not None else 0
        self.v_flow_cnt.set(f"第 {min(done + 1, N)}／{N} 個 case" if N > 0 else f"第 {done + 1} 個 case")
        return fl.show(steps, getattr(self, "_flow_now", None), True)

    def _sched_eta(self, items):
        """每一項 → (估計秒數, 預計完成時刻 epoch, case 數)。跑中：目前這項用剩下的次數，之前的用實際完成時間"""
        s = getattr(self, "_sched", None)
        per = self._sched_per_cap()
        now = time.time()
        t = now
        out = []
        for i, (k, n) in enumerate(items):
            c, arb = self._sched_info(k)
            est = ((c or 0) * per + (0.0 if s is not None and s.get("avg") else arb)) * n
            if s is not None and i < s["i"]:
                out.append((est, (s.get("ends") or {}).get(i, now), c))
                continue
            if s is not None and i == s["i"] and self.cap is not None and self.cap.running:
                N = int((self.cap.cfg or {}).get("count") or 0)
                left = max(N - int(getattr(self.cap, "done", 0) or 0), 0) * per
                t = now + left
            else:
                t = t + (self.SCHED_GAP_S if out else 0.0) + est
            out.append((est, t, c))
        return out

    def _sched_show(self):
        if not getattr(self, "_sched_traced", False) and all(k in self.v for k in ("nvme_on", "nvme_reboot")):
            self._sched_traced = True                      # 勾／取消「重開主機」→ 每次擷取估的秒數跟著變
            for k in ("nvme_on", "nvme_reboot", "arb_loops", "arb_tpl"):
                self.v[k].trace_add("write", lambda *_: self.after_idle(self._sched_show))
        s = getattr(self, "_sched", None)
        try:
            items = self._sched_items()
        except ValueError as e:
            self.v_sched_sum.set(f"✗ 排程：{e}")
            return
        if not items:
            self.v_sched_sum.set("排程：空的（例 10×3, 3×3, 11×3；或選好 Test ID 與循環後按「＋ 加入目前 Test ID」）")
            return
        if s is not None:
            items = s["items"]
        parts, tot = [], 0
        eta = self._sched_eta(items)
        for i, (k, n) in enumerate(items):
            est, at, c = eta[i]
            tot += (c or 0) * n
            mark, when = "", f"約 {self._dur_txt(est)}，預計 {self._at_txt(at)} 完成"
            if s is not None:
                mark = "▶ " if i == s["i"] else "✓ " if i < s["i"] else ""
                if i < s["i"]:
                    when = f"{self._at_txt(at)} 完成"
                elif i == s["i"]:
                    when = f"預計 {self._at_txt(at)} 完成"
            parts.append(f"　{i + 1}. {mark}Test ID {k[2:]} ×{n}" + (f"　{c} case → {c * n} 次，{when}" if c is not None else ""))
        head = (f"排程跑中 {s['i'] + 1}/{len(items)}" if s is not None else f"排程 {len(items)} 項（現在開始）")
        tps = (s or {}).get("temps") if s is not None else self._plan_temps()
        if tps:                                           # 0.143：4 corner → 每個溫度跑完整個排程（等到溫時間另計）
            head += (f"，溫度點 {(s or {}).get('ti', 0) + 1}/{len(tps)}（{' → '.join(f'{t:g}' for t in tps)} °C）"
                     if s is not None else f" × 溫度點 {len(tps)} 個（{' → '.join(f'{t:g}' for t in tps)} °C，等到溫時間另計）")
        per = self._sched_per_cap()
        src = "實測" if s is not None and s.get("avg") else "預估"
        self.v_sched_sum.set(f"{head}，共約 {tot} 次擷取，全部預計 {self._at_txt(eta[-1][1])} 完成（每次擷取{src} {per:.0f} s）：\n"
                             + "\n".join(parts))

    def _sched_add(self):
        key = self.v["arb_tpl"].get()
        if key not in self.SCHED_TIDS:
            self.v_status.set("✗ 排程只能加 Test ID 3／4／5／7／10／11／12／13（自訂 ARB 不行）")
            return
        try:
            n = max(1, int(float(self.v["arb_loops"].get())))
        except ValueError:
            n = 1
        cur = self.v["sched"].get().strip().rstrip(",，")
        self.v["sched"].set((cur + ", " if cur else "") + f"{key[2:]}×{n}")

    def sched_start(self):
        """▶ 排程開始：依序切 Test ID → 設循環 → ⚡ ARB＋擷取；一個跑完自動下一個"""
        if (self.cap is not None and self.cap.running) or self._temp_active or self._sched is not None:
            self.v_status.set("✗ 擷取／排程還在跑，先停止或等它跑完")
            return
        try:
            items = self._sched_items()
        except ValueError as e:
            self.v_status.set(f"✗ 排程：{e}")
            return
        if not items:
            self.v_status.set("✗ 排程是空的：先輸入（例 10×3, 3×3, 11×3）或按「＋ 加入目前 Test ID」")
            return
        mode, ch, temps, why = self._temp_plan()          # 0.143：4 corner → 每個溫度跑完整個排程（一個溫度只等一次到溫）
        if why:                                           # 0.174：沒勾自動控溫＋多個溫度 → 每個溫度人工設溫（同 Lite）
            self.v_status.set(f"✗ 排程：{why}")
            self.log(f"✗ 排程：{why}")
            return
        temps = temps if mode is not None else []
        self._sched = {"items": items, "i": -1, "stop": False, "dirs": [], "t0": time.monotonic(),
                       "temps": temps, "ti": 0, "ch": ch}
        self.btn_sched.configure(state="disabled")
        lp = self._sched_loops()
        self.log("📋 Test ID 排程開始" + (f"（LOOP {lp} 輪）" if lp > 1 else "") + "：" + " → ".join(f"Test ID {k[2:]} ×{n}" for k, n in items)
                 + (f"；溫度點 {' → '.join(f'{t:g} °C' for t in temps)}（每個溫度跑完整個排程）" if temps else ""))
        if temps:
            self._sched_soak()
        else:
            self._sched_next()

    def _sched_temp(self):
        s = self._sched or {}
        t = s.get("temps") or []
        return t[s["ti"]] if t and s.get("ti", 0) < len(t) else None

    def _sched_soak(self):
        """排程溫度點：背景 SU-221 設溫、等到溫 → 從第 1 項開始跑；等不到／停止 → 排程結束（溫箱轉待機）"""
        import threading
        s = self._sched
        if s is None:
            return
        ch, t = s["ch"], self._sched_temp()
        i, n = s["ti"], len(s["temps"])
        if ch is None:                                    # 0.174：人工設溫（沒勾啟動溫箱環溫測試）→ 確認窗，確定才跑這個溫度
            self.v_status.set(f"🌡 排程溫度點 {i + 1}/{n}：人工設溫 {t:g} °C，等確認…")
            if s["stop"] or not self._ask_temp(t):
                self._sched_end("已停止" if s["stop"] else f"✗ 溫度 {t:g} °C 沒有確認，排程停止")
                return
            if self._sched is not s:
                return
            self.log(f"✓ 人工設溫 {t:g} °C → 跑排程 {len(s['items'])} 項")
            s["i"] = -1
            self._sched_next()
            return
        tol, hold = self.env.tol_hold() if getattr(self, "env", None) is not None else (1.0, 60.0)
        stop = threading.Event()
        self._temp_stop = stop                            # ■ 停止 → 等到溫中也能停（stop_capture 會 set）
        for b in (self.btn_go, self.btn_arb):
            b.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        ui = lambda fn: self.q_ui.put(("call", fn))  # noqa: E731
        self.v_status.set(f"🌡 排程溫度點 {i + 1}/{n}：溫箱設 {t:g} °C、等到溫…")
        self.log(f"🌡 排程溫度點 {i + 1}/{n}：溫箱 SU-221 設 {t:g} °C、等到溫（±{tol:g} °C 維持 {hold:g} s）")

        def job():
            try:
                reached, pv = ch.soak(t, tol=tol, hold_s=hold, timeout_s=7200.0, poll_s=self.CHAM_POLL_S,
                                      on_tick=lambda p, sp, el: ui(lambda: self.v_status.set(
                                          f"🌡 排程溫度點 {i + 1}/{n}：設 {t:g} °C，目前 {p} °C（{int(el)} s）")),
                                      stop=lambda: stop.is_set() or bool((self._sched or {}).get("stop")))
                err = None
            except Exception as e:  # noqa: BLE001
                reached, pv, err = False, None, f"{type(e).__name__}: {e}"

            def done():
                self._temp_stop = None
                if self._sched is not s:
                    return
                if reached and not s["stop"]:
                    self.log(f"✓ 溫箱到溫 {pv} °C（設 {t:g} °C）→ 跑排程 {len(s['items'])} 項")
                    s["i"] = -1
                    self._sched_next()
                else:
                    self._sched_end("已停止" if s["stop"] or stop.is_set() else
                                    f"✗ 溫箱 {t:g} °C " + (f"錯誤：{err}" if err else "等不到溫（2 小時）") + "，排程停止")
            ui(done)
        threading.Thread(target=job, daemon=True, name="sched-soak").start()

    def _sched_next(self):
        s = self._sched
        if s is None:
            return
        s["i"] += 1
        if s["stop"]:
            self._sched_end("已停止")
            return
        if s["i"] >= len(s["items"]):
            if s.get("temps") and s["ti"] + 1 < len(s["temps"]):   # 0.143：這個溫度跑完 → 下一個溫度點
                s["ti"] += 1
                self._sched_soak()
                return
            self._sched_end(f"✓ 全部 {len(s['items'])} 項跑完" + (f"（{len(s['temps'])} 個溫度點）" if s.get("temps") else ""))
            return
        key, n = s["items"][s["i"]]
        self._pick_tpl(key)
        self.v["arb_loops"].set(str(n))
        t = self._sched_temp()
        self.log(f"📋 排程 {s['i'] + 1}/{len(s['items'])}：Test ID {key[2:]} ×{n}" + (f"（{t:g} °C）" if t is not None else ""))
        self._sched_show()
        if t is None:
            self.start_arb_capture(n)
        else:
            self.start_arb_capture(n, temp=t)                  # 0.143：排程溫度點（溫箱已到溫）
        if not ((self.cap is not None and self.cap.running) or self._temp_active):
            self._sched_end(f"✗ 第 {s['i'] + 1} 項 Test ID {key[2:]} 沒開始（{self.v_status.get()}）")

    def _sched_after(self, kind, stopped_here=False):
        """一個 Test ID 跑完（finished／error）→ 排程下一個；出錯、掉盤停止、按停止 → 排程結束"""
        s = self._sched
        if s is None:
            return
        s.setdefault("ends", {})[s["i"]] = time.time()
        if self.cap is not None and getattr(self.cap, "run_dir", None):
            s["dirs"].append(self.cap.run_dir)
        if kind == "error":
            self._sched_end("✗ 擷取出錯，排程停止")
        elif stopped_here or s["stop"]:
            self._sched_end("已停止" if s["stop"] else "✗ 掉盤停止，排程停止")
        else:
            self.after(3000, self._sched_next)

    def _sched_end(self, msg):
        s, self._sched = self._sched, None
        if (s or {}).get("ch") is not None and s.get("temps"):     # 0.143：排程溫度點跑完／停止 → 溫箱轉待機（背景）
            import threading
            ch = s["ch"]

            def stdby():
                try:
                    ch.standby()
                except Exception:  # noqa: BLE001
                    pass
            threading.Thread(target=stdby, daemon=True, name="cham-standby").start()
            msg += "（溫箱轉待機）"
        if getattr(self, "_temp_stop", None) is not None and not self._temp_active:
            self._temp_stop = None
        if not (self.cap is not None and self.cap.running) and not self._temp_active:
            try:
                for b in (self.btn_go, self.btn_arb):
                    b.configure(state="normal")
                self.btn_stop.configure(state="disabled")
            except tk.TclError:
                pass
        self._eta_final(msg.startswith("✓"), (s or {}).get("t0"))
        try:
            self.btn_sched.configure(state="normal")
        except tk.TclError:
            pass
        el = self._mmss(s["t0"]) if s else ""
        line = f"📋 Test ID 排程：{msg}" + (f"（共 {el}）" if el else "")
        self.log(line)
        for d in (s or {}).get("dirs") or []:
            self.log(f"   → {d}")
        self.v_status.set(line)
        self._sched_show()

    CH_BTN_FONT = 10                # 0.117（12-10 使用者：「輸出通道可以改小，formfactor 改大」）：原本 12 pt、兩行
    FF_BTN_FONT = 15

    def _arb_mk_ch_btn(self, parent, ch, title):
        b = tk.Button(parent, text=title, justify="center", font=(self.fam, self.CH_BTN_FONT, "bold"), width=10, height=1,
                      cursor="hand2", bd=2, relief="raised", padx=4, pady=1, command=lambda ch=ch: self._pick_ch(ch))
        b.pack(side="left", padx=3, pady=2)
        self.arb_ch_btns[ch] = b
        return b

    def _ch_name(self, ch):
        """「CH3 N6762A」（有讀到模組型號才加）"""
        m = getattr(self, "_mods", {}).get(int(ch))
        return f"CH{ch} {m}" if m else f"CH{ch}"

    def _set_mods(self, chans, mods):
        """N6705 連上後：輸出通道按鈕加模組型號（2026-12-02 使用者：「CH1/CH2/CH3/CH4 那個輸出，模組名也要有」）；
        沒插模組的通道標「無模組」"""
        self._mods = {int(c): str(m) for c, m in (mods or {}).items()}
        have = {int(c) for c in (chans or ())}
        for ch, b in getattr(self, "arb_ch_btns", {}).items():
            m = self._mods.get(ch) or ("無模組" if have and ch not in have else "")
            b.configure(text=f"CH{ch} {m}" if m else f"CH{ch}", height=1)        # 0.117：一行（按鈕改小）
            tip = f"N6705 CH{ch}：{m}" + ("（SYST:CHAN:MOD?）" if m != "無模組" else "（沒插模組，不能輸出）") if m else f"N6705 CH{ch}"
            if getattr(b, "_tip", None) is not None:
                b._tip.text = tip
            elif getattr(self, "Tip", None) is not None:
                b._tip = self.Tip(b, tip)
        self._style_ch_btns()

    def _arb_sel_ch(self):
        try:
            ch = int(self.v["arb_ch"].get() or 3)
        except ValueError:
            return 3
        return ch if ch in ARB_CHANS else 3                # 0.117：舊設定存 CH2／CH4 → CH3

    def _pick_ch(self, ch):
        if int(ch) not in ARB_CHANS:                       # 0.117：只有 CH1／CH3
            ch = 3
        prev = self._arb_sel_ch()
        self._arb_lb_by_ch[prev] = self.v["arb_lb"].get().strip() or self.ARB_CH_LABEL.get(prev, f"CH{prev}")
        self.v["arb_ch"].set(str(int(ch)))
        self.v["arb_lb"].set(self._arb_lb_by_ch.get(int(ch), self.ARB_CH_LABEL.get(int(ch), f"CH{ch}")))
        if self.arb_panel is not None:                    # 自訂 ARB 的 CH 跟著輸出通道
            try:
                self.arb_panel.v_ch.set(str(int(ch)))
            except Exception:  # noqa: BLE001
                pass
        self._style_ch_btns()
        self._arb_changed()

    def _pick_tpl(self, key, keep_slope=False):
        key = (key or "SV3").upper()
        if key not in self._T.TPL_NAME or key in ("NONE",):
            key = "SV3"
        self.v["arb_tpl"].set(key)
        self._names_now = names_for(key)                 # 0.117：Test ID 13 輔 C4 = PWRDIS（背景執行緒讀這份）
        if key == "SV7" and hasattr(self, "fg_link"):    # fg_link 在 _make_links 建（UI 建好、儀器開始連線之後）
            try:
                self._fg_start()                          # 0.144 Test ID 7：T3AFG 這時才連線
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ T3AFG 連線啟動失敗：{type(e).__name__}: {e}")
        if getattr(self, "tv_case", None) is not None:
            self.tv_case.selection_remove(*self.tv_case.selection())
        if not keep_slope:
            self._sync_trig_from_tpl()
        custom = key == "CUSTOM"
        lc = getattr(self, "loop_cus", None)
        if lc is not None:                                # 0.117：自訂 ARB 沒有 case 表 → 循環留在下面那一行
            if custom and not lc.winfo_ismapped():
                lc.pack(side="left", before=self.lb_end)
            elif not custom:
                lc.pack_forget()
        if custom:
            self.arb_tid.pack_forget()
            self._ensure_panel()
            self.arb_custom.pack(fill="x", pady=(4, 0))
        else:
            self.arb_custom.pack_forget()
            self.arb_tid.pack(fill="x")
            self._arb_fields()
            try:
                self._case_fill()                         # 0.117：點 Test ID 馬上換 case 表（不等 250 ms 的參數刷新）
            except Exception:  # noqa: BLE001
                pass
        self._style_tpl_btns()
        self._arb_changed()

    def _ensure_panel(self):
        """自訂 ARB：第一次選才建 ArbPanel（u2core.arbmodule；需要 Tk）"""
        if self.arb_panel is not None:
            return
        from u2core import arbmodule as AM
        # 12-02 使用者：DEFAULT 0V → 自訂 ARB 預設全部 0 V，電壓由人工設定
        cfg = AM.ArbConfig(channel=self._arb_sel_ch(), shape="TRAP", last_value=True, dc_value=0.0, name="自訂 ARB")
        cfg.params["TRAP"] = {"v0": 0.0, "v1": 0.0, "t0": 0.002, "t1": 0.001, "t2": 0.01, "t3": 0.001, "t4": 0.002}
        if self._custom_pending is not None:
            try:
                cfg = AM.ArbConfig.from_dict(self._custom_pending)
            except Exception:  # noqa: BLE001
                pass
        cfg.channel = self._arb_sel_ch()
        cfg.continuous = False
        # 形狀磚：ON-OFF-ON／OFF-ON-OFF 兩個常用 pattern ＋ N6705 前面板全部形狀（不限 Test ID）
        tiles = [("ONOFFON", "ON-OFF-ON", "PULS"), ("OFFONOFF", "OFF-ON-OFF", "PULS")] + \
            [(k, f"{en.split(' (')[0]} {zh.split('（')[0]}", k) for k, en, zh in AM.SHAPES if k != "NONE"]
        self.arb_panel = AM.ArbPanel(self.arb_custom, cfg=cfg, on_change=self._custom_changed, on_apply=None,
                                     preview_height=2.0, title="自訂 ARB", tiles=tiles,
                                     tiles_title="Arb 形狀（N6705 前面板 Arb Selection 全部）", layout="narrow")
        self.arb_panel.pack(fill="x")

    def _custom_changed(self, cfg):
        try:
            ch = int(cfg.channel)
            if ch != self._arb_sel_ch() and ch in (1, 2, 3, 4):
                self.v["arb_ch"].set(str(ch))
                self.v["arb_lb"].set(self._arb_lb_by_ch.get(ch, self.ARB_CH_LABEL.get(ch, f"CH{ch}")))
                self._style_ch_btns()
        except (TypeError, ValueError):
            pass
        self._arb_changed()

    def _custom_get(self):
        from u2core import arbmodule as AM
        if self.arb_panel is not None:
            return self.arb_panel.get()
        if self._custom_pending is not None:
            return AM.ArbConfig.from_dict(self._custom_pending)
        raise ValueError("自訂 ARB 還沒設定")

    def _custom_set(self, d):
        self._custom_pending = d
        if self.arb_panel is not None:
            from u2core import arbmodule as AM
            try:
                self.arb_panel.set_config(AM.ArbConfig.from_dict(d))
            except Exception:  # noqa: BLE001
                pass

    def _loop_box(self, parent):
        """case 表標題列的「循環 N 次」（0.117，12-10「循環次數可以移至 test case 那行」）"""
        fr = ttk.Frame(parent)
        fr.pack(side="left", padx=(14, 0))
        ttk.Label(fr, text="循環", style="Trig.TLabel").pack(side="left")
        sp = ttk.Spinbox(fr, textvariable=self._sv("arb_loops", "1"), from_=0, to=10000, width=5, font=("Consolas", 11),
                         command=self._arb_changed)
        sp.pack(side="left", padx=4)
        ttk.Label(fr, text="次（0 = 一直跑到 ■ 停止）", style="U.Muted.TLabel").pack(side="left")
        self.Tip(fr, "勾選的 case 全部跑一遍算 1 次循環；排程「＋ 加入目前 Test ID」也帶這個次數")
        self.loop_tid = fr
        self.spin_loops = sp
        return fr

    def _ff_cur(self):
        v = getattr(self, "v_ff", None)
        return v.get() if v is not None else "M2"

    def _ff_style(self):
        T = self._T
        cur = self._ff_cur()
        for k, b in getattr(self, "ff_btns", {}).items():
            sel = k == cur
            col = "#0E9BD8" if k == "M2" else "#7048E8"
            b.configure(bg=col if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", bd=4 if sel else 2,
                        font=(self.fam, self.FF_BTN_FONT, "bold") if sel else (self.fam, self.FF_BTN_FONT),
                        activebackground=col if sel else "#eaeef2", activeforeground="#ffffff" if sel else "#1f2328")
        try:
            vin = T.FF_VIN[cur]
            self.v_ff_note.set(f"VIN {vin} V · spec 對比 {T.FF_DUT[cur]}"
                               + ("（MP5519、RT5147）" if cur == "M2" else "（SGM41664、R3150）")
                               + (f" · > {T.M2_MAX_V:g} V 拒絕" if cur == "M2" else ""))
        except Exception:  # noqa: BLE001
            pass

    def _ff_pick(self, ff, init=False):
        """0.117 DUT 規格（M.2 PJ2／U.2 EQ1）→ 各 Test ID 跟 form factor 有關的欄位（arbtpl.ff_params）一次換；
        All in Test 的 u2core.dutspec 也設成同一個（共用安全鎖）。init（開程式）：上次套用的不是 M.2、或 VIN 還是 U.2 的
        → 套用 M.2；本來就是 M.2 → 不動（保留使用者改過的欄位）。擷取中不能換"""
        T = self._T
        if ff not in T.FF_NAMES:
            return
        if not init and self.cap is not None and self.cap.running:
            self.log("✗ 擷取中不能換 DUT 規格（先 ■ 停止）")
            return
        prev = (self.v["ff_applied"].get() if "ff_applied" in self.v else "") or ""
        vins = []
        for tpl in T.TESTIDS:
            try:
                vins.append(float(self.v[f"arb_{tpl}_vin"].get()))
            except (KeyError, ValueError, tk.TclError):
                pass
        mixed = any(T.ff_of_vin(v) != ff for v in vins)
        self.v_ff.set(ff)
        try:
            from u2core import dutspec as DS
            DS.set_spec(ff)
        except Exception:  # noqa: BLE001
            pass
        if (prev == ff or (init and not prev)) and not mixed:   # 本來就是這個規格（0.116 的設定檔：VIN 全是 3.3 V）→ 欄位不動
            self.v["ff_applied"].set(ff)
            self._ff_style()
            if not init:
                self.log(f"DUT 規格已是 {T.FF_NAMES[ff]}（參數不動）")
            return
        for tpl, kv in T.ff_params(ff).items():
            for k, val in kv.items():
                var = self.v.get(f"arb_{tpl}_{k}")
                if var is not None:
                    var.set(val)
        self.v["ff_applied"].set(ff)
        self._ff_style()
        pp = T.ff_params(ff)
        self.log(f"DUT 規格 → {T.FF_NAMES[ff]}" + ("（每次開程式預設 M.2）" if init else "")
                 + f"：各 Test ID VIN {pp['SV3']['vin']} V；Test ID 5 Falling {pp['SV5']['vin']}→{pp['SV5']['v1']} V、"
                 f"Rising 0→{pp['SV5']['rv1']} V、步階 {pp['SV5']['step']} V、半掉電底部 {pp['SV5']['hlo']} V／{pp['SV5']['hstep']} V；"
                 f"Test ID 10 margin {pp['SV10']['pct'].replace('/', '／')} %；Test ID 12 case 5–10 照 {T.FF_DUT[ff]} PLP 門檻；"
                 f"報告 spec 對比 {T.FF_DUT[ff]}")
        try:
            self._arb_changed()
        except Exception:  # noqa: BLE001
            pass

    def _ff_guard(self, volts, where):
        """M.2 安全鎖：任何一個電壓 > 6 V → ValueError（同 All in Test u2core.dutspec.guard）"""
        T = self._T
        if self._ff_cur() != "M2":
            return
        top = max([float(v) for v in volts if v is not None] or [0.0])
        if top > T.M2_MAX_V:
            raise ValueError(f"DUT 規格是 M.2（VIN 3.3 V），{where} {top:g} V > {T.M2_MAX_V:g} V，拒絕輸出"
                             "（插的是 U.2 → ② 選 U.2；不是 → 改 VIN）")

    def _style_ch_btns(self):
        cur = self._arb_sel_ch()
        for ch, b in getattr(self, "arb_ch_btns", {}).items():
            sel = ch == cur
            col = self.head_c
            b.configure(bg=col if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", bd=3 if sel else 2,
                        font=(self.fam, self.CH_BTN_FONT, "bold") if sel else (self.fam, self.CH_BTN_FONT),
                        activebackground=col if sel else "#eaeef2", activeforeground="#ffffff" if sel else "#1f2328")

    def _style_tpl_btns(self):
        tpl = self.v["arb_tpl"].get()
        for key, b in getattr(self, "arb_tpl_btns", {}).items():
            sel = key == tpl
            col = getattr(b, "_sel_color", self.head_c)
            b.configure(bg=col if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", bd=4 if sel else 2,
                        font=(self.fam, 11, "bold") if sel else (self.fam, 11),
                        activebackground=col if sel else "#eaeef2", activeforeground="#ffffff" if sel else "#1f2328")

    def _arb_fields(self):
        T = self._T
        par = self.arb_par
        for w in par.winfo_children():
            w.destroy()
        tpl = self.v["arb_tpl"].get()
        for i, (k, lbl, _d, _u, sw) in enumerate(T.FIELDS.get(tpl, [])):
            r, c = divmod(i, 4)
            ttk.Label(par, text=lbl + ("　⇄逐 case" if sw else "")).grid(row=r * 2, column=c, sticky="w", padx=(0, 10))
            ttk.Entry(par, textvariable=self.v[f"arb_{tpl}_{k}"], width=30 if len(_d) > 14 else 16 if sw else 9).grid(
                row=r * 2 + 1, column=c, sticky="w", padx=(0, 10), pady=(0, 4))
        for c in range(4):
            par.columnconfigure(c, weight=1)
        if tpl == T.PWRDIS:                            # 12-09：接線／觸發提醒
            lb = ttk.Label(par, foreground="#9a6700", justify="left", text=(
                "PWRDIS：「PWRDIS 通道」（預設 CH3）只接 M.2 PWRDIS（L = 0 V、H = PWRDIS High）；M.2 VIN 由「DUT 供電通道」"
                "（預設 CH1）供 DUT VIN（3.3 V），填 0 = 主機板 M.2 槽供電。兩個都用這裡的參數，不用上面選的輸出通道。\n"
                "每個 case：主機在 Start 準位開好機 → arm → 跑 pattern（擷取第一個觸發）→ 跑完重開主機（OS 關機 → PWR_SW 開機，PWRDIS L）"
                "認碟 = 結果；重開時主機關著那段 DUT VIN 先放電到 0 V，按下開機那一刻才上電。\n"
                "觸發：pattern 期間 VIN 不會動 → ③ 主觸發改 RSTn 或 VBUS（PWRDIS H 時掉下來）；I/O Run／Verify 本工具不跑（略過）。\n"
                + self._c4_probe_note()))
            lb.grid(row=(len(T.FIELDS.get(tpl, [])) + 3) // 4 * 2, column=0, columnspan=4, sticky="w", pady=(2, 4))
        lb = getattr(self, "lb_n7", None)              # 0.144 Test ID 7：注入來源（依 VIN 自動分 M.2／U.2）＋ ripple board ＋ 接線提醒
        if lb is not None:                             # 只建一次（參數格每次切 Test ID 會重建，說明列不跟著建，免得 autowrap 綁到舊的）
            if tpl == T.NOISE:
                lb.pack(fill="x", after=self.arb_par, pady=(2, 4))
                self._n7_text()
            else:
                lb.pack_forget()

    def _n7_vin_txt(self, p):
        """Test ID 7 VIN 誰供電（說明列用；0.152 M.2、U.2 都是 N6705）"""
        from . import noise7 as NZ
        sup, ch = NZ.vin_supply(p, self._arb_sel_ch())
        if NZ.cal_mode(p):
            return (f"空載校正 → DUT 先拔開：關主機 → 關 ripple board → 從 J5 拔線；6104B C{NZ.CAL_CH} 和 GND 直接夾 J5。"
                    f"N6705 CH{self._arb_sel_ch()} 開始時關掉。跑完 ripple board 會自動關，再把線接回 DUT")
        if sup == "rb":
            return (f"AC ripple board 輸出 → DUT VIN（單獨供電，relay 整輪保持吸合）；N6705 CH{self._arb_sel_ch()} 開始時關掉，"
                    "線要從 VIN 拔掉，不能並聯")
        return f"N6705 CH{ch} → DUT VIN（DC {NZ.vin_of(p):g} V，整輪一直有電、測試主機開著）"

    def _n7_text(self):
        """Test ID 7 參數下面的說明（VIN 改了跟著換：≤ 150 kHz N6705 正弦、以上 T3AFG）"""
        if not hasattr(self, "v_n7"):
            return
        try:
            from . import noise7 as NZ
            _tpl, p = self._arb_params()
            ln = getattr(self, "fg_link", None)
            fg = ("已連線" if ln is not None and ln.up else "連線中" if ln is not None and ln.state == "connecting" else "未連線")
            bch, gap = NZ.board_ch(p), NZ.board_gap(p)
            rb = NZ.rb_vin(p)
            brd = (f"AC ripple board：USB 繼電器 CH{bch}（COM–NO，吸合 = ON），整輪保持吸合供電，每個頻點只開關 T3AFG。\n" if bch is not None and rb else
                   f"AC ripple board：USB 繼電器 CH{bch}（COM–NO，吸合 = ON），T3AFG 注入的頻點 ripple board 先開、{gap:g} s 後 "
                   f"T3AFG 輸出 ON；T3AFG 先關、{gap:g} s 後 ripple board 關（N6705 注入、Initial 不開）。\n" if bch is not None else
                   "AC ripple board：不控制（relay CH 填 0）。\n")
            self.v_n7.set(
                f"注入：{NZ.freq_line(p)}\n" + brd +
                f"接線：{self._n7_vin_txt(p)}；" + ("T3AFG CH1 → ripple board J2" if rb else
                                               "> 150 kHz 才用 T3AFG CH1 → AC ripple board（輸出自帶約 3.3 V，要串隔直電容）→ DUT VIN")
                + f"；T3AFG 目前{fg}。"
                + ("" if NZ.cal_mode(p) else f"打 noise 前先抓沒打 noise 的基準（Idle{'、Workload 各一組' if NZ.wl_on(p) else ''}，3 次平均），之後每個頻點 {'Idle 比 Idle、Workload 比 Workload' if NZ.wl_on(p) else '跟它比'}（只記錄）。"
                   f"FFT：{'示波器 F1–F8（本機 FFT 對照；跑完還原 F 設定）' if NZ.scope_fft_on(p) else '只用本機 FFT'}。\n") +
                (f"每個頻點：T3AFG 輸出 → 讀 C{NZ.CAL_CH} 注入成分 → 按比例調振幅 → 再量（最多 4 次）→ 存校正值（{NZ.cal_path()}）。"
                 "沒有接 DUT，不認碟、不判 PASS／FAIL。" if NZ.cal_mode(p) else
                 f"每個頻點：先認碟，碟正常才打（不正常 → 等降溫／link reset／重開主機，救不回來就停）→ 注入{' → 自動補償 T3AFG Vpp' if NZ.comp_on(p) else ''} → 停留 → Idle 強制擷取（兩台 {NZ.tdiv_s(p) * 1e3:g} ms/div）＋ FFT"
                + ("→ fio Workload 再擷取一次 ＋ FFT" if NZ.wl_on(p) else "") +
                " → 噪訊中主機開著 rescan（PCIe link／SMART，只看）→ 關注入 → 再 rescan：認不到 → link reset → 還認不到 → "
                "PWR_SW 重開主機（④「認不到時」）。判定同 All in Test：噪訊中 link 掉／降速、關注入後要 link reset 或重開才認到 = FAIL；"
                "VIN 注入成分不到位（目標 0.5–1.5 倍外）= 測試環境 ERROR"
                 + ("，空載校正的頻點只記錄" if rb and NZ.cal_from(p) else "") + "；有填 FFT 衰減下限才判 FFT。"))
        except Exception as e:  # noqa: BLE001
            self.v_n7.set(f"（Test ID 7 說明讀不到：{e}）")

    # ---- 溫箱 SU-221（12-07 使用者：「在 DC margin 加入 SU-221 0/25/50 degree 控制，會量三種溫度下的 DC margin」）
    # 0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」
    # 「Abnormal vin with 4 corner」）：溫箱從 Test ID 10 參數搬到 ⑤ 溫度環境卡（envcard.EnvCard），所有 Test ID、排程共用
    CHAM_KEY = "scope"
    CHAM_POLL_S = 5.0                                 # 等到溫時每幾秒讀一次溫度

    def _chamS(self):
        """All in Test 共用的 shared S（溫箱 COM／鮑率／到溫範圍都跟 All in Test 同一份設定）"""
        from u2core.shared import get_shared
        return get_shared(self)

    def _env_card(self, f):
        """溫度卡（envcard.EnvCard；0.184 起在 ② Test ID 下面，以前是 ⑤）；All in Test 元件載入失敗 → 一行說明，其他照常"""
        self.env = None
        try:
            from .envcard import EnvCard
            self.env = EnvCard(self, f)
            self.cham_auto, self.cham_ctl = self.env.auto, self.env.ctl     # 舊名（12-07 Test ID 10 測試用）
        except Exception as e:  # noqa: BLE001
            ttk.Label(f, text=f"溫度環境（SU-221／GL840）元件載入失敗：{type(e).__name__}: {e}", foreground="#cf222e").pack(anchor="w")

    def _cham_temps(self):
        """溫度點（°C）：用 / 或 , 分隔；讀不到 → []"""
        from .envcard import parse_temps
        return parse_temps(self.v["cham_temps"].get() if "cham_temps" in self.v else "")

    def _tid10_temps(self):
        """舊名 → _cham_temps（0.143 起所有 Test ID 共用）"""
        return self._cham_temps()

    def _cham_on(self):
        """勾「用溫箱自動設溫」且溫箱連著 → 溫箱 EspecChamber；否則 None（0.143 起所有 Test ID）"""
        env = getattr(self, "env", None)
        return env.chamber() if env is not None else None

    def _temp_plan(self):
        """→ (模式, 溫箱, 溫度點, 不能開始的原因)（envcard.EnvCard.plan；0.174 同 PLP-MISC-IO-Lite）：
        "auto" 勾啟動溫箱環溫測試且連著；"manual" 沒勾、溫度點 ≥ 2（每個溫度開始前跳確認窗）；None 只跑一輪"""
        env = getattr(self, "env", None)
        if env is None:
            return None, None, [], ""
        return env.plan(demo=bool(self.demo))

    def _plan_temps(self):
        """排程摘要用：這次會跑的溫度點（只跑一輪、設定有錯 → []）"""
        try:
            mode, _ch, temps, why = self._temp_plan()
        except Exception:  # noqa: BLE001
            return []
        return temps if mode is not None and not why else []

    def _ask_temp(self, t):
        """人工設溫（主執行緒）：跳確認窗 → 確定?（示範模式不跳，同 Lite 模擬模式）"""
        from tkinter import messagebox
        from .envcard import ASK_HINT, ASK_TXT
        if self.demo:
            self.log(f"🌡 示範模式：人工設溫 {t:g} °C（不跳確認窗）")
            return True
        self.log(f"🌡 人工設溫：請把溫箱設到 {t:g} °C，等確認")
        ok = messagebox.askokcancel("人工設溫", ASK_TXT.format(t=t) + "\n\n" + ASK_HINT, parent=self)
        self.log(f"🌡 人工設溫 {t:g} °C：" + ("已確認" if ok else "取消"))
        return bool(ok)

    def _tid_label(self):
        tpl = self.v["arb_tpl"].get() if "arb_tpl" in self.v else ""
        return f"Test ID {tpl[2:]}" if tpl.startswith("SV") else "自訂 ARB"

    def _temp_run(self, ch, temps, arb, count):
        """單一 Test ID：每個溫度點 SU-221 設溫、等到溫 → 跑一輪勾選的 case（一個 Capture，一份報告）→ 下一個溫度；
        全部跑完轉待機（0.143 起所有 Test ID；排程另走 _sched_soak：每個溫度跑完整個排程）。
        0.174 ch=None（沒勾啟動溫箱環溫測試、溫度點 ≥ 2）→ 人工設溫：每個溫度開始前跳確認窗，取消 = 停止（同 PLP-MISC-IO-Lite）"""
        import threading
        from u2core import chamberpanel as CP
        S = self._chamS()
        tol, hold = CP._num(CP.tol_var(S), 1.0), CP._num(CP.hold_var(S), 60.0)   # Tk 變數在主執行緒讀
        tid = self._tid_label()
        self._temp_stop = threading.Event()
        self._temp_active = True
        self._temp_ch = ch
        for b in (self.btn_go, self.btn_arb):
            b.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        ui = lambda fn: self.q_ui.put(("call", fn))  # noqa: E731
        txt = " → ".join(f"{t:g} °C" for t in temps)
        if ch is None:
            self.log(f"🌡 {tid} 溫度點 {txt}：人工設溫（溫箱不動），每個溫度開始前確認")
        else:
            self.log(f"🌡 {tid} 溫度點 {txt}：每個溫度 SU-221 設溫、到溫（±{tol:g} °C 維持 {hold:g} s）才跑勾選的 case")

        def ask(t):
            """背景 → 主執行緒跳確認窗，等回答（按停止也會結束等待）"""
            ev, box = threading.Event(), {}

            def show():
                try:
                    box["ok"] = self._ask_temp(t)
                finally:
                    ev.set()
            ui(show)
            while not ev.wait(0.3):
                if self._temp_stop.is_set():
                    return False
            return bool(box.get("ok"))

        def job():
            msg = ""
            try:
                for i, t in enumerate(temps):
                    if self._temp_stop.is_set():
                        msg = "已停止"
                        break
                    if ch is None:
                        ui(lambda t=t, i=i: self.v_status.set(f"🌡 溫度點 {i + 1}/{len(temps)}：人工設溫 {t:g} °C，等確認…"))
                        if not ask(t):
                            msg = "已停止" if self._temp_stop.is_set() else f"✗ 溫度 {t:g} °C 沒有確認，停止"
                            break
                        ui(lambda t=t: self.log(f"✓ 人工設溫 {t:g} °C → 開始跑 {tid}"))
                    else:
                        ui(lambda t=t, i=i: (self.v_status.set(f"🌡 溫度點 {i + 1}/{len(temps)}：溫箱設 {t:g} °C、等到溫…"),
                                             self.log(f"🌡 溫度點 {i + 1}/{len(temps)}：溫箱 SU-221 設 {t:g} °C、等到溫")))
                        reached, pv = ch.soak(t, tol=tol, hold_s=hold, timeout_s=7200.0, poll_s=self.CHAM_POLL_S,
                                              on_tick=lambda p, sp, el, t=t, i=i: ui(lambda: self.v_status.set(
                                                  f"🌡 溫度點 {i + 1}/{len(temps)}：設 {t:g} °C，目前 {p} °C（{int(el)} s）")),
                                              stop=self._temp_stop.is_set)
                        if not reached:
                            msg = "已停止" if self._temp_stop.is_set() else f"✗ 溫箱 {t:g} °C 等不到溫（2 小時），停止"
                            break
                        ui(lambda t=t, pv=pv: self.log(f"✓ 溫箱到溫 {pv} °C（設 {t:g} °C）→ 開始跑 {tid}"))
                    done = threading.Event()
                    self._temp_done = done
                    ui(lambda t=t: self.start_capture(count=count, arb=arb, temp=t))
                    while not done.wait(0.5):
                        if self._temp_stop.is_set() and not (self.cap is not None and self.cap.running):
                            break
                    if self._temp_stop.is_set():
                        msg = "已停止"
                        break
                else:
                    msg = f"✓ {txt} 全部跑完"
            except Exception as e:  # noqa: BLE001
                msg = f"✗ 溫度點流程錯誤：{type(e).__name__}: {e}"
            finally:
                if ch is not None:
                    try:
                        ch.standby()                           # 停止控溫、待機（不關冷凍機）
                    except Exception:  # noqa: BLE001
                        pass
                ui(lambda: self._temp_end(msg))
        threading.Thread(target=job, daemon=True, name="cham-temps").start()

    def _temp_end(self, msg):
        self._temp_active, self._temp_done = False, None
        if not (self.cap is not None and self.cap.running):
            for b in (self.btn_go, self.btn_arb):
                b.configure(state="normal")
            self.btn_stop.configure(state="disabled")
        tail = "（溫箱轉待機）" if getattr(self, "_temp_ch", None) is not None else "（人工設溫）"
        self.log(f"🌡 溫度點：{msg}{tail}")
        self.v_status.set(f"🌡 溫度點：{msg}{tail}")
        if getattr(self, "_sched", None) is not None:
            self._sched_after("error" if msg.startswith("✗") else "finished")

    # ---- case 表
    def _case_fill(self):
        """依目前範本／參數重填 case 表（數量變了 → 勾選重設成全選）"""
        tv = getattr(self, "tv_case", None)
        if tv is None:
            return
        tpl = self.v["arb_tpl"].get()
        try:
            _t, p = self._arb_params()
            rows = self._T.case_rows(tpl, p)
        except Exception:  # noqa: BLE001
            rows = []
        if self._case_n.get(tpl) != len(rows):
            if self._case_n.get(tpl) is not None:
                self._case_ovr.pop(tpl, None)             # case 數量變了（換 Test ID 參數）→ 舊的匯入對不上，清掉
            self._case_n[tpl] = len(rows)
            self._case_off[tpl] = set()
        off = self._case_off.setdefault(tpl, set())
        sel = tv.selection()
        keep = sel[0] if sel else None
        tv.delete(*tv.get_children())
        stat = getattr(self, "_case_stat", {}).get(tpl, {})
        for idx, no, cond, pt, dur, ed in rows:
            st, stag = stat.get(idx, ("", ""))
            tags = (("off",) if idx in off else ()) + (("edit",) if ed else ()) + ((stag,) if stag else ())
            tv.insert("", "end", iid=str(idx), values=("☐" if idx in off else "☑", no, cond, pt,
                                                         "" if dur is None else f"{dur * 1e3:.1f}",
                                                         "✎ 已編輯" if ed else "Test ID 定義", st), tags=tags)
        if keep is not None and tv.exists(keep):
            tv.selection_set(keep)
        n = len(rows)
        ne = sum(1 for r in rows if r[5])
        self.v_case_sum.set(f"共 {n} 個，勾 {n - len(off & set(range(n)))} 個要跑" + (f"，{ne} 個 ARB 已編輯" if ne else "") +
                            "　（點「跑」欄切換；雙擊編輯 ARB）" if n else "")

    def _case_click(self, e):
        tv = self.tv_case
        if tv.identify_region(e.x, e.y) != "cell":
            return
        iid = tv.identify_row(e.y)
        if not iid:
            return
        if tv.identify_column(e.x) != "#1":
            if iid in tv.selection():                     # 再點一次已選的那列 → 取消選取
                tv.selection_remove(iid)
                self._arb_changed()
                return "break"
            return
        off = self._case_off.setdefault(self.v["arb_tpl"].get(), set())
        off.symmetric_difference_update({int(iid)})
        self._case_fill()
        self._arb_changed()
        return "break"

    def _case_all(self, on):
        tpl = self.v["arb_tpl"].get()
        n = self._case_n.get(tpl, 0)
        self._case_off[tpl] = set() if on else set(range(n))
        self._case_fill()
        self._arb_changed()

    def _case_selected(self, ns):
        """要跑的 case idx（全選 → 全部）"""
        off = self._case_off.get(self.v["arb_tpl"].get(), set())
        return [i for i in range(ns) if i not in off]

    def _arb_params(self):
        tpl = self.v["arb_tpl"].get()
        if tpl == "CUSTOM":
            return tpl, {"cfg": self._custom_get().to_dict()}
        return tpl, self._arb_params_for(tpl)

    def _arb_params_for(self, tpl):
        """任一個 Test ID 目前的參數（含匯入／編輯過的 case 覆寫）；0.132 全部 Test ID 匯出／匯入也用"""
        p = {k: self.v[f"arb_{tpl}_{k}"].get() for k, *_r in self._T.FIELDS.get(tpl, [])}
        o = getattr(self, "_case_ovr", {}).get(tpl)
        if o and tpl in self._T.TESTIDS:
            p["override"] = dict(o)
        return p

    # ---- 每個 case 的 ARB：匯出／編輯／匯入（2026-12-02 使用者：「每個 test case arb 可匯出編輯跟匯入」）
    def _case_list(self):
        tpl, p = self._arb_params()
        return tpl, p, self._T.case_rows(tpl, p)

    def _case_export(self, folder=None, xlsx=None):
        """⇩ 匯出：預設一個 Excel（0.100）；存檔類型選 CSV／folder 有給 → 每個 case 一個 N6705 CSV（舊做法）"""
        from tkinter import filedialog, messagebox
        from u2core import arbmodule as AM
        T = self._T
        tpl, p, rows = self._case_list()
        if not rows:
            return []
        if tpl == T.NOISE:                                  # 0.144 Test ID 7：正弦注入（T3AFG／N6705），沒有 ARB 點可匯出
            self.v_status.set("Test ID 7 Noise on VIN 是正弦注入（T3AFG／N6705），沒有 ARB 點可匯出；頻點改「注入頻率」欄")
            return []
        asked = folder is None and xlsx is None             # 從按鈕來（跳存檔對話框）才顯示完成訊息
        if asked:
            tid = os.path.splitext(T.case_csv_name(tpl, 1))[0].rsplit("_Case", 1)[0]
            path = filedialog.asksaveasfilename(
                parent=self, title="匯出每個 case 的 ARB", defaultextension=".xlsx", initialfile=f"{tid}_ARB.xlsx",
                filetypes=[("Excel（一個檔，所有 case 在同一張工作表）", "*.xlsx"), ("N6705 CSV（每個 case 一個檔，存到這個資料夾）", "*.csv")])
            if not path:
                return []
            if path.lower().endswith(".csv"):
                folder = os.path.dirname(path)
            else:
                xlsx = path
        if xlsx:
            return self._case_export_xlsx(xlsx, tpl, p, rows, ask=asked)
        d = folder
        if not d:
            return []
        ch, out = self._arb_sel_ch(), []
        for idx, no, cond, pt, _dur, ed in rows:
            path = os.path.join(d, T.case_csv_name(tpl, no))
            note = os.path.splitext(T.case_csv_name(tpl, no))[0] + (" (edited)" if ed else "")   # N6705 CSV 只吃 ASCII
            AM.export_csv(T.build(tpl, p, ch=ch, idx=idx), path, note=note)
            out.append(path)
        self.log(f"⇩ 匯出 {len(out)} 個 case 的 ARB CSV → {d}")
        if asked:
            messagebox.showinfo("匯出 ARB", f"已匯出 {len(out)} 個檔案到\n{d}\n\n改好後按「⇧ 匯入…」選回來（檔名的 Case 編號對回去）",
                                parent=self)
        return out

    def _case_export_all(self, path=None):
        """0.132（12-15 使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」）：
        全部 Test ID 的每個 case 存成一個 Excel（arbxlsx.export_all_xlsx）。→ [path] / []"""
        from tkinter import filedialog, messagebox
        from u2core import arbmodule as AM
        from . import arbxlsx as AX
        T = self._T
        ask = path is None
        if ask:
            path = filedialog.asksaveasfilename(parent=self, title="全部 Test ID 的 case ARB 存成一個 Excel", defaultextension=".xlsx",
                                                initialfile="全部TestID_ARB.xlsx", filetypes=[("Excel", "*.xlsx")])
            if not path:
                return []
        ch, groups, skip, n = self._arb_sel_ch(), [], [], 0
        for tpl in T.TESTIDS:
            if tpl == T.NOISE:                              # 0.144 Test ID 7 沒有 ARB 點（正弦注入）
                continue
            try:
                p = self._arb_params_for(tpl)
                cases = []
                for idx, no, cond, pt, dur, ed in T.case_rows(tpl, p):
                    note = os.path.splitext(T.case_csv_name(tpl, no))[0] + (" (edited)" if ed else "")
                    cases.append((no, cond, pt, dur, ed, AM.csv_text(T.build(tpl, p, ch=ch, idx=idx), note=note)))
            except Exception as e:  # noqa: BLE001
                skip.append(f"Test ID {tpl[2:]}：{type(e).__name__}: {e}")
                continue
            if cases:
                groups.append((int(tpl[2:]), T.TPL_NAME.get(tpl, tpl), cases))
                n += len(cases)
        try:
            AX.export_all_xlsx(path, f"全部 Test ID — N6705 CH{ch} ARB（{len(groups)} 個 Test ID、{n} 個 case）", groups)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 匯出 Excel 失敗：{type(e).__name__}: {e}")
            if ask:
                messagebox.showerror("匯出 ARB", f"匯出 Excel 失敗：{e}", parent=self)
            return []
        self.log(f"⇩ 匯出全部 Test ID：{len(groups)} 個 Test ID、{n} 個 case 的 ARB → {path}（每個 Test ID 一張工作表，一列一個點）"
                 + (f"；略過 {len(skip)} 個 Test ID" if skip else ""))
        for b in skip:
            self.log(f"⚠ {b}")
        if ask:
            messagebox.showinfo("匯出 ARB", f"已匯出 {len(groups)} 個 Test ID、{n} 個 case 到\n{path}\n\n"
                                "每個 Test ID 一張工作表（Test ID 3、Test ID 11…），那個 Test ID 的所有 case 在同一張、一列 = 一個點；"
                                "改好後按「⇧ 匯入…」選這個檔，一次全部套回"
                                + (f"\n\n略過：\n" + "\n".join(skip[:6]) if skip else ""), parent=self)
        return [path]

    def _case_export_xlsx(self, path, tpl, p, rows, ask=False):
        from tkinter import messagebox
        from u2core import arbmodule as AM
        from . import arbxlsx as AX
        T = self._T
        ch, cases = self._arb_sel_ch(), []
        for idx, no, cond, pt, dur, ed in rows:
            note = os.path.splitext(T.case_csv_name(tpl, no))[0] + (" (edited)" if ed else "")
            cases.append((no, cond, pt, dur, ed, AM.csv_text(T.build(tpl, p, ch=ch, idx=idx), note=note)))
        try:
            AX.export_xlsx(path, f"{T.TPL_NAME.get(tpl, tpl)} — N6705 CH{ch} ARB（{len(cases)} 個 case）", cases, tid=int(tpl[2:]))
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 匯出 Excel 失敗：{type(e).__name__}: {e}")
            if ask:
                messagebox.showerror("匯出 ARB", f"匯出 Excel 失敗：{e}", parent=self)
            return []
        self.log(f"⇩ 匯出 {len(cases)} 個 case 的 ARB → {path}（工作表「{AX.tid_sheet(int(tpl[2:]))}」，所有 case 同一張、一列一個點）")
        if ask:
            messagebox.showinfo("匯出 ARB", f"已匯出 {len(cases)} 個 case 到\n{path}\n\n所有 case 在同一張工作表"
                                f"「{AX.tid_sheet(int(tpl[2:]))}」（一列 = 一個點），改好後按「⇧ 匯入…」選這個檔", parent=self)
        return [path]

    def _case_import(self, paths=None):
        """⇧ 匯入：Excel 或 N6705 CSV。0.132：Excel（每個 Test ID 一張工作表，一列一個點）依 Test ID＋Case
        一次套回各 Test ID 的各 case；舊格式（每個 case 一張工作表 CaseNN）／CSV 照舊套到目前的 Test ID"""
        from tkinter import filedialog, messagebox
        from u2core import arbmodule as AM
        T = self._T
        cur = self.v["arb_tpl"].get()
        ask = paths is None
        if ask:
            paths = filedialog.askopenfilenames(parent=self, title="匯入 case ARB（Excel 或 CSV，CSV 可多選）",
                                                filetypes=[("Excel／N6705 ARB CSV", "*.xlsx *.csv"), ("Excel", "*.xlsx"),
                                                           ("N6705 ARB CSV", "*.csv"), ("全部", "*.*")])
        paths = list(paths or [])
        if not paths:
            return 0
        sel = self.tv_case.selection()
        ch, ok, bad = self._arb_sel_ch(), 0, []
        same = same_back = 0
        items = []                                        # (顯示名稱, Test ID 範本, case 編號 or None, 讀檔函式)
        n_csv = sum(1 for x in paths if not str(x).lower().endswith(".xlsx"))
        for path in paths:
            if str(path).lower().endswith(".xlsx"):       # 0.132：Excel 每個 Test ID 一張工作表（舊的每個 case 一張也讀）
                from . import arbxlsx as AX
                try:
                    sheets = AX.read_sheets(path)
                except Exception as e:  # noqa: BLE001
                    bad.append(f"{os.path.basename(path)}：{type(e).__name__}: {e}")
                    continue
                if not sheets:
                    bad.append(f"{os.path.basename(path)}：沒有 Test ID、Case、電壓 V、停留 s 表頭的工作表，也沒有舊格式 Case01…")
                for tid, no, txt in sheets:
                    items.append((f"{os.path.basename(path)}［" + (f"Test ID {tid} " if tid is not None else "") + f"Case {no}］",
                                  f"SV{tid}" if tid is not None else cur,
                                  no, lambda base, txt=txt: AM.parse_csv(txt, base)))
            else:
                items.append((os.path.basename(path), cur, T.case_no_from_name(path),
                              lambda base, path=path: AM.import_csv(path, base=base)))
        ctx, per = {}, {}

        def get_ctx(tpl):
            if tpl not in ctx:
                if tpl not in T.TESTIDS or tpl == T.NOISE:      # 0.144 Test ID 7 沒有 ARB 點可匯入
                    ctx[tpl] = None
                else:
                    pp = self._arb_params_for(tpl)
                    rr = T.case_rows(tpl, pp)
                    if tpl != cur and self._case_n.get(tpl) != len(rr):
                        # 別的 Test ID：記下 case 數，切過去時這次匯入的覆寫才不會被當成對不上清掉；
                        # case 數跟上次不一樣 → 舊覆寫對不上，先清掉（同 _case_fill）
                        if self._case_n.get(tpl) is not None:
                            self._case_ovr.pop(tpl, None)
                        self._case_off[tpl] = set()
                        self._case_n[tpl] = len(rr)
                    ctx[tpl] = (pp, {int(r[1]): r[0] for r in rr}, self._case_ovr.setdefault(tpl, {}))
            return ctx[tpl]
        for name, tpl, no, read in items:
            try:
                c0 = get_ctx(tpl)
            except Exception as e:  # noqa: BLE001
                bad.append(f"{name}：Test ID {tpl[2:]} 參數有誤（{e}）")
                continue
            if c0 is None:
                bad.append(f"{name}：" + (f"沒有 Test ID {tpl[2:]}" if tpl.startswith("SV") else "目前不是 Test ID（自訂 ARB）"))
                continue
            p, by_no, ovr = c0
            only_cur = tpl == cur and n_csv == 1 and len(items) == 1
            idx = by_no.get(no) if no is not None else (int(sel[0]) if sel and only_cur else None)
            if idx is None:
                bad.append(f"{name}：" + ("沒有這個 Case 編號" if no is not None else "檔名沒有對得上的 Case 編號（先點一列再只選一個檔）"))
                continue
            try:
                c, _iw = read(T.build(tpl, p, ch=ch, idx=idx))
                c.channel = ch
                err, _w = AM.validate(c)
                if err:
                    raise ValueError("；".join(err[:3]))
            except Exception as e:  # noqa: BLE001
                bad.append(f"{name}：{e}")
                continue
            if self._same_as_def(tpl, p, ch, idx, c):       # 0.100：Excel 整本匯入，沒改的 case 不標「已編輯」
                if ovr.pop(str(idx), None) is not None:
                    same_back += 1
                else:
                    same += 1
                continue
            ovr[str(idx)] = c.to_dict()
            ok += 1
            per[tpl] = per.get(tpl, 0) + 1
        multi = len({t for _n, t, *_r in items}) > 1
        self.log(f"⇧ 匯入 {ok} 個 case ARB" + ("（" + "、".join(f"Test ID {t[2:]} {k} 個" for t, k in sorted(
                     per.items(), key=lambda x: int(x[0][2:]))) + "）" if multi and per else "")
                 + (f"；{same} 個跟 Test ID 定義相同（不標已編輯）" if same else "")
                 + (f"；{same_back} 個改回 Test ID 定義" if same_back else "") + (f"，{len(bad)} 個失敗" if bad else ""))
        for b in bad:
            self.log(f"⚠ {b}")
        self._case_fill()
        self._arb_changed()
        self.autosave()
        if ask and bad:
            messagebox.showwarning("匯入 ARB", f"成功 {ok} 個，失敗 {len(bad)} 個：\n" + "\n".join(bad[:8]), parent=self)
        elif ask and multi:
            messagebox.showinfo("匯入 ARB", f"已套用 {ok} 個 case（" + ("、".join(f"Test ID {t[2:]} {k} 個" for t, k in sorted(
                per.items(), key=lambda x: int(x[0][2:]))) or "全部跟 Test ID 定義相同") + "）", parent=self)
        return ok

    def _same_as_def(self, tpl, p, ch, idx, cfg):
        """匯入的 ARB 點表跟 Test ID 定義（不含覆寫）一樣？（電壓 1 mV、時間 1 µs 內算一樣）"""
        from u2core import arbmodule as AM
        try:
            base = self._T.build(tpl, {k: v for k, v in p.items() if k != "override"}, ch=ch, idx=idx)
            a, b = AM.to_udef(cfg), AM.to_udef(base)
            return cfg.arb_type == base.arb_type and len(a) == len(b) and all(
                abs(x[0] - y[0]) <= 1e-3 and abs(x[1] - y[1]) <= 1e-6 and int(x[2]) == int(y[2]) for x, y in zip(a, b))
        except Exception:  # noqa: BLE001
            return False

    def _case_ovr_clear(self, idx=None):
        tpl = self.v["arb_tpl"].get()
        if idx is None:
            self._case_ovr.pop(tpl, None)
        else:
            self._case_ovr.get(tpl, {}).pop(str(idx), None)
        self._case_fill()
        self._arb_changed()
        self.autosave()

    def _case_dbl(self, e):
        iid = self.tv_case.identify_row(e.y)
        if iid and self.tv_case.identify_column(e.x) != "#1":
            self._case_edit(int(iid))
            return "break"

    def _case_edit(self, idx):
        """雙擊一列 → 對話框（ArbPanel，同自訂 ARB）編輯這個 case 的 ARB；套用 → 存成這個 case 的覆寫"""
        from u2core import arbmodule as AM
        T = self._T
        tpl, p, rows = self._case_list()
        row = next((r for r in rows if r[0] == idx), None)
        if row is None or tpl not in T.TESTIDS:
            return None
        if tpl == T.NOISE:                                  # 0.144 Test ID 7：雙擊不編 ARB（正弦注入）
            self.v_status.set("Test ID 7 的頻點、注入量在上面參數改（注入頻率／T3AFG Vpp／N6705 Vpp），沒有 ARB 可編")
            return None
        ch = self._arb_sel_ch()
        cfg = T.build(tpl, p, ch=ch, idx=idx)
        cfg.continuous = False
        w = tk.Toplevel(self)
        w.title(f"編輯 ARB — {T.TPL_NAME.get(tpl, tpl)} Case {row[1]}（CH{ch}）")
        w.transient(self)
        bar = ttk.Frame(w, padding=(10, 8))
        bar.pack(side="bottom", fill="x")                 # side=bottom 先 pack，才不會被面板擠掉
        ttk.Label(w, text=f"Case {row[1]}：{row[2]}" + (f"｜{row[3]}" if row[3] else ""), style="Trig.TLabel",
                  padding=(10, 8, 10, 0)).pack(side="top", anchor="w")
        pan = AM.ArbPanel(w, cfg=cfg, on_change=None, on_apply=None, preview_height=2.0,
                          title=f"Case {row[1]} ARB", layout="narrow")   # 預覽放下面、整寬：資訊列字才放得下
        pan.pack(side="top", fill="both", expand=True, padx=10)
        try:                                              # Test ID 的點表「備註」（例「ON t · Immediate after ON (1)」）要放得下
            pan.tree.column("note", width=240, minwidth=160)
        except (AttributeError, tk.TclError):
            pass

        def apply():
            try:
                c = pan.get()
                c.channel = ch
                err, _w = AM.validate(c)
                if err:
                    raise ValueError("；".join(err[:3]))
            except Exception as ex:  # noqa: BLE001
                from tkinter import messagebox
                messagebox.showerror("ARB 參數", str(ex), parent=w)
                return
            self._case_ovr.setdefault(tpl, {})[str(idx)] = c.to_dict()
            self.log(f"✎ Case {row[1]} ARB 已編輯")
            w.destroy()
            self._case_fill()
            self._arb_changed()
            self.autosave()

        def reset():
            w.destroy()
            self._case_ovr_clear(idx)
        ttk.Button(bar, text="取消", command=w.destroy).pack(side="right")
        ttk.Button(bar, text="還原 Test ID 定義", command=reset).pack(side="right", padx=6)
        ttk.Button(bar, text="✔ 套用到這個 case", style="Start.TButton", command=apply).pack(side="right")
        w._apply, w._reset, w._panel = apply, reset, pan
        self._case_win = w
        return w

    def _arb_cfg(self):
        """UI → Capture cfg["arb"]：只套用選中的那一個通道（每個 case 都驗證；有錯 → ValueError）"""
        from u2core import arbmodule as AM
        T = self._T
        ch = self._arb_sel_ch()
        tpl, p = self._arb_params()
        if tpl == T.PWRDIS:                       # 0.116：PWRDIS 用自己的通道（預設 CH3），DUT VIN 另一個通道（預設 CH1）
            ch, _vch = pwrdis_chans(p)
        ns = T.n_sweep(tpl, p)
        run = self._case_selected(ns) if tpl != "CUSTOM" else [0]
        if not run:
            raise ValueError("case 表沒有勾任何一個要跑的 case")
        keep, tops = None, []
        for idx in run:
            try:
                c = T.build(tpl, p, ch=ch, idx=idx)
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"CH{ch} 參數：{e}") from e
            err, _w = AM.validate(c)
            if err:
                raise ValueError(f"CH{ch} {T.TPL_NAME[tpl]}：" + "；".join(err[:3]))
            keep = float(c.dc_value)
            tops.append(keep)
            try:
                _t, vv = T.preview(c)
                tops.append(max(vv) if vv else keep)
                if c.last_value:
                    keep = float(vv[-1]) if vv else keep
            except Exception:  # noqa: BLE001
                pass
        self._ff_guard(tops, f"CH{ch} ARB 最高")                  # 0.117 M.2 安全鎖
        if tpl == T.PWRDIS:
            self._ff_guard([T.num(p.get("vin", 0), "V")], "Test ID 13 DUT VIN")
        lb = self.v["arb_lb"].get().strip() or self.ARB_CH_LABEL.get(ch, f"CH{ch}")
        if tpl == T.PWRDIS:
            lb = "PWRDIS"
        return {"chans": [{"ch": ch, "label": lb, "tpl": tpl, "p": p, "keep_v": keep}], "sweep_mode": "each",
                "nsweep": len(run), "cases": run if len(run) < ns else [],
                "end": end_key(self.v["arb_end"].get())}

    def _arb_changed(self):
        if getattr(self, "_arb_job", None):
            try:
                self.after_cancel(self._arb_job)
            except Exception:  # noqa: BLE001
                pass
        self._arb_job = self.after(250, self._arb_preview)

    def _arb_preview(self):
        """參數改了：存設定、刷新 case 表、更新摘要／錯誤訊息（自訂：ArbPanel 自己有預覽）。
        12-10 使用者：「UI 這裡都可刪了」→ Test ID 的 ARB 預覽圖拿掉（名稱沿用，很多地方呼叫）"""
        self._arb_job = None
        try:
            self.autosave()                       # 12-04：參數改了就存（當掉／強制關也不會回到預設）
        except Exception:  # noqa: BLE001
            pass
        from u2core import arbmodule as AM
        T = self._T
        tpl = self.v["arb_tpl"].get()
        ch = self._arb_sel_ch()
        msgs, sums = [], []
        try:
            a = self._arb_cfg()
        except ValueError as e:
            a = None
            msgs.append(str(e))
        if tpl != "CUSTOM":
            try:
                _t, p = self._arb_params()
                for idx in range(T.n_sweep(tpl, p)):                       # 每個 case 的 ARB 建得出來（錯誤 → 下面訊息列）
                    T.build(tpl, p, ch=ch, idx=idx)
                self._case_fill()
            except Exception as e:  # noqa: BLE001
                msgs.append(str(e))
        if tpl == T.NOISE:
            self._n7_text()
        if a is not None:
            try:
                if tpl == T.NOISE:                     # 0.144 Test ID 7：正弦連續輸出，ARB 長度沒意義 → 寫停留／段數
                    from . import noise7 as NZ
                    p0 = a["chans"][0]["p"]
                    sums.append(f"CH{ch} {T.TPL_NAME[tpl]} · 每頻點停留 {NZ.dwell_s(p0):g} s · "
                                + ("Idle＋Workload" if NZ.wl_on(p0) else "只量 Idle") + f" · {a['nsweep']} case")
                else:
                    c0 = T.build(a["chans"][0]["tpl"], a["chans"][0]["p"], ch=ch, idx=0)
                    sums.append(f"CH{ch} {T.TPL_NAME[tpl]} · {AM.SHAPE_NAME.get(c0.shape, c0.shape)} · "
                                f"{AM.duration(c0) * 1e3:.1f} ms" + (f" × {c0.repeat}" if c0.repeat > 1 else "")
                                + (f" · {a['nsweep']} case" if a["nsweep"] > 1 else ""))
            except Exception:  # noqa: BLE001
                pass
            try:
                n = int(float(self.v["arb_loops"].get() or 0))
            except ValueError:
                n = 1
            tot = "直到 ■ 停止" if n <= 0 else f"{n * a['nsweep']} 次擷取"
            self.v_arb_sum.set("　".join(sums) + f"　→ {tot}")
        else:
            self.v_arb_sum.set("")
        self.v_arb_msg.set(("✗ " + "；".join(msgs)) if msgs else "")

    def psu_dc(self, output=None):
        """電源手動：選中通道 ABOR:TRAN → VOLT／CURR（→ OUTP ON／OFF）→ 讀回 MEAS:VOLT?（背景執行緒）"""
        from . import n6705 as N
        ch = self._arb_sel_ch()
        try:
            volt = float(self.v["ps_volt"].get() or 0)
            curr = float(self.v["ps_curr"].get() or 0)
        except ValueError:
            self.v_ps_read.set("✗ 電壓／限流不是數字")
            return
        if volt < 0 or curr < 0:
            self.v_ps_read.set("✗ 電壓／限流不能是負的")
            return
        try:
            self._ff_guard([volt], f"電源手動 CH{ch}")                # 0.117 M.2 安全鎖
        except ValueError as e:
            self.v_ps_read.set(f"✗ {e}")
            self.log(f"✗ {e}")
            return
        if self.cap is not None and self.cap.running:
            self.v_ps_read.set("✗ 擷取中不能手動調電源（先 ■ 停止）")
            return
        if not (self.psu and self.psu.up):
            self.v_ps_read.set("✗ N6705 還沒連線")
            return
        self.v_ps_read.set("設定中…")

        def job():
            try:
                rb = self.psu.call(lambda d: N.set_dc(d, ch, volt, curr if curr > 0 else None, output))
                msg = f"CH{ch} {volt:g} V" + ("" if output is None else "，輸出 ON" if output else "，輸出 OFF") + \
                    (f"　讀回 {rb:.3f} V" if rb is not None else "")
                self.log(f"N6705 電源手動：{msg}")
                self.q_ui.put(("ps", msg))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("ps", f"✗ {e}"))
        threading.Thread(target=job, daemon=True).start()

    def psu_abort(self):
        """⛔ N6705 安全中止：停止擷取 → ABOR:TRAN → OUTP OFF（選中的通道）"""
        from . import n6705 as N
        if self.cap is not None and self.cap.running:
            self.cap.stop()
        chans = [self._arb_sel_ch()]
        if not (self.psu and self.psu.up):
            self.log("⚠ N6705 斷線，無法送安全中止 — 請手動按 N6705 Output Off")
            self.v_status.set("⚠ N6705 斷線，無法送安全中止 — 請手動按 Output Off")
            return

        def job():
            try:
                self.psu.call(lambda d: N.abort(d, chans, output_off=True))
                self.log(f"⛔ N6705 安全中止：ABOR:TRAN → OUTP OFF（CH {chans}）")
            except Exception as e:  # noqa: BLE001
                self.log(f"✗ N6705 安全中止失敗：{e} — 請手動按 N6705 Output Off")
        threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------------ ③ 觸發＋擷取
    def _trigger(self, f):
        g = ttk.Frame(f)
        g.pack(fill="x")
        ttk.Label(g, text="MASTER（主）").grid(row=0, column=0, sticky="w")
        ttk.Combobox(g, textvariable=self.master_model, values=["8208HD", "6104B"], state="readonly", width=8).grid(
            row=0, column=1, sticky="w", padx=(6, 18))
        srcs = [f"C{i + 1}  {n}" for i, n in enumerate(NAMES[MASTER_DEF])]
        tsrc = next((s for s in srcs if s.split()[-1] == TRIG_NAME), srcs[-1])
        ttk.Label(g, text="觸發通道", style="Trig.TLabel").grid(row=0, column=2, sticky="w")
        cb_src = ttk.Combobox(g, textvariable=self._sv("trig_src", tsrc), values=srcs, state="readonly", width=12)
        cb_src.grid(row=0, column=3, sticky="w", padx=(6, 18))
        cb_src.bind("<<ComboboxSelected>>", self._on_trig_src)
        ttk.Label(g, text="準位", style="Trig.TLabel").grid(row=0, column=4, sticky="w")
        ttk.Spinbox(g, textvariable=self._sv("trig_level", f"{self._trig_vnom(TRIG_NAME) * 0.5:g}"), from_=-50, to=50, increment=0.01,
                    width=7).grid(row=0, column=5, sticky="w", padx=(6, 2))
        ttk.Label(g, text="V").grid(row=0, column=6, sticky="w")
        ttk.Label(g, text="斜率", style="Trig.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        sf = ttk.Frame(g)
        sf.grid(row=1, column=1, columnspan=6, sticky="w", pady=(6, 0), padx=(6, 0))
        sv = self._sv("trig_slope", "EITHER")
        self._trig_slope_user = False
        self._trig_slope_user_tpl = None
        for txt, val in (("↑ Rising", "POS"), ("↓ Falling", "NEG"), ("↕ Either", "EITHER")):
            ttk.Radiobutton(sf, text=txt, value=val, variable=sv,
                            command=self._on_slope_click).pack(side="left", padx=(0, 14))
        tdivs = ["0.0001", "0.0005", "0.001", "0.002", "0.005", "0.01", "0.02", "0.05", "0.1", "0.5", "1"]
        # 12-04 使用者：「master:2.0ms;slave:10ms」→ 主、輔各自的時基
        for tag, kt, kd, dt, dd in (("主", "tdiv", "delay", "0.002", "-0.003"), ("輔", "tdiv_s", "delay_s", "0.01", "0.03")):
            ttk.Label(sf, text=f"　{tag} T/div").pack(side="left")
            ttk.Combobox(sf, textvariable=self._sv(kt, dt), values=tdivs, width=7).pack(side="left", padx=(2, 0))
            ttk.Label(sf, text="s Delay").pack(side="left")
            ttk.Entry(sf, textvariable=self._sv(kd, dd), width=8).pack(side="left", padx=(2, 0))
            ttk.Label(sf, text="s").pack(side="left")
        self._sv("trig_mode", "SINGLE")
        b = ttk.Button(sf, text="⤒ 套用到兩台", style="U.Small.TButton", command=self.write_trigger)
        b.pack(side="left", padx=(14, 0))
        b2 = ttk.Button(sf, text="⇩ 讀回儀器設定", style="U.Small.TButton", command=self.read_hv)
        b2.pack(side="left", padx=(6, 0))
        self.Tip(b2, "示波器目前的時基（T/div、Delay）讀回填進這裡，兩台各通道 V/div／Offset 記住（強制擷取後還原成這組，不做 Auto scale）。"
                     "開程式連上時也會自動讀一次")
        self.Tip(b, "寫入兩台的時基（T/div、Delay）＋主觸發（通道／準位／斜率）＋主 Aux Out → 輔 EXT 同步；"
                    "不動通道、V/div。每次擷取前也會自動套用主觸發")
        r = ttk.Frame(f)
        r.pack(fill="x", pady=(8, 0))
        ttk.Label(r, text="▶ 只擷取 次數").pack(side="left")
        sp = ttk.Spinbox(r, textvariable=self._sv("cap_n", "10"), from_=0, to=100000, width=7)
        sp.pack(side="left", padx=4)
        self.Tip(sp, "0 = 一直到 ■ 停止")
        ttk.Label(r, text="　等觸發逾時").pack(side="left")
        e = ttk.Entry(r, textvariable=self._sv("cap_to", "0"), width=6)
        e.pack(side="left", padx=4)
        self.Tip(e, "0 = 一直等；逾時 → 重新 arm 同一個序號（ARB 模式逾時 = ARB 長度 + 1 s，不用這個）")
        ttk.Label(r, text="s").pack(side="left")
        r2 = ttk.Frame(f)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="存到").pack(side="left")
        ttk.Entry(r2, textvariable=self._sv("folder", os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")),
                  width=40).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(r2, text="…", width=3, command=self._pick_folder).pack(side="left")
        ttk.Label(r2, text="　前綴").pack(side="left")
        ttk.Entry(r2, textvariable=self._sv("prefix", "DUT1"), width=12).pack(side="left", padx=4)
        r3 = ttk.Frame(f)
        r3.pack(fill="x", pady=(4, 0))
        ttk.Label(r3, text="波形資料").pack(side="left")
        # 12-09 使用者：「整個測試資料檔案太大，需調整」→ 選「預設不存 CSV」：CSV 是 .trc 同一份資料的文字檔（約 10 倍大），
        # 預設不勾（設定鍵改 fmt_csv_v2，舊的「有勾」不沿用）；原始 .trc 照存，報告／重算都讀 .trc
        for k, txt, d in (("trc", "原始 .trc", True), ("csv_v2", "CSV", False), ("npz", "NPZ", False)):
            cb_ = ttk.Checkbutton(r3, text=txt, variable=self._bv(f"fmt_{k}", d))
            cb_.pack(side="left", padx=(8, 0))
            if k == "csv_v2":
                self.Tip(cb_, "每個通道再存一份 CSV（時間, 電壓 文字檔）：跟 .trc 同一份資料，約 10 倍大（實機幾百萬點時一次擷取可到 1 GB 以上）。"
                              "預設不存；要給 Excel／其他程式用再勾")
        r4 = ttk.Frame(f)
        r4.pack(fill="x", pady=(6, 0))
        self.pb = ttk.Progressbar(r4, mode="determinate", length=240, maximum=10)
        self.pb.pack(side="left")
        self._cap_last = "—"
        self.v_prog = tk.StringVar(self, value="待命")
        ttk.Label(r4, textvariable=self.v_prog, font=(self.fam, 10, "bold"), foreground="#0958d9").pack(side="left", padx=8)

    def _pick_folder(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self, initialdir=self.v["folder"].get() or os.path.expanduser("~"))
        if d:
            self.v["folder"].set(d)

    def _arb_vtop(self):
        """這組 ARB 的最高電壓（V）；算不出來 → 0"""
        try:
            tpl, p = self._arb_params()
            return float(self._T.vmax(tpl, p) or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def _trig_vnom(self, name):
        """觸發通道的「滿幅」：VIN／VBUS 跟 ARB 最高電壓走（PJ2 M.2 = 3.3 V、PCIe 卡 = 12 V），其他用標稱"""
        if name in ("VIN", "VBUS"):
            vt = self._arb_vtop() if hasattr(self, "_T") and "arb_tpl" in getattr(self, "v", {}) else 0.0
            if vt > 0:
                return vt
        return VNOM.get(name, 0) or 0.0

    def _trig_src_name(self):
        parts = self.v["trig_src"].get().split()
        return parts[-1] if len(parts) >= 2 else ""

    def _on_trig_src(self, _e=None):
        """換觸發通道 → 準位改成該通道滿幅的 50 %（VIN = ARB 最高電壓的 50 %）"""
        vnom = self._trig_vnom(self._trig_src_name())
        if vnom:
            self.v["trig_level"].set(f"{vnom * 0.5:g}")

    def _sync_trig_level(self):
        """觸發在 VIN／VBUS：準位不在 ARB 範圍 5–95 % 內（例 VIN 從 12 V 換成 3.3 V、舊設定的 RSTn 0.9 V）→ 改成 50 %"""
        nm = self._trig_src_name()
        if nm not in ("VIN", "VBUS") or "trig_level" not in self.v:
            return
        top = self._trig_vnom(nm)
        if top <= 0:
            return
        try:
            lv = float(self.v["trig_level"].get())
        except ValueError:
            lv = -1.0
        if not (0.05 * top <= lv <= 0.95 * top):
            self.v["trig_level"].set(f"{top * 0.5:g}")
            if hasattr(self, "log"):
                self.log(f"主觸發 {nm} 準位 {lv:g} V 不在 ARB 0–{top:g} V 的 5–95 % → 改 {top * 0.5:g} V")

    def _on_slope_click(self):
        """使用者在 UI 點斜率 → 只對目前這個 Test ID 有效（換 Test ID／排程下一項 → 回到那個 Test ID 的斜率）"""
        self._trig_slope_user = True
        self._trig_slope_user_tpl = self.v["arb_tpl"].get() if "arb_tpl" in self.v else None

    def _tid_slope(self):
        """目前 Test ID 規定的觸發斜率（arbtpl.TID_SLOPE）；自訂 ARB／使用者在這個 Test ID 點過斜率 → None。
        12-10 實機：Test ID 11 應該 ↓（抓 ARB OFF），但開始前讀回示波器的 EITHER（Test ID 3 留下的）被當成使用者設定，
        Test ID 11 一直用 EITHER 觸發在上電 RSTn ↑ → 讀回不再算使用者設定，Test ID 斜率優先"""
        tpl = self.v["arb_tpl"].get() if "arb_tpl" in self.v else ""
        sl = self._T.TID_SLOPE.get(tpl)
        if not sl or getattr(self, "_trig_slope_user_tpl", None) == tpl:
            return None
        return sl

    def _sync_trig_from_tpl(self):
        """斜率跟 Test ID 走（3、4、5 = Either；10 = Rising；11、12、13 = Falling）；自訂 ARB 不改；
        使用者在這個 Test ID 點過斜率則不覆蓋。觸發在 VIN 時，準位也跟 ARB 電壓檢查一次"""
        try:
            self._sync_trig_level()
        except Exception:  # noqa: BLE001
            pass
        if "trig_slope" not in self.v:
            return
        sl = self._tid_slope()
        if sl:
            self.v["trig_slope"].set(sl)

    def _trig_text(self):
        return f"觸發：主 {self.v['trig_src'].get().split()[0]} {self.v['trig_slope'].get()} {self.v['trig_level'].get()} V → Aux Out → 輔 EXT"

    def _names_cur(self):
        """這輪（目前選的 Test ID）的通道名稱：Test ID 13 輔 C4 = PWRDIS（0.117），其他 = rails.NAMES"""
        try:
            return names_for(self.v["arb_tpl"].get())
        except Exception:  # noqa: BLE001
            return {m: list(v) for m, v in NAMES.items()}

    def _legend(self):
        nm = self._names_cur()
        return ("輔：" + "  ".join(f"C{i + 1} {n}" for i, n in enumerate(nm[SLAVE_DEF]))
                + "　｜　主：" + "  ".join(f"C{i + 1} {n}" for i, n in enumerate(nm[MASTER_DEF]))
                + f"　｜　主 {self.v['tdiv'].get()} s/div  Delay {self.v['delay'].get()} s"
                + f"　輔 {self.v['tdiv_s'].get()} s/div  Delay {self.v['delay_s'].get()} s")

    def _read_hv(self, m, dev, puts=None):
        """示波器目前的設定 → UI：V/div／Offset 記在 self.scope_vhold[m]（強制擷取後還原）；主、輔各自的 T/div、Delay，
        主的觸發通道／準位／斜率填進 ③。puts=list → UI 更新先收著（開始擷取前同步讀回用），否則丟給 q_ui"""
        from . import settings as ST
        post = puts.append if puts is not None else (lambda f: self.q_ui.put(("call", f)))
        names = (getattr(self, "_names_now", None) or NAMES).get(m, NAMES[m])   # 0.117：Test ID 13 輔 C4 = PWRDIS（V）
        units = {i + 1: "A" for i, nm in enumerate(names) if nm in UNIT_A}
        rows = [r for r in ST.read_vdiv(dev.q, m, units) if r.get("vdiv")]
        if not hasattr(self, "scope_vhold"):
            self.scope_vhold = {}
        self.scope_vhold[m] = rows
        self._vhold_time = time.strftime("%Y-%m-%d %H:%M:%S")
        post(self._scope_strip_paint)                    # 0.184：示波器通道小卡跟著讀回的 V/div
        post(self.autosave)                              # 12-04：讀回的 H/V 存檔（All in Test tool 吃最後設定）
        msg = "V " + "、".join(f"C{r['ch']} {r['vdiv']:g}/div" for r in rows)
        td = ST._num(dev.q("TIME_DIV?"))
        dl = ST._num(dev.q("TRIG_DELAY?"))
        if td:
            kt, kd = ("tdiv", "delay") if m == self.master_model.get() else ("tdiv_s", "delay_s")

            def put(td=td, dl=dl, kt=kt, kd=kd):
                self.v[kt].set(f"{td:g}")
                if dl is not None:
                    self.v[kd].set(f"{dl:g}")
            post(put)
            msg = f"H {td:g} s/div、Delay {dl if dl is not None else '?'} s；" + msg
        if m == self.master_model.get():
            try:
                sel = str(dev.q("TRIG_SELECT?")).upper()
                mt = re.search(r"\bC(\d)\b", sel)
                if mt:
                    c = int(mt.group(1))
                    lv = ST._num(dev.q(f"C{c}:TRIG_LEVEL?"))
                    sl = ST.slope_q(dev.q, c)

                    def put_t(c=c, lv=lv, sl=sl):
                        src = next((x for x in self._trig_srcs() if x.split()[0] == f"C{c}"), None)
                        if src:
                            self.v["trig_src"].set(src)
                        if lv is not None:
                            self.v["trig_level"].set(f"{lv:g}")
                        if sl in ("POS", "NEG", "EITHER") and self._tid_slope() is None:
                            self.v["trig_slope"].set(sl)          # 12-10：Test ID 有規定斜率 → 不拿示波器讀回蓋掉
                    post(put_t)
                    msg = f"觸發 C{c} {sl} {lv if lv is not None else '?'} V；" + msg
            except Exception:  # noqa: BLE001
                pass
        return True, msg

    def _trig_srcs(self):
        return [f"C{i + 1}  {n}" for i, n in enumerate(NAMES[MASTER_DEF])]

    def _read_back_now(self):
        """▶ 開始前：同步讀回兩台目前設定 → 立刻套進 UI（人工在示波器上調好的才不會被 UI 舊值蓋掉）"""
        puts = []
        for m in (MASTER_DEF, SLAVE_DEF):
            ln = self.links.get(m)
            if ln is None or not getattr(ln, "up", False):
                continue
            try:
                ok, msg = ln.call(lambda d, m=m: self._read_hv(m, d, puts))
                self.log(f"▶ 開始前讀回 {m}：{msg}")
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 開始前讀回 {m} 失敗：{type(e).__name__}: {e}")
        for f in puts:
            try:
                f()
            except Exception:  # noqa: BLE001
                pass

    def read_hv(self):
        """⇩ 讀回兩台：示波器目前 H/V → UI（T/div、Delay、記住各通道 V/div）"""
        for m in (MASTER_DEF, SLAVE_DEF):
            ln = self.links.get(m)
            if ln is None or not ln.up:
                continue

            def job(m=m, ln=ln):
                try:
                    ok, msg = ln.call(lambda d: self._read_hv(m, d))
                except Exception as e:  # noqa: BLE001
                    ok, msg = False, str(e)
                self._bg(m, "讀回 H/V", ok, msg)
            threading.Thread(target=job, daemon=True).start()

    def write_trigger(self):
        """⤒ 套用到兩台：時基＋主觸發＋同步（settings.write_trigger；重連後重新套用）"""
        from . import settings as ST
        try:
            lv = float(self.v["trig_level"].get())
            tbs = {k: {"tdiv": float(self.v[kt].get() or 0) or None, "delay": float(self.v[kd].get() or 0)}
                   for k, kt, kd in (("master", "tdiv", "delay"), ("slave", "tdiv_s", "delay_s"))}
        except ValueError as e:
            self.bg_result(self.master_model.get(), "套用觸發", False, f"數字不對：{e}")
            return
        trig = {"src": self.v["trig_src"].get().split()[0], "level": lv, "slope": self.v["trig_slope"].get(),
                "mode": self.v["trig_mode"].get()}
        for m in (MASTER_DEF, SLAVE_DEF):
            role = "master" if m == self.master_model.get() else "slave"
            cfg = {"role": role, "trig": trig, "timebase": tbs[role]}

            def job(m=m, cfg=cfg):
                try:
                    bad = self.links[m].call(lambda d: [] if d.sim else ST.write_trigger(d.w, d.q, cfg["role"], cfg["trig"],
                                                                                         cfg["timebase"]))
                except Exception as e:  # noqa: BLE001
                    self._bg(m, "套用觸發", False, str(e))
                    return
                self.last_trig[m] = cfg
                self._bg(m, "套用觸發", not bad, "；".join(bad) if bad else "時基 / 觸發 / 主輔同步")
            threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------------ ④ 自動認碟（測試主機 agent NVMe rescan）
    def _nvme_card(self, f):
        """2026-12-02 使用者：「這裡用 w2agent」「OS 自動連線」→ 不再填 SSH 主機／帳密：測試主機由 u2core.pclink
        開程式背景自動連（ETH 優先 → USB 序列，Token 配對；跟 All in Test 同一份設定），Windows 走 w2agent、Linux 走 u2agent。
        0.142（12-16 使用者：「可以把底下電腦控制選單簡化 重開機/關機/PWRSW 都可以留，留這幾次常用的即可」）：
        ④ 只放常用的：啟用自動認碟、測試主機（↻ 立刻 rescan、⏻ 重開主機、⏻ 關機）、繼電器 PWR_SW（💡、卡住 → 自動救）、
        認到才跑、每個 case 完重開主機＋DUT 上電、預期 link；其他收進最下面「▸ 更多」（_host_more_build；預設收起、不佔空間，
        設定照存照用）"""
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="啟用自動認碟（測試主機 NVMe rescan）", variable=self._bv("nvme_on", False),
                        command=self._nvme_toggle).pack(side="left")
        self.nvme_box = ttk.Frame(f)
        # 0.142（12-16 使用者：「碟機資訊上面有顯示了 底下是不用了」）：④ 右邊的碟機資訊框不顯示（最上面 NVMe 認碟橫幅已經有）
        # → 不再分左右（分隔條一起拿掉），設定列佔整個寬度；碟機資訊元件照建、照填（_nvme_last 給 CDM 選碟用），只是不 pack
        nl = ttk.Frame(self.nvme_box)
        nl.pack(fill="x", anchor="w")
        self._nvme_info_build(ttk.Frame(self.nvme_box))   # 不 pack 的容器
        r = ttk.Frame(nl)
        r.pack(fill="x", pady=(4, 0))
        self.host_btn_row = r
        ttk.Label(r, text="測試主機").pack(side="left")
        self.v_host_line = tk.StringVar(self, value="等開機／自動連線中…")
        lbl = ttk.Label(r, textvariable=self.v_host_line, font=(self.fam, 10, "bold"), foreground="#0958d9")
        lbl.pack(side="left", padx=(6, 12))
        self.lb_host_line = lbl
        self.Tip(lbl, self._host_line_tip)                # 0.142：主機列只寫作業系統；agent 版本、連線方式、CPU…放提示
        b = ttk.Button(r, text="↻ 立刻 rescan", style="U.Small.TButton", command=self._nvme_now)
        self.btn_nvme_now = b
        b.pack(side="left")
        self.Tip(b, "Windows（w2agent）：@rescan（pnputil /scan-devices）→ nvme list ＋ @nvme_link；"
                    "Linux（u2agent）：echo 1 > /sys/bus/pci/rescan → nvme list ＋ lspci link。結果在最上面「NVMe 認碟」橫幅")
        b3 = ttk.Button(r, text="⏻ 重開主機…", style="U.Small.TButton", command=self._host_reboot_now)
        b3.pack(side="left", padx=(6, 0))
        self.btn_host_reboot = b3
        self.Tip(b3, "OS 關機 → PWR_SW 短按開機（主機沒連著 → PWR_SW 長按強制關機）；PS_ON 不動。"
                     "DUT 的 VIN 不動。主機回來後會自動 rescan")
        b4 = ttk.Button(r, text="⏻ 關機…", style="U.Small.TButton", command=self._host_shutdown_now)
        b4.pack(side="left", padx=(6, 0))
        self.btn_host_off = b4
        self.Tip(b4, "只關機不開機（0.123，12-11 使用者「再加一個關機」）：主機連著 → OS 正常關機；"
                     "沒連著 → PWR_SW 長按強制關機（程式知道主機已經關著就不按）。DUT 的 VIN 不動。"
                     "要開機 → 💡 PWR_SW（主機關著時是短按）或「⏻ 重開主機…」")
        # 12-09 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」「黑 PS_ON、白 PWR_SW」→ 預設 PWR_SW CH2 NO；可改＋點一下測試
        # 0.115（12-10 使用者：「pson 就不控制」）：只留 PWR_SW；PS_ON 那顆程式完全不動（建議 PS_ON# 接回直通）
        # 0.142（12-16 使用者：「PSON 會用 ch1；PWRSW 會用 ch4」）：4 路板 → 預設 PWR_SW CH4；PS_ON# 那一路（All in Test 設定，
        #   預設 CH1）不放進選單、旁邊標出來（選到會讓主機整台斷電）
        rw = ttk.Frame(nl)
        rw.pack(fill="x", pady=(4, 0))
        self.relay_row = rw
        pson = self._pson_ch()
        chs = tuple(c for c in ("1", "2", "3", "4") if c != str(pson))
        ttk.Label(rw, text="繼電器 PWR_SW").pack(side="left")
        cbsw = ttk.Combobox(rw, textvariable=self._sv("rl_sw_ch", PWRSW_CH_DEF), values=("無",) + chs, state="readonly", width=4)
        cbsw.pack(side="left", padx=2)
        self.cb_pwrsw_ch = cbsw
        self.Tip(cbsw, f"4 路 USB 繼電器板（12-16）：CH{PWRSW_CH_DEF} = PWR_SW（COM–NO，這裡）、CH{pson} = ATX PS_ON#（COM–NC；"
                       f"PS_ON# 只用在 SPOR（12-17 使用者），本工具不切，不能選；其他 Test ID 開關機都用 PWR_SW）")
        ttk.Combobox(rw, textvariable=self._sv("rl_sw_wr", PWRSW_WR_DEF), values=("NO", "NC"), state="readonly", width=4).pack(side="left")
        bsw = ttk.Button(rw, text="💡 PWR_SW", style="U.Small.TButton", command=lambda: self._relay_blink("sw"))
        bsw.pack(side="left", padx=(8, 0))
        self.btn_pwrsw = bsw
        self.Tip(bsw, "點一下：確認 PWR_SW 接哪顆繼電器：選好的 CH 按住 5 s 再放開，看繼電器板的燈／聽喀一聲、看主機反應"
                      "（主機開著 → 5 秒多後關機；關著 → 開機）。擷取中不能點（主機沒連回時會叫出「測試主機沒連回」視窗）")
        csw = ttk.Checkbutton(rw, text="卡住 → 自動救", variable=self._bv("rl_sw_auto", True))
        csw.pack(side="left", padx=(10, 0))
        lps = ttk.Label(rw, text=f"（CH{pson} = PS_ON# COM–NC，只給 SPOR）", style="U.Muted.TLabel")
        lps.pack(side="left", padx=(10, 0))
        self.lb_pson_ch = lps
        self.Tip(csw, f"開主機沒連回（主機卡在 BIOS）→ DUT 先斷電、PWR_SW 長按 {HP_LONG_S():g} s 強制關機、"
                      f"等 5 s、短按開機、等連回（最多 {HP_BOOT_S():g} s：強制關機後 BIOS 會重做記憶體 training），最多 2 次；"
                      "救回自動繼續，救不回才跳提示等人。PWR_SW CH = 無 → 不自動救")
        # 0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）：
        #   繼電器一路切輔 6104B C4 量的訊號：COM = C4 探棒、NC = VSTR、NO = PWRDIS IO；Test ID 13 自動吸合，其他放開
        rc = ttk.Frame(nl)
        rc.pack(fill="x", pady=(4, 0))
        self.relay_c4_row = rc
        ttk.Label(rc, text="繼電器 C4 訊號").pack(side="left")
        cbc = ttk.Combobox(rc, textvariable=self._sv("rl_c4_ch", C4_RELAY_CH_DEF), values=("無",) + chs, state="readonly", width=4)
        cbc.pack(side="left", padx=2)
        self.cb_c4_ch = cbc
        self.v["rl_c4_ch"].trace_add("write", lambda *_: self.after_idle(self._c4_ch_changed))
        self.Tip(cbc, f"4 路 USB 繼電器板 CH{C4_RELAY_CH_DEF}：COM 接輔 6104B C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO。\n"
                      "跑 Test ID 13 時程式自動吸合（C4 量 PWRDIS），跑完放開；其他 Test ID 開始時放開（C4 量 VSTR）。"
                      "繼電器板沒電 = VSTR。\n選「無」= 沒接這一路，Test ID 13 要人工把 C4 探棒改勾 PWRDIS。"
                      "不能跟 PWR_SW、PS_ON#、Test ID 7 的 AC ripple board 同一路")
        bc4 = ttk.Button(rc, text="💡 C4 切換", style="U.Small.TButton", command=self._c4_blink)
        bc4.pack(side="left", padx=(8, 0))
        self.btn_c4_relay = bc4
        self.Tip(bc4, f"點一下：這一路吸合 {C4_BLINK_S:g} s 再放開，確認接線——吸合時示波器輔 C4 應該看到 PWRDIS（0／3.3 V），"
                      "放開回到 VSTR（約 31 V）。不會動到測試主機。擷取中不能點")
        lc4 = ttk.Label(rc, text="（COM = 6104B C4 探棒、NC = VSTR、NO = PWRDIS；Test ID 13 自動吸合，其他放開）", style="U.Muted.TLabel")
        lc4.pack(side="left", padx=(10, 0))
        self.lb_c4_relay = lc4
        rg = ttk.Frame(nl)
        rg.pack(fill="x", pady=(4, 0))
        cg = ttk.Checkbutton(rg, text="開始前、每個 case 後都要認到 NVMe 才跑", variable=self._bv("nvme_gate", True))
        cg.pack(side="left")
        self.Tip(cg, "按 ⚡ ARB＋擷取 後先 rescan，認到才跑第一個 case（認不到 → 不開始，N6705 不動）；"
                     "每個 case 跑完：沒認到（掉盤／降速…）就一直 rescan，認到才跑下一個 case；"
                     "超過「最多等」還認不到 → 看右邊的選項：繼續下一個 case（記 FAIL）或停止（波形保留、N6705 輸出不關，留現場）")
        ttk.Label(rg, text="　最多等").pack(side="left")
        ttk.Entry(rg, textvariable=self._sv("nvme_gate_s", "120"), width=5).pack(side="left", padx=2)
        ttk.Label(rg, text="s，認不到 →").pack(side="left")
        cf = ttk.Combobox(rg, textvariable=self._sv("nvme_gate_fail", GATE_FAIL[0]), values=GATE_FAIL, state="readonly", width=16)
        cf.pack(side="left", padx=2)
        self.Tip(cf, "ramp 太慢 DUT 可能就認不到 NVMe：選「記 FAIL、繼續」可以一次跑完所有 case 找出界線；"
                     "「停止（留現場）」= 第一個認不到的 case 就停，N6705 輸出不關")
        re_ = ttk.Frame(nl)
        re_.pack(fill="x", pady=(4, 0))
        cre = ttk.Checkbutton(re_, text="每個 case 完 → 重開主機再跑下一個 ARB", variable=self._bv("nvme_reboot_each", True))
        cre.pack(side="left")
        self.Tip(cre, "2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 VBUS 存在 1 V 問題」。"
                      "Host 開著時 PERST#／CLKREQ#／PEWAKE# 經 DUT 端 pull-up 反灌 VBUS 約 1 V，DUT 沒真的斷電。"
                      "勾選：每個 case 結束（最後一個除外）→ OS 關機、主機關著時 DUT VIN 放電到 0 V → PWR_SW 開機連回 → 下一個 ARB")
        ttk.Label(re_, text="　DUT 上電").pack(side="left", padx=(10, 0))
        cdo = ttk.Combobox(re_, textvariable=self._sv("nvme_dut_on_v2", DUT_ON[1]), values=DUT_ON, state="readonly", width=16)
        cdo.pack(side="left", padx=4)
        self.Tip(cdo, "M.2 槽不支援熱插拔：每個 case 都是 OS 關機（主機關著）→ DUT 放電到 0 V → …\n"
                      "・主機關著時上電（原本的做法）：主機還關著就 ARB 上這個 case 的電壓、擷取存檔 → DUT 先回 0 V →"
                      " PWR_SW 按下開機那一刻 DUT 才回到這個 case 的電壓 → 認碟（12-10 起：主機 S5 時不放有電的 DUT）\n"
                      "・主機開機瞬間上電：主機關著時 DUT 只放電、示波器 arm 好；PWR_SW 一按開機馬上 ARB 上電＋擷取。"
                      "主機斷電時不會遇到有電的 DUT（避免 DUT 經 PERST#／CLKREQ#／SMBus pull-up 倒灌已斷電的主機）；"
                      "主機到 BIOS PCIe link training 還要好幾秒，DUT 趕得上被認到。波形裡會有主機開機的動作")
        r2 = ttk.Frame(nl)
        r2.pack(fill="x", pady=(4, 0))
        ttk.Label(r2, text="預期 link").pack(side="left")
        cb = ttk.Combobox(r2, textvariable=self._sv("nvme_expect", "Gen5 x4"), width=10,
                          values=["", "Gen5 x4", "Gen4 x4", "Gen3 x4", "Gen4 x2", "Gen3 x2"])
        cb.pack(side="left", padx=4)
        self.Tip(cb, "預設 Gen5 x4（12-04 使用者：正常要 Gen5 4 lane），低於就判降速 / 降寬 FAIL；"
                      "空白 = 以第一次認盤 OK 的 link 當基準")
        self.v_nvme_hint = tk.StringVar(self, value="")
        lb_h = ttk.Label(nl, textvariable=self.v_nvme_hint, style="U.Muted.TLabel", justify="left")
        lb_h.pack(anchor="w", fill="x", pady=(4, 0))
        TF.autowrap(lb_h, pad=8)                          # 0.117：說明文字會換（連線中／自動判定），放不下就換行，不切字
        # 預設關閉：不 pack nvme_box（收合不留空白）
        self._host_more_build(f)

    HOST_MORE_WHAT = "測試主機 OS 切換、Windows 更新、CDM、配對／帳密、認碟參數"

    def _host_more_build(self, f):
        """0.142 ④ 最下面「▸ 更多」：不常用的收在這裡，預設收起（整塊 pack_forget，不留空白）；設定照存照用。
          測試主機 OS（u2core.osswitch：下次開機 Linux／Win11、切換並重開、Win11 狀態…）＋ Windows 更新…、CDM 測試…、
          配對／帳密…、ARB／上電後自動 rescan 判定＋等／逾時／重試／列舉等、認不到 → 重開主機再認、重開方式說明、
          掉盤時停止、rescan 前先 remove"""
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(6, 0))
        self.host_more_bar = bar
        bm = ttk.Button(bar, style="U.Small.TButton", command=self._host_more_toggle)
        bm.pack(side="left")
        self.btn_host_more = bm
        self.Tip(bm, "不常用的測試主機設定收在這裡（設定照存、照用，只是不顯示）：\n"
                     "・測試主機 OS：下次開機 Linux／Win11、設為預設 OS、切換並重開、Win11 狀態…、Windows 更新…\n"
                     "・CDM 測試…（CrystalDiskMark 同條件）\n"
                     "・配對／帳密…（第一次連測試主機才要）\n"
                     "・認碟參數（自動 rescan 判定、等／逾時／重試／列舉等）、認不到 → 重開主機再認、掉盤時停止、rescan 前先 remove")
        box = ttk.Frame(f)
        self.host_more_box = box
        self._os_row_build(box)                           # 2026-12-05：測試主機 OS 切換（All in Test 同一個元件）＋ CDM
        rp = ttk.Frame(box)
        rp.pack(fill="x", pady=(6, 0))
        ttk.Label(rp, text="測試主機連線", style="U.Muted.TLabel").pack(side="left")
        b2 = ttk.Button(rp, text="配對／帳密…", style="U.Small.TButton", command=self._host_pair)
        b2.pack(side="left", padx=(6, 0))
        self.btn_host_pair = b2
        self.Tip(b2, "測試主機還沒有 Token 時配對一次（Win11：免密碼配對或系統管理員帳密；Linux：SSH 帳密讀 Token）。"
                     "配對結果存在 All in Test 共用設定，兩邊程式共用")
        nl = box                                          # 下面幾列原本在 ④ 主區，0.142 搬來「更多」（內容不變）
        r1 = ttk.Frame(nl)
        r1.pack(fill="x", pady=(6, 0))
        self.cb_nvme_auto = ttk.Checkbutton(r1, text="ARB／上電擷取後自動 rescan 判定", variable=self._bv("nvme_auto", True),
                                            command=self._nvme_auto_changed)
        self.cb_nvme_auto.pack(side="left")
        for lab, key, d, w, unit in (("　等", "nvme_settle", "3", 4, "s"), ("　逾時", "nvme_timeout", "15", 4, "s"),
                                     ("　重試", "nvme_retries", "2", 3, "次"), ("　列舉等", "nvme_wait", "2", 4, "s")):
            ttk.Label(r1, text=lab).pack(side="left")
            ttk.Entry(r1, textvariable=self._sv(key, d), width=w).pack(side="left", padx=2)
            ttk.Label(r1, text=unit).pack(side="left")
        rr = ttk.Frame(nl)
        rr.pack(fill="x", pady=(4, 0))
        crb = ttk.Checkbutton(rr, text="認不到 → 重開主機再認", variable=self._bv("nvme_reboot", True))
        crb.pack(side="left")
        self.Tip(crb, "2026-12-04 實機：主機重開後第一次斷電再上電認得回來，第二次 rescan 就救不回來。"
                      "勾選：開始前認不到 → 重開主機再認；case 後超過「最多等」還認不到（且選「記 FAIL、繼續」）"
                      "→ 這個 case 記 FAIL，重開主機讓下一個 case 從乾淨狀態開始")
        rw2 = ttk.Frame(nl)
        rw2.pack(fill="x", pady=(2, 0))
        self.reboot_how_row = rw2
        lbh = ttk.Label(rw2, text=f"重開主機：{REBOOT_TXT}（PS_ON 不控制）")
        lbh.pack(side="left")
        self.Tip(lbh, "每個 case：先叫 OS 正常關機、等關好，DUT 放電／ARB 後 PWR_SW 短按開機，跟人手按電源鍵一樣；"
                      "OS 關不掉 → PWR_SW 長按強制關機。\n"
                      "0.115 起 PS_ON 繼電器完全不動（12-10：繼電器板會自己亂切，PS_ON 串在 PSU 線上會讓主機整台斷電）；"
                      "PWR_SW CH =「無」→ 不能自動重開主機")
        rd = ttk.Frame(nl)
        rd.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(rd, text="掉盤時停止", variable=self._bv("nvme_stop_drop", False)).pack(side="left")
        c2 = ttk.Checkbutton(rd, text="rescan 前先 remove", variable=self._bv("nvme_remove", False))
        c2.pack(side="left", padx=(14, 0))
        self.Tip(c2, "rescan 前先 remove 舊裝置（較抓得到掉盤）；系統碟／使用中的 NVMe 不會移除（w2agent 會擋）")
        self._host_more_show(False)

    def _host_more_toggle(self):
        self._host_more_show(not getattr(self, "_host_more_open", False))

    def _host_more_show(self, on):
        """「▸ 更多」展開／收起：收起時整塊 pack_forget（收合不留空白）"""
        self._host_more_open = bool(on)
        box, bar = getattr(self, "host_more_box", None), getattr(self, "host_more_bar", None)
        if box is None or bar is None:
            return
        if on:
            box.pack(fill="x", after=bar)
        else:
            box.pack_forget()
        self.btn_host_more.configure(text=("▾ 收起" if on else "▸ 更多") + f"（{self.HOST_MORE_WHAT}）")

    def _os_row_build(self, f):
        """2026-12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「Linux Windows 切換設定」
        → 測試主機雙系統（同一顆開機碟 Linux＋Win11）切換：直接用 All in Test 的 u2core.osswitch.row
        （目前 OS、下次開機 Linux／Win11、設為預設 OS、切換並重開、Win11 狀態…），跟 All in Test 同一份元件、同一個 pclink。
        擷取中不能切；切換中不能開始擷取。不管有沒有啟用自動認碟都看得到。
        0.142：放在 ④ 最下面「▸ 更多」裡（預設收起）。"""
        self.os_row = None
        try:
            from u2core import osswitch, pclink
            L = self.pclink if self.pclink is not None else pclink.get(self)
            busy = lambda: bool(self.cap is not None and self.cap.running)   # noqa: E731
            S = _HostS(L.S, busy, tk.BooleanVar(self, value=bool(self.demo)))
            box = ttk.Frame(f)
            box.pack(fill="x", pady=(6, 2))
            self.os_row = osswitch.row(box, S)
            self.os_row.pack(fill="x")
            # 12-05 使用者：「然後把 Windows 更新也加入」→ 跟 All in Test「Windows 效能工具 → Windows Update」同一個面板
            bwu = ttk.Button(self.os_row.btn_col, text="Windows 更新…", width=14, command=self._win_update_open)
            bwu.pack(side="left", padx=(6, 0))
            self.btn_winupd = bwu
            # 12-06 使用者：「多一個 CDM 選單測試（Linux/Windows）」
            crow = ttk.Frame(box)                          # 自己一列（不加寬 ④ 卡，右邊波形／設計圖不被擠窄）
            crow.pack(fill="x", pady=(4, 0))
            ttk.Label(crow, text="效能測試", style="U.Muted.TLabel").pack(side="left")
            bcd = ttk.Button(crow, text="CDM 測試…", width=11, command=self._cdm_open)
            bcd.pack(side="left", padx=(6, 0))
            ttk.Label(crow, text="CrystalDiskMark 同條件：Win11 實跑 DiskSpd、Linux 實跑 fio（含碟機資訊）",
                      style="U.Muted.TLabel").pack(side="left", padx=(8, 0))
            self.btn_cdm = bcd
            self.Tip(bcd, "CrystalDiskMark 同條件測試（SEQ1M Q8T1／SEQ1M Q1T1／RND4K Q32T16／RND4K Q1T1，讀＋寫）。\n"
                          "UI 都叫 CDM，實際執行的工具依測試主機 OS：\n"
                          "・Win11 → w2agent 跑 DiskSpd（CrystalDiskMark 底層也是 DiskSpd，跟 All in Test 同一個 @cdm）\n"
                          "・Linux → CDM 沒有 Linux 版，改由 u2agent 直接呼叫 fio，照 CDM 測項／條件跑（同 KDiskMark 做法）；\n"
                          "  測試主機要裝 fio、sudo 免密碼。兩邊數字可比，但工具／驅動不同，差幾 % 屬正常。\n"
                          "寫入會蓋掉測試碟資料；擷取中不能開")
            self.Tip(bwu, "Win11 測試主機的 Windows Update（All in Test 同一個面板）：\n"
                          "① 開始轉送（測試主機不能上網時，經中控 PC 連 Microsoft 更新網域）→ ② 檢查更新 → ③ 安裝勾選的 → 需要時重新開機。\n"
                          "只給 Win11（w2agent，乙太網連線）；擷取中不能開")
            self._os_btn_tick()
            self.Tip(self.os_row.cur_label, "目前連著的測試主機 OS（w2agent = Win11、u2agent = Linux）；"
                                            "切換後同一個 IP、Token 依 OS 自動換，④ 認碟跟著新 OS 走")
        except Exception as e:  # noqa: BLE001
            ttk.Label(f, text=f"⚠ 測試主機 OS 切換載入失敗（u2core.osswitch）：{e}", style="U.Muted.TLabel").pack(anchor="w")

    def _os_btn_tick(self):
        """Windows 更新鈕：只有連著 Win11（w2agent）、沒有擷取、沒在切 OS 時能按"""
        b = getattr(self, "btn_winupd", None)
        if b is None:
            return
        try:
            from u2core import osswitch
            ok = (not self.demo and osswitch.current_os(self.pclink) == "windows"
                  and not (self.cap is not None and self.cap.running) and not self._os_switching())
            b.state(["!disabled"] if ok else ["disabled"])
            self.after(1500, self._os_btn_tick)
        except tk.TclError:
            pass
        except Exception:  # noqa: BLE001
            self.after(1500, self._os_btn_tick)

    # ---------------------------------------------------------------- CDM 測試（12-06）
    def _cdm_devs(self):
        rows = (getattr(self, "_nvme_last", None) or ([], None, None))[0] or []
        return [str(r.get("dev")) for r in rows if str(r.get("dev") or "").startswith("/dev/nvme")]

    def _cdm_open(self):
        """CDM 測試視窗：設定（測試碟／設定組／讀寫／大小／次數／秒數／間隔）＋ All／單項按鈕 ＋ 讀寫結果格子 ＋ 記錄"""
        from . import cdm as CD
        w = getattr(self, "_cdm_win", None)
        if w is not None:
            try:
                w.deiconify()
                w.lift()
                return
            except tk.TclError:
                self._cdm_win = None
        if self.cap is not None and self.cap.running:
            self.v_status.set("✗ 擷取中不能跑 CDM")
            return
        w = tk.Toplevel(self)
        w.title("CDM 測試（CrystalDiskMark 同條件 · 測試主機 Linux／Win11）")
        w.geometry("1000x720")
        w.minsize(940, 660)
        self._cdm_win = w
        st = self._cdm = {"run": False, "stop": None, "rows": [], "cells": {}, "btns": []}
        v = {k: tk.StringVar(w, value=CD.DEFAULTS.get(k, "")) for k in CD.DEFAULTS}
        devs = self._cdm_devs()
        v["dev"] = tk.StringVar(w, value=devs[0] if devs else "")
        v["os"] = tk.StringVar(w, value="")
        st["v"] = v
        top = ttk.Frame(w, padding=(10, 8, 10, 0))
        top.pack(fill="x")
        ttk.Label(top, textvariable=v["os"], style="U.Muted.TLabel").pack(anchor="w")
        cfg = ttk.Frame(top)
        cfg.pack(fill="x", pady=(4, 0))
        prof_lbl = {CD.PROFILE_ZH[k]: k for k in CD.PROFILES}
        mode_lbl = {CD.MODES[k]: k for k in CD.MODES}
        vp = tk.StringVar(w, value=CD.PROFILE_ZH[v["profile"].get()])
        vm = tk.StringVar(w, value=CD.MODES[v["mode"].get()])
        fields = [("測試碟", ttk.Combobox(cfg, textvariable=v["dev"], values=devs, width=14)),
                  ("設定組", ttk.Combobox(cfg, textvariable=vp, values=list(prof_lbl), width=9, state="readonly")),
                  ("讀寫", ttk.Combobox(cfg, textvariable=vm, values=list(mode_lbl), width=6, state="readonly")),
                  ("測試大小", ttk.Combobox(cfg, textvariable=v["size"], values=CD.SIZES, width=6, state="readonly")),
                  ("次數", ttk.Spinbox(cfg, textvariable=v["runs"], from_=1, to=9, width=3)),
                  ("每次秒數", ttk.Spinbox(cfg, textvariable=v["dur"], from_=1, to=60, width=3)),
                  ("間隔秒", ttk.Spinbox(cfg, textvariable=v["interval"], from_=0, to=60, width=3))]
        for i, (t, wd) in enumerate(fields):
            ttk.Label(cfg, text=t).grid(row=0, column=2 * i, sticky="w", padx=(0 if i == 0 else 10, 3))
            wd.grid(row=0, column=2 * i + 1, sticky="w")
        st["inputs"] = [wd for _t, wd in fields]
        vp.trace_add("write", lambda *_: (v["profile"].set(prof_lbl.get(vp.get(), "default")), self._cdm_grid()))
        vm.trace_add("write", lambda *_: v["mode"].set(mode_lbl.get(vm.get(), "both")))
        bar = ttk.Frame(w, padding=(10, 6, 10, 0))
        bar.pack(fill="x")
        st["all"] = ttk.Button(bar, text="▶ All", width=10, style="Start.TButton", command=lambda: self._cdm_run(None))
        st["all"].pack(side="left")
        ttk.Button(bar, text="存 CSV", width=8, command=self._cdm_save).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="複製文字", width=8, command=self._cdm_copy).pack(side="left", padx=(6, 0))
        st["msg"] = tk.StringVar(w, value="")
        ttk.Label(bar, textvariable=st["msg"]).pack(side="left", padx=(12, 0))
        logbox = tk.Text(w, height=5, wrap="word", font=("Consolas", 9))
        logbox.pack(side="bottom", fill="x", padx=10, pady=(4, 8))        # 記錄先排最下面（不被 expand 的格子擠成 0 高）
        st["log"] = logbox
        ttk.Label(w, text="※ 寫入測試直接寫裸碟，會蓋掉資料（Linux 端有分割區／掛載點的碟不寫）。MB/s = 10^6 bytes/s，"
                          "每項取 N 次中最好的一次。", style="U.Muted.TLabel").pack(side="bottom", anchor="w", padx=10)
        ttk.Label(w, text="※ UI 叫 CDM，實際工具依 OS：Win11 = DiskSpd（CDM 同引擎）；Linux = fio（CDM 沒有 Linux 版，照 CDM 測項／條件跑，"
                          "需裝 fio、sudo 免密碼）。兩邊數字可比，差幾 % 屬正常。", style="U.Muted.TLabel").pack(
            side="bottom", anchor="w", padx=10)
        # 12-06 使用者：「效能表單要有碟機資訊」→ 測試碟的型號／序號／韌體／容量／Link／BDF（④ 認碟結果）＋測試主機 OS
        info = tk.Frame(w, bg="#FFFFFF", highlightthickness=1, highlightbackground="#D0D7DE")
        info.pack(fill="x", padx=10, pady=(8, 0))
        tk.Label(info, text="碟機資訊", font=(self.fam, 10, "bold"), fg="#0077B3", bg="#FFFFFF").pack(anchor="w", padx=8)
        st["info"] = tk.Frame(info, bg="#FFFFFF")
        st["info"].pack(fill="x", padx=8, pady=(0, 4))
        st["info_key"] = None
        v["dev"].trace_add("write", lambda *_: self._cdm_info())
        st["grid"] = ttk.Frame(w, padding=(10, 8, 10, 0))
        st["grid"].pack(fill="both", expand=True)
        self._cdm_grid()
        self._cdm_info()

        def close():
            if st["stop"] is not None:
                st["stop"].set()
            self._cdm_win = None
            w.destroy()
        w.protocol("WM_DELETE_WINDOW", close)
        self._cdm_close = close
        self._cdm_os_tick()

    def _cdm_os_tick(self):
        """視窗上方：目前測試主機 OS 與走哪個工具；測試碟清單跟著 ④ 認碟更新；按鈕可不可按"""
        st, w = getattr(self, "_cdm", None), getattr(self, "_cdm_win", None)
        if st is None or w is None:
            return
        try:
            from u2core import osswitch
            os_ = "demo" if self.demo else osswitch.current_os(self.pclink)
        except Exception:  # noqa: BLE001
            os_ = ""
        txt = {"windows": "測試主機：Win11（w2agent）→ 實際執行 DiskSpd（CrystalDiskMark 底層同一個引擎；跟 All in Test 同一個 @cdm）",
               "linux": "測試主機：Linux（u2agent）→ 實際執行 fio（CDM 沒有 Linux 版；照 CDM 測項／條件跑，O_DIRECT、libaio）",
               "demo": "示範模式：模擬結果（不碰測試主機）"}.get(os_, "⚠ 測試主機沒有連線（④ 等 w2agent／u2agent 連上）")
        try:
            st["v"]["os"].set(txt)
            st["os"] = os_
            w.title({"windows": "CDM 測試（Win11 · DiskSpd）", "linux": "CDM 同條件測試（Linux · fio）"}.get(
                os_, "CDM 測試（CrystalDiskMark 同條件 · 測試主機 Linux／Win11）"))
            devs = self._cdm_devs()
            st["inputs"][0].configure(values=devs)
            if devs and not st["v"]["dev"].get():
                st["v"]["dev"].set(devs[0])
            self._cdm_info()
            ok = os_ in ("windows", "linux", "demo") and not (self.cap is not None and self.cap.running)
            if not st["run"]:
                for b in [st["all"]] + st["btns"]:
                    b.state(["!disabled"] if ok else ["disabled"])
            self.after(1500, self._cdm_os_tick)
        except tk.TclError:
            pass

    def _cdm_drive(self, dev):
        """④ 認碟結果裡這顆碟的資訊 → [(欄名, 值)]（加測試主機 OS）"""
        from . import nvmehost as NH
        rows = (getattr(self, "_nvme_last", None) or ([], None, None))[0] or []
        d = next((r for r in rows if isinstance(r, dict) and str(r.get("dev") or "") == dev), None)
        kv = [x for x in (NH.info_rows([d], None) or [[]])[0] if x[0] != "裝置"] if d else []
        osr = dict(NH.os_rows(getattr(self, "_host_os", None)) or [])
        for k in ("作業系統", "主機名稱"):
            if osr.get(k):
                kv.append((k, osr[k]))
        return kv

    def _cdm_info(self):
        st = getattr(self, "_cdm", None)
        if st is None:
            return
        dev = st["v"]["dev"].get().strip()
        kv = self._cdm_drive(dev)
        key = (dev, tuple(kv))
        if key == st.get("info_key"):
            return
        st["info_key"] = key
        f = st["info"]
        for c in f.winfo_children():
            c.destroy()
        if not any(k == "型號" for k, _v in kv):
            tk.Label(f, text=f"{dev or '（沒選測試碟）'}：沒有碟機資訊 — 先在 ④ 按「認碟」", font=(self.fam, 9), fg="#9A6700",
                     bg="#FFFFFF").grid(row=0, column=0, sticky="w")
        for i, (k, val) in enumerate(kv):
            r, c = divmod(i, 3)
            tk.Label(f, text=k, font=(self.fam, 9), fg="#57606A", bg="#FFFFFF").grid(row=1 + r, column=2 * c, sticky="w",
                                                                                      padx=(0 if c == 0 else 14, 6))
            tk.Label(f, text=val, font=("Consolas", 10), fg="#24292f", bg="#FFFFFF").grid(row=1 + r, column=2 * c + 1,
                                                                                          sticky="w")

    def _cdm_grid(self):
        """結果格子：一列一個測項（按鈕＝只跑這項）＋ 讀／寫各一格（大數字 MB/s，下面 IOPS／延遲）"""
        from . import cdm as CD
        st = self._cdm
        g = st["grid"]
        for c in g.winfo_children():
            c.destroy()
        st["cells"], st["btns"] = {}, []
        big = (self.fam, 16, "bold")
        for j, t in enumerate(("讀 Read (MB/s)", "寫 Write (MB/s)")):
            ttk.Label(g, text=t, font=(self.fam, 10, "bold")).grid(row=0, column=1 + j, sticky="e", padx=12)
        for i, (name, *_x) in enumerate(CD.PROFILES[st["v"]["profile"].get()]):
            b = ttk.Button(g, text=name, width=15, command=lambda i=i: self._cdm_run([i]))
            b.grid(row=1 + i, column=0, sticky="nsw", pady=3)
            st["btns"].append(b)
            for j, m in enumerate(("read", "write")):
                cell = tk.Frame(g, bg="#F3F8FC", highlightthickness=1, highlightbackground="#9EC5E8")
                cell.grid(row=1 + i, column=1 + j, sticky="nsew", padx=12, pady=3)
                vb, vs = tk.StringVar(g, value="—"), tk.StringVar(g, value="")
                tk.Label(cell, textvariable=vb, font=big, fg="#0B5394", bg="#F3F8FC", anchor="e").pack(fill="x", padx=8)
                tk.Label(cell, textvariable=vs, font=(self.fam, 8), fg="#57606A", bg="#F3F8FC", anchor="e").pack(
                    fill="x", padx=8)
                st["cells"][(name, m)] = (vb, vs, cell)
        g.columnconfigure(1, weight=1)
        g.columnconfigure(2, weight=1)

    def _cdm_put(self, best, k=None, n=None):
        from . import cdm as CD
        c = self._cdm["cells"].get((best["test"], best["mode"]))
        if c is None:
            return
        c[0].set(CD.fmt(best["mbps"]))
        c[1].set(f"{CD.fmt(best['iops'], 'IOPS')} IOPS · {CD.fmt(best['lat_us'])} µs" + (f"　（{k}/{n}）" if k else ""))

    def _cdm_say(self, t):
        st = getattr(self, "_cdm", None)
        try:
            st["log"].insert("end", f"{time.strftime('%H:%M:%S')}  {t}\n")
            st["log"].see("end")
        except (tk.TclError, TypeError):
            pass
        self.log(f"CDM：{t}")

    def _cdm_run(self, tests):
        """▶ All（tests=None）或單一測項；再按一次 = 停止"""
        from . import cdm as CD
        from . import nvmehost as NH
        st = self._cdm
        if st["run"]:
            st["stop"].set()
            st["msg"].set("停止中…（等這一項跑完）")
            return
        v = st["v"]
        o = dict(dev=v["dev"].get().strip(), profile=v["profile"].get(), mode=v["mode"].get(), size=v["size"].get(),
                 runs=v["runs"].get(), dur=v["dur"].get(), interval=v["interval"].get())
        try:
            CD.check_opts(**o)
        except CD.CdmError as e:
            st["msg"].set(f"✗ {e}")
            return
        if o["mode"] != "read":
            from tkinter import messagebox
            if not messagebox.askyesno("CDM 寫入測試", f"寫入測試會直接寫 {o['dev']}（裸碟），碟上的資料會被蓋掉。\n確定要跑？",
                                       parent=self._cdm_win):
                return
        if tests is None:
            for vb, vs, _c in st["cells"].values():
                vb.set("—")
                vs.set("")
        st.update(run=True, stop=threading.Event(), rows=[], meta=None)
        st["all"].configure(text="■ 停止")
        for b in st["btns"]:
            b.state(["disabled"])
        for wd in st["inputs"]:
            wd.state(["disabled"])
        st["msg"].set("執行中…")
        L, demo, stop = self.pclink, self.demo, st["stop"]
        t0 = _dt.datetime.now()
        drive = self._cdm_drive(o["dev"])

        def ui(fn, *a):                                   # 背景 → 主執行緒（走 q_ui，不在背景呼叫 Tk）
            self.q_ui.put(("call", lambda: fn(*a)))

        def job():
            err, rows, host, got = None, [], None, {}
            try:
                host = NH.SimHost() if demo else NH.agent_host(L)
                rows = CD.run(host, tests=tests, stop=stop, log=lambda t: ui(self._cdm_say, t), info=got,
                              on_step=lambda t, m, k, n, r, b: ui(self._cdm_put, b, k, n), **o)
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {e}" if not isinstance(e, (CD.CdmError, NH.NvmeError)) else str(e)
            osn = "示範" if demo else ("Win11（w2agent，實際工具 DiskSpd）" if getattr(host, "is_windows", False)
                                       else "Linux（u2agent，實際工具 fio；CDM 沒有 Linux 版）")
            meta = {"時間": t0.strftime("%Y-%m-%d %H:%M:%S"), "測試主機": osn, "測試碟": o["dev"],
                    "設定組": CD.PROFILE_ZH[o["profile"]], "讀寫": CD.MODES[o["mode"]], "測試大小": o["size"],
                    "次數": o["runs"], "每次秒數": o["dur"], "間隔秒": o["interval"]}
            meta.update({k: v_ for k, v_ in drive})          # 碟機資訊（型號／序號／韌體／容量／Link／BDF／OS）
            for k, v_ in got.items():                          # ④ 沒認碟時用 w2agent @CDM_RESULT 的型號／序號／韌體
                meta.setdefault(k, v_)
            ui(self._cdm_done, rows, meta, err, stop.is_set())
        threading.Thread(target=job, daemon=True).start()

    def _cdm_done(self, rows, meta, err, stopped):
        from . import cdm as CD
        st = getattr(self, "_cdm", None)
        if st is None:
            return
        st.update(run=False, stop=None)
        try:
            st["all"].configure(text="▶ All")
            for wd in st["inputs"]:
                wd.state(["!disabled"])
            for b in st["btns"]:
                b.state(["!disabled"])
        except tk.TclError:
            return
        if rows:
            done = {(r["test"], r["mode"]) for r in rows}
            st["rows"] = [r for r in st["rows"] if (r["test"], r["mode"]) not in done] + rows
            st["meta"] = meta
            for r in rows:
                self._cdm_put(r)
        if err:
            st["msg"].set(f"✗ {err}")
            self._cdm_say(f"✗ {err}")
        else:
            st["msg"].set(("■ 已停止" if stopped else "✓ 完成") + f"（{len(rows)} 項）")
            self._cdm_say(("■ 已停止 " if stopped else "✓ 完成 ") + "；".join(
                f"{r['test']} {'讀' if r['mode'] == 'read' else '寫'} {CD.fmt(r['mbps'])} MB/s" for r in rows))

    def _cdm_save(self):
        from . import cdm as CD
        st = self._cdm
        if not st.get("rows"):
            st["msg"].set("還沒有結果可存")
            return
        d = self.save_dir()
        os.makedirs(d, exist_ok=True)
        p = CD.save_csv(os.path.join(d, "CDM結果.csv"), st["rows"], st.get("meta") or {})
        st["msg"].set(f"✓ 已存 {p}")
        self._cdm_say(f"存 CSV → {p}")
        return p

    def _cdm_copy(self):
        from . import cdm as CD
        st = self._cdm
        if not st.get("rows"):
            st["msg"].set("還沒有結果可複製")
            return
        self.clipboard_clear()
        self.clipboard_append(CD.text(st["rows"], st.get("meta") or {}))
        st["msg"].set("✓ 已複製到剪貼簿")

    def _win_update_open(self):
        """Windows 更新視窗：All in Test 的 lrc_win/win_update_ui.WinUpdatePanel，接到同一條 pclink（win11host.WinLink）"""
        w = getattr(self, "_wu_win", None)
        if w is not None:
            try:
                w.deiconify()
                w.lift()
                return
            except tk.TclError:
                self._wu_win = None
        if self.cap is not None and self.cap.running:
            self.v_status.set("✗ 擷取中不能做 Windows 更新")
            return
        try:
            import lrc_win  # noqa: F401  （把 console 模組資料夾加到 sys.path）
            import win11host
            import win_update_ui
            L = self.pclink
            link = win11host.WinLink(get_link=lambda: L)
            if not link.is_windows():
                self.v_status.set("✗ Windows 更新只給 Win11 測試主機：先切到 Win11（w2agent 連上）")
                return
            w = tk.Toplevel(self)
            w.title("測試主機 Windows 更新（Win11 · w2agent）")
            w.geometry("980x620")
            box = ttk.Frame(w, padding=8)
            box.pack(fill="both", expand=True)
            logbox = tk.Text(box, height=6, wrap="word")

            def say(t):
                try:
                    logbox.insert("end", f"{time.strftime('%H:%M:%S')}  {t}\n")
                    logbox.see("end")
                except tk.TclError:
                    pass
                self.log(f"Windows 更新：{t}")
            app = win11host._AppShim(w, link, getattr(L, "S", None), say=say)
            app.link = link
            panel = win_update_ui.WinUpdatePanel(box, app, say=say)
            logbox.pack(side="bottom", fill="x", pady=(6, 0))      # 記錄先排在最下面（不被 expand 的面板擠成 0 高）
            panel.pack(fill="both", expand=True)

            def close():
                try:
                    panel.shutdown()                                # 停止轉送 → w2agent 還原測試主機 proxy
                except Exception:  # noqa: BLE001
                    pass
                self._wu_win = None
                w.destroy()
            w.protocol("WM_DELETE_WINDOW", close)
            self._wu_win, self._wu_panel, self._wu_close = w, panel, close
        except Exception as e:  # noqa: BLE001
            self.v_status.set(f"✗ Windows 更新開不起來：{type(e).__name__}: {e}")
            self.log(f"⚠ Windows 更新開不起來：{type(e).__name__}: {e}")

    def _os_switching(self):
        try:
            return bool(self.os_row is not None and self.os_row.os_state.get("busy"))
        except Exception:  # noqa: BLE001
            return False

    def _nvme_info_build(self, parent):
        """④ 右邊：碟機資訊（型號／序號／韌體／容量／Link／BDF／裝置；判定上色）。認碟前顯示提示。
        0.142：不顯示（最上面 NVMe 認碟橫幅已經有），parent 是不 pack 的容器；內容照填"""
        box = tk.Frame(parent, bg="#FFFFFF", highlightthickness=1, highlightbackground="#D0D7DE")
        box.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=(4, 0))
        hd = tk.Frame(box, bg="#FFFFFF")
        hd.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(hd, text="碟機資訊", font=(self.fam, 10, "bold"), fg="#0077B3", bg="#FFFFFF").pack(side="left")
        self.v_nvme_info_t = tk.StringVar(self, value="")
        tk.Label(hd, textvariable=self.v_nvme_info_t, font=(self.fam, 9), fg="#57606A", bg="#FFFFFF").pack(side="right")
        self.nvme_info = tk.Frame(box, bg="#FFFFFF")
        self.nvme_info.pack(fill="both", expand=True, padx=8, pady=(2, 6))
        self._nvme_info_show([], None, None)

    def _nvme_info_show(self, rows, res, err):
        from . import nvmehost as NH
        f = getattr(self, "nvme_info", None)
        if f is None:
            return
        for w in f.winfo_children():
            w.destroy()
        val = ("Consolas", 10)
        self._nvme_last = (rows, res, err)
        osr = NH.os_rows(getattr(self, "_host_os", None))
        if osr:                                           # 作業系統（2026-12-02 使用者：「作業系統資訊也要 show」）
            of = tk.Frame(f, bg="#F6F8FA")
            of.grid(row=0, column=0, sticky="we", pady=(0, 4))
            for j, (k, v) in enumerate(osr):             # 一列一項：值太長（CPU、版本）也不會被切掉
                tk.Label(of, text=k, font=(self.fam, 9), fg="#57606A", bg="#F6F8FA", anchor="w").grid(
                    row=j, column=0, sticky="w", padx=(4, 8))
                tk.Label(of, text=v, font=val, fg="#24292f", bg="#F6F8FA", anchor="w").grid(
                    row=j, column=1, sticky="w")
            of.columnconfigure(1, weight=1)
            f = tk.Frame(f, bg="#FFFFFF")
            f.grid(row=1, column=0, sticky="we")
        if err:
            tk.Label(f, text=f"認碟失敗：{err}", font=(self.fam, 10), fg=FAIL_C[0], bg="#FFFFFF", anchor="w",
                     justify="left", wraplength=520).grid(row=0, column=0, sticky="w")
            self.v_nvme_info_t.set(_dt.datetime.now().strftime("%H:%M:%S"))
            return
        segs = NH.info_rows(rows, res)
        if not segs:
            msg = "尚未認碟（按「↻ 立刻 rescan」或跑 ARB 後自動 rescan）" if res is None else "沒找到 NVMe"
            tk.Label(f, text=msg, font=(self.fam, 10), fg="#57606A" if res is None else FAIL_C[0], bg="#FFFFFF",
                     anchor="w").grid(row=0, column=0, sticky="w")
            self.v_nvme_info_t.set("" if res is None else _dt.datetime.now().strftime("%H:%M:%S"))
            return
        r = 0
        for i, kv in enumerate(segs):
            if len(segs) > 1:
                tk.Label(f, text=f"#{i + 1}", font=(self.fam, 9, "bold"), fg="#0077B3", bg="#FFFFFF").grid(
                    row=r, column=0, sticky="w", pady=(4 if i else 0, 0))
                r += 1
            for j, (k, v) in enumerate(kv):            # 一列一項（容量、Link 字比較長）
                fg, bg = "#24292f", "#FFFFFF"
                if k == "判定":
                    ok = str(v).startswith("OK")
                    fg, bg = (PASS_C if ok else FAIL_C)
                tk.Label(f, text=k, font=(self.fam, 9), fg="#57606A", bg="#FFFFFF", anchor="w").grid(
                    row=r + j, column=0, sticky="w", padx=(4, 8))
                tk.Label(f, text=v, font=val, fg=fg, bg=bg, anchor="w").grid(row=r + j, column=1, sticky="w")
            r += len(kv)
        self.v_nvme_info_t.set(_dt.datetime.now().strftime("%H:%M:%S") + (f"　共 {len(segs)} 顆" if len(segs) > 1 else ""))

    def _host_os_fetch(self, host=None):
        """背景讀測試主機作業系統（連上時讀一次；換主機／重連再讀）→ q_ui ("hostos", d)"""
        if getattr(self, "_host_os_busy", False):
            return
        self._host_os_busy = True
        L, demo = self.pclink, self.demo

        def job():
            from . import nvmehost as NH
            d = {}
            try:
                d = NH.host_os(host or (NH.SimHost() if demo else NH.agent_host(L)))
            except Exception:  # noqa: BLE001
                d = {}
            self.q_ui.put(("hostos", d))
        threading.Thread(target=job, daemon=True).start()

    def _host_os_show(self, d):
        self._host_os_busy = False
        if not d:
            return
        self._host_os = d
        self.log("測試主機 OS：" + "，".join(f"{k} {v}" for k, v in __import__(
            "scope_wave_saver.nvmehost", fromlist=["x"]).os_rows(d)))
        try:
            self.v_host_line.set(self._host_line_text())
        except Exception:  # noqa: BLE001
            pass
        last = getattr(self, "_nvme_last", None)
        self._nvme_info_show(*(last or ([], None, None)))

    def _host_up(self):
        if self.demo:
            return True
        L = self.pclink
        try:
            return L is not None and L.linux_state() == "ok"
        except Exception:  # noqa: BLE001
            return False

    def _nvme_auto_changed(self):
        if not hasattr(self, "v_nvme_hint"):
            return
        if not self._host_up():
            self.v_nvme_hint.set("測試主機還沒連上：開機完成後會自動連線（w2agent／u2agent）；第一次請按最下面「▸ 更多」→「配對／帳密…」")
        elif self.v["nvme_auto"].get():
            self.v_nvme_hint.set("ARB 每個 case 跑完／上電擷取後，背景 rescan → 判定（OK／掉盤／降速／降寬）寫進 summary.csv、TestID_結果.csv")
        else:
            self.v_nvme_hint.set("只手動 ↻ rescan")

    def _nvme_toggle(self, start=True):
        on = bool(self.v["nvme_on"].get())
        if on:
            bar = getattr(self, "host_more_bar", None)       # 0.142：排在「▸ 更多」上面
            self.nvme_box.pack(fill="x", **({"before": bar} if bar is not None else {}))
            self._nvme_ensure_tab()
            self._nvme_auto_changed()
            if start and self.demo:
                self.after(50, self._nvme_now)
        else:
            self.nvme_box.pack_forget()
            self._nvme_drop_tab()
        if getattr(self, "lb_banner", None) is not None and not self.v_banner_t.get():
            self._banner_set(None)                            # 還沒認碟：提示跟著自動認碟開／關

    def _nvme_ensure_tab(self):
        if self.nvme_tab is not None:
            return
        from . import nvmehost as NH
        pf = self._right_card("nvme", "NVMe 認碟", default_open=True, weight=1.0)
        self.v_nvme_line = tk.StringVar(self, value="尚未 rescan")
        self.lb_nvme_line = tk.Label(pf, textvariable=self.v_nvme_line, font=(self.fam, 10, "bold"), fg="#24292f",
                                     bg="#FFFFFF", anchor="w", justify="left", padx=6, pady=2)
        self.lb_nvme_line.pack(fill="x")
        TF.autowrap(self.lb_nvme_line, pad=30)               # 一行放不下就換行（不切字）
        tbox, tv = TF.scrolled(pf, columns=NH.COLS, show="headings", height=4)
        for c in NH.COLS:
            tv.heading(c, text=NH.COL_ZH[c])
            tv.column(c, width=120 if c != "capacity" else 200, anchor="w", stretch=True)
        tbox.pack(fill="both", expand=True, pady=(4, 0))
        for tag, bg, fg in (("WARN", "#fff8c5", "#7d4e00"), ("FAIL", FAIL_C[1], FAIL_C[0]), ("PASS", PASS_C[1], PASS_C[0])):
            tv.tag_configure(tag, background=bg, foreground=fg)
        self.tv_nvme = tv
        self.nvme_tab = pf

    def _nvme_drop_tab(self):
        if self.nvme_tab is None:
            return
        c = self.right_stack.by_key("nvme")
        if c is not None:
            if c.win is not None:
                c.dock()
            self.right_stack.remove("nvme")
            self.folds.pop("nvme", None)
            try:
                c.destroy()
            except tk.TclError:
                pass
        self.nvme_tab = None
        self.tv_nvme = None

    def _nvme_live(self, d):
        """0.164（12-17 使用者：「Disk lose 上方資訊沒跟著同步更新」「要同步」）：掉碟 → 立刻紅；回來 → 換回上一次認碟結果"""
        if not d.get("ok"):
            self._banner_live_bad = True
            self._banner_set(f"掉碟：{d.get('dev')} · {d.get('why')}", verdict="FAIL")
        elif getattr(self, "_banner_live_bad", False):
            self._banner_live_bad = False
            t, tip, vd, ident = getattr(self, "_banner_last", None) or (f"{d.get('dev')} 回來了", "", "PASS", None)
            self._banner_set(t, tip, vd, ident)

    def _dut_ident(self, rows):
        """0.184 待測 SSD 一行（同四個 Lite 的寫法：dutinfo.ident）：型號 · SN … · FW … · 3.84 TB · Gen5 x4 · nvme0n1（多顆 → 後面寫顆數）"""
        from . import dutinfo as DI
        from . import nvmehost as NH
        rows = [d for d in (rows or []) if isinstance(d, dict)]
        if not rows:
            return None
        d = rows[0]
        s = DI.ident(model=d.get("model"), sn=d.get("serial"), fw=d.get("fw"), cap=NH.fmt_cap_short(d), link=NH.fmt_link(d.get("link") or ""),
                     ctrl=str(d.get("dev") or "").replace("/dev/", ""))
        return s + (f"（共 {len(rows)} 顆）" if len(rows) > 1 else "") if s else None

    def _nvme_fill(self, drives):
        """drives = list（手動 rescan）／{"error":..}／自動 rescan 結果 dict（有 "result" 與 "drives"）"""
        from . import nvmehost as NH
        res = drives if isinstance(drives, dict) and "result" in drives else None
        rows = (res.get("drives") or []) if res else drives if isinstance(drives, list) else []
        err = drives.get("error") if isinstance(drives, dict) and not res else None
        env = getattr(self, "env", None)
        if env is not None:                               # 0.143：⑤ SMART 溫度表「目前 °C」
            h = (res or {}).get("health") if res else ({"smart": rows[0].get("smart_h")} if rows else None)
            if h and h.get("smart"):
                env.show_smart({"health": h})
        self._nvme_info_show(rows, res if res is not None else ({} if not err else None), err)
        text, tip, vd = NH.homepage_line(rows, err, res)
        ident = self._dut_ident(rows)
        self._banner_last, self._banner_live_bad = (text, tip, vd, ident), False
        self._banner_set(text, tip, vd, ident)                   # 0.117：頂列大字橫幅；0.184 碟的資訊 → 待測 SSD
        if self.nvme_tab is None:
            if err:
                self.log(f"⚠ NVMe：{err}")
            return
        tv = self.tv_nvme
        tv.delete(*tv.get_children())
        for d in rows:
            tv.insert("", "end", values=tuple(d.get(k, "") or "—" for k in NH.COLS), tags=(vd,) if vd else ())
        self.v_nvme_line.set(text)
        fg, bg = {"PASS": PASS_C, "FAIL": FAIL_C, "WARN": ("#7d4e00", "#fff8c5")}.get(vd, ("#24292f", "#FFFFFF"))
        self.lb_nvme_line.configure(fg=fg, bg=bg)
        if err:
            self.log(f"⚠ NVMe：{err}")

    @staticmethod
    def _nvme_res_text(res):
        if not isinstance(res, dict) or "result" not in res:
            return ""
        t = f"認盤 {res['result']}" if res["result"] == "OK" else res["result"]
        return f"{t}　找到 {res.get('found', 0)} 顆　link {res.get('link') or '—'}" + \
            (f"（基準 {res['baseline']}）" if res.get("baseline") else "") + \
            (f"　{res['detail']}" if res.get("detail") and res["result"] != "OK" else "")

    def _dut_check(self):
        """待測 SSD 的「檢查」：立刻 rescan（自動認碟沒開 → 提示去 ④ 打開）"""
        if not self.v["nvme_on"].get():
            self.v_status.set("自動認碟沒開：④ 勾「自動認碟」後再按「檢查」")
            self.dutinfo.show("off", "自動認碟沒開（④ 勾「自動認碟」才會認碟）")
            return
        self.dutinfo.show("wait", "rescan 中…")
        self._nvme_now()

    def _nvme_now(self):
        """↻ 立刻 rescan。2026-12-07 修：同一時間只跑一個（實機記錄：一秒內疊了幾十個 rescan，
        w2agent 被 pnputil／PowerShell 塞爆 → 無回應、斷線、列舉 0 顆）→ 跑的時候再按只提示、按鈕變灰"""
        if not self.v["nvme_on"].get():
            return
        if getattr(self, "_nvme_busy", False):
            self.v_status.set("認碟（rescan）還在跑，等它回來")
            return
        try:                                              # Tk 變數只在主執行緒讀
            wait = float(self.v["nvme_wait"].get() or 2)
        except ValueError:
            wait = 2.0
        L, demo = self.pclink, self.demo
        self._nvme_busy = True
        self._nvme_btn_state(False)

        def job():
            from . import nvmehost as NH
            try:
                h = NH.SimHost() if demo else NH.agent_host(L)
                rows, note = NH.rescan_and_list(h, wait_s=wait)
                self.q_ui.put(("nvme", rows, note))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("nvme", {"error": str(e)}, str(e)))
            finally:
                self.q_ui.put(("call", self._nvme_done))
        threading.Thread(target=job, daemon=True).start()

    def _nvme_done(self):
        self._nvme_busy = False
        self._nvme_btn_state(True)

    def _nvme_btn_state(self, ok):
        b = getattr(self, "btn_nvme_now", None)
        try:
            if b is not None:
                b.state(["!disabled"] if ok else ["disabled"])
                b.configure(text="↻ 立刻 rescan" if ok else "認碟中…")
        except tk.TclError:
            pass

    # ---- 測試主機重開（0.115 起只用 PWR_SW：OS 關機 → PWR_SW 開機；PS_ON 不控制，只留給 All in Test SPOR Host Power Cycling）
    def _reboot_sw_ch(self):
        """④ PWR_SW 通道有效 → int；「無」→ None（不能自動重開主機）"""
        from . import hostpower as HP
        return HP.ch_override(self.v["rl_sw_ch"].get())

    def _host_reboot_fn(self):
        """→ fn(log, stop_evt) → (成功, 說明)；沒有測試主機連線 → None"""
        sw = self._reboot_sw_ch()
        if self.demo:
            def sim(log, stop_evt, during_off=None, retry_off=None, **_kw):
                log("⏻（示範）OS 關機 → PWR_SW 短按開機")
                if during_off is not None:
                    m = during_off()
                    if m:
                        log(m)
                if callable(_kw.get("on_boot")):        # 12-09：開機瞬間 DUT 上電
                    _kw["on_boot"]()
                return True, "（示範）測試主機重開完成"
            return sim
        L = self.pclink
        if L is None:
            return None
        from . import hostpower as HP
        note = (lambda: getattr(L, "autolink_note", "") or getattr(L, "err", ""))
        if sw is None:                                  # 0.115：PS_ON 不控制 → 沒有 PWR_SW 就不能自動重開（不再退回 PS_ON 斷電重開）
            self.log("⚠ ④ PWR_SW 繼電器通道是「無」→ 不能自動重開測試主機（PS_ON 不控制，只留給 All in Test SPOR）")
            return None
        sw_wr = self.v["rl_sw_wr"].get()                # 12-09 保險做法：OS 關機 → PWR_SW 短按開機
        return lambda log, stop_evt, during_off=None, retry_off=None, **kw: HP.pwrsw_reboot(
            L.S, L.linux_state, sw, sw_wr, link=L, log=log, stop_evt=stop_evt, during_off=during_off,
            retry_off=retry_off, note=note, **kw)

    def _pwrsw_fn(self):
        """12-09：PWR_SW 繼電器自動救主機 → fn(log, stop_evt, on_off=None) → (成功, 說明)；沒設／沒勾 → None"""
        from . import hostpower as HP
        ch = HP.ch_override(self.v["rl_sw_ch"].get())
        if ch is None or not self.v["rl_sw_auto"].get():
            return None
        if self.demo:
            def sim(log, stop_evt, on_off=None):
                log(f"⏻（示範）PWR_SW CH{ch} 長按 {HP_LONG_S():g} s → 短按 0.5 s")
                if on_off:
                    m = on_off()
                    if m:
                        log(m)
                return True, "（示範）PWR_SW 長按關機再開機後連回"
            return sim
        L = self.pclink
        if L is None:
            return None
        wr = self.v["rl_sw_wr"].get()
        return lambda log, stop_evt, on_off=None: HP.pwrsw_recover(L.S, L.linux_state, ch, wr, log=log, stop_evt=stop_evt,
                                                                    on_off=on_off)

    def _relay_health_fn(self):
        """→ fn() → [說明]：讀回繼電器板，PWR_SW 一直按著等（暫停視窗、救不回的 log 用）；0.115 起 PS_ON 不讀"""
        from . import hostpower as HP
        if self.demo or self.pclink is None:
            return None
        L = self.pclink
        sw = HP.ch_override(self.v["rl_sw_ch"].get())
        if sw is None:
            return None
        swc = (str(sw), self.v["rl_sw_wr"].get() or "NO")
        return lambda: HP.relay_health(L.S, None, swc)

    def _relay_blink(self, which="sw"):
        """💡 PWR_SW 點一下（確認接哪顆繼電器）：按住 BLINK_S（5 s；12-10 使用者「改到 5 秒」）再放開。
        0.115 起 PS_ON 不控制 → 只有 PWR_SW（which 保留給舊呼叫，"ps" 不做事）"""
        from tkinter import messagebox
        from . import hostpower as HP
        if self.cap is not None and self.cap.running:
            # 12-10 使用者：「按了沒跳出」→ 以前只寫在狀態列看不到；暫停等主機 → 叫出暫停視窗（裡面有 PWR_SW 長按／短按）
            # 0.114：點了也寫一行 log（「是 ui 當了?」→ log 看得出程式有收到）；自動救中一樣叫出視窗
            nm = "PWR_SW"
            w = getattr(self, "_hang_win", None)
            if w is not None:
                try:
                    w.deiconify()
                    w.lift()
                    self.v_status.set("⏸ 主機沒連回：在跳出的視窗按 PWR_SW 長按／短按")
                    self.log(f"💡 擷取中點 {nm} → 叫出「測試主機沒連回」視窗（在視窗裡按 PWR_SW）")
                    return
                except tk.TclError:
                    pass
            self.log(f"💡 擷取中點 {nm} → 不能點（會打斷開關機流程）")
            self.v_status.set("擷取中不能點繼電器")
            messagebox.showinfo("擷取中", "擷取中不能點繼電器（會打斷 PWR_SW 開關機流程）。\n\n"
                                "・測試主機沒連回時擷取會暫停、跳出提示視窗，視窗裡可以按 PWR_SW 長按／短按\n"
                                "・要找繼電器接哪裡 → 先按「■ 停止」再點", parent=self)
            return
        if which == "ps":                               # 0.115：PS_ON 不控制（只留給 All in Test SPOR Host Power Cycling）
            self.v_status.set("PS_ON 不控制（只留給 All in Test SPOR）")
            return
        ch = HP.ch_override(self.v["rl_sw_ch"].get())
        name = "PWR_SW"
        if ch is None:
            self.v_status.set(f"✗ {name} 通道沒設")
            return
        # 12-10 使用者：「💡 PS_ON、💡 PWR_SW 改到 5 秒」→ BLINK_S；測完回到正常狀態（沒按，0.113）
        # 0.120（12-11 使用者：「起來後，又馬上 power off」）：主機關著時按住 5 秒 = 開機後又被強制關機（電源鍵按住 4 秒以上）
        #   → 主機開著（有連線）才按住 5 s；關著（沒連線）只短按 PWRSW_SHORT_S（同「PWR_SW 短按（開機）」）
        alive = self._host_alive_fn()
        try:
            host_on = bool(alive()) if alive is not None else False
        except Exception:  # noqa: BLE001
            host_on = False
        if host_on:
            HP.mark_host_on()                              # 0.123：連著 = 開著
        secs = HP.BLINK_S if host_on else HP.PWRSW_SHORT_S
        wr = (self.v["rl_sw_wr"].get() or "NO").upper()
        normal = None
        try:
            from u2core import usbrelay as UR
            normal = UR.energize_for(False, wr)                                                 # PWR_SW 正常 = 沒按
        except Exception:  # noqa: BLE001
            normal = None
        # 12-10 使用者實測：「pwr_sw 按了之後，要 5 秒以上主機才會 off」「按 ps_on 沒反應，再按 pwr_sw 就可以自動開機」
        warn = ("⚠ 接法設成 NC：繼電器板沒通電（重插 USB、中控電腦重開）時等於一直按著電源鍵，主機會被強制關機。"
                "PWR_SW 請接 NO，這裡也選 NO。\n\n") if wr == "NC" else ""
        if host_on:
            txt = (f"{warn}PWR_SW 設的是 CH{ch}，測試主機現在開著（有連線）：CH{ch} 按住 {secs:g} s 再放開"
                   f"＝長按電源鍵，主機 5 秒多後會關機。看繼電器板的燈、聽有沒有喀一聲。\n\n"
                   f"・主機關著時點 → 只短按 {HP.PWRSW_SHORT_S:g} s（開機）；按住 5 秒會開機後又被強制關機\n"
                   "・PS_ON 那顆程式不會動（只留給 All in Test SPOR）\n\n要點嗎？")
        else:
            txt = (f"{warn}PWR_SW 設的是 CH{ch}，測試主機現在沒連線（關著）：CH{ch} 短按 {secs:g} s"
                   "＝按一下電源鍵，主機會開機。看繼電器板的燈、聽有沒有喀一聲。\n\n"
                   f"・不按住 {HP.BLINK_S:g} 秒：電源鍵按住 4 秒以上，主機會開機後又被強制關機\n"
                   f"・主機開著時點 → 按住 {HP.BLINK_S:g} s（長按，5 秒多後會關機）\n"
                   "・PS_ON 那顆程式不會動（只留給 All in Test SPOR）\n\n要點嗎？")
        if not messagebox.askyesno("點一下繼電器", txt, parent=self):
            return
        # 0.123（12-11 實機 10:56:40：問「要點嗎？」時主機還連著 → 定成按住 5 s；按「是」之前 10:56:35 主機已經斷線
        #   → 按住 5 s 把主機強制關掉）→ 按「是」那一刻再看一次：主機已經沒連線、或程式知道主機關著 → 改短按
        try:
            now_on = bool(alive()) if alive is not None else False
        except Exception:  # noqa: BLE001
            now_on = False
        if host_on and (not now_on or HP.host_known_off() is not None):
            secs = HP.PWRSW_SHORT_S
            self.log(f"💡 {name}：按「是」時測試主機已經沒連線 → 改短按 {secs:g} s（不按住 {HP.BLINK_S:g} s，避免開機後又被強制關機）")
        if self.demo:
            self.log(f"💡（示範）{name} CH{ch} 反轉 {secs:g} s 再回到正常狀態")
            return
        L = self.pclink
        if L is None:
            self.v_status.set("✗ 沒有 All in Test 共用設定（繼電器裝置）")
            return

        def job():
            try:
                msg = HP.relay_blink(L.S, ch, secs, normal=normal)
                HP.press_mark(secs, f"💡 {name} 按住 {secs:g} s（強制關機）")      # 0.122：記主機開／關
                self.log(f"💡 {name}：{msg}")
                self.q_ui.put(("status", f"💡 {name}：{msg}"))
            except HP.RelayBusy as e:
                self.log(f"⏳ 點 {name}：{e}")
                self.q_ui.put(("status", f"⏳ {e}"))
            except HP.RelayChannelError as e:              # 0.120：單 port 板選了 CH2 → 板子只有 1 路就直接改 CH1
                self.log(f"✗ 點 {name} CH{ch} 失敗：{e}")
                if e.nch == 1:
                    self.q_ui.put(("call", lambda: self._relay_ch_fix(1)))
                    self.log(f"↻ 繼電器板只有 1 路 → {name} 自動改 CH1；再點一次 💡 {name} 確認")
                    self.q_ui.put(("status", f"↻ 繼電器板只有 1 路 → {name} 已改 CH1，再點一次 💡 {name}"))
                else:
                    self.q_ui.put(("status", f"✗ {e}"))
            except Exception as e:  # noqa: BLE001
                self.log(f"✗ 點 {name} CH{ch} 失敗：{e}")
                self.q_ui.put(("status", f"✗ 點 {name} CH{ch} 失敗：{e}"))
        threading.Thread(target=job, daemon=True).start()

    def _relay_ch_fix(self, ch):
        """0.120：PWR_SW 通道改成 ch（繼電器板路數不夠時；設定會自動存）"""
        try:
            self.v["rl_sw_ch"].set(str(int(ch)))
        except (KeyError, tk.TclError, ValueError):
            pass

    def _host_alive_fn(self):
        """→ fn() → 測試主機連著（Linux u2agent 連線 ok）；示範 → 一直 True"""
        if self.demo:
            return lambda: True
        L = self.pclink
        if L is None:
            return None
        return lambda: L.linux_state() == "ok"

    def _hang_texts(self, d):
        """暫停視窗的（標題, 說明, 狀態列）：自動救中（0.114）／手動接手／自動救過還是沒回來／沒接 PWR_SW"""
        from . import hostpower as HP
        tried = int(d.get("pwrsw_tries") or 0)
        wait_s = float(d.get("wait_s") or 300.0)
        auto, auto_n = int(d.get("auto") or 0), int(d.get("auto_n") or 2)
        tail = (f"主機連回後會自動繼續下一個 case（這個視窗自動關閉）；最多等 {wait_s / 60:g} 分，沒連回會自動停止擷取"
                "（已存的波形、結果照樣保留）。不想等 → 按「■ 停止」。")
        if auto:
            # 0.114（12-10 17:10 實機：「都沒反應」「是 ui 當了?」）：自動救的 6 分多鐘以前什麼都不能按 → 一開始救就跳這個視窗
            head = f"⏳ 測試主機開機沒連回，PWR_SW 自動救中（第 {auto}/{auto_n} 次）"
            steps = (f"程式正在自動救：DUT 斷電 → 長按 {HP.PWRSW_LONG_S:g} s 強制關機 → 短按開機 → 等 {HP.PWRSW_BOOT_S:g} s 連回"
                     f"（最多 {auto_n} 次，每 30 秒寫一行 log）。\n"
                     "  ・要自己處理 → 按「✋ 停止自動救」，或直接按下面 PWR_SW（自動救會停下來，不會跟你按的疊在一起）\n"
                     "  ・按 PWR_SW 時看繼電器板有沒有「喀」一聲、燈有沒有亮；沒動作 → 拔插繼電器 USB（不用關程式）\n"
                     "  ・繼電器有動作、主機還是沒反應 → 拔測試主機 AC（PSU 開關關 10 秒）再開機")
            return head, f"{d.get('why', '')}\n\n{steps}\n\n{tail}", f"⏳ 測試主機沒連回（第 {d.get('seq')} 次後）→ PWR_SW 自動救中（第 {auto}/{auto_n} 次）"
        head = "⏸ 測試主機開機沒連回，擷取暫停中"
        if d.get("manual"):
            steps = (f"已停止 PWR_SW 自動救（做了 {tried} 次），等你手動處理：\n"
                     "  1. 按「PWR_SW 長按」強制關機 → 「PWR_SW 短按」開機，看繼電器板有沒有「喀」一聲、燈有沒有亮\n"
                     "  2. 沒動作 → 拔插繼電器 USB（不用關程式）再按\n"
                     "  3. 繼電器有動作、主機還是沒反應 → 拔測試主機 AC（PSU 開關關 10 秒）再開機")
            how = "手動按 PWR_SW（沒動作就拔插繼電器 USB），再不行拔 AC"
        elif tried:
            # 0.113（12-10 16:10 實機）：救不回的那幾次，繼電器板其實卡住了（程式「已按」、板子回報也對，接點沒動作），
            # 拔插繼電器 USB 就好；09:08、09:15 繼電器正常時 PWR_SW 長按 1 分鐘內就救回 → 先確認繼電器，再拔 AC
            steps = (f"PWR_SW 已自動「長按關機 → 短按開機」{tried} 次，主機還是沒連回（主機板可能卡在 Q-code 31／00）。\n"
                     "先確認繼電器有沒有動作：\n"
                     "  1. 按下面「PWR_SW 短按」，看繼電器板有沒有「喀」一聲、燈有沒有亮\n"
                     "  2. 沒動作 → 拔插繼電器 USB（不用關程式），再按「PWR_SW 長按」→「PWR_SW 短按」\n"
                     "  3. 繼電器有動作、主機還是沒反應 → 拔測試主機 AC（PSU 開關關 10 秒）再開機")
            how = "先確認繼電器（沒動作就拔插 USB），再不行拔 AC"
        else:
            steps = ("主機可能卡在 BIOS（Q-code 31／00）：\n"
                     "  1. 長按測試主機電源鍵 5 秒關機（或按下面「PWR_SW 長按」）\n"
                     "  2. 再按一下電源鍵開機（或按「PWR_SW 短按」）\n"
                     "  3. 還是不行 → 拔 AC（PSU 開關關掉 10 秒）再開機")
            how = "長按電源鍵 5 秒再開機"
        return (head, f"{d.get('why', '')}\n\n{steps}\n\n{tail}",
                f"⏸ 測試主機沒連回（第 {d.get('seq')} 次後）→ 請{how}；連回自動繼續")

    def _hang_popup(self, d):
        """12-09：測試主機開機沒連回 → 跳提示（不擋 UI），連回自動關。
        12-10 使用者：「下了 pwr_sw 也沒反應」「按了沒跳出」→ 視窗裡直接放 PWR_SW 長按／短按；
        PWR_SW 自動救過還是沒回來（Q-code 31）→ 文字改「拔 AC 10 秒」；顯示已等多久／最多等幾分。
        0.114：PWR_SW 自動救一開始就跳（d["auto"] = 第幾次），多一顆「✋ 停止自動救」；視窗已開 → 只更新內容（自動救下一次不重跳，
        救不回／手動接手 → 再叫到前面）"""
        from . import hostpower as HP
        head, body, status = self._hang_texts(d)
        auto = bool(d.get("auto"))
        w = getattr(self, "_hang_win", None)
        try:
            alive = w is not None and bool(w.winfo_exists())
        except tk.TclError:
            alive = False
        if alive:
            self.v_hang_head.set(head)
            self.v_hang_body.set(body)
            self._hang_show_auto(auto)
            if not auto:                                  # 自動救結束、要人處理 → 叫回前面、重新計時
                self._hang_t0 = time.monotonic()
                self._hang_wait_s = float(d.get("wait_s") or 300.0)
                try:
                    w.deiconify()
                    w.lift()
                    self.bell()
                except tk.TclError:
                    pass
                self._hang_health()
            self._hang_auto = auto
            self.v_status.set(status)
            return
        self._hang_close()
        try:
            self.bell()
        except tk.TclError:
            pass
        w = tk.Toplevel(self)
        w.title("測試主機沒連回")
        w.transient(self)
        try:
            w.attributes("-topmost", True)
        except tk.TclError:
            pass
        wait_s = float(d.get("wait_s") or 300.0)
        self.v_hang_head = tk.StringVar(master=w, value=head)
        self.v_hang_body = tk.StringVar(master=w, value=body)
        tk.Label(w, textvariable=self.v_hang_head, fg=FAIL_C[0], font=(self.fam, 14, "bold")).pack(padx=24, pady=(18, 6))
        tk.Label(w, justify="left", font=(self.fam, 11), textvariable=self.v_hang_body).pack(padx=24, pady=(0, 8))
        self.v_hang_left = tk.StringVar(master=w, value="")
        tk.Label(w, textvariable=self.v_hang_left, font=(self.fam, 11, "bold")).pack(padx=24, pady=(0, 6))
        self.v_hang_msg = tk.StringVar(master=w, value="")
        row = ttk.Frame(w)
        row.pack(pady=(0, 6))
        ch = HP.ch_override(self.v["rl_sw_ch"].get())
        self._hang_btns = [
            ttk.Button(row, text=f"⏻ PWR_SW 長按 {HP.PWRSW_LONG_S:g} s（強制關機）", command=lambda: self._hang_press("long")),
            ttk.Button(row, text="⏻ PWR_SW 短按（開機）", command=lambda: self._hang_press("short")),
        ]
        for b in self._hang_btns:
            b.pack(side="left", padx=4)
            if ch is None:
                b.state(["disabled"])
        self._hang_stop_btn = ttk.Button(row, text="✋ 停止自動救", command=self._hang_stop_auto)
        self._hang_ok_btn = ttk.Button(row, text="知道了（繼續等）", command=w.withdraw)
        self._hang_ok_btn.pack(side="left", padx=(12, 4))
        if ch is None:
            self.v_hang_msg.set("④ 沒設 PWR_SW 繼電器通道 → 只能手動按測試主機電源鍵")
        tk.Label(w, textvariable=self.v_hang_msg, font=(self.fam, 10), fg="#57606a").pack(padx=24, pady=(0, 14))
        self._hang_win = w
        self._hang_auto = auto
        self._hang_show_auto(auto)
        self._hang_t0 = time.monotonic()
        self._hang_wait_s = wait_s
        self._hang_tick()
        if not auto:
            self._hang_health()
        self.v_status.set(status)

    def _hang_show_auto(self, auto):
        """「✋ 停止自動救」只在自動救中顯示（排在「知道了」前面）"""
        b = getattr(self, "_hang_stop_btn", None)
        if b is None:
            return
        try:
            if auto and not b.winfo_ismapped():
                b.pack(side="left", padx=(12, 4), before=self._hang_ok_btn)
            elif not auto:
                b.pack_forget()
        except tk.TclError:
            pass

    def _hang_health(self):
        """0.113：讀回繼電器板（背景，不擋 UI）→ 不正常寫在視窗裡、log"""
        hf = self._relay_health_fn()
        if hf is None:
            return

        def chk():
            try:
                bad = hf()
            except Exception as e:  # noqa: BLE001
                bad = [f"讀不到繼電器：{e}"]
            if bad:
                m = "⚠ " + "；".join(bad) + " → 先拔插繼電器 USB（不用關程式）再按 PWR_SW"
                self.log(m)
                self.q_ui.put(("call", lambda: self._hang_note(m)))
        threading.Thread(target=chk, daemon=True).start()

    def _hang_take_over(self, why):
        """0.114：自動救中手動操作 → 叫擷取停掉自動救（capture.take_over）→ 有停到 True"""
        cap = self.cap
        fn = getattr(cap, "take_over", None) if cap is not None else None
        if not callable(fn):
            return False
        try:
            busy = bool(fn(why))
        except Exception:  # noqa: BLE001
            busy = False
        if busy:
            self._hang_auto = False
            self._hang_show_auto(False)
        return busy

    def _hang_stop_auto(self):
        """「✋ 停止自動救」：自動救這一步做完就停，改等人處理（視窗不關）"""
        stopped = self._hang_take_over("按「停止自動救」")
        msg = ("✋ 已叫自動救停下來：現在這一步做完就停（長按中 → 主機會停在關機，請按「PWR_SW 短按」開機）"
               if stopped else "自動救已經結束 → 直接用下面按鈕")
        self._hang_note(msg)
        self.v_status.set(msg)

    def _hang_tick(self):
        """暫停視窗：已等 m:ss／最多 N 分（每秒更新；視窗關了就停）"""
        w = getattr(self, "_hang_win", None)
        if w is None:
            return
        try:
            if not w.winfo_exists():
                return
        except tk.TclError:
            return
        k = int(time.monotonic() - getattr(self, "_hang_t0", time.monotonic()))
        if getattr(self, "_hang_auto", False):           # 0.114：自動救中 → 不寫「最多 5 分」（那是救不回之後等人的時間）
            self.v_hang_left.set(f"已等 {k // 60}:{k % 60:02d}（PWR_SW 自動救中）")
        else:
            self.v_hang_left.set(f"已等 {k // 60}:{k % 60:02d}／最多 {self._hang_wait_s / 60:g} 分")
        w.after(1000, self._hang_tick)

    def _hang_note(self, msg):
        try:
            if getattr(self, "_hang_win", None) is not None:
                self.v_hang_msg.set(msg)
        except (tk.TclError, AttributeError):
            pass

    def _host_off_known(self):
        """0.122：程式知道主機關著（長按強制關機／OS 關機做完，之後還沒開機）而且現在沒連線 → (time.time(), 原因)；否則 None"""
        from . import hostpower as HP
        off = HP.host_known_off()
        if off is None:
            return None
        alive = self._host_alive_fn()
        try:
            if alive is not None and alive():
                HP.mark_host_on()
                return None
        except Exception:  # noqa: BLE001
            pass
        return off

    def _ask_long_when_off(self, off, parent=None):
        """0.122（12-11 實機 08:56:41：自動救剛長按關掉主機，又手動長按 10 s → 主機先開機、約 4 s 後被強制關，
        AM5 記憶體 training 被打斷 → 之後開機都停在 Q-code 29 好幾分鐘）→ 主機關著時按「長按」先問。
        → True 改按短按開機／False 照樣長按／None 都不按"""
        from tkinter import messagebox
        from . import hostpower as HP
        t, why = off
        hh = time.strftime("%H:%M:%S", time.localtime(t))
        return messagebox.askyesnocancel(
            "測試主機應該是關著的",
            f"{hh} {why}之後還沒開機，測試主機現在應該是關著的。\n\n"
            f"關著的時候長按（按住 {HP.PWRSW_LONG_S:g} 秒）＝主機先開機、約 4 秒後又被強制關掉，"
            "會打斷記憶體 training（下次開機會停在 Q-code 29 好幾分鐘）。\n\n"
            f"・是（Yes）：改成短按 {HP.PWRSW_SHORT_S:g} 秒開機（建議）\n"
            "・否（No）：照樣長按（確定主機其實是開著卡住：螢幕有畫面、風扇在轉）\n"
            "・取消（Cancel）：都不按",
            icon="warning", default="yes", parent=parent or self)

    def _hang_press(self, kind):
        """暫停視窗的 PWR_SW 長按／短按（背景執行，按的時候兩顆按鈕先停用）"""
        from . import hostpower as HP
        if kind == "long":
            off = self._host_off_known()
            if off is not None:
                hw = getattr(self, "_hang_win", None)
                top = False
                try:                                    # 暫停視窗是 topmost → 先放下來，問題視窗才不會被蓋住
                    if hw is not None and hw.winfo_exists():
                        top = bool(hw.attributes("-topmost"))
                        hw.attributes("-topmost", False)
                        hw.lower()
                except tk.TclError:
                    hw = None
                try:
                    ans = self._ask_long_when_off(off, parent=hw)
                finally:
                    try:
                        if hw is not None and hw.winfo_exists():
                            hw.lift()
                            if top:
                                hw.attributes("-topmost", True)
                    except tk.TclError:
                        pass
                if ans is None:
                    self.log("⏻ 主機應該關著 → 手動長按取消（都不按）")
                    self._hang_note("已取消：主機應該是關著的，要開機請按「短按（開機）」")
                    return
                if ans:
                    self.log("⏻ 主機應該關著 → 手動長按改成短按（開機），不會開機後又被強制關")
                    kind = "short"
                else:
                    self.log("⚠ 主機應該關著，使用者確定照樣長按（主機開著卡住）")
        secs = HP.PWRSW_LONG_S if kind == "long" else HP.PWRSW_SHORT_S
        what = f"長按 {secs:g} s（強制關機）" if kind == "long" else f"短按 {secs:g} s（開機）"
        ch, wr = self.v["rl_sw_ch"].get(), self.v["rl_sw_wr"].get()
        btns = list(getattr(self, "_hang_btns", []))

        def ui(msg, done):
            try:
                self.v_hang_msg.set(msg)
                for b in btns:
                    if b.winfo_exists():
                        b.state(["!disabled"] if done else ["disabled"])
            except (tk.TclError, AttributeError):
                pass
            self.v_status.set(msg)
        ui(f"⏻ 手動 PWR_SW {what}中…", False)
        took = self._hang_take_over(f"手動按 PWR_SW {what}")        # 0.114：自動救中按 → 自動救停下來
        self.log(f"⏻ 手動 PWR_SW {what}（暫停等主機" + ("；已停止自動救" if took else "") + "）")
        if self.demo:
            self.log(f"⏻（示範）PWR_SW {what}")
            ui(f"✓（示範）PWR_SW {what}", True)
            return
        L = self.pclink
        if L is None:
            ui("✗ 沒有 All in Test 共用設定（繼電器裝置）", True)
            return

        def job():
            try:
                msg = "✓ " + HP.pwrsw_press(L.S, ch, wr, secs) + ("；主機連回後自動繼續" if kind == "short" else f"；至少等 {HP.PWRSW_MIN_OFF_S:g} s 再按短按開機（太快會自動等滿）")
            except HP.RelayBusy as e:
                msg = f"⏳ {e}"
            except Exception as e:  # noqa: BLE001
                msg = f"✗ PWR_SW {what}失敗：{e}"
            self.log(msg)
            self.q_ui.put(("call", lambda: ui(msg, True)))
        threading.Thread(target=job, daemon=True).start()

    def _hang_close(self):
        w, self._hang_win = getattr(self, "_hang_win", None), None
        if w is not None:
            try:
                w.destroy()
            except tk.TclError:
                pass

    def _host_reboot_now(self):
        """⏻ 重開主機…：確認後背景重開，回來自動 rescan"""
        from tkinter import messagebox
        if self.cap is not None and self.cap.running:
            self.v_status.set("擷取中不能手動重開主機（認碟關卡會自動重開）")
            return
        if getattr(self, "_reboot_busy", False):          # 0.113（12-10 16:22：兩次重開疊在一起）→ 一次只跑一個
            self.v_status.set("⏳ 測試主機正在重開，等這次做完再按")
            return
        fn = self._host_reboot_fn()
        if fn is None:
            self.v_status.set("✗ 不能重開：④ PWR_SW 繼電器通道沒設，或測試主機自動連線沒有啟動")
            return
        how = "OS 關機 → PWR_SW 短按開機（主機沒連著 → PWR_SW 長按強制關機）"
        if not messagebox.askyesno("重開測試主機", f"{how}？\n"
                                   "（DUT 的 VIN 不動；主機上沒存的資料會不見）", parent=self):
            return
        self.v_status.set("⏻ 測試主機重開中…")
        self._reboot_busy = True

        def job():
            try:
                ok, msg = fn(self.log, None)
            except Exception as e:  # noqa: BLE001
                ok, msg = False, f"重開失敗：{type(e).__name__}: {e}"
            finally:
                self._reboot_busy = False
            self.log(("✓ " if ok else "✗ ") + msg)
            self.q_ui.put(("status", ("✓ " if ok else "✗ ") + msg))
            if ok:
                self.q_ui.put(("call", self._nvme_now))
        threading.Thread(target=job, daemon=True).start()

    def _host_shutdown_fn(self):
        """0.123 → fn(log, stop_evt) → (成功, 說明)；沒有測試主機連線元件 → None"""
        if self.demo:
            def sim(log, stop_evt):
                log("⏻（示範）OS 正常關機")
                return True, "（示範）測試主機已關機"
            return sim
        L = self.pclink
        if L is None:
            return None
        from . import hostpower as HP
        sw, sw_wr = self._reboot_sw_ch(), self.v["rl_sw_wr"].get()
        return lambda log, stop_evt: HP.pwrsw_shutdown(L.S, L.linux_state, sw, sw_wr, link=L, log=log, stop_evt=stop_evt)

    def _host_shutdown_now(self):
        """0.123（12-11 使用者：「再加一個關機」）⏻ 關機…：確認後背景關機（OS 正常關機；沒連著 → 長按強制關機）"""
        from tkinter import messagebox
        if self.cap is not None and self.cap.running:
            self.v_status.set("擷取中不能手動關機（先按「■ 停止」）")
            return
        if getattr(self, "_reboot_busy", False):
            self.v_status.set("⏳ 測試主機正在重開／關機，等這次做完再按")
            return
        off = self._host_off_known()
        if off is not None:
            hh = time.strftime("%H:%M:%S", time.localtime(off[0]))
            self.log(f"⏻ 關機：測試主機已經關著（{hh} {off[1]}之後還沒開機）→ 不用再關")
            messagebox.showinfo("測試主機已經關著",
                                f"{hh} {off[1]}之後還沒開機，測試主機應該已經是關著的，不用再關。\n\n"
                                "（關著的時候按住電源鍵，會先開機再被強制關機）\n"
                                "要開機 → 💡 PWR_SW（短按）或「⏻ 重開主機…」", parent=self)
            return
        fn = self._host_shutdown_fn()
        if fn is None:
            self.v_status.set("✗ 不能關機：測試主機自動連線沒有啟動")
            return
        alive = self._host_alive_fn()
        try:
            host_on = bool(alive()) if alive is not None else False
        except Exception:  # noqa: BLE001
            host_on = False
        how = ("OS 正常關機（Linux systemctl poweroff／Win11 shutdown）" if host_on else
               "測試主機沒連線 → PWR_SW 長按 10 s 強制關機")
        if not messagebox.askyesno("關閉測試主機", f"{how}？\n（DUT 的 VIN 不動；主機上沒存的資料會不見）\n\n"
                                   "要開機 → 💡 PWR_SW（主機關著時是短按）或「⏻ 重開主機…」", parent=self):
            return
        self.v_status.set("⏻ 測試主機關機中…")
        self._reboot_busy = True

        def job():
            try:
                ok, msg = fn(self.log, None)
            except Exception as e:  # noqa: BLE001
                ok, msg = False, f"關機失敗：{type(e).__name__}: {e}"
            finally:
                self._reboot_busy = False
            self.log(("✓ " if ok else "✗ ") + msg)
            self.q_ui.put(("status", ("✓ " if ok else "✗ ") + msg))
        threading.Thread(target=job, daemon=True).start()

    # ---- 測試主機（u2core.pclink：Windows w2agent／Linux u2agent，開程式自動連線）
    def _host_start(self):
        """實機：拿 All in Test 共用的 pclink（設定在 %APPDATA%/U2TestSuite/shared.json）→ 背景自動連線。示範：不連。"""
        if self.demo:
            self.v_host_name.set("Linux · 模擬")
            self.st_var["Host"].set("")
            self.rows["Host"].dot.set(PASS_C[0])
            self.v_host_line.set(self._host_line_text("ok"))
            self.after(200, self._host_os_fetch)
            return
        try:
            from u2core import pclink
            L = pclink.get(self)
            L.S.sim.set(False)
            L.S.any_running = lambda: False          # 擷取中也要自動重連（DUT 斷電不影響測試主機）
            self.pclink = L
            L.auto_connect(self)
            L.start_autolink()
        except Exception as e:  # noqa: BLE001
            self.pclink = None
            self.st_var["Host"].set(f"⚠ 無法啟動自動連線：{str(e).splitlines()[0][:80] if str(e) else type(e).__name__}")
            self.log(f"⚠ 測試主機自動連線啟動失敗：{type(e).__name__}: {e}")
            return
        self.after(500, self._host_tick)

    def _host_text(self):
        L = self.pclink
        try:
            from u2core import agenticon as AI
            return AI.chip_text(L)
        except Exception:  # noqa: BLE001
            st = L.linux_state() if L is not None else "off"
            return {"ok": "測試主機已連線", "lost": "測試主機斷線（重新連線中）"}.get(st, "測試主機未連線")

    def _host_tick(self):
        """每秒更新 ① 測試主機燈與 ④ 主機列（主執行緒；只讀 pclink 狀態，不做 I/O）"""
        L = self.pclink
        if L is None:
            return
        try:
            st = L.linux_state()
            txt = self._host_text()
            self.v_host_name.set(txt.split(" · ")[0] if st == "ok" else "測試主機")
            self.st_var["Host"].set({"ok": txt.partition(" · ")[2], "lost": "⚠ 斷線，重新連線中"}.get(st, "等開機／自動連線中…"))
            self.rows["Host"].dot.set(PASS_C[0] if st == "ok" else FAIL_C[0] if st == "lost" else "#8C959F")
            try:
                where = L.where()
            except Exception:  # noqa: BLE001
                where = ""
            self.v_host_line.set(self._host_line_text(st, txt))   # 0.142：連上只寫作業系統；沒連上寫狀態
            if st != getattr(self, "_host_last", None):
                self._host_last = st
                if st == "ok":
                    self._host_os_fetch()                  # 連上（含重連／換主機）→ 讀作業系統資訊
                    try:                                   # 0.123：連著 = 開著（清掉「主機關著」；使用者自己按電源鍵開機也算）
                        from . import hostpower as _HP
                        _HP.mark_host_on()
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    self._host_os = None
                self.log(f"測試主機：{txt}" + (f"（{where}）" if where else ""))
                self._nvme_auto_changed()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.after(1000, self._host_tick)
        except tk.TclError:
            pass

    def _host_line_text(self, st=None, txt=None):
        """0.142（12-16 使用者：「電腦主機資訊只要顯示作業系統是那個即可（連線成功顯示）」）：④ 測試主機列只寫作業系統。
        連上 →「✓ Ubuntu 24.04.1 LTS」／「✓ Windows 11 Pro 24H2」（/etc/os-release、@sysinfo 讀到前先寫 Linux／Win11）；
        沒連上 → 連線狀態（不寫作業系統）"""
        if self.demo:
            osn = (getattr(self, "_host_os", None) or {}).get("os")
            return f"✓ {osn}（示範）" if osn else "模擬測試主機（示範）"
        if st is None:
            try:
                st = self.pclink.linux_state() if self.pclink is not None else "off"
            except Exception:  # noqa: BLE001
                st = "off"
        if st != "ok":
            return "⚠ 斷線，重新連線中…" if st == "lost" else "等開機／自動連線中…"
        osn = (getattr(self, "_host_os", None) or {}).get("os")
        if not osn:
            try:
                from u2core import agenticon as AI
                osn = AI.chip_text(self.pclink, short=True)
            except Exception:  # noqa: BLE001
                osn = str(txt or "").split(" · ")[0]
        return f"✓ {osn or '已連線'}"

    def _host_line_tip(self):
        """主機列提示：agent 版本、連線方式、核心、主機名稱、CPU、主機板（主機列本身只寫作業系統）"""
        from . import nvmehost as NH
        out = []
        try:
            out.append(self._host_text() if not self.demo else "模擬測試主機（示範）")
            if self.pclink is not None and not self.demo:
                w = self.pclink.where()
                if w:
                    out.append(f"連線：{w}")
        except Exception:  # noqa: BLE001
            pass
        out += [f"{k}：{v}" for k, v in NH.os_rows(getattr(self, "_host_os", None))]
        return "\n".join(out) or "測試主機未連線"

    def _host_tip_text(self):
        if self.demo:
            return "示範：模擬測試主機"
        L = self.pclink
        if L is None:
            return "測試主機自動連線沒有啟動（找不到 All in Test 的 u2core.pclink）"
        try:
            note = getattr(L, "autolink_note", "") or ""
            return f"{self._host_text()}\n{L.where()}" + (f"\n{note}" if note else "") + \
                "\n開程式自動連線：ETH 優先 → USB 序列；設定與 Token 跟 All in Test 共用"
        except Exception:  # noqa: BLE001
            return self._host_text()

    def _host_pair(self):
        if self.demo or self.pclink is None:
            return
        try:
            from u2core import pclink
            L = self.pclink
            pclink.ssh_once_dialog(L, L.cfg().get("agent_net_host") or "")
        except Exception as e:  # noqa: BLE001
            self.v_status.set(f"✗ 配對視窗開不起來：{e}")

    def _pson_ch(self):
        """ATX PS_ON# 在繼電器板哪一路（All in Test 共用設定 spor.relay_ch，SPOR／PWRDIS／主機當機救回用；本工具不切）→ int"""
        try:
            from u2core import usbrelay as UR
            dflt = UR.PSON_CH
        except Exception:  # noqa: BLE001
            dflt = PSON_CH_DEF
        try:
            return int(float(self._chamS().tab_var("spor", "relay_ch", str(dflt)).get()))
        except Exception:  # noqa: BLE001
            return dflt

    def _relay_ch_check(self):
        """0.120（12-11 使用者：「PWR SW 沒反應」→ 單 port 繼電器、UI 還選 CH2）：開始擷取前看繼電器板有幾路。
        只有 1 路、選的不是 CH1 → 自動改 CH1（log 寫一行）；2 路以上但選太大 → log 寫要改哪一路。連不上 → 不管（照舊流程處理）"""
        from . import hostpower as HP
        ch = HP.ch_override(self.v["rl_sw_ch"].get())
        if ch is not None and ch == self._pson_ch():     # 0.142：PWR_SW 跟 PS_ON# 同一路 → 按電源鍵會讓主機整台斷電
            self.log(f"⚠ ④ PWR_SW 選 CH{ch}，這一路是 All in Test 的 PS_ON#（4 路板：CH{self._pson_ch()} PS_ON#、"
                     f"CH{PWRSW_CH_DEF} PWR_SW）→ 請改回 CH{PWRSW_CH_DEF}")
        if self.demo or self.pclink is None or ch is None:
            return None
        try:
            r = HP.open_relay(self.pclink.S, ch, self.v["rl_sw_wr"].get() or "NO")
        except HP.RelayChannelError as e:
            if e.nch == 1:
                self._relay_ch_fix(1)
                self.log(f"↻ 繼電器板只有 1 路，PWR_SW 原本選 CH{ch} → 自動改 CH1")
                return 1
            self.log(f"⚠ {e}")
            return None
        except Exception:  # noqa: BLE001
            return None
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
        return ch

    def _nvme_cfg(self):
        if not self.v["nvme_on"].get():
            return {}
        self._relay_ch_check()                         # 0.120：PWR_SW 通道超過繼電器板路數 → 先改好再建自動重開／救主機
        try:
            wait = float(self.v["nvme_wait"].get() or 2)
        except ValueError:
            wait = 2.0
        host = "模擬測試主機" if self.demo else self._host_text()
        if not self.demo and self.pclink is not None:
            try:
                host += f"（{self.pclink.where()}）"
            except Exception:  # noqa: BLE001
                pass
        env = getattr(self, "env", None)
        return {"on": True, "sim": bool(self.demo), "agent": self.pclink, "host": host, "wait_s": wait,
                "vendor_temps": bool(env is not None and env.vendor_on()),   # 0.143：SMART 表勾 SoC／NAND → 送 0xF2
                # 勾「認到才跑」就一定要 rescan（不然沒勾「自動 rescan 判定」時認碟關卡會整個被跳過）
                "auto": bool(self.v["nvme_auto"].get() or self.v["nvme_gate"].get()), "settle_s": self.v["nvme_settle"].get(),
                "timeout_s": self.v["nvme_timeout"].get(), "retries": self.v["nvme_retries"].get(),
                "expect": self.v["nvme_expect"].get().strip(), "stop_on_drop": bool(self.v["nvme_stop_drop"].get()),
                "remove_first": bool(self.v["nvme_remove"].get()),
                "gate": bool(self.v["nvme_gate"].get()), "gate_s": self.v["nvme_gate_s"].get(),
                "reboot": self._host_reboot_fn() if self.v["nvme_reboot"].get() else None,
                "reboot_each": self._host_reboot_fn() if self.v["nvme_reboot_each"].get() else None,
                "alive": self._host_alive_fn(),             # 12-09：主機卡住暫停 → 等連回自動繼續
                "pwrsw": self._pwrsw_fn(),                  # 12-09：PWR_SW 繼電器自動救主機
                "relay_health": self._relay_health_fn(),    # 0.113：救不回時讀回繼電器板（寫 log）
                "dut_on": "boot" if self.v["nvme_dut_on_v2"].get() == DUT_ON[1] else "off",
                "gate_fail": "stop" if self.v["nvme_gate_fail"].get() == GATE_FAIL[1] else "next",
                "pre": bool(self.v["nvme_gate"].get()),     # 12-02：開始前也先認碟
                "host_os": dict(getattr(self, "_host_os", None) or {}),   # 報告「測試主機」段：作業系統等
                "fail_rate": getattr(self, "_nvme_fail_rate", 0.0), "sim_seq": getattr(self, "_nvme_sim_seq", "")}

    # ------------------------------------------------------------------ 右欄：兩台實圖 ＋ 擷取結果
    def _right_card(self, key, title, default_open=True, weight=1.0):
        from .foldui import FoldCard
        c = FoldCard(self.right_stack, key, title, store=self.ui_store, default_open=default_open,
                     tip=getattr(self, "Tip", None))
        self.right_stack.add(c, weight=weight)
        self.folds[key] = c
        return c.body

    def _monitor(self, body):
        from .foldui import SashStack
        try:
            body.right_nb.pack_forget()
        except tk.TclError:
            pass
        stack = SashStack(body.right, store=self.ui_store, group="right", defaults={"shots": 3.0, "railt": 1.6, "nvme": 1.0})
        stack.pack(fill="both", expand=True, padx=(6, 0))
        self.right_stack = stack
        rf = self._right_card("shots", "波形", default_open=True, weight=3.4)   # 12-09「右側視窗再簡化」：標題縮短
        tb = ttk.Frame(rf)
        tb.pack(fill="x")
        # 2026-12-02 使用者：「這個 UI 要把整個 waveform 放至整個頁面，正確觀察區域（auto scale）」
        # 「WR8208 那支 GitHub 程式有這個波形呈現功能」→ 預設看 PC 畫的波形（waveview）；實機畫面切換看
        self.v_view = tk.StringVar(self, value="波形")
        self.view_btns = {}
        for key, txt in (("波形", "〰 波形"), ("實機", "📷 實機畫面"), ("設計", "📐 PJ2 設計對照")):
            b = tk.Button(tb, text=txt, font=(self.fam, 10, "bold"), bd=2, relief="raised", cursor="hand2", padx=10,
                          command=lambda key=key: self._pick_view(key))
            b.pack(side="left", padx=(0, 4))
            self.view_btns[key] = b
        # 12-09 使用者：「可以把右側視窗再簡化」→「更新／即時更新」只對 📷 實機畫面有用 → 只在實機畫面時顯示
        self.shot_opts = ttk.Frame(tb)
        ttk.Label(self.shot_opts, text="　更新").pack(side="left")
        ttk.Combobox(self.shot_opts, textvariable=self._sv("shot_every", "1 s"), values=["手動", "0.5 s", "1 s", "2 s", "5 s"],
                     state="readonly", width=6).pack(side="left", padx=2)
        cb_live = ttk.Checkbutton(self.shot_opts, text="即時更新", variable=self._bv("live", True))
        cb_live.pack(side="left", padx=6)
        self.Tip(cb_live, "📷 實機畫面每隔「更新」秒讀一次兩台 SCREEN_DUMP；擷取中自動暫停")
        from .waveview import WaveView
        self.wave = WaveView(rf, fam=self.fam, tip=self.Tip)
        self.wave.v_info.set("")                       # 12-09 簡化：畫布中間已經有「擷取後這裡顯示…」，上面不再重複
        # 2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示方便與實際對照）」
        self.design_box = tk.Frame(rf, bg="#FFFFFF")
        self.design_img = tk.Label(self.design_box, bg="#FFFFFF", anchor="n")
        self.design_img.pack(fill="both", expand=True)
        self._design_src = None
        self.design_box.bind("<Configure>", lambda _e: self.after_idle(self._fit_design))
        self.Tip(self.view_btns["設計"], "PJ2-GW3T84P（M.2 3.3 V）設計：每個 rail 的電壓 typ／min–max、RT5147 POR 上電時間槽（以 CORE 開始為 0）、"
                                        "soft-start；擷取後疊上實測（虛線）並列實測穩定平均 V、開始時間、SS 對照。"
                                        "設計值讀 Autotest_tool（dut_power M.2 設計表、u2core.designspec），非正式規格")
        self.shot_box = ttk.Frame(rf)
        hd = tk.Frame(self.shot_box, bg=self.head_c)
        hd.pack(fill="x", pady=(4, 0))
        self.lb_head = tk.Label(hd, text="", bg=self.head_c, fg="white", font=(self.fam, 10, "bold"), anchor="w", justify="left")
        self.lb_head.pack(side="left")
        TF.autowrap(self.lb_head, pad=16, siblings=True)
        self.shot_area = tk.Frame(self.shot_box, bg="#000000")
        self.shot_area.pack(fill="both", expand=True)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        self.shots = {m: {"src": os.path.join(here, f"placeholder_{m}.png")} for m in (SLAVE_DEF, MASTER_DEF)}
        self.stack_lab = tk.Label(self.shot_area, bg="#000000", bd=0, highlightthickness=0)
        self.stack_lab.grid(row=0, column=0, sticky="nsew")
        self.shot_area.columnconfigure(0, weight=1)
        self.shot_area.rowconfigure(0, weight=1)
        self.stack_tk = None
        self.shot_area.bind("<Configure>", lambda _e: self.after_idle(self._fit_shots))
        self._pick_view("波形")
        self._rail_card(self._right_card("railt", "Rail 時序（平均）", default_open=True, weight=1.6))
        # 2026-12-02 使用者：「擷取結果 這個可以刪了，不用在 UI show」→ 不放卡片；文字照記（不 pack），報告／資料夾不變
        self.saved_txt = tk.Text(self, font=("Consolas", 9), height=6, relief="flat", wrap="none")
        self._head_text()
        self.after(50, self._fit_shots)

    def _rail_card(self, f):
        """2026-12-02 使用者：「再多一個表格整理：各 rail rise/fall time/each rail delta time, mean」
        每次擷取後更新：本次值＋這次連續擷取的平均（ms）；完整的平均／最小／最大／次數存 rail_時序整理.csv"""
        from . import railstat as RS
        from .rails import kind
        tb = ttk.Frame(f)
        tb.pack(fill="x")
        ttk.Label(tb, text="Δt 參考").pack(side="left")
        refs = [n for m in (SLAVE_DEF, MASTER_DEF) for n in NAMES[m] if kind(n) != "current"]
        cb = ttk.Combobox(tb, textvariable=self._sv("ref", "VIN"), values=refs, state="readonly", width=8)
        cb.pack(side="left", padx=4)
        self.Tip(cb, "Δt = 該 rail 上／下電時間（高門檻穿越；RSTn／BUSPG 用邏輯門檻）− 參考 rail。改了下一次開始擷取生效")
        self.v_rail_note = tk.StringVar(self, value="V、ms；擷取後更新")
        lb_rn = ttk.Label(tb, textvariable=self.v_rail_note, style="U.Muted.TLabel", justify="left")
        lb_rn.pack(side="left", padx=8)
        TF.autowrap(lb_rn, pad=16, siblings=True)           # 右欄窄（非 1920 寬）時換行，不切字
        self.Tip(lb_rn, "電壓 V、時間 ms；Rise／Fall = 10 % ↔ 90 %；每格是這次連續擷取的平均。"
                        "每次的值、最小／最大存 rail_時序整理.csv")
        tbox, tv = TF.scrolled(f, columns=RS.COLS, show="headings", height=8)
        # 12-09 使用者：「可以把右側視窗再簡化」→ 畫面只顯示平均（本次值欄藏起來；資料照填，csv／報告不變），不用橫捲
        tv.configure(displaycolumns=RAIL_SHOW)
        for c, h in zip(RS.COLS, RS.HEAD):
            tv.heading(c, text=RAIL_HEAD.get(c, h))
            tv.column(c, width=52, minwidth=40, anchor="w" if c in ("rail", "示波器") else "e", stretch=True)
        tv.tag_configure("SLV", background="#F3FAFD")
        tbox.pack(fill="both", expand=True, pady=(4, 0))
        self.tv_rail = tv

    def _rail_fill(self, rows, n_up=None, n_dn=None):
        tv = self.tv_rail
        tv.delete(*tv.get_children())
        for r in rows or []:
            tv.insert("", "end", values=list(r[:1]) + [r[1].replace(" ", "")] + list(r[2:]), tags=("SLV",) if r[1].startswith("輔") else ())
        if n_up is not None:
            self.v_rail_note.set(f"V、ms；平均 上電 {n_up}／下電 {n_dn} 次")

    def _head_text(self):
        sl = {"POS": "↑", "NEG": "↓", "EITHER": "↕"}.get(self.v["trig_slope"].get(), "")
        self.lb_head.configure(text=f"  上：輔 SLAVE HDO6104B（EXT）　／　下：主 MASTER 8208HD（{self.v['trig_src'].get()} {sl} "
                                    f"{self.v['trig_level'].get()} V）" + ("　示意圖（未連實機）" if self.demo else ""))

    def _pick_view(self, key):
        """右上：〰 波形（PC 畫、整頁自動縮放）／📷 實機畫面（兩台 SCREEN_DUMP）／📐 PJ2 設計對照（圖）"""
        self.v_view.set(key)
        boxes = {"波形": self.wave, "實機": self.shot_box, "設計": self.design_box}
        if key == "實機":
            self.shot_opts.pack(side="left")
        else:
            self.shot_opts.pack_forget()
        for k, b in boxes.items():
            if k != key:
                b.pack_forget()
        boxes[key].pack(fill="both", expand=True, pady=(4, 0))
        wave = key != "實機"
        if key == "設計":
            if not self._design_src:
                self._design_make()
            self.after_idle(self._fit_design)
        for k, b in self.view_btns.items():
            sel = k == key
            b.configure(bg=self.head_c if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", activebackground=self.head_c if sel else "#eaeef2")
        if not wave:
            self.after_idle(self._fit_shots)

    def _design_make(self):
        """還沒擷取 → 只畫設計（存到設定資料夾）"""
        from . import designref as DR
        try:
            import tempfile
            self._design_src = DR.png(os.path.join(tempfile.gettempdir(), "ScopeWaveSaver_PJ2設計對照.png"),
                                      title="（還沒擷取：只有設計值）")
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ PJ2 設計對照圖：{type(e).__name__}: {e}")

    def _fit_design(self):
        """設計對照圖縮放到框（等比例）"""
        if getattr(self, "_right_off", False):            # 0.117 右半部拿掉：不畫
            return
        p = self._design_src
        w, h = self.design_box.winfo_width(), self.design_box.winfo_height()
        if not p or not os.path.isfile(p) or w < 50 or h < 50:
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(p)
            k = min(w / im.width, h / im.height)
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            self._design_tk = ImageTk.PhotoImage(im)
            self.design_img.configure(image=self._design_tk)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ PJ2 設計對照圖顯示：{type(e).__name__}: {e}")

    def _wave_show(self, d):
        """擷取完成 → 波形檢視（輔在上、主在下；名稱、單位照通道設定）"""
        if getattr(self, "_right_off", False):            # 0.117 右半部拿掉：不畫
            return
        waves = d.get("waves") or {}
        traces = []
        names = getattr(self, "_names_now", None) or NAMES          # 0.117：這輪的名稱（Test ID 13 輔 C4 = PWRDIS）
        for m in (SLAVE_DEF, MASTER_DEF):
            for i in range(NCH[m]):
                w = waves.get((m, i + 1))
                if w is None:
                    continue
                nm = names.get(m, NAMES[m])[i]
                traces.append((nm, "A" if nm in UNIT_A else "V", w[0], w[1]))
        if traces:
            self.wave.set_waves(traces, title=f"#{d.get('seq', '')} {d.get('time', '')}")

    def _fit_shots(self):
        if getattr(self, "_right_off", False):            # 0.117 右半部拿掉：不縮圖
            return
        from PIL import Image, ImageTk
        from . import composite as CP
        W, H = max(self.shot_area.winfo_width(), 100), max(self.shot_area.winfo_height(), 100)
        try:
            s_ = Image.open(self.shots[SLAVE_DEF]["src"]).convert("RGB")
            m_ = Image.open(self.shots[MASTER_DEF]["src"]).convert("RGB")
        except OSError:
            return
        im = CP.stack(s_, m_, SLAVE_DEF, MASTER_DEF, legend="", tags=("輔 SLAVE", "主 MASTER"))
        im = im.crop((0, 34, im.width, im.height))
        k = min(W / im.width, H / im.height)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        self.stack_tk = ImageTk.PhotoImage(im)
        self.stack_lab.configure(image=self.stack_tk)

    def save_dir(self):
        base = self.v["folder"].get().strip()
        if not base or not os.path.isdir(os.path.dirname(base.rstrip("\\/")) or "."):
            base = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
        name = "_".join(x for x in (self.v["prefix"].get().strip(), _dt.datetime.now().strftime("%Y%m%d_%H%M%S")) if x)
        return os.path.join(base, name)

    def do_save(self, folder=None):
        """📷 存上下實圖：上下無縫一張 ＋ 兩台原始實圖"""
        import shutil
        from . import composite as CP
        d = folder or self.save_dir()
        os.makedirs(d, exist_ok=True)
        sp, mp = self.shots[SLAVE_DEF]["src"], self.shots[MASTER_DEF]["src"]
        out = os.path.join(d, f"畫面_{CP.LAYOUTS['stack']}.png")
        CP.save(out, "stack", sp, mp, right=self._trig_text(), legend=self._legend(), slave_model=SLAVE_DEF, master_model=MASTER_DEF)
        saved = [out]
        for m, role in ((SLAVE_DEF, "輔"), (MASTER_DEF, "主")):
            dst = os.path.join(d, f"{role}_{m}_實圖.png")
            shutil.copyfile(self.shots[m]["src"], dst)
            saved.append(dst)
        self.last_saved = saved
        self.saved_txt.insert("end", f"📷 {d}\n" + "".join(f"    {os.path.basename(p)}\n" for p in saved))
        self.saved_txt.see("end")
        self.log(f"📷 存上下實圖 → {d}")
        return saved

    # ------------------------------------------------------------------ 連線
    def _make_links(self):
        from .lecroy import LeCroyScope, SimBus, SimScope
        from .link import Link
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        if self.demo:
            self.bus = SimBus()
        self._snap()
        for m in (MASTER_DEF, SLAVE_DEF):
            addr = self.v[f"addr_{m}"].get()
            if self.demo:
                fac = (lambda m=m, a=addr: SimScope(a, m, bus=self.bus, png=os.path.join(here, f"placeholder_{m}.png")))
            else:
                fac = (lambda m=m, a=addr: LeCroyScope(a, m, log=self.log, timeout_ms=20000))
            self.links[m] = Link(m, fac, log=self.log, on_state=lambda *a: self.q_ui.put(("link",) + a), on_setup=self._bg_setup)
            self.links[m].start()
        from .n6705 import N6705, SimN6705
        addr = self.v["addr_N6705"].get()
        fac = (lambda: SimN6705(addr, bus=self.bus)) if self.demo else (lambda: N6705(addr, log=self.log))
        self.psu = Link("N6705", fac, log=self.log, on_state=lambda *a: self.q_ui.put(("link",) + a),
                        on_setup=self._psu_setup, name="N6705")
        self.psu.start()
        self.fg_link = None                          # 0.144 Test ID 7：T3AFG 選 Test ID 7 才連（_fg_start）
        if self.v["arb_tpl"].get() == "SV7":
            self._fg_start()
        self._host_start()                           # 測試主機（w2agent／u2agent）開程式就自動連線
        if self.v["nvme_on"].get() and self.demo:
            self.after(300, self._nvme_now)
        self.after(1500, self._live_tick)

    def _fg_start(self, restart=False):
        """0.144 Test ID 7：T3AFG 背景連線（示範 → SimT3AFG，輸出 ON 時在模擬示波器的 VIN 疊正弦）"""
        from . import noise7 as NZ
        from .link import Link
        ln = getattr(self, "fg_link", None)
        if ln is not None and not restart:
            ln._spawn()
            return ln
        if ln is not None:
            try:
                ln.close()
            except Exception:  # noqa: BLE001
                pass
        addr = self.v["addr_T3AFG"].get().strip() if "addr_T3AFG" in self.v else "AUTO"
        fac = (lambda: NZ.SimT3AFG(addr, log=self.log, bus=self.bus)) if self.demo else (lambda: NZ.T3AFG(addr, log=self.log))
        self.fg_link = Link("T3AFG", fac, log=self.log, on_state=lambda *a: self.q_ui.put(("link",) + a),
                            on_setup=self._fg_setup, name="T3AFG")
        self.fg_link.start()
        return self.fg_link

    def _fg_setup(self, dev, first):
        """T3AFG 連線 / 重連後：輸出確認 OFF（open 已送）→ 對時（u2core.timesync：手冊有指令才送）"""
        from .link import is_link_error
        tag = "" if first else "（重連後）"
        try:
            st = dev.output_state()
            self._bg("T3AFG", "輸出確認 OFF" + tag, st is not True, "讀回 OFF" if st is False else "讀不到輸出狀態" if st is None else "仍是 ON")
            from u2core import timesync
            msg = timesync.sync(dev.q, dev.w, dev.idn)
            self._bg("T3AFG", "對時（中控電腦時間）" + tag, "失敗" not in msg and "未當成成功" not in msg, msg)
        except Exception as e:  # noqa: BLE001
            if is_link_error(e):
                raise
            self._bg("T3AFG", "連線設定" + tag, False, f"{type(e).__name__}: {e}")

    def _psu_setup(self, dev, first):
        """N6705 連線 / 重連後：*CLS → 記下有模組的通道 → 對時（u2core.timesync）。不動輸出 / ARB（安全）"""
        from .link import is_link_error
        tag = "" if first else "（重連後）"
        try:
            dev.w("*CLS")
            from . import n6705 as N
            ch = N.installed_channels(dev)
            mods = N.module_models(dev, ch)
            self.q_ui.put(("mods", ch, mods))
            self._bg("N6705", "模組通道" + tag, True, "、".join(f"CH{c} {mods.get(c, '')}".strip() for c in ch))
            from u2core import timesync
            msg = timesync.sync(dev.q, dev.w, dev.idn)
            self._bg("N6705", "對時（中控電腦時間）" + tag, "失敗" not in msg and "未當成成功" not in msg, msg)
        except Exception as e:  # noqa: BLE001
            if is_link_error(e):
                raise
            self._bg("N6705", "對時（中控電腦時間）" + tag, False, f"{type(e).__name__}: {e}")

    def _snap(self):
        """背景執行緒會用到的 UI 值（主執行緒更新）"""
        self.snap = {"master": self.master_model.get(),
                     "names": {m: [(i + 1, NAMES[m][i]) for i in range(NCH[m])] for m in NCH}}

    def _bg(self, m, task, ok, msg=""):
        self.q_ui.put(("bg", m, task, ok, msg))

    def _bg_setup(self, dev, first):
        """連線 / 重連後背景自動：對時 → 主 / 輔同步 → bus name → （重連）上次套用的觸發 /（第一次）Auto scale"""
        from . import busname as BN
        from . import settings as ST
        from .link import is_link_error
        m = dev.model
        role = "master" if m == self.snap.get("master", MASTER_DEF) else "slave"
        tag = "" if first else "（重連後）"

        def step(task, fn):
            try:
                ok, msg = fn()
            except Exception as e:  # noqa: BLE001
                if is_link_error(e):
                    raise
                ok, msg = False, f"{type(e).__name__}: {e}"
            self._bg(m, task + tag, ok, msg)

        def clock():
            if dev.sim:
                return True, "模擬示波器：DATE 略過"
            from u2core.scopeext import set_clock
            msg = set_clock(dev.w, dev.q)
            if "✓" not in msg and "仍差" in msg:              # 示波器 Date/Time 被鎖（SNTP／權限）→ 不當錯誤
                import re as _re
                d = _re.search(r"仍差 ([+-]?[\d.]+) s", msg)
                return True, (f"示波器時鐘鎖住（差 {d.group(1)} s），不改；存檔時間一律用中控電腦" if d else
                              "示波器時鐘鎖住，不改；存檔時間一律用中控電腦")
            return ("✓" in msg), msg

        def sync():
            bad = ST.apply_sync(dev.w, dev.q, role)
            return not bad, "；".join(bad) or ("AUX OUT = TriggerOut" if role == "master" else "EX10 0.5 V ↑")

        def names():
            # 12-07 使用者：「示波器底下 ch name 沒改？」→ 通道名稱（Alias，畫面底下 descriptor／P 量測來源名稱）＋波形 Label
            # 兩個都寫（both），寫完讀回 Alias；不支援 Alias 或讀回不符 → 不再顯示 OK，紅字說哪一 CH
            if dev.sim:
                r = BN.set_names(dev.w, dev.q, self.snap["names"].get(m, []), mode="label", log=None)
                return True, f"模擬：{len(r['set'])} CH"
            r = BN.set_names(dev.w, dev.q, self.snap["names"].get(m, []), mode="both", log=None)
            if r.get("bad"):
                return False, "；".join(r["bad"][:3])
            if r.get("alias") is False:
                return False, f"這台 MAUI 不支援通道名稱（Alias）→ 只寫了波形 Label（{len(r['set'])} CH）"
            return True, "、".join(f"C{c}={n}" for c, n in r["set"])

        def pmeas():
            # 12-05 使用者：「實圖波形要開 P 一起抓」→ 一連上就把固定 P 開在兩台（8208HD Mean CH1–CH8；
            # 6104B Mean CH9–CH11、Rise VIN／VBUS、Δt VIN→VBUS）＋統計，📷 存上下實圖、實機畫面、擷取的實圖都有量測列
            from . import pmeas as PM
            slots = PM.parse(PM.fixed_rows(m), m, NCH.get(m, 8))
            try:                                          # 12-07：Mean 只算觸發後穩定段（開始擷取時再依觸發方向重設）
                from .capture import _tnum
                PM.apply_gate(slots, PM.mean_gate(_tnum(dev.q("TIME_DIV?")), _tnum(dev.q("TRIG_DELAY?")), "POS"))
            except Exception:  # noqa: BLE001
                pass
            bad = PM.setup(dev.w, None if dev.sim else dev.q, slots, PM.inst_max(m), log=None)
            return not bad, "；".join(bad[:3]) or "、".join(s_["label"].split(" ", 1)[1] for s_ in slots)

        step("對時（中控電腦時間）", clock)
        step("主 / 輔觸發同步", sync)
        step("bus name", names)
        step("P 量測（實圖一起顯示）", pmeas)
        cfg = self.last_trig.get(m)
        if cfg is not None:
            step("套用上次的觸發", lambda: (True, "；".join(ST.write_trigger(dev.w, dev.q, cfg["role"], cfg["trig"], cfg["timebase"]))
                                                 if not dev.sim else "模擬"))
        elif first:
            # 12-04 使用者：「請照目前儀器 H/V 設定值去設到 UI 內」→ 開程式連上不再 Auto scale（會蓋掉儀器上調好的 V/div），
            # 改成讀回兩台目前的 V/div／Offset（記住，強制擷取後還原用）＋主機 T/div／Delay → UI
            step("讀回 H/V 設定 → UI", lambda: self._read_hv(m, dev))

    def _on_link(self, m, state, detail):
        role = ("ARB 電源" if m == "N6705" else "Test ID 7 雜訊注入" if m == "T3AFG"
                else "MASTER 主" if m == self.master_model.get() else "SLAVE 輔")
        lb = self.bg_warn.get(m)
        if state == "up":
            self.st_var[m].set(f"已連線 · {role}")
            self.idn_var[m].set(detail)
            if lb is not None and lb.cget("text").startswith("⚠ USB"):
                lb.pack_forget()
        elif state == "connecting":
            self.st_var[m].set(f"{detail}… · {role}")
        else:
            self.st_var[m].set(f"⚠ 斷線 · {role}")
            if lb is not None:
                lb.configure(text=f"⚠ USB 中斷 — 背景重連中（{detail[:60]}）")
                lb.pack(side="left", padx=(8, 0))
        try:
            self.rows[m].dot.set("#999999" if state != "up" else PASS_C[0])
        except Exception:  # noqa: BLE001
            pass
        if m == "T3AFG" and self.v.get("arb_tpl") is not None and self.v["arb_tpl"].get() == "SV7":
            self._n7_text()
        if m not in ("N6705", "T3AFG") and not (self.cap and self.cap.running):
            self._sync_pill()
            ups = [k for k, ln in self.links.items() if ln.up]
            self.v_status.set("兩台已連線，待命" if len(ups) == 2 else
                              "、".join(f"{k} {'已連線' if self.links[k].up else '斷線 / 連線中'}" for k in self.links))

    def _sync_pill(self):
        """右上「主 / 輔觸發」：兩台都連上才是已同步；否則寫哪一台沒連上"""
        down = [m for m, ln in self.links.items() if not ln.up]
        try:
            if not down:
                self.lb_v.configure(text="已同步", fg=PASS_C[0], bg=PASS_C[1])
            else:
                self.lb_v.configure(text=("未連線" if len(down) == 2 else f"{down[0][:4]} 未連"), fg=ERR_C[0], bg=ERR_C[1])
        except tk.TclError:
            pass

    def sim_unplug(self, m, sec):
        if self.bus is not None:
            self.bus.unplug(m, sec)
            self.log(f"示範：模擬拔掉 {m} 的 USB {sec:g} s")

    # ------------------------------------------------------------------ UI 佇列
    def _pump(self):
        try:
            while True:
                it = self.q_ui.get_nowait()
                k = it[0]
                if k == "log_line":
                    self._log_line(it[1])
                elif k == "link":
                    self._on_link(*it[1:])
                elif k == "bg":
                    self.bg_result(*it[1:])
                elif k == "cap":
                    self._on_cap(it[1], it[2])
                elif k == "shots":
                    for m, p in it[1].items():
                        self.shots[m]["src"] = p
                    self._fit_shots()
                elif k == "psu_out":
                    on = it[1]
                    self._psu_state = "run" if on else "idle"
                    self.v_psu_bar.set("N6705 輸出：" + ("ON " + "、".join(self._ch_name(c) for c in on) if on else "全部 OFF"))
                elif k == "hostos":
                    self._host_os_show(it[1])
                elif k == "mods":
                    self._set_mods(it[1], it[2])
                elif k == "ps":
                    self.v_ps_read.set(it[1])
                elif k == "html":
                    self._on_html(it[1], it[2])
                elif k == "status":
                    self.v_status.set(it[1])
                elif k == "call":
                    it[1]()
                elif k == "nvme":
                    rows, note = it[1], it[2]
                    self.log(f"測試主機 NVMe rescan：{note}")
                    self._nvme_fill(rows)
        except queue.Empty:
            pass
        self.after(100, self._pump)

    # ------------------------------------------------------------------ 擷取
    def _capture_cfg(self, count=None):
        self._snap()
        nmr = self._names_cur()                          # 0.117：Test ID 13 輔 C4 = PWRDIS（探棒改勾 PWRDIS IO）
        self._names_now = nmr
        try:
            n = int(float(self.v["cap_n"].get())) if count is None else int(count)
        except ValueError:
            n = 1
        try:
            to = float(self.v["cap_to"].get() or 0)
        except ValueError:
            to = 0.0
        base = self.v["folder"].get().strip()
        if not base or not os.path.isdir(os.path.dirname(base.rstrip("\\/")) or "."):
            base = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
        try:
            tlv = float(self.v["trig_level"].get())
        except ValueError:
            tlv = self._trig_vnom(TRIG_NAME) * 0.5
        trig = {"src": self.v["trig_src"].get().split()[0], "level": tlv, "slope": self.v["trig_slope"].get()}
        force = True                                   # 12-07：沒觸發一律強制擷取存波形（勾選框拿掉）
        return dict(count=n, trig_timeout_s=to, base=base, prefix=self.v["prefix"].get().strip(),
                    chans={m: [(i + 1, nmr[m][i]) for i in range(NCH[m])] for m in NCH},
                    fmt={"png": True, "trc": self.v["fmt_trc"].get(), "csv": self.v["fmt_csv_v2"].get(), "npz": self.v["fmt_npz"].get()},
                    legend=self._legend(), trig=trig, trig_text=self._trig_text(), nvme=self._nvme_cfg(),
                    force_on_miss=force, autoscale_on_miss=force, autoscale=self._autoscale_plan(),
                    vhold={k: [dict(r) for r in v] for k, v in getattr(self, "scope_vhold", {}).items()}, ref=self.v["ref"].get() or "VIN",
                    timebase_text=f"{self.v['tdiv'].get()} s/div、Delay {self.v['delay'].get()} s", html=True,
                    dut=self.dut_manual(),
                    units={m: {i + 1: "A" for i in range(NCH[m]) if nmr[m][i] in UNIT_A} for m in NCH})

    def _autoscale_plan(self):
        """強制擷取後 Auto scale：電壓通道用標稱；VIN／VBUS 用這組 ARB 的最高電壓"""
        vtop = self._arb_vtop()
        try:                                        # 12-08：標稱照 DUT 設計表（PJ2 M.2 的 DDRVPP 1.8、PHYIO 0.91…）
            from .rails import vnom_for
            _tpl, _p = self._arb_params()
            vn_tab = vnom_for((_p or {}).get("vin"), vtop or None)
        except Exception:  # noqa: BLE001
            vn_tab = VNOM
        plan = {}
        names = self._names_cur()
        for m in NCH:
            rows = []
            for i, nm in enumerate(names[m]):
                if nm in UNIT_A:
                    continue
                vn = vn_tab.get(nm, 0)
                if nm == "PWRDIS":                  # 0.117 Test ID 13：輔 C4 PWRDIS IO → 用 PWRDIS High
                    try:
                        vn = float(str((_p or {}).get("hv") or 3.3).lower().replace("v", "").strip())
                    except (TypeError, ValueError):
                        vn = 3.3
                if nm in ("VIN", "VBUS") and vtop > 0:
                    vn = vtop                       # 12-04：PJ2 M.2 VIN 3.3 V 不要被 12 V 標稱撐成 5 V/div
                if vn:
                    rows.append({"ch": i + 1, "vmax": float(vn)})
            plan[m] = rows
        return plan

    def start_arb_capture(self, loops=None, temp=None):
        """⚡ ARB＋擷取：兩台 arm → N6705 下載 / 啟動 ARB → 等觸發 → 讀 / 存（循環 N 次 × case）"""
        self._sync_trig_from_tpl()
        try:
            arb = self._arb_cfg()
        except ValueError as e:
            self.v_arb_msg.set(f"✗ {e}")
            self.v_status.set(f"✗ ARB 設定有誤：{e}")
            self.log(f"✗ ARB 設定有誤：{e}")
            return
        if not (self.psu and self.psu.up):
            self.v_arb_msg.set("✗ N6705 還沒連線（背景重連中）")
            self.v_status.set("✗ N6705 還沒連線（背景重連中）")
            return
        why = self._c4_relay_why(arb) or self._fg_needed(arb)   # 0.179 C4 繼電器通道衝突；0.144 Test ID 7：T3AFG 要連得上
        if why:
            self.v_arb_msg.set(f"✗ {why}")
            self.v_status.set(f"✗ {why}")
            self.log(f"✗ {why}")
            return
        try:
            n = int(float(self.v["arb_loops"].get())) if loops is None else int(loops)
        except ValueError:
            n = 1
        count = 0 if n <= 0 else n * arb["nsweep"]
        if temp is not None:                              # 0.143：排程溫度點（溫箱已到溫）→ 這個溫度跑一輪
            self.start_capture(count=count, arb=arb, temp=temp)
            return
        mode, ch, temps, why = self._temp_plan()          # 0.174：同 PLP-MISC-IO-Lite（自動控溫／人工設溫／只跑一輪）
        if why and count > 0:
            self.v_arb_msg.set(f"✗ {why}")
            self.v_status.set(f"✗ {why}")
            self.log(f"✗ {why}")
            return
        if mode is not None and temps and count > 0:
            if self._temp_active or (self.cap is not None and self.cap.running):
                return
            self._temp_run(ch, temps, arb, count)
            return
        self.start_capture(count=count, arb=arb)

    def _fg_needed(self, arb):
        """Test ID 7：勾選的頻點有 T3AFG 注入、T3AFG 又不是已連線／連線中 → 原因字串；沒問題 → """""
        x = ((arb or {}).get("chans") or [{}])[0]
        if x.get("tpl") != "SV7":
            return ""
        from . import hostpower as HP
        from . import noise7 as NZ
        bch = NZ.board_ch(x.get("p") or {})
        if bch is not None:                               # 12-16：AC ripple board 繼電器（4 路板：CH1 PS_ON#、CH4 PWR_SW）
            if bch == HP.ch_override(self.v["rl_sw_ch"].get()):
                return f"Test ID 7 的 AC ripple board relay 選 CH{bch}，跟 ④ PWR_SW 同一路 → 請改別路（例 CH2／CH3）"
            if bch == self._pson_ch():
                return f"Test ID 7 的 AC ripple board relay 選 CH{bch}，這一路是 All in Test 的 PS_ON# → 請改別路（例 CH2／CH3）"
            if not self.demo and self.pclink is None:
                return "Test ID 7 的 AC ripple board relay 要用 USB 繼電器，但共用設定還沒載入（④ 測試主機連線）；不控制請填 0"
        cs = NZ.tid_cases(x.get("p") or {})
        sel = [cs[i] for i in (arb.get("cases") or range(len(cs))) if 0 <= i < len(cs)]
        miss = NZ.cal_missing(sel, x.get("p") or {})      # 0.154：要用空載校正的頻點還沒校正 → 不開始
        if miss:
            return NZ.cal_missing_text(miss)
        need = [c["freq_label"] for c in sel if c.get("src") == "fgen"]
        if not need:
            return ""
        ln = getattr(self, "fg_link", None) or self._fg_start()
        if ln.up or ln.state == "connecting":
            return ""                                     # 連線中 → 開始後最多等 15 s
        return (f"Test ID 7 的 {need[0]}{'…' if len(need) > 1 else ''} 等 {len(need)} 個頻點要用 T3AFG 注入，T3AFG 還沒連線"
                f"（{(ln.detail or '連線中')[:80]}）— 確認 T3AFG 開機、USB 接好（⚙ 位址可改 VISA）")

    # ---- 0.179 繼電器切輔 6104B C4 訊號（COM = C4 探棒、NC = VSTR、NO = PWRDIS；12-18 使用者）
    def _c4_relay_ch(self):
        """④「繼電器 C4 訊號」通道 → int；「無」→ None（人工換探棒）"""
        from . import hostpower as HP
        return HP.ch_override(self.v["rl_c4_ch"].get()) if "rl_c4_ch" in self.v else None

    def _c4_ch_changed(self):
        """④「繼電器 C4 訊號」改了 → 目前是 Test ID 13 就重畫參數區最後一行（探棒怎麼換）"""
        try:
            if self.v["arb_tpl"].get() == self._T.PWRDIS:
                self._arb_fields()
        except Exception:  # noqa: BLE001
            pass

    def _c4_probe_note(self):
        """Test ID 13 參數區最後一行：C4 怎麼從 VSTR 換到 PWRDIS（有設繼電器 → 自動切；沒設 → 人工換探棒）"""
        ch = self._c4_relay_spec()
        if ch:
            return (f"輔 6104B C4：探棒接繼電器 CH{ch} COM（NC = VSTR、NO = PWRDIS IO）→ 跑 Test ID 13 程式自動吸合切到 PWRDIS、"
                    "通道名稱＋Label 改 PWRDIS、刻度看得到 0–High；跑完放開回 VSTR、名稱改回，不用換探棒。")
        return ("⚠ 探棒通道變動：輔 6104B C4 平常量 VSTR（PLP 儲能電壓，電壓探棒）→ 跑 Test ID 13 時 C4 探棒改勾 "
                "PWRDIS IO（N6705 CH3 輸出）；程式自動確認 C4 開著、通道名稱＋Label 改 PWRDIS、刻度看得到 0–High。"
                "跑完名稱自動改回 VSTR（通道照開）；探棒要夾回 VSTR。（④「繼電器 C4 訊號」有設通道就會自動切）")

    def _c4_relay_spec(self):
        """接線圖／接線視窗用：C4 訊號繼電器通道文字（"3"）；沒設或跟別路衝突 → """""
        ch = self._c4_relay_ch()
        return str(ch) if ch is not None and not self._c4_relay_why() else ""

    def _c4_relay_why(self, arb=None):
        """C4 訊號那一路跟別的用途同一路 → 不能開始的原因（切 C4 會變成按電源鍵／斷主機電源／關 ripple board）；沒問題 → """""
        from . import hostpower as HP
        ch = self._c4_relay_ch()
        if ch is None:
            return ""
        if ch == HP.ch_override(self.v["rl_sw_ch"].get()):
            return f"④「繼電器 C4 訊號」選 CH{ch}，跟 PWR_SW 同一路 → 請改別路（預設 CH{C4_RELAY_CH_DEF}），沒接就選「無」"
        if ch == self._pson_ch():
            return f"④「繼電器 C4 訊號」選 CH{ch}，這一路是 All in Test 的 PS_ON# → 請改別路（預設 CH{C4_RELAY_CH_DEF}），沒接就選「無」"
        x = ((arb or {}).get("chans") or [{}])[0]
        if x.get("tpl") == "SV7":
            from . import noise7 as NZ
            if NZ.board_ch(x.get("p") or {}) == ch:
                return (f"Test ID 7 的 AC ripple board relay 選 CH{ch}，跟 ④「繼電器 C4 訊號」同一路 → "
                        f"ripple board 改別路（預設 CH2）或 C4 訊號改別路")
        return ""

    def _c4_fn(self):
        """→ fn(pwrdis, log) → 說明：吸合 = COM–NO（量 PWRDIS）、放開 = COM–NC（量 VSTR）；沒設通道 → None。
        實機：同一時間只跑一個繼電器動作、跟別路至少隔 hostpower.RELAY_GAP_S（同 PWR_SW 的規則），切完讀回整塊板。"""
        from . import hostpower as HP
        ch = self._c4_relay_ch()
        if ch is None or self._c4_relay_why():
            return None
        if self.demo:
            self._sim_c4 = getattr(self, "_sim_c4", None) or []

            def sim(pwrdis, log):
                self._sim_c4.append((time.monotonic(), bool(pwrdis)))
                return f"（示範）CH{ch} {'吸合（COM–NO）' if pwrdis else '放開（COM–NC）'}"
            return sim
        S = getattr(self.pclink, "S", None) or self._chamS()

        def real(pwrdis, log):
            from u2core import usbrelay as UR
            with HP.acting(f"C4 訊號 → {'PWRDIS' if pwrdis else 'VSTR'}", wait=True, ch=ch, log=log):
                try:
                    r = HP.open_relay(S, ch, "NO")
                except HP.RelayChannelError as e:
                    raise RuntimeError(f"繼電器板只有 {e.nch} 路，④「繼電器 C4 訊號」選 CH{ch} → 改 CH1–{e.nch} 或選「無」") from e
                try:
                    r.on_note = log
                    r.set_relay(UR.energize_for(bool(pwrdis), "NO"))
                    g = HP._guard_notes(r)
                    return (f"{HP.relay_name(r)} CH{ch} {'吸合（COM–NO）' if pwrdis else '放開（COM–NC）'}" + (f"；{g}" if g else ""))
                finally:
                    try:
                        r.close()
                    except Exception:  # noqa: BLE001
                        pass
        return real

    def _c4_blink(self):
        """💡 C4 切換：吸合 C4_BLINK_S 再放開（確認接線；不動測試主機）。擷取中不能點"""
        import threading
        if (self.cap is not None and self.cap.running) or self._temp_active or getattr(self, "_c4_blinking", False):
            self.v_status.set("擷取中／切換中，不能點「💡 C4 切換」")
            return
        why = self._c4_relay_why()
        fn = self._c4_fn()
        if fn is None:
            self.v_status.set(f"✗ {why}" if why else "✗ ④「繼電器 C4 訊號」選「無」，沒有可以切的通道")
            return
        ch = self._c4_relay_ch()
        self._c4_blinking = True
        self.btn_c4_relay.configure(state="disabled")
        self.v_status.set(f"💡 繼電器 CH{ch} 吸合 {C4_BLINK_S:g} s：輔 C4 應該看到 PWRDIS（0／3.3 V）…")
        ui = lambda f: self.q_ui.put(("call", f))  # noqa: E731
        log = lambda m: ui(lambda m=m: self.log(m))  # noqa: E731

        def job():
            msg = ""
            try:
                log(f"💡 C4 切換：{fn(True, log)} → C4 = PWRDIS（{C4_BLINK_S:g} s）")
                time.sleep(C4_BLINK_S)
                log(f"💡 C4 切換：{fn(False, log)} → C4 = VSTR")
                msg = f"💡 繼電器 CH{ch} 已放開：輔 C4 回到 VSTR"
            except Exception as e:  # noqa: BLE001
                msg = f"✗ 繼電器 CH{ch} 切換失敗：{type(e).__name__}: {e}"
                log(msg)
                try:
                    fn(False, log)
                except Exception:  # noqa: BLE001
                    pass

            def done():
                self._c4_blinking = False
                try:
                    self.btn_c4_relay.configure(state="normal")
                except tk.TclError:
                    pass
                self.v_status.set(msg)
            ui(done)
        threading.Thread(target=job, daemon=True, name="c4-relay-blink").start()

    def _board_fn(self, arb):
        """0.144 Test ID 7（12-16「Noise on 要再加入一組 relay 去控制 ripple test board 控制 on off」）：
        → fn(on, log) → 說明；Test ID 7 有設 ripple board 通道才有，其他 → None。接 COM–NO（吸合 = ripple board ON；繼電器板沒電 = OFF）。
        實機：同一時間只跑一個繼電器動作、跟 PWR_SW 至少隔 hostpower.RELAY_GAP_S（同 PWR_SW 的規則），切完讀回整塊板。"""
        x = (((arb or {}).get("chans") or [{}])[0]) if arb else {}
        if x.get("tpl") != "SV7":
            return None
        from . import hostpower as HP
        from . import noise7 as NZ
        ch = NZ.board_ch(x.get("p") or {})
        if ch is None:
            return None
        if self.demo:
            self._sim_board = getattr(self, "_sim_board", None) or []

            def sim(on, log):
                self._sim_board.append((time.monotonic(), bool(on)))
                return f"（示範）CH{ch} {'吸合' if on else '釋放'}"
            return sim
        S = getattr(self.pclink, "S", None) or self._chamS()

        def real(on, log):
            from u2core import usbrelay as UR
            with HP.acting(f"AC ripple board {'ON' if on else 'OFF'}", wait=True, ch=ch, log=log):
                try:
                    r = HP.open_relay(S, ch, "NO")
                except HP.RelayChannelError as e:
                    raise RuntimeError(f"繼電器板只有 {e.nch} 路，AC ripple board relay 選 CH{ch} → Test ID 7 參數改 CH1–{e.nch}"
                                       "（不能跟 PWR_SW／PS_ON 同一路）") from e
                try:
                    r.on_note = log
                    r.set_relay(UR.energize_for(bool(on), "NO"))
                    g = HP._guard_notes(r)
                    return f"{HP.relay_name(r)} CH{ch} {'吸合' if on else '釋放'}" + (f"；{g}" if g else "")
                finally:
                    try:
                        r.close()
                    except Exception:  # noqa: BLE001
                        pass
        return real

    def start_capture(self, count=None, arb=None, temp=None):
        from .capture import Capture
        if self.cap is not None and self.cap.running:
            return
        if self._os_switching():
            self.v_status.set("✗ 測試主機正在切換 OS／重開，等它回來再開始")
            return
        if (getattr(self, "_cdm", None) or {}).get("run"):
            self.v_status.set("✗ CDM 測試還在跑，先停止或等它跑完")
            return
        self._read_back_now()
        self.autosave()
        cfg = self._capture_cfg(count)
        if arb:
            cfg["arb"] = arb
        if temp is not None:                              # 12-07 溫度點：資料夾名稱、報告標題帶溫度
            cfg["temp_c"] = float(temp)                   # 12-09：整輪資料夾名稱由 capture.run_name 帶溫度（…_25C_日期）
        env = getattr(self, "env", None)
        if env is not None:                               # 0.143：⑤ 溫度環境（溫箱／GL840／SMART 多組）這輪要記哪些
            try:
                cfg["env"] = env.prepare(temp_mode=temp is not None)
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 溫度環境設定讀取失敗：{type(e).__name__}: {e}（不記環境溫度，照跑）")
                env = None
        self._wiring_attach(cfg)                          # 0.117：這輪的接線圖（存進資料夾、報告「測試環境照片」第一張）
        m = self.master_model.get()
        s = SLAVE_DEF if m == MASTER_DEF else MASTER_DEF
        self.cap = Capture({"master": self.links[m], "slave": self.links[s]}, cfg, log=self.log,
                           emit=lambda k, d: self.q_ui.put(("cap", k, d)), psu=self.psu if arb else None)
        if env is not None:
            self.cap.env_fn = env.snapshot                # 每個 case 讀溫箱 PV／SV、GL840（擷取執行緒）
        self.cap.fg = getattr(self, "fg_link", None)      # 0.144 Test ID 7：T3AFG 注入
        self.cap.board_fn = self._board_fn(arb)           # 0.144 Test ID 7：AC ripple board 繼電器（比 T3AFG 早開、晚關）
        self.cap.c4_fn = self._c4_fn()                    # 0.179：繼電器切輔 C4 訊號（Test ID 13 吸合 = PWRDIS，其他放開 = VSTR）
        n = cfg["count"]
        self.pb.configure(mode="determinate" if n > 0 else "indeterminate", maximum=max(n, 1), value=0)
        if n <= 0:
            self.pb.start(80)
        for b in (self.btn_go, self.btn_arb):
            b.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._cap_last = "—"
        self._run_tpl = (cfg.get("arb") or {}).get("chans", [{}])[0].get("tpl") if cfg.get("arb") else None
        self._run_case, self._run_t0, self._run_t00, self._prog_d = None, None, time.monotonic(), None
        if getattr(self, "_sched", None) is None or not (self._sched or {}).get("i"):
            self._flow_seen, self._flow_now, self._flow_bad = set(), None, False    # 0.184 流程條重來（排程中途的項目接著算）
        self._run_round = None
        if self._run_tpl:
            self._case_stat[self._run_tpl] = {}
            self._case_fill()
        self._head_text()
        self._rail_fill([])
        self.v_rail_note.set("擷取中…")
        self.cap.start()
        self._prog_tick()                 # 要在 cap.start() 之後：之前 running 還是 False，計時器一開始就停掉（12-04 實機）
        self._eta_show()                  # 0.133：開始測試 → DUT 規格旁出現預估完成時間

    def _wiring_spec(self, cfg):
        from . import wiringspec as WS
        addr = {k: (self.v[f"addr_{k}"].get() if f"addr_{k}" in self.v else "") for k in ("8208HD", "6104B", "N6705", "T3AFG")}
        ln = getattr(self, "fg_link", None)                # 0.144：T3AFG 實際連上的 VISA（AUTO 找到的）
        if ln is not None and ln.up and getattr(ln.dev, "addr", ""):
            addr["T3AFG"] = ln.dev.addr
        addr["host"] = str((cfg.get("nvme") or {}).get("host") or "")
        relay = {"ch": self.v["rl_sw_ch"].get() if "rl_sw_ch" in self.v else "",
                 "wr": self.v["rl_sw_wr"].get() if "rl_sw_wr" in self.v else "NO", "backend": "USB 繼電器",
                 "pson": str(self._pson_ch()), "c4": self._c4_relay_spec()}
        return WS.build_spec(cfg, addr=addr, relay=relay, sim=bool(self.demo))

    def _wiring_attach(self, cfg):
        """0.117（12-10 使用者：「每個 Test ID 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」）：
        開始擷取前（主執行緒）依這輪設定畫接線圖 → cfg["wiring_svg"]／cfg["wiring"]（capture 存進資料夾、報告登記）。失敗不影響擷取"""
        from . import wiringspec as WS
        try:
            spec = self._wiring_spec(cfg)
            svg = WS.render(self, spec)
            if svg:
                cfg["wiring_svg"] = svg
                cfg["wiring"] = {"page": spec["page"], "when": time.strftime("%Y-%m-%d %H:%M:%S"), "sim": spec["sim"]}
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 接線圖產生失敗：{type(e).__name__}: {e}（不影響擷取）")

    def show_wiring(self):
        """連線接線圖操作說明…：目前設定的儀器連線圖（u2core.wiring.draw）＋一步一步接線說明（wiringspec.guide_sections），
        上下中間可拖曳分隔（u2core.panesplit）。→ 視窗"""
        from . import wiringspec as WS
        cfg = self._capture_cfg()
        try:
            cfg["arb"] = self._arb_cfg()
        except ValueError as e:
            cfg["arb"] = None
            self.log(f"接線圖：② ARB 設定有錯（{e}）→ 畫「只擷取」的接線")
        spec = self._wiring_spec(cfg)
        relay = {"ch": self.v["rl_sw_ch"].get() if "rl_sw_ch" in self.v else "",
                 "wr": self.v["rl_sw_wr"].get() if "rl_sw_wr" in self.v else "NO", "pson": str(self._pson_ch()),
                 "c4": self._c4_relay_spec()}
        old = getattr(self, "wiring_win", None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        self.wiring_win = WS.guide_window(self, spec, WS.guide_sections(cfg, relay=relay))
        return self.wiring_win

    def photo_manager(self):
        """點頂列「已選 N 張」：照片縮圖／說明／移除單張（u2core.envphoto.panel，跟頂列同一份清單）"""
        from u2core import envphoto as _EP
        old = getattr(self, "photo_win", None)
        if old is not None:
            try:
                old.lift()
                return old
            except tk.TclError:
                pass
        top = tk.Toplevel(self)
        top.title("測試環境照片（帶入 HTML 報告）")
        top.geometry(f"720x420+{self.winfo_rootx() + 200}+{self.winfo_rooty() + 160}")
        _EP.panel(top).pack(fill="both", expand=True, padx=10, pady=10)
        ttk.Button(top, text="關閉", command=top.destroy).pack(side="right", padx=10, pady=(0, 10))
        self.photo_win = top

        def gone(e):
            if e.widget is top:
                self.photo_win = None
        top.bind("<Destroy>", gone)
        return top

    def stop_capture(self):
        if getattr(self, "_sched", None) is not None:
            self._sched["stop"] = True                    # 排程一起停（這個 Test ID 停完就不跑下一個）
        if getattr(self, "_temp_stop", None) is not None:
            self._temp_stop.set()                         # 溫度點流程：等到溫中也能停
        if self.cap is not None:
            self.cap.stop()
            self.log("■ 停止（等這一次結束）")

    def _prog_text(self, n, N, state="", msg="", d=None):
        cnt = f"{n} / {N}" if N > 0 else f"{n} 次（直到停止）"
        st = self.STATE_TXT.get(state, state)
        d = d or {}
        cur = ""
        if d.get("seq"):                                   # 12-04：正在跑第幾個、哪個 case、這個 case 花了多久、全部花了多久
            cur = (f"　·　跑第 {d['seq']}{'' if N <= 0 else f' / {N}'} 個" + (f"（{d['case_txt']}）" if d.get("case_txt") else "")
                   + f" 已 {self._mmss(getattr(self, '_run_t0', None))}")
        tot = f"　·　總計 {self._mmss(getattr(self, '_run_t00', None))}" if getattr(self, "_run_t00", None) else ""
        return f"{cnt}{cur}　·　{st}" + (f"：{msg}" if msg and msg != st else "") + tot + f"　·　最後觸發 {self._cap_last}"

    def _status_short(self, st, d):
        """0.186（12-19「文字顯示不完整」）：右上狀態只寫「現在在做什麼（哪個 case）」——第幾個、時間在流程條那一列"""
        s = self.STATE_TXT.get(st, st)
        msg = str((d or {}).get("msg") or "")
        case = (d or {}).get("case_txt")
        return s + (f"：{msg}" if msg and msg != s else "") + (f"（{case}）" if case else "")

    @staticmethod
    def _mmss(t0):
        if t0 is None:
            return "0:00"
        sec = int(time.monotonic() - t0)
        return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"

    def _case_clear_marks(self):
        """換下一輪（循環）→ case 表「進度」欄全部清空（記著的也清）"""
        tpl = getattr(self, "_run_tpl", None)
        if tpl:
            self._case_stat.pop(tpl, None)
        tv = getattr(self, "tv_case", None)
        if tv is None or not tpl or self.v["arb_tpl"].get() != tpl:
            return
        for iid in tv.get_children(""):
            try:
                tv.set(iid, "stat", "")
                tv.item(iid, tags=tuple(t for t in tv.item(iid, "tags") if not t.startswith("st_")))
            except tk.TclError:
                pass

    def _case_mark(self, idx, txt, tag):
        """case 表「進度」欄（擷取中）；切到別的 Test ID 也記著，切回來還看得到"""
        tpl = getattr(self, "_run_tpl", None)
        if idx is None or not tpl:
            return
        self._case_stat.setdefault(tpl, {})[idx] = (txt, tag)
        tv = getattr(self, "tv_case", None)
        if tv is None or self.v["arb_tpl"].get() != tpl or not tv.exists(str(idx)):
            return
        tv.set(str(idx), "stat", txt)
        tags = tuple(t for t in tv.item(str(idx), "tags") if not t.startswith("st_")) + (tag,)
        tv.item(str(idx), tags=tags)
        if tag == "st_run":
            self._case_now(str(idx))
            tv.see(str(idx))
            if self._case_revealed != (tpl, str(idx)):                    # 換 case 才捲整頁（不跟手動捲動搶）
                self._case_revealed = (tpl, str(idx))
                self.after_idle(lambda i=str(idx): self._case_reveal(i))

    def _case_now(self, iid):
        """case 表標題列大字「▶ 目前 Case n／共 N：條件」（測試中才顯示）"""
        tv = getattr(self, "tv_case", None)
        if tv is None or not tv.exists(iid):
            return
        vals = tv.item(iid, "values")
        kids = tv.get_children("")
        k = kids.index(iid) + 1 if iid in kids else None
        txt = f"▶ 目前 Case {vals[1]}" + (f"（第 {k}／{len(kids)} 個）" if k else "") + f"：{vals[2]}"
        self.v_case_now.set(txt)                         # 0.184：畫面不另外顯示（頂列橫幅已經有目前 case，不重複）
        tpl = self.v["arb_tpl"].get()
        sc = getattr(self, "_sched", None)
        head = (f"排程 {sc['i'] + 1}／{len(sc['items'])}　" if sc and 0 <= sc.get("i", -1) < len(sc.get("items", [])) else "")
        rd = getattr(self, "_run_round", None)
        loops = self.v["arb_loops"].get() if "arb_loops" in self.v else ""
        st = str(vals[6]) if len(vals) > 6 else ""
        self._run_strip_set(f"{head}{self._T.TPL_NAME.get(tpl, tpl)}　Case {vals[1]}"
                            + (f"（第 {k}／{len(kids)} 個）" if k else "") + f"　{vals[2]}"
                            + (f"　第 {rd}／{loops} 輪" if rd and loops not in ("", "1", "0") else "")
                            + (f"　{st}" if st else ""))

    def _case_now_clear(self):
        self._case_revealed = None
        if getattr(self, "lb_case_now", None) is not None:
            self.v_case_now.set("")
            self.lb_case_now.pack_forget()
        self._run_strip_set("")

    def _case_reveal(self, iid):
        """0.117（12-10 使用者：「測試時 test case 可以自動滾動往下拉並顯示目前測試 case」）：
        case 表捲到目前那一列，左邊整頁也捲到看得到那一列（② 收合時不動）"""
        tv = getattr(self, "tv_case", None)
        try:
            if tv is None or not tv.exists(iid) or not tv.winfo_ismapped():
                return
            kids = tv.get_children("")
            if iid in kids and len(kids) > 3:                # 目前那列放在表的上 1/3：跑完的看得到幾列、接下來的也看得到
                tv.yview_moveto(max(0.0, (kids.index(iid) - 3) / len(kids)))
            tv.see(iid)
            self.update_idletasks()
            inner = self.body.page
            cv = inner.master
            if not isinstance(cv, tk.Canvas):
                return
            bb = tv.bbox(iid) or (0, 0, 0, tv.winfo_height())
            y0 = tv.winfo_rooty() - inner.winfo_rooty() + int(bb[1])
            y1 = y0 + int(bb[3] or 20)
            top, vh, tot = cv.canvasy(0), cv.winfo_height(), max(inner.winfo_height(), 1)
            if tot <= vh or (y0 >= top and y1 <= top + vh):
                return
            cv.yview_moveto(max(0.0, min(1.0, (y0 - vh * 0.35) / tot)))
        except tk.TclError:
            pass

    def _prog_tick(self):
        """擷取中每秒更新一次已花時間（等認碟／重開主機時畫面也會動）"""
        if self.cap is None or not self.cap.running:
            return
        d = getattr(self, "_prog_d", None)
        if d:
            N = self.cap.cfg["count"]
            st = d.get("state", "")
            self.v_prog.set(self._prog_text(d.get("n", 0), N, st, d.get("msg", ""), d))
            if self._run_t0 is not None:
                self._case_mark(self._run_case, f"▶ {self.STATE_SHORT.get(st, st)} {self._mmss(self._run_t0)}", "st_run")
            self._flow_paint(st)
        self._eta_show()
        try:
            self.after(1000, self._prog_tick)
        except tk.TclError:
            pass

    def _set_trig(self, st, txt):
        self._trig_state = st
        self.v_trig_bar.set(f"觸發：{txt}")

    def _psu_out_tick(self):
        """每 0.5 s 問一次 N6705 有模組通道的 OUTP? → 「N6705 輸出」燈條"""
        try:
            psu = self.psu
            if psu is None or not psu.up:
                self._psu_state = "—"
                self.v_psu_bar.set("N6705：未連線")
            elif not getattr(self, "_psu_busy", False):
                self._psu_busy = True

                def job():
                    try:
                        from . import n6705 as N
                        st = psu.call(lambda d: N.output_states(d))
                        self.q_ui.put(("psu_out", [ch for ch, v in sorted(st.items()) if v]))
                    except Exception:  # noqa: BLE001
                        pass
                    finally:
                        self._psu_busy = False
                threading.Thread(target=job, daemon=True).start()
        finally:
            try:
                self.after(500, self._psu_out_tick)
            except tk.TclError:
                pass

    def _on_cap(self, kind, d):
        N = self.cap.cfg["count"] if self.cap else 0
        if kind == "progress":
            st = d.get("state", "")
            self._set_trig("run" if st in self.TRIG_RUN_STATES else "ABORTED" if st == "paused" else "idle",
                           {"waiting": "等觸發", "arb": "ARB 跑中，等觸發", "paused": "暫停（斷線）", "reading": "讀波形／存檔",
                            "arming": "arm 中", "nvme": "等認盤", "reboot": "重開測試主機"}.get(st, "擷取中"))
            # 12-07 使用者：「這要update」（已跑完的 case 卡在「▶ 認碟中 0:00」）
            # → 換 case、或同一 case 已結束又再跑（循環）都重新計時；沒帶 case 的進度（開始前認碟）不蓋 case 表，
            #   已結束的 case 保留 ✓／✗ 結果
            ci = d.get("case_idx")
            rd = d.get("round")
            if ci is not None and rd is not None and rd != getattr(self, "_run_round", None):
                # 12-08 使用者：「進行第二輪測試進度要刷新，有停留在第一輪結果」→ 換輪就清掉上一輪的進度欄
                if getattr(self, "_run_round", None) is not None:
                    self._case_clear_marks()
                self._run_round = rd
            if ci is not None and (ci != self._run_case or self._run_t0 is None):
                self._run_case, self._run_t0 = ci, time.monotonic()
            self._prog_d = d
            txt = self._prog_text(d.get("n", 0), N, st, d.get("msg", ""), d)
            self.v_prog.set(txt)
            if self._run_t0 is not None:
                self._case_mark(self._run_case, f"▶ {self.STATE_SHORT.get(st, st)} {self._mmss(self._run_t0)}", "st_run")
            self.v_status.set(self._status_short(st, d))   # 0.186：狀態放前面（完整進度在滑鼠停留、流程條那一列）
            bad = st == "paused"
            self.lb_v.configure(text="暫停" if bad else "擷取中", fg=(ERR_C if bad else PASS_C)[0], bg=(ERR_C if bad else PASS_C)[1])
        elif kind == "captured":
            if N > 0:
                self.pb.configure(value=d["seq"])
            s_ = getattr(self, "_sched", None)
            if s_ is not None and getattr(self, "_run_t00", None) and d.get("seq"):
                # 12-08：排程預估完成時間 → 用這次實測的每次擷取平均（含開機、認碟）
                s_["avg"] = (time.monotonic() - self._run_t00) / max(int(d["seq"]), 1)
                self._sched_show()
            nv = d.get("nvme")
            nvr = (nv or {}).get("result") if isinstance(nv, dict) else None
            if d.get("missed"):
                self._case_mark(self._run_case, f"✗ 未觸發 {self._mmss(self._run_t0)}", "st_fail")
            elif d.get("verdict"):                         # 0.144 Test ID 7：噪訊中 link ＋ 注入 ＋ FFT 的綜合判定
                vd = str(d["verdict"])
                lk = (nv or {}).get("link", "") if isinstance(nv, dict) else ""
                txt = {"PASS": "✓ PASS", "FAIL": "✗ FAIL", "ERROR": "! 環境 ERROR"}.get(vd, "— " + vd)
                self._case_mark(self._run_case, f"{txt} {lk} {self._mmss(self._run_t0)}".replace("  ", " "),
                                {"PASS": "st_pass", "FAIL": "st_fail", "ERROR": "st_env"}.get(vd, "st_na"))
            else:
                ok = nvr in (None, "", "OK")
                lk = (nv or {}).get("link", "") if isinstance(nv, dict) else ""
                self._case_mark(self._run_case, f"{'✓ PASS' if ok else '✗ ' + str(nvr)} {lk} {self._mmss(self._run_t0)}".replace("  ", " "),
                                "st_pass" if ok else "st_fail")
            self._run_t0 = None
            if d.get("missed"):
                self.v_prog.set(self._prog_text(d["seq"], N, "未觸發"))
                self.saved_txt.insert("end", f"#{d['seq']}  未觸發（{d.get('arb', '')}）：{d.get('msg', '')}\n")
            else:
                self._cap_last = d["time"]
                self.v_prog.set(self._prog_text(d["seq"], N, "已存"))
                for m, p in d["pngs"].items():
                    self.shots[m]["src"] = p
                self._fit_shots()
                if d.get("design_png"):
                    self._design_src = d["design_png"]
                    if self.v_view.get() == "設計":
                        self._fit_design()
                try:
                    self._wave_show(d)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 波形檢視：{type(e).__name__}: {e}")
                if d.get("rail_rows") is not None and self.cap is not None:
                    rs = self.cap.rail_stats
                    self._rail_fill(d["rail_rows"], rs.n_up, rs.n_dn)
                self.saved_txt.insert("end", f"#{d['seq']}  {d['time']}" + ("　（未觸發 → 強制擷取）" if d.get("forced") else "")
                                      + f"　{os.path.basename(d['folder'])}　{len(d['files'])} 個檔\n")
                self.last_saved = d["files"]
            if nv is not None:
                self.saved_txt.insert("end", f"    NVMe：{self._nvme_res_text(nv)}\n")
                self._nvme_fill(nv)
            self.saved_txt.see("end")
        elif kind == "vdiv":
            if d.get("rows"):                            # 12-04：Auto scale 調完讀回 → 記成最後的 V/div 並存檔
                if not hasattr(self, "scope_vhold"):
                    self.scope_vhold = {}
                self.scope_vhold[d["model"]] = [dict(r) for r in d["rows"] if r.get("vdiv")]
                self._vhold_time = time.strftime("%Y-%m-%d %H:%M:%S")
                self.autosave()
            self.log(f"[{d['model']}] Auto scale 讀回：" + "、".join(
                f"C{r['ch']} {r['vdiv']:g}/div" for r in d.get("rows") or []
                if r.get("vdiv") is not None and (not d.get("auto") or r["ch"] in d["auto"])))
        elif kind == "nvme_drop":
            self._drop_seq = "開始前" if d.get("pre") else d["seq"]
            if d.get("pre"):
                self.v_status.set("■ 開始前認不到 NVMe → 沒有開始（N6705 沒下載 ARB、輸出不動）")
            else:
                self.v_status.set(f"■ 掉盤，已停止擷取（第 {d['seq']} 次）— 波形已保留；N6705 輸出未關")
            self._nvme_fill(d["nvme"])
        elif kind == "nvme_pre":
            self._nvme_fill(d["nvme"])
        elif kind == "nvme_live":                          # 0.164：測試中即時看碟（noise7.watch_start）→ 橫幅馬上變
            self._nvme_live(d)
        elif kind == "host_hang":
            self._hang_popup(d)
        elif kind == "host_back":
            self._hang_close()
            if not d.get("stopped"):
                self.v_status.set(f"▶ 測試主機連回（暫停 {d.get('wait_s', 0) / 60:.1f} 分）→ 繼續")
        elif kind in ("finished", "error"):
            self._hang_close()
            drop_stop = bool(getattr(self, "_drop_seq", None))      # 掉盤停止（留現場）／開始前認不到
            self._set_trig("ERROR" if kind == "error" else "idle", "錯誤停止" if kind == "error" else "待命")
            if str(self.pb.cget("mode")) == "indeterminate":       # determinate 的 stop() 會把進度歸零 → 只停跑馬燈
                self.pb.stop()
                self.pb.configure(mode="determinate", value=0)
            if self._temp_active:                          # 溫度點流程還沒完：按鈕維持跑中，通知流程換下一個溫度
                if kind == "error" and self._temp_stop is not None:
                    self._temp_stop.set()                  # 擷取出錯 → 不跑下一個溫度
                if self._temp_done is not None:
                    self._temp_done.set()
            else:
                for b in (self.btn_go, self.btn_arb):
                    b.configure(state="normal")
                self.btn_stop.configure(state="disabled")
            self._sync_pill()
            if d.get("dir") or (self.cap and self.cap.run_dir):
                self._last_run = d.get("dir") or self.cap.run_dir
                self.btn_html.configure(state="normal")
            if self._run_t0 is not None:                       # 跑到一半停止 / 出錯
                self._case_mark(self._run_case, f"■ 中止 {self._mmss(self._run_t0)}", "st_fail")
                self._run_t0 = None
            self._case_now_clear()                             # 0.117：「▶ 目前 Case」只在測試中顯示
            if kind == "finished":
                gaps = d.get("gaps") or []
                self.v_prog.set(self._prog_text(d["n"], N, "完成") + (f"（斷線空檔 {len(gaps)} 次）" if gaps else ""))
                if getattr(self, "_drop_seq", None) == "開始前":
                    self.v_status.set(f"■ 開始前認不到 NVMe → 沒有開始（N6705 沒下載 ARB、輸出不動）→ {d['dir']}")
                    self._drop_seq = None
                elif getattr(self, "_drop_seq", None):
                    self.v_status.set(f"■ 掉盤停止：第 {self._drop_seq} 次掉盤，共完成 {d['n']} 次 → {d['dir']}")
                    self._drop_seq = None
                else:
                    self.v_status.set(f"擷取完成 {d['n']}{'' if N <= 0 else f' / {N}'} 次 → {d['dir']}")
                self.saved_txt.insert("end", f"■ 完成 {d['n']} 次 → {d['dir']}\n")
                if d.get("report"):
                    self.saved_txt.insert("end", f"📄 HTML 報告 → {d['report']}\n")
                self.saved_txt.see("end")
            else:
                self.v_status.set(f"✗ 擷取停止：{d.get('msg', '')}")
            if getattr(self, "_sched", None) is not None and not self._temp_active:
                self._sched_after(kind, stopped_here=drop_stop)
            elif not self._temp_active:                       # 0.133：單次測試結束 → 完成／停止
                stopped = bool(getattr(getattr(self.cap, "stop_evt", None), "is_set", lambda: False)())
                self._eta_final(kind == "finished" and not drop_stop and not stopped, getattr(self, "_run_t00", None))

    def pick_run_dir(self, ask=None):
        """12-09：匯出 HTML 前選整輪資料夾（預設最近一次擷取；重開程式後、或資料夾搬走了也能重產）→ 路徑／""（取消、不是整輪資料夾）"""
        last = self._last_run if self._last_run and os.path.isdir(self._last_run) else ""
        if ask is None:
            from tkinter import filedialog
            ask = lambda init: filedialog.askdirectory(parent=self, title="選要重產報告的整輪資料夾", initialdir=init,  # noqa: E731
                                                       mustexist=True)
        try:
            init = last or self.save_dir()
        except Exception:  # noqa: BLE001
            init = last
        d = ask(init) or ""
        if not d:
            return ""
        d = os.path.normpath(d)
        if not os.path.isfile(os.path.join(d, "run_info.json")):
            self.v_status.set(f"✗ {d} 不是整輪資料夾（沒有 run_info.json）→ 選 TestID…_日期 那一層")
            return ""
        self._last_run = d
        return d

    def export_html(self, open_it=True):
        """📄 匯出 HTML：重產最近一次 run 的 HTML 報告（背景執行，圖多時要幾秒）→ 用瀏覽器打開"""
        d = self.pick_run_dir()
        if not d:
            return
        self.btn_html.configure(state="disabled")
        self.v_status.set("產生 HTML 報告中…")

        def job():
            try:
                from . import report as RP
                p = RP.build(d, log=self.log)
                self.q_ui.put(("html", p, None))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("html", "", f"{type(e).__name__}: {e}"))
        self._html_open = open_it
        threading.Thread(target=job, daemon=True).start()

    def _on_html(self, path, err):
        self.btn_html.configure(state="normal")
        if err:
            self.v_status.set(f"✗ HTML 報告失敗：{err}")
            return
        self.v_status.set(f"📄 HTML 報告 → {path}")
        self.saved_txt.insert("end", f"📄 HTML 報告 → {path}\n")
        self.saved_txt.see("end")
        if getattr(self, "_html_open", True):
            try:
                import webbrowser
                webbrowser.open("file:///" + path.replace("\\", "/").lstrip("/"))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ 實圖即時更新 ＋ 連線心跳
    def _live_tick(self):
        busy = self.cap is not None and self.cap.running
        every = {"0.5 s": 0.5, "1 s": 1.0, "2 s": 2.0, "5 s": 5.0}.get(self.v["shot_every"].get())
        if not busy and not getattr(self, "_live_busy", False):
            ups = [m for m, ln in self.links.items() if ln.up]
            live = bool(self.v["live"].get() and every and ups) and not getattr(self, "_right_off", False)
            self._live_busy = True

            def job():
                import tempfile
                out = {}
                try:
                    for m in ups:
                        ln = self.links[m]
                        if live:
                            png = ln.call(lambda d: d.screen_png())
                            p = os.path.join(tempfile.gettempdir(), f"scope_wave_saver_live_{m}.png")
                            with open(p, "wb") as f:
                                f.write(png)
                            out[m] = p
                        else:
                            ln.q("*OPC?")                        # 心跳：閒置時也能發現 USB 被拔
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    self._live_busy = False
                if out:
                    self.q_ui.put(("shots", out))
            threading.Thread(target=job, daemon=True).start()
        if getattr(self, "_right_off", False):
            every = None                                      # 0.117 右半部拿掉：只留 3 s 一次心跳（不抓即時截圖）
        self.after(int(1000 * (every or 3.0)), self._live_tick)

    def _quit(self):
        self.autosave()
        if getattr(self, "_wu_win", None) is not None:      # Windows 更新轉送開著 → 先停（w2agent 還原測試主機 proxy）
            try:
                self._wu_close()
            except Exception:  # noqa: BLE001
                pass
        if self.cap is not None:
            self.cap.stop()
            if self.cap.running and self.cap.cfg.get("arb"):
                self.cap.th.join(3.0)                 # 等 N6705 安全中止送完
        # 2026-12-04 本機：6104B 背景重連卡在 VISA（USB 找不到／別的 VISA 工具在掃描），按 ✕ 關程式整個畫面卡死，
        # 只能工作管理員結束 → 關儀器、放開測試主機改在背景做，最多等 QUIT_WAIT_S 秒，卡住也照樣關視窗、結束程式
        links = list(self.links.values()) + ([self.psu] if self.psu else []) + \
            ([self.fg_link] if getattr(self, "fg_link", None) is not None else [])      # 0.144 T3AFG
        pcl = self.pclink

        def close_all():
            for ln in links:
                try:
                    ln.close()
                except Exception:  # noqa: BLE001
                    pass
            try:                                      # 放開測試主機的 COM／網路連線（下次開程式再自動連）
                if pcl is not None:
                    pcl.close_all()
            except Exception:  # noqa: BLE001
                pass
        th = threading.Thread(target=close_all, daemon=True)
        th.start()
        th.join(QUIT_WAIT_S)
        self._quit_hung = th.is_alive()
        if self._quit_hung:
            self._log_line(f"{_dt.datetime.now():%H:%M:%S}  關程式：儀器關閉 {QUIT_WAIT_S:g} s 內沒結束（VISA 卡住）→ 直接結束程式")
        try:
            self._persist_sash()
            self.ui_store.save()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()


QUIT_WAIT_S = 4.0          # 關程式時等儀器關閉最多幾秒（VISA 卡住也不讓視窗卡死）


def set_sim_window(t0_ms, t1_ms):
    """示範：模擬波形時間窗（ms）。預設 -2,8 只看得到 RSTn 前後；-8,10 上電、下電整段都在畫面內"""
    from . import lecroy as _lc
    d = list(_lc.sim_waves.__defaults__)     # (jit, t0, t1, n, rng, direction, vnom)
    d[1], d[2] = t0_ms * 1e-3, t1_ms * 1e-3
    _lc.sim_waves.__defaults__ = tuple(d)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="示範模式（模擬示波器 ＋ 模擬 N6705，不碰實機）")
    ap.add_argument("--real", action="store_true", help="（舊參數，現在預設就是接實機）")
    ap.add_argument("--shot", default="", help="截圖存檔路徑（給 review 用）")
    ap.add_argument("--shot-after", type=float, default=2.5, help="幾秒後截圖")
    ap.add_argument("--layout", default="", help="版面 json（收合／分隔條）；「-」= 不讀不寫")
    ap.add_argument("--settings", default=None, help="設定檔（自動儲存）；「-」= 不讀不寫")
    ap.add_argument("--fold", default="", help="（測試／截圖）強制收合的子視窗 key，逗號分隔")
    ap.add_argument("--unfold", default="", help="（測試／截圖）強制展開的子視窗 key，逗號分隔")
    ap.add_argument("--capture", type=int, default=None, help="（測試）啟動後自動開始擷取 N 次（0 = 直到停止）")
    ap.add_argument("--arb", type=int, default=None, help="（測試）啟動後自動 ⚡ ARB＋擷取，循環 N 次")
    ap.add_argument("--arb-tpl", default="", help="（測試）SV3 / SV5 / SV10 / SV11 / SV12 / CUSTOM")
    ap.add_argument("--arb-ch", type=int, default=None, help="（測試）ARB 輸出通道 1/2/3/4（預設 3）")
    ap.add_argument("--unplug", default="", help="（示範測試）MODEL:秒數@幾秒後，例如 6104B:4@3")
    ap.add_argument("--folder", default="", help="存檔資料夾")
    ap.add_argument("--nvme", action="store_true", help="（測試／截圖）啟用自動認碟")
    ap.add_argument("--nvme-fail-rate", type=float, default=0.0, help="（示範）自動 rescan 出狀況的機率 0–1")
    ap.add_argument("--nvme-sim-seq", default="", help="（示範）自動 rescan 情境依序循環：ok,drop,late,down_speed,down_width,smart")
    ap.add_argument("--sim-window", default="", help="（示範／截圖）模擬波形的時間窗 T0,T1（ms，例如 -8,10）；預設 -2,8")
    a = ap.parse_args(argv)
    if a.sim_window:
        set_sim_window(*(float(x) for x in a.sim_window.split(",")))
    shot_mode = bool(a.shot)
    layout = a.layout or ("-" if shot_mode else "")
    settings = a.settings if a.settings is not None else ("-" if shot_mode else None)
    from . import screenfit as _SF
    _SF.dpi_aware()
    app = WaveSaverUI(demo=bool(a.demo) and not a.real, layout=layout, settings=settings)
    if a.folder:
        app.v["folder"].set(a.folder)
    if a.arb_ch is not None:
        app._pick_ch(int(a.arb_ch))
    if a.arb_tpl:
        app._pick_tpl(a.arb_tpl.strip().upper())
    app._nvme_fail_rate, app._nvme_sim_seq = a.nvme_fail_rate, a.nvme_sim_seq
    if a.nvme or a.nvme_fail_rate or a.nvme_sim_seq:
        def _en():
            app.v["nvme_on"].set(True)
            app._nvme_toggle()
        app.after(200, _en)
    if a.fold or a.unfold:
        app.after(250, lambda: app._apply_fold(a.fold, a.unfold))
    if a.arb is not None:
        app.after(1800, lambda: app.start_arb_capture(loops=a.arb))
    if a.capture is not None:
        app.after(1500, lambda: app.start_capture(count=a.capture))
    if a.unplug:
        mdl, rest = a.unplug.split(":")
        sec, at = rest.split("@")
        app.after(int(float(at) * 1000), lambda: app.sim_unplug(mdl, float(sec)))
    if a.shot:
        def shot():
            app.update_idletasks()
            from PIL import ImageGrab
            ImageGrab.grab(bbox=(0, 0, app.winfo_width(), app.winfo_height()), xdisplay=os.environ.get("DISPLAY")).save(a.shot)
            app._quit()
        app.after(int(a.shot_after * 1000), shot)
    app.mainloop()
    if getattr(app, "_quit_hung", False):              # 儀器關閉卡住的背景執行緒會讓 Python 不結束 → 直接結束行程
        os._exit(0)


if __name__ == "__main__":
    main()
