"""SSTV-decoder voor Robot 36 (zoals het ISS uitzendt bij ARISS-SSTV), zonder MMSSTV.

Robot 36 in het kort (per beeld 240 regels van 320 punten, ± 36 s):
  - VIS-code vooraf: 1900 Hz 300 ms, 1200 Hz 10 ms, 1900 Hz 300 ms, startbit 1200 Hz 30 ms,
    7 bits (1100 Hz = 1, 1300 Hz = 0, laagste eerst) + pariteit, stopbit 1200 Hz, elk 30 ms. Code 8 = Robot 36.
  - elke regel 150 ms: sync 1200 Hz 9 ms · 1500 Hz 3 ms · helderheid (Y) 88 ms ·
    scheiding 4,5 ms (1500 Hz = R-Y volgt, 2300 Hz = B-Y volgt) · 1900 Hz 1,5 ms · kleur 44 ms.
    De kleur wisselt per regel: even regels R-Y, oneven regels B-Y; twee regels delen hun kleur.
  - 1500 Hz = zwart, 2300 Hz = wit.

De decoder krijgt het FM-gedemoduleerde geluid (48 kHz), bepaalt per moment de toonhoogte en
zoekt de VIS-code of (als die gemist is, bijv. halverwege een overkomst) een reeks syncpulsen.
Elke regel wordt op de syncpuls gelegd; een rechte lijn door de gevonden pulsen houdt het beeld
recht, ook als een paar pulsen in de ruis verdwijnen.

Zakt het signaal weg, dan leest de decoder gewoon door op de berekende regelduur (1.16.23-ISS2): komt
het ISS terug, dan loopt het beeld verder op de goede plek. Aan het eind wordt het hele beeld nog een
keer gelezen met alle gevonden syncpulsen samen.
"""
import os
import struct
import time
import zlib

import numpy as np
from scipy.signal import butter, firwin, lfilter, lfilter_zi

FA = 48_000
FS = 12_000                       # toonhoogte wordt bepaald op 12 kHz
DEC = FA // FS
MID = 1700.0                      # midden van de SSTV-tonen
B, H = 320, 240
MS = FS / 1000.0
REGEL = 150.0                     # ms per regel
VIS_ROBOT36 = 8
GEEN_SYNC_STOP = 20               # zoveel regels achter elkaar geen syncpuls (3 s) = signaal (even) weg
MIN_SYNCS = 8                     # minder gevonden syncpulsen = geen echt beeld, niet bewaren
KLOK_PPM = 100.0                  # zoveel wijkt de klok van een dongle/zender gewoonlijk hooguit af
VIS_NAMEN = {8: "Robot 36", 12: "Robot 72", 44: "Martin 1", 40: "Martin 2", 60: "Scottie 1", 56: "Scottie 2",
             76: "Scottie DX", 93: "PD 50", 99: "PD 90", 95: "PD 120", 98: "PD 160", 96: "PD 180", 97: "PD 240"}


