# -*- coding: utf-8 -*-
"""2026-12-06 使用者：「多一個 CDM 選單測試（Linux/Windows）」：組指令、解析、判定、Linux／Win 執行流程（假主機）"""
import json
import os
import sys
import threading
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import cdm as CD  # noqa: E402

FIO = {"jobs": [{"read": {"bw_bytes": 7_000_000_000, "iops": 6676.0, "clat_ns": {"mean": 1_198_000}},
                 "write": {"bw_bytes": 6_500_000_000, "iops": 6199.0, "clat_ns": {"mean": 1_290_000}}}]}


class Pure(unittest.TestCase):
    def test_check(self):
        self.assertEqual(CD.check_opts("/dev/nvme1n1", "default", "both", "1G", "5", "5", "5"), (5, 5, 5))
        for bad in (("/dev/sda", "default", "both", "1G", 5, 5, 5), ("/dev/nvme1n1", "x", "both", "1G", 5, 5, 5),
                    ("/dev/nvme1n1", "default", "both", "3G", 5, 5, 5), ("/dev/nvme1n1", "default", "both", "1G", 0, 5, 5),
                    ("/dev/nvme1n1", "default", "both", "1G", 5, 61, 5)):
            with self.assertRaises(CD.CdmError):
                CD.check_opts(*bad)

    def test_items_and_cmds(self):
        self.assertEqual(CD.items("default", "both")[:3],
                         [("SEQ1M Q8T1", "read"), ("SEQ1M Q8T1", "write"), ("SEQ1M Q1T1", "read")])
        self.assertEqual(CD.items("nvme", "write", [1]), [("SEQ128K Q32T1", "write")])
        self.assertEqual(CD.win_cmd("/dev/nvme1n1", tests=[2]),
                         "@cdm /dev/nvme1n1 --profile default --size 1G --runs 5 --dur 5 --interval 5 --mode both --tests 2")
        c = CD.fio_cmd("/dev/nvme1n1", "4K", 32, 16, True, True, 5, "1G")
        for x in ("--rw=randwrite", "--bs=4k", "--iodepth=32", "--numjobs=16", "--direct=1", "--size=1G",
                  "--runtime=5", "--time_based", "--output-format=json", "sudo -n fio"):
            self.assertIn(x, c)

    def test_parse(self):
        r = CD.parse_fio("fio-3.36\n" + json.dumps(FIO), write=False)
        self.assertAlmostEqual(r["mbps"], 7000.0)
        self.assertAlmostEqual(r["lat_us"], 1198.0)
        self.assertIsNone(CD.parse_fio("error", True))
        k, v = CD.parse_line("@CDM_STEP SEQ1M_Q8T1 read 2/5 7012.50 6687.4 1196.3")
        self.assertEqual((k, v["test"], v["mode"], v["k"], v["n"], v["mbps"]), ("step", "SEQ1M Q8T1", "read", 2, 5, 7012.5))
        self.assertEqual(CD.parse_line("@ERR nvme1 有分割區"), ("err", "nvme1 有分割區"))

    def test_guard(self):
        self.assertEqual(CD.guard_ok("disk \n")[0], True)
        self.assertFalse(CD.guard_ok("disk \npart /boot\n")[0])
        self.assertFalse(CD.guard_ok("disk /mnt/x\n")[0])
        self.assertFalse(CD.guard_ok("")[0])


class FakeLinux:
    is_windows = False

    def __init__(self, lsblk="disk \n"):
        self.cmds, self.lsblk = [], lsblk

    def run(self, cmd, timeout=30):
        self.cmds.append(cmd)
        if cmd.startswith("lsblk"):
            return 0, self.lsblk, ""
        return 0, json.dumps(FIO), ""


class FakeWin:
    is_windows = True

    class H:
        def __init__(self):
            self.cmd = None

        def stream(self, cmd, on_text, stop, timeout=None, idle_s=None):
            self.cmds = getattr(self, "cmds", []) + [cmd]
            if "--mode write --tests 0" in cmd and "--interval 0" in cmd:       # 準備（寫滿）
                on_text("@CDM_STEP SEQ1M_Q8T1 write 1/1 2700.00 2600.0 3000\n")
                return 0
            self.cmd = cmd
            rows = []
            for t in ("SEQ1M Q8T1", "SEQ1M Q1T1", "RND4K Q32T16", "RND4K Q1T1"):
                for m in ("read", "write"):
                    on_text(f"@CDM_STEP {t.replace(' ', '_')} {m} 1/1 1000.00 900.0 30.0\n")
                    rows.append({"test": t, "mode": m, "mbps": 1000.0, "iops": 900.0, "lat_us": 30.0})
            if getattr(self, "diag", None):                                   # w2agent 2.3 背後診斷
                on_text("@CDM_DIAG " + json.dumps(self.diag, ensure_ascii=False) + "\n")
            on_text("@CDM_RESULT " + json.dumps({"results": rows, "model": "SSSTC TEST", "serial": "SN1", "fw": "F1"}))
            return 0

    def __init__(self):
        self.h = self.H()


