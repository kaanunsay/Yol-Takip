import os
import sys
import time
import argparse
import cv2

import config
from kamera_yoneticisi import KameraYoneticisi
from tespit_motoru import TespitMotoru
from raporlama import RaporlamaYoneticisi
from telemetri_ve_alarm import OperatorAlarmSistemi
from kurumsal_rapor import KurumsalRaporUretici
from kesintisiz_servis import CanliYayinTamponu, SistemSaglikIzleyici
from web_panel import arka_planda_web_panel_baslat


class YolHasarTespitSistemi:
    """
    ABB Yol Hasar Tespit Sistemi - Ana Entegrasyon Sınıfı.
    Kamera/Video yöneticisi, YOLOv8 tespit ve tekilleştirme motoru,
    mühendislik/maliyet analizi, kanıt fotoğrafı / GPS / JSON / CSV / GeoJSON / KML
    raporlama modülleri ve 7/24 kesintisiz sağlık izleme servisini tek bir
    uçtan uca (end-to-end) boru hattında birleştirir.
    """

    def __init__(
        self,
        kaynak=None,
        model_yolu=None,
        guven_esigi=None,
        iou_esigi=None,
        yol_ust_sinir_orani=None,
        headless=False,
        kaydet_video=None,
        max_kare=None,
        dongu=False,
        raporlari_sifirla=True,
        web_panel=False,
        web_port=None,
    ):
        config.klasorleri_hazirla()

        self.kaynak = kaynak
        self.headless = bool(headless)
        self.max_kare = int(max_kare) if max_kare is not None and int(max_kare) > 0 else None
        self.dongu = bool(dongu)
        self.web_panel_aktif = bool(web_panel)
        self.web_port = int(web_port or config.WEB_PANEL_PORT)
        self._web_sunucu = None
        self._web_url = None

        # Modülleri başlat
        self.kamera = KameraYoneticisi(kaynak=kaynak, dongu=self.dongu)
        self.motor = TespitMotoru(
            model_yolu=model_yolu,
            guven_esigi=guven_esigi,
            iou_esigi=iou_esigi,
            yol_ust_sinir_orani=yol_ust_sinir_orani,
        )
        self.raporlayici = RaporlamaYoneticisi(mevcut_dosyalari_sifirla=raporlari_sifirla)
        self.alarm_sistemi = OperatorAlarmSistemi(sesli_alarm=not self.headless)
        self.kurumsal_rapor = KurumsalRaporUretici()
        self.saglik_izleyici = SistemSaglikIzleyici()

        # Video kayıt ayarları
        self.video_cikti_yolu = self._video_cikti_yolu_cozumle(kaydet_video)
        self.video_yazici = None

    def _video_cikti_yolu_cozumle(self, kaydet_video):
        """--kaydet-video parametresini dosya yoluna dönüştürür."""
        if not kaydet_video:
            return None
        if isinstance(kaydet_video, str) and kaydet_video.strip().lower() not in ("true", "1", "evet"):
            aday_yol = kaydet_video.strip()
            if not os.path.isabs(aday_yol):
                aday_yol = os.path.join(config.CIKTILAR_DIZINI, aday_yol)
            os.makedirs(os.path.dirname(os.path.abspath(aday_yol)), exist_ok=True)
            return aday_yol

        varsayilan_ad = "islenmis_yol_tespit.mp4"
        return os.path.join(config.CIKTILAR_DIZINI, varsayilan_ad)

    def _video_yazici_baslat(self, genislik, yukseklik, fps):
        """Gerekirse MP4 video kaydediciyi (cv2.VideoWriter) başlatır."""
        if not self.video_cikti_yolu or self.video_yazici is not None:
            return

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        kayit_fps = fps if (fps and fps > 0) else 30.0
        self.video_yazici = cv2.VideoWriter(
            self.video_cikti_yolu,
            fourcc,
            kayit_fps,
            (genislik, yukseklik),
        )

    @staticmethod
    def bilgi_paneli_ciz(kare, kamera, motor, raporlayici, yki_puan=88, yki_seviye="Iyi"):
        """
        Görüntü karesi üzerine yarı saydam üst bilgi paneli (HUD) çizer:
        - FPS, Kare No / Toplam Kare, Yol Kalite İndeksi (YKİ/PCI)
        - Aktif Takip, Toplam Tekil Hasar, Şiddet Dağılımı ve Tahmini Bütçe (TL)
        """
        cizim = kare.copy()
        h, w = cizim.shape[:2]

        # Üst bilgi şeridi için yarı saydam siyah kutu
        panel_yukseklik = 58
        ust_katman = cizim.copy()
        cv2.rectangle(ust_katman, (0, 0), (w, panel_yukseklik), (18, 18, 18), -1)
        cv2.addWeighted(ust_katman, 0.75, cizim, 0.25, 0, cizim)

        # 1. Satır: Başlık, Kare Bilgisi, YKİ ve Anlık FPS
        toplam_str = f"/{kamera.toplam_kare}" if kamera.toplam_kare > 0 else " (Canli)"
        satir1_sol = (
            f"ABB Akilli Yol | Kare:{kamera.kare_no}{toplam_str} | YKI:{yki_puan}/100 ({yki_seviye})"
        )
        satir1_sag = f"FPS: {kamera.anlik_fps:.1f}"

        cv2.putText(
            cizim,
            satir1_sol,
            (10, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.50,
            (0, 255, 180),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            cizim,
            satir1_sag,
            (max(10, w - 115), 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (0, 230, 255),
            2,
            cv2.LINE_AA,
        )

        # 2. Satır: Tekil Hasar, Aktif Takip, Şiddet Özeti ve Bütçe
        ozet = raporlayici.rapor_ozeti()
        dagilim = ozet["siddet_dagilimi"]
        maliyet_tl = int(round(ozet.get("maliyet_ozeti", {}).get("toplam_tahmini_maliyet_tl", 0)))
        onayli_aktif = sum(1 for tk in motor.aktif_takipler.values() if tk.get("onaylandi"))
        satir2 = (
            f"Hasar: {ozet['toplam_kayit']} | "
            f"Aktif: {onayli_aktif} | "
            f"Siddet [K:{dagilim.get('Kucuk', 0)} O:{dagilim.get('Orta', 0)} B:{dagilim.get('Buyuk', 0)}] | "
            f"Butce: ~{maliyet_tl} TL"
        )
        cv2.putText(
            cizim,
            satir2,
            (10, 46),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )

        return cizim

    def calistir(self):
        """
        Ana tespit döngüsünü çalıştırır ve çalışma sonunda özet istatistikleri döndürür.
        """
        baslangic_zamani = time.perf_counter()
        pencere_adi = "ABB Akilli Yol - Gercek Zamanli Hasar Tespit Sistemi"

        print("=" * 76)
        print("ABB YOL - KAMERADAN YOL HASAR TESPİT SİSTEMİ BAŞLATILIYOR")
        print("=" * 76)

        if self.web_panel_aktif and self._web_sunucu is None:
            try:
                self._web_sunucu, self._web_url = arka_planda_web_panel_baslat(
                    port=self.web_port, tarayici_ac=False
                )
            except OSError as exc:
                print(f"[UYARI] Arka plan web paneli başlatılamadı ({exc}).")

        self.saglik_izleyici.log_yaz(f"Sistem başlatıldı. Kaynak: {self.kamera.kaynak}")
        son_yki_puan = 88
        son_yki_seviye = "Cok Iyi"

        with self.kamera as ky:
            kaynak_bilgi = ky.bilgi_ozeti()
            print(f"[KAYNAK]      : {kaynak_bilgi['kaynak']} ({'Canlı Kamera' if ky.canli_mi else 'Video Dosyası'})")
            print(f"[ÇÖZÜNÜRLÜK]  : {kaynak_bilgi['cozunurluk']} @ {kaynak_bilgi['kaynak_fps']} FPS")
            print(f"[MODEL]       : {self.motor.model_yolu}")
            print(f"[PARAMETRELER]: conf={self.motor.guven_esigi}, iou={self.motor.iou_esigi}, roi_ust={self.motor.yol_ust_sinir_orani}")
            print(f"[MOD]         : {'Headless (Arayüzsüz)' if self.headless else 'Canlı Ekran (GUI)'}{' | Döngü (7/24)' if self.dongu else ''}")
            if self._web_url:
                print(f"[WEB MERKEZİ] : {self._web_url} (Canlı Yayın & Harita Aktif)")
            if self.video_cikti_yolu:
                print(f"[VİDEO KAYIT] : {self.video_cikti_yolu}")
            print(f"[RAPORLAR]    : JSON    -> {self.raporlayici.json_yolu}")
            print(f"                CSV     -> {self.raporlayici.csv_yolu}")
            print(f"                GeoJSON -> {self.raporlayici.cbs_aktarici.geojson_yolu}")
            print("-" * 76)

            if self.video_cikti_yolu:
                self._video_yazici_baslat(ky.genislik, ky.yukseklik, ky.kaynak_fps)

            try:
                while True:
                    if self.max_kare is not None and ky.kare_no >= self.max_kare:
                        break

                    ret, kare = ky.kare_oku()
                    if not ret or kare is None:
                        break

                    # Görüntü işleme gerekiyorsa (GUI, video kaydı veya canlı web paneli açıksa) çizim yap
                    gorsel_gerekli = (
                        (not self.headless)
                        or (self.video_yazici is not None)
                        or self.web_panel_aktif
                    )
                    try:
                        sonuc = self.motor.kare_isle(kare, kare_no=ky.kare_no, cizim_yap=gorsel_gerekli)
                    except Exception as exc:
                        self.saglik_izleyici.kurtarma_sayisi += 1
                        self.saglik_izleyici.log_yaz(f"Kare #{ky.kare_no} işleme hatası kurtarıldı: {exc}", "UYARI")
                        continue

                    son_yki_puan = sonuc.get("yki_puan", 88)
                    son_yki_seviye = sonuc.get("yki_seviye", "Iyi")

                    # Yeni tespit edilen tekil hasarları raporla ve kanıt fotoğrafı kaydet
                    if sonuc["yeni_hasarlar"]:
                        kaydedilenler = self.raporlayici.yeni_hasarlari_isle(kare, sonuc["yeni_hasarlar"])
                        for k in kaydedilenler:
                            muh = k.get("muhendislik", {})
                            print(
                                f"  [HASAR #{k['id']:02d}] Kare: {k['kare_no']:4d} | "
                                f"Şiddet: {k['siddet']:5s} | Güven: {k['guven']} | "
                                f"Alan: {muh.get('alan_m2', 0)}m² (~{int(muh.get('tahmini_maliyet_tl', 0))} TL) | "
                                f"GPS: ({k['gps']['enlem']}, {k['gps']['boylam']}) | "
                                f"Kanıt: {k['kanit_dosyasi']}"
                            )

                    # Kameraya yaklaşan mevcut hasarların kanıt fotoğrafını ve şiddetini güncelle
                    if sonuc.get("guncellenen_hasarlar"):
                        self.raporlayici.guncellenen_hasarlari_isle(kare, sonuc["guncellenen_hasarlar"])

                    # Kritik ('Buyuk') hasarlar için operatör alarm kontrolü
                    tum_olaylar = (sonuc.get("yeni_hasarlar") or []) + (sonuc.get("guncellenen_hasarlar") or [])
                    if tum_olaylar:
                        self.alarm_sistemi.kontrol_et_ve_tetikle(tum_olaylar, ky.kare_no)

                    anlik_telemetri = self.raporlayici.telemetri_uret(kare_no=ky.kare_no)
                    self.saglik_izleyici.durum_guncelle(
                        islenen_kare=self.motor.islenen_kare_sayisi,
                        anlik_fps=ky.anlik_fps,
                        toplam_hasar=len(self.raporlayici.kayitlar),
                        aktif_takip=sonuc.get("aktif_takip_sayisi", 0),
                        yki_puan=son_yki_puan,
                        yki_seviye=son_yki_seviye,
                        aktif_bulvar=anlik_telemetri.get("konum_aciklama"),
                        hiz_kmh=anlik_telemetri.get("hiz_kmh"),
                    )

                    if gorsel_gerekli:
                        panel_kare = self.bilgi_paneli_ciz(
                            sonuc["cizimli_kare"],
                            ky,
                            self.motor,
                            self.raporlayici,
                            yki_puan=son_yki_puan,
                            yki_seviye=son_yki_seviye,
                        )
                        panel_kare = self.alarm_sistemi.alarm_seridi_ciz(panel_kare, ky.kare_no)
                        CanliYayinTamponu.kare_guncelle(panel_kare, {"kare_no": ky.kare_no})

                        if self.video_yazici is not None:
                            self.video_yazici.write(panel_kare)

                        if not self.headless:
                            try:
                                cv2.imshow(pencere_adi, panel_kare)
                                if cv2.waitKey(ky.bekleme_suresi_ms) & 0xFF == ord("q"):
                                    print("\n[BİLGİ] Kullanıcı 'q' tuşu ile işlemi sonlandırdı.")
                                    break
                            except cv2.error:
                                print("[UYARI] Grafik arayüz (GUI) kullanılamıyor, headless moda geçildi.")
                                self.headless = True

            except KeyboardInterrupt:
                print("\n[BİLGİ] İşlem kullanıcı tarafından (Ctrl+C) durduruldu.")
            finally:
                if self.video_yazici is not None:
                    self.video_yazici.release()
                    self.video_yazici = None
                if not self.headless:
                    try:
                        cv2.destroyAllWindows()
                    except cv2.error:
                        pass
                if self._web_sunucu is not None:
                    try:
                        self._web_sunucu.shutdown()
                        self._web_sunucu.server_close()
                    except Exception:
                        pass
                    self._web_sunucu = None

        toplam_sure = max(0.001, time.perf_counter() - baslangic_zamani)
        motor_ozet = self.motor.istatistik_ozeti()
        rapor_ozet = self.raporlayici.rapor_ozeti()
        cbs_sonuc = self.raporlayici.cbs_aktarici.tumunu_disa_aktar(self.raporlayici.kayitlar)
        kurumsal_html_yolu = self.kurumsal_rapor.rapor_olustur(once_senkronize_et=False)
        ortalama_fps = round(motor_ozet["islenen_kare_sayisi"] / toplam_sure, 2)

        self.saglik_izleyici.durum_guncelle(
            islenen_kare=motor_ozet["islenen_kare_sayisi"],
            anlik_fps=ortalama_fps,
            toplam_hasar=rapor_ozet["toplam_kayit"],
            aktif_takip=0,
            yki_puan=son_yki_puan,
            yki_seviye=son_yki_seviye,
            zorla_kaydet=True,
        )
        self.saglik_izleyici.log_yaz(
            f"Çalışma tamamlandı: {motor_ozet['islenen_kare_sayisi']} kare, {rapor_ozet['toplam_kayit']} tekil hasar."
        )

        maliyet_ozeti = rapor_ozet.get("maliyet_ozeti", {})
        genel_ozet = {
            "kaynak": str(self.kamera.kaynak),
            "model_yolu": motor_ozet["model_yolu"],
            "islenen_kare_sayisi": motor_ozet["islenen_kare_sayisi"],
            "gecen_sure_sn": round(toplam_sure, 2),
            "ortalama_fps": ortalama_fps,
            "toplam_ham_tespit": motor_ozet["toplam_ham_tespit"],
            "elenen_roi_sayisi": motor_ozet["elenen_roi_sayisi"],
            "elenen_boyut_sayisi": motor_ozet["elenen_boyut_sayisi"],
            "toplam_tekil_hasar": rapor_ozet["toplam_kayit"],
            "ortalama_guven": rapor_ozet["ortalama_guven"],
            "siddet_dagilimi": rapor_ozet["siddet_dagilimi"],
            "maliyet_ozeti": maliyet_ozeti,
            "yki_puan": son_yki_puan,
            "yki_seviye": son_yki_seviye,
            "json_rapor_yolu": rapor_ozet["json_rapor_yolu"],
            "csv_rapor_yolu": rapor_ozet["csv_rapor_yolu"],
            "geojson_rapor_yolu": cbs_sonuc["geojson_yolu"],
            "kml_rapor_yolu": cbs_sonuc["kml_yolu"],
            "kanitlar_dizini": rapor_ozet["kanitlar_dizini"],
            "video_cikti_yolu": self.video_cikti_yolu,
        }

        print("-" * 76)
        print(f"[TAMAMLANDI] İşlenen Kare       : {genel_ozet['islenen_kare_sayisi']} kare ({genel_ozet['gecen_sure_sn']} sn)")
        print(f"[PERFORMANS] Ortalama Hız       : {genel_ozet['ortalama_fps']} FPS | YKİ: {son_yki_puan}/100 ({son_yki_seviye})")
        print(f"[FİLTRE]     Ham Tespit: {genel_ozet['toplam_ham_tespit']} | ROI Elenen: {genel_ozet['elenen_roi_sayisi']} | Boyut Elenen: {genel_ozet['elenen_boyut_sayisi']}")
        print(f"[SONUÇ]      Toplam Tekil Hasar : {genel_ozet['toplam_tekil_hasar']} (Ort. Güven: {genel_ozet['ortalama_guven']})")
        print(f"[ŞİDDET]     Dağılım            : {genel_ozet['siddet_dagilimi']}")
        print(f"[MÜHENDİSLİK] Alan: {maliyet_ozeti.get('toplam_onaranacak_alan_m2', 0)} m² | Asfalt: {maliyet_ozeti.get('toplam_gereken_asfalt_kg', 0)} kg | Bütçe: {maliyet_ozeti.get('toplam_tahmini_maliyet_tl', 0):,.2f} TL")
        print(f"[ÇIKTILAR]   JSON Raporu        : {genel_ozet['json_rapor_yolu']}")
        print(f"             CSV Raporu         : {genel_ozet['csv_rapor_yolu']}")
        print(f"             CBS GeoJSON        : {genel_ozet['geojson_rapor_yolu']}")
        print(f"             Google Earth KML   : {genel_ozet['kml_rapor_yolu']}")
        print(f"             SQLite Veritabanı  : {self.raporlayici.veritabani.db_yolu}")
        print(f"             Kurumsal HTML/PDF  : {kurumsal_html_yolu}")
        print(f"             Kanıt Klasörü      : {genel_ozet['kanitlar_dizini']}")
        if self.video_cikti_yolu:
            print(f"             İşlenmiş Video     : {self.video_cikti_yolu}")
        print("=" * 76)

        return genel_ozet


def argumanlari_cozumle(argv=None):
    """Komut satırı argümanlarını (CLI) ayrıştırır."""
    parser = argparse.ArgumentParser(
        description="ABB Yol - Kameradan ve Videodan Gerçek Zamanlı Yol Hasar Tespit Sistemi"
    )
    parser.add_argument(
        "--kaynak",
        default=None,
        help="Kamera ID (0, 1), RTSP/HTTP URL veya video dosya yolu (varsayılan: videoplayback.mp4)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Kullanılacak YOLOv8 model dosyası (.pt) yolu (varsayılan: sikikai.pt)",
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=config.GUVEN_ESIGI,
        help=f"Minimum güven eşiği (varsayılan: {config.GUVEN_ESIGI})",
    )
    parser.add_argument(
        "--iou",
        type=float,
        default=config.IOU_ESIGI,
        help=f"NMS IoU eşiği (varsayılan: {config.IOU_ESIGI})",
    )
    parser.add_argument(
        "--roi",
        type=float,
        default=config.YOL_UST_SINIR_ORANI,
        help=f"Yol üst sınır ROI oranı (varsayılan: {config.YOL_UST_SINIR_ORANI})",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Pencere açmadan (arayüzsüz / arka plan modunda) çalıştır",
    )
    parser.add_argument(
        "--kaydet-video",
        nargs="?",
        const="islenmis_yol_tespit.mp4",
        default=None,
        help="İşlenmiş görüntüyü ciktilar/ klasörüne MP4 olarak kaydet (isteğe bağlı dosya adı verilebilir)",
    )
    parser.add_argument(
        "--max-kare",
        "--maks-kare",
        dest="max_kare",
        type=int,
        default=None,
        help="İşlenecek maksimum kare sayısı (belirtilmezse tüm kaynak taranır)",
    )
    parser.add_argument(
        "--dongu",
        action="store_true",
        help="Video dosyası bittiğinde başa sararak 7/24 kesintisiz çalıştır",
    )
    parser.add_argument(
        "--web-panel",
        action="store_true",
        help="Tespit motoru çalışırken arka planda Canlı Web Kontrol Merkezini (http://127.0.0.1:8080) başlat",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=config.WEB_PANEL_PORT,
        help=f"Web panel portu (varsayılan: {config.WEB_PANEL_PORT})",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = argumanlari_cozumle(argv)
    sistem = YolHasarTespitSistemi(
        kaynak=args.kaynak,
        model_yolu=args.model,
        guven_esigi=args.conf,
        iou_esigi=args.iou,
        yol_ust_sinir_orani=args.roi,
        headless=args.headless,
        kaydet_video=args.kaydet_video,
        max_kare=args.max_kare,
        dongu=args.dongu,
        web_panel=args.web_panel,
        web_port=args.port,
    )
    return sistem.calistir()


if __name__ == "__main__":
    main()
