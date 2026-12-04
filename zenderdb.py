"""Zenderdatabase voor FM: waar staat de zendmast? (PI-code + frequentie -> locatie).

Werkt zoals de FM-DX Webserver: de lijst met FM-zenders rond de eigen locatie komt van
maps.fmdx.org (eens per week ververst, bewaard in fmdx_db.json). Bij een RDS PI-code wordt
op frequentie + PI gezocht; zijn er meerdere kandidaten, dan telt de PS-naam mee en daarna
de beste combinatie van vermogen en afstand.

De eigen locatie staat in zenderdb_qth.txt (breedte, lengte). Zolang die er niet is: het midden van Nederland (Lunteren).
"""

import json
import math
import os
import threading
import time
import urllib.request

from paden import BASIS as HIER
from taal import t
DB_BESTAND = os.path.join(HIER, "fmdx_db.json")
QTH_BESTAND = os.path.join(HIER, "zenderdb_qth.txt")
QTH_STANDAARD = (52.10, 5.65)             # midden van Nederland (Lunteren), tot de gebruiker zijn plaats instelt
VERVERS = 7 * 24 * 3600                   # eens per week nieuw ophalen
URL = "https://maps.fmdx.org/api?qth={lat},{lon}"

WINDROOS = ["N", "NNO", "NO", "ONO", "O", "OZO", "ZO", "ZZO", "Z", "ZZW", "ZW", "WZW", "W", "WNW", "NW", "NNW"]



def lees_qth():
    try:                                   # persoonlijke testversie: locatie vast ingebouwd
        import tester_cfg
        return tuple(tester_cfg.QTH)
    except ImportError:
        pass
    # bestand wordt niet meer vanzelf gemaakt: zonder bestand = nieuwe gebruiker (eerste-keer-scherm, eigen.py)
    try:
        with open(QTH_BESTAND, encoding="utf-8") as f:
            for regel in f:
                regel = regel.split("#")[0].strip()
                if regel:
                    lat, lon = (float(x) for x in regel.replace(";", ",").split(",")[:2])
                    return lat, lon
    except (OSError, ValueError):
        pass
    return QTH_STANDAARD