class Run(unittest.TestCase):
    def test_linux(self):
        h, steps = FakeLinux(), []
        rows = CD.run(h, "/dev/nvme1n1", runs=2, interval=0, on_step=lambda *a: steps.append(a))
        self.assertEqual(len(rows), 8)
        self.assertTrue(h.cmds[0].startswith("lsblk"))
        self.assertEqual(len([c for c in h.cmds if "fio" in c]), 17)          # 12-07：先寫滿 1 次 + 16
        self.assertIn("--name=cdmprep", h.cmds[1])                              # lsblk → 寫滿 → 量測
        self.assertEqual(len(steps), 16)
        self.assertAlmostEqual(rows[1]["mbps"], 6500.0)            # SEQ1M Q8T1 寫

    def test_linux_read_only_skips_guard(self):
        h = FakeLinux(lsblk="disk \npart /\n")
        rows = CD.run(h, "/dev/nvme0n1", mode="read", runs=1, interval=0)
        self.assertEqual(len(rows), 4)
        self.assertFalse(any(c.startswith("lsblk") for c in h.cmds))
        self.assertFalse(any("cdmprep" in c for c in h.cmds))                    # 只讀不寫滿

    def test_linux_system_disk_refused(self):
        with self.assertRaises(CD.CdmError) as cm:
            CD.run(FakeLinux(lsblk="disk \npart /\n"), "/dev/nvme0n1", runs=1, interval=0)
        self.assertIn("分割區", str(cm.exception))

    def test_linux_stop(self):
        ev = threading.Event()
        ev.set()
        self.assertEqual(CD.run(FakeLinux(), "/dev/nvme1n1", runs=1, interval=0, stop=ev), [])

    def test_win(self):
        h, steps, info = FakeWin(), [], {}
        rows = CD.run(h, "/dev/nvme1n1", on_step=lambda *a: steps.append(a), info=info)
        self.assertEqual(info, {"型號": "SSSTC TEST", "序號": "SN1", "韌體": "F1"})
        self.assertTrue(h.h.cmd.startswith("@cdm /dev/nvme1n1 --profile default"))
        self.assertEqual(len(h.h.cmds), 2)                                       # 先寫滿、再量
        self.assertIn("--mode write --tests 0", h.h.cmds[0])
        self.assertIn("--dur 4", h.h.cmds[0])                                    # 1G（1.07 GB）→ 2 s ＋ 2
        self.assertEqual(len(rows), 8)
        self.assertEqual(len(steps), 8)

    def test_win_background_diag(self):
        """12-07「背後診斷就好」：w2agent 2.3 的 @CDM_DIAG → 記錄框一行、info（CSV／複製文字）一列；舊版沒有這行照常"""
        h, info, logs = FakeWin(), {}, []
        h.h.diag = {"verdict": "windows", "text": "不是 w2agent：獨立行程也一樣慢 → Win11 本身：PCIe ASPM 開著"}
        CD.run(h, "/dev/nvme1n1", info=info, log=logs.append)
        self.assertTrue(any(x.startswith("⚠ 背後診斷：不是 w2agent") for x in logs), logs)
        self.assertEqual(info["背後診斷"], h.h.diag["text"])
        self.assertEqual(CD.parse_line('@CDM_DIAG {"verdict": "ok", "text": "x"}'), ("diag", {"verdict": "ok", "text": "x"}))
        self.assertIsNone(CD.parse_line("@CDM_DIAG {bad"))

    def test_prep_sizes(self):
        self.assertEqual(CD.size_bytes("512M"), 512 << 20)
        self.assertEqual(CD.win_prep_cmd("/dev/nvme1n1", "64G")[1], 60)
        self.assertIn("--rw=write", CD.fio_prep_cmd("/dev/nvme1n1", "1G"))
        self.assertNotIn("time_based", CD.fio_prep_cmd("/dev/nvme1n1", "1G"))

    def test_text_csv(self):
        rows = CD.run(FakeLinux(), "/dev/nvme1n1", runs=1, interval=0)
        t = CD.text(rows, {"測試碟": "/dev/nvme1n1"})
        self.assertIn("Read  SEQ1M Q8T1", t)
        import tempfile
        p = CD.save_csv(os.path.join(tempfile.mkdtemp(), "c.csv"), rows, {"測試碟": "/dev/nvme1n1"})
        self.assertIn("SEQ1M Q8T1", open(p, encoding="utf-8-sig").read())


if __name__ == "__main__":
    unittest.main()
