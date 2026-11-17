"""
ABB Yol - SQLite Veritabanı Yöneticisi (`veritabani.py`)

Tespit edilen yol hasarlarını `raporlar/abb_yol_hasar.db` SQLite veritabanında
saklar, sorgular ve saha ekiplerinin onarım durumu (`Beklemede`, `Ekibe Atandi`,
`Onarildi`) güncellemelerini yönetir.
"""

import os
import json
import time
import sqlite3
import argparse

import config
from muhendislik_analizi import MuhendislikAnalizcisi


class VeritabaniYoneticisi:
    """SQLite tabanlı kurumsal yol hasar kayıt ve iş emri takip yöneticisi."""

    GECERLI_DURUMLAR = ("Beklemede", "Ekibe Atandi", "Onarildi")

    def __init__(self, db_yolu=None):
        config.klasorleri_hazirla()
        self.db_yolu = db_yolu or config.VERITABANI_YOLU
        os.makedirs(os.path.dirname(os.path.abspath(self.db_yolu)), exist_ok=True)
        self._tablolari_olustur()

    def _baglanti_ac(self):
        conn = sqlite3.connect(self.db_yolu, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _tablolari_olustur(self):
        with self._baglanti_ac() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hasarlar (
                    id INTEGER PRIMARY KEY,
                    tur TEXT NOT NULL,
                    siddet TEXT NOT NULL,
                    guven TEXT NOT NULL,
                    guven_skoru REAL NOT NULL,
                    alan_orani_yuzde REAL NOT NULL,
                    kare_no INTEGER NOT NULL,
                    zaman TEXT NOT NULL,
                    enlem REAL NOT NULL,
                    boylam REAL NOT NULL,
                    konum_aciklama TEXT,
                    kutu_x1 INTEGER,
                    kutu_y1 INTEGER,
                    kutu_x2 INTEGER,
                    kutu_y2 INTEGER,
                    genislik INTEGER,
                    yukseklik INTEGER,
                    kanit_dosyasi TEXT,
                    onarim_durumu TEXT DEFAULT 'Beklemede',
                    ekip_notu TEXT DEFAULT '',
                    guncellenme_zamani TEXT
                )
                """
            )
            conn.commit()

    def sifirla(self):
        """Veritabanındaki tüm hasar kayıtlarını temizler."""
        with self._baglanti_ac() as conn:
            conn.execute("DELETE FROM hasarlar")
            conn.commit()

    def hasar_ekle_veya_guncelle(self, kayit):
        """
        `RaporlamaYoneticisi` tarafından üretilen hasar sözlüğünü veritabanına
        ekler veya aynı ID mevcutsa (onarım durumunu koruyarak) günceller.
        """
        kutu = kayit.get("kutu", [0, 0, 0, 0])
        gps = kayit.get("gps", {})
        simdi = time.strftime("%Y-%m-%d %H:%M:%S")
        hasar_id = int(kayit["id"])

        with self._baglanti_ac() as conn:
            mevcut = conn.execute(
                "SELECT onarim_durumu, ekip_notu FROM hasarlar WHERE id = ?",
                (hasar_id,),
            ).fetchone()

            onarim_durumu = (
                mevcut["onarim_durumu"]
                if mevcut and mevcut["onarim_durumu"]
                else kayit.get("onarim_durumu", "Beklemede")
            )
            ekip_notu = (
                mevcut["ekip_notu"]
                if mevcut and mevcut["ekip_notu"]
                else kayit.get("ekip_notu", "")
            )

            conn.execute(
                """
                INSERT OR REPLACE INTO hasarlar (
                    id, tur, siddet, guven, guven_skoru, alan_orani_yuzde,
                    kare_no, zaman, enlem, boylam, konum_aciklama,
                    kutu_x1, kutu_y1, kutu_x2, kutu_y2, genislik, yukseklik,
                    kanit_dosyasi, onarim_durumu, ekip_notu, guncellenme_zamani
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hasar_id,
                    kayit.get("tur", "Cukur"),
                    kayit.get("siddet", "Kucuk"),
                    kayit.get("guven", "%0"),
                    float(kayit.get("guven_skoru", 0.0)),
                    float(kayit.get("alan_orani_yuzde", 0.0)),
                    int(kayit.get("kare_no", 0)),
                    kayit.get("zaman", simdi),
                    float(gps.get("enlem", 39.92077)),
                    float(gps.get("boylam", 32.85411)),
                    gps.get("konum_aciklama", "Ankara / ABB Saha"),
                    int(kutu[0]),
                    int(kutu[1]),
                    int(kutu[2]),
                    int(kutu[3]),
                    int(kayit.get("genislik", kutu[2] - kutu[0])),
                    int(kayit.get("yukseklik", kutu[3] - kutu[1])),
                    kayit.get("kanit_dosyasi", ""),
                    onarim_durumu,
                    ekip_notu,
                    simdi,
                ),
            )
            conn.commit()

    def durum_guncelle(self, hasar_id, yeni_durum, ekip_notu=None):
        """Belirtilen hasarın saha onarım durumunu ('Beklemede', 'Ekibe Atandi', 'Onarildi') günceller."""
        if yeni_durum not in self.GECERLI_DURUMLAR:
            raise ValueError(f"Geçersiz durum: {yeni_durum}. Geçerli olanlar: {self.GECERLI_DURUMLAR}")

        simdi = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._baglanti_ac() as conn:
            if ekip_notu is not None:
                cur = conn.execute(
                    "UPDATE hasarlar SET onarim_durumu = ?, ekip_notu = ?, guncellenme_zamani = ? WHERE id = ?",
                    (yeni_durum, str(ekip_notu), simdi, int(hasar_id)),
                )
            else:
                cur = conn.execute(
                    "UPDATE hasarlar SET onarim_durumu = ?, guncellenme_zamani = ? WHERE id = ?",
                    (yeni_durum, simdi, int(hasar_id)),
                )
            conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _satir_sozluge(row):
        kutu = [row["kutu_x1"], row["kutu_y1"], row["kutu_x2"], row["kutu_y2"]]
        siddet = row["siddet"]
        muh = MuhendislikAnalizcisi.hasar_maliyeti_hesapla(kutu, siddet)
        return {
            "id": row["id"],
            "tur": row["tur"],
            "siddet": siddet,
            "guven": row["guven"],
            "guven_skoru": row["guven_skoru"],
            "alan_orani_yuzde": row["alan_orani_yuzde"],
            "muhendislik": muh,
            "kare_no": row["kare_no"],
            "zaman": row["zaman"],
            "kutu": kutu,
            "genislik": row["genislik"],
            "yukseklik": row["yukseklik"],
            "gps": {
                "enlem": row["enlem"],
                "boylam": row["boylam"],
                "konum_aciklama": row["konum_aciklama"],
            },
            "kanit_dosyasi": row["kanit_dosyasi"],
            "onarim_durumu": row["onarim_durumu"],
            "ekip_notu": row["ekip_notu"] or "",
            "guncellenme_zamani": row["guncellenme_zamani"] or row["zaman"],
        }

    def tum_hasarlari_getir(self, siddet=None, onarim_durumu=None):
        """Filtre kriterlerine uygun tüm hasarları liste olarak döndürür."""
        sorgu = "SELECT * FROM hasarlar WHERE 1=1"
        parametreler = []

        if siddet:
            sorgu += " AND siddet = ?"
            parametreler.append(siddet)
        if onarim_durumu:
            sorgu += " AND onarim_durumu = ?"
            parametreler.append(onarim_durumu)

        sorgu += " ORDER BY id ASC"
        with self._baglanti_ac() as conn:
            satirlar = conn.execute(sorgu, parametreler).fetchall()
        return [self._satir_sozluge(r) for r in satirlar]

    def json_ile_senkronize_et(self, json_yolu=None):
        """Mevcut `hasar_raporu.json` dosyasındaki kayıtları SQLite veritabanına aktarır."""
        yol = json_yolu or config.ANA_HASAR_RAPORU_JSON
        if not os.path.exists(yol):
            return 0
        try:
            with open(yol, "r", encoding="utf-8") as f:
                kayitlar = json.load(f)
        except (json.JSONDecodeError, OSError):
            return 0

        aktarilan = 0
        if isinstance(kayitlar, list):
            for k in kayitlar:
                self.hasar_ekle_veya_guncelle(k)
                aktarilan += 1
        return aktarilan

    def istatistik_ozeti(self):
        """Veritabanındaki kayıtların şiddet ve onarım durumuna göre özetini döndürür."""
        kayitlar = self.tum_hasarlari_getir()
        siddet_dagilimi = {"Kucuk": 0, "Orta": 0, "Buyuk": 0}
        durum_dagilimi = {"Beklemede": 0, "Ekibe Atandi": 0, "Onarildi": 0}
        toplam_guven = 0.0

        for k in kayitlar:
            s = k.get("siddet", "Kucuk")
            d = k.get("onarim_durumu", "Beklemede")
            siddet_dagilimi[s] = siddet_dagilimi.get(s, 0) + 1
            durum_dagilimi[d] = durum_dagilimi.get(d, 0) + 1
            toplam_guven += float(k.get("guven_skoru", 0.0))

        toplam = len(kayitlar)
        maliyet_ozeti = MuhendislikAnalizcisi.genel_maliyet_ozeti(kayitlar)
        return {
            "veritabani_yolu": self.db_yolu,
            "toplam_kayit": toplam,
            "ortalama_guven": round(toplam_guven / toplam, 4) if toplam > 0 else 0.0,
            "siddet_dagilimi": siddet_dagilimi,
            "durum_dagilimi": durum_dagilimi,
            "maliyet_ozeti": maliyet_ozeti,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol SQLite Veritabanı Yöneticisi")
    parser.add_argument("--senkronize", action="store_true", default=True, help="hasar_raporu.json ile senkronize et")
    parser.add_argument("--durum-guncelle", type=int, default=None, help="Durumu güncellenecek Hasar ID")
    parser.add_argument("--yeni-durum", default="Ekibe Atandi", help="Yeni durum (Beklemede / Ekibe Atandi / Onarildi)")
    parser.add_argument("--not-metni", default=None, help="Saha ekip notu")
    args = parser.parse_args(argv)

    vt = VeritabaniYoneticisi()
    if args.senkronize:
        aktarilan = vt.json_ile_senkronize_et()
        print(f"[VERİTABANI] JSON raporundan {aktarilan} kayıt SQLite veritabanına senkronize edildi.")

    if args.durum_guncelle is not None:
        basarili = vt.durum_guncelle(args.durum_guncelle, args.yeni_durum, args.not_metni)
        print(f"[GÜNCELLEME] Hasar #{args.durum_guncelle} -> '{args.yeni_durum}' (Başarılı: {basarili})")

    ozet = vt.istatistik_ozeti()
    print(f"[ÖZET] Veritabanı : {ozet['veritabani_yolu']}")
    print(f"[ÖZET] Toplam     : {ozet['toplam_kayit']} kayıt (Ort. Güven: {ozet['ortalama_guven']})")
    print(f"[ÖZET] Şiddet     : {ozet['siddet_dagilimi']}")
    print(f"[ÖZET] İş Emri    : {ozet['durum_dagilimi']}")
    return ozet


if __name__ == "__main__":
    main()
