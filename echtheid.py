"""Is dit de originele EasyDX, of heeft iemand er zelf aan gesleuteld?

EasyDX is open source (GPL): iedereen mag het aanpassen. Om vragen over aangepaste versies niet te
verwarren met de echte, staat bij elke versie in echtheid.json een vingerafdruk (SHA-256) van alle
programmabestanden. Wijkt een bestand af, dan staat er op het paneel "v1.15.81 aangepast" en in het
zwarte venster welke bestanden anders zijn. Het programma werkt verder gewoon.

Dit is geen beveiliging: wie het wil, kan deze controle ook weghalen. Het is bedoeld voor wie aanpast
zonder het versienummer te veranderen.

Gebruik:
  python echtheid.py --maak      lijst opnieuw maken (bij elke nieuwe versie, door de maker)
  python echtheid.py --stempel   uitkomst vastleggen vóór het bouwen van de .exe (in de .exe zitten
                                 de .py-bestanden niet meer los, dus daar wordt de uitkomst meegenomen)
"""
import hashlib
import json
import os
import sys

LIJST = "echtheid.json"
STEMPEL = "echtheid_status.json"
NIET = ("tester_cfg.py",)                     # persoonlijk per testversie


def _bestanden(map_):
    uit = [n for n in sorted(os.listdir(map_)) if n.endswith(".py") and n not in NIET]
    web = os.path.join(map_, "web")
    if os.path.isdir(web):
        uit += ["web/" + n for n in sorted(os.listdir(web)) if n.endswith((".html", ".js"))]
    return uit


def _vingerafdruk(pad):
    with open(pad, "rb") as fh:
        data = fh.read().replace(b"\r\n", b"\n")   # Windows/git-regeleinden tellen niet als wijziging
    return hashlib.sha256(data).hexdigest()


def maak(map_):
    lijst = {n: _vingerafdruk(os.path.join(map_, n)) for n in _bestanden(map_)}
    with open(os.path.join(map_, LIJST), "w", encoding="utf-8") as fh:
        json.dump(lijst, fh, indent=0, sort_keys=True)
    return lijst


def _vergelijk(map_):
    """(echt, [afwijkende bestanden]). Alleen de bestanden uit de lijst tellen (extra oude bestanden niet)."""
    try:
        with open(os.path.join(map_, LIJST), encoding="utf-8") as fh:
            lijst = json.load(fh)
    except (OSError, ValueError):
        return False, [LIJST + " ontbreekt"]
    anders = []
    for naam, vinger in sorted(lijst.items()):
        pad = os.path.join(map_, naam)
        try:
            if _vingerafdruk(pad) != vinger:
                anders.append(naam)
        except OSError:
            anders.append(naam + " (ontbreekt)")
    return not anders, anders


def controleer(bron):
    """bron = map met de programmabestanden (paden.BRON). In de .exe: de vastgelegde uitkomst."""
    if getattr(sys, "frozen", False):
        try:
            with open(os.path.join(bron, STEMPEL), encoding="utf-8") as fh:
                s = json.load(fh)
            return bool(s.get("echt")), list(s.get("anders") or [])
        except (OSError, ValueError):
            return False, [STEMPEL + " ontbreekt"]
    return _vergelijk(bron)


if __name__ == "__main__":
    hier = os.path.dirname(os.path.abspath(__file__))
    if "--maak" in sys.argv:
        print(f"{len(maak(hier))} bestanden vastgelegd in {LIJST}")
    elif "--stempel" in sys.argv:
        echt, anders = _vergelijk(hier)
        with open(os.path.join(hier, STEMPEL), "w", encoding="utf-8") as fh:
            json.dump({"echt": echt, "anders": anders}, fh)
        print("Originele EasyDX" if echt else "Aangepaste versie: " + ", ".join(anders))
    else:
        echt, anders = _vergelijk(hier)
        print("Originele EasyDX" if echt else "Aangepaste versie: " + ", ".join(anders))
