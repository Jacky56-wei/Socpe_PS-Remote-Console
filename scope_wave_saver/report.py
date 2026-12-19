# -*- coding: utf-8 -*-
"""HTML 報告：版面跟 All in Test tool 一樣（原樣呼叫 Autotest_tool 共用的 u2core.htmlreport.write_summary，
不改它的格式、不另寫渲染器）。

2026-12-02 使用者：「最後 export html」「Follow all in test report 排版方式」「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」
→ 每次擷取結束自動在 run 資料夾產生 HTML 報告（單一檔；0.112 起檔名 report_name() = 資料夾同規則 TestIDn_SV item_案子_容量_版本_日期.html），工具列「📄 匯出 HTML」可重產。內容：
  報告表頭（受測裝置 NVMe／陪測儀器 8208HD、6104B、N6705／Linux 測試主機／中控電腦主機板、CPU、記憶體、OS／
  Test ID、時間）→ 數字卡（存波形、主觸發、強制擷取、認盤）→ ARB 與擷取設定 → Test ID 結果表 → Rail 時序整理表
  → 每一次擷取（ARB case）：明細＋兩台實圖＋這個 case 的 ARB 波形＋各通道波形＋原始檔連結。
  （同日先說「每次截取不用秀到 html」，後來改成「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）
資料全部從 run 資料夾讀：run_info.json、summary.csv、TestID_結果.csv、rail_時序整理.csv、各次 info.json。
"""
from __future__ import annotations

import base64
import csv
import datetime as _dt
import glob
import html
import json
import os
import platform
import re
import subprocess
import sys

REPORT_NAME = "報告.html"          # 0.108 前的檔名；之後用 report_name()（0.112：TestIDn_SV item_案子_容量_版本_日期.html）


# ------------------------------------------------------------------------------------------ 中控電腦資訊
def _run(cmd, timeout=4):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _mem_gb():
    if sys.platform == "win32":
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30
        except Exception:  # noqa: BLE001
            return None
    for ln in _read("/proc/meminfo").splitlines():
        if ln.startswith("MemTotal:"):
            try:
                return int(ln.split()[1]) / 2 ** 20
            except (IndexError, ValueError):
                return None
    return None


def pc_info():
    """中控電腦：主機名稱、主機板、CPU、記憶體、OS（讀不到寫「—」，不猜）"""
    board = cpu = ""
    if sys.platform == "win32":
        ps = ["powershell", "-NoProfile", "-Command"]
        board = _run(ps + ["$b=Get-CimInstance Win32_BaseBoard; \"$($b.Manufacturer) $($b.Product)\""])
        cpu = _run(ps + ["(Get-CimInstance Win32_Processor | Select-Object -First 1).Name"])
    else:
        board = " ".join(x for x in (_read("/sys/class/dmi/id/board_vendor"), _read("/sys/class/dmi/id/board_name")) if x)
        for ln in _read("/proc/cpuinfo").splitlines():
            if ln.lower().startswith("model name"):
                cpu = ln.split(":", 1)[-1].strip()
                break
    mem = _mem_gb()
    return {"主機名稱": platform.node() or "—", "主機板": board or "—", "CPU": cpu or platform.processor() or "—",
            "記憶體": f"{mem:.1f} GB" if mem else "—", "OS": platform.platform() or "—"}


# ------------------------------------------------------------------------------------------ 讀檔
def _table_csv(path):
    if not os.path.isfile(path):
        return None, [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.reader(f)]
    note = ""
    if rows and rows[0] and rows[0][0].startswith("#"):
        note = rows[0][0].lstrip("# ").strip()
        rows = rows[1:]
    return note, (rows[0] if rows else []), rows[1:]


def _nvme_dut(caps):
    """受測裝置：最後一次認到碟的 NVMe（型號／序號／韌體／容量／Link）"""
    for js in reversed(caps):
        drv = ((js.get("nvme") or {}).get("drives") or [])
        if drv:
            d = drv[0]
            return [("型號 (mn)", d.get("model") or "—"), ("序號 (sn)", d.get("serial") or "—"), ("韌體 (fr)", d.get("fw") or "—"),
                    ("容量", d.get("capacity") or "—"), ("PCIe Link", d.get("link") or "—"), ("裝置", d.get("dev") or "—")]
    return []


ROOM_C = 25.0        # 12-07 使用者：「沒有進溫箱的一律標 25 度室溫」


def temp_of(info):
    """→ (溫度 °C, 說明)：有溫箱溫度點（SU-221）用它；沒有一律 25 °C 室溫"""
    t = (info or {}).get("temp_c")
    if t is None:
        return ROOM_C, "室溫（沒進溫箱）"
    return float(t), "SU-221 溫箱"


def _header(info, caps, end):
    """All in Test 報告表頭同樣的段落：受測裝置／陪測儀器／Linux 測試主機／中控電腦／測試資訊／測試說明"""
    from u2core import reporthdr as RH
    inst = info.get("instruments") or {}
    scopes = [m for m in inst if m not in ("N6705", "T3AFG")]
    env = [(("示波器" if i == 0 else f"示波器 {i + 1}"), f"{inst[m]}（{'主 MASTER' if i == 0 else '輔 SLAVE'}）")
           for i, m in enumerate(scopes)]
    arb = info.get("arb") or {}
    rb = info.get("test_id") == 7 and "sup=2" in str(arb.get("params") or "").split("\u3000")      # Test ID 7 由 ripple board 供電：N6705 整輪不輸出
    if "T3AFG" in inst:                                # 0.157：訊號產生器不是示波器
        env.append(("訊號產生器", inst["T3AFG"]))
    if "N6705" in inst:
        env.append(("電源供應器", inst["N6705"] + ("（這輪輸出 OFF，VIN 由 AC ripple board 供電）" if rb else
                                               f"（ARB {arb['channel']}）" if arb.get("channel") else "")))
    demo = bool(info.get("demo"))
    dut = _nvme_dut(caps) or [("受測裝置", "N/A（沒有啟用自動認碟，讀不到 NVMe）")]
    man = info.get("dut_manual") or {}                # 12-07：手動欄位（型號／容量／PCBA 版本），欄名同 All in Test
    dut = [(lab, str(man[k]).strip()) for k, lab in RH.MANUAL_FIELDS if str(man.get(k) or "").strip()] + dut
    if demo:
        dut = [("來源", "模擬模式（非實機值）")] + dut
    nv = info.get("nvme_host") or {}
    linux = [("測試主機", nv.get("主機") or RH.NA_LINUX)] + ([("帳號", nv.get("帳號"))] if nv.get("帳號") else [])
    from . import nvmehost as NH                     # 12-02：測試主機作業系統（w2agent @sysinfo／u2agent os-release）
    linux += NH.os_rows(nv.get("os"))
    pc = info.get("pc") or {}
    board = [("中控電腦", pc.get("主機名稱", "—")), ("主機板", pc.get("主機板", "—")), ("CPU", pc.get("CPU", "—")),
             ("記憶體", pc.get("記憶體", "—")), ("作業系統 (OS)", pc.get("OS", "—"))]
    tid = info.get("test_id")
    nm = str(arb.get("name", ""))
    nm = nm.split("·", 1)[-1].strip() if tid and nm.startswith("Test ID") else nm
    rows = [(f"Test ID {tid}", nm) if tid else ("Test ID", arb.get("name") or "—（只擷取，沒有跑 ARB）"),
            ("模式", "DEMO 模擬" if demo else "實機"), ("測試人員", str(man.get("operator") or "").strip() or "N/A"),
            ("溫度", "{:g} °C（{}）".format(*temp_of(info))),
            ("測試開始", info.get("start", "")), ("測試結束", end),
            ("報告產生", _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("工具", "Abnormal VIN test（ScopeWaveSaver）")]
    guide = [("目的", "N6705 ARB 改變 DUT VIN，兩台示波器（主 8208HD＋輔 6104B）抓上／下電波形，ARB 後測試主機（w2agent／u2agent）NVMe rescan 確認認盤")]
    if tid == 7:                                       # 0.157：Test ID 7 不是上／下電測試
        guide = [("目的", "DUT 一直有電、主機開著，把正弦 ripple 疊到 DUT VIN（" + ("AC ripple board 供 3.3 V，T3AFG 打 ripple" if rb else
                  "N6705 供 VIN；≤ 150 kHz N6705 ARB 正弦、以上 T3AFG") + "），看每個頻率下 PCIe link 有沒有掉或降速、關掉後認不認得到碟，並記錄各 rail 的 ripple 和 FFT")]
        guide += _NZ().wl_guide(caps)                  # 0.167：Workload 條件／設定
        if _NZ().tgt_note(caps):                       # 0.181：注入目標與來源
            guide.append(("注意 3" if any(k.startswith("注意") for k, _x in guide) else "注意 1", _NZ().tgt_note(caps)))
    return [("受測裝置（DUT）", dut), (RH.ENV_INST, env), (RH.ENV_LINUX, linux), ("中控電腦（主機板／CPU／記憶體／OS）", board),
            ("測試資訊（Test ID / 時間 / 版本）", rows), ("測試說明", guide)]


def _uniq_join(parts):
    """「Case 1」「Case 1 t 10 ms」「t 10 ms」→「Case 1 t 10 ms」（後面的字已被前面包含就不重複）"""
    out = ""
    for p_ in (str(x).strip() for x in parts if x):
        if p_ and p_ not in out:
            out = p_ if (out and out in p_) or not out else f"{out} {p_}"
    return out


def m2_purpose(ch):
    """2026-12-07 使用者：「是 M.2 為何還有 12 V」→ All in Test 的 Test ID 目的（u2core.vinsv.PURPOSE）寫的是 U.2 12 V；
    這組 ARB 的 VIN 標稱 < 6 V（M.2 3.3 V）時改用 M.2 的說明（數值取這次 ARB 設定，不另造限值）。U.2 → None（照 All in Test）"""
    try:
        vin = float(str((ch or {}).get("vin") or "").split("/")[0])
    except ValueError:
        return None
    tid = (ch or {}).get("test_id")
    if not tid or vin >= 6.0:
        return None
    pct = str(ch.get("pct") or "").replace("/", "／")
    txt = {
        3: f"測量目的：Voltage ramp（M.2，VIN 標稱 {vin:g} V）。VIN 依 ARB 設定的 t1 斜率 Ramp up／Ramp down，確認各 rail 上／下電時序與認碟。",
        4: f"測量目的：Power sequence with Each rail（M.2，VIN 標稱 {vin:g} V）。正常上電（Power On）／下電（Power Off），"
           "看各 rail 上／下電順序、Rise／Fall time、Δt 與設計值，上電後認碟。"
           "Power Off 由輔 6104B VIN ↓ 3.0 V 觸發（AUX OUT → 主 EXT，兩台同一瞬間）、50 ms/div、觸發點 15 %；"
           "勾第二張時再加一張主 RSTn ↓ 觸發、1～2 ms/div 看 RSTn 前後細節。示波器確認 armed 才跑 ARB，沒觸發判缺資料（不強制擷取），"
           "上電前等 VBUS 放電到 0.1 V 以下。",
        5: f"測量目的：Reset Circuit（M.2，VIN 標稱 {vin:g} V）。M.2 沒有 Reset IC，V_RST_N 由 RT5147 nRESET 送出；"
           "VIN 階梯看 RSTn 觸發時的 VIN 電壓與 VIN→RSTn 時間；Case 3 半掉電（標稱一階一階降到底部、停住讓 PLP 放完、再往上回標稱）"
           "記 MP5519 BUSPG 與 RSTn 拉 low／拉 high 的觸發電壓（半掉電由輔 VIN ↓ 3.0 V 觸發 → AUX OUT → 主 EXT，DUT 沒 reset 也抓得到）。"
           "示波器確認 armed 才跑 ARB，沒觸發重做、還是沒有判缺資料（不強制擷取）；上電前等 VBUS 放電到 0.1 V 以下。",
        10: f"測量目的：Voltage margin With VIN（M.2，VIN 標稱 {vin:g} V）。本次 ARB 準位 = 標稱 × {pct or '各百分比'} %"
            "，每個準位上電後確認各 rail 時序、穩態電壓（P Mean）與認碟；設計檔沒寫的百分比不另造限值。",
        11: f"測量目的：Power Instantaneous ON Off（M.2，VIN 標稱 {vin:g} V）。測試主機在 OS、認到碟後，VIN 從 {vin:g} V"
            f"（供電電壓）OFF t 再回到 {vin:g} V（觸發在 OFF 那一刻），主機不重開、直接重掃碟盤，驗證能否再認到碟；"
            "輸出看 VIN、VBUS、BUSPG、RSTn（DUT 有沒有 reset）。",
        12: f"測量目的：Power Brownout（M.2，VIN 標稱 {vin:g} V）。VIN 以 1 ms 降到中間電位、停 Short／Long 後回到 {vin:g} V，"
            "確認 PC recognition；每個 pattern 測完重掃碟盤、認碟。Pattern 1–4 規範（50 %），5–10 看 PLP 門檻與撐住時間"
            "（3.0／2.8／2.5／0.5 V，3 ms–300 ms），記 VBUS 最低／反彈／回升斜率、BUSPG、DUT 有沒有 reset。",
    }.get(int(tid))
    return txt


def _cases(run_dir, caps, s_rows, col, t_rows):
    """每一次擷取（= 每個 ARB case）一段：判定、明細、實圖（兩台上下）、ARB 波形、各通道波形（12-08 起不放原始檔連結）。
    2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」（取代同日「每次截取不用秀到 html」）"""
    pcr = {r[0]: r[6] for r in t_rows if len(r) > 6}                      # 序號 → PC recognition
    out = []
    for js in caps:
        seq = js.get("seq")
        folder = next((d for d in glob.glob(os.path.join(run_dir, f"{int(seq):04d}_*")) if os.path.isdir(d)), None) \
            if seq is not None else None
        if not folder:
            continue
        row = next((r for r in s_rows if col(r, "序號") == str(seq)), [])
        ch = ((js.get("arb") or {}).get("channels") or [{}])[0]
        nv = js.get("nvme") or {}
        v = pcr.get(str(seq), "")
        rec_only = v == "記錄"                                             # 12-08 Ramp down：只記錄、不判
        if rec_only:
            v = ""
        elif js.get("noise7"):                                            # 0.144 Test ID 7：照本工具判定（N/A、ERROR 照寫）
            v = v or (js["noise7"].get("verdict") or js["noise7"].get("rec") or "")
        elif v not in ("PASS", "FAIL"):
            v = ("PASS" if nv.get("result") == "OK" else "FAIL") if nv.get("result") else ""
        case = _uniq_join((f"Case {ch['case']}" if ch.get("case") else "", ch.get("case_label", ""), ch.get("sweep", "")))
        title = f"#{seq}　" + (f"{ch.get('template_name', '')}　{case}" if ch else "只擷取") + \
            (f"　{col(row, '方向')}" if col(row, "方向") else "")
        kvs = ([("目的", m2_purpose(ch))] if m2_purpose(ch) else []) + [
               ("觸發時間", str(js.get("time", "")).replace("T", " ")), ("觸發方式", col(row, "觸發方式")),
               ("輔觸發", "Y" if js.get("slave_triggered") else "N"), ("方向", col(row, "方向")),
               ("ARB", " ".join(str(x) for x in (f"CH{ch.get('ch')}" if ch.get("ch") else "", ch.get("template_name", ""), case,
                                                f"{ch['duration_s'] * 1e3:.1f} ms" if ch.get("duration_s") else "") if x)),
               ("NVMe", " ".join(str(x) for x in (nv.get("result", ""), f"找到 {nv['found']} 顆" if "found" in nv else "",
                                                 nv.get("link") or "", nv.get("detail") or "") if x)),
               ("備註", js.get("gap_before", "")), ("資料夾", os.path.basename(folder))] + \
            ([("判定", "只記錄（Ramp down 下電，不判）")] if rec_only else []) + _n7_kvs(js.get("noise7"))
        img = _seq_png(folder, seq, "畫面_上下.png")
        extra = [(cap_, _seq_png(folder, seq, fn)) for cap_, fn in (("ARB 波形（這個 case）", "ARB波形.png"),
                                                                           (RST_ZOOM_CAP, RST_ZOOM_PNG),     # 0.119 Test ID 5
                                                                           ("VIN ramp 放大（slew）／VBUS 放電（PC 繪圖）",
                                                                            "VIN_ramp放大.png"),
                                                                           ("Ramp down VIN／VBUS fall time 90→10 %（PC 繪圖）",
                                                                            "下電_fall_time.png"),
                                                                           ("各通道波形（PC 繪圖）", "波形.png"),
                                                                           # 0.144 Test ID 7（Noise on VIN）
                                                                           # 0.162（12-17 使用者：「要把時間軸再調小 頻率越高越密不好確認」）
                                                                           ("VIN／VBUS 小時基 · Idle（輔 6104B 實圖，約 5–12 個週期）", "Idle_VIN_VBUS放大.png"),
                                                                           ("VIN／VBUS 小時基 · Workload（輔 6104B 實圖）", "Workload_VIN_VBUS放大.png"),
                                                                           ("各路 FFT · Idle（本機 Hann 窗 FFT，PC 繪圖；紅虛線 = 注入頻率）",
                                                                            "FFT_Idle.png"),
                                                                           # 0.150（12-17 使用者「加入」）：示波器 FFT 疊圖，同 All in Test
                                                                           (N7_FFT_CAP.format("Idle", "主 8208HD"), "Idle_A_FFT.png"),
                                                                           (N7_FFT_CAP.format("Idle", "輔 6104B"), "Idle_B_FFT.png"),
                                                                           ("兩台實圖 · Workload（fio 跑的時候）", "Workload_畫面_上下.png"),
                                                                           ("各路 FFT · Workload（本機 FFT，PC 繪圖）", "FFT_Workload.png"),
                                                                           (N7_FFT_CAP.format("Workload", "主 8208HD"), "Workload_A_FFT.png"),
                                                                           (N7_FFT_CAP.format("Workload", "輔 6104B"), "Workload_B_FFT.png"))
                 if _seq_png(folder, seq, fn)]
        extra = [(cap_, _small(x) if x.endswith("_FFT.png") else x) for cap_, x in extra]   # 疊圖多（每個頻點 4 張）→ 壓小再內嵌
        # 12-08 使用者：「HTML 不要點 csv … 那些檔案，因為只會提供 html 出去，點了會沒檔案」→ 不放原始波形連結（圖都內嵌在 HTML）
        out.append({"title": title, "verdict": v, "kvs": kvs, "image": img,
                    "caption": f"兩台實圖（輔 6104B 上／主 8208HD 下）· #{seq}", "extra_images": extra, "links": []})
    return out


def _small(path, width=1280):
    """報告內嵌用的小圖（JPEG，寬 ≤ 1280；存暫存資料夾，原圖不動）→ 路徑；做不到或沒變小 → 原圖"""
    import hashlib
    import tempfile
    try:
        from PIL import Image
        d = os.path.join(tempfile.gettempdir(), "scope_wave_saver_report")
        os.makedirs(d, exist_ok=True)
        key = f"{os.path.abspath(path)}|{os.path.getmtime(path)}|{os.path.getsize(path)}"
        out = os.path.join(d, hashlib.md5(key.encode("utf-8")).hexdigest() + ".jpg")
        if not os.path.isfile(out):
            with Image.open(path) as im:
                im = im.convert("RGB")
                if im.width > width:
                    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
                im.save(out, quality=82)
        return out if os.path.getsize(out) < os.path.getsize(path) else path
    except Exception:  # noqa: BLE001
        return path


def _n7_board(b):
    """12-16 AC ripple board 繼電器：實際間隔（開：ripple board → T3AFG；關：T3AFG → ripple board）；沒動 → ""（不列）"""
    if not b:
        return ""
    on, off = b.get("on_gap_s"), b.get("off_gap_s")
    return (f"relay CH{b.get('ch')}：ripple board ON →" + (f" {on:.2f} s" if on is not None else "") + " → T3AFG ON；"
            "T3AFG OFF →" + (f" {off:.2f} s" if off is not None else "") + " → ripple board OFF"
            + (f"（設定 {b['gap_s']:g} s）" if b.get("gap_s") is not None else ""))


def _NZ():
    from . import noise7
    return noise7


def _n7_lim(n7):
    from . import noise7lim as LM
    return LM.text(n7.get("limit") or {})


def _n7_kvs(n7):
    """0.144 Test ID 7 每個 case 段：注入、VIN 實測、噪訊中 link、Idle 衰減最小、Workload、說明"""
    if not n7:
        return []
    idle = ((n7.get("phases") or {}).get("Idle") or {}).get("ffts") or []
    fs = [f for f in idle if f.get("atten_db") is not None]
    w = min(fs, key=lambda f: f["atten_db"]) if fs else None
    return [("VIN 供電", n7.get("vin_src") or ""),
            ("打 noise 前認碟", (n7.get("pre") or "") + (f"　{n7['pre_fix']}" if n7.get("pre_fix") else "")),
            ("注入", _NZ().inj_desc(n7)),
            ("VIN 實測", _NZ().vin_desc(n7) + "　" + str(n7.get("inj_ok") or "")),
            ("噪訊中 PCIe link", n7.get("link_disp") or ""),
            ("加大找極限", _n7_lim(n7)),
            ("注入關掉後認碟", n7.get("cycle_note") or ""),          # 0.149：rescan → link reset → PWR_SW 重開
            ("相對 VIN 衰減最小（Idle）", f"{w['src']} {w['atten_db']:.1f} dB" if w else "—"),
            ("Workload", f"{n7.get('wl_name') or ''}　{_NZ().wl_text(n7)}" if _NZ().wl_side(n7) else (n7.get("wl_note") or "—")),
            ("AC ripple board", _n7_board(n7.get("board"))),
            ("主輔同步", "／".join(dict.fromkeys(f"{ph} {d.get('sync')}" for ph, d in (n7.get("phases") or {}).items()
                                               if isinstance(d, dict) and d.get("sync")))),
            ("判定說明", n7.get("notes") or "")]     # 不用「說明」：共用報告會把「說明」當成 case 目的（u2core.casepurpose）


N7_FFT_CAP = "示波器 FFT 實圖 · {} · {}（各路疊圖；有注入時 Zoom 到注入頻率、游標 = 注入頻率）"
RAMP_RE = re.compile(r"t1\s*([\d.]+)\s*ms\s*Ramp\s*(up|down)", re.I)
RST_ZOOM_PNG = "Reset觸發_VBUS.png"                 # 0.119：capture._reset_zoom 存的檔名
RST_ZOOM_CAP = ("Reset 觸發放大（用示波器存下的波形 CSV 畫，PC 繪圖，不是示波器實圖）：上方結論；RSTn 轉態那一刻的 VBUS、"
                "Reset IC 門檻範圍、當時 VIN、delay、RSTn rise／fall time")


MARGIN_RE = re.compile(r"([\d.]+)\s*%\s*=\s*([\d.]+)\s*V")
PF_STYLE = {True: "background:#DAFBE1;color:#1A7F37", False: "background:#FFEBE9;color:#CF222E"}   # UI 狀態色（PASS／FAIL）
PLP_PG_V = 1.0       # PLP（BUSPG）判定：BUSPG 平均 > 1.0 V = 拉高 = PLP OK（12-04 使用者：「BUSPG OK」）；
#                      0.171 起輔 C4 量 VSTR：數值列在「各訊號平均」與 PLP 實測／spec 對比表，PLP OK 還是看 BUSPG


def _is_down(g):
    """這一欄是 Test ID 3 的 Ramp down（下電）case"""
    m = RAMP_RE.search(str(g[0]))
    return bool(m and m.group(2).lower() == "down")


def _result_html(groups, e, img_src, tname, vin, ch_tbl, unit_head="Test case", wave=None):
    """12-04 使用者人工報告（Test ID 10）→「照這樣方式做」→「這些輸出 IO 都會看同樣的」（Test ID 3／5／10／11／12）：
    ① Test Result：一欄一個 test case，列 = VIN 設定（有的話）、各訊號平均、每一次認碟（#1、#2…）、PLP（BUSPG）
    ② Waveform：一格一個 case（主＋輔疊同一張），一列三格
    groups = [(欄名, 圖標題, VIN 設定 or None, [items])]；欄位多時每 8 欄一張表。"""
    from .rails import SIGNAL_ORDER, UNIT_A
    names = [n for n in SIGNAL_ORDER if any(n in it["means"] for g in groups for it in g[3])]
    ntry = max(len(g[3]) for g in groups)

    def avg(its, n):
        vals = [it["means"][n] for it in its if n in it["means"]]
        return sum(vals) / len(vals) if vals else None

    def pf(ok, link=""):
        # 12-04 使用者：「正常要 gen5 4lane」→ 認碟格附上實際 link（Gen5 x4），降速 / 降寬一眼看得到
        lk = f"<br>{e(link)}" if link else ""
        return f"<td style='{PF_STYLE[ok]}'><b>{'Pass' if ok else 'Fail'}</b>{lk}</td>"
    tables = []
    for c0 in range(0, len(groups), 8):
        gs = groups[c0:c0 + 8]
        th = "".join(f"<th>{e(g[0])}</th>" for g in gs)
        rows = []
        if any(g[2] is not None for g in gs):
            rows.append("<tr><td>VIN 設定 (V)</td>" + "".join(f"<td><b>{'—' if g[2] is None else f'{g[2]:g}'}</b></td>"
                                                           for g in gs) + "</tr>")
        for n in names:
            u = "A" if n in UNIT_A else "V"
            cells = ""
            for g in gs:
                a = avg(g[3], n)
                cells += f"<td>{'—' if a is None else (f'{a:.3f}' if u == 'A' else f'{a:.2f}')}</td>"
            rows.append(f"<tr><td>{e(n)} ({u})</td>{cells}</tr>")
        if any(it.get("slew") is not None for g in gs for it in g[3]):   # 12-07 使用者：ramp up／down 要有 VIN slew rate
            cells = ""
            for g in gs:
                vals = [it["slew"] for it in g[3] if it.get("slew") is not None]
                cells += f"<td>{'—' if not vals else f'{sum(vals) / len(vals):+.3g}'}</td>"
            rows.append(f"<tr><td>VIN slew rate (V/ms)</td>{cells}</tr>")
        if any(it.get("t0100") is not None for g in gs for it in g[3]):  # 0.118：10–90 % ÷ 0.8，跟設定 t1（0→100 %）直接比
            cells = ""
            for g in gs:
                vals = [it["t0100"] for it in g[3] if it.get("t0100") is not None]
                cells += f"<td>{'—' if not vals else f'{sum(vals) / len(vals):.3g}'}</td>"
            rows.append(f"<tr><td>VIN 0–100 % 換算 (ms)</td>{cells}</tr>")
        if any(it.get("hold") is not None for g in gs for it in g[3]):   # 12-07：Ramp down 時 DUT PLP 撐住 RSTn 的時間
            cells = ""
            for g in gs:
                vals = [it["hold"] for it in g[3] if it.get("hold") is not None]
                cells += f"<td>{'—' if not vals else f'{sum(vals) / len(vals):.1f}'}</td>"
            rows.append(f"<tr><td>VIN 0 V → RSTn ↓ (ms)</td>{cells}</tr>")
        if any(it.get("vbus_dis") is not None or it.get("vbus_end") is not None for g in gs for it in g[3]):
            cells = ""                                                # 12-08：Ramp down VBUS 放電到 0 V
            for g in gs:
                vals = [it["vbus_dis"] for it in g[3] if it.get("vbus_dis") is not None]
                ends = [it for it in g[3] if it.get("vbus_dis") is None and it.get("vbus_end") is not None]
                end = max((it["vbus_end"] for it in ends), default=None)
                why = "主機板漏電" if any(it.get("vbus_stuck") for it in ends) else "還在放電"
                cells += ("<td>" + (f"{sum(vals) / len(vals):.0f}" if vals else (f"停在 {end:.2f} V（{why}）" if ends else "—"))
                          + "</td>")
            rows.append(f"<tr><td>RSTn ↓ → VBUS ≤ 0.2 V (ms)</td>{cells}</tr>")
        for key, lab in (("vin_fall", "VIN fall 90→10 % (ms)"), ("vbus_fall", "VBUS fall 90→10 % (ms)")):   # 12-09：Ramp down fall time
            if any(it.get(key) is not None for g in gs for it in g[3]):
                cells = ""
                for g in gs:
                    vals = [it[key] for it in g[3] if it.get(key) is not None]
                    cells += f"<td>{'—' if not vals else f'{sum(vals) / len(vals):.4g}'}</td>"
                rows.append(f"<tr><td>{lab}</td>{cells}</tr>")
        for i in range(ntry):
            cells = ""
            for g in gs:
                its = g[3]
                cells += "<td>—</td>" if i >= len(its) or not its[i]["nv"] else \
                    pf(its[i]["nv"] == "OK", its[i].get("link", ""))
            rows.append(f"<tr><td>NVMe 認碟 #{i + 1}</td>{cells}</tr>")
        cells = ""
        for g in gs:
            a = avg(g[3], "BUSPG")
            if _is_down(g):                            # 12-07：Ramp down 是下電，BUSPG 本來就會掉 → 不判（不是 Fail）
                cells += "<td>—（下電）</td>"
                continue
            cells += "<td>—</td>" if a is None else pf(a > PLP_PG_V)
        rows.append(f"<tr><td>PLP（BUSPG &gt; {PLP_PG_V:g} V）</td>{cells}</tr>")
        tables.append(f"<div class='tw'><table><thead><tr><th>{e(unit_head)}</th>{th}</tr></thead>"
                      f"<tbody>{''.join(rows)}</tbody></table></div>")
    result = ("<h2>Test Result" + (f" · {e(tname)}" if tname else "") + (f"（VIN 標稱 {e(vin)} V）" if vin else "") + "</h2>"
              + "".join(tables) +
              "<p class='note'>電壓 = 每次擷取畫面最後 25 % 的平均（穩定值），多次取平均；PLP 用 BUSPG 是否拉高判定"
              "（VSTR = 輔 C4 PLP 儲能電壓，0.171 起才有，只列數值）。</p>")
    return result + ch_tbl + (wave if wave is not None else _wave_grid(groups, e, img_src))


def _fig(it, e, img_src, alt):
    if not it:
        return "<div>—（沒有這個 case）</div>"
    cap_ = f"#{it['seq']}　{e(it['how'] or '')}" + (f"　認碟 {e(it['nv'])}" if it["nv"] else "")
    if not it["img"]:
        return f"<div>{cap_}（沒有波形）</div>"
    zoom = it.get("zoom")                      # 12-08：VIN ramp 放大（slew）／Ramp down VBUS 放電
    zf = (f"<figure class='tblimg'><img style='width:100%' src='{img_src(zoom)}' alt='{e(alt)} VIN ramp 放大'>"
          f"<figcaption>VIN ramp 放大" + ("／VBUS 放電" if "down" in str(it.get("label", "")).lower() else "")
          + "（PC 繪圖）</figcaption></figure>") if zoom else ""
    fall = it.get("fall")                      # 12-09：Ramp down VIN／VBUS fall time
    ff = (f"<figure class='tblimg'><img style='width:100%' src='{img_src(fall)}' alt='{e(alt)} fall time'>"
          f"<figcaption>VIN／VBUS fall time 90→10 %（PC 繪圖）</figcaption></figure>") if fall else ""
    return (f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['img'])}' alt='{e(alt)}'>"
            f"<figcaption>{cap_}</figcaption></figure>" + zf + ff)


