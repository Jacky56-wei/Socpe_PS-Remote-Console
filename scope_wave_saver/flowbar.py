# -*- coding: utf-8 -*-
"""流程進度條＋測試時間（五個工具同一份：PLP／MISC IO Lite、Power Consumption Lite、Wind tunnel test UI lite、
SPOR Lite、ScopeWaveSaver）。

・流程條（2026-12-18 使用者：「測試時間跟流水bar 要有」；12-19「統一測試流水bar（含各phase test status）」）：
  每一段都看得出狀態——✓ 完成（綠）、▶ 進行中（藍、流動條紋）、待測（灰）、✗ 失敗（紅）、■ 停止（橘）。
  段名後面可以加一小段進度（例「跑 Workload 3／8」）。
・測試時間（12-19「測試時間+預估完成時間」）：測試中「測試時間 12:34　預估完成 15:46（剩 27:10）」；
  結束後「測試時間 27:03　結束 15:46」。
・fold_rows（12-19「開始測試後 dut 底下設定頁面自動收合，底下就可以放大點」）：測試中把設定列收起來，結束放回原位。
・字放不下（12-19「再檢查是否有文字框顯示不完整的」）：
  fit_label  訊息列、資料夾：長路徑先縮成「…/最後兩層」，再放不下後面「…」，滑鼠停留看全文。
  wrap_label 通道小卡：太長就換行。
  fit_tree   結果表：欄寬照內容分（放得下就全放），還放不下的格子後面「…」，滑鼠停在格子上看全文；
             tv.item(iid, "values")／tv.set() 讀回來仍是完整的字（程式、測試照用）。
這個檔在五個 repo 內容一樣（tests 比對雜湊），改了要一起複製。"""
from __future__ import annotations

import re
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

DONE, NOW, TODO = ("#DAFBE1", "#116329"), ("#0B78B0", "#FFFFFF"), ("#EAEEF2", "#5B636B")
FAIL, STOP = ("#FFEBE9", "#B4141F"), ("#FFF1E5", "#BC4C00")
MARK = {"done": "✓ ", "now": "▶ ", "todo": "", "fail": "✗ ", "stop": "■ "}
COLOR = {"done": DONE, "now": NOW, "todo": TODO, "fail": FAIL, "stop": STOP}


