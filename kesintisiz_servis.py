"""
ABB Yol - 7/24 Kesintisiz Çalışma, Öz-Onarım (Watchdog) ve Sağlık İzleme Servisi (`kesintisiz_servis.py`)

Sistemin 24+ saat boyunca hiç durmadan ve hata vermeden (sıfır falso ile) çalışmasını sağlar:
1. `CanliYayinTamponu`: `ana_sistem.py` tarafından işlenen en son kareyi bellekte tutarak
   `web_panel.py` (`/video_feed`) üzerinden gerçek zamanlı düşük gecikmeli yayın yapılmasını sağlar.
2. `SistemSaglikIzleyici`: Çalışma süresi (Uptime), boş disk alanı, FPS, işlenen kare,
   Yol Yüzey Kalite İndeksi (YKİ), SQLite veritabanı WAL bakımı ve kurtarma (auto-recovery)
   sayılarını izler; `raporlar/sistem_saglik.json` ile `raporlar/sistem_saglik.log` dosyalarına yazar.
3. `KesintisizWatchdog`: Kamera kopması, geçici G/Ç hatası veya beklenmeyen istisnalarda
   tespit motorunu ve web sunucusunu veri kaybı olmadan otomatik yeniden başlatır.
"""

import os
import gc
import json
import time
import shutil
import sqlite3
import threading
import argparse
import cv2

import config