def _multi(groups_its):
    """有沒有任何一格超過一次擷取"""
    return any(len([x for x in its if x and x.get("img")]) > 1 for its in groups_its)


def _loops(n_list):
    """每個 case 的擷取數 → 圈數（最多那個）"""
    return max([n for n in n_list] or [0])


def _ramp_wave_grid(ramp, e, img_src, sfx=""):
    """12-07 使用者（看示範報告後「改成你建議」）：Test ID 3 波形照 12-04 人工報告——每個 t1 一列，
    Power On（Ramp up：VIN 上升＋8 CH 上電）、Power Off（Ramp down：VIN 下降＋8 CH 下電）兩張並排
    12-09 使用者：「多圈以上排版方式不要用累加呈現」→ 選「每圈分開一段」：第 k 圈各一段，每段照單圈排法"""
    rows = []
    if not sfx and _multi([its for d in ramp.values() for its in (d["up"], d["down"])]):
        n = _loops([len(its) for d in ramp.values() for its in (d["up"], d["down"])])
        out = []
        for k in range(n):
            rk = {t1: {"up": d["up"][k:k + 1], "down": d["down"][k:k + 1]} for t1, d in ramp.items()
                  if d["up"][k:k + 1] or d["down"][k:k + 1]}
            if rk:
                out.append(_ramp_wave_grid(rk, e, img_src, sfx=f" — 第 {k + 1} 圈"))
        return "".join(out)
    for t1 in sorted(ramp):
        d = ramp[t1]
        up = next((x for x in d["up"] if x["img"]), (d["up"] or [None])[0])
        dn = next((x for x in d["down"] if x["img"]), (d["down"] or [None])[0])
        rows.append(f"<tr><td><b>t1 {t1:g} ms</b></td><td>{_fig(up, e, img_src, f't1 {t1:g} ms Power On')}</td>"
                    f"<td>{_fig(dn, e, img_src, f't1 {t1:g} ms Power Off')}</td></tr>")
    return (f"<h2>Test Result Waveform{e(sfx)}（每個 t1 一列：Power On ＝ Ramp up、Power Off ＝ Ramp down；主＋輔同一張）</h2>"
            "<div class='tw'><table><colgroup><col style='width:8%'><col style='width:46%'><col style='width:46%'>"
            "</colgroup><thead><tr><th>t1</th><th>Power On（Ramp up）</th><th>Power Off（Ramp down）</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def _wave_grid(groups, e, img_src, sfx=""):
    """Test Result Waveform：一格一個 case（主＋輔疊同一張），一列三格；
    12-09 使用者：「多圈以上排版方式不要用累加呈現」→ 選「每圈分開一段」：第 k 圈各一段（每段一列三格，同單圈）"""
    if not sfx and _multi([g[3] for g in groups]):
        n = _loops([len(g[3]) for g in groups])
        out = []
        for k in range(n):
            gk = [tuple(g[:3]) + (g[3][k:k + 1],) for g in groups if g[3][k:k + 1]]
            if gk:
                out.append(_wave_grid(gk, e, img_src, sfx=f" — 第 {k + 1} 圈"))
        return "".join(out)
    figs = []
    for g in groups:
        its = g[3]
        it = next((x for x in its if x["img"]), its[0])
        cap_ = f"#{it['seq']}　{e(it['how'] or '')}" + (f"　認碟 {e(it['nv'])}" if it["nv"] else "")
        body = (f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['img'])}' alt='{e(g[1])}'>"
                f"<figcaption>{cap_}</figcaption></figure>") if it["img"] else f"<div>{cap_}（沒有波形）</div>"
        if it.get("rst"):                                   # 0.119 Test ID 5：RSTn 轉態那一刻的 VBUS 放大圖
            body += (f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['rst'])}' alt='{e(g[1])} Reset 觸發'>"
                     f"<figcaption>{e(RST_ZOOM_CAP)}</figcaption></figure>")
        figs.append(f"<td><b>{e(g[1])}</b>{body}</td>")
    grid = "".join("<tr>" + "".join(figs[i:i + 3]) + "<td></td>" * (3 - len(figs[i:i + 3])) + "</tr>"
                   for i in range(0, len(figs), 3))
    return (f"<h2>Test Result Waveform{e(sfx)}（主＋輔同一張）</h2>"
            "<div class='tw'><table><colgroup><col style='width:33.3%'><col style='width:33.3%'><col style='width:33.3%'>"
            f"</colgroup><tbody>{grid}</tbody></table></div>")


IO_MAX_PTS = 5000     # IO 統一表「到正常輸出」用的取樣點數上限（每根波形分段平均成這麼多點）


def _seq_png(folder, seq, fn):
    """0.099：每次擷取的圖片檔 → 路徑（新檔名 0001_TID10_Case01_Loop1_<fn>，舊檔名 0001_<fn> 也找得到）；沒有 → None"""
    if not folder:
        return None
    pat = re.compile(rf"^{int(seq):04d}_(?:(?:TID\d+_)?Case[^_]+_Loop\d+_)?{re.escape(fn)}$")
    try:
        for x in sorted(os.listdir(folder)):
            if pat.match(x) and os.path.isfile(os.path.join(folder, x)):
                return os.path.join(folder, x)
    except OSError:
        pass
    return None


def _case_waves(run_dir, seq):
    """這一次擷取各通道的波形 → [(角色 主／輔, CH, 名稱, y)]（讀 .trc；沒有 → 讀 .csv）"""
    import numpy as np
    from .lecroy import first_block, parse_wavedesc
    folder = next((d for d in glob.glob(os.path.join(run_dir, f"{int(seq):04d}_*")) if os.path.isdir(d)), None)
    out = []
    if not folder:
        return out
    # 0.099：序號後面可能多 TID10_Case01_Loop1_（舊資料沒有也讀得到）
    pat = re.compile(rf"^{int(seq):04d}_(?:(?:TID\d+_)?Case[^_]+_Loop\d+_)?(主|輔)_[^_]+_C(\d+)_(.+)\.(trc|csv)$")
    seen = set()
    for fn in sorted(os.listdir(folder), key=lambda x: (not x.endswith(".trc"), x)):
        m = pat.match(fn)
        if not m or (m.group(1), m.group(2)) in seen:
            continue
        try:
            if m.group(4) == "trc":
                with open(os.path.join(folder, fn), "rb") as f:
                    _t, y, _m = parse_wavedesc(first_block(f.read()))
            else:
                y = np.loadtxt(os.path.join(folder, fn), delimiter=",", skiprows=1)[:, 1]
        except Exception:  # noqa: BLE001
            continue
        y = np.asarray(y, dtype=float)
        if len(y) > IO_MAX_PTS:
            # 12-08 實機 PHYIO：示波器 P Mean 0.921 V 在設計 0.8963–0.9236 內，但等距抽點帶著高頻雜訊（最高 0.946）
            # → 「沒有連續 50 點落在範圍內」被判未到。改成分段平均（每段 = 原始 n 點的平均，等於低通），雜訊不會撐破 ±1.5 % 的範圍
            k = len(y) // IO_MAX_PTS
            y = y[:k * IO_MAX_PTS].reshape(IO_MAX_PTS, k).mean(axis=1)
        seen.add((m.group(1), m.group(2)))
        out.append((m.group(1), int(m.group(2)), m.group(3), y))
    return out


def _vin_vs_arb(means, level):
    """12-08 使用者（Test ID 10 報告「VIN 對 ARB」整欄 N/A）：VIN 穩態（示波器 P Mean）對這個準位的 ARB 設定電壓。
    容許 = All in Test arbcheck 的 ±5 %（至少 0.3 V；工具預設，非規範值）。輔示波器畫面只有 200 ms，放不下整段 3 s 的 ARB，
    所以只比準位、不比時間。→ {"verdict", "summary"}（iotable 的 arb 欄）"""
    try:
        from u2core import arbcheck as AC
        tol_p, floor = AC.LEVEL_TOL, AC.LEVEL_FLOOR_V
    except Exception:  # noqa: BLE001
        tol_p, floor = 0.05, 0.3
    v = means.get("VIN")
    if v is None:
        return {"verdict": "N/A", "summary": "N/A：沒量到 VIN"}
    tol = max(abs(level) * tol_p, floor)
    d = float(v) - level
    pct = f"（{d / level * 100:+.1f} %）" if level else ""
    return {"verdict": "PASS" if abs(d) <= tol else "FAIL",
            "summary": f"VIN {float(v):.4g} V／ARB {level:g} V{pct}，容許 ±{tol:.3g} V"}


def _tid10_tables(caps, info, t_rows, run_dir="", log=None):
    """12-07 使用者：「HTML report 跟 All in Test 一樣擺設」→ 選「全部對齊 All in Test」。
    All in Test 的 Test ID 10 報告（plpspecs._vin_export_extra → u2core.iotable.report_parts，11-12 使用者核准的
    IO Measurement 統一表）：① 結果摘要（一個準位一列：判定／VIN 對 ARB／到正常輸出 = DesignSpec min／max）
    ② VIN 對保護門檻（OVP／UVLO；Autotest_tool 0.304，有這版才有）③ IO Measurement 明細（收合）④ 門檻定義（收合）。
    這裡把每一次擷取組成同樣的 IO 紀錄（通道波形取 .trc、P Mean 放 means），直接呼叫 u2core.iotable 出表——同一份程式，不另做版面。
    DUT 設計表：照 VIN 標稱選（powerprofile.match_vin；M.2 → M2_3V3、U.2 → U2_12V），出完表還原。
    不是 Test ID 10（case 名稱不是「95 % = 3.135 V」）→ None"""
    from u2core import iotable as IOT
    from u2core import powerprofile as PP
    from .rails import UNIT_A
    pcr = {r[0]: r[6] for r in t_rows if len(r) > 6}
    ents, vin = [], None
    for js in caps:
        ch = ((js.get("arb") or {}).get("channels") or [{}])[0]
        m = MARGIN_RE.search(str(ch.get("case_label", "")))
        if not m or ch.get("test_id") not in (10, "10"):
            return None
        vin = vin or ch.get("vin")
        seq = js.get("seq")
        nv = js.get("nvme") or {}
        rec = pcr.get(str(seq), "")
        if rec not in ("PASS", "FAIL"):
            rec = ("PASS" if nv.get("result") == "OK" else "FAIL") if nv.get("result") else "N/A"
        notes = " ".join(str(x) for x in (f"#{seq}", nv.get("link") or "", nv.get("detail") or "") if x)
        found = []
        for role, c, nm, y in (_case_waves(run_dir, seq) if run_dir and seq is not None else []):
            found.append({"label": f"{'Master' if role == '主' else 'Slave'} · {nm}", "sig": nm, "samples": list(y),
                          "ch": c, "scope": "A" if role == "主" else "B", "kind": "I" if nm in UNIT_A else "V"})
        temp = temp_of(info)[0]                          # 沒進溫箱一律 25 °C 室溫
        var = f"Test ID 10 · {float(m.group(1)):g} %（VIN {float(m.group(2)):g} V @ {temp:g} °C）"
        ents.append({"var": var, "found": found, "missing": [], "arb": _vin_vs_arb(js.get("means") or {}, float(m.group(2))),
                     "res": {"rec": rec, "notes": notes, "means": js.get("means") or {}}})
    if not ents:
        return None
    st = {10: ents}
    old = PP.get()
    try:
        prof = PP.match_vin(float(str(vin).split("/")[0])) if vin else None
    except (TypeError, ValueError):
        prof = None
    try:
        if prof:
            PP.set_current(prof)
        sums = [(f"Test ID 10 · 結果摘要（一個輸入變因一列；到正常輸出 = DesignSpec min／max）",
                 list(IOT.SUMMARY_HEAD), IOT.summary_rows(st, 10), {"verdict_col": 2, "wrap": {1, 3, 5, 6}})]
        vl = IOT.vin_limit_tables(st, 10) if hasattr(IOT, "vin_limit_tables") else []
        if not vl and log:
            log("ℹ Autotest_tool 還沒有 0.304（VIN 對保護門檻表）→ 報告先不放 OVP／UVLO 表")
        detail = [(IOT.title(10), IOT.head(), IOT.rows(st, 10), {"verdict_col": 7, "wrap": {1, 4, 8}, "collapsed": True})]
        return sums + vl[:1] + detail + vl[1:]
    finally:
        if prof:
            PP.set_current(old)


def health_table(s_head, s_rows, t_head=(), t_rows=(), pre=None):
    """12-09 使用者：「PCIe 還要多 case 前後 AER／warn 值比較」→ summary.csv 每次認到碟時記的
    PCIe AER（corr／nonfatal／fatal）＋ SMART（critical warning、media errors、error log、警告／臨界溫度時間）
    排成一張表，每格「本次值（+Δ 跟前一次比）」；第 1 列跟「開始前」比（nvme_開始前.json 的 health）。
    0.098（12-09 使用者同意）：AER 計數每次上電重新列舉就歸零 → AER 欄只寫本次值、不算 Δ，不是 0 就 ⚠；
    SMART（ME／EL／溫度時間）是碟內累計值，照舊比前一次。只記錄、不判。沒有任何值 → None"""
    from .nvmecheck import HEALTH_COLS
    sh = {h: i for i, h in enumerate(s_head)}
    th = {h: i for i, h in enumerate(t_head)}
    if not all(c in sh for c in HEALTH_COLS):
        return None

    def g(r, h, k):
        i = h.get(k)
        return r[i] if i is not None and i < len(r) else ""

    def num(x):
        try:
            return int(float(x))
        except (TypeError, ValueError):
            return None
    cond = {g(r, th, "序號"): g(r, th, "條件") for r in t_rows}
    keymap = dict(zip(HEALTH_COLS, (("aer", "corr"), ("aer", "nonfatal"), ("aer", "fatal"), ("smart", "crit_warn"),
                                    ("smart", "media_err"), ("smart", "err_log"), ("smart", "warn_temp"), ("smart", "crit_temp"))))
    prev = {}
    if pre:
        for c, (grp, k) in keymap.items():
            prev[c] = num(((pre.get(grp) or {}) if isinstance(pre, dict) else {}).get(k))
    rows, any_v = [], False
    if any(v is not None for v in prev.values()):
        rows.append(["開始前", "—", "OK"] + ["" if prev[c] is None else str(prev[c]) for c in HEALTH_COLS])
    for r in s_rows:
        vals = {c: num(g(r, sh, c)) for c in HEALTH_COLS}
        if all(v is None for v in vals.values()):
            continue
        any_v = True
        cells = []
        for c in HEALTH_COLS:
            v, p0 = vals[c], prev.get(c)
            if v is None:
                cells.append("—")
                continue
            if c == "SMART CW":
                cells.append(f"0x{v:X}" + (" ⚠" if v else ""))
            elif c.startswith("AER"):
                # 0.098：AER 計數每次 DUT 上電／主機開機重新列舉就歸零 → 本次值 = 這個 case 新發生的錯誤；
                # 不跟前一次比（前 3、本次 1 以前會漏標），不是 0 就 ⚠
                cells.append(f"{v} ⚠" if v else str(v))
            elif p0 is not None and v > p0:
                cells.append(f"{v}（+{v - p0}）⚠")
            else:
                cells.append(str(v))
            prev[c] = v
        seq = g(r, sh, "序號")
        rows.append([seq, cond.get(seq, "") or g(r, sh, "NVMe 觸發"), g(r, sh, "NVMe 判定")] + cells)
    if not any_v:
        return None
    return ("PCIe AER／SMART 每個 case 前後比較（只記錄不判；AER = 本次上電後的計數，不是 0 就 ⚠；SMART（+Δ）= 比前一次增加 ⚠）",
            ["序號", "條件", "認碟", "AER corr", "AER nonfatal", "AER fatal", "SMART CW", "Media errors", "Error log",
             "警告溫度時間", "臨界溫度時間"], rows, {})


