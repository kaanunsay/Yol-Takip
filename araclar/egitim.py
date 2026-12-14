"""Eğitim veri seti taslağı hazırlar ve (istenirse) modeli eğitir.

    python araclar/egitim.py hazirla          # kareleri modelle ÖN etiketler
    (etiketleri bir etiketleme aracında elle düzeltin)
    python araclar/egitim.py egit --epochs 30

    python araclar/egitim.py disa-aktar       # panelde incelenen kayıtlardan veri seti

Modelin kendi ürettiği etiketlerle, düzeltmeden eğitmek modeli iyileştirmez;
yalnızca hatalarını pekiştirir.
"""

import argparse
import glob
import json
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
    yaml_yolu = _data_yaml(hedef)
    return {"data_yaml": yaml_yolu, "resim": len(resimler), "taslak_kutu": kutu_sayisi}


def disa_aktar(hedef=None, vt=None):
    """Panelde incelenen kayıtların karelerini YOLO veri setine çevirir.

    "Ekibe atandı"/"Onarıldı" = gerçek hasar (kutu kalır), "Hatalı tespit" =
    yanlış alarm (kutu çıkarılır; kare, modele neyin çukur olmadığını öğretir).
    Hiç bakılmamış kayıtların kareleri alınmaz. Aynı karedeki incelenmemiş
    kutular taslak olarak kalır ve modelin kaçırdığı çukurlar etikette yoktur:
    eğitmeden önce etiketleri gözden geçirin.
    """
    from raporlama import ham_kare_yolu
    from veritabani import HATALI, VeritabaniYoneticisi

    hedef = hedef or os.path.join(VERI_SETI, "inceleme")
    if os.path.exists(hedef):
        raise SystemExit(f"{hedef} zaten var; elle düzelttiğiniz etiketler silinmesin diye üzerine yazılmıyor.")
    kayitlar = (vt or VeritabaniYoneticisi()).tum_hasarlari_getir()
    hatali = {k["id"] for k in kayitlar if k["onarim_durumu"] == HATALI}
    kareler = {}  # (kaynak, kare_no) -> (resim yolu, {kutu: kayıt no})
    for k in kayitlar:
        yol = ham_kare_yolu(k["id"])
        if k["onarim_durumu"] == "Beklemede" or not os.path.isfile(yol):
            continue
        _, kutular = kareler.setdefault((k["kaynak"], k["kare_no"]), (yol, {}))
        with open(yol[:-4] + ".json", encoding="utf-8") as f:
            for no, kutu in json.load(f):
                kutular.setdefault(tuple(kutu), no)
    if len(kareler) < 5:
        raise SystemExit(f"En az 5 incelenmiş kare gerekli, {len(kareler)} var (panelde kayıtların durumunu işaretleyin).")

    sirali = [kareler[a] for a in sorted(kareler)]
    sinir = int(len(sirali) * 0.8)  # komşu kareler iki kümeye dağılmasın
    kutu_sayisi = 0
    for i, (yol, kutular) in enumerate(sirali):
        kume = "train" if i < sinir else "val"
        for alt in ("images", "labels"):
            os.makedirs(os.path.join(hedef, alt, kume), exist_ok=True)
        h, w = cv2.imdecode(np.fromfile(yol, np.uint8), cv2.IMREAD_COLOR).shape[:2]
        satirlar = [yolo_satiri(kutu, w, h) for kutu, no in kutular.items() if no not in hatali]
        kutu_sayisi += len(satirlar)
        ad = os.path.basename(yol)
        shutil.copy2(yol, os.path.join(hedef, "images", kume, ad))
        config.atomik_yaz(os.path.join(hedef, "labels", kume, ad[:-4] + ".txt"), "\n".join(satirlar))
    yaml_yolu = _data_yaml(hedef)
    return {"data_yaml": yaml_yolu, "resim": len(sirali), "kutu": kutu_sayisi}


def _data_yaml(hedef):
    yol = os.path.join(hedef, "data.yaml")
    config.atomik_yaz(yol, f"path: {hedef.replace(os.sep, '/')}\ntrain: images/train\nval: images/val\nnc: 1\nnames:\n  0: Cukur\n")
    return yol


def egit(data_yaml, epochs=30, imgsz=None, batch=8):
    from ultralytics import YOLO

    YOLO(config.VARSAYILAN_MODEL).train(
        data=data_yaml, epochs=epochs, imgsz=imgsz or config.GIRIS_COZUNURLUK, batch=batch,
        project=os.path.join(VERI_SETI, "sonuclar"), name="cukur",
    )
    print("Yeni modeli ölçün: python degerlendir.py --model veri/egitim/sonuclar/cukur/weights/best.pt")


def main(argv=None):
    p = argparse.ArgumentParser(description="Eğitim hazırlığı")
    p.add_argument("komut", choices=("hazirla", "egit", "disa-aktar"))
    p.add_argument("--kaynak")
    p.add_argument("--data", default=os.path.join(VERI_SETI, "veri_seti", "data.yaml"))
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--batch", type=int, default=8)
    a = p.parse_args(argv)
    if a.komut == "disa-aktar":
        print(disa_aktar())
        print("Etiketleri gözden geçirin (kaçan çukurları ekleyin), sonra: egit --data veri/egitim/inceleme/data.yaml")
    elif a.komut == "hazirla":
        print(hazirla(a.kaynak))
        print("Şimdi labels/ altındaki etiketleri elle kontrol edip düzeltin.")
    else:
        egit(a.data, a.epochs, batch=a.batch)


if __name__ == "__main__":
    main()
