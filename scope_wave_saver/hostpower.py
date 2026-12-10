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

import time

OFF_S = 5.0           # PS_ON# 放開多久就開機（12-04 使用者：「USB relay … 改為 5 秒開機」）
# 12-10 使用者：「PS_ON 不能馬上 on-off-on，要有 interval，不然會停在 00」「SPOR ps on 至少是 3 秒以上」「PWR_SW 也要有」
# （12:04 點 💡 PS_ON 斷電 0.6 s 就開 → Q-code 00）→ 主機斷電後，任何路徑（正常開機、按停止、出錯、💡、暫停視窗手動按鈕）
# 都至少停這麼久才再開機：PS_ON# 放開 → 拉低、PWR_SW 長按（強制關機）放開 → 短按
PSON_MIN_OFF_S = 3.0
PWRSW_MIN_OFF_S = 3.0
_PWRSW_LAST_OFF = {"t": None}   # pwrsw_press 長按放開的時間（暫停視窗手動按：長按完馬上按短按也要等滿）
DROP_S = 5.0          # 不等 pclink 偵測斷線（實機要 1 分多鐘）：放開 OFF_S 就拉低開機；開機後再等「斷線 → 連上」
BOOT_S = 240.0        # 開機到 agent 重新連上最多多久
RETRY_AFTER_S = 120.0 # 12-08 實機：主機偶爾開機後一直沒回來（平常 50 s；沒接螢幕看不到卡在哪）→ 120 s 還沒回來就 PS_ON 再重開一次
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
PWRSW_LONG_S = 6.0
PWRSW_GAP_S = 5.0
PWRSW_SHORT_S = 0.5
PWRSW_BOOT_S = 180.0
# 12-09 使用者：「保險做法做選單：OS 關機 → PWR_SW 短按開機」→ 每個 case 走跟人手一樣的開關機路徑（主機板自己控 PS_ON），
# 避免 PS_ON 硬切讓 PCH 電源狀態對不上卡 Q-code 00
PWRSW_SHUTDOWN_S = 60.0     # 送 OS 關機後最多等多久看到連線斷（心跳偵測慢）；等不到 → 長按強制關機
PWRSW_OFF_SETTLE_S = 15.0   # 連線斷了再等 OS 關完（停在 S5）才短按開機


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


def open_relay(S, ch=None, wiring=None):
    """連上 USB 繼電器 → Relay（失敗丟例外）"""
    from u2core import usbrelay as UR
    be, sn, ch, wr = relay_settings(S, ch, wiring)
    r = UR.Relay(be, sn, ch, wr)
    r.connect()
    return r


def pwrsw_cycle(relay, state, log=print, stop_evt=None, long_s=PWRSW_LONG_S, gap_s=PWRSW_GAP_S, short_s=PWRSW_SHORT_S,
                boot_s=PWRSW_BOOT_S, settle_s=SETTLE_S, sleep=time.sleep, now=time.monotonic, on_off=None):
    """PWR_SW 繼電器模擬按電源鍵：長按 long_s（強制關機）→ 放開等 gap_s（on_off：這時候做的事，例如 DUT 斷電）
    → 短按 short_s（開機）→ 等測試主機連回（state()=="ok"，最多 boot_s）→ settle_s。relay.host(True) = 按下。
    → (成功, 說明)"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    def press(sec, what):
        log(f"⏻ PWR_SW {what}（{sec:g} s）")
        relay.host(True)
        try:
            sleep(sec)
        finally:
            relay.host(False)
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
    press(short_s, "短按：開機")
    t_on = now()
    while not stopped():
        if state() == "ok":
            break
        if now() - t_on >= boot_s:
            return False, f"PWR_SW 開機 {boot_s:g} s 還沒連回"
        sleep(POLL_S)
    if stopped():
        return False, "已停止"
    sleep(settle_s)
    return True, f"PWR_SW 長按關機再開機後 {now() - t_on:.0f} s 連回"


def pwrsw_recover(S, state, ch, wiring="NO", log=print, stop_evt=None, **kw):
    """開 PWR_SW 那顆繼電器 → pwrsw_cycle → 關。ch 沒設 → (False, …)"""
    if ch_override(ch) is None:
        return False, "沒設 PWR_SW 繼電器通道"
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
                       on_boot=None, note=None, off_s=OFF_S, boot_s=BOOT_S, settle_s=SETTLE_S, poll_s=POLL_S,
                       retry_after_s=RETRY_AFTER_S, retries=RETRIES, shutdown_s=PWRSW_SHUTDOWN_S,
                       off_settle_s=PWRSW_OFF_SETTLE_S, long_s=PWRSW_LONG_S, short_s=PWRSW_SHORT_S,
                       sleep=time.sleep, now=time.monotonic):
    """保險重開（12-09）：OS 正常關機 → 等連線斷再等 off_settle_s（主機停在 S5）→ during_off()（DUT 放電／ARB）
    → PWR_SW 短按開機（on_boot() 緊接著做）→ 等斷線後連回 → settle_s。PS_ON 繼電器完全不動。
    - 主機沒連著／關機指令送不出去／shutdown_s 內連線沒斷 → PWR_SW 長按 long_s 強制關機
    - 開機 retry_after_s 還沒連回 → 長按強制關機 → retry_off()（DUT 斷電）→ 短按再開一次（最多 retries 次）
    relay.host(True) = 按下電源鍵。→ (成功, 說明)；結束前一定放開電源鍵"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    def press(sec, what):
        log(f"⏻ PWR_SW {what}（{sec:g} s）")
        relay.host(True)
        try:
            sleep(sec)
        finally:
            relay.host(False)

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
                else:
                    log(f"⚠ 送 OS 關機（{how}）{shutdown_s:g} s 連線還沒斷 → PWR_SW 長按強制關機")
                    forced = True
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 測試主機關機指令送不出去（{type(e).__name__}: {e}）→ PWR_SW 長按強制關機")
                forced = True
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
        press(short_s, "短按：開機")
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
                press(short_s, "短按：開機")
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


