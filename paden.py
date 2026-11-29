"""Waar staan de bestanden?

- BASIS: map voor eigen bestanden (instellingen, geheugens, logboeken, opnames).
  Normaal de programmamap; in de .exe-versie de map naast het .exe-bestand.
- BRON:  meegeleverde bestanden (web, driver, demo). In de .exe-versie zitten
  die ingepakt bij het programma.
"""
import os
import sys

if getattr(sys, "frozen", False):
    BASIS = os.path.dirname(os.path.abspath(sys.executable))
    BRON = getattr(sys, "_MEIPASS", BASIS)
else:
    BASIS = BRON = os.path.dirname(os.path.abspath(__file__))
