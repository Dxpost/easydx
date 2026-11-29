"""
DAB/DAB+-ontvanger voor EasyDX (mode I, band III).

Keten: IQ 2,048 MS/s -> nulsymbool zoeken -> fasereferentie (tijd + frequentie)
 -> FFT per symbool -> DQPSK -> frequentie-deinterleaving -> softbits
 -> FIC (symbool 1-3): depuncturing, Viterbi, energy dispersal, FIB's -> ensemble/zenders
 -> MSC (symbool 4-75): CIF's, tijd-deinterleaving, Viterbi, energy dispersal
 -> DAB+: superframes, Reed-Solomon, AU's -> faad2 (HE-AAC)  |  DAB: MP2 -> ffmpeg
 -> PAD: DLS (lopende tekst)
 -> nulsymbool: TII (welke zender), SNR.

Gebaseerd op de DAB-norm ETSI EN 300 401 / TS 102 563, met de werkwijze van
welle.io en DABlin als voorbeeld. De zware rekenstukken staan in dabkern.dll.
"""
import ctypes
import os
import subprocess

from taal import t
import sys
import threading
import time
from collections import deque

import numpy as np
from scipy.signal import resample_poly

from dab_tabellen import (P_CODES, UEP_PROFIELEN, PROT_LEVEL, TII_PATRONEN,
                          PRS_TABEL, PRS_H, EBU_LATIN)

FS = 2_048_000
SOFT_GEWOGEN = True
SOFT_SCHAAL = 40.0
T_U, T_G, T_S, T_NULL, L, K = 2048, 504, 2552, 2656, 76, 1536
T_F = T_NULL + L * T_S                    # 196608 samples = 96 ms
CIF_BITS = 55296                          # 864 CU x 64 bits
AAC_960 = True                            # DAB+ gebruikt AAC-frames van 960 samples (tests: False)

KANALEN = [("5A", 174928000), ("5B", 176640000), ("5C", 178352000), ("5D", 180064000),
           ("6A", 181936000), ("6B", 183648000), ("6C", 185360000), ("6D", 187072000),
           ("7A", 188928000), ("7B", 190640000), ("7C", 192352000), ("7D", 194064000),
           ("8A", 195936000), ("8B", 197648000), ("8C", 199360000), ("8D", 201072000),
           ("9A", 202928000), ("9B", 204640000), ("9C", 206352000), ("9D", 208064000),
           ("10A", 209936000), ("10B", 211648000), ("10C", 213360000), ("10D", 215072000),
           ("11A", 216928000), ("11B", 218640000), ("11C", 220352000), ("11D", 222064000),
           ("12A", 223936000), ("12B", 225648000), ("12C", 227360000), ("12D", 229072000),
           ("13A", 230784000), ("13B", 232496000), ("13C", 234208000), ("13D", 235776000),
           ("13E", 237488000), ("13F", 239200000)]
KANAAL_F = dict(KANALEN)


def kanaal_bij(f):
    """Dichtstbijzijnde DAB-kanaal (naam, frequentie)."""
    return min(KANALEN, key=lambda k: abs(k[1] - f))


def kanaal_naam(f):
    n, fk = kanaal_bij(f)
    return n if abs(fk - f) < 20_000 else None


# ---------------------------------------------------------------- de DLL
from paden import BRON as _hier
_dll = None


def kern():
    global _dll
    if _dll is None:
        if sys.platform == "win32":
            pad = os.path.join(_hier, "driver", "dabkern.dll")
        else:
            pad = os.path.join(_hier, "driver", "libdabkern.so")
        d = ctypes.CDLL(pad)
        d.dk_viterbi.restype = ctypes.c_float
        d.dk_viterbi.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
        d.dk_rs_superframe.restype = ctypes.c_int
        d.dk_rs_superframe.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_int]
        d.dk_rs_codeer.restype = None
        d.dk_rs_codeer.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_int]
        d.dk_aac_open.restype = ctypes.c_void_p
        d.dk_aac_open.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_int,
                                  ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        d.dk_aac_decode.restype = ctypes.c_int
        d.dk_aac_decode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_int16), ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        d.dk_aac_close.restype = None
        d.dk_aac_close.argtypes = [ctypes.c_void_p]
        _dll = d
    return _dll


def viterbi(soft, nbits):
    """soft: float32 (4*(nbits+6)), positief = 1. Geeft (bits uint8, eindmetriek)."""
    soft = np.ascontiguousarray(soft, dtype=np.float32)
    uit = np.zeros(nbits, np.uint8)
    m = kern().dk_viterbi(soft.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), nbits,
                          uit.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)))
    return uit, m


# ---------------------------------------------------------------- hulpfuncties
def prbs(n):
    """Energy dispersal: x^9 + x^5 + 1, beginwaarde alle enen."""
    reg = [1] * 9
    uit = np.zeros(n, np.uint8)
    for i in range(n):
        b = reg[8] ^ reg[4]
        reg = [b] + reg[:8]
        uit[i] = b
    return uit


_PRBS_CACHE = {}


def dispersie(n):
    if n not in _PRBS_CACHE:
        _PRBS_CACHE[n] = prbs(n)
    return _PRBS_CACHE[n]


def crc16(data, init=0xFFFF, poly=0x1021, eind=0xFFFF):
    crc = init
    for b in bytes(data):
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ poly) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc ^ eind


def firecode(data):
    return crc16(data, 0, 0x782F, 0)


