"""Lembitu tn 1b / Väike kaar 41, 41b (DP-25-003): hoonestusmahu ja insolatsiooni arvutuskäik.

project.yaml + see fail + data/source + data/overrides annavad alati sama tulemuse.
Kogu geomeetria on L-EST97-s (EPSG:3301), kõrgused EH2000 järgi (EVRF2007).
"""
import base64
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal
import gzip
import hashlib
import json
import logging
import math
import platform
import shlex
from collections import Counter
from pathlib import Path

import duckdb
import numpy as np
import rasterio
import yaml
from astral import Observer
from astral.sun import azimuth as astral_azimuth, elevation as astral_elevation
from pyproj import CRS, Proj, Transformer
from rasterio.features import rasterize
from shapely import constrained_delaunay_triangles, contains_xy, make_valid
from shapely.affinity import rotate, translate
from shapely.geometry import MultiPoint, Point, Polygon, box, mapping, shape
from shapely.ops import unary_union

from openmapstack.checks.spatial import connect_spatial
from openmapstack.credits import credit_payload, html_credits
from openmapstack.delivery import metadata_json, targets, write_evidence
from openmapstack.findings import read_findings, write_findings

import noise
import solar

ROOT = Path(__file__).resolve().parent
SRC, OVR, OUT = ROOT / "data/source", ROOT / "data/overrides", ROOT / "data/derived"
RUNS, VALIDATION = ROOT / "runs", ROOT / "validation"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("pipeline")


def step(project, step_id):
    return next(s for s in project["processing"]["steps"] if s["id"] == step_id)


def load(name):
    return json.loads((SRC / name).read_text())


def polygons(geom):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon" and g.area > 0]


def rect(cx, cy, length, width, rot):
    """Ristkülik; rot = pikitelje suund võrgu põhjast päripäeva."""
    return translate(rotate(box(-width / 2, -length / 2, width / 2, length / 2), -rot, origin=(0, 0)), cx, cy)


# ---------------------------------------------------------------- vaatega ühised reeglid (web/engine.js)
# Halvima asukoha otsing kasutab samu tehteid samas järjekorras mis brauser: sama hoonestusala test, sama maapinna kõrgus
# ja sama otsinguvõrk. Koordinaadid on siin plaani keskpunkti (ox, oy) suhtes, kõrgused Z0 suhtes, nagu vaates.
Z0 = 50.0
RAD = math.pi / 180


def corners(cx, cy, length, width, rot):
    """Ristküliku nurgad nagu Engine.corners."""
    ux, uy, l, w = math.sin(rot * RAD), math.cos(rot * RAD), length / 2, width / 2
    return [(cx + i * l * ux + k * w * uy, cy + i * l * uy - k * w * ux) for i, k in ((1, 1), (1, -1), (-1, -1), (-1, 1))]


