"""WIE IS DIT? – welke stations zenden uit op deze frequentie (LG/MG/KG), en Engelse FM-zenders op RDS-code.

Gegevens in stations.json (meegeleverd, gemaakt met gereedschap/maak_stations.py):
- EiBi (eibispace.de): omroepen en utiliteit op LG/MG/KG, met uitzendtijden (UTC), dagen, taal en zendlocatie;
- Wikipedia (langegolf), losse Europese MG-zenders, Nederlandse LPAM (PE9MJ), Engelse MG (Ofcom);
- Ofcom (VK): FM-zenders met RDS-code (PI) – reserve voor de zendmastlijst van maps.fmdx.org.
Niets hiervan gaat vanzelf in het logboek: het is een hulp om te zien wie het zou kúnnen zijn.
"""

import datetime as dt
import json
import math
import os
import re

from paden import BRON
import dxlog
import zenderdb

BESTAND = os.path.join(BRON, "stations.json")
DAGEN = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6}
MAANDEN = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
SOORT = {"omroep": "omroep", "utiliteit": "utiliteit", "lpam": "LPAM", "piraat": "piraat"}


def _dagenlijst(tekst):
    """EiBi-dagen ('Mo-Fr', 'Tu,Th', 'SaSu', 'We-Mo', '1245') -> set van weekdagen (0 = ma), of None als onbekend."""
    s = (tekst or "").strip().lower()
    if not s:
        return set(range(7))
    if re.fullmatch(r"[1-7]+", s):                  # cijfers: 1 = maandag … 7 = zondag
        return {int(c) - 1 for c in s}
    uit = set()
    for deel in s.replace(" ", "").split(","):
        if re.fullmatch(r"([a-z]{2})-([a-z]{2})", deel):
            a, b = DAGEN.get(deel[:2]), DAGEN.get(deel[3:])
            if a is None or b is None:
                return None
            i = a
            while True:
                uit.add(i)
                if i == b:
                    break
                i = (i + 1) % 7
        elif re.fullmatch(r"([a-z]{2})+", deel):
            for j in range(0, len(deel), 2):
                if deel[j:j + 2] not in DAGEN:
                    return None
                uit.add(DAGEN[deel[j:j + 2]])
        else:
            return None
    return uit


def _ddmm(s):
    m = re.fullmatch(r"(\d{2})(\d{2})", (s or "").strip())
    return (int(m.group(2)), int(m.group(1))) if m else None      # (maand, dag)


def in_de_lucht(tijd, dagen, start, stop, nu):
    """True/False volgens het schema, None als er geen (bruikbaar) schema is."""
    m = re.fullmatch(r"(\d{2})(\d{2})-(\d{2})(\d{2})", (tijd or "").strip())
    if not m:
        return None
    # geldigheid (ddmm) – bijv. alleen in de kerstweek
    a, b, vandaag = _ddmm(start), _ddmm(stop), (nu.month, nu.day)
    if a and b:
        if (a <= b and not a <= vandaag <= b) or (a > b and not (vandaag >= a or vandaag <= b)):
            return False
    elif a and vandaag < a and a[0] - vandaag[0] < 6:
        return False
    elif b and vandaag > b and vandaag[0] - b[0] < 6:
        return False
    van = int(m.group(1)) * 60 + int(m.group(2))
    tot = int(m.group(3)) * 60 + int(m.group(4))
    if tot == 0:
        tot = 1440
    minuut = nu.hour * 60 + nu.minute
    d = (dagen or "").strip()
    dm = re.fullmatch(r"(\d{1,2})([A-Za-z]{3})", d)            # één datum, bijv. '24Dec'
    if dm:
        if (MAANDEN.get(dm.group(2).lower()), int(dm.group(1))) != vandaag:
            return False
        dagset = set(range(7))
    elif d.lower() in ("irr", "alt", "tests", "test"):
        dagset = None
    else:
        dagset = _dagenlijst(d)
    if van < tot:
        bezig, dag = van <= minuut < tot, nu.weekday()
    else:                                                       # over middernacht UTC
        bezig = minuut >= van or minuut < tot
        dag = nu.weekday() if minuut >= van else (nu.weekday() - 1) % 7
    if not bezig:
        return False
    if dagset is None:
        return None                                             # onregelmatig: tijd klopt, dag onbekend
    return dag in dagset