def bits_naar_bytes(bits):
    return np.packbits(bits).tobytes()


def tekst(raw, charset=0):
    raw = bytes(raw)
    if charset == 15:
        s = raw.decode("utf-8", "replace")
    elif charset == 6:
        s = raw.decode("utf-16-be", "replace")
    elif charset == 4:
        s = raw.decode("latin-1", "replace")
    else:
        s = "".join(chr(EBU_LATIN[b]) for b in raw)
    return "".join(c for c in s if c >= " " or c in "\n").rstrip("\x00 ").strip()


def punct_index(blokken):
    """blokken: lijst (aantal 128-bit blokken, P-code nr 1..24). Geeft de posities in het
    Viterbi-blok (4 bits per databit) waar de ontvangen bits horen, incl. de 24 staartbits."""
    pos, p = [], 0
    for n, pi in blokken:
        code = P_CODES[pi - 1]
        for _ in range(n):
            for j in range(128):
                if code[j % 32]:
                    pos.append(p)
                p += 1
    for j in range(24):                     # staart: PI_X = 1100 1100 ...
        if (1, 1, 0, 0)[j % 4]:
            pos.append(p)
        p += 1
    return np.array(pos, np.int32), p


# ---------------------------------------------------------------- vaste OFDM-tabellen
def _prs_ref():
    ref = np.zeros(T_U, np.complex64)
    def phi(k):
        for kmin, kmax, i, n in PRS_TABEL:
            if kmin <= k <= kmax:
                return np.pi / 2 * (PRS_H[i][k - kmin] + n)
        raise ValueError(k)
    for i in range(1, K // 2 + 1):
        ref[i] = np.exp(1j * phi(i))
        ref[T_U - i] = np.exp(1j * phi(-i))
    return ref


def _interleaver():
    tmp = [0] * T_U
    for i in range(1, T_U):
        tmp[i] = (13 * tmp[i - 1] + 511) % T_U
    v = [t - T_U // 2 for t in tmp if t != T_U // 2 and 256 <= t <= 256 + K]
    return np.array([(k + T_U) % T_U for k in v[:K]], np.int32)   # FFT-bin per data-index


PRS = _prs_ref()
BIN = _interleaver()
FIC_POS, FIC_LEN = punct_index([(21, 16), (3, 15)])
assert len(FIC_POS) == 2304 and FIC_LEN == 3096


# ---------------------------------------------------------------- FIC / FIB
class Ensemble:
    def __init__(self):
        self.wis()

    def wis(self):
        self.eid = None
        self.label = ""
        self.ecc = None
        self.lto = None
        self.tijd = None
        self.subkanalen = {}             # SubChId -> dict(start, lengte, kort, uep_ix, profiel, niveau, bitrate)
        self.diensten = {}               # SId -> dict(label, comps=[(SubChId, ascty, primair)], pty)
        self.fib_goed = 0
        self.fib_totaal = 0
        self.laatst_goed = 0.0

    # -- leesbare lijst van audiozenders
    def zenders(self):
        uit = []
        for sid, d in self.diensten.items():
            prim = [c for c in d["comps"] if c[2]] or d["comps"]
            if not prim:
                continue
            sub, ascty = prim[0][0], prim[0][1]
            if ascty is None:                 # datadienst
                continue
            s = self.subkanalen.get(sub)
            uit.append({"sid": sid, "label": d.get("label") or f"{sid:04X}",
                        "sub": sub, "plus": ascty == 63,
                        "bitrate": s["bitrate"] if s else None,
                        "pty": d.get("pty")})
        return sorted(uit, key=lambda z: z["label"].upper())

    def fic_kwaliteit(self):
        return 100.0 * self.fib_goed / max(1, self.fib_totaal)

    # -- FIB's verwerken
    def fib(self, b):
        p = 0
        while p < 30:
            h = b[p]
            if h == 0xFF:
                break
            typ, lengte = h >> 5, h & 0x1F
            d = b[p + 1:p + 1 + lengte]
            if len(d) == lengte and lengte > 0:
                try:
                    if typ == 0:
                        self._fig0(d)
                    elif typ == 1:
                        self._fig1(d)
                except (IndexError, KeyError):
                    pass
            p += 1 + lengte

    def _fig0(self, d):
        cn, oe, pd, ext = d[0] >> 7, (d[0] >> 6) & 1, (d[0] >> 5) & 1, d[0] & 0x1F
        x = d[1:]
        if ext == 0:
            self.eid = (x[0] << 8) | x[1]
        elif ext == 1:
            i = 0
            while i + 3 <= len(x):
                sub = x[i] >> 2
                start = ((x[i] & 3) << 8) | x[i + 1]
                if not (x[i + 2] & 0x80):             # korte vorm (UEP)
                    ix = x[i + 2] & 0x3F
                    lengte, niveau, br = PROT_LEVEL[ix]
                    self.subkanalen[sub] = dict(start=start, lengte=lengte, kort=True, uep_ix=ix,
                                                niveau=niveau, profiel=None, bitrate=br)
                    i += 3
                else:                                  # lange vorm (EEP)
                    if i + 4 > len(x):
                        break
                    optie = (x[i + 2] >> 4) & 7
                    niveau = ((x[i + 2] >> 2) & 3) + 1
                    lengte = ((x[i + 2] & 3) << 8) | x[i + 3]
                    if optie == 0:
                        br = lengte // (12, 8, 6, 4)[niveau - 1] * 8
                    else:
                        br = lengte // (27, 21, 18, 15)[niveau - 1] * 32
                    self.subkanalen[sub] = dict(start=start, lengte=lengte, kort=False, uep_ix=None,
                                                niveau=niveau, profiel="A" if optie == 0 else "B", bitrate=br)
                    i += 4
        elif ext == 2:
            i = 0
            while i < len(x):
                if pd:
                    sid = int.from_bytes(bytes(x[i:i + 4]), "big"); i += 4
                else:
                    sid = (x[i] << 8) | x[i + 1]; i += 2
                if i >= len(x):
                    break
                n = x[i] & 0x0F; i += 1
                comps = []
                for _ in range(n):
                    if i + 2 > len(x):
                        break
                    tm = x[i] >> 6
                    if tm == 0:
                        ascty = x[i] & 0x3F
                        sub = x[i + 1] >> 2
                        comps.append((sub, ascty, bool(x[i + 1] & 2)))
                    elif tm == 1:
                        comps.append((x[i + 1] >> 2, None, bool(x[i + 1] & 2)))
                    i += 2
                if not pd:
                    dienst = self.diensten.setdefault(sid, {"label": "", "comps": [], "pty": None})
                    dienst["comps"] = comps
        elif ext == 9:
            self.ecc = x[1]
        elif ext == 10:
            mjd = ((x[0] & 0x7F) << 10) | (x[1] << 2) | (x[2] >> 6)
            utc = x[2] & 0x08
            uur = ((x[2] & 0x07) << 2) | (x[3] >> 6)
            minuut = x[3] & 0x3F
            self.tijd = (mjd, uur, minuut)
        elif ext == 17:
            i = 0
            while i + 4 <= len(x):
                sid = (x[i] << 8) | x[i + 1]
                lflag = (x[i + 2] >> 5) & 1
                ccflag = (x[i + 2] >> 4) & 1
                j = i + 3 + lflag
                if j < len(x):
                    pty = x[j] & 0x1F
                    if sid in self.diensten:
                        self.diensten[sid]["pty"] = pty
                i = j + 1 + ccflag

    def _fig1(self, d):
        charset, oe, ext = d[0] >> 4, (d[0] >> 3) & 1, d[0] & 7
        if oe:
            return
        x = d[1:]
        if ext == 0 and len(x) >= 18:
            self.label = tekst(x[2:18], charset)
        elif ext == 1 and len(x) >= 18:
            sid = (x[0] << 8) | x[1]
            dienst = self.diensten.setdefault(sid, {"label": "", "comps": [], "pty": None})
            dienst["label"] = tekst(x[2:18], charset)


PTY = ["", "Nieuws", "Actualiteit", "Informatie", "Sport", "Educatie", "Drama", "Cultuur",
       "Wetenschap", "Gevarieerd", "Pop", "Rock", "Easy listening", "Licht klassiek",
       "Klassiek", "Overige muziek", "Weer", "Financieel", "Kinderen", "Sociaal",
       "Religie", "Inbellen", "Reizen", "Vrije tijd", "Jazz", "Country", "Nationaal",
       "Oldies", "Folk", "Documentaire", "", ""]


# ---------------------------------------------------------------- PAD / DLS
class DlsDecoder:
    """Dynamic Label (lopende tekst) uit de X-PAD."""
    LENS = (4, 6, 8, 12, 16, 24, 32, 48)

    def __init__(self):
        self.reset()

    def reset(self):
        self.vorige_ci = None              # (lengte, type) van het vorige frame
        self.dg = bytearray()
        self.dg_nodig = 4
        self.segs = {}
        self.toggle = None
        self.tekst = ""

    def pad(self, xpad_raw, fpad, exact):
        xpad = bytes(reversed(xpad_raw))
        fpad_type = fpad[0] >> 6
        ind = (fpad[0] >> 4) & 3
        ci_flag = bool(fpad[1] & 2)
        vorige, self.vorige_ci = self.vorige_ci, None
        cis, ci_len = [], 0
        if fpad_type != 0:
            return
        if ci_flag:
            if ind == 1:                          # korte X-PAD
                if len(xpad) < 1:
                    return
                t = xpad[0] & 0x1F
                if t:
                    cis, ci_len = [(3, t)], 1
            elif ind == 2:                        # variabele X-PAD
                for i in range(4):
                    if len(xpad) < i + 1:
                        return
                    ci_len += 1
                    if (xpad[i] & 0x1F) == 0:
                        break
                    cis.append((self.LENS[xpad[i] >> 5], xpad[i] & 0x1F))
        elif ind in (1, 2) and vorige:
            cis = [vorige]
        if not cis:
            return
        if ci_len + sum(c[0] for c in cis) > len(xpad):
            return
        off, door = ci_len, None
        for lengte, typ in cis:
            veld = xpad[off:off + lengte]
            if typ in (2, 3):
                self._subveld(typ == 2, veld)
                door = 3
            off += lengte
        self.vorige_ci = (off, door) if door else None

    def _subveld(self, start, data):
        if start:
            self.dg = bytearray()
            self.dg_nodig = 4
        elif not self.dg:
            return
        if len(self.dg) >= self.dg_nodig:
            return
        self.dg += data[: 2 + 16 + 2 - len(self.dg)]
        if len(self.dg) < self.dg_nodig:
            return
        d = self.dg
        commando = d[0] & 0x10
        if commando:
            if (d[0] & 0x0F) == 1 and len(d) >= 4 and crc16(d[:2]) == ((d[2] << 8) | d[3]):
                self.segs = {}
                self.tekst = ""
            self.dg = bytearray()
            return
        n = (d[0] & 0x0F) + 1
        nodig = 2 + n + 2
        if len(d) < nodig:
            self.dg_nodig = nodig
            return
        if crc16(d[:2 + n]) != ((d[2 + n] << 8) | d[3 + n]):
            self.dg = bytearray()
            return
        toggle, eerste, laatste = bool(d[0] & 0x80), bool(d[0] & 0x40), bool(d[0] & 0x20)
        nr = 0 if eerste else (d[1] >> 4) & 7
        if self.toggle is not None and toggle != self.toggle:
            self.segs = {}
        self.toggle = toggle
        self.segs[nr] = (bytes(d[2:2 + n]), laatste, d[1] >> 4 if eerste else None)
        self.dg = bytearray()
        # compleet?
        delen = []
        for i in range(8):
            if i not in self.segs:
                return
            delen.append(self.segs[i][0])
            if self.segs[i][1]:
                charset = self.segs[0][2] or 0
                self.tekst = tekst(b"".join(delen), charset)
                return


# ---------------------------------------------------------------- audio: DAB+ (AAC)
class AacDecoder:
    SR_INDEX = {96000: 0, 88200: 1, 64000: 2, 48000: 3, 44100: 4, 32000: 5, 24000: 6, 22050: 7, 16000: 8}

    def __init__(self, dac_48, sbr, stereo, ps):
        core_sr = (48000 if dac_48 else 32000) // (2 if sbr else 1)
        ix = self.SR_INDEX[core_sr]
        ch = 2 if stereo else 1
        asc = [(2 << 3) | (ix >> 1), ((ix & 1) << 7) | (ch << 3) | (0b100 if AAC_960 else 0)]
        if sbr:
            ext = self.SR_INDEX[core_sr * 2]
            asc += [0x56, 0xE5, 0x80 | (ext << 3)]
            if ps:
                asc[-1] |= 0x05
                asc += [0x48, 0x80]
        a = (ctypes.c_uint8 * len(asc))(*asc)
        sr, kan = ctypes.c_int(), ctypes.c_int()
        self.h = kern().dk_aac_open(a, len(asc), ctypes.byref(sr), ctypes.byref(kan))
        self.sr, self.kanalen = sr.value, kan.value
        self.uit = (ctypes.c_int16 * 8192)()
        self.fouten = 0

    def decodeer(self, au):
        if not self.h:
            return None
        buf = (ctypes.c_uint8 * len(au)).from_buffer_copy(au)
        kan, sr = ctypes.c_int(), ctypes.c_int()
        n = kern().dk_aac_decode(self.h, buf, len(au), self.uit, 8192, ctypes.byref(kan), ctypes.byref(sr))
        if n <= 0:
            if n < 0:
                self.fouten += 1
            return None
        x = np.frombuffer(self.uit, np.int16, n).astype(np.float32) / 32768.0
        k = max(1, kan.value)
        x = x.reshape(-1, k)
        if k == 1:
            x = np.repeat(x, 2, axis=1)
        return x[:, :2], sr.value

    def sluit(self):
        if self.h:
            kern().dk_aac_close(self.h)
            self.h = None


class SuperframeDecoder:
    """DAB+: 5 logische frames -> superframe -> RS -> AU's -> AAC + PAD."""

    def __init__(self, framelen, audio_uit, dls):
        self.flen = framelen
        self.frames = deque(maxlen=5)
        self.audio_uit = audio_uit
        self.dls = dls
        self.aac = None
        self.formaat = None
        self.info = {}
        self.sync = False
        self.rs_fouten = 0
        self.au_fouten = 0
        self.au_goed = 0
        self.sf_kwijt = 0
        self.sr_uit = None                   # samplerate van het laatst gedecodeerde geluid
        self.los_frames = 0                  # logische frames zonder superframe-sync
        self.vlieg = 0                       # superframes op rij met beschadigde kop

    def _stilte(self, sec):
        """Verloren geluid vervangen door stilte van dezelfde lengte: de buffer loopt dan niet leeg."""
        if self.sr_uit:
            self.audio_uit(np.zeros((int(round(sec * self.sr_uit)), 2), np.float32), self.sr_uit)

    def voer(self, data):
        self.frames.append(data)
        if len(self.frames) < 5:
            return
        sf = bytearray(b"".join(self.frames))
        buf = (ctypes.c_uint8 * len(sf)).from_buffer(sf)
        c = kern().dk_rs_superframe(buf, len(sf))
        if c < 0:
            self.rs_fouten += 1
        if not self._check(sf):
            if self.sync and self.aac is not None and self.vlieg < 3:
                # kop beschadigd, maar we weten waar het superframe staat: met de vorige
                # AU-indeling doorgaan; elke AU heeft zijn eigen controle
                self.vlieg += 1
                self.sf_kwijt += 1
                self.frames.clear()
                self._aus(sf)
                return
            self.vlieg = 0
            if self.sync or 0 < self.los_frames < 25:
                self.los_frames += 1         # net uit sync: 24 ms geluid kwijt
                self.sf_kwijt += 1
                self._stilte(0.024)
            self.sync = False
            return                           # een frame verder schuiven
        self.sync = True
        self.los_frames = 0
        self.vlieg = 0
        self.frames.clear()
        fmt = sf[2]
        if fmt != self.formaat:
            self.formaat = fmt
            dac, sbr, st, ps = bool(fmt & 0x40), bool(fmt & 0x20), bool(fmt & 0x10), bool(fmt & 0x08)
            if self.aac:
                self.aac.sluit()
            self.aac = AacDecoder(dac, sbr, st, ps)
            self.info = {"codec": "HE-AAC v2" if (sbr and ps) else ("HE-AAC" if sbr else "AAC-LC"),
                         "stereo": st or ps, "sr": 48000 if dac else 32000,
                         "kbps": len(sf) // 120 * 8}
        self._aus(sf)

    def _aus(self, sf):
        for i in range(len(self.au_start) - 1):
            au = sf[self.au_start[i]:self.au_start[i + 1]]
            n_au = len(self.au_start) - 1
            if len(au) < 3 or crc16(au[:-2]) != ((au[-2] << 8) | au[-1]):
                self.au_fouten += 1
                self._stilte(0.12 / n_au)
                continue
            self.au_goed += 1
            au = bytes(au[:-2])
            self._pad(au)
            r = self.aac.decodeer(au)
            if r is not None:
                self.sr_uit = r[1]
                self.audio_uit(*r)
            else:
                self._stilte(0.12 / n_au)

    def _check(self, sf):
        if sf[3] == 0 and sf[4] == 0:
            return False
        if firecode(sf[2:11]) != ((sf[0] << 8) | sf[1]):
            return False
        dac, sbr = sf[2] & 0x40, sf[2] & 0x20
        n = (3 if sbr else 6) if dac else (2 if sbr else 4)
        st = [0] * (n + 1)
        st[0] = (6 if sbr else 11) if dac else (5 if sbr else 8)
        st[n] = len(sf) // 120 * 110
        st[1] = (sf[3] << 4) | (sf[4] >> 4)
        if n >= 3:
            st[2] = ((sf[4] & 0x0F) << 8) | sf[5]
        if n >= 4:
            st[3] = (sf[6] << 4) | (sf[7] >> 4)
        if n == 6:
            st[4] = ((sf[7] & 0x0F) << 8) | sf[8]
            st[5] = (sf[9] << 4) | (sf[10] >> 4)
        if any(st[i] >= st[i + 1] for i in range(n)):
            return False
        self.au_start = st
        return True

    def _pad(self, au):
        if len(au) >= 3 and (au[0] >> 5) == 4:
            start, n = 2, au[1]
            if n == 255:
                n += au[2]
                start = 3
            if n >= 2 and len(au) >= start + n:
                p = au[start:start + n]
                self.dls.pad(p[:-2], p[-2:], True)

    def sluit(self):
        if self.aac:
            self.aac.sluit()


class Mp2Decoder:
    """Oude DAB (MPEG-1/2 laag II): via ffmpeg, dat imageio-ffmpeg al meebrengt."""

    def __init__(self, audio_uit):
        self.audio_uit = audio_uit
        self.p = None
        self.info = {"codec": "MP2", "stereo": True, "sr": 48000, "kbps": None}
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            vlag = 0x08000000 if sys.platform == "win32" else 0
            self.p = subprocess.Popen(
                [exe, "-hide_banner", "-loglevel", "quiet", "-probesize", "2048", "-analyzeduration", "0",
                 "-fflags", "nobuffer", "-f", "mp3", "-i", "pipe:0", "-f", "s16le", "-ac", "2", "-ar", "48000",
                 "pipe:1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=vlag, bufsize=0)
            threading.Thread(target=self._lees, daemon=True).start()
        except Exception as e:
            print(t("MP2-decoder niet beschikbaar:", "MP2 decoder not available:"), e)

    def voer(self, data):
        if self.p and self.p.poll() is None:
            try:
                self.p.stdin.write(bytes(data))
            except OSError:
                pass

    def _lees(self):
        while self.p and self.p.poll() is None:
            b = self.p.stdout.read(4 * 1152)
            if not b:
                break
            x = np.frombuffer(b[: len(b) // 4 * 4], np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
            self.audio_uit(x, 48000)

    def sluit(self):
        if self.p:
            try:
                self.p.kill()
            except OSError:
                pass
            self.p = None


# ---------------------------------------------------------------- MSC subkanaal
class Subkanaal:
    MAP = (0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)

    def __init__(self, sub, plus, audio_uit, dls):
        self.start, self.lengte = sub["start"], sub["lengte"]
        self.bitrate = sub["bitrate"]
        n = self.lengte * 64
        self.hist = np.zeros((16, n), np.float32)
        self.ix = 0
        self.teller = 0
        self.kol = np.arange(n)
        self.rij_off = np.array([self.MAP[i % 16] for i in range(n)])
        br = self.bitrate
        if sub["kort"]:
            prof = next((u for u in UEP_PROFIELEN if u[0] == br and u[1] == sub["niveau"]), None)
            if prof is None:
                raise ValueError("onbekend UEP-profiel")
            _, _, L1, L2, L3, L4, P1, P2, P3, P4 = prof
            blokken = [(L1, P1), (L2, P2), (L3, P3)] + ([(L4, P4)] if P4 > 0 else [])
        elif sub["profiel"] == "A":
            lv = sub["niveau"]
            n8 = br // 8
            blokken = {1: [(6 * n8 - 3, 24), (3, 23)],
                       2: [(5, 13), (1, 12)] if br == 8 else [(2 * n8 - 3, 14), (4 * n8 + 3, 13)],
                       3: [(6 * n8 - 3, 8), (3, 7)],
                       4: [(4 * n8 - 3, 3), (2 * n8 + 3, 2)]}[lv]
        else:
            n32 = br // 32
            pi = {1: (10, 9), 2: (6, 5), 3: (4, 3), 4: (2, 1)}[sub["niveau"]]
            blokken = [(24 * n32 - 3, pi[0]), (3, pi[1])]
        self.pos, self.vlen = punct_index(blokken)
        self.nbits = 24 * br
        assert self.vlen == 4 * (self.nbits + 6), (self.vlen, self.nbits)
        self.disp = dispersie(self.nbits)
        self.decoder = SuperframeDecoder(3 * br, audio_uit, dls) if plus else Mp2Decoder(audio_uit)
        self.kwaliteit = 0.0

    def cif(self, soft):
        """soft: alle softbits van één CIF (55296)."""
        x = soft[self.start * 64:(self.start + self.lengte) * 64]
        if len(x) < self.lengte * 64:
            return
        uit = self.hist[(self.ix + self.rij_off) & 15, self.kol]
        self.hist[self.ix] = x
        self.ix = (self.ix + 1) & 15
        self.teller += 1
        if self.teller <= 16:
            return
        vb = np.zeros(self.vlen, np.float32)
        n = min(len(self.pos), len(uit))
        vb[self.pos[:n]] = uit[:n]
        bits, metriek = viterbi(vb, self.nbits)
        self.kwaliteit = 0.9 * self.kwaliteit + 0.1 * metriek / max(1, self.nbits)
        self.decoder.voer(bits_naar_bytes(bits ^ self.disp))

    def sluit(self):
        self.decoder.sluit()


# ---------------------------------------------------------------- TII
class TiiDecoder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.som = np.zeros(192, np.float64)
        self.prs = np.zeros(192, np.float64)
        self.n = 0
        self.resultaat = []

    def voer(self, null_fft, prs_fft):
        b = np.zeros(192, np.complex128)
        for k in (T_U - 768, T_U - 384, 1, 385):
            v = null_fft[k:k + 384]
            b += v[0::2] * np.conj(v[1::2])
        self.som += np.abs(b)
        self.prs += np.abs(prs_fft[1:385:2]) ** 2
        self.n += 1
        if self.n >= 10:
            self._analyse()
            self.som[:] = 0
            self.prs[:] = 0
            self.n = 0

    def _analyse(self):
        e = self.som / (self.prs + 1e-12)
        ruis = np.median(e) + 1e-12
        gevonden = []
        for c in range(24):
            w = np.array([e[c + 24 * b] for b in range(8)])
            orde = np.argsort(w)[::-1]
            top = w[orde[:4]]
            if top.min() > 6 * ruis and top.min() > 2.5 * np.mean(w[orde[4:]]):
                patroon = sorted(int(i) for i in orde[:4])
                for p, pat in enumerate(TII_PATRONEN):
                    if [b for b in range(8) if pat[b]] == patroon:
                        gevonden.append((p, c, float(10 * np.log10(top.mean() / ruis))))
                        break
        self.resultaat = sorted(gevonden, key=lambda g: -g[2])


# ---------------------------------------------------------------- de ontvanger
class DabOntvanger:
    def __init__(self, audio_uit=None):
        self.audio_uit = audio_uit or (lambda x, sr: None)
        self.ens = Ensemble()
        self.dls = DlsDecoder()
        self.tii = TiiDecoder()
        self.sub = None
        self.gekozen_sid = None
        self.reset()

    # -- instellen
    def reset(self):
        """Na verstemmen: alles opnieuw."""
        self.buf = np.zeros(0, np.complex64)
        self.basis = 0                       # absoluut samplenummer van buf[0]
        self.sync = False
        self.pos = 0                         # positie (in buf) van het nuttige deel van de PRS
        self.f_off = 0.0
        self.fout_teller = 0
        self.snr = 0.0
        self.ens.wis()
        self.dls.reset()
        self.tii.reset()
        if self.sub:
            self.sub.sluit()
        self.sub = None
        self.gekozen_sid = None
        self.zoek_sid = None
        self.frames = 0
        self.mixfase = 0.0
        self.niveau = 0.0

    def kies(self, sid):
        """Kies een zender (SId) in het ensemble."""
        self.zoek_sid = sid
        if self.sub:
            self.sub.sluit()
        self.sub = None
        self.gekozen_sid = None
        self.dls.reset()

    def _koppel(self):
        if self.zoek_sid is None:
            z = self.ens.zenders()
            if not z:
                return
            self.zoek_sid = z[0]["sid"]
        d = self.ens.diensten.get(self.zoek_sid)
        if not d or not d["comps"]:
            return
        prim = [c for c in d["comps"] if c[2]] or d["comps"]
        subid, ascty = prim[0][0], prim[0][1]
        s = self.ens.subkanalen.get(subid)
        if s is None or ascty is None:
            return
        try:
            self.sub = Subkanaal(s, ascty == 63, self.audio_uit, self.dls)
            self.gekozen_sid = self.zoek_sid
        except (ValueError, AssertionError, KeyError) as e:
            print(t("DAB: subkanaal niet te decoderen:", "DAB: subchannel cannot be decoded:"), e)
            self.zoek_sid = None

    # -- samples erin
    def voer_u8(self, raw):
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 127.4) / 128.0
        self.voer((x[0::2] + 1j * x[1::2]).astype(np.complex64))

    def voer(self, iq):
        self.buf = np.concatenate((self.buf, iq))
        self.niveau = 0.95 * self.niveau + 0.05 * float(np.mean(np.abs(iq)))
        while True:
            if not self.sync:
                if not self._zoek():
                    return
            else:
                if not self._frame():
                    return

    def _schuif(self, n):
        n = max(0, min(n, len(self.buf)))
        self.buf = self.buf[n:]
        self.basis += n
        self.pos -= n

    def _mix(self, x, start):
        if self.f_off == 0:
            return x
        n = np.arange(len(x), dtype=np.float64) + start + self.basis
        return (x * np.exp(-2j * np.pi * self.f_off * n / FS)).astype(np.complex64)

    def _fijntijd(self, ws):
        """Correlatie met de fasereferentie: geeft (positie nuttig deel, kwaliteit)."""
        w = self._mix(self.buf[ws:ws + T_U], ws)
        X = np.fft.fft(w)
        r = np.abs(np.fft.ifft(X * np.conj(PRS)))
        i = int(np.argmax(r))
        return ws + i, float(r[i] / (np.mean(r) + 1e-12))

    def _grof(self, ws):
        """Grove frequentiefout in hele kHz via het differentiële PRS-patroon."""
        X = np.fft.fft(self._mix(self.buf[ws:ws + T_U], ws))
        Xs = np.fft.fftshift(X)
        Rs = np.fft.fftshift(PRS)
        D = Xs[:-1] * np.conj(Xs[1:])
        R = Rs[:-1] * np.conj(Rs[1:])
        kk = np.arange(T_U // 2 - 766, T_U // 2 + 766)
        kk = kk[(kk != T_U // 2 - 1) & (kk != T_U // 2)]
        beste, bs = 0, 0.0
        for s in range(-35, 36):
            v = abs(np.sum(D[kk + s] * np.conj(R[kk])))
            if v > bs:
                bs, beste = v, s
        return beste

    def _zoek(self):
        """Acquisitie: nulsymbool zoeken, grove + fijne frequentie, tijd."""
        if len(self.buf) < 2 * T_F + T_U:
            return False
        # nulsymbool = waar het vermogen, gemiddeld over 2400 samples, het laagst is
        a = np.abs(self.buf[:T_F + 4000]) ** 2
        c = np.concatenate(([0.0], np.cumsum(a, dtype=np.float64)))
        w = 2400
        gem = c[w:] - c[:-w]
        m = int(np.argmin(gem))
        if gem[m] > 0.7 * float(np.median(gem)):        # geen duidelijke dip: geen DAB
            self._schuif(T_F)
            self.f_off = 0.0
            return True
        eind_null = m + w + (T_NULL - w) // 2           # schatting einde nulsymbool
        ws = max(0, eind_null - 250)
        self.f_off = 0.0
        grof = self._grof(ws)
        self.f_off = grof * 1000.0
        pos, q = self._fijntijd(ws)
        if q < 8:
            self.f_off = 0.0
            self._schuif(m + T_F // 2)
            return True
        # fijne frequentie alvast uit het cyclisch prefix van de eerste symbolen
        cp = 0j
        for s_ in range(1, 20):
            g = pos + T_U + (s_ - 1) * T_S
            if g + T_S > len(self.buf):
                break
            seg = self._mix(self.buf[g:g + T_S], g)
            cp += np.vdot(seg[:T_G], seg[T_U:])
        self.f_off += float(np.angle(cp)) / np.pi * 500.0
        self.sync = True
        self.fout_teller = 0
        self.pos = pos
        self._schuif(self.pos - T_NULL - T_G - 200)   # wat marge voor het nulsymbool laten staan
        return True

    def _frame(self):
        p = self.pos
        if len(self.buf) < p + T_F + T_U + 64:      # dit frame + de volgende fasereferentie
            return False
        # symbolen verzamelen: 0 = PRS (nuttig deel), 1..75 incl. guard
        sym = np.empty((L, T_U), np.complex64)
        sym[0] = self.buf[p:p + T_U]
        cp = 0j
        for s in range(1, L):
            g = p + T_U + (s - 1) * T_S
            seg = self.buf[g:g + T_S]
            sym[s] = seg[T_G:]
            cp += np.vdot(seg[:T_G], seg[T_U:])
        nul_start = p + T_U + (L - 1) * T_S
        nul = self.buf[nul_start + T_NULL - T_U:nul_start + T_NULL]
        # frequentiecorrectie (vast binnen dit frame)
        n0 = np.arange(T_U, dtype=np.float64)
        if self.f_off != 0:
            starts = np.array([p] + [p + T_U + (s - 1) * T_S + T_G for s in range(1, L)], np.float64)
            fase = -2 * np.pi * self.f_off * (starts[:, None] + n0[None, :] + self.basis) / FS
            sym = (sym * np.exp(1j * fase)).astype(np.complex64)
            nul = (nul * np.exp(-2j * np.pi * self.f_off * (nul_start + T_NULL - T_U + n0 + self.basis) / FS)).astype(np.complex64)
            cp *= np.exp(-2j * np.pi * self.f_off * T_U / FS)
        # fijne frequentie uit het cyclisch prefix: rest-fout meten en meteen toepassen
        rest = float(np.angle(cp)) / np.pi * 500.0
        if abs(rest) > 30:
            self.f_off += rest
            starts = np.array([p] + [p + T_U + (s - 1) * T_S + T_G for s in range(1, L)], np.float64)
            fase = -2 * np.pi * rest * (starts[:, None] + n0[None, :] + self.basis) / FS
            sym = (sym * np.exp(1j * fase)).astype(np.complex64)
            nul = (nul * np.exp(-2j * np.pi * rest * (nul_start + T_NULL - T_U + n0 + self.basis) / FS)).astype(np.complex64)
        else:
            self.f_off += 0.5 * rest
        F = np.fft.fft(sym, axis=1)
        # SNR uit de PRS: binnen de draaggolven t.o.v. de rand
        P0 = np.abs(np.fft.fftshift(F[0]))
        sig = np.mean(P0[T_U // 2 - K // 4:T_U // 2 + K // 4])
        ruis = np.mean(np.concatenate((P0[70:T_U // 2 - K // 2 - 20], P0[T_U // 2 + K // 2 + 20:T_U // 2 + K // 2 + 120])))
        snr = 20 * np.log10(sig / (ruis + 1e-12) + 1e-12)
        self.snr = snr if self.frames == 0 else 0.8 * self.snr + 0.2 * snr
        # DQPSK + deinterleaving -> softbits
        Fb = F[:, BIN]
        r = Fb[1:] * np.conj(Fb[:-1])
        # zachte bits gewogen naar de sterkte van elke draaggolf: bij echo's (meerdere zenders)
        # vallen sommige draaggolven weg; die tellen dan minder mee in de foutcorrectie
        if SOFT_GEWOGEN:
            r = r * (SOFT_SCHAAL / (np.mean(np.abs(r), axis=1, keepdims=True) + 1e-9))
            soft = np.empty((L - 1, 2 * K), np.float32)
            soft[:, :K] = np.clip(-np.real(r), -127, 127)
            soft[:, K:] = np.clip(-np.imag(r), -127, 127)
        else:
            r = r / (np.abs(r) + 1e-9)
            soft = np.empty((L - 1, 2 * K), np.float32)
            soft[:, :K] = -np.real(r) * 127
            soft[:, K:] = -np.imag(r) * 127
        # FIC
        fic = soft[0:3].reshape(-1)
        for b in range(4):
            blok = fic[b * 2304:(b + 1) * 2304]
            vb = np.zeros(FIC_LEN, np.float32)
            vb[FIC_POS] = blok
            bits, _ = viterbi(vb, 768)
            bits ^= dispersie(768)
            data = bits_naar_bytes(bits)
            for f in range(3):
                fib = data[f * 32:(f + 1) * 32]
                self.ens.fib_totaal += 1
                if crc16(fib[:30]) == ((fib[30] << 8) | fib[31]):
                    self.ens.fib_goed += 1
                    self.ens.laatst_goed = time.time()
                    self.ens.fib(fib)
        if self.ens.fib_totaal > 600:                  # lopend gemiddelde
            self.ens.fib_goed //= 2
            self.ens.fib_totaal //= 2
        # MSC
        if self.sub is None and self.ens.subkanalen and self.ens.diensten:
            self._koppel()
        if self.sub is not None:
            msc = soft[3:].reshape(4, CIF_BITS)
            for c in range(4):
                self.sub.cif(msc[c])
        # TII
        self.tii.voer(np.fft.fft(nul), F[0])
        self.frames += 1
        # volgende frame: fasereferentie opnieuw zoeken (volgt tijdsdrift)
        verwacht = p + T_F
        ws = verwacht - T_G - 40
        pos, q = self._fijntijd(ws)
        if q < 6 or abs(pos - verwacht) > 200:
            self.fout_teller += 1
            pos = verwacht
            if self.fout_teller > 5:
                self.sync = False
                self.f_off = 0.0
        else:
            self.fout_teller = 0
        self.pos = pos
        self._schuif(self.pos - T_NULL - T_G - 200)
        if abs(self.f_off) > 40_000:
            self.f_off = 0.0
            self.sync = False
        return True

    # -- status voor het paneel
    def status(self):
        e = self.ens
        z = e.zenders()
        gekozen = next((x for x in z if x["sid"] == self.gekozen_sid), None)
        dec = self.sub.decoder if self.sub else None
        info = dict(dec.info) if dec is not None and getattr(dec, "info", None) else {}
        return {
            "sync": self.sync and (time.time() - e.laatst_goed < 2),
            "snr": round(float(self.snr), 1),
            "fic": round(e.fic_kwaliteit(), 0),
            "eid": f"{e.eid:04X}" if e.eid is not None else "",
            "ensemble": e.label,
            "zenders": [{"sid": x["sid"], "label": x["label"], "plus": x["plus"], "kbps": x["bitrate"]} for x in z],
            "sid": self.gekozen_sid,
            "zender": gekozen["label"] if gekozen else "",
            "pty": PTY[gekozen["pty"]] if gekozen and gekozen.get("pty") else "",
            "dls": self.dls.tekst,
            "audio": info,
            "audio_ok": bool(dec is not None and getattr(dec, "sync", True)),
            "tii": [{"main": m, "sub": s, "db": round(db, 1)} for m, s, db in self.tii.resultaat],
            "f_off": round(self.f_off),
            "frames": self.frames,
        }
