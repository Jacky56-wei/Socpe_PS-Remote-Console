# -*- coding: utf-8 -*-
"""待測 SSD（NVMe）即時資訊：五個工具同一個位置、同一個樣子（PLP／MISC IO Lite、Power Consumption Lite、
Wind tunnel test UI lite、SPOR Lite、ScopeWaveSaver）。

2026-12-19 使用者：「統一待測物 nvme ssd 資訊位置」「若有出現 fail，待測物即時資訊也會跟著變，非 fail 還出現認到碟資訊」
・位置：待測物那一列（型號／容量／PCBA 版本／測試人員）最右邊，「檢查」鈕左邊。
・2026-12-19「Gen lane 也是重點」→ PCIe Gen／lane 放在狀態字後面獨立一格（「Gen4 x4」），不會被「…」切掉；
  比 LnkCap 低（降速／降 lane）→ 橘色「Gen3 x4 ↓」，滑鼠停留看「可到 Gen4 x4」。
・2026-12-19「不太明顯」→ 整塊有底色、有框、字放大：
    認到碟：淺綠底＋綠框，「● 待測 SSD 已認到」＋型號 · SN · FW · 容量 · PCIe 速度 · nvme0（粗體；
    重要的排前面，放不下從後面切、滑鼠停留看全部）。列高跟按鈕差不多，不擠下面的畫面。
    FAIL（掉碟、認不到碟、DUT 沒回來）：紅底「✗ 待測 SSD FAIL」＋原因；之後又認到 → 回到綠色。
    讀取中：淺黃底＋黃框；還沒讀：淺灰底＋灰框「按「檢查」從測試主機讀」。
・不自動讀（讀 id-ctrl 會叫醒 DUT，剛好碰上閒置功耗、斷電那一刻會影響量測）。
・「檢查」：從測試主機讀 nvme id-ctrl（All in Test reporthdr.read_dut，同 All in Test 待測物列），
  讀到的型號／SN／FW／容量寫進平台共用的待測物（報告表頭用同一份）。
這個檔在五個 repo 內容一樣（tests 比對雜湊），改了要一起複製。"""
from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import font as tkfont, ttk

INK, MUTED = "#1F2328", "#4A535E"
DOT = {"ok": "#1A7F37", "wait": "#BF8700", "off": "#8C959F", "fail": "#FFFFFF"}
FAIL_BG, FAIL_FG = "#CF222E", "#FFFFFF"
# 狀態 → (底色, 框線, 標題後面的狀態字)：整塊上色，一眼看得出碟在不在（12-19「不太明顯」）
LOOK = {"ok": ("#DAFBE1", "#1A7F37", "已認到"), "wait": ("#FFF8C5", "#BF8700", "讀取中"),
        "off": ("#F6F8FA", "#AFB8C1", "未讀"), "fail": (FAIL_BG, "#82071E", "FAIL")}
NA = ("", "—", "-", "None")


def ident(model="", sn="", fw="", cap="", link="", ctrl=""):
    """碟的資訊一行：型號 · SN … · FW … · 容量 · Gen4 x4 · nvme0（沒有的欄位不寫）。
    重要的排前面：畫面放不下時從後面切（12-19「不太明顯」：型號／SN／FW 一定要看得到）"""
    ok = lambda v: str(v or "").strip() not in NA and not str(v).startswith("N/A")  # noqa: E731
    parts = [str(model).strip() if ok(model) else "",
             f"SN {str(sn).strip()}" if ok(sn) else "", f"FW {str(fw).strip()}" if ok(fw) else "",
             str(cap).strip() if ok(cap) else "", str(link).strip() if ok(link) else "",
             str(ctrl).strip() if ok(ctrl) else ""]
    return " · ".join(p for p in parts if p)


GEN = ((2.5, 1), (5.0, 2), (8.0, 3), (16.0, 4), (32.0, 5), (64.0, 6))   # PCIe 每 lane 速率 GT/s → Gen
LINK_RE = re.compile(r"^(Gen\d+|[\d.]+\s*GT/s)\b.*x\d+")                # 「Gen4 x4」「Gen3 x4 ↓…」「16GT/s x4」


def _speed_width(t):
    """「Speed 16GT/s (ok), Width x4 (ok)」／「16GT/s x4」／「Gen4 x4」→ (Gen, lane 數)；認不得 → (None, None)"""
    t = str(t or "")
    m, w = re.search(r"([\d.]+)\s*GT/s", t, re.I), re.search(r"x\s*(\d+)", t, re.I)
    g = re.search(r"Gen\s*(\d+)", t, re.I)
    gen = int(g.group(1)) if g else next((n for gt, n in GEN if m and abs(float(m.group(1)) - gt) < 0.4), None)
    return gen, int(w.group(1)) if w else None


