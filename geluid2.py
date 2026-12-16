"""Tweede geluidsuitgang: het geluid van de ontvanger óók naar een ander geluidsapparaat sturen,
bijvoorbeeld een virtuele kabel (VB-Cable) voor decodeerprogramma's als WSJT-X (FT8/WSPR),
fldigi (RTTY, PSK, weerfax, NAVTEX), MMSSTV of DREAM (DRM).

- Altijd op vol niveau, los van de VOL-knop (een decoder wil een vast niveau; je kunt de luidspreker
  zachtjes of op 0 zetten zonder dat de decoder iets merkt). Zelfde geluid als REC en VID.
- Het gewone geluid naar de luidspreker blijft gewoon doorgaan.
- Keuze bewaard in geluid2.json (op naam, want de nummers van geluidsapparaten veranderen in Windows).
- Valt het apparaat weg, dan wordt het elke 5 s opnieuw geprobeerd (zelfde als de gewone uitgang).
"""
import json
import threading
import time

import numpy as np

import dsp
from taal import t


def _sd():
    import sounddevice as sd
    return sd


# Niet in de lijst: de 'geluidstoewijzing' van Windows (= gewoon de standaarduitgang) en extra varianten
# van VB-Cable die je niet nodig hebt (CABLE In 16ch). Een virtuele kabel herken je aan deze woorden.
_WEG = ("geluidstoewijzing", "sound mapper", "16ch")
_VIRTUEEL = ("cable", "vb-audio", "virtual", "voicemeeter")


def is_virtueel(naam):
    n = (naam or "").lower()
    return any(w in n for w in _VIRTUEEL)


def apparaten():
    """Uitgangen van de standaard-geluidslaag van Windows (MME), zonder dubbele namen.

    Windows toont elk apparaat ook nog onder DirectSound, WASAPI en WDM-KS; dat geeft een lange,
    verwarrende lijst. Alleen de standaardlaag is genoeg."""
    sd = _sd()
    try:
        laag = sd.default.hostapi
    except Exception:  # noqa: BLE001
        laag = None
    uit, gezien = [], set()
    for i, a in enumerate(sd.query_devices()):
        if a.get("max_output_channels", 0) < 1:
            continue
        if laag is not None and laag >= 0 and a.get("hostapi") != laag:
            continue
        naam = a["name"].strip()
        if naam in gezien or any(w in naam.lower() for w in _WEG):
            continue
        gezien.add(naam)
        uit.append({"naam": naam, "index": i})
    return uit


def standaard_naam():
    """Naam van de gewone geluidsuitgang (luidspreker), om dubbel geluid te voorkomen."""
    try:
        sd = _sd()
        i = sd.default.device[1]
        if i is None or i < 0:
            return ""
        return sd.query_devices(i)["name"].strip()
    except Exception:  # noqa: BLE001
        return ""


