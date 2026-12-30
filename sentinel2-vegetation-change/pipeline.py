"""Vegetation change in Elva municipality between the summers of 2022 and 2025.

Canonical pipeline. It reads the pinned sources in data/source/, reads the
pinned Sentinel-2 windows (cache or network, pixels checked against the pinned
hashes), and writes data/derived/, findings.md, dashboard.html, the validation
report and the run record.

    python pipeline.py

Steps (the ids match processing.steps in project.yaml):
  1 build_grid            10 m grid in EPSG:3301 over the municipality
  2 mask_land             land cover classes, farmland and water masks, guard band
  3 load_scenes           pinned Sentinel-2 windows -> reflectance -> NDVI on clear pixels
  4 composite_years       per-pixel maximum NDVI of each summer, minimum clear observations
  5 difference            NDVI 2025 - NDVI 2022, robust centre and spread
  6 classify_change       loss / gain at centre -+ k sigma, minimum mapped patch, sensitivity
  7 cross_check           forest loss of the Global Forest Change product, forest notices
  8 summarise             hectares by settlement unit and land cover
  9 export                patches, rasters, tables
 10 write_findings, render_dashboard, write_delivery_evidence
"""

from __future__ import annotations

import csv
import datetime
import gzip
import json
import logging
import platform
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pyproj
import rasterio
import scipy
import shapely
import yaml
from pyproj import Transformer
from rasterio.features import rasterize, shapes
from rasterio.transform import from_origin
from shapely.geometry import shape

import change
import imagery
import records

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
OUT = ROOT / "data" / "derived"
log = logging.getLogger("pipeline")

YEAR_A, YEAR_B = 2022, 2025
SEASON_WINDOW = ("06-01", "08-31")
NATIVE_CRS = "EPSG:32635"
GUARD_PIXELS = 1                            # cells masked around arable land and water
SENSITIVITY_K = (change.THRESHOLD_K - change.THRESHOLD_K_STEP, change.THRESHOLD_K,
                 change.THRESHOLD_K + change.THRESHOLD_K_STEP)

# Status raster classes.
STATUS = {
    0: "outside the municipality", 1: "stable", 2: "loss", 3: "gain", 4: "masked: arable land",
    5: "masked: water", 6: "masked: guard band beside arable land or water", 7: "not enough clear data",
}

# Cross-check 1: Global Forest Change loss years, stated before the comparison was run.
HANSEN_YEARS_MATCHED = (2023, 2024, 2025)   # the three loss years closest to summer 2022 - summer 2025
HANSEN_YEARS_ANY = (2022, 2023, 2024, 2025)
HANSEN_MIN_LOCATION_SHARE = 0.70            # of mapped woody loss area on Hansen loss 2022-2025
HANSEN_MAX_AREA_DIFFERENCE = 0.30           # |mapped - Hansen 2023-2025| / Hansen 2023-2025

# Cross-check 2: forest notices, stated before the comparison was run.
NOTICE_GROUPS = {
    "regeneration_or_clearing": ("LR", "AR", "HL", "VE", "RD", "TR"),
    "sanitary": ("SR",),
    "tending_or_other": ("HR", "KR", "VR"),
}
NOTICE_BITS = {"regeneration_or_clearing": 1, "sanitary": 2, "tending_or_other": 4}
NOTICE_UNTIL = f"{YEAR_B}-08-31"            # a later notice cannot explain a loss seen that summer
NOTICE_MIN_SHARE = 0.75                     # of mapped woody loss area inside a regeneration, clearing or sanitary notice

PATCH_SIZE_OPTIONS_HA = (0.25, 0.5, 1.0, 2.0)     # smallest patch offered by the view; the first is the mapped minimum
OVERVIEW_CELL_M = 20.0                      # ground size of the NDVI difference overview
DIFFERENCE_BINS = (-0.30, -0.20, -0.10, -0.05, 0.05, 0.10, 0.20, 0.30)


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def reproject(geometry, transformer):
    return shapely.transform(geometry, lambda xy: np.column_stack(transformer.transform(xy[:, 0], xy[:, 1])))


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row[column] for column in columns})


def write_png(path: Path, indices: np.ndarray, palette: list[tuple[int, int, int, int]]) -> None:
    """A palette PNG with per-colour transparency, written with zlib only (stable bytes)."""
    height, width = indices.shape
    raw = np.zeros((height, width + 1), dtype=np.uint8)
    raw[:, 1:] = indices                                     # filter type 0 on every row

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    payload = b"\x89PNG\r\n\x1a\n"
    payload += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
    payload += chunk(b"PLTE", b"".join(bytes(colour[:3]) for colour in palette))
    payload += chunk(b"tRNS", bytes(colour[3] for colour in palette))
    payload += chunk(b"IDAT", zlib.compress(raw.tobytes(), 9))
    payload += chunk(b"IEND", b"")
    path.write_bytes(payload)


def r2(value) -> float:
    return round(float(value), 2)


