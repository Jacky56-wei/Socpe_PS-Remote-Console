# -*- coding: utf-8 -*-
"""0.143（12-16 使用者：「這個 Ui 把 su221，gl840，smart 溫度，AEN/Warn 值全共用到所有測試內，計畫 4 corner 測試（溫度 0/25/38/50）」
「Abnormal vin with 4 corner」「GL840 開 10ch 就可以」「要能輸入溫度通道名」「Smart 溫度可以參 all in test 可開多組 smart」）
不用畫面的部分：SMART 多組溫度／SSSTC 廠商溫度／WCTEMP／AEN 解析與讀法、summary.csv 環境欄、報告環境表與 WARN。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/test_env_4corner.py
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scope_wave_saver import nvmecheck as NV  # noqa: E402
from scope_wave_saver import nvmehost as NH  # noqa: E402

SMART_JSON = json.dumps({"critical_warning": 0, "temperature": 318, "temperature_sensor_1": 316,
                         "temperature_sensor_2": 323, "temperature_sensor_3": 0, "media_errors": 0,
                         "num_err_log_entries": 5, "warning_temp_time": 0, "critical_comp_time": 0})


class FakeHost:
    """測試主機：記下送的指令，依指令回假輸出"""

    def __init__(self, win=False, vendor_out="3400000000000000\n2c000000\n2d000000\n\n\n\n\n\n\n", dmesg=""):
        self.is_windows = win
        self.cmds = []
        self.vendor_out, self.dmesg = vendor_out, dmesg
        self.link = object()

    def run(self, cmd, timeout=30):
        self.cmds.append(cmd)
        if "id-ctrl" in cmd:
            return 0, json.dumps({"wctemp": 348, "cctemp": 358}), ""
        if "async event" in cmd:
            return 0, self.dmesg, ""
        if "smart-log" in cmd:
            out = SMART_JSON
            if NH.VT_MARK in cmd:
                out += "\n" + NH.VT_MARK + "\n" + self.vendor_out
            return 0, out, ""
        return 0, "", ""


class SmartTemps(unittest.TestCase):
    def test_parse_json_text(self):
        t = NH.parse_smart_temps(SMART_JSON)
        self.assertEqual((t["temp"], t["s1"], t["s2"], t["s3"]), (45, 43, 50, None))   # 0 = 沒實作 → 空
        txt = "temperature : 45 °C (318 K)\nTemperature Sensor 1           : 43 °C (316 K)\n"
        t2 = NH.parse_smart_temps(txt)
        self.assertEqual((t2["temp"], t2["s1"], t2["s2"]), (45, 43, None))
        h = NH.parse_smart_health(SMART_JSON)
        self.assertEqual((h["temp"], h["s2"], h["err_log"]), (45, 50, 5))
        self.assertEqual(NH.SMART_T_KEYS[:2] + NH.SMART_T_KEYS[9:11], ["temp", "s1", "soc", "nand0"])   # 同 All in Test 列序

    def test_vendor_shell_and_parse(self):
        sh = NH.vendor_shell("/dev/nvme0")
        self.assertEqual(sh.count("--opcode=0xF2"), 18)                  # 9 個指令 × （直接、sudo -n）
        self.assertIn("--cdw10=0x2 --cdw12=0x26", sh)                    # SoC
        self.assertIn("--cdw13=0x7", sh)                                 # NAND CH7
        v = NH.parse_vendor("3400000000000000\n2c000000\nff7f\n")
        self.assertEqual((v["soc"], v["nand0"], v["nand1"], v["nand7"]), (52, 44, None, None))   # 32767 不合理 → 空

    def test_attach_smart_vendor_only_when_ticked(self):
        h = FakeHost()
        d = [{"dev": "/dev/nvme0n1"}]
        NH.attach_smart(h, d)
        self.assertFalse(any("0xF2" in c for c in h.cmds))              # 沒勾 SoC／NAND → 不送廠商指令
        self.assertNotIn("soc", d[0]["smart_h"])
        self.assertEqual((d[0]["smart_h"]["wctemp"], d[0]["smart_h"]["cctemp"]), (75, 85))
        h2 = FakeHost()
        d2 = [{"dev": "/dev/nvme0n1"}]
        NH.attach_smart(h2, d2, vendor=True)
        sm = d2[0]["smart_h"]
        self.assertEqual((sm["temp"], sm["s1"], sm["soc"], sm["nand0"], sm["nand1"]), (45, 43, 52, 44, 45))
        self.assertEqual(sum("smart-log" in c for c in h2.cmds), 1)       # 一次往返
        hw = FakeHost(win=True)
        dw = [{"dev": "/dev/nvme0n1"}]
        NH.attach_smart(hw, dw, vendor=True)
        self.assertFalse(any("0xF2" in c for c in hw.cmds))             # Win11 不送

    def test_wctemp_read_once_per_link(self):
        h = FakeHost()
        NH._TH_CACHE.clear()
        for _ in range(3):
            NH.attach_smart(h, [{"dev": "/dev/nvme0n1"}])
        self.assertEqual(sum("id-ctrl" in c for c in h.cmds), 1)

    def test_sim_host(self):
        d = [{"dev": "/dev/nvme0n1"}]
        NH.attach_smart(NH.SimHost(), d, vendor=True)
        self.assertEqual((d[0]["smart_h"]["temp"], d[0]["smart_h"]["soc"]), (38, 52))


class Aen(unittest.TestCase):
    def test_decode_and_new_only(self):
        self.assertEqual(NH.aen_decode("00010300"), "Error status：Persistent internal error（log page 0x01，0x00010300）")
        self.assertEqual(NH.aen_decode("0x00020001"), "SMART／Health status：info 0x00（log page 0x02，0x00020001）")
        self.assertEqual(NH.aen_decode("00030002"), "Notice：info 0x00（log page 0x03，0x00030002）")
        lines = ("[  10.1] nvme nvme0: async event result 00030002\n"
                 "[  12.5] nvme nvme1: async event result 00020001\n")
        h = FakeHost(dmesg=lines)
        NH._AEN_SEEN.clear()
        d = [{"dev": "/dev/nvme0n1"}]
        NH.attach_aen(h, d)
        self.assertEqual(d[0]["aen"], ["Notice：info 0x00（log page 0x03，0x00030002）"])  # 只列這顆
        d2 = [{"dev": "/dev/nvme0n1"}]
        NH.attach_aen(h, d2)
        self.assertEqual(d2[0]["aen"], [])                              # 同一條連線：已列過的不重複
        dw = [{"dev": "/dev/nvme0n1"}]
        NH.attach_aen(FakeHost(win=True), dw)
        self.assertIsNone(dw[0]["aen"])
        ds = [{"dev": "/dev/nvme0n1"}]
        NH.attach_aen(NH.SimHost(), ds)
        self.assertEqual(ds[0]["aen"], [])


class CheckCols(unittest.TestCase):
    def _res(self, aen=None, temp=45, wc=75):
        return {"result": "OK", "found": 1, "drives": [], "attempts": 1,
                "health": {"aer": {"corr": 0, "nonfatal": 0, "fatal": 0}, "aen": aen,
                           "smart": {"crit_warn": 0, "media_err": 0, "err_log": 5, "warn_temp": 0, "crit_temp": 0,
                                     "temp": temp, "s1": 43, "soc": 52, "wctemp": wc, "cctemp": 85}}}

    def test_cols(self):
        c = NV.csv_cols(self._res(aen=["Notice info 0x03（log 0x01）"]))
        self.assertEqual((c["WCTEMP °C"], c["CCTEMP °C"]), (75, 85))
        self.assertIn("Notice", c["AEN"])
        self.assertEqual(NV.csv_cols(self._res(aen=[]))["AEN"], "無")
        self.assertEqual(NV.csv_cols(self._res(aen=None))["AEN"], "")
        self.assertEqual(NV.CSV_COLS[-3:], ("WCTEMP °C", "CCTEMP °C", "AEN"))
        self.assertEqual(NV.HEALTH_COLS[0], "AER corr")                   # AER／SMART 表欄位位置不動

    def test_smart_temp_cols(self):
        sel = [["temp", "SSD 溫度 (SMART)"], ["s1", "SMART 感測器 1"], ["soc", "SoC"], ["nand3", "NAND CH3"]]
        c = NV.smart_temp_cols(self._res(), sel)
        self.assertEqual(c, {"SSD 溫度 (SMART) °C": 45, "SMART 感測器 1 °C": 43, "SMART SoC °C": 52, "SMART NAND CH3 °C": ""})

    def test_warn_extra(self):
        self.assertIn("SMART 45 °C（WCTEMP 75／CCTEMP 85）", NV.warn_extra(self._res()["health"]))
        self.assertIn("⚠ SMART 80 °C", NV.warn_extra(self._res(temp=80)["health"]))
        self.assertIn("⚠ AEN ×1", NV.warn_extra(self._res(aen=["Notice"])["health"]))

    def test_vendor_flag_passed(self):
        self.assertTrue(NV.norm_cfg({"vendor_temps": True})["vendor_temps"])
        seen = {}

        def fake_attach(host, drives, vendor=False):
            seen["vendor"] = vendor
            return drives
        with mock.patch.object(NH, "attach_smart", fake_attach), \
                mock.patch.object(NH, "rescan", lambda *a, **k: None), \
                mock.patch.object(NH, "list_drives", lambda h: [{"dev": "/dev/nvme0n1", "link": "32GT/s x4"}]), \
                mock.patch.object(NH, "attach_aer", lambda h, d: d), mock.patch.object(NH, "attach_aen", lambda h, d: d):
            NV.run_check(object(), {"vendor_temps": True, "timeout_s": 0.1}, sleep=lambda s: None)
        self.assertTrue(seen["vendor"])


class CaptureEnvCols(unittest.TestCase):
    def _cap(self, sel, nv_on=True):
        from scope_wave_saver.capture import Capture
        c = Capture.__new__(Capture)
        c.cfg = {"env": sel}
        c.log = lambda *a, **k: None
        c._nv = type("N", (), {"enabled": nv_on})()
        c._env_last = None
        c._nvme_last = CheckCols()._res(aen=["Notice info 0x03（log 0x01）"])
        c.env_fn = lambda: {"cham_pv": 24.8, "cham_sv": 25.0, "gl840": {"PLP_CAP": 27.3, "Controller": None}}
        return c

    def test_cols_and_info(self):
        sel = {"cham": True, "gl840": ["PLP_CAP", "Controller"], "smart": [["temp", "SSD 溫度 (SMART)"], ["soc", "SoC"]]}
        c = self._cap(sel)
        self.assertEqual(c._env_col_names(), ["溫箱 PV °C", "溫箱 SV °C", "GL840 PLP_CAP °C", "GL840 Controller °C",
                                              "SSD 溫度 (SMART) °C", "SMART SoC °C"])
        c._env_snap(3)
        d = c._env_cols(3)
        self.assertEqual((d["溫箱 PV °C"], d["GL840 PLP_CAP °C"], d["GL840 Controller °C"], d["SSD 溫度 (SMART) °C"],
                          d["SMART SoC °C"]), (24.8, 27.3, "", 45, 52))
        self.assertEqual(c._env_cols(4)["溫箱 PV °C"], "")             # 別的 case 的讀值不拿來用
        info = c._env_info(3)
        self.assertEqual((info["cham_pv"], info["smart"]["SoC"], info["wctemp"], info["aen"]),
                         (24.8, 52, 75, ["Notice info 0x03（log 0x01）"]))

    def test_no_env(self):
        c = self._cap({}, nv_on=False)
        c.env_fn = None
        self.assertEqual(c._env_col_names(), [])
        self.assertIsNone(c._env_snap(1))
        self.assertEqual(c._env_cols(1), {})


class ReportEnv(unittest.TestCase):
    def test_env_table_and_warns(self):
        from scope_wave_saver import report as RP
        head = ["序號", "NVMe 觸發", "AER corr", "AER nonfatal", "AER fatal", "SMART ME", "SMART EL", "AER／SMART",
                "WCTEMP °C", "CCTEMP °C", "AEN", "溫箱 PV °C", "GL840 PLP_CAP °C", "SSD 溫度 (SMART) °C"]
        rows = [["1", "上電", "0", "0", "0", "0", "5", "✔｜SMART 45 °C（WCTEMP 75／CCTEMP 85）", "75", "85", "無", "24.8", "27.3", "45"],
                ["2", "上電", "0", "0", "0", "0", "5", "✔｜⚠ SMART 80 °C（WCTEMP 75／CCTEMP 85）", "75", "85",
                 "Notice info 0x03（log 0x01）", "25.1", "27.9", "80"]]
        t = RP.env_table(head, rows)
        self.assertIsNotNone(t)
        title, th, tr, _o = t
        self.assertIn("環境溫度", title)
        self.assertEqual(th, ["序號", "條件", "WCTEMP", "CCTEMP", "溫箱 PV", "GL840 PLP_CAP", "SSD 溫度 (SMART)", "AEN"])
        self.assertEqual(tr[0][-1], "無")
        self.assertTrue(tr[1][-1].startswith("⚠ Notice"))
        idx = {h: i for i, h in enumerate(head)}
        col = lambda r, n: r[idx[n]] if n in idx else ""  # noqa: E731
        w = RP._health_warns(rows, col)
        self.assertNotIn("1", w)
        self.assertTrue(any("AEN" in x for x in w["2"]) and any("WCTEMP" in x for x in w["2"]))

    def test_no_env_columns(self):
        from scope_wave_saver import report as RP
        self.assertIsNone(RP.env_table(["序號", "NVMe 判定"], [["1", "OK"]]))


class EnvText(unittest.TestCase):
    def test_parse_and_text(self):
        from scope_wave_saver.envcard import parse_temps, env_text, TEMPS_DEF, TEMPS_OLD_DEF, GL840_N
        self.assertEqual(parse_temps(TEMPS_OLD_DEF), [0.0, 25.0, 38.0, 50.0])  # 12-16：4 corner（勾啟動溫箱環溫測試時填）
        self.assertEqual(parse_temps(TEMPS_DEF), [25.0])                      # 0.174：預設同 PLP-MISC-IO-Lite
        self.assertEqual(parse_temps("0, 25、38 °C"), [0.0, 25.0, 38.0])
        self.assertEqual(GL840_N, 20)                                         # 0.174：跟 Lite／All in Test 同一份 20 ch
        t = env_text({"cham_pv": 24.8, "cham_sv": 25.0, "gl840": {"PLP_CAP": 27.34, "NAND": None}})
        self.assertEqual(t, "溫箱 PV 24.8 °C（SV 25）；GL840 PLP_CAP 27.3、NAND — °C")
        self.assertEqual(env_text({}), "")

    def test_check_temps(self):
        """同 Lite plpenv.parse：寫錯的字、超出 -60～150 °C → 不能開始"""
        from scope_wave_saver.envcard import check_temps
        self.assertEqual(check_temps("0/25/38/50"), ([0.0, 25.0, 38.0, 50.0], ""))
        self.assertEqual(check_temps(" 25 °C"), ([25.0], ""))
        self.assertEqual(check_temps(""), ([], ""))
        self.assertIn("寫錯", check_temps("25/abc")[1])
        self.assertIn("-60～150", check_temps("0/200")[1])

    def test_rows_merge_and_dups(self):
        """通道設定：存檔不足補預設、多的丟掉；勾選的名稱重複 → 不給存（同 Lite ChannelDlg）"""
        from scope_wave_saver.envcard import dup_names, merge_rows
        dfl = [("A", "K", "", True), ("B", "T", "", False), ("C", "K", "", True)]
        r = merge_rows('[{"en": false, "name": "X", "tc": "J"}]', dfl)
        self.assertEqual(r, [{"en": False, "name": "X", "tc": "J"}, {"en": False, "name": "B", "tc": "T"},
                             {"en": True, "name": "C", "tc": "K"}])
        self.assertEqual(len(merge_rows("not json", dfl)), 3)
        self.assertEqual(dup_names([{"en": True, "name": "N"}, {"en": True, "name": "N"}, {"en": False, "name": "N"}]), ["N"])
        self.assertEqual(dup_names([{"en": True, "name": ""}, {"en": True, "name": "CH2"}]), [])
        self.assertEqual(dup_names([{"en": True, "name": ""}, {"en": True, "name": "CH1"}]), ["CH1"])


if __name__ == "__main__":
    unittest.main()
