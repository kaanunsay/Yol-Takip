"""Kanıt fotoğrafı, veritabanı kaydı ve dosya raporları."""

import csv
import io
import json
import os
import time

import cv2

import config
from cbs_aktarim import CBSAktarici
from geometri import aktif_yatay_sinirlar
from tespit_motoru import SIDDET_RENKLERI
from veritabani import VeritabaniYoneticisi, mesafe_metre

CSV_ALANLARI = [
    "id", "tur", "siddet", "guven", "genislik_cm", "uzunluk_cm", "alan_m2", "gereken_asfalt_kg",
    "tahmini_maliyet_tl", "sla_suresi", "onarim_durumu", "ekip_notu", "zaman", "kaynak", "kare_no",
    "enlem", "boylam", "konum_aciklama", "konum_simule", "gecis_sayisi", "kanit_dosyasi", "onceki_onarim",
]


def _hucre(deger):
    """Excel'de formül olarak çalışmasın."""
    metin = "" if deger is None else str(deger)
    return "'" + metin if metin[:1] in ("=", "+", "-", "@", "\t", "\r") and not _sayi(metin) else metin


def _sayi(metin):
    try:
        float(metin)
        return True
    except ValueError:
        return False


def csv_metni(kayitlar):
    """Excel Türkçe karakterleri doğru açsın diye BOM'lu UTF-8."""
    tampon = io.StringIO()
    yazici = csv.DictWriter(tampon, fieldnames=CSV_ALANLARI)
    yazici.writeheader()
    for k in kayitlar:
        muh, gps = k["muhendislik"], k["gps"] or {}
        satir = {
            "id": k["id"], "tur": k["tur"], "siddet": k["siddet"], "guven": k["guven"],
            "genislik_cm": muh["tahmini_genislik_cm"], "uzunluk_cm": muh["tahmini_uzunluk_cm"],
            "alan_m2": muh["alan_m2"], "gereken_asfalt_kg": muh["gereken_asfalt_kg"],
            "tahmini_maliyet_tl": muh["tahmini_maliyet_tl"], "sla_suresi": muh["sla_suresi"],
            "onarim_durumu": k["onarim_durumu"], "ekip_notu": k["ekip_notu"], "zaman": k["zaman"],
            "kaynak": k["kaynak"], "kare_no": k["kare_no"], "enlem": gps.get("enlem"),
            "boylam": gps.get("boylam"), "konum_aciklama": gps.get("konum_aciklama"),
            "konum_simule": "evet" if gps.get("simule") else "", "gecis_sayisi": k["gecis_sayisi"],
            "kanit_dosyasi": k["kanit_dosyasi"], "onceki_onarim": k["onceki_onarim"],
        }
        yazici.writerow({a: _hucre(v) for a, v in satir.items()})
    return "﻿" + tampon.getvalue()


def dosya_raporlarini_yaz(vt=None):
    """Veritabanındaki güncel durumdan JSON, CSV, GeoJSON ve KML üretir."""
    kayitlar = (vt or VeritabaniYoneticisi()).tum_hasarlari_getir()
    config.atomik_yaz(config.JSON_RAPOR_YOLU, json.dumps(kayitlar, ensure_ascii=False, indent=2))
    config.atomik_yaz(config.CSV_RAPOR_YOLU, csv_metni(kayitlar))
    CBSAktarici().tumunu_disa_aktar(kayitlar)
    return kayitlar


def ham_kare_yolu(hasar_id):
    return os.path.join(config.KARELER_DIZINI, f"hasar_{int(hasar_id):06d}.jpg")


