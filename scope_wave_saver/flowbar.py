# -*- coding: utf-8 -*-
"""流程進度條＋測試時間（五個工具同一份：PLP／MISC IO Lite、Power Consumption Lite、Wind tunnel test UI lite、
SPOR Lite、ScopeWaveSaver）。

・流程條（2026-12-18 使用者：「測試時間跟流水bar 要有」；12-19「統一測試流水bar（含各phase test status）」）：
  每一段都看得出狀態——✓ 完成（綠）、▶ 進行中（藍、流動條紋）、待測（灰）、✗ 失敗（紅）、■ 停止（橘）。
  段名後面可以加一小段進度（例「跑 Workload 3／8」）。
・測試時間（12-19「測試時間+預估完成時間」）：測試中「測試時間 12:34　預估完成 15:46（剩 27:10）」；
  結束後「測試時間 27:03　結束 15:46」。
・fold_rows（12-19「開始測試後 dut 底下設定頁面自動收合，底下就可以放大點」）：測試中把設定列收起來，結束放回原位。
這個檔在五個 repo 內容一樣（tests 比對雜湊），改了要一起複製。"""
from __future__ import annotations

import time
import tkinter as tk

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
