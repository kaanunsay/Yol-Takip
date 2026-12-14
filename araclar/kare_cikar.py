"""Videodan etiketleme/eğitim karesi çıkarır.

    python araclar/kare_cikar.py --adet 150                      # tüm videodan eşit aralıklı
    python araclar/kare_cikar.py --baslangic 17.4 --bitis 20 --aralik 0.2
"""

import argparse
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402


def kare_numaralari(toplam, fps, adet=150, baslangic=None, bitis=None, aralik=None):
    ilk = int(round((baslangic or 0) * fps))
    son = min(toplam, int(round(bitis * fps)) + 1) if bitis is not None else toplam
    if ilk >= son:
        raise ValueError("Zaman aralığı videonun dışında.")
    adim = max(1, int(round(aralik * fps))) if aralik else max(1, (son - ilk) // max(1, adet))
    numaralar = list(range(ilk, son, adim))
    return numaralar if aralik else numaralar[:adet]


def cikar(video=None, cikti=None, **secenekler):
    video = video or config.VARSAYILAN_VIDEO
    cikti = cikti or os.path.join(config.VERI_DIZINI, "egitim", "kareler")
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    numaralar = kare_numaralari(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), fps, **secenekler)
    os.makedirs(cikti, exist_ok=True)
    ad = os.path.splitext(os.path.basename(video))[0]
    yazilan = []
    for n in numaralar:
        cap.set(cv2.CAP_PROP_POS_FRAMES, n)
        ok, kare = cap.read()
        if not ok:
            continue
        yol = os.path.join(cikti, f"{ad}_{n:06d}.jpg")
        ok, jpg = cv2.imencode(".jpg", kare, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        config.atomik_yaz(yol, jpg.tobytes())  # imwrite Windows'ta Türkçe yolda sessizce başarısız olur
        yazilan.append(yol)
    cap.release()
    return yazilan


def main(argv=None):
    p = argparse.ArgumentParser(description="Videodan kare çıkarır")
    p.add_argument("--video")
    p.add_argument("--cikti")
    p.add_argument("--adet", type=int, default=150)
    p.add_argument("--baslangic", type=float, help="saniye")
    p.add_argument("--bitis", type=float, help="saniye")
    p.add_argument("--aralik", type=float, help="saniye")
    a = p.parse_args(argv)
    yazilan = cikar(a.video, a.cikti, adet=a.adet, baslangic=a.baslangic, bitis=a.bitis, aralik=a.aralik)
    print(f"{len(yazilan)} kare yazıldı: {os.path.dirname(yazilan[0]) if yazilan else '-'}")


if __name__ == "__main__":
    main()
