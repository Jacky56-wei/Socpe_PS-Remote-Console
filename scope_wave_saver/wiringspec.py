# -*- coding: utf-8 -*-
"""每個 Test ID 的環境儀器連線圖（0.117）

2026-12-10 使用者：「每個 test id 也在測報上多一個環境儀器連線圖」「然後人工附上實拍圖這樣」
→ 依這一輪的設定（N6705 通道／ARB、兩台示波器各通道訊號、USB 繼電器 PWR_SW、測試主機）畫接線圖。
   畫法用 All in Test 共用的 u2core.wiring（方塊／線／MASTER → SLAVE BNC 對接同一套），開始擷取時在主執行緒畫成 SVG：
     · 存進整輪資料夾（接線圖.svg ＋ run_info.json 的 wiring）→ 報告重產（📄 匯出 HTML）也找得到
     · 登記到 u2core.envphoto → 報告「測試環境照片」第一張就是它，人工加的實拍照片（「加入實測環境圖…」）接在後面
   報告版面不動（write_summary 原本就有「測試環境照片」段落）。

所有 Test ID 共用同一套接線（12-10 使用者：「這樣量測環境統一了，差異在 6705 ARB 行為」），
圖上差在：N6705 哪個通道打什麼（Test ID 13：CH1 DUT VIN DC、CH3 PWRDIS ARB）、輔 6104B C4（0.171 起平常 VSTR；Test ID 13 = PWRDIS）。
"""
from __future__ import annotations

import os
import time

PAGE = "Dual Scope ＋ N6705"        # 跟 report.build 的 page 一樣（envphoto 用頁名配對）
SVG_NAME = "接線圖.svg"
CAP_SUFFIX = "（依本輪設定自動產生）"


# 0.130（12-15 使用者：「6104 aux out to 8208 ext 明天 cable 加上」）：Test ID 11 輔 VIN ↓ 觸發 → 輔 AUX OUT → 主 EXT
# 0.184（12-19 使用者：「現在 6104-8208 外部都有各接 AUX OUT-EXT trigger，有用到的，就要吃這個功能」）：兩條常態接著
#   → 接線圖每個 Test ID 都畫兩條；用不到反向那條的 Test ID，主的觸發來源不是 EXT，接著不影響
REV_NOTE = ("兩條 BNC 都常態接著：除了主 → 輔那條，另一條 6104B 背板 AUX OUT（Trigger Out）──BNC── 8208HD EXT（外部觸發輸入），"
            "Test ID 3／4／5／11／12 用：輔在 VIN 掉下去那一刻觸發、同時觸發主，兩台時間對齊（Test ID 3 Ramp down、4 Power Off、5 半掉電、11、12）；"
            "其他 Test ID 主的觸發來源不是 EXT，這條接著不影響。"
            "這條沒接上（主收不到）→ Test ID 3／11／12 第一個 case 主強制擷取、之後主改回 RSTn ↓；"
            "Test ID 4 Power Off／5 半掉電不強制擷取，判這次缺資料")


# 0.138（12-16 使用者：「接線圖要更新」）：Test ID 11／12 接線圖畫出反向那條 BNC（輔 6104B AUX OUT → 主 8208HD EXT）
REV_TIDS = ("SV3", "SV4", "SV5", "SV11", "SV12")   # 0.141：Test ID 4 Power Off、5 半掉電；0.145 Test ID 3 Ramp down 也是輔 VIN ↓ 觸發
REV_KEY, REV_COLOR = "rev", "#1971C2"
REV_LABEL = "反向觸發 Test ID 3／4／5／11／12（BNC）"
REV_OUT_PORT = "AUX OUT（背板，Trigger Out）"       # 6104B（HDO6000 手冊：背板 Aux Out 可設 Trigger Out）
REV_IN_PORT = "EXT（外部觸發輸入）"                 # 8208HD
# u2core.wiring._bnc_cables 線兩端寫死「→ SLAVE {to}」「← MASTER {from}」（主 → 輔那條）；反向那條畫完把字改對
# （All in Test 改成看每條線的方向之前先這樣，等 ScopeWaveSaver 實機驗完再搬回 u2core）
_REV_FIX = {f"{REV_LABEL} → SLAVE EXT": f"{REV_LABEL} → MASTER 8208HD EXT",
            f"{REV_LABEL} ← MASTER Aux Out": f"{REV_LABEL} ← SLAVE 6104B Aux Out"}


def _num(x, dflt=0.0):
    try:
        return float(str(x).lower().replace("v", "").split("/")[0].strip())
    except (TypeError, ValueError):
        return dflt


def _pwrdis_chans(p):
    """Test ID 13 參數 → (PWRDIS 通道, DUT 供電通道 或 0)；同 gui.pwrdis_chans 的預設（CH3、CH1），讀不懂用預設"""
    def one(k, dflt):
        try:
            return int(float(str(p.get(k) if p.get(k) not in (None, "") else dflt)))
        except ValueError:
            return dflt
    return one("pch", 3), one("vch", 1)


