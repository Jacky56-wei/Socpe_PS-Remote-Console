# -*- coding: utf-8 -*-
"""0.100（12-10 使用者：「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）
每個 case 的 ARB 匯出成同一個 Excel 檔：
  · 「總表」工作表：Case、條件、Point、長度 s、是否已匯入／編輯（只給人看，匯入時不讀）
  · 每個 case 一張工作表「Case01」「Case02」…：內容 = 那個 case 的 N6705 CSV（說明列、%arbtype、
    VALUE,TIME,TRIGGER 表頭、點表），一列一行、逗號分開的值各一格（數字存成數字，Excel 可直接改）
匯入：讀工作表名稱的 Case 編號對回 case，把格子接回 CSV 文字，交給 u2core.arbmodule.parse_csv（跟匯入 CSV 同一套解析）。"""
from __future__ import annotations

import csv
import re

SUMMARY = "總表"
_SHEET = re.compile(r"^\s*case[ _-]*0*(\d+)\s*$", re.I)


def sheet_name(case_no):
    return f"Case{int(case_no):02d}"


def _num(s):
    try:
        f = float(s)
    except (TypeError, ValueError):
        return s
    return int(f) if re.fullmatch(r"[+-]?\d+", s.strip()) else f


def export_xlsx(path, title, cases):
    """cases = [(case_no, 條件, Point, 長度 s 或 None, 已編輯, N6705 CSV 文字)] → 存 path（.xlsx）。→ path"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = SUMMARY
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append(["每個 case 一張工作表（Case01、Case02…）＝ N6705 ARB CSV；改 VALUE／TIME／TRIGGER 後在 UI 按「⇧ 匯入…」選這個檔。"
               "工作表名稱的 Case 編號對回 case；本頁只給人看，匯入時不讀。"])
    ws.append([])
    head = ["Case", "條件", "Point", "長度 s", "已匯入／編輯", "工作表"]
    ws.append(head)
    fill = PatternFill("solid", fgColor="DDE6F0")
    for c in ws[4]:
        c.font = Font(bold=True)
        c.fill = fill
    for no, cond, pt, dur, ed, _txt in cases:
        ws.append([int(no), cond, pt, round(dur, 6) if isinstance(dur, (int, float)) else "", "是" if ed else "",
                   sheet_name(no)])
    for col, w in zip("ABCDEF", (8, 48, 16, 10, 12, 10)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=5, max_col=2, min_col=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for no, _cond, _pt, _dur, _ed, txt in cases:
        sh = wb.create_sheet(sheet_name(no))
        for ln in str(txt).splitlines():
            if not ln.strip():
                continue
            if ln.lstrip().startswith("%"):                # %arbtype=…／%constantdwell=… 整行一格
                sh.append([ln.strip()])
            else:                                          # 說明列（沒有逗號）一格；表頭／點表逗號分格，數字存數字
                sh.append([_num(c) for c in next(csv.reader([ln]))])
        for col, w in zip("ABC", (14, 14, 10)):
            sh.column_dimensions[col].width = w
    wb.save(path)
    return path


def _cell_txt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.12g}"
    return str(v).strip()


def import_xlsx(path):
    """→ {case_no: N6705 CSV 文字}（只讀名稱是 CaseNN 的工作表；空的工作表略過）"""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    out = {}
    try:
        for ws in wb.worksheets:
            m = _SHEET.match(ws.title or "")
            if not m:
                continue
            lines = []
            for row in ws.iter_rows(values_only=True):
                cells = [_cell_txt(v) for v in row]
                while cells and cells[-1] == "":
                    cells.pop()
                if cells:
                    lines.append(",".join(cells))
            if lines:
                out[int(m.group(1))] = "\r\n".join(lines) + "\r\n"
    finally:
        wb.close()
    return out
