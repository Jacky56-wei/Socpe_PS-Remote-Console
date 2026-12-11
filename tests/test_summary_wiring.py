# -*- coding: utf-8 -*-
"""0.124（2026-12-11 使用者：「接線圖也要附到 html 內」→ 問放哪裡 → 選「摘要頁表頭下方」：一打開就看得到）
接線圖原本只在收合的「完整證據附錄」→「測試環境照片」第一張。→ 摘要頁表頭（標題＋判定、DUT 那一行）下面也放同一張；
附錄照舊；write_summary 產生的其他內容一個字都不動（CSS、段落順序、表格、收合、列印）。"""
from __future__ import annotations

import base64
import csv
import json
import os
import shutil
import tempfile
import unittest

from scope_wave_saver import tooldir as _TD

_TD.setup()                                   # 找到 Autotest_tool（U2_TOOL_DIR／預設位置）→ 加進 sys.path，才 import 得到 u2core

SVG = ("<svg xmlns='http://www.w3.org/2000/svg' width='1240' height='620'>"
       "<text x='10' y='20'>N6705C CH1 → VIN · 8208HD MASTER · 6104B SLAVE</text></svg>")
PAGE = "Dual Scope ＋ N6705 · Test ID 10 Voltage margin（依本輪設定自動產生）"


class SummaryWiringTest(unittest.TestCase):
    def setUp(self):
        from u2core import envphoto as EP
        EP.clear()
        EP.clear_wiring()
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.addCleanup(EP.clear_wiring)

    def _mk(self, wiring=True, name="TestID10_Voltage margin_PJ2_960GB_A1_20261211_2"):
        from scope_wave_saver import wiringspec as WS
        d = os.path.join(self.base, name)
        os.makedirs(d)
        with open(os.path.join(d, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump({"start": "2026-12-11 11:31:31", "test_id": 10, "arb": {"name": "Test ID 10 · Voltage margin"},
                       "dut_manual": {"model": "PJ2", "cap": "960GB", "pcba_rev": "A1"},
                       "wiring": {"page": PAGE, "when": "2026-12-11 11:31:30"}}, f, ensure_ascii=False)
        with open(os.path.join(d, "summary.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["序號", "觸發方式", "NVMe 判定"])
            w.writerow(["1", "主觸發", "OK"])
        if wiring:
            WS.save(d, SVG)
        return d

    @staticmethod
    def _summary(doc):
        i = doc.index("<article id=\"report-summary\">")
        return doc[i:doc.index("</article>", i)]

    def test_wiring_under_summary_header(self):
        from scope_wave_saver import report as RP
        doc = open(RP.build(self._mk()), encoding="utf-8").read()
        sm = self._summary(doc)
        i_fig = sm.find("<h2>接線圖</h2><figure class='tblimg' id='sum-wiring'>")
        self.assertGreater(i_fig, 0)
        self.assertLess(sm.find("<div class='sum-top'>"), i_fig)                 # 標題＋判定之後
        self.assertLess(sm.find("<p class='sum-meta'>"), i_fig)                  # DUT／時間那一行之後
        self.assertGreater(sm.find("<h2>結果</h2>"), i_fig)                      # 結論、結果之前（一打開就看得到）
        cap = "接線確認圖（" + PAGE + "；未經接線確認對話框 2026-12-11 11:31:30）"
        self.assertIn(f"<figcaption>{cap}</figcaption>", sm)
        b64 = sm.split("data:image/svg+xml;base64,", 1)[1].split("'", 1)[0]
        self.assertEqual(base64.b64decode(b64).decode("utf-8"), SVG)              # 跟資料夾的接線圖.svg 同一張
        ev = doc[doc.index("<details id='report-evidence'>"):]
        self.assertIn("<figure class='wiring'>", ev)                               # 附錄「測試環境照片」照舊
        self.assertIn(cap, ev)
        self.assertEqual(doc.count("id='sum-wiring'"), 1)

    def test_rebuild_no_duplicate(self):
        from scope_wave_saver import report as RP
        d = self._mk()
        RP.build(d)
        out = RP.build(d)                                                          # 「📄 匯出 HTML」重產
        self.assertEqual(open(out, encoding="utf-8").read().count("id='sum-wiring'"), 1)
        self.assertFalse(RP.summary_wiring(out, "Dual Scope ＋ N6705"))           # 已經插過 → 不再插
        self.assertFalse(os.path.exists(out + ".tmp"))

    def test_no_wiring_svg_no_figure(self):
        """0.117 以前的 run（資料夾沒有接線圖.svg）→ 摘要不放、也不放別輪的圖"""
        from scope_wave_saver import report as RP
        RP.build(self._mk(name="TestID10_Voltage margin_PJ2_960GB_A1_20261211"))   # 先產一輪有接線圖的
        doc = open(RP.build(self._mk(wiring=False)), encoding="utf-8").read()
        self.assertNotIn("sum-wiring", doc)
        self.assertNotIn("<h2>接線圖</h2>", doc)

    def test_only_inserts_nothing_else_changes(self):
        """write_summary 寫出的內容（CSS、段落、表格、收合、列印鈕）一個字都不動，只多一段接線圖"""
        from u2core import envphoto as EP
        from u2core import htmlreport as HR
        from scope_wave_saver import report as RP
        EP.set_wiring(PAGE, SVG, confirmed=False, when="t")
        p = os.path.join(self.base, "r.html")
        HR.write_summary(p, "Test ID 10 · 25 °C", page="Dual Scope ＋ N6705", verdict="PASS",
                         header=[("⓪ Test ID", [("Test ID 10", "Voltage margin")])],
                         tables=[("結果", ["#", "判定"], [["1", "PASS"]], {"verdict_col": 1})], embed=True)
        before = open(p, encoding="utf-8").read()
        self.assertTrue(RP.summary_wiring(p, "Dual Scope ＋ N6705"))
        after = open(p, encoding="utf-8").read()
        i = after.index("\n<h2>接線圖</h2>")
        j = after.index("</figure>", i) + len("</figure>")
        self.assertEqual(after[:i] + after[j:], before)
        for k in ("<style>", "列印重點摘要", "列印摘要＋附錄", "<details id='report-evidence'>"):
            self.assertEqual(after.count(k), before.count(k), k)

    def test_after_source_warning(self):
        """表頭有資料來源提醒（summary-warning）→ 接線圖排在提醒後面，不把提醒擠下去"""
        from u2core import envphoto as EP
        from scope_wave_saver import report as RP
        EP.set_wiring(PAGE, SVG, confirmed=False, when="t")
        p = os.path.join(self.base, "w.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write("<html><body><article id=\"report-summary\">\n<div class='sum-top'><h1>T</h1>"
                    "<span class='verdict pass'>PASS</span></div>\n<p class='sum-meta'>DUT</p>\n"
                    "<p class='summary-warning'>資料來源未確認</p>\n<h2>結果</h2></article></body></html>")
        self.assertTrue(RP.summary_wiring(p, "Dual Scope ＋ N6705"))
        doc = open(p, encoding="utf-8").read()
        self.assertLess(doc.index("資料來源未確認"), doc.index("<h2>接線圖</h2>"))
        self.assertLess(doc.index("<h2>接線圖</h2>"), doc.index("<h2>結果</h2>"))


if __name__ == "__main__":
    unittest.main()