def env_table(s_head, s_rows, t_head=(), t_rows=()):
    """0.143（12-16 使用者：「su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內」「4 corner」）：
    summary.csv 每個 case 的溫箱 PV／SV、GL840 勾選通道、NVMe SMART 勾選的各組溫度、WCTEMP／CCTEMP、AEN 排成一張表。
    只記錄不判（AEN 或 SMART 綜合 ≥ WCTEMP → 一頁式總結 WARN，見 _health_warns）。沒有任何值 → None"""
    sh = {h: i for i, h in enumerate(s_head)}
    th = {h: i for i, h in enumerate(t_head)}
    cols = [h for h in s_head if str(h).endswith("°C")] + (["AEN"] if "AEN" in sh else [])
    if not cols:
        return None

    def g(r, h, k):
        i = h.get(k)
        return r[i] if i is not None and i < len(r) else ""
    cond = {g(r, th, "序號"): g(r, th, "條件") for r in t_rows}
    rows = []
    for r in s_rows:
        vals = [str(g(r, sh, c)) for c in cols]
        if not any(v.strip() for v in vals):
            continue
        cells = []
        for c, v in zip(cols, vals):
            if c == "AEN":
                cells.append("—" if not v.strip() else ("無" if v.strip() == "無" else f"⚠ {v}"))
            else:
                cells.append(v.strip() or "—")
        seq = g(r, sh, "序號")
        rows.append([seq, cond.get(seq, "") or g(r, sh, "NVMe 觸發")] + cells)
    if not rows:
        return None
    return ("環境溫度／AEN 每個 case（溫箱 SU-221、GL840、NVMe SMART；°C；只記錄不判，AEN 或 SMART 綜合 ≥ WCTEMP → WARN）",
            ["序號", "條件"] + [c.replace(" °C", "") for c in cols], rows, {})


def seq_order_tables(r_head, r_rows, design=None):
    """12-09 使用者：「Test ID 4 可自動量測 VIN－Each rail time slot；each rail rise time；fall time 嗎？然後按前後排在 report 內」
    → rail_時序整理.csv（railstat）→ 兩張表，依實測先後排：
      · Power On 順序：Δt 上電（參考 rail＝VIN → 該 rail 到 90 %／邏輯門檻）由小到大＋ Rise time（10→90 %）＋穩態電壓
      · Power Off 順序：Δt 下電（參考 rail 開始掉 → 該 rail 掉到門檻）由小到大＋ Fall time（90→10 %）
    每格「平均（最小～最大）」ms；參考 rail 排第一（0）；沒量到的排最後寫「—（沒量到）」；電流 rail（舊資料的 IBUS）不排。
    0.139（12-16 使用者：「Sequence rail 量測時 要有 each rail：delta time／rise／fall 表格數據，並增加一欄 design spec 範圍」）：
    design = designref.rail_design(dut)（PJ2／EQ1）→ 兩張表最後多一欄「Design spec 範圍」（上電：電壓、開始（以 CORE 開始為 0）、
    Rise 10–90 % 換算；下電：電壓、設計沒給下電順序／Fall）；設計值只對照、不判"""
    rh = {h: i for i, h in enumerate(r_head)}

    def g(r, k):
        i = rh.get(k)
        return r[i] if i is not None and i < len(r) else ""

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    def cell(r, key):
        m = g(r, f"{key} 平均 ms")
        if m in ("", "參考"):
            return m
        lo, hi = g(r, f"{key} 最小 ms"), g(r, f"{key} 最大 ms")
        return f"{m}（{lo}～{hi}）" if lo and hi and lo != hi else m

    def volt(r):
        m, lo, hi = g(r, "電壓 平均 V"), g(r, "電壓 最小 V"), g(r, "電壓 最大 V")
        return f"{m}（{lo}～{hi}）" if m and lo and hi and lo != hi else m

    rails = [r for r in r_rows if g(r, "類型") != "電流" and "(A)" not in str(r[0])]
    out = []
    from .designref import DESIGN_NOTE
    dn = f"；{DESIGN_NOTE}（設計時間以 CORE 開始為 0，Δt 以 VIN 為 0）" if design else ""
    for key, tm, title, ph in (("Δt 上電", "Rise time", "Power On 順序（VIN → 各 rail time slot，依實測先後；Rise = 10 → 90 %"
                                + dn + "）", "up"),
                               ("Δt 下電", "Fall time", "Power Off 順序（VIN → 各 rail time slot，依實測先後；Fall = 90 → 10 %"
                                + dn + "）", "down")):
        def k_(r, key=key):
            m = g(r, f"{key} 平均 ms")
            if m == "參考":
                return (0, 0.0)
            v = num(m)
            return (1, v) if v is not None else (2, 0.0)
        have = [r for r in rails if k_(r)[0] < 2]
        if len([r for r in have if k_(r)[0] == 1]) < 1:
            continue
        rows, k = [], 0
        for r in sorted(rails, key=k_):
            o = k_(r)
            if o[0] < 2:
                k += 1
            dt = cell(r, key)
            row = [str(k) if o[0] < 2 else "—", r[0], f"{g(r, '示波器')} {g(r, 'CH')}".strip(),
                   "0（參考）" if dt == "參考" else (dt or "—（沒量到）"), cell(r, tm) or "—", volt(r) or "—"]
            if design:
                row.append((design.get(_rail_key(r[0])) or {}).get(ph) or "—")
            rows.append(row)
        head = ["順序", "rail", "示波器 CH", f"{key} ms（平均（最小～最大））", f"{tm} ms", "電壓 V"]
        out.append((title, head + (["Design spec 範圍"] if design else []), rows, {"wrap": {6}} if design else {}))
    return out


def _rail_key(name):
    """rail 表的名稱（可能帶「（輔）」、型號、空白）→ 設計表的鍵（CORE、VIN、RSTn…）"""
    import re
    n = re.split(r"[（( ·]", str(name or "").strip(), 1)[0]
    return {"P_1V8": "GPIO", "DDR_VPP": "DDRVPP"}.get(n.upper(), n if n in ("RSTn", "BUSPG", "VBUS") else n.upper())


# ------------------------------------------------------------------------------------------ 0.116 spec 對比表
# 12-10 使用者：「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」「Reset 觸發也要有實際量測表格跟 spec 對比」
# → 用既有表格（write_summary tables，不改 CSS／版面）。spec 一律 designref.plp_spec（Autotest_tool 單一來源）；
#   對比欄只標在不在 spec 內，不改 PASS／FAIL（同 Test ID 5／10 的設計值：只當參考）。
#   0.177（12-13 使用者「實際量測需與 designspec 對齊」）：超出 spec（⚠）→ 那一次認到碟的 PASS 改 WARN（spec_warns），仍不判 FAIL。
SPEC_HEAD = ["項目", "Spec（min／typ／max）", "實測", "對比（超出 → WARN）", "量法／出處"]
RESET_HEAD = ["項目", "Case", "Spec V（min／typ／max）", "實測 VIN（每輪）", "門檻範圍（含步階）", "對比（超出 → WARN）", "量法／出處"]
RESET_HEAD_VBUS = RESET_HEAD[:3] + ["實測（每輪；BUSPG 看 VIN、RSTn 看 VBUS）"] + RESET_HEAD[4:]   # 0.117 U.2 R3150、0.119 M.2 RT5147 都看 VBUS
RESET_HEAD_EQ1 = RESET_HEAD_VBUS                                                                  # 0.117 的名字（相容）
BO_HEAD = ["Case", "Dip", "Spec 預期", "實測（每輪）", "對比（超出 → WARN）"]


def _cap_ch(js):
    return ((js.get("arb") or {}).get("channels") or [{}])[0]


def _cap_lab(js):
    ch = _cap_ch(js)
    c, lab = ch.get("case"), str(ch.get("case_label") or "")
    return " ".join(x for x in ((f"Case {c}" if c not in (None, "") else ""), lab) if x) or f"#{js.get('seq')}"


def _run_vin(caps):
    for js in caps:
        try:
            v = float(str(_cap_ch(js).get("vin") or "").split("/")[0])
            if v > 0:
                return v
        except ValueError:
            pass
    return None


def _run_cap(caps):
    """0.173：這輪 DUT 容量（PJ2 C_STR 依容量）：擷取時記在 plp 的 dut_cap（手動欄位或 NVMe 讀回）→ 沒有就用 NVMe 認碟的容量"""
    for js in caps:
        c = (js.get("plp") or {}).get("dut_cap")
        if c not in (None, ""):
            return c
    for js in caps:
        for d in ((js.get("nvme") or {}).get("drives") or []):
            if d.get("capacity_b"):
                return d["capacity_b"]
    return None


def _tri_txt(r, nd=3, unit="V"):
    return "／".join("—" if x is None else f"{x:.{nd}f}" for x in r) + f" {unit}"


def _vals_txt(items, nd=3, unit="V"):
    """[(case 名稱, 值)] → 「2.800、2.810 V」；不只一個 case →「Case 7 …：2.800、2.810；Case 8 …：2.805 V」"""
    g = {}
    for lab, v in items:
        g.setdefault(lab, []).append(v)
    one = lambda vs: "、".join(f"{v:.{nd}f}" for v in vs)          # noqa: E731
    if len(g) == 1:
        return f"{one(next(iter(g.values())))} {unit}"
    return "；".join(f"{lab}：{one(vs)}" for lab, vs in g.items()) + f" {unit}"


def _cmp_txt(judges, words=None):
    """["in"／"high"／"low"…] → 「✓ 在 spec 內（3/3）」／「⚠ 高於 spec 1/3、✓ 2/3」"""
    words = words or {"in": "✓ 在 spec 內", "high": "⚠ 高於 spec", "low": "⚠ 低於 spec"}
    js = [j for j in judges if j]
    if not js:
        return "—"
    n = len(js)
    if len(set(js)) == 1:
        return f"{words[js[0]]}（{n}/{n}）"
    keys = ["high", "low"] + [k for k in words if k not in ("high", "low", "in")] + ["in"]   # 0.140：自訂鍵（RSTn L 的 vol）
    return "、".join(f"{words[k]} {js.count(k)}/{n}" for k in keys if js.count(k))


def _dev_txt(vals, typ):
    """實測 vs DS typ（DS 只給 typ）→ 「Δ −5～+8 %（DS 只給 typ）」"""
    d = [(v - typ) / typ * 100.0 for v in vals if typ]
    if not d:
        return "—"
    a, b = min(d), max(d)
    pm = lambda x: f"{x:+.0f}".replace("-", "−")                    # noqa: E731
    return (f"Δ {pm(a)} %" if pm(a) == pm(b) else f"Δ {pm(a)}～{pm(b)} %") + "（DS 只給 typ）"


def mp5519_tables(caps, sp=None):
    """各次 info.json 的 plp（capture._plp_events）＋ brownout → PLP IC 實測／spec 對比表（＋ Test ID 12 各 case 預期 vs 實測）。
    0.117：M.2 = PJ2 MP5519、U.2 = EQ1 SGM41664（名稱、門檻照 designref.plp_spec）。→ (tables, key_points)；沒有實測 → ([], [])"""
    from . import designref as DR
    sp = sp or DR.plp_spec(_run_vin(caps), cap=_run_cap(caps))
    if not sp:
        return [], []
    src = sp["src"]
    nm = sp.get("names") or DR.SPEC_NAMES["PJ2"]
    P = [(_cap_lab(js), js.get("plp") or {}) for js in caps if js.get("plp")]
    rows = []

    def add(name, spec, items, c, how, nd=3, unit="V"):
        if items:
            rows.append([name, spec, _vals_txt(items, nd, unit), c, how])
    fall = [(lab, p["pg_fall"]) for lab, p in P if (p.get("pg_fall") or {}).get("vbus") is not None]
    it = [(lab, float(f["vbus"])) for lab, f in fall]
    add("VBUS_DET（BUSPG 拉 low 時 VBUS）", _tri_txt(sp["det"]), it, _cmp_txt([DR.in_spec(v, sp["det"]) for _l, v in it]),
        "BUSPG ↓ 那一刻的 VBUS（輔 C2）；" + src["det"])
    it = [(lab, float(f["vbus_min"])) for lab, f in fall if f.get("vbus_min") is not None]
    u = sp.get("floor") or sp["pmic_uvlo_f"]
    fw = "UVLO" if sp.get("dut", "PJ2") == "PJ2" else "−VDET"
    add("PLP 接手瞬間 VBUS 最低", f"> {u[2]:.3f} V（{nm['floor']} {_tri_txt(u)}）", it,
        _cmp_txt(["in" if v > u[2] else ("high" if v >= u[0] else "low") for _l, v in it],
                 {"in": f"✓ 高於 {fw} max", "high": f"⚠ 落在 {fw} 範圍（看個體）", "low": f"⚠ 低於 {fw} min（會 reset）"}),
        f"BUSPG ↓ 後 5 ms 內 VBUS 最低；低於 {nm['floor_long']} 會 reset；" + src["pmic"])
    it = [(lab, float(f["reg"])) for lab, f in fall if f.get("reg") is not None]
    add("VBUS_REG（PLP 接手後穩壓）", _tri_txt(sp["reg"]), it, _cmp_txt([DR.in_spec(v, sp["reg"]) for _l, v in it]),
        "BUSPG ↓ 後 2–3 ms 的 VBUS 中位數；" + src["reg"])
    hd = [(lab, float(p["pg_fall"]["plp_ms"]), sp["hold"]((p.get("pre") or {}).get("p_w")), (p.get("pre") or {}).get("p_w"))
          for lab, p in P if (p.get("pg_fall") or {}).get("plp_end") == "down" and p["pg_fall"].get("plp_ms") is not None]
    if hd:
        des = [(h, w) for _l, _v, h, w in hd if h]
        rg = lambda xs, nd: f"{min(xs):.{nd}f}" + (f"–{max(xs):.{nd}f}" if f"{min(xs):.{nd}f}" != f"{max(xs):.{nd}f}" else "")  # noqa: E731
        why = next((str((p.get("pre") or {}).get("p_why")) for _lab, p in P
                    if (p.get("pg_fall") or {}).get("plp_end") == "down" and (p.get("pre") or {}).get("p_why")), "")
        spec = (f"設計 typ {rg([h[0] for h, _w in des], 0)}／worst {rg([h[1] for h, _w in des], 0)} ms"
                f"（負載 {rg([w for _h, w in des], 2)} W）") if des else \
            f"—（{why or f'沒有負載功率或 < {DR.PLP_MIN_LOAD_W:g} W'}，不算設計值）"
        add("PLP 撐住（BUSPG ↓ → PLP 放完）", spec, [(lab, v) for lab, v, _h, _w in hd],
            _cmp_txt(["in" if h and v >= h[1] else ("low" if h else None) for _l, v, h, _w in hd],
                     {"in": "✓ 不短於設計 worst", "low": "⚠ 比設計 worst 短"}),
            "BUSPG ↓ → VBUS 掉出穩壓（−0.15 V）；設計值的負載 = N6705 VIN 通道讀回電流（VIN 在準位那幾點的中位數）× 輔 VIN"
            "（0.171 起；之前的資料是 IBUS × VIN）；" + src["hold"], nd=0, unit="ms")
    _vstr_rows(P, sp, add, rows)                                    # 0.171 VSTR（輔 C4）
    rel_it, settled = [], []
    for lab, p in P:
        for k in ("pg_rise", "pg_back"):
            x = p.get(k) or {}
            if x.get("vbus") is not None:
                (settled if x.get("settled") else rel_it).append((lab, float(x["vbus"])))
    if rel_it or settled:
        c = _cmp_txt([DR.in_spec(v, sp["rel"]) for _l, v in rel_it]) if rel_it else "不比"
        if settled:
            c += f"（另 {len(settled)} 次 VBUS 早就穩了才拉高 = BUSPG 晚放開，不是門檻點，不比）"
        add("BUSPG release（BUSPG 拉 high 時 VBUS）", _tri_txt(sp["rel"]), rel_it + settled, c,
            "BUSPG ↑ 那一刻的 VBUS（上電或 VIN 回來）；" + src["rel"])
    on = [(lab, p["on"]) for lab, p in P if (p.get("on") or {}).get("tpor_ms") is not None]
    it = [(lab, float(o["tpor_ms"])) for lab, o in on if DR.tpor_ok(o, sp)]       # 階梯／慢斜坡 → 起點不準，不比
    add(nm["tpor"], f"typ {sp['tpor_ms']:g} ms", it, _dev_txt([v for _l, v in it], sp["tpor_ms"]),
        f"VIN 過 {nm['uvlo_r']} typ {sp['uvlo_r'][1]:g} V → VBUS 到 VIN 的 10 %；" + src["tpor"], nd=2, unit="ms")
    it = [(lab, float(o["dvdt_ms"])) for lab, o in on if o.get("dvdt_ms") is not None and o.get("vin_settled")]
    add(nm["dvdt"], f"typ {sp['dvdt_ms']:g} ms", it, _dev_txt([v for _l, v in it], sp["dvdt_ms"]),
        "VBUS 10 → 90 %（VBUS 開始上升時 VIN 已到位才算）；" + src["dvdt"], nd=2, unit="ms")
    tables, kp = [], []
    if rows:
        ok = sum(str(r[3]).startswith("✓") for r in rows)
        bad = sum("⚠" in str(r[3]) for r in rows)
        typ = sum(str(r[3]).startswith("Δ") for r in rows)
        tables.append((f"{nm['ic']} 實測／spec 對比（{nm['dut']}；spec = designspec 設計值，超出 → WARN）", SPEC_HEAD, rows, {"wrap": {1, 2, 3, 4}}))
        kp.append(("", f"{nm['ic']} spec 對比", "、".join(x for x in ((f"{ok} 項在 spec 內" if ok else ""),
                                                                      (f"{bad} 項有超出" if bad else ""),
                                                                      (f"{typ} 項 DS 只給 typ（列偏差）" if typ else "")) if x)
                   + f"（見 {nm['ic']} 實測／spec 對比表）"))
    bo = brownout_case_table(caps, sp)
    if bo:
        tables.append(bo[0])
        if bo[1]:
            kp.append(("", (sp.get("recover") or DR.RECOVER["PJ2"])["kp"], bo[1]))
    bv = brownout_vstr_table(caps, sp)                                   # 0.171 VSTR 放電最低值、回復時間
    if bv:
        tables.append(bv)
    return tables, kp


def _vstr_rows(P, sp, add, rows):
    """0.171（12-18 輔 C4 改量 VSTR；使用者：「然後評估VSTR 在各項目能比對哪些參考資訊」）→ PLP 實測／spec 對比表的 VSTR 列：
    斷電前 VSTR vs 設計範圍（±1 % R 最差組合）、PLP 放完時 VSTR（只記錄）、儲能電容估算（N6705 負載 × PLP 撐住時間 ÷ VSTR 實測
    頭尾能量差）vs C_STR 設計（−20 % 容差）、冷開機 VIN → VSTR 到 STRPG ↑ 的時間 vs 設計估算 t_chg"""
    from . import designref as DR
    if not sp.get("vstr"):
        return
    src = sp.get("src") or {}
    it = [(lab, float((p.get("pre") or {})["vstr"])) for lab, p in P if (p.get("pre") or {}).get("vstr") is not None]
    c = _cmp_txt([DR.in_spec(v, sp["vstr"]) for _l, v in it])
    pg_r = (sp.get("strpg") or (None, None))[1]
    low = [v for _l, v in it if pg_r and v < pg_r]
    if low:                                                     # 同 Autotest_tool plpflows：斷電前 STR < STRPG ↑ = 儲能沒充滿
        c += f"；⚠ {len(low)} 次低於 STRPG ↑ {pg_r:.2f} V（儲能沒充滿就斷電）"
    add("VSTR（斷電前，PLP 儲能電壓）", _tri_txt(sp["vstr"], 2), it, c,
        "VIN 開始掉之前 10 ms 的 VSTR 中位數（輔 C4）；" + src.get("vstr", "")
        + (f"；要高於 STRPG ↑ {pg_r:.2f} V 才算充滿" if pg_r else ""), nd=2)
    dn = [(lab, p) for lab, p in P if (p.get("pg_fall") or {}).get("plp_end") == "down"
          and (p.get("pg_fall") or {}).get("vstr_end") is not None]
    add("VSTR（PLP 放完那一刻）", "—（只記錄：Buck 撐不住 VBUS 時剩下的 VSTR）",
        [(lab, float(p["pg_fall"]["vstr_end"])) for lab, p in dn], "—",
        "BUSPG ↓ 之後 VBUS 掉出穩壓那一刻的 VSTR", nd=2)
    c_uf, kc = float(sp.get("c_uf") or 0.0), float(sp.get("kc") or 0.8)
    ce = []
    for lab, p in dn:
        pr, f = p.get("pre") or {}, p["pg_fall"]
        x = DR.c_est_uf(pr.get("p_w"), f.get("plp_ms"), pr.get("vstr"), f.get("vstr_end"), sp.get("eff", 88.0))
        if x:
            ce.append((lab, x))
    if c_uf:
        spec = (f"≥ {c_uf * kc:.0f} µF（C_STR {c_uf:g} µF、−{(1 - kc) * 100:.0f} %"
                + (f"；{sp['c_note']}" if sp.get("c_note") else "") + "）")
        how = ("C = 2·P·t ／（η·(VSTR 斷電前² − VSTR 放完²)）：P = N6705 VIN 讀回負載、t = PLP 撐住時間、η 88 %"
               "（同 Autotest_tool plpflows C_est 算法，VSTR 用實測頭尾）")
        if ce:
            add("儲能電容估算 C_est", spec, ce,
                _cmp_txt(["in" if v >= c_uf * kc else "low" for _l, v in ce],
                         {"in": "✓ 不小於設計 −20 %", "low": "⚠ 小於設計 −20 %（電容不足或負載估太大）"}), how, nd=0, unit="µF")
        elif dn:                                                    # 有 PLP 放完的波形、沒有負載 → 寫原因，不亂算
            why = next(((p.get("pre") or {}).get("p_why") for _l, p in dn if (p.get("pre") or {}).get("p_why")), "沒有負載功率")
            rows.append([f"儲能電容估算 C_est（{why}）", spec, "—", "—（沒有負載功率，不算）", how])
    it = [(lab, float(p["on"]["chg_ms"])) for lab, p in P if (p.get("on") or {}).get("chg_ms") is not None]
    if sp.get("t_chg_ms") and sp.get("strpg"):
        add(f"VSTR 充到 STRPG ↑（{sp['strpg'][1]:.2f} V）", f"估算 {sp['t_chg_ms']:.0f} ms", it,
            _dev_txt([v for _l, v in it], float(sp["t_chg_ms"])).replace("DS 只給 typ", "設計只有估算"),
            f"冷開機 VIN 過 {sp['uvlo_r'][1]:g} V → VSTR 到 STRPG ↑；" + src.get("t_chg", ""), nd=0, unit="ms")


