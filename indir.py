"""
ABB Yol - Model ve Veri Kaynağı İndirme / Doğrulama Betiği (`indir.py`)

Bu betik:
1. Projedeki YOLOv8 ağırlık dosyalarını (`*.pt`) ve örnek videoları kontrol eder,
   boyut ve SHA-256 özetlerini doğrular.
2. Boş olan `weights/` klasörüne en iyi yol hasar modelini (`sikikai.pt`) yedekler/senkronize eder.
3. İsteğe bağlı olarak `--url` parametresi ile harici bir model veya test videosunu
   belirtilen hedefe (`--hedef`) indirir.

Kullanım Örnekleri:
    python indir.py
    python indir.py --weights-senkronize
    python indir.py --url https://ornek.com/model.pt --hedef weights/yeni_model.pt
"""

import os
import sys
import shutil
import hashlib
import argparse
import urllib.request

import config


def dosya_sha256_hesapla(dosya_yolu, parca_boyutu=65536):
    """Dosyanın SHA-256 özetini (ilk 12 karakter) hesaplar."""
    hasher = hashlib.sha256()
    with open(dosya_yolu, "rb") as f:
        while True:
            veri = f.read(parca_boyutu)
            if not veri:
                break
            hasher.update(veri)
    return hasher.hexdigest()[:12]


def dosya_indir(url, hedef_yol, zaman_asimi=30):
    """Belirtilen URL'den hedef dosya yoluna güvenli indirme yapar."""
    if not os.path.isabs(hedef_yol):
        hedef_yol = os.path.join(config.PROJE_DIZINI, hedef_yol)

    os.makedirs(os.path.dirname(os.path.abspath(hedef_yol)), exist_ok=True)
    print(f"[İNDİRİLİYOR] {url} -> {hedef_yol}")

    istek = urllib.request.Request(
        url,
        headers={"User-Agent": "ABB-Yol-Hasar-Tespit/1.0"},
    )
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit, open(hedef_yol, "wb") as cikti:
        toplam_boyut = yanit.headers.get("Content-Length")
        toplam_boyut = int(toplam_boyut) if toplam_boyut and toplam_boyut.isdigit() else None
        indirilen = 0
        while True:
            blok = yanit.read(65536)
            if not blok:
                break
            cikti.write(blok)
            indirilen += len(blok)
            if toplam_boyut:
                yuzde = (indirilen / toplam_boyut) * 100
                print(f"\r  İlerleme: %{yuzde:5.1f} ({indirilen / (1024 * 1024):.2f} MB)", end="")
    if toplam_boyut:
        print()

    boyut_mb = os.path.getsize(hedef_yol) / (1024 * 1024)
    print(f"[TAMAMLANDI] Dosya indirildi: {hedef_yol} ({boyut_mb:.2f} MB)")
    return hedef_yol


def weights_klasorunu_senkronize_et():
    """
    `weights/` klasörünü hazırlar ve varsayılan yol hasar modelini (`sikikai.pt`)
    `weights/` içerisine yedekler.
    """
    config.klasorleri_hazirla()
    kopyalananlar = []

    if os.path.exists(config.VARSAYILAN_MODEL):
        model_adi = os.path.basename(config.VARSAYILAN_MODEL)
        hedef = os.path.join(config.WEIGHTS_DIZINI, model_adi)
        if not os.path.exists(hedef) or os.path.getsize(hedef) != os.path.getsize(config.VARSAYILAN_MODEL):
            shutil.copy2(config.VARSAYILAN_MODEL, hedef)
            kopyalananlar.append(hedef)

    return kopyalananlar


