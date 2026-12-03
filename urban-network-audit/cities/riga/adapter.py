"""Thin city adapter for Riga, Latvia (EPSG:3059 LKS-92)."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

from core.schema import CityConfig, CityInputs


def load_city(root: Path) -> CityInputs:
    cfg_raw = yaml.safe_load((Path(__file__).parent / "city.yaml").read_text(encoding="utf-8"))
    crs = int(cfg_raw["analysis_crs"])
    cfg = CityConfig(
        city_id=cfg_raw["city_id"],
        name=cfg_raw["name"],
        country=cfg_raw["country"],
        analysis_crs=crs,
        aoi_wgs84=tuple(cfg_raw["aoi_wgs84"]),
        center_wgs84=tuple(cfg_raw["center_wgs84"]),
        default_zoom=float(cfg_raw["default_zoom"]),
        landmark_name=cfg_raw["landmark_name"],
        landmark_wgs84=tuple(cfg_raw["landmark_wgs84"]),
        landmark_expected_district=cfg_raw["landmark_expected_district"],
        ortho_url_template=cfg_raw["ortho_url_template"],
        source_keys=list(cfg_raw["source_keys"]),
        cycling_policy=dict(cfg_raw.get("cycling_policy") or {}),
    )
    src = root / "data" / "source" / "riga"

    districts = gpd.read_file(src / "districts.geojson").to_crs(crs)
    districts["district_id"] = districts["apkaime"].astype(str)
    districts["district_name"] = districts["apkaime"].astype(str)
    districts = districts[["district_id", "district_name", "geometry"]].reset_index(drop=True)

    osm_ways = gpd.read_parquet(src / "osm_ways.parquet").to_crs(crs)
    osm_crossings = gpd.read_parquet(src / "osm_crossings.parquet").to_crs(crs)

    # Authoritative network = Riga built active-mobility infrastructure + Riga official street register (ielas.gpkg)
    velo = gpd.read_parquet(src / "auth_velo_riga.parquet").to_crs(crs).explode(index_parts=False)
    velo = velo[~velo["veloinfra"].isin(cfg_raw["velo_exclude_types"])].copy()
    velo_norm = gpd.GeoDataFrame({
        "auth_id": "velo:" + velo["gid"].astype(str),
        "auth_class": "walkway",
        "auth_subtype": velo["veloinfra"].fillna("").astype(str),
        "auth_source": "Riga Veloinfrastruktura",
    }, geometry=velo.geometry.values, crs=crs)

    streets = gpd.read_parquet(src / "auth_streets_riga.parquet").to_crs(crs).explode(index_parts=False).reset_index(drop=True)
    streets_norm = gpd.GeoDataFrame({
        "auth_id": "iela:" + pd.Series(range(len(streets)), dtype=str),
        "auth_class": "street",
        "auth_subtype": streets["nosaukums"].fillna("unnamed").astype(str),
        "auth_source": "Riga Ielas",
    }, geometry=streets.geometry.values, crs=crs)
    auth_network = gpd.GeoDataFrame(pd.concat([velo_norm, streets_norm], ignore_index=True), geometry="geometry", crs=crs)

    # Authoritative Riga address points (adreses.gpkg)
    addr = gpd.read_parquet(src / "auth_addresses_riga.parquet").to_crs(crs).reset_index(drop=True)
    buildings = gpd.GeoDataFrame({
        "building_id": "addr:" + pd.Series(range(len(addr)), dtype=str),
        "is_residential": True,
        "weight": 1.0,
        "address_label": addr["adrese"].fillna("").astype(str),
    }, geometry=addr.geometry.values, crs=crs)

    pop_grid = gpd.read_parquet(src / "population_grid_1km.parquet").to_crs(crs)
    pop_grid = pop_grid.rename(columns={"grid_code": "cell_id"})[["cell_id", "population", "geometry"]]

    stops = gpd.read_file(src / "transit_stops.geojson").to_crs(crs)
    stops = stops[["stop_id", "stop_name", "geometry"]].copy()
    stops["stop_id"] = stops["stop_id"].astype(str)

    # Official Riga IKSD general-education schools (filtering out sports/music/art/preschool sites)
    iksd = gpd.read_file(src / "schools_iksd.geojson").to_crs(crs)
    names = iksd["izgl_iesta"].fillna("").str.strip()
    keep = (
        names.str.contains(cfg_raw["school_include_regex"], case=False, regex=True)
        & ~names.str.contains(cfg_raw["school_exclude_regex"], case=False, regex=True)
    )
    sch = iksd[keep].copy()
    sch["school_name"] = names[keep]
    sch["school_id"] = "iksd:" + sch["gid"].astype(str)
    sch["geometry"] = sch.geometry.representative_point()
    schools = sch[["school_id", "school_name", "geometry"]].reset_index(drop=True)

    return CityInputs(
        config=cfg,
        districts=districts,
        osm_ways=osm_ways,
        osm_crossings=osm_crossings,
        auth_network=auth_network,
        buildings=buildings,
        population_grid=pop_grid,
        transit_stops=stops,
        schools=schools,
    )
