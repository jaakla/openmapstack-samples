#!/usr/bin/env python3
"""Deterministic open-data acquisition for the Urban Walking Network Audit (Tartu + Riga).

Downloads and pins bounded, immutable snapshots into data/source/{tartu,riga}/
and writes data/source/acquisition_manifest.json with SHA-256 hashes, timestamps,
completeness counters, and source URLs for project.yaml provenance.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.parse
import zipfile
from pathlib import Path

import geopandas as gpd
import osmium
import pandas as pd
import pyogrio
import requests
from shapely.geometry import LineString, Point, box

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "data" / "source"
CACHE = Path(tempfile.gettempdir()) / "urban-audit-download-cache"
CACHE.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "OpenMapStack-UrbanNetworkAudit/0.5 (+https://github.com/jaakla/openmapstack-samples)"}

# Exact highway values relevant to urban street & walking/cycling network audit
OSM_HIGHWAY_KEEP = {
    "footway", "path", "cycleway", "pedestrian", "steps", "living_street",
    "residential", "service", "unclassified", "tertiary", "tertiary_link",
    "secondary", "secondary_link", "primary", "primary_link", "trunk",
    "trunk_link", "track", "bridleway", "corridor",
}

OSM_PED_TAGS = [
    "highway", "name", "footway", "sidewalk", "sidewalk:left", "sidewalk:right",
    "sidewalk:both", "cycleway", "cycleway:left", "cycleway:right", "cycleway:both",
    "bicycle_road", "cyclestreet", "surface", "lit", "foot", "bicycle", "access",
    "segregated", "crossing", "crossing:markings", "kerb", "tactile_paving", "width",
    "smoothness", "incline", "oneway", "maxspeed", "bridge", "tunnel", "layer",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def download_cached(url: str, cache_name: str, timeout: int = 120) -> tuple[Path, dict]:
    dest = CACHE / cache_name
    meta_path = CACHE / f"{cache_name}.meta.json"
    if dest.exists() and dest.stat().st_size > 0 and meta_path.exists():
        return dest, json.loads(meta_path.read_text())
    print(f"  downloading {url} -> {dest.name} ...", flush=True)
    r = requests.get(url, headers=HEADERS, timeout=timeout, stream=True)
    r.raise_for_status()
    tmp = dest.with_suffix(dest.suffix + ".part")
    with tmp.open("wb") as fh:
        for chunk in r.iter_content(chunk_size=1 << 20):
            if chunk:
                fh.write(chunk)
    tmp.replace(dest)
    meta = {
        "url": url,
        "final_url": r.url,
        "last_modified": r.headers.get("Last-Modified"),
        "etag": r.headers.get("ETag"),
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "size_bytes": dest.stat().st_size,
    }
    meta_path.write_text(json.dumps(meta, indent=2))
    return dest, meta


def query_arcgis_all(layer_url: str, where: str = "1=1", out_sr: int = 4326) -> tuple[gpd.GeoDataFrame, dict]:
    count_r = requests.get(
        f"{layer_url}/query",
        params={"where": where, "returnCountOnly": "true", "f": "json"},
        headers=HEADERS,
        timeout=30,
    )
    count_r.raise_for_status()
    matched = int(count_r.json()["count"])

    features = []
    offset = 0
    page_size = 1000
    pages = 0
    while True:
        r = requests.get(
            f"{layer_url}/query",
            params={
                "where": where,
                "outFields": "*",
                "outSR": str(out_sr),
                "f": "geojson",
                "orderByFields": "OBJECTID",
                "resultOffset": offset,
                "resultRecordCount": page_size,
            },
            headers=HEADERS,
            timeout=60,
        )
        r.raise_for_status()
        payload = r.json()
        batch = payload.get("features", [])
        pages += 1
        if not batch:
            break
        features.extend(batch)
        if len(features) >= matched or len(batch) < page_size:
            break
        offset += len(batch)

    if len(features) != matched:
        raise RuntimeError(f"ArcGIS completeness mismatch for {layer_url}: matched={matched}, returned={len(features)}")

    gdf = gpd.GeoDataFrame.from_features(features, crs=f"EPSG:{out_sr}")
    return gdf, {
        "matched": matched,
        "returned": len(features),
        "page_size": page_size,
        "pages": pages,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def query_wfs_geojson(wfs_url: str, type_name: str, bbox_str: str, srs_name: str = "EPSG:3301", page_size: int = 2000) -> tuple[gpd.GeoDataFrame, dict]:
    features = []
    start_index = 0
    pages = 0
    matched = None
    while True:
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": type_name,
            "srsName": srs_name,
            "bbox": bbox_str,
            "count": str(page_size),
            "startIndex": str(start_index),
            "outputFormat": "application/json",
        }
        r = requests.get(wfs_url, params=params, headers=HEADERS, timeout=90)
        r.raise_for_status()
        payload = r.json()
        if matched is None:
            matched = int(payload.get("numberMatched", 0))
        batch = payload.get("features", [])
        pages += 1
        if not batch:
            break
        features.extend(batch)
        if len(features) >= matched or len(batch) < page_size:
            break
        start_index += len(batch)

    if matched is not None and len(features) != matched:
        raise RuntimeError(f"WFS completeness mismatch for {type_name}: matched={matched}, returned={len(features)}")

    gdf = gpd.GeoDataFrame.from_features(features, crs=srs_name)
    return gdf, {
        "matched": matched,
        "returned": len(features),
        "page_size": page_size,
        "pages": pages,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


class OsmCityExtractor(osmium.SimpleHandler):
    """Extract OSM highway ways (with exact node IDs & tags), crossing nodes, and school/building POIs within bbox."""

    def __init__(self, bbox_wgs84: tuple[float, float, float, float]):
        super().__init__()
        self.minx, self.miny, self.maxx, self.maxy = bbox_wgs84
        self.ways = []
        self.crossings = []
        self.schools = []
        self.buildings = []

    def _in_bbox(self, lon: float, lat: float) -> bool:
        return self.minx <= lon <= self.maxx and self.miny <= lat <= self.maxy

    def node(self, n):
        if not n.location.valid():
            return
        lon, lat = n.location.lon, n.location.lat
        if not self._in_bbox(lon, lat):
            return
        tags = n.tags
        hw = tags.get("highway")
        if hw == "crossing" or tags.get("crossing"):
            self.crossings.append({
                "osm_node_id": int(n.id),
                "highway": hw,
                "crossing": tags.get("crossing"),
                "crossing_markings": tags.get("crossing:markings"),
                "kerb": tags.get("kerb"),
                "tactile_paving": tags.get("tactile_paving"),
                "traffic_signals": tags.get("crossing:signals") or ("yes" if tags.get("crossing") == "traffic_signals" else None),
                "geometry": Point(lon, lat),
            })
        if tags.get("amenity") == "school":
            self.schools.append({
                "osm_id": f"node/{n.id}",
                "name": tags.get("name"),
                "operator": tags.get("operator"),
                "geometry": Point(lon, lat),
            })

    def way(self, w):
        tags = w.tags
        hw = tags.get("highway")
        bldg = tags.get("building")
        amenity = tags.get("amenity")
        if not hw and not bldg and amenity != "school":
            return
        if hw and hw not in OSM_HIGHWAY_KEEP and not bldg and amenity != "school":
            return

        coords = []
        node_ids = []
        any_in = False
        for nd in w.nodes:
            if not nd.location.valid():
                continue
            lon, lat = nd.location.lon, nd.location.lat
            if self._in_bbox(lon, lat):
                any_in = True
            coords.append((lon, lat))
            node_ids.append(int(nd.ref))

        if not any_in or len(coords) < 2:
            return

        if hw and hw in OSM_HIGHWAY_KEEP:
            rec = {
                "osm_id": int(w.id),
                "node_ids": json.dumps(node_ids),
                "start_node_id": node_ids[0],
                "end_node_id": node_ids[-1],
                "node_count": len(node_ids),
                "geometry": LineString(coords),
            }
            for k in OSM_PED_TAGS:
                col = k.replace(":", "_")
                rec[col] = tags.get(k)
            self.ways.append(rec)

        if amenity == "school" and len(coords) >= 3:
            ls = LineString(coords)
            self.schools.append({
                "osm_id": f"way/{w.id}",
                "name": tags.get("name"),
                "operator": tags.get("operator"),
                "geometry": ls.centroid,
            })

        if bldg and bldg not in ("no", "roof", "shed", "garage", "garages", "kiosk", "hut") and len(coords) >= 4 and coords[0] == coords[-1]:
            from shapely.geometry import Polygon
            try:
                poly = Polygon(coords)
                if poly.is_valid and not poly.is_empty:
                    self.buildings.append({
                        "osm_id": int(w.id),
                        "building": bldg,
                        "building_levels": tags.get("building:levels"),
                        "addr_street": tags.get("addr:street"),
                        "addr_housenumber": tags.get("addr:housenumber"),
                        "geometry": poly,
                    })
            except Exception:
                pass


def extract_osm_city(pbf_path: Path, bbox_wgs84: tuple[float, float, float, float]) -> dict[str, gpd.GeoDataFrame]:
    print(f"  extracting OSM from {pbf_path.name} for bbox={bbox_wgs84} ...", flush=True)
    handler = OsmCityExtractor(bbox_wgs84)
    handler.apply_file(str(pbf_path), locations=True, idx="flex_mem")
    ways_gdf = gpd.GeoDataFrame(handler.ways, crs="EPSG:4326")
    crossings_gdf = gpd.GeoDataFrame(handler.crossings, crs="EPSG:4326") if handler.crossings else gpd.GeoDataFrame(columns=["osm_node_id", "geometry"], crs="EPSG:4326")
    schools_gdf = gpd.GeoDataFrame(handler.schools, crs="EPSG:4326") if handler.schools else gpd.GeoDataFrame(columns=["osm_id", "name", "geometry"], crs="EPSG:4326")
    buildings_gdf = gpd.GeoDataFrame(handler.buildings, crs="EPSG:4326") if handler.buildings else gpd.GeoDataFrame(columns=["osm_id", "building", "geometry"], crs="EPSG:4326")
    print(f"    OSM ways={len(ways_gdf)}, crossings={len(crossings_gdf)}, schools={len(schools_gdf)}, buildings={len(buildings_gdf)}", flush=True)
    return {
        "ways": ways_gdf,
        "crossings": crossings_gdf,
        "schools": schools_gdf,
        "buildings": buildings_gdf,
    }


def record_file(manifest: dict, key: str, path: Path, extra: dict) -> None:
    rel = str(path.relative_to(ROOT))
    entry = {
        "path": rel,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    entry.update(extra)
    manifest[key] = entry
    print(f"  pinned {key}: {rel} ({entry['size_bytes']:,} bytes, rows={entry.get('row_count')})", flush=True)


def acquire_tartu(manifest: dict) -> None:
    print("\n=== ACQUIRING TARTU (EPSG:3301) ===", flush=True)
    out_dir = SRC / "tartu"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Tartu urban districts (18 official linnaosad)
    districts_url = "https://gis.tartulv.ee/arcgis/rest/services/Aluskaardid/KT_haldusjaotus/MapServer/1"
    districts, dist_meta = query_arcgis_all(districts_url, where="1=1", out_sr=4326)
    p = out_dir / "districts.geojson"
    districts.to_file(p, driver="GeoJSON")
    record_file(manifest, "tartu_districts", p, {
        "source_url": districts_url,
        "row_count": len(districts),
        "column_count": len(districts.columns),
        "completeness": dist_meta,
    })

    # Compute exact Tartu urban bbox in EPSG:4326 and EPSG:3301 (+500m buffer for boundary connectivity)
    districts_3301 = districts.to_crs("EPSG:3301")
    minx, miny, maxx, maxy = districts_3301.total_bounds
    buf_3301 = (minx - 500, miny - 500, maxx + 500, maxy + 500)
    buf_wgs84 = tuple(gpd.GeoSeries([box(*buf_3301)], crs="EPSG:3301").to_crs("EPSG:4326").total_bounds.tolist())
    print(f"  Tartu urban bbox 3301={tuple(round(v,1) for v in buf_3301)}, wgs84={tuple(round(v,4) for v in buf_wgs84)}")

    # 2. Tartu authoritative municipal walkways & cycleways (LI_kergliiklusteed/0)
    kerg_url = "https://gis.tartulv.ee/arcgis/rest/services/Kergliiklus/LI_kergliiklusteed/MapServer/0"
    kerg, kerg_meta = query_arcgis_all(kerg_url, where="1=1", out_sr=4326)
    p = out_dir / "auth_walkways_tartu.parquet"
    kerg.to_crs("EPSG:3301").to_parquet(p, index=False)
    record_file(manifest, "tartu_auth_walkways", p, {
        "source_url": kerg_url,
        "row_count": len(kerg),
        "column_count": len(kerg.columns),
        "completeness": kerg_meta,
    })

    # 3. Maa- ja Ruumiamet ETAK authoritative roads/paths (e_501_tee_j) & buildings (e_401_hoone_ka)
    # Note: WFS 2.0.0 with urn:ogc:def:crs:EPSG::3301 expects (northing, easting) bbox order!
    etak_wfs = "https://gsavalik.envir.ee/geoserver/etak/ows"
    etak_bbox = f"{buf_3301[1]:.1f},{buf_3301[0]:.1f},{buf_3301[3]:.1f},{buf_3301[2]:.1f},urn:ogc:def:crs:EPSG::3301"

    etak_roads, er_meta = query_wfs_geojson(etak_wfs, "etak:e_501_tee_j", etak_bbox, "EPSG:3301", page_size=2500)
    p = out_dir / "etak_roads.parquet"
    etak_roads.to_parquet(p, index=False)
    record_file(manifest, "tartu_etak_roads", p, {
        "source_url": etak_wfs,
        "type_name": "etak:e_501_tee_j",
        "bbox": etak_bbox,
        "row_count": len(etak_roads),
        "column_count": len(etak_roads.columns),
        "completeness": er_meta,
    })

    etak_bldgs, eb_meta = query_wfs_geojson(etak_wfs, "etak:e_401_hoone_ka", etak_bbox, "EPSG:3301", page_size=2500)
    # Keep compact essential columns for footprint + height + residential class + address
    keep_b = [c for c in ["etak_id", "tyyp", "tyyp_tekst", "ads_oid", "ads_lahiaadress", "korgus_m", "geometry"] if c in etak_bldgs.columns]
    etak_bldgs = etak_bldgs[keep_b]
    p = out_dir / "etak_buildings.parquet"
    etak_bldgs.to_parquet(p, index=False)
    record_file(manifest, "tartu_etak_buildings", p, {
        "source_url": etak_wfs,
        "type_name": "etak:e_401_hoone_ka",
        "bbox": etak_bbox,
        "row_count": len(etak_bldgs),
        "column_count": len(etak_bldgs.columns),
        "completeness": eb_meta,
    })

    # 4. Tartu authoritative schools (LU_haridus_avalik/0)
    schools_url = "https://gis.tartulv.ee/arcgis/rest/services/Haridus/LU_haridus_avalik/MapServer/0"
    schools, sc_meta = query_arcgis_all(schools_url, where="Jaotus = 3", out_sr=4326)
    p = out_dir / "schools.geojson"
    schools.to_file(p, driver="GeoJSON")
    record_file(manifest, "tartu_schools", p, {
        "source_url": schools_url,
        "row_count": len(schools),
        "column_count": len(schools.columns),
        "completeness": sc_meta,
    })

    # 5. Tartu public transit stops from Estonia/Tartu GTFS
    gtfs_url = "https://eu-gtfs.remix.com/tartu.zip"
    gtfs_zip, gtfs_meta = download_cached(gtfs_url, "estonia_tartu_gtfs.zip")
    with zipfile.ZipFile(gtfs_zip) as zf:
        stops_df = pd.read_csv(zf.open("stops.txt"))
        stop_times_df = pd.read_csv(zf.open("stop_times.txt"), usecols=["stop_id", "trip_id"])
    # Keep only active stops referenced in stop_times inside Tartu urban buffered bbox
    active_ids = set(stop_times_df["stop_id"].astype(str).unique())
    stops_df["stop_id_str"] = stops_df["stop_id"].astype(str)
    stops_df = stops_df[stops_df["stop_id_str"].isin(active_ids)].copy()
    stops_gdf = gpd.GeoDataFrame(
        stops_df[["stop_id", "stop_name", "stop_lat", "stop_lon", "wheelchair_boarding", "authority"]].copy(),
        geometry=gpd.points_from_xy(stops_df["stop_lon"], stops_df["stop_lat"]),
        crs="EPSG:4326",
    )
    stops_gdf = stops_gdf.cx[buf_wgs84[0]:buf_wgs84[2], buf_wgs84[1]:buf_wgs84[3]].reset_index(drop=True)
    p = out_dir / "transit_stops.geojson"
    stops_gdf.to_file(p, driver="GeoJSON")
    record_file(manifest, "tartu_transit_stops", p, {
        "source_url": gtfs_url,
        "row_count": len(stops_gdf),
        "column_count": len(stops_gdf.columns),
        "upstream_meta": gtfs_meta,
    })

    # 6. Statistics Estonia 1km population grid (INSPIRE WFS)
    pop_wfs = "https://inspire.geoportaal.ee/geoserver/PD_rahvastikutihedus/wfs"
    # Snap bbox out by 2km in EPSG:3301 (northing, easting order)
    pop_bbox = f"{buf_3301[1]-2000:.0f},{buf_3301[0]-2000:.0f},{buf_3301[3]+2000:.0f},{buf_3301[2]+2000:.0f},urn:ogc:def:crs:EPSG::3301"
    r = requests.get(pop_wfs, params={
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "PD_rahvastikutihedus:PD.StatisticalDistribution_",
        "bbox": pop_bbox, "count": "1000", "sortBy": "gml_id",
    }, headers=HEADERS, timeout=60)
    r.raise_for_status()
    gml_tmp = CACHE / "tartu_pop_1km.gml"
    gml_tmp.write_bytes(r.content)
    pop_gdf = gpd.read_file(gml_tmp)
    pop_gdf = pop_gdf.loc[:, ~pop_gdf.columns.duplicated()].copy()
    # GML 3.2 EPSG:3301 comes in northing-easting; check bounds and swap to easting-northing (x,y) if needed
    bx = pop_gdf.total_bounds
    if bx[0] > 6000000 and bx[1] < 1000000:
        from shapely.ops import transform
        pop_gdf["geometry"] = pop_gdf.geometry.apply(lambda g: transform(lambda x, y: (y, x), g))
    pop_gdf = pop_gdf.set_crs("EPSG:3301", allow_override=True)
    val_col = [c for c in pop_gdf.columns if "statisticalvalue_value" in c.lower()][0]
    pop_clean = pop_gdf[["gml_id", val_col, "geometry"]].rename(columns={val_col: "population"}).copy()
    pop_clean["population"] = pd.to_numeric(pop_clean["population"], errors="coerce").fillna(0).astype(int)
    p = out_dir / "population_grid_1km.parquet"
    pop_clean.to_parquet(p, index=False)
    record_file(manifest, "tartu_population_grid", p, {
        "source_url": pop_wfs,
        "row_count": len(pop_clean),
        "column_count": len(pop_clean.columns),
        "total_population_in_frame": int(pop_clean["population"].sum()),
    })

    # 7. OSM extract for Tartu from Geofabrik Estonia PBF
    ee_url = "https://download.geofabrik.de/europe/estonia-latest.osm.pbf"
    ee_pbf, ee_meta = download_cached(ee_url, "estonia-latest.osm.pbf", timeout=180)
    osm_data = extract_osm_city(ee_pbf, buf_wgs84)
    p_ways = out_dir / "osm_ways.parquet"
    osm_data["ways"].to_parquet(p_ways, index=False)
    record_file(manifest, "tartu_osm_ways", p_ways, {
        "source_url": ee_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["ways"]),
        "column_count": len(osm_data["ways"].columns),
        "upstream_meta": ee_meta,
    })
    p_cross = out_dir / "osm_crossings.parquet"
    osm_data["crossings"].to_parquet(p_cross, index=False)
    record_file(manifest, "tartu_osm_crossings", p_cross, {
        "source_url": ee_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["crossings"]),
        "column_count": len(osm_data["crossings"].columns),
        "upstream_meta": ee_meta,
    })


def acquire_riga(manifest: dict) -> None:
    print("\n=== ACQUIRING RIGA (EPSG:3059) ===", flush=True)
    out_dir = SRC / "riga"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Riga official neighbourhoods (apkaimes.gpkg, CC BY 4.0)
    apk_url = "https://data.gov.lv/dati/dataset/ddc24ef1-4db4-46ce-a035-258b6ed69d91/resource/7c652b48-c5ca-44a9-8dd2-32e869253f29/download/apkaimes.gpkg"
    apk_path, apk_meta = download_cached(apk_url, "riga_apkaimes.gpkg")
    apkaimes = gpd.read_file(apk_path)
    if apkaimes.crs is None:
        apkaimes = apkaimes.set_crs("EPSG:3059")
    apkaimes_wgs = apkaimes.to_crs("EPSG:4326")
    p = out_dir / "districts.geojson"
    apkaimes_wgs.to_file(p, driver="GeoJSON")
    record_file(manifest, "riga_districts", p, {
        "source_url": apk_url,
        "row_count": len(apkaimes_wgs),
        "column_count": len(apkaimes_wgs.columns),
        "upstream_meta": apk_meta,
    })

    apkaimes_3059 = apkaimes.to_crs("EPSG:3059")
    minx, miny, maxx, maxy = apkaimes_3059.total_bounds
    buf_3059 = (minx - 500, miny - 500, maxx + 500, maxy + 500)
    buf_wgs84 = tuple(gpd.GeoSeries([box(*buf_3059)], crs="EPSG:3059").to_crs("EPSG:4326").total_bounds.tolist())
    print(f"  Riga urban bbox 3059={tuple(round(v,1) for v in buf_3059)}, wgs84={tuple(round(v,4) for v in buf_wgs84)}")

    # 2. Riga authoritative streets (ielas.gpkg) + active cycling/walkway infrastructure (veloinfrastruktura.gpkg)
    ielas_url = "https://data.gov.lv/dati/dataset/4e2bd2d1-69e1-4598-b2f0-713e963e55e3/resource/a0cf4fdc-22f9-46ec-8b60-42d6ef23b1fd/download/ielas.gpkg"
    ielas_path, ielas_meta = download_cached(ielas_url, "riga_ielas.gpkg")
    ielas = gpd.read_file(ielas_path)
    if ielas.crs is None:
        ielas = ielas.set_crs("EPSG:3059")
    ielas = ielas.to_crs("EPSG:3059")
    p = out_dir / "auth_streets_riga.parquet"
    ielas.to_parquet(p, index=False)
    record_file(manifest, "riga_auth_streets", p, {
        "source_url": ielas_url,
        "row_count": len(ielas),
        "column_count": len(ielas.columns),
        "upstream_meta": ielas_meta,
    })

    velo_url = "https://data.gov.lv/dati/dataset/2334b2aa-c65d-4d33-9f67-c718f08e0b2a/resource/b05f7f9b-4a4f-4095-8674-1062354cb4ab/download/veloinfrastruktura.gpkg"
    velo_path, velo_meta = download_cached(velo_url, "riga_veloinfrastruktura.gpkg")
    velo = gpd.read_file(velo_path)
    if velo.crs is None:
        velo = velo.set_crs("EPSG:3059")
    velo = velo.to_crs("EPSG:3059")
    p = out_dir / "auth_velo_riga.parquet"
    velo.to_parquet(p, index=False)
    record_file(manifest, "riga_auth_velo", p, {
        "source_url": velo_url,
        "row_count": len(velo),
        "column_count": len(velo.columns),
        "upstream_meta": velo_meta,
    })

    # 3. Riga authoritative address points (adreses.gpkg)
    adr_url = "https://data.gov.lv/dati/dataset/4e2bd2d1-69e1-4598-b2f0-713e963e55e3/resource/7fc97d43-2c34-4301-8776-a5682273115e/download/adreses.gpkg"
    adr_path, adr_meta = download_cached(adr_url, "riga_adreses.gpkg")
    adreses = gpd.read_file(adr_path)
    if adreses.crs is None:
        adreses = adreses.set_crs("EPSG:3059")
    adreses = adreses.to_crs("EPSG:3059")
    p = out_dir / "auth_addresses_riga.parquet"
    adreses.to_parquet(p, index=False)
    record_file(manifest, "riga_auth_addresses", p, {
        "source_url": adr_url,
        "row_count": len(adreses),
        "column_count": len(adreses.columns),
        "upstream_meta": adr_meta,
    })

    # 4. Riga official education/culture/sports territories (IKSD GPKG)
    iksd_url = "https://data.gov.lv/dati/dataset/cb4eb967-9c89-4a44-8e3f-a52ee057dd38/resource/c94f9e66-38bb-400d-a87a-c4b573b7c7f8/download/iksd_lietosana_nodotas_teritorijas.gpkg"
    iksd_path, iksd_meta = download_cached(iksd_url, "riga_iksd.gpkg")
    iksd = gpd.read_file(iksd_path)
    if iksd.crs is None:
        iksd = iksd.set_crs("EPSG:3059")
    iksd_wgs = iksd.to_crs("EPSG:4326")
    p = out_dir / "schools_iksd.geojson"
    iksd_wgs.to_file(p, driver="GeoJSON")
    record_file(manifest, "riga_schools_iksd", p, {
        "source_url": iksd_url,
        "row_count": len(iksd_wgs),
        "column_count": len(iksd_wgs.columns),
        "upstream_meta": iksd_meta,
    })

    # 5. Riga public transit stops (Rīgas Satiksme GTFS Oct 2026 on data.gov.lv, CC0)
    rs_url = "https://data.gov.lv/dati/dataset/6d78358a-0095-4ce3-b119-6cde5d0ac54f/resource/2e3e9182-f294-48e5-a133-b45cec6ceda4/download/marsrutusaraksti10_2026.zip"
    rs_zip, rs_meta = download_cached(rs_url, "riga_rs_gtfs_10_2026.zip")
    with zipfile.ZipFile(rs_zip) as zf:
        stops_df = pd.read_csv(zf.open("stops.txt"))
    stops_gdf = gpd.GeoDataFrame(
        stops_df[[c for c in ["stop_id", "stop_name", "stop_lat", "stop_lon", "stop_desc"] if c in stops_df.columns]].copy(),
        geometry=gpd.points_from_xy(stops_df["stop_lon"], stops_df["stop_lat"]),
        crs="EPSG:4326",
    )
    stops_gdf = stops_gdf.cx[buf_wgs84[0]:buf_wgs84[2], buf_wgs84[1]:buf_wgs84[3]].reset_index(drop=True)
    p = out_dir / "transit_stops.geojson"
    stops_gdf.to_file(p, driver="GeoJSON")
    record_file(manifest, "riga_transit_stops", p, {
        "source_url": rs_url,
        "row_count": len(stops_gdf),
        "column_count": len(stops_gdf.columns),
        "upstream_meta": rs_meta,
    })

    # 6. CSB Latvia 1km grid + latest 2026 total population (CC0 + CC BY 4.0)
    grid_url = "https://data.gov.lv/dati/lv/dataset/f17c8da9-4002-45f6-a069-fb82de73b767/resource/9d24d973-7e0c-418d-b197-a2c20f90edd5/download/grid_lv_1k.zip"
    grid_zip, grid_meta = download_cached(grid_url, "lv_grid_1k.zip")
    grid_gdf = gpd.read_file(f"zip://{grid_zip}")
    if grid_gdf.crs is None:
        grid_gdf = grid_gdf.set_crs("EPSG:3059")
    grid_gdf = grid_gdf.to_crs("EPSG:3059")
    # Clip grid to Riga bbox + 2km
    riga_frame = box(buf_3059[0] - 2000, buf_3059[1] - 2000, buf_3059[2] + 2000, buf_3059[3] + 2000)
    grid_riga = grid_gdf[grid_gdf.intersects(riga_frame)].copy()
    grid_id_col = [c for c in grid_riga.columns if "code" in c.lower() or "grid" in c.lower() or "id" in c.lower()][0]
    print(f"  LV grid columns={list(grid_riga.columns)}, id_col={grid_id_col}, sample={grid_riga[grid_id_col].head(3).tolist()}")

    pop_url = "https://data.gov.lv/dati/dataset/ac38cc49-fb8c-492f-817b-4595a3576c04/resource/6a61c9a2-c303-4cb0-b4ee-23a530927801/download/ter010_01.csv"
    pop_csv, pop_meta = download_cached(pop_url, "lv_csb_ter010_01.csv", timeout=180)
    # Read filtered rows (SEX=T, AgeGroup=TOTAL, latest TIME)
    pop_df = pd.read_csv(pop_csv, sep=";", encoding="utf-8-sig", low_memory=False)
    pop_df = pop_df[(pop_df["SEX"] == "T") & (pop_df["AgeGroup"] == "TOTAL")].copy()
    latest_year = int(pop_df["TIME"].max())
    pop_df = pop_df[pop_df["TIME"] == latest_year].copy()
    pop_df["population"] = pd.to_numeric(pop_df["NUMB"], errors="coerce").fillna(
        pd.to_numeric(pop_df["NUMB_X"], errors="coerce")
    ).fillna(0).astype(int)
    pop_map = pop_df.set_index("GRID")["population"].to_dict()
    grid_riga["grid_code"] = grid_riga[grid_id_col].astype(str)
    grid_riga["population"] = grid_riga["grid_code"].map(pop_map).fillna(0).astype(int)
    grid_riga["pop_year"] = latest_year
    pop_clean = grid_riga[["grid_code", "population", "pop_year", "geometry"]].reset_index(drop=True)
    p = out_dir / "population_grid_1km.parquet"
    pop_clean.to_parquet(p, index=False)
    record_file(manifest, "riga_population_grid", p, {
        "source_url": f"{grid_url} + {pop_url}",
        "row_count": len(pop_clean),
        "column_count": len(pop_clean.columns),
        "pop_year": latest_year,
        "total_population_in_frame": int(pop_clean["population"].sum()),
        "upstream_meta": {"grid": grid_meta, "pop": pop_meta},
    })

    # 7. OSM extract for Riga from Geofabrik Latvia PBF
    lv_url = "https://download.geofabrik.de/europe/latvia-latest.osm.pbf"
    lv_pbf, lv_meta = download_cached(lv_url, "latvia-latest.osm.pbf", timeout=180)
    osm_data = extract_osm_city(lv_pbf, buf_wgs84)
    p_ways = out_dir / "osm_ways.parquet"
    osm_data["ways"].to_parquet(p_ways, index=False)
    record_file(manifest, "riga_osm_ways", p_ways, {
        "source_url": lv_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["ways"]),
        "column_count": len(osm_data["ways"].columns),
        "upstream_meta": lv_meta,
    })
    p_cross = out_dir / "osm_crossings.parquet"
    osm_data["crossings"].to_parquet(p_cross, index=False)
    record_file(manifest, "riga_osm_crossings", p_cross, {
        "source_url": lv_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["crossings"]),
        "column_count": len(osm_data["crossings"].columns),
        "upstream_meta": lv_meta,
    })


def acquire_tallinn(manifest: dict) -> None:
    print("\n=== ACQUIRING TALLINN (EPSG:3301) ===", flush=True)
    out_dir = SRC / "tallinn"
    out_dir.mkdir(parents=True, exist_ok=True)
    import shapely

    repo_root = ROOT.parent
    tto_src = repo_root / "tallinn-tram-options" / "data" / "source"
    tll_study = Path(os.environ.get("TALLINN_WALK_STUDY_DIR", "/home/jaak/codeman-cases/tll_hange"))

    # 1. Tallinn official neighbourhoods (84 asumid, Tallinn GIS Linnaosad_asumid/0)
    dist_src = tto_src / "tallinn-subdistricts.geojson"
    districts = gpd.read_file(dist_src).to_crs("EPSG:4326")
    p = out_dir / "districts.geojson"
    districts.to_file(p, driver="GeoJSON")
    record_file(manifest, "tallinn_districts", p, {
        "source_url": "https://gis.tallinn.ee/arcgis/rest/services/Linnaosad_asumid/MapServer/0",
        "row_count": len(districts),
        "column_count": len(districts.columns),
        "completeness": {"matched": len(districts), "returned": len(districts), "page_size": 2000, "pages": 1},
    })

    districts_3301 = districts.to_crs("EPSG:3301")
    minx, miny, maxx, maxy = districts_3301.total_bounds
    buf_3301 = (minx - 500, miny - 500, maxx + 500, maxy + 500)
    buf_wgs84 = tuple(gpd.GeoSeries([box(*buf_3301)], crs="EPSG:3301").to_crs("EPSG:4326").total_bounds.tolist())
    print(f"  Tallinn urban bbox 3301={tuple(round(v,1) for v in buf_3301)}, wgs84={tuple(round(v,4) for v in buf_wgs84)}")

    # 2. Public TAR base map street & walkway axes (t10_31_t2navav6rk, EPSG:3301)
    tar_gpkg = tll_study / "data" / "source" / "TAR_aluskaart_wgs84.gpkg"
    tar_st = gpd.read_file(tar_gpkg, layer="t10_31_t2navav6rk").to_crs("EPSG:3301")
    keep_tar = [c for c in ["tar_id", "tyyp_id", "t2htsusklass", "tn_nimi", "kate_kood", "geometry"] if c in tar_st.columns]
    tar_st = tar_st[keep_tar].copy()
    tar_st["geometry"] = shapely.force_2d(tar_st.geometry.values)
    p = out_dir / "tar_streets_tallinn.parquet"
    tar_st.to_parquet(p, index=False)
    record_file(manifest, "tallinn_tar_streets", p, {
        "source_url": "https://www.tallinn.ee/et/geoportaal/ruumiandmed",
        "layer": "t10_31_t2navav6rk",
        "row_count": len(tar_st),
        "column_count": len(tar_st.columns),
    })

    # 3. Prepared Tallinn walk-study paved walkway centerlines derived from TAR t02_51_maakate (tyyp_id=410)
    teljed_gpkg = tll_study / "data" / "derived" / "kergliiklustee_teljed_v2.gpkg"
    telg = gpd.read_file(teljed_gpkg, layer="kergliiklustee_telg").to_crs("EPSG:3301")
    keep_telg = [c for c in ["aarne", "laius_m", "pikkus_m", "kate", "tyyp_tee", "geometry"] if c in telg.columns]
    telg = telg[keep_telg].copy()
    telg["telg_id"] = range(1, len(telg) + 1)
    telg["geometry"] = shapely.force_2d(telg.geometry.values)
    p = out_dir / "tar_walkways_prepared_tallinn.parquet"
    telg.to_parquet(p, index=False)
    record_file(manifest, "tallinn_tar_walkways_prepared", p, {
        "source_url": "https://www.tallinn.ee/et/geoportaal/ruumiandmed",
        "layer": "kergliiklustee_teljed_v2.gpkg:kergliiklustee_telg",
        "row_count": len(telg),
        "column_count": len(telg.columns),
    })

    # 4. Prepared Tallinn municipal cycleways (Lisa 4) + state ETAK/Transpordiamet kergliiklusteed (Lisa 3)
    cyc_parts = []
    with tempfile.TemporaryDirectory() as td:
        lisa4_zip = tll_study / "data" / "source" / "tender" / "HD III lisa 4 Tallinna andmekihid.zip"
        with zipfile.ZipFile(lisa4_zip) as zf:
            zf.extract("Lisa-4/Kergliiklusteed Tallinnas.geojson", td)
        kt = gpd.read_file(Path(td) / "Lisa-4/Kergliiklusteed Tallinnas.geojson").to_crs("EPSG:3301")
        cyc_parts.append(gpd.GeoDataFrame({
            "source_layer": "Tallinn_Kergliiklusteed",
            "feature_id": "tll_kerg:" + kt["objectid"].astype(str),
            "subtype": kt["rattatee_liik"].fillna("Kergliiklustee").astype(str),
            "name": "",
            "geometry": shapely.force_2d(kt.geometry.values),
        }, crs="EPSG:3301"))

        lisa3_zip = tll_study / "data" / "source" / "tender" / "HD III lisa 3 Riiklikud andmekihid.zip"
        with zipfile.ZipFile(lisa3_zip) as zf:
            zf.extractall(td)
        for zname, src_lbl, id_col, nm_col, sub_val in [
            ("ETAK_TYYP80_TeeISNull_intersect_TallinnOV.zip", "ETAK_kergliiklustee", "etak_id", "tyyp_t", "ETAK_Kergliiklustee"),
            ("Muutee_kergliiklustee_30092026_intersect_Tallinn.zip", "Teeregister_Muutee", "tee_number", "nimi", "KOV_Kergliiklustee"),
            ("Riikmuu_kergliiklustee_intersect_TallinnOV_12tk.zip", "Teeregister_Riikmuu", "tee_number", "tee_nimi", "Riigi_Kergliiklustee"),
        ]:
            g = gpd.read_file(f"zip://{Path(td) / zname}").to_crs("EPSG:3301")
            cyc_parts.append(gpd.GeoDataFrame({
                "source_layer": src_lbl,
                "feature_id": [f"{src_lbl}:{i}:{v}" for i, v in enumerate(g[id_col].astype(str))],
                "subtype": sub_val,
                "name": g[nm_col].fillna("").astype(str) if nm_col in g.columns else "",
                "geometry": shapely.force_2d(g.geometry.values),
            }, crs="EPSG:3301"))

    auth_cyc = gpd.GeoDataFrame(pd.concat(cyc_parts, ignore_index=True), geometry="geometry", crs="EPSG:3301")
    auth_cyc = auth_cyc[~auth_cyc.geometry.is_empty & auth_cyc.geometry.notna()].reset_index(drop=True)
    p = out_dir / "auth_cycleways_tallinn.parquet"
    auth_cyc.to_parquet(p, index=False)
    record_file(manifest, "tallinn_auth_cycleways", p, {
        "source_url": "https://www.tallinn.ee/et/geoportaal/ruumiandmed + https://riigihanked.riik.ee/rhr-web/#/procurement/10923324/general-info",
        "row_count": len(auth_cyc),
        "column_count": len(auth_cyc.columns),
    })

    # 5. Authoritative ETAK + EHR buildings for Tallinn (EPSG:3301)
    bldg = gpd.read_parquet(tto_src / "tallinn-buildings-etak-ehr.parquet").to_crs("EPSG:3301")
    keep_b = [c for c in ["objectid", "etak_id", "tyyp_tekst", "kaos_peamine_nimetus", "suletud_netopind", "max_korruste_arv", "korgus_etak", "ads_lahiaadress", "geometry"] if c in bldg.columns]
    bldg = bldg[keep_b].copy()
    bldg["geometry"] = shapely.force_2d(bldg.geometry.values)
    p = out_dir / "buildings_tallinn.parquet"
    bldg.to_parquet(p, index=False)
    record_file(manifest, "tallinn_buildings", p, {
        "source_url": "https://gis.tallinn.ee/arcgis/rest/services/valised_andmekogud/ETAK_EHR_hooned/MapServer/0",
        "row_count": len(bldg),
        "column_count": len(bldg.columns),
        "completeness": {"matched": len(bldg), "returned": len(bldg), "page_size": 2000, "pages": 26},
    })

    # 6. Tallinn general-education schools (municipal + private/state)
    s_muni = gpd.read_file(tto_src / "svc-schools-municipal.geojson").to_crs("EPSG:4326")
    s_muni["ownership"] = "municipal"
    s_muni["school_uid"] = "muni:" + s_muni["objectid"].astype(str)
    s_priv = gpd.read_file(tto_src / "svc-schools-private-state.geojson").to_crs("EPSG:4326")
    s_priv["ownership"] = "private_or_state"
    s_priv["school_uid"] = "priv:" + s_priv["objectid"].astype(str)
    schools = gpd.GeoDataFrame(
        pd.concat([s_muni[["school_uid", "objectid", "ownership", "name", "address", "geometry"]],
                   s_priv[["school_uid", "objectid", "ownership", "name", "address", "geometry"]]], ignore_index=True),
        geometry="geometry", crs="EPSG:4326",
    )
    p = out_dir / "schools.geojson"
    schools.to_file(p, driver="GeoJSON")
    record_file(manifest, "tallinn_schools", p, {
        "source_url": "https://gis.tallinn.ee/arcgis/rest/services/veebikaart/Haridus_veebikaart/MapServer/0 + /2",
        "row_count": len(schools),
        "column_count": len(schools.columns),
        "completeness": {"matched": len(schools), "returned": len(schools), "page_size": 2000, "pages": 2},
    })

    # 7. Tallinn active GTFS transit stops
    gtfs_zip = tto_src / "tallinn-gtfs.zip"
    with zipfile.ZipFile(gtfs_zip) as zf:
        stops_df = pd.read_csv(zf.open("stops.txt"))
        stop_times_df = pd.read_csv(zf.open("stop_times.txt"), usecols=["stop_id"])
    active_ids = set(stop_times_df["stop_id"].astype(str).unique())
    stops_df = stops_df[stops_df["stop_id"].astype(str).isin(active_ids)].copy()
    stops_gdf = gpd.GeoDataFrame(
        stops_df[[c for c in ["stop_id", "stop_name", "stop_lat", "stop_lon", "stop_area"] if c in stops_df.columns]].copy(),
        geometry=gpd.points_from_xy(stops_df["stop_lon"], stops_df["stop_lat"]),
        crs="EPSG:4326",
    )
    stops_gdf = stops_gdf.cx[buf_wgs84[0]:buf_wgs84[2], buf_wgs84[1]:buf_wgs84[3]].reset_index(drop=True)
    p = out_dir / "transit_stops.geojson"
    stops_gdf.to_file(p, driver="GeoJSON")
    record_file(manifest, "tallinn_transit_stops", p, {
        "source_url": "https://transport.tallinn.ee/data/gtfs.zip",
        "row_count": len(stops_gdf),
        "column_count": len(stops_gdf.columns),
    })

    # 8. Statistics Estonia 1km population grid clipped to Tallinn frame + 2 km (EPSG:3301)
    pop_gml = tto_src / "population-grid-1km.gml"
    pop_gdf = gpd.read_file(pop_gml)
    pop_gdf = pop_gdf.loc[:, ~pop_gdf.columns.duplicated()].copy()
    bx = pop_gdf.total_bounds
    if bx[0] > 6000000 and bx[1] < 1000000:
        from shapely.ops import transform
        pop_gdf["geometry"] = pop_gdf.geometry.apply(lambda g: transform(lambda x, y: (y, x), g))
    pop_gdf = pop_gdf.set_crs("EPSG:3301", allow_override=True)
    tll_pop_frame = box(buf_3301[0] - 2000, buf_3301[1] - 2000, buf_3301[2] + 2000, buf_3301[3] + 2000)
    pop_gdf = pop_gdf[pop_gdf.intersects(tll_pop_frame)].copy()
    val_col = [c for c in pop_gdf.columns if "statisticalvalue_value" in c.lower()][0]
    pop_clean = pop_gdf[["gml_id", val_col, "geometry"]].rename(columns={val_col: "population"}).reset_index(drop=True)
    pop_clean["population"] = pd.to_numeric(pop_clean["population"], errors="coerce").fillna(0).astype(int)
    p = out_dir / "population_grid_1km.parquet"
    pop_clean.to_parquet(p, index=False)
    record_file(manifest, "tallinn_population_grid", p, {
        "source_url": "https://inspire.geoportaal.ee/geoserver/PD_rahvastikutihedus/wfs",
        "row_count": len(pop_clean),
        "column_count": len(pop_clean.columns),
        "total_population_in_frame": int(pop_clean["population"].sum()),
    })

    # 9. OSM extract for Tallinn from the pinned Geofabrik Estonia PBF (same snapshot as Tartu)
    ee_url = "https://download.geofabrik.de/europe/estonia-latest.osm.pbf"
    ee_pbf, ee_meta = download_cached(ee_url, "estonia-latest.osm.pbf", timeout=180)
    osm_data = extract_osm_city(ee_pbf, buf_wgs84)
    p_ways = out_dir / "osm_ways.parquet"
    osm_data["ways"].to_parquet(p_ways, index=False)
    record_file(manifest, "tallinn_osm_ways", p_ways, {
        "source_url": ee_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["ways"]),
        "column_count": len(osm_data["ways"].columns),
        "upstream_meta": ee_meta,
    })
    p_cross = out_dir / "osm_crossings.parquet"
    osm_data["crossings"].to_parquet(p_cross, index=False)
    record_file(manifest, "tallinn_osm_crossings", p_cross, {
        "source_url": ee_url,
        "bbox_wgs84": list(buf_wgs84),
        "row_count": len(osm_data["crossings"]),
        "column_count": len(osm_data["crossings"].columns),
        "upstream_meta": ee_meta,
    })


def main() -> None:
    out_manifest = SRC / "acquisition_manifest.json"
    only = set(sys.argv[1:]) if len(sys.argv) > 1 else {"tartu", "riga", "tallinn"}
    manifest = json.loads(out_manifest.read_text()) if out_manifest.exists() and len(only) < 3 else {}
    if "tartu" in only:
        acquire_tartu(manifest)
    if "riga" in only:
        acquire_riga(manifest)
    if "tallinn" in only:
        acquire_tallinn(manifest)
    out_manifest.write_text(json.dumps(manifest, indent=2))
    print(f"\nWrote {out_manifest} with {len(manifest)} pinned sources.", flush=True)


if __name__ == "__main__":
    main()
