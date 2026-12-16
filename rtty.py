"""RTTY-decoder (telex, Baudot/ITA2) -> leesbare tekst. Werkt in MODE RTTY op het geluid (48 kHz).

In MODE RTTY wordt de afgestemde frequentie (het midden tussen de twee tonen, zoals in de
zenderlijsten, bijv. DWD 10100,8 kHz) naar RTTY_TOON (1500 Hz) gemengd. De decoder zoekt zelf:
  1. de twee tonen: twee pieken in het gemiddelde spectrum op een gangbare afstand (shift
     170 / 200 / 425 / 450 / 850 Hz);
  2. de snelheid (45,45 / 50 / 75 / 100 baud): uit de lengtes tussen de toonwisselingen;
  3. welke toon "mark" is (de rusttoon): de goede keuze geeft (bijna) altijd een geldig stopbit.
     Zo werkt het in USB én LSB, en ook bij zenders die "omgekeerd" uitzenden.
Daarna leest hij start-stop-tekens: startbit (space), 5 databits, stopbit (mark).
Is het geen leesbare telex (versleuteld, synchroon, ander soort signaal), dan blijft hij stil.
"""
import numpy as np

FA = 48_000
DEC = 48                                   # 1 kHz na decimatie (1 ms per stap)
SHIFTS = (170, 200, 425, 450, 850)
BAUDS = (45.45, 50.0, 75.0, 100.0)
# ITA2: index = 5-bitwaarde (bit 1 = eerst ontvangen bit)
LTRS = "\0E\nA SIU\rDRJNFCKTZLWHYPQOBG\x0fMXV\x0e"
FIGS = "\0" "3\n- '87\r" "\x054" "\x07,!:(5+)2#6019?&\x0f./;\x0e"
MAX_TEKST = 600
STUK = FA // 4                             # verwerken per 0,25 s
ZOEK_ELKE = FA                             # tonen/snelheid zoeken: hooguit 1x per seconde
STOP_OK_MIN = 0.85                         # zoveel stopbits moeten kloppen om te beginnen
STOP_OK_KWIJT = 0.55                       # daaronder (over ± 40 tekens): opnieuw zoeken


