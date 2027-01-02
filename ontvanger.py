"""
EasyDX – SDR-ontvanger voor de RTL-SDR-dongle
Stap 1: basisontvanger met frontpaneel in de browser.

Starten:  python ontvanger.py          (met de RTL-SDR Blog V4)
          python ontvanger.py --demo   (zonder dongle, kunstmatige zenders)
"""
import asyncio
import json
import os
import queue
import sys
import threading
import time
import wave
import webbrowser

from collections import deque

import numpy as np
from aiohttp import web
from scipy.signal import firwin, lfilter

import dab
import dsp
import logboek
import scan
import zenderdb
import stations
import atis
import dxlog
import waterval
import rotor
import tropo
import geluid2
import luchtvaart
import navtex
import iss
import geluidwissel
from rtlsdr_dll import RtlSdr, SdrFout, TUNERS, lijst_dongles

from paden import BASIS as HIER, BRON

try:                       # alleen in een persoonlijke testversie aanwezig
    import tester_cfg
except ImportError:
    tester_cfg = None
import eigen
import echtheid
from taal import t
import taal as taalmod
EIGEN = {"naam": eigen.paneel_naam(), "eerste_start": eigen.eerste_start()}   # bijgewerkt na EIGEN LUISTERPOST
VERSIE = "1.16.23-ISS3"                     # ook subtiel op het paneel (rechts naast het logo)
# zelf aangepast (bestanden wijken af van echtheid.json)? Dan "aangepast" achter het versienummer
ECHT, ANDERS = echtheid.controleer(BRON)
VERSIE_TOON = VERSIE if ECHT else VERSIE + " aangepast"
INSTELLINGEN = os.path.join(HIER, "instellingen.json")
ROTOR = None                       # rotorbesturing (rotor.py), gemaakt bij het starten
ISS = None                         # ISS: baangegevens, overkomsten en doppler (iss.py), gemaakt bij het starten
SSTV_MAP = os.path.join(HIER, "sstv")   # ontvangen ISS-plaatjes (Robot 36)
ISS_BW = 16000                     # filter voor het ISS (NFM ± 5 kHz zwaai)
TROPO = None                       # tropo-verwachting (tropo.py), gemaakt bij het starten
UIT2 = None                        # tweede geluidsuitgang (geluid2.py), bijv. VB-Cable voor een decoder
STATIONS = stations.Stations()     # WIE IS DIT? (stations.json) en Engelse FM-zenders op RDS-code
OPNAMES = os.path.join(HIER, "opnames")
VIDEOS = os.path.join(HIER, "video")
GEHEUGENS = os.path.join(HIER, "geheugens.json")
DABLOG = os.path.join(HIER, "dablog")
LUCHTVAART_MAP = os.path.join(HIER, "luchtvaart")   # verzamellijst luchtvaart + CSV
POORT = 8073

# naam, laag, hoog, startfrequentie, stap, standaardmode (None = AM/SAM houden)
BANDEN = [
    ("LG", 148_500, 283_500, 198_000, 9000, None),       # langegolf: onder de officiële grens van de V4 (500 kHz); werkt, maar minder gevoelig (14 dec: 225 kHz Polen hoorbaar)
    ("MG", 522_000, 1_800_000, 1_008_000, 9000, None),   # t/m 1800 kHz: veel MG-piraten zitten boven 1710
    ("160m HAM", 1_810_000, 2_000_000, 1_843_000, 100, "LSB"),
    ("120m", 2_300_000, 2_495_000, 2_390_000, 5000, None),
    ("90m", 3_200_000, 3_400_000, 3_255_000, 5000, None),
    ("80m HAM", 3_500_000, 3_800_000, 3_700_000, 100, "LSB"),
    ("75m", 3_900_000, 4_000_000, 3_955_000, 5000, None),
    ("60m", 4_750_000, 5_060_000, 4_800_000, 5000, None),
    ("60m HAM", 5_351_500, 5_366_500, 5_363_000, 100, "USB"),
    ("49m", 5_900_000, 6_200_000, 6_070_000, 5000, None),
    ("40m HAM", 7_000_000, 7_200_000, 7_100_000, 100, "LSB"),
    ("41m", 7_200_001, 7_450_000, 7_300_000, 5000, None),
    ("31m", 9_400_000, 9_900_000, 9_420_000, 5000, None),
    ("30m HAM", 10_100_000, 10_150_000, 10_120_000, 100, "CW"),
    ("25m", 11_600_000, 12_100_000, 11_720_000, 5000, None),
    ("22m", 13_570_000, 13_870_000, 13_650_000, 5000, None),
    ("20m HAM", 14_000_000, 14_350_000, 14_200_000, 100, "USB"),
    ("19m", 15_100_000, 15_800_000, 15_400_000, 5000, None),
    ("16m", 17_480_000, 17_900_000, 17_700_000, 5000, None),
    ("17m HAM", 18_068_000, 18_168_000, 18_130_000, 100, "USB"),
    ("15m HAM", 21_000_000, 21_449_999, 21_250_000, 100, "USB"),
    ("13m", 21_450_000, 21_850_000, 21_600_000, 5000, None),
    ("12m HAM", 24_890_000, 24_990_000, 24_940_000, 100, "USB"),
    ("11m", 25_670_000, 26_100_000, 25_800_000, 5000, None),
    ("CB", 26_960_000, 27_410_000, 27_185_000, 10000, "FM"),
    ("10m HAM", 28_000_000, 29_700_000, 28_500_000, 100, "USB"),
    # ---- VHF / UHF (andere antenne!) ----
    ("6m HAM", 50_000_000, 52_000_000, 50_150_000, 100, "USB"),
    ("4m HAM", 70_000_000, 70_500_000, 70_200_000, 100, "USB"),
    ("3,5m", 84_000_000, 87_499_999, 86_000_000, 100000, "WFM"),   # 84 t/m 87,4 (piraten); 87,5 hoort bij FM (1.16.20)
    ("FM", 87_500_000, 108_000_000, 88_000_000, 100000, "WFM"),
    ("LUCHTVAART", 118_000_000, 137_000_000, 118_100_000, luchtvaart.STAP, "AM"),   # 8,33 kHz-raster
    ("2m HAM", 144_000_000, 146_000_000, 145_500_000, 12500, "FM"),
    ("MARIFOON", 156_000_000, 162_025_000, 156_800_000, 25000, "FM"),
    ("DAB", 174_000_000, 240_000_000, 174_928_000, 10000, "DAB"),
    # militaire luchtvaart (UHF, AM, 25 kHz-raster; sinds 1.16.17). Na DAB in de lijst: 225-240 MHz blijft DAB
    ("MIL LUCHTVAART", 225_000_000, 400_000_000, 243_000_000, 25000, "AM"),
    ("70cm HAM", 430_000_000, 440_000_000, 432_500_000, 12500, "FM"),   # start niet in LPD (433,075-434,775)
    # LPD433 (sinds 1.16.18): ligt binnen 70cm; daar wint de kleinste band (zie band_index)
    ("LPD433", 433_075_000, 434_775_000, 433_075_000, 25000, "FM"),
    ("PMR446", 446_000_000, 446_200_000, 446_006_250, 12500, "FM"),
    # scheepvaart op LG/MG/KG (sinds 1.16.18): NAVTEX, DSC en de spraak-noodkanalen. Alleen de kanalen
    # zelf horen bij deze band (ze liggen allemaal tussen de omroepbanden in); STAP KANAAL springt ertussen
    ("SCHEEPVAART", 490_000, 16_804_500, 518_000, navtex.STAP_KANAAL, "CW"),
]
STAPPEN = [10, 100, 1000, 5000, 8333, 9000, 10000, 12500, 25000, 50000, 100000]   # 8333 = 8,33 kHz-raster (luchtvaart)
# scanner (stoppen bij signaal, verder als het wegvalt)
SCAN_BLOKKEN = 4                      # blokken (~43 ms) luisteren per kanaal
SCAN_SN_AM = 6.0                      # AM/SSB/CW: stoppen vanaf deze S/N (dB)
SCAN_SN_AM_GEVOELIG = 4.0             # idem met GEVOELIG aan (knop in het SCAN-venster)
SCAN_SN_WFM = 5.0                     # WFM: stoppen vanaf deze S/N (dB)
SCAN_SN_WFM_GEVOELIG = 3.0            # idem met GEVOELIG aan
SCAN_WACHT = 2.5                      # seconden na wegvallen signaal weer verder
SCAN_BEVESTIG = 12                    # blokken (~0,5 s): valt het signaal binnen die tijd weg, meteen door
WFM_IF = 1_000_000                    # breed IF-filter in de tuner voor WFM
# 27 MHz CB, CEPT-kanalen 1-40 (let op: 23, 24, 25 liggen niet op volgorde)
CB_KANALEN = {
    1: 26_965_000, 2: 26_975_000, 3: 26_985_000, 4: 27_005_000, 5: 27_015_000,
    6: 27_025_000, 7: 27_035_000, 8: 27_055_000, 9: 27_065_000, 10: 27_075_000,
    11: 27_085_000, 12: 27_105_000, 13: 27_115_000, 14: 27_125_000, 15: 27_135_000,
    16: 27_155_000, 17: 27_165_000, 18: 27_175_000, 19: 27_185_000, 20: 27_205_000,
    21: 27_215_000, 22: 27_225_000, 23: 27_255_000, 24: 27_235_000, 25: 27_245_000,
    26: 27_265_000, 27: 27_275_000, 28: 27_285_000, 29: 27_295_000, 30: 27_305_000,
    31: 27_315_000, 32: 27_325_000, 33: 27_335_000, 34: 27_345_000, 35: 27_355_000,
    36: 27_365_000, 37: 27_375_000, 38: 27_385_000, 39: 27_395_000, 40: 27_405_000,
}
CB_TUSSEN = {"3A": 26_995_000, "7A": 27_045_000, "11A": 27_095_000, "15A": 27_145_000, "19A": 27_195_000}


def cb_kanaal(f):
    """Kanaalnummer als je (binnen 1 kHz) op een CB-kanaal staat, anders None."""
    for k, fk in list(CB_KANALEN.items()) + list(CB_TUSSEN.items()):
        if abs(f - fk) <= 1000:
            return str(k)
    return None


def band_naam(f):
    i = band_index(f)
    return BANDEN[i][0] if i is not None else ""


def kanaal_lijst(f, stap):
    """STAP KANAAL op de marifoon (stap 25 kHz) en PMR446 (stap 12,5 kHz): lijst [(frequentie, naam)]."""
    b = band_naam(f)
    if b == "MARIFOON" and stap == 25000:
        return atis.MARIFOON
    if b == "PMR446" and stap == 12500:
        return atis.PMR446
    if b == "LPD433" and stap == 25000:
        return atis.LPD433
    if b == "SCHEEPVAART" and stap == navtex.STAP_KANAAL:
        return [(fk, n) for fk, n, _m in navtex.SCHEEPVAART]
    return None


def vhf_kanaal(f):
    """Kanaalnaam op de marifoon of PMR446 (ook zonder STAP KANAAL), anders None."""
    b = band_naam(f)
    lijst = atis.MARIFOON if b == "MARIFOON" else atis.PMR446 if b == "PMR446" else atis.LPD433 if b == "LPD433" else None
    return (atis.kanaal_naam(f, lijst, 1000) or None) if lijst else None


def kanaal_f(f, naam):
    """Ingetypt kanaalnummer -> frequentie in de band waar je nu bent (CB, marifoon, PMR446), anders None."""
    naam = str(naam).strip().upper()
    b = band_naam(f)
    if b == "CB":
        if naam.isdigit() and int(naam) in CB_KANALEN:
            return CB_KANALEN[int(naam)]
        return CB_TUSSEN.get(naam)
    lijst = atis.MARIFOON if b == "MARIFOON" else atis.PMR446 if b == "PMR446" else atis.LPD433 if b == "LPD433" else []
    for fk, n in lijst:
        if n == naam:
            return fk
    return None


STANDAARD_BW = {"AM": 6000, "SAM": 6000, "SAM-L": 6000, "SAM-U": 6000, "FM": 9000, "WFM": 0,
                "LSB": 2400, "USB": 2400, "CW": 500, "RTTY": 2400, "DAB": 1536000}
DAB_IF = 1_700_000                    # IF-filter in de tuner voor DAB
F_MIN, F_MAX = 148_500, 1_766_000_000   # V4 officieel vanaf 500 kHz; daaronder (langegolf) werkt het zwakker
HF_GRENS = 28_800_000
# S-meter-ijking V4 op MG/KG (15 nov 2026): vergeleken met de TEF (DP-666) aan dezelfde antenne,
# 693 / 1287 / 1512 kHz -> de dongle gaf 17,7 / 16,7 / 15,7 dB te weinig aan; gemiddeld 16,7 dB.
S_KAL_V4_HF_DB = 16.7
# S-meter-ijking V4 op FM/3,5m (16 nov 2026): vergeleken met de TEF (DP-666, gelijkgezet met de geijkte TEF V2)
# aan dezelfde antenne, 87,7 / 96,8 / 107,7 MHz -> de dongle gaf 19,8 / 17,7 / 17,7 dB te veel aan; gemiddeld 18,4 dB.
S_KAL_V4_FM_DB = -18.4
S_KAL_FM_VAN, S_KAL_FM_TOT = 84_000_000, 108_000_000

DEMO = "--demo" in sys.argv


