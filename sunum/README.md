# Belediye sunumu (etkileşimli sayfa)

Tek dosyalık `index.html`: canlandırmalı giriş, adım adım akış, güven eşiği kaydırıcılı tespit denemesi,
videolu tespit bölümü, eğitim grafiği, pilot planı ve teklif.

```bash
python -m http.server -d sunum 8000        # sonra http://localhost:8000
python araclar/sunum_video.py KENDI_VIDEON.mp4 sunum/video   # video bölümü için
```

- Köşeli parantezli yerler (`[Belediye adı]`, `[e-posta]` …) göndermeden önce doldurulmalıdır.
- `sunum/video/` git'e eklenmez (`.gitignore`): kendi videonuzu üretip koyun.
- `img/` altındaki 6 görüntü RDD2022 doğrulama kümesindendir (Arya ve ark., CC BY-SA 4.0).
- Yüz ve plaka bulanıklaştırması sayfada "eklenecek" olarak geçer; henüz uygulanmadı.
