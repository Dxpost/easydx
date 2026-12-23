"""DX-logboek: één regel per gehoord station, in de kolommen van een gangbare Excel-DX-lijst.

Naar Excel: Datum · Tijd · Freq · dBµV · Station · Locatie · Richting · Afstand · SINPO · Opmerkingen (Operator + Opmerking)
(+ extra kolommen: Band · Mode · S/N · PI · Opmerking · SINPO-meting)

SINPO wordt gemeten over de laatste 30 seconden (zie sinpo()). De meetwaarden zelf staan
erbij in de kolom "SINPO-meting", zodat altijd na te gaan is waar het cijfer vandaan komt.

Eén CSV-bestand per band in de map "dxlog" (puntkomma's en decimale komma's, zodat een
Nederlandse Excel het meteen goed leest). Elke regel kan ook als tab-gescheiden tekst naar
het klembord, om direct in de eigen Excel-lijst te plakken.

Locaties onthouden: staat een plaats al eerder in het logboek (bijv. "Dalfsen"), dan worden
richting en afstand van die eerdere regel overgenomen. Plaatsen kunnen ook eenmalig uit een
eigen Excel-lijst (.xlsx) worden ingelezen (importeer_excel); die komen in
dxlog/plaatsen_excel.json en blijven op de eigen pc.
"""

import collections
import csv
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from xml.etree import ElementTree as ET
from io import BytesIO, StringIO
import difflib
import unicodedata

from paden import BASIS as HIER
MAP = os.path.join(HIER, "dxlog")
KOP = ["Datum", "Tijd", "Freq", "dBµV", "Station", "Locatie", "Coördinaten van uit luisterpost",
       "Afstand in km", "Operator", "SINPO", "Band", "Mode", "S/N dB", "PI", "Opmerking", "SINPO-meting"]
EXCEL_KOLOMMEN = 10                                 # zoveel kolommen gaan naar het klembord


def excel_tekst(r):
    """Eén regel voor de Excel-lijst (tab tussen kolommen): Datum … Afstand · SINPO · Opmerkingen.
    Opmerkingen = Operator + Opmerking samen (SINPO vóór de opmerkingen)."""
    opm = " · ".join(x for x in (("Operator " + r.get("Operator", "").strip()) if r.get("Operator", "").strip() else "",
                                 r.get("Opmerking", "").strip()) if x)
    kol = [r.get(k, "") for k in KOP[:8]] + [r.get("SINPO", ""), opm]
    return "\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in kol)
KOMPAS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def komma(x, dec):
    return f"{x:.{dec}f}".replace(".", ",")


def freq_txt(f_hz):
    """Zoals in de Excel-lijst: VHF in MHz met 2 decimalen (84,80), MG/KG in kHz."""
    if f_hz < 30_000_000:
        return komma(f_hz / 1e3, 0 if f_hz < 1_800_000 else 1)
    if 174_000_000 <= f_hz <= 240_000_000:
        return komma(f_hz / 1e6, 3)                 # DAB-kanalen
    return komma(f_hz / 1e6, 2)


def richting_txt(graden):
    return f"{komma(graden, 2)}° ({KOMPAS[int((graden + 11.25) // 22.5) % 16]})"


def dbuv(dbm):
    """dBm (50 ohm) -> dBµV. Let op: de S-meter van de dongle is een schatting."""
    return round(dbm + 107)


def bestandsnaam(band):
    veilig = re.sub(r"[^\w,\-]+", "_", band or "overig").strip("_") or "overig"
    return os.path.join(MAP, f"dxlog_{veilig}.csv")


