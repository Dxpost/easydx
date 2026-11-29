"""
Storingslogboek: elke 10 seconden het storingsniveau wegschrijven
en per dag een overzicht maken (grafiek, rustigste uren, storingsblokken).

Bestanden: logboek/JJJJ-MM-DD.csv
Kolommen : tijd;frequentie_khz;mode;bw_hz;storing_db;storing_per_khz_db;s_dbm;sn_db;rf_db;ovl
'storing_per_khz_db' is het storingsniveau omgerekend naar 1 kHz bandbreedte,
zodat metingen met verschillende filters vergelijkbaar zijn.
"""
import csv
import math
import os
import time
from statistics import median

from paden import BASIS as HIER
MAP = os.path.join(HIER, "logboek")
INTERVAL = 10.0
KOP = ["tijd", "frequentie_khz", "mode", "bw_hz", "storing_db", "storing_per_khz_db",
       "s_dbm", "sn_db", "rf_db", "ovl"]


class Logboek:
    def __init__(self):
        self.reset()
        self.laatst = time.time()

    def reset(self):
        self.ruis, self.dbm, self.sn, self.ovl = [], [], [], False
        self.f = None

    def meet(self, status):
        """Wordt bij elk blok (~23 per seconde) aangeroepen met de actuele status."""
        if not status.get("aan") or status.get("melding"):
            self.reset()
            self.laatst = time.time()
            return
        if self.f is not None and status["f"] != self.f:
            self.reset()                  # andere frequentie: nieuw meetvenster
        self.f = status["f"]
        # bij WFM AUTO is "bw" 0: dan de werkelijke breedte gebruiken
        self.mode, self.bw, self.rf = status["mode"], (status.get("bw_nu") or status["bw"] or 1000), status["rf"]
        self.ruis.append(status["ruis"])
        self.dbm.append(status["dbm"])
        self.sn.append(status["sn"])
        self.ovl = self.ovl or status["ovl"]
        if time.time() - self.laatst >= INTERVAL:
            self.schrijf()
            self.laatst = time.time()

    def schrijf(self):
        if len(self.ruis) < 20:          # te kort (net afgestemd)
            self.reset()
            return
        ruis = median(self.ruis)
        rij = [time.strftime("%H:%M:%S"), f"{self.f / 1000:.2f}", self.mode, self.bw,
               f"{ruis:.1f}", f"{ruis - 10 * math.log10(self.bw / 1000):.1f}",
               f"{median(self.dbm):.1f}", f"{median(self.sn):.1f}", f"{self.rf:.1f}",
               1 if self.ovl else 0]
        try:
            os.makedirs(MAP, exist_ok=True)
            pad = os.path.join(MAP, time.strftime("%Y-%m-%d") + ".csv")
            nieuw = not os.path.exists(pad)
            with open(pad, "a", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh, delimiter=";")
                if nieuw:
                    w.writerow(KOP)
                w.writerow(rij)
        except OSError:
            pass
        f = self.f
        self.reset()
        self.f = f


# ------------------------------------------------------------ analyse
def dagen():
    if not os.path.isdir(MAP):
        return []
    return sorted((n[:-4] for n in os.listdir(MAP) if n.endswith(".csv")), reverse=True)


def lees_dag(dag):
    pad = os.path.join(MAP, f"{dag}.csv")
    rijen = []
    if not (len(dag) == 10 and os.path.exists(pad)):
        return rijen
    with open(pad, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter=";"):
            try:
                h, m, s = (int(x) for x in r["tijd"].split(":"))
                rijen.append({
                    "t": h * 3600 + m * 60 + s, "tijd": r["tijd"][:5],
                    "f": float(r["frequentie_khz"]), "mode": r["mode"],
                    "ruis": float(r["storing_per_khz_db"]), "sn": float(r["sn_db"]),
                    "dbm": float(r["s_dbm"]),
                })
            except (ValueError, KeyError):
                continue
    rijen.sort(key=lambda r: r["t"])
    return rijen


def segmenten(rijen):
    """Stukken waarin op dezelfde frequentie werd geluisterd zonder grote pauze."""
    seg, huidig = [], []
    for r in rijen:
        if huidig and (r["f"] != huidig[-1]["f"] or r["t"] - huidig[-1]["t"] > 60):
            seg.append(huidig)
            huidig = []
        huidig.append(r)
    if huidig:
        seg.append(huidig)
    return seg


def blokken(rijen, drempel=6.0, min_duur=60, max_duur=1800):
    """Zoek tijdelijke storingsblokken: minstens 6 dB boven het gewone niveau
    op dezelfde frequentie, 1 tot 30 minuten lang (bijvoorbeeld de pomp)."""
    gevonden = []
    for seg in segmenten(rijen):
        if len(seg) < 30:                # minder dan ~5 minuten: geen goede basis
            continue
        for i, r in enumerate(seg):
            buren = [x["ruis"] for x in seg[max(0, i - 45): i + 45]]
            r["_basis"] = median(buren)
        start = None
        for i, r in enumerate(seg + [None]):
            hoog = r is not None and r["ruis"] > r["_basis"] + drempel
            if hoog and start is None:
                start = i
            elif not hoog and start is not None:
                stuk = seg[start:i]
                duur = stuk[-1]["t"] - stuk[0]["t"] + 10
                if min_duur <= duur <= max_duur:
                    extra = median(x["ruis"] - x["_basis"] for x in stuk)
                    gevonden.append({"van": stuk[0]["tijd"], "tot": stuk[-1]["tijd"],
                                     "minuten": round(duur / 60, 1), "extra_db": round(extra, 1),
                                     "f": stuk[0]["f"]})
                start = None
    return gevonden


def overzicht(dag):
    rijen = lees_dag(dag)
    per_uur = {}
    for r in rijen:
        per_uur.setdefault(r["t"] // 3600, []).append(r["ruis"])
    uren = [{"uur": u, "ruis": round(median(v), 1), "n": len(v)} for u, v in sorted(per_uur.items())]
    bruikbaar = [u for u in uren if u["n"] >= 12]          # minstens 2 minuten gemeten
    rustig = sorted(bruikbaar, key=lambda u: u["ruis"])[:3]
    alles = [r["ruis"] for r in rijen]
    return {
        "dag": dag, "dagen": dagen(),
        "punten": [{"t": r["t"], "tijd": r["tijd"], "f": r["f"], "ruis": r["ruis"], "sn": r["sn"]} for r in rijen],
        "uren": uren, "rustig": rustig, "blokken": blokken(rijen),
        "metingen": len(rijen),
        "gemiddeld": round(median(alles), 1) if alles else None,
        "laagst": round(min(alles), 1) if alles else None,
        "hoogst": round(max(alles), 1) if alles else None,
    }
