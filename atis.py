"""ATIS- en DSC-decoder voor de marifoon (smalle FM, 156-162 MHz).

ATIS (binnenvaart, verplicht op Rijn en Nederlandse vaarwegen): na het loslaten van de zendknop
stuurt de marifoon een kort digitaal stootje met de identificatie van het schip. Het is hetzelfde
signaal als DSC (Digital Selective Calling, ITU-R M.493, VHF):
  - in het geluid twee tonen: 2100 Hz = B = 0, 1300 Hz = Y = 1; 1200 bit/s;
  - tekens van 10 bits: 7 informatiebits (laagste eerst) + 3 controlebits (aantal nullen,
    hoogste eerst);
  - puntpatroon (20 bits), dan het fasepatroon: op de DX-plaatsen 6x 125, op de RX-plaatsen
    111, 110 ... 104;
  - elk teken gaat twee keer: DX en vier tekens later nog eens als RX (tijdspreiding);
  - formaat (2x), gegevens, einde (117/122/127, 3x in DX), foutcontrole-teken (XOR van de tekens).
ATIS: formaat 121, daarna de 10-cijferige code (9 + landcode (MID) + 6 cijfers) in 5 tekens.

De decoder werkt op het FM-signaal vóór de de-emfase (afwijking in Hz, 48 kHz):
mengen met 1700 Hz -> laagdoorlaat -> 9600 Hz (8 monsters per bit) -> frequentie van de toon.
Per 0,25 s zoekt hij in de laatste 2 s naar het fasepatroon (alle 8 bitfasen, beide polariteiten)
en leest dan het bericht. Alleen tekens met kloppende controlebits tellen, en het hele bericht
moet het foutcontrole-teken kloppen (of alle tekens moeten twee keer gelijk zijn ontvangen):
liever niets dan een verkeerde code.
"""
import os
import time

import numpy as np
from scipy.signal import butter, lfilter

import paden

FA = 48_000
D = 5                       # 48 kHz -> 9600 Hz
FB = FA // D
SPB = 8                     # monsters per bit (9600 / 1200)
MIDDEN = 1700.0             # midden tussen 1300 en 2100 Hz
VERWERK = FB // 4           # elke 0,25 s zoeken
BUF_MAX = 2 * FB            # laatste 2 s bewaren
DX_FASE = 125
RX_FASE = (111, 110, 109, 108, 107, 106, 105, 104)
EOS = (117, 122, 127)
LOGMAP = os.path.join(paden.BASIS, "atislog")

FORMATEN = {121: "ATIS", 112: "NOOD", 116: "ALLE SCHEPEN", 120: "INDIVIDUEEL", 123: "INDIVIDUEEL",
            114: "GROEP", 102: "GEBIED"}
CATEGORIE = {100: "routine", 108: "veiligheid", 110: "spoed", 112: "nood"}
AARD_NOOD = {100: "brand/explosie", 101: "water maken", 102: "aanvaring", 103: "aan de grond",
             104: "slagzij/omslaan", 105: "zinken", 106: "stuurloos", 107: "onbekend",
             108: "schip verlaten", 109: "piraterij", 110: "man over boord", 112: "EPIRB"}
TELECOMMANDO = {100: "spraak (FM)", 101: "spraak (AM)", 103: "polling", 104: "niet beschikbaar",
                105: "einde oproep", 106: "data", 109: "J3E-telefonie", 110: "bevestiging nood",
                112: "doorgifte nood", 113: "F1B/J2B-telex", 115: "J2B-telex", 118: "test",
                121: "positie", 126: "geen informatie"}
CAT_EN = {"routine": "routine", "veiligheid": "safety", "spoed": "urgency", "nood": "distress"}