def link_txt(lnk, cap=None):
    """PCIe 速度＋lane（12-19「Gen lane 也是重點」）：lspci LnkSta「Speed 16GT/s (ok), Width x4 (ok)」→「Gen4 x4」。
    給了 LnkCap 而目前比能力低（降速／降 lane）→「Gen3 x4 ↓（可到 Gen4 x4）」；認不得 → 原樣去掉括號"""
    gen, w = _speed_width(lnk)
    if gen is None and w is None:
        parts = [re.sub(r"\s*\([^)]*\)", "", x).replace("Speed", "").replace("Width", "").strip() for x in str(lnk or "").split(",")[:2]]
        return " ".join(p for p in parts if p)
    now = " ".join(x for x in (f"Gen{gen}" if gen else "", f"x{w}" if w else "") if x)
    cg, cw = _speed_width(cap) if cap else (None, None)
    if (cg and gen and gen < cg) or (cw and w and w < cw):
        return f"{now} ↓（可到 Gen{cg or gen} x{cw or w}）"
    return now


def from_shared(S, link=""):
    """平台共用的待測物（S.dut：model／sn／fw／cap）→ 一行；沒有 SN → ""（當作還沒認到碟）"""
    try:
        d = {k: S.dut[k].get() for k in ("model", "sn", "fw", "cap")}
    except Exception:  # noqa: BLE001
        return ""
    return ident(link=link, **d) if str(d.get("sn") or "").strip() not in NA else ""


class DutInfo(tk.Frame):
    """待測物那一列最右邊的「待測 SSD」。show(state, text, tip)：state = ok／fail／wait／off"""

    def __init__(self, master, font, bg="#E7ECF2", check=None):
        super().__init__(master, bg=bg)
        self.bg, self.font, self.state, self.text, self._tip = bg, font, "off", "", ""
        self.b_chk = None
        if check is not None:                            # 按鈕先排：字很長時切字，按鈕不會被擠掉
            self.b_chk = ttk.Button(self, text="檢查", width=6, command=check)
            self.b_chk.pack(side="right", padx=(6, 4), pady=1)
        self.box = tk.Frame(self, bg=bg, highlightthickness=2)   # 整塊上色＋框線（狀態看 LOOK）
        self.box.pack(side="left", fill="both", expand=True)
        self.dot = tk.Label(self.box, text="●", bg=bg, fg=DOT["off"], font=(font, 12), pady=0)
        self.dot.pack(side="left", padx=(5, 1))
        self.tag = tk.Label(self.box, text="待測 SSD", bg=bg, fg=INK, font=(font, 12, "bold"), pady=0)
        self.tag.pack(side="left", padx=(0, 3))
        self.st = tk.Label(self.box, text="", bg=bg, fg=INK, font=(font, 12, "bold"), pady=0)   # 已認到／讀取中／未讀／FAIL
        self.st.pack(side="left", padx=(0, 6))
        # PCIe Gen／lane 獨立一格（12-19「Gen lane 也是重點」）：不跟後面的字一起被「…」切掉；降速／降 lane 變橘色
        self.lk = tk.Label(self.box, text="", bg="#FFFFFF", fg=INK, font=(font, 12, "bold"), padx=4, pady=0,
                           highlightthickness=1, highlightbackground="#1A7F37")
        self._links = {}                                   # SN → 上次讀到的 Gen／lane（跑完測試只帶型號／SN 時沿用）
        # 一行（列高跟按鈕差不多，不擠下面的畫面）：放不下 → 後面用「…」（不切半個字、不把按鈕擠掉；滑鼠停留看全部）。
        # width=1：寬度由這一列剩下的空間決定
        self.lb = tk.Label(self.box, bg=bg, fg=INK, font=(font, 11), anchor="w", width=1, pady=0)
        self.lb.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.lb.bind("<Configure>", lambda _e: self._fit(), add="+")
        self._full = ""
        try:
            from u2core.ui import Tip
            Tip(self.lb, lambda: "\n".join(x for x in (self._full, self._tip) if x) or "待測 SSD")
            Tip(self.lk, lambda: f"PCIe 目前 {self.link()}" + ("：比這顆碟的能力低（降速／降 lane），檢查插槽、轉接卡、線材" if "↓" in self.link() else ""))
            if self.b_chk is not None:
                Tip(self.b_chk, "從測試主機讀待測 SSD（nvme id-ctrl、PCIe 速度）；型號／SN／FW／容量帶進報告")
        except Exception:  # noqa: BLE001
            pass
        self.show("off", "")

    def show(self, state, text, tip=""):
        """ok：淺綠底＋綠框、碟的資訊粗體；fail：紅底「✗ 待測 SSD FAIL」＋原因；wait：淺黃底；off：淺灰底、灰字"""
        state = state if state in DOT else "off"
        if (state, text, tip) == (self.state, self.text, self._tip) and self._full:
            return
        self.state, self.text, self._tip = state, text, tip
        bad = state == "fail"
        bg, edge, word = LOOK[state]
        self.box.configure(bg=bg, highlightbackground=edge, highlightcolor=edge)
        for w in (self.dot, self.tag, self.st, self.lb):
            w.configure(bg=bg)
        self.dot.configure(fg=DOT[state], text="✗" if bad else "●")
        self.tag.configure(fg=FAIL_FG if bad else INK)
        self.st.configure(text=word, fg=FAIL_FG if bad else DOT[state])
        self._full = text or ("按「檢查」從測試主機讀（不自動讀：讀碟會叫醒 DUT，影響量測）" if self.b_chk is not None else "還沒認碟")
        self._show_link(state, text)
        self.lb.configure(fg=FAIL_FG if bad else INK if state == "ok" else MUTED,
                          font=(self.font, 11, "bold") if state in ("ok", "fail") else (self.font, 11))
        self._fit()

    @staticmethod
    def _elide(f, s, w):
        """s 放不下 w 像素 → 切到放得下、後面加「…」"""
        if f.measure(s) <= w:
            return s
        lo, hi = 0, len(s)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(s[:mid] + "…") <= w:
                lo = mid
            else:
                hi = mid - 1
        return s[:lo].rstrip(" ·") + "…"

    def _show_link(self, state, text):
        """碟的資訊裡的 Gen／lane 拿出來放在獨立的一格；沒有就用同一顆碟（同 SN）上次讀到的"""
        parts = [p for p in str(text or "").split(" · ") if p]
        lk = next((p for p in parts if LINK_RE.match(p)), "")
        sn = next((p[3:] for p in parts if p.startswith("SN ")), "")
        if lk and sn:
            self._links[sn] = lk
        elif sn and not lk:
            lk = self._links.get(sn, "")
        self._rest = " · ".join(p for p in parts if p != lk) if lk else ""
        if state == "ok" and lk:
            low = "↓" in lk
            self._lk_full = lk
            self.lk.configure(text=lk.split("（")[0].strip(), fg="#9A6700" if low else "#1A7F37",   # 「Gen3 x4 ↓」；可到多少看滑鼠停留
                              highlightbackground="#BF8700" if low else "#1A7F37")
            if not self.lk.winfo_ismapped():
                self.lk.pack(side="left", padx=(0, 6), before=self.lb)
        else:
            self._rest, self._lk_full = "", ""
            self.lk.configure(text="")
            self.lk.pack_forget()

    def link(self):
        """目前顯示的 Gen／lane（沒有 → ""；降速時含「↓（可到 …）」）"""
        return self.__dict__.get("_lk_full") or ""

    def _fit(self):
        """放得下就全寫；放不下就切到放得下、後面加「…」（Gen／lane 在自己那一格，這裡不重複）"""
        full, w = (self.__dict__.get("_rest") or self._full), self.lb.winfo_width() - 4
        txt = full
        if w > 20:
            txt = self._elide(tkfont.Font(font=self.lb.cget("font")), full, w)
        if self.lb.cget("text") != txt:
            self.lb.configure(text=txt)

    def full_text(self):
        return self._full

    def busy(self, on):
        if self.b_chk is not None:
            self.b_chk.configure(state="disabled" if on else "normal")


