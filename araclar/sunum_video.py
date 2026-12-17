"""Bir videoyu modelle baştan sona işler; kutulu video ve bulunan çukurların zaman listesini üretir.

    python araclar/sunum_video.py video.mp4 sunum/video

Çıktı: `tespit.mp4` (H.264) ve `olaylar.json`. `sunum/index.html` bu ikisini okur.
"""

import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tespit_motoru import TespitMotoru  # noqa: E402


def isle(video, cikti, model_yolu=None):
    os.makedirs(cikti, exist_ok=True)
    motor = TespitMotoru(model_yolu=model_yolu)
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise SystemExit(f"Video açılamadı: {video}")
    fps, w, h = cap.get(cv2.CAP_PROP_FPS), int(cap.get(3)), int(cap.get(4))
    yazici = cv2.VideoWriter(os.path.join(cikti, "tespit.mp4"), cv2.VideoWriter_fourcc(*"avc1"), fps, (w, h))
    olaylar, n = [], 0
    while True:
        ok, kare = cap.read()
        if not ok:
            break
        n += 1
        sonuc = motor.kare_isle(kare, n, cizim_yap=True)
        for t in sonuc["yeni_hasarlar"]:
            olaylar.append({"id": t["hasar_id"], "kare": n, "sn": round(n / fps, 2), "siddet": t["siddet"],
                            "cm": int(t["genislik_m"] * 100), "guven": int(round(t["guven"] * 100))})
        yazici.write(sonuc["cizimli_kare"])
    yazici.release()
    cap.release()
    with open(os.path.join(cikti, "olaylar.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "kare": n, "olaylar": olaylar}, f, ensure_ascii=False, indent=1)
    return n, len(olaylar)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    kare, adet = isle(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    print(f"{kare} kare işlendi, {adet} çukur kaydı")