def page_name(cfg):
    """envphoto 頁名：「Dual Scope ＋ N6705 · Test ID 13 PWRDIS（依本輪設定自動產生）」（圖說會顯示這個名字）"""
    from . import arbtpl as T
    a0 = (((cfg or {}).get("arb") or {}).get("chans") or [{}])[0] or {}
    tpl = a0.get("tpl")
    if not tpl:
        return f"{PAGE} · 只擷取{CAP_SUFFIX}"
    nm = T.TPL_NAME.get(tpl, tpl).replace(" · ", " ")
    return f"{PAGE} · {nm}{CAP_SUFFIX}"


# 0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）
C4_RELAY_NOTE = ("USB 繼電器 CH{ch} 切輔 6104B C4 量的訊號：COM 接 C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO；Test ID 13 程式自動吸合"
                 "（量 PWRDIS）、跑完放開，其他 Test ID 放開（量 VSTR；繼電器板沒電也是 VSTR）。NC 接點上有 VSTR 約 31 V："
                 "接線要包好、不要碰到別路；這一路只過探棒訊號，探棒地線照舊接 DUT GND")


def c4_relay_ch(relay):
    """relay["c4"]（"3"）→ "3"；沒設／無／0 → """""
    t = str((relay or {}).get("c4") or "").upper().replace("CH", "").strip()
    return t if t.isdigit() and 1 <= int(t) <= 8 else ""


def c4_relay_lines(ch, pwrdis):
    """接線圖 USB 繼電器那一格：C4 訊號切換三條線（pwrdis = 這輪是 Test ID 13）"""
    return [(f"CH{ch} COM", "輔 6104B C4 探棒", "探棒尖接 COM；地線接 DUT GND"),
            (f"CH{ch} NC", "VSTR（PLP 儲能電壓，約 31 V）", "放開 = 量 VSTR" + ("" if pwrdis else "（這輪）")),
            (f"CH{ch} NO", "PWRDIS IO（N6705 PWRDIS 通道輸出）", "吸合 = 量 PWRDIS" + ("（這輪 Test ID 13）" if pwrdis else "（Test ID 13）"))]