BO_VSTR_HEAD = ["Case", "VSTR 斷電前", "放電最低值（實測）", "設計預期最低（typ／worst）", "回復時間（實測）", "回復（設計估算）",
                "對比（參考，不判）"]


def brownout_vstr_table(caps, sp):
    """0.171（12-18 使用者：「Test ID 12 Brown-out 加 VSTR 放電最低值、VSTR 回復時間（design spec 有這兩項，之前沒接 VSTR 量不到）」）
    → 每個 case 一列：VSTR 斷電前、放電最低值（實測）vs 設計預期（N6705 負載 × PLP 供電時間 → ½·C·(V1² − V2²)·η = P·t，
    C = C_STR typ／× 0.8 worst）、回復時間（VIN 回到 90 % → VSTR 回到斷電前 − max(0.2 V, 2 %)）vs 設計估算（Boost I_chg 0.5 A
    把 C_STR 從最低充回斷電前）。Test ID 11／12 有 VSTR 的才有；→ table 或 None"""
    from . import designref as DR
    jss = [js for js in caps if ((js.get("brownout") or {}).get("vstr") or {}).get("base") is not None
           and str(_cap_ch(js).get("test_id") or "") in ("11", "12")]
    if not jss or not sp:
        return None
    c_uf, kc, eff, i_chg = (float(sp.get("c_uf") or 0.0), float(sp.get("kc") or 0.8), float(sp.get("eff") or 88.0),
                            float(sp.get("i_chg") or 0.5))
    by = {}
    for js in jss:
        ch = _cap_ch(js)
        by.setdefault(f"Case {ch.get('case', '')} {ch.get('case_label') or ''}".strip(), []).append(js)
    rows = []
    fmt = lambda xs, nd, u: "—" if not xs else (_vals_txt([("", x) for x in xs], nd, u))   # noqa: E731
    for lab, its in by.items():
        base, mn, exp_t, exp_w, rec, rec_d, cmp_, ichg = [], [], [], [], [], [], [], []
        for js in its:
            vs = js["brownout"]["vstr"]
            base.append(float(vs["base"]))
            mn.append(float(vs["min"]))
            pre = (js.get("plp") or {}).get("pre") or {}
            f = (js.get("plp") or {}).get("pg_fall") or {}
            fell = bool(((js.get("brownout") or {}).get("buspg") or {}).get("fell"))
            t_sup = f.get("plp_ms") if f.get("plp_end") == "up" else None
            ty = wo = None
            if fell and t_sup is not None and c_uf:
                ty = DR.vstr_after(vs["base"], pre.get("p_w"), t_sup, c_uf, eff)
                wo = DR.vstr_after(vs["base"], pre.get("p_w"), t_sup, c_uf * kc, eff)
            if ty is not None and wo is not None:
                exp_t.append(ty)
                exp_w.append(wo)
                cmp_.append("✓ 不低於設計 worst" if vs["min"] >= wo - 0.05 else "⚠ 比設計 worst 低（電容不足或負載變大）")
            elif not fell:
                cmp_.append("✓ PLP 沒接手、VSTR 沒放電" if not vs.get("moved") else "⚠ PLP 沒接手 VSTR 卻掉了")
            elif f.get("plp_end") == "down":
                cmp_.append("PLP 放完（VSTR 放到底，不比最低值）")
            elif f.get("plp_end") == "end":
                cmp_.append("—（畫面結束還在 PLP，量不到供電時間，不算設計預期）")
            else:
                cmp_.append("—（" + (pre.get("p_why") or "沒有負載功率或 PLP 供電時間") + "，不算設計預期）")
            if vs.get("rec_ms") is not None:
                rec.append(float(vs["rec_ms"]))
                d = DR.recharge_ms(c_uf, vs["min"], vs["base"], i_chg) if c_uf else None
                if d is not None:
                    rec_d.append(d)
                if vs.get("chg_vpms") and c_uf:                  # 回充平均電流 = C_STR × dV/dt（可回填 Autotest_tool I_chg 估算）
                    ichg.append(c_uf * 1e-6 * float(vs["chg_vpms"]) * 1e3)
            elif vs.get("moved"):
                cmp_.append(vs.get("rec_note") or "畫面內沒回復")
        cnt = lambda xs: "；".join(f"{x}" + (f" ×{xs.count(x)}" if xs.count(x) > 1 else "") for x in dict.fromkeys(xs))  # noqa: E731
        rows.append([lab, fmt(base, 2, "V"), fmt(mn, 2, "V"),
                     ("—" if not exp_t else f"{fmt(exp_t, 2, '')}／{fmt(exp_w, 2, 'V')}".replace(" ／", "／")),
                     fmt(rec, 1, "ms") + (f"（回充平均 ≈ {fmt(ichg, 2, 'A')} = C_STR × dV/dt）" if ichg else ""),
                     ("—" if not rec_d else fmt(rec_d, 1, "ms") + f"（I_chg {i_chg:g} A 估算）"), cnt(cmp_) or "—"])
    if not rows:
        return None
    nm = (sp.get("names") or DR.SPEC_NAMES["PJ2"])
    return (f"Brownout VSTR：放電最低值／回復時間 實測 vs 設計（{nm['ic']}，C_STR {c_uf:g} µF；設計值只當參考）", BO_VSTR_HEAD, rows,
            {"wrap": {3, 5, 6}})


def _bo_case_def(case, vin, cyc=1, label=""):
    """Test ID 12 case → (dip V, 停留 s, cycle 次數)；case 1–4 = vinsv.ID12_PATTERNS（50 %），5–10 = arbtpl.id12_extra(vin)。
    0.177：case 5–10 的 dip／停留從 designspec 算 → 舊資料重出報告時，先照當時 case 名稱（「Dip 2.5V 100ms（…V）」）"""
    from . import arbtpl as T
    m = re.search(r"([\d.]+)V ([\d.]+)ms(?:（([\d.]+) V）)?", str(label or "")) if int(case) >= 5 else None
    if m:
        return float(m.group(3) or m.group(1)), float(m.group(2)) / 1e3, 1
    try:
        pats = {no: (hold, c) for no, _nm, hold, c in T._SV().ID12_PATTERNS}
    except Exception:  # noqa: BLE001
        pats = {1: (0.003, False), 2: (3.0, False), 3: (0.003, True), 4: (3.0, True)}
    if case in pats:
        hold, c = pats[case]
        return 0.5 * vin, float(hold), (int(cyc) if c else 1)
    for no, _nm, lo, hold, _why in T.id12_extra(vin):                  # 0.117：dip 依 DUT 規格（M.2 PJ2／U.2 EQ1）
        if no == case:
            return float(lo), float(hold), 1
    return None


