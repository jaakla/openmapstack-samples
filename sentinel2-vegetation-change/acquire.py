"""Acquire and pin every source of the vegetation change sample.

Run once, with network access:

    python acquire.py

It writes data/source/ (boundary, settlement units, the rasterised land cover
extract, the forest notices, the forest loss window and the list of pinned
Sentinel-2 scenes) and data/source/acquisition.json, the record of what was
asked and what came back. pipeline.py never calls a service except to read the
pinned Sentinel-2 windows, whose pixels it checks against the hashes recorded
here.
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import logging
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import from_bounds
from shapely.geometry import box, mapping, shape

import change
import imagery

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
log = logging.getLogger("acquire")

MUNICIPALITY = "Elva vald"
YEARS = (2022, 2025)
SEASON = ("06-01", "08-31")                 # the same window in both years
MIN_SCENE_CLEAR_SHARE = 0.60                # of the municipality, by the scene classification
SCENES_PER_MONTH = 2                        # the clearest scenes of each month, on different dates

WFS = "https://gsavalik.envir.ee/geoserver/ows"
WFS_PAGE = 5000
# Land cover layers of the Estonian Topographic Database, in burn order: a later
# layer overwrites an earlier one where polygons overlap.
ETAK_LAYERS = [
    ("etak:e_301_muu_kolvik_a", None, 8),
    ("etak:e_302_ou_a", None, 7),
    ("etak:e_304_lage_a", None, 4),
    ("etak:e_306_margala_a", None, 5),
    ("etak:e_307_turbavali_a", None, 6),
    ("etak:e_305_puittaimestik_a", {10: 2, 30: 3}, 3),     # tyyp 10 forest, 30 shrub; any other type as shrub
    ("etak:e_303_haritav_maa_a", None, 1),
    ("etak:e_203_vooluveekogu_a", None, 10),
    ("etak:e_202_seisuveekogu_a", None, 9),
]
NOTICE_LAYERS = ("metsaregister:teatis", "metsaregister:teatis_arhiiv")
NOTICE_FROM = "2021-06-01"                  # 12 months before the first summer window opens
NOTICE_FIELDS = ("sys_id", "teatise_nr", "too_kood", "pindala", "otsus", "otsus_kinnitatud_kp")

HANSEN_VERSION = "GFC-2025-v1.13"
HANSEN_URL = ("https://storage.googleapis.com/earthenginepartners-hansen/"
              f"{HANSEN_VERSION}/Hansen_{HANSEN_VERSION}_lossyear_60N_020E.tif")


def reproject(geometry, transformer):
    """Reproject a shapely geometry with a pyproj transformer (x, y order)."""
    return shapely.transform(geometry, lambda xy: np.column_stack(transformer.transform(xy[:, 0], xy[:, 1])))


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def http_get(url: str, timeout: int = 300) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "openmapstack-sample"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def wfs_url(type_name: str, **parameters) -> str:
    query = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": type_name,
             "outputFormat": "application/json", "srsName": "EPSG:3301", **parameters}
    return WFS + "?" + urllib.parse.urlencode(query)


def wfs_pages(type_name: str, sort_by: str, **parameters) -> tuple[list[dict], dict]:
    """All features of a request, paged by startIndex until returned equals matched."""
    features, hashes, matched, start = [], [], None, 0
    while True:
        url = wfs_url(type_name, sortBy=sort_by, count=WFS_PAGE, startIndex=start, **parameters)
        raw = http_get(url)
        page = json.loads(raw)
        hashes.append(sha256_bytes(raw))
        matched = page.get("numberMatched", page.get("totalFeatures"))
        features.extend(page["features"])
        if not page["features"] or len(features) >= matched:
            break
        start += len(page["features"])
    record = {"type_name": type_name, "matched": matched, "returned": len(features), "page_size": WFS_PAGE,
              "pages": len(hashes), "response_sha256": hashes, "retrieved_at": now(),
              "request": wfs_url(type_name, sortBy=sort_by, count=WFS_PAGE, startIndex=0, **parameters)}
    if matched != len(features):
        raise RuntimeError(f"{type_name}: matched {matched}, returned {len(features)}")
    return features, record


def acquire_boundary() -> tuple[object, dict, dict]:
    """The municipality and its settlement units, as served (EPSG:3301)."""
    records = {}
    for name, layer, cql in (
        ("boundary", "ehak:omavalitsuste_piirid", f"omavalitsus='{MUNICIPALITY}'"),
        ("settlements", "ehak:asustusyksuste_piirid", f"omavalitsus='{MUNICIPALITY}'"),
    ):
        url = wfs_url(layer, CQL_FILTER=cql, sortBy="ehak_kood")
        raw = http_get(url)
        page = json.loads(raw)
        path = SOURCE / f"elva-{name}.geojson"
        path.write_bytes(raw)
        records[name] = {"file": path.name, "type_name": layer, "filter": cql, "request": url,
                         "matched": page["numberMatched"], "returned": len(page["features"]),
                         "sha256": sha256_bytes(raw), "size_bytes": len(raw), "retrieved_at": now()}
        if page["numberMatched"] != len(page["features"]):
            raise RuntimeError(f"{layer}: incomplete response")
    boundary = json.loads((SOURCE / "elva-boundary.geojson").read_text(encoding="utf-8"))
    if len(boundary["features"]) != 1:
        raise RuntimeError("expected exactly one municipality")
    polygon = shape(boundary["features"][0]["geometry"])
    frame = change.grid_frame(polygon.bounds)
    return polygon, frame, records


def acquire_landcover(frame: dict) -> dict:
    """Rasterise the topographic land cover polygons to the 10 m analysis grid.

    The polygons themselves are about 45 MB of GeoJSON as served, so the repository keeps
    this class grid: a cell takes the class of the polygon that covers its
    centre. The record lists, per layer, the request, the number of features
    and the hash of every response page.
    """
    transform = from_origin(frame["west"], frame["north"], frame["cell_m"], frame["cell_m"])
    shape_out = (frame["height"], frame["width"])
    grid = np.zeros(shape_out, dtype=np.uint8)
    covered = np.zeros(shape_out, dtype=np.uint8)
    bbox = f"{frame['west']},{frame['south']},{frame['east']},{frame['north']},EPSG:3301"
    layers = []
    for type_name, by_type, default_class in ETAK_LAYERS:
        fields = "etak_id,tyyp,tyyp_tekst,shape" if by_type else "etak_id,shape"
        features, record = wfs_pages(type_name, "etak_id", bbox=bbox, propertyName=fields)
        shapes, types = [], {}
        for feature in features:
            value = default_class
            if by_type:
                kind = feature["properties"].get("tyyp")
                value = by_type.get(kind, default_class)
                label = f"{kind} {feature['properties'].get('tyyp_tekst')}"
                types[label] = types.get(label, 0) + 1
            shapes.append((feature["geometry"], value))
        if shapes:
            layer = rasterize(shapes, out_shape=shape_out, transform=transform, fill=0, dtype="uint8")
            covered += (layer > 0)
            grid[layer > 0] = layer[layer > 0]
        record.update({"class": default_class, "types": types or None})
        layers.append(record)
        log.info("%s: %d features", type_name, record["returned"])
    path = SOURCE / "etak-landcover-10m.tif"
    profile = {"driver": "GTiff", "height": shape_out[0], "width": shape_out[1], "count": 1, "dtype": "uint8",
               "crs": "EPSG:3301", "transform": transform, "compress": "deflate", "predictor": 1, "zlevel": 9,
               "tiled": True, "blockxsize": 512, "blockysize": 512}
    with rasterio.open(path, "w", **profile) as dataset:
        dataset.write(grid, 1)
        dataset.update_tags(classes=json.dumps(change.LANDCOVER), source="Estonian Topographic Database (ETAK)")
    return {"file": path.name, "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
            "retrieved_at": now(), "bbox": bbox, "layers": layers,
            "cells_in_more_than_one_layer": int((covered > 1).sum()),
            "cells": {str(code): int((grid == code).sum()) for code in sorted(change.LANDCOVER)}}


def acquire_notices(frame: dict) -> dict:
    """Forest notices decided from NOTICE_FROM on that touch the frame, gzipped GeoJSON."""
    bbox = f"{frame['west']},{frame['south']},{frame['east']},{frame['north']}"
    cql = f"BBOX(shape,{bbox},'EPSG:3301') AND otsus_kinnitatud_kp >= '{NOTICE_FROM}T00:00:00Z'"
    features, layers = [], []
    for type_name in NOTICE_LAYERS:
        rows, record = wfs_pages(type_name, "sys_id", CQL_FILTER=cql,
                                 propertyName=",".join(NOTICE_FIELDS) + ",shape")
        for row in rows:
            properties = {field: row["properties"].get(field) for field in NOTICE_FIELDS}
            properties["layer"] = type_name.split(":")[1]
            features.append({"type": "Feature", "properties": properties, "geometry": row["geometry"]})
        layers.append(record)
        log.info("%s: %d notices", type_name, record["returned"])
    collection = {"type": "FeatureCollection", "name": "forest-notices",
                  "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3301"}},
                  "features": features}
    payload = json.dumps(collection, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path = SOURCE / "forest-notices.geojson.gz"
    with open(path, "wb") as handle, gzip.GzipFile(fileobj=handle, mode="wb", mtime=0, compresslevel=9) as zipped:
        zipped.write(payload)
    return {"file": path.name, "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
            "retrieved_at": now(), "filter": cql, "layers": layers, "returned": len(features),
            "matched": sum(layer["matched"] for layer in layers)}


def acquire_hansen(frame: dict) -> dict:
    """The loss-year window of the Global Forest Change tile, in its own 0.00025 degree grid."""
    to_wgs = Transformer.from_crs(3301, 4326, always_xy=True)
    ring = box(frame["west"], frame["south"], frame["east"], frame["north"]).segmentize(1000)
    lon0, lat0, lon1, lat1 = reproject(ring, to_wgs).bounds
    with rasterio.Env(**imagery.GDAL_ENV), rasterio.open(HANSEN_URL) as dataset:
        window = from_bounds(lon0 - 0.002, lat0 - 0.002, lon1 + 0.002, lat1 + 0.002, dataset.transform)
        window = window.round_offsets().round_lengths()
        data = dataset.read(1, window=window)
        transform = dataset.window_transform(window)
        crs = dataset.crs
    path = SOURCE / "hansen-gfc-2025-v1-13-lossyear.tif"
    profile = {"driver": "GTiff", "height": data.shape[0], "width": data.shape[1], "count": 1, "dtype": "uint8",
               "crs": crs, "transform": transform, "compress": "deflate", "zlevel": 9}
    with rasterio.open(path, "w", **profile) as dataset:
        dataset.write(data, 1)
    request = urllib.request.Request(HANSEN_URL, method="HEAD", headers={"User-Agent": "openmapstack-sample"})
    with urllib.request.urlopen(request, timeout=60) as response:
        headers = {key.lower(): value for key, value in response.headers.items()}
    return {"file": path.name, "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
            "retrieved_at": now(), "url": HANSEN_URL, "version": HANSEN_VERSION,
            "window": {"col_off": int(window.col_off), "row_off": int(window.row_off),
                       "width": int(window.width), "height": int(window.height)},
            "pixels_sha256": imagery.array_sha256(data),
            "remote_etag": headers.get("etag"), "remote_last_modified": headers.get("last-modified"),
            "remote_size_bytes": int(headers.get("content-length", 0)),
            "loss_years_present": sorted(int(v) + 2000 for v in np.unique(data) if v > 0)}


def acquire_scenes(polygon, frame: dict) -> dict:
    """Search the catalogue, measure every scene's clear share, select and pin."""
    to_utm = Transformer.from_crs(3301, 32635, always_xy=True)
    to_wgs = Transformer.from_crs(3301, 4326, always_xy=True)
    frame_box = box(frame["west"], frame["south"], frame["east"], frame["north"]).segmentize(500)
    utm_bounds = reproject(frame_box, to_utm).bounds
    polygon_utm = reproject(polygon.segmentize(100), to_utm)
    search_geometry = mapping(reproject(frame_box, to_wgs))

    header = {"schema": "sentinel2-scene-pins/v1", "stac_api": imagery.STAC_API, "collection": imagery.COLLECTION,
              "searched_at": now(), "season": list(SEASON),
              "selection_rule": (f"Scenes of {SEASON[0]} to {SEASON[1]} that touch the frame; clear share = share of "
                                 f"the municipality's 20 m cells in scene classification classes {list(change.SCL_CLEAR)}; "
                                 f"scenes below {MIN_SCENE_CLEAR_SHARE:.0%} are left out; of the rest, the "
                                 f"{SCENES_PER_MONTH} clearest of each calendar month on different dates."),
              "frame_utm_bounds": [round(v, 3) for v in utm_bounds], "native_crs": "EPSG:32635"}
    records = {}
    municipality_mask = None
    for year in YEARS:
        body = {"collections": [imagery.COLLECTION], "intersects": search_geometry, "limit": 100,
                "datetime": f"{year}-{SEASON[0]}T00:00:00Z/{year}-{SEASON[1]}T23:59:59Z"}
        items = sorted(imagery.stac_search(body), key=lambda item: (item["properties"]["datetime"], item["id"]))
        candidates = []
        for item in items:
            properties = item["properties"]
            if properties.get("proj:code", properties.get("proj:epsg")) not in ("EPSG:32635", 32635):
                raise RuntimeError(f"{item['id']}: unexpected projection")
            scl_href = item["assets"]["scl"]["href"]
            with rasterio.Env(**imagery.GDAL_ENV), rasterio.open(scl_href) as dataset:
                origin = (dataset.transform.c, dataset.transform.f, dataset.transform.a)
            window20 = imagery.window_for(utm_bounds, origin[0], origin[1], origin[2], align=1)
            scl, info = imagery.read_window(scl_href, window20)
            if municipality_mask is None:
                transform20 = from_origin(origin[0] + window20["col_off"] * origin[2],
                                          origin[1] - window20["row_off"] * origin[2], origin[2], origin[2])
                municipality_mask = rasterize([(polygon_utm, 1)], out_shape=scl.shape, transform=transform20,
                                              dtype="uint8").astype(bool)
                grid_reference = (origin, window20)
            if (origin, window20) != grid_reference:
                raise RuntimeError(f"{item['id']}: the scene is not on the tile grid of the other scenes")
            inside = scl[municipality_mask]
            clear_share = float(np.isin(inside, change.SCL_CLEAR).mean())
            candidates.append({
                "id": item["id"], "datetime": properties["datetime"], "platform": properties.get("platform"),
                "tile": properties.get("grid:code"), "product_uri": properties.get("s2:product_uri"),
                "processing_baseline": properties.get("s2:processing_baseline"),
                "tile_cloud_cover_pct": round(float(properties.get("eo:cloud_cover", float("nan"))), 2),
                "municipality_clear_share": round(clear_share, 4),     # rounded for the record only
                "_clear_share": clear_share,
                "municipality_no_data_share": round(float((inside == 0).mean()), 4),
                "_item": item, "_scl": scl, "_window20": window20, "_origin20": origin,
            })
            log.info("%s clear %.3f", item["id"], clear_share)

        chosen, dates_used = [], set()
        for month in sorted({c["datetime"][5:7] for c in candidates}):
            # Eligibility and rank use the measured share, not the rounded one written to the record.
            month_rows = sorted((c for c in candidates if c["datetime"][5:7] == month
                                 and c["_clear_share"] >= MIN_SCENE_CLEAR_SHARE),
                                key=lambda c: (-c["_clear_share"], c["id"]))
            taken = 0
            for row in month_rows:
                if taken == SCENES_PER_MONTH:
                    break
                if row["datetime"][:10] in dates_used:
                    continue
                dates_used.add(row["datetime"][:10])
                chosen.append(row)
                taken += 1
        chosen.sort(key=lambda c: c["datetime"])

        scenes = []
        for row in chosen:
            item, properties = row["_item"], row["_item"]["properties"]
            assets = {}
            for key, asset_key in imagery.ASSETS.items():
                asset = item["assets"][asset_key]
                if key == "scl":
                    data, window, origin = row["_scl"], row["_window20"], row["_origin20"]
                    info = {"origin_x": origin[0], "origin_y": origin[1], "pixel_m": origin[2]}
                else:
                    window20, origin20 = row["_window20"], row["_origin20"]
                    factor = 2                               # 10 m bands on the 20 m window's ground
                    window = {name: value * factor for name, value in window20.items()}
                    data, info = imagery.read_window(asset["href"], window)
                    if (info["origin_x"], info["origin_y"]) != (origin20[0], origin20[1]) or info["pixel_m"] * factor != origin20[2]:
                        raise RuntimeError(f"{item['id']} {key}: band grid does not nest in the 20 m grid")
                np.save(imagery.cache_dir(ROOT) / f"{item['id']}_{key}.npy", data)     # the run's window cache
                assets[key] = {
                    "href": asset["href"], "window": window, "origin_x": info["origin_x"],
                    "origin_y": info["origin_y"], "pixel_m": info["pixel_m"],
                    "sha256": imagery.array_sha256(data),
                    "raster:bands": asset.get("raster:bands"),
                    **({"raster:scale": asset["raster:scale"]} if "raster:scale" in asset else {}),
                    **({"raster:offset": asset["raster:offset"]} if "raster:offset" in asset else {}),
                }
                log.info("%s %s pinned %s", item["id"], key, assets[key]["sha256"][:23])
            kept = {name: properties[name] for name in (
                "datetime", "platform", "constellation", "eo:cloud_cover", "grid:code", "proj:code",
                "s2:processing_baseline", "s2:product_uri", "s2:tile_id", "s2:datatake_id",
                "s2:cloud_shadow_percentage", "s2:nodata_pixel_percentage", "view:sun_elevation",
                "earthsearch:boa_offset_applied", "earthsearch:s3_path", "created", "updated") if name in properties}
            scenes.append({"id": item["id"], "stac_item": f"{imagery.STAC_API}/collections/{imagery.COLLECTION}/items/{item['id']}",
                           "municipality_clear_share": row["municipality_clear_share"],
                           "properties": kept, "assets": assets})
        block = {**header, "year": year, "window": [f"{year}-{SEASON[0]}", f"{year}-{SEASON[1]}"],
                 "matched": len(items), "selected": len(scenes),
                 "candidates": [{k: v for k, v in c.items() if not k.startswith("_")}
                                | {"selected": c["id"] in {s["id"] for s in scenes}} for c in candidates],
                 "scenes": scenes}
        if len(scenes) < change.MIN_CLEAR_OBSERVATIONS:
            raise RuntimeError(f"{year}: only {len(scenes)} usable scenes")
        path = SOURCE / f"sentinel2-scenes-{year}.json"
        path.write_text(json.dumps(block, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        records[str(year)] = {"file": path.name, "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
                              "retrieved_at": header["searched_at"], "matched": len(items), "returned": len(items),
                              "selected": [scene["id"] for scene in scenes]}
    return records


MANIFEST_SOURCES = {"boundary": "municipality_boundary", "settlements": "settlement_units", "landcover": "land_cover",
                    "notices": "forest_notices", "hansen": "forest_loss", "scenes_2022": "sentinel2_2022",
                    "scenes_2025": "sentinel2_2025"}


def sync_manifest(record: dict) -> None:
    """Copy hashes, sizes, retrieval times and completeness counts of the record into project.yaml."""
    import yaml
    path = ROOT / "project.yaml"
    if not path.is_file():
        return
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, key in MANIFEST_SOURCES.items():
        entry, source = record["sources"].get(name), manifest["sources"].get(key)
        if entry is None or source is None:
            continue
        source["pin"].update({"sha256": entry["sha256"], "captured_at": entry["retrieved_at"]})
        source["access"]["retrieved_at"] = entry["retrieved_at"]
        source["access"]["file"]["size_bytes"] = entry["size_bytes"]
        layers = entry.get("layers") or [entry]
        if all("matched" in layer for layer in layers):
            source["selection"]["completeness"] = {"matched": sum(layer["matched"] for layer in layers),
                                                   "returned": sum(layer["returned"] for layer in layers)}
        if "selected" in entry:
            source["dataset"] = (f"Sentinel-2 Level-2A, {len(entry['selected'])} scenes of tile 35VME, "
                                 f"June to August {name[-4:]}")
    path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("rasterio").setLevel(logging.WARNING)
    SOURCE.mkdir(parents=True, exist_ok=True)
    record_path = SOURCE / "acquisition.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else {"sources": {}}
    only = set(argv[1:])

    polygon, frame, admin = acquire_boundary() if (not only or "admin" in only) else (None, None, None)
    if polygon is None:
        boundary = json.loads((SOURCE / "elva-boundary.geojson").read_text(encoding="utf-8"))
        polygon = shape(boundary["features"][0]["geometry"])
        frame = change.grid_frame(polygon.bounds)
    else:
        record["sources"].update(admin)
    record["frame"] = frame
    steps = {"landcover": lambda: acquire_landcover(frame), "notices": lambda: acquire_notices(frame),
             "hansen": lambda: acquire_hansen(frame), "scenes": lambda: acquire_scenes(polygon, frame)}
    for name, step in steps.items():
        if only and name not in only:
            continue
        log.info("acquiring %s", name)
        if name == "scenes":
            for year, entry in step().items():
                record["sources"][f"scenes_{year}"] = entry
        else:
            record["sources"][name] = step()
    record["schema"] = "vegetation-change-acquisition/v1"
    record["written_at"] = now()
    record_path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sync_manifest(record)
    log.info("done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