def build_spec(cfg, addr=None, relay=None, sim=False):
    """Capture cfg（chans／arb）＋ 儀器位址 ＋ PWR_SW 繼電器 → u2core.wiring 的 spec dict。
    addr = {"8208HD": …, "6104B": …, "N6705": …}；relay = {"ch": "4", "wr": "NO", "backend": "…", "pson": "1"}
    （ch 空白／「無」= 沒接；pson = 同一塊板 PS_ON# 那一路，只標出來、本工具不切）"""
    from u2core import wiring as W
    from . import arbtpl as T
    from .rails import NAMES, PWRDIS_SIG
    cfg, addr, relay = cfg or {}, addr or {}, relay or {}
    c4r = c4_relay_ch(relay)                            # 0.179：繼電器切輔 C4 訊號（COM = C4 探棒、NC = VSTR、NO = PWRDIS）
    a0 = ((cfg.get("arb") or {}).get("chans") or [{}])[0] or {}
    tpl, p = a0.get("tpl"), a0.get("p") or {}
    vin = _num(p.get("vin"), 0.0)
    ff = T.ff_of_vin(vin) if vin else None
    ffname = T.FF_NAMES.get(ff, "") if ff else ""
    tid = tpl[2:] if tpl and tpl.startswith("SV") else None
    groups, notes = [], []
    # ---- N6705：誰打什麼（M.2／U.2 都是 N6705 直接供 DUT VIN，不經主機板）
    lines = []
    if tpl == T.PWRDIS:
        pch, vch = _pwrdis_chans(p)
        hv = _num(p.get("hv"), 3.3)
        if vch:
            lines += W.psu_lines(vin, None, vch, note=f"DUT VIN DC {vin:g} V（整個 Test ID 13 一直供電）")
        lines += [(f"CH{pch} +", "PWRDIS" + ("（P3）" if ff == "U2" else ""), f"PWRDIS ARB（L = 0 V、H = {hv:g} V）"),
                  (f"CH{pch} −", "GND", "")]
        if not vch:
            notes.append("Test ID 13 DUT 供電通道填 0：DUT VIN 由主機板供電（N6705 只打 PWRDIS）")
    elif tpl == T.NOISE:                                # 0.144 Test ID 7：N6705 整輪供 VIN DC；U.2 ≤ 150 kHz 疊 ARB 正弦
        from . import noise7 as NZ
        ch = a0.get("ch") or 1
        if NZ.rb_vin(p):                                # 0.146／0.149：M.2 一律主機板供電（N6705 不輸出）
            lines = [(f"CH{ch} 輸出 OFF（不接 DUT）", "—", "")]     # 圖上不畫線（VIN 由 ripple board 供電）
            notes.append(f"Test ID 7：DUT VIN 由 AC ripple board 單獨供電（自帶 3.3 V）；N6705 CH{ch} 開始時關掉、線從 VIN 拔掉，"
                         "轉接板切到外部供電；兩路 3.3 V 不能並聯")
        else:
            _sup, vch = NZ.vin_supply(p, ch)
            lines += W.psu_lines(vin, None, vch or ch, note=f"VIN DC {vin:g} V（整輪一直供電）；≤ 150 kHz 疊 ARB 正弦")
            if ff == "M2":
                notes.append("Test ID 7：M.2 DUT VIN 由 N6705 外供，轉接板切到外部供電；不要跟主機板 3.3 V 並聯")
    elif tpl:
        ch = a0.get("ch") or 1
        lines += W.psu_lines(vin, None, ch, note=f"VIN ARB（{T.TPL_NAME.get(tpl, tpl)}，標稱 {vin:g} V）")
    else:
        lines = [("—", "—", "只擷取：N6705 不動（DUT 由主機板或其他電源供電）")]
    groups.append({"name": "N6705C", "sub": addr.get("N6705", ""), "color": W.COLORS["psu"], "lines": lines})
    if tpl == T.NOISE:                                  # 0.144：訊號產生器 → AC ripple board → VIN（同 All in Test 接線圖方塊）
        from . import noise7 as NZ
        g = W.fg_group({"fg_model": "T3AFG120", "fg_resource": addr.get("T3AFG", ""), "fg_channel": 1,
                        "fg_gain": NZ.gain(p), "fg_max_vpp": 2.0},
                       W.PWR_IN)
        bch = NZ.board_ch(p)                            # 0.146（12-16「t3ag 透過 ac ripple board 接 vin」）：治具就是 AC ripple board
        g["fixture"] = dict(g.get("fixture") or {}, name="AC ripple board",
                            sub=("單獨供 DUT VIN（自帶 3.3 V）" if NZ.rb_vin(p) else "> 150 kHz 用；輸出自帶約 3.3 V DC，要串隔直電容再接 VIN") + (f"；relay CH{bch} 控制 ON／OFF" if bch is not None else ""))
        groups.append(g)
        if not NZ.rb_vin(p):
            notes.append("T3AFG → AC ripple board → 隔直電容 → DUT VIN（只有 > 150 kHz 用）：12-17 實測 ripple board 輸出自帶約 3.3 V DC，"
                     "直接接 VIN 等於跟 N6705 並聯，ripple 會被壓小；只跑 ≤ 150 kHz 時不要接")
        notes.append("Test ID 7：" + NZ.freq_line(p) + "；"
                     + (f"DUT 從 ripple board J5 拔開，輔 6104B C{NZ.CAL_CH} 夾 J5" if NZ.cal_mode(p) else
                        "輔 6104B C1 VIN 量實際注入成分（目標 0.5–1.5 倍外 = 測試環境 ERROR；空載校正的頻點只記錄）"))
    # ---- 兩台示波器：主 8208HD（MASTER，rail＋RSTn）、輔 6104B（SLAVE，VIN／VBUS／BUSPG／C4）
    chans = cfg.get("chans") or {}
    probe = {"VSTR": "電壓探棒", PWRDIS_SIG: "電壓探棒", "IBUS": "電流探棒"}
    for model, title in (("8208HD", "8208HD"), ("6104B", "HDO6104B")):
        rows = [(int(c), str(n), probe.get(str(n), "")) for c, n in (chans.get(model) or [(i + 1, x) for i, x in
                                                                                    enumerate(NAMES.get(model, []))])]
        g = W.scope_group(title, addr.get(model, ""), rows)
        if model == "6104B":
            names = {c: n for c, n, _p in rows}
            if names.get(4) == "VSTR":
                g["lines"] = [(port, sig, ("PLP 儲能電壓（約 28–31 V），通道常開" + (f"；探棒接繼電器 CH{c4r} COM（放開 = VSTR）" if c4r else ""))
                               if sig == "VSTR" else note) for port, sig, note in g["lines"]]
            elif names.get(4) == PWRDIS_SIG:
                g["lines"] = [(port, sig, (f"Test ID 13：繼電器 CH{c4r} 吸合 → C4 量 PWRDIS IO（探棒接 COM，不用換）" if c4r
                                           else "Test ID 13：C4 探棒從 VSTR 改勾 PWRDIS IO（N6705 CH3）") if sig == PWRDIS_SIG else note)
                              for port, sig, note in g["lines"]]
        groups.append(g)
    # ---- USB 繼電器：測試主機 PWR_SW（0.115 起每個 case「OS 關機 → PWR_SW 開機」，PS_ON 不控制）
    rch = str(relay.get("ch") or "").strip()
    brd = None
    if tpl == T.NOISE:                                  # 0.144：Test ID 7 AC ripple board 繼電器（比 T3AFG 早開、晚關）
        from . import noise7 as NZ
        brd = NZ.board_ch(p)
        if brd is not None:
            gap = NZ.board_gap(p)
            notes.append(f"Test ID 7：USB 繼電器 CH{brd} 控制 AC ripple board ON／OFF（COM–NO，吸合 = ON）；"
                         f"ripple board 先開、{gap:g} s 後 T3AFG 輸出 ON；T3AFG 先關、{gap:g} s 後 ripple board 關")
    brd_line = ([(f"CH{brd} COM／NO", "AC ripple board ON／OFF（Test ID 7）", "吸合 = ripple board ON")] if brd is not None else [])
    if c4r:                                             # 0.179：C4 訊號切換（Test ID 13 吸合 = PWRDIS，其他放開 = VSTR）
        brd_line = c4_relay_lines(c4r, tpl == T.PWRDIS) + brd_line
        notes.append(C4_RELAY_NOTE.format(ch=c4r))
    if brd_line and not (rch and rch not in ("無", "0")):
        groups.append({"name": "USB 繼電器", "sub": f"{relay.get('backend') or 'USB 繼電器'} · CH{c4r or brd}", "color": W.COLORS["other"],
                       "lines": brd_line + [("USB", "中控 PC", "DLL / HID")]})
    if rch and rch not in ("無", "0"):
        wr = str(relay.get("wr") or "NO").upper()
        lines = [(f"CH{rch} COM", "測試主機 PWR_SW（前面板電源鍵針腳）", "並接在電源鍵上"),
                 (f"CH{rch} {wr}", "PWR_SW 另一腳（GND）", "吸合 = 按下電源鍵" if wr == "NO" else "放開 = 按下電源鍵")]
        pson = str(relay.get("pson") or "").strip()
        if pson and pson != rch:                          # 0.142：4 路板 CH1 = PS_ON#（All in Test 用，本工具不切）
            lines.append((f"CH{pson} COM／NC", "ATX PS_ON#（All in Test SPOR／PWRDIS／主機當機救回）", "本工具不切"))
        lines += brd_line                                 # 0.144 Test ID 7 AC ripple board
        lines.append(("USB", "中控 PC", "DLL / HID"))
        groups.append({"name": "USB 繼電器", "sub": f"{relay.get('backend') or 'USB 繼電器'} · CH{rch}", "color": W.COLORS["other"],
                       "lines": lines})
        notes.append("每個 case：OS 關機 → USB 繼電器短接 PWR_SW 開機（PS_ON 不控制）；PWR_SW 那一路只接乾接點，不接電壓源"
                     + (f"；CH{pson} 接 ATX PS_ON#（All in Test 用）" if pson and pson != rch else ""))
    # ---- 中控 PC ⇄ 測試主機（pclink ETH）、測試主機 PCIe → DUT
    eth = W.eth_caption(addr.get("host", ""))
    groups.append({"kind": "pc", "name": "中控 PC（自動化程式）", "uart": None, "linux": eth, "eth": eth,
                   "eth_hint": W.looks_like_host(addr.get("host", ""))})
    # ---- 注意事項
    if ff:
        notes.insert(0, f"DUT 規格：{ffname}；N6705 直接供 DUT VIN（不經主機板），VIN 標稱 {vin:g} V"
                        + ("；M.2 > 6 V 一律拒絕" if ff == "M2" else ""))
    if tpl == T.PWRDIS and c4r:
        notes.append(f"輔 6104B C4 平常量 VSTR → Test ID 13 繼電器 CH{c4r} 自動吸合切到 PWRDIS IO（不用換探棒）；程式自動確認 C4 開著、"
                     "名稱＋Label 改 PWRDIS，跑完放開回 VSTR、名稱改回（通道照開）")
    elif tpl == T.PWRDIS:
        notes.append("輔 6104B C4 平常量 VSTR → Test ID 13 探棒改勾 PWRDIS IO；程式自動確認 C4 開著、名稱＋Label 改 PWRDIS，"
                     "跑完名稱改回 VSTR（通道照開）；探棒要夾回 VSTR")
    notes.append(REV_NOTE)                               # 0.184：兩條常態接著（0.137／0.141 只有 Test ID 3／4／5／11／12 才寫）
    rows_all = [(int(c), str(n), "") for m in chans for c, n in chans[m]]
    notes += [W.label_note(rows_all), W.GND_NOTE]
    n = (cfg.get("arb") or {}).get("nsweep") or 1
    summary = (f"Test ID {tid} · {T.TPL_NAME.get(tpl, tpl).split(' · ')[-1]}：{n} 個 case" if tid else
               ("自訂 ARB" if tpl == "CUSTOM" else "只擷取（不跑 ARB）")) + (f"；{ffname}" if ffname else "")
    return {"page": page_name(cfg), "dut": "NVMe SSD", "groups": groups, "notes": notes, "summary": summary, "sim": bool(sim),
            "rev": True}                                   # 0.184：反向那條常態接著，每個 Test ID 都畫