# ---------------------------------------------------------------- PNG zonder extra pakketten
def png(rgb):
    """uint8-array (h, b, 3) → PNG-bytes."""
    h, b, _ = rgb.shape
    rauw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def blok(soort, data):
        return struct.pack(">I", len(data)) + soort + data + struct.pack(">I", zlib.crc32(soort + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + blok(b"IHDR", struct.pack(">IIBBBBB", b, h, 8, 2, 0, 0, 0)) +
            blok(b"IDAT", zlib.compress(rauw, 6)) + blok(b"IEND", b""))


def naar_rgb(y, ry, by):
    """Robot 36-kleuren (0..255, zoals slowrx/MMSSTV) → RGB."""
    y = y.astype(np.float32)
    ry = ry.astype(np.float32) - 128.0
    by = by.astype(np.float32) - 128.0
    r = y + 1.40 * ry
    g = y - 0.71 * ry - 0.33 * by
    b = y + 1.78 * by
    return np.clip(np.stack((r, g, b), -1), 0, 255).astype(np.uint8)


def van_rgb(rgb):
    """RGB → Y, R-Y, B-Y (0..255), de omgekeerde van naar_rgb."""
    r, g, b = (rgb[..., i].astype(np.float32) for i in range(3))
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return y, np.clip((r - y) / 1.40 + 128, 0, 255), np.clip((b - y) / 1.78 + 128, 0, 255)


# ---------------------------------------------------------------- testgeluid
def testbeeld():
    """Testbeeld 320×240: kleurbalken, grijstrap, een cirkel en ruitjes (om scheefstand te zien)."""
    img = np.zeros((H, B, 3), np.uint8)
    balk = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0), (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]
    for i, k in enumerate(balk):
        img[:100, i * 40:(i + 1) * 40] = k
    for i in range(16):
        img[100:140, i * 20:(i + 1) * 20] = i * 17
    yy, xx = np.mgrid[140:240, 0:B]
    img[140:240] = np.where((((yy // 10) + (xx // 10)) % 2 == 0)[..., None], (40, 40, 160), (230, 230, 230))
    yy, xx = np.mgrid[0:H, 0:B]
    cirkel = np.abs(np.hypot(yy - 170, xx - 160) - 45) < 4
    img[cirkel] = (255, 64, 0)
    return img


def maak_robot36(rgb, fa=FA, vis=True, stilte_ms=500):
    """Robot 36-geluid (float32, ± 0,5) van een beeld 320×240. Met fase-doorlopende tonen."""
    y, ry, by = van_rgb(rgb)
    delen = []                                   # (frequentie-array of getal, duur ms)

    def toon(f, ms):
        delen.append((f, ms))

    def pixels(rij, ms):
        delen.append((1500.0 + rij.astype(np.float64) / 255.0 * 800.0, ms))

    toon(0, stilte_ms)
    if vis:
        toon(1900, 300); toon(1200, 10); toon(1900, 300); toon(1200, 30)
        code = VIS_ROBOT36
        par = 0
        for i in range(7):
            bit = (code >> i) & 1
            par ^= bit
            toon(1100 if bit else 1300, 30)
        toon(1100 if par else 1300, 30)
        toon(1200, 30)
    for n in range(H):
        toon(1200, 9); toon(1500, 3)
        pixels(y[n], 88)
        if n % 2 == 0:
            toon(1500, 4.5); toon(1900, 1.5)
            pixels((ry[n] + ry[min(n + 1, H - 1)]) / 2, 44)
        else:
            toon(2300, 4.5); toon(1900, 1.5)
            pixels((by[n - 1] + by[n]) / 2, 44)
    toon(0, stilte_ms)
    # frequentie per monster
    f_mon = []
    t_acc = 0.0
    n_acc = 0
    for f, ms in delen:
        t_acc += ms * fa / 1000.0
        n = int(round(t_acc)) - n_acc
        n_acc += n
        if np.isscalar(f):
            f_mon.append(np.full(n, float(f)))
        else:
            x = (np.arange(n) + 0.5) * len(f) / n
            f_mon.append(f[np.minimum(x.astype(int), len(f) - 1)])
    f = np.concatenate(f_mon)
    aan = f > 0
    fase = np.cumsum(2 * np.pi * f / fa)
    return (0.5 * np.sin(fase) * aan).astype(np.float32)


# ---------------------------------------------------------------- decoder
class Robot36Decoder:
    def __init__(self, map_beelden=None, voorvoegsel="ISS"):
        self.map = map_beelden
        self.voorvoegsel = voorvoegsel
        self.lp_b = firwin(127, 1150.0, fs=FA).astype(np.float64)
        self.hp_b, self.hp_a = butter(2, 500.0, "highpass", fs=FA)   # gelijkspanning (draaggolf naast het kanaal) weg
        self.bewaard = []                         # paden van bewaarde plaatjes (deze sessie)
        self.reset()

    def reset(self):
        """Alles opnieuw (ander station). Een half beeld wordt nog bewaard als het groot genoeg is."""
        if getattr(self, "toestand", "") == "beeld":
            self._klaar(onvolledig=True)
        self.zi = np.zeros(len(self.lp_b) - 1, np.complex128)
        self.zi_hp = lfilter_zi(self.hp_b, self.hp_a) * 0.0
        self.mix_fase = 0.0
        self.rest = np.zeros(0, np.complex128)
        self.vorige = np.complex128(1)
        self.f = np.zeros(0, np.float32)          # toonhoogte (Hz) op 12 kHz
        self.amp = np.zeros(0, np.float32)
        self.basis = 0                            # absolute index van self.f[0]
        self.zoek = 0                             # absolute index: vanaf hier VIS/sync zoeken
        self.zoek_v = self.zoek_s = 0             # hoe ver het zoeken naar VIS / syncpulsen al is
        self.toestand = "zoek"
        self.beeld = None
        self.regel = 0
        self.syncs = []                           # (regel, absolute positie) gevonden syncpulsen
        self.t0 = 0.0
        self.periode = REGEL * MS
        self.vis_tekst = ""
        self.begin_tijd = 0.0
        self._png = None
        self._png_regel = -1

    def wis(self):
        """Klik op de regel: alleen het getoonde beeld weg (niet de bewaarde bestanden)."""
        if self.toestand != "beeld":
            self.beeld = None
            self._png = None
            self.vis_tekst = ""

    # ---- voeden
    def voed(self, geluid):
        """geluid: float-array op 48 kHz (FM-demodulator, schaal maakt niet uit)."""
        x = np.asarray(geluid, np.float64)
        if len(x) == 0:
            return
        x, self.zi_hp = lfilter(self.hp_b, self.hp_a, x, zi=self.zi_hp)
        n = np.arange(len(x))
        w = -2 * np.pi * MID / FA
        z = x * np.exp(1j * (self.mix_fase + w * n))
        self.mix_fase = float((self.mix_fase + w * len(x)) % (2 * np.pi))
        z, self.zi = lfilter(self.lp_b, [1.0], z, zi=self.zi)
        z = np.concatenate((self.rest, z))
        k = len(z) // DEC * DEC
        self.rest = z[k:]
        z = z[:k:DEC]
        if len(z) == 0:
            return
        zz = np.concatenate(([self.vorige], z))
        self.vorige = z[-1]
        d = np.angle(zz[1:] * np.conj(zz[:-1]))
        f = (MID + d * FS / (2 * np.pi)).astype(np.float32)
        # een beetje gladstrijken (3 monsters = 0,25 ms, korter dan een beeldpunt)
        self.f = np.concatenate((self.f, f))
        self.amp = np.concatenate((self.amp, np.abs(z).astype(np.float32)))
        self._werk()
        self._snoei()

    def _snoei(self):
        # tijdens een beeld alles bewaren (36 s, ± 2 MB): aan het eind wordt het opnieuw gelezen
        houd = (int(self._regel_pos(0)) if self.toestand == "beeld" else min(self.zoek_v, self.zoek_s)) - int(2 * FS)
        weg = houd - self.basis
        if weg > FS:
            self.f = self.f[weg:]
            self.amp = self.amp[weg:]
            self.basis += weg

    @property
    def eind(self):
        return self.basis + len(self.f)

    def _gem(self, a, b):
        """Gemiddelde toonhoogte tussen absolute monsters a en b."""
        i, j = int(a) - self.basis, int(b) - self.basis
        i, j = max(i, 0), min(j, len(self.f))
        if j <= i:
            return 0.0
        return float(np.median(self.f[i:j]))

    # ---- zoeken naar een nieuw beeld
    def _werk(self):
        if self.toestand == "zoek":
            if not self._zoek_vis():
                self._zoek_syncs()
        if self.toestand == "beeld":
            while self.toestand == "beeld" and self._regel_pos(self.regel) + (REGEL + 6) * MS < self.eind:
                self._lees_regel()
            if self.toestand == "beeld" and self._signaal_zwak():
                self._zoek_vis()                   # begint er intussen een nieuw beeld (VIS)? Dan dat volgen

    def _zoek_vis(self):
        """VIS: 1900 (300 ms) · 1200 (10 ms) · 1900 (300 ms) · 1200 (30 ms) · 8 bits · 1200. True = gevonden."""
        nodig = int(640 * MS)
        self.zoek_v = max(self.zoek_v, self.zoek)
        if self.eind - self.zoek_v < nodig + int(320 * MS):
            return False
        f = self.f
        # gladgestreken toonhoogte, dan zoeken naar de overgang 1900 → 1200 (de korte "break")
        start = max(self.zoek_v, self.basis + int(300 * MS)) - self.basis
        stop = len(f) - nodig
        if stop <= start:
            return False
        k = int(10 * MS)
        c = np.concatenate(([0.0], np.cumsum(f.astype(np.float64))))
        gem10 = (c[k:] - c[:-k]) / k                      # gemiddelde over 10 ms, vanaf elk monster
        stap = int(MS)
        for i in range(start, stop, stap):
            if not (1100 < gem10[i] < 1300):
                continue
            # rond de break: eerst 1900, daarna 1900
            voor = gem10[i - int(100 * MS)] if i >= int(100 * MS) else 0
            if not (1800 < voor < 2000):
                continue
            # nauwkeurig begin van de break
            j = i
            while j > i - stap * 2 and j > 0 and gem10[j - 1] < 1550:
                j -= 1
            na = self._gem(self.basis + j + int(40 * MS), self.basis + j + int(300 * MS))
            if not (1800 < na < 2000):
                continue
            sb = self.basis + j + int(310 * MS)              # startbit
            if not (1100 < self._gem(sb + 5 * MS, sb + 25 * MS) < 1300):
                continue
            bits = []
            for b in range(8):
                a = sb + (30 + 30 * b) * MS
                g = self._gem(a + 5 * MS, a + 25 * MS)
                bits.append(1 if g < 1200 else 0)
            code = sum(bits[b] << b for b in range(7))
            par_ok = (sum(bits[:7]) % 2) == bits[7]
            self.zoek_v = int(sb + 300 * MS)
            if not par_ok:
                continue
            naam = VIS_NAMEN.get(code, f"VIS {code}")
            if code != VIS_ROBOT36:
                self.vis_tekst = naam
                print(f"SSTV: {naam} gehoord – alleen Robot 36 wordt gedecodeerd", flush=True)
                return False
            if self.toestand == "beeld":
                self._klaar(tot=self._regel_op(sb - 610 * MS))      # het vorige beeld afronden
            self._begin(sb + 300 * MS, "VIS")
            return True
        self.zoek_v = self.basis + stop
        return False

    def _sync_op(self, pos):
        """Hoe goed lijkt het stuk vanaf pos op een syncpuls (1200 Hz 9 ms, dan 1500 Hz 3 ms)? 0 = perfect."""
        a = self._gem(pos + 1 * MS, pos + 8 * MS)
        b = self._gem(pos + 9.5 * MS, pos + 11.5 * MS)
        return abs(a - 1200) + 0.5 * abs(b - 1500)

    def _flank(self, pos):
        """Precieze plek van de syncpuls: neergaande flank naar 1200 Hz met 7,5-10,5 ms later de
        opgaande flank; het midden daartussen min 4,5 ms. De kandidaat het dichtst bij pos; None = geen."""
        i0 = int(pos) - self.basis
        a, b = i0 - int(6 * MS), i0 + int(22 * MS)
        if a < 1 or b >= len(self.f):
            return None
        seg = self.f[a:b] < 1350
        neer = np.flatnonzero(~seg[:-1] & seg[1:]) + 1
        op = np.flatnonzero(seg[:-1] & ~seg[1:]) + 1
        beste = None
        for n_ in neer:
            o_ = op[(op > n_ + 7.5 * MS) & (op < n_ + 10.5 * MS)]
            if len(o_) == 0:
                continue
            # tussen de flanken moet het vrijwel helemaal laag zijn
            if seg[n_:o_[0]].mean() < 0.9:
                continue
            p = self.basis + a + (n_ + o_[0]) / 2.0 - 4.5 * MS
            if beste is None or abs(p - pos) < abs(beste - pos):
                beste = p
        if beste is not None and abs(beste - pos) > 4.5 * MS:
            return None
        return beste

    def _zoek_syncs(self):
        """Geen VIS gehoord (bijv. het ISS kwam halverwege een beeld op): 5 syncpulsen op 150 ms."""
        f = self.f
        self.zoek_s = max(self.zoek_s, self.zoek)
        if self.eind - self.zoek_s < int(5 * REGEL * MS + 50 * MS):
            return
        k = int(8 * MS)
        start = self.zoek_s - self.basis
        laag = (f < 1350).astype(np.float64)
        c = np.concatenate(([0.0], np.cumsum(laag)))
        aandeel = (c[k:] - c[:-k]) / k
        stop = len(f) - int(4 * REGEL * MS + 20 * MS)
        if stop <= start:
            return
        kand = start + np.flatnonzero(aandeel[start:stop] >= 0.85)
        verder = start
        for i in kand:
            if i < verder:
                continue
            verder = i + int(20 * MS)
            # links uitlijnen op het begin van de puls (hooguit 3 ms terug)
            j = i
            while j > i - int(3 * MS) and j > 0 and f[j - 1] < 1350:
                j -= 1
            p0 = self.basis + j
            goed = all(min(self._sync_op(p0 + n * REGEL * MS + d * MS) for d in (-1, 0, 1)) < 160 for n in range(1, 5))
            if goed and self._sync_op(p0) < 160:
                # liggen de pulsen op scheidingstonen die bij een Robot 36-regel horen?
                sep = self._gem(p0 + 101 * MS, p0 + 104 * MS)
                if abs(sep - 1500) < 200 or abs(sep - 2300) < 200:
                    oneven = abs(sep - 2300) < 200
                    self._begin(p0, "sync", regel=1 if oneven else 0)
                    print("SSTV: Robot 36 opgepikt zonder VIS (halverwege begonnen?)", flush=True)
                    return
        self.zoek_s = self.basis + stop

    def _begin(self, pos, hoe, regel=0):
        self.toestand = "beeld"
        self.t0 = float(pos) - regel * REGEL * MS
        self.periode = REGEL * MS
        self.regel = regel
        self.syncs = []
        self.y = np.zeros((H, B), np.float32)
        self.c = np.full((H, B), 128.0, np.float32)
        self.c_soort = np.full(H, -1, np.int8)            # 0 = R-Y, 1 = B-Y, -1 = nog niet
        self.beeld = np.zeros((H, B, 3), np.uint8)
        self.hoe = hoe
        self.vis_tekst = "Robot 36"
        self.begin_tijd = time.time()
        self.goede_syncs = 0
        self.geen_sync = 0
        self.herlezen = False
        self.kleur_stem = 0                       # > 0: even regels zijn R-Y (zoals het hoort)
        self._png_regel = -1

    def _signaal_zwak(self):
        """Bijna geen syncpulsen in de laatste 20 regels (af en toe lijkt ruis er toevallig op)."""
        if self.regel < GEEN_SYNC_STOP:
            return False
        return sum(1 for n, _ in self.syncs[-GEEN_SYNC_STOP:] if n >= self.regel - GEEN_SYNC_STOP) <= 5

    def _regel_op(self, pos):
        return int(min(max((pos - self.t0) / self.periode, 0), H))

    def _regel_pos(self, n):
        return self.t0 + n * self.periode

    # ---- een regel lezen
    def _lees_regel(self):
        n = self.regel
        verwacht = self._regel_pos(n)
        # syncpuls zoeken rond de verwachte plek (± 4 ms)
        beste, bp = 1e9, verwacht
        for d in np.arange(-4.0, 4.01, 0.25):
            s = self._sync_op(verwacht + d * MS)
            if s < beste:
                beste, bp = s, verwacht + d * MS
        fl = self._flank(verwacht) if beste < 160 else None
        if fl is not None:
            bp = fl
            self.syncs.append((n, bp))
            self.goede_syncs += 1
            self.geen_sync = 0
            self._pas_aan()
        else:
            self.geen_sync += 1
        if len(self.syncs) == MIN_SYNCS and not self.herlezen:
            self.herlezen = True                   # eerste regels opnieuw, nu met de goede regelduur
            for q in range(n):
                self._inhoud(q)
        self._inhoud(n, stem=True)
        self.regel += 1
        if self.geen_sync >= GEEN_SYNC_STOP and self.goede_syncs < MIN_SYNCS and self.hoe != "VIS":
            self._klaar()                          # toch geen beeld (ruis leek op syncpulsen): verder zoeken
            return
        if self.regel >= H:
            self._klaar()

    def _inhoud(self, n, stem=False):
        """Beeldpunten van regel n lezen (op de plek die de syncpulsen aangeven)."""
        p = self._regel_pos(n)
        # helderheid
        t = p + (12.0 + (np.arange(B) + 0.5) * 88.0 / B) * MS
        self.y[n] = self._waarden(t)
        # welke kleur: even regels R-Y, oneven B-Y. Alleen als de scheidingstonen van het hele beeld samen
        # het omgekeerde zeggen (verkeerd begonnen zonder VIS) andersom; één regel met ruis telt zo niet
        if stem:
            sep = self._gem(p + 100.5 * MS, p + 104 * MS)
            if abs(sep - 1500) < 250 or abs(sep - 2300) < 250:
                self.kleur_stem += 1 if (sep < 1900) == (n % 2 == 0) else -1
        soort = n % 2 if self.kleur_stem >= 0 else 1 - n % 2
        t = p + (106.0 + (np.arange(B) + 0.5) * 44.0 / B) * MS
        c = self._waarden(t)
        c[-3:] = c[-4]                         # laatste puntjes lopen al in de volgende syncpuls
        self.c[n] = c
        self.c_soort[n] = soort
        self._teken(n)

    def _waarden(self, t):
        i = np.asarray(t, np.float64) - self.basis
        a = max(int(i[0]) - 4, 0)                 # alleen het stukje van deze regel (de buffer is lang)
        g = self.f[a:int(i[-1]) + 6]
        if len(g) < 2:
            return np.zeros(len(i))
        i = i - a
        x = np.arange(len(g))
        # gemiddelde over een beeldpunt (≈ 3 monsters)
        f2 = (np.interp(i - 1, x, g) + np.interp(i, x, g) + np.interp(i + 1, x, g)) / 3
        return np.clip((f2 - 1500.0) / 800.0 * 255.0, 0, 255)

    def _pas_aan(self, alles=False):
        """Rechte lijn door de gevonden syncpulsen: begin en regelduur. Uitschieters (ruis die op een
        syncpuls lijkt) tellen niet. Met weinig pulsen blijft de regelduur dicht bij de nominale: anders
        loopt het beeld tijdens een wegval van het signaal weg."""
        s = self.syncs if alles else self.syncs[-80:]
        if len(s) < 6:
            if len(s) >= 1:
                n, p = s[-1]
                # alleen verschuiven, regelduur nog nominaal
                fout = p - self._regel_pos(n)
                self.t0 += 0.5 * fout
            return
        nom = REGEL * MS
        n = np.array([a for a, _ in s], np.float64)
        p = np.array([b for _, b in s], np.float64) - n * nom     # afwijking van de nominale regelduur
        a, b = 0.0, float(np.median(p))
        w0 = (0.3 * MS / (nom * KLOK_PPM * 1e-6)) ** 2            # gewicht van "de klok klopt ongeveer"
        for grens in (3.0, 2.0, 1.5, 1.0):
            goed = np.abs(p - (a * n + b)) < grens * MS
            if goed.sum() < 4:
                break
            nm, pm = n[goed].mean(), p[goed].mean()
            dn = n[goed] - nm
            a = float((dn * (p[goed] - pm)).sum() / ((dn ** 2).sum() + w0))
            a = min(max(a, -0.002 * nom), 0.002 * nom)            # hooguit ± 2000 ppm
            b = float(pm - a * nm)
        self.periode, self.t0 = nom + a, b

    def _teken(self, n):
        """Regel n (en zijn partner) in RGB omzetten."""
        paar = n - (n % 2)
        for r in (paar, paar + 1):
            if r >= H or (r > n):
                continue
            ry = by = None
            for q in (paar, paar + 1):
                if q <= n and self.c_soort[q] == 0:
                    ry = self.c[q]
                if q <= n and self.c_soort[q] == 1:
                    by = self.c[q]
            if ry is None:
                ry = self._vorige_kleur(paar, 0)
            if by is None:
                by = self._vorige_kleur(paar, 1)
            self.beeld[r] = naar_rgb(self.y[r], ry, by)

    def _vorige_kleur(self, paar, soort):
        for q in range(paar - 1, max(paar - 4, -1), -1):
            if self.c_soort[q] == soort:
                return self.c[q]
        return np.full(B, 128.0, np.float32)

    def _klaar(self, onvolledig=False, tot=None):
        """Beeld afronden. tot = tot hier hoort het bij dit beeld (er begon al een nieuw)."""
        regels = self.regel if tot is None else min(self.regel, tot)
        laatste = self.syncs[-1][0] if self.syncs else 0
        if self.hoe != "VIS":
            regels = min(regels, laatste + 2)      # zonder VIS weten we niet waar het beeld eindigt: na de laatste sync
        self.toestand = "zoek"
        self.zoek = int(self._regel_pos(regels)) if regels else self.zoek
        if regels < 40 or self.goede_syncs < MIN_SYNCS:
            print(f"SSTV: beeld afgebroken na {regels} regels – niet bewaard", flush=True)
            return
        self._pas_aan(alles=True)                  # alles nog een keer lezen, met alle syncpulsen samen
        self.beeld[:] = 0
        for q in range(regels):
            self._inhoud(q)
        self.regel = regels
        self._png = None
        self._png_regel = regels
        if regels < H or laatste < H - GEEN_SYNC_STOP:
            onvolledig = True
        pad = None
        if self.map:
            try:
                os.makedirs(self.map, exist_ok=True)
                naam = self.voorvoegsel + "_" + time.strftime("%Y-%m-%d_%H%M%S", time.localtime(self.begin_tijd))
                if onvolledig or regels < H:
                    naam += "_deel"
                pad = os.path.join(self.map, naam + ".png")
                k = 2
                while os.path.exists(pad):
                    pad = os.path.join(self.map, f"{naam}_{k}.png")
                    k += 1
                with open(pad, "wb") as fh:
                    fh.write(png(self.beeld))
                self.bewaard.append(pad)
            except OSError as e:
                print("SSTV: bewaren mislukt:", e, flush=True)
        print(f"SSTV: beeld klaar ({regels} regels, {self.goede_syncs} syncpulsen)" + (f" → {pad}" if pad else ""), flush=True)

    # ---- voor het paneel
    def png_nu(self):
        if self.beeld is None:
            return None
        if self._png is None or self._png_regel != self.regel:
            self._png = png(self.beeld)
            self._png_regel = self.regel
        return self._png

    def info(self):
        return {
            "bezig": self.toestand == "beeld",
            "regel": self.regel if self.toestand == "beeld" else (H if self.beeld is not None else 0),
            "regels": H,
            "soort": self.vis_tekst,
            "beeld": self.beeld is not None,
            "versie": self._png_regel if self.toestand != "beeld" else self.regel,
            "bewaard": len(self.bewaard),
            "laatste": os.path.basename(self.bewaard[-1]) if self.bewaard else "",
            "sync": round(100.0 * self.goede_syncs / max(1, self.regel)) if self.toestand == "beeld" else None,
        }
