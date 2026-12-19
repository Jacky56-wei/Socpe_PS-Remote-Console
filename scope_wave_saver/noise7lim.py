# -*- coding: utf-8 -*-
"""Test ID 7 加大找極限（0.182，12-19 使用者：「可先用50mv 打 pass 後再加大」「測極限在哪」）

每個頻點先用第一級（預設 50 mVpp）做完整測試；碟正常 → noise 不關，一級一級加大，每級跑 Workload、量 VIN、查 PCIe link／SMART。
停下來的原因分清楚：
  碟   — 掉碟、link 降速／降寬、fio 讀寫錯誤 → 這才是碟的極限
  設備 — T3AFG 到上限、VIN 碰到保護範圍 → 碟至少承受到最後那個值，真正的極限還不知道
  填完 — 填的每一級都打完，碟都正常
  環境 — 沒認碟、fio 沒跑起來 → 這個頻點的極限沒測完
VIN 保護（±5 %；Workload 低邊 −10 %）和 T3AFG 上限 2 Vpp 都不放寬。"""
from __future__ import annotations

import re
import time

from . import noise7 as NZ

DRIVE, EQUIP, DONE, ENV = "碟", "設備", "填完", "環境"
SECS_DEF = 30.0                 # 每級停多久：工具預設，非規範值
SAME = 1.03                     # 跟上一級差不到 3 %（= 補償的到位誤差）→ 沒有真的加大


def levels(p):
    """「找極限 mVpp」→ 由小到大的各級；空白、N6705 供電、空載校正、補償關掉或打到最大 → []"""
    if not NZ.rb_vin(p) or not NZ.comp_on(p) or NZ.comp_max(p):
        return []
    out, ov = set(), NZ._over_mv(p, "fgen")                 # 有填「T3AFG Vpp mV」→ 第一級用它，只做比它大的
    for t in re.split(r"[/,，、;；\s]+", str((p or {}).get("lim_mv") or "")):
        v = NZ.num(re.sub(r"(?i)mv(pp)?$", "", t.strip()), None) if t.strip() else None
        if v and v > 0:
            out.add(float(v))
    if ov and out:
        out = {float(ov)} | {v for v in out if v > ov}
    return sorted(out)


def secs(p):
    v = NZ.num((p or {}).get("lim_s"), SECS_DEF)
    return min(max(float(v if v is not None else SECS_DEF), 0.0), 3600.0)


def line(p):
    """② 參數說明接在補償後面的一句"""
    lv = levels(p)
    if len(lv) < 2:
        return ""
    return (f"；{lv[0]:g} mVpp 碟正常 → 一級一級加大（{'／'.join(f'{v:g}' for v in lv[1:])} mVpp，每級 {secs(p):g} s）找極限，"
            "碟掉或設備到頂就停")


def _link(cap, seq, prog, why):
    """噪訊中認碟（只看、不救）→ (link_rec, 顯示, 說明, 認碟結果)"""
    if cap._nv is None or not cap._nv.enabled:
        return NZ.NA, NZ.NA, "沒有啟用自動認碟（④）", None
    cap._nvme_kick(seq, why, 0.0)
    nv = cap._nvme_collect(seq, prog, gate=False)
    return (*NZ.link_verdict(nv), nv)


