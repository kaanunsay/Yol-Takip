"""
Belirli bir zaman aralığındaki (ör. 17.4 sn - 20.0 sn) video karelerini
belirtilen saniye adımıyla (ör. 0.2 sn) çıkarıp kaydeden yardımcı betik.

Kullanım Örnekleri:
    python 20kare.py
    python 20kare.py --video videoplayback.mp4 --baslangic 17.4 --bitis 20.0 --aralik 0.2
    python 20kare.py --cikti yeni_cukur_kareleri
"""

import os
import sys
import argparse
import cv2

import config


def video_yolu_cozumle(video_arg=None):
    """Verilen video yolunu veya projedeki mevcut varsayılan videoyu çözümler."""
    if video_arg:
        aday = video_arg if os.path.isabs(video_arg) else os.path.join(config.PROJE_DIZINI, video_arg)
        if os.path.exists(aday):
            return aday
        if os.path.exists(video_arg):
            return os.path.abspath(video_arg)
        raise FileNotFoundError(f"Belirtilen video dosyası bulunamadı: {video_arg}")

    # Önce video2.mp4 ve alternatiflerini, yoksa config.ADAY_VIDEOLAR listesini kontrol et
    aday_isimler = [
        "video2.mp4",
        "video2.MP4",
        "videoplayback.mp4",
        os.path.join("Pothole_Detection_YOLOv8", "assets", "final.mp4"),
    ]
    for isim in aday_isimler:
        tam_yol = os.path.join(config.PROJE_DIZINI, isim)
        if os.path.exists(tam_yol):
            return tam_yol

    if os.path.exists(config.VARSAYILAN_VIDEO):
        return config.VARSAYILAN_VIDEO

    raise FileNotFoundError(
        f"'{config.PROJE_DIZINI}' dizininde işlenecek video dosyası bulunamadı!"
    )


def kare_araligi_cikar(
    video_yolu=None,
    cikti_klasoru=None,
    baslangic_saniye=17.4,
    bitis_saniye=20.0,
    aralik_saniye=0.2,
    onek="cukur",
):
    """
    Videonun [baslangic_saniye, bitis_saniye] aralığından her aralik_saniye'de bir
    kare çıkarıp cikti_klasoru dizinine JPG olarak kaydeder.
    """
    cozulmus_video = video_yolu_cozumle(video_yolu)
    if cikti_klasoru is None:
        cikti_klasoru = os.path.join(config.PROJE_DIZINI, "yeni_cukur_kareleri")
    elif not os.path.isabs(cikti_klasoru):
        cikti_klasoru = os.path.join(config.PROJE_DIZINI, cikti_klasoru)

    os.makedirs(cikti_klasoru, exist_ok=True)

    cap = cv2.VideoCapture(cozulmus_video)
    if not cap.isOpened():
        raise RuntimeError(f"Video dosyası açılamadı: {cozulmus_video}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    fps = 30.0 if (fps is None or fps <= 0 or fps != fps) else float(fps)
    toplam_kare = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    video_suresi_sn = (toplam_kare / fps) if toplam_kare > 0 else float("inf")

    baslangic_saniye = max(0.0, float(baslangic_saniye))
    if toplam_kare > 0 and baslangic_saniye >= video_suresi_sn:
        baslangic_saniye = max(0.0, video_suresi_sn - 2.0)

    bitis_saniye = max(baslangic_saniye, float(bitis_saniye))
    if toplam_kare > 0:
        bitis_saniye = min(bitis_saniye, video_suresi_sn)

    aralik_saniye = max(0.03, float(aralik_saniye))

    baslangic_kare = int(baslangic_saniye * fps)
    bitis_kare = int(bitis_saniye * fps)
    kare_adimi = max(1, int(round(aralik_saniye * fps)))

    print(f"[BİLGİ] Kaynak Video : {cozulmus_video}")
    print(f"[BİLGİ] Video FPS    : {fps:.2f} | Toplam Kare: {toplam_kare}")
    print(
        f"[BİLGİ] {baslangic_saniye:.2f} sn - {bitis_saniye:.2f} sn arası "
        f"her {aralik_saniye:.2f} sn'de ({kare_adimi} karede) bir görüntü alınıyor..."
    )

    cap.set(cv2.CAP_PROP_POS_FRAMES, baslangic_kare)
    kare_no = baslangic_kare
    kaydedilen = 0
    kaydedilen_dosyalar = []

    while cap.isOpened() and kare_no <= bitis_kare:
        ret, frame = cap.read()
        if not ret or frame is None:
            break

        if (kare_no - baslangic_kare) % kare_adimi == 0:
            anlik_sn = kare_no / fps
            dosya_adi = f"{onek}_{kaydedilen + 1:02d}_sn_{anlik_sn:.2f}.jpg"
            hedef_yol = os.path.join(cikti_klasoru, dosya_adi)
            cv2.imwrite(hedef_yol, frame)
            kaydedilen += 1
            kaydedilen_dosyalar.append(hedef_yol)

        kare_no += 1

    cap.release()
    print(f"[TAMAMLANDI] Toplam {kaydedilen} adet kare '{cikti_klasoru}' klasörüne çıkarıldı.")
    return {
        "video_yolu": cozulmus_video,
        "cikti_klasoru": cikti_klasoru,
        "fps": round(fps, 2),
        "baslangic_saniye": round(baslangic_saniye, 2),
        "bitis_saniye": round(bitis_saniye, 2),
        "aralik_saniye": round(aralik_saniye, 2),
        "kaydedilen_kare_sayisi": kaydedilen,
        "dosyalar": kaydedilen_dosyalar,
    }


def argumanlari_cozumle(argv=None):
    parser = argparse.ArgumentParser(
        description="Belirli saniye aralığındaki video karelerini çıkaran yardımcı araç."
    )
    parser.add_argument(
        "--video",
        default=None,
        help="İşlenecek video dosyası yolu (varsayılan: mevcut proje videosu)",
    )
    parser.add_argument(
        "--cikti",
        default="yeni_cukur_kareleri",
        help="Karelerin kaydedileceği klasör (varsayılan: yeni_cukur_kareleri)",
    )
    parser.add_argument(
        "--baslangic",
        type=float,
        default=17.4,
        help="Başlangıç saniyesi (varsayılan: 17.4)",
    )
    parser.add_argument(
        "--bitis",
        type=float,
        default=20.0,
        help="Bitiş saniyesi (varsayılan: 20.0)",
    )
    parser.add_argument(
        "--aralik",
        type=float,
        default=0.2,
        help="Kare yakalama aralığı - saniye (varsayılan: 0.2)",
    )
    parser.add_argument(
        "--onek",
        default="cukur",
        help="Kaydedilecek dosya adı öneki (varsayılan: cukur)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = argumanlari_cozumle(argv)
    try:
        return kare_araligi_cikar(
            video_yolu=args.video,
            cikti_klasoru=args.cikti,
            baslangic_saniye=args.baslangic,
            bitis_saniye=args.bitis,
            aralik_saniye=args.aralik,
            onek=args.onek,
        )
    except Exception as exc:
        print(f"[HATA] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