# landcodes (MID, ITU): korte landcode zoals op kentekens
_MID = {
    "NL": (244, 245, 246), "D": (211, 218), "B": (205,), "F": (226, 227, 228), "L": (253,), "CH": (269,),
    "A": (203,), "CZ": (270,), "SK": (267,), "H": (243,), "PL": (261,), "RO": (264,), "BG": (207,),
    "HR": (238,), "SRB": (279,), "SLO": (278,), "UA": (272,), "MD": (214,), "GB": (232, 233, 234, 235),
    "IRL": (250,), "DK": (219, 220), "S": (265, 266), "N": (257, 258, 259), "FIN": (230,), "IS": (251,),
    "FO": (231,), "E": (224, 225), "P": (263,), "I": (247,), "GR": (237, 239, 240, 241), "M": (215, 229, 248, 249, 256),
    "CY": (209, 210, 212), "MC": (254,), "FL": (252,), "AND": (202,), "SM": (268,), "V": (208,),
    "LV": (275,), "LT": (277,), "EST": (276,), "RUS": (273,), "BY": (206,), "TR": (271,), "MNE": (262,),
    "MK": (274,), "AL": (201,), "BIH": (478,), "GE": (213,), "ARM": (216,), "GBZ": (236,), "MA": (242,),
    "AZO": (204,), "MAD": (255,), "USA": (303, 338, 366, 367, 368, 369), "CDN": (316,),
    "PA": (351, 352, 353, 354, 355, 356, 357, 370, 371, 372, 373, 374), "LR": (636, 637),
    "MH": (538,), "BS": (308, 309, 311), "SGP": (563, 564, 565, 566), "HK": (477,), "CN": (412, 413, 414),
    "J": (431, 432), "ATG": (304, 305), "BB": (314,), "KN": (341,), "VC": (375, 376, 377),
}
LAND = {m: k for k, ms in _MID.items() for m in ms}


def land(mid):
    try:
        return LAND.get(int(mid), "")
    except (TypeError, ValueError):
        return ""


# marifoonkanalen (ITU, appendix 18): schip zendt op 156,025-157,425 MHz; bij de duplexkanalen zendt
# de wal 4,6 MHz hoger. Volgorde op frequentie: 60, 1, 61, 2 ... (de nummers zitten om en om).
DUPLEX = {1, 2, 3, 4, 5, 7, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
          60, 61, 62, 63, 64, 65, 66, 78, 79, 80, 81, 82, 83, 84, 85, 86}


def _marifoon_lijst():
    lijst = []
    for n in list(range(1, 29)) + list(range(60, 89)):
        f = 156_000_000 + 50_000 * n if n <= 28 else 156_025_000 + 50_000 * (n - 60)
        lijst.append((f, str(n)))
        if n in DUPLEX:
            lijst.append((f + 4_600_000, f"{n} WAL"))
    lijst += [(161_975_000, "AIS 1"), (162_025_000, "AIS 2")]
    return sorted(lijst)


MARIFOON = _marifoon_lijst()                     # [(frequentie, naam)], op frequentie
PMR446 = [(446_006_250 + 12_500 * (n - 1), str(n)) for n in range(1, 17)]   # portofoons (analoog), 16 kanalen
LPD433 = [(433_075_000 + 25_000 * (n - 1), str(n)) for n in range(1, 70)]    # LPD-portofoons, 69 kanalen (1.16.18)


def kanaal_naam(f_hz, lijst=MARIFOON, tol=2000):
    for fk, naam in lijst:
        if abs(f_hz - fk) <= tol:
            return naam
    return ""


def kanaal(f_hz):
    """Marifoonkanaal bij een frequentie (scheepszijde, of '.. WAL' aan de walzijde), of ''."""
    return kanaal_naam(f_hz)


# ---------------------------------------------------------------- 10-bit code
def _codewoord(sym):
    """Teken (0-127) -> 10 bits in zendvolgorde."""
    info = [(sym >> i) & 1 for i in range(7)]
    nul = 7 - sum(info)
    return info + [(nul >> 2) & 1, (nul >> 1) & 1, nul & 1]