def add_rev_cable(sp):
    """0.138：augment 過的 spec（主 MASTER ／輔 SLAVE 方塊、主 → 輔 Trigger sync）再加反向那條：
    輔 6104B 方塊最下面多 AUX OUT 端子、主 8208HD 方塊最上面多 EXT 端子、spec["bnc"] 多一條輔 → 主的線
    （u2core.scopebnc.bnc_routes：比主 → 輔那條長 → 放外側，兩條不交叉）。已經加過／找不到主或輔 → 原樣"""
    groups = [dict(g) for g in (sp.get("groups") or [])]
    m = next((g for g in groups if "8208HD" in str(g.get("name")) and "MASTER" in str(g.get("name")).upper()), None)
    sl = next((g for g in groups if "6104B" in str(g.get("name")) and "SLAVE" in str(g.get("name")).upper()), None)
    if m is None or sl is None or any(c.get("key") == REV_KEY for c in sp.get("bnc") or []):
        return sp
    m["bnc_in"] = list(m.get("bnc_in") or []) + [(REV_IN_PORT, REV_KEY)]
    sl["bnc_out"] = list(sl.get("bnc_out") or []) + [(REV_OUT_PORT, REV_KEY)]
    out = dict(sp)
    out["groups"] = groups
    out["bnc"] = list(sp.get("bnc") or []) + [{"key": REV_KEY, "label": REV_LABEL, "color": REV_COLOR, "from": sl["name"],
                                                 "to": m["name"], "from_port": "Aux Out", "to_port": "EXT"}]
    out["notes"] = [n for n in (sp.get("notes") or []) if n != REV_NOTE]
    out["notes"].insert(next((i + 1 for i, n in enumerate(out["notes"]) if str(n).startswith("BNC Trigger sync")), 0),
                        "BNC 反向觸發（Test ID 3／4／5／11／12）：SLAVE 6104B 背板 AUX OUT（Trigger Out）→ MASTER 8208HD EXT"
                        "（常態接著；這幾個 Test ID 輔 VIN ↓ 觸發、同時觸發主，其他 Test ID 主不用 EXT、接著不影響；"
                        "沒接上 → Test ID 11／12 第一個 case 主強制擷取、之後主改回 RSTn ↓，Test ID 4／5 判缺資料）")
    return out


