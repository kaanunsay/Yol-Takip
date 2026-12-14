"""Uçtan uca boru hattı: kaynak -> tespit -> kayıt -> rapor / panel / video."""

import argparse
import os
import signal
import sys
import time

import cv2

import config
from gps_canli import CanliGPS
from kamera_yoneticisi import KameraYoneticisi
from kesintisiz_servis import CanliYayinTamponu, SistemSaglikIzleyici
from kurumsal_rapor import KurumsalRaporUretici
from raporlama import RaporlamaYoneticisi, dosya_raporlarini_yaz
from telemetri_ve_alarm import OperatorAlarmSistemi, TelemetriSaglayici
from tespit_motoru import TespitMotoru
from veritabani import VeritabaniYoneticisi

MAKS_ARDISIK_HATA = 30
RAPOR_TAZELEME_SN = 60


class YolHasarTespitSistemi:
    def __init__(self, kaynak=None, model_yolu=None, guven_esigi=None, iou_esigi=None,
                 yol_ust_sinir_orani=None, headless=False, kaydet_video=None, max_kare=None,
                 dongu=False, web_panel=False, web_port=None, gps_izi=None, gps_simulasyon=False,
                 gps_kaymasi=0.0, sifirla=False, ufuk_orani=None, kamera_yuksekligi=None,
                 panel_bekle=False, motor=None, hassas=False, gps_canli=None, gps_baud=9600):
        config.klasorleri_hazirla()
        self.headless = bool(headless)
        self.max_kare = max_kare if max_kare and max_kare > 0 else None
        self.web_panel = bool(web_panel)
        self.web_port = int(web_port or config.WEB_PANEL_PORT)
        self.panel_bekle = panel_bekle
        if gps_canli and (gps_izi or gps_simulasyon):
            raise ValueError("--gps-canli, --gps ve --gps-simulasyon birlikte kullanılamaz.")
        self.gps = CanliGPS(gps_canli, baud=gps_baud) if gps_canli else None

        self.kamera = KameraYoneticisi(kaynak=kaynak, dongu=dongu)
        self.motor = motor or TespitMotoru(
            model_yolu=model_yolu, guven_esigi=guven_esigi, iou_esigi=iou_esigi,
            yol_ust_sinir_orani=yol_ust_sinir_orani, ufuk_orani=ufuk_orani,
            kamera_yuksekligi=kamera_yuksekligi, hassas=hassas,
        )
        self.veritabani = VeritabaniYoneticisi()
        if sifirla:
            print(f"[BİLGİ] Veritabanı yedeklendi ve sıfırlandı. Yedek: {self.veritabani.yedekle_ve_sifirla()}")
        self.telemetri = TelemetriSaglayici(gps_izi=gps_izi, simulasyon=gps_simulasyon, iz_kaymasi_sn=gps_kaymasi)
        self.raporlayici = RaporlamaYoneticisi(
            self.veritabani, self.telemetri, kaynak=self.kamera.gorunen_ad, kaynak_kimligi=self.kamera.kimlik,
        )
        self.alarm = OperatorAlarmSistemi(sesli_alarm=not self.headless)
        self.saglik = SistemSaglikIzleyici()
        self.yayin = CanliYayinTamponu()
        self.video_yolu = self._video_yolu(kaydet_video)
        self._video = None

    @staticmethod
    def _video_yolu(deger):
        if not deger:
            return None
        ad = "islenmis_yol_tespit.mp4" if deger is True else str(deger)
        return ad if os.path.isabs(ad) else os.path.join(config.CIKTILAR_DIZINI, ad)

    def _panel_ciz(self, kare, oturum_sayisi, yki, seviye):
        h, w = kare.shape[:2]
        cizim = kare.copy()
        cv2.rectangle(cizim, (0, 0), (w, 46), (18, 18, 18), -1)
        cv2.addWeighted(cizim, 0.75, kare, 0.25, 0, cizim)
        toplam = f"/{self.kamera.toplam_kare}" if self.kamera.toplam_kare else " (canli)"
        for metin, y, renk in (
            (f"Kare {self.kamera.video_kare_no}{toplam}  FPS {self.kamera.anlik_fps:.0f}  YKI {yki} ({seviye})", 18, (0, 255, 180)),
            (f"Bu calismada {oturum_sayisi} hasar  |  aktif {sum(1 for i in self.motor.takipci.izler if i.onayli)}", 38, (235, 235, 235)),
        ):
            cv2.putText(cizim, metin, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, renk, 1, cv2.LINE_AA)
        return cizim

    def calistir(self):
        sunucu = None
        if self.web_panel:
            from web_panel import arka_planda_web_panel_baslat

            sunucu, url = arka_planda_web_panel_baslat(port=self.web_port)
            print(f"[WEB PANELİ]  : {url}")

        if self.gps is not None:
            self.gps.baslat()
        baslangic = time.perf_counter()
        yki_toplam, yki_min, ardisik_hata, tur_no = 0, 100, 0, 0
        seviye = "Cok Iyi"
        basarili = True
        try:
            with self.kamera as ky:
                print(f"[KAYNAK]      : {ky.gorunen_ad} ({ky.genislik}x{ky.yukseklik} @ {ky.kaynak_fps:.1f} FPS)")
                print(f"[MODEL]       : {os.path.basename(self.motor.model_yolu)} | cihaz {self.motor.cihaz} | "
                      f"güven {self.motor.guven_esigi} | giriş {self.motor.imgsz}")
                if self.telemetri.simulasyon:
                    print("[UYARI]       : GPS SİMÜLASYONU açık. Koordinatlar gerçek değil.")
                elif self.telemetri.iz is None and not ky.canli_mi:
                    print("[BİLGİ]       : GPS izi verilmedi; kayıtlar konumsuz olacak (--gps iz.gpx).")
                if self.gps is not None and not ky.canli_mi:
                    print("[UYARI]       : Canlı GPS şu anki konumu verir; video dosyasının çekildiği yeri değil.")
                print(f"[VERİ]        : {config.VERI_DIZINI}")
                print("-" * 76)
                self.saglik.log_yaz(f"Başladı. Kaynak: {ky.gorunen_ad}")
                islenen = 0
                son_rapor, raporlanan = time.monotonic(), 0
                while self.max_kare is None or ky.kare_no < self.max_kare:
                    kare_baslangic = time.perf_counter()
                    ok, kare = ky.kare_oku()
                    if not ok:
                        break
                    if ky.tur_no != tur_no:  # video başa sardı
                        tur_no = ky.tur_no
                        self._izleri_kapat(self.motor.acik_izler())
                        self.motor.takipci.sifirla()
                        self.motor.hareket.sifirla()
                        self.raporlayici.yeni_tur()
                        self.alarm.yeni_tur()

                    try:
                        sonuc = self.motor.kare_isle(kare, kare_no=ky.video_kare_no)
                        for k in self.raporlayici.isle(kare, sonuc["tespitler"], video_sn=ky.video_sn):
                            muh = k["muhendislik"]
                            konum = f"({k['gps']['enlem']}, {k['gps']['boylam']})" if k["gps"] else "konum yok"
                            print(f"  [HASAR #{k['id']}] kare {k['kare_no']:5d} | {k['siddet']:5s} | güven {k['guven']} | "
                                  f"{muh['tahmini_genislik_cm']:.0f}x{muh['tahmini_uzunluk_cm']:.0f} cm | {konum}")
                            if k["onceki_onarim"]:
                                uyari = f"#{k['id']}: onarılan #{k['onceki_onarim']} noktasında yeniden hasar"
                                print(f"  [ONARIM KONTROLÜ] {uyari}")
                                self.saglik.log_yaz(uyari, "UYARI")
                        self._izleri_kapat(sonuc["biten_izler"])
                        ardisik_hata = 0
                    except Exception as exc:  # tek bozuk kare 7/24 çalışmayı düşürmesin
                        ardisik_hata += 1
                        self.saglik.kurtarma_sayisi += 1
                        self.saglik.log_yaz(f"Kare {ky.kare_no}: {type(exc).__name__}: {exc}", "UYARI")
                        if ardisik_hata >= MAKS_ARDISIK_HATA:
                            raise RuntimeError(f"Art arda {ardisik_hata} karede hata: {exc}") from exc
                        continue

                    islenen += 1
                    yki, seviye = sonuc["yki_puan"], sonuc["yki_seviye"]
                    yki_toplam += yki
                    yki_min = min(yki_min, yki)
                    self.alarm.kontrol_et_ve_tetikle(sonuc["tespitler"], ky.kare_no)
                    if self.raporlayici.yeni_sayisi > raporlanan and time.monotonic() - son_rapor > RAPOR_TAZELEME_SN:
                        son_rapor, raporlanan = time.monotonic(), self.raporlayici.yeni_sayisi
                        try:
                            dosya_raporlarini_yaz(self.veritabani)
                        except OSError as exc:  # dosya Excel'de açık olabilir
                            self.saglik.log_yaz(f"Rapor yazılamadı: {exc}", "UYARI")
                    oturum = self.raporlayici.yeni_sayisi + self.raporlayici.tekrar_sayisi
                    self.saglik.durum_guncelle(
                        islenen_kare=islenen, anlik_fps=round(ky.anlik_fps, 1), toplam_hasar=oturum,
                        yki_puan=yki, yki_seviye=seviye, kaynak=ky.gorunen_ad,
                    )

                    cizim = self._panel_ciz(sonuc["cizimli_kare"], oturum, yki, seviye)
                    cizim = self.alarm.alarm_seridi_ciz(cizim, ky.kare_no)
                    self.yayin.kare_guncelle(cizim)  # ayrı açılan panel de canlı görsün
                    if self.video_yolu:
                        self._video_yaz(cizim, ky.kaynak_fps)
                    if not self.headless and not self._goster(cizim, ky, kare_baslangic):
                        break
        except KeyboardInterrupt:
            print("\n[BİLGİ] Durduruldu; raporlar yazılıyor.")
        except Exception as exc:
            basarili = False
            print(f"[HATA] {exc}", file=sys.stderr)
            self.saglik.log_yaz(str(exc), "HATA")
        finally:
            if self.gps is not None:
                self.gps.durdur()
            if self._video is not None:
                self._video.release()
                self._video = None
            if not self.headless:
                try:
                    cv2.destroyAllWindows()
                except cv2.error:
                    pass

        try:
            self._izleri_kapat(self.motor.acik_izler())
        except OSError as exc:
            self.saglik.log_yaz(f"Açık izler yazılamadı: {exc}", "UYARI")
        ozet = self._bitir(baslangic, yki_toplam, yki_min, basarili)
        if sunucu is not None:
            if self.panel_bekle and basarili:
                print("[BİLGİ] Panel açık. Kapatmak için Ctrl+C.")
                try:
                    while True:
                        time.sleep(1)
                except KeyboardInterrupt:
                    pass
            sunucu.shutdown()
            sunucu.server_close()
        return ozet

    def _izleri_kapat(self, izler):
        for motor_id, iz in izler:
            self.raporlayici.iz_bitti(motor_id, iz)

    def _video_yaz(self, kare, fps):
        if self._video is None:
            os.makedirs(os.path.dirname(self.video_yolu), exist_ok=True)
            h, w = kare.shape[:2]
            self._video = cv2.VideoWriter(self.video_yolu, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
            if not self._video.isOpened():
                print(f"[UYARI] Video kaydı açılamadı: {self.video_yolu}")
        self._video.write(kare)

    def _goster(self, kare, ky, kare_baslangic):
        try:
            cv2.imshow("Yol Hasar Tespit (q: cikis)", kare)
            bekle = 1
            if not ky.canli_mi:  # işleme süresini düş ki video gerçek hızında aksın
                bekle = max(1, int(1000 / ky.kaynak_fps - (time.perf_counter() - kare_baslangic) * 1000))
            return cv2.waitKey(bekle) & 0xFF != ord("q")
        except cv2.error:
            print("[UYARI] Pencere açılamıyor, arayüzsüz devam ediliyor.")
            self.headless = True
            return True

    def _bitir(self, baslangic, yki_toplam, yki_min, basarili):
        sure = max(0.001, time.perf_counter() - baslangic)
        motor = self.motor.istatistik_ozeti()
        kare = motor["islenen_kare_sayisi"]
        dosya_raporlarini_yaz(self.veritabani)
        rapor = KurumsalRaporUretici().rapor_olustur()
        db = self.veritabani.istatistik_ozeti()
        yki = int(round(yki_toplam / kare)) if kare else None
        self.saglik.durum_guncelle(
            zorla=True, calisiyor=False, islenen_kare=kare, anlik_fps=round(kare / sure, 1),
            toplam_hasar=self.raporlayici.yeni_sayisi + self.raporlayici.tekrar_sayisi, yki_puan=yki,
        )
        self.saglik.log_yaz(f"Bitti: {kare} kare, {self.raporlayici.yeni_sayisi} yeni kayıt.")
        ozet = {
            "basarili": basarili,
            "islenen_kare_sayisi": kare,
            "gecen_sure_sn": round(sure, 1),
            "ortalama_fps": round(kare / sure, 1),
            "yeni_kayit": self.raporlayici.yeni_sayisi,
            "tekrar_gorulen": self.raporlayici.tekrar_sayisi,
            "toplam_kayit": db["toplam_kayit"],
            "siddet_dagilimi": db["siddet_dagilimi"],
            "maliyet_ozeti": db["maliyet_ozeti"],
            "yki_ortalama": yki,
            "yki_en_dusuk": yki_min if kare else None,
            "video_cikti_yolu": self.video_yolu,
            "rapor_yolu": rapor,
        }
        m = db["maliyet_ozeti"]
        print("-" * 76)
        print(f"[TAMAMLANDI] {kare} kare, {ozet['gecen_sure_sn']} sn ({ozet['ortalama_fps']} FPS)")
        print(f"[BU ÇALIŞMA] {ozet['yeni_kayit']} yeni hasar, {ozet['tekrar_gorulen']} daha önce kayıtlı")
        print(f"[VERİTABANI] {db['toplam_kayit']} kayıt {db['siddet_dagilimi']}")
        print(f"[TAHMİN]     {m['toplam_onaranacak_alan_m2']} m² | {m['toplam_gereken_asfalt_kg']} kg | {config.sayi(m['toplam_tahmini_maliyet_tl'])} TL")
        if yki is not None:
            print(f"[YOL PUANI]  ortalama {yki}/100, en düşük {yki_min}")
        print(f"[RAPOR]      {rapor}")
        if self.video_yolu:
            print(f"[VİDEO]      {self.video_yolu}")
        return ozet


def argumanlari_cozumle(argv=None):
    p = argparse.ArgumentParser(description="Kameradan veya videodan yol hasarı tespiti")
    p.add_argument("--kaynak", help="Kamera ID (0), RTSP/HTTP adresi veya video dosyası (varsayılan: örnek video)")
    p.add_argument("--model", help="YOLOv8 .pt dosyası")
    p.add_argument("--conf", type=float, help=f"Güven eşiği (varsayılan {config.GUVEN_ESIGI})")
    p.add_argument("--iou", type=float, help=f"NMS IoU eşiği (varsayılan {config.IOU_ESIGI})")
    p.add_argument("--roi", type=float, help=f"Yol bölgesi üst sınırı 0-1 (varsayılan {config.YOL_UST_SINIR_ORANI})")
    p.add_argument("--ufuk", type=float, help=f"Ufuk yüksekliği 0-1 (varsayılan {config.UFUK_ORANI})")
    p.add_argument("--kamera-yuksekligi", type=float, help=f"Metre (varsayılan {config.KAMERA_YUKSEKLIGI_M})")
    p.add_argument("--gps", help="GPS izi (.gpx ya da saniye,enlem,boylam CSV)")
    p.add_argument("--gps-kaymasi", type=float, default=0.0, help="Video başlangıcı GPS izinin kaçıncı saniyesi")
    p.add_argument("--gps-simulasyon", action="store_true", help="Demo için sahte Ankara koordinatı (işaretli)")
    p.add_argument("--gps-canli", metavar="KAYNAK",
                   help="NMEA GPS: udp://:10110, tcp://adres:port, /dev/tty... ya da COM3")
    p.add_argument("--gps-baud", type=int, default=9600, help="Seri GPS hızı")
    p.add_argument("--headless", action="store_true", help="Pencere açmadan çalış")
    p.add_argument("--kaydet-video", nargs="?", const=True, help="İşlenmiş videoyu veri/ciktilar/ içine kaydet")
    p.add_argument("--max-kare", "--maks-kare", dest="max_kare", type=int)
    p.add_argument("--dongu", action="store_true", help="Video bitince başa sar")
    p.add_argument("--web-panel", action="store_true", help="Web kontrol panelini de başlat")
    p.add_argument("--panel-bekle", action="store_true", help="Video bitince panel açık kalsın")
    p.add_argument("--port", type=int, default=config.WEB_PANEL_PORT)
    p.add_argument("--hassas", action="store_true",
                   help="Daha çok çukur bulur, ~3 kat yavaş (kayıtlı videolar için)")
    p.add_argument("--sifirla", action="store_true", help="Veritabanını yedekleyip boşalt")
    return p.parse_args(argv)


def _sonlandir(*_):
    raise KeyboardInterrupt


def main(argv=None):
    a = argumanlari_cozumle(argv)
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(errors="replace")  # eski Windows konsolu bilmediği karakterde çökmesin
    try:
        signal.signal(signal.SIGTERM, _sonlandir)
        sistem = YolHasarTespitSistemi(
            kaynak=a.kaynak, model_yolu=a.model, guven_esigi=a.conf, iou_esigi=a.iou,
            yol_ust_sinir_orani=a.roi, headless=a.headless, kaydet_video=a.kaydet_video,
            max_kare=a.max_kare, dongu=a.dongu, web_panel=a.web_panel, web_port=a.port,
            gps_izi=a.gps, gps_simulasyon=a.gps_simulasyon, gps_kaymasi=a.gps_kaymasi,
            sifirla=a.sifirla, ufuk_orani=a.ufuk, kamera_yuksekligi=a.kamera_yuksekligi,
            panel_bekle=a.panel_bekle, hassas=a.hassas, gps_canli=a.gps_canli, gps_baud=a.gps_baud,
        )
        ozet = sistem.calistir()
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(f"[HATA] {exc}", file=sys.stderr)
        sys.exit(2)
    if not ozet["basarili"]:
        sys.exit(1)
    return ozet


if __name__ == "__main__":
    main()
