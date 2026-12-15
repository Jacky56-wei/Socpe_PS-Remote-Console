# -*- coding: utf-8 -*-
"""0.100（12-10 使用者：「6705 ARB 匯入匯出可以用 Excel 在同一份表格嗎？比較好整理」）
每個 case 的 ARB 匯出成同一個 Excel 檔：
  · 「總表」工作表：Case、條件、Point、長度 s、是否已匯入／編輯（只給人看，匯入時不讀）
  · 每個 case 一張工作表「Case01」「Case02」…：內容 = 那個 case 的 N6705 CSV（說明列、%arbtype、
    VALUE,TIME,TRIGGER 表頭、點表），一列一行、逗號分開的值各一格（數字存成數字，Excel 可直接改）
匯入：讀工作表名稱的 Case 編號對回 case，把格子接回 CSV 文字，交給 u2core.arbmodule.parse_csv（跟匯入 CSV 同一套解析）。

0.132（12-15 使用者：「ARB test case 優化用 excel 一次性匯入所有行為 by each test id test case」）：
全部 Test ID 一個 Excel（export_all_xlsx）：「總表」多一欄 Test ID（工作表欄點了跳過去），每個 case 一張工作表
「TID11_Case01」…；匯入（read_sheets）讀到 TIDnn_CaseNN → 套到那個 Test ID 的那個 case，一次全部套完。
舊的單一 Test ID 檔（Case01…）照樣能匯入（套到目前的 Test ID）。"""
from __future__ import annotations

import csv
import re

SUMMARY = "總表"
_SHEET = re.compile(r"^\s*case[ _-]*0*(\d+)\s*$", re.I)
_SHEET_TID = re.compile(r"^\s*(?:TID|T|Test\s*ID)\s*0*(\d+)[ _-]*case[ _-]*0*(\d+)\s*$", re.I)


def sheet_name(case_no, tid=None):
    """Case01；有 tid（0.132 全部 Test ID 一個檔）→ TID11_Case01"""
    return f"TID{int(tid)}_Case{int(case_no):02d}" if tid is not None else f"Case{int(case_no):02d}"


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
        _case_sheet(wb, sheet_name(no), txt)
    wb.save(path)
    return path


def _case_sheet(wb, name, txt):
    """一個 case 一張工作表 = 那個 case 的 N6705 CSV（一列一行、逗號分開的值各一格，數字存成數字）"""
    sh = wb.create_sheet(name)
    for ln in str(txt).splitlines():
        if not ln.strip():
            continue
        if ln.lstrip().startswith("%"):                    # %arbtype=…／%constantdwell=… 整行一格
            sh.append([ln.strip()])
        else:                                              # 說明列（沒有逗號）一格；表頭／點表逗號分格，數字存數字
            sh.append([_num(c) for c in next(csv.reader([ln]))])
    for col, w in zip("ABC", (14, 14, 10)):
        sh.column_dimensions[col].width = w
    return sh


def export_all_xlsx(path, title, groups):
    """0.132：全部 Test ID 一個 Excel。groups = [(Test ID 編號, Test ID 名稱, cases)]，cases 同 export_xlsx。
    「總表」：Test ID、名稱、Case、條件、Point、長度 s、已匯入／編輯、工作表（點了跳過去）；
    每個 case 一張工作表「TID11_Case01」…。→ path"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.hyperlink import Hyperlink

    wb = Workbook()
    ws = wb.active
    ws.title = SUMMARY
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append(["每個 Test ID 的每個 case 一張工作表（TID11_Case01…）＝ N6705 ARB CSV；改 VALUE／TIME／TRIGGER 後在 UI 按"
               "「⇧ 匯入…」選這個檔 → 依工作表名稱的 Test ID＋Case 一次全部套回。沒改的 case 不會標「已編輯」；本頁只給人看，匯入時不讀。"])
    ws.append([])
    ws.append(["Test ID", "名稱", "Case", "條件", "Point", "長度 s", "已匯入／編輯", "工作表"])
    fill = PatternFill("solid", fgColor="DDE6F0")
    for c in ws[4]:
        c.font = Font(bold=True)
        c.fill = fill
    for tid, tname, cases in groups:
        for no, cond, pt, dur, ed, _txt in cases:
            nm = sheet_name(no, tid)
            ws.append([int(tid), tname, int(no), cond, pt, round(dur, 6) if isinstance(dur, (int, float)) else "",
                       "是" if ed else "", nm])
            c = ws.cell(ws.max_row, 8)
            c.hyperlink = Hyperlink(ref=c.coordinate, location=f"'{nm}'!A1", display=nm)   # 活頁簿內連結：點了跳到那張
            c.font = Font(color="0563C1", underline="single")
    for col, w in zip("ABCDEFGH", (8, 26, 6, 48, 16, 10, 12, 14)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=5, max_col=4, min_col=4):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A5"
    for tid, _tname, cases in groups:
        for no, _cond, _pt, _dur, _ed, txt in cases:
            _case_sheet(wb, sheet_name(no, tid), txt)
    wb.save(path)
    return path


def _cell_txt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.12g}"
    return str(v).strip()


def read_sheets(path):
    """0.132 → [(Test ID 編號 or None, case_no, N6705 CSV 文字)]：TIDnn_CaseNN → (nn, NN)；CaseNN（單一 Test ID 的舊檔）→ (None, NN)；
    其他工作表（總表…）與空的工作表略過"""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            t = ws.title or ""
            m2, m = _SHEET_TID.match(t), _SHEET.match(t)
            if not (m2 or m):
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