def augment(spec):
    """u2core.scopebnc.augment（主 8208HD → 輔 6104B：AUX OUT → EXT）＋ 反向那條（add_rev_cable；0.184 起常態接著，每個 Test ID 都畫）"""
    from u2core import scopebnc as B
    sp = B.augment(spec, on=True, ref10m=False, slave_model="HDO6104B",
                   slave_addr=next((g.get("sub", "") for g in spec.get("groups", []) if "6104B" in str(g.get("name"))), ""))
    return add_rev_cable(sp) if spec.get("rev") else sp


def fix_rev_svg(svg):
    """反向那條線兩端的字改對（SVG 文字）"""
    for a, b in _REV_FIX.items():
        svg = svg.replace(a, b)
    return svg


def fix_rev_canvas(cv):
    """反向那條線兩端的字改對（Canvas 文字）→ 改了幾個"""
    n = 0
    for it in cv.find_all():
        try:
            if cv.type(it) == "text" and cv.itemcget(it, "text") in _REV_FIX:
                cv.itemconfigure(it, text=_REV_FIX[cv.itemcget(it, "text")])
                n += 1
        except Exception:  # noqa: BLE001
            pass
    return n


def _purge_art_cache(master):
    """u2core.wiringart 的儀器照片快取用「Canvas 路徑」當鍵：同一個程式裡重開過視窗（新的 Tk）時，舊 Tk 的圖片會被拿來用
    → create_image 失敗、整張接線圖畫不出來。畫之前把不屬於目前 Tk 的快取清掉（All in Test 那邊之後再修）"""
    try:
        from u2core import wiringart as A
        for k, im in list(A._CACHE.items()):
            if im is not None and getattr(im, "tk", None) is not master.tk:
                A._CACHE.pop(k, None)
    except Exception:  # noqa: BLE001
        pass


def render(master, spec):
    """主執行緒：spec → SVG（u2core.wiring.snapshot：畫 Canvas → canvassvg，同時登記到 envphoto）；失敗 → None。
    0.138：Test ID 11／12 多畫反向那條 BNC（augment／add_rev_cable），線兩端的字改對後重新登記"""
    from u2core import wiring as W
    _purge_art_cache(master)
    try:
        sp = augment(spec)
        svg = W.snapshot(master, sp, False)
        if svg and sp.get("bnc") and any(c.get("key") == REV_KEY for c in sp["bnc"]):
            fixed = fix_rev_svg(svg)
            if fixed != svg:
                try:
                    from u2core import envphoto as EP
                    EP.set_wiring(sp.get("page", ""), fixed, confirmed=False, when=time.strftime("%Y-%m-%d %H:%M:%S"),
                                  sim=bool(sp.get("sim")))
                except Exception:  # noqa: BLE001
                    pass
            svg = fixed
        return svg
    except Exception:  # noqa: BLE001
        return None


def save(run_dir, svg):
    """SVG 存進整輪資料夾 → 路徑；沒有 SVG → None"""
    if not svg or not run_dir:
        return None
    p = os.path.join(run_dir, SVG_NAME)
    with open(p, "w", encoding="utf-8") as f:
        f.write(svg)
    return p


def register(run_dir, meta=None):
    """報告產生前：把這一輪資料夾的接線圖登記到 envphoto（重產舊資料夾也對得上那一輪）；
    資料夾沒有接線圖（0.117 以前的 run）→ 清掉登記，不放別輪的圖。→ True／False"""
    try:
        from u2core import envphoto as EP
    except Exception:  # noqa: BLE001
        return False
    p = os.path.join(run_dir or "", SVG_NAME)
    if not os.path.isfile(p):
        try:
            EP.clear_wiring()
        except Exception:  # noqa: BLE001
            pass
        return False
    try:
        with open(p, encoding="utf-8") as f:
            svg = f.read()
    except OSError:
        return False
    meta = meta or {}
    EP.set_wiring(meta.get("page") or f"{PAGE}{CAP_SUFFIX}", svg, confirmed=False,
                  when=meta.get("when") or time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(p))),
                  sim=bool(meta.get("sim")))
    return True