def brownout_case_table(caps, sp):
    """Test ID 12 每個 case：PLP IC spec 預期（dip 準位 vs VBUS_DET → 接手；dip 時間 vs 設計撐住 → VIN 回來怎麼接回：
    PJ2 MP5519 QPOR 00／01、EQ1 SGM41664 SYS[5] 1／0，會不會 reset）vs 實測（BUSPG、PLP 放完／VIN 接回、主 RSTn 有沒有觸發）
    → (table, 判讀文字)；不是 Test ID 12 → None"""
    from . import designref as DR
    jss = [js for js in caps if js.get("brownout") and str(_cap_ch(js).get("test_id") or "") == "12"]
    if not jss:
        return None
    rc = sp.get("recover") or DR.RECOVER["PJ2"]
    ic = (sp.get("names") or DR.SPEC_NAMES["PJ2"])["ic"]
    vin = _run_vin(caps) or 3.3
    det = sp["det"]
    by = {}
    for js in jss:
        ch = _cap_ch(js)
        by.setdefault((ch.get("case"), str(ch.get("case_label") or "")), []).append(js)
    rows, q00, q01 = [], 0, 0
    for (case, lab), its in by.items():
        try:
            cyc = int(float(str(_cap_ch(its[0]).get("cyc") or 1)))
        except ValueError:
            cyc = 1
        d = _bo_case_def(int(case), vin, cyc, lab) if case not in (None, "") else None
        if d is None:
            continue
        lv, hold, ncy = d
        take = "不接手" if lv > det[2] else ("臨界" if lv >= det[0] else "接手")
        pw = [((js.get("plp") or {}).get("pre") or {}).get("p_w") for js in its]
        pw = [x for x in pw if x]
        h = sp["hold"](sorted(pw)[len(pw) // 2]) if pw else None
        if take == "不接手":
            exp, rst = f"{lv:.2f} V > VBUS_DET max {det[2]:.3f} V → PLP 不接手（BUSPG 一直 H）、不 reset", "no"
        else:
            e1 = (f"{lv:.2f} V < VBUS_DET min {det[0]:.3f} V → PLP 接手（BUSPG ↓）" if take == "接手" else
                  f"{lv:.2f} V 在 VBUS_DET {det[0]:.3f}–{det[2]:.3f} V 內 → 臨界（接不接手看個體）")
            ms = hold * 1e3
            if h and ms >= h[0]:
                rst, e2 = "yes", f"{ms:g} ms ≥ 設計撐住 typ {h[0]:.0f} ms → PLP 放完 reset（{rc['both']} 都會）"
            elif h and ms < h[1]:
                rst, e2 = "qpor", f"{ms:g} ms < 設計撐住 worst {h[1]:.0f} ms → VIN 先回來：{rc['exp']}"
            elif h:
                rst, e2 = "edge", f"{ms:g} ms 接近設計撐住 {h[1]:.0f}–{h[0]:.0f} ms → 臨界"
            else:
                rst, e2 = "qpor", "撐住時間沒有負載電流可算 → " + rc["noload"]
            exp = e1 + "；" + e2
        meas, cmps = [], []
        for js in its:
            b = js.get("brownout") or {}
            if not b.get("dip"):
                meas.append("輔畫面內沒有 dip")
                continue
            fell = bool((b.get("buspg") or {}).get("fell"))
            reset = bool(b.get("reset"))
            f = ((js.get("plp") or {}).get("pg_fall") or {})
            end = {"down": f"PLP 放完 {f.get('plp_ms') or 0:.0f} ms", "up": f"VIN 接回 {f.get('plp_ms') or 0:.0f} ms",
                   "end": "畫面結束還在 PLP"}.get(f.get("plp_end"), "")
            vb = b.get("vbus") or {}
            # 0.134（12-15「Brown out 要量 vin 返回時，VBus 掉電後反彈回來 3.3v 斜率」）
            slope = (f"{_WC().rise_label(vb)} {vb['rise_vpms']:.3g} V/ms（{vb.get('rise_from', 0):.2f}→{vb.get('end', 0):.2f} V，"
                     f"10–90 % {vb.get('rise_t1090_ms', 0):.3g} ms）") if vb.get("rise_vpms") is not None else ""
            meas.append("、".join(x for x in (("BUSPG ↓" if fell else "BUSPG 一直 H"), end if fell else "",
                                               "DUT reset" if reset else "沒 reset", slope) if x))
            c1 = ("✓ 沒接手" if not fell else "⚠ VBUS_DET 以上就接手") if take == "不接手" else \
                 ("✓ 接手" if fell else "⚠ 低於 VBUS_DET 沒接手") if take == "接手" else ("接手" if fell else "沒接手") + "（臨界）"
            if not fell:
                c2 = "⚠ 沒接手卻 reset" if reset else "✓ 沒 reset"
            elif rst == "yes":
                c2 = "✓ reset" if reset else "⚠ 超過撐住時間卻沒 reset"
            elif rst == "qpor":
                c2 = "符合 " + (rc["c_reset"] if reset else rc["c_noreset"])
                q01 += reset
                q00 += not reset
            else:
                c2 = "reset" if reset else "沒 reset"
            cmps.append(f"{c1}；{c2}")
        cnt = lambda xs: "；".join(f"{x}" + (f" ×{xs.count(x)}" if xs.count(x) > 1 else "") for x in dict.fromkeys(xs))  # noqa: E731
        dip = f"{lv:.2f} V × {hold * 1e3:g} ms" + (f" × {ncy} cycle" if ncy > 1 else "")
        rows.append([f"Case {case} {lab}".strip(), dip, exp, cnt(meas) or "—", cnt(cmps) or "—"])
    if not rows:
        return None
    q = ""
    if q00 or q01:
        q = (f"VIN 在撐住時間內回來的 dip：reset {q01} 次 → 符合 {rc['q_reset']}" if q01 and not q00 else
             f"VIN 在撐住時間內回來的 dip：沒 reset {q00} 次 → 符合 {rc['q_noreset']}" if q00 and not q01 else
             f"VIN 在撐住時間內回來的 dip：reset {q01} 次、沒 reset {q00} 次（{rc['mixed']}，看各 case）")
    return (f"Brownout 各 case：{ic} spec 預期 vs 實測（{rc['title']}）", BO_HEAD, rows,
            {"wrap": {2, 3, 4}}), q


def _step_of(ch):
    """Test ID 5 case 的階梯步階 V：Case 3 半掉電看標籤「20 mV／階」；Falling／Rising 用標籤的電壓與階數；都沒有 → 參數 step"""
    lab = str(ch.get("case_label") or "")
    m = re.search(r"([\d.]+)\s*mV／階", lab)
    if m:
        return float(m.group(1)) / 1000.0
    m = re.search(r"([\d.]+)\s*→\s*([\d.]+)\s*V（(\d+)\s*階）", lab)
    if m and int(m.group(3)) > 0:
        return abs(float(m.group(1)) - float(m.group(2))) / int(m.group(3))
    try:
        return abs(float(str(ch.get("step") or "").split("/")[0]))
    except ValueError:
        return 0.0


def reset_trip_table(caps, sp=None):
    """Test ID 5（trips：BUSPG／RSTn 拉 low／拉 high 那一刻的 VIN）→ Reset 觸發 實測／spec 對比表（每個 case 分開）。
    階梯量到的是「讓它翻過去的那一階」：拉 low 真正門檻在 [v, v + 步階)、拉 high 在 (v − 步階, v]、遲滯在 (h − 2 步階, h]，
    跟 spec 範圍有重疊就算在 spec 內。
    RSTn：Reset IC 看 VBUS（0.117 EQ1 R3150；0.119 PJ2 也一樣，RT5147 AVIN 接 VBUS）→ 用轉態那一刻的 VBUS（fall_vbus／rise_vbus）
    比拉 low／拉 high 門檻，當時的 VIN 一起列在實測欄（只記錄）；EQ1 拉 high 要等 release delay → 另列 VBUS 過 +VDET typ
    到 RSTn ↑ 的時間（rise_delay_ms）。這個 case 沒有 VBUS（0.116 以前的資料、VBUS 沒接）→ 退回用 VIN：
    RSTn 拉 low 前 BUSPG 先拉低（PLP 接手撐住 VBUS）→ 要等 PLP 放完才 reset，量到的 VIN 不是門檻 → 只看有沒有 ≤ UVLO max。
    → (table, key_point) 或 None"""
    from . import designref as DR
    from . import wavecheck as WC
    jss = [js for js in caps if js.get("trips")]
    if not jss:
        return None
    sp = sp or DR.plp_spec(_run_vin(caps))
    if not sp:
        return None
    src = sp["src"]
    nm = sp.get("names") or DR.SPEC_NAMES["PJ2"]
    on_vbus = sp.get("rst_node") == "VBUS"
    eq1 = sp.get("dut") == "EQ1" or nm.get("ic") == "SGM41664"
    # (列名, 訊號, 鍵, spec 鍵, 比法, spec 名稱, 有這一列就不列（VBUS 列有值時，VIN 備援列不列）)
    items = [("BUSPG 拉 low", "BUSPG", "fall_v", "det", "fall", nm["det"], None),
             ("BUSPG 拉 high", "BUSPG", "rise_v", "rel", "rise", nm["rel"], None),
             ("BUSPG 遲滯", "BUSPG", "hyst_v", "hyst", "hyst", "release − VBUS_DET", None)]
    if on_vbus:
        items += [("RSTn 拉 low（VBUS）", "RSTn", "fall_vbus", "rst_fall", "vfall", nm["rst_fall"], None),
                  ("RSTn 拉 high（VBUS）", "RSTn", "rise_vbus", "rst_rise", "vrise", nm["rst_rise"], None),
                  ("RSTn 拉 low", "RSTn", "fall_v", "rst_fall", "fall", nm["rst_fall"], "RSTn 拉 low（VBUS）"),
                  ("RSTn 拉 high", "RSTn", "rise_v", "rst_rise", "rise", nm["rst_rise"], "RSTn 拉 high（VBUS）")]
    else:
        items += [("RSTn 拉 low", "RSTn", "fall_v", "rst_fall", "fall", nm["rst_fall"], None),
                  ("RSTn 拉 high", "RSTn", "rise_v", "rst_rise", "rise", nm["rst_rise"], None)]
    vin_ = f"VIN = N6705 直接供給 {sp.get('ff', 'M.2')} 的輸入（輔 C1，不經主機板）"
    how = {"det": f"BUSPG 拉 low 那一刻的 {vin_}；" + ("SGM41664 BLKFET 導通時 VBUS ≈ VIN；" if eq1 else
                                                     "MP5519 e-fuse 導通時 VBUS ≈ VIN − 20 mΩ 壓降；") + src["det"],
           "rel": f"BUSPG 拉 high 那一刻的 {vin_}；" + src["rel"],
           "hyst": "拉 high − 拉 low；spec = release min − DET max ～ release max − DET min",
           "rst_fall": f"RSTn（主 C8）拉 low 那一刻的 {vin_}；" + src["rst_fall"],
           "rst_rise": f"RSTn（主 C8）拉 high 那一刻的 {vin_}；" + src["rst_rise"]}
    how_vin = dict(how)                                  # VBUS 備援：這個 case 沒有 VBUS 波形 → 用 VIN
    if on_vbus:
        ic, rs = nm.get("rst_ic") or "Reset IC", nm.get("rst_rise_s") or "拉 high 門檻"
        sep = "" if ic.endswith("）") else " "
        how["rst_fall"] = (f"RSTn（主 C8）拉 low 那一刻的 VBUS（輔 C2，前後 5 µs 中位數）；{ic}{sep}看的是 VBUS：PLP 接手時 VIN 已經掉了、"
                           "VBUS 還撐著，VIN 不是門檻（當時 VIN 一起列在實測欄，只記錄）；" + src["rst_fall"])
        if sp.get("rst_delay_ms"):
            how["rst_rise"] = (f"RSTn（主 C8）拉 high 那一刻的 VBUS；{ic} 過 {rs} 後要等 release delay（設計 "
                               f"{sp.get('rst_delay_ms') or 0:g} ms）才拉高 → 另量 VBUS 過 {rs} typ {sp['rst_rise'][1]:g} V 到 RSTn ↑ 的時間；"
                               + src.get("rst_rel", src["rst_rise"]))
            how["rst_fall"] += (f"；另量 reset delay：VBUS 過 {nm.get('rst_fall_s') or '門檻'} typ {sp['rst_fall'][1]:g} V 到 RSTn ↓ 的時間"
                                f"（{src.get('rst_det', '')}）")
        else:                                              # PJ2；12-11「PJ2 reset 輸出不確定有無 release/reset delay」
            how["rst_rise"] = (f"RSTn（主 C8）拉 high 那一刻的 VBUS；{ic}：VBUS 過 {rs} 才開始上電，上電完（CORE POK）"
                               "再等 nRESET delay 才拉高 → 那一刻 VBUS 會比門檻高，只看有沒有過 min；"
                               f"另量 release delay：VBUS 過 {rs} typ {sp['rst_rise'][1]:g} V 到 RSTn ↑ 的時間"
                               f"（{sp.get('rst_rel_note') or '只記錄'}；VIN 階梯時含等下一階的時間）；" + src["rst_rise"])
            how["rst_fall"] += (f"；另量 reset delay：VBUS 過 {nm.get('rst_fall_s') or '門檻'} typ {sp['rst_fall'][1]:g} V 到 RSTn ↓ 的時間"
                                f"（{sp.get('rst_det_note') or '只記錄'}）")
        for k in ("rst_fall", "rst_rise"):
            how_vin[k] = how_vin[k].replace("；", "；這幾輪沒有 VBUS 波形（0.116 以前的資料或 VBUS 沒接），退回用 VIN；", 1)
    try:                                                 # 0.140：RSTn 轉態 = 低於 VIL／高於 VIH（PJ2、EQ1 各自的設計）
        io = DR.rstn_io(sp.get("dut") or DR.dc_dut(_run_vin(caps)))
        for h in (how, how_vin):
            h["rst_fall"] = h["rst_fall"].replace("拉 low 那一刻", f"拉 low（低於 VIL {io['vil']:.2f} V）那一刻", 1)
            h["rst_rise"] = h["rst_rise"].replace("拉 high 那一刻", f"拉 high（高於 VIH {io['vih']:.2f} V）那一刻", 1)
    except Exception:  # noqa: BLE001
        pass
    by = {}
    for js in jss:
        ch = _cap_ch(js)
        by.setdefault((ch.get("case"), str(ch.get("case_label") or "")), []).append(js)
    rows, bad, ok, any_vbus = [], 0, 0, False
    for (case, lab), its in by.items():
        step = _step_of(_cap_ch(its[0]))
        cname = " ".join(x for x in ((f"Case {case}" if case not in (None, "") else ""), lab) if x)
        done = set()
        for name, sig, key, sk, kind, sname, alt in items:
            if alt and alt in done:
                continue
            vals, ivs, judges, plp_first, dly, vins, fdly = [], [], [], False, [], [], []
            for js in its:
                tr = js.get("trips") or {}
                x = tr.get(sig) or {}
                if x.get(key) is None:
                    continue
                v = float(x[key])
                vals.append(v)
                if kind in ("vfall", "vrise"):                   # VBUS 連續變化，量的就是轉態那一刻；當時 VIN 只記錄
                    vk = "fall_v" if kind == "vfall" else "rise_v"
                    if x.get(vk) is not None:
                        vins.append(float(x[vk]))
                if kind == "vfall":
                    ivs.append((v, v))
                    judges.append(DR.in_spec(v, sp[sk]))
                    if x.get("fall_delay_ms") is not None:               # 0.119 EQ1：reset（detect）delay
                        fdly.append(float(x["fall_delay_ms"]))
                    continue
                if kind == "vrise":
                    ivs.append((v, v))
                    judges.append("in" if v >= sp[sk][0] else "low")
                    if x.get("rise_delay_ms") is not None:
                        dly.append(float(x["rise_delay_ms"]))
                    continue
                iv = {"fall": (v, v + step), "rise": (v - step, v), "hyst": (v - 2 * step, v)}[kind]
                ivs.append(iv)
                pf = (tr.get("BUSPG") or {}).get("fall_ms")
                one = (sig == "RSTn" and kind == "fall" and pf is not None and x.get("fall_ms") is not None
                       and float(pf) < float(x["fall_ms"]))
                plp_first = plp_first or one
                if one:
                    judges.append("in" if v <= sp[sk][2] else "high")
                else:
                    judges.append(DR.in_spec(iv, sp[sk]))
            if not vals:
                continue
            done.add(name)
            spec = f"{sname} {_tri_txt(sp[sk])}"
            if plp_first:
                spec = f"≤ {sp[sk][2]:.3f} V（{sname} {_tri_txt(sp[sk])}；PLP 先接手，要等 PLP 放完才 reset）"
            words = None
            if plp_first:
                words = {"in": "✓ ≤ UVLO max（PLP 放完才 reset）", "high": "⚠ VIN 還在 UVLO 以上就 reset"}
            elif kind == "vrise":
                rs = nm.get("rst_rise_s") or "門檻"
                if sp.get("rst_delay_ms"):
                    spec += f"；release delay 設計 {sp.get('rst_delay_ms') or 0:g} ms"
                    words = {"in": f"✓ VBUS 已過 {rs} min（release delay 後才拉高）", "low": f"⚠ VBUS 還沒到 {rs} 就放開"}
                else:
                    words = {"in": f"✓ VBUS 已過 {rs} min（上電完 nRESET delay 後才拉高）", "low": f"⚠ VBUS 還沒到 {rs} 就放開"}
            c = _cmp_txt(judges, words)
            steps = [float(((js.get("trips") or {}).get("RSTn") or {}).get("rise_step_ms")) for js in its
                     if ((js.get("trips") or {}).get("RSTn") or {}).get("rise_step_ms") is not None] if kind == "vrise" else []
            if steps and not sp.get("rst_delay_ms"):                 # PJ2 階梯：最後一階 → RSTn ↑（只記錄）
                c += f"；release delay：VBUS 最後一階 → RSTn ↑ {'、'.join(f'{d:.3g}' for d in steps)} ms" \
                     f"（{sp.get('rst_rel_note') or '只記錄'}）"
            elif dly and not sp.get("rst_delay_ms"):                 # PJ2：不確定有沒有 release delay → 只記錄
                c += f"；release delay：VBUS 過 {sp[sk][1]:g} V → RSTn ↑ {'、'.join(f'{d:.3g}' for d in dly)} ms" \
                     f"（{sp.get('rst_rel_note') or '只記錄'}；VIN 階梯時含等下一階的時間）"
            if dly and sp.get("rst_delay_ms"):                       # EQ1 release delay（12-11：那段也要標記時間）
                lim = sp.get("rst_delay_lim") or (None, None, None)
                c += f"；release delay：VBUS 過 {sp[sk][1]:g} V → RSTn ↑ {'、'.join(f'{d:.1f}' for d in dly)} ms（設計 " \
                     f"{float(sp['rst_delay_ms']):g} ms"
                if lim[0] is not None and lim[2] is not None:
                    c += f"，{lim[0]:g}–{lim[2]:g} ms " + ("內 ✓" if all(lim[0] <= d <= lim[2] for d in dly) else "外 ⚠")
                c += "）"
            if sig == "RSTn" and kind in ("vfall", "vrise", "fall", "rise"):   # 12-11「Reset rise/fall time 也要標記」
                ek = "fall" if kind in ("vfall", "fall") else "rise"
                eds = [((js.get("trips") or {}).get("RSTn") or {}).get(f"{ek}_edge") for js in its]
                eds = [x for x in eds if x]
                if eds:
                    c += "；RSTn " + "、".join(WC.edge_txt(x, ek) for x in eds)
            if fdly:                                                 # reset（detect）delay：EQ1 CR 沒上件；PJ2 不確定
                note = sp.get("rst_det_note") or DR.EQ1_RST_DET_NOTE
                c += f"；reset delay：VBUS 過 {sp[sk][1]:g} V → RSTn ↓ {'、'.join(WC.delay_txt(d) for d in fdly)}" \
                     f"（{note}" + ("" if "只記錄" in note else "，只記錄") + "）"
            bad += "⚠" in c
            ok += c.startswith("✓")
            on_v = kind in ("vfall", "vrise")
            any_vbus = any_vbus or on_v
            lo, hi = min(a for a, _b in ivs), max(b for _a, b in ivs)
            rng = (f"{lo:.3f}–{hi:.3f} V" + (f"（步階 {step * 1e3:g} mV）" if step else "")) if not on_v \
                else "—（VBUS 連續變化，量轉態那一刻）"
            got = "、".join(f"{v:.3f}" for v in vals) + (" V（VBUS）" if on_v else " V")
            if on_v and vins:
                got += "；當時 VIN " + "、".join(f"{v:.3f}" for v in vins) + " V"
            rows.append([name, cname, spec, got, rng, c, (how_vin if alt else how)[sk]])
    if not rows:
        return None
    kp = ("", "Reset 觸發 spec 對比", f"{ok} 項在 spec 內" + (f"、{bad} 項有超出（見 Reset 觸發 實測／spec 對比表）" if bad else ""))
    return (f"Reset 觸發 實測／spec 對比（{nm['rst_title']}；spec = designspec 設計值，超出 → WARN）", RESET_HEAD_VBUS if any_vbus else RESET_HEAD,
            rows, {"wrap": {2, 3, 4, 5, 6}}), kp


RSTN_HEAD = ["項目", "Case", "Design spec", "實測（每輪）", "對比（⚠ = 超出設計，只記錄不判 FAIL）", "量法／出處"]


def rstn_table(caps):
    """0.140（12-16 使用者：「測試RSTn 時,VIH/VIL 也要報告說明」「VBUS-RSTn release/reset delay time 如果有也要量測並記錄」
    「PJ2/EQ1 各自對比designspec」「有關 RSTn 新數據都要加入 Test ID 5 報告內」）：
    各次 info.json 的 rstn（capture._rstn_check）→ RSTn VIH／VIL、H／L 準位、release／reset delay、rise／fall time
    實測／design spec 對比表（每個 case 分開；M.2 對 PJ2、U.2 對 EQ1，各自的 Reset 來源與設計）。
    Test ID 5（Reset 測試）一定有；其他 Test ID 有 RSTn 波形也列。→ (table, key_point) 或 None"""
    from . import designref as DR
    from . import wavecheck as WC
    jss = [js for js in caps if js.get("rstn")]
    if not jss:
        return None
    dut = next((js["rstn"].get("dut") for js in jss if js["rstn"].get("dut")), None) or DR.dc_dut(_run_vin(caps))
    io = DR.rstn_io(dut)
    vih, vil, vol = io["vih"], io["vil"], io.get("vol_max")
    tag = "JESD8-7 工具預設" if io["vih_src"] == DR.RSTN_STD else io["vih_src"]
    drv = (io.get("drv") or "Reset 來源").split("（")[0]
    sp = io.get("sp") or {}
    nm = sp.get("names") or {}
    how_lv = "主 C8 RSTn 50 µs 平滑後，> (VIH＋VIL)/2 的段落取中位數 = H、其餘 = L"
    how_t = (f"RSTn 低於 VIL {vil:.2f} V 算拉 low、高於 VIH {vih:.2f} V 算拉 high（遲滯，維持夠久才算）；時間相對觸發；"
             "rise time 10→90 %、fall time 90→10 %")
    by = {}
    for js in jss:
        ch = _cap_ch(js)
        by.setdefault((ch.get("case"), str(ch.get("case_label") or "")), []).append(js)
    rows, ok, bad = [], 0, 0
    # 第一列：VIH／VIL 與 Reset 來源說明（12-16「測試RSTn 時,VIH/VIL 也要報告說明」；PJ2、EQ1 各自的線路與設計）
    rows.append([f"RSTn 設計（{dut or '—'}）", "全部", DR.rstn_io_txt(io)
                 + (f"；release 設計：{io['rel_txt']}" if io.get("rel_txt") else "")
                 + (f"；reset 設計：{io['det_txt']}" if io.get("det_txt") else ""), "—", "—",
                 io.get("mon_src") or "dut_power JSON RSTn nom（上拉）"])

    def add(item, cname, spec, got, cmp_, how):
        nonlocal ok, bad
        rows.append([item, cname, spec, got, cmp_, how])
        bad += "⚠" in cmp_
        ok += cmp_.startswith("✓")
    ms_ = lambda vs, nd=2: "、".join(f"{v:.{nd}f}" for v in vs) + " ms"          # noqa: E731
    for (case, lab), its in by.items():
        cname = " ".join(x for x in ((f"Case {case}" if case not in (None, "") else ""), lab) if x) or "—"
        R = [js["rstn"] for js in its]
        hv = [float(r["h_v"]) for r in R if r.get("h_v") is not None]
        if hv:
            add("RSTn H 準位", cname, f"≥ VIH {vih:.2f} V（上拉 {io['vdd']:g} V；{tag}）",
                "、".join(f"{v:.3f}" for v in hv) + " V",
                _cmp_txt(["in" if v >= vih else "low" for v in hv], {"in": "✓ ≥ VIH", "low": "⚠ 低於 VIH（SoC 不保證看成 H）"}),
                how_lv)
        lv = [float(r["l_v"]) for r in R if r.get("l_v") is not None]
        if lv:
            spec = f"≤ VIL {vil:.2f} V（{tag}）" + (f"；{drv} VOL ≤ {vol:g} V" if vol is not None else "")
            js_ = ["high" if v > vil else ("vol" if vol is not None and v > vol else "in") for v in lv]
            add("RSTn L 準位", cname, spec, "、".join(f"{v:.3f}" for v in lv) + " V",
                _cmp_txt(js_, {"in": "✓ ≤ VIL" + ("、≤ VOL" if vol is not None else ""), "high": "⚠ 高於 VIL（SoC 不保證看成 L）",
                               "vol": f"⚠ 高於 {drv} VOL max"}),
                how_lv)
        for k, arrow, word in (("rise", "↑", "拉 high"), ("fall", "↓", "拉 low")):
            ts = [float(r[f"{k}_ms"]) for r in R if r.get(f"{k}_ms") is not None]
            if not ts:
                continue
            eds = [r.get(f"{k}_edge") for r in R if r.get(f"{k}_edge")]
            got = "、".join(f"{v:+.3f}" for v in ts) + " ms"
            if eds:
                got += "；" + "、".join(WC.edge_txt(e, k) for e in eds)
            add(f"RSTn {word}（{arrow}）", cname, (f"過 VIH {vih:.2f} V" if k == "rise" else f"低於 VIL {vil:.2f} V")
                + "；rise／fall time 設計沒給", got, "只記錄", how_t)
        pk = [float(r["pok_rst_ms"]) for r in R if r.get("pok_rst_ms") is not None]
        if pk and io.get("rel_from") == "CORE":
            d0 = float(io.get("rel_ms") or 0)
            dd = [v - d0 for v in pk]
            pm = lambda x: f"{x:+.2f}".replace("-", "−")                                     # noqa: E731
            add("release delay（CORE POK → RSTn ↑）", cname, f"{d0:g} ms（{io.get('rel_src')}）", ms_(pk),
                f"差 {pm(min(dd))}" + (f"～{pm(max(dd))}" if pm(min(dd)) != pm(max(dd)) else "") + " ms（DS 沒給誤差，只對照）",
                f"主 C1 CORE 到 RSTn ↑ 前 1 ms 準位的 {int(round(100 * float(io.get('pok_frac') or 0.9)))} %"
                f"（{io.get('pok_src')}）→ RSTn 邊 50 %；同一台示波器")
        sync_no = [r for r in R if r.get("sync") is False and (r.get("rise_ms") is not None or r.get("fall_ms") is not None)]
        rd = [float(r["rise_delay_ms"]) for r in R if r.get("rise_delay_ms") is not None]
        steps = [float(r["rise_step_ms"]) for r in R if r.get("rise_step_ms") is not None]
        if rd:
            lvl = next((r.get("rise_level") for r in R if r.get("rise_level") is not None), (sp.get("rst_rise") or (None,) * 3)[1])
            thr = f"{nm.get('rst_rise_s') or '拉 high 門檻'} typ {lvl:g} V" if lvl is not None else "拉 high 門檻 typ"
            if io.get("rel_from") == "VBUS":
                lim = io.get("rel_lim")
                spec = f"{float(io.get('rel_ms') or 0):g} ms" + (f"（{lim[0]:g}–{lim[2]:g} ms）" if lim else "") + "；R3150 tdelay = CD × 10⁷"
                c = _cmp_txt([DR.rel_judge(io, v) for v in rd], {"in": "✓ 在設計範圍內", "low": "⚠ 比設計短", "high": "⚠ 比設計長"})
            else:
                spec = f"設計不是從 VBUS 算（{io.get('vbus_rel_txt') or '只記錄'}）"
                c = "只記錄" + (f"；VIN 階梯：最後一階 → RSTn ↑ {ms_(steps, 1)}" if steps else "")
            add("release delay（VBUS → RSTn ↑）", cname, spec, "、".join(WC.delay_txt(v) for v in rd), c,
                f"Reset IC 看 {io.get('mon') or 'VBUS'}：輔 C2 VBUS 最後一次往上過 {thr} → 主 RSTn ↑ 邊 50 %"
                f"（R3150 tdelay 定義：輸出到 50 %）；兩台同步觸發才量；{io.get('mon_src') or ''}")
        fd = [float(r["fall_delay_ms"]) for r in R if r.get("fall_delay_ms") is not None]
        if fd:
            lvl = next((r.get("fall_level") for r in R if r.get("fall_level") is not None), (sp.get("rst_fall") or (None,) * 3)[1])
            thr = f"{nm.get('rst_fall_s') or '拉 low 門檻'} typ {lvl:g} V" if lvl is not None else "拉 low 門檻 typ"
            add("reset delay（VBUS → RSTn ↓）", cname, io.get("det_txt") or "設計沒給", "、".join(WC.delay_txt(v) for v in fd),
                "只記錄", f"Reset IC 看 {io.get('mon') or 'VBUS'}：輔 C2 VBUS 最後一次往下過 {thr} → 主 RSTn ↓ 邊 50 %"
                          "（允許兩台對齊誤差 3 個取樣／20 µs）；兩台同步觸發才量")
        if sync_no and not rd and not fd:
            add("release／reset delay（VBUS → RSTn）", cname, io.get("rel_txt") or "—", "—",
                f"沒量：{len(sync_no)} 輪主／輔沒同步觸發（時間不對齊）", "VBUS 在輔、RSTn 在主，兩台要同步觸發")
    if len(rows) <= 1:
        return None
    kp = ("", f"RSTn VIH／VIL（{dut or '—'}）", f"{ok} 項符合設計" + (f"、{bad} 項超出（見 RSTn 實測／design spec 表）" if bad else ""))
    title = (f"RSTn VIH／VIL 與 release／reset delay 實測／{dut or ''} design spec 對比"
             f"（VIH {vih:.2f}／VIL {vil:.2f} V：{tag}；設計值非正式規格，只對照）")
    return (title, RSTN_HEAD, rows, {"wrap": {2, 3, 4, 5}}), kp


RAIL_V_HEAD = ["rail", "來源", "Spec V（min／typ／max）", "實測 V（平均（最小～最大））", "對比（超出 → WARN）"]
RAIL_T_HEAD = ["rail", "開始 設計 ms", "開始 實測 ms（平均（最小～最大））", "開始 對比（超出 → WARN）",
               "soft-start 設計 ms", "soft-start 實測 ms", "soft-start 對比（超出 → WARN）"]


def _avg_txt(vs, nd=3, unit=""):
    """[值] → 「0.781（0.779～0.783）V，3 次」；只有一次 →「0.781 V」"""
    a = sum(vs) / len(vs)
    f = lambda x: f"{x:.{nd}f}"                                         # noqa: E731
    u = f" {unit}" if unit else ""
    if len(vs) == 1 or f(min(vs)) == f(max(vs)):
        return f"{f(a)}{u}" + (f"，{len(vs)} 次" if len(vs) > 1 else "")
    return f"{f(a)}（{f(min(vs))}～{f(max(vs))}）{u}，{len(vs)} 次"


def _signed_avg(vs, nd=2, unit=""):
    """[值] → 「+1.20 ms，2 次」／「−2.00（−2.10～−1.90）ms，3 次」（正負號；減號用 U+2212）"""
    a = sum(vs) / len(vs)
    f = lambda x: f"{x:+.{nd}f}".replace("-", "−")                     # noqa: E731
    u = f" {unit}" if unit else ""
    n = f"，{len(vs)} 次" if len(vs) > 1 else ""
    if len(vs) == 1 or f(min(vs)) == f(max(vs)):
        return f"{f(a)}{u}{n}"
    return f"{f(a)}（{f(min(vs))}～{f(max(vs))}）{u}{n}"


def _rail_volt_rows(P, volt, source):
    """穩態電壓表的列（PJ2／EQ1 共用）→ (rows, 在 spec 內個數, 有範圍的個數)"""
    from . import designref as DR
    rows, ok, n_v = [], 0, 0
    for n in DR.ORDER:
        if n in ("VIN", "RSTn"):
            continue
        typ, lo, hi = volt.get(n) or (None, None, None)
        vs = [float(p["rails"][n]["v"]) for p in P if ((p.get("rails") or {}).get(n) or {}).get("v") is not None]
        if not vs:
            continue
        if lo is not None and hi is not None:
            js = ["in" if lo <= v <= hi else ("high" if v > hi else "low") for v in vs]
            c = _cmp_txt(js)
            spec = f"{lo:.4f}／{typ:.4f}／{hi:.4f} V"
            n_v += 1
            ok += c.startswith("✓")
        else:
            c, spec = "—（設計沒給範圍）", (f"typ {typ:g} V" if typ is not None else "—")
        rows.append([n, source.get(n, ""), spec, _avg_txt(vs, 4, "V"), c])
    return rows, ok, n_v


def _ss_cell(sv, d_ss, single_word="設計只給一個值"):
    """soft-start 設計 (a, b) vs 實測 → (設計文字, 對比文字, 有沒有判)"""
    lo, hi = d_ss
    if hi > lo:
        return f"{lo:g}–{hi:g}", None, True
    return f"{lo:g}", _dev_txt(sv, lo).replace("DS 只給 typ", single_word), False


def _eq1_timing_rows(up, seq):
    """0.117 EQ1：上電順序（PG 串接，同組同時；以 CORE 開始為 0）＋ soft-start 範圍 → (rows, 順序對的, 有比的, ss 在範圍的, ss 有比的)"""
    from . import designref as DR
    groups = seq["groups"]
    gi = {n: k for k, g in enumerate(groups) for n in g}
    rows, ok_t, n_t, ok_s, n_s = [], 0, 0, 0, 0
    last = groups[-1] if groups else []
    for n in DR.ORDER:
        if n == "VIN":
            continue
        st = [float(r[n]["start_ms"]) for r in up if (r.get(n) or {}).get("start_ms") is not None]
        sv = [float(r[n]["ss_ms"]) for r in up if (r.get(n) or {}).get("ss_ms") is not None]
        if not st and not sv:
            continue
        k = gi.get(n)
        if n == "CORE" or k == 0:
            st_d, st_c = "0（基準）", "基準"
        elif n == "RSTn":
            st_d = f"最後一組 DC/DC 之後 ~{seq['rst_after_ms']:g} ms（設計圖標示）"
            gaps = []
            for r in up:
                x = (r.get(n) or {}).get("start_ms")
                ls = [r[m]["start_ms"] for m in last if (r.get(m) or {}).get("start_ms") is not None]
                if x is not None and ls:
                    gaps.append(float(x) - max(ls))
            st_c = (f"最後一組開始後 {_avg_txt(gaps, 2, 'ms')}（設計圖標示 ~{seq['rst_after_ms']:g} ms，只參考）"
                    if gaps else "—")
        elif k is None:
            st_d, st_c = "—（不在設計順序內）", "—"
        else:
            prev = groups[k - 1]
            st_d = f"{'／'.join(prev)} PG 後" + (f"（{len(groups[k])} 個同時）" if len(groups[k]) > 1 else "")
            js, gaps = [], []
            for r in up:
                x = (r.get(n) or {}).get("start_ms")
                ps = [r[m]["start_ms"] for m in prev if (r.get(m) or {}).get("start_ms") is not None]
                if x is None or not ps:
                    continue
                g = float(x) - max(ps)
                gaps.append(g)
                js.append("in" if g >= -0.05 else "low")
            if js:
                st_c = _cmp_txt(js, {"in": f"✓ 在 {'／'.join(prev)} 之後", "low": f"⚠ 比 {'／'.join(prev)} 早"}) \
                    + f"（距 {'／'.join(prev)} 開始 {_signed_avg(gaps, 2, 'ms')}）"
                n_t += 1
                ok_t += st_c.startswith("✓")
            else:
                st_c = "—（前一組沒量到開始時間）"
        d_ss = seq["ss"].get(n)
        if d_ss and sv:
            ss_d, ss_c, judged = _ss_cell(sv, d_ss)
            if judged:
                lo, hi = d_ss
                ss_c = _cmp_txt([DR.in_spec(v, (lo, (lo + hi) / 2, hi)) for v in sv],
                                {"in": "✓ 在設計範圍內", "high": "⚠ 比設計慢", "low": "⚠ 比設計快"})
                n_s += 1
                ok_s += ss_c.startswith("✓")
        else:
            ss_d, ss_c = ("—" if not d_ss else _ss_cell([], d_ss)[0]), "—"
        rows.append([n, st_d, _avg_txt(st, 2) if st else "—", st_c, ss_d, _avg_txt(sv, 3) if sv else "—", ss_c])
    return rows, ok_t, n_t, ok_s, n_s


def rail_spec_tables(caps):
    """0.117（12-10 使用者：PJ2 rail（RT5147／TPS62826）設計對照「要」做成實測／spec 表格；「spec U2 對比 EQ1」）
    各次 info.json 的 rail_spec（capture：designref.rail_points；舊名 pj2_rail）→ 兩張表：穩態電壓（Test ID 10 已有 All in Test
    格式的 DC 表 → 不重複）、上電時序（以 CORE 開始為 0；只用上電那幾次）。
      PJ2：設計值同 PJ2設計對照.png（designref.load：RT5147 POR time slot、TPS62826）
      EQ1：電壓 = dut_power/U2_12V_PowerIC_DesignSpec.json（designref.dc_ref）；時序 = PG 串接順序＋soft-start 範圍（designref.eq1_seq）
    → (tables, key_points)；沒有實測 → ([], [])"""
    from . import designref as DR
    P = [js.get("rail_spec") or js.get("pj2_rail") or {} for js in caps if js.get("rail_spec") or js.get("pj2_rail")]
    if not P:
        return [], []
    dut = P[0].get("dut") or DR.dc_dut(_run_vin(caps))
    if dut not in ("PJ2", "EQ1"):
        return [], []
    tid = str(_cap_ch(caps[0]).get("test_id") or "") if caps else ""
    tables, parts = [], []
    if dut == "PJ2":
        ref = DR.load()
        volt, source, vt = ref["volt"], DR.SOURCE, "PJ2 rail 穩態電壓 實測／spec（RT5147／TPS62826 設計值，超出 → WARN）"
    else:
        dc = DR.dc_ref(dut="EQ1") or {}
        seq = DR.eq1_seq()
        volt, source, vt = dc.get("volt") or {}, seq["source"], "EQ1 rail 穩態電壓 實測／spec（EQ1 Power IC 設計值，超出 → WARN）"
    if tid != "10":
        rows, ok, n_v = _rail_volt_rows(P, volt, source)
        if rows:
            tables.append((vt, RAIL_V_HEAD, rows, {"wrap": {1, 2, 3, 4}}))
            parts.append(f"電壓 {ok}/{n_v} 個 rail 在 spec 內")
    up = [p.get("rails") or {} for p in P if p.get("dir") == "up"]
    if dut == "EQ1":
        rows, ok_t, n_t, ok_s, n_s = _eq1_timing_rows(up, seq)
        if rows:
            tables.append(("EQ1 rail 上電順序 實測／spec（以 CORE 開始為 0 ms；PG 串接順序、soft-start 0–100 % 換算；超出 → WARN）",
                           RAIL_T_HEAD, rows, {"wrap": {1, 2, 3, 5, 6}}))
            if n_t:
                parts.append(f"上電順序 {ok_t}/{n_t} 個 rail 對")
            if n_s:
                parts.append(f"soft-start {ok_s}/{n_s} 個 rail 在設計範圍內")
        kp = [("", "EQ1 rail spec 對比", "、".join(parts) + "（見 EQ1 rail 實測／spec 表）")] if parts else []
        return tables, kp
    rows, ok_t, n_t, ok_s, n_s = [], 0, 0, 0, 0
    for n in DR.ORDER:
        if n == "VIN":
            continue
        st = [float(r[n]["start_ms"]) for r in up if (r.get(n) or {}).get("start_ms") is not None]
        sv = [float(r[n]["ss_ms"]) for r in up if (r.get(n) or {}).get("ss_ms") is not None]
        if not st and not sv:
            continue
        d_st = ref["rst"] if n == "RSTn" else ref["start"].get(n)
        if n == "CORE":
            st_d, st_c = "0（基準）", "基準"
        elif d_st is None:
            st_d, st_c = ("依 P_SB" if n == "GPIO" else "—"), "—"
        else:
            st_d = f"{d_st:.2f}"
            if st and n in DR.RT5147_SEQ:
                js = ["in" if abs(v - d_st) <= DR.RAIL_SLOT_MS + 1e-9 else ("high" if v > d_st else "low") for v in st]
                st_c = _cmp_txt(js, {"in": f"✓ 差 ≤ 1 個 time slot（{DR.RAIL_SLOT_MS:g} ms）", "high": "⚠ 晚超過 1 個 slot",
                                     "low": "⚠ 早超過 1 個 slot"})
                n_t += 1
                ok_t += st_c.startswith("✓")
            elif st:
                dd = [v - d_st for v in st]
                pm = lambda x: f"{x:+.2f}".replace("-", "−")                    # noqa: E731
                st_c = (f"Δ {pm(min(dd))}" + (f"～{pm(max(dd))}" if pm(min(dd)) != pm(max(dd)) else "") + " ms"
                        + ("（nRESET 延遲 8 ms，DS 沒給誤差）" if n == "RSTn" else "（TPS62826 EN 延遲估算）"))
            else:
                st_c = "—"
        d_ss = ref["ss"].get(n)
        if d_ss and sv:
            ty, mx = d_ss
            if mx > ty:
                ss_d = f"{ty:g}（max {mx:g}）"
                ss_c = _cmp_txt(["in" if v <= mx else "high" for v in sv], {"in": "✓ ≤ max", "high": "⚠ 超過 max"})
                n_s += 1
                ok_s += ss_c.startswith("✓")
            else:
                ss_d, ss_c = f"{ty:g}", _dev_txt(sv, ty).replace("DS 只給 typ", "設計只給一個值")
        else:
            ss_d, ss_c = ("—" if not d_ss else f"{d_ss[0]:g}"), "—"
        rows.append([n, st_d, _avg_txt(st, 2) if st else "—", st_c, ss_d, _avg_txt(sv, 3) if sv else "—", ss_c])
    if rows:
        tables.append(("PJ2 rail 上電時序 實測／spec（以 CORE 開始為 0 ms；RT5147 POR、soft-start 0–100 % 換算；超出 → WARN）",
                       RAIL_T_HEAD, rows, {"wrap": {2, 3, 5, 6}}))
        if n_t:
            parts.append(f"開始時間 {ok_t}/{n_t} 個 rail 在 1 個 time slot 內")
        if n_s:
            parts.append(f"soft-start {ok_s}/{n_s} 個 rail ≤ max")
    kp = [("", "PJ2 rail spec 對比", "、".join(parts) + "（見 PJ2 rail 實測／spec 表）")] if parts else []
    return tables, kp


pj2_rail_tables = rail_spec_tables          # 0.117 開發中的舊名（測試／外部呼叫相容）


def spec_tables(caps):
    """0.116 spec 對比表全部 → (tables, key_points)：Test ID 5 = Reset 觸發表；有 PLP IC 實測點 = PLP IC 表（＋ Test ID 12 各 case）；
    0.117 有 rail 實測點 = rail 電壓／上電時序表；M.2 對 PJ2（MP5519、RT5147）、U.2 對 EQ1（SGM41664、R3150、EQ1 Power IC）；
    0.140 有 RSTn 波形 = RSTn VIH／VIL、release／reset delay 表（Test ID 5 一定有）"""
    from . import designref as DR
    sp = DR.plp_spec(_run_vin(caps), cap=_run_cap(caps))     # 0.173：PJ2 C_STR 依容量
    if not sp:
        return [], []
    tables, kp = [], []
    rt = reset_trip_table(caps, sp)
    if rt:
        tables.append(rt[0])
        kp.append(rt[1])
    rn = rstn_table(caps)                                # 0.140：RSTn VIH／VIL、release／reset delay（PJ2／EQ1 各自的設計）
    if rn:
        tables.append(rn[0])
        kp.append(rn[1])
    t2, k2 = mp5519_tables(caps, sp)
    t3, k3 = rail_spec_tables(caps)                      # 0.117：rail 實測／spec（PJ2 RT5147／TPS62826、EQ1 Power IC）
    return tables + t2 + t3, kp + k2 + k3


def _warn_bits(cell):
    """對比欄 → 只留 ⚠ 那幾段（去掉「（1/1）」計數）"""
    out = []
    for part in re.split(r"[；、]", str(cell or "")):
        if "⚠" in part:
            t = re.sub(r"\s*\d+/\d+", "", re.sub(r"（\d+/\d+）", "", part)).replace("⚠", "").strip(" （）")
            if t and t not in out:
                out.append(t)
    return out


def spec_warns(caps):
    """0.177（12-13 使用者：「實際量測需與 designspec 對齊」→ 選「超出 spec 判 WARN」）：每一次擷取各自對 designspec
    （跟附錄 spec 對比表同一套比法：spec_tables([這一次])，Test ID 10 另外用 designref.dc_judge 比各 rail 穩態平均）
    → {序號: [超出的項目…]}。只拿來把認到碟的 PASS 標成 WARN，不判 FAIL。"""
    from . import designref as DR
    out = {}
    for js in caps or []:
        seq = js.get("seq")
        if seq is None:
            continue
        why = []
        try:
            tabs, _kp = spec_tables([js])
        except Exception:  # noqa: BLE001
            tabs = []
        for _title, head, rows, *_o in tabs:
            cols = [i for i, h in enumerate(head) if "對比" in str(h) and "WARN" in str(h)]   # 只當參考的表（RSTn、Brownout VSTR）不算
            for r in rows:
                for i in cols:
                    if i < len(r):
                        why += [f"{r[0]} {b}" for b in _warn_bits(r[i])]
        ch = _cap_ch(js)
        if str(ch.get("test_id")) == "10" and js.get("means"):    # Test ID 10：各 rail 穩態 vs 設計範圍（VIN 刻意偏離，不比）
            try:
                ref = DR.dc_ref(ch.get("vin"))
            except Exception:  # noqa: BLE001
                ref = None
            for n, v in (js.get("means") or {}).items():
                try:
                    j = DR.dc_judge(ref, n, float(v))
                except (TypeError, ValueError):
                    j = None
                if j in ("low", "high"):
                    _t, lo, hi = ref["volt"][n]
                    why.append(f"{n} {float(v):.4g} V {'低於' if j == 'low' else '高於'} {lo:g}–{hi:g} V")
        if why:
            out[str(seq)] = list(dict.fromkeys(why))
    return out


def _power_seq(run_dir, caps, s_rows, col, info, img_src):
    """2026-12-04 使用者貼人工報告（Power Sequence：左邊 CH／rail 名＋t1 清單，右邊每個 t1 一張 Power On、一張 Power Off）
    →「改為上下圖合在一起」→「這個 UI 內 Test ID report 都改這樣子，因為訊號都量一樣，但 test case 要變動」：
    每個 Test ID 報告都加一段總表：上面是通道對照（兩台示波器量的訊號都一樣），下面每個 test case 一列，
    放那一次的兩台實圖（輔上／主下合成一張 畫面_上下.png）＋觸發方式＋認碟。
      · Test ID 3（Voltage ramp）：每個 t1 一列，Power On（Ramp up）／Power Off（Ramp down）並排（同人工報告）
      · 其他 Test ID（5／10／11／12／自訂 ARB）：每個 case 一列（Case 名稱照該 Test ID 的定義），一欄實圖
    → HTML 片段（write_summary 的 extra_html；不改共用 CSS，只用既有的 table／figure.tblimg）；沒有實圖可放 → ""。"""
    from .rails import NAMES, MASTER_DEF, SLAVE_DEF
    items, vin, tname = [], "", ""
    for js in caps:
        seq = js.get("seq")
        if seq is None:
            continue
        ch = ((js.get("arb") or {}).get("channels") or [{}])[0]
        folder = next((d for d in glob.glob(os.path.join(run_dir, f"{int(seq):04d}_*")) if os.path.isdir(d)), None)
        img = ""                                   # 12-04「波形就要以 master＋slave 一起」→ 合併圖優先，沒有才用兩台實圖
        for fn in ("波形_合併.png", "畫面_上下.png"):
            cand = _seq_png(folder, seq, fn)
            if cand:
                img = cand
                break
        row = next((r for r in s_rows if col(r, "序號") == str(seq)), [])
        nv = js.get("nvme") or {}
        tname = tname or ch.get("template_name", "")
        if not vin:
            mv = re.search(r"vin=([\d.]+)", col(row, "ARB 參數") or "")
            vin = mv.group(1) if mv else ""
        label = _uniq_join((f"Case {ch['case']}" if ch.get("case") else "", ch.get("case_label", ""), ch.get("sweep", "")))
        items.append({"seq": seq, "case": ch.get("case"), "label": str(ch.get("case_label", "")), "full": label or f"#{seq}",
                      "means": js.get("means") or {}, "slew": (js.get("slew") or {}).get("VIN"), "hold": (js.get("slew") or {}).get("hold_ms"),
                      "t0100": _t0100(js.get("slew") or {}),
                      "vbus_dis": (js.get("slew") or {}).get("vbus_dis_ms"), "vbus_end": (js.get("slew") or {}).get("vbus_end_v"),
                      "vbus_stuck": (js.get("slew") or {}).get("vbus_stuck"),
                      "vin_fall": (js.get("slew") or {}).get("vin_fall_ms"), "vbus_fall": (js.get("slew") or {}).get("vbus_fall_ms"),
                      "fall": _seq_png(folder, seq, "下電_fall_time.png"),
                      "zoom": _seq_png(folder, seq, "VIN_ramp放大.png"),
                      "rst": _seq_png(folder, seq, RST_ZOOM_PNG),
                      "img": img if img and os.path.isfile(img) else None, "how": col(row, "觸發方式"),
                      "nv": nv.get("result", ""), "link": nv.get("link", "")})
    if not items or not any(it["img"] for it in items):
        return ""
    e = html.escape
    names = {m: list(v) for m, v in NAMES.items()}                # 0.117：這輪實際的通道名稱（Test ID 13 輔 C4 = PWRDIS）
    for js in caps:
        chs = js.get("channels") or {}
        if chs:
            for m, pairs in chs.items():
                try:
                    got = {int(c): str(n) for c, n in pairs}
                    names[m] = [got.get(i + 1, n) for i, n in enumerate(names.get(m) or [got[k] for k in sorted(got)])]
                except (TypeError, ValueError):
                    pass
            break
    nmax = max(len(names[MASTER_DEF]), len(names[SLAVE_DEF]))     # 通道對照：一台一列（同人工報告左邊的 CH1–CH8 表，橫著放）

    def ch_row(m, role):
        cells = "".join(f"<td>C{i + 1}　<b>{e(n)}</b></td>" for i, n in enumerate(names[m]))
        return f"<tr><td>{role} {m}</td>{cells}{'<td></td>' * (nmax - len(names[m]))}</tr>"
    ch_tbl = ("<div class='tw'><table><thead><tr><th>示波器</th>" + "".join(f"<th>CH{i + 1}</th>" for i in range(nmax))
              + f"</tr></thead><tbody>{ch_row(SLAVE_DEF, '輔')}{ch_row(MASTER_DEF, '主')}</tbody></table></div>")

    def cell(its, label):
        if not its:
            return "<td>—</td>"
        parts = []
        for it in its:
            cap_ = f"#{it['seq']}　{e(it['how'] or '')}" + (f"　認碟 {e(it['nv'])}" if it["nv"] else "")
            if it["img"]:
                parts.append(f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['img'])}' alt='{e(label)} #{it['seq']}'>"
                             f"<figcaption>{cap_}</figcaption></figure>")
            else:
                parts.append(f"<div>{cap_}（沒有實圖）</div>")
        return "<td>" + "".join(parts) + "</td>"

    def nvcell(its):
        txt = "、".join(f"#{it['seq']} {it['nv']}" for it in its if it["nv"])
        bad = any(it["nv"] and it["nv"] != "OK" for it in its)
        return f"<td class='{'fail' if bad else ('pass' if txt else '')}'>{e(txt) or '—'}</td>"

    ramp = {}
    for it in items:
        m = RAMP_RE.search(it["label"])
        if m:
            ramp.setdefault(float(m.group(1)), {"up": [], "down": []})[m.group(2).lower()].append(it)
    head = "Power Sequence" + (f" · {e(tname)}" if tname else "") + (f"（VIN {e(vin)} V）" if vin else "")
    margin = {}
    for it in items:
        mm = MARGIN_RE.search(it["label"])
        if mm:
            margin.setdefault((float(mm.group(1)), float(mm.group(2))), []).append(it)
    if margin and sum(len(v) for v in margin.values()) == len(items):          # Test ID 10：一欄一個 %
        # 12-07 使用者選「全部對齊 All in Test」：結果表改用 All in Test 同樣兩張表（build() 的 tables，tid10_tables），
        # 這裡只留通道對照＋波形
        groups = [(f"{p_:g} %", f"VIN = {v_:g} V（{p_:g} %）", v_, margin[(p_, v_)]) for p_, v_ in sorted(margin)]
        return ch_tbl + _wave_grid(groups, e, img_src)
    order = {}                                                                   # 其他 Test ID：一欄一個 case
    for it in items:
        order.setdefault((it["case"], it["label"]), []).append(it)
    vset = float(vin) if vin else None
    groups = []
    for (_c, _l), its in order.items():
        lab = its[0]["full"]
        rm = RAMP_RE.search(its[0]["label"])
        groups.append((lab, lab, vset if rm else None, its))
    wave = _ramp_wave_grid(ramp, e, img_src) if ramp and sum(len(v["up"]) + len(v["down"]) for v in ramp.values()) == len(items) \
        else None                                                                # Test ID 3：每個 t1 一列、up／down 並排
    return _result_html(groups, e, img_src, tname, vin, ch_tbl, wave=wave)