def mmss(s):
    s = max(0, int(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def eta(elapsed, pct):
    """依目前進度推算剩餘秒數；進度太少還估不準 → None"""
    return elapsed * (100 - pct) / pct if pct >= 3 and elapsed >= 2 else None


def hm(t):
    """epoch → 「15:46」；跨日加「明天」"""
    lt, today = time.localtime(t), time.localtime()
    return ("明天 " if (lt.tm_year, lt.tm_yday) != (today.tm_year, today.tm_yday) and t > time.time() else "") + time.strftime("%H:%M", lt)


def clock_text(elapsed, left=None, end=None, head=""):
    """測試時間的字（五個工具同一個寫法）。
    測試中：left = 預估剩餘秒數（None = 還估不出來）→「測試時間 12:34　預估完成 15:46（剩 27:10）」
    結束：end = 結束時刻 epoch →「測試時間 27:03　結束 15:46」。head 放在最前面（例「LOOP 2／3　」「45 %　」）"""
    s = f"{head}測試時間 {mmss(elapsed)}"
    if end is not None:
        return s + f"　結束 {hm(end)}"
    if left is None:
        return s + "　預估完成 估算中…"
    return s + f"　預估完成 {hm(time.time() + left)}（剩 {mmss(left)}）"


def states(steps, now, run, bad=None):
    """每一段的狀態 [done／now／todo／fail／stop]。
    now：正在做（或停在）哪一段；"完成" → 全部完成；None → 全部待測。bad："fail"／"stop" → now 那段標失敗／停止"""
    n = len(steps)
    at = n if now == "完成" else steps.index(now) if now in steps else -1
    out = []
    for i in range(n):
        out.append("done" if i < at else "todo" if i > at or at < 0 else bad if bad in ("fail", "stop") else "now")
    return out


class FlowBar(tk.Canvas):
    H = 28

    def __init__(self, master, font):
        super().__init__(master, height=self.H, bg="#FFFFFF", highlightthickness=0)
        self.font, self.steps, self.now, self.run, self.bad, self.notes, self._k, self._sig = font, (), None, False, None, {}, 0, None
        self._box, self._last = (0, 0), None
        self.bind("<Configure>", lambda _e: self._draw(True))
        self._move()

    def show(self, steps, now, run, bad=None, notes=None):
        """now：正在做的那一段（名稱或 None）；run=False 且 now=None → 全部灰色；now == "完成" → 全部綠色。
        bad："fail" → now 那段紅色 ✗、"stop" → 橘色 ■（前面完成、後面待測）；now 不在 steps 裡 → 用最後跑到的那一段。
        "result" → 流程都跑完但判定 FAIL：最後一段紅色 ✗。notes：{段名: 小字進度}"""
        steps = tuple(steps)
        if run and now in steps:
            self._last = (steps, now)
        if bad == "result":                              # 測完但判定 FAIL → 最後一段（判定／整理結果）標 ✗
            now, bad = (steps[-1] if steps else None), "fail"
        elif bad and now not in steps:                   # 出錯／停止後 stage 被清掉 → 停在最後跑到的那一段
            now = self._last[1] if self._last and self._last[0] == steps else None
        self.steps, self.now, self.run, self.bad, self.notes = steps, now, bool(run), bad, dict(notes or {})
        self._draw()

    def status(self):
        """[(段名, 狀態)]：測試、報告用"""
        return list(zip(self.steps, states(self.steps, self.now, self.run, self.bad)))

    def _draw(self, force=False):
        sig = (self.steps, self.now, self.run, self.bad, tuple(sorted(self.notes.items())), self.winfo_width())
        if sig == self._sig and not force:
            return
        self._sig = sig
        self.delete("all")
        w, n = self.winfo_width(), len(self.steps)
        if w < 50 or not n:
            return
        a = 10                                           # 箭頭寬度
        s = (w - a) / n
        st = states(self.steps, self.now, self.run, self.bad)
        moving = -1
        for i, (t, k) in enumerate(zip(self.steps, st)):
            c = COLOR[k]
            x, y = i * s, i * s + s - 2
            p = [x, 1, y, 1, y + a, self.H / 2, y, self.H - 1, x, self.H - 1]
            if i:
                p += [x + a, self.H / 2]
            self.create_polygon(p, fill=c[0], outline="")
            if k == "now":
                self._box, moving = (x + a, y - 2), i
            note = self.notes.get(t)
            self.create_text((x + y + a) / 2, self.H / 2, text=MARK[k] + t + (f"  {note}" if note else ""), fill=c[1], font=self.font)
        if moving >= 0 and self.run:
            for _j in range(4):
                self.create_line(0, 0, 0, 0, fill="#7CC4E8", width=4, tags="flow")
            self.tag_raise("flow")

    def _move(self):
        try:
            if self.run and self.winfo_viewable() and self.find_withtag("flow"):
                self._k += 1
                x0, x1 = self._box
                w = max(1, x1 - x0)
                for j, it in enumerate(self.find_withtag("flow")):
                    x = x0 + (self._k * 4 + j * w / 4) % w
                    self.coords(it, x, self.H - 3, min(x + 14, x1), self.H - 3)
            self.after(80, self._move)
        except tk.TclError:
            pass


def fold_rows(rows, on, saved=None):
    """測試中收起設定列（溫度卡、參數列…），結束放回原位。
    on=True → 收起目前有顯示的，回傳要放回去用的紀錄；on=False → 照紀錄（saved）放回原本的位置與 pack 參數"""
    if on:
        out = []
        for w in rows:
            try:
                if w.winfo_manager() != "pack":
                    continue
                sl = w.master.pack_slaves()
                i = sl.index(w)
                out.append((w, dict(w.pack_info()), sl[i - 1] if i else None, sl[i + 1] if i + 1 < len(sl) else None))
            except (tk.TclError, ValueError):
                continue
        for w, *_x in out:
            w.pack_forget()
        return out
    for w, info, prev, nxt in saved or []:
        info.pop("in", None)
        try:
            if prev is not None and prev.winfo_manager() == "pack":
                w.pack(after=prev, **info)
            elif nxt is not None and nxt.winfo_manager() == "pack":
                w.pack(before=nxt, **info)
            else:
                w.pack(**info)
        except tk.TclError:
            pass
    return []


# ===================================================== 字放不下（12-19「再檢查是否有文字框顯示不完整的」）
ELL = "…"
_PATH = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\\/\s，。；：、「」（）()]+){3,}")
_FONTS = {}


