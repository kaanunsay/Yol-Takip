import os
import csv
import glob
import json
import math
import time
import argparse
import cv2
import numpy as np

import config
from kamera_yoneticisi import KameraYoneticisi
from tespit_motoru import TespitMotoru
from veritabani import VeritabaniYoneticisi
from telemetri_ve_alarm import TelemetriSaglayici
from muhendislik_analizi import MuhendislikAnalizcisi
from cbs_aktarim import CBSAktarici


class RaporlamaYoneticisi:
    """
    Tespit edilen her tekil yol hasarı için:
    - Kırpılmış ve etiketleri asla taşmayan yüksek görünürlüklü kanıt fotoğrafını
      `kanitlar/` dizinine kaydeder.
    - Takip edilen çukur kameraya yaklaştıkça daha net/büyük açı yakalandığında
      kanıt fotoğrafını ve şiddet/güven bilgisini otomatik günceller.
    - Simüle edilmiş veya harici verilen GPS (enlem/boylam) telemetri bilgisini ekler.
    - Kayıtları anlık (flush ederek) hem `hasar_raporu.json` hem de
      `raporlar/hasar_raporu.csv` dosyalarına yazar.
    """

    CSV_ALANLARI = [
        "id",
        "tur",
        "siddet",
        "guven",
        "guven_skoru",
        "alan_orani_yuzde",
        "alan_m2",
        "gereken_asfalt_kg",
        "tahmini_maliyet_tl",
        "sla_suresi",
        "kare_no",
        "zaman",
        "enlem",
        "boylam",
        "hiz_kmh",
        "konum_aciklama",
        "kutu_x1",
        "kutu_y1",
        "kutu_x2",
        "kutu_y2",
        "genislik",
        "yukseklik",
        "kanit_dosyasi",
    ]

    # Şiddet seviyesine göre BGR renk kodları
    SIDDET_RENKLERI = {
        "Kucuk": (0, 215, 255),
        "Orta": (0, 140, 255),
        "Buyuk": (0, 0, 255),
    }

    def __init__(
        self,
        json_yolu=None,
        csv_yolu=None,
        kanit_dizini=None,
        padding=None,
        baslangic_enlem=39.92077,   # Ankara Kızılay / ABB merkez referans koordinatı
        baslangic_boylam=32.85411,
        mevcut_dosyalari_sifirla=True,
    ):
        config.klasorleri_hazirla()

        self.json_yolu = json_yolu or config.ANA_HASAR_RAPORU_JSON
        self.csv_yolu = csv_yolu or config.DETAYLI_HASAR_RAPORU_CSV
        self.kanit_dizini = kanit_dizini or config.KANITLAR_DIZINI
        self.padding = padding if padding is not None else config.KANIT_PADDING

        self.baslangic_enlem = float(baslangic_enlem)
        self.baslangic_boylam = float(baslangic_boylam)

        os.makedirs(self.kanit_dizini, exist_ok=True)
        os.makedirs(os.path.dirname(os.path.abspath(self.json_yolu)), exist_ok=True)
        os.makedirs(os.path.dirname(os.path.abspath(self.csv_yolu)), exist_ok=True)

        self.veritabani = VeritabaniYoneticisi()
        self.telemetri_saglayici = TelemetriSaglayici()
        self.cbs_aktarici = CBSAktarici()
        self.kayitlar = []

        if mevcut_dosyalari_sifirla:
            self.sifirla()
        else:
            self._mevcut_kayitlari_yukle()

    def _mevcut_kayitlari_yukle(self):
        """Eğer sıfırlama istenmediyse mevcut JSON raporundaki kayıtları belleğe yükler."""
        if os.path.exists(self.json_yolu):
            try:
                with open(self.json_yolu, "r", encoding="utf-8") as f:
                    veri = json.load(f)
                    if isinstance(veri, list):
                        self.kayitlar = veri
            except (json.JSONDecodeError, OSError):
                self.kayitlar = []

        if not os.path.exists(self.csv_yolu):
            self._csv_baslik_yaz()

    def _csv_baslik_yaz(self):
        """CSV dosyasını oluşturur ve sütun başlıklarını yazar."""
        with open(self.csv_yolu, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.CSV_ALANLARI)
            writer.writeheader()
            f.flush()

    def _csv_tumunu_yaz(self):
        """Bellekteki tüm güncel kayıtları CSV dosyasına baştan yazar."""
        with open(self.csv_yolu, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.CSV_ALANLARI)
            writer.writeheader()
            for kayit in self.kayitlar:
                writer.writerow(self._kayit_csv_satirina(kayit))
            f.flush()

    def sifirla(self):
        """Bellekteki kayıtları, eski kanıt fotoğraflarını ve JSON / CSV raporlarını sıfırlar."""
        self.kayitlar = []
        if os.path.exists(self.kanit_dizini):
            for eski_dosya in glob.glob(os.path.join(self.kanit_dizini, "cukur_*.jpg")):
                try:
                    os.remove(eski_dosya)
                except OSError:
                    pass
        self._json_kaydet()
        self._csv_baslik_yaz()
        self.veritabani.sifirla()

    def telemetri_uret(self, kare_no=0, ek_bilgi=None):
        """
        Harici GPS verisi varsa onu okur; yoksa Ankara Büyükşehir Belediyesi (ABB)
        ana arterleri üzerinde hız ve konum telemetrisi üretir.
        """
        return self.telemetri_saglayici.konum_getir(kare_no=kare_no, ek_bilgi=ek_bilgi)

    @staticmethod
    def _aktif_yatay_sinirlar(kare):
        """
        Videonun sol ve sağ kenarlarında siyah çerçeve (pillarbox) varsa
        aktif görüntü alanının [sol_x, sag_x] sınırlarını otomatik tespit eder.
        """
        h, w = kare.shape[:2]
        sutun_ort = kare.mean(axis=(0, 2)) if len(kare.shape) == 3 else kare.mean(axis=0)
        aktif_indeksler = np.where(sutun_ort > 14.0)[0]
        if len(aktif_indeksler) < int(w * 0.4):
            return 0, w
        sol_x = int(aktif_indeksler[0])
        sag_x = int(aktif_indeksler[-1]) + 1
        return sol_x, sag_x

    def kanit_fotografi_kaydet(self, kare, tespit_bilgisi):
        """
        Tespit edilen hasar bölgesini siyah kenarlıkları dışarıda bırakarak yeterli
        yol bağlamıyla (en az 340x240 px) kırpar, kırpılmış görüntü üzerine hasar kutusunu
        ve üst/alt mühendislik bilgi şeritlerini işleyip `kanitlar/` dizinine kaydeder.

        Returns:
            tuple: (tam_dosya_yolu: str, goreceli_yol: str)
        """
        if kare is None or kare.size == 0:
            raise ValueError("Kanıt fotoğrafı için geçersiz kare!")

        h, w = kare.shape[:2]
        aktif_sol_x, aktif_sag_x = self._aktif_yatay_sinirlar(kare)
        aktif_genislik = max(60, aktif_sag_x - aktif_sol_x)

        x1, y1, x2, y2 = map(int, tespit_bilgisi["kutu"])
        hasar_id = int(tespit_bilgisi["hasar_id"])
        tur = tespit_bilgisi.get("tur", "Cukur")
        siddet = tespit_bilgisi.get("siddet", "Kucuk")
        guven_yuzde = tespit_bilgisi.get(
            "guven_yuzde", f"%{int(round(tespit_bilgisi.get('guven', 0) * 100))}"
        )
        kare_no = int(tespit_bilgisi.get("kare_no", 0))
        zaman_str = tespit_bilgisi.get("zaman", time.strftime("%Y-%m-%d %H:%M:%S"))
        muh = tespit_bilgisi.get("muhendislik") or MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
            [x1, y1, x2, y2], siddet, w, h
        )

        renk = self.SIDDET_RENKLERI.get(siddet, (0, 0, 255))

        # 1. Merkez odaklı, siyah kenarlıksız ve minimum boyut garantili (340x240) kırpma penceresi hesapla
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        hedef_w = min(aktif_genislik, max(config.KANIT_MIN_GENISLIK, (x2 - x1) + self.padding * 2))
        hedef_h = min(h, max(config.KANIT_MIN_YUKSEKLIK, (y2 - y1) + self.padding * 2))

        px1 = max(aktif_sol_x, min(aktif_sag_x - hedef_w, cx - hedef_w // 2))
        py1 = max(0, min(h - hedef_h, cy - hedef_h // 2))
        px2 = min(aktif_sag_x, px1 + hedef_w)
        py2 = min(h, py1 + hedef_h)

        kirpilmis = kare[py1:py2, px1:px2].copy()
        if kirpilmis.size == 0:
            kirpilmis = kare.copy()
            px1, py1 = 0, 0

        kh, kw = kirpilmis.shape[:2]

        # 2. Kırpılmış görüntü içindeki bağıl kutu koordinatlarını çiz
        bx1 = max(2, x1 - px1)
        by1 = max(30, y1 - py1)
        bx2 = min(kw - 3, x2 - px1)
        by2 = min(kh - 26, y2 - py1)

        cv2.rectangle(kirpilmis, (bx1, by1), (bx2, by2), renk, 2)
        cv2.circle(kirpilmis, ((bx1 + bx2) // 2, (by1 + by2) // 2), 3, renk, -1)

        # 3. Üst bilgi şeridi (etiketin sağdan kesilmesini tamamen engeller)
        ust_yukseklik = 28
        ust_katman = kirpilmis.copy()
        cv2.rectangle(ust_katman, (0, 0), (kw, ust_yukseklik), (18, 18, 18), -1)
        cv2.addWeighted(ust_katman, 0.82, kirpilmis, 0.18, 0, kirpilmis)

        ust_etiket = f"#{hasar_id:02d} {tur.upper()} | Guven: {guven_yuzde} | Siddet: {siddet}"
        cv2.putText(
            kirpilmis,
            ust_etiket,
            (8, 19),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            renk,
            1,
            cv2.LINE_AA,
        )

        # 4. Alt bilgi şeridi (Kare No, Alan m² ve Maliyet Özeti)
        alt_yukseklik = 24
        alt_katman = kirpilmis.copy()
        cv2.rectangle(alt_katman, (0, kh - alt_yukseklik), (kw, kh), (18, 18, 18), -1)
        cv2.addWeighted(alt_katman, 0.82, kirpilmis, 0.18, 0, kirpilmis)

        alt_etiket = (
            f"Kare:{kare_no:04d} | Alan:{muh['alan_m2']}m2 | "
            f"Asfalt:{muh['gereken_asfalt_kg']}kg | ~{int(muh['tahmini_maliyet_tl'])}TL"
        )
        cv2.putText(
            kirpilmis,
            alt_etiket,
            (8, kh - 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.39,
            (235, 235, 235),
            1,
            cv2.LINE_AA,
        )

        dosya_adi = f"cukur_{hasar_id:03d}_kare_{kare_no:04d}.jpg"
        tam_yol = os.path.join(self.kanit_dizini, dosya_adi)

        basarili = cv2.imwrite(tam_yol, kirpilmis)
        if not basarili:
            raise IOError(f"Kanıt fotoğrafı diske yazılamadı: {tam_yol}")

        goreceli_yol = os.path.relpath(tam_yol, config.PROJE_DIZINI).replace("\\", "/")
        return tam_yol, goreceli_yol

    def _json_kaydet(self):
        """Kayıt listesini JSON, GeoJSON ve KML dosyalarına anlık olarak yazar."""
        with open(self.json_yolu, "w", encoding="utf-8") as f:
            json.dump(self.kayitlar, f, ensure_ascii=False, indent=2)
            f.flush()
        try:
            self.cbs_aktarici.tumunu_disa_aktar(self.kayitlar)
        except Exception:
            pass

    @staticmethod
    def _kayit_csv_satirina(kayit):
        kutu = kayit.get("kutu", [0, 0, 0, 0])
        gps = kayit.get("gps", {})
        muh = kayit.get("muhendislik") or {}
        return {
            "id": kayit["id"],
            "tur": kayit["tur"],
            "siddet": kayit["siddet"],
            "guven": kayit["guven"],
            "guven_skoru": kayit["guven_skoru"],
            "alan_orani_yuzde": kayit["alan_orani_yuzde"],
            "alan_m2": muh.get("alan_m2", 0.0),
            "gereken_asfalt_kg": muh.get("gereken_asfalt_kg", 0.0),
            "tahmini_maliyet_tl": muh.get("tahmini_maliyet_tl", 0.0),
            "sla_suresi": muh.get("sla_suresi", ""),
            "kare_no": kayit["kare_no"],
            "zaman": kayit["zaman"],
            "enlem": gps.get("enlem", ""),
            "boylam": gps.get("boylam", ""),
            "hiz_kmh": gps.get("hiz_kmh", ""),
            "konum_aciklama": gps.get("konum_aciklama", ""),
            "kutu_x1": kutu[0],
            "kutu_y1": kutu[1],
            "kutu_x2": kutu[2],
            "kutu_y2": kutu[3],
            "genislik": kayit["genislik"],
            "yukseklik": kayit["yukseklik"],
            "kanit_dosyasi": kayit["kanit_dosyasi"],
        }

    def _csv_satir_ekle(self, kayit):
        """Tek bir hasar kaydını CSV dosyasına ekler ve flush eder."""
        satir = self._kayit_csv_satirina(kayit)
        with open(self.csv_yolu, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.CSV_ALANLARI)
            writer.writerow(satir)
            f.flush()

    def _benzer_mevcut_kayit_bul(self, telemetri, merkez, kare_no):
        """
        24 saatlik döngüsel (--dongu) çalışmada aynı GPS koordinatı ve ekran konumundaki
        hasarın tekrar tekrar yeni kayıt oluşturmasını önler.
        """
        enlem = float(telemetri.get("enlem", 0.0))
        boylam = float(telemetri.get("boylam", 0.0))
        for mevcut in self.kayitlar:
            if abs(kare_no - int(mevcut.get("kare_no", 0))) < 400:
                continue
            m_gps = mevcut.get("gps", {})
            d_lat = abs(enlem - float(m_gps.get("enlem", 0.0)))
            d_lon = abs(boylam - float(m_gps.get("boylam", 0.0)))
            m_merkez = mevcut.get("merkez", [0, 0])
            ekran_fark = math.hypot(merkez[0] - m_merkez[0], merkez[1] - m_merkez[1])
            if d_lat < 0.00003 and d_lon < 0.00003 and ekran_fark < 28.0:
                return mevcut
        return None

    def hasar_kaydet(self, kare, tespit_bilgisi, gps_bilgisi=None):
        """
        Yeni tespit edilen tekil bir hasarı kanıt fotoğrafıyla ve mühendislik
        maliyet analiziyle birlikte kaydeder; JSON, CSV, SQLite ve CBS raporlarını günceller.
        """
        kare_no = int(tespit_bilgisi.get("kare_no", 0))
        telemetri = self.telemetri_uret(kare_no=kare_no, ek_bilgi=gps_bilgisi)
        kutu = list(map(int, tespit_bilgisi["kutu"]))
        merkez = list(
            tespit_bilgisi.get("merkez", [(kutu[0] + kutu[2]) // 2, (kutu[1] + kutu[3]) // 2])
        )

        # Döngüsel çalışmada aynı GPS ve ekran noktasındaki mükerrer kaydı önle
        benzer = self._benzer_mevcut_kayit_bul(telemetri, merkez, kare_no)
        if benzer is not None:
            kopya_bilgi = dict(tespit_bilgisi)
            kopya_bilgi["hasar_id"] = benzer["id"]
            return self.hasar_guncelle(kare, kopya_bilgi)

        h, w = kare.shape[:2]
        siddet = tespit_bilgisi.get("siddet", "Kucuk")
        muhendislik = tespit_bilgisi.get("muhendislik") or MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
            kutu, siddet, w, h
        )
        tespit_bilgisi["muhendislik"] = muhendislik

        tam_kanit_yolu, goreceli_kanit_yolu = self.kanit_fotografi_kaydet(kare, tespit_bilgisi)
        guven_skoru = round(float(tespit_bilgisi.get("guven", 0.0)), 4)
        guven_yuzde = tespit_bilgisi.get("guven_yuzde", f"%{int(round(guven_skoru * 100))}")

        kayit = {
            "id": int(tespit_bilgisi["hasar_id"]),
            "tur": tespit_bilgisi.get("tur", "Cukur"),
            "siddet": siddet,
            "guven": guven_yuzde,
            "guven_skoru": guven_skoru,
            "alan_orani_yuzde": round(float(tespit_bilgisi.get("alan_orani_yuzde", 0.0)), 3),
            "muhendislik": muhendislik,
            "kare_no": kare_no,
            "zaman": tespit_bilgisi.get("zaman", time.strftime("%Y-%m-%d %H:%M:%S")),
            "kutu": kutu,
            "merkez": merkez,
            "genislik": int(tespit_bilgisi.get("genislik", kutu[2] - kutu[0])),
            "yukseklik": int(tespit_bilgisi.get("yukseklik", kutu[3] - kutu[1])),
            "gps": telemetri,
            "kanit_dosyasi": goreceli_kanit_yolu,
            "kanit_tam_yol": tam_kanit_yolu,
        }

        self.kayitlar.append(kayit)
        self._json_kaydet()
        self._csv_satir_ekle(kayit)
        self.veritabani.hasar_ekle_veya_guncelle(kayit)
        return kayit

    def hasar_guncelle(self, kare, tespit_bilgisi):
        """
        Takip edilen bir hasar kameraya yaklaştığında (daha yüksek güven veya şiddet)
        mevcut kaydın kanıt fotoğrafını, mühendislik maliyetini ve meta verilerini günceller.
        """
        hedef_id = int(tespit_bilgisi["hasar_id"])
        mevcut = next((k for k in self.kayitlar if k["id"] == hedef_id), None)
        if mevcut is None:
            return self.hasar_kaydet(kare, tespit_bilgisi)

        h, w = kare.shape[:2]
        kutu = list(map(int, tespit_bilgisi["kutu"]))
        siddet = tespit_bilgisi.get("siddet", mevcut["siddet"])
        muhendislik = tespit_bilgisi.get("muhendislik") or MuhendislikAnalizcisi.hasar_maliyeti_hesapla(
            kutu, siddet, w, h
        )
        tespit_bilgisi["muhendislik"] = muhendislik

        eski_kanit = mevcut.get("kanit_tam_yol")
        tam_kanit_yolu, goreceli_kanit_yolu = self.kanit_fotografi_kaydet(kare, tespit_bilgisi)
        if eski_kanit and eski_kanit != tam_kanit_yolu and os.path.exists(eski_kanit):
            try:
                os.remove(eski_kanit)
            except OSError:
                pass

        guven_skoru = round(float(tespit_bilgisi.get("guven", mevcut["guven_skoru"])), 4)
        guven_yuzde = tespit_bilgisi.get("guven_yuzde", f"%{int(round(guven_skoru * 100))}")

        mevcut.update({
            "siddet": siddet,
            "guven": guven_yuzde,
            "guven_skoru": guven_skoru,
            "alan_orani_yuzde": round(
                float(tespit_bilgisi.get("alan_orani_yuzde", mevcut["alan_orani_yuzde"])), 3
            ),
            "muhendislik": muhendislik,
            "kare_no": int(tespit_bilgisi.get("kare_no", mevcut["kare_no"])),
            "kutu": kutu,
            "merkez": list(
                tespit_bilgisi.get("merkez", [(kutu[0] + kutu[2]) // 2, (kutu[1] + kutu[3]) // 2])
            ),
            "genislik": int(tespit_bilgisi.get("genislik", kutu[2] - kutu[0])),
            "yukseklik": int(tespit_bilgisi.get("yukseklik", kutu[3] - kutu[1])),
            "kanit_dosyasi": goreceli_kanit_yolu,
            "kanit_tam_yol": tam_kanit_yolu,
        })

        self._json_kaydet()
        self._csv_tumunu_yaz()
        self.veritabani.hasar_ekle_veya_guncelle(mevcut)
        return mevcut

    def yeni_hasarlari_isle(self, kare, yeni_hasarlar, gps_bilgisi=None):
        """`TespitMotoru.kare_isle()` çıktısındaki `yeni_hasarlar` listesini topluca işler."""
        eklenenler = []
        for yeni in yeni_hasarlar:
            kayit = self.hasar_kaydet(kare, yeni, gps_bilgisi=gps_bilgisi)
            eklenenler.append(kayit)
        return eklenenler

    def guncellenen_hasarlari_isle(self, kare, guncellenen_hasarlar):
        """Daha net/yakın açı yakalanan mevcut hasarların kanıt ve raporlarını günceller."""
        guncellenenler = []
        for g in guncellenen_hasarlar:
            kayit = self.hasar_guncelle(kare, g)
            guncellenenler.append(kayit)
        return guncellenenler

    def rapor_ozeti(self):
        """Kaydedilen tüm hasarların istatistiksel ve mühendislik maliyet özetini döndürür."""
        siddet_dagilimi = {"Kucuk": 0, "Orta": 0, "Buyuk": 0}
        toplam_guven = 0.0

        for k in self.kayitlar:
            s = k.get("siddet", "Kucuk")
            siddet_dagilimi[s] = siddet_dagilimi.get(s, 0) + 1
            toplam_guven += float(k.get("guven_skoru", 0.0))

        kayit_sayisi = len(self.kayitlar)
        ortalama_guven = round(toplam_guven / kayit_sayisi, 4) if kayit_sayisi > 0 else 0.0
        maliyet_ozeti = MuhendislikAnalizcisi.genel_maliyet_ozeti(self.kayitlar)

        return {
            "toplam_kayit": kayit_sayisi,
            "ortalama_guven": ortalama_guven,
            "siddet_dagilimi": siddet_dagilimi,
            "maliyet_ozeti": maliyet_ozeti,
            "json_rapor_yolu": self.json_yolu,
            "csv_rapor_yolu": self.csv_yolu,
            "geojson_rapor_yolu": self.cbs_aktarici.geojson_yolu,
            "kml_rapor_yolu": self.cbs_aktarici.kml_yolu,
            "kanitlar_dizini": self.kanit_dizini,
        }


def _test_raporlama_modulu(kaynak=None, maks_kare=750):
    """
    RaporlamaYoneticisi modülünü KameraYoneticisi ve TespitMotoru ile birlikte
    gerçek video akışı üzerinde çalıştırarak kanıt fotoğraflarını, JSON ve CSV
    çıktılarını doğrular.
    """
    print("=" * 74)
    print("ABB YOL - KANIT FOTOĞRAFI, TELEMETRİ (GPS) VE RAPORLAMA MODÜLÜ TESTİ")
    print("=" * 74)

    motor = TespitMotoru()
    raporlayici = RaporlamaYoneticisi(mevcut_dosyalari_sifirla=True)

    print(f"[MODEL]       : {motor.model_yolu}")
    print(f"[JSON RAPOR]  : {raporlayici.json_yolu}")
    print(f"[CSV RAPOR]   : {raporlayici.csv_yolu}")
    print(f"[KANIT DİZİNİ]: {raporlayici.kanit_dizini}")
    print("-" * 74)

    with KameraYoneticisi(kaynak=kaynak) as ky:
        while ky.kare_no < maks_kare:
            ret, kare = ky.kare_oku()
            if not ret:
                break

            sonuc = motor.kare_isle(kare, kare_no=ky.kare_no, cizim_yap=False)
            if sonuc["yeni_hasarlar"]:
                kaydedilenler = raporlayici.yeni_hasarlari_isle(kare, sonuc["yeni_hasarlar"])
                for k in kaydedilenler:
                    print(
                        f"  + [KAYIT #{k['id']:02d}] Kare: {k['kare_no']:4d} | "
                        f"Tür: {k['tur']} | Şiddet: {k['siddet']:5s} | Güven: {k['guven']} | "
                        f"GPS: ({k['gps']['enlem']}, {k['gps']['boylam']}) | "
                        f"Kanıt: {k['kanit_dosyasi']}"
                    )
            if sonuc.get("guncellenen_hasarlar"):
                raporlayici.guncellenen_hasarlari_isle(kare, sonuc["guncellenen_hasarlar"])

    ozet = raporlayici.rapor_ozeti()
    print("-" * 74)
    print(f"[ÖZET] Toplam Kaydedilen Hasar : {ozet['toplam_kayit']}")
    print(f"[ÖZET] Ortalama Güven Skoru    : {ozet['ortalama_guven']}")
    print(f"[ÖZET] Şiddet Dağılımı         : {ozet['siddet_dagilimi']}")
    print("=" * 74)

    assert ozet["toplam_kayit"] > 0, "Hiçbir hasar kaydı oluşturulmadı!"
    assert os.path.exists(raporlayici.json_yolu), "JSON rapor dosyası oluşturulmadı!"
    assert os.path.exists(raporlayici.csv_yolu), "CSV rapor dosyası oluşturulmadı!"

    with open(raporlayici.json_yolu, "r", encoding="utf-8") as fj:
        json_verisi = json.load(fj)
        assert len(json_verisi) == ozet["toplam_kayit"], "JSON kayıt sayısı uyuşmuyor!"

    with open(raporlayici.csv_yolu, "r", encoding="utf-8") as fc:
        csv_satirlari = list(csv.DictReader(fc))
        assert len(csv_satirlari) == ozet["toplam_kayit"], "CSV satır sayısı uyuşmuyor!"

    for k in json_verisi:
        assert os.path.exists(k["kanit_tam_yol"]), f"Kanıt fotoğrafı eksik: {k['kanit_tam_yol']}"

    print("[DOĞRULANDI] JSON, CSV ve tüm kanıt fotoğrafları eksiksiz oluşturuldu ve doğrulandı.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ABB Yol Raporlama ve Kanıt Kayıt Modülü")
    parser.add_argument("--kaynak", default=None, help="Kamera ID veya video dosya yolu")
    parser.add_argument("--maks-kare", type=int, default=750, help="Test edilecek maksimum kare sayısı")
    args = parser.parse_args()

    _test_raporlama_modulu(kaynak=args.kaynak, maks_kare=args.maks_kare)