_RANK = {"FAIL": 4, "ERROR": 4, "N/A": 3, "記錄": 2, "PASS": 1}


def _nv_txt(r, col):
    """一次擷取的認碟結果：OK → Gen5 x4；掉盤 → 掉碟；降速／降寬／SMART 警告 → 「Gen4 x4（降速）」；其他 → NVMe 判定原文"""
    j = col(r, "NVMe 判定")
    sp, wd = col(r, "NVMe 速度"), col(r, "NVMe 寬度")
    lk = f"{sp if str(sp).startswith('Gen') else 'Gen' + str(sp)} x{str(wd).lstrip('x')}" if sp and wd else ""
    if j == "OK":
        return lk or col(r, "NVMe Link") or "OK"
    if lk and j in ("降速", "降寬", "降速降寬", "SMART 警告"):     # 12-10「GEN5/4LANE」：降的是什麼一起寫
        return f"{lk}（{j}）"
    return {"掉盤": "掉碟"}.get(j, j)


_ENV_RE = re.compile(r"測試主機.*沒連回|主機.*沒連回|需人工處理|連線失敗|沒有連線|救主機")


def _cap_state(tr, s, tc, col):
    """一次擷取 → (符號, 狀態, 原因)：✓ PASS、✗ DUT FAIL、! 環境異常（測試主機沒連回、連線失敗——不是 DUT）、— 記錄／沒認碟"""
    pc = tc(tr, "PC recognition")
    det = " ".join(x for x in (col(s, "NVMe 說明") if s is not None else "", tc(tr, "Notes")) if x)
    if pc == "PASS":
        return "✓", "PASS", ""
    if pc == "ERROR":                                   # 0.144 Test ID 7：注入不到位 = 測試環境（不計入 DUT）
        return "!", "ENV", det
    if pc == "FAIL" or (s is not None and col(s, "NVMe 判定") not in ("", "OK")):
        nv = col(s, "NVMe 判定") if s is not None else ""
        if nv == "連線失敗" or _ENV_RE.search(det):
            return "!", "ENV", det
        return "✗", "FAIL", (_nv_txt(s, col) if s is not None else "") or det
    return "—", pc or "N/A", ""


def _health_warns(s_rows, col, pre=None):
    """12-10 使用者：「是否多一個 nvme 狀態值比如說 AEN (WARN)」→ 認到碟（PASS）但健康值不乾淨 = WARN（只記錄、不判 FAIL）：
    PCIe AER corr／nonfatal／fatal 本次上電後 ≠ 0（每次上電重新列舉就歸零，同 health_table 0.098）、
    SMART Media errors／Error log 比前一次增加（碟內累計值；第一次跟 nvme_開始前.json 比）。
    SMART critical warning ≠ 0 本來就判「SMART 警告」FAIL，不在這裡。→ {序號: [原因…]}"""
    def num(x):
        try:
            return int(float(x))
        except (TypeError, ValueError):
            return None

    def seqn(r):
        try:
            return int(float(col(r, "序號")))
        except (TypeError, ValueError):
            return 0
    sm = ((pre or {}).get("smart") or {}) if isinstance(pre, dict) else {}
    prev = {"SMART ME": num(sm.get("media_err")), "SMART EL": num(sm.get("err_log"))}
    out = {}
    for r in sorted(s_rows, key=seqn):
        why = []
        for c, lab in (("AER corr", "AER corr"), ("AER nonfatal", "AER nonfatal"), ("AER fatal", "AER fatal")):
            v = num(col(r, c))
            if v:
                why.append(f"{lab} {v}")
        for c, lab in (("SMART ME", "Media errors"), ("SMART EL", "Error log")):
            v = num(col(r, c))
            if v is None:
                continue
            if prev.get(c) is not None and v > prev[c]:
                why.append(f"{lab} +{v - prev[c]}（{v}）")
            prev[c] = v
        aen = str(col(r, "AEN") or "").strip()            # 0.143：AEN（kernel log 非同步事件）
        if aen and aen != "無":
            why.append(f"AEN {aen}")
        hs = str(col(r, "AER／SMART") or "")
        if "⚠ SMART" in hs:                               # 0.143：SMART 綜合溫度 ≥ WCTEMP（nvmecheck.warn_extra 標的）
            why.append("SMART 溫度 ≥ WCTEMP")
        if why:
            out[str(col(r, "序號"))] = why
    return out


def _rng(vals, fmt="{:.3g}", unit=""):
    v = [float(x) for x in vals if x is not None]
    if not v:
        return ""
    a, b = min(v), max(v)
    t = fmt.format(a) if abs(b - a) <= 1e-9 * max(abs(a), 1e-12) else f"{fmt.format(a)}–{fmt.format(b)}"
    return t + (f" {unit}" if unit else "")


def _rng_a(vals):
    """0.135：電流範圍（≥ 1 mA 用 mA，否則 µA；3 位有效數字）"""
    v = [float(x) for x in vals if x is not None]
    if not v:
        return ""
    k, u = (1e3, "mA") if max(abs(x) for x in v) >= 1e-3 else (1e6, "µA")
    return _rng([x * k for x in v], "{:.3g}", u)


def _pm(js, sig, prm):
    for r in js.get("pmeas") or []:
        if r.get("訊號") == sig and r.get("參數") == prm:
            v = r.get("示波器值") if r.get("示波器值") is not None else r.get("PC 計算")
            return v
    return None


def _t0100(slew):
    """slew（capture info）→ 換算 0–100 % ms（0.118 以前沒存 t0100_ms → 10–90 % ÷ 0.8）；沒有 → None"""
    if slew.get("t0100_ms") is not None:
        return float(slew["t0100_ms"])
    return float(slew["t1090_ms"]) / 0.8 if slew.get("t1090_ms") is not None else None


def _WC():
    from . import wavecheck as WC   # 0.134：VBUS 回標稱斜率標題（report 不在 import 時載入 numpy）
    return WC


def _key_of(tid, label, jss):
    """12-10「一目了然」：每個 Test ID 一個最重要的實測（3 輪寫範圍）。
    0.134（12-15「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」）：
    Test ID 3／4／5／10 後面接「BUSPG↑→RSTn↑ Δt」"""
    base = _key_of_base(tid, label, jss)
    if tid in (3, 4, 5, 10):
        dt = _rng([(js.get("pg_rst") or {}).get("dt_ms") for js in jss], "{:+.2f}", "ms")
        if dt:
            base = "｜".join(x for x in (base, f"BUSPG↑→RSTn↑ {dt}") if x)
    if tid == 5:                    # 0.140（12-16「有關 RSTn 新數據都要加入 Test ID 5 報告內」）：RSTn release delay
        R = [js.get("rstn") or {} for js in jss]
        pk = _rng([r.get("pok_rst_ms") for r in R], "{:.2f}", "ms")         # PJ2：CORE POK → RSTn ↑（設計 8 ms）
        rd = _rng([r.get("rise_delay_ms") for r in R], "{:.1f}", "ms")      # EQ1：VBUS 過 +VDET → RSTn ↑（設計 tdelay）
        x = f"CORE POK→RSTn↑ {pk}" if pk else f"VBUS→RSTn↑ {rd}" if rd else ""
        base = "｜".join(y for y in (base, x) if y)
    return base


