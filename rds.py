"""
RDS-decoder: zendernaam (PS), radiotekst (RT), PI-code en programmatype.

Het RDS-signaal zit op 57 kHz in het FM-multiplexsignaal: BPSK, 1187,5 bit/s,
biphase-gecodeerd en differentieel. Een groep is 4 blokken van 26 bits
(16 data + 10 controle). Hier: bits -> bloksynchronisatie -> groepen -> tekst.
"""
import collections
import time
import numpy as np

BITRATE = 1187.5
G = 0x5B9                                   # x^10+x^8+x^7+x^5+x^4+x^3+1
OFFSET = {"A": 0x0FC, "B": 0x198, "C": 0x168, "C'": 0x350, "D": 0x1B4}
VOLGORDE = ["A", "B", "C", "D"]

PTY = ["", "Nieuws", "Actualiteit", "Informatie", "Sport", "Educatie", "Drama", "Cultuur",
       "Wetenschap", "Gevarieerd", "Pop", "Rock", "Easy listening", "Licht klassiek",
       "Klassiek", "Overige muziek", "Weer", "Financieel", "Kinderen", "Sociaal",
       "Religie", "Inbellen", "Reizen", "Vrije tijd", "Jazz", "Country", "Nationaal",
       "Oldies", "Folk", "Documentaire", "Alarmtest", "Alarm"]

# RDS-tekentabel (EN 50067, bijlage E): ASCII plus de meest gebruikte accenten
EXTRA = {0x80: "á", 0x81: "à", 0x82: "é", 0x83: "è", 0x84: "í", 0x85: "ì", 0x86: "ó", 0x87: "ò",
         0x88: "ú", 0x89: "ù", 0x8A: "Ñ", 0x8B: "Ç", 0x8C: "Ş", 0x8D: "ß", 0x8E: "¡", 0x8F: "Ĳ",
         0x90: "â", 0x91: "ä", 0x92: "ê", 0x93: "ë", 0x94: "î", 0x95: "ï", 0x96: "ô", 0x97: "ö",
         0x98: "û", 0x99: "ü", 0x9A: "ñ", 0x9B: "ç", 0x9C: "ş", 0x9F: "ĳ", 0xC0: "Á", 0xC1: "À",
         0xC2: "É", 0xC3: "È", 0xD0: "Â", 0xD1: "Ä", 0xD2: "Ê", 0xD3: "Ë", 0xD7: "Ö", 0xD9: "Ü"}


def teken(c):
    if 0x20 <= c < 0x7F:
        return chr(c)
    return EXTRA.get(c, " ")


def crc(data16):
    r = data16 << 10
    for i in range(25, 9, -1):
        if r & (1 << i):
            r ^= G << (i - 10)
    return r & 0x3FF


def syndroom(woord):
    return (woord & 0x3FF) ^ crc(woord >> 10)


# Foutcorrectie: korte foutpakketjes (burst) tot 5 bits, zoals bij een tik of korte fading-dip.
# De RDS-code kan elk pakketje van max. 5 aaneengesloten bits herstellen (alle syndromen zijn uniek).
# Het syndroom van (woord ^ fout) = syndroom(woord) ^ syndroom(fout), dus één opzoektabel volstaat.
# Kleine pakketjes gaan voor, zodat bij twijfel de kleinste correctie wint.
CORRECTIE = {}
LENGTE = {}
for _len in range(1, 6):
    for _pos in range(26 - _len + 1):
        for _mid in range(1 << max(0, _len - 2)):
            _pat = 1 | (_mid << 1) | (1 << (_len - 1)) if _len > 1 else 1
            _e = (_pat << _pos) & 0x3FFFFFF
            if _e and syndroom(_e) not in CORRECTIE:
                CORRECTIE[syndroom(_e)] = _e
                LENGTE[syndroom(_e)] = _len


def bloktype(woord):
    """Welk blok (A/B/C/C'/D) dit 26-bit woord is, of None bij een fout."""
    s = (woord & 0x3FF) ^ crc(woord >> 10)
    for k, v in OFFSET.items():
        if s == v:
            return k
    return None


