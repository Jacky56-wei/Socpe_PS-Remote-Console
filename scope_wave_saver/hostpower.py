# -*- coding: utf-8 -*-
"""測試主機重開（PS_ON# USB 繼電器）。

2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」。
實機發現：主機重開後第一次斷電再上電 NVMe 認得回來，第二次就認不到（跟 ramp 時間無關）→
認不到碟時要重開測試主機，下一個 case 才是乾淨的狀態。

繼電器設定跟 All in Test tool 共用（%APPDATA%/U2TestSuite/shared.json）：
  usbrelay.backend／usbrelay.serial（裝置）、spor.relay_ch（通道，預設 1）、spor.relay_wiring（接法，預設 NC）。
流程：PS_ON# 放開（主機斷電）→ 停 off_s（5 s）→ PS_ON# 拉低（開機）
→ 等 w2agent／u2agent 重新連上（最多 boot_s）→ 再等 settle_s（Windows 列舉完 NVMe）。
DUT 的 VIN（N6705）不動：重開期間 DUT 照樣有電。
"""
from __future__ import annotations

import threading
import time

OFF_S = 5.0           # PS_ON# 放開多久就開機（12-04 使用者：「USB relay … 改為 5 秒開機」）
# 12-10 使用者：「PS_ON 不能馬上 on-off-on，要有 interval，不然會停在 00」「SPOR ps on 至少是 3 秒以上」「PWR_SW 也要有」
# （12:04 點 💡 PS_ON 斷電 0.6 s 就開 → Q-code 00）→ 主機斷電後，任何路徑（正常開機、按停止、出錯、💡、暫停視窗手動按鈕）
# 都至少停這麼久才再開機：PS_ON# 放開 → 拉低、PWR_SW 長按（強制關機）放開 → 短按
PSON_MIN_OFF_S = 3.0
PWRSW_MIN_OFF_S = 3.0
_PWRSW_LAST_OFF = {"t": None}   # pwrsw_press 長按放開的時間（暫停視窗手動按：長按完馬上按短按也要等滿）
_HOST_OFF = {"t": None, "why": ""}   # 0.122：程式知道主機關著（長按強制關機／OS 關機做完，之後還沒短按開機）；t = time.time()


def mark_host_off(why, now=time.time):
    """0.122：長按強制關機、OS 關機做完 → 記下主機關著（手動長按前提醒用）"""
    _HOST_OFF["t"], _HOST_OFF["why"] = now(), why


def mark_host_on():
    """0.122：短按開機、主機連回 → 不再當成關著"""
    _HOST_OFF["t"], _HOST_OFF["why"] = None, ""


def host_known_off():
    """0.122（12-11 實機 08:56:41：自動救剛長按關掉主機，再手動長按 10 s → 主機先開機、約 4 s 後又被強制關，
    AM5 記憶體 training 被打斷 → 之後開機都停在 Q-code 29 好幾分鐘）→ 程式知道主機關著 → (關機時間 time.time(), 原因)；不知道 → None"""
    t = _HOST_OFF.get("t")
    return (t, _HOST_OFF.get("why") or "") if t is not None else None


def press_mark(sec, what=""):
    """按完 PWR_SW：長按（≥ 2 s）= 強制關機 → 記關著；短按 = 開機 → 清掉"""
    if sec >= 2.0:
        mark_host_off(what or "PWR_SW 長按（強制關機）")
    else:
        mark_host_on()
DROP_S = 5.0          # 不等 pclink 偵測斷線（實機要 1 分多鐘）：放開 OFF_S 就拉低開機；開機後再等「斷線 → 連上」
BOOT_S = 300.0        # 開機到 agent 重新連上最多多久（0.121：240 → 300 s）
RETRY_AFTER_S = 240.0 # 12-08 實機：主機偶爾開機後一直沒回來（平常 50 s；沒接螢幕看不到卡在哪）→ 還沒回來就再重開一次
# 0.121（12-11 實機 log：測試主機 ASUS ROG STRIX X870E-E＋Ryzen 7 9700X（AM5、DDR5）。08:26 開機 120 s 沒連回就長按強制關機
#   再開 → BIOS Q-code 停在 29／30（記憶體 training），使用者 AC 重開、等了幾分鐘才連上（「可以連上比較久」）。
#   開機被強制中斷後，下一次開機 BIOS 會整套重做記憶體 training，要好幾分鐘；120 s 就再強制關機 = 又打斷 training、越救越久）
#   → 開機 240 s（4 分）還沒連回才強制重開；強制關機後的那次開機最多等 300 s（5 分，同使用者「最多等 5 分」）
RETRIES = 1           # 再重開幾次
# 12-08 實機（Test ID 10 ×3，107.5 % 起）：PS_ON 再重開一次主機還是沒回來，後面每個 case 都一樣 →
# 使用者：「重試時 DUT 先斷電」→ PS_ON 再重開那次先把 DUT VIN 關掉（retry_off），確認主機本身能開機
SETTLE_S = 5.0        # 連上之後再等一下（Windows 列舉裝置）
# 12-08 實機（Test ID 10 ×3 兩輪）：110 % 起主機開機卡住（Q-Code 31／32），DUT 斷電再 PS_ON 重開也回不來 → 主機本身卡住。
# 使用者選「關主機前先正常關機」：PS_ON 放開前先叫測試主機 OS 關機，等它關好才斷電（不再每個 case 硬斷電）
# 12-09 實機：OS 關機後主機板停在 S5，PS_ON# 強制拉起 PSU 主機板也不會開機（08:41 開機 120 s 沒連回）
# → gui 不再傳 shutdown（改回硬斷電）；shutdown 參數保留給有電源鍵控制的接法
SHUTDOWN_S = 30.0     # 送關機指令後最多等多久看到連線斷（心跳 30 s 沒回也算斷）
SHUTDOWN_SETTLE_S = 8.0  # 連線斷了再等一下（OS 關機收尾、寫完磁碟）才放開 PS_ON
LINUX_POWEROFF = "(sleep 1; sudo -n systemctl poweroff || systemctl poweroff || sudo -n poweroff) >/dev/null 2>&1 &"
# 0.102（12-10 實機 log：Test ID 3 每個 Ramp down 之後的 Ramp up 開機都 180 s 沒連回，交替出現）：
# Ramp down 在主機開著時把 DUT 斷電（M.2 不支援熱插拔，OS 還綁著 nvme），之後 OS 關機卡在這顆死掉的 NVMe 上——
# 網路先斷（工具以為關好了），15 s 後 PWR_SW 短按時主機其實還在關機 → 按鍵沒作用，關完停在 S5 不會開。
# → 關機前先把「控制器不是 live 或設定空間讀回 ffff（沒電）」的 NVMe 從 PCIe 樹移除（系統碟是 live，不會動到）；
#   印出移除的 BDF。sudo -n 跟 rescan 同一套權限。
LINUX_DROP_DEAD_NVME = (
    "for c in /sys/class/nvme/nvme*; do [ -e \"$c/device\" ] || continue; "
    "b=$(basename \"$(readlink -f \"$c/device\")\"); [ -e /sys/bus/pci/devices/$b ] || continue; "
    "s=$(cat \"$c/state\" 2>/dev/null); v=$(sudo -n setpci -s \"$b\" 0.w 2>/dev/null); "
    "if [ \"$s\" != live ] || [ \"$v\" = ffff ]; then "
    "if echo 1 | timeout 15 sudo -n tee /sys/bus/pci/devices/$b/remove >/dev/null 2>&1; then a=removed; else a=remove_fail; fi; "
    "else a=keep; fi; echo \"$b ${s:-?} ${v:-?} $a\"; done; true")
