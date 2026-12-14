"""Modeli etiketli karelerde ölçer (kesinlik, duyarlılık, F1).

İki küme vardır: "ayar" (ayarlar bunun üzerinde seçildi, iyimserdir) ve
"dogrulama" (seçimde kullanılmadı). Gerçeğe yakın olan ikincisidir.

    python degerlendir.py                 # iki küme, tek kare
    python degerlendir.py --takipli       # tüm video işlenir, takiple bulunan çukur sayısı
    python degerlendir.py --hassas        # çok ölçekli, yavaş mod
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


def degerlendir(model_yolu=None, guven=None, imgsz=None, etiketler=None, kareler=None, hassas=False):
    etiketler = etiketler or etiketleri_yukle()
    kareler = kareler or kareleri_oku(etiketler)
    motor = TespitMotoru(model_yolu=model_yolu, guven_esigi=guven, imgsz=imgsz, hassas=hassas)
    return puanla({n: motor.ham_tespit(k) for n, k in kareler.items()}, etiketler)


def takipli_olc(kumeler, motor, video=None):
    """Sistemin asıl işi: etiketli çukurlardan kaçı onaylanmış bir ize denk geliyor?"""
    istenen = {n for e in kumeler.values() for n in e}
    cap = cv2.VideoCapture(video or config.VARSAYILAN_VIDEO)
    anlik, n = {}, 0
    while True:
        ok, kare = cap.read()
        if not ok:
            break
        n += 1
        motor.kare_isle(kare, n, cizim_yap=False)
        if n in istenen:
            anlik[n] = [([v * motor.olcek for v in iz.kutu], iz) for iz in motor.takipci.izler if iz.kayip <= 6]
    cap.release()
    sonuc = {}
    for ad, etiketler in kumeler.items():
        bulunan = toplam = 0
        for k, e in etiketler.items():
            kullanilan = set()
            for hedef in e["kesin"]:
                toplam += 1
                # İz sonradan onaylansa da o çukur kayda girmiş olur.
                i = next((i for i, (kutu, iz) in enumerate(anlik.get(k, []))
                          if i not in kullanilan and iz.onayli and icinde(kutu, hedef)), None)
                if i is not None:
                    kullanilan.add(i)
                    bulunan += 1
        sonuc[ad] = {"bulunan": bulunan, "toplam": toplam}
    return sonuc


def main(argv=None):
    p = argparse.ArgumentParser(description="Etiketli karelerde doğruluk ölçümü")
    p.add_argument("--model")
    p.add_argument("--hassas", action="store_true")
    p.add_argument("--takipli", action="store_true")
    p.add_argument("--tara", action="store_true")
    p.add_argument("--en-az-f1", type=float, help="ayar kümesinde bunun altıysa hata kodu (gerileme denetimi)")
    a = p.parse_args(argv)
    kumeler = {"ayar": etiketleri_yukle(), "dogrulama": etiketleri_yukle(config.DOGRULAMA_ETIKET_YOLU)}
    if a.takipli:
        motor = TespitMotoru(model_yolu=a.model, hassas=a.hassas)
        sonuc = takipli_olc(kumeler, motor)
        for ad, s in sonuc.items():
            print(f"{ad:10s} takipli: {s['bulunan']}/{s['toplam']} çukur")
        print(f"videodaki toplam kayıt: {motor.toplam_hasar_sayaci}")
        return sonuc
    kareler = {ad: kareleri_oku(e) for ad, e in kumeler.items()}
    if a.tara:
        for imgsz in (640, 800, 960):
            for guven in (0.15, 0.2, 0.26, 0.32):
                for ad in kumeler:
                    print(f"{ad:10s} giriş {imgsz} güven {guven}:",
                          degerlendir(a.model, guven, imgsz, kumeler[ad], kareler[ad], a.hassas))
        return None
    sonuc = {ad: degerlendir(a.model, etiketler=kumeler[ad], kareler=kareler[ad], hassas=a.hassas) for ad in kumeler}
    for ad, s_ in sonuc.items():
        print(f"{ad:10s} {s_}")
    if a.en_az_f1 is not None and sonuc["ayar"]["f1"] < a.en_az_f1:
        sys.exit(1)
    return sonuc


if __name__ == "__main__":
    main()
