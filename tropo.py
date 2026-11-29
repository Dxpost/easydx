"""Tropo-verwachting voor EasyDX (experiment).

Haalt elk uur gratis weergegevens op bij Open-Meteo (geen account nodig): temperatuur, luchtvochtigheid en
hoogte op een paar drukniveaus (1000 t/m 850 hPa, dus tot ± 1,5 km) plus aan de grond, voor de komende 2 dagen.
Daaruit rekenen we per uur de radio-brekingsindex N uit en hoe snel die met de hoogte afneemt (dN/dh).

  N = 77,6 / T · (p + 4810 · e / T)      (T in kelvin, p en waterdampdruk e in hPa)

Normaal is dN/dh ± −40 N/km. Neemt N veel sneller af (een "inversielaag": warme, droge lucht boven koele,
vochtige lucht), dan buigen VHF-signalen terug naar de aarde en komen ze veel verder: tropo.
  tot −60  : geen bijzonders          → niveau 0 (grijs)
  −60…−100 : verhoogde breking        → niveau 1 (geel, "mogelijk")
  −100…−157: sterke breking           → niveau 2 (oranje, "waarschijnlijk")
  < −157   : "ducting" (geleiding)    → niveau 3 (oranje+, "grote kans")
Dit is een schatting met grove weergegevens (een paar niveaus per 1,5 km); dunne inversielagen vallen ertussen.
De drempels zijn daarom een begin en worden bijgesteld aan wat er echt gehoord wordt.

Privacy: naar Open-Meteo gaat alleen de eigen locatie, afgerond op 0,1 graad (± 10 km).
"""
import datetime
import json
import math
import os
import threading
import time
import urllib.request

NIVEAUS_HPA = (1000, 975, 950, 925, 900, 850)
URL = "https://api.open-meteo.com/v1/forecast"
INTERVAL = 3600            # elk uur verversen
GRENZEN = (60, 100, 157)   # −dN/dh-grenzen voor niveau 1, 2, 3
TEKST = ("geen", "mogelijk", "waarschijnlijk", "grote kans")


def refractiviteit(t_c, rh, p_hpa):
    """Radio-brekingsindex N uit temperatuur (°C), relatieve vochtigheid (%) en luchtdruk (hPa)."""
    t = t_c + 273.15
    es = 6.1094 * math.exp(17.625 * t_c / (t_c + 243.04))   # verzadigingsdampdruk (Magnus)
    e = max(0.0, min(100.0, rh)) / 100.0 * es
    return 77.6 / t * (p_hpa + 4810.0 * e / t)


def gradient_uur(profiel, grondhoogte, tot_m=1500.0):
    """Sterkste afname van N per km in de onderste ± 1,5 km (negatief getal) uit een lijst (hoogte_m, N)."""
    punten = sorted((h, n) for h, n in profiel if h is not None and n is not None and h >= grondhoogte - 5)
    punten = [p for p in punten if p[0] <= grondhoogte + tot_m + 1]
    slechtst = None
    for (h1, n1), (h2, n2) in zip(punten, punten[1:]):
        dh = (h2 - h1) / 1000.0
        if dh < 0.02:                                       # lagen te dicht op elkaar: overslaan
            continue
        g = (n2 - n1) / dh
        if slechtst is None or g < slechtst:
            slechtst = g
    return slechtst


def niveau(grad):
    if grad is None:
        return None
    v = -grad
    return sum(1 for g in GRENZEN if v >= g)


def bereken(data):
    """Open-Meteo-antwoord → lijst met per uur {tijd, grad, niveau}."""
    uur = data.get("hourly") or {}
    tijden = uur.get("time") or []
    grond = float(data.get("elevation") or 0.0)
    uit = []
    for i, tijd in enumerate(tijden):
        def w(naam):
            lijst = uur.get(naam) or []
            return lijst[i] if i < len(lijst) else None
        profiel = []
        t2, rh2, ps = w("temperature_2m"), w("relative_humidity_2m"), w("surface_pressure")
        if None not in (t2, rh2, ps):
            profiel.append((grond + 2.0, refractiviteit(t2, rh2, ps)))
        for p in NIVEAUS_HPA:
            t, rh, z = w(f"temperature_{p}hPa"), w(f"relative_humidity_{p}hPa"), w(f"geopotential_height_{p}hPa")
            if None in (t, rh, z) or (ps is not None and p > ps):   # niveau onder de grond
                continue
            profiel.append((float(z), refractiviteit(t, rh, p)))
        g = gradient_uur(profiel, grond)
        uit.append({"tijd": tijd, "grad": None if g is None else round(g), "niveau": niveau(g)})
    return uit


