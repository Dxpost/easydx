"""AIS-decoder: schepen met naam, positie, koers en snelheid (marifoon, AIS 1 = 161,975 MHz, AIS 2 = 162,025 MHz).

AIS (ITU-R M.1371): elk schip zendt om de paar seconden een kort digitaal pakketje uit.
  - GMSK, 9600 bit/s, zwaai ± 2,4 kHz; bij 48 kHz precies 5 monsters per bit;
  - NRZI: een 0 = de toon wisselt, een 1 = de toon blijft;
  - HDLC: vlag 01111110, na vijf enen een extra 0 (bit-stuffing), achteraan een CRC-16;
  - in elke byte het laagste bit eerst.
Berichten die we lezen: 1/2/3 (positie klasse A), 5 (naam, roepnaam, soort, bestemming),
18/19 (positie klasse B, pleziervaart), 24 (naam klasse B), 21 (boei/baken), 4 (walstation).

De decoder werkt op het brede signaal (48 kHz complex, vóór het kanaalfilter van de ontvanger),
met een eigen filter, zodat de FILTER-knop er niet toe doet. Alle 5 bitfasen worden geprobeerd;
alleen pakketjes met een kloppende CRC tellen (liever niets dan een verkeerd schip).
"""
import math
import os
import time

import numpy as np
from scipy.signal import firwin, lfilter

import paden

FA = 48_000
SPB = 5                                  # monsters per bit
AIS1, AIS2 = 161_975_000, 162_025_000
LOGMAP = os.path.join(paden.BASIS, "aislog")
VLAG = np.array([0, 1, 1, 1, 1, 1, 1, 0], np.int8)

SOORT = {20: "WIG", 30: "visserij", 31: "sleepboot", 32: "sleepboot", 33: "baggeraar", 34: "duikschip",
         35: "marine", 36: "zeiljacht", 37: "plezierjacht", 50: "loodsboot", 51: "reddingsboot (SAR)",
         52: "sleepboot", 53: "havendienst", 55: "politie", 58: "ambulance"}
SOORT_EN = {"WIG": "WIG", "visserij": "fishing", "sleepboot": "tug", "baggeraar": "dredger", "duikschip": "diving",
            "marine": "military", "zeiljacht": "sailing yacht", "plezierjacht": "pleasure craft", "loodsboot": "pilot",
            "reddingsboot (SAR)": "SAR", "havendienst": "port tender", "politie": "law enforcement",
            "ambulance": "medical", "passagiersschip": "passenger", "vrachtschip": "cargo", "tanker": "tanker",
            "snel vaartuig": "high speed craft", "boei/baken": "aid to navigation", "walstation": "base station"}


def soort_naam(t):
    if t in SOORT:
        return SOORT[t]
    if 40 <= t <= 49:
        return "snel vaartuig"
    if 60 <= t <= 69:
        return "passagiersschip"
    if 70 <= t <= 79:
        return "vrachtschip"
    if 80 <= t <= 89:
        return "tanker"
    return ""


# ---------------------------------------------------------------- CRC (HDLC / X.25)
def _crc_tabel():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
        t.append(c)
    return t


_CRC = _crc_tabel()


def crc16(data):
    c = 0xFFFF
    for b in data:
        c = (c >> 8) ^ _CRC[(c ^ b) & 0xFF]
    return c ^ 0xFFFF


# ---------------------------------------------------------------- velden uit het bericht
class _Bits:
    def __init__(self, data):
        self.s = "".join(f"{b:08b}" for b in data)      # elke byte hoogste bit eerst = AIS-volgorde

    def u(self, start, n):
        d = self.s[start:start + n]
        return int(d, 2) if len(d) == n else None

    def i(self, start, n):
        v = self.u(start, n)
        if v is None:
            return None
        return v - (1 << n) if v & (1 << (n - 1)) else v

    def tekst(self, start, n):
        uit = []
        for k in range(start, start + n, 6):
            v = self.u(k, 6)
            if v is None:
                break
            uit.append(chr(v + 64) if v < 32 else chr(v))
        return "".join(uit).replace("@", " ").strip()

    def __len__(self):
        return len(self.s)


def _positie(b, lon_s, lat_s):
    lon, lat = b.i(lon_s, 28), b.i(lat_s, 27)
    if lon is None or lat is None:
        return None, None
    lon, lat = lon / 600000.0, lat / 600000.0
    if abs(lon) > 180 or abs(lat) > 90:                  # 181° / 91° = onbekend
        return None, None
    return lat, lon