# 12-10 實機：修好後 Case 3／7 都正常，但 log 沒出現「移除」→ 每顆都印「BDF state vendor 動作」，log 看得出 DUT 當下狀態
POLL_S = 1.0
# 12-09 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」→ 主機卡住（PS_ON 救不回來，Q-code 00）時
# 用 PWR_SW 那顆繼電器模擬人手：長按 PWRSW_LONG_S 強制關機 → 等 PWRSW_GAP_S → 短按 PWRSW_SHORT_S 開機
# 12-10 使用者實測：「pwr_sw 按了之後，要 5 秒以上主機才會 off」→ 6 s 太接近，長按（強制關機）改 10 s
PWRSW_LONG_S = 10.0
PWRSW_GAP_S = 5.0
PWRSW_SHORT_S = 0.5
PWRSW_BOOT_S = 300.0        # 0.121：自動救是長按強制關機後再開 → BIOS 會重做記憶體 training（AM5 要好幾分鐘），180 → 300 s
# 12-09 使用者：「保險做法做選單：OS 關機 → PWR_SW 短按開機」→ 每個 case 走跟人手一樣的開關機路徑（主機板自己控 PS_ON），
# 避免 PS_ON 硬切讓 PCH 電源狀態對不上卡 Q-code 00
PWRSW_SHUTDOWN_S = 60.0     # 送 OS 關機後最多等多久看到連線斷（心跳偵測慢）；等不到 → 長按強制關機
PWRSW_OFF_SETTLE_S = 15.0   # 連線斷了再等 OS 關完（停在 S5）才短按開機
BLINK_S = 5.0               # 12-10 使用者：「💡 PS_ON、💡 PWR_SW 改到 5 秒」
# 0.114（12-10 17:10 實機：「是 ui 當了?」）：PWR_SW 自動救等主機 180 s 期間 log 整段空白、手動又不能按 → 看起來像當掉
# → 等主機時每 PWRSW_PROGRESS_S 寫一行
PWRSW_PROGRESS_S = 30.0

# 0.113（12-10 16:10 實機：Test ID 10 Case 9 第 2 輪開機卡 Q-code 31，PWR_SW 自動救 2 次＋手動按都「已按」但主機沒反應；
# 重開程式後讀回 PS_ON（CH1）吸合——整輪沒有叫 CH1 吸合；拔插繼電器 USB 才恢復）：
#  · 同一時間只跑一個繼電器動作（16:22 重開程式後兩次「重開測試主機」疊在 CH2、💡 又插進來把長按切斷）
#  · PWR_SW 開機前先確認 PS_ON 在開機狀態（pson_check）
#  · 💡 測完回到正常狀態（不是回到讀到的狀態：讀到的是亂掉的狀態就會又把 PSU 斷掉）
_ACT = {"lock": threading.Lock(), "what": "", "t0": 0.0}
# 12-10 使用者：「PS_ON；PWR_SW 要差 5 秒才能動其中一個」→ 一路動完，另一路至少隔 RELAY_GAP_S 才能動（同一路照原本的間隔）
RELAY_GAP_S = 5.0
_LAST = {}           # {通道: 這一路最後一次動作結束的時間（monotonic）}


class RelayBusy(RuntimeError):
    """手動按鈕：繼電器正在做別的動作"""


class RelayChannelError(ValueError):
    """0.120（12-11 使用者：「PWR SW 沒反應」→ 換成單 port 繼電器，UI 還選 CH2）：選的通道超過繼電器板的路數。
    連上就擋下來（不送指令、不進 45 s 掉線重連），說明寫出板子有幾路、要改選哪一路"""

    def __init__(self, msg, nch, ch):
        super().__init__(msg)
        self.nch, self.ch = int(nch), int(ch)


def gap_left(ch, now=time.monotonic):
    """ch 這一路還要等幾秒才能動（另一路動完未滿 RELAY_GAP_S）；不用等 → 0（比現在還晚的時間＝別的時鐘記的，不算）"""
    t_now = now()
    ago = [t_now - t for c, t in _LAST.items() if c != ch and 0.0 <= t_now - t < RELAY_GAP_S]
    return max(0.0, RELAY_GAP_S - min(ago)) if ago else 0.0


def mark(ch, now=time.monotonic):
    """記下 ch 這一路剛動完（之後別路要隔 RELAY_GAP_S）"""
    if ch is not None:
        _LAST[ch] = now()


def gap_wait(ch, sleep=time.sleep, now=time.monotonic, log=None):
    """另一路動完未滿 RELAY_GAP_S → 等滿；→ 等了幾秒"""
    left = gap_left(ch, now)
    if left > 0.05:
        if log is not None:
            log(f"⏳ PS_ON／PWR_SW 至少隔 {RELAY_GAP_S:g} s：CH{ch} 再等 {left:.1f} s 才動")
        sleep(left)
        return left
    return 0.0