def terrain5(ground, s=10):
    """Maapind 5 m võrgus sentimeetrites Z0 suhtes; vaade saab sama massiivi."""
    return np.round((ground.z[s // 2::s, s // 2::s] - Z0) * 100).astype(np.uint16)


class Ground5:
    """Engine.ground5 ja Engine.baseOf: maapind bilineaarselt 5 m võrgust, hoone alus nurkade ja keskpunkti keskmisena."""

    def __init__(self, ground, ox, oy, s=10):
        z = terrain5(ground, s)
        self.ny, self.nx = z.shape
        self.z, self.cell = z.ravel().tolist(), s * ground.cell
        self.e0, self.e1 = ground.west - ox, ground.north - oy

    def __call__(self, x, y):
        half, z, n = self.cell / 2, self.z, self.nx
        u = min(max((x - self.e0 - half) / self.cell, 0), self.nx - 1.001)
        v = min(max((self.e1 - y - half) / self.cell, 0), self.ny - 1.001)
        i, j = math.floor(u), math.floor(v)
        f, g, k = u - i, v - j, j * n + i
        return ((z[k] * (1 - f) + z[k + 1] * f) * (1 - g) + (z[k + n] * (1 - f) + z[k + n + 1] * f) * g) / 100

    def base(self, cx, cy, length, width, rot):
        s = 0
        for x, y in corners(cx, cy, length, width, rot) + [(cx, cy)]:
            s += self(x, y)
        return s / 5


def js_round2(v):
    """+v.toFixed(2) JavaScriptis: täpse kahendväärtuse ümardamine sajandikeks, pooled ülespoole (v >= 0)."""
    return float(Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _inside(px, py, ring):
    """engine.js inside(): paarsuse reegel, serv (i, i - 1)."""
    ax, ay, bx, by = ring[:, :1], ring[:, 1:], np.roll(ring[:, :1], 1, 0), np.roll(ring[:, 1:], 1, 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        hit = ((ay > py) != (by > py)) & (px < (bx - ax) * (py - ay) / (by - ay) + ax)
    return hit.sum(0) % 2 == 1


def _side(a, b, c):
    return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])


class ViewZone:
    """Hoonestusala nii, nagu vaade seda näeb: välisrõngad 0,1 m täpsusega. contains() = Engine.inZone, candidates() = Engine.candidates."""

    def __init__(self, rings10):
        self.rings = [np.array(r, float).reshape(-1, 2) / 10 for r in rings10]
        self.cache = {}

    def contains(self, cx, cy, length, width, rot):
        key = (cx, cy, length, width, rot)
        if key not in self.cache:
            c = np.array(corners(cx, cy, length, width, rot))
            self.cache[key] = any(self._fits(c, ring) for ring in self.rings)
        return self.cache[key]

    @staticmethod
    def _fits(c, ring):
        """Kõik nurgad rõnga sees ja ükski rõnga serv ei lõiku ristküliku servaga."""
        if not _inside(c[:, 0], c[:, 1], ring).all():
            return False
        a, b, p, q = ring[:-1, None], ring[1:, None], c[None], np.roll(c, -1, 0)[None]
        return not ((_side(a, b, p) * _side(a, b, q) < 0) & (_side(p, q, a) * _side(p, q, b) < 0)).any()

    def candidates(self, length, width, grid, turn):
        """Võrgupunktid täismeetritest (rõngaste vasak alumine nurk alla ümardatuna) ja kõik pöörded, mis mahuvad alale."""
        allp = np.vstack(self.rings)
        x0, y0 = math.floor(allp[:, 0].min()), math.floor(allp[:, 1].min())
        gx, gy = np.meshgrid(np.arange(x0, allp[:, 0].max(), grid), np.arange(y0, allp[:, 1].max(), grid))
        gx, gy = gx.ravel(), gy.ravel()
        ok = np.zeros(len(gx), bool)
        for ring in self.rings:
            ok |= _inside(gx, gy, ring)
        return [(float(x), float(y), float(rot)) for x, y in zip(gx[ok], gy[ok]) for rot in np.arange(0, 180, turn)
                if self.contains(float(x), float(y), length, width, float(rot))]


# ---------------------------------------------------------------- 1. lähteandmed ja stsenaarium
def load_inputs(project):
    plan_json = load("plan_area.esri.json")
    record = plan_json["features"][0]
    assert record["attributes"]["Plan_nr"] == "DP-25-003" and plan_json["spatialReference"]["wkid"] == 3301
    plan = Polygon(record["geometry"]["rings"][0])
    parcels = {f["properties"]["tunnus"]: (f["properties"]["l_aadress"], make_valid(shape(f["geometry"])))
               for f in load("cadastre.geojson")["features"]}
    etak = {f["properties"]["etak_id"]: (f["properties"], make_valid(shape(f["geometry"])))
            for f in load("etak_buildings.geojson")["features"]}
    lod2 = {f["properties"]["etak_id"]: f for f in load("lod2_buildings.geojson")["features"]}
    return plan, parcels, etak, lod2


def require_unique_ids(planned, path):
    """Hoone tunnus on võti müratasemete tabelis, järeldustes ja vaates, seega ei tohi see korduda: peata enne, kui midagi kirjutatakse."""
    count = Counter(str(b["id"]) for b in planned)
    twice = [f"{i} ({n} hoonel)" for i, n in count.items() if n > 1]
    if twice:
        free = next(f"H{n}" for n in range(1, len(count) + 2) if f"H{n}" not in count)
        raise SystemExit(f"Failis {path} on sama tunnus mitmel hoonel: {', '.join(twice)}. Anna igale hoonele väljal \"id\" oma tunnus (vaba on näiteks {free}) ja käivita arvutus uuesti. Midagi ei ole muudetud.")


def apply_overrides(project, plan, parcels, etak):
    """Lammutatavad hooned (hide_source_feature), kavandatavad hooned (add_scenario) ning olemasolevad rajatised ja DP-18-017 mahutid (add_feature)."""
    hidden, status, planned, added = set(), {}, [], {"existing_structures": [], "dp33_silos": [], "dp33_volumes": [], "noise_sources": [], "noise_measurements": []}
    outlines = {f["properties"]["etak_id"]: make_valid(shape(f["geometry"])) for f in load("etak_structures.geojson")["features"]}
    outlines |= {i: g for i, (_, g) in etak.items()}
    mill = parcels["79504:004:0020"][1]
    for item in project["overrides"]:
        if item["action"] == "hide_source_feature":
            fid = int(item["target"]["feature_id"])
            ok = fid in etak and plan.contains(etak[fid][1].centroid)
            hidden |= {fid} if ok else set()
            status[item["id"]] = "applied" if ok else "rejected"
        elif item["action"] == "add_scenario":
            for f in json.loads((ROOT / item["geometry_file"]["path"]).read_text())["features"]:
                p = f["properties"]
                geom = rect(p["cx"], p["cy"], p["length_m"], p["width_m"], p["rotation_deg"])
                assert geom.symmetric_difference(shape(f["geometry"])).area < 1, p["id"]
                planned.append({**p, "geom": geom})
            require_unique_ids(planned, item["geometry_file"]["path"])
            status[item["id"]] = "applied" if planned else "rejected"
        elif item["action"] == "add_feature":
            rows = [{**f["properties"], "geom": shape(f["geometry"])} for f in json.loads((ROOT / item["geometry_file"]["path"]).read_text())["features"]]
            if item["layer"] == "existing_structures":       # iga osa peab asuma oma ETAK-i kontuuris
                ok = all(r["etak_id"] in outlines and r["geom"].within(outlines[r["etak_id"]].buffer(1.5)) for r in rows)
            elif item["layer"] == "dp33_volumes":            # lubatud hoonemahud: sama krunt, ei kattu elevaatoriga; asendatavad hooned on samal krundil
                ok = len(rows) == 6 and all(r["geom"].within(mill.buffer(0.1)) and not r["geom"].intersects(plan) and r["geom"].intersection(outlines[718035]).area < 1
                                            and all(i in etak and etak[i][1].centroid.within(mill) for i in r["replaces"]) for r in rows)
            elif item["layer"] == "noise_sources":           # müraallikad: Väike kaar 33 krundil, helivõimsus tabeli vahemikus
                ok = len(rows) == 7 and all(r["geom"].within(mill) and 60 <= r["lwa_db"] <= 110 for r in rows)
            elif item["layer"] == "noise_measurements":
                ok = len(rows) == 4 and all(r["geom"].distance(mill) < 60 for r in rows)
            else:                                            # uued mahutid: Väike kaar 33 krundil, väljaspool DP-25-003 ala
                ok = len(rows) == 4 and all(r["geom"].within(mill) and not r["geom"].intersects(plan) and r["geom"].centroid.distance(Point(r["cx"], r["cy"])) < 0.1 for r in rows)
            added[item["layer"]] = rows if ok else []
            status[item["id"]] = "applied" if ok else "rejected"
    return hidden, planned, added, status


def buildable_zone(project, plan, parcels, etak, hidden, silos):
    cfg = step(project, "derive_buildable_zone")["parameters"]
    railway = parcels[cfg["railway_parcel"]][1].difference(plan.buffer(0.05))
    edge = plan.exterior.intersection(railway.buffer(0.5))
    street = edge.buffer(cfg["street_width_m"], cap_style="flat").intersection(plan)
    keep = unary_union([g for i, (p, g) in etak.items() if i not in hidden and p["tyyp"] in (10, 20, 50) and g.distance(plan) < 20] + [m["geom"] for m in silos])
    zone = plan.buffer(-cfg["setback_m"]).difference(street).difference(keep.buffer(cfg["fire_gap_m"])).buffer(-5).buffer(5)
    return make_valid(zone), make_valid(street)


# ---------------------------------------------------------------- 2. kõrgusväli
def triangles(feature):
    """LOD2 multipatch -> kolmnurgad (kõdunud ja täpselt topelt kolmnurgad jäetakse välja)."""
    tris = []
    for poly in feature["geometry"]["coordinates"]:
        ring = []
        for c in poly[0]:
            if not ring or c != ring[-1]:
                ring.append(c)
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        for k in range(1, len(ring) - 1):
            t = np.array([ring[0], ring[k], ring[k + 1]], float)
            if np.linalg.norm(np.cross(t[1] - t[0], t[2] - t[0])) > 0.02:
                tris.append(t)
    return tris


def prism_mesh(poly, base, top):
    ring = [c[:2] for c in poly.exterior.coords][:-1]
    tris = []
    for (xa, ya), (xb, yb) in zip(ring, ring[1:] + ring[:1]):
        tris += [np.array([(xa, ya, base), (xb, yb, base), (xb, yb, top)]), np.array([(xa, ya, base), (xb, yb, top), (xa, ya, top)])]
    for tri in constrained_delaunay_triangles(Polygon(ring)).geoms:
        tris.append(np.array([(x, y, top) for x, y in list(tri.exterior.coords)[:3]]))
    return tris


def structure_mesh(p, ground):
    """Rajatis kolmnurkadena: prism (lame katus), gable (viilkatus, hari piki pikkust) või cone (koonuskatusega silinder)."""
    base = p.get("base_m") or float(np.nanmin(sample(ground, *np.array([c[:2] for c in p["geom"].exterior.coords]).T)))
    if p["form"] == "prism":
        return prism_mesh(p["geom"].simplify(0.05), base, p["top_m"])
    eave, top = p["eave_m"], p["top_m"]
    if p["form"] == "cone":
        a = np.linspace(0, 2 * np.pi, 41)
        ring = [(p["cx"] + p["radius_m"] * math.cos(t), p["cy"] + p["radius_m"] * math.sin(t)) for t in a[:-1]]
        tris = prism_mesh(Polygon(ring), base, eave)[:2 * len(ring)]
        return tris + [np.array([(*m, eave), (*n, eave), (p["cx"], p["cy"], top)]) for m, n in zip(ring, ring[1:] + ring[:1])]
    assert p["form"] == "gable", p["form"]
    r = math.radians(p["rotation_deg"])
    at = lambda u, v: (p["cx"] + u * math.sin(r) + v * math.cos(r), p["cy"] + u * math.cos(r) - v * math.sin(r))
    l, w = p["length_m"] / 2, p["width_m"] / 2
    a, b, c, d, e, f = at(-l, -w), at(l, -w), at(l, w), at(-l, w), at(-l, 0), at(l, 0)
    tris = prism_mesh(Polygon([a, b, c, d]), base, eave)[:8]
    quad = lambda q: [np.array([q[0], q[1], q[2]]), np.array([q[0], q[2], q[3]])]
    tris += quad([(*a, eave), (*b, eave), (*f, top), (*e, top)]) + quad([(*c, eave), (*d, eave), (*e, top), (*f, top)])
    return tris + [np.array([(*a, eave), (*e, top), (*d, eave)]), np.array([(*b, eave), (*c, eave), (*f, top)])]


def burn_roofs(grid, owner, west, north, cell, tris, owner_id):
    for t in tris:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = t
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < 1e-3:
            continue
        c0, c1 = int((t[:, 0].min() - west) / cell), int((t[:, 0].max() - west) / cell) + 1
        r0, r1 = int((north - t[:, 1].max()) / cell), int((north - t[:, 1].min()) / cell) + 1
        c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, grid.shape[1] - 1), min(r1, grid.shape[0] - 1)
        if c1 < c0 or r1 < r0:
            continue
        xs = west + (np.arange(c0, c1 + 1) + 0.5) * cell
        ys = north - (np.arange(r0, r1 + 1) + 0.5) * cell
        a = ((y1 - y2) * (xs[None, :] - x2) + (x2 - x1) * (ys[:, None] - y2)) / det
        b = ((y2 - y0) * (xs[None, :] - x2) + (x0 - x2) * (ys[:, None] - y2)) / det
        z = a * z0 + b * z1 + (1 - a - b) * z2
        view, own = grid[r0:r1 + 1, c0:c1 + 1], owner[r0:r1 + 1, c0:c1 + 1]
        hit = (a >= -1e-6) & (b >= -1e-6) & (a + b <= 1 + 1e-6) & (z > view)
        view[hit], own[hit] = z[hit], owner_id


def height_fields(etak, lod2, hidden, cell, structures=(), silos=(), volumes=()):
    with rasterio.open(SRC / "dtm_1m.tif") as ds:
        assert ds.crs.to_epsg() == 3301 and ds.res == (1.0, 1.0)
        dtm, west, north = ds.read(1), ds.bounds.left, ds.bounds.top
    assert (dtm > 0).all()
    f = round(1 / cell)
    ground = np.repeat(np.repeat(dtm, f, 0), f, 1).astype(np.float32)
    dsm, owner = ground.copy(), np.zeros(ground.shape, np.int32)
    mesh, fallback, unknown = {}, [], []
    without, owner_b = ground.copy(), np.zeros(ground.shape, np.int32)
    R = solar.Raster
    for fid, feature in lod2.items():
        mesh[fid] = triangles(feature)
    for p in structures:                      # rajatised ja hooned, mida LOD2-s ei ole
        mesh.setdefault(p["etak_id"], []).extend(structure_mesh(p, R(ground, west, north, cell)))
    for fid, (p, g) in etak.items():          # hooned, millel LOD2 mudel puudub: ETAK-i kõrgusega risttahukas
        if fid in mesh or p["tyyp"] not in (10, 20, 50):
            continue
        if not p["korgus_m"]:
            unknown.append(fid)
            continue
        fallback.append(fid)
        mesh[fid] = []
        for poly in polygons(g):
            mask = rasterize([poly], out_shape=ground.shape, transform=rasterio.transform.from_origin(west, north, cell, cell)) > 0
            base = float(ground[mask].min()) if mask.any() else float(ground.min())
            top = base + p["korgus_m"]
            for grid, own in ((dsm, owner),) + (() if fid in hidden else ((without, owner_b),)):
                hit = mask & (grid < top)
                grid[hit], own[hit] = top, fid
            mesh[fid] += prism_mesh(poly.simplify(0.2), base, top)
    for fid, tris in mesh.items():
        if fid in fallback:
            continue
        burn_roofs(dsm, owner, west, north, cell, tris, fid)
        if fid not in hidden:
            burn_roofs(without, owner_b, west, north, cell, tris, fid)
    # DP-18-017 hooned: asendatavad laod maha, lubatud mahud juurde; kus praegune hoone on kõrgem, jääb see kehtima
    gone, later = {i for v in volumes for i in v["replaces"]}, []
    assert not gone & (set(fallback) | hidden)
    for off in (set(), hidden):
        grid, own = ground.copy(), np.zeros(ground.shape, np.int32)
        for fid, tris in mesh.items():
            if fid in gone or fid in off:
                continue
            if fid in fallback:
                for poly in polygons(etak[fid][1]):
                    mask = rasterize([poly], out_shape=ground.shape, transform=rasterio.transform.from_origin(west, north, cell, cell)) > 0
                    top = (float(ground[mask].min()) if mask.any() else float(ground.min())) + etak[fid][0]["korgus_m"]
                    hit = mask & (grid < top)
                    grid[hit], own[hit] = top, fid
            else:
                burn_roofs(grid, own, west, north, cell, tris, fid)
        for k, p in enumerate(volumes):
            burn_roofs(grid, own, west, north, cell, structure_mesh(p, R(ground, west, north, cell)), -11 - k)
        later += [R(grid, west, north, cell), R(own, west, north, cell)]
    new, new_mesh = np.full(ground.shape, -1e6, np.float32), {}      # DP-18-017 mahutid eraldi, et vaates saaks need välja lülitada
    for k, p in enumerate(silos):
        new_mesh[-1 - k] = structure_mesh(p, R(ground, west, north, cell))
        burn_roofs(new, np.zeros(ground.shape, np.int32), west, north, cell, new_mesh[-1 - k], -1 - k)
    for k, p in enumerate(volumes):
        new_mesh[-11 - k] = structure_mesh(p, R(ground, west, north, cell))
    return (R(ground, west, north, cell), R(new, west, north, cell), new_mesh, R(dsm, west, north, cell), R(owner, west, north, cell),
            R(without, west, north, cell), R(owner_b, west, north, cell), later, mesh, fallback, unknown)


def sample(raster, x, y):
    r, c, ok = raster.index(np.asarray(x, float), np.asarray(y, float))
    return np.where(ok, raster.z[np.clip(r, 0, raster.z.shape[0] - 1), np.clip(c, 0, raster.z.shape[1] - 1)], np.nan)


# ---------------------------------------------------------------- 3. naabrid ja vaatluspunktid
def observation_points(project, plan, etak, hidden, ground, dsm):
    cfg = step(project, "observation_points")["parameters"]
    near = {i: g for i, (p, g) in etak.items() if p["tyyp"] == cfg["etak_tyyp"] and i not in hidden and p["korgus_m"]
            and g.distance(plan) <= cfg["max_distance_m"]}
    solid = [(i, g) for i, (p, g) in etak.items() if p["tyyp"] in (10, 20, 50) and g.distance(plan) <= cfg["max_distance_m"] + 50]
    rows = []
    for fid in sorted(near):
        geom = near[fid]
        touching = [g for i, g in solid if i != fid and g.distance(geom) < 1.0]
        for poly in polygons(geom):
            ring = list(poly.simplify(0.3).exterior.coords)
            ccw = poly.exterior.is_ccw
            for (xa, ya), (xb, yb) in zip(ring, ring[1:]):
                length = math.hypot(xb - xa, yb - ya)
                if length < cfg["min_wall_m"]:
                    continue
                ux, uy = (xb - xa) / length, (yb - ya) / length
                nx, ny = (uy, -ux) if ccw else (-uy, ux)      # väljapoole suunatud normaal
                count = max(1, round(length / cfg["spacing_m"]))
                for k in range(count):
                    s = (k + 0.5) / count * length
                    wx, wy = xa + ux * s, ya + uy * s
                    if any(g.contains(Point(wx + nx * 0.8, wy + ny * 0.8)) for g in touching):
                        continue
                    base = float(sample(ground, wx + nx, wy + ny))
                    eave = float(np.nanmax(sample(dsm, [wx - nx * 0.8, wx - nx * 1.5], [wy - ny * 0.8, wy - ny * 1.5]))) - base
                    level = 0
                    while level == 0 or base + cfg["first_level_m"] + level * cfg["storey_m"] + 0.9 <= base + eave:
                        if eave < 2.2 or level > 15:
                            break
                        rows.append((fid, level, wx + nx * 0.3, wy + ny * 0.3, base + cfg["first_level_m"] + level * cfg["storey_m"],
                                     math.degrees(math.atan2(nx, ny)) % 360))
                        level += 1
    a = np.array([r[1:] for r in rows])
    return {"owner": np.array([r[0] for r in rows]), "level": a[:, 0].astype(int), "x": a[:, 1], "y": a[:, 2], "z": a[:, 3], "normal": a[:, 4]}


# ---------------------------------------------------------------- 4. halvima asukoha otsing
def worst_positions(project, vzone, g5, ox, oy, points, ids, sun, lit_before, lit_b, reach, floor_height):
    """Igale naabrile ja korruselisusele tüüphoone asukoht, mis vähendab insolatsiooni kõige rohkem.

    Asukohad on täismeetrites ja pöörded 2,5° kordsed, nii et vaade saab avaldatud koha täpselt samana. Hoonestusala test ja
    hoone alus on samad mis vaates (ViewZone, Ground5). Otsing loeb kiiruse pärast ainult paare, mida kogu hoonestusala täis
    ehitamine varjaks (reach); leitud kohtade tulemus arvutatakse lõpuks uuesti kõigi valgustatud paaridega (exact).
    """
    cfg = step(project, "worst_position_search")["parameters"]
    length, width = cfg["probe_length_m"], cfg["probe_width_m"]
    floors = cfg["floors"]
    tops = np.array([f * floor_height + cfg["parapet_m"] for f in floors])
    cands = [(ox + x, oy + y, rot) for x, y, rot in vzone.candidates(length, width, cfg["grid_m"], cfg["rotation_step_deg"])]
    log.info("halvima asukoha kandidaate %d", len(cands))
    fits = lambda cand: vzone.contains(cand[0] - ox, cand[1] - oy, length, width, cand[2])
    bases = {}

    def base(cand):
        if cand not in bases:
            bases[cand] = Z0 + g5.base(cand[0] - ox, cand[1] - oy, length, width, cand[2])
        return bases[cand]

    def blocked(pairs, cand):
        """Iga paari vajalik tipukõrgus hoone aluse suhtes (varjab, kui hoone on sellest kõrgem)."""
        i, k = pairs
        return entry_height(points["x"][i], points["y"][i], points["z"][i], sun[k, 2], sun[k, 1], (cand[0], cand[1], length, width, cand[2])) - base(cand)

    results = []
    for j, fid in enumerate(ids):
        mine = np.flatnonzero(points["owner"] == fid)
        i, k = np.nonzero(lit_b[mine] & reach[mine])
        pairs = (mine[i], k)
        before = lit_before[mine].sum(1) * solar.STEP_MIN
        free = lit_b[mine].sum(1) * solar.STEP_MIN
        best, most = [(-1, None, None)] * len(floors), [(0, 0, None)] * len(floors)
        enough = solar.sufficient(before, solar.longest_run(lit_before[mine]) * solar.STEP_MIN)

        def over_limit(mask):
            """Punktid, mis enne said piisavalt päikest ja lähevad nüüd üle juhendi piiri."""
            hidden = np.bincount(i[mask], minlength=len(mine))
            after = free - hidden * solar.STEP_MIN
            bad = (before - after > 0.5 * before) | (after < solar.ENOUGH_RUN)
            for r in np.flatnonzero(~bad & (after < solar.ENOUGH_TOTAL) & enough & (hidden > 0)):
                lit = lit_b[mine[r]].copy()
                lit[k[mask & (i == r)]] = False
                bad[r] = solar.longest_run(lit[None, :])[0] * solar.STEP_MIN < solar.ENOUGH_RUN
            return int((bad & enough).sum())

        if len(i):
            def consider(cand):
                need = blocked(pairs, cand)
                for q, top in enumerate(tops):
                    mask = need < top
                    n = int(mask.sum())
                    if n > best[q][0]:
                        best[q] = (n, cand, mask)
                    if n:
                        m = over_limit(mask)
                        if m and (m, n) > most[q][:2]:
                            most[q] = (m, n, cand)
            for cand in cands:
                consider(cand)
            for move, turn in ((4, 10), (2, 5), (1, 2.5)):
                for q in range(len(floors)):
                    for x, y, rot in {c for c in (best[q][1], most[q][2]) if c}:
                        for ddx in (-move, 0, move):
                            for ddy in (-move, 0, move):
                                for dr in (-turn, 0, turn):
                                    cand = (x + ddx, y + ddy, (rot + dr) % 180)
                                    if fits(cand):
                                        consider(cand)
        # Leitud kohad (kõigi korruselisuste parimad) uuesti kõigi valgustatud paaridega. Iga korruselisus saab neist
        # kõige rohkem varjava koha ja kõige rohkem punkte üle piiri viiva koha, seega on tulemus korruste kaupa monotoonne.
        seen = [c for q in range(len(floors)) for c in (best[q][1], most[q][2]) if c]
        found = list(dict.fromkeys(seen))
        ai, ak = np.nonzero(lit_b[mine])
        need = {c: entry_height(points["x"][mine[ai]], points["y"][mine[ai]], points["z"][mine[ai]], sun[ak, 2], sun[ak, 1], (c[0], c[1], length, width, c[2])) - base(c) for c in found}

        def exact(c, top):
            hit = need[c] < top
            lit = lit_b[mine].copy()
            lit[ai[hit], ak[hit]] = False
            tb, ta, code = solar.classify(lit_before[mine], lit)
            return int(hit.sum()), tb - ta, int((code == 3).sum())

        for q, fl in enumerate(floors):
            own = [c for c in (best[q][1], most[q][2]) if c]                  # võrdsel juhul jääb selle korruselisuse enda leid
            got = [(c, *exact(c, tops[q])) for c in dict.fromkeys(own + found)]
            top_n = max([g for g in got if g[1] > 0], key=lambda g: g[1], default=None)
            top_m = max([g for g in got if g[3] > 0], key=lambda g: (g[3], g[1]), default=None)
            cand, n, loss, over = top_n if top_n else (None, 0, before - free, 0)
            results.append({"etak_id": int(fid), "floors": fl, "x": round(float(cand[0]), 2) if n > 0 else None, "y": round(float(cand[1]), 2) if n > 0 else None,
                            "rotation_deg": round(float(cand[2]), 1) if n > 0 else None, "loss_mean_h": round(float(loss.mean()) / 60, 3),
                            "loss_max_h": round(float(loss.max()) / 60, 3), "points": len(mine), "points_over_limit": over,
                            "over_points": top_m[3] if top_m else 0, "over_x": round(float(top_m[0][0]), 2) if top_m else None, "over_y": round(float(top_m[0][1]), 2) if top_m else None,
                            "over_rotation_deg": round(float(top_m[0][2]), 1) if top_m else None})
    return results


def entry_height(px, py, pz, sun_az, sun_el, box5):
    """Päikesekiire kõrgus (abs) risttahukasse sisenemisel; inf kui kiir ei läbi seda."""
    cx, cy, length, width, rot = box5
    a, r = np.radians(sun_az), math.radians(rot)
    dx, dy = np.sin(a), np.cos(a)
    t0, t1 = np.zeros(len(px)), np.full(len(px), np.inf)
    for ex, ey, half in ((math.sin(r), math.cos(r), length / 2), (math.cos(r), -math.sin(r), width / 2)):
        o, d = (px - cx) * ex + (py - cy) * ey, dx * ex + dy * ey
        d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        a0, a1 = (-half - o) / d, (half - o) / d
        t0, t1 = np.maximum(t0, np.minimum(a0, a1)), np.minimum(t1, np.maximum(a0, a1))
    return np.where(t1 > t0, pz + t0 * np.tan(np.radians(sun_el)), np.inf)


# ---------------------------------------------------------------- 5. müra
MAP_FILES = {"A": "dp_18_017_noise_a", "B": "dp_18_017_noise_b"}
SCENARIOS = ("night_dryer", "night_base", "night_mitigated", "day_dryer", "day_base", "day_mitigated")
REPORT_NIGHT_OVER = ("Lembitu tn 8", "Lembitu tn 10", "Lembitu tn 10a", "Lembitu tn 12")      # mürahinnang 201123-1-A, lk 15, tekst joonise 5 juures
LIMITS = {"II": {"day": 60, "night": 45}, "III": {"day": 65, "night": 50}}
# Aruandega võrdluse tingimus, pandud paika enne lõppvõrdlust (project.yaml: noise_model_matches_report). Vaade näitab sama tingimust.
NOISE_CRITERION = {"grid_within_one_class": 0.85, "grid_mean_difference_db": 2, "facade_mean_difference_db": 2, "facade_mean_abs_difference_db": 5}
NOISE_BROKEN = {"grid_within_one_class": 0.75, "grid_mean_difference_db": 4}


def meets_criterion(r):
    c = NOISE_CRITERION
    return (r["grid_within_one_class"] >= c["grid_within_one_class"] and abs(r["grid_mean_difference_db"]) <= c["grid_mean_difference_db"]
            and abs(r["facade_mean_difference_db"]) <= c["facade_mean_difference_db"] and r["facade_mean_abs_difference_db"] <= c["facade_mean_abs_difference_db"])


def smooth_ground(ground):
    """Maapind 5 m võrgust bilineaarselt, samamoodi nagu brauseris."""
    s = round(5 / ground.cell)
    z = np.round((ground.z[s // 2::s, s // 2::s] - 50) * 100) / 100 + 50

    def at(x, y):
        u = np.clip((np.asarray(x, float) - ground.west - 2.5) / 5, 0, z.shape[1] - 1.001)
        v = np.clip((ground.north - np.asarray(y, float) - 2.5) / 5, 0, z.shape[0] - 1.001)
        i, j = u.astype(int), v.astype(int)
        f, g = u - i, v - j
        return (z[j, i] * (1 - f) + z[j, i + 1] * f) * (1 - g) + (z[j + 1, i] * (1 - f) + z[j + 1, i + 1] * f) * g
    return at


def noise_analysis(project, plan, etak, hidden, gone, ground, dsm_a, dsm_b, dsm_s, dsm_a1, dsm_b1, added, volumes, pts, ids, boxes, fh, parapet):
    """Mürahinnangu kaardid, kontrollarvutus samadel tingimustel ja tasemed naabrite ning kavandatavate hoonete fassaadidel."""
    maps_cfg, cfg = step(project, "read_noise_maps")["parameters"], step(project, "noise_model")["parameters"]
    west, north, nx, ny = cfg["domain"]
    mitigation = cfg["mitigation_db"]
    outline = {f["properties"]["etak_id"]: make_valid(shape(f["geometry"])) for f in load("etak_structures.geojson")["features"]}
    solid = [(i, g) for i, (_, g) in etak.items()] + [(i, outline[i]) for i in sorted({s["etak_id"] for s in added["existing_structures"]} & set(outline))]
    rows = added["noise_sources"]
    hubs = MultiPoint([(r["x"], r["y"]) for r in rows])
    reference = [g for _, g in solid if g.distance(hubs) < 330]
    source_path = {k: ROOT / project["sources"][v]["pin"]["path"] for k, v in MAP_FILES.items()}
    maps = noise.read_maps(source_path, maps_cfg["maps"], reference)
    log.info("mürakaarte %d, sidumise ruutkeskmine (suurim) viga %s m", len(maps), ", ".join(f"{m['rms']:.2f} ({m['max_error']:.2f})" for m in maps.values()))

    at_ground = smooth_ground(ground)
    quant = lambda z: np.round((z - 50) * 10).astype(np.float64) / 10 + 50      # samad detsimeetrid mis vaate võrgus (noise_scene dm), kahekordse täpsusega
    pooled = {k: noise.pool(r, west, north, nx, ny) for k, r in {"a": dsm_a, "b": dsm_b, "a1": dsm_a1, "b1": dsm_b1, "s": dsm_s}.items()}
    fields = {"today": quant(pooled["a"]), "dp33": quant(np.maximum(pooled["b1"], pooled["s"]))}
    layout = fields["dp33"].copy()
    gx, gy = np.meshgrid(west + np.arange(nx) + .5, north - np.arange(ny) - .5)
    for b in boxes:
        r = math.radians(b["rot"])
        u, v = (gx - b["cx"]) * math.sin(r) + (gy - b["cy"]) * math.cos(r), (gx - b["cx"]) * math.cos(r) - (gy - b["cy"]) * math.sin(r)
        hit = (np.abs(u) <= b["length"] / 2) & (np.abs(v) <= b["width"] / 2)
        layout[hit] = np.maximum(layout[hit], b["base"] + b["floors"] * fh + parapet)
    fields["layout"] = layout
    field = {k: noise.Field(z, west, north, at_ground) for k, z in fields.items()}
    kind = lambda i: 2 if i in hidden else 0
    walls0 = noise.wall_list([(i, kind(i), g) for i, g in solid], quant(pooled["a"]), west, north, hubs)
    walls1 = noise.wall_list([(i, kind(i), g) for i, g in solid if i not in gone] + [(0, 0, v["geom"]) for v in volumes], quant(pooled["a1"]), west, north, hubs)
    new_walls = np.array([w for b in boxes for w in noise.box_walls(b, b["base"] + b["floors"] * fh + parapet)])
    walls = {"today": walls0, "dp33": walls1[walls1[:, 6] == 0], "layout": np.vstack([walls1[walls1[:, 6] == 0], new_walls])}
    src = {"today": noise.place_sources(rows, lambda x, y: sample(dsm_a, x, y), lambda x, y: at_ground(x, y)),
           "dp33": noise.place_sources(rows, lambda x, y: sample(dsm_a1, x, y), lambda x, y: at_ground(x, y))}
    src["layout"] = src["dp33"]
    run = lambda name, x, y, z: noise.propagate(src[name], x, y, z, field[name], walls[name])

    # 1) samad tingimused mis aruandes: tänane hoonestus, 2 m maapinnast
    now = unary_union([g.buffer(1) for _, g in solid])
    lost = {}
    for b in maps["J4"]["buildings"]:
        if b.area > 40 and b.difference(now).area > 0.5 * b.area and b.centroid.distance(hubs) < 330:
            lost[tuple(round(v) for v in b.centroid.coords[0])] = b
    lost = list(lost.values())
    main_xy = [(r["x"], r["y"]) for r in rows if r["id"] in ("N1", "E1", "D1")]
    ex, sp = cfg["check_extent"], cfg["check_grid_m"]
    cx, cy = np.meshgrid(np.arange(ex[0] + sp / 2, ex[2], sp), np.arange(ex[3] - sp / 2, ex[1], -sp))
    shape_, cx, cy = cx.shape, cx.ravel(), cy.ravel()
    open_ = field["today"].at(cx, cy) - at_ground(cx, cy) < 1.5
    same = open_ & ~noise.line_blocked(main_xy, cx, cy, lost)
    parts = {g: np.zeros(len(cx)) for g in noise.GROUPS}
    got = run("today", cx[open_], cy[open_], at_ground(cx[open_], cy[open_]) + cfg["map_height_m"])
    for g in parts:
        parts[g][open_] = got[g]
    check, grids = [], {}
    raster = {m["id"]: noise.class_raster(maps[m["id"]]["cells"], ex, 1.0) for m in maps_cfg["maps"]}
    pick = lambda mid: raster[mid][(ex[3] - cy).astype(int), (cx - ex[0]).astype(int)].astype(int)
    for m in maps_cfg["maps"]:
        if m["extension"] or m["scenario"].endswith("mitigated"):
            continue
        mine, cls = noise.level(parts, m["scenario"], mitigation), pick(m["id"])
        use = same & (cls > 0)
        f = np.array(maps[m["id"]]["facades"], float)
        f = f[~noise.line_blocked(main_xy, f[:, 0], f[:, 1], lost)]
        e = noise.level(run("today", f[:, 0], f[:, 1], at_ground(f[:, 0], f[:, 1]) + cfg["map_height_m"]), m["scenario"], mitigation) - f[:, 2]
        band = np.clip(np.floor(mine / 5) * 5, 5, 250)                  # arvutatud 5 dB klass ümardamata tasemest; sama klass läheb vaate erinevuse kaardile
        off = np.abs(band - cls)[use]
        check.append({"map_id": m["id"], "figure": m["figure"], "scenario": m["scenario"], "grid_cells": int(use.sum()), "grid_comparable_cells": int(same.sum()), "grid_same_class": round(float((off == 0).mean()), 3),
                      "grid_within_one_class": round(float((off <= 5).mean()), 3), "grid_mean_difference_db": round(float((mine - cls - 2.5)[use].mean()), 2), "facade_points": len(e),
                      "facade_mean_difference_db": round(float(e.mean()), 2), "facade_mean_abs_difference_db": round(float(np.abs(e).mean()), 2), "facade_within_5_db": round(float((np.abs(e) <= 5).mean()), 3)})
        grids[m["id"]] = np.where(same, band, np.where(open_, 255, 0)).astype(np.uint8).reshape(shape_)       # klassi alampiir dB; 255 = hoonestus on muutunud

    # vahe aruande kaardiga raudtee pool, kus on ka DP-25-003 ala
    rail_side = (cx + cy > cfg["rail_side"][0]) & (cy > cfg["rail_side"][1]) & (cx > cfg["rail_side"][2])
    for r in check:
        cls, mine = pick(r["map_id"]), noise.level(parts, r["scenario"], mitigation)
        use = same & (cls > 0) & rail_side
        r["rail_side_difference_db"] = round(float((mine - cls - 2.5)[use].mean()), 1)
        r["criterion_met"] = meets_criterion(r)

    # 2) sisemine kooskõla: leevendusmeetmetega öökaart ja laienduse kaardid
    side = lambda box4: (cx > box4[0]) & (cy > box4[1]) & (cx < box4[2]) & (cy < box4[3]) & open_
    west_side, plan_side = side(cfg["west_side"]), contains_xy(plan, cx, cy) & open_
    def gap(a, b, where):
        p, q = pick(a), pick(b)
        m = where & (p > 0) & (q > 0)
        return round(float((p - q)[m].mean()), 1)
    west_level = lambda scen, extra=0.0: round(float(np.mean(10 * np.log10(10 ** (noise.level(parts, scen, mitigation)[west_side] / 10) + extra * parts["elevator"][west_side]))), 1)
    tonal = next(r["tonal_db"] for r in rows if r["group"] == "elevator")          # tabeli tonaalsusparandus elevaatori summutile
    consistency = {"mitigated_night_minus_night_west": gap("T2", "J5", west_side), "elevator_tonal_db": tonal,
                   "night_west_dryer": west_level("night_dryer"), "night_west_mitigated": west_level("night_mitigated"),
                   "night_west_mitigated_with_elevator": west_level("night_mitigated", 10 ** (tonal / 10)),
                   "extension_minus_today_west_day": gap("J8", "J4", west_side), "extension_minus_today_plan_day": gap("J8", "J4", plan_side),
                   "lost_on_plan_m2": round(sum(b.area for b in lost if b.intersection(plan).area > 0.5 * b.area)),
                   "under_volume": [r["id"] for r in rows if r["height_from"] == "roof" and any(v["geom"].contains(r["geom"]) and v["top_m"] > sample(dsm_a, r["x"], r["y"]) + 1 for v in volumes)]}

    # 3) tasemed fassaadidel: naabrid ja kavandatavad hooned avaldatud taustal (DP-18-017 ehitatud, näidispaigutus)
    a = np.radians(pts["normal"])
    px, py, pz = pts["x"] + .7 * np.sin(a), pts["y"] + .7 * np.cos(a), pts["z"]
    near = (np.hypot(px - hubs.centroid.x, py - hubs.centroid.y) < cfg["facade_reach_m"]) & (px > west) & (px < west + nx) & (py < north) & (py > north - ny)
    i = np.flatnonzero(near)
    before, after = run("today", px[i], py[i], pz[i]), run("layout", px[i], py[i], pz[i])
    reported = {}
    for m in maps_cfg["maps"]:
        for x, y, v in maps[m["id"]]["facades"]:
            fid = min((g.distance(Point(x, y)), k) for k, g in solid if g.distance(Point(x, y)) < 3) if any(g.distance(Point(x, y)) < 3 for _, g in solid) else None
            if fid:
                reported.setdefault(m["id"], {}).setdefault(fid[1], []).append(v)
    levels, spots = [], []                               # spots: iga tabelirea energiad (avaldatud taust, täna) ja punktid
    for fid in ids:
        m = pts["owner"][i] == fid
        for fl in sorted(set(pts["level"][i][m].tolist())):
            k = m & (pts["level"][i] == fl)
            row = {"kind": "neighbour", "object_id": str(fid), "name": etak[fid][0]["ads_lahiaadress"] or f"ETAK {fid}", "floor": fl + 1, "category": "II"}
            row |= {s: round(float(noise.level(after, s, mitigation)[k].max()), 1) for s in SCENARIOS}
            row |= {f"today_{s}": round(float(noise.level(before, s, mitigation)[k].max()), 1) for s in SCENARIOS}
            levels.append(row)
            spots.append((after, before, k))
    q = noise.facade_points(boxes, fh)
    own = run("layout", q[:, 2], q[:, 3], q[:, 4])
    for n, b in enumerate(boxes):
        for fl in range(b["floors"]):
            k = (q[:, 0] == n) & (q[:, 1] == fl)
            row = {"kind": "planned", "object_id": b["id"], "name": b["id"], "floor": fl + 1, "category": "III"}
            row |= {s: round(float(noise.level(own, s, mitigation)[k].max()), 1) for s in SCENARIOS}
            levels.append(row | {f"today_{s}": None for s in SCENARIOS})
            spots.append((own, None, k))
    # Kopp-elevaatori 14 päevasest töötunnist jääb õhtusse 19–23 vähemalt 2 h (07–19 on 12 h) ja kõige rohkem 4 h: kõik päevased tasemed mõlemal piiril
    cases = []                                           # (rida, veerg, energiad, punktid)
    for r, (now_, then, k) in zip(levels, spots):
        cases += [(r, pre + s, e_, k) for pre, e_ in (("", now_), ("today_", then)) if e_ is not None for s in SCENARIOS if s.startswith("day")]
    share = {h: np.array([noise.level(e_, s.removeprefix("today_"), mitigation, h)[k].max() for _, s, e_, k in cases]) for h in (None, 2, 4)}
    assert all(round(float(v), 1) == r[s] for v, (r, s, _, _) in zip(share[None], cases))
    change = np.maximum(np.abs(share[2] - share[None]), np.abs(share[4] - share[None]))
    def largest(kind):
        n = max((n for n, c in enumerate(cases) if c[0]["kind"] == kind), key=lambda n: change[n])
        return {"name": cases[n][0]["name"], "floor": cases[n][0]["floor"], "column": cases[n][1], "change_db": round(float(change[n]), 2), "levels_db": [round(float(share[h][n]), 1) for h in (2, None, 4)]}
    # piir, mida ükski tase ületada ei saa, ükskõik milline on paigutus: ainult kopp-elevaatori enda energia muutub
    bound = [10 * math.log10(noise.weights("day_dryer", mitigation, h)["bucket"] / noise.weights("day_dryer", mitigation)["bucket"]) for h in (2, 4)]
    assert all(bound[0] - 1e-9 <= d <= bound[1] + 1e-9 for h in (2, 4) for d in share[h] - share[None])
    consistency["bucket_evening"] = {"evening_hours": [2, noise.BUCKET_DAY_H * 4 / 16, 4], "bound_db": [round(b, 2) for b in bound], "neighbour": largest("neighbour"), "planned": largest("planned"),
                                     "levels_over_day_limit": [sum(round(float(v), 1) > LIMITS[c[0]["category"]]["day"] for v, c in zip(share[h], cases)) for h in (2, None, 4)]}
    report_max = {mid: {str(f): max(v) for f, v in r.items()} for mid, r in reported.items()}
    # hooned, mille juures aruande tekst (joonis 5) nimetab öise piirväärtuse ületamist: mida näitavad sama joonise klassid ja fassaaditasemed ning kontrollarvutus
    named = {}
    for name in REPORT_NIGHT_OVER:
        fid = next(k for k in ids if etak[k][0]["ads_lahiaadress"] == name)
        gap = lambda c: etak[fid][1].distance(box(*c[1:]))
        named[name] = {"band": max(c[0] for c in maps["J5"]["cells"] if gap(c) < 1), "gap_m": min(gap(c) for c in maps["J5"]["cells"] if c[0] >= LIMITS["II"]["night"]),
                       "facade": report_max.get("J5", {}).get(str(fid)), "calc": [r["today_night_dryer"] for r in levels if r["kind"] == "neighbour" and r["object_id"] == str(fid)]}
    mine_max = {}
    for r in levels:
        if r["kind"] == "neighbour":
            cur = mine_max.setdefault(r["object_id"], {})
            for s in SCENARIOS:
                cur[s] = max(cur.get(s, 0), r[f"today_{s}"])
    # 4) mõõtepunktid: arvutus ilma hinnatud taseme parandusteta
    m = added["noise_measurements"]
    mx, my = np.array([r["x"] for r in m]), np.array([r["y"] for r in m])
    e = run("today", mx, my, at_ground(mx, my) + 1.5)
    raw = lambda *g: 10 * np.log10(sum(e[k] for k in g))
    calm, season = raw("mill", "elevator"), raw("mill", "elevator", "dryer", "bucket")
    measured = [{"id": r["id"], "name": r["name"], "laeq_2020_08_27": r["laeq_2020_08_27"], "laeq_2023_07_26": r["laeq_2023_07_26"], "calc_with_dryer": round(float(season[n]), 1), "calc_without_dryer": round(float(calm[n]), 1)} for n, r in enumerate(m)]
    # nisuveski ventilaatori (N1) ekraani mõju mõõtepunktides kuivatita: sama arvutus ilma selle ekraanita
    fan = [s for s in src["today"] if s["id"] == "N1"]
    bare = [{k: v for k, v in s.items() if k not in ("screen", "screen_top")} for s in fan]
    z_mp = at_ground(mx, my) + 1.5
    open_fan = e["mill"] - noise.propagate(fan, mx, my, z_mp, field["today"], walls["today"])["mill"] + noise.propagate(bare, mx, my, z_mp, field["today"], walls["today"])["mill"]
    gain = 10 * np.log10(open_fan + e["elevator"]) - calm
    k = int(np.argmax(gain))
    consistency["fan_screen"] = {"id": m[k]["id"], "name": m[k]["name"], "with_db": round(float(calm[k]), 1), "without_db": round(float(gain[k] + calm[k]), 1)}
    log.info("müra arvutatud: %s", "; ".join(f"{c['map_id']} {c['grid_within_one_class']:.0%}" for c in check))
    return {"named": named, "maps": maps, "raster": raster, "check": check, "grids": grids, "consistency": consistency, "levels": levels, "report_max": report_max, "mine_max": mine_max, "measured": measured,
            "sources": rows, "added": m, "placed": src, "walls0": walls0, "walls1": walls1, "pooled": pooled, "lost": lost, "cfg": cfg, "maps_cfg": maps_cfg, "reference_count": len(reference),
            "hub": (hubs.centroid.x, hubs.centroid.y)}


# ---------------------------------------------------------------- 6. väljundid
def pack(array):
    return base64.b64encode(gzip.compress(np.ascontiguousarray(array).tobytes(), 9, mtime=0)).decode()


def write_table(con, name, rows, formats=("csv", "xlsx"), columns=None):
    """Tabel CSV-ks ja XLSX-ks. Tühja tabeli veerud tulevad columns-ist (nimi -> SQL tüüp)."""
    if rows:
        (OUT / f"{name}.json.tmp").write_text(json.dumps(rows))
        con.execute(f"CREATE OR REPLACE TABLE t AS SELECT * FROM read_json('{OUT}/{name}.json.tmp', format='array')")
        (OUT / f"{name}.json.tmp").unlink()
    else:
        con.execute(f"CREATE OR REPLACE TABLE t ({', '.join(f'{k} {v}' for k, v in columns.items())})")
    for fmt in formats:
        if fmt == "xlsx":
            con.execute("INSTALL excel; LOAD excel")
        con.execute(f"COPY (SELECT * FROM t) TO '{OUT}/{name}.{fmt}' (FORMAT {fmt}, HEADER true)")


def write_geo(con, name, rows):
    tmp = OUT / f"{name}.geojson.tmp"
    tmp.write_text(json.dumps([{**{k: v for k, v in r.items() if k != "geom"}, "wkt": r["geom"].wkt} for r in rows]))
    con.execute(f"""COPY (SELECT * EXCLUDE (wkt), ST_SetCRS(ST_GeomFromText(wkt), 'EPSG:3301') AS geometry
                    FROM read_json('{tmp}', format='array')) TO '{OUT}/{name}.parquet' (FORMAT parquet)""")
    tmp.unlink()


def flat(line, ox, oy):
    return [round(v * 10) for x, y, *_ in line for v in (x - ox, y - oy)]


def ground_layers(plan, zone, street, parcels, ox, oy):
    lines = lambda g: [list(p.coords) for p in getattr(g, "geoms", [g])]
    rings = lambda g: [flat(p.exterior.coords, ox, oy) for p in polygons(g)]
    roads = []
    for f in load("etak_roads_line.geojson")["features"]:
        p = f["properties"]
        for line in lines(shape(f["geometry"])):
            roads.append({"w": p.get("laius") or 3, "t": p["tyyp"], "n": p.get("nimetus"), "c": flat(line, ox, oy)})
    return {"roads": roads,
            "road_areas": [r for f in load("etak_roads_area.geojson")["features"] for r in rings(shape(f["geometry"]))],
            "rails": [flat(l, ox, oy) for f in load("etak_rail.geojson")["features"] for l in lines(shape(f["geometry"]))],
            "parcels": [r for _, g in parcels.values() for r in rings(g)],
            "plan": rings(plan), "zone": rings(zone), "street": rings(street)}


def file_hash(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def set_hash(paths):
    digest = hashlib.sha256()
    for rel in sorted({p.relative_to(ROOT).as_posix() for p in paths}):
        encoded = rel.encode()
        digest.update(len(encoded).to_bytes(8, "big") + encoded + (ROOT / rel).read_bytes())
    return "sha256:" + digest.hexdigest()


def inventory(paths):
    return [{"path": r, "sha256": file_hash(ROOT / r)} for r in sorted({p.relative_to(ROOT).as_posix() for p in paths})]


def finalize(report, started_at, completed_at):
    project = yaml.safe_load((ROOT / "project.yaml").read_text())
    impl = project["runtime"]["implementation"]
    inputs = {p for d in (SRC, OVR) for p in d.rglob("*") if p.is_file()} | {ROOT / "pipeline.py"}
    inputs |= {ROOT / d for d in impl.get("dependencies", [])}
    for token in shlex.split(impl["command"]) if isinstance(impl.get("command"), str) else impl.get("command") or []:
        if (ROOT / token).is_file():
            inputs.add(ROOT / token)
    outputs = []
    for o in project["outputs"].values():
        outputs.append(ROOT / o["path"])
        outputs += [(ROOT / o["path"]).with_suffix("." + f) for f in o.get("downloads") or []]
    report.update(started_at=started_at, completed_at=completed_at, inputs_hash=set_hash(inputs), outputs_hash=set_hash(outputs))
    record = RUNS / f"{report['run_id']}.json"
    record.write_text(json.dumps({
        "run_id": report["run_id"], "started_at": started_at, "completed_at": completed_at, "status": report["status"],
        "inputs_hash": report["inputs_hash"], "outputs_hash": report["outputs_hash"], "validation_report": "validation/latest-report.json",
        "environment": {"python": platform.python_version(), "duckdb": duckdb.__version__, "numpy": np.__version__, "rasterio": rasterio.__version__},
        "inputs": inventory(inputs), "outputs": inventory(outputs)}, indent=2))
    (VALIDATION / "latest-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    project["project"]["status"] = "validated" if report["status"] == "passed" else report["status"]
    project["runs"] = {"latest": {"id": report["run_id"], "started_at": started_at, "completed_at": completed_at, "status": report["status"],
                                  "inputs_hash": report["inputs_hash"], "outputs_hash": report["outputs_hash"],
                                  "record": {"path": record.relative_to(ROOT).as_posix()}, "validation_report": {"path": "validation/latest-report.json"}}}
    (ROOT / "project.yaml").write_text(yaml.safe_dump(project, sort_keys=False, allow_unicode=True, width=110))


# ---------------------------------------------------------------- põhivoog
def main():
    started = dt.datetime.now(dt.timezone.utc)
    project = yaml.safe_load((ROOT / "project.yaml").read_text())
    for d in (OUT, RUNS, VALIDATION, ROOT / "delivery"):
        d.mkdir(parents=True, exist_ok=True)
    con = connect_spatial(install=True)
    con.execute("SET geometry_always_xy = true")

    plan, parcels, etak, lod2 = load_inputs(project)
    hidden, planned, added, override_status = apply_overrides(project, plan, parcels, etak)
    structures, silos, volumes = added["existing_structures"], added["dp33_silos"], added["dp33_volumes"]
    gone = {i for v in volumes for i in v["replaces"]}
    zone_now, street = buildable_zone(project, plan, parcels, etak, hidden, silos)                 # vana ladu Väike kaar 33 krundil on alles
    zone, _ = buildable_zone(project, plan, parcels, etak, hidden | gone, silos + volumes)         # DP-18-017 ellu viidud
    cell = step(project, "height_fields")["parameters"]["cell_m"]
    ground, dsm_s, silo_mesh, dsm_a, owner_a, dsm_b, owner_b, later, mesh, fallback, unknown = height_fields(etak, lod2, hidden, cell, structures, silos, volumes)
    dsm_a1, owner_a1, dsm_b1, owner_b1 = later
    log.info("kõrgusväli valmis, ehitisi %d (ETAK-i kõrgusega %d, kõrguseta %d)", len(mesh), len(fallback), len(unknown))

    ox, oy = round(plan.centroid.x), round(plan.centroid.y)
    lon, lat = Transformer.from_crs(3301, 4326, always_xy=True).transform(ox, oy)
    convergence = Proj(CRS(3301)).get_factors(lon, lat).meridian_convergence

    pts = observation_points(project, plan, etak, hidden, ground, dsm_a)
    ids = sorted(int(i) for i in set(pts["owner"].tolist()))
    log.info("naabreid %d, vaatluspunkte %d", len(ids), len(pts["x"]))
    qa0 = solar.quantise(solar.horizon(pts, dsm_a, owner_a))                          # tänane olukord
    qb0 = np.minimum(qa0, solar.quantise(solar.horizon(pts, dsm_b, owner_b)))         # plaaniala vanad hooned lammutatud
    qs = solar.quantise(solar.horizon(pts, dsm_s, solar.Raster(np.zeros(dsm_s.z.shape, np.int32), dsm_s.west, dsm_s.north, cell)))
    qa1 = solar.quantise(solar.horizon(pts, dsm_a1, owner_a1))                        # DP-18-017 hooned ehitatud, vanad laod lammutatud
    qb1 = np.minimum(qa1, solar.quantise(solar.horizon(pts, dsm_b1, owner_b1)))
    backgrounds = {"today": (qa0, qb0), "silos": (np.maximum(qa0, qs), np.maximum(qb0, qs)), "dp33": (np.maximum(qa1, qs), np.maximum(qb1, qs))}
    qa, qb = backgrounds["dp33"]                                                      # avaldatud taust: kogu DP-18-017 ellu viidud
    log.info("horisondid valmis")

    ins = step(project, "evaluate_layout")["parameters"]
    fh, parapet = ins["floor_height_m"], ins["parapet_m"]
    boxes, g5 = [], Ground5(ground, ox, oy)
    for b in planned:
        # sama alus, mille vaade annab nihutatud hoonele: Engine.baseOf, ümardatud nagu vaates (+toFixed(2))
        base = js_round2(g5.base(b["cx"] - ox, b["cy"] - oy, b["length_m"], b["width_m"], b["rotation_deg"]))
        boxes.append({"id": b["id"], "cx": b["cx"], "cy": b["cy"], "length": b["length_m"], "width": b["width_m"], "rot": b["rotation_deg"],
                      "floors": b["floors"], "base": Z0 + base, "base_view": base})

    def after(lit, sun):
        """Valgustatud paarid, mida ükski kavandatav hoone ei varja (arvutatakse ainult valgustatud paaridele)."""
        r, k = np.nonzero(lit)
        hit = np.zeros(len(r), bool)
        for b in boxes:
            hit |= solar.box_blocks(pts["x"][r], pts["y"][r], pts["z"][r], sun[k, 2], sun[k, 1],
                                    (b["cx"], b["cy"], b["length"], b["width"], b["rot"], b["base"] + b["floors"] * fh + parapet))
        lit = lit.copy()
        lit[r[hit], k[hit]] = False
        return lit

    by_date, point_rows = [], None
    canonical_date = ins["canonical_date"]
    for date in ins["dates"]:
        sun = solar.sun_table(dt.date.fromisoformat(date), lat, lon, convergence)
        lit0, litb = solar.lit_existing(qa, sun, pts["normal"]), solar.lit_existing(qb, sun, pts["normal"])
        lit1 = after(litb, sun)
        tb, ta, code = solar.classify(lit0, lit1)
        today = solar.lit_existing(qa0, sun, pts["normal"])
        t0, _, dp_code = solar.classify(today, lit0)                 # kogu DP-18-017 mõju tänasele olukorrale
        _, ts, silo_code = solar.classify(today, solar.lit_existing(backgrounds["silos"][0], sun, pts["normal"]))      # ainult mahutid
        for fid in ids:
            m = pts["owner"] == fid
            by_date.append({"etak_id": fid, "date": date, "points": int(m.sum()), "before_mean_h": round(float(tb[m].mean()) / 60, 3),
                            "after_mean_h": round(float(ta[m].mean()) / 60, 3), "loss_mean_h": round(float((tb - ta)[m].mean()) / 60, 3),
                            "loss_max_h": round(float((tb - ta)[m].max()) / 60, 3), "points_over_limit": int((code[m] == 3).sum()),
                            "points_insufficient_reduced": int((code[m] == 2).sum()), "dp33_loss_mean_h": round(float((t0 - tb)[m].mean()) / 60, 3),
                            "dp33_silos_loss_mean_h": round(float((t0 - ts)[m].mean()) / 60, 3)})
        if date == canonical_date:
            keep = (sun, lit0, litb, tb, ta, code)                   # avaldatud päev; perioodi arvutus seda ei muuda
            both = solar.classify(today, lit1)[2]                    # DP-18-017 ja näidispaigutus koos, võrreldes tänasega
            n3 = lambda c, fid: int((c[pts["owner"] == fid] == 3).sum())
            silo = {fid: {"dp33_loss_max_h": round(float((t0 - tb)[pts["owner"] == fid].max()) / 60, 3), "dp33_points_over_limit": n3(dp_code, fid),
                          "dp33_silos_points_over_limit": n3(silo_code, fid), "both_points_over_limit": n3(both, fid)} for fid in ids}
            effect = []                                              # sama näidispaigutus kolmel taustal
            for name, (ga, gb) in backgrounds.items():
                la, lb = solar.lit_existing(ga, sun, pts["normal"]), solar.lit_existing(gb, sun, pts["normal"])
                xb, xa, xc = solar.classify(la, after(lb, sun))
                rows = [(fid, float((xb - xa)[pts["owner"] == fid].mean()) / 60, float((xb - xa)[pts["owner"] == fid].max()) / 60, n3(xc, fid)) for fid in ids]
                top = max(rows, key=lambda r: r[1])
                effect.append({"background": name, "neighbours_affected": sum(r[2] > 0.1 for r in rows), "neighbours_over_limit": sum(r[3] > 0 for r in rows), "points_over_limit": sum(r[3] for r in rows),
                               "largest_loss_address": etak[top[0]][0]["ads_lahiaadress"], "largest_loss_mean_h": round(top[1], 3)})
    sun, lit0, litb, tb, ta, canonical_code = keep
    log.info("paigutuse hinnang valmis")

    # Juhendi kogu periood (22. aprill kuni 22. august, arvestuse ühik on päev): näidispaigutus iga päeva kohta.
    p0, p1 = (dt.date.fromisoformat(d) for d in ins["guideline_period"])
    period_dates = [p0 + dt.timedelta(days=d) for d in range(0, (p1 - p0).days + 1, ins["period_step_days"])]
    period_rows, period_low, period_ref, literal = [], set(), {}, []
    for day in period_dates:
        s = solar.sun_table(day, lat, lon, convergence)
        l0, l1 = solar.lit_existing(qa, s, pts["normal"]), after(solar.lit_existing(qb, s, pts["normal"]), s)
        xb, xa, xc = solar.classify(l0, l1)
        literal += [(int(pts["owner"][p]), int(p)) for p in np.flatnonzero(solar.classify(l0, l1, solar.GUIDE_RUN, solar.GUIDE_TOTAL)[2] == 3)]   # läved täpselt 150 ja 180 min
        for p in np.flatnonzero(xc == 3):
            period_rows.append({"etak_id": int(pts["owner"][p]), "point_id": int(p), "floor": int(pts["level"][p]) + 1, "x": round(float(pts["x"][p]), 2),
                                "y": round(float(pts["y"][p]), 2), "date": day.isoformat(), "before_min": int(xb[p]), "after_min": int(xa[p]),
                                "before_longest_min": int(solar.longest_run(l0[p:p + 1])[0]) * solar.STEP_MIN, "after_longest_min": int(solar.longest_run(l1[p:p + 1])[0]) * solar.STEP_MIN})
        period_low |= set(np.flatnonzero(xc == 2).tolist())
        if day.isoformat() in ins["dates"]:
            period_ref[day.isoformat()] = Counter(int(o) for o in pts["owner"][xc == 3])
    period = {"from": period_dates[0].isoformat(), "to": period_dates[-1].isoformat(), "step_days": ins["period_step_days"], "days": len(period_dates),
              "points": len({r["point_id"] for r in period_rows}), "buildings": len({r["etak_id"] for r in period_rows}),
              "point_days": len(period_rows), "low_buildings": len({int(pts["owner"][p]) for p in period_low}),
              "literal": {"run_min": solar.GUIDE_RUN, "total_min": solar.GUIDE_TOTAL, "points": len({p for _, p in literal}), "buildings": len({o for o, _ in literal}), "point_days": len(literal),
                          "point_ids": sorted({p for _, p in literal})}}
    log.info("juhendi periood: %d päeva, üle piiri %d punkti %d hoonel (%d punkti-päeva; lävedega 150/180 min %d)", period["days"], period["points"], period["buildings"],
             period["point_days"], period["literal"]["point_days"])

    # Kontroll: arvestuspäevad perioodis ning iga üle piiri läinud punkti esimene ja viimane päev uuesti, kõigi punktide ja
    # ajasammude täismaatriksiga (ilma valgustatud paaride kiirenduseta); tulemus peab olema sama mis perioodi tabelis.
    def after_dense(lit, s):
        lit = lit.copy()
        for b in boxes:
            lit &= ~solar.box_blocks(pts["x"][:, None], pts["y"][:, None], pts["z"][:, None], s[None, :, 2], s[None, :, 1],
                                     (b["cx"], b["cy"], b["length"], b["width"], b["rot"], b["base"] + b["floors"] * fh + parapet))
        return lit

    def classify_dense(day):
        """Kõigi punktide hinnang antud päeval, arvutatud algusest peale täismaatriksiga."""
        s = solar.sun_table(dt.date.fromisoformat(day), lat, lon, convergence)
        return solar.classify(solar.lit_existing(qa, s, pts["normal"]), after_dense(solar.lit_existing(qb, s, pts["normal"]), s))[2]
    by_point = {}
    for r in period_rows:
        by_point.setdefault(r["point_id"], []).append(r["date"])
    check_dates = set(period_ref) | {d for v in by_point.values() for d in (min(v), max(v))}
    period_dense = {d: sorted(int(p) for p in np.flatnonzero(classify_dense(d) == 3)) for d in sorted(check_dates)}
    canonical_fresh = classify_dense(canonical_date)

    # Teoreetiline piir: kogu hoonestusala täis kõrgeimat lubatud mahtu (ükski paigutus ei saa olla halvem).
    wcfg = step(project, "worst_position_search")["parameters"]
    mask = rasterize(polygons(zone), out_shape=ground.z.shape, all_touched=True,
                     transform=rasterio.transform.from_origin(ground.west, ground.north, cell, cell)) > 0
    top8 = max(wcfg["floors"]) * fh + wcfg["parapet_m"]
    env = solar.Raster(np.where(mask, np.maximum(dsm_b1.z, ground.z + top8 + 0.5), dsm_b1.z), ground.west, ground.north, cell)
    env_owner = solar.Raster(np.where(mask, -1, owner_b1.z), ground.west, ground.north, cell)
    lit_env = solar.lit_existing(np.maximum(qb, solar.quantise(solar.horizon(pts, env, env_owner))), sun, pts["normal"]) & litb
    vzone = ViewZone([flat(p.exterior.coords, ox, oy) for p in polygons(zone)])          # sama, mis vaade saab (ground.zone)
    worst = worst_positions(project, vzone, g5, ox, oy, pts, ids, sun, lit0, litb, litb & ~lit_env, fh)
    env_loss = (lit0.sum(1) - lit_env.sum(1)) * solar.STEP_MIN / 60
    log.info("halvimad asukohad valmis")

    # --- analüütilised väljundid
    neighbours = []
    cur = {r["etak_id"]: r for r in by_date if r["date"] == canonical_date}
    w = {(r["etak_id"], r["floors"]): r for r in worst}
    for fid in ids:
        p, g = etak[fid]
        m = pts["owner"] == fid
        mine = [r for r in period_rows if r["etak_id"] == fid]
        neighbours.append({"etak_id": fid, "address": p["ads_lahiaadress"] or f"aadressita (ETAK {fid})", "etak_class": p["tyyp_tekst"], "height_m": p["korgus_m"],
                           "distance_m": round(g.distance(plan), 1), "levels": int(pts["level"][m].max()) + 1,
                           **{k: cur[fid][k] for k in ("points", "before_mean_h", "after_mean_h", "loss_mean_h", "loss_max_h", "points_over_limit", "points_insufficient_reduced", "dp33_loss_mean_h", "dp33_silos_loss_mean_h")}, **silo[fid],
                           "period_points_over_limit": len({r["point_id"] for r in mine}), "period_days_over_limit": len({r["date"] for r in mine}),
                           "period_first_date": min((r["date"] for r in mine), default=None), "period_last_date": max((r["date"] for r in mine), default=None),
                           "period_points_insufficient_reduced": sum(int(pts["owner"][q]) == fid for q in period_low),
                           "worst6_loss_mean_h": w[fid, 6]["loss_mean_h"], "worst6_loss_max_h": w[fid, 6]["loss_max_h"], "worst6_over_points": w[fid, 6]["over_points"],
                           "envelope_loss_mean_h": round(float(env_loss[m].mean()), 3), "envelope_loss_max_h": round(float(env_loss[m].max()), 3), "status": int(canonical_code[m].max()), "geom": g})
    write_geo(con, "neighbours", neighbours)
    write_geo(con, "planned_buildings", [{"id": b["id"], "floors": b["floors"], "length_m": b["length_m"], "width_m": b["width_m"], "rotation_deg": b["rotation_deg"],
                                          "height_m": b["floors"] * fh + parapet, "status": "hypothetical", "geom": b["geom"]} for b in planned])
    write_geo(con, "structures", [{"id": r["id"], "name": r["name"], "status": "planned_dp_18_017" if "plan" in r else "existing", "form": r["form"], "top_m": r["top_m"], "geom": r["geom"]} for r in structures + silos + volumes])
    write_geo(con, "buildable_zone", [{"id": i + 1, "area_m2": round(g.area, 1), "geom": g} for i, g in enumerate(polygons(zone))])
    write_geo(con, "streets", [{"etak_id": f["properties"]["etak_id"], "name": f["properties"].get("nimetus"), "class": f["properties"]["tyyp_tekst"], "width_m": f["properties"].get("laius"),
                                "geom": shape(f["geometry"])} for f in load("etak_roads_line.geojson")["features"]])
    names = {n["etak_id"]: n["address"] for n in neighbours}
    write_table(con, "neighbour_by_date", [{"etak_id": r["etak_id"], "address": names[r["etak_id"]], **{k: v for k, v in r.items() if k != "etak_id"}} for r in by_date])
    write_table(con, "worst_positions", [{"etak_id": r["etak_id"], "address": names[r["etak_id"]], **{k: v for k, v in r.items() if k != "etak_id"}} for r in worst])
    write_table(con, "period_over_limit", [{"etak_id": r["etak_id"], "address": names[r["etak_id"]], **{k: v for k, v in r.items() if k != "etak_id"}} for r in period_rows],
                columns={"etak_id": "BIGINT", "address": "VARCHAR", "point_id": "BIGINT", "floor": "BIGINT", "x": "DOUBLE", "y": "DOUBLE", "date": "DATE",
                         "before_min": "BIGINT", "after_min": "BIGINT", "before_longest_min": "BIGINT", "after_longest_min": "BIGINT"})

    write_table(con, "background_effect", effect)

    # --- müra
    sound = noise_analysis(project, plan, etak, hidden, gone, ground, dsm_a, dsm_b, dsm_s, dsm_a1, dsm_b1, added, volumes, pts, ids, boxes, fh, parapet)
    info = {m["id"]: m for m in sound["maps_cfg"]["maps"]}
    write_geo(con, "noise_maps", [{"map_id": k, "document": info[k]["document"], "figure": info[k]["figure"], "scenario": info[k]["scenario"], "extension": info[k]["extension"], "level_min_db": lv, "level_max_db": lv + 5,
                                   "area_m2": round(g.area), "geom": make_valid(g)} for k, m in sound["maps"].items() for lv, g in noise.zone_polygons(m["cells"]).items()])
    write_geo(con, "noise_sources", [{k: r[k] for k in ("id", "name", "group", "lwa_db", "height_from", "height_m", "height_to_m", "hours_total", "hours_night", "tonal_db", "note", "evidence", "geom")} for r in sound["sources"]])
    write_table(con, "noise_levels", sound["levels"])
    write_table(con, "noise_check", sound["check"])
    write_table(con, "noise_measurements", sound["measured"])

    # --- kontrollid
    checks = validate(project, con, plan, zone, planned, etak, ids, neighbours, by_date, worst, override_status, lat, lon, env_loss, tb, ta, structures, silos, volumes, dsm_a, dsm_a1, ground, zone_now, sound,
                      period, period_ref, vzone, period_rows, period_dense, pts["owner"], canonical_fresh)
    states = {c["status"] for c in checks}
    report = {"run_id": started.strftime("run-%Y%m%d-%H%M%S"), "status": "failed" if "failed" in states else "warning" if states - {"passed"} else "passed",
              "checks": checks, "overrides": [{"id": k, "status": v} for k, v in override_status.items()]}
    for c in checks:
        if c["status"] != "passed":
            log.warning("%s: %s", c["id"], c)

    completed_at = dt.datetime.now(dt.timezone.utc).isoformat()
    write_findings(ROOT, project, report=report, scope=f"{len(ids)} elu- või ühiskondlikku hoonet kuni {step(project, 'observation_points')['parameters']['max_distance_m']} m kaugusel planeeringualast",
                   findings=make_findings(neighbours, by_date, w, planned, canonical_date, fh, len(pts["x"]), effect, volumes, period, winter_max_elevation(ins["dates"], lat, lon)) + noise_findings(sound))

    # --- 3D vaade
    data = scene(project, plan, zone, zone_now, street, parcels, etak, hidden, gone, ground, dsm_a, dsm_b, dsm_s, dsm_a1, {**mesh, **silo_mesh}, structures, silos, volumes, pts, qa0, qb0, qs, qa1, qb1, ids, neighbours, by_date, worst, boxes,
                 ox, oy, lat, lon, convergence, fh, parapet, wcfg, canonical_date)
    data["period"], data["mill_offices"] = period, list(MILL_OFFICES)
    data["noise"] = noise_scene(project, sound, ox, oy)
    data["findings"] = read_findings(ROOT, project)
    html = (ROOT / "web/dashboard-template.html").read_text()
    target = targets(project)[0]
    for key, value in {"__TITLE__": project["project"]["title"], "__CREDITS_HTML__": estonian_credits(html_credits(credit_payload(project, completed_at=completed_at))),
                       "__VIEW_METADATA__": metadata_json(ROOT, project, target), "__THREE_JS__": (ROOT / "web/vendor/three-0.187.0.iife.min.js").read_text(), "__ENGINE_JS__": (ROOT / "web/engine.js").read_text(),
                       "__NOISE_JS__": (ROOT / "web/noise.js").read_text(),
                       "__APP_JS__": (ROOT / "web/app.js").read_text(),
                       "__APP_DATA_JSON__": json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")}.items():
        html = html.replace(key, value)
    (ROOT / "dashboard.html").write_text(html)
    write_evidence(ROOT, project)
    finalize(report, started.isoformat(), completed_at)
    log.info("valmis: %s, staatus %s", report["run_id"], report["status"])


def scene(project, plan, zone, zone_now, street, parcels, etak, hidden, gone, ground, dsm_a, dsm_b, dsm_s, dsm_a1, mesh, structures, silos, volumes, pts, qa, qb, qs, qa1, qb1, ids, neighbours, by_date, worst, boxes,
          ox, oy, lat, lon, convergence, fh, parapet, wcfg, canonical_date):
    z0 = Z0
    index = {f: i for i, f in enumerate(ids)}
    verts, ranges = [], []
    for fid in sorted(mesh):
        tris = [t for t in mesh[fid] if t[:, 2].max() - t[:, 2].min() > 0.05 or t[:, 2].min() > sample(ground, t[0, 0], t[0, 1]) + 1.0]   # põhjapinnad välja
        if not tris:
            continue
        kind = 4 if fid < -10 else 3 if fid < 0 else 5 if fid in gone else 2 if fid in hidden else 1 if fid in index else 0
        ranges.append([fid, kind, sum(len(v) for v in verts) * 3, len(tris) * 3, index.get(fid, -1)])
        verts.append(np.array(tris))
    v = np.concatenate(verts).reshape(-1, 3)
    v = np.round((v - [ox, oy, z0]) / 0.05).astype(np.int16)
    s = 10                                             # 5 m samm maastikule 0,5 m rastrist
    terrain = terrain5(ground, s)
    k = 4                                              # 2 m samm varjukaardile
    grid_a, grid_b = (np.round((d.z[k // 2::k, k // 2::k] - z0) * 10).astype(np.uint16) for d in (dsm_a, dsm_b))
    grid_s = np.round(np.maximum(dsm_s.z[k // 2::k, k // 2::k] - z0, 0) * 10).astype(np.uint16)
    grid_v = np.round((dsm_a1.z[k // 2::k, k // 2::k] - z0) * 10).astype(np.int32) - grid_a.astype(np.int32)      # DP-18-017 hoonete muutus
    gnd = np.round((ground.z[k // 2::k, k // 2::k] - z0) * 10).astype(np.uint16)
    top = next(t for t in structures if t["id"] == "E3")             # elevaatori silt katusehoone kohale
    elevator = [round(top["cx"] - ox, 2), round(top["cy"] - oy, 2), round(top["top_m"] - z0, 2)]
    cols = ["etak_id", "address", "etak_class", "height_m", "distance_m", "levels", "points", "status", "envelope_loss_mean_h", "envelope_loss_max_h", "dp33_loss_mean_h",
            "period_points_over_limit", "period_days_over_limit", "period_first_date", "period_last_date"]
    return {"origin": [ox, oy, z0], "lat": lat, "lon": lon, "convergence": convergence, "year": int(canonical_date[:4]),
            "extent": [ground.west - ox, ground.north - oy, ground.z.shape[1] * ground.cell, ground.z.shape[0] * ground.cell],
            "mesh": {"unit": 0.05, "count": len(v), "pos": pack(v), "ranges": ranges},
            "terrain": {"nx": terrain.shape[1], "ny": terrain.shape[0], "cell": s * ground.cell, "z": pack(terrain)},
            "dsm": {"nx": grid_a.shape[1], "ny": grid_a.shape[0], "cell": k * ground.cell, "a": pack(grid_a), "cut": pack(grid_a - grid_b), "silo": pack(grid_s), "vol": pack(grid_v.astype(np.int16)), "ground": pack(gnd)},
            "points": {"n": len(pts["x"]), "xyz": pack(np.column_stack([pts["x"] - ox, pts["y"] - oy, pts["z"] - z0]).astype(np.float32)),
                       "normal": pack(pts["normal"].astype(np.float32)), "owner": pack(np.array([index[o] for o in pts["owner"]], np.uint16)),
                       "level": pack(pts["level"].astype(np.uint8)), "ha": pack(qa), "hb": pack((qa - qb).astype(np.uint8)), "hs": pack(np.where(qs == 255, 0, qs).astype(np.uint8)),
                       "va": pack((qa1 - qa).astype(np.uint8)), "vb": pack((qa1 - qb1).astype(np.uint8))},
            "elevator": elevator,
            "silos": [{"id": m["id"], "cx": round(m["cx"] - ox, 2), "cy": round(m["cy"] - oy, 2), "radius": m["radius_m"], "top": round(m["top_m"] - z0, 2)} for m in silos],
            "volumes": [{"id": v["id"], "name": v["name"], "cx": round(v["geom"].centroid.x - ox, 2), "cy": round(v["geom"].centroid.y - oy, 2), "top": round(v["top_m"] - z0, 2), "h": v["max_height_m"]} for v in volumes],
            "horizon": {"az0": solar.AZ0, "n": solar.AZ_N}, "rules": {"step_min": solar.STEP_MIN, "run": solar.ENOUGH_RUN, "total": solar.ENOUGH_TOTAL, "min_elev": solar.MIN_ELEV, "min_facade": solar.MIN_FACADE},
            "ground": {**ground_layers(plan, zone, street, parcels, ox, oy), "zone_now": ground_layers(plan, zone_now, street, parcels, ox, oy)["zone"]},
            "neighbours": [{c: n[c] for c in cols} for n in neighbours], "by_date": by_date,
            "worst": [{**r, "x": r["x"] and round(r["x"] - ox, 2), "y": r["y"] and round(r["y"] - oy, 2), "over_x": r["over_x"] and round(r["over_x"] - ox, 2), "over_y": r["over_y"] and round(r["over_y"] - oy, 2)} for r in worst],
            "planned": [{**{k: v for k, v in b.items() if k != "base_view"}, "cx": b["cx"] - ox, "cy": b["cy"] - oy, "base": b["base_view"]} for b in boxes],
            "params": {"floor_height": fh, "parapet": parapet, "probe": [wcfg["probe_length_m"], wcfg["probe_width_m"]], "fire_gap": wcfg["fire_gap_m"],
                       "canonical_date": canonical_date, "dates": step(project, "evaluate_layout")["parameters"]["dates"], "worst_floors": wcfg["floors"]},
            "controls": project["presentation"]["controls"], "layer_groups": project["presentation"]["map"]["layer_groups"],
            "basemap": project["presentation"]["map"]["basemap"], "assumptions": project["interpretation"]["assumptions"], "warnings": project.get("warnings") or [],
            "zone_area": round(zone.area)}


def noise_scene(project, sound, ox, oy):
    """Mürakihi andmed vaatele: aruande kaardid, allikad, seinad ja 1 m kõrgusvõrk brauseri arvutusele."""
    west, north, nx, ny = sound["cfg"]["domain"]
    dm = {k: np.round((np.maximum(z, 0) - 50) * 10).astype(np.int32) for k, z in sound["pooled"].items()}
    silo = np.maximum(np.round((sound["pooled"]["s"] - 50) * 10), 0)
    def walls(rows):
        r = rows.copy()
        r[:, [0, 2]] -= ox
        r[:, [1, 3]] -= oy
        r[:, 4] -= 50
        return pack(r.astype(np.float64))
    def placed(rows):                  # täpsed väärtused, et brauser arvutaks samade allikatega
        return [{"id": s["id"], "group": s["group"], "x": s["x"] - ox, "y": s["y"] - oy, "z": s["z"] - 50, "lwa": s["lwa"],
                 **({"screen": [[a - ox, b - oy] for a, b in s["screen"]], "top": s["screen_top"] - 50} if s.get("screen") else {})} for s in rows]
    ex, sp = sound["cfg"]["check_extent"], sound["cfg"]["check_grid_m"]
    traffic_cfg = step(project, "read_noise_maps")["parameters"]["traffic"]
    traffic = noise.traffic_images(ROOT / project["sources"]["dp_18_017_ksh"]["pin"]["path"], traffic_cfg)
    names = {}                         # naabrid on tabelis eespool: kui kavandatava hoone tunnus on sama mis naabri ETAK-i tunnus, jääb naabri aadress
    for r in sound["levels"]:
        names.setdefault(r["object_id"], r["name"])
    spots = {}
    for mid, m in sound["maps"].items():
        spots[mid] = [[round((x - ox) * 10), round((y - oy) * 10), v] for x, y, v in m["facades"]]
    return {"domain": [west - ox, north - oy, nx, ny], "a": pack(dm["a"].astype(np.uint16)), "cut": pack((dm["a"] - dm["b"]).astype(np.uint16)), "vol": pack((dm["a1"] - dm["a"]).astype(np.int16)), "silo": pack(silo.astype(np.uint16)),
            "walls0": walls(sound["walls0"]), "walls1": walls(sound["walls1"]), "src0": placed(sound["placed"]["today"]), "src1": placed(sound["placed"]["dp33"]),
            "model": {"lambda": noise.LAMBDA, "alpha": noise.ALPHA, "c2": noise.C2, "rho": noise.RHO, "evening": noise.EVENING, "mitigation": sound["cfg"]["mitigation_db"], "height": sound["cfg"]["map_height_m"], "reach": sound["cfg"]["facade_reach_m"],
                      "hub": [sound["hub"][0] - ox, sound["hub"][1] - oy]},
            "sources": [{"id": r["id"], "name": r["name"], "group": r["group"], "lwa": r["lwa_db"], "note": r["note"]} for r in sound["sources"]],
            "extent": [ex[0] - ox, ex[1] - oy, ex[2] - ox, ex[3] - oy],
            "maps": [{"id": m["id"], "document": m["document"], "figure": m["figure"], "scenario": m["scenario"], "extension": m["extension"], "w": sound["raster"][m["id"]].shape[1], "h": sound["raster"][m["id"]].shape[0],
                      "z": pack(sound["raster"][m["id"]]), "spots": spots[m["id"]]} for m in sound["maps_cfg"]["maps"]],
            "check": {"cell": sp, "grids": {k: {"w": g.shape[1], "h": g.shape[0], "z": pack(g)} for k, g in sound["grids"].items()}, "rows": sound["check"], "criterion": NOISE_CRITERION},
            "traffic": [{"id": i["id"], "img": "data:image/webp;base64," + base64.b64encode(i["png"]).decode(), "extent": [round(i["extent"][0] - ox, 2), round(i["extent"][1] - oy, 2), round(i["extent"][2] - ox, 2), round(i["extent"][3] - oy, 2)]} for i in traffic],
            "levels": [[r["kind"], r["object_id"], r["floor"]] + [r[s] for s in SCENARIOS] for r in sound["levels"]], "scenarios": SCENARIOS, "limits": LIMITS, "names": names,
            "report_max": sound["report_max"], "today_max": sound["mine_max"],
            "measured": [{**r, "x": round(m["x"] - ox, 1), "y": round(m["y"] - oy, 1)} for r, m in zip(sound["measured"], sound["added"])]}


def estonian_credits(html):
    for en, ee in (("Generated with AI using the free ", "Loodud tehisintellekti abil, tasuta tööriistakomplekt "), (" toolkit.", "."), ("Analysis made:", "Arvutus tehtud:"),
                   ("Author:", "Autor:"), ("Delivery credits", "Tegijad")):
        assert en in html, en
        html = html.replace(en, ee)
    return html


def thousands(n):
    return f"{n:,}".replace(",", "\u00a0")


def et(value, digits=1):
    return f"{value:.{digits}f}".replace(".", ",")


# DP-18-017 ala A: veski büroohooned (kuni 12 m). Arvutus loeb need naabriteks, sest ETAK-is on need elu- või ühiskondlikud hooned.
MILL_OFFICES = ("Väike kaar 33", "Väike kaar 33/1")
FROM_MONTH = ("jaanuarist", "veebruarist", "märtsist", "aprillist", "maist", "juunist", "juulist", "augustist", "septembrist", "oktoobrist", "novembrist", "detsembrist")
TO_MONTH = ("jaanuarini", "veebruarini", "märtsini", "aprillini", "maini", "juunini", "juulini", "augustini", "septembrini", "oktoobrini", "novembrini", "detsembrini")


def span(first, last):
    """'2027-05-28', '2027-07-17' -> '28. maist 17. juulini'."""
    return f"{int(first[8:])}. {FROM_MONTH[int(first[5:7]) - 1]} {int(last[8:])}. {TO_MONTH[int(last[5:7]) - 1]}"


def winter_max_elevation(dates, lat, lon):
    """Talvise arvestuspäeva (21. detsember) suurim päikese kõrgus kraadides, minutise sammuga."""
    day = dt.date.fromisoformat(next(d for d in dates if d.endswith("12-21")))
    start = dt.datetime(day.year, day.month, day.day, tzinfo=solar.TZ)
    return max(solar.sun_position((start + dt.timedelta(minutes=m)).astimezone(dt.timezone.utc), lat, lon)[0] for m in range(24 * 60))


def make_findings(neighbours, by_date, w, planned, date, fh, n_points, effect, volumes, period, winter_el):
    top = sorted(neighbours, key=lambda n: -n["loss_mean_h"])
    worst = sorted(neighbours, key=lambda n: -n["worst6_loss_mean_h"])
    over = [n for n in neighbours if n["status"] == 3]
    low = sorted((n for n in neighbours if n["points_insufficient_reduced"]), key=lambda n: -n["points_insufficient_reduced"])
    touched = [n for n in neighbours if n["loss_max_h"] > 0.1]
    risk = {f: sorted((r for (_, fl), r in w.items() if fl == f and r["over_points"]), key=lambda r: -r["over_points"]) for f in (3, 4, 6, 8)}
    name = {n["etak_id"]: n["address"] for n in neighbours}
    winter = {r["etak_id"]: r for r in by_date if r["date"].endswith("12-21")}
    area = sum(b["length_m"] * b["width_m"] for b in planned)
    gfa = sum(b["length_m"] * b["width_m"] * b["floors"] for b in planned)
    dp = sorted((n for n in neighbours if n["dp33_loss_mean_h"] > 2 / 60), key=lambda n: -n["dp33_loss_mean_h"])
    gain = sorted((n for n in neighbours if n["dp33_loss_mean_h"] < -2 / 60), key=lambda n: n["dp33_loss_mean_h"])
    dp_over = sorted((n for n in neighbours if n["dp33_points_over_limit"]), key=lambda n: -n["dp33_points_over_limit"])
    silo_over = [n for n in neighbours if n["dp33_silos_points_over_limit"]]
    bg = {r["background"]: r for r in effect}
    side = lambda r: f"{r['neighbours_affected']} naabril (enim {r['largest_loss_address']} {et(r['largest_loss_mean_h'])} h, " + (f"üle juhendi piiri {r['neighbours_over_limit']} naabril)" if r["neighbours_over_limit"] else "üle juhendi piiri ei lähe keegi)")
    both = sorted((n for n in neighbours if n["both_points_over_limit"]), key=lambda n: -n["both_points_over_limit"])
    lst = lambda rows, key: "; ".join(f"{n['address']} {et(n[key])} h" for n in rows)
    period_over = sorted((n for n in neighbours if n["period_points_over_limit"]), key=lambda n: (-n["period_points_over_limit"], -n["period_days_over_limit"]))
    rule = "Piisav on 2,5 h katkematut või 3 h katkestustega päikest (täpsus 5 minutit). "
    rule += ("22. aprillil langeb vähemalt üks ilma plaanita piisava päikesega vaatluspunkt näidispaigutuse tõttu alla selle või kaotab üle poole: " + ", ".join(
        f"{n['address']} ({n['points_over_limit']}/{n['points']} punkti)" for n in sorted(over, key=lambda n: -n["points_over_limit"])) + ". " if over else
        "22. aprillil ei lange ükski vaatluspunkt, mis ilma plaanita saab piisavalt päikest, näidispaigutuse tõttu alla selle ega kaota üle poole. ")
    rule += (f"Juhendi kogu perioodil 22. aprillist 22. augustini, arvutatuna iga {period['step_days']}. päeva kohta ({period['days']} päeva), " if period["step_days"] > 1 else
             f"Juhendi kogu perioodil 22. aprillist 22. augustini, arvutatuna iga päeva kohta ({period['days']} päeva), ")
    rule += (f"juhtub see vähemalt ühel päeval {period['points']} punktiga {period['buildings']} hoonel: " + ", ".join(
        f"{n['address']} ({n['period_points_over_limit']}/{n['points']} punkti {n['period_days_over_limit']} päeval {span(n['period_first_date'], n['period_last_date'])}"
        + ("; DP-18-017 järgi on see veski büroohoone, juhend kehtib eluruumidele" if n["address"] in MILL_OFFICES else "") + ")" for n in period_over) + f", kokku {period['point_days']} punkti-päeva."
        if period_over else "ei juhtu see ühelgi päeval.")
    lit = period["literal"]
    rule += (f" Arvutuse läved on {solar.ENOUGH_RUN} ja {solar.ENOUGH_TOTAL} minutit, sest juhendi täpsus ±5 minutit on maha arvatud. Kui lugeda lävedeks täpselt {lit['run_min']} ja {lit['total_min']} minutit, "
             f"läheks perioodil üle piiri {lit['points']} punkti {lit['buildings']} hoonel, kokku {lit['point_days']} punkti-päeva.")
    if low:
        rule += (f" 22. aprillil väheneb samas {len(low)} hoonel päike veel punktides, kus seda on ka ilma plaanita alla piisava: "
                 + ", ".join(f"{n['address']} ({n['points_insufficient_reduced']}/{n['points']})" for n in low) + f"; perioodi jooksul juhtub see vähemalt ühel päeval {period['low_buildings']} hoonel."
                 " Kui seal on eluruum, siis juhend vähendamist ei luba.")
    elif period["low_buildings"]:
        rule += (f" Perioodi jooksul väheneb vähemalt ühel päeval {period['low_buildings']} hoonel päike veel punktides, kus seda on ka ilma plaanita alla piisava."
                 " Kui seal on eluruum, siis juhend vähendamist ei luba.")
    limit = "Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal."
    search = ("Otsing käib 8 m ja 15° sammuga ning täpsustub 1 m ja 2,5° sammuni. Kiiruse pärast loeb see ainult ajahetki, mida kogu hoonestusala täis ehitamine varjaks; "
              "leitud kohtade tulemus on arvutatud uuesti kõigi ajahetkedega. Otsing võib halvema lubatud koha vahele jätta, seega võib tegelik halvim mõju olla suurem.")
    one_day = "Halvimat kohta on otsitud ainult 22. aprilli päikese järgi; teistel päevadel võib halvim koht ja selle mõju olla teine."
    return [
        {"id": "naidispaigutuse-moju", "statement": f"22. aprillil vähendab näidispaigutus ({len(planned)} hoonet, ehitisealune {area:.0f} m², brutopind u {round(gfa, -2):.0f} m²) otsest päikest vähemalt ühes vaatluspunktis üle 5 minuti {len(touched)} naaberhoonel {len(neighbours)}-st. "
         f"Suurim fassaadide keskmine kaotus päevas: {lst(top[:5], 'loss_mean_h')}.", "evidence": ["neighbours", "neighbour_by_date"], "limitations": [limit]},
        {"id": "juhendi-piiri-uletused", "statement": rule, "evidence": ["neighbours", "period_over_limit"], "limitations": [limit]},
        {"id": "asukoht-voib-viia-ule-piiri", "statement": f"22. aprillil viiks üks 42 × 16 m suurune 6-korruseline hoone ({et(6 * fh + 0.5)} m) halvimas lubatud kohas, mille otsing leidis, üle juhendi piiri vähemalt ühe fassaadipunkti {len(risk[6])} naabril: "
         + ", ".join(f"{name[r['etak_id']]} ({r['over_points']}/{r['points']} punkti)" for r in risk[6]) + f". 3-korruselise hoonega oleks selliseid naabreid {len(risk[3])}, 4-korruselisega {len(risk[4])} ja 8-korruselisega {len(risk[8])}.",
         "evidence": ["worst_positions"], "limitations": ["Iga naabri halvim koht on eri kohas ja arvutatud ühe hoonega korraga.", search, one_day, limit]},
        {"id": "halvim-uksikhoone-asukoht", "statement": f"Kui 42 × 16 m suurune 6-korruseline hoone ({et(6 * fh + 0.5)} m) viia iga naabri jaoks halvimasse lubatud kohta, mille otsing 22. aprilli järgi leidis, on suurim fassaadide keskmine kaotus sel päeval: {lst(worst[:5], 'worst6_loss_mean_h')}.", "evidence": ["worst_positions", "neighbours"],
         "limitations": [search, one_day]},
        {"id": "vaike-kaar-33-moju", "statement": "Väike kaar 33 planeering (DP-18-017) on arvestatud juba ellu viiduna: neli 35 m viljamahutit, vanade ladude asemel kuni 14 m laohoone ning veski laiendus kuni 18, 20 ja 35 m. Selle vari on võrdluse mõlemal poolel. "
         + f"22. aprillil vähendab see ise fassaadide keskmist päikest üle 2 minuti {len(dp)} naabril, enim: {lst(dp[:6], 'dp33_loss_mean_h')}. "
         + (f"Vanade ladude lammutamine annab päikest üle 2 minuti juurde {len(gain)} naabrile: " + "; ".join(f"{n['address']} {et(-n['dp33_loss_mean_h'])} h" for n in gain[:4]) + ". " if gain else "")
         + (f"Samal päeval viib see üksi üle juhendi piiri punkte {len(dp_over)} naabril: " + ", ".join(f"{n['address']} ({n['dp33_points_over_limit']}/{n['points']})" for n in dp_over) + "." if dp_over else "Samal päeval see üksi ühtegi punkti üle juhendi piiri ei vii.")
         + (" Ainult mahutite tõttu läheks samal päeval üle piiri: " + ", ".join(f"{n['address']} ({n['dp33_silos_points_over_limit']}/{n['points']})" for n in silo_over) + "." if silo_over else " Ainult mahutid ei vii samal päeval üle piiri ühtegi punkti.")
         + (" Väike kaar 33 ja näidispaigutus koos viiksid samal päeval tänasega võrreldes üle piiri: " + ", ".join(f"{n['address']} ({n['both_points_over_limit']}/{n['points']})" for n in both) + "." if both else "")
         + f" {' ja '.join(MILL_OFFICES)} on veski enda büroohooned (DP-18-017 ala A).",
         "evidence": ["neighbours", "neighbour_by_date", "structures"],
         "limitations": [f"Hooned on suurimas lubatud kõrguses ja põhijoonise kogu hoonealuses mahus ({sum(v['geom'].area for v in volumes):.0f} m²), tegelikud hooned võivad tulla väiksemad. Elevaator jääb alles.", "Büroohooned on jäetud praegusel kujul; planeering lubab nende kohale kuni 12 m hoone. Transportööre mudelis ei ole.",
                         "Väike kaar 33 planeeringu üksi tekitatud piiriületusi on arvutatud ainult 22. aprilli kohta, mitte juhendi kogu perioodi kohta.", limit]},
        {"id": "taust-mojutab-tulemust", "statement": f"Sama näidispaigutuse mõju sõltub sellest, mis naaberkrundile juba ehitatud on. 22. aprillil vähendab see päikest üle 5 minuti tänases olukorras {side(bg['today'])}, koos uute mahutitega {side(bg['silos'])} ja kogu Väike kaar 33 planeeringuga {side(bg['dp33'])}. "
         "Väiksem arv ei tähenda rohkem päikest: osa päikesest võtab siis juba Väike kaar 33.", "evidence": ["background_effect"], "limitations": [limit]},
        {"id": "talvine-olukord", "statement": f"21. detsembril tõuseb päike Tartus kuni {et(winter_el)}° kõrgusele, mistõttu varjud ulatuvad kaugele: näidispaigutus vähendab otsest päikest üle 5 minuti {sum(r['loss_max_h'] > 0.1 for r in winter.values())} hoonel. Juhendi nõue kehtib ainult 22. aprillist 22. augustini.",
         "evidence": ["neighbour_by_date"]},
    ]


def noise_findings(sound):
    L, c, k = sound["levels"], sound["consistency"], {r["map_id"]: r for r in sound["check"]}
    top = lambda kind, s, pre="": sorted(({"name": n, "v": max(r[pre + s] for r in L if r["kind"] == kind and r["object_id"] == i), "floor": max((r for r in L if r["kind"] == kind and r["object_id"] == i), key=lambda r: r[pre + s])["floor"]}
                                          for i, n in {r["object_id"]: r["name"] for r in L if r["kind"] == kind}.items()), key=lambda r: -r["v"])
    db = lambda v: f"{v:.0f}"
    lst = lambda rows, floor=False: ", ".join(f"{r['name']} {db(r['v'])} dB" + (f" ({r['floor']}. korrus)" if floor else "") for r in rows)
    now, base = top("neighbour", "night_dryer", "today_"), top("neighbour", "night_base", "today_")
    planned, calm, day, cut = (top("planned", s) for s in ("night_dryer", "night_base", "day_dryer", "night_mitigated"))
    beyond = lambda rows, cat: [r for r in rows if r["v"] > LIMITS[cat]["night"]]
    slim = lambda rows, cat: "".join(f", neist {r['name']} ainult {et(r['v'] - LIMITS[cat]['night'])} dB võrra" for r in rows if r["v"] <= LIMITS[cat]["night"] + .5)
    over, over_n, over_b = beyond(planned, "III"), beyond(now, "II"), beyond(base, "II")
    ground_floor = {i: max(r["night_dryer"] for r in L if r["kind"] == "planned" and r["object_id"] == i and r["floor"] == 1) for i in {r["object_id"] for r in L if r["kind"] == "planned"}}
    rise = max((r["v"] - ground_floor[r["name"]], r["name"]) for r in planned)
    meas = {r["id"]: r for r in sound["measured"]}
    # aruande tekst ja aruande kaart eraldi: kaart näitab ületamist ainult seal, kus vähemalt 45 dB tsoon ulatub hooneni
    shown, absent = ({n: v for n, v in sound["named"].items() if (v["gap_m"] < 1) == flag} for flag in (True, False))
    listed = lambda items: " ja ".join(", ".join(items).rsplit(", ", 1))
    street = lambda names: "Lembitu tn " + listed(n.removeprefix("Lembitu tn ") for n in names)
    on_map = f"Aruande enda kaart (joonis 5) näitab ületamist {street(shown)} juures (fassaadil vastavalt kuni {listed(str(v['facade']) for v in shown.values())} dB). " if shown else ""
    on_map += "".join(f"{n} juures sama kaart ületamist ei näita: hoone on {v['band']}–{v['band'] + 4} dB klassis ja lähim vähemalt 45 dB tsoon jääb {et(v['gap_m'])} m kaugusele. "
                      f"Sõltumatu arvutus annab selle maja fassaadidel {' ja '.join(f'{et(x)} dB ({k}. korrus)' for k, x in enumerate(v['calc'], 1))}, "
                      + ("samuti alla piiri. " if max(v["calc"]) <= LIMITS["II"]["night"] else "seega üle piiri. ") for n, v in absent.items())
    ev = c["bucket_evening"]
    vary = lambda r, who: f"{who} kuni {et(r['change_db'])} dB ({r['name']}, {r['floor']}. korrus: {et(r['levels_db'][0])}–{et(r['levels_db'][2])} dB, avaldatud {et(r['levels_db'][1])} dB)"
    lo, mid, hi = ev["levels_over_day_limit"]
    evening = (f"Aruanne ei ütle, mitu kopp-elevaatori {noise.BUCKET_DAY_H} päevasest töötunnist jääb õhtusse (19–23, +5 dB). Arvutus jagab need ühtlaselt, õhtusse {et(ev['evening_hours'][1])} h. "
               f"Võimalik on 2–4 h: päevased tasemed muutuksid siis {vary(ev['neighbour'], 'naabritel')} ja {vary(ev['planned'], 'näidishoonetel')}. "
               + ("Päevase piirväärtuse ületamisi see ei lisa ega vähenda." if lo == mid == hi else f"Üle päevase piirväärtuse oleks siis {lo} kuni {hi} taset, avaldatud {mid}.") + " Öiseid tasemeid see ei mõjuta.")
    middle = "Aruanne annab pinna taseme 5 dB klassina. Keskmised vahed pinnal, ka raudtee pool, on arvutatud klassi keskpaiga (alampiir + 2,5 dB) suhtes."
    method = "Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval fassaadil rohkem."
    return [
        {"id": "mura-aruandes", "statement": "Väike kaar 33 mürahinnangu järgi on elamute piirväärtus (II kategooria, päeval 60 ja öösel 45 dB) täidetud, kui viljakuivati ei tööta. Kuivati töötab 1–3 kuud aastas. "
         f"Aruande tekst ütleb, et siis on öine piirväärtus ületatud {street(sound['named'])} juures, elamualal kuni 10 dB. " + on_map
         + "Aruanne soovitab lisada kandilise mürasummuti ja ehitada kopp-elevaator kinni, siis jääks Lembitu tn majade juures öösel 40–44 dB ja piir oleks täidetud. KSH nõuab pärast planeeringu elluviimist müra mõõtmist lähimate elamute juures ajal, kui kuivati töötab.", "evidence": ["noise_maps", "noise_sources", "noise_levels"],
         "limitations": ["Kaardid on 2 m kõrgusel maapinnast. DP-25-003 hooneid ja kõrgemaid korruseid aruanne ei hinda."]},
        {"id": "mura-kontroll", "statement": "Sõltumatu kontroll samade allikatega (ISO 9613-2) kordab aruande kaarte üldjoontes: " + "; ".join(f"joonis {r['figure']}: {r['grid_within_one_class'] * 100:.0f}% võrreldud pinnast samas või naaberklassis ({thousands(r['grid_cells'])} lahtrit {thousands(r['grid_comparable_cells'])}-st, mujal aruanne klassi ei anna), keskmine vahe {et(r['grid_mean_difference_db'])} dB" for r in sound["check"])
         + f". Enne võrdlust seatud tingimus: vähemalt {NOISE_CRITERION['grid_within_one_class'] * 100:.0f}% pinnast samas või naaberklassis, keskmine vahe pinnal ja fassaadidel kuni {NOISE_CRITERION['grid_mean_difference_db']} dB "
         f"ja fassaadide keskmine absoluutne vahe kuni {NOISE_CRITERION['facade_mean_abs_difference_db']} dB; " + (", ".join(f"joonis {r['figure']}" for r in sound["check"] if not r["criterion_met"]) + " seda ei täida" if any(not r["criterion_met"] for r in sound["check"]) else "kõik joonised täidavad selle")
         + f". Erandiks on raudtee pool, kus asub ka DP-25-003 ala: seal on arvutus kuivatiga {et(k['J5']['rail_side_difference_db'])} dB valjem ja ilma kuivatita {et(-k['J7']['rail_side_difference_db'])} dB vaiksem kui aruande öökaart. Järeldus, et Lembitu tn ületamise põhjustab kuivati, peab paika. Mõõtmised on sellega kooskõlas: Lembitu tn 10 ees oli 2020. aasta augustis {meas['MP1']['laeq_2020_08_27']} dB ja 2023. aasta juulis {meas['MP1']['laeq_2023_07_26']} dB, arvutus annab kuivatiga {db(meas['MP1']['calc_with_dryer'])} ja kuivatita {db(meas['MP1']['calc_without_dryer'])} dB.",
         "evidence": ["noise_check", "noise_measurements"], "limitations": [method, middle, "Joonis 7 ei täida enne võrdlust seatud tingimust (vähemalt 85% pinnast samas või naaberklassis). Heli, mis läheb takistustest külgedelt mööda, arvutus ei arvesta. Raudteepoolse vahe põhjus jäi lahtiseks, sest aruanne ei avalda mudelis kasutatud hoonete kõrgusi.", "Mõõtmistes on sees ka liiklus. KSH ei ütle, kas kuivati 26.07.2023 töötas, seega ei tõenda see mõõtmine olukorda kuivatiga."]},
        {"id": "mura-aruande-ebakolad", "statement": "Aruandes on viis kohta, mida tasub küsida. "
         f"(1) Leevendusmeetmetega öökaart (täienduse joonis 2) on Väike kaare pool {et(c['mitigated_night_minus_night_west'])} dB valjem kui kuivatiga öökaart (joonis 5), kuigi meetmed peaksid müra vähendama. "
         f"Oletus: leevendusmeetmetega kaardil töötab elevaatori summuti ka öösel, kuigi tabeli järgi töötab see ainult päeval. Arvutus samadel tingimustel on oletusega kooskõlas: seal on öösel kuivatiga {et(c['night_west_dryer'])} dB "
         f"ja leevendusmeetmetega {et(c['night_west_mitigated'])} dB, kuid kui lisada elevaatori summuti koos tabeli {c['elevator_tonal_db']} dB tonaalsusparandusega, {et(c['night_west_mitigated_with_elevator'])} dB, "
         f"ehk {et(c['night_west_mitigated_with_elevator'] - c['night_west_dryer'])} dB rohkem kui kuivatiga. "
         f"(2) Nisuveski ventilaator on tabelis 3 m katusest, aga ekraani ülaserv on 2,3 m, seega on ekraan ventilaatorist madalam ja varjab ainult allapoole suunduvat heli. "
         f"Arvutuse järgi oleks ilma selle ekraanita {c['fan_screen']['name']} kuivatita tase {et(c['fan_screen']['without_db'])} dB, ekraaniga {et(c['fan_screen']['with_db'])} dB. "
         f"(3) Laienduse kaartidel on neli mahutit ja osa laiendusest, kuid mitte kuni 35 m kõrgust veskimahtu. See maht katab katuse, kus praegu on {len(c['under_volume'])} müraallikat, nii et väide „allikate kõrgust ja asukohta ei muudeta” ei pea paika, kui maht välja ehitatakse. "
         f"(4) Kaartidel seisab Lembitu tn 1b krundil {c['lost_on_plan_m2']} m² ladusid, mis varjavad müra, aga 2026. aasta ETAK-is neid enam ei ole. "
         "(5) Uute mahutite transportööride müra ei ole arvutatud, sest asukohad ei olnud teada.", "evidence": ["noise_maps", "noise_check", "noise_sources"],
         "limitations": ["Punkt 1 on oletus, mis tuleneb kaartide võrdlusest, mitte aruande tekstist; arvutuse kooskõla ei tõenda seda. Kinnitust saab anda ainult mürahinnangu koostaja."]},
        {"id": "mura-planeeringualal", "statement": f"DP-25-003 näidishoonetest saab öösel, kui kuivati töötab, kõige rohkem müra {lst(planned[:4], True)}. "
         + (f"Arvutuse järgi ületab III kategooria öise piirväärtuse 50 dB {len(over)} hoonet {len(planned)}-st{slim(over, 'III')}. Kindel see ei ole: ületamine on kuni {db(planned[0]['v'] - 50)} dB, aga samas suunas on arvutus aruande kaardist keskmiselt {et(k['J5']['rail_side_difference_db'])} dB valjem." if over else "III kategooria öist piirväärtust 50 dB ei ületa ükski hoone.")
         + f" Kui kuivati ei tööta, on valjeim {lst(calm[:1])}, leevendusmeetmetega {lst(cut[:1])}. Päeval on valjeim {lst(day[:1])} (piirväärtus 65 dB). "
         + f"Kõrgemal on müra suurem: {rise[1]} valjeim korrus saab {db(rise[0])} dB rohkem kui esimene, seega 2 m kõrgusel tehtud kaart alahindab kortereid.", "evidence": ["noise_levels"],
         "limitations": [method, evening, "Arvestatud on ainult Tartu Milli seadmeid. Raudtee- ja liiklusmüra on KSH joonisel 18 raudteepoolsel alal öösel 55–59 dB ja rööbaste lähedal rohkem, seega võib kogumüra määrata raudtee.", "Eeldatud on, et 35 m veskimahu ehitamisel tõstetakse katuseseadmed uuele katusele sama helivõimsusega."]},
        {"id": "mura-naabritel", "statement": f"Tänases olukorras ületab öine müra kuivati töötades 45 dB arvutuse järgi {len(over_n)} elu- või ühiskondlikul hoonel{slim(over_n, 'II')}. Valjeimad: {lst(now[:6])}. "
         + (f"Kuivatita ületaks seda {len(over_b)}: {lst(over_b[:4])}." if over_b else f"Kuivatita ei ületa seda ükski, kuid {base[0]['name']} jääb piiri juurde ({et(base[0]['v'])} dB)."), "evidence": ["noise_levels"],
         "limitations": [method, "Aruanne näitab samu hooneid 2 m kõrgusel, siin on arvestatud kõigi korrustega."]},
    ]


def status_mismatches(neighbours, owner, fresh):
    """Naabrid, kelle avaldatud seis või punktide arv erineb avaldatud päeva (22. aprilli) uuest hinnangust: {etak_id: (avaldatud, uus)}."""
    out = {}
    for n in neighbours:
        c = fresh[owner == n["etak_id"]]
        published, again = (n["status"], n["points_over_limit"], n["points_insufficient_reduced"]), (int(c.max()), int((c == 3).sum()), int((c == 2).sum()))
        if published != again:
            out[n["etak_id"]] = (published, again)
    return out


def labels_read(m):
    """Kas mürakaardil on igal fassaaditäpil oma silt ja igal kaardi raami jääval sildil oma täpp."""
    return m["marks"] == len(m["facades"]) == m["labels_used"] == m["labels"]


def undisclosed(a13, evening, rail):
    """Laused, mis peavad arvutuse järgi eelduses A13 olema, aga puuduvad: õhtune osa, selle mõlemad piirid ja keskmiste vahede arvutamine klassi keskpaigast."""
    low, share, high = evening["evening_hours"]
    signed = lambda v: et(v).replace("-", "\u2212")
    need = [f"õhtusse {et(share)} h.",
            f"Kui õhtusse jääks {low:g} h, oleks päevane tase kuni {et(-evening['bound_db'][0])} dB vaiksem, ja kui {high:g} h, kuni {et(evening['bound_db'][1])} dB valjem",
            f"keskmised vahed kaardiga, ka raudtee poole {signed(rail['J5'])} ja {signed(rail['J7'])} dB, on arvutatud klassi keskpaiga (alampiir + 2,5 dB) suhtes"]
    text = " ".join(a13.split())
    return [t for t in need if t not in text]


def undeclared(declared, reported):
    """Kontrollid, mis on project.yaml-is ja aruandes erineva arvu kordi: {nimi: (nimetatud, tehtud)}."""
    want, got = Counter([*declared["required"], *(c["name"] for c in declared["domain_checks"])]), Counter(reported)
    return {k: (want[k], got[k]) for k in sorted(want | got) if want[k] != 1 or got[k] != 1}


def validate(project, con, plan, zone, planned, etak, ids, neighbours, by_date, worst, override_status, lat, lon, env_loss, tb, ta, structures, silos, volumes, dsm_a, dsm_a1, ground, zone_now, sound,
             period, period_ref, vzone, period_rows, period_dense, owner, canonical_fresh):
    checks = []
    add = lambda cid, ok, **detail: checks.append({"id": cid, "status": "passed" if ok else "failed", **detail})
    files = ["neighbours", "planned_buildings", "buildable_zone", "streets", "structures", "noise_maps", "noise_sources"]
    stats = {f: con.execute(f"SELECT count(*), count(*) FILTER (WHERE NOT ST_IsValid(geometry)), min(ST_XMin(geometry)), max(ST_YMax(geometry)) FROM '{OUT}/{f}.parquet'").fetchone() for f in files}
    add("geometry_valid", all(s[1] == 0 for s in stats.values()), detail=str(stats))
    add("crs_known", all(650000 < s[2] < 665000 and 6465000 < s[3] < 6480000 for s in stats.values()), detail="EPSG:3301, koordinaadid Tartu piirkonnas")
    add("row_count_gt_zero", all(s[0] > 0 for s in stats.values()) and len(by_date) == len(ids) * 6, detail=f"naabreid {len(ids)}")
    add("no_duplicate_etak_id", len(set(ids)) == len(ids) == stats["neighbours"][0])
    add("no_null_etak_id", all(ids))
    add("source_semantics_verified", all(etak[i][0]["tyyp"] == 10 and etak[i][0]["tyyp_tekst"] == "Elu- või ühiskondlik hoone" for i in ids), detail="ETAK tyyp 10 = Elu- või ühiskondlik hoone")
    counts = {}
    for name in ("cadastre.geojson", "etak_buildings.geojson", "etak_roads_line.geojson", "etak_roads_area.geojson", "etak_rail.geojson", "etak_structures.geojson"):
        d = load(name)
        counts[name] = (d["numberMatched"], len(d["features"]))
    add("source_result_complete", all(a == b for a, b in counts.values()), detail=str(counts))
    pins = [s["pin"] for s in project["sources"].values() if "pin" in s]
    add("source_pins_match", all(file_hash(ROOT / p["path"]) == p["sha256"] for p in pins), detail=f"{len(pins)} allikafaili, {len(project['sources']) - len(pins)} viidet ilma failita")
    add("overrides_applied", all(v == "applied" for v in override_status.values()), detail=str(override_status))
    symbols, ok = set(project["sources"]), True
    for s in project["processing"]["steps"]:
        ok &= all(n in symbols for n in s["inputs"])
        symbols |= set(s["output"] if isinstance(s["output"], list) else [s["output"]])
    add("manifest_graph_resolves", ok)
    c = project["presentation"]["controls"]
    variants = {v["id"]: v for v in c["variants"]}
    ev, wp = step(project, "evaluate_layout")["parameters"], step(project, "worst_position_search")["parameters"]
    add("view_controls_match_pipeline", variants["reference_date"]["options"] == ev["dates"] and variants["reference_date"]["canonical"] == ev["canonical_date"]
        and variants["worst_floors"]["options"] == wp["floors"] and variants["worst_floors"]["canonical"] == 6)
    # sõltumatu päikese asendi kontroll (astral)
    err = 0.0
    for stamp in ("2027-04-22T04:30", "2027-04-22T10:00", "2027-06-21T18:00", "2027-09-23T06:00", "2027-12-21T10:00"):
        t = dt.datetime.fromisoformat(stamp + ":00+00:00")
        el, az = solar.sun_position(t, lat, lon)
        o = Observer(lat, lon, 0)
        err = max(err, abs(el - astral_elevation(o, t, False)), abs(az - astral_azimuth(o, t)))
    add("sun_position_matches_astral", err < 0.05, max_error_deg=round(err, 4))
    gaps = min(a["geom"].distance(b["geom"]) for i, a in enumerate(planned) for b in planned[i + 1:])
    add("planned_inside_zone", all(zone.buffer(0.1).contains(b["geom"]) for b in planned) and gaps >= wp["fire_gap_m"], min_gap_m=round(gaps, 1))
    share = sum(b["geom"].area for b in planned if b["floors"] > 6) / sum(b["geom"].area for b in planned)
    add("floors_within_order", all(3 <= b["floors"] <= 8 for b in planned) and share <= 0.10, share_over_6_floors=round(share, 3))
    # elevaatori ja mahutite mudel 2024. aasta laserpunktide vastu (servalahtrid jäetakse välja; mahuteid ületab u 1,5 m laiune transportöörisild, mida mudelis ei ole)
    with rasterio.open(SRC / "laser_2024_mill.tif") as ds:
        laser, tr = ds.read(1), ds.transform
    r0, c0 = round((dsm_a.north - tr.f) / dsm_a.cell), round((tr.c - dsm_a.west) / dsm_a.cell)
    model = dsm_a.z[r0:r0 + laser.shape[0], c0:c0 + laser.shape[1]]
    fit = {}
    for label, ids_ in (("elevaator", ("E1",)), ("mahutid", ("T1", "T2", "T3", "T4"))):
        inner = rasterize([s["geom"].buffer(-0.7) for s in structures if s["id"] in ids_], out_shape=laser.shape, transform=tr) > 0
        d = (model - laser)[inner & (laser > 0)]
        above = d < -0.5                                 # laser mudelist kõrgemal: sild ja katuseseadmed
        fit[label] = {"cells": len(d), "median_abs_m": round(float(np.median(np.abs(d))), 2), "share_bridge": round(float(above.mean()), 3),
                      "share_within_0_3_m": round(float((np.abs(d[~above]) <= 0.3).mean()), 3)}
    add("structures_match_laser", all(v["cells"] > 300 and v["median_abs_m"] <= 0.15 and v["share_within_0_3_m"] >= 0.9 and v["share_bridge"] <= 0.25 for v in fit.values()), detail=str(fit))
    cells = {v["id"]: rasterize([v["geom"].buffer(-0.5)], out_shape=dsm_a.z.shape, transform=rasterio.transform.from_origin(dsm_a.west, dsm_a.north, dsm_a.cell, dsm_a.cell)) > 0 for v in volumes}
    old = rasterize([etak[i][1].buffer(-0.5).difference(unary_union([v["geom"].buffer(1) for v in volumes])) for v in volumes for i in v["replaces"]], out_shape=dsm_a.z.shape,
                    transform=rasterio.transform.from_origin(dsm_a.west, dsm_a.north, dsm_a.cell, dsm_a.cell)) > 0
    area = sum(v["geom"].area for v in volumes)
    add("dp33_volumes_applied", len(volumes) == 6 and all((dsm_a1.z[cells[v["id"]]] >= v["top_m"] - 0.02).all() for v in volumes) and float((dsm_a1.z - ground.z)[old].max()) < 0.01 and float((dsm_a.z - ground.z)[old].mean()) > 3
        and all(abs(v["top_m"] - 63.0 - v["max_height_m"]) < 0.01 for v in volumes) and area <= 11000, area_m2=round(area), permitted_m2=11000)
    add("zone_matches_background", zone.buffer(0.01).contains(zone_now) and all(v["geom"].distance(zone) >= wp["fire_gap_m"] - 0.05 for v in volumes), area_built_m2=round(zone.area), area_today_m2=round(zone_now.area))
    ties = [s["geom"].centroid.distance(zone) - s["radius_m"] for s in silos]
    add("silos_clear_of_zone", len(silos) == 4 and min(ties) >= wp["fire_gap_m"] - 0.15, min_gap_m=round(min(ties), 2))
    n = {r["etak_id"]: r for r in neighbours}
    add("worst_within_envelope", all(r["loss_max_h"] <= n[r["etak_id"]]["envelope_loss_max_h"] + 0.17 for r in worst), tolerance_h=0.17)
    series = {}
    for r in worst:
        series.setdefault(r["etak_id"], []).append(r["loss_mean_h"])
    add("worst_monotonic_in_floors", all(a <= b + 1e-9 for s in series.values() for a, b in zip(s, s[1:])))
    add("over_points_consistent", all(r["points_over_limit"] <= r["over_points"] <= r["points"] for r in worst))
    # avaldatud kohad peavad vaates olema samad ja lubatud: täismeetrid, 2,5° kordsed pöörded, vaate hoonestusala test
    ox, oy = round(plan.centroid.x), round(plan.centroid.y)
    spots = [(r[a], r[b], r[c]) for r in worst for a, b, c in (("x", "y", "rotation_deg"), ("over_x", "over_y", "over_rotation_deg")) if r[a] is not None]
    add("worst_inside_view_zone", all(x == round(x) and y == round(y) and rot % 2.5 == 0 and vzone.contains(x - ox, y - oy, wp["probe_length_m"], wp["probe_width_m"], rot) for x, y, rot in spots),
        positions=len(spots))
    # juhendi kogu periood: iga päev 22. aprillist 22. augustini (mõlemad kaasa arvatud); arvestuspäevadel sama tulemus mis tabelis
    # neighbour_by_date; arvestuspäevad ning iga punkti esimene ja viimane üle piiri päev uuesti täismaatriksiga sama tulemusega
    year = ev["canonical_date"][:4]
    days = (dt.date.fromisoformat(f"{year}-08-22") - dt.date.fromisoformat(f"{year}-04-22")).days + 1
    inside = {d for d in ev["dates"] if f"{year}-04-22" <= d <= f"{year}-08-22"}
    same = set(period_ref) == inside and all(period_ref[d] == Counter({r["etak_id"]: r["points_over_limit"] for r in by_date if r["date"] == d and r["points_over_limit"]}) for d in inside)
    rows_by_date = {}
    for r in period_rows:
        rows_by_date.setdefault(r["date"], []).append(r["point_id"])
    dense = all(period_dense[d] == sorted(rows_by_date.get(d, [])) for d in period_dense) and (not period_rows or any(rows_by_date.get(d) for d in period_dense))
    add("guideline_period_covered", period["step_days"] == 1 and period["from"] == f"{year}-04-22" and period["to"] == f"{year}-08-22" and period["days"] == days and same and dense,
        days=period["days"], step_days=period["step_days"], reference_dates=sorted(inside), recomputed_dates=sorted(period_dense),
        recomputed_with_points=sorted(d for d in period_dense if period_dense[d]))
    wrong = status_mismatches(neighbours, owner, canonical_fresh)
    add("canonical_status_matches_recomputation", not wrong, date=ev["canonical_date"], neighbours=len(neighbours), points_over_limit=int((canonical_fresh == 3).sum()), detail=f"erinevusi {len(wrong)}" + (f": {wrong}" if wrong else ""))
    add("noise_maps_georeferenced", len(sound["maps"]) == 8 and all(m["rms"] < 0.5 and m["matched"] >= 60 for m in sound["maps"].values()), detail=str({k: (m["matched"], round(m["rms"], 2)) for k, m in sound["maps"].items()}),
        largest_residual_m=round(max(m["max_error"] for m in sound["maps"].values()), 2))
    add("noise_facade_labels_read", all(labels_read(m) for m in sound["maps"].values()), detail="täppe, silte, kasutatud silte: " + str({k: (m["marks"], m["labels"], m["labels_used"]) for k, m in sound["maps"].items()}))
    evening = sound["consistency"]["bucket_evening"]
    a13 = next(a["statement"] for a in project["interpretation"]["assumptions"] if a["id"] == "A13")
    missing = undisclosed(a13, evening, {r["map_id"]: r["rail_side_difference_db"] for r in sound["check"]})
    add("bucket_evening_share_disclosed", not missing, **evening, detail=f"eelduses A13 puudub: {missing}" if missing else "eeldus A13 vastab arvutusele")
    marks = np.array(sound["maps"]["J4"]["crosses"])
    off = max(float(np.hypot(*(marks - [r["x"], r["y"]]).T).min()) for r in sound["sources"])
    add("noise_sources_match_map", off < 1.0, max_offset_m=round(off, 2))
    # Lävendid pandi paika enne lõppvõrdlust ja neid ei ole tulemuse järgi muudetud; lahknevus aruandega on hoiatus, jäme viga peatab.
    good = {r["map_id"]: meets_criterion(r) for r in sound["check"]}
    broken = any(r["grid_within_one_class"] < NOISE_BROKEN["grid_within_one_class"] or abs(r["grid_mean_difference_db"]) > NOISE_BROKEN["grid_mean_difference_db"] for r in sound["check"])
    checks.append({"id": "noise_model_matches_report", "status": "failed" if broken else "passed" if all(good.values()) else "warning",
                   "detail": "täitmata: " + (", ".join(k for k, v in good.items() if not v) or "-") + "; " + str({r["map_id"]: (r["grid_within_one_class"], r["grid_mean_difference_db"], r["facade_mean_abs_difference_db"], r["rail_side_difference_db"]) for r in sound["check"]})})
    add("noise_levels_consistent", all(0 < r[s] < 85 for r in sound["levels"] for s in SCENARIOS) and all(r["night_dryer"] >= r["night_mitigated"] >= r["night_base"] and r["day_dryer"] >= r["night_dryer"] for r in sound["levels"]), rows=len(sound["levels"]))
    add("hours_in_range", all(0 <= r["after_mean_h"] <= 17 and 0 <= r["before_mean_h"] <= 17 for r in by_date))
    problems = undeclared(project["validation"], [c["id"] for c in checks] + ["manifest_report_parity"])
    add("manifest_report_parity", not problems, detail=str(problems) if problems else f"project.yaml nimetab {len(checks) + 1} kontrolli ja kõik on tehtud üks kord")
    return checks


if __name__ == "__main__":
    main()
