import unittest

import numpy as np

import geometri
from degerlendir import puanla, takipli_olc
from muhendislik_analizi import MuhendislikAnalizcisi
from takip import Takipci, YolHareketi, kutu_tasi
from tespit_motoru import TespitMotoru
from testler.ortak import SahteModel, gecici_yol, veriyi_temizle, video_yaz, yol_karesi


def motor(**kw):
    return TespitMotoru(model=SahteModel(), **kw)


class Geometri(unittest.TestCase):
    def test_ortusme(self):
        self.assertAlmostEqual(geometri.iou([0, 0, 10, 10], [5, 0, 15, 10]), 1 / 3, places=3)
        self.assertEqual(geometri.iou([0, 0, 10, 10], [20, 20, 30, 30]), 0.0)
        self.assertEqual(geometri.io_min([0, 0, 100, 100], [10, 10, 20, 20]), 1.0)

    def test_pillarbox(self):
        kare = np.zeros((360, 640, 3), np.uint8)
        kare[:, 80:560] = 120
        self.assertEqual(geometri.aktif_yatay_sinirlar(kare), (80, 560))
        self.assertIsNone(geometri.aktif_yatay_sinirlar(np.zeros((360, 640, 3), np.uint8)))

    def test_tek_karanlik_ya_da_tam_kare_bandi_bozmaz(self):
        bantli = np.zeros((360, 640, 3), np.uint8)
        bantli[:, 80:560] = 120
        alan = geometri.AktifAlan(sabir=3)
        siyah, tam = np.zeros_like(bantli), np.full_like(bantli, 120)
        for kare in (bantli, siyah, tam, bantli, tam, bantli):
            self.assertEqual(alan.guncelle(kare), (80, 560))
        for _ in range(3):
            son = alan.guncelle(tam)
        self.assertEqual(son, (0, 640), "kalıcı değişiklik benimsenmeli")

    def test_uzaktaki_ayni_piksel_daha_buyuk_cukurdur(self):
        d = geometri.YerDuzlemi(640, 360)
        uzak, yakin = d.olcu([300, 165, 340, 175])[0], d.olcu([300, 270, 340, 290])[0]
        self.assertGreater(uzak, 2 * yakin)

    def test_siddet_fiziksel_boyuta_gore(self):
        self.assertEqual(geometri.siddet_sinifi(0.15, 0.2), "Kucuk")
        self.assertEqual(geometri.siddet_sinifi(0.35, 0.45), "Orta")
        self.assertEqual(geometri.siddet_sinifi(0.8, 0.9), "Buyuk")

    def test_maliyet_boyutla_artar(self):
        k = MuhendislikAnalizcisi.hasar_maliyeti_hesapla(0.2, 0.2, "Kucuk")
        b = MuhendislikAnalizcisi.hasar_maliyeti_hesapla(0.8, 0.9, "Buyuk")
        for alan in ("alan_m2", "gereken_asfalt_kg", "tahmini_maliyet_tl"):
            self.assertGreater(b[alan], k[alan])


class Filtre(unittest.TestCase):
    def test_bolge_ve_boyut(self):
        m = motor()
        self.assertEqual(m.kutu_filtrele([300, 250, 340, 270], 640, 360), (True, None))
        self.assertEqual(m.kutu_filtrele([200, 40, 260, 80], 640, 360)[1], "roi_disi")     # gökyüzü
        self.assertEqual(m.kutu_filtrele([20, 165, 50, 175], 640, 360)[1], "roi_disi")     # kaldırım tarafı
        self.assertEqual(m.kutu_filtrele([300, 325, 340, 345], 640, 360)[1], "roi_disi")   # kaput/altyazı
        self.assertEqual(m.kutu_filtrele([300, 250, 303, 252], 640, 360)[1], "boyut_disi")

    def test_gecersiz_ayar(self):
        with self.assertRaises(ValueError):
            motor(yol_ust_sinir_orani=0.95)
        with self.assertRaises(FileNotFoundError):
            TespitMotoru(model_yolu="olmayan.pt")

    def test_bos_kare(self):
        with self.assertRaises(ValueError):
            motor().kare_isle(None)


