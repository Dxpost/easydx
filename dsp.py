"""
Signaalbewerking voor EasyDX.

Keten per blok:
  ruwe IQ (1,536 MS/s)  -> overstuurdetectie
  -> [plek voor wideband noise blanker, stap 2]
  -> digitale mixer (NCO)  -> decimatie /8 (192 kHz) -> /4 (48 kHz)
  -> kanaalfilter (AM/SAM/LSB/USB/CW) -> demodulatie -> AGC -> volume
Breedband-FM (WFM, omroep en 3,5m): mixer -> /4 (384 kHz) -> breed kanaalfilter
  -> FM-demodulatie = multiplexsignaal (MPX):
       19 kHz pilot -> 38 kHz -> L-R ; L+R ; /8 (48 kHz) -> 50 us de-emfase -> L/R
       57 kHz -> /16 (24 kHz) -> RDS (zendernaam, radiotekst)
Meters: S-meter (kanaalvermogen), ruisvloer naast het kanaal, S/N.
"""
import os
import time
import numpy as np
import nr as nr_mod
import rds as rds_mod
import cw as cw_mod
import rtty as rtty_mod
import atis as atis_mod
import ais as ais_mod
import navtex as navtex_mod
import sstv as sstv_mod
import iss as iss_mod
import paden
import modeherkenning
from scipy.signal import firwin, upfirdn, lfilter, butter, lfilter_zi, oaconvolve

FS = 1_536_000          # samplerate dongle
D1, D2 = 8, 4           # decimatie -> 192 kHz -> 48 kHz
FA = FS // (D1 * D2)    # 48 kHz audio
BLOK = 65536            # samples per blok (~43 ms)

MODES = ["AM", "SAM", "SAM-L", "SAM-U", "FM", "WFM", "LSB", "USB", "CW", "RTTY"]
BREEDTES = [500, 1000, 2400, 3000, 4000, 4500, 5000, 6000, 8000, 9000, 10000, 12000, 16000]   # Hz
# WFM: 0 = AUTO (knijpt zelf bij last van buurzenders), daarna de stappen zoals op de TEF
BREEDTES_WFM = [0, 56000, 64000, 72000, 84000, 97000, 114000, 133000, 151000, 168000, 184000, 200000]
WFM_AUTO_START = 151000
DW = 4                  # WFM: decimatie /4 -> 384 kHz
FW = FS // DW
RDS_PERCENTIEL = 99.5   # RDS-piek = 99,5%-waarde van de envelop rond 57 kHz (sinds 1.15.15; was vermogen x 1,44)
CW_TOON = 700
RTTY_TOON = 1500        # RTTY: afgestemde frequentie (midden tussen de twee tonen) komt op 1500 Hz


def toon(mode):
    """Op welke toonhoogte (Hz) de afgestemde frequentie in het geluid komt."""
    return CW_TOON if mode == "CW" else RTTY_TOON if mode == "RTTY" else 0


