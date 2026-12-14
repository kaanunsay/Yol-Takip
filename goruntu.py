"""Zor koşullar için ön işlem; yalnızca ölçüm gerektiğini gösterince uygulanır.

Temiz, aydınlık görüntüye dokunulmaz (filtre onda başarıyı düşürür). Karanlık
görüntü aydınlatılır, kumlu (gürültülü) görüntü kenar koruyan filtreden geçer.
"""

import cv2
import numpy as np

KARANLIK_ESIGI = 60.0   # yol bölgesinin medyan parlaklığı (örnek videoda 78-101)
HEDEF_PARLAKLIK = 90.0
MAKS_KAZANC = 6.0
GURULTU_ESIGI = 1.5     # tahmini gürültü sapması (örnek videoda 0,25)

_LAPLAS = np.float32([[1, -2, 1], [-2, 4, -2], [1, -2, 1]])


def _yol_grisi(kare, aktif):
    """Yol bölgesinin, 640 piksellik görüntüye denk ölçekte gri hali."""
    h, w = kare.shape[:2]
    bolge = kare[int(h * 0.45):int(h * 0.89), aktif[0]:aktif[1]]
    gri = cv2.cvtColor(bolge, cv2.COLOR_BGR2GRAY)
    if w > 640:
        gri = cv2.resize(gri, None, fx=640.0 / w, fy=640.0 / w, interpolation=cv2.INTER_AREA)
    return gri


def gurultu_tahmini(gri):
    """Immerkaer süzgecinin medyanı; kenarlardan az etkilenir."""
    fark = np.abs(cv2.filter2D(gri.astype(np.float32), -1, _LAPLAS))
    return float(np.median(fark)) / 0.6745 / 6.0


def iyilestir(kare, aktif=None):
    """(işlenecek kare, uygulananlar). Gerek yoksa karenin kendisi döner."""
    aktif = aktif or (0, kare.shape[1])
    gri = _yol_grisi(kare, aktif)
    uygulanan = []
    parlaklik = float(np.median(gri))
    if parlaklik < KARANLIK_ESIGI:
        kazanc = min(MAKS_KAZANC, HEDEF_PARLAKLIK / max(1.0, parlaklik))
        kare = cv2.convertScaleAbs(kare, alpha=kazanc)
        gri = cv2.convertScaleAbs(gri, alpha=kazanc)
        uygulanan.append("aydinlatma")
    gurultu = gurultu_tahmini(gri)
    if gurultu > GURULTU_ESIGI:
        kare = cv2.bilateralFilter(kare, 9 if gurultu > 4 else 7, max(30.0, 6.0 * gurultu), 5)
        uygulanan.append("gurultu_azaltma")
    return kare, uygulanan
