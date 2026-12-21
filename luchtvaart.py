"""
Luchtvaartband (118-137 MHz, AM): het 8,33 kHz-raster en de kanaalnamen.

In Europa ligt elk 25 kHz-blok in drie stukken van 8,333 kHz. De kanaalnaam ("118.010")
is niet de echte frequentie (118,008333 MHz):

    echte frequentie    kanaalnaam (8,33)   (oud 25 kHz-kanaal)
    118,000000 MHz      118.005             118.000
    118,008333 MHz      118.010
    118,016667 MHz      118.015
    118,025000 MHz      118.030             118.025

Elk oud 25 kHz-kanaal ligt dus ook op het 8,33-raster. Namen eindigend op ,x20 ,x45 ,x70
en ,x95 bestaan niet.

VERZAMELEN: telkens de hele band afzoeken (zoals SCAN) en per kanaal bijhouden hoe vaak
er een draaggolf was. Zo vind je na een avond alle gebruikte kanalen, ook die maar af en
toe praten. Uitvoer als CSV (Excel) en als regels voor ARC260 (echte frequentie, 6 decimalen).
"""
import csv
import json
import os
import time

LO = 118_000_000
HI = 137_000_000
BLOK = 25_000
STAP = 8333                    # stapwaarde in STAPPEN (de echte stap is 25 000 / 3 Hz)
TOL_RASTER = 1_200             # draaggolf tot zoveel Hz naast een rasterpunt = dat kanaal
TOL_OFFSET = 5_500             # 25 kHz-kanaal met 'offset carrier' (climax): tot zoveel Hz ernaast
MIN_SN = 3.0                   # VERZAMELEN: pas vanaf zoveel dB (geschatte S/N in 6 kHz AM) telt een kanaal.
# 1.16.10 telde elk ruispiekje van 10 dB per FFT-bin (23 Hz): op een echte V4 gaf dat 224 'kanalen' in
# 5 rondes, bijna allemaal met S/N < 0 (21 dec, Jan). Een echt vliegtuig met S/N 0 dB in 6 kHz staat al
# ± 24 dB per bin boven de ruis; ruispieken halen dat (vrijwel) nooit.


def in_band(f):
    return LO <= f < HI


def raster_n(f):
    """Nummer van het dichtstbijzijnde rasterpunt (0 = 118,000 MHz)."""
    return int(round((f - LO) * 3 / BLOK))


def raster_f(n):
    """Echte frequentie (hele Hz) van rasterpunt n; rekent steeds vanaf het 25 kHz-anker,
    zodat er na veel stappen niets wegloopt."""
    blok, deel = divmod(n, 3)
    return LO + blok * BLOK + int(round(deel * BLOK / 3))


def raster(f):
    return raster_f(raster_n(f))


def volgende(f, richting):
    """Eén 8,33-stap verder (of terug), altijd precies op het raster."""
    n = raster_n(f)
    if richting > 0 and raster_f(n) <= f:
        n += 1
    elif richting < 0 and raster_f(n) >= f:
        n -= 1
    return raster_f(n)


def naam(f, tol=TOL_RASTER):
    """Kanaalnaam (8,33) van een echte frequentie, bijv. 118008333 -> '118.010'.
    None als f niet (binnen tol) op het raster ligt of buiten de band."""
    if not in_band(f):
        return None
    n = raster_n(f)
    if abs(f - raster_f(n)) > tol:
        return None
    blok, deel = divmod(n, 3)
    khz = (LO + blok * BLOK) // 1000 + (5, 10, 15)[deel]
    return f"{khz // 1000}.{khz % 1000:03d}"


def naam_25(f, tol=TOL_RASTER):
    """Oud 25 kHz-kanaal op deze frequentie ('118.000'), of None."""
    if not in_band(f) or abs(f - round(f / BLOK) * BLOK) > tol:
        return None
    k = int(round(f / BLOK) * BLOK) // 1000
    return f"{k // 1000}.{k % 1000:03d}"


