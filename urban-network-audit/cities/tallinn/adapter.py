"""Thin city adapter for Tallinn, Estonia (EPSG:3301) using public TAR and prepared walkway study layers."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
import yaml

from core.schema import CityConfig, CityInputs

TAR_TYPE_LABELS = {
    120: "TAR_120_Magistraal",
    130: "TAR_130_Jaotustänav",
    210: "TAR_210_Kõrvaltänav",
    220: "TAR_220_Veotänav",
    230: "TAR_230_Õueala_juurdepääs",
    240: "TAR_240_Ruumiühendus",
    250: "TAR_250_Jalgtee",
    410: "TAR_410_Kergliiklustee",
    420: "TAR_420_Jalgrattatee",
}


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
    src = root / "data" / "source" / "tallinn"

    districts = gpd.read_file(src / "districts.geojson").to_crs(crs)
    districts["geometry"] = shapely.make_valid(districts.geometry.values)
    districts["district_id"] = districts["asumi_kood_tekst"].astype(str)
    districts["district_name"] = districts["asumi_nimi"].astype(str)
    districts = districts[["district_id", "district_name", "geometry"]].reset_index(drop=True)

    osm_ways = gpd.read_parquet(src / "osm_ways.parquet").to_crs(crs)
    osm_crossings = gpd.read_parquet(src / "osm_crossings.parquet").to_crs(crs)

    # 1. Public TAR street & walkway axes (t10_31_t2navav6rk)
    tar_st = gpd.read_parquet(src / "tar_streets_tallinn.parquet").to_crs(crs).explode(index_parts=False).reset_index(drop=True)
    w_types = set(cfg_raw["tar_walkway_types"])
    s_types = set(cfg_raw["tar_street_types"])
    tar_st = tar_st[tar_st["tyyp_id"].isin(w_types | s_types)].reset_index(drop=True)
    tar_st_norm = gpd.GeoDataFrame({
        "auth_id": [f"tar_st:{i}:{v}" for i, v in enumerate(tar_st["tar_id"].fillna("na").tolist())],
        "auth_class": np.where(tar_st["tyyp_id"].isin(w_types), "walkway", "street"),
        "auth_subtype": tar_st["tyyp_id"].map(TAR_TYPE_LABELS).fillna("TAR_other").astype(str),
        "auth_source": "Tallinn TAR t10_31",
    }, geometry=tar_st.geometry.values, crs=crs)

    # 2. Prepared Tallinn walk-study paved walkway centerlines (derived from TAR t02_51_maakate tyyp_id=410)
    telg = gpd.read_parquet(src / "tar_walkways_prepared_tallinn.parquet").to_crs(crs).explode(index_parts=False).reset_index(drop=True)
    telg_norm = gpd.GeoDataFrame({
        "auth_id": [f"tar_telg:{i}:{v}" for i, v in enumerate(telg["telg_id"].fillna("na").tolist())],
        "auth_class": "walkway",
        "auth_subtype": "TAR_paved_walkway_" + telg["kate"].fillna("paved").astype(str),
        "auth_source": "Tallinn TAR kergliiklustee_teljed",
    }, geometry=telg.geometry.values, crs=crs)

    # 3. Official municipal cycleways (Lisa 4) + state ETAK/Teeregister kergliiklusteed (Lisa 3)
    cyc = gpd.read_parquet(src / "auth_cycleways_tallinn.parquet").to_crs(crs).explode(index_parts=False).reset_index(drop=True)
    cyc_norm = gpd.GeoDataFrame({
        "auth_id": [f"{v}:{i}" for i, v in enumerate(cyc["feature_id"].fillna("na").tolist())],
        "auth_class": "walkway",
        "auth_subtype": cyc["subtype"].astype(str),
        "auth_source": cyc["source_layer"].astype(str),
    }, geometry=cyc.geometry.values, crs=crs)

    auth_network = gpd.GeoDataFrame(
        pd.concat([tar_st_norm, telg_norm, cyc_norm], ignore_index=True),
        geometry="geometry", crs=crs,
    )

    # Authoritative ETAK + EHR buildings (residential / public >= 40 m^2)
    bldg = gpd.read_parquet(src / "buildings_tallinn.parquet").to_crs(crs)
    area_m2 = bldg.geometry.area.to_numpy()
    floors = pd.to_numeric(bldg["max_korruste_arv"], errors="coerce")
    est_floors = np.maximum(1.0, np.round(pd.to_numeric(bldg["korgus_etak"], errors="coerce").fillna(3.0) / 3.0))
    floors_f = floors.fillna(est_floors).clip(lower=1.0).to_numpy()
    net_area = pd.to_numeric(bldg["suletud_netopind"], errors="coerce").to_numpy()
    weight = np.where(np.isfinite(net_area) & (net_area > 20.0), net_area, area_m2 * floors_f)
    is_res = (bldg["tyyp_tekst"] == "Elu- või ühiskondlik hoone") & (area_m2 >= 40.0)
    buildings = gpd.GeoDataFrame({
        "building_id": "etak:" + bldg["etak_id"].fillna(bldg["objectid"]).astype(str),
        "is_residential": is_res.astype(bool),
        "weight": np.where(is_res, weight, 0.0),
        "address_label": bldg["ads_lahiaadress"].fillna("").astype(str),
    }, geometry=bldg.geometry.values, crs=crs)

    pop_grid = gpd.read_parquet(src / "population_grid_1km.parquet").to_crs(crs)
    pop_grid = pop_grid.rename(columns={"gml_id": "cell_id"})[["cell_id", "population", "geometry"]]

    stops = gpd.read_file(src / "transit_stops.geojson").to_crs(crs)
    stops = stops[["stop_id", "stop_name", "geometry"]].copy()
    stops["stop_id"] = stops["stop_id"].astype(str)

    schools_raw = gpd.read_file(src / "schools.geojson").to_crs(crs)
    excl = set(cfg_raw["school_exclude_names"])
    schools = schools_raw[~schools_raw["name"].isin(excl)].copy()
    schools = schools[["school_uid", "name", "geometry"]].rename(
        columns={"school_uid": "school_id", "name": "school_name"}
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
