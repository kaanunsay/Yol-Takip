"""Konum kaynağı (gerçek GPS ya da açıkça istenen simülasyon) ve operatör alarmı.

Kural: konum bilinmiyorsa UYDURULMAZ. Simülasyon yalnızca `--gps-simulasyon`
ile açılır ve ürettiği her kayıt "simüle" olarak işaretlenir.
"""

import bisect
import csv
import datetime as dt
import json
import os
import time
import xml.etree.ElementTree as ET

import cv2

import config


def gps_izi_oku(yol):
    """GPX izi ya da `saniye,enlem,boylam[,hiz_kmh]` CSV -> saniyeye göre sıralı liste."""
    if yol.lower().endswith(".gpx"):
        noktalar, ilk = [], None
        for eleman in ET.parse(yol).getroot().iter():
            if not eleman.tag.endswith("trkpt"):
                continue
            zaman = next((c.text for c in eleman if c.tag.endswith("time")), None)
            if zaman is None:
                raise ValueError("GPX noktalarında <time> yok; video ile eşlenemez.")
            t = dt.datetime.fromisoformat(zaman.strip().replace("Z", "+00:00")).timestamp()
            ilk = t if ilk is None else ilk
            noktalar.append((t - ilk, float(eleman.get("lat")), float(eleman.get("lon")), None))
    else:
        with open(yol, newline="", encoding="utf-8-sig") as f:
            noktalar = [
                (float(s["saniye"]), float(s["enlem"]), float(s["boylam"]),
                 float(s["hiz_kmh"]) if s.get("hiz_kmh") else None)
                for s in csv.DictReader(f)
            ]
    if not noktalar:
        raise ValueError(f"GPS izinde nokta yok: {yol}")
    for _, enlem, boylam, _ in noktalar:
        if not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
            raise ValueError("GPS izinde geçersiz koordinat var.")
    return sorted(noktalar)


class TelemetriSaglayici:
    SIMULASYON_ROTALARI = [
        ("Kızılay - Atatürk Bulvarı", 39.920770, 32.854110, 39.932500, 32.855800),
        ("Çankaya - Cinnah Caddesi", 39.901200, 32.862400, 39.914500, 32.859100),
        ("Eskişehir Yolu - Dumlupınar Blv.", 39.907800, 32.785400, 39.912400, 32.811200),
        ("Konya Yolu - Mevlana Bulvarı", 39.895100, 32.819500, 39.915000, 32.828000),
        ("Ulus - Cumhuriyet Caddesi", 39.941200, 32.854300, 39.948900, 32.861500),
    ]

    def __init__(self, gps_izi=None, simulasyon=False, canli_dosya=None, gecerlilik_sn=5.0, iz_kaymasi_sn=0.0):
        self.iz = gps_izi_oku(gps_izi) if gps_izi else None
        self.simulasyon = bool(simulasyon)
        self.canli_dosya = canli_dosya or config.CANLI_GPS_YOLU
        self.gecerlilik_sn = gecerlilik_sn
        self.iz_kaymasi_sn = iz_kaymasi_sn

    def konum_getir(self, kare_no=0, video_sn=None):
        """Konum sözlüğü ya da None."""
        if self.iz is not None:
            return None if video_sn is None else self._izden(video_sn + self.iz_kaymasi_sn)
        if self.simulasyon:
            return self._simule(kare_no)
        return self._canli()

    def _izden(self, sn):
        zamanlar = [n[0] for n in self.iz]
        if sn < zamanlar[0] - self.gecerlilik_sn or sn > zamanlar[-1] + self.gecerlilik_sn:
            return None
        i = bisect.bisect_left(zamanlar, sn)
        a, b = self.iz[max(0, i - 1)], self.iz[min(len(self.iz) - 1, i)]
        oran = 0.0 if b[0] == a[0] else min(1.0, max(0.0, (sn - a[0]) / (b[0] - a[0])))
        return {
            "enlem": round(a[1] + (b[1] - a[1]) * oran, 6),
            "boylam": round(a[2] + (b[2] - a[2]) * oran, 6),
            "hiz_kmh": a[3], "konum_aciklama": "GPS izi", "simule": False,
        }

    def _canli(self):
        """Harici bir GPS istemcisinin yazdığı dosya; bayatsa kullanılmaz."""
        try:
            if time.time() - os.path.getmtime(self.canli_dosya) > min(self.gecerlilik_sn, config.CANLI_GPS_GECERLILIK_SN):
                return None
            with open(self.canli_dosya, encoding="utf-8") as f:
                v = json.load(f)
            enlem, boylam = float(v["enlem"]), float(v["boylam"])
            if not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
                return None
            return {
                "enlem": round(enlem, 6), "boylam": round(boylam, 6), "hiz_kmh": v.get("hiz_kmh"),
                "konum_aciklama": str(v.get("konum_aciklama", "Araç GPS"))[:120], "simule": False,
            }
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _simule(self, kare_no):
        parca = 450
        ad, e1, b1, e2, b2 = self.SIMULASYON_ROTALARI[(int(kare_no) // parca) % len(self.SIMULASYON_ROTALARI)]
        oran = (int(kare_no) % parca) / float(parca)
        return {
            "enlem": round(e1 + (e2 - e1) * oran, 6),
            "boylam": round(b1 + (b2 - b1) * oran, 6),
            "hiz_kmh": round(38.0 + (int(kare_no) % 17) * 0.6, 1),
            "konum_aciklama": f"SİMÜLASYON / {ad}",
            "simule": True,
        }


class OperatorAlarmSistemi:
    def __init__(self, sesli_alarm=False, alarm_suresi_kare=45, log_yolu=None):
        self.sesli_alarm = bool(sesli_alarm)
        self.alarm_suresi_kare = int(alarm_suresi_kare)
        self.log_yolu = log_yolu or config.ALARM_LOG_YOLU
        self.bildirilen = set()
        self.mesaj = None
        self.bitis = -1
        self.toplam_kritik_alarm = 0

    def yeni_tur(self):
        self.bildirilen.clear()

    def kontrol_et_ve_tetikle(self, tespitler, kare_no):
        """Büyük sınıfa ilk kez giren her hasar için bir alarm."""
        tetiklenen = []
        for t in tespitler:
            if t["siddet"] != "Buyuk" or t["hasar_id"] in self.bildirilen:
                continue
            self.bildirilen.add(t["hasar_id"])
            self.toplam_kritik_alarm += 1
            self.mesaj = f"KRITIK: BUYUK CUKUR #{t['hasar_id']} (guven {t['guven_yuzde']})"
            self.bitis = kare_no + self.alarm_suresi_kare
            tetiklenen.append(self.mesaj)
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.log_yolu)), exist_ok=True)
                with open(self.log_yolu, "a", encoding="utf-8") as f:
                    f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] kare {kare_no} {self.mesaj}\n")
            except OSError:
                pass
            self._ses()
        return tetiklenen

    def _ses(self):
        if not self.sesli_alarm:
            return
        try:
            import winsound

            winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except ImportError:
            print("\a", end="", flush=True)

    def alarm_seridi_ciz(self, kare, kare_no):
        if not self.mesaj or kare_no > self.bitis:
            return kare
        cizim = kare.copy()
        h, w = cizim.shape[:2]
        cv2.rectangle(cizim, (0, h - 30), (w, h), (0, 0, 190), -1)
        cv2.putText(cizim, self.mesaj, (12, h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        return cizim
