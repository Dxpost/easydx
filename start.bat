@echo off
title EasyDX
cd /d "%~dp0"
rem controle: staat de driver er niet, dan is de zip waarschijnlijk in een verkeerde map uitgepakt
if not exist "%~dp0driver\rtlsdr.dll" (
  echo.
  echo  ============================================================
  echo   LET OP: verkeerde map?
  echo.
  echo   Deze map: %~dp0
  echo   Hier staat de driver van de dongle niet ^(driver\rtlsdr.dll^).
  echo.
  echo   Na een update: pak de zip uit naar C:\  ^(niet naar het
  echo   bureaublad of naar Downloads^), kies "vervangen" en start
  echo   C:\DXOntvanger\start.bat
  echo.
  echo   Gooi deze verkeerde map daarna weg.
  echo.
  echo   WRONG FOLDER? The dongle driver ^(driver\rtlsdr.dll^) is not here.
  echo   After an update: unzip to C:\  ^(not to the desktop or Downloads^),
  echo   choose "replace" and start C:\DXOntvanger\start.bat
  echo  ============================================================
  echo.
  echo   Toch starten? Druk een toets. Stoppen: sluit dit venster.
  echo   Start anyway? Press a key. To stop: close this window.
  pause >nul
)
rem downloadmarkering van alle bestanden weghalen (anders vraagt Windows bij elke start om bevestiging)
powershell -NoProfile -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -File | Unblock-File" >nul 2>nul
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" set PY=python
rem ontbrekende onderdelen (sinds 1.15.41: pyserial voor de rotorbesturing) vanzelf bijinstalleren
%PY% -c "import serial" >nul 2>nul || %PY% -m pip install --quiet pyserial
%PY% ontvanger.py
if errorlevel 1 pause
