"""Müra: Väike kaar 33 planeeringu (DP-18-017) mürahinnangu kaardid ja sõltumatu kontrollarvutus ISO 9613-2 järgi.

Brauseri arvutus (web/noise.js) järgib sama reeglistikku, kuid on kirjutatud eraldi; vaade võrdleb mõlema tulemusi.
Kõrgused EH2000, koordinaadid L-EST97. Arvutus käib A-korrigeeritud helivõimsusega 500 Hz juures (ISO 9613-2, märkus 1),
sest mürahinnang oktaaviribasid ei avalda.
"""
import io
import math
import re

import numpy as np
import pymupdf
from PIL import Image
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

LAMBDA, ALPHA, C2, RHO = 340 / 500, 1.9, 20.0, 1.0      # lainepikkus m, õhu neeldumine dB/km, tõkke tegur, peegelduskadu dB
SKIP_S, SKIP_R, STEP = 1.0, 1.5, 1.0                    # allika ja vastuvõtja vahetu ümbrus, profiili samm, m
OWN_WALL = 1.3                                          # lähemal kui nii on vastuvõtja oma seina ees: selle peegeldust ei loeta
EVENING = (12 + 4 * 10 ** 0.5) / 16                     # päev 07-23, millest 19-23 saab +5 dB
BUCKET_DAY_H, BUCKET_NIGHT_H = 14, 5.6                  # kopp-elevaatori töötunnid päeval ja öösel (mürahinnangu tabel 8)
CLASS = {(.5, 1, .5): 30, (.5, 1, 0): 35, (0, 1, 0): 40, (0, .5, 0): 45, (1, 1, 0): 50, (1, 0, 0): 55, (.5, 0, 0): 60, (.5, 0, .5): 65, (0, 0, .5): 70, (0, 0, .25): 75}
GROUPS = ("mill", "elevator", "dryer", "bucket")


# ---------------------------------------------------------------- aruande kaardid (PDF-i vektorid)
def _ring(drawing):
    out = []
    for item in drawing["items"]:
        if item[0] == "l":
            pts = [(item[1].x, item[1].y), (item[2].x, item[2].y)]
        elif item[0] == "re":
            r = item[1]
            pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
        else:
            continue
        for q in pts:
            if not out or abs(q[0] - out[-1][0]) + abs(q[1] - out[-1][1]) > 0.02:
                out.append(q)
    return out


def _rgb(value):
    return tuple(round(v, 2) for v in value) if value else None


def split_labels(words):
    """Fassaaditasemed kujul (x, y, dB) PDF-i sõnadest (x0, y0, x1, y1, tekst, ...).

    Tase on alla 3 punkti kõrge kahekohaline arv. Kui kaks silti on kõrvuti, annab PDF need ühe sõnana („4744” on 47 ja 44): selline
    sõna jagatakse kahekohalisteks osadeks, kuid ainult siis, kui iga osa on sama lai kui lehe tavaline silt. Suurem kiri, näiteks
    aluskaardi neljakohalised numbrid, jääb puutumata.
    """
    small = [w for w in words if w[3] - w[1] < 3 and re.fullmatch(r"(\d\d)+", w[4])]
    usual = np.median([w[2] - w[0] for w in small if len(w[4]) == 2] or [0])
    out = []
    for x0, y0, x1, y1, text, *_ in small:
        n = len(text) // 2
        step = (x1 - x0) / n
        if n == 1 or abs(step - usual) <= 0.25 * usual:
            out += [(x0 + (k + .5) * step, (y0 + y1) / 2, int(text[2 * k:2 * k + 2])) for k in range(n)]
    return out


