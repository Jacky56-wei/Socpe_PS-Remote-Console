# -*- coding: utf-8 -*-
"""測試主機 NVMe rescan ＋ 認碟（選用，預設關閉）。

2026-12-02 使用者：「這裡用 w2agent」「OS 自動連線」→ 不再自己 SSH；測試主機由 All in Test 共用的 u2core.pclink
開程式自動連線（Windows w2agent／Linux u2agent），這裡只負責送指令（AgentNvme）：
  · Windows（w2agent）：@rescan（pnputil /scan-devices）→ `nvme list -o json`（w2agent 的 nvme-cli 子集）＋ @nvme_link（BDF／link）
    ＋ `nvme smart-log`；rescan 前先 remove → @remove_rescan nvmeK（系統碟／使用中 w2agent 會擋）
  · Linux（u2agent）：echo 1 > /sys/bus/pci/rescan → `nvme list -o json`；沒有 nvme-cli → /sys/class/nvme ＋ lsblk；
    BDF／link 從 /sys 與 `lspci -vv`
列出每顆：裝置節點 /dev/nvmeXn1、型號、序號、容量、韌體、PCIe BDF、連結速度／寬度。示範模式回傳模擬資料（SimHost）。
"""
from __future__ import annotations

import json
import re
import shlex
import time

RESCAN_CMD = "echo 1 | sudo -n tee /sys/bus/pci/rescan >/dev/null"
LIST_JSON_CMD = "nvme list -o json 2>/dev/null || sudo -n nvme list -o json 2>/dev/null"
SYSFS_CMD = r"""
python3 - << 'PY'
import os, json, subprocess
def rd(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except Exception:
        return ""
out = []
base = "/sys/class/nvme"
if os.path.isdir(base):
    for name in sorted(os.listdir(base)):
        d = os.path.join(base, name)
        if not os.path.isdir(d):
            continue
        dev = d
        # BDF: .../devices/pci.../0000:01:00.0/nvme/nvme0
        bdf = ""
        try:
            real = os.path.realpath(os.path.join(d, "device"))
            for p in real.split(os.sep):
                if re_bdf.match(p):
                    bdf = p
        except Exception:
            pass
        ns, cap = "", ""
        for n in sorted(os.listdir("/sys/class/block")) if os.path.isdir("/sys/class/block") else []:
            if n.startswith(name + "n"):
                ns = "/dev/" + n
                sz = rd(f"/sys/class/block/{n}/size")
                try:
                    cap = str(int(sz) * 512) if sz else ""
                except ValueError:
                    cap = ""
                break
        speed = rd(os.path.join(d, "device", "current_link_speed"))
        width = rd(os.path.join(d, "device", "current_link_width"))
        link = " ".join(x for x in (speed, f"x{width}" if width and not width.startswith("x") else width) if x)
        out.append({"ctrl": name, "dev": ns or f"/dev/{name}n1", "model": rd(os.path.join(d, "model")),
                    "serial": rd(os.path.join(d, "serial")), "fw": rd(os.path.join(d, "firmware_rev")),
                    "capacity_b": cap, "bdf": bdf, "link": link, "src": "sysfs"})
print(json.dumps(out, ensure_ascii=False))
PY
""".replace("re_bdf", "__import__('re').compile(r'^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\\.[0-9a-fA-F]$')")

LSBLK_CMD = "lsblk -b -dn -o NAME,SIZE,TYPE 2>/dev/null | awk '$1 ~ /^nvme/ {print $1, $2, $3}'"
LSPCI_CMD = "lspci -D -vv 2>/dev/null | awk 'BEGIN{RS=\"\\n\\\\n\"} /Non-Volatile memory|NVMe|Non-Volatile Memory/ {print}'"

SIM_DRIVES = [
    {"dev": "/dev/nvme0n1", "model": "DEMO SSD 3840GB", "serial": "SIM-NVME-0001",
     "capacity": "3,840,755,982,336 bytes（3.84 TB）", "capacity_b": 3_840_755_982_336,
     "fw": "1.00", "bdf": "0000:01:00.0", "link": "32GT/s x4", "src": "模擬"},
]


def fmt_bytes(b):
    try:
        b = int(b)
    except (TypeError, ValueError):
        return ""
    if b <= 0:
        return ""
    if b >= 1e12:
        return f"{b:,} bytes（{b / 1e12:.2f} TB）"
    return f"{b:,} bytes（{b / 1e9:.2f} GB）"


def parse_nvme_list(text):
    """nvme list -o json（1.x Devices[] 或 2.x 巢狀）→ list of drive dicts（全部裝置）"""
    try:
        j = json.loads(text)
    except Exception:  # noqa: BLE001
        return []
    found = []

    def walk(o, ctx):
        if isinstance(o, dict):
            c = dict(ctx)
            for k_src, k in (("ModelNumber", "model"), ("SerialNumber", "serial"), ("Firmware", "fw"),
                             ("FirmwareRevision", "fw")):
                if o.get(k_src):
                    c[k] = str(o[k_src]).strip()
            path = o.get("DevicePath") or o.get("NameSpace") or o.get("Namespace")
            if isinstance(path, str) and path.strip():
                c["dev"] = path.strip() if path.startswith("/dev/") else f"/dev/{path.strip().lstrip('/')}"
            if "PhysicalSize" in o:
                try:
                    c["capacity_b"] = int(o["PhysicalSize"])
                except (TypeError, ValueError):
                    pass
            if c.get("dev") or c.get("model") or c.get("serial"):
                if "PhysicalSize" in o or c.get("dev"):
                    found.append(dict(c))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v, c)
        elif isinstance(o, list):
            for v in o:
                walk(v, ctx)

    walk(j, {})
    # 去重：同一個 DevicePath 只留一筆（較完整的）
    by = {}
    for d in found:
        k = d.get("dev") or d.get("serial") or d.get("model") or str(len(by))
        old = by.get(k)
        if old is None or len(d) >= len(old):
            d.setdefault("src", "nvme list -o json")
            if d.get("capacity_b") and not d.get("capacity"):
                d["capacity"] = fmt_bytes(d["capacity_b"])
            by[k] = d
    return list(by.values())


