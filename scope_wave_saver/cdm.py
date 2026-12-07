# -*- coding: utf-8 -*-
"""CDM 測試（CrystalDiskMark 同條件）：測試主機 Linux／Windows 都能跑。

2026-12-06 使用者：「多一個 CDM 選單測試（Linux/Windows）」
- Windows（w2agent）：直接用 All in Test 同一個 w2agent `@cdm`（DiskSpd 跑 CDM 測項，CDM 本身也是呼叫 DiskSpd），
  串流 `@CDM_STEP` 逐項更新、最後 `@CDM_RESULT`。
- Linux（u2agent）：fio 跑相同測項（區塊大小、QD、執行緒、O_DIRECT、限制在前「測試大小」範圍、time_based），
  每項跑 N 次取最好的一次，MB/s 以 10^6 bytes/s 計（同 CDM）。
測項（同 w2agent/perftools.CDM_PROFILES）：
  Default：SEQ1M Q8T1、SEQ1M Q1T1、RND4K Q32T16、RND4K Q1T1
  NVMe SSD：SEQ1M Q8T1、SEQ128K Q32T1、RND4K Q32T16、RND4K Q1T1
寫入測試直接寫裸碟（會蓋掉資料）；Linux 端先查 lsblk，有分割區或掛載點就不寫（系統碟保護）。
讀＋寫模式：讀取前先把測試範圍循序寫滿一次（同 CDM 建測試檔），避免讀到沒寫過的 LBA 數字灌水（12-07）。
組指令、解析、判定是純函式（tests/test_cdm.py）。
"""
from __future__ import annotations

import csv
import json
import random
import re
import time

PROFILES = {
    "default": [("SEQ1M Q8T1", "1M", 8, 1, False), ("SEQ1M Q1T1", "1M", 1, 1, False),
                ("RND4K Q32T16", "4K", 32, 16, True), ("RND4K Q1T1", "4K", 1, 1, True)],
    "nvme": [("SEQ1M Q8T1", "1M", 8, 1, False), ("SEQ128K Q32T1", "128K", 32, 1, False),
             ("RND4K Q32T16", "4K", 32, 16, True), ("RND4K Q1T1", "4K", 1, 1, True)],
}
PROFILE_ZH = {"default": "Default", "nvme": "NVMe SSD"}
MODES = {"both": "讀＋寫", "read": "只讀", "write": "只寫"}
SIZES = ["512M", "1G", "2G", "4G", "8G", "16G", "32G", "64G"]
DEFAULTS = dict(profile="default", mode="both", size="1G", runs="5", dur="5", interval="5")
_DEV_RE = re.compile(r"^/dev/nvme\d+n\d+$")


class CdmError(Exception):
    pass


def check_opts(dev, profile, mode, size, runs, dur, interval):
    if not _DEV_RE.match(str(dev or "")):
        raise CdmError("測試碟要選 /dev/nvmeXnY（先在 ④ 認碟）")
    if profile not in PROFILES or mode not in MODES or size not in SIZES:
        raise CdmError("設定組／讀寫／測試大小不正確")
    try:
        runs, dur, interval = int(runs), int(dur), int(interval)
    except (TypeError, ValueError):
        raise CdmError("次數／秒數／間隔要是整數") from None
    if not (1 <= runs <= 9 and 1 <= dur <= 60 and 0 <= interval <= 60):
        raise CdmError("次數 1–9、量測秒數 1–60、間隔 0–60")
    return runs, dur, interval


def modes_of(mode):
    return ("read", "write") if mode == "both" else (mode,)


def items(profile, mode, tests=None):
    """要跑的 (測項, 讀/寫) 依 CDM 順序：每個測項先讀後寫"""
    ps = PROFILES[profile]
    idx = range(len(ps)) if tests is None else tests
    return [(ps[i][0], m) for i in idx for m in modes_of(mode)]


# ---------------------------------------------------------------- Windows（w2agent @cdm）
def win_cmd(dev, profile="default", size="1G", runs=5, dur=5, interval=5, mode="both", tests=None):
    c = f"@cdm {dev} --profile {profile} --size {size} --runs {int(runs)} --dur {int(dur)} --interval {int(interval)} --mode {mode}"
    if tests is not None:
        c += " --tests " + ",".join(str(int(i)) for i in tests)
    return c