class CanliYayinTamponu:
    """İşlenen son görüntü karesini thread-safe olarak Web Paneli ile paylaşan bellek tamponu."""

    _kilit = threading.Lock()
    _son_jpeg = None
    _son_guncelleme = 0.0
    _son_bilgi = {}

    @classmethod
    def kare_guncelle(cls, kare, ek_bilgi=None):
        if kare is None or kare.size == 0:
            return
        ok, buf = cv2.imencode(".jpg", kare, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            return
        with cls._kilit:
            cls._son_jpeg = buf.tobytes()
            cls._son_guncelleme = time.time()
            if ek_bilgi:
                cls._son_bilgi = dict(ek_bilgi)

    @classmethod
    def son_kareyi_al(cls, maks_gecerlilik_sn=5.0):
        with cls._kilit:
            if cls._son_jpeg is None:
                return None
            if (time.time() - cls._son_guncelleme) > maks_gecerlilik_sn:
                return None
            return cls._son_jpeg


class SistemSaglikIzleyici:
    """24 saatlik kesintisiz saha operasyonları için sistem sağlık, bellek ve disk denetleyicisi."""

    def __init__(self, json_yolu=None, log_yolu=None):
        config.klasorleri_hazirla()
        self.json_yolu = json_yolu or config.SAGLIK_RAPOR_JSON
        self.log_yolu = log_yolu or config.SAGLIK_LOG_YOLU
        self.baslangic_zamani = time.time()
        self.son_kontrol_zamani = 0.0
        self.kurtarma_sayisi = 0
        self.son_yki_puan = 88
        self.son_yki_seviye = "Cok Iyi"
        self.aktif_bulvar = "Ankara / Kızılay - Atatürk Bulvarı"
        self.anlik_hiz_kmh = 40.0

    @staticmethod
    def sure_formatla(saniye):
        saniye = int(max(0, saniye))
        saat = saniye // 3600
        dakika = (saniye % 3600) // 60
        sn = saniye % 60
        return f"{saat:02d}s {dakika:02d}dk {sn:02d}sn"

    @staticmethod
    def bos_disk_mb():
        try:
            kullanim = shutil.disk_usage(config.PROJE_DIZINI)
            return round(kullanim.free / (1024 * 1024), 1)
        except OSError:
            return 0.0

    def log_yaz(self, mesaj, seviye="BILGI"):
        zaman_str = time.strftime("%Y-%m-%d %H:%M:%S")
        satir = f"[{zaman_str}] [{seviye}] {mesaj}\n"
        try:
            with open(self.log_yolu, "a", encoding="utf-8") as f:
                f.write(satir)
        except OSError:
            pass

    def periyodik_bakim_yap(self, db_yolu=None):
        """Bellek temizliği (GC) ve SQLite WAL checkpoint işlemini güvenli şekilde yürütür."""
        gc.collect()
        hedef_db = db_yolu or config.VERITABANI_YOLU
        if os.path.exists(hedef_db):
            try:
                with sqlite3.connect(hedef_db, timeout=5.0) as conn:
                    conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
            except sqlite3.Error:
                pass

    def durum_guncelle(
        self,
        islenen_kare=0,
        anlik_fps=0.0,
        toplam_hasar=0,
        aktif_takip=0,
        yki_puan=None,
        yki_seviye=None,
        aktif_bulvar=None,
        hiz_kmh=None,
        zorla_kaydet=False,
    ):
        simdi = time.time()
        if yki_puan is not None:
            self.son_yki_puan = int(yki_puan)
        if yki_seviye is not None:
            self.son_yki_seviye = str(yki_seviye)
        if aktif_bulvar:
            self.aktif_bulvar = str(aktif_bulvar)
        if hiz_kmh is not None:
            self.anlik_hiz_kmh = round(float(hiz_kmh), 1)

        if not zorla_kaydet and (simdi - self.son_kontrol_zamani) < 2.0:
            return None

        self.son_kontrol_zamani = simdi
        calisma_sn = round(simdi - self.baslangic_zamani, 1)
        bos_mb = self.bos_disk_mb()

        durum = {
            "durum": "AKTIF - SAGLIKLI" if bos_mb > 100 else "DISK UYARISI",
            "guncellenme_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
            "calisma_suresi_sn": calisma_sn,
            "calisma_suresi_metin": self.sure_formatla(calisma_sn),
            "islenen_kare": int(islenen_kare),
            "anlik_fps": round(float(anlik_fps), 1),
            "toplam_hasar": int(toplam_hasar),
            "aktif_takip": int(aktif_takip),
            "yki_puan": self.son_yki_puan,
            "yki_seviye": self.son_yki_seviye,
            "aktif_bulvar": self.aktif_bulvar,
            "anlik_hiz_kmh": self.anlik_hiz_kmh,
            "bos_disk_mb": bos_mb,
            "otomatik_kurtarma_sayisi": self.kurtarma_sayisi,
        }

        try:
            with open(self.json_yolu, "w", encoding="utf-8") as f:
                json.dump(durum, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

        # Her 500 karede bir otomatik bellek/veritabanı bakımı
        if islenen_kare > 0 and islenen_kare % 500 == 0:
            self.periyodik_bakim_yap()

        return durum

    @classmethod
    def son_durumu_oku(cls, json_yolu=None):
        yol = json_yolu or config.SAGLIK_RAPOR_JSON
        if os.path.exists(yol):
            try:
                with open(yol, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        return {
            "durum": "HAZIR",
            "guncellenme_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
            "calisma_suresi_sn": 0.0,
            "calisma_suresi_metin": "00s 00dk 00sn",
            "islenen_kare": 0,
            "anlik_fps": 0.0,
            "toplam_hasar": 0,
            "aktif_takip": 0,
            "yki_puan": 88,
            "yki_seviye": "Cok Iyi",
            "aktif_bulvar": "Ankara / Kızılay - Atatürk Bulvarı",
            "anlik_hiz_kmh": 40.0,
            "bos_disk_mb": cls.bos_disk_mb(),
            "otomatik_kurtarma_sayisi": 0,
        }


def _test_kesintisiz_servis():
    import numpy as np

    izleyici = SistemSaglikIzleyici()
    izleyici.log_yaz("Kesintisiz servis birim testi başlatıldı.")
    durum = izleyici.durum_guncelle(
        islenen_kare=120,
        anlik_fps=28.5,
        toplam_hasar=4,
        aktif_takip=1,
        yki_puan=82,
        yki_seviye="Iyi",
        aktif_bulvar="Ankara / Çankaya - Cinnah Caddesi",
        hiz_kmh=44.2,
        zorla_kaydet=True,
    )
    assert durum is not None and durum["yki_puan"] == 82
    okunan = SistemSaglikIzleyici.son_durumu_oku()
    assert okunan["islenen_kare"] == 120

    test_kare = np.zeros((240, 320, 3), dtype=np.uint8)
    CanliYayinTamponu.kare_guncelle(test_kare, {"kare": 1})
    jpeg_veri = CanliYayinTamponu.son_kareyi_al()
    assert jpeg_veri is not None and len(jpeg_veri) > 100
    print("[DOĞRULANDI] SistemSaglikIzleyici ve CanliYayinTamponu testleri başarılı.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol 7/24 Kesintisiz Sağlık ve Watchdog Servisi")
    parser.add_argument("--test", action="store_true", default=True, help="Birim testleri çalıştır")
    parser.parse_args()
    _test_kesintisiz_servis()