def parse_sysfs_json(text):
    try:
        rows = json.loads(text)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in rows or []:
        d = dict(r)
        if d.get("capacity_b") and not d.get("capacity"):
            d["capacity"] = fmt_bytes(d["capacity_b"])
        d.setdefault("src", "sysfs")
        out.append(d)
    return out


def parse_lspci(text):
    """lspci -D -vv 片段 → {bdf: 'Speed x Width'}"""
    links = {}
    cur = None
    for line in str(text or "").splitlines():
        m = re.match(r"^([0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F])\s", line)
        if m:
            cur = m.group(1)
            continue
        if cur and "LnkSta:" in line:
            sp = re.search(r"Speed\s+([^,]+)", line)
            wd = re.search(r"Width\s+(x\d+)", line)
            parts = []
            if sp:
                parts.append(sp.group(1).strip())
            if wd:
                parts.append(wd.group(1).strip())
            if parts:
                links[cur] = " ".join(parts)
    return links


class NvmeError(RuntimeError):
    pass


class SimHost:
    """示範：不連 SSH，rescan 後回傳模擬 NVMe；探詢回傳模擬主機名稱／核心。

    scenario（自動 rescan 示範用）：ok / drop（一直沒認到）/ late（前 2 次列舉沒有，之後出現）/
    down_speed（Gen5→Gen3）/ down_width（x4→x2）/ smart（critical_warning=0x04）。
    """

    def __init__(self, scenario="ok"):
        self.scenario = scenario or "ok"
        self.polls = 0

    def close(self):
        pass

    def run(self, cmd, timeout=30):
        return 0, "", ""

    def sim_drives(self):
        self.polls += 1
        sc = self.scenario
        if sc == "drop" or (sc == "late" and self.polls <= 2):
            return []
        rows = [dict(x) for x in SIM_DRIVES]
        if sc == "down_speed":
            rows[0]["link"] = "8GT/s x4"
        elif sc == "down_width":
            rows[0]["link"] = "32GT/s x2"
        elif sc == "smart":
            rows[0]["smart_cw"] = 4
        else:
            rows[0]["smart_cw"] = 0
        return rows


class AgentNvme:
    """測試主機 agent（All in Test 共用的 u2core.pclink 連線：Windows w2agent／Linux u2agent）→ run()/close() 介面。
    2026-12-02 使用者：「這裡用 w2agent」「OS 自動連線」→ 不再自己 SSH；連線由 pclink 背景自動連（ETH 優先、USB 序列、
    Token 配對，跟 All in Test 同一份設定 shared.json）。"""

    def __init__(self, link):
        self.link = link
        self.h = link.host()                       # 沒連上 → pclink 會先試連一次，失敗丟例外

    @property
    def is_windows(self):
        try:
            return bool(self.h.is_windows())
        except Exception:  # noqa: BLE001
            return False

    def close(self):                                # 共用連線，不關
        pass

    def run(self, cmd, timeout=30):
        r = self.h.run(cmd, timeout=timeout)
        out = str(getattr(r, "out", "") or "")
        if out.startswith("AGENT:"):
            raise NvmeError("測試主機 agent：" + out[6:].strip()[:200])
        return getattr(r, "rc", None), out, ""


def agent_host(link):
    """pclink 連線 → AgentNvme；還沒連線 → NvmeError（中文原因）"""
    if link is None:
        raise NvmeError("測試主機沒有連線（w2agent／u2agent）")
    try:
        return AgentNvme(link)
    except NvmeError:
        raise
    except Exception as e:  # noqa: BLE001
        raise NvmeError(f"測試主機沒有連線（w2agent／u2agent）：{str(e).splitlines()[0][:160] if str(e) else type(e).__name__}") from e


def _win(host):
    return bool(getattr(host, "is_windows", False))


_WLINK_RE = re.compile(r"^(nvme\d+)\s*\((?:[^,]*),\s*([^)]*)\):\s*([^（(]+)")


def parse_win_link(text):
    """w2agent @nvme_link：「nvme0 (PhysicalDrive1, 0000:01:00.0): 16GT/s x4（最大 32GT/s x4）」→ {ctrl: (bdf, link)}"""
    out = {}
    for line in str(text or "").splitlines():
        m = _WLINK_RE.match(line.strip())
        if m:
            bdf = m.group(2).strip()
            link = m.group(3).strip()
            out[m.group(1)] = ("" if bdf in ("-", "None", "") else bdf, "" if "未取得" in link else link)
    return out


_BDF_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F]$")


