"""Insolatsiooni arvutustuum (numpy). Kasutab pipeline.py; web/engine.js on selle sõltumatu JS-teostus.

Reeglid: "Ruumi otsese päikesevalguse (insolatsiooni) kestuse arvutamise juhend", veebruar 2020
(päikese tõusunurk >= 6 kraadi, nurk fassaadiga >= 10 kraadi, vaatluspunkt 90 cm põrandast).
Kõik asimuudid on KAARDIVÕRGU asimuudid (L-EST97), mitte tõelise põhja järgi.
"""
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np

TZ = ZoneInfo("Europe/Tallinn")
STEP_MIN = 5            # ajasamm minutites
MIN_ELEV = 6.0          # juhend: päikese tõusunurk vähemalt 6 kraadi
MIN_FACADE = 10.0       # juhend: päikese asimuudi ja fassaadi vaheline nurk vähemalt 10 kraadi
GUIDE_RUN, GUIDE_TOTAL = 150, 180     # juhendi sõnastus: 2,5 h katkematult või 3 h kokku
ENOUGH_RUN, ENOUGH_TOTAL = GUIDE_RUN - STEP_MIN, GUIDE_TOTAL - STEP_MIN   # arvutuse läved: juhendi täpsus ±5 min on maha arvatud (145 ja 175)
AZ0, AZ_N = 45, 270     # horisondiprofiili asimuudivahemik 45..314, samm 1 kraad


