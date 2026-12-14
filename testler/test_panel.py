import http.client
import json
import threading
import unittest

from testler.ortak import veriyi_temizle
from kamera_yoneticisi import KameraYoneticisi
from testler.test_kayit import kayit
from veritabani import VeritabaniYoneticisi
from web_panel import PanelSunucusu


class Panel(unittest.TestCase):
    host = "127.0.0.1"
    anahtar = None

    def setUp(self):
        veriyi_temizle()
        self.vt = VeritabaniYoneticisi()
        self.vt.ekle(kayit())
        self.sunucu = PanelSunucusu(self.host, 0, anahtar=self.anahtar)
        self.port = self.sunucu.server_address[1]
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()

    def tearDown(self):
        self.sunucu.shutdown()
        self.sunucu.server_close()

    def istek(self, yontem, yol, govde=None, **basliklar):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(yontem, yol, body=govde, headers={k.replace("_", "-"): v for k, v in basliklar.items()})
        r = c.getresponse()
        veri = r.read()
        c.close()
        return r, veri

    def durum(self, govde=None, **basliklar):
        govde = govde if govde is not None else json.dumps({"id": 1, "onarim_durumu": "Onarildi"})
        basliklar.setdefault("Content_Type", "application/json")
        return self.istek("POST", "/api/durum", govde, **basliklar)[0].status


class YerelPanel(Panel):
    def test_uclar(self):
        for yol in ("/", "/api/hasarlar", "/api/saglik", "/api/geojson", "/api/kml", "/api/csv", "/kurumsal_rapor"):
            self.assertEqual(self.istek("GET", yol)[0].status, 200, yol)
        self.assertEqual(json.loads(self.istek("GET", "/api/hasarlar")[1])["ozet"]["toplam_kayit"], 1)

    def test_durum_guncelleme(self):
        self.assertEqual(self.durum(), 200)
        self.assertEqual(self.vt.getir(1)["onarim_durumu"], "Onarildi")

    def test_csrf_ve_hatali_istekler(self):
        self.assertEqual(self.durum(Content_Type="text/plain"), 415)
        self.assertEqual(self.durum(Origin="http://kotu.example"), 403)
        self.assertEqual(self.durum(Host="kotu.example"), 403)
        self.assertEqual(self.durum("{bozuk"), 400)
        self.assertEqual(self.durum(json.dumps({"id": 99, "onarim_durumu": "Onarildi"})), 404)
        self.assertEqual(self.durum("x" * 5000), 413)
        self.assertEqual(self.vt.getir(1)["onarim_durumu"], "Beklemede")

    def test_dizin_disina_cikilamaz(self):
        for yol in ("/kanitlar/../yol_hasar.db", "/kanitlar/..%2Fyol_hasar.db", "/../config.py", "/config.py"):
            self.assertEqual(self.istek("GET", yol)[0].status, 404, yol)


class CanliAkis(Panel):
    """Panelin MJPEG yayını gerçek bir ağ kamerası gibi okunur."""

    def test_http_akisindan_kare(self):
        kamera = KameraYoneticisi(f"http://127.0.0.1:{self.port}/video_feed", maks_yeniden_deneme=1)
        with kamera as ky:
            self.assertTrue(ky.canli_mi)
            okunan = [ky.kare_oku() for _ in range(2)]
        self.assertTrue(all(ok for ok, _ in okunan))
        self.assertEqual(okunan[0][1].shape, (360, 640, 3))
        self.assertIsNone(ky.video_sn)


class AgaAcikPanel(Panel):
    host = "0.0.0.0"
    anahtar = "deneme-anahtari"

    def test_anahtar_zorunlu(self):
        self.assertEqual(self.istek("GET", "/api/hasarlar")[0].status, 403)
        self.assertEqual(self.istek("GET", "/?anahtar=yanlis")[0].status, 403)
        self.assertEqual(self.durum(), 403)
        yanit, _ = self.istek("GET", "/?anahtar=deneme-anahtari")
        cerez = yanit.getheader("Set-Cookie").split(";")[0]
        self.assertEqual(self.istek("GET", "/api/hasarlar", Cookie=cerez)[0].status, 200)
        self.assertEqual(self.durum(Cookie=cerez), 200)


if __name__ == "__main__":
    unittest.main()
