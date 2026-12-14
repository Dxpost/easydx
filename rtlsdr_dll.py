"""
Koppeling met de RTL-SDR Blog V4 via rtlsdr.dll (RTL-SDR Blog driver).

De DLL's uit de map 'x64' van de RTL-SDR Blog Release.zip horen in de map
'driver' naast dit programma (rtlsdr.dll, msvcr100.dll, pthreadVC2.dll).
"""
import ctypes
import os
import sys

from paden import BRON as HIER, BASIS

DRIVER_MAP = os.path.join(HIER, "driver")
if not os.path.isdir(DRIVER_MAP):                 # .exe-versie: driver eventueel naast het programma
    DRIVER_MAP = os.path.join(BASIS, "driver")


TUNERS = {0: "onbekend", 1: "E4000", 2: "FC0012", 3: "FC0013", 4: "FC2580", 5: "R820T", 6: "R828D"}
HF_DS_GRENS = 28_800_000      # andere dongles MET aparte HF-ingang: daaronder direct sampling
DS_GRENS_STICK = 24_000_000   # gewoon stickje (geen HF-ingang): de R820T-tuner haalt zelf ~24 MHz,
                              # dus CB en 10m gaan via de tuner; daaronder is er toch niets


def standaard_hf_ingang():
    """Heeft een niet-V4-dongle standaard een aparte HF-ingang? (DX_HF_INGANG=1 of tester_cfg.HF_INGANG)"""
    v = os.environ.get("DX_HF_INGANG", "").strip().lower()
    if v:
        return v in ("1", "ja", "true", "aan")
    try:
        import tester_cfg
        return bool(getattr(tester_cfg, "HF_INGANG", False))
    except ImportError:
        return False


def _sleutel(fab, prod, ser, index, naam):
    """Herkenning van een dongle (voor correctie en keuze per dongle)."""
    if fab or prod or ser:
        return f"{fab}|{prod}|{ser}"
    return f"{index}:{naam}"


_LIB = None


def lijst_dongles():
    """Alle aangesloten dongles: [{index, naam, sleutel}] (zonder ze te openen)."""
    global _LIB
    if _LIB is None:
        _LIB = _laad_dll()
    L = _LIB
    L.rtlsdr_get_device_count.restype = ctypes.c_uint32
    L.rtlsdr_get_device_name.restype = ctypes.c_char_p
    L.rtlsdr_get_device_name.argtypes = [ctypes.c_uint32]
    L.rtlsdr_get_device_usb_strings.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    uit = []
    for i in range(L.rtlsdr_get_device_count()):
        naam = (L.rtlsdr_get_device_name(i) or b"?").decode(errors="replace")
        fab, prod, ser = (ctypes.create_string_buffer(256) for _ in range(3))
        try:
            ok = L.rtlsdr_get_device_usb_strings(i, fab, prod, ser) == 0
        except Exception:  # noqa: BLE001
            ok = False
        f, p, s = ((b.value.decode(errors="replace").strip() if ok else "") for b in (fab, prod, ser))
        uit.append({"index": i, "naam": (p or naam) + (f" · {s}" if s else ""), "sleutel": _sleutel(f, p, s, i, naam)})
    return uit


class SdrFout(Exception):
    pass