# ---------------------------------------------------------------- 連線接線圖操作說明（視窗）
# 12-10 21:34 使用者：「實測環境圖旁多一個連線接線圖操作說明，點開後彈開視窗說明」→ 接線圖＋一步一步接線說明
def _n7_mb(p):
    from . import noise7 as NZ
    return NZ.rb_vin(p)


def _brd_guide(tpl, p):
    """0.144 Test ID 7：AC ripple board 繼電器那一路的接線說明"""
    from . import arbtpl as T
    if tpl != T.NOISE:
        return []
    from . import noise7 as NZ
    ch = NZ.board_ch(p)
    if ch is None:
        return ["Test ID 7：AC ripple board relay CH 填 0 → 不控制 ripple board（自己手動開關）"]
    gap = NZ.board_gap(p)
    return [f"Test ID 7：同一塊板 CH{ch} COM、CH{ch} NO 接 AC ripple board 的 ON／OFF（吸合 = ON；繼電器板沒電 = OFF）；"
            f"不能跟 PWR_SW／PS_ON 同一路",
            f"T3AFG 注入的頻點：ripple board 先開、{gap:g} s 後 T3AFG 輸出 ON；T3AFG 先關、{gap:g} s 後 ripple board 關"]


def _c4_guide(c4r):
    """接線視窗第 5 節：C4 訊號切換那一路"""
    if not c4r:
        return ["④「繼電器 C4 訊號」選「無」：Test ID 13 要人工把輔 C4 探棒從 VSTR 改勾 PWRDIS IO，跑完夾回"]
    return [f"同一塊板 CH{c4r} 切輔 6104B C4 訊號：COM 接 C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO；Test ID 13 自動吸合，其他放開"]


