"""Waterval: spectrum rond de afgestemde frequentie (beeld staat stil tijdens het afstemmen, schuift pas mee bij de rand), regel voor regel, voor het WATERVAL-venster.

Rekent alleen zolang het venster open staat (het paneel vraagt steeds nieuwe regels op;
komt er 3 s geen vraag, dan stopt het rekenen vanzelf).
Niveaus in dB t.o.v. de ingang (de RF-versterking is eraf gerekend), zodat de kleuren niet
verspringen als de versterkingsautomaat de RF-gain verandert.
"""
import base64
import threading
import time

import numpy as np

BREEDTES = [10_000, 25_000, 50_000, 100_000, 200_000, 500_000, 1_000_000]   # span in Hz
PUNTEN = 800              # pixels (frequentiepunten) per regel
REGELS_PER_S = 8          # ongeveer zoveel regels per seconde
BUFFER = 400              # zoveel regels houden we vast (±50 s)


def standaard_breedte(mode, f):
    if mode == "WFM":
        return 1_000_000
    if mode == "FM":
        return 200_000
    return 100_000 if f < 30_000_000 else 50_000


class Waterval:
    def __init__(self, fs):
        self.fs = fs
        self.lock = threading.Lock()
        self.t_vraag = 0.0          # laatste keer dat het venster om regels vroeg
        self.breedte = None         # None = automatisch per mode
        self.regels = []            # (volgnummer, bytes)
        self.volg = 0
        self.f = 0
        self.span = 100_000
        self.mode = ""
        self._acc = None            # opgetelde vermogensspectra voor de lopende regel
        self._n_acc = 0
        self._rest = np.zeros(0, np.complex64)
        self._t_regel = 0.0
        self._sleutel = None
        self._mode = None
        self._midden = 0
        self._dongle = None

    @property
    def aan(self):
        return time.time() - self.t_vraag < 3.0

    def zoom(self, richting):
        with self.lock:
            huidig = self.breedte or self.span
            i = min(range(len(BREEDTES)), key=lambda k: abs(BREEDTES[k] - huidig))
            i = min(max(i + richting, 0), len(BREEDTES) - 1)
            self.breedte = BREEDTES[i]

    def voed(self, raw_u8, f, offset_hz, mode, rf_db):
        """raw_u8: uint8 IQ (zoals van de dongle); f: afgestemde frequentie; offset_hz: f - middenfrequentie dongle."""
        if not self.aan or mode == "DAB":
            self._acc = None
            self._rest = np.zeros(0, np.complex64)
            return
        if mode != self._mode:                # andere mode: breedte weer automatisch
            self._mode = mode
            self.breedte = None
        span = self.breedte or standaard_breedte(mode, f)
        span = min(span, self.fs * 0.9)
        # FFT-lengte zo dat de resolutie ±span/PUNTEN is (macht van 2, 1k-128k)
        n = int(2 ** np.ceil(np.log2(max(self.fs / (span / PUNTEN), 1024))))
        n = min(n, 131072)
        hc = f - offset_hz                     # middenfrequentie van de dongle
        # Beeld blijft stilstaan zolang je binnen het middelste stuk afstemt (dan loopt alleen de rode
        # lijn mee en blijft de geschiedenis staan). Pas als je dicht bij de rand komt, schuift het beeld
        # mee: de oude regels schuiven dan opzij in plaats van te verdwijnen.
        if (span, mode) != self._sleutel:      # andere breedte of mode: opnieuw beginnen
            self._sleutel = (span, mode)
            self._midden = f
            with self.lock:
                self.regels = []
        elif (abs(f - self._midden) > 0.4 * span
              or abs(self._midden - hc) + span / 2 > self.fs * 0.48):
            schuif = int(round((f - self._midden) / span * PUNTEN))
            self._midden = f
            with self.lock:
                if abs(schuif) >= PUNTEN:
                    self.regels = []
                elif schuif:
                    nieuw = []
                    for v, r in self.regels:
                        a = np.frombuffer(r, np.uint8)
                        b = np.zeros_like(a)
                        if schuif > 0:
                            b[:-schuif] = a[schuif:]
                        else:
                            b[-schuif:] = a[:schuif]
                        nieuw.append((v, b.tobytes()))
                    self.regels = nieuw
        if (hc, n) != self._dongle:            # dongle anders afgestemd: lopende sommen weggooien
            self._dongle = (hc, n)
            self._acc = None
            self._n_acc = 0
            self._rest = np.zeros(0, np.complex64)
        x = raw_u8.astype(np.float32)
        x = (x - 127.4) / 128.0
        iq = (x[0::2] + 1j * x[1::2]).astype(np.complex64)
        iq = np.concatenate((self._rest, iq))
        venster = np.hanning(n).astype(np.float32)
        stap = n // 2                          # 50% overlap
        k = 0
        while k + n <= len(iq):
            P = np.abs(np.fft.fft(iq[k:k + n] * venster)) ** 2
            self._acc = P if self._acc is None else self._acc + P
            self._n_acc += 1
            k += stap
        self._rest = iq[k:]
        nu = time.time()
        if self._acc is None or nu - self._t_regel < 1.0 / REGELS_PER_S:
            return
        self._t_regel = nu
        P = np.fft.fftshift(self._acc / self._n_acc)
        self._acc = None
        self._n_acc = 0
        fr = (np.arange(n) - n // 2) * (self.fs / n)          # t.o.v. middenfrequentie dongle
        # PUNTEN gelijke stukken rond de afgestemde frequentie; per stuk het hoogste punt
        # (dan valt een smalle draaggolf nooit tussen twee pixels in)
        randen = (self._midden - hc) + np.linspace(-span / 2, span / 2, PUNTEN + 1)
        idx = np.clip(np.searchsorted(fr, randen), 0, n - 1)
        lijn = np.empty(PUNTEN, np.float64)
        for i in range(PUNTEN):
            a, b = idx[i], max(idx[i + 1], idx[i] + 1)
            lijn[i] = P[a:b].max()
        norm = float(np.sum(venster ** 2))
        db = 10 * np.log10(lijn / norm + 1e-20) - rf_db
        b = np.clip(np.round((db + 140.0) / 0.75), 0, 255).astype(np.uint8)  # 0,75 dB per stap, -140..+51 (oud -32,5 was te laag: sterke FM-zenders liepen vol)
        with self.lock:
            self.volg += 1
            self.regels.append((self.volg, b.tobytes()))
            if len(self.regels) > BUFFER:
                del self.regels[:len(self.regels) - BUFFER]
            self.f, self.span, self.mode = self._midden, span, mode   # f = midden van het beeld

    def vraag(self, na):
        """Voor het paneel: nieuwe regels na volgnummer `na` (base64), plus frequentie en breedte."""
        self.t_vraag = time.time()
        with self.lock:
            nieuw = [(v, base64.b64encode(r).decode()) for v, r in self.regels if v > na]
            if na <= 0:
                nieuw = nieuw[-BUFFER:]
            return {"f": self.f, "span": self.span, "mode": self.mode, "punten": PUNTEN,
                    "auto": self.breedte is None, "regels": nieuw}
