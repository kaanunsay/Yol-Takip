"""Araç hareketini telafi eden çoklu nesne takibi.

Yol bir düzlem olduğundan ardışık iki kare arasındaki hareketi bir homografi
anlatır. Onu optik akışla bulup her izin kutusunu taşıyoruz: araç dönse,
yavaşlasa ya da hızlansa da aynı çukur aynı kimlikte kalır.
"""

import cv2
import numpy as np

import config
from geometri import io_min, iou, merkez, merkez_mesafesi


def makul_hareket(H, bolge):
    """Yol bölgesi tek karede tersyüz olmamalı ve alanı aşırı değişmemeli.

    (H'nin sol üst 2x2 determinantı perspektif yüzünden bunu ölçmez; normal
    sürüş hareketlerini de reddediyordu.)
    """
    x1, y1, x2, y2 = bolge
    koseler = np.float32([[x1, y1], [x2, y1], [x2, y2], [x1, y2]]).reshape(-1, 1, 2)
    yeni = cv2.perspectiveTransform(koseler, H).astype(np.float32)
    oran = cv2.contourArea(yeni) / max(1.0, float((x2 - x1) * (y2 - y1)))
    return bool(cv2.isContourConvex(yeni)) and 0.6 < oran < 2.5


class YolHareketi:
    def __init__(self):
        self.onceki = None

    def sifirla(self):
        self.onceki = None

    def guncelle(self, kare, bolge):
        """Önceki kareden bu kareye yol düzlemi homografisi; güvenilir değilse None."""
        gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY) if kare.ndim == 3 else kare
        onceki, self.onceki = self.onceki, gri
        if onceki is None or onceki.shape != gri.shape:
            return None

        x1, y1, x2, y2 = bolge
        maske = np.zeros(gri.shape, np.uint8)
        maske[y1:y2, x1:x2] = 255
        p0 = cv2.goodFeaturesToTrack(onceki, maxCorners=200, qualityLevel=0.01, minDistance=6, mask=maske)
        if p0 is None or len(p0) < 12:
            return None
        p1, ok1, _ = cv2.calcOpticalFlowPyrLK(onceki, gri, p0, None, winSize=(21, 21), maxLevel=3)
        geri, ok2, _ = cv2.calcOpticalFlowPyrLK(gri, onceki, p1, None, winSize=(21, 21), maxLevel=3)
        iyi = (ok1.ravel() == 1) & (ok2.ravel() == 1) & (np.abs(p0 - geri).reshape(-1, 2).max(axis=1) < 1.0)
        if iyi.sum() < 12:
            return None
        H, ic = cv2.findHomography(p0[iyi], p1[iyi], cv2.RANSAC, 2.0)
        if H is None or ic is None or ic.sum() < 10:
            return None
        return H if makul_hareket(H, bolge) else None


def kutu_tasi(kutu, H):
    x1, y1, x2, y2 = kutu
    koseler = np.float32([[x1, y1], [x2, y1], [x2, y2], [x1, y2]]).reshape(-1, 1, 2)
    t = cv2.perspectiveTransform(koseler, H).reshape(-1, 2)
    yeni = [float(t[:, 0].min()), float(t[:, 1].min()), float(t[:, 0].max()), float(t[:, 1].max())]
    if max(abs(a - b) for a, b in zip(yeni, kutu)) > 90:  # tek karede imkânsız sıçrama
        return list(kutu)
    return yeni


def arac_duruyor(H, esik=0.4):
    """Yol bölgesindeki örnek noktalar yerinde kalıyorsa araç duruyordur."""
    noktalar = np.float32([[200, 200], [440, 200], [120, 300], [520, 300]]).reshape(-1, 1, 2)
    return float(np.abs(cv2.perspectiveTransform(noktalar, H) - noktalar).max()) < esik


class Iz:
    def __init__(self, iz_no, kutu, guven, tur, kare_no):
        self.no = iz_no
        self.tur = tur
        self.kutu = list(map(float, kutu))
        self.ilk_kare = self.son_kare = kare_no
        self.isabet = 1
        self.kayip = 0
        self.maks_guven = self.son_guven = float(guven)
        self.hiz = (0.0, 0.0)
        self.onayli = False
        self.hasar_id = None
        self.gozlemler = [(kare_no, list(self.kutu), float(guven))]

    def tahminler(self, H):
        """Bu karede beklenen olası konumlar."""
        adaylar = [self.kutu]
        vx, vy = self.hiz
        if vx or vy:
            adaylar.append([self.kutu[0] + vx, self.kutu[1] + vy, self.kutu[2] + vx, self.kutu[3] + vy])
        if H is not None:
            adaylar.insert(0, kutu_tasi(self.kutu, H))
        return adaylar

    def eslestir(self, kutu, guven, kare_no):
        adim = max(1, kare_no - self.son_kare)
        (ex, ey), (yx, yy) = merkez(self.gozlemler[-1][1]), merkez(kutu)
        vx, vy = self.hiz
        self.hiz = (0.6 * vx + 0.4 * (yx - ex) / adim, 0.6 * vy + 0.4 * (yy - ey) / adim)
        self.kutu = list(map(float, kutu))
        self.son_kare = kare_no
        self.isabet += 1
        self.kayip = 0
        self.son_guven = float(guven)
        self.maks_guven = max(self.maks_guven, float(guven))
        self.gozlemler.append((kare_no, list(self.kutu), float(guven)))
        del self.gozlemler[:-150]