# ----------------------------------------------------------------------------
# Steps 1-2: grid, land cover, masks
# ----------------------------------------------------------------------------
def build_grid() -> dict:
    boundary = read_json(SOURCE / "elva-boundary.geojson")
    polygon = shape(boundary["features"][0]["geometry"])
    frame = change.grid_frame(polygon.bounds)
    transform = from_origin(frame["west"], frame["north"], frame["cell_m"], frame["cell_m"])
    shape_out = (frame["height"], frame["width"])
    municipality = rasterize([(polygon, 1)], out_shape=shape_out, transform=transform, dtype="uint8").astype(bool)

    settlements = read_json(SOURCE / "elva-settlements.geojson")["features"]
    settlements.sort(key=lambda feature: feature["properties"]["ehak_kood"])
    units = [{"index": index + 1, "ehak_code": feature["properties"]["ehak_kood"],
              "name": feature["properties"]["asustusyksus"], "type": feature["properties"]["tyyp"],
              "geometry": shape(feature["geometry"])} for index, feature in enumerate(settlements)]
    unit_grid = rasterize([(unit["geometry"], unit["index"]) for unit in units], out_shape=shape_out,
                          transform=transform, fill=0, dtype="uint8")
    return {"frame": frame, "transform": transform, "shape": shape_out, "polygon": polygon,
            "municipality": municipality, "units": units, "unit_grid": unit_grid,
            "boundary_properties": boundary["features"][0]["properties"]}


def mask_land(grid: dict) -> dict:
    with rasterio.open(SOURCE / "etak-landcover-10m.tif") as dataset:
        if dataset.crs.to_epsg() != 3301 or dataset.transform != grid["transform"] or dataset.shape != grid["shape"]:
            raise RuntimeError("the land cover extract is not on the analysis grid")
        landcover = dataset.read(1)
    arable = np.isin(landcover, change.LC_ARABLE)
    water = np.isin(landcover, change.LC_WATER)
    guard = change.dilate(arable | water, GUARD_PIXELS) & ~(arable | water)
    inside = grid["municipality"]
    analysed = inside & ~arable & ~water & ~guard
    woody = np.isin(landcover, change.LC_WOODY)
    return {"landcover": landcover, "arable": arable & inside, "water": water & inside,
            "guard": guard & inside, "analysed": analysed, "woody": woody & analysed}


# ----------------------------------------------------------------------------
# Steps 3-4: scenes and yearly composites
# ----------------------------------------------------------------------------
def source_index(grid: dict, asset: dict) -> tuple[np.ndarray, np.ndarray]:
    """For every analysis cell, the row and column of the 10 m source pixel that holds its centre."""
    frame = grid["frame"]
    x, y = change.cell_centres(frame)
    transformer = Transformer.from_crs(change.ANALYSIS_CRS, NATIVE_CRS, always_xy=True)
    origin_x = asset["origin_x"] + asset["window"]["col_off"] * asset["pixel_m"]
    origin_y = asset["origin_y"] - asset["window"]["row_off"] * asset["pixel_m"]
    shape_source = (asset["window"]["height"], asset["window"]["width"])
    rows = np.empty(grid["shape"], dtype=np.int32)
    cols = np.empty(grid["shape"], dtype=np.int32)
    for start in range(0, frame["height"], 256):
        stop = min(start + 256, frame["height"])
        xx, yy = np.meshgrid(x, y[start:stop])
        east, north = transformer.transform(xx, yy)
        row, col, inside = change.nearest_source_index(east, north, origin_x, origin_y, asset["pixel_m"], shape_source)
        if not inside.all():
            raise RuntimeError("the pinned window does not cover the analysis grid")
        rows[start:stop], cols[start:stop] = row, col
    return rows, cols


def load_scenes(grid: dict, masks: dict) -> dict:
    """NDVI of every pinned scene on the analysis grid, folded into the yearly composites."""
    years, index_cache, scene_rows = {}, {}, []
    for year in (YEAR_A, YEAR_B):
        pins = read_json(SOURCE / f"sentinel2-scenes-{year}.json")
        composite = change.MaxComposite(grid["shape"])
        undefined_count = np.zeros(grid["shape"], dtype=np.uint8)      # clear-class observations without an NDVI
        for scene in pins["scenes"]:
            red_asset, nir_asset, scl_asset = (scene["assets"][key] for key in ("red", "nir", "scl"))
            signature = (red_asset["origin_x"], red_asset["origin_y"], red_asset["pixel_m"],
                         tuple(sorted(red_asset["window"].items())))
            same_ground = (
                nir_asset["window"] == red_asset["window"]
                and (nir_asset["origin_x"], nir_asset["origin_y"], nir_asset["pixel_m"]) == signature[:3]
                and (scl_asset["origin_x"], scl_asset["origin_y"]) == signature[:2]
                and scl_asset["pixel_m"] == 2 * red_asset["pixel_m"]
                and all(scl_asset["window"][name] * 2 == red_asset["window"][name] for name in red_asset["window"]))
            if not same_ground:
                raise RuntimeError(f"{scene['id']}: the band windows do not cover the same ground")
            if signature not in index_cache:
                index_cache[signature] = source_index(grid, red_asset)
            rows, cols = index_cache[signature]

            red = imagery.load_pinned_window(ROOT, scene, "red")
            nir = imagery.load_pinned_window(ROOT, scene, "nir")
            scl = imagery.load_pinned_window(ROOT, scene, "scl")
            red_c = change.reflectance_coefficients(scene["properties"], red_asset)
            nir_c = change.reflectance_coefficients(scene["properties"], nir_asset)
            scl10 = np.repeat(np.repeat(scl, 2, axis=0), 2, axis=1)       # each 20 m class on its four 10 m pixels
            ndvi_native = change.scene_ndvi(red, nir, scl10, red_c, nir_c)
            undefined = change.undefined_index_mask(red, nir, scl10, ndvi_native)[rows, cols]
            ndvi = ndvi_native[rows, cols]
            del red, nir, scl, scl10, ndvi_native
            composite.add(ndvi)
            undefined_count += undefined
            declared = (red_asset.get("raster:bands") or [{}])[0]
            scene_rows.append({
                "year": year, "scene_id": scene["id"], "date": scene["properties"]["datetime"][:10],
                "platform": scene["properties"].get("platform"),
                "processing_baseline": scene["properties"].get("s2:processing_baseline"),
                "tile": scene["properties"].get("grid:code"),
                "tile_cloud_cover_pct": r2(scene["properties"].get("eo:cloud_cover")),
                "clear_share_municipality_pct": r2(100 * np.isfinite(ndvi[grid["municipality"]]).mean()),
                "clear_share_analysed_land_pct": r2(100 * np.isfinite(ndvi[masks["analysed"]]).mean()),
                "low_reflectance_excluded_cells": int(undefined[grid["municipality"]].sum()),
                "declared_scale": declared.get("scale"), "declared_offset": declared.get("offset"),
                "offset_already_applied": bool(scene["properties"].get("earthsearch:boa_offset_applied")),
                "applied_scale": red_c[0], "applied_offset": red_c[1],
                "product_uri": scene["properties"].get("s2:product_uri"),
            })
            log.info("%s clear on analysed land %.1f %%", scene["id"], scene_rows[-1]["clear_share_analysed_land_pct"])
            del ndvi, undefined
        years[year] = {"ndvi": composite.result(), "count": composite.count, "scenes": len(pins["scenes"]),
                       "pins": pins, "undefined_count": undefined_count}
    return {"years": years, "scene_rows": scene_rows}


