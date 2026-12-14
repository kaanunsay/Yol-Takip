"""YOLOv8 ile çukur tespiti, yol bölgesi filtresi, takip ve ölçüm."""

import argparse
import math
import os
import time

import cv2
import numpy as np

import config
import geometri
from goruntu import iyilestir
from muhendislik_analizi import MuhendislikAnalizcisi
from takip import Takipci, YolHareketi

SIDDET_RENKLERI = {"Kucuk": (0, 215, 255), "Orta": (0, 140, 255), "Buyuk": (0, 0, 255)}


def _cihaz_sec():
    istenen = os.environ.get("YOL_CIHAZ")
    if istenen:
        return istenen
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


class TespitMotoru:
    SIDDET_RENKLERI = SIDDET_RENKLERI

    def __init__(
        self,
        model_yolu=None,
        guven_esigi=None,
        iou_esigi=None,
        imgsz=None,
        yol_ust_sinir_orani=None,
        yol_alt_sinir_orani=None,
        onay_kare_sayisi=None,
        ufuk_orani=None,
        kamera_yuksekligi=None,
        model=None,
        hassas=False,
    ):
        """`model` verilirse dosyadan yüklenmez (testlerde sahte model için)."""
        self.hassas = bool(hassas)  # çok ölçekli çıkarım: daha çok bulur, ~3 kat yavaş
        if guven_esigi is None:
            guven_esigi = config.HASSAS_GUVEN_ESIGI if self.hassas else config.GUVEN_ESIGI
        self.guven_esigi = float(guven_esigi)
        self.iou_esigi = config.IOU_ESIGI if iou_esigi is None else float(iou_esigi)
        self.imgsz = int(imgsz or config.GIRIS_COZUNURLUK)
        self.yol_ust_sinir_orani = config.YOL_UST_SINIR_ORANI if yol_ust_sinir_orani is None else float(yol_ust_sinir_orani)
        self.yol_alt_sinir_orani = config.YOL_ALT_SINIR_ORANI if yol_alt_sinir_orani is None else float(yol_alt_sinir_orani)
        if not 0 <= self.yol_ust_sinir_orani < self.yol_alt_sinir_orani <= 1:
            raise ValueError("Yol üst sınırı alt sınırdan küçük ve 0-1 arasında olmalı.")
        self.ufuk_orani = config.UFUK_ORANI if ufuk_orani is None else float(ufuk_orani)
        self.kamera_yuksekligi = kamera_yuksekligi or config.KAMERA_YUKSEKLIGI_M

        if model is not None:
            self.model_yolu = "(verilen model)"
            self.model = model
            self.cihaz = "cpu"
        else:
            self.model_yolu = self._model_yolu_cozumle(model_yolu)
            from ultralytics import YOLO  # ağır bağımlılık, ancak gerekince

            self.model = YOLO(self.model_yolu)
            self.cihaz = _cihaz_sec()
        self.model_siniflari = getattr(self.model, "names", {0: "Cukur"})

        self.takipci = Takipci(onay_kare=onay_kare_sayisi)
        self.hareket = YolHareketi()
        self.sifirla()

    @staticmethod
    def _model_yolu_cozumle(model_yolu):
        if model_yolu in (None, "", "auto"):
            model_yolu = config.VARSAYILAN_MODEL
        for aday in (model_yolu, os.path.join(config.PROJE_DIZINI, model_yolu)):
            if os.path.exists(aday):
                return os.path.abspath(aday)
        raise FileNotFoundError(f"Model dosyası bulunamadı: {model_yolu}")

    def sifirla(self):
        self.takipci.sifirla()
        self.hareket.sifirla()
        self.tum_hasarlar = {}
        self.toplam_hasar_sayaci = 0
        self.olcek = 1.0  # kare genişliği / 640; izler 640'a göre tutulur
        self.islenen_kare_sayisi = 0
        self.toplam_ham_tespit = 0
        self.elenen_roi_sayisi = 0
        self.elenen_boyut_sayisi = 0
        self._aktif = geometri.AktifAlan()  # siyah bant sınırları

    @property
    def aktif_takipler(self):
        return {iz.no: iz for iz in self.takipci.izler}

    @staticmethod
    def _yol_izi(iz):
        """(hasar_id, [[kare, merkez_x, merkez_y], ...])"""
        return iz.hasar_id, [[k, round((b[0] + b[2]) / 2, 1), round((b[1] + b[3]) / 2, 1)] for k, b, _ in iz.gozlemler]

    def acik_izler(self):
        """Video bittiğinde hâlâ görüşte olan onaylı izler."""
        return [self._yol_izi(iz) for iz in self.takipci.izler if iz.onayli]

    # ── tek kare ────────────────────────────────────────────────
    def yol_siniri(self, w, h, aktif):
        """Yol bölgesi yamuğu: [sol üst, sağ üst, sağ alt, sol alt]."""
        x1, x2 = aktif
        orta, yari = (x1 + x2) / 2.0, (x2 - x1) * config.YOL_UST_YARI_GENISLIK
        ust, alt = h * self.yol_ust_sinir_orani, h * self.yol_alt_sinir_orani
        return [(orta - yari, ust), (orta + yari, ust), (x2, alt), (x1, alt)]

    def kutu_filtrele(self, kutu, w, h, aktif=None):
        """(geçerli_mi, elenme_nedeni)."""
        aktif = aktif or (0, w)
        cx, cy = geometri.merkez(kutu)
        yamuk = np.float32(self.yol_siniri(w, h, aktif))
        if cv2.pointPolygonTest(yamuk, (float(cx), float(cy)), False) < 0:
            return False, "roi_disi"
        kw, kh = kutu[2] - kutu[0], kutu[3] - kutu[1]
        olcek = w / 640.0
        if (
            kw < config.MIN_KUTU_GENISLIK * olcek
            or kh < config.MIN_KUTU_YUKSEKLIK * olcek
            or kw > w * config.MAKS_KUTU_GENISLIK_ORANI
            or kh > h * config.MAKS_KUTU_YUKSEKLIK_ORANI
        ):
            return False, "boyut_disi"
        if not 0.3 <= kw / max(1.0, kh) <= 8.0:
            return False, "boyut_disi"
        return True, None

    def ham_tespit(self, kare, aktif=None):
        """Takipsiz, tek karedeki geçerli kutular: [(kutu, güven, tür)]."""
        h, w = kare.shape[:2]
        aktif = aktif or geometri.aktif_yatay_sinirlar(kare) or (0, w)
        x0 = aktif[0]
        kare, _ = iyilestir(kare, aktif)
        sonuc = self.model.predict(
            source=kare[:, aktif[0]:aktif[1]],
            conf=self.guven_esigi,
            iou=self.iou_esigi,
            imgsz=self.imgsz,
            device=self.cihaz,
            augment=self.hassas,
            verbose=False,
        )
        kutular = []
        if sonuc and sonuc[0].boxes is not None:
            for b in sonuc[0].boxes:
                sinif = int(b.cls[0]) if b.cls is not None else 0
                if len(self.model_siniflari) > 1 and sinif != 0:
                    continue
                bx1, by1, bx2, by2 = (float(v) for v in b.xyxy[0])
                kutu = [max(0.0, bx1 + x0), max(0.0, by1), min(w - 1.0, bx2 + x0), min(h - 1.0, by2)]
                self.toplam_ham_tespit += 1
                gecerli, neden = self.kutu_filtrele(kutu, w, h, aktif)
                if not gecerli:
                    if neden == "roi_disi":
                        self.elenen_roi_sayisi += 1
                    else:
                        self.elenen_boyut_sayisi += 1
                    continue
                ad = str(self.model_siniflari.get(sinif, "Cukur"))
                kutular.append((kutu, float(b.conf[0]), config.SINIF_ETIKET_HARITASI.get(ad, "Cukur")))

        secilen = []
        for aday in sorted(kutular, key=lambda k: k[1], reverse=True):
            if not any(geometri.iou(aday[0], s[0]) > 0.3 or geometri.io_min(aday[0], s[0]) > 0.6 for s in secilen):
                secilen.append(aday)
        return secilen

    def _olc(self, iz, duzlem):
        """Kameraya en yakın gözlemlerin medyanı (uzaktaki ölçüm güvenilmez)."""
        yakin = sorted(iz.gozlemler, key=lambda g: g[1][3], reverse=True)
        yakin = yakin[: max(1, (len(yakin) + 1) // 2)]
        olculer = [duzlem.olcu([v * self.olcek for v in g[1]]) for g in yakin]
        g = float(np.median([o[0] for o in olculer]))
        u = float(np.median([o[1] for o in olculer]))
        return round(g, 2), round(u, 2)

    def kare_isle(self, kare, kare_no=None, cizim_yap=True):
        if kare is None or kare.size == 0:
            raise ValueError("İşlenecek görüntü karesi boş veya geçersiz!")
        self.islenen_kare_sayisi += 1
        if kare_no is None:
            kare_no = self.islenen_kare_sayisi
        h, w = kare.shape[:2]

        aktif = self._aktif.guncelle(kare)
        ust, alt = int(h * self.yol_ust_sinir_orani), int(h * self.yol_alt_sinir_orani)

        # Hareket ve takip 640 piksel genişliğe indirgenmiş koordinatlarda yapılır;
        # piksel eşikleri böylece her çözünürlükte aynı anlama gelir.
        self.olcek = olcek = w / 640.0
        kucuk = kare if w == 640 else cv2.resize(kare, (640, int(round(h / olcek))), interpolation=cv2.INTER_AREA)
        bolge = tuple(int(v / olcek) for v in (aktif[0], ust, aktif[1], alt))
        H = self.hareket.guncelle(iyilestir(kucuk, (bolge[0], bolge[2]))[0], bolge)
        tespit = [([v / olcek for v in k], guven, tur) for k, guven, tur in self.ham_tespit(kare, aktif)]
        gorunen = self.takipci.guncelle(tespit, H, kare_no, alt / olcek)

        duzlem = geometri.YerDuzlemi(aktif[1] - aktif[0], h, self.ufuk_orani, self.kamera_yuksekligi)
        zaman = time.strftime("%Y-%m-%d %H:%M:%S")
        tespitler, yeni, guncellenen = [], [], []

        for iz in gorunen:
            yeni_onay = False
            if not iz.onayli:
                if not self.takipci.onaylanmali_mi(iz):
                    continue
                iz.onayli = yeni_onay = True
                self.toplam_hasar_sayaci += 1
                iz.hasar_id = self.toplam_hasar_sayaci

            kutu = [int(round(v * olcek)) for v in iz.kutu]
            genislik_m, uzunluk_m = self._olc(iz, duzlem)
            siddet = geometri.siddet_sinifi(genislik_m, uzunluk_m)
            alan_px = max(1, (kutu[2] - kutu[0]) * (kutu[3] - kutu[1]))
            kalite = iz.son_guven * math.sqrt(alan_px)
            daha_iyi = not yeni_onay and kalite > getattr(iz, "en_iyi_kalite", 0.0) * 1.15
            if yeni_onay or daha_iyi:
                iz.en_iyi_kalite = kalite

            t = {
                "hasar_id": iz.hasar_id,
                "tur": iz.tur,
                "kutu": kutu,
                "merkez": [int((kutu[0] + kutu[2]) / 2), int((kutu[1] + kutu[3]) / 2)],
                "genislik": kutu[2] - kutu[0],
                "yukseklik": kutu[3] - kutu[1],
                "guven": round(iz.maks_guven, 4),
                "anlik_guven": round(iz.son_guven, 4),
                "guven_yuzde": f"%{int(round(iz.maks_guven * 100))}",
                "siddet": siddet,
                "genislik_m": genislik_m,
                "uzunluk_m": uzunluk_m,
                "muhendislik": MuhendislikAnalizcisi.hasar_maliyeti_hesapla(genislik_m, uzunluk_m, siddet),
                "kare_no": kare_no,
                "gorulme_sayisi": iz.isabet,
                "yol_izi": self._yol_izi(iz)[1] if yeni_onay else None,
                "yeni_mi": yeni_onay,
                "guncellendi_mi": daha_iyi,
                "zaman": zaman,
            }
            tespitler.append(t)
            self.tum_hasarlar[iz.hasar_id] = siddet
            if yeni_onay:
                yeni.append(t)
            elif daha_iyi:
                guncellenen.append(t)

        # Onay anındaki karede görünen her şey (yeniden eğitim etiketi taslağı için).
        kare_kutulari = [(iz.hasar_id if iz.onayli else None, [int(round(v * olcek)) for v in iz.kutu]) for iz in gorunen]
        for t in yeni:
            t["kare_kutulari"] = kare_kutulari

        yki = MuhendislikAnalizcisi.yuzey_kalite_indeksi_hesapla(
            kare, tespitler, (int(w * 0.22), ust, int(w * 0.78), alt)
        )
        return {
            "kare_no": kare_no,
            "tespitler": tespitler,
            "yeni_hasarlar": yeni,
            "guncellenen_hasarlar": guncellenen,
            "aktif_takip_sayisi": sum(1 for iz in self.takipci.izler if iz.onayli),
            "toplam_tekil_hasar": self.toplam_hasar_sayaci,
            "biten_izler": [self._yol_izi(iz) for iz in self.takipci.bitenler],
            "yki_puan": yki["yki_puan"],
            "yki_seviye": yki["yki_seviye"],
            "cizimli_kare": self.kare_uzerine_ciz(kare, tespitler, aktif) if cizim_yap else kare,
        }

    def kare_uzerine_ciz(self, kare, tespitler, aktif=None):
        cizim = kare.copy()
        h, w = cizim.shape[:2]
        yamuk = np.int32(self.yol_siniri(w, h, aktif or (0, w)))
        cv2.polylines(cizim, [yamuk], True, (160, 160, 0), 1, cv2.LINE_AA)
        for t in tespitler:
            x1, y1, x2, y2 = t["kutu"]
            renk = SIDDET_RENKLERI.get(t["siddet"], (0, 0, 255))
            etiket = f"#{t['hasar_id']} {t['siddet']} {int(t['genislik_m'] * 100)}cm {t['guven_yuzde']}"
            cv2.rectangle(cizim, (x1, y1), (x2, y2), renk, 2)
            (tw, th), _ = cv2.getTextSize(etiket, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
            tx = max(4, min(x1, w - tw - 4))
            ty = max(th + 62, y1 - 6)
            cv2.rectangle(cizim, (tx - 3, ty - th - 4), (tx + tw + 3, ty + 4), (20, 20, 20), -1)
            cv2.putText(cizim, etiket, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, renk, 1, cv2.LINE_AA)
        return cizim

    def istatistik_ozeti(self):
        dagilim = {"Kucuk": 0, "Orta": 0, "Buyuk": 0}
        for s in self.tum_hasarlar.values():
            dagilim[s] += 1
        return {
            "model_yolu": self.model_yolu,
            "cihaz": self.cihaz,
            "guven_esigi": self.guven_esigi,
            "islenen_kare_sayisi": self.islenen_kare_sayisi,
            "toplam_ham_tespit": self.toplam_ham_tespit,
            "elenen_roi_sayisi": self.elenen_roi_sayisi,
            "elenen_boyut_sayisi": self.elenen_boyut_sayisi,
            "toplam_tekil_hasar": self.toplam_hasar_sayaci,
            "aktif_takip_sayisi": sum(1 for iz in self.takipci.izler if iz.onayli),
            "siddet_dagilimi": dagilim,
        }


if __name__ == "__main__":
    from kamera_yoneticisi import KameraYoneticisi

    parser = argparse.ArgumentParser(description="Tespit motorunu bir video/kamera üzerinde dener")
    parser.add_argument("--kaynak", default=None)
    parser.add_argument("--maks-kare", type=int, default=None)
    args = parser.parse_args()

    motor = TespitMotoru()
    with KameraYoneticisi(kaynak=args.kaynak) as ky:
        while args.maks_kare is None or ky.kare_no < args.maks_kare:
            ok, kare = ky.kare_oku()
            if not ok:
                break
            for t in motor.kare_isle(kare, ky.kare_no, cizim_yap=False)["yeni_hasarlar"]:
                print(f"#{t['hasar_id']:02d} kare {t['kare_no']:5d} {t['siddet']:5s} "
                      f"{t['genislik_m']:.2f}x{t['uzunluk_m']:.2f} m güven {t['guven_yuzde']}")
    print(motor.istatistik_ozeti())