def _key_of_base(tid, label, jss):
    if tid == 7:                    # 0.144 Test ID 7：VIN 注入成分（目標）｜Idle 相對 VIN 衰減最小的 rail
        n7 = [js.get("noise7") or {} for js in jss]
        mx = any((x.get("comp") or {}).get("max") for x in n7)
        comp = [x.get("vin_inj_mv") for x in n7]                     # 0.157：注入頻率成分；舊資料沒有 → 整體 Vpp（含底噪）
        v = _rng(comp if any(c is not None for c in comp) else [x.get("vin_vpp_mv") for x in n7], "{:.0f}", "mVpp")
        tg = sorted({x.get("inj_target_mv") for x in n7} - {None})
        att = []
        for x in n7:
            fs = [f for f in (((x.get("phases") or {}).get("Idle") or {}).get("ffts") or []) if f.get("atten_db") is not None]
            if fs:
                w = min(fs, key=lambda f: f["atten_db"])
                att.append((w["src"], w["atten_db"]))
        a = (f"最小衰減 {att[0][0]} " + _rng([d for _s, d in att], "{:.1f}", "dB")) if att else ""
        vt = (f"VIN {v}" + ("（打到最大）" if mx else f"（目標 {tg[0]:g}）" if len(tg) == 1 else "")) if v else ""
        from . import noise7lim as LM
        return "｜".join(x for x in (vt, LM.key(n7), _NZ().perf_key(n7), a) if x)
    down = "down" in str(label).lower() or any(js.get("direction") == "下電" for js in jss)
    sl = [js.get("slew") or {} for js in jss]
    if tid == 3:
        if down:
            r = _rng([x.get("hold_ms") for x in sl], "{:.0f}", "ms")
            return f"PLP 撐住 {r}" if r else ""
        r = _rng([x.get("t1090_ms") for x in sl], "{:.3g}", "ms")
        r100 = _rng([_t0100(x) for x in sl], "{:.3g}", "ms")
        return f"VIN 0–100 % 換算 {r100}（10–90 % {r}）" if r else ""       # 0.118：換算值跟設定 t1 直接比
    if tid == 11:
        w = _rng([(_pm(js, "VIN", "WIDN") or _pm(js, "VIN", "WID") or 0) * 1e3 or None for js in jss], "{:.2f}", "ms")
        if any(js.get("brownout") for js in jss) or "OFF t" in str(label):
            # 0.128 VIN → OFF t → 回到 VIN：Width = VIN OFF 時間；brownout 分析的判讀（PLP 有沒有接手、DUT 有沒有 reset）
            vd = sorted({(js.get("brownout") or {}).get("verdict") for js in jss} - {None, ""})
            return "｜".join(x for x in ((f"VIN OFF {w}" if w else ""), "／".join(vd)) if x)
        off = _rng([js.get("off_hold_ms") for js in jss], "{:.1f}", "ms")      # 0.127 以前（OFF → ON t → OFF → ON）的舊資料
        return "｜".join(x for x in ((f"VIN ON {w}" if w else ""), (f"OFF→RSTn↓ {off}" if off else "")) if x)
    if tid == 10:
        r = _rng([_pm(js, "VIN", "MEAN") for js in jss], "{:.3f}", "V")
        # 12-10「uvlo pg 拉 low」：BUSPG RSTn ↑ 後多久拉低（0.124 起輔觸發點置中，畫面到觸發後 250 ms）
        pg = [js.get("buspg") or {} for js in jss]
        fall = _rng([x.get("fall_ms") for x in pg], "{:.0f}", "ms")
        # 12-10「PLP UVLO 讓 BUSPG H to L 這段時間要記錄長度」→ H 維持多久（拉高 → 拉低）
        hl = _rng([x.get("high_ms") if x.get("high_ms") is not None else
                   (x["fall_ms"] - x["rise_ms"] if x.get("fall_ms") is not None and x.get("rise_ms") is not None else None)
                   for x in pg], "{:.0f}", "ms")
        extra = (f"BUSPG ↓ +{fall}" + (f"（H {hl}）" if hl else "") if fall else
                 "BUSPG 沒拉高" if pg and all(x and x.get("high") is False for x in pg) else "")
        return "｜".join(x for x in ((f"VIN {r}" if r else ""), extra) if x)
    if tid == 12:
        # 0.116（12-10「brown out 要記錄 vbus 掉電後回來上升斜率和彈到最低的電壓、反彈回來數值，同時也要記錄 buspg 行為」）
        bo = [js.get("brownout") or {} for js in jss]
        if bo and not any(x.get("dip") for x in bo):
            return "輔畫面內沒有 VIN dip" if any(x for x in bo) else ""
        vb = [x.get("vbus") or {} for x in bo if x.get("dip")]
        pg = [x.get("buspg") or {} for x in bo if x.get("dip")]
        mn = _rng([x.get("min") for x in vb], "{:.2f}", "V")
        rb = _rng([x.get("rebound") for x in vb], "{:.2f}", "V")
        sp = _rng([x.get("rise_vpms") for x in vb], "{:.3g}", "V/ms")
        lo = _rng([x.get("low_ms") for x in pg], "{:.3g}", "ms")
        pgt = (f"BUSPG L {lo}" if lo else
               "BUSPG 一直 H" if pg and all(x.get("was_high") and not x.get("fell") for x in pg) else "")
        vd = sorted({x.get("verdict") for x in bo if x.get("verdict")})
        vs = [x.get("vstr") or {} for x in bo if x.get("dip")]           # 0.171 VSTR 放電最低值、回復時間
        vmn = _rng([x.get("min") for x in vs], "{:.2f}", "V")
        vrc = _rng([x.get("rec_ms") for x in vs], "{:.1f}", "ms")
        parts = [(f"VBUS 最低 {mn}" + (f"→反彈 {rb}" if rb else "")) if mn else "", f"{_WC().rise_label(next((x for x in vb if x.get('rise_vpms') is not None), {}))} {sp}" if sp else "", pgt,
                 (f"VSTR 最低 {vmn}" + (f"、回復 {vrc}" if vrc else "")) if vmn else "", "／".join(vd)]
        return "｜".join(x for x in parts if x)
    if tid == 13:
        # 0.135（12-15「PWRDIS IOL IOH 是多少」→「要」）：N6705 PWRDIS 通道讀回電流，H／L 各自平均（多輪寫範圍）
        pi = [js.get("pwrdis_i") or {} for js in jss]
        h = _rng_a([(x.get("H") or {}).get("mean") for x in pi])
        lo = _rng_a([(x.get("L") or {}).get("mean") for x in pi])
        return "｜".join(x for x in ((f"PWRDIS H 電流 {h}" if h else ""), (f"L 電流 {lo}" if lo else "")) if x)
    if tid == 5:
        # 0.116（12-10「Reset（來自 MP5519）…記錄拉 high 觸發電壓，和拉 low 觸發電壓」）
        tr = [js.get("trips") or {} for js in jss]
        parts = []
        for nm in ("BUSPG", "RSTn"):
            x = [t.get(nm) or {} for t in tr]
            # 0.119：RSTn 由 Reset IC 看 VBUS（PJ2 RT5147 AVIN、EQ1 R3150）→ 有 VBUS 就列 VBUS（標明），舊資料沒有才列 VIN
            vb = nm == "RSTn" and any(y.get("fall_vbus") is not None or y.get("rise_vbus") is not None for y in x)
            fk, rk = ("fall_vbus", "rise_vbus") if vb else ("fall_v", "rise_v")
            f = _rng([y.get(fk) for y in x], "{:.3f}", "V")
            r = _rng([y.get(rk) for y in x], "{:.3f}", "V")
            if f or r:
                parts.append(f"{nm}{'（VBUS）' if vb else ''} "
                             + "／".join(z for z in ((f"↓ {f}" if f else ""), (f"↑ {r}" if r else "")) if z))
        return "｜".join(parts)
    if down:
        r = _rng([((x.get("falls") or {}).get("VIN") or {}).get("fall_ms") for x in sl], "{:.3g}", "ms")
        return f"VIN fall {r}" if r else ""
    r = _rng([(_pm(js, "VIN", "RISE") or 0) * 1e3 or None for js in jss], "{:.3g}", "ms")
    return f"VIN rise {r}" if r else ""


_CRIT = {3: "Ramp up 每輪主機重開後認到碟、link 不低於開始前＝PASS；Ramp down 下電後 DUT 沒電不認碟，只記錄波形（PLP 撐住、fall time）。"
            "BUSPG↑→RSTn↑ = RSTn 拉高 − BUSPG 拉高的時間（BUSPG > 1 V、RSTn 過 VIH 算 H，只記錄不判）。",
         10: "每個 VIN 準位主機重開後認到碟、link 不低於開始前＝PASS；VIN 實測為輔示波器 P Mean（穩態段）；"
             "BUSPG ↓ = RSTn ↑ 後 BUSPG 拉低的時間、H = BUSPG 拉高到被 UVLO 拉低維持多久（UVLO PG，只記錄不判）；"
             "BUSPG↑→RSTn↑ = RSTn 拉高 − BUSPG 拉高的時間（BUSPG > 1 V、RSTn 過 VIH 算 H，只記錄不判）。",
         7: "Noise on VIN（同 All in Test Test ID 7）：DUT VIN 一直有電、主機開著；每個頻點注入正弦（ripple board 供電時全頻 T3AFG；"
            "N6705 供電時 ≤ 150 kHz N6705 ARB 正弦、以上 T3AFG）→ 停留 → Idle／Workload 各強制擷取一次（示波器 FFT，本機 FFT 對照；跟打 noise 前的原始 FFT 比對）→ 噪訊中主機開著 rescan："
            "認到碟、link 不低於開始前＝PASS；掉碟／降速／要 link reset 才認到＝FAIL；"
            "VIN 在注入頻率的成分（FFT，不含底噪）在目標 0.5–1.5 倍外＝注入不到位，測試環境 ERROR（不計入 DUT）；「打到最大」的頻點沒有目標，只記錄；"
            "有填 FFT 衰減下限才判 FFT（各 rail 相對 VIN 衰減 < 下限＝FAIL），沒填只記錄；> 20 MHz 不注入＝N/A。"
            "關鍵實測 = VIN 注入成分、Workload 效能（括號 = 跟開跑前沒打 noise 比，只記錄）、Idle 相對 VIN 衰減最小的 rail。",
         11: "主機在 OS、認到碟 → ARB（VIN → OFF t → 回到 VIN）→ 主機不重開直接重掃：認到碟、link 不低於開始前＝PASS；"
             "認不到 → 先 link reset（Secondary Bus Reset）再認碟：認到、link 不低於開始前＝PASS（註明 link reset 後認到、不用重開主機）；"
             "仍認不到＝FAIL（重開主機恢復，再跑下一個 case）；"
             "VIN OFF 時間為輔示波器 P7 Width−（WIDN，50 % 下降 → 上升）。",
         12: "每個 brownout pattern 後主機重開認到碟、link 不低於開始前＝PASS；"
             "VBUS 最低 = dip 後掉到最低、反彈 = 最低點後（VIN 還沒回來）回升到的值、"
             "VBUS 回 3.3 V 斜率（U.2 回 12 V）= VIN 回來後 VBUS 從低點回到標稱的 10–90 % 斜率（V/ms）；"
             "BUSPG L = 拉低到拉回 H 多久；主 RSTn 有掉 = DUT reset（PLP 重開），沒掉 = 直接回復（rebuck）。只記錄不判；"
             "VSTR 最低 = dip 後 PLP 儲能電壓（輔 C4）放到最低、回復 = VIN 回到 90 % → VSTR 回到 dip 前 − max(0.2 V, 2 %)（0.171 起）；"
             "0.137 起輔 VIN ↓ 觸發 → 6104B AUX OUT ──BNC── 8208HD EXT 一起觸發，兩台時間對齊（主時基跟輔一樣）；"
             "線沒接時改回輔 VIN ↓、主 RSTn ↓ 各自觸發（主有觸發 = DUT reset），兩台時間不對齊。",
         5: "Reset 階梯：BUSPG（PLP IC PG：M.2 MP5519、U.2 SGM41664）轉態那一刻的 VIN = 觸發電壓（↓ 拉 low、↑ 拉 high；"
            "階梯一階內，真正門檻在上一階和這一階之間）；RSTn 由 Reset IC 看 VBUS（M.2 RT5147 AVIN 接 VBUS、U.2 R3150）"
            "→ 用轉態那一刻的 VBUS 比，當時 VIN 一起記；"
            "Case 3 半掉電（標稱往下降到底部、停住讓 PLP 放完、再往上回標稱）。設計 VBUS_DET／BUSPG release／Reset 門檻超出 → 該 case WARN（不判 FAIL）。"
            "BUSPG↑→RSTn↑ = RSTn 拉高 − BUSPG 拉高的時間（BUSPG > 1 V、RSTn 過 VIH 算 H，只記錄不判）。"
            "RSTn 低於 VIL 算拉 low、高於 VIH 算拉 high；RSTn H／L 準位、release delay（M.2 PJ2：CORE POK → RSTn ↑；"
            "U.2 EQ1：VBUS 過 +VDET → RSTn ↑）、reset delay（VBUS → RSTn ↓）、rise／fall time 見 RSTn 實測／design spec 表"
            "（PJ2、EQ1 各對自己的設計，⚠ 只記錄不判 FAIL）。",
         4: "Power On／Off 後主機重開認到碟、link 不低於開始前＝PASS；rail 順序與 Δt 見附錄 Power Sequence 總表；"
            "BUSPG↑→RSTn↑ = RSTn 拉高 − BUSPG 拉高的時間（BUSPG > 1 V、RSTn 過 VIH 算 H，只記錄不判）。",
         13: "PWRDIS 每個項目後認到碟、link 不低於開始前＝PASS；"
             "PWRDIS 電流 = pattern 跑的時候 N6705 PWRDIS 通道每 0.2 s MEAS:CURR? 的讀回，依讀回電壓分 H／L 取平均"
             "（N6705 送出去的總電流，含 PWRDIS 線上的探棒；規格沒有 IOL／IOH，只記錄不判）。"}