def _sleutelnaam(h):
    h = unicodedata.normalize("NFKD", h or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", h)


_KOP_SL = {_sleutelnaam(k): k for k in KOP}


def _kop_netjes(ruw):
    """Kolomnamen zoals EasyDX ze kent. Excel (of een andere tekenset) kan bijv. 'Coördinaten' of 'dBµV'
    verminken; zonder deze stap raakte die kolom bij het herschrijven van het bestand leeg."""
    uit, gebruikt = [], set()
    for h in ruw:
        sl = _sleutelnaam(h)
        k = _KOP_SL.get(sl)
        if k is None and sl:
            m = difflib.get_close_matches(sl, list(_KOP_SL), n=1, cutoff=0.8)
            k = _KOP_SL[m[0]] if m else None
        if k is None or k in gebruikt:
            k = h
        gebruikt.add(k)
        uit.append(k)
    return uit


def _lees(pad):
    """(kolommen, rijen, ruwe kop) van een dxlog-bestand. UTF-8, anders Windows-tekenset (Excel 'CSV')."""
    with open(pad, "rb") as fh:
        data = fh.read()
    try:
        tekst = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        tekst = data.decode("cp1252", errors="replace")
    lezer = csv.reader(StringIO(tekst, newline=""), delimiter=";")
    ruw = next(lezer, [])
    return _kop_netjes(ruw), list(lezer), ruw


def alle_regels():
    regels = []
    if not os.path.isdir(MAP):
        return regels
    for naam in sorted(os.listdir(MAP)):
        if naam.startswith("dxlog_") and naam.endswith(".csv") and not naam.endswith(".oud.csv"):
            try:
                kop, rijen, _ruw = _lees(os.path.join(MAP, naam))
                for i, rij in enumerate(rijen):
                    r = dict(zip(kop, rij))
                    r["_bestand"], r["_nr"] = naam, i
                    regels.append(r)
            except (OSError, csv.Error):
                pass
    return regels


PLAATSEN_EXCEL = os.path.join(MAP, "plaatsen_excel.json")


def excel_plaatsen():
    try:
        with open(PLAATSEN_EXCEL, encoding="utf-8") as fh:
            return json.load(fh).get("plaatsen", {})
    except (OSError, ValueError):
        return {}


def bekende_plaatsen():
    """Locatie -> (richting-tekst, afstand): eerst uit de ingelezen Excel-lijst, daarna uit
    eerdere regels in het DX-logboek (die winnen, want die zijn nieuwer)."""
    plaatsen = {k: (v["richting"], v["km"]) for k, v in excel_plaatsen().items()}
    for r in alle_regels():
        plek = (r.get("Locatie") or "").strip()
        if plek and r.get("Coördinaten van uit luisterpost"):
            plaatsen[plek.lower()] = (r["Coördinaten van uit luisterpost"], r.get("Afstand in km", ""))
    return plaatsen


def _cijfer(waarde, grenzen):
    """grenzen van 5 naar 2: waarde >= grenzen[0] -> 5, >= grenzen[1] -> 4, ... anders 1."""
    for i, g in enumerate(grenzen):
        if waarde >= g:
            return 5 - i
    return 1


def _mediaan(v):
    v = sorted(v)
    n = len(v)
    return (v[n // 2] + v[(n - 1) // 2]) / 2


def sinpo(meting, f_hz, mode):
    """Vaste, steeds dezelfde omzetting van meetwaarden naar SINPO (1-5).
    S  signaalsterkte: mediaan S-meter in S-eenheden (S9 = -73 dBm KG/MG, -93 dBm VHF)
    I  interferentie: sterkste buurzender t.o.v. de eigen zender (MG/KG ±9/10 kHz, FM ±100 kHz):
       35 dB of meer zwakker = 5, 25 = 4, 15 = 3, 5 = 2, sterker = 1
    N  ruis: mediaan S/N  (30 dB of meer = 5)
    P  fading: hoe diep zakt het signaal? Spreiding (90e - 10e percentiel) tot 3 dB = 5, 6 = 4, 10 = 3,
       15 = 2. Maar fading die het signaal niet in de ruis trekt hoor je nauwelijks (AGC/SAM vangen het op,
       op kortegolf heel gewoon): daarom telt ook de S/N in de dips (10e percentiel): 20 dB of meer = 5,
       14 = 4, 9 = 3, 5 = 2. De gunstigste van de twee geldt.
    O  totaal: gemiddelde, maar hooguit één hoger dan de slechtste van I, N en P (de oude regel 'nooit hoger'
       was te streng: een goed te volgen uitzending met diepe fading kreeg een 1 of 2). Verstaanbaarheid kan een
       programma niet horen – het SINPO-vak blijft aanpasbaar."""
    dbm, sn, buur = meting.get("dbm") or [], meting.get("sn") or [], meting.get("buur") or []
    if len(dbm) < 4:
        return "", "te kort gemeten (minder dan 2 s op deze frequentie)"
    s9 = -93.0 if f_hz >= 30_000_000 else -73.0
    s_dbm = _mediaan(dbm)
    S = _cijfer(s_dbm, [s9, s9 - 12, s9 - 24, s9 - 36])           # S9+, S7-8, S5-6, S3-4
    sn_m = _mediaan(sn)
    N = _cijfer(sn_m, [30, 20, 12, 6])
    if buur:
        b = _mediaan(buur)
        I = _cijfer(-b, [35, 25, 15, 5])                          # 35 dB of meer onder de eigen zender = 5
    else:
        b, I = None, 5
    v = sorted(dbm)
    spreiding = v[int(0.9 * (len(v) - 1))] - v[int(0.1 * (len(v) - 1))]
    P_spreiding = _cijfer(-spreiding, [-3, -6, -10, -15])         # tot 3 dB = 5
    vs = sorted(sn)
    dip = vs[int(0.1 * (len(vs) - 1))] if vs else None              # S/N in de diepste momenten
    P = max(P_spreiding, _cijfer(dip, [20, 14, 9, 5]) if dip is not None else 1)
    O = min(round((S + I + N + P) / 4), min(I, N, P) + 1)        # hooguit één boven het laagste cijfer
    duur = meting.get("duur", 0)
    tekst = [f"S {komma(s_dbm, 0)} dBm", f"S/N {komma(sn_m, 0)} dB",
             f"buur {komma(b, 0)} dB" if b is not None and b > -59 else "geen buurzender",
             f"fading {komma(spreiding, 0)} dB" + (f" (S/N in de dips {komma(dip, 0)} dB)" if dip is not None else ""), f"{duur} s"]
    if duur < 15:
        tekst.append("kort gemeten")
    return f"{S}{I}{N}{P}{O}", " · ".join(tekst)


def voorstel(status, mem_naam="", meting=None):
    """Vooringevulde regel op basis van wat de ontvanger nu hoort."""
    hersteld = normaliseer()                           # na bewerken in Excel: eerst weer één notatie
    rds = status.get("rds") or {}
    dab = status.get("dab") or {}
    tx = status.get("tx") or {}
    station = rds.get("ps") or dab.get("zender") or mem_naam or ""
    lopend = [w for w in (rds.get("ps_lopend") or []) if any(c.isalpha() for c in w)]
    if rds.get("ps_lopend"):
        # lopende zendernaam (1.16.15): het woord van dit moment is vaak maar een stukje ("30-83");
        # liever de naam uit je logboek waar een van de woorden in voorkomt, anders de woorden zelf
        lt = status.get("logtx") or {}
        woorden = [w.lower() for w in lopend if len(w) >= 3] + [w.lower() for w in (rds.get("rt") or "").split() if len(w) >= 4]
        kies = [a for a in (lt.get("alle") or ([lt] if lt else []))
                if any(w in (a.get("station") or "").lower() for w in woorden)]
        station = kies[0]["station"] if kies else (" ".join(lopend[:3]) or station)
    nu = time.localtime()
    r = {
        "Datum": time.strftime("%Y-%m-%d", nu),
        "Tijd": time.strftime("%H:%M", nu),
        "Freq": freq_txt(status["f"]),
        "dBµV": str(dbuv(status.get("dbm", -120))),
        "Station": station,
        "Locatie": tx.get("plaats", ""),
        "Coördinaten van uit luisterpost": richting_txt(tx["richting_exact"]) if tx.get("richting_exact") is not None else "",
        "Afstand in km": str(tx["km"]) if tx.get("km") is not None else "",
        "Operator": "",
        "SINPO": "",
        "Band": status.get("band", ""),
        "Mode": status.get("mode", ""),
        "S/N dB": komma(status.get("sn", 0.0), 1),
        "PI": rds.get("pi", ""),
        "Opmerking": "",
        "SINPO-meting": "",
    }
    if meting is not None:
        r["SINPO"], r["SINPO-meting"] = sinpo(meting, status["f"], status.get("mode", ""))
    if not r["Locatie"]:
        r["_plaatsen"] = {k: {"richting": v[0], "km": v[1]} for k, v in bekende_plaatsen().items()}
    r["_stations"] = bekende_stations()
    if hersteld.get("richting"):
        r["_melding"] = f"{hersteld['richting']} regel(s) zonder richting aangevuld uit bekende plaatsen (reservekopie in de map dxlog)."
    if hersteld.get("grootcirkel"):
        r["_melding"] = (r.get("_melding", "") + " " if r.get("_melding") else "") + \
            f"{hersteld['grootcirkel']} regel(s): richting verbeterd naar de grootcirkel (de echte richting voor de antenne; reservekopie in de map dxlog)."
    return r


def bekende_stations():
    """Alle stationsnamen die al gelogd zijn (zelfde schrijfwijze als de laatste keer), op alfabet."""
    namen = {}
    for regel in sorted(alle_regels(), key=lambda x: (x.get("Datum", ""), x.get("Tijd", ""))):
        n = " ".join((regel.get("Station") or "").split())
        if n:
            namen[n.lower()] = n
    return sorted(namen.values(), key=str.lower)


# ---------- één notatie: datum jaar-maand-dag (sorteert goed), tijd uu:mm, frequentie zoals EasyDX hem schrijft.
# Wordt een dxlog-bestand in Excel geopend en opgeslagen, dan maakt Excel er vaak 4-12-2026 en 6160 van;
# normaliseer() zet dat terug (met een reservekopie als .oud.csv).
_DATUM_DMJ = re.compile(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\s*$")
_DATUM_JMD = re.compile(r"^\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")


def iso_datum(t):
    t = (t or "").strip()
    m = _DATUM_DMJ.match(t)
    if m:
        d, mnd, j = (int(x) for x in m.groups())
        if 1 <= d <= 31 and 1 <= mnd <= 12:
            return f"{j:04d}-{mnd:02d}-{d:02d}"
    m = _DATUM_JMD.match(t)
    if m:
        j, mnd, d = (int(x) for x in m.groups())
        if 1 <= d <= 31 and 1 <= mnd <= 12:
            return f"{j:04d}-{mnd:02d}-{d:02d}"
    return t


def nette_tijd(t):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", t or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else (t or "").strip()


def nette_freq(t):
    f = freq_hz(t)
    return freq_txt(f) if f else (t or "").strip()


def _netjes(r):
    """Zet Datum, Tijd en Freq van een regel (dict) in de EasyDX-notatie; geeft True als er iets veranderde."""
    oud = (r.get("Datum"), r.get("Tijd"), r.get("Freq"))
    if r.get("Datum"):
        r["Datum"] = iso_datum(r["Datum"])
    if r.get("Tijd"):
        r["Tijd"] = nette_tijd(r["Tijd"])
    if r.get("Freq"):
        r["Freq"] = nette_freq(r["Freq"])
    return (r.get("Datum"), r.get("Tijd"), r.get("Freq")) != oud


def _richting_bronnen():
    """Plaats -> (richting, km) uit de Excel-plaatsen, regels met een richting en eerder opgezochte plaatsen."""
    import zenderdb
    bron = {k: (v["richting"], v["km"]) for k, v in excel_plaatsen().items()}
    for r in alle_regels():
        plek = (r.get("Locatie") or "").strip().lower()
        if plek and r.get("Coördinaten van uit luisterpost"):
            bron[plek] = (r["Coördinaten van uit luisterpost"], r.get("Afstand in km", ""))
    try:
        qth = zenderdb.lees_qth()
        for naam, hit in _osm_bewaard().items():
            if naam not in bron and hit.get("lat") is not None:
                km, _ = zenderdb.afstand_richting(qth[0], qth[1], hit["lat"], hit["lon"])
                bron[naam] = (richting_txt(koers(qth[0], qth[1], hit["lat"], hit["lon"])), str(round(km)))
    except Exception:  # noqa: BLE001 – geen eigen locatie of kapotte cache: dan alleen de andere bronnen
        pass
    return bron


def normaliseer():
    """Alle dxlog-bestanden in één notatie (zie boven), kolomnamen hersteld en een lege richting aangevuld
    als de plaats bekend is. Alleen bestanden waarin iets verandert worden herschreven, eerst met een
    reservekopie. 'Al gekopieerd naar Excel' blijft kloppen. Geeft {"notatie": n, "richting": n}."""
    uit = {"notatie": 0, "richting": 0, "grootcirkel": 0}
    if not os.path.isdir(MAP):
        return uit
    aantal, hernoem, bron, gc = 0, {}, None, None
    for naam in sorted(os.listdir(MAP)):
        if not (naam.startswith("dxlog_") and naam.endswith(".csv")) or naam.endswith(".oud.csv"):
            continue
        pad = os.path.join(MAP, naam)
        try:
            kop, rijen, ruw = _lees(pad)
            if not kop:
                continue
            nieuw_rijen, veranderd = [], 0
            for rij in rijen:
                r = dict(zip(kop, rij))
                oudsleutel = _sleutel(dict(r, _bestand=naam))
                if _netjes(r):
                    veranderd += 1
                    hernoem[oudsleutel] = _sleutel(dict(r, _bestand=naam))
                plek = (r.get("Locatie") or "").strip().lower()
                if plek and "?" not in plek and not r.get("Coördinaten van uit luisterpost") and "Coördinaten van uit luisterpost" in kop:
                    if bron is None:
                        bron = _richting_bronnen()
                    if plek in bron and bron[plek][0]:
                        r["Coördinaten van uit luisterpost"] = bron[plek][0]
                        if not r.get("Afstand in km"):
                            r["Afstand in km"] = bron[plek][1]
                        veranderd += 1
                        uit["richting"] += 1
                # richting die EasyDX vroeger als vaste kompaskoers (loxodroom) uitrekende -> grootcirkel
                oud = _graden(r.get("Coördinaten van uit luisterpost"))
                if plek and oud is not None:
                    if gc is None:
                        gc = _grootcirkel_bronnen()
                    if plek in gc:
                        lox, goed = gc[plek]
                        afw = lambda a, b: abs((a - b + 180) % 360 - 180)
                        if afw(oud, lox) < 0.02 and afw(goed, lox) >= 0.05:
                            r["Coördinaten van uit luisterpost"] = richting_txt(goed)
                            veranderd += 1
                            uit["grootcirkel"] += 1
                nieuw_rijen.append([r.get(k, "") for k in kop] + rij[len(kop):])
            if not veranderd and ruw == kop:
                continue
            reserve = os.path.join(MAP, naam[:-4] + time.strftime(".%Y%m%d-%H%M%S") + ".oud.csv")
            with open(pad, "rb") as a, open(reserve, "wb") as b:
                b.write(a.read())
            tijdelijk = pad + ".nieuw"
            with open(tijdelijk, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(kop)
                w.writerows(nieuw_rijen)
            os.replace(tijdelijk, pad)
            aantal += veranderd
        except (OSError, csv.Error):
            continue                                   # bijv. bestand staat open in Excel: volgende keer
    if hernoem and os.path.exists(GEKOPIEERD):
        al = _gekopieerd()
        al |= {hernoem[k] for k in al if k in hernoem}
        _bewaar_gekopieerd(al)
    uit["notatie"] = aantal - uit["richting"] - uit["grootcirkel"]
    return uit


def opslaan(regel):
    r = {k: str(regel.get(k, "") or "").replace("\n", " ").strip() for k in KOP}
    _netjes(r)
    # plaats al eerder gelogd en nog geen richting? dan die gegevens overnemen
    if r["Locatie"] and not r["Coördinaten van uit luisterpost"]:
        bekend = bekende_plaatsen().get(r["Locatie"].lower())
        if bekend:
            r["Coördinaten van uit luisterpost"], r["Afstand in km"] = bekend[0], (r["Afstand in km"] or bekend[1])
    os.makedirs(MAP, exist_ok=True)
    pad = bestandsnaam(r["Band"])
    _bijwerken(pad)
    nieuw = not os.path.exists(pad)
    with open(pad, "a", encoding="utf-8-sig" if nieuw else "utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        if nieuw:
            w.writerow(KOP)
        w.writerow([r[k] for k in KOP])
    r["_bestand"] = os.path.basename(pad)
    r["_excel"] = excel_tekst(r)
    return r


def _bijwerken(pad):
    """Oud bestand (zonder SINPO-kolommen)? Eenmalig herschrijven met de nieuwe kolommen;
    een reservekopie blijft staan als .oud.csv."""
    if not os.path.exists(pad):
        return
    try:
        kop, rijen, ruw = _lees(pad)
        with open(pad, "rb") as fh:
            utf8 = True
            try:
                fh.read().decode("utf-8-sig")
            except UnicodeDecodeError:
                utf8 = False                           # door Excel als 'CSV' (Windows-tekenset) opgeslagen
        if ruw == KOP and utf8:
            return
        regels = [dict(zip(kop, rij)) for rij in rijen]       # kolommen op (herstelde) naam: niets raakt kwijt
        reserve = pad[:-4] + time.strftime(".%Y%m%d-%H%M%S") + ".oud.csv"
        with open(pad, "rb") as a, open(reserve, "wb") as b:   # altijd een reservekopie van precies dit bestand
            b.write(a.read())
        with open(pad, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(KOP)
            for r in regels:
                w.writerow([r.get(k, "") for k in KOP])
    except (OSError, csv.Error, StopIteration):
        pass


VERWIJDERD = os.path.join(MAP, "verwijderd.csv")
_CONTROLE = ("Datum", "Tijd", "Freq", "Station", "Locatie")


def _bewaar_oud(bestand, rij, kop, reden):
    nieuw = not os.path.exists(VERWIJDERD)
    with open(VERWIJDERD, "a", encoding="utf-8-sig" if nieuw else "utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        if nieuw:
            w.writerow(["Verwijderd op", "Uit bestand"] + kop)
        w.writerow([time.strftime("%Y-%m-%d %H:%M") + (" (" + reden + ")" if reden else ""), bestand] + rij)


def wijzig(bestand, nr, controle, nieuw):
    """Past een opgeslagen regel aan. De oude versie gaat naar dxlog/verwijderd.csv (\"gewijzigd\").
    Hoort de regel na de wijziging in een andere band, dan verhuist hij naar dat bestand."""
    if not re.fullmatch(r"dxlog_[\w,\-]+\.csv", bestand or "") or bestand.endswith(".oud.csv"):
        return {"fout": "Onbekend bestand."}
    pad = os.path.join(MAP, bestand)
    try:
        kop, rijen, _ruw = _lees(pad)
        if not kop:
            return {"fout": "Bestand is leeg."}
        nr = int(nr)
        if not 0 <= nr < len(rijen):
            return {"fout": "Regel niet gevonden (al verwijderd?)."}
        oud = dict(zip(kop, rijen[nr]))
        if any((oud.get(k) or "") != (controle.get(k) or "") for k in _CONTROLE):
            return {"fout": "Regel is intussen veranderd; open het venster opnieuw en probeer nog eens."}
        r = {k: oud.get(k, "") for k in KOP}
        for k in KOP:
            if k in nieuw:
                r[k] = str(nieuw.get(k) or "").replace("\n", " ").strip()
        _netjes(r)
        if os.path.basename(bestandsnaam(r["Band"])) == bestand and kop == KOP:
            rijen[nr] = [r[k] for k in KOP]
            tijdelijk = pad + ".nieuw"
            with open(tijdelijk, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(kop)
                w.writerows(rijen)
            os.replace(tijdelijk, pad)
            _bewaar_oud(bestand, [oud.get(k, "") for k in kop], kop, "gewijzigd")
            r["_bestand"] = bestand
            r["_excel"] = excel_tekst(r)
            return r
        weg = verwijder(bestand, nr, controle, reden="gewijzigd")
        if weg.get("fout"):
            return weg
        return opslaan(r)
    except (OSError, csv.Error, StopIteration, ValueError):
        return {"fout": "Wijzigen lukte niet (staat het bestand open in Excel?)."}


def verwijder(bestand, nr, controle, reden=""):
    """Haalt één regel uit een dxlog-bestand. Alleen als de regel nog precies dezelfde is als op
    het scherm (controle). De weggehaalde regel gaat naar dxlog/verwijderd.csv (terug te halen)."""
    if not re.fullmatch(r"dxlog_[\w,\-]+\.csv", bestand or "") or bestand.endswith(".oud.csv"):
        return {"fout": "Onbekend bestand."}
    pad = os.path.join(MAP, bestand)
    try:
        kop, rijen, _ruw = _lees(pad)
        if not kop:
            return {"fout": "Bestand is leeg."}
        nr = int(nr)
        if not 0 <= nr < len(rijen):
            return {"fout": "Regel niet gevonden (al verwijderd?)."}
        regel = dict(zip(kop, rijen[nr]))
        if any((regel.get(k) or "") != (controle.get(k) or "") for k in _CONTROLE):
            return {"fout": "Regel is intussen veranderd; open het venster opnieuw en probeer nog eens."}
        weg = rijen.pop(nr)
        tijdelijk = pad + ".nieuw"
        with open(tijdelijk, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(kop)
            w.writerows(rijen)
        os.replace(tijdelijk, pad)
        _bewaar_oud(bestand, weg, kop, reden)
    except (OSError, csv.Error, StopIteration, ValueError):
        return {"fout": "Verwijderen lukte niet (staat het bestand open in Excel?)."}
    return {"ok": True}


def freq_hz(tekst):
    """Terug van de Freq-tekst naar Hz: MG/KG staan in kHz (vanaf 500), VHF/UHF in MHz.
    Langegolf (148–284 kHz) staat als heel getal zonder komma (bijv. "225"); MHz in dat gebied heeft altijd decimalen."""
    t = str(tekst).strip()
    try:
        v = float(t.replace(",", "."))
    except ValueError:
        return None
    return v * 1e3 if v >= 500 or is_lg_tekst(t, v) else v * 1e6


def is_lg_tekst(t, v):
    return not any(c in t for c in ",.") and 148 <= v <= 284


def laatste(n=30, band=None, band_van=None):
    regels = alle_regels()
    if band:
        def hoort_bij(r):
            if (r.get("Band") or "") == band:
                return True
            if band_van:                          # oude regels zonder (of met een andere) bandnaam: kijk naar de frequentie
                f = freq_hz(r.get("Freq", ""))
                return f is not None and band_van(f) == band
            return False
        regels = [r for r in regels if hoort_bij(r)]
    regels.sort(key=lambda r: (r.get("Datum", ""), r.get("Tijd", "")))
    return regels[-n:][::-1]


# ---------- plaatsen inlezen uit een eigen Excel-lijst (.xlsx), zonder extra onderdelen
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}


def _kolom(ref):
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + ord(ch.upper()) - 64
        else:
            break
    return n - 1


def xlsx_bladen(data):
    """Geeft [(bladnaam, {rij: {kolom: waarde}})] terug. Alleen tekst en getallen (genoeg hier)."""
    z = zipfile.ZipFile(BytesIO(data))
    teksten = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            teksten.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("pr:Relationship", _NS)}
    uit = []
    for blad in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", _NS):
        doel = rels.get(blad.get("{%s}id" % _NS["r"]), "")
        pad = doel.lstrip("/") if doel.startswith("/") else "xl/" + doel
        if pad not in z.namelist():
            continue
        rijen = {}
        for c in ET.fromstring(z.read(pad)).iter("{%s}c" % _NS["m"]):
            ref = c.get("r", "")
            rij = int("".join(ch for ch in ref if ch.isdigit()) or 0)
            t, v = c.get("t"), c.find("m:v", _NS)
            if t == "s" and v is not None:
                waarde = teksten[int(v.text)]
            elif t == "inlineStr":
                waarde = "".join(x.text or "" for x in c.iter("{%s}t" % _NS["m"]))
            elif v is not None:
                waarde = v.text
                if t != "str":
                    try:
                        waarde = float(waarde)
                    except (TypeError, ValueError):
                        pass
            else:
                continue
            rijen.setdefault(rij, {})[_kolom(ref)] = waarde
        uit.append((blad.get("name", "?"), rijen))
    return uit


def _getal(x):
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(x or ""))
    return float(m.group(0).replace(",", ".")) if m else None


def importeer_excel(data, bewaren=True):
    """Leest uit elk tabblad de kolommen Locatie / Coördinaten (richting) / Afstand.
    Alleen regels met een plaats, een richting in graden en een afstand tellen mee; plaatsen
    met '?' worden overgeslagen. Staat een plaats er vaker in met verschillende waarden, dan
    wint de waarde die het vaakst voorkomt (bij gelijkspel de laatste)."""
    try:
        bladen = xlsx_bladen(data)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError):
        return {"fout": "Dit lijkt geen Excel-bestand (.xlsx). Sla de lijst in Excel op als .xlsx en probeer opnieuw."}
    gevonden = collections.defaultdict(list)
    gebruikt, regels, zonder = [], 0, 0
    for naam, rijen in bladen:
        kop = None
        for r in sorted(rijen)[:15]:
            tekst = {k: str(v).lower() for k, v in rijen[r].items() if isinstance(v, str)}
            kl = next((k for k, v in tekst.items() if "locatie" in v or "plaats" in v), None)
            ka = next((k for k, v in tekst.items() if "afstand" in v), None)
            kr = next((k for k, v in tekst.items() if "coördinaten" in v or "coordinaten" in v
                       or "richting" in v or "graden" in v), None)
            if None not in (kl, ka, kr):
                kop = (r, kl, kr, ka)
                break
        if not kop:
            continue
        r0, kl, kr, ka = kop
        n_blad = 0
        for r in sorted(rijen):
            if r <= r0:
                continue
            rij = rijen[r]
            plek = str(rij.get(kl) or "").replace("\xa0", " ").strip()
            if not plek or isinstance(rij.get(kl), float):
                continue
            regels += 1
            graden, km = _getal(rij.get(kr)), _getal(rij.get(ka))
            if "?" in plek or graden is None or km is None or not 0 <= graden <= 360 or km < 0:
                zonder += 1
                continue
            gevonden[plek.lower()].append((plek, round(graden, 2), round(km)))
            n_blad += 1
        if n_blad:
            gebruikt.append(f"{naam} ({n_blad})")
    plaatsen, twijfel = {}, []
    for sleutel, lijst in gevonden.items():
        tel = collections.Counter((g, k) for _, g, k in lijst)
        hoogste = max(tel.values())
        g, k = next(x[1:] for x in reversed(lijst) if tel[x[1:]] == hoogste)
        if len(tel) > 1:
            twijfel.append(lijst[-1][0])
        plaatsen[sleutel] = {"naam": lijst[-1][0], "richting": richting_txt(g), "km": str(k)}
    if not plaatsen:
        return {"fout": "Geen plaatsen gevonden. Er moet een kolom Locatie, een kolom met de richting "
                        "(Coördinaten / Richting, in graden) en een kolom Afstand in staan."}
    if bewaren:
        os.makedirs(MAP, exist_ok=True)
        with open(PLAATSEN_EXCEL, "w", encoding="utf-8") as fh:
            json.dump({"ingelezen": time.strftime("%Y-%m-%d %H:%M"), "plaatsen": plaatsen}, fh,
                      ensure_ascii=False, indent=1)
    return {"plaatsen": len(plaatsen), "regels": regels, "zonder": zonder,
            "tabbladen": gebruikt, "twijfel": sorted(twijfel)}


# ---------- nieuwe plaats opzoeken via OpenStreetMap (Nominatim)
# Alleen de plaatsnaam gaat naar OpenStreetMap; richting en afstand worden hier uitgerekend vanaf
# de eigen locatie (zenderdb_qth.txt). Gevonden plaatsen worden bewaard in dxlog/plaatsen_osm.json,
# zodat dezelfde plaats niet nog eens hoeft te worden opgezocht (regels van Nominatim: max. 1 per seconde).
PLAATSEN_OSM = os.path.join(MAP, "plaatsen_osm.json")
OSM_URL = "https://nominatim.openstreetmap.org/search?"
_osm_slot = threading.Lock()
_osm_laatst = [0.0]


def _osm_bewaard():
    try:
        with open(PLAATSEN_OSM, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _osm_vraag(naam, wereld=False):
    """Geeft [(lat, lon, plaats, provincie, land)] of gooit een fout. Eerst in de buurlanden
    (piraten, MG); wereld=True zoekt overal (kortegolf: Roemenië, China, …)."""
    opties = {"q": naam, "format": "jsonv2", "limit": 5, "addressdetails": 1, "accept-language": "nl"}
    if not wereld:
        opties["countrycodes"] = "nl,be,de,lu,fr,gb"
    q = urllib.parse.urlencode(opties)
    with _osm_slot:
        wacht = 1.1 - (time.time() - _osm_laatst[0])
        if wacht > 0:
            time.sleep(wacht)
        req = urllib.request.Request(OSM_URL + q, headers={
            "User-Agent": "EasyDX (hobbyprogramma)", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
        finally:
            _osm_laatst[0] = time.time()
    # alleen echte plaatsen (dorp, stad, buurtschap, gemeente); geen straten, bedrijven of bushaltes
    plekken = [d for d in data if d.get("category") in ("place", "boundary")] or data[:1]
    uit = []
    for d in plekken:
        a = d.get("address", {})
        plaats = (a.get("village") or a.get("town") or a.get("city") or a.get("hamlet")
                  or a.get("suburb") or a.get("municipality") or d.get("name") or naam)
        uit.append((float(d["lat"]), float(d["lon"]), plaats, a.get("state") or a.get("province") or "",
                    (a.get("country_code") or "").upper()))
    return uit


def _komma(naam):
    """Roemeense letters: veel websites schrijven ş/ţ met een cedille, de kaart met een komma (ș/ț)."""
    return naam.translate(str.maketrans("ŞşŢţ", "ȘșȚț"))


def koers(lat1, lon1, lat2, lon2):
    """Richting langs de grootcirkel: de kortste weg, die radiogolven ook nemen – de juiste richting
    voor de antenne/rotor. (Tot 1.15.94: vaste kompaskoers/loxodroom zoals distance.to; in Nederland
    scheelt dat hooguit een halve graad, op kortegolf-afstanden tientallen graden.)"""
    import zenderdb
    return zenderdb.afstand_richting(lat1, lon1, lat2, lon2)[1]


def _loxodroom(lat1, lon1, lat2, lon2):
    """Oude berekening (vaste kompaskoers); alleen om oude regels te herkennen en te verbeteren."""
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    if abs(dl) > math.pi:
        dl -= math.copysign(2 * math.pi, dl)
    dpsi = math.log(math.tan(math.pi / 4 + p2 / 2) / math.tan(math.pi / 4 + p1 / 2))
    return (math.degrees(math.atan2(dl, dpsi)) + 360) % 360


def _graden(txt):
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*°", txt or "")
    return float(m.group(1).replace(",", ".")) if m else None


def _grootcirkel_bronnen():
    """Plaats -> (oude loxodroom-richting, grootcirkel-richting) voor eerder opgezochte plaatsen (OpenStreetMap)."""
    import zenderdb
    uit = {}
    try:
        qth = zenderdb.lees_qth()
        for naam, hit in _osm_bewaard().items():
            if hit.get("lat") is not None and not hit.get("andere"):
                uit[naam] = (_loxodroom(qth[0], qth[1], hit["lat"], hit["lon"]), koers(qth[0], qth[1], hit["lat"], hit["lon"]))
    except Exception:  # noqa: BLE001
        pass
    return uit


def zoek_plaats(naam, qth=None, vraag=None, f_hz=None, zdb=None):
    """Richting en afstand naar een plaats die nog niet in het logboek staat.
    FM/VHF (f_hz vanaf 30 MHz): eerst de zendmastlijst (maps.fmdx.org) – een zendmast met die naam is
    betrouwbaarder dan een willekeurige plaats met dezelfde naam op de kaart. Daarna OpenStreetMap; zijn er
    meer plaatsen met die naam, dan op FM de dichtstbijzijnde (FM komt zelden van ver) en altijd twijfel."""
    import zenderdb
    naam = " ".join((naam or "").split())
    if len(naam) < 2 or "?" in naam:
        return {"fout": "Geen plaatsnaam."}
    qth = qth or zenderdb.lees_qth()
    vhf = bool(f_hz and f_hz >= 30e6)
    if vhf and zdb is not None:
        m = zdb.zoek_locatie(naam, f_hz)
        if m:
            km, _ = zenderdb.afstand_richting(qth[0], qth[1], m[0], m[1])
            graden = koers(qth[0], qth[1], m[0], m[1])
            return {"richting": richting_txt(graden), "km": str(round(km)), "bron": "zendmast",
                    "gevonden": m[2] + (f" {m[3]}" if m[3] and m[3] != "HOL" else "") + " (zendmast uit de zendmastlijst)",
                    "twijfel": False}
    bewaard = _osm_bewaard()
    hit = bewaard.get(naam.lower())
    if not hit or hit.get("v") != 3:                  # v3: ook de andere kandidaten bewaard
        try:
            lijst = (vraag or _osm_vraag)(naam)
            if not lijst and vraag is None:
                lijst = _osm_vraag(naam, wereld=True)           # niet in de buurlanden: hele wereld
            if not lijst and vraag is None and _komma(naam) != naam:
                lijst = _osm_vraag(_komma(naam), wereld=True)   # Roemeens: ş/ţ met komma i.p.v. cedille
        except Exception:
            return {"fout": "Opzoeken lukte niet (geen internet?). Vul richting en afstand zelf in."}
        if not lijst:
            return {"fout": f"\"{naam}\" niet gevonden op de kaart. Vul richting en afstand zelf in."}
        lat, lon, plaats, prov, land = lijst[0]
        hit = {"v": 3, "lat": round(lat, 5), "lon": round(lon, 5), "plaats": plaats, "provincie": prov, "land": land,
               "andere": any(zenderdb.afstand_richting(lat, lon, x[0], x[1])[0] > 15 for x in lijst[1:]),
               "alle": [[round(x[0], 5), round(x[1], 5), x[2], x[3], x[4]] for x in lijst[:5]]}
        bewaard[naam.lower()] = hit
        try:
            os.makedirs(MAP, exist_ok=True)
            with open(PLAATSEN_OSM, "w", encoding="utf-8") as fh:
                json.dump(bewaard, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass
    lat, lon, plaats, prov, land = hit["lat"], hit["lon"], hit["plaats"], hit.get("provincie", ""), hit.get("land", "")
    if vhf and hit.get("andere") and hit.get("alle"):
        # FM: van de plaatsen met deze naam de dichtstbijzijnde
        lat, lon, plaats, prov, land = min(hit["alle"], key=lambda x: zenderdb.afstand_richting(qth[0], qth[1], x[0], x[1])[0])
    km, _ = zenderdb.afstand_richting(qth[0], qth[1], lat, lon)
    graden = koers(qth[0], qth[1], lat, lon)
    waar = plaats + (f" ({prov})" if prov else "")
    if land and land != "NL":
        waar += " " + land
    uit = {"richting": richting_txt(graden), "km": str(round(km)), "gevonden": waar, "twijfel": bool(hit.get("andere"))}
    if vhf and km > 300:
        uit["ver"] = True                              # FM van meer dan 300 km: kan (tropo), maar even nakijken
    return uit


# ---------- zender uit het eigen logboek tonen op het display
_log_cache = {"sleutel": None, "regels": []}


def _logregels():
    """Alle regels, maar alleen opnieuw lezen als een dxlog-bestand veranderd is (status komt vaak)."""
    try:
        sleutel = tuple(sorted((n, os.path.getmtime(os.path.join(MAP, n))) for n in os.listdir(MAP)
                               if n.startswith("dxlog_") and n.endswith(".csv") and not n.endswith(".oud.csv")))
    except OSError:
        sleutel = ()
    if sleutel != _log_cache["sleutel"]:
        regels = []
        for r in alle_regels():
            f = freq_hz(r.get("Freq", ""))
            if f and (r.get("Station") or "").strip():
                regels.append((f, r))
        regels.sort(key=lambda x: (x[1].get("Datum", ""), x[1].get("Tijd", "")))
        _log_cache.update(sleutel=sleutel, regels=regels)
    return _log_cache["regels"]


def zoek_log(f_hz):
    """Laatst gelogde zender op (bijna) deze frequentie: onder 30 MHz binnen 1 kHz, daarboven binnen 15 kHz."""
    tol = 1000 if f_hz < 30e6 else 15000
    hits = [r for f, r in _logregels() if abs(f - f_hz) <= tol]
    if not hits:
        return None
    def kort(r):
        return {"station": r.get("Station", ""), "locatie": r.get("Locatie", ""),
                "richting": r.get("Coördinaten van uit luisterpost", ""), "km": r.get("Afstand in km", ""),
                "datum": r.get("Datum", ""), "tijd": r.get("Tijd", "")}
    # per naam de laatste regel; nieuwste eerst (het display wisselt ertussen als het er meer zijn)
    per_naam = {}
    for h in hits:
        per_naam[(h.get("Station") or "").strip().lower()] = h
    alle = sorted(per_naam.values(), key=lambda r: (r.get("Datum", ""), r.get("Tijd", "")), reverse=True)
    # Onbekende velden ("", "?") van de laatste regel aanvullen uit oudere regels met dezelfde naam:
    # zo blijft "Dedemsvaart · 64 km" staan als je later nog eens logt zonder locatie (Jan 23 dec).
    def aangevuld(r):
        k = kort(r)
        naam = (r.get("Station") or "").strip().lower()
        for veld, kol in (("locatie", "Locatie"), ("richting", "Coördinaten van uit luisterpost"), ("km", "Afstand in km")):
            if (k[veld] or "").strip(" ?") == "":
                for h in reversed(hits):
                    w = (h.get(kol) or "").strip()
                    if (h.get("Station") or "").strip().lower() == naam and w.strip(" ?"):
                        k[veld] = w
                        break
        return k
    uit = aangevuld(hits[-1])
    uit.update(aantal=len(alle), alle=[aangevuld(r) for r in alle[:8]])
    return uit


# ---------- "KOPIEER NIEUWE REGELS": regels die nog niet naar de eigen Excel-lijst zijn gekopieerd
GEKOPIEERD = os.path.join(MAP, "gekopieerd.json")


def _sleutel(r):
    return "|".join([r.get("_bestand", "")] + [(r.get(k) or "") for k in ("Datum", "Tijd", "Freq", "Station")])


def _gekopieerd():
    """Set met sleutels van regels die al gekopieerd zijn. Bestaat het bestand nog niet (eerste keer),
    dan tellen alle bestaande regels als al gekopieerd – die heb je tot nu toe zelf meteen geplakt."""
    try:
        with open(GEKOPIEERD, encoding="utf-8") as fh:
            return set(json.load(fh))
    except FileNotFoundError:
        alles = {_sleutel(r) for r in alle_regels()}
        _bewaar_gekopieerd(alles)
        return alles
    except (OSError, ValueError):
        return set()


def _bewaar_gekopieerd(sleutels):
    try:
        os.makedirs(MAP, exist_ok=True)
        with open(GEKOPIEERD, "w", encoding="utf-8") as fh:
            json.dump(sorted(sleutels), fh, ensure_ascii=False)
    except OSError:
        pass


def nieuwe_regels(band=None, band_van=None):
    """Nog niet gekopieerde regels (oudste eerst) als tekst voor Excel (tab tussen kolommen)."""
    al = _gekopieerd()
    regels = [r for r in laatste(n=10 ** 6, band=band, band_van=band_van) if _sleutel(r) not in al]
    regels.reverse()                                       # laatste() geeft nieuwste eerst
    return {"aantal": len(regels), "sleutels": [_sleutel(r) for r in regels],
            "tekst": "\r\n".join(excel_tekst(r) for r in regels)}


def alle_regels_tekst(band=None, band_van=None):
    """Alle regels van een band (oudste eerst) als tekst voor Excel: om een apart Excel-logboek in één keer
    gelijk te trekken met EasyDX."""
    regels = list(reversed(laatste(n=10 ** 6, band=band, band_van=band_van)))
    return {"aantal": len(regels), "sleutels": [_sleutel(r) for r in regels],
            "tekst": "\r\n".join(excel_tekst(r) for r in regels)}


def markeer_gekopieerd(sleutels):
    al = _gekopieerd()
    al.update(sleutels or [])
    _bewaar_gekopieerd(al)
    return {"ok": True}


def gewijzigd_gekopieerd(oud, nieuw):
    """Een aangepaste regel die al in Excel stond, blijft als 'gekopieerd' tellen (je past hem daar zelf aan)."""
    al = _gekopieerd()
    if _sleutel(oud) in al:
        al.add(_sleutel(nieuw))
        _bewaar_gekopieerd(al)
