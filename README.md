# ABB Yol - Kameradan Gerçek Zamanlı Yol Hasar (Çukur) Tespit Sistemi

YOLOv8 derin öğrenme modelleri ve OpenCV görüntü işleme altyapısını kullanarak **araç içi canlı kameralardan (Webcam, USB, RTSP/IP Kamera)** veya **video kayıtlarından** gerçek zamanlı yol hasarı (çukur/bozulma) tespiti, tekilleştirme (tracking), kanıt fotoğraflama ve GPS tabanlı raporlama yapan uçtan uca modüler sistem.

---

## 🏗️ Sistem Mimarisi ve Modüller

| Dosya | Açıklama |
| :--- | :--- |
| `config.py` | Merkezi yapılandırma modülü. Model/video yolları, ROI sınırları, güven (`conf`) ve IoU eşikleri ile çıktı klasörlerini yönetir. |
| `kamera_yoneticisi.py` | Canlı kamera (`0`, `1`, RTSP/HTTP URL) ve video dosyası (`videoplayback.mp4`) okuyucu sınıf (`KameraYoneticisi`). Otomatik yeniden bağlanma (auto-reconnect) ve anlık FPS ölçümü içerir. |
| `tespit_motoru.py` | YOLOv8 çıkarım (inference), ROI (ufuk/gökyüzü) filtreleme, kutu boyutu filtreleme, IoU + merkez mesafe tabanlı nesne takibi (tekilleştirme) ve hasar şiddeti (`Kucuk`, `Orta`, `Buyuk`) sınıflandırma motoru (`TespitMotoru`). |
| `raporlama.py` | Tespit edilen her yeni tekil hasar için etiketli/kırpılmış kanıt fotoğrafını `kanitlar/` dizinine kaydeden ve GPS/zaman/şiddet verilerini `hasar_raporu.json` ile `raporlar/hasar_raporu.csv` dosyalarına anlık yazan modül (`RaporlamaYoneticisi`). |
| `ana_sistem.py` | Tüm modülleri birleştiren, canlı HUD bilgi paneli çizen, video kaydı (`ciktilar/`) ve CLI argümanlarını destekleyen ana sistem (`YolHasarTespitSistemi`). |
| `final_tespit.py` | `ana_sistem.py` ile entegre hızlı çalıştırma giriş noktası. |
| `web_panel.py` | **Canlı Web Kontrol Merkezi ve CBS Harita Paneli.** İnteraktif Leaflet haritası, canlı MJPEG akışı, kanıt önizleme ve saha iş emri durumu (`Beklemede`, `Ekibe Atandi`, `Onarildi`) yönetimi sağlar. |
| `veritabani.py` | Tüm tespitleri ve saha onarım durumlarını `raporlar/abb_yol_hasar.db` SQLite veritabanında yöneten modül (`VeritabaniYoneticisi`). |
| `kurumsal_rapor.py` | Kanıt fotoğrafları gömülü (base64), öncelik sıralı, mühendislik maliyet/tonaj analizli ve doğrudan PDF olarak yazdırılabilir resmi belediye saha raporu (`raporlar/kurumsal_saha_raporu.html`) üretici (`KurumsalRaporUretici`). |
| `telemetri_ve_alarm.py` | Ankara ana arter rotaları / canlı GPS telemetri sağlayıcısı (`TelemetriSaglayici`) ve `Buyuk` çukurlarda sesli/görsel operatör alarm sistemi (`OperatorAlarmSistemi`). |
| `muhendislik_analizi.py` | Perspektif düzeltmeli fiziksel alan ($\text{m}^2$), gerekli sıcak asfalt tonajı ($\text{kg}$), tahmini onarım maliyeti ($\text{TL}$), müdahale SLA süresi ve Yol Yüzey Kalite İndeksi (YKİ / PCI: 0-100) hesaplama modülü (`MuhendislikAnalizcisi`). |
| `cbs_aktarim.py` | Belediye CBS (ArcGIS, QGIS, Google Earth) sistemleriyle uyumlu `raporlar/hasar_haritasi.geojson` (RFC 7946) ve `raporlar/hasar_haritasi.kml` dışa aktarım modülü (`CBSAktarici`). |
| `kesintisiz_servis.py` | 7/24 kesintisiz çalışma için canlı yayın bellek tamponu (`CanliYayinTamponu`), çalışma süresi/disk/RAM/WAL bakım izleyicisi (`SistemSaglikIzleyici`) ve öz-onarım altyapısı. |
| `egitim_baslat.py` | Eğitim klasörlerindeki kareleri otomatik etiketleyerek `yolo_veri_seti/data.yaml` oluşturan ve `--egit` ile YOLOv8 model eğitimini başlatan araç. |
| `onnx_aktar.py` | Çıkarım çözünürlüklerini (`640`, `480`, `320`) ve dışa aktarım hızlarını kıyaslayan optimizasyon aracı. |
| `test_sistem.py` | Tüm modülleri ve Web API uç noktalarını otomatik doğrulayan birim/entegrasyon test paketi. |
| `baslat.bat` | Çift tıklamayla tüm özellikleri menüden çalıştırmayı sağlayan Windows kontrol başlatıcısı. |
| `model_karsilastir.py` | Projedeki YOLOv8 modellerini (`sikikai.pt`, `Pothole-bestYolov8s.pt`, `pothole.pt`) hız (FPS), ROI içi geçerli tespit ve güven skoru açısından kıyaslayan benchmark aracı. |
| `indir.py` | Model ağırlıklarını (`*.pt`), `weights/` klasörünü ve örnek videoları doğrulayan / harici URL'den model indiren yardımcı araç. |
| `20kare.py` | Videonun belirli bir saniye aralığından (ör. `17.4` - `20.0` sn) istenen sıklıkta kare çıkaran veri hazırlama betiği. |
| `kare_cikar.150.py` | Videonun tamamından eşit aralıklarla eğitim/etiketleme karesi (varsayılan: 150 adet) çıkaran yardımcı betik. |