def ontleed(data):
    """Bytes (zonder CRC) -> dict met de velden, of None."""
    b = _Bits(data)
    if len(b) < 38:
        return None
    t, mmsi = b.u(0, 6), b.u(8, 30)
    m = {"type": t, "mmsi": f"{mmsi:09d}"}
    if t in (1, 2, 3) and len(b) >= 168:
        sog, cog, hdg = b.u(50, 10), b.u(116, 12), b.u(128, 9)
        m.update(nav=b.u(38, 4), sog=None if sog == 1023 else sog / 10, cog=None if cog >= 3600 else cog / 10,
                 hdg=None if hdg == 511 else hdg)
        m["lat"], m["lon"] = _positie(b, 61, 89)
    elif t == 18 and len(b) >= 168:
        sog, cog = b.u(46, 10), b.u(112, 12)
        m.update(sog=None if sog == 1023 else sog / 10, cog=None if cog >= 3600 else cog / 10)
        m["lat"], m["lon"] = _positie(b, 57, 85)
    elif t == 19 and len(b) >= 312:
        sog, cog = b.u(46, 10), b.u(112, 12)
        m.update(sog=None if sog == 1023 else sog / 10, cog=None if cog >= 3600 else cog / 10,
                 naam=b.tekst(143, 120), soort=b.u(263, 8))
        m["lat"], m["lon"] = _positie(b, 57, 85)
    elif t == 5 and len(b) >= 420:
        m.update(roepnaam=b.tekst(70, 42), naam=b.tekst(112, 120), soort=b.u(232, 8),
                 bestemming=b.tekst(302, 120))
    elif t == 24 and len(b) >= 160:
        if b.u(38, 2) == 0:
            m["naam"] = b.tekst(40, 120)
        else:
            m.update(soort=b.u(40, 8), roepnaam=b.tekst(90, 42))
    elif t == 21 and len(b) >= 272:
        m.update(naam=b.tekst(43, 120), soort_tekst="boei/baken")
        m["lat"], m["lon"] = _positie(b, 164, 192)
    elif t == 4 and len(b) >= 168:
        m["soort_tekst"] = "walstation"
        m["lat"], m["lon"] = _positie(b, 79, 107)
    elif t not in range(1, 28):
        return None
    return m


