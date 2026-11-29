"""CW-decoder: morse -> leesbare tekst.

Werkt op het complexe kanaalsignaal (48 kHz) in CW-stand, waar de toon rond
CW_TOON staat. Stappen:
  1. toonhoogte zoeken: gemiddeld spectrum, sterkste piek binnen het filter
  2. die toon naar 0 Hz mengen, smal filteren (±50 Hz) -> omhullende, 1 ms per stap
  3. drempel tussen ruisniveau en signaalniveau (met hysterese) -> sleutel aan/uit
  4. tijden meten: punt/streep en pauzes, het tempo past zich zelf aan
  5. morsetabel -> tekst
"""
import numpy as np

FA = 48_000
STAP = 48                      # 1 ms per omhullende-monster
MORSE = {
    ".-": "A", "-...": "B", "-.-.": "C", "-..": "D", ".": "E", "..-.": "F", "--.": "G",
    "....": "H", "..": "I", ".---": "J", "-.-": "K", ".-..": "L", "--": "M", "-.": "N",
    "---": "O", ".--.": "P", "--.-": "Q", ".-.": "R", "...": "S", "-": "T", "..-": "U",
    "...-": "V", ".--": "W", "-..-": "X", "-.--": "Y", "--..": "Z",
    "-----": "0", ".----": "1", "..---": "2", "...--": "3", "....-": "4", ".....": "5",
    "-....": "6", "--...": "7", "---..": "8", "----.": "9",
    ".-.-.-": ".", "--..--": ",", "..--..": "?", "-..-.": "/", "-...-": "=", ".-.-.": "+",
    "-....-": "-", ".--.-.": "@", "---...": ":", "-.--.": "(", "-.--.-": ")",
    "...-.-": "<SK>", "-.-.-": "<KA>", "........": "<FOUT>",
}
MAX_TEKST = 400
PIEK_OPEN, PIEK_DICHT = 10.0, 8.5   # dB toon boven de ruis in het filter (met hysterese)


def _schuif(x, L, staart):
    """Schuivend gemiddelde over L monsters, doorlopend over blokken heen."""
    if L <= 1:
        return x, None
    if staart is None or len(staart) != L - 1:
        staart = np.zeros(L - 1, x.dtype)
    reeks = np.concatenate((staart, x))
    cs = np.concatenate(([0], np.cumsum(reeks)))
    return (cs[L:] - cs[:-L]) / L, reeks[-(L - 1):]


