"""
Videonun tamamından eşit aralıklarla belirtilen sayıda (varsayılan: 150)
eğitim/etiketleme karesi çıkaran yardımcı betik.

Kullanım Örnekleri:
    python kare_cikar.150.py
    python kare_cikar.150.py --video videoplayback.mp4 --adet 150 --cikti egitim_resimleri_150
"""

import os
import sys
import argparse
import cv2

import config


def esit_aralikli_kare_cikar(
    video_yolu=None,
    cikti_klasoru=None,
    hedef_adet=150,
    onek="kare",
):
    """
    Videonun başından sonuna kadar eşit aralıklarla en fazla `hedef_adet`
    adet kare çıkarıp `cikti_klasoru` dizinine kaydeder.
    """
    if video_yolu:
        cozulmus_video = (
            video_yolu
            if os.path.isabs(video_yolu)
            else os.path.join(config.PROJE_DIZINI, video_yolu)
        )
        if not os.path.exists(cozulmus_video) and os.path.exists(video_yolu):
            cozulmus_video = os.path.abspath(video_yolu)
    else:
        cozulmus_video = config.VARSAYILAN_VIDEO

    if not os.path.exists(cozulmus_video):
        raise FileNotFoundError(f"Video dosyası bulunamadı: {cozulmus_video}")

    if cikti_klasoru is None:
        cikti_klasoru = os.path.join(config.PROJE_DIZINI, "egitim_resimleri_150")
    elif not os.path.isabs(cikti_klasoru):
        cikti_klasoru = os.path.join(config.PROJE_DIZINI, cikti_klasoru)

    os.makedirs(cikti_klasoru, exist_ok=True)
    hedef_adet = max(1, int(hedef_adet))

    cap = cv2.VideoCapture(cozulmus_video)
    if not cap.isOpened():
        raise RuntimeError(f"Video dosyası açılamadı: {cozulmus_video}")

    toplam_kare = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    aralik = max(1, toplam_kare // hedef_adet) if toplam_kare > 0 else 1

    print(f"[BİLGİ] Kaynak Video : {cozulmus_video}")
    print(f"[BİLGİ] Toplam Kare  : {toplam_kare} | Hedef Adet: {hedef_adet} | Kare Adımı: {aralik}")

    sayac = 0
    kare_no = 0
    kaydedilen_dosyalar = []

    while cap.isOpened() and sayac < hedef_adet:
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        if kare_no % aralik == 0:
            dosya_adi = f"{onek}_{sayac:03d}.jpg"
            hedef_yol = os.path.join(cikti_klasoru, dosya_adi)
            cv2.imwrite(hedef_yol, frame)
            kaydedilen_dosyalar.append(hedef_yol)
            sayac += 1
        kare_no += 1

    cap.release()
    print(f"[TAMAMLANDI] Toplam {sayac} adet kare '{cikti_klasoru}' klasörüne çıkarıldı.")
    return {
        "video_yolu": cozulmus_video,
        "cikti_klasoru": cikti_klasoru,
        "toplam_kare": toplam_kare,
        "hedef_adet": hedef_adet,
        "aralik": aralik,
        "kaydedilen_kare_sayisi": sayac,
        "dosyalar": kaydedilen_dosyalar,
    }


def argumanlari_cozumle(argv=None):
    parser = argparse.ArgumentParser(
        description="Videodan eşit aralıklarla eğitim karesi çıkaran yardımcı araç."
    )
    parser.add_argument(
        "--video",
        default=None,
        help="İşlenecek video dosyası yolu (varsayılan: videoplayback.mp4)",
    )
    parser.add_argument(
        "--cikti",
        default="egitim_resimleri_150",
        help="Karelerin kaydedileceği klasör (varsayılan: egitim_resimleri_150)",
    )
    parser.add_argument(
        "--adet",
        type=int,
        default=150,
        help="Çıkarılacak maksimum kare sayısı (varsayılan: 150)",
    )
    parser.add_argument(
        "--onek",
        default="kare",
        help="Kaydedilecek dosya adı öneki (varsayılan: kare)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = argumanlari_cozumle(argv)
    try:
        return esit_aralikli_kare_cikar(
            video_yolu=args.video,
            cikti_klasoru=args.cikti,
            hedef_adet=args.adet,
            onek=args.onek,
        )
    except Exception as exc:
        print(f"[HATA] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
