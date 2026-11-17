"""
ABB Yol - Model Hızlandırma (ONNX / TorchScript Dışa Aktarım) ve Çözünürlük Benchmark Aracı (`onnx_aktar.py`)

Varsayılan modeli (`sikikai.pt`) farklı çıkarım çözünürlüklerinde (`320`, `480`, `640`)
ve varsa ONNX / TorchScript formatlarında test ederek hız (FPS) ve gecikme (ms)
raporunu `raporlar/hiz_optimizasyon_raporu.json` dosyasına kaydeder.
"""

import os
import json
import time
import argparse
import cv2
from ultralytics import YOLO

import config


def hiz_ve_aktarim_testi(model_yolu=None, tekrar=15, aktar_format=None):
    config.klasorleri_hazirla()
    secilen_model = model_yolu if (model_yolu and os.path.exists(model_yolu)) else config.VARSAYILAN_MODEL
    model = YOLO(secilen_model)

    cap = cv2.VideoCapture(config.VARSAYILAN_VIDEO)
    ret, ornek_kare = cap.read()
    cap.release()
    if not ret or ornek_kare is None:
        raise RuntimeError(f"Örnek kare okunamadı: {config.VARSAYILAN_VIDEO}")

    # Isınma (Warmup)
    model.predict(ornek_kare, imgsz=640, verbose=False)

    cozunurluk_sonuclari = []
    for imgsz in (640, 480, 320):
        t0 = time.perf_counter()
        for _ in range(tekrar):
            model.predict(ornek_kare, imgsz=imgsz, conf=config.GUVEN_ESIGI, verbose=False)
        gecen = max(0.001, time.perf_counter() - t0)
        ort_ms = round((gecen / tekrar) * 1000.0, 2)
        fps = round(tekrar / gecen, 1)
        cozunurluk_sonuclari.append({
            "imgsz": imgsz,
            "ortalama_gecikme_ms": ort_ms,
            "ortalama_fps": fps,
        })

    aktarilan_dosya = None
    if aktar_format:
        try:
            aktarilan_dosya = str(model.export(format=aktar_format, imgsz=640))
        except Exception as exc:
            print(f"[BİLGİ] '{aktar_format}' dışa aktarımı atlandı ({exc}).")

    rapor = {
        "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": secilen_model,
        "aktarilan_model": aktarilan_dosya,
        "cozunurluk_karsilastirmasi": cozunurluk_sonuclari,
    }

    rapor_yolu = os.path.join(config.RAPORLAR_DIZINI, "hiz_optimizasyon_raporu.json")
    with open(rapor_yolu, "w", encoding="utf-8") as f:
        json.dump(rapor, f, ensure_ascii=False, indent=2)

    print("=" * 72)
    print("ABB YOL - MODEL ÇIKARIM HIZI VE ÇÖZÜNÜRLÜK OPTİMİZASYON RAPORU")
    print("=" * 72)
    for s in cozunurluk_sonuclari:
        print(
            f"  - Çözünürlük (imgsz={s['imgsz']:3d}) -> "
            f"Gecikme: {s['ortalama_gecikme_ms']:6.2f} ms | Hız: {s['ortalama_fps']:5.1f} FPS"
        )
    print(f"[RAPOR] {rapor_yolu}")
    print("=" * 72)
    return rapor


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol Model Hız Optimizasyon ve Dışa Aktarım Aracı")
    parser.add_argument("--model", default=None, help="Model dosyası yolu (.pt)")
    parser.add_argument("--tekrar", type=int, default=15, help="Her çözünürlük için test tekrarı")
    parser.add_argument("--format", default=None, help="İsteğe bağlı dışa aktarım formatı (onnx, torchscript)")
    args = parser.parse_args(argv)

    return hiz_ve_aktarim_testi(model_yolu=args.model, tekrar=args.tekrar, aktar_format=args.format)


if __name__ == "__main__":
    main()
