# ABB Yol - Kameradan Yol Hasar Tespit Sistemi (TODO & Yol Haritası)

## 📊 Mevcut Proje Analizi ve Tespit Edilen Sorunlar

`C:\Users\Kaanunsay\Desktop\ABB Yol` dizini incelendiğinde aşağıdaki durumlar tespit edilmiştir:

1. **Modeller (`*.pt`) ve Yanlış Model Seçimi:**
   - `sikikai.pt` (6.2 MB): Özel eğitilmiş çukur modeli (`{0: 'Cukur'}`).
   - `Pothole-bestYolov8s.pt` (22.5 MB): YOLOv8s tabanlı yüksek doğruluklu çukur modeli (`{0: '0', 1: 'object'}`).
   - `pothole.pt` (6.7 MB): Genel pothole modeli (`{0: 'pothole'}`), mevcut test videosunda düşük tespit oranına sahip.
   - `sikikai_model.pt` ve `yolov8n.pt`: Standart 80 sınıflı COCO modelleri (yol hasarı tespiti yapmaz).
   - **Sorun:** `final_tespit.py` içinde `özel_cukur.pt` veya `best.pt` aranmakta, bulunamayınca en zayıf model olan `pothole.pt` seçilmektedir (`sikikai.pt` ve `Pothole-bestYolov8s.pt` listeye dahil edilmemiştir).
2. **Eksik Video ve Sabit Kodlanmış (Hardcoded) Kaynaklar:**
   - Betikler (`final_tespit.py`, `test_pothole_model.py`, `luke_model_test.py`, `20kare.py`) varsayılan olarak klasörde bulunmayan `video2.mp4` dosyasını aramaktadır. Klasörde yalnızca `videoplayback.mp4` (640x360, 29.97 FPS, 1717 kare) ve `Pothole_Detection_YOLOv8/assets/final.mp4` mevcuttur.
   - Hiçbir betikte gerçek zamanlı kamera (`cv2.VideoCapture(0)` veya RTSP/IP kamera) bağlantısı ve CLI argüman (`argparse`) desteği yoktur.
3. **Çıktı ve Raporlama Eksiklikleri:**
   - `hasar_raporu.json` şu an boştur (`[]`).
   - Kanıt fotoğrafları doğrudan ana dizine (`cukur_1.jpg` vb.) kaydedilecek şekilde yazılmış, bu da ana dizini kirletmektedir (`kanitlar/` alt klasörü kullanılmalıdır).
   - `indir.py` dosyası tamamen boştur (0 byte) ve `weights/` klasörü boştur.
4. **Dağınık Betik Yapısı:**
   - `ana_sistem.py`, `final_tespit.py`, `luke_model_test.py`, `test_et.py`, `test_pothole_model.py` birbirinden kopuk deneme betikleridir.

---

## ✅ Yapılacaklar Listesi (TODO)

- [x] **1. Yapılandırma (`config.py`) ve Model Kıyaslama (`model_karsilastir.py`) Altyapısının Kurulması:**
  - Proje dizin yollarını, kamera/video kaynak ayarlarını, ROI (Yol Alanı) oranlarını, güven/IoU eşiklerini ve çıktı klasörlerini (`kanitlar/`, `raporlar/`, `ciktilar/`) standartlaştıran merkezi bir `config.py` oluştur.
  - Klasördeki 3 yol hasar modelini (`sikikai.pt`, `Pothole-bestYolov8s.pt`, `pothole.pt`) `videoplayback.mp4` üzerinde hız (FPS), tespit sayısı ve ortalama güven skoru açısından kıyaslayan ve sonuçları `raporlar/model_karsilastirma.json` ile konsola yazdıran `model_karsilastir.py` betiğini oluştur ve çalıştırarak doğrula.

- [x] **2. Canlı Kamera (Webcam / USB / IP Kamera) ve Video Kaynağı Yöneticisinin (`kamera_yoneticisi.py`) Geliştirilmesi:**
  - Hem canlı kamera (`0`, `1`, RTSP/HTTP URL) hem de video dosyası (`videoplayback.mp4`) kaynaklarını destekleyen, bağlantı koptuğunda yeniden bağlanma (auto-reconnect) ve FPS hesaplama özelliklerine sahip modüler bir görüntü okuyucu sınıf (`KameraYoneticisi`) yaz ve test et.

