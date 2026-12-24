"""NAVTEX en DSC op middengolf/kortegolf (scheepvaart).

Beide zijn FSK met 100 bit/s en ± 85 Hz rond de opgegeven frequentie (shift 170 Hz). De decoders
werken op het brede signaal van de ontvanger (48 kHz complex), met een eigen smal filter: de MODE- en
FILTER-knop doen er dus niet toe, als je maar precies op de frequentie staat (518 kHz, 2187,5 kHz …).

NAVTEX (ITU-R M.540, SITOR-B / FEC): tekens van 7 bits uit de CCIR 476-code (altijd 4 enen en 3 nullen,
hoogste bit eerst), elk teken twee keer (DX en, een paar tekens later, RX). Berichten beginnen met
"ZCZC B1B2B3B4" (B1 = station, B2 = soort bericht, B3B4 = nummer) en eindigen met "NNNN".
DSC op MG/KG (ITU-R M.493): dezelfde code als DSC op de marifoon, maar 100 bit/s FSK; de decoder uit
atis.py doet het werk, met een eigen ingang.
"""
import os
import time

import numpy as np
from scipy.signal import firwin, lfilter

import atis
import paden

FA = 48_000
FD = 800                         # na het smalle filter: 800 Hz = 8 monsters per bit (100 bit/s)
D = FA // FD
SPB = 8
SHIFT_HALF = 85.0
LOGMAP = os.path.join(paden.BASIS, "navtexlog")

NAVTEX_F = (490_000, 518_000, 4_209_500)
DSC_HF_F = (2_187_500, 4_207_500, 6_312_000, 8_414_500, 12_577_000, 16_804_500)
TOL = 300                        # zoveel Hz naast de frequentie gaat het lezen nog aan

# CCIR 476 (ITU-R M.476): code (hoogste bit eerst) -> (letter, cijfer)
ALPHA, BETA, REP, LTRS, FIGS, BLK = 0x0F, 0x33, 0x66, 0x5A, 0x36, 0x6A
_TABEL = {
    0x17: ("J", "'"), 0x1B: ("F", "!"), 0x1D: ("C", ":"), 0x1E: ("K", "("),
    0x27: ("W", "2"), 0x2B: ("Y", "6"), 0x2D: ("P", "0"), 0x2E: ("Q", "1"),
    0x35: ("G", "&"), 0x39: ("M", "."), 0x3A: ("X", "/"), 0x3C: ("V", "="),
    0x47: ("A", "-"), 0x4B: ("S", "'"), 0x4D: ("I", "8"), 0x4E: ("U", "7"),
    0x53: ("D", "$"), 0x55: ("R", "4"), 0x56: ("E", "3"), 0x59: ("N", ","),
    0x5C: (" ", " "), 0x63: ("Z", "+"), 0x65: ("L", ")"), 0x69: ("H", "#"),
    0x6C: ("\n", "\n"), 0x71: ("O", "9"), 0x72: ("B", "?"), 0x74: ("T", "5"), 0x78: ("", ""),
}
GELDIG = np.zeros(128, bool)
for _c in list(_TABEL) + [ALPHA, BETA, REP, LTRS, FIGS, BLK]:
    GELDIG[_c] = True
_LETTER_CODE = {v[0]: k for k, v in _TABEL.items() if v[0] not in ("", "\n")}
_CIJFER_CODE = {v[1]: k for k, v in _TABEL.items() if v[1] not in ("", "\n", " ")}

SOORT = {"A": "navigatiewaarschuwing", "B": "stormwaarschuwing", "C": "ijsbericht", "D": "zoek en redding / piraterij",
         "E": "weerbericht", "F": "loodsdienst", "G": "AIS", "H": "LORAN", "J": "satellietnavigatie",
         "K": "andere navigatiehulp", "L": "navigatiewaarschuwing (aanvulling)", "Z": "geen berichten"}


# BAND SCHEEPVAART: met STAP KANAAL langs deze frequenties; de mode gaat vanzelf mee
# (CW voor NAVTEX/DSC: dan hoor je de twee tonen; USB voor de nood- en oproepkanalen voor spraak)
SCHEEPVAART = [
    (490_000, "NAVTEX 490", "CW"), (518_000, "NAVTEX 518", "CW"),
    (2_182_000, "SPRAAK 2182", "USB"), (2_187_500, "DSC 2187,5", "CW"),
    (4_125_000, "SPRAAK 4125", "USB"), (4_207_500, "DSC 4207,5", "CW"), (4_209_500, "NAVTEX 4209,5", "CW"),
    (6_215_000, "SPRAAK 6215", "USB"), (6_312_000, "DSC 6312", "CW"),
    (8_291_000, "SPRAAK 8291", "USB"), (8_414_500, "DSC 8414,5", "CW"),
    (12_290_000, "SPRAAK 12290", "USB"), (12_577_000, "DSC 12577", "CW"),
    (16_420_000, "SPRAAK 16420", "USB"), (16_804_500, "DSC 16804,5", "CW"),
]
STAP_KANAAL = 5000               # STAP 5 kHz = KANAAL in deze band