def rescan(host, wait_s=2.0, remove_bdfs=None):
    """PCIe rescan，然後稍等列舉。remove_bdfs：rescan 前先把這些 BDF 從 PCIe 樹移除
    （echo 1 > /sys/bus/pci/devices/<BDF>/remove），才抓得到「重新上電後沒回來」的碟。選用，預設不做。"""
    if _win(host):                                 # Windows（w2agent）：@remove_rescan nvmeK／@rescan（pnputil /scan-devices）
        rows = list_drives(host) if remove_bdfs else []
        for d in rows:
            m = re.match(r"/dev/(nvme\d+)", str(d.get("dev") or ""))
            if m and d.get("bdf") and d["bdf"] in (remove_bdfs or []):
                host.run(f"@remove_rescan {m.group(1)}", timeout=40)
        rc, out, err = host.run("@rescan", timeout=40)
        if rc not in (0, None):
            raise NvmeError(f"PCIe rescan（w2agent @rescan）失敗 rc={rc}：{(err or out).strip()[:200]}")
        time.sleep(max(float(wait_s or 0), 0.0))
        return rc, (out or "").strip(), (err or "").strip()
    if not isinstance(host, SimHost):
        for bdf in remove_bdfs or []:
            if _BDF_RE.match(str(bdf or "")):
                host.run(f"echo 1 | sudo -n tee /sys/bus/pci/devices/{bdf}/remove >/dev/null", timeout=20)
    rc, out, err = host.run(RESCAN_CMD, timeout=20)
    if not isinstance(host, SimHost) and rc not in (0, None):
        raise NvmeError(f"PCIe rescan 失敗 rc={rc}：{(err or out).strip()[:200]}")
    if not isinstance(host, SimHost):
        time.sleep(max(float(wait_s or 0), 0.0))
    return rc, (out or "").strip(), (err or "").strip()


# 0.130（12-15 使用者：主機開著認不到 → 「直接做」link reset 再認碟）：碟的上一層 PCIe 埠（root port／switch 下行埠）
# Secondary Bus Reset = Bridge Control（3Eh）bit 6 拉 1 再放 0（PCIe hot reset）。先把碟從 PCIe 樹移除（driver 卡住一起解掉），
# reset 後等 1 s 再 rescan。碟已經從 sysfs 消失 → 找 secondary_bus_number = 碟的 bus 的那個埠
LINK_RESET_SH = r"""bdf={bdf}; bus={bus}
rp=$(basename "$(dirname "$(readlink -f /sys/bus/pci/devices/$bdf 2>/dev/null)")" 2>/dev/null)
case "$rp" in [0-9a-f][0-9a-f][0-9a-f][0-9a-f]:*) ;; *) rp=""
  for d in /sys/bus/pci/devices/*; do [ "$(cat $d/secondary_bus_number 2>/dev/null)" = "$bus" ] && rp=$(basename $d) && break; done;; esac
[ -n "$rp" ] || {{ echo NO_ROOT_PORT; exit 3; }}
[ -e /sys/bus/pci/devices/$bdf ] && echo 1 | sudo -n tee /sys/bus/pci/devices/$bdf/remove >/dev/null
sudo -n setpci -s $rp 3e.w=40:40 && sleep 0.05 && sudo -n setpci -s $rp 3e.w=00:40 || {{ echo SETPCI_FAIL; exit 4; }}
sleep 1
echo 1 | sudo -n tee /sys/bus/pci/rescan >/dev/null
echo RP=$rp"""


def link_reset(host, bdfs):
    """0.130：主機開著、碟沒回應 → 對碟上一層 PCIe 埠做 Secondary Bus Reset 再 rescan（LINK_RESET_SH）。
    分出「link reset 就回來」跟「要斷電重開才回來」。→ (成功, 說明)；Windows（w2agent）沒有這個動作"""
    if _win(host):
        return False, "Windows 測試主機不支援 link reset（只有 Linux u2agent）"
    if isinstance(host, SimHost):
        return True, "示範：link reset（模擬）"
    bdfs = [b for b in (bdfs or []) if _BDF_RE.match(str(b or ""))]
    if not bdfs:
        return False, "不知道碟的 PCIe 位址（BDF，開始前認碟時記下）→ 不能 link reset"
    msgs, ok_all = [], True
    for bdf in bdfs:
        rc, out, _e = host.run(LINK_RESET_SH.format(bdf=bdf, bus=int(bdf.split(":")[1], 16)), timeout=60)
        txt = str(out or "").strip()
        m = re.search(r"RP=(\S+)", txt)
        if rc in (0, None) and m:
            msgs.append(f"{bdf} 上一層 {m.group(1)} Secondary Bus Reset → rescan")
        else:
            ok_all = False
            msgs.append(f"{bdf}：" + ("找不到上一層 PCIe 埠" if "NO_ROOT_PORT" in txt else
                                       "setpci 失敗（要 root／pciutils）" if "SETPCI_FAIL" in txt else f"rc={rc} {txt[:120]}"))
    return ok_all, "；".join(msgs)


