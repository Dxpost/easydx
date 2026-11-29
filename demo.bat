@echo off
title EasyDX - DEMO (zonder dongle)
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" set PY=python
%PY% ontvanger.py --demo
if errorlevel 1 pause