class Takipci:
    def __init__(self, onay_kare=None, hizli_onay_guven=None, kayip_siniri=None):
        self.onay_kare = onay_kare or config.ONAY_KARE_SAYISI
        self.hizli_onay_guven = hizli_onay_guven or config.HIZLI_ONAY_GUVEN
        self.kayip_siniri = kayip_siniri or config.TAKIP_KAYIP_KARE_SINIRI
        self.sifirla()

    def sifirla(self):
        self.izler = []
        self.bitenler = []
        self._sayac = 0

    def guncelle(self, tespitler, H, kare_no, alt_sinir):
        """`tespitler`: [(kutu, güven, tür)]. Bu karede eşleşen/açılan izleri döndürür."""
        tahminler = {iz.no: iz.tahminler(H) for iz in self.izler}
        duruyor = H is not None and arac_duruyor(H)

        adaylar = []
        for i, (kutu, _, _) in enumerate(tespitler):
            for iz in self.izler:
                skor = self._skor(kutu, tahminler[iz.no], iz)
                if skor is not None:
                    adaylar.append((skor, i, iz))

        kullanilan_tespit, kullanilan_iz, gorunen = set(), set(), []
        for _, i, iz in sorted(adaylar, key=lambda a: a[0], reverse=True):
            if i in kullanilan_tespit or iz.no in kullanilan_iz:
                continue
            kutu, guven, _ = tespitler[i]
            iz.eslestir(kutu, guven, kare_no)
            kullanilan_tespit.add(i)
            kullanilan_iz.add(iz.no)
            gorunen.append(iz)

        for iz in self.izler:
            if iz.no not in kullanilan_iz:
                if not (duruyor and iz.onayli):  # beklerken tespit titrerse iz düşmesin
                    iz.kayip += 1
                iz.kutu = tahminler[iz.no][0]  # görünmese de yolla birlikte ilerlet

        for i, (kutu, guven, tur) in enumerate(tespitler):
            if i in kullanilan_tespit:
                continue
            if any(io_min(kutu, iz.kutu) > 0.5 for iz in gorunen):
                continue  # aynı hasarın ikinci kutusu
            self._sayac += 1
            iz = Iz(self._sayac, kutu, guven, tur, kare_no)
            self.izler.append(iz)
            gorunen.append(iz)

        kalan, self.bitenler = [], []
        for iz in self.izler:
            sinir = self.kayip_siniri if iz.onayli else config.ADAY_KAYIP_KARE_SINIRI
            if iz.kayip <= sinir and merkez(iz.kutu)[1] <= alt_sinir + 12:
                kalan.append(iz)
            elif iz.onayli:
                self.bitenler.append(iz)
        self.izler = kalan
        return gorunen

    def _skor(self, kutu, tahminler, iz):
        ortusme = max(iou(kutu, t) for t in tahminler)
        mesafe = min(merkez_mesafesi(kutu, t) for t in tahminler)
        boyut = max(iz.kutu[2] - iz.kutu[0], iz.kutu[3] - iz.kutu[1])
        kapi = max(12.0, 0.8 * boyut) + min(iz.kayip, 10) * 2.0
        if ortusme < 0.1:
            if mesafe > kapi:
                return None
            oran = (kutu[2] - kutu[0]) / max(1.0, iz.kutu[2] - iz.kutu[0])
            if not 0.45 <= oran <= 2.2:  # örtüşmeyen ve boyutu bambaşka: başka nesne
                return None
        return ortusme * 2.0 + max(0.0, 1.0 - mesafe / kapi) + (0.3 if iz.onayli else 0.0)

    def onaylanmali_mi(self, iz):
        if self.onay_kare <= 1:
            return True
        if iz.isabet >= self.onay_kare:
            return True
        return iz.isabet >= 2 and iz.maks_guven >= self.hizli_onay_guven