def short_paths(text):
    """長路徑只留最後兩層：「/home/a/b/結果/x.html」→「…/結果/x.html」"""
    return _PATH.sub(lambda m: ELL + "/" + "/".join(re.split(r"[\\/]", m.group(0))[-2:]), str(text))


def _font(w, f=None):
    """元件的字型（tk 的 font 選項；ttk 沒設就看 style）→ tkfont.Font（同一種只建一次）"""
    if f is None:
        try:
            f = w.cget("font")
        except tk.TclError:
            f = ""
        if not str(f):
            try:
                st = ttk.Style(w)
                f = st.lookup(str(w.cget("style")) or w.winfo_class(), "font") or st.lookup(w.winfo_class(), "font")
            except tk.TclError:
                f = ""
    name = str(f) or "TkDefaultFont"
    key = (id(w.tk), name)                               # 每個 Tk 各一份（測試會開關好幾個視窗；關掉的那個量不了字）
    if key not in _FONTS:
        try:
            _FONTS[key] = tkfont.nametofont(name, root=w) if name in tkfont.names(w) else tkfont.Font(w, font=f)
        except (tk.TclError, TypeError):
            _FONTS[key] = tkfont.nametofont("TkDefaultFont", root=w)
    return _FONTS[key]


def elide(font, text, width):
    """每一行放得下 width 像素就原樣；放不下切到放得下＋「…」"""
    out = []
    for s in str(text).split("\n"):
        if font.measure(s) <= width:
            out.append(s)
            continue
        lo, hi = 0, len(s)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.measure(s[:mid] + ELL) <= width:
                lo = mid
            else:
                hi = mid - 1
        out.append(s[:lo].rstrip() + ELL)
    return "\n".join(out)


class Hover:
    """滑鼠停留 0.4 秒顯示全文的小框；不超出螢幕右邊、下邊"""

    def __init__(self, w):
        self.w, self.top, self.job, self.txt = w, None, None, ""

    def show(self, text, x, y):
        if text == self.txt and (self.top is not None or self.job):
            return
        self.hide()
        self.txt = text
        if text:
            self.job = self.w.after(400, lambda: self._pop(x, y))

    def _pop(self, x, y):
        self.job = None
        try:
            if not self.w.winfo_viewable():
                return
            t = self.top = tk.Toplevel(self.w)
            t.wm_overrideredirect(True)
            tk.Label(t, text=self.txt, bg="#FFFBE6", relief="solid", bd=1, padx=6, pady=3, justify="left",
                     wraplength=760).pack()
            t.update_idletasks()
            sw, sh = t.winfo_screenwidth(), t.winfo_screenheight()
            t.geometry(f"+{max(0, min(x + 12, sw - t.winfo_reqwidth() - 4))}+{max(0, min(y + 16, sh - t.winfo_reqheight() - 4))}")
        except tk.TclError:
            self.top = None

    def hide(self, _e=None):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except (tk.TclError, ValueError):
                pass
        self.job, self.txt = None, ""
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
            self.top = None


