# -*- coding: utf-8 -*-
"""Test ID case 的 N6705 ARB ↔ Excel。

0.132（12-15 使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」→「每個 case 要在同一個 sheet」
→「Test id test case 分 sheet」）：每個 Test ID 一張工作表（「Test ID 3」「Test ID 11」…），那個 Test ID 的所有 case
在同一張，一列 = 一個 ARB 點：
  Test ID｜Case｜條件｜Point｜步驟｜電壓 V｜停留 s｜Trigger｜已編輯
  · 同一個 Test ID＋Case 的列 = 那個 case 的 ARB，由上往下照順序跑（條件／Point／已編輯只寫在每個 case 第一列）
  · 可以改電壓、停留、Trigger，也可以插入／刪除列；插入的列 Test ID、Case 留空 = 跟上一列同一個 case
  · 單一 Test ID 匯出（⇩ 匯出…）跟全部 Test ID 匯出（⇩ 全部 Test ID…）同一個格式
匯入：每個 Test ID＋Case 的點接回 N6705 CSV 文字（%arbtype + VALUE,TIME,TRIGGER），交給 u2core.arbmodule.parse_csv
（跟匯入 CSV 同一套解析、可帶單位）。舊格式照樣能讀：0.100 每個 case 一張工作表「Case01」…（Test ID = None，套到
目前的 Test ID）、0.132 「TID11_Case01」…。"""
from __future__ import annotations

import csv
import re

SHEET = "ARB"                                                      # 沒有 Test ID 時的工作表名稱
SUMMARY = "總表"                                                   # 0.100／0.132 舊格式的總表（匯入時不讀）
HEAD = ["Test ID", "Case", "條件", "Point", "步驟", "電壓 V", "停留 s", "Trigger", "已編輯"]
NOTE = ("一列 = 一個 ARB 點：電壓 V 停留 s（Trigger 1 = 這一點開始時送觸發）。同一個 Test ID＋Case 的列就是那個 case 的 ARB，"
        "由上往下照順序跑；可以改電壓、停留、Trigger，也可以插入／刪除列（插入的列 Test ID、Case 留空 = 跟上一列同一個 case）。"
        "改好後在 UI 按「⇧ 匯入…」選這個檔，一次套回；沒改的 case 不會標「已編輯」。")
_SHEET = re.compile(r"^\s*case[ _-]*0*(\d+)\s*$", re.I)
_SHEET_TID = re.compile(r"^\s*(?:TID|T|Test\s*ID)\s*0*(\d+)[ _-]*case[ _-]*0*(\d+)\s*$", re.I)
_SHEET_TIDONLY = re.compile(r"^\s*(?:TID|T|Test\s*ID)\s*0*(\d+)\s*$", re.I)


def tid_sheet(tid):
    """每個 Test ID 一張工作表的名稱：Test ID 11（沒有 Test ID → ARB）"""
    return f"Test ID {int(tid)}" if tid else SHEET
_INT = re.compile(r"(\d+)")


def sheet_name(case_no, tid=None):
    """舊格式的工作表名稱：Case01；有 tid → TID11_Case01（匯入時的顯示名稱也用）"""
    return f"TID{int(tid)}_Case{int(case_no):02d}" if tid is not None else f"Case{int(case_no):02d}"


def _num(s):
    try:
        f = float(s)
    except (TypeError, ValueError):
        return s
    return int(f) if re.fullmatch(r"[+-]?\d+", str(s).strip()) else f


def steps_of(txt):
    """N6705 CSV 文字（arbmodule.csv_text）→ [(電壓, 停留 s, trigger)]；Constant Dwell → 每點停留 = %constantdwell"""
    cdw, hdr, out = None, None, []
    for ln in str(txt).splitlines():
        s = ln.strip()
        if not s:
            continue
        low = s.lower().replace(" ", "")
        if low.startswith("%constantdwell="):
            cdw = _num(low.split("=", 1)[1])
            continue
        if low.startswith("%"):
            continue
        cells = [c.strip() for c in next(csv.reader([s]))]
        if hdr is None:
            if cells and cells[0].upper() == "VALUE":
                hdr = [c.upper() for c in cells]
            continue
        v = _num(cells[0])
        if len(hdr) >= 2 and len(cells) >= 2:
            out.append((v, _num(cells[1]), int(float(cells[2])) if len(cells) > 2 and cells[2] != "" else 0))
        else:
            out.append((v, cdw, 0))
    return out


