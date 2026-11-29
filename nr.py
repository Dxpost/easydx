"""
Stap 2: ruisfilters op het geluid (48 kHz), stroomsgewijs.

- NR     : spectrale ruisonderdrukking. Leert continu het ruisniveau per
           frequentie (minimum-statistiek) en verzwakt alleen wat daar niet
           bovenuit komt. Met 'zachte' overgangen tegen 'muzikale ruis'.
- NOTCH  : automatische notch. Zoekt hardnekkige fluittonen (zoals de 344 Hz
           zweving van een buitenlander op dezelfde frequentie) en de
           50 Hz-netbrom met al zijn harmonischen, en haalt die eruit.
"""
import numpy as np
from scipy.signal import iircomb, lfilter, lfilter_zi

FS = 48_000
N = 2048          # framelengte (43 ms, 23 Hz per bin)
HOP = 512         # 75% overlap
WIN = np.sqrt(np.hanning(N + 1)[:N]).astype(np.float32)   # sqrt-Hann analyse+synthese
FREQ = np.fft.rfftfreq(N, 1 / FS)
NB = len(FREQ)


class RuisFilter:
    def __init__(self):
        self.inbuf = np.zeros(N - HOP, np.float32)
        self.outbuf = np.zeros(N, np.float32)
        self.ruis = None                 # geschatte ruis-PSD per bin
        self.min_hist = []               # minima van korte periodes
        self.cur_min = None
        self.teller = 0
        self.vorige_gain = np.ones(NB, np.float32)
        self.vorige_s = np.zeros(NB, np.float32)
        self.toon_score = np.zeros(NB, np.float32)
        self.nr_sterkte = 1.0            # 0..1
        self.nr = True
        self.notch = True
        self.toon_bins = 0               # voor het display
        self.brom = False
        # 50 Hz-kamfilter tegen netbrom en al zijn harmonischen (notches ~1,7 Hz breed)
        self.kb, self.ka = iircomb(50.0, 30, ftype="notch", fs=FS)
        self.kzi = lfilter_zi(self.kb, self.ka) * 0.0

    def reset(self):
        self.__init__()

    # -------------------------------------------------- ruisschatting
    def _update_ruis(self, P):
        # gladgestreken spectrum -> minimum over ~1,5 s (6 deelperiodes van 0,25 s)
        if self.ruis is None:
            self.ruis = P.copy()
            self.cur_min = P.copy()
            self.glad = P.copy()
        self.glad = 0.85 * self.glad + 0.15 * P
        self.cur_min = np.minimum(self.cur_min, self.glad)
        self.teller += 1
        if self.teller >= 24:            # 24 frames * 10,7 ms = 0,25 s
            self.min_hist.append(self.cur_min)
            self.min_hist = self.min_hist[-6:]
            self.cur_min = self.glad.copy()
            self.teller = 0
        if self.min_hist:
            m = np.minimum(np.min(self.min_hist, axis=0), self.cur_min)
        else:
            m = self.cur_min
        # minimum ligt onder het gemiddelde: corrigeren (≈ +6 dB voor deze smoothing)
        self.ruis = 0.9 * self.ruis + 0.1 * (m * 4.0)

    # -------------------------------------------------- tonen zoeken
    def _tonen(self, mag_db):
        # piek t.o.v. mediaan van de buren (±8 bins = ±190 Hz)
        k = 8
        pad = np.pad(mag_db, k, mode="edge")
        stapel = np.lib.stride_tricks.sliding_window_view(pad, 2 * k + 1)
        buren = np.median(stapel, axis=1)
        uitsteek = mag_db - buren
        is_piek = (uitsteek > 9.0) & (mag_db >= np.maximum(np.roll(mag_db, 1), np.roll(mag_db, -1)))
        # hardnekkigheid: score loopt op als een piek blijft staan (~0,3 s)
        self.toon_score = 0.88 * self.toon_score + 0.12 * is_piek.astype(np.float32)
        hard = self.toon_score > 0.45
        hard[FREQ < 120] = False
        masker = hard
        # verbreed met één bin aan weerszijden (zweving schuift wat)
        masker = masker | np.roll(masker, 1) | np.roll(masker, -1)
        self.toon_bins = int(hard.sum())
        return masker, uitsteek

    # -------------------------------------------------- verwerking
    def __call__(self, x):
        x = x.astype(np.float32)
        if self.notch:
            xk, self.kzi = lfilter(self.kb, self.ka, x, zi=self.kzi)
            x = xk.astype(np.float32)
        buf = np.concatenate((self.inbuf, x))
        nframes = (len(buf) - N) // HOP + 1
        uit = np.zeros(nframes * HOP, np.float32)
        for i in range(nframes):
            fr = buf[i * HOP: i * HOP + N] * WIN
            S = np.fft.rfft(fr)
            P = (S.real ** 2 + S.imag ** 2).astype(np.float32)
            self._update_ruis(P)
            gain = np.ones(NB, np.float32)
            if self.nr:
                # decision-directed Wiener-schatting (Ephraim-Malah-stijl)
                post = P / (self.ruis + 1e-12)
                prio = 0.97 * (self.vorige_s / (self.ruis + 1e-12)) + 0.03 * np.maximum(post - 1.0, 0.0)
                a = 1.0 + 1.2 * self.nr_sterkte          # oversubtractie
                g = prio / (prio + a)
                vloer = 10 ** (-(8 + 10 * self.nr_sterkte) / 20)  # -8 .. -18 dB
                g = np.maximum(g, vloer)
                # gladstrijken over frequentie tegen muzikale ruis
                g = np.convolve(g, np.array([0.25, 0.5, 0.25], np.float32), mode="same")
                gain *= g.astype(np.float32)
            if self.notch:
                masker, _ = self._tonen(10 * np.log10(P + 1e-12))
                gain[masker] *= 0.06                      # ≈ -24 dB
            self.vorige_s = (gain ** 2) * P
            self.vorige_gain = gain
            y = np.fft.irfft(S * gain, N).astype(np.float32) * WIN
            self.outbuf += y
            uit[i * HOP:(i + 1) * HOP] = self.outbuf[:HOP]
            self.outbuf = np.concatenate((self.outbuf[HOP:], np.zeros(HOP, np.float32)))
        self.inbuf = buf[nframes * HOP:]
        return uit * (2.0 / 3.0 * 1.0)   # sqrt-hann^2 bij 75% overlap = 1.5 -> normaliseren
