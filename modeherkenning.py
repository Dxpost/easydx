"""Automatische mode-herkenning: AM, FM, USB of LSB.

Kijkt naar het complexe signaal (48 kHz) rond het midden, los van het
gekozen filter, en verzamelt kenmerken over ~0,5 s:
  - asymmetrie: zit de energie maar aan één kant van het midden?  -> USB / LSB
  - omhullende: blijft de sterkte gelijk (FM) of golft hij mee (AM / SSB)?
  - frequentie: beweegt die mee met de modulatie (FM)?
  - draaggolf: een smalle piek in het midden (AM)?
Zonder modulatie (alleen een draaggolf) of bij een zwak signaal geeft hij
geen oordeel; dan blijft de mode zoals hij is.
"""
import numpy as np

FA = 48_000
N = 2048
BREED = 5_000          # analyse ±5 kHz rond het midden
BLOKKEN = 12           # ~0,5 s per oordeel


class ModeHerkenner:
    def __init__(self):
        self.fr = np.fft.fftfreq(N, 1 / FA)
        self.reset()

    def reset(self):
        self.acc = []
        self.oordelen = []
        self.laatste = None          # laatste oordeel (voor het display)
        self.kenmerk = {}

    def voed(self, b, midden=0.0):
        """b: complex 48 kHz rond 0 Hz; midden: waar het gewenste signaal staat (CW: +toon)."""
        for i in range(0, len(b) - N + 1, N):
            self._blok(b[i:i + N], midden)

    def _blok(self, x, midden):
        X = np.fft.fft(x * np.hanning(N))
        fr = self.fr - midden
        P = np.abs(X) ** 2
        binnen = np.abs(fr) <= BREED
        buiten = (np.abs(fr) > 7_000) & (np.abs(fr) < 13_000)   # vlak deel van het filter (verder zakt de ruis)
        ruis = np.median(P[buiten]) / np.log(2) if buiten.any() else 1e-20   # mediaan -> gemiddelde
        # band-begrensd tijdsignaal (±5 kHz) voor omhullende en frequentie
        Y = np.fft.fft(x)
        Y[np.abs(fr) > BREED] = 0
        y = np.fft.ifft(Y)[N // 8: -N // 8]         # randen weg (circulair filteren)
        if midden:
            n = np.arange(len(y))
            y = y * np.exp(-2j * np.pi * midden * n / FA)
        a = np.abs(y)
        dfase = np.angle(y[1:] * np.conj(y[:-1])) * FA / (2 * np.pi)
        self.acc.append({
            "P": P, "ruis": ruis,
            "a_gem": a.mean(), "a_var": a.var(),
            # frequentiezwaai, gewogen naar sterkte (ruisige stukjes tellen minder)
            "f_std": float(np.sqrt(np.average((dfase - np.average(dfase, weights=a[1:] ** 2)) ** 2, weights=a[1:] ** 2 + 1e-20))),
            "fr": fr,
        })
        if len(self.acc) >= BLOKKEN:
            self._oordeel()
            self.acc = []

    def _oordeel(self):
        fr = self.acc[0]["fr"]
        P = np.mean([b["P"] for b in self.acc], axis=0)
        ruis = np.median([b["ruis"] for b in self.acc])
        binnen = np.abs(fr) <= BREED
        sig = P[binnen].sum() - ruis * binnen.sum()
        snr = 10 * np.log10(max(sig, 1e-20) / (ruis * binnen.sum()))
        # asymmetrie (300 Hz - 3 kHz boven vs onder het midden)
        boven = P[(fr > 300) & (fr < 3000)].sum() - ruis * ((fr > 300) & (fr < 3000)).sum()
        onder = P[(fr < -300) & (fr > -3000)].sum() - ruis * ((fr < -300) & (fr > -3000)).sum()
        asym = 10 * np.log10(max(boven, ruis) / max(onder, ruis))
        # draaggolf: sterkste piek binnen ±300 Hz t.o.v. al het signaal
        mid = np.abs(fr) <= 300
        k = np.argmax(np.where(mid, P, 0))
        drg = P[max(k - 2, 0): k + 3].sum() - 5 * ruis
        drg_aandeel = max(drg, 0) / max(sig, 1e-20)
        # zijbanden 300 Hz - 3 kHz: spraak heeft ze, morse (aan/uit-draaggolf) nauwelijks
        zb_m = (np.abs(fr) > 300) & (np.abs(fr) < 3000)
        zb = max(P[zb_m].sum() - ruis * zb_m.sum(), 0) / max(sig, 1e-20)
        # omhullende: variatie, gecorrigeerd voor de ruis
        a_gem = np.mean([b["a_gem"] for b in self.acc])
        a_var = np.mean([b["a_var"] for b in self.acc])
        snr_lin = 10 ** (snr / 10)
        cv2 = a_var / max(a_gem ** 2, 1e-20) - 1 / (2 * max(snr_lin, 1e-3))
        cv = float(np.sqrt(max(cv2, 0.0)))
        # frequentiezwaai, gecorrigeerd voor ruis (ruis op een draaggolf geeft schijnbare zwaai)
        f_var = float(np.mean([b["f_std"] ** 2 for b in self.acc]))   # gemiddeld (spraak heeft pauzes)
        f_var -= (BREED ** 2 / 3) / (2 * max(snr_lin, 1e-3))
        f_std = float(np.sqrt(max(f_var, 0.0)))
        am_i = cv                     # AM-maat: hoeveel de sterkte meegolft
        fm_i = f_std / 2500           # FM-maat: zwaai t.o.v. 2,5 kHz (smalle FM)
        self.kenmerk = {"snr": round(float(snr), 1), "asym": round(float(asym), 1), "drg": round(float(drg_aandeel), 2),
                        "cv": round(cv, 2), "f_std": round(f_std), "am_i": round(am_i, 2), "fm_i": round(fm_i, 2),
                        "zb": round(float(zb), 3)}
        m = None
        if snr >= 10:
            if asym > 8 and drg_aandeel < 0.3:
                m = "USB"
            elif asym < -8 and drg_aandeel < 0.3:
                m = "LSB"
            elif max(am_i, fm_i) < 0.06:
                m = None                      # alleen draaggolf, geen modulatie: niets te zeggen
            elif fm_i > 2 * am_i:
                m = "FM"
            elif am_i > 2 * fm_i and drg_aandeel > 0.25 and abs(asym) < 6 and zb > 0.015:
                m = "AM"
        self.laatste = m
        self.oordelen = (self.oordelen + [m])[-3:]

    def voorstel(self):
        """Mode als de laatste twee oordelen (~1 s) hetzelfde zijn, anders None."""
        if len(self.oordelen) >= 2 and self.oordelen[-1] and self.oordelen[-1] == self.oordelen[-2]:
            return self.oordelen[-1]
        return None
