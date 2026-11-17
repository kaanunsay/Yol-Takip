"""
ABB Yol - Final Tespit Betiği (`final_tespit.py`)
Modüler mimariye (`config`, `kamera_yoneticisi`, `tespit_motoru`, `raporlama`, `ana_sistem`)
entegre edilmiş ana çalıştırma noktası.

Kullanım Örnekleri:
    python final_tespit.py
    python final_tespit.py --kaynak 0
    python final_tespit.py --kaynak videoplayback.mp4 --headless --kaydet-video
    python final_tespit.py --model Pothole-bestYolov8s.pt --conf 0.30 --max-kare 500
"""

from ana_sistem import YolHasarTespitSistemi, argumanlari_cozumle, main

__all__ = ["YolHasarTespitSistemi", "argumanlari_cozumle", "main"]

if __name__ == "__main__":
    main()
