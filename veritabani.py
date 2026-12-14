"""SQLite: sistemin tek doğru veri kaynağı.

Kayıtlar çalışmalar arasında korunur; saha ekibinin girdiği onarım durumu ve
notlar hiçbir tespit çalışmasında silinmez. JSON/CSV/GeoJSON/KML/HTML buradan üretilir.
"""

import argparse
import bisect
import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager

import config

HATALI = "Hatali Tespit"  # insan baktı, hasar değil: bütçeye, haritaya ve iş emrine girmez
GECERLI_DURUMLAR = ("Beklemede", "Ekibe Atandi", "Onarildi", HATALI)
MAKS_NOT_UZUNLUGU = 500

_ALANLAR = (
    "tur", "siddet", "guven", "genislik_m", "uzunluk_m", "derinlik_cm", "alan_m2", "asfalt_kg",
    "maliyet_tl", "sla", "kaynak", "kaynak_kimligi", "oturum", "kare_no", "video_sn", "zaman",
    "enlem", "boylam", "konum_aciklama", "konum_simule", "hiz_kmh", "kutu", "kanit_dosyasi",
    "gecis_sayisi", "yol_izi", "onceki_onarim",
)


def gecerli_hasarlar(kayitlar):
    return [k for k in kayitlar if k["onarim_durumu"] != HATALI]