def parse_line(line):
    """w2agent 串流一行 → ("step", {...}) / ("result", {...}) / ("diag", {...}) / ("err", 文字) / None
    @CDM_STEP <測項_底線> <read|write> <k>/<n> <MB/s> <IOPS> <延遲 µs>"""
    s = str(line or "").strip()
    if s.startswith("@CDM_STEP "):
        p = s.split()
        if len(p) >= 7:
            try:
                k, n = p[3].split("/")
                return "step", {"test": p[1].replace("_", " "), "mode": p[2], "k": int(k), "n": int(n),
                                "mbps": float(p[4]), "iops": float(p[5]), "lat_us": _f(p[6])}
            except ValueError:
                return None
    if s.startswith("@CDM_RESULT "):
        try:
            return "result", json.loads(s[len("@CDM_RESULT "):])
        except ValueError:
            return None
    if s.startswith("@CDM_DIAG "):                      # 12-07 w2agent 2.3 背後診斷（舊版 w2agent 沒有這行）
        try:
            return "diag", json.loads(s[len("@CDM_DIAG "):])
        except ValueError:
            return None
    if s.startswith("@ERR "):
        return "err", s[5:].strip()
    return None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Linux（fio）
def fio_cmd(dev, bs, qd, threads, rnd, write, dur, size):
    rw = ("rand" if rnd else "") + ("write" if write else "read")
    return (f"sudo -n fio --name=cdm --filename={dev} --direct=1 --ioengine=libaio --rw={rw} --bs={bs.lower()} "
            f"--iodepth={int(qd)} --numjobs={int(threads)} --size={size} --runtime={int(dur)} --time_based "
            f"--group_reporting --norandommap --randrepeat=0 --output-format=json")


def guard_cmd(dev):
    """寫入前檢查：裸碟沒有分割區、沒有掛載點（系統碟保護）"""
    return f"lsblk -rno TYPE,MOUNTPOINT {dev}"


def guard_ok(out):
    """lsblk 輸出 → (可以寫, 原因)"""
    lines = [ln.split() for ln in str(out or "").splitlines() if ln.strip()]
    if not lines:
        return False, "lsblk 沒有回應（找不到這顆碟？）"
    if any(p[0] == "part" for p in lines):
        return False, "這顆碟有分割區（可能是系統碟），不做寫入測試"
    if any(len(p) > 1 for p in lines):
        return False, "這顆碟有掛載點，不做寫入測試"
    return True, ""


