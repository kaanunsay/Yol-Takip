"""
ABB Yol - Yol Mühendislik Analizi, Maliyet Hesabı ve Yüzey Kalite İndeksi (`muhendislik_analizi.py`)

Belediye Fen İşleri ve Yol Bakım Dairesi standartlarına uygun olarak:
1. Tespit edilen her çukurun perspektif düzeltmeli tahmini gerçek boyutunu (cm x cm),
   yüzey alanını (m²), tahmini derinliğini (cm) ve onarım için gereken sıcak asfalt
   miktarını (kg) hesaplar.
2. Güncel birim fiyatlarla tahmini onarım maliyetini (TL) ve müdahale SLA süresini
   ('Acil - 24 Saat', 'Öncelikli - 72 Saat', 'Planlı - 7 Gün') belirler.
3. Görüntü karesi üzerindeki yol koridorunun (ROI) yüzey dokusunu (kenar/çatlak yoğunluğu)
   ve mevcut hasar şiddetlerini birleştirerek 0-100 arasında Yol Yüzey Kalite İndeksi
   (YKİ / Pavement Condition Index - PCI) hesaplar.
"""

import math
import argparse
import cv2
import numpy as np

import config


class MuhendislikAnalizcisi:
    """Yol hasarı fiziksel boyut, asfalt tonajı, onarım maliyeti ve YKİ (PCI) hesaplayıcı."""

    # Birim maliyet ve malzeme sabitleri (ABB Fen İşleri yaklaşık saha parametreleri)
    ASFALT_YOGUNLUK_KG_M3 = 2350.0       # Sıcak karışım asfalt yoğunluğu (kg/m³)
    ASFALT_KG_BIRIM_FIYAT_TL = 18.5      # Sıcak asfalt + bitüm bağlayıcı kg maliyeti (TL)
    ISCILIK_VE_EKIPMAN_TABAN_TL = {
        "Kucuk": 650.0,
        "Orta": 1450.0,
        "Buyuk": 3200.0,
    }
    TAHMINI_DERINLIK_CM = {
        "Kucuk": 3.5,
        "Orta": 6.5,
        "Buyuk": 11.0,
    }
    SLA_MUDUHALE_SURESI = {
        "Buyuk": "Acil Mudahele (24 Saat)",
        "Orta": "Oncelikli Bakim (72 Saat)",
        "Kucuk": "Planli Bakim (7 Gun)",
    }

    @classmethod
    def hasar_maliyeti_hesapla(cls, kutu, siddet, kare_genislik=640, kare_yukseklik=360):
        """
        Kutu koordinatları ve kamera perspektifine göre gerçek dünya fiziksel büyüklüklerini
        ve onarım maliyetini tahmin eder.

        Returns:
            dict:
                - tahmini_genislik_cm (float)
                - tahmini_uzunluk_cm (float)
                - tahmini_derinlik_cm (float)
                - alan_m2 (float)
                - gereken_asfalt_kg (float)
                - tahmini_maliyet_tl (float)
                - sla_suresi (str)
        """
        x1, y1, x2, y2 = map(float, kutu)
        kutu_w = max(1.0, x2 - x1)
        kutu_h = max(1.0, y2 - y1)
        alt_y = max(y1, y2)

        # Perspektif ölçek faktörü: Kameraya yakın (alt_y büyük) pikseller daha dar gerçek alanı,
        # ufka yakın (alt_y küçük) pikseller daha geniş gerçek alanı temsil eder.
        # Standart şerit genişliği (~3.5m = 350cm) üzerinden kalibrasyon:
        norm_y = min(1.0, max(0.35, alt_y / float(max(1, kare_yukseklik))))
        piksel_basina_cm_x = (360.0 / float(max(200, kare_genislik))) * (1.35 / norm_y)
        piksel_basina_cm_y = piksel_basina_cm_x * 1.45  # Kamera eğim açısı düzeltmesi

        gercek_w_cm = round(max(12.0, min(180.0, kutu_w * piksel_basina_cm_x)), 1)
        gercek_h_cm = round(max(12.0, min(220.0, kutu_h * piksel_basina_cm_y)), 1)
        derinlik_cm = cls.TAHMINI_DERINLIK_CM.get(siddet, 4.5)

        # Yama kesimi sırasında çukur etrafına %20 sağlam asfalt payı eklenir
        yama_alan_m2 = round((gercek_w_cm * 1.2 / 100.0) * (gercek_h_cm * 1.2 / 100.0), 3)
        yama_alan_m2 = max(0.04, yama_alan_m2)

        hacim_m3 = yama_alan_m2 * (derinlik_cm / 100.0)
        asfalt_kg = round(max(5.0, hacim_m3 * cls.ASFALT_YOGUNLUK_KG_M3), 1)

        malzeme_tutari = asfalt_kg * cls.ASFALT_KG_BIRIM_FIYAT_TL
        iscilik_tutari = cls.ISCILIK_VE_EKIPMAN_TABAN_TL.get(siddet, 650.0)
        toplam_maliyet_tl = round(malzeme_tutari + iscilik_tutari, 2)

        return {
            "tahmini_genislik_cm": gercek_w_cm,
            "tahmini_uzunluk_cm": gercek_h_cm,
            "tahmini_derinlik_cm": derinlik_cm,
            "alan_m2": yama_alan_m2,
            "gereken_asfalt_kg": asfalt_kg,
            "tahmini_maliyet_tl": toplam_maliyet_tl,
            "sla_suresi": cls.SLA_MUDUHALE_SURESI.get(siddet, "Planli Bakim (7 Gun)"),
        }

    @staticmethod
    def yuzey_kalite_indeksi_hesapla(kare, aktif_tespitler=None):
        """
        Yol koridoru (ROI) içindeki asfalt doku pürüzlülüğünü ve mevcut çukur
        tespitlerini değerlendirerek 0-100 arası Yol Yüzey Kalite İndeksi (YKİ / PCI)
        ve durum sınıfı ('Cok Iyi', 'Iyi', 'Orta', 'Kritik') döndürür.
        """
        aktif_tespitler = aktif_tespitler or []
        puan = 96.0

        # 1. Tespit edilen aktif çukurların şiddetine göre ceza puanı
        for t in aktif_tespitler:
            siddet = t.get("siddet", "Kucuk")
            if siddet == "Buyuk":
                puan -= 18.0
            elif siddet == "Orta":
                puan -= 10.0
            else:
                puan -= 5.0

        # 2. Görüntü ROI bölgesindeki yüzey pürüzlülüğü / çatlak yoğunluğu analizi
        if kare is not None and kare.size > 0:
            h, w = kare.shape[:2]
            y1 = int(h * config.YOL_UST_SINIR_ORANI)
            y2 = int(h * config.YOL_ALT_SINIR_ORANI)
            x1 = int(w * 0.22)
            x2 = int(w * 0.78)
            roi = kare[y1:y2, x1:x2]
            if roi.size > 0:
                gri = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
                kenarlar = cv2.Canny(gri, 70, 160)
                kenar_orani = float(np.count_nonzero(kenarlar)) / float(max(1, kenarlar.size))
                # Normal pürüzsüz asfaltta kenar oranı ~0.01-0.03 civarındadır
                puruzluluk_cezasi = min(14.0, max(0.0, (kenar_orani - 0.02) * 180.0))
                puan -= puruzluluk_cezasi

        yki_skor = int(round(max(15.0, min(100.0, puan))))
        if yki_skor >= 85:
            seviye = "Cok Iyi"
        elif yki_skor >= 70:
            seviye = "Iyi"
        elif yki_skor >= 50:
            seviye = "Orta"
        else:
            seviye = "Kritik"

        return {
            "yki_puan": yki_skor,
            "yki_seviye": seviye,
        }

    @classmethod
    def genel_maliyet_ozeti(cls, kayitlar):
        """Tüm kayıtlı hasarların toplam alan, asfalt tonajı ve bütçe özetini hesaplar."""
        toplam_alan_m2 = 0.0
        toplam_asfalt_kg = 0.0
        toplam_maliyet_tl = 0.0

        for k in kayitlar:
            muh = k.get("muhendislik")
            if not muh:
                kutu = k.get("kutu", [280, 220, 310, 240])
                muh = cls.hasar_maliyeti_hesapla(kutu, k.get("siddet", "Orta"))
            toplam_alan_m2 += float(muh.get("alan_m2", 0.0))
            toplam_asfalt_kg += float(muh.get("gereken_asfalt_kg", 0.0))
            toplam_maliyet_tl += float(muh.get("tahmini_maliyet_tl", 0.0))

        return {
            "toplam_onaranacak_alan_m2": round(toplam_alan_m2, 2),
            "toplam_gereken_asfalt_kg": round(toplam_asfalt_kg, 1),
            "toplam_tahmini_maliyet_tl": round(toplam_maliyet_tl, 2),
        }