# ---------------------------------------------------------------- staat
class Staat:
    def __init__(self):
        self.lock = threading.Lock()
        self.d = {
            "aan": True, "f": 1_008_000, "mode": "AM", "bw": 6000, "stap": 9000,
            "vol": 10, "band_f": {}, "band_stap": {}, "band_mode": {}, "laatste_am": "AM", "rf_auto": True, "rf_max_db": 40.0,
            "smeter_kal_db": 10.0, "if_bw_khz": 350, "nb": False, "nr": False, "notch": False, "ppm": 0, "biastee": False, "rec": False, "mono": False, "wfm_sql": False, "am_sql": True,
            "dab_sid": {}, "scan_skip": [], "scan_gevoelig": False, "auto_mode": False,
            "ppm_dongle": {}, "hf_dongle": {}, "dongle_keuze": "",

        }
        self.dab_actie = 0                 # FILTER-knop in DAB: vorige/volgende zender
        self.t_band = 0.0                  # laatste draai aan de BAND-knop
        self.scanner = None                # dict als de scanner loopt (niet bewaard)
        self.cw_wis = False                # klik op de CW-tekst: tekst wissen
        self.kalibreer = None              # "zet" / "wis": frequentiecorrectie van de dongle
        self.heropen = False               # andere dongle gekozen: opnieuw openen
        self.hf_wissel = False             # HF-ingang aan/uit gezet voor deze dongle
        self.bias_wissel = False           # bias-T (stroom op de antenne-aansluiting) aan/uit gezet (1.16.22)
        self.iss = False                   # knop ISS: 437,550 MHz NFM met doppler en SSTV (niet bewaard)
        try:
            with open(INSTELLINGEN, encoding="utf-8") as fh:
                opgeslagen = json.load(fh)
            for k in self.d:
                if k in opgeslagen and k != "rec":
                    self.d[k] = opgeslagen[k]
        except (OSError, ValueError):
            pass
        self._bewaar_na = 0.0

    def get(self):
        with self.lock:
            return dict(self.d)

    def bewaar_later(self):
        self._bewaar_na = time.time() + 2.0

    def misschien_bewaren(self):
        if self._bewaar_na and time.time() > self._bewaar_na:
            self._bewaar_na = 0.0
            d = self.get()
            d.pop("rec", None)
            try:
                with open(INSTELLINGEN, "w", encoding="utf-8") as fh:
                    json.dump(d, fh, indent=1)
            except OSError:
                pass

    def opdracht(self, c):
        with self.lock:
            d = self.d
            cmd = c.get("cmd")
            if cmd == "kanaal":                    # kanaalnummer ingetypt (CB, marifoon, PMR446)
                f = kanaal_f(d["f"], c.get("k", ""))
                if f is None and c.get("f"):
                    f = int(c["f"])                # geen kanaal in deze band: gewoon als frequentie
                if f is None:
                    return
                cmd, c = "zet_f", {"cmd": "zet_f", "f": f}
            if cmd == "iss":                       # knop ISS: aan = naar 437,550 MHz NFM, uit = gewoon blijven staan
                if self.iss and not c.get("aan"):
                    self.iss = False
                    return
                self.iss = True
                self.scanner = None
                bi = band_index(d["f"])
                if bi is not None:
                    d["band_f"][BANDEN[bi][0]] = d["f"]
                d["f"], d["mode"], d["bw"], d["stap"] = iss.F_SSTV, "FM", ISS_BW, 12500
                self.bewaar_later()
                return
            if self.iss and cmd == "zet_mode":
                return                             # ISS: AUTO-mode blijft eraf (altijd NFM)
            if self.iss and cmd in ("band", "tune", "fijn", "zet_f", "recall", "mode", "kanaal", "scanner"):
                self.iss = False                   # zelf ergens anders heen: ISS uit
            if cmd == "cw_wis":
                self.cw_wis = True
                return
            if cmd == "scoop":                     # MODULATIESCOOP open/dicht (niet bewaard)
                self.scoop_open = bool(c.get("aan"))
                return
            if cmd == "mpx_spec":                  # venster MPX-SPECTRUM open/dicht (niet bewaard)
                self.mpx_open = bool(c.get("aan"))
                return
            if cmd == "iq_opname":
                self.iq_vraag = True
                return
            if cmd in ("kalibreer", "kalibreer_wis"):
                self.kalibreer = "zet" if cmd == "kalibreer" else "wis"
                return
            if cmd == "dongle_kies":
                d["dongle_keuze"] = str(c.get("sleutel", ""))
                self.heropen = True
                self._bewaar_na = time.time()
                return
            if cmd == "biastee":
                d["biastee"] = bool(c.get("aan"))
                self.bias_wissel = True
                self._bewaar_na = time.time()
                return
            if cmd == "hf_ingang":
                d["hf_dongle"] = dict(d["hf_dongle"], **{str(c.get("sleutel", "")): bool(c.get("aan"))})
                self.hf_wissel = True
                self._bewaar_na = time.time()
                return
            if cmd == "scanner":
                self.scanner = None if (self.scanner is not None or d["mode"] == "DAB" or not d["aan"]) else \
                    {"richting": 1, "verder": False, "skip": set()}
                return
            if cmd == "scan_gevoelig":
                d["scan_gevoelig"] = not d.get("scan_gevoelig", False)
                self.bewaar_later()
                return
            if cmd == "scanner_skip_wis":           # vaste overslaanlijst leegmaken
                d["scan_skip"] = []
                if self.scanner is not None:
                    self.scanner["skip"].clear()
                self.bewaar_later()
                return
            if self.scanner is not None:
                if cmd == "scanner_verder":
                    self.scanner["verder"] = True
                    return
                if cmd == "scanner_skip":
                    if c.get("vast"):                 # dubbelklik: altijd overslaan (bewaard)
                        d["scan_skip"] = sorted(set(d["scan_skip"]) | {d["f"]})
                        self._bewaar_na = time.time()     # meteen bewaren
                    else:                             # enkele klik: alleen deze sessie
                        self.scanner["skip"].add(d["f"])
                    self.scanner["verder"] = True
                    return
                if cmd == "tune" and not c.get("_scanner"):
                    # afstemknop tijdens het scannen: die kant op verder zoeken
                    self.scanner["richting"] = 1 if int(c.get("dir", 1)) > 0 else -1
                    self.scanner["verder"] = True
                    return
                if cmd in ("band", "mode", "recall", "zet_f", "fijn", "aan"):
                    self.scanner = None            # zelf iets anders gekozen: scanner uit
            if cmd == "tune" and d["mode"] == "DAB":
                # DAB: per kanaal (5A ... 13F)
                namen = [k for k, _ in dab.KANALEN]
                i = namen.index(dab.kanaal_bij(d["f"])[0])
                d["f"] = dab.KANALEN[(i + int(c.get("dir", 1))) % len(namen)][1]
            elif cmd == "tune" and d["stap"] == 10000 and 26_960_000 <= d["f"] <= 27_410_000:
                # 27 MHz: per kanaalnummer verspringen, zoals op een echte CB-set
                k = cb_kanaal(d["f"])
                if k is not None and k.isdigit():
                    nk = (int(k) - 1 + int(c.get("dir", 1))) % 40 + 1
                else:
                    lijst = sorted(CB_KANALEN.items(), key=lambda kv: kv[1])
                    if int(c.get("dir", 1)) > 0:
                        nk = next((n for n, fk in lijst if fk > d["f"]), 1)
                    else:
                        nk = next((n for n, fk in reversed(lijst) if fk < d["f"]), 40)
                d["f"] = CB_KANALEN[nk]
            elif cmd == "tune" and kanaal_lijst(d["f"], d["stap"]):
                # marifoon / PMR446: per kanaal verspringen (op frequentie; de marifoonnummers zitten om en om)
                lijst = kanaal_lijst(d["f"], d["stap"])
                r = int(c.get("dir", 1))
                for _ in range(max(1, abs(r))):
                    if r > 0:
                        d["f"] = next((fk for fk, _n in lijst if fk > d["f"] + 1000), lijst[0][0])
                    else:
                        d["f"] = next((fk for fk, _n in reversed(lijst) if fk < d["f"] - 1000), lijst[-1][0])
                zee_mode(d)
            elif cmd == "tune":
                stap = d["stap"]
                if c.get("_scanner"):         # scanner: niet kruipen met een fijne STAP (die blijft voor bijstemmen)
                    stap = max(stap, 1000 if d["mode"] in ("USB", "LSB", "CW", "RTTY") else
                               (5000 if d["mode"] in ("AM", "SAM", "SAM-L", "SAM-U") else 0))
                if stap == luchtvaart.STAP:   # 8,33 kHz: precies op het luchtvaartraster (25 000 / 3 Hz)
                    f = luchtvaart.volgende(d["f"], int(c.get("dir", 1)))
                else:
                    f = d["f"] + int(c.get("dir", 1)) * stap
                    if stap >= 1000:          # netjes terug op het raster (ook na fijn bijstemmen, ook FM/VHF)
                        f = int(round(f / stap) * stap)
                d["f"] = min(max(f, F_MIN), F_MAX)
            elif cmd == "fijn":               # klik op afstemindicator
                d["f"] = min(max(int(round((d["f"] + float(c["hz"])) / 10) * 10), F_MIN), F_MAX)
            elif cmd == "zet_f":
                oud_i = band_index(d["f"])
                d["f"] = min(max(int(c["f"]), F_MIN), F_MAX)
                lv = luchtvaart.uit_naam(d["f"])
                if lv is not None:            # luchtvaart: kanaalnaam ingetypt (118.010 -> 118,008333 MHz)
                    d["f"] = lv
                i = band_index(d["f"])
                if i is not None and i != oud_i:   # andere band ingetypt: mode en stap van die band
                    naam, _, _, _, stap, mode = BANDEN[i]
                    nieuw = d["band_mode"].get(naam) or mode
                    if nieuw == "WFM" and d["f"] < 64_000_000:    # oude, onzinnige onthouden stand
                        nieuw = mode
                    if nieuw is None:
                        nieuw = d["mode"] if is_am(d["mode"]) else d.get("laatste_am", "AM")
                    if nieuw != d["mode"]:
                        d["mode"] = nieuw
                        d["bw"] = STANDAARD_BW[nieuw]
                    d["stap"] = d["band_stap"].get(naam, stap)
                if d["mode"] == "DAB":
                    if band_naam(d["f"]) == "DAB":
                        d["f"] = dab.kanaal_bij(d["f"])[1]
                    else:                          # buiten band III: geen DAB meer
                        d["mode"] = "AM" if d["f"] < 30_000_000 else "FM"
                        d["bw"] = STANDAARD_BW[d["mode"]]
                zee_mode(d)
            elif cmd == "band":
                self.t_band = time.time()
                i = band_index(d["f"])
                if i is not None:
                    d["band_f"][BANDEN[i][0]] = d["f"]
                    # zoals een echte bandschakelaar: aan de uiteinden stopt hij (niet rondom)
                    i = min(max(i + int(c.get("dir", 1)), 0), len(BANDEN) - 1)
                else:
                    i = volgende_band(d["f"], int(c.get("dir", 1)))
                naar = c.get("naar")                       # kiesvenster: rechtstreeks naar een band
                if isinstance(naar, int) and 0 <= naar < len(BANDEN):
                    i = naar
                naam, _, _, start, stap, mode = BANDEN[i]
                d["f"] = d["band_f"].get(naam, start)
                d["stap"] = d["band_stap"].get(naam, stap)   # laatst gebruikte stap in die band
                nieuw = d["band_mode"].get(naam) or mode       # laatst gebruikte mode in die band
                if nieuw == "WFM" and d["f"] < 64_000_000:     # oude, onzinnige onthouden stand (bijv. CB)
                    nieuw = mode
                if nieuw is None:                              # omroepband: AM-familie houden
                    nieuw = d["mode"] if is_am(d["mode"]) else d.get("laatste_am", "AM")
                if (is_am(nieuw) != is_am(d["mode"]) or (nieuw in ("LSB", "USB", "CW", "RTTY", "FM", "WFM") and nieuw != d["mode"])
                        or d["bw"] not in breedtes(nieuw)):
                    d["bw"] = STANDAARD_BW[nieuw]
                if is_am(d["mode"]):
                    d["laatste_am"] = d["mode"]
                d["mode"] = nieuw
                if nieuw == "DAB":
                    d["f"] = dab.kanaal_bij(d["f"])[1]
                zee_mode(d)
            elif cmd == "mode" and d["mode"] == "DAB":
                return                                         # in band III blijft het DAB
            elif cmd == "mode":
                stapje = 1 if int(c.get("dir", 1)) >= 0 else -1
                i = dsp.MODES.index(d["mode"])
                naar = c.get("naar")                       # kiesvenster: rechtstreeks naar een mode
                if naar in dsp.MODES:
                    if naar == "DAB" or (naar == "WFM" and d["f"] < 64_000_000) or naar == d["mode"]:
                        return
                    i = dsp.MODES.index(naar)
                else:
                    for _ in range(len(dsp.MODES)):
                        i = (i + stapje) % len(dsp.MODES)
                        # WFM (omroep-FM, 150 kHz breed) heeft onder 64 MHz geen zin (CB, 10m, 6m):
                        # die stand slaat de MODE-knop daar over; DAB kies je via de band
                        if not (dsp.MODES[i] == "WFM" and d["f"] < 64_000_000) and dsp.MODES[i] != "DAB":
                            break
                oud = d["mode"]
                d["mode"] = dsp.MODES[i]
                zelfde_familie = is_am(oud) == is_am(d["mode"])
                if not zelfde_familie or d["bw"] not in breedtes(d["mode"]) or "RTTY" in (oud, d["mode"]):
                    d["bw"] = STANDAARD_BW[d["mode"]]
                if d["mode"] in ("LSB", "USB", "CW", "RTTY") and d["stap"] > 1000:
                    d["stap"] = 100
                elif d["mode"] == "FM" and (d["stap"] < 1000 or d["stap"] > 25000):
                    d["stap"] = 10000 if 26_960_000 <= d["f"] <= 27_410_000 else (12500 if d["f"] > 100_000_000 else 5000)
                elif d["mode"] == "WFM" and d["stap"] < 10000:
                    d["stap"] = 100000 if d["f"] >= 87_500_000 else 50000
                elif is_am(d["mode"]) and (d["stap"] < 1000 or d["stap"] > 25000):
                    d["stap"] = 9000 if d["f"] < 1_800_000 else (25000 if d["f"] > 30_000_000 else 5000)
                if is_am(d["mode"]):
                    d["laatste_am"] = d["mode"]
                bi = band_index(d["f"])
                if bi is not None:
                    d["band_mode"][BANDEN[bi][0]] = d["mode"]
            elif cmd == "stap":
                if c.get("naar") in STAPPEN:               # kiesvenster: rechtstreeks
                    d["stap"] = c["naar"]
                else:
                    # aan de uiteinden stoppen (niet van 100 kHz naar 10 Hz), net als FILTER
                    i = STAPPEN.index(d["stap"]) if d["stap"] in STAPPEN else 0
                    if c.get("rond"):                      # middelste muisknop: rondlopen blijft
                        d["stap"] = STAPPEN[(i + int(c.get("dir", 1))) % len(STAPPEN)]
                    else:
                        d["stap"] = STAPPEN[min(max(i + int(c.get("dir", 1)), 0), len(STAPPEN) - 1)]
                bi = band_index(d["f"])
                if bi is not None:
                    d["band_stap"][BANDEN[bi][0]] = d["stap"]
            elif cmd == "bw" and d["mode"] == "DAB":
                self.dab_actie = int(c.get("dir", 1))          # FILTER-knop = vorige/volgende zender
                return
            elif cmd == "dab_kies":
                kan = dab.kanaal_naam(d["f"])
                if kan:
                    d["dab_sid"] = dict(d["dab_sid"], **{kan: int(c["sid"])})
            elif cmd == "bw":
                lijst = breedtes(d["mode"])
                if c.get("naar") in lijst:                 # kiesvenster: rechtstreeks
                    d["bw"] = c["naar"]
                else:
                    # zoals een echte knop: aan de uiteinden stopt hij (niet van 16 kHz naar 500 Hz)
                    i = lijst.index(d["bw"]) if d["bw"] in lijst else 0
                    d["bw"] = lijst[min(max(i + int(c.get("dir", 1)), 0), len(lijst) - 1)]
            elif cmd == "vol":
                d["vol"] = min(max(d["vol"] + int(c.get("dir", 1)), 0), 20)
            elif cmd == "aan":
                d["aan"] = not d["aan"]
            elif cmd == "rec":
                d["rec"] = not d["rec"]
            elif cmd == "zet_mode":              # automatische mode-herkenning (scanner blijft lopen)
                nieuw = c.get("mode")
                if nieuw not in dsp.MODES or d["mode"] in ("DAB", "WFM", "CW", "RTTY"):
                    return
                d["mode"] = nieuw
                d["bw"] = STANDAARD_BW[nieuw]
                bi = band_index(d["f"])
                if bi is not None:
                    d["band_mode"][BANDEN[bi][0]] = nieuw
            elif cmd in ("nb", "nr", "notch", "mono", "wfm_sql", "am_sql", "auto_mode"):
                d[cmd] = not d[cmd]
            elif cmd == "recall" and c.get("mode") == "DAB":
                d["f"] = dab.kanaal_bij(int(c["f"]))[1]
                d["mode"], d["bw"] = "DAB", STANDAARD_BW["DAB"]
                if c.get("sid"):
                    d["dab_sid"] = dict(d["dab_sid"], **{dab.kanaal_naam(d["f"]): int(c["sid"])})
            elif cmd == "recall":                 # geheugen of scanlijst
                d["f"] = min(max(int(c["f"]), F_MIN), F_MAX)
                if d["mode"] == "DAB" and c.get("mode") not in dsp.MODES:
                    d["mode"] = "AM" if d["f"] < 30_000_000 else "FM"
                    d["bw"] = STANDAARD_BW[d["mode"]]
                if c.get("mode") in dsp.MODES:
                    d["mode"] = c["mode"]
                if c.get("bw") in breedtes(d["mode"]):
                    d["bw"] = int(c["bw"])
                elif c.get("mode") in dsp.MODES:
                    d["bw"] = STANDAARD_BW[d["mode"]]
            else:
                return
        if not c.get("_scanner"):           # scannerstappen niet steeds bewaren (stelt anders alles uit)
            self.bewaar_later()


def am_sql_hier(s):
    """AM-squelch (sinds 1.16.14, vraag Stephan Steggink 23 dec): alleen AM/SAM boven 30 MHz,
    dus luchtvaart en militaire UHF. Op MG/KG nooit: daar wil je juist de zwakke zenders horen."""
    return s["f"] >= 30_000_000 and (s["mode"] == "AM" or s["mode"].startswith("SAM"))


def is_am(mode):
    return mode.startswith("AM") or mode.startswith("SAM")


def breedtes(mode):
    if mode == "DAB":
        return [STANDAARD_BW["DAB"]]
    return dsp.BREEDTES_WFM if mode == "WFM" else dsp.BREEDTES


def dab_demo_kanaal():
    return "11C"


def f_txt(f):
    return f"{f / 1000:.1f}kHz" if f < 30_000_000 else f"{f / 1e6:.4f}MHz"


# AUTO-mode laat de mode in deze banden met rust (op deze mode); sinds 1.16.23
VASTE_MODE = {"PMR446": "FM", "LPD433": "FM", "MARIFOON": "FM", "LUCHTVAART": "AM", "MIL LUCHTVAART": "AM"}


def band_index(f):
    """Band waar f in ligt; liggen er twee over elkaar (DAB/MIL LUCHTVAART, 70cm/LPD433), dan de kleinste."""
    best = None
    for i, b in enumerate(BANDEN):
        if b[1] <= f <= b[2] and (b[0] != "SCHEEPVAART" or navtex.kanaal(f)):
            if best is None or b[2] - b[1] < BANDEN[best][2] - BANDEN[best][1]:
                best = i
    return best


