"""ISS: baangegevens (TLE), overkomsten boven de eigen woonplaats en de dopplerverschuiving.

- De baan wordt berekend met SGP4 (het standaardmodel bij TLE-baangegevens), hier alleen het
  deel voor lage banen ("near earth"), en dat is precies wat het ISS is. Geen extra pakketten nodig.
- De TLE wordt van internet gehaald (CelesTrak, anders AMSAT) en bewaard in iss\\iss_tle.txt;
  hij wordt hooguit één keer per 12 uur ververst. Zonder internet wordt de bewaarde gebruikt.
- Doppler: het ISS komt met ± 7 km/s langs; op 437,550 MHz is dat tot ± 10 kHz verschil.
  De ontvangen frequentie = f × (1 − v/c), met v = de snelheid waarmee de afstand verandert.
"""
import math
import os
import threading
import time
import urllib.request

import paden

MAP = os.path.join(paden.BASIS, "iss")
TLE_BESTAND = os.path.join(MAP, "iss_tle.txt")
F_SSTV = 437_550_000                     # ARISS SSTV (Robot 36), NFM
BRONNEN = ("https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE",
           "https://www.amsat.org/tle/current/nasabare.txt")
C = 299_792_458.0
GOED_HOOGTE = 30.0                       # overkomst vanaf deze hoogste stand: goede kans op een plaatje

# WGS-72 (zoals bij TLE's hoort)
MU = 398600.8
RE = 6378.135
XKE = 60.0 / math.sqrt(RE ** 3 / MU)
J2, J3, J4 = 0.001082616, -0.00000253881, -0.00000165597
J3OJ2 = J3 / J2
X2O3 = 2.0 / 3.0
TWOPI = 2 * math.pi


# ---------------------------------------------------------------- TLE
def controle_ok(regel):
    """Controlecijfer (laatste teken) van een TLE-regel."""
    if len(regel) < 69:
        return False
    s = sum(int(c) if c.isdigit() else (1 if c == "-" else 0) for c in regel[:68])
    return regel[68].isdigit() and s % 10 == int(regel[68])


def zoek_tle(tekst, nummer="25544"):
    """De twee regels van het ISS uit een TLE-bestand (ook als er meer satellieten in staan)."""
    r = [x.rstrip() for x in tekst.splitlines()]
    for i in range(len(r) - 1):
        a, b = r[i], r[i + 1]
        if a.startswith("1 " + nummer) and b.startswith("2 " + nummer) and controle_ok(a) and controle_ok(b):
            return a, b
    return None


def _getal(s):
    s = s.strip()
    return float(s) if s else 0.0


def _exp(s):
    """' 11184-3' → 0.11184e-3 (TLE-notatie zonder punt)."""
    s = s.strip()
    if not s:
        return 0.0
    teken = -1.0 if s[0] == "-" else 1.0
    s = s.lstrip("+-")
    mant, ex = s[:-2], s[-2:]
    return teken * float("0." + mant) * 10.0 ** int(ex)


