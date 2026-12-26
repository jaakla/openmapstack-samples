#!/usr/bin/env python3
"""
Local / Tailscale server for the Estonia Satellite Embeddings OpenMapStack Dashboard.

Endpoints:
  - GET /                -> ./dashboard.html (canonical OpenMapStack view)
  - GET /web/*           -> frontend JS & CSS
  - GET /data/derived/*  -> multi-year embedding cubes (2018/2021/2025), PCA RGB, GeoJSON, CSV/XLSX
  - GET /findings.md, /project.yaml, /validation/latest-report.json
  - GET /api/hires?west=&south=&east=&north=&size=384&year=2025
      Streams higher-resolution (down to native 10 m when zoomed in) 64-D embeddings
      directly from public Google Cloud Storage AlphaEarth COGs.
  - GET /api/describe?lon=&lat=
      Queries live OpenStreetMap (Overpass API, including OSM-imported CORINE CLC tags)
      around (lon, lat) to enrich the embedding vector verbal description.
"""

from __future__ import annotations

import argparse
import json
import math
import mimetypes
import os
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parent
DERIVED_DIR = ROOT / "data" / "derived"

TO_3857 = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
TO_4326 = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)

ALLOWED_PREFIXES = ("web/", "data/derived/", "validation/", "delivery/")
ALLOWED_EXACT = {"dashboard.html", "findings.md", "project.yaml", "README.md"}

# Common CORINE Land Cover (CLC) 3-digit codes imported into OpenStreetMap in Estonia
CLC_LABELS = {
    "111": "Continuous urban fabric",
    "112": "Discontinuous urban fabric",
    "121": "Industrial or commercial units",
    "122": "Road and rail networks",
    "123": "Port areas",
    "124": "Airports",
    "131": "Mineral extraction sites",
    "132": "Dump sites",
    "133": "Construction sites",
    "141": "Green urban areas",
    "142": "Sport and leisure facilities",
    "211": "Non-irrigated arable land",
    "231": "Pastures",
    "242": "Complex cultivation patterns",
    "243": "Agriculture with significant natural vegetation",
    "311": "Broad-leaved forest",
    "312": "Coniferous forest",
    "313": "Mixed forest",
    "321": "Natural grasslands",
    "322": "Moors and heathland",
    "324": "Transitional woodland-shrub",
    "331": "Beaches, dunes, sands",
    "332": "Bare rocks",
    "333": "Sparsely vegetated areas",
    "411": "Inland marshes",
    "412": "Peat bogs",
    "421": "Salt marshes",
    "511": "Water courses",
    "512": "Water bodies",
    "521": "Coastal lagoons",
    "522": "Estuaries",
    "523": "Sea and ocean",
}

_TILE_CACHE: dict[int, list[dict]] = {}
_DESCRIBE_CACHE: dict[tuple[float, float], dict] = {}


def load_tiles_manifest(year: int) -> list[dict]:
    if year in _TILE_CACHE:
        return _TILE_CACHE[year]
    meta_path = DERIVED_DIR / f"estonia_aef_{year}.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        _TILE_CACHE[year] = meta["tiles"]
        return _TILE_CACHE[year]
    # Fallback: use 2025 manifest if requested year has no prebuilt local index
    fallback = DERIVED_DIR / "estonia_aef_2025.json"
    meta = json.loads(fallback.read_text(encoding="utf-8"))
    return meta["tiles"]