class acting:
    """with acting("PWR_SW 長按", ch=2): …　同一時間只跑一個繼電器動作；ch 有給 → 進來先等另一路滿 RELAY_GAP_S、出去記時間。
    wait=True（自動流程）→ 等前一個做完；wait=False（手動按鈕）→ 正在動作就丟 RelayBusy（不排隊，不會越按越多）"""

    def __init__(self, what, wait=True, now=time.monotonic, ch=None, sleep=time.sleep, log=None):
        self.what, self.wait, self.now, self.ch, self.sleep, self.log = what, wait, now, ch, sleep, log
        self.waited = 0.0

    def __enter__(self):
        if self.wait:
            _ACT["lock"].acquire()
        elif not _ACT["lock"].acquire(blocking=False):
            raise RelayBusy(f"繼電器正在動作：{_ACT['what'] or '…'}（{self.now() - _ACT['t0']:.0f} s）→ 等做完再按")
        _ACT["what"], _ACT["t0"] = self.what, self.now()
        try:
            if self.ch is not None:
                self.waited = gap_wait(self.ch, self.sleep, self.now, self.log)
        except BaseException:
            _ACT["what"] = ""
            _ACT["lock"].release()
            raise
        return self

    def __exit__(self, *_exc):
        mark(self.ch, self.now)
        _ACT["what"] = ""
        _ACT["lock"].release()
        return False


def relay_name(r):
    """Relay → 「USBRelay2 序號 959BI」（log 用：看得出是哪一塊板）"""
    idn = str(getattr(r, "idn", "") or "").replace("（共用）", "")
    parts = [p.strip() for p in idn.split("·") if p.strip()]
    keep = [p for p in parts if (p.startswith("USBRelay") and "HID" not in p) or p.startswith("序號")]
    return " ".join(keep) or (parts[0] if parts else "USB 繼電器")


def _guard_notes(r):
    """u2core.usbrelay 整板讀回檢查（Autotest_tool 0.325 起）這次發現的異常；舊版沒有 → 空"""
    return str(getattr(r, "last_guard", "") or "")


HEALTH_WAIT_S = 20.0   # 0.122：讀回繼電器前最多等正在做的按鍵做完（長按 10 s）


def relay_health(S, ps=None, sw=None, wait_s=HEALTH_WAIT_S):
    """讀回繼電器板 → [說明]（正常 → []）。ps／sw = (通道, 接法)。
    PS_ON 正常 = 開機狀態（PSU 有電）；PWR_SW 正常 = 沒按。Autotest_tool 0.325 起再加整塊板跟程式設定的比對（Relay.health）
    0.122（12-11 實機 08:56:42：手動「PWR_SW 長按」正按著時讀回 → 誤報「讀回吸合（= 電源鍵一直按著）→ 拔插繼電器 USB」）：
    先拿到繼電器動作鎖（等正在按的做完，最多 wait_s）才讀；一直在動作 → 這次不讀、不報"""
    if not _ACT["lock"].acquire(timeout=wait_s):
        return []
    try:
        return _relay_health(S, ps, sw)
    finally:
        _ACT["lock"].release()


def _relay_health(S, ps=None, sw=None):
    from u2core import usbrelay as UR
    out = []
    for name, cfg, normal_host in (("PS_ON", ps, True), ("PWR_SW", sw, False)):
        if not cfg:
            continue
        ch = ch_override(cfg[0])
        if ch is None:
            continue
        r = open_relay(S, ch, (cfg[1] if len(cfg) > 1 else "") or ("NC" if name == "PS_ON" else "NO"))
        try:
            g = r.b.get(r.channel) if getattr(r, "b", None) is not None else None
            want = UR.energize_for(normal_host, r.wiring)
            if g is not None and bool(g) != bool(want):
                out.append(f"{name}（CH{ch}）讀回{'吸合' if g else '釋放'}，正常應該{'吸合' if want else '釋放'}"
                           + ("（= PSU 斷電狀態）" if name == "PS_ON" else "（= 電源鍵一直按著）"))
            h = getattr(r, "health", None)
            if callable(h) and name == "PS_ON":
                ok, why = h()
                if not ok and why:
                    out.append(why)
        finally:
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass
    seen, uniq = set(), []
    for m in out:
        if m not in seen:
            seen.add(m)
            uniq.append(m)
    return uniq


def pson_check(S, ps, now=time.monotonic):
    """PWR_SW 開機前確認 PS_ON 繼電器在「開機」狀態（PSU 有電）。ps = (通道, 接法)；沒設／讀不到 → 不做、回 ""。
    不是開機狀態（例：讀回吸合，NC 接法 = PSU 被斷電；程式沒叫它）→ 改回開機、回一行說明（寫 log）"""
    if not ps:
        return ""
    ch = ch_override(ps[0])
    if ch is None:
        return ""
    from u2core import usbrelay as UR
    r = open_relay(S, ch, (ps[1] if len(ps) > 1 else "") or "NC")
    try:
        g = r.b.get(r.channel) if getattr(r, "b", None) is not None else None
        want = UR.energize_for(True, r.wiring)
        if g is None or bool(g) == bool(want):
            return ""
        r.host(True)
        mark(ch, now)                                     # 改了 PS_ON → PWR_SW 要隔 RELAY_GAP_S 才按
        return (f"⚠ PS_ON（CH{ch}）讀回{'吸合' if g else '釋放'} = PSU 斷電狀態（程式沒叫它）→ 已改回開機"
                f"（{'吸合' if want else '釋放'}）再按 PWR_SW［{relay_name(r)}］；繼電器板可能被干擾過，"
                "按了沒動作請拔插繼電器 USB")
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass


def os_shutdown(link):
    """叫測試主機 OS 正常關機（Linux u2agent：systemctl poweroff；Windows w2agent：@poweroff）。
    指令背景執行、馬上回來；送不出去丟例外。→ 說明"""
    h = link.host()
    win = False
    try:
        win = bool(h.is_windows())
    except Exception:  # noqa: BLE001
        pass
    if win:
        h.run("@poweroff", timeout=15)
        return "Windows shutdown /s"
    seen = []
    try:                                          # 0.102：先移除沒電的 DUT（OS 關機才不會卡在死掉的 NVMe）
        r = h.run(LINUX_DROP_DEAD_NVME, timeout=40)
        out = r[1] if isinstance(r, tuple) and len(r) > 1 else ""
        for ln in str(out or "").splitlines():
            f = ln.split()
            if len(f) >= 4:
                act = {"removed": "已移除", "remove_fail": "移除失敗", "keep": "保留"}.get(f[3], f[3])
                seen.append(f"{f[0]} {f[1]}／{'沒電' if f[2] == 'ffff' else ('讀不到' if f[2] == '?' else f[2])} → {act}")
    except Exception as e:  # noqa: BLE001
        seen.append(f"檢查失敗 {type(e).__name__}")
    h.run(LINUX_POWEROFF, timeout=15)
    return "Linux systemctl poweroff" + (f"；關機前 NVMe：{'；'.join(seen)}" if seen else "")


