"""Test van de Robot 36-decoder met een zelfgemaakt testgeluid (geen ISS nodig).

    python gereedschap/sstv_test.py            alle tests
    python gereedschap/sstv_test.py bestand.wav   een opname (mono, 48 kHz of anders) decoderen

Maakt sstv_test\\testgeluid_robot36.wav (ook af te spelen in MMSSTV, ter controle) en een
PNG per test. Per test: hoeveel het beeld afwijkt van het origineel (gemiddeld, 0..255).
"""
import os
import sys
import wave

import numpy as np
from scipy.signal import resample_poly

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HIER))
import sstv  # noqa: E402

UIT = os.path.join(os.getcwd(), "sstv_test")


def schrijf_wav(pad, x, fa=48_000):
    with wave.open(pad, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fa)
        w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())


def lees_wav(pad):
    with wave.open(pad, "rb") as w:
        fa, nk, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        d = w.readframes(w.getnframes())
    x = np.frombuffer(d, {1: np.uint8, 2: np.int16, 4: np.int32}[sw]).astype(np.float64)
    if sw == 1:
        x -= 128
    x = x.reshape(-1, nk).mean(1)
    if fa != 48_000:
        from math import gcd
        g = gcd(fa, 48_000)
        x = resample_poly(x, 48_000 // g, fa // g)
    return x / (np.max(np.abs(x)) + 1e-9)


def via_fm(geluid, cnr_db, zwaai=3000.0, offset=0.0, seed=1):
    """Geluid → smalle FM (zoals het ISS uitzendt) → ruis erbij → FM-demodulator zoals in EasyDX."""
    rng = np.random.default_rng(seed)
    fa = 48_000
    fase = np.cumsum(2 * np.pi * (offset + zwaai * geluid / 0.5) / fa)
    iq = np.exp(1j * fase)
    # ruis in 15 kHz kanaal: vermogen ruis = 1/cnr binnen 15 kHz → over 48 kHz breder
    rv = 10 ** (-cnr_db / 10) * fa / 15_000
    iq = iq + np.sqrt(rv / 2) * (rng.standard_normal(len(iq)) + 1j * rng.standard_normal(len(iq)))
    from scipy.signal import firwin, lfilter
    iq = lfilter(firwin(129, 7_500, fs=fa), 1, iq)
    d = np.angle(iq[1:] * np.conj(iq[:-1]))
    return d * fa / (2 * np.pi)


def via_fm_wegval(geluid, cnr_db, wegval, diep_db=-10.0, seed=1):
    """Zoals via_fm, maar met stukken (van, tot in s) waarin het signaal in de ruis wegzakt."""
    goed, slecht = via_fm(geluid, cnr_db, seed=seed), via_fm(geluid, diep_db, seed=seed)
    for a, b in wegval:
        goed[int(a * 48000):int(b * 48000)] = slecht[int(a * 48000):int(b * 48000)]
    return goed


def decodeer(x, naam):
    dec = sstv.Robot36Decoder(UIT, "TEST_" + naam)
    for i in range(0, len(x), 2048):                    # blokken van ± 43 ms, zoals in EasyDX
        dec.voed(x[i:i + 2048])
    if dec.toestand == "beeld":
        dec._klaar(onvolledig=True)
    return dec


def vergelijk(dec, orig, vanaf=0):
    if dec.beeld is None:
        return None
    return float(np.mean(np.abs(dec.beeld[vanaf:].astype(np.float32) - orig[vanaf:].astype(np.float32))))


def main():
    os.makedirs(UIT, exist_ok=True)
    if len(sys.argv) > 1:
        x = lees_wav(sys.argv[1])
        dec = decodeer(x, "opname")
        print("klaar:", dec.bewaard)
        return
    orig = sstv.testbeeld()
    with open(os.path.join(UIT, "origineel.png"), "wb") as fh:
        fh.write(sstv.png(orig))
    g = sstv.maak_robot36(orig)
    schrijf_wav(os.path.join(UIT, "testgeluid_robot36.wav"), g)
    print(f"testgeluid: {len(g) / 48000:.1f} s")
    tests = [
        ("schoon", g, 0),
        ("ruis_audio", g + 0.15 * np.random.default_rng(2).standard_normal(len(g)), 0),
        ("klok_+300ppm", resample_poly(g, 10003, 10000), 0),
        ("klok_-300ppm", resample_poly(g, 9997, 10000), 0),
        ("zonder_vis", sstv.maak_robot36(orig, vis=False), 0),
        ("halverwege", g[int(48000 * 12.0):], 0),
        ("fm_20dB", via_fm(g, 20), 0),
        ("fm_12dB", via_fm(g, 12), 0),
        ("fm_9dB", via_fm(g, 9), 0),
        ("fm_7dB_offset2kHz", via_fm(g, 7, offset=2000), 0),
        ("twee_beelden", np.concatenate((g, np.zeros(48000 * 3), g)), 0),
        ("wegval_5s", via_fm_wegval(g, 12, [(9, 14)]), 0),
        ("wegval_10s", via_fm_wegval(g, 10, [(8, 18)]), 0),
        ("wegval_3x", via_fm_wegval(g, 9, [(3, 6.5), (12, 17), (25, 29)]), 0),
        ("signaal_weg", via_fm_wegval(g, 12, [(12, 60)]), 0),
        ("weg_en_nieuw", np.concatenate((via_fm_wegval(g[:48000 * 12], 12, [(8, 12)]), via_fm(g, 12, seed=5))), 0),
        ("alleen_ruis_fm", via_fm(np.zeros(48000 * 120), -20, seed=4), 0),
        ("alleen_ruis", 0.3 * np.random.default_rng(3).standard_normal(48000 * 40), 0),
    ]
    for naam, x, v in tests:
        dec = decodeer(np.asarray(x, np.float64), naam)
        fout = vergelijk(dec, orig, v)
        print(f"{naam:20s} beelden {len(dec.bewaard)}  regels {dec.info()['regel']:3d}  "
              f"afwijking {'-' if fout is None else f'{fout:5.1f}'}  {[os.path.basename(p) for p in dec.bewaard]}")


if __name__ == "__main__":
    main()
