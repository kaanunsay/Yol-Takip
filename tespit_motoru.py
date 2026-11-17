import os
import math
import time
import argparse
import cv2
import numpy as np
from ultralytics import YOLO

import config
from kamera_yoneticisi import KameraYoneticisi
from muhendislik_analizi import MuhendislikAnalizcisi


class TespitMotoru:
    """
    YOLOv8 tabanlı yol hasar tespit, gelişmiş ROI (Üst/Alt/Yan Yol Alanı) filtreleme,
    perspektif duyarlı şiddet (Küçük / Orta / Büyük) sınıflandırma, hız vektörü
    tahminli takip (tracking) ve zamansal doğrulama (temporal confirmation) motoru.
    """

    # Şiddet seviyesine göre BGR renk kodları
    SIDDET_RENKLERI = {
        "Kucuk": (0, 215, 255),   # Sarı / Kehribar
        "Orta": (0, 140, 255),    # Turuncu
        "Buyuk": (0, 0, 255),     # Kırmızı
    }

    def __init__(
        self,
        model_yolu=None,
        guven_esigi=None,
        iou_esigi=None,
        imgsz=None,
        yol_ust_sinir_orani=None,
        yol_alt_sinir_orani=None,
        takip_kayip_kare_siniri=None,
        takip_iou_esigi=None,
        takip_mesafe_esigi=None,
        onay_kare_sayisi=None,
    ):
        self.otomatik_hibrit = model_yolu is None or str(model_yolu).strip().lower() in ("auto", "hibrit")
        self.zorunlu_hibrit = str(model_yolu).strip().lower() == "hibrit" if model_yolu else False
        self.model_yolu = self._model_yolu_cozumle(
            None if self.otomatik_hibrit else model_yolu
        )
        self.guven_esigi = guven_esigi if guven_esigi is not None else config.GUVEN_ESIGI
        self.iou_esigi = iou_esigi if iou_esigi is not None else config.IOU_ESIGI
        self.imgsz = imgsz if imgsz is not None else config.GIRIS_COZUNURLUK
        self.yol_ust_sinir_orani = (
            yol_ust_sinir_orani if yol_ust_sinir_orani is not None else config.YOL_UST_SINIR_ORANI
        )
        self.yol_alt_sinir_orani = (
            yol_alt_sinir_orani if yol_alt_sinir_orani is not None else config.YOL_ALT_SINIR_ORANI
        )
        self.takip_kayip_kare_siniri = (
            takip_kayip_kare_siniri
            if takip_kayip_kare_siniri is not None
            else config.TAKIP_KAYIP_KARE_SINIRI
        )
        self.takip_iou_esigi = (
            takip_iou_esigi if takip_iou_esigi is not None else config.TAKIP_IOU_ESIGI
        )
        self.takip_mesafe_esigi = (
            takip_mesafe_esigi if takip_mesafe_esigi is not None else config.TAKIP_MESAFE_ESIGI
        )
        self.onay_kare_sayisi = (
            int(onay_kare_sayisi) if onay_kare_sayisi is not None else config.ONAY_KARE_SAYISI
        )

        self.model = YOLO(self.model_yolu)
        self.model_siniflari = getattr(self.model, "names", {0: "Cukur"})
        self._yedek_model = None
        self._yedek_model_siniflari = {0: "Cukur"}

        # Takip ve tekilleştirme durumu
        self._aday_sayaci = 0
        self.aktif_takipler = {}  # iz_id -> takip verisi (onaylı + aday)
        self.tum_hasarlar = {}    # hasar_id -> onaylanmış özet kayıt
        self.toplam_hasar_sayaci = 0
        self.islenen_kare_sayisi = 0
        self.toplam_ham_tespit = 0
        self.elenen_roi_sayisi = 0
        self.elenen_boyut_sayisi = 0

    def _model_yolu_cozumle(self, model_yolu):
        """Verilen model yolunu kontrol eder, bulunamazsa varsayılan en iyi modele düşer."""
        if model_yolu is not None:
            if os.path.exists(model_yolu):
                return os.path.abspath(model_yolu)
            proje_ici = os.path.join(config.PROJE_DIZINI, str(model_yolu))
            if os.path.exists(proje_ici):
                return proje_ici
            print(
                f"[UYARI] '{model_yolu}' modeli bulunamadı. "
                f"Varsayılan model kullanılıyor: {config.VARSAYILAN_MODEL}"
            )

        if not os.path.exists(config.VARSAYILAN_MODEL):
            raise FileNotFoundError(f"Model dosyası bulunamadı: {config.VARSAYILAN_MODEL}")
        return config.VARSAYILAN_MODEL

    def _yedek_modeli_getir(self):
        """HD videolar ve genel sahneler için ikincil YOLOv8s modelini (lazy) yükler."""
        if self._yedek_model is None and os.path.exists(config.YEDEK_GENEL_MODEL):
            if os.path.abspath(config.YEDEK_GENEL_MODEL) != os.path.abspath(self.model_yolu):
                self._yedek_model = YOLO(config.YEDEK_GENEL_MODEL)
                self._yedek_model_siniflari = getattr(self._yedek_model, "names", {0: "Cukur"})
        return self._yedek_model

    def sifirla(self):
        """Takip geçmişini ve sayaçları sıfırlar."""
        self._aday_sayaci = 0
        self.aktif_takipler.clear()
        self.tum_hasarlar.clear()
        self.toplam_hasar_sayaci = 0
        self.islenen_kare_sayisi = 0
        self.toplam_ham_tespit = 0
        self.elenen_roi_sayisi = 0
        self.elenen_boyut_sayisi = 0

    @staticmethod
    def iou_hesapla(kutu1, kutu2):
        """İki [x1, y1, x2, y2] kutusu arasındaki IoU (Intersection over Union) değerini hesaplar."""
        xA = max(kutu1[0], kutu2[0])
        yA = max(kutu1[1], kutu2[1])
        xB = min(kutu1[2], kutu2[2])
        yB = min(kutu1[3], kutu2[3])

        kesisim_w = max(0, xB - xA)
        kesisim_h = max(0, yB - yA)
        kesisim_alani = kesisim_w * kesisim_h
        if kesisim_alani <= 0:
            return 0.0

        alan1 = max(1, (kutu1[2] - kutu1[0]) * (kutu1[3] - kutu1[1]))
        alan2 = max(1, (kutu2[2] - kutu2[0]) * (kutu2[3] - kutu2[1]))
        birlesim_alani = float(alan1 + alan2 - kesisim_alani)
        return kesisim_alani / birlesim_alani if birlesim_alani > 0 else 0.0

    @staticmethod
    def io_min_hesapla(kutu1, kutu2):
        """
        İki kutunun kesişim alanının küçük olan kutunun alanına oranını (IoMin) hesaplar.
        Büyük bir çukurun içindeki veya kenarındaki alt-kutu parçalarını tekilleştirmek için kullanılır.
        """
        xA = max(kutu1[0], kutu2[0])
        yA = max(kutu1[1], kutu2[1])
        xB = min(kutu1[2], kutu2[2])
        yB = min(kutu1[3], kutu2[3])

        kesisim_w = max(0, xB - xA)
        kesisim_h = max(0, yB - yA)
        kesisim_alani = kesisim_w * kesisim_h
        if kesisim_alani <= 0:
            return 0.0

        alan1 = max(1, (kutu1[2] - kutu1[0]) * (kutu1[3] - kutu1[1]))
        alan2 = max(1, (kutu2[2] - kutu2[0]) * (kutu2[3] - kutu2[1]))
        min_alan = float(min(alan1, alan2))
        return kesisim_alani / min_alan if min_alan > 0 else 0.0

    @classmethod
    def kutular_ayni_hasar_mi(cls, kutu1, kutu2, olcek=1.0):
        """İki kutunun aynı fiziksel çukura ait olup olmadığını (IoU, IoMin ve merkez mesafesiyle) denetler."""
        if cls.iou_hesapla(kutu1, kutu2) > 0.24:
            return True
        if cls.io_min_hesapla(kutu1, kutu2) > 0.48:
            return True
        if cls.merkez_mesafesi(kutu1, kutu2) < (44.0 * olcek):
            return True
        return False

    @staticmethod
    def merkez_mesafesi(kutu1, kutu2):
        """İki kutunun merkez noktaları arasındaki Öklid mesafesini (piksel) hesaplar."""
        cx1 = (kutu1[0] + kutu1[2]) * 0.5
        cy1 = (kutu1[1] + kutu1[3]) * 0.5
        cx2 = (kutu2[0] + kutu2[2]) * 0.5
        cy2 = (kutu2[1] + kutu2[3]) * 0.5
        return math.hypot(cx1 - cx2, cy1 - cy2)

    @staticmethod
    def siddet_hesapla(kutu, kare_genislik, kare_yukseklik):
        """
        Hasar kutusunun ekrana ve yol perspektifine göre kapladığı alana bakarak
        hasar şiddetini ('Kucuk', 'Orta', 'Buyuk') ve alan oranını (%) belirler.
        """
        kutu_w = max(1, kutu[2] - kutu[0])
        kutu_h = max(1, kutu[3] - kutu[1])
        kutu_alani = kutu_w * kutu_h
        kare_alani = max(1, kare_genislik * kare_yukseklik)
        alan_orani_yuzde = (kutu_alani / float(kare_alani)) * 100.0
        genislik_orani = kutu_w / float(max(1, kare_genislik))

        # Perspektif duyarlı şiddet sınıflandırması
        if alan_orani_yuzde >= 0.32 or genislik_orani >= 0.042:
            siddet = "Buyuk"
        elif alan_orani_yuzde >= 0.12 or genislik_orani >= 0.028:
            siddet = "Orta"
        else:
            siddet = "Kucuk"

        return siddet, round(alan_orani_yuzde, 3)

    def kutu_filtrele(self, kutu, kare_genislik, kare_yukseklik):
        """
        Kutu koordinatlarını ROI (Yol üst/alt/yan sınırları) ve minimum/maksimum
        boyut kriterlerine göre denetler.

        Returns:
            tuple: (gecerli_mi: bool, elenme_nedeni: str veya None)
        """
        x1, y1, x2, y2 = kutu
        kutu_w = x2 - x1
        kutu_h = y2 - y1
        merkez_x = (x1 + x2) * 0.5

        yol_ust_sinir_y = int(kare_yukseklik * self.yol_ust_sinir_orani)
        yol_alt_sinir_y = int(kare_yukseklik * self.yol_alt_sinir_orani)
        yan_sinir_x = int(kare_genislik * config.YOL_YAN_SINIR_ORANI)

        # 1. ROI Filtresi: Üst gökyüzü/ufuk, alt araç kaputu/altyazı ve yan kaldırım bölgelerini ele
        if y1 <= yol_ust_sinir_y:
            return False, "roi_disi"
        if y2 > max(yol_alt_sinir_y, int(kare_yukseklik * 0.90)) and y1 > yol_alt_sinir_y:
            return False, "roi_disi"
        if merkez_x < yan_sinir_x or merkez_x > (kare_genislik - yan_sinir_x):
            return False, "roi_disi"

        # 2. Boyut Filtresi: Çok küçük gürültüleri veya tüm ekranı kaplayan hatalı kutuları ele
        olcek_x = max(0.8, kare_genislik / 640.0)
        olcek_y = max(0.8, kare_yukseklik / 360.0)
        min_w = int(round(config.MIN_KUTU_GENISLIK * min(1.3, olcek_x)))
        min_h = int(round(config.MIN_KUTU_YUKSEKLIK * min(1.3, olcek_y)))
        maks_w = int(kare_genislik * config.MAKS_KUTU_GENISLIK_ORANI)
        maks_h = int(kare_yukseklik * config.MAKS_KUTU_YUKSEKLIK_ORANI)

        if kutu_w < min_w or kutu_h < min_h or kutu_w > maks_w or kutu_h > maks_h:
            return False, "boyut_disi"

        # Aşırı ince/dikey direk veya tüm şeridi kesen yatay çizgi gürültülerini ele
        en_boy_orani = kutu_w / float(max(1, kutu_h))
        if en_boy_orani > 6.5 or en_boy_orani < 0.22:
            return False, "boyut_disi"

        return True, None

    def _etiket_normalize_et(self, sinif_id, sinif_sozlugu=None):
        """Modelin ham sınıf adını standart Türkçe etikete ('Cukur', 'Yol Hasari') dönüştürür."""
        sozluk = sinif_sozlugu if sinif_sozlugu is not None else self.model_siniflari
        ham_isim = str(sozluk.get(sinif_id, "Cukur"))
        return config.SINIF_ETIKET_HARITASI.get(ham_isim, "Cukur")

    @staticmethod
    def _tahmini_kutu(takip, kare_no):
        """Takibin son bilinen hız vektörüne (vx, vy) göre beklenen kutu konumunu tahmin eder."""
        dt = max(1, min(8, kare_no - takip["son_kare"]))
        vx = takip.get("vx", 0.0)
        vy = max(0.0, takip.get("vy", 1.5))  # Araç ileri giderken çukurlar aşağı (+y) hareket eder
        dx = int(round(vx * dt))
        dy = int(round(vy * dt))
        x1, y1, x2, y2 = takip["kutu"]
        return [x1 + dx, y1 + dy, x2 + dx, y2 + dy]

    def _takip_eslestir(self, kutu, kare_no, kare_genislik):
        """
        Mevcut kutuyu aktif takiplerle hem son konum hem de hız tahminli konum
        üzerinden IoU ve merkez/köşe yakınlığına göre eşleştirir.

        Returns:
            tuple: (iz_id: int, yeni_aday_mi: bool)
        """
        en_iyi_iz_id = None
        en_iyi_skor = -1.0
        olcek = max(1.0, kare_genislik / 640.0)
        dinamik_mesafe_esigi = self.takip_mesafe_esigi * olcek

        cx = (kutu[0] + kutu[2]) * 0.5
        cy = (kutu[1] + kutu[3]) * 0.5

        for iz_id, takip in self.aktif_takipler.items():
            if takip["son_kare"] == kare_no:
                # Aynı karede zaten eşleşmiş bir çukurun alt parçasıysa yeni iz açma
                if self.kutular_ayni_hasar_mi(kutu, takip["kutu"], olcek=olcek):
                    return iz_id, "cakisan_tekrar"
                continue

            onceki_kutu = takip["kutu"]
            tahmini_kutu = self._tahmini_kutu(takip, kare_no)

            iou_gercek = self.iou_hesapla(kutu, onceki_kutu)
            iou_tahmini = self.iou_hesapla(kutu, tahmini_kutu)
            io_min_gercek = self.io_min_hesapla(kutu, onceki_kutu)
            io_min_tahmini = self.io_min_hesapla(kutu, tahmini_kutu)
            iou_degeri = max(iou_gercek, iou_tahmini, io_min_gercek * 0.65, io_min_tahmini * 0.65)

            merkez_fark_gercek = self.merkez_mesafesi(kutu, onceki_kutu)
            merkez_fark_tahmini = self.merkez_mesafesi(kutu, tahmini_kutu)
            merkez_fark = min(merkez_fark_gercek, merkez_fark_tahmini)

            onceki_cx, onceki_cy = takip["merkez"]
            dy = cy - onceki_cy
            dx = abs(cx - onceki_cx)

            # Araç ileri hareket ederken çukur ekranda aynı şerit hattında aşağı (+y) ilerler
            yon_uygun = dy >= (-24.0 * olcek)
            serit_ici_ilerleme = (dx <= 48.0 * olcek) and (-16.0 * olcek <= dy <= 105.0 * olcek)
            iou_uygun = iou_degeri >= self.takip_iou_esigi
            mesafe_uygun = (
                yon_uygun
                and (
                    merkez_fark <= dinamik_mesafe_esigi
                    or serit_ici_ilerleme
                )
            )

            if iou_uygun or mesafe_uygun:
                mesafe_skoru = max(0.0, 1.0 - (merkez_fark / (dinamik_mesafe_esigi * 1.9)))
                onay_bonusu = 0.30 if takip.get("onaylandi", False) else 0.0
                skor = (iou_degeri * 2.2) + mesafe_skoru + onay_bonusu
                if skor > en_iyi_skor:
                    en_iyi_skor = skor
                    en_iyi_iz_id = iz_id

        if en_iyi_iz_id is not None:
            return en_iyi_iz_id, False

        self._aday_sayaci += 1
        return self._aday_sayaci, True

    def _model_cikarimi_yap(self, model_obj, sinif_sozlugu, kare, w, h):
        """Verilen YOLO modeliyle çıkarım yapar ve ROI/boyut filtrelerini uygular."""
        results = model_obj.predict(
            source=kare,
            conf=self.guven_esigi,
            iou=self.iou_esigi,
            imgsz=self.imgsz,
            verbose=False,
        )
        gecerli_kutular = []
        if results and len(results) > 0 and results[0].boxes is not None:
            for box in results[0].boxes:
                conf = float(box.conf[0])
                cls_id = int(box.cls[0]) if box.cls is not None else 0
                # İkincil modelde 'object' (cls=1) yerine yalnızca çukur (cls=0) sınıfını al
                if len(sinif_sozlugu) > 1 and cls_id != 0:
                    continue

                x1, y1, x2, y2 = map(int, box.xyxy[0])
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(w - 1, x2), min(h - 1, y2)

                self.toplam_ham_tespit += 1
                gecerli, neden = self.kutu_filtrele((x1, y1, x2, y2), w, h)
                if not gecerli:
                    if neden == "roi_disi":
                        self.elenen_roi_sayisi += 1
                    else:
                        self.elenen_boyut_sayisi += 1
                    continue

                tur = self._etiket_normalize_et(cls_id, sinif_sozlugu)
                gecerli_kutular.append((x1, y1, x2, y2, conf, tur))
        return gecerli_kutular

    def kare_isle(self, kare, kare_no=None, cizim_yap=True):
        """
        Tek bir görüntü karesi üzerinde yol hasarı tespiti, ROI filtrelemesi,
        zamansal doğrulamalı tekilleştirme (tracking) ve görselleştirme yapar.

        Returns:
            dict:
                - kare_no (int)
                - tespitler (list[dict]): Bu karedeki onaylanmış geçerli tespitler
                - yeni_hasarlar (list[dict]): İlk kez bu karede onaylanan tekil hasarlar
                - guncellenen_hasarlar (list[dict]): Daha net/yakın açı yakalanan mevcut hasarlar
                - aktif_takip_sayisi (int)
                - toplam_tekil_hasar (int)
                - yol_ust_sinir_y (int)
                - cizimli_kare (np.ndarray)
        """
        if kare is None or kare.size == 0:
            raise ValueError("İşlenecek görüntü karesi boş veya geçersiz!")

        self.islenen_kare_sayisi += 1
        if kare_no is None:
            kare_no = self.islenen_kare_sayisi

        h, w = kare.shape[:2]
        yol_ust_sinir_y = int(h * self.yol_ust_sinir_orani)

        # 1. Birincil model çıkarımı
        ham_kutular = self._model_cikarimi_yap(self.model, self.model_siniflari, kare, w, h)

        # 2. Otomatik Hibrit / HD Yedek Model Desteği (ör. 1280x720 videolar veya zorunlu hibrit mod)
        if self.zorunlu_hibrit or (self.otomatik_hibrit and len(ham_kutular) == 0 and w >= 1000):
            yedek = self._yedek_modeli_getir()
            if yedek is not None:
                ek_kutular = self._model_cikarimi_yap(
                    yedek, self._yedek_model_siniflari, kare, w, h
                )
                for ek in ek_kutular:
                    # Çakışan kutu yoksa ekle
                    if not any(self.iou_hesapla(ek[:4], m[:4]) > 0.30 for m in ham_kutular):
                        ham_kutular.append(ek)

        # Yüksek güven skoruna sahip kutuları önce eşleştir ve kare içi çakışmaları (IoU + IoMin + Merkez) temizle
        olcek = max(1.0, w / 640.0)
        ham_kutular.sort(key=lambda item: item[4], reverse=True)
        filtrelenmis_kutular = []
        for aday in ham_kutular:
            if not any(self.kutular_ayni_hasar_mi(aday[:4], secilen[:4], olcek=olcek) for secilen in filtrelenmis_kutular):
                filtrelenmis_kutular.append(aday)

        tespitler = []
        yeni_hasarlar = []
        guncellenen_hasarlar = []
        zaman_damgasi = time.strftime("%Y-%m-%d %H:%M:%S")

        for x1, y1, x2, y2, conf, tur in filtrelenmis_kutular:
            kutu = [x1, y1, x2, y2]
            iz_id, yeni_aday_mi = self._takip_eslestir(kutu, kare_no, w)
            if yeni_aday_mi == "cakisan_tekrar":
                continue

            siddet, alan_orani = self.siddet_hesapla(kutu, w, h)
            merkez = (int((x1 + x2) * 0.5), int((y1 + y2) * 0.5))

            if yeni_aday_mi:
                hemen_onayla = (self.onay_kare_sayisi <= 1) or (conf >= config.ANINDA_ONAY_GUVEN_ESIGI)
                if hemen_onayla:
                    self.toplam_hasar_sayaci += 1
                    hasar_id = self.toplam_hasar_sayaci
                else:
                    hasar_id = None

                takip_kaydi = {
                    "iz_id": iz_id,
                    "hasar_id": hasar_id,
                    "onaylandi": hemen_onayla,
                    "tur": tur,
                    "kutu": kutu,
                    "merkez": merkez,
                    "vx": 0.0,
                    "vy": 2.0,
                    "ilk_kare": kare_no,
                    "son_kare": kare_no,
                    "gorulme_sayisi": 1,
                    "ilk_guven": round(conf, 4),
                    "maks_guven": round(conf, 4),
                    "son_guven": round(conf, 4),
                    "en_iyi_kalite": round(conf * math.sqrt(max(0.05, alan_orani)), 4),
                    "siddet": siddet,
                    "alan_orani_yuzde": alan_orani,
                    "ilk_zaman": zaman_damgasi,
                }
                self.aktif_takipler[iz_id] = takip_kaydi
                if hemen_onayla:
                    self.tum_hasarlar[hasar_id] = takip_kaydi
                    bu_karede_onaylandi = True
                else:
                    bu_karede_onaylandi = False
                daha_iyi_aci = False
            else:
                takip_kaydi = self.aktif_takipler[iz_id]
                dt = max(1, kare_no - takip_kaydi["son_kare"])
                eski_cx, eski_cy = takip_kaydi["merkez"]
                anlik_vx = (merkez[0] - eski_cx) / float(dt)
                anlik_vy = (merkez[1] - eski_cy) / float(dt)
                takip_kaydi["vx"] = 0.6 * takip_kaydi.get("vx", 0.0) + 0.4 * anlik_vx
                takip_kaydi["vy"] = 0.6 * takip_kaydi.get("vy", 2.0) + 0.4 * max(0.0, anlik_vy)

                takip_kaydi["kutu"] = kutu
                takip_kaydi["merkez"] = merkez
                takip_kaydi["son_kare"] = kare_no
                takip_kaydi["gorulme_sayisi"] += 1
                takip_kaydi["son_guven"] = round(conf, 4)

                if conf > takip_kaydi["maks_guven"]:
                    takip_kaydi["maks_guven"] = round(conf, 4)
                if alan_orani > takip_kaydi["alan_orani_yuzde"]:
                    takip_kaydi["alan_orani_yuzde"] = alan_orani
                    takip_kaydi["siddet"] = siddet

                bu_karede_onaylandi = False
                if not takip_kaydi["onaylandi"]:
                    yeterli_gorulme = takip_kaydi["gorulme_sayisi"] >= self.onay_kare_sayisi
                    yuksek_guven_ikili = (takip_kaydi["gorulme_sayisi"] >= 2 and takip_kaydi["maks_guven"] >= 0.36)
                    if (
                        yeterli_gorulme
                        or yuksek_guven_ikili
                        or conf >= config.ANINDA_ONAY_GUVEN_ESIGI
                    ):
                        self.toplam_hasar_sayaci += 1
                        takip_kaydi["hasar_id"] = self.toplam_hasar_sayaci
                        takip_kaydi["onaylandi"] = True
                        self.tum_hasarlar[self.toplam_hasar_sayaci] = takip_kaydi
                        bu_karede_onaylandi = True

                # Daha yüksek güven veya daha yakın/büyük görünüm kontrolü
                yeni_kalite = round(conf * math.sqrt(max(0.05, alan_orani)), 4)
                daha_iyi_aci = False
                if (
                    takip_kaydi["onaylandi"]
                    and not bu_karede_onaylandi
                    and yeni_kalite > takip_kaydi.get("en_iyi_kalite", 0.0) * 1.12
                ):
                    takip_kaydi["en_iyi_kalite"] = yeni_kalite
                    daha_iyi_aci = True

            # Yalnızca onaylanmış (gerçek) hasarları dışarıya ve ekrana raporla
            if takip_kaydi["onaylandi"]:
                hasar_id = takip_kaydi["hasar_id"]
                en_yuksek_guven = takip_kaydi["maks_guven"]
                muhendislik = MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
                    kutu, takip_kaydi["siddet"], w, h
                )
                tespit_bilgisi = {
                    "hasar_id": hasar_id,
                    "tur": tur,
                    "kutu": kutu,
                    "merkez": merkez,
                    "genislik": x2 - x1,
                    "yukseklik": y2 - y1,
                    "guven": round(en_yuksek_guven, 4),
                    "anlik_guven": round(conf, 4),
                    "guven_yuzde": f"%{int(round(en_yuksek_guven * 100))}",
                    "siddet": takip_kaydi["siddet"],
                    "alan_orani_yuzde": takip_kaydi["alan_orani_yuzde"],
                    "muhendislik": muhendislik,
                    "kare_no": kare_no,
                    "gorulme_sayisi": takip_kaydi["gorulme_sayisi"],
                    "yeni_mi": bu_karede_onaylandi,
                    "guncellendi_mi": daha_iyi_aci,
                    "zaman": zaman_damgasi,
                }
                tespitler.append(tespit_bilgisi)
                if bu_karede_onaylandi:
                    yeni_hasarlar.append(tespit_bilgisi)
                elif daha_iyi_aci:
                    guncellenen_hasarlar.append(tespit_bilgisi)

        # Uzun süre görünmeyen eski takipleri aktif listeden çıkar
        kayip_iz_listesi = [
            iz_id
            for iz_id, tk in self.aktif_takipler.items()
            if (kare_no - tk["son_kare"]) >= (
                self.takip_kayip_kare_siniri if tk.get("onaylandi") else max(5, self.takip_kayip_kare_siniri // 3)
            )
        ]
        for iz_id in kayip_iz_listesi:
            del self.aktif_takipler[iz_id]

        # 24 saatlik kesintisiz çalışmada bellek şişmesini önlemek için eski özet kayıtları sınırla
        maks_bellek = getattr(config, "MAKS_BELLEK_HASAR_KAYDI", 1000)
        if len(self.tum_hasarlar) > maks_bellek:
            silinecek_anahtarlar = sorted(self.tum_hasarlar.keys())[:-maks_bellek]
            for k_id in silinecek_anahtarlar:
                self.tum_hasarlar.pop(k_id, None)

        yki_bilgi = MuhendislikAnalizcisi.yuzey_kalite_indeksi_hesapla(kare, tespitler)
        onayli_aktif_sayisi = sum(1 for tk in self.aktif_takipler.values() if tk.get("onaylandi"))
        cizimli_kare = self.kare_uzerine_ciz(kare, tespitler, yol_ust_sinir_y) if cizim_yap else kare

        return {
            "kare_no": kare_no,
            "tespitler": tespitler,
            "yeni_hasarlar": yeni_hasarlar,
            "guncellenen_hasarlar": guncellenen_hasarlar,
            "aktif_takip_sayisi": onayli_aktif_sayisi,
            "toplam_tekil_hasar": self.toplam_hasar_sayaci,
            "yol_ust_sinir_y": yol_ust_sinir_y,
            "yki_puan": yki_bilgi["yki_puan"],
            "yki_seviye": yki_bilgi["yki_seviye"],
            "cizimli_kare": cizimli_kare,
        }

    def kare_uzerine_ciz(self, kare, tespitler, yol_ust_sinir_y=None):
        """Tespit kutularını, tekil ID/şiddet/maliyet etiketlerini ve perspektif ROI koridorunu kare üzerine çizer."""
        cizim = kare.copy()
        h, w = cizim.shape[:2]
        if yol_ust_sinir_y is None:
            yol_ust_sinir_y = int(h * self.yol_ust_sinir_orani)
        yol_alt_sinir_y = int(h * self.yol_alt_sinir_orani)
        yan_sinir_x = int(w * config.YOL_YAN_SINIR_ORANI)

        # Perspektif Yol Koridoru (Trapezoid ROI) çizimi
        ust_sol_x = int(w * 0.23)
        ust_sag_x = int(w * 0.77)
        alt_sol_x = yan_sinir_x
        alt_sag_x = w - yan_sinir_x
        poligon = np.array(
            [
                [ust_sol_x, yol_ust_sinir_y],
                [ust_sag_x, yol_ust_sinir_y],
                [alt_sag_x, yol_alt_sinir_y],
                [alt_sol_x, yol_alt_sinir_y],
            ],
            dtype=np.int32,
        )
        cv2.polylines(cizim, [poligon], isClosed=True, color=(220, 220, 0), thickness=1, lineType=cv2.LINE_AA)
        cv2.line(cizim, (0, yol_ust_sinir_y), (w, yol_ust_sinir_y), (255, 255, 0), 1)
        cv2.putText(
            cizim,
            "ROI Ust Sinir (Aktif Yol Koridoru)",
            (max(10, alt_sol_x), max(15, yol_ust_sinir_y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (255, 255, 0),
            1,
            cv2.LINE_AA,
        )

        for t in tespitler:
            x1, y1, x2, y2 = t["kutu"]
            renk = self.SIDDET_RENKLERI.get(t["siddet"], (0, 0, 255))
            muh = t.get("muhendislik") or {}
            alan_str = f" {muh['alan_m2']}m2" if "alan_m2" in muh else ""
            etiket = f"#{t['hasar_id']} {t['tur']} {t['guven_yuzde']} [{t['siddet']}{alan_str}]"

            cv2.rectangle(cizim, (x1, y1), (x2, y2), renk, 2)
            cv2.circle(cizim, t["merkez"], 3, renk, -1)

            # Etiket kutusunun ekran dışına taşmasını önle
            (tw, th), _ = cv2.getTextSize(etiket, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 2)
            tx = max(6, min(x1, w - tw - 6))
            ty = y1 - 8 if y1 - th - 12 > 60 else min(h - 10, y2 + th + 8)

            cv2.rectangle(cizim, (tx - 3, ty - th - 4), (tx + tw + 3, ty + 4), (20, 20, 20), -1)
            cv2.putText(
                cizim,
                etiket,
                (tx, ty),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                renk,
                2,
                cv2.LINE_AA,
            )

        return cizim

    def istatistik_ozeti(self):
        """Tespit motorunun çalışma istatistiklerini döndürür."""
        siddet_dagilimi = {"Kucuk": 0, "Orta": 0, "Buyuk": 0}
        for kayit in self.tum_hasarlar.values():
            s = kayit.get("siddet", "Kucuk")
            siddet_dagilimi[s] = siddet_dagilimi.get(s, 0) + 1

        onayli_aktif = sum(1 for tk in self.aktif_takipler.values() if tk.get("onaylandi"))

        return {
            "model_yolu": self.model_yolu,
            "guven_esigi": self.guven_esigi,
            "islenen_kare_sayisi": self.islenen_kare_sayisi,
            "toplam_ham_tespit": self.toplam_ham_tespit,
            "elenen_roi_sayisi": self.elenen_roi_sayisi,
            "elenen_boyut_sayisi": self.elenen_boyut_sayisi,
            "toplam_tekil_hasar": self.toplam_hasar_sayaci,
            "aktif_takip_sayisi": onayli_aktif,
            "siddet_dagilimi": siddet_dagilimi,
        }


def _test_tespit_motoru(kaynak=None, maks_kare=750, goster=False):
    """TespitMotoru sınıfını birim testleri ve gerçek video akışı ile doğrular."""
    print("=" * 72)
    print("ABB YOL - TESPİT, ROI FİLTRELEME VE TEKİLLEŞTİRME MOTORU TESTİ")
    print("=" * 72)

    motor = TespitMotoru()
    print(f"[MODEL] Yüklendi      : {motor.model_yolu}")
    print(f"[AYAR]  Güven Eşiği   : {motor.guven_esigi} | ROI Oranı: {motor.yol_ust_sinir_orani}")

    # 1. Birim Testler (IoU, Şiddet ve ROI Filtresi)
    iou_test = motor.iou_hesapla([100, 200, 200, 300], [120, 220, 220, 320])
    assert 0.45 < iou_test < 0.50, f"IoU hesaplama hatası: {iou_test}"

    gecerli_ust, neden_ust = motor.kutu_filtrele([200, 50, 260, 90], 640, 360)
    assert not gecerli_ust and neden_ust == "roi_disi", "ROI üst bölge filtresi çalışmadı!"

    gecerli_kucuk, neden_kucuk = motor.kutu_filtrele([200, 200, 205, 204], 640, 360)
    assert not gecerli_kucuk and neden_kucuk == "boyut_disi", "Küçük kutu filtresi çalışmadı!"

    siddet_k, _ = motor.siddet_hesapla([200, 220, 212, 230], 640, 360)
    siddet_b, _ = motor.siddet_hesapla([150, 200, 350, 320], 640, 360)
    assert siddet_k == "Kucuk" and siddet_b == "Buyuk", "Şiddet sınıflandırma hatası!"
    print("[DOĞRULANDI] Birim testler (IoU, ROI filtresi, boyut filtresi, şiddet hesabı) başarılı.")

    # 2. Gerçek Video Akışı Üzerinde Tarama ve Tekilleştirme Testi
    with KameraYoneticisi(kaynak=kaynak) as ky:
        while ky.kare_no < maks_kare:
            ret, kare = ky.kare_oku()
            if not ret:
                break

            sonuc = motor.kare_isle(kare, kare_no=ky.kare_no, cizim_yap=goster)

            for yeni in sonuc["yeni_hasarlar"]:
                print(
                    f"  -> [YENİ HASAR #{yeni['hasar_id']:02d}] Kare: {yeni['kare_no']:4d} | "
                    f"Tür: {yeni['tur']} | Güven: {yeni['guven_yuzde']} | "
                    f"Şiddet: {yeni['siddet']} (Alan: %{yeni['alan_orani_yuzde']})"
                )

            if goster:
                cv2.imshow("Tespit Motoru Test", sonuc["cizimli_kare"])
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

        if goster:
            cv2.destroyAllWindows()

    ozet = motor.istatistik_ozeti()
    print("-" * 72)
    print(f"[SONUÇ] İşlenen Kare        : {ozet['islenen_kare_sayisi']}")
    print(f"[SONUÇ] Toplam Ham Tespit   : {ozet['toplam_ham_tespit']}")
    print(f"[SONUÇ] ROI Dışı Elenen     : {ozet['elenen_roi_sayisi']}")
    print(f"[SONUÇ] Boyut Dışı Elenen   : {ozet['elenen_boyut_sayisi']}")
    print(f"[SONUÇ] Tekil Hasar Sayısı  : {ozet['toplam_tekil_hasar']}")
    print(f"[SONUÇ] Şiddet Dağılımı     : {ozet['siddet_dagilimi']}")
    print("=" * 72)

    assert ozet["islenen_kare_sayisi"] > 0, "Hiçbir kare işlenmedi!"
    assert ozet["toplam_tekil_hasar"] > 0, "Test videosunda hiç tekil hasar tespit edilemedi!"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol Tespit ve Tekilleştirme Motoru")
    parser.add_argument("--kaynak", default=None, help="Kamera ID veya video dosya yolu")
    parser.add_argument("--maks-kare", type=int, default=750, help="Test edilecek maksimum kare sayısı")
    parser.add_argument("--goster", action="store_true", help="Tespitleri ekranda göster")
    args = parser.parse_args()

    _test_tespit_motoru(kaynak=args.kaynak, maks_kare=args.maks_kare, goster=args.goster)