class Buffer:
    """Kleine buffer met voorbuffering (zelfde gedrag als de gewone uitgang, eigen tempo)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.buf = np.zeros((0, 2), np.float32)
        self.max, self.voor, self.houd = int(dsp.FA * 1.0), int(dsp.FA * 0.2), int(dsp.FA * 0.3)
        self.wachten = True

    def schrijf(self, x):
        with self.lock:
            self.buf = np.concatenate((self.buf, x))
            if len(self.buf) > self.max:          # apparaat loopt achter: oudste weggooien
                self.buf = self.buf[-self.houd:]

    def lees(self, n):
        with self.lock:
            if self.wachten:
                if len(self.buf) < self.voor:
                    return np.zeros((n, 2), np.float32)
                self.wachten = False
            if len(self.buf) >= n:
                y, self.buf = self.buf[:n], self.buf[n:]
                return y
            self.wachten = True
            y = np.zeros((n, 2), np.float32)
            y[: len(self.buf)] = self.buf
            self.buf = np.zeros((0, 2), np.float32)
            return y

    def leeg(self):
        with self.lock:
            self.buf = np.zeros((0, 2), np.float32)
            self.wachten = True


class TweedeUitgang:
    def __init__(self, pad):
        self.pad = pad
        self.lock = threading.Lock()
        self.buf = Buffer()
        self.stream = None
        self.naam = ""                 # gekozen apparaat ("" = uit)
        self.melding = ""
        self.vorige_melding = None
        try:
            with open(pad, encoding="utf-8") as fh:
                self.naam = str(json.load(fh).get("naam", ""))
        except (OSError, ValueError):
            pass
        if self.naam:
            self._open()
        threading.Thread(target=self._bewaker, daemon=True).start()

    # -- door de signaalbewerking aangeroepen (moet altijd snel zijn)
    def schrijf(self, audio):
        if self.stream is not None:
            self.buf.schrijf(np.clip(audio, -1.0, 1.0).astype(np.float32, copy=False))

    def leeg(self):
        self.buf.leeg()

    # -- keuze
    def kies(self, naam):
        naam = (naam or "").strip()
        with self.lock:
            self._sluit()
            self.naam = naam
            try:
                with open(self.pad, "w", encoding="utf-8") as fh:
                    json.dump({"naam": naam}, fh)
            except OSError:
                pass
            if not naam:
                self.melding = ""
                print(t("Tweede geluidsuitgang: uit.", "Second audio output: off."), flush=True)
                return
            self._open()

    def status(self):
        try:
            lijst = [a["naam"] for a in apparaten()]
            fout = ""
        except Exception as e:  # noqa: BLE001
            lijst, fout = [], t(f"Geluidsapparaten niet te lezen: {e}", f"Cannot read audio devices: {e}")
        return {"lijst": lijst, "keuze": self.naam, "actief": self.stream is not None,
                "virtueel": any(is_virtueel(n) for n in lijst),
                "standaard": standaard_naam(), "melding": self.melding or fout}

    # -- intern
    def _zoek_index(self):
        for a in apparaten():
            if a["naam"] == self.naam:
                return a["index"]
        for a in apparaten():                   # naam iets veranderd (bijv. "(2)" erbij)
            if a["naam"].startswith(self.naam[:25]):
                return a["index"]
        return None

    def _open(self):
        self._probeer()
        if self.melding and self.melding != self.vorige_melding:
            print(t("Tweede geluidsuitgang: ", "Second audio output: ") + self.melding, flush=True)
        self.vorige_melding = self.melding

    def _probeer(self):
        try:
            sd = _sd()
            i = self._zoek_index()
            if i is None:
                self.melding = t(f"Niet gevonden: {self.naam} (aangesloten / geïnstalleerd?)",
                                 f"Not found: {self.naam} (connected / installed?)")
                return
            self.buf.leeg()

            def cb(outdata, frames, _t, _s):
                outdata[:] = self.buf.lees(frames)

            s = sd.OutputStream(device=i, samplerate=dsp.FA, channels=2, dtype="float32",
                                blocksize=1024, latency="high", callback=cb)
            s.start()
            self.stream = s
            self.melding = ""
            print(t(f"Geluid ook naar: {self.naam}", f"Audio also to: {self.naam}"), flush=True)
        except Exception as e:  # noqa: BLE001
            self.stream = None
            self.melding = t(f"{self.naam} niet te openen: {e}", f"Cannot open {self.naam}: {e}")

    def _sluit(self):
        s, self.stream = self.stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:  # noqa: BLE001
                pass

    def _bewaker(self):
        while True:
            time.sleep(5)
            with self.lock:
                if not self.naam:
                    continue
                try:
                    ok = self.stream is not None and self.stream.active
                except Exception:  # noqa: BLE001
                    ok = False
                if ok:
                    continue
                self._sluit()
                self._open()
                if self.stream is not None:
                    print(t("Tweede geluidsuitgang weer aangesloten.", "Second audio output connected again."), flush=True)
