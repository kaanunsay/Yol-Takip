"""Eğitim veri seti taslağı hazırlar ve (istenirse) modeli eğitir.

    python araclar/egitim.py hazirla          # kareleri modelle ÖN etiketler
    (etiketleri bir etiketleme aracında elle düzeltin)
    python araclar/egitim.py egit --epochs 30

Modelin kendi ürettiği etiketlerle, düzeltmeden eğitmek modeli iyileştirmez;
yalnızca hatalarını pekiştirir.
"""

import argparse
import glob
import os
import shutil
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

VERI_SETI = os.path.join(config.VERI_DIZINI, "egitim")


def yolo_satiri(kutu, w, h):
    x1, y1, x2, y2 = kutu
    return f"0 {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}"


def hazirla(kaynak=None, hedef=None, guven=0.22, motor=None):
    kaynak = kaynak or os.path.join(VERI_SETI, "kareler")
    hedef = hedef or os.path.join(VERI_SETI, "veri_seti")
    resimler = sorted(glob.glob(os.path.join(kaynak, "*.jpg")))
    if len(resimler) < 5:
        raise SystemExit(f"En az 5 kare gerekli: {kaynak} (önce araclar/kare_cikar.py)")
    if os.path.exists(hedef):
        raise SystemExit(f"{hedef} zaten var; elle düzelttiğiniz etiketler silinmesin diye üzerine yazılmıyor.")
    if motor is None:
        from tespit_motoru import TespitMotoru

        motor = TespitMotoru(guven_esigi=guven)

    # Doğrulama kümesi videonun SON bölümü: komşu kareler iki kümeye dağılırsa başarı şişer.
    sinir = int(len(resimler) * 0.8)
    kutu_sayisi = 0
    for i, yol in enumerate(resimler):
        kume = "train" if i < sinir else "val"
        kare = cv2.imdecode(np.fromfile(yol, np.uint8), cv2.IMREAD_COLOR)  # Türkçe yolda da çalışır
        if kare is None:
            continue
        h, w = kare.shape[:2]
        satirlar = [yolo_satiri(k, w, h) for k, _, _ in motor.ham_tespit(kare)]
        kutu_sayisi += len(satirlar)
        for alt in ("images", "labels"):
            os.makedirs(os.path.join(hedef, alt, kume), exist_ok=True)
        ad = os.path.basename(yol)
        shutil.copy2(yol, os.path.join(hedef, "images", kume, ad))
        config.atomik_yaz(os.path.join(hedef, "labels", kume, ad[:-4] + ".txt"), "\n".join(satirlar))
    yaml_yolu = os.path.join(hedef, "data.yaml")
    config.atomik_yaz(yaml_yolu, f"path: {hedef.replace(os.sep, '/')}\ntrain: images/train\nval: images/val\nnc: 1\nnames:\n  0: Cukur\n")
    return {"data_yaml": yaml_yolu, "resim": len(resimler), "taslak_kutu": kutu_sayisi}


def egit(data_yaml, epochs=30, imgsz=None, batch=8):
    from ultralytics import YOLO

    YOLO(config.VARSAYILAN_MODEL).train(
        data=data_yaml, epochs=epochs, imgsz=imgsz or config.GIRIS_COZUNURLUK, batch=batch,
        project=os.path.join(VERI_SETI, "sonuclar"), name="cukur",
    )
    print("Yeni modeli ölçün: python degerlendir.py --model veri/egitim/sonuclar/cukur/weights/best.pt")


def main(argv=None):
    p = argparse.ArgumentParser(description="Eğitim hazırlığı")
    p.add_argument("komut", choices=("hazirla", "egit"))
    p.add_argument("--kaynak")
    p.add_argument("--data", default=os.path.join(VERI_SETI, "veri_seti", "data.yaml"))
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--batch", type=int, default=8)
    a = p.parse_args(argv)
    if a.komut == "hazirla":
        print(hazirla(a.kaynak))
        print("Şimdi labels/ altındaki etiketleri elle kontrol edip düzeltin.")
    else:
        egit(a.data, a.epochs, batch=a.batch)


if __name__ == "__main__":
    main()
