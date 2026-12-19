# -*- coding: utf-8 -*-
"""五個工具共用、內容一模一樣的三個檔（2026-12-19 使用者：「一起把所有的lite 這面排列方式統一」「測試時間+預估完成時間」
「統一測試流水bar（含各phase test status）」「統一待測物 nvme ssd 資訊位置」）：
instrow.py（① 儀器連線 12 項）、flowbar.py（流程條＋測試時間＋測試中收合）、dutinfo.py（待測 SSD）。
PLP-MISC-IO-Lite、Power-Consumption-Test-tool、Wind-tunnel-test-UI-lite、SPOR_Test、Socpe_PS-Remote-Console 五個 repo 都放同一份；
改了要五個 repo 一起複製、一起改這裡的雜湊。"""
import hashlib
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scope_wave_saver import dutinfo, flowbar  # noqa: E402

SHA = {"instrow.py": "6b584e8be44359fc7ac9a7af298e773d5d622376755995dbdd0a4c9f40c2b307", "flowbar.py": "31f21f6219ff0713f6fafd347a9b8cb791ed3f08b5170e1be34ddc44c3ce0f0e", "dutinfo.py": "faa5294a809ffea6d7787380d1e6ce017cc7d2a28e350db4f34b2515d10bb81b"}


class SharedFiles(unittest.TestCase):
    def test_same_as_other_tools(self):
        for n, h in SHA.items():
            with open(os.path.join(ROOT, "scope_wave_saver", n), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h, f"{n} 跟其他四個工具的不一樣：五個 repo 要一起改")

    def test_flow_states(self):
        S = ("連線", "等到溫", "跑 Workload", "判定")
        self.assertEqual(flowbar.states(S, "跑 Workload", True), ["done", "done", "now", "todo"])
        self.assertEqual(flowbar.states(S, "完成", False), ["done"] * 4)
        self.assertEqual(flowbar.states(S, None, False), ["todo"] * 4)
        self.assertEqual(flowbar.states(S, "等到溫", False, "fail"), ["done", "fail", "todo", "todo"])
        self.assertEqual(flowbar.states(S, "判定", False, "stop"), ["done", "done", "done", "stop"])

    def test_clock_text(self):
        t = flowbar.clock_text(754, 1630)
        self.assertTrue(t.startswith("測試時間 12:34　預估完成 "), t)
        self.assertIn("（剩 27:10）", t)
        self.assertEqual(flowbar.clock_text(754), "測試時間 12:34　預估完成 估算中…")
        self.assertEqual(flowbar.clock_text(3723, end=time.time()), f"測試時間 1:02:03　結束 {time.strftime('%H:%M')}")
        self.assertTrue(flowbar.clock_text(10, 20, head="LOOP 2／3　").startswith("LOOP 2／3　測試時間 00:10"))

    def test_dut_line(self):
        self.assertEqual(dutinfo.ident("KXG80ZNV960G", "SN123", "FW01", "960 GB", "16GT/s x4", "nvme0"),
                         "KXG80ZNV960G · SN SN123 · FW FW01 · 960 GB · 16GT/s x4 · nvme0")
        self.assertEqual(dutinfo.ident(model="X", sn="—", fw="N/A（Linux）"), "X")
        self.assertEqual(dutinfo.link_txt("Speed 16GT/s (ok), Width x4 (ok)"), "Gen4 x4")      # 12-19「Gen lane 也是重點」
        self.assertEqual(dutinfo.link_txt("Speed 8GT/s (downgraded), Width x4 (ok)", "Speed 16GT/s, Width x4"),
                         "Gen3 x4 ↓（可到 Gen4 x4）")                                         # 比 LnkCap 低 → 標出來
        self.assertEqual(dutinfo.link_txt("Speed 32GT/s, Width x2", "Speed 32GT/s, Width x4"), "Gen5 x2 ↓（可到 Gen5 x4）")
        self.assertEqual(dutinfo.link_txt(""), "")


