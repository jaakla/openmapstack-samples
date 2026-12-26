"""Conflation, semantic completeness, and building reach defect detectors (Classes 4, 5, 6)."""

from __future__ import annotations

import hashlib

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

from .network import WalkGraph, _clean_str

ARTERIAL_COLLECTOR_HW = {"primary", "secondary", "tertiary"}


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"


def _fast_clip_geoms(geoms: np.ndarray, poly) -> tuple[np.ndarray, np.ndarray]:
    """Clip geometries to poly, calling intersection() only on boundary-crossing features."""
    shapely.prepare(poly)
    inside = shapely.contains_properly(poly, geoms)
    keep = np.where(inside, True, shapely.intersects(poly, geoms))
    boundary = keep & ~inside
    out = geoms.copy()
    if np.any(boundary):
        out[boundary] = shapely.intersection(geoms[boundary], poly)
    return keep, out


def _densified_xy(geoms: np.ndarray, step_m: float = 10.0) -> np.ndarray:
    valid = geoms[~shapely.is_empty(geoms) & ~shapely.is_missing(geoms)]
    if len(valid) == 0:
        return np.empty((0, 2), dtype=np.float64)
    seg = shapely.segmentize(valid, step_m)
    coords = shapely.get_coordinates(seg)
    return coords[:, :2].astype(np.float64)


