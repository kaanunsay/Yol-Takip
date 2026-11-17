"""
ABB Yol - Ham Model ve Düşük Eşik (Confidence) Test Betiği (`test_et.py`)
Modelin ham tespitlerini düşük güven eşiğiyle (varsayılan: 0.15) incelemek için kullanılır.

Kullanım Örnekleri:
    python test_et.py --headless --max-kare 100
    python test_et.py --model sikikai.pt --conf 0.15
"""

import os
import argparse
import cv2
from ultralytics import YOLO

import config


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol Ham Model Test Betiği")
    parser.add_argument("--kaynak", default=config.VARSAYILAN_VIDEO, help="Video yolu veya kamera ID")
    parser.add_argument("--model", default=None, help="Model dosyası yolu (.pt)")
    parser.add_argument("--conf", type=float, default=0.15, help="Güven eşiği (varsayılan: 0.15)")
    parser.add_argument("--headless", action="store_true", help="Pencere açmadan çalıştır")
    parser.add_argument("--max-kare", type=int, default=300, help="Maksimum kare sayısı")
    args = parser.parse_args(argv)

    olasi = [
        args.model,
        "sikikai.pt",
        "Pothole-bestYolov8s.pt",
        "pothole.pt",
        "özel_cukur.pt",
        "ozel_cukur.pt",
        "best.pt",
    ]
    model_yolu = None
    for aday in olasi:
        if not aday:
            continue
        tam_yol = aday if os.path.isabs(aday) else os.path.join(config.PROJE_DIZINI, aday)
        if os.path.exists(tam_yol):
            model_yolu = tam_yol
            break

    if not model_yolu:
        raise FileNotFoundError("Proje dizininde geçerli bir model (.pt) bulunamadı!")

    kaynak = args.kaynak
    if isinstance(kaynak, str) and kaynak.isdigit():
        kaynak = int(kaynak)
    elif isinstance(kaynak, str) and not os.path.exists(kaynak):
        proje_ici = os.path.join(config.PROJE_DIZINI, kaynak)
        kaynak = proje_ici if os.path.exists(proje_ici) else config.VARSAYILAN_VIDEO

    print(f"[BİLGİ] Model yüklendi : {model_yolu}")
    model = YOLO(model_yolu)
    print(f"[BİLGİ] Model sınıfları: {model.names}")
    print(f"[BİLGİ] Görüntü kaynağı: {kaynak}")

    cap = cv2.VideoCapture(kaynak)
    if not cap.isOpened():
        raise RuntimeError(f"Görüntü kaynağı açılamadı: {kaynak}")

    kare_sayisi = 0
    toplam_kutu = 0

    while True:
        if args.max_kare and kare_sayisi >= args.max_kare:
            break
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        kare_sayisi += 1

        results = model.predict(source=frame, conf=args.conf, imgsz=640, verbose=False)
        for box in results[0].boxes:
            conf = float(box.conf[0])
            cls = int(box.cls[0])
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            sinif = model.names.get(cls, "Cukur")
            toplam_kutu += 1

            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(
                frame,
                f"{sinif} %{int(conf * 100)}",
                (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

        if not args.headless:
            try:
                cv2.imshow("ABB Ham Model Testi", frame)
                if cv2.waitKey(15) & 0xFF == ord("q"):
                    break
            except cv2.error:
                args.headless = True

    cap.release()
    if not args.headless:
        try:
            cv2.destroyAllWindows()
        except cv2.error:
            pass

    print(f"[TAMAMLANDI] Taranan Kare: {kare_sayisi} | Toplam Ham Tespit: {toplam_kutu}")


if __name__ == "__main__":
    main()
