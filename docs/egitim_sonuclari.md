# Eğitim sonuçları

Veri: RDD2022'den yalnızca çukur (D40) sınıfı, 3.649 görüntü (3.285 eğitim, 364 doğrulama), 5.430 kutu. Kaynak: Arya ve ark., CC BY-SA 4.0. Eğitimde Türkiye görüntüsü yoktur.

Aşağıdaki sayılar eğitimde kullanılmayan 364 doğrulama görüntüsündedir.

| Model | Girdi | P | R | mAP50 | mAP50-95 |
| --- | :---: | :---: | :---: | :---: | :---: |
| v1: YOLOv8n, 40 tur | 640 | 0,554 | 0,503 | 0,536 | 0,219 |
| v1 | 960 | 0,542 | 0,420 | 0,463 | 0,188 |
| v2: YOLOv8s, 100 tur | 640 | 0,613 | 0,524 | 0,552 | 0,224 |
| v2 | 960 | 0,612 | 0,506 | 0,549 | 0,229 |

Daha büyük model ve yüksek çözünürlük yalnızca yaklaşık 0,01 mAP50 kazandırdı; sınırı model değil veri belirliyor.

## Başka bir ülkenin videosunda

Aynı ağırlıklar, etiketli örnek videoda (yapay zekâ ile etiketlendi, tek video) varsayılan modelden çok geride:

| Model | Ayar F1 | Doğrulama F1 |
| --- | :---: | :---: |
| `cukur_modeli.pt` (varsayılan) | 0,878 | 0,722 |
| v1 | 0,40 (en iyi ayarla 0,687) | 0,231 |
| v2 | 0,095 | ~0,08 |

Bu yüzden varsayılan model değişmedi. RDD'de iyi sonuç, farklı ülke ve kamerada aynı başarıyı garanti etmez;
bu da şehre özel veriyle yeniden eğitimin gerekçesidir.

![v2 eğitim grafiği](egitim_v2_sonuc_grafigi.png)
