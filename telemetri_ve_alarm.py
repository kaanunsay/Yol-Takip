"""
ABB Yol - Gelişmiş GPS/Telemetri Sağlayıcı ve Operatör Alarm Sistemi (`telemetri_ve_alarm.py`)

Özellikler:
1. `TelemetriSaglayici`: Harici GPS dosyası/sensörü varsa gerçek koordinatları okur;
   yoksa Ankara Büyükşehir Belediyesi ana arter rotaları (Atatürk Bulvarı,
   Dumlupınar Bulvarı, Mevlana Bulvarı vb.) üzerinde gerçekçi araç konumu,
   anlık hız (km/s) ve bölge adı üretir.
2. `OperatorAlarmSistemi`: 'Buyuk' şiddetli kritik yol hasarları tespit edildiğinde
   araç içi operatör için görsel HUD alarm şeridi, sesli uyarı (opsiyonel) ve
   `raporlar/kritik_alarmlar.log` kaydı oluşturur.
"""

import os
import json
import time
import threading
import argparse
import cv2

import config


class TelemetriSaglayici:
    """Ankara ana arter rotaları ve harici GPS kaynağı destekli telemetri üretici."""

    ANKARA_ARTERLERI = [
        ("Kızılay - Atatürk Bulvarı", 39.920770, 32.854110, 39.932500, 32.855800),
        ("Çankaya - Cinnah Caddesi", 39.901200, 32.862400, 39.914500, 32.859100),
        ("Eskişehir Yolu - Dumlupınar Blv.", 39.907800, 32.785400, 39.912400, 32.811200),
        ("Konya Yolu - Mevlana Bulvarı", 39.895100, 32.819500, 39.915000, 32.828000),
        ("Ulus - Cumhuriyet Caddesi", 39.941200, 32.854300, 39.948900, 32.861500),
    ]

    def __init__(self, harici_gps_dosyasi=None):
        self.harici_gps_dosyasi = harici_gps_dosyasi or os.path.join(
            config.RAPORLAR_DIZINI, "canli_gps.json"
        )

    def konum_getir(self, kare_no=0, ek_bilgi=None):
        """
        Önce `ek_bilgi` sözlüğünü, ardından varsa `canli_gps.json` dosyasını kontrol eder;
        hiçbiri yoksa kare numarasına göre gerçekçi Ankara bulvar koordinatı döndürür.
        """
        if ek_bilgi and "enlem" in ek_bilgi and "boylam" in ek_bilgi:
            return {
                "enlem": round(float(ek_bilgi["enlem"]), 6),
                "boylam": round(float(ek_bilgi["boylam"]), 6),
                "hiz_kmh": round(float(ek_bilgi.get("hiz_kmh", 42.0)), 1),
                "konum_aciklama": ek_bilgi.get("konum_aciklama", "Harici GPS Sensörü"),
            }

        if os.path.exists(self.harici_gps_dosyasi):
            try:
                with open(self.harici_gps_dosyasi, "r", encoding="utf-8") as f:
                    veri = json.load(f)
                if "enlem" in veri and "boylam" in veri:
                    return {
                        "enlem": round(float(veri["enlem"]), 6),
                        "boylam": round(float(veri["boylam"]), 6),
                        "hiz_kmh": round(float(veri.get("hiz_kmh", 45.0)), 1),
                        "konum_aciklama": veri.get("konum_aciklama", "Canlı Araç GPS"),
                    }
            except (json.JSONDecodeError, OSError, ValueError):
                pass

        # Ankara arterleri üzerinde kesintisiz rota interpolasyonu
        segment_uzunlugu = 450
        arter_indeks = (int(kare_no) // segment_uzunlugu) % len(self.ANKARA_ARTERLERI)
        arter_adi, bas_lat, bas_lon, bit_lat, bit_lon = self.ANKARA_ARTERLERI[arter_indeks]
        oran = (int(kare_no) % segment_uzunlugu) / float(segment_uzunlugu)

        enlem = round(bas_lat + (bit_lat - bas_lat) * oran, 6)
        boylam = round(bas_lon + (bit_lon - bas_lon) * oran, 6)
        hiz_kmh = round(38.0 + ((int(kare_no) % 17) * 0.6), 1)

        return {
            "enlem": enlem,
            "boylam": boylam,
            "hiz_kmh": hiz_kmh,
            "konum_aciklama": f"Ankara / {arter_adi}",
        }


class OperatorAlarmSistemi:
    """Kritik ('Buyuk') yol hasarlarında görsel, sesli ve log tabanlı alarm yöneticisi."""

    def __init__(self, sesli_alarm=False, alarm_suresi_kare=25, log_yolu=None):
        config.klasorleri_hazirla()
        self.sesli_alarm = bool(sesli_alarm)
        self.alarm_suresi_kare = int(alarm_suresi_kare)
        self.log_yolu = log_yolu or os.path.join(config.RAPORLAR_DIZINI, "kritik_alarmlar.log")

        self.aktif_alarm_mesaji = None
        self.alarm_bitis_karesi = -1
        self.bildirilen_hasar_idleri = set()
        self.toplam_kritik_alarm = 0

    def _ses_cal_async(self):
        if not self.sesli_alarm:
            return
        try:
            import winsound

            threading.Thread(
                target=lambda: winsound.Beep(1200, 180),
                daemon=True,
            ).start()
        except Exception:
            pass

    def kontrol_et_ve_tetikle(self, hasar_listesi, mevcut_kare_no):
        """
        Yeni veya güncellenen hasarlar içinde 'Buyuk' şiddetli olanları yakalar
        ve daha önce alarm verilmediyse kritik alarm üretir.
        """
        tetiklenenler = []
        for h in hasar_listesi:
            hid = int(h.get("id") or h.get("hasar_id") or 0)
            siddet = h.get("siddet", "Kucuk")
            if siddet == "Buyuk" and hid not in self.bildirilen_hasar_idleri:
                self.bildirilen_hasar_idleri.add(hid)
                self.toplam_kritik_alarm += 1
                guven_str = h.get("guven") or h.get("guven_yuzde") or "%50"
                self.aktif_alarm_mesaji = (
                    f"KRITIK UYARI: BUYUK CUKUR #{hid:02d} TESPIT EDILDI (Guven: {guven_str})"
                )
                self.alarm_bitis_karesi = int(mevcut_kare_no) + self.alarm_suresi_kare

                zaman_str = time.strftime("%Y-%m-%d %H:%M:%S")
                log_satiri = (
                    f"[{zaman_str}] KRITIK ALARM | Hasar #{hid:02d} | Kare: {mevcut_kare_no} | "
                    f"Siddet: Buyuk | Guven: {guven_str}\n"
                )
                try:
                    with open(self.log_yolu, "a", encoding="utf-8") as f:
                        f.write(log_satiri)
                except OSError:
                    pass

                self._ses_cal_async()
                tetiklenenler.append(self.aktif_alarm_mesaji)

        return tetiklenenler

    def alarm_seridi_ciz(self, kare, mevcut_kare_no):
        """Aktif bir kritik alarm varsa ekranın alt kısmına kırmızı uyarı şeridi çizer."""
        if not self.aktif_alarm_mesaji or int(mevcut_kare_no) > self.alarm_bitis_karesi:
            return kare

        cizim = kare.copy()
        h, w = cizim.shape[:2]
        serit_h = 32
        ust_y = h - serit_h

        katman = cizim.copy()
        cv2.rectangle(katman, (0, ust_y), (w, h), (0, 0, 210), -1)
        cv2.addWeighted(katman, 0.85, cizim, 0.15, 0, cizim)

        cv2.putText(
            cizim,
            self.aktif_alarm_mesaji,
            (14, h - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        return cizim


def _test_telemetri_ve_alarm():
    import numpy as np

    ts = TelemetriSaglayici()
    k1 = ts.konum_getir(kare_no=100)
    k2 = ts.konum_getir(kare_no=600)
    assert "Ankara /" in k1["konum_aciklama"] and k1["hiz_kmh"] > 0
    assert k1["konum_aciklama"] != k2["konum_aciklama"], "Arter geçişi çalışmadı!"

    alarm = OperatorAlarmSistemi(sesli_alarm=False, alarm_suresi_kare=10)
    bos_kare = np.zeros((360, 640, 3), dtype=np.uint8)
    tetik = alarm.kontrol_et_ve_tetikle(
        [{"id": 8, "siddet": "Buyuk", "guven": "%59"}], mevcut_kare_no=709
    )
    assert len(tetik) == 1 and alarm.toplam_kritik_alarm == 1
    cizimli = alarm.alarm_seridi_ciz(bos_kare, mevcut_kare_no=712)
    assert cizimli.sum() > 0, "Alarm şeridi kare üzerine çizilmedi!"
    print("[DOĞRULANDI] TelemetriSaglayici ve OperatorAlarmSistemi testleri başarılı.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol Telemetri ve Operatör Alarm Modülü")
    parser.add_argument("--test", action="store_true", default=True, help="Birim testleri çalıştır")
    args = parser.parse_args()
    _test_telemetri_ve_alarm()