def afstand_richting(lat1, lon1, lat2, lon2):
    """Afstand (km, grootcirkel) en richting (graden vanaf noord) van 1 naar 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return km, (math.degrees(math.atan2(y, x)) + 360) % 360


def _ps_past(rds_ps, db_ps):
    """PS uit de database kan meerdere namen bevatten (bijv. 'VELUWE_FM/VELUWEFM'); spaties = '_'."""
    if not rds_ps or not db_ps:
        return False
    a = rds_ps.strip().replace(" ", "").lower()
    b = db_ps.replace("_", "").replace(" ", "").lower()
    return a in b or any(a == deel for deel in b.split("/"))


class ZenderDb:
    def __init__(self):
        self.qth = lees_qth()
        self.index = {}                    # (freq in 10 kHz, PI) -> [(locatie, station)]
        self.status = "nog niet geladen"
        self.cache = {}
        self._laad_bestand()
        threading.Thread(target=self._ververs, daemon=True).start()

    def nieuwe_qth(self):
        """Eigen plaats gewijzigd: lijst rond de nieuwe plek opnieuw ophalen."""
        self.qth = lees_qth()
        try:
            os.remove(DB_BESTAND)
        except OSError:
            pass
        self.index, self.cache, self.status = {}, {}, "wordt opnieuw opgehaald"
        threading.Thread(target=self._ververs, daemon=True).start()

    # -- database
    def _laad_bestand(self):
        try:
            with open(DB_BESTAND, encoding="utf-8") as f:
                db = json.load(f)
            self._bouw_index(db)
            self.status = t(f"{sum(len(v) for v in self.index.values())} zenders", f"{sum(len(v) for v in self.index.values())} transmitters")
        except (OSError, ValueError):
            pass

    def _bouw_index(self, db):
        idx = {}
        for loc in (db.get("locations") or {}).values():
            for st in loc.get("stations") or []:
                try:
                    k = int(round(float(st.get("freq")) * 100))
                except (TypeError, ValueError):
                    continue
                for pi in (st.get("pi"), st.get("pireg")):
                    if pi:
                        idx.setdefault((k, str(pi).upper()), []).append((loc, st))
        self.index = idx
        self.cache = {}

    def _ververs(self):
        try:
            oud = time.time() - os.path.getmtime(DB_BESTAND)
        except OSError:
            oud = None
        if oud is not None and oud < VERVERS:
            return
        for poging in range(3):
            try:
                url = URL.format(lat=self.qth[0], lon=self.qth[1])
                req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                           "User-Agent": "EasyDX (hobbyprogramma)"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read()
                db = json.loads(data)
                if not db.get("locations"):
                    raise ValueError("lege database")
                tmp = DB_BESTAND + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, DB_BESTAND)
                self._bouw_index(db)
                self.status = t(f"{sum(len(v) for v in self.index.values())} zenders", f"{sum(len(v) for v in self.index.values())} transmitters")
                print(t(f"Zenderdatabase (maps.fmdx.org) bijgewerkt: {self.status}", f"Transmitter database (maps.fmdx.org) updated: {self.status}"))
                return
            except Exception as e:  # noqa: BLE001
                self.status = t(f"niet bereikbaar ({e.__class__.__name__})", f"not reachable ({e.__class__.__name__})")
                time.sleep(30)
        if not self.index:
            print(t("Zenderdatabase (maps.fmdx.org) niet bereikbaar - zendmastlocatie bij FM niet beschikbaar.", "Transmitter database (maps.fmdx.org) not reachable - transmitter location for FM not available."))

    # -- zendmast op plaatsnaam (DX-logboek op FM/VHF)
    def zoek_locatie(self, naam, f_hz=None):
        """Zendmastlocatie uit de lijst met deze plaatsnaam: (lat, lon, naam, land) of None.
        Een mast die ook op deze frequentie uitzendt gaat voor; anders de dichtstbijzijnde met die naam."""
        n = " ".join((naam or "").lower().replace(",", " ").split())
        if len(n) < 3 or not self.index:
            return None
        kf = int(round(f_hz / 1e4)) if f_hz else None
        gezien, beste, sc_beste = set(), None, None
        for (k, _pi), lijst in self.index.items():
            for loc, _st in lijst:
                ln = " ".join(str(loc.get("name") or "").lower().replace(",", " ").split())
                if not ln or not (ln == n or ln.startswith(n + " ") or n.startswith(ln + " ")):
                    continue
                try:
                    lat, lon = float(loc["lat"]), float(loc["lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                km, _ = afstand_richting(self.qth[0], self.qth[1], lat, lon)
                sc = (0 if kf is not None and k == kf else 1, km)      # zelfde frequentie eerst, dan dichtbij
                if (lat, lon, k) in gezien:
                    continue
                gezien.add((lat, lon, k))
                if sc_beste is None or sc < sc_beste:
                    sc_beste, beste = sc, (lat, lon, str(loc.get("name") or naam), str(loc.get("itu") or ""))
        return beste

    # -- zoeken
    def zoek(self, f_hz, pi, ps=""):
        """Geeft de waarschijnlijkste zendmast voor deze frequentie + PI-code, of None."""
        if not pi or not self.index:
            return None
        sleutel = (int(round(f_hz / 1e4)), pi.upper(), ps)
        if sleutel in self.cache:
            return self.cache[sleutel]
        kand = self.index.get(sleutel[:2], [])
        if len(kand) > 1 and ps:
            met_ps = [c for c in kand if _ps_past(ps, c[1].get("ps"))]
            if met_ps:
                kand = met_ps
        beste, score_beste = None, -1e9
        for loc, st in kand:
            try:
                km, az = afstand_richting(self.qth[0], self.qth[1], float(loc["lat"]), float(loc["lon"]))
            except (KeyError, TypeError, ValueError):
                continue
            erp = st.get("erp") or 0
            try:
                erp = float(erp)
            except (TypeError, ValueError):
                erp = 0.0
            e = erp if erp > 0 else 0.001
            # zelfde weging als de FM-DX Webserver: sterk en dichtbij wint
            score = 10 * math.log10(e * 1000) / max(km, 1.0) + (0.3 if e > 10 and km <= 400 else 0)
            if score > score_beste:
                score_beste = score
                beste = {
                    "zender": str(st.get("station") or "").replace("R. ", "Radio ").replace("R.", "Radio "),
                    "plaats": str(loc.get("name") or ""),
                    "land": str(loc.get("itu") or ""),
                    "erp": erp,
                    "pol": str(st.get("pol") or "").upper(),
                    "km": round(km),
                    "richting": round(az),
                    "richting_exact": round(az, 2),
                    "windroos": WINDROOS[int((az + 11.25) // 22.5) % 16],
                    "kandidaten": len(kand),
                }
        self.cache[sleutel] = beste
        return beste