class CwDecoder:
    def __init__(self, toon=700):
        self.toon0 = toon
        self.tekst = ""
        self.reset()

    def reset(self):
        """Na verstemmen: toon en niveaus opnieuw zoeken (tekst blijft staan)."""
        self.spec = None
        self.toon = float(self.toon0)
        self.fase = 0.0
        self.rest = np.zeros(0, np.complex64)
        self.lp = None
        self.hoog = 1e-12
        self.laag = 1e-12
        self.aan = False
        self.duur = 0                      # ms in huidige toestand (aan of uit)
        self.punt = 60.0                   # puntlengte in ms (start: 20 wpm)
        self.teken = ""
        self.woord_klaar = True
        self.sterk = False
        self.piek_db = 0.0
        self.toon_ok = False
        self.vast = False
        self.inloop = 0
        self.lp2 = None

    def wis(self):
        self.tekst = ""
        self.reset()

    # ------------------------------------------------------------------ invoer
    def voed(self, y, lo, hi):
        """y: complex kanaalsignaal (48 kHz); lo/hi: doorlaat in Hz (rond de toon)."""
        n = len(y)
        if n < 256:
            return
        # 1. toonhoogte: gemiddeld spectrum, piek binnen het filter
        N = 4096 if n >= 4096 else 1 << (n.bit_length() - 1)
        P = np.abs(np.fft.fft(y[:N] * np.hanning(N))) ** 2
        self.spec = P if self.spec is None or len(self.spec) != N else 0.93 * self.spec + 0.07 * P
        fr = np.fft.fftfreq(N, 1 / FA)
        bin_ = (fr >= max(lo, self.toon0 - 450)) & (fr <= min(hi, self.toon0 + 450))
        if bin_.any():
            idx = np.flatnonzero(bin_)
            k = idx[np.argmax(self.spec[idx])]
            # steekt de piek echt boven de ruis uit? (mediaan van het filterbereik)
            self.piek_db = float(10 * np.log10(self.spec[k] / (np.median(self.spec[idx]) + 1e-20)))
            if self.toon_ok and self.piek_db < PIEK_DICHT:
                self.toon_ok = False
            elif not self.toon_ok and self.piek_db > PIEK_OPEN:
                self.toon_ok = True
            # parabolische interpolatie voor een nauwkeuriger toon
            if 0 < k < N - 1:
                a, b, c = np.log(self.spec[k - 1] + 1e-20), np.log(self.spec[k] + 1e-20), np.log(self.spec[k + 1] + 1e-20)
                d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
                f_piek = fr[k] + float(np.clip(d, -0.5, 0.5)) * FA / N
            else:
                f_piek = fr[k]
            if self.toon_ok and (not self.vast or abs(f_piek - self.toon) > 40):
                self.toon, self.vast = f_piek, True        # toon gevonden: direct erop
            elif self.toon_ok:
                self.toon += 0.1 * (f_piek - self.toon)
        # 2. naar 0 Hz, per 1 ms middelen, smal laagdoorlaat
        w = -2 * np.pi * self.toon / FA
        m = np.arange(n)
        z = y * np.exp(1j * (self.fase + w * m))
        self.fase = float((self.fase + w * n) % (2 * np.pi))
        z = np.concatenate((self.rest, z.astype(np.complex64)))
        k = len(z) // STAP
        self.rest = z[k * STAP:]
        blokken = z[: k * STAP].reshape(k, STAP).mean(axis=1)
        # schuivend gemiddelde over ~ een halve punt (past zich aan het tempo aan):
        # hoe trager het seinen, hoe smaller het filter en hoe minder ruis
        # eerst coherent (max 10 ms: ongevoelig voor ±30 Hz naast de toon), daarna op vermogen
        L = int(np.clip(round(self.punt * 0.45), 4, 40))
        Lc = min(L, 10)
        Lp = max(1, L - Lc + 1)
        gem, self.lp = _schuif(blokken, Lc, self.lp)
        env, self.lp2 = _schuif((gem.real ** 2 + gem.imag ** 2).astype(np.float64), Lp, self.lp2)
        for p in env:
            self._monster(p)

    # ------------------------------------------------------------------ sleutel
    def _monster(self, p):
        # niveaus: ruis alleen meten in de pauzes, signaal alleen tijdens de toon
        # (zo schuift het ruisniveau niet mee omhoog tijdens een lange draaggolf)
        if self.aan:
            self.hoog += (0.3 if p > self.hoog else 0.03) * (p - self.hoog)
        else:
            self.laag += (0.2 if p < self.laag else 0.01) * (p - self.laag)
            self.hoog = p if p > self.hoog else self.hoog * 0.9993
        self.laag = max(min(self.laag, self.hoog), 1e-20)
        verhouding = self.hoog / self.laag
        was = self.sterk
        self.sterk = verhouding > 4.0 and self.toon_ok   # anders alleen ruis: niets decoderen
        if self.sterk and not was:
            self.inloop = 200                  # net een toon gevonden: eerst 0,2 s niveaus laten wennen
        if self.inloop > 0:
            self.inloop -= 1
            self.aan, self.duur, self.teken = False, 0, ""
            return
        drempel_aan = self.laag + 0.5 * (self.hoog - self.laag)    # midden: aan/uit-tijden kloppen
        drempel_uit = self.laag + 0.4 * (self.hoog - self.laag)
        nu_aan = self.sterk and (p > drempel_aan if not self.aan else p > drempel_uit)
        if nu_aan == self.aan:
            self.duur += 1
            if not self.aan:
                self._pauze_loopt()
            return
        # wissel
        if self.aan:
            self._einde_toon(self.duur)
        self.aan = nu_aan
        self.duur = 1

    def _einde_toon(self, d):
        if d < max(8, 0.3 * self.punt):         # tikje / stoorpuls
            return
        if d > 7 * self.punt and len(self.teken) == 0:
            return                              # lange draaggolf (baken): geen teken
        if d < 2 * self.punt:
            self.teken += "."
            self.punt += 0.2 * (d - self.punt)
        else:
            self.teken += "-"
            self.punt += 0.2 * (d / 3 - self.punt)
        self.punt = float(np.clip(self.punt, 25, 250))   # ±5..48 wpm
        if len(self.teken) > 8:
            self.teken = ""

    def _pauze_loopt(self):
        d = self.duur
        if self.teken and d > 2.2 * self.punt:
            self._schrijf(MORSE.get(self.teken, "_"))
            self.teken = ""
            self.woord_klaar = False
        elif not self.woord_klaar and d > 5.5 * self.punt:
            self._schrijf(" ")
            self.woord_klaar = True

    def _schrijf(self, s):
        self.tekst = (self.tekst + s)[-MAX_TEKST:]

    # ------------------------------------------------------------------ uitvoer
    def info(self):
        return {
            "tekst": self.tekst,
            "wpm": round(1200 / self.punt) if self.punt else 0,
            "toon": round(self.toon),
            "sync": bool(self.sterk),
            "piek_db": round(self.piek_db, 1),
        }