def _fit(shapes, reference):
    """Sarnasusteisendus (skaala, pööre, nihe) hoonete raskuskeskmete järgi, sobitatud hoonete arv, ruutkeskmine ja suurim jääkviga, m."""
    ea, ec = np.array([g.area for g in reference]), np.array([g.centroid.coords[0] for g in reference])
    ba, bc = np.array([g.area for g in shapes]), np.array([g.centroid.coords[0] for g in shapes]) * [1, -1]
    best = (0, None, None)
    for s in np.arange(0.55, 1.1, 0.01):
        votes = np.concatenate([ec[np.abs(ea / (a * s * s) - 1) < 0.12] - c * s for a, c in zip(ba, bc)])
        if len(votes):
            q = np.round(votes / 4).astype(int)
            u, n = np.unique(q, axis=0, return_counts=True)
            k = n.argmax()
            if n[k] > best[0]:
                best = (n[k], s, votes[(q == u[k]).all(1)].mean(0))
    _, a, t = best
    b = 0.0
    for it in range(12):
        m = np.array([[a, -b], [b, a]])
        src, dst = [], []
        for area, c in zip(ba, bc):
            d = np.hypot(*(ec - (m @ c + t)).T)
            k = d.argmin()
            if d[k] < (4 if it < 3 else 1.5) and abs(ea[k] / (area * (a * a + b * b)) - 1) < 0.1:
                src.append(c)
                dst.append(ec[k])
        x, y = np.array(src), np.array(dst)
        one, zero = np.ones(len(x)), np.zeros(len(x))
        p = np.linalg.lstsq(np.r_[np.c_[x[:, 0], -x[:, 1], one, zero], np.c_[x[:, 1], x[:, 0], zero, one]], np.r_[y[:, 0], y[:, 1]], rcond=None)[0]
        a, b, t = p[0], p[1], p[2:]
    e = np.hypot(*((np.array([[a, -b], [b, a]]) @ x.T).T + t - y).T)
    return (a, b, t[0], t[1]), len(x), float(np.sqrt((e ** 2).mean())), float(e.max())


def read_maps(paths, cfg, reference):
    """Loeb igalt mürakaardilt 5 dB tsoonid, fassaaditasemed, allikaristid ja mudelihooned ning seob need ETAK-i hoonetega."""
    docs, out = {k: pymupdf.open(p) for k, p in paths.items()}, {}
    cache = {}
    for m in cfg:
        key = (m["source"], m["page"])
        if key not in cache:
            page = docs[m["source"]][m["page"] - 1]
            cache[key] = (page.get_drawings(), page.get_text("words"))
        drawings, words = cache[key]
        y0, y1 = m["page_y"]
        shapes, cells, crosses, spots = [], [], [], []
        for d in drawings:
            r, fill, line = d["rect"], _rgb(d.get("fill")), _rgb(d.get("color"))
            if r.y1 < y0 - 2 or r.y0 > y1 + 2:
                continue
            if fill in CLASS and line is None and r.x0 > 80 and len(d["items"]) == 1 and d["items"][0][0] == "re":
                cells.append((CLASS[fill], r.x0, r.y0, r.x1, r.y1))
            elif line == (1, 0, 0) and fill is None:
                crosses += [((i[1].x + i[2].x) / 2, (i[1].y + i[2].y) / 2) for i in d["items"] if i[0] == "l"]
            elif fill and len(d["items"]) == 8 and r.width < 2.6 and r.height < 2.6:
                spots.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
            elif fill in ((.75, .75, .75), (0, .25, .5)):
                ring = _ring(d)
                if len(ring) > 3 and Polygon(ring).is_valid and Polygon(ring).area > 8:
                    shapes.append(Polygon(ring))
        inside = [g for g in shapes if g.bounds[1] >= y0 - 5 and g.bounds[3] <= y1 + 5]
        (a, b, tx, ty), n, rms, worst = _fit(inside, reference)
        at = lambda x, y: (a * x + b * y + tx, b * x - a * y + ty)
        numbers = [q for q in split_labels(words) if y0 - 2 <= q[1] <= y1 + 2]          # samal lehel võib olla mitu joonist
        facades, used = [], set()
        for x, y in spots:
            near = min(((abs(u - x) + abs(v - y), i) for i, (u, v, _) in enumerate(numbers)), default=(9, 0))
            if near[0] < 1:
                facades.append((*at(x, y), numbers[near[1]][2]))
                used.add(near[1])
        rects = [(lv, *at(x0, y1_), *at(x1, y0_)) for lv, x0, y0_, x1, y1_ in cells]
        out[m["id"]] = {"cells": rects, "facades": facades, "crosses": [at(*c) for c in crosses], "matched": n, "rms": rms, "max_error": worst,
                        "marks": len(spots), "labels": len(numbers), "labels_used": len(used),
                        "buildings": [affine_transform(g, [a, b, b, -a, tx, ty]) for g in shapes]}
    return out