def guide_sections(cfg, relay=None):
    """這一輪設定 → [(標題, [說明行…])]（照接線順序；數值、通道都取目前設定，不另造）"""
    from . import arbtpl as T
    from .rails import NAMES, PWRDIS_SIG
    cfg, relay = cfg or {}, relay or {}
    a0 = ((cfg.get("arb") or {}).get("chans") or [{}])[0] or {}
    tpl, p = a0.get("tpl"), a0.get("p") or {}
    vin = _num(p.get("vin"), 0.0)
    ff = T.ff_of_vin(vin) if vin else None
    ffn = {"M2": "M.2", "U2": "U.2"}.get(ff, "DUT")
    chans = cfg.get("chans") or {}
    out = []
    if tpl == T.PWRDIS:
        pch, vch = _pwrdis_chans(p)
        hv = _num(p.get("hv"), 3.3)
        psu = [f"CH{vch} ＋ → {ffn} 轉接板電源輸入（P_VIN），CH{vch} − → GND：整個 Test ID 13 固定供 DUT VIN {vin:g} V"
               if vch else "DUT 供電通道填 0：DUT VIN 由主機板供電（N6705 只打 PWRDIS）",
               f"CH{pch} ＋ → PWRDIS 腳" + ("（U.2 P3）" if ff == "U2" else "") + f"，CH{pch} − → GND：PWRDIS ARB（L = 0 V、H = {hv:g} V）"]
    elif tpl == T.NOISE:
        from . import noise7 as NZ
        ch = a0.get("ch") or 1
        if NZ.rb_vin(p):                                # 0.146／0.149（12-17「M2 一律主版供電」）
            psu = [f"Test ID 7：DUT VIN 由 AC ripple board 單獨供電：ripple out → {ffn} 轉接板電源輸入（P_VIN）＋ GND，轉接板切到外部供電；"
                   f"N6705 CH{ch} 的線從 VIN 拔掉（程式開始時也會關輸出）"]
        else:
            psu = [f"CH{ch} ＋ → {ffn} 轉接板電源輸入（P_VIN），CH{ch} − → GND：DUT VIN 直接由 N6705 供（不經主機板），"
                   f"整輪 DC {vin:g} V（DUT 一直有電、測試主機開著）" + "；≤ 150 kHz 的頻點 N6705 自己疊 ARB 正弦（不經 ripple board）"]
    elif tpl:
        ch = a0.get("ch") or 1
        psu = [f"CH{ch} ＋ → {ffn} 轉接板電源輸入（P_VIN），CH{ch} − → GND：DUT VIN 直接由 N6705 供（不經主機板），"
               f"標稱 {vin:g} V，波形照 {T.TPL_NAME.get(tpl, tpl)}"]
    else:
        psu = ["只擷取（不跑 ARB）：N6705 不動，DUT 由主機板或其他電源供電"]
    psu.append("N6705 只在按 ⚡ ARB＋擷取 時輸出；② 電源手動每次開程式從 0 V 開始")
    if ff == "M2":
        psu.append(f"DUT 規格選 M.2 時，N6705 任何 > {T.M2_MAX_V:g} V 的設定都會被拒絕（插 U.2 請先在 ② 選 U.2）")
    if tpl == T.NOISE:                                  # 0.144 Test ID 7：訊號產生器接線（寫在供電那一步，不改後面編號）
        from . import noise7 as NZ
        psu.append("T3AFG120 CH1 OUT ─BNC─ AC ripple board ─ DUT VIN ＋ GND：板子的 3.3 V 供 DUT，T3AFG 的正弦疊在上面" if NZ.rb_vin(p) else
                   "> 150 kHz：T3AFG120 CH1 OUT ─BNC─ AC ripple board ─ 隔直電容 ─ 接到 DUT VIN ＋ GND（跟 N6705 同一個點）；"
                   "ripple board 輸出自帶約 3.3 V DC，不可直接接 VIN（U.2 12 V 尤其不行）；只跑 ≤ 150 kHz 時不要接；"
                   "產生器不可直接接 DUT 電源（VIN 的 DC 會灌回去）；T3AFG USB 接中控 PC（⚙ 位址 AUTO 自動找）")
        psu.append("注入：" + NZ.freq_line(p))
    out.append(("1. N6705C 供電（USB 接中控 PC）", psu))
    m = [f"C{c} {n}" for c, n in (chans.get("8208HD") or [(i + 1, x) for i, x in enumerate(NAMES.get("8208HD", []))])]
    out.append(("2. 主示波器 8208HD（MASTER，USB 接中控 PC）",
                [f"探棒依序夾：{'、'.join(m)}", "RSTn = 主觸發；探棒地線用短地線接 DUT GND",
                 "示波器畫面上的通道名稱（英文）要跟實際探棒位置一致；連線後程式會自動寫入通道名稱"]))
    s_ = dict((int(c), n) for c, n in (chans.get("6104B") or [(i + 1, x) for i, x in enumerate(NAMES.get("6104B", []))]))
    sl = [f"C1 {s_.get(1, 'VIN')}（DUT 輸入）、C2 {s_.get(2, 'VBUS')}、C3 {s_.get(3, 'BUSPG')}"]
    c4r = c4_relay_ch(relay)
    if c4r:                                             # 0.179：C4 探棒固定接繼電器 COM，程式依 Test ID 切
        sl.append(f"C4 探棒（電壓探棒）接 USB 繼電器 CH{c4r} COM；CH{c4r} NC 接 VSTR、NO 接 PWRDIS IO（N6705 PWRDIS 通道的輸出）→ "
                  "接一次就好，不用換探棒")
        sl.append("這輪 Test ID 13：程式自動吸合 → C4 量 PWRDIS，通道名稱＋Label 改 PWRDIS；跑完放開回 VSTR、名稱改回"
                  if s_.get(4) == PWRDIS_SIG else
                  "這輪 C4 = VSTR（PLP 儲能電壓 U.2 約 31.6 V、M.2 約 31.2 V）：開始時程式放開繼電器；通道常開；刻度看不到 26–33 V → "
                  "程式自動設 5 V/div、Offset −17 V（畫面 −3～37 V）")
        sl.append("NC 接點上有 VSTR 約 31 V：接線要包好、不要碰到別路")
    elif s_.get(4) == PWRDIS_SIG:
        sl.append("C4 探棒從 VSTR 改勾 PWRDIS IO（電壓探棒，N6705 PWRDIS 通道的輸出）；程式自動確認 C4 開著、通道名稱＋Label 改 PWRDIS，"
                  "跑完名稱自動改回 VSTR（通道照開）；探棒要夾回 VSTR")
    else:
        sl.append("C4 = VSTR（電壓探棒，PLP 儲能電壓 U.2 約 31.6 V、M.2 約 31.2 V）：通道常開；開始擷取時刻度看不到 26–33 V → "
                  "程式自動設 5 V/div、Offset −17 V（畫面 −3～37 V）")
    out.append(("3. 輔示波器 HDO6104B（SLAVE，USB 接中控 PC）", sl))
    out.append(("4. 兩台觸發線（BNC，兩條都常態接著）",
                ["8208HD 背板 AUX OUT（Trigger Out）──BNC── 6104B EXT（外部觸發輸入）：每個 Test ID 都用（主觸發 → 輔跟著觸發）",
                 "程式連線後自動設定：主 TriggerOut、輔 EX10 0.5 V ↑；兩台時間軸才對得上",
                 REV_NOTE]
                + (["這個 Test ID 用反向那條：輔 VIN ↓ 觸發 → 輔 AUX OUT → 主 EXT"] if tpl in REV_TIDS else [])))
    rch = str(relay.get("ch") or "").strip()
    if rch and rch not in ("無", "0"):
        wr = str(relay.get("wr") or "NO").upper()
        pson = str(relay.get("pson") or "").strip()
        out.append(("5. USB 繼電器 → 測試主機 PWR_SW（USB 接中控 PC）",
                    [f"CH{rch} COM、CH{rch} {wr} 並接在測試主機前面板電源鍵針腳（PWR_SW）上；只接乾接點，不接電壓源",
                     "每個 case：OS 關機 → 繼電器短接 PWR_SW 開機（PS_ON 不控制）"]
                    + ([f"同一塊板 CH{pson} 接 ATX PS_ON#（PS_ON# 只用在 SPOR）；本工具不切 CH{pson}，開關機都用 PWR_SW"]
                       if pson and pson != rch else [])
                    + _c4_guide(c4r) + _brd_guide(tpl, p)))
    else:
        out.append(("5. USB 繼電器 → 測試主機 PWR_SW",
                    ["④ PWR_SW 通道選「無」：沒有接繼電器，每個 case 重開主機要人工按電源鍵"] + _c4_guide(c4r) + _brd_guide(tpl, p)))
    try:
        from u2core import hostos as HO
        host = HO.pick("Linux 主機（u2agent.py）", "Win11 主機（w2agent）")
    except Exception:  # noqa: BLE001
        host = "測試主機（u2agent／w2agent）"
    mb = (tpl == T.NOISE and _n7_mb(p)) or (tpl == T.PWRDIS and not _pwrdis_chans(p)[1])
    out.append(("6. 測試主機",
                [f"DUT 插在{host}的 PCIe 插槽（{ffn} 轉接板）；"
                 + (("VIN 由 AC ripple board 供電（N6705 不接 DUT VIN）" if tpl == T.NOISE else "VIN 由主機板供電（N6705 不接 DUT VIN）") if mb else "VIN 由 N6705 供，不吃主機板的電"),
                 "測試主機用網路線連中控 PC（pclink）；④ 自動認碟：每個 case 後 rescan，結果顯示在頂列大字"]))
    out.append(("7. 實拍照片與報告",
                ["按「加入實測環境圖…」加實拍照片（可多張）；點「已選 N 張」看縮圖、改說明、移除單張",
                 "每次 ⚡ ARB＋擷取 會依當時設定畫這張接線圖存進整輪資料夾（接線圖.svg）；"
                 "HTML 報告「測試環境照片」第一張是接線圖，實拍照片接在後面",
                 "照片只在這次程式執行期間保留；要補照片 → 加入後按「📄 匯出 HTML」重產報告"]))
    return out