# ----------------------------------------------------------------------------
# Steps 5-6: difference, threshold, classes
# ----------------------------------------------------------------------------
def classify(grid: dict, masks: dict, scenes: dict) -> dict:
    a, b = scenes["years"][YEAR_A]["ndvi"], scenes["years"][YEAR_B]["ndvi"]
    difference = (b - a).astype(np.float32)
    compared = masks["analysed"] & np.isfinite(difference)
    centre, sigma = change.robust_centre_and_sigma(difference[compared])
    variants = {}
    for k in SENSITIVITY_K:
        raw = change.classify_change(difference, masks["analysed"], centre, sigma, k)
        variants[k] = {"raw": raw, "mapped": change.apply_minimum_patch(raw)}
    return {"difference": difference, "compared": compared, "centre": centre, "sigma": sigma,
            "variants": variants, "classes": variants[change.THRESHOLD_K]["mapped"]}


def status_raster(grid: dict, masks: dict, result: dict) -> np.ndarray:
    status = np.zeros(grid["shape"], dtype=np.uint8)
    status[masks["analysed"]] = 7
    status[result["classes"] == change.STABLE] = 1
    status[result["classes"] == change.LOSS] = 2
    status[result["classes"] == change.GAIN] = 3
    status[masks["arable"]] = 4
    status[masks["water"]] = 5
    status[masks["guard"]] = 6
    return status


# ----------------------------------------------------------------------------
# Step 7: cross-checks
# ----------------------------------------------------------------------------
def hansen_on_grid(grid: dict) -> np.ndarray:
    """Loss year (0 none, 1-25 = 2001-2025) of the Hansen pixel that holds each cell centre."""
    with rasterio.open(SOURCE / "hansen-gfc-2025-v1-13-lossyear.tif") as dataset:
        data, transform = dataset.read(1), dataset.transform
    frame = grid["frame"]
    x, y = change.cell_centres(frame)
    transformer = Transformer.from_crs(change.ANALYSIS_CRS, "EPSG:4326", always_xy=True)
    out = np.zeros(grid["shape"], dtype=np.uint8)
    for start in range(0, frame["height"], 256):
        stop = min(start + 256, frame["height"])
        xx, yy = np.meshgrid(x, y[start:stop])
        lon, lat = transformer.transform(xx, yy)
        col = np.floor((lon - transform.c) / transform.a).astype(np.int64)
        row = np.floor((lat - transform.f) / transform.e).astype(np.int64)
        if row.min() < 0 or col.min() < 0 or row.max() >= data.shape[0] or col.max() >= data.shape[1]:
            raise RuntimeError("the forest loss window does not cover the analysis grid")
        out[start:stop] = data[row, col]
    return out


def notices_on_grid(grid: dict) -> tuple[np.ndarray, dict]:
    """Bit flags of the notice groups that cover each cell centre, and counts per work code."""
    with gzip.open(SOURCE / "forest-notices.geojson.gz", "rt", encoding="utf-8") as handle:
        features = json.load(handle)["features"]
    code_group = {code: group for group, codes in NOTICE_GROUPS.items() for code in codes}
    flags = np.zeros(grid["shape"], dtype=np.uint8)
    used, skipped_late, skipped_decision, unknown_codes = {}, 0, 0, {}
    by_group: dict[str, list] = {group: [] for group in NOTICE_GROUPS}
    for feature in features:
        properties = feature["properties"]
        if properties.get("otsus") != "JAH":
            skipped_decision += 1
            continue
        if (properties.get("otsus_kinnitatud_kp") or "")[:10] > NOTICE_UNTIL:
            skipped_late += 1
            continue
        code = properties.get("too_kood")
        group = code_group.get(code)
        if group is None:
            unknown_codes[str(code)] = unknown_codes.get(str(code), 0) + 1
            continue
        used[code] = used.get(code, 0) + 1
        by_group[group].append(feature["geometry"])
    for group, geometries in by_group.items():
        if geometries:
            layer = rasterize([(geometry, 1) for geometry in geometries], out_shape=grid["shape"],
                              transform=grid["transform"], fill=0, dtype="uint8")
            flags |= (layer * NOTICE_BITS[group]).astype(np.uint8)
    summary = {"features_in_snapshot": len(features), "used_by_work_code": dict(sorted(used.items())),
               "skipped_decided_after_window": skipped_late, "skipped_not_approved": skipped_decision,
               "unknown_work_codes": unknown_codes, "decided_until": NOTICE_UNTIL}
    return flags, summary


