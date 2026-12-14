"""Video dosyası, USB kamera ve RTSP/HTTP akışı için tek arayüz."""

import argparse
import hashlib
import os
import threading
import time

import cv2

import config


class KameraYoneticisi:
    def __init__(self, kaynak=None, cozunurluk=None, maks_yeniden_deneme=None,
                 yeniden_deneme_bekleme_sn=1.0, dongu=False):
        """`maks_yeniden_deneme=None`: canlı kaynak gelene kadar dener (7/24)."""
        self.kaynak, self.canli_mi = self._kaynak_cozumle(kaynak)
        self.cozunurluk = cozunurluk
        self.maks_yeniden_deneme = maks_yeniden_deneme
        self.yeniden_deneme_bekleme_sn = yeniden_deneme_bekleme_sn
        self.dongu = dongu and not self.canli_mi
        self.cap = None
        self.kare_no = 0          # toplam okunan (döngüde artmaya devam eder)
        self.video_kare_no = 0    # dosyadaki konum
        self.tur_no = 0
        self.toplam_kare = 0
        self.kaynak_fps = 30.0
        self.anlik_fps = 0.0
        self.genislik = self.yukseklik = 0
        self._son_zaman = None
        self._okuyucu = None
        self._kosul = threading.Condition()
        self._son_kare = None
        self._sira = self._alinan = 0
        self._bitti = False

    @staticmethod
    def _kaynak_cozumle(kaynak):
        if kaynak is None:
            kaynak = config.VARSAYILAN_VIDEO
        if isinstance(kaynak, int):
            return kaynak, True
        metin = str(kaynak).strip()
        if metin.isdigit():
            return int(metin), True
        if metin.lower().startswith(("rtsp://", "rtmp://", "http://", "https://")):
            return metin, True
        for aday in (metin, os.path.join(config.PROJE_DIZINI, metin)):
            if os.path.isfile(aday):
                return os.path.abspath(aday), False
        # Başka bir videoya sessizce düşmek yanlış rapor üretir; dur.
        raise FileNotFoundError(f"Görüntü kaynağı bulunamadı: {metin}")

    @property
    def kimlik(self):
        """Aynı dosyanın yeniden işlendiğini tanımak için."""
        if self.canli_mi:
            return f"canli:{self.gorunen_ad}"
        with open(self.kaynak, "rb") as f:
            ozet = hashlib.sha1(f.read(1 << 20)).hexdigest()[:12]
        return f"dosya:{ozet}:{os.path.getsize(self.kaynak)}"

    @property
    def gorunen_ad(self):
        """Parola içeren akış adresleri log ve raporlara yazılmaz."""
        if isinstance(self.kaynak, int):
            return f"kamera {self.kaynak}"
        if self.canli_mi and "@" in self.kaynak:
            sema, _, kalan = self.kaynak.partition("://")
            return f"{sema}://***@{kalan.rsplit('@', 1)[1]}"
        return self.kaynak if self.canli_mi else os.path.basename(self.kaynak)

    def _ac(self):
        if isinstance(self.kaynak, int) and os.name == "nt":
            cap = cv2.VideoCapture(self.kaynak, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(self.kaynak)
        else:
            cap = cv2.VideoCapture(self.kaynak)
        if not cap.isOpened():
            cap.release()
            raise RuntimeError(f"Görüntü kaynağı açılamadı: {self.gorunen_ad}")
        if self.canli_mi and self.cozunurluk:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cozunurluk[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cozunurluk[1])
        return cap

    def baslat(self):
        self.kapat()
        self._bitti = False
        self.cap = self._ac()
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.kaynak_fps = float(fps) if fps and 0 < fps <= 240 else 30.0
        self.genislik = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.yukseklik = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.toplam_kare = 0 if self.canli_mi else int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.canli_mi:
            # İşleme yavaşsa tamponda eski kare birikmesin: ayrı iş parçacığı hep sonuncuyu tutar.
            self._okuyucu = threading.Thread(target=self._surekli_oku, daemon=True)
            self._okuyucu.start()
        return True

    def _surekli_oku(self):
        deneme = 0
        while not self._bitti:
            ok, kare = self.cap.read()
            if ok and kare is not None:
                deneme = 0
                with self._kosul:
                    self._son_kare = kare
                    self._sira += 1
                    self._kosul.notify_all()
                continue
            deneme += 1
            if self.maks_yeniden_deneme is not None and deneme > self.maks_yeniden_deneme:
                break
            print(f"[UYARI] Bağlantı koptu ({self.gorunen_ad}), yeniden deneniyor ({deneme})...")
            time.sleep(min(30.0, self.yeniden_deneme_bekleme_sn * deneme))
            if self._bitti:
                break
            try:
                yeni = self._ac()
            except RuntimeError:
                continue
            self.cap.release()
            self.cap = yeni
        with self._kosul:
            self._bitti = True
            self._kosul.notify_all()

    def kare_oku(self):
        if self.cap is None:
            self.baslat()
        if self.canli_mi:
            with self._kosul:
                while self._sira == self._alinan and not self._bitti:
                    self._kosul.wait(0.5)
                if self._sira == self._alinan:
                    return False, None
                self._alinan, kare = self._sira, self._son_kare
        else:
            ok, kare = self.cap.read()
            if (not ok or kare is None) and self.dongu and self.video_kare_no > 0:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                self.video_kare_no = 0
                self.tur_no += 1
                ok, kare = self.cap.read()
            if not ok or kare is None:
                return False, None

        self.kare_no += 1
        self.video_kare_no += 1
        simdi = time.perf_counter()
        if self._son_zaman is not None and simdi > self._son_zaman:
            anlik = 1.0 / (simdi - self._son_zaman)
            self.anlik_fps = anlik if not self.anlik_fps else 0.85 * self.anlik_fps + 0.15 * anlik
        self._son_zaman = simdi
        self.yukseklik, self.genislik = kare.shape[:2]
        return True, kare

    @property
    def video_sn(self):
        return None if self.canli_mi else (self.video_kare_no - 1) / self.kaynak_fps

    def kapat(self):
        self._bitti = True
        if self._okuyucu is not None:
            self._okuyucu.join(timeout=3.0)
            if self._okuyucu.is_alive():
                self.cap = None  # okuma takılı: başka iş parçacığındaki nesneyi serbest bırakma
            self._okuyucu = None
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def __enter__(self):
        self.baslat()
        return self

    def __exit__(self, *hata):
        self.kapat()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kaynağı açıp birkaç kare okur")
    parser.add_argument("--kaynak", default=None)
    args = parser.parse_args()
    with KameraYoneticisi(args.kaynak, maks_yeniden_deneme=1) as ky:
        okunan = sum(1 for _ in range(30) if ky.kare_oku()[0])
        print(f"{ky.gorunen_ad}: {ky.genislik}x{ky.yukseklik} @ {ky.kaynak_fps:.2f} FPS, {okunan} kare okundu")
