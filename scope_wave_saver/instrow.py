# -*- coding: utf-8 -*-
"""① 儀器連線：所有 Lite 與 ScopeWaveSaver 列同一份儀器、同一個順序。

2026-12-19 使用者：「一起把所有的lite 這面排列方式統一」，選「全部列一樣的儀器」，範圍「四個 Lite，加 ScopeWaveSaver」。
順序照功耗 Lite 那張截圖：8208HD、第二台示波器、測試主機、GL840、N6705；後面接其他工具才有的。
這個工具用不到的照樣列出：灰點、灰字「不用」，滑鼠停在名稱上看說明。
（12 項放一列，每項都寫「這項不用」在 1920 寬會超出，所以縮成「不用」。）

這份檔案五個 repo 各放一份、內容一樣：PLP-MISC-IO-Lite、Power-Consumption-Test-tool、Wind-tunnel-test-UI-lite、
SPOR_Test、Socpe_PS-Remote-Console。要加減儀器或改順序，五份一起改（各 repo 的測試會比對 INST）。
"""

INST = (("scope", "8208HD"), ("scope2", "第二台示波器"), ("linux", "測試主機"), ("temp", "GL840"), ("n6705", "N6705"),
        ("cham", "SU-221"), ("relay", "USB 繼電器"), ("wind", "LW-9642"), ("fg", "T3AFG"), ("lcr", "LCR"), ("binho", "Binho"),
        ("uart", "DUT UART"))
OFF = "不用"
DOT_OK, DOT_WAIT, DOT_OFF = "#1A7F37", "#D4A72C", "#C9CED4"
INK, MUTED, OFF_FG = "#1F2328", "#4A535E", "#8C959F"
FULL = {"scope": "LeCroy WaveRunner 8208HD 示波器", "scope2": "第二台示波器（6104B 等）", "linux": "測試主機（Linux／Win11）",
        "temp": "GRAPHTEC GL840 溫度記錄器", "n6705": "Keysight N6705 電源", "cham": "ESPEC SU-221 溫箱", "relay": "USB 繼電器板",
        "wind": "LW-9642 風洞", "fg": "Teledyne T3AFG 訊號產生器", "lcr": "LCR 表", "binho": "Binho Supernova（I2C／I3C／SMBus）",
        "uart": "DUT UART"}


def off_tip(key, tool):
    """名稱上的說明：這一項是什麼、這個工具用不用"""
    return f"{FULL.get(key, key)}：{tool}用不到這一項" if tool else FULL.get(key, key)


def paint(name_lab, dot, lab, used, text, tool=""):
    """一項的樣子。used：None = 這個工具不用 → 灰點、灰名稱、「不用」；否則 text 是狀態字（模擬／已連線／未連線…）"""
    if used is None:
        dot.configure(fg=DOT_OFF)
        name_lab.configure(fg=OFF_FG)
        lab.configure(text=OFF, fg=OFF_FG)
        return
    name_lab.configure(fg=INK)
    lab.configure(text=text, fg=MUTED)
    dot.configure(fg=DOT_OK if used else DOT_WAIT)
