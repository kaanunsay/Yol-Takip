import csv
import io
import json
import os
import time
import unittest
import xml.etree.ElementTree as ET

import config
from ana_sistem import YolHasarTespitSistemi
from cbs_aktarim import CBSAktarici
from kamera_yoneticisi import KameraYoneticisi
from kurumsal_rapor import KurumsalRaporUretici
from raporlama import csv_metni
from telemetri_ve_alarm import OperatorAlarmSistemi, TelemetriSaglayici
from tespit_motoru import TespitMotoru
from testler.ortak import SahteModel, gecici_yol, veriyi_temizle, video_yaz
from veritabani import VeritabaniYoneticisi


def calistir(video, **kw):
    s = YolHasarTespitSistemi(kaynak=video, headless=True, motor=TespitMotoru(model=SahteModel()), **kw)
    return s.calistir()


def kayit(**kw):
    temel = dict(tur="Cukur", siddet="Orta", guven=0.5, genislik_m=0.4, uzunluk_m=0.5, derinlik_cm=6.5,
                 alan_m2=0.3, asfalt_kg=40.0, maliyet_tl=2200.0, sla="72 saat", kutu=[1, 2, 3, 4],
                 kare_no=10, kaynak_kimligi="v", zaman="2026-01-01 10:00:00")
    temel.update(kw)
    return temel


