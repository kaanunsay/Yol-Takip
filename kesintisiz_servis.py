"""Canlı kare paylaşımı ve sistem sağlık kaydı."""

import json
import os
import shutil
import time

import cv2

import config


class CanliYayinTamponu:
    """İşlenen son kareyi dosyaya yazar; panel ayrı süreçte çalışsa da görür."""

    def __init__(self, yol=None, aralik_sn=0.15):
        self.yol = yol or config.CANLI_KARE_YOLU
        self.aralik_sn = aralik_sn
        self._son = 0.0

    def kare_guncelle(self, kare):
        if kare is None or time.time() - self._son < self.aralik_sn:
            return
        ok, jpg = cv2.imencode(".jpg", kare, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if ok:
            try:
                config.atomik_yaz(self.yol, jpg.tobytes())
                self._son = time.time()
            except OSError:
                pass  # canlı görüntü kritik değil

    @staticmethod
    def son_kareyi_al(maks_yas_sn=3.0, yol=None):
        yol = yol or config.CANLI_KARE_YOLU
        try:
            if time.time() - os.path.getmtime(yol) > maks_yas_sn:
                return None
            with open(yol, "rb") as f:
                return f.read()
        except OSError:
            return None


class SistemSaglikIzleyici:
    MAKS_LOG_BAYT = 2 * 1024 * 1024

    def __init__(self, json_yolu=None, log_yolu=None):
        config.klasorleri_hazirla()
        self.json_yolu = json_yolu or config.SAGLIK_RAPOR_JSON
        self.log_yolu = log_yolu or config.SAGLIK_LOG_YOLU
        self.baslangic = time.time()
        self.son_yazim = 0.0
        self.kurtarma_sayisi = 0

    @staticmethod
    def sure_formatla(saniye):
        saniye = int(max(0, saniye))
        return f"{saniye // 3600:02d}s {saniye % 3600 // 60:02d}dk {saniye % 60:02d}sn"

    def log_yaz(self, mesaj, seviye="BILGI"):
        try:
            if os.path.exists(self.log_yolu) and os.path.getsize(self.log_yolu) > self.MAKS_LOG_BAYT:
                os.replace(self.log_yolu, self.log_yolu + ".1")
            with open(self.log_yolu, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{seviye}] {mesaj}\n")
        except OSError:
            pass

    def durum_guncelle(self, zorla=False, calisiyor=True, **bilgi):
        simdi = time.time()
        if not zorla and simdi - self.son_yazim < 2.0:
            return None
        self.son_yazim = simdi
        bos_mb = round(shutil.disk_usage(config.VERI_DIZINI).free / 1048576, 1)
        durum = {
            "durum": ("DISK UYARISI" if bos_mb < 500 else "AKTIF") if calisiyor else "DURDU",
            "guncellenme_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
            "calisma_suresi_sn": round(simdi - self.baslangic, 1),
            "calisma_suresi_metin": self.sure_formatla(simdi - self.baslangic),
            "bos_disk_mb": bos_mb,
            "otomatik_kurtarma_sayisi": self.kurtarma_sayisi,
            **bilgi,
        }
        try:
            config.atomik_yaz(self.json_yolu, json.dumps(durum, ensure_ascii=False, indent=2))
        except OSError:
            pass
        return durum

    @staticmethod
    def son_durumu_oku(json_yolu=None, bayat_sn=10.0):
        yol = json_yolu or config.SAGLIK_RAPOR_JSON
        try:
            with open(yol, encoding="utf-8") as f:
                durum = json.load(f)
            if durum.get("durum") != "DURDU" and time.time() - os.path.getmtime(yol) > bayat_sn:
                durum["durum"] = "YANIT YOK"
            return durum
        except (OSError, ValueError):
            return {"durum": "HENUZ CALISMADI"}