def guide_window(master, spec, sections):
    """連線接線圖操作說明視窗：上 = 接線圖（u2core.wiring.draw，跟著視窗寬度重畫，可捲動）、下 = 接線步驟；
    中間可拖曳分隔（u2core.panesplit）。→ Toplevel"""
    import tkinter as tk
    from tkinter import ttk
    from u2core import panesplit as PS
    from u2core import wiring as W
    sp = augment(spec)
    _purge_art_cache(master)
    top = tk.Toplevel(master)
    top.title("連線接線圖操作說明 — " + str(spec.get("page", "")).replace(CAP_SUFFIX, ""))
    try:
        top.configure(bg="#FFFFFF")
        top.transient(master.winfo_toplevel())
    except tk.TclError:
        pass
    mw, mh = master.winfo_toplevel().winfo_width(), master.winfo_toplevel().winfo_height()
    w, h = max(min(int(mw * 0.75), 1400), 960), max(min(int(mh * 0.9), 980), 640)
    x = master.winfo_toplevel().winfo_rootx() + max((mw - w) // 2, 0)
    y = master.winfo_toplevel().winfo_rooty() + max((mh - h) // 2, 0)
    top.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 0)}")
    top.minsize(820, 520)
    head = ttk.Frame(top, padding=(12, 10, 12, 4))
    head.pack(fill="x")
    ttk.Label(head, text="連線接線圖操作說明", font=W._font(13, True), foreground="#0077B3").pack(anchor="w")
    if spec.get("summary"):
        ttk.Label(head, text=spec["summary"], foreground="#9A6700", font=W._font(11, True)).pack(anchor="w", pady=(2, 0))
    ttk.Label(head, text="依目前 ② Test ID／DUT 規格、③ 通道、④ PWR_SW 設定自動產生；設定改了請關掉重開這個視窗。",
              foreground=W.MUTED).pack(anchor="w")
    bar = ttk.Frame(top, padding=(12, 6))
    bar.pack(side="bottom", fill="x")
    ttk.Button(bar, text="關閉", command=top.destroy).pack(side="right")
    pw = PS.split(top, padx=12, pady=(4, 0))
    up = PS.pane(pw, weight=3)
    dn = PS.pane(pw, weight=2)
    cv = tk.Canvas(up, bg="#FFFFFF", highlightthickness=1, highlightbackground=W.LINE, height=max(260, int(h * 0.48)))
    sb = ttk.Scrollbar(up, command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    cv.bind("<Configure>", lambda e: (W.draw(cv, sp, e.width), fix_rev_canvas(cv)))
    cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
    txt = tk.Text(dn, wrap="word", font=W._font(11), relief="flat", bg="#F6F8FA", padx=12, pady=8, height=12)
    tsb = ttk.Scrollbar(dn, command=txt.yview)
    txt.configure(yscrollcommand=tsb.set)
    tsb.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True)
    txt.tag_configure("h", font=W._font(12, True), foreground="#0077B3", spacing1=6, spacing3=2)
    txt.tag_configure("b", lmargin1=18, lmargin2=30, spacing1=1)
    for title, lines in sections:
        txt.insert("end", title + "\n", "h")
        for ln in lines:
            txt.insert("end", "• " + ln + "\n", "b")
    notes = [n for n in spec.get("notes") or [] if n]
    if notes:
        txt.insert("end", "注意事項\n", "h")
        for n in notes:
            txt.insert("end", "• " + str(n) + "\n", "b")
    txt.configure(state="disabled")
    top.cv, top.txt, top.pw = cv, txt, pw
    return top
