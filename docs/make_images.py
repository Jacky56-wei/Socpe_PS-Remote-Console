# -*- coding: utf-8 -*-
"""重產操作手冊與 README 用的截圖（示範模式，Linux 用 Xvfb 1920×1080）。

    Xvfb :9 -screen 0 1920x1080x24 &
    DISPLAY=:9 U2_TOOL_DIR=<Autotest_tool> python docs/make_images.py

輸出：docs/img/*.png（手冊）、screenshots/*.png（README）。每張都是真的開 GUI 後截圖，
卡片小圖用 widget 的實際座標裁切（不是手畫）。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
IMG = os.path.join(HERE, "img")
SHOTS = os.path.join(ROOT, "screenshots")


def _spin(app, s):
    t = time.time()
    while time.time() - t < s:
        app.update()
        time.sleep(0.02)


def _hide_harness_warn(app):
    """截圖腳本沒跑 mainloop：背景執行緒碰 Tk 會出現「main thread is not in main loop」（實際程式有 mainloop，不會）
    → 截圖前把這種警告藏起來，免得手冊上看起來像錯誤"""
    for lb in list((getattr(app, "bg_warn", None) or {}).values()):
        try:
            if "main loop" in str(lb.cget("text")):
                lb.pack_forget()
        except Exception:  # noqa: BLE001
            pass


def _grab(app, path, widget=None, pad=4):
    from PIL import ImageGrab
    app.update_idletasks()
    _spin(app, 0.3)
    _hide_harness_warn(app)
    app.update_idletasks()
    if widget is None:
        box = (0, 0, app.winfo_width(), app.winfo_height())
    else:
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        box = (max(0, x - pad), max(0, y - pad), x + widget.winfo_width() + pad, y + widget.winfo_height() + pad)
        top = widget.winfo_toplevel()                 # 0.144：卡片比視窗長（捲動區）→ 只截視窗內看得到的部分，不要黑邊
        tx, ty = top.winfo_rootx(), top.winfo_rooty()
        box = (max(box[0], tx), max(box[1], ty), min(box[2], tx + top.winfo_width()), min(box[3], ty + top.winfo_height()))
    ImageGrab.grab(bbox=box, xdisplay=os.environ.get("DISPLAY")).save(path)
    print("→", os.path.relpath(path, ROOT))


def _card(app, key):
    """FoldCard 整張（標題＋內容）"""
    f = app.folds[key]
    return f if hasattr(f, "winfo_rootx") else f.get("frame")


def _app(demo=True):
    from scope_wave_saver.gui import WaveSaverUI, set_sim_window
    set_sim_window(-8, 10)            # 上電、下電整段都在畫面內 → rail 整理表每條都有 Rise／Fall／Δt
    app = WaveSaverUI(demo=demo, layout="-", settings="-")
    _spin(app, 2.0)
    return app


def _wait_cap(app, timeout=120):
    t = time.time()
    _spin(app, 1.0)
    while app.cap is not None and app.cap.running and time.time() - t < timeout:
        _spin(app, 0.2)
    _spin(app, 1.0)


def _report_shot(run_dir):
    """報告.html 摘要頁截圖（要有 google-chrome；沒有就略過）"""
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    rep = os.path.join(run_dir, "報告.html")
    if not chrome or not os.path.isfile(rep):
        print("（略過 HTML 報告截圖：沒有 chrome 或沒有報告）")
        return
    import subprocess
    from PIL import Image
    tmp = os.path.join(run_dir, "_shot.png")
    subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", f"--screenshot={tmp}", "--window-size=1300,1100",
                    "file://" + os.path.abspath(rep)], capture_output=True, timeout=60)
    if os.path.isfile(tmp):
        Image.open(tmp).crop((0, 0, 1300, 1000)).save(os.path.join(IMG, "10_HTML報告.png"))
        shutil.copyfile(os.path.join(IMG, "10_HTML報告.png"), os.path.join(SHOTS, "report_html.png"))
        print("→ docs/img/10_HTML報告.png、screenshots/report_html.png")


def nvme_shot():
    """0.147：只重產 ④ 自動認碟那張（繼電器列旁邊多標 CH3 = DUT VIN 來源）；同 main() 第 3 步開頭"""
    app = _app()
    app.v["folder"].set(tempfile.mkdtemp(prefix="sws_doc_"))
    app.v["nvme_on"].set(True)
    app._nvme_toggle()
    _spin(app, 1.5)
    app._apply_fold(fold="arb")
    _spin(app, 0.5)
    _grab(app, os.path.join(IMG, "05_自動認碟.png"), _card(app, "nvme_cfg"))
    app._quit()


def tid7_shots():
    """0.144 Test ID 7 Noise on VIN：② Test ID 按鈕列（含 Test ID 7）＋ Test ID 7 參數、注入說明、case 表；① T3AFG 已連線"""
    app = _app()
    _grab(app, os.path.join(IMG, "02_ARB_TestID.png"), _card(app, "arb"))
    app._pick_tpl("SV7")
    _spin(app, 1.5)                                   # 選 Test ID 7 才連 T3AFG（示範 = 模擬）
    _grab(app, os.path.join(IMG, "17_TestID7_Noise.png"), _card(app, "arb"))
    _grab(app, os.path.join(IMG, "18_T3AFG連線.png"), app.rows["T3AFG"].dot.master.master.master)   # ① 狀態列（含 T3AFG）
    app._pick_ch(1)                                   # 實機 ② 輸出通道 CH1（N6705 CH1 → relay CH3 NC）
    _spin(app, 0.5)
    wwin = app.show_wiring()                          # 0.146：Test ID 7 M.2 接線圖（VIN 主機板供電、T3AFG → AC ripple board）
    _spin(app, 1.2)
    _grab(app, os.path.join(IMG, "19_TestID7_接線圖.png"), wwin)
    wwin.destroy()
    app._quit()


def _right_on():
    """0.117 起右半部拿掉（gui.RIGHT_PANE = False）→ 右欄那幾張舊圖不重產（手冊標「0.117 起畫面上不顯示」）"""
    from scope_wave_saver import gui as G
    return bool(getattr(G, "RIGHT_PANE", True))


def main():
    os.makedirs(IMG, exist_ok=True)
    os.makedirs(SHOTS, exist_ok=True)
    out = tempfile.mkdtemp(prefix="sws_doc_")
    # 1. 總覽（Test ID 3）
    app = _app()
    _grab(app, os.path.join(IMG, "01_總覽.png"))
    _spin(app, 1.0)                                   # 等 N6705 讀回模組型號（CH 按鈕）
    _grab(app, os.path.join(IMG, "04_觸發擷取.png"), _card(app, "trig"))
    _grab(app, os.path.join(IMG, "09_工具列.png"), app.btn_arb.master)
    # 2. 自訂 ARB：User Defined 點表
    app._pick_tpl("CUSTOM")
    _spin(app, 0.5)
    app.arb_panel.pick_shape("ONOFFON")
    _spin(app, 0.3)
    app.arb_panel.pick_shape("UDEF")
    _spin(app, 0.6)
    _grab(app, os.path.join(IMG, "03_ARB_自訂.png"), _card(app, "arb"))
    _grab(app, os.path.join(SHOTS, "ui_arb_custom.png"))
    # 3. 自動認碟：啟用 → ARB＋擷取（自訂 ARB 跑 2 次，第 2 次模擬降速）
    app._nvme_sim_seq = "ok,down_speed"
    app.v["folder"].set(out)
    app.v["nvme_on"].set(True)
    app._nvme_toggle()
    _spin(app, 1.5)
    app._apply_fold(fold="arb")
    _spin(app, 0.5)
    _grab(app, os.path.join(IMG, "05_自動認碟.png"), _card(app, "nvme_cfg"))
    app._apply_fold(unfold="arb")
    app.start_arb_capture(loops=2)
    _wait_cap(app)
    if _right_on():
        _grab(app, os.path.join(IMG, "06_擷取結果_認碟.png"), app.right_stack)
    _grab(app, os.path.join(SHOTS, "ui_arb_nvme.png"))
    app._quit()
    # 4. Test ID 11 跑完（主畫面）
    app = _app()
    app.v["folder"].set(out)
    app._pick_tpl("SV11")
    app.v["arb_SV11_t"].set("10/20/30")
    _spin(app, 0.6)
    w = app._case_edit(1)                             # 雙擊 case 2 → 編輯這個 case 的 ARB
    pass                                              # 對話框自己的大小（1400×960）
    _spin(app, 1.0)
    _grab(app, os.path.join(IMG, "11_case_ARB編輯.png"), w)
    w.destroy()
    app._nvme_sim_seq = "ok,ok,drop"
    app.v["nvme_on"].set(True)
    app._nvme_toggle()
    _spin(app, 1.5)
    app.v["arb_SV11_off"].set("0.2s")
    _spin(app, 0.5)
    app.start_arb_capture(loops=1)
    _wait_cap(app)
    _grab(app, os.path.join(SHOTS, "ui_main.png"))
    if not _right_on():                               # 0.117：連線接線圖操作說明視窗
        wwin = app.show_wiring()
        _spin(app, 1.2)
        _grab(app, os.path.join(IMG, "16_連線接線圖操作說明.png"), wwin)
        wwin.destroy()
        run_dir = app.cap.run_dir
        app._quit()
        _report_shot(run_dir)
        return _tail(out)
    _grab(app, os.path.join(IMG, "12_波形檢視.png"), _card(app, "shots"))
    import numpy as np                                # 12-03 PJ2 設計對照圖（原圖；用上電的示範波形，才有時序虛線）
    from scope_wave_saver import designref as DR, sequencing as SQ
    from scope_wave_saver.lecroy import sim_waves
    w = {}
    for m in ("8208HD", "6104B"):
        for ch, tw in sim_waves(m, t0=-8e-3, t1=10e-3, rng=np.random.default_rng(1), direction="up").items():
            w[(m, ch)] = tw
    DR.png(os.path.join(IMG, "14_PJ2設計對照.png"), w, SQ.analyze(w, direction="up"), title="#1 上電", demo=True)

    app._pick_view("設計")
    _spin(app, 0.8)
    _grab(app, os.path.join(IMG, "15_PJ2設計對照_UI.png"), _card(app, "shots"))
    app._pick_view("波形")
    _spin(app, 0.3)
    app.wave.mode.set("疊圖")
    app.wave.redraw()
    _spin(app, 0.5)
    _grab(app, os.path.join(IMG, "13_波形檢視_疊圖.png"), app.wave)
    app.wave.mode.set("分軌")
    app.wave.redraw()
    run_dir = app.cap.run_dir
    app._quit()
    _report_shot(run_dir)
    return _tail(out)


def _tail(out):
    tid7_shots()                                      # 0.144：② Test ID 按鈕列、Test ID 7
    # 4b. 只擷取 4 次（上電、下電交替）→ 各 rail Rise／Fall／Δt 整理表（0.117 起右欄拿掉 → 不重產）
    if _right_on():
        app = _app()
        app.v["folder"].set(out)
        app.start_capture(count=4)
        _wait_cap(app)
        _grab(app, os.path.join(IMG, "08_rail時序整理.png"), _card(app, "railt"))
        _grab(app, os.path.join(SHOTS, "ui_rail_table.png"))
        app._quit()
    # 5. 實機模式、儀器沒接：① 顯示斷線＋原因並背景重試
    app = _app(demo=False)
    _spin(app, 3.0)
    _grab(app, os.path.join(IMG, "07_實機未連線.png"), app.body.conn.master)
    app._quit()
    shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    main()