def sun_position(when_utc, lat, lon):
    """Päikese tõusunurk ja tõeline asimuut kraadides (Meeus/NOAA, refraktsioonita)."""
    jd = when_utc.timestamp() / 86400.0 + 2440587.5
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360
    m = np.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    c = ((1.914602 - t * (0.004817 + 0.000014 * t)) * np.sin(m)
         + (0.019993 - 0.000101 * t) * np.sin(2 * m) + 0.000289 * np.sin(3 * m))
    omega = np.radians(125.04 - 1934.136 * t)
    lam = np.radians(l0 + c - 0.00569 - 0.00478 * np.sin(omega))
    eps = np.radians(23.439291 - 0.0130042 * t + 0.00256 * np.cos(omega))
    ra = np.arctan2(np.cos(eps) * np.sin(lam), np.cos(lam))
    dec = np.arcsin(np.sin(eps) * np.sin(lam))
    gmst = (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360
    h = np.radians(gmst + lon) - ra
    phi = np.radians(lat)
    el = np.arcsin(np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.cos(h))
    az = np.arctan2(-np.sin(h), np.tan(dec) * np.cos(phi) - np.sin(phi) * np.cos(h))
    return float(np.degrees(el)), float(np.degrees(az) % 360)


def sun_table(day, lat, lon, convergence):
    """Päeva ajasammud (sammu keskpunkt), kus päike on >= MIN_ELEV: [minut kohalikus ajas, el, võrgu az]."""
    rows = []
    for k in range(24 * 60 // STEP_MIN):
        minute = k * STEP_MIN + STEP_MIN / 2
        local = dt.datetime(day.year, day.month, day.day, tzinfo=TZ) + dt.timedelta(minutes=minute)
        el, az = sun_position(local.astimezone(dt.timezone.utc), lat, lon)
        if el >= MIN_ELEV:
            rows.append((minute, el, (az - convergence) % 360))
    return np.array(rows)


def ang_diff(a, b):
    return np.abs((a - b + 180) % 360 - 180)


class Raster:
    """Kõrgusväli: rida 0 on põhjas."""

    def __init__(self, data, west, north, cell):
        self.z, self.west, self.north, self.cell = data, west, north, cell

    def index(self, x, y):
        c = np.floor((x - self.west) / self.cell).astype(np.int64)
        r = np.floor((self.north - y) / self.cell).astype(np.int64)
        return r, c, (r >= 0) & (c >= 0) & (r < self.z.shape[0]) & (c < self.z.shape[1])


def horizon(points, dsm, owner, max_dist=500.0):
    """Olemasoleva olukorra horisont: tõusunurk kraadides igale punktile ja asimuudile.

    points: dict massiividega x, y, z, normal, owner. Oma hoone rasterlahtrid jäetakse vahele
    ainult seinatasapinna vahetus läheduses, nii et hoone enda tiivad varjutavad edasi.
    NaN = asimuut ei taba fassaadi.
    """
    az = AZ0 + np.arange(AZ_N)
    dist = np.concatenate([np.arange(0.5, 60, 0.5), np.arange(60, 160, 1.0), np.arange(160, max_dist, 2.0)])
    out = np.full((len(points["x"]), AZ_N), np.nan, dtype=np.float32)
    for i in range(len(points["x"])):
        delta = ang_diff(az, points["normal"][i])
        use = delta <= 90 - MIN_FACADE + 1
        a = np.radians(az[use])
        x = points["x"][i] + np.sin(a)[:, None] * dist
        y = points["y"][i] + np.cos(a)[:, None] * dist
        r, c, ok = dsm.index(x, y)
        r, c = np.where(ok, r, 0), np.where(ok, c, 0)
        z = np.where(ok, dsm.z[r, c], -1e6)
        near_wall = np.cos(np.radians(delta[use]))[:, None] * dist < 0.8
        z = np.where((owner.z[r, c] == points["owner"][i]) & near_wall, -1e6, z)
        out[i, use] = np.degrees(np.arctan((z - points["z"][i]) / dist)).max(axis=1)
    return out


def quantise(h):
    """Horisont 0,25-kraadise sammuga (ümardatud üles); 255 = päike ei taba fassaadi."""
    q = np.clip(np.ceil(np.nan_to_num(h, nan=0.0) * 4), 0, 254)
    return np.where(np.isnan(h), 255, q).astype(np.uint8)


def lit_existing(q, sun, normal):
    """Bool [punkt, ajasamm]: päike paistab punkti olemasolevate takistustega."""
    k = np.round(sun[:, 2]).astype(int) - AZ0
    inside = (k >= 0) & (k < AZ_N)
    lit = q[:, np.clip(k, 0, AZ_N - 1)] < sun[:, 1] * 4
    facade = ang_diff(sun[:, 2][None, :], normal[:, None]) <= 90 - MIN_FACADE
    return lit & facade & inside


def box_blocks(px, py, pz, sun_az, sun_el, box):
    """Kas risttahukas (cx, cy, pikkus, laius, pööre kraadides võrgu põhjast, tipu kõrgus) varjab kiire.

    Pikkus on suunatud piki pööret. Kõik massiivid peavad olema ühildatavad.
    """
    cx, cy, length, width, rot, top = box
    a = np.radians(sun_az)
    dx, dy = np.sin(a), np.cos(a)
    r = np.radians(rot)
    ux, uy, vx, vy = np.sin(r), np.cos(r), np.cos(r), -np.sin(r)
    ox, oy = px - cx, py - cy
    t0, t1 = np.zeros(np.broadcast(px, sun_az).shape), np.full(np.broadcast(px, sun_az).shape, np.inf)
    for ex, ey, half in ((ux, uy, length / 2), (vx, vy, width / 2)):
        o, d = ox * ex + oy * ey, dx * ex + dy * ey
        d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        a0, a1 = (-half - o) / d, (half - o) / d
        t0, t1 = np.maximum(t0, np.minimum(a0, a1)), np.minimum(t1, np.maximum(a0, a1))
    return (t1 > t0) & (pz + t0 * np.tan(np.radians(sun_el)) < top)


def longest_run(lit):
    best = np.zeros(lit.shape[0], int)
    run = np.zeros(lit.shape[0], int)
    for k in range(lit.shape[1]):
        run = np.where(lit[:, k], run + 1, 0)
        best = np.maximum(best, run)
    return best


def sufficient(total_min, run_min, run=ENOUGH_RUN, total=ENOUGH_TOTAL):
    """Juhend: 2,5 h katkematut või 3 h katkestustega insolatsiooni, täpsus ±5 min (vaikimisi 145 ja 175 min)."""
    return (run_min >= run) | (total_min >= total)


def classify(before, after, run=ENOUGH_RUN, total=ENOUGH_TOTAL):
    """Punkti hinnang: 0 kaotus kuni 5 min (või päikest tuleb juurde), 1 väheneb lubatud piires, 2 juba ebapiisav ja väheneb, 3 üle piiri.

    Juhendi täpsus (5 min) on juba piisava kestuse lävedes sees, seega loeb piisavuse kadumine ka siis, kui kokku kaob
    ainult üks ajasamm: lühike vari võib pika katkematu päikese pooleks teha.
    """
    tb, ta = before.sum(1) * STEP_MIN, after.sum(1) * STEP_MIN
    sb, sa = sufficient(tb, longest_run(before) * STEP_MIN, run, total), sufficient(ta, longest_run(after) * STEP_MIN, run, total)
    loss = tb - ta
    code = np.zeros(len(tb), int)
    code[loss > STEP_MIN] = 1
    code[(loss > STEP_MIN) & ~sb] = 2
    code[sb & (~sa | (loss > 0.5 * tb))] = 3
    return tb, ta, code