def _level(cap, st, x, prog, seq, tag):
    """這一級的 mVpp 已經調好 → 跑 Workload、停留、查 link → (None=正常／碟／環境／設備, 原因)；量到的值寫進 x"""
    from .capture import Stopped
    host, err, wl, bad = None, [], False, ""
    t0, want = time.monotonic(), secs(st["p"])
    if st.get("live_bad"):
        return DRIVE, f"掉碟（{st['live_bad']}）"
    try:
        if st.get("wl"):
            host, wl, why = NZ.wl_begin(cap)
            if not wl:                                      # fio 起不來：先看是不是碟掉了
                rec, disp, note, _nv = _link(cap, seq, prog, f"找極限 {x['target_mv']:g} mVpp")
                return (DRIVE, note) if rec == "FAIL" else (ENV, f"Workload 沒跑起來：{why}")
            if cap.stop_evt.wait(NZ.WARMUP_S):
                raise Stopped()
            t, y = NZ._cal_shot(cap, seq, NZ.VIN_CH, "VIN")
            x["wl_mv"] = round(NZ.inj_vpp(t, y, x["freq_hz"]) or 0.0, 1) or None
            x["vin_wl"] = [round(float(y.min()), 3), round(float(y.mean()), 3), round(float(y.max()), 3)]
            NZ.rb_vin_check(st, {"VIN": (t, y)}, wl=True)
        while time.monotonic() - t0 < want and not st.get("live_bad"):
            prog("waiting", msg=f"{tag}：找極限 {x['meas_mv']:.0f} mVpp，{time.monotonic() - t0:.0f}／{want:g} s")
            if cap.stop_evt.wait(min(1.0, max(0.05, want - (time.monotonic() - t0)))):
                raise Stopped()
        rec, x["link"], note, nv = _link(cap, seq, prog, f"找極限 {x['target_mv']:g} mVpp（主機開著）")
        x["temp"], x["hot"] = NZ.ssd_heat(nv)
    except NZ.VinOut as e:
        return EQUIP, str(e).split("：", 1)[-1]
    finally:
        if wl:
            x["perf"], x["perf_note"] = NZ.wl_stop(host, err)
        x["s"] = round(time.monotonic() - t0, 1)
    if st.get("live_bad"):
        bad = f"掉碟（{st['live_bad']}）"
    elif rec == "FAIL":
        bad = note
    elif err:
        bad = f"fio {err[0]}"
    if bad:
        return DRIVE, bad
    if rec == NZ.NA:
        return ENV, note
    if wl and not x["perf"]:
        return ENV, f"讀不到 fio 結果（{x['perf_note']}）"
    return None, ""


def run(cap, st, case, res, nvme_res, prog, seq, tag):
    """第一級測完（noise 還開著）→ 一級一級加大；結果寫進 res["limit"]。碟掉了不在這裡救，關 noise 後照原本流程認碟"""
    lv, cm, f = levels(st["p"]), res.get("comp") or {}, case["freq_hz"]
    L = res["limit"] = {"levels": lv, "spec_mv": NZ.m2_vpp(f), "steps": [], "ok_mv": None, "end": "", "why": ""}

    def end(kind, why):
        L["end"], L["why"] = kind, why
        cap.log(f"〰 第 {seq} 次 {tag} · {text(L)}")
    rec, _disp, note = NZ.link_verdict(nvme_res)
    v0 = res.get("vin_inj_mv")
    if st.get("live_bad") or rec == "FAIL":
        L["bad_mv"], L["bad_tgt"] = v0, lv[0]
        return end(DRIVE, f"第一級就不正常：{note if rec == 'FAIL' else st['live_bad']}")
    if rec != "PASS":
        return end(ENV, note)
    if not v0:
        return end(ENV, "VIN 量不到")
    L["ok_mv"] = round(v0, 1)
    if cm.get("stop"):                                     # 第一級補償就到頂 → 再加也上不去
        return end(EQUIP, cm["stop"])
    out, last = float(cm.get("out_v") or res["fg_out_v"]), float((cm.get("steps") or [{}])[-1].get("meas_mv") or v0)
    for k, v in enumerate(lv[1:], 1):
        if v <= last * SAME:
            continue
        try:
            out, good, _tr, stop = NZ.comp_to(cap, st, case, v, out, prog, seq, f"{tag} 找極限 {v:g} mVpp")
        except NZ.VinOut as e:
            return end(EQUIP, str(e).split("：", 1)[-1])
        if st.get("live_bad"):                             # 加大途中就掉：量到多少不準，照最後一次記
            L["bad_mv"], L["bad_tgt"] = (_tr[-1]["meas_mv"] if _tr else None), v
            return end(DRIVE, f"加大途中掉碟（{st['live_bad']}）")
        if good is None or good["meas_mv"] <= last * SAME:
            return end(EQUIP, stop or "VIN 上不去")
        x = {"k": k, "freq_hz": f, "target_mv": v, "meas_mv": good["meas_mv"], "out_v": out, "vin": [good["min_v"], good["max_v"]], "thd": good.get("thd")}
        L["steps"].append(x)
        kind, why = _level(cap, st, x, prog, seq, tag)
        x["bad"], x["why"] = kind or "", why
        pk = NZ.wl_side({"wl_perf": x.get("perf")}) if x.get("perf") else None
        cap.log(f"〰 第 {seq} 次 {tag} · 找極限 {v:g} mVpp：VIN 實測 {x['meas_mv']:.0f} mVpp（T3AFG {out * 1e3:.0f} mVpp）"
                + (f"，{pk.capitalize()} {x['perf'][pk]:.0f} MB/s" if pk else "") + f" → {'碟正常' if not kind else f'{kind}：{why}'}")
        if kind:
            if kind == DRIVE:
                L["bad_mv"], L["bad_tgt"] = x["meas_mv"], v
            return end(kind, why)
        last = x["meas_mv"]
        L["ok_mv"] = round(last, 1)
        if stop:
            return end(EQUIP, stop)
    return end(DONE, f"填的最大 {lv[-1]:g} mVpp 打完，碟都正常")


