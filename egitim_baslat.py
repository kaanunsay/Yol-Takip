"""
ABB Yol - Otomatik Veri Etiketleme (Auto-Labeling) ve YOLOv8 Eğitim Betiği (`egitim_baslat.py`)

Klasördeki eğitim görüntülerini (`egitim_resimleri`, `egitim_resimleri_150`, `yeni_cukur_kareleri`)
tarar, hibrit tespit motoruyla YOLO formatında (`<sinif> <x_merkez> <y_merkez> <genislik> <yukseklik>`)
otomatik etiketler, `%80 train / %20 val` olarak ayırır, `yolo_veri_seti/data.yaml` dosyasını
oluşturur ve isteğe bağlı olarak (`--egit`) YOLOv8 model eğitimini başlatır.

Kullanım Örnekleri:
    python egitim_baslat.py --maks-resim 60
    python egitim_baslat.py --egit --epochs 25 --batch 8
"""

import os
import glob
import shutil
import argparse
import cv2
from ultralytics import YOLO

import config
from tespit_motoru import TespitMotoru


VERI_SETI_DIZINI = os.path.join(config.PROJE_DIZINI, "yolo_veri_seti")


def kaynak_resimleri_topla(maks_resim=80):
    """Projedeki görüntü klasörlerinden eğitim karelerini toplar."""
    kaynak_klasorler = [
        os.path.join(config.PROJE_DIZINI, "yeni_cukur_kareleri"),
        os.path.join(config.PROJE_DIZINI, "egitim_resimleri_150"),
        os.path.join(config.PROJE_DIZINI, "egitim_resimleri"),
    ]
    bulunanlar = []
    for klasor in kaynak_klasorler:
        if os.path.exists(klasor):
            resimler = sorted(glob.glob(os.path.join(klasor, "*.jpg")))
            bulunanlar.extend(resimler)

    if maks_resim and len(bulunanlar) > maks_resim:
        adim = max(1, len(bulunanlar) // maks_resim)
        bulunanlar = bulunanlar[::adim][:maks_resim]
    return bulunanlar


def kutu_yolo_formatina(kutu, w, h):
    """[x1, y1, x2, y2] kutusunu normalize YOLO (xc, yc, bw, bh) formatına dönüştürür."""
    x1, y1, x2, y2 = kutu
    xc = ((x1 + x2) * 0.5) / float(w)
    yc = ((y1 + y2) * 0.5) / float(h)
    bw = (x2 - x1) / float(w)
    bh = (y2 - y1) / float(h)
    xc = min(1.0, max(0.0, xc))
    yc = min(1.0, max(0.0, yc))
    bw = min(1.0, max(0.001, bw))
    bh = min(1.0, max(0.001, bh))
    return f"0 {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}"


def veri_seti_hazirla(maks_resim=60, guven_esigi=0.22):
    """
    Görüntüleri hibrit motorla tarayarak `yolo_veri_seti/` altında
    `images/train`, `images/val`, `labels/train`, `labels/val` ve `data.yaml` oluşturur.
    """
    alt_dizinler = [
        os.path.join(VERI_SETI_DIZINI, "images", "train"),
        os.path.join(VERI_SETI_DIZINI, "images", "val"),
        os.path.join(VERI_SETI_DIZINI, "labels", "train"),
        os.path.join(VERI_SETI_DIZINI, "labels", "val"),
    ]
    for d in alt_dizinler:
        os.makedirs(d, exist_ok=True)

    resimler = kaynak_resimleri_topla(maks_resim=maks_resim)
    motor = TespitMotoru(guven_esigi=guven_esigi, onay_kare_sayisi=1)

    toplam_resim = 0
    etiketli_resim = 0
    toplam_etiket = 0

    for idx, resim_yolu in enumerate(resimler):
        kare = cv2.imread(resim_yolu)
        if kare is None or kare.size == 0:
            continue

        h, w = kare.shape[:2]
        sonuc = motor.kare_isle(kare, kare_no=idx + 1, cizim_yap=False)
        tespitler = sonuc["tespitler"]

        bolum = "val" if (idx % 5 == 0) else "train"
        hedef_ad = f"ornek_{idx:04d}.jpg"
        etiket_ad = f"ornek_{idx:04d}.txt"

        hedef_resim = os.path.join(VERI_SETI_DIZINI, "images", bolum, hedef_ad)
        hedef_etiket = os.path.join(VERI_SETI_DIZINI, "labels", bolum, etiket_ad)

        shutil.copy2(resim_yolu, hedef_resim)
        satirlar = [kutu_yolo_formatina(t["kutu"], w, h) for t in tespitler]
        with open(hedef_etiket, "w", encoding="utf-8") as f:
            f.write("\n".join(satirlar))

        toplam_resim += 1
        if satirlar:
            etiketli_resim += 1
            toplam_etiket += len(satirlar)

    yaml_yolu = os.path.join(VERI_SETI_DIZINI, "data.yaml")
    yaml_icerik = (
        f"path: {VERI_SETI_DIZINI.replace(os.sep, '/')}\n"
        f"train: images/train\n"
        f"val: images/val\n"
        f"nc: 1\n"
        f"names:\n"
        f"  0: Cukur\n"
    )
    with open(yaml_yolu, "w", encoding="utf-8") as f:
        f.write(yaml_icerik)

    ozet = {
        "veri_seti_dizini": VERI_SETI_DIZINI,
        "data_yaml": yaml_yolu,
        "toplam_resim": toplam_resim,
        "etiketli_resim": etiketli_resim,
        "toplam_etiket_kutusu": toplam_etiket,
    }
    print("=" * 72)
    print("ABB YOL - OTOMATİK ETİKETLEME VE YOLO VERİ SETİ HAZIRLAMA")
    print("=" * 72)
    print(f"[DİZİN]         : {ozet['veri_seti_dizini']}")
    print(f"[DATA.YAML]     : {ozet['data_yaml']}")
    print(f"[İŞLENEN RESİM] : {ozet['toplam_resim']} (Etiketli: {ozet['etiketli_resim']}, Kutu: {ozet['toplam_etiket_kutusu']})")
    print("=" * 72)
    return ozet


def modeli_egit(data_yaml, baslangic_model=None, epochs=15, imgsz=640, batch=8):
    """Hazırlanan `data.yaml` üzerinde YOLOv8 fine-tuning eğitimini başlatır."""
    model_yolu = baslangic_model or config.VARSAYILAN_MODEL
    print(f"[EĞİTİM] Başlangıç modeli: {model_yolu} | Epochs: {epochs} | Imgsz: {imgsz}")
    model = YOLO(model_yolu)
    model.train(
        data=data_yaml,
        epochs=int(epochs),
        imgsz=int(imgsz),
        batch=int(batch),
        project=os.path.join(config.PROJE_DIZINI, "ciktilar"),
        name="abb_cukur_egitim",
        exist_ok=True,
    )
    hedef_en_iyi = os.path.join(
        config.PROJE_DIZINI, "ciktilar", "abb_cukur_egitim", "weights", "best.pt"
    )
    if os.path.exists(hedef_en_iyi):
        kopya = os.path.join(config.WEIGHTS_DIZINI, "abb_egitilmis_best.pt")
        shutil.copy2(hedef_en_iyi, kopya)
        print(f"[TAMAMLANDI] Yeni eğitilmiş model kaydedildi: {kopya}")
    return hedef_en_iyi


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol Otomatik Etiketleme ve YOLOv8 Eğitim Aracı")
    parser.add_argument("--maks-resim", type=int, default=50, help="Veri setine dahil edilecek maksimum resim sayısı")
    parser.add_argument("--conf", type=float, default=0.22, help="Otomatik etiketleme güven eşiği")
    parser.add_argument("--egit", action="store_true", help="Veri setini hazırladıktan sonra YOLOv8 eğitimini başlat")
    parser.add_argument("--epochs", type=int, default=15, help="Eğitim epoch sayısı (varsayılan: 15)")
    parser.add_argument("--batch", type=int, default=8, help="Batch boyutu (varsayılan: 8)")
    args = parser.parse_args(argv)

    ozet = veri_seti_hazirla(maks_resim=args.maks_resim, guven_esigi=args.conf)
    if args.egit:
        modeli_egit(ozet["data_yaml"], epochs=args.epochs, batch=args.batch)
    return ozet


if __name__ == "__main__":
    main()