def cross_check(grid: dict, masks: dict, result: dict) -> dict:
    hansen = hansen_on_grid(grid)
    notice_flags, notice_summary = notices_on_grid(grid)
    woody_compared = masks["woody"] & result["compared"]
    loss = result["classes"] == change.LOSS
    woody_loss = loss & masks["woody"]
    woody_gain = (result["classes"] == change.GAIN) & masks["woody"]
    ha = change.hectares

    hansen_any = np.isin(hansen, [year - 2000 for year in HANSEN_YEARS_ANY])
    hansen_matched = np.isin(hansen, [year - 2000 for year in HANSEN_YEARS_MATCHED])
    rows = []
    for year in range(2019, 2026):
        cells = (hansen == year - 2000) & woody_compared
        rows.append({"loss_year": year, "hansen_loss_ha": r2(ha(cells.sum())),
                     "of_which_mapped_as_loss_ha": r2(ha((cells & loss).sum())),
                     "mapped_share_pct": r2(100 * (cells & loss).sum() / cells.sum()) if cells.sum() else 0.0,
                     "in_matched_period": year in HANSEN_YEARS_MATCHED})
    mapped_ha = float(ha(woody_loss.sum()))
    hansen_matched_ha = float(ha((hansen_matched & woody_compared).sum()))
    location_share = float((woody_loss & hansen_any).sum() / woody_loss.sum()) if woody_loss.sum() else 0.0
    area_difference = (mapped_ha - hansen_matched_ha) / hansen_matched_ha if hansen_matched_ha else float("nan")
    hansen_result = {
        "product": "Global Forest Change 2000-2025 v1.13, loss year", "by_year": rows,
        "mapped_woody_loss_ha": r2(mapped_ha),
        "hansen_loss_ha_matched_years": r2(hansen_matched_ha), "matched_years": list(HANSEN_YEARS_MATCHED),
        # Two different figures: the ratio of the two totals, and the part of the product's loss that is mapped here.
        "mapped_to_hansen_matched_ratio": round(mapped_ha / hansen_matched_ha, 4) if hansen_matched_ha else float("nan"),
        "hansen_matched_mapped_as_loss_ha": r2(ha((hansen_matched & woody_compared & loss).sum())),
        "hansen_matched_mapped_share": (round(float((hansen_matched & woody_compared & loss).sum()
                                                    / (hansen_matched & woody_compared).sum()), 4)
                                        if hansen_matched_ha else float("nan")),
        "hansen_loss_ha_2022_2025": r2(ha((hansen_any & woody_compared).sum())),
        "hansen_loss_ha_2023_2024": r2(ha((np.isin(hansen, [23, 24]) & woody_compared).sum())),
        "mapped_on_hansen_2022_2025_ha": r2(ha((woody_loss & hansen_any).sum())),
        "mapped_on_hansen_2001_2021_ha": r2(ha((woody_loss & (hansen > 0) & (hansen < 22)).sum())),
        "mapped_on_no_hansen_loss_ha": r2(ha((woody_loss & (hansen == 0)).sum())),
        "location_share": round(location_share, 4), "location_share_required": HANSEN_MIN_LOCATION_SHARE,
        "area_difference": round(area_difference, 4), "area_difference_accepted": HANSEN_MAX_AREA_DIFFERENCE,
        "location_ok": bool(location_share >= HANSEN_MIN_LOCATION_SHARE),
        "area_ok": bool(abs(area_difference) <= HANSEN_MAX_AREA_DIFFERENCE),
        # Context for the gain, not a criterion: gain on land where the product has recorded a loss is regrowth.
        "mapped_woody_gain_ha": r2(ha(woody_gain.sum())),
        "gain_on_hansen_2022_2025_ha": r2(ha((woody_gain & hansen_any).sum())),
        "gain_on_hansen_2001_2021_ha": r2(ha((woody_gain & (hansen > 0) & (hansen < 22)).sum())),
        "gain_on_no_hansen_loss_ha": r2(ha((woody_gain & (hansen == 0)).sum())),
    }

    regeneration = (notice_flags & NOTICE_BITS["regeneration_or_clearing"]) > 0
    sanitary = (notice_flags & NOTICE_BITS["sanitary"]) > 0
    tending = (notice_flags & NOTICE_BITS["tending_or_other"]) > 0
    total = woody_loss.sum()
    in_regeneration = woody_loss & regeneration
    in_sanitary = woody_loss & sanitary & ~regeneration
    in_tending = woody_loss & tending & ~regeneration & ~sanitary
    in_none = woody_loss & (notice_flags == 0)
    share = float((in_regeneration.sum() + in_sanitary.sum()) / total) if total else 0.0
    notice_result = {
        "register": "Forest register, forest notices (metsateatised)", **notice_summary,
        "mapped_woody_loss_ha": r2(ha(total)),
        "in_regeneration_or_clearing_notice_ha": r2(ha(in_regeneration.sum())),
        "in_sanitary_notice_only_ha": r2(ha(in_sanitary.sum())),
        "in_tending_or_other_notice_only_ha": r2(ha(in_tending.sum())),
        "in_no_notice_ha": r2(ha(in_none.sum())),
        "share_in_regeneration_clearing_or_sanitary": round(share, 4), "share_required": NOTICE_MIN_SHARE,
        "notice_area_regeneration_or_clearing_on_compared_woody_ha": r2(ha((regeneration & woody_compared).sum())),
        "share_ok": bool(share >= NOTICE_MIN_SHARE),
    }
    return {"hansen": hansen, "notice_flags": notice_flags, "hansen_result": hansen_result,
            "notice_result": notice_result}


