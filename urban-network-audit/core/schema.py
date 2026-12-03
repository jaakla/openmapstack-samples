"""Shared city-agnostic data contracts for the Urban Walking Network Quality & Accessibility Audit."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd


@dataclass(frozen=True)
class CityConfig:
    city_id: str
    name: str
    country: str
    analysis_crs: int
    aoi_wgs84: tuple[float, float, float, float]
    center_wgs84: tuple[float, float]
    default_zoom: float
    landmark_name: str
    landmark_wgs84: tuple[float, float]
    landmark_expected_district: str
    ortho_url_template: str
    source_keys: list[str] = field(default_factory=list)
    cycling_policy: dict[str, Any] = field(default_factory=dict)


@dataclass
class CityInputs:
    config: CityConfig
    districts: gpd.GeoDataFrame        # district_id, district_name, geometry (analysis_crs)
    osm_ways: gpd.GeoDataFrame         # osm_id, node_ids, start_node_id, end_node_id, highway, tags..., geometry (analysis_crs)
    osm_crossings: gpd.GeoDataFrame    # osm_node_id, crossing, kerb, tactile_paving, geometry (analysis_crs)
    auth_network: gpd.GeoDataFrame     # auth_id, auth_class ('walkway'|'street'), auth_subtype, auth_source, geometry (analysis_crs)
    buildings: gpd.GeoDataFrame        # building_id, is_residential, weight, address_label, geometry (analysis_crs)
    population_grid: gpd.GeoDataFrame  # cell_id, population, geometry (analysis_crs)
    transit_stops: gpd.GeoDataFrame    # stop_id, stop_name, geometry (analysis_crs)
    schools: gpd.GeoDataFrame          # school_id, school_name, geometry (analysis_crs)
    metadata: dict[str, Any] = field(default_factory=dict)


DEFECT_CLASSES = [
    "disconnected_island",
    "missing_crossing",
    "near_miss_node",
    "auth_osm_mismatch",
    "missing_semantics",
    "building_reach_gap",
]

DEFECT_CLASS_META = {
    "disconnected_island": {
        "label": "Disconnected walkway island",
        "category": "topology",
        "color": "#c2362f",
        "description": "Walkable OSM component (>= 15 m) disconnected from the main urban pedestrian network.",
    },
    "missing_crossing": {
        "label": "Missing road crossing",
        "category": "topology",
        "color": "#d95f02",
        "description": "Dedicated walkway dead-ends facing across an urban carriageway without crossing geometry, forcing > 120 m detour or disconnection.",
    },
    "near_miss_node": {
        "label": "Near-miss / un-noded junction",
        "category": "topology",
        "color": "#b86e00",
        "description": "Walkable paths terminating within 0.3-6 m or crossing on the same level without sharing an OSM node, causing > 80 m detour.",
    },
    "auth_osm_mismatch": {
        "label": "Authoritative-vs-OSM mismatch",
        "category": "conflation",
        "color": "#7b3294",
        "description": "Registered municipal/national walkway or street segment (>= 30 m) with >= 60% of its length > 20 m from any OSM walkable way.",
    },
    "missing_semantics": {
        "label": "Missing pedestrian semantics",
        "category": "semantics",
        "color": "#2c6fbb",
        "description": "Urban arterial/collector street missing sidewalk tagging (without parallel footway) or major walkway (>= 50 m) missing both surface and lighting tags.",
    },
    "building_reach_gap": {
        "label": "Building reach gap",
        "category": "accessibility",
        "color": "#0e7490",
        "description": "Inhabited residential building or address located > 50 m from the connected main walkable network.",
    },
}

CYCLING_DEFECT_CLASSES = [
    "cycle_disconnected_island",
    "cycle_arterial_stress_gap",
    "cycle_steps_barrier",
    "cycle_auth_mismatch",
    "cycle_rough_or_untagged_surface",
    "cycle_dedicated_reach_gap",
]

CYCLING_DEFECT_CLASS_META = {
    "cycle_disconnected_island": {
        "label": "Disconnected bikeway island",
        "category": "continuity",
        "color": "#c2362f",
        "description": "Dedicated cycling component (>= 50 m) disconnected from the main dedicated cycling network.",
    },
    "cycle_arterial_stress_gap": {
        "label": "Unprotected >=50 km/h arterial",
        "category": "protection",
        "color": "#db2777",
        "description": "Urban >=50 km/h primary/secondary/tertiary arterial (>= 60 m) with no on-street bike lane/track (cycleway*=lane/track/separate) and no parallel dedicated bikeway within 22 m.",
    },
    "cycle_steps_barrier": {
        "label": "Steps / dismount barrier",
        "category": "barrier",
        "color": "#d95f02",
        "description": "Stairway or bicycle=dismount barrier within 15 m of a dedicated or low-stress cycling route.",
    },
    "cycle_auth_mismatch": {
        "label": "Registered bikeway missing in OSM",
        "category": "conflation",
        "color": "#7b3294",
        "description": "Official municipal/national cycleway segment (>= 40 m) with >= 60% of its length > 22 m from any OSM dedicated bikeway.",
    },
    "cycle_rough_or_untagged_surface": {
        "label": "Rough or untagged bike surface",
        "category": "surface",
        "color": "#2c6fbb",
        "description": "Dedicated cycling corridor (>= 50 m) with rough/cobblestone/unpaved surface or missing surface tag.",
    },
    "cycle_dedicated_reach_gap": {
        "label": "Dedicated bikeway reach gap",
        "category": "accessibility",
        "color": "#0e7490",
        "description": "Inhabited residential cluster (>= 50 residents in a 500 m cell) located > 250 m from any dedicated cycling path.",
    },
}
