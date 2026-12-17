# Yol Hasar Tespit Sistemi

Araç kamerasından ya da video kaydından yol hasarı (çukur, bozulma) bulan, her hasarı bir kez sayan, kanıt fotoğrafı ve konumuyla kaydeden ve saha ekibinin onarım durumunu takip eden sistem. YOLOv8 + OpenCV + SQLite; web paneli ek paket istemez.

## Hızlı başlangıç

Python 3.9 veya yenisi gerekir.

- **Windows:** `baslat.bat` dosyasına çift tıklayın (ilk açılışta kurulumu kendisi yapar).
- **macOS / Linux:** `./baslat.sh`

Elle:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt     # Windows: .venv\Scripts\pip
.venv/bin/python ana_sistem.py                # örnek video, pencereli (q: çıkış)
```

## Kullanım

```bash
python ana_sistem.py --kaynak 0 --web-panel                  # USB kamera + panel
python ana_sistem.py --kaynak "rtsp://kullanici:sifre@ip/akis"
python ana_sistem.py --kaynak yol.mp4 --gps yol.gpx          # gerçek konumlarla
python ana_sistem.py --headless --kaydet-video               # arayüzsüz, işlenmiş video
python web_panel.py --tarayici-ac                            # yalnızca panel
python kurumsal_rapor.py                                     # yazdırılabilir saha raporu
```

Tüm seçenekler: `python ana_sistem.py --help`

### Konum

Sistem bilmediği konumu uydurmaz. Üç yol vardır:

| Yöntem | Nasıl |
| --- | --- |
| Kayıtlı GPS izi | `--gps iz.gpx` ya da `saniye,enlem,boylam[,hiz_kmh]` sütunlu CSV. Video, izin ortasında başlıyorsa `--gps-kaymasi 12.5` |
| Canlı GPS | `--gps-canli KAYNAK` (NMEA). Aşağıya bakın. 3 saniyeden eski veri kullanılmaz |
| Demo | `--gps-simulasyon`. Ankara rotaları üretir; panelde ve raporda **SİMÜLE** yazar |

Konum yoksa kayıt yine oluşur; raporda kaynak adı ve kare numarası görünür.

### Canlı GPS

```bash
python ana_sistem.py --kaynak 0 --gps-canli udp://:10110             # telefondaki GPS uygulaması
python ana_sistem.py --kaynak 0 --gps-canli tcp://192.168.1.5:11123
python ana_sistem.py --kaynak 0 --gps-canli /dev/tty.usbmodem1101    # USB GPS (--gps-baud 9600)
python gps_canli.py udp://:10110                                     # yalnızca okuyucu
```

Telefonda NMEA cümlesi yollayan herhangi bir uygulamayı bu bilgisayarın IP adresine yönlendirin. Windows'ta seri GPS için `pip install pyserial` gerekir. UDP dinlerken aynı ağdaki herkes konum yollayabilir; güvendiğiniz bir ağda kullanın. Gerçek bir alıcıyla henüz sınanmadı.

Kaydedilen konum **aracın** konumudur; hasar genellikle birkaç metre ileridedir ve sivil GPS'in kendi hatası da birkaç metreyi bulur.

### Onarım kontrolü

"Onarıldı" işaretli bir hasarın 5 m yakınında gerçek GPS ile yeniden hasar görülürse yeni kayıt açılır ve **↻ tekrar** olarak işaretlenir (panel, saha raporu, CSV, GeoJSON). Her onarım bir geçişte en çok bir kez işaretlenir. GPS hatası yüzünden yandaki başka bir çukur da böyle işaretlenebilir: yerinde kontrol edin. Birkaç metre arayla sıralanan çukurlar yalnız GPS ile birbirinden güvenilir ayrılamaz; ikinci geçişte bazıları yeni kayıt olarak açılabilir.

### Kameranıza göre ayar

Boyut tahmini düz yol varsayımıyla yapılır. Kendi aracınız için ufuk çizgisinin yüksekliğini (`--ufuk`, görüntü yüksekliğine oran) ve kameranın yoldan yüksekliğini (`--kamera-yuksekligi`, metre) verin. Yol bölgesi görüntüde ince bir çerçeveyle çizilir.

## Verileriniz

Her şey `veri/` klasöründedir (`YOL_VERI_DIZINI` ile değiştirilebilir):

```
veri/yol_hasar.db      tek doğru kaynak (SQLite)
veri/kanitlar/         her hasarın fotoğrafı
veri/raporlar/         JSON, CSV, GeoJSON, KML, HTML saha raporu
veri/ciktilar/         işlenmiş videolar
```

- Çalışmalar arasında kayıtlar **korunur**. Ekibin girdiği durum ve notlar hiçbir tespit çalışmasında silinmez.
- Aynı video yeniden işlenirse (farklı ayarla bile) kayıtlar çoğalmaz. Gerçek GPS'te 4 m içindeki açık bir hasar tekrar görülürse yeni kayıt açılmaz, geçiş sayısı artar.
- Temiz başlamak için `--sifirla`: önce veritabanını yedekler, sonra boşaltır.

## Web paneli güvenliği

Panel varsayılan olarak yalnızca bu bilgisayardan açılır. `--host 0.0.0.0` ile ağa açarsanız bir erişim anahtarı üretilir ve ekrana anahtarlı adres yazılır. Bağlantı şifresizdir (HTTP): yalnızca güvendiğiniz bir ağda ya da HTTPS sağlayan bir vekil sunucunun arkasında kullanın.

## Doğruluk

Örnek videodan iki etiketli küme var. **Ayar** kümesindeki (24 kare, 20 çukur) sonuçlar ayarlar orada seçildiği için iyimserdir. **Doğrulama** kümesi (başka 20 kare, 23 çukur) seçimde kullanılmadı.

| `cukur_modeli.pt` | Ayar kümesi | Doğrulama kümesi |
| --- | :---: | :---: |
| Tek karede bulunan | 18/20 (%90) | **13/23 (%57)** |
| Tek karede yanlış alarm | 3 | 0 |
| Takiple bulunan (sistemin asıl sonucu) | 20/20 | **17/23 (%74)** |
| Takiple, `--hassas` | 20/20 | 20/23 (%87) |

```bash
python degerlendir.py              # tek kare
python degerlendir.py --takipli    # tüm video, takiple
```

**Sayıları okurken:**

- İki küme de aynı videodan (gündüz, kapalı hava, düşük çözünürlük). Başka yol, kamera ve havada başarı büyük olasılıkla daha düşük olur.
- Etiketleri insan değil, bir yapay zekâ (Claude) gözle işaretledi. Silik lekeler puanlanmadı. Güvenmeden önce bir insan kontrol etmeli.
- `--hassas` seçeneği doğrulama kümesine bakılarak seçildi, dolayısıyla onun satırı da biraz iyimserdir.

### Zor koşullar

Aynı videonun bilgisayarda bozulmuş kopyalarında, takiple bulunan çukur sayısı (normal mod):

| Koşul | Ayar (20) | Doğrulama (23) |
| --- | :---: | :---: |
| Olduğu gibi | 20 | 17 |
| 720p ve 1080p'ye büyütülmüş | 20 | 17 |
| Parlaklık %40 | 20 | 17 |
| Parlaklık %20 | 18 | 16 |
| Kumlu (gürültü sapması 8) | 17 | 17 |
| Hafif bulanık | 19 | 14 |
| Araç 2 kat hızlı (her 2. kare) | 18 | 16 |
| Araç 3 kat hızlı (her 3. kare) | 16 | 13 |

Bunlar yapay bozulmalardır: gerçek gece, yağmur ya da büyütülmemiş 1080p çekim sınanmadı. Karanlık ve kumlu görüntü otomatik olarak aydınlatılır ve süzülür; çok karanlıkta güçlü gürültü birleşirse sistem yine hiçbir şey bulamaz. **Hızlı gidiş en belirgin zayıflıktır:** bu kameranın ayarında aracı yavaş sürün ya da saniyede daha çok kare çeken kamera kullanın.

### Hassas mod

Kayıtlı videolar için `--hassas` kullanın: çok ölçekli çıkarım daha çok çukur bulur ama yaklaşık 3 kat yavaştır (Apple Silicon'da ~11 FPS), canlı kameraya yetişmez. Aynı videoyu önce normal, sonra hassas işlemek kayıtları çoğaltmaz.

```bash
python ana_sistem.py --kaynak yol.mp4 --headless --hassas
```

## Sınırlar

- Boyut, asfalt miktarı ve maliyet tek kameradan **tahmindir**. Derinlik ölçülmez, şiddete göre varsayılır. Birim fiyatlar örnektir (`muhendislik_analizi.py`).
- Rögar kapağı, yama ve gölge bazen çukur sanılabilir. Ekip göndermeden önce kanıt fotoğrafına bakın.
- Gece, yağmur ve su dolu çukurlar denenmedi.

## Modeli iyileştirmek

```bash
python araclar/kare_cikar.py --video yol.mp4 --adet 300
python araclar/egitim.py hazirla        # taslak etiket üretir
#  → veri/egitim/veri_seti/labels/ altındaki etiketleri elle düzeltin
python araclar/egitim.py egit --epochs 30
```

### İnceledikçe veri biriktirmek

Panelde her kayda bakıp durumunu işaretleyin: gerçek hasarı ekibe atayın, hasar olmayanı **Yanlış alarm** yapın. Yanlış alarmlar bütçeden, haritadan ve saha raporundan düşer. Sonra:

```bash
python araclar/egitim.py disa-aktar   # veri/egitim/inceleme/ altında YOLO veri seti
python araclar/egitim.py egit --data veri/egitim/inceleme/data.yaml
python degerlendir.py --model veri/egitim/sonuclar/cukur/weights/best.pt
```

Modelin **kaçırdığı** çukurlar bu etiketlerde yoktur; eğitmeden önce bir etiketleme aracında ekleyin.

Bunun için her yeni kayıtta çizimsiz karenin tamamı `veri/kareler/` altında saklanır. Bu karelerde plaka ve yüz görünebilir; saklanmasını istemiyorsanız `YOL_HAM_KARE=0` ile çalıştırın.

## Yapı

| Dosya | Görevi |
| --- | --- |
| `ana_sistem.py` | Boru hattı ve komut satırı (`final_tespit.py` aynı işi yapar) |
| `kamera_yoneticisi.py` | Video, USB, RTSP; kopan bağlantıya yeniden bağlanma |
| `tespit_motoru.py` | Model, yol bölgesi filtresi, ölçüm |
| `takip.py` | Optik akışla araç hareketini telafi eden takip |
| `geometri.py` | Kutu işlemleri ve piksel → metre |
| `goruntu.py` | Karanlık ve kumlu görüntü için ön işlem |
| `veritabani.py`, `raporlama.py` | Kayıt, kanıt fotoğrafı, dosya raporları |
| `telemetri_ve_alarm.py` | GPS kaynakları, büyük çukur alarmı |
| `web_panel.py`, `web/panel.html` | Harita, canlı görüntü, iş emirleri |
| `kurumsal_rapor.py`, `cbs_aktarim.py` | Saha raporu, GeoJSON / KML |
| `config.py` | Tüm ayarlar (`YOL_KURUM_ADI` rapor başlığını değiştirir) |

## Testler

```bash
python test_sistem.py
```

Testler geçici bir klasörde çalışır, `veri/` klasörüne dokunmaz. ultralytics kurulu değilse yalnızca gerçek model testi atlanır.

## Model eğitimi ve sunum

- [`araclar/colab/`](araclar/colab/README.md): ücretsiz bulut GPU'sunda eğitim not defterleri
- [`araclar/rdd_hazirla.py`](araclar/rdd_hazirla.py): RDD2022'den çukur veri seti
- [`docs/egitim_sonuclari.md`](docs/egitim_sonuclari.md): eğitim ve karşılaştırma sonuçları
- [`sunum/`](sunum/README.md): belediyeye yönelik etkileşimli sunum sayfası
- [`araclar/sunum_video.py`](araclar/sunum_video.py): videoyu işleyip kutulu çıktı ve zaman listesi üretir
