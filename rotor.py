"""Rotorbesturing voor EasyDX.

Drie manieren om een rotor aan te sturen (keuze in het venster ROTOR, bewaard in rotor.json):
  - "pst"     : PstRotator via UDP (in PstRotator: Setup → UDP Control aan). Opdrachten naar poort 12000,
                antwoorden (stand) komen terug op poort 12001.
  - "rotctld" : Hamlib rotctld via TCP (standaard poort 4533) – ook PstRotator kan zo'n server zijn
                ("Rotctrol Hamlib Server"), net als rotctld zelf met vrijwel elke rotorinterface.
  - "gs232"   : rechtstreeks via een COM-poort met het Yaesu GS-232-protocol (bijv. ERC-M, ERC-DUO, ARS-USB,
                K3NG-Arduino, Yaesu GS-232A/B). "adres" = COM-poort (COM3), "poort" = baudrate (meestal 9600).
                Opvragen "C" → "+0235" of "AZ=235", draaien "M235", stoppen "S".
  - "demo"    : nagebootste rotor (draait 6°/s, aanslag op noord) om zonder rotor te proberen.

Functies: DRAAI naar een richting, STOP, en ZOEKEN: de antenne één keer rond (eerst naar het dichtstbijzijnde
uiteinde, dan in één keer naar het andere; stopt zodra alle richtingen gemeten zijn), onderweg
S/N (of signaalsterkte) per richting meten, daarna naar de beste richting (hoogste S/N) of – voor een
stoorzender – naar de richting met het zwakste signaal (nulpunt).

NOORD IJKEN: staat de rotor niet precies op het noorden uitgericht, dan rekent EasyDX een vaste correctie
("offset") uit met een zender waarvan de richting bekend is. Bij een loop ligt het (scherpe) nulpunt dwars
op de zender (±90°), bij een richtantenne wijst het maximum naar de zender. Intern werkt de rotordraad met de
ruwe stand van de rotor; alleen naar het paneel toe (en bij draaien vanaf het paneel) telt de offset mee.
"""
import json
import math
import os
import re
import socket
import threading
import time

HF_GRENS = 30e6          # onder deze frequentie gedraagt een loop zich als 'kleine loop' (8-patroon)

STANDAARD = {"soort": "uit", "adres": "127.0.0.1", "poort": 12000, "offset": 0.0, "antenne": "loop",
             "aanslag": "noord"}
POORT_STANDAARD = {"pst": 12000, "rotctld": 4533, "gs232": 9600, "demo": 0, "uit": 0}
ADRES_STANDAARD = {"pst": "127.0.0.1", "rotctld": "127.0.0.1", "gs232": "COM3"}
SOORTEN = ("uit", "pst", "rotctld", "gs232", "demo")
BIN = 5            # graden per meetvakje bij het zoeken
STAP_ZOEK = 60     # zoeken in stappen van 60° (6 stappen = hele slag)


def hoek(a):
    return a % 360.0


