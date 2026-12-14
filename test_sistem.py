"""Tüm testleri çalıştırır: python test_sistem.py"""

import sys
import unittest

if __name__ == "__main__":
    paket = unittest.defaultTestLoader.discover("testler", top_level_dir=".")
    sys.exit(0 if unittest.TextTestRunner(verbosity=2).run(paket).wasSuccessful() else 1)