class UctanUca(unittest.TestCase):
    def setUp(self):
        veriyi_temizle()
        self.video = video_yaz(gecici_yol("yol.avi"))

    def test_kayit_kanit_ve_raporlar(self):
        ozet = calistir(self.video)
        self.assertTrue(ozet["basarili"])
        self.assertEqual((ozet["islenen_kare_sayisi"], ozet["yeni_kayit"]), (20, 1))
        k = VeritabaniYoneticisi().tum_hasarlari_getir()[0]
        self.assertIsNone(k["gps"], "GPS verilmeden konum uydurulmamalı")
        self.assertTrue(os.path.getsize(os.path.join(config.VERI_DIZINI, k["kanit_dosyasi"])) > 1000)
        for yol in (config.JSON_RAPOR_YOLU, config.CSV_RAPOR_YOLU, config.GEOJSON_RAPOR_YOLU,
                    config.KML_RAPOR_YOLU, config.KURUMSAL_RAPOR_HTML):
            self.assertTrue(os.path.exists(yol), yol)

    def test_tekrar_calistirma_ekip_notunu_korur_ve_cogaltmaz(self):
        calistir(self.video)
        vt = VeritabaniYoneticisi()
        vt.durum_guncelle(1, "Onarildi", "ekip 3 kapattı")
        ozet = calistir(self.video)
        self.assertEqual((ozet["yeni_kayit"], ozet["tekrar_gorulen"], ozet["toplam_kayit"]), (0, 1, 1))
        k = vt.getir(1)
        self.assertEqual((k["onarim_durumu"], k["ekip_notu"], k["gecis_sayisi"]), ("Onarildi", "ekip 3 kapattı", 1))

    def test_tekrar_calistirma_guven_artsa_da_cogaltmaz(self):
        video = video_yaz(gecici_yol("uzun.avi"), 30)
        ozetler = [
            YolHasarTespitSistemi(kaynak=video, headless=True,
                                  motor=TespitMotoru(model=SahteModel(yaklastikca=True))).calistir()
            for _ in range(2)
        ]
        self.assertEqual([o["toplam_kayit"] for o in ozetler], [1, 1])

    def test_farkli_ayarla_yeniden_isleme_cogaltmaz(self):
        video = video_yaz(gecici_yol("uzun.avi"), 34)

        def isle(onay):
            motor = TespitMotoru(model=SahteModel(), onay_kare_sayisi=onay)
            return YolHasarTespitSistemi(kaynak=video, headless=True, motor=motor).calistir()

        isle(28)  # ilk çalışma hasarı çok geç onaylıyor: onay karesi eşleşmesi tutmaz
        ozet = isle(2)
        self.assertEqual((ozet["toplam_kayit"], ozet["yeni_kayit"]), (1, 0))
        self.assertEqual(len(os.listdir(config.KANITLAR_DIZINI)), 1, "kopyanın fotoğrafı da silinmeli")

    def test_yanlis_alarm_butceye_ve_haritaya_girmez(self):
        vt = VeritabaniYoneticisi()
        a, b = vt.ekle(kayit()), vt.ekle(kayit())
        vt.durum_guncelle(b, "Hatali Tespit")
        kayitlar = vt.tum_hasarlari_getir()
        ozet = vt.istatistik_ozeti(kayitlar)
        self.assertEqual((ozet["toplam_kayit"], ozet["durum_dagilimi"]["Hatali Tespit"]), (1, 1))
        self.assertEqual(ozet["maliyet_ozeti"], vt.istatistik_ozeti(kayitlar[:1])["maliyet_ozeti"])
        self.assertEqual([f["id"] for f in CBSAktarici.geojson_sozlugu_olustur(kayitlar)["features"]], [a])
        with open(KurumsalRaporUretici().rapor_olustur(), encoding="utf-8") as f:
            self.assertNotIn(f"#{b}</b>", f.read())

    def test_ekibin_dokundugu_kayit_silinmez(self):
        vt = VeritabaniYoneticisi()
        i = vt.ekle(kayit())
        vt.durum_guncelle(i, "Ekibe Atandi")
        self.assertFalse(vt.sil(i))

    def test_onarilan_yerde_yeniden_hasar_isaretlenir(self):
        iz = gecici_yol("iz.csv")
        with open(iz, "w") as f:
            f.write("saniye,enlem,boylam\n0,39.9,32.8\n10,39.9,32.8\n")

        def gec(kayma):  # her geçiş ayrı bir video, aynı konum
            video = video_yaz(gecici_yol(f"gecis{kayma}.avi"), 12, cukurlar=((300 + kayma, 190),))
            YolHasarTespitSistemi(kaynak=video, headless=True, gps_izi=iz,
                                  motor=TespitMotoru(model=SahteModel())).calistir()
            return VeritabaniYoneticisi().tum_hasarlari_getir()

        vt = VeritabaniYoneticisi()
        self.assertIsNone(gec(0)[0]["onceki_onarim"])
        vt.durum_guncelle(1, "Onarildi")
        kayitlar = gec(10)
        self.assertEqual([k["onceki_onarim"] for k in kayitlar], [None, 1])
        self.assertEqual(vt.istatistik_ozeti()["tekrar_eden_onarim"], 1)
        kayitlar = gec(20)  # üçüncü geçiş takip kaydına sayılır, üçüncü kayıt açılmaz
        self.assertEqual((len(kayitlar), kayitlar[1]["gecis_sayisi"]), (2, 2))
        with open(KurumsalRaporUretici().rapor_olustur(), encoding="utf-8") as f:
            self.assertIn("Onarılan #1 noktasında", f.read())

    def test_video_dongusu_cogaltmaz(self):
        ozet = calistir(self.video, dongu=True, max_kare=60)
        self.assertEqual(ozet["toplam_kayit"], 1)

    def test_sifirlama_once_yedekler(self):
        calistir(self.video)
        calistir(self.video, sifirla=True)
        yedekler = [f for f in os.listdir(config.VERI_DIZINI) if ".yedek_" in f]
        self.assertEqual(len(yedekler), 1)
        eski = VeritabaniYoneticisi(os.path.join(config.VERI_DIZINI, yedekler[0]))
        self.assertEqual(len(eski.tum_hasarlari_getir()), 1)

    def test_simulasyon_isaretlenir(self):
        calistir(self.video, gps_simulasyon=True)
        k = VeritabaniYoneticisi().tum_hasarlari_getir()[0]
        self.assertTrue(k["gps"]["simule"])
        with open(config.KURUMSAL_RAPOR_HTML, encoding="utf-8") as f:
            self.assertIn("SİMÜLASYON", f.read())

    def test_video_kaydi(self):
        ozet = calistir(self.video, kaydet_video="cikti.mp4")
        with KameraYoneticisi(ozet["video_cikti_yolu"]) as ky:
            self.assertEqual(ky.toplam_kare, 20)

    def test_olmayan_kaynak_baska_videoya_dusmez(self):
        with self.assertRaises(FileNotFoundError):
            KameraYoneticisi("olmayan_video.mp4")

    def test_kopan_canli_kaynak_yeniden_acilir_ve_sonunda_biter(self):
        ky = KameraYoneticisi(self.video, maks_yeniden_deneme=1, yeniden_deneme_bekleme_sn=0.01)
        ky.canli_mi = True  # dosya bitince bağlantı kopmuş gibi davranır
        with ky:
            okunan = 0
            while ky.kare_oku()[0] and okunan < 200:
                okunan += 1
        self.assertGreater(okunan, 0)

    def test_parola_gorunen_ada_yazilmaz(self):
        ad = KameraYoneticisi("rtsp://admin:gizli@10.0.0.5/akis").gorunen_ad
        self.assertNotIn("gizli", ad)


