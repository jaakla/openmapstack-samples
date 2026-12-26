"""Thin city adapter for Tartu, Estonia (EPSG:3301)."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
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
    src = root / "data" / "source" / "tartu"

    districts = gpd.read_file(src / "districts.geojson").to_crs(crs)
    districts = districts[["OBJECTID", "NIMI", "geometry"]].rename(
        columns={"OBJECTID": "district_id", "NIMI": "district_name"}
    )
    districts["district_id"] = districts["district_id"].astype(str)

    osm_ways = gpd.read_parquet(src / "osm_ways.parquet").to_crs(crs)
    osm_crossings = gpd.read_parquet(src / "osm_crossings.parquet").to_crs(crs)

    # Authoritative network = Tartu municipal LI_kergliiklusteed + ETAK walkable roads/paths (tyyp 50, 70, 80)
    kerg = gpd.read_parquet(src / "auth_walkways_tartu.parquet").to_crs(crs).explode(index_parts=False)
    kerg_norm = gpd.GeoDataFrame({
        "auth_id": "kerg:" + kerg["OBJECTID"].astype(str),
        "auth_class": "walkway",
        "auth_subtype": "Liik=" + kerg["Liik"].astype(str),
        "auth_source": "Tartu LI_kergliiklusteed",
    }, geometry=kerg.geometry.values, crs=crs)

    etak_r = gpd.read_parquet(src / "etak_roads.parquet").to_crs(crs).explode(index_parts=False)
    walk_types = set(cfg_raw["etak_walkway_types"])
    street_types = set(cfg_raw["etak_street_types"])
    etak_r = etak_r[etak_r["tyyp"].isin(walk_types | street_types)].copy()
    etak_norm = gpd.GeoDataFrame({
        "auth_id": "etak:" + etak_r["etak_id"].astype(str),
        "auth_class": np.where(etak_r["tyyp"].isin(walk_types), "walkway", "street"),
        "auth_subtype": etak_r["tyyp_tekst"].astype(str),
        "auth_source": "ETAK e_501_tee_j",
    }, geometry=etak_r.geometry.values, crs=crs)
    auth_network = pd.concat([kerg_norm, etak_norm], ignore_index=True)
    auth_network = gpd.GeoDataFrame(auth_network, geometry="geometry", crs=crs)

    # Authoritative ETAK buildings (tyyp == 10: residential/public buildings)
    bldg = gpd.read_parquet(src / "etak_buildings.parquet").to_crs(crs)
    area_m2 = bldg.geometry.area.to_numpy()
    floors = np.maximum(1.0, np.round(pd.to_numeric(bldg["korgus_m"], errors="coerce").fillna(3.0).to_numpy() / 3.0))
    is_res = bldg["tyyp"].isin(cfg_raw["etak_residential_building_types"]) & (area_m2 >= 40.0)
    buildings = gpd.GeoDataFrame({
        "building_id": "etak:" + bldg["etak_id"].astype(str),
        "is_residential": is_res.astype(bool),
        "weight": np.where(is_res, area_m2 * floors, 0.0),
        "address_label": bldg["ads_lahiaadress"].fillna("").astype(str),
    }, geometry=bldg.geometry.values, crs=crs)

    pop_grid = gpd.read_parquet(src / "population_grid_1km.parquet").to_crs(crs)
    pop_grid = pop_grid.rename(columns={"gml_id": "cell_id"})[["cell_id", "population", "geometry"]]

    stops = gpd.read_file(src / "transit_stops.geojson").to_crs(crs)
    stops = stops[["stop_id", "stop_name", "geometry"]].copy()
    stops["stop_id"] = stops["stop_id"].astype(str)

    schools_raw = gpd.read_file(src / "schools.geojson").to_crs(crs)
    excl = set(cfg_raw["school_exclude_names"])
    schools = schools_raw[
        schools_raw["Lopetamise_kp"].isna()
        & schools_raw["Liik"].isin(cfg_raw["school_allowed_liik"])
        & ~schools_raw["Nimi"].isin(excl)
    ].copy()
    schools = schools[["GlobalID", "Nimi", "geometry"]].rename(
        columns={"GlobalID": "school_id", "Nimi": "school_name"}
    ).reset_index(drop=True)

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