- [x] **3. Gelişmiş Tespit, ROI Filtreleme ve Tekilleştirme (Tracking) Motorunun (`tespit_motoru.py`) Yazılması:**
  - En başarılı modeli (`sikikai.pt` / `Pothole-bestYolov8s.pt`) kullanan, yol dışı üst bölgeyi (ROI) ve aşırı küçük/büyük hatalı kutuları filtreleyen, ByteTrack / IoU tabanlı takip ile her çukura tekil bir `hasar_id` atayan ve hasarın şiddetini (küçük/orta/büyük) hesaplayan tespit motorunu oluştur ve test et.

- [x] **4. Kanıt Fotoğrafı, Telemetri (GPS) ve Raporlama Modülünün (`raporlama.py`) Oluşturulması:**
  - Tespit edilen her yeni tekil hasar için kırpılmış ve etiketlenmiş kanıt fotoğrafını `kanitlar/` klasörüne kaydeden, GPS/zaman/şiddet/güven verilerini hem `hasar_raporu.json` hem de `raporlar/hasar_raporu.csv` dosyalarına anlık (flush ederek) kaydeden raporlama modülünü geliştir ve test et.

- [x] **5. Ana Sistem (`ana_sistem.py` / `final_tespit.py`) Entegrasyonu ve CLI / Headless Çalışma Desteği:**
  - Tüm modülleri (`config`, `kamera_yoneticisi`, `tespit_motoru`, `raporlama`) birleştiren, komut satırı argümanları (`--kaynak`, `--model`, `--conf`, `--headless`, `--kaydet-video`, `--max-kare`) ile hem canlı kamerada hem video dosyalarında çalışan, ekranda canlı bilgi paneli (FPS, aktif/toplam hasar, ROI çizgisi) gösteren ana uygulamayı güncelle ve uçtan uca test et.

- [x] **6. Yardımcı Veri Hazırlama Betiklerinin (`indir.py`, `20kare.py`, `kare_cikar.150.py`) Düzenlenmesi ve Dokümantasyon (`README.md`):**
  - Boş olan `indir.py` betiğini ve eksik `video2.mp4` yüzünden hata veren `20kare.py` betiğini parametrik ve çalışır hale getir; kurulum ve kullanım komutlarını içeren kapsamlı bir `README.md` hazırla.

---

## 🚀 Faz 2: Profesyonel / Kurumsal Sistem Geliştirmeleri

- [x] **7. SQLite Veritabanı (`veritabani.py`) ve Kurumsal Saha İş Emri Raporu (`kurumsal_rapor.py`) Altyapısı:**
  - Tüm tespitleri `raporlar/abb_yol_hasar.db` SQLite veritabanına kaydeden, hasar onarım durumunu (`Beklemede`, `Ekibe Atandi`, `Onarildi`) takip eden `VeritabaniYoneticisi` sınıfını oluştur ve `RaporlamaYoneticisi` ile entegre et.
  - Tespit edilen hasarları kanıt fotoğrafları (base64 gömülü veya bağıl yollu), GPS koordinatları, öncelik sırası ve özet istatistik kartlarıyla tek tıkla yazdırılabilir kurumsal HTML/PDF saha raporuna (`raporlar/kurumsal_saha_raporu.html`) dönüştüren `kurumsal_rapor.py` modülünü yaz ve test et.

- [x] **8. Canlı Web Kontrol Merkezi ve İnteraktif Harita Paneli (`web_panel.py`):**
  - Harici paket gerektirmeyen (standart kütüphane `http.server` + REST API + Leaflet.js harita + Chart.js + MJPEG canlı yayın) karanlık temalı **ABB Akıllı Yol Kontrol Merkezi** web sunucusunu geliştir.
  - Harita üzerinde şiddete göre renkli çukur pinleri, kanıt fotoğrafı önizleme penceresi, onarım durumu güncelleme (`Beklemede` -> `Onarildi`), canlı istatistik kartları ve canlı video akışı özelliklerini ekle ve uçtan uca test et.

- [x] **9. Gelişmiş GPS/Telemetri İstemcisi ve Sesli/Görsel Operatör Alarm Sistemi (`telemetri_ve_alarm.py`):**
  - Harici GPS verisini (JSON/HTTP/NMEA veya gerçekçi Ankara bulvar rotası simülasyonu: Atatürk Bulvarı, Eskişehir Yolu, Konya Yolu) sağlayan ve `Buyuk` şiddetli çukurlarda araç içi sesli/görsel alarm üreten modülü yaz ve ana sisteme entegre et.