class Takip(unittest.TestCase):
    def test_hareket_homografisi_yolu_izler(self):
        h = YolHareketi()
        bolge = (0, 162, 640, 320)
        self.assertIsNone(h.guncelle(yol_karesi(0), bolge))
        H = h.guncelle(yol_karesi(6), bolge)
        self.assertIsNotNone(H)
        yeni = kutu_tasi([300, 200, 340, 220], H)
        self.assertAlmostEqual(yeni[1], 206, delta=1.0)

    def test_hareket_eden_cukur_tek_kayit(self):
        m = motor()
        yeni = [t for i in range(25) for t in m.kare_isle(yol_karesi(i * 4), i + 1)["yeni_hasarlar"]]
        self.assertEqual(len(yeni), 1)
        self.assertEqual(m.istatistik_ozeti()["toplam_tekil_hasar"], 1)

    def test_iki_ayri_cukur(self):
        m = motor()
        cukurlar = ((220, 190), (420, 200))
        for i in range(8):
            m.kare_isle(yol_karesi(i * 4, cukurlar), i + 1)
        self.assertEqual(m.toplam_hasar_sayaci, 2)

    def test_dururken_tespit_titrese_de_tek_kayit(self):
        m = motor()
        dolu, bos = yol_karesi(0), yol_karesi(0, ())
        for i in range(1, 121):  # 40 kare görünür, 60 kare kaybolur, geri gelir
            m.kare_isle(bos if 40 < i <= 100 else dolu, i)
        self.assertEqual(m.toplam_hasar_sayaci, 1)

    def test_tek_karelik_parazit_sayilmaz(self):
        m = motor()
        m.kare_isle(yol_karesi(0), 1)
        for i in range(2, 12):
            m.kare_isle(yol_karesi(i * 4, ()), i)
        self.assertEqual(m.toplam_hasar_sayaci, 0)
        self.assertEqual(m.aktif_takipler, {})

    def test_iz_baska_boyuttaki_komsuya_atlamaz(self):
        t = Takipci(onay_kare=1)
        t.guncelle([([100, 200, 140, 240], 0.6, "Cukur")], None, 1, 320)
        t.guncelle([([142, 215, 150, 220], 0.6, "Cukur")], None, 2, 320)
        self.assertEqual(len(t.izler), 2)

    def test_onay_kurali(self):
        t = Takipci(onay_kare=3, hizli_onay_guven=0.45)
        kutu = [100, 200, 130, 215]
        for guven, beklenen in ((0.3, [False, False, True]), (0.7, [False, True, True])):
            t.sifirla()
            sonuc = [t.onaylanmali_mi(t.guncelle([(kutu, guven, "Cukur")], None, n, 320)[0]) for n in (1, 2, 3)]
            self.assertEqual(sonuc, beklenen)


class Puanlama(unittest.TestCase):
    def test_takipli_olcum(self):
        veriyi_temizle()
        video = video_yaz(gecici_yol("yol.avi"), 12)
        etiket = {8: {"kesin": [[282, 214, 318, 230], [500, 250, 520, 260]], "belki": []}}
        self.assertEqual(takipli_olc({"a": etiket}, motor(), video), {"a": {"bulunan": 1, "toplam": 2}})

    def test_kesinlik_duyarlilik(self):
        etiket = {1: {"kesin": [[0, 0, 20, 20], [50, 50, 70, 70]], "belki": [[100, 100, 120, 120]]}}
        tespit = {1: [([2, 2, 18, 18], 0.9), ([3, 3, 17, 17], 0.8), ([101, 101, 119, 119], 0.7)]}
        s = puanla(tespit, etiket)
        self.assertEqual((s["dogru"], s["yanlis"], s["toplam"]), (1, 1, 2))


if __name__ == "__main__":
    unittest.main()