# ----------------------------------------------------------------------------
# Steps 8-9: tables, patches, rasters
# ----------------------------------------------------------------------------
def summarise(grid: dict, masks: dict, scenes: dict, result: dict, checks: dict) -> dict:
    ha = change.hectares
    inside = grid["municipality"]
    classes, compared = result["classes"], result["compared"]
    loss, gain = classes == change.LOSS, classes == change.GAIN
    woody = masks["woody"]

    def area_row(selection: np.ndarray) -> dict:
        analysed = selection & masks["analysed"]
        compared_here = selection & compared
        row = {
            "area_ha": r2(ha((selection & inside).sum())),
            "arable_masked_ha": r2(ha((selection & masks["arable"]).sum())),
            "water_masked_ha": r2(ha((selection & masks["water"]).sum())),
            "guard_masked_ha": r2(ha((selection & masks["guard"]).sum())),
            "analysed_ha": r2(ha(analysed.sum())),
            "no_data_ha": r2(ha((analysed & ~compared).sum())),
            "compared_ha": r2(ha(compared_here.sum())),
            "loss_ha": r2(ha((selection & loss).sum())),
            "gain_ha": r2(ha((selection & gain).sum())),
            "woody_loss_ha": r2(ha((selection & loss & woody).sum())),
            "woody_gain_ha": r2(ha((selection & gain & woody).sum())),
        }
        row["net_ha"] = r2(row["gain_ha"] - row["loss_ha"])
        row["loss_pct_of_compared"] = r2(100 * row["loss_ha"] / row["compared_ha"]) if row["compared_ha"] else 0.0
        row["gain_pct_of_compared"] = r2(100 * row["gain_ha"] / row["compared_ha"]) if row["compared_ha"] else 0.0
        return row

    total = area_row(inside)
    settlement_rows = []
    for unit in grid["units"]:
        selection = (grid["unit_grid"] == unit["index"]) & inside
        settlement_rows.append({"ehak_code": unit["ehak_code"], "settlement": unit["name"], "type": unit["type"],
                                **area_row(selection)})
    unassigned = inside & (grid["unit_grid"] == 0)

    landcover_rows = []
    for code, label in change.LANDCOVER.items():
        selection = (masks["landcover"] == code) & inside
        row = area_row(selection)
        landcover_rows.append({"class_code": code, "land_cover": label,
                               "role": ("masked" if code in change.LC_ARABLE + change.LC_WATER else
                                        "woody" if code in change.LC_WOODY else "other analysed land"),
                               **{key: row[key] for key in ("area_ha", "guard_masked_ha", "analysed_ha", "no_data_ha",
                                                            "compared_ha", "loss_ha", "gain_ha", "net_ha",
                                                            "loss_pct_of_compared", "gain_pct_of_compared")}})

    sensitivity_rows = []
    for k, variant in result["variants"].items():
        raw, mapped = variant["raw"], variant["mapped"]
        sensitivity_rows.append({
            "k": k, "canonical": k == change.THRESHOLD_K,
            "loss_threshold_ndvi": round(result["centre"] - k * result["sigma"], 4),
            "gain_threshold_ndvi": round(result["centre"] + k * result["sigma"], 4),
            "loss_ha": r2(ha((mapped == change.LOSS).sum())), "gain_ha": r2(ha((mapped == change.GAIN).sum())),
            "woody_loss_ha": r2(ha(((mapped == change.LOSS) & woody).sum())),
            "woody_gain_ha": r2(ha(((mapped == change.GAIN) & woody).sum())),
            "loss_ha_before_minimum_patch": r2(ha((raw == change.LOSS).sum())),
            "gain_ha_before_minimum_patch": r2(ha((raw == change.GAIN).sum())),
        })

    year_rows = []
    for year in (YEAR_A, YEAR_B):
        block = scenes["years"][year]
        analysed = masks["analysed"]
        enough = np.isfinite(block["ndvi"]) & analysed
        year_rows.append({
            "year": year, "scenes": block["scenes"],
            "analysed_land_with_enough_clear_data_pct": r2(100 * enough.sum() / analysed.sum()),
            "median_clear_observations": float(np.median(block["count"][analysed])),
            "median_ndvi_analysed_land": round(float(np.median(block["ndvi"][enough])), 4),
            "median_ndvi_woody": round(float(np.median(block["ndvi"][enough & woody])), 4),
            # Clear-class observations on analysed land that have no NDVI because red + nir is below MIN_BAND_SUM,
            # and the cells that are no data only because of them.
            "low_reflectance_excluded_observations": int(block["undefined_count"][analysed].sum()),
            "low_reflectance_excluded_observations_municipality": int(block["undefined_count"][inside].sum()),
            "low_reflectance_excluded_observations_on_masked_water": int(block["undefined_count"][masks["water"]].sum()),
            "cells_no_data_only_by_low_reflectance_rule": int((
                analysed & (block["count"] < change.MIN_CLEAR_OBSERVATIONS)
                & (block["count"] + block["undefined_count"] >= change.MIN_CLEAR_OBSERVATIONS)).sum()),
        })
    return {"total": total, "settlement_rows": settlement_rows, "landcover_rows": landcover_rows,
            "sensitivity_rows": sensitivity_rows, "year_rows": year_rows,
            "unassigned_cells": int(unassigned.sum())}