# ---------------------------------------------------------------- zender (demo en test)
def maak_bericht(velden):
    """Bitreeks (hoogste bit eerst) van een eenvoudig AIS-bericht 1 of 5 of 18 (voor demo en test)."""
    def u(v, n):
        return format(v & ((1 << n) - 1), f"0{n}b")

    def tekst(s, n):
        s = (s.upper() + "@" * (n // 6))[: n // 6]
        return "".join(u((ord(c) - 64) if ord(c) >= 64 else ord(c), 6) for c in s)
    t = velden["type"]
    s = u(t, 6) + u(0, 2) + u(int(velden["mmsi"]), 30)
    if t in (1, 18):
        lon, lat = int(round(velden["lon"] * 600000)), int(round(velden["lat"] * 600000))
        sog, cog = int(round(velden.get("sog", 0) * 10)), int(round(velden.get("cog", 0) * 10))
        if t == 1:
            s += u(0, 4) + u(128, 8) + u(sog, 10) + u(1, 1) + u(lon, 28) + u(lat, 27) + u(cog, 12) + u(511, 9) + u(0, 6) + u(0, 5) + u(0, 1) + u(0, 19)
        else:
            s += u(0, 8) + u(sog, 10) + u(1, 1) + u(lon, 28) + u(lat, 27) + u(cog, 12) + u(511, 9) + u(0, 6) + u(0, 2) + u(0, 7) + u(0, 20)
    elif t == 5:
        s += u(0, 2) + u(0, 30) + tekst(velden.get("roepnaam", ""), 42) + tekst(velden.get("naam", ""), 120) + u(velden.get("soort", 0), 8) + u(0, 30) + u(0, 4) + u(0, 20) + u(0, 8) + tekst(velden.get("bestemming", ""), 120) + u(0, 1) + u(0, 1)
    s += "0" * ((-len(s)) % 8)
    return s


def maak_frame_bits(berichtbits):
    """Volledige uitzending als 0/1-lijst (vóór NRZI): training 0101…, vlag, gegevens+CRC met stuffing, vlag."""
    data = bytes(int(berichtbits[i:i + 8], 2) for i in range(0, len(berichtbits), 8))
    fcs = crc16(data)
    pak = data + bytes([fcs & 0xFF, fcs >> 8])
    ruw = []
    for byte in pak:
        ruw += [(byte >> k) & 1 for k in range(8)]       # laagste bit eerst
    gevuld, enen = [], 0
    for x in ruw:
        gevuld.append(x)
        enen = enen + 1 if x else 0
        if enen == 5:
            gevuld.append(0)
            enen = 0
    v = list(VLAG)
    return [0, 1] * 12 + v + gevuld + v + [0] * 4


def nrzi(bits):
    uit, toon = [], 1
    for x in bits:
        if x == 0:
            toon ^= 1
        uit.append(toon)
    return uit


def gmsk_fase(bits, fs=FA, bt=0.4, zwaai=2400.0):
    """NRZI-tonen -> fase (radialen) per monster, GMSK met BT 0,4."""
    spb = fs // 9600 if fs % 9600 == 0 else fs / 9600
    n = int(len(bits) * spb)
    sym = np.array(bits, np.float64) * 2 - 1
    x = sym[(np.arange(n) / spb).astype(int)]
    sig = math.sqrt(math.log(2)) / (2 * math.pi * bt) * spb
    k = np.arange(-int(3 * sig) - 1, int(3 * sig) + 2)
    g = np.exp(-0.5 * (k / sig) ** 2)
    g /= g.sum()
    f = np.convolve(x, g, "same") * zwaai
    return np.cumsum(2 * np.pi * f / fs)


# ---------------------------------------------------------------- decoder
class AisDecoder:
    def __init__(self):
        self.lp = firwin(63, 7200, fs=FA).astype(np.float32)
        self.na = firwin(31, 6000, fs=FA)                # na de FM-demodulatie: ruis boven de bits eraf
        self.wis()
        self.reset()

    def reset(self):
        self.hist = np.zeros(len(self.lp) - 1, np.complex64)
        self.vorige = np.complex64(0)
        self.zi = np.zeros(len(self.na) - 1)
        self.buf = np.zeros(0, np.float32)
        self.gezien = {}                                 # pakketje (hex) -> tijd: niet dubbel tellen
        self.freq = 0

    def wis(self):
        self.schepen = {}
        self.aantal = 0
        self.laatste = None

    def voed(self, b):
        """b: 48 kHz complex (± 24 kHz rond de afgestemde frequentie)."""
        x = np.concatenate((self.hist, b.astype(np.complex64)))
        self.hist = x[-(len(self.lp) - 1):]
        y = np.convolve(x, self.lp, "valid")
        z = np.concatenate(([self.vorige], y))
        self.vorige = y[-1]
        f = np.angle(z[1:] * np.conj(z[:-1]))
        f, self.zi = lfilter(self.na, 1.0, f, zi=self.zi)
        f = f.astype(np.float32)
        self.buf = np.concatenate((self.buf, f))
        if len(self.buf) >= 4800:                        # elke 0,1 s
            try:
                self._zoek()
            except Exception as e:  # noqa: BLE001 - een fout in de decoder mag de ontvanger niet stoppen
                print("AIS-decoder:", e)
            self.buf = self.buf[-SPB * 700:]             # langste bericht (5, ±450 bits) moet erin passen

    def _zoek(self):
        v = self.buf
        # langzaam wegschuivende afstemfout eraf (glijdend gemiddelde over ± 40 bits)
        k = 200
        c = np.cumsum(np.concatenate(([0.0], v.astype(np.float64))))
        gem = (c[k:] - c[:-k]) / k
        gem = np.concatenate((np.full(k // 2, gem[0]), gem, np.full(len(v) - len(gem) - k // 2, gem[-1])))
        w = v - gem
        nu = time.time()
        self.gezien = {h: t for h, t in self.gezien.items() if nu - t < 3}
        for fase in range(SPB):
            s = w[fase + 2::SPB]                          # midden van de bit
            toon = (s > 0).astype(np.int8)
            d = (toon[1:] == toon[:-1]).astype(np.int8)   # NRZI terug: gelijk = 1
            if len(d) < 200:
                continue
            ramen = np.lib.stride_tricks.sliding_window_view(d, 8)
            vlag = np.nonzero((ramen == VLAG).all(axis=1))[0]
            for a, e in zip(vlag[:-1], vlag[1:]):
                n = e - (a + 8)
                if n < 184 or n > 1100:
                    continue
                self._pakket(d[a + 8:e])

    def _pakket(self, bits):
        uit, enen, i = [], 0, 0
        while i < len(bits):                              # bit-stuffing eruit
            x = int(bits[i])
            if enen == 5:
                if x != 0:
                    return
                enen = 0
                i += 1
                continue
            uit.append(x)
            enen = enen + 1 if x else 0
            i += 1
        if len(uit) % 8 or len(uit) < 184:
            return
        data = bytes(sum(uit[j + k] << k for k in range(8)) for j in range(0, len(uit), 8))
        if crc16(data[:-2]) != (data[-2] | data[-1] << 8):
            return
        sleutel = data.hex()
        if sleutel in self.gezien:
            return                                        # (zelfde pakketje, andere bitfase)
        self.gezien[sleutel] = time.time()
        m = ontleed(data[:-2])
        if m:
            self._nieuw(m)

    # ------------------------------------------------ bijhouden per schip
    def _nieuw(self, m):
        import zenderdb
        import atis
        nu = time.time()
        s = self.schepen.setdefault(m["mmsi"], {"mmsi": m["mmsi"], "naam": "", "roepnaam": "", "soort": "",
                                               "land": atis.mmsi_land(m["mmsi"]), "aantal": 0})
        s["aantal"] += 1
        s["t"] = nu
        s["tijd"] = time.strftime("%H:%M:%S", time.localtime(nu))
        for k in ("naam", "roepnaam", "bestemming"):
            if m.get(k):
                s[k] = m[k]
        if m.get("soort_tekst"):
            s["soort"] = m["soort_tekst"]
        elif m.get("soort"):
            s["soort"] = soort_naam(m["soort"]) or s["soort"]
        for k in ("sog", "cog"):
            if m.get(k) is not None:
                s[k] = m[k]
        if m.get("lat") is not None:
            s["lat"], s["lon"] = round(m["lat"], 5), round(m["lon"], 5)
            q = zenderdb.lees_qth()
            km, r = zenderdb.afstand_richting(q[0], q[1], m["lat"], m["lon"])
            s["km"], s["richting"] = round(km, 1), round(r)
            import dxlog
            s["windroos"] = dxlog.KOMPAS[int((r + 11.25) // 22.5) % 16]
        self.aantal += 1
        self.laatste = m["mmsi"]
        if len(self.schepen) > 300:                       # oudste eruit
            for k in sorted(self.schepen, key=lambda k: self.schepen[k]["t"])[:50]:
                del self.schepen[k]
        print("AIS:", s["mmsi"], s["naam"] or "", f"type {m['type']}",
              f"{s['km']} km" if m.get("lat") is not None else "")
        self._log(m, s, nu)

    def _log(self, m, s, nu):
        try:
            os.makedirs(LOGMAP, exist_ok=True)
            pad = os.path.join(LOGMAP, "ais_" + time.strftime("%Y-%m-%d", time.localtime(nu)) + ".csv")
            nieuw = not os.path.exists(pad)
            def k(x):
                return "" if x is None else str(x).replace(".", ",")
            regel = ";".join([time.strftime("%Y-%m-%d", time.localtime(nu)), s["tijd"], s["mmsi"], s["naam"],
                              s["roepnaam"], s["soort"], s["land"], str(m["type"]), k(m.get("lat")), k(m.get("lon")),
                              k(m.get("sog")), k(m.get("cog")), k(s.get("km") if m.get("lat") is not None else None),
                              k(s.get("richting") if m.get("lat") is not None else None), s.get("bestemming", "")])
            with open(pad, "a", encoding="utf-8-sig" if nieuw else "utf-8") as fh:
                if nieuw:
                    fh.write("datum;tijd;mmsi;naam;roepnaam;soort;land;bericht;breedte;lengte;knopen;koers;km;richting;bestemming\n")
                fh.write(regel + "\n")
        except OSError:
            pass

    def info(self):
        nu = time.time()
        lijst = sorted(self.schepen.values(), key=lambda s: -s["t"])[:15]
        return {"schepen": [dict({k: v for k, v in s.items() if k != "t"}, geleden=round(nu - s["t"])) for s in lijst],
                "aantal": self.aantal, "n": len(self.schepen)}