def relay_settings(S, ch=None, wiring=None):
    """All in Test 共用設定 → (backend, serial, channel, wiring)；ch／wiring 有給 → 用給的（12-09：2 port，UI 自己選）"""
    from u2core import usbrelay as UR

    def tv(tab, name, default):
        try:
            return str(S.tab_var(tab, name, default).get() or default)
        except Exception:  # noqa: BLE001
            return default
    want = ch_override(ch)
    try:
        ch = int(float(tv("spor", "relay_ch", "1")))
    except ValueError:
        ch = 1
    wr = UR.wiring_key(tv("spor", "relay_wiring", "nc"))
    if want is not None:
        ch = want
    if wiring:
        wr = UR.wiring_key(wiring)
    return (tv("usbrelay", "backend", UR.BACKENDS[0]), tv("usbrelay", "serial", "自動"), ch, wr)


def ch_override(v):
    """UI 的通道文字（'1'、'CH2'、'無'、''）→ int／None"""
    try:
        n = int(float(str(v).upper().replace("CH", "").strip()))
        return n if 1 <= n <= 8 else None
    except (TypeError, ValueError):
        return None


def relay_channels(r):
    """Relay → 板子有幾路（USBRelay1／2／4／8 從產品名、DLL 從裝置類型；讀不到 → 0 = 不知道）"""
    try:
        return int(getattr(getattr(r, "b", None), "nch", 0) or 0)
    except (TypeError, ValueError):
        return 0


def open_relay(S, ch=None, wiring=None):
    """連上 USB 繼電器 → Relay（失敗丟例外）。
    0.120：連上先看板子有幾路，選的通道比路數大（例：單 port 板選 CH2）→ 關掉、丟 RelayChannelError（不送指令）"""
    from u2core import usbrelay as UR
    be, sn, ch, wr = relay_settings(S, ch, wiring)
    r = UR.Relay(be, sn, ch, wr)
    r.connect()
    n = relay_channels(r)
    if n and int(r.channel) > n:
        name = relay_name(r)
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
        raise RelayChannelError(f"繼電器板只有 {n} 路（{name}），PWR_SW 選的是 CH{r.channel} → "
                                f"④「繼電器 PWR_SW」要選 CH1" + (f"–{n}" if n > 1 else ""), n, r.channel)
    return r


