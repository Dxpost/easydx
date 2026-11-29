@echo off
title EasyDX - installeren
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo Python is niet gevonden. Installeer eerst Python van https://www.python.org/downloads/
  echo Zet bij de installatie het vinkje aan bij "Add python.exe to PATH".
  echo Python not found. First install Python from https://www.python.org/downloads/
  echo During installation tick "Add python.exe to PATH".
  pause
  exit /b 1
)
echo Benodigde onderdelen installeren... / Installing required components...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Er ging iets mis bij het installeren. Maak een foto van dit venster.
  echo Something went wrong during installation. Take a picture of this window.
  pause
  exit /b 1
)
if not exist "driver\rtlsdr.dll" (
  echo.
  echo LET OP: driver\rtlsdr.dll ontbreekt nog. Zie LEESMIJ.txt, stap 3.
  echo NOTE: driver\rtlsdr.dll is still missing. See LEESMIJ.txt, step 3.
)
echo.
echo Klaar! Start de ontvanger met start.bat
echo Done! Start the receiver with start.bat
pause
