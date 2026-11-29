"""
DAB+-demozender voor de demostand (zonder dongle).

Maakt bij de eerste keer een DAB+-ensemble dat naadloos rondloopt (40 frames = 3,84 s):
FIC met ensemble- en zendernamen, twee DAB+-zenders met geluid en DLS-tekst, en TII.
Het geluid komt uit dab_demo.aac (AAC-frames van 1024 samples; daarom zet de demo
dab.AAC_960 uit).
"""
import os
import ctypes
import numpy as np

import dab
from dab import (T_U, T_G, T_NULL, L, K, CIF_BITS, PRS, BIN, FIC_POS,
                 crc16, firecode, dispersie, Subkanaal, kern)

G = (0o133, 0o171, 0o145, 0o133)
P = 40                                      # frames per rondgang (veelvoud van 5 i.v.m. superframes)
DEMO_KANAAL = "11C"


def conv(bits):
    a = np.concatenate((np.zeros(6, np.uint8), np.asarray(bits, np.uint8), np.zeros(6, np.uint8)))
    n = len(a) - 6
    uit = np.zeros((n, 4), np.uint8)
    for j in range(4):
        for bit in range(7):
            if G[j] >> bit & 1:
                d = 6 - bit
                uit[:, j] ^= a[6 - d:6 - d + n]
    return uit.reshape(-1)


def bits_van(b):
    return np.unpackbits(np.frombuffer(bytes(b), np.uint8))


def fig0(ext, data):
    body = bytes([ext]) + bytes(data)
    return bytes([len(body)]) + body


def fig1(ext, ident, label):
    body = bytes([ext]) + ident + label.encode("latin-1")[:16].ljust(16, b" ") + b"\xff\x00"
    return bytes([(1 << 5) | len(body)]) + body


def fibs_maken(figs):
    fibs, cur = [], b""
    for f in figs:
        if len(cur) + len(f) > 30:
            fibs.append(cur)
            cur = b""
        cur += f
    fibs.append(cur)
    uit = []
    for c in fibs:
        if len(c) < 30:
            c = c + b"\xff" + b"\x00" * (29 - len(c))
        crc = crc16(c)
        uit.append(c + bytes([crc >> 8, crc & 0xFF]))
    return uit


def dls_velden(tekst):
    raw = tekst.encode("latin-1")
    segs = [raw[i:i + 16] for i in range(0, len(raw), 16)][:8]
    velden = []
    for n, s in enumerate(segs):
        eerste, laatste = n == 0, n == len(segs) - 1
        d = bytes([(eerste << 6) | (laatste << 5) | (len(s) - 1), 0 if eerste else n << 4]) + s
        c = crc16(d)
        dg = d + bytes([c >> 8, c & 0xFF])
        stukken = [dg[i:i + 12].ljust(12, b"\x00") for i in range(0, len(dg), 12)]
        velden += [((3 << 5) | (2 if i == 0 else 3), st) for i, st in enumerate(stukken)]
    return velden


def pad_au(au, ci, veld):
    xpad = bytes([ci, 0x00]) + veld
    pad = bytes(reversed(xpad)) + bytes([0b10 << 4, 0x02])
    return bytes([0x81, len(pad)]) + pad + au


def lees_aus(pad):
    d = open(pad, "rb").read()
    aus, i = [], 0
    while i + 7 <= len(d):
        n = ((d[i + 3] & 3) << 11) | (d[i + 4] << 3) | (d[i + 5] >> 5)
        hl = 7 if d[i + 1] & 1 else 9
        aus.append(d[i + hl:i + n])
        i += n
    return aus[2:]


