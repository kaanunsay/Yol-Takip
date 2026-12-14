"""GPS alıcısından NMEA okuyup `canli_gps.json` dosyasını günceller.

    python gps_canli.py udp://:10110             # telefondaki GPS uygulaması UDP ile yollar
    python gps_canli.py tcp://192.168.1.5:11123  # telefon/alıcı TCP sunucusu
    python gps_canli.py /dev/tty.usbmodem1101    # USB GPS (Windows: COM3, pyserial gerekir)

Ana sistemle birlikte: python ana_sistem.py --kaynak 0 --gps-canli udp://:10110

Geçerli konum yoksa dosya güncellenmez; dosya bayatlayınca sistem konumsuz devam
eder. UDP dinlerken aynı ağdaki herkes konum yollayabilir: güvendiğiniz ağda
kullanın ya da yalnız bu bilgisayar için udp://127.0.0.1:10110 yazın.
"""

import argparse
import json
import os
import socket
import threading
import time
import urllib.parse

import config

MAKS_HDOP = 5.0       # bundan kötü uydu geometrisinde konum kullanılmaz
MAKS_SATIR = 200      # NMEA cümlesi en çok 82 karakterdir


def _derece(metin, yon):
    """ddmm.mmmm + yön -> ondalık derece."""
    deger = float(metin)
    derece = int(deger // 100)
    sonuc = derece + (deger - derece * 100) / 60.0
    return -sonuc if yon in ("S", "W") else sonuc


def nmea_coz(satir):
    """RMC/GGA cümlesi -> sözlük; bozuk ya da başka cümlede None.

    Alıcının konumu yoksa {"gecerli": False} döner.
    """
    satir = satir.strip()
    if not satir.startswith("$") or "*" not in satir:
        return None
    govde, _, kontrol = satir[1:].partition("*")
    toplam = 0
    for c in govde:
        toplam ^= ord(c)
    try:
        if toplam != int(kontrol[:2], 16):
            return None
        a = govde.split(",")
        tur = a[0][2:]
        if tur == "RMC":
            if a[2] != "A":
                return {"tur": tur, "gecerli": False}
            sonuc = {"tur": tur, "gecerli": True, "enlem": _derece(a[3], a[4]), "boylam": _derece(a[5], a[6])}
            sonuc["hiz_kmh"] = round(float(a[7]) * 1.852, 1) if a[7] else None
        elif tur == "GGA":
            if a[6] in ("", "0"):
                return {"tur": tur, "gecerli": False}
            sonuc = {"tur": tur, "gecerli": True, "enlem": _derece(a[2], a[3]), "boylam": _derece(a[4], a[5])}
            sonuc["hdop"] = float(a[8]) if a[8] else None
        else:
            return None
    except (ValueError, IndexError):
        return None
    if not (-90 <= sonuc["enlem"] <= 90 and -180 <= sonuc["boylam"] <= 180):
        return None
    return sonuc


def _satirlara_bol(parcalar):
    tampon = b""
    for parca in parcalar:
        tampon += parca
        *satirlar, tampon = tampon.split(b"\n")
        for s in satirlar:
            yield s.decode("ascii", "replace")
        if len(tampon) > MAKS_SATIR:
            tampon = b""


class CanliGPS:
    def __init__(self, kaynak, hedef=None, baud=9600, bildir=print):
        self.kaynak = str(kaynak)
        self.hedef = hedef or config.CANLI_GPS_YOLU
        self.baud = int(baud)
        self.bildir = bildir
        self.yazilan = 0
        self.port = None  # UDP dinlerken gerçek port
        self._hiz = self._hdop = None
        self._dur = threading.Event()
        self._is = None

    def satir_isle(self, satir):
        """Geçerli bir konumsa dosyaya yazar ve True döner."""
        v = nmea_coz(satir)
        if v is None:
            return False
        if v["tur"] == "GGA":
            self._hdop = v.get("hdop")
        if not v["gecerli"] or (self._hdop is not None and self._hdop > MAKS_HDOP):
            return False
        if v["tur"] == "RMC":
            self._hiz = v["hiz_kmh"]
        config.atomik_yaz(self.hedef, json.dumps({
            "enlem": round(v["enlem"], 6), "boylam": round(v["boylam"], 6), "hiz_kmh": self._hiz,
        }))
        if not self.yazilan:
            self.bildir("[GPS] Konum alınıyor.")
        self.yazilan += 1
        return True

    # ── kaynaklar: her biri bayt parçaları üretir ───────────────
    def _udp(self, adres):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind((adres.hostname or "0.0.0.0", adres.port))
            s.settimeout(0.5)
            self.port = s.getsockname()[1]
            while not self._dur.is_set():
                try:
                    yield s.recv(4096) + b"\n"
                except socket.timeout:
                    continue

    def _tcp(self, adres):
        with socket.create_connection((adres.hostname, adres.port), timeout=5) as s:
            s.settimeout(0.5)
            while not self._dur.is_set():
                try:
                    parca = s.recv(4096)
                except socket.timeout:
                    continue
                if not parca:
                    raise ConnectionError("GPS bağlantısı kapandı")
                yield parca

    def _seri(self):
        try:
            import serial
        except ImportError:
            serial = None
        if serial is not None:
            with serial.Serial(self.kaynak, self.baud, timeout=0.5) as port:
                while not self._dur.is_set():
                    yield port.read(port.in_waiting or 1)
            return
        if os.name == "nt":
            raise ValueError("Windows'ta seri GPS için: pip install pyserial")

        import select
        import termios
        import tty

        fd = os.open(self.kaynak, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            if os.isatty(fd):
                tty.setraw(fd, termios.TCSANOW)  # varsayılan TCSAFLUSH takılabiliyor
                ayar = termios.tcgetattr(fd)
                ayar[4] = ayar[5] = getattr(termios, f"B{self.baud}")
                termios.tcsetattr(fd, termios.TCSANOW, ayar)
            while not self._dur.is_set():
                if not select.select([fd], [], [], 0.5)[0]:
                    continue
                parca = os.read(fd, 4096)
                if not parca:
                    raise ConnectionError("GPS aygıtı kapandı")
                yield parca
        finally:
            os.close(fd)

    def _parcalar(self):
        adres = urllib.parse.urlparse(self.kaynak)
        if adres.scheme == "udp":
            return self._udp(adres)
        if adres.scheme == "tcp":
            return self._tcp(adres)
        return self._seri()

    def calistir(self):
        """Durdurulana kadar okur; bağlantı koparsa yeniden dener."""
        son_hata = None
        while not self._dur.is_set():
            try:
                for satir in _satirlara_bol(self._parcalar()):
                    self.satir_isle(satir)
                    son_hata = None
            except (OSError, ValueError, AttributeError) as exc:
                if str(exc) != son_hata:
                    son_hata = str(exc)
                    self.bildir(f"[GPS] {self.kaynak}: {exc} (yeniden denenecek)")
            self._dur.wait(2.0)

    def baslat(self):
        adres = urllib.parse.urlparse(self.kaynak)
        if adres.scheme in ("udp", "tcp") and (adres.port is None or (adres.scheme == "tcp" and not adres.hostname)):
            raise ValueError(f"GPS adresi eksik: {self.kaynak} (örnek udp://:10110 ya da tcp://192.168.1.5:11123)")
        self._is = threading.Thread(target=self.calistir, daemon=True)
        self._is.start()
        return self

    def durdur(self):
        self._dur.set()
        if self._is is not None:
            self._is.join(timeout=8)


def main(argv=None):
    p = argparse.ArgumentParser(description="NMEA GPS okuyucu")
    p.add_argument("kaynak", help="udp://:10110, tcp://adres:port, /dev/tty... ya da COM3")
    p.add_argument("--baud", type=int, default=9600)
    a = p.parse_args(argv)
    try:
        gps = CanliGPS(a.kaynak, baud=a.baud).baslat()
    except ValueError as exc:
        raise SystemExit(f"[HATA] {exc}")
    print(f"[GPS] {a.kaynak} okunuyor -> {gps.hedef}  (Ctrl+C ile çıkış)")
    try:
        while True:
            time.sleep(5)
            print(f"[GPS] {gps.yazilan} konum yazıldı")
    except KeyboardInterrupt:
        gps.durdur()


if __name__ == "__main__":
    main()