def list_drives(host):
    """→ list[dict]；示範主機回傳 SIM_DRIVES。"""
    if isinstance(host, SimHost):
        return host.sim_drives()
    if _win(host):
        _rc, out, _e = host.run("nvme list -o json", timeout=30)
        rows = parse_nvme_list(out) if out.strip() else []
        _rc, lout, _e = host.run("@nvme_link", timeout=30)
        links = parse_win_link(lout)
        for r in rows:
            m = re.match(r"/dev/(nvme\d+)", str(r.get("dev") or ""))
            if m and m.group(1) in links:
                r["bdf"], r["link"] = links[m.group(1)]
            if r.get("capacity_b") and not r.get("capacity"):
                r["capacity"] = fmt_bytes(r["capacity_b"])
            for k in ("model", "serial", "fw", "bdf", "link", "dev"):
                r.setdefault(k, "")
        return rows
    rows = []
    rc, out, err = host.run(LIST_JSON_CMD, timeout=20)
    if rc == 0 and out.strip():
        rows = parse_nvme_list(out)
    if not rows:
        rc2, out2, _e2 = host.run(SYSFS_CMD, timeout=20)
        if out2.strip():
            rows = parse_sysfs_json(out2)
        if not rows:
            rc3, out3, _e3 = host.run(LSBLK_CMD, timeout=15)
            for line in (out3 or "").splitlines():
                p = line.split()
                if len(p) >= 2 and p[0].startswith("nvme"):
                    rows.append({"dev": f"/dev/{p[0]}", "model": "", "serial": "", "fw": "",
                                 "capacity_b": int(p[1]) if p[1].isdigit() else "",
                                 "capacity": fmt_bytes(p[1]) if p[1].isdigit() else "",
                                 "bdf": "", "link": "", "src": "lsblk"})
    # 補 BDF / link
    need_pci = any(not (r.get("bdf") and r.get("link")) for r in rows)
    links = {}
    if need_pci:
        _rc, lout, _e = host.run(LSPCI_CMD, timeout=20)
        links = parse_lspci(lout)
        # 若 sysfs 沒給 BDF，用 lspci 第一張 NVMe
        only = list(links.keys())
        for r in rows:
            if not r.get("bdf") and len(only) == 1:
                r["bdf"] = only[0]
            if r.get("bdf") and not r.get("link") and r["bdf"] in links:
                r["link"] = links[r["bdf"]]
    for r in rows:
        if r.get("capacity_b") and not r.get("capacity"):
            r["capacity"] = fmt_bytes(r["capacity_b"])
        r.setdefault("model", "")
        r.setdefault("serial", "")
        r.setdefault("fw", "")
        r.setdefault("bdf", "")
        r.setdefault("link", "")
        r.setdefault("dev", "")
    return rows


SMART_CMD = "nvme smart-log {dev} -o json 2>/dev/null || sudo -n nvme smart-log {dev} -o json 2>/dev/null"


def parse_smart_cw(text):
    """nvme smart-log（json 或文字）→ critical_warning（int）；讀不到 → None。"""
    t = str(text or "")
    try:
        j = json.loads(t)
        if isinstance(j, dict) and "critical_warning" in j:
            return int(j["critical_warning"])
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"critical_warning\s*:?\s*(0x[0-9a-fA-F]+|\d+)", t)
    return int(m.group(1), 0) if m else None


SMART_KEYS = (("crit_warn", "critical_warning"), ("media_err", "media_errors"), ("err_log", "num_err_log_entries"),
              ("warn_temp", "warning_temp_time"), ("crit_temp", "critical_comp_time"))


# 0.143（12-16 使用者：「Smart 溫度可以參 all in test 可開多組 smart」）：同 All in Test「NVMe 溫度」表
#   （u2core.health.SMART_LABELS／SMART_DEF_CH；u2tools/rail/linux_host.parse_smart／vendor_shell／parse_vendor）：
#   0 綜合、1～8 SMART Temperature Sensor 1～8、9 SoC、10～17 NAND CH0～7（後兩者 SSSTC FW 廠商指令 Admin 0xF2，勾了才讀）
SMART_T_KEYS = ["temp"] + [f"s{i}" for i in range(1, 9)] + ["soc"] + [f"nand{i}" for i in range(8)]
VENDOR_KEYS = SMART_T_KEYS[9:]
VT_MARK = "@VT"


def _kelvin(v):
    """nvme smart-log -o json 的溫度是 Kelvin（> 200 → −273，同 nvme-cli 顯示）；0／讀不到 = 沒實作 → None"""
    try:
        x = int(float(str(v).split()[0]))
    except (TypeError, ValueError, IndexError):
        return None
    if x == 0:
        return None
    return x - 273 if x > 200 else x


def _json_in(t):
    try:
        return json.loads(t[t.find("{"):t.rfind("}") + 1]) if "{" in t else None
    except Exception:  # noqa: BLE001
        return None


def parse_smart_temps(text):
    """nvme smart-log（-o json 或文字）→ {"temp": 綜合 °C, "s1".."s8": Temperature Sensor 1～8 °C}；
    碟機沒實作的感測器（回 0）／讀不到 → None"""
    t = str(text or "")
    out = {k: None for k in SMART_T_KEYS[:9]}
    j = _json_in(t)
    if isinstance(j, dict):
        out["temp"] = _kelvin(j.get("temperature"))
        for i in range(1, 9):
            out[f"s{i}"] = _kelvin(j.get(f"temperature_sensor_{i}"))
        return out
    m = re.search(r"^\s*temperature\s*:\s*(-?\d+)", t, re.M | re.I)          # 文字輸出已經是 °C
    if m:
        out["temp"] = int(m.group(1))
    for i in range(1, 9):
        m = re.search(rf"^\s*Temperature Sensor {i}\s*:\s*(-?\d+)", t, re.M | re.I)
        if m:
            out[f"s{i}"] = int(m.group(1))
    return out


def parse_smart_temp(text):
    """綜合溫度 °C（parse_smart_temps 的 temp）"""
    return parse_smart_temps(text)["temp"]