def _gem(x, L):
    """Schuivend gemiddelde (gecentreerd) via cumsum, O(n)."""
    if L <= 1:
        return x
    c = np.concatenate(([0], np.cumsum(x)))
    y = (c[L:] - c[:-L]) / L
    pad = len(x) - len(y)
    return np.concatenate((np.full(pad // 2, y[0]), y, np.full(pad - pad // 2, y[-1])))


class RttyDecoder:
    def __init__(self):
        self.tekst = ""
        self.reset()

    # ------------------------------------------------------------------ toestand
    def reset(self):
        """Na verstemmen: tonen, snelheid en polariteit opnieuw zoeken (tekst blijft staan)."""
        self.spec = None
        self.buf = np.zeros(0, np.float32)        # nog niet verwerkt geluid
        self.zoek_buf = np.zeros(0, np.float32)   # laatste ± 4 s voor het zoeken
        self.sinds_zoek = ZOEK_ELKE
        self.tonen = None
        self.baud = None
        self.mark_hoog = None
        self.figs = False
        self.d_rest = np.zeros(0)                 # niet gelezen staart van het bitsignaal (1 ms/stap)
        self.a_rest = np.zeros(0)                 # laatste 10 ms geluid: overlap tegen randfouten van het filter
        self.n_abs = 0                            # monsternummer (mixers lopen door over de stukjes)
        self.hist = []                            # laatste stopbit-uitslagen (True/False)
        self.status = "zoeken"

    def wis(self):
        self.tekst = ""

    # ------------------------------------------------------------------ zoeken
    def _spectrum(self, x):
        N = 8192
        if len(x) < N:
            return
        P = np.abs(np.fft.rfft(x[-N:] * np.hanning(N))) ** 2
        self.spec = P if self.spec is None else 0.85 * self.spec + 0.15 * P

    def _zoek_tonen(self):
        if self.spec is None:
            return None
        N = (len(self.spec) - 1) * 2
        fr = np.fft.rfftfreq(N, 1 / FA)
        m = (fr > 250) & (fr < 3200)
        vloer = np.median(self.spec[m]) + 1e-20
        s = np.where(m, self.spec, 0.0)
        beste = None
        for _ in range(6):                        # de sterkste pieken als kandidaat
            k = int(np.argmax(s))
            if s[k] <= 0:
                break
            for sh in SHIFTS:
                for teken in (1, -1):
                    j = int(round((fr[k] + teken * sh) * N / FA))
                    lo, hi = j - 3, j + 4
                    if lo < 1 or hi >= len(self.spec):
                        continue
                    j2 = lo + int(np.argmax(self.spec[lo:hi]))
                    sc = min(self.spec[k], self.spec[j2]) / vloer
                    if sc > 15 and (beste is None or sc > beste[0]):
                        beste = (sc, tuple(sorted((float(fr[k]), float(fr[j2])))))
            s[max(k - 6, 0):k + 7] = 0
        return beste[1] if beste else None

    @staticmethod
    def _bitsignaal(x, tonen, n0=0):
        """Zacht bitsignaal per ms: > 0 = hoge toon, < 0 = lage toon. n0 = nummer van het eerste
        monster (zodat de mixers over de stukjes heen doorlopen)."""
        n = len(x)
        L = int(FA / 120)                          # ± 60 Hz breed rond elke toon
        idx = n0 + np.arange(n, dtype=np.float64)
        e = []
        for f in tonen:
            z = x * np.exp(-2j * np.pi * f / FA * idx)
            z = _gem(z.real, L) + 1j * _gem(z.imag, L)
            e.append(np.abs(z))
        d = (e[1] - e[0]) / (e[1] + e[0] + 1e-12)
        k = n // DEC
        return d[: k * DEC].reshape(k, DEC).mean(axis=1)

    @staticmethod
    def _baud(d):
        """Snelheid uit de lengtes tussen toonwisselingen. Die zijn een veelvoud van één bit,
        of een half bit meer (stopbit 1,5). De goede snelheid heeft ook echt losse bits
        (lengte ± 1 bit); zo wordt 50 baud niet voor 100 baud aangezien."""
        s = np.sign(d)
        tr = np.flatnonzero(np.diff(s) != 0)
        runs = np.diff(tr).astype(float)
        if len(runs) < 20:
            return None
        beste, bs = None, 1e9
        for b in BAUDS:
            T = 1000 / b
            r = runs[runs > 0.6 * T] / T
            if len(r) < 10:
                continue
            los = np.mean((runs / T > 0.7) & (runs / T < 1.3))       # deel losse bits
            if los < 0.12:
                continue
            fout = float(np.mean(np.minimum(np.abs(r - np.round(r)), np.abs(r - 0.5 - np.round(r - 0.5)))))
            if fout < bs:
                beste, bs = b, fout
        return beste if bs < 0.12 else None

    def _lees(self, d, mark_hoog, figs, baud, start=1):
        """Start-stop lezen. Geeft (tekens, stopbits ok, aantal, figs, eindpositie)."""
        T = 1000 / baud
        b = d if mark_hoog else -d                 # > 0 = mark
        uit, ok, tot, i = [], 0, 0, max(int(start), 1)
        n = len(b)
        grens = n - int(7.6 * T)
        while i < grens:
            if b[i - 1] > 0 and b[i] <= 0:         # mark -> space: begin van het startbit
                c = i + T / 2
                if b[int(c)] > 0:                  # te kort: storinkje
                    i += 1
                    continue
                v = 0
                for k in range(5):
                    if b[int(c + (k + 1) * T)] > 0:
                        v |= 1 << k
                stop = b[int(c + 6 * T)] > 0
                tot += 1
                ok += stop
                if stop:
                    if v == 0x1F:
                        figs = False
                    elif v == 0x1B:
                        figs = True
                    else:
                        ch = (FIGS if figs else LTRS)[v]
                        if v == 4:
                            figs = False           # spatie zet terug op letters (gebruikelijk)
                        if ch not in "\0\r\x05\x07":
                            uit.append(ch)
                i = int(c + 6.5 * T)
            else:
                i += 1
        return "".join(uit), ok, tot, figs, i

    # ------------------------------------------------------------------ invoer
    def voed(self, audio):
        a = np.asarray(audio, np.float32)
        self.buf = np.concatenate((self.buf, a))
        if len(self.buf) < STUK:
            return
        x, self.buf = self.buf, np.zeros(0, np.float32)
        self.zoek_buf = np.concatenate((self.zoek_buf, x))[-FA * 4:]
        self._spectrum(x)
        if self.baud is None or self.mark_hoog is None:
            self.sinds_zoek += len(x)
            if self.sinds_zoek >= ZOEK_ELKE and len(self.zoek_buf) >= FA * 2:
                self.sinds_zoek = 0
                self._probeer_start()
            return
        # vast: doorlopend lezen
        OV = 10 * DEC                              # 10 ms overlap
        xx = np.concatenate((self.a_rest, x.astype(np.float64)))
        d = self._bitsignaal(xx, self.tonen, self.n_abs - len(self.a_rest))
        if len(self.a_rest):
            d = d[OV // DEC:]
        self.a_rest = xx[-OV:]
        self.n_abs += len(x)
        d = np.concatenate((self.d_rest, d))
        t, ok, tot, self.figs, eind = self._lees(d, self.mark_hoog, self.figs, self.baud)
        self.d_rest = d[max(eind - 2, 0):]
        if tot:
            self.hist = (self.hist + [True] * ok + [False] * (tot - ok))[-40:]
        self._schrijf(t)
        if len(self.hist) >= 30 and sum(self.hist) / len(self.hist) < STOP_OK_KWIJT:
            self.baud = self.mark_hoog = None      # signaal weg of veranderd: opnieuw zoeken
            self.status = "signaal kwijt – zoeken"
            self.hist = []

    def _probeer_start(self):
        tonen = self._zoek_tonen()
        if tonen is None:
            self.status = "geen twee tonen gevonden"
            return
        x = self.zoek_buf.astype(np.float64)
        d = self._bitsignaal(x, tonen)
        baud = self._baud(d[100:])
        if baud is None:
            self.status = "geen telex-snelheid herkend"
            return
        res = {}
        for mh in (True, False):
            _, ok, tot, _, _ = self._lees(d[100:], mh, False, baud)
            res[mh] = (ok / tot if tot else 0.0, tot)
        mh = res[True][0] >= res[False][0]
        frac, tot = res[mh]
        if tot < 8 or frac < STOP_OK_MIN:
            self.status = "geen leesbare telex (versleuteld of geen start-stop)"
            return
        # gevonden: verder lezen vanaf nu (fasen van de mixers opnieuw beginnen)
        self.tonen, self.baud, self.mark_hoog = tonen, baud, mh
        self.n_abs = 0
        self.a_rest = np.zeros(0)
        self.d_rest = np.zeros(0)
        self.figs = False
        self.hist = []
        # de laatste 2 s die al binnen zijn ook laten zien (anders mis je het begin)
        t, ok, tot2, self.figs, _ = self._lees(d[-2000:], mh, False, baud)
        self._schrijf(t)
        self.status = "ok"

    def _schrijf(self, s):
        if s:
            self.tekst = (self.tekst + s)[-MAX_TEKST:]

    # ------------------------------------------------------------------ uitvoer
    def info(self):
        vast = self.baud is not None and self.mark_hoog is not None
        shift = round(self.tonen[1] - self.tonen[0]) if (vast and self.tonen) else None
        return {
            "tekst": self.tekst,
            "sync": vast,
            "baud": self.baud if vast else None,
            "shift": shift,
            "stop_ok": round(100 * sum(self.hist) / len(self.hist)) if self.hist else None,
            "status": self.status,
        }