def kanaal(f, tol=1000):
    """(naam, mode) van het scheepvaartkanaal bij f, of None."""
    for fk, naam, mode in SCHEEPVAART:
        if abs(f - fk) <= tol:
            return naam, mode
    return None


def is_navtex(f):
    return any(abs(f - x) <= TOL for x in NAVTEX_F)


def is_dsc_hf(f):
    return any(abs(f - x) <= TOL for x in DSC_HF_F)


class FskIngang:
    """48 kHz complex -> toonfrequentie (Hz t.o.v. de afgestemde frequentie) op 800 Hz."""

    def __init__(self, smal=True):
        self.smal = smal                              # False: geen tweede, smal filter (DSC: korte uitzending)
        self.h = firwin(481, 330, fs=FA).astype(np.float32)     # ± 85 Hz + tot ± 200 Hz verstemd
        self.hist = np.zeros(len(self.h) - 1, np.complex64)
        self.fase = 0
        self.vorige = np.complex64(0)
        self.nco = 0.0
        self.y = np.zeros(0, np.complex64)            # laatste 4 s (voor het zoeken van de tonen)
        self.af = 0.0                                 # zoveel Hz naast: daarheen schuiven vóór het smalle filter
        self.af_fase = 0.0
        self.h2 = firwin(41, 150, fs=FD)              # smal filter (± 150 Hz) rond het midden van de tonen
        self.zi = np.zeros(len(self.h2) - 1, complex)

    def naast(self):
        """Hoeveel Hz het FSK-signaal naast de afgestemde frequentie ligt: het midden van de twee tonen
        (170 Hz uit elkaar) in het spectrum van de laatste 4 s. 0 als er geen duidelijk paar is."""
        if len(self.y) < 2 * FD:
            return 0.0
        n = 4096
        P = np.abs(np.fft.fft(self.y[-n:] * np.hanning(min(n, len(self.y))), n)) ** 2
        P = np.fft.fftshift(P)
        f = np.fft.fftshift(np.fft.fftfreq(n, 1 / FD))
        k = np.convolve(P, np.ones(9) / 9, mode="same")             # tonen een beetje uitsmeren
        d = int(round(2 * SHIFT_HALF / (FD / n)))                  # 170 Hz in bins
        paar = k[:-d] + k[d:]                                      # toon onder + toon boven
        mid = f[:-d] + SHIFT_HALF
        ok = np.abs(mid) <= 200
        if not ok.any():
            return 0.0
        i = np.argmax(np.where(ok, paar, 0))
        if paar[i] < 4 * np.median(paar[ok]):                      # niets dat boven de ruis uitsteekt
            return 0.0
        return float(mid[i])

    def __call__(self, b, toon=0.0):
        n = np.arange(len(b))
        if toon:                                          # CW/RTTY: de ontvanger schoof de afstemming naar +toon
            w = -2 * np.pi * toon / FA
            b = b * np.exp(1j * (self.nco + w * n)).astype(np.complex64)
            self.nco = float((self.nco + w * len(b)) % (2 * np.pi))
        x = np.concatenate((self.hist, b.astype(np.complex64)))
        self.hist = x[-(len(self.h) - 1):]
        # alleen de monsters die we nodig hebben uitrekenen (elke 60e)
        start = (-self.fase) % D
        idx = np.arange(start, len(x) - len(self.h) + 1, D)
        self.fase = (self.fase + len(b)) % D
        if not len(idx):
            return np.zeros(0, np.float32)
        ramen = np.lib.stride_tricks.sliding_window_view(x, len(self.h))[idx]
        y = ramen @ self.h[::-1]
        self.y = np.concatenate((self.y, y))[-4 * FD:]
        if self.af:
            w = -2 * np.pi * self.af / FD
            y = y * np.exp(1j * (self.af_fase + w * np.arange(len(y))))
            self.af_fase = float((self.af_fase + w * len(y)) % (2 * np.pi))
        if self.smal:
            y, self.zi = lfilter(self.h2, 1, y, zi=self.zi)
        z = np.concatenate(([self.vorige], y))
        self.vorige = y[-1]
        return (np.angle(z[1:] * np.conj(z[:-1])) * FD / (2 * np.pi)).astype(np.float32)