class Veritabani(unittest.TestCase):
    def setUp(self):
        veriyi_temizle()
        self.vt = VeritabaniYoneticisi()

    def test_durum_dogrulama(self):
        i = self.vt.ekle(kayit())
        with self.assertRaises(ValueError):
            self.vt.durum_guncelle(i, "Bitti")
        self.assertFalse(self.vt.durum_guncelle(999, "Onarildi"))
        self.vt.durum_guncelle(i, "Ekibe Atandi", "x" * 2000)
        self.assertEqual(len(self.vt.getir(i)["ekip_notu"]), 500)

    def test_gercek_gps_yakin_kayit(self):
        i = self.vt.ekle(kayit(enlem=39.92, boylam=32.85, konum_simule=False))
        self.assertEqual(self.vt.yakinda_bul(39.92001, 32.85001)["id"], i)
        self.assertIsNone(self.vt.yakinda_bul(39.9202, 32.85))
        self.vt.durum_guncelle(i, "Onarildi")
        self.assertIsNone(self.vt.yakinda_bul(39.92, 32.85), "onarılan yerde yeni çukur yeni kayıttır")

    def test_simule_konum_birlestirmede_kullanilmaz(self):
        self.vt.ekle(kayit(enlem=39.92, boylam=32.85, konum_simule=True))
        self.assertIsNone(self.vt.yakinda_bul(39.92, 32.85))

    def test_disa_aktarim_kacislama(self):
        i = self.vt.ekle(kayit(enlem=39.92, boylam=32.85, konum_aciklama="<b>&", konum_simule=False))
        self.vt.durum_guncelle(i, "Beklemede", '=HYPERLINK("http://x")<script>alert(1)</script>')
        kayitlar = self.vt.tum_hasarlari_getir()
        satir = next(csv.DictReader(io.StringIO(csv_metni(kayitlar).lstrip("﻿"))))
        self.assertTrue(satir["ekip_notu"].startswith("'="))
        ET.fromstring(CBSAktarici.kml_metni_olustur(kayitlar))
        with open(KurumsalRaporUretici().rapor_olustur(), encoding="utf-8") as f:
            self.assertNotIn("<script>alert", f.read())

    def test_konumsuz_geojson(self):
        self.vt.ekle(kayit())
        g = CBSAktarici.geojson_sozlugu_olustur(self.vt.tum_hasarlari_getir())
        self.assertIsNone(g["features"][0]["geometry"])
        json.dumps(g)


class Telemetri(unittest.TestCase):
    def test_konum_bilinmiyorsa_yok(self):
        self.assertIsNone(TelemetriSaglayici(canli_dosya=gecici_yol("yok.json")).konum_getir(5))

    def test_csv_izinden_ara_deger(self):
        yol = gecici_yol("iz.csv")
        with open(yol, "w") as f:
            f.write("saniye,enlem,boylam\n0,39.0,32.0\n10,39.1,32.2\n")
        t = TelemetriSaglayici(gps_izi=yol)
        k = t.konum_getir(video_sn=5)
        self.assertEqual((k["enlem"], k["boylam"], k["simule"]), (39.05, 32.1, False))
        self.assertIsNone(t.konum_getir(video_sn=60))

    def test_gpx(self):
        yol = gecici_yol("iz.gpx")
        with open(yol, "w") as f:
            f.write('<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
                    '<trkpt lat="39.0" lon="32.0"><time>2026-01-01T10:00:00Z</time></trkpt>'
                    '<trkpt lat="39.2" lon="32.0"><time>2026-01-01T10:00:20Z</time></trkpt></trkseg></trk></gpx>')
        self.assertEqual(TelemetriSaglayici(gps_izi=yol).konum_getir(video_sn=10)["enlem"], 39.1)

    def test_bayat_canli_gps_kullanilmaz(self):
        yol = gecici_yol("canli_gps.json")
        with open(yol, "w") as f:
            json.dump({"enlem": 39.9, "boylam": 32.8}, f)
        t = TelemetriSaglayici(canli_dosya=yol)
        self.assertEqual(t.konum_getir()["enlem"], 39.9)
        os.utime(yol, (time.time() - 60, time.time() - 60))
        self.assertIsNone(t.konum_getir())

    def test_alarm_hasar_basina_bir(self):
        a = OperatorAlarmSistemi(log_yolu=gecici_yol("alarm.log"))
        t = [{"hasar_id": 3, "siddet": "Buyuk", "guven_yuzde": "%60"}]
        self.assertEqual(len(a.kontrol_et_ve_tetikle(t, 1)), 1)
        self.assertEqual(a.kontrol_et_ve_tetikle(t, 2), [])


if __name__ == "__main__":
    unittest.main()