class Stations:
    def __init__(self):
        self.ok, self.rijen, self.fm, self.landen, self.contacten, self.info = False, [], {}, {}, {}, {}
        try:
            with open(BESTAND, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        k = d["kolommen"]
        self.rijen = [dict(zip(k, r)) for r in d["rijen"]]
        self.rijen.sort(key=lambda r: r["khz"])
        self._khz = [r["khz"] for r in self.rijen]
        for r in d.get("fm", []):
            mhz, pi, naam, plaats, lat, lon, erp = r
            self.fm.setdefault((int(round(mhz * 100)), pi.upper()), []).append(
                {"naam": naam, "plaats": plaats, "lat": lat, "lon": lon, "erp": erp})
        self.landen, self.contacten = d.get("landen", {}), d.get("contacten", {})
        self.info = {"seizoen": d.get("seizoen", ""), "bouw": d.get("bouw", "")[:10], "bronnen": d.get("bronnen", {})}
        self.ok = True

    # -- WIE IS DIT?
    def wie(self, f_hz, nu=None, marge_khz=1.0):
        if not self.ok:
            return {"fout": "stations.json ontbreekt", "stations": []}
        khz = f_hz / 1000
        if khz > 30000:
            return {"khz": round(khz, 1), "stations": [], "fm": True, **self.info}
        nu = nu or dt.datetime.now(dt.timezone.utc)
        import bisect
        i = bisect.bisect_left(self._khz, khz - marge_khz)
        qth = zenderdb.lees_qth()
        uit, gezien = [], set()
        while i < len(self.rijen) and self.rijen[i]["khz"] <= khz + marge_khz:
            r = self.rijen[i]
            i += 1
            sleutel = (r["khz"], r["naam"], r["tijd"], r["dagen"], r["plaats"], r["taal"])
            if sleutel in gezien:
                continue
            gezien.add(sleutel)
            km = az = None
            if r["lat"] is not None and r["lon"] is not None:
                km, az = zenderdb.afstand_richting(qth[0], qth[1], r["lat"], r["lon"])
            c = self.contacten.get(r["contact"]) or {}
            # verwachte sterkte: vermogen en afstand samen (meer kW en dichterbij = sterker); kW onbekend:
            # EiBi-omroepen zijn meestal grote zenders (100 kW), de rest klein (1 kW)
            try:
                kw = float(str(r["kw"]).replace(",", "."))
            except ValueError:
                kw = 100.0 if r["bron"] == "EiBi" and r["soort"] == "omroep" else 1.0
            # LG/MG overdag via de grondgolf: die wordt met de afstand sneller zwakker -> afstand telt zwaarder
            # (gemeten 14 dec op 909 kHz: Brookmans Park 200 kW/402 km sterker dan Moorside Edge 400 kW/525 km)
            n = 30 if khz < 2000 else 20
            sterkte = None if km is None else 10 * math.log10(max(kw, 1e-4)) - n * math.log10(max(km, 5))
            uit.append({
                "khz": r["khz"], "naam": r["naam"], "land": self.landen.get(r["itu"], r["itu"]), "itu": r["itu"],
                "taal": r["taal"] or ("English" if r["itu"] == "G" else ""), "doel": self.landen.get(r["doel"], r["doel"]), "tijd": r["tijd"], "dagen": r["dagen"],
                "plaats": r["plaats"], "kw": r["kw"], "soort": SOORT.get(r["soort"], r["soort"]), "bron": r["bron"],
                "km": None if km is None else round(km), "richting": None if az is None else round(az),
                "windroos": None if az is None else zenderdb.WINDROOS[int((az + 11.25) // 22.5) % 16],
                "sterkte": sterkte,
                # voor het DX-logboek (knop → LOG): zelfde notatie als in het logboek, bijv. "80,12° (E)"
                "log_richting": "" if az is None else dxlog.richting_txt(az),
                "log_locatie": ", ".join(x for x in (r["plaats"].strip(), self.landen.get(r["itu"], r["itu"])) if x) if r["plaats"] else "",
                "nu": in_de_lucht(r["tijd"], r["dagen"], r["start"], r["stop"], nu),
                "luister": c.get("listen_page") or c.get("stream") or "", "website": c.get("website", ""),
            })
        volgorde = {True: 0, None: 1, False: 2}
        uit.sort(key=lambda s: (volgorde[s["nu"]], abs(s["khz"] - khz) > 0.3,
                                -(s["sterkte"] if s["sterkte"] is not None else -999)))
        return {"khz": round(khz, 1), "utc": nu.strftime("%H:%M"), "dag": "MaDiWoDoVrZaZo"[nu.weekday() * 2:nu.weekday() * 2 + 2], "dagnr": nu.weekday(),
                "stations": uit[:150], "aantal": len(uit), **self.info}

    # -- Engelse FM-zender op RDS-code (reserve als maps.fmdx.org niets heeft)
    def fm_zoek(self, f_hz, pi, qth):
        kand = self.fm.get((int(round(f_hz / 1e4)), (pi or "").upper()))
        if not kand:
            return None
        beste = None
        for c in kand:
            if c["lat"] is None:
                continue
            km, az = zenderdb.afstand_richting(qth[0], qth[1], c["lat"], c["lon"])
            try:
                erp = float(c["erp"])
            except (TypeError, ValueError):
                erp = 0.0
            if beste is None or km < beste["km"]:
                beste = {"zender": c["naam"], "plaats": c["plaats"], "land": "G", "erp": erp, "pol": "",
                         "km": round(km), "richting": round(az), "richting_exact": round(az, 2),
                         "windroos": zenderdb.WINDROOS[int((az + 11.25) // 22.5) % 16],
                         "kandidaten": len(kand), "bron": "Ofcom"}
        return beste
