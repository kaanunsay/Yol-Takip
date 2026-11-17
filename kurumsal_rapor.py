"""
ABB Yol - Kurumsal Saha ve İş Emri Raporu Üretici (`kurumsal_rapor.py`)

SQLite veritabanı (`abb_yol_hasar.db`) ve `hasar_raporu.json` verilerini kullanarak
kanıt fotoğrafları gömülü, harita bağlantılı ve doğrudan PDF olarak yazdırılabilir
kurumsal saha raporu (`raporlar/kurumsal_saha_raporu.html`) üretir.
"""

import os
import time
import base64
import argparse

import config
from veritabani import VeritabaniYoneticisi


class KurumsalRaporUretici:
    """Fotoğraflı ve öncelik sıralı kurumsal HTML/PDF saha raporu üretici."""

    SIDDET_ONCELIK = {"Buyuk": 0, "Orta": 1, "Kucuk": 2}

    def __init__(self, db_yolu=None, cikti_yolu=None):
        config.klasorleri_hazirla()
        self.vt = VeritabaniYoneticisi(db_yolu=db_yolu)
        self.cikti_yolu = cikti_yolu or config.KURUMSAL_RAPOR_HTML

    @staticmethod
    def _resim_base64(goreceli_yol):
        """Kanıt fotoğrafını HTML içine gömmek üzere base64 veri URI'sine dönüştürür."""
        if not goreceli_yol:
            return ""
        tam_yol = (
            goreceli_yol
            if os.path.isabs(goreceli_yol)
            else os.path.join(config.PROJE_DIZINI, goreceli_yol.replace("/", os.sep))
        )
        if not os.path.exists(tam_yol):
            return ""
        try:
            with open(tam_yol, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/jpeg;base64,{encoded}"
        except OSError:
            return ""

    def rapor_olustur(self, once_senkronize_et=True):
        """Kurumsal HTML saha raporunu oluşturur ve dosya yolunu döndürür."""
        if once_senkronize_et:
            self.vt.json_ile_senkronize_et()

        kayitlar = self.vt.tum_hasarlari_getir()
        ozet = self.vt.istatistik_ozeti()

        # Öncelik sırasına göre sırala: Büyük -> Orta -> Küçük, ardından yüksek güven skoru
        sirali_kayitlar = sorted(
            kayitlar,
            key=lambda k: (
                self.SIDDET_ONCELIK.get(k.get("siddet", "Kucuk"), 3),
                -float(k.get("guven_skoru", 0.0)),
                int(k.get("id", 0)),
            ),
        )

        uretim_zamani = time.strftime("%Y-%m-%d %H:%M:%S")
        siddet = ozet["siddet_dagilimi"]
        durum = ozet["durum_dagilimi"]
        maliyet_ozeti = ozet.get("maliyet_ozeti", {})
        toplam_maliyet = maliyet_ozeti.get("toplam_tahmini_maliyet_tl", 0.0)
        toplam_asfalt = maliyet_ozeti.get("toplam_gereken_asfalt_kg", 0.0)
        toplam_alan_m2 = maliyet_ozeti.get("toplam_onaranacak_alan_m2", 0.0)

        satir_html_listesi = []
        for sira, k in enumerate(sirali_kayitlar, start=1):
            img_uri = self._resim_base64(k.get("kanit_dosyasi", ""))
            img_etiket = (
                f'<img src="{img_uri}" class="kanit-img" alt="Hasar #{k["id"]}"/>'
                if img_uri
                else '<div class="kanit-yok">Görsel Yok</div>'
            )
            enlem = k["gps"]["enlem"]
            boylam = k["gps"]["boylam"]
            harita_url = f"https://www.openstreetmap.org/?mlat={enlem}&mlon={boylam}#map=18/{enlem}/{boylam}"
            siddet_str = k.get("siddet", "Kucuk")
            durum_str = k.get("onarim_durumu", "Beklemede")
            durum_css = (
                "durum-onarildi"
                if durum_str == "Onarildi"
                else ("durum-ekip" if durum_str == "Ekibe Atandi" else "durum-beklemede")
            )
            muh = k.get("muhendislik") or {}
            alan_m2 = muh.get("alan_m2", 0.0)
            asfalt_kg = muh.get("gereken_asfalt_kg", 0.0)
            maliyet_tl = muh.get("tahmini_maliyet_tl", 0.0)
            sla_str = muh.get("sla_suresi", "")

            satir_html_listesi.append(
                f"""
                <tr>
                    <td class="merkez"><strong>#{k['id']:02d}</strong><br><small>Öncelik {sira}</small></td>
                    <td class="merkez">{img_etiket}</td>
                    <td class="merkez"><span class="rozet siddet-{siddet_str.lower()}">{siddet_str.upper()}</span><br><small>{sla_str}</small></td>
                    <td class="merkez"><strong>{k['guven']}</strong><br><small>Oran: %{k['alan_orani_yuzde']}</small></td>
                    <td>
                        <strong>{enlem:.6f}, {boylam:.6f}</strong><br>
                        <small>{k['gps'].get('konum_aciklama', '')}</small><br>
                        <a href="{harita_url}" target="_blank" class="harita-link">Haritada Göster &rarr;</a>
                    </td>
                    <td class="merkez">
                        <strong>{alan_m2} m² / {asfalt_kg} kg</strong><br>
                        <small>Tahmini: {maliyet_tl:,.0f} TL</small>
                    </td>
                    <td class="merkez">Kare #{k['kare_no']}<br><small>{k['zaman']}</small></td>
                    <td class="merkez"><span class="durum-rozet {durum_css}">{durum_str}</span></td>
                </tr>
                """
            )

        tablo_icerik = (
            "\n".join(satir_html_listesi)
            if satir_html_listesi
            else '<tr><td colspan="8" class="merkez">Kayıtlı yol hasarı bulunmamaktadır.</td></tr>'
        )

        html_icerik = f"""<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ABB Yol Hasar Tespit ve Saha İş Emri Raporu</title>
    <style>
        :root {{
            --bg: #f4f6f9;
            --card: #ffffff;
            --text: #1e293b;
            --muted: #64748b;
            --primary: #0f172a;
            --accent: #2563eb;
            --buyuk: #dc2626;
            --orta: #ea580c;
            --kucuk: #ca8a04;
        }}
        * {{ box-sizing: border-box; font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; }}
        body {{ margin: 0; padding: 24px; background: var(--bg); color: var(--text); }}
        .konteyner {{ max-width: 1240px; margin: 0 auto; background: var(--card); padding: 32px; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.06); }}
        .ust-baslik {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 3px solid var(--primary); padding-bottom: 18px; margin-bottom: 24px; }}
        .ust-baslik h1 {{ margin: 0; font-size: 24px; color: var(--primary); }}
        .ust-baslik p {{ margin: 4px 0 0; color: var(--muted); font-size: 14px; }}
        .yazdir-btn {{ background: var(--accent); color: #fff; border: none; padding: 10px 18px; border-radius: 6px; font-weight: 600; cursor: pointer; font-size: 14px; }}
        .yazdir-btn:hover {{ opacity: 0.92; }}
        .kartlar {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin-bottom: 28px; }}
        .kart {{ padding: 18px; border-radius: 10px; background: #f8fafc; border-left: 5px solid var(--accent); }}
        .kart.kritik {{ border-left-color: var(--buyuk); background: #fef2f2; }}
        .kart.orta {{ border-left-color: var(--orta); background: #fff7ed; }}
        .kart.tamam {{ border-left-color: #16a34a; background: #f0fdf4; }}
        .kart-etiket {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); font-weight: 700; }}
        .kart-deger {{ font-size: 28px; font-weight: 800; margin-top: 6px; color: var(--primary); }}
        .kart-alt {{ font-size: 12px; color: var(--muted); margin-top: 4px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 14px; }}
        th {{ background: var(--primary); color: #fff; padding: 12px 10px; text-align: left; font-size: 13px; }}
        td {{ padding: 10px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }}
        tr:hover {{ background: #f8fafc; }}
        .merkez {{ text-align: center; }}
        .kanit-img {{ width: 170px; height: 120px; object-fit: cover; border-radius: 6px; border: 1px solid #cbd5e1; }}
        .rozet {{ display: inline-block; padding: 5px 10px; border-radius: 999px; font-weight: 700; font-size: 12px; color: #fff; }}
        .siddet-buyuk {{ background: var(--buyuk); }}
        .siddet-orta {{ background: var(--orta); }}
        .siddet-kucuk {{ background: var(--kucuk); }}
        .durum-rozet {{ display: inline-block; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: 600; }}
        .durum-beklemede {{ background: #fef3c7; color: #92400e; }}
        .durum-ekip {{ background: #dbeafe; color: #1e40af; }}
        .durum-onarildi {{ background: #dcfce7; color: #166534; }}
        .harita-link {{ display: inline-block; margin-top: 4px; color: var(--accent); text-decoration: none; font-weight: 600; font-size: 12px; }}
        .alt-bilgi {{ margin-top: 24px; padding-top: 14px; border-top: 1px solid #e2e8f0; display: flex; justify-content: space-between; color: var(--muted); font-size: 12px; }}
        @media print {{
            body {{ padding: 0; background: #fff; }}
            .konteyner {{ box-shadow: none; padding: 10px; }}
            .yazdir-btn {{ display: none; }}
            tr {{ page-break-inside: avoid; }}
        }}
    </style>
</head>
<body>
    <div class="konteyner">
        <div class="ust-baslik">
            <div>
                <h1>ANKARA BÜYÜKŞEHİR BELEDİYESİ - AKILLI YOL HASAR TESPİT RAPORU</h1>
                <p>Yapay Zeka Destekli Saha Tarama, Önceliklendirme ve Bakım İş Emri Çizelgesi | Üretim: {uretim_zamani}</p>
            </div>
            <button class="yazdir-btn" onclick="window.print()">PDF Olarak Kaydet / Yazdır</button>
        </div>

        <div class="kartlar">
            <div class="kart">
                <div class="kart-etiket">Toplam Tekil Hasar</div>
                <div class="kart-deger">{ozet['toplam_kayit']}</div>
                <div class="kart-alt">Ortalama Güven: %{int(round(ozet['ortalama_guven'] * 100))}</div>
            </div>
            <div class="kart kritik">
                <div class="kart-etiket">Acil Müdahale (Büyük)</div>
                <div class="kart-deger">{siddet.get('Buyuk', 0)}</div>
                <div class="kart-alt">1. Derece Öncelikli Çukurlar</div>
            </div>
            <div class="kart orta">
                <div class="kart-etiket">Planlı Bakım (Orta / Küçük)</div>
                <div class="kart-deger">{siddet.get('Orta', 0)} / {siddet.get('Kucuk', 0)}</div>
                <div class="kart-alt">Orta: {siddet.get('Orta', 0)} | Küçük: {siddet.get('Kucuk', 0)}</div>
            </div>
            <div class="kart">
                <div class="kart-etiket">Tahmini Onarım Bütçesi &amp; Asfalt</div>
                <div class="kart-deger">{toplam_maliyet:,.0f} TL</div>
                <div class="kart-alt">Asfalt: {toplam_asfalt} kg | Alan: {toplam_alan_m2} m²</div>
            </div>
            <div class="kart tamam">
                <div class="kart-etiket">İş Emri Durumu</div>
                <div class="kart-deger">{durum.get('Beklemede', 0)} Bekleyen</div>
                <div class="kart-alt">Atanan: {durum.get('Ekibe Atandi', 0)} | Onarılan: {durum.get('Onarildi', 0)}</div>
            </div>
        </div>

        <h2>Öncelik Sıralı Saha Müdahale, Mühendislik ve Kanıt Listesi</h2>
        <table>
            <thead>
                <tr>
                    <th class="merkez">ID / Öncelik</th>
                    <th class="merkez">Kanıt Fotoğrafı</th>
                    <th class="merkez">Şiddet / SLA</th>
                    <th class="merkez">Güven / Oran</th>
                    <th>GPS Koordinatı ve Bölge</th>
                    <th class="merkez">Alan / Asfalt / Maliyet</th>
                    <th class="merkez">Kare / Zaman</th>
                    <th class="merkez">Onarım Durumu</th>
                </tr>
            </thead>
            <tbody>
                {tablo_icerik}
            </tbody>
        </table>

        <div class="alt-bilgi">
            <span>ABB Yol Bakım ve Altyapı Koordinasyon Sistemi - Otomatik Raporlama Modülü</span>
            <span>Veritabanı: {os.path.basename(self.vt.db_yolu)}</span>
        </div>
    </div>
</body>
</html>
"""
        os.makedirs(os.path.dirname(os.path.abspath(self.cikti_yolu)), exist_ok=True)
        with open(self.cikti_yolu, "w", encoding="utf-8") as f:
            f.write(html_icerik)

        return self.cikti_yolu


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol Kurumsal HTML/PDF Saha Raporu Üretici")
    parser.add_argument("--cikti", default=None, help="Çıktı HTML dosya yolu")
    args = parser.parse_args(argv)

    uretici = KurumsalRaporUretici(cikti_yolu=args.cikti)
    dosya = uretici.rapor_olustur(once_senkronize_et=True)
    boyut_kb = round(os.path.getsize(dosya) / 1024.0, 1)
    print(f"[KURUMSAL RAPOR] Başarıyla oluşturuldu: {dosya} ({boyut_kb} KB)")
    return dosya


if __name__ == "__main__":
    main()