def pwrsw_cycle(relay, state, log=print, stop_evt=None, long_s=PWRSW_LONG_S, gap_s=PWRSW_GAP_S, short_s=PWRSW_SHORT_S,
                boot_s=PWRSW_BOOT_S, settle_s=SETTLE_S, sleep=time.sleep, now=time.monotonic, on_off=None, pson=None):
    """PWR_SW 繼電器模擬按電源鍵：長按 long_s（強制關機）→ 放開等 gap_s（on_off：這時候做的事，例如 DUT 斷電）
    → 短按 short_s（開機；pson：按之前確認 PS_ON 在開機狀態）→ 等測試主機連回（state()=="ok"，最多 boot_s）→ settle_s。
    relay.host(True) = 按下。→ (成功, 說明)"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    ch = getattr(relay, "channel", None)

    def press(sec, what, pre=None):
        with acting(f"PWR_SW {what}", ch=ch, sleep=sleep, now=now, log=log):
            if pre is not None:
                try:
                    m = pre()
                    if m:
                        log(m)
                except Exception as e:  # noqa: BLE001
                    log(f"⚠ 開機前確認 PS_ON 失敗：{type(e).__name__}: {e}")
                gap_wait(ch, sleep, now, log)               # 剛改過 PS_ON → 隔 RELAY_GAP_S 才按 PWR_SW
            log(f"⏻ PWR_SW {what}（{sec:g} s）")
            relay.host(True)
            try:
                sleep(sec)
            finally:
                relay.host(False)
                press_mark(sec, f"PWR_SW {what}")
    if hasattr(relay, "on_note"):
        relay.on_note = log
    log(f"⏻ PWR_SW 繼電器：{relay_name(relay)} CH{getattr(relay, 'channel', '?')}")
    press(long_s, "長按：強制關機")
    if on_off is not None:
        try:
            m = on_off()
            if m:
                log(m)
        except Exception as e:  # noqa: BLE001
            log(f"⚠ 關機期間的動作失敗：{type(e).__name__}: {e}")
    t0 = now()
    gap = max(gap_s, PWRSW_MIN_OFF_S)                 # 12-10：長按關機到短按開機至少 3 s
    while now() - t0 < gap and not stopped():
        sleep(min(POLL_S, gap))
    if stopped():
        return False, "已停止"
    press(short_s, "短按：開機", pson)
    t_on = now()
    nxt = PWRSW_PROGRESS_S
    while not stopped():
        if state() == "ok":
            break
        el = now() - t_on
        if el >= boot_s:
            return False, f"PWR_SW 開機 {boot_s:g} s 還沒連回"
        if el >= nxt:                                     # 0.114：等主機的 3 分鐘不再整段空白（看 log 就知道程式還活著）
            log(f"… PWR_SW 短按開機後 {nxt:g} s 還沒連回（最多等 {boot_s:g} s）")
            nxt += PWRSW_PROGRESS_S
        sleep(POLL_S)
    if stopped():
        return False, "已停止"
    sleep(settle_s)
    return True, f"PWR_SW 長按關機再開機後 {now() - t_on:.0f} s 連回"


def pwrsw_recover(S, state, ch, wiring="NO", log=print, stop_evt=None, ps=None, **kw):
    """開 PWR_SW 那顆繼電器 → pwrsw_cycle → 關。ch 沒設 → (False, …)。ps = PS_ON (通道, 接法)：短按開機前確認 PS_ON"""
    if ch_override(ch) is None:
        return False, "沒設 PWR_SW 繼電器通道"
    if ps and "pson" not in kw:
        kw["pson"] = lambda: pson_check(S, ps)
    try:
        r = open_relay(S, ch, wiring or "NO")
    except Exception as e:  # noqa: BLE001
        return False, f"PWR_SW 繼電器開不起來：{e}"
    try:
        return pwrsw_cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass


def pwrsw_reboot_cycle(relay, state, log=print, stop_evt=None, shutdown=None, during_off=None, retry_off=None,
                       on_boot=None, note=None, pson=None, off_s=OFF_S, boot_s=BOOT_S, settle_s=SETTLE_S, poll_s=POLL_S,
                       retry_after_s=RETRY_AFTER_S, retries=RETRIES, shutdown_s=PWRSW_SHUTDOWN_S,
                       off_settle_s=PWRSW_OFF_SETTLE_S, long_s=PWRSW_LONG_S, short_s=PWRSW_SHORT_S,
                       sleep=time.sleep, now=time.monotonic):
    """保險重開（12-09）：OS 正常關機 → 等連線斷再等 off_settle_s（主機停在 S5）→ during_off()（DUT 放電／ARB）
    → PWR_SW 短按開機（on_boot() 緊接著做）→ 等斷線後連回 → settle_s。PS_ON 繼電器完全不動。
    - 主機沒連著／關機指令送不出去／shutdown_s 內連線沒斷 → PWR_SW 長按 long_s 強制關機
    - 開機 retry_after_s 還沒連回 → 長按強制關機 → retry_off()（DUT 斷電）→ 短按再開一次（最多 retries 次）
    - pson：每次短按開機前先確認 PS_ON 在開機狀態（0.113）；每次按都鎖住繼電器（acting），不會跟別的動作疊在一起
    relay.host(True) = 按下電源鍵。→ (成功, 說明)；結束前一定放開電源鍵"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    ch = getattr(relay, "channel", None)

    def press(sec, what, pre=None):
        with acting(f"PWR_SW {what}", ch=ch, sleep=sleep, now=now, log=log):
            if pre is not None:
                run_hook(pre, "開機前確認 PS_ON ")
                gap_wait(ch, sleep, now, log)               # 剛改過 PS_ON → 隔 RELAY_GAP_S 才按 PWR_SW
            log(f"⏻ PWR_SW {what}（{sec:g} s）")
            relay.host(True)
            try:
                sleep(sec)
            finally:
                relay.host(False)
                press_mark(sec, f"PWR_SW {what}")

    def run_hook(fn, what):
        if fn is None:
            return
        try:
            m = fn()
            if m:
                log(m)
        except Exception as e:  # noqa: BLE001
            log(f"⚠ {what}失敗：{type(e).__name__}: {e}")

    def why():
        try:
            return str(note() or "").strip() if note is not None else ""
        except Exception:  # noqa: BLE001
            return ""

    if hasattr(relay, "on_note"):
        relay.on_note = log
    try:
        forced = False
        if state() == "ok" and shutdown is not None:
            try:
                how = shutdown()
                t_sd = now()
                while state() == "ok" and now() - t_sd < shutdown_s:
                    if stopped():
                        return False, "使用者停止"
                    sleep(poll_s)
                if state() != "ok":
                    log(f"⏻ 測試主機 OS 正常關機（{how}）：{now() - t_sd:.0f} s 後連線斷了 → 再等 {off_settle_s:g} s 關完")
                    sleep(off_settle_s)
                    mark_host_off(f"OS 正常關機（{how}）")
                else:
                    log(f"⚠ 送 OS 關機（{how}）{shutdown_s:g} s 連線還沒斷 → PWR_SW 長按強制關機")
                    forced = True
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 測試主機關機指令送不出去（{type(e).__name__}: {e}）→ PWR_SW 長按強制關機")
                forced = True
        else:
            off = host_known_off()
            if off is not None:
                # 0.123（12-11 實機 10:56:40 💡 按住 5 s 關掉主機 → 10:57:13 重開又先長按 10 s：主機關著時按住電源鍵 =
                #   先開機、約 4 s 後又被強制關 → 使用者「relay 開不了機」）→ 程式知道主機關著就不長按，直接短按開機
                #   （其實開著卡住的話，retry_after_s 後照樣長按重開）
                log(f"⏻ 測試主機沒連著，{time.strftime('%H:%M:%S', time.localtime(off[0]))} {off[1]}之後還沒開機（主機關著）"
                    "→ 不長按（關著長按會先開機再被強制關），直接短按開機")
            else:
                log("⚠ 測試主機沒連著（或沒有關機指令）→ PWR_SW 長按強制關機")
                forced = True
        if forced:
            press(long_s, "長按：強制關機")
        t_off = now()
        run_hook(during_off, "主機關機期間 DUT 上下電")
        while now() - t_off < max(off_s, PWRSW_MIN_OFF_S):    # 12-10：關機到短按開機至少 3 s
            if stopped():
                return False, "使用者停止"
            sleep(poll_s)
        if stopped():
            return False, "使用者停止"
        seen_lost = state() != "ok"
        press(short_s, "短按：開機", pson)
        t_on = t_note = now()
        run_hook(on_boot, "開機瞬間的動作")
        log(f"⏻ 等測試主機開機連回（最多 {boot_s:g} s）")
        n_retry = 0
        while now() - t_on < boot_s:
            if stopped():
                return False, "使用者停止"
            sleep(poll_s)
            if n_retry < retries and retry_after_s and now() - t_on >= retry_after_s:
                n_retry += 1
                w = why()
                log(f"⏻ 開機 {now() - t_on:.0f} s 還沒連回" + (f"（自動連線：{w}）" if w else "")
                    + f" → PWR_SW 長按關機再開一次（第 {n_retry} 次" + ("，DUT 先斷電" if retry_off is not None else "") + "）")
                press(long_s, "長按：強制關機")
                t_off = now()
                run_hook(retry_off, "重開前 DUT 斷電")
                while now() - t_off < max(off_s, PWRSW_MIN_OFF_S):
                    if stopped():
                        return False, "使用者停止"
                    sleep(poll_s)
                press(short_s, "短按：開機", pson)
                t_on = t_note = now()
                seen_lost = True
                continue
            if note is not None and now() - t_note >= 60.0:
                t_note = now()
                w = why()
                log(f"… 開機 {t_note - t_on:.0f} s 還沒連回" + (f"（自動連線：{w}）" if w else "（自動連線沒有新訊息）"))
            st = state()
            if st != "ok":
                seen_lost = True
            elif seen_lost:
                sleep(settle_s)
                return True, (f"測試主機重開完成（OS 關機 → PWR_SW 開機）：開機 {now() - t_on:.0f} s 後重新連上"
                              + (f"（第一次沒回來，PWR_SW 再重開 {n_retry} 次）" if n_retry else ""))
        if not seen_lost:
            return False, (f"PWR_SW 按了 {boot_s:g} s 測試主機連線一直沒斷 → 繼電器可能沒接到電源鍵，或接法（NO／NC）設反")
        w = why()
        return False, (f"測試主機 PWR_SW 開機後 {boot_s:g} s 內沒連回來" + (f"（PWR_SW 再重開 {n_retry} 次也一樣）" if n_retry else "")
                       + " → 需人工處理" + (f"（自動連線：{w}）" if w else ""))
    except Exception as e:  # noqa: BLE001
        return False, f"測試主機重開失敗：{type(e).__name__}: {e}"
    finally:
        try:
            relay.host(False)
        except Exception:  # noqa: BLE001
            pass


