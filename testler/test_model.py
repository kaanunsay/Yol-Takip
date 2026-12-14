"""Gerçek modelle doğruluk eşiği (ultralytics kurulu değilse atlanır)."""

import importlib.util
import os
import unittest

import config


@unittest.skipUnless(importlib.util.find_spec("ultralytics") and os.path.exists(config.VARSAYILAN_VIDEO),
                     "ultralytics veya örnek video yok")
class Dogruluk(unittest.TestCase):
    def test_etiketli_karelerde_f1(self):
        from degerlendir import degerlendir

        sonuc = degerlendir()
        self.assertGreaterEqual(sonuc["f1"], 0.78, sonuc)
        self.assertGreaterEqual(sonuc["kesinlik"], 0.8, sonuc)


if __name__ == "__main__":
    unittest.main()
