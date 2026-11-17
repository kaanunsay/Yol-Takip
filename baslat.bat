@echo off
chcp 65001 >nul
title ABB Akilli Yol Hasar Tespit Sistemi - Kontrol Menusu
cd /d "%~dp0"

:MENU
cls
echo ============================================================================
echo        ANKARA BUYUKSEHIR BELEDIYESI - AKILLI YOL HASAR TESPIT SISTEMI
echo ============================================================================
echo.
echo   [1] Video Kaynagindan Canli Tespit Baslat (GUI Ekranli)
echo   [2] Bilgisayar Kamerasindan (Webcam ID: 0) Canli Tespit Baslat
echo   [3] Web Kontrol Merkezi ve CBS Harita Panelini Baslat (http://127.0.0.1:8080)
echo   [4] 7/24 Kesintisiz Mod: Tespit Motoru + Web Kontrol Merkezi Birlikte Baslat
echo   [5] Kurumsal Saha, Muhendislik ve Is Emri Raporu Uret ve Ac (HTML / PDF)
echo   [6] Arka Planda (Headless) Tam Video Analizi, CBS (GeoJSON/KML) ve MP4 Kaydi
echo   [7] Sistem Dogrulama ve Kapsamli Otomatik Test Paketini Calistir
echo   [0] Cikis
echo.
echo ============================================================================
set /p secim="Seciminizi girin (0-7): "

if "%secim%"=="1" (
    py final_tespit.py
    pause
    goto MENU
)
if "%secim%"=="2" (
    py final_tespit.py --kaynak 0 --web-panel
    pause
    goto MENU
)
if "%secim%"=="3" (
    py web_panel.py --tarayici-ac
    pause
    goto MENU
)
if "%secim%"=="4" (
    start "" "http://127.0.0.1:8080"
    py final_tespit.py --dongu --web-panel
    pause
    goto MENU
)
if "%secim%"=="5" (
    py kurumsal_rapor.py
    start "" "raporlar\kurumsal_saha_raporu.html"
    pause
    goto MENU
)
if "%secim%"=="6" (
    py final_tespit.py --headless --kaydet-video
    pause
    goto MENU
)
if "%secim%"=="7" (
    py test_sistem.py
    pause
    goto MENU
)
if "%secim%"=="0" exit /b 0
goto MENU