def verschil(a, b):
    """Kortste hoekverschil a-b in graden (-180..180)."""
    return (a - b + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------- verbindingen
class DemoRotor:
    """Nagebootste rotor: 6°/s (zoals een G-400: ±1 minuut per slag), bereik 0–360 met aanslag op noord."""
    naam = "demo-rotor"

    def __init__(self, cfg):
        self.zuid = cfg.get("aanslag") == "zuid"           # aanslag op zuid: intern bereik 180..540
        self.az, self.doel, self.t = (360.0 if self.zuid else 180.0), None, time.time()

    def stap(self):
        nu = time.time(); dt, self.t = nu - self.t, nu
        if self.doel is not None:
            d = self.doel - self.az                        # bereik 0..360, dus niet "rond" de aanslag
            v = 6.0 * dt
            if abs(d) <= v:
                self.az, self.doel = self.doel, None
            else:
                self.az += v if d > 0 else -v

    def lees(self):
        self.stap()
        return hoek(self.az) if self.zuid else self.az

    def draai(self, az):
        self.stap()
        if self.zuid:
            az = hoek(az)
            self.doel = az + 360.0 if az < 180.0 else az
        else:
            self.doel = max(0.0, min(360.0, az))

    def stop(self):
        self.stap(); self.doel = None

    def sluit(self):
        pass


class PstUdp:
    """PstRotator via UDP: <PST><AZIMUTH>235</AZIMUTH></PST>; stand opvragen met <PST>AZ?</PST>,
    antwoord (bijv. "AZ:235.0") komt terug op poort+1."""
    naam = "PstRotator (UDP)"

    def __init__(self, cfg):
        self.doelad = (cfg["adres"], int(cfg["poort"]))
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.rx.bind(("0.0.0.0", int(cfg["poort"]) + 1))
        except OSError as e:
            raise RuntimeError(f"Poort {int(cfg['poort']) + 1} is bezet (antwoorden van PstRotator): {e}")
        self.rx.setblocking(False)
        self.az, self.t_antw, self.t_vraag = None, time.time(), 0.0

    def _stuur(self, tekst):
        self.tx.sendto(tekst.encode("ascii"), self.doelad)

    def lees(self):
        nu = time.time()
        while True:                                        # alle binnengekomen antwoorden lezen
            try:
                data = self.rx.recv(512).decode("ascii", "ignore")
            except (BlockingIOError, OSError):
                break
            m = re.search(r"AZ\s*[:=]?\s*(-?\d+(?:[.,]\d+)?)", data, re.I)
            if m:
                self.az, self.t_antw = float(m.group(1).replace(",", ".")), nu
        if nu - self.t_vraag > 0.4:
            self.t_vraag = nu
            self._stuur("<PST>AZ?</PST>")
        if nu - self.t_antw > 3.0:
            raise RuntimeError("Geen antwoord van PstRotator – draait hij, en staat Setup → UDP Control aan?")
        return self.az

    def draai(self, az):
        self._stuur(f"<PST><AZIMUTH>{az:.0f}</AZIMUTH></PST>")

    def stop(self):
        self._stuur("<PST><STOP>1</STOP></PST>")

    def sluit(self):
        for s in (self.tx, self.rx):
            try:
                s.close()
            except OSError:
                pass


class Rotctld:
    """Hamlib rotctld (TCP): 'p' = stand opvragen (az, el), 'P az el' = draaien, 'S' = stop."""
    naam = "Hamlib rotctld (TCP)"

    def __init__(self, cfg):
        try:
            self.s = socket.create_connection((cfg["adres"], int(cfg["poort"])), timeout=2.0)
        except OSError as e:
            raise RuntimeError(f"Geen verbinding met rotctld op {cfg['adres']}:{cfg['poort']} ({e})")
        self.s.settimeout(2.0)
        self.buf = b""
        self.el = 0.0

    def _vraag(self, tekst, regels):
        self.s.sendall(tekst.encode("ascii"))
        uit = []
        while len(uit) < regels:
            while b"\n" not in self.buf:
                d = self.s.recv(256)
                if not d:
                    raise RuntimeError("rotctld heeft de verbinding verbroken")
                self.buf += d
            r, self.buf = self.buf.split(b"\n", 1)
            uit.append(r.decode("ascii", "ignore").strip())
            if uit[-1].startswith("RPRT") and uit[-1] != "RPRT 0":
                raise RuntimeError(f"rotctld meldt fout ({uit[-1]})")
            if uit[-1].startswith("RPRT"):
                break
        return uit

    def lees(self):
        r = self._vraag("p\n", 2)
        self.el = float(r[1]) if len(r) > 1 and not r[1].startswith("RPRT") else 0.0
        return float(r[0])

    def draai(self, az):
        self._vraag(f"P {az:.1f} {self.el:.1f}\n", 1)

    def stop(self):
        self._vraag("S\n", 1)

    def sluit(self):
        try:
            self.s.close()
        except OSError:
            pass


class Gs232:
    """Yaesu GS-232A/B via een COM-poort (ook ERC, ARS-USB, K3NG). C = stand, Mnnn = draai, S = stop."""
    naam = "GS-232 (COM-poort)"

    def __init__(self, cfg):
        try:
            import serial
        except ImportError:
            raise RuntimeError("Onderdeel 'pyserial' ontbreekt – start installeer.bat één keer opnieuw")
        poort = str(cfg["adres"]).strip() or "COM3"
        if poort.lower().startswith("com"):
            poort = poort.upper()
        try:
            self.s = serial.Serial(poort, int(cfg["poort"] or 9600), timeout=0.4, write_timeout=1.0)
        except Exception as e:
            raise RuntimeError(f"{poort} kan niet geopend worden – juiste COM-poort, en geen ander rotorprogramma open? ({e})")
        self.naam = f"GS-232 op {poort}"
        time.sleep(0.3)                                # sommige Arduino's herstarten bij het openen
        self.s.reset_input_buffer()

    def _schrijf(self, tekst):
        self.s.write((tekst + "\r").encode("ascii"))

    def lees(self):
        """Stand opvragen. Een interface kan even traag of niet antwoorden (bijv. de ERC vlak na een
        draai-opdracht, of een late reactie op M/S die voor het antwoord op C binnenkomt): dan tot 3 keer
        opnieuw, en losse regels zonder stand overslaan."""
        for poging in range(3):
            self.s.reset_input_buffer()
            self._schrijf("C")
            eind, buf = time.time() + 1.2, ""
            while time.time() < eind:
                stuk = self.s.read_until(b"\r").decode("ascii", "ignore")
                if not stuk:
                    break
                buf += stuk
                m = re.search(r"(?:AZ\s*=\s*|\+)(\d{1,4}(?:\.\d+)?)", buf)
                if m:
                    return float(m.group(1))
                m = re.fullmatch(r"[\s\r\n]*(\d{1,3}(?:\.\d+)?)\s*\r?\n?", stuk)
                if m:
                    return float(m.group(1))
            time.sleep(0.2)
        raise RuntimeError("Geen (bruikbaar) antwoord van de rotorinterface – juiste COM-poort en baudrate?")

    def draai(self, az):
        self._schrijf(f"M{int(round(az)) % 360:03d}")

    def stop(self):
        self._schrijf("S")

    def sluit(self):
        try:
            self.s.close()
        except Exception:
            pass


def com_poorten():
    """Lijst met COM-poorten op deze pc (voor de keuzelijst), met omschrijving."""
    try:
        from serial.tools import list_ports
        return [{"poort": p.device, "naam": p.description} for p in sorted(list_ports.comports(), key=lambda p: p.device)]
    except Exception:
        return []


VERBINDINGEN = {"demo": DemoRotor, "pst": PstUdp, "rotctld": Rotctld, "gs232": Gs232}


# ---------------------------------------------------------------- besturing
class Rotor:
    def __init__(self, pad, meting):
        """pad = rotor.json; meting() geeft de laatste ontvangerstatus (dict met f, mode, sn, dbm) of None."""
        self.pad, self.meting = pad, meting
        self.cfg = dict(STANDAARD)
        try:
            with open(pad, encoding="utf-8") as fh:
                # ook de gemeten beste richtingen ("geleerd"): tot 1.16.20 vielen die bij het starten weg
                self.cfg.update({k: v for k, v in json.load(fh).items() if k in STANDAARD or k == "geleerd"})
            if not isinstance(self.cfg.get("geleerd", {}), dict):
                self.cfg.pop("geleerd", None)
        except (OSError, ValueError):
            pass
        self.lock = threading.Lock()
        self.vb = None                  # actieve verbinding
        self.az = None
        self.doel = None
        self.fout = ""
        self.zoek = None                # lopende zoekactie
        self.uitslag = None             # laatste zoekuitslag
        self._opdracht = []             # wachtrij (draai/stop/zoek) voor de rotordraad
        self._nieuw = True              # verbinding (opnieuw) openen
        self._t_fout = 0.0
        self._leesfout = 0              # leesfouten op rij (pas na een paar op rij: verbinding weg)
        threading.Thread(target=self._loop, daemon=True, name="rotor").start()

    # ----- vanuit het paneel
    def zet_cfg(self, soort, adres=None, poort=None):
        soort = soort if soort in SOORTEN else "uit"
        with self.lock:
            oud = self.cfg["soort"]
            self.cfg["soort"] = soort
            if adres is not None:
                self.cfg["adres"] = str(adres).strip() or ADRES_STANDAARD.get(soort, "127.0.0.1")
            if poort not in (None, ""):
                self.cfg["poort"] = int(poort)
            elif soort != oud:
                self.cfg["poort"] = POORT_STANDAARD[soort]
            self._nieuw = True
        self._bewaar()

    def _bewaar(self):
        try:
            with open(self.pad, "w", encoding="utf-8") as fh:
                json.dump(self.cfg, fh, indent=1)
        except OSError:
            pass

    def vergeet(self, sleutel):
        with self.lock:
            (self.cfg.get("geleerd") or {}).pop(str(sleutel), None)
        self._bewaar()

    def zet_aanslag(self, aanslag):
        with self.lock:
            self.cfg["aanslag"] = "zuid" if aanslag == "zuid" else "noord"
            if self.cfg["soort"] == "demo":
                self._nieuw = True                     # demo-rotor opnieuw, met de andere aanslag
        self._bewaar()

    def zet_offset(self, graden):
        with self.lock:
            self.cfg["offset"] = round(verschil(float(graden), 0.0), 1)
        self._bewaar()

    def opdracht(self, actie, **kw):
        with self.lock:
            self._opdracht.append((actie, kw))

    def status(self):
        with self.lock:
            z, off = self.zoek, float(self.cfg.get("offset") or 0.0)
            u = self.uitslag
            if u and u.get("beste") is not None:            # naar ware richting (met de noordcorrectie)
                n, k = len(u["verloop"]), int(round(off / BIN))
                u = dict(u, beste=hoek(u["beste"] + off), slechtste=hoek(u["slechtste"] + off),
                         verloop=[u["verloop"][(i - k) % n] for i in range(n)])
            return {
                "soort": self.cfg["soort"], "adres": self.cfg["adres"], "poort": self.cfg["poort"],
                "offset": off, "antenne": self.cfg.get("antenne", "loop"), "aanslag": self.cfg.get("aanslag", "noord"),
                "naam": getattr(self.vb, "naam", ""), "verbonden": self.vb is not None and self.az is not None,
                "az": None if self.az is None else round(hoek(self.az + off), 1),
                "doel": None if self.doel is None else round(hoek(self.doel + off)),
                "fout": self.fout,
                "zoek": None if not z else {"doel": round(hoek(z["doel"] + off)), "stap": z["stap"],
                                            "van": len(z["stappen"]), "punten": len(z["punten"]),
                                            "ijk": z.get("ijk") is not None},
                "uitslag": u,
                "geleerd": {k: {"az": round(hoek(v["az"] + off), 1), "sn": v.get("sn"), "loop": v.get("loop"), "t": v.get("t")}
                            for k, v in (self.cfg.get("geleerd") or {}).items()},
            }

    # ----- rotordraad
    def _loop(self):
        while True:
            try:
                self._ronde()
            except Exception as e:                         # verbinding mislukt of weggevallen
                with self.lock:
                    self.fout, self.az = str(e), None
                    if self.zoek:
                        self.zoek = None
                        self.uitslag = {"fout": "Zoeken afgebroken: " + str(e)}
                    if self.vb:
                        self.vb.sluit()
                    self.vb = None
                    self._nieuw = True
                time.sleep(2.0)
            time.sleep(0.25)

    def _ronde(self):
        with self.lock:
            nieuw, cfg = self._nieuw, dict(self.cfg)
            self._nieuw = False
            opdr, self._opdracht = self._opdracht, []
        if nieuw:
            if self.vb:
                self.vb.sluit()
            self.vb, self.az, self.doel, self.zoek, self.fout = None, None, None, None, ""
            if cfg["soort"] in VERBINDINGEN:
                self.vb = VERBINDINGEN[cfg["soort"]](cfg)
        if not self.vb:
            return
        try:
            az = self.vb.lees()
            self._leesfout = 0
        except RuntimeError:
            # één keer geen antwoord (interface even bezig) is geen ramp: vorige stand houden en het zoeken
            # gewoon laten doorlopen; pas na 4 keer op rij (± 15 s) geldt de verbinding als weggevallen
            self._leesfout += 1
            if self._leesfout >= 4:
                self._leesfout = 0
                raise
            az = None
        if az is not None:
            with self.lock:
                self.az, self.fout = az, ""
        for actie, kw in opdr:
            if actie == "draai":                           # ware richting → ruwe stand van de rotor
                self.zoek = None
                self._draai(float(kw["az"]) - float(cfg.get("offset") or 0.0))
            elif actie == "stop":
                self.zoek, self.doel = None, None
                self.vb.stop()
            elif actie == "zoek":
                self._zoek_start(kw.get("wat", "sn"), sleutel=kw.get("sleutel"))
            elif actie == "ijk":                           # noord ijken op een zender met bekende richting
                ant = "richt" if kw.get("antenne") == "richt" else "loop"
                f = (self.meting() or {}).get("f") or 0
                if ant == "loop" and not 0 < f < HF_GRENS:
                    # boven 30 MHz is de loop geen 'kleine loop' meer: geen voorspelbaar nulpunt → niet ijken
                    self.uitslag = {"fout": "Noord ijken met een loop kan alleen op middengolf/kortegolf (onder 30 MHz): "
                                            "stem af op een sterke MG- of KG-zender waarvan de richting bekend is."}
                else:
                    with self.lock:
                        self.cfg["antenne"] = ant
                    self._bewaar()
                    self._zoek_start("sn" if ant == "richt" else "dbm", ijk=float(kw["richting"]) % 360)
        if az is None:
            return
        if self.doel is not None and abs(verschil(az, self.doel)) <= 2.5:
            self.doel = None                               # aangekomen
        if self.zoek:
            self._zoek_ronde(az)

    def _draai(self, az):
        self.doel = hoek(az)
        self.vb.draai(self.doel)

    # ----- zoeken
    def _zoek_start(self, wat, ijk=None, sleutel=None):
        st = self.meting() or {}
        if self.az is None:
            return
        # loop onder 30 MHz: voor en achter gelijk → halve slag; daarboven (FM, VHF) is het patroon van een loop
        # van ± 1 m onvoorspelbaar (meerdere lobben, polarisatie, reflecties) → altijd een hele slag
        f = st.get("f") or 0
        loop = self.cfg.get("antenne", "loop") == "loop" and 0 < f < HF_GRENS
        aanslag = self.cfg.get("aanslag", "noord")
        stappen = zoekplan_loop(self.az, aanslag) if loop else zoekplan(self.az, aanslag)
        self.zoek = {"loop": loop, "aanslag": aanslag, "wat": "dbm" if wat == "dbm" else "sn", "stappen": stappen, "stap": 0, "punten": [],
                     "f": st.get("f"), "mode": st.get("mode"), "t_stap": time.time(), "az_vorig": self.az,
                     "t_beweeg": time.time(), "doel": round(stappen[0]), "extra": 0, "ijk": ijk,
                     "sleutel": sleutel if wat != "dbm" else None}
        self.uitslag = None
        self._draai(stappen[0])

    def _zoek_ronde(self, az):
        z = self.zoek
        st = self.meting() or {}
        if st.get("f") != z["f"] or st.get("mode") != z["mode"]:
            self.zoek = None
            self.uitslag = {"fout": "Zoeken afgebroken: er werd afgestemd of van mode gewisseld."}
            self.vb.stop()
            return
        waarde = st.get(z["wat"])
        if az is not None and waarde is not None:
            z["punten"].append((hoek(az), float(waarde)))
            if z.get("loop"):                              # loop: voor en achter gelijk → halve slag is genoeg
                z["punten"].append((hoek(az + 180.0), float(waarde)))
        nu = time.time()
        if abs(az - z["az_vorig"]) > 0.5:
            z["az_vorig"], z["t_beweeg"] = az, nu
        if len(z["punten"]) > 20 and not gaten(z["punten"]) and alles_gemeten(z["punten"]):
            self._zoek_klaar()                             # hele rondte gemeten: niet verder draaien
            return
        aangekomen = abs(verschil(az, z["stappen"][z["stap"]])) <= 2.5
        vast = nu - z["t_beweeg"] > 6.0 and nu - z["t_stap"] > 6.0        # staat stil (aanslag?) → volgende stap
        if aangekomen or vast or nu - z["t_stap"] > 150:
            z["stap"] += 1
            if z["stap"] >= len(z["stappen"]) and z["extra"] < 2:
                # stukken die nog niet gemeten zijn (bijv. achter de aanslag van de rotor): daar nog even heen
                gat = gaten(z["punten"])
                if gat:
                    z["extra"] += 1
                    z["stappen"] += gat
            if z["stap"] >= len(z["stappen"]):
                self._zoek_klaar()
            else:
                z["t_stap"] = z["t_beweeg"] = nu
                z["doel"] = round(z["stappen"][z["stap"]])
                self._draai(z["stappen"][z["stap"]])

    def _zoek_klaar(self):
        z, self.zoek = self.zoek, None
        u = uitslag(z["punten"], z["wat"])
        u["loop"] = bool(z.get("loop"))                    # halve slag, voor/achter gelijk (alleen loop onder 30 MHz)
        if z.get("ijk") is not None and u.get("beste") is not None:
            oud = float(self.cfg.get("offset") or 0.0)
            nieuw = ijk_offset(z["ijk"], u["beste"], self.cfg.get("antenne", "loop"), oud)
            u["ijk"] = {"richting": round(z["ijk"]), "oud": round(oud, 1), "nieuw": nieuw,
                        "verschil": round(verschil(nieuw, oud), 1), "antenne": self.cfg.get("antenne", "loop")}
            with self.lock:
                self.cfg["offset"] = nieuw
            self._bewaar()
        if (z.get("sleutel") and u.get("beste") is not None and z.get("ijk") is None
                and (u.get("beste_w") or 0) - (u.get("slechtste_w") or 0) >= 3.0):   # alleen een duidelijk verschil
            # beste richting onthouden voor deze zender: DRAAI NAAR ZENDER gebruikt hem voortaan (ruwe stand,
            # dus een latere noordcorrectie verandert de fysieke richting niet)
            with self.lock:
                g = self.cfg.setdefault("geleerd", {})
                g[str(z["sleutel"])[:80]] = {"az": round(u["beste"], 1), "sn": u.get("beste_w"),
                                            "loop": bool(z.get("loop")), "t": time.strftime("%Y-%m-%d %H:%M")}
                if len(g) > 300:                           # oudste weg
                    for k in sorted(g, key=lambda k: g[k].get("t", ""))[:len(g) - 300]:
                        del g[k]
            self._bewaar()
            u["geleerd"] = True
        self.uitslag = u
        if u.get("beste") is not None:
            doel = u["beste"]
            if z.get("loop") and self.az is not None:      # loop: van de twee gelijke standen de dichtstbijzijnde
                doel = min((doel, hoek(doel + 180.0)), key=lambda d: afstand_langs(self.az, d, z.get("aanslag", "noord")))
            self._draai(doel)                              # ruwe stand: blijft dezelfde fysieke richting


def ijk_offset(richting, gevonden_ruw, antenne, oud):
    """Noordcorrectie uit een zoekuitslag. Richtantenne: maximum (ruw) moet op de zenderrichting liggen.
    Loop: het nulpunt (ruw) ligt dwars op de zender, dus op richting+90 of richting-90; de loop is voor en
    achter gelijk, dus kiezen we de mogelijkheid die het dichtst bij de oude correctie ligt."""
    if antenne == "richt":
        kandidaten = [richting]
    else:
        kandidaten = [richting + 90, richting - 90]
    opties = [verschil(k - gevonden_ruw, 0.0) for k in kandidaten]
    beste = min(opties, key=lambda o: abs(verschil(o, oud)))
    return round(beste, 1)


def zoekplan(az, aanslag="noord"):
    """Route voor één rondje meten met zo weinig mogelijk draaien: eerst naar het dichtstbijzijnde uiteinde,
    dan in één keer naar het andere uiteinde. Het meten stopt zodra alle richtingen gemeten zijn. Stappen
    van max. 90°, zodat de rotor(interface) steeds de bedoelde kant op draait.
    aanslag "noord" (0/360, de meeste rotors) of "zuid" (bijv. Yaesu G-400 met aanslag op 180°): bij zuid
    wordt hetzelfde plan 180° gedraaid, met de uiteinden 5° van de aanslag af (175° en 185°), zodat een
    interface met een overlap van een paar graden rond de aanslag (ERC: 178..540) ze niet kan verwarren."""
    if aanslag == "zuid":
        return [hoek(x + 180.0) for x in _plan(hoek(az - 180.0), 5.0, 355.0)]
    return _plan(hoek(az), 2.0, 358.0)


def _rand(aanslag):
    """(draaiing, laagste, hoogste) van het bereik in een assenstelsel met de aanslag op 0/360."""
    return (180.0, 5.0, 355.0) if aanslag == "zuid" else (0.0, 2.0, 358.0)


def afstand_langs(van, naar, aanslag="noord"):
    """Hoeveel graden de rotor moet draaien van 'van' naar 'naar' zonder over de aanslag te gaan."""
    rot, _lo, _hi = _rand(aanslag)
    return abs(hoek(naar - rot) - hoek(van - rot))


def zoekplan_loop(az, aanslag="noord", boog=200.0):
    """Loop: voor en achter gelijk, dus een halve slag (180° + marge) meten is genoeg. Vanaf de huidige stand
    de kant op waar ruimte is tot de aanslag; is er aan geen van beide kanten genoeg ruimte, dan eerst naar
    het verste uiteinde en zo nodig terug (het meten stopt zodra alle standen gemeten zijn)."""
    rot, lo, hi = _rand(aanslag)
    q = hoek(az - rot)
    if hi - q >= boog:
        doelen = [q + boog]
    elif q - lo >= boog:
        doelen = [q - boog]
    elif hi - q >= q - lo:
        doelen = [hi, lo]
    else:
        doelen = [lo, hi]
    route, nu = [], q
    for d in doelen:                                    # stappen van max. 90°: de rotor gaat de bedoelde kant op
        n = max(1, int(math.ceil(abs(d - nu) / 90.0)))
        route += [nu + (d - nu) * k / n for k in range(1, n + 1)]
        nu = d
    return [round(hoek(x + rot), 1) for x in route]


def _plan(az, laag, hoog):
    if az < 180:
        heen = [az - d for d in range(90, int(az), 90)] + [laag]
        terug = [90.0, 180.0, 270.0, hoog]
    else:
        heen = [az + d for d in range(90, int(hoog - az), 90)] + [hoog]
        terug = [270.0, 180.0, 90.0, laag]
    return [hoek(x) for x in heen + terug]


def alles_gemeten(punten):
    n = 360 // BIN
    gemeten = set(int(hoek(a) // BIN) % n for a, _w in punten)
    return len(gemeten) >= n


def gaten(punten):
    """Richtingen waar nog niet gemeten is: per aaneengesloten ongemeten stuk het begin en het eind."""
    n = 360 // BIN
    gemeten = [False] * n
    for a, _w in punten:
        gemeten[int(hoek(a) // BIN) % n] = True
    if all(gemeten) or not any(gemeten):
        return []
    uit, i0 = [], gemeten.index(True)
    stuk = []
    for k in range(1, n + 1):
        i = (i0 + k) % n
        if not gemeten[i]:
            stuk.append(i)
        elif stuk:
            if len(stuk) >= 2:
                uit += [stuk[0] * BIN + BIN / 2, stuk[-1] * BIN + BIN / 2]
            stuk = []
    return uit


def uitslag(punten, wat="sn"):
    """Meetpunten (richting, waarde) → per 5° gemiddeld en licht gladgestreken; beste richting =
    hoogste S/N (wat="sn") of laagste signaal (wat="dbm", nulpunt van een stoorzender)."""
    n = 360 // BIN
    som, aantal = [0.0] * n, [0] * n
    for a, w in punten:
        i = int(hoek(a) // BIN) % n
        som[i] += w; aantal[i] += 1
    gem = [som[i] / aantal[i] if aantal[i] else None for i in range(n)]
    if sum(1 for g in gem if g is not None) < 6:
        return {"fout": "Te weinig metingen – draaide de rotor wel?"}
    glad = []
    for i in range(n):                                  # gladstrijken over ±1 vakje (ruis eruit)
        buren = [gem[(i + d) % n] for d in (-1, 0, 1) if gem[(i + d) % n] is not None]
        glad.append(sum(buren) / len(buren) if gem[i] is not None and buren else None)
    geldig = [(i, g) for i, g in enumerate(glad) if g is not None]
    if wat == "dbm":
        bi, bw = min(geldig, key=lambda x: x[1]); si, sw = max(geldig, key=lambda x: x[1])
    else:
        bi, bw = max(geldig, key=lambda x: x[1]); si, sw = min(geldig, key=lambda x: x[1])
    def fijn(i):                                        # parabool door 3 vakjes: tussen de vakjes in schatten
        a, b, c = glad[(i - 1) % n], glad[i], glad[(i + 1) % n]
        if a is None or c is None or (a - 2 * b + c) == 0:
            return i * BIN + BIN / 2
        d = max(-0.5, min(0.5, 0.5 * (a - c) / (a - 2 * b + c)))
        return hoek(i * BIN + BIN / 2 + d * BIN)
    return {"wat": wat, "beste": round(fijn(bi), 1), "beste_w": round(bw, 1),
            "slechtste": si * BIN + BIN / 2, "slechtste_w": round(sw, 1),
            "verloop": [None if g is None else round(g, 1) for g in glad]}
