#!/usr/bin/env python3
"""
Extract TESSERA v1.1 embeddings onto the Estonia AlphaEarth EPSG:3857 grid.

For each year this writes ONE committed browser cube plus a small pinned
extraction record:

  data/derived/estonia_tessera_{year}.bin.gz      gzip CHW int8 (128, 611, 900)
  data/source/tessera_estonia_{year}_extract.json  store identity, ETags, sampling, stats, cube SHA-256

Source store (Zarr v3, one group per UTM zone, read with plain HTTP range
requests plus numcodecs; no shard is ever stored, only the needed inner chunks
are requested and consecutive chunks are merged into one range):

  https://data.source.coop/tessera/tessera/zarr/v1.1-dclimate/{utm34,utm35}/embeddings
    int8 [time, 128, y, x], shards [1, 128, 4096, 4096],
    sharding_indexed inner chunks [1, 128, 32, 32], blosc(zstd, bitshuffle)

What one cell is
----------------
The AlphaEarth overview cube (scripts/fetch_sources.py) takes, for every
EPSG:3857 cell, the nearest pixel of each COG's 256 x 256 overview. Those
overview pixels are means of 32 x 32 native 10 m pixels, i.e. 320 m x 320 m
blocks on a UTM grid whose offset is read from the pinned AlphaEarth tile index
(not hard-coded). This script finds, for every cell, the tile and overview
block its AlphaEarth value came from (replaying the mosaic rule of
fetch_sources.py and checking each cell by exact int8 equality against the
pinned AlphaEarth mosaic), and averages the 32 x 32 TESSERA pixels covering
that same block in the same UTM zone. Each pixel vector is unit-normalised first
(direction only; an all-zero int8 vector is nodata), the mean is unit-normalised
again and stored as round(127 * u) in int8. A cell without any valid TESSERA
pixel is nodata (-128 in every band).

Usage
-----
  uv run --python 3.13 --no-project --with "numpy>=2.0,<3" --with "numcodecs==0.16.1" \\
      --with "pyproj>=3.7,<4" --with "requests==2.32.5" --with "duckdb>=1.2,<2" --with "rasterio>=1.4,<2" \\
      python3 scripts/fetch_tessera.py --years 2025 [--plan-only] [--resume]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numcodecs
import numpy as np
import pyproj
import rasterio
import requests
from numcodecs import Blosc
from pyproj import Transformer
from rasterio.enums import Resampling

STORE_URL = "https://data.source.coop/tessera/tessera/zarr/v1.1-dclimate"
ZONE_GROUPS = {34: "utm34", 35: "utm35"}
DIMS = 128
INNER = 32  # inner chunk edge (pixels)
SHARD = 4096  # shard edge (pixels)
INNER_PER_SHARD = SHARD // INNER
INDEX_BYTES = INNER_PER_SHARD * INNER_PER_SHARD * 16 + 4
EMPTY = np.uint64(2**64 - 1)
LICENSE = "CC0-1.0"
CITATION = (
    "Feng, Z. et al. (2025). TESSERA: Temporal Embeddings of Surface Spectra for Earth "
    "Representation and Analysis. arXiv:2506.20380"
)

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "data" / "source"
DERIVED_DIR = ROOT / "data" / "derived"
GRID_META = DERIVED_DIR / "estonia_aef_2025.json"
AOI_PATH = DERIVED_DIR / "estonia-aoi.geojson"

_local = threading.local()


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def session() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = "openmapstack-samples-estonia-embeddings/1.0"
        _local.session = s
    return s


def http_get(url: str, rng: str | None = None, *, allow_404: bool = False, tries: int = 7):
    delay = 1.0
    for attempt in range(tries):
        try:
            r = session().get(url, headers={"Range": rng} if rng else {}, timeout=180)
            if r.status_code == 404 and allow_404:
                return None
            if r.status_code in (200, 206):
                return r
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                r.raise_for_status()
            err = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            err = f"{type(exc).__name__}: {exc}"
        if attempt == tries - 1:
            raise RuntimeError(f"GET {url} [{rng}] failed after {tries} tries: {err}")
        time.sleep(delay)
        delay = min(delay * 2, 60)
    raise AssertionError("unreachable")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


# ---------------------------------------------------------------------------
# Store metadata
# ---------------------------------------------------------------------------


def read_store_metadata(year: int) -> dict:
    root_resp = http_get(f"{STORE_URL}/zarr.json")
    root_attrs = root_resp.json()["attributes"]
    meta = {
        "store_url": STORE_URL,
        "root_zarr_json_etag": root_resp.headers.get("ETag", "").strip('"'),
        "migration_id": root_attrs.get("geotessera:migration_id"),
        "source_snapshot": root_attrs.get("geotessera:source_snapshot"),
        "source_store": root_attrs.get("geotessera:source_store"),
        "checkpoint_id": root_attrs.get("checkpoint_id"),
        "model_uri": root_attrs.get("geoemb:model"),
        "build_version": root_attrs.get("geoemb:build_version"),
        "quantization": root_attrs.get("geoemb:quantization"),
        "groups": {},
    }
    if root_attrs.get("geoemb:dimensions") != DIMS:
        raise SystemExit(f"unexpected embedding dimensions {root_attrs.get('geoemb:dimensions')}")
    for zone, group in ZONE_GROUPS.items():
        g = http_get(f"{STORE_URL}/{group}/zarr.json")
        attrs = g.json()["attributes"]
        if attrs.get("geotessera:migration_id") != meta["migration_id"]:
            raise SystemExit(f"{group} migration_id differs from the store root")
        transform = attrs["spatial:transform"]
        if transform[0] != 10 or transform[4] != -10 or transform[1] != 0 or transform[3] != 0:
            raise SystemExit(f"{group}: unexpected transform {transform}")
        emb = http_get(f"{STORE_URL}/{group}/embeddings/zarr.json")
        emb_meta = emb.json()
        cfg = emb_meta["codecs"][0]["configuration"]
        if (
            emb_meta["data_type"] != "int8"
            or emb_meta["chunk_grid"]["configuration"]["chunk_shape"] != [1, DIMS, SHARD, SHARD]
            or cfg["chunk_shape"] != [1, DIMS, INNER, INNER]
            or cfg["index_location"] != "end"
            or cfg["codecs"][1]["name"] != "blosc"
        ):
            raise SystemExit(f"{group}: unexpected embeddings layout {emb_meta}")
        time_resp = http_get(f"{STORE_URL}/{group}/time/c/0")
        times = np.frombuffer(Blosc().decode(time_resp.content), dtype="<i4").tolist()
        if year not in times:
            raise SystemExit(f"{group}: year {year} not in time axis {times}")
        meta["groups"][group] = {
            "zone": zone,
            "crs": attrs["proj:code"],
            "transform": transform,
            "shape": emb_meta["shape"],
            "zarr_json_etag": g.headers.get("ETag", "").strip('"'),
            "embeddings_zarr_json_etag": emb.headers.get("ETag", "").strip('"'),
            "time_axis": times,
            "time_index": times.index(year),
            "codec": cfg["codecs"][1]["configuration"],
        }
    return meta


# ---------------------------------------------------------------------------
# Cell -> TESSERA footprint plan (compact numpy arrays; ~1.1 M uses per year)
# ---------------------------------------------------------------------------


def aef_block_offsets(year: int) -> dict[str, float]:
    """Offset of the AlphaEarth 320 m overview-block grid, from the pinned tile index."""
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT DISTINCT utm_west % 320, utm_south % 320, (utm_east - utm_west) / 10, (utm_north - utm_south) / 10 "
        f"FROM read_parquet('{(SOURCE_DIR / f'aef_estonia_{year}_tiles.parquet').as_posix()}')"
    ).fetchall()
    if len(rows) != 1 or rows[0][2] != 8192 or rows[0][3] != 8192:
        raise SystemExit(f"AlphaEarth tiles are not on one 320 m block grid: {rows}")
    return {"x": float(rows[0][0]), "y": float(rows[0][1]), "block_m": 320.0}


def cell_centres_lonlat(grid: dict) -> tuple[np.ndarray, np.ndarray]:
    width, height = grid["width"], grid["height"]
    x_min, y_min, x_max, y_max = grid["bbox_3857"]
    cx = x_min + (np.arange(width) + 0.5) * (x_max - x_min) / width
    cy = y_max - (np.arange(height) + 0.5) * (y_max - y_min) / height
    gx, gy = np.meshgrid(cx, cy)  # (H, W), row-major like the cube
    to_ll = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    lon, lat = to_ll.transform(gx.ravel(), gy.ravel())
    return np.asarray(lon), np.asarray(lat)


def aoi_mask(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    aoi = json.loads(AOI_PATH.read_text(encoding="utf-8"))
    ring = np.asarray(aoi["features"][0]["geometry"]["coordinates"][0], dtype=float)
    w, s = ring.min(axis=0)
    e, n = ring.max(axis=0)
    box = np.array([[w, s], [e, s], [e, n], [w, n], [w, s]])
    if len(aoi["features"]) != 1 or ring.shape != (5, 2) or not np.allclose(np.sort(ring[:4], axis=0), np.sort(box[:4], axis=0)):
        raise SystemExit("estonia-aoi.geojson is no longer the lon/lat box this extractor assumes")
    return (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)


def aef_source_blocks(year: int, grid: dict, lon: np.ndarray, lat: np.ndarray) -> dict:
    """Find, for every cell, the AlphaEarth tile and 320 m overview block its value came from.

    Replays scripts/fetch_sources.py (tiles in file-name order, first valid overview pixel
    wins) and then checks every cell by exact int8 equality against the pinned AlphaEarth
    mosaic. A mismatch (GDAL's approximate warp transform near a block edge) is resolved by
    searching the neighbouring blocks of every covering tile for the exact vector.
    """
    con = duckdb.connect()
    tiles = con.execute(
        f"SELECT filename, utm_zone, gcs_url FROM read_parquet('{(SOURCE_DIR / f'aef_estonia_{year}_tiles.parquet').as_posix()}') "
        "ORDER BY filename"
    ).fetchall()
    with rasterio.open(SOURCE_DIR / f"aef_estonia_{year}_overview.tif") as ds:
        mosaic = ds.read().reshape(64, -1)  # (64, H*W)
    n = lon.size
    t_idx = np.full(n, -1, dtype=np.int16)
    o_row = np.zeros(n, dtype=np.int16)
    o_col = np.zeros(n, dtype=np.int16)
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    info = []
    for ti, (fname, utm_zone, gcs_url) in enumerate(tiles):
        url = gcs_url.replace(
            "https://storage.googleapis.com/alphaearth_foundations/satellite_embedding/", "https://data.source.coop/tge-labs/aef/"
        )
        with rasterio.open(f"/vsicurl/{url}") as ds:
            ovr = ds.read(out_shape=(ds.count, 256, 256), resampling=Resampling.nearest)
            otf = ds.transform * ds.transform.scale(ds.width / 256, ds.height / 256)
            crs = ds.crs.to_string()
        zone = int(str(utm_zone).rstrip("N"))
        tr = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        ux, uy = (np.asarray(a) for a in tr.transform(lon, lat))
        fc, fr = ~otf * (ux, uy)
        col = np.floor(fc).astype(np.int64)
        row = np.floor(fr).astype(np.int64)
        inside = (col >= 0) & (col < 256) & (row >= 0) & (row < 256)
        info.append({"zone": zone, "ovr": ovr, "otf": otf, "ux": ux, "uy": uy})
        free = inside & (t_idx < 0)
        rr, cc = np.clip(row, 0, 255), np.clip(col, 0, 255)
        valid = free & (ovr[0, rr, cc] != -128)
        t_idx[valid] = ti
        o_row[valid] = rr[valid]
        o_col[valid] = cc[valid]
        log(f"  AlphaEarth tile {ti + 1}/{len(tiles)} {fname}: {int(valid.sum())} cells")
    exact = np.zeros(n, dtype=bool)
    for ti, t in enumerate(info):
        m = np.flatnonzero(t_idx == ti)
        exact[m] = np.all(t["ovr"][:, o_row[m], o_col[m]] == mosaic[:, m], axis=0)
    by_rule = int(exact.sum())
    fixed = 0
    for cell in np.flatnonzero(~exact & (t_idx >= 0)):
        found = False
        for ti, t in enumerate(info):
            fc, fr = ~t["otf"] * (t["ux"][cell], t["uy"][cell])
            for dr in (0, -1, 1):
                for dc in (0, -1, 1):
                    r, c = int(np.floor(fr)) + dr, int(np.floor(fc)) + dc
                    if 0 <= r < 256 and 0 <= c < 256 and np.array_equal(t["ovr"][:, r, c], mosaic[:, cell]):
                        t_idx[cell], o_row[cell], o_col[cell] = ti, r, c
                        found = True
                        break
                if found:
                    break
            if found:
                break
        exact[cell] = found
        fixed += found
    # Lower-left corner of every cell's 320 m block in its tile's UTM zone
    zone_c = np.zeros(n, dtype=np.int16)
    bx0 = np.zeros(n)
    by0 = np.zeros(n)
    for ti, t in enumerate(info):
        m = np.flatnonzero(t_idx == ti)
        xs, ys = t["otf"] * (o_col[m].astype(float), o_row[m].astype(float))
        xe, ye = t["otf"] * (o_col[m] + 1.0, o_row[m] + 1.0)
        zone_c[m] = t["zone"]
        bx0[m] = np.minimum(xs, xe)
        by0[m] = np.minimum(ys, ye)
    return {
        "zone": zone_c,
        "bx0": bx0,
        "by0": by0,
        "assigned": t_idx >= 0,
        "check": {
            "cells": int(n),
            "cells_with_aef_source_block": int((t_idx >= 0).sum()),
            "exact_match_by_mosaic_rule": by_rule,
            "exact_match_after_neighbour_search": fixed,
            "exact_match_total": int(exact.sum()),
            "unmatched": int((~exact).sum()),
            "cells_in_utm34": int((zone_c == 34).sum()),
            "cells_in_utm35": int((zone_c == 35).sum()),
        },
    }


def build_plan(grid: dict, store: dict, offsets: dict, year: int) -> dict:
    """Return one row per (cell, inner chunk) use: zone, shard y/x, chunk k, cell, column slice."""
    lon, lat = cell_centres_lonlat(grid)
    in_aoi = aoi_mask(lon, lat)
    src = aef_source_blocks(year, grid, lon, lat)
    block = offsets["block_m"]
    parts = []
    for zone, group in ZONE_GROUPS.items():
        g = store["groups"][group]
        sel = np.flatnonzero(in_aoi & src["assigned"] & (src["zone"] == zone))
        bx0 = src["bx0"][sel]
        by0 = src["by0"][sel]
        if np.any(np.abs((bx0 - offsets["x"]) / block - np.rint((bx0 - offsets["x"]) / block)) > 1e-6):
            raise SystemExit("AlphaEarth source blocks are not on the 320 m block grid")
        t_x0, t_y0 = g["transform"][2], g["transform"][5]
        c0 = np.rint((bx0 - t_x0) / 10.0).astype(np.int64)  # west column of the block
        r0 = np.rint((t_y0 - (by0 + block)) / 10.0).astype(np.int64)  # north row of the block
        if np.any(r0 % INNER):
            raise SystemExit("AlphaEarth block rows are not aligned to TESSERA inner chunks")
        iyg = r0 // INNER
        first = c0 // INNER
        split = c0 % INNER
        # Left (or only) inner chunk: columns [split, 32)
        parts.append((zone, iyg, first, sel, split, np.full_like(split, INNER)))
        # Right inner chunk when the block straddles two chunks: columns [0, split)
        two = split > 0
        parts.append((zone, iyg[two], first[two] + 1, sel[two], np.zeros(int(two.sum()), dtype=np.int64), split[two]))
    zone_a = np.concatenate([np.full(len(p[1]), p[0], dtype=np.int16) for p in parts])
    iy_a = np.concatenate([p[1] for p in parts])
    jx_a = np.concatenate([p[2] for p in parts])
    uses = {
        "zone": zone_a,
        "sy": (iy_a // INNER_PER_SHARD).astype(np.int32),
        "sx": (jx_a // INNER_PER_SHARD).astype(np.int32),
        "k": ((iy_a % INNER_PER_SHARD) * INNER_PER_SHARD + (jx_a % INNER_PER_SHARD)).astype(np.int32),
        "cell": np.concatenate([p[3] for p in parts]).astype(np.int32),
        "lo": np.concatenate([p[4] for p in parts]).astype(np.int8),
        "hi": np.concatenate([p[5] for p in parts]).astype(np.int8),
    }
    shard_keys = sorted({(int(z), int(y), int(x)) for z, y, x in zip(uses["zone"], uses["sy"], uses["sx"])})
    return {
        "n_cells": grid["width"] * grid["height"],
        "n_in_aoi": int(in_aoi.sum()),
        "uses": uses,
        "shard_keys": shard_keys,
        "aef_block_check": src["check"],
        "cell_blocks": src,
    }


def shard_url(group: str, t: int, sy: int, sx: int) -> str:
    return f"{STORE_URL}/{group}/embeddings/c/{t}/0/{sy}/{sx}"


def fetch_shard_indexes(plan: dict, store: dict, workers: int) -> dict:
    def one(key):
        zone, sy, sx = key
        g = store["groups"][ZONE_GROUPS[zone]]
        url = shard_url(ZONE_GROUPS[zone], g["time_index"], sy, sx)
        r = http_get(url, f"bytes=-{INDEX_BYTES}", allow_404=True)
        if r is None:
            return key, {"url": url, "missing": True}
        raw = r.content
        if len(raw) != INDEX_BYTES:
            raise RuntimeError(f"short shard index {url}: {len(raw)}")
        total = int(r.headers.get("Content-Range", "/0").split("/")[-1])
        ent = np.frombuffer(raw[:-4], dtype="<u8").reshape(-1, 2).copy()
        return key, {
            "url": url,
            "missing": False,
            "etag": r.headers.get("ETag", "").strip('"'),
            "size": total,
            "index": ent,
            "crc32c": raw[-4:].hex(),
        }

    out = {}
    with ThreadPoolExecutor(workers) as ex:
        for key, info in ex.map(one, plan["shard_keys"]):
            out[key] = info
    return out


def plan_ranges(plan: dict, shards: dict, max_gap: int, max_range: int) -> tuple[dict, dict]:
    """Group the needed inner chunks into byte ranges, merging consecutive chunks of a shard."""
    u = plan["uses"]
    shard_id_of = {key: i for i, key in enumerate(plan["shard_keys"])}
    sid = np.array([shard_id_of[(int(z), int(y), int(x))] for z, y, x in zip(u["zone"], u["sy"], u["sx"])], dtype=np.int32)
    # Sort uses by (shard, k): a chunk's uses become one contiguous slice
    order = np.lexsort((u["k"], sid))
    s_sid, s_k = sid[order], u["k"][order]
    starts = np.flatnonzero(np.r_[True, (s_sid[1:] != s_sid[:-1]) | (s_k[1:] != s_k[:-1])])
    ends = np.r_[starts[1:], len(order)]
    ch_sid = s_sid[starts]
    ch_k = s_k[starts]
    ch_off = np.zeros(len(starts), dtype=np.int64)
    ch_nb = np.zeros(len(starts), dtype=np.int64)
    ch_ok = np.zeros(len(starts), dtype=bool)
    for i, key in enumerate(plan["shard_keys"]):
        m = ch_sid == i
        info = shards[key]
        if info["missing"] or not m.any():
            continue
        ent = info["index"][ch_k[m]]
        ok = ent[:, 0] != EMPTY
        ch_ok[np.flatnonzero(m)[ok]] = True
        ch_off[np.flatnonzero(m)[ok]] = ent[ok, 0].astype(np.int64)
        ch_nb[np.flatnonzero(m)[ok]] = ent[ok, 1].astype(np.int64)
    n_empty = int((~ch_ok).sum())
    keep = np.flatnonzero(ch_ok)
    keep = keep[np.lexsort((ch_off[keep], ch_sid[keep]))]
    c_sid, c_off, c_nb = ch_sid[keep], ch_off[keep], ch_nb[keep]
    # Range breaks: new shard, gap larger than max_gap, or range would exceed max_range
    r_first = []
    cur_start = cur_end = -1
    cur_sid = -1
    for i in range(len(keep)):
        if c_sid[i] != cur_sid or c_off[i] - cur_end > max_gap or c_off[i] + c_nb[i] - cur_start > max_range:
            r_first.append(i)
            cur_sid, cur_start = int(c_sid[i]), int(c_off[i])
        cur_end = int(c_off[i] + c_nb[i])
    r_first = np.asarray(r_first, dtype=np.int64)
    r_last = np.r_[r_first[1:], len(keep)]
    r_start = c_off[r_first]
    r_end = c_off[r_last - 1] + c_nb[r_last - 1]
    ranges = {
        "sid": c_sid[r_first],
        "start": r_start,
        "end": r_end,
        "c_first": r_first,
        "c_last": r_last,
        "chunk_off": c_off,
        "chunk_nb": c_nb,
        "chunk_u0": starts[keep],
        "chunk_u1": ends[keep],
        "use_cell": u["cell"][order],
        "use_k": u["k"][order],
        "use_lo": u["lo"][order],
        "use_hi": u["hi"][order],
        "urls": [shards[key]["url"] for key in plan["shard_keys"]],
        "keys": plan["shard_keys"],
    }
    stats = {
        "chunks_needed": int(len(keep)),
        "chunks_empty": n_empty,
        "bytes_needed": int(c_nb.sum()),
        "requests": int(len(r_first)),
        "bytes_requested": int((r_end - r_start).sum()),
    }
    return ranges, stats


# ---------------------------------------------------------------------------
# Fetch + accumulate
# ---------------------------------------------------------------------------


def process_range(R: dict, i: int, codec: Blosc):
    start, end = int(R["start"][i]), int(R["end"][i])
    r = http_get(R["urls"][int(R["sid"][i])], f"bytes={start}-{end - 1}")
    buf = r.content
    if len(buf) != end - start:
        raise RuntimeError(f"short read {R['urls'][int(R['sid'][i])]} {len(buf)} != {end - start}")
    cells, sums, cnts, zeros = [], [], [], []
    for c in range(int(R["c_first"][i]), int(R["c_last"][i])):
        off = int(R["chunk_off"][c]) - start
        nb = int(R["chunk_nb"][c])
        dec = np.frombuffer(codec.decode(buf[off : off + nb]), dtype=np.int8).reshape(DIMS, INNER, INNER).astype(np.float32)
        norm = np.sqrt(np.einsum("bij,bij->ij", dec, dec))
        valid = norm > 0
        unit = np.divide(dec, norm, out=np.zeros_like(dec), where=valid)
        for uidx in range(int(R["chunk_u0"][c]), int(R["chunk_u1"][c])):
            lo, hi = int(R["use_lo"][uidx]), int(R["use_hi"][uidx])
            cells.append(int(R["use_cell"][uidx]))
            sums.append(unit[:, :, lo:hi].sum(axis=(1, 2)))
            v = valid[:, lo:hi]
            cnts.append(int(v.sum()))
            zeros.append(int(v.size - v.sum()))
    return np.asarray(cells, dtype=np.int64), np.asarray(sums, dtype=np.float32), np.asarray(cnts), np.asarray(zeros), end - start


def run_fetch(R: dict, n_cells: int, workers: int, work_dir: Path, resume: bool, plan_digest: str) -> dict:
    work_dir.mkdir(parents=True, exist_ok=True)
    ck_meta = work_dir / "checkpoint.json"
    n_ranges = len(R["start"])
    sums = np.zeros((n_cells, DIMS), dtype=np.float32)
    counts = np.zeros(n_cells, dtype=np.int32)
    zeros = np.zeros(n_cells, dtype=np.int32)
    done = np.zeros(n_ranges, dtype=bool)
    prior = {"bytes": 0, "requests": 0, "elapsed_s": 0.0}
    if resume and ck_meta.is_file():
        meta = json.loads(ck_meta.read_text())
        if meta.get("plan_digest") == plan_digest:
            sums = np.load(work_dir / "sums.npy")
            counts = np.load(work_dir / "counts.npy")
            zeros = np.load(work_dir / "zeros.npy")
            done = np.load(work_dir / "done.npy")
            prior = meta["progress"]
            log(f"resumed checkpoint: {int(done.sum())}/{n_ranges} ranges done")
        else:
            log("checkpoint plan digest differs; starting fresh")

    def save_checkpoint(progress: dict) -> None:
        for name, arr in (("sums", sums), ("counts", counts), ("zeros", zeros), ("done", done)):
            np.save(work_dir / f"{name}.tmp.npy", arr)
            os.replace(work_dir / f"{name}.tmp.npy", work_dir / f"{name}.npy")
        ck_meta.write_text(json.dumps({"plan_digest": plan_digest, "progress": progress}))

    todo = np.flatnonzero(~done).tolist()
    total_bytes = int((R["end"][~done] - R["start"][~done]).sum())
    t0 = time.time()
    got_bytes = 0
    got_req = 0
    last_log = last_ck = t0
    codec = Blosc()
    it = iter(todo)
    inflight: dict = {}

    def progress_now() -> dict:
        return {
            "bytes": prior["bytes"] + got_bytes,
            "requests": prior["requests"] + got_req,
            "elapsed_s": round(prior["elapsed_s"] + time.time() - t0, 1),
        }

    with ThreadPoolExecutor(workers) as ex:
        def submit_next() -> bool:
            i = next(it, None)
            if i is None:
                return False
            inflight[ex.submit(process_range, R, i, codec)] = i
            return True

        for _ in range(workers * 2):
            if not submit_next():
                break
        while inflight:
            finished, _ = wait(list(inflight), return_when=FIRST_COMPLETED)
            for fut in finished:
                i = inflight.pop(fut)
                cells, s, cnt, zero, nbytes = fut.result()
                if len(cells):
                    np.add.at(sums, cells, s)
                    np.add.at(counts, cells, cnt)
                    np.add.at(zeros, cells, zero)
                done[i] = True
                got_bytes += nbytes
                got_req += 1
                submit_next()
            now = time.time()
            if now - last_log > 60 or not inflight:
                rate = got_bytes / max(now - t0, 1e-6)
                eta = (total_bytes - got_bytes) / max(rate, 1)
                log(
                    f"{int(done.sum())}/{n_ranges} ranges, {(prior['bytes'] + got_bytes) / 1e9:.2f} GB, "
                    f"{rate / 1e6:.1f} MB/s, {got_req / max(now - t0, 1e-6):.1f} req/s, ETA {eta / 60:.0f} min"
                )
                last_log = now
            if now - last_ck > 600:
                save_checkpoint(progress_now())
                last_ck = now
    progress = progress_now()
    save_checkpoint(progress)
    return {"sums": sums, "counts": counts, "zeros": zeros, "progress": progress}


def check_nodata_rule(R: dict, store: dict, results: dict, workers: int, limit: int = 120) -> dict:
    """Confirm on a sample of chunks that an all-zero int8 vector coincides with a non-finite scale."""
    zeros = results["zeros"]
    n_chunks = len(R["chunk_off"])
    first_cell = R["use_cell"][R["chunk_u0"]]
    partial = np.flatnonzero(zeros[first_cell] > 0)
    full = np.flatnonzero(zeros[first_cell] == 0)
    rng = np.random.default_rng(20251215)
    picked = []
    for pool in (partial, full):
        if len(pool):
            picked.extend(rng.choice(pool, size=min(limit // 2, len(pool)), replace=False).tolist())
    chunk_sid = np.zeros(n_chunks, dtype=np.int64)
    for i in range(len(R["start"])):
        chunk_sid[int(R["c_first"][i]) : int(R["c_last"][i])] = R["sid"][i]
    shard_index_cache: dict = {}
    lock = threading.Lock()

    def scales_index(surl):
        with lock:
            if surl in shard_index_cache:
                return shard_index_cache[surl]
        raw = http_get(surl, f"bytes=-{INDEX_BYTES}").content
        ent = np.frombuffer(raw[:-4], dtype="<u8").reshape(-1, 2)
        with lock:
            shard_index_cache[surl] = ent
        return ent

    def one(c):
        zone, sy, sx = R["keys"][int(chunk_sid[c])]
        g = store["groups"][ZONE_GROUPS[zone]]
        url = R["urls"][int(chunk_sid[c])]
        off, nb = int(R["chunk_off"][c]), int(R["chunk_nb"][c])
        raw = http_get(url, f"bytes={off}-{off + nb - 1}").content
        dec = np.frombuffer(Blosc().decode(raw), dtype=np.int8).reshape(DIMS, INNER, INNER)
        # find k for this chunk from the embeddings shard index position
        surl = f"{STORE_URL}/{ZONE_GROUPS[zone]}/scales/c/{g['time_index']}/{sy}/{sx}"
        sent = scales_index(surl)
        k = int(R["use_k"][int(R["chunk_u0"][c])])
        so, sn = sent[k]
        if so == EMPTY:
            scale = np.full((INNER, INNER), np.nan, dtype=np.float32)
        else:
            sraw = http_get(surl, f"bytes={int(so)}-{int(so + sn - 1)}").content
            scale = np.frombuffer(Blosc().decode(sraw), dtype="<f4").reshape(INNER, INNER)
        zero = np.all(dec == 0, axis=0)
        nonfinite = ~np.isfinite(scale)
        return bool(np.array_equal(zero, nonfinite)), int(zero.sum()), int(nonfinite.sum())

    with ThreadPoolExecutor(min(workers, 8)) as ex:
        res = list(ex.map(one, picked))
    return {
        "chunks_checked": len(res),
        "chunks_with_nodata_pixels": sum(1 for _, z, _ in res if z > 0),
        "chunks_agreeing": sum(1 for ok, _, _ in res if ok),
        "zero_vector_pixels": sum(z for _, z, _ in res),
        "nonfinite_scale_pixels": sum(n for _, _, n in res),
    }


def finalize_cube(results: dict, grid: dict) -> tuple[np.ndarray, dict]:
    sums, counts = results["sums"], results["counts"]
    width, height = grid["width"], grid["height"]
    norms = np.linalg.norm(sums, axis=1)
    valid = (counts > 0) & (norms > 1e-6)
    unit = np.zeros_like(sums)
    unit[valid] = sums[valid] / norms[valid, None]
    q = np.clip(np.rint(unit * 127.0), -127, 127).astype(np.int8)
    q[~valid] = -128
    chw = np.ascontiguousarray(q.reshape(height, width, DIMS).transpose(2, 0, 1))
    resultant = norms[valid] / counts[valid]  # mean resultant length of the unit pixel vectors in a cell
    stats = {
        "cells": int(width * height),
        "valid_cells": int(valid.sum()),
        "valid_coverage_pct": round(float(valid.mean()) * 100.0, 2),
        "valid_pixels_used": int(counts.sum()),
        "nodata_pixels_in_footprints": int(results["zeros"].sum()),
        "cells_with_partial_nodata": int(((results["zeros"] > 0) & valid).sum()),
        "mean_resultant_length_p05_p50_p95": [round(float(v), 4) for v in np.percentile(resultant, [5, 50, 95])]
        if valid.any()
        else None,
    }
    return chw, stats


def write_cube(chw: np.ndarray, path: Path) -> dict:
    raw = chw.tobytes()
    with path.open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, compresslevel=9, mtime=0) as gz:
            gz.write(raw)
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "raw_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "raw_size_bytes": len(raw),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", nargs="+", type=int, default=[2025])
    ap.add_argument("--workers", type=int, default=16, help="concurrent HTTP requests (max 16)")
    ap.add_argument("--max-gap", type=int, default=0, help="merge chunk ranges separated by at most this many bytes")
    ap.add_argument("--max-range", type=int, default=8 * 1024 * 1024)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--work-dir", type=Path, default=ROOT / ".openmapstack" / "tessera-work")
    args = ap.parse_args()
    workers = max(1, min(16, args.workers))

    grid = json.loads(GRID_META.read_text(encoding="utf-8"))
    for year in args.years:
        t_start = time.time()
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        log(f"year {year}: reading store metadata")
        store = read_store_metadata(year)
        offsets = aef_block_offsets(year)
        plan = build_plan(grid, store, offsets, year)
        log(f"year {year}: AlphaEarth source-block check {json.dumps(plan['aef_block_check'])}")
        log(f"year {year}: {plan['n_in_aoi']} AOI cells, {len(plan['uses']['cell'])} chunk uses, "
            f"{len(plan['shard_keys'])} shards; fetching shard indexes")
        shards = fetch_shard_indexes(plan, store, workers)
        index_bytes = sum(INDEX_BYTES for s in shards.values() if not s["missing"])
        R, rstats = plan_ranges(plan, shards, args.max_gap, args.max_range)
        digest = hashlib.sha256(
            np.ascontiguousarray(np.stack([R["sid"].astype(np.int64), R["start"], R["end"]])).tobytes()
            + json.dumps(R["urls"]).encode()
        ).hexdigest()
        log(f"year {year}: plan {json.dumps(rstats)} (+{index_bytes / 1e6:.1f} MB shard indexes)")
        if args.plan_only:
            for gap in (0, 120_000, 250_000):
                _, s = plan_ranges(plan, shards, gap, args.max_range)
                log(f"  max_gap={gap}: {s['requests']} requests, {s['bytes_requested'] / 1e9:.2f} GB")
            continue

        results = run_fetch(R, plan["n_cells"], workers, args.work_dir / str(year), args.resume, digest)
        nodata_check = check_nodata_rule(R, store, results, workers)
        log(f"year {year}: nodata rule check {nodata_check}")
        chw, cstats = finalize_cube(results, grid)
        DERIVED_DIR.mkdir(parents=True, exist_ok=True)
        out = write_cube(chw, DERIVED_DIR / f"estonia_tessera_{year}.bin.gz")
        record = {
            "schema": "openmapstack-samples/tessera-extract/v1",
            "model": "TESSERA v1.1",
            "year": year,
            "retrieved_at": retrieved_at,
            "store": {k: v for k, v in store.items() if k != "groups"},
            "groups": store["groups"],
            "shards": [
                {
                    "group": ZONE_GROUPS[k[0]],
                    "shard": [k[1], k[2]],
                    "missing": s["missing"],
                    **({} if s["missing"] else {"etag": s["etag"], "size_bytes": s["size"], "index_crc32c": s["crc32c"]}),
                }
                for k, s in sorted(shards.items())
            ],
            "grid": {
                "source": GRID_META.relative_to(ROOT).as_posix(),
                "crs": "EPSG:3857",
                "width": grid["width"],
                "height": grid["height"],
                "bbox_3857": grid["bbox_3857"],
                "aoi": AOI_PATH.relative_to(ROOT).as_posix(),
            },
            "sampling": {
                "cell_definition": (
                    "Unit-normalised mean of the unit-normalised TESSERA 10 m pixel vectors inside the AlphaEarth "
                    "320 m x 320 m overview block (32 x 32 native pixels, same UTM zone) whose value the AlphaEarth "
                    "cube holds for that EPSG:3857 cell; all-zero int8 pixel vectors are nodata."
                ),
                "aef_block_grid_offset_m": offsets,
                "aef_source_block_check": plan["aef_block_check"],
                "quantization": "int8 = clip(round(127 * u), -127, 127); u = unit vector; nodata = -128 in all bands",
                "scales_used": False,
                "scales_note": "Directions are fully given by the int8 values; per-pixel scales cancel after unit normalisation.",
            },
            "nodata_rule_check": nodata_check,
            "plan": {**rstats, "max_gap": args.max_gap, "max_range": args.max_range, "plan_sha256": "sha256:" + digest},
            "download": {
                "requests": results["progress"]["requests"],
                "bytes": results["progress"]["bytes"],
                "shard_index_bytes": index_bytes,
                "elapsed_s": results["progress"]["elapsed_s"],
                "total_elapsed_s": round(time.time() - t_start, 1),
                "concurrency": workers,
            },
            "stats": cstats,
            "output": {
                **out,
                "layout": "CHW",
                "dtype": "int8",
                "bands": DIMS,
                "width": grid["width"],
                "height": grid["height"],
                "nodata": -128,
                "compression": "gzip",
            },
            "license": LICENSE,
            "citation": CITATION,
            "library": "https://github.com/ucam-eo/geotessera",
            "environment": {
                "python": platform.python_version(),
                "numpy": np.__version__,
                "numcodecs": numcodecs.__version__,
                "pyproj": pyproj.__version__,
                "requests": requests.__version__,
            },
        }
        rec_path = SOURCE_DIR / f"tessera_estonia_{year}_extract.json"
        rec_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        log(f"year {year}: wrote {out['path']} ({out['size_bytes'] / 1e6:.1f} MB) and {rec_path.relative_to(ROOT)}")
        print(json.dumps({"year": year, "output": out, "download": record["download"], "stats": cstats}, indent=2))


if __name__ == "__main__":
    main()
