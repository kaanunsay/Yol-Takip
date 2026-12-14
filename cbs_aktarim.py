"""GeoJSON (RFC 7946) ve KML dışa aktarımı."""

import html
import json
import time

import config
from veritabani import gecerli_hasarlar


class CBSAktarici:
    SIDDET_HEX = {"Buyuk": "#ef4444", "Orta": "#f97316", "Kucuk": "#eab308"}

    def __init__(self, geojson_yolu=None, kml_yolu=None):
        self.geojson_yolu = geojson_yolu or config.GEOJSON_RAPOR_YOLU
        self.kml_yolu = kml_yolu or config.KML_RAPOR_YOLU

    @classmethod
    def geojson_sozlugu_olustur(cls, kayitlar):
        features = []
        for k in gecerli_hasarlar(kayitlar):
            gps = k["gps"]
            ozellikler = {
                "id": k["id"], "tur": k["tur"], "siddet": k["siddet"],
                "renk": cls.SIDDET_HEX.get(k["siddet"], "#eab308"), "guven": k["guven"],
                "guven_skoru": k["guven_skoru"], "zaman": k["zaman"], "kaynak": k["kaynak"],
                "kare_no": k["kare_no"], "onarim_durumu": k["onarim_durumu"], "ekip_notu": k["ekip_notu"],
                "kanit_dosyasi": k["kanit_dosyasi"], "gecis_sayisi": k["gecis_sayisi"],
                "onceki_onarim": k["onceki_onarim"],
                "konum_aciklama": gps["konum_aciklama"] if gps else "",
                "konum_simule": bool(gps and gps["simule"]),
                **k["muhendislik"],
            }
            features.append({
                "type": "Feature",
                "id": k["id"],
                # Konumu bilinmeyen kayıt uydurulmaz: RFC 7946 boş geometriye izin verir.
                "geometry": {"type": "Point", "coordinates": [gps["boylam"], gps["enlem"]]} if gps else None,
                "properties": ozellikler,
            })
        return {
            "type": "FeatureCollection",
            "metadata": {
                "kurum": config.KURUM_ADI,
                "uretim_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
                "toplam_hasar": len(features),
                "uyari": "Ölçüler tek kameradan tahmindir.",
            },
            "features": features,
        }

    @staticmethod
    def kml_metni_olustur(kayitlar):
        yerler = []
        for k in gecerli_hasarlar(kayitlar):
            gps = k["gps"]
            if not gps:
                continue
            muh = k["muhendislik"]
            sim = " [SİMÜLE KONUM]" if gps["simule"] else ""
            baslik = html.escape(f"Hasar #{k['id']} - {k['siddet']} ({k['guven']}){sim}")
            aciklama = html.escape(
                f"Bölge: {gps['konum_aciklama']} | Alan: {muh['alan_m2']} m2 | "
                f"Asfalt: {muh['gereken_asfalt_kg']} kg | Maliyet: {muh['tahmini_maliyet_tl']} TL | "
                f"Durum: {k['onarim_durumu']}"
            )
            yerler.append(
                f"    <Placemark><name>{baslik}</name><description>{aciklama}</description>"
                f"<styleUrl>#{k['siddet'].lower()}</styleUrl>"
                f"<Point><coordinates>{gps['boylam']:.6f},{gps['enlem']:.6f},0</coordinates></Point></Placemark>"
            )
        stiller = "".join(
            f'<Style id="{ad}"><IconStyle><color>{renk}</color><scale>{olcek}</scale></IconStyle></Style>'
            for ad, renk, olcek in (("buyuk", "ff4444ef", 1.2), ("orta", "ff1673f9", 1.0), ("kucuk", "ff08b3ea", 0.9))
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">\n  <Document>\n'
            f"    <name>Yol Hasar Haritası</name>\n    {stiller}\n" + "\n".join(yerler) + "\n  </Document>\n</kml>\n"
        )

    def tumunu_disa_aktar(self, kayitlar):
        geojson = self.geojson_sozlugu_olustur(kayitlar)
        config.atomik_yaz(self.geojson_yolu, json.dumps(geojson, ensure_ascii=False, indent=2))
        config.atomik_yaz(self.kml_yolu, self.kml_metni_olustur(kayitlar))
        return {"geojson_yolu": self.geojson_yolu, "kml_yolu": self.kml_yolu, "toplam_kayit": len(kayitlar)}


def main():
    from raporlama import dosya_raporlarini_yaz

    kayitlar = dosya_raporlarini_yaz()
    print(f"{len(kayitlar)} kayıt: {config.GEOJSON_RAPOR_YOLU} ve {config.KML_RAPOR_YOLU}")


if __name__ == "__main__":
    main()