class Baan:
    """SGP4 (near earth) voor één TLE. positie(t) geeft TEME-positie en -snelheid (km, km/s)."""

    def __init__(self, r1, r2):
        self.r1, self.r2 = r1, r2
        jaar = int(r1[18:20])
        jaar += 2000 if jaar < 57 else 1900
        dag = float(r1[20:32])
        # epoch als unix-tijd
        self.epoch = _unix(jaar, 1, 1) + (dag - 1.0) * 86400.0
        self.bstar = _exp(r1[53:61])
        self.inclo = math.radians(_getal(r2[8:16]))
        self.nodeo = math.radians(_getal(r2[17:25]))
        self.ecco = float("0." + r2[26:33].strip())
        self.argpo = math.radians(_getal(r2[34:42]))
        self.mo = math.radians(_getal(r2[43:51]))
        self.no_kozai = _getal(r2[52:63]) * TWOPI / 1440.0      # rad/min
        self._init()

    def leeftijd_dagen(self, nu=None):
        return ((nu or time.time()) - self.epoch) / 86400.0

    def _init(self):
        ecco, inclo = self.ecco, self.inclo
        ss = 78.0 / RE + 1.0
        qzms2t = ((120.0 - 78.0) / RE) ** 4
        self.cosio = cosio = math.cos(inclo)
        cosio2 = cosio * cosio
        eccsq = ecco * ecco
        omeosq = 1.0 - eccsq
        rteosq = math.sqrt(omeosq)
        # Brouwer-gemiddelde beweging uit de Kozai-waarde
        ak = (XKE / self.no_kozai) ** X2O3
        d1 = 0.75 * J2 * (3.0 * cosio2 - 1.0) / (rteosq * omeosq)
        del_ = d1 / (ak * ak)
        adel = ak * (1.0 - del_ * del_ - del_ * (1.0 / 3.0 + 134.0 * del_ * del_ / 81.0))
        del_ = d1 / (adel * adel)
        self.no = no = self.no_kozai / (1.0 + del_)
        ao = (XKE / no) ** X2O3
        sinio = math.sin(inclo)
        po = ao * omeosq
        con42 = 1.0 - 5.0 * cosio2
        self.con41 = con41 = -con42 - cosio2 - cosio2
        posq = po * po
        rp = ao * (1.0 - ecco)
        self.isimp = 1 if (rp < 220.0 / RE + 1.0) else 0
        sfour = ss
        qzms24 = qzms2t
        perige = (rp - 1.0) * RE
        if perige < 156.0:
            sfour = perige - 78.0
            if perige < 98.0:
                sfour = 20.0
            qzms24 = ((120.0 - sfour) / RE) ** 4
            sfour = sfour / RE + 1.0
        pinvsq = 1.0 / posq
        tsi = 1.0 / (ao - sfour)
        self.eta = eta = ao * ecco * tsi
        etasq = eta * eta
        eeta = ecco * eta
        psisq = abs(1.0 - etasq)
        coef = qzms24 * tsi ** 4
        coef1 = coef / psisq ** 3.5
        cc2 = coef1 * no * (ao * (1.0 + 1.5 * etasq + eeta * (4.0 + etasq)) +
                            0.375 * J2 * tsi / psisq * con41 * (8.0 + 3.0 * etasq * (8.0 + etasq)))
        self.cc1 = cc1 = self.bstar * cc2
        cc3 = 0.0
        if ecco > 1.0e-4:
            cc3 = -2.0 * coef * tsi * J3OJ2 * no * sinio / ecco
        self.x1mth2 = 1.0 - cosio2
        self.cc4 = 2.0 * no * coef1 * ao * omeosq * (
            eta * (2.0 + 0.5 * etasq) + ecco * (0.5 + 2.0 * etasq) -
            J2 * tsi / (ao * psisq) * (-3.0 * con41 * (1.0 - 2.0 * eeta + etasq * (1.5 - 0.5 * eeta)) +
                                       0.75 * self.x1mth2 * (2.0 * etasq - eeta * (1.0 + etasq)) *
                                       math.cos(2.0 * self.argpo)))
        self.cc5 = 2.0 * coef1 * ao * omeosq * (1.0 + 2.75 * (etasq + eeta) + eeta * etasq)
        cosio4 = cosio2 * cosio2
        temp1 = 1.5 * J2 * pinvsq * no
        temp2 = 0.5 * temp1 * J2 * pinvsq
        temp3 = -0.46875 * J4 * pinvsq * pinvsq * no
        self.mdot = no + 0.5 * temp1 * rteosq * con41 + 0.0625 * temp2 * rteosq * (13.0 - 78.0 * cosio2 + 137.0 * cosio4)
        self.argpdot = (-0.5 * temp1 * con42 + 0.0625 * temp2 * (7.0 - 114.0 * cosio2 + 395.0 * cosio4) +
                        temp3 * (3.0 - 36.0 * cosio2 + 49.0 * cosio4))
        xhdot1 = -temp1 * cosio
        self.nodedot = xhdot1 + (0.5 * temp2 * (4.0 - 19.0 * cosio2) + 2.0 * temp3 * (3.0 - 7.0 * cosio2)) * cosio
        self.omgcof = self.bstar * cc3 * math.cos(self.argpo)
        self.xmcof = 0.0
        if ecco > 1.0e-4:
            self.xmcof = -X2O3 * coef * self.bstar / eeta
        self.nodecf = 3.5 * omeosq * xhdot1 * cc1
        self.t2cof = 1.5 * cc1
        if abs(cosio + 1.0) > 1.5e-12:
            self.xlcof = -0.25 * J3OJ2 * sinio * (3.0 + 5.0 * cosio) / (1.0 + cosio)
        else:
            self.xlcof = -0.25 * J3OJ2 * sinio * (3.0 + 5.0 * cosio) / 1.5e-12
        self.aycof = -0.5 * J3OJ2 * sinio
        self.delmo = (1.0 + eta * math.cos(self.mo)) ** 3
        self.sinmao = math.sin(self.mo)
        self.x7thm1 = 7.0 * cosio2 - 1.0
        if self.isimp != 1:
            cc1sq = cc1 * cc1
            self.d2 = 4.0 * ao * tsi * cc1sq
            temp = self.d2 * tsi * cc1 / 3.0
            self.d3 = (17.0 * ao + sfour) * temp
            self.d4 = 0.5 * temp * ao * tsi * (221.0 * ao + 31.0 * sfour) * cc1
            self.t3cof = self.d2 + 2.0 * cc1sq
            self.t4cof = 0.25 * (3.0 * self.d3 + cc1 * (12.0 * self.d2 + 10.0 * cc1sq))
            self.t5cof = 0.2 * (3.0 * self.d4 + 12.0 * cc1 * self.d3 + 6.0 * self.d2 * self.d2 +
                                15.0 * cc1sq * (2.0 * self.d2 + cc1sq))

    def positie_min(self, tsince):
        """TEME-positie (km) en -snelheid (km/s), tsince = minuten na de epoch."""
        t = tsince
        xmdf = self.mo + self.mdot * t
        argpdf = self.argpo + self.argpdot * t
        nodedf = self.nodeo + self.nodedot * t
        argpm, mm = argpdf, xmdf
        t2 = t * t
        nodem = nodedf + self.nodecf * t2
        tempa = 1.0 - self.cc1 * t
        tempe = self.bstar * self.cc4 * t
        templ = self.t2cof * t2
        if self.isimp != 1:
            delomg = self.omgcof * t
            delm = self.xmcof * ((1.0 + self.eta * math.cos(xmdf)) ** 3 - self.delmo)
            temp = delomg + delm
            mm = xmdf + temp
            argpm = argpdf - temp
            t3 = t2 * t
            t4 = t3 * t
            tempa = tempa - self.d2 * t2 - self.d3 * t3 - self.d4 * t4
            tempe = tempe + self.bstar * self.cc5 * (math.sin(mm) - self.sinmao)
            templ = templ + self.t3cof * t3 + t4 * (self.t4cof + t * self.t5cof)
        nm = self.no
        em = self.ecco
        inclm = self.inclo
        am = (XKE / nm) ** X2O3 * tempa * tempa
        nm = XKE / am ** 1.5
        em = em - tempe
        if em < 1.0e-6:
            em = 1.0e-6
        mm = mm + self.no * templ
        xlm = mm + argpm + nodem
        nodem = nodem % TWOPI
        argpm = argpm % TWOPI
        xlm = xlm % TWOPI
        mm = (xlm - argpm - nodem) % TWOPI
        sinim, cosim = math.sin(inclm), math.cos(inclm)
        ep, xincp, argpp, nodep, mp = em, inclm, argpm, nodem, mm
        sinip, cosip = sinim, cosim
        axnl = ep * math.cos(argpp)
        temp = 1.0 / (am * (1.0 - ep * ep))
        aynl = ep * math.sin(argpp) + temp * self.aycof
        xl = mp + argpp + nodep + temp * self.xlcof * axnl
        u = (xl - nodep) % TWOPI
        eo1 = u
        tem5 = 9999.9
        k = 1
        while abs(tem5) >= 1.0e-12 and k <= 10:
            sineo1, coseo1 = math.sin(eo1), math.cos(eo1)
            tem5 = 1.0 - coseo1 * axnl - sineo1 * aynl
            tem5 = (u - aynl * coseo1 + axnl * sineo1 - eo1) / tem5
            if abs(tem5) >= 0.95:
                tem5 = 0.95 if tem5 > 0 else -0.95
            eo1 += tem5
            k += 1
        ecose = axnl * coseo1 + aynl * sineo1
        esine = axnl * sineo1 - aynl * coseo1
        el2 = axnl * axnl + aynl * aynl
        pl = am * (1.0 - el2)
        rl = am * (1.0 - ecose)
        rdotl = math.sqrt(am) * esine / rl
        rvdotl = math.sqrt(pl) / rl
        betal = math.sqrt(1.0 - el2)
        temp = esine / (1.0 + betal)
        sinu = am / rl * (sineo1 - aynl - axnl * temp)
        cosu = am / rl * (coseo1 - axnl + aynl * temp)
        su = math.atan2(sinu, cosu)
        sin2u = (cosu + cosu) * sinu
        cos2u = 1.0 - 2.0 * sinu * sinu
        temp = 1.0 / pl
        temp1 = 0.5 * J2 * temp
        temp2 = temp1 * temp
        mrt = rl * (1.0 - 1.5 * temp2 * betal * self.con41) + 0.5 * temp1 * self.x1mth2 * cos2u
        su = su - 0.25 * temp2 * self.x7thm1 * sin2u
        xnode = nodep + 1.5 * temp2 * cosip * sin2u
        xinc = xincp + 1.5 * temp2 * cosip * sinip * cos2u
        mvt = rdotl - nm * temp1 * self.x1mth2 * sin2u / XKE
        rvdot = rvdotl + nm * temp1 * (self.x1mth2 * cos2u + 1.5 * self.con41) / XKE
        sinsu, cossu = math.sin(su), math.cos(su)
        snod, cnod = math.sin(xnode), math.cos(xnode)
        sini, cosi = math.sin(xinc), math.cos(xinc)
        xmx = -snod * cosi
        xmy = cnod * cosi
        ux = xmx * sinsu + cnod * cossu
        uy = xmy * sinsu + snod * cossu
        uz = sini * sinsu
        vx = xmx * cossu - cnod * sinsu
        vy = xmy * cossu - snod * sinsu
        vz = sini * cossu
        vkmps = RE * XKE / 60.0
        r = (mrt * ux * RE, mrt * uy * RE, mrt * uz * RE)
        v = ((mvt * ux + rvdot * vx) * vkmps, (mvt * uy + rvdot * vy) * vkmps, (mvt * uz + rvdot * vz) * vkmps)
        return r, v

    def positie(self, unix):
        return self.positie_min((unix - self.epoch) / 60.0)


