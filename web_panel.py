"""Web kontrol paneli (yalnızca standart kütüphane).

Güvenlik: varsayılan olarak yalnızca bu bilgisayardan erişilir. `--host 0.0.0.0`
ile ağa açılırsa erişim anahtarı zorunludur. Durum değiştiren istekler aynı
kaynaktan ve JSON olmalıdır.
"""

import argparse
import hmac
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

import config
from cbs_aktarim import CBSAktarici
from kesintisiz_servis import CanliYayinTamponu, SistemSaglikIzleyici
from kurumsal_rapor import KurumsalRaporUretici
from raporlama import csv_metni
from veritabani import VeritabaniYoneticisi

PANEL_HTML = os.path.join(config.PROJE_DIZINI, "web", "panel.html")
MAKS_GOVDE = 4096
YEREL_ADRESLER = ("127.0.0.1", "localhost", "::1")


class PanelSunucusu(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, host="127.0.0.1", port=None, db_yolu=None, anahtar=None):
        self.yerel = host in YEREL_ADRESLER
        self.anahtar = anahtar or (None if self.yerel else secrets.token_urlsafe(16))
        self.vt = VeritabaniYoneticisi(db_yolu)
        super().__init__((host, config.WEB_PANEL_PORT if port is None else int(port)), PanelIstegi)

    @property
    def url(self):
        host = "127.0.0.1" if self.server_address[0] in ("0.0.0.0", "") else self.server_address[0]
        ek = f"/?anahtar={self.anahtar}" if self.anahtar else ""
        return f"http://{host}:{self.server_address[1]}{ek}"