class Tropo:
    def __init__(self, qth, pad_cache):
        """qth() → (lat, lon); pad_cache = bestand om de laatste uitkomst te bewaren (ook zonder internet)."""
        self.qth, self.pad = qth, pad_cache
        self.lock = threading.Lock()
        self.uren, self.bijgewerkt, self.fout = [], 0.0, ""
        try:
            with open(pad_cache, encoding="utf-8") as fh:
                d = json.load(fh)
                self.uren, self.bijgewerkt = d.get("uren", []), float(d.get("bijgewerkt", 0))
        except (OSError, ValueError):
            pass
        threading.Thread(target=self._loop, daemon=True, name="tropo").start()

    def _loop(self):
        time.sleep(5)
        while True:
            if time.time() - self.bijgewerkt > INTERVAL - 60:
                self.ververs()
            time.sleep(60)

    def ververs(self):
        try:
            lat, lon = self.qth()
            velden = ["temperature_2m", "relative_humidity_2m", "surface_pressure"]
            for p in NIVEAUS_HPA:
                velden += [f"temperature_{p}hPa", f"relative_humidity_{p}hPa", f"geopotential_height_{p}hPa"]
            url = (f"{URL}?latitude={round(lat, 1)}&longitude={round(lon, 1)}&hourly={','.join(velden)}"
                   f"&forecast_days=2&timezone=Europe%2FAmsterdam")
            req = urllib.request.Request(url, headers={"User-Agent": "EasyDX (hobbyprogramma)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            uren = bereken(data)
            if not uren:
                raise ValueError("geen uurgegevens")
            with self.lock:
                self.uren, self.bijgewerkt, self.fout = uren, time.time(), ""
            try:
                with open(self.pad, "w", encoding="utf-8") as fh:
                    json.dump({"uren": uren, "bijgewerkt": self.bijgewerkt}, fh)
            except OSError:
                pass
        except Exception as e:                                # geen internet e.d.: volgende keer opnieuw
            with self.lock:
                self.fout = f"Tropo-verwachting niet opgehaald ({e.__class__.__name__}); probeert het straks opnieuw."
                self.bijgewerkt = max(self.bijgewerkt, time.time() - INTERVAL + 600)   # over 10 min opnieuw

    def status(self):
        """Kort overzicht voor het paneel: niveau nu, hoogste niveau komende 24 uur en wanneer."""
        with self.lock:
            uren, fout, bij = list(self.uren), self.fout, self.bijgewerkt
        nu = time.strftime("%Y-%m-%dT%H:00")
        komend = [u for u in uren if u["tijd"] >= nu][:24]
        if not komend:
            return {"niveau": None, "fout": fout or "Nog geen tropo-verwachting", "bijgewerkt": bij}
        top = max((u for u in komend if u["niveau"] is not None), key=lambda u: (u["niveau"], -komend.index(u)),
                  default=None)
        uit = {"niveau": komend[0]["niveau"], "grad": komend[0]["grad"], "fout": fout, "bijgewerkt": bij,
               "max": top["niveau"] if top else None, "max_tijd": top["tijd"] if top else None}
        if top and top["niveau"]:                           # van–tot van de periode rond het hoogste uur
            i = komend.index(top)
            a = i
            while a > 0 and (komend[a - 1]["niveau"] or 0) >= top["niveau"]:
                a -= 1
            b = i
            while b + 1 < len(komend) and (komend[b + 1]["niveau"] or 0) >= top["niveau"]:
                b += 1
            # "tot" = einde van het laatste uur (één uur 22:00 → "van 22:00 tot 23:00", niet "tot 22:00")
            try:
                eind = datetime.datetime.strptime(komend[b]["tijd"][:13], "%Y-%m-%dT%H") + datetime.timedelta(hours=1)
                tot = eind.strftime("%Y-%m-%dT%H:00")
            except ValueError:
                tot = komend[b]["tijd"]
            uit["van"], uit["tot"] = komend[a]["tijd"], tot
        return uit

    def uren_lijst(self):
        with self.lock:
            return list(self.uren)