def vendor_cmds(ctrl):
    """SSSTC 廠商溫度（同 All in Test linux_host.vendor_cmds，11-24 使用者提供的 nvme_fio_test_ED2.py）：
    SoC：cdw10=0x2 cdw12=0x26 讀 8 bytes；NAND CHn：cdw10=0x1 cdw12=0x24 cdw13=(CE<<4)|CH 讀 4 bytes；開頭 2 bytes = 有號 °C"""
    dev = shlex.quote(ctrl if str(ctrl).startswith("/dev/") else "/dev/" + str(ctrl))
    cmds = [f"nvme admin-passthru {dev} --opcode=0xF2 --cdw10=0x2 --cdw12=0x26 --read --data-len=8 -b"]
    cmds += [f"nvme admin-passthru {dev} --opcode=0xF2 --cdw10=0x1 --cdw12=0x24 --cdw13={hex((0 << 4) | ch)} "
             f"--read --data-len=4 -b" for ch in range(8)]
    return cmds


def vendor_shell(ctrl):
    """一次讀完 SoC＋NAND CH0～7：每個指令一行十六進位（讀不到 → 空行）；沒權限再試 sudo -n（同 SMART_CMD）"""
    return "; ".join(f"{{ ({c} 2>/dev/null || sudo -n {c} 2>/dev/null) | od -An -v -tx1 | tr -d ' \\n'; echo; }}"
                     for c in vendor_cmds(ctrl))


def parse_vendor(text):
    """vendor_shell 的輸出 → {"soc": °C, "nand0".."nand7": °C}；讀不到／不合理（< -40 或 > 150）→ None"""
    lines = [ln.strip() for ln in str(text or "").splitlines()]
    out = {}
    for k, ln in zip(VENDOR_KEYS, lines + [""] * len(VENDOR_KEYS)):
        v = None
        if len(ln) >= 4:
            try:
                t = int.from_bytes(bytes.fromhex(ln[:4]), "little", signed=True)
                v = t if -40 <= t <= 150 else None
            except ValueError:
                v = None
        out[k] = v
    return out


def _link_key(host):
    """同一條測試主機連線（AgentNvme 每次認碟都新建，連線本身共用）→ 快取／已列過的 AEN 用它當鍵"""
    return id(getattr(host, "link", None) or host)


IDCTRL_CMD = "nvme id-ctrl {dev} -o json 2>/dev/null || sudo -n nvme id-ctrl {dev} -o json 2>/dev/null"
_TH_CACHE = {}                    # (主機, 控制器) → (WCTEMP, CCTEMP) °C；id-ctrl 不會變，一輪讀一次


def parse_idctrl_temps(text):
    """nvme id-ctrl -o json → (WCTEMP, CCTEMP) °C（Kelvin 換算；0 = 沒定義 → None）"""
    t = str(text or "")
    try:
        j = json.loads(t[t.find("{"):t.rfind("}") + 1]) if "{" in t else {}
    except Exception:  # noqa: BLE001
        j = {}
    out = []
    for k in ("wctemp", "cctemp"):
        v = j.get(k) if isinstance(j, dict) else None
        out.append(_kelvin(v) if v not in (None, 0, "0") else None)
    return tuple(out)


# 0.143 AEN（同 All in Test spor17.AEN_CMD／aen_decode：Linux kernel log 的 NVMe 非同步事件「nvmeX: async event result 0x…」）
AEN_CMD = "(sudo -n dmesg 2>/dev/null || dmesg) | grep -iE 'nvme[0-9]+: async event result' || true"
AEN_TYPE = {0: "Error status", 1: "SMART／Health status", 2: "Notice", 6: "I/O command specific", 7: "Vendor specific"}
AEN_ERROR_INFO = {0: "Write to invalid doorbell register", 1: "Invalid doorbell write value", 2: "Diagnostic failure",
                  3: "Persistent internal error", 4: "Transient internal error", 5: "Firmware image load error"}
_AEN_SEEN = {}                    # 測試主機連線 → 已列過的 dmesg 行（每個 case 只列新出現的）


def aen_decode(result):
    """async event result（32 bit）→ 文字：類型（bit 2:0）／資訊（bit 15:8）／Log page（bit 23:16）（同 All in Test spor17）"""
    try:
        v = int(str(result), 16)
    except (TypeError, ValueError):
        return str(result)
    typ, info, lid = v & 0x7, (v >> 8) & 0xFF, (v >> 16) & 0xFF
    name = AEN_TYPE.get(typ, f"type {typ}")
    det = AEN_ERROR_INFO.get(info, f"info 0x{info:02X}") if typ == 0 else f"info 0x{info:02X}"
    return f"{name}：{det}（log page 0x{lid:02X}，0x{v:08X}）"


def aen_new(lines, ctrl, seen):
    """dmesg 行 → 這顆控制器新出現的 AEN 文字（seen：已列過的行，會更新）"""
    out = []
    for ln in str(lines or "").splitlines():
        m = re.search(r"\b(nvme\d+): async event result (?:0x)?([0-9a-fA-F]+)", ln)
        if not m or m.group(1) != ctrl or ln in seen:
            continue
        seen.add(ln)
        out.append(aen_decode(m.group(2)))
    return out


def attach_aen(host, drives):
    """0.143：每顆 d["aen"] = 這次新出現的 AEN 文字 list（沒有 = []）；Windows／讀不到 → None；示範 → []"""
    if isinstance(host, SimHost):
        for d in drives:
            d["aen"] = []
        return drives
    if _win(host):
        for d in drives:
            d["aen"] = None
        return drives
    try:
        _rc, out, _e = host.run(AEN_CMD, timeout=15)
    except Exception:  # noqa: BLE001
        out = None
    seen = _AEN_SEEN.setdefault(_link_key(host), set())
    for d in drives:
        m = re.match(r"/dev/(nvme\d+)", str(d.get("dev") or ""))
        d["aen"] = None if out is None or not m else aen_new(out, m.group(1), seen)
    return drives