class RdsDecoder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.woord = 0
        self.nbits = 0
        self.vorige_bit = 0
        self.sync = False
        self.verwacht = 0               # index in VOLGORDE
        self.teller = 0                 # bits sinds laatste blok
        self.fouten = 0
        self.sync_kand = []             # (bitpositie, bloknummer) van losse geldige blokken
        self.op_rij = 0                 # blokken achter elkaar zonder schoon blok
        self.corr = [0] * 4             # per blok van de groep: gerepareerde bits
        self.pty_kand = None
        self.fase_kand = None
        self.groep = [None] * 4
        self.pi = None
        self.pty = 0
        self.tp = False
        self.ps = [" "] * 8
        self.ps_ok = [False] * 4
        self.ps_tekst = ""
        self.ps_compleet = False
        self.ps_stem = [{} for _ in range(4)]   # stemmen per stukje zendernaam
        self.ps_schoon = [set() for _ in range(4)]
        self.ps_reeks = []              # foutloze stukjes 0,1,2,3 achter elkaar = één complete naam
        self.ps_woorden = []            # (tijd, naam) van de laatste complete namen (lopende PS)
        self.pi_kand = None
        self._rt_leeg()
        self.rt_ab = None
        self.rt_tekst = ""
        self.hersteld = 0               # blokken met een herstelde bitfout
        self.goed = 0                   # goede groepen (voor de 'kwaliteit')
        self.schoon = 0                 # groepen met alle 4 blokken foutloos
        self.recent = collections.deque(maxlen=200)   # tijdstippen van goede groepen
        self.laatst_goed = 0.0

    # -- bits uit de demodulator (al biphase-beslist, nog differentieel)
    def bits(self, ruwe_bits):
        for b in ruwe_bits:
            d = b ^ self.vorige_bit
            self.vorige_bit = b
            self._bit(d)

    def _bit(self, d):
        self.woord = ((self.woord << 1) | d) & 0x3FFFFFF
        self.nbits += 1
        if self.nbits < 26:
            return
        if not self.sync:
            # Synchroniseren: pas vastzetten als twee foutloze blokken op de goede afstand
            # (veelvoud van 26 bits) en in de goede volgorde liggen. Eén toevallig 'geldig'
            # woord (kans ~0,5%) kan ons zo niet op het verkeerde been zetten.
            t = bloktype(self.woord)
            if t is None:
                return
            i = VOLGORDE.index("C" if t == "C'" else t)
            for (pos, j) in self.sync_kand:
                afst = self.nbits - pos
                if afst % 26 == 0 and afst <= 26 * 8 and (j + afst // 26) % 4 == i:
                    self.sync = True
                    self.fouten = 0
                    self.op_rij = 0
                    self.fase_kand = None
                    self.groep = [None] * 4
                    self._blok(t, self.woord)
                    self.verwacht = (i + 1) % 4
                    self.teller = 0
                    self.sync_kand = []
                    return
            self.sync_kand = [(p_, j_) for (p_, j_) in self.sync_kand if self.nbits - p_ <= 26 * 8]
            self.sync_kand.append((self.nbits, i))
            return
        self.teller += 1
        if self.teller < 26:
            return
        self.teller = 0
        t = bloktype(self.woord)
        corr = 0                        # aantal gerepareerde bits (pakketlengte), 0 = schoon
        verwacht = VOLGORDE[self.verwacht]
        if t is not None and t != verwacht and not (verwacht == "C" and t == "C'"):
            # foutloos blok, maar van een ander type dan we verwachten: zitten we in de
            # verkeerde fase? Bij twee keer achter elkaar dezelfde verschuiving: bijstellen.
            sch = (VOLGORDE.index("C" if t == "C'" else t) - self.verwacht) % 4
            if self.fase_kand == sch:
                self.verwacht = (self.verwacht + sch) % 4
                verwacht = VOLGORDE[self.verwacht]
                self.groep = [None] * 4
                self.fase_kand = None
            else:
                self.fase_kand = sch
                t = None
        elif t is not None:
            self.fase_kand = None
        if t != verwacht and not (verwacht == "C" and t == "C'"):
            # kleine fout? met het verwachte bloktype proberen te herstellen
            for kand in (("C", "C'") if verwacht == "C" else (verwacht,)):
                sy = syndroom(self.woord) ^ OFFSET[kand]
                e = CORRECTIE.get(sy)
                # A en B (PI, groeptype, stukjesnummer) alleen kleine reparaties: een verkeerd
                # 'gerepareerd' B-blok zet tekst op de verkeerde plek. C en D tot 5 bits.
                if e is not None and LENGTE[sy] > 2 and kand in ("A", "B"):
                    e = None
                if e is not None:
                    self.woord ^= e
                    t = kand
                    self.hersteld += 1
                    corr = LENGTE[sy]
                    break
        if t == verwacht or (verwacht == "C" and t == "C'"):
            self.fouten = max(0, self.fouten - 1)
            self.op_rij = 0 if corr == 0 else self.op_rij
            self._blok(t, self.woord)
            self.corr[self.verwacht] = corr
        else:
            self.fouten += 1
            self.op_rij += 1
            self.groep[self.verwacht] = None
            # synchronisatie kwijt: veel fouten, of 6 blokken achter elkaar zonder één schoon
            # blok (bijv. de bitklok is een bit verschoven bij een zwak signaal)
            if self.fouten > 12 or self.op_rij >= 6:
                self.op_rij = 0
                self.sync = False
                self.groep = [None] * 4
                self.verwacht = 0
                return
        self.verwacht = (self.verwacht + 1) % 4
        if self.verwacht == 0:
            self._groep()
            self.groep = [None] * 4

    def _blok(self, t, woord):
        i = VOLGORDE.index("C" if t == "C'" else t)
        self.groep[i] = woord >> 10

    def _groep(self):
        a, b, c, d = self.groep
        ca, cb, cc, cd = self.corr
        self.corr = [0] * 4
        if b is None:                       # zonder geldig blok B weten we niet wat erin zit
            return
        if a is None:
            # blok A (PI) kapot maar B foutloos: bij zwakke zenders gebeurt dat vaak. Als we de
            # PI al kennen gebruiken we de rest van de groep gewoon.
            if self.pi is None or cb:
                return
            a = self.pi
        elif self.pi is None and ca:
            return                          # eerste PI alleen uit een foutloos blok
        if self.pi is not None and a != self.pi:
            # andere PI: pas geloven als hij twee keer achter elkaar komt (een leesfout
            # mag niet de hele naam en radiotekst wissen)
            if self.pi_kand != a:
                self.pi_kand = a
                return
            self.reset_tekst()              # echt een andere zender
        self.pi_kand = None
        self.pi = a
        self.goed += 1
        if c is not None and d is not None and not (ca or cb or cc or cd):
            self.schoon += 1
        self.laatst_goed = time.time()
        self.recent.append(self.laatst_goed)
        gtype, versie = b >> 12, (b >> 11) & 1
        self.tp = bool((b >> 10) & 1)
        if cb == 0:                         # programmatype: alleen uit foutloze B, 2x gelijk
            pty = (b >> 5) & 0x1F
            if pty == self.pty or pty == self.pty_kand:
                self.pty = pty
            self.pty_kand = pty
        if gtype == 0 and d is not None:           # zendernaam, 2 tekens per groep
            seg = b & 3
            twee = teken(d >> 8) + teken(d & 0xFF)
            # foutloze groep telt vol, met reparaties half
            self._ps_stem(seg, twee, 1.0 if cb == 0 and cd <= 2 else 0.5, cb == 0 and cd == 0)
            self._ps_reeks(seg, twee, cb == 0 and cd == 0)
        elif gtype == 2:                           # radiotekst
            ab = (b >> 4) & 1
            if self.rt_ab is not None and ab != self.rt_ab:
                self._rt_leeg()                     # nieuwe tekst (de oude blijft staan tot de nieuwe compleet is)
            self.rt_ab = ab
            seg = b & 0xF
            if max(cc, cd) > 2:
                return                              # radiotekst niet uit grote reparaties
            if versie == 0 and c is not None and d is not None:
                stuk, breed = "".join(teken(w >> 8) + teken(w & 0xFF) for w in (c, d)), 4
            elif versie == 1 and d is not None:
                stuk, breed = teken(d >> 8) + teken(d & 0xFF), 2
            else:
                return
            self.rt_max = max(self.rt_max, seg)
            oud = "".join(self.rt[seg * breed:seg * breed + breed])
            if self.rt_ok[seg] and oud == stuk:
                self.rt_kand[seg] = None
            elif self.rt_kand[seg] != stuk:
                self.rt_kand[seg] = stuk            # eerst nog een keer zien
                return
            else:
                self.rt_kand[seg] = None
                if self.rt_ok[seg]:                 # stukje echt veranderd: tekst opnieuw verzamelen
                    self._rt_leeg()
                    self.rt_max = seg
                for k, ch in enumerate(stuk):
                    self.rt[seg * breed + k] = ch
                self.rt_ok[seg] = True
            # alleen een complete radiotekst tonen: alle stukjes tot het einde (\r of het laatste
            # stukje dat de zender stuurt) twee keer gelijk ontvangen
            tekst = "".join(self.rt)
            eind = tekst.find("\r")
            laatste = (eind // breed) if eind >= 0 else self.rt_max
            if all(self.rt_ok[:laatste + 1]):
                if eind >= 0:
                    tekst = tekst[:eind]
                self.rt_tekst = " ".join(tekst.split())

    def _ps_stem(self, seg, twee, gewicht=1.0, schoon=True):
        """Zendernaam per stukje (2 tekens) via stemmen: elk stukje telt, een leesfout
        tussendoor gooit de telling niet weg. Een stukje telt als het minstens 2 stemmen heeft
        en duidelijk meer dan de rest."""
        st = self.ps_stem[seg]
        for k in list(st):                  # oude stemmen langzaam laten vervallen
            st[k] *= 0.85
            if st[k] < 0.2:
                del st[k]
        st[twee] = st.get(twee, 0) + gewicht
        if schoon:
            self.ps_schoon[seg].add(twee)
        beste = max(st, key=st.get)
        rest = sum(v for k, v in st.items() if k != beste)
        if st[beste] < 1.8 or st[beste] < 1.5 * rest:
            return
        if beste not in self.ps_schoon[seg]:
            return                          # minstens één keer foutloos gezien
        huidig = "".join(self.ps[seg * 2:seg * 2 + 2])
        if self.ps_ok[seg] and huidig == beste:
            return
        if self.ps_ok[seg]:
            # stukje echt veranderd: de zender wisselt van naam (lopende PS, bijv. "DIT IS" ->
            # "STATION"). Opnieuw verzamelen, geen oude en nieuwe stukjes mengen.
            self.ps_ok = [False] * 4
            for i in range(4):
                if i != seg:
                    self.ps_stem[i] = {}
                    self.ps_schoon[i] = set()
        self.ps[seg * 2], self.ps[seg * 2 + 1] = beste[0], beste[1]
        self.ps_ok[seg] = True
        if all(self.ps_ok):
            self.ps_tekst = "".join(self.ps)   # alleen een complete naam tonen
            self.ps_compleet = True
        elif not self.ps_compleet:
            self.ps_tekst = "".join(self.ps)   # allereerste keer: laten zien wat er al is

    def _ps_reeks(self, seg, twee, schoon):
        """Lopende zendernaam (sinds 1.16.15): veel zenders, vooral piraten, laten de 8 tekens steeds
        wisselen ("STROBAAL" -> "  FM  " -> "DEDEMS" ...). Het stemmen per stukje mengde dan soms
        stukjes van twee woorden ("06AAEM", Jan 23 dec, 96,5 MHz). Komen de stukjes 0, 1, 2 en 3
        foutloos direct na elkaar binnen, dan horen ze bij hetzelfde woord: dat woord meteen tonen,
        net als de TEF."""
        if not schoon:
            self.ps_reeks = []
            return
        if seg == 0:
            self.ps_reeks = [twee]
        elif len(self.ps_reeks) == seg:
            self.ps_reeks.append(twee)
        else:
            self.ps_reeks = []
            return
        if len(self.ps_reeks) < 4:
            return
        naam = "".join(self.ps_reeks)
        self.ps_reeks = []
        self.ps = list(naam)
        self.ps_ok = [True] * 4
        self.ps_stem = [{naam[i * 2:i * 2 + 2]: 2.0} for i in range(4)]   # stemmen gaan vanaf hier verder
        self.ps_schoon = [{naam[i * 2:i * 2 + 2]} for i in range(4)]
        self.ps_tekst = naam
        self.ps_compleet = True
        nu = time.time()
        self.ps_woorden = [(t, w) for t, w in self.ps_woorden if nu - t < 90 and w != naam] + [(nu, naam)]
        self.ps_woorden = self.ps_woorden[-12:]

    def ps_lopend(self):
        """De woorden van een lopende zendernaam (laatste 90 s, in volgorde), of [] als de naam vast is."""
        nu = time.time()
        w = [n.strip() for t, n in self.ps_woorden if nu - t < 90 and n.strip()]
        return w if len(w) >= 2 else []

    def _rt_leeg(self):
        self.rt = [" "] * 64
        self.rt_ok = [False] * 16
        self.rt_kand = [None] * 16
        self.rt_max = 0

    def reset_tekst(self):
        self.ps = [" "] * 8
        self.ps_ok = [False] * 4
        self.ps_tekst = ""
        self.ps_compleet = False
        self.ps_stem = [{} for _ in range(4)]
        self.ps_schoon = [set() for _ in range(4)]
        self.ps_reeks = []
        self.ps_woorden = []
        self._rt_leeg()
        self.rt_ab = None
        self.rt_tekst = ""

    def score(self):
        """Aantal goede groepen in de laatste 8 seconden (11,4 per seconde is het maximum)."""
        grens = time.time() - 8
        while self.recent and self.recent[0] < grens:
            self.recent.popleft()
        return len(self.recent)

    def info(self):
        if time.time() - self.laatst_goed > 15:      # al een tijd niets: niets tonen
            return {"pi": "", "ps": "", "rt": "", "pty": "", "tp": False, "sync": False}
        return {
            "pi": f"{self.pi:04X}" if self.pi is not None else "",
            "ps": self.ps_tekst.strip(),
            "ps_lopend": self.ps_lopend(),
            "rt": self.rt_tekst,
            "pty": PTY[self.pty] if self.pi is not None else "",
            "tp": self.tp,
            "sync": time.time() - self.laatst_goed < 3,
        }


class RdsDemod:
    """57 kHz uit het multiplexsignaal -> bits. Werkt op het 24 kHz-basisband-signaal."""

    def __init__(self, fs=24000):
        self.fs = fs
        self.tb = fs / BITRATE                     # samples per bit (20,21)
        self.buf = np.zeros(0, np.float32)
        self.t_next = 0.0                          # positie van de volgende bitstart in buf
        self.fase = 0.0                            # draaggolffase (BPSK: modulo pi)
        self.dec = RdsDecoder()

    def reset(self):
        self.buf = np.zeros(0, np.float32)
        self.t_next = 0.0
        self.dec.reset()

    def __call__(self, z):
        """z: complex basisband (57 kHz al naar 0 Hz gemengd), 24 kHz."""
        if len(z) == 0:
            return
        # BPSK-fase schatten via kwadrateren (+-1 valt weg), modulo 180 graden
        f = 0.5 * np.angle(np.sum(z.astype(np.complex128) ** 2) + 1e-30)
        # dichtst bij de vorige fase kiezen, anders klapt de polariteit om
        while f - self.fase > np.pi / 2:
            f -= np.pi
        while f - self.fase < -np.pi / 2:
            f += np.pi
        self.fase += 0.5 * (f - self.fase)
        r = np.real(z * np.exp(-1j * self.fase)).astype(np.float32)
        self.buf = np.concatenate((self.buf, r))
        tb, tc = self.tb, self.tb / 2
        C = np.concatenate(([0.0], np.cumsum(self.buf, dtype=np.float64)))
        n = len(self.buf)

        def gem(a, b):          # gemiddelde over [a, b) met fractionele grenzen
            return (np.interp(b, np.arange(n + 1), C) - np.interp(a, np.arange(n + 1), C)) / (b - a)

        # bitklok bijstellen: zoek de fase met de sterkste biphase-uitslag
        nb = int((n - 2 * tb) // tb)
        if nb >= 8:
            kand = np.arange(16) * tb / 16
            starts = np.arange(nb) * tb
            e = [np.mean(np.abs(gem(starts + k, starts + k + tc) - gem(starts + k + tc, starts + k + tb))) for k in kand]
            beste = kand[int(np.argmax(e))]
            nu = self.t_next % tb
            d = (beste - nu + tb / 2) % tb - tb / 2
            self.t_next += 0.3 * d
            if self.t_next < 0:
                self.t_next += tb
        # bits beslissen
        pos = []
        t = self.t_next
        while t + tb <= n:
            pos.append(t)
            t += tb
        if pos:
            p = np.array(pos)
            m = gem(p, p + tc) - gem(p + tc, p + tb)
            self.dec.bits((m > 0).astype(np.uint8).tolist())
        # buffer inkorten, maar een stukje bewaren
        weg = int(max(0, t - tb))
        self.buf = self.buf[weg:]
        self.t_next = t - weg