def uit_naam(f):
    """Ingetypte kanaalnaam -> echte frequentie. 118.010 MHz -> 118 008 333 Hz.
    Alleen hele kHz in de band; namen die op 5, 10 of 15 kHz in het 25 kHz-blok eindigen
    (0, 25, 50, 75 zijn gewoon de 25 kHz-kanalen = echte frequentie). Anders None."""
    if not in_band(f) or f % 1000:
        return None
    rest = (f - LO) % BLOK
    if rest in (5000, 10000, 15000):
        return f - rest + int(round((rest // 5000 - 1) * BLOK / 3))
    return None


def offset(f):
    """Staat f naast het raster, maar binnen TOL_OFFSET van een 25 kHz-kanaal (verschoven draaggolf,
    'climax': meerdere zenders net naast elkaar)? Dan (25 kHz-naam, afwijking in Hz), anders None."""
    if not in_band(f) or naam(f) is not None:
        return None
    k = int(round(f / BLOK) * BLOK)
    if abs(f - k) <= TOL_OFFSET:
        return naam_25(k, BLOK), int(f - k)
    return None


def arc_f(f):
    """Frequentie in de notatie van ARC260 / de scanner: MHz met 6 decimalen."""
    return f"{f / 1e6:.6f}"


def indelen(fq):
    """Gevonden draaggolf -> (echte kanaalfrequentie, naam, soort).
    soort: '8,33' (op het raster), 'offset' (25 kHz-kanaal met verschoven draaggolf),
    of None (past nergens bij: vaak een stoorpiekje van de dongle)."""
    rf = raster(fq)
    if abs(fq - rf) <= TOL_RASTER:
        return rf, naam(rf), "8,33"
    k = int(round(fq / BLOK) * BLOK)
    if abs(fq - k) <= TOL_OFFSET:
        return k, naam_25(k), "offset"        # 'climax' bestaat alleen op 25 kHz-kanalen: naam = 25 kHz-naam
    return int(round(fq / 100) * 100), None, None


class Verzamel:
    """Bijhouden welke kanalen er in de loop van de tijd gebruikt worden."""

    def __init__(self, map_):
        self.bestand = os.path.join(map_, "luchtvaart_verzamel.json")
        self.map = map_
        self.aan = False
        self.rondes = 0
        self.start = None
        self.kanalen = {}          # f (str) -> dict
        self.laad()

    def laad(self):
        try:
            with open(self.bestand, encoding="utf-8") as fh:
                d = json.load(fh)
            self.rondes = int(d.get("rondes", 0))
            self.start = d.get("start")
            self.kanalen = d.get("kanalen", {})
        except (OSError, ValueError):
            pass

    def bewaar(self):
        try:
            os.makedirs(self.map, exist_ok=True)
            tmp = self.bestand + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"rondes": self.rondes, "start": self.start, "kanalen": self.kanalen}, fh)
            os.replace(tmp, self.bestand)
        except OSError:
            pass

    def wis(self):
        self.rondes, self.start, self.kanalen = 0, None, {}
        self.bewaar()

    def ronde(self, gevonden):
        """Uitslag van één keer de band afzoeken: lijst van (f_hz, sn_db)."""
        nu = time.strftime("%Y-%m-%d %H:%M")
        if self.start is None:
            self.start = nu
        self.rondes += 1
        deze = {}
        for fq, sn in gevonden:
            if sn < MIN_SN:
                continue
            kf, nm, soort = indelen(fq)
            if soort is None:
                continue
            if kf not in deze or sn > deze[kf][1]:
                deze[kf] = (nm, sn, soort, fq)
        for kf, (nm, sn, soort, fq) in deze.items():
            k = self.kanalen.get(str(kf))
            if k is None:
                k = self.kanalen[str(kf)] = {"f": kf, "naam": nm, "soort": soort, "gezien": 0,
                                             "eerst": nu, "laatst": nu, "sn": sn, "afw": 0}
            k["gezien"] += 1
            k["laatst"] = nu
            k["sn"] = round(max(k["sn"], sn), 1)
            k["afw"] = int(round(fq - kf))
            if soort == "8,33":
                k["soort"] = "8,33"
        self.bewaar()

    def lijst(self):
        uit = []
        for k in sorted(self.kanalen.values(), key=lambda k: k["f"]):
            if k.get("sn", 0) < MIN_SN:
                continue                       # ruispiekjes uit een lijst van 1.16.10/1.16.11: niet tonen
            r = dict(k)
            if r.get("soort") == "offset":     # (lijsten van 1.16.10 hadden hier de 8,33-naam)
                r["naam"] = naam_25(k["f"], BLOK)
            r["arc"] = arc_f(k["f"])
            r["vast"] = self.rondes >= 5 and k["gezien"] >= 0.9 * self.rondes   # altijd aan: ATIS of stoorpiekje
            uit.append(r)
        return uit

    def csv(self, map_uit):
        """CSV voor Excel (puntkomma); geeft het pad terug."""
        os.makedirs(map_uit, exist_ok=True)
        pad = os.path.join(map_uit, time.strftime("luchtvaart_%Y-%m-%d_%H%M.csv"))
        with open(pad, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["Frequentie (scanner)", "Kanaalnaam", "Soort", "Gezien", "Rondes",
                        "Eerst", "Laatst", "Max S/N dB", "Opmerking"])
            for r in self.lijst():
                opm = "altijd aan (ATIS/VOLMET of stoorpiekje)" if r["vast"] else ""
                if r["soort"] == "offset":
                    opm = (opm + "; " if opm else "") + f"draaggolf {r['afw']:+d} Hz (25 kHz-kanaal met offset)"
                w.writerow([r["arc"], r["naam"] or "", "8,33/25" if r["soort"] == "8,33" else "25 (offset)",
                            r["gezien"], self.rondes, r["eerst"], r["laatst"],
                            str(r["sn"]).replace(".", ","), opm])
        return pad

    def arc_tekst(self):
        """Regels om in ARC260 te plakken: frequentie <tab> naam <tab> AM."""
        return "\r\n".join(f"{r['arc']}\t{r['naam'] or ''}\tAM" for r in self.lijst())