def superframe(aus, br, velden, sf_nr):
    sf_len = 15 * br
    data_len = 110 * (sf_len // 120)
    groep = []
    for j in range(6):
        k = (sf_nr % (P * 4 // 5)) * 6 + j
        ci, veld = velden[k % len(velden)]
        groep.append(pad_au(aus[k % len(aus)], ci, veld))
    beschikbaar = data_len - 11 - 12
    groep[-1] += b"\x00" * (beschikbaar - sum(len(g) for g in groep))
    starts = [11]
    for g in groep[:-1]:
        starts.append(starts[-1] + len(g) + 2)
    sf = bytearray(sf_len)
    sf[2] = 0x40
    s = starts[1:]
    sf[3:11] = bytes([s[0] >> 4, ((s[0] & 0xF) << 4) | (s[1] >> 8), s[1] & 0xFF, s[2] >> 4,
                      ((s[2] & 0xF) << 4) | (s[3] >> 8), s[3] & 0xFF, s[4] >> 4, (s[4] & 0xF) << 4])
    fc = firecode(sf[2:11])
    sf[0], sf[1] = fc >> 8, fc & 0xFF
    p = 11
    for g in groep:
        c = crc16(g)
        sf[p:p + len(g) + 2] = g + bytes([c >> 8, c & 0xFF])
        p += len(g) + 2
    kern().dk_rs_codeer((ctypes.c_uint8 * sf_len).from_buffer(sf), sf_len)
    return [bytes(sf[i * 3 * br:(i + 1) * 3 * br]) for i in range(5)]


class DemoDab:
    def __init__(self, hier):
        aus = lees_aus(os.path.join(hier, "dab_demo.aac"))
        eid = 0x8F01
        zenders = [  # (SId, naam, SubChId, start CU, bitrate, DLS)
            (0x8F11, "EASYDX FM", 1, 0, 48, "Je luistert naar de DAB+-demo van EasyDX"),
            (0x8F12, "VELUWE DX", 2, 60, 48, "Veluwe DX - TII 3/12 - dit is een proefsignaal"),
        ]
        figs = [fig0(0, [eid >> 8, eid & 0xFF, 0, 0])]
        for sid, naam, sub, start, br, _ in zenders:
            lengte = br * 6 // 8
            figs.append(fig0(1, [(sub << 2) | (start >> 8), start & 0xFF, 0x80 | (2 << 2) | (lengte >> 8), lengte & 0xFF]))
            figs.append(fig0(2, [sid >> 8, sid & 0xFF, 0x01, 0x3F, (sub << 2) | 2]))
            figs.append(fig0(17, [sid >> 8, sid & 0xFF, 0x00, 10 if sub == 1 else 15]))
        figs.append(fig1(0, bytes([eid >> 8, eid & 0xFF]), "DXLP DEMO"))
        for sid, naam, *_ in zenders:
            figs.append(fig1(1, bytes([sid >> 8, sid & 0xFF]), naam))
        fibs = fibs_maken(figs)
        rng = np.random.default_rng(7)
        subs = []
        for sid, naam, sub, start, br, dls in zenders:
            lengte = br * 6 // 8
            cfg = dict(start=start, lengte=lengte, kort=False, uep_ix=None, niveau=3, profiel="A", bitrate=br)
            enc = Subkanaal(cfg, True, lambda *a: None, dab.DlsDecoder())
            enc.sluit()
            n = lengte * 64
            subs.append(dict(start=start, n=n, pos=enc.pos, br=br, velden=dls_velden(dls),
                             hist=np.zeros((16, n), np.uint8),
                             rij=np.array([Subkanaal.MAP[i % 16] for i in range(n)]), kol=np.arange(n), frames=[]))
        rest = rng.integers(0, 2, (P * 4, CIF_BITS)).astype(np.uint8)
        frames = []
        cif_n = 0
        for fr in range(P + 4):                     # 4 frames inslingeren (tijd-interleaver)
            ficbits = []
            for b in range(4):
                data = b"".join(fibs[((fr % P) * 12 + b * 3 + i) % len(fibs)] for i in range(3))
                ficbits.append(conv(bits_van(data) ^ dispersie(768))[FIC_POS])
            cifs = []
            for c in range(4):
                cif = rest[cif_n % (P * 4)].copy()
                for s in subs:
                    if not s["frames"]:
                        s["frames"] = superframe(aus, s["br"], s["velden"], cif_n // 5)
                    lf = s["frames"].pop(0)
                    g = conv(bits_van(lf) ^ dispersie(24 * s["br"]))[s["pos"]]
                    s["hist"][cif_n % 16] = g
                    cif[s["start"] * 64:s["start"] * 64 + s["n"]] = s["hist"][(cif_n - s["rij"]) % 16, s["kol"]]
                cifs.append(cif)
                cif_n += 1
            if fr < 4:
                continue
            bits = np.concatenate(ficbits + cifs).reshape(L - 1, 2 * K)
            Y = np.zeros((L, T_U), np.complex64)
            Y[0] = PRS
            z = ((1 - 2 * bits[:, :K].astype(np.float32)) + 1j * (1 - 2 * bits[:, K:].astype(np.float32))) / np.sqrt(2)
            Y[1:, BIN] = PRS[BIN][None, :] * np.cumprod(z, axis=0)
            t = np.fft.ifft(Y, axis=1) * np.sqrt(T_U)
            nul = np.zeros(T_NULL, np.complex64)
            nulY = np.zeros(T_U, np.complex64)
            pat = dab.TII_PATRONEN[3]
            for bb in range(8):
                if pat[bb]:
                    kk = 1 + 2 * 12 + 48 * bb
                    for k0 in (kk - 769, kk - 385, kk, kk + 384):
                        nulY[k0 % T_U] = nulY[(k0 + 1) % T_U] = PRS[k0 % T_U]
            nt = np.fft.ifft(nulY) * np.sqrt(T_U) * 0.4
            nul[T_NULL - T_U:] = nt
            nul[:T_NULL - T_U] = nt[-(T_NULL - T_U):]
            frames.append(np.concatenate([nul] + [np.concatenate((t[s, -T_G:], t[s])) for s in range(L)]))
        x = np.concatenate(frames).astype(np.complex64)
        n = np.arange(len(x))
        x *= np.exp(2j * np.pi * 1730.0 * n / dab.FS).astype(np.complex64)          # dongle zit er 1730 Hz naast
        x += (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x))).astype(np.complex64) * 0.12
        x = x / np.sqrt(np.mean(np.abs(x) ** 2)) * 28
        u8 = np.empty(2 * len(x), np.uint8)
        u8[0::2] = np.clip(np.round(x.real + 127.4), 0, 255)
        u8[1::2] = np.clip(np.round(x.imag + 127.4), 0, 255)
        self.lus = u8
        self.i = 0

    def lees(self, nbytes):
        uit = np.empty(nbytes, np.uint8)
        p = 0
        while p < nbytes:
            m = min(nbytes - p, len(self.lus) - self.i)
            uit[p:p + m] = self.lus[self.i:self.i + m]
            p += m
            self.i = (self.i + m) % len(self.lus)
        return uit