def volgende_band(f, richting):
    gewoon = [i for i, b in enumerate(BANDEN) if b[0] != "SCHEEPVAART"]   # die kies je in het bandvenster
    nu = band_index(f)
    if nu in gewoon:                    # in een band: naar de buurband (op volgorde van beginfrequentie)
        op_volgorde = sorted(gewoon, key=lambda i: (BANDEN[i][1], i))
        k = op_volgorde.index(nu) + (1 if richting > 0 else -1)
        return op_volgorde[min(max(k, 0), len(op_volgorde) - 1)]
    if richting > 0:
        for i in gewoon:
            if BANDEN[i][1] > f:
                return i
        return gewoon[-1]               # boven de hoogste band: daar blijven (niet rondom)
    for i in reversed(gewoon):
        if BANDEN[i][2] < f:
            return i
    return 0


def band_naam(f):
    i = band_index(f)
    if i is not None:
        return BANDEN[i][0]
    if f < 1_800_000:
        return "MG"
    if f < 30_000_000:
        return "KG"
    return "VHF" if f < 300_000_000 else "UHF"


# ---------------------------------------------------------------- audio
class AudioBuffer:
    """Buffer tussen signaalbewerking en geluidskaart, met voorbuffering."""

    def __init__(self):
        self.lock = threading.Lock()
        self.buf = np.zeros((0, 2), np.float32)
        self.max = int(dsp.FA * 0.6)
        self.voor = int(dsp.FA * 0.15)
        self.houd = int(dsp.FA * 0.25)
        self.wachten = True
        self.tekorten = 0

    def zet_dab(self, aan):
        """DAB levert het geluid in pakketjes van 120 ms: meer voorbuffer."""
        with self.lock:
            if aan:
                self.voor, self.max, self.houd = int(dsp.FA * 0.45), int(dsp.FA * 1.6), int(dsp.FA * 0.6)
            else:
                self.voor, self.max, self.houd = int(dsp.FA * 0.15), int(dsp.FA * 0.6), int(dsp.FA * 0.25)

    def schrijf(self, x):
        with self.lock:
            self.buf = np.concatenate((self.buf, x))
            if len(self.buf) > self.max:
                self.buf = self.buf[-self.houd:]

    def lees(self, n):
        with self.lock:
            if self.wachten:
                if len(self.buf) < self.voor:
                    return np.zeros((n, 2), np.float32)
                self.wachten = False
            if len(self.buf) >= n:
                y, self.buf = self.buf[:n], self.buf[n:]
                return y
            self.tekorten += 1
            self.wachten = True
            y = np.zeros((n, 2), np.float32)
            y[: len(self.buf)] = self.buf
            self.buf = np.zeros((0, 2), np.float32)
            return y

    def leeg(self):
        with self.lock:
            self.buf = np.zeros((0, 2), np.float32)
            self.wachten = True


def start_audio(abuf):
    try:
        import sounddevice as sd
    except Exception as e:  # noqa: BLE001
        return None, t(f"Geen geluid: {e}", f"No audio: {e}")

    def cb(outdata, frames, _t, _s):
        outdata[:] = abuf.lees(frames)

    try:
        s = sd.OutputStream(samplerate=dsp.FA, channels=2, dtype="float32",
                            blocksize=1024, latency="high", callback=cb)
        s.start()
        return s, ""
    except Exception as e:  # noqa: BLE001
        return None, f"Geluidskaart niet te openen: {e}"


class Naar48k:
    """Zet DAB-geluid (32 of 48 kHz uit de decoder) om naar 48 kHz, zonder tikjes tussen blokken."""

    def __init__(self):
        self.sr = None

    def __call__(self, x, sr):
        if sr == dsp.FA:
            return x
        if sr != self.sr:
            from math import gcd
            g = gcd(dsp.FA, sr)
            self.up, self.down = dsp.FA // g, sr // g
            fs_hoog = sr * self.up
            self.h = firwin(32 * self.up + 1, 0.45 * min(sr, dsp.FA), fs=fs_hoog) * self.up
            self.zi = np.zeros((len(self.h) - 1, 2))
            self.fase = 0
            self.sr = sr
        y = np.zeros((len(x) * self.up, 2))
        y[::self.up] = x
        y, self.zi = lfilter(self.h, 1.0, y, axis=0, zi=self.zi)
        uit = y[self.fase::self.down]
        self.fase = (self.fase - len(y)) % self.down
        return uit.astype(np.float32)


def zee_mode(d):
    """Band SCHEEPVAART: bij aankomst op een kanaal de mode van dat kanaal (CW voor NAVTEX/DSC, USB voor spraak)."""
    sk = navtex.kanaal(d["f"])
    if sk and band_naam(d["f"]) == "SCHEEPVAART" and sk[1] != d["mode"]:
        d["mode"] = sk[1]
        d["bw"] = STANDAARD_BW[sk[1]]


def scheepv_digi(s):
    """Op een NAVTEX- of DSC-frequentie (MG/KG) lezen die decoders; de CW/RTTY-regel dan niet tonen."""
    return s["mode"] not in ("WFM", "FM", "DAB") and (navtex.is_navtex(s["f"]) or navtex.is_dsc_hf(s["f"]))


def is_ais(s):
    """AIS-decoder aan: smalle FM op AIS 1 (161,975) of AIS 2 (162,025 MHz)."""
    import ais
    return s["mode"] == "FM" and min(abs(s["f"] - ais.AIS1), abs(s["f"] - ais.AIS2)) <= 3000


def is_marifoon(s):
    """ATIS/DSC-decoder aan: smalle FM op de marifoonband."""
    return s["mode"] == "FM" and 155_500_000 <= s["f"] <= 163_000_000


class DabLog:
    """DX-logboek voor DAB: elk ontvangen ensemble met tijd, SNR en TII (dablog/JJJJ-MM-DD.csv)."""
    KOP = "tijd;kanaal;frequentie_mhz;eid;ensemble;snr_db;fic_pct;tii;zenders\n"

    def __init__(self):
        self.laatst = {}

    def meet(self, kanaal, f, st, nu=None):
        if not st or not st.get("ensemble") or st.get("fic", 0) < 50 or st.get("frames", 0) < 12:
            return                               # pas loggen als ook de TII-meting klaar is
        nu = nu or time.time()
        ids = {f"{t['main']}/{t['sub']}" for t in st.get("tii", [])}
        sleutel = (kanaal, st["eid"])
        vorig = self.laatst.get(sleutel)
        if vorig and nu - vorig[0] < 600 and ids <= vorig[1]:
            return                               # al gelogd, geen nieuwe zendmast
        self.laatst[sleutel] = (nu, ids | (vorig[1] if vorig and nu - vorig[0] < 600 else set()))
        tii = " ".join(sorted(ids))
        os.makedirs(DABLOG, exist_ok=True)
        pad = os.path.join(DABLOG, time.strftime("%Y-%m-%d", time.localtime(nu)) + ".csv")
        nieuw = not os.path.exists(pad)
        zenders = ", ".join(z["label"] for z in st.get("zenders", []))
        regel = ";".join([time.strftime("%H:%M:%S", time.localtime(nu)), kanaal, f"{f / 1e6:.3f}", st["eid"],
                          st["ensemble"].replace(";", ","), f"{st['snr']:.1f}", f"{st['fic']:.0f}", tii,
                          zenders.replace(";", ",")])
        try:
            with open(pad, "a", encoding="utf-8-sig" if nieuw else "utf-8") as fh:
                if nieuw:
                    fh.write(self.KOP)
                fh.write(regel + "\n")
        except OSError:
            pass


def lees_dablog(dag):
    pad = os.path.join(DABLOG, dag + ".csv")
    rijen = []
    try:
        with open(pad, encoding="utf-8-sig") as fh:
            kop = fh.readline().strip().split(";")
            for r in fh:
                v = r.rstrip("\n").split(";")
                if len(v) == len(kop):
                    rijen.append(dict(zip(kop, v)))
    except OSError:
        pass
    return rijen


# ---------------------------------------------------------------- motor

class WavBestand:
    """WAV-bestand dat in een eigen draad wordt weggeschreven.
    De signaalbewerking wacht zo nooit op de schijf (virusscanner, trage schijf):
    anders kan de ontvangst tijdens REC/VID seconden lang stilvallen."""

    def __init__(self, pad):
        self.pad = pad
        self.q = queue.Queue(maxsize=400)       # ±17 s buffer
        self.weg = 0
        self.draad = threading.Thread(target=self._lus, daemon=True)
        self.draad.start()

    def _lus(self):
        w = wave.open(self.pad, "wb")
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(dsp.FA)
        while True:
            b = self.q.get()
            if b is None:
                break
            w.writeframes(b)
        w.close()

    def schrijf(self, audio):
        try:
            self.q.put_nowait((np.clip(audio, -1, 1) * 30000).astype("<i2").tobytes())
        except queue.Full:                      # schijf loopt ver achter: liever een gaatje in de opname
            self.weg += 1

    def sluit(self, wacht=15):
        try:
            self.q.put(None, timeout=wacht)
        except queue.Full:
            pass
        self.draad.join(wacht)
        if self.weg:
            print(t(f"Let op: de schijf liep achter, {self.weg} stukjes geluid ontbreken in {os.path.basename(self.pad)}", f"Note: the disk could not keep up, {self.weg} pieces of audio are missing in {os.path.basename(self.pad)}"))

