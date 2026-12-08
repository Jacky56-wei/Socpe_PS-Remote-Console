# -*- coding: utf-8 -*-
"""2026-12-08 使用者：「最後 3 份 HTML 再加入測試環境照片」→ 存檔資料夾（或 run 資料夾）的「測試環境照片」自動帶進報告"""
import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import report as R  # noqa: E402


def _jpg(path):
    from PIL import Image
    Image.new("RGB", (40, 30), (200, 100, 50)).save(path, "JPEG")


class EnvPhotos(unittest.TestCase):
    def setUp(self):
        from u2core import envphoto as EP
        EP.clear()
        self.EP = EP
        self.base = tempfile.mkdtemp()
        self.run = os.path.join(self.base, "960GB_20261208_115943_連續")
        os.makedirs(self.run)

    def test_base_folder(self):
        d = os.path.join(self.base, R.ENV_DIR)
        os.makedirs(d)
        _jpg(os.path.join(d, "測試環境_全景.jpg"))
        _jpg(os.path.join(d, "測試環境_DUT治具.jpg"))
        open(os.path.join(d, "readme.txt"), "w").close()
        self.assertEqual(R._env_photos(self.run), 2)
        sec = self.EP.html_section("")
        self.assertEqual(sec.count("data:image/jpeg;base64,"), 2)
        self.assertIn("測試環境 全景", sec)
        self.assertNotIn(self.EP.PLACEHOLDER, sec)
        R._env_photos(self.run)                                 # 再產一次報告不重複加
        self.assertEqual(self.EP.count(), 2)

    def test_run_folder_first(self):
        for d, n in ((os.path.join(self.base, R.ENV_DIR), "a.jpg"), (os.path.join(self.run, R.ENV_DIR), "b.jpg")):
            os.makedirs(d)
            _jpg(os.path.join(d, n))
        self.assertEqual([os.path.basename(p) for p in R.env_photo_paths(self.run)], ["b.jpg"])

    def test_none(self):
        self.assertEqual(R._env_photos(self.run), 0)
        self.assertIn(self.EP.PLACEHOLDER, self.EP.html_section(""))


if __name__ == "__main__":
    unittest.main()