def _simdi():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def mesafe_metre(enlem1, boylam1, enlem2, boylam2):
    r = 6371000.0
    f1, f2 = math.radians(enlem1), math.radians(enlem2)
    a = (math.sin((f2 - f1) / 2) ** 2
         + math.cos(f1) * math.cos(f2) * math.sin(math.radians(boylam2 - boylam1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


class VeritabaniYoneticisi:
    GECERLI_DURUMLAR = GECERLI_DURUMLAR

    def __init__(self, db_yolu=None):
        self.db_yolu = db_yolu or config.VERITABANI_YOLU
        os.makedirs(os.path.dirname(os.path.abspath(self.db_yolu)), exist_ok=True)
        with self._baglanti() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS hasarlar (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tur TEXT NOT NULL, siddet TEXT NOT NULL, guven REAL NOT NULL,
                    genislik_m REAL, uzunluk_m REAL, derinlik_cm REAL, alan_m2 REAL,
                    asfalt_kg REAL, maliyet_tl REAL, sla TEXT,
                    kaynak TEXT, kaynak_kimligi TEXT, oturum TEXT,
                    kare_no INTEGER, video_sn REAL, zaman TEXT,
                    enlem REAL, boylam REAL, konum_aciklama TEXT, konum_simule INTEGER DEFAULT 0, hiz_kmh REAL,
                    kutu TEXT, kanit_dosyasi TEXT, gecis_sayisi INTEGER DEFAULT 1,
                    onarim_durumu TEXT NOT NULL DEFAULT 'Beklemede',
                    ekip_notu TEXT NOT NULL DEFAULT '',
                    guncellenme_zamani TEXT, yol_izi TEXT, onceki_onarim INTEGER)"""
            )
            sutunlar = {s[1] for s in conn.execute("PRAGMA table_info(hasarlar)")}
            for ad, tur in (("yol_izi", "TEXT"), ("onceki_onarim", "INTEGER")):  # eski veritabanları
                if ad not in sutunlar:
                    conn.execute(f"ALTER TABLE hasarlar ADD COLUMN {ad} {tur}")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_kaynak ON hasarlar (kaynak_kimligi, kare_no)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_konum ON hasarlar (enlem, boylam)")

    @contextmanager
    def _baglanti(self):
        """İşlem yapar ve bağlantıyı KAPATIR (7/24 çalışmada dosya tanıtıcısı sızmasın)."""
        conn = sqlite3.connect(self.db_yolu, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ── yazma ───────────────────────────────────────────────────
    def ekle(self, alanlar):
        veri = {a: alanlar.get(a) for a in _ALANLAR}
        veri["kutu"] = json.dumps(veri["kutu"])
        veri["gecis_sayisi"] = veri["gecis_sayisi"] or 1
        veri["konum_simule"] = int(bool(veri["konum_simule"]))
        sutunlar = ", ".join(veri) + ", guncellenme_zamani"
        with self._baglanti() as conn:
            cur = conn.execute(
                f"INSERT INTO hasarlar ({sutunlar}) VALUES ({', '.join('?' * (len(veri) + 1))})",
                (*veri.values(), _simdi()),
            )
            return cur.lastrowid

    def izi_ekle(self, hasar_id, iz):
        """Kaydın video boyunca izlendiği konumlara yenilerini katar."""
        with self._baglanti() as conn:
            r = conn.execute("SELECT yol_izi FROM hasarlar WHERE id = ?", (int(hasar_id),)).fetchone()
            if r is None:
                return
            noktalar = {n[0]: n for n in iz}
            noktalar.update({n[0]: n for n in json.loads(r[0] or "[]")})  # ilk görülen konum esas
            conn.execute("UPDATE hasarlar SET yol_izi = ? WHERE id = ?",
                         (json.dumps([noktalar[k] for k in sorted(noktalar)]), int(hasar_id)))

    def izle_eslesen(self, kaynak_kimligi, iz, haric=(), tolerans=12.0, bosluk=6):
        """Aynı karelerde aynı yerden geçmiş (yani aynı hasara ait) eski kaydın numarası."""
        if not iz:
            return None
        with self._baglanti() as conn:
            satirlar = conn.execute(
                "SELECT id, yol_izi FROM hasarlar WHERE kaynak_kimligi = ? AND yol_izi IS NOT NULL "
                "AND kare_no BETWEEN ? AND ?",
                (kaynak_kimligi, iz[0][0] - 200, iz[-1][0] + 200),
            ).fetchall()
        en_iyi, en_iyi_mesafe = None, tolerans
        for r in satirlar:
            if r["id"] in haric:
                continue
            eski = json.loads(r["yol_izi"])
            kareler = [n[0] for n in eski]
            mesafeler = []
            for kare, x, y in iz:
                i = bisect.bisect_left(kareler, kare)
                once, sonra = eski[max(0, i - 1)], eski[min(i, len(eski) - 1)]
                if min(abs(kare - once[0]), abs(kare - sonra[0])) > bosluk:
                    continue
                oran = 0.0 if sonra[0] == once[0] else min(1.0, max(0.0, (kare - once[0]) / (sonra[0] - once[0])))
                mesafeler.append(math.hypot(once[1] + (sonra[1] - once[1]) * oran - x,
                                            once[2] + (sonra[2] - once[2]) * oran - y))
            if len(mesafeler) >= 2:
                ortanca = sorted(mesafeler)[len(mesafeler) // 2]
                if ortanca <= en_iyi_mesafe:
                    en_iyi, en_iyi_mesafe = r["id"], ortanca
        return en_iyi

    def sil(self, hasar_id):
        """Yalnızca ekibin dokunmadığı kayıt silinir (mükerrer birleştirme için)."""
        with self._baglanti() as conn:
            cur = conn.execute(
                "DELETE FROM hasarlar WHERE id = ? AND onarim_durumu = 'Beklemede' AND ekip_notu = ''",
                (int(hasar_id),),
            )
            return cur.rowcount > 0

    def guncelle(self, hasar_id, alanlar):
        veri = {a: v for a, v in alanlar.items() if a in _ALANLAR}
        if "kutu" in veri:
            veri["kutu"] = json.dumps(veri["kutu"])
        if not veri:
            return False
        atamalar = ", ".join(f"{a} = ?" for a in veri)
        with self._baglanti() as conn:
            cur = conn.execute(
                f"UPDATE hasarlar SET {atamalar}, guncellenme_zamani = ? WHERE id = ?",
                (*veri.values(), _simdi(), int(hasar_id)),
            )
            return cur.rowcount > 0

    def durum_guncelle(self, hasar_id, yeni_durum, ekip_notu=None):
        if yeni_durum not in GECERLI_DURUMLAR:
            raise ValueError(f"Geçersiz durum: {yeni_durum}. Geçerli olanlar: {GECERLI_DURUMLAR}")
        atamalar, degerler = ["onarim_durumu = ?"], [yeni_durum]
        if ekip_notu is not None:
            atamalar.append("ekip_notu = ?")
            degerler.append(str(ekip_notu)[:MAKS_NOT_UZUNLUGU])
        with self._baglanti() as conn:
            cur = conn.execute(
                f"UPDATE hasarlar SET {', '.join(atamalar)}, guncellenme_zamani = ? WHERE id = ?",
                (*degerler, _simdi(), int(hasar_id)),
            )
            return cur.rowcount > 0

    def yedekle_ve_sifirla(self):
        """Yalnızca açıkça istenince (--sifirla). Silmeden önce yedek alır."""
        yedek = f"{self.db_yolu}.yedek_{time.strftime('%Y%m%d_%H%M%S')}"
        with self._baglanti() as conn:  # WAL'daki son yazılar dahil tutarlı kopya
            hedef = sqlite3.connect(yedek)
            try:
                conn.backup(hedef)
            finally:
                hedef.close()
        with self._baglanti() as conn:
            conn.execute("DELETE FROM hasarlar")
        return yedek

    # ── okuma ───────────────────────────────────────────────────
    @staticmethod
    def _sozluk(r):
        kutu = json.loads(r["kutu"]) if r["kutu"] else [0, 0, 0, 0]
        gps = None
        if r["enlem"] is not None and r["boylam"] is not None:
            gps = {
                "enlem": r["enlem"], "boylam": r["boylam"], "hiz_kmh": r["hiz_kmh"],
                "konum_aciklama": r["konum_aciklama"] or "", "simule": bool(r["konum_simule"]),
            }
        return {
            "id": r["id"],
            "tur": r["tur"],
            "siddet": r["siddet"],
            "guven": f"%{int(round(r['guven'] * 100))}",
            "guven_skoru": r["guven"],
            "muhendislik": {
                "tahmini_genislik_cm": round((r["genislik_m"] or 0) * 100, 1),
                "tahmini_uzunluk_cm": round((r["uzunluk_m"] or 0) * 100, 1),
                "tahmini_derinlik_cm": r["derinlik_cm"],
                "alan_m2": r["alan_m2"],
                "gereken_asfalt_kg": r["asfalt_kg"],
                "tahmini_maliyet_tl": r["maliyet_tl"],
                "sla_suresi": r["sla"],
            },
            "kaynak": r["kaynak"],
            "kare_no": r["kare_no"],
            "video_sn": r["video_sn"],
            "zaman": r["zaman"],
            "kutu": kutu,
            "gps": gps,
            "kanit_dosyasi": r["kanit_dosyasi"],
            "gecis_sayisi": r["gecis_sayisi"],
            "onceki_onarim": r["onceki_onarim"],
            "onarim_durumu": r["onarim_durumu"],
            "ekip_notu": r["ekip_notu"],
            "guncellenme_zamani": r["guncellenme_zamani"],
        }

    def getir(self, hasar_id):
        with self._baglanti() as conn:
            r = conn.execute("SELECT * FROM hasarlar WHERE id = ?", (int(hasar_id),)).fetchone()
        return self._sozluk(r) if r else None

    def tum_hasarlari_getir(self, siddet=None, onarim_durumu=None):
        sorgu, p = "SELECT * FROM hasarlar WHERE 1=1", []
        if siddet:
            sorgu += " AND siddet = ?"
            p.append(siddet)
        if onarim_durumu:
            sorgu += " AND onarim_durumu = ?"
            p.append(onarim_durumu)
        with self._baglanti() as conn:
            satirlar = conn.execute(sorgu + " ORDER BY id", p).fetchall()
        return [self._sozluk(r) for r in satirlar]

    def yakinda_bul(self, enlem, boylam, haric=(), metre=None, onarilmis=False):
        """Gerçek GPS'te aynı noktadaki açık (ya da `onarilmis`) kayıt; en yakını."""
        metre = metre or config.COGRAFI_TEKILLESTIRME_METRE
        derece = metre / 111000.0 * 1.5
        with self._baglanti() as conn:
            satirlar = conn.execute(
                "SELECT * FROM hasarlar WHERE konum_simule = 0 "
                f"AND onarim_durumu {'=' if onarilmis else '!='} 'Onarildi' "
                "AND enlem BETWEEN ? AND ? AND boylam BETWEEN ? AND ?",
                (enlem - derece, enlem + derece, boylam - derece * 2, boylam + derece * 2),
            ).fetchall()
        adaylar = [
            (mesafe_metre(enlem, boylam, r["enlem"], r["boylam"]), r)
            for r in satirlar if r["id"] not in haric
        ]
        adaylar = [a for a in adaylar if a[0] <= metre]
        return self._sozluk(min(adaylar, key=lambda a: a[0])[1]) if adaylar else None

    def istatistik_ozeti(self, kayitlar=None):
        from muhendislik_analizi import MuhendislikAnalizcisi

        kayitlar = self.tum_hasarlari_getir() if kayitlar is None else kayitlar
        siddet = {"Kucuk": 0, "Orta": 0, "Buyuk": 0}
        durum = {d: 0 for d in GECERLI_DURUMLAR}
        for k in kayitlar:
            durum[k["onarim_durumu"]] = durum.get(k["onarim_durumu"], 0) + 1
        kayitlar = gecerli_hasarlar(kayitlar)
        for k in kayitlar:
            siddet[k["siddet"]] = siddet.get(k["siddet"], 0) + 1
        n = len(kayitlar)
        return {
            "veritabani_yolu": self.db_yolu,
            "toplam_kayit": n,
            "ortalama_guven": round(sum(k["guven_skoru"] for k in kayitlar) / n, 4) if n else 0.0,
            "siddet_dagilimi": siddet,
            "durum_dagilimi": durum,
            "maliyet_ozeti": MuhendislikAnalizcisi.genel_maliyet_ozeti(kayitlar),
            "tekrar_eden_onarim": sum(1 for k in kayitlar if k["onceki_onarim"] and k["onarim_durumu"] != "Onarildi"),
            "simule_konum_var": any(k["gps"] and k["gps"]["simule"] for k in kayitlar),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Yol hasar veritabanı")
    parser.add_argument("--durum-guncelle", type=int, metavar="ID")
    parser.add_argument("--yeni-durum", default="Ekibe Atandi", choices=GECERLI_DURUMLAR)
    parser.add_argument("--not-metni")
    args = parser.parse_args(argv)
    vt = VeritabaniYoneticisi()
    if args.durum_guncelle is not None:
        ok = vt.durum_guncelle(args.durum_guncelle, args.yeni_durum, args.not_metni)
        print(f"Hasar #{args.durum_guncelle} -> {args.yeni_durum}: {'tamam' if ok else 'kayıt yok'}")
    for anahtar, deger in vt.istatistik_ozeti().items():
        print(f"{anahtar}: {deger}")


if __name__ == "__main__":
    main()
