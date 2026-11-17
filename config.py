import os

# ── Temel Dizin Yolları ─────────────────────────────────────────
PROJE_DIZINI = os.path.dirname(os.path.abspath(__file__))
WEIGHTS_DIZINI = os.path.join(PROJE_DIZINI, "weights")
KANITLAR_DIZINI = os.path.join(PROJE_DIZINI, "kanitlar")
RAPORLAR_DIZINI = os.path.join(PROJE_DIZINI, "raporlar")
CIKTILAR_DIZINI = os.path.join(PROJE_DIZINI, "ciktilar")

# ── Model Ayarları ──────────────────────────────────────────────
# Projede yer alan yol hasarı tespit modelleri (öncelik sırasına göre)
ADAY_MODELLER = [
    os.path.join(PROJE_DIZINI, "sikikai.pt"),
    os.path.join(PROJE_DIZINI, "Pothole-bestYolov8s.pt"),
    os.path.join(PROJE_DIZINI, "pothole.pt"),
]

# Varsayılan model (mevcut olan ilk aday model seçilir)
VARSAYILAN_MODEL = next((m for m in ADAY_MODELLER if os.path.exists(m)), ADAY_MODELLER[0])
YEDEK_GENEL_MODEL = os.path.join(PROJE_DIZINI, "Pothole-bestYolov8s.pt")

# Model sınıf isimlerini Türkçe standart etikete dönüştürme haritası
SINIF_ETIKET_HARITASI = {
    "Cukur": "Cukur",
    "pothole": "Cukur",
    "0": "Cukur",
    "object": "Yol Hasari",
}

# ── Kaynak (Kamera / Video) Ayarları ────────────────────────────
ADAY_VIDEOLAR = [
    os.path.join(PROJE_DIZINI, "videoplayback.mp4"),
    os.path.join(PROJE_DIZINI, "video2.mp4"),
    os.path.join(PROJE_DIZINI, "Pothole_Detection_YOLOv8", "assets", "final.mp4"),
]

VARSAYILAN_VIDEO = next((v for v in ADAY_VIDEOLAR if os.path.exists(v)), ADAY_VIDEOLAR[0])
VARSAYILAN_KAMERA_ID = 0

# ── Tespit, Filtreleme ve Takip Parametreleri ───────────────────
GUVEN_ESIGI = 0.26          # Minimum güven skoru (confidence threshold)
IOU_ESIGI = 0.45            # NMS IoU eşiği
GIRIS_COZUNURLUK = 640      # YOLO inference görüntü boyutu (imgsz)

# ROI (Region of Interest - Yol Alanı) ve Kutu Boyutu Filtreleri
YOL_UST_SINIR_ORANI = 0.42  # Ekranın üst %42'lik gökyüzü/ufuk/uzak araç kısmını filtrele
YOL_ALT_SINIR_ORANI = 0.86  # Ekranın alt %14'lük araç kaputu/torpido/altyazı kısmını filtrele
YOL_YAN_SINIR_ORANI = 0.14  # Sol ve sağ kenardaki %14'lük kaldırım/siyah çerçeve payı
MIN_KUTU_GENISLIK = 10      # Piksel cinsinden minimum hasar genişliği (640x360 ölçekli)
MIN_KUTU_YUKSEKLIK = 8      # Piksel cinsinden minimum hasar yüksekliği
MAKS_KUTU_GENISLIK_ORANI = 0.42  # Ekran genişliğine göre maksimum tekil çukur kutu oranı
MAKS_KUTU_YUKSEKLIK_ORANI = 0.35 # Ekran yüksekliğine göre maksimum tekil çukur kutu oranı

# Takip (Tracking) ve Zamansal Doğrulama (Temporal Confirmation) Ayarları
TAKIP_KAYIP_KARE_SINIRI = 28     # Kaç kare görünmezse takipten düşsün
TAKIP_IOU_ESIGI = 0.08           # Tekilleştirme için minimum IoU
TAKIP_MESAFE_ESIGI = 82          # Merkez/tahmini konum piksel yakınlık eşiği (640px baz)
ONAY_KARE_SAYISI = 3             # Gürültü/anlık parazitleri elemek için minimum görülme sayısı
ANINDA_ONAY_GUVEN_ESIGI = 0.45   # Çok yüksek güvenli tespitleri hızlı onayla
MAKS_BELLEK_HASAR_KAYDI = 1000   # 24 saatlik kesintisiz çalışmada RAM sızıntısını önleyen üst sınır
COGRAFI_TEKILLESTIRME_METRE = 4.0  # Aynı GPS noktasındaki mükerrer kayıtları birleştirme yarıçapı (m)

# Kanıt Fotoğrafı Ayarları
KANIT_PADDING = 90               # Kanıt fotoğrafı kırpılırken eklenecek çerçeve payı (px)
KANIT_MIN_GENISLIK = 340         # Kanıt fotoğrafı minimum genişliği (etiketlerin kesilmemesi için)
KANIT_MIN_YUKSEKLIK = 240        # Kanıt fotoğrafı minimum yüksekliği

# ── Raporlama, CBS ve Veritabanı Dosya Yolları ──────────────────
ANA_HASAR_RAPORU_JSON = os.path.join(PROJE_DIZINI, "hasar_raporu.json")
DETAYLI_HASAR_RAPORU_CSV = os.path.join(RAPORLAR_DIZINI, "hasar_raporu.csv")
MODEL_KIYASLAMA_RAPORU_JSON = os.path.join(RAPORLAR_DIZINI, "model_karsilastirma.json")
VERITABANI_YOLU = os.path.join(RAPORLAR_DIZINI, "abb_yol_hasar.db")
KURUMSAL_RAPOR_HTML = os.path.join(RAPORLAR_DIZINI, "kurumsal_saha_raporu.html")
GEOJSON_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_haritasi.geojson")
KML_RAPOR_YOLU = os.path.join(RAPORLAR_DIZINI, "hasar_haritasi.kml")
SAGLIK_RAPOR_JSON = os.path.join(RAPORLAR_DIZINI, "sistem_saglik.json")
SAGLIK_LOG_YOLU = os.path.join(RAPORLAR_DIZINI, "sistem_saglik.log")
WEB_PANEL_PORT = 8080


def klasorleri_hazirla():
    """Gerekli çıktı ve rapor dizinlerini oluşturur."""
    for dizin in (WEIGHTS_DIZINI, KANITLAR_DIZINI, RAPORLAR_DIZINI, CIKTILAR_DIZINI):
        os.makedirs(dizin, exist_ok=True)


if __name__ == "__main__":
    klasorleri_hazirla()
    print(f"[BİLGİ] Proje Dizini    : {PROJE_DIZINI}")
    print(f"[BİLGİ] Varsayılan Model: {VARSAYILAN_MODEL}")
    print(f"[BİLGİ] Varsayılan Video: {VARSAYILAN_VIDEO}")