def read_async(widget, S, done):
    """背景讀測試主機上的 nvme0（All in Test reporthdr.read_dut）→ 主執行緒 done(state, text, tip)。
    讀到 → 寫進 S.dut（型號／SN／FW／容量）；確定沒有 NVMe → fail；測試主機沒連 → off"""
    def work():
        res = ("off", "", "測試主機沒有連線：連上後再按「檢查」")
        try:
            from u2core import reporthdr as RH
            info = RH.read_dut(widget)
            if info is None:
                pass
            elif info.get("absent"):
                res = ("fail", "測試主機上找不到 NVMe 碟", "nvme list 沒有碟：檢查 DUT 有沒有上電、PCIe 有沒有接好")
            else:
                rows = RH.nvme_four(info)
                vals = [str(v or "").strip() for _lab, v in rows]
                pci = info.get("pci") or {}
                link = link_txt(pci.get("LnkSta"), pci.get("LnkCap"))
                got = dict(zip(("model", "sn", "fw", "cap"), vals))
                ok = {k: v for k, v in got.items() if v and v not in NA and not v.startswith("N/A")}
                if ok.get("sn"):
                    res = ("ok", ident(ctrl=info.get("ctrl", ""), link=link, **got), "")

                    def put(ok=ok):
                        for k, v in ok.items():
                            try:
                                S.dut[k].set(v)
                            except Exception:  # noqa: BLE001
                                pass
                    widget.after(0, put)
                else:
                    res = ("fail", "讀不到碟的序號", "; ".join(str(info.get(k)) for k in ("id_err", "smart_err") if info.get(k)) or "nvme id-ctrl 沒有回應")
        except Exception as e:  # noqa: BLE001
            res = ("off", "", f"讀取失敗：{e}")
        try:
            widget.after(0, lambda: done(*res))
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=work, daemon=True, name="dutinfo-read").start()