# ---------------------------------------------------------------- NAVTEX
class NavtexDecoder:
    def __init__(self):
        self.ingang = FskIngang()
        self.berichten = []
        self.reset()

    def reset(self):
        self.ingang = FskIngang()
        self.v = np.zeros(0, np.float32)
        self.v0 = 0                     # absoluut monsternummer van v[0]
        self.nieuw = 0
        self.klaar_tot = 0              # tekens tot hier zijn al getoond
        self.sync = False
        self.goed = 0
        self.figs = False
        self.freq = 0
        self.naast = 0.0
        self.tekst = ""                  # half ontvangen tekst hoort bij de vorige frequentie
        self.huidig = None

    def wis(self):
        self.tekst = ""
        self.berichten = []
        self.huidig = None              # {"id", "station", "soort", "tekst", "tijd"}

    def voed(self, b, toon=0.0):
        hz = self.ingang(b, toon)
        if not len(hz):
            return
        self.v = np.concatenate((self.v, hz))
        self.nieuw += len(hz)
        if len(self.v) > 12 * FD:
            weg = len(self.v) - 12 * FD
            self.v = self.v[weg:]
            self.v0 += weg
        if self.nieuw >= FD:            # elke seconde
            self.nieuw = 0
            self.naast = self.ingang.af = self.ingang.naast()   # verstemd? dan de tonen zelf zoeken
            try:
                self._zoek()
            except Exception as e:  # noqa: BLE001 - een fout in de decoder mag de ontvanger niet stoppen
                print("NAVTEX-decoder:", e)

    def _zoek(self):
        if len(self.v) < 3 * FD:
            return
        vv = self.v
        best = None
        for p in range(SPB):
            nbit = (len(vv) - p) // SPB
            blok = vv[p:p + nbit * SPB].reshape(nbit, SPB)
            zacht = blok[:, 1:SPB - 1].sum(axis=1)
            for inv in (False, True):
                bits = ((zacht > 0) ^ inv).astype(np.int64)
                for off in range(7):
                    n = (nbit - off) // 7
                    if n < 20:
                        continue
                    c = bits[off:off + 7 * n].reshape(n, 7) @ (1 << np.arange(6, -1, -1))
                    score = int(GELDIG[c].sum())
                    if best is None or score > best[0]:
                        best = (score, p, off, c)
        score, p, off, c = best
        self.goed = round(100 * score / len(c))
        if self.goed < 70:
            self.sync = False
            return
        geldig = GELDIG[c]
        # DX en RX: een teken komt L posities later nog eens (L oneven); kies de best passende verdeling
        beste = None
        for par in (0, 1):
            for L in (3, 5, 7, 9):
                i = np.arange(par, len(c) - L, 2)
                m = int(((c[i] == c[i + L]) & geldig[i]).sum())
                if beste is None or m > beste[0]:
                    beste = (m, par, L)
        m, par, L = beste
        # echte NAVTEX: bijna elk teken komt twee keer (DX en RX). Storing (bijv. 100 Hz-brom van het
        # lichtnet) kan veel 'geldige' tekens geven, maar die herhalen zich niet
        self.sync = m >= 0.3 * (len(c) // 2)
        if not self.sync:
            return
        tekens = []
        for i in range(par, len(c) - L, 2):
            t_abs = self.v0 + p + (off + 7 * i) * SPB
            if t_abs <= self.klaar_tot:
                continue
            a, b = int(c[i]), int(c[i + L])
            code = a if geldig[i] else (b if geldig[i + L] else None)
            tekens.append(code)
            self.klaar_tot = t_abs + 70             # (halve tekenafstand marge)
        self._tekst(tekens)

    def _tekst(self, codes):
        uit = []
        for code in codes:
            if code is None:
                uit.append("_")                     # beide keren fout ontvangen
                continue
            if code in (ALPHA, BETA, REP, BLK):
                continue
            if code == LTRS:
                self.figs = False
                continue
            if code == FIGS:
                self.figs = True
                continue
            t = _TABEL.get(code)
            if t:
                uit.append(t[1] if self.figs else t[0])
        if not uit:
            return
        s = "".join(uit)
        self.tekst = (self.tekst + s)[-3000:]
        self._berichten()

    def _berichten(self):
        """Begin (ZCZC) en einde (NNNN) van een bericht herkennen."""
        t = self.tekst
        k = t.rfind("ZCZC ")
        if k >= 0 and (self.huidig is None or self.huidig.get("_k") != k) and len(t) >= k + 9:
            kop = t[k + 5:k + 9]
            if len(kop) == 4 and kop[:2].isalpha() and kop[2:].isdigit():
                self.huidig = {"id": kop, "station": kop[0], "soort": SOORT.get(kop[1], ""), "tekst": "",
                               "tijd": time.strftime("%H:%M"), "_k": k, "freq": self.freq}
        if self.huidig is not None:
            k = self.huidig["_k"]
            stuk = t[k:] if k < len(t) else ""
            if k >= len(self.tekst) - 3000 and stuk.startswith("ZCZC"):
                self.huidig["tekst"] = stuk
            e = stuk.find("NNNN")
            if e > 0:
                self.huidig["tekst"] = stuk[:e + 4]
                b = {x: y for x, y in self.huidig.items() if x != "_k"}
                if not self.berichten or self.berichten[-1]["tekst"] != b["tekst"]:
                    self.berichten = (self.berichten + [b])[-20:]
                    print(f"NAVTEX {b['id']} ({b['soort']}): {b['tekst'][:80]!r}")
                    self._log(b)
                self.huidig = None
                self.tekst = self.tekst[k + e + 4:].lstrip("N\r\n _")

    def _log(self, b):
        try:
            os.makedirs(LOGMAP, exist_ok=True)
            pad = os.path.join(LOGMAP, "navtex_" + time.strftime("%Y-%m-%d") + ".txt")
            with open(pad, "a", encoding="utf-8") as fh:
                fh.write(f"---- {time.strftime('%Y-%m-%d %H:%M')} · {b['freq'] / 1000:.1f} kHz · {b['id']} · {b['soort']}\n")
                fh.write(b["tekst"].replace("\r", "") + "\n\n")
        except OSError:
            pass

    def info(self):
        return {"sync": self.sync, "goed": self.goed, "naast": round(self.naast), "tekst": self.tekst[-400:],
                "huidig": {x: y for x, y in self.huidig.items() if x != "_k"} if self.huidig else None,
                "berichten": self.berichten[-8:]}


def navtex_bits(tekst, voorloop=40):
    """Uitzending (bits, hoogste bit eerst) van een NAVTEX-tekst, voor demo en test. DX/RX met 4 tekens
    tussenruimte zoals SITOR-B; vooraf phasing (alpha/rep)."""
    codes, figs = [], False
    for ch in tekst.upper():
        if ch == "\n":
            codes += [0x78, 0x6C]
            continue
        if ch in _LETTER_CODE and not ch.isdigit():
            if figs:
                codes.append(LTRS)
                figs = False
            codes.append(_LETTER_CODE[ch])
        elif ch in _CIJFER_CODE:
            if not figs:
                codes.append(FIGS)
                figs = True
            codes.append(_CIJFER_CODE[ch])
    dx = [ALPHA] * voorloop + codes + [ALPHA] * 8
    rx = [REP] * (voorloop + 2) + codes + [ALPHA] * 6          # RX = DX van 2 tekens eerder (5 posities later)
    stroom = []
    for i in range(len(dx)):
        stroom += [dx[i], rx[i]]
    bits = []
    for c in stroom:
        bits += [(c >> k) & 1 for k in range(6, -1, -1)]
    return bits


# ---------------------------------------------------------------- DSC op MG/KG
class DscHfDecoder(atis.AtisDecoder):
    """DSC op 2187,5 / 4207,5 / 6312 / 8414,5 / 12577 / 16804,5 kHz: 100 bit/s, B (0) = +85 Hz, Y (1) = -85 Hz."""
    FB, SPB, VERWERK, BUF_MAX, OUD = FD, SPB, FD, 26 * FD, 14.0

    def __init__(self):
        super().__init__()
        self.ingang = FskIngang(smal=False)

    def reset(self):
        super().reset()
        self.ingang = FskIngang(smal=False)
        self.ruw = np.zeros(0, np.float32)

    def _zoek(self):
        # verstemd? het midden van de twee tonen zoeken en de hele buffer daarmee rechtzetten
        naast = self.ingang.naast()
        ruw = self.v
        self.v = (-(ruw - naast) / SHIFT_HALF).astype(np.float32)   # + = lage toon = Y = 1
        try:
            super()._zoek()
        finally:
            self.v = ruw

    def voed_iq(self, b, toon=0.0):
        hz = self.ingang(b, toon)
        if not len(hz):
            return
        v = hz.astype(np.float32)                   # in Hz; omrekenen in _zoek (na het zoeken van de tonen)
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
            except Exception as e:  # noqa: BLE001
                print("DSC-decoder (KG):", e)

    def info(self):
        i = super().info()
        i["hf"] = True
        return i
