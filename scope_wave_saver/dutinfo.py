# -*- coding: utf-8 -*-
"""待測 SSD（NVMe）即時資訊：五個工具同一個位置、同一個樣子（PLP／MISC IO Lite、Power Consumption Lite、
Wind tunnel test UI lite、SPOR Lite、ScopeWaveSaver）。

2026-12-19 使用者：「統一待測物 nvme ssd 資訊位置」「若有出現 fail，待測物即時資訊也會跟著變，非 fail 還出現認到碟資訊」
・位置：② 測試設定的標題列右邊（DUT 規格按鈕正上方）。
・認到碟：● 綠點＋型號 · SN · FW · 容量 · PCIe 速度。
・FAIL（掉碟、認不到碟、DUT 沒回來）：整塊紅底「✗ 待測 SSD」＋原因；之後又認到 → 回到綠點＋碟的資訊。
・還沒讀：灰點「按「檢查」從測試主機讀」；讀取中：黃點。不自動讀（讀 id-ctrl 會叫醒 DUT，剛好碰上閒置功耗、斷電那一刻會影響量測）。
・「檢查」：從測試主機讀 nvme id-ctrl（All in Test reporthdr.read_dut，同 All in Test 待測物列），
  讀到的型號／SN／FW／容量寫進平台共用的待測物（報告表頭用同一份）。
這個檔在五個 repo 內容一樣（tests 比對雜湊），改了要一起複製。"""
from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import font as tkfont, ttk

INK, MUTED = "#1F2328", "#4A535E"
DOT = {"ok": "#1A7F37", "wait": "#D4A72C", "off": "#C9CED4", "fail": "#FFFFFF"}
FAIL_BG, FAIL_FG = "#CF222E", "#FFFFFF"
NA = ("", "—", "-", "None")


def ident(model="", sn="", fw="", cap="", link="", ctrl=""):
    """碟的資訊一行：nvme0 · 型號 · SN … · FW … · 容量 · 16GT/s x4（沒有的欄位不寫）"""
    ok = lambda v: str(v or "").strip() not in NA and not str(v).startswith("N/A")  # noqa: E731
    parts = [str(ctrl).strip() if ok(ctrl) else "", str(model).strip() if ok(model) else "",
             f"SN {str(sn).strip()}" if ok(sn) else "", f"FW {str(fw).strip()}" if ok(fw) else "",
             str(cap).strip() if ok(cap) else "", str(link).strip() if ok(link) else ""]
    return " · ".join(p for p in parts if p)


def link_txt(lnk):
    """lspci LnkSta「Speed 16GT/s (ok), Width x4 (ok)」→「16GT/s x4」"""
    parts = [re.sub(r"\s*\([^)]*\)", "", x).replace("Speed", "").replace("Width", "").strip() for x in str(lnk or "").split(",")[:2]]
    return " ".join(p for p in parts if p)


def from_shared(S, link=""):
    """平台共用的待測物（S.dut：model／sn／fw／cap）→ 一行；沒有 SN → ""（當作還沒認到碟）"""
    try:
        d = {k: S.dut[k].get() for k in ("model", "sn", "fw", "cap")}
    except Exception:  # noqa: BLE001
        return ""
    return ident(link=link, **d) if str(d.get("sn") or "").strip() not in NA else ""


class DutInfo(tk.Frame):
    """② 測試設定標題列右邊的「待測 SSD」。show(state, text, tip)：state = ok／fail／wait／off"""

    def __init__(self, master, font, bg="#E7ECF2", check=None):
        super().__init__(master, bg=bg)
        self.bg, self.font, self.state, self.text, self._tip = bg, font, "off", "", ""
        self.b_chk = None
        if check is not None:                            # 按鈕先排：字很長時切字，按鈕不會被擠掉
            self.b_chk = ttk.Button(self, text="檢查", width=6, command=check)
            self.b_chk.pack(side="right", padx=(6, 4), pady=1)
        self.box = tk.Frame(self, bg=bg)
        self.box.pack(side="left", fill="both", expand=True)
        self.dot = tk.Label(self.box, text="●", bg=bg, fg=DOT["off"], font=(font, 12))
        self.dot.pack(side="left", padx=(6, 2))
        self.tag = tk.Label(self.box, text="待測 SSD", bg=bg, fg=INK, font=(font, 11, "bold"))
        self.tag.pack(side="left", padx=(0, 8))
        # 字放不下 → 後面用「…」（不切半個字、不把按鈕擠掉；滑鼠停留看全部）。width=1：寬度由這一列剩下的空間決定
        self.lb = tk.Label(self.box, bg=bg, fg=INK, font=(font, 11), anchor="w", width=1)
        self.lb.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.lb.bind("<Configure>", lambda _e: self._fit(), add="+")
        self._full = ""
        try:
            from u2core.ui import Tip
            Tip(self.lb, lambda: "\n".join(x for x in (self._full, self._tip) if x) or "待測 SSD")
            if self.b_chk is not None:
                Tip(self.b_chk, "從測試主機讀待測 SSD（nvme id-ctrl、PCIe 速度）；型號／SN／FW／容量帶進報告")
        except Exception:  # noqa: BLE001
            pass
        self.show("off", "")

    def show(self, state, text, tip=""):
        """ok：綠點＋碟的資訊；fail：整塊紅底「✗ 待測 SSD」＋原因；wait：黃點；off：灰點、灰字"""
        state = state if state in DOT else "off"
        if (state, text, tip) == (self.state, self.text, self._tip) and self._full:
            return
        self.state, self.text, self._tip = state, text, tip
        bad = state == "fail"
        bg = FAIL_BG if bad else self.bg
        for w in (self.box, self.dot, self.tag, self.lb):
            w.configure(bg=bg)
        self.dot.configure(fg=DOT[state], text="✗" if bad else "●")
        self.tag.configure(fg=FAIL_FG if bad else INK)
        self._full = text or ("按「檢查」從測試主機讀（不自動讀：讀碟會叫醒 DUT，影響量測）" if self.b_chk is not None else "還沒認碟")
        self.lb.configure(fg=FAIL_FG if bad else INK if state == "ok" else MUTED)
        self._fit()

    def _fit(self):
        """放得下就全寫；放不下就切到放得下、後面加「…」"""
        full, w = self._full, self.lb.winfo_width() - 4
        txt = full
        if w > 20:
            f = tkfont.Font(font=self.lb.cget("font"))
            if f.measure(full) > w:
                lo, hi = 0, len(full)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.measure(full[:mid] + "…") <= w:
                        lo = mid
                    else:
                        hi = mid - 1
                txt = full[:lo].rstrip(" ·") + "…"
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
                link = link_txt((info.get("pci") or {}).get("LnkSta"))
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