TABEL = np.full(1024, -1, np.int16)            # 10 bits (eerste bit = laagste) -> teken, -1 = ongeldig
for _s in range(128):
    TABEL[sum(b << i for i, b in enumerate(_codewoord(_s)))] = _s
FASE_VERWACHT = np.array([DX_FASE if j % 2 == 0 else RX_FASE[j // 2] for j in range(16)], np.int16)


def maak_bits(msg):
    """Volledige uitzending als bits (puntpatroon, fase, DX/RX-tekens). msg = tekens incl. EOS en ECC."""
    dx = [DX_FASE] * 6 + list(msg) + [msg[-2], msg[-2]]
    rx = list(RX_FASE) + list(msg)
    bits = [1, 0] * 10
    for i in range(len(rx)):
        bits += _codewoord(dx[i]) + _codewoord(rx[i])
    return bits


def ecc(tekens):
    v = 0
    for s in tekens:
        v ^= s
    return v & 0x7F


def atis_bericht(code):
    """ATIS-tekens voor een 10-cijferige code (voor de demozender en de test)."""
    d = [int(code[i:i + 2]) for i in range(0, 10, 2)]
    m = [121, 121] + d + [127]
    return m + [ecc(m[1:])]


def _cijfers(tekens):
    return "".join(f"{s:02d}" for s in tekens)


def _mmsi(tekens):
    return _cijfers(tekens)[:9]


def mmsi_land(mmsi):
    if mmsi.startswith("00"):
        return land(mmsi[2:5])
    if mmsi.startswith("0"):
        return land(mmsi[1:4])
    return land(mmsi[:3])


# ---------------------------------------------------------------- decoder
class AtisDecoder:
    FB, SPB, VERWERK, BUF_MAX, OUD = FB, SPB, VERWERK, BUF_MAX, 1.2   # VHF: 1200 bit/s (zie DscHfDecoder)

    def __init__(self):
        self.lp_b, self.lp_a = butter(3, 1100, fs=FA)
        self.berichten = []          # laatste 50 ontvangen (nieuwste achteraan)
        self.aantal = 0
        self.freq = 0
        self.taal_en = False
        self.reset()

    def reset(self):
        self.fase = 0.0
        self.zi = np.zeros(3, np.complex128)
        self.dec_fase = 0
        self.vorige = np.complex128(0)
        self.v = np.zeros(0, np.float32)
        self.v0 = 0                  # absoluut nummer (9600 Hz) van self.v[0]
        self.nieuw = 0
        self.klaar_tot = 0           # alles hiervoor is al gelezen
        self.laatst_signaal = 0.0

    def wis(self):
        self.berichten = []
        self.aantal = 0

    # ---------------------------------------------------- signaal -> toonfrequentie
    def voed(self, hz):
        n = np.arange(len(hz))
        w = 2 * np.pi * MIDDEN / FA
        z = np.asarray(hz, np.float64) * np.exp(-1j * (self.fase + w * n))
        self.fase = float((self.fase + w * len(hz)) % (2 * np.pi))
        z, self.zi = lfilter(self.lp_b, self.lp_a, z, zi=self.zi)
        z = z[self.dec_fase::D]
        self.dec_fase = (self.dec_fase - len(hz)) % D
        if not len(z):
            return
        zz = np.concatenate(([self.vorige], z))
        self.vorige = z[-1]
        f = np.angle(zz[1:] * np.conj(zz[:-1])) * self.FB / (2 * np.pi)
        v = (-(f / 400.0)).astype(np.float32)           # + = 1300 Hz = Y = 1
        self.v = np.concatenate((self.v, v))
        self.nieuw += len(v)
        if len(self.v) > self.BUF_MAX:
            weg = len(self.v) - self.BUF_MAX
            self.v = self.v[weg:]
            self.v0 += weg
        if self.nieuw >= self.VERWERK:
            self.nieuw = 0
            try:
                self._zoek()
            except Exception as e:  # noqa: BLE001 - een fout in de decoder mag de ontvanger niet stoppen
                print("ATIS-decoder:", e)

    # ---------------------------------------------------- fasepatroon zoeken
    def _symbolen(self, p, inv):
        nbit = (len(self.v) - p) // self.SPB
        if nbit < 200:
            return None, None
        blok = self.v[p:p + nbit * self.SPB].reshape(nbit, self.SPB)
        zacht = blok[:, 1:self.SPB - 1].sum(axis=1)
        bits = (zacht > 0).astype(np.int32)
        if inv:
            bits ^= 1
        ramen = np.lib.stride_tricks.sliding_window_view(bits, 10)
        w = ramen @ (1 << np.arange(10))
        return TABEL[w], np.abs(zacht)

    def _zoek(self):
        kandidaten = []
        for inv in (False, True):
            for p in range(self.SPB):
                sym, zacht = self._symbolen(p, inv)
                if sym is None:
                    continue
                L = len(sym) - 10 * 16
                if L <= 0:
                    continue
                score = np.zeros(L, np.int16)
                rx = np.zeros(L, np.int16)
                for j in range(16):
                    hit = sym[10 * j:10 * j + L] == FASE_VERWACHT[j]
                    score += hit
                    if j % 2:
                        rx += hit
                for k in np.nonzero((score >= 3) & (rx >= 1))[0]:
                    start = self.v0 + p + self.SPB * int(k)
                    if start < self.klaar_tot:
                        continue
                    marge = float(zacht[k:k + 160].mean())
                    kandidaten.append((int(score[k]), marge, start, p, inv, int(k), sym))
        if not kandidaten:
            return
        kandidaten.sort(key=lambda c: (-c[0], -c[1]))
        oud = self.v0 + len(self.v) - int(self.OUD * self.FB)   # fasepatronen die al zo lang binnen zijn, worden niet meer beter
        mislukt = []
        for score, marge, start, p, inv, k, sym in kandidaten:
            if start < self.klaar_tot:
                continue                          # (zelfde stootje, al gelezen met een andere bitfase)
            uitslag = self._lees(sym, k)
            if uitslag == "wacht":
                continue                          # bericht nog niet helemaal binnen: volgende keer
            if uitslag:
                self.klaar_tot = start + self.SPB * 10 * uitslag[1]
                self._nieuw_bericht(uitslag[0])
            elif start < oud:
                mislukt.append(start)
        for start in mislukt:
            self.klaar_tot = max(self.klaar_tot, start + self.SPB * 10 * 16)

    # ---------------------------------------------------- bericht lezen
    def _lees(self, sym, k):
        """Leest de tekens na het fasepatroon vanaf bit k. Geeft (bericht, lengte in tekens),
        None (onleesbaar) of 'wacht' (nog niet alles binnen)."""
        tekens, dubbel = [], True
        eos = None
        for m in range(32):
            jd, jr = 12 + 2 * m, 17 + 2 * m
            if k + 10 * jr + 10 > len(sym):
                return "wacht"
            a, b = int(sym[k + 10 * jd]), int(sym[k + 10 * jr])
            if a >= 0 and b >= 0 and a != b:
                return None                       # twee verschillende geldige tekens: niet te vertrouwen
            s = a if a >= 0 else b
            if s < 0:
                return None
            if a < 0 or b < 0:
                dubbel = False
            tekens.append(s)
            if eos is None and m >= 2 and s in EOS:
                eos = m
            elif eos is not None:
                break                             # dit is het foutcontrole-teken
        else:
            return None
        if eos is None:
            return None
        e = tekens[eos + 1]
        ecc_ok = e in (ecc(tekens[1:eos + 1]), ecc(tekens[:eos + 1]))
        if not (ecc_ok or dubbel):
            return None
        b = self._ontleed(tekens[:eos + 1])
        if b is None:
            return None
        b["ecc"] = ecc_ok
        return b, 17 + 2 * (eos + 1) + 1

    def _ontleed(self, t):
        fs = t[0]
        if t[1] != fs or fs not in FORMATEN:
            return None
        if fs == 121:
            if len(t) != 8 or any(s > 99 for s in t[2:7]):
                return None
            code = _cijfers(t[2:7])
            if code[0] != "9":
                return None
            return {"soort": "ATIS", "code": code, "land": land(code[1:4]), "tekst": ""}
        # DSC
        def mm(a):
            if len(t) < a + 5 or any(s > 99 for s in t[a:a + 5]):
                return None
            return _mmsi(t[a:a + 5])
        if fs == 112:                             # noodoproep: zelf-identificatie, aard
            van = mm(2)
            if van is None:
                return None
            aard = AARD_NOOD.get(t[7], "") if len(t) > 7 else ""
            return {"soort": "DSC", "code": van, "land": mmsi_land(van), "aan": "",
                    "tekst": "NOOD" + (" · " + aard if aard else ""), "cat": "nood"}
        if fs == 116:
            cat, van = (t[2] if len(t) > 2 else None), mm(3)
            tc = t[8] if len(t) > 8 else None
            aan = ""
        else:
            aan, cat, van = mm(2), (t[7] if len(t) > 7 else None), mm(8)
            tc = t[13] if len(t) > 13 else None
            if aan is None:
                return None
        if van is None or cat not in CATEGORIE:
            return None
        delen = [FORMATEN[fs], CATEGORIE[cat]]
        if tc in TELECOMMANDO:
            delen.append(TELECOMMANDO[tc])
        return {"soort": "DSC", "code": van, "land": mmsi_land(van), "aan": aan,
                "tekst": " · ".join(delen), "cat": CATEGORIE[cat]}

    # ---------------------------------------------------- uitvoer
    def _nieuw_bericht(self, b):
        nu = time.time()
        b["tijd"] = time.strftime("%H:%M:%S", time.localtime(nu))
        b["t"] = nu
        b["freq"] = self.freq
        b["kanaal"] = kanaal(self.freq)
        vorig = self.berichten[-1] if self.berichten else None
        if vorig and vorig["code"] == b["code"] and vorig["soort"] == b["soort"] and nu - vorig["t"] < 2.0:
            return                                # hetzelfde stootje twee keer gevonden
        self.berichten = (self.berichten + [b])[-50:]
        self.aantal += 1
        print(f"{b['soort']}: {b['code']}" + (f" ({b['land']})" if b["land"] else "") +
              (f" {b['tekst']}" if b["tekst"] else "") + (f" · kanaal {b['kanaal']}" if b["kanaal"] else "") +
              ("" if b["ecc"] else " · (zonder ECC, wel 2x gelijk)"))
        self._log(b, nu)

    def _log(self, b, nu):
        try:
            os.makedirs(LOGMAP, exist_ok=True)
            pad = os.path.join(LOGMAP, "atis_" + time.strftime("%Y-%m-%d", time.localtime(nu)) + ".csv")
            nieuw = not os.path.exists(pad)
            regel = ";".join([time.strftime("%Y-%m-%d", time.localtime(nu)), b["tijd"],
                              f"{b['freq'] / 1e6:.3f}".replace(".", ","), b["kanaal"], b["soort"], b["code"],
                              b["land"], b.get("aan", ""), b["tekst"], "ja" if b["ecc"] else "nee"])
            with open(pad, "a", encoding="utf-8-sig" if nieuw else "utf-8") as fh:
                if nieuw:
                    fh.write("datum;tijd;freq_mhz;kanaal;soort;code;land;aan;bericht;ecc\n")
                fh.write(regel + "\n")
        except OSError:
            pass

    def info(self):
        nu = time.time()
        return {"berichten": [dict({k: v for k, v in b.items() if k != "t"}, geleden=round(nu - b["t"]))
                              for b in self.berichten[-12:]],
                "aantal": self.aantal}