def build_patches(grid: dict, masks: dict, scenes: dict, result: dict, checks: dict) -> list[dict]:
    """One polygon per mapped loss or gain patch, with its measurements."""
    to_wgs = Transformer.from_crs(change.ANALYSIS_CRS, "EPSG:4326", always_xy=True)
    a, b = scenes["years"][YEAR_A]["ndvi"], scenes["years"][YEAR_B]["ndvi"]
    unit_names = {unit["index"]: unit["name"] for unit in grid["units"]}
    hansen_any = np.isin(checks["hansen"], [year - 2000 for year in HANSEN_YEARS_ANY])
    notice_any = (checks["notice_flags"] & (NOTICE_BITS["regeneration_or_clearing"] | NOTICE_BITS["sanitary"])) > 0
    patches = []
    for value, kind in ((change.LOSS, "loss"), (change.GAIN, "gain")):
        labels, sizes = change.label_patches(result["classes"] == value)
        count = len(sizes) - 1
        if count == 0:
            continue
        flat = labels.ravel()
        member = flat > 0

        def total(values: np.ndarray) -> np.ndarray:
            return np.bincount(flat[member], weights=values.ravel()[member].astype(np.float64), minlength=count + 1)

        sum_d, sum_a, sum_b = total(result["difference"]), total(a), total(b)
        woody_cells = total(masks["woody"])
        hansen_cells, notice_cells = total(hansen_any), total(notice_any)
        land = np.zeros((count + 1, len(change.LANDCOVER)), dtype=np.int64)
        np.add.at(land, (flat[member], masks["landcover"].ravel()[member]), 1)
        units = np.zeros((count + 1, len(grid["units"]) + 1), dtype=np.int64)
        np.add.at(units, (flat[member], grid["unit_grid"].ravel()[member]), 1)

        geometries: dict[int, list] = {}
        for geometry, label in shapes(labels.astype(np.int32), mask=labels > 0,
                                      connectivity=change.PATCH_CONNECTIVITY, transform=grid["transform"]):
            geometries.setdefault(int(label), []).append(shape(geometry))
        for label in range(1, count + 1):
            polygon = shapely.union_all(geometries[label]) if len(geometries[label]) > 1 else geometries[label][0]
            if not polygon.is_valid:
                polygon = shapely.make_valid(polygon)
            cells = int(sizes[label])
            if abs(polygon.area - cells * change.CELL_M ** 2) > 1e-3:
                raise RuntimeError(f"{kind} patch {label}: polygon area {polygon.area} != {cells} cells")
            centroid = polygon.centroid
            patches.append({
                "kind": kind, "cells": cells, "area_ha": r2(change.hectares(cells)),
                "ndvi_change": round(float(sum_d[label] / cells), 3),
                f"ndvi_{YEAR_A}": round(float(sum_a[label] / cells), 3),
                f"ndvi_{YEAR_B}": round(float(sum_b[label] / cells), 3),
                "land_cover": change.LANDCOVER[int(land[label].argmax())].split(" (")[0],
                "woody_share_pct": round(100 * float(woody_cells[label]) / cells, 1),
                "_woody_cells": int(round(float(woody_cells[label]))),
                "settlement": unit_names.get(int(units[label].argmax()), ""),
                "hansen_loss_2022_2025_share_pct": round(100 * float(hansen_cells[label]) / cells, 1),
                "forest_notice_share_pct": round(100 * float(notice_cells[label]) / cells, 1),
                "x_3301": round(centroid.x, 1), "y_3301": round(centroid.y, 1),
                "_geometry": polygon,
            })
    patches.sort(key=lambda p: (p["kind"] != "loss", -p["cells"], -p["y_3301"], p["x_3301"]))
    counters = {"loss": 0, "gain": 0}
    for patch in patches:
        counters[patch["kind"]] += 1
        patch["id"] = f"{'L' if patch['kind'] == 'loss' else 'G'}{counters[patch['kind']]:04d}"
        geometry = shapely.set_precision(reproject(patch.pop("_geometry"), to_wgs), 1e-7)
        if not geometry.is_valid:
            geometry = shapely.make_valid(geometry)
        patch["_wgs"] = geometry
    return patches


def patch_size_rows(patches: list[dict]) -> list[dict]:
    """Hectares and patch counts when only patches of at least a given size are kept."""
    rows = []
    for minimum_ha in PATCH_SIZE_OPTIONS_HA:
        row = {"min_patch_ha": minimum_ha, "canonical": minimum_ha == change.MIN_PATCH_PIXELS / 100}
        for kind in ("loss", "gain"):
            kept = [patch for patch in patches if patch["kind"] == kind and patch["area_ha"] >= minimum_ha]
            row[f"{kind}_patches"] = len(kept)
            row[f"{kind}_ha"] = r2(change.hectares(sum(patch["cells"] for patch in kept)))
            row[f"woody_{kind}_ha"] = r2(change.hectares(sum(patch["_woody_cells"] for patch in kept)))
        row["net_ha"] = r2(row["gain_ha"] - row["loss_ha"])
        rows.append(row)
    return rows


