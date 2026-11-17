import os
import time
import argparse
import cv2

import config


class KameraYoneticisi:
    """
    Canlı kamera (USB/Webcam indeksleri, RTSP/HTTP IP kamera akışları) ve
    yerel video dosyalarını tek bir arayüz altında yöneten, bağlantı
    koptuğunda otomatik yeniden bağlanma (auto-reconnect) ve gerçek zamanlı
    FPS hesaplama özelliklerine sahip görüntü kaynağı yöneticisi.
    """

    def __init__(
        self,
        kaynak=None,
        cozunurluk=None,
        maks_yeniden_deneme=3,
        yeniden_deneme_bekleme_sn=1.0,
        dongu=False,
    ):
        """
        Args:
            kaynak: Kamera ID (int veya '0', '1'), RTSP/HTTP URL veya video dosya yolu.
                    None verilirse varsayılan video kaynağı kullanılır.
            cozunurluk: İsteğe bağlı (genislik, yukseklik) tuple'ı (canlı kamera için).
            maks_yeniden_deneme: Canlı yayın/kamera kopmalarında maksimum yeniden bağlanma denemesi.
            yeniden_deneme_bekleme_sn: Yeniden bağlanma denemeleri arasındaki bekleme süresi (saniye).
            dongu: Video dosyası bittiğinde başa sarıp sarmayacağı (bool).
        """
        self.ham_kaynak = kaynak
        self.kaynak, self.canli_mi = self._kaynak_cozumle(kaynak)
        self.cozunurluk = cozunurluk
        self.maks_yeniden_deneme = maks_yeniden_deneme
        self.yeniden_deneme_bekleme_sn = yeniden_deneme_bekleme_sn
        self.dongu = dongu

        self.cap = None
        self.acik_mi = False
        self.kare_no = 0
        self.toplam_kare = 0
        self.kaynak_fps = 30.0
        self.anlik_fps = 0.0
        self.genislik = 0
        self.yukseklik = 0
        self.baslangic_zamani = None
        self._son_kare_zamani = None

    def _kaynak_cozumle(self, kaynak):
        """Kaynağın canlı kamera mı yoksa video dosyası mı olduğunu belirler."""
        if kaynak is None:
            return config.VARSAYILAN_VIDEO, False

        # Tam sayı kamera indeksi (0, 1, ...)
        if isinstance(kaynak, int):
            return kaynak, True

        kaynak_str = str(kaynak).strip()

        # Sayısal metin ("0", "1" vb.)
        if kaynak_str.isdigit():
            return int(kaynak_str), True

        # Ağ akış protokolleri (RTSP, RTMP, HTTP, HTTPS)
        alt_str = kaynak_str.lower()
        if alt_str.startswith(("rtsp://", "rtmp://", "http://", "https://")):
            return kaynak_str, True

        # Yerel video dosyası kontrolü
        if os.path.exists(kaynak_str):
            return os.path.abspath(kaynak_str), False

        # Proje dizini içinde arama
        proje_ici_yol = os.path.join(config.PROJE_DIZINI, kaynak_str)
        if os.path.exists(proje_ici_yol):
            return proje_ici_yol, False

        # Eğer 'video2.mp4' gibi eksik bir dosya istendiyse varsayılan videoya düş
        if os.path.exists(config.VARSAYILAN_VIDEO):
            print(
                f"[UYARI] '{kaynak_str}' bulunamadı. Varsayılan video kullanılıyor: "
                f"{config.VARSAYILAN_VIDEO}"
            )
            return config.VARSAYILAN_VIDEO, False

        return kaynak_str, False

    def baslat(self):
        """Görüntü kaynağını açar ve meta verileri (çözünürlük, FPS, kare sayısı) okur."""
        if self.cap is not None:
            self.cap.release()

        # Windows üzerinde yerel USB kameralarda DirectShow (CAP_DSHOW) daha hızlı açılır
        if isinstance(self.kaynak, int) and os.name == "nt":
            self.cap = cv2.VideoCapture(self.kaynak, cv2.CAP_DSHOW)
            if not self.cap.isOpened():
                self.cap = cv2.VideoCapture(self.kaynak)
        else:
            self.cap = cv2.VideoCapture(self.kaynak)

        if not self.cap.isOpened():
            self.acik_mi = False
            raise RuntimeError(f"Görüntü kaynağı açılamadı: {self.kaynak}")

        if self.canli_mi and self.cozunurluk is not None:
            hedef_w, hedef_h = self.cozunurluk
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, hedef_w)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hedef_h)

        fps = self.cap.get(cv2.CAP_PROP_FPS)
        if fps is None or fps <= 0 or fps != fps or fps > 240:
            self.kaynak_fps = 30.0
        else:
            self.kaynak_fps = float(fps)

        self.genislik = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.yukseklik = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.toplam_kare = 0 if self.canli_mi else int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))

        self.acik_mi = True
        if self.baslangic_zamani is None:
            self.baslangic_zamani = time.perf_counter()
        self._son_kare_zamani = time.perf_counter()
        return True

    def yeniden_baglan(self):
        """Canlı kamera veya IP akışı koptuğunda belirli sayıda yeniden bağlanmayı dener."""
        for deneme in range(1, self.maks_yeniden_deneme + 1):
            print(
                f"[UYARI] Kaynak bağlantısı koptu ({self.kaynak}). "
                f"Yeniden bağlanılıyor ({deneme}/{self.maks_yeniden_deneme})..."
            )
            time.sleep(self.yeniden_deneme_bekleme_sn)
            try:
                if self.baslat():
                    print(f"[BİLGİ] Kaynağa yeniden bağlanıldı: {self.kaynak}")
                    return True
            except RuntimeError:
                continue

        self.acik_mi = False
        return False

    def kare_oku(self):
        """
        Kaynaktan bir sonraki kareyi okur, anlık FPS değerini günceller.

        Returns:
            tuple: (basarili_mi: bool, kare: np.ndarray veya None)
        """
        if self.cap is None or not self.acik_mi:
            self.baslat()

        ret, frame = self.cap.read()

        if not ret or frame is None:
            # Video dosyasıysa ve döngü (loop) aktifse başa sar
            if not self.canli_mi and self.dongu and self.toplam_kare > 0:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = self.cap.read()

            # Canlı kamera ise otomatik yeniden bağlanmayı dene
            elif self.canli_mi and self.maks_yeniden_deneme > 0:
                if self.yeniden_baglan():
                    ret, frame = self.cap.read()

        if not ret or frame is None:
            self.acik_mi = False
            return False, None

        self.kare_no += 1
        simdi = time.perf_counter()
        dt = simdi - self._son_kare_zamani if self._son_kare_zamani else 0.0
        self._son_kare_zamani = simdi

        if dt > 0:
            anlik = 1.0 / dt
            # Üstel hareketli ortalama (EMA) ile kararlı FPS hesabı
            self.anlik_fps = anlik if self.anlik_fps == 0.0 else (0.85 * self.anlik_fps + 0.15 * anlik)

        # İlk karede boyutlar 0 okunduysa kare üzerinden güncelle
        if self.genislik == 0 or self.yukseklik == 0:
            self.yukseklik, self.genislik = frame.shape[:2]

        return True, frame

    @property
    def yol_ust_sinir(self):
        """ROI (Yol alanı) için üst sınır Y koordinatını döndürür."""
        return int(self.yukseklik * config.YOL_UST_SINIR_ORANI)

    @property
    def bekleme_suresi_ms(self):
        """cv2.waitKey için uygun bekleme süresini (milisaniye) döndürür."""
        if self.canli_mi:
            return 1
        return max(1, int(1000.0 / self.kaynak_fps))

    @property
    def gecen_sure(self):
        """Başlangıçtan itibaren geçen toplam süreyi saniye cinsinden döndürür."""
        if self.baslangic_zamani is None:
            return 0.0
        return time.perf_counter() - self.baslangic_zamani

    def bilgi_ozeti(self):
        """Kaynağın mevcut durumu ve meta verilerini sözlük olarak döndürür."""
        return {
            "kaynak": str(self.kaynak),
            "canli_mi": self.canli_mi,
            "acik_mi": self.acik_mi,
            "cozunurluk": f"{self.genislik}x{self.yukseklik}",
            "genislik": self.genislik,
            "yukseklik": self.yukseklik,
            "yol_ust_sinir_y": self.yol_ust_sinir,
            "kaynak_fps": round(self.kaynak_fps, 2),
            "anlik_fps": round(self.anlik_fps, 1),
            "okunan_kare": self.kare_no,
            "toplam_kare": self.toplam_kare,
            "gecen_sure_sn": round(self.gecen_sure, 2),
        }

    def kapat(self):
        """Kaynağı serbest bırakır."""
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.acik_mi = False

    def __enter__(self):
        self.baslat()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.kapat()

    def __iter__(self):
        if not self.acik_mi:
            self.baslat()
        return self

    def __next__(self):
        ret, frame = self.kare_oku()
        if not ret:
            self.kapat()
            raise StopIteration
        return frame