def allocate_population_to_buildings(
    buildings: gpd.GeoDataFrame,
    population_grid: gpd.GeoDataFrame,
    districts: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    """Dasymetric allocation of 1 km population grid counts to residential buildings/addresses inside urban districts."""
    b = buildings.copy()
    # Keep buildings whose representative point lies inside the urban districts
    rep_pts = gpd.GeoDataFrame(
        {"_bidx": b.index},
        geometry=b.geometry.representative_point(),
        crs=b.crs,
    )
    in_dist = gpd.sjoin(rep_pts, districts[["district_id", "district_name", "geometry"]], how="inner", predicate="within")
    in_dist = in_dist.drop_duplicates(subset=["_bidx"]).set_index("_bidx")

    b = b.loc[in_dist.index].copy()
    b["district_id"] = in_dist["district_id"].values
    b["district_name"] = in_dist["district_name"].values

    # Assign each building centroid to its 1 km population grid cell
    b_pts = gpd.GeoDataFrame({"_bidx": b.index}, geometry=b.geometry.representative_point(), crs=b.crs)
    pop_join = gpd.sjoin(b_pts, population_grid[["cell_id", "population", "geometry"]], how="left", predicate="within")
    pop_join = pop_join.drop_duplicates(subset=["_bidx"]).set_index("_bidx")
    b["cell_id"] = pop_join["cell_id"].values
    b["cell_population"] = pop_join["population"].fillna(0).values

    res_mask = b["is_residential"].astype(bool)
    w = np.where(res_mask, np.maximum(b["weight"].astype(float), 1.0), 0.0)
    b["_alloc_w"] = w

    # Fallback: if a populated cell has no residential-flagged building, share among all buildings in cell
    cell_res_w = b.groupby("cell_id")["_alloc_w"].transform("sum")
    fallback_mask = (b["cell_population"] > 0) & (cell_res_w == 0)
    b.loc[fallback_mask, "_alloc_w"] = np.maximum(b.loc[fallback_mask, "weight"].astype(float), 1.0)
    cell_tot_w = b.groupby("cell_id")["_alloc_w"].transform("sum")

    b["est_residents"] = np.where(
        cell_tot_w > 0,
        b["cell_population"] * (b["_alloc_w"] / cell_tot_w),
        0.0,
    )
    b = b.drop(columns=["_alloc_w"])
    # Keep inhabited or residential buildings for reach & accessibility audit
    return b[(b["is_residential"]) | (b["est_residents"] > 0)].reset_index(drop=True)


def detect_conflation_semantic_and_reach_defects(
    city_id: str,
    graph: WalkGraph,
    auth_network: gpd.GeoDataFrame,
    inhabited_buildings: gpd.GeoDataFrame,
    params: dict,
) -> tuple[list[dict], gpd.GeoDataFrame, dict]:
    """Detect Classes 4, 5, 6 and compute city-level conflation & semantic coverage metrics."""
    defects: list[dict] = []
    urban_prep = shapely.prepared.prep(graph.urban_union)

    osm_walk = graph.walkable_ways
    osm_ded = osm_walk[osm_walk["is_dedicated_walkway"]]
    osm_main = osm_walk[osm_walk["in_main_component"]]

    osm_walk_xy = _densified_xy(osm_walk.geometry.to_numpy(), step_m=10.0)
    osm_walk_tree = cKDTree(osm_walk_xy)
    osm_ded_xy = _densified_xy(osm_ded.geometry.to_numpy(), step_m=10.0)
    osm_ded_tree = cKDTree(osm_ded_xy) if len(osm_ded_xy) > 0 else None
    osm_main_xy = _densified_xy(osm_main.geometry.to_numpy(), step_m=8.0)
    osm_main_tree = cKDTree(osm_main_xy)

    # ------------------------------------------------------------------
    # CLASS 4: Authoritative-vs-OSM network mismatch
    # ------------------------------------------------------------------
    match_tol_m = float(params.get("conflation_match_tolerance_m", 20.0))
    min_auth_len_m = float(params.get("min_auth_segment_m", 30.0))
    mismatch_frac = float(params.get("conflation_mismatch_fraction", 0.60))

    keep_a, clip_a = _fast_clip_geoms(auth_network.geometry.to_numpy(), graph.urban_union)
    auth_clip = auth_network.loc[keep_a].copy()
    auth_clip["geometry"] = clip_a[keep_a]
    auth_clip = auth_clip[~auth_clip.geometry.is_empty].copy()
    auth_clip["length_m"] = auth_clip.geometry.length

    auth_total_m = 0.0
    auth_matched_m = 0.0
    auth_walkway_total_m = 0.0
    auth_walkway_matched_m = 0.0

    for row in auth_clip.itertuples(index=False):
        geom = row.geometry
        seg_len = float(row.length_m)
        if seg_len < 5.0:
            continue
        pts = _densified_xy(np.array([geom], dtype=object), step_m=12.0)
        if len(pts) == 0:
            continue
        dists, _ = osm_walk_tree.query(pts, k=1)
        matched_share = float((dists <= match_tol_m).mean())
        auth_total_m += seg_len
        auth_matched_m += seg_len * matched_share
        if row.auth_class == "walkway":
            auth_walkway_total_m += seg_len
            auth_walkway_matched_m += seg_len * matched_share

        if seg_len >= min_auth_len_m and (1.0 - matched_share) >= mismatch_frac:
            med_dist = float(np.median(dists))
            rep_pt = geom.representative_point()
            did = _stable_id(f"{city_id}-aut", f"{row.auth_source}:{row.auth_id}")
            unmatched_pct = round((1.0 - matched_share) * 100.0, 1)
            defects.append({
                "defect_id": did,
                "city_id": city_id,
                "defect_class": "auth_osm_mismatch",
                "osm_id": 0,
                "metric_value": round(seg_len, 1),
                "gap_m": round(med_dist, 1),
                "segment_count": 1,
                "severity_score": round(min(100.0, 35.0 + seg_len / 10.0), 1),
                "summary": f"Authoritative {row.auth_class} ({row.auth_source} {row.auth_subtype}, {seg_len:.0f} m) {unmatched_pct:.0f}% >{match_tol_m:.0f} m from OSM",
                "geometry": rep_pt,
            })

    # Reverse coverage: % of urban OSM walkable km within 20 m of authoritative network
    auth_xy = _densified_xy(auth_clip.geometry.to_numpy(), step_m=12.0)
    keep_o, clip_o = _fast_clip_geoms(osm_walk.geometry.to_numpy(), graph.urban_union)
    osm_in_urban = osm_walk.loc[keep_o].copy()
    osm_in_urban["urban_len_m"] = shapely.length(clip_o[keep_o])
    if len(auth_xy) > 0 and len(osm_in_urban) > 0:
        auth_tree = cKDTree(auth_xy)
        osm_pts = _densified_xy(osm_in_urban.geometry.to_numpy(), step_m=15.0)
        rev_dists, _ = auth_tree.query(osm_pts, k=1)
        osm_matched_by_auth_pct = round(float((rev_dists <= match_tol_m).mean()) * 100.0, 2)
    else:
        osm_matched_by_auth_pct = 0.0

    # ------------------------------------------------------------------
    # CLASS 5: Missing pedestrian semantics on core corridors
    # ------------------------------------------------------------------
    min_sem_walkway_m = float(params.get("min_semantic_walkway_m", 50.0))
    parallel_fw_m = float(params.get("parallel_footway_tolerance_m", 18.0))

    total_walkway_km = 0.0
    surface_tagged_km = 0.0
    lit_tagged_km = 0.0
    arterial_km = 0.0
    arterial_sidewalk_or_fw_km = 0.0

    for row in osm_in_urban.itertuples(index=False):
        ulen = float(row.urban_len_m)
        if ulen < 5.0:
            continue
        hw = row.hw_clean
        surface = _clean_str(getattr(row, "surface", ""))
        lit = _clean_str(getattr(row, "lit", ""))
        sw = _clean_str(getattr(row, "sidewalk", ""))
        sw_l = _clean_str(getattr(row, "sidewalk_left", ""))
        sw_r = _clean_str(getattr(row, "sidewalk_right", ""))
        sw_b = _clean_str(getattr(row, "sidewalk_both", ""))
        has_sidewalk_tag = bool(sw or sw_l or sw_r or sw_b)

        if row.is_dedicated_walkway:
            total_walkway_km += ulen / 1000.0
            if surface:
                surface_tagged_km += ulen / 1000.0
            if lit:
                lit_tagged_km += ulen / 1000.0
            if ulen >= min_sem_walkway_m and (not surface) and (not lit):
                rep_pt = row.geometry.representative_point()
                if urban_prep.contains(rep_pt):
                    did = _stable_id(f"{city_id}-sem", f"walk:{row.osm_id}")
                    defects.append({
                        "defect_id": did,
                        "city_id": city_id,
                        "defect_class": "missing_semantics",
                        "osm_id": int(row.osm_id),
                        "metric_value": round(ulen, 1),
                        "gap_m": 0.0,
                        "segment_count": 1,
                        "severity_score": round(min(90.0, 25.0 + ulen / 15.0), 1),
                        "summary": f"Major {hw} ({ulen:.0f} m) missing both surface and lighting (lit) tags",
                        "geometry": rep_pt,
                    })

        if hw in ARTERIAL_COLLECTOR_HW:
            arterial_km += ulen / 1000.0
            has_parallel_fw = False
            if osm_ded_tree is not None:
                pts = _densified_xy(np.array([row.geometry], dtype=object), step_m=15.0)
                if len(pts) > 0:
                    d_fw, _ = osm_ded_tree.query(pts, k=1)
                    has_parallel_fw = float((d_fw <= parallel_fw_m).mean()) >= 0.5
            if has_sidewalk_tag or has_parallel_fw:
                arterial_sidewalk_or_fw_km += ulen / 1000.0
            elif ulen >= 40.0:
                rep_pt = row.geometry.representative_point()
                if urban_prep.contains(rep_pt):
                    did = _stable_id(f"{city_id}-sem", f"art:{row.osm_id}")
                    defects.append({
                        "defect_id": did,
                        "city_id": city_id,
                        "defect_class": "missing_semantics",
                        "osm_id": int(row.osm_id),
                        "metric_value": round(ulen, 1),
                        "gap_m": 0.0,
                        "segment_count": 1,
                        "severity_score": round(min(95.0, 40.0 + ulen / 12.0), 1),
                        "summary": f"Urban {hw} road ({ulen:.0f} m) lacks sidewalk=* tag and has no parallel footway within {parallel_fw_m:.0f} m",
                        "geometry": rep_pt,
                    })

    # ------------------------------------------------------------------
    # CLASS 6: Building reach gap
    # ------------------------------------------------------------------
    reach_gap_m = float(params.get("building_reach_gap_m", 50.0))
    b = inhabited_buildings.copy()
    rep_pts = b.geometry.representative_point()
    b_xy = np.column_stack([rep_pts.x.to_numpy(), rep_pts.y.to_numpy()])

    # Measure centroid distance to main walkable network & dedicated walkway; for polygons also refine via boundary
    d_main, _ = osm_main_tree.query(b_xy, k=1)
    if osm_ded_tree is not None:
        d_ded, _ = osm_ded_tree.query(b_xy, k=1)
    else:
        d_ded = np.full(len(b), np.nan)

    # For polygon buildings exceeding threshold at centroid, measure exact geometry distance to nearby OSM ways
    # so large apartment blocks aren't falsely penalized for their centroid being 30 m inside the footprint.
    b_geoms = b.geometry.to_numpy()
    is_poly = np.array([g.geom_type in ("Polygon", "MultiPolygon") for g in b_geoms])
    over_idx = np.nonzero((d_main > reach_gap_m) & is_poly)[0]
    if len(over_idx) > 0:
        main_geoms = osm_main.geometry.to_numpy()
        main_stree = shapely.STRtree(main_geoms)
        for idx in over_idx:
            g = b_geoms[idx]
            near = main_stree.query(g.buffer(reach_gap_m + 30.0))
            if len(near) > 0:
                exact_d = float(min(g.distance(main_geoms[j]) for j in near))
                d_main[idx] = min(d_main[idx], exact_d)

    b["dist_main_walk_m"] = np.round(d_main, 1)
    b["dist_ded_walkway_m"] = np.round(d_ded, 1)
    b["reach_gap"] = b["dist_main_walk_m"] > reach_gap_m

    gap_bldgs = b[b["reach_gap"]].copy()
    for row in gap_bldgs.itertuples(index=False):
        pt = row.geometry.representative_point()
        did = _stable_id(f"{city_id}-brg", f"{row.building_id}")
        res_est = float(row.est_residents)
        addr = str(row.address_label or row.building_id)
        defects.append({
            "defect_id": did,
            "city_id": city_id,
            "defect_class": "building_reach_gap",
            "osm_id": 0,
            "metric_value": round(float(row.dist_main_walk_m), 1),
            "gap_m": round(float(row.dist_main_walk_m), 1),
            "segment_count": 1,
            "affected_residents": round(res_est, 1),
            "severity_score": round(min(100.0, 30.0 + res_est * 1.5 + float(row.dist_main_walk_m) / 5.0), 1),
            "summary": f"Residential building/address ({addr}) is {row.dist_main_walk_m:.0f} m from main walkable network (~{res_est:.0f} residents)",
            "geometry": pt,
        })

    metrics = {
        "auth_total_km": round(auth_total_m / 1000.0, 2),
        "auth_matched_osm_pct": round(100.0 * auth_matched_m / auth_total_m, 2) if auth_total_m > 0 else 0.0,
        "auth_walkway_total_km": round(auth_walkway_total_m / 1000.0, 2),
        "auth_walkway_matched_osm_pct": round(100.0 * auth_walkway_matched_m / auth_walkway_total_m, 2) if auth_walkway_total_m > 0 else 0.0,
        "osm_matched_by_auth_pct": osm_matched_by_auth_pct,
        "osm_walkway_km": round(total_walkway_km, 2),
        "walkway_surface_tagged_pct": round(100.0 * surface_tagged_km / total_walkway_km, 2) if total_walkway_km > 0 else 0.0,
        "walkway_lit_tagged_pct": round(100.0 * lit_tagged_km / total_walkway_km, 2) if total_walkway_km > 0 else 0.0,
        "arterial_km": round(arterial_km, 2),
        "arterial_sidewalk_coverage_pct": round(100.0 * arterial_sidewalk_or_fw_km / arterial_km, 2) if arterial_km > 0 else 0.0,
        "buildings_total": int(len(b)),
        "buildings_within_reach_pct": round(100.0 * float((~b["reach_gap"]).mean()), 2) if len(b) > 0 else 0.0,
        "residents_total": round(float(b["est_residents"].sum()), 0),
        "residents_in_reach_gap": round(float(gap_bldgs["est_residents"].sum()), 0),
    }

    return defects, b, metrics
