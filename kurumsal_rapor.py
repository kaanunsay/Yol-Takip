"""Kanıt fotoğrafları gömülü, yazdırılabilir (PDF) saha raporu."""

import argparse
import base64
import html
import os
import time

import config
from veritabani import VeritabaniYoneticisi, gecerli_hasarlar

_ONCELIK = {"Buyuk": 0, "Orta": 1, "Kucuk": 2}
_AD = {"Buyuk": "BÜYÜK", "Orta": "ORTA", "Kucuk": "KÜÇÜK", "Beklemede": "Beklemede",
       "Ekibe Atandi": "Ekibe atandı", "Onarildi": "Onarıldı", "Hatali Tespit": "Hatalı tespit"}


class KurumsalRaporUretici:
    def __init__(self, db_yolu=None, cikti_yolu=None):
        self.vt = VeritabaniYoneticisi(db_yolu=db_yolu)
        self.cikti_yolu = cikti_yolu or config.KURUMSAL_RAPOR_HTML

    @staticmethod
    def _resim(goreceli):
        if not goreceli:
            return ""
        yol = os.path.join(config.KANITLAR_DIZINI, os.path.basename(goreceli))
        try:
            with open(yol, "rb") as f:
                return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode("ascii")
        except OSError:
            return ""

    def _satir(self, sira, k):
        e = html.escape
        muh, gps = k["muhendislik"], k["gps"]
        uri = self._resim(k["kanit_dosyasi"])
        resim = f'<img src="{uri}" alt="Hasar {k["id"]}">' if uri else "<i>Görsel yok</i>"
        if gps:
            url = f"https://www.openstreetmap.org/?mlat={gps['enlem']}&mlon={gps['boylam']}#map=18/{gps['enlem']}/{gps['boylam']}"
            konum = f"<b>{gps['enlem']:.6f}, {gps['boylam']:.6f}</b><br><small>{e(gps['konum_aciklama'])}</small>"
            konum += "<br><small class='sim'>SİMÜLE KONUM</small>" if gps["simule"] else f"<br><a href='{url}'>Haritada göster</a>"
        else:
            konum = f"<i>Konum yok</i><br><small>{e(str(k['kaynak']))}, kare {k['kare_no']}</small>"
        not_metni = f"<br><small>{e(k['ekip_notu'])}</small>" if k["ekip_notu"] else ""
        if k["onceki_onarim"]:
            not_metni += f"<br><small class='sim'>Onarılan #{k['onceki_onarim']} noktasında yeniden hasar; kontrol edin</small>"
        return (
            f"<tr><td><b>#{k['id']}</b><br><small>Öncelik {sira}</small></td><td>{resim}</td>"
            f"<td><span class='rozet {e(k['siddet'])}'>{_AD.get(k['siddet'], '')}</span><br><small>{e(muh['sla_suresi'] or '')}</small></td>"
            f"<td>{muh['tahmini_genislik_cm']:.0f} × {muh['tahmini_uzunluk_cm']:.0f} cm<br><small>güven {e(k['guven'])}</small></td>"
            f"<td>{config.sayi(muh['alan_m2'], 2)} m² / {config.sayi(muh['gereken_asfalt_kg'], 1)} kg<br><small>~{config.sayi(muh['tahmini_maliyet_tl'])} TL</small></td>"
            f"<td>{konum}</td><td><small>{e(k['zaman'] or '')}</small></td>"
            f"<td>{_AD.get(k['onarim_durumu'], '')}{not_metni}</td></tr>"
        )

    def rapor_olustur(self):
        tumu = self.vt.tum_hasarlari_getir()
        ozet = self.vt.istatistik_ozeti(tumu)
        kayitlar = gecerli_hasarlar(tumu)
        sirali = sorted(kayitlar, key=lambda k: (k["onarim_durumu"] == "Onarildi", not k["onceki_onarim"], _ONCELIK.get(k["siddet"], 3), -k["guven_skoru"], k["id"]))
        satirlar = "\n".join(self._satir(i, k) for i, k in enumerate(sirali, 1)) or "<tr><td colspan='8'>Kayıt yok.</td></tr>"
        s, d, m = ozet["siddet_dagilimi"], ozet["durum_dagilimi"], ozet["maliyet_ozeti"]
        uyari = ("<p class='uyari'><b>Dikkat:</b> Bu rapordaki bazı konumlar SİMÜLASYONDUR; sahaya ekip göndermek için kullanmayın.</p>"
                 if ozet["simule_konum_var"] else "")
        kartlar = "".join(f"<div class='kart'><span>{a}</span><b>{v}</b></div>" for a, v in (
            ("Toplam hasar", ozet["toplam_kayit"]), ("Büyük / Orta / Küçük", f"{s['Buyuk']} / {s['Orta']} / {s['Kucuk']}"),
            ("Tahmini bütçe", f"{config.sayi(m['toplam_tahmini_maliyet_tl'])} TL"), ("Asfalt", f"{config.sayi(m['toplam_gereken_asfalt_kg'], 1)} kg"),
            ("Bekleyen / Atanan / Onarılan", f"{d['Beklemede']} / {d['Ekibe Atandi']} / {d['Onarildi']}")))
        kurum = html.escape(config.KURUM_ADI)
        config.atomik_yaz(self.cikti_yolu, f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yol Hasar Saha Raporu</title>
<style>
body{{font:14px system-ui,'Segoe UI',sans-serif;color:#1e293b;margin:24px auto;max-width:1240px;padding:0 16px}}
h1{{font-size:21px;border-bottom:3px solid #0f172a;padding-bottom:10px}}
.kartlar{{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}} .kart{{background:#f1f5f9;border-left:4px solid #2563eb;border-radius:8px;padding:10px 16px}}
.kart span{{display:block;color:#64748b;font-size:12px}} .kart b{{font-size:22px}}
table{{width:100%;border-collapse:collapse}} th{{background:#0f172a;color:#fff;text-align:left;padding:8px}} td{{padding:8px;border-bottom:1px solid #e2e8f0;vertical-align:middle}}
img{{width:200px;border-radius:6px}} .rozet{{padding:4px 10px;border-radius:99px;color:#fff;font-weight:700;font-size:12px}}
.Buyuk{{background:#b91c1c}} .Orta{{background:#c2410c}} .Kucuk{{background:#854d0e}}
.uyari{{background:#fef2f2;border:2px solid #dc2626;border-radius:8px;padding:10px 14px}} .sim{{color:#b91c1c;font-weight:700}}
button{{padding:8px 16px;font-weight:600;cursor:pointer}}
@media print{{button{{display:none}} tr{{break-inside:avoid}} body{{margin:0}}}}
</style></head><body>
<h1>{kurum} – Yol Hasar Saha İş Emri Raporu</h1>
<p>Üretim: {time.strftime('%Y-%m-%d %H:%M')} · Ölçü, asfalt ve maliyet değerleri tek kameradan yapılan tahminlerdir; derinlik ölçülmez.
<button onclick="window.print()">PDF olarak kaydet / yazdır</button></p>
{uyari}<div class="kartlar">{kartlar}</div>
<table><thead><tr><th>Kayıt</th><th>Kanıt</th><th>Şiddet / süre</th><th>Boyut</th><th>Onarım</th><th>Konum</th><th>Tespit</th><th>Durum</th></tr></thead>
<tbody>
{satirlar}
</tbody></table></body></html>
""")
        return self.cikti_yolu


def main(argv=None):
    parser = argparse.ArgumentParser(description="Yazdırılabilir saha raporu üretir")
    parser.add_argument("--cikti")
    args = parser.parse_args(argv)
    print(KurumsalRaporUretici(cikti_yolu=args.cikti).rapor_olustur())


if __name__ == "__main__":
    main()
