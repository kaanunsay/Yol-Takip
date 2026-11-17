"""
ABB Yol - Model İstatistik ve Demo Klip Üretim Betiği (`test_pothole_model.py`)

Kullanım Örnekleri:
    python test_pothole_model.py
    python test_pothole_model.py --video videoplayback.mp4 --model sikikai.pt --demo-saniye 5
"""

import os
import time
import csv
import argparse
import cv2
from ultralytics import YOLO

import config


def main(argv=None):
    parser = argparse.ArgumentParser(description="Model İstatistik ve Demo Video Üretici")
    parser.add_argument("--model", default=config.VARSAYILAN_MODEL, help="Model yolu (.pt)")
    parser.add_argument("--video", default=config.VARSAYILAN_VIDEO, help="Video yolu (.mp4)")
    parser.add_argument("--conf", type=float, default=0.26, help="Güven eşiği")
    parser.add_argument("--stride", type=int, default=15, help="Kare örnekleme adımı")
    parser.add_argument("--demo-saniye", type=float, default=4.0, help="Demo video süresi (sn)")
    args = parser.parse_args(argv)

    config.klasorleri_hazirla()
    model_yolu = args.model if os.path.exists(args.model) else config.VARSAYILAN_MODEL
    video_yolu = args.video if os.path.exists(args.video) else config.VARSAYILAN_VIDEO
    output_video = os.path.join(config.CIKTILAR_DIZINI, "demo_tespit_klip.mp4")
    output_csv = os.path.join(config.RAPORLAR_DIZINI, "kare_istatistikleri.csv")

    model = YOLO(model_yolu)
    print(f"[BİLGİ] Model: {model_yolu} | Sınıflar: {model.names}")

    cap = cv2.VideoCapture(video_yolu)
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {video_yolu}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"[BİLGİ] Video: {video_yolu} ({total_frames} kare, {fps:.2f} FPS, {w}x{h})")

    stats_rows = []
    frame_idx = 0
    t0 = time.time()
    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        if frame_idx % max(1, args.stride) == 0:
            results = model.predict(frame, conf=args.conf, verbose=False)[0]
            n_det = len(results.boxes)
            confs = results.boxes.conf.tolist() if n_det else []
            stats_rows.append({
                "frame": frame_idx,
                "time_s": round(frame_idx / fps, 2),
                "num_detections": n_det,
                "avg_confidence": round(sum(confs) / len(confs), 3) if confs else 0.0,
                "max_confidence": round(max(confs), 3) if confs else 0.0,
            })
        frame_idx += 1
    cap.release()
    elapsed = max(0.01, time.time() - t0)
    print(f"[BİLGİ] Taranan örnek kare sayısı: {len(stats_rows)} ({elapsed:.2f} sn)")

    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["frame", "time_s", "num_detections", "avg_confidence", "max_confidence"],
        )
        writer.writeheader()
        writer.writerows(stats_rows)

    frames_with_detection = sum(1 for r in stats_rows if r["num_detections"] > 0)
    if stats_rows:
        oran = 100.0 * frames_with_detection / len(stats_rows)
        print(f"[SONUÇ] Çukur tespit edilen örneklenmiş kare oranı: {frames_with_detection}/{len(stats_rows)} (%{oran:.1f})")

    if args.demo_saniye > 0:
        cap = cv2.VideoCapture(video_yolu)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        out = cv2.VideoWriter(output_video, fourcc, fps, (w, h))
        n_demo_frames = int(fps * args.demo_saniye)
        for _ in range(n_demo_frames):
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            results = model.predict(frame, conf=args.conf, verbose=False)[0]
            out.write(results.plot())
        cap.release()
        out.release()
        print(f"[ÇIKTI] Demo video kaydedildi      : {output_video}")

    print(f"[ÇIKTI] İstatistik CSV kaydedildi : {output_csv}")


if __name__ == "__main__":
    main()
