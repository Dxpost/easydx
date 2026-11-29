"""Eigen luisterpost: naam op het paneel en de eigen plaats (voor afstand en richting).

Bewaard in eigen_post.json naast het programma (blijft bij een update staan).
De plaats gaat als coördinaten (afgerond op 0,01°, ± 1 km = plaatsniveau) naar
zenderdb_qth.txt, dat de rest van het programma al gebruikt.

Eerste start: geen tester_cfg, geen eigen_post.json en geen zenderdb_qth.txt
→ het paneel vraagt naam en plaats. Bestaande installaties (die al een
zenderdb_qth.txt hebben) krijgen geen welkomstvenster; hun paneelnaam stellen ze
zo nodig één keer in via EIGEN LUISTERPOST.
"""
import json
import os

from paden import BASIS

BESTAND = os.path.join(BASIS, "eigen_post.json")
QTH_BESTAND = os.path.join(BASIS, "zenderdb_qth.txt")
OUDE_NAAM = "DX LUISTERPOST"                 # bestaande installatie zonder eigen_post.json
NAAM_MAX = 28                                # past op het paneel (gravure)

try:
    import tester_cfg
except ImportError:
    tester_cfg = None


def _lees():
    try:
        with open(BESTAND, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def is_tester():
    return tester_cfg is not None


def eerste_start():
    """True als naam en plaats nog nooit zijn ingesteld (nieuwe gebruiker)."""
    if tester_cfg is not None:
        return False
    return not os.path.exists(BESTAND) and not os.path.exists(QTH_BESTAND)


def paneel_naam():
    if tester_cfg is not None:
        return getattr(tester_cfg, "NAAM", OUDE_NAAM)
    d = _lees()
    if d.get("naam"):
        return d["naam"]
    return OUDE_NAAM if os.path.exists(QTH_BESTAND) else "EASYDX"


def gegevens():
    """Voor het instellingenvenster."""
    d = _lees()
    return {"naam": paneel_naam(), "plaats": d.get("plaats", ""), "tester": is_tester(),
            "eerste_start": eerste_start()}


def schoon_naam(naam):
    naam = " ".join(str(naam or "").split()).upper()
    return naam[:NAAM_MAX]


def bewaar(naam, plaats=None, lat=None, lon=None):
    """Naam en (optioneel) plaats opslaan. Geeft True als de plaats veranderd is."""
    if tester_cfg is not None:
        raise ValueError("In een testversie liggen naam en plaats vast.")
    naam = schoon_naam(naam)
    if not naam:
        raise ValueError("Vul een naam in.")
    d = _lees()
    d["naam"] = naam
    plaats_anders = False
    if lat is not None and lon is not None:
        lat, lon = round(float(lat), 2), round(float(lon), 2)     # plaatsniveau, nooit een exact adres
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Onmogelijke coördinaten.")
        d["plaats"] = (plaats or "").strip()[:60]
        tekst = ("# Eigen locatie voor afstand en richting (breedte, lengte in graden, op plaatsniveau).\n"
                 f"# Ingesteld via EasyDX: {d['plaats'] or 'eigen plaats'}. Wijzigen kan in het venster EIGEN LUISTERPOST.\n"
                 f"{lat:.2f}, {lon:.2f}\n")
        oud = None
        try:
            with open(QTH_BESTAND, encoding="utf-8") as f:
                oud = f.read()
        except OSError:
            pass
        if oud != tekst:
            tmp = QTH_BESTAND + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(tekst)
            os.replace(tmp, QTH_BESTAND)
            plaats_anders = True
    elif not os.path.exists(QTH_BESTAND):
        raise ValueError("Kies eerst je woonplaats.")
    tmp = BESTAND + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, BESTAND)
    return plaats_anders
