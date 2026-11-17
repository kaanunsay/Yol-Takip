"""
ABB Yol - Luke Kratz YOLOv8s (`Pothole-bestYolov8s.pt`) Test Betiği (`luke_model_test.py`)

Kullanım Örnekleri:
    python luke_model_test.py --headless --max-kare 100
    python luke_model_test.py --kaynak Pothole_Detection_YOLOv8/assets/final.mp4
"""

import os
import argparse
import cv2

import config
from kamera_yoneticisi import KameraYoneticisi
from tespit_motoru import TespitMotoru


def main(argv=None):
    parser = argparse.ArgumentParser(description="YOLOv8s Çukur Modeli Test Betiği")
    parser.add_argument(
        "--kaynak",
        default=os.path.join(config.PROJE_DIZINI, "Pothole_Detection_YOLOv8", "assets", "final.mp4"),
        help="Test edilecek video veya kamera kaynağı",
    )
    parser.add_argument(
        "--model",
        default=os.path.join(config.PROJE_DIZINI, "Pothole-bestYolov8s.pt"),
        help="Model dosyası yolu",
    )
    parser.add_argument("--conf", type=float, default=0.25, help="Güven eşiği")
    parser.add_argument("--headless", action="store_true", help="Pencere açmadan çalıştır")
    parser.add_argument("--max-kare", type=int, default=300, help="Maksimum kare sayısı")
    args = parser.parse_args(argv)

    kaynak = args.kaynak if os.path.exists(str(args.kaynak)) else config.VARSAYILAN_VIDEO
    motor = TespitMotoru(model_yolu=args.model, guven_esigi=args.conf)

    print(f"[1/2] YOLOv8s modeli yüklendi : {motor.model_yolu}")
    print(f"[2/2] Video taranıyor         : {kaynak}")

    with KameraYoneticisi(kaynak=kaynak) as ky:
        while True:
            if args.max_kare and ky.kare_no >= args.max_kare:
                break
            ret, frame = ky.kare_oku()
            if not ret or frame is None:
                break

            sonuc = motor.kare_isle(frame, kare_no=ky.kare_no, cizim_yap=not args.headless)
            if not args.headless:
                try:
                    cv2.imshow("Luke Kratz YOLOv8s - Cukur Testi", sonuc["cizimli_kare"])
                    if cv2.waitKey(ky.bekleme_suresi_ms) & 0xFF == ord("q"):
                        break
                except cv2.error:
                    args.headless = True

        if not args.headless:
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                pass

    ozet = motor.istatistik_ozeti()
    print(
        f"[TAMAMLANDI] İşlenen Kare: {ozet['islenen_kare_sayisi']} | "
        f"Tekil Hasar: {ozet['toplam_tekil_hasar']} | Dağılım: {ozet['siddet_dagilimi']}"
    )


if __name__ == "__main__":
    main()
