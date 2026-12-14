"""Maakt stations.json voor EasyDX (knop WIE IS DIT? en Engelse FM-zenders op RDS-code).

Invoer: data.js van de EasyDX frequentie database (window.DXDB = {...}).
Alleen bronnen die openbaar gebruikt mogen worden gaan mee:
  EiBi (vrij te gebruiken en verspreiden), Ofcom TxParams (UK Open Government Licence),
  Wikipedia-langegolf (CC BY-SA), LPAM-lijst PE9MJ (toestemming, met bronvermelding),
  losse Europese MG-zenders (feiten uit Wikipedia/officiële sites).
Niet mee: aanvullingen uit QSL Report, e-mailadressen, postadressen.
Van contactgegevens gaan alleen websites, luisterpagina's en streams mee.

Gebruik: python maak_stations.py pad/naar/data.js uitvoer/stations.json
"""
import json
import sys

BRONNEN = {
    "EiBi": "EiBi (eibispace.de)",
    "Ofcom": "Ofcom TxParams – Contains Ofcom data (Open Government Licence)",
    "LPAM-lijst": "LPAM-gegevens: PE9MJ (pe9mj.nl)",
    "MW-Europa": "Wikipedia / officiële websites",
    "Wikipedia": "Wikipedia – List of longwave radio broadcasters (CC BY-SA)",
    "Website": "website van de omroep",
}
KORT = {"United Kingdom of Great Britain and Northern Ireland": "United Kingdom", "The Netherlands": "Netherlands",
        "Korea, North (Democratic People's Republic)": "North Korea", "Korea, South (Republic)": "South Korea",
        "China (People's Republic)": "China", "Taiwan (Republic of China)": "Taiwan",
        "United States of America": "USA", "Russian Federation": "Russia"}


def kort_land(n):
    import re
    n = KORT.get(n, n)
    return re.sub(r"\s*\(.*?\)\s*$", "", n) if len(n) > 22 else n


def main(invoer, uitvoer):
    s = open(invoer, encoding="utf-8").read()
    d = json.loads(s[s.index("{"):s.rstrip().rstrip(";").rindex("}") + 1])
    c = d["cols"]
    rijen, fm = [], []
    for r in d["rows"]:
        r = dict(zip(c, r))
        src = r["src"]
        if src == "Aanvulling":
            if r["src_note"].startswith("Wikipedia"):
                src = "Wikipedia"             # langegolf uit Wikipedia
            elif r["src_note"].startswith("Officiële website"):
                src = "Website"               # gegevens van de omroep zelf
            else:
                continue                      # niet: aanvullingen uit QSL Report
        if src not in BRONNEN:
            continue
        if "(***)" in r["name"]:
            r["name"] = "Onbekend (***)"      # PE9MJ: ***-stations zonder naam
        khz = float(r["khz"])
        try:
            lat, lon = float(r["lat"]), float(r["lon"])
        except (TypeError, ValueError):
            lat = lon = None
        if src == "Ofcom" and khz > 30000:
            if r["pi"] and khz < 110000:      # FM met RDS-code (DAB niet)
                fm.append([round(khz / 1000, 2), r["pi"].upper(), r["name"], r["site"], lat, lon,
                           r["notes"].split(" kW")[0].replace("ERP ", "") if r["notes"].startswith("ERP ") else ""])
            continue
        if khz > 30000:
            continue
        rijen.append([khz, r["time"], r["days"], r["itu"], r["name"], r["lang"], r["target"], r["site"],
                      lat, lon, r["kw"], r["type"], src, r["contact_id"], r["start"], r["stop"]])
    contacten = {}
    for k, v in d["contacts"].items():
        if v.get("niveau") not in ("officieel", "recent"):
            continue
        contacten[k] = {x: v[x] for x in ("website", "listen_page", "stream") if v.get(x)}
    for r in rijen:
        if r[13] and r[13] not in contacten:
            r[13] = ""
    uit = {"bouw": d["meta"].get("built", ""), "seizoen": d["meta"].get("season", ""),
           "kolommen": ["khz", "tijd", "dagen", "itu", "naam", "taal", "doel", "plaats", "lat", "lon", "kw",
                        "soort", "bron", "contact", "start", "stop"],
           "rijen": rijen, "fm_kolommen": ["mhz", "pi", "naam", "plaats", "lat", "lon", "erp_kw"], "fm": fm,
           "landen": {k: kort_land(v) for k, v in d["countries"].items()}, "contacten": contacten, "bronnen": BRONNEN}
    with open(uitvoer, "w", encoding="utf-8") as f:
        json.dump(uit, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(rijen)} regels LG/MG/KG, {len(fm)} FM-zenders (VK, RDS-code), {len(contacten)} contacten -> {uitvoer}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