# libusb-foutcodes bij het openen: (korte tekst voor het display, uitleg voor het zwarte venster)
OPEN_FOUTEN = {
    -12: ("Driver ontbreekt → Zadig (HANDLEIDING)",
          "De WinUSB-driver staat er nog niet op. Start Zadig (map Dongle-driver, of zadig.akeo.ie): "
          "Device -> Load Preset Device -> RTL-SDR_dongle.cfg -> Install Driver. Of met de hand: "
          "Options -> List All Devices -> 'Bulk-In, Interface (Interface 0)' -> WinUSB -> Replace Driver. "
          "Daarna de dongle eruit en weer in, en dit programma opnieuw starten."),
    -3:  ("Geen toegang → ander SDR-programma dicht",
          "Er draait waarschijnlijk nog een ander SDR-programma (SDR#, SDR++, SDR Console) of een "
          "tweede EasyDX. Sluit dat en start opnieuw."),
    -6:  ("Dongle bezet → ander SDR-programma dicht",
          "Sluit SDR#, SDR++, SDR Console enz. en start opnieuw."),
    -4:  ("Dongle weggevallen → andere USB-poort",
          "Zit de dongle goed in de USB-poort? Probeer een andere poort, liefst direct in de pc."),
    -5:  ("Dongle niet gevonden → andere USB-poort",
          "Zit de dongle goed in de USB-poort? Probeer een andere poort, liefst direct in de pc."),
    -1:  ("USB-fout → andere USB-poort",
          "Haal de dongle eruit, steek hem in een andere poort (liefst direct in de pc, niet via "
          "een hub) en start opnieuw."),
}


OPEN_FOUTEN_EN = {
    -12: ("Driver missing → Zadig (MANUAL)",
          "The WinUSB driver is not installed yet. Start Zadig (folder Dongle-driver, or zadig.akeo.ie): "
          "Device -> Load Preset Device -> RTL-SDR_dongle.cfg -> Install Driver. Or by hand: "
          "Options -> List All Devices -> 'Bulk-In, Interface (Interface 0)' -> WinUSB -> Replace Driver. "
          "Then unplug and re-insert the dongle, and start this program again."),
    -3:  ("No access → close other SDR program",
          "Another SDR program (SDR#, SDR++, SDR Console) or a second EasyDX is probably still "
          "running. Close it and start again."),
    -6:  ("Dongle busy → close other SDR program",
          "Close SDR#, SDR++, SDR Console etc. and start again."),
    -4:  ("Dongle lost → other USB port",
          "Is the dongle firmly in the USB port? Try another port, preferably directly on the PC."),
    -5:  ("Dongle not found → other USB port",
          "Is the dongle firmly in the USB port? Try another port, preferably directly on the PC."),
    -1:  ("USB error → other USB port",
          "Unplug the dongle, plug it into another port (preferably directly on the PC, not via "
          "a hub) and start again."),
}

def _t(nl, en):
    import taal
    return taal.t(nl, en)


def open_fout(r):
    """SdrFout met een korte displaytekst en een uitgebreide uitleg (e.uitleg)."""
    kort, lang = OPEN_FOUTEN.get(r, ("Dongle niet te openen → zwart venster",
                                     "Sluit andere SDR-programma's; anders de dongle eruit en weer in, "
                                     "en opnieuw starten."))
    import taal
    if taal.TAAL == "en":
        kort, lang = OPEN_FOUTEN_EN.get(r, ("Cannot open dongle → black window",
                                            "Close other SDR programs; otherwise unplug and re-insert the dongle, "
                                            "and start again."))
    e = SdrFout(f"{kort} (code {r})")
    e.uitleg = lang
    e.code = r
    return e


def _laad_dll():
    namen = ["rtlsdr.dll", "librtlsdr.dll"] if sys.platform == "win32" else ["librtlsdr.so", "librtlsdr.so.0", "librtlsdr.dylib"]
    if sys.platform == "win32" and os.path.isdir(DRIVER_MAP):
        os.add_dll_directory(DRIVER_MAP)
    fouten = []
    for naam in namen:
        for pad in (os.path.join(DRIVER_MAP, naam), os.path.join(HIER, naam), naam):
            try:
                return ctypes.CDLL(pad)
            except OSError as e:
                fouten.append(f"{pad}: {e}")
    raise SdrFout(
        "rtlsdr.dll niet gevonden. Kopieer de bestanden uit de map x64 van de "
        "RTL-SDR Blog Release.zip naar de map 'driver' van dit programma.\n" + "\n".join(fouten[:3]))