def pwrsw_reboot(S, state, ch, wiring="NO", link=None, log=print, stop_evt=None, **kw):
    """開 PWR_SW 繼電器 → pwrsw_reboot_cycle（link 有給 → OS 關機用 os_shutdown(link)）→ 關。→ (成功, 說明)"""
    if ch_override(ch) is None:
        return False, "沒設 PWR_SW 繼電器通道"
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


def pwrsw_press(S, ch, wiring="NO", secs=PWRSW_SHORT_S, sleep=time.sleep, now=time.monotonic):
    """12-10 使用者：「下了 pwr_sw 也沒反應」「按了沒跳出」→ 暫停等主機的提示視窗可以手動按 PWR_SW：
    PWR_SW 那顆繼電器按住 secs 秒再放開（長按 PWRSW_LONG_S = 強制關機；短按 PWRSW_SHORT_S = 開機）。→ 說明
    「PWR_SW 也要有」interval：長按放開未滿 PWRSW_MIN_OFF_S 就按短按 → 先等滿"""
    if ch_override(ch) is None:
        raise ValueError("沒設 PWR_SW 繼電器通道")
    long_ = secs >= 2.0
    waited = 0.0
    t_l = _PWRSW_LAST_OFF.get("t")
    if not long_ and t_l is not None:
        waited = PWRSW_MIN_OFF_S - (now() - t_l)
        if waited > 0:
            sleep(waited)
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
        return (f"PWR_SW CH{r.channel} 按住 {secs:g} s 已放開"
                + (f"（長按關機才 {PWRSW_MIN_OFF_S - waited:.1f} s → 先等 {waited:.1f} s 才按，至少間隔 {PWRSW_MIN_OFF_S:g} s）"
                   if waited > 0 else ""))
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass


def relay_blink(S, ch, secs=0.6, sleep=time.sleep):
    """找哪顆繼電器接哪裡：CHn 反轉 secs 秒再回原狀（看繼電器板的燈／聽喀聲）→ 說明。
    注意：PS_ON 那顆反轉 = 主機斷電；PWR_SW 那顆 = 按一下電源鍵。
    12-10「PS_ON 不能馬上 on-off-on」→ gui 點 PS_ON 用 secs = PSON_MIN_OFF_S"""
    if ch_override(ch) is None:
        raise ValueError(f"通道要 1–8：{ch}")
    r = open_relay(S, ch, "NO")
    try:
        g = r.b.get(r.channel) if r.b is not None else None
        before = bool(g) if g is not None else False
        r.set_relay(not before)
        try:
            sleep(secs)
        finally:
            r.set_relay(before)
        return f"CH{r.channel}：{'釋放 → 吸合' if not before else '吸合 → 釋放'} {secs:g} s 再回到{'吸合' if before else '釋放'}"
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
    relay.host(True)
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
        relay.host(False)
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
                relay.host(False)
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
