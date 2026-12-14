"""Aday modelleri aynı etiketli karelerde doğruluk ve hız açısından kıyaslar."""

import json
import os
import time

import config
from degerlendir import degerlendir, etiketleri_yukle, kareleri_oku
from tespit_motoru import TespitMotoru


def modelleri_karsilastir():
    etiketler = etiketleri_yukle()
    kareler = kareleri_oku(etiketler)
    ornek = next(iter(kareler.values()))
    sonuclar = []
    for yol in config.ADAY_MODELLER:
        if not os.path.exists(yol):
            continue
        sonuc = degerlendir(yol, etiketler=etiketler, kareler=kareler)
        motor = TespitMotoru(model_yolu=yol)
        motor.ham_tespit(ornek)
        t0 = time.perf_counter()
        for _ in range(20):
            motor.ham_tespit(ornek)
        sonuc.update(model=os.path.basename(yol), fps=round(20 / (time.perf_counter() - t0), 1), cihaz=motor.cihaz)
        sonuclar.append(sonuc)
        print(f"{sonuc['model']:24s} F1 {sonuc['f1']:.2f}  kesinlik {sonuc['kesinlik']:.2f}  "
              f"duyarlılık {sonuc['duyarlilik']:.2f}  {sonuc['fps']} FPS ({sonuc['cihaz']})")
    sonuclar.sort(key=lambda s: s["f1"], reverse=True)
    config.atomik_yaz(config.MODEL_KIYASLAMA_RAPORU_JSON, json.dumps(sonuclar, ensure_ascii=False, indent=2))
    return sonuclar


if __name__ == "__main__":
    modelleri_karsilastir()
