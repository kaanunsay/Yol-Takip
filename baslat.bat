@echo off
chcp 65001 >nul
set PYTHONUTF8=1
title Yol Hasar Tespit Sistemi
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    echo Ilk kurulum yapiliyor, birkac dakika surebilir...
    py -m venv .venv || goto HATA
    .venv\Scripts\python.exe -m pip install -r requirements.txt || goto HATA
)
set PY=.venv\Scripts\python.exe

:MENU
cls
echo ==============================================================
echo   YOL HASAR TESPIT SISTEMI
echo ==============================================================
echo   [1] Ornek videoda tespit (pencereli)
echo   [2] Kameradan tespit + web paneli
echo   [3] Yalnizca web paneli
echo   [4] Arayuzsuz analiz + islenmis video kaydi
echo   [5] Saha raporu uret ve ac
echo   [6] Testleri calistir
echo   [0] Cikis
echo.
set secim=
set /p secim="Seciminiz: "

if "%secim%"=="1" %PY% ana_sistem.py
if "%secim%"=="2" %PY% ana_sistem.py --kaynak 0 --web-panel
if "%secim%"=="3" %PY% web_panel.py --tarayici-ac
if "%secim%"=="4" %PY% ana_sistem.py --headless --kaydet-video
if "%secim%"=="5" (
    %PY% kurumsal_rapor.py
    start "" "veri\raporlar\kurumsal_saha_raporu.html"
)
if "%secim%"=="6" %PY% test_sistem.py
if "%secim%"=="0" exit /b 0
pause
goto MENU

:HATA
echo Kurulum basarisiz. Python 3.9 veya yenisi kurulu olmali: https://www.python.org/downloads/
pause
exit /b 1
