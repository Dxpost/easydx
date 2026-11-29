"""
SCAN: een band afzoeken naar draaggolven (stations).

Per 'venster' van de dongle wordt een groot spectrum gemaakt (resolutie ~23 Hz).
Een draaggolf is een smalle, sterke piek boven het plaatselijke ruisniveau.
"""
import numpy as np
from scipy.signal import find_peaks

FS = 1_536_000
N = 65536                      # FFT-lengte -> 23,4 Hz per bin
BIN = FS / N
VENSTER_STAP = 120_000         # afstand tussen de middenfrequenties
DC_RAND = 8_000                # rond het midden zit de DC-piek van de dongle
MIN_DB = 10.0                  # minimaal zoveel dB boven de ruis
KANAAL_DB = 4.0                # smalle FM: minimaal zoveel dB S/N in het kanaal
# GEVOELIG (knop in het SCAN-venster, zwakke piraten werden anders overgeslagen):
# meer blokken middelen (ruis wordt rustiger) en een lagere drempel. Proef met nagebootste
# zwakke draaggolven: normaal 0-1 van 6 gevonden, gevoelig 3-4 van 6; op alleen ruis 0 valse.
BLOKKEN = 3
GEVOELIG = {"blokken": 8, "min_db": 6.0, "kanaal_db": 2.5, "breed_db": 4.5}


def zeef_gevoelig(lijst, drempel=MIN_DB, breedte=20_000, max_zwak=5):
    """Zwakke pieken (onder de normale drempel) die dicht op elkaar zitten zijn geen zenders
    maar storing: pulsen (zoals een pomp) of ruis geven een 'kam' van pieken om de 1-2 kHz.
    Zenders zitten op MG om de 9 kHz (met een piraat ertussen hooguit een paar per 20 kHz).
    Meer dan max_zwak zwakke pieken binnen 'breedte' Hz: die zwakke pieken vallen weg."""
    zwak = sorted(f for f, db in lijst if db < drempel)
    weg = set()
    j = 0
    for i, f in enumerate(zwak):
        while zwak[j] < f - breedte / 2:
            j += 1
        k = i
        while k + 1 < len(zwak) and zwak[k + 1] <= f + breedte / 2:
            k += 1
        if k - j + 1 > max_zwak:
            weg.add(f)
    return [x for x in lijst if x[1] >= drempel or x[0] not in weg]


