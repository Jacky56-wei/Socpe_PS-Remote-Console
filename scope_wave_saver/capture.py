# -*- coding: utf-8 -*-
"""連續擷取（觸發次數 N 或一直到 ■ 停止）：每次觸發自動存一組，帶序號，外加跨次數的 summary.csv。

每一次（照 u2core/scope8208 arm_single / wait_acq、u2core/scope2 wait_b 的順序）：
  1. 兩台都要已連線（斷線 → 暫停，等重連；空檔寫紀錄 ＋ summary 備註）
  2. 輔 SLAVE 先 arm：STOP → INR?（清除）→ TRIG_MODE SINGLE → 讀回 TRIG_MODE? = SINGLE
  3. 主 MASTER 再 arm（同上）→ 等 pre-trigger 填滿（5·T/div + TRIG_DELAY，+ max(0.2 s, 5 %)）→「等觸發」
  4. 等主觸發：每 15 ms INR? bit0（每第 10 次改問 TRIG_MODE? = STOP）
  5. 主觸發後等輔（≤ SLAVE_WAIT_S）→ 兩台 WaitUntilIdle → 才讀
  6. 讀：兩台 SCREEN_DUMP、開啟通道 Cn:WAVEFORM? ALL
  7. 存：<序號>_TID<n>_Case<nn>_Loop<n>_畫面_上下.png（上下無縫；0.099 起圖片／波形檔帶 TID／Case／Loop）、兩台原始實圖、.trc / CSV / NPZ、info.json、
     <序號>_波形.png（各通道，PC 畫）、<序號>_ARB波形.png（這個 ARB case；報告用）
     （2026-12-02 使用者：「控制 ARB 加兩台示波器波形抓取」「多一個自動認碟功能」→ 拿掉 P 量測、時序、突波雜訊、規格判比）
  ARB（N6705，cfg["arb"]）：兩台 arm 完 → 下載各通道 ARB（每次擷取用掃描的下一個值）→ OUTP ON → INIT:TRAN → *TRG
     → 等主觸發（逾時 = ARB 長度 + 1 s；沒觸發 = DUT 沒掉電 / 觸發條件沒成立）
       ● 2026-11-29 使用者：「沒觸發也可存波形 + auto scale」→ cfg["force_on_miss"]（預設開）：主送 FRTR 強制擷取
         （輔沒跟就也送 FRTR），一樣存波形、summary「觸發方式」= 未觸發 → 強制擷取；
         （12-07 起）每次擷取後都自動檢查兩台波形：削頂／出畫面的通道放大 V/div（保留 0 V 位置，分層不變；autorange，_auto_range），
         預期電壓 cfg["autoscale"]（VIN／VBUS = 這組 ARB 最高電壓），調完讀回 → emit("vdiv")；正常的通道不動。
         關掉 → 舊行為：summary 記「未觸發」、不存波形
     Test ID（SV3／5／10／11／12）：每個 case 一列寫到 TestID_結果.csv（Case | 條件 | Point | 觸發 | PC recognition | Notes）
     停止 / 錯誤 → N6705 安全中止（ABOR:TRAN → OUTP OFF，或維持最後電壓）
  7a. 各 rail Rise／Fall time、Δt（對 VIN）＋ 跨次數平均 → rail_時序整理.csv（railstat.py；12-02 使用者要的整理表）
  7b. 上電後自動 NVMe rescan（選用，nvmecheck.py 背景執行）→ 判定寫入 summary.csv、info.json、nvme_check.log
  8. summary.csv 加一列（序號、時間、上電 / 下電、觸發方式、輔有沒有觸發、ARB、NVMe 認碟判定）
  9. 全部結束 → HTML 報告（report.py；檔名同資料夾 TestIDn_SV item_案子_容量_版本_日期.html：測試資訊、儀器型號、中控電腦、結果總覽、Test ID 結果、Rail 時序整理、每次上下實圖）
資料夾：<存到>\\TestID10_Voltage margin_PJ2_960G_A1_20261210\\0001_Case01_第1輪\\0001_TID10_Case01_Loop1_畫面_上下.png …、summary.csv 在整輪資料夾。
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import re
import threading
import time

import numpy as np

from . import composite as CP
from . import nvmecheck as NV
from . import nvmehost as NH
from . import sequencing as SQ
from .lecroy import first_block, parse_wavedesc, saturated
from .rails import NAMES as NAMES_DEF
from .link import Disconnected

POLL_S = 0.015
FORCE_WAIT_S = 3.0
TID_HEAD = ["序號", "Test ID", "Case", "條件", "Point", "觸發", "PC recognition", "Notes", "資料夾"]
ARM_CONFIRM_S = 5.0
SLAVE_WAIT_S = 3.0
INR_NEW_SIGNAL = 0x0001


def _num(s):
    import re
    m = re.search(r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", str(s))
    return float(m.group()) if m else None



LOW_FRAC = 0.1          # ARB 準位 ≤ 最高電壓 10 % 算「0 V／DUT 沒電」
# 12-08 使用者：「180 秒沒認到碟就 fail」「不用一直累加秒數去一定要認到碟，不然有些 case 時間花太久」
# → 主機關著上電的 case：PS_ON 拉低開機起 180 s 內沒認到 → FAIL，不再 PS_ON 重試、不再重開主機確認（cfg nvme.fail_s 可改）
HOSTOFF_FAIL_S = 180.0
OFF_S_DEF = 5.0         # ramp up 前先下電：降到 0 V 後至少停這麼久（DUT 完全斷電）。12-07 使用者：「PLP 有放電時間，
                        # 每次 PC on/off 時間要大於 3~5 秒」→ 1 s 改 5 s


def _arb_levels(cfg):
    """ARB 的 (開始電壓, 結束後電壓, 最高電壓)；結束後 = Last Arb Value 停在最後點，否則回 DC 值"""
    try:
        from u2core import arbmodule as AM
        pts = AM.expand(cfg, tail=False, cycles=1)["points"]
    except Exception:  # noqa: BLE001
        pts = []
    if not pts:
        return 0.0, 0.0, 0.0
    vs = [float(v) for _t, v in pts]
    end = vs[-1] if getattr(cfg, "last_value", False) else float(getattr(cfg, "dc_value", vs[-1]) or 0.0)
    return vs[0], end, max(max(vs), end)

class TriggerTimeout(RuntimeError):
    pass


class Stopped(RuntimeError):
    pass


def arm_single(link, stop_evt=None):
    """STOP → INR?（清除）→ TRIG_MODE SINGLE → 讀回 TRIG_MODE? = SINGLE → True / None（未確認）"""
    link.w("STOP")
    try:
        link.q("INR?")
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        pass
    link.w("TRIG_MODE SINGLE")
    t_end = time.time() + ARM_CONFIRM_S
    while time.time() < t_end:
        if stop_evt is not None and stop_evt.is_set():
            raise Stopped()
        if "SING" in str(link.q("TRIG_MODE?")).upper():
            return True
        time.sleep(0.01)
    return None


def pretrig_s(link):
    try:
        td = _num(link.q("TIME_DIV?")) or 0.0
        dl = _num(link.q("TRIG_DELAY?")) or 0.0
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        return 0.0
    # 12-04 實機：輔 50 ms/div、Delay 0.719 s（觸發點在畫面右邊外面）→ 觸發前要先收滿 0.969 s；
    # 以前上限卡在 10 格（0.5 s），ARB 太早啟動 → 輔 7 次只觸發 3 次。改成照實際的觸發前長度（最多 30 s）
    return min(max(5.0 * td + dl, 0.0), 30.0) if td > 0 else 0.0


def posttrig_s(link):
    """觸發後還要收的時間（s）：10 格 − 觸發前。12-08 Ramp down 輔要收到 VBUS 放電到 0 V（觸發後可能好幾秒），
    主觸發後等輔的時間要比這個長"""
    try:
        td = _num(link.q("TIME_DIV?")) or 0.0
        dl = _num(link.q("TRIG_DELAY?")) or 0.0
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        return 0.0
    return min(max(5.0 * td - dl, 0.0), 60.0) if td > 0 else 0.0


def wait_trig(link, timeout_s, stop_evt=None):
    """True = 已觸發；False = 逾時（timeout_s ≤ 0 → 一直等到停止）"""
    t0, k = time.time(), 0
    while timeout_s <= 0 or time.time() - t0 < timeout_s:
        if stop_evt is not None and stop_evt.is_set():
            raise Stopped()
        if k % 10 == 9:
            hit = "STOP" in str(link.q("TRIG_MODE?")).upper()
        else:
            hit = bool(int(_num(link.q("INR?")) or 0) & INR_NEW_SIGNAL)
        if hit:
            return True
        k += 1
        time.sleep(POLL_S)
    return False


def slave_done(link):
    """輔已經收完一筆（觸發旗標或 TRIG_MODE 變 STOP）？讀不到 → False"""
    try:
        if bool(int(_num(link.q("INR?")) or 0) & INR_NEW_SIGNAL):
            return True
        return "STOP" in str(link.q("TRIG_MODE?")).upper()
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        return False


def wait_idle(link, to=10.0):
    try:
        r = str(link.q(f"VBS? 'return=app.WaitUntilIdle({to:g})'")).strip()
        return r.upper().replace("VBS", "").strip() not in ("0", "FALSE", "")
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        try:
            return str(link.q("*OPC?")).strip().startswith("1")
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            return None


PLP_HOLD_GUESS_S = 0.5   # Ramp down：VIN 掉到 0 之後 DUT PLP 撐住 RSTn 的時間（第一次猜；之後由波形量到的值更新）
VBUS_DIS_GUESS_S = 2.0   # Ramp down：RSTn ↓ 之後 VBUS 放電到 0 V 的時間（第一次猜；之後由波形量到的值更新）
VBUS_DIS_MAX_S = 20.0    # 上限（輔時基不會開到超過約 30 s 的畫面）
VBUS_ZERO_V = 0.2        # VBUS ≤ 這個電壓算「放電到 0 V」（12-08 使用者：主機板漏電改善後 VBUS 殘留約 100 mV → 門檻 0.1 → 0.2 V）
SLAVE_TB_STD = {"SV10": (0.05, 0.0),   # 12-08：Test ID 10 輔 6104B 標準時基（s/div, Delay s）原 Delay 0.2 s（觸發點第 9 格，前 450 ms、後 50 ms）
                # 12-10 使用者：「Margin case2 bus pg 會拉 low 這個波形沒抓到，要往左再移 300 ms 才能看到 uvlo pg 拉 low 波形」
                # （PJ2 90 % 已知 PLP FBD 問題：RSTn ↑ 後約 +250 ms BUSPG 拉低）→ Delay 0.2 → −0.1 s：觸發點第 3 格，
                # 前 150 ms（VIN 上電到 RSTn ↑ 只要幾十 ms）、後 350 ms（看得到 BUSPG 拉低）
                # 0.124（12-11 使用者：「Test ID 10 · 25 °C 這個 6104 波形都偏右了」→ 問了選「觸發點置中」；
                # 實機兩輪觸發後 350 ms 幾乎都是平的）→ Delay −0.1 → 0 s：觸發點第 5 格（正中間），前、後各 250 ms
                # 12-10 使用者：「test id 11 6104 要再往左移 300 ms」（實機 Case 4：觸發 RSTn ↑ 在第 9 格，前面 450 ms 都是 0 V、
                # VIN ON 脈衝只剩右邊 50 ms 看不到關掉）→ Delay 0.2 → −0.1 s：觸發點第 3 格，前 150 ms、後 350 ms，整段 ON（最長 250 ms）＋關掉都在畫面
                # 0.116（12-10 使用者：brownout 要記 VBUS 最低／反彈／回升斜率、BUSPG）：輔改用 VIN ↓ 自己觸發（_slave_self_trig）
                # → 0.5 s/div、Delay −2 s = 觸發點第 1 格：前 0.5 s 看 dip 前、後 4.5 s 包住 3 s dip、PLP 撐住約 180 ms 放完再接回
                "SV12": (0.5, -2.0),
                # 0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」→ VIN → OFF t → 回到 VIN，觸發在 OFF 那一刻）：
                # 輔改用 VIN ↓ 自己觸發（同 Test ID 12），觸發點第 2 格：前 100 ms 看 OFF 前的 VIN、後 400 ms 包住 OFF t ＋ 回到 VIN；
                # 每個 case 再依 OFF t 開輔時基（tid11_timebase）
                "SV11": (0.05, -0.15)}
SLAVE_TRIG_FRAC = 0.95     # 0.116 Test ID 12：輔用 VIN 下降觸發，準位 = 標稱 95 %（3.3 V → 3.135 V；case 5 dip 到 3.0 V 也觸發得到）
# 0.141（12-16 使用者，Test ID 4／5 下電）：「觸發：來源改成 6104B C1 VIN，下降沿，位準 3.0 V，模式 Single。要等示波器確認 armed 之後，
#   才讓 ARB 開始下電。逾時沒觸發就判這輪缺資料並重跑，不要強制擷取」「時基：改成 50 ms/div，觸發點 10～20 %，取樣率至少 1 MS/s」
#   「第二張圖：另加一次用 RSTn 下降沿觸發、時基 1～2 ms/div 的擷取。這項可以做成選項」「VBUS 放電：下電後讀 VBUS，降到 0.1 V 以下才進
#   下一輪上電，不要只等固定時間」「Socpe_PS-Remote-Console 從這個 ui 去試」「現在 2 部 aux-ext 都接上了」
SV4_OFF_FRAC = 3.0 / 3.3   # Test ID 4 Power Off：輔 VIN ↓ 3.0 V（M.2 3.3 V）；U.2 12 V 同比例 10.9 V（工具預設）
SV4_OFF_TB = (0.05, -0.175)  # 50 ms/div、觸發點第 1.5 格（15 %）
STRICT_TIDS = ("SV4", "SV5")  # 沒 armed 不跑 ARB、沒觸發不強制擷取（ARB 重跑 arb_retry 次後判缺資料）、上電前 VBUS < 0.1 V
VBUS_LOW_V = 0.1
VBUS_WAIT_S = 60.0
VBUS_FLAT_S = 8.0            # VBUS < 0.2 V 且這段時間內變化 < VBUS_FLAT_DV → 停住了（主機回灌），不再等
VBUS_FLAT_DV = 0.005
ON_HOLD_S = 5.0              # 下電 case 前 DUT 沒電 → 先上電到 VIN 停這麼久（DUT 開機、PLP 充飽、RSTn 放開）再 arm
TID5_HALF_TB = (0.5, -1.5)  # 0.116 Test ID 5 半掉電 case：輔 0.5 s/div、觸發點（RSTn ↓）第 2 格 → 前 1 s 看往下的階梯、後 4 s 看往上回到 3.3 V
TID11_TRIG_DIV = 2.0       # 0.128 Test ID 11 輔觸發點（VIN ↓ = OFF 那一刻）放第 2 格：前 2 格看 OFF 前、後 8 格看 OFF t ＋ 回到 VIN
TID11_AFTER_S = 0.1        # 0.128 回到 VIN 之後至少再看 100 ms（DUT reset 的 case：VBUS 重新上電、BUSPG 拉高）
PRE_STEADY_DIV = 0.8     # Ramp down：VIN 開始掉之前至少留 0.8 格穩態（P Mean 量 VIN 下電前電壓、slew 抓起點電壓）
RAMP_UP_PRE_K = 1.25     # Ramp up：觸發（RSTn ↑，VIN 快到頂）前至少包住 1.25 × t1


def tid11_timebase(t_off, td0):
    """0.128（12-15 使用者：「Test ID 11 on-off-on 要回到 dut 供電電壓」，觸發在 OFF 那一刻）：輔 VIN ↓ 觸發，
    觸發點放第 TID11_TRIG_DIV 格，觸發後要包住 OFF t（× 1.3）＋ 回到 VIN 之後 TID11_AFTER_S。
    T/div 取 1-2-5、不小於使用者／標準設的 td0。→ (T/div, Delay)"""
    need = 1.3 * max(t_off, 0.0) + TID11_AFTER_S
    post = 10.0 - TID11_TRIG_DIV
    td = float(td0 or 0.05)
    k = 0
    while td * post < need and k < 40:
        td = _next125(td)
        k += 1
    return td, round((TID11_TRIG_DIV - 5.0) * td, 9)


def _next125(x):
    """下一個 1-2-5 刻度（比 x 大）"""
    import math
    e = math.floor(math.log10(x) + 1e-9)
    for m in (1.0, 2.0, 5.0, 10.0):
        v = m * 10 ** e
        if v > x * (1 + 1e-9):
            return v
    return 10 ** (e + 1)


def ramp_down_vin_timebase(t1, frac, td0, dl0, hold=PLP_HOLD_GUESS_S, dis=VBUS_DIS_GUESS_S):
    """0.145（12-16 使用者：「Test id 3 兩條觸發線需確認」）Test ID 3 Ramp down 改輔 VIN ↓（frac × 標稱）觸發 → AUX OUT → 主 EXT：
    觸發 = VIN 掉到 frac 那一刻（ramp 開始後 (1 − frac)·t1）。觸發前：ramp 開始前的穩態 PRE_STEADY_DIV 格 ＋ 1.3 × (1 − frac)·t1；
    觸發後：1.3 ×（剩下的 ramp frac·t1 ＋ PLP 撐住 hold ＋ RSTn ↓ 後 VBUS 放電 dis）。T/div 取 1-2-5、觸發點在 0.5 格刻度
    （至少第 1 格，前面看得到 VIN 穩態）；使用者的時基前後都夠就照用"""
    import math
    t1 = float(t1)
    frac = min(max(float(frac), 0.0), 1.0)
    pre = 1.3 * (1.0 - frac) * t1
    post = 1.3 * (frac * t1 + max(float(hold or 0.0), 0.0) + max(float(dis or 0.0), 0.0))
    if td0 and (5.0 + float(dl0 or 0.0) / td0) * td0 >= pre + PRE_STEADY_DIV * td0 \
            and (5.0 - float(dl0 or 0.0) / td0) * td0 >= post:
        return td0, dl0
    td = max(_snap125((pre + post) / 9.0), td0 or 0.0)

    def div(td_):
        return max(1.0, math.ceil((pre / td_ + PRE_STEADY_DIV) * 2.0 - 1e-9) / 2.0)
    for _i in range(12):
        d = div(td)
        if d <= 9.5 and (10.0 - d) * td >= post - 1e-12:
            return td, round((d - 5.0) * td, 12)
        td = _snap125(td * 1.01)
    return td, round((div(td) - 5.0) * td, 12)


def ramp_timebase(t1, down, td0, dl0, hold=PLP_HOLD_GUESS_S, dis=None):
    """Test ID 3 這次 case 的輔（VIN）時基 (T/div, Delay)。輔由主的觸發（RSTn 上升／下降）帶動：
    · Ramp up：RSTn 在 VIN 快到頂才拉高。使用者設的時基包得住整段 ramp（t1 ≤ 5.6 格）→ 照使用者的；
      包不住 → T/div 取 1-2-5 刻度讓 ramp 約佔 5.6 格、觸發點放第 7.5 格（前面看整段上升）
    · Ramp down：12-07 實機（case 2 t1 1.65 ms）：DUT PLP 在 VIN 掉到 0 之後還撐住 RSTn ≥ 96 ms，觸發時 VIN 早就是 0 V，
      畫面看不到下降。→ 觸發前要包住 1.3 ×（t1 ＋ PLP 撐住時間 hold）。
      12-08 使用者：「VBUS 也要抓到放電 0 V 波形」→ 觸發（RSTn ↓）後還要包住 1.3 × VBUS 放電到 0 V 的時間 dis
      （dis=None → 不管觸發後，舊做法：觸發點第 9 格）。T/div 取 1-2-5、觸發點放在 0.5 格的刻度（至少第 1 格，前面看得到 VIN 穩態），
      使用者的時基前後都夠就照用"""
    t1 = float(t1)
    if down:
        pre = 1.3 * (t1 + max(float(hold or 0.0), 0.0))
        if dis is None:
            if td0 and (5.0 + float(dl0 or 0.0) / td0) * td0 >= pre:
                return td0, dl0
            need = max(_snap125(pre / 9.0), td0 or 0.0)
            return need, 4.0 * need
        # 12-08 實機 #26（t1 5000 ms down）：t1 長時 PLP 撐不到 VIN 掉完，RSTn 在 ramp 中間就拉低（觸發）→ 觸發後 VIN 還要再掉
        # 好幾秒，畫面只看到一段（slew 沒算到）→ 觸發後也要包住整段 t1
        post = 1.3 * max(float(dis), t1, 0.0)
        # 12-08 實機 #4（t1 3.3 ms）：PLP 撐 175 ms（前一次量 134 ms）→ VIN 在畫面左緣 22 ms 就掉完，前面幾乎沒有穩態
        # → 觸發前再多留 PRE_STEADY_DIV 格
        if td0 and (5.0 + float(dl0 or 0.0) / td0) * td0 >= pre + PRE_STEADY_DIV * td0 \
                and (5.0 - float(dl0 or 0.0) / td0) * td0 >= post:
            return td0, dl0
        import math
        td = max(_snap125((pre + post) / 9.0), td0 or 0.0)

        def div(td_):
            return max(1.0, math.ceil((pre / td_ + PRE_STEADY_DIV) * 2.0 - 1e-9) / 2.0)
        for _i in range(12):
            d = div(td)
            if d <= 9.5 and (10.0 - d) * td >= post - 1e-12:
                return td, round((d - 5.0) * td, 12)
            td = _snap125(td * 1.01)
        return td, round((div(td) - 5.0) * td, 12)
    need = _snap125(1.25 * t1 / 7.0)
    if not td0:
        return td0, dl0
    if need <= td0:
        # 12-10：Test ID 10 標準時基改觸發點第 3 格（前 150 ms）後，接著跑 Test ID 3 時 T/div 夠、觸發前卻包不住 165 ms 的 ramp
        # → 也要看觸發前：包得住整段 ramp（1.25 × t1 ＋ 0.5 格 0 V）才照用，不然同 T/div 觸發點移到第 7.5 格
        if (5.0 + float(dl0 or 0.0) / td0) * td0 >= RAMP_UP_PRE_K * t1 + 0.5 * td0 - 1e-12:
            return td0, dl0
        return td0, round(2.5 * td0, 12)
    return need, 2.5 * need


def _tb_pending_path(role="slave"):
    base = (os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "scope_wave_saver") if os.name == "nt"
            else os.path.join(os.path.expanduser("~"), ".config", "scope_wave_saver"))
    p = os.environ.get("SCOPE_TB_PENDING", "").strip() or os.path.join(base, "slave_timebase_restore.json")
    if role == "master":                    # 0.130 Test ID 11 主時基跟輔一起開
        p = os.path.join(os.path.dirname(p), "master_timebase_restore.json")
    return p


def _tb_pending_save(model, tdiv, delay, role="slave"):
    """Ramp 改輔時基前：使用者原本的時基記下來（已經有記錄就不蓋掉——第一次的才是使用者設的）"""
    p = _tb_pending_path(role) if role != "slave" else _tb_pending_path()
    if os.path.isfile(p) or not tdiv:
        return
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"model": model, "tdiv": float(tdiv), "delay": float(delay or 0.0)}, f)
    except (OSError, TypeError, ValueError):
        pass


def _tb_pending_load(role="slave"):
    try:
        with open(_tb_pending_path(role) if role != "slave" else _tb_pending_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _tb_pending_clear(role="slave"):
    try:
        os.remove(_tb_pending_path(role) if role != "slave" else _tb_pending_path())
    except OSError:
        pass


def _snap125(x):
    """往上取到 1-2-5 刻度"""
    import math
    if x <= 0:
        return 0.0
    e = math.floor(math.log10(x))
    for m in (1, 2, 5, 10):
        if m * 10 ** e >= x * (1 - 1e-9):
            return float(m * 10 ** e)
    return float(10 ** (e + 1))


def _tb_same(a, b):
    """兩組 (T/div, Delay) 一樣（T/div 差 < 1 ppm、Delay 差 < 0.1 % 格或 1 ns）"""
    try:
        return (abs(float(a[0]) - float(b[0])) <= 1e-6 * abs(float(b[0]))
                and abs(float(a[1] or 0) - float(b[1] or 0)) <= max(1e-9, 1e-3 * abs(float(b[0]))))
    except (TypeError, ValueError, IndexError):
        return False


def _tnum(r):
    """「TDIV 1E-2」「TRDL -15.2E-3S」→ float；讀不到 → None"""
    import re as _re
    m = _re.search(r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", str(r or "").split(" ", 1)[-1])
    return float(m.group()) if m else None


_BAD_CH = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def run_name(cfg, today=None):
    """整輪資料夾名稱。12-09 使用者：「主資料夾名稱：Test ID sv item_日期」
    → 12-10 使用者：「資料夾名改為這樣 TestID_SV Item_案子_容量_版本_日期」（naming.build，HTML 檔名同一條規則）
    → TestID10_Voltage margin_PJ2_960G_A1_20261210；④ DUT 欄位空的省略；溫箱溫度點 → …_A1_25C_20261210；
    非 Test ID 的 ARB → 範本名稱（自訂 ARB…）；沒有 ARB（只擷取）→ 擷取_…"""
    from . import arbtpl as T
    from . import naming as NM
    tpl = ""
    try:
        tpl = ((cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl", "")
    except (AttributeError, IndexError, TypeError):
        tpl = ""
    name = T.TPL_NAME.get(tpl, "") if tpl and tpl != "NONE" else ""
    return NM.build(name, cfg.get("dut"), cfg.get("temp_c"), (today or _dt.date.today()).strftime("%Y%m%d"))


def unique_dir(base, name):
    """同一天同一個 Test ID 跑第二次 → 名稱後面加 _2、_3…（不蓋掉前一次）"""
    p = os.path.join(base, name)
    k = 2
    while os.path.exists(p):
        p = os.path.join(base, f"{name}_{k}")
        k += 1
    return p


class _AnyEvt:
    """PWR_SW 自動救用的 stop_evt：■ 停止或「停止自動救」任一個 set 就停（hostpower 只用 is_set）"""

    def __init__(self, *evts):
        self.evts = evts

    def is_set(self):
        return any(e.is_set() for e in self.evts)

    def wait(self, timeout=None):
        t_end = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            left = None if t_end is None else t_end - time.monotonic()
            if left is not None and left <= 0:
                return False
            time.sleep(0.05 if left is None else min(0.05, left))
        return True



def _trace_off(st):
    """LeCroy Cn:TRACE? 回應（「C4:TRA OFF」「OFF」）→ 關著 = True"""
    st = str(st or "").strip().upper()
    return st.split()[-1:] == ["OFF"] or st.endswith(" OFF")

def DR_EQ1_NOTE():
    """0.119：EQ1 reset delay 說明（designref.EQ1_RST_DET_NOTE）"""
    from . import designref as DR
    return DR.EQ1_RST_DET_NOTE


class Capture:
    """背景執行緒跑連續擷取；emit(kind, dict) 給 UI（UI 用 queue 收，Tk 只在主執行緒更新）"""

    def __init__(self, links, cfg, log=print, emit=None, psu=None):
        self.links = links                     # {"master": Link, "slave": Link}
        self.psu = psu                         # N6705 Link（cfg["arb"] 有設才用）
        self.cfg = cfg                         # UI 開始時的設定快照（見 gui._capture_cfg）
        self.log = log
        self.emit = emit or (lambda *_: None)
        self.stop_evt = threading.Event()
        self.rescue_skip = threading.Event()   # 0.114：暫停視窗「停止自動救」／手動按 PWR_SW → PWR_SW 自動救停下來等人
        self._rescue_tries = 0
        self._rescuing = False
        self.th = None
        self.run_dir = None
        self.done = 0
        self.gaps = []
        self._gap_note = ""
        self._sum_cols = None
        self._arb_txt, self._arb_info = "", None
        self._pending = []
        self._nv = None                        # nvmecheck.AutoRescan（上電後自動 rescan 認盤，選用）
        self._nvme_last = None
        self.env_fn = None                     # 0.143：GUI ⑤ 溫度環境 snapshot()（溫箱 PV／SV、GL840）；每個 case 讀一次
        self.fg = None                         # 0.144 Test ID 7：T3AFG Link（GUI 設；Noise on VIN 注入）
        self.c4_fn = None                      # 0.179：繼電器切輔 C4 訊號 fn(pwrdis, log)（GUI 設；None = 人工換探棒）
        self._c4_on = False
        self._pre_nvme = None                  # 0.144：開始前認碟結果（Test ID 7 Workload 找 DUT 裸碟）
        self._env_last = None
        self._nohot = None                                   # 12-07：M.2 不支援熱插拔 → 主機開著不 rescan、直接重開（None = 還沒判斷）
        self._nohot_seq = None
        self._pw = None                                      # 12-09 Test ID 13 PWRDIS：{"seq", "t_end", "end"}（ARB 跑完要等、再重開認碟）
        self._pw_booted = False                              # 主機已在 PWRDIS L（0 V）開好機、認過碟
        self._pw_i = None                                    # 0.135 Test ID 13：PWRDIS 通道電流背景量測 {"seq", "smp"}
        self._pw_i_last = None                               # 0.135：量完的結果 {"seq", "res"}（寫進 summary 的 pwrdis_i）
        self._pw_vin_up = False                              # 0.116 Test ID 13：DUT VIN（N6705 供電通道）現在是 ON
        self._hostoff = None                                 # 12-07 主機關著上電：{"seq", "done", "th", "box"}
        self._host_prev = None                               # 0.125：已放開、可能還在等主機連回的開機流程
        self._hold_output = False              # 掉盤停止：N6705 只停 ARB、不關輸出
        self.gate_fails = []                   # 認碟關卡逾時、選「繼續下一個 case」的序號
        self._arb_end = {}                     # 各 ARB 通道上一個 case 結束時的電壓（None = 不知道，例如手動開著）
        self._arb_off_t = {}                   # 12-07 各 ARB 通道開始停在 0 V 的時間（monotonic；PLP 放電要停滿 off_s）
        self._arb_off = False                  # 這次 ARB 結束在 0 V（下電 case）→ DUT 沒電，不認碟
        self._trig_how = "主觸發"
        self._rev_off = False                  # 0.130 Test ID 11：主沒收到輔 AUX OUT 觸發（線沒接）→ 之後主改回 RSTn ↓
        self._unsync = False                   # 這次主／輔各自觸發、時間不對齊
        self._master_tb0 = None                # 0.130 Test ID 11 主時基（跟輔一起開）原本的值
        self._master_tb_cur = None
        self._tid_rows = []
        self._pm_slots = {}                    # 12-05 固定 P 量測：{model: slots}
        self._pm_rows = []                     # P量測整理.csv 的列
        from .railstat import RailStats
        self.rail_stats = RailStats(ref=cfg.get("ref", "VIN"))   # 各 rail Rise／Fall／Δt 跨次數平均

    # ---------------------------------------------------------------- 控制
    def start(self):
        self.th = threading.Thread(target=self._run, name="capture", daemon=True)
        self.th.start()

    def stop(self):
        self.stop_evt.set()

    @property
    def running(self):
        return self.th is not None and self.th.is_alive()

    # ---------------------------------------------------------------- 主迴圈
    def _run(self):
        c = self.cfg
        self._restore_pending_timebase()
        self._std_slave_timebase()
        self._slave_names_apply()
        n_tot = int(c.get("count") or 0)
        self.run_dir = unique_dir(c["base"], run_name(c))
        os.makedirs(self.run_dir, exist_ok=True)
        try:                                                      # 報告用：儀器型號、中控電腦、ARB、觸發
            from . import report as RP
            with open(os.path.join(self.run_dir, "run_info.json"), "w", encoding="utf-8") as f:
                json.dump(RP.run_info(self), f, ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ run_info.json 寫入失敗：{type(e).__name__}: {e}")
        if c.get("wiring_svg"):                                   # 0.117：這輪的接線圖（GUI 主執行緒畫好）→ 存進資料夾
            try:
                from . import wiringspec as WS
                WS.save(self.run_dir, c["wiring_svg"])
                self.log(f"接線圖 → {WS.SVG_NAME}（報告「測試環境照片」第一張；實拍照片用「加入實測環境圖…」加在後面）")
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 接線圖存檔失敗：{type(e).__name__}: {e}")
        self._nv = NV.AutoRescan(c.get("nvme"), run_dir_fn=lambda: self.run_dir, log=self.log, stop_evt=self.stop_evt)
        if self._nv.enabled:
            n = self._nv.n
            self.log(f"測試主機自動 rescan 認盤：開（上電後等 {n['settle_s']:g} s、逾時 {n['timeout_s']:g} s、重試 {n['retries']} 次"
                     + (f"、預期 {n['expect']}" if n.get('expect') else "、link 以第一次 OK 為基準")
                     + ("、掉盤時停止擷取" if n.get('stop_on_drop') else "") + "）")
        self.log(f"▶ 開始擷取：{'一直到 ■ 停止' if n_tot <= 0 else f'{n_tot} 次'} → {self.run_dir}")
        seq = 1
        try:
            self._c4_relay_apply()                                # 0.179：繼電器把輔 C4 切到這輪要量的訊號（VSTR／PWRDIS）
            self._drop_off_traces()
            self._pm_setup()
            self._vstate_init()
            if self._noise7():                                   # 0.144 Test ID 7：時基 2 ms/div、T3AFG 關、N6705 VIN DC ON
                from . import noise7 as NZ
                NZ.run_begin(self)
            self._nvme_precheck(n_tot)
            while not self.stop_evt.is_set() and (n_tot <= 0 or seq <= n_tot):
                self._wait_links(seq, n_tot)
                if self.stop_evt.is_set():
                    break
                try:
                    res = self.once(seq, n_tot)
                except Disconnected as e:
                    self._host_on_release()                  # 主機關著上電中斷 → 先讓主機開機
                    self.log(f"⚠ 第 {seq} 次擷取中斷線（{e}）→ 暫停，重連後重做第 {seq} 次")
                    self.emit("progress", {"n": self.done, "N": n_tot, "state": "paused", "msg": str(e)})
                    continue
                except TriggerTimeout as e:
                    if self._arb_on() and self._redo_miss(seq, e):
                        continue                             # 0.141：主機開機瞬間上電的 case 缺資料 → 整個 case 重做
                    if self._arb_on():                       # ARB：沒觸發也是結果（例 Brownout 沒造成 reset）
                        self.log(f"⚠ 第 {seq} 次：{e}（ARB {self._arb_txt}）→ 記為{'缺資料' if '缺資料' in str(e) else '未觸發'}，換下一個")
                        # 0.141（12-16 實機 Test ID 5：主機關著上電的 case 沒觸發 → 先放開主機再認碟，認碟找不到這次的開機流程，
                        # 主機還在開機就判「掉盤」停止）→ _summary_miss 的認碟自己放開主機、等開機連回再 rescan；之後保險再放一次
                        self._summary_miss(seq, str(e))
                        self._host_on_release()
                        self._tid_row(seq, "缺資料（沒觸發、沒存波形）" if "缺資料" in str(e) else "未觸發（沒存波形）", "")
                        self.done = seq
                        self.emit("captured", {"seq": seq, "N": n_tot, "missed": True, "msg": str(e), "arb": self._arb_txt,
                                               "nvme": getattr(self, "_nvme_last", None)})
                        seq += 1
                        self._reboot_between(seq - 1, n_tot)
                    else:
                        self._host_on_release()
                        self.log(f"⚠ 第 {seq} 次：{e} → 重新 arm")
                    continue
                self.done = seq
                self.emit("captured", res)
                seq += 1
                self._reboot_between(seq - 1, n_tot)
        except Stopped:
            pass
        except Exception as e:  # noqa: BLE001
            self.log(f"✗ 擷取停止（錯誤）：{type(e).__name__}: {e}")
            self.emit("error", {"msg": str(e)})
        finally:
            if self._noise7():                                   # 0.144：T3AFG OFF、N6705 停正弦、時基還原（再照「結束後」處理 N6705）
                try:
                    from . import noise7 as NZ
                    NZ.run_end(self)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ Test ID 7 結束處理失敗：{type(e).__name__}: {e} — 請確認 T3AFG 輸出已關")
            self._restore_timebase()
            try:
                self._restore_slave_sync()
            except Exception:  # noqa: BLE001
                pass
            self._restore_master_trig()
            self._pw_i_stop()                                     # 0.135：PWRDIS 電流量測沒收的收掉（量測檔改回）
            self._vl_stop()                                       # 0.171：N6705 VIN 負載量測沒收的收掉
            try:
                self._slave_names_restore()                       # 0.117：Test ID 13 的 C4 PWRDIS → 0.171 起改回 VSTR（通道照開）
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 輔通道名稱改回 VSTR 失敗：{type(e).__name__}: {e}（下一個 Test ID 開始時會再改一次）")
            self._c4_relay_release()                              # 0.179：Test ID 13 跑完 → 繼電器放開，C4 回到 VSTR
            if self._host_on_release() is not None:
                self.log("⏻ 停止時主機還關著 → 開機（背景等主機回來）")
            try:
                self._flush_pending(final=True)
            except Exception:  # noqa: BLE001
                pass
            try:
                self._tid_finish()
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ TestID_結果.csv 寫入失敗：{e}")
            if self._arb_on():
                self._arb_safe("掉盤停止" if self._hold_output else "停止" if self.stop_evt.is_set() else "結束",
                               hold=self._hold_output)
            for ln in self.links.values():
                try:
                    if ln.up:
                        ln.w("STOP")
                except Exception:  # noqa: BLE001
                    pass
            self.log(f"■ 擷取結束：完成 {self.done}{'' if n_tot <= 0 else f' / {n_tot}'} 次"
                     + (f"，斷線空檔 {len(self.gaps)} 次（共 {sum(g[1] for g in self.gaps):.1f} s）" if self.gaps else "")
                     + f" → {self.run_dir}")
            rep = ""
            if c.get("html", True):                               # 12-02 使用者：「最後 export html」
                try:
                    from . import report as RP
                    rep = RP.build(self.run_dir, log=self.log)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ HTML 報告產生失敗：{type(e).__name__}: {e}")
            self.emit("finished", {"n": self.done, "N": n_tot, "dir": self.run_dir, "gaps": list(self.gaps), "report": rep})

    def _drop_off_traces(self):
        """12-07 使用者：「slave 我把 IBUS disable」→ 示波器上關掉的通道（Cn:TRACE? = OFF）這次不讀、不存、不畫
        （以前照樣讀 → 關掉的通道讀不到波形）。讀不到 TRACE? → 照舊讀。
        0.171：輔 C4 改成 VSTR（常開）→ _slave_names_apply 開始時就打開，這裡不會略過 C4"""
        roles = {ln.model: ln for ln in self.links.values()}
        for m, chans in list((self.cfg.get("chans") or {}).items()):
            ln = roles.get(m)
            if ln is None:
                continue
            keep, off = [], []
            for ch, nm in chans:
                try:
                    st = str(ln.q(f"C{ch}:TRACE?")).upper()
                except Disconnected:
                    raise
                except Exception:  # noqa: BLE001
                    st = ""
                (off if _trace_off(st) else keep).append((ch, nm))
            if off:
                self.cfg["chans"][m] = keep
                self.log(f"{m}：示波器上關掉的通道這次不讀：" + "、".join(f"C{ch} {nm}" for ch, nm in off))

    # ---------------------------------------------------------------- 12-05 示波器 P 量測（固定）
    def _pm_setup(self):
        """2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」
        → 開始擷取時把固定的 P 列寫到兩台（pmeas.fixed_rows；8208HD P1–P8 Mean C1–C8；6104B P1–P3 Mean C1–C3、
        P4／P5 Rise C1 VIN／C2 VBUS、P6 Δ Time C1 → C2 90 %／90 %；Test ID 11 P7 VIN Width−、Test ID 3／4／10 P7 BUSPG Delay），
        開統計、送完讀回比對。cfg["pmeas"]=False 不送"""
        from . import pmeas as PM
        from .rails import NCH
        if not self.cfg.get("pmeas", True):
            return
        slope = str((self.cfg.get("trig") or {}).get("slope") or "POS")
        tpl = (((self.cfg.get("arb") or {}).get("chans") or [{}])[0] or {}).get("tpl") if self.cfg.get("arb") else None
        for ln in self.links.values():
            m = ln.model
            try:
                slots = PM.parse(PM.fixed_rows(m, tpl=tpl), m, NCH.get(m, 8))   # 12-10：Test ID 11 加 VIN Width（0.128 起 = OFF 時間）
                if any(s_["param"] in ("WID", "WIDN") for s_ in slots):
                    self.log(f"{m}：Test ID 11 加量 VIN OFF 時間（Width− 50 %，下降 → 上升）")
                for s_ in slots:                                # 0.135 Test ID 3／4／10：P7 BUSPG Delay（相對主 RSTn 觸發）
                    if s_["param"] == "DELAY":                  # 固定列只有 TPL_EXTRA 會放 Delay
                        self.log(f"{m}：P{s_['p']} = C{s_['ch1']} BUSPG Delay（觸發 = 主 RSTn → 第一個 50 % 穿越的時間，"
                                 "看 BUSPG 跟 RSTn 差多少；PC 另算 BUSPG↑→RSTn↑ Δt）")
                # 12-07：Mean 只算穩定段（觸發 ↑ → 觸發後到右緣；↓ → 左緣到觸發前），用這台目前的 T/div／Delay
                gate = ln.call(lambda d, s=slope: PM.mean_gate(_tnum(d.q("TIME_DIV?")), _tnum(d.q("TRIG_DELAY?")), s))
                if tpl == "SV7":                                # 0.160 Test ID 7：整輪一直有電、強制擷取 → Mean 看整個畫面
                    gate = None
                PM.apply_gate(slots, gate)
                self.log(f"{m} P Mean 量測範圍：" + (f"第 {gate[0]:g}–{gate[1]:g} 格（觸發{'後' if not slope.upper().startswith('NEG') else '前'}"
                                                   f"穩定段 {gate[2][0] * 1e3:+.4g}～{gate[2][1] * 1e3:+.4g} ms）" if gate else "整個畫面"))
                sim = bool(getattr(getattr(ln, "dev", None), "sim", False))
                bad = ln.call(lambda d, slots=slots, m=m, sim=sim: PM.setup(
                    d.w, None if sim else d.q, slots, PM.inst_max(m),
                    log=lambda t, m=m: self.log(f"{m}：{t}")))
                self._pm_slots[m] = slots
                if bad:
                    self.log(f"⚠ {m} P 量測讀回不符（擷取照常，示波器值可能不對）：{'；'.join(bad[:4])}")
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ {m} P 量測設定失敗（擷取照常、改 PC 計算）：{type(e).__name__}: {e}")
                try:
                    self._pm_slots[m] = PM.parse(PM.fixed_rows(m, tpl=tpl), m, NCH.get(m, 8))
                except Exception:  # noqa: BLE001
                    pass

    def _label_spread(self):
        """每次 arm 前：各通道 Label 依目前時基水平錯開（busname.label_pos_cmds），不疊在觸發點（12-07 使用者）"""
        from . import busname as BN
        for ln in self.links.values():
            chans = (self.cfg.get("chans") or {}).get(ln.model) or []
            if not chans:
                continue
            try:
                td = _num(ln.q("TIME_DIV?"))
                dl = _num(ln.q("TRIG_DELAY?")) or 0.0
                for c in BN.label_pos_cmds(chans, td, dl):
                    ln.w(c)
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass

    def _pm_show(self):
        """每次 arm 前確認兩台的量測列有顯示（重連／別人按掉也會補回來；只送 ShowMeasure，不重設 P）"""
        self._label_spread()
        if not self._pm_slots:
            return
        for ln in self.links.values():
            try:
                ln.call(lambda d: d.w("VBS 'app.Measure.ShowMeasure = True'"))
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass

    def _pm_inst(self, seq, s_ok):
        """擷取完、截實圖前：讀兩台 Pn.out.Result.Value → {model: {p: 值}}"""
        from . import pmeas as PM
        out = {}
        for ln in self.links.values():
            m = ln.model
            slots = self._pm_slots.get(m) or []
            if not slots or (m == self.links["slave"].model and not s_ok):
                continue
            try:
                out[m] = ln.call(lambda d, slots=slots, m=m: PM.read(d.q, slots, PM.inst_max(m)))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                out[m] = {}
                self.log(f"⚠ 第 {seq} 次讀 {m} P 量測失敗：{type(e).__name__}: {e}")
        return out

    @staticmethod
    def _pm_labels(rows):
        """CSV 列 → 波形圖每個通道要標的 P 文字 {(model, ch): ["P1 Mean 0.84 V", …]}（示波器值優先，沒有用 PC 計算）"""
        from . import figs as FG
        from .rails import NAMES
        out = {}
        for r in rows or []:
            m = r["示波器"]
            sig = r["訊號"].split(" → ")[0]
            if sig not in NAMES.get(m, []):
                continue
            v = r["示波器值"] if r["示波器值"] is not None else r["PC 計算"]
            name = {"MEAN": "Mean", "RISE": "Rise", "WID": "ON 時間", "WIDN": "OFF 時間",
                    "DELTA_TIME": "Δt→" + r["訊號"].split(" → ")[-1]}.get(r["參數"], r["參數"])
            out.setdefault((m, NAMES[m].index(sig) + 1), []).append(f"{r['P']} {name} {FG.pm_text(v, r['單位'])}")
        return out

    def _pm_read(self, seq, t_trig, folder, pre, waves, s_ok, pm_inst=None):  # noqa: C901
        """每次擷取：兩台 Pn（示波器值，_pm_inst 先讀好）＋同一筆波形 PC 計算 → {pre}P量測.csv、run 層 P量測整理.csv；回傳列"""
        from . import pmeas as PM
        from .rails import NAMES
        if not self._pm_slots:
            return []
        if pm_inst is None:
            pm_inst = self._pm_inst(seq, s_ok)
        rows = []
        for ln in self.links.values():
            m = ln.model
            slots = self._pm_slots.get(m) or []
            if not slots or m not in pm_inst:
                continue
            inst = pm_inst.get(m) or {}
            wv = {ch: w for (mm, ch), w in waves.items() if mm == m}
            nm = NAMES.get(m, [])
            for r, sl in zip(PM.measure(slots, wv, inst), slots):
                sig = nm[sl["ch1"] - 1] if sl["ch1"] <= len(nm) else f"C{sl['ch1']}"
                if sl.get("ch2"):
                    sig += " → " + (nm[sl["ch2"] - 1] if sl["ch2"] <= len(nm) else f"C{sl['ch2']}")
                g = f"CH{PM.global_ch(m, sl['ch1'])}" + (f"→CH{PM.global_ch(m, sl['ch2'])}" if sl.get("ch2") else "")
                rows.append({"序號": seq, "時間": t_trig.strftime("%H:%M:%S"), "示波器": m, "P": f"P{r['p']}",
                             "CH": g, "訊號": sig, "參數": {"DTLEV": "DELTA_TIME"}.get(r["param"], r["param"]),
                             "單位": r["unit"], "示波器值": r["scope"], "PC 計算": r["pc"],
                             "差異 %": None if r["pct"] is None else round(r["pct"], 3), "比對": r["ok"]})
        if not rows:
            return rows

        def fmt(r):
            from . import figs as FG
            return FG.pm_text(r["示波器值"] if r["示波器值"] is not None else r["PC 計算"], r["單位"])
        tm = [f"{r['訊號']} {({'RISE': 'Rise', 'WID': 'ON 時間', 'WIDN': 'OFF 時間'}).get(r['參數'], 'Δt')} {fmt(r)}" for r in rows if r["參數"] != "MEAN"]
        if tm:
            self.log(f"第 {seq} 次 P 量測：" + "、".join(tm))
        cols = list(rows[0])
        try:
            with open(os.path.join(folder, f"{pre}P量測.csv"), "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(rows)
            self._pm_rows += rows
            with open(os.path.join(self.run_dir, "P量測整理.csv"), "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(self._pm_rows)
        except OSError as e:
            self.log(f"⚠ P量測 CSV 寫入失敗：{e}")
        return rows

    def _all_links(self):
        return list(self.links.values()) + ([self.psu] if self._arb_on() else [])

    def _arb_on(self):
        return self.psu is not None and bool((self.cfg.get("arb") or {}).get("chans"))

    def _end_nominal(self):
        """0.117「結束 / 停止 → 回到標稱 VIN」：{通道: 電壓}（Test ID 13：PWRDIS 通道 0 V = L、DUT VIN 通道 = DUT VIN）；
        沒有標稱（自訂 ARB）→ {}（照輸出 OFF）"""
        from . import arbtpl as T
        out = {}
        if self._n7_mb():                                   # 0.146 Test ID 7 VIN 主機板供電：N6705 不輸出
            return out
        for x in self.cfg["arb"]["chans"]:
            vin = _num(str((x.get("p") or {}).get("vin") or "").lower().replace("v", "")) if x.get("tpl") in T.TESTIDS else None
            if not vin or vin <= 0:
                continue
            if x.get("tpl") == T.PWRDIS:
                out[int(x["ch"])] = 0.0
                vch = self._pw_vin_ch()
                if vch:
                    out[int(vch)] = float(vin)
            else:
                out[int(x["ch"])] = float(vin)
        return out

    def _arb_safe(self, why, hold=False):
        a = self.cfg["arb"]
        chans = [x["ch"] for x in a["chans"]]
        keep = {x["ch"]: x["keep_v"] for x in a["chans"] if a.get("end") == "keep" and x.get("keep_v") is not None}
        if self._n7_mb():                                   # 0.146 Test ID 7 VIN 主機板供電：結束也不讓 N6705 輸出（維持 OFF）
            keep, hold = {}, False
        from . import n6705 as N
        try:
            nom = self._end_nominal() if (a.get("end") == "nominal" and not hold) else {}
            if self.psu.up and hold:
                self.psu.call(lambda d: N.abort(d, chans, output_off=False))
                self.log(f"N6705 停 ARB（{why}）：ABOR:TRAN，輸出維持不關（CH {chans}）— 保留現場，請手動確認／關閉輸出")
            elif self.psu.up and nom:                     # 0.117：回到標稱 VIN（DUT 繼續有電）
                for ch, v in sorted(nom.items()):
                    self.psu.call(lambda d, ch=ch, v=v: N.set_dc(d, ch, v, output=True))
                if self._pw_vin_ch():
                    self._pw_vin_up = True
                self.log(f"N6705 結束（{why}）：ABOR:TRAN → 回到標稱 " + "、".join(f"CH{k} {v:g} V" for k, v in sorted(nom.items()))
                         + "，輸出 ON（DUT 繼續有電）")
            elif self.psu.up:
                self.psu.call(lambda d: N.abort(d, chans, output_off=True, keep=keep))
                self.log(f"N6705 安全中止（{why}）：ABOR:TRAN → " + ("維持電壓 " + "、".join(f"CH{k} {v:g} V" for k, v in keep.items())
                                                                  if keep else "OUTP OFF") + f"（CH {chans}）")
                vch = self._pw_vin_ch()                       # 0.116 Test ID 13：DUT VIN 通道照「結束後」：輸出 OFF 一起關
                if vch and a.get("end") not in ("keep",):
                    self.psu.call(lambda d: N.set_dc(d, vch, 0.0, output=False))
                    self._pw_vin_up = False
                    self.log(f"Test ID 13：CH{vch} DUT VIN 輸出 OFF（結束後＝輸出 OFF）")
            else:
                self.log(f"⚠ N6705 斷線，無法送安全中止（{why}）— 請手動確認輸出")
        except Exception as e:  # noqa: BLE001
            self.log(f"✗ N6705 安全中止失敗：{e} — 請手動按 N6705 Output Off")

    def _arb_build(self, seq, x):
        """這一次（seq）這個通道的 (case 索引, ArbConfig)"""
        from . import arbtpl as T
        a = self.cfg["arb"]
        ns = T.n_sweep(x["tpl"], x["p"])
        sel = [int(i) for i in (a.get("cases") or []) if 0 <= int(i) < ns]   # ② case 表勾選的（空 = 全部）
        if a.get("sweep_mode", "each") != "each":
            idx = None
        elif sel:
            idx = sel[(seq - 1) % len(sel)]
        else:
            idx = (seq - 1) % ns
        return idx, T.build(x["tpl"], x["p"], ch=x["ch"], idx=idx, name=x.get("label", ""))

    @staticmethod
    def _scope_window(ms, ss):
        """兩台示波器現在設定的畫面時間（LeCroy：中心 = -TRIG_DELAY、寬 10 格）聯集 (s, s)；讀不到 → None"""
        wins = []
        for ln in (ms, ss):
            try:
                td = _num(ln.q("TIME_DIV?")) or 0.0
                dl = _num(ln.q("TRIG_DELAY?")) or 0.0
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                continue
            if td > 0:
                wins.append((-dl - 5 * td, -dl + 5 * td))
        return (min(a for a, _b in wins), max(b for _a, b in wins)) if wins else None

    def _combo_limits(self, ms, ss, waves):
        """合併圖整輪固定的 (xlim s, ylim V)：
        時間 = 兩台示波器設定的畫面（LeCroy：中心 = -TRIG_DELAY、寬 10 格）聯集；
        電壓 = 這輪所有 case 的 ARB 最高電壓 × 1.1（沒有 ARB → 第一張的最大值），取 0.5 V 整數倍"""
        xl = self._scope_window(ms, ss)
        top = 0.0
        if self._arb_on():
            try:
                from . import arbtpl as T
                for x in self.cfg["arb"]["chans"]:
                    ns = T.n_sweep(x["tpl"], x["p"])
                    for idx in range(max(ns, 1)):
                        top = max(top, _arb_levels(T.build(x["tpl"], x["p"], ch=x["ch"], idx=idx if ns else None))[2])
            except Exception:  # noqa: BLE001
                top = 0.0
        if top <= 0:
            from .figs import SEP_V
            units = self.cfg.get("units") or {}
            names = {(m, int(ch)): nm for m, lst in (self.cfg.get("chans") or {}).items() for ch, nm in lst}
            vals = [float(np.max(w[1])) for (m, ch), w in waves.items()           # 0.171：VSTR 在下面小圖，不撐上面的軸
                    if (units.get(m) or {}).get(ch, "V") != "A" and names.get((m, ch)) not in SEP_V and len(w[1])]
            top = max(vals) if vals else 1.0
        yl = (-0.2, max(1.0, float(np.ceil(top * 1.1 / 0.5) * 0.5)))
        self.log(f"合併圖固定刻度：時間 {xl[0] * 1e3:.2f}～{xl[1] * 1e3:.2f} ms、電壓 {yl[0]:g}～{yl[1]:g} V" if xl
                 else f"合併圖固定刻度：電壓 {yl[0]:g}～{yl[1]:g} V（時間讀不到 → 依資料）")
        return xl, yl

    def _case_of(self, seq):
        """第 seq 次跑的是哪個 case → {"case_idx", "case_txt"}（沒有 ARB／全部一起掃 → 空）"""
        if not self._arb_on():
            return {}
        try:
            from . import arbtpl as T
            x = self.cfg["arb"]["chans"][0]
            idx, _cfg = self._arb_build(seq, x)
            if idx is None:
                return {}
            de = T.describe(x["tpl"], x["p"], idx)
            txt = " ".join(str(v) for v in (f"Case {de['case']}" if de.get("case") else "", de.get("case_label", "")) if v)
            # 12-08 使用者：「進行第二輪測試進度要刷新，有停留在第一輪結果」→ 帶第幾輪，換輪時 UI 清掉上一輪的 ✓／✗
            ns = T.n_sweep(x["tpl"], x["p"])
            sel = [int(i) for i in (self.cfg["arb"].get("cases") or []) if 0 <= int(i) < ns]
            n = len(sel) or ns
            return {"case_idx": idx, "case_txt": txt or de.get("sweep", ""), "round": (seq - 1) // n + 1 if n else 1,
                    "case_no": de.get("case") or idx + 1, "n_case": n}
        except Exception:  # noqa: BLE001
            return {}

    def _seq_folder(self, seq):
        """每次擷取的資料夾名稱。12-09 使用者：「輸出結果資料夾可以有 test case 編號嗎 不要用時間」
        → 0001_Case01；循環多輪 → 0011_Case01_第2輪；沒有 ARB case（只擷取）→ 0001_擷取。
        序號照舊放最前面（排序、報告用 0001_* 找資料夾、檔名前綴 0001_ 都不變）"""
        co = self._case_of(seq)
        name = f"{seq:04d}"
        if not co.get("case_no"):
            return name + "_擷取"
        if co.get("case_no"):
            try:
                name += f"_Case{int(co['case_no']):02d}"
            except (TypeError, ValueError):
                name += f"_Case{co['case_no']}"
            n, tot = int(co.get("n_case") or 0), int(self.cfg.get("count") or 0)
            if n and tot > n:
                name += f"_第{co.get('round', 1)}輪"
        return name

    def _file_tag(self, seq):
        """0.099（12-10 使用者：「主輔機每個 case 波形檔名可以有 test id、test case、loop 檔名嗎？」）
        → 波形檔（.trc／CSV／NPZ）與兩台實圖檔名在序號後面加 TID10_Case01_Loop1_：
        0001_TID10_Case01_Loop1_主_WR8208HD_C1_CORE.trc。非 Test ID 的 ARB → 不帶 TID；只擷取（沒有 case）→ 空（照舊）"""
        co = self._case_of(seq)
        if not co.get("case_no"):
            return ""
        parts = []
        try:
            from . import arbtpl as T
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl", "")
            m = re.match(r"Test ID (\d+)", T.TPL_NAME.get(tpl, "") if tpl else "")
            if m:
                parts.append(f"TID{m.group(1)}")
        except Exception:  # noqa: BLE001
            pass
        try:
            parts.append(f"Case{int(co['case_no']):02d}")
        except (TypeError, ValueError):
            parts.append(_BAD_CH.sub("-", f"Case{co['case_no']}"))
        parts.append(f"Loop{int(co.get('round') or 1)}")
        return "_".join(parts) + "_"

    def _arb_prepare(self, seq):
        """arm 示波器之前：這次 ARB 從 0 V 開始、輸出可能還在高電壓 → 先下電（12-04 實機：下電放在 arm 之後，
        示波器被放電的下降沿觸發／佔掉，抓到的是放電不是 ramp）"""
        cold = False
        for x in self.cfg["arb"]["chans"]:
            _idx, cfg = self._arb_build(seq, x)
            self._pre_discharge(seq, x, cfg)
            v0, _v1, top = _arb_levels(cfg)
            cold = cold or (top > 0 and v0 <= LOW_FRAC * top)
        if cold:
            self._wait_trig_low(seq)
        if self._strict():                                   # 0.141 Test ID 4／5
            if cold:
                self._wait_vbus_low(seq)                     # 這次 ARB 從 0 V 上電 → VBUS < 0.1 V 才往下
            else:
                self._power_on_first(seq)                    # 這次從 VIN 往下、DUT 現在沒電 → 先上電

    DUT_OFF_MAX_S = 30.0       # 等觸發通道真的掉下來最多幾秒
    DUT_OFF_POLL_S = 0.5

    def _trig_level_now(self, ms):
        """主示波器觸發通道現在的電壓：SINGLE → FRTR 強制擷取一次 → Cn:PAVA? MEAN。讀不到 → None"""
        import re
        src = str((self.cfg.get("trig") or {}).get("src") or "C8").split()[0].upper()
        if not re.match(r"^C\d+$", src):
            return None
        ms.w("TRIG_MODE SINGLE")
        ms.w("FRTR")
        wait_idle(ms, 2.0)
        r = str(ms.q(f"{src}:PAVA? MEAN"))
        m = re.search(r"MEAN,\s*([-+0-9.Ee]+)", r)
        if not m:
            return None
        v = float(m.group(1))
        return None if abs(v) > 1e3 else v

    def _wait_trig_low(self, seq):
        """12-07 實機（交給 Claude 操作 DC margin，case 4 跑 3 輪）：每一輪第 1 次 ARB 都沒觸發、重試才有。
        DUT 有 PLP，VIN 放電到 0 V 停 1 s 時 RSTn 還被撐在高電位，沒有上升沿可以觸發；前一輪上電越久（PLP 充越飽）撐越久。
        → arm 之前先看主觸發通道（RSTn）：用主示波器強制擷取讀 Mean，掉到準位一半以下（真的斷電）才 arm、跑 ARB；
        最多等 30 s。讀不到（模擬、舊韌體）→ 照舊不等。"""
        ms = self.links["master"]
        t = self.cfg.get("trig") or {}
        try:
            lv = abs(float(t.get("level") if t.get("level") is not None else 0.9))
        except (TypeError, ValueError):
            lv = 0.9
        thr = max(0.5 * lv, 0.05)
        t0 = time.monotonic()
        v = None
        try:
            while not self.stop_evt.is_set():
                v = self._trig_level_now(ms)
                if v is None:
                    return
                if v <= thr or time.monotonic() - t0 >= self.DUT_OFF_MAX_S:
                    break
                time.sleep(self.DUT_OFF_POLL_S)
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次：讀主觸發通道電壓失敗（{type(e).__name__}: {e}）→ 不等")
            return
        finally:
            try:
                ms.w("CLEAR_SWEEPS")                         # 強制擷取不算進 P 量測統計
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass
        if v is None:
            return
        dt = time.monotonic() - t0
        src = str(t.get("src") or "C8").split()[0]
        if v <= thr:
            if dt >= 1.0:
                self.log(f"⏬ 第 {seq} 次：等主觸發 {src} 掉到 {thr:.2f} V 以下（DUT PLP 撐著）{dt:.1f} s → 現在 {v:.3f} V，才 arm")
        else:
            self.log(f"⚠ 第 {seq} 次：等 {dt:.0f} s 主觸發 {src} 還在 {v:.3f} V（沒掉到 {thr:.2f} V 以下）→ 照跑，可能等不到觸發")

    def _arb_go(self, seq):
        """下載（這次的掃描值）→ 同一個 *TRG 啟動所有通道。回傳 (info dict, 長度 s)"""
        from . import arbtpl as T
        from . import n6705 as N
        from u2core import arbmodule as AM
        a = self.cfg["arb"]
        info, dur, txt = {"sweep_mode": a.get("sweep_mode", "each"), "channels": []}, 0.0, []
        self._arb_cfgs = []                                  # 這次的 ARB（報告的「ARB 波形」單張圖）
        for x in a["chans"]:
            idx, cfg = self._arb_build(seq, x)
            cmds = self.psu.call(lambda d, cfg=cfg, lb=x.get("label", ""): N.download(d, cfg, lb, log=self.log))
            self._arb_cfgs.append((x, cfg))
            d_s = float(AM.duration(cfg) or 0.0)
            dur = max(dur, d_s)
            de = T.describe(x["tpl"], x["p"], idx)
            info["channels"].append(dict(de, ch=x["ch"], label=x.get("label", ""), shape=cfg.shape, duration_s=d_s,
                                         repeat=cfg.repeat, scpi=cmds))
            txt.append(f"CH{x['ch']} {x.get('label', '')} {de['template_name']}" + (f" [{de['sweep']}]" if de.get("sweep") else ""))
        self.psu.call(lambda d: N.start(d, [x["ch"] for x in a["chans"]]))
        ends = {}
        for x, cfg in self._arb_cfgs:
            v0, v1, top = _arb_levels(cfg)
            self._arb_end[int(x["ch"])] = v1
            ends[int(x["ch"])] = (v1, top)
            if top > 0 and v1 <= LOW_FRAC * top:             # 這次停在 0 V：ARB 跑完那一刻起算 PLP 放電時間
                self._arb_off_t[int(x["ch"])] = time.monotonic() + dur
        # 所有 ARB 通道都停在 0 V（Ramp down 等）→ DUT 沒電，這次不認碟
        self._arb_off = bool(ends) and all(top > 0 and v1 <= LOW_FRAC * top for v1, top in ends.values())
        self._arb_txt = "；".join(txt)
        self._arb_info = info
        self.log(f"⚡ 第 {seq} 次 N6705 ARB 啟動：{self._arb_txt}（{dur * 1e3:.1f} ms）")
        return info, dur

    def _pre_discharge(self, seq, x, cfg):
        """ARB 從 0 V 開始（Ramp up 等），但輸出現在可能還在高電壓（第一個 case、手動開著、上一個 case 停在 VIN）
        → 先放電到 0 V 並停 off_s 秒，DUT 真的斷電後才跑（12-04 實機：只有 ARB 前 2 ms 的 0 V，VIN 只掉到 2.4 V）"""
        from . import n6705 as N
        v0, _v1, top = _arb_levels(cfg)
        ch = int(x["ch"])
        if top <= 0 or v0 > LOW_FRAC * top:
            return
        prev = self._arb_end.get(ch)
        hold = float(self.cfg["arb"].get("off_s", OFF_S_DEF))
        if prev is not None and prev <= LOW_FRAC * top:      # 上一個 case 已經停在 0 V（Ramp down）→ 0 V 也要停滿 hold 秒（PLP 放電）
            t_off = self._arb_off_t.get(ch)
            rem = hold - (time.monotonic() - t_off) if t_off is not None else 0.0
            if rem > 0:
                self.log(f"⏬ 第 {seq} 次：上一個 case 停在 0 V 才 {hold - rem:.1f} s → 再停 {rem:.1f} s（PLP 放電，共 {hold:g} s）才跑")
                self.stop_evt.wait(rem)
            return
        thr = LOW_FRAC * top
        v, waited = self.psu.call(lambda d: N.discharge(d, ch, thr, hold_s=hold, max_s=hold + 6.0, stop_evt=self.stop_evt))
        vt = "讀不到" if v is None else f"{v:.3f} V"
        ok = v is not None and v <= thr
        self.log(f"{'⏬' if ok else '⚠'} 第 {seq} 次 ARB 前先下電：CH{ch} 設 0 V、讀回 {vt}"
                 + (f"，停 {hold:g} s（DUT 完全斷電）" if ok else f"（{waited:.1f} s 內沒降到 {thr:.2f} V 以下）")
                 + " → 才跑這個 case")
        self._arb_end[ch] = v if v is not None else 0.0
        self._arb_off_t[ch] = time.monotonic() - (hold if ok else 0.0)

    def _wait_links(self, seq, n_tot):
        down = [ln for ln in self._all_links() if not ln.up]
        if not down:
            return
        t0 = time.time()
        names = "、".join(ln.model for ln in down)
        self.log(f"⏸ 擷取暫停（第 {seq} 次前）：等 {names} 重連")
        self.emit("progress", {"n": self.done, "N": n_tot, "state": "paused", "msg": f"等 {names} 重連"})
        for ln in self._all_links():
            if not ln.wait_up(stop_evt=self.stop_evt):
                return
        gap = time.time() - t0
        self.gaps.append((seq, gap, names))
        self._gap_note = f"第 {seq} 次前斷線 {gap:.1f} s（{names}）"
        self.log(f"▶ 繼續擷取：{names} 已重連，空檔 {gap:.1f} s")

    # ---------------------------------------------------------------- 一次
    def _apply_trig(self, link, retry=0):
        """把這次擷取快照的主觸發（預設 C8 VIN）寫到主示波器；示範模式改 SimBus.trig
        retry ≥ 1（12-07：ARB 跑完沒觸發的重試）：上升沿、觸發通道有標稱電壓 → 準位至少拉到標稱 75 %
        （主機開著時 PERST# 等訊號經 DUT pull-up 反灌約 0.9–1 V，50 % 的 0.89 V 可能一開始就已經在上面、等不到上升沿）"""
        if self._rev_sync():                         # 0.130 Test ID 11：主收輔 6104B AUX OUT（Trigger Out）
            from . import settings as ST
            if self._sv4_vin() or self._sv5_half_vin() or self._sv3_down_vin():
                self._sv4_trig_used = True
            for cmd in (f"TRIG_SELECT EDGE,SR,{ST.EXT_SRC},HT,OFF", f"{ST.EXT_SRC}:TRIG_LEVEL {ST.EXT_LEVEL:.6g}",
                        f"{ST.EXT_SRC}:TRIG_SLOPE {ST.EXT_SLOPE}"):
                link.w(cmd)
            return
        t = self.cfg.get("trig") or {}
        src = str(t.get("src") or "C8").split()[0]
        level = t.get("level")
        slope = str(t.get("slope") or "NEG").upper()
        if self._sv4_kind(getattr(self, "_case_seq", None)) == "rstn2":   # 0.141 第二張：RSTn ↓ 觸發
            slope = "NEG"
            self._sv4_trig_used = True
        if level is None:
            level = 0.9
        if retry and slope == "POS":
            from . import pmeas as PM
            chn = PM.ch_of(src) or 8
            nm = next((n for c_, n in (self.cfg.get("chans") or {}).get(link.model, []) if int(c_) == chn), "")
            vn = self._vnom().get(nm, 0) or 0
            if vn and float(level) < 0.75 * vn:
                level = round(0.75 * vn, 3)
                self.log(f"↻ 重試觸發準位：{src} {nm} 拉到 {level:g} V（標稱 {vn:g} V 的 75 %，避開反灌電壓）")
        dev = getattr(link, "dev", None)
        if dev is not None and getattr(dev, "sim", False) and getattr(dev, "bus", None):
            dev.bus.set_trig(src, float(level), slope)
            return
        from . import pmeas as PM
        from . import settings as ST
        ch = PM.ch_of(src) or 8
        for cmd in ST.trigger_cmds(ch, level, slope):
            link.w(cmd)
        if slope == "EITHER":                       # 同 settings.write_trigger：WINDOW 沒生效 → VBS Either
            try:
                q = getattr(link, "q", None)
                if q is not None and ST.slope_q(q, ch) != "EITHER":
                    link.w(f'VBS \'app.Acquisition.Trigger.C{ch}.Slope = "Either"\'')
                    if ST.slope_q(q, ch) != "EITHER" and not getattr(self, "_slope_warned", False):
                        self._slope_warned = True
                        self.log(f"⚠ 主觸發 C{ch} 斜率讀回不是 Either（{ST.slope_q(q, ch) or '讀不到'}）")
            except Exception:  # noqa: BLE001
                pass

    ARB_PHASE = {"RAMP": "ARB Ramp 上電後", "BROWNOUT": "Brownout 恢復後", "ONOFFON": "ON-OFF-ON 的 ON 之後",
                 "SV3": "Test ID 3 ARB 結束後", "SV4": "Test ID 4 上電後", "SV5": "Test ID 5 ARB 結束後", "SV10": "Test ID 10 準位停留後",
                 "SV11": "Test ID 11 回到 VIN 之後", "SV12": "Test ID 12 恢復後"}

    # ---------------------------------------------------------------- 沒觸發 → 強制擷取 ＋ Auto scale
    def _force(self, link, wait_s=FORCE_WAIT_S):
        """FRTR（FORCE_TRIGGER）：SINGLE 狀態下立刻擷取一筆 → 等 INR? / TRIG_MODE? 確認"""
        link.w("FRTR")
        return wait_trig(link, wait_s, self.stop_evt)

    def _vstate_init(self):
        """開始時記下兩台目前每通道 V/div／Offset（GUI 讀回的 vhold；沒有就讀一次）→ 每次擷取後 Auto scale 用"""
        from . import settings as ST
        self._vstate = {}
        hold = self.cfg.get("vhold") or {}
        for ln in self.links.values():
            m = ln.model
            rows = hold.get(m) or []
            if not rows:
                units = (self.cfg.get("units") or {}).get(m) or {}
                try:
                    rows = ln.call(lambda d, m=m, units=units: ST.read_vdiv(d.q, m, units))
                except Disconnected:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 讀 {m} V/div 失敗（這台這次不做自動 Auto scale）：{type(e).__name__}: {e}")
                    rows = []
            self._vstate[m] = {int(r["ch"]): {"vdiv": r.get("vdiv"), "offset": r.get("offset")} for r in rows}

    def _auto_range(self, seq, waves, s_ok):
        """2026-12-07 使用者：「再確定 auto scale 波形要自動化」→ 每次擷取後（有觸發／強制擷取都算、不用勾）
        看這一筆波形：削頂／出畫面／太小的通道自動重設 V/div＋Offset（autorange.plan_changes），其他通道不動；
        寫完讀回 → 更新目前刻度、emit("vdiv")（GUI 記成最後的 H/V 設定）。下一次擷取起生效"""
        from . import autorange as AR
        from . import settings as ST
        from .rails import NAMES
        if not self.cfg.get("auto_range", True):
            return
        st = getattr(self, "_vstate", None)
        if st is None:
            return
        plan = {m: {int(r["ch"]): r.get("vmax") for r in rows} for m, rows in (self.cfg.get("autoscale") or {}).items()}
        for role, ln in (("slave", self.links["slave"]), ("master", self.links["master"])):
            m = ln.model
            if role == "slave" and not s_ok:
                continue
            names = {i + 1: n for i, n in enumerate(NAMES.get(m, []))}
            ch = AR.plan_changes(waves, st.get(m) or {}, plan.get(m), m, names)
            if not ch:
                continue
            units = (self.cfg.get("units") or {}).get(m) or {}
            rows = [{"ch": x["ch"], "vdiv": x["vdiv"], "offset": x["offset"]} for x in ch]
            try:
                bad = ln.call(lambda d, rows=rows, m=m, units=units: ST.write_vdiv(d.w, d.q, m, rows, units))
                rb = ln.call(lambda d, m=m, units=units: ST.read_vdiv(d.q, m, units))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次後 Auto scale 失敗（{m}）：{type(e).__name__}: {e}")
                continue
            st[m] = {int(r["ch"]): {"vdiv": r.get("vdiv"), "offset": r.get("offset")} for r in rb}
            u = lambda c: "A" if units.get(c) == "A" else "V"   # noqa: E731
            self.log(f"Auto scale（第 {seq} 次後，自動）：{m} " + "、".join(
                f"C{x['ch']} {x['name']} {x['why']} {AR.fmt_v(x['from'])}{u(x['ch'])}→{AR.fmt_v(x['vdiv'])}{u(x['ch'])}/div"
                for x in ch) + ("" if not bad else f"；讀回不符：{'；'.join(bad[:3])}") + "（下一次擷取起生效）")
            self.emit("vdiv", {"model": m, "rows": rb, "auto": [x["ch"] for x in ch]})

    def _autoscale(self, seq):
        """強制擷取後兩台 Auto scale（u2core.scopescale.auto_scale_channels；示範模式只記錄）"""
        plan = self.cfg.get("autoscale") or {}
        hold = self.cfg.get("vhold") or {}
        if hold:                         # 12-04「照目前儀器 H/V 設定值」：有讀回的 V/div → 還原成那組，不 Auto scale
            from . import settings as ST
            for ln in self.links.values():
                rows = hold.get(ln.model) or []
                if not rows:
                    continue
                units = (self.cfg.get("units") or {}).get(ln.model) or {}
                try:
                    bad = ln.call(lambda d, rows=rows, units=units, model=ln.model: ST.write_vdiv(d.w, d.q, model, rows, units))
                    self.log(f"強制擷取後還原 {ln.model} V/div（讀回的儀器設定）" + (f"：{'；'.join(bad)}" if bad else "：OK"))
                except Disconnected:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 還原 V/div 失敗（{ln.model}）：{type(e).__name__}: {e}")
            return
        if not plan:
            return
        for ln in self.links.values():
            chans = plan.get(ln.model) or []
            if not chans:
                continue
            try:
                from u2core.scopescale import auto_scale_channels
                from . import settings as ST
                units = (self.cfg.get("units") or {}).get(ln.model) or {}

                def job(d, chans=chans, units=units, model=ln.model):
                    auto_scale_channels(d.w, d.q, chans, verify=False)      # 示範模式送到模擬示波器（記住數值、可讀回）
                    return ST.read_vdiv(d.q, model, units)                  # 調完讀回 → GUI ③ 通道表
                rows = ln.call(job)
                self.log(f"Auto scale（第 {seq} 次強制擷取後）：{ln.model} {len(chans)} CH；讀回 "
                         + "、".join(f"C{r['ch']} {r['vdiv']:g}/div" for r in rows
                                    if r.get("vdiv") is not None and any(x["ch"] == r["ch"] for x in chans)))
                self.emit("vdiv", {"model": ln.model, "rows": rows})
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ Auto scale 失敗（{ln.model}）：{type(e).__name__}: {e}")

    # ---------------------------------------------------------------- Test ID 結果表
    def _tid_info(self):
        chs = (self._arb_info or {}).get("channels") or []
        return chs[0] if chs and chs[0].get("test_id") else None

    @staticmethod
    def _rec(nv):
        if not nv:
            return "N/A", "沒有啟用自動認碟（NVMe rescan）"
        r = nv.get("result")
        pw = nv.get("pwrdis")
        if pw:                                                       # 12-09 Test ID 13 PWRDIS
            ae = pw.get("at_end") or {}
            end = (f"；pattern 結束（PWRDIS {pw.get('end')}）主機開著 rescan：{ae.get('result')}，{ae.get('found', 0)} 顆"
                   if ae else "")
            io = "；I/O Run／Verify 本工具沒跑（略過）" if pw.get("io_skip") else ""
            if pw.get("vil") is not None:
                lvl = f"（IO level：H = VIH min {pw.get('vih'):g} V、L = VIL max {pw.get('vil'):g} V）"
                end += lvl
            if r == NV.OK:
                return "PASS", (f"PWRDIS pattern 跑完 → 重開測試主機（PWRDIS "
                                + (f"VIL max {pw['vil']:g} V" if pw.get("vil") is not None else "L") + f"）後認到{end}{io}")
            if r == NV.ERR:
                return "N/A", f"{r}：{nv.get('detail', '')}{end}{io}".strip("：")
            return "FAIL", f"{r}" + (f"：{nv['detail']}" if nv.get("detail") else "") + f"（PWRDIS pattern 跑完重開主機後）{end}{io}"
        if r == NV.OK:
            if (nv.get("gate") or {}).get("dut_off_retry"):         # 12-08：第一次開機卡住 → DUT 斷電開機正常 → 回 VIN 再開機認到
                return "PASS", ("主機關著時 DUT 在這個 case 的 VIN 上電（示波器擷取）→ 第一次開主機沒回來；"
                                "DUT 斷電主機開得起來 → DUT 回到這個 case 的 VIN 再開機後認到")
            if (nv.get("gate") or {}).get("boot_edge"):             # 12-09：主機開機瞬間 DUT 上電
                return "PASS", "開機瞬間 DUT 在這個 case 的 VIN 上電（示波器擷取）→ 主機開機後認到（M.2 槽不支援熱插拔）"
            if (nv.get("gate") or {}).get("host_off"):              # 12-07：主機關著 DUT 上電 → 開主機認到
                return "PASS", "主機關著時 DUT 在這個 case 的 VIN 上電（示波器擷取）→ 開主機後認到（M.2 槽不支援熱插拔）"
            if (nv.get("gate") or {}).get("after_reboot"):          # 12-07：重開主機（DUT 一起上電）後才認到
                return "PASS", "重開測試主機、DUT 一起在這個 case 的 VIN 重新上電後認到（主機開著 rescan 認不到：M.2 槽不支援熱插拔）"
            return "PASS", ""
        if r == NV.ERR:
            return "N/A", f"{r}：{nv.get('detail', '')}".strip("：")
        return "FAIL", f"{r}" + (f"：{nv['detail']}" if nv.get("detail") else "")

    def _tid_row(self, seq, how, folder):
        x = self._tid_info()
        if x is None:
            return
        rec, note = self._rec(self._nvme_last)
        if self._ramp_t1(seq) is not None and self._case_powers_off(seq):
            # 12-08 使用者：「Ramp down 不判 fail 只記錄」→ 下電 case 判定欄寫「記錄」（不是 PASS／FAIL／N/A，報告也不會被當 N/A 拿掉）
            rec = "記錄"
            note = "Ramp down（下電）：只記錄 8 CH 下電波形、VIN slew rate、VIN 0 V → RSTn ↓，不判；下電後 DUT 沒電、不認碟"
        elif self._sv4_kind(seq) == "rstn2":
            rec = "記錄"
            note = (f"Power Off 第二張（主 RSTn ↓ 觸發、{self._rstn2_tdiv() * 1e3:g} ms/div）：只記錄 RSTn 拉低前後各 rail 的下電細節，"
                    "不判；下電後 DUT 沒電、不認碟")
        self._tid_rows.append([seq, f"Test ID {x['test_id']}", x.get("case", ""), x.get("case_label", ""), x.get("point", ""),
                               how, rec, note, os.path.basename(folder) if folder else ""])
        self._tid_write()

    def _tid_write(self, extra=()):
        if not self._tid_rows and not extra:
            return
        with open(os.path.join(self.run_dir, "TestID_結果.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(TID_HEAD)
            w.writerows(self._tid_rows)
            w.writerows(extra)

    def _tid_finish(self):
        """Test ID 11：表上 case 7–10（127 s 級，需 DUT UART 下 CAP test）本工具不跑 → 結果表列 N/A。
        0.128 起 Test ID 11 改 VIN → OFF t → 回到 VIN，case 編號 = 使用者填的 OFF t 順序，跟舊表 case 7–10（ON 時間）對不上 → 不再補列"""
        if True or not self._tid_rows or self._tid_rows[0][1] != "Test ID 11":
            return
        from . import arbtpl as T
        try:
            from u2core import vinsv as SV
            cases = [(no, f"t {SV.t_text(t_ms)}", pt) for no, t_ms, pt in SV.ID11_CASES if no >= 7]
        except Exception:  # noqa: BLE001
            cases = []
        done = {r[2] for r in self._tid_rows}
        extra = [["", "Test ID 11", no, cond, pt, "未執行", "N/A", T.ID11_NA_NOTE, ""]
                 for no, cond, pt in cases if no not in done]
        self._tid_write(extra)

    # ---------------------------------------------------------------- Test ID 13 PWRDIS（12-09）
    def _is_pwrdis(self):
        """12-09 使用者：「把 pwrdis 加進來這個 UI 內，會透過 6705 ARB 去控制 pwrdis，M.2 會由主板供電」
        → N6705 選的通道只打 PWRDIS（L 0 V／H 3.3 V）；每個 case 都重開主機認碟。
        0.116（12-10 使用者：「PWRDIS 行為會從 CH3 造 ARB，然後 M.2 由 CH1 供電 3V3 VIN」）→ PWRDIS 通道、DUT 供電通道
        都是 Test ID 13 參數（預設 CH3／CH1；DUT 供電通道 0 = 主機板供電，照舊）"""
        from . import arbtpl as T
        try:
            return self._arb_on() and ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") == T.PWRDIS
        except Exception:  # noqa: BLE001
            return False

    def _pw_chans(self):
        return [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]

    def _pw_vin_ch(self):
        """0.116 Test ID 13：DUT VIN 由 N6705 哪個通道供電（參數 vch，預設 CH1）；0／空 = 主機板供電、跟 PWRDIS 同通道 → None"""
        if self.psu is None or not self._is_pwrdis():
            return None
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        try:
            ch = int(float(str((x.get("p") or {}).get("vch") or 0)))
        except ValueError:
            return None
        return ch if ch in (1, 2, 3, 4) and ch not in self._pw_chans() else None

    def _pw_vin_v(self):
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        try:
            v = float(str((x.get("p") or {}).get("vin") or 3.3).lower().replace("v", "").strip())
        except ValueError:
            v = 3.3
        return v if v > 0 else 3.3

    def _pw_vin(self, on):
        """DUT VIN 通道 ON（設 vin、輸出 ON）／OFF（放電到 0 V、停 off_s，PLP 放電）→ 說明；沒有 DUT 供電通道 → """""
        from . import n6705 as N
        vch = self._pw_vin_ch()
        if not vch:
            return ""
        v = self._pw_vin_v()
        try:
            if on:
                rb = self.psu.call(lambda d: N.set_dc(d, vch, v, output=True))
                self._pw_vin_up = True
                return f"CH{vch} DUT VIN {v:g} V ON" + (f"（讀回 {rb:.3f} V）" if rb is not None else "")
            hold = float((self.cfg.get("arb") or {}).get("off_s", OFF_S_DEF))
            vt = self.psu.call(lambda d: N.discharge(d, vch, 0.1 * v, hold_s=hold, max_s=hold + 6.0,
                                                     stop_evt=self.stop_evt))[0]
            self._pw_vin_up = False
            return f"CH{vch} DUT VIN 放電到 {'—' if vt is None else f'{vt:.3f}'} V、停 {hold:g} s"
        except Exception as e:  # noqa: BLE001
            return f"CH{vch} DUT VIN {'ON' if on else '放電'}失敗：{e}"

    def _pw_power(self, level, cycle=False, back=True):
        """PWRDIS 準位＋DUT VIN（N6705 供電時）→ 說明。
        cycle：DUT VIN 先放電到 0 V、停 off_s，再設 PWRDIS level（同以前主機板供電：主機關機 M.2 也斷電，碟在 PWRDIS 準位下上電）；
               back → 馬上回 VIN；不 back → 等開機那一刻（on_boot）才上電（12-10：主機 S5 時 DUT 不要有電，免得倒灌主機）。
        不 cycle：PWRDIS 設 level，DUT VIN 還沒開過就開"""
        out = []
        if cycle:
            out.append(self._pw_vin(False))
        out.append(self._pw_level(level))
        if (cycle and back) or (not cycle and not getattr(self, "_pw_vin_up", False)):
            out.append(self._pw_vin(True))
        return "；".join(x for x in out if x)

    def _pw_level(self, level):
        """PWRDIS 通道設 DC：'L' → 0 V（item 9 IO level = VIL max）、'H' → PWRDIS High（item 9 = VIH min）；
        輸出 ON（PWRDIS 不浮接）→ 說明文字"""
        from . import n6705 as N
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        try:
            hv = float(str((x.get("p") or {}).get("hv") or 3.3).lower().replace("v", "").strip())
        except ValueError:
            hv = 3.3
        pw = self._pw or {}
        hv = pw.get("hv", hv)
        v = hv if level == "H" else float(pw.get("lv") or 0.0)
        out = []
        for ch in self._pw_chans():
            try:
                rb = self.psu.call(lambda d, ch=ch: N.set_dc(d, ch, v, output=True))
                self._arb_end[ch] = v
                out.append(f"CH{ch} PWRDIS {level}（{v:g} V" + (f"，讀回 {rb:.3f} V" if rb is not None else "") + "）")
            except Exception as e:  # noqa: BLE001
                out.append(f"CH{ch} PWRDIS 設 {level} 失敗：{e}")
        return "；".join(out)

    def _dut_capacity(self):
        """0.173 DUT 容量（PJ2 C_STR 依容量：960GB／4TB 560 µF、240GB／480GB／2TB 470 µF）：手動「容量」欄優先，
        沒填 → 最近一次認碟（沒有 → 開始前認碟）的 NVMe 容量 bytes；都沒有 → None（PJ2 用 560 µF、說明寫容量不明）"""
        man = str(((self.cfg.get("dut") or {}).get("cap")) or "").strip()
        if man:
            return man
        for res in (getattr(self, "_nvme_last", None), getattr(self, "_pre_nvme", None)):
            for d in ((res or {}).get("drives") or []):
                if d.get("capacity_b"):
                    return d["capacity_b"]
        return None

    def _vl_start(self, seq, t_end):
        """0.171（12-18 使用者：「IBUS 拿掉後沒有負載電流，設計 hold-up 要改寫法（例如讀 N6705 電流），不可以留空或算錯」）：
        ARB pattern 一開始（*TRG）就背景量 N6705 DUT VIN 通道（= ARB 通道）的 V／I（vinload.Sampler，每 0.2 s，到 pattern 結束）；
        _plp_events 用 VIN 開始掉之前那個準位的讀回算負載功率。cfg["vin_load"]=False 不量"""
        from . import vinload as VL
        self._vl_stop()
        chs = self._pw_chans()
        if not chs or getattr(self, "psu", None) is None or not self.cfg.get("vin_load", True):
            return
        self._vl = {"seq": seq, "ch": chs[0], "smp": VL.Sampler(self.psu.call, chs[0], t_end + 0.3, self.stop_evt).start()}

    def _vl_stop(self):
        x = getattr(self, "_vl", None)
        self._vl = None
        if x:
            try:
                x["smp"].stop()
            except Exception:  # noqa: BLE001
                pass

    def _vl_take(self, seq):
        """這次（seq）的 N6705 VIN 讀回 → (通道, [(t, V, A)], errors)；沒量 → None（收掉背景量測）"""
        x = getattr(self, "_vl", None)
        if not x or x.get("seq") != seq:
            return None
        self._vl = None
        x["smp"].stop()
        return x["ch"], list(x["smp"].samples), list(x["smp"].errors)

    def _pw_i_start(self, seq, t_end):
        """0.135（12-15 使用者問「PWRDIS IOL IOH 是多少」→ 規格沒有，「要」實際量）：PWRDIS pattern 一開始（*TRG）
        就背景量 N6705 PWRDIS 通道的 V／I（pwrdisi.Sampler，每 0.2 s 一次，到 pattern 結束）。cfg["pw_curr"]=False 不量"""
        from . import n6705 as N
        from . import pwrdisi as PI
        self._pw_i_stop()
        chs = self._pw_chans()
        if not chs or self.psu is None or not self.cfg.get("pw_curr", True):
            return
        ch = chs[0]
        try:
            model = (self.psu.call(lambda d: N.module_models(d)) or {}).get(ch, "")
        except Exception:  # noqa: BLE001
            model = ""
        self._pw_i = {"seq": seq, "smp": PI.Sampler(self.psu.call, ch, t_end + 0.3, self.stop_evt, model=model).start()}
        self.log(f"第 {seq} 次 PWRDIS：背景量 N6705 CH{ch}{' ' + model if model else ''} 電流"
                 f"（每 {PI.PERIOD_S:g} s MEAS:VOLT?／MEAS:CURR?，到 pattern 結束）")

    def _pw_i_stop(self):
        x = getattr(self, "_pw_i", None)
        self._pw_i = None
        if x:
            try:
                x["smp"].stop()
            except Exception:  # noqa: BLE001
                pass

    def _pw_i_finish(self, seq):
        """pattern 跑完 → 收背景量測、依讀回電壓分 H／L 整理 → log、留給 summary（info["pwrdis_i"]）；沒量 → None"""
        from . import pwrdisi as PI
        x = getattr(self, "_pw_i", None)
        if not x or x.get("seq") != seq:
            return None
        self._pw_i = None
        smp = x["smp"]
        smp.stop()
        pw = self._pw or {}
        hv = pw.get("hv")
        if hv is None:
            try:
                hv = float(str((((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("p") or {}).get("hv") or 3.3)
                           .lower().replace("v", "").strip())
            except ValueError:
                hv = 3.3
        st = PI.result(smp, hv, pw.get("lv") or 0.0)
        self.log(f"第 {seq} 次 PWRDIS 電流（N6705 CH{smp.ch}" + (f"；{smp.rng_note}" if smp.rng_note else "") + "）："
                 + (PI.text(st) if st["n"] else "沒有讀到")
                 + (f"；換準位中間 {st['mid']} 點不算" if st.get("mid") else "")
                 + (f"；⚠ {'；'.join(smp.errors)}" if smp.errors else ""))
        self._pw_i_last = {"seq": seq, "res": st}
        return st

    def _pw_case(self, seq):
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        from . import arbtpl as T
        idx, _cfg = self._arb_build(seq, x)
        c = T.tid_cases(T.PWRDIS, x.get("p") or {})[(idx or 0) % max(1, len(T.tid_cases(T.PWRDIS, x.get("p") or {})))]
        steps = c["make"](1).steps
        lv = float(c.get("lv") or 0.0)
        return {"start": "H" if steps and steps[0][0] > lv + 1e-6 else "L", "end": c.get("end", "L"),
                "label": c.get("label", ""), "io_skip": c.get("io_skip", 0), "hv": c.get("hv"), "lv": lv}

    def _pw_reboot(self, seq, level, why, prog=None):
        """重開測試主機：關機期間 PWRDIS 設 level（DUT 由 N6705 供電 → 先放電到 0 V、開機那一刻才回 VIN）→ 開機（最多 fail_s）
        → (ok, msg)"""
        fn = (self.cfg.get("nvme") or {}).get("reboot")
        if not callable(fn):
            self.log(f"⚠ 第 {seq} 次 PWRDIS：沒有重開主機（④ 沒開自動認碟、沒勾重開或 PWR_SW 通道沒設）→ 不重開，"
                     + self._pw_power(level))
            return False, "沒有重開主機"
        vch = self._pw_vin_ch()
        if prog:
            prog("reboot", msg=f"{why}：重開測試主機（關機期間 PWRDIS {level}）")
        self.log(f"⏻ 第 {seq} 次 PWRDIS：{why} → 重開測試主機（OS 關機 → PWR_SW 開機），關機期間 PWRDIS 設 {level}"
                 + (f"、CH{vch} DUT VIN 先放電，按下開機那一刻才上電" if vch else ""))
        box = {}

        def off():
            return "關機期間 " + self._pw_power(level, cycle=bool(vch), back=bool(box.get("no_on_boot")))
        try:
            ok, msg = self._call_reboot(fn, off, box, limit=True, **({"on_boot": lambda: self._pw_vin(True)} if vch else {}))
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        if vch and not getattr(self, "_pw_vin_up", False) and not self.stop_evt.is_set():
            self.log(f"⚠ 第 {seq} 次 PWRDIS：開機那一刻 DUT VIN 沒上電 → 現在補上：" + self._pw_vin(True))
        self.log(("✓ " if ok else "✗ ") + msg)
        return ok, msg

    def _pw_rescan(self, seq, phase):
        if self._nv is None or not self._nv.enabled or self.stop_evt.is_set():
            return None
        self._nv.kick(seq, phase, 1.0)
        return self._nv.wait(seq)

    def _pw_begin(self, seq, prog=None):
        """case 開始：主機要在這個 case 的 Start 準位開機。L 開始且主機已在 PWRDIS L 開好（上一個 case 結束重開過）→ 不再重開"""
        pc = self._pw_case(seq)
        self._pw = {"seq": seq, "t_end": None, **pc}
        if pc["start"] == "L" and self._pw_booted and not pc["lv"]:     # IO level（L = VIL max）一定重開，在 VIL 開機
            self.log(f"第 {seq} 次 {pc['label']}：主機已在 PWRDIS L 開機、認過碟 → 直接跑 pattern")
            return
        ok, msg = self._pw_reboot(seq, pc["start"], f"{pc['label']} Start {pc['start']}", prog)
        self._pw_booted = False
        if not ok and "沒連回" in str(msg):
            self._host_hang_wait(seq, f"第 {seq} 次 PWRDIS Start 開機沒連回")
        r = self._pw_rescan(seq, f"PWRDIS {pc['start']} 開機後") if ok else None
        self._pw["boot"] = {"ok": ok, "msg": msg, "result": (r or {}).get("result"), "found": (r or {}).get("found", 0)}
        if r is not None:
            self.log(f"第 {seq} 次 PWRDIS {pc['start']} 開機後認碟：{r.get('result')}　找到 {r.get('found', 0)} 顆"
                     + ("（PWRDIS H：碟被 disable，認不到是預期）" if pc["start"] == "H" else ""))

    def _pw_collect(self, seq, prog=None):
        """pattern 跑完 → 主機開著 rescan（只記錄）→ PS_ON 重開（PWRDIS L）→ 認碟 = 這個 case 的結果"""
        pw = self._pw or {}
        t_end = pw.get("t_end")
        if t_end is not None:
            rem = t_end - time.time()
            if rem > 0:
                if prog:
                    prog("arb", msg=f"PWRDIS pattern 還要 {rem:.0f} s 跑完")
                self.log(f"第 {seq} 次：等 PWRDIS pattern 跑完（還有 {rem:.0f} s）")
                if self.stop_evt.wait(rem + 0.5):
                    self._pw_i_finish(seq)
                    return None
        self._pw_i_finish(seq)                                   # 0.135：pattern 跑完 → PWRDIS 電流 H／L 整理、log
        if self._nv is None or not self._nv.enabled:             # 沒開自動認碟：PWRDIS 回 L 就好，不判
            self.log(f"第 {seq} 次 PWRDIS pattern 跑完（沒開自動認碟，不判）→ " + self._pw_power("L"))
            return None
        if not callable((self.cfg.get("nvme") or {}).get("reboot")):   # 沒有 PS_ON 重開：PWRDIS 回 L、主機開著 rescan
            self.log(f"⚠ 第 {seq} 次 PWRDIS：沒有重開主機 → " + self._pw_power("L") + "，主機開著 rescan 當結果")
            res = self._pw_rescan(seq, "PWRDIS pattern 跑完、PWRDIS L 主機開著")
            if res is not None:
                res = dict(res)
                res["pwrdis"] = {"case": pw.get("label", ""), "start": pw.get("start"), "end": pw.get("end"),
                                 "boot": pw.get("boot"), "io_skip": pw.get("io_skip", 0), "at_end": None}
            return res
        at_end = self._pw_rescan(seq, f"PWRDIS pattern 結束（{pw.get('end', 'L')}）主機開著")
        if at_end is not None:
            self.log(f"第 {seq} 次 PWRDIS pattern 結束（{pw.get('end', 'L')}）主機開著 rescan（只記錄）：{at_end.get('result')}"
                     f"　找到 {at_end.get('found', 0)} 顆")
        ok, msg = self._pw_reboot(seq, "L", "pattern 跑完", prog)
        self._pw_booted = False
        if ok:
            res = self._pw_rescan(seq, "PWRDIS case 後重開主機（PWRDIS L）")
            if res is None and not self.stop_evt.is_set():
                res = {"result": NV.ERR, "found": 0, "link": "", "drives": [], "attempts": 0, "seq": seq, "detail": "認碟沒有結果"}
        elif self.stop_evt.is_set():
            res = None
        else:
            hang = f"PWRDIS case 後重開主機 {self._fail_s():g} s 內沒認到碟（{msg}）"
            self.log(f"✗ 第 {seq} 次：{hang} → FAIL，跑下一個 case")
            if "沒連回" in str(msg):
                self._host_hang_wait(seq, f"第 {seq} 次 PWRDIS case 後重開主機沒連回")
            res = {"result": NV.DROP, "found": 0, "link": "", "drives": [], "attempts": 0, "seq": seq, "detail": hang}
        if res is None:
            return None
        res = dict(res)
        res["phase"] = "PWRDIS case 後重開主機（PWRDIS L）"
        res["pwrdis"] = {"case": pw.get("label", ""), "start": pw.get("start"), "end": pw.get("end"),
                         "boot": pw.get("boot"), "io_skip": pw.get("io_skip", 0),
                         "at_end": None if at_end is None else {"result": at_end.get("result"), "found": at_end.get("found", 0),
                                                                "link": at_end.get("link", "")}}
        self._pw_booted = ok and res.get("result") == NV.OK and not pw.get("lv")   # 停在 VIL max（不是 0 V）→ 下一個 case 重開
        if pw.get("lv"):
            res["pwrdis"]["vih"], res["pwrdis"]["vil"] = pw.get("hv"), pw.get("lv")
        return res

    def _no_hotplug(self):
        """12-07 使用者：「Voltage margin case 間太久了」→ 每個 case 都是：主機開著 rescan 4 次（約 55 s）一定認不到
        （M.2 槽不支援熱插拔）→ 重開主機才認到。M.2（ARB 標稱 VIN < 6 V），或已經有 case 要重開才認到 → 之後主機開著不 rescan，
        直接重開主機（OS 關機 → PWR_SW 開機；主機斷電期間 DUT 放電、回到這個 case 的 VIN）再認碟。要有「認到才跑」＋重開主機才走這條。"""
        cfg = self.cfg.get("nvme") or {}
        if not (cfg.get("gate") and callable(cfg.get("reboot")) and self._arb_on()) or self._is_pwrdis():
            return False
        if self._hoston_tid():                                # 0.129 Test ID 11：主機一直開著，ARB 後主機開著認碟
            return False
        if self._nohot is None:
            try:
                p = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("p") or {}
                self._nohot = 0 < float(p.get("vin") or 0) < 6.0
            except (TypeError, ValueError):
                self._nohot = False
            if self._nohot:
                self.log("M.2（VIN < 6 V）槽不支援熱插拔：ARB 上電後主機開著不 rescan（一定認不到），直接重開主機再認碟")
        return bool(self._nohot)

    def _hoston_tid(self):
        """0.129（12-15 使用者：「test id 11 進入 os 後，認到 disk，再做 arb 控制，再做認碟」
        「目的為 os 認到 disk 後，vin 不穩定再回復，驗證能否再認到 disk」）→ Test ID 11：主機一直開著（不走 M.2「主機關著上電」、
        case 間不重開），ARB（VIN → OFF t → 回到 VIN）後主機開著 rescan 認碟；認不到 = FAIL（不算「重開後認到」PASS）"""
        try:
            # 0.144 Test ID 7（Noise on VIN）也是：DUT 一直有電、主機開著，噪訊中主機開著 rescan 認碟
            return bool(self._arb_on()) and ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") in ("SV11", "SV7")
        except Exception:  # noqa: BLE001
            return False

    def _n7_mb(self):
        """Test ID 7 VIN 不是 N6705 供的（0.153 AC ripple board 單獨供電；N6705 整輪不輸出）→ 重開主機、結束都不碰 N6705 的 DUT VIN"""
        if not self._noise7():
            return False
        from . import noise7 as NZ
        return NZ.rb_vin(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("p") or {})

    def _noise7(self):
        """0.144 Test ID 7 · Noise on VIN（noise7.py：每個頻點注入、強制擷取、本機 FFT）"""
        try:
            return bool(self._arb_on()) and ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") == "SV7"
        except Exception:  # noqa: BLE001
            return False

    REV_TIDS = ("SV11", "SV12")

    def _rev_tid(self):
        """0.137（12-16 使用者：Test ID 12「一起改為實體線觸發」）：輔 VIN ↓ 觸發 → AUX OUT → 主 EXT 的 Test ID（11、12）；
        0.141：Test ID 4 Power Off（不含第二張 RSTn ↓）也是"""
        try:
            if not self._arb_on():
                return False
            if ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") in self.REV_TIDS:
                return True
            return self._sv4_vin() or self._sv5_half_vin() or self._sv3_down_vin()
        except Exception:  # noqa: BLE001
            return False

    def _real(self):
        """實機（不是示範模式 SimBus）"""
        ms = (getattr(self, "links", None) or {}).get("master")
        return ms is not None and not bool(getattr(getattr(ms, "dev", None), "sim", False))

    def _sv3_down_vin(self, seq=None):
        """0.145（12-16 使用者：「主輔示波器都有觸發線，所有 test id 確認這個功能都能正常」「Test id 3 兩條觸發線需確認」）：
        Test ID 3 兩條線都用——Ramp up 主 RSTn ↑ → 主 AUX OUT → 輔 EXT（照舊）；Ramp down（實機）改輔 VIN ↓ 3.0 V
        （U.2 同比例 10.9 V）→ 輔 AUX OUT → 主 EXT（同 Test ID 4 Power Off）。
        12-16 實機 Test ID 3（PJ2）：前一個 Ramp up DUT 沒起來（掉盤）→ Ramp down RSTn 沒有下降沿，主等不到 RSTn ↓，
        ARB 重跑 3 次都沒觸發、慢時基強制擷取也沒收完 → 沒存波形；PLP 撐住時間每次不同，觸發前的畫面要用猜的。
        改 VIN ↓ 觸發：VIN 一定會掉，DUT 有沒有起來都抓得到；PLP 撐住、VBUS 放電改以主 RSTn 掉下去的時間為 0 量。
        示範模式（SimBus 沒有 EXT）照舊主 RSTn ↓"""
        seq = getattr(self, "_case_seq", None) if seq is None else seq
        if getattr(self, "_rev_off", False):    # 主收不到輔 AUX OUT（反向那條線沒接）→ 之後照舊主 RSTn ↓（時基、分析都舊做法）
            return False
        try:
            if seq is None or not self._arb_on() or not self._real():
                return False
            x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
            return x.get("tpl") == "SV3" and self._case_powers_off(seq)
        except AttributeError:                  # 測試用的半成品 Capture（沒有 psu／links）
            return False

    def _sv5_half_vin(self, seq=None):
        """0.141 Test ID 5 半掉電 case（實機）→ 輔 VIN ↓ 3.0 V 觸發 → AUX OUT → 主 EXT。12-16 實機 PJ2：底部 2.6 V DUT 不 reset、
        RSTn 不會掉，主 RSTn 觸發永遠等不到；以前靠強制擷取，0.141 不強制擷取 → 每次都缺資料。改 VIN ↓ 觸發，有沒有 reset 都抓得到"""
        seq = getattr(self, "_case_seq", None) if seq is None else seq
        return seq is not None and self._strict() and self._half_case(seq)

    def _sv4_vin(self, seq=None):
        """0.141 這次是 Test ID 4 Power Off 且實機 → 輔 VIN ↓ 觸發（示範模式 SimBus 沒有 EXT → 照舊主 RSTn、Ramp 時基）"""
        return self._sv4_kind(getattr(self, "_case_seq", None) if seq is None else seq) == "off" and self._real()

    def _sv4_kind(self, seq):
        """0.141 Test ID 4 這次 case → "on"（Power On）／"off"（Power Off，輔 VIN ↓ 觸發）／"rstn2"（第二張 RSTn ↓）；不是 → None"""
        try:
            if seq is None or not self._arb_on():
                return None
        except AttributeError:                  # 測試用的半成品 Capture（沒有 psu）
            return None
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        if x.get("tpl") != "SV4":
            return None
        try:
            from . import arbtpl as T
            idx, _c = self._arb_build(seq, x)
            lab = T.tid_cases("SV4", x["p"])[idx or 0]["label"]
        except Exception:  # noqa: BLE001
            return None
        if "第二張" in lab:
            return "rstn2"
        return "off" if lab.startswith("Power Off") else "on"

    def _strict(self):
        """0.141 Test ID 4／5（實機）：沒 armed 不跑 ARB、沒觸發不強制擷取、上電前 VBUS < 0.1 V；示範模式照舊"""
        try:
            return (bool(self._arb_on()) and self._real()
                    and ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") in STRICT_TIDS)
        except Exception:  # noqa: BLE001
            return False

    def _rev_sync(self):
        """0.130（12-15 使用者：「直接做」「6104 aux out to 8208 ext 明天 cable 加上」）：Test ID 11 輔 6104B 用 VIN ↓ 觸發
        → 背板 AUX OUT（Trigger Out）→ 主 8208HD EXT 觸發 → 兩台都在 OFF 那一刻、時間對齊（RSTn 有沒有掉看主波形）。
        0.137（12-16「一起改為實體線觸發」）：Test ID 12 brownout 也一樣（以前輔 VIN ↓、主 RSTn ↓ 各自觸發，兩台時間不對齊）。
        線沒接（主收不到）→ 第一次之後 _rev_off，主改回 RSTn ↓。示範模式（SimBus 沒有 EXT）不用"""
        if getattr(self, "_rev_off", False) or not self._rev_tid():
            return False
        ms = (getattr(self, "links", None) or {}).get("master")
        return ms is not None and not bool(getattr(getattr(ms, "dev", None), "sim", False))

    def _redo_miss(self, seq, e):
        """0.141（12-16「逾時沒觸發就判這輪缺資料並重跑」）：Test ID 4／5 實機、這次是「主機開機瞬間 DUT 上電」（ARB 跟著主機開機跑，
        迴圈裡不能直接重跑 ARB）→ 放開主機（開機）、同一次整個 case 重做（下一次關主機前會先等這次開機做完），最多 arb_retry 次；
        → True = 重做（呼叫端 continue、不加序號）；不是這種情況／重做次數用完 → False（照舊記缺資料、換下一個）"""
        if "缺資料" not in str(e) or not self._strict() or getattr(self, "_boot_edge_seq", None) != seq:
            return False
        red = getattr(self, "_miss_redo", None)
        if red is None:
            red = self._miss_redo = {}
        k = red.get(seq, 0)
        n = int(self.cfg.get("arb_retry", 2))
        if k >= n:
            return False
        red[seq] = k + 1
        self._host_on_release()
        self.log(f"↻ 第 {seq} 次：{e} → 主機開機瞬間上電的 case 整個重做（第 {k + 1}／{n} 次重做；先等主機開機做完再關機）")
        return True

    def _restore_master_trig(self):
        """0.141（12-16 實機：第二張把主觸發改成 RSTn ↓、Power Off 改成 EXT，跑完留在示波器上 → 下次開程式讀回 UI 變成 Falling）
        → 整輪結束把主觸發改回這輪設定（③ 的通道／準位／斜率）。這輪沒用到 Test ID 4 Power Off／第二張 → 不送"""
        if not getattr(self, "_sv4_trig_used", False):
            return
        ms = (getattr(self, "links", None) or {}).get("master")
        if ms is None:
            return
        self._case_seq = None
        try:
            self._apply_trig(ms)
            t = self.cfg.get("trig") or {}
            self.log(f"主觸發改回這輪設定：{str(t.get('src') or 'C8').split()[0]} {str(t.get('slope') or '').upper()} {t.get('level', '')} V")
        except Disconnected:
            pass
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 主觸發改回失敗：{type(e).__name__}: {e}")

    def _stack_texts(self, seq, ms, ss):
        """0.141（12-16 實機看圖：Test ID 4 Power Off 上下實圖右上還寫「觸發：主 C8 EITHER → Aux Out → 輔 EXT」、
        下面時基寫開跑時 UI 的 0.005／0.05 s/div）→ 這次實際的觸發與兩台時基：
        輔 VIN ↓ → AUX OUT → 主 EXT（Test ID 4 Power Off／11／12）、各自觸發、第二張主 RSTn ↓；時基讀兩台現在的 T/div、Delay"""
        c = self.cfg
        right, legend = c.get("trig_text", ""), c.get("legend", "")
        t = c.get("trig") or {}
        src = str(t.get("src") or "C8").split()[0]
        st = self._slave_self_trig()
        if st and getattr(self, "_rev_hit", False):
            right = f"觸發：輔 C{st[0]} VIN ↓ {st[1]:g} V → Aux Out → 主 EXT"
        elif st and getattr(self, "_slave_own", None):
            right = f"觸發：輔 C{st[0]} VIN ↓ {st[1]:g} V／主 {src} 各自觸發（時間不對齊）"
        elif self._sv4_kind(seq) == "rstn2":
            right = f"觸發：主 {src} ↓ {t.get('level', '')} V → Aux Out → 輔 EXT"
        try:
            tbm = (_tnum(ms.q("TIME_DIV?")), _tnum(ms.q("TRIG_DELAY?")))
            tbs = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
            sep = "　｜　主 "
            if tbm[0] and tbs[0] and sep in legend:
                legend = (legend.rsplit(sep, 1)[0] + f"{sep}{tbm[0]:g} s/div  Delay {tbm[1] or 0:g} s"
                          f"　輔 {tbs[0]:g} s/div  Delay {tbs[1] or 0:g} s")
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            pass
        return right, legend

    def _stack_title(self, ms, ss, s_ok):
        """0.138：上下實圖標題——兩台同一瞬間觸發、T/div／Delay 一樣才寫「時間格對齊」，否則寫哪裡不一樣（以前一律寫對齊）"""
        base = "上：輔 SLAVE　／　下：主 MASTER"
        if not s_ok:
            return base + "（輔沒觸發）"
        if getattr(self, "_unsync", False):
            return base + "（⚠ 兩台各自觸發，時間格沒對齊）"
        try:
            a = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
            b = (_tnum(ms.q("TIME_DIV?")), _tnum(ms.q("TRIG_DELAY?")))
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            return base
        if not a[0] or not b[0]:
            return base
        if _tb_same(a, b):
            return base + f"（時間格對齊：{a[0]:g} s/div、觸發點第 {5 + (a[1] or 0) / a[0]:g} 格）"
        return base + f"（⚠ 時基不同：輔 {a[0]:g} s/div、主 {b[0]:g} s/div，上下時間格沒對齊）"

    def _trip_labels(self, seq, waves, s_ok):
        """0.136（12-15 使用者：「實際波形 BUSPG／RSTn 可以 label vin 轉態觸發電壓嗎」）：
        BUSPG（輔）／RSTn（主）拉 low／拉 high 那一刻的 VIN（輔 VIN）→ 實圖 Label。
        轉態抓法同 Test ID 5（wavecheck.trips：> 1 V 算 H，維持夠久才算）；那一刻的 VIN：Test ID 5 階梯用 trips 的值（同報告），
        其他用轉態那一刻 ±5 µs 的中位數（wavecheck.level_at；斜坡、瞬間上下電 VIN 一直在變）。
        RSTn 在主、VIN 在輔：兩台各自觸發（時間不對齊）→ RSTn 不標。
        → {"labels": {model: {ch: [(文字, 位置 s)]}}, "vin_at": {"BUSPG": {...}, "RSTn": {...}}, "txt": [...]}；沒有 → None"""
        from . import wavecheck as WC
        if not s_ok:
            return None
        w = self._slave_named(waves, ("VIN", "BUSPG"))
        if "VIN" not in w:
            return None
        tv, vin = w["VIN"]
        try:
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") if self._arb_on() else None
        except Exception:  # noqa: BLE001
            tpl = None
        ms, ss = self.links["master"], self.links["slave"]
        srcs = []
        ch_p = next((c for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "BUSPG"), None)
        if ch_p is not None and (ss.model, ch_p) in waves:
            srcs.append(("BUSPG", ss.model, ch_p))
        ch_r = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        if ch_r is not None and (ms.model, ch_r) in waves and not getattr(self, "_unsync", False):
            srcs.append(("RSTn", ms.model, ch_r))
        labels, vin_at, txt = {}, {}, []
        io = self._rstn_io() if any(x[0] == "RSTn" for x in srcs) else None
        for nm, model, ch in srcs:
            t, y = waves[(model, ch)]
            try:
                r = (WC.trips(t, y, tv, vin, high_v=io["vih"], low_v=io["vil"]) if nm == "RSTn"   # 0.140 RSTn：VIH／VIL
                     else WC.trips(t, y, tv, vin))
            except Exception:  # noqa: BLE001
                r = None
            if not r:
                continue
            got = {}
            for k, arrow, a_txt in (("fall", "v", "↓"), ("rise", "^", "↑")):
                if r.get(f"{k}_ms") is None:
                    continue
                tx = r[f"{k}_ms"] / 1e3
                v = r.get(f"{k}_v") if tpl == "SV5" else WC.level_at(tv, vin, tx)
                if v is None:
                    v = r.get(f"{k}_v")
                if v is None:
                    continue
                got[f"{k}_ms"], got[f"{k}_v"] = r[f"{k}_ms"], v
                labels.setdefault(model, {}).setdefault(ch, []).append((f"{nm} {arrow} VIN {v:.2f}V", tx))
                txt.append(f"{nm} {a_txt} VIN {v:.3f} V（{r[f'{k}_ms']:+.3f} ms）")
            if got:
                vin_at[nm] = got
        if not labels:
            return None
        return {"labels": labels, "vin_at": vin_at, "txt": txt}

    def _trip_labels_write(self, seq, tl):
        """截實圖前把 BUSPG／RSTn 轉態 VIN 寫成 Label（All in Test u2core.scopelabel.write_labels：
        VBS LabelsText＝"a,b"／LabelsPosition＝"t1,t2"（秒，相對觸發）／ViewLabels，同時間太近自動往右錯開）"""
        from u2core import scopelabel as SL
        ok = []
        for ln in self.links.values():
            by_ch = tl["labels"].get(ln.model)
            if not by_ch:
                continue
            names = {int(c): nm for c, nm in (self.cfg.get("chans") or {}).get(ln.model, [])}
            try:
                win = 10.0 * (_num(ln.q("TIME_DIV?")) or 0.0) or None
                ln.call(lambda d, by_ch=by_ch, names=names, win=win: SL.write_labels(
                    d.w, by_ch, names={c: names.get(c, "") for c in by_ch}, window=win))
                ok.append(ln.model)
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 {ln.model} 實圖 Label（轉態 VIN）寫入失敗，實圖照存：{type(e).__name__}: {e}")
        if ok:
            self.log(f"第 {seq} 次 實圖 Label（轉態那一刻的 VIN）：" + "、".join(tl["txt"]))

    def _trip_labels_restore(self, tl):
        """截完圖 → 那幾個通道的 Label 改回通道名稱、位置重新錯開（同每次 arm 前 _label_spread）"""
        from . import busname as BN
        for ln in self.links.values():
            by_ch = tl["labels"].get(ln.model)
            if not by_ch:
                continue
            names = {int(c): nm for c, nm in (self.cfg.get("chans") or {}).get(ln.model, [])}
            try:
                for ch in by_ch:
                    for c in BN.label_cmds(ch, names.get(int(ch), f"C{ch}")):
                        ln.w(c)
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass
        try:
            self._label_spread()
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            pass

    PG_RST_TIDS = ("SV3", "SV4", "SV5", "SV10")

    def _pg_rst(self, seq, waves, s_ok):
        """0.134（12-15 使用者：「Margin/sequence rail/ramp 要多 BUSPG L to H - RSTn L to H 時間 delta」「Reset 測試也要」）：
        Test ID 3／4／5／10：輔 BUSPG 第一次 L→H 到主 RSTn 第一次 L→H 的時間差；
        兩台要同步觸發（輔沒觸發／各自觸發 → 不算）"""
        from . import wavecheck as WC
        try:
            tpl = str(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") or "") if self._arb_on() else ""
        except Exception:  # noqa: BLE001
            tpl = ""
        if tpl not in self.PG_RST_TIDS or not s_ok or getattr(self, "_unsync", False):
            return None
        ms, ss = self.links["master"], self.links["slave"]
        ch_r = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        ch_p = next((c for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "BUSPG"), None)
        wr = waves.get((ms.model, ch_r)) if ch_r is not None else None
        wp = waves.get((ss.model, ch_p)) if ch_p is not None else None
        if wr is None or wp is None:
            return None
        io = self._rstn_io()
        try:
            r = WC.pg_rst_dt(wp[0], wp[1], wr[0], wr[1], rst_vih=io["vih"], rst_vil=io["vil"])
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 BUSPG ↑ → RSTn ↑ 計算失敗：{type(e).__name__}: {e}")
            return None
        if not r:
            return None
        f = lambda v: "—" if v is None else f"{v:.3f} ms"  # noqa: E731
        self.log(f"第 {seq} 次 BUSPG L→H → RSTn L→H：Δt " + ("—（畫面內沒有兩個都拉高）" if r["dt_ms"] is None else f"{r['dt_ms']:+.3f} ms")
                 + f"（BUSPG ↑ {f(r['buspg_ms'])}、RSTn ↑ {f(r['rstn_ms'])}，相對觸發；BUSPG > 1 V 算 H、"
                   f"RSTn 過 VIH {io['vih']:.2f} V 算 H）")
        return r

    def _rstn_dropped(self, waves):
        """0.130 主 EXT 觸發（OFF 那一刻）：觸發後 RSTn 有沒有掉下去（= DUT reset）；看不出來 → None。
        0.140（12-16「測試RSTn 時,VIH/VIL 也要報告說明」）：照 VIH／VIL 判（原本：掉到觸發前的 50 % 以下）——
        觸發前要 ≥ VIH（本來是 H）；觸發後最低 < VIL = reset（True）、一直 ≥ VIH = 沒掉（False）、
        掉到 VIL～VIH 之間 = 不確定（None；self._rstn_mid_v 記最低值，log 寫出來）"""
        import numpy as np
        self._rstn_mid_v = None
        ms = self.links["master"]
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        w = waves.get((ms.model, ch)) if ch is not None else None
        if w is None:
            return None
        t, y = np.asarray(w[0], float), np.asarray(w[1], float)
        if y.size >= 5:
            y = np.convolve(y, np.ones(5) / 5.0, mode="same")
        pre, post = y[t < 0], y[t >= 0]
        if pre.size < 3 or post.size < 3:
            return None
        io = self._rstn_io()
        if float(np.median(pre)) < io["vih"]:
            return None
        mn = float(np.min(post[2:-2] if post.size > 8 else post))
        if mn < io["vil"]:
            return True
        if mn >= io["vih"]:
            return False
        self._rstn_mid_v = round(mn, 3)
        return None

    def _rstn_io(self):
        """0.140：這輪 DUT（ARB 參數 VIN 標稱 → PJ2／EQ1）的 RSTn VIH／VIL 與設計對照（designref.rstn_io）；整輪快取。
        讀不到 DUT → 上拉 1.8 V、工具預設 JESD8-7"""
        from . import designref as DR
        try:
            x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0] or {}
            vn = float(str((x.get("p") or {}).get("vin") or 0).split("/")[0])
        except (TypeError, ValueError, AttributeError):
            vn = 0.0
        dut = DR.dc_dut(vn) if vn > 0 else None
        c = getattr(self, "_rstn_io_c", None)
        if c and c[0] == dut:
            return c[1]
        try:
            io = DR.rstn_io(dut)
        except Exception:  # noqa: BLE001
            io = {"dut": dut, "vdd": 1.8, "vih": round(DR.RSTN_VIH_K * 1.8, 3), "vil": round(DR.RSTN_VIL_K * 1.8, 3),
                  "vih_src": DR.RSTN_STD}
        self._rstn_io_c = (dut, io)
        return io

    def _rstn_check(self, seq, waves, s_ok, trips=None):
        """0.140（12-16 使用者：「測試RSTn 時,VIH/VIL 也要報告說明」「VBUS-RSTn release/reset delay time 如果有也要量測並記錄」
        「PJ2/EQ1 各自對比designspec」「有關 RSTn 新數據都要加入 Test ID 5 報告內」）：每一次擷取的主 RSTn ——
          · H／L 準位對 VIH／VIL（PJ2 L 另比 RT5147 VOL max）；拉 low（低於 VIL）／拉 high（高於 VIH）時間、rise／fall time
          · PJ2 release：CORE POK（CORE 到 90 %）→ RSTn ↑（設計 RT5147 nRESET Tdelay 8 ms；主一台，不用跟輔對齊）
          · VBUS → RSTn：release delay = VBUS 過拉 high 門檻 typ → RSTn ↑、reset delay = VBUS 過拉 low 門檻 typ → RSTn ↓
            （EQ1 R3150 ±VDET、PJ2 RT5147 SYSMON／AVIN UVLO；RSTn 邊 50 % 為終點，同 R3150 tdelay／treset 定義）；
            VBUS 在輔、RSTn 在主 → 兩台要同步觸發才量（輔沒觸發／各自觸發 → 不量，sync = False）；
            Test ID 5 直接用 _trip_volts 量好的（同一個 RSTn 邊、同一組數字）
        → dict（info.json "rstn"）；沒有 RSTn 波形 → None"""
        import numpy as np
        from . import wavecheck as WC
        ms = self.links["master"]
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        w = waves.get((ms.model, ch)) if ch is not None else None
        if w is None:
            return None
        io = self._rstn_io()
        vih, vil = io["vih"], io["vil"]
        try:
            lv = WC.rstn_levels(w[0], w[1], vih, vil) or {}
            tr = WC.rstn_trans(w[0], w[1], vih, vil) or {}
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 RSTn VIH／VIL 分析失敗：{type(e).__name__}: {e}")
            return None
        out = {"dut": io.get("dut"), "vdd": io["vdd"], "vih": vih, "vil": vil}
        out.update({k: v for k, v in lv.items() if v is not None})
        if io.get("vol_max") is not None and out.get("l_v") is not None:
            out["vol_max"], out["vol_ok"] = io["vol_max"], bool(out["l_v"] <= io["vol_max"])
        for k in ("fall", "rise"):
            for kk in (f"{k}_ms", f"{k}_edge"):
                if tr.get(kk) is not None:
                    out[kk] = tr[kk]
        mid = {k: (tr.get(f"{k}_mid") if tr.get(f"{k}_mid") is not None else
                   (tr[f"{k}_ms"] / 1e3 if tr.get(f"{k}_ms") is not None else None)) for k in ("fall", "rise")}
        if io.get("rel_from") == "CORE" and mid["rise"] is not None:          # PJ2：CORE POK → RSTn ↑（同一台）
            chc = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "CORE"), None)
            wc = waves.get((ms.model, chc)) if chc is not None else None
            if wc is not None:
                tc_, yc = np.asarray(wc[0], float), np.asarray(wc[1], float)
                a, b = int(np.searchsorted(tc_, mid["rise"] - 1e-3)), int(np.searchsorted(tc_, mid["rise"]))
                if b - a >= 3:
                    lvl = float(np.median(yc[a:b]))                       # RSTn ↑ 前 1 ms 的 CORE（已經穩了）
                    if lvl > 0.2:
                        tpok = WC.last_cross_up(tc_, yc, float(io.get("pok_frac") or 0.9) * lvl, mid["rise"])
                        if tpok is not None and tpok < mid["rise"]:
                            out["pok_rst_ms"] = round((mid["rise"] - tpok) * 1e3, 4)
        sync = bool(s_ok) and not getattr(self, "_unsync", False)
        out["sync"] = sync
        sp = io.get("sp") or {}
        rs_t = (trips or {}).get("RSTn") or {}
        if sync and sp.get("rst_rise") and sp.get("rst_fall"):
            if any(rs_t.get(k) is not None for k in ("rise_vbus", "fall_vbus", "rise_delay_ms", "fall_delay_ms")):
                for kk in ("rise_vbus", "fall_vbus", "rise_delay_ms", "fall_delay_ms", "rise_step_ms", "rise_step_v"):
                    if rs_t.get(kk) is not None:
                        out[kk] = rs_t[kk]                                # Test ID 5：_trip_volts 量好的
            else:
                wb = self._slave_named(waves, ("VBUS",)).get("VBUS")
                if wb is not None:
                    tb, vb = wb
                    for k in ("rise", "fall"):
                        if mid[k] is None:
                            continue
                        x = WC.level_at(tb, vb, mid[k])
                        if x is not None:
                            out[f"{k}_vbus"] = x
                        dly = WC.rst_delay(tb, vb, sp[f"rst_{k}"][1], mid[k], k)
                        if dly is not None:
                            out[f"{k}_delay_ms"] = round(dly * 1e3, 4)
            out["rise_level"], out["fall_level"] = sp["rst_rise"][1], sp["rst_fall"][1]
        from . import designref as DR
        self.log(f"第 {seq} 次 " + DR.rstn_log_txt(out, io))
        return out

    def _ramp_t1(self, seq):
        """Test ID 3（12-09 起含 Test ID 4 Power sequence）這次 case 的 t1（秒）；不是 Ramp → None"""
        import re
        from . import arbtpl as T
        x = (self.cfg.get("arb") or {}).get("chans", [{}])[0]
        if x.get("tpl") not in T.RAMP_TIDS:
            return None
        try:
            idx, _c = self._arb_build(seq, x)
            lab = T.tid_cases(x["tpl"], x["p"])[idx or 0]["label"]
            m = re.search(r"t1\s*([\d.]+)\s*ms", lab)
            return float(m.group(1)) / 1000.0 if m else None
        except Exception:  # noqa: BLE001
            return None

    def _tid11_t(self, seq):
        """Test ID 11 這次 case 的 OFF t（秒；0.128 起 pattern = VIN → OFF t → 回到 VIN）；不是 Test ID 11 → None"""
        import re
        from . import arbtpl as T
        x = (self.cfg.get("arb") or {}).get("chans", [{}])[0]
        if x.get("tpl") != "SV11":
            return None
        try:
            idx, _c = self._arb_build(seq, x)
            lab = T.tid_cases(x["tpl"], x["p"])[idx or 0]["label"]
            m = re.search(r"t\s*([\d.]+)\s*ms", lab)
            return float(m.group(1)) / 1000.0 if m else None
        except Exception:  # noqa: BLE001
            return None

    def _rstn2_tdiv(self):
        """第二張 RSTn ↓ 的時基（s/div；Test ID 4 參數「第二張 RSTn ↓ 時基」ms/div，預設 2）"""
        from . import arbtpl as T
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        return (T.rstn2_ms(x.get("p")) or 2.0) / 1e3

    def _sr_txt(self, ln):
        """取樣率讀回（VBS Horizontal.SamplingRate）→ 「；取樣率 x MS/s」，< 1 MS/s 加 ⚠（12-16：至少 1 MS/s）；讀不到 → 空字串"""
        try:
            from . import settings as ST
            sr = _tnum(ST._vbs(ln.q("VBS? 'return=app.Acquisition.Horizontal.SamplingRate'")))
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            return ""
        if not sr or sr < 1.0:                                     # 示範模式讀回不是 Sa/s
            return ""
        return f"；取樣率 {sr / 1e6:.3g} MS/s" + ("（⚠ < 1 MS/s，記憶體點數要加大）" if sr < 1e6 else "")

    def _vbus_ch(self):
        ss = self.links["slave"]
        return next((int(c) for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "VBUS"), None)

    def _vbus_now(self):
        """輔 VBUS 現在的電壓（同 _trig_level_now：SINGLE → FRTR 擷取一筆 → 等完 → Cn:PAVA? MEAN；只讀電壓、不存波形）。
        arm 前才呼叫（arm_single 會 STOP、清 INR 再 arm）；沒有 VBUS 通道／示範模式／讀不到 → None"""
        import re
        ss = self.links["slave"]
        ch = self._vbus_ch()
        if ch is None or bool(getattr(getattr(ss, "dev", None), "sim", False)):
            return None
        td = _tnum(ss.q("TIME_DIV?")) or 0.01
        ss.w("TRIG_MODE SINGLE")
        ss.w("FRTR")
        wait_idle(ss, min(max(2.0, 11.0 * float(td)), 30.0))
        r = str(ss.q(f"C{ch}:PAVA? MEAN"))
        m = re.search(r"MEAN,\s*([-+0-9.Ee]+)", r)
        if not m or "UNDEF" in r.upper():
            return None
        v = float(m.group(1))
        return None if abs(v) > 1e3 else v

    def _wait_vbus_low(self, seq):
        """0.141 Test ID 4／5（12-16「下電後讀 VBUS，降到 0.1 V 以下才進下一輪上電，不要只等固定時間」）：
        DUT 這時沒電、這次 ARB 會上電 → 每 0.5 s 讀輔 VBUS，< 0.1 V 才往下；最多 60 s，超過 log ⚠ 照跑（主機開著可能回灌約 0.9 V）"""
        t0, v = time.monotonic(), None
        if self._vbus_ch() is None:
            if not getattr(self, "_vbus_warned", False):
                self._vbus_warned = True
                self.log("⚠ ③ 輔通道沒有 VBUS → 上電前不等 VBUS 放電（只照 off_s 停）")
            return
        hist = []
        try:
            while not self.stop_evt.is_set():
                v = self._vbus_now()
                if v is None:
                    return
                now = time.monotonic()
                hist = [(t_, v_) for t_, v_ in hist if now - t_ <= VBUS_FLAT_S] + [(now, v)]
                vs = [v_ for _t, v_ in hist]
                if (v < VBUS_ZERO_V and now - hist[0][0] >= VBUS_FLAT_S - 0.6 and len(hist) >= 4
                        and max(vs) - min(vs) < VBUS_FLAT_DV and v >= VBUS_LOW_V):
                    # 12-16 實機：主機開著（下電 case 之後）VBUS 停在 0.103 V 不再降（主機 pull-up 回灌），等滿 60 s 也一樣
                    self.log(f"⚠ 第 {seq} 次：VBUS 停在 {v:.3f} V 不再降（{VBUS_FLAT_S:g} s 內變化 < {VBUS_FLAT_DV * 1e3:g} mV；"
                             f"主機開著時 pull-up 回灌，PLP 已放完）→ 不再等（共 {now - t0:.1f} s）")
                    return
                if v < VBUS_LOW_V:
                    self.log(f"⏬ 第 {seq} 次：上電前 VBUS {v:.3f} V < {VBUS_LOW_V:g} V（等 {time.monotonic() - t0:.1f} s）")
                    return
                if time.monotonic() - t0 >= VBUS_WAIT_S:
                    self.log(f"⚠ 第 {seq} 次：等 {VBUS_WAIT_S:g} s VBUS 還有 {v:.3f} V（≥ {VBUS_LOW_V:g} V）→ 照跑"
                             "（主機開著時 VBUS 可能被回灌約 0.9 V）")
                    return
                self.stop_evt.wait(0.5)
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次：讀 VBUS 失敗（{type(e).__name__}: {e}）→ 不等")

    def _power_on_first(self, seq):
        """0.141 Test ID 4／5：這次 ARB 從 VIN 開始往下（Power Off、第二張、Falling、半掉電），但 N6705 輸出現在是 0 V
        （上一個 case 停在 0 V、ARB 沒觸發重跑、只勾下電 case）→ 等 VBUS < 0.1 V → 先上電到 VIN、停 ON_HOLD_S
        （DUT 開機、PLP 充飽、RSTn 放開）→ 才 arm、ARB 下電。以前直接跑 ARB：0 V 跳到 VIN 停 2 ms 就往下，DUT 根本沒開機"""
        from . import n6705 as N
        for x in self.cfg["arb"]["chans"]:
            ch = int(x["ch"])
            _i, cfg = self._arb_build(seq, x)
            v0, _v1, top = _arb_levels(cfg)
            if top <= 0 or v0 <= LOW_FRAC * top:
                continue                                  # 這次 ARB 從 0 V 開始（上電 case）
            try:
                v_now = self.psu.call(lambda d, ch=ch: N.meas_vi(d, ch))[0]
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                v_now = self._arb_end.get(ch)
            if v_now is None or v_now > LOW_FRAC * top:
                continue                                  # 已經在 VIN（上一個上電 case 停在 VIN）／讀不到
            self._wait_vbus_low(seq)
            rb = self.psu.call(lambda d, ch=ch, v=v0: N.set_dc(d, ch, v, output=True))
            self._arb_end[ch] = v0
            self._arb_off_t.pop(ch, None)
            self.log(f"⏫ 第 {seq} 次：這次 ARB 從 {v0:g} V 往下，但 CH{ch} 現在 {v_now:.3f} V（DUT 沒電）→ 先上電 {v0:g} V"
                     + (f"（讀回 {rb:.3f} V）" if rb is not None else "") + f"、停 {ON_HOLD_S:g} s（DUT 開機、PLP 充飽）→ 再 arm、ARB 下電")
            if self.stop_evt.wait(ON_HOLD_S):
                raise Stopped()

    def _case_timebase(self, seq):
        """12-07 使用者：「Ramp up ＋ 8 CH on waveform；Ramp down ＋ 8 CH off waveform」→ 每個 case arm 前：
          · Test ID 3：輔（VIN）時基包住整段 ramp（t1 最長 5 s；輔 T/div 不小於使用者設的）——Ramp up 觸發點放右邊
            （第 8.5 格，前面看得到整段上升）、Ramp down 放左邊（第 1.5 格，後面看得到整段下降）；
            0.138 起主（8 CH）也跟輔一樣（_master_follow_slave：上下實圖時間格對齊），整輪跑完改回使用者時基
          · 所有 Test ID：P Mean 的量測範圍依這次是上電還是下電（上電 = 觸發後、下電 = 觸發前），兩台都改
        跑完整輪後 _restore_timebase 把輔時基改回使用者設的"""
        from . import pmeas as PM
        down = self._case_powers_off(seq)
        ss = self.links["slave"]
        t1 = self._ramp_t1(seq)
        t_off = self._tid11_t(seq)
        sv4 = self._sv4_kind(seq)
        if sv4 == "off" and not self._sv4_vin(seq):
            sv4 = None                       # 示範模式：Power Off 照舊 Ramp 時基
        if sv4 in ("off", "rstn2"):          # 0.141 Test ID 4 下電：50 ms/div、觸發點 15 %；第二張 RSTn ↓ x ms/div、觸發點 50 %
            t1 = None                        # 不用 Ramp 的時基
            try:
                if getattr(self, "_slave_tb0", None) is None:
                    self._slave_tb0 = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
                td0, dl0 = self._slave_tb0[0] or 0.0, self._slave_tb0[1] or 0.0
                td, dl = SV4_OFF_TB if sv4 == "off" else (self._rstn2_tdiv(), 0.0)
                if (td, dl) != getattr(self, "_slave_tb_cur", (td0, dl0)):
                    _tb_pending_save(ss.model, td0, dl0)
                    ss.w(f"TIME_DIV {td:g}")
                    ss.w(f"TRIG_DELAY {dl:g}")
                    self._slave_tb_cur = (td, dl)
                self.log(f"第 {seq} 次 Test ID 4 " + ("Power Off：輔 VIN ↓ 觸發" if sv4 == "off" else "第二張：主 RSTn ↓ 觸發")
                         + f"，{td * 1e3:g} ms/div、觸發點第 {5 + dl / td:g} 格（主時基跟著輔）" + self._sr_txt(ss))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次輔時基設定失敗：{type(e).__name__}: {e}")
        if self._half_case(seq):             # 0.116 Test ID 5 半掉電：整段階梯（往下＋底部停 1 s＋往上）都在輔畫面
            try:
                if getattr(self, "_slave_tb0", None) is None:
                    self._slave_tb0 = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
                td0, dl0 = self._slave_tb0[0] or 0.0, self._slave_tb0[1] or 0.0
                td, dl = TID5_HALF_TB
                if (td, dl) != getattr(self, "_slave_tb_cur", (td0, dl0)):
                    _tb_pending_save(ss.model, td0, dl0)
                    ss.w(f"TIME_DIV {td:g}")
                    ss.w(f"TRIG_DELAY {dl:g}")
                    self._slave_tb_cur = (td, dl)
                    self.log(f"第 {seq} 次 Test ID 5 半掉電：輔 {td:g} s/div、觸發點（{'輔 VIN ↓ 3.0 V' if self._sv5_half_vin(seq) else 'RSTn ↓'}）第 {5 + dl / td:g} 格"
                             "（整段往下／底部／往上的階梯都在畫面；主時基跟著輔，上下實圖時間格對齊）")
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次輔時基設定失敗：{type(e).__name__}: {e}")
        elif (getattr(self, "_slave_tb_cur", None) is not None and getattr(self, "_slave_tb0", None) is not None
              and t_off is None and t1 is None and self._arb_on()
              and ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") == "SV5"):
            try:                                  # 半掉電 case 跑完、下一個 Test ID 5 case → 改回使用者時基
                td0, dl0 = self._slave_tb0
                if td0:
                    ss.w(f"TIME_DIV {td0:g}")
                    ss.w(f"TRIG_DELAY {dl0 or 0:g}")
                    self._slave_tb_cur = (td0, dl0 or 0.0)
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass
        if t_off is not None:                # 0.128：Test ID 11 觸發在 OFF 那一刻（輔 VIN ↓）→ 觸發後包住 OFF t ＋ 回到 VIN
            try:
                if getattr(self, "_slave_tb0", None) is None:
                    self._slave_tb0 = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
                td0, dl0 = self._slave_tb0[0] or 0.0, self._slave_tb0[1] or 0.0
                td, dl = tid11_timebase(t_off, td0)
                if (td, dl) != getattr(self, "_slave_tb_cur", (td0, dl0)):
                    _tb_pending_save(ss.model, td0, dl0)
                    ss.w(f"TIME_DIV {td:g}")
                    ss.w(f"TRIG_DELAY {dl:g}")
                    self._slave_tb_cur = (td, dl)
                    self.log(f"第 {seq} 次 Test ID 11 OFF t {t_off * 1e3:g} ms：輔 {td:g} s/div、觸發點（VIN ↓）第 {5 + dl / td:g} 格"
                             f"（觸發後包住 OFF {t_off * 1e3:g} ms ＋ 回到 VIN 之後）")
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次輔時基設定失敗：{type(e).__name__}: {e}")
        if t1 is not None:
            try:
                if getattr(self, "_slave_tb0", None) is None:
                    self._slave_tb0 = (_tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?")))
                td0, dl0 = self._slave_tb0[0] or 0.0, self._slave_tb0[1] or 0.0
                vin_dn = down and self._sv3_down_vin(seq)    # 0.145：Test ID 3 Ramp down 輔 VIN ↓ 觸發
                if vin_dn:
                    td, dl = ramp_down_vin_timebase(t1, SV4_OFF_FRAC, td0, dl0, getattr(self, "_plp_hold", PLP_HOLD_GUESS_S),
                                                    getattr(self, "_vbus_dis", VBUS_DIS_GUESS_S))
                else:
                    td, dl = ramp_timebase(t1, down, td0, dl0, getattr(self, "_plp_hold", PLP_HOLD_GUESS_S),
                                           getattr(self, "_vbus_dis", VBUS_DIS_GUESS_S) if down else None)
                if (td, dl) != getattr(self, "_slave_tb_cur", (td0, dl0)):
                    _tb_pending_save(ss.model, td0, dl0)              # 12-08：程式中途被關也還原得回來
                    ss.w(f"TIME_DIV {td:g}")
                    ss.w(f"TRIG_DELAY {dl:g}")
                    self._slave_tb_cur = (td, dl)
                if vin_dn:
                    hold = getattr(self, "_plp_hold", PLP_HOLD_GUESS_S)
                    self.log(f"第 {seq} 次 Ramp t1 {t1 * 1e3:g} ms down：輔 VIN ↓ {SV4_OFF_FRAC * 100:.0f} % 觸發 → AUX OUT → 主 EXT，"
                             f"輔 {td:g} s/div、觸發點第 {5 + dl / td:g} 格（觸發前 VIN 穩態＋ramp 開始；觸發後剩下的 ramp、"
                             f"PLP 撐住 RSTn 約 {hold * 1e3:.0f} ms、RSTn ↓ 後 VBUS 放電約 "
                             f"{getattr(self, '_vbus_dis', VBUS_DIS_GUESS_S):.2g} s）")
                elif td != td0:
                    hold = getattr(self, "_plp_hold", PLP_HOLD_GUESS_S)
                    self.log(f"第 {seq} 次 Ramp t1 {t1 * 1e3:g} ms {'down' if down else 'up'}：輔 {td:g} s/div、"
                             f"觸發點第 {5 + dl / td:g} 格（整段 VIN ramp 在畫面內"
                             + (f"；含 PLP 撐住 RSTn 約 {hold * 1e3:.0f} ms、觸發後 VBUS 放電到 0 V 約 "
                                f"{getattr(self, '_vbus_dis', VBUS_DIS_GUESS_S):.2g} s" if down else "") + "）")
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次輔時基設定失敗：{type(e).__name__}: {e}")
        self._master_follow_slave(seq)       # 0.138：主時基跟輔一樣 → 上下實圖時間格對齊（要在 Mean Gate 之前）
        slope = "NEG" if down or t_off is not None else "POS"   # 0.128 Test ID 11：Mean 取 OFF 前（DUT 供電電壓）
        tb = getattr(self, "_slave_tb_cur", None)
        key = (slope, tb, round(getattr(self, "_plp_hold", 0.0), 3) if down and t1 is not None else None,
               getattr(self, "_master_tb_cur", None))
        if key == getattr(self, "_gate_key", ("POS", None, None, None)):    # 跟上一次（或開跑時設的上電 Gate）一樣 → 不重送
            return
        self._gate_key = key
        lead = 0.0
        if down and t1 is not None:      # 12-08：Ramp down 輔的 VIN 在觸發前 t1 ＋ PLP 撐住時間就開始掉 → Mean 要在那之前
            lead = 1.15 * (t1 + getattr(self, "_plp_hold", PLP_HOLD_GUESS_S))
            if self._sv3_down_vin(seq):  # 0.145：輔 VIN ↓ 觸發 → VIN 在觸發前 (1 − frac)·t1 才開始掉
                lead = 1.15 * (1.0 - SV4_OFF_FRAC) * t1
        for ln in self.links.values():
            slots = (getattr(self, "_pm_slots", {}) or {}).get(ln.model) or []
            if not slots:
                continue
            try:
                gate = PM.mean_gate(_tnum(ln.q("TIME_DIV?")), _tnum(ln.q("TRIG_DELAY?")), slope,
                                    lead_s=lead if ln is ss else 0.0)
                PM.apply_gate(slots, gate)
                for i, sl in enumerate(slots, 1):
                    if sl.get("param") == "MEAN" and sl.get("where", "scope") == "scope" and sl.get("p"):
                        g0, g1 = sl.get("gate") or (0.0, 10.0)
                        ln.w(f"VBS 'app.Measure.P{sl['p']}.GateStart = {g0:.4g}'")
                        ln.w(f"VBS 'app.Measure.P{sl['p']}.GateStop = {g1:.4g}'")
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass

    def _slave_self_trig(self):
        """0.116（12-10 使用者：DUT 沒 reset 的 brownout，主 RSTn 不會觸發 → 選「不加線，各自觸發」）：
        Test ID 12 → (輔 VIN 通道, 準位)；0.128 Test ID 11（觸發在 OFF 那一刻）也是；其他 → None"""
        if not self._arb_on():
            return None
        try:
            x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        except Exception:  # noqa: BLE001
            return None
        sv4 = self._sv4_vin() or self._sv5_half_vin() or self._sv3_down_vin()   # 0.145：Test ID 3 Ramp down 也是 3.0 V
        if x.get("tpl") not in ("SV11", "SV12") and not sv4:
            return None
        ss = self.links["slave"]
        ch = next((int(c) for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "VIN"), 1)
        try:
            vin = float((x.get("p") or {}).get("vin") or 0) or 3.3
        except (TypeError, ValueError):
            vin = 3.3
        return ch, round((SV4_OFF_FRAC if sv4 else SLAVE_TRIG_FRAC) * vin, 3)

    def _apply_slave_trig(self, ss):
        """每次 arm 前：Test ID 12 → 輔改 C<VIN> 下降觸發；不是 → 之前改過就改回 EX10（主觸發同步）"""
        st = self._slave_self_trig()
        sim = bool(getattr(getattr(ss, "dev", None), "sim", False))
        if st:
            ch, lv = st
            if not sim:
                from . import settings as ST
                for cmd in ST.trigger_cmds(ch, lv, "NEG"):
                    ss.w(cmd)
                if self._rev_sync() and not getattr(self, "_rev_aux", False):
                    for cmd in ("AUXILIARY_OUTPUT TRIGGER_OUT", f"VBS '{ST.AUX_VBS} = \"TriggerOut\"'"):
                        try:
                            ss.w(cmd)
                        except Disconnected:
                            raise
                        except Exception:  # noqa: BLE001
                            pass
                    self._rev_aux = True
                    try:
                        ok = "TRIG" in ST._vbs(ss.q(f"VBS? 'return={ST.AUX_VBS}'")).upper()
                    except Disconnected:
                        raise
                    except Exception:  # noqa: BLE001
                        ok = False
                    tid_ = str(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") or "")[2:]
                    self.log(f"Test ID {tid_}：輔 6104B AUX OUT 設成 Trigger Out" + ("" if ok else "（⚠ 讀回不是 Trigger Out）")
                             + " → 主 8208HD 改 EXT 觸發：要接 6104B 背板 AUX OUT ──BNC── 8208HD EXT，兩台都在 VIN 掉下去那一刻觸發、"
                             + ("時間對齊（沒接 → ARB 重跑，還是沒有判缺資料，不強制擷取）" if self._strict()
                                else "時間對齊（沒接 → 第一個 case 主強制擷取，之後主改回 RSTn ↓）"))
            if getattr(self, "_slave_own", None) != st and self._rev_sync() and not sim:
                tid_ = str(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") or "")[2:]
                self.log(f"Test ID {tid_}：輔 {ss.model} 用 C{ch} VIN 下降 {lv:g} V 觸發（VIN 掉下去那一刻）→ AUX OUT → 主 EXT 一起觸發")
            elif getattr(self, "_slave_own", None) != st:
                tid = str(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") or "")[2:]
                self.log(f"Test ID {tid}：輔 {ss.model} 改用 C{ch} VIN 下降 {lv:g} V 自己觸發（DUT 沒 reset 也抓得到 VIN 掉下去）；"
                         "主照舊 RSTn ↓（有觸發 = DUT reset），兩台時間不對齊")
            self._slave_own = st
            # 0.116：狀態也記在連線物件上（連線跨 run 保留）→ 排程下一個 Test ID（例 Rail Sequence）開新 Capture 時，
            # 上一輪改回 EX10 失敗也看得到、先改回，跨台 Δt 才對得上
            try:
                ss.own_trig = st
            except AttributeError:
                pass
        elif getattr(self, "_slave_own", None) or getattr(ss, "own_trig", None):
            self._restore_slave_sync(ss)

    def _restore_slave_sync(self, ss=None):
        """輔觸發改回 EX10（主 AUX OUT → 輔 EXT 同步）；這個 Capture 或之前的 run 改過（連線物件 own_trig）才做"""
        ss = ss or self.links.get("slave")
        if not (getattr(self, "_slave_own", None) or getattr(ss, "own_trig", None)):
            return
        self._slave_own = None

        def done():
            try:
                ss.own_trig = None
            except AttributeError:
                pass
        try:
            if getattr(getattr(ss, "dev", None), "sim", False):
                done()
                return
            from . import settings as ST
            bad = ST.apply_sync(ss.w, ss.q, "slave")
            if not bad:
                done()
            self.log(f"輔 {ss.model} 觸發改回 EX10（主觸發同步）" + (f"：⚠ {'；'.join(bad)}" if bad else ""))
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 輔觸發改回 EX10 失敗：{type(e).__name__}: {e}（下一個 Test ID 擷取前會再改一次；重新連線也會設回）")

    def _master_follow_slave(self, seq):
        """0.138（12-16 使用者：「確認上下疊圖時 輔波形要在主波形前 這樣時序才一致，不是只有記錄」）：
        上下實圖（輔上主下）要時間格對齊——同一條直線 = 同一時間，輔的 VIN／VBUS／BUSPG 才會畫在主的 rail／RSTn 前面。
        以前程式只改輔時基（Test ID 3 Ramp、5 半掉電、10／12 標準時基、11 OFF t），主照使用者時基 → 兩張圖刻度、觸發點都不一樣，
        上下對看時序是錯的，只有 log／報告數字對。→ 每個 case arm 前主時基一律設成跟輔一樣（T/div、Delay），兩台本來就同一瞬間觸發
        （主 RSTn → AUX OUT → 輔 EXT；Test ID 11／12 輔 → AUX OUT → 主 EXT）。主原本的記下來（_master_tb0＋pending 檔），
        整輪跑完 _restore_master_tb 改回。輔自己觸發、主沒跟著（Test ID 11／12 線沒接）→ 兩台時間本來就對不齊 → 主改回原本的"""
        try:
            if not self._arb_on():
                return
        except AttributeError:                  # 測試用的半成品 Capture（沒有 psu）
            return
        ms, ss = self.links["master"], self.links["slave"]
        try:
            if self._slave_self_trig() and not self._rev_sync():
                if getattr(self, "_master_tb0", None) is not None:
                    self._restore_master_tb()
                return
            td, dl = _tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?"))
            if not td:
                return
            tb = (float(td), float(dl or 0.0))
            if getattr(self, "_master_tb0", None) is None:
                self._master_tb0 = (_tnum(ms.q("TIME_DIV?")), _tnum(ms.q("TRIG_DELAY?")))
                _tb_pending_save(ms.model, self._master_tb0[0], self._master_tb0[1], role="master")
            cur = getattr(self, "_master_tb_cur", None) or self._master_tb0
            if cur and cur[0] and _tb_same(cur, tb):
                self._master_tb_cur = tb
                return
            ms.w(f"TIME_DIV {tb[0]:g}")
            ms.w(f"TRIG_DELAY {tb[1]:g}")
            self._master_tb_cur = tb
            self.log(f"第 {seq} 次：主 {ms.model} 時基跟輔一樣 {tb[0]:g} s/div、觸發點第 {5 + tb[1] / tb[0]:g} 格"
                     "（上下實圖時間格對齊：同一條直線 = 同一時間；跑完改回）")
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次主時基跟輔設定失敗（上下實圖時間格可能沒對齊）：{type(e).__name__}: {e}")

    def _restore_master_tb(self):
        """0.130／0.138：主時基（跟輔一樣的）改回開始前的"""
        tb, cur = getattr(self, "_master_tb0", None), getattr(self, "_master_tb_cur", None)
        self._master_tb0 = self._master_tb_cur = None
        if not tb or not tb[0] or cur is None or cur == tb:
            _tb_pending_clear("master")
            return
        try:
            ms = self.links["master"]
            ms.w(f"TIME_DIV {tb[0]:g}")
            ms.w(f"TRIG_DELAY {tb[1] or 0:g}")
            self.log(f"主時基改回使用者設定：{tb[0]:g} s/div、Delay {tb[1] or 0:g} s")
            _tb_pending_clear("master")
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            pass

    def _restore_timebase(self):
        self._restore_master_tb()
        tb, self._slave_tb0 = getattr(self, "_slave_tb0", None), None
        cur, self._slave_tb_cur = getattr(self, "_slave_tb_cur", None), None
        user, self._slave_tb_user = getattr(self, "_slave_tb_user", None), None
        self._gate_key = ("POS", None, None, None)        # 0.145：key 0.138 起多了主時基（第 4 欄），開跑的上電 Gate 也要 4 欄才比得到
        if user is not None and user[0]:                 # 12-10：這輪套過標準時基 → 改回套之前的
            tb, cur = user, None
        elif not tb or not tb[0] or cur is None or cur == tb:
            return
        try:
            ss = self.links["slave"]
            ss.w(f"TIME_DIV {tb[0]:g}")
            ss.w(f"TRIG_DELAY {tb[1] or 0:g}")
            self.log(f"輔時基改回使用者設定：{tb[0]:g} s/div、Delay {tb[1] or 0:g} s")
            _tb_pending_clear()
        except Exception:  # noqa: BLE001
            pass

    # ---- 0.179（12-18 使用者：「Relay ch3 com:6104 ch4 ; nc:vstr; no:pwrdis 這樣對應test id 切換」）：
    #   USB 繼電器一路的 COM 接輔 6104B C4 探棒、NC 接 VSTR、NO 接 PWRDIS IO → 程式依 Test ID 切，不用人換探棒：
    #   Test ID 13 → 吸合（COM–NO，量 PWRDIS）；其他 → 放開（COM–NC，量 VSTR；繼電器板沒電也是 VSTR）
    C4_RELAY_SETTLE_S = 0.5      # 切完等接點穩定、示波器畫面更新

    def _c4_want_pwrdis(self):
        """這輪輔 C4 是不是量 PWRDIS（Test ID 13）"""
        from .rails import PWRDIS_SIG
        ss = self.links.get("slave") if isinstance(self.links, dict) else None
        model = getattr(ss, "model", None) or "6104B"
        return any(n == PWRDIS_SIG for _c, n in (self.cfg.get("chans") or {}).get(model, []))

    def _c4_relay_apply(self):
        """開始擷取：繼電器把 C4 切到這輪要量的訊號（GUI 給的 cap.c4_fn(pwrdis, log) → 說明；None = 沒設，人工換探棒）。
        · Test ID 13 切不過去 → RuntimeError（C4 還在量 VSTR，PWRDIS 判定會錯 → 不跑）
        · 其他 Test ID 放不開 → 只警告（上一輪 Test ID 13 沒放開時 C4 會還在 PWRDIS；VSTR 讀值異常時看這一行）"""
        fn = getattr(self, "c4_fn", None)
        self._c4_on = False
        if fn is None:
            return
        want = self._c4_want_pwrdis()
        try:
            msg = fn(want, self.log)
        except Exception as e:  # noqa: BLE001
            if want:
                raise RuntimeError(f"Test ID 13：繼電器切不到 PWRDIS（{type(e).__name__}: {e}）→ 輔 C4 還在量 VSTR，不跑。"
                                   "確認 USB 繼電器接著；要人工換探棒 → ④「繼電器 C4 訊號」選「無」") from e
            self.log(f"⚠ 繼電器放不開（{type(e).__name__}: {e}）：輔 C4 可能還接在 PWRDIS、不是 VSTR → 這輪的 VSTR 讀值要確認")
            return
        self._c4_on = bool(want)
        self.log(f"繼電器 C4 訊號：{msg} → 輔 C4 量 {'PWRDIS（Test ID 13，跑完自動切回 VSTR）' if want else 'VSTR'}")
        self.stop_evt.wait(self.C4_RELAY_SETTLE_S)

    def _c4_relay_release(self):
        """整輪跑完（finally）：這輪吸合過（Test ID 13）→ 放開，C4 回到 VSTR；沒吸合過 → 不動"""
        fn = getattr(self, "c4_fn", None)
        if fn is None or not getattr(self, "_c4_on", False):
            return
        try:
            self.log(f"繼電器 C4 訊號：{fn(False, self.log)} → 輔 C4 回到 VSTR")
            self._c4_on = False
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 繼電器放不開（{type(e).__name__}: {e}）：輔 C4 還接在 PWRDIS → 下一輪開始時會再放開一次；"
                     "要馬上量 VSTR 請重插繼電器 USB 或手動放開")

    def _slave_names_apply(self):
        """0.117（12-10 使用者：「PWRDIS 時候 IBUS 改為勾 PWRDIS IO（CH3）」）→ 0.171（12-18 使用者：「6104B 的 CH4 改成
        VSTR（平常）／PWRDIS（Test ID 13），不再量 IBUS」「VSTR 要常開，C4 關著就打開，跑完只改回名稱 VSTR」）：
        · 這輪輔通道名稱跟預設（rails.NAMES）不一樣（Test ID 13：C4 = PWRDIS）→ 寫進輔示波器（Alias＋Label）；
          上一輪沒改回（斷線）、這輪是預設 → 這裡也會改回（names_set 記在連線物件，跨 run 保留）。都是預設、也沒改過 → 不送
        · C4（VSTR／PWRDIS）在示波器上關著 → 打開（不打開 _drop_off_traces 會略過、沒波形）；跑完不關（VSTR 常開）
        · C4 的 V/div、Offset 看不到這個訊號 → 設好（autorange.c4_view：VSTR 要看得到約 28–31 V；PWRDIS 0–High）"""
        from . import busname as BN
        from .rails import NAMES, PWRDIS_SIG, VSTR_SIG
        ss = self.links.get("slave") if isinstance(self.links, dict) else None
        if ss is None or not hasattr(ss, "w"):
            return
        default = {i + 1: n for i, n in enumerate(NAMES.get(ss.model, []))}
        want = {int(c): n for c, n in (self.cfg.get("chans") or {}).get(ss.model, [])}
        prev = dict(getattr(ss, "names_set", None) or {})
        pairs = [(c, want.get(c, default.get(c))) for c in sorted(set(want) | set(prev))
                 if want.get(c, default.get(c)) != prev.get(c, default.get(c))]
        sim = bool(getattr(getattr(ss, "dev", None), "sim", False))
        # 0.171（12-18 使用者：「要更新UI 接線訊號名」）：示波器畫面上 C4 的名稱還是舊的（例：0.170 以前寫的 IBUS、
        # 連線時寫名稱失敗、前面板被改過）→ 讀回不是這輪的名稱就一起改（只看 C4，其他通道連線時已經寫好）
        if not sim:
            chk = [c for c, n in want.items() if n in (VSTR_SIG, PWRDIS_SIG) and c not in {p_[0] for p_ in pairs}]
            try:
                now = BN.read_names(ss.q, chk) if chk else {}
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                now = {c: BN.alias_text(want[c], c) for c in chk}         # 讀不到 → 當作對的，不亂寫
            stale = [(c, want[c]) for c in chk if now.get(c, "") != BN.alias_text(want[c], c)]
            if stale:
                self.log(f"輔 {ss.model} 示波器上的通道名稱跟接線不同：" + "、".join(
                    f"C{c} 是「{now.get(c) or '（沒有名稱）'}」→ 改成 {n}" for c, n in stale))
                pairs = sorted(pairs + stale)
        if pairs:
            try:
                BN.set_names(ss.w, None if sim else ss.q, pairs, mode="label" if sim else "both", log=None)
                ss.names_set = {c: n for c, n in {**prev, **dict(pairs)}.items() if n != default.get(c)}
                self.log(f"輔 {ss.model} 通道名稱＋Label：" + "、".join(f"C{c} → {n}" for c, n in pairs)
                         + (("（Test ID 13：繼電器會把 C4 切到 PWRDIS IO，不用換探棒）" if getattr(self, "c4_fn", None) is not None
                             else "（Test ID 13：C4 探棒改勾 PWRDIS IO（N6705 CH3），不是 VSTR）")
                            if any(n == PWRDIS_SIG for _c, n in pairs) else "（改回預設）"))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 輔通道名稱寫入失敗：{type(e).__name__}: {e}（存檔名稱照這輪設定，只有示波器畫面上的名稱沒改）")
        ss.trace_forced = {}                                  # 0.171：不再「跑完關回去」（0.117–0.170 的記錄清掉，不送 TRACE OFF）
        for c in sorted(c for c, n in want.items() if n in (VSTR_SIG, PWRDIS_SIG)):
            try:
                if not _trace_off(ss.q(f"C{c}:TRACE?")):
                    continue
                ss.w(f"C{c}:TRACE ON")
                ok = not _trace_off(ss.q(f"C{c}:TRACE?"))
                self.log(f"輔 {ss.model} C{c} 關著 → 打開給 {want[c]}（{'VSTR 常開，跑完不關' if want[c] == VSTR_SIG else '跑完不關'}）"
                         + ("" if ok else "：⚠ 讀回還是 OFF，請到示波器上手動打開"))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 輔 C{c} 打開失敗：{type(e).__name__}: {e}（示波器上關著的話這輪讀不到 {want[c]}）")
        self._c4_view(ss, want)

    def _c4_view(self, ss, want):
        """0.171（12-18 使用者：「設定 V/div 與 Offset，要看得到約 28–31 V」）：輔 VSTR／PWRDIS 通道開始時讀 V/div、Offset，
        看不到這個訊號 → 設 autorange.c4_view 的刻度（VSTR 5 V/div、畫面 −3～37 V；PWRDIS 1 V/div），寫完讀回；看得到 → 不動
        （使用者自己調的照他的）。Test ID 7 空載校正（C4 探棒改夾 ripple board J5）→ 不動"""
        from . import autorange as AR
        from . import settings as ST
        from .rails import PWRDIS_SIG, VSTR_SIG
        chs = {c: n for c, n in want.items() if n in (VSTR_SIG, PWRDIS_SIG)}
        if not chs or not self.cfg.get("c4_view", True):
            return
        if self._noise7():
            try:
                from . import noise7 as NZ
                if NZ.cal_mode((((self.cfg.get("arb") or {}).get("chans") or [{}])[0]).get("p") or {}):
                    self.log(f"Test ID 7 空載校正：輔 C{NZ.CAL_CH} 探棒夾 ripple board J5 → V/div 不動（校正完探棒夾回 VSTR）")
                    return
            except Exception:  # noqa: BLE001
                pass
        units = (self.cfg.get("units") or {}).get(ss.model) or {}
        try:
            cur = {int(r["ch"]): r for r in ST.read_vdiv(ss.q, ss.model, units)}
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 輔 {ss.model} V/div 讀不到（C4 刻度不檢查）：{type(e).__name__}: {e}")
            return
        hv = None
        if PWRDIS_SIG in chs.values():
            try:
                hv = float(str((((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("p") or {}).get("hv") or 3.3)
                           .lower().replace("v", "").strip())
            except (TypeError, ValueError):
                hv = 3.3
        rows, msg = [], []
        for c, nm in sorted(chs.items()):
            r = cur.get(c) or {}
            plan = AR.c4_view(nm, r.get("vdiv"), r.get("offset"), hv=hv)
            if not plan:
                continue
            rows.append({"ch": c, "vdiv": plan["vdiv"], "offset": plan["offset"]})
            msg.append(f"C{c} {nm}：{AR.fmt_v(r.get('vdiv'))}V/div、Offset {r.get('offset') if r.get('offset') is not None else '?'} V"
                       f" → {AR.fmt_v(plan['vdiv'])}V/div、Offset {plan['offset']:g} V（{plan['why']}）")
        if not rows:
            return
        try:
            bad = ST.write_vdiv(ss.w, ss.q, ss.model, rows, units)
            rb = ST.read_vdiv(ss.q, ss.model, units)
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 輔 {ss.model} C4 刻度設定失敗：{type(e).__name__}: {e}")
            return
        self.log(f"輔 {ss.model} " + "；".join(msg) + (f"；⚠ 讀回不符：{'；'.join(bad[:3])}" if bad else ""))
        # GUI 記的「最後 V/div」（vhold：Auto scale 基準、強制擷取後還原用）也要換成新的，不然強制擷取後會被改回舊刻度
        new = {int(r["ch"]): r for r in rb if r.get("vdiv")}
        hold = (self.cfg.get("vhold") or {}).get(ss.model)
        if hold:
            self.cfg["vhold"][ss.model] = [dict(new.get(int(r["ch"]), r)) if int(r["ch"]) in {x["ch"] for x in rows} else r
                                           for r in hold]
        emit = getattr(self, "emit", None)
        if callable(emit):
            emit("vdiv", {"model": ss.model, "rows": rb, "auto": [x["ch"] for x in rows]})

    def _slave_names_restore(self):
        """0.117：整輪跑完（finally）把這輪為了 Test ID 13 改的輔通道名稱改回預設；沒改過 → 不送。
        0.171（12-18 使用者：「跑完只改回名稱 VSTR」）：C4 名稱＋Label 改回 VSTR、通道照開（不送 TRACE OFF）；探棒要夾回 VSTR"""
        from . import busname as BN
        from .rails import NAMES
        ss = self.links.get("slave") if isinstance(self.links, dict) else None
        if ss is None or not hasattr(ss, "w"):
            return
        prev = dict(getattr(ss, "names_set", None) or {})
        ss.trace_forced = {}
        if not prev:
            return
        default = {i + 1: n for i, n in enumerate(NAMES.get(ss.model, []))}
        sim = bool(getattr(getattr(ss, "dev", None), "sim", False))
        pairs = [(c, default.get(c, "")) for c in sorted(prev)]
        BN.set_names(ss.w, None if sim else ss.q, pairs, mode="label" if sim else "both", log=None)
        ss.names_set = {}
        self.log(f"輔 {ss.model} 通道名稱＋Label 改回預設：" + "、".join(f"C{c} → {n}" for c, n in pairs)
                 + ("（通道照開；繼電器放開後 C4 回到 VSTR）" if getattr(self, "c4_fn", None) is not None
                    else "（通道照開；C4 探棒要夾回 VSTR）"))

    def _std_slave_timebase(self):
        """12-08 使用者：「我有調到 6104 水平，跑 margin 要調回來正確」→ Test ID 10 開始前輔 6104B 時基一律設成標準值
        （SLAVE_TB_STD；0.124 起 0.05 s/div、Delay 0 s = 觸發點第 5 格（正中間），前、後各 250 ms；12-10–0.123 是 Delay −0.1 s、第 3 格）；
        不一樣才送、log 註明原本的。Test ID 11 也設（0.128：0.05 s/div、Delay −0.15 s = 觸發點第 2 格，再由 _case_timebase 每個 case 開）。
        12-10「全面檢查波形完整抓取」：原本的記下來（_slave_tb_user＋pending 檔），整輪跑完 _restore_timebase 改回"""
        try:
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl")
        except Exception:  # noqa: BLE001
            tpl = None
        std = SLAVE_TB_STD.get(tpl) if self._arb_on() else None
        if not std:
            return
        try:
            ss = self.links["slave"]
            td0, dl0 = _tnum(ss.q("TIME_DIV?")), _tnum(ss.q("TRIG_DELAY?"))
            if td0 and abs(td0 - std[0]) <= 1e-9 * std[0] and abs((dl0 or 0.0) - std[1]) <= 1e-6:
                return
            if td0:
                # 12-10「全面檢查波形完整抓取」：標準時基只用在這個 Test ID，跑完改回原本的（_restore_timebase）——
                # 以前留著，下一個 Test ID（3／12／13…）拿到的是上一個 Test ID 的觸發點，觸發前／後長度跟著亂跳
                _tb_pending_save(ss.model, td0, dl0)
                self._slave_tb_user = (td0, dl0 or 0.0)
            ss.w(f"TIME_DIV {std[0]:g}")
            ss.w(f"TRIG_DELAY {std[1]:g}")
            self.log(f"Test ID {tpl[2:]}：輔 {ss.model} 時基設成標準 {std[0]:g} s/div、Delay {std[1]:g} s"
                     f"（觸發點第 {5 + std[1] / std[0]:g} 格；原本 {td0:g} s/div、Delay {dl0 or 0:g} s，跑完改回）")
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 輔時基設定失敗：{type(e).__name__}: {e}")

    def _restore_pending_timebase(self):
        """12-08 實機：Test ID 3 跑到一半停止、程式被關（VISA 卡住直接結束），輔 6104B 停在 Ramp 用的 1 s/div、Delay −1 s；
        重開後 Test ID 10 把它當使用者設定 → 輔畫面 10 s 寬、看不到 VIN／VBUS 上電。
        → Ramp 改輔時基前先把使用者設定記在檔案；還原後刪掉。開始擷取時檔案還在 = 上次沒還原 → 先改回去"""
        d = _tb_pending_load()
        if not d:
            return
        try:
            ss = self.links["slave"]
            if d.get("model") and d["model"] != ss.model:
                return
            td, dl = float(d["tdiv"]), float(d.get("delay") or 0.0)
            if td <= 0:
                return
            ss.w(f"TIME_DIV {td:g}")
            ss.w(f"TRIG_DELAY {dl:g}")
            _tb_pending_clear()
            self.log(f"輔時基上次 Test ID 3／11 沒還原（程式中途停止／關閉）→ 改回使用者設定：{td:g} s/div、Delay {dl:g} s")
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 輔時基還原失敗：{type(e).__name__}: {e}")
        self._restore_pending_master_tb()

    def _restore_pending_master_tb(self):
        """0.130／0.138：主時基跟輔一樣，程式中途停止／關閉沒改回 → 開始擷取時先改回"""
        d = _tb_pending_load("master")
        if not d:
            return
        try:
            ms = self.links["master"]
            if d.get("model") and d["model"] != ms.model:
                return
            td, dl = float(d["tdiv"]), float(d.get("delay") or 0.0)
            if td <= 0:
                return
            ms.w(f"TIME_DIV {td:g}")
            ms.w(f"TRIG_DELAY {dl:g}")
            _tb_pending_clear("master")
            self.log(f"主時基上次沒還原（程式中途停止／關閉）→ 改回使用者設定：{td:g} s/div、Delay {dl:g} s")
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 主時基還原失敗：{type(e).__name__}: {e}")

    def _case_powers_off(self, seq):
        """這次 ARB 結束在 0 V（Ramp down、Instant OFF…）→ True。12-07 使用者：「Ramp 也要等同 Test ID 10 抓圖方式，
        有 ramp up／ramp down」→ 下電 case 不關主機（DUT 停在上一個上電 case 的 VIN、主機開著已認到碟），
        直接 arm → ARB 下電 → 抓 RSTn 下降；下電後 DUT 沒電，不認碟"""
        try:
            for x in self.cfg["arb"]["chans"]:
                _idx, cfg = self._arb_build(seq, x)
                _v0, v1, top = _arb_levels(cfg)
                if top > 0 and v1 <= LOW_FRAC * top:
                    return True
        except Exception:  # noqa: BLE001
            return False
        return False

    def _host_off_begin(self, seq, prog=None):
        """12-07 使用者：「每個 case 是 power supply enable → Scope trigger stop → NVMe 認碟 → 結果」，選「主機關著上電」：
        PS_ON 放開（主機斷電、PERST# 反灌消失）→ DUT 放電到 0 V → ARB 在這個 case 的 VIN 上電＋示波器觸發、存檔
        → PS_ON 拉低開機（DUT 停在這個 case 的 VIN）→ 認碟 → 結果。每個 case 只開機一次（以前認碟一次＋case 間一次）。
        用 reboot(during_off=…)：斷電期間的動作 = 等擷取做完（_host_on_release）。開不起來 → False（退回舊流程）"""
        import threading
        fn = (self.cfg.get("nvme") or {}).get("reboot")
        if not callable(fn) or self.stop_evt.is_set():
            return False
        self._wait_prev_boot(seq)                                 # 0.125：上一個開機流程還在等主機連回 → 先等完
        ev_off, ev_done, box = threading.Event(), threading.Event(), {}
        boot = self._dut_on_boot()
        ev_armed, ev_on = threading.Event(), threading.Event()
        park = None if boot else self._dut_park_chans()           # 12-10：擷取完 DUT 先回 0 V，開機那一刻才上電

        def during_off():
            ev_off.set()
            if boot:                                              # 12-09：主機關著只放電＋arm，不上電
                ev_armed.wait(600.0)
                return "主機關著：DUT 放電到 0 V、示波器 arm 好（DUT 不上電）→ 開主機，開機瞬間 DUT 上電"
            ev_done.wait(600.0)                                   # 擷取（含重試、存檔）最多 10 分鐘
            if park and not box.get("no_on_boot") and not self.stop_evt.is_set():
                return "主機關著：示波器擷取完成 → " + self._dut_park(park, box)
            back = self._dut_unpark(box) if box.get("park") else ""   # 重開函式不收 on_boot（退回舊流程）→ DUT 先回電
            return "主機關著：DUT 上電、示波器擷取完成 → 開主機" + (f"（{back}）" if back else "")

        def on_boot_back():
            return self._dut_unpark(box)

        def run():
            try:
                extra = {"on_boot": ev_on.set} if boot else ({"on_boot": on_boot_back} if park else {})
                box["r"] = self._call_reboot(fn, during_off, box, limit=True, **extra)
            except Exception as e:  # noqa: BLE001
                box["r"] = (False, f"測試主機重開失敗：{type(e).__name__}: {e}")
            ev_off.set()
        if prog:
            prog("reboot", msg="主機關著：DUT 放電後 ARB 上電")
        th = threading.Thread(target=run, daemon=True, name=f"hostoff-{seq}")
        th.start()
        ev_off.wait(60.0)
        if "r" in box or not th.is_alive():                       # 還沒進到斷電期間就結束 = 繼電器有問題
            ev_done.set()
            self.log(f"⚠ 第 {seq} 次：關主機失敗（{(box.get('r') or (False, '沒回應'))[1]}）→ 主機開著跑這個 case")
            return False
        self._hostoff = {"seq": seq, "done": ev_done, "th": th, "box": box, "boot": boot, "armed": ev_armed, "on": ev_on}
        self._arb_end.clear()                                     # 主機關著 → 一定先把 DUT 放電到 0 V
        self.log(f"⏻ 第 {seq} 次：主機關著 → DUT 放電到 0 V → "
                 + ("示波器 arm → 開機瞬間 ARB 上電＋觸發 → 認碟" if boot else
                    ("ARB 上電＋示波器觸發 → DUT 先回 0 V → 按下開機那一刻 DUT 才上電 → 認碟" if park else
                     "ARB 上電＋示波器觸發 → 開主機認碟")))
        return True

    PARK_MIN_V = 0.3           # ARB 跑完停在這以上才算 DUT 有電（Ramp down 停 0 V 的不用動）

    def _dut_park_chans(self):
        """12-10 使用者：「改這個擷取完 DUT 先回 0 V，PWR_SW 按下開機那一刻才上電」（今天 3 次主機卡 Q-code 31，
        每次都是主機 S5 時 DUT 已由 N6705 供電 → 懷疑 DUT pull-up 倒灌沒電的主機）→ 主機關著時上電的流程用：
        要停 0 V 的 ARB 通道 list；PWRDIS（M.2 由主機板供電）／沒有 N6705／nvme["dut_park"] = False → None（照舊）"""
        if self.psu is None or self._is_pwrdis() or self._n7_mb() or not (self.cfg.get("nvme") or {}).get("dut_park", True):
            return None
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]
        return chans or None

    def _dut_park(self, chans, box):
        """擷取完：ARB 停在有電的通道 → 設 0 V（N6705 主動下拉，等讀回降下來）；要回到的電壓記在 box["park"]。→ 說明"""
        from . import n6705 as N
        out, park = [], {}
        for ch in chans:
            back = self._arb_end.get(ch)
            if back is None or back < self.PARK_MIN_V:
                continue
            try:
                v, _t = self.psu.call(lambda d, ch=ch, back=back: N.discharge(d, ch, 0.1 * back, hold_s=0.0, max_s=6.0,
                                                                            stop_evt=self.stop_evt))
                park[ch] = back
                out.append(f"CH{ch} {back:g} V → 0 V（讀回 {'—' if v is None else f'{v:.3f}'} V）")
            except Exception as e:  # noqa: BLE001
                out.append(f"CH{ch} 回 0 V 失敗：{e}")
        box["park"] = park
        if not park:
            return "DUT 已是 0 V（ARB 停在 0 V）→ 開主機" + (("；" + "；".join(out)) if out else "")
        return "DUT 先回 0 V：" + "、".join(out) + " → 按下開機那一刻 DUT 才上電"

    def _dut_unpark(self, box):
        """開機那一刻（PWR_SW 短按放開／PS_ON 拉低後馬上）：_dut_park 停 0 V 的通道回到 ARB 結束的電壓。→ 說明"""
        from . import n6705 as N
        park = box.pop("park", None) or {}
        out = []
        for ch, back in park.items():
            try:
                rb = self.psu.call(lambda d, ch=ch, back=back: N.set_dc(d, ch, back, output=True))
                self._arb_end[ch] = back
                out.append(f"CH{ch} → {back:g} V" + (f"（讀回 {rb:.3f} V）" if rb is not None else ""))
            except Exception as e:  # noqa: BLE001
                out.append(f"CH{ch} 上電失敗：{e}")
        return ("⚡ 開機瞬間 DUT 上電：" + "、".join(out)) if out else ""

    def _dut_zero_fn(self, box):
        """12-08 使用者：「重試時 DUT 先斷電」→ 開機 120 s 沒回來、PS_ON 再重開那次：主機斷電期間 DUT VIN 放電到 0 V、
        停在 0 V，只開主機，確認主機本身能開機（_arb_end 不動：之後還要回到這個 case 的 VIN）。box["dut_off"] = True"""
        from . import n6705 as N
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]
        if self._is_pwrdis():                                # 0.116：PWRDIS 通道不是 DUT 電；DUT 由 N6705 供電才有得斷
            chans = [self._pw_vin_ch()] if self._pw_vin_ch() else []
        if self.psu is None or not chans:
            return None
        hold = float((self.cfg.get("arb") or {}).get("off_s", OFF_S_DEF))

        def run():
            box["dut_off"] = True
            if self._is_pwrdis():
                self._pw_vin_up = False
            out = []
            for ch in chans:
                try:
                    v, _t = self.psu.call(lambda d, ch=ch: N.discharge(d, ch, 0.1, hold_s=hold, max_s=hold + 6.0,
                                                                       stop_evt=self.stop_evt))
                    out.append(f"CH{ch} 放電到 {'—' if v is None else f'{v:.3f}'} V、停在 0 V")
                except Exception as e:  # noqa: BLE001
                    out.append(f"CH{ch} 放電失敗：{e}")
            return "⏬ 重開前 DUT VIN 先斷電：" + "；".join(out) + " → 只開主機，確認主機本身能開機"
        return run

    HANG_WAIT_S = 300.0        # 主機卡住等人按電源鍵最多 5 分（12-09 使用者：「最長等五分鐘，不然測試拉太長」；原 2 小時）
    HANG_POLL_S = 5.0
    HANG_SETTLE_S = 20.0       # 主機連回後再等驅動載入
    HANG_LOG_S = 60.0          # 0.114：暫停等人時每幾秒寫一行 log

    def _host_hang_wait(self, seq, why):
        """12-09 實機（Test ID 10 第 2 輪 92.5 %）：PS_ON 開機 180 s 沒連回 → 下一個 case PS_ON 再重開一樣卡住
        （主機板卡 Q-code 00，5VSB 一直在，PS_ON 救不回來；早上也是要長按電源鍵才好）→ 後面每個 case 都白跑 FAIL。
        → 記完這個 case 的 FAIL 後暫停：UI 跳出「請長按測試主機電源鍵 5 秒、再按一下開機」，
        每 5 s 看測試主機連線，連回（再等 20 s 驅動）就自動繼續下一個 case；最多等 5 分（PWR_SW 自動救 2 次都失敗才會到這裡），按 ■ 停止也會結束。→ 連回 True"""
        alive = (self.cfg.get("nvme") or {}).get("alive")
        if self.stop_evt.is_set():
            return False
        if self._pwrsw_recover(seq, why):                # 12-09：接了 PWR_SW 繼電器 → 先自動救
            return True
        if not callable(alive):
            return False
        t0 = time.monotonic()
        tried = self._rescue_tries if callable((self.cfg.get("nvme") or {}).get("pwrsw")) else 0
        took_over = self.rescue_skip.is_set()
        mins = f"{self.HANG_WAIT_S / 60:g}"
        if took_over:
            self.log(f"⏸ 第 {seq} 次後暫停：{why}，已停止 PWR_SW 自動救（手動處理）→ 主機連回後自動繼續下一個 case"
                     f"（最多等 {mins} 分；按 PWR_SW 時看繼電器有沒有喀一聲、燈有沒有亮，沒動作 → 拔插繼電器 USB，不用關程式）")
        elif tried:
            # 0.113（12-10 16:10 實機）：救不回的那幾次繼電器板其實卡住了（程式「已按」、板子也回報已切換，但接點沒動作），
            # 拔插繼電器 USB 就恢復；09:08、09:15 繼電器正常時 PWR_SW 長按 1 分鐘內就救回 → 先確認繼電器，再拔 AC
            hf = (self.cfg.get("nvme") or {}).get("relay_health")
            if callable(hf):
                try:
                    bad = hf()
                except Exception as e:  # noqa: BLE001
                    bad = [f"讀不到繼電器：{e}"]
                if bad:
                    self.log("⚠ 繼電器板讀回不正常：" + "；".join(bad) + " → 繼電器板可能卡住，請拔插繼電器 USB")
            self.log(f"⏸ 第 {seq} 次後暫停：{why}，PWR_SW 自動救 {tried} 次也沒連回（主機可能卡在 Q-code 31／00）→ 先確認繼電器有沒有動作"
                     "（按 PWR_SW 時有沒有喀一聲、燈有沒有亮）：沒動作 → 拔插繼電器 USB（不用關程式）再按 PWR_SW；"
                     f"有動作主機還是沒反應 → 拔測試主機 AC（PSU 開關關 10 秒）再開；連回後自動繼續下一個 case（最多等 {mins} 分）")
        else:
            self.log(f"⏸ 第 {seq} 次後暫停：{why} → 測試主機可能卡在 BIOS（Q-code 31／00）。"
                     f"請長按測試主機電源鍵 5 秒關機、再按一下開機（還是不行 → 拔 AC 10 秒）；"
                     f"連回後自動繼續下一個 case（最多等 {mins} 分）")
        self.emit("host_hang", {"seq": seq, "why": why, "pwrsw_tries": tried, "wait_s": self.HANG_WAIT_S,
                                "manual": took_over})
        nxt = self.HANG_LOG_S
        while not self.stop_evt.is_set() and time.monotonic() - t0 < self.HANG_WAIT_S:
            try:
                ok = bool(alive())
            except Exception:  # noqa: BLE001
                ok = False
            el = time.monotonic() - t0
            if not ok and el >= nxt:                      # 0.114：暫停等人也每分鐘寫一行（log 不再整段空白）
                self.log(f"… 暫停等測試主機 {el / 60:.0f} 分還沒連回（最多 {mins} 分）")
                nxt += self.HANG_LOG_S
            if ok:
                if self.stop_evt.wait(self.HANG_SETTLE_S):
                    break
                waited = time.monotonic() - t0
                self.log(f"▶ 測試主機連回（暫停 {waited / 60:.1f} 分）→ 繼續下一個 case")
                self.emit("host_back", {"seq": seq, "wait_s": round(waited, 1)})
                return True
            self.stop_evt.wait(self.HANG_POLL_S)
        if not self.stop_evt.is_set():
            self.log(f"■ 等 {self.HANG_WAIT_S / 60:g} 分測試主機還沒連回 → 停止擷取（已存的波形、結果照樣保留）")
            self.stop_evt.set()
        self.emit("host_back", {"seq": seq, "stopped": True})
        return False

    PWRSW_TRIES = 2

    def _dut_zero_now(self):
        """N6705 ARB 通道設 0 V（輸出 ON）→ 說明；救主機時 DUT 先斷電，主機乾淨開機"""
        from . import n6705 as N
        out = []
        if self.psu is None:
            return ""
        if self._n7_mb():                                   # 0.146 Test ID 7 VIN 主機板供電：N6705 本來就不輸出，不設 0 V ON（不跟主機板搶）
            from . import noise7 as NZ                      # 0.153：救主機時 DUT 先斷電再上電
            return NZ.rb_cycle(self)
        for x in (self.cfg.get("arb") or {}).get("chans") or []:
            ch = int(x["ch"])
            try:
                rb = self.psu.call(lambda d, ch=ch: N.set_dc(d, ch, 0.0, output=True))
                self._arb_end[ch] = 0.0
                out.append(f"CH{ch} 0 V" + (f"（讀回 {rb:.3f} V）" if rb is not None else ""))
            except Exception as e:  # noqa: BLE001
                out.append(f"CH{ch} 設 0 V 失敗：{e}")
        return ("主機關機期間 N6705 " + "、".join(out)) if out else ""

    def _pwrsw_recover(self, seq, why):
        """12-09 使用者：「現在接了 2 port relay，一個 PS_ON，一個 power SW」→ 主機開機沒連回時，
        先用 PWR_SW 繼電器自動救（DUT 先斷電 → 長按電源鍵 PWRSW_LONG_S（12-10 起 10 s）強制關機 → 等 5 s → 短按開機 → 等連回），最多 2 次；
        救回 → True（不用人）；沒設 PWR_SW／救不回 → False（再跳提示等人）"""
        fn = (self.cfg.get("nvme") or {}).get("pwrsw")
        self._rescue_tries = 0
        self.rescue_skip.clear()
        if not callable(fn):
            return False
        self._rescuing = True
        try:
            return self._pwrsw_tries(fn, seq, why)
        finally:
            self._rescuing = False

    def _pwrsw_tries(self, fn, seq, why):
        t0 = time.monotonic()
        stop = _AnyEvt(self.stop_evt, self.rescue_skip)
        for k in range(1, self.PWRSW_TRIES + 1):
            if self.stop_evt.is_set():
                return False
            if self.rescue_skip.is_set():
                break
            self.log(f"🔧 第 {seq} 次後：{why} → PWR_SW 自動救主機（第 {k}/{self.PWRSW_TRIES} 次）："
                     "DUT 斷電、長按電源鍵關機 → 短按開機")
            self.emit("progress", {"seq": seq, "state": "reboot", "msg": f"PWR_SW 自動救主機（第 {k} 次）"})
            # 0.114（12-10 17:10：「都沒反應」「是 ui 當了?」）：以前 2 次都救不回才跳視窗，自動救的 6 分多鐘手動什麼都不能按
            # → 一開始救就跳暫停視窗（可以手動按 PWR_SW、停止自動救）
            self.emit("host_hang", {"seq": seq, "why": why, "auto": k, "auto_n": self.PWRSW_TRIES,
                                    "pwrsw_tries": k - 1, "wait_s": self.HANG_WAIT_S})
            self._rescue_tries = k
            try:
                ok, msg = fn(self.log, stop, on_off=self._dut_zero_now)
            except TypeError:
                ok, msg = fn(self.log, stop)
            except Exception as e:  # noqa: BLE001
                ok, msg = False, f"PWR_SW 失敗：{type(e).__name__}: {e}"
            if not ok and self.rescue_skip.is_set() and not self.stop_evt.is_set():
                break
            self.log(("✓ " if ok else "✗ ") + str(msg))
            if ok:
                self.log(f"▶ PWR_SW 救回測試主機（{(time.monotonic() - t0) / 60:.1f} 分）→ 繼續下一個 case")
                self.emit("host_back", {"seq": seq, "wait_s": round(time.monotonic() - t0, 1), "pwrsw": True})
                return True
        if self.rescue_skip.is_set() and not self.stop_evt.is_set():
            self.log(f"✋ 手動接手：停止 PWR_SW 自動救（做了 {self._rescue_tries} 次）→ 等人處理，主機連回自動繼續")
            return False
        self.log(f"✗ PWR_SW 自動救 {self.PWRSW_TRIES} 次主機都沒連回 → 等人處理")
        return False

    def take_over(self, why="手動"):
        """0.114：暫停視窗「停止自動救」／手動按 PWR_SW → PWR_SW 自動救停下來（不會跟手動按的疊在一起）。→ 有在自動救 True"""
        busy = self._rescuing and not self.rescue_skip.is_set()
        if busy:
            self.rescue_skip.set()
            self.log(f"✋ {why} → 停止 PWR_SW 自動救（現在這一步做完就停，不會跟手動按的疊在一起）")
        return busy

    def _fail_s(self):
        try:
            return float((self.cfg.get("nvme") or {}).get("fail_s", HOSTOFF_FAIL_S))
        except (TypeError, ValueError):
            return HOSTOFF_FAIL_S

    def _dut_on_boot(self):
        """12-09 使用者：「這可以試」→ ④「DUT 上電時機」= 主機開機瞬間（nvme["dut_on"] == "boot"）：
        主機關著時 DUT 只放電、不上電（避免 DUT 有電時經 PERST#／CLKREQ#／SMBus pull-up 倒灌已斷電的主機），
        PS_ON 一拉低馬上 ARB 上這個 case 的電壓＋擷取（主機到 BIOS PCIe link training 還要好幾秒，DUT 趕得上）"""
        return str((self.cfg.get("nvme") or {}).get("dut_on") or "off") == "boot"

    def _call_reboot(self, fn, during_off, box, limit=False, **extra):
        """reboot(during_off, retry_off)；舊的 reboot 函式不收 retry_off → 照舊。
        limit：主機關著上電的 case（12-08）→ 開機最多等 _fail_s()、不再 PS_ON 重試"""
        kw = {"boot_s": self._fail_s(), "retries": 0} if limit else {}
        ro = None if limit else self._dut_zero_fn(box)
        if ro is not None:
            kw["retry_off"] = ro
        kw.update(extra)
        if not kw:
            return fn(self.log, self.stop_evt, during_off=during_off)
        try:
            return fn(self.log, self.stop_evt, during_off=during_off, **kw)
        except TypeError:
            if extra.get("on_boot") is not None:            # 舊 reboot 不收 on_boot → 開機瞬間上電做不到，照舊流程
                box["no_on_boot"] = True
            return fn(self.log, self.stop_evt, during_off=during_off)

    def _dut_back_boot(self, seq, prog=None):
        """主機是在 DUT 斷電時才開起來（_dut_zero_fn）→ 主機本身正常，但這個 case 還沒認碟：
        PS_ON 放開 → DUT 回到這個 case 的 VIN（_dut_cycle_fn）→ 開主機。→ (成功, 說明, 這次又要 DUT 斷電才開得起來)"""
        fn = (self.cfg.get("nvme") or {}).get("reboot")
        if prog:
            prog("nvme", msg="DUT 斷電主機開得起來 → DUT 回到這個 case 的 VIN 再開一次主機")
        self.log(f"⏻ 第 {seq} 次：DUT 斷電時主機開得起來（主機本身正常）→ DUT 回到這個 case 的 VIN、再開一次主機認碟")
        box = {}
        dut = self._dut_cycle_fn()
        try:
            ok, msg = self._call_reboot(fn, dut, box) if dut is not None else fn(self.log, self.stop_evt)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        self.log(("✓ " if ok else "✗ ") + msg)
        return ok, msg, bool(box.get("dut_off"))

    def _host_on_release(self):
        """擷取做完（或中止）→ 讓 PS_ON 拉低開機；回傳等開機的 dict（沒有 → None）"""
        ho, self._hostoff = self._hostoff, None
        if ho is not None:
            ho["done"].set()
            if ho.get("armed") is not None:
                ho["armed"].set()
            self._host_prev = ho                  # 0.125：下一次關主機前，先等這個開機流程做完（_wait_prev_boot）
        return ho

    PREV_BOOT_MAX_S = 420.0    # 等上一個開機流程最多這麼久（開機流程自己等主機連回最多 180–300 s）

    def _wait_prev_boot(self, seq):
        """0.125（12-11 實機 14:36：第 1 次 arm 時 6104B USB 斷線 → 照設計先讓主機開機（_host_on_release）→ 8 s 後 6104B 重連、
        重做第 1 次 → 新的「主機關著」流程看主機沒連著（其實正在開機自檢，上一個開機流程還在等它連回）→ PWR_SW 長按 10 s
        強制關機，主機在開機自檢中途被斷電）→ 開始新的關主機流程前，上一個開機流程還沒做完 → 先等它做完（主機連回／逾時），
        之後照常 OS 關機。擷取中斷線、未觸發換下一個這兩條路會留下還在跑的開機流程；正常流程認碟時已經等完，不會多等"""
        ho = getattr(self, "_host_prev", None)
        if not ho or not ho["th"].is_alive():
            self._host_prev = None
            return
        self.log(f"⏳ 第 {seq} 次：上一次開機流程還在等主機開機連回 → 等它做完再關主機（不在開機自檢中途強制關機）")
        t0 = time.monotonic()
        while ho["th"].is_alive() and time.monotonic() - t0 < self.PREV_BOOT_MAX_S:
            if self.stop_evt.is_set():
                raise Stopped()
            ho["th"].join(0.5)
        self._host_prev = None
        if self.stop_evt.is_set():
            raise Stopped()
        r = ho["box"].get("r") or (False, "還沒做完（逾時）")
        self.log(f"⏳ 第 {seq} 次：上一次開機流程做完（{r[1]}；等 {time.monotonic() - t0:.0f} s）→ 開始關主機")

    def _wait_boot_edge(self, seq, prog=None):
        """「主機開機瞬間 DUT 上電」：示波器 arm 好 → 讓 PS_ON 拉低 → 等拉低那一刻（最多 120 s）才跑 ARB。
        → True = 可以上電；False = 這次不是這個模式／PS_ON 沒拉低（照舊直接跑）"""
        ho = self._hostoff
        if not ho or not ho.get("boot") or ho.get("seq") != seq:
            return False
        if prog:
            prog("reboot", msg="示波器已 arm → 開機，開機瞬間 DUT 上電")
        ho["armed"].set()
        t0 = time.monotonic()
        while not ho["on"].is_set() and not self.stop_evt.is_set() and time.monotonic() - t0 < 120.0:
            if ho["box"].get("no_on_boot") or not ho["th"].is_alive():
                break
            ho["on"].wait(0.05)
        if self.stop_evt.is_set():
            raise Stopped()
        if ho["on"].is_set():
            self.log(f"⚡ 第 {seq} 次：開機 {time.monotonic() - t0:.1f} s → 馬上 ARB 上電（主機開機瞬間）")
            return True
        self.log(f"⚠ 第 {seq} 次：等不到開機（{(ho['box'].get('r') or (False, '開機流程沒走到'))[1]}）→ 直接跑 ARB")
        return False

    def _nvme_kick(self, seq, phase, delay_s):
        """上電事件：開背景執行緒做「等 settle → rescan → 判定」。沒啟用 → 什麼都不做（不連線、不 import paramiko）。"""
        if self._nv is None or not self._nv.enabled:
            return
        if self._no_hotplug():
            self._nohot_seq = seq                             # 不 rescan；_nvme_collect 直接走重開主機
            return
        if self._nv.kick(seq, phase, delay_s):
            self.log(f"自動 rescan（第 {seq} 次，{phase}）：{delay_s:.1f} s 後在背景開始")

    def _nvme_gate(self, seq, res, prog=None, pre=False):
        """2026-12-02 使用者：「每個 test case loop 認到 NVMe 後再跑下個 test case loop 一直重複」→
        勾「認到才跑下一個」：這次判定不是 OK（掉盤／降速…）就一直 rescan，直到認到（OK）才回去跑下一個 case；
        超過「最多等」秒數還認不到 → 停止擷取（波形與檔案保留，N6705 輸出維持不關），結果記最後一次；
        nvme["gate_fail"] = "next"（12-04）→ 記 FAIL、繼續下一個 case（開始前沒認到一樣不開始）。"""
        cfg = self.cfg.get("nvme") or {}
        # 12-04 實機：預期 Gen5 x4、實際 Gen4 x4 → 「降速」；碟有認到，rescan／重開主機也不會變快，
        # 不再 rescan、不重開主機：照樣判 FAIL（降速／降寬），繼續跑
        seen = lambda r: (r or {}).get("result") == NV.OK or (  # noqa: E731
            (r or {}).get("found") and (r or {}).get("result") in (NV.DOWN_SPEED, NV.DOWN_WIDTH, NV.DOWN_BOTH, NV.SMART_WARN))
        if res is None or not cfg.get("gate") or seen(res) or self.stop_evt.is_set():
            return res
        try:
            limit = max(float(cfg.get("gate_s") or 120.0), 1.0)
        except (TypeError, ValueError):
            limit = 120.0
        t0, k, first = time.monotonic(), 0, res.get("result")
        hoston = self._hoston_tid()                                              # 0.129 Test ID 11：主機開著認碟
        skip = not pre and bool(self._nohot) and callable(cfg.get("reboot")) and not hoston   # 12-07：M.2 不再主機開著 rescan
        skip = skip or (hoston and not pre)        # 0.130：自動認碟已重試過 → 不再等，直接 link reset
        while not skip and not self.stop_evt.is_set() and time.monotonic() - t0 < limit:
            k += 1
            if prog:
                prog("nvme", msg=f"還沒認到 NVMe（{res.get('result')}）→ 再 rescan 第 {k} 次，"
                                 f"已等 {time.monotonic() - t0:.0f}／{limit:.0f} s")
            self._nv.kick(seq, "等認到才跑下一個", 1.0)
            r2 = self._nv.wait(seq)
            if r2 is None:
                break
            res = r2
            if seen(res):
                break
        waited = time.monotonic() - t0
        nxt = str(cfg.get("gate_fail") or "stop") == "next"
        rb = lr = None
        if hoston and not pre and not seen(res) and not self.stop_evt.is_set():
            # 0.130：先 link reset 再認碟。0.131（12-15 實機：「認不到時」設「停止」→ 第 1 個 case 沒 link reset 就停）→
            # link reset 是 Test ID 11 流程的一部分，「停止」也做；仍認不到才照「認不到時」停止／重開主機繼續
            lr = self._link_reset(seq, prog)
        lr_ok = bool(lr and seen(lr.get("res")))
        if lr_ok:
            # 0.130（12-15 使用者：「認到：記 pass，註明『link reset 後認到、不用重開主機』」）→ 用 link reset 後的認碟結果判
            #（link 比開始前低照樣是降速／降寬 FAIL）
            r0 = res
            res = dict(lr["res"])
            res["link_reset"] = {"ok": True, "msg": lr.get("msg", ""), "after": res.get("result"), "link": res.get("link"),
                                 "first": r0.get("result")}
            res["detail"] = ((res.get("detail") or "") + f"（VIN 回復後主機開著自動認碟 {r0.get('attempts') or 1} 次認不到 → "
                             "link reset 後認到、不用重開主機）").strip()
            res["gate"] = {"first": first, "link_reset": True}
            self.log(f"✓ 第 {seq} 次：link reset 後認到 NVMe（{res.get('result')}）→ 不用重開主機，繼續下一個 case")
            return res
        if (not seen(res) and not self.stop_evt.is_set() and callable(cfg.get("reboot")) and (pre or nxt)
                and not lr_ok):
            rb = self._reboot_rescan(seq, prog)
            if pre and rb.get("ok") and seen(rb.get("res")):
                res = rb["res"]
                res["detail"] = ((res.get("detail") or "") + "（rescan 認不到 → 重開測試主機後認到）").strip()
        if rb is not None and not pre:
            after = (rb.get("res") or {}).get("result") if rb.get("ok") else None
            reb = {"ok": bool(rb.get("ok")), "msg": rb.get("msg", ""), "after": after}
            if rb.get("ok") and seen(rb.get("res")) and not hoston:
                # 0.129 Test ID 11 不走這裡：要驗的就是主機不重開能不能再認到 → 重開後才認到照樣記 FAIL（重開只為下一個 case）
                # 2026-12-07 使用者：「不可能全都認不到碟」→ 實機 Test ID 10（M.2，Linux 測試主機）每個 case 都是：
                # ARB 上電後主機開著 rescan 認不到，PS_ON 重開（主機斷電期間 DUT 也上下電、回到這個 case 的 VIN）就認到 Gen5 x4。
                # 這台主機的 M.2 槽不支援熱插拔：DUT 在主機開著時上電，PCIe 不會重新訓練，rescan 看不到——不是 DUT 在這個 VIN 不行。
                # → 主機＋DUT 一起重新上電、在這個 case 的 VIN 認到 = 判 OK（PASS），備註寫清楚是重開後才認到。
                n_rescan = k
                res = dict(rb["res"])
                res["reboot"] = reb
                res["detail"] = ((res.get("detail") or "") + (
                    "（M.2 槽不支援熱插拔：主機開著不 rescan" if skip else
                    f"（ARB 上電後主機開著 rescan {n_rescan} 次認不到（等 {waited:.0f} s）")
                    + "→ 重開測試主機、DUT 一起在這個 case 的 VIN 重新上電後認到）").strip()
                if not self._nohot:
                    self._nohot = True
                    self.log("之後的 case：主機開著 rescan 認不到、重開才認到（槽不支援熱插拔）→ 不再主機開著 rescan，直接重開主機")
                res["gate"] = {"first": first, "rescans": n_rescan, "wait_s": round(waited, 1), "after_reboot": True}
                self.log(f"✓ 第 {seq} 次：重開測試主機（DUT 一起在這個 case 的 VIN 重新上電）後認到 NVMe → 判 OK，繼續下一個 case")
                return res
            res["reboot"] = reb
        if seen(res):
            res["detail"] = ((res.get("detail") or "") + f"（第一次 {first}，再 rescan {k} 次、等 {waited:.0f} s 才認到）").strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1)}
            self.log(f"✓ 第 {seq} 次：再 rescan {k} 次（{waited:.0f} s）認到 NVMe → 繼續下一個 case")
        elif not self.stop_evt.is_set() and not pre and nxt:
            # 2026-12-04 使用者：「ramp 超出一定值就會認不到 NVMe」→ 這正是要找的界線：記 FAIL、繼續下一個 case
            #（下一個 case ARB 會重新上電，不停、不留現場）
            rbt = ""
            if lr is not None:
                lres = lr.get("res") or {}
                res["link_reset"] = {"ok": bool(lr.get("ok")), "msg": lr.get("msg", ""),
                                     "after": lres.get("result") if lr.get("ok") else None, "link": lres.get("link")}
                rbt += ("；link reset（Secondary Bus Reset）後" + ("仍認不到" if lr.get("ok") else f"沒做成：{lr.get('msg', '')}"))
            if rb is not None:
                rbt += ("；重開測試主機後" + ({NV.OK: "認到 OK"}.get(res["reboot"]["after"], f"仍{res['reboot']['after'] or '認不到'}")
                                                   if rb.get("ok") else f"沒完成：{rb.get('msg', '')}"))
            res["detail"] = ((res.get("detail") or "") + (
                f"（主機沒重開，VIN 回復後自動認碟 {res.get('attempts') or 1} 次認不到 → 記 FAIL{rbt}、繼續下一個 case）" if hoston else
                f"（等 {waited:.0f} s、rescan {k} 次仍認不到 → 記 FAIL{rbt}、繼續下一個 case）")).strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1), "timeout": True, "next": True}
            self.gate_fails.append(seq)
            if hoston:
                self.log(f"✗ 第 {seq} 次：VIN 回復後主機沒重開認不到 NVMe → 記 FAIL{rbt}，繼續下一個 case")
            else:
                self.log(f"✗ 第 {seq} 次：等 {waited:.0f} s 仍認不到 NVMe → 記 FAIL，繼續下一個 case（下一個 case 重新上電）")
        elif not self.stop_evt.is_set():
            if hoston and not pre:
                lrt = ("、link reset 後仍認不到" if lr and lr.get("ok") else
                       f"、link reset 沒做成（{lr.get('msg', '')}）" if lr else "")
                res["detail"] = ((res.get("detail") or "") + f"（VIN 回復後主機開著自動認碟 {res.get('attempts') or 1} 次認不到"
                                 + lrt + " → 停止）").strip()
                if lr is not None:
                    res["link_reset"] = {"ok": bool(lr.get("ok")), "msg": lr.get("msg", ""),
                                         "after": (lr.get("res") or {}).get("result") if lr.get("ok") else None}
            else:
                res["detail"] = ((res.get("detail") or "") + f"（等 {waited:.0f} s、rescan {k} 次仍認不到 → "
                                 + ("不開始）" if pre else "停止）")).strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1), "timeout": True}
            self._hold_output = True                       # 開始前沒認到：N6705 也不關輸出（沒下載 ARB）
            if pre:
                self.log(f"■ 開始前：等 {waited:.0f} s 仍認不到 NVMe → 不開始（N6705 沒下載 ARB、輸出不動）")
            elif hoston:
                self.log(f"■ 第 {seq} 次：VIN 回復後主機開著認不到 NVMe" + ("、link reset 後也認不到" if lr and lr.get("ok") else "")
                         + " →「認不到時」= 停止 → 停止擷取（波形與檔案已保留；N6705 輸出維持不關）")
            else:
                self.log(f"■ 第 {seq} 次：等 {waited:.0f} s 仍認不到 NVMe → 停止擷取（波形與檔案已保留；N6705 輸出維持不關）")
            self.emit("nvme_drop", {"seq": seq, "nvme": res, "pre": pre})
            self.stop_evt.set()
        return res

    def _link_reset(self, seq, prog=None):
        """0.130（12-15「直接做」）：Test ID 11 主機開著認不到 → 測試主機對碟上一層 PCIe 埠做 Secondary Bus Reset（PCIe hot reset）
        再認碟，分出「link reset 就回來」跟「要斷電重開才回來」。→ {"ok", "msg", "res"}"""
        if prog:
            prog("nvme", msg="主機開著認不到 → link reset（Secondary Bus Reset）再認碟")
        self.log(f"⟲ 第 {seq} 次：主機開著認不到碟 → 對碟上一層 PCIe 埠做 link reset（Secondary Bus Reset）再認碟")
        try:
            ok, msg, r2 = self._nv.link_reset_check(seq)
        except Exception as e:  # noqa: BLE001
            ok, msg, r2 = False, f"{type(e).__name__}: {e}", None
        if not ok:
            self.log(f"⚠ 第 {seq} 次 link reset 沒做成：{msg}")
        elif r2 is not None:
            self.log(f"{'✓' if r2.get('result') == NV.OK else '✗'} 第 {seq} 次 link reset（{msg}）後認碟 {r2.get('result')}"
                     f"　找到 {r2.get('found', 0)} 顆　link {r2.get('link') or '—'}")
        return {"ok": ok, "msg": msg, "res": r2}

    def _reboot_rescan(self, seq, prog=None):
        """rescan 認不到時重開測試主機（0.115 起：OS 關機 → PWR_SW 開機；PS_ON# 只用在 SPOR，本工具不切），
        回來後再 rescan 一次。→ {"ok", "msg", "res"}"""
        fn = (self.cfg.get("nvme") or {}).get("reboot")
        if prog:
            prog("nvme", msg="rescan 認不到 → 重開測試主機（OS 關機 → PWR_SW 開機）")
        dut = self._dut_cycle_fn() if self._arb_on() and self.psu is not None else None
        try:
            ok, msg = fn(self.log, self.stop_evt, during_off=dut) if dut is not None else fn(self.log, self.stop_evt)
        except TypeError:                                    # 舊的 reboot 函式不收 during_off
            ok, msg = fn(self.log, self.stop_evt)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        self.log(("✓ " if ok else "✗ ") + msg)
        if not ok or self.stop_evt.is_set():
            return {"ok": False, "msg": msg}
        self._nv.kick(seq, "重開測試主機後", 1.0)
        r2 = self._nv.wait(seq)
        if r2 is not None:
            self.log(f"{'✓' if r2.get('result') == NV.OK else '⚠'} 第 {seq} 次：重開測試主機後認碟 {r2.get('result')}"
                     f"　找到 {r2.get('found', 0)} 顆　link {r2.get('link') or '—'}")
        return {"ok": True, "msg": msg, "res": r2}

    def _reboot_between(self, seq, n_tot):
        """2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 VBUS 存在 1 V 問題」
        （Host 開著時 PERST#／CLKREQ#／PEWAKE# 經 DUT 端 10 kΩ pull-up 反灌到 P_SB＝VBUS，DUT VIN 關了 VBUS 還停在約 1 V，
        DUT 沒有真的斷電）。→ 每個 case 結束、還有下一個 case：PS_ON 放開（主機整機斷電，反灌來源消失），
        斷電期間 DUT VIN 放電到 0 V 並停在 0 V，主機開機、連回來後才跑下一個 ARB。最後一個 case 不重開。"""
        cfg = self.cfg.get("nvme") or {}
        fn = cfg.get("reboot_each")
        if not callable(fn) or not self._arb_on() or self.stop_evt.is_set() or (n_tot > 0 and seq >= n_tot):
            return
        if self._nohot and callable(cfg.get("reboot")):
            return                                           # 12-07：下一個 case 開始時主機會關著上電（不用另外重開）
        if self._hoston_tid():
            return                                           # 0.129 Test ID 11：主機一直開著（在 OS、認到碟）才跑下一個 ARB
        if self._is_pwrdis():
            return                                           # 12-09 PWRDIS：每個 case 結束已重開主機認碟
        # 12-07：帶下一個 case → UI 標在下一列「▶ 重開主機 m:ss」（不蓋掉剛跑完那列的 ✓／✗）
        self.emit("progress", dict({"n": self.done, "N": n_tot, "seq": seq + 1, "state": "reboot",
                                    "msg": f"第 {seq} 個 case 完 → 重開測試主機（DUT VIN 0 V，避免 VBUS 殘留 1 V）"},
                                   **self._case_of(seq + 1)))
        self.log(f"⏻ 第 {seq} 個 case 完 → 重開測試主機，主機關機期間 DUT VIN 放電到 0 V（避免 PERST# 反灌 VBUS 約 1 V）")
        from . import n6705 as N
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]
        hold = float((self.cfg.get("arb") or {}).get("off_s", OFF_S_DEF))   # 12-07：PLP 放電，0 V 停滿 off_s（預設 5 s）

        def dut_off():
            out = []
            for ch in chans:
                try:
                    v, _t = self.psu.call(lambda d, ch=ch: N.discharge(d, ch, 0.1, hold_s=hold, max_s=hold + 6.0,
                                                                       stop_evt=self.stop_evt))
                    self._arb_end[ch] = 0.0
                    out.append(f"CH{ch} 放電到 {'—' if v is None else f'{v:.3f}'} V、停在 0 V")
                except Exception as e:  # noqa: BLE001
                    out.append(f"CH{ch} 放電失敗：{e}")
            return ("⏬ 主機斷電期間 DUT VIN：" + "；".join(out)) if out else ""
        try:
            ok, msg = fn(self.log, self.stop_evt, during_off=dut_off if self.psu is not None and chans else None)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        self.log(("✓ " if ok else "⚠ ") + msg + ("" if ok else " → 照樣跑下一個 case"))
        if not ok and "沒連回" in str(msg):
            self._host_hang_wait(seq, f"第 {seq} 個 case 完重開主機沒連回")

    def _dc_design_log(self, seq, means):
        """12-07 使用者：「DC margin 帶入 EQ1／PJ2 比較」→ Test ID 10 每個準位擷取完，各 rail 穩態平均對 DUT 設計範圍
        （VIN 標稱 < 6 V = PJ2 M.2、否則 EQ1 U.2；designref.dc_ref）寫一行 log；報告 Test Result 表也有同樣的對照"""
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        if x.get("tpl") != "SV10" or not means:
            return
        try:
            from . import designref as DR
            ref = DR.dc_ref((x.get("p") or {}).get("vin"))
        except Exception:  # noqa: BLE001
            return
        if not ref:
            return
        ok, bad = [], []
        for n, v in means.items():
            j = DR.dc_judge(ref, n, v)
            if j is None:
                continue
            _t, lo, hi = ref["volt"][n]
            (ok if j == "in" else bad).append(f"{n} {v:.4g} V（{lo:g}–{hi:g}）" + ("" if j == "in" else
                                                                               " 偏低" if j == "low" else " 偏高"))
        if ok or bad:                                          # 12-07 對齊 All in Test：Test ID 10 設計值只當參考、不判
            self.log(f"第 {seq} 次 {ref['dut']} 設計值對照（超出 → 報告這個 case 認到碟也標 WARN，不判 FAIL）："
                     + ("都在設計範圍內" if not bad else "⚠ 設計範圍外 " + "、".join(bad))
                     + (f"；範圍內 {len(ok)} 個" if bad and ok else ""))
        v = means.get("VIN")                                   # 12-07「OVP／UVLO spec in」：VIN 碰到哪些保護門檻
        hits = []
        for lim in ref.get("limits") or []:
            j = DR.vin_judge(lim, v)
            if j in ("edge", "hit"):
                hits.append(f"{lim['name']} {lim['lo']:.3g}–{lim['hi']:.3g} V（{'臨界' if j == 'edge' else '越過'}）")
        if hits:
            self.log(f"第 {seq} 次 VIN {v:.4g} V 碰到保護門檻（參考）：" + "、".join(hits))

    def _vnom(self, seq=None):
        """各 rail 標稱（12-08：依 DUT 設計表；VIN／VBUS = 這個 case ARB 的最高電壓）→ rails.vnom_for"""
        from .rails import PWRDIS_SIG, vnom_for
        x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
        vin = (x.get("p") or {}).get("vin")
        top = None
        if seq is not None and x.get("tpl"):
            try:
                _i, cfg = self._arb_build(seq, x)
                top = _arb_levels(cfg)[2]
            except Exception:  # noqa: BLE001
                top = None
        if self._is_pwrdis():                       # 0.117 Test ID 13：ARB 是 PWRDIS（CH3）→ VIN／VBUS = DUT VIN、PWRDIS = ARB 最高
            out = vnom_for(vin, None)
            if top:
                out[PWRDIS_SIG] = float(top)
            return out
        return vnom_for(vin, top)

    def _vin_nominal(self, ch):
        """這個 ARB 通道的 VIN 標稱（Test ID 參數 vin）；沒有 → None"""
        for x in (self.cfg.get("arb") or {}).get("chans") or []:
            if int(x.get("ch", 0)) == int(ch):
                try:
                    v = float((x.get("p") or {}).get("vin") or 0)
                    return v if v > 0 else None
                except (TypeError, ValueError):
                    return None
        return None

    def _dut_cycle_fn(self):
        """12-04 實機 Test ID 10：80 % VIN 掉碟後，只重開主機（SSD 一直有電、沒 POR）之後每個 case 都認不到。
        → 主機斷電期間 DUT VIN 也放電到 0 V、停 off_s（12-07 起預設 5 s，PLP 放電），再回到這個 case 結束時的電壓，SSD 跟主機一起重新開機。"""
        from . import n6705 as N
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]
        if chans and self._n7_mb():                          # 0.153 ripple board 供電：用 relay 讓 DUT 斷電再上電
            from . import noise7 as NZ
            return lambda: NZ.rb_cycle(self)
        if not chans:
            return None
        hold = float((self.cfg.get("arb") or {}).get("off_s", OFF_S_DEF))   # 12-07：PLP 放電，0 V 停滿 off_s（預設 5 s）

        if self._is_pwrdis():                                # 12-09 PWRDIS：重開期間 PWRDIS 停在 L（不 disable 碟）
            return lambda: "斷電期間 " + self._pw_power("L", cycle=True)    # 0.116：DUT 由 N6705 供電 → 跟主機一起上下電

        def run():
            out = []
            for ch in chans:
                back = self._arb_end.get(ch)
                if back is None:                             # 12-07：開始前 DUT 沒電（不知道停在哪）→ 開到 VIN 標稱再認碟
                    back = self._vin_nominal(ch)
                if back is None:
                    continue
                try:
                    vt = self.psu.call(lambda d, ch=ch: N.discharge(d, ch, 0.1 * max(back, 0.5), hold_s=hold,
                                                                    max_s=hold + 6.0, stop_evt=self.stop_evt))[0]
                    vb = self.psu.call(lambda d, ch=ch, back=back: N.set_dc(d, ch, back, output=True))
                    out.append(f"CH{ch} 放電到 {vt if vt is None else f'{vt:.3f}'} V、停 {hold:g} s（PLP 放電）→ 回到 {back:g} V"
                               + (f"（讀回 {vb:.3f} V）" if vb is not None else ""))
                    self._arb_end[ch] = back
                except Exception as e:  # noqa: BLE001
                    out.append(f"CH{ch} 上下電失敗：{e}")
            return ("⏬ 主機斷電期間 DUT 也上下電：" + "；".join(out)) if out else ""
        return run

    def _nvme_precheck(self, n_tot=0):
        """2026-12-02 使用者：「每個 test case 跑前後都會認碟 PASS，再跑下個 test case?」→「開始前先認碟」。
        ARB＋勾「認到才跑」：第一個 case 跑之前先 rescan 一次；認到（OK）才開始，沒認到照同樣規則一直 rescan，
        超過「最多等」→ 不開始（N6705 不下載 ARB、不動輸出）。結果寫 nvme_開始前.json，當 link 基準。"""
        cfg = self.cfg.get("nvme") or {}
        if self._nv is None or not self._nv.enabled or not cfg.get("gate") or not cfg.get("pre", True) \
                or not self._arb_on() or self.stop_evt.is_set():
            return None
        prog = lambda st, **kw: self.emit("progress", dict({"n": 0, "N": n_tot, "seq": 0, "state": st}, **kw))  # noqa: E731
        if self._is_pwrdis():                                 # 12-09：PWRDIS 先設 L（0 V、輸出 ON），碟才不會被 disable
            self.log("Test ID 13 PWRDIS：開始前 " + self._pw_power("L"))   # 0.116：DUT 由 N6705 供電 → VIN 也開
        prog("nvme", msg="開始前先認碟（rescan）")
        self.log("開始前先認碟：rescan → 認到 NVMe 才跑第一個 case")
        self._nv.kick(0, "開始前", 0.0)
        res = self._nv.wait(0)
        if res is None:
            if not self.stop_evt.is_set():
                res = {"result": NV.ERR, "found": 0, "detail": "開始前認碟沒有結果"}
        res = self._nvme_gate(0, res, prog, pre=True)
        self._pre_nvme = res
        if res is not None:
            res["pre"] = True
            try:
                with open(os.path.join(self.run_dir, "nvme_開始前.json"), "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False, indent=1, default=str)
            except OSError:
                pass
            if res.get("result") != NV.OK and res.get("found"):
                self.log(f"⚠ 開始前認碟：找到 {res.get('found', 0)} 顆，但 {res.get('result')}（link {res.get('link') or '—'}"
                         f"、預期 {(self.cfg.get('nvme') or {}).get('expect') or '基準'}）→ 照樣開始，每個 case 會判 FAIL")
            if res.get("result") == NV.OK:
                self.log(f"✓ 開始前認碟 OK：找到 {res.get('found', 0)} 顆　link {res.get('link') or '—'} → 開始跑 case")
                self._pw_booted = self._is_pwrdis()
            self.emit("nvme_pre", {"nvme": res})
        return res

    def _nvme_collect(self, seq, prog=None, gate=True):
        """等這一次的背景認盤結果 → 判定 dict（含 drives）；沒有做 → None。掉盤 + 勾「停止」→ 停止擷取、留住波形。
        gate=False（0.149 Test ID 7 噪訊中）：只看結果，不 link reset／不重開／不停止（注入關掉後再認一次才救）"""
        self._nvme_last = None
        gated = not gate
        ho = self._host_on_release() if (self._hostoff or {}).get("seq") == seq else None
        if (self._pw or {}).get("seq") == seq and self._is_pwrdis():
            res = self._pw_collect(seq, prog)
            self._pw = None
            gated = True
        elif ho is not None:
            gated = True
            self._nohot_seq = None
            if prog:
                prog("nvme", msg="開機 → 等測試主機回來認碟")
            ho["th"].join(400.0)
            ok, msg = ho["box"].get("r") or (False, "測試主機開機逾時")
            self.log(("✓ " if ok else "✗ ") + msg)
            hang = None
            if ok and ho["box"].get("dut_off") and not self.stop_evt.is_set():
                # 12-08：DUT 上電時主機開不起來、DUT 斷電才開得起來 → DUT 回到這個 case 的 VIN 再開一次確認
                ok, msg, again = self._dut_back_boot(seq, prog)
                if ok and again:
                    hang = ("DUT 在這個 case 的 VIN 上電時測試主機開不了機（兩次都卡住），DUT 斷電主機就開得起來"
                            " → 判 FAIL（主機已在 DUT 斷電狀態開好，下一個 case 照常跑）")
                    self.log(f"✗ 第 {seq} 次：{hang}")
            if hang is not None:
                res = None
            elif ok and self._nv is not None and not self.stop_evt.is_set():
                self._nv.kick(seq, "開機瞬間上電後開機" if ho.get("boot") and not ho["box"].get("no_on_boot")
                              else "主機關著上電後開機", 1.0)
                res = self._nv.wait(seq)
            else:
                res = None
            timeout = (not ok and hang is None and not self.stop_evt.is_set() and "沒連回來" in str(msg))
            if timeout:
                hang = f"開主機 {self._fail_s():g} s 內沒認到碟（測試主機沒連回：{msg}）"
                self.log(f"✗ 第 {seq} 次：{hang} → FAIL，跑下一個 case")
                self._host_hang_wait(seq, f"第 {seq} 次開主機 {self._fail_s():g} s 沒連回")
            if hang is not None:
                res = {"result": NV.DROP, "found": 0, "link": "", "drives": [], "attempts": 0, "seq": seq,
                       "phase": "主機關著上電", "detail": hang}
            elif res is None:
                res = {"result": NV.ERR, "found": 0, "link": "", "drives": [], "attempts": 0, "seq": seq,
                       "phase": "主機關著上電", "detail": msg if not ok else "認碟沒有結果"}
            res = dict(res)
            res["gate"] = {"host_off": True}
            if ho.get("boot") and not ho["box"].get("no_on_boot"):
                res["gate"]["boot_edge"] = True                    # 12-09：主機開機瞬間 DUT 上電
            if ho["box"].get("dut_off"):
                res["gate"]["dut_off_retry"] = True
            if hang is not None:
                ok = False                                         # 不再進 _nvme_gate（不再重開）
            seen = res.get("result") == NV.OK or (res.get("found") and res.get("result") in (
                NV.DOWN_SPEED, NV.DOWN_WIDTH, NV.DOWN_BOTH, NV.SMART_WARN))
            if not seen and ok and res.get("result") == NV.ERR:
                res = self._nvme_gate(seq, res, prog)              # 認碟指令本身失敗（連線問題）才照舊處理
            elif not seen and ok:
                # 12-08：「不用一直累加秒數去一定要認到碟」→ 開機回來沒認到就記 FAIL，不再重開主機確認
                self.log(f"✗ 第 {seq} 次：開主機後沒認到碟（{res.get('result')}）→ FAIL，不再重開確認，跑下一個 case")
        elif self._nv is not None and self._nohot_seq == seq:
            self._nohot_seq = None
            res = {"result": NV.DROP, "found": 0, "link": "", "drives": [], "attempts": 0, "seq": seq,
                   "phase": "M.2 不支援熱插拔", "detail": "主機開著不 rescan（M.2 槽不支援熱插拔）"}
        elif self._nv is None or not self._nv.pending(seq):
            return None
        else:
            if prog:
                prog("nvme", msg="等測試主機 rescan 認盤")
            res = self._nv.wait(seq)
        if not gated:
            res = self._nvme_gate(seq, res, prog)
        self._nvme_last = res
        if res is None:
            return None
        lvl = "✓" if res["result"] == NV.OK else "⚠"
        self.log(f"{lvl} 認盤（第 {seq} 次，{res.get('phase', '')}）：{res['result']}　找到 {res['found']} 顆"
                 f"　link {res.get('link') or '—'}" + (f"（基準 {res['baseline']}）" if res.get("baseline") else "")
                 + (f"　{res['detail']}" if res.get("detail") else "") + (f"　rescan {res['attempts']} 次" if res.get("attempts", 1) > 1 else ""))
        for d in res.get("drives") or []:
            self.log("  " + "　".join(f"{NH.COL_ZH[k]} {d.get(k) or '—'}" for k in NH.COLS))
        if gate and res["result"] == NV.DROP and self._nv.n.get("stop_on_drop") and not self.stop_evt.is_set():
            self._hold_output = True
            self.log(f"■ 掉盤 → 停止連續擷取（第 {seq} 次的波形與檔案已保留；N6705 輸出維持不關）")
            self.emit("nvme_drop", {"seq": seq, "nvme": res})
            self.stop_evt.set()
        return res

    def _wave_edges(self, seq, waves):
        """12-10 使用者：「全面檢查波形完整抓取」→ 兩台各通道看畫面左右邊緣，還在變 = 可能沒抓完整 → log（＋info.json edge、報告需關注）"""
        from . import wavecheck as WC
        try:
            ms, ss = self.links["master"], self.links["slave"]
            ed = WC.edges(waves, self.cfg.get("chans") or {}, self.cfg.get("units") or {},
                          roles={ss.model: "輔", ms.model: "主"})
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次波形邊緣檢查失敗：{type(e).__name__}: {e}")
            return []
        if ed:
            self.log(f"⚠ 第 {seq} 次波形可能沒抓完整（畫面邊緣還在變）：" + "、".join(WC.text(x) for x in ed)
                     + f"（{WC.hint(ed)}）")
        return ed

    def _buspg_fall(self, seq, waves, s_ok):
        """12-10 使用者：「Margin case2 bus pg 會拉 low … 才能看到 uvlo pg 拉 low 波形」→ Test ID 10 每個準位記 BUSPG
        RSTn ↑ 後有沒有拉高、多久又拉低（PJ2 85／90／115 % 已知 PLP FBD 問題）。→ {high, rise_ms, fall_ms, max_v}；不是 Test ID 10 → None"""
        from . import wavecheck as WC
        try:
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") if self._arb_on() else None
        except Exception:  # noqa: BLE001
            tpl = None
        if tpl != "SV10" or not s_ok:
            return None
        ss = self.links["slave"]
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "BUSPG"), None)
        w = waves.get((ss.model, ch)) if ch is not None else None
        if w is None:
            return None
        try:
            r = WC.pg_fall(w[0], w[1])
        except Exception:  # noqa: BLE001
            return None
        if not r:
            return None
        if r.get("fall_ms") is not None:
            self.log(f"第 {seq} 次 BUSPG：{r['rise_ms']:+.0f} ms 拉高 → {r['fall_ms']:+.0f} ms 拉低（相對 RSTn ↑；UVLO PG），"
                     f"H 維持 {r['high_ms']:.0f} ms")
        elif not r.get("high"):
            self.log(f"第 {seq} 次 BUSPG：整段沒拉高（最高 {r['max_v']:.2f} V）")
        return r

    def _slave_named(self, waves, names):
        ss = self.links["slave"]
        out = {}
        for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []):
            if nm in names and (ss.model, c) in waves:
                out[nm] = waves[(ss.model, c)]
        return out

    def _brownout(self, seq, waves, s_ok):
        """0.116 Test ID 12（12-10 使用者：「brown out 要記錄 vbus 掉電後回來上升斜率和彈到最低的電壓、反彈回來數值，
        同時也要記錄 buspg 行為」「假如有開 PLP rebuck mode，可直接恢復供電就不會重開 PLP」）→ wavecheck.brownout ＋ DUT 有沒有 reset
        （主 RSTn ↓ 有觸發）＋ 判讀；不是 Test ID 12 → None"""
        from . import wavecheck as WC
        try:
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") if self._arb_on() else None
        except Exception:  # noqa: BLE001
            tpl = None
        if tpl not in ("SV11", "SV12") or not s_ok:          # 0.128 Test ID 11 = VIN OFF t 後回到 VIN（掉到 0 V 的 dip）
            return None
        nm_ = "brownout" if tpl == "SV12" else "Test ID 11 ON-OFF-ON"
        w = self._slave_named(waves, ("VIN", "VBUS", "BUSPG", "VSTR"))
        if "VIN" not in w:
            return None
        t, vin = w["VIN"]
        same = lambda k: w[k][1] if k in w and len(w[k][1]) == len(vin) else None   # noqa: E731
        try:
            r = WC.brownout(t, vin, same("VBUS"), same("BUSPG"), vstr=same("VSTR"))   # 0.171：加 VSTR 放電最低值、回復時間
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 {nm_} 分析失敗：{type(e).__name__}: {e}")
            return None
        if not r:
            return None
        if not r.get("dip"):
            self.log(f"⚠ 第 {seq} 次 {nm_}：輔畫面內沒有 VIN dip（VIN {r.get('vin_base')}–{r.get('vin_min')} V）→ 這次沒記到")
            return r
        rr = getattr(self, "_m_reset", False)
        reset = bool(rr)
        r["reset"] = None if rr is None else reset
        pg, vb = r.get("buspg") or {}, r.get("vbus") or {}
        if rr is None:                                           # 0.130／0.137 主 EXT：RSTn 看不出來有沒有掉 → reset 不確定
            r["verdict"] = ("PLP 沒接手（BUSPG 一直 H）" if not pg.get("fell") else
                            "BUSPG 拉低後回 H" if pg.get("back") else "BUSPG 拉低後畫面內沒回來") + "（DUT 有沒有 reset 不確定）"
        elif not pg.get("fell"):
            r["verdict"] = "PLP 沒接手（BUSPG 一直 H）" + ("，但 DUT reset" if reset else "")
        elif reset:
            r["verdict"] = "PLP 重開（DUT reset）"
        elif pg.get("back") or vb.get("rise_vpms") is not None:
            r["verdict"] = "直接回復（PLP 沒重開，rebuck）"
        else:
            r["verdict"] = "BUSPG 拉低後畫面內沒回來"
        f = lambda x, d=3: "—" if x is None else f"{x:.{d}f}"          # noqa: E731
        self.log(f"第 {seq} 次 {nm_}：VIN {f(r.get('vin_base'), 2)} → {f(r.get('vin_low'), 2)} V"
                 + (f"（< 50 % {f(r.get('dip_ms'), 1)} ms" + (f"、共 {r['dips']} 次" if r.get("dips", 1) > 1 else "") + "）"
                    if r.get("dip_ms") is not None else "") + f" → {r['verdict']}")
        if vb:
            self.log(f"第 {seq} 次 VBUS：最低 {f(vb.get('min'))} V（dip 後 {f(vb.get('t_min_ms'), 2)} ms）"
                     + (f"、反彈到 {f(vb.get('rebound'))} V" if vb.get("rebound") is not None else "、沒有反彈")
                     + (f"、全程最低 {f(vb.get('low_all'))} V" if vb.get("low_all") is not None and vb.get("min") is not None
                        and vb["low_all"] < vb["min"] - 0.05 else "")
                     + (f"；VIN 回來後 {WC.rise_label(vb)} {f(vb.get('rise_vpms'), 2)} V/ms（{f(vb.get('rise_from'), 2)} → {f(vb.get('end'), 2)} V，"
                        f"10–90 % {f(vb.get('rise_t1090_ms'), 2)} ms"
                        + (f"，VIN 回升後 {f(vb.get('rise_lag_ms'), 1)} ms 才開始" if vb.get("rise_lag_ms") is not None else "")
                        + "）" if vb.get("rise_vpms") is not None else "；畫面內沒看到回升"))
        if pg:
            self.log(f"第 {seq} 次 BUSPG：" + ("dip 前就是 L" if not pg.get("was_high") else
                                              "一直 H（沒拉低）" if not pg.get("fell") else
                                              f"dip 後 {f(pg.get('fall_ms'), 2)} ms 拉低"
                                              + (f"、VIN 回升後 {f(pg.get('rise_ms'), 1)} ms 拉高（L {f(pg.get('low_ms'), 1)} ms）"
                                                 if pg.get("back") else "、畫面內沒拉回 H")))
        vs = r.get("vstr") or {}
        if vs:                                                   # 0.171 VSTR 放電最低值、回復時間
            self.log(f"第 {seq} 次 VSTR：dip 前 {f(vs.get('base'), 2)} V → 最低 {f(vs.get('min'), 2)} V"
                     f"（dip 後 {f(vs.get('t_min_ms'), 1)} ms，掉 {f(vs.get('drop'), 2)} V）"
                     + (f"；VIN 回來後 {f(vs.get('rec_ms'), 1)} ms 回到 {f(vs.get('thr'), 2)} V（回復時間）"
                        if vs.get("rec_ms") is not None else f"；{vs.get('rec_note') or '沒有回復時間'}"))
        return r

    def _half_case(self, seq):
        """Test ID 5 半掉電 case（steps 第一點標 half|）→ True"""
        try:
            x = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0]
            if x.get("tpl") != "SV5":
                return False
            _i, cfg = self._arb_build(seq, x)
            st = getattr(cfg, "steps", None) or []
            return bool(st) and str(st[0][3] if len(st[0]) > 3 else "").startswith("half|")
        except Exception:  # noqa: BLE001
            return False

    def _trip_volts(self, seq, waves, s_ok):
        """0.116 Test ID 5（12-10 使用者：「Reset（來自 MP5519）量測，也用半掉電方式去試 release 和 reset 觸發電壓。
        並記錄拉 high 觸發電壓，和拉 low 觸發電壓」）→ BUSPG（輔，MP5519 PG）／RSTn（主）拉 low／拉 high 那一刻的 VIN（輔 VIN）。
        → {"BUSPG": {...}, "RSTn": {...}}；不是 Test ID 5 → None"""
        from . import wavecheck as WC
        try:
            tpl = ((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("tpl") if self._arb_on() else None
        except Exception:  # noqa: BLE001
            tpl = None
        if tpl != "SV5" or not s_ok:
            return None
        w = self._slave_named(waves, ("VIN", "BUSPG", "VBUS"))
        if "VIN" not in w:
            return None
        tv, vin = w["VIN"]
        out = {}
        ms = self.links["master"]
        rst = next(((ms.model, c) for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        io = self._rstn_io()                               # 0.140：RSTn 低於 VIL 算拉 low、高於 VIH 算拉 high（BUSPG 照舊 > 1 V）
        for nm, wv in (("BUSPG", w.get("BUSPG")), ("RSTn", waves.get(rst) if rst else None)):
            if wv is None:
                continue
            try:
                r = (WC.trips(wv[0], wv[1], tv, vin, high_v=io["vih"], low_v=io["vil"]) if nm == "RSTn"
                     else WC.trips(wv[0], wv[1], tv, vin))
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 {nm} 觸發電壓分析失敗：{type(e).__name__}: {e}")
                continue
            if r:
                out[nm] = r
        if not out:
            return None
        rw = waves.get(rst) if rst else None              # 0.119（12-11「Reset rise/fall time 也要標記」）：RSTn 邊的 10–90 % 時間
        emid = {}                                         # RSTn 邊 50 % 那一刻（秒）→ delay 從這裡算（不受 50 µs 平滑影響）
        if rw is not None and out.get("RSTn"):
            for k in ("fall", "rise"):
                if out["RSTn"].get(f"{k}_ms") is None:
                    continue
                try:
                    e = WC.edge_time(rw[0], rw[1], out["RSTn"][f"{k}_ms"] / 1e3, k)
                except Exception:  # noqa: BLE001
                    e = None
                if e:
                    out["RSTn"][f"{k}_edge"] = {"us": round(e["us"], 4), "dt_us": round(e["dt_us"], 4), "lt": bool(e["lt"])}
                    emid[k] = WC.edge_mid(e)
        ref, sp = {}, None
        try:
            vn = self._vin_nominal(int(((self.cfg.get("arb") or {}).get("chans") or [{}])[0].get("ch", 1))) or 0
            if vn > 0:
                from . import designref as DR
                sp = DR.plp_spec(vn)
                for row in DR.vin_limits(DR.dc_dut(vn)):
                    if "VBUS_DET" in row["name"]:
                        ref["fall"] = (row["lo"], row["hi"])
                    elif "BUSPG release" in row["name"]:
                        ref["rise"] = (row["lo"], row["hi"])
        except Exception:  # noqa: BLE001
            ref = {}
        if "VBUS" in w:                    # 轉態那一刻的 VBUS（Reset IC 看 VBUS：0.117 EQ1 R3150、0.119 PJ2 RT5147 AVIN → Reset 觸發表用 VBUS 比）
            tb, vb = w["VBUS"]
            for nm, r in out.items():
                for k in ("fall", "rise"):
                    if r.get(f"{k}_ms") is not None:
                        x = WC.level_at(tb, vb, r[f"{k}_ms"] / 1e3)
                        if x is not None:
                            r[f"{k}_vbus"] = x
            rs = out.get("RSTn") or {}
            # 0.119（12-11「EQ1 reset ic 有 release delay time／reset delay time，那段也要標記時間出來」
            #   「PJ2 reset 輸出不確定有無 release/reset delay」）：兩個 DUT 都量
            #   release delay（VBUS 過拉 high 門檻 typ → RSTn ↑）、reset delay（VBUS 過拉 low 門檻 typ → RSTn ↓）
            for k in ("rise", "fall"):
                if not (sp and sp.get("rst_node") == "VBUS" and rs.get(f"{k}_ms") is not None):
                    continue
                tref = emid.get(k) if emid.get(k) is not None else rs[f"{k}_ms"] / 1e3
                dly = WC.rst_delay(tb, vb, sp[f"rst_{k}"][1], tref, k)
                if dly is not None:
                    rs[f"{k}_delay_ms"] = round(dly * 1e3, 4)
                if k == "rise" and not sp.get("rst_delay_ms"):   # PJ2：VIN 階梯 → 最後一階 → RSTn ↑ 才是 release delay
                    st = WC.last_step_up(tb, vb, tref)
                    if st and tref > st[0]:
                        rs["rise_step_ms"], rs["rise_step_v"] = round((tref - st[0]) * 1e3, 3), round(st[1], 4)
        f = lambda x: "—" if x is None else f"{x:.3f}"          # noqa: E731
        for nm, r in out.items():
            parts = []
            if r.get("fall_v") is not None:
                rg = ref.get("fall") if nm == "BUSPG" else None
                parts.append(f"拉 low 觸發 VIN {f(r['fall_v'])} V" + (f"（設計 VBUS_DET {rg[0]:.2f}–{rg[1]:.2f} V，參考）" if rg else ""))
            if r.get("rise_v") is not None:
                rg = ref.get("rise") if nm == "BUSPG" else None
                parts.append(f"拉 high 觸發 VIN {f(r['rise_v'])} V" + (f"（設計 release {rg[0]:.2f}–{rg[1]:.2f} V，參考）" if rg else ""))
            if r.get("hyst_v") is not None:
                parts.append(f"遲滯 {r['hyst_v'] * 1e3:.0f} mV")
            if nm == "RSTn" and sp and sp.get("rst_node") == "VBUS":            # 0.117 EQ1 R3150、0.119 PJ2 RT5147 AVIN 看 VBUS
                if r.get("fall_vbus") is not None:
                    parts.append(f"拉 low 時 VBUS {f(r['fall_vbus'])} V（{sp['names']['rst_fall']} {sp['rst_fall'][0]:g}–{sp['rst_fall'][2]:g} V）"
                                 + (f"，VBUS 過 {sp['rst_fall'][1]:g} V 後 {WC.delay_txt(r['fall_delay_ms'])} 拉 low"
                                    f"（reset delay；{sp.get('rst_det_note') or DR_EQ1_NOTE()}）"
                                    if r.get("fall_delay_ms") is not None else ""))
                if r.get("rise_vbus") is not None:
                    rel = (f"release delay 設計 {sp['rst_delay_ms']:g} ms" if sp.get("rst_delay_ms")
                           else f"release delay：{sp.get('rst_rel_note') or '只記錄'}")
                    if r.get("rise_step_ms") is not None:      # PJ2 階梯：最後一階 → RSTn ↑
                        how_ = f"VBUS 最後一階（+{r['rise_step_v']:.3f} V）後 {r['rise_step_ms']:.1f} ms 拉 high，{rel}"
                    elif r.get("rise_delay_ms") is not None:
                        how_ = f"VBUS 過 {sp['rst_rise'][1]:g} V 後 {r['rise_delay_ms']:.1f} ms 拉 high，{rel}"
                    else:
                        how_ = ""
                    parts.append(f"拉 high 時 VBUS {f(r['rise_vbus'])} V" + (f"（{how_}）" if how_ else ""))
            for k in ("fall", "rise"):                       # 0.119：RSTn rise／fall time
                if r.get(f"{k}_edge"):
                    parts.append(WC.edge_txt(r[f"{k}_edge"], k))
            if not parts:
                parts.append("畫面內沒有轉態" + ("（一直 H）" if r.get("was_high") else "（一直 L）"))
            pg = f"（{sp['names']['pg']}）" if sp else "（PLP IC PG）"
            self.log(f"第 {seq} 次 {nm}{pg if nm == 'BUSPG' else ''}：" + "、".join(parts))
        if ref:
            out["ref"] = {k: [round(a, 4), round(b, 4)] for k, (a, b) in ref.items()}
        self._trip_sp = sp                 # 0.119：Reset 觸發放大圖用（sp 有函式，不放進 info.json）
        return out

    def _reset_zoom(self, seq, waves, trips, folder, wpre, title=""):
        """0.119（12-11 使用者：「會有 VBus reset 觸發電壓說明嗎」→「要」）：Test ID 5 每個 case 一張 Reset 觸發放大圖
        （figs.reset_zoom_png：RSTn 轉態那一刻的 VBUS、門檻範圍、當時 VIN）→ <序號>_Reset觸發_VBUS.png；畫不出來 → None"""
        rs = (trips or {}).get("RSTn") or {}
        if not rs or (rs.get("fall_ms") is None and rs.get("rise_ms") is None):
            return None
        sp = getattr(self, "_trip_sp", None)
        if not sp:
            return None
        named, where = {}, {}
        for role in ("slave", "master"):
            ln = self.links.get(role)
            if ln is None:
                continue
            for ch, nm in (self.cfg.get("chans") or {}).get(ln.model, []):
                if nm in ("VIN", "VBUS", "RSTn") and (ln.model, ch) in waves and nm not in named:
                    named[nm] = waves[(ln.model, ch)]
                    where.setdefault((role, ln.model), []).append(f"C{ch} {nm}")
        if "VBUS" not in named:
            return None
        # 12-11 使用者：「所以可以說明使用示波器 csv 畫出來」→ 圖上寫資料來源（哪一台、哪個通道）
        src = "示波器存下的波形 CSV（" + "、".join(f"{'主' if r == 'master' else '輔'} {m} {'／'.join(v)}"
                                             for (r, m), v in where.items()) + "）"
        try:
            from . import figs as FG
            return FG.reset_zoom_png(named, trips, sp, os.path.join(folder, f"{wpre}Reset觸發_VBUS.png"), title=title,
                                     src=src)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 Reset 觸發放大圖失敗：{type(e).__name__}: {e}")
            return None

    def _plp_events(self, seq, waves, s_ok):
        """0.116（12-10 使用者：「這個可以跟 MP5519 design spec 弄一個表格實測／spec 對比」）→ 輔 VIN／VBUS／BUSPG 的
        PLP IC 實測點（wavecheck.plp_events；同一台示波器，不受主／輔對不對齊影響）＋ log 對 spec（designref.plp_spec）。
        0.117：M.2 → PJ2 MP5519、U.2 → EQ1 SGM41664。沒有 ARB Test ID 參數或輔沒觸發 → None
        0.171（12-18 輔 C4 改量 VSTR、不量 IBUS）：加 VSTR（斷電前、PLP 結束時、冷開機充到 STRPG ↑ 的時間）；
        設計 hold-up 的負載功率改用 N6705 VIN 通道讀回（_vl_start／vinload.load_w × 示波器 VIN），讀不到寫原因（pre["p_why"]）"""
        from . import designref as DR
        from . import vinload as VL
        from . import wavecheck as WC
        vl = self._vl_take(seq)                                   # 0.171：這次 pattern 的 N6705 VIN 讀回（收掉背景量測）
        if not s_ok or not self._arb_on():
            return None
        try:
            vn = float(((((self.cfg.get("arb") or {}).get("chans") or [{}])[0]).get("p") or {}).get("vin") or 0) or None
        except (TypeError, ValueError):
            vn = None
        cap = self._dut_capacity()                                # 0.173：PJ2 C_STR 依容量（560／470 µF）
        sp = DR.plp_spec(vn, cap=cap) if vn else None
        if sp is None:
            return None
        w = self._slave_named(waves, ("VIN", "VBUS", "BUSPG", "VSTR"))
        if "VIN" not in w or "VBUS" not in w:
            return None
        t, vin = w["VIN"]
        n = len(vin)

        def same(k):
            return w[k][1] if k in w and len(w[k][1]) == n else None
        try:
            r = WC.plp_events(t, vin, same("VBUS"), same("BUSPG"), same("VSTR"), uvlo_v=sp["uvlo_r"][1],
                              uvlo_span=DR.uvlo_span(sp), vstr_full=(sp.get("strpg") or (None, None))[1])
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 {sp['names']['ic']} 分析失敗：{type(e).__name__}: {e}")
            return None
        if not r:
            return None
        if cap not in (None, ""):                                 # 0.173：報告重算設計值用同一個容量
            r["dut_cap"] = cap
        if sp.get("c_uf"):
            r["c_str_uf"] = sp["c_uf"]
        pre = r.get("pre")
        if pre is not None:                                       # 0.171：負載功率 = N6705 VIN 讀回 × 示波器 VIN
            if vl is None:
                pre["p_why"] = "這次沒有 N6705 VIN 讀回（沒有 ARB 通道／N6705 沒連線）"
            else:
                ch, smp, errs = vl
                ld = VL.load_w(smp, pre.get("vin"), DR.PLP_MIN_LOAD_W)
                pre.update({"p_src": f"N6705 CH{ch}", "i_n6705": ld.get("i_a"), "n_n6705": ld.get("n"),
                            "n_all_n6705": ld.get("n_all")})
                if ld.get("p_w") is not None:
                    pre["p_w"] = ld["p_w"]
                else:
                    pre["p_why"] = ld.get("why") or "N6705 沒讀到負載電流"
                if errs:
                    pre["p_err"] = "；".join(errs)
                self.log(f"第 {seq} 次 PLP 負載功率：{VL.text(ld)}" + (f"（⚠ {'；'.join(errs)}）" if errs else ""))
        mk = {"in": "✓", "high": "⚠ 偏高", "low": "⚠ 偏低"}
        rg = lambda x: f"{x[0]:.3f}–{x[2]:.3f} V"                  # noqa: E731
        parts = []
        on = r.get("on") or {}
        nm_ = sp["names"]
        if on.get("tpor_ms") is not None and DR.tpor_ok(on, sp):
            parts.append(f"VIN 過 {sp['uvlo_r'][1]:g} V → VBUS 10 % {on['tpor_ms']:.2f} ms（{nm_['tpor_sym']} typ {sp['tpor_ms']:g} ms）")
            if on.get("dvdt_ms") is not None:
                parts.append(f"VBUS 10→90 % {on['dvdt_ms']:.2f} ms（{nm_['dvdt_sym']} typ {sp['dvdt_ms']:g} ms）" if on.get("vin_settled")
                             else f"VBUS 10→90 % {on['dvdt_ms']:.2f} ms（跟著 VIN 斜坡，不是 soft-start）")
        for k, nm in (("pg_rise", "BUSPG ↑"), ("pg_back", "BUSPG 回 H")):
            x = r.get(k) or {}
            if x.get("vbus") is not None:
                parts.append(f"{nm} 時 VBUS {x['vbus']:.3f} V" + ("（VBUS 早就穩了才拉高，不是門檻點）" if x.get("settled") else
                                                                f"（release {rg(sp['rel'])} {mk[DR.in_spec(x['vbus'], sp['rel'])]}）"))
        f = r.get("pg_fall") or {}
        if f.get("vbus") is not None:
            parts.append(f"BUSPG ↓ 時 VBUS {f['vbus']:.3f} V（VBUS_DET {rg(sp['det'])} {mk[DR.in_spec(f['vbus'], sp['det'])]}）")
            u = sp["floor"]
            if f.get("vbus_min") is not None:
                parts.append(f"接手最低 {f['vbus_min']:.3f} V（{nm_['floor']} max {u[2]:g} V "
                             + ("✓" if f["vbus_min"] > u[2] else "⚠ 低於 min" if f["vbus_min"] < u[0] else "⚠ 落在範圍內") + "）")
            if f.get("reg") is not None:
                parts.append(f"PLP 穩壓 {f['reg']:.3f} V（VBUS_REG {rg(sp['reg'])} {mk[DR.in_spec(f['reg'], sp['reg'])]}）")
            if f.get("plp_ms") is not None:
                end = {"down": "PLP 放完", "up": "VIN 接回", "end": "畫面結束還在穩壓"}.get(f.get("plp_end"), "")
                hd = sp["hold"]((r.get("pre") or {}).get("p_w")) if f.get("plp_end") == "down" else None
                parts.append(f"{f['plp_ms']:.0f} ms 後{end}" + (f"（負載 {r['pre']['p_w']:.2f} W 設計撐住 typ {hd[0]:g}／worst {hd[1]:g} ms）"
                                                               if hd else ""))
        pr = r.get("pre") or {}
        if pr.get("vstr") is not None and sp.get("vstr"):                # 0.171 VSTR
            parts.append(f"斷電前 VSTR {pr['vstr']:.2f} V（設計 {rg(sp['vstr'])} {mk[DR.in_spec(pr['vstr'], sp['vstr'])]}）")
        if f.get("vstr_end") is not None:
            parts.append(f"PLP 結束時 VSTR {f['vstr_end']:.2f} V")
            ce = DR.c_est_uf(pr.get("p_w"), f.get("plp_ms"), pr.get("vstr"), f.get("vstr_end"), sp.get("eff", 88.0)) \
                if f.get("plp_end") == "down" else None
            if ce:
                parts.append(f"儲能電容估算 {ce:.0f} µF（設計 {sp.get('c_uf', 0):g} µF）")
        if (on.get("chg_ms") is not None) and sp.get("strpg"):
            parts.append(f"VIN 過 {sp['uvlo_r'][1]:g} V → VSTR 到 STRPG ↑ {sp['strpg'][1]:.2f} V 花 {on['chg_ms']:.0f} ms"
                         f"（設計估算 {sp.get('t_chg_ms', 0):.0f} ms）")
        if parts:
            self.log(f"第 {seq} 次 {nm_['ic']}：" + "、".join(parts))
        return r

    def _vin_slew(self, seq, waves, s_ok):
        """12-07 使用者：「ramp up／ramp down 要有 VIN slew rate」→ 輔示波器 VIN 波形 10 %–90 %（前後穩定值之間）的斜率
        → {"VIN": V/ms（上升 +、下降 −）, "t1090_ms": …}；兩個交越點都要在畫面內，不然 {}（log 提醒時基太短）"""
        from .figs import slew_rate
        ss = self.links["slave"]
        if not s_ok:
            return {}
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "VIN"), None)
        w = waves.get((ss.model, ch)) if ch is not None else None
        if w is None:
            return {}
        full = None
        try:
            for x in self.cfg["arb"]["chans"]:
                _i, cfg = self._arb_build(seq, x)
                v0, v1, top = _arb_levels(cfg)
                full = max(full or 0.0, abs(v1 - v0) if abs(v1 - v0) > 0 else 0.0) or None
        except Exception:  # noqa: BLE001
            full = None
        r = slew_rate(w[0], w[1], full=full)
        ramp = self._ramp_t1(seq) is not None
        down = ramp and self._case_powers_off(seq)
        if r.get("why"):
            if ramp:                                               # 只有 Ramp（Test ID 3）才提醒；其他 Test ID 量得到才記
                self.log(f"第 {seq} 次 VIN slew rate：{r['why']}")
            if down:
                return self._down_learn(seq, w, None, waves)
            return {}
        t1 = self._ramp_t1(seq) if ramp else None
        t100 = r.get("t0100_ms") or r["t1090_ms"] / 0.8
        cmp_ = ""
        if t1:                                                     # 0.118：換算 0–100 % 跟設定 t1 直接比
            dev = (t100 - t1 * 1e3) / (t1 * 1e3) * 100.0
            cmp_ = f"，設定 t1 {t1 * 1e3:g} ms，差 {dev:+.0f} %".replace("-", "−")
            r["t1_ms"] = round(t1 * 1e3, 4)
            r["t1_dev_pct"] = round(dev, 1)
        self.log(f"第 {seq} 次 VIN slew rate：{r['VIN']:+.3g} V/ms（10–90 % {r['t1090_ms']:.3g} ms → 換算 0–100 % {t100:.3g} ms{cmp_}；"
                 f"{r['v_from']:.3g} → {r['v_to']:.3g} V）")
        if t1 and r["t1090_ms"] > 2.0 * 0.8 * t1 * 1e3 + 1.0:        # 12-07 實機：N6773A t1 1.65／3.3 ms 都量到 13 ms
            r["slow"] = True
            self.log(f"⚠ 第 {seq} 次：VIN 換算 0–100 % 量到 {t100:.3g} ms，設定 t1 {t1 * 1e3:g} ms（10–90 % {r['t1090_ms']:.3g} ms）"
                     f"→ N6705 這個通道的模組跟不上這個斜坡（② 輸出通道改選高效能模組那一個，例 N6754A；限流也不要設太低）")
        if down:
            r.update(self._down_learn(seq, w, r, waves))
        return r

    def _down_learn(self, seq, w, r, waves):
        """Ramp down：PLP 撐住時間（VIN 掉到 0 → RSTn ↓）、RSTn ↓ 後 VBUS 放電、VIN／VBUS fall time。
        兩台各自觸發（時間不對齊）→ 只量 fall time（PLP／VBUS 放電要用主 RSTn 對輔 VIN，對不齊就不量、不學）。
        這幾個都以「RSTn ↓ = t 0」量（舊做法主 RSTn ↓ 觸發）。0.141 Test ID 4 Power Off 改輔 VIN ↓ 觸發（t 0 = VIN 掉到 3.0 V）
        → 先從主 RSTn 波形找 RSTn 掉下去的時間 t_r，時間軸平移 t_r 再量（兩台同一瞬間觸發，時間對齊）；畫面內 RSTn 沒掉 → 只量 fall time"""
        out = {}
        if getattr(self, "_unsync", False):                                  # 0.145
            self.log(f"第 {seq} 次 下電：主／輔各自觸發（時間不對齊）→ PLP 撐住時間、RSTn ↓ 後 VBUS 放電這次不量（只量 fall time）")
            out.update(self._falls(seq, waves))
            return out
        if (self._sv4_vin(seq) or self._sv3_down_vin(seq)) and getattr(self, "_rev_hit", False):
            what = "Power Off" if self._sv4_vin(seq) else "Ramp down"           # 0.145：Test ID 3 Ramp down 也是輔 VIN ↓ 觸發
            t_r = self._rstn_fall_t(waves)
            if t_r is None:
                self.log(f"第 {seq} 次 {what}（輔 VIN ↓ 觸發）：畫面內主 RSTn 沒有拉低（DUT 沒起來，或 PLP 撐住超過觸發後"
                         f" {posttrig_s(self.links['slave']) * 1e3:.0f} ms）→ PLP 撐住時間、RSTn ↓ 後 VBUS 放電這次不量")
                out.update(self._falls(seq, waves))
                return out
            self.log(f"第 {seq} 次 {what}：VIN ↓ 觸發後 {t_r * 1e3:.1f} ms 主 RSTn 拉低（PLP 撐住）")
            out["rstn_after_trig_ms"] = round(t_r * 1e3, 3)
            w = (np.asarray(w[0], float) - t_r, w[1])
            waves = {k: (np.asarray(v[0], float) - t_r, v[1]) for k, v in waves.items()}
            if r is not None and r.get("t90_s") is not None:
                r = dict(r, t90_s=float(r["t90_s"]) - t_r)
        hold = self._plp_learn(seq, w, r)
        if r is not None:
            out["hold_ms"] = hold
        out.update(self._vbus_learn(seq, waves, fixed=self._sv4_vin(seq)) or {})
        out.update(self._falls(seq, waves))
        return out

    def _rstn_fall_t(self, waves):
        """0.141：主 RSTn 掉到觸發準位（舊的 RSTn ↓ 觸發點；沒設 → 觸發前高準位的 50 %）的時間（s，觸發相對、觸發後才算）；沒掉 → None"""
        ms = self.links["master"]
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ms.model, []) if nm == "RSTn"), None)
        w = waves.get((ms.model, ch)) if ch is not None else None
        if w is None:
            return None
        t, y = np.asarray(w[0], float), np.asarray(w[1], float)
        if y.size < 10:
            return None
        y = np.convolve(y, np.ones(5) / 5.0, mode="same")
        y[:2], y[-2:] = y[2], y[-3]                                # 頭尾補零的那 2 點不算
        pre = y[t < 0]
        hi = float(np.median(pre)) if pre.size >= 3 else float(np.max(y))
        try:
            lv = float((self.cfg.get("trig") or {}).get("level"))
        except (TypeError, ValueError):
            lv = 0.0
        thr = lv if 0 < lv < hi else 0.5 * hi
        idx = np.flatnonzero((t >= 0) & (y < thr))
        return float(t[idx[0]]) if idx.size and hi > 0.3 else None

    def _falls(self, seq, waves):
        """12-09 使用者：「ramp down VIN／VBUS fall time（SS）也要抓一張圖跟數字」→ 輔示波器 VIN、VBUS 90 %→10 % 時間
        → {"falls": {"VIN": {...}, "VBUS": {...}}, "vin_fall_ms", "vbus_fall_ms"}（量不到的 rail 只記原因）"""
        from .figs import fall_time
        ss = self.links["slave"]
        falls, out, txt = {}, {}, []
        for nm in ("VIN", "VBUS"):
            ch = next((c for c, n_ in (self.cfg.get("chans") or {}).get(ss.model, []) if n_ == nm), None)
            w = waves.get((ss.model, ch)) if ch is not None else None
            if w is None:
                continue
            r = fall_time(w[0], w[1])
            falls[nm] = r
            if r.get("why"):
                txt.append(f"{nm} 量不到（{r['why']}）")
                continue
            out[f"{nm.lower()}_fall_ms"] = r["fall_ms"]
            txt.append(f"{nm} {r['fall_ms']:.4g} ms（{r['v_from']:.2f} → {r['v_to']:.2f} V，{r['slew']:+.3g} V/ms）")
        if txt:
            self.log(f"第 {seq} 次 Ramp down fall time 90→10 %：" + "；".join(txt))
        if falls:
            out["falls"] = falls
        return out

    def _vbus_learn(self, seq, waves, fixed=False):
        """12-08 使用者：「VBUS 也要抓到放電 0 V 波形」→ Ramp down 觸發（RSTn ↓，t = 0）之後 VBUS 降到 ≤ 0.2 V（VBUS_ZERO_V） 的時間，
        下一個 Ramp down 的輔時基觸發後照這個量（× 1.3）開：
          · 畫面內有放到 0 V → 記時間
          · 停在某個電壓不再降（主機開著時 PERST#／CLKREQ# pull-up 反灌 VBUS，見 README 0.038「VBUS 殘留 1 V」）→ 記停住的電壓，不再拉長
          · 畫面結束還在降 → 用最後半段估指數放電、算到 VBUS_ZERO_V 的時間，下一次拉長（最多 VBUS_DIS_MAX_S）
        → {"vbus_dis_ms", "vbus_end_v", "vbus_stuck"}；沒有 VBUS／觸發後沒有資料 → {}"""
        ss = self.links["slave"]
        ch = next((c for c, nm in (self.cfg.get("chans") or {}).get(ss.model, []) if nm == "VBUS"), None)
        w = waves.get((ss.model, ch)) if ch is not None else None
        if w is None:
            return {}
        t, y = np.asarray(w[0], float), np.asarray(w[1], float)
        post = t >= 0
        if np.count_nonzero(post) < 40:
            return {}
        tp, yp = t[post], y[post]
        old = getattr(self, "_vbus_dis", VBUS_DIS_GUESS_S)
        span = float(tp[-1])
        n = len(yp)
        k = max(2, n // 20)
        end = float(np.median(yp[-k:]))
        hit = np.flatnonzero(yp <= VBUS_ZERO_V)
        if hit.size:
            dis = float(tp[hit[0]])
            self._vbus_dis = min(max(dis, 0.02), VBUS_DIS_MAX_S)
            self.log(f"第 {seq} 次 Ramp down：RSTn ↓ 後 {dis * 1e3:.0f} ms VBUS 放電到 ≤ {VBUS_ZERO_V:g} V")
            return {"vbus_dis_ms": round(dis * 1e3, 1), "vbus_end_v": round(end, 3)}
        prev = float(np.median(yp[-3 * k:-2 * k])) if n >= 3 * k else end
        if prev - end < 0.02:                                       # 最後 10 % 畫面掉不到 20 mV → 停住了
            near = np.flatnonzero(yp <= end + 0.05)
            self._vbus_dis = min(max(float(tp[near[0]]) if near.size else span, 0.02), VBUS_DIS_MAX_S)
            # 12-08 使用者確認實機 VBUS 停在 0.89 V：「是 DUT 斷電後，主板漏電」（主機開著，PERST# 等經 DUT pull-up 反灌）
            self.log(f"第 {seq} 次 Ramp down：VBUS 停在 {end:.2f} V（RSTn ↓ 後 {span:.2g} s 內；DUT 斷電後主機板漏電，"
                     "主機開著時正常現象）")
            return {"vbus_dis_ms": None, "vbus_end_v": round(end, 3), "vbus_stuck": True}
        est = 2.0 * max(span, old)
        ia = n // 2
        va = float(np.median(yp[max(0, ia - k // 2):ia + k // 2 + 1]))
        ta, tb = float(tp[ia]), float(tp[-k // 2])
        if va > end > 0 and tb > ta:
            tau = (tb - ta) / np.log(va / end)
            est = max(est if not np.isfinite(tau) else tb + tau * np.log(end / VBUS_ZERO_V), 1.2 * span)
        if fixed:                                                   # 0.141 Test ID 4 Power Off：時基固定 50 ms/div（使用者指定）
            self.log(f"第 {seq} 次 Power Off：RSTn ↓ 後 {span:.2g} s 畫面結束 VBUS 還有 {end:.2f} V（還在放電；"
                     "50 ms/div 包不到放完，上電前另外讀 VBUS 等到 < 0.1 V）")
            return {"vbus_dis_ms": None, "vbus_end_v": round(end, 3)}
        self._vbus_dis = min(est, VBUS_DIS_MAX_S)
        self.log(f"第 {seq} 次 Ramp down：RSTn ↓ 後 {span:.2g} s 畫面結束 VBUS 還有 {end:.2f} V（還在放電）"
                 f"→ 下一個 Ramp down 觸發後的畫面拉長到約 {1.3 * self._vbus_dis:.2g} s")
        return {"vbus_dis_ms": None, "vbus_end_v": round(end, 3)}

    def _plp_learn(self, seq, w, r):
        """Ramp down：VIN 降到 90 %（接近 0 V）→ 主觸發（RSTn ↓，t = 0）的時間 = DUT PLP 撐住的時間，
        下一個 Ramp down 的輔時基照這個量（× 1.3）開。量不到（整個畫面 VIN 都已經是 0）→ 觸發前的畫面還不夠長，加倍"""
        old = getattr(self, "_plp_hold", PLP_HOLD_GUESS_S)
        if r is not None and r.get("t90_s") is not None and r["t90_s"] <= 0:
            hold = -float(r["t90_s"])
            self._plp_hold = max(hold, 0.005)
            self.log(f"第 {seq} 次 Ramp down：VIN 掉到 0 V 後 {hold * 1e3:.1f} ms RSTn 才拉低（DUT PLP 撐住）")
            return round(hold * 1e3, 3)
        try:
            pre = -float(w[0][0])
            y = w[1]
            flat0 = float(np.max(np.abs(y))) < 0.3
        except Exception:  # noqa: BLE001
            return None
        if flat0:
            self._plp_hold = max(2.0 * old, 2.0 * pre)
            self.log(f"第 {seq} 次 Ramp down：觸發前 {pre * 1e3:.0f} ms 內 VIN 都已經是 0 V（PLP 撐住 RSTn 更久）"
                     f"→ 下一個 Ramp down 觸發前的畫面拉長到約 {1.3 * self._plp_hold * 1e3:.0f} ms")
        return None

    def _means_from_scope(self, seq, means, pm_rows, waves):
        """Test Result 表的各訊號電壓：有示波器 P Mean（穩態量測範圍，12-07「Mean 是穩態後的值」）就用示波器的；
        PC 由波形算的跟示波器差很多（> 20 % 且 > 0.1 V）→ 這個通道讀回的波形有問題，記下來不做 Auto scale"""
        out = dict(means)
        from .rails import NAMES
        for r in pm_rows or []:
            if r.get("參數") != "MEAN" or "→" in str(r.get("訊號", "")):
                continue
            sv, pc, sig = r.get("示波器值"), r.get("PC 計算"), r.get("訊號")
            if sv is None:
                continue
            try:
                sv = float(sv)
            except (TypeError, ValueError):
                continue
            if abs(sv) > 1e3:                                       # 9.9e37 之類 = 示波器量不到
                continue
            out[sig] = round(sv, 4)
            try:
                pcv = float(pc)
            except (TypeError, ValueError):
                pcv = None
            if pcv is not None and abs(pcv - sv) > max(0.1, 0.2 * abs(sv)):
                m = r.get("示波器")
                ch = (NAMES.get(m) or []).index(sig) + 1 if sig in (NAMES.get(m) or []) else None
                if ch is not None:
                    self._bad_w.add((m, ch))
                self.log(f"⚠ 第 {seq} 次 {m} {sig}：讀回波形算的 {pcv:.3g} V 跟示波器 P Mean {sv:.3g} V 不符 → 表格用示波器值、這個通道不做 Auto scale")
        return out

    def _read_wave(self, ln, ch, nm, seq):
        """讀一個通道波形 → (t, y, meta, raw)。
        12-07 實機（Test ID 10 表格 CORE 23.06／465 V、DDRIO 110 V）：8208HD 有時回整段 0x7FFF（飽和、不是真的電壓，
        示波器畫面自己量 0.13 V），而且後面多黏一個只有 WAVEDESC 的區塊 → 只留第一個區塊；整段飽和 → 等示波器閒下來重讀一次，
        還是飽和 → 記下來（這個通道這次不算平均、不做 Auto scale，表格用示波器 P Mean）"""
        raw = ln.call(lambda d: d.read_raw_wave(f"C{ch}"))
        cut = first_block(raw)
        if len(cut) != len(raw):
            self.log(f"⚠ 第 {seq} 次 {ln.model} C{ch} {nm}：回應多一個區塊（{len(raw) - len(cut)} bytes）→ 只用第一個")
        t, y, meta = parse_wavedesc(cut)
        if saturated(y):
            wait_idle(ln)
            raw2 = first_block(ln.call(lambda d: d.read_raw_wave(f"C{ch}")))
            t2, y2, meta2 = parse_wavedesc(raw2)
            if not saturated(y2):
                self.log(f"⚠ 第 {seq} 次 {ln.model} C{ch} {nm}：波形讀值整段飽和 → 重讀一次 OK")
                return t2, y2, meta2, raw2
            self._bad_w.add((ln.model, ch))
            self.log(f"⚠ 第 {seq} 次 {ln.model} C{ch} {nm}：波形讀值整段飽和（{float(y2[0]):.3g} V，不是真的電壓）"
                     "→ 這次不算平均、不做 Auto scale")
            return t2, y2, meta2, raw2
        return t, y, meta, cut

    def once(self, seq, n_tot=0):
        if self._noise7():                                         # 0.144 Test ID 7：注入 → 強制擷取 → FFT → 噪訊中認碟
            from . import noise7 as NZ
            return NZ.run_case(self, seq, n_tot)
        c = self.cfg
        ms, ss = self.links["master"], self.links["slave"]
        # 12-04 使用者：「每個在跑 test case 沒有進度嗎?」→ 進度帶上這次是哪個 case（UI 標在 case 表、顯示已花時間）
        self._cur_case = self._case_of(seq)
        self._case_seq = seq                                        # 0.141：_slave_self_trig／_rev_tid／_apply_trig 看這次是哪種 case
        self._bad_w = set()                                         # 這次讀值無效的 (model, ch)
        prog = lambda st, **kw: self.emit("progress", dict({"n": self.done, "N": n_tot, "seq": seq, "state": st},  # noqa: E731
                                                           **dict(self._cur_case, **kw)))
        pwd = self._is_pwrdis()
        if pwd:
            self._pw_begin(seq, prog)                              # 12-09 PWRDIS：主機在 Start 準位開好機（要的話重開）
            if self.stop_evt.is_set():
                raise Stopped()
        elif self._arb_on():
            if self._no_hotplug() and not self._case_powers_off(seq):
                self._host_off_begin(seq, prog)                    # 12-07：主機關著上電（每個 case 只開機一次）
            self._arb_prepare(seq)                                 # 先下電（要的話），再 arm
            self._case_timebase(seq)                               # 12-07 Ramp：輔時基包住整段 VIN ramp、Mean 依上／下電
        self._apply_trig(ms)
        self._apply_slave_trig(ss)                                 # 0.116：Test ID 12 輔用 VIN ↓ 自己觸發
        self._pm_show()
        prog("arming")
        a_s = arm_single(ss, self.stop_evt)                        # 輔先 arm
        a_m = arm_single(ms, self.stop_evt)                        # 主再 arm
        if not a_s or not a_m:
            self.log(f"⚠ 第 {seq} 次 arm 未確認（輔 {a_s}、主 {a_m}）：TRIG_MODE? 沒讀到 SINGLE")
            if self._strict():                                     # 0.141 Test ID 4／5：確認 armed 才跑 ARB（再 arm 2 次）
                for k_ in range(2):
                    a_s = arm_single(ss, self.stop_evt)
                    a_m = arm_single(ms, self.stop_evt)
                    if a_s and a_m:
                        self.log(f"第 {seq} 次重新 arm（{k_ + 1}）→ 兩台都確認 SINGLE")
                        break
                if not a_s or not a_m:
                    raise TriggerTimeout(f"示波器沒確認 armed（輔 {a_s}、主 {a_m}）→ 不跑 ARB、這次缺資料（不強制擷取）")
        settle = max(pretrig_s(ms), pretrig_s(ss))
        settle = settle + max(0.2, 0.05 * settle)
        if self.stop_evt.wait(settle):
            raise Stopped()
        arb_info, tmo = None, float(c.get("trig_timeout_s") or 0)
        hit, n_run = None, 0
        if self._arb_on():
            # 12-07 實機（Test ID 10 七個 case 只有 1 個真的觸發，其他都是強制擷取 → 波形是上電後的平線，每次不一樣）
            # 使用者：「pass 也要有波形」→ ARB 跑完沒觸發：DUT 放電到 0 V、停住，兩台重新 arm、ARB 再跑一次；還是沒觸發才強制擷取
            boot_edge = self._wait_boot_edge(seq, prog)
            self._boot_edge_seq = seq if boot_edge else None          # 0.141：沒觸發時 _redo_miss 看這次能不能在迴圈裡重跑 ARB
            for k in range(1 if pwd or boot_edge else 1 + int(c.get("arb_retry", 2))):
                # PWRDIS pattern 長（最長約 1 h）、開機瞬間上電（主機已在開機）→ 不重跑 ARB
                if k:
                    self.log(f"↻ 第 {seq} 次：ARB 跑完主沒觸發 → DUT 放電到 0 V、重新 arm 再跑一次（第 {k} 次重試）")
                    prog("arming", msg=f"沒觸發 → 重試 {k}")
                    for x in c["arb"]["chans"]:
                        self._arb_end.pop(int(x["ch"]), None)        # 不管上一次停在哪，一定先放電
                    self._arb_prepare(seq)
                    self._apply_trig(ms, retry=k)
                    arm_single(ss, self.stop_evt)
                    arm_single(ms, self.stop_evt)
                    if self.stop_evt.wait(settle):
                        raise Stopped()
                prog("arb", msg="已 arm（輔 → 主）→ N6705 ARB 啟動")
                n_run = k + 1
                t_go = time.time()
                arb_info, dur = self._arb_go(seq)
                # 0.141（12-16 實機 Test ID 5 半掉電：0.5 s/div、觸發點第 2 格 → 觸發後還要收 4 s，ARB 2.4 s ＋ 1 s 就判沒觸發）：
                # wait_trig 看的是「收完一筆」（INR new signal／TRIG_MODE STOP），觸發後的畫面也要算進等待時間
                tmo = dur + 1.0 + max(posttrig_s(ms), 0.0)
                prog("waiting", msg="已 arm（輔 → 主），等觸發" + (f"（ARB {self._arb_txt}）" if arb_info else ""))
                if pwd:
                    self._pw["t_end"] = t_go + dur
                    self._pw_i_start(seq, t_go + dur)               # 0.135：pattern 跑的時候背景量 PWRDIS 通道電流
                    tmo = min(tmo, max(5.0, float(c.get("pw_trig_s") or 0) or (dur + 1.0)))
                else:
                    self._vl_start(seq, t_go + dur)                 # 0.171：pattern 跑的時候背景量 N6705 VIN 電流（PLP 負載功率）
                hit = wait_trig(ms, tmo, self.stop_evt)
                if hit:
                    break
                if getattr(self, "_slave_own", None) and not self._strict() and wait_trig(ss, 0.5, self.stop_evt):
                    break                                           # 0.116 Test ID 12：輔已抓到 VIN dip（DUT 沒 reset）→ 不重跑 ARB
            if pwd:
                pass                                               # 12-09 PWRDIS：pattern 跑完才重開主機認碟（_pw_collect）
            elif self._arb_off:
                if self._nv is not None and self._nv.enabled:
                    self.log(f"第 {seq} 次 ARB 結束在 0 V（下電 case，DUT 沒電）→ 這次不認碟")
            else:
                self._nvme_kick(seq, self.ARB_PHASE.get(c["arb"]["chans"][0].get("tpl"), "ARB 結束後"),
                                max(0.0, dur + (self._nv.n["settle_s"] if self._nv else 0.0) - (time.time() - t_go)))
        else:
            prog("waiting", msg="已 arm（輔 → 主），等觸發")
        forced = False
        rev = self._rev_sync()                                     # 0.130 Test ID 11、0.137 Test ID 12：主 EXT 收輔 AUX OUT
        if not (hit if hit is not None else wait_trig(ms, tmo, self.stop_evt)):
            if self._strict():                                     # 0.141 Test ID 4／5：不強制擷取 → 缺資料（ARB 已重跑過）
                raise TriggerTimeout(f"ARB 跑 {n_run or 1} 次主都沒觸發" +
                                     ("（主 8208HD 沒收到輔 6104B AUX OUT：6104B AUX OUT ──BNC── 8208HD EXT 的線？）" if rev else "") +
                                     " → 這次缺資料（不強制擷取）")
            if not (arb_info and c.get("force_on_miss", True)):
                raise TriggerTimeout(f"等主觸發逾時 {tmo:g} s" + ("（ARB 跑完主都沒觸發）" if arb_info else ""))
            if rev:
                self.log(f"⚠ 第 {seq} 次：主 8208HD 沒收到輔 6104B AUX OUT 觸發（6104B 背板 AUX OUT ──BNC── 8208HD EXT 的線有接嗎？）"
                         "→ 主強制擷取；這次 DUT 有沒有 reset 不確定，之後的 case 主改回 RSTn ↓ 觸發")
            elif getattr(self, "_slave_own", None):
                self.log(f"第 {seq} 次：主 RSTn 沒觸發 = DUT 沒 reset（{self._arb_txt}）→ 主強制擷取（FRTR），輔用 VIN ↓ 觸發的波形照存")
            else:
                self.log(f"⚠ 第 {seq} 次：ARB 跑完 {tmo:g} s 內主沒觸發（{self._arb_txt}）→ 強制擷取（FRTR）並存波形")
            prog("waiting", msg="沒觸發 → 強制擷取")
            # 0.145（12-16 實機 Test ID 3 #96／#98：主 5 s/div、觸發點第 1.5 格 → FRTR 後還要收 42 s，只等 3 s 就判
            # 「強制擷取也沒完成」、整次沒存波形）→ 等觸發後那段收完（多留 30 %＋5 s，同輔 0.104）
            fw = max(FORCE_WAIT_S, posttrig_s(ms) * 1.3 + 5.0)
            if not self._force(ms, fw):
                raise TriggerTimeout(f"等主觸發逾時 {tmo:g} s，強制擷取（FRTR）{fw:.0f} s 內也沒完成")
            forced = True
        self._trig_how = "未觸發 → 強制擷取" if forced else "主觸發"
        if rev:
            self._trig_how = ("輔 VIN ↓ 觸發；主沒收到輔 AUX OUT（線？）→ 強制擷取" if forced else
                              "輔 VIN ↓ 觸發 → AUX OUT → 主 EXT 觸發（時間對齊）")
        elif getattr(self, "_slave_own", None):                   # 0.116 Test ID 12：輔 VIN ↓、主 RSTn ↓ 各自觸發
            self._trig_how = "輔 VIN ↓ 觸發；主 " + ("沒觸發（DUT 沒 reset）→ 強制擷取" if forced else "RSTn ↓ 觸發（DUT reset）")
        self._m_reset = None if rev else not forced               # rev：之後看主 RSTn 波形
        self._rev_hit = rev and not forced
        self._unsync = bool(getattr(self, "_slave_own", None)) and not self._rev_hit
        if rev and forced:
            self._rev_off = True
        t_trig = _dt.datetime.now()
        s_wait = SLAVE_WAIT_S
        if not forced and self._ramp_t1(seq) is not None:          # 12-08：Ramp down 輔觸發後要收到 VBUS 放電到 0 V
            # 0.104（12-10 實機：Ramp down 輔 2 s/div、觸發後 18 s，等 19 s 每次都判「輔沒觸發」→ 輔 .trc／P 沒存，
            # 但截圖其實整段都有）：HDO 慢擷取（Slow Acquisition）收完觸發後那段還要處理、旗標才出來 → 多留 30 %＋5 s
            pt = posttrig_s(ss)
            s_wait = max(SLAVE_WAIT_S, pt * 1.3 + 5.0) if pt > 0 else SLAVE_WAIT_S
        if forced:                                              # 0.145：主 FRTR → AUX OUT → 輔 EXT；慢時基輔也要收完觸發後那段
            pt = posttrig_s(ss)
            s_wait = pt * 1.3 + 2.0 if pt > 1.0 else 0.5
        s_ok = wait_trig(ss, s_wait, self.stop_evt)
        if not s_ok and not forced and s_wait > SLAVE_WAIT_S and wait_idle(ss, 10.0):
            s_ok = slave_done(ss)                               # 0.104：等完再確認一次（輔已停 = 有觸發收完）
        if not s_ok and forced:
            s_ok = self._force(ss, max(SLAVE_WAIT_S, posttrig_s(ss) * 1.3 + 5.0))
        if not s_ok:
            self.log(f"⚠ 第 {seq} 次：主已觸發但輔 {s_wait:g} s 內沒觸發（檢查 主 AUX OUT → 輔 EXT BNC、輔有沒有 arm）")
        prog("reading", last=t_trig.strftime("%H:%M:%S"))
        wait_idle(ms)
        if s_ok:
            wait_idle(ss)
        folder = os.path.join(self.run_dir, self._seq_folder(seq))
        os.makedirs(folder, exist_ok=True)
        pre = f"{seq:04d}_"
        wpre = pre + self._file_tag(seq)          # 0.099：波形檔／實圖／波形圖片帶 TID／Case／Loop（csv／json 等照舊 0001_）
        files, waves, raws, pngs, idn = [], {}, {}, {}, {}
        # 12-05 使用者：「抓波形是以上 P 都要顯示一起抓」→ 先讀 Pn（等示波器把這筆的量測算完），再截實圖，畫面上就有這次的 P 值
        pm_inst = self._pm_inst(seq, s_ok)
        # 0.136（12-15「實際波形 BUSPG／RSTn 可以 label vin 轉態觸發電壓嗎」）：先讀波形、算出 BUSPG／RSTn 轉態那一刻的 VIN，
        # 寫成示波器 Label，再截實圖（以前先截圖再讀波形）
        for role, ln in (("輔", ss), ("主", ms)):
            m = ln.model
            idn[m] = getattr(ln.dev, "idn", "") if ln.dev is not None else ""
            if m == ss.model and not s_ok:
                continue
            for ch, nm in c["chans"][m]:
                t, y, meta, raw = self._read_wave(ln, ch, nm, seq)
                waves[(m, ch)] = (t, y)
                raws[(m, ch)] = (raw, meta, nm)
        tlab = self._trip_labels(seq, waves, s_ok)
        if tlab:
            self._trip_labels_write(seq, tlab)
        for role, ln in (("輔", ss), ("主", ms)):
            m = ln.model
            pngs[m] = ln.call(lambda d: d.screen_png())
            p = os.path.join(folder, f"{wpre}{role}_{m}_實圖.png")
            with open(p, "wb") as f:
                f.write(pngs[m])
            files.append(p)
        if tlab:
            self._trip_labels_restore(tlab)
        # ---- 畫面：上下無縫實圖
        sp, mp = os.path.join(folder, f"{wpre}輔_{ss.model}_實圖.png"), os.path.join(folder, f"{wpre}主_{ms.model}_實圖.png")
        out = os.path.join(folder, f"{wpre}畫面_上下.png")
        trig_now, legend_now = self._stack_texts(seq, ms, ss)
        CP.save(out, "stack", sp, mp, right=trig_now + f"　#{seq}  {t_trig:%H:%M:%S}",
                legend=legend_now, slave_model=ss.model, master_model=ms.model,
                title=self._stack_title(ms, ss, s_ok))
        files.insert(0, out)
        fmt = c.get("fmt", {})
        # ---- 波形資料
        for (m, ch), (raw, meta, nm) in raws.items():
            role = "主" if m == ms.model else "輔"
            stem = os.path.join(folder, f"{wpre}{role}_{m}_C{ch}_{nm}")
            if fmt.get("trc", True):
                with open(stem + ".trc", "wb") as f:
                    f.write(raw)
                files.append(stem + ".trc")
            if fmt.get("csv", False):
                t, y = waves[(m, ch)]
                np.savetxt(stem + ".csv", np.column_stack([t, y]), delimiter=",", fmt="%.9g",
                           header=f"time_s,{nm}_{meta.get('vunit', 'V')}", comments="")
                files.append(stem + ".csv")
        if fmt.get("npz", False):
            for m, role in ((ms.model, "主"), (ss.model, "輔")):
                d = {f"t_C{ch}": waves[(mm, ch)][0] for (mm, ch) in waves if mm == m}
                d.update({f"y_C{ch}": waves[(mm, ch)][1] for (mm, ch) in waves if mm == m})
                if d:
                    p = os.path.join(folder, f"{wpre}{role}_{m}.npz")
                    np.savez_compressed(p, **d)
                    files.append(p)
        # ---- 報告圖（12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）
        from . import figs as FG
        from .report import _uniq_join
        # ---- 12-05 示波器 P 量測（CH1–CH11 Mean、CH9／CH10 Rise、Δ Time VIN → VBUS）：示波器值 ＋ PC 計算 → CSV，並標在波形圖上
        pm_rows = []
        try:
            pm_rows = self._pm_read(seq, t_trig, folder, pre, waves, s_ok, pm_inst)
            if pm_rows:
                files.append(os.path.join(folder, f"{pre}P量測.csv"))
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 P 量測失敗：{type(e).__name__}: {e}")
        try:
            FG.wave_png(waves, c["chans"], c.get("units") or {}, ss.model, ms.model, os.path.join(folder, f"{wpre}波形.png"),
                        title=f"#{seq}　{t_trig:%H:%M:%S}　{trig_now}", pm=self._pm_labels(pm_rows))
            files.append(os.path.join(folder, f"{wpre}波形.png"))
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次波形圖失敗：{type(e).__name__}: {e}")
        means = {}
        try:                                       # 12-04：主＋輔疊同一張（報告 Power On 圖）＋各通道最後 25 % 平均（Test Result 表）
            de0 = ((arb_info or {}).get("channels") or [{}])[0]
            ttl = f"#{seq}　" + (de0.get("case_label") or "") + f"　{t_trig:%H:%M:%S}"
            if getattr(self, "_unsync", False):
                ttl += "　（主 RSTn／輔 VIN ↓ 各自觸發，時間不對齊）"
            if getattr(self, "_combo_lim", None) is None:     # 整輪固定刻度（12-04：「每張圖位置不一樣」）
                self._combo_lim = self._combo_limits(ms, ss, waves)
            xl = self._combo_lim[0]
            if self._ramp_t1(seq) is not None or self._tid11_t(seq) is not None:
                # 12-08 Test ID 3（0.130 起含 Test ID 11）：輔時基每個 case 不一樣 → 時間照這次
                xl = self._scope_window(ms, ss) or xl
            FG.combined_png(waves, c["chans"], c.get("units") or {}, ss.model, ms.model,
                            os.path.join(folder, f"{wpre}波形_合併.png"), title=ttl,
                            xlim=xl, ylim=self._combo_lim[1])
            files.append(os.path.join(folder, f"{wpre}波形_合併.png"))
            means = FG.tail_means(waves, c["chans"])
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次合併波形圖失敗：{type(e).__name__}: {e}")
        means = self._means_from_scope(seq, means, pm_rows, waves)
        self._dc_design_log(seq, means)
        slew = self._vin_slew(seq, waves, s_ok)
        edge = self._wave_edges(seq, waves)                         # 12-10「全面檢查波形完整抓取」
        buspg = self._buspg_fall(seq, waves, s_ok)                  # 12-10 Test ID 10：UVLO PG 拉低
        if getattr(self, "_rev_hit", False):                         # 0.130／0.137：主在 VIN 掉下去那一刻觸發 → RSTn 有沒有掉 = DUT reset
            self._m_reset = self._rstn_dropped(waves)
            if getattr(self, "_rstn_mid_v", None) is not None:
                io_ = self._rstn_io()
                self.log(f"⚠ 第 {seq} 次 主 RSTn 掉到 {self._rstn_mid_v:.3f} V（在 VIL {io_['vil']:.2f}～VIH {io_['vih']:.2f} V 之間）"
                         "→ DUT 有沒有 reset 不確定")
        brown = self._brownout(seq, waves, s_ok)                    # 0.116 Test ID 12：VBUS 最低／反彈／回升、BUSPG、有沒有 reset
        trips = self._trip_volts(seq, waves, s_ok)                  # 0.116 Test ID 5：BUSPG／RSTn 拉 low／拉 high 觸發電壓
        pg_rst = self._pg_rst(seq, waves, s_ok)                     # 0.134 Test ID 3／4／5／10：BUSPG ↑ → RSTn ↑ Δt
        rstn = self._rstn_check(seq, waves, s_ok, trips)            # 0.140 RSTn H／L 對 VIH／VIL、VBUS → RSTn release／reset delay
        if trips:                                                   # 0.119：Reset 觸發放大圖（RSTn 轉態那一刻的 VBUS）
            de0 = ((arb_info or {}).get("channels") or [{}])[0]
            rp = self._reset_zoom(seq, waves, trips, folder, wpre, title=f"#{seq}　{de0.get('case_label') or ''}")
            if rp:
                files.append(rp)
        plp = self._plp_events(seq, waves, s_ok)                    # 0.116 MP5519 實測點（spec 對比表）
        if self._ramp_t1(seq) is not None and s_ok:                # 12-08：Ramp VIN 放大圖（slew）＋ Ramp down VBUS 放電
            try:
                named = {nm: waves[(m, ch)] for m in (ss.model, ms.model) for ch, nm in c["chans"].get(m, [])
                         if (m, ch) in waves and nm in ("VIN", "VBUS", "RSTn")}
                de0 = ((arb_info or {}).get("channels") or [{}])[0]
                zp = FG.ramp_zoom_png(named, slew, os.path.join(folder, f"{wpre}VIN_ramp放大.png"),
                                      title=f"#{seq}　{de0.get('case_label') or ''}", down=self._case_powers_off(seq), vbus=slew)
                if zp:
                    files.append(zp)
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 VIN ramp 放大圖失敗：{type(e).__name__}: {e}")
            if (slew or {}).get("falls"):                          # 12-09：Ramp down VIN／VBUS fall time 圖
                try:
                    named = {nm: waves[(ss.model, ch)] for ch, nm in c["chans"].get(ss.model, [])
                             if (ss.model, ch) in waves and nm in ("VIN", "VBUS")}
                    de0 = ((arb_info or {}).get("channels") or [{}])[0]
                    fp = FG.fall_png(named, slew["falls"], os.path.join(folder, f"{wpre}下電_fall_time.png"),
                                     title=f"#{seq}　{de0.get('case_label') or ''}　Ramp down fall time")
                    if fp:
                        files.append(fp)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 第 {seq} 次 fall time 圖失敗：{type(e).__name__}: {e}")
        if arb_info and getattr(self, "_arb_cfgs", None):
            try:
                x, acfg = self._arb_cfgs[0]
                de = arb_info["channels"][0]
                FG.arb_png(acfg, os.path.join(folder, f"{wpre}ARB波形.png"),
                           title=f"CH{x['ch']} {de.get('template_name', '')}　" + _uniq_join(
                               (f"Case {de['case']}" if de.get("case") else "", de.get("case_label", ""), de.get("sweep", ""))))
                files.append(os.path.join(folder, f"{wpre}ARB波形.png"))
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 ARB 波形圖失敗：{type(e).__name__}: {e}")
        # ---- 上／下電方向（決定要不要自動認碟）＋ 各 rail Rise／Fall／Δt 整理表（12-02 簡化：不再存 P 量測、時序圖、突波雜訊、規格判比）
        sq_rows = []
        try:
            wq = waves
            if getattr(self, "_unsync", False):                   # 0.116：主／輔不同步 → 跨台 Δt 沒意義，只算輔
                wq = {k: v for k, v in waves.items() if k[0] == ss.model}
            run_names = {}                                        # 0.117：這輪名稱（Test ID 13：輔 C4 = PWRDIS）
            for m_, pairs in (c.get("chans") or {}).items():
                base = list(NAMES_DEF.get(m_, []))
                for ch_, n_ in pairs:
                    if 1 <= int(ch_) <= len(base):
                        base[int(ch_) - 1] = n_
                run_names[m_] = base
            io_ = self._rstn_io()                                 # 0.140：RSTn 上電過 VIH、下電低於 VIL 算轉態
            sq_rows = SQ.analyze(wq, SQ.default_rails(self._vnom(seq), run_names or None,
                                                      logic_th={"RSTn": (io_["vih"], io_["vil"])}), ref=c.get("ref", "VIN"),
                                 direction="auto")
            dirn = SQ.direction_of(sq_rows)
        except Exception as e:  # noqa: BLE001
            dirn = ""
            self.log(f"⚠ 第 {seq} 次 rail 時序計算失敗：{type(e).__name__}: {e}")
        dtx = SQ.DIR_TXT.get(dirn, "")
        if sq_rows and self._sv4_kind(seq) == "rstn2":
            self.log(f"第 {seq} 次 第二張（RSTn ↓ {self._rstn2_tdiv() * 1e3:g} ms/div）：畫面只有 RSTn 前後，VIN 早就掉完"
                     " → 這張的 rail 時序不算進 Power Off 平均（rail_時序整理.csv）")
        elif sq_rows:
            self.rail_stats.add(sq_rows, seq)
            try:
                self.rail_stats.save_csv(os.path.join(self.run_dir, "rail_時序整理.csv"))
            except OSError as e:
                self.log(f"⚠ rail_時序整理.csv 寫入失敗：{e}")
        # ---- PJ2 設計對照圖（2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示）」）
        design_png = None
        if c.get("design_ref", True) and sq_rows:
            try:
                from . import designref as DR
                design_png = DR.png(os.path.join(folder, f"{wpre}PJ2設計對照.png"), waves, sq_rows,
                                    title=f"#{seq} {t_trig:%H:%M:%S}" + (f"　{dtx}" if dtx else ""),
                                    demo=any(getattr(getattr(ln, "dev", None), "sim", False) for ln in (ms, ss)))
                files.append(design_png)
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 PJ2 設計對照圖失敗：{type(e).__name__}: {e}")
        rail_spec = None                                          # 0.117：rail 實測點（報告 rail 實測／spec 對比表跨次彙整）
        if sq_rows and self._arb_on():
            try:
                from . import designref as DR
                vn = ((((self.cfg.get("arb") or {}).get("chans") or [{}])[0]).get("p") or {}).get("vin")
                dk = DR.dc_dut(vn)                                    # M.2 → PJ2、U.2 → EQ1
                if dk:
                    pts = DR.rail_points(sq_rows)
                    rail_spec = {"dut": dk, "dir": dirn, "rails": pts} if pts else None
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 rail 實測點失敗：{type(e).__name__}: {e}")
        # ---- 上電後自動 NVMe rescan（選用；背景執行，等結果再寫 summary）
        if not self._arb_on() and dirn == "up":
            self._nvme_kick(seq, "上電擷取後", max(self._nv.n["settle_s"] - (_dt.datetime.now() - t_trig).total_seconds(), 0.0)
                            if self._nv else 0.0)
        self._env_snap(seq)                                      # 0.143：溫箱 PV／SV、GL840（擷取完、認碟前）
        nvme_res = self._nvme_collect(seq, prog)
        info = {"seq": seq, "time": t_trig.isoformat(timespec="milliseconds"), "slave_triggered": s_ok,
                "idn": idn, "trig": trig_now, "gap_before": self._gap_note,
                "channels": {m: c["chans"][m] for m in c["chans"]}, "direction": dtx, "means": means, "slew": slew,
                "pmeas": pm_rows}
        if edge:
            info["edge"] = edge                                  # 12-10：畫面邊緣還在變的通道（可能沒抓完整）
        if buspg:
            info["buspg"] = buspg                                # 12-10 Test ID 10：BUSPG 拉高／拉低時間（相對 RSTn ↑）
        if brown:
            info["brownout"] = brown                             # 0.116 Test ID 12
        if trips:
            info["trips"] = trips                                # 0.116 Test ID 5
        if pg_rst:
            info["pg_rst"] = pg_rst                              # 0.134 BUSPG ↑ → RSTn ↑ Δt
        if rstn:
            info["rstn"] = rstn                                  # 0.140 RSTn VIH／VIL、release／reset delay（報告 RSTn 表）
        if tlab and tlab.get("vin_at"):
            info["vin_at"] = tlab["vin_at"]                      # 0.136 BUSPG／RSTn 轉態那一刻的 VIN（實圖 Label）
        if plp:
            info["plp"] = plp                                    # 0.116 MP5519 實測點（報告 spec 對比表）
        pwi = getattr(self, "_pw_i_last", None)
        if pwi and pwi.get("seq") == seq:
            info["pwrdis_i"] = pwi["res"]                        # 0.135 Test ID 13：PWRDIS 通道電流（N6705 讀回）
            self._pw_i_last = None
        if rail_spec:
            info["rail_spec"] = rail_spec                        # 0.117 rail 實測點（報告 rail 實測／spec 對比表；PJ2／EQ1）
        if getattr(self, "_unsync", False):
            info["sync"] = False                                 # 0.116：主／輔各自觸發，時間不對齊
        if arb_info:
            info["arb"] = arb_info
        if nvme_res is not None:
            info["nvme"] = {k: v for k, v in nvme_res.items() if k != "drives"}
            info["nvme"]["drives"] = nvme_res.get("drives", [])
        env_i = self._env_info(seq)
        if env_i:
            info["env"] = env_i                                  # 0.143：溫箱／GL840／SMART 多組溫度、AEN
        p = os.path.join(folder, f"{pre}info.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        files.append(p)
        self._summary(seq, t_trig, s_ok, folder, dtx, len(files))
        self._tid_row(seq, self._trig_how, folder)
        self._gap_note = ""
        self._auto_range(seq, {k: w for k, w in waves.items() if k not in self._bad_w}, s_ok)   # 12-07：每次擷取後自動 Auto scale（削頂／出畫面／太小的通道）
        self.log(f"✓ 第 {seq}{'' if n_tot <= 0 else f'/{n_tot}'} 次 {t_trig:%H:%M:%S}：存 {len(files)} 個檔 → {folder}"
                 + ("" if s_ok else "（輔未觸發）") + ("（未觸發 → 強制擷取）" if forced else "") + (f"；{dtx}" if dtx else ""))
        return {"forced": forced, "seq": seq, "N": n_tot, "time": t_trig.strftime("%H:%M:%S"), "folder": folder, "files": files,
                "stack": out, "pngs": {ss.model: sp, ms.model: mp}, "waves": waves, "slave_ok": s_ok, "direction": dirn,
                "rail_rows": self.rail_stats.rows(), "design_png": design_png, "pmeas": pm_rows,
                "nvme": getattr(self, "_nvme_last", None)}

    BASE_COLS = ["序號", "觸發時間", "方向", "觸發方式", "輔觸發", "檔案數", "資料夾", "備註"]
    ARB_COLS = ["ARB 通道", "ARB 範本", "ARB 掃描值", "ARB 參數"]

    def _head(self):
        return self.BASE_COLS + (self.ARB_COLS if self._arb_on() else []) + self._nvme_col_names() + self._env_col_names()

    def _summary(self, seq, t_trig, s_ok, folder, dtx, nfiles):
        path = os.path.join(self.run_dir, "summary.csv")
        if self._sum_cols is None:
            self._sum_cols = self._head()
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(self._sum_cols)
            self._flush_pending()
        d = {"序號": seq, "觸發時間": t_trig.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "輔觸發": "Y" if s_ok else "N",
             "方向": dtx, "觸發方式": self._trig_how, "檔案數": nfiles, "資料夾": os.path.basename(folder), "備註": self._gap_note}
        d.update(self._arb_cols())
        d.update(self._nvme_cols())
        d.update(self._env_cols(seq))
        with open(path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([d.get(k, "") for k in self._sum_cols])

    def _arb_cols(self):
        if not self._arb_on() or not getattr(self, "_arb_info", None):
            return {}
        chs = self._arb_info["channels"]
        par = "；".join(f"CH{x['ch']} " + " ".join(f"{k}={x[k]}" for k in x
                                                    if k not in ("template", "template_name", "sweep", "ch", "label", "shape",
                                                                 "duration_s", "repeat", "scpi")) for x in chs)
        chlab = "；".join(
            (f"CH{x['ch']}" + (f" {x['label']}" if x.get("label") else "")).strip() for x in chs)
        return {"ARB 通道": chlab,
                "ARB 範本": "；".join(x["template_name"] for x in chs),
                "ARB 掃描值": "；".join(f"CH{x['ch']} {x.get('sweep', '')}" for x in chs if x.get("sweep")), "ARB 參數": par}

    NVME_BASE_COLS = ["NVMe 數", "NVMe 裝置", "NVMe 型號", "NVMe 序號", "NVMe 容量", "NVMe 韌體", "NVMe BDF", "NVMe Link"]

    def _nvme_col_names(self):
        """summary.csv 的 NVMe 欄：啟用自動 rescan 才有（NVMe 數 = 認到幾顆）。"""
        return (self.NVME_BASE_COLS + list(NV.CSV_COLS)) if (self._nv is not None and self._nv.enabled) else []

    def _nvme_cols(self):
        res = getattr(self, "_nvme_last", None)
        if not isinstance(res, dict):
            return {}
        d = NH.rows_for_csv(res.get("drives") or [])
        d.update(NV.csv_cols(res))
        return d

    # ---- 0.143 溫度環境（⑤：溫箱 SU-221、GL840、NVMe SMART 多組溫度、AEN）
    def _env_snap(self, seq):
        """每個 case 讀一次溫箱 PV／SV、GL840 勾選通道（GUI env_fn）→ self._env_last；log 一行"""
        fn = getattr(self, "env_fn", None)
        if fn is None:
            return None
        try:
            e = dict(fn() or {})
        except Exception as ex:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次環境溫度讀取失敗：{type(ex).__name__}: {ex}")
            e = {}
        e["seq"] = seq
        self._env_last = e
        try:
            from .envcard import env_text
            txt = env_text(e)
        except Exception:  # noqa: BLE001
            txt = ""
        if txt:
            self.log(f"🌡 第 {seq} 次：{txt}")
        return e

    def _env_sel(self):
        return self.cfg.get("env") or {}

    def _env_col_names(self):
        """summary.csv 環境欄：溫箱 PV／SV（開始時溫箱連著）、GL840 勾選通道、SMART 勾選的各組溫度（自動認碟有開）"""
        e = self._env_sel()
        cols = ["溫箱 PV °C", "溫箱 SV °C"] if e.get("cham") else []
        cols += [f"GL840 {n} °C" for n in e.get("gl840") or []]
        if self._nv is not None and self._nv.enabled:
            cols += [NV.smart_temp_name(n) for _k, n in e.get("smart") or []]
        return cols

    def _env_cols(self, seq):
        e = self._env_sel()
        last = self._env_last if (self._env_last or {}).get("seq") == seq else {}
        d = {}
        if e.get("cham"):
            for k, c in (("cham_pv", "溫箱 PV °C"), ("cham_sv", "溫箱 SV °C")):
                v = last.get(k)
                d[c] = "" if v is None else v
        g = last.get("gl840") or {}
        for n in e.get("gl840") or []:
            v = g.get(n)
            d[f"GL840 {n} °C"] = "" if v is None else v
        res = getattr(self, "_nvme_last", None)
        if self._nv is not None and self._nv.enabled and isinstance(res, dict):
            d.update(NV.smart_temp_cols(res, e.get("smart")))
        return d

    def _env_info(self, seq):
        """info.json「env」：溫箱、GL840、SMART 勾選的各組溫度、WCTEMP／CCTEMP、AEN（沒有任何東西 → None）"""
        e = self._env_sel()
        last = self._env_last if (self._env_last or {}).get("seq") == seq else {}
        out = {k: last[k] for k in ("cham_pv", "cham_sv", "gl840", "t") if last.get(k) not in (None, {}, "")}
        res = getattr(self, "_nvme_last", None)
        h = (res or {}).get("health") or {} if isinstance(res, dict) else {}
        sm = h.get("smart") or {}
        if e.get("smart") and sm:
            out["smart"] = {n: sm.get(k) for k, n in e["smart"]}
        for k in ("wctemp", "cctemp"):
            if sm.get(k) is not None:
                out[k] = sm[k]
        if h.get("aen") is not None:
            out["aen"] = list(h["aen"])
        return out or None

    def _summary_miss(self, seq, msg):
        """ARB 跑完主沒觸發：summary 一列（沒有檔案）。欄位還沒定（第一次就沒觸發）→ 先暫存，等第一個有資料的一列一起寫"""
        d = {"序號": seq, "觸發時間": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "方向": "未觸發",
             "觸發方式": "未觸發（沒存波形）", "輔觸發": "N", "檔案數": 0, "備註": (msg + "；" + self._gap_note).strip("；")}
        d.update(self._arb_cols())
        self._env_snap(seq)                                      # 0.143：沒觸發也記這時的環境溫度
        if self._arb_on():
            self._nvme_collect(seq)
            d.update(self._nvme_cols())
        d.update(self._env_cols(seq))
        self._gap_note = ""
        self._pending.append(d)
        if self._sum_cols is not None:
            self._flush_pending()

    def _flush_pending(self, final=False):
        if not self._pending:
            return
        path = os.path.join(self.run_dir, "summary.csv")
        if self._sum_cols is None:
            if not final:
                return
            self._sum_cols = self._head()
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(self._sum_cols)
        with open(path, "a", newline="", encoding="utf-8") as f:
            for d in self._pending:
                csv.writer(f).writerow([d.get(k, "") for k in self._sum_cols])
        self._pending = []
