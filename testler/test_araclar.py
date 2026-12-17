import os
import unittest
import zipfile

from ana_sistem import YolHasarTespitSistemi
from araclar import egitim, kare_cikar, rdd_hazirla
from tespit_motoru import TespitMotoru
from testler.ortak import SahteModel, gecici_yol, veriyi_temizle, video_yaz
from veritabani import VeritabaniYoneticisi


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

    def test_incelenen_kayitlardan_veri_seti(self):
        veriyi_temizle()
        # Aynı anda iki "çukur"; 6 farklı video = 6 kare.
        for i in range(6):
            video = video_yaz(gecici_yol(f"v{i}.avi"), 12, cukurlar=((250 + i * 4, 190), (380 + i * 4, 195)))
            YolHasarTespitSistemi(kaynak=video, headless=True, motor=TespitMotoru(model=SahteModel())).calistir()
        vt = VeritabaniYoneticisi()
        kayitlar = vt.tum_hasarlari_getir()
        self.assertEqual(len(kayitlar), 12)
        with self.assertRaises(SystemExit):  # hiç inceleme yokken
            egitim.disa_aktar(vt=vt)
        for k in kayitlar:  # soldakiler gerçek, sağdakiler yanlış alarm
            vt.durum_guncelle(k["id"], "Ekibe Atandi" if k["kutu"][0] < 320 else "Hatali Tespit")
        sonuc = egitim.disa_aktar(vt=vt)
        self.assertEqual((sonuc["resim"], sonuc["kutu"]), (6, 6))
        kok = os.path.dirname(sonuc["data_yaml"])
        for kume in ("train", "val"):
            for ad in os.listdir(os.path.join(kok, "labels", kume)):
                with open(os.path.join(kok, "labels", kume, ad)) as f:
                    satirlar = f.read().split("\n")
                self.assertEqual(len(satirlar), 1)
                self.assertLess(float(satirlar[0].split()[1]), 0.5)



class Rdd(unittest.TestCase):
    def test_yalniz_cukurlar_alinir(self):
        veriyi_temizle()
        xml = ("<annotation><size><width>100</width><height>50</height></size>"
               "<object><name>{}</name><bndbox><xmin>10</xmin><ymin>10</ymin><xmax>30</xmax><ymax>20</ymax></bndbox></object></annotation>")
        yol = gecici_yol("ulke.zip")
        with zipfile.ZipFile(yol, "w") as z:
            for i in range(20):
                z.writestr(f"Ulke/train/images/r{i}.jpg", b"jpg")
                z.writestr(f"Ulke/train/annotations/xmls/r{i}.xml", xml.format("D40" if i < 8 else "D00"))
        hedef = gecici_yol("rdd")
        s = rdd_hazirla.hazirla([yol], hedef)
        self.assertEqual((s["train"] + s["val"], s["kutu"], s["bos"]), (10, 8, 2))


if __name__ == "__main__":
    unittest.main()