def class_raster(cells, extent, cell):
    x0, y0, x1, y1 = extent
    z = np.zeros((round((y1 - y0) / cell), round((x1 - x0) / cell)), np.uint8)
    for lv, a, b, c, d in cells:
        i0, i1 = (int(math.ceil((v - x0) / cell - 0.5)) for v in (a, c))
        j0, j1 = (int(math.ceil((y1 - v) / cell - 0.5)) for v in (d, b))
        z[max(j0, 0):max(j1, 0), max(i0, 0):max(i1, 0)] = lv
    return z


def zone_polygons(cells):
    out = {}
    for lv in sorted({c[0] for c in cells}):
        out[lv] = unary_union([box(a - .03, b - .03, c + .03, d + .03) for q, a, b, c, d in cells if q == lv]).buffer(0)
    return out


def traffic_images(path, cfg):
    """KSH joonised 17-18: väljavõte linna strateegilisest mürakaardist, ekraanipildi nupud läbipaistvaks."""
    doc, out = pymupdf.open(path), []
    images = [doc.extract_image(x[0]) for x in doc[cfg["page"] - 1].get_images(full=True)]
    images = [i for i in images if i["width"] > 1000]
    for m, raw in zip(cfg["maps"], images):
        im = np.array(Image.open(io.BytesIO(raw["image"])).convert("RGBA"))
        for x0, y0, x1, y1 in cfg["mask_px"]:
            im[y0:y1, x0:x1, 3] = 0
        x0, y0 = cfg["mask_px"][0][2], cfg["mask_px"][1][3]
        im = im[y0:, x0:]
        buf = io.BytesIO()
        Image.fromarray(im).save(buf, "WEBP", quality=62, method=6)
        s = cfg["m_per_px"]
        out.append({"id": m["id"], "png": buf.getvalue(), "extent": [m["west"] + x0 * s, m["north"] - (y0 + im.shape[0]) * s, m["west"] + (x0 + im.shape[1]) * s, m["north"] - y0 * s]})
    return out


# ---------------------------------------------------------------- levikumudel
class Field:
    """1 m kõrgusvõrk (allolevate 0,5 m lahtrite maksimum, täpsus 0,1 m) ja sile maapind."""

    def __init__(self, z, west, north, ground):
        self.z, self.west, self.north, self.ground = z, west, north, ground

    def at(self, x, y):
        c, r = np.floor(x - self.west).astype(int), np.floor(self.north - y).astype(int)
        ok = (c >= 0) & (r >= 0) & (c < self.z.shape[1]) & (r < self.z.shape[0])
        return np.where(ok, self.z[np.clip(r, 0, self.z.shape[0] - 1), np.clip(c, 0, self.z.shape[1] - 1)], -1e6)


def pool(raster, west, north, nx, ny):
    """Kõrgusväli 0,5 m -> 1 m."""
    c, r = round((west - raster.west) / raster.cell), round((raster.north - north) / raster.cell)
    z = raster.z[r:r + 2 * ny, c:c + 2 * nx]
    return np.maximum.reduce([z[::2, ::2], z[1::2, ::2], z[::2, 1::2], z[1::2, 1::2]])


def wall_list(buildings, field_z, west, north, hubs, reach=230.0, min_len=3.0):
    """Peegeldavad seinad: hoonete sirged küljed, mis on väljast vähemalt 2,5 m kõrgemad."""
    f, rows = Field(field_z, west, north, None), []
    for fid, kind, geom in buildings:
        if geom.distance(hubs) > reach:
            continue
        for poly in getattr(geom, "geoms", [geom]):
            q = poly.simplify(0.4)
            ring, ccw = list(q.exterior.coords), q.exterior.is_ccw
            for (xa, ya, *_), (xb, yb, *_) in zip(ring, ring[1:]):
                n = math.hypot(xb - xa, yb - ya)
                if n < min_len:
                    continue
                ux, uy = (xb - xa) / n, (yb - ya) / n
                nx, ny = (uy, -ux) if ccw else (-uy, ux)                # väljapoole
                s = np.linspace(.15, .85, 5) * n
                top = float(np.median(f.at(xa + ux * s - nx * 1.5, ya + uy * s - ny * 1.5)))
                out = float(np.median(f.at(xa + ux * s + nx * 1.5, ya + uy * s + ny * 1.5)))
                if top - out > 2.5 and out > 0:
                    rows.append((*((xa, ya, xb, yb) if ccw else (xb, yb, xa, ya)), top, top - out, kind))     # välispind paremal
    return np.array(rows).reshape(-1, 7)


