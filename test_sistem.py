"""
ABB Yol - Kapsamlı Otomatik Birim ve Entegrasyon Test Paketi (`test_sistem.py`)

Tüm ana ve kurumsal modülleri (`config`, `kamera_yoneticisi`, `tespit_motoru`,
`raporlama`, `veritabani`, `kurumsal_rapor`, `web_panel`, `telemetri_ve_alarm`,
`muhendislik_analizi`, `cbs_aktarim`, `kesintisiz_servis`) uçtan uca test eder ve doğrular.
"""

import os
import json
import unittest
import numpy as np

import config
from kamera_yoneticisi import KameraYoneticisi
from tespit_motoru import TespitMotoru
from raporlama import RaporlamaYoneticisi
from veritabani import VeritabaniYoneticisi
from kurumsal_rapor import KurumsalRaporUretici
from telemetri_ve_alarm import TelemetriSaglayici, OperatorAlarmSistemi
from muhendislik_analizi import MuhendislikAnalizcisi
from cbs_aktarim import CBSAktarici
from kesintisiz_servis import CanliYayinTamponu, SistemSaglikIzleyici
from web_panel import _test_web_panel


class ABBYolSistemTestleri(unittest.TestCase):
    """ABB Yol Hasar Tespit Sistemi uçtan uca doğrulama testleri."""

    def test_01_config_ve_klasorler(self):
        config.klasorleri_hazirla()
        self.assertTrue(os.path.exists(config.VARSAYILAN_MODEL))
        self.assertTrue(os.path.exists(config.VARSAYILAN_VIDEO))
        self.assertTrue(os.path.isdir(config.KANITLAR_DIZINI))
        self.assertTrue(os.path.isdir(config.RAPORLAR_DIZINI))

    def test_02_kamera_yoneticisi(self):
        with KameraYoneticisi(kaynak="video2.mp4") as ky:
            ret, kare = ky.kare_oku()
            self.assertTrue(ret)
            self.assertIsNotNone(kare)
            self.assertGreater(ky.genislik, 0)
            self.assertGreater(ky.yukseklik, 0)

    def test_03_tespit_motoru_filtre_iomin_ve_tekillestirme(self):
        motor = TespitMotoru()
        iou = motor.iou_hesapla([100, 200, 200, 300], [120, 220, 220, 320])
        self.assertTrue(0.45 < iou < 0.50)

        # Büyük kutu içindeki alt-kutu IoMin ile yakalanmalı
        io_min = motor.io_min_hesapla([330, 210, 360, 280], [334, 245, 358, 275])
        self.assertGreater(io_min, 0.85)
        self.assertTrue(motor.kutular_ayni_hasar_mi([330, 210, 360, 280], [334, 245, 358, 275]))

        gecerli_ust, neden_ust = motor.kutu_filtrele([200, 40, 260, 80], 640, 360)
        self.assertFalse(gecerli_ust)
        self.assertEqual(neden_ust, "roi_disi")

        siddet_b, _ = motor.siddet_hesapla([200, 200, 300, 280], 640, 360)
        self.assertEqual(siddet_b, "Buyuk")

    def test_04_muhendislik_maliyet_ve_yki_analizi(self):
        kucuk = MuhendislikAnalizcisi.hasar_maliyeti_hesapla([300, 240, 314, 250], "Kucuk", 640, 360)
        buyuk = MuhendislikAnalizcisi.hasar_maliyeti_hesapla([310, 220, 365, 280], "Buyuk", 640, 360)
        self.assertGreater(buyuk["alan_m2"], kucuk["alan_m2"])
        self.assertGreater(buyuk["gereken_asfalt_kg"], kucuk["gereken_asfalt_kg"])
        self.assertGreater(buyuk["tahmini_maliyet_tl"], kucuk["tahmini_maliyet_tl"])

        test_kare = np.full((360, 640, 3), 115, dtype=np.uint8)
        yki = MuhendislikAnalizcisi.yuzey_kalite_indeksi_hesapla(test_kare, [{"siddet": "Buyuk"}])
        self.assertTrue(15 <= yki["yki_puan"] <= 100)

    def test_05_siyah_kenarlik_temizleme(self):
        # Sol 80px ve sağ 80px siyah pillarbox olan 640x360 örnek kare
        kare = np.zeros((360, 640, 3), dtype=np.uint8)
        kare[:, 80:560] = 120
        sol_x, sag_x = RaporlamaYoneticisi._aktif_yatay_sinirlar(kare)
        self.assertEqual(sol_x, 80)
        self.assertEqual(sag_x, 560)

    def test_06_telemetri_ve_alarm(self):
        ts = TelemetriSaglayici()
        konum = ts.konum_getir(kare_no=250)
        self.assertIn("enlem", konum)
        self.assertIn("boylam", konum)
        self.assertGreater(konum["hiz_kmh"], 0)

        alarm = OperatorAlarmSistemi(sesli_alarm=False)
        tetik = alarm.kontrol_et_ve_tetikle(
            [{"id": 99, "siddet": "Buyuk", "guven": "%60"}], mevcut_kare_no=10
        )
        self.assertEqual(len(tetik), 1)

    def test_07_cbs_geojson_ve_kml_aktarim(self):
        aktarici = CBSAktarici()
        sonuc = aktarici.tumunu_disa_aktar()
        self.assertTrue(os.path.exists(sonuc["geojson_yolu"]))
        self.assertTrue(os.path.exists(sonuc["kml_yolu"]))

    def test_08_kesintisiz_servis_ve_canli_tampon(self):
        izleyici = SistemSaglikIzleyici()
        durum = izleyici.durum_guncelle(
            islenen_kare=50,
            anlik_fps=25.0,
            toplam_hasar=2,
            yki_puan=86,
            yki_seviye="Cok Iyi",
            zorla_kaydet=True,
        )
        self.assertIsNotNone(durum)
        self.assertEqual(durum["yki_puan"], 86)

        bos_kare = np.zeros((240, 320, 3), dtype=np.uint8)
        CanliYayinTamponu.kare_guncelle(bos_kare)
        self.assertIsNotNone(CanliYayinTamponu.son_kareyi_al())

    def test_09_veritabani_ve_kurumsal_rapor(self):
        vt = VeritabaniYoneticisi()
        vt.json_ile_senkronize_et()
        ozet = vt.istatistik_ozeti()
        self.assertGreaterEqual(ozet["toplam_kayit"], 0)
        self.assertIn("maliyet_ozeti", ozet)

        uretici = KurumsalRaporUretici()
        rapor_yolu = uretici.rapor_olustur(once_senkronize_et=False)
        self.assertTrue(os.path.exists(rapor_yolu))
        self.assertGreater(os.path.getsize(rapor_yolu), 500)

    def test_10_web_kontrol_merkezi_api(self):
        _test_web_panel()


if __name__ == "__main__":
    print("=" * 72)
    print("ABB YOL - OTOMATİK BİRİM VE ENTEGRASYON TEST PAKETİ ÇALIŞTIRILIYOR")
    print("=" * 72)
    unittest.main(verbosity=2)