def cycle(res, cyc, note):
    """關 noise 後的認碟結果：有加大過 → 那是最後一級造成的，不算第一級 FAIL（改記成極限）→ (cycle_rec, 說明)"""
    L = (res or {}).get("limit") or {}
    if cyc != "FAIL" or not (L.get("steps") or L.get("bad_tgt")) or L.get("bad_tgt") == (L.get("levels") or [None])[0]:
        return cyc, note
    if L["end"] != DRIVE:                                  # 停在最後一級時還正常，關 noise 後才認不到
        x = L["steps"][-1]
        x["bad"], x["why"] = DRIVE, f"關 noise 後 {note}"
        prev = [s["meas_mv"] for s in L["steps"][:-1]]
        L.update(end=DRIVE, why=x["why"], bad_mv=x["meas_mv"], bad_tgt=x["target_mv"],
                 ok_mv=round(prev[-1], 1) if prev else (res.get("vin_inj_mv") and round(res["vin_inj_mv"], 1)))
    return NZ.NA, f"加大到 {L['bad_tgt']:g} mVpp 後：{note}"


def text(L):
    """一句話結論"""
    if not L or not L.get("end"):
        return ""
    ok, e = L.get("ok_mv"), L["end"]
    okt = f"碟到 {ok:.0f} mVpp 都正常" if ok else "沒有正常的一級"
    if e == DRIVE:
        bad = L.get("bad_mv") or L.get("bad_tgt")
        return f"碟的極限：{bad:.0f} mVpp 不正常（{L['why']}），" + (f"最後正常 {ok:.0f} mVpp" if ok else okt)
    if e == EQUIP:
        return f"設備先到頂：{okt}，再上去打不到（{L['why']}）"
    if e == DONE:
        return f"{okt}（填的級數打完，還沒到極限）"
    return f"極限沒測完：{okt}；{L['why']}"


def verdict(res):
    """→ (FAIL 原因 or '', 說明)：碟在內部目標以內就掉 = FAIL；超過目標才掉 = 極限，只記錄。第一級就掉的由原本判定寫"""
    L = (res or {}).get("limit") or {}
    if not L.get("end"):
        return "", ""
    bad, spec = L.get("bad_tgt"), L.get("spec_mv") or 0
    if L["end"] == DRIVE and bad and bad > L["levels"][0] and bad <= spec:
        return f"加大到 {bad:g} mVpp（內部目標 {spec:g} mVpp 以內）碟不正常：{L['why']}", text(L)
    return "", text(L)


def spec_text(L):
    """跟內部目標比"""
    s, ok = L.get("spec_mv"), L.get("ok_mv") or 0
    if not s:
        return NZ.NA
    if ok >= s / SAME:
        return f"有到 {s:g}"
    return f"碟不到 {s:g}" if L.get("end") == DRIVE else f"設備打不到 {s:g}" if L.get("end") == EQUIP else f"沒測到 {s:g}"


def key(n7s):
    """首頁「關鍵實測」：「極限 ≥121 mVpp（設備先到頂）」／「極限 121 mVpp（150 不正常）」；同頻點多輪取最小"""
    Ls = [x["limit"] for x in n7s or [] if (x.get("limit") or {}).get("end") and x["limit"].get("ok_mv")]
    if not Ls:
        return ""
    L = min((x for x in Ls if x["end"] == DRIVE), key=lambda x: x["ok_mv"], default=None)
    if L:
        return f"極限 {L['ok_mv']:.0f} mVpp（{L.get('bad_mv') or L['bad_tgt']:.0f} 不正常）"
    L = min(Ls, key=lambda x: x["ok_mv"])
    return f"碟至少承受 {L['ok_mv']:.0f} mVpp（{END_TXT[L['end']]}）"