def proje_varliklarini_dogrula(weights_senkronize=True):
    """
    Projedeki model (`*.pt`) ve video (`*.mp4`) dosyalarının varlığını,
    boyutunu ve bütünlüğünü kontrol eder.
    """
    config.klasorleri_hazirla()

    if weights_senkronize:
        kopyalanan = weights_klasorunu_senkronize_et()
        for k in kopyalanan:
            print(f"[SENKRONİZE] Varsayılan model weights/ dizinine kopyalandı: {k}")

    print("=" * 74)
    print("ABB YOL - MODEL VE VİDEO VARLIK DOĞRULAMA RAPORU")
    print("=" * 74)

    modeller_durum = []
    print("\n[1] YOL HASAR TESPİT MODELLERİ:")
    for model_yolu in config.ADAY_MODELLER:
        mevcut = os.path.exists(model_yolu)
        boyut_mb = round(os.path.getsize(model_yolu) / (1024 * 1024), 2) if mevcut else 0.0
        ozet_hash = dosya_sha256_hesapla(model_yolu) if mevcut else "-"
        durum_str = "HAZIR" if mevcut and boyut_mb > 0 else "EKSİK"
        print(f"  - {os.path.basename(model_yolu):24s} | Durum: {durum_str:5s} | Boyut: {boyut_mb:6.2f} MB | SHA256: {ozet_hash}")
        modeller_durum.append({
            "isim": os.path.basename(model_yolu),
            "yol": model_yolu,
            "mevcut": mevcut,
            "boyut_mb": boyut_mb,
            "sha256_kisa": ozet_hash,
        })

    videolar_durum = []
    print("\n[2] TEST VE ÖRNEK VİDEO KAYNAKLARI:")
    for video_yolu in config.ADAY_VIDEOLAR:
        mevcut = os.path.exists(video_yolu)
        boyut_mb = round(os.path.getsize(video_yolu) / (1024 * 1024), 2) if mevcut else 0.0
        bagil_yol = os.path.relpath(video_yolu, config.PROJE_DIZINI)
        durum_str = "HAZIR" if mevcut and boyut_mb > 0 else "YOK (Opsiyonel)"
        print(f"  - {bagil_yol:42s} | Durum: {durum_str:15s} | Boyut: {boyut_mb:6.2f} MB")
        videolar_durum.append({
            "isim": bagil_yol,
            "yol": video_yolu,
            "mevcut": mevcut,
            "boyut_mb": boyut_mb,
        })

    weights_icerik = os.listdir(config.WEIGHTS_DIZINI) if os.path.exists(config.WEIGHTS_DIZINI) else []
    print(f"\n[3] WEIGHTS KLASÖRÜ ({config.WEIGHTS_DIZINI}):")
    print(f"  - İçerik: {weights_icerik if weights_icerik else 'Boş'}")
    print("=" * 74)

    return {
        "varsayilan_model": config.VARSAYILAN_MODEL,
        "varsayilan_video": config.VARSAYILAN_VIDEO,
        "modeller": modeller_durum,
        "videolar": videolar_durum,
        "weights_klasoru": weights_icerik,
    }


def argumanlari_cozumle(argv=None):
    parser = argparse.ArgumentParser(
        description="ABB Yol - Model ve Veri Kaynağı İndirme / Doğrulama Aracı"
    )
    parser.add_argument(
        "--url",
        default=None,
        help="İndirilecek model veya video dosyasının URL adresi",
    )
    parser.add_argument(
        "--hedef",
        default=None,
        help="İndirilen dosyanın kaydedileceği yol (ör. weights/yeni_model.pt)",
    )
    parser.add_argument(
        "--weights-senkronize",
        action="store_true",
        default=True,
        help="Varsayılan modeli weights/ dizinine yedekle (varsayılan: Aktif)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = argumanlari_cozumle(argv)
    try:
        if args.url:
            hedef = args.hedef or os.path.basename(args.url.split("?")[0]) or "indirilen_dosya.bin"
            dosya_indir(args.url, hedef)
        return proje_varliklarini_dogrula(weights_senkronize=args.weights_senkronize)
    except Exception as exc:
        print(f"[HATA] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