def parse_fio(out, write):
    """fio --output-format=json → {"mbps"（10^6）, "iops", "lat_us"}；看不懂 → None"""
    txt = str(out or "")
    i = txt.find("{")
    if i < 0:
        return None
    try:
        d = json.loads(txt[i:txt.rfind("}") + 1])
        j = d["jobs"][0]["write" if write else "read"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    bw = float(j.get("bw_bytes") or (float(j.get("bw") or 0) * 1024))
    lat = (j.get("clat_ns") or j.get("lat_ns") or {}).get("mean")
    return {"mbps": bw / 1e6, "iops": float(j.get("iops") or 0), "lat_us": None if lat is None else float(lat) / 1e3}


# ---------------------------------------------------------------- 讀取前先寫滿測試範圍（12-07）
# 使用者 12-07：「CDM 在 Linux／Win11 分數會一樣？」「發現 Win11 只有一半分數」→ 實機：寫入兩邊一樣（≈ 2.74 GB/s），
# 讀取差很大，Linux SEQ1M Q8T1 讀 14.9 GB/s 已超過 Gen5 x4 實際上限 —— 讀的是「沒寫過的 LBA」（控制器不讀 NAND、直接回 0），
# 數字灌水而且跟 OS／工具行為有關。CrystalDiskMark 是先建測試檔（寫入資料）再量讀取 → 這裡照做：
# 讀取前先把測試範圍循序寫滿一次（結果不記），兩邊才都是讀真的資料。只讀模式不寫（碟上可能有資料）。
def size_bytes(size):
    m = re.match(r"^(\d+)([MG])$", str(size or ""))
    if not m:
        return 1 << 30
    return int(m.group(1)) << (20 if m.group(2) == "M" else 30)


def need_prep(mode):
    return mode == "both"


def fio_prep_cmd(dev, size):
    return (f"sudo -n fio --name=cdmprep --filename={dev} --direct=1 --ioengine=libaio --rw=write --bs=1m "
            f"--iodepth=8 --numjobs=1 --size={size} --output-format=json")


def win_prep_cmd(dev, size):
    """w2agent 沒有單獨的「寫滿」指令 → 借 @cdm 只寫 SEQ1M Q8T1 一次，秒數夠把範圍寫完至少一遍（以 1 GB/s 估）"""
    dur = min(60, max(3, -(-size_bytes(size) // 1_000_000_000) + 2))
    return f"@cdm {dev} --profile default --size {size} --runs 1 --dur {dur} --interval 0 --mode write --tests 0", dur


# ---------------------------------------------------------------- 執行
def run(host, dev, profile="default", mode="both", size="1G", runs=5, dur=5, interval=5, tests=None,
        on_step=None, stop=None, log=None, info=None):
    """跑 CDM → [{"test", "mode", "mbps", "iops", "lat_us"}]（每項取 MB/s 最好的一次）。
    host：nvmehost.AgentNvme（Windows → @cdm 串流；Linux → fio）或 SimHost（示範）；
    on_step(test, mode, k, n, 這次的結果, 目前最好)；stop = threading.Event；
    info（dict）：Windows 的 @CDM_RESULT 有型號／序號／韌體時填進去（碟機資訊，④ 沒認碟也有）"""
    runs, dur, interval = check_opts(dev, profile, mode, size, runs, dur, interval)
    say = log or (lambda *_: None)
    if getattr(host, "sim", False) or host.__class__.__name__ == "SimHost":
        return _run_sim(profile, mode, runs, tests, on_step, stop)
    if getattr(host, "is_windows", False):
        return _run_win(host, dev, profile, mode, size, runs, dur, interval, tests, on_step, stop, say, info)
    return _run_linux(host, dev, profile, mode, size, runs, dur, interval, tests, on_step, stop, say)


def _run_win(host, dev, profile, mode, size, runs, dur, interval, tests, on_step, stop, say, info=None):
    import threading
    cmd = win_cmd(dev, profile, size, runs, dur, interval, mode, tests)
    say(f"CDM（Win11 · w2agent DiskSpd）：{cmd}")
    best, res, errs, buf, diag = {}, {}, [], [""], {}

    def on_text(t):
        buf[0] += t
        while "\n" in buf[0]:
            line, buf[0] = buf[0].split("\n", 1)
            r = parse_line(line)
            if r is None:
                continue
            kind, v = r
            if kind == "step":
                key = (v["test"], v["mode"])
                if v["mbps"] > (best.get(key) or {}).get("mbps", -1):
                    best[key] = {"test": v["test"], "mode": v["mode"], "mbps": v["mbps"], "iops": v["iops"],
                                 "lat_us": v["lat_us"]}
                if on_step:
                    on_step(v["test"], v["mode"], v["k"], v["n"], v, best[key])
            elif kind == "result":
                res.update(v)
            elif kind == "diag":                           # 12-07 使用者：「背後診斷就好」→ 記錄框一行＋CSV／複製文字一列
                diag.update(v)
                say(("🔎 背後診斷：" if v.get("verdict") == "ok" else "⚠ 背後診斷：") + str(v.get("text", "")))
            else:
                errs.append(v)
    ev = stop if stop is not None else threading.Event()
    if need_prep(mode):
        pc, pdur = win_prep_cmd(dev, size)
        say(f"CDM 準備：先把前 {size} 寫滿一次（同 CrystalDiskMark 建測試檔；結果不記）：{pc}")
        perr = []
        host.h.stream(pc, lambda t: perr.extend(ln[5:].strip() for ln in str(t).splitlines() if ln.startswith("@ERR ")),
                      ev, timeout=pdur + 120, idle_s=300.0)
        if perr:
            raise CdmError("準備（寫滿測試範圍）失敗：" + "；".join(perr)[:300])
        if ev.is_set():
            return []
    n = len(items(profile, mode, tests))
    rc = host.h.stream(cmd, on_text, ev, timeout=n * runs * (dur + interval + 15) + 180, idle_s=300.0)
    on_text("\n")
    if errs and not res:
        raise CdmError("；".join(errs)[:300])
    if info is not None:
        info.update({k: str(res[x]) for k, x in (("型號", "model"), ("序號", "serial"), ("韌體", "fw")) if res.get(x)})
        dg = diag or res.get("diag") or {}
        if dg.get("text"):
            info["背後診斷"] = str(dg["text"])
    rows = res.get("results") or list(best.values())
    if not rows and not (stop is not None and stop.is_set()):
        raise CdmError(f"沒有 CDM 結果（rc={rc}）")
    return [{"test": r.get("test"), "mode": r.get("mode"), "mbps": _f(r.get("mbps")), "iops": _f(r.get("iops")),
             "lat_us": _f(r.get("lat_us"))} for r in rows]


def _run_linux(host, dev, profile, mode, size, runs, dur, interval, tests, on_step, stop, say):
    ps = {p[0]: p for p in PROFILES[profile]}
    todo = items(profile, mode, tests)
    if any(m == "write" for _t, m in todo):
        _rc, out, _e = host.run(guard_cmd(dev), timeout=20)
        ok, why = guard_ok(out)
        if not ok:
            raise CdmError(f"{dev}：{why}")
    say(f"CDM（Linux · fio，CDM 同條件）：{dev}，{PROFILE_ZH[profile]}，{MODES[mode]}，{size}，{runs} 次 × {dur} s")
    if need_prep(mode):
        say(f"CDM 準備：先把前 {size} 寫滿一次（同 CrystalDiskMark 建測試檔；結果不記）")
        rc, out, _e = host.run(fio_prep_cmd(dev, size), timeout=max(120, size_bytes(size) // 200_000_000 + 60))
        if parse_fio(out, True) is None:
            tail = str(out or "").strip().splitlines()[-1:] or [""]
            raise CdmError(f"準備（寫滿測試範圍）失敗（rc={rc}）{tail[0][:160]}")
    rows = []
    for test, m in todo:
        _name, bs, qd, th, rnd = ps[test]
        best = None
        for k in range(1, runs + 1):
            if stop is not None and stop.is_set():
                return rows
            rc, out, _e = host.run(fio_cmd(dev, bs, qd, th, rnd, m == "write", dur, size), timeout=dur + 90)
            r = parse_fio(out, m == "write")
            if r is None:
                tail = str(out or "").strip().splitlines()[-1:] or [""]
                raise CdmError(f"{test} {m}：fio 沒有結果（rc={rc}）{tail[0][:160]}")
            if best is None or r["mbps"] > best["mbps"]:
                best = dict(r, test=test, mode=m)
            if on_step:
                on_step(test, m, k, runs, r, best)
            if interval and (k < runs or (test, m) != todo[-1]):
                _sleep(stop, interval)
        rows.append(best)
    return rows


def _sleep(stop, s):
    t = time.time() + s
    while time.time() < t:
        if stop is not None and stop.is_set():
            return
        time.sleep(0.1)


_SIM = {"SEQ1M Q8T1": (7000, 6500), "SEQ1M Q1T1": (3200, 3000), "SEQ128K Q32T1": (6800, 6300),
        "RND4K Q32T16": (2600, 2200), "RND4K Q1T1": (85, 300)}


def _run_sim(profile, mode, runs, tests, on_step, stop):
    rows = []
    for test, m in items(profile, mode, tests):
        bs = 4096 if "4K" in test else (131072 if "128K" in test else 1048576)
        best = None
        for k in range(1, runs + 1):
            if stop is not None and stop.is_set():
                return rows
            mb = _SIM[test][m == "write"] * random.uniform(0.95, 1.0)
            r = {"mbps": mb, "iops": mb * 1e6 / bs, "lat_us": 1e6 / max(1.0, mb * 1e6 / bs)}
            if best is None or r["mbps"] > best["mbps"]:
                best = dict(r, test=test, mode=m)
            if on_step:
                on_step(test, m, k, runs, r, best)
            time.sleep(0.02)
        rows.append(best)
    return rows


# ---------------------------------------------------------------- 輸出
def fmt(v, unit="MB/s"):
    if v is None:
        return "—"
    return f"{v:,.2f}" if unit != "IOPS" else f"{v:,.0f}"


def save_csv(path, rows, meta):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        for k, v in meta.items():
            w.writerow([k, v])
        w.writerow([])
        w.writerow(["測項", "讀／寫", "MB/s", "IOPS", "平均延遲 µs"])
        for r in rows:
            w.writerow([r["test"], "讀" if r["mode"] == "read" else "寫", _r(r["mbps"], 2), _r(r["iops"], 1),
                        _r(r["lat_us"], 2)])
    return path


def _r(v, n):
    return "" if v is None else round(v, n)


def text(rows, meta):
    """「複製文字」：一段可貼報告／信件的純文字（同 CDM 的 Copy）"""
    out = [f"{k}: {v}" for k, v in meta.items()]
    out.append("")
    for r in rows:
        out.append(f"{'Read ' if r['mode'] == 'read' else 'Write'} {r['test']:<14} {fmt(r['mbps']):>10} MB/s "
                   f"[{fmt(r['iops'], 'IOPS'):>10} IOPS] <{fmt(r['lat_us']):>9} us>")
    return "\n".join(out)