def export(grid: dict, masks: dict, scenes: dict, result: dict, checks: dict, summary: dict,
           patches: list[dict]) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    to_wgs = Transformer.from_crs(change.ANALYSIS_CRS, "EPSG:4326", always_xy=True)

    # Vector patches (EPSG:4326, RFC 7946 lon/lat order).
    features = [{"type": "Feature", "id": patch["id"],
                 "properties": {key: value for key, value in patch.items() if not key.startswith("_")},
                 "geometry": json.loads(shapely.to_geojson(patch["_wgs"]))} for patch in patches]
    (OUT / "change-patches.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "name": "change-patches", "features": features},
                   ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    # Settlement units with their table row (simplified by 5 m for the web map).
    by_code = {row["ehak_code"]: row for row in summary["settlement_rows"]}
    unit_features = []
    for unit in grid["units"]:
        geometry = shapely.make_valid(shapely.simplify(unit["geometry"], 5.0))
        geometry = shapely.set_precision(reproject(geometry, to_wgs), 1e-6)
        unit_features.append({"type": "Feature", "id": unit["ehak_code"], "properties": by_code[unit["ehak_code"]],
                              "geometry": json.loads(shapely.to_geojson(shapely.make_valid(geometry)))})
    (OUT / "settlements.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "name": "settlements", "features": unit_features},
                   ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    # Status raster on the analysis grid.
    status = status_raster(grid, masks, result)
    profile = {"driver": "GTiff", "height": grid["shape"][0], "width": grid["shape"][1], "count": 1,
               "dtype": "uint8", "crs": change.ANALYSIS_CRS, "transform": grid["transform"], "nodata": 0,
               "compress": "deflate", "zlevel": 9, "tiled": True, "blockxsize": 512, "blockysize": 512}
    with rasterio.open(OUT / "change-status-10m.tif", "w", **profile) as dataset:
        dataset.write(status, 1)
        dataset.update_tags(classes=json.dumps(STATUS), years=f"{YEAR_A}-{YEAR_B}")

    # NDVI difference of all land in the municipality at 20 m: mean of the four 10 m cells, x 100 as int8.
    with np.errstate(invalid="ignore"):
        blocks = np.where(grid["municipality"], result["difference"], np.nan)
        blocks = blocks.reshape(grid["shape"][0] // 2, 2, grid["shape"][1] // 2, 2).transpose(0, 2, 1, 3).reshape(
            grid["shape"][0] // 2, grid["shape"][1] // 2, 4)
        valid = np.isfinite(blocks)
        mean = np.where(valid, blocks, 0).sum(axis=2) / np.maximum(valid.sum(axis=2), 1)
    coarse = np.where(valid.any(axis=2), np.clip(np.rint(mean * 100), -127, 127), -128).astype(np.int8)
    coarse_profile = profile | {"height": coarse.shape[0], "width": coarse.shape[1], "dtype": "int8", "nodata": -128,
                                "transform": from_origin(grid["frame"]["west"], grid["frame"]["north"],
                                                         OVERVIEW_CELL_M, OVERVIEW_CELL_M),
                                "blockxsize": 256, "blockysize": 256}
    with rasterio.open(OUT / "ndvi-difference-20m.tif", "w", **coarse_profile) as dataset:
        dataset.write(coarse, 1)
        dataset.update_tags(units="NDVI difference x 100", years=f"{YEAR_B} minus {YEAR_A}")

    # Web overviews in EPSG:3857: nearest analysis cell under every overview pixel centre.
    overview = web_overviews(grid, status, result)

    # Tables.
    area_columns = ["area_ha", "arable_masked_ha", "water_masked_ha", "guard_masked_ha", "analysed_ha", "no_data_ha",
                    "compared_ha", "loss_ha", "gain_ha", "net_ha", "woody_loss_ha", "woody_gain_ha",
                    "loss_pct_of_compared", "gain_pct_of_compared"]
    write_csv(OUT / "change-by-settlement.csv", ["ehak_code", "settlement", "type", *area_columns],
              summary["settlement_rows"])
    write_csv(OUT / "change-by-land-cover.csv",
              ["class_code", "land_cover", "role", "area_ha", "guard_masked_ha", "analysed_ha", "no_data_ha",
               "compared_ha", "loss_ha", "gain_ha", "net_ha", "loss_pct_of_compared", "gain_pct_of_compared"],
              summary["landcover_rows"])
    write_csv(OUT / "threshold-sensitivity.csv",
              ["k", "canonical", "loss_threshold_ndvi", "gain_threshold_ndvi", "loss_ha", "gain_ha", "woody_loss_ha",
               "woody_gain_ha", "loss_ha_before_minimum_patch", "gain_ha_before_minimum_patch"],
              summary["sensitivity_rows"])
    write_csv(OUT / "minimum-patch-sensitivity.csv",
              ["min_patch_ha", "canonical", "loss_patches", "loss_ha", "gain_patches", "gain_ha", "net_ha",
               "woody_loss_ha", "woody_gain_ha"],
              summary["patch_size_rows"])
    write_csv(OUT / "scenes.csv",
              ["year", "scene_id", "date", "platform", "processing_baseline", "tile", "tile_cloud_cover_pct",
               "clear_share_municipality_pct", "clear_share_analysed_land_pct", "low_reflectance_excluded_cells",
               "declared_scale", "declared_offset",
               "offset_already_applied", "applied_scale", "applied_offset", "product_uri"], scenes["scene_rows"])
    write_csv(OUT / "forest-loss-cross-check.csv",
              ["loss_year", "hansen_loss_ha", "of_which_mapped_as_loss_ha", "mapped_share_pct", "in_matched_period"],
              checks["hansen_result"]["by_year"])
    return {"status": status, "overview": overview}


def image_extent(west: float, north: float, step: float, width: int, height: int) -> tuple[float, float, float, float]:
    """West, south, east, north of an image of width x height pixels of `step` metres from its upper-left corner.

    The image is a whole number of pixels, so it reaches a little past the frame; an overlay must be placed on this
    extent, not on the frame, or it is stretched and drifts towards its far edges.
    """
    return west, north - height * step, west + width * step, north


def web_overviews(grid: dict, status: np.ndarray, result: dict) -> dict:
    frame = grid["frame"]
    to_mercator = Transformer.from_crs(change.ANALYSIS_CRS, "EPSG:3857", always_xy=True)
    to_analysis = Transformer.from_crs("EPSG:3857", change.ANALYSIS_CRS, always_xy=True)
    to_wgs = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    edge = shapely.box(frame["west"], frame["south"], frame["east"], frame["north"]).segmentize(500)
    west, south, east, north = reproject(edge, to_mercator).bounds
    scale = (north - south) / (frame["north"] - frame["south"])           # Mercator metres per ground metre

    def lon_lat_corners(extent: tuple[float, float, float, float]) -> list[list[float]]:
        left, bottom, right, top = extent
        corners = [to_wgs.transform(x, y) for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))]
        return [[round(lon, 7), round(lat, 7)] for lon, lat in corners]

    def sample(cell_m: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[list[float]]]:
        step = cell_m * scale
        width, height = int(np.ceil((east - west) / step)), int(np.ceil((north - south) / step))
        xs = west + (np.arange(width) + 0.5) * step
        ys = north - (np.arange(height) + 0.5) * step
        rows = np.empty((height, width), dtype=np.int32)
        cols = np.empty((height, width), dtype=np.int32)
        inside = np.empty((height, width), dtype=bool)
        for start in range(0, height, 256):
            stop = min(start + 256, height)
            xx, yy = np.meshgrid(xs, ys[start:stop])
            x, y = to_analysis.transform(xx, yy)
            row, col, ok = change.nearest_source_index(x, y, frame["west"], frame["north"], frame["cell_m"],
                                                       grid["shape"])
            rows[start:stop], cols[start:stop], inside[start:stop] = np.clip(row, 0, grid["shape"][0] - 1), \
                np.clip(col, 0, grid["shape"][1] - 1), ok
        return rows, cols, inside, lon_lat_corners(image_extent(west, north, step, width, height))

    coordinates = lon_lat_corners((west, south, east, north))           # the frame, for the first view of the map

    rows, cols, inside, status_coordinates = sample(frame["cell_m"])
    status_web = np.where(inside, status[rows, cols], 0).astype(np.uint8)
    write_png(OUT / "change-status-web.png", status_web, records.STATUS_PALETTE)

    rows, cols, inside, difference_coordinates = sample(OVERVIEW_CELL_M)
    difference = result["difference"][rows, cols]
    binned = (np.digitize(difference, DIFFERENCE_BINS) + 1).astype(np.uint8)      # 1..9
    binned[~np.isfinite(difference) | ~inside | ~grid["municipality"][rows, cols]] = 0
    write_png(OUT / "ndvi-difference-web.png", binned, records.DIFFERENCE_PALETTE)
    return {"coordinates": coordinates, "status_coordinates": status_coordinates,
            "difference_coordinates": difference_coordinates, "status_shape": list(status_web.shape),
            "difference_shape": list(binned.shape)}


# ----------------------------------------------------------------------------
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("rasterio").setLevel(logging.WARNING)
    started = datetime.datetime.now(datetime.timezone.utc)
    run_id = started.strftime("run-%Y%m%d-%H%M%S")
    project = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))

    log.info("step 1-2: grid, land cover, masks")
    grid = build_grid()
    masks = mask_land(grid)
    log.info("step 3-4: scenes and yearly composites")
    scenes = load_scenes(grid, masks)
    log.info("step 5-6: difference, threshold, classes")
    result = classify(grid, masks, scenes)
    log.info("step 7: cross-checks")
    checks = cross_check(grid, masks, result)
    log.info("step 8-9: tables, patches, rasters")
    summary = summarise(grid, masks, scenes, result, checks)
    patches = build_patches(grid, masks, scenes, result, checks)
    summary["patch_size_rows"] = patch_size_rows(patches)
    exported = export(grid, masks, scenes, result, checks, summary, patches)

    facts = records.collect_facts(project, grid, masks, scenes, result, checks, summary, patches, exported, {
        "year_a": YEAR_A, "year_b": YEAR_B, "guard_pixels": GUARD_PIXELS, "sensitivity_k": list(SENSITIVITY_K),
        "status_classes": STATUS, "notice_groups": {k: list(v) for k, v in NOTICE_GROUPS.items()},
        "difference_bins": list(DIFFERENCE_BINS), "overview_cell_m": OVERVIEW_CELL_M,
        "patch_size_options_ha": list(PATCH_SIZE_OPTIONS_HA), "season_window": list(SEASON_WINDOW),
    })
    completed = datetime.datetime.now(datetime.timezone.utc)
    log.info("step 10: validation, findings, dashboard, run record")
    report = records.validate(project, facts, ROOT, run_id)
    records.write_findings_artifact(project, facts, report, ROOT)
    records.render_dashboard(project, facts, report, ROOT, started, completed)
    records.write_delivery_evidence(project, ROOT)
    records.finalize_run(project, report, ROOT, started, completed, {
        "python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
        "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__, "pyproj": pyproj.__version__,
        "proj": pyproj.proj_version_str, "shapely": shapely.__version__, "geos": shapely.geos_version_string,
        "pyyaml": yaml.__version__, "openmapstack": records.openmapstack_version(),
    })
    records.update_readme(facts, ROOT)
    total = summary["total"]
    log.info("done %s: loss %.1f ha, gain %.1f ha on %.0f ha compared; status %s", run_id, total["loss_ha"],
             total["gain_ha"], total["compared_ha"], report["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