class RaporlamaYoneticisi:
    def __init__(self, veritabani=None, telemetri=None, kaynak="", kaynak_kimligi="", kanit_dizini=None):
        config.klasorleri_hazirla()
        self.veritabani = veritabani or VeritabaniYoneticisi()
        self.telemetri = telemetri
        self.kaynak = kaynak
        self.kaynak_kimligi = kaynak_kimligi or kaynak
        self.kanit_dizini = kanit_dizini or config.KANITLAR_DIZINI
        os.makedirs(self.kanit_dizini, exist_ok=True)
        self.oturum = time.strftime("%Y%m%d_%H%M%S")
        self._eslesme = {}      # motor hasar_id -> veritabanı id
        self._acilanlar = set()  # bu çalışmada eklenen kayıtlar
        self._tekrar_acilan = set()  # bu turda "yeniden bozuldu" denen onarılmış kayıtlar
        self._kanit_kalite = {}  # veritabanı id -> bu oturumdaki en iyi fotoğraf kalitesi
        self.video_dosyasi = False
        self.yeni_sayisi = 0
        self.tekrar_sayisi = 0

    def yeni_tur(self):
        """Video başa sardığında motor kimlikleri sıfırlanır."""
        self._eslesme.clear()
        self._acilanlar.clear()
        self._tekrar_acilan.clear()

    def iz_bitti(self, motor_id, iz):
        """İz kapanınca yolunu saklar; video ise eski bir kaydın kopyası mı diye bakar.

        Farklı ayarla yeniden işlemede hasar başka bir karede onaylanabilir;
        onay anındaki eşleşme kaçırsa bile ortak karelerdeki konum yakalar.
        """
        hasar_id = self._eslesme.get(motor_id)
        if hasar_id is None:
            return
        if hasar_id in self._acilanlar and self.video_dosyasi:
            eski = self.veritabani.izle_eslesen(self.kaynak_kimligi, iz, haric=self._acilanlar)
            if eski is not None:
                kayit = self.veritabani.getir(hasar_id)
                if self.veritabani.sil(hasar_id):
                    if kayit and kayit["kanit_dosyasi"]:
                        try:
                            os.remove(os.path.join(self.kanit_dizini, os.path.basename(kayit["kanit_dosyasi"])))
                        except OSError:
                            pass
                    for yol in (ham_kare_yolu(hasar_id), ham_kare_yolu(hasar_id)[:-4] + ".json"):
                        if os.path.exists(yol):
                            os.remove(yol)
                    self._acilanlar.discard(hasar_id)
                    self._kanit_kalite.pop(hasar_id, None)
                    self._eslesme[motor_id] = hasar_id = eski
                    self.yeni_sayisi -= 1
                    self.tekrar_sayisi += 1
        self.veritabani.izi_ekle(hasar_id, iz)

    def isle(self, kare, tespitler, video_sn=None):
        """Bir karenin yeni/iyileşen tespitlerini kaydeder. Yeni açılan kayıtları döndürür."""
        self.video_dosyasi = video_sn is not None
        yeni_kayitlar, yeni_tespitler = [], []
        for t in tespitler:
            if t["yeni_mi"]:
                kayit, yeni = self._yeni(kare, t, video_sn)
                if yeni:
                    yeni_kayitlar.append(kayit)
                    yeni_tespitler.append((kayit["id"], t))
            elif t["guncellendi_mi"] and t["hasar_id"] in self._eslesme:
                self._guncelle(kare, t, self._eslesme[t["hasar_id"]])
        # Kimlik eşlemesi ancak bütün yeni kayıtlar açıldıktan sonra tamamdır.
        if config.HAM_KARE_SAKLA:
            for hasar_id, t in yeni_tespitler:
                self._ham_kare_kaydet(kare, t, hasar_id)
        return yeni_kayitlar

    def _ham_kare_kaydet(self, kare, t, hasar_id):
        ok, jpg = cv2.imencode(".jpg", kare, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        if not ok:
            raise IOError("Kare kodlanamadı")
        yol = ham_kare_yolu(hasar_id)
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        config.atomik_yaz(yol, jpg.tobytes())
        kutular = [[self._eslesme.get(m) if m is not None else None, kutu] for m, kutu in t["kare_kutulari"]]
        config.atomik_yaz(yol[:-4] + ".json", json.dumps(kutular))

    def _yeni(self, kare, t, video_sn):
        konum = self.telemetri.konum_getir(kare_no=t["kare_no"], video_sn=video_sn) if self.telemetri else None
        haric = set(self._eslesme.values())
        # Önce "bu video daha önce işlendi mi" (geçiş sayılmaz), sonra "bu noktada kayıt var mı".
        mevcut = None
        if video_sn is not None:
            eski = self.veritabani.izle_eslesen(self.kaynak_kimligi, t["yol_izi"], haric=self._acilanlar)
            mevcut = self.veritabani.getir(eski) if eski is not None else None
        onarilan = None
        if mevcut is None and konum and not konum["simule"]:
            mevcut, onarilan = self._konumdan_bul(konum, haric)
            if mevcut is not None:
                self.veritabani.guncelle(mevcut["id"], {"gecis_sayisi": mevcut["gecis_sayisi"] + 1})

        if mevcut is not None:
            self._eslesme[t["hasar_id"]] = mevcut["id"]
            self.tekrar_sayisi += 1
            return mevcut, False

        konum = konum or {}
        muh = t["muhendislik"]
        hasar_id = self.veritabani.ekle({
            **self._olcu_alanlari(t),
            "tur": t["tur"], "kaynak": self.kaynak, "kaynak_kimligi": self.kaynak_kimligi,
            "oturum": self.oturum, "video_sn": video_sn, "zaman": t["zaman"],
            "enlem": konum.get("enlem"), "boylam": konum.get("boylam"),
            "konum_aciklama": konum.get("konum_aciklama"), "konum_simule": konum.get("simule"),
            "hiz_kmh": konum.get("hiz_kmh"), "sla": muh["sla_suresi"],
            "yol_izi": json.dumps(t["yol_izi"]),
            "onceki_onarim": onarilan["id"] if onarilan else None,
        })
        self._eslesme[t["hasar_id"]] = hasar_id
        self._acilanlar.add(hasar_id)
        if onarilan:
            self._tekrar_acilan.add(onarilan["id"])
        self.yeni_sayisi += 1
        self.veritabani.guncelle(hasar_id, {"kanit_dosyasi": self.kanit_fotografi_kaydet(kare, t, hasar_id)})
        self._kanit_kalite[hasar_id] = self._kalite(t)
        return self.veritabani.getir(hasar_id), True

    def _konumdan_bul(self, konum, haric):
        """(aynı açık kayıt, None) ya da (None, yeniden bozulan onarılmış kayıt)."""
        enlem, boylam = konum["enlem"], konum["boylam"]
        acik = self.veritabani.yakinda_bul(enlem, boylam, haric=haric)
        # Bir onarım bir turda bir kez işaretlenir: sık çukurlu yolda uyarı yağmasın.
        onarilan = self.veritabani.yakinda_bul(
            enlem, boylam, haric=haric | self._tekrar_acilan, metre=config.ONARIM_KONTROL_METRE, onarilmis=True)
        if onarilan is None:
            return acik, None

        def uzaklik(k):
            return mesafe_metre(enlem, boylam, k["gps"]["enlem"], k["gps"]["boylam"])

        # Onarım sonrası açılmış takip kaydı varsa yine ona say; yoksa yakın olan kazanır.
        if acik is not None and (acik["onceki_onarim"] or uzaklik(acik) <= uzaklik(onarilan)):
            return acik, None
        return None, onarilan

    @staticmethod
    def _olcu_alanlari(t):
        muh = t["muhendislik"]
        return {
            "siddet": t["siddet"], "guven": t["guven"], "genislik_m": t["genislik_m"],
            "uzunluk_m": t["uzunluk_m"], "derinlik_cm": muh["tahmini_derinlik_cm"],
            "alan_m2": muh["alan_m2"], "asfalt_kg": muh["gereken_asfalt_kg"],
            "maliyet_tl": muh["tahmini_maliyet_tl"], "sla": muh["sla_suresi"],
            "kare_no": t["kare_no"], "kutu": t["kutu"],
        }

    @staticmethod
    def _kalite(t):
        return t["anlik_guven"] * (t["genislik"] * t["yukseklik"]) ** 0.5

    def _guncelle(self, kare, t, hasar_id):
        if hasar_id not in self._kanit_kalite:
            return  # önceki çalışmadan gelen kayıt: saha ekibinin gördüğü fotoğraf değişmesin
        alanlar = self._olcu_alanlari(t)
        # İlk onay anındaki kare ve kutu kaydın kimliğidir: aynı video yeniden
        # işlendiğinde eşleşme bunlarla yapılır, o yüzden sonradan değiştirilmez.
        del alanlar["kare_no"], alanlar["kutu"]
        if self._kalite(t) > self._kanit_kalite[hasar_id]:
            self._kanit_kalite[hasar_id] = self._kalite(t)
            alanlar["kanit_dosyasi"] = self.kanit_fotografi_kaydet(kare, t, hasar_id)
        self.veritabani.guncelle(hasar_id, alanlar)

    def kanit_fotografi_kaydet(self, kare, t, hasar_id):
        """Hasarın çevresini yol bağlamıyla kırpar; veri klasörüne göre yolu döndürür."""
        h, w = kare.shape[:2]
        sol, sag = aktif_yatay_sinirlar(kare) or (0, w)
        x1, y1, x2, y2 = t["kutu"]
        olcek = max(1.0, w / 640.0)
        kw = int(min(sag - sol, max(240 * olcek, (x2 - x1) * 4)))
        kh = int(min(h, max(160 * olcek, (y2 - y1) * 4)))
        px = int(max(sol, min(sag - kw, (x1 + x2) / 2 - kw / 2)))
        py = int(max(0, min(h - kh, (y1 + y2) / 2 - kh / 2)))
        kirpik = kare[py:py + kh, px:px + kw].copy()

        buyutme = max(1.0, 480.0 / kirpik.shape[1])
        kirpik = cv2.resize(kirpik, None, fx=buyutme, fy=buyutme, interpolation=cv2.INTER_CUBIC)
        renk = SIDDET_RENKLERI.get(t["siddet"], (0, 0, 255))
        cv2.rectangle(kirpik, (int((x1 - px) * buyutme) - 3, int((y1 - py) * buyutme) - 3),
                      (int((x2 - px) * buyutme) + 3, int((y2 - py) * buyutme) + 3), renk, 2)
        ch, cw = kirpik.shape[:2]
        kirpik = cv2.copyMakeBorder(kirpik, 28, 0, 0, 0, cv2.BORDER_CONSTANT, value=(24, 24, 24))
        etiket = f"#{hasar_id} {t['siddet']} {int(t['genislik_m'] * 100)}x{int(t['uzunluk_m'] * 100)}cm  guven {t['guven_yuzde']}"
        cv2.putText(kirpik, etiket, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.5, renk, 1, cv2.LINE_AA)

        ok, jpg = cv2.imencode(".jpg", kirpik, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok:
            raise IOError("Kanıt fotoğrafı kodlanamadı")
        ad = f"cukur_{hasar_id:06d}.jpg"
        config.atomik_yaz(os.path.join(self.kanit_dizini, ad), jpg.tobytes())
        return f"kanitlar/{ad}"

    def rapor_ozeti(self):
        return self.veritabani.istatistik_ozeti()
