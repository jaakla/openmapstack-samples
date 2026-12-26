#!/usr/bin/env python3
"""
Fetch and freeze immutable multi-year AlphaEarth V1 Annual source snapshots
into data/source/ for the Estonia Satellite Embeddings OpenMapStack project.

Usage:
  uv run --with duckdb --with rasterio --with numpy --with pyproj python3 scripts/fetch_sources.py --years 2018 2021 2025
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

ESTONIA_BBOX_4326 = (21.5, 57.45, 28.3, 59.85)
TARGET_WIDTH = 900
INDEX_URL = "https://data.source.coop/tge-labs/aef/v1/annual/aef_index.parquet"
GCS_BASE = "https://storage.googleapis.com/alphaearth_foundations/satellite_embedding/v1/annual"

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "data" / "source"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def warp_tile_overview(
    gcs_url: str,
    dst_crs: str,
    dst_transform,
    dst_shape: tuple[int, int],
    ovr_size: int = 256,
) -> tuple[str, np.ndarray]:
    os.environ["GDAL_DISABLE_READDIR_ON_OPEN"] = "EMPTY_DIR"
    os.environ["GDAL_HTTP_MULTIRANGE"] = "YES"
    os.environ["GDAL_HTTP_MERGE_CONSECUTIVE_RANGES"] = "YES"
    with rasterio.open(f"/vsicurl/{gcs_url}") as ds:
        src_arr = ds.read(out_shape=(ds.count, ovr_size, ovr_size), resampling=Resampling.nearest)
        src_transform = ds.transform * ds.transform.scale(ds.width / ovr_size, ds.height / ovr_size)
        dst_arr = np.full((ds.count, dst_shape[0], dst_shape[1]), -128, dtype=np.int8)
        reproject(
            source=src_arr,
            destination=dst_arr,
            src_transform=src_transform,
            src_crs=ds.crs,
            src_nodata=-128,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            dst_nodata=-128,
            resampling=Resampling.nearest,
        )
    return gcs_url.split("/")[-1], dst_arr


def fetch_year(year: int, con: duckdb.DuckDBPyConnection, force: bool = False) -> dict:
    t0 = time.time()
    retrieved_at = datetime.now(timezone.utc).isoformat()

    west, south, east, north = ESTONIA_BBOX_4326
    to_3857 = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    to_4326 = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    x_min, y_min = to_3857.transform(west, south)
    x_max, y_max = to_3857.transform(east, north)

    pixel_size_3857 = (x_max - x_min) / TARGET_WIDTH
    target_height = int(round((y_max - y_min) / pixel_size_3857))
    y_min = y_max - target_height * pixel_size_3857
    w_ex, s_ex = to_4326.transform(x_min, y_min)
    e_ex, n_ex = to_4326.transform(x_max, y_max)
    dst_transform = from_bounds(x_min, y_min, x_max, y_max, TARGET_WIDTH, target_height)

    tiles_parquet = SOURCE_DIR / f"aef_estonia_{year}_tiles.parquet"
    cog_path = SOURCE_DIR / f"aef_estonia_{year}_overview.tif"

    if not force and tiles_parquet.is_file() and cog_path.is_file():
        row_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{tiles_parquet.as_posix()}')").fetchone()[0])
        return {
            "year": year,
            "skipped_existing": True,
            "tiles_parquet": {
                "path": tiles_parquet.relative_to(ROOT).as_posix(),
                "size_bytes": tiles_parquet.stat().st_size,
                "row_count": row_count,
                "sha256": sha256_file(tiles_parquet),
            },
            "overview_tif": {
                "path": cog_path.relative_to(ROOT).as_posix(),
                "size_bytes": cog_path.stat().st_size,
                "sha256": sha256_file(cog_path),
            },
        }

    con.execute(
        f"""
        COPY (
            SELECT
                fid,
                year,
                utm_zone,
                crs,
                path AS s3_path,
                '{GCS_BASE}/' || CAST(year AS VARCHAR) || '/' || utm_zone || '/' ||
                    regexp_extract(path, '[^/]+$') AS gcs_url,
                regexp_extract(path, '[^/]+$') AS filename,
                wgs84_west,
                wgs84_south,
                wgs84_east,
                wgs84_north,
                utm_west,
                utm_south,
                utm_east,
                utm_north
            FROM read_parquet('{INDEX_URL}')
            WHERE year = {year}
              AND wgs84_east >= {w_ex} AND wgs84_west <= {e_ex}
              AND wgs84_north >= {s_ex} AND wgs84_south <= {n_ex}
            ORDER BY utm_zone, wgs84_south, wgs84_west, filename
        ) TO '{tiles_parquet.as_posix()}' (FORMAT PARQUET)
        """
    )
    rows = con.execute(
        f"SELECT utm_zone, filename, gcs_url FROM read_parquet('{tiles_parquet.as_posix()}') ORDER BY utm_zone, filename"
    ).fetchall()

    mosaic = np.full((64, target_height, TARGET_WIDTH), -128, dtype=np.int8)
    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = {
            pool.submit(warp_tile_overview, url, "EPSG:3857", dst_transform, (target_height, TARGET_WIDTH), 256): fname
            for _, fname, url in rows
        }
        results: dict[str, np.ndarray] = {}
        for fut in as_completed(futs):
            fname, arr = fut.result()
            results[fname] = arr
        for fname in sorted(results):
            arr = results[fname]
            valid = (arr[0] != -128) & (mosaic[0] == -128)
            mosaic[:, valid] = arr[:, valid]

    profile = {
        "driver": "GTiff",
        "height": target_height,
        "width": TARGET_WIDTH,
        "count": 64,
        "dtype": "int8",
        "crs": "EPSG:3857",
        "transform": dst_transform,
        "nodata": -128,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "compress": "zstd",
        "interleave": "band",
    }
    with rasterio.open(cog_path, "w", **profile) as dst:
        dst.write(mosaic)
        for b in range(64):
            dst.set_band_description(b + 1, f"A{b:02d}")
        dst.update_tags(
            DATASET="GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL",
            YEAR=str(year),
            LICENSE="CC-BY-4.0",
            ATTRIBUTION="The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind.",
            DEQUANTIZATION="((v / 127.5) ** 2) * sign(v)",
            RETRIEVED_AT=retrieved_at,
        )

    return {
        "year": year,
        "retrieved_at": retrieved_at,
        "elapsed_s": round(time.time() - t0, 2),
        "tiles_parquet": {
            "path": tiles_parquet.relative_to(ROOT).as_posix(),
            "size_bytes": tiles_parquet.stat().st_size,
            "row_count": len(rows),
            "sha256": sha256_file(tiles_parquet),
        },
        "overview_tif": {
            "path": cog_path.relative_to(ROOT).as_posix(),
            "size_bytes": cog_path.stat().st_size,
            "width": TARGET_WIDTH,
            "height": target_height,
            "bands": 64,
            "valid_pct": round(float((mosaic[0] != -128).mean()) * 100.0, 2),
            "sha256": sha256_file(cog_path),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch multi-year Estonia AlphaEarth source snapshots")
    parser.add_argument("--years", nargs="+", type=int, default=[2018, 2021, 2025])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    out = [fetch_year(y, con, force=args.force) for y in args.years]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
