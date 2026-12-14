import os
import unittest

from araclar import egitim, kare_cikar
from tespit_motoru import TespitMotoru
from testler.ortak import SahteModel, gecici_yol, veriyi_temizle, video_yaz


class Araclar(unittest.TestCase):
    def test_kare_cikar_ve_etiket_taslagi(self):
        veriyi_temizle()
        video = video_yaz(gecici_yol("yol.avi"))
        kareler = kare_cikar.cikar(video, adet=10)
        self.assertEqual(len(kareler), 10)
        self.assertEqual(kare_cikar.kare_numaralari(300, 30, baslangic=1, bitis=2, aralik=0.5), [30, 45, 60])
        sonuc = egitim.hazirla(os.path.dirname(kareler[0]), motor=TespitMotoru(model=SahteModel()))
        self.assertGreater(sonuc["taslak_kutu"], 0)
        with self.assertRaises(SystemExit):  # elle düzeltilmiş etiketlerin üzerine yazmaz
            egitim.hazirla(os.path.dirname(kareler[0]), motor=TespitMotoru(model=SahteModel()))


if __name__ == "__main__":
    unittest.main()
