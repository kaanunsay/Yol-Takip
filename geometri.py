"""Kutu geometrisi ve yol düzlemi üzerinde metre cinsinden ölçüm."""

import math

import numpy as np

import config


def iou(a, b):
    kesisim = _kesisim(a, b)
    if kesisim <= 0:
        return 0.0
    return kesisim / float(_alan(a) + _alan(b) - kesisim)


def io_min(a, b):
    """Kesişimin küçük kutuya oranı; büyük hasarın içindeki parça kutuları yakalar."""
    kesisim = _kesisim(a, b)
    return kesisim / float(min(_alan(a), _alan(b))) if kesisim > 0 else 0.0


def _alan(k):
    return max(1e-6, (k[2] - k[0]) * (k[3] - k[1]))


def _kesisim(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def merkez(k):
    return ((k[0] + k[2]) / 2.0, (k[1] + k[3]) / 2.0)


def merkez_mesafesi(a, b):
    (ax, ay), (bx, by) = merkez(a), merkez(b)
    return math.hypot(ax - bx, ay - by)


def aktif_yatay_sinirlar(kare, esik=14.0):
    """Sağ/soldaki siyah bantları (pillarbox) dışarıda bırakan [x1, x2); kare karanlıksa None."""
    genislik = kare.shape[1]
    sutunlar = kare.mean(axis=(0, 2)) if kare.ndim == 3 else kare.mean(axis=0)
    dolu = np.where(sutunlar > esik)[0]
    if len(dolu) < genislik * 0.4:  # gece/tünel: buradan bant sınırı çıkarılamaz
        return None
    return int(dolu[0]), int(dolu[-1]) + 1


class AktifAlan:
    """Bant sınırını ancak art arda `sabir` kare aynı görülünce değiştirir."""

    def __init__(self, sabir=15, pay=3):
        self.sabir, self.pay = sabir, pay
        self.sinir = self._aday = None
        self._sayac = 0

    def _ayni(self, a, b):
        return b is not None and abs(a[0] - b[0]) <= self.pay and abs(a[1] - b[1]) <= self.pay

    def guncelle(self, kare):
        yeni = aktif_yatay_sinirlar(kare)
        if yeni is None:
            return self.sinir or (0, kare.shape[1])
        if self.sinir is None:
            self.sinir = yeni
        elif self._ayni(yeni, self.sinir):
            self._sayac = 0
        else:
            self._sayac = self._sayac + 1 if self._ayni(yeni, self._aday) else 1
            self._aday = yeni
            if self._sayac >= self.sabir:
                self.sinir, self._sayac = yeni, 0
        return self.sinir


class YerDuzlemi:
    """Düz yol ve iğne deliği kamera varsayımıyla piksel -> metre.

    Kamera yüksekliği H, ufuk satırı y0 ise y satırındaki zemin noktasının
    uzaklığı Z = f·H / (y − y0); aynı satırda w piksel genişlik w·H / (y − y0) metredir.
    """

    def __init__(self, aktif_genislik, kare_yukseklik, ufuk_orani=None,
                 kamera_yuksekligi=None, gorus_acisi=None):
        self.ufuk_y = kare_yukseklik * (ufuk_orani if ufuk_orani is not None else config.UFUK_ORANI)
        self.H = kamera_yuksekligi or config.KAMERA_YUKSEKLIGI_M
        aci = gorus_acisi or config.YATAY_GORUS_ACISI
        self.f = (aktif_genislik / 2.0) / math.tan(math.radians(aci) / 2.0)

    def olcu(self, kutu):
        """(genişlik_m, uzunluk_m)."""
        x1, y1, x2, y2 = kutu
        alt = max(3.0, y2 - self.ufuk_y)
        ust = max(3.0, y1 - self.ufuk_y)
        genislik = (x2 - x1) * self.H / alt
        uzunluk = self.f * self.H * (1.0 / ust - 1.0 / alt)
        genislik = min(3.0, max(0.05, genislik))
        # Ufka yakında 1 piksellik hata uzunluğu uçurur; genişliğe göre sınırla.
        uzunluk = min(genislik * 1.8, max(genislik * 0.5, uzunluk))
        return round(genislik, 2), round(uzunluk, 2)


def siddet_sinifi(genislik_m, uzunluk_m):
    cap = math.sqrt(genislik_m * uzunluk_m)
    if cap >= config.BUYUK_ESIK_M:
        return "Buyuk"
    if cap >= config.ORTA_ESIK_M:
        return "Orta"
    return "Kucuk"
