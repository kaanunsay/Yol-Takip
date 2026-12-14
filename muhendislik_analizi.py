"""Onarım alanı, asfalt miktarı, maliyet ve yol yüzey kalite puanı.

Bunlar tek kameradan yapılan TAHMİNLERDİR: derinlik görüntüden ölçülemez,
şiddet sınıfına göre varsayılır; birim fiyatlar örnek değerlerdir.
"""

import cv2
import numpy as np


class MuhendislikAnalizcisi:
    ASFALT_YOGUNLUK_KG_M3 = 2350.0
    ASFALT_KG_BIRIM_FIYAT_TL = 18.5
    ISCILIK_VE_EKIPMAN_TABAN_TL = {"Kucuk": 650.0, "Orta": 1450.0, "Buyuk": 3200.0}
    VARSAYILAN_DERINLIK_CM = {"Kucuk": 3.5, "Orta": 6.5, "Buyuk": 11.0}
    SLA_SURESI = {
        "Buyuk": "Acil müdahale (24 saat)",
        "Orta": "Öncelikli bakım (72 saat)",
        "Kucuk": "Planlı bakım (7 gün)",
    }

    @classmethod
    def hasar_maliyeti_hesapla(cls, genislik_m, uzunluk_m, siddet):
        derinlik = cls.VARSAYILAN_DERINLIK_CM[siddet]
        # Yama kesiminde çukurun çevresinden %20 sağlam asfalt alınır.
        alan = max(0.04, round((genislik_m * 1.2) * (uzunluk_m * 1.2), 3))
        asfalt = max(5.0, round(alan * (derinlik / 100.0) * cls.ASFALT_YOGUNLUK_KG_M3, 1))
        maliyet = round(asfalt * cls.ASFALT_KG_BIRIM_FIYAT_TL + cls.ISCILIK_VE_EKIPMAN_TABAN_TL[siddet], 2)
        return {
            "tahmini_genislik_cm": round(genislik_m * 100, 1),
            "tahmini_uzunluk_cm": round(uzunluk_m * 100, 1),
            "tahmini_derinlik_cm": derinlik,
            "alan_m2": alan,
            "gereken_asfalt_kg": asfalt,
            "tahmini_maliyet_tl": maliyet,
            "sla_suresi": cls.SLA_SURESI[siddet],
        }

    @staticmethod
    def yuzey_kalite_indeksi_hesapla(kare, aktif_tespitler=None, bolge=None):
        """0-100 kaba gösterge: görünen hasarlar ve yol dokusundaki kenar yoğunluğu."""
        puan = 96.0
        for t in aktif_tespitler or []:
            puan -= {"Buyuk": 18.0, "Orta": 10.0}.get(t.get("siddet"), 5.0)
        if kare is not None and kare.size > 0:
            h, w = kare.shape[:2]
            x1, y1, x2, y2 = bolge or (int(w * 0.22), int(h * 0.45), int(w * 0.78), int(h * 0.89))
            roi = kare[y1:y2, x1:x2]
            if roi.size > 0:
                gri = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
                oran = np.count_nonzero(cv2.Canny(gri, 70, 160)) / float(gri.size)
                puan -= min(14.0, max(0.0, (oran - 0.02) * 180.0))
        skor = int(round(max(15.0, min(100.0, puan))))
        seviye = "Cok Iyi" if skor >= 85 else "Iyi" if skor >= 70 else "Orta" if skor >= 50 else "Kritik"
        return {"yki_puan": skor, "yki_seviye": seviye}

    @staticmethod
    def genel_maliyet_ozeti(kayitlar):
        def topla(alan):
            return sum(float((k.get("muhendislik") or {}).get(alan, 0.0)) for k in kayitlar)

        return {
            "toplam_onaranacak_alan_m2": round(topla("alan_m2"), 2),
            "toplam_gereken_asfalt_kg": round(topla("gereken_asfalt_kg"), 1),
            "toplam_tahmini_maliyet_tl": round(topla("tahmini_maliyet_tl"), 2),
        }