def fit_label(lbl, var=None, paths=True, hover=True):
    """lbl 的字放不下就切：長路徑先縮成「…/最後兩層」，還放不下後面「…」；被縮過的滑鼠停留看全文。
    var：原本的 textvariable（之後照樣 var.set()）。lbl 的寬度要由版面決定（width=固定字數，或 width=1＋fill="x"）。
    沒有 var：之後用 lbl.fit_set(文字) 改字。lbl.full_text() = 完整的字。hover=False：自己另外掛說明框"""
    st = {"full": var.get() if var is not None else str(lbl.cget("text")), "cut": False}
    hv = Hover(lbl)

    def paint(*_a):
        try:
            if var is not None:
                st["full"] = var.get()
            full = st["full"]
            txt = short_paths(full) if paths else full
            try:
                pad = 2 * int(str(lbl.cget("padx") or 0)) + 6
            except (tk.TclError, ValueError):
                pad = 6
            w = lbl.winfo_width() - pad
            if w > 20:
                txt = elide(_font(lbl), txt, w)
            st["cut"] = txt != full
            if str(lbl.cget("text")) != txt:
                lbl.configure(text=txt)
        except tk.TclError:
            pass

    if var is not None:
        lbl.configure(textvariable="")
        cb = var.trace_add("write", paint)
        lbl.bind("<Destroy>", lambda _e: _untrace(var, cb), add="+")
    lbl.bind("<Configure>", paint, add="+")
    if hover:
        lbl.bind("<Enter>", lambda e: hv.show(st["full"] if st["cut"] else "", e.x_root, e.y_root), add="+")
        lbl.bind("<Leave>", hv.hide, add="+")
    lbl.fit_set = lambda t: (st.__setitem__("full", str(t)), paint())
    lbl.full_text = lambda: st["full"]
    paint()
    return lbl


def _untrace(var, cb):
    try:
        var.trace_remove("write", cb)
    except (tk.TclError, ValueError):
        pass


def wrap_label(lbl, pad=4):
    """字太長就換行（寬度由版面決定：width=1＋fill="x"）"""
    lbl.configure(width=1, justify="left")

    def on(_e=None):
        try:
            w = lbl.winfo_width() - pad
            if w > 20 and str(lbl.cget("wraplength")) != str(w):
                lbl.configure(wraplength=w)
        except tk.TclError:
            pass
    lbl.bind("<Configure>", on, add="+")
    return lbl


MEASURE_ROWS = 400                                   # 算欄寬最多看幾列（太多列只影響速度）


def fit_tree(tv, ratios=None, pad=16):
    """欄寬照內容分：全部放得下 → 每欄給夠、剩的照比例；放不下 → 先給短的欄，長的欄分剩下的。
    還放不下的格子後面「…」，滑鼠停在格子上看全文。tv.item(iid, "values")／tv.set() 讀回來是完整的字。
    ratios：各欄的比例（預設用現在的欄寬）。表格縮放時自己重算"""
    if not hasattr(tv, "_fit_full"):
        _fit_install(tv)
    cols = list(tv.cget("columns"))
    if not cols:
        return
    if ratios is not None:
        tv._fit_ratio = list(ratios)
    r = tv._fit_ratio if len(getattr(tv, "_fit_ratio", ())) == len(cols) else [max(1, int(tv.column(c, "width"))) for c in cols]
    tv._fit_ratio = r
    W = tv.winfo_width() - 2
    if W < 60:
        W = sum(int(tv.column(c, "width")) for c in cols)
    st = ttk.Style(tv)
    sty = str(tv.cget("style")) or "Treeview"
    bf = _font(tv, st.lookup(sty, "font") or st.lookup("Treeview", "font") or "TkDefaultFont")
    hf = _font(tv, st.lookup(f"{sty}.Heading", "font") or st.lookup("Heading", "font") or "TkHeadingFont")
    kids = tv.get_children()
    need = []
    for i, c in enumerate(cols):
        n = hf.measure(str(tv.heading(c, "text") or "")) + pad
        for iid in kids[:MEASURE_ROWS]:
            v = tv._fit_full.get(iid)
            if v is not None and i < len(v):
                n = max(n, bf.measure(str(v[i])) + pad)
        need.append(n)
    tot = float(sum(r)) or 1.0
    if sum(need) <= W:
        extra = W - sum(need)
        width = [need[i] + extra * r[i] / tot for i in range(len(cols))]
    else:
        width = [min(need[i], W * r[i] / tot) for i in range(len(cols))]
        for _ in range(4):                               # 剩下的分給還不夠的欄（照缺多少）
            left = W - sum(width)
            short = [need[i] - width[i] for i in range(len(cols))]
            if left < 2 or sum(short) <= 0:
                break
            width = [width[i] + min(short[i], left * short[i] / sum(short)) for i in range(len(cols))]
    for c, w in zip(cols, width):
        tv.column(c, width=max(30, int(w)))
    tv._fit_w = [max(30, int(w)) for w in width]
    tv._fit_font = bf
    for iid in kids:
        _fit_row(tv, iid)