class RtlSdr:
    """Minimale, robuuste wrapper rond de rtlsdr C-API."""

    def __init__(self, index=0, hf_ingang=None):
        global _LIB
        if _LIB is None:
            _LIB = _laad_dll()
        self.lib = _LIB
        L = self.lib
        p = ctypes.c_void_p
        L.rtlsdr_get_device_count.restype = ctypes.c_uint32
        L.rtlsdr_get_device_name.restype = ctypes.c_char_p
        L.rtlsdr_get_device_name.argtypes = [ctypes.c_uint32]
        L.rtlsdr_open.argtypes = [ctypes.POINTER(p), ctypes.c_uint32]
        L.rtlsdr_close.argtypes = [p]
        L.rtlsdr_set_center_freq.argtypes = [p, ctypes.c_uint32]
        L.rtlsdr_get_center_freq.argtypes = [p]
        L.rtlsdr_get_center_freq.restype = ctypes.c_uint32
        L.rtlsdr_set_sample_rate.argtypes = [p, ctypes.c_uint32]
        L.rtlsdr_set_tuner_gain_mode.argtypes = [p, ctypes.c_int]
        L.rtlsdr_set_tuner_gain.argtypes = [p, ctypes.c_int]
        L.rtlsdr_get_tuner_gains.argtypes = [p, ctypes.POINTER(ctypes.c_int)]
        L.rtlsdr_set_agc_mode.argtypes = [p, ctypes.c_int]
        L.rtlsdr_set_freq_correction.argtypes = [p, ctypes.c_int]
        L.rtlsdr_reset_buffer.argtypes = [p]
        L.rtlsdr_read_sync.argtypes = [p, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        L.rtlsdr_set_direct_sampling.argtypes = [p, ctypes.c_int]
        L.rtlsdr_get_tuner_type.argtypes = [p]
        L.rtlsdr_get_tuner_type.restype = ctypes.c_int
        L.rtlsdr_get_usb_strings.argtypes = [p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
        self.CB = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32, ctypes.c_void_p)
        L.rtlsdr_read_async.argtypes = [p, self.CB, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        L.rtlsdr_cancel_async.argtypes = [p]
        self._heeft_ifbw = hasattr(L, "rtlsdr_set_tuner_bandwidth")
        if self._heeft_ifbw:
            L.rtlsdr_set_tuner_bandwidth.argtypes = [p, ctypes.c_uint32]
        self._heeft_biastee = hasattr(L, "rtlsdr_set_bias_tee")
        if self._heeft_biastee:
            L.rtlsdr_set_bias_tee.argtypes = [p, ctypes.c_int]

        n = L.rtlsdr_get_device_count()
        if n == 0:
            raise SdrFout(_t("Geen RTL-SDR gevonden. Zit de dongle in de USB-poort en is de WinUSB-driver (Zadig) geïnstalleerd?", "No RTL-SDR found. Is the dongle in the USB port and is the WinUSB driver (Zadig) installed?"))
        self.naam = (L.rtlsdr_get_device_name(index) or b"?").decode(errors="replace")
        self.dev = p()
        r = L.rtlsdr_open(ctypes.byref(self.dev), index)
        if r < 0:
            raise open_fout(r)
        L.rtlsdr_set_direct_sampling(self.dev, 0)
        # Welke dongle? De V4 heeft een ingebouwde upconverter voor MG/KG. Andere
        # dongles (meestal R820T, vaak met een aparte HF-ingang) doen MG/KG via
        # "direct sampling" (Q-tak): het signaal gaat dan rechtstreeks de ADC in.
        fab, prod, ser = (ctypes.create_string_buffer(256) for _ in range(3))
        try:
            L.rtlsdr_get_usb_strings(self.dev, fab, prod, ser)
        except Exception:  # noqa: BLE001
            pass
        self.fabrikant = fab.value.decode(errors="replace").strip()
        self.product = prod.value.decode(errors="replace").strip()
        self.serie = ser.value.decode(errors="replace").strip()
        self.sleutel = _sleutel(self.fabrikant, self.product, self.serie, index, self.naam)
        self.ppm = 0
        self.tuner = L.rtlsdr_get_tuner_type(self.dev)          # 5 = R820T, 6 = R828D
        keuze = os.environ.get("DX_DONGLE", "").lower()          # 'v4' of 'ds' om te forceren
        if keuze in ("v4", "ds"):
            self.is_v4 = keuze == "v4"
        else:
            # R828D-tuner = V4 (andere dongles hebben vrijwel altijd een R820T)
            self.is_v4 = "V4" in self.product.upper() or self.tuner == 6
        # direct sampling: Q-tak (2, gangbaar) of I-tak (1); te kiezen met DX_DSTAK=i of tester_cfg.DS_TAK
        tak = os.environ.get("DX_DSTAK", "").strip().lower()
        if not tak:
            try:
                import tester_cfg
                tak = str(getattr(tester_cfg, "DS_TAK", "")).lower()
            except ImportError:
                pass
        self.ds_tak = 1 if tak == "i" else 2
        self.ds = False                                          # direct sampling nu aan?
        self.zet_hf_ingang(standaard_hf_ingang() if hf_ingang is None else hf_ingang)
        print(f"Dongle: {self.fabrikant or '?'} / {self.product or '?'} · tuner {TUNERS.get(self.tuner, self.tuner)} · "
              + (_t("V4: MG/KG via de ingebouwde upconverter", "V4: MW/SW via the built-in upconverter") if self.is_v4
                 else (_t(f"aparte HF-ingang: onder 28,8 MHz direct sampling ({'I' if self.ds_tak == 1 else 'Q'}-tak, RTL-AGC)",
                          f"separate HF input: direct sampling below 28.8 MHz ({'I' if self.ds_tak == 1 else 'Q'} branch, RTL AGC)")
                       if self.hf_ingang else _t("geen HF-ingang: tuner vanaf 24 MHz (CB/10m), MG/KG niet",
                                                 "no HF input: tuner from 24 MHz (CB/10m), no MW/SW"))))
        L.rtlsdr_set_agc_mode(self.dev, 0)          # RTL 'IF AGC' werkt niet goed op de V4
        L.rtlsdr_set_tuner_gain_mode(self.dev, 1)   # handmatige versterking, wij regelen zelf
        cnt = L.rtlsdr_get_tuner_gains(self.dev, None)
        arr = (ctypes.c_int * max(cnt, 1))()
        L.rtlsdr_get_tuner_gains(self.dev, arr)
        self.versterkingen = [arr[i] / 10.0 for i in range(cnt)] or [0.0]

    def zet_samplerate(self, fs):
        if self.lib.rtlsdr_set_sample_rate(self.dev, int(fs)) < 0:
            raise SdrFout(_t("Samplerate niet geaccepteerd", "Sample rate not accepted"))

    def zet_hf_ingang(self, aan):
        """Niet-V4: aparte HF-ingang (kastje met 100 kHz-30 MHz) → direct sampling tot 28,8 MHz;
        gewoon stickje → de tuner doet alles vanaf 24 MHz."""
        self.hf_ingang = bool(aan)
        self.ds_grens = HF_DS_GRENS if self.hf_ingang else DS_GRENS_STICK

    def bereik(self):
        """Voor het opschrift op het paneel."""
        if self.is_v4:
            return "SDR V4 · 0,15 MHz – 1,7 GHz"
        return "SDR · 0,5 MHz – 1,7 GHz" if self.hf_ingang else "SDR · 24 MHz – 1,7 GHz"

    def zet_frequentie(self, f):
        if not self.is_v4:
            ds = f < self.ds_grens
            if ds != self.ds:
                self.lib.rtlsdr_set_direct_sampling(self.dev, self.ds_tak if ds else 0)
                # bij direct sampling doet de tunerversterking niets; zonder de digitale
                # versterking (RTL-AGC) van de RTL2832 is MG/KG dan erg zwak ("doof")
                self.lib.rtlsdr_set_agc_mode(self.dev, 1 if ds else 0)
                self.ds = ds
        r = self.lib.rtlsdr_set_center_freq(self.dev, int(f))
        if r < 0:
            raise SdrFout(_t(f"Frequentie {f / 1e6:.3f} MHz niet haalbaar met deze dongle (code {r})", f"Frequency {f / 1e6:.3f} MHz not possible with this dongle (code {r})"))

    def beschrijving(self):
        """Voor de BRON-regel: de echte productnaam (bijv. "RTL-SDR Blog V4") als de dongle die meegeeft,
        anders de standaardnaam van de driver (bijv. "Generic RTL2832U OEM")."""
        naam = self.naam
        prod = getattr(self, "product", "")
        if prod and prod != "?":
            fab = getattr(self, "fabrikant", "")
            if "Blog" in prod and "RTL" not in prod:
                naam = "RTL-SDR " + prod                      # "Blog V4" -> "RTL-SDR Blog V4"
            elif fab and fab.lower() not in prod.lower() and len(fab) + len(prod) < 30:
                naam = f"{fab} {prod}"
            else:
                naam = prod
        if self.is_v4:
            return naam
        return naam + (" · direct sampling" if self.ds else "")

    def zet_versterking(self, db):
        self.lib.rtlsdr_set_tuner_gain(self.dev, int(round(db * 10)))

    def zet_if_bw(self, hz):
        """Smal IF-filter in de tuner: sterke zenders verder weg komen de ADC niet in."""
        if self._heeft_ifbw:
            return self.lib.rtlsdr_set_tuner_bandwidth(self.dev, int(hz)) == 0
        return False

    def zet_ppm(self, ppm):
        """Kristalafwijking corrigeren (hele ppm; positief = kristal loopt te snel)."""
        ppm = int(round(ppm))
        if ppm != self.ppm:
            self.lib.rtlsdr_set_freq_correction(self.dev, ppm)
            self.ppm = ppm

    def zet_biastee(self, aan):
        if self._heeft_biastee:
            self.lib.rtlsdr_set_bias_tee(self.dev, 1 if aan else 0)

    def reset(self):
        self.lib.rtlsdr_reset_buffer(self.dev)

    def lees(self, nbytes):
        buf = (ctypes.c_ubyte * nbytes)()
        n = ctypes.c_int(0)
        r = self.lib.rtlsdr_read_sync(self.dev, buf, nbytes, ctypes.byref(n))
        if r < 0:
            raise SdrFout(_t(f"Leesfout van de dongle (code {r}) – USB-kabel losgeraakt?", f"Read error from the dongle (code {r}) – USB cable loose?"))
        return bytes(buf)[: n.value]

    def lees_continu(self, verwerk, nbytes, buffers=16):
        """Blokkeert: de dongle levert continu blokken aan verwerk(bytes).
        Zo gaat er geen data verloren tussen de leesacties."""
        def cb(buf, lengte, _ctx):
            verwerk(ctypes.string_at(buf, lengte))
        self._cb = self.CB(cb)  # referentie vasthouden
        r = self.lib.rtlsdr_read_async(self.dev, self._cb, None, buffers, nbytes)
        if r < 0:
            raise SdrFout(_t(f"Leesfout van de dongle (code {r}) – USB-kabel losgeraakt?", f"Read error from the dongle (code {r}) – USB cable loose?"))

    def stop_continu(self):
        self.lib.rtlsdr_cancel_async(self.dev)

    def sluit(self):
        if self.dev:
            self.lib.rtlsdr_close(self.dev)
            self.dev = ctypes.c_void_p()