def pwrsw_reboot(S, state, ch, wiring="NO", link=None, log=print, stop_evt=None, ps=None, **kw):
    """開 PWR_SW 繼電器 → pwrsw_reboot_cycle（link 有給 → OS 關機用 os_shutdown(link)）→ 關。→ (成功, 說明)
    ps = PS_ON (通道, 接法)：每次短按開機前確認 PS_ON 在開機狀態（0.113）"""
    if ch_override(ch) is None:
        return False, "沒設 PWR_SW 繼電器通道"
    if ps and "pson" not in kw:
        kw["pson"] = lambda: pson_check(S, ps)
    try:
        r = open_relay(S, ch, wiring or "NO")
    except Exception as e:  # noqa: BLE001
        return False, f"PWR_SW 繼電器開不起來：{e}"
    if link is not None and "shutdown" not in kw:
        kw["shutdown"] = lambda: os_shutdown(link)
    try:
        return pwrsw_reboot_cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass


def pwrsw_shutdown_cycle(relay, state, log=print, stop_evt=None, shutdown=None, shutdown_s=PWRSW_SHUTDOWN_S,
                         off_settle_s=PWRSW_OFF_SETTLE_S, long_s=PWRSW_LONG_S, poll_s=POLL_S,
                         sleep=time.sleep, now=time.monotonic):
    """0.123（12-11 使用者：「再加一個關機」）：只關機、不開機。
    主機連著 → OS 正常關機（等連線斷、再等 off_settle_s 關完）；送不出去或 shutdown_s 內沒斷 → PWR_SW 長按強制關機。
    主機沒連著 → 程式知道關著（host_known_off）就不按（關著長按 = 先開機再被強制關）；不知道 → 長按強制關機。
    relay = None（沒設 PWR_SW）→ 只能 OS 關機。→ (成功, 說明)"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    ch = getattr(relay, "channel", None)

    def force(why):
        if relay is None:
            return False, why + "，但沒設 PWR_SW 繼電器通道 → 不能強制關機（請長按測試主機電源鍵）"
        log(f"⚠ {why} → PWR_SW 長按強制關機")
        with acting("PWR_SW 長按：強制關機", ch=ch, sleep=sleep, now=now, log=log):
            log(f"⏻ PWR_SW 長按：強制關機（{long_s:g} s）")
            relay.host(True)
            try:
                sleep(long_s)
            finally:
                relay.host(False)
                press_mark(long_s, "PWR_SW 長按：強制關機")
        return True, f"測試主機已強制關機（PWR_SW 長按 {long_s:g} s）"

    if relay is not None and hasattr(relay, "on_note"):
        relay.on_note = log
    if state() == "ok":
        if shutdown is None:
            return force("沒有 OS 關機指令")
        try:
            how = shutdown()
        except Exception as e:  # noqa: BLE001
            return force(f"測試主機關機指令送不出去（{type(e).__name__}: {e}）")
        t_sd = now()
        while state() == "ok" and now() - t_sd < shutdown_s:
            if stopped():
                return False, "使用者停止"
            sleep(poll_s)
        if state() == "ok":
            return force(f"送 OS 關機（{how}）{shutdown_s:g} s 連線還沒斷")
        log(f"⏻ 測試主機 OS 正常關機（{how}）：{now() - t_sd:.0f} s 後連線斷了 → 再等 {off_settle_s:g} s 關完")
        sleep(off_settle_s)
        mark_host_off(f"OS 正常關機（{how}）")
        return True, f"測試主機已關機（OS 正常關機：{how}）"
    off = host_known_off()
    if off is not None:
        msg = (f"測試主機已經關著（{time.strftime('%H:%M:%S', time.localtime(off[0]))} {off[1]}之後還沒開機）"
               "→ 不用再按（關著長按會先開機再被強制關）")
        log("⏻ " + msg)
        return True, msg
    return force("測試主機沒連著")


def pwrsw_shutdown(S, state, ch, wiring="NO", link=None, log=print, stop_evt=None, **kw):
    """0.123：開 PWR_SW 繼電器（沒設 → 只做 OS 關機）→ pwrsw_shutdown_cycle → 關。→ (成功, 說明)"""
    r = None
    if ch_override(ch) is not None:
        try:
            r = open_relay(S, ch, wiring or "NO")
        except Exception as e:  # noqa: BLE001
            log(f"⚠ PWR_SW 繼電器開不起來：{e}（只能 OS 關機）")
    if link is not None and "shutdown" not in kw:
        kw["shutdown"] = lambda: os_shutdown(link)
    try:
        return pwrsw_shutdown_cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            if r is not None:
                r.close()
        except Exception:  # noqa: BLE001
            pass


def pwrsw_press(S, ch, wiring="NO", secs=PWRSW_SHORT_S, sleep=time.sleep, now=time.monotonic, ps=None):
    """12-10 使用者：「下了 pwr_sw 也沒反應」「按了沒跳出」→ 暫停等主機的提示視窗可以手動按 PWR_SW：
    PWR_SW 那顆繼電器按住 secs 秒再放開（長按 PWRSW_LONG_S = 強制關機；短按 PWRSW_SHORT_S = 開機）。→ 說明
    「PWR_SW 也要有」interval：長按放開未滿 PWRSW_MIN_OFF_S 就按短按 → 先等滿。
    0.113：繼電器正在做別的動作 → RelayBusy（不排隊）；短按前確認 PS_ON（ps）在開機狀態；說明寫出是哪塊板"""
    if ch_override(ch) is None:
        raise ValueError("沒設 PWR_SW 繼電器通道")
    long_ = secs >= 2.0
    n = ch_override(ch)
    with acting(f"手動 PWR_SW {'長按' if long_ else '短按'} {secs:g} s", wait=False, now=now, ch=n, sleep=sleep) as act:
        waited = 0.0
        t_l = _PWRSW_LAST_OFF.get("t")
        if not long_ and t_l is not None:
            waited = PWRSW_MIN_OFF_S - (now() - t_l)
            if waited > 0:
                sleep(waited)
        pre = pson_check(S, ps, now=now) if (ps and not long_) else ""
        gap = act.waited + (gap_wait(n, sleep, now) if pre else 0.0)
        r = open_relay(S, ch, wiring or "NO")
        try:
            r.host(True)
            try:
                sleep(secs)
            finally:
                r.host(False)
                if long_:
                    _PWRSW_LAST_OFF["t"] = now()
                else:
                    _PWRSW_LAST_OFF["t"] = None
                press_mark(secs, "手動 PWR_SW 長按（強制關機）")
            g = _guard_notes(r)
            return ((pre + "；") if pre else "") + (
                f"PWR_SW CH{r.channel} 按住 {secs:g} s 已放開［{relay_name(r)}］"
                + (f"（長按關機才 {PWRSW_MIN_OFF_S - waited:.1f} s → 先等 {waited:.1f} s 才按，至少間隔 {PWRSW_MIN_OFF_S:g} s）"
                   if waited > 0 else "")
                + (f"（跟 PS_ON 至少隔 {RELAY_GAP_S:g} s：先等 {gap:.1f} s 才按）" if gap > 0.05 else "")
                + (f"；{g}" if g else ""))
        finally:
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass


def relay_blink(S, ch, secs=BLINK_S, sleep=time.sleep, normal=None, now=time.monotonic):
    """找哪顆繼電器接哪裡：CHn 反轉 secs 秒再回來（看繼電器板的燈／聽喀聲）→ 說明。
    注意：PS_ON 那顆反轉 = 主機斷電；PWR_SW 那顆 = 按住電源鍵（5 s = 長按，開著的主機會被強制關機）。
    12-10「PS_ON 不能馬上 on-off-on」→ 至少 PSON_MIN_OFF_S；12-10 使用者「💡 PS_ON、💡 PWR_SW 改到 5 秒」→ BLINK_S。
    0.113：normal（正常狀態：吸合 True／釋放 False）有給 → 從正常狀態反轉、測完回到正常狀態；
    讀到的不是正常狀態（板子狀態亂掉，例：PS_ON 讀回吸合 = PSU 被斷電）→ 說明裡寫出來、測完一樣回到正常狀態。
    沒給 → 照舊回到讀到的狀態。繼電器正在做別的動作 → RelayBusy"""
    if ch_override(ch) is None:
        raise ValueError(f"通道要 1–8：{ch}")
    n = ch_override(ch)
    with acting(f"💡 CH{n} 測試 {secs:g} s", wait=False, ch=n, sleep=sleep, now=now) as act:
        r = open_relay(S, ch, "NO")
        try:
            g = r.b.get(r.channel) if r.b is not None else None
            before = bool(g) if g is not None else False
            base = before if normal is None else bool(normal)
            r.set_relay(not base)
            try:
                sleep(secs)
            finally:
                r.set_relay(base)
            st = lambda v: "吸合" if v else "釋放"          # noqa: E731
            txt = (f"CH{r.channel}：{st(base)} → {st(not base)} {secs:g} s 再回到{st(base)}［{relay_name(r)}］"
                   + (f"（跟另一路至少隔 {RELAY_GAP_S:g} s：先等 {act.waited:.1f} s）" if act.waited > 0.05 else ""))
            if normal is not None and g is not None and before != base:
                txt += (f"（⚠ 原本讀回{st(before)}，不是正常狀態 → 已回到{st(base)}；"
                        "繼電器板可能被干擾過，按了沒動作請拔插繼電器 USB）")
            gn = _guard_notes(r)
            return txt + (f"；{gn}" if gn else "")
        finally:
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass


def pson_on(relay, t_off, log=print, sleep=time.sleep, now=time.monotonic, min_off=PSON_MIN_OFF_S):
    """PS_ON# 拉低開機前確認放開已滿 min_off 秒（不滿 → 等到滿；停止、出錯也一樣等，不會 on-off-on）。→ 實際斷電秒數"""
    left = min_off - (now() - t_off)
    if left > 0.05:
        log(f"⏻ PS_ON# 放開才 {now() - t_off:.1f} s → 再等 {left:.1f} s 才拉低開機（斷電太短主機會卡 Q-code 00）")
        sleep(left)
    ch = getattr(relay, "channel", None)
    gap_wait(ch, sleep, now, log)                         # 12-10：PWR_SW 剛動過 → PS_ON 至少隔 RELAY_GAP_S
    relay.host(True)
    mark(ch, now)
    return now() - t_off


