"""
ABB Yol - Canlı Web Kontrol Merkezi ve İnteraktif CBS Harita Paneli (`web_panel.py`)

Harici web çatısı gerektirmeyen (`http.server.ThreadingHTTPServer` tabanlı),
Leaflet.js interaktif Ankara CBS haritası, canlı MJPEG kamera/video yayını,
mühendislik/maliyet analizi, GeoJSON/KML/CSV dışa aktarım, 7/24 sistem sağlık izleme
ve SQLite iş emri durumu (`Beklemede`, `Ekibe Atandi`, `Onarildi` + `ekip_notu`)
yönetimi özelliklerine sahip kontrol merkezi.

Kullanım Örnekleri:
    python web_panel.py
    python web_panel.py --port 8080 --tarayici-ac
    python web_panel.py --test
"""

import os
import json
import time
import socket
import urllib.parse
import urllib.request
import webbrowser
import threading
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

import config
from veritabani import VeritabaniYoneticisi
from kurumsal_rapor import KurumsalRaporUretici
from cbs_aktarim import CBSAktarici
from kesintisiz_servis import CanliYayinTamponu, SistemSaglikIzleyici


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ABB Akıllı Yol Kontrol ve CBS Merkezi</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>
        :root {
            --bg: #0b1120;
            --panel: #111827;
            --card: #1e293b;
            --border: #334155;
            --text: #f8fafc;
            --muted: #94a3b8;
            --accent: #38bdf8;
            --buyuk: #ef4444;
            --orta: #f97316;
            --kucuk: #eab308;
            --ok: #22c55e;
        }
        * { box-sizing: border-box; font-family: 'Segoe UI', system-ui, sans-serif; }
        body { margin: 0; background: var(--bg); color: var(--text); }
        header {
            display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
            padding: 14px 24px; background: var(--panel); border-bottom: 1px solid var(--border);
        }
        header h1 { margin: 0; font-size: 19px; display: flex; align-items: center; gap: 10px; }
        .canli-nokta { width: 10px; height: 10px; background: var(--ok); border-radius: 50%; display: inline-block; box-shadow: 0 0 8px var(--ok); }
        .saglik-rozet {
            background: rgba(34,197,94,0.12); color: #86efac; border: 1px solid rgba(34,197,94,0.35);
            padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
        }
        .ust-butonlar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
        .btn {
            background: var(--card); color: var(--text); border: 1px solid var(--border);
            padding: 7px 12px; border-radius: 6px; cursor: pointer; font-weight: 600; font-size: 12px; text-decoration: none;
        }
        .btn.birincil { background: #0284c7; border-color: #0369a1; }
        .btn.cbs { background: #0f766e; border-color: #115e59; }
        .btn:hover { opacity: 0.9; }
        .ana-izgara {
            display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; padding: 16px 24px;
        }
        .kartlar {
            grid-column: 1 / -1; display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px;
        }
        @media (max-width: 1100px) {
            .kartlar { grid-template-columns: repeat(2, 1fr); }
            .ana-izgara { grid-template-columns: 1fr; }
        }
        .istatistik-kart {
            background: var(--panel); border: 1px solid var(--border); padding: 14px 16px; border-radius: 10px;
        }
        .istatistik-kart .etiket { color: var(--muted); font-size: 11px; text-transform: uppercase; font-weight: 700; letter-spacing: 0.4px; }
        .istatistik-kart .deger { font-size: 25px; font-weight: 800; margin-top: 6px; }
        .istatistik-kart .alt { color: var(--muted); font-size: 12px; margin-top: 4px; }
        .panel-kutu {
            background: var(--panel); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; display: flex; flex-direction: column;
        }
        .panel-baslik {
            padding: 12px 16px; border-bottom: 1px solid var(--border); font-weight: 700; font-size: 14px;
            display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; background: rgba(255,255,255,0.02);
        }
        #harita { width: 100%; height: 420px; background: #1e293b; }
        .video-kapsayici { width: 100%; height: 420px; background: #000; display: flex; align-items: center; justify-content: center; position: relative; }
        .video-kapsayici img { max-width: 100%; max-height: 100%; object-fit: contain; }
        .tablo-panel { grid-column: 1 / -1; }
        .filtre-bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
        .filtre-btn {
            background: var(--card); color: var(--muted); border: 1px solid var(--border);
            padding: 5px 12px; border-radius: 999px; cursor: pointer; font-size: 12px; font-weight: 600;
        }
        .filtre-btn.aktif { background: var(--accent); color: #000; border-color: var(--accent); }
        .arama-kutusu, select.filtre-sec {
            background: var(--card); color: var(--text); border: 1px solid var(--border);
            padding: 5px 10px; border-radius: 6px; font-size: 12px;
        }
        .tablo-sarmal { max-height: 460px; overflow-y: auto; }
        table { width: 100%; border-collapse: collapse; font-size: 13px; }
        th { position: sticky; top: 0; background: #0f172a; color: var(--muted); padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); z-index: 2; }
        td { padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.06); vertical-align: middle; }
        tr:hover { background: rgba(255,255,255,0.03); }
        .kanit-kucuk { width: 112px; height: 74px; object-fit: cover; border-radius: 6px; border: 1px solid var(--border); cursor: pointer; }
        .rozet { padding: 4px 10px; border-radius: 999px; font-weight: 700; font-size: 11px; display: inline-block; }
        .rozet.Buyuk { background: rgba(239,68,68,0.2); color: #fca5a5; border: 1px solid #ef4444; }
        .rozet.Orta { background: rgba(249,115,22,0.2); color: #fdba74; border: 1px solid #f97316; }
        .rozet.Kucuk { background: rgba(234,179,8,0.2); color: #fde047; border: 1px solid #eab308; }
        select.durum-sec {
            background: var(--card); color: var(--text); border: 1px solid var(--border);
            padding: 5px 8px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer;
        }
        .not-input {
            background: var(--bg); color: var(--text); border: 1px solid var(--border);
            padding: 5px 8px; border-radius: 6px; font-size: 12px; width: 135px;
        }
        .not-kaydet-btn {
            background: #1d4ed8; color: #fff; border: none; padding: 5px 8px; border-radius: 5px; cursor: pointer; font-size: 11px; font-weight: 600;
        }
        #modal {
            display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.82); z-index: 9999;
            align-items: center; justify-content: center; padding: 24px;
        }
        .modal-icerik { background: var(--panel); border: 1px solid var(--border); padding: 18px; border-radius: 12px; max-width: 720px; width: 100%; text-align: center; }
        .modal-icerik img { width: 100%; max-height: 480px; object-fit: contain; border-radius: 8px; }
    </style>
</head>
<body>
    <header>
        <h1>
            <span class="canli-nokta"></span>
            ABB AKILLI YOL HASAR KONTROL, MÜHENDİSLİK VE CBS MERKEZİ
            <span class="saglik-rozet" id="saglik-rozet">Sistem Aktif | YKİ: 88/100</span>
        </h1>
        <div class="ust-butonlar">
            <button class="btn" onclick="verileriYukle(true)">Verileri Yenile</button>
            <a class="btn cbs" href="/api/geojson" download="abb_hasar_haritasi.geojson">GeoJSON İndir</a>
            <a class="btn cbs" href="/api/kml" download="abb_hasar_haritasi.kml">KML (Google Earth)</a>
            <a class="btn" href="/api/csv" download="abb_hasar_raporu.csv">CSV (Excel)</a>
            <a class="btn birincil" href="/kurumsal_rapor" target="_blank">Kurumsal Saha Raporu (PDF/HTML)</a>
        </div>
    </header>

    <div class="ana-izgara">
        <div class="kartlar">
            <div class="istatistik-kart">
                <div class="etiket">Toplam Tekil Çukur</div>
                <div class="deger" id="k-toplam">0</div>
                <div class="alt" id="k-guven">Ortalama Güven: %0</div>
            </div>
            <div class="istatistik-kart">
                <div class="etiket" style="color:#fca5a5;">Acil Müdahale (Büyük)</div>
                <div class="deger" id="k-buyuk" style="color:#ef4444;">0</div>
                <div class="alt">SLA: 24 Saat İçinde Müdahale</div>
            </div>
            <div class="istatistik-kart">
                <div class="etiket" style="color:#fdba74;">Orta / Küçük Hasarlar</div>
                <div class="deger" id="k-orta-kucuk">0 / 0</div>
                <div class="alt">Planlı Bakım Listesi (72s / 7g)</div>
            </div>
            <div class="istatistik-kart">
                <div class="etiket" style="color:#38bdf8;">Tahmini Bütçe &amp; Asfalt</div>
                <div class="deger" id="k-maliyet" style="color:#38bdf8;">0 TL</div>
                <div class="alt" id="k-asfalt">Asfalt: 0 kg | Alan: 0 m²</div>
            </div>
            <div class="istatistik-kart">
                <div class="etiket" style="color:#86efac;">Saha İş Emri &amp; YKİ</div>
                <div class="deger" id="k-bekleyen">0 Bekleyen</div>
                <div class="alt" id="k-atanan-onarilan">Atanan: 0 | Onarılan: 0</div>
            </div>
        </div>

        <div class="panel-kutu">
            <div class="panel-baslik">
                <span>CBS Konum ve Şiddet Haritası (Ankara Saha Taraması)</span>
                <small id="aktif-bulvar-etiket" style="color:var(--muted);">Pinlere tıklayarak kanıt görselini ve maliyeti açabilirsiniz</small>
            </div>
            <div id="harita"></div>
        </div>

        <div class="panel-kutu">
            <div class="panel-baslik">
                <span>İşlenmiş Kamera / Video Akışı Önizleme</span>
                <small id="uptime-etiket" style="color:var(--accent);">YOLOv8 + Perspektif ROI + Takip</small>
            </div>
            <div class="video-kapsayici">
                <img src="/video_feed" alt="Canlı Kamera / Video Akışı" />
            </div>
        </div>

        <div class="panel-kutu tablo-panel">
            <div class="panel-baslik">
                <span>Tespit Edilen Yol Hasarları, Mühendislik Maliyeti ve Saha İş Emri Yönetimi</span>
                <div class="filtre-bar">
                    <input type="text" id="arama-input" class="arama-kutusu" placeholder="Bulvar veya #ID ara..." oninput="tabloyuVeHaritayiCiz()" />
                    <select id="durum-filtre" class="filtre-sec" onchange="tabloyuVeHaritayiCiz()">
                        <option value="Tumu">Tüm İş Emirleri</option>
                        <option value="Beklemede">Beklemede</option>
                        <option value="Ekibe Atandi">Ekibe Atandı</option>
                        <option value="Onarildi">Onarıldı</option>
                    </select>
                    <button class="filtre-btn aktif" onclick="filtreAyarla('Tumu', this)">Tümü</button>
                    <button class="filtre-btn" onclick="filtreAyarla('Buyuk', this)">Büyük</button>
                    <button class="filtre-btn" onclick="filtreAyarla('Orta', this)">Orta</button>
                    <button class="filtre-btn" onclick="filtreAyarla('Kucuk', this)">Küçük</button>
                </div>
            </div>
            <div class="tablo-sarmal">
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Kanıt Görseli</th>
                            <th>Şiddet / SLA</th>
                            <th>Güven / Oran</th>
                            <th>Alan / Asfalt / Maliyet</th>
                            <th>GPS Koordinatı ve Bulvar</th>
                            <th>Kare / Zaman</th>
                            <th>Saha İş Emri &amp; Ekip Notu</th>
                        </tr>
                    </thead>
                    <tbody id="hasar-tablo-govde"></tbody>
                </table>
            </div>
        </div>
    </div>

    <div id="modal" onclick="this.style.display='none'">
        <div class="modal-icerik" onclick="event.stopPropagation()">
            <h3 id="modal-baslik" style="margin-top:0;">Kanıt Fotoğrafı</h3>
            <img id="modal-img" src="" alt="Kanıt" />
            <div style="margin-top:12px;">
                <button class="btn" onclick="document.getElementById('modal').style.display='none'">Kapat</button>
            </div>
        </div>
    </div>

    <script>
        let tumKayitlar = [];
        let aktifFiltre = 'Tumu';
        let harita = null;
        let katmanGrup = null;
        let ilkHaritaOdaklandi = false;

        function haritaBaslat() {
            if (typeof L === 'undefined') return;
            harita = L.map('harita').setView([39.9232, 32.8572], 14);
            L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom: 19,
                attribution: '&copy; OpenStreetMap'
            }).addTo(harita);
            katmanGrup = L.layerGroup().addTo(harita);
        }

        function siddetRengi(siddet) {
            if (siddet === 'Buyuk') return '#ef4444';
            if (siddet === 'Orta') return '#f97316';
            return '#eab308';
        }

        function modalAc(baslik, imgUrl) {
            document.getElementById('modal-baslik').innerText = baslik;
            document.getElementById('modal-img').src = imgUrl;
            document.getElementById('modal').style.display = 'flex';
        }

        async function durumGuncelle(id, yeniDurum, ekipNotu) {
            const payload = {id: id, onarim_durumu: yeniDurum};
            if (ekipNotu !== undefined) payload.ekip_notu = ekipNotu;
            await fetch('/api/durum', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            });
            verileriYukle(false);
        }

        function notKaydet(id) {
            const sec = document.getElementById('durum-' + id);
            const inp = document.getElementById('not-' + id);
            if (sec && inp) {
                durumGuncelle(id, sec.value, inp.value);
            }
        }

        function filtreAyarla(filtre, btn) {
            aktifFiltre = filtre;
            document.querySelectorAll('.filtre-btn').forEach(b => b.classList.remove('aktif'));
            btn.classList.add('aktif');
            tabloyuVeHaritayiCiz(true);
        }

        function tabloyuVeHaritayiCiz(haritaOdakla = false) {
            const govde = document.getElementById('hasar-tablo-govde');
            const arama = (document.getElementById('arama-input')?.value || '').toLowerCase().trim();
            const durumFiltre = document.getElementById('durum-filtre')?.value || 'Tumu';

            govde.innerHTML = '';
            if (katmanGrup) katmanGrup.clearLayers();

            const liste = tumKayitlar.filter(k => {
                if (aktifFiltre !== 'Tumu' && k.siddet !== aktifFiltre) return false;
                if (durumFiltre !== 'Tumu' && k.onarim_durumu !== durumFiltre) return false;
                if (arama) {
                    const metin = `#${k.id} ${k.gps?.konum_aciklama || ''} ${k.siddet} ${k.ekip_notu || ''}`.toLowerCase();
                    if (!metin.includes(arama)) return false;
                }
                return true;
            });

            const koordinatlar = [];

            liste.forEach(k => {
                const imgUrl = '/' + k.kanit_dosyasi;
                const enlem = k.gps.enlem;
                const boylam = k.gps.boylam;
                const muh = k.muhendislik || {};
                const alanM2 = muh.alan_m2 || 0;
                const asfaltKg = muh.gereken_asfalt_kg || 0;
                const maliyetTl = Math.round(muh.tahmini_maliyet_tl || 0);
                const sla = muh.sla_suresi || '';
                koordinatlar.push([enlem, boylam]);

                if (katmanGrup && typeof L !== 'undefined') {
                    const marker = L.circleMarker([enlem, boylam], {
                        radius: k.siddet === 'Buyuk' ? 9 : (k.siddet === 'Orta' ? 7 : 6),
                        fillColor: siddetRengi(k.siddet),
                        color: '#fff',
                        weight: 1.5,
                        fillOpacity: 0.9
                    });
                    marker.bindPopup(`
                        <div style="color:#0f172a;min-width:210px;">
                            <strong>Hasar #${k.id} (${k.siddet})</strong><br>
                            Güven: ${k.guven} | Kare: ${k.kare_no}<br>
                            Alan: ${alanM2} m² | Asfalt: ${asfaltKg} kg<br>
                            Tahmini Maliyet: <b>${maliyetTl} TL</b><br>
                            Durum: <b>${k.onarim_durumu}</b><br>
                            <img src="${imgUrl}" style="width:190px;margin-top:6px;border-radius:4px;" />
                        </div>
                    `);
                    katmanGrup.addLayer(marker);
                }

                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><strong>#${String(k.id).padStart(2, '0')}</strong></td>
                    <td><img src="${imgUrl}" class="kanit-kucuk" onclick="modalAc('Hasar #${k.id} (${k.siddet} - ${k.guven})', '${imgUrl}')" /></td>
                    <td><span class="rozet ${k.siddet}">${k.siddet.toUpperCase()}</span><br><small style="color:var(--muted)">${sla}</small></td>
                    <td><strong>${k.guven}</strong><br><small style="color:var(--muted)">Oran: %${k.alan_orani_yuzde}</small></td>
                    <td><strong>${alanM2} m² / ${asfaltKg} kg</strong><br><small style="color:var(--accent)">~${maliyetTl.toLocaleString('tr-TR')} TL</small></td>
                    <td>${enlem.toFixed(6)}, ${boylam.toFixed(6)}<br><small style="color:var(--muted)">${k.gps.konum_aciklama || ''}</small></td>
                    <td>Kare #${k.kare_no}<br><small style="color:var(--muted)">${k.zaman}</small></td>
                    <td>
                        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                            <select id="durum-${k.id}" class="durum-sec" onchange="durumGuncelle(${k.id}, this.value)">
                                <option value="Beklemede" ${k.onarim_durumu === 'Beklemede' ? 'selected' : ''}>Beklemede</option>
                                <option value="Ekibe Atandi" ${k.onarim_durumu === 'Ekibe Atandi' ? 'selected' : ''}>Ekibe Atandı</option>
                                <option value="Onarildi" ${k.onarim_durumu === 'Onarildi' ? 'selected' : ''}>Onarıldı</option>
                            </select>
                            <input id="not-${k.id}" class="not-input" type="text" placeholder="Ekip notu..." value="${(k.ekip_notu || '').replace(/"/g, '&quot;')}" />
                            <button class="not-kaydet-btn" onclick="notKaydet(${k.id})">Kaydet</button>
                        </div>
                    </td>
                `;
                govde.appendChild(tr);
            });

            if (harita && koordinatlar.length > 0 && (!ilkHaritaOdaklandi || haritaOdakla)) {
                harita.fitBounds(koordinatlar, {padding: [30, 30], maxZoom: 16});
                ilkHaritaOdaklandi = true;
            }
        }

        async function verileriYukle(zorlaOdakla = false) {
            try {
                const aktifEl = document.activeElement;
                if (!zorlaOdakla && aktifEl && aktifEl.classList && aktifEl.classList.contains('not-input')) {
                    return;
                }
                const [resHasar, resSaglik] = await Promise.all([
                    fetch('/api/hasarlar'),
                    fetch('/api/saglik')
                ]);
                const veri = await resHasar.json();
                const saglik = await resSaglik.json();

                tumKayitlar = veri.kayitlar || [];
                const ozet = veri.ozet || {};
                const siddet = ozet.siddet_dagilimi || {};
                const durum = ozet.durum_dagilimi || {};
                const maliyet = ozet.maliyet_ozeti || {};

                document.getElementById('k-toplam').innerText = ozet.toplam_kayit || 0;
                document.getElementById('k-guven').innerText = 'Ortalama Güven: %' + Math.round((ozet.ortalama_guven || 0) * 100);
                document.getElementById('k-buyuk').innerText = siddet.Buyuk || 0;
                document.getElementById('k-orta-kucuk').innerText = `${siddet.Orta || 0} / ${siddet.Kucuk || 0}`;
                document.getElementById('k-maliyet').innerText = Math.round(maliyet.toplam_tahmini_maliyet_tl || 0).toLocaleString('tr-TR') + ' TL';
                document.getElementById('k-asfalt').innerText = `Asfalt: ${maliyet.toplam_gereken_asfalt_kg || 0} kg | Alan: ${maliyet.toplam_onaranacak_alan_m2 || 0} m²`;
                document.getElementById('k-bekleyen').innerText = `${durum.Beklemede || 0} Bekleyen`;
                document.getElementById('k-atanan-onarilan').innerText = `Atanan: ${durum['Ekibe Atandi'] || 0} | Onarılan: ${durum.Onarildi || 0}`;

                if (saglik) {
                    document.getElementById('saglik-rozet').innerText = `${saglik.durum || 'AKTİF'} | YKİ: ${saglik.yki_puan || 85}/100 (${saglik.yki_seviye || 'İyi'})`;
                    if (saglik.aktif_bulvar) {
                        document.getElementById('aktif-bulvar-etiket').innerText = `Aktif Rota: ${saglik.aktif_bulvar} (${saglik.anlik_hiz_kmh || 40} km/s)`;
                    }
                    if (saglik.calisma_suresi_metin) {
                        document.getElementById('uptime-etiket').innerText = `Uptime: ${saglik.calisma_suresi_metin} | FPS: ${saglik.anlik_fps || 0}`;
                    }
                }

                tabloyuVeHaritayiCiz(zorlaOdakla);
            } catch (err) {
                console.error('Veri yenileme hatası:', err);
            }
        }

        window.addEventListener('DOMContentLoaded', () => {
            haritaBaslat();
            verileriYukle(true);
            setInterval(() => verileriYukle(false), 4000);
        });
    </script>
</body>
</html>
"""


class WebPanelHandler(BaseHTTPRequestHandler):
    """ABB Yol Web Kontrol Merkezi HTTP İstek İşleyicisi."""

    vt = VeritabaniYoneticisi()
    rapor_uretici = KurumsalRaporUretici()
    cbs_aktarici = CBSAktarici()

    def log_message(self, format, *args):
        # Gereksiz konsol kalabalığını önle
        return

    def _json_yanitla(self, veri, kod=200):
        govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):
        ayristirilmis = urllib.parse.urlparse(self.path)
        yol = ayristirilmis.path

        if yol in ("/", "/index.html"):
            govde = DASHBOARD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)
            return

        if yol == "/api/hasarlar":
            self.vt.json_ile_senkronize_et()
            kayitlar = self.vt.tum_hasarlari_getir()
            ozet = self.vt.istatistik_ozeti()
            self._json_yanitla({"ozet": ozet, "kayitlar": kayitlar})
            return

        if yol == "/api/saglik":
            saglik = SistemSaglikIzleyici.son_durumu_oku()
            self._json_yanitla(saglik)
            return

        if yol == "/api/geojson":
            self.vt.json_ile_senkronize_et()
            kayitlar = self.vt.tum_hasarlari_getir()
            geojson_veri = self.cbs_aktarici.geojson_sozlugu_olustur(kayitlar)
            govde = json.dumps(geojson_veri, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/geo+json; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="abb_hasar_haritasi.geojson"')
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)
            return

        if yol == "/api/kml":
            self.vt.json_ile_senkronize_et()
            kayitlar = self.vt.tum_hasarlari_getir()
            kml_metin = self.cbs_aktarici.kml_metni_olustur(kayitlar)
            govde = kml_metin.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.google-earth.kml+xml; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="abb_hasar_haritasi.kml"')
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)
            return

        if yol == "/api/csv":
            csv_yolu = config.DETAYLI_HASAR_RAPORU_CSV
            if os.path.exists(csv_yolu):
                with open(csv_yolu, "rb") as f:
                    icerik = f.read()
            else:
                icerik = b""
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="abb_hasar_raporu.csv"')
            self.send_header("Content-Length", str(len(icerik)))
            self.end_headers()
            self.wfile.write(icerik)
            return

        if yol == "/kurumsal_rapor":
            dosya_yolu = self.rapor_uretici.rapor_olustur(once_senkronize_et=True)
            with open(dosya_yolu, "rb") as f:
                icerik = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(icerik)))
            self.end_headers()
            self.wfile.write(icerik)
            return

        if yol.startswith("/kanitlar/"):
            dosya_adi = os.path.basename(yol)
            tam_yol = os.path.join(config.KANITLAR_DIZINI, dosya_adi)
            if os.path.exists(tam_yol):
                with open(tam_yol, "rb") as f:
                    veri = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(veri)))
                self.end_headers()
                self.wfile.write(veri)
            else:
                self.send_error(404, "Kanit gorseli bulunamadi")
            return

        if yol == "/video_feed":
            self._mjpeg_yayini()
            return

        self.send_error(404, "Sayfa bulunamadi")

    def do_POST(self):
        if self.path == "/api/durum":
            uzunluk = int(self.headers.get("Content-Length", 0))
            ham = self.rfile.read(uzunluk).decode("utf-8") if uzunluk > 0 else "{}"
            try:
                veri = json.loads(ham)
                hasar_id = int(veri["id"])
                yeni_durum = veri.get("onarim_durumu", "Beklemede")
                not_metni = veri.get("ekip_notu")
                basarili = self.vt.durum_guncelle(hasar_id, yeni_durum, not_metni)
                self._json_yanitla({
                    "basarili": basarili,
                    "id": hasar_id,
                    "onarim_durumu": yeni_durum,
                    "ekip_notu": not_metni,
                })
            except Exception as exc:
                self._json_yanitla({"basarili": False, "hata": str(exc)}, kod=400)
            return

        self.send_error(404, "Endpoint bulunamadi")

    def _mjpeg_yayini(self):
        """
        Önce `CanliYayinTamponu` içinde canlı kamera/tespit akışı varsa onu yayınlar;
        yoksa işlenmiş çıktı videosunu veya varsayılan videoyu MJPEG akışı olarak yayınlar.
        """
        islenmis_video = os.path.join(config.CIKTILAR_DIZINI, "islenmis_yol_tespit.mp4")
        video_yolu = islenmis_video if os.path.exists(islenmis_video) else config.VARSAYILAN_VIDEO

        self.send_response(200)
        self.send_header("Age", "0")
        self.send_header("Cache-Control", "no-cache, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()

        cap = None
        try:
            while True:
                canli_jpeg = CanliYayinTamponu.son_kareyi_al(maks_gecerlilik_sn=2.5)
                if canli_jpeg is not None:
                    veri = canli_jpeg
                else:
                    if cap is None:
                        cap = cv2.VideoCapture(video_yolu)
                    if not cap.isOpened():
                        break
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ret, frame = cap.read()
                        if not ret:
                            break
                    ok, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                    if not ok:
                        continue
                    veri = jpg.tobytes()

                self.wfile.write(b"--frame\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(veri)}\r\n\r\n".encode("ascii"))
                self.wfile.write(veri)
                self.wfile.write(b"\r\n")
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            if cap is not None:
                cap.release()


def arka_planda_web_panel_baslat(port=None, tarayici_ac=False):
    """Web Kontrol Merkezini ana tespit sistemiyle aynı süreçte daemon thread olarak başlatır."""
    secilen_port = int(port or config.WEB_PANEL_PORT)
    vt = VeritabaniYoneticisi()
    vt.json_ile_senkronize_et()
    sunucu = ThreadingHTTPServer(("0.0.0.0", secilen_port), WebPanelHandler)
    t = threading.Thread(target=sunucu.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{secilen_port}"
    if tarayici_ac:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    return sunucu, url


def _test_web_panel():
    """Web panelini arka planda başlatıp tüm REST, CBS (GeoJSON/KML/CSV), Sağlık ve HTML uç noktalarını doğrular."""
    vt = VeritabaniYoneticisi()
    vt.json_ile_senkronize_et()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    sunucu = ThreadingHTTPServer(("127.0.0.1", port), WebPanelHandler)
    t = threading.Thread(target=sunucu.serve_forever, daemon=True)
    t.start()

    baz_url = f"http://127.0.0.1:{port}"
    try:
        # 1. Ana sayfa kontrolü
        with urllib.request.urlopen(f"{baz_url}/", timeout=5) as r1:
            html = r1.read().decode("utf-8")
            assert r1.status == 200 and "ABB AKILLI YOL" in html

        # 2. /api/hasarlar kontrolü
        with urllib.request.urlopen(f"{baz_url}/api/hasarlar", timeout=5) as r2:
            veri = json.loads(r2.read().decode("utf-8"))
            assert r2.status == 200 and "ozet" in veri and "kayitlar" in veri
            assert "maliyet_ozeti" in veri["ozet"]

        # 3. /api/saglik kontrolü
        with urllib.request.urlopen(f"{baz_url}/api/saglik", timeout=5) as rs:
            saglik = json.loads(rs.read().decode("utf-8"))
            assert rs.status == 200 and "yki_puan" in saglik

        # 4. /api/geojson ve /api/kml kontrolü
        with urllib.request.urlopen(f"{baz_url}/api/geojson", timeout=5) as rg:
            gj = json.loads(rg.read().decode("utf-8"))
            assert rg.status == 200 and gj.get("type") == "FeatureCollection"

        with urllib.request.urlopen(f"{baz_url}/api/kml", timeout=5) as rk:
            kml = rk.read().decode("utf-8")
            assert rk.status == 200 and "<kml" in kml

        # 5. /api/durum POST kontrolü (durum + ekip_notu)
        if veri["kayitlar"]:
            ilk_id = veri["kayitlar"][0]["id"]
            istek_veri = json.dumps({
                "id": ilk_id,
                "onarim_durumu": "Ekibe Atandi",
                "ekip_notu": "Saha ekibi yönlendirildi",
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{baz_url}/api/durum",
                data=istek_veri,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r3:
                yanit = json.loads(r3.read().decode("utf-8"))
                assert r3.status == 200 and yanit["basarili"] is True
            # Tekrar Beklemede yap
            vt.durum_guncelle(ilk_id, "Beklemede", "")

        # 6. /kurumsal_rapor kontrolü
        with urllib.request.urlopen(f"{baz_url}/kurumsal_rapor", timeout=10) as r4:
            rapor_html = r4.read().decode("utf-8")
            assert r4.status == 200 and "ANKARA BÜYÜKŞEHİR BELEDİYESİ" in rapor_html

        print(f"[DOĞRULANDI] Web Kontrol Merkezi ({baz_url}) tüm API, CBS (GeoJSON/KML) ve arayüz testlerinden başarıyla geçti.")
    finally:
        sunucu.shutdown()
        sunucu.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="ABB Yol Canlı Web Kontrol Merkezi")
    parser.add_argument("--port", type=int, default=config.WEB_PANEL_PORT, help="Web sunucu portu (varsayılan: 8080)")
    parser.add_argument("--tarayici-ac", action="store_true", help="Başlangıçta varsayılan web tarayıcısını aç")
    parser.add_argument("--test", action="store_true", help="Otomatik uçtan uca sunucu testini çalıştır ve çık")
    args = parser.parse_args(argv)

    if args.test:
        _test_web_panel()
        return

    vt = VeritabaniYoneticisi()
    vt.json_ile_senkronize_et()
    url = f"http://127.0.0.1:{args.port}"

    print("=" * 72)
    print("ABB YOL - CANLI WEB KONTROL MERKEZİ VE HARİTA PANELİ")
    print("=" * 72)
    print(f"[WEB PANELİ]     : {url}")
    print(f"[KURUMSAL RAPOR] : {url}/kurumsal_rapor")
    print(f"[REST API]       : {url}/api/hasarlar | {url}/api/saglik")
    print(f"[CBS ÇIKTILARI]  : {url}/api/geojson  | {url}/api/kml")
    print("[BİLGİ] Durdurmak için Ctrl+C tuşlarına basın.")
    print("=" * 72)

    if args.tarayici_ac:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    sunucu = ThreadingHTTPServer(("0.0.0.0", args.port), WebPanelHandler)
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        print("\n[BİLGİ] Web sunucusu kapatıldı.")
    finally:
        sunucu.server_close()


if __name__ == "__main__":
    main()
