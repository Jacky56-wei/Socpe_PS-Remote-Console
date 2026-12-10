# -*- coding: utf-8 -*-
"""整輪資料夾名稱、HTML 報告檔名（0.112）。

2026-12-10 使用者：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」「HTML 也是如此 rule」
→ 兩個用同一條規則：TestID10_Voltage margin_PJ2_960G_A1_20261210（HTML 再加 .html）
  · 案子／容量／版本 = ④ DUT 欄位（型號 model、容量 cap、PCBA 版本 pcba_rev），空的省略
  · 溫箱溫度點多 _25C（放在日期前；同一輪三個溫度才不會撞名）
  · 不是 Test ID 的 ARB → 範本名稱（自訂 ARB…）；沒有 ARB（只擷取）→ 擷取
  · Windows 檔名不能用的字（/ \\ : * ? " < > |）換成 -（例 Instant ON/OFF → Instant ON-OFF）
"""
from __future__ import annotations

import re

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DUT_KEYS = ("model", "cap", "pcba_rev")


def clean(text):
    return _BAD.sub("-", str(text or "")).strip(" .")


def head(name):
    """「Test ID 10 · Voltage margin」→「TestID10_Voltage margin」；其他名稱照用；空的 →「擷取」"""
    m = re.match(r"Test ID (\d+)\s*·\s*(.+)", str(name or ""))
    return clean(f"TestID{m.group(1)}_{m.group(2)}" if m else (str(name or "").strip() or "擷取"))


def dut_parts(dut):
    """④ DUT 欄位 → [案子, 容量, 版本]（空的省略）"""
    dut = dut or {}
    return [clean(dut.get(k)) for k in DUT_KEYS if clean(dut.get(k))]


def build(name, dut=None, temp_c=None, date=""):
    """→「TestID10_Voltage margin_PJ2_960G_A1[_25C]_20261210」"""
    parts = [head(name)] + dut_parts(dut)
    if temp_c is not None:
        try:
            parts.append(f"{float(temp_c):g}C")
        except (TypeError, ValueError):
            pass
    if date:
        parts.append(str(date))
    return "_".join(p for p in parts if p)
