import unittest

import cv2
import numpy as np

from goruntu import iyilestir
from takip import makul_hareket
from tespit_motoru import TespitMotoru
from testler.ortak import SahteModel, yol_karesi


class OnIslem(unittest.TestCase):
    def test_temiz_goruntuye_dokunulmaz(self):
        kare = yol_karesi()
        sonuc, uygulanan = iyilestir(kare)
        self.assertIs(sonuc, kare)
        self.assertEqual(uygulanan, [])

    def test_karanlik_aydinlatilir(self):
        kare = (yol_karesi() * 0.3).astype(np.uint8)
        sonuc, uygulanan = iyilestir(kare)
        self.assertEqual(uygulanan[0], "aydinlatma")
        self.assertGreater(np.median(sonuc), 70)

    def test_kumlu_goruntu_suzulur(self):
        gurultu = np.random.default_rng(3).normal(0, 8, (360, 640, 3))
        kare = np.clip(yol_karesi() + gurultu, 0, 255).astype(np.uint8)
        self.assertEqual(iyilestir(kare)[1], ["gurultu_azaltma"])


class Hareket(unittest.TestCase):
    bolge = (95, 162, 545, 320)

    def test_hizli_ileri_gidis_kabul(self):
        # Kaçış noktasından uzaklaşma: perspektifli, 2x2 determinantı büyük ama olağan hareket.
        once = np.float32([[280, 170], [360, 170], [545, 320], [95, 320]])
        sonra = np.float32([[278, 174], [362, 174], [600, 350], [40, 350]])
        self.assertTrue(makul_hareket(cv2.getPerspectiveTransform(once, sonra), self.bolge))

    def test_sacma_donusum_reddedilir(self):
        for olcek in (3.0, 0.5):
            self.assertFalse(makul_hareket(np.diag([olcek, olcek, 1.0]), self.bolge), olcek)


class Cozunurluk(unittest.TestCase):
    def test_ayni_sahne_her_cozunurlukte_tek_hasar(self):
        for w, h in ((640, 360), (1280, 720), (1920, 1080)):
            motor = TespitMotoru(model=SahteModel())
            kutular = []
            for i in range(10):
                kare = cv2.resize(yol_karesi(i * 4), (w, h))
                kutular += [t["kutu"] for t in motor.kare_isle(kare, i + 1, cizim_yap=False)["yeni_hasarlar"]]
            self.assertEqual(motor.toplam_hasar_sayaci, 1, (w, h))
            x1, _, x2, _ = kutular[0]
            self.assertAlmostEqual((x1 + x2) / 2 / w, 300 / 640, delta=0.02)


if __name__ == "__main__":
    unittest.main()