class Motor(threading.Thread):
    def __init__(self, staat, abuf):
        super().__init__(daemon=True)
        self.staat = staat
        self.abuf = abuf
        self.rx = dsp.Ontvanger()
        self.zdb = zenderdb.ZenderDb()
        self.status = {"melding": "Opstarten…"}
        self.stop = False
        self.dev = None
        self.bron = ""
        self.hc = None
        self.gain_i = 0
        self.gains = [0.0]
        self.wav = None
        self.weggooien = 0
        self.sc_fase, self.sc_n, self.sc_weg = None, 0, None   # scanner
        self.ovl = False
        self.q = queue.Queue(maxsize=24)
        self.lezer = None
        self.leesfout = None
        self.verloren = 0
        self.t_blok = 0.0
        self.diag = ""
        self.diag_t = time.time()
        self.diag_tekort, self.diag_verloren = 0, 0
        self.gain_wissels = 0
        self.if_bw = 0
        self.if_gewenst = None
        self.vorig_station = None
        self.log = logboek.Logboek()
        self.wv = waterval.Waterval(dsp.FS)    # WATERVAL-venster (rekent alleen als het open staat)
        self.vid_wav = None
        self.vid_pad = None
        self.vid_lock = threading.Lock()
        self.scan_vraag = None
        self.scan_info = {"bezig": False, "voortgang": 0, "lijst": [], "band": "", "tijd": ""}
        self.lv = luchtvaart.Verzamel(LUCHTVAART_MAP)   # VERZAMELEN in de luchtvaartband
        self.lv_voortgang = 0
        # DAB
        self.dab = None
        self.dab_audio = deque()
        self.dab_lock = threading.Lock()
        self.dev_fs = None
        self.naar48 = Naar48k()
        self.dablog = DabLog()
        self.dab_demo = None
        self.dab_dbfs = -60.0
        self.agc = [0, 0.0, 0, 0]          # clip_blokken, piek_venster, laag_teller, n

    # -- apparaat
    def open(self):
        s = self.staat.get()
        fs = dab.FS if s["mode"] == "DAB" else dsp.FS
        self.dev_fs = fs
        self.abuf.zet_dab(s["mode"] == "DAB")
        if DEMO and os.environ.get("DX_TEST_GEEN_DRIVER") and not getattr(self, "_test_driver_ok", False):
            from rtlsdr_dll import open_fout
            raise open_fout(-12)               # alleen om het venster DONGLE-DRIVER te testen
        if DEMO:
            self.dev = dsp.DemoBron()
            self.dev.zet_ppm(s["ppm_dongle"].get("DEMO", 0))
            self.bron = "DEMO"
            self.gains = [0.0, 10.0, 20.0, 30.0]
            self.gain_i = 2
            self.if_gewenst = None
            self.zet_if(self.staat.get()["mode"])
            return
        try:
            self.dongles = lijst_dongles()
        except SdrFout:
            self.dongles = []
        index = next((x["index"] for x in self.dongles if x["sleutel"] == s["dongle_keuze"]), 0)
        dev = RtlSdr(index)
        try:                                   # mislukt het instellen: dongle netjes weer vrijgeven
            if dev.sleutel in s["hf_dongle"]:
                dev.zet_hf_ingang(s["hf_dongle"][dev.sleutel])
            dev.zet_samplerate(fs)
            dev.zet_ppm(s["ppm_dongle"].get(dev.sleutel, s["ppm"]))
            if dev.ppm:
                print(t(f"Frequentiecorrectie voor deze dongle: {dev.ppm:+d} ppm", f"Frequency correction for this dongle: {dev.ppm:+d} ppm"))
            dev.zet_biastee(s["biastee"])
            self.gains = dev.versterkingen
            self.gain_i = min(range(len(self.gains)), key=lambda i: abs(self.gains[i] - 28.0))
            dev.zet_versterking(self.gains[self.gain_i])
        except Exception:
            dev.sluit()
            raise
        self.dev = dev
        self.if_gewenst = None
        self.zet_if(s["mode"])
        dev.reset()
        # meteen de echte productnaam (bijv. "RTL-SDR Blog V4"); in DAB werd de BRON-regel
        # daarna niet meer bijgewerkt en bleef "Generic RTL2832U OEM" staan
        self.bron = dev.beschrijving() if hasattr(dev, "beschrijving") else dev.naam
        self.leesfout = None
        self.q = queue.Queue(maxsize=24)
        self.lezer = threading.Thread(target=self._lees_lus, daemon=True)
        self.lezer.start()

    def _lees_lus(self):
        try:
            self.dev.lees_continu(self._ontvang, dsp.BLOK * 2)
        except SdrFout as e:
            self.leesfout = str(e)
        if not self.stop and self.leesfout is None:
            self.leesfout = "De dongle stopte met leveren – USB-kabel losgeraakt?"

    def _ontvang(self, b):
        try:
            self.q.put_nowait(b)
        except queue.Full:            # bewerking loopt achter: oudste blok weg
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
            self.verloren += 1
            try:
                self.q.put_nowait(b)
            except queue.Full:
                pass

    def lees(self):
        if DEMO and self.dev_fs == dab.FS:
            time.sleep(dsp.BLOK / dab.FS * 0.98)
            if self.dab_demo is None or self.hc != dab.KANAAL_F[dab_demo_kanaal()]:
                ruis = np.random.default_rng().normal(127.4, 3.0, dsp.BLOK * 2)
                return np.clip(np.round(ruis), 0, 255).astype(np.uint8)
            return self.dab_demo.lees(dsp.BLOK * 2)
        if DEMO:
            time.sleep(dsp.BLOK / dsp.FS * 0.98)
            return self.dev.lees_u8(dsp.BLOK)
        if self.leesfout:
            raise SdrFout(self.leesfout)
        try:
            b = self.q.get(timeout=3)
        except queue.Empty:
            raise SdrFout("Geen data van de dongle ontvangen") from None
        return np.frombuffer(b, np.uint8)

    def sluit_dev(self):
        if self.dev is None:
            return
        if not DEMO:
            try:
                self.dev.stop_continu()
                if self.lezer:
                    self.lezer.join(timeout=2)
                    if self.lezer.is_alive():          # nog een keer proberen
                        self.dev.stop_continu()
                        self.lezer.join(timeout=3)
                if self.lezer and self.lezer.is_alive():
                    # sluiten terwijl de driver nog leest kan het programma laten crashen:
                    # dan liever de dongle open laten (na herstart van het programma is hij weer vrij)
                    print(t("Let op: de dongle reageert niet op stoppen – programma herstarten als er geen geluid komt.", "Note: the dongle does not respond to stop – restart the program if there is no audio."))
                else:
                    self.dev.sluit()
            except Exception:  # noqa: BLE001
                pass
        self.dev = None

    def leeg_wachtrij(self):
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break

    def zet_if(self, mode):
        """Tuner-IF-filter: smal (instelling) voor AM/SSB/FM, breed voor WFM en DAB."""
        s = self.staat.get()
        bw = WFM_IF if mode == "WFM" else (DAB_IF if mode == "DAB" else int(s.get("if_bw_khz", 0)) * 1000)
        if bw == self.if_gewenst:
            return
        self.if_gewenst = bw
        if DEMO:
            self.if_bw = bw
            return
        self.if_bw = bw if (bw and self.dev.zet_if_bw(bw)) else 0
        print(f"IF-filter tuner: {self.if_bw // 1000} kHz" if self.if_bw else t("IF-filter tuner: volledig (automatisch)", "IF filter tuner: full (automatic)"))
        self.hc = None                         # opnieuw afstemmen met de juiste offset

    def afstemmen(self, f, breed=False):
        """Dongle alleen verzetten als de frequentie buiten het venster valt.
        breed (WFM): het kanaal is ±90 kHz, dus verder van de DC-piek blijven."""
        boven = f >= HF_GRENS
        min_off = 120_000 if breed else 30_000
        if self.if_bw:                      # smal IF-filter: dicht bij het midden blijven
            offs = max(60_000, min(250_000, self.if_bw // 2 - 75_000))
            grens = self.if_bw // 2 - 25_000
        else:
            offs, grens = 250_000, 520_000
        if self.hc is not None:
            off = f - self.hc
            if min_off < abs(off) < grens and (self.hc >= HF_GRENS) == boven:
                return
        hc = f + offs if (boven or f < 1_000_000) else f - offs
        if getattr(self, "_mislukt_hc", None) == hc:
            return                              # deze frequentie lukte net al niet: niet blijven proberen
        try:
            self.dev.zet_frequentie(hc)
        except SdrFout as e:
            self._mislukt_hc = hc
            print(str(e))
            self.tijdelijk(str(e), 6)
            return
        self._mislukt_hc = None
        self.hc = hc
        if not DEMO and hasattr(self.dev, "beschrijving"):
            self.bron = self.dev.beschrijving()
        self.leeg_wachtrij()
        self.weggooien = 2

    def zet_gain(self, i):
        self.gain_i = max(0, min(i, len(self.gains) - 1))
        if not DEMO:
            self.dev.zet_versterking(self.gains[self.gain_i])
        self.gain_wissels += 1

    # -- opname
    # -- IQ-opname: 20 s van het ruwe zendersignaal (384 kHz, alleen WFM), om RDS op echte
    #    zwakke zenders te kunnen verbeteren. Bestand: opnames\IQ_<tijd>_<freq>.wav (2 kanalen I/Q).
    IQ_SEC = 20

    def iq_beheer(self, s):
        self.rx.scoop = bool(getattr(self.staat, "scoop_open", False))
        self.rx.mpx_spec_aan = bool(getattr(self.staat, "mpx_open", False)) and s["mode"] == "WFM"
        if getattr(self.staat, "iq_vraag", False):
            self.staat.iq_vraag = False
            if s["mode"] != "WFM":
                self.iq_status = {"melding": "IQ-opname werkt alleen in WFM (FM-band en 3,5m)"}
            elif self.rx.iq_rest <= 0 and not getattr(self, "iq_schrijft", False):
                self.rx.iq_buf = []
                self.rx.iq_rest = self.IQ_SEC * dsp.FW
                self.iq_f = s["f"]
                self.iq_naam = "IQ_" + time.strftime("%Y%m%d_%H%M%S") + f"_{f_txt(s['f'])}.wav"
                self.iq_status = {"bezig": self.IQ_SEC}
                print(t(f"IQ-opname gestart: {self.iq_naam}", f"IQ recording started: {self.iq_naam}"), flush=True)
        if self.rx.iq_buf and self.rx.iq_rest > 0:
            if s["mode"] != "WFM" or s["f"] != getattr(self, "iq_f", s["f"]):
                self.rx.iq_rest, self.rx.iq_buf = 0, []      # verstemd: opname afbreken
                self.iq_status = {"melding": "IQ-opname afgebroken (verstemd)"}
                return
            self.iq_status = {"bezig": round(self.rx.iq_rest / dsp.FW)}
        elif self.rx.iq_buf and self.rx.iq_rest <= 0:
            buf, self.rx.iq_buf = self.rx.iq_buf, []
            self.iq_schrijft = True
            self.iq_status = {"bezig": 0, "melding": "IQ-opname wordt opgeslagen…"}
            threading.Thread(target=self._iq_schrijf, args=(buf, self.iq_naam), daemon=True).start()

    def _iq_schrijf(self, buf, naam):
        try:
            import wave
            z = np.concatenate(buf)
            schaal = 30000.0 / max(float(np.max(np.abs(np.concatenate((z.real, z.imag))))), 1e-9)
            data = np.empty(2 * len(z), np.int16)
            data[0::2] = np.round(z.real * schaal).astype(np.int16)
            data[1::2] = np.round(z.imag * schaal).astype(np.int16)
            os.makedirs(OPNAMES, exist_ok=True)
            pad = os.path.join(OPNAMES, naam)
            with wave.open(pad, "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(dsp.FW)
                w.writeframes(data.tobytes())
            mb = os.path.getsize(pad) / 1e6
            self.iq_status = {"klaar": naam, "melding": f"Opgeslagen: opnames\\{naam} ({mb:.0f} MB)"}
            print(t(f"IQ-opname opgeslagen: {pad} ({mb:.0f} MB)", f"IQ recording saved: {pad} ({mb:.0f} MB)"), flush=True)
        except Exception as e:
            self.iq_status = {"melding": f"IQ-opname mislukt: {e}"}
            print(t("IQ-opname mislukt:", "IQ recording failed:"), e, flush=True)
        finally:
            self.iq_schrijft = False

    def opname(self, aan):
        if aan and self.wav is None:
            os.makedirs(OPNAMES, exist_ok=True)
            s = self.staat.get()
            naam = time.strftime("%Y%m%d_%H%M%S") + f"_{f_txt(s['f'])}_{s['mode']}.wav"
            self.wav = WavBestand(os.path.join(OPNAMES, naam))
        elif not aan and self.wav is not None:
            w, self.wav = self.wav, None
            threading.Thread(target=w.sluit).start()     # afronden zonder de ontvangst op te houden

    # -- geluid bij een video-opname (wordt later samengevoegd met het beeld)
    def vid_start(self):
        with self.vid_lock:
            oud, self.vid_wav = self.vid_wav, None
            os.makedirs(VIDEOS, exist_ok=True)
            s = self.staat.get()
            basis = time.strftime("%Y%m%d_%H%M%S") + f"_{f_txt(s['f'])}_{s['mode']}"
            self.vid_pad = os.path.join(VIDEOS, basis)
            self.vid_wav = WavBestand(self.vid_pad + "_geluid.wav")
        if oud is not None:
            oud.sluit()
        return basis

    def vid_stop(self):
        with self.vid_lock:
            w, self.vid_wav = self.vid_wav, None
            pad = self.vid_pad
        if w is None:
            return None
        w.sluit()                 # wacht tot alles op schijf staat (buiten de lock)
        return pad

    def vid_schrijf(self, audio):
        with self.vid_lock:
            w = self.vid_wav
        if w is not None:
            w.schrijf(audio)

    # -- bandscan
    def scan_start(self):
        self.staat.scanner = None
        s = self.staat.get()
        i = band_index(s["f"])
        if s["mode"] == "DAB":
            naam, lo, hi = "DAB band III (5A-13F)", dab.KANALEN[0][1], dab.KANALEN[-1][1]
        elif i is not None:
            naam, lo, hi = BANDEN[i][0], BANDEN[i][1], BANDEN[i][2]
        else:
            naam, lo, hi = "rond " + f_txt(s["f"]), max(F_MIN, s["f"] - 300_000), min(F_MAX, s["f"] + 300_000)
        self.scan_info = {"bezig": True, "voortgang": 0, "lijst": [], "band": naam,
                          "lo": lo, "hi": hi, "tijd": time.strftime("%H:%M")}
        self.scan_vraag = (lo, hi)

    def voer_scan_uit(self):
        lo, hi = self.scan_vraag
        self.scan_vraag = None
        if self.staat.get()["mode"] == "DAB":
            return self.dab_scan()
        self.abuf.leeg()
        gevonden = []
        mode_nu = self.staat.get()["mode"]
        gevoelig = bool(self.staat.get().get("scan_gevoelig"))
        breed = mode_nu == "WFM"
        mids = scan.middens(lo, hi, self.if_bw, breed)
        f_start = self.staat.get()["f"]
        for n, m in enumerate(mids):
            if self.stop:
                break
            nu = self.staat.get()
            if nu["f"] != f_start or nu["mode"] != mode_nu:     # gebruiker draait aan de knoppen: scan stoppen
                self.scan_info.update(bezig=False, voortgang=100, lijst=[], fout="Scan afgebroken")
                self.hc = None
                print(t("Scan afgebroken (afgestemd tijdens het scannen)", "Scan aborted (tuned during the scan)"))
                return
            self.dev.zet_frequentie(m)
            self.leeg_wachtrij()
            self.lees()
            self.lees()                       # inslingeren na het verzetten
            gv = scan.GEVOELIG if gevoelig else None
            blokken = [self.lees() for _ in range(gv["blokken"] if gv else scan.BLOKKEN)]
            P = scan.spectrum(blokken)
            if P is not None:
                if breed:
                    gevonden += scan.zenders_breed(P, m, lo, hi, self.if_bw,
                                                   **({"min_db": gv["breed_db"]} if gv else {}))
                else:
                    r = scan.draaggolven(P, m, lo, hi, self.if_bw, kanaal=12_000 if mode_nu == "FM" else 0,
                                         **({"min_db": gv["min_db"], "kanaal_db": gv["kanaal_db"], "aanpassend": True} if gv else {}))
                    if gv:
                        r = scan.zeef_gevoelig(r, scan.KANAAL_DB if mode_nu == "FM" else scan.MIN_DB)
                    gevonden += r
            self.scan_info["voortgang"] = int((n + 1) / len(mids) * 100)
        lijst = []
        if breed and lo >= 84_000_000 and hi <= 87_500_000:
            samen = scan.raster_100k(gevonden)      # 3,5m: zenders op het 100 kHz-raster
        elif breed:
            samen = scan.samenvoegen_breed(gevonden)
        else:
            samen = scan.samenvoegen(gevonden, 7000 if mode_nu == "FM" else 0)
        for fq, db in samen:
            sn = scan.sn_breed(db) if breed else (db if mode_nu == "FM" else scan.sn_schatting(db))
            if mode_nu == "FM" and fq > 30_000_000 and abs(fq - round(fq / 6250) * 6250) < 2600:
                fq = round(fq / 6250) * 6250       # smalle FM op VHF/UHF: kanaalraster 6,25 kHz
            r = {"f": int(round(fq / 10) * 10), "db": round(db, 1), "sn": round(float(sn), 1)}
            if fq < 1_800_000:                # MG: afwijking van het 9 kHz-raster
                r["raster"] = int(round(fq - round(fq / 9000) * 9000))
            k = cb_kanaal(fq) or vhf_kanaal(fq)
            if k:
                r["cb"] = k
            if luchtvaart.in_band(fq) and is_am(mode_nu):
                kf, nm, soort = luchtvaart.indelen(fq)
                if soort:                      # luchtvaart: op het kanaal zetten + kanaalnaam
                    r["f"], r["lv"] = kf, nm + (" (offset)" if soort == "offset" else "")
            lijst.append(r)
        self.scan_info.update(bezig=False, voortgang=100, lijst=lijst)
        self.hc = None                        # weer normaal afstemmen
        self.weggooien = 1
        print(t(f"Scan {self.scan_info['band']}: {len(lijst)} draaggolven gevonden", f"Scan {self.scan_info['band']}: {len(lijst)} carriers found"))

    # -- luchtvaart: VERZAMELEN (steeds de hele band afzoeken en bijhouden wat er gebruikt wordt)
    def verzamel_info(self):
        return {"aan": self.lv.aan, "rondes": self.lv.rondes, "n": len(self.lv.lijst()),
                "voortgang": self.lv_voortgang}

    def verzamel_ronde(self):
        """Eén keer de hele luchtvaartband af (± 10 s): brede vensters (zo breed als de dongle
        betrouwbaar ziet), want vliegverkeer praat kort; hoe vaker rond, hoe meer je vangt."""
        lo, hi = luchtvaart.LO, luchtvaart.HI
        if self.if_bw and self.if_bw < WFM_IF:
            self.zet_if("WFM")                     # breed tuner-filter (1 MHz): minder vensters per ronde
        br = scan.bruikbaar(self.if_bw)
        stap = max(br - scan.DC_RAND, 60_000)
        mids, c = [], lo + scan.DC_RAND + 2_000
        while c - br < hi:
            mids.append(int(c))
            c += stap
        self.abuf.leeg()
        f_start = self.staat.get()["f"]
        gevonden = []
        for n, m in enumerate(mids):
            nu = self.staat.get()
            if self.stop or not self.lv.aan or nu["f"] != f_start or not is_am(nu["mode"]):
                if self.lv.aan and not self.stop:      # zelf afgestemd of andere mode: verzamelen stopt
                    self.lv.aan = False
                    print(t("Verzamelen luchtvaart gestopt (afgestemd)", "Airband collecting stopped (tuned)"))
                self.hc = None
                self.if_gewenst = None
                self.lv_voortgang = 0
                return                             # afgestemd of gestopt: deze ronde telt niet
            self.dev.zet_frequentie(m)
            self.leeg_wachtrij()
            self.lees()
            self.lees()                            # inslingeren na het verzetten
            P = scan.spectrum([self.lees() for _ in range(scan.BLOKKEN)])
            if P is not None:
                gevonden += scan.draaggolven(P, m, lo, hi, self.if_bw)
            self.lv_voortgang = int((n + 1) / len(mids) * 100)
            if n % 4 == 3:                         # paneel blijft bijgewerkt tijdens de ronde
                self.status = self.maak_status(nu, melding=t("Verzamelen luchtvaart…", "Collecting airband…"))
        samen = scan.samenvoegen(gevonden)
        self.lv.ronde([(fq, float(scan.sn_schatting(db))) for fq, db in samen])
        self.lv_voortgang = 0
        self.hc = None
        self.weggooien = 1
        self.if_gewenst = None                     # straks weer het gewone tuner-filter

    # -- diagnose: houdt de pc het bij?
    def diagnose(self):
        nu = time.time()
        if nu - self.diag_t < 5:
            return
        tekort = self.abuf.tekorten - self.diag_tekort
        verloren = self.verloren - self.diag_verloren
        self.diag_tekort, self.diag_verloren, self.diag_t = self.abuf.tekorten, self.verloren, nu
        cpu = self.t_blok / (dsp.BLOK / (self.dev_fs or dsp.FS)) * 100
        if self.staat.scanner is not None:
            tekort = 0          # scanner verspringt steeds: korte gaatjes in het geluid zijn normaal
        ok = tekort == 0 and verloren == 0 and cpu < 85
        volledig = f"CPU {cpu:.0f}%" + ("" if ok else t(f" · haperingen: geluid {tekort}, blokken {verloren}", f" · dropouts: audio {tekort}, blocks {verloren}"))
        # Op het display alleen melden als het vaker gebeurt (2 van de laatste 3 metingen = binnen ±15 s);
        # een los foutje (Windows die even iets anders doet) blijft alleen in het zwarte venster staan.
        # Aanleiding: af en toe een melding terwijl het geluid gewoon goed bleef.
        hist = getattr(self, "diag_hist", [])[-2:] + [not ok]
        self.diag_hist = hist
        self.diag = volledig if sum(hist) >= 2 else f"CPU {cpu:.0f}%"
        extra = ""
        dec = self.dab.sub.decoder if (self.dev_fs == dab.FS and self.dab is not None and self.dab.sub) else None
        if dec is not None and hasattr(dec, "au_fouten"):
            vorig = getattr(self, "diag_dab", (0, 0, 0))
            nu_d = (dec.au_goed, dec.au_fouten, dec.sf_kwijt)
            self.diag_dab = nu_d
            goed, fout, kwijt = (max(0, a - b) for a, b in zip(nu_d, vorig))
            extra = t(f"· DAB: AU goed {goed}, fout {fout}, frames kwijt {kwijt}", f"· DAB: AU good {goed}, bad {fout}, frames lost {kwijt}")
        elif self.rx.mode == "WFM":
            # RDS-diagnose per pad (smal = na het kanaalfilter, breed = vóór het filter)
            delen = []
            for naam, dm in (("smal", self.rx.rds.dec), ("breed", self.rx.rds_b.dec)):
                vorig = getattr(self, "diag_rds_" + naam, (0, 0, 0))
                nu_r = (dm.goed, dm.schoon, dm.hersteld)
                setattr(self, "diag_rds_" + naam, nu_r)
                g, sc, h = (max(0, a - b) for a, b in zip(nu_r, vorig))
                delen.append(t(f"{naam} {g} gr ({sc} foutloos, {h} hersteld)", f"{naam} {g} gr ({sc} clean, {h} repaired)") + f" PI {dm.pi or 0:04X} PS '{dm.ps_tekst.strip()}'")
            extra = f"· RDS {' | '.join(delen)} · BW {self.rx.bw_nu // 1000} · breed-dc {self.rx.breed_dc:.0f} kHz"
        print(time.strftime("%H:%M:%S"), volledig, extra, f"· RF {self.gains[self.gain_i]:.1f} dB",
              t(f"· piek {self.rx.piek:.2f}", f"· peak {self.rx.piek:.2f}") + f" · clip {self.rx.clip * 100:.3f}%", t(f"· RF-wissels {self.gain_wissels}", f"· RF changes {self.gain_wissels}"),
              "· OVL" if self.ovl else "")
        self.gain_wissels = 0

    # -- hoofdlus
    def auto_gain(self, s, clip, piek):
        """Automatische RF-versterking. Korte storingspulsen die de ADC even raken tellen
        niet; pas als sterke zenders de ADC echt vol drukken (>0,05% van de samples in
        meerdere blokken) is het oversturing."""
        a = self.agc
        if clip > 5e-4:
            a[0] += 1
        a[1] = max(a[1], piek)
        a[3] += 1
        if a[3] >= 12:
            self.ovl = a[0] >= 3
            if s["rf_auto"]:
                grens = 0.5 if s["mode"] == "DAB" else 0.35
                if self.ovl:
                    self.zet_gain(self.gain_i - 1)
                    a[2] = 0
                elif a[1] < grens:
                    a[2] += 1
                    if a[2] >= 4 and self.gains[min(self.gain_i + 1, len(self.gains) - 1)] <= s["rf_max_db"]:
                        self.zet_gain(self.gain_i + 1)
                        a[2] = 0
                else:
                    a[2] = 0
            a[0], a[1], a[3] = 0, 0.0, 0

    # -- DAB
    def _dab_geluid(self, x, sr):
        with self.dab_lock:
            self.dab_audio.append((x, sr))
            while len(self.dab_audio) > 200:
                self.dab_audio.popleft()

    def _dab_demo_klaar(self):
        if DEMO and self.dab_demo is None:
            import dab_demo
            dab.AAC_960 = False            # het demogeluid heeft frames van 1024 samples
            self.dab_demo = dab_demo.DemoDab(BRON)

    def dab_stap(self, s):
        if self.dab is None:
            self.dab = dab.DabOntvanger(self._dab_geluid)
        self.zet_if("DAB")
        f = s["f"]
        kan = dab.kanaal_naam(f) or dab.kanaal_bij(f)[0]
        if self.hc != f:
            if DEMO and self.dab_demo is None:
                self.status = self.maak_status(s, melding="DAB-demozender wordt gemaakt…")
                self._dab_demo_klaar()
            self.hc = f
            if not DEMO:
                self.dev.zet_frequentie(f)
            self.leeg_wachtrij()
            self.weggooien = 2
            self.dab.reset()
            with self.dab_lock:
                self.dab_audio.clear()
            self.abuf.leeg()
            self.naar48 = Naar48k()
        # welke zender? (FILTER-knop, zenderlijst of geheugen)
        wens = s["dab_sid"].get(kan)
        if self.staat.dab_actie:
            richting, self.staat.dab_actie = self.staat.dab_actie, 0
            sids = [x["sid"] for x in self.dab.ens.zenders()]
            if sids:
                huidig = self.dab.gekozen_sid or self.dab.zoek_sid
                i = sids.index(huidig) if huidig in sids else -1
                wens = sids[(i + richting) % len(sids)]
                self.staat.opdracht({"cmd": "dab_kies", "sid": wens})
        if wens is not None and wens not in (self.dab.zoek_sid, self.dab.gekozen_sid):
            self.dab.kies(wens)
            with self.dab_lock:
                self.dab_audio.clear()
            self.abuf.leeg()
            self.naar48 = Naar48k()
        raw = self.lees()
        if self.weggooien > 0:
            self.weggooien -= 1
            return
        t0 = time.perf_counter()
        self.dab.voer_u8(raw.tobytes() if hasattr(raw, "tobytes") else raw)
        with self.dab_lock:
            blokken = list(self.dab_audio)
            self.dab_audio.clear()
        self.opname(s["rec"])
        if blokken:
            audio = np.concatenate([self.naar48(x, sr) for x, sr in blokken])
            vol = (s["vol"] / 20.0) ** 2 * 2.0
            self.abuf.schrijf(audio * vol)
            if UIT2 is not None:
                UIT2.schrijf(audio)                 # tweede uitgang: vol niveau, los van VOL
            self.vid_schrijf(audio)
            if self.wav is not None:
                self.wav.schrijf(audio)
        dt = time.perf_counter() - t0
        self.t_blok += 0.1 * (dt - self.t_blok)
        if dt > 1.0:
            print(time.strftime("%H:%M:%S"), t(f"Let op: signaalbewerking stond {dt:.1f} s stil (pc druk bezig?)", f"Note: signal processing stalled for {dt:.1f} s (PC busy?)"))
        x = np.asarray(raw[::5], np.float32)
        clip = float(np.mean((x <= 0) | (x >= 255)))
        piek = float(np.percentile(np.abs(x - 127.4), 99.9) / 128.0)
        self.dab_dbfs = 0.8 * self.dab_dbfs + 0.2 * 10 * np.log10(np.mean(((x - 127.4) / 128.0) ** 2) + 1e-12)
        self.rx.piek, self.rx.clip = piek, clip
        self.auto_gain(s, clip, piek)
        self.diagnose()
        st = self.dab.status()
        self.status = self.maak_status(s, dabst=st)
        self.dablog.meet(kan, f, st)

    def dab_scan(self):
        """Alle DAB-kanalen 5A-13F langs: waar zit een ensemble?"""
        self.abuf.leeg()
        self._dab_demo_klaar()
        lijst = []
        per_blok = dsp.BLOK / dab.FS
        for n, (kan, f) in enumerate(dab.KANALEN):
            if self.stop:
                break
            self.hc = f
            if not DEMO:
                self.dev.zet_frequentie(f)
            self.leeg_wachtrij()
            self.lees()
            self.lees()
            rx = dab.DabOntvanger()
            for b in range(int(1.8 / per_blok)):
                rx.voer_u8(self.lees().tobytes())
                if b == int(0.7 / per_blok) and rx.frames == 0:
                    break                                      # geen DAB-signaal
                if rx.ens.label and rx.ens.zenders() and rx.frames >= 12:
                    break
            st = rx.status()
            if st["ensemble"] or (rx.frames > 3 and st["fic"] > 30):
                lijst.append({"f": f, "kanaal": kan, "dab": True, "ensemble": st["ensemble"] or "?", "db": st["snr"],
                              "eid": st["eid"], "snr": st["snr"], "fic": st["fic"], "zenders": len(st["zenders"]),
                              "tii": " ".join(f"{t['main']}/{t['sub']}" for t in st["tii"])})
                self.dablog.meet(kan, f, st)
            self.scan_info["voortgang"] = int((n + 1) / len(dab.KANALEN) * 100)
            self.scan_info["lijst"] = list(lijst)
        self.scan_info.update(bezig=False, voortgang=100, lijst=lijst)
        self.hc = None
        self.weggooien = 1
        print(t(f"DAB-scan: {len(lijst)} ensembles gevonden", f"DAB scan: {len(lijst)} ensembles found"))

    def run(self):
        """Nooit vastlopen: bij een onverwachte fout melden in het zwarte venster en doorgaan."""
        import traceback
        fouten = []
        while not self.stop:
            try:
                self._lus()
            except Exception:
                print(t("ONVERWACHTE FOUT (ontvanger draait door):", "UNEXPECTED ERROR (receiver keeps running):"))
                traceback.print_exc()
                self.hc = None
                nu = time.time()
                fouten = [t for t in fouten if nu - t < 30] + [nu]
                if len(fouten) >= 5:
                    # steeds dezelfde fout: signaalbewerking en dongle opnieuw beginnen
                    print(t("Herhaalde fouten: signaalbewerking en dongle worden opnieuw gestart.", "Repeated errors: restarting signal processing and dongle."))
                    try:
                        self.rx = dsp.Ontvanger()
                        self.sluit_dev()
                    except Exception:  # noqa: BLE001
                        traceback.print_exc()
                    self.tijdelijk("Herhaalde fout – ontvanger opnieuw gestart (zie zwarte venster)", 10)
                    fouten = []
                    time.sleep(2)
                time.sleep(0.5)

    def _lus(self):
        while not self.stop:
            s = self.staat.get()
            if not s["aan"]:
                self.opname(False)
                self.sluit_dev()
                self.abuf.leeg()
                self.status = self.maak_status(s, uit=True)
                time.sleep(0.1)
                continue
            if self.dev is None:
                try:
                    self.open()
                    self.hc = None
                    self.driver_ontbreekt = False
                except SdrFout as e:
                    self.driver_ontbreekt = getattr(e, "code", None) == -12   # WinUSB-driver ontbreekt
                    if str(e) != getattr(self, "_laatste_openfout", None):
                        self._laatste_openfout = str(e)
                        print(str(e), flush=True)
                        if getattr(e, "uitleg", None):
                            print("  -> " + e.uitleg, flush=True)
                    self.status = self.maak_status(s, melding=str(e))
                    time.sleep(3)
                    continue
            gewenst = dab.FS if s["mode"] == "DAB" else dsp.FS
            if self.dev_fs != gewenst and time.time() - self.staat.t_band < 1.0:
                # nog aan de BAND-knop aan het draaien: de dongle pas omschakelen (duurt een
                # paar seconden) als de knop een seconde stilstaat, anders loopt alles vast
                self.leeg_wachtrij()
                self.abuf.leeg()
                self.status = self.maak_status(s, melding="Band wisselen…")
                time.sleep(0.05)
                continue
            if self.dev_fs != gewenst:            # DAB <-> rest: dongle opnieuw openen met andere samplerate
                self.sluit_dev()
                self.hc = None
                self.abuf.leeg()
                self.abuf.zet_dab(s["mode"] == "DAB")
                continue
            if self.staat.heropen:              # andere dongle gekozen
                self.staat.heropen = False
                self.sluit_dev()
                self.hc = None
                continue
            if self.staat.hf_wissel:
                self.staat.hf_wissel = False
                if not DEMO and self.dev is not None:
                    hf = s["hf_dongle"].get(self.dev.sleutel)
                    if hf is not None:
                        self.dev.zet_hf_ingang(hf)
                        self.hc = None
                        print(t("HF-ingang: ", "HF input: ") + (t("ja – onder 28,8 MHz direct sampling", "yes – direct sampling below 28.8 MHz") if hf else t("nee – tuner vanaf 24 MHz", "no – tuner from 24 MHz")))
            if self.staat.bias_wissel:
                self.staat.bias_wissel = False
                if not DEMO and self.dev is not None:
                    self.dev.zet_biastee(s["biastee"])
                print(t("Bias-T: ", "Bias-T: ") + (t("aan – 4,5 V op de antenne-aansluiting", "on – 4.5 V on the antenna input") if s["biastee"] else t("uit", "off")))
            if self.staat.kalibreer and s["mode"] != "DAB":
                self.kalibreer_stap(s)
            if self.scan_vraag is not None:
                try:
                    self.voer_scan_uit()
                except SdrFout as e:
                    self.scan_info.update(bezig=False, fout=str(e))
                continue
            if self.lv.aan:
                if not (s["aan"] and is_am(s["mode"]) and luchtvaart.in_band(s["f"])):
                    self.lv.aan = False            # band, mode of AAN/UIT veranderd: verzamelen stopt
                    print(t("Verzamelen luchtvaart gestopt", "Airband collecting stopped"))
                else:
                    try:
                        self.verzamel_ronde()
                    except SdrFout as e:
                        self.lv.aan = False
                        print("Verzamelen:", e)
                    continue
            if s["mode"] == "DAB":
                try:
                    self.dab_stap(s)
                except SdrFout as e:
                    self.status = self.maak_status(s, melding=str(e))
                    self.sluit_dev()
                    time.sleep(2)
                continue
            iss_hier = self.staat.iss and s["mode"] == "FM" and s["f"] == iss.F_SSTV
            if iss_hier and ISS is not None:
                ISS.ververs()                        # baangegevens: hooguit eens per 12 uur van internet
                dop = ISS.doppler()                  # het ISS komt met ± 7 km/s langs: tot ± 10 kHz ernaast
                self.iss_dop = dop if (ISS.demo or ISS.nu() is None or ISS.nu()[0] > -3) else 0.0
            else:
                self.iss_dop = 0.0
            f_rx = s["f"] + int(round(self.iss_dop))  # hier ontvangen we echt
            try:
                self.zet_if(s["mode"])
                self.afstemmen(f_rx, s["mode"] == "WFM")
                raw = self.lees()
            except SdrFout as e:
                self.status = self.maak_status(s, melding=str(e))
                self.sluit_dev()
                time.sleep(2)
                continue
            if self.weggooien > 0:
                self.weggooien -= 1
                continue

            t0 = time.perf_counter()
            self.rx.zet_filter(s["mode"], s["bw"])
            self.rx.nb = s["nb"]
            self.rx.ruisfilter.nr = s["nr"]
            self.rx.ruisfilter.notch = s["notch"]
            self.rx.mono = s["mono"]
            self.rx.wfm_sql = s["wfm_sql"]
            self.rx.am_sql = am_sql_hier(s) and s.get("am_sql", True)   # AM-squelch: alleen boven 30 MHz (luchtvaart)
            self.rx.auto_mode = s["auto_mode"] and s["mode"] not in ("WFM", "CW", "RTTY") and not iss_hier
            self.rx.sstv_aan = iss_hier
            self.rx.sstv_dop = f_rx - s["f"]
            self.rx.fm_altijd_open = iss_hier
            self.rx.ais_aan = is_ais(s)
            self.rx.atis_aan = is_marifoon(s) and not self.rx.ais_aan
            self.rx.atis.freq = s["f"]
            digi = s["mode"] not in ("WFM", "FM", "DAB")
            self.rx.navtex_aan = digi and navtex.is_navtex(s["f"])
            self.rx.dschf_aan = digi and navtex.is_dsc_hf(s["f"])
            self.rx.navtex.freq = self.rx.dschf.freq = s["f"]
            if self.staat.cw_wis:
                self.staat.cw_wis = False
                self.rx.cw.wis()
                self.rx.rtty.wis()
                self.rx.atis.wis()
                self.rx.ais.wis()
                self.rx.navtex.wis()
                self.rx.dschf.wis()
                self.rx.sstv.wis()
            if (s["f"], s["mode"]) != self.vorig_station:
                self.vorig_station = (s["f"], s["mode"])
                self.rx.nieuw_station()
            vol = (s["vol"] / 20.0) ** 2 * 2.0
            if self.sc_fase == "zoek" and s["mode"] != "FM":
                vol = 0.0                          # scanner zoekt: geen ruis tussen de kanalen door
            elif self.sc_fase == "stop" and s["mode"] == "WFM" and not self.rx.fm_open:
                vol = 0.0                          # gestopt, maar zender weg: ook stil (squelch staat in WFM uit)
            audio = self.rx.verwerk(raw, f_rx - self.hc, 1.0)   # opnames: altijd op vol niveau
            self.abuf.schrijf(audio * vol)                          # luisteren: met de VOL-knop
            if UIT2 is not None:
                UIT2.schrijf(audio)                     # tweede uitgang (decoder): vol niveau, los van VOL
            self.vid_schrijf(audio)                     # onafhankelijk van de VOL-knop
            if self.wv.aan:
                try:
                    self.wv.voed(raw, s["f"], f_rx - self.hc, s["mode"],
                                 self.gains[self.gain_i] if self.gains else 0.0)
                except Exception as e:             # de waterval mag de ontvangst nooit hinderen
                    print(t("Waterval:", "Waterfall:"), e, flush=True)
            self.opname(s["rec"])
            if self.wav is not None:
                self.wav.schrijf(audio)
            self.iq_beheer(s)
            dt = time.perf_counter() - t0
            self.t_blok += 0.1 * (dt - self.t_blok)
            if dt > 1.0:
                print(time.strftime("%H:%M:%S"), f"Let op: signaalbewerking stond {dt:.1f} s stil (pc druk bezig?)")

            self.auto_gain(s, self.rx.clip, self.rx.piek)
            self.auto_mode_stap(s)
            self.scanner_stap(s)
            self.diagnose()
            self.status = self.maak_status(s)
            self.log.meet(self.status)
        self.opname(False)
        self.sluit_dev()

    def auto_mode_stap(self, s):
        """AUTO-mode: herkende mode overnemen (AM-familie blijft: SAM blijft SAM)."""
        if not self.rx.auto_mode:
            return
        bi = band_index(s["f"])
        vast = VASTE_MODE.get(BANDEN[bi][0]) if bi is not None else None
        if vast:
            # kanaalbanden met één soort uitzending (PMR, LPD, marifoon, luchtvaart): daar nooit naar USB/LSB.
            # Een portofoon die een paar honderd Hz naast het kanaal zit, leek anders "eenzijdig" = USB (1.16.23)
            if s["mode"] != vast and not (vast == "AM" and is_am(s["mode"])):
                print(t(f"AUTO-mode: {s['mode']} -> {vast} op {f_txt(s['f'])} ({BANDEN[bi][0]})", f"AUTO mode: {s['mode']} -> {vast} on {f_txt(s['f'])} ({BANDEN[bi][0]})"))
                self.staat.opdracht({"cmd": "zet_mode", "mode": vast})
            self.rx.mh.oordelen = []
            return
        wfm_band = bi is not None and BANDEN[bi][5] == "WFM"     # FM-omroep en 3,5m: breed
        if wfm_band and s["mode"] == "FM":
            # smalle FM hoort hier niet (3,5m op smalle FM 9 kHz klinkt nergens naar)
            print(t(f"AUTO-mode: FM -> WFM op {f_txt(s['f'])} (omroepband)", f"AUTO mode: FM -> WFM on {f_txt(s['f'])} (broadcast band)"))
            self.staat.opdracht({"cmd": "zet_mode", "mode": "WFM"})
            return
        am_band = bi is not None and BANDEN[bi][5] is None        # MG/KG-omroepbanden (AM-familie): geen FM
        if am_band and s["mode"] in ("FM", "WFM"):
            # scanner op MG kon in "FM A" ±30 s blijven hangen
            print(t(f"AUTO-mode: {s['mode']} -> AM op {f_txt(s['f'])} (AM-omroepband)", f"AUTO mode: {s['mode']} -> AM on {f_txt(s['f'])} (AM broadcast band)"))
            self.staat.opdracht({"cmd": "zet_mode", "mode": "AM"})
            return
        v = self.rx.mh.voorstel()
        if v == "FM" and wfm_band:
            v = "WFM"
        if v == "FM" and am_band:
            return
        if not v or v == s["mode"] or (v == "AM" and is_am(s["mode"])):
            return
        self.rx.mh.oordelen = []
        print(t(f"AUTO-mode: {s['mode']} -> {v} op {f_txt(s['f'])}  {self.rx.mh.kenmerk}", f"AUTO mode: {s['mode']} -> {v} on {f_txt(s['f'])}  {self.rx.mh.kenmerk}"))
        self.staat.opdracht({"cmd": "zet_mode", "mode": v})

    def scanner_stap(self, s):
        """Scanner: kanaal voor kanaal door de band; stoppen bij signaal,
        verder als het signaal SCAN_WACHT seconden weg is."""
        sc = self.staat.scanner
        if sc is None or s["mode"] == "DAB":
            self.sc_fase = None
            return
        gevoelig = bool(s.get("scan_gevoelig"))
        if s["mode"] == "WFM":
            # WFM: op de S/N zelf (niet de squelch, die pas bij 5 dB opengaat en bij 2 dB dicht);
            # een zwakke, wegdraaiende tropo-zender werd anders voorbijgelopen
            signaal = self.rx.sn >= (SCAN_SN_WFM_GEVOELIG if gevoelig else SCAN_SN_WFM)
        elif s["mode"] == "FM":
            signaal = self.rx.fm_open
        else:
            signaal = self.rx.sn >= (SCAN_SN_AM_GEVOELIG if gevoelig else SCAN_SN_AM)
        if self.sc_fase is None:
            self.sc_fase, self.sc_n, self.sc_weg = "zoek", 0, None
        if self.sc_fase == "zoek":
            self.sc_n += 1
            # WFM: iets langer luisteren (filter en S/N moeten zich instellen), gevoelig nog langer
            nodig = SCAN_BLOKKEN if s["mode"] != "WFM" else (8 if gevoelig else 6)
            if self.sc_n < nodig:
                return
            if signaal and s["f"] not in sc["skip"] and s["f"] not in s["scan_skip"]:
                self.sc_fase, self.sc_weg, self.sc_n = "stop", None, 0
                return
            self.scanner_volgende(s, sc)
            return
        # gestopt op een signaal
        self.sc_n += 1
        self.sc_mis = 0 if signaal else getattr(self, "sc_mis", 0) + 1
        if self.sc_n <= SCAN_BEVESTIG and self.sc_mis >= 3:
            # was maar een piekje (bijv. buurzender): door. Pas na 3 blokken op rij zonder signaal,
            # zodat een fadende zender (tropo) niet meteen wordt verlaten.
            self.scanner_volgende(s, sc)
            return
        if sc["verder"]:
            sc["verder"] = False
            self.scanner_volgende(s, sc)
        elif signaal:
            self.sc_weg = None
        elif self.sc_weg is None:
            self.sc_weg = time.time()
        elif time.time() - self.sc_weg > SCAN_WACHT:
            self.scanner_volgende(s, sc)

    def scanner_volgende(self, s, sc):
        if "grenzen" not in sc:                # band onthouden waarin de scanner begon
            i = band_index(s["f"])
            sc["grenzen"] = (BANDEN[i][1], BANDEN[i][2]) if i is not None else (F_MIN, F_MAX)
        lo, hi = sc["grenzen"]
        for _ in range(200):                   # overgeslagen frequenties voorbij
            self.staat.opdracht({"cmd": "tune", "dir": sc["richting"], "_scanner": True})
            with self.staat.lock:
                d = self.staat.d
                st = max(d["stap"], 1)
                if d["f"] > hi:                    # einde band: vooraan opnieuw
                    d["f"] = -(-lo // st) * st
                elif d["f"] < lo:
                    d["f"] = hi // st * st
                if st == luchtvaart.STAP:          # 8,33 kHz: op het luchtvaartraster blijven
                    d["f"] = luchtvaart.raster(d["f"])
                    if d["f"] > hi:
                        d["f"] = luchtvaart.volgende(d["f"], -1)
                f = d["f"]
                vast = f in d["scan_skip"]
            if f not in sc["skip"] and not vast:
                break
        sc["verder"] = False
        self.sc_fase, self.sc_n, self.sc_weg, self.sc_mis = "zoek", 0, None, 0
        self.rx.sn = 0.0                           # S/N opnieuw opbouwen op het nieuwe kanaal
        self.rx.fm_open = False

    def kalibreer_stap(self, s):
        """Frequentiecorrectie: de afwijking die de afstemindicator ziet, terugrekenen naar
        ppm van het kristal van deze dongle en per dongle bewaren."""
        actie, self.staat.kalibreer = self.staat.kalibreer, None
        dev = self.dev
        if dev is None:
            return
        oud = getattr(dev, "ppm", 0)
        if actie == "wis":
            nieuw = 0
        else:
            af = self.rx.afwijking
            if af is None or s["mode"] not in ("WFM", "FM", "AM", "SAM", "SAM-L", "SAM-U"):
                self.tijdelijk("Kalibreren: stem af op een sterke zender (FM of AM) – de afstemindicator moet iets tonen", 6)
                return
            fout = -float(af) / s["f"] * 1e6          # station lijkt lager te liggen = kristal te snel
            nieuw = oud + fout
            if abs(nieuw) > 200:
                self.tijdelijk(f"Kalibreren: afwijking te groot ({nieuw:+.0f} ppm) – staat de zender op de juiste frequentie?", 6)
                return
        dev.zet_ppm(nieuw)
        sl = getattr(dev, "sleutel", "DEMO")
        with self.staat.lock:
            self.staat.d["ppm_dongle"] = dict(self.staat.d["ppm_dongle"], **{sl: dev.ppm})
        self.staat._bewaar_na = time.time()
        self.hc = None
        self.rx.nieuw_station()
        print(t(f"Frequentiecorrectie: {oud:+d} -> {dev.ppm:+d} ppm ({sl})", f"Frequency correction: {oud:+d} -> {dev.ppm:+d} ppm ({sl})"))
        self.tijdelijk(f"Frequentiecorrectie dongle: {dev.ppm:+d} ppm (was {oud:+d})", 6)

    def tijdelijk(self, tekst, sec):
        self.tijd_melding = (tekst, time.time() + sec)

    def dongle_status(self):
        dev = self.dev
        if DEMO:
            return {"naam": "DEMO", "sleutel": "DEMO", "ppm": getattr(dev, "ppm", 0) if dev else 0,
                    "v4": True, "hf_ingang": None, "lijst": [], "kop": "SDR V4 · 0,15 MHz – 1,7 GHz"}
        if dev is None:
            return None
        return {"naam": f"{dev.product or dev.naam} · tuner {TUNERS.get(dev.tuner, dev.tuner)}"
                        + (f" · serienr. {dev.serie}" if dev.serie else ""),
                "sleutel": dev.sleutel, "ppm": dev.ppm, "v4": dev.is_v4,
                "hf_ingang": None if dev.is_v4 else dev.hf_ingang,
                "lijst": getattr(self, "dongles", []), "kop": dev.bereik()}

    def maak_status(self, s, uit=False, melding="", dabst=None):
        st = self._maak_status(s, uit, melding, dabst)
        tm = getattr(self, "tijd_melding", None)
        if tm and not melding:
            if time.time() < tm[1]:
                st["melding"] = tm[0]
            else:
                self.tijd_melding = None
        st["dongle"] = self.dongle_status()
        if st["dongle"] is not None:
            st["dongle"]["biastee"] = bool(s.get("biastee"))
            st["dongle"]["biastee_kan"] = DEMO or bool(getattr(self.dev, "_heeft_biastee", False))
        st["driver_ontbreekt"] = bool(getattr(self, "driver_ontbreekt", False))
        self._sinpo_bij(st, uit or bool(melding))
        return st

    def iss_info(self, s):
        """Korte ISS-stand voor het paneel (elke statusronde)."""
        if ISS is None:
            return None
        st = ISS.status()
        st.pop("lijst", None)
        st["doppler_nu"] = int(round(getattr(self, "iss_dop", 0.0)))
        st["hier"] = s["mode"] == "FM" and s["f"] == iss.F_SSTV
        st["sstv"] = self.rx.sstv.info()
        return st

    def _sinpo_bij(self, st, overslaan):
        """Meetgeschiedenis (laatste 30 s) voor de SINPO in het DX-logboek.
        Twee metingen per seconde; bij een andere frequentie of mode begint hij opnieuw."""
        nu = time.time()
        sleutel = (st.get("f"), st.get("mode"))
        h = getattr(self, "sinpo_hist", None)
        if h is None or self.sinpo_sleutel != sleutel:
            self.sinpo_hist, self.sinpo_sleutel, h = [], sleutel, []
        if overslaan or not st.get("aan") or (h and nu - h[-1][0] < 0.5):
            return
        if st.get("mode") == "WFM":
            buur = float(self.rx.buur_db)
        elif str(st.get("mode", "")).startswith(("AM", "SAM")):
            buur = float(self.rx.buur_am_db)
        else:
            buur = None
        h.append((nu, st["dbm"], st["sn"], buur))
        while h and nu - h[0][0] > 30:
            h.pop(0)

    def sinpo_meting(self):
        h = getattr(self, "sinpo_hist", None) or []
        return {"duur": round(h[-1][0] - h[0][0]) if len(h) > 1 else 0,
                "dbm": [x[1] for x in h], "sn": [x[2] for x in h],
                "buur": [x[3] for x in h if x[3] is not None]}

    def _maak_status(self, s, uit=False, melding="", dabst=None):
        rf = self.gains[self.gain_i] if self.gains else 0.0
        dbm = self.rx.s_dbfs - rf - s["smeter_kal_db"]
        if s["mode"] == "DAB":
            dbm = self.dab_dbfs - rf - s["smeter_kal_db"] + 10
            st = dabst if dabst is not None else (self.dab.status() if self.dab else None)
            snr = st["snr"] if st else 0.0
            return {
                "aan": s["aan"] and not uit, "f": s["f"], "band": "DAB", "band_i": band_index(s["f"]),
                "band_n": len(BANDEN), "cb": None, "kanaal": dab.kanaal_naam(s["f"]),
                "squelch": None, "stereo": None, "rds": None, "dab": None if uit else st,
                "af_tol": 0, "nb": False, "nr": False, "notch": False, "nb_pct": 0,
                "scan": self.scan_info["bezig"], "mode": "DAB", "bw": s["bw"], "stap": s["stap"], "vol": s["vol"],
                "rf": float(rf), "rf_auto": s["rf_auto"], "ovl": bool(self.ovl),
                "dbm": round(float(dbm), 1), "sn": round(float(snr), 1),
                "ruis": round(float(dbm - snr), 1), "rec": self.wav is not None,
                "bron": self.bron + (f" · {self.diag}" if self.diag else ""), "melding": melding,
            "paneel_naam": EIGEN["naam"], "eerste_start": EIGEN["eerste_start"], "versie": VERSIE_TOON,
                "hapert": "haperingen" in self.diag, "afwijking": None,
            }
        if s["f"] < HF_GRENS and getattr(self.dev, "is_v4", False):
            dbm += S_KAL_V4_HF_DB              # geijkt op de TEF (alleen MG/KG met de V4)
        elif S_KAL_FM_VAN <= s["f"] <= S_KAL_FM_TOT and getattr(self.dev, "is_v4", False):
            dbm += S_KAL_V4_FM_DB              # geijkt op de TEF (3,5m + FM-band met de V4)
        rds_info = self.rx.rds_dec().info() if s["mode"] == "WFM" and not uit else None
        return {
            "aan": s["aan"] and not uit, "f": s["f"], "band": band_naam(s["f"]),
            "band_i": band_index(s["f"]), "band_n": len(BANDEN), "cb": cb_kanaal(s["f"]),
            "vhf_kanaal": vhf_kanaal(s["f"]), "zee_kanaal": (navtex.kanaal(s["f"]) or [None])[0], "stap_kanaal": bool(kanaal_lijst(s["f"], s["stap"])),
            "lv": luchtvaart.naam(s["f"], 500), "lv25": luchtvaart.naam_25(s["f"], 500),
            "lv_off": luchtvaart.offset(s["f"]),
            "verzamel": self.verzamel_info(),
            "squelch": bool(self.rx.squelch) if (s["mode"] == "FM" or (s["mode"] == "WFM" and s["wfm_sql"])
                                                 or (am_sql_hier(s) and s.get("am_sql", True))) else None,
            "sql_uit": (s["mode"] == "WFM" and not s["wfm_sql"]) or (am_sql_hier(s) and not s.get("am_sql", True)),
            "stereo": (None if s["mode"] != "WFM" or uit else ("MONO" if s["mono"] else
                       ("STEREO" if self.rx.stereo and self.rx.stereo_b > 0.5 else ("ST ZWAK" if self.rx.stereo else "MONO")))),
            "rds": rds_info,
            # MPX-metingen (WFM): totale zwaai, pilot en RDS in kHz (gemeten op het brede signaal ±140 kHz,
            # los van het luisterfilter); bij een zwak signaal telt de ruis mee
            "mpx": (None if s["mode"] != "WFM" or uit else {
                "zwaai": round(float(self.rx.mpx_zwaai), 1),
                "pilot": round(float(self.rx.mpx_pilot), 1),
                "rds": round(float(self.rx.mpx_rds), 1),
                "betrouwbaar": bool(self.rx.sn >= 15),
                "spec": (None if self.rx.mpx_spec is None else [round(float(v), 1) for v in self.rx.mpx_spec])}),
            # AM-modulatiediepte in % (negatieve en positieve piek), alleen AM/SAM
            "ammod": (None if uit or not is_am(s["mode"]) else {
                "neg": round(float(self.rx.am_neg)), "pos": round(float(self.rx.am_pos)),
                "betrouwbaar": bool(self.rx.sn >= 25), "bruikbaar": bool(self.rx.sn >= 10),
                "scoop": (None if not self.rx.scoop or self.rx.scoop_env is None else
                          {"env": [round(float(v), 3) for v in self.rx.scoop_env],
                           "re": [round(float(v), 3) for v in self.rx.scoop_re]})}),
            "cw": self.rx.cw.info() if s["mode"] == "CW" and not uit and not scheepv_digi(s) else None,
            "rtty": self.rx.rtty.info() if s["mode"] == "RTTY" and not uit and not scheepv_digi(s) else None,
            "navtex": self.rx.navtex.info() if navtex.is_navtex(s["f"]) and s["mode"] not in ("WFM", "FM", "DAB") and not uit else None,
            "atis": (self.rx.atis.info() if is_marifoon(s) and not is_ais(s) and not uit else
                     self.rx.dschf.info() if navtex.is_dsc_hf(s["f"]) and s["mode"] not in ("WFM", "FM", "DAB") and not uit
                     else None),   # ATIS/DSC van schepen (marifoon), of DSC op MG/KG
            "ais": self.rx.ais.info() if is_ais(s) and not uit else None,            # AIS: schepen met naam en positie
            "iss": self.iss_info(s) if self.staat.iss and not uit else None,       # ISS: doppler, overkomst, SSTV
            "auto_mode": s["auto_mode"], "mode_herk": self.rx.mh.laatste if self.rx.auto_mode else None,
            "tx": ((self.zdb.zoek(s["f"], rds_info["pi"], rds_info["ps"]) or STATIONS.fm_zoek(s["f"], rds_info["pi"], self.zdb.qth))
                   if rds_info and rds_info["pi"] else None),   # zendmastlijst; anders Engelse zender uit Ofcom
            "logtx": (None if s["mode"] == "DAB" else dxlog.zoek_log(s["f"])),   # zender uit je eigen DX-logboek
            "rotor": ROTOR.status() if ROTOR else None,
            "tropo": TROPO.status() if TROPO else None,
            "iq": getattr(self, "iq_status", None),
            "af_tol": 2000 if s["mode"] == "WFM" else (300 if s["mode"] == "FM" else 30),
            "nb": s["nb"], "nr": s["nr"], "notch": s["notch"], "nb_pct": round(self.rx.nb_fractie * 100, 2),
            "scan": self.scan_info["bezig"],
            "mode": s["mode"], "bw": s["bw"], "stap": s["stap"], "vol": s["vol"],
            "bw_nu": int(self.rx.bw_nu) if s["mode"] == "WFM" else s["bw"], "bw_auto": s["mode"] == "WFM" and s["bw"] == 0,
            "rf": float(rf), "rf_auto": s["rf_auto"], "ovl": bool(self.ovl),
            "dbm": round(float(dbm), 1), "sn": round(float(self.rx.sn), 1),
            "ruis": round(float(self.rx.ruis_dbfs - rf), 1), "rec": self.wav is not None,
            "bron": self.bron + (f" · {self.diag}" if self.diag else ""), "melding": melding,
            "paneel_naam": EIGEN["naam"], "eerste_start": EIGEN["eerste_start"], "versie": VERSIE_TOON,
            "hapert": "haperingen" in self.diag,
            "afwijking": (None if self.rx.afwijking is None or uit else round(float(self.rx.afwijking))),
            "scanner": None if uit or self.staat.scanner is None else (self.sc_fase or "zoek"),
            "scanner_skip": len(self.staat.scanner["skip"]) if self.staat.scanner else 0,
            "scanner_vast": len(s["scan_skip"]),
            "scan_gevoelig": bool(s.get("scan_gevoelig")),
        }


# ---------------------------------------------------------------- web: ISS
def iss_plaatjes(n=24):
    """Bewaarde ISS-plaatjes, nieuwste eerst."""
    try:
        namen = [x for x in os.listdir(SSTV_MAP) if x.lower().endswith(".png")]
    except OSError:
        return []
    namen.sort(key=lambda x: os.path.getmtime(os.path.join(SSTV_MAP, x)), reverse=True)
    return namen[:n]


async def iss_lees(req):
    m = req.app["motor"]
    if ISS is None:
        return web.json_response({"tle": False})
    ISS.ververs()
    st = ISS.status()
    st["sstv"] = m.rx.sstv.info()
    st["aan"] = bool(req.app["staat"].iss)
    st["plaatjes"] = iss_plaatjes()
    st["map"] = SSTV_MAP
    return web.json_response(st)


async def iss_beeld(req):
    data = req.app["motor"].rx.sstv.png_nu()
    if data is None:
        return web.Response(status=404)
    return web.Response(body=data, content_type="image/png", headers={"Cache-Control": "no-store"})


async def iss_plaatje(req):
    naam = os.path.basename(req.query.get("naam", ""))
    pad = os.path.join(SSTV_MAP, naam)
    if not naam.lower().endswith(".png") or not os.path.isfile(pad):
        return web.Response(status=404)
    return web.FileResponse(pad, headers={"Cache-Control": "no-cache"})


async def iss_actie(req):
    try:
        c = await req.json()
    except ValueError:
        c = {}
    actie = c.get("actie")
    if actie == "map":                       # map met plaatjes openen in de Verkenner
        os.makedirs(SSTV_MAP, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(SSTV_MAP)       # noqa: S606 (eigen map)
            else:
                return web.json_response({"ok": False, "map": SSTV_MAP})
        except OSError as e:
            return web.json_response({"ok": False, "fout": str(e)})
        return web.json_response({"ok": True})
    if actie == "tle" and ISS is not None:
        ISS.ververs(dwing=True)
        return web.json_response({"ok": True})
    return web.json_response({"ok": False})


# ---------------------------------------------------------------- web
async def index(_req):
    # nooit uit de browsercache: na een update meteen het nieuwe paneel (geen Ctrl+F5 meer nodig)
    return web.FileResponse(os.path.join(BRON, "web", "index.html"),
                            headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"})


async def logboek_handler(req):
    dag = req.query.get("dag") or time.strftime("%Y-%m-%d")
    if dag not in logboek.dagen():
        d = logboek.dagen()
        dag = d[0] if d else dag
    data = await asyncio.get_running_loop().run_in_executor(None, logboek.overzicht, dag)
    return web.json_response(data)


async def dablog_handler(req):
    dagen = sorted((n[:-4] for n in os.listdir(DABLOG) if n.endswith(".csv")), reverse=True) if os.path.isdir(DABLOG) else []
    dag = req.query.get("dag") or (dagen[0] if dagen else time.strftime("%Y-%m-%d"))
    return web.json_response({"dag": dag, "dagen": dagen, "rijen": lees_dablog(dag)})


def samenvoegen(basis_pad):
    """Beeld (webm uit de browser) + geluid (wav) samenvoegen tot één mp4."""
    import subprocess
    webm, wav, mp4 = basis_pad + "_beeld.webm", basis_pad + "_geluid.wav", basis_pad + ".mp4"
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None, "ffmpeg ontbreekt (draai installeer.bat opnieuw) - beeld en geluid staan apart in de map video"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", webm, "-i", wav,
           "-map", "0:v:0", "-map", "1:a:0",
           "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-r", "15",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100", "-shortest", "-movflags", "+faststart", mp4]
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # geen extra venster
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0 or not os.path.exists(mp4):
        return None, "samenvoegen mislukt: " + (r.stderr.strip()[-200:] or "onbekende fout")
    import time
    for tmp in (webm, wav):           # Windows (virusscanner/indexer) houdt een bestand soms even vast
        for poging in range(10):
            try:
                os.remove(tmp)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.5 * (poging + 1))
        else:
            print(t("Video: tijdelijk bestand bleef staan (mag weg):", "Video: temporary file was left behind (may be deleted):"), os.path.basename(tmp))
    return mp4, ""


async def video_start(req):
    basis = req.app["motor"].vid_start()
    return web.json_response({"basis": basis})


async def video_stop(req):
    motor = req.app["motor"]
    pad = await asyncio.get_running_loop().run_in_executor(None, motor.vid_stop)
    if not pad:
        return web.json_response({"ok": False, "melding": "Geen video-opname actief"})
    with open(pad + "_beeld.webm", "wb") as fh:          # in stukken naar schijf (geen GB's in het geheugen)
        async for stuk in req.content.iter_chunked(1 << 20):
            fh.write(stuk)
    mp4, fout = await asyncio.get_running_loop().run_in_executor(None, samenvoegen, pad)
    if mp4:
        print(t("Video opgeslagen:", "Video saved:"), mp4)
        return web.json_response({"ok": True, "bestand": os.path.basename(mp4)})
    print("Video:", fout)
    return web.json_response({"ok": False, "melding": fout})


async def scan_start(req):
    req.app["motor"].scan_start()
    return web.json_response({"ok": True})


async def scan_status(req):
    return web.json_response(req.app["motor"].scan_info)


async def luchtvaart_lees(req):
    m = req.app["motor"]
    return web.json_response(dict(m.verzamel_info(), start=m.lv.start, lijst=m.lv.lijst()))


async def luchtvaart_actie(req):
    """VERZAMELEN in de luchtvaartband: start / stop / wis / csv / arc."""
    m = req.app["motor"]
    c = await req.json()
    a = c.get("actie")
    s = m.staat.get()
    if a == "start":
        if not (s["aan"] and is_am(s["mode"]) and luchtvaart.in_band(s["f"])):
            return web.json_response({"fout": t("Alleen in de band LUCHTVAART, mode AM",
                                                "Only in the AIRBAND band, mode AM")})
        m.staat.scanner = None
        m.lv.aan = True
        print(t("Verzamelen luchtvaart gestart", "Airband collecting started"))
    elif a == "stop":
        m.lv.aan = False
    elif a == "wis":
        m.lv.wis()
    elif a == "csv":
        pad = m.lv.csv(LUCHTVAART_MAP)
        print(t("Luchtvaartlijst opgeslagen:", "Airband list saved:"), pad)
        return web.json_response({"ok": True, "pad": pad})
    elif a == "arc":
        return web.json_response({"ok": True, "tekst": m.lv.arc_tekst()})
    return web.json_response(dict(m.verzamel_info(), ok=True))


def lees_geheugens():
    try:
        with open(GEHEUGENS, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def schrijf_geheugens(lijst):
    with open(GEHEUGENS, "w", encoding="utf-8") as fh:
        json.dump(lijst, fh, indent=1, ensure_ascii=False)


def met_band(lijst):
    """Geheugens voor het paneel, met de bandnaam erbij (niet opgeslagen, altijd actueel)."""
    return [dict(m, band=band_naam(m["f"])) for m in lijst]


async def mem_lijst(_req):
    return web.json_response(met_band(lees_geheugens()))


async def rotor_actie(req):
    """Rotorbesturing vanuit het venster ROTOR: instellen, draaien, stoppen, zoeken."""
    c = await req.json()
    a = c.get("actie")
    if a == "instellen":
        ROTOR.zet_cfg(c.get("soort", "uit"), c.get("adres"), c.get("poort") or None)
    elif a == "draai":
        try:
            ROTOR.opdracht("draai", az=float(str(c.get("az")).replace(",", ".")) % 360)
        except (TypeError, ValueError):
            return web.json_response({"fout": "Ongeldige richting"}, status=400)
    elif a in ("stop", "zoek"):
        ROTOR.opdracht(a, wat=c.get("wat", "sn"), sleutel=c.get("sleutel"))
    elif a == "vergeet":
        ROTOR.vergeet(c.get("sleutel"))
    elif a == "ijk":
        try:
            ROTOR.opdracht("ijk", richting=float(str(c.get("richting")).replace(",", ".")), antenne=c.get("antenne"))
        except (TypeError, ValueError):
            return web.json_response({"fout": "Ongeldige richting"}, status=400)
    elif a == "offset":
        try:
            ROTOR.zet_offset(float(str(c.get("waarde") or 0).replace(",", ".")))
        except ValueError:
            return web.json_response({"fout": "Ongeldige correctie"}, status=400)
    elif a == "aanslag":
        ROTOR.zet_aanslag(c.get("waarde"))
    elif a == "poorten":
        return web.json_response(rotor.com_poorten())
    return web.json_response(ROTOR.status())


async def mem_actie(req):
    c = await req.json()
    lijst = lees_geheugens()
    actie = c.get("actie")
    if actie == "toevoegen":
        s = req.app["staat"].get()
        ps = ""
        if s["mode"] == "WFM" and int(c.get("f") or s["f"]) == s["f"]:
            ps = ((req.app["motor"].status or {}).get("rds") or {}).get("ps", "")
        dabst = (req.app["motor"].status or {}).get("dab") or {}
        if (c.get("mode") or s["mode"]) == "DAB" and not ps:
            ps = c.get("label") or dabst.get("zender", "")
        naam = (str(c.get("naam") or "").strip() or ps or f_txt(s["f"]))[:40]
        item = {"naam": naam, "f": int(c.get("f") or s["f"]),
                "mode": c.get("mode") or s["mode"], "bw": int(c.get("bw") or s["bw"])}
        if item["mode"] == "DAB":
            item["sid"] = int(c.get("sid") or dabst.get("sid") or 0)
            item["kanaal"] = dab.kanaal_naam(item["f"])
        lijst.append(item)
        lijst.sort(key=lambda m: m["f"])
    elif actie == "verwijderen" and 0 <= int(c.get("i", -1)) < len(lijst):
        lijst.pop(int(c["i"]))
    elif actie == "hernoemen" and 0 <= int(c.get("i", -1)) < len(lijst):
        lijst[int(c["i"])]["naam"] = (str(c.get("naam") or "").strip() or lijst[int(c["i"])]["naam"])[:40]
    schrijf_geheugens(lijst)
    return web.json_response(met_band(lijst))


async def dxlog_voorstel(req):
    st = req.app["motor"].status or {}
    mem = next((m["naam"] for m in lees_geheugens() if m["f"] == st.get("f")), "")
    return web.json_response(dxlog.voorstel(st, mem, req.app["motor"].sinpo_meting()) if st.get("f") else {})


async def dxlog_opslaan(req):
    try:
        return web.json_response(dxlog.opslaan(await req.json()))
    except OSError as e:
        return web.json_response({"fout": f"Opslaan mislukt: {e}"}, status=500)


async def dxlog_importeer(req):
    data = await req.read()
    if not data or len(data) > 30_000_000:
        return web.json_response({"fout": "Bestand leeg of te groot."})
    return web.json_response(dxlog.importeer_excel(data))


async def banden_lijst(request):
    """Voor het kiesvenster van BAND en MODE."""
    return web.json_response({"banden": [{"naam": b[0], "van": b[1], "tot": b[2]} for b in BANDEN],
                              "modes": [m for m in dsp.MODES if m != "DAB"],
                              "breedtes": dsp.BREEDTES, "breedtes_wfm": dsp.BREEDTES_WFM, "stappen": STAPPEN})


async def dxlog_plaats(req):
    naam = req.query.get("naam", "")
    f_hz = dxlog.freq_hz(req.query.get("freq", "")) or None
    zdb = getattr(req.app["motor"], "zdb", None)
    return web.json_response(await asyncio.get_running_loop().run_in_executor(
        None, lambda: dxlog.zoek_plaats(naam, f_hz=f_hz, zdb=zdb)))


async def eigen_lees(req):
    return web.json_response(eigen.gegevens())


def _eigen_zoek(q):
    """Plaats opzoeken voor EIGEN LUISTERPOST: eerst NL/buurlanden, dan de wereld."""
    try:
        r = dxlog._osm_vraag(q) or dxlog._osm_vraag(q, wereld=True)
    except Exception as e:  # noqa: BLE001
        return {"fout": f"Opzoeken lukt niet ({e.__class__.__name__}). Geen internet? Typ dan de coördinaten, bijv. 52.37, 4.90"}
    uit, gezien = [], set()
    for lat, lon, plaats, prov, land in r:
        k = (round(lat, 2), round(lon, 2))
        if k in gezien:
            continue
        gezien.add(k)
        uit.append({"plaats": plaats, "provincie": prov, "land": land, "lat": k[0], "lon": k[1]})
    return {"lijst": uit} if uit else {"fout": "Niet gevonden. Controleer de spelling of typ de provincie erachter."}


async def eigen_zoek(req):
    q = (req.query.get("q") or "").strip()
    if len(q) < 2:
        return web.json_response({"fout": "Typ je woonplaats."})
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, _eigen_zoek, q))


async def eigen_bewaar(req):
    try:
        d = await req.json()
        anders = eigen.bewaar(d.get("naam"), d.get("plaats"), d.get("lat"), d.get("lon"))
    except (ValueError, TypeError) as e:
        return web.json_response({"fout": str(e) or "Ongeldige invoer."})
    except OSError as e:
        return web.json_response({"fout": f"Opslaan lukt niet ({e.__class__.__name__})."})
    EIGEN["naam"], EIGEN["eerste_start"] = eigen.paneel_naam(), False
    if anders:
        req.app["motor"].zdb.nieuwe_qth()
        print(t("Eigen plaats ingesteld; zendmastlijst wordt opnieuw opgehaald.", "Own location set; fetching the transmitter list again."))
    return web.json_response({"ok": True, "naam": EIGEN["naam"]})


async def dxlog_wijzig(req):
    try:
        d = await req.json()
    except Exception:
        return web.json_response({"fout": "Ongeldig verzoek."})
    oud = d.get("oud") or {}
    r = dxlog.wijzig(oud.get("_bestand"), oud.get("_nr"), oud, d.get("nieuw") or {})
    if not r.get("fout"):
        dxlog.gewijzigd_gekopieerd(oud, r)
    return web.json_response(r)


async def dxlog_nieuw(req):
    return web.json_response(dxlog.nieuwe_regels(band=req.query.get("band") or None, band_van=band_naam))


async def dxlog_alles(req):
    return web.json_response(dxlog.alle_regels_tekst(band=req.query.get("band") or None, band_van=band_naam))


async def dxlog_nieuw_klaar(req):
    try:
        d = await req.json()
    except Exception:
        return web.json_response({"fout": "Ongeldig verzoek."})
    return web.json_response(dxlog.markeer_gekopieerd(d.get("sleutels") or []))


async def dxlog_verwijder(req):
    try:
        d = await req.json()
    except Exception:
        return web.json_response({"fout": "Ongeldig verzoek."})
    return web.json_response(dxlog.verwijder(d.get("_bestand"), d.get("_nr"), d))


async def wie_handler(req):
    """WIE IS DIT?: stations op deze frequentie volgens EiBi e.a. (nu in de lucht bovenaan)."""
    try:
        f = float(req.query.get("f", ""))
    except ValueError:
        f = req.app["staat"].get()["f"]
    return web.json_response(STATIONS.wie(f))


async def dxlog_laatste(req):
    return web.json_response({"kop": dxlog.KOP, "regels": dxlog.laatste(n=2000, band=req.query.get("band") or None, band_van=band_naam)})


async def waterval_handler(req):
    try:
        na = int(req.query.get("na", "0"))
    except ValueError:
        na = 0
    m = req.app["motor"]
    z = req.query.get("zoom")
    if z in ("-1", "1"):
        m.wv.zoom(int(z))
    elif z == "auto":
        m.wv.breedte = None
    return web.json_response(m.wv.vraag(na))


PANEEL = {"verbonden": False}


async def ws_handler(req):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(req)
    app = req.app
    PANEEL["verbonden"] = True               # er is al een paneel (tabblad) verbonden

    async def zender():
        while not ws.closed:
            await ws.send_str(json.dumps(app["motor"].status))
            app["staat"].misschien_bewaren()
            await asyncio.sleep(0.125)

    taak = asyncio.create_task(zender())
    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    app["staat"].opdracht(json.loads(msg.data))
                except (ValueError, KeyError, TypeError):
                    pass
    finally:
        taak.cancel()
    return ws


def al_actief():
    """Draait de ontvanger al? Poort open én het is echt ons paneel."""
    import socket
    import urllib.request
    with socket.socket() as sk:
        sk.settimeout(0.5)
        if sk.connect_ex(("127.0.0.1", POORT)) != 0:
            return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{POORT}/", timeout=2) as r:
            kop = r.read(4096)
            if b"EasyDX" in kop or b"DX-Ontvanger" in kop:   # oude versies heetten DX-Ontvanger
                return True
    except Exception:  # noqa: BLE001
        pass
    print(t(f"Poort {POORT} is bezet door een ander programma. Sluit dat programma en start opnieuw.", f"Port {POORT} is in use by another program. Close that program and start again."))
    time.sleep(8)
    sys.exit(1)


def testversie_ok():
    """Persoonlijke testversie: naam tonen en vervaldatum controleren."""
    if tester_cfg is None:
        return True
    import datetime
    tot = datetime.date.fromisoformat(tester_cfg.GELDIG_TOT)
    print(t(f"Testversie voor {tester_cfg.NAAM} – geldig t/m {tot:%d-%m-%Y}. Alleen voor eigen gebruik, niet doorgeven.", f"Test version for {tester_cfg.NAAM} – valid until {tot:%d-%m-%Y}. For personal use only, do not pass on."))
    if datetime.date.today() > tot:
        print(t("\nDeze testversie is verlopen. Neem contact op met DX Luisterpost voor een nieuwe versie.", "\nThis test version has expired. Contact DX Luisterpost for a new version."))
        try:
            input("Druk op Enter om te sluiten...")
        except EOFError:
            pass
        return False
    return True


def zoek_zadig():
    """De meegeleverde Zadig in de map Dongle-driver (naast EasyDX.exe)."""
    for map_ in (os.path.join(HIER, "Dongle-driver"), HIER):
        if os.path.isdir(map_):
            for naam in ["zadig.exe"] + sorted(n for n in os.listdir(map_) if n.lower().startswith("zadig") and n.lower().endswith(".exe")):
                pad = os.path.join(map_, naam)
                if os.path.isfile(pad):
                    return pad
    return None


async def driver_handler(request):
    """Knop DRIVER INSTALLEREN: Zadig starten (Windows vraagt zelf om toestemming)."""
    if DEMO:
        if os.environ.get("DX_TEST_GEEN_DRIVER"):
            request.app["motor"]._test_driver_ok = True   # demo: doen alsof de driver nu geïnstalleerd is
        return web.json_response({"ok": True})
    pad = zoek_zadig()
    if not pad or sys.platform != "win32":
        print(t("Zadig niet gevonden in de map Dongle-driver.", "Zadig not found in the folder Dongle-driver."))
        return web.json_response({"ok": False, "web": "https://zadig.akeo.ie"})
    import ctypes
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", pad, None, os.path.dirname(pad), 1)
    if r <= 32:
        print(t(f"Zadig starten lukte niet (code {r}).", f"Could not start Zadig (code {r})."))
        return web.json_response({"ok": False, "geweigerd": r == 5})
    print(t("Zadig gestart.", "Zadig started."))
    return web.json_response({"ok": True})


async def geluid2_lees(request):
    """Venster DONGLE: lijst geluidsapparaten en de keuze voor 'Geluid ook naar'."""
    if UIT2 is None:
        return web.json_response({"lijst": [], "keuze": "", "actief": False, "melding": "niet beschikbaar"})
    return web.json_response(await asyncio.to_thread(UIT2.status))


async def geluid2_kies(request):
    try:
        c = await request.json()
    except Exception:  # noqa: BLE001
        c = {}
    if UIT2 is not None:
        await asyncio.to_thread(UIT2.kies, str(c.get("naam", "")))
        return web.json_response(await asyncio.to_thread(UIT2.status))
    return web.json_response({"melding": "niet beschikbaar"})


async def taal_handler(request):
    """Het paneel geeft zijn taal door (nl/en); het zwarte venster spreekt dan dezelfde taal."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    oud = taalmod.TAAL
    nieuw = taalmod.zet(d.get("taal", ""))
    if nieuw != oud:
        print(t("Taal: Nederlands", "Language: English"))
    return web.json_response({"taal": nieuw})


async def kenmerk_handler(request):
    return web.json_response({"naam": EIGEN["naam"], "kenmerk": getattr(tester_cfg, "KENMERK", None),
                              "geldig_tot": getattr(tester_cfg, "GELDIG_TOT", None)})



class ZwartVensterLog:
    """Alles wat in het zwarte venster verschijnt ook bewaren in logboek/zwartvenster_JJJJ-MM-DD.txt
    (zodat je achteraf kunt terugkijken wat er misging; bestanden ouder dan 30 dagen worden opgeruimd)."""
    import re as _re
    _tijd = _re.compile(r"^\d\d:\d\d:\d\d")

    # gedeeld door stdout en stderr: één bestand, één slot
    lock = threading.Lock()
    dag = None
    f = None

    def __init__(self, stroom):
        self.stroom = stroom
        self.map = os.path.join(HIER, "logboek")
        self.rest = ""

    def _bestand(self):
        k = ZwartVensterLog
        dag = time.strftime("%Y-%m-%d")
        if dag != k.dag:
            try:
                if k.f:
                    k.f.close()
                os.makedirs(self.map, exist_ok=True)
                k.f = open(os.path.join(self.map, f"zwartvenster_{dag}.txt"), "a", encoding="utf-8")
                k.dag = dag
                grens = time.time() - 30 * 86400
                for n in os.listdir(self.map):
                    if n.startswith("zwartvenster_") and n.endswith(".txt"):
                        pad = os.path.join(self.map, n)
                        if os.path.getmtime(pad) < grens:
                            os.remove(pad)
            except Exception:  # noqa: BLE001
                k.f = None
        return k.f

    def write(self, tekst):
        try:
            self.stroom.write(tekst)
        except Exception:  # noqa: BLE001
            pass
        try:
            with self.lock:
                f = self._bestand()
                if f is None:
                    return len(tekst)
                regels = (self.rest + tekst).split("\n")
                self.rest = regels.pop()
                for r in regels:
                    if r and not self._tijd.match(r):
                        r = time.strftime("%H:%M:%S ") + r
                    f.write(r + "\n")
                f.flush()
        except Exception:  # noqa: BLE001
            pass
        return len(tekst)

    def flush(self):
        try:
            self.stroom.flush()
        except Exception:  # noqa: BLE001
            pass

    def __getattr__(self, naam):
        return getattr(self.stroom, naam)


def start_zwartvenster_log():
    if not isinstance(sys.stdout, ZwartVensterLog) and sys.stdout is not None:
        sys.stdout = ZwartVensterLog(sys.stdout)
    if not isinstance(sys.stderr, ZwartVensterLog) and sys.stderr is not None:
        sys.stderr = ZwartVensterLog(sys.stderr)
    print(t(f"===== EasyDX {VERSIE} gestart {time.strftime('%d-%m-%Y %H:%M:%S')} =====", f"===== EasyDX {VERSIE} started {time.strftime('%d-%m-%Y %H:%M:%S')} ====="))
    if not ECHT:
        print(t("Let op: dit is een AANGEPASTE versie van EasyDX (niet van DX Luisterpost). Afwijkend: ",
                "Note: this is a MODIFIED version of EasyDX (not made by DX Luisterpost). Different: ") + ", ".join(ANDERS[:8]))


def main():
    start_zwartvenster_log()
    if not testversie_ok():
        return
    if al_actief():
        print(t("De ontvanger draait al - het frontpaneel wordt geopend.", "The receiver is already running - opening the front panel."))
        webbrowser.open(f"http://127.0.0.1:{POORT}/")
        time.sleep(2)
        return
    staat = Staat()
    abuf = AudioBuffer()
    stream, audio_fout = start_audio(abuf)
    if audio_fout:
        print(audio_fout)

    def audio_bewaker():
        """Geluidskaart weggevallen (USB-headset eruit, …)? Elke 5 s opnieuw proberen.
        Sinds 1.16.13 ook: kiest Windows een andere standaarduitgang (bluetooth-koptelefoon
        verbonden terwijl EasyDX draait), dan gaat het geluid mee (elke 3 s gekeken)."""
        nonlocal stream
        try:
            vorig_id = geluidwissel.standaard_id()
        except Exception:  # noqa: BLE001
            vorig_id = None
        tel = 0
        while True:
            time.sleep(1)
            tel += 1
            if tel % 3 == 0:
                try:
                    nu_id = geluidwissel.standaard_id()
                except Exception:  # noqa: BLE001
                    nu_id = None
                if nu_id and vorig_id and nu_id != vorig_id:
                    print(t("Andere geluidsuitgang gekozen in Windows – het geluid gaat mee.",
                            "Different audio output chosen in Windows – the audio follows."))
                    uit2 = globals().get("UIT2")
                    lock = getattr(uit2, "lock", None)
                    if lock:
                        lock.acquire()
                    try:
                        try:
                            if stream is not None:
                                stream.stop()
                                stream.close()
                        except Exception:  # noqa: BLE001
                            pass
                        stream = None
                        if uit2 is not None:
                            uit2._sluit()
                        geluidwissel.herstart_geluidslaag()
                        stream, fout = start_audio(abuf)
                        if fout:
                            print(fout)
                        if uit2 is not None and uit2.naam:
                            uit2._open()
                    finally:
                        if lock:
                            lock.release()
                if nu_id:
                    vorig_id = nu_id
            if tel % 5:
                continue
            try:
                ok = stream is not None and stream.active
            except Exception:  # noqa: BLE001
                ok = False
            if ok:
                continue
            try:
                if stream is not None:
                    stream.close()
            except Exception:  # noqa: BLE001
                pass
            stream, fout = start_audio(abuf)
            if stream:
                print(t("Geluid weer aangesloten.", "Audio connected again."))
            elif fout != getattr(audio_bewaker, "vorige", None):
                print(fout)
            audio_bewaker.vorige = fout
    threading.Thread(target=audio_bewaker, daemon=True).start()
    motor = Motor(staat, abuf)
    motor.start()
    global UIT2
    UIT2 = geluid2.TweedeUitgang(os.path.join(HIER, "geluid2.json"))
    global ROTOR
    ROTOR = rotor.Rotor(os.path.join(HIER, "rotor.json"), lambda: motor.status)
    global ISS
    ISS = iss.Iss(zenderdb.lees_qth, demo=DEMO)
    global TROPO
    TROPO = tropo.Tropo(zenderdb.lees_qth, os.path.join(HIER, "tropo_verwachting.json"))

    app = web.Application(client_max_size=2 * 1024 ** 3)   # video-uploads
    app["staat"], app["motor"] = staat, motor
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/waterval", waterval_handler)
    app.router.add_get("/logboek", logboek_handler)
    app.router.add_get("/dablog", dablog_handler)
    app.router.add_get("/kenmerk", kenmerk_handler)
    app.router.add_post("/taal", taal_handler)
    app.router.add_get("/geluid2", geluid2_lees)
    app.router.add_post("/geluid2", geluid2_kies)
    app.router.add_post("/driver", driver_handler)
    app.router.add_post("/video/start", video_start)
    app.router.add_post("/scan/start", scan_start)
    app.router.add_get("/scan/status", scan_status)
    app.router.add_get("/iss", iss_lees)
    app.router.add_get("/iss/beeld.png", iss_beeld)
    app.router.add_get("/iss/plaatje", iss_plaatje)
    app.router.add_post("/iss", iss_actie)
    app.router.add_get("/luchtvaart", luchtvaart_lees)
    app.router.add_post("/luchtvaart", luchtvaart_actie)
    app.router.add_get("/mem", mem_lijst)
    app.router.add_get("/dxlog/voorstel", dxlog_voorstel)
    app.router.add_post("/dxlog", dxlog_opslaan)
    app.router.add_get("/dxlog/laatste", dxlog_laatste)
    app.router.add_post("/dxlog/importeer", dxlog_importeer)
    app.router.add_get("/dxlog/plaats", dxlog_plaats)
    app.router.add_get("/banden", banden_lijst)
    app.router.add_get("/eigen", eigen_lees)
    app.router.add_get("/eigen/zoek", eigen_zoek)
    app.router.add_post("/eigen", eigen_bewaar)
    app.router.add_post("/dxlog/verwijder", dxlog_verwijder)
    app.router.add_post("/dxlog/wijzig", dxlog_wijzig)
    app.router.add_get("/dxlog/nieuw", dxlog_nieuw)
    app.router.add_get("/dxlog/alles", dxlog_alles)
    app.router.add_post("/dxlog/nieuw/klaar", dxlog_nieuw_klaar)
    app.router.add_post("/mem", mem_actie)
    app.router.add_post("/rotor", rotor_actie)
    app.router.add_get("/wie", wie_handler)
    app.router.add_get("/tropo", lambda req: web.json_response(TROPO.uren_lijst() if TROPO else []))
    app.router.add_post("/video/stop", video_stop)
    app.router.add_static("/web/", os.path.join(BRON, "web"))

    async def geen_cache(req, resp):
        # ook logo en andere paneelbestanden nooit uit de browsercache (anders na een update nog het oude logo)
        if req.path.startswith("/web/"):
            resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    app.on_response_prepare.append(geen_cache)

    url = f"http://127.0.0.1:{POORT}/"
    print(t(f"EasyDX draait op {url}  (venster sluiten of Ctrl+C om te stoppen)", f"EasyDX is running at {url}  (close this window or press Ctrl+C to stop)"))
    if "--geen-browser" not in sys.argv:
        # staat het paneel nog open in een tabblad, dan verbindt dat binnen een paar seconden
        # vanzelf opnieuw; alleen als dat niet gebeurt een nieuw tabblad openen (geen dubbele tabbladen)
        def open_paneel():
            if PANEEL["verbonden"]:
                print(t("Frontpaneel stond nog open in de browser – geen nieuw tabblad geopend.", "The front panel was still open in the browser – no new tab opened."))
            else:
                webbrowser.open(url)
        threading.Timer(3.5, open_paneel).start()
    try:
        web.run_app(app, host="127.0.0.1", port=POORT, print=None)
    finally:
        motor.stop = True
        motor.join(timeout=2)
        if stream is not None:
            stream.stop()


if __name__ == "__main__":
    main()
