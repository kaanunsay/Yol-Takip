"""Modeli elle etiketlenmiş karelerde ölçer (kesinlik, duyarlılık, F1).

    python degerlendir.py                 # varsayılan ayar
    python degerlendir.py --tara          # güven/çözünürlük taraması
    python degerlendir.py --en-az-f1 0.8  # altındaysa hata kodu (CI)
"""

import argparse
import json
import sys

import cv2

import config
from tespit_motoru import TespitMotoru


def etiketleri_yukle(yol=None):
    with open(yol or config.ETIKET_YOLU, encoding="utf-8") as f:
        return {int(n): v for n, v in json.load(f)["kareler"].items()}


def icinde(tespit, kutu, pay=6):
    cx, cy = (tespit[0] + tespit[2]) / 2, (tespit[1] + tespit[3]) / 2
    return kutu[0] - pay <= cx <= kutu[2] + pay and kutu[1] - pay <= cy <= kutu[3] + pay


def puanla(tespitler, etiketler):
    """`tespitler`: {kare: [(kutu, güven, ...)]}. "belki" kutuları cezasız ve ödülsüz."""
    dogru = yanlis = toplam = 0
    for n, e in etiketler.items():
        bulunan = set()
        toplam += len(e["kesin"])
        for kutu, *_ in sorted(tespitler[n], key=lambda t: -t[1]):
            i = next((i for i, g in enumerate(e["kesin"]) if i not in bulunan and icinde(kutu, g)), None)
            if i is not None:
                bulunan.add(i)
                dogru += 1
            elif not any(icinde(kutu, g) for g in e["belki"]):
                yanlis += 1
    kesinlik = dogru / (dogru + yanlis) if dogru + yanlis else 0.0
    duyarlilik = dogru / toplam if toplam else 0.0
    f1 = 2 * kesinlik * duyarlilik / (kesinlik + duyarlilik) if kesinlik + duyarlilik else 0.0
    return {"dogru": dogru, "yanlis": yanlis, "toplam": toplam,
            "kesinlik": round(kesinlik, 3), "duyarlilik": round(duyarlilik, 3), "f1": round(f1, 3)}


def kareleri_oku(numaralar, video=None):
    cap = cv2.VideoCapture(video or config.VARSAYILAN_VIDEO)
    kareler = {}
    for n in numaralar:
        cap.set(cv2.CAP_PROP_POS_FRAMES, n - 1)
        ok, kare = cap.read()
        if not ok:
            raise RuntimeError(f"Kare {n} okunamadı")
        kareler[n] = kare
    cap.release()
    return kareler


def degerlendir(model_yolu=None, guven=None, imgsz=None, etiketler=None, kareler=None):
    etiketler = etiketler or etiketleri_yukle()
    kareler = kareler or kareleri_oku(etiketler)
    motor = TespitMotoru(model_yolu=model_yolu, guven_esigi=guven, imgsz=imgsz)
    return puanla({n: motor.ham_tespit(k) for n, k in kareler.items()}, etiketler)


def main(argv=None):
    p = argparse.ArgumentParser(description="Etiketli karelerde doğruluk ölçümü")
    p.add_argument("--model")
    p.add_argument("--tara", action="store_true")
    p.add_argument("--en-az-f1", type=float)
    a = p.parse_args(argv)
    etiketler = etiketleri_yukle()
    kareler = kareleri_oku(etiketler)
    if a.tara:
        for imgsz in (640, 800, 960):
            for guven in (0.15, 0.2, 0.26, 0.32):
                print(f"giriş {imgsz} güven {guven}:", degerlendir(a.model, guven, imgsz, etiketler, kareler))
        return None
    sonuc = degerlendir(a.model, etiketler=etiketler, kareler=kareler)
    print(sonuc)
    if a.en_az_f1 is not None and sonuc["f1"] < a.en_az_f1:
        sys.exit(1)
    return sonuc


if __name__ == "__main__":
    main()