def parse_smart_health(text):
    """12-09 使用者：「PCIe 還要多 case 前後 AER／warn 值比較」→ nvme smart-log（json 或文字）→
    {crit_warn, media_err, err_log, warn_temp, crit_temp}（int；讀不到的鍵 = None）；全部讀不到 → None"""
    t = str(text or "")
    out = {k: v for k, v in parse_smart_temps(t).items() if v is not None}   # 0.143：綜合＋Sensor 1～8 °C（有回報的才放）
    try:
        j = json.loads(t)
    except Exception:  # noqa: BLE001
        j = None
    for k, name in SMART_KEYS:
        v = None
        if isinstance(j, dict) and name in j:
            try:
                v = int(j[name])
            except (TypeError, ValueError):
                v = None
        else:
            m = re.search(rf"{name}\s*:?\s*(0x[0-9a-fA-F]+|[\d,]+)", t)
            if m:
                v = int(m.group(1).replace(",", ""), 0)
        out[k] = v
    return out if any(v is not None for v in out.values()) else None


def attach_aer(host, drives):
    """12-09：每顆讀 PCIe AER 計數（Linux sysfs aer_dev_{correctable,nonfatal,fatal}，u2core.aerhealth）→ d["aer"]；
    Windows／讀不到 → None；示範 → 全 0"""
    for d in drives:
        if isinstance(host, SimHost):
            d["aer"] = {"corr": 0, "nonfatal": 0, "fatal": 0}
            continue
        if _win(host) or not d.get("bdf"):
            d["aer"] = None
            continue
        try:
            from u2core import aerhealth as AH
            d["aer"] = AH.read_pcie_aer(lambda c, t: host.run(c, timeout=t), d.get("bdf"))
        except Exception:  # noqa: BLE001
            d["aer"] = None
    return drives


def attach_smart(host, drives, vendor=False):
    """選用：有 nvme-cli 才讀 SMART critical_warning，放進每顆的 smart_cw（讀不到 = None，不影響判定）；
    12-09 起同一份輸出也解析 media_errors／num_err_log_entries／warning_temp_time／critical_comp_time → smart_h（只記錄）。
    0.143：smart_h 另有溫度 temp（綜合）、s1～s8（Temperature Sensor 1～8）、wctemp／cctemp（id-ctrl）；
    vendor=True（④ SMART 溫度表勾了 SoC／NAND）→ 同一次往返再讀 SSSTC 廠商溫度 soc、nand0～7（Admin 0xF2；Win11 不送）"""
    if isinstance(host, SimHost):
        for d in drives:
            h = {"crit_warn": d.get("smart_cw") or 0, "media_err": 0, "err_log": 0, "warn_temp": 0, "crit_temp": 0,
                 "temp": 38, "s1": 36, "s2": 43, **{f"s{i}": None for i in range(3, 9)}, "wctemp": 75, "cctemp": 80}
            if vendor:
                h.update({"soc": 52, **{f"nand{i}": 40 + i for i in range(8)}})
            d.setdefault("smart_h", h)
        return drives
    seen = {}
    for d in drives:
        m = re.match(r"/dev/(nvme\d+)", str(d.get("dev") or ""))
        if not m:
            d["smart_cw"] = None
            continue
        ctrl = "/dev/" + m.group(1)
        if ctrl not in seen:
            try:
                win = _win(host)
                cmd = f"nvme smart-log {ctrl} -o json" if win else SMART_CMD.format(dev=ctrl)
                vend = bool(vendor) and not win                  # Win11（w2agent）還不能轉送廠商 admin 指令
                if vend:                                         # 一次往返：smart-log JSON ＋ @VT ＋ 9 行廠商溫度
                    cmd = f"{{ {cmd}; }}; echo; echo {VT_MARK}; {vendor_shell(ctrl)}"
                _rc, out, _e = host.run(cmd, timeout=25 if vend else 15)
                js, _sep, vt = str(out or "").partition(VT_MARK)
                h = parse_smart_health(js)
                if h is not None and vend:
                    h.update(parse_vendor(vt.lstrip("\n")))
                seen[ctrl] = (parse_smart_cw(js), h)
            except Exception:  # noqa: BLE001
                seen[ctrl] = (None, None)
            if seen[ctrl][1] is not None:                # 0.143：WCTEMP／CCTEMP（id-ctrl；同一台主機同一顆讀一次）
                key = (_link_key(host), ctrl)
                if key not in _TH_CACHE:
                    try:
                        cmd = f"nvme id-ctrl {ctrl} -o json" if _win(host) else IDCTRL_CMD.format(dev=ctrl)
                        _rc, out2, _e = host.run(cmd, timeout=15)
                        th = parse_idctrl_temps(out2)
                    except Exception:  # noqa: BLE001
                        th = (None, None)
                    if any(x is not None for x in th):
                        _TH_CACHE[key] = th
                th = _TH_CACHE.get(key, (None, None))
                seen[ctrl][1]["wctemp"], seen[ctrl][1]["cctemp"] = th
        d["smart_cw"], d["smart_h"] = seen[ctrl]
    return drives