def case_summary(t_head, t_rows, s_rows, col, caps=None, info=None, pre=None):
    """12-08「全部 case 一張表」→ 12-10 擁有者「html 重點結論排版調整，pm/rd/dqa 都會看，要一目了然」看排版場景後「這種方式呈現」「全改」：
    一句結論、DUT 資訊一行、DUT FAIL／環境異常（測試主機沒連回等，不計入 DUT）分開計數、需關注清單、
    每個 case 一列（3 輪符號 ✓✗!—、關鍵實測 3 輪範圍、列上色）、判定依據。→ write_summary 的 summary_cases；沒有 case → None"""
    if not t_rows:
        return None
    th = {h: i for i, h in enumerate(t_head)}

    def tc(r, k):
        i = th.get(k)
        return r[i] if i is not None and i < len(r) else ""
    info = info or {}
    by_seq = {col(r, "序號"): r for r in s_rows}
    js_by = {str(j.get("seq")): j for j in caps or []}
    tid = info.get("test_id")
    try:
        tid = int(tid) if tid is not None else None
    except (TypeError, ValueError):
        tid = None
    groups, order = {}, []
    for r in t_rows:
        key = (tc(r, "Case"), tc(r, "條件"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)
    rows, row_cls, att = [], [], []
    att_items = []                                         # (kind, 符號, case, 第幾輪, 原因)；同 case 同原因的輪次合成一行
    edge_by = {}
    n = {"PASS": 0, "WARN": 0, "FAIL": 0, "ENV": 0, "REC": 0}
    fails, envs, warns = [], [], []
    hw = _health_warns(s_rows, col, pre)                   # 12-10：AER／SMART 不乾淨 → WARN
    try:
        sw = spec_warns(caps)                              # 0.177：量測超出 designspec → WARN
    except Exception:  # noqa: BLE001
        sw = {}
    loops = max(len(v) for v in groups.values())
    for key in order:
        its = groups[key]
        sym, worst, links = [], "REC", []
        for k, r in enumerate(its, 1):
            s = by_seq.get(tc(r, "序號"))
            if tc(r, "觸發") == "未執行":
                sym.append("—")
                links.append("—")
                continue
            ch, st, why = _cap_state(r, s, tc, col)
            if tid == 7:                                   # 0.144 Test ID 7：原因用 noise7 的（link／FFT／注入），不是認碟 link
                n7 = (js_by.get(str(tc(r, "序號"))) or {}).get("noise7") or {}
                why = n7.get("why") or why
            sk = str(tc(r, "序號"))
            if st == "PASS" and (hw.get(sk) or sw.get(sk)):
                ch, st = "⚠", "WARN"
                why = "、".join(list(hw.get(sk) or []) + ([f"超出 designspec：{_cut('、'.join(sw[sk]), 140)}"] if sw.get(sk) else []))
            sym.append(ch)
            # 12-10 使用者：「沒說明到 GEN5/4LANE result」→ 每輪認到的 PCIe link（掉碟／降速…也寫）
            links.append((_nv_txt(s, col) or "—") if s is not None and st in ("PASS", "WARN", "FAIL") else "—")
            if st in ("PASS", "WARN", "FAIL", "ENV"):
                n[st] += 1
            else:
                n["REC"] += 1
            if st == "WARN":
                warns.append((key[0], k, why))
                att_items.append(("ev", "⚠", key[0], k, f"{key[1]}｜認到碟 {links[-1]}，但 {why}（只記錄，不判 FAIL）"))
            if st == "FAIL":
                fails.append((key[0], k, why))
                att_items.append(("ng", "✗", key[0], k, f"{key[1]}｜{why or 'FAIL'}"))
            elif st == "ENV":
                envs.append((key[0], k, ""))
                att_items.append(("ev", "!", key[0], k, f"{key[1]}｜{_cut(why, 160) or '測試環境異常'}"))
            if s is not None and col(s, "輔觸發") == "N":
                att_items.append(("ev", "!", key[0], k, f"{key[1]}｜輔示波器沒觸發（輔波形沒存，非 DUT）"))
            rank = {"FAIL": 4, "ENV": 3, "WARN": 2, "PASS": 1}
            if rank.get(st, 0) > rank.get(worst, 0):
                worst = st
        res = {"FAIL": "FAIL", "ENV": "環境異常", "WARN": "WARN", "PASS": "PASS"}.get(worst) or (
            "記錄" if any(tc(r, "PC recognition") == "記錄" for r in its) else (tc(its[0], "PC recognition") or "N/A"))
        lk = list(dict.fromkeys(links))
        link_txt = lk[0] if len(lk) == 1 else "／".join(links)        # 每輪一樣 → 寫一次；不一樣 → 照輪次順序
        jss = [js_by.get(str(tc(r, "序號"))) for r in its]
        kv = _key_of(tid, key[1], [j for j in jss if j]) if any(jss) else ""
        for k, js in enumerate(jss, 1):                     # 12-10「全面檢查波形完整抓取」：畫面邊緣還在變
            for e in (js or {}).get("edge") or []:
                ek = (e.get("role") or e.get("model") or "", e.get("name") or "", e.get("side") or "")
                edge_by.setdefault(ek, []).append(f"Case {key[0]}" + (f" 第 {k} 輪" if loops > 1 else ""))
        rows.append([key[0], key[1], res, "".join(sym), link_txt, kv or "—"])
        row_cls.append({"FAIL": "fail", "ENV": "env", "WARN": "env"}.get(worst, ""))
    grp = {}                                               # 12-10：3 輪同樣掉碟不要列 3 行 → 「✗ Case 1 第 1、2、3 輪」
    for kind, sym_, case, k, text in att_items:
        grp.setdefault((kind, sym_, case, text), []).append(k)
    for (kind, sym_, case, text), ks in grp.items():
        rr = f" 第 {'、'.join(str(x) for x in ks)} 輪" if loops > 1 else ""
        att.append((kind, f"{sym_} Case {case}{rr}", text))

    def _grouped(lst):                                     # 一句結論也合併：「Case 1 第 1、2、3 輪（掉碟）」
        g = {}
        for case, k, why in lst:
            g.setdefault((case, why), []).append(k)
        return "、".join(f"Case {c}" + (f" 第 {'、'.join(str(x) for x in ks)} 輪" if loops > 1 else "")
                        + (f"（{w}）" if w else "") for (c, w), ks in g.items())
    fails, envs, warns = _grouped(fails), _grouped(envs), _grouped(warns)
    from . import wavecheck as WC
    for (role, nm, side), lst in edge_by.items():
        att.append(("ev", f"! {role} {nm} {side}緣沒抓完整".replace("  ", " "),
                    f"{_cut('、'.join(lst), 160)}（共 {len(lst)} 次）→ {WC.HINT_R if side == '右' else WC.HINT_L}"))
    n_force = sum(1 for r in s_rows if "強制" in col(r, "觸發方式"))
    tot = n["PASS"] + n["WARN"] + n["FAIL"] + n["ENV"]
    parts = [(False, f"判定 {tot} 個頻點，{n['PASS']} PASS" if tid == 7 else f"認碟 {tot} 次，{n['PASS']} PASS")]
    if n["WARN"]:
        parts += [(False, "；"), (True, f"WARN {n['WARN']}"), (False, "：" + _cut(warns, 160) + "（認到碟，但 AER／SMART 有錯誤計數或量測超出 designspec）")]
    if n["FAIL"]:
        parts += [(False, "；"), (True, f"DUT FAIL {n['FAIL']}"), (False, "：" + _cut(fails, 160))]
    if n["ENV"]:
        parts += [(False, "；"), (True, f"環境異常 {n['ENV']}"), (False, "：" + _cut(envs, 120) + "（不計入 DUT）")]
    if n["REC"]:
        parts.append((False, f"；N/A {n['REC']} 個（不注入／超出範圍）" if tid == 7 else f"；只記錄 {n['REC']} 次（下電／不認碟）"))
    parts.append((False, "。"))
    n7_notes = _NZ().conclusion_notes(_NZ().results_from_caps(caps)) if tid == 7 else []
    if tid == 7 and info.get("n7_stop"):                   # 0.169：打 noise 前碟不正常、救不回來 → 整輪停
        n7_notes.insert(0, str(info["n7_stop"]))
    if n7_notes:                                           # 0.157：PASS 只代表 link 沒掉，注入量不夠、Workload 沒跑要寫在結論
        parts.append((True, "注意："))
        parts.append((False, "；".join(n7_notes) + "。"))
    if not tot:
        parts = [(False, f"{len(order)} 個 case 只記錄波形，沒有認碟判定。")]
    cls = "fail" if n["FAIL"] else "warn" if n["ENV"] or n["WARN"] else "pass" if tot and n["PASS"] == tot else "na"
    if n7_notes and cls == "pass":
        cls = "warn"
    counts = [("PASS", n["PASS"], "pass"), ("WARN（AER／SMART／超出 designspec）", n["WARN"], "env"), ("DUT FAIL", n["FAIL"], "fail"),
              ("環境異常", n["ENV"], "env")]
    if n["REC"]:
        counts.append(("N/A（不注入）" if tid == 7 else "記錄（不認碟）", n["REC"], ""))
    counts.append(("強制擷取", n_force, ""))
    man = info.get("dut_manual") or {}
    drv = dict(next((((js.get("nvme") or {}).get("drives") or [None])[0] for js in reversed(caps or [])
                     if ((js.get("nvme") or {}).get("drives"))), None) or {})
    if drv.get("link"):                                    # 12-10「GEN5/4LANE」：32GT/s x4 → Gen5 x4
        from .nvmecheck import link_text, parse_link
        drv["link"] = link_text(*parse_link(drv["link"])) or drv["link"]
    dl = [" ".join(x for x in (str(man.get("model") or "").strip(), str(man.get("cap") or "").strip(),
                               str(man.get("pcba_rev") or "").strip()) if x)]
    dl += [f"FW {drv['fw']}" if drv.get("fw") else "", f"SN {drv['serial']}" if drv.get("serial") else "",
           f"PCIe {drv['link']}" if drv.get("link") else "", f"{loops} 輪" if loops > 1 else "",
           str(info.get("start") or "")[:16], f"測試人員 {man['operator']}" if str(man.get("operator") or "").strip() else ""]
    from . import __version__ as VER
    dl.append(f"ScopeWaveSaver {VER}")
    head = ["Case", "條件", "結果", ("噪訊中判定" if tid == 7 else f"{loops} 輪認碟" if loops > 1 else "認碟"), "PCIe link",
            f"關鍵實測（{loops} 輪範圍）" if loops > 1 else "關鍵實測"]
    return {"head": head, "rows": rows, "verdict_col": 2, "loops_col": 3, "title": "Test case 結果",
            "col_cls": ["c-no", "", "c-res", "c-lp", "", "c-key"], "row_cls": row_cls,
            "verdict_map": {"環境異常": "env", "記錄": ""},
            "conclusion": {"cls": cls, "parts": parts}, "counts": counts,
            "attention": att, "attention_title": "需關注（只列不是 ✓ 的）",
            "dutline": "｜".join(x for x in dl if x),
            "legend": ("✓ PASS　⚠ WARN（認到碟，AER／SMART 有錯誤計數或量測超出 designspec）　✗ DUT FAIL　"
                       + ("! 環境 ERROR（注入不到位，不計入 DUT）　— N/A（不注入／超出範圍）" if tid == 7 else
                          "! 環境異常（測試主機沒連回等，不計入 DUT）　— 下電／不認碟"))
                      + (f"　PCIe link 基準：{drv['link']}" if drv.get("link") else ""),
            "criteria": _CRIT.get(tid, "每個 case 主機重開後認到碟、link 不低於開始前＝PASS；環境異常不計入 DUT。")
            + (_rstn_crit(caps) if tid == 5 else "")
            + _spec_note(caps)
            + "WARN＝認到碟、link 正常，但 PCIe AER（本次上電後）≠ 0、SMART Media errors／Error log 增加，"
              "或這次量測超出 designspec（附錄 spec 對比表標 ⚠ 的項目；Test ID 10 各 rail 穩態超出設計範圍）（不判 FAIL）。"}


def _rstn_crit(caps):
    """0.140 Test ID 5 判定依據加一句 RSTn 設計（這輪 DUT：PJ2／EQ1 各自的 VIH／VIL、Reset 來源、release 設計）；沒有 RSTn 資料 → """""
    try:
        from . import designref as DR
        js = next((x for x in caps or [] if x.get("rstn")), None)
        if not js:
            return ""
        io = DR.rstn_io(js["rstn"].get("dut") or DR.dc_dut(_run_vin(caps)))
        return DR.rstn_io_txt(io) + (f"；release 設計：{io['rel_txt']}" if io.get("rel_txt") else "") + "。"
    except Exception:  # noqa: BLE001
        return ""


def _spec_note(caps):
    """0.116：一頁式總結的判定依據後面加一句 spec 對比結果（表格在附錄；0.177 起超出 → 該 case WARN）；沒有 → """""
    try:
        _t, kp = spec_tables(caps or [])
    except Exception:  # noqa: BLE001
        return ""
    return ("spec 對比（超出 designspec 的 case 判 WARN，不判 FAIL）：" + "；".join(f"{k[1]} {k[2]}" for k in kp) + "。") if kp else ""


def _cut(t, n):
    t = str(t or "")
    return t if len(t) <= n else t[:n - 1] + "…"


def find_report(run_dir):
    """run 資料夾裡的報告 HTML（新檔名優先，沒有就舊的 報告.html）；沒有 → None"""
    fs = [f for f in glob.glob(os.path.join(run_dir, "*.html"))]
    if not fs:
        return None
    return max(fs, key=lambda f: (os.path.basename(f) != REPORT_NAME, os.path.getmtime(f)))


def report_name(info, today=None):
    """12-10 使用者：「HTML 檔名：案子 容量 版本-test id sv item_日期」→ 同天再改：「資料夾名改為這樣
    TestID_SV Item_案子_容量_版本_日期」「HTML 也是如此 rule」→ 跟整輪資料夾同一條規則（naming.build）：
    例 TestID3_Voltage ramp_PJ2_960G_A1_20261210.html（④ DUT 欄位空的省略；溫箱多 _25C；日期 = 測試開始日）"""
    from . import naming as NM
    info = info or {}
    st = str(info.get("start") or "")
    d = re.sub(r"\D", "", st[:10])
    date = d if len(d) == 8 else (today or _dt.date.today()).strftime("%Y%m%d")
    return NM.build((info.get("arb") or {}).get("name"), info.get("dut_manual"), info.get("temp_c"), date) + ".html"


def report_path(run_dir, info):
    """0.124（12-11 使用者：「為何資料夾／html 檔名沒照 rule」：同一天再跑 → 資料夾 …_20261211_2，HTML 卻是 …_20261211.html，
    兩輪報告同名、拿出來放一起會互蓋）→ 資料夾名照規則（含同天再跑的 _2、_3）→ HTML = 資料夾名 ＋ .html；
    資料夾名不是這條規則（舊資料夾、改過名）→ 照舊 report_name(info)"""
    base = report_name(info)[:-5]
    folder = os.path.basename(os.path.normpath(run_dir))
    if folder == base or re.fullmatch(re.escape(base) + r"_\d+", folder):
        return os.path.join(run_dir, folder + ".html")
    return os.path.join(run_dir, report_name(info))


SUM_WIRING_ID = "sum-wiring"


def summary_wiring(path, page):
    """0.124（12-11 使用者：「接線圖也要附到 html 內」→ 問放哪裡 → 選「摘要頁表頭下方」：一打開就看得到）
    接線圖原本只在「完整證據附錄」（收合）的「測試環境照片」第一張，要點開附錄才看得到。
    All in Test 共用的 write_summary 沒有「摘要頁放圖」的參數，All in Test 要等本工具實機驗證完才改
    → 報告寫好後，在摘要段（#report-summary）表頭（標題＋判定、DUT／時間那一行；有資料來源提醒就排在它後面）下面
    插同一張接線圖：沿用既有的 figure.tblimg 樣式（不加 CSS、可點圖放大），圖說跟附錄同一句（envphoto.wiring_caption）；
    附錄的「測試環境照片」照舊，其他段落、表格、收合、列印都不動。這一輪沒有接線圖、已經插過 → 不插。→ True／False"""
    try:
        from u2core import envphoto as EP
        w = EP.wiring_for(page) if page else None
    except Exception:  # noqa: BLE001
        return False
    if not w or not w.get("svg"):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            doc = f.read()
    except OSError:
        return False
    if f"id='{SUM_WIRING_ID}'" in doc:
        return False
    m = re.search(r"<article id=[\"']report-summary[\"']>", doc)
    if not m:
        return False
    stop = doc.find("</article>", m.end())
    stop = len(doc) if stop < 0 else stop
    at = m.end()
    for pat in (r"\s*<div class=[\"']sum-top[\"']>.*?</div>", r"\s*<p class=[\"']sum-meta[\"']>.*?</p>",
                r"\s*<p class=[\"']summary-warning[\"']>.*?</p>"):    # 表頭三段（後兩段可能沒有）依序往後跳
        hit = re.compile(pat, re.S).match(doc, at, stop)
        if hit:
            at = hit.end()
    cap = EP.wiring_caption(w)
    src = "data:image/svg+xml;base64," + base64.b64encode(w["svg"].encode("utf-8")).decode("ascii")
    fig = (f"\n<h2>接線圖</h2><figure class='tblimg' id='{SUM_WIRING_ID}'><img src='{src}' alt='{html.escape(cap, quote=True)}'>"
           f"<figcaption>{html.escape(cap)}</figcaption></figure>")
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(doc[:at] + fig + doc[at:])
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    return True


def build(run_dir, out=None, log=None):
    """run 資料夾 → HTML 報告（檔名 report_name(info)；回傳路徑）。版面用 All in Test 共用的 u2core.htmlreport.write_summary（原樣呼叫，不改格式）。
    每一次擷取（ARB case）一段：實圖、ARB 波形、各通道波形（12-02 使用者後來要求放進來）。"""
    from u2core import htmlreport as HR
    info = {}
    try:
        with open(os.path.join(run_dir, "run_info.json"), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        pass
    if out is None:
        out = report_path(run_dir, info)                  # 12-10：檔名同資料夾規則；0.124：連同天再跑的 _2 也一樣
        stale = os.path.join(run_dir, report_name(info))  # 0.124 前在 …_2 資料夾產生的舊名報告 → 改名成新檔名（重產時蓋掉，不會留兩份）
        if os.path.normcase(stale) != os.path.normcase(out) and os.path.isfile(stale) and not os.path.exists(out):
            try:
                os.replace(stale, out)
            except OSError:
                pass
    _n, s_head, s_rows = _table_csv(os.path.join(run_dir, "summary.csv"))
    _n, t_head, t_rows = _table_csv(os.path.join(run_dir, "TestID_結果.csv"))
    r_note, r_head, r_rows = _table_csv(os.path.join(run_dir, "rail_時序整理.csv"))
    caps = []
    for js in sorted(glob.glob(os.path.join(run_dir, "[0-9][0-9][0-9][0-9]_*", "*_info.json"))):
        try:
            with open(js, encoding="utf-8") as f:
                caps.append(json.load(f))
        except (OSError, ValueError):
            pass
    idx = {h: i for i, h in enumerate(s_head)}

    def col(r, name):
        i = idx.get(name)
        return r[i] if i is not None and i < len(r) else ""
    how = [col(r, "觸發方式") for r in s_rows]
    nv = [col(r, "NVMe 判定") for r in s_rows if col(r, "NVMe 判定")]
    arb = info.get("arb") or {}
    if not info.get("test_id") and caps:
        info["test_id"] = next((j.get("test_id") for j in ((caps[0].get("arb") or {}).get("channels") or []) if j.get("test_id")), None)
    # 總判定：認盤全 OK／PC recognition 全 PASS = PASS；有異常 = FAIL；都沒有（只存波形）= N/A
    pcr = [r[6] for r in t_rows if len(r) > 6 and r[6] in ("PASS", "FAIL")]
    bad = [x for x in nv if x != "OK"] + [x for x in pcr if x == "FAIL"]
    verdict = "FAIL" if bad else ("PASS" if (nv or pcr) else "N/A")
    n_miss, n_force = how.count("未觸發（沒存波形）"), how.count("未觸發 → 強制擷取")
    cards = [("存波形", f"{len(how) - n_miss} 次", ""), ("主觸發", how.count("主觸發"), "pass" if how.count("主觸發") else ""),
             ("未觸發 → 強制擷取", n_force, "warn" if n_force else ""), ("未觸發（沒存波形）", n_miss, "fail" if n_miss else "")]
    if nv:
        cards += [("認盤 OK", nv.count("OK"), "pass"), ("認盤異常", len(nv) - nv.count("OK"), "fail" if len(nv) > nv.count("OK") else "")]
    sections = [("ARB 與擷取設定", [("ARB", arb.get("name", "—（只擷取）")), ("ARB 通道", arb.get("channel", "")),
                                   ("ARB 參數", arb.get("params", "")), ("case 數", arb.get("cases", "")),
                                   ("結束後", arb.get("end", "")), ("主觸發", info.get("trig", "")),
                                   ("時基", info.get("timebase", "")), ("Δt 參考", info.get("ref", "")),
                                   ("資料夾", run_dir)])]
    tables = []
    try:
        tid10 = _tid10_tables(caps, info, t_rows, run_dir, log)
    except Exception as e:  # noqa: BLE001
        tid10 = None
        if log:
            log(f"⚠ Test ID 10 結果表（All in Test 格式）失敗：{type(e).__name__}: {e}")
    tid7 = []
    if str(info.get("test_id") or "") == "7":        # 0.144 Test ID 7：本工具總表 ＋ All in Test Test ID 7 正式表（vinsv）
        try:
            from . import noise7 as NZ
            tid7 = NZ.report_tables(caps, log=log)
        except Exception as e:  # noqa: BLE001
            if log:
                log(f"⚠ Test ID 7 結果表失敗：{type(e).__name__}: {e}")
    if tid10:                                        # 12-07「全部對齊 All in Test」：Test ID 10 用 All in Test 同樣的表
        tables += tid10
    elif tid7:
        tables += tid7
    elif t_rows:
        tables.append(("Test ID 結果（TestID_結果.csv）", t_head, t_rows,
                       {"verdict_col": t_head.index("PC recognition") if "PC recognition" in t_head else None, "wrap": {7}}))
    try:                                             # 12-09：PCIe AER／SMART 每個 case 前後比較
        pre_h = None
        try:
            with open(os.path.join(run_dir, "nvme_開始前.json"), encoding="utf-8") as f:
                pre_h = (json.load(f) or {}).get("health")
        except (OSError, ValueError):
            pass
        ht = health_table(s_head, s_rows, t_head, t_rows, pre_h)
        if ht:
            tables.append(ht)
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ AER／SMART 前後比較表失敗：{type(e).__name__}: {e}")
    try:                                             # 0.143：溫箱／GL840／SMART 多組溫度、AEN 每個 case
        et = env_table(s_head, s_rows, t_head, t_rows)
        if et:
            tables.append(et)
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ 環境溫度表失敗：{type(e).__name__}: {e}")
    spk = []
    try:                                             # 0.116：MP5519／Reset 觸發 實測／spec 對比表（只當參考）
        spt, spk = spec_tables(caps)
        tables += spt
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ spec 對比表失敗：{type(e).__name__}: {e}")
    try:
        if str(info.get("test_id") or "") == "4":
            from . import designref as DR                   # 0.139：每個 rail 多一欄 Design spec 範圍（PJ2／EQ1）
            tables += seq_order_tables(r_head, r_rows, DR.rail_design(DR.dc_dut(_run_vin(caps))) or None)
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ Test ID 4 上／下電順序表失敗：{type(e).__name__}: {e}")
    if r_rows:                                       # CSV 有 20 欄 → 報告收成「平均（最小–最大）」一格，不用橫捲
        rh = {h: i for i, h in enumerate(r_head)}

        def cell(r, key):
            g = lambda k: r[rh[k]] if k in rh and rh[k] < len(r) else ""   # noqa: E731
            m = g(f"{key} 平均 ms")
            if m in ("", "參考"):
                return m
            lo, hi = g(f"{key} 最小 ms"), g(f"{key} 最大 ms")
            return f"{m}（{lo}～{hi}）" if lo and hi and lo != hi else m

        def cellv(r):                                # 電壓 V（12-02 使用者：「每個 rail voltage mean 值」）
            g = lambda k: r[rh[k]] if k in rh and rh[k] < len(r) else ""   # noqa: E731
            m, lo, hi = g("電壓 平均 V"), g("電壓 最小 V"), g("電壓 最大 V")
            return f"{m}（{lo}～{hi}）" if m and lo and hi and lo != hi else m
        rail_rows = [[r[0], f"{r[1]} {r[2]}", cellv(r), cell(r, "Rise time"), cell(r, "Fall time"), cell(r, "Δt 上電"), cell(r, "Δt 下電"),
                      f"{r[rh['Rise time 次數']]}／{r[rh['Fall time 次數']]}"] for r in r_rows]
        tables.append(("Rail 時序整理（電壓 V、時間 ms，平均（最小～最大））",
                       ["rail", "示波器 CH", "電壓 V", "Rise time", "Fall time", "Δt 上電", "Δt 下電", "次數 上／下"], rail_rows, {}))
    # 關鍵量測（摘要頁一眼看懂的幾句；不用讓摘要自己從 Rail 表亂抓）
    kp = []
    if nv:
        badseq = [col(r, "序號") for r in s_rows if col(r, "NVMe 判定") not in ("", "OK")]
        kp.append(("FAIL" if badseq else "PASS", "自動認碟",
                   f"{len(nv)} 次 rescan：OK {nv.count('OK')} 次" + (f"，異常 {len(badseq)} 次（序號 {'、'.join(badseq)}）" if badseq else "")))
    if t_rows and pcr:
        kp.append(("FAIL" if "FAIL" in pcr else "PASS", "PC recognition",
                   f"PASS {pcr.count('PASS')}、FAIL {pcr.count('FAIL')}"
                   + (f"、只記錄 {n_rec}" if (n_rec := sum(1 for r in t_rows if len(r) > 6 and r[6] == '記錄')) else "")
                   + (f"、N/A {len(t_rows) - len(pcr) - n_rec}" if len(t_rows) > len(pcr) + n_rec else "")))
    kp.append(("", "觸發", f"主觸發 {how.count('主觸發')} 次、強制擷取 {n_force} 次、沒存波形 {n_miss} 次"))
    if r_rows:
        rh = {h: i for i, h in enumerate(r_head)}

        def worst(key, absval=True):
            best = None
            for r in r_rows:
                try:
                    v = float(r[rh[key]])
                except (KeyError, ValueError, IndexError):
                    continue
                if best is None or (abs(v) if absval else v) > (abs(best[1]) if absval else best[1]):
                    best = (r[0], v)
            return best
        parts = []
        for key, lab in (("Rise time 平均 ms", "Rise 最慢"), ("Fall time 平均 ms", "Fall 最慢"),
                         ("Δt 上電 平均 ms", "Δt 上電最大"), ("Δt 下電 平均 ms", "Δt 下電最大")):
            w = worst(key)
            if w:
                parts.append(f"{lab} {w[0]} {w[1]:.3f} ms")
        if parts:
            kp.append(("", "Rail 時序（平均）", "；".join(parts)))
    kp += spk
    sp = os.path.join(run_dir, "summary.csv")
    end = _dt.datetime.fromtimestamp(os.path.getmtime(sp)).strftime("%Y-%m-%d %H:%M:%S") if os.path.isfile(sp) else ""
    # 12-07 使用者：標題「雙示波器 ＋ N6705 波形擷取」不要秀 → 只留 Test ID（下面一行已有 Test ID · 名稱、型號、序號）
    title = f"Test ID {info['test_id']}" if info.get("test_id") else (arb.get("name") or "波形擷取")
    title += f" · {temp_of(info)[0]:g} °C"              # 12-07 溫度點（SU-221）；沒進溫箱一律 25 °C 室溫
    cases = _cases(run_dir, caps, s_rows, col, t_rows)
    try:
        pseq = _power_seq(run_dir, caps, s_rows, col, info, HR._data_uri)
    except Exception as e:  # noqa: BLE001
        pseq = ""
        if log:
            log(f"⚠ Power Sequence 總表失敗：{type(e).__name__}: {e}")
    kw = dict(page="Dual Scope ＋ N6705", subtitle=arb.get("name") or "只擷取", verdict=verdict,
              cards=cards, sections=sections, tables=tables, notes=[r_note] if r_note else [],
              header=_header(info, caps, end), embed=True, cases=cases, key_points=kp, extra_html=pseq)
    pre_h0 = None
    try:                                              # 12-10：WARN 的 SMART 增加量第一次跟開始前比
        with open(os.path.join(run_dir, "nvme_開始前.json"), encoding="utf-8") as f:
            pre_h0 = (json.load(f) or {}).get("health")
    except (OSError, ValueError):
        pass
    sc = case_summary(t_head, t_rows, s_rows, col, caps, info, pre_h0)
    try:                                              # 0.117：這一輪的接線圖 →「測試環境照片」第一張（實拍照片接在後面）
        from . import wiringspec as WS
        WS.register(run_dir, info.get("wiring"))
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ 接線圖登記失敗：{type(e).__name__}: {e}")
    try:                                              # 12-08：一頁式總結改成「全部 case 一張表」（All in Test 0.313 起支援）
        HR.write_summary(out, title, summary_cases=sc, **kw)
    except TypeError:                                 # 舊版 All in Test 沒有 summary_cases → 照舊關鍵量測
        HR.write_summary(out, title, **kw)
    try:                                              # 0.124（12-11 使用者選「摘要頁表頭下方」）：接線圖也放摘要頁，一打開就看得到
        summary_wiring(out, kw["page"])
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"⚠ 摘要頁接線圖失敗：{type(e).__name__}: {e}")
    if log:
        log(f"📄 HTML 報告 → {out}")
    return out


def run_info(cap):
    """Capture 開始時的測試資訊 → dict（寫成 run_info.json，報告用）"""
    c = cap.cfg
    inst = {}
    fg = getattr(cap, "fg", None)                          # 0.144 Test ID 7：T3AFG（有連上才列）
    for ln in list(cap.links.values()) + ([cap.psu] if cap.psu is not None else []) + ([fg] if fg is not None and fg.up else []):
        dev = getattr(ln, "dev", None)
        inst[ln.model] = (getattr(dev, "idn", "") if dev is not None else "") or "（未連線）"
    arb = {}
    a = c.get("arb") or {}
    if a.get("chans"):
        from . import arbtpl as T
        x = a["chans"][0]
        d = T.describe(x["tpl"], x["p"])
        par = {k: v for k, v in d.items() if k not in ("template", "template_name", "test_id", "case", "case_label", "point")}
        arb = {"name": T.TPL_NAME.get(x["tpl"], x["tpl"]), "channel": f"CH{x['ch']} {x.get('label', '')}".strip(),
               "params": "　".join(f"{k}={v}" for k, v in par.items() if v not in ("", None)),
               "cases": a.get("nsweep", 1),
               "end": {"keep": "維持最後電壓", "nominal": "回到標稱 VIN"}.get(a.get("end"), "輸出 OFF")}
    nv = c.get("nvme") or {}
    return {"start": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "demo": bool(nv.get("sim")) or any(
                getattr(getattr(ln, "dev", None), "sim", False) for ln in cap.links.values()),
            "trig": c.get("trig_text", ""), "timebase": c.get("timebase_text", ""), "ref": c.get("ref", "VIN"),
            "count": c.get("count"), "arb": arb, "instruments": inst, "pc": pc_info(), "temp_c": c.get("temp_c"),
            "dut_manual": dict(c.get("dut") or {}), "wiring": c.get("wiring"),
            "nvme_host": ({"主機": nv.get("host", ""), "帳號": nv.get("user", ""), "os": dict(nv.get("host_os") or {}),
                           "自動 rescan": "開" if nv.get("auto") else "關", "預期 link": nv.get("expect") or "以第一次 OK 為基準"}
                          if nv.get("on") else None)}
