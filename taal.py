"""Taal van de meldingen in het zwarte venster (NL / EN).

Volgorde: omgevingsvariabele DX_TAAL (nl/en) → de keuze uit het paneel (bewaard in taal.txt)
→ de taal van Windows. Het paneel geeft zijn taal bij elke start door (POST /taal), zodat het
zwarte venster dezelfde taal spreekt als het paneel.
"""
import locale
import os

import paden

_PAD = os.path.join(paden.BASIS, "taal.txt")


def _systeemtaal():
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()   # alleen op Windows
        return "nl" if (lid & 0x3FF) == 0x13 else "en"
    except Exception:  # noqa: BLE001
        pass
    code = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    if not code:
        try:
            code = (locale.getlocale()[0] or "").lower()
        except Exception:  # noqa: BLE001
            code = ""
    return "nl" if code.startswith(("nl", "dutch")) else "en"


def _begin():
    v = os.environ.get("DX_TAAL", "").lower()
    if v in ("nl", "en"):
        return v
    try:
        with open(_PAD, encoding="utf-8") as fh:
            v = fh.read().strip().lower()
        if v in ("nl", "en"):
            return v
    except OSError:
        pass
    return _systeemtaal()


TAAL = _begin()


def zet(taal):
    """Nieuwe taal vanuit het paneel; bewaard voor de volgende start."""
    global TAAL
    taal = str(taal).lower()
    if taal not in ("nl", "en") or os.environ.get("DX_TAAL", "").lower() in ("nl", "en"):
        return TAAL
    if taal != TAAL:
        TAAL = taal
        try:
            with open(_PAD, "w", encoding="utf-8") as fh:
                fh.write(taal)
        except OSError:
            pass
    return TAAL


def t(nl, en):
    """Kies de tekst in de huidige taal."""
    return en if TAAL == "en" else nl