def rescan_and_list(host, wait_s=2.0):
    """rescan → 列舉。回傳 (drives, note)

    2026-12-07 使用者：「認碟有 BUG？All in Test 可認到，這個 UI 不行」（Win11 測試主機）
    → Windows（w2agent）改成跟 All in Test 一樣：先直接列舉（w2agent 的 NVMe 清單，同 @nvme_sys_list 來源），
      有找到就不做 PCIe rescan；0 顆才 @rescan（pnputil /scan-devices）再列，還是 0 顆再等 3 s 列一次
      （PnP 重新列舉後磁碟要一點時間才出現在 Get-PhysicalDisk）。Linux 照舊：rescan → 列舉。"""
    if _win(host):
        rows = list_drives(host)
        if rows:
            return rows, f"找到 {len(rows)} 顆 NVMe（Win11 直接列舉，同 All in Test）"
        rescan(host, wait_s=wait_s)
        rows = list_drives(host)
        if not rows:
            time.sleep(3.0)
            rows = list_drives(host)
        return rows, f"rescan 後 {len(rows)} 顆 NVMe（Win11：pnputil 重新掃描）"
    rescan(host, wait_s=wait_s)
    rows = list_drives(host)
    note = f"rescan 後 {len(rows)} 顆 NVMe" + ("（模擬）" if isinstance(host, SimHost) else "")
    return rows, note


COLS = ("dev", "model", "serial", "capacity", "fw", "bdf", "link")
COL_ZH = {"dev": "裝置", "model": "型號", "serial": "序號", "capacity": "容量",
          "fw": "韌體", "bdf": "PCIe BDF", "link": "Link"}

# PCIe 速率 → Generation（CEM）；對不到就原樣。
_LINK_GEN = ((32.0, 5), (16.0, 4), (8.0, 3), (5.0, 2), (2.5, 1))
LINE_SEP = " ｜ "


SIM_OS = {"host": "DEMO-HOST", "os": "Windows 11 Pro 24H2", "kernel": "10.0.26100.2605",
          "cpu": "Intel(R) Xeon(R) w5-3435X", "board": "Dell 0XR8DY"}
_LINUX_OS = ('D=/sys/class/dmi/id; echo "host=$(hostname)"; '
             'echo "os=$(. /etc/os-release 2>/dev/null; echo $PRETTY_NAME)"; echo "kernel=$(uname -r)"; '
             'echo "cpu=$(sed -n "s/^model name[[:space:]]*:[[:space:]]*//p" /proc/cpuinfo 2>/dev/null | head -1)"; '
             'echo "board=$(cat $D/board_vendor 2>/dev/null) $(cat $D/board_name 2>/dev/null)"')


def host_os(host):
    """測試主機作業系統資訊（2026-12-02 使用者：「作業系統資訊也要 show」）→ {host, os, kernel, cpu, board}；讀不到 → {}。
    Windows（w2agent）：@sysinfo（@@SI:key／值 交替）；Linux（u2agent）：/etc/os-release、uname -r、/proc/cpuinfo、DMI。"""
    if isinstance(host, SimHost):
        return dict(SIM_OS)
    win = bool(getattr(host, "is_windows", False))
    try:
        if win:
            _rc, out, _e = host.run("@sysinfo", timeout=60)
            lines, d = str(out or "").splitlines(), {}
            for i, ln in enumerate(lines):
                if ln.startswith("@@SI:") and i + 1 < len(lines) and not lines[i + 1].startswith("@@SI:"):
                    d[ln[5:].strip()] = lines[i + 1].strip()
            return {k: v for k, v in (("os", d.get("os")), ("kernel", d.get("kernel")), ("cpu", d.get("cpu")),
                                      ("board", f"{d.get('board_vendor', '')} {d.get('board_name', '')}".strip()))
                    if v}
        rc, out, _e = host.run(_LINUX_OS, timeout=20)
        d = {}
        for ln in str(out or "").splitlines():
            k, sep, v = ln.partition("=")
            if sep and v.strip():
                d[k.strip()] = v.strip()
        return d if rc == 0 else {}
    except Exception:  # noqa: BLE001
        return {}


def os_rows(info):
    """④ 碟機資訊上方的作業系統列 [(欄名, 值)]"""
    info = info or {}
    return [(k, str(info[x])) for k, x in (("作業系統", "os"), ("版本／核心", "kernel"), ("主機名稱", "host"),
                                            ("CPU", "cpu"), ("主機板", "board")) if info.get(x)]


def info_rows(drives, result=None):
    """④ 自動認碟卡右邊的「碟機資訊」：每顆一段 [(欄名, 值)]（2026-12-02 使用者：「認碟後，碟機資訊 show 在空白地方」）。
    link 附 Gen 寫法；有自動 rescan 結果就加「判定」與基準。"""
    out = []
    for d in drives or []:
        if not isinstance(d, dict):
            continue
        lk = str(d.get("link") or "")
        g = fmt_link(lk)
        kv = [("型號", d.get("model")), ("序號", d.get("serial")), ("韌體", d.get("fw")),
              ("容量", d.get("capacity")), ("Link", f"{g}（{lk}）" if g and g != lk else lk),
              ("PCIe BDF", d.get("bdf")), ("裝置", d.get("dev"))]
        out.append([(k, str(v)) for k, v in kv if v not in (None, "")])
    if out and isinstance(result, dict) and result.get("result"):
        r = result["result"] + (f"（基準 {result['baseline']}）" if result.get("baseline") else "")
        out[0].insert(0, ("判定", r))
    return out


