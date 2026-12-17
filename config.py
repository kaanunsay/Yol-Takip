"""Merkezi yapılandırma.

Üretilen her şey (veritabanı, kanıt fotoğrafları, raporlar, videolar) tek bir
veri klasörüne yazılır: varsayılan `veri/`, `YOL_VERI_DIZINI` ortam değişkeniyle
değiştirilebilir. Kod klasörüne hiçbir çıktı yazılmaz.
"""

import os

PROJE_DIZINI = os.path.dirname(os.path.abspath(__file__))
VERI_DIZINI = os.path.abspath(os.environ.get("YOL_VERI_DIZINI") or os.path.join(PROJE_DIZINI, "veri"))

KANITLAR_DIZINI = os.path.join(VERI_DIZINI, "kanitlar")
KARELER_DIZINI = os.path.join(VERI_DIZINI, "kareler")  # çizimsiz kareler (yeniden eğitim için)
HAM_KARE_SAKLA = os.environ.get("YOL_HAM_KARE", "1") != "0"
RAPORLAR_DIZINI = os.path.join(VERI_DIZINI, "raporlar")
CIKTILAR_DIZINI = os.path.join(VERI_DIZINI, "ciktilar")

VERITABANI_YOLU = os.path.join(VERI_DIZINI, "yol_hasar.db")
JSON_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_raporu.json")
CSV_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_raporu.csv")
GEOJSON_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_haritasi.geojson")
KML_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_haritasi.kml")
KURUMSAL_RAPOR_HTML = os.path.join(RAPORLAR_DIZINI, "kurumsal_saha_raporu.html")
MODEL_KIYASLAMA_RAPORU_JSON = os.path.join(RAPORLAR_DIZINI, "model_karsilastirma.json")
SAGLIK_RAPOR_JSON = os.path.join(RAPORLAR_DIZINI, "sistem_saglik.json")
SAGLIK_LOG_YOLU = os.path.join(RAPORLAR_DIZINI, "sistem_saglik.log")
ALARM_LOG_YOLU = os.path.join(RAPORLAR_DIZINI, "kritik_alarmlar.log")
CANLI_KARE_YOLU = os.path.join(VERI_DIZINI, "canli.jpg")
CANLI_GPS_YOLU = os.path.join(VERI_DIZINI, "canli_gps.json")

ETIKET_YOLU = os.path.join(PROJE_DIZINI, "testler", "veri", "etiketler.json")
DOGRULAMA_ETIKET_YOLU = os.path.join(PROJE_DIZINI, "testler", "veri", "etiketler_dogrulama.json")

KURUM_ADI = os.environ.get("YOL_KURUM_ADI", "Ankara Büyükşehir Belediyesi")

# ── Model ──────────────────────────────────────────────────────
ADAY_MODELLER = [
    os.path.join(PROJE_DIZINI, "cukur_modeli.pt"),
    os.path.join(PROJE_DIZINI, "Pothole-bestYolov8s.pt"),
    os.path.join(PROJE_DIZINI, "pothole.pt"),
]
VARSAYILAN_MODEL = ADAY_MODELLER[0]
SINIF_ETIKET_HARITASI = {"Cukur": "Cukur", "pothole": "Cukur", "0": "Cukur", "object": "Yol Hasari"}

VARSAYILAN_VIDEO = os.path.join(PROJE_DIZINI, "videoplayback.mp4")

# Değerler `python degerlendir.py` ile testler/veri/etiketler.json üzerinde seçildi.
GUVEN_ESIGI = 0.20
HASSAS_GUVEN_ESIGI = 0.15   # --hassas: kayıtlı videolar için
IOU_ESIGI = 0.45
GIRIS_COZUNURLUK = 800

# ── Yol bölgesi ve kamera geometrisi ───────────────────────────
YOL_UST_SINIR_ORANI = 0.45   # bunun üstü (ufuk, gökyüzü) taranmaz
YOL_ALT_SINIR_ORANI = 0.89   # bunun altı (kaput, altyazı) taranmaz
YOL_UST_YARI_GENISLIK = 0.36  # ufka yakın kısımda ortadan sağa/sola (görüntü genişliği oranı)
UFUK_ORANI = 0.39            # ufuk çizgisinin yüksekliği; kameraya göre ayarlanır (--ufuk)
KAMERA_YUKSEKLIGI_M = 1.30   # kameranın yoldan yüksekliği (--kamera-yuksekligi)
YATAY_GORUS_ACISI = 90.0

MIN_KUTU_GENISLIK = 6        # 640 px genişliğe göre
MIN_KUTU_YUKSEKLIK = 3
MAKS_KUTU_GENISLIK_ORANI = 0.42
MAKS_KUTU_YUKSEKLIK_ORANI = 0.35

# ── Takip ve doğrulama ─────────────────────────────────────────
ONAY_KARE_SAYISI = 3           # bir çukurun sayılması için en az kaç karede görülmeli
HIZLI_ONAY_GUVEN = 0.45        # bu güvenin üstünde 2 kare yeterli
TAKIP_KAYIP_KARE_SINIRI = 30   # onaylı iz bu kadar kare görünmezse kapanır
ADAY_KAYIP_KARE_SINIRI = 6

# Şiddet: hasarın eşdeğer çapı (metre)
ORTA_ESIK_M = 0.30
BUYUK_ESIK_M = 0.60

COGRAFI_TEKILLESTIRME_METRE = 4.0  # gerçek GPS'te bu yarıçaptaki kayıt aynı çukurdur
ONARIM_KONTROL_METRE = 5.0       # "onarıldı" kaydının bu yakınında yeniden hasar -> işaretle
CANLI_GPS_GECERLILIK_SN = 3.0    # canlı konum bundan eskiyse kullanılmaz (50 km/s'de 3 sn = 42 m)
WEB_PANEL_PORT = 8080


def klasorleri_hazirla():
    for dizin in (VERI_DIZINI, KANITLAR_DIZINI, RAPORLAR_DIZINI, CIKTILAR_DIZINI):
        os.makedirs(dizin, exist_ok=True)


def sayi(deger, basamak=0):
    """Türkçe sayı biçimi: 59.512 ya da 135,7."""
    return f"{deger:,.{basamak}f}".translate(str.maketrans(",.", ".,"))


def atomik_yaz(yol, veri):
    """Okuyan taraf yarım dosya görmesin: önce geçici dosyaya yaz, sonra değiştir."""
    if isinstance(veri, str):
        veri = veri.encode("utf-8")
    os.makedirs(os.path.dirname(os.path.abspath(yol)), exist_ok=True)
    gecici = f"{yol}.{os.getpid()}.tmp"
    with open(gecici, "wb") as f:
        f.write(veri)
    for deneme in range(5):
        try:
            os.replace(gecici, yol)
            return
        except PermissionError:  # Windows: dosya o an okunuyor olabilir
            if deneme == 4:
                raise
            import time

            time.sleep(0.05)


if __name__ == "__main__":
    klasorleri_hazirla()
    print(f"[BİLGİ] Proje dizini : {PROJE_DIZINI}")
    print(f"[BİLGİ] Veri dizini  : {VERI_DIZINI}")
    print(f"[BİLGİ] Model        : {VARSAYILAN_MODEL}")
    print(f"[BİLGİ] Örnek video  : {VARSAYILAN_VIDEO}")