def cycle(relay, state, log=print, stop_evt=None, off_s=OFF_S, drop_s=DROP_S, boot_s=BOOT_S, settle_s=SETTLE_S,
          poll_s=POLL_S, sleep=time.sleep, now=time.monotonic, during_off=None, note=None,
          retry_after_s=RETRY_AFTER_S, retries=RETRIES, retry_off=None, shutdown=None,
          shutdown_s=SHUTDOWN_S, shutdown_settle_s=SHUTDOWN_SETTLE_S, on_boot=None):
    """用繼電器重開測試主機一次。state() → "ok"／"lost"／"off"（u2core.pclink.linux_state）。
    during_off()：主機斷電期間要做的事（12-04：DUT VIN 也斷電再上電，SSD 才會真的 POR）；做完才拉低開機。
    note()：自動連線現在的狀況（pclink.autolink_note）；12-08 實機主機開機後 4 分鐘都沒連回、重開程式馬上連上 →
    等開機時每 60 s 記一次，逾時說明也帶上，下次才看得出卡在哪。
    shutdown()：PS_ON 放開前先叫 OS 正常關機（12-08），等連線斷（最多 shutdown_s）再等 shutdown_settle_s 才斷電；
    主機沒連著／送不出去 → 照舊直接斷電。
    retry_off()：開機 retry_after_s 還沒回來、PS_ON 再重開那次，主機斷電期間要做的事（12-08：DUT VIN 先斷電）。
    → (成功, 說明)。任何情況下結束前都會把 PS_ON# 拉回開機。"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    if hasattr(relay, "on_note"):                     # 12-09：USB 繼電器掉線→重新連上的經過也寫進 log
        relay.on_note = log
    t0 = t_rel = now()
    try:
        if shutdown is not None and state() == "ok":
            try:
                how = shutdown()
                t_sd = now()
                while state() == "ok" and now() - t_sd < shutdown_s:
                    if stopped():
                        return False, "使用者停止"
                    sleep(poll_s)
                down = state() != "ok"
                if down:
                    sleep(shutdown_settle_s)
                log(f"⏻ 測試主機先正常關機（{how}）："
                    + (f"{now() - t_sd:.0f} s 後連線斷了 → 再放開 PS_ON" if down
                       else f"{shutdown_s:g} s 內連線沒斷（可能沒關機權限）→ 直接放開 PS_ON"))
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 測試主機關機指令送不出去（{type(e).__name__}: {e}）→ 直接放開 PS_ON")
            t0 = now()
        log(f"⏻ 測試主機重開：PS_ON# 放開（{relay.desc() if hasattr(relay, 'desc') else 'USB 繼電器'}）")
        gap_wait(getattr(relay, "channel", None), sleep, now, log)   # 12-10：PS_ON／PWR_SW 至少隔 RELAY_GAP_S
        relay.host(False)
        mark(getattr(relay, "channel", None), now)
        t_rel = now()
        if during_off is not None:
            try:
                msg = during_off()
                if msg:
                    log(msg)
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 主機斷電期間 DUT 上下電失敗：{type(e).__name__}: {e}")
        off_need = max(off_s, PSON_MIN_OFF_S)
        while True:                                   # 停 off_s（看到斷線也至少停 off_s；12-10 起至少 PSON_MIN_OFF_S）
            dt = now() - t0
            if stopped():
                return False, "使用者停止"
            if dt >= off_need and (state() != "ok" or dt >= drop_s):
                break
            sleep(poll_s)
        gone = state() != "ok"
        pson_on(relay, t_rel, log, sleep, now)
        t_on = now()
        if on_boot is not None:                      # 12-09：PS_ON 一拉低馬上做（「主機開機瞬間 DUT 上電」）
            try:
                on_boot()
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 開機瞬間的動作失敗：{type(e).__name__}: {e}")
        log(f"⏻ PS_ON# 拉低（開機），斷電 {t_on - t0:.0f} s → 等測試主機斷線再連回（最多 {boot_s:g} s）")
        # 12-04 實機：PS_ON 放開 40 s 內 pclink 還是 "ok"（斷線偵測要 1 分多鐘）→ 開機後一定要先看到「斷線」，
        # 再看到「連上」才算回來；不然會把舊連線當成已經開機完成。
        seen_lost = gone
        t_note = t_on

        def why():
            try:
                return str(note() or "").strip() if note is not None else ""
            except Exception:  # noqa: BLE001
                return ""
        n_retry = 0
        while now() - t_on < boot_s:
            if stopped():
                return False, "使用者停止"
            sleep(poll_s)
            if n_retry < retries and retry_after_s and now() - t_on >= retry_after_s:
                # 12-08 實機（Test ID 10 100 %／105 %）：開機後 4 分鐘都沒回來、連線埠也沒開 → 多半是主機開機卡住（不是 DUT）
                # → 再用 PS_ON 重開一次，重新計時
                n_retry += 1
                w = why()
                log(f"⏻ 開機 {now() - t_on:.0f} s 還沒連回（平常約 50 s）" + (f"（自動連線：{w}）" if w else "")
                    + f" → PS_ON 再重開一次（第 {n_retry} 次" + ("，DUT 先斷電" if retry_off is not None else "") + "）")
                gap_wait(getattr(relay, "channel", None), sleep, now, log)
                relay.host(False)
                mark(getattr(relay, "channel", None), now)
                t_off = t_rel = now()
                if retry_off is not None:
                    try:
                        msg = retry_off()
                        if msg:
                            log(msg)
                    except Exception as e:  # noqa: BLE001
                        log(f"⚠ 重開前 DUT 斷電失敗：{type(e).__name__}: {e}")
                while now() - t_off < max(off_s, PSON_MIN_OFF_S):
                    if stopped():
                        return False, "使用者停止"
                    sleep(poll_s)
                pson_on(relay, t_rel, log, sleep, now)
                t_on = t_note = now()
                seen_lost = True
                continue
            if note is not None and now() - t_note >= 60.0:
                t_note = now()
                w = why()
                log(f"… 開機 {t_note - t_on:.0f} s 還沒連回" + (f"（自動連線：{w}）" if w else "（自動連線沒有新訊息）"))
            st = state()
            if st != "ok":
                seen_lost = True
            elif seen_lost:
                sleep(settle_s)
                return True, (f"測試主機重開完成：開機 {now() - t_on:.0f} s 後重新連上"
                              + (f"（第一次開機沒回來，PS_ON 再重開 {n_retry} 次"
                                 + ("、DUT 斷電" if retry_off is not None else "") + "）" if n_retry else ""))
        if not seen_lost:
            return False, (f"PS_ON 放開／拉低後 {boot_s + (t_on - t0):.0f} s 測試主機連線一直沒斷 → "
                           "繼電器可能沒接到 PS_ON#，或接法（NC／NO）設反")
        w = why()
        return False, (f"測試主機重開後 {boot_s:g} s 內沒連回來"
                       + (f"（PS_ON 再重開 {n_retry} 次" + ("、DUT 斷電" if retry_off is not None else "") + "也一樣）"
                          if n_retry else "")
                       + " → 需人工處理" + (f"（自動連線：{w}）" if w else ""))
    except Exception as e:  # noqa: BLE001
        return False, f"測試主機重開失敗：{type(e).__name__}: {e}"
    finally:
        try:
            if getattr(relay, "host_state", True) is False:
                # 12-10：按停止／出錯也不能馬上 on-off-on → 放開未滿 PSON_MIN_OFF_S 先等滿再開機
                pson_on(relay, t_rel, log, sleep, now)
        except Exception:  # noqa: BLE001
            pass


def reboot(S, state, log=print, stop_evt=None, relay_ch=None, relay_wiring=None, **kw):
    """連繼電器 → cycle → 關繼電器。→ (成功, 說明)；relay_ch／relay_wiring = UI 選的 PS_ON 通道／接法（沒給 → 共用設定）"""
    try:
        r = open_relay(S, relay_ch, relay_wiring)
    except Exception as e:  # noqa: BLE001
        return False, f"USB 繼電器開不起來：{e}"
    try:
        return cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
