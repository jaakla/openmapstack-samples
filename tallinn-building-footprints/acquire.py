"""Acquire the immutable source snapshots for the Tallinn building footprint sample.

This script is NOT part of the canonical run. It is the documented, repeatable
way the files under data/source/ were pulled; pipeline.py only ever reads those
files. Every request is recorded in data/source/acquisition.json together with
the totals the services declared, so completeness is shown, not assumed.

Run:  python acquire.py --work <empty folder for large temporary downloads>
      python acquire.py --work <folder> --only osm_buildings      (one source)

Hosts:
  gsavalik.envir.ee                        Maa- ja Ruumiamet WFS (ETAK buildings and other structures,
                                           administrative units)
  geoportaal.maaruum.ee                    national ETAK + Building Register file (143 MB zip)
  overpass-api.de                          OpenStreetMap, Overpass API with a fixed [date:]
  overturemaps-us-west-2.s3.amazonaws.com  Overture Maps release (anonymous S3)
  andmed.stat.ee                           Statistics Estonia, census table RL21202

The three compared datasets are large. What is committed is the part that
touches Tallinn (the city plus a 100 m margin), in the coordinates each
provider published. acquisition.json keeps the hash of every full download so
that the complete file can be fetched again and checked.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
UA = {"User-Agent": "openmapstack-sample-acquire/1.0"}

WFS = "https://gsavalik.envir.ee/geoserver/{workspace}/wfs"
ETAK_LAYER = "etak:e_401_hoone_ka"
# Structures the official map records, but not as buildings: canopies, greenhouses, underground garages.
ETAK_OTHER_LAYERS = ["etak:e_403_muu_rajatis_ka", "etak:e_404_maaalune_hoone_ka"]
EHAK_LAYER = "ehak:asustusyksuste_piirid"
NATIONAL_URL = ("https://geoportaal.maaruum.ee/index.php?lang_id=2&plugin_act=otsing&andmetyyp=ETAK&dl=1"
                "&f=tuletiskihid-etak_ehr_hooned_gpkg.zip&page_id=618")
NATIONAL_FIELDS = ["etak_id", "ehr_gid", "seisund", "kaos_kood_peamine", "kaos_nimetus_peamine",
                   "suletud_netopind", "ehitisalune_pind", "max_korruste_arv", "muutmisaeg"]
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
# One fixed moment for OpenStreetMap, so that the same query returns the same data later.
OSM_DATE = "2026-12-30T00:00:00Z"
# The only OpenStreetMap tags that are stored: the ones pipeline.py reads. Every other tag is dropped
# here, so the snapshot holds no names, contact details, operators or architects. The name and id of
# the last editor and the changeset id are not stored either.
OSM_TAGS_KEPT = ["building", "height", "building:levels", "maaamet:ETAK", "maaamet:orig_tunnus",
                 "source", "source:addr", "source:geometry", "amenity", "location", "layer"]
OVERTURE_RELEASE = "2026-12-16.0"
OVERTURE_PATH = "s3://overturemaps-us-west-2/release/{release}/theme=buildings/type=building/*"
STAT_TABLE = "https://andmed.stat.ee/api/v1/en/stat/rahvaloendus/rel2021/eluruumid/RL21202.px"

MARGIN_M = 100.0     # buildings that straddle the city boundary are kept on both sides
WFS_PAGE = 5000      # the service returns at most this many features per request
TILE_M = 4000.0      # first tile size; a tile that hits the limit is split in four


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def get(url: str, *, params=None, timeout=180, tries=4, **kwargs) -> requests.Response:
    last = None
    for attempt in range(tries):
        try:
            response = requests.get(url, params=params, headers=UA, timeout=timeout, **kwargs)
            if response.status_code == 200:
                return response
            last = f"HTTP {response.status_code}: {response.text[:200]}"
        except requests.RequestException as exc:
            last = repr(exc)
        time.sleep(5 * (attempt + 1))
    raise SystemExit(f"{url}: {last}")


def write_parquet(frame, path: Path) -> None:
    frame.to_parquet(path, index=False, compression="zstd")


# ------------------------------------------------------------------------------
# 1. City districts: the eight "linnaosa" settlement units of Tallinn, from the
#    national register of administrative and settlement units (EHAK).
def districts(name: str) -> dict:
    params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": EHAK_LAYER,
              "outputFormat": "application/json", "cql_filter": "omavalitsus='Tallinn'"}
    response = get(WFS.format(workspace="ehak"), params=params)
    payload = response.json()
    frame = gpd.GeoDataFrame.from_features(payload["features"], crs="EPSG:3301")
    frame = frame.sort_values("ehak_kood").reset_index(drop=True)
    if len(frame) != payload["numberMatched"] or set(frame["tyyp"]) != {"linnaosa"}:
        raise SystemExit("districts: unexpected answer")
    path = SOURCE / name
    write_parquet(frame, path)
    return {"file": name, "url": WFS.format(workspace="ehak"), "layer": EHAK_LAYER,
            "filter": params["cql_filter"], "retrieved_at": now(), "matched": payload["numberMatched"],
            "returned": len(frame), "page_size": WFS_PAGE, "pages": 1, "out_sr": "EPSG:3301 (as published)",
            "latest_version_start": str(frame["vers_algus"].max()),
            "size_bytes": path.stat().st_size, "sha256": sha256(path)}


def city_frame() -> tuple[shapely.Geometry, shapely.Geometry]:
    """The city polygon and the acquisition frame (city + margin), both in EPSG:3301."""
    frame = gpd.read_parquet(SOURCE / "tallinn-districts.parquet")
    city = shapely.union_all(shapely.make_valid(frame.geometry.values))
    return city, city.buffer(MARGIN_M)


# ------------------------------------------------------------------------------
# 2. ETAK (the official topographic map). Paging with startIndex was not
#    reliable on this service, so the frame is read tile by tile; a tile that
#    returns the 5,000 feature limit is split in four.
def etak_tiles(layer: str) -> tuple[gpd.GeoDataFrame, list[dict]]:
    _, frame_poly = city_frame()
    url = WFS.format(workspace="etak")
    tiles, parts = [], []

    def tile(x: float, y: float, size: float) -> None:
        box = shapely.box(x, y, x + size, y + size)
        if not frame_poly.intersects(box):
            return
        params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer,
                  "bbox": f"{x:.0f},{y:.0f},{x + size:.0f},{y + size:.0f},EPSG:3301",
                  "outputFormat": "application/json", "count": WFS_PAGE}
        payload = get(url, params=params, timeout=300).json()
        returned = len(payload["features"])
        if returned >= WFS_PAGE:
            half = size / 2
            for dx in (0, half):
                for dy in (0, half):
                    tile(x + dx, y + dy, half)
            return
        matched = payload.get("numberMatched")
        if matched != returned:
            raise SystemExit(f"{layer} tile {x},{y},{size}: returned {returned} != matched {matched}")
        tiles.append({"bbox": [x, y, x + size, y + size], "matched": matched, "returned": returned})
        if returned:
            parts.append(gpd.GeoDataFrame.from_features(payload["features"], crs="EPSG:3301"))
        time.sleep(0.2)

    x0, y0, x1, y1 = frame_poly.bounds
    x = np.floor(x0 / TILE_M) * TILE_M
    while x < x1:
        y = np.floor(y0 / TILE_M) * TILE_M
        while y < y1:
            tile(x, y, TILE_M)
            y += TILE_M
        x += TILE_M
    return pd.concat(parts, ignore_index=True), tiles


def etak_layers(name: str, layers: list[str], columns: list[str] | None = None) -> dict:
    """One or more ETAK polygon layers, cut to the city plus the margin."""
    city, frame_poly = city_frame()
    shapely.prepare(frame_poly)
    frames, tiles, in_tiles = [], [], 0
    for layer in layers:
        frame, layer_tiles = etak_tiles(layer)
        in_tiles += len(frame)
        frames.append(frame)
        tiles += layer_tiles
    everything = pd.concat(frames, ignore_index=True).drop_duplicates("etak_id")
    kept = everything[shapely.intersects(everything.geometry.values, frame_poly)]
    kept = kept.sort_values("etak_id").reset_index(drop=True)
    if not kept["etak_id"].is_unique or kept["etak_id"].isna().any():
        raise SystemExit(f"{name}: identifier is not unique")
    for column in ("muutmisaeg", "geom_muutmisaeg"):
        kept[column] = pd.to_datetime(kept[column], utc=True, format="ISO8601")
    if columns:
        kept = kept[columns + ["geometry"]]
    path = SOURCE / name
    write_parquet(gpd.GeoDataFrame(kept, crs="EPSG:3301"), path)
    return {"file": name, "url": WFS.format(workspace="etak"), "layers": layers, "retrieved_at": now(),
            "request": "GetFeature by bbox tile, outputFormat application/json, count 5000; tiles that return "
                       "5000 are split in four",
            "tiles": len(tiles), "tile_features_with_duplicates": in_tiles,
            "distinct_in_tiles": int(len(everything)),
            "matched": int(sum(t["matched"] for t in tiles)), "returned": int(sum(t["returned"] for t in tiles)),
            "page_size": WFS_PAGE, "pages": len(tiles), "max_tile_returned": int(max(t["returned"] for t in tiles)),
            "kept_intersecting_city_plus_margin": int(len(kept)), "margin_m": MARGIN_M,
            "centroid_in_city": int(shapely.within(kept.geometry.centroid.values, city).sum()),
            "by_type": {f"{a} / {b}": int(n) for (a, b), n in
                        kept.groupby(["kood_tekst", "tyyp_tekst"]).size().items()},
            "latest_geometry_change": kept["geom_muutmisaeg"].max().isoformat(),
            "latest_change": kept["muutmisaeg"].max().isoformat(),
            "out_sr": "EPSG:3301 (as published)", "size_bytes": path.stat().st_size, "sha256": sha256(path)}


# ------------------------------------------------------------------------------
# 3. Building Register (EHR) attributes: status and main use. They come from the
#    national file that joins ETAK shapes with EHR records. Only the rows whose
#    etak_id is in the ETAK snapshot are kept, without geometry.
def ehr_attributes(name: str, work: Path) -> dict:
    import pyogrio

    folder = work / "national"
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "etak_ehr_hooned_gpkg.zip"
    with requests.get(NATIONAL_URL, headers=UA, timeout=900, stream=True) as response:
        response.raise_for_status()
        with archive.open("wb") as handle:
            for chunk in response.iter_content(1 << 20):
                handle.write(chunk)
        headers = dict(response.headers)
    with zipfile.ZipFile(archive) as zipped:
        member = next(m for m in zipped.namelist() if m.endswith(".gpkg"))
        if "/" in member or ".." in member:
            raise SystemExit(f"unexpected archive member {member!r}")
        zipped.extract(member, folder)
    package = folder / member
    info = pyogrio.read_info(package)
    _, frame_poly = city_frame()
    table = pyogrio.read_dataframe(package, bbox=frame_poly.bounds, columns=NATIONAL_FIELDS, read_geometry=False)
    etak_ids = set(pd.read_parquet(SOURCE / "etak-buildings-tallinn.parquet", columns=["etak_id"])["etak_id"])
    kept = table[table["etak_id"].isin(etak_ids)].sort_values("etak_id").reset_index(drop=True)
    if not kept["etak_id"].is_unique:
        raise SystemExit("national file: etak_id is not unique")
    kept["muutmisaeg"] = pd.to_datetime(kept["muutmisaeg"], utc=True)
    path = SOURCE / name
    kept[NATIONAL_FIELDS].to_parquet(path, index=False, compression="zstd")
    record = {"file": name, "url": NATIONAL_URL, "layer": member, "retrieved_at": now(),
              "archive_last_modified": headers.get("last-modified") or headers.get("Last-Modified"),
              "archive_etag": headers.get("etag") or headers.get("ETag"),
              "archive_size_bytes": archive.stat().st_size, "archive_sha256": sha256(archive),
              "features_in_national_file": int(info["features"]), "rows_in_frame_bbox": int(len(table)),
              "etak_ids_wanted": len(etak_ids), "matched": int(table["etak_id"].isin(etak_ids).sum()),
              "returned": int(len(kept)), "etak_ids_not_in_national_file": len(etak_ids) - len(kept),
              "fields": NATIONAL_FIELDS, "latest_change": kept["muutmisaeg"].max().isoformat(),
              "size_bytes": path.stat().st_size, "sha256": sha256(path)}
    package.unlink()
    archive.unlink()
    return record


# ------------------------------------------------------------------------------
# 4. OpenStreetMap buildings at a fixed date, from the Overpass API.
def _overpass_geometry(element: dict):
    if element["type"] == "way":
        points = [(p["lon"], p["lat"]) for p in element.get("geometry") or [] if p]
        if len(points) < 4 or points[0] != points[-1]:
            return None
        return Polygon(points)

    def rings(role: str):
        lines = [LineString([(p["lon"], p["lat"]) for p in member["geometry"] if p])
                 for member in element.get("members", [])
                 if member["type"] == "way" and member.get("role") == role and len(member.get("geometry") or []) > 1]
        return list(polygonize(unary_union(lines))) if lines else []

    outer = rings("outer")
    if not outer:
        return None
    shape = unary_union(outer)
    inner = rings("inner")
    return shape.difference(unary_union(inner)) if inner else shape


def osm_buildings(name: str, work: Path) -> dict:
    _, frame_poly = city_frame()
    lon0, lat0, lon1, lat1 = gpd.GeoSeries([frame_poly], crs=3301).to_crs(4326).total_bounds
    lon0, lat0, lon1, lat1 = np.floor(lon0 * 100) / 100, np.floor(lat0 * 100) / 100, \
        np.ceil(lon1 * 100) / 100, np.ceil(lat1 * 100) / 100
    columns, rows = 3, 3
    folder = work / "overpass"
    folder.mkdir(parents=True, exist_ok=True)
    elements, requests_made, raw_hashes, base = {}, [], [], set()
    for i in range(columns):
        for j in range(rows):
            south, north = lat0 + (lat1 - lat0) * j / rows, lat0 + (lat1 - lat0) * (j + 1) / rows
            west, east = lon0 + (lon1 - lon0) * i / columns, lon0 + (lon1 - lon0) * (i + 1) / columns
            box = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
            query = (f'[out:json][timeout:600][maxsize:1073741824][date:"{OSM_DATE}"];\n'
                     f'(way["building"]({box});relation["building"]({box}););\nout meta geom qt;')
            payload = None
            for attempt in range(6):
                endpoint = OVERPASS[attempt % len(OVERPASS)]
                try:
                    response = requests.post(endpoint, data={"data": query}, headers=UA, timeout=900)
                    if response.status_code == 200 and response.content.lstrip()[:1] == b"{":
                        payload = response.json()
                        if "remark" not in payload:
                            break
                        payload = None
                except requests.RequestException:
                    pass
                time.sleep(20 * (attempt + 1))
            if payload is None:
                raise SystemExit(f"overpass tile {box} failed")
            raw = folder / f"tile-{i}-{j}.json"
            raw.write_bytes(response.content)
            raw_hashes.append(sha256(raw))
            raw.unlink()
            base.add(payload["osm3s"].get("timestamp_osm_base"))
            for element in payload["elements"]:
                elements[(element["type"], element["id"])] = element
            requests_made.append({"bbox_south_west_north_east": box, "endpoint": endpoint,
                                  "elements": len(payload["elements"])})
            time.sleep(5)
    records, skipped = [], []
    for (kind, ident), element in sorted(elements.items()):
        geometry = _overpass_geometry(element)
        if geometry is None or geometry.is_empty:
            skipped.append(f"{kind}/{ident}")
            continue
        all_tags = element.get("tags") or {}
        tags = {key: all_tags[key] for key in OSM_TAGS_KEPT if key in all_tags}
        records.append({"osm_type": kind, "osm_id": ident, "version": element["version"],
                        "timestamp": element["timestamp"], "building": tags.get("building"),
                        "tags": json.dumps(tags, ensure_ascii=False, sort_keys=True), "geometry": geometry})
    frame = gpd.GeoDataFrame(records, crs="EPSG:4326")
    metric = frame.geometry.to_crs(3301)
    keep = shapely.intersects(metric.values, frame_poly)
    kept = frame[keep].reset_index(drop=True)
    kept["timestamp"] = pd.to_datetime(kept["timestamp"], utc=True)
    if kept["timestamp"].max() > pd.Timestamp(OSM_DATE):
        raise SystemExit("overpass returned objects newer than the requested date")
    path = SOURCE / name
    write_parquet(kept, path)
    city, _ = city_frame()
    return {"file": name, "url": OVERPASS[0], "retrieved_at": now(), "osm_date": OSM_DATE,
            "query": '[out:json][timeout:600][maxsize:1073741824][date:"' + OSM_DATE + '"];'
                     '(way["building"](BBOX);relation["building"](BBOX););out meta geom qt;',
            "bbox_lon_lat": [float(lon0), float(lat0), float(lon1), float(lat1)], "tiles": requests_made,
            "raw_response_sha256": raw_hashes, "timestamp_osm_base": sorted(b for b in base if b),
            "matched": len(elements), "returned": len(elements), "page_size": len(elements), "pages": len(requests_made),
            "without_usable_geometry": skipped, "polygons_built": int(len(frame)),
            "kept_intersecting_city_plus_margin": int(len(kept)), "margin_m": MARGIN_M,
            "centroid_in_city": int(shapely.within(metric[keep].centroid.values, city).sum()),
            "ways": int((kept["osm_type"] == "way").sum()), "relations": int((kept["osm_type"] == "relation").sum()),
            "latest_object_timestamp": kept["timestamp"].max().isoformat(),
            "tags_kept": OSM_TAGS_KEPT,
            "dropped_fields": "every other tag; user, uid and changeset of the last edit",
            "out_sr": "EPSG:4326 (as published)", "size_bytes": path.stat().st_size, "sha256": sha256(path)}


# ------------------------------------------------------------------------------
# 5. Overture Maps buildings, one release, read from the public bucket by bbox.
def overture_buildings(name: str, work: Path) -> dict:
    import duckdb

    city, frame_poly = city_frame()
    lon0, lat0, lon1, lat1 = gpd.GeoSeries([frame_poly], crs=3301).to_crs(4326).total_bounds
    folder = work / "overture"
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / "bbox.parquet"
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs; set s3_region='us-west-2'; set memory_limit='1500MB'; set threads=4;")
    source = OVERTURE_PATH.format(release=OVERTURE_RELEASE)
    con.execute(f"""
        copy (select id, version, sources, height, num_floors, subtype, class, has_parts, is_underground, geometry
              from read_parquet('{source}', hive_partitioning=0)
              where bbox.xmin <= {lon1} and bbox.xmax >= {lon0} and bbox.ymin <= {lat1} and bbox.ymax >= {lat0}
              order by id)
        to '{raw}' (format parquet, compression zstd)""")
    table = pd.read_parquet(raw)
    geometry = shapely.from_wkb(table.pop("geometry").values)
    frame = gpd.GeoDataFrame(table, geometry=geometry, crs="EPSG:4326")
    metric = frame.geometry.to_crs(3301)
    keep = shapely.intersects(metric.values, frame_poly)
    kept = frame[keep].sort_values("id").reset_index(drop=True)
    first = [s[0] for s in kept["sources"]]
    kept["source_dataset"] = [s["dataset"] for s in first]
    kept["source_record_id"] = [s.get("record_id") for s in first]
    kept["source_update_time"] = [s.get("update_time") for s in first]
    kept["sources"] = [json.dumps([{k: (v if not isinstance(v, np.generic) else v.item()) for k, v in s.items()
                                    if v is not None and k != "between"} for s in sources],
                                  ensure_ascii=False, sort_keys=True) for sources in kept["sources"]]
    if not kept["id"].is_unique:
        raise SystemExit("overture: id is not unique")
    path = SOURCE / name
    write_parquet(kept, path)
    osm_times = pd.to_datetime(kept.loc[kept["source_dataset"] == "OpenStreetMap", "source_update_time"], utc=True)
    record = {"file": name, "url": source, "release": OVERTURE_RELEASE, "retrieved_at": now(),
              "bbox_lon_lat": [float(lon0), float(lat0), float(lon1), float(lat1)],
              "matched": int(len(frame)), "returned": int(len(frame)), "page_size": int(len(frame)), "pages": 1,
              "kept_intersecting_city_plus_margin": int(len(kept)), "margin_m": MARGIN_M,
              "centroid_in_city": int(shapely.within(metric[keep].centroid.values, city).sum()),
              "by_first_source": {k: int(v) for k, v in kept["source_dataset"].value_counts().items()},
              "latest_openstreetmap_update_time": osm_times.max().isoformat(),
              "bbox_extract_sha256": sha256(raw), "bbox_extract_size_bytes": raw.stat().st_size,
              "out_sr": "EPSG:4326 (as published)", "size_bytes": path.stat().st_size, "sha256": sha256(path)}
    raw.unlink()
    return record


# ------------------------------------------------------------------------------
# 6. Census 2021 table RL21202: buildings that contain dwellings, by city district.
def census_dwelling_buildings(name: str) -> dict:
    meta = get(STAT_TABLE).json()
    by_code = {variable["code"]: variable for variable in meta["variables"]}
    places = [(value, text) for value, text in zip(by_code["Asukoht"]["values"], by_code["Asukoht"]["valueTexts"])
              if value.startswith("00370784")]
    query = {"query": [
        {"code": "Aasta", "selection": {"filter": "item", "values": ["2021"]}},
        {"code": "Asukoht", "selection": {"filter": "item", "values": [value for value, _ in places]}},
        {"code": "Ehitusaeg", "selection": {"filter": "item", "values": ["1"]}},
        {"code": "Näitaja", "selection": {"filter": "item", "values": ["1"]}},
        {"code": "Hoone tüüp", "selection": {"filter": "item", "values": by_code["Hoone tüüp"]["values"]}},
    ], "response": {"format": "json-stat2"}}
    response = requests.post(STAT_TABLE, json=query, headers=UA, timeout=120)
    response.raise_for_status()
    payload = response.json()
    path = SOURCE / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"file": name, "url": STAT_TABLE, "table": "RL21202", "title": meta["title"], "retrieved_at": now(),
            "query": query, "places": [text.strip(". ") for _, text in places], "table_updated": payload.get("updated"),
            "matched": len(payload["value"]), "returned": len(payload["value"]), "page_size": len(payload["value"]),
            "pages": 1, "size_bytes": path.stat().st_size, "sha256": sha256(path)}


STEPS = {
    "districts": lambda work: districts("tallinn-districts.parquet"),
    "etak_buildings": lambda work: etak_layers("etak-buildings-tallinn.parquet", [ETAK_LAYER]),
    "etak_other_structures": lambda work: etak_layers(
        "etak-other-structures-tallinn.parquet", ETAK_OTHER_LAYERS,
        ["etak_id", "kood_tekst", "tyyp_tekst", "muutmisaeg", "geom_muutmisaeg"]),
    "ehr_attributes": lambda work: ehr_attributes("ehr-attributes-tallinn.parquet", work),
    "osm_buildings": lambda work: osm_buildings("osm-buildings-tallinn.parquet", work),
    "overture_buildings": lambda work: overture_buildings("overture-buildings-tallinn.parquet", work),
    "census_dwelling_buildings": lambda work: census_dwelling_buildings("census-2021-rl21202-tallinn.json"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", required=True, type=Path, help="folder for large temporary downloads")
    parser.add_argument("--only", action="append", choices=list(STEPS), help="acquire only this source")
    args = parser.parse_args()
    SOURCE.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    record_path = SOURCE / "acquisition.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {"sources": {}}
    for key in args.only or list(STEPS):
        print(f"acquiring {key} ...", flush=True)
        record["sources"][key] = STEPS[key](args.work)
        print(json.dumps({k: v for k, v in record["sources"][key].items() if k not in ("tiles", "query")},
                         ensure_ascii=False)[:900], flush=True)
        record["acquired_at"] = now()
        record["margin_m"] = MARGIN_M
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
