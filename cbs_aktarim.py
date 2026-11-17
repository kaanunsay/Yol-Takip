"""
ABB Yol - CBS (Coğrafi Bilgi Sistemleri / GIS) GeoJSON ve KML Dışa Aktarım Modülü (`cbs_aktarim.py`)

Tespit edilen yol hasarlarını Ankara Büyükşehir Belediyesi CBS (ArcGIS, QGIS, Netcad,
Google Earth) sistemleriyle doğrudan uyumlu iki standart coğrafi formatta dışa aktarır:
1. `raporlar/hasar_haritasi.geojson`: RFC 7946 uyumlu FeatureCollection GeoJSON.
2. `raporlar/hasar_haritasi.kml`: Google Earth / CBS uyumlu, şiddete göre renkli KML.
"""

import os
import json
import html
import time
import argparse

import config
from muhendislik_analizi import MuhendislikAnalizcisi


class CBSAktarici:
    """Yol hasar kayıtlarını GeoJSON ve KML formatlarına dönüştüren CBS modülü."""

    SIDDET_HEX = {
        "Buyuk": "#ef4444",
        "Orta": "#f97316",
        "Kucuk": "#eab308",
    }

    def __init__(self, geojson_yolu=None, kml_yolu=None):
        config.klasorleri_hazirla()
        self.geojson_yolu = geojson_yolu or config.GEOJSON_RAPOR_YOLU
        self.kml_yolu = kml_yolu or config.KML_RAPOR_YOLU

    @classmethod
    def geojson_sozlugu_olustur(cls, kayitlar):
        """Verilen hasar kayıt listesini RFC 7946 GeoJSON FeatureCollection sözlüğüne dönüştürür."""
        features = []
        for k in kayitlar:
            gps = k.get("gps", {})
            enlem = float(gps.get("enlem", 39.92077))
            boylam = float(gps.get("boylam", 32.85411))
            siddet = k.get("siddet", "Kucuk")
            muh = k.get("muhendislik") or MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
                k.get("kutu", [280, 220, 310, 240]), siddet
            )

            features.append({
                "type": "Feature",
                "id": int(k.get("id", 0)),
                "geometry": {
                    "type": "Point",
                    "coordinates": [boylam, enlem],  # GeoJSON standardı: [longitude, latitude]
                },
                "properties": {
                    "id": int(k.get("id", 0)),
                    "tur": k.get("tur", "Cukur"),
                    "siddet": siddet,
                    "renk": cls.SIDDET_HEX.get(siddet, "#eab308"),
                    "guven": k.get("guven", "%0"),
                    "guven_skoru": float(k.get("guven_skoru", 0.0)),
                    "alan_orani_yuzde": float(k.get("alan_orani_yuzde", 0.0)),
                    "kare_no": int(k.get("kare_no", 0)),
                    "zaman": k.get("zaman", ""),
                    "konum_aciklama": gps.get("konum_aciklama", "Ankara / ABB Saha"),
                    "hiz_kmh": float(gps.get("hiz_kmh", 40.0)),
                    "onarim_durumu": k.get("onarim_durumu", "Beklemede"),
                    "ekip_notu": k.get("ekip_notu", ""),
                    "kanit_dosyasi": k.get("kanit_dosyasi", ""),
                    "alan_m2": muh.get("alan_m2", 0.0),
                    "gereken_asfalt_kg": muh.get("gereken_asfalt_kg", 0.0),
                    "tahmini_maliyet_tl": muh.get("tahmini_maliyet_tl", 0.0),
                    "sla_suresi": muh.get("sla_suresi", ""),
                },
            })

        maliyet_ozet = MuhendislikAnalizcisi.genel_maliyet_ozeti(kayitlar)
        return {
            "type": "FeatureCollection",
            "metadata": {
                "kurum": "Ankara Buyuksehir Belediyesi - Akilli Yol Hasar Tespit ve CBS Sistemi",
                "uretim_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
                "toplam_hasar": len(features),
                "maliyet_ozeti": maliyet_ozet,
            },
            "features": features,
        }

    @classmethod
    def kml_metni_olustur(cls, kayitlar):
        """Verilen hasar kayıtlarını Google Earth / CBS uyumlu KML XML metnine dönüştürür."""
        yer_isaretleri = []
        for k in kayitlar:
            gps = k.get("gps", {})
            enlem = float(gps.get("enlem", 39.92077))
            boylam = float(gps.get("boylam", 32.85411))
            siddet = k.get("siddet", "Kucuk")
            muh = k.get("muhendislik") or MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
                k.get("kutu", [280, 220, 310, 240]), siddet
            )

            baslik = html.escape(f"Hasar #{k.get('id', 0):02d} - {siddet} ({k.get('guven', '')})")
            aciklama = html.escape(
                f"Bolge: {gps.get('konum_aciklama', '')} | "
                f"Siddet: {siddet} | Guven: {k.get('guven', '')} | "
                f"Alan: {muh.get('alan_m2', 0)} m2 | Asfalt: {muh.get('gereken_asfalt_kg', 0)} kg | "
                f"Maliyet: {muh.get('tahmini_maliyet_tl', 0)} TL | "
                f"Durum: {k.get('onarim_durumu', 'Beklemede')}"
            )
            stil_id = f"stil_{siddet.lower()}"

            yer_isaretleri.append(
                f"""    <Placemark>
      <name>{baslik}</name>
      <description>{aciklama}</description>
      <styleUrl>#{stil_id}</styleUrl>
      <Point>
        <coordinates>{boylam:.6f},{enlem:.6f},0</coordinates>
      </Point>
    </Placemark>"""
            )

        placemarks_str = "\n".join(yer_isaretleri)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>ABB Akilli Yol Hasar Tespit Haritasi</name>
    <Style id="stil_buyuk">
      <IconStyle><color>ff4444ef</color><scale>1.2</scale></IconStyle>
    </Style>
    <Style id="stil_orta">
      <IconStyle><color>ff1673f9</color><scale>1.0</scale></IconStyle>
    </Style>
    <Style id="stil_kucuk">
      <IconStyle><color>ff08b3ea</color><scale>0.9</scale></IconStyle>
    </Style>
{placemarks_str}
  </Document>