def _unix(j, m, d):
    """Unix-tijd van 00:00 UTC op die datum."""
    a = (14 - m) // 12
    y = j + 4800 - a
    mm = m + 12 * a - 3
    jdn = d + (153 * mm + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    return (jdn - 2440588) * 86400.0


def gmst(unix):
    """Sterrentijd van Greenwich (rad)."""
    jd = unix / 86400.0 + 2440587.5
    tut1 = (jd - 2451545.0) / 36525.0
    s = (-6.2e-6 * tut1 ** 3 + 0.093104 * tut1 * tut1 + (876600.0 * 3600 + 8640184.812866) * tut1 + 67310.54841)
    return math.radians((s % 86400.0) / 240.0) % TWOPI


def kijk(baan, lat, lon, unix, hoogte_km=0.02):
    """Hoogte (°), richting (°, vanaf noord), afstand (km) en afstandssnelheid (km/s, + = gaat weg)."""
    r, v = baan.positie(unix)
    th = gmst(unix)
    # TEME → aardvast (draaiing om de aardas; poolbeweging verwaarloosd)
    c, s = math.cos(th), math.sin(th)
    x, y, z = c * r[0] + s * r[1], -s * r[0] + c * r[1], r[2]
    we = 7.292115e-5
    vx = c * v[0] + s * v[1] + we * y
    vy = -s * v[0] + c * v[1] - we * x
    vz = v[2]
    # waarnemer (WGS-84)
    f = 1 / 298.257223563
    a = 6378.137
    e2 = f * (2 - f)
    la, lo = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    ox = (n + hoogte_km) * math.cos(la) * math.cos(lo)
    oy = (n + hoogte_km) * math.cos(la) * math.sin(lo)
    oz = (n * (1 - e2) + hoogte_km) * math.sin(la)
    dx, dy, dz = x - ox, y - oy, z - oz
    afst = math.sqrt(dx * dx + dy * dy + dz * dz)
    rr = (dx * vx + dy * vy + dz * vz) / afst
    sl, cl, so, co = math.sin(la), math.cos(la), math.sin(lo), math.cos(lo)
    zuid = sl * co * dx + sl * so * dy - cl * dz
    oost = -so * dx + co * dy
    op = cl * co * dx + cl * so * dy + sl * dz
    hoogte = math.degrees(math.asin(op / afst))
    richting = math.degrees(math.atan2(oost, -zuid)) % 360.0
    return hoogte, richting, afst, rr


def doppler_hz(baan, lat, lon, unix, f=F_SSTV):
    """Hoeveel Hz de ontvangen frequentie naast f ligt (+ = hoger, ISS komt naar je toe)."""
    return -f * kijk(baan, lat, lon, unix)[3] * 1000.0 / C


def overkomsten(baan, lat, lon, van, uren=48.0, min_hoogte=0.0):
    """Lijst van overkomsten: dicts met op/top/onder (unix), max (°), richting op/onder (°)."""
    uit = []
    stap = 30.0
    t = van
    eind = van + uren * 3600.0
    vorig = kijk(baan, lat, lon, t)[0]
    if vorig > 0:                                  # nu al boven de horizon: begin zoeken
        t0 = t
        while t0 > van - 1200 and kijk(baan, lat, lon, t0)[0] > 0:
            t0 -= stap
        t = t0
        vorig = kijk(baan, lat, lon, t)[0]
    while t < eind:
        t2 = t + stap
        h = kijk(baan, lat, lon, t2)[0]
        if vorig <= 0 < h:
            op = _nul(baan, lat, lon, t, t2)
            t3 = t2
            while kijk(baan, lat, lon, t3 + stap)[0] > 0:
                t3 += stap
            onder = _nul(baan, lat, lon, t3, t3 + stap)
            # hoogste punt (gulden snede)
            a, b = op, onder
            g = (math.sqrt(5) - 1) / 2
            for _ in range(40):
                c1, c2 = b - g * (b - a), a + g * (b - a)
                if kijk(baan, lat, lon, c1)[0] > kijk(baan, lat, lon, c2)[0]:
                    b = c2
                else:
                    a = c1
            top = (a + b) / 2
            mx = kijk(baan, lat, lon, top)[0]
            if mx >= min_hoogte:
                uit.append({"op": op, "top": top, "onder": onder, "max": round(mx, 1),
                            "rich_op": round(kijk(baan, lat, lon, op)[1]),
                            "rich_onder": round(kijk(baan, lat, lon, onder)[1]),
                            "rich_top": round(kijk(baan, lat, lon, top)[1])})
            t = onder
            vorig = kijk(baan, lat, lon, t)[0]
            continue
        vorig = h
        t = t2
    return uit


def _nul(baan, lat, lon, a, b):
    for _ in range(30):
        m = (a + b) / 2
        if kijk(baan, lat, lon, m)[0] > 0:
            b = m
        else:
            a = m
    return (a + b) / 2


WINDSTREKEN = ["N", "NNO", "NO", "ONO", "O", "OZO", "ZO", "ZZO", "Z", "ZZW", "ZW", "WZW", "W", "WNW", "NW", "NNW"]
WINDSTREKEN_EN = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def windstreek(g, en=False):
    return (WINDSTREKEN_EN if en else WINDSTREKEN)[int((g % 360) / 22.5 + 0.5) % 16]


# ---------------------------------------------------------------- demo (zonder dongle en zonder internet)
DEMO_PERIODE = 12 * 60.0                 # elke 12 minuten een nagebootste overkomst van 10 minuten
DEMO_DUUR = 10 * 60.0


def _demo_fase(unix):
    return unix % DEMO_PERIODE


def demo_boven(unix):
    return 1.0 if _demo_fase(unix) < DEMO_DUUR else 0.0


def demo_hoogte(unix):
    f = _demo_fase(unix)
    return 62.0 * math.sin(math.pi * f / DEMO_DUUR) if f < DEMO_DUUR else -10.0


def demo_doppler(unix):
    f = _demo_fase(unix)
    if f >= DEMO_DUUR:
        return 0.0
    return -9500.0 * math.tanh((f - DEMO_DUUR / 2) / 100.0)


def demo_overkomsten(nu):
    begin = nu - _demo_fase(nu)
    uit = []
    for k in range(6):
        op = begin + k * DEMO_PERIODE
        if op + DEMO_DUUR <= nu:
            continue
        uit.append({"op": op, "top": op + DEMO_DUUR / 2, "onder": op + DEMO_DUUR, "max": 62.0 if k % 2 == 0 else 24.0,
                    "rich_op": 225, "rich_onder": 60, "rich_top": 150})
    return uit


# ---------------------------------------------------------------- beheer (TLE ophalen, overkomsten bijhouden)
class Iss:
    """Houdt de TLE bij (achtergrond), en geeft per moment doppler en de overkomsten."""

    def __init__(self, qth, demo=False):
        self.qth = qth                              # functie die (lat, lon) geeft
        self.demo = demo
        self.baan = None
        self.tle_tijd = 0.0                         # wanneer de TLE is opgehaald (bestandstijd)
        self.melding = ""
        self._lijst = []
        self._lijst_t = 0.0
        self._bezig = False
        self._lees_bestand()

    def _lees_bestand(self):
        try:
            with open(TLE_BESTAND, encoding="utf-8") as fh:
                r = zoek_tle(fh.read())
            if r:
                self.baan = Baan(*r)
                self.tle_tijd = os.path.getmtime(TLE_BESTAND)
        except (OSError, ValueError):
            pass

    def ververs(self, dwing=False):
        """TLE ophalen in de achtergrond als hij ontbreekt of ouder is dan 12 uur."""
        if self.demo:
            return
        if self._bezig or (not dwing and self.baan is not None and time.time() - self.tle_tijd < 12 * 3600):
            return
        self._bezig = True
        threading.Thread(target=self._haal, daemon=True).start()

    def _haal(self):
        try:
            for url in BRONNEN:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "EasyDX"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        tekst = r.read().decode("ascii", "replace")
                    tle = zoek_tle(tekst)
                    if tle:
                        os.makedirs(MAP, exist_ok=True)
                        with open(TLE_BESTAND, "w", encoding="utf-8") as fh:
                            fh.write("ISS (ZARYA)\n" + tle[0] + "\n" + tle[1] + "\n")
                        self.baan = Baan(*tle)
                        self.tle_tijd = time.time()
                        self._lijst_t = 0.0
                        self.melding = ""
                        print("ISS: baangegevens opgehaald (" + url.split("/")[2] + ")", flush=True)
                        return
                except Exception:
                    continue
            if self.baan is None:
                self.melding = "geen baangegevens – internet nodig"
        finally:
            self._bezig = False

    def doppler(self, nu=None):
        if self.demo:
            return demo_doppler(nu or time.time())
        if self.baan is None:
            return 0.0
        lat, lon = self.qth()
        return doppler_hz(self.baan, lat, lon, nu or time.time())

    def nu(self, nu=None):
        """Waar staat het ISS nu? (hoogte, richting) of None."""
        if self.demo:
            u = nu or time.time()
            return demo_hoogte(u), (225 + 195 * _demo_fase(u) / DEMO_DUUR) % 360, 800.0
        if self.baan is None:
            return None
        lat, lon = self.qth()
        h, r, afst, _ = kijk(self.baan, lat, lon, nu or time.time())
        return h, r, afst

    def lijst(self, nu=None):
        """Overkomsten vanaf nu (de lopende erbij), elke 10 minuten opnieuw berekend."""
        nu = nu or time.time()
        if self.demo:
            return demo_overkomsten(nu)
        if self.baan is None:
            return []
        if nu - self._lijst_t > 600 or not self._lijst:
            lat, lon = self.qth()
            self._lijst = overkomsten(self.baan, lat, lon, nu, 72.0, min_hoogte=5.0)   # scheerlingen weglaten
            self._lijst_t = nu
        return [p for p in self._lijst if p["onder"] > nu]

    def status(self, nu=None):
        """Alles voor het paneel: waar het ISS staat, doppler, de lopende en volgende overkomst."""
        nu = nu or time.time()
        if self.baan is None and not self.demo:
            return {"tle": False, "melding": self.melding or ("baangegevens ophalen…" if self._bezig else "geen baangegevens")}
        h, r, afst = self.nu(nu)
        lijst = self.lijst(nu)
        lopend = next((p for p in lijst if p["op"] <= nu < p["onder"]), None)
        komend = [p for p in lijst if p["op"] > nu]
        goed = next((p for p in komend if p["max"] >= GOED_HOOGTE), None)
        oud = 0.0 if self.demo else self.baan.leeftijd_dagen(nu)
        return {"tle": True, "demo": self.demo, "hoogte": round(h, 1), "richting": round(r), "km": round(afst),
                "boven": h > 0, "doppler": round(self.doppler(nu)), "lopend": lopend,
                "volgende": komend[0] if komend else None, "goede": goed,
                "lijst": lijst[:10], "tle_dagen": round(oud, 1), "melding": self.melding,
                "nu": nu}