def fmt_link(s):
    """'32GT/s x4' / '16 GT/s Width x4' → 'Gen5 x4'／'Gen4 x4'；認不得就原樣。"""
    t = str(s or "").strip()
    if not t:
        return ""
    m = re.search(r"([\d.]+)\s*GT/?s", t, re.I)
    w = re.search(r"x\s*(\d+)", t, re.I)
    if not m:
        return t
    gt = float(m.group(1))
    gen = next((g for thresh, g in _LINK_GEN if abs(gt - thresh) < 0.4), None)
    width = f" x{w.group(1)}" if w else ""
    return f"Gen{gen}{width}" if gen else t


def fmt_cap_short(d):
    """主頁一行用短容量：3.84 TB；沒有 capacity_b 就從『（3.84 TB）』括號取。"""
    b = d.get("capacity_b") if isinstance(d, dict) else None
    try:
        b = int(b) if b not in (None, "") else None
    except (TypeError, ValueError):
        b = None
    if b and b > 0:
        if b >= 1e12:
            return f"{b / 1e12:.2f} TB"
        if b >= 1e9:
            return f"{b / 1e9:.2f} GB"
        if b >= 1e6:
            return f"{b / 1e6:.0f} MB"
        return f"{b} B"
    cap = str((d or {}).get("capacity") or "")
    m = re.search(r"（([^）]+)）", cap) or re.search(r"\(([^)]+)\)", cap)
    return m.group(1) if m else cap


def drive_line(d, verdict="PASS"):
    """單一顆：nvme0n1 ｜ Model ｜ SN ｜ 3.84 TB ｜ FW ｜ Gen4 x4 ｜ PASS"""
    dev = str((d or {}).get("dev") or "").replace("/dev/", "").strip() or "—"
    parts = [dev,
             str((d or {}).get("model") or "").strip() or "—",
             str((d or {}).get("serial") or "").strip() or "—",
             fmt_cap_short(d or {}) or "—",
             str((d or {}).get("fw") or "").strip() or "—",
             fmt_link((d or {}).get("link") or "") or "—"]
    if verdict:
        parts.append(verdict)
    return LINE_SEP.join(parts)


def homepage_line(drives, error=None, result=None):
    """主頁一行＋tooltip＋判定（PASS / WARN / FAIL）。多顆：前綴顆數＋第一顆，其餘放 tooltip。
    result = nvmecheck 的自動 rescan 結果 dict：一行改成「… ｜ Gen4 x4 ｜ 認盤 OK」或「掉盤 …」，附第幾次與觸發時機。"""
    if result:
        return _result_line(result)
    if error:
        return f"NVMe：失敗（{error}）", str(error), "FAIL"
    rows = [d for d in (drives or []) if isinstance(d, dict)]
    if not rows:
        return "NVMe：未認到碟", "", "FAIL"
    first = drive_line(rows[0], "PASS")
    if len(rows) == 1:
        return first, first, "PASS"
    shown = f"{len(rows)} 顆  {first}"
    tip = "\n".join(drive_line(d, "PASS") for d in rows)
    return shown, tip, "PASS"


def _result_line(r):
    res = r.get("result", "")
    tag = f"#{r['seq']} {r.get('phase', '')}".strip() if r.get("seq") else str(r.get("phase", ""))
    rows = [d for d in (r.get("drives") or []) if isinstance(d, dict)]
    tries = f"，rescan {r['attempts']} 次" if (r.get("attempts") or 1) > 1 else ""
    tip_extra = "\n".join(x for x in (
        f"判定：{res}　{r.get('detail', '')}".strip(), f"基準 link：{r.get('baseline') or '—'}",
        f"SMART critical_warning：{r.get('smart') or '—'}", f"{tag}{tries}") if x)
    if res == "OK":
        verdict = "認盤 OK"
    elif res == "掉盤":
        verdict = "掉盤"
    elif res in ("降速", "降寬", "降速降寬"):
        verdict = f"{res}（基準 {r.get('baseline') or '—'}）"
    elif res == "SMART 警告":
        verdict = f"SMART 警告 {r.get('smart') or ''}".strip()
    else:
        verdict = res or "—"
    level = "PASS" if res == "OK" else "WARN" if res in ("降速", "降寬", "降速降寬", "SMART 警告") else "FAIL"
    if rows:
        main = drive_line(rows[0], verdict)
        if len(rows) > 1:
            main = f"{len(rows)} 顆  {main}"
        tip = "\n".join(drive_line(d, verdict) for d in rows) + "\n" + tip_extra
    else:
        main = f"NVMe：{verdict}" + (f"（{r['detail']}）" if r.get("detail") and res in ("連線失敗",) else "（未認到碟）" if res == "掉盤" else "")
        tip = tip_extra
    return f"{main}　〔{tag}{tries}〕" if tag else main, tip, level


def rows_for_csv(drives):
    """summary.csv / 紀錄用的一行摘要（多顆用 ' | ' 串）"""
    if not drives:
        return {"NVMe 裝置": "", "NVMe 型號": "", "NVMe 序號": "", "NVMe 容量": "",
                "NVMe 韌體": "", "NVMe BDF": "", "NVMe Link": "", "NVMe 數": 0}
    join = lambda k: " | ".join(str(d.get(k, "") or "") for d in drives)  # noqa: E731
    return {"NVMe 裝置": join("dev"), "NVMe 型號": join("model"), "NVMe 序號": join("serial"),
            "NVMe 容量": join("capacity"), "NVMe 韌體": join("fw"), "NVMe BDF": join("bdf"),
            "NVMe Link": join("link"), "NVMe 數": len(drives)}


# 示範：模擬測試主機的名稱
DEMO_HOST = "10.0.0.50"
