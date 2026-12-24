@echo off
title EasyDX - publieke versie bouwen
cd /d "%~dp0"
echo ============================================================
echo   EasyDX - versie voor iedereen bouwen
echo   (geen naam, plaats of vervaldatum ingebouwd: die stelt
echo    de gebruiker zelf in bij de eerste start)
echo ============================================================
echo.

set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo Python niet gevonden.
  pause
  exit /b 1
)

if exist tester_cfg.py (
  echo LET OP: hier staat een tester_cfg.py. Die hoort NIET in de publieke versie.
  echo Gooi hem weg en start dit bestand opnieuw.
  pause
  exit /b 1
)

rem --- dongle-driver uit je eigen ontvanger overnemen ---
if not exist "driver\rtlsdr.dll" (
  if exist "C:\DXOntvanger\driver\rtlsdr.dll" (
    copy /y "C:\DXOntvanger\driver\*.dll" "driver\" >nul
    echo Driver overgenomen uit C:\DXOntvanger\driver
  ) else (
    echo LET OP: driver\rtlsdr.dll niet gevonden. Kopieer rtlsdr.dll, msvcr100.dll en
    echo pthreadVC2.dll uit C:\DXOntvanger\driver naar de map driver hiernaast.
    pause
    exit /b 1
  )
)

rem --- Zadig (dongle-driver) moet in deze map staan ---
if not exist "zadig.exe" (
  for %%f in (zadig-*.exe) do copy /y "%%f" zadig.exe >nul
)
if not exist "zadig.exe" (
  echo LET OP: Zadig staat niet in deze map.
  echo Download Zadig van https://zadig.akeo.ie  (bovenaan: Zadig 2.x^)
  echo en zet het bestand in deze map:
  echo   %~dp0
  echo Start daarna dit bestand opnieuw.
  pause
  exit /b 1
)

echo Onderdelen installeren (eenmalig, duurt even)...
%PY% -m pip install --upgrade pip >nul
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fout

echo.
echo Programma bouwen... (een paar minuten)
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
%PY% echtheid.py --stempel
%PY% -m PyInstaller --noconfirm --clean --onedir --console --name EasyDX ^
  --add-data "web;web" --add-data "driver;driver" --add-data "dab_demo.aac;." --add-data "stations.json;." --add-data "echtheid_status.json;." ^
  --hidden-import eigen --hidden-import geluid2 --hidden-import rtty --hidden-import atis --hidden-import luchtvaart --hidden-import geluidwissel --hidden-import ais --hidden-import navtex --hidden-import serial --hidden-import serial.tools.list_ports --exclude-module pkg_resources --exclude-module tester_cfg --collect-all imageio_ffmpeg --collect-all sounddevice ^
  ontvanger.py
if errorlevel 1 goto fout

rem --- extra bestanden voor de gebruiker ---
copy /y HANDLEIDING.txt dist\EasyDX\ >nul
copy /y LICENTIE.txt dist\EasyDX\ >nul
copy /y MANUAL.txt dist\EasyDX\ >nul
copy /y LICENSE.txt dist\EasyDX\ >nul
copy /y "Facebookgroep EasyDX.url" dist\EasyDX\ >nul
mkdir dist\EasyDX\Dongle-driver
copy /y zadig.exe dist\EasyDX\Dongle-driver\ >nul
copy /y RTL-SDR_dongle.cfg dist\EasyDX\Dongle-driver\ >nul
copy /y zadig.ini dist\EasyDX\Dongle-driver\ >nul
(
  echo @echo off
  echo cd /d "%%~dp0"
  echo EasyDX.exe --demo
) > dist\EasyDX\Demo_zonder_dongle.bat
copy /y dist\EasyDX\Demo_zonder_dongle.bat dist\EasyDX\Demo_without_dongle.bat >nul

echo Zip maken...
if exist EasyDX_Windows.zip del EasyDX_Windows.zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\EasyDX' -DestinationPath 'EasyDX_Windows.zip'"
if errorlevel 1 goto fout

echo.
echo ============================================================
echo  KLAAR!  EasyDX_Windows.zip staat in deze map.
echo  Probeer hem eerst zelf in een LEGE map (bijv. C:\EasyDX_proef):
echo  uitpakken, Demo_zonder_dongle.bat starten, het welkomstvenster
echo  invullen. Sluit eerst je eigen ontvanger.
echo  Nog NIET openbaar verspreiden: zie EERST LEZEN.txt.
echo ============================================================
explorer .
pause
exit /b 0

:fout
echo.
echo Er ging iets mis. Maak een foto van dit venster en stuur hem naar Claude.
pause
exit /b 1
