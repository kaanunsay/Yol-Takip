"""Sahte model ve yapay yol görüntüsü: torch olmadan tüm boru hattı sınanır."""

import os
import shutil

import cv2
import numpy as np

import config


class _Kutu:
    def __init__(self, xyxy, guven, sinif=0):
        self.xyxy = [np.array(xyxy, dtype=float)]
        self.conf = [guven]
        self.cls = [sinif]


class _Sonuc:
    def __init__(self, kutular):
        self.boxes = kutular


class SahteModel:
    """Görüntüdeki koyu lekeleri "çukur" sayar."""

    names = {0: "Cukur"}

    def __init__(self, guven=0.6, yaklastikca=False):
        self.guven = guven
        self.yaklastikca = yaklastikca  # gerçek model gibi: yaklaştıkça güven artar

    def predict(self, source, conf=0.2, **_):
        gri = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
        _, maske = cv2.threshold(gri, 50, 255, cv2.THRESH_BINARY_INV)
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        kutular = []
        for k in konturlar:
            x, y, w, h = cv2.boundingRect(k)
            guven = min(0.95, max(0.25, (y - 150) / 150)) if self.yaklastikca else self.guven
            if 8 <= w <= 120 and 5 <= h <= 80 and guven >= conf:
                kutular.append(_Kutu((x, y, x + w, y + h), guven))
        return [_Sonuc(kutular)]


_RASTGELE = np.random.default_rng(7)
_ZEMIN = cv2.GaussianBlur(_RASTGELE.integers(90, 170, (900, 640), dtype=np.uint8), (5, 5), 0)


def yol_karesi(kaydirma=0, cukurlar=((300, 190),)):
    """Dokulu, `kaydirma` piksel aşağı akmış yol; çukurlar zeminle birlikte hareket eder."""
    baslangic = 500 - kaydirma
    kare = cv2.cvtColor(_ZEMIN[baslangic:baslangic + 360].copy(), cv2.COLOR_GRAY2BGR)
    for x, y in cukurlar:
        cv2.ellipse(kare, (x, y + kaydirma), (18, 8), 0, 0, 360, (15, 15, 15), -1)
    return kare


def video_yaz(yol, kare_sayisi=20, **kw):
    yazici = cv2.VideoWriter(yol, cv2.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
    for i in range(kare_sayisi):
        yazici.write(yol_karesi(i * 4, **kw))
    yazici.release()
    return yol


def veriyi_temizle():
    assert "yol_test_" in config.VERI_DIZINI, "testler gerçek veri klasöründe çalışmamalı"
    shutil.rmtree(config.VERI_DIZINI, ignore_errors=True)
    config.klasorleri_hazirla()


def gecici_yol(ad):
    config.klasorleri_hazirla()
    return os.path.join(config.VERI_DIZINI, ad)