def _test_muhendislik_analizi():
    kucuk = MuhendislikAnalizcisi.hasar_maliyeti_hesapla([300, 240, 314, 250], "Kucuk", 640, 360)
    buyuk = MuhendislikAnalizcisi.hasar_maliyeti_hesapla([310, 220, 365, 280], "Buyuk", 640, 360)

    assert buyuk["alan_m2"] > kucuk["alan_m2"], "Büyük hasar alanı küçükten fazla olmalı!"
    assert buyuk["gereken_asfalt_kg"] > kucuk["gereken_asfalt_kg"]
    assert buyuk["tahmini_maliyet_tl"] > kucuk["tahmini_maliyet_tl"]

    ornek_kare = np.full((360, 640, 3), 110, dtype=np.uint8)
    yki_temiz = MuhendislikAnalizcisi.yuzey_kalite_indeksi_hesapla(ornek_kare, [])
    yki_hasarli = MuhendislikAnalizcisi.yuzey_kalite_indeksi_hesapla(
        ornek_kare, [{"siddet": "Buyuk"}, {"siddet": "Orta"}]
    )
    assert yki_temiz["yki_puan"] > yki_hasarli["yki_puan"]
    print("[DOĞRULANDI] MuhendislikAnalizcisi (boyut, tonaj, maliyet ve YKİ/PCI) testleri başarılı.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol Mühendislik ve Maliyet Analizi Modülü")
    parser.add_argument("--test", action="store_true", default=True, help="Birim testleri çalıştır")
    parser.parse_args()
    _test_muhendislik_analizi()