- [x] **10. Otomatik Veri Etiketleme, YOLOv8 Eğitim (`egitim_baslat.py`) ve ONNX Hızlandırma (`onnx_aktar.py`) Modülü:**
  - Mevcut eğitim karelerini (`egitim_resimleri`, `egitim_resimleri_150`, `yeni_cukur_kareleri`) otomatik etiketleyip YOLO formatında (`yolo_veri_seti/data.yaml`, `train/`, `val/`) hazırlayan ve model eğitimini başlatabilen `egitim_baslat.py` betiğini oluştur.
  - Modeli `.onnx` formatına dışa aktaran veya hız testi yapan `onnx_aktar.py` aracını geliştir ve test et.

- [x] **11. Otomatik Test Paketi (`test_sistem.py`), `requirements.txt` ve Tek Tıkla Başlatıcı (`baslat.bat`):**
  - Tüm modülleri (`config`, `kamera_yoneticisi`, `tespit_motoru`, `raporlama`, `veritabani`, `kurumsal_rapor`, `web_panel`, `telemetri_ve_alarm`) otomatik denetleyen `test_sistem.py` test paketini, `requirements.txt` dosyasını ve interaktif menülü `baslat.bat` başlatıcısını oluşturup doğrula.

---

## 🛡️ Faz 3: İleri Seviye Mühendislik, CBS, Kusursuz Tekilleştirme ve 7/24 Kesintisiz Çalışma

- [x] **12. Kusursuz Tekilleştirme (`IoMin` + Merkez Yakınlığı) ve Siyah Kenarlıksız Kanıt Kırpma (`tespit_motoru.py`, `raporlama.py`):**
  - Aynı çukur üzerindeki alt-parça kutuların mükerrer ID üretmesini önlemek için `io_min_hesapla` ve `kutular_ayni_hasar_mi` filtrelerini ekle; aynı karede eşleşmiş çukurların yakınındaki ikincil kutuları bastır.
  - `raporlama.py` içindeki `kanit_fotografi_kaydet` fonksiyonuna otomatik siyah kenarlık (pillarbox) algılama ve kırpma (`_aktif_yatay_sinirlar`) ekle; kanıt fotoğraflarında siyah şerit kalmasını tamamen engelle.

- [x] **13. Yol Mühendislik Analizi, Fiziksel Alan ($\text{m}^2$), Asfalt Tonajı ($\text{kg}$), Onarım Maliyeti ($\text{TL}$) ve Yüzey Kalite İndeksi - YKİ/PCI (`muhendislik_analizi.py`):**
  - Perspektif düzeltmeli gerçek çukur boyutu ($\text{cm} \times \text{cm}$), yama alanı ($\text{m}^2$), gereken sıcak asfalt ($\text{kg}$), tahmini onarım bütçesi ($\text{TL}$), SLA müdahale süresi ve 0-100 arası Yol Yüzey Kalite İndeksi (`YKİ / PCI`) hesaplayan `MuhendislikAnalizcisi` sınıfını geliştir ve tüm raporlara entegre et.

- [x] **14. CBS (GIS) Standartlarında GeoJSON ve Google Earth KML Dışa Aktarım Modülü (`cbs_aktarim.py`):**
  - Belediye CBS sistemleriyle uyumlu `raporlar/hasar_haritasi.geojson` (RFC 7946 `FeatureCollection`) ve `raporlar/hasar_haritasi.kml` dosyalarını otomatik üreten `CBSAktarici` modülünü yaz ve Web Kontrol Merkezine (`/api/geojson`, `/api/kml`, `/api/csv`) indirme butonları ekle.

- [x] **15. 7/24 Kesintisiz Çalışma, Canlı Yayın Tamponu ve Sistem Sağlık İzleme Servisi (`kesintisiz_servis.py`, `ana_sistem.py`, `web_panel.py`):**
  - 24+ saatlik kesintisiz çalışmada RAM/takip belleği sınırlaması, SQLite WAL kontrol noktası bakımı, döngüsel coğrafi tekilleştirme, `CanliYayinTamponu` üzerinden eşzamanlı `--web-panel` canlı MJPEG yayını ve `/api/saglik` izleme altyapısını kur.

- [x] **16. Git Deposu Yapılandırması (`.gitignore`, `git init`, `git commit`) ve Uçtan Uca Tam Doğrulama (`test_sistem.py`):**
  - Tüm yeni modülleri kapsayan 10 aşamalı `test_sistem.py` doğrulamasını çalıştır, tüm rapor/video/kanıt çıktılarını en güncel haliyle üret ve projeyi Git deposuna commit et.
