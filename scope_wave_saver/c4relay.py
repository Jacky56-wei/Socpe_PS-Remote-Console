# -*- coding: utf-8 -*-
"""輔 6104B C4 用 USB 繼電器切 VSTR／PWRDIS（2026-12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）

  COM = 6104B C4 探棒｜NC = VSTR（釋放；繼電器板沒電也是這裡）｜NO = PWRDIS IO（吸合）
  Test ID 13 → 吸合量 PWRDIS；其他 → 釋放量 VSTR；整輪跑完（含停止、錯誤）→ 釋放。
實際動作由 GUI 給的 cap.c4_fn(吸合?, log) 做（切完讀回整塊板）；沒給（「無」）→ 照舊人工換探棒。
"""
from __future__ import annotations

from .rails import PWRDIS_SIG, VSTR_SIG

CH_DEF = "3"
NAME = "C4 切換"


def wants_on(cfg):
    """這輪輔 C4 要量什麼 → True 吸合（PWRDIS）／False 釋放（VSTR）／None 不是這兩個訊號（不切）"""
    for pairs in ((cfg or {}).get("chans") or {}).values():
        for c, n in pairs:
            if n in (VSTR_SIG, PWRDIS_SIG) and int(c) == 4:
                return n == PWRDIS_SIG
    return None


def sig(on):
    return f"{PWRDIS_SIG}（COM–NO，吸合）" if on else f"{VSTR_SIG}（COM–NC，釋放）"


def conflict(ch, sw=None, pson=None, board=None):
    """C4 切換跟別的繼電器同一路 → 原因；沒問題 → """""
    for other, what in ((sw, "PWR_SW"), (pson, "PS_ON#"), (board, "AC ripple board")):
        if ch is not None and ch == other:
            return f"④「{NAME}」選 CH{ch}，跟 {what} 同一路 → 請改別路（預設 CH{CH_DEF}）"
    return ""


def apply(cap, end=False):
    """依這輪訊號切繼電器。吸合失敗 → 丟例外（不能把 VSTR 的波形當 PWRDIS 存）；
    釋放失敗 → 上次吸合過才擋（那時 C4 還接在 PWRDIS），不然只提醒：沒吸合過的繼電器本來就在 NC＝VSTR"""
    fn = getattr(cap, "c4_fn", None)
    on = False if end else wants_on(cap.cfg)
    if fn is None or on is None:
        return
    ss = (cap.links or {}).get("slave") if isinstance(cap.links, dict) else None
    was = bool(getattr(ss, "c4_on", False))              # 記在連線物件：跨 run 保留（上一輪沒放開，這一輪要補）
    if end and not was:
        return
    ch = cap.cfg.get("c4_relay")
    try:
        if on and ss is not None:
            ss.c4_on = True                              # 先記：吸合指令送出後才出錯，也要當作可能已經吸合
        msg = fn(on, cap.log)
    except Exception as e:  # noqa: BLE001
        why = f"繼電器 CH{ch} 切不到 {sig(on)}：{e}"
        if on or (was and not end):
            raise RuntimeError(f"{why} → 不開始，免得 C4 波形跟名稱對不上（檢查 USB 繼電器；改人工換探棒 → ④「{NAME}」選「無」）") from e
        cap.log(f"⚠ {why}" + ("（C4 可能還接在 PWRDIS，下一輪開始前會再切一次）" if was else "；沒吸合過，C4 應該就是 VSTR，照跑"))
        return
    if ss is not None:
        ss.c4_on = on
    cap.log(f"輔 C4 ← {sig(on)}，繼電器 CH{ch}" + (f"：{msg}" if msg else ""))


def lines(ch):
    """接線圖：繼電器方塊的三條線"""
    return [(f"CH{ch} COM", "輔 6104B C4（電壓探棒）", "依 Test ID 自動切"),
            (f"CH{ch} NC", VSTR_SIG, "平常（釋放）；繼電器板沒電也是這裡"),
            (f"CH{ch} NO", f"{PWRDIS_SIG} IO（N6705 CH3 輸出）", "Test ID 13（吸合）")]


def guide(ch):
    return [f"CH{ch}：COM 接輔 6104B C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO（N6705 CH3 輸出）；"
            "Test ID 13 自動吸合量 PWRDIS，其他 Test ID 釋放量 VSTR，不用換探棒。探棒地線接 DUT GND，不經過繼電器"]
