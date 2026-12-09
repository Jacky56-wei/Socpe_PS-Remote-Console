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
POLL_S = 1.0


def os_shutdown(link):
    """叫測試主機 OS 正常關機（Linux u2agent：systemctl poweroff；Windows w2agent：@poweroff）。
    指令背景執行、馬上回來；送不出去丟例外。→ 說明"""
    h = link.host()
    win = False
    try:
        win = bool(h.is_windows())
    except Exception:  # noqa: BLE001
        pass
    h.run("@poweroff" if win else LINUX_POWEROFF, timeout=15)
    return "Windows shutdown /s" if win else "Linux systemctl poweroff"


def relay_settings(S):
    """All in Test 共用設定 → (backend, serial, channel, wiring)"""
    from u2core import usbrelay as UR

    def tv(tab, name, default):
        try:
            return str(S.tab_var(tab, name, default).get() or default)
        except Exception:  # noqa: BLE001
            return default
    try:
        ch = int(float(tv("spor", "relay_ch", "1")))
    except ValueError:
        ch = 1
    return (tv("usbrelay", "backend", UR.BACKENDS[0]), tv("usbrelay", "serial", "自動"), ch,
            UR.wiring_key(tv("spor", "relay_wiring", "nc")))


def open_relay(S):
    """連上 USB 繼電器 → Relay（失敗丟例外）"""
    from u2core import usbrelay as UR
    be, sn, ch, wr = relay_settings(S)
    r = UR.Relay(be, sn, ch, wr)
    r.connect()
    return r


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
    t0 = now()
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
        if during_off is not None:
            try:
                msg = during_off()
                if msg:
                    log(msg)
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 主機斷電期間 DUT 上下電失敗：{type(e).__name__}: {e}")
        while True:                                   # 停 off_s（看到斷線也至少停 off_s）
            dt = now() - t0
            if stopped():
                return False, "使用者停止"
            if dt >= off_s and (state() != "ok" or dt >= drop_s):
                break
            sleep(poll_s)
        gone = state() != "ok"
        relay.host(True)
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
                t_off = now()
                if retry_off is not None:
                    try:
                        msg = retry_off()
                        if msg:
                            log(msg)
                    except Exception as e:  # noqa: BLE001
                        log(f"⚠ 重開前 DUT 斷電失敗：{type(e).__name__}: {e}")
                while now() - t_off < off_s:
                    if stopped():
                        return False, "使用者停止"
                    sleep(poll_s)
                relay.host(True)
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
                relay.host(True)
        except Exception:  # noqa: BLE001
            pass


def reboot(S, state, log=print, stop_evt=None, **kw):
    """連繼電器 → cycle → 關繼電器。→ (成功, 說明)"""
    try:
        r = open_relay(S)
    except Exception as e:  # noqa: BLE001
        return False, f"USB 繼電器開不起來：{e}"
    try:
        return cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