def _test_kamera_yoneticisi(kaynak=None, test_kare_sayisi=30, goster=False):
    """KameraYoneticisi sınıfını belirtilen kaynak üzerinde test eder."""
    print("=" * 68)
    print("ABB YOL - KAMERA VE VİDEO KAYNAĞI YÖNETİCİSİ TESTİ")
    print("=" * 68)

    with KameraYoneticisi(kaynak=kaynak, maks_yeniden_deneme=1) as ky:
        ozet_baslangic = ky.bilgi_ozeti()
        print(f"[BAŞLATILDI] Kaynak     : {ozet_baslangic['kaynak']}")
        print(f"[BİLGİ]      Canlı mı?  : {'Evet (Kamera/Akış)' if ky.canli_mi else 'Hayır (Video Dosyası)'}")
        print(f"[BİLGİ]      Çözünürlük : {ozet_baslangic['cozunurluk']} @ {ozet_baslangic['kaynak_fps']} FPS")
        print(f"[BİLGİ]      ROI Sınırı : Y > {ozet_baslangic['yol_ust_sinir_y']} px")

        okunan = 0
        while okunan < test_kare_sayisi:
            ret, kare = ky.kare_oku()
            if not ret:
                break
            okunan += 1

            if goster:
                cv2.line(kare, (0, ky.yol_ust_sinir), (ky.genislik, ky.yol_ust_sinir), (255, 255, 0), 1)
                cv2.putText(
                    kare,
                    f"Kare: {ky.kare_no} | FPS: {ky.anlik_fps:.1f}",
                    (15, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 255, 0),
                    2,
                )
                cv2.imshow("Kamera Yoneticisi Test", kare)
                if cv2.waitKey(ky.bekleme_suresi_ms) & 0xFF == ord("q"):
                    break

        if goster:
            cv2.destroyAllWindows()

        son_ozet = ky.bilgi_ozeti()
        print("-" * 68)
        print(f"[SONUÇ] Okunan Kare : {son_ozet['okunan_kare']} / {test_kare_sayisi}")
        print(f"[SONUÇ] Anlık FPS   : {son_ozet['anlik_fps']} FPS (Geçen süre: {son_ozet['gecen_sure_sn']} sn)")
        print("=" * 68)

        assert son_ozet["okunan_kare"] > 0, "Hiçbir kare okunamadı!"
        assert son_ozet["genislik"] > 0 and son_ozet["yukseklik"] > 0, "Geçersiz kare boyutu!"

    # Eksik dosya ('video2.mp4') verildiğinde varsayılan videoya düşme (fallback) testi
    with KameraYoneticisi(kaynak="video2.mp4") as ky_fallback:
        ret, kare = ky_fallback.kare_oku()
        assert ret and kare is not None, "Fallback video okuması başarısız!"
        print("[DOĞRULANDI] Eksik 'video2.mp4' kaynağı başarıyla varsayılan videoya yönlendirildi.")

    # Canlı kamera ve RTSP/HTTP kaynak çözümleme testleri
    ky_cam = KameraYoneticisi(kaynak="0")
    assert ky_cam.kaynak == 0 and ky_cam.canli_mi is True, "Kamera ID çözümleme hatası!"
    ky_rtsp = KameraYoneticisi(kaynak="rtsp://192.168.1.100:554/stream")
    assert ky_rtsp.canli_mi is True, "RTSP akış çözümleme hatası!"
    print("[DOĞRULANDI] Canlı kamera (ID=0) ve RTSP/HTTP URL kaynak çözümlemeleri başarılı.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol Kamera ve Video Kaynağı Yöneticisi")
    parser.add_argument("--kaynak", default=None, help="Kamera ID (0, 1), RTSP URL veya video dosya yolu")
    parser.add_argument("--kare-sayisi", type=int, default=30, help="Test sırasında okunacak kare sayısı")
    parser.add_argument("--goster", action="store_true", help="Kareleri ekranda göster")
    args = parser.parse_args()

    _test_kamera_yoneticisi(kaynak=args.kaynak, test_kare_sayisi=args.kare_sayisi, goster=args.goster)