</kml>
"""

    def tumunu_disa_aktar(self, kayitlar=None):
        """Kayıtları hem GeoJSON hem KML dosyalarına kaydeder ve dosya yollarını döndürür."""
        if kayitlar is None:
            if os.path.exists(config.ANA_HASAR_RAPORU_JSON):
                try:
                    with open(config.ANA_HASAR_RAPORU_JSON, "r", encoding="utf-8") as f:
                        kayitlar = json.load(f)
                except (json.JSONDecodeError, OSError):
                    kayitlar = []
            else:
                kayitlar = []

        geojson_veri = self.geojson_sozlugu_olustur(kayitlar)
        os.makedirs(os.path.dirname(os.path.abspath(self.geojson_yolu)), exist_ok=True)
        with open(self.geojson_yolu, "w", encoding="utf-8") as fg:
            json.dump(geojson_veri, fg, ensure_ascii=False, indent=2)

        kml_metin = self.kml_metni_olustur(kayitlar)
        with open(self.kml_yolu, "w", encoding="utf-8") as fk:
            fk.write(kml_metin)

        return {
            "geojson_yolu": self.geojson_yolu,
            "kml_yolu": self.kml_yolu,
            "toplam_kayit": len(kayitlar),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol CBS (GeoJSON & KML) Dışa Aktarım Aracı")
    parser.parse_args(argv)

    aktarici = CBSAktarici()
    sonuc = aktarici.tumunu_disa_aktar()
    print(f"[CBS AKTARIM] GeoJSON : {sonuc['geojson_yolu']} ({sonuc['toplam_kayit']} kayıt)")
    print(f"[CBS AKTARIM] KML     : {sonuc['kml_yolu']}")
    return sonuc


if __name__ == "__main__":
    main()
