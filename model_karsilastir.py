import os
import json
import time
import cv2
from ultralytics import YOLO

import config


def modelleri_karsilastir(video_yolu=None, ornek_kare_sayisi=35, conf_esigi=None):
    """
    config.ADAY_MODELLER içindeki tüm yol hasar modellerini örneklenmiş video kareleri
    üzerinde hız (FPS), tespit sayısı, ROI içi geçerli tespit sayısı ve güven skoru
    açısından kıyaslar ve sonucu JSON olarak kaydeder.
    """
    config.klasorleri_hazirla()

    if video_yolu is None:
        video_yolu = config.VARSAYILAN_VIDEO
    if conf_esigi is None:
        conf_esigi = config.GUVEN_ESIGI

    if not os.path.exists(video_yolu):
        raise FileNotFoundError(f"Test videosu bulunamadı: {video_yolu}")

    cap = cv2.VideoCapture(video_yolu)
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {video_yolu}")

    toplam_kare = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 30.0
    genislik = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    yukseklik = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    yol_ust_sinir = int(yukseklik * config.YOL_UST_SINIR_ORANI)

    adim = max(1, toplam_kare // ornek_kare_sayisi)
    ornek_kareler = []

    for idx in range(0, toplam_kare, adim):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if ret:
            ornek_kareler.append((idx, frame))
        if len(ornek_kareler) >= ornek_kare_sayisi:
            break
    cap.release()

    print("=" * 72)
    print(f"ABB YOL - MODEL PERFORMANS VE DOĞRULUK KIYASLAMASI")
    print(f"Video       : {os.path.basename(video_yolu)} ({genislik}x{yukseklik} @ {fps_video:.2f} FPS)")
    print(f"Örnek Kare  : {len(ornek_kareler)} / {toplam_kare} kare (Güven Eşiği: {conf_esigi})")
    print("=" * 72)

    sonuclar_listesi = []

    for model_yolu in config.ADAY_MODELLER:
        model_adi = os.path.basename(model_yolu)
        if not os.path.exists(model_yolu):
            print(f"[UYARI] {model_adi} bulunamadı, atlanıyor.")
            continue

        model = YOLO(model_yolu)
        siniflar = model.names

        # Model ısınma (warm-up) turu
        if ornek_kareler:
            model.predict(source=ornek_kareler[0][1], conf=conf_esigi, imgsz=config.GIRIS_COZUNURLUK, verbose=False)

        toplam_ham_tespit = 0
        toplam_roi_tespit = 0
        tespitli_kare_sayisi = 0
        guven_skorlari = []

        t_baslangic = time.perf_counter()
        for _, kare in ornek_kareler:
            res = model.predict(
                source=kare,
                conf=conf_esigi,
                imgsz=config.GIRIS_COZUNURLUK,
                verbose=False
            )[0]

            karede_gecerli_var = False
            for box in res.boxes:
                toplam_ham_tespit += 1
                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                bw, bh = x2 - x1, y2 - y1

                # ROI ve kutu boyutu filtresi kontrolü
                if y1 > yol_ust_sinir:
                    if (config.MIN_KUTU_GENISLIK < bw < int(genislik * config.MAKS_KUTU_GENISLIK_ORANI) and
                            config.MIN_KUTU_YUKSEKLIK < bh < int(yukseklik * config.MAKS_KUTU_YUKSEKLIK_ORANI)):
                        toplam_roi_tespit += 1
                        guven_skorlari.append(conf)
                        karede_gecerli_var = True

            if karede_gecerli_var:
                tespitli_kare_sayisi += 1

        gecen_sure = time.perf_counter() - t_baslangic
        isleme_fps = len(ornek_kareler) / gecen_sure if gecen_sure > 0 else 0.0
        ort_guven = sum(guven_skorlari) / len(guven_skorlari) if guven_skorlari else 0.0
        maks_guven = max(guven_skorlari) if guven_skorlari else 0.0

        # Bileşik kalite skoru: geçerli tespit oranı * ortalama güven * hız faktörü
        tespit_orani = tespitli_kare_sayisi / len(ornek_kareler) if ornek_kareler else 0.0
        kalite_skoru = round((toplam_roi_tespit * 0.4) + (ort_guven * 30.0) + (tespit_orani * 20.0), 2)

        model_ozeti = {
            "model_adi": model_adi,
            "model_yolu": model_yolu,
            "boyut_mb": round(os.path.getsize(model_yolu) / (1024 * 1024), 2),
            "siniflar": {str(k): v for k, v in siniflar.items()},
            "ornek_kare_sayisi": len(ornek_kareler),
            "toplam_ham_tespit": toplam_ham_tespit,
            "gecerli_roi_tespit": toplam_roi_tespit,
            "tespitli_kare_sayisi": tespitli_kare_sayisi,
            "tespit_orani_yuzde": round(tespit_orani * 100, 1),
            "ortalama_guven": round(ort_guven, 3),
            "maksimum_guven": round(maks_guven, 3),
            "isleme_suresi_sn": round(gecen_sure, 2),
            "ortalama_fps": round(isleme_fps, 1),
            "kalite_skoru": kalite_skoru,
        }
        sonuclar_listesi.append(model_ozeti)

        print(
            f"Model: {model_adi:<24} | "
            f"ROI Tespit: {toplam_roi_tespit:>3} (Ham: {toplam_ham_tespit:>3}) | "
            f"Ort.Güven: {ort_guven:.2f} | "
            f"Hız: {isleme_fps:>5.1f} FPS | "
            f"Skor: {kalite_skoru}"
        )

    # En yüksek kalite skoruna göre sırala
    sonuclar_listesi.sort(key=lambda x: x["kalite_skoru"], reverse=True)
    onerilen_model = sonuclar_listesi[0]["model_adi"] if sonuclar_listesi else None

    rapor_verisi = {
        "tarih": time.strftime("%Y-%m-%d %H:%M:%S"),
        "test_videosu": video_yolu,
        "guven_esigi": conf_esigi,
        "onerilen_model": onerilen_model,
        "modeller": sonuclar_listesi,
    }

    with open(config.MODEL_KIYASLAMA_RAPORU_JSON, "w", encoding="utf-8") as f:
        json.dump(rapor_verisi, f, ensure_ascii=False, indent=2)

    print("-" * 72)
    print(f"[SONUÇ] Önerilen En İyi Model : {onerilen_model}")
    print(f"[RAPOR] Kıyaslama kaydedildi  : {config.MODEL_KIYASLAMA_RAPORU_JSON}")
    return rapor_verisi


if __name__ == "__main__":
    modelleri_karsilastir()