class DutChip(unittest.TestCase):
    """待測 SSD 明顯（12-19「不太明顯」）＋ Gen／lane 獨立一格（「Gen lane 也是重點」）：真的畫出來量"""

    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        try:
            cls.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"no display: {e}")
        cls.root.geometry("760x60")
        cls.c = dutinfo.DutInfo(cls.root, "Noto Sans CJK TC", check=lambda: None)
        cls.c.pack(fill="x")

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        del cls.root, cls.c
        import gc
        gc.collect()

    def _up(self):
        for _ in range(5):
            self.root.update()

    def test_states(self):
        c, link = self.c, dutinfo.link_txt("Speed 16GT/s (ok), Width x4 (ok)", "Speed 16GT/s, Width x4")
        c.show("ok", dutinfo.ident("SSSTC EQ1 U.2", "EQ1A2612000123", "EQ1F0105", "7.68 TB", link, "nvme0"))
        self._up()
        self.assertEqual(c.box.cget("bg").upper(), "#DAFBE1")                       # 整塊淺綠
        self.assertEqual(c.st.cget("text"), "已認到")
        self.assertTrue(c.lk.winfo_ismapped() and c.lk.winfo_width() > 40, "Gen／lane 那一格沒顯示")
        self.assertEqual(c.lk.cget("text"), "Gen4 x4")
        self.assertNotIn("Gen4", c.lb.cget("text"))                                 # 不重複寫
        self.assertTrue(c.lb.cget("text").startswith("SSSTC EQ1 U.2 · SN EQ1A2612000123 · FW"), c.lb.cget("text"))
        self.assertIn("Gen4 x4", c.full_text())                                    # 滑鼠停留看全部
        self.assertLessEqual(c.winfo_reqheight(), 36)                               # 一行：不擠下面的畫面
        c.show("ok", dutinfo.ident("SSSTC EQ1 U.2", "EQ1A2612000123", "EQ1F0105", "7.68 TB"))   # 跑完測試只帶型號／SN
        self._up()
        self.assertEqual(c.lk.cget("text"), "Gen4 x4")                              # 同一顆碟沿用上次讀到的
        low = dutinfo.link_txt("Speed 8GT/s (downgraded), Width x4 (ok)", "Speed 16GT/s, Width x4")
        c.show("ok", dutinfo.ident("SSSTC EQ1 U.2", "EQ1A2612000123", "EQ1F0105", "7.68 TB", low))
        self._up()
        self.assertEqual(c.lk.cget("text"), "Gen3 x4 ↓")
        self.assertIn("可到 Gen4 x4", c.link())
        c.show("fail", "掉碟：nvme0 不見了")
        self._up()
        self.assertEqual(c.lb.cget("bg").upper(), "#CF222E")
        self.assertEqual(c.st.cget("text"), "FAIL")
        self.assertFalse(c.lk.winfo_ismapped())                                      # 掉碟不寫速度
        c.show("off", "")
        self._up()
        self.assertEqual(c.box.cget("bg").upper(), "#F6F8FA")
        self.assertEqual(c.st.cget("text"), "未讀")


class FitText(unittest.TestCase):
    """字放不下（12-19「再檢查是否有文字框顯示不完整的」）：flowbar.fit_label／wrap_label／fit_tree"""

    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        try:
            cls.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"no display: {e}")
        cls.root.geometry("700x400")

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        del cls.root
        import gc
        gc.collect()

    def _up(self):
        for _ in range(4):
            self.root.update()

    def test_paths(self):
        self.assertEqual(flowbar.short_paths("報告已存：/home/a/b/結果/x.html"), "報告已存：…/結果/x.html")
        self.assertEqual(flowbar.short_paths(r"→ C:\Users\J\Desktop\結果\T11"), "→ …/結果/T11")
        self.assertEqual(flowbar.short_paths("Speed 16GT/s, a/b"), "Speed 16GT/s, a/b")   # 不是路徑不動

    def test_label(self):
        import tkinter as tk
        v = tk.StringVar(self.root)
        box = tk.Frame(self.root, width=200, height=30)              # 固定 200 px 寬（不受其他測試的視窗影響）
        box.pack_propagate(False)
        box.pack()
        lb = flowbar.fit_label(tk.Label(box, width=1, font=("Noto Sans CJK TC", 10)), v)
        lb.pack(fill="both", expand=True)
        self.root.deiconify()
        self._up()
        long = "排程完成，報告已存：/home/claude/scratch/o/結果/TestID1_2_Power_20261219.html"
        v.set(long)
        self._up()
        self.assertGreater(lb.winfo_width(), 150)
        txt = lb.cget("text")
        self.assertTrue(txt.endswith("…"), txt)
        self.assertLessEqual(lb.winfo_reqwidth(), lb.winfo_width() + 2)
        self.assertEqual(lb.full_text(), long)
        v.set("短")
        self._up()
        self.assertEqual(lb.cget("text"), "短")

    def test_wrap(self):
        import tkinter as tk
        f = tk.Frame(self.root, width=120, height=80)
        f.pack_propagate(False)
        f.pack()
        lb = flowbar.wrap_label(tk.Label(f, text="CH2 電壓　第二台 CH2 電流 很長很長", font=("Noto Sans CJK TC", 9)))
        lb.pack(fill="x")
        self._up()
        self.assertGreater(int(str(lb.cget("wraplength"))), 0)
        self.assertGreater(lb.winfo_height(), 20)                                  # 換成兩行

    def test_tree(self):
        from tkinter import ttk
        tv = ttk.Treeview(self.root, columns=("a", "b", "c"), show="headings", height=4)
        for c in "abc":
            tv.heading(c, text=c.upper())
        tv.pack(fill="x")
        self._up()
        flowbar.fit_tree(tv, [1, 3, 1])
        long = "很長很長的說明文字" * 12
        i = tv.insert("", "end", values=("短", long, "PASS"))
        flowbar.fit_tree(tv)
        self._up()
        shown = tv._fit_orig_item(i, "values")
        self.assertTrue(str(shown[1]).endswith("…"))                                # 畫面：後面「…」
        self.assertEqual(tv.item(i, "values")[1], long)                             # 程式讀回：完整
        self.assertEqual(tv.item(i)["values"][1], long)
        self.assertEqual(tv.set(i, "b"), long)
        self.assertEqual(str(shown[2]), "PASS")                                     # 短的欄給夠
        tv.set(i, "c", "FAIL")
        self.assertEqual(tv.item(i, "values")[2], "FAIL")
        tv.item(i, values=("x", "y", "z"))
        self.assertEqual(tuple(tv.item(i, "values")), ("x", "y", "z"))
        tv.delete(i)
        self.assertEqual(tv._fit_full, {})


if __name__ == "__main__":
    unittest.main()