def _fit_row(tv, iid):
    full = tv._fit_full.get(iid)
    ws = getattr(tv, "_fit_w", None)
    if full is None or not ws:
        return
    disp = tuple(elide(tv._fit_font, x, ws[i] - 12) if i < len(ws) and isinstance(x, str) and x else x
                 for i, x in enumerate(full))
    try:
        tv._fit_orig_item(iid, values=disp)
    except tk.TclError:
        pass


def _fit_install(tv):
    """tv.insert／item／set／delete 換成會記完整字的版本（只換這一個表格）"""
    tv._fit_full = {}
    oi, oins, oset, odel = tv.item, tv.insert, tv.set, tv.delete
    tv._fit_orig_item = oi

    def _full(vals):
        return tuple(str(x) if not isinstance(x, str) else x for x in vals) if not isinstance(vals, str) else tuple(tv.tk.splitlist(vals))

    def insert(parent, index, iid=None, **kw):
        res = oins(parent, index, iid, **kw)
        if "values" in kw:
            tv._fit_full[res] = _full(kw["values"])
            _fit_row(tv, res)
        return res

    def item(iid, option=None, **kw):
        if "values" in kw:
            tv._fit_full[iid] = _full(kw["values"])
            res = oi(iid, option, **kw)
            _fit_row(tv, iid)
            return res
        res = oi(iid, option, **kw)
        full = tv._fit_full.get(iid)
        if full is not None:
            if option == "values":
                return full
            if option is None and not kw and isinstance(res, dict):
                res = dict(res)
                res["values"] = list(full)
        return res

    def set_(iid, column=None, value=None):
        cols = list(tv.cget("columns"))
        full = tv._fit_full.get(iid)
        if full is None:
            return oset(iid, column, value)
        if value is not None:
            k = cols.index(column) if column in cols else int(str(column).lstrip("#")) - 1
            v = list(full) + [""] * (len(cols) - len(full))
            v[k] = value
            tv._fit_full[iid] = tuple(v)
            _fit_row(tv, iid)
            return ""
        if column is None:
            return {c: (full[i] if i < len(full) else "") for i, c in enumerate(cols)}
        k = cols.index(column) if column in cols else int(str(column).lstrip("#")) - 1
        return full[k] if k < len(full) else ""

    def delete(*items):
        for x in items:
            tv._fit_full.pop(x, None)
        return odel(*items)

    tv.insert, tv.item, tv.set, tv.delete = insert, item, set_, delete
    for iid in tv.get_children():                        # 裝之前就有的列
        tv._fit_full[iid] = _full(oi(iid, "values"))
    hv = Hover(tv)

    def motion(e):
        iid, col = tv.identify_row(e.y), tv.identify_column(e.x)
        full = tv._fit_full.get(iid) if iid else None
        try:
            k = int(col.lstrip("#")) - 1 if col else -1
            disp = oi(iid, "values") if iid else ()
        except (tk.TclError, ValueError):
            k, disp = -1, ()
        if full and 0 <= k < len(full) and k < len(disp) and str(disp[k]) != str(full[k]):
            hv.show(str(full[k]), e.x_root, e.y_root)
        else:
            hv.hide()
    tv.bind("<Motion>", motion, add="+")
    tv.bind("<Leave>", hv.hide, add="+")
    job = {"id": None}

    def resized(_e):
        if job["id"]:
            try:
                tv.after_cancel(job["id"])
            except (tk.TclError, ValueError):
                pass
        job["id"] = tv.after(150, lambda: (job.__setitem__("id", None), fit_tree(tv)))
    tv.bind("<Configure>", resized, add="+")