def box_walls(b, top):
    """Kavandatava hoone neli seina väljapoole suunatud järjekorras (päripäeva), normaal paremal pool -> (xa, ya, xb, yb)."""
    r = math.radians(b["rot"])
    ux, uy, l, w = math.sin(r), math.cos(r), b["length"] / 2, b["width"] / 2
    c = [(b["cx"] + i * l * ux + k * w * uy, b["cy"] + i * l * uy - k * w * ux) for i, k in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
    return [(*p, *q, top, top - b["base"], 9) for p, q in zip(c, c[1:] + c[:1])]


def _hull(t, z, use, sz, rz, d):
    """Kiire ülemine kumer ümbris allikast vastuvõtjani: murdepunktid kauguse järjekorras kujul (read, kaugus, kõrgus)."""
    z = np.where(use, z, -np.inf)
    n, found = len(d), []
    todo = [(np.arange(n), np.zeros(n), sz, d, rz)]
    while todo:
        item = todo.pop()
        if len(item) == 3:
            found.append(item)
            continue
        rows, t0, z0, t1, z1 = item
        tr, at = t[rows], np.arange(len(rows))
        line = z0[:, None] + (z1 - z0)[:, None] * (tr - t0[:, None]) / np.maximum(t1 - t0, 1e-6)[:, None]
        h = np.where((tr > t0[:, None] + 1e-6) & (tr < t1[:, None] - 1e-6), z[rows] - line, -np.inf)
        k = h.argmax(1)
        hit = h[at, k] > 1e-6
        if not hit.any():
            continue
        rows, k = rows[hit], k[hit]
        tm, zm = t[rows, k], z[rows, k]
        todo += [(rows, tm, zm, t1[hit], z1[hit]), (rows, tm, zm), (rows, t0[hit], z0[hit], tm, zm)]      # vasak pool võetakse esimesena
    return found


def _loss(sz, rz, hs, hr, dh, t, z, use):
    """Levikukadu A (dB), Lp = Lw - A: hajumine, õhk, maapind (alternatiivne meetod, valem 10) ja tõkked (valem 14)."""
    d = np.sqrt(dh ** 2 + (rz - sz) ** 2)
    ground = np.maximum(0, 4.8 - (hs + hr) / d * (17 + 300 / d))
    omega = 10 * np.log10(1 + (dh ** 2 + (hs - hr) ** 2) / (dh ** 2 + (hs + hr) ** 2))
    n = len(dh)
    length, e, first = np.zeros(n), np.zeros(n), np.full(n, np.nan)
    lt, lz = np.zeros(n), sz.copy()
    for r, tm, zm in _hull(t, z, use, sz, rz, dh):
        s, new = np.hypot(tm - lt[r], zm - lz[r]), np.isnan(first[r])
        first[r[new]] = s[new]
        e[r[~new]] += s[~new]
        length[r] += s
        lt[r], lz[r] = tm, zm
    blocked = ~np.isnan(first)
    last = np.hypot(dh - lt, rz - lz)
    detour = np.maximum(length + last - d, 1e-6)
    double = e > 0                                                      # kaks või enam murdeserva, ükskõik kui lähestikku
    r = (5 * LAMBDA / np.where(double, e, 1)) ** 2
    c3 = np.where(double, (1 + r) / (1 / 3 + r), 1)
    met = np.exp(-np.sqrt(np.where(blocked, first, 0) * last * d / (2 * detour)) / 2000)
    screen = np.where(blocked, np.minimum(10 * np.log10(3 + C2 / LAMBDA * c3 * detour * met), np.where(double, 25, 20)), 0)
    return 20 * np.log10(d) + 11 + ALPHA * d / 1000 - omega + np.maximum(ground, screen)


def _screen(src, ux, uy):
    """Kaugus allikat ümbritseva müraekraanini antud suunas."""
    out = np.full(len(ux), np.nan)
    for (xa, ya), (xb, yb) in zip(src["screen"], src["screen"][1:] + src["screen"][:1]):
        ex, ey, ax, ay = xb - xa, yb - ya, xa - src["x"], ya - src["y"]
        det = ux * ey - uy * ex
        with np.errstate(divide="ignore", invalid="ignore"):
            t, s = (ax * ey - ay * ex) / det, (ax * uy - ay * ux) / det
        ok = (np.abs(det) > 1e-9) & (t > 0) & (s >= 0) & (s <= 1)
        out[ok] = np.fmin(out[ok], t[ok])
    return out


def energy(src, rx, ry, rz, field, walls, chunk=2500):
    """Ühe punktallika energia (10^(L/10)) vastuvõtjates: otsetee ja esimest järku peegeldused."""
    total = np.zeros(len(rx))
    gs = float(field.ground(np.array([src["x"]]), np.array([src["y"]]))[0])
    gr = field.ground(rx, ry)
    hs = max(src["z"] - gs, 0.5)

    def add(i, x0, y0, dh, wall=None):
        """i: vastuvõtjate indeksid, (x0, y0): allikas või selle kujutis."""
        ux, uy = (rx[i] - x0) / dh, (ry[i] - y0) / dh
        t = np.arange(SKIP_S + STEP / 2, max(float(dh.max()) - SKIP_R, SKIP_S + STEP), STEP) * np.ones((len(i), 1))
        use = t < (dh - SKIP_R)[:, None]
        px, py = x0 + ux[:, None] * t, y0 + uy[:, None] * t
        sx, sy = ux, uy
        if wall is not None:
            nx, ny = wall["n"]
            g = (px - wall["x"]) * nx + (py - wall["y"]) * ny          # kujutise pool on seina taga (g < 0): peegelda tagasi
            px, py = np.where(g < 0, px - 2 * g * nx, px), np.where(g < 0, py - 2 * g * ny, py)
            use &= np.abs(g) > 1.2
            k = ux * nx + uy * ny
            sx, sy = ux - 2 * k * nx, uy - 2 * k * ny
        z = field.at(px, py)
        if src.get("screen"):
            ts = _screen(src, sx, sy)
            t, z, use = np.c_[ts, t], np.c_[np.full(len(i), src["screen_top"]), z], np.c_[~np.isnan(ts) & (ts < dh), use]
            t[:, 0] = np.where(np.isnan(t[:, 0]), -1, t[:, 0])
        a = _loss(np.full(len(i), src["z"]), rz[i], hs, np.maximum(rz[i] - gr[i], 0.5), dh, t, z, use)
        total[i] += 10 ** ((src["lwa"] - a - (RHO if wall else 0)) / 10)

    dh = np.maximum(np.hypot(rx - src["x"], ry - src["y"]), 0.5)
    for k in range(0, len(rx), chunk):
        add(np.arange(k, min(k + chunk, len(rx))), src["x"], src["y"], dh[k:k + chunk])
    for xa, ya, xb, yb, top, height, _ in walls:
        n = math.hypot(xb - xa, yb - ya)
        ux, uy = (xb - xa) / n, (yb - ya) / n
        nx, ny = uy, -ux
        f = (src["x"] - xa) * nx + (src["y"] - ya) * ny
        if f < 0.3:
            continue
        x0, y0 = src["x"] - 2 * f * nx, src["y"] - 2 * f * ny
        rf = (rx - xa) * nx + (ry - ya) * ny
        i = np.flatnonzero(rf > OWN_WALL)
        if not len(i):
            continue
        u = f / (f + rf[i])
        px, py = x0 + (rx[i] - x0) * u, y0 + (ry[i] - y0) * u
        s, pz = (px - xa) * ux + (py - ya) * uy, src["z"] + (rz[i] - src["z"]) * u
        keep = (s > 0) & (s < n) & (pz < top) & (pz > top - height)
        i, u, rfi = i[keep], u[keep], rf[i][keep]
        if not len(i):
            continue
        dh_ = np.hypot(rx[i] - x0, ry[i] - y0)
        d = np.sqrt(dh_ ** 2 + (rz[i] - src["z"]) ** 2)
        ok = (min(n, height) * (f + rfi) / d) ** 2 > 2 * LAMBDA * u * (1 - u) * d      # peegelduse tingimus (valem 19)
        ok &= src["lwa"] - 20 * np.log10(d) - 9 > 15
        i, dh_ = i[ok], dh_[ok]
        for k in range(0, len(i), chunk):
            add(i[k:k + chunk], x0, y0, dh_[k:k + chunk], {"x": xa, "y": ya, "n": (nx, ny)})
    return total


def weights(scenario, mitigation_db, bucket_evening_h=None):
    """Stsenaarium -> allikarühmade energiakordajad. Päevas on õhtune +5 dB ja elevaatori tonaalsus +5 dB, öösel elevaator seisab.

    Aruanne ei ütle, mitu kopp-elevaatori 14 päevasest töötunnist jääb õhtusse. Vaikimisi on need jaotatud ühtlaselt (3,5 h õhtul);
    bucket_evening_h annab tundlikkuse arvutamiseks teise jaotuse.
    """
    day, state = scenario.split("_")
    cut = {"dryer": 1.0, "base": 0.0, "mitigated": 10 ** (-mitigation_db / 10)}[state]
    if day == "day":
        bucket = EVENING * BUCKET_DAY_H / 16 if bucket_evening_h is None else (BUCKET_DAY_H - bucket_evening_h + bucket_evening_h * 10 ** 0.5) / 16
        return {"mill": EVENING, "elevator": EVENING * 10 ** 0.5, "dryer": EVENING * cut, "bucket": bucket * cut}
    return {"mill": 1.0, "elevator": 0.0, "dryer": cut, "bucket": BUCKET_NIGHT_H / 8 * cut}


def level(parts, scenario, mitigation_db, bucket_evening_h=None):
    w = weights(scenario, mitigation_db, bucket_evening_h)
    return 10 * np.log10(sum(w[g] * parts[g] for g in GROUPS) + 1e-3)


def place_sources(rows, roof_at, ground_at, parts=4):
    """Tabeli allikad -> punktallikad absoluutkõrgusega. Kopp-elevaator on joonallikas, jagatud neljaks osaks."""
    out = []
    for p in rows:
        x, y = p["x"], p["y"]
        roof, ground = float(roof_at(x, y)), float(ground_at(x, y))
        base = roof if p["height_from"] == "roof" else ground
        item = {"id": p["id"], "group": p["group"], "x": x, "y": y, "lwa": p["lwa_db"], "z": base + p["height_m"]}
        if p.get("screen_ring"):
            item |= {"screen": [tuple(c) for c in p["screen_ring"]], "screen_top": base + p["screen_top_m"]}
        if p.get("height_to_m"):
            step = (p["height_to_m"] - p["height_m"]) / parts
            out += [{**item, "z": base + p["height_m"] + step * (k + .5), "lwa": p["lwa_db"] - 10 * math.log10(parts)} for k in range(parts)]
        else:
            out.append(item)
    return out


def propagate(sources, rx, ry, rz, field, walls):
    parts = {g: np.zeros(len(rx)) for g in GROUPS}
    for s in sources:
        parts[s["group"]] += energy(s, rx, ry, rz, field, walls)
    return parts


def facade_points(boxes, fh):
    """Kavandatavate hoonete fassaadipunktid: iga u 6 m, iga korrus, 1 m seinast, 1,5 m põrandast."""
    rows = []
    for k, b in enumerate(boxes):
        for xa, ya, xb, yb, *_ in box_walls(b, 0):
            n = math.hypot(xb - xa, yb - ya)
            ux, uy = (xb - xa) / n, (yb - ya) / n
            m = max(1, math.floor(n / 6 + 0.5 + 1e-9))
            for q in range(m):
                s = (q + .5) / m * n
                rows += [(k, fl, xa + ux * s + uy, ya + uy * s - ux, b["base"] + fl * fh + 1.5) for fl in range(b["floors"])]
    return np.array(rows)


def line_blocked(sources, x, y, polygons):
    """Punktid, mille sirge mõne põhiallikani läbib antud hulknurki (hoonestus on pärast mürahinnangut muutunud)."""
    if not polygons:
        return np.zeros(len(x), bool)
    from shapely import intersects, linestrings, prepare
    zone = unary_union(polygons)
    prepare(zone)
    out = np.zeros(len(x), bool)
    for s in sources:
        out |= intersects(zone, linestrings(np.stack([np.c_[np.full(len(x), s[0]), np.full(len(x), s[1])], np.c_[x, y]], 1)))
    return out
