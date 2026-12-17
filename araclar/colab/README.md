# Bulutta eğitim (Google Colab / Kaggle)

Bilgisayarın ekran kartı yoksa ya da yetmiyorsa çukur modeli ücretsiz GPU'da eğitilebilir.

| Dosya | Ne yapar |
| --- | --- |
| `cukur_egitim_colab.ipynb` | Colab, YOLOv8n, 40 tur. Yerelde başlayan eğitimi (MPS) devralır. |
| `cukur_egitim_v2.ipynb` | Colab, YOLOv8s, 960 px. Sonuçları Drive'a yazar, oturum koparsa kaldığı turdan sürer. |
| `cukur_egitim.ipynb`, `cukur_egitim.py` | Kaggle sürümü. |

Hazırlık:

```bash
python araclar/rdd_hazirla.py veri/egitim/rdd2022/indirilen/*.zip   # veri setini üretir
python araclar/egitim.py hazirla                                     # zip paketini hazırlar
```

Zip'i Drive'a `yol-cukur-paket.zip` adıyla yükleyin, defteri açıp T4 GPU seçin.

Bilinen tuzaklar:

- Çalışma zamanı sıfırlanınca `ultralytics` silinir; önce kurulum hücresi çalıştırılmalı.
- GradScaler (AMP) açıkken optimizer'da `fused=False` kullanılamaz. MPS'te başlamış bir kontrol noktasını devralan `cukur_egitim_colab.ipynb` bunu kapatır, sıfırdan başlayan v2 kapatmaz.
