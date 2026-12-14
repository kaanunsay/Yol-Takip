import os
import socket
import threading
import time
import unittest

from gps_canli import CanliGPS, nmea_coz
from telemetri_ve_alarm import TelemetriSaglayici
from testler.ortak import gecici_yol


def cumle(govde):
    toplam = 0
    for c in govde:
        toplam ^= ord(c)
    return f"${govde}*{toplam:02X}\r\n"


RMC = cumle("GPRMC,120000,A,3955.2000,N,03251.0000,E,27.0,90.0,141226,,")
BEKLENEN = (39.92, 32.85)


def bekle(kosul, sn=5.0):
    son = time.monotonic() + sn
    while time.monotonic() < son:
        if kosul():
            return True
        time.sleep(0.02)
    return False


class Cozme(unittest.TestCase):
    def test_rmc_ve_gga(self):
        v = nmea_coz(RMC)
        self.assertEqual((round(v["enlem"], 5), round(v["boylam"], 5), v["hiz_kmh"]), (*BEKLENEN, 50.0))
        g = nmea_coz(cumle("GNGGA,120000,3355.2000,S,07051.0000,W,1,08,0.9,10.0,M,,M,,"))
        self.assertEqual((round(g["enlem"], 2), round(g["boylam"], 2), g["hdop"]), (-33.92, -70.85, 0.9))

    def test_bozuk_ve_konumsuz(self):
        self.assertIsNone(nmea_coz(RMC.replace("3955", "3956")))  # sağlama tutmaz
        for satir in ("", "$GPRMC", "çöp", cumle("GPGSV,1,1,00"), cumle("GPRMC,1,A,x,N,y,E,,,,,")):
            self.assertIsNone(nmea_coz(satir), satir)
        self.assertFalse(nmea_coz(cumle("GPRMC,120000,V,,,,,,,141226,,"))["gecerli"])

    def test_kotu_uydu_geometrisinde_yazmaz(self):
        yol = gecici_yol("zayif.json")
        gps = CanliGPS("udp://:0", hedef=yol, bildir=lambda *_: None)
        self.assertFalse(gps.satir_isle(cumle("GPGGA,1,3955.2,N,03251.0,E,1,03,12.0,10,M,,M,,")))
        self.assertFalse(gps.satir_isle(RMC))
        self.assertFalse(os.path.exists(yol))


class Kaynaklar(unittest.TestCase):
    def oku(self, gps):
        konum = TelemetriSaglayici(canli_dosya=gps.hedef).konum_getir()
        self.assertEqual((konum["enlem"], konum["boylam"], konum["simule"]), (*BEKLENEN, False))

    def test_udp(self):
        gps = CanliGPS("udp://127.0.0.1:0", hedef=gecici_yol("udp.json"), bildir=lambda *_: None).baslat()
        try:
            self.assertTrue(bekle(lambda: gps.port))
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(RMC.strip().encode(), ("127.0.0.1", gps.port))
            self.assertTrue(bekle(lambda: gps.yazilan))
            self.oku(gps)
        finally:
            gps.durdur()

    def test_tcp_parcali(self):
        sunucu = socket.create_server(("127.0.0.1", 0))

        def yolla():
            baglanti, _ = sunucu.accept()
            with baglanti:
                baglanti.sendall(RMC.encode()[:11])
                time.sleep(0.05)
                baglanti.sendall(RMC.encode()[11:])
                time.sleep(0.3)

        threading.Thread(target=yolla, daemon=True).start()
        gps = CanliGPS(f"tcp://127.0.0.1:{sunucu.getsockname()[1]}", hedef=gecici_yol("tcp.json"),
                       bildir=lambda *_: None).baslat()
        try:
            self.assertTrue(bekle(lambda: gps.yazilan))
            self.oku(gps)
        finally:
            gps.durdur()
            sunucu.close()

    @unittest.skipUnless(hasattr(os, "openpty"), "sözde seri port yalnız POSIX'te")
    def test_seri_port(self):
        ana, yan = os.openpty()
        gps = CanliGPS(os.ttyname(yan), hedef=gecici_yol("seri.json"), bildir=lambda *_: None).baslat()
        try:
            self.assertTrue(bekle(lambda: os.write(ana, RMC.encode()) and gps.yazilan))
            self.oku(gps)
        finally:
            gps.durdur()
            os.close(ana)
            os.close(yan)

    def test_eksik_adres(self):
        for kaynak in ("udp://", "tcp://:5"):
            with self.assertRaises(ValueError):
                CanliGPS(kaynak).baslat()


if __name__ == "__main__":
    unittest.main()