---

## ⚙️ Kurulum ve Gereksinimler

Python 3.9+ ortamında gerekli kütüphaneleri yükleyin:

```bash
pip install ultralytics opencv-python numpy
```

Projedeki model ağırlıklarını ve test videolarını doğrulamak için:

```bash
python indir.py
```

---

## 🚀 Kullanım Komutları

### 1. Varsayılan Video Kaynağı ile Çalıştırma
```bash
python ana_sistem.py
# veya
python final_tespit.py
```

### 2. Canlı Kamera (Webcam / USB Kamera / RTSP Akışı) ile Çalıştırma
```bash
# Varsayılan Webcam (Kamera ID: 0)
python ana_sistem.py --kaynak 0

# Harici USB Kamera (Kamera ID: 1)
python ana_sistem.py --kaynak 1

# IP Kamera / RTSP Akışı
python ana_sistem.py --kaynak "rtsp://kullanici:sifre@192.168.1.50:554/stream1"
```

### 3. Headless (Arayüzsüz) Mod ve İşlenmiş Video Kaydı
Sunucu üzerinde veya pencere açmadan arka planda çalıştırıp işlenmiş videoyu `ciktilar/islenmis_yol_tespit.mp4` olarak kaydetmek için:

```bash
python ana_sistem.py --kaynak videoplayback.mp4 --headless --kaydet-video
```

Belirli sayıda kare işlemek ve özel model/eşik seçmek için:

```bash
python ana_sistem.py --model sikikai.pt --conf 0.25 --iou 0.45 --roi 0.40 --max-kare 500 --headless --kaydet-video
```

### 4. Model Performans Karşılaştırması (Benchmark)
```bash
python model_karsilastir.py
```
Sonuçlar konsola tablo olarak yazdırılır ve `raporlar/model_karsilastirma.json` dosyasına kaydedilir.

| Model | Boyut | Ortalama FPS | Geçerli ROI Tespit | Ortalama Güven | Durum |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`sikikai.pt`** | 5.96 MB | ~24.4 FPS | 12 | 0.360 | **Varsayılan (Önerilen)** |
| `Pothole-bestYolov8s.pt` | 21.50 MB | ~13.1 FPS | 0 | - | Alternatif YOLOv8s |
| `pothole.pt` | 6.44 MB | ~24.1 FPS | 0 | - | Genel Model |

---

## 🛠️ Yardımcı Veri Hazırlama Betikleri

### Belirli Saniye Aralığından Kare Çıkarma (`20kare.py`)
```bash
# Varsayılan: 17.4 sn - 20.0 sn arası her 0.2 saniyede bir kare çıkarır
python 20kare.py

# Özel parametrelerle:
python 20kare.py --video videoplayback.mp4 --baslangic 10.0 --bitis 15.0 --aralik 0.5 --cikti yeni_cukur_kareleri
```

### Videodan Eşit Aralıklarla Eğitim Karesi Çıkarma (`kare_cikar.150.py`)
```bash
# Varsayılan: Videodan eşit aralıklı 150 kareyi egitim_resimleri_150/ klasörüne çıkarır
python kare_cikar.150.py

# Özel kare adedi ve çıktı klasörü ile:
python kare_cikar.150.py --video videoplayback.mp4 --adet 150 --cikti egitim_resimleri_150
```

### Model ve Veri Doğrulama / İndirme (`indir.py`)
```bash
# Mevcut modelleri doğrula ve varsayılan modeli weights/ dizinine yedekle
python indir.py

# Harici URL'den ağırlık veya örnek video indir
python indir.py --url "https://ornek-sunucu.com/model.pt" --hedef "weights/ozel_model.pt"
```

---

## 📂 Çıktı ve Rapor Yapısı

Sistem çalıştırıldığında aşağıdaki çıktılar otomatik olarak üretilir:

- **`hasar_raporu.json`**: Tespit edilen her tekil hasarın ID, zaman damgası, kare numarası, tür, şiddet (`Kucuk`, `Orta`, `Buyuk`), güven skoru, kutu koordinatları (`[x1, y1, x2, y2]`), GPS (`enlem`, `boylam`) ve kanıt fotoğrafı yolunu içeren JSON raporu.
- **`raporlar/hasar_raporu.csv`**: CBS / Excel sistemlerine aktarıma uygun tablosal hasar raporu.
- **`kanitlar/cukur_<ID>_kare_<KARE>.jpg`**: Her tekil çukur için kırpılmış ve üzerine bilgi etiketi işlenmiş kanıt görselleri.
- **`ciktilar/islenmis_yol_tespit.mp4`**: `--kaydet-video` seçeneği aktifken kaydedilen, üzerinde ROI çizgisi, tespit kutuları ve canlı HUD bilgi paneli bulunan MP4 video.