class Decimator:
    """Stroomsgewijze FIR-decimator met behoud van fase tussen blokken."""

    def __init__(self, D, cutoff, fs, taps):
        self.D = D
        self.h = firwin(taps, cutoff, fs=fs).astype(np.float32)
        self.H = int(np.ceil((taps - 1) / D) * D)
        self.hist = np.zeros(self.H, np.complex64)

    def __call__(self, x):
        buf = np.concatenate((self.hist, x))
        y = upfirdn(self.h, buf, 1, self.D)
        k0 = self.H // self.D
        y = y[k0 : k0 + len(x) // self.D]
        self.hist = buf[-self.H:]
        return y.astype(np.complex64)


class FirStroom:
    def __init__(self, h):
        self.h = h
        self.hist = np.zeros(len(h) - 1, h.dtype)

    def __call__(self, x):
        buf = np.concatenate((self.hist, x.astype(self.h.dtype)))
        self.hist = buf[-(len(self.h) - 1):]
        if len(self.h) > 100:                   # lange filters via FFT (veel sneller)
            return oaconvolve(buf, self.h, "valid").astype(self.h.dtype)
        return np.convolve(buf, self.h, "valid")


class Vertraging:
    """Vaste vertraging in samples (om twee filterpaden gelijk te houden)."""

    def __init__(self, n, dtype=np.float64):
        self.hist = np.zeros(n, dtype)

    def __call__(self, x):
        buf = np.concatenate((self.hist, x))
        self.hist = buf[len(x):]
        return buf[: len(x)]


def kanaalfilter(mode, bw, taps=255):
    """Complex FIR: AM/SAM symmetrisch, USB/CW positief, LSB negatief."""
    if mode.startswith("AM") or mode.startswith("SAM") or mode == "FM":
        lo, hi = -bw / 2, bw / 2
    elif mode == "USB":
        lo, hi = 150, 150 + bw
    elif mode == "LSB":
        lo, hi = -150 - bw, -150
    else:  # CW / RTTY: rond de toonhoogte
        t = toon(mode)
        lo, hi = t - bw / 2, t + bw / 2
    half = (hi - lo) / 2
    fc = (hi + lo) / 2
    h = firwin(taps, half, fs=FA, window=("kaiser", 7.0))
    n = np.arange(taps) - (taps - 1) / 2
    return (h * np.exp(2j * np.pi * fc * n / FA)).astype(np.complex64), lo, hi


class Agc:
    def __init__(self):
        self.g = 1.0
        self.hang = 0

    def __call__(self, x, doel=0.25, maxg=2000.0):
        n = 64
        L = len(x)
        m = -(-L // n)
        if m == 0:
            return x
        xp = np.zeros(m * n, np.float32)
        xp[:L] = x
        piek = np.abs(xp.reshape(m, n)).max(axis=1) + 1e-9
        gains = np.empty(m, np.float32)
        g, hang = self.g, self.hang
        for i in range(m):
            gw = min(doel / piek[i], maxg)
            if gw < g:
                g = g + (gw - g) * 0.5          # snelle attack
                hang = 20                       # ~25 ms vasthouden
            elif hang > 0:
                hang -= 1
            else:
                g = g + (gw - g) * 0.004        # langzaam terug
            gains[i] = g
        self.g, self.hang = g, hang
        gs = np.repeat(gains, n)[:L]
        y = x * gs
        return np.clip(y, -0.95, 0.95)


class SamPll:
    """Synchrone AM met een echte PLL (2e orde, ~500 updates per seconde).
    Fasedetector = gemiddelde van de gederoteerde draaggolf over 2 ms, gewogen naar de
    draaggolfsterkte: in een fading-dip telt de ruis nauwelijks mee en houdt de PLL
    frequentie en fase vast (vliegwiel). Zoeken met een brede lus (25 Hz) en
    frequentiehulp, na vergrendelen smal (8 Hz) -> rustig bij zwakke zenders.
    Vervangt (1.14) de oude blokschatting, die bij zwakke zenders onrustig was, in
    SAM-L/U ook bij sterke zenders licht vervormde, en meer dan ±90 Hz naast de
    draaggolf niet meer vergrendelde."""

    BW_ZOEK, BW_VOLG = 25.0, 8.0

    def __init__(self, fs=FA, chunk=96):
        self.fs, self.c = fs, chunk
        self.T = chunk / fs
        self.n = np.arange(chunk)
        self.reset()

    def reset(self):
        self.fase = 0.0          # fase aan het begin van de volgende chunk (rad)
        self.w = 0.0             # draaggolffrequentie in rad per sample
        self.amp = 0.0           # langzaam gemiddelde draaggolfsterkte (~1 s)
        self.lock = 0.0          # 0 = zoekt, 1 = vergrendeld

    def _gains(self, bw):
        wn = 2 * np.pi * bw * self.T
        return 2 * 0.707 * wn, wn * wn       # fase, frequentie (per update)

    def __call__(self, y):
        L = len(y)
        fase_uit = np.empty(L)
        c, n = self.c, self.n
        wmax = 2 * np.pi * 450 / self.fs
        i = 0
        while i < L:
            m = min(c, L - i)
            fasen = self.fase + self.w * n[:m]
            zr = y[i:i + m] * np.exp(-1j * fasen)
            h = m // 2
            z1, z2 = complex(np.mean(zr[:h])), complex(np.mean(zr[h:]))
            zc = (z1 * h + z2 * (m - h)) / m
            fase_uit[i:i + m] = fasen
            a = abs(zc)
            self.amp = a if self.amp == 0 else 0.998 * self.amp + 0.002 * a
            gewicht = min(1.0, a / (self.amp + 1e-12))
            e = float(np.angle(zc)) * gewicht
            if gewicht > 0.5:                     # alleen beoordelen als de draaggolf er is
                self.lock = 0.98 * self.lock + 0.02 * (1.0 if abs(e) < 0.35 else 0.0)
            kp, ki = self._gains(self.BW_VOLG if self.lock > 0.8 else self.BW_ZOEK)
            if self.lock < 0.5 and gewicht > 0.5 and h > 0:
                # frequentiehulp: fasedraaiing binnen de chunk (1 ms) -> eenduidig tot ±500 Hz
                self.w += 0.3 * float(np.angle(z2 * np.conj(z1))) / h
            self.w = min(wmax, max(-wmax, self.w + ki * e / c))
            self.fase = float((self.fase + self.w * m + kp * e) % (2 * np.pi))
            i += m
        return (y * np.exp(-1j * fase_uit)).astype(np.complex64)

    def derotatie(self, y):
        return self(y)


class Ontvanger:
    def __init__(self):
        self.dec1 = Decimator(D1, 80_000, FS, 96)
        self.dec2 = Decimator(D2, 16_000, FS // D1, 64)
        # breedband-FM: eigen pad op 384 kHz
        self.dec_w = Decimator(DW, 140_000, FS, 64)
        self.bw_nu = WFM_AUTO_START          # werkelijke WFM-bandbreedte (bij AUTO wisselend)
        self.bw_auto = False
        self.buur_db = -60.0                 # buurzender (±100 kHz) t.o.v. de eigen zender
        self.buur_am_db = -60.0              # MG/KG: draaggolf op ±9/10 kHz t.o.v. de eigen draaggolf
        self.auto_teller = 0
        self.dec_wa = Decimator(FW // FA, 15_000, FW, 128)     # L+R (reëel) en L-R (imag) samen
        self.wde_b, self.wde_a = butter(1, 1 / (2 * np.pi * 50e-6), "lowpass", fs=FA)   # 50 us
        self.zi_wde = np.zeros((2, 1))
        self.whp_b, self.whp_a = butter(2, 25, "highpass", fs=FA)
        self.zi_whp = np.zeros((2, 2))
        # stereo: smal filter rond de 19 kHz-pilot (analytisch: alleen positieve frequenties)
        nt = 1023
        hp = firwin(nt, 700, fs=FW, window=("kaiser", 8.0))
        k = np.arange(nt) - (nt - 1) / 2
        self.pilot_f = FirStroom((hp * np.exp(2j * np.pi * 19_000 * k / FW)).astype(np.complex64))
        self.mpx_vertraging = Vertraging((nt - 1) // 2)
        self.pilot_db = 0.0
        self.mpx_pilot = self.mpx_rds = self.mpx_zwaai = 0.0
        self.am_neg = self.am_pos = 0.0
        self.scoop = False                   # MODULATIESCOOP open: omhullende bewaren
        self.mpx_spec_aan = False            # venster MPX-SPECTRUM open: spectrum 0-100 kHz bijhouden
        self.mpx_spec = None                 # 500 waarden (200 Hz per stap), dB t.o.v. 75 kHz zwaai
        self._mpx_spec_lin = None
        self.scoop_env = self.scoop_re = None
        self.am_houd = (0, 0)
        self.mpx_houd = 0
        self.meet_vorige = np.complex64(0)
        self.stereo = False
        self.stereo_b = 0.0                 # 0 = mono, 1 = volle stereo (zachte overgang bij zwakke zenders)
        self.mono = False                   # handmatig mono
        self.wfm_sql = False                # squelch in WFM (standaard uit, zoals op de TEF)
        self.auto_mode = False              # mode zelf herkennen (AM / FM / USB / LSB)
        self.mh = modeherkenning.ModeHerkenner()
        # RDS: 57 kHz naar 0 Hz, /16 -> 24 kHz
        self.rds_fase = 0.0
        self.dec_rds = Decimator(16, 2_600, FW, 256)
        self.rds = rds_mod.RdsDemod(FW // 16)
        # tweede RDS-pad op het brede multiplexsignaal (vóór het kanaalfilter). Als AUTO het
        # filter smal zet tegen een buurzender, snijdt dat de RDS (57 kHz) half weg; dit pad
        # heeft daar geen last van. De beste van de twee wordt getoond.
        self.rds_fase_b = 0.0
        self.dec_rds_b = Decimator(16, 2_600, FW, 256)
        self.rds_b = rds_mod.RdsDemod(FW // 16)
        self.breed_dc = 0.0                  # gemiddelde van het brede FM-signaal (kHz)
        self.iq_rest = 0                     # IQ-opname: nog op te nemen samples (384 kHz)
        self.iq_buf = []
        self.cw = cw_mod.CwDecoder(CW_TOON)        # morse -> tekst (alleen in CW-stand)
        self.rtty = rtty_mod.RttyDecoder()         # telex -> tekst (alleen in RTTY-stand)
        self.atis = atis_mod.AtisDecoder()         # ATIS/DSC van schepen (alleen FM op de marifoonband)
        self.atis_aan = False
        self.ais = ais_mod.AisDecoder()            # AIS van schepen (alleen FM op AIS 1/2)
        self.ais_aan = False
        self.navtex = navtex_mod.NavtexDecoder()    # NAVTEX (518/490/4209,5 kHz)
        self.navtex_aan = False
        self.dschf = navtex_mod.DscHfDecoder()      # DSC op MG/KG (2187,5 … 16804,5 kHz)
        self.dschf_aan = False
        self.sstv = sstv_mod.Robot36Decoder(os.path.join(paden.BASIS, "sstv"), "ISS")   # ISS-plaatjes (Robot 36)
        self.sstv_aan = False
        self.sstv_dop = 0                        # doppler waarop nu ontvangen wordt (Hz)
        self.sstv_filter = sstv_mod.DraaggolfFilter(iss_mod.F_SSTV)     # vaste storing in de buurt weghalen
        self.fm_altijd_open = False           # ISS: squelch altijd open (het signaal is vaak zwak)
        self.nco_fase = 0.0
        self.mode = None
        self.bw = None
        self.agc = Agc()
        self.sam = SamPll()
        self.dc = np.zeros(1)
        self.zi_dc = np.zeros(1)
        # Hoogdoorlaat voor AM/SAM/FM. Standaard zacht (80 Hz, 2e orde): DC en gerommel weg, de bas blijft.
        # Met NOTCH aan streng (200 Hz, 4e orde): brom van 50/100/150 Hz helemaal weg (wens tester 2 dec).
        self.hp_zacht = butter(2, 80, "highpass", fs=FA)
        self.hp_streng = butter(4, 200, "highpass", fs=FA)
        self.hp_b, self.hp_a = self.hp_zacht
        self.zi_hp = lfilter_zi(self.hp_b, self.hp_a) * 0.0
        self.zi_dc_ssb = np.zeros(1)
        self.zet_filter("AM", 6000)
        self.s_dbfs = -120.0
        self.ruis_dbfs = -120.0
        self.sn = 0.0
        self.ovl = False
        self.afwijking = None
        self.nb = False
        self.nb_drempel = 5.0          # puls = >5x het gemiddelde niveau
        self.nb_fractie = 0.0          # deel van de samples dat is weggeknipt (voor het display)
        self.nb_gem = None
        self.ruisfilter = nr_mod.RuisFilter()
        self.ruisfilter.nr = False
        self.ruisfilter.notch = False
        self.fm_vorige = np.complex64(1)
        self.fm_open = False
        self.fm_gain = 0.0
        self.fm_offset = 0.0
        self.squelch = False
        self.am_sql = False                  # AM-squelch (luchtvaart, boven 30 MHz)
        self.am_open = False
        self.am_hang = 0
        self.am_gain = 0.0
        # FM: de-emfase (laagdoorlaat ~3 kHz) tegen het hoge gesis
        self.de_b, self.de_a = butter(1, 3000, "lowpass", fs=FA)
        self.zi_de = np.zeros(1)
        self.clip = 0.0
        self.piek = 0.0

    def _hoogdoorlaat(self, a):
        """Bromfilter: zacht (80 Hz) of, met NOTCH aan, streng (200 Hz)."""
        b, a_ = self.hp_streng if getattr(self.ruisfilter, "notch", False) else self.hp_zacht
        if b is not self.hp_b:
            self.hp_b, self.hp_a = b, a_
            self.zi_hp = lfilter_zi(b, a_) * 0.0
        uit, self.zi_hp = lfilter(self.hp_b, self.hp_a, a, zi=self.zi_hp)
        return uit

    def zet_filter(self, mode, bw):
        if mode == self.mode and bw == self.bw:
            return
        self.mode, self.bw = mode, bw
        if mode == "WFM":
            self.bw_auto = bw == 0
            self.buur_db = -60.0
            self.auto_teller = 0
            self.chan = None
            self._wfm_kanaal(WFM_AUTO_START if bw == 0 else bw)
            self.zijband = None
            return
        h, self.lo, self.hi = kanaalfilter(mode, bw)
        self.chan = FirStroom(h)
        # SAM met zijbandkeuze: na het vergrendelen op de draaggolf alleen
        # de onderste (L) of bovenste (U) zijband doorlaten
        if mode in ("SAM-L", "SAM-U"):
            zh, _, _ = kanaalfilter("USB" if mode == "SAM-U" else "LSB", bw / 2 - 150)
            self.zijband = FirStroom(zh)
        else:
            self.zijband = None
        self.agc.g = min(self.agc.g, 50.0)

    def _wfm_kanaal(self, bw):
        """Steil kanaalfilter voor WFM; bij wisselen blijft de filtergeschiedenis staan (geen tik)."""
        h = firwin(191, bw / 2, fs=FW, window=("kaiser", 7.0)).astype(np.complex64)
        oud = self.chan
        self.chan = FirStroom(h)
        if oud is not None and len(oud.hist) == len(self.chan.hist):
            self.chan.hist = oud.hist.copy()
        self.bw_nu = bw
        self.lo, self.hi = -bw / 2, bw / 2

    def _wfm_auto(self):
        """AUTO-bandbreedte: hoe sterker de buurzender, hoe smaller het filter (zoals de TEF)."""
        # Afgesteld met metingen (zwakke zender + buurman op 100 kHz): zolang de buurman
        # zwakker is dan ±-5 dB maakt de breedte niets uit -> breed (stereo en RDS blijven).
        # Is hij even sterk of sterker, dan geeft 84 kHz 5-7 dB schoner geluid dan 151 kHz.
        # Nog smaller vervormt de eigen zender meer dan het helpt.
        r = self.buur_db
        if r < -9:
            doel = 151000
        elif r < -5:
            doel = 114000
        elif r < -2:
            doel = 97000
        else:
            doel = 84000
        if self.sn < 3:                      # zwak signaal: wat smaller geeft minder ruis
            doel = min(doel, 114000)
        if doel == self.bw_nu:
            self.auto_teller = 0
            return
        self.auto_teller += 1
        # smaller: snel (±0,2 s); breder: rustig (±0,6 s), anders gaat hij heen en weer
        if self.auto_teller >= (4 if doel < self.bw_nu else 14):
            stap = BREEDTES_WFM[1:]
            i, j = stap.index(self.bw_nu), stap.index(doel)
            self._wfm_kanaal(stap[i + (1 if j > i else -1)] if abs(j - i) > 1 and doel > self.bw_nu else doel)
            self.auto_teller = 0

    def verwerk(self, raw_u8, offset_hz, volume):
        """Geeft altijd stereo terug: (n, 2). Alleen WFM is echt stereo."""
        a = self._verwerk(raw_u8, offset_hz, volume)
        if a.ndim == 1:
            a = np.column_stack((a, a))
        return a

    def _verwerk(self, raw_u8, offset_hz, volume):
        """raw_u8: uint8 IQ interleaved. offset_hz: (gewenste f - middenfrequentie dongle)."""
        x = raw_u8.astype(np.float32)
        # overstuurdetectie op de ruwe ADC-waarden
        self.clip = float(np.count_nonzero((raw_u8 <= 1) | (raw_u8 >= 254))) / len(raw_u8)
        x = (x - 127.4) / 128.0
        # 'piek' zonder losse storingspulsen: 99,9e percentiel van de amplitude
        a = np.abs(x)
        k = int(len(a) * 0.999)
        self.piek = float(np.partition(a, k)[k])
        iq = (x[0::2] + 1j * x[1::2]).astype(np.complex64)

        # --- noise blanker: korte pulsen wegknippen op het BREDE signaal, vóór het filter ---
        if self.nb:
            iq = self._noise_blanker(iq)
        else:
            self.nb_fractie = 0.0

        # mixer: gewenst signaal naar 0 Hz (CW/RTTY: naar +toon)
        f_mix = offset_hz - toon(self.mode)
        w = -2 * np.pi * f_mix / FS
        n = np.arange(len(iq), dtype=np.float64)
        iq = iq * np.exp(1j * (self.nco_fase + w * n)).astype(np.complex64)
        self.nco_fase = float((self.nco_fase + w * len(iq)) % (2 * np.pi))

        if self.mode == "WFM":
            b = self.dec_w(iq)                   # 384 kHz complex, ±192 kHz
            if self.iq_rest > 0:                 # IQ-opname (voor het verbeteren van RDS op echte zenders)
                self.iq_buf.append(b[:self.iq_rest].copy())
                self.iq_rest -= min(len(b), self.iq_rest)
            self._meters(b, FW)
            return (self._wfm(self.chan(b), b) * volume).astype(np.float32)   # al stereo (n, 2)

        b = self.dec2(self.dec1(iq))             # 48 kHz complex, ±24 kHz
        if self.ais_aan:
            self.ais.voed(b)                     # AIS: eigen filter op het brede signaal
        if self.navtex_aan:
            self.navtex.voed(b, toon(self.mode))   # NAVTEX/DSC: eigen smal filter rond de afgestemde frequentie
        if self.dschf_aan:
            self.dschf.voed_iq(b, toon(self.mode))
        self._meters(b)
        if self.auto_mode:
            self.mh.voed(b, float(toon(self.mode)))
        y = self.chan(b)

        if self.mode.startswith("AM") or self.mode.startswith("SAM"):
            self._am_mod(y)
            if self.mode == "AM":
                a = np.abs(y)
                d = self.sam.derotatie(y) if self.scoop else None   # alleen voor de scoop
            elif self.mode == "SAM":
                d = self.sam.derotatie(y)
                a = np.real(d)
            else:
                d = self.sam.derotatie(y)
                z = self.zijband(d)
                a = 2.0 * np.real(z)
            if self.scoop and d is not None:
                self._scoop_vul(y, d)
            a = a.astype(np.float64)
            a = self._hoogdoorlaat(a)
            audio = a.astype(np.float32)
        elif self.mode == "FM":
            if self.sstv_aan:
                y = self.sstv_filter(b, y, self.sstv_dop)
            return (self._fm(y) * volume).astype(np.float32)
        else:
            if self.mode == "CW":
                self.cw.voed(y, self.lo, self.hi)
            elif self.mode == "RTTY":
                self.rtty.voed(np.real(y))
            audio = np.real(y).astype(np.float32)

        audio = self._ruisfilters(audio)
        audio = self.agc(audio)
        if self.am_sql and (self.mode.startswith("AM") or self.mode.startswith("SAM")):
            audio = self._am_squelch(audio)
        elif self.mode.startswith("AM") or self.mode.startswith("SAM"):
            self.squelch = False
        return (audio * volume).astype(np.float32)

    def _am_squelch(self, audio):
        """AM-squelch zoals op een scanner: stil tot er een draaggolf is (S/N > 6 dB), dicht
        bij S/N < 3 dB, met ± 0,4 s nalooptijd zodat korte dipjes tussen woorden niet afknippen."""
        if self.sn > 6.0:
            self.am_open, self.am_hang = True, 10          # 10 blokken van 43 ms
        elif self.sn < 3.0:
            if self.am_hang > 0:
                self.am_hang -= 1
            else:
                self.am_open = False
        self.squelch = not self.am_open
        doel = 1.0 if self.am_open else 0.0
        g = np.linspace(self.am_gain, doel, len(audio)) if doel != self.am_gain else np.full(len(audio), doel)
        self.am_gain = doel
        return (audio * g).astype(np.float32)

    def _ruisfilters(self, audio):
        rf = self.ruisfilter
        if rf.nr or rf.notch:
            return rf(audio)
        rf.inbuf = np.zeros_like(rf.inbuf)       # klaar voor de volgende keer aanzetten
        rf.outbuf = np.zeros_like(rf.outbuf)
        return audio

    def _noise_blanker(self, iq):
        """Pulsen (tikken van schakelaars, pompen, bougies) zijn heel kort en heel sterk.
        Op het brede signaal (1,5 MHz) zijn ze nog maar een paar samples lang; die
        worden op nul gezet voordat het smalle filter ze uitsmeert."""
        a = np.abs(iq)
        gem = float(np.mean(a))
        self.nb_gem = gem if self.nb_gem is None else 0.9 * self.nb_gem + 0.1 * gem
        # glijdend gemiddelde over 256 samples (~0,17 ms) volgt sterke draaggolven
        k = 256
        c = np.cumsum(np.concatenate(([0.0], a.astype(np.float64))))
        lok = (c[k:] - c[:-k]) / k
        lok = np.concatenate((np.full(k // 2, lok[0]), lok, np.full(len(a) - len(lok) - k // 2, lok[-1])))
        basis = np.maximum(lok, self.nb_gem)
        puls = a > self.nb_drempel * basis
        if puls.any():
            # een paar samples marge rond elke puls
            puls = np.convolve(puls.astype(np.float32), np.ones(9, np.float32), "same") > 0
            iq = iq.copy()
            iq[puls] = 0
        self.nb_fractie = float(puls.mean())
        return iq

    def _fm(self, y):
        """Smalle FM (27 MHz, 10m): faseverschil -> frequentie -> geluid, met squelch."""
        z = np.concatenate(([self.fm_vorige], y))
        self.fm_vorige = y[-1]
        d = np.angle(z[1:] * np.conj(z[:-1])).astype(np.float64)   # rad per sample
        hz = d * FA / (2 * np.pi)
        if self.atis_aan:
            self.atis.voed(hz)                     # vóór de de-emfase: ATIS/DSC-tonen 1300/2100 Hz
        if self.sstv_aan:
            self.sstv.voed(hz)                     # ISS: SSTV-plaatjes (Robot 36), los van de squelch
        # automatische squelch op S/N, met hysterese
        if self.fm_altijd_open:
            self.fm_open = True
        elif self.fm_open and self.sn < 4.0:
            self.fm_open = False
        elif not self.fm_open and self.sn > 7.0:
            self.fm_open = True
        self.squelch = not self.fm_open
        if self.fm_open:
            # afstemindicator: gemiddelde frequentie = draaggolf-afwijking
            self.fm_offset += 0.2 * (float(np.median(hz)) - self.fm_offset)
        a, self.zi_de = lfilter(self.de_b, self.de_a, hz / 2500.0 * 0.35, zi=self.zi_de)
        a = self._hoogdoorlaat(a)
        # zacht open/dicht (geen klik)
        doel = 1.0 if self.fm_open else 0.0
        g = np.linspace(self.fm_gain, doel, len(a)) if doel != self.fm_gain else np.full(len(a), doel)
        self.fm_gain = doel
        return np.clip(self._ruisfilters((a * g).astype(np.float32)), -0.95, 0.95).astype(np.float32)

    def rds_dec(self):
        """De RDS-decoder die het nu het best doet (meeste goede groepen de laatste 8 s)."""
        a, b = self.rds.dec, self.rds_b.dec
        if abs(self.breed_dc) >= 12.0:
            return a
        if a.pi is not None and b.pi is not None and a.pi != b.pi and a.score() > 0:
            return a                            # twee verschillende zenders: het smalle pad vertrouwen
        return b if b.score() > a.score() + 1 else a

    def nieuw_station(self):
        """Na verstemmen: RDS en stereo opnieuw beginnen."""
        self.rds.reset()
        self.rds_b.reset()
        self.mh.reset()
        self.sam.reset()
        self.rtty.reset()
        self.atis.reset()
        self.ais.reset()
        self.navtex.reset()
        self.dschf.reset()
        self.sstv.reset()                          # half ISS-plaatje: wordt nog bewaard als het groot genoeg is
        self.stereo = False
        self.stereo_b = 0.0
        self.pilot_db = 0.0
        self.mpx_pilot = self.mpx_rds = self.mpx_zwaai = 0.0
        self.mpx_houd = 0

    def _am_mod(self, y):
        """AM-modulatiediepte in %: uit de omhullende van het kanaal.
        Draaggolf = gemiddelde; negatieve piek = hoe ver de omhullende naar 0 zakt (100% = helemaal),
        positieve piek = hoe ver hij boven de draaggolf uitkomt. Piek 1 s vastgehouden, daarna zakkend.
        Bij een zwak signaal telt de ruis mee (waarden te hoog)."""
        env = np.abs(y).astype(np.float64)
        c = float(env.mean())
        if c <= 0 or len(env) < 64:
            return
        lo, hi = np.percentile(env, (0.5, 99.5))
        neg = min(max((1.0 - lo / c) * 100.0, 0.0), 100.0)
        pos = min(max((hi / c - 1.0) * 100.0, 0.0), 200.0)
        # elk zijn eigen 'vasthouden' (± 1 s), daarna rustig zakken
        self.am_neg, hn = self._piek_houd(neg, self.am_neg, self.am_houd[0])
        self.am_pos, hp = self._piek_houd(pos, self.am_pos, self.am_houd[1])
        self.am_houd = (hn, hp)

    def _scoop_vul(self, y, d):
        """MODULATIESCOOP: omhullende en 'audio' (draaggolf in fase, met teken)
        t.o.v. de draaggolf, 600 punten (± 40 ms). Uit het teken zie je oversturing (fase-omkering)."""
        env = np.abs(y).astype(np.float64)
        c = float(env.mean())
        if c <= 0:
            return
        stap = max(1, len(env) // 600)
        self.scoop_env = (env[::stap][:600] / c).astype(np.float32)
        self.scoop_re = (np.real(d)[::stap][:600] / c).astype(np.float32)

    @staticmethod
    def _piek_houd(nu, oud, houd):
        if nu >= oud:
            return nu, 23
        if houd > 0:
            return oud, houd - 1
        return max(nu, oud * 0.9), 0

    @staticmethod
    def _rds_piek(x):
        """RDS-zwaai in kHz (piek): envelop van het 57 kHz-signaal (54,6-59,4 kHz), 99,5%-waarde,
        gecorrigeerd voor de ruis in een even brede strook ernaast (61,8-66,6 kHz).
        Getest (nagebootst, 2/3/4 kHz): normale RDS-vorm 1,99/2,99/3,98; steiler gefilterde encoder
        1,91/2,86/3,82 (oude methode 1,55/2,39/3,21)."""
        M = len(x)
        X = np.fft.fft(x - np.mean(x))
        f = np.fft.fftfreq(M, 1 / FW)
        rand = M // 16                                  # randen van het blok niet meetellen

        def env(lo, hi):
            return np.abs(np.fft.ifft(np.where((f > lo) & (f < hi), 2 * X, 0)))[rand:M - rand]
        e = env(54_600, 59_400)
        en = env(61_800, 66_600)
        ps = float(np.mean(e ** 2))
        if ps <= 0:
            return 0.0
        k = np.sqrt(max(ps - float(np.mean(en ** 2)), 0.0) / ps)
        return float(np.percentile(e, RDS_PERCENTIEL)) * k * 75.0

    def _wfm(self, y, breed=None):
        """Breedband-FM (omroep 87,5-108 en de 3,5m-band eronder): stereo + RDS.
        Geeft (n, 2) terug: links en rechts. `breed` = hetzelfde signaal vóór het kanaalfilter,
        alleen gebruikt voor de modulatiemeter (zwaai/pilot/RDS)."""
        z = np.concatenate(([self.fm_vorige], y))
        self.fm_vorige = y[-1]
        mpx = np.angle(z[1:] * np.conj(z[:-1])).astype(np.float64) * FW / (2 * np.pi) / 75_000.0
        # Modulatiemeter: eigen FM-demodulatie op het brede signaal (±140 kHz, vóór het luisterfilter).
        # Het luisterfilter (AUTO 84-151 kHz) knipt de buitenste zijbanden af, waardoor pilot, RDS
        # en zwaai te laag uitvallen. Getest met de demozender: pilot 6,7 (echt 6,75), zwaai 69 (67-68).
        if breed is not None:
            zb = np.concatenate(([self.meet_vorige], breed))
            self.meet_vorige = breed[-1]
            mpx_m = np.angle(zb[1:] * np.conj(zb[:-1])).astype(np.float64) * FW / (2 * np.pi) / 75_000.0
        else:
            mpx_m = mpx
        if self.fm_open and self.sn < 2.0:      # S/N sinds 1.8.1 zonder ruisfout (was ±13 dB te hoog)
            self.fm_open = False
        elif not self.fm_open and self.sn > 5.0:
            self.fm_open = True
        self.squelch = not self.fm_open
        if self.bw_auto:
            self._wfm_auto()
        if self.fm_open:
            self.fm_offset += 0.2 * (float(np.mean(mpx)) * 75_000.0 - self.fm_offset)

        # --- pilot (19 kHz) zoeken in het spectrum van het multiplexsignaal
        N = len(mpx)
        if N >= 4096:
            P = np.abs(np.fft.rfft(mpx[:16384] * np.hanning(min(N, 16384)))) ** 2
            fr = np.fft.rfftfreq(min(N, 16384), 1 / FW)
            piek = P[(fr > 18_950) & (fr < 19_050)].max()
            naast = np.median(P[((fr > 16_500) & (fr < 18_600)) | ((fr > 19_400) & (fr < 21_500))]) + 1e-20
            self.pilot_db += 0.3 * (10 * np.log10(piek / naast) - self.pilot_db)
            if mpx_m is not mpx:
                Pm = np.abs(np.fft.rfft(mpx_m[:16384] * np.hanning(min(N, 16384)))) ** 2
            else:
                Pm = P
            # --- MPX-metingen zoals op een modulatiemeter :
            # pilot en RDS als zwaai in kHz (piek), ruis ernaast eraf.
            M = min(N, 16384)
            sw2 = float(np.sum(np.hanning(M) ** 2))
            def band_khz(lo, hi, rlo, rhi):
                sel = (fr > lo) & (fr < hi)
                ruis = np.median(Pm[(fr > rlo) & (fr < rhi)]) * int(np.count_nonzero(sel))
                S = max(float(Pm[sel].sum()) - float(ruis), 0.0)
                return float(np.sqrt(4.0 * S / (M * sw2))) * 75.0
            p_k = band_khz(18_900, 19_100, 16_500, 18_600)
            # RDS: de echte piek direct meten (envelop rond 57 kHz) i.p.v. vermogen x vaste factor 1,44.
            # Elke RDS-encoder vormt het signaal anders; met een vaste factor klopte het bij sommige zenders
            # niet (DEVA 4,0 tegen 3,15, 17 nov). Ruis ernaast (61,8-66,6 kHz, zelfde breedte) wordt eraf gehaald.
            r_k = self._rds_piek(mpx_m[:M])
            if self.mpx_spec_aan:
                # MPX-spectrum 0-100 kHz in stappen van 200 Hz (hoogste waarde per stap, zodat pilot en RDS
                # als piek zichtbaar blijven), gemiddeld over een paar blokken; schaal: zwaai t.o.v. 75 kHz
                amp2 = 4.0 * Pm / (M * sw2)                     # (zwaai/75 kHz)^2 per bin
                stap = 200.0
                idx = np.minimum((fr / stap).astype(int), 10**9)
                sel = fr < 100_000
                bak = np.zeros(500)
                np.maximum.at(bak, idx[sel], amp2[sel])
                if self._mpx_spec_lin is None or len(self._mpx_spec_lin) != 500:
                    self._mpx_spec_lin = bak
                else:
                    self._mpx_spec_lin = 0.7 * self._mpx_spec_lin + 0.3 * bak
                self.mpx_spec = 10 * np.log10(self._mpx_spec_lin + 1e-12)
            else:
                self.mpx_spec = self._mpx_spec_lin = None
            self.mpx_pilot += 0.3 * (p_k - self.mpx_pilot)
            self.mpx_rds += 0.3 * (r_k - self.mpx_rds)
        # totale zwaai: piek (99,9%) van het multiplexsignaal, 1 s vastgehouden en daarna rustig zakkend
        if N >= 1024:
            pk = float(np.percentile(np.abs(mpx_m - np.mean(mpx_m)), 99.9)) * 75.0
            self.mpx_zwaai = max(pk, self.mpx_zwaai * (0.85 if self.mpx_houd <= 0 else 1.0))
            self.mpx_houd = 23 if pk >= self.mpx_zwaai else self.mpx_houd - 1   # 23 blokken = ±1 s
        if self.stereo and self.pilot_db < 12:
            self.stereo = False
        elif not self.stereo and self.pilot_db > 20:
            self.stereo = True
        # zwakke zender: geleidelijk naar mono (stereo ruist veel meer)
        doel_b = 0.0 if (self.mono or not self.stereo or self.bw_nu < 120_000) else float(np.clip((self.sn - 1.0) / 12.0, 0.0, 1.0))
        b_oud = self.stereo_b
        self.stereo_b += 0.3 * (doel_b - self.stereo_b)

        # --- L-R: 38 kHz = dubbele pilotfase
        pc = self.pilot_f(mpx.astype(np.complex64))
        md = self.mpx_vertraging(mpx)
        if self.stereo_b > 0.005:
            u = pc / (np.abs(pc) + 1e-9)
            sub38 = -np.imag(u * u)                      # sin(2 x pilotfase)
            verschil = 2.0 * md * sub38
        else:
            verschil = np.zeros_like(md)

        # --- RDS: 57 kHz naar 0 Hz en /16
        w = -2 * np.pi * 57_000 / FW
        n = np.arange(N, dtype=np.float64)
        rz = md * np.exp(1j * (self.rds_fase + w * n))
        self.rds_fase = float((self.rds_fase + w * N) % (2 * np.pi))
        if self.fm_open:
            self.rds(self.dec_rds(rz.astype(np.complex64)))
        # Is het brede signaal wel van ónze zender? Wint een sterkere buurzender (FM-vangeffect),
        # dan schuift het gemiddelde van de demodulator richting ±100 kHz en zou dit pad de RDS
        # van de búúr lezen. Dan dit pad niet gebruiken.
        if breed is not None:
            self.breed_dc += 0.3 * (float(np.mean(mpx_m)) * 75.0 - self.breed_dc)
        if breed is not None and self.fm_open and self.bw_nu < 150_000 and abs(self.breed_dc) < 12.0:
            rzb = mpx_m * np.exp(1j * (self.rds_fase_b + w * n))
            self.rds_fase_b = float((self.rds_fase_b + w * N) % (2 * np.pi))
            self.rds_b(self.dec_rds_b(rzb.astype(np.complex64)))

        # --- L+R en L-R samen decimeren naar 48 kHz, de-emfase, L/R maken
        a = self.dec_wa((md + 1j * verschil).astype(np.complex64))
        som_vers = np.vstack((np.real(a), np.imag(a))).astype(np.float64) * 0.5
        som_vers, self.zi_wde = lfilter(self.wde_b, self.wde_a, som_vers, axis=1, zi=self.zi_wde)
        som_vers, self.zi_whp = lfilter(self.whp_b, self.whp_a, som_vers, axis=1, zi=self.zi_whp)
        som, vers = som_vers
        bb = np.linspace(b_oud, self.stereo_b, len(som))
        if self.stereo_b < 0.005 and b_oud < 0.005:
            som = self._ruisfilters(som.astype(np.float32)).astype(np.float64)   # NR/NOTCH alleen in mono
        L, R = som + bb * vers, som - bb * vers
        doel = 1.0 if (self.fm_open or not self.wfm_sql) else 0.0       # squelch staat standaard uit in WFM
        g = np.linspace(self.fm_gain, doel, len(L)) if doel != self.fm_gain else np.full(len(L), doel)
        self.fm_gain = doel
        return np.clip(np.column_stack((L * g, R * g)), -0.95, 0.95).astype(np.float32)

    def _meters(self, b, fs=FA):
        N = 2048
        if len(b) < N:
            return
        seg = b[:N] * np.hanning(N).astype(np.float32)
        P = np.abs(np.fft.fftshift(np.fft.fft(seg))) ** 2 / (N * 0.375 * N)
        fr = np.fft.fftshift(np.fft.fftfreq(N, 1 / fs))
        if self.mode in ("CW", "RTTY"):
            t = toon(self.mode)
            fr = fr - t
            lo, hi = self.lo - t, self.hi - t
        else:
            lo, hi = self.lo, self.hi
        if fs != FA:
            # WFM: het decimatiefilter (dec_w) dempt de randen van het spectrum al; zonder
            # correctie lijkt de ruis daar lager en geeft alleen ruis al een S/N van ±9 dB.
            if getattr(self, "_hw2", None) is None or len(self._hw2) != N:
                from scipy.signal import freqz
                _, H = freqz(self.dec_w.h, worN=fr, fs=FS)
                self._hw2 = np.abs(H) ** 2
            Pn = P / np.maximum(self._hw2, 1e-3)    # gecorrigeerd: alleen voor de ruisschatting
            vlak = self._hw2 > 0.3                  # alleen waar het filter nog doorlaat
        else:
            Pn = P
        in_k = (fr >= lo) & (fr <= hi)
        if fs == FA:
            rand, rand_max = 1500, 20_000
        else:                                   # WFM: ruis naast het brede kanaal
            rand, rand_max = 15_000, 175_000
        buiten = ((fr > hi + rand) | (fr < lo - rand)) & (np.abs(fr) < rand_max)
        if fs != FA:
            buiten &= vlak
        if not buiten.any():
            ruis_bin = 1e-14
        elif fs == FA:
            ruis_bin = np.median(P[buiten]) / np.log(2)            # mediaan -> gemiddelde ruis
        else:
            # WFM: naast het kanaal zitten vaak buurzenders; die zijn geen ruis.
            # Het laagste vijfde deel van de bins is ruis (factor 0,223 = 20e percentiel van ruis).
            ruis_bin = np.percentile(Pn[buiten], 20) / 0.223
        sig = P[in_k].sum()
        ruis = ruis_bin * max(in_k.sum(), 1)
        s_db = 10 * np.log10(sig + 1e-14)
        r_db = 10 * np.log10(ruis + 1e-14)
        sn = 10 * np.log10(max(sig - ruis, 1e-14) / ruis)
        a = 0.35
        self.s_dbfs += a * (s_db - self.s_dbfs)
        self.ruis_dbfs += a * (r_db - self.ruis_dbfs)
        self.sn += a * (max(sn, 0.0) - self.sn)
        if fs != FA:
            # buurzenders op ±100 kHz: vermogen rond 90-130 kHz t.o.v. de kern van de eigen zender
            kern_p = P[np.abs(fr) < 30_000].mean() + 1e-20
            plus = P[(fr > 90_000) & (fr < 130_000)].mean()
            min_ = P[(fr < -90_000) & (fr > -130_000)].mean()
            buur = max(plus, min_)
            if buur < 2.0 * ruis_bin:            # niet boven de ruis: geen buurzender
                r = -60.0
            else:
                r = 10 * np.log10(buur / kern_p)
            self.buur_db += 0.25 * (r - self.buur_db)
        elif self.mode.startswith("AM") or self.mode.startswith("SAM"):
            # buurzender (SINPO 'I'): sterkste draaggolf rond ±9/10 kHz t.o.v. de eigen draaggolf
            eigen = P[np.abs(fr) < 150].max() + 1e-20
            r = -60.0
            for kant in (1, -1):
                m = (kant * fr > 8500) & (kant * fr < 10500)
                if m.any():
                    pk = P[m].max()
                    if pk > 10.0 * ruis_bin:            # duidelijk boven de ruis
                        r = max(r, 10 * np.log10(pk / eigen))
            self.buur_am_db += 0.25 * (r - self.buur_am_db)
        self._draaggolf(P, fr)

    def _draaggolf(self, P, fr):
        """Afstemindicator: hoeveel Hz zit de draaggolf naast de afstemming?
        Positief = station ligt hoger = je staat te laag."""
        if self.mode in ("FM", "WFM"):
            self.afwijking = self.fm_offset if self.fm_open else None
            return
        if not (self.mode.startswith("AM") or self.mode.startswith("SAM") or self.mode == "CW"):
            self.afwijking = None
            return
        zoek = min(self.bw / 2, 4000) if self.mode != "CW" else self.bw / 2
        m = np.abs(fr) <= zoek
        if m.sum() < 5:
            self.afwijking = None
            return
        Pm, fm = P[m], fr[m]
        i = int(np.argmax(Pm))
        boven_ruis = 10 * np.log10(Pm[i] / (np.median(Pm) + 1e-14))
        if boven_ruis < 15 or i == 0 or i == len(Pm) - 1:
            self.afwijking_teller = getattr(self, "afwijking_teller", 0) + 1
            if self.afwijking_teller > 6:      # ~0,25 s geen draaggolf
                self.afwijking = None
            return
        self.afwijking_teller = 0
        # parabolische interpolatie op log-schaal voor nauwkeurigheid < 1 bin
        a, b, c = np.log(Pm[i - 1] + 1e-20), np.log(Pm[i] + 1e-20), np.log(Pm[i + 1] + 1e-20)
        d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        f0 = float(fm[i] + d * (fm[1] - fm[0]))
        if self.afwijking is None or abs(f0 - self.afwijking) > 200:
            self.afwijking = f0
        else:
            self.afwijking += 0.3 * (f0 - self.afwijking)


class DemoBron:
    """Kunstmatige antenne voor testen zonder dongle: AM-zenders + 'pomp'-storing."""

    def __init__(self):
        self.t = 0
        self.mid = 1_000_000
        self.rng = np.random.default_rng(1)
        # om de kalibratie te testen: DX_DEMO_PPM=58 doet alsof het kristal 58 ppm te snel loopt
        self.kristal_fout = float(os.environ.get("DX_DEMO_PPM", "0") or 0)
        self.ppm = 0

    def zet_ppm(self, ppm):
        self.ppm = int(round(ppm))

    def zet_frequentie(self, f):
        self.mid = f * (1 + (self.kristal_fout - self.ppm) / 1e6)

    # --- demo-zender met stereo en RDS
    def _rds_bits(self):
        def blok(data, off):
            return [(w >> i) & 1 for w in [(data << 10) | (rds_mod.crc(data) ^ rds_mod.OFFSET[off])] for i in range(25, -1, -1)]
        pi, pty = 0x8201, 10
        rt = "EasyDX demo - stereo + RDS test".ljust(64)
        bits = []
        # lopende zendernaam (zoals veel piraten): drie woorden na elkaar, elk 3x heel uitgezonden
        for ps in ("DEMO FM ", " EASYDX ", "RDS TEST"):
            for _ in range(3):
                for seg in range(4):
                    b = (0 << 12) | (pty << 5) | (1 << 3) | seg
                    d = (ord(ps[seg * 2]) << 8) | ord(ps[seg * 2 + 1])
                    bits += blok(pi, "A") + blok(b, "B") + blok(0xE0CD, "C") + blok(d, "D")
        for seg in range(16):
            b = (2 << 12) | (pty << 5) | seg
            c = (ord(rt[seg * 4]) << 8) | ord(rt[seg * 4 + 1])
            d = (ord(rt[seg * 4 + 2]) << 8) | ord(rt[seg * 4 + 3])
            bits += blok(pi, "A") + blok(b, "B") + blok(c, "C") + blok(d, "D")
        if sum(bits) % 2:                 # differentiële codering moet rond kunnen lopen
            bits = bits + bits
        enc, v = [], 0
        for d in bits:
            v ^= d
            enc.append(v)
        return np.array(enc, np.float64) * 2 - 1

    def _stereo_fase(self, t):
        if not hasattr(self, "rds_sym"):
            self.rds_sym = self._rds_bits()
            self.st_fase = 0.0
        L = np.sin(2 * np.pi * 1000 * t)
        R = np.sin(2 * np.pi * 400 * t)
        ph = 2 * np.pi * 19_000 * t
        chip = np.floor(t * 2 * rds_mod.BITRATE).astype(np.int64)
        sym = self.rds_sym[(chip // 2) % len(self.rds_sym)] * np.where(chip % 2 == 0, 1.0, -1.0)
        mpx = 0.8 * ((L + R) / 2 + (L - R) / 2 * np.sin(2 * ph)) + 0.09 * np.sin(ph) + 0.04 * sym * np.sin(3 * ph)
        fase = self.st_fase + np.cumsum(2 * np.pi * 75_000 * mpx / FS)
        self.st_fase = float(fase[-1] % (2 * np.pi))
        return fase

    def _rtty_fase(self, t):
        """Fase van een demo-telexzender: mark +225 Hz, space -225 Hz, 50 baud, stopbit 1,5."""
        if not hasattr(self, "rtty_bits"):
            tekst = "CQ CQ DE DEMO EASYDX RTTY TEST - WIND NW 5 - 1012 HPA - "
            halve = [1] * 6
            figs = False
            for ch in tekst:
                if ch in rtty_mod.LTRS and ch != "\0":
                    codes = ([0x1F] if figs and ch != " " else []) + [rtty_mod.LTRS.index(ch)]
                    figs = False                     # (spatie: de ontvanger gaat zelf terug naar letters)
                else:
                    codes = ([] if figs else [0x1B]) + [rtty_mod.FIGS.index(ch)]
                    figs = True
                for c in codes:
                    halve += [0, 0] + sum([[(c >> k) & 1] * 2 for k in range(5)], []) + [1, 1, 1]
            self.rtty_bits = np.array(halve, np.float64) * 2 - 1
            self.rtty_fase0 = 0.0
        b = self.rtty_bits[(t * 100).astype(np.int64) % len(self.rtty_bits)]
        fase = self.rtty_fase0 + np.cumsum(2 * np.pi * 225 * b / FS)
        self.rtty_fase0 = float(fase[-1] % (2 * np.pi))
        return fase

    def _atis_fase(self, t):
        """Demo-schip op de marifoon: 1,5 s 'spraak', dan het ATIS-stootje (zoals een echte marifoon na
        het loslaten van de zendknop), dan 3,5 s stil. Twee schepen om de beurt (verzonnen codes)."""
        if not hasattr(self, "atis_audio"):
            A = 48_000
            delen, aan = [], []
            for code in ("9244999901", "9211999902"):
                n = int(1.5 * A)
                k = np.arange(n) / A
                stem = 0.5 * np.sin(2 * np.pi * np.cumsum(500 + 150 * np.sin(2 * np.pi * 4 * k)) / A)
                bits = np.array(atis_mod.maak_bits(atis_mod.atis_bericht(code)))
                m = int(len(bits) * A / 1200)
                f = np.where(bits[(np.arange(m) * 1200 // A)] == 1, 1300.0, 2100.0)
                toon = np.sin(2 * np.pi * np.cumsum(f) / A)
                stil = np.zeros(int(0.15 * A))
                uit = np.zeros(int(3.5 * A))
                delen += [stem, toon, stil, uit]
                aan += [np.ones(n + m + len(stil)), np.zeros(len(uit))]
            a = np.concatenate(delen)
            a = np.gradient(a) * A / (2 * np.pi * 1700)        # voorkant van de zender: 6 dB/octaaf
            self.atis_audio, self.atis_aan_pat = a, np.concatenate(aan)
            self.atis_fase0 = 0.0
        i = (t * 48_000).astype(np.int64) % len(self.atis_audio)
        fase = self.atis_fase0 + np.cumsum(2 * np.pi * 3000 * self.atis_audio[i] / FS)
        self.atis_fase0 = float(fase[-1] % (2 * np.pi))
        return self.atis_aan_pat[i], fase

    def _iss_fase(self, t):
        """Demo-ISS: elke 60 s een Robot 36-testbeeld (38 s), daarna 22 s geen draaggolf; alleen
        tijdens een (nagebootste) overkomst."""
        if not hasattr(self, "iss_audio"):
            g = sstv_mod.maak_robot36(sstv_mod.testbeeld(), stilte_ms=200)
            n = 60 * 48_000
            a = np.zeros(n)
            a[:len(g)] = g / 0.5
            aan = np.zeros(n)
            aan[:len(g)] = 1.0
            self.iss_audio, self.iss_aan_pat, self.iss_fase0 = a, aan, 0.0
        i = (t * 48_000).astype(np.int64) % len(self.iss_audio)
        fase = self.iss_fase0 + np.cumsum(2 * np.pi * 3000 * self.iss_audio[i] / FS)
        self.iss_fase0 = float(fase[-1] % (2 * np.pi))
        boven = iss_mod.demo_boven(time.time())
        return self.iss_aan_pat[i] * boven, fase

    def _ais_fase(self, t):
        """Demo-AIS op 161,975 MHz: een vrachtschip (positie + naam) en een plezierjacht, om de 4 s."""
        if not hasattr(self, "ais_dev"):
            A = 48_000
            dev = np.zeros(4 * A)
            aan = np.zeros(4 * A)
            ms = [(0.3, {"type": 1, "mmsi": "244999801", "lat": 52.47, "lon": 5.69, "sog": 8.4, "cog": 30.0}),
                  (1.3, {"type": 5, "mmsi": "244999801", "naam": "DEMO VAART", "roepnaam": "PD9999", "soort": 79,
                         "bestemming": "AMSTERDAM"}),
                  (2.3, {"type": 18, "mmsi": "244999802", "lat": 52.36, "lon": 5.60, "sog": 4.0, "cog": 210.0})]
            for t0, m in ms:
                bits = ais_mod.nrzi(ais_mod.maak_frame_bits(ais_mod.maak_bericht(m)))
                f = np.diff(ais_mod.gmsk_fase(bits), prepend=0.0) * A / (2 * np.pi)
                i = int(t0 * A)
                dev[i:i + len(f)] = f
                aan[i:i + len(f)] = 1
            self.ais_dev, self.ais_aan_pat, self.ais_fase0 = dev, aan, 0.0
        i = (t * 48_000).astype(np.int64) % len(self.ais_dev)
        fase = self.ais_fase0 + np.cumsum(2 * np.pi * self.ais_dev[i] / FS)
        self.ais_fase0 = float(fase[-1] % (2 * np.pi))
        return self.ais_aan_pat[i], fase

    def _fsk100_fase(self, t, soort):
        """Demo op MG/KG, 100 bit/s FSK ± 85 Hz: NAVTEX (518 kHz) of DSC (2187,5 kHz). Bit 1 = -85 Hz."""
        naam = "fsk_" + soort
        if not hasattr(self, naam):
            if soort == "navtex":
                tekst = ("ZCZC PA01\nDEMO NAVTEX EASYDX\nNAV WARNING 1/26\nBUOY 52-30N 005-40E UNLIT\nNNNN\n")
                bits = navtex_mod.navtex_bits(tekst)
                bits = bits + navtex_mod.navtex_bits("", voorloop=150)   # daarna alleen phasing (rust)
            else:
                mm = lambda s: [int((s + "0")[i:i + 2]) for i in range(0, 10, 2)]
                m = [112, 112] + mm("244999803") + [110] + [126] * 10 + [127]   # verzonnen noodmelding
                bits = atis_mod.maak_bits(m + [atis_mod.ecc(m[1:])]) + [1, 0] * 400
            setattr(self, naam, (np.array(bits, np.float64), [0.0]))
        bits, f0 = getattr(self, naam)
        b = bits[(t * 100).astype(np.int64) % len(bits)]
        fase = f0[0] + np.cumsum(2 * np.pi * 85 * (1 - 2 * b) / FS)
        f0[0] = float(fase[-1] % (2 * np.pi))
        return fase

    def _cw_sleutel(self, t):
        if not hasattr(self, "cw_patroon"):
            inv = {v: k for k, v in cw_mod.MORSE.items()}
            pt = 1.2 / 14                          # 14 woorden per minuut
            ms = [1] * 3000 + [0] * 800            # 3 s draaggolf
            for wi, woord in enumerate("PI7DEMO JO22 PI7DEMO JO22".split()):
                if wi:
                    ms += [0] * int(7 * pt * 1000)
                for ci, c in enumerate(woord):
                    if ci:
                        ms += [0] * int(3 * pt * 1000)
                    for ei, e in enumerate(inv[c]):
                        if ei:
                            ms += [0] * int(pt * 1000)
                        ms += [1] * int((pt if e == "." else 3 * pt) * 1000)
            ms += [0] * 1500
            self.cw_patroon = np.array(ms, np.float64)
        return self.cw_patroon[(t * 1000).astype(np.int64) % len(self.cw_patroon)]

    def lees_u8(self, n):
        k = np.arange(n) + self.t
        t = k / FS
        x = (self.rng.standard_normal(n) + 1j * self.rng.standard_normal(n)) * 0.004
        zenders = [(1_008_000, 0.08, 400.0), (1_017_000, 0.01, 1000.0), (1_251_000, 0.03, 700.0),
                   (6_070_000, 0.05, 550.0), (9_420_000, 0.04, 800.0)]
        for fz, a, toon in zenders:
            off = fz - self.mid
            if abs(off) < FS / 2 - 20_000:
                mod = 1 + 0.6 * np.sin(2 * np.pi * toon * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.7 * t))
                x += a * mod * np.exp(2j * np.pi * off * t)
        # VHF-demo: 3,5m-piraat en omroep (breed FM), luchtvaart (AM), 2m (smal FM)
        for fz, a, toon, dev in [(86_300_000, 0.06, 440.0, 50_000), (145_500_000, 0.03, 800.0, 2_500)]:
            off = fz - self.mid
            if abs(off) < FS / 2 - 120_000:
                x += a * np.exp(1j * (2 * np.pi * off * t + dev / toon * np.sin(2 * np.pi * toon * t)))
        off = 100_700_000 - self.mid                 # stereo + RDS
        if abs(off) < FS / 2 - 120_000:
            x += 0.08 * np.exp(1j * (2 * np.pi * off * t + self._stereo_fase(t)))
        off = 156_500_000 - self.mid                 # marifoon kanaal 10: schip met ATIS na elke uitzending
        if abs(off) < FS / 2 - 20_000:
            aan, fase = self._atis_fase(t)
            x += 0.02 * aan * np.exp(1j * (2 * np.pi * off * t + fase))
        off = iss_mod.F_SSTV - self.mid              # ISS (demo): Robot 36-testbeeld met doppler
        if abs(off) < FS / 2 - 30_000:
            aan, fase = self._iss_fase(t)
            if aan.any():
                dop = iss_mod.demo_doppler(time.time())
                x += 0.006 * aan * np.exp(1j * (2 * np.pi * (off + dop) * t + fase))
        off = 161_975_000 - self.mid                 # AIS 1: twee demo-schepen
        if abs(off) < FS / 2 - 20_000:
            aan, fase = self._ais_fase(t)
            x += 0.02 * aan * np.exp(1j * (2 * np.pi * off * t + fase))
        for fz, soort in ((518_000, "navtex"), (2_187_500, "dsc")):   # scheepvaart op MG/KG
            off = fz - self.mid
            if abs(off) < FS / 2 - 20_000:
                x += 0.004 * np.exp(1j * (2 * np.pi * off * t + self._fsk100_fase(t, soort)))
        off = 144_430_000 - self.mid                 # morsebaken (CW): lange draaggolf + roepnaam
        if abs(off) < FS / 2 - 20_000:
            x += 0.004 * self._cw_sleutel(t) * np.exp(2j * np.pi * off * t)
        off = 10_100_800 - self.mid                  # telex (RTTY, 50 Bd, shift 450 Hz) zoals DWD
        if abs(off) < FS / 2 - 20_000:
            x += 0.004 * np.exp(1j * (2 * np.pi * off * t + self._rtty_fase(t)))
        off = 118_100_000 - self.mid
        if abs(off) < FS / 2 - 20_000:
            x += 0.03 * (1 + 0.7 * np.sin(2 * np.pi * 600 * t)) * np.exp(2j * np.pi * off * t)
        # luchtvaart 8,33 kHz (demo voor VERZAMELEN): kanaal 121.565 (121,566667) praat steeds,
        # 123.435 (123,433333) af en toe (2 van de 9 s), 119.010 (119,008333) 1 van de 13 s
        for fz, a, aan in [(121_566_667, 0.02, None), (123_433_333, 0.015, (9, 2)), (119_008_333, 0.01, (13, 1))]:
            off = fz - self.mid
            if abs(off) < FS / 2 - 20_000 and (aan is None or (self.t // FS) % aan[0] < aan[1]):
                x += a * (1 + 0.6 * np.sin(2 * np.pi * 500 * t)) * np.exp(2j * np.pi * off * t)
        # pomp (alleen op HF; op VHF is die storing veel zwakker): elke ~10 s een paar seconden pulsen van 100 Hz
        if (self.t // FS) % 10 >= 6 and self.mid < 30_000_000:
            per = FS // 100
            for p in range(int((-self.t) % per), n, per):
                x[p : p + 6] += 0.6 * (1 + 1j)
        self.t += n
        u = np.empty(2 * n, np.float32)
        u[0::2], u[1::2] = x.real, x.imag
        return np.clip(np.round(u * 128 + 127.4), 0, 255).astype(np.uint8)