def export_table(path, title, groups):
    """groups = [(Test ID 編號, Test ID 名稱, cases)]，cases = [(case_no, 條件, Point, 長度 s, 已編輯, N6705 CSV 文字)]
    → 存 path（.xlsx）：每個 Test ID 一張工作表（tid_sheet），那個 Test ID 的所有 case 在同一張、一列一個點。→ path"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill("solid", fgColor="DDE6F0")
    band = (PatternFill("solid", fgColor="F3F6FA"), None)            # case 一個淺底、一個白底，好分
    for tid, tname, cases in groups:
        ws = wb.create_sheet(tid_sheet(tid))
        ws.append([f"{tname or tid_sheet(tid)} — {title}" if tname else title])
        ws["A1"].font = Font(bold=True, size=12)
        ws.append([NOTE])
        ws.append([])
        ws.append(HEAD)
        for c in ws[4]:
            c.font = Font(bold=True)
            c.fill = head_fill
        for k_case, (no, cond, pt, _dur, ed, txt) in enumerate(cases):
            fill = band[k_case % 2]
            for k, (v, t, tr) in enumerate(steps_of(txt), 1):
                first = k == 1
                ws.append([int(tid), int(no), cond if first else None, pt if first else None, k, v, t, int(tr),
                           ("是" if ed else "") if first else None])
                if fill is not None:
                    for c in ws[ws.max_row]:
                        c.fill = fill
                if first:
                    for c in ws[ws.max_row][:4]:
                        c.font = Font(bold=True)
        for col, w in zip("ABCDEFGHI", (8, 6, 44, 18, 6, 10, 12, 8, 8)):
            ws.column_dimensions[col].width = w
        for row in ws.iter_rows(min_row=5, min_col=3, max_col=4):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A5"
        ws.auto_filter.ref = f"A4:I{max(ws.max_row, 4)}"
    if not wb.worksheets:
        wb.create_sheet(SHEET)
    wb.save(path)
    return path


def export_xlsx(path, title, cases, tid=None):
    """單一 Test ID：cases 同 export_table；tid = Test ID 編號（匯入時對回那個 Test ID）。→ path"""
    return export_table(path, title, [(tid if tid is not None else 0, "", cases)])


def export_all_xlsx(path, title, groups):
    """全部 Test ID 一個 Excel（每個 Test ID 一張工作表）。→ path"""
    return export_table(path, title, groups)


def _cell_txt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.12g}"
    return str(v).strip()


def _int_of(v):
    m = _INT.search(_cell_txt(v))
    return int(m.group(1)) if m else None


def _col(head, *keys):
    for i, h in enumerate(head):
        hh = h.replace(" ", "").upper()
        if any(hh == k or hh.startswith(k) for k in keys):
            return i
    return None


def _read_table(ws, tid0=None):
    """表格格式（一列一個點）→ [(Test ID or None, case_no, N6705 CSV 文字)]；沒有表頭 → None。
    tid0 = 工作表名稱的 Test ID（「Test ID 11」），Test ID 欄留空時用"""
    rows = list(ws.iter_rows(values_only=True))

    def is_head(r):                                    # 表頭列：有一格就是「Test ID」、一格就是「Case」（說明列整句不算）
        cells = {_cell_txt(c).replace(" ", "").upper() for c in (r or [])}
        return "TESTID" in cells and "CASE" in cells
    hi = next((i for i, r in enumerate(rows[:30]) if is_head(r)), None)
    if hi is None:
        return None
    head = [_cell_txt(c) for c in rows[hi]]
    ci_t, ci_c = _col(head, "TESTID"), _col(head, "CASE")
    ci_v, ci_d, ci_g = _col(head, "電壓", "VALUE"), _col(head, "停留", "TIME", "DWELL"), _col(head, "TRIG")
    if None in (ci_t, ci_c, ci_v, ci_d):
        return None
    order, pts = [], {}
    tid, no = tid0, None
    for r in rows[hi + 1:]:
        r = list(r or [])
        cell = (lambda i: r[i] if i is not None and i < len(r) else None)
        v = _cell_txt(cell(ci_v))
        if v == "":
            continue
        t2, n2 = _int_of(cell(ci_t)), _int_of(cell(ci_c))
        tid = t2 if t2 is not None else tid
        no = n2 if n2 is not None else no
        if no is None:
            continue
        key = (tid if tid else None, no)
        if key not in pts:
            pts[key] = []
            order.append(key)
        g = _cell_txt(cell(ci_g)) or "0"
        pts[key].append(f"{v},{_cell_txt(cell(ci_d))},{g}")
    return [(k[0], k[1], "%arbtype=arbuservolt\r\nVALUE,TIME,TRIGGER\r\n" + "\r\n".join(pts[k]) + "\r\n") for k in order]


def read_sheets(path):
    """→ [(Test ID 編號 or None, case_no, N6705 CSV 文字)]。
    0.132 表格格式（每個 Test ID 一張「Test ID 11」，一列一個點）；舊格式：TIDnn_CaseNN → (nn, NN)、CaseNN → (None, NN)；
    總表與空的工作表略過"""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            t = ws.title or ""
            m2, m = _SHEET_TID.match(t), _SHEET.match(t)
            if not (m2 or m):
                if t.strip() != SUMMARY:
                    m3 = _SHEET_TIDONLY.match(t)
                    got = _read_table(ws, int(m3.group(1)) if m3 else None)
                    if got:
                        out += got
                continue
            lines = []
            for row in ws.iter_rows(values_only=True):
                cells = [_cell_txt(v) for v in row]
                while cells and cells[-1] == "":
                    cells.pop()
                if cells:
                    lines.append(",".join(cells))
            if lines:
                txt = "\r\n".join(lines) + "\r\n"
                out.append((int(m2.group(1)), int(m2.group(2)), txt) if m2 else (None, int(m.group(1)), txt))
    finally:
        wb.close()
    return out


def import_xlsx(path):
    """舊介面：→ {case_no: N6705 CSV 文字}（不分 Test ID）"""
    return {no: txt for _tid, no, txt in read_sheets(path)}