def read_hires_tile(
    tile: dict,
    bbox_4326: tuple[float, float, float, float],
    dst_transform,
    dst_shape: tuple[int, int],
    target_ground_m: float,
) -> tuple[np.ndarray | None, int]:
    os.environ["GDAL_DISABLE_READDIR_ON_OPEN"] = "EMPTY_DIR"
    os.environ["GDAL_HTTP_MULTIRANGE"] = "YES"
    os.environ["GDAL_HTTP_MERGE_CONSECUTIVE_RANGES"] = "YES"

    w, s, e, n = bbox_4326
    vsi_url = f"/vsicurl/{tile['gcs_url']}"

    with rasterio.open(vsi_url) as ds:
        to_src = Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True)
        xs, ys = to_src.transform([w, e, e, w], [s, s, n, n])
        inv_t = ~ds.transform
        cols, rows = [], []
        for x, y in zip(xs, ys):
            c, r = inv_t * (x, y)
            cols.append(c)
            rows.append(r)

        pad = 24
        c0 = max(0, int(math.floor(min(cols))) - pad)
        c1 = min(ds.width, int(math.ceil(max(cols))) + pad)
        r0 = max(0, int(math.floor(min(rows))) - pad)
        r1 = min(ds.height, int(math.ceil(max(rows))) + pad)

        win_w = c1 - c0
        win_h = r1 - r0
        if win_w <= 0 or win_h <= 0:
            return None, 1

        # Native pixel size is 10 m. Snap to power-of-2 COG overview factor (1 = native 10m!)
        decim = max(1, int(round(target_ground_m / 10.0)))
        ovr_factor = 1
        while ovr_factor * 2 <= decim and ovr_factor < 256:
            ovr_factor *= 2

        out_w = max(1, int(math.ceil(win_w / ovr_factor)))
        out_h = max(1, int(math.ceil(win_h / ovr_factor)))
        window = Window(col_off=c0, row_off=r0, width=win_w, height=win_h)

        src_arr = ds.read(
            window=window,
            out_shape=(ds.count, out_h, out_w),
            resampling=Resampling.nearest,
        )
        win_transform = ds.window_transform(window)
        src_transform = win_transform * win_transform.scale(win_w / out_w, win_h / out_h)

        dst_arr = np.full((ds.count, dst_shape[0], dst_shape[1]), -128, dtype=np.int8)
        reproject(
            source=src_arr,
            destination=dst_arr,
            src_transform=src_transform,
            src_crs=ds.crs,
            src_nodata=-128,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=-128,
            resampling=Resampling.nearest,
        )
        return dst_arr, ovr_factor


def fetch_hires_cube(
    west: float,
    south: float,
    east: float,
    north: float,
    max_size: int = 384,
    year: int = 2025,
) -> tuple[dict, bytes]:
    t0 = time.time()
    max_size = max(128, min(512, max_size))

    x_min, y_min = TO_3857.transform(west, south)
    x_max, y_max = TO_3857.transform(east, north)
    dx, dy = x_max - x_min, y_max - y_min
    if dx <= 0 or dy <= 0:
        raise ValueError("Invalid bounding box")

    if dx >= dy:
        width = max_size
        pixel_size = dx / width
        height = max(16, int(round(dy / pixel_size)))
    else:
        height = max_size
        pixel_size = dy / height
        width = max(16, int(round(dx / pixel_size)))

    y_min = y_max - height * pixel_size
    w_ex, s_ex = TO_4326.transform(x_min, y_min)
    e_ex, n_ex = TO_4326.transform(x_max, y_max)

    mid_lat = 0.5 * (s_ex + n_ex)
    ground_res_m = pixel_size * math.cos(math.radians(mid_lat))
    dst_transform = from_bounds(x_min, y_min, x_max, y_max, width, height)
    dst_shape = (height, width)

    tiles = load_tiles_manifest(year)
    hit_tiles = [
        t
        for t in tiles
        if t["bbox_4326"][2] >= w_ex
        and t["bbox_4326"][0] <= e_ex
        and t["bbox_4326"][3] >= s_ex
        and t["bbox_4326"][1] <= n_ex
    ]
    if not hit_tiles:
        raise ValueError("No AlphaEarth tiles intersect the requested viewport.")
    if len(hit_tiles) > 8:
        raise ValueError(
            f"Viewport intersects {len(hit_tiles)} tiles; zoom in closer (<= 8 tiles) for high-res streaming."
        )

    mosaic = np.full((64, height, width), -128, dtype=np.int8)
    used_ovr = 1
    with ThreadPoolExecutor(max_workers=min(6, len(hit_tiles))) as pool:
        futs = [
            pool.submit(
                read_hires_tile, t, (w_ex, s_ex, e_ex, n_ex), dst_transform, dst_shape, ground_res_m
            )
            for t in hit_tiles
        ]
        for fut in as_completed(futs):
            arr, ovr = fut.result()
            used_ovr = max(used_ovr, ovr)
            if arr is None:
                continue
            valid = (arr[0] != -128) & (mosaic[0] == -128)
            mosaic[:, valid] = arr[:, valid]

    cube_hwc = np.ascontiguousarray(np.transpose(mosaic, (1, 2, 0)))
    elapsed = round(time.time() - t0, 2)
    source_res_m = 10 * used_ovr
    meta = {
        "year": year,
        "width": width,
        "height": height,
        "bands": 64,
        "bbox_4326": [w_ex, s_ex, e_ex, n_ex],
        "bbox_3857": [x_min, y_min, x_max, y_max],
        "ground_resolution_m": round(ground_res_m, 1),
        "source_cog_resolution_m": source_res_m,
        "native_10m": used_ovr == 1,
        "tiles_used": len(hit_tiles),
        "elapsed_s": elapsed,
    }
    return meta, cube_hwc.tobytes()


