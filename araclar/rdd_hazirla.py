"""RDD2022 ülke paketlerinden tek sınıflı (çukur) YOLO veri seti hazırlar.

    python araclar/rdd_hazirla.py veri/egitim/rdd2022/indirilen/*.zip

Zip dosyaları açılmaz; yalnız gereken görüntüler okunur. Çukur (D40) içeren
tüm görüntüler ve modelin "çukur olmayan yol"u da görmesi için bir miktar
çukursuz görüntü alınır.

RDD2022: Arya ve ark., CC BY-SA 4.0, https://github.com/sekilab/RoadDamageDetector
"""

import argparse
import os
import random
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from araclar.egitim import VERI_SETI, _data_yaml, yolo_satiri  # noqa: E402

CUKUR_SINIFI = "D40"


def etiketi_oku(xml_baytlari):
    """(genişlik, yükseklik, çukur kutuları)."""
    kok = ET.fromstring(xml_baytlari)
    w, h = int(float(kok.findtext("size/width"))), int(float(kok.findtext("size/height")))
    kutular = []
    for nesne in kok.findall("object"):
        if (nesne.findtext("name") or "").strip() != CUKUR_SINIFI:
            continue
        x1, y1, x2, y2 = (float(nesne.findtext(f"bndbox/{a}")) for a in ("xmin", "ymin", "xmax", "ymax"))
        x1, x2 = max(0.0, x1), min(float(w), x2)
        y1, y2 = max(0.0, y1), min(float(h), y2)
        if w > 0 and h > 0 and x2 - x1 >= 2 and y2 - y1 >= 2:
            kutular.append((x1, y1, x2, y2))
    return w, h, kutular


def hazirla(zipler, hedef=None, bos_orani=0.25, dogrulama_orani=0.1, tohum=7):
    hedef = hedef or os.path.join(VERI_SETI, "rdd2022", "veri_seti")
    if os.path.exists(hedef):
        raise SystemExit(f"{hedef} zaten var; silin ya da --hedef verin.")
    rastgele = random.Random(tohum)
    sayac = {"train": 0, "val": 0, "kutu": 0, "bos": 0}
    for yol in zipler:
        with zipfile.ZipFile(yol) as z:
            resimler = {os.path.basename(a)[:-4]: a for a in z.namelist() if "/train/" in a and a.endswith(".jpg")}
            dolu, bos = [], []
            for a in z.namelist():
                ad = os.path.basename(a)[:-4]
                if "/train/" in a and a.endswith(".xml") and ad in resimler:
                    w, h, kutular = etiketi_oku(z.read(a))
                    (dolu if kutular else bos).append((ad, w, h, kutular))
            rastgele.shuffle(bos)
            secilen = dolu + bos[: int(len(dolu) * bos_orani)]
            rastgele.shuffle(secilen)
            sinir = int(len(secilen) * dogrulama_orani)
            for i, (ad, w, h, kutular) in enumerate(secilen):
                kume = "val" if i < sinir else "train"
                for alt in ("images", "labels"):
                    os.makedirs(os.path.join(hedef, alt, kume), exist_ok=True)
                # Dosya adı yalnız basename'den: zip içindeki yol dışarı taşamaz.
                with open(os.path.join(hedef, "images", kume, ad + ".jpg"), "wb") as f:
                    f.write(z.read(resimler[ad]))
                with open(os.path.join(hedef, "labels", kume, ad + ".txt"), "w") as f:
                    f.write("\n".join(yolo_satiri(k, w, h) for k in kutular))
                sayac[kume] += 1
                sayac["kutu"] += len(kutular)
                sayac["bos"] += not kutular
        print(f"{os.path.basename(yol)}: {len(dolu)} çukurlu görüntü", flush=True)
    return {"data_yaml": _data_yaml(hedef), **sayac}


def main(argv=None):
    p = argparse.ArgumentParser(description="RDD2022 -> çukur veri seti")
    p.add_argument("zipler", nargs="+")
    p.add_argument("--hedef")
    p.add_argument("--bos-orani", type=float, default=0.25)
    a = p.parse_args(argv)
    config.klasorleri_hazirla()
    print(hazirla(a.zipler, a.hedef, a.bos_orani))


if __name__ == "__main__":
    main()