def conclusion(results):
    """報告結論：碟真的不正常的頻點列出來；其他只說是設備打不上去，不能當成碟的極限"""
    by = {}
    for r in results or []:
        L = r.get("limit") or {}
        if L.get("end"):
            by.setdefault(L["end"], []).append((r.get("freq_label"), L))
    out = []
    if by.get(DRIVE):
        out.append("找到碟極限的頻點：" + "、".join(f"{f}（正常到 {L['ok_mv'] or 0:.0f}、{L.get('bad_mv') or L['bad_tgt']:.0f} mVpp 不正常）" for f, L in by[DRIVE]))
    for k, t in ((EQUIP, "設備先到頂、碟還正常"), (DONE, "填的級數打完、碟還正常"), (ENV, "極限沒測完")):
        if by.get(k):
            v = [L["ok_mv"] for _f, L in by[k] if L.get("ok_mv")]
            out.append(f"{t}的有 {len(by[k])} 點" + (f"（碟至少承受 {min(v):.0f}–{max(v):.0f} mVpp，看「加大找極限」表）" if v else ""))
    return out


HEAD = ["Case", "Frequency", "碟正常到 mVpp", "停在哪", "不正常的那級 mVpp", "內部目標", "停的原因"]
STEP_HEAD = ["Case", "Frequency", "這級 mVpp", "VIN 實測 mVpp", "Workload 時 mVpp", "T3AFG mVpp", "VIN 最低–最高 V", "PCIe link", "效能 MB/s", "碟溫 °C", "結果"]
END_TXT = {DRIVE: "碟的極限", EQUIP: "設備先到頂", DONE: "級數打完", ENV: "沒測完"}


def tables(results):
    """報告兩張表：極限總表（一個頻點一列）、每一級明細 → [(標題, 表頭, 列, 選項)]；沒做 → []"""
    rs = [r for r in results or [] if (r.get("limit") or {}).get("end")]
    if not rs:
        return []
    SV, rows, det = NZ._SV(), [], []
    for r in rs:
        L, c = r["limit"], f"{int(r['case']):02d}" if r.get("case") is not None else NZ.NA
        fq = SV.id7_freq_text(r.get("freq_hz"), r.get("freq_label"))
        bad = L.get("bad_mv") or L.get("bad_tgt")
        rows.append([c, fq, f"{L['ok_mv']:.0f}" if L.get("ok_mv") else "—", END_TXT.get(L["end"], L["end"]),
                     f"{bad:.0f}" if bad and L["end"] == DRIVE else "—", spec_text(L), L.get("why") or ""])
        for x in L.get("steps") or []:
            k = NZ.wl_side({"wl_perf": x.get("perf")}) if x.get("perf") else None
            w = x.get("vin_wl") or x.get("vin") or []
            det.append([c, fq, f"{x['target_mv']:g}", f"{x['meas_mv']:.0f}", f"{x['wl_mv']:.0f}" if x.get("wl_mv") else "—", f"{x['out_v'] * 1e3:.0f}",
                        f"{w[0]:.3f}–{w[-1]:.3f}" if w else "—", x.get("link") or "—", f"{k.capitalize()} {x['perf'][k]:.0f}" if k else "—",
                        f"{x['temp']:g}" if x.get("temp") is not None else "—", "碟正常" if not x.get("bad") else f"{END_TXT[x['bad']]}：{x.get('why') or ''}"])
    out = [("Test ID 7 · 加大找極限（第一級完整測試後一級一級加大；「設備先到頂」= 碟還正常、打不上去，碟真正的極限更高；內部目標還沒有 Dell MRD）",
            list(HEAD), rows, {"wrap": {6}})]
    if det:
        out.append(("Test ID 7 · 加大找極限每一級明細（VIN 實測 = 加 Workload 前的注入成分；只記錄）", list(STEP_HEAD), det, {"wrap": {10}}))
    return out