def describe_location_osm(lon: float, lat: float) -> dict:
    """Query Nominatim reverse + lightweight Overpass (OSM & CORINE CLC tags) around (lon, lat)."""
    cache_key = (round(lon, 4), round(lat, 4))
    if cache_key in _DESCRIBE_CACHE:
        return _DESCRIBE_CACHE[cache_key]

    places: list[str] = []
    landcover_tags: list[str] = []
    corine_items: list[str] = []
    names: list[str] = []
    seen_lc: set[str] = set()
    seen_clc: set[str] = set()
    ua = {"User-Agent": "Estonia-OpenMapStack-Embeddings-Browser/1.0 (jaak.laineste@gmail.com)"}

    # 1. Fast Nominatim reverse lookup (~0.3s) for settlement / feature name & OSM class/type
    try:
        nom_url = (
            f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14&extratags=1"
            f"&lat={lat:.6f}&lon={lon:.6f}"
        )
        with urllib.request.urlopen(urllib.request.Request(nom_url, headers=ua), timeout=4) as resp:
            nom = json.loads(resp.read().decode("utf-8"))
        addr = nom.get("address") or {}
        for k in ("suburb", "village", "town", "city", "municipality", "county"):
            v = addr.get(k)
            if v and v not in places:
                places.append(v)
                if len(places) >= 2:
                    break
        if nom.get("category") and nom.get("type"):
            entry = f"{nom['category']}={nom['type']}"
            seen_lc.add(entry)
            landcover_tags.append(entry)
        if nom.get("name"):
            names.append(nom["name"])
    except Exception:
        pass

    # 2. Fast Overpass way/relation radius query (no slow is_in) for landuse/natural/wetland/CLC
    query = (
        f"[out:json][timeout:5];"
        f"(way(around:120,{lat:.6f},{lon:.6f})[landuse];"
        f"way(around:120,{lat:.6f},{lon:.6f})[natural];"
        f"way(around:120,{lat:.6f},{lon:.6f})[wetland];"
        f"way(around:120,{lat:.6f},{lon:.6f})[water];"
        f"way(around:120,{lat:.6f},{lon:.6f})[\"CLC:code\"];"
        f"relation(around:120,{lat:.6f},{lon:.6f})[natural];"
        f"relation(around:120,{lat:.6f},{lon:.6f})[landuse];);"
        f"out tags 15;"
    )
    for endpoint in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"):
        try:
            req = urllib.request.Request(
                endpoint,
                data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
                headers=ua,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for elem in data.get("elements") or []:
                tags = elem.get("tags") or {}
                for k in ("CLC:code", "corine:code", "clc:code"):
                    code = tags.get(k)
                    if code and code not in seen_clc:
                        seen_clc.add(code)
                        label = CLC_LABELS.get(str(code)[:3], "CORINE land cover")
                        corine_items.append(f"CLC {code}: {label}")
                for k in ("natural", "landuse", "wetland", "water", "leisure", "aeroway"):
                    v = tags.get(k)
                    if v and v != "yes":
                        entry = f"{k}={v}"
                        if entry not in seen_lc:
                            seen_lc.add(entry)
                            landcover_tags.append(entry)
                if tags.get("name") and tags["name"] not in names:
                    names.append(tags["name"])
            break
        except Exception:
            continue

    result = {
        "ok": bool(places or landcover_tags or corine_items or names),
        "places": places[:2],
        "feature_names": names[:3],
        "corine": corine_items[:4],
        "tags": landcover_tags[:7],
    }
    if len(_DESCRIBE_CACHE) > 256:
        _DESCRIBE_CACHE.clear()
    _DESCRIBE_CACHE[cache_key] = result
    return result


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}", flush=True)

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_text(self, code: int, msg: str) -> None:
        body = msg.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, path: Path, head_only: bool = False) -> None:
        if not path.is_file():
            self._send_error_text(HTTPStatus.NOT_FOUND, "Not found")
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if path.suffix == ".bin":
            ctype = "application/octet-stream"
        elif path.suffix == ".md":
            ctype = "text/markdown; charset=utf-8"
        elif path.suffix in {".yaml", ".yml"}:
            ctype = "text/yaml; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        size = path.stat().st_size
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            s_str, e_str = rng[6:].split("-", 1)
            start = int(s_str) if s_str else 0
            end = min(int(e_str) if e_str else size - 1, size - 1)
            length = end - start + 1
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            if head_only:
                return
            with path.open("rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(262144, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if head_only:
            return
        with path.open("rb") as f:
            while True:
                chunk = f.read(262144)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def do_HEAD(self) -> None:
        self._handle_request(head_only=True)

    def do_GET(self) -> None:
        self._handle_request(head_only=False)

    def _handle_request(self, head_only: bool = False) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/hires":
            try:
                qs = parse_qs(parsed.query)
                meta, payload = fetch_hires_cube(
                    float(qs["west"][0]),
                    float(qs["south"][0]),
                    float(qs["east"][0]),
                    float(qs["north"][0]),
                    int(qs.get("size", ["384"])[0]),
                    int(qs.get("year", ["2025"])[0]),
                )
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("X-AEF-Meta", json.dumps(meta))
                self.end_headers()
                if not head_only:
                    self.wfile.write(payload)
            except Exception as exc:
                self._send_error_text(HTTPStatus.BAD_REQUEST, str(exc))
            return

        if path == "/api/describe":
            try:
                qs = parse_qs(parsed.query)
                lon = float(qs["lon"][0])
                lat = float(qs["lat"][0])
                info = describe_location_osm(lon, lat)
                self._send_json(HTTPStatus.OK, info)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        rel = "dashboard.html" if path in {"", "/"} else path.lstrip("/")
        if rel not in ALLOWED_EXACT and not rel.startswith(ALLOWED_PREFIXES):
            self._send_error_text(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        candidate = (ROOT / rel).resolve()
        if ROOT.resolve() not in candidate.parents and candidate != ROOT.resolve():
            self._send_error_text(HTTPStatus.FORBIDDEN, "Forbidden")
            return
        self._serve_file(candidate, head_only=head_only)


def main() -> None:
    parser = argparse.ArgumentParser(description="Estonia Satellite Embeddings OpenMapStack Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AppHandler)
    print(f"Estonia Embeddings Browser running at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