def bruikbaar(if_bw):
    """Tot hoe ver van het midden het spectrum betrouwbaar is."""
    return min(if_bw // 2 - 25_000, 600_000) if if_bw else 600_000


def middens(lo, hi, if_bw, breed=False):
    br = bruikbaar(if_bw)
    stap = (BREED_RAND - 60_000) if breed else min(VENSTER_STAP, br - DC_RAND)
    m = []
    c = lo + DC_RAND + 2_000
    while c - br < hi:
        m.append(int(c))
        c += stap
    return m


def spectrum(blokken_u8):
    """Gemiddeld vermogensspectrum (dB) van een paar ruwe blokken."""
    w = np.hanning(N).astype(np.float32)
    acc = None
    for u in blokken_u8:
        x = (u.astype(np.float32) - 127.4) / 128.0
        iq = (x[0::2] + 1j * x[1::2])[:N]
        if len(iq) < N:
            continue
        P = np.abs(np.fft.fftshift(np.fft.fft(iq * w))) ** 2
        acc = P if acc is None else acc + P
    if acc is None:
        return None
    return 10 * np.log10(acc + 1e-20)


def draaggolven(P_db, midden, lo, hi, if_bw, kanaal=0, min_db=MIN_DB, kanaal_db=KANAAL_DB, aanpassend=False):
    """Zoek pieken; geeft lijst van (frequentie_hz, dB boven ruis).
    kanaal > 0 (smalle FM): niet de piek telt, maar het vermogen in het hele kanaal
    (±kanaal/2) t.o.v. de ruis; dat moet minstens KANAAL_DB zijn. Losse ruispieken en
    zwakke stoorpiekjes ('birdies') vallen zo weg; de dB is dan de S/N in het kanaal."""
    f = midden + (np.arange(N) - N // 2) * BIN
    # ruisvloer: mediaan per stuk van ~4 kHz (draaggolven zijn veel smaller)
    stuk = 172
    m = (N // stuk) * stuk
    med = np.median(P_db[:m].reshape(-1, stuk), axis=1)
    vloer = np.interp(np.arange(N), np.arange(len(med)) * stuk + stuk / 2, med)
    boven = P_db - vloer
    br = bruikbaar(if_bw)
    if aanpassend:
        # GEVOELIG: de drempel past zich aan de ruis in dit venster aan. Zo hoog als de
        # hoogste ruispieken (99,95%) plus 1,5 dB: rustige ruis = lage drempel, onrustige
        # (pulsen, storing) = vanzelf hoger. Nooit hoger dan de normale drempel.
        nut = np.abs(f - midden) <= br
        min_db = min(MIN_DB, max(min_db, float(np.percentile(boven[nut], 99.95)) + 1.5))
    pieken, _ = find_peaks(boven, height=min_db, distance=int(1500 / BIN))
    uit = []
    for i in pieken:
        off = f[i] - midden
        if abs(off) < DC_RAND or abs(off) > br or not (lo <= f[i] <= hi):
            continue
        if 0 < i < N - 1:   # parabolische verfijning
            a, b, c = P_db[i - 1], P_db[i], P_db[i + 1]
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        else:
            d = 0.0
        if kanaal:
            h = int(kanaal / 2 / BIN)
            j0, j1 = max(i - h, 0), min(i + h + 1, N)
            sig = np.sum(10 ** (P_db[j0:j1] / 10))
            # ruisvloer van de omgeving (±60 kHz, het lage deel), niet van het kanaal zelf:
            # een FM-zender van 12 kHz breed tilt de plaatselijke mediaan anders mee op
            w = int(60_000 / BIN)
            v = np.percentile(vloer[max(i - w, 0):min(i + w, N)], 30)
            ruis = (j1 - j0) * 10 ** (v / 10) / np.log(2)             # mediaan -> gemiddelde
            ch = 10 * np.log10(max(sig - ruis, 1e-30) / ruis)
            if ch < kanaal_db:
                continue
            uit.append((float(f[i] + d * BIN), float(ch)))
            continue
        uit.append((float(f[i] + d * BIN), float(boven[i])))
    return uit


BREED_RAND = 250_000           # WFM-scan: kanalen tot 250 kHz naast het midden (flanken tot 410 kHz)
RASTER_BREED = 25_000          # WFM-scan: elke 25 kHz het kanaalvermogen meten
KANAAL_BREED = 150_000


def zenders_breed(P_db, midden, lo, hi, if_bw, min_db=6.0):
    """Breed-FM: geen draaggolfpiek maar een blok van ~150 kHz. Gemiddeld vermogen
    per kanaal vergelijken met de ruisvloer (laagste 20% van het venster)."""
    f = midden + (np.arange(N) - N // 2) * BIN
    br = bruikbaar(if_bw)
    lin = 10 ** (P_db / 10)
    nut = (np.abs(f - midden) <= br)
    vloer = np.percentile(lin[nut], 20)
    c = np.concatenate(([0.0], np.cumsum(lin)))
    uit = []
    rand = min(BREED_RAND, br - 160_000)
    f0 = np.ceil((midden - rand) / RASTER_BREED) * RASTER_BREED
    while f0 <= midden + rand:
        if lo <= f0 <= hi and abs(f0 - midden) > 55_000:
            i = int(round((f0 - f[0]) / BIN))

            def gem(van, tot):            # gemiddeld vermogen van f0+van .. f0+tot
                j0 = max(i + int(van / BIN), 0)
                j1 = min(i + int(tot / BIN), N)
                return (c[j1] - c[j0]) / max(j1 - j0, 1)
            kern = gem(-60_000, 60_000)
            db = 10 * np.log10(kern / vloer + 1e-12)
            # echte zender: steile flanken. Naast het kanaal (110-160 kHz) moet het
            # aan minstens één kant duidelijk lager zijn; ruis loopt geleidelijk af.
            flank = min(gem(-160_000, -110_000), gem(110_000, 160_000))
            if db >= min_db and 10 * np.log10(kern / (flank + 1e-20)) >= 6.0:
                uit.append((float(f0), float(db)))
        f0 += RASTER_BREED
    return uit


def samenvoegen_breed(lijst):
    """Sterkste eerst; alles binnen 125 kHz van een sterkere zender is dezelfde zender."""
    gekozen = []
    for fq, db in sorted(lijst, key=lambda x: -x[1]):
        if all(abs(fq - f2) >= 125_000 for f2, _ in gekozen):
            gekozen.append((fq, db))
    return sorted(gekozen)


def raster_100k(lijst, buur_db=12.0):
    """3,5m-bandje: zenders op het 100 kHz-raster.
    Een zender geeft treffers over ~150 kHz (elke 25 kHz). Per zender: het midden
    bepalen (gewogen gemiddelde rond het hoogste punt) en dat afronden op 100 kHz.
    Zenders op 100 kHz afstand blijven allebei staan; een kanaal naast een veel
    sterkere zender (> buur_db) is meestal overspraak en valt weg."""
    punt = {}
    for fq, db in lijst:                      # dubbele metingen (overlappende vensters)
        k = int(round(fq / RASTER_BREED)) * RASTER_BREED
        punt[k] = max(db, punt.get(k, -1e9))
    kan = {}
    for k, db in punt.items():
        buren = [punt.get(k + d, -1e9) for d in (-50_000, -25_000, 25_000, 50_000)]
        if db < max(buren):                   # alleen de toppen
            continue
        w = [(k + d, 10 ** (punt[k + d] / 10)) for d in range(-75_000, 75_001, 25_000) if k + d in punt]
        midden = sum(f * g for f, g in w) / sum(g for _, g in w)
        c = int((midden + 50_000) // 100_000) * 100_000
        kan[c] = max(db, kan.get(c, -1e9))
    uit = []
    for c, db in sorted(kan.items()):
        if max(kan.get(c - 100_000, -1e9), kan.get(c + 100_000, -1e9)) - db > buur_db:
            continue
        uit.append((float(c), db))
    return uit


def sn_breed(db):
    return 10 * np.log10(max(10 ** (db / 10) - 1, 1e-3))


def samenvoegen(lijst, cluster=0):
    """Dubbele treffers (uit overlappende vensters) samenvoegen; sterkste houden.
    Pieken vlak naast een veel sterkere draaggolf zijn meestal zijbanden
    (muziek/spraak) van die zender en vallen weg."""
    lijst = sorted(lijst)
    uit = []
    for fq, db in lijst:
        if uit and abs(fq - uit[-1][0]) < 150:
            if db > uit[-1][1]:
                uit[-1] = (fq, db)
        else:
            uit.append((fq, db))
    if cluster:                   # smalle FM: alle pieken binnen 'cluster' Hz zijn één zender
        gekozen = []
        for fq, db in sorted(uit, key=lambda x: -x[1]):
            if all(abs(fq - f2) >= cluster for f2, _ in gekozen):
                gekozen.append((fq, db))
        uit = sorted(gekozen)
    schoon = []
    for fq, db in uit:
        if any(abs(fq - f2) < 5000 and d2 - db >= 20 for f2, d2 in uit):
            continue
        schoon.append((fq, db))
    return schoon


def sn_schatting(db_bin, bw=6000):
    """Draaggolf boven de ruis per 23 Hz-bin -> geschatte S/N in een AM-filter."""
    return db_bin - 10 * np.log10(bw / BIN)
