"""Testler gerçek veriye dokunmaz: her şey geçici bir klasöre yazılır."""

import atexit
import os
import shutil
import tempfile

_GECICI = tempfile.mkdtemp(prefix="yol_test_")
os.environ["YOL_VERI_DIZINI"] = _GECICI
atexit.register(shutil.rmtree, _GECICI, ignore_errors=True)