class PanelIstegi(BaseHTTPRequestHandler):
    server_version = "YolPanel"

    def log_message(self, *_):
        pass

    # ── yardımcılar ─────────────────────────────────────────────
    def _gonder(self, govde, tur, kod=200, basliklar=()):
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for ad, deger in basliklar:
            self.send_header(ad, deger)
        self.end_headers()
        self.wfile.write(govde)

    def _json(self, veri, kod=200):
        self._gonder(json.dumps(veri, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", kod,
                     [("Cache-Control", "no-store")])

    def _hata(self, kod, mesaj):
        self._json({"basarili": False, "hata": mesaj}, kod)

    def _izinli_mi(self):
        """(izinli, eklenecek çerez başlığı)."""
        if self.server.yerel:
            # DNS yeniden bağlama: yabancı bir alan adı 127.0.0.1'e yönlendirilmiş olmasın.
            ad = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            if ad not in YEREL_ADRESLER:
                return False, None
        if not self.server.anahtar:
            return True, None
        sorgu = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if hmac.compare_digest(sorgu.get("anahtar", [""])[0].encode(), self.server.anahtar.encode()):
            return True, f"anahtar={self.server.anahtar}; HttpOnly; SameSite=Strict; Path=/"
        cerez = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        deger = cerez["anahtar"].value if "anahtar" in cerez else ""
        return hmac.compare_digest(deger.encode(), self.server.anahtar.encode()), None

    # ── GET ─────────────────────────────────────────────────────
    def do_GET(self):
        izinli, cerez = self._izinli_mi()
        if not izinli:
            return self._hata(403, "Erişim anahtarı gerekli")
        yol = urllib.parse.urlparse(self.path).path
        vt = self.server.vt

        if yol in ("/", "/index.html"):
            with open(PANEL_HTML, "rb") as f:
                return self._gonder(f.read(), "text/html; charset=utf-8", basliklar=[("Set-Cookie", cerez)] if cerez else [])
        if yol == "/api/hasarlar":
            kayitlar = vt.tum_hasarlari_getir()
            return self._json({"ozet": vt.istatistik_ozeti(kayitlar), "kayitlar": kayitlar})
        if yol == "/api/saglik":
            return self._json(SistemSaglikIzleyici.son_durumu_oku())
        if yol == "/api/geojson":
            veri = json.dumps(CBSAktarici.geojson_sozlugu_olustur(vt.tum_hasarlari_getir()), ensure_ascii=False, indent=2)
            return self._indir(veri, "application/geo+json", "yol_hasar.geojson")
        if yol == "/api/kml":
            return self._indir(CBSAktarici.kml_metni_olustur(vt.tum_hasarlari_getir()), "application/vnd.google-earth.kml+xml", "yol_hasar.kml")
        if yol == "/api/csv":
            return self._indir(csv_metni(vt.tum_hasarlari_getir()), "text/csv", "yol_hasar.csv")
        if yol == "/kurumsal_rapor":
            dosya = KurumsalRaporUretici(db_yolu=vt.db_yolu).rapor_olustur()
            with open(dosya, "rb") as f:
                return self._gonder(f.read(), "text/html; charset=utf-8")
        if yol.startswith("/kanitlar/"):
            tam = os.path.join(config.KANITLAR_DIZINI, os.path.basename(yol))
            if tam.endswith(".jpg") and os.path.isfile(tam):
                with open(tam, "rb") as f:
                    return self._gonder(f.read(), "image/jpeg")
            return self._hata(404, "Görsel yok")
        if yol == "/video_feed":
            return self._yayin()
        return self._hata(404, "Sayfa yok")

    def _indir(self, metin, tur, ad):
        self._gonder(metin.encode("utf-8"), f"{tur}; charset=utf-8",
                     basliklar=[("Content-Disposition", f'attachment; filename="{ad}"')])

    # ── POST ────────────────────────────────────────────────────
    def do_POST(self):
        izinli, _ = self._izinli_mi()
        if not izinli:
            return self._hata(403, "Erişim anahtarı gerekli")
        if urllib.parse.urlparse(self.path).path != "/api/durum":
            return self._hata(404, "Uç nokta yok")
        kaynak = self.headers.get("Origin")
        if kaynak and urllib.parse.urlparse(kaynak).netloc != self.headers.get("Host"):
            return self._hata(403, "Farklı kaynaktan istek")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self._hata(415, "application/json bekleniyor")
        try:
            uzunluk = int(self.headers.get("Content-Length", 0))
            if not 0 < uzunluk <= MAKS_GOVDE:
                return self._hata(413, "Geçersiz istek boyutu")
            veri = json.loads(self.rfile.read(uzunluk).decode("utf-8"))
            basarili = self.server.vt.durum_guncelle(int(veri["id"]), veri["onarim_durumu"], veri.get("ekip_notu"))
        except (ValueError, KeyError, TypeError):
            return self._hata(400, "Geçersiz istek")
        return self._json({"basarili": basarili}, 200 if basarili else 404)

    # ── canlı görüntü ───────────────────────────────────────────
    def _yayin(self):
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=kare")
        self.end_headers()
        bos = np.full((360, 640, 3), 24, np.uint8)
        cv2.putText(bos, "Canli goruntu yok - tespit calismiyor", (110, 185), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (190, 190, 190), 1, cv2.LINE_AA)
        bos = cv2.imencode(".jpg", bos)[1].tobytes()
        try:
            while True:
                canli = CanliYayinTamponu.son_kareyi_al()
                veri = canli or bos
                self.wfile.write(b"--kare\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(veri) + veri + b"\r\n")
                time.sleep(0.1 if canli else 1.0)
        except OSError:
            pass


def arka_planda_web_panel_baslat(port=None, host="127.0.0.1", tarayici_ac=False):
    sunucu = PanelSunucusu(host, port)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    if tarayici_ac:
        threading.Timer(0.8, webbrowser.open, [sunucu.url]).start()
    return sunucu, sunucu.url


def main(argv=None):
    p = argparse.ArgumentParser(description="Yol hasar web paneli")
    p.add_argument("--port", type=int, default=config.WEB_PANEL_PORT)
    p.add_argument("--host", default="127.0.0.1", help="Ağa açmak için 0.0.0.0 (erişim anahtarı üretilir)")
    p.add_argument("--tarayici-ac", action="store_true")
    a = p.parse_args(argv)
    try:
        sunucu = PanelSunucusu(a.host, a.port)
    except OSError as exc:
        raise SystemExit(f"[HATA] {a.port} portu açılamadı: {exc} (--port ile başka port seçin)")
    print(f"[WEB PANELİ] {sunucu.url}")
    if not sunucu.yerel:
        print("[UYARI] Panel ağa açık. Adresi yalnızca yetkili kişilerle paylaşın; bağlantı şifrelenmez (HTTP).")
    if a.tarayici_ac:
        threading.Timer(0.8, webbrowser.open, [sunucu.url]).start()
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        print("\n[BİLGİ] Kapatıldı.")
    finally:
        sunucu.server_close()


if __name__ == "__main__":
    main()
