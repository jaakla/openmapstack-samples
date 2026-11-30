"""Shared city audit orchestrator: runs the identical audit & accessibility pipeline on any CityInputs."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import Point

from .accessibility import evaluate_accessibility_impact
from .conflation import allocate_population_to_buildings, detect_conflation_semantic_and_reach_defects
from .cycling import CyclingAuditResult, audit_city_cycling
from .network import WalkGraph, build_walk_graph, detect_topology_defects
from .precision import build_stratified_sample, evaluate_precision_reviews
from .schema import DEFECT_CLASSES, CityInputs
from .scorecard import compute_city_scorecard

log = logging.getLogger("audit")


@dataclass
class CityAuditResult:
    city_id: str
    city_name: str
    analysis_crs: int
    runtime_s: float
    graph: WalkGraph
    graph_stats: dict
    conflation_metrics: dict
    access_summary: dict
    defects_metric: gpd.GeoDataFrame
    defects_wgs84: gpd.GeoDataFrame
    districts_summary: gpd.GeoDataFrame
    buildings_scored: gpd.GeoDataFrame
    sample_df: pd.DataFrame
    precision_df: pd.DataFrame
    precision_summary: dict
    scorecard: dict
    landmark_check: dict
    cycling: CyclingAuditResult


def audit_city(inputs: CityInputs, params: dict, root: Path) -> CityAuditResult:
    t0 = time.perf_counter()
    cfg = inputs.config
    cid = cfg.city_id
    crs = cfg.analysis_crs
    log.info("[%s] starting audit in EPSG:%d ...", cid, crs)

    # Landmark CRS sanity check (known real-world coordinate in WGS84 -> local CRS -> district polygon)
    lm_pt = gpd.GeoSeries([Point(*cfg.landmark_wgs84)], crs="EPSG:4326").to_crs(crs).iloc[0]
    lm_hits = inputs.districts[inputs.districts.contains(lm_pt)]["district_name"].tolist()
    landmark_check = {
        "landmark": cfg.landmark_name,
        "expected_district": cfg.landmark_expected_district,
        "matched_districts": lm_hits,
        "ok": cfg.landmark_expected_district in lm_hits,
    }

    # 1. Build OSM walkable graph
    graph = build_walk_graph(inputs.osm_ways, inputs.districts)
    from .conflation import _fast_clip_geoms
    keep_u, clip_u = _fast_clip_geoms(graph.walkable_ways.geometry.to_numpy(), graph.urban_union)
    in_urban = graph.walkable_ways.loc[keep_u].copy()
    in_urban["ulen"] = shapely.length(clip_u[keep_u])
    tot_km = float(in_urban["ulen"].sum()) / 1000.0
    main_km = float(in_urban.loc[in_urban["in_main_component"], "ulen"].sum()) / 1000.0
    ded_km = float(in_urban.loc[in_urban["is_dedicated_walkway"], "ulen"].sum()) / 1000.0
    graph_stats = {
        "nodes": int(len(graph.node_ids)),
        "edges": int(len(graph.edge_u)),
        "components": int(len(np.unique(graph.component_id))),
        "total_walkable_km": round(tot_km, 2),
        "main_component_km": round(main_km, 2),
        "main_component_len_pct": round(100.0 * main_km / tot_km, 2) if tot_km > 0 else 0.0,
        "dedicated_walkway_km": round(ded_km, 2),
    }
    log.info("[%s] graph: %d nodes, %.1f km walkable (%.1f%% main component)", cid, graph_stats["nodes"], tot_km, graph_stats["main_component_len_pct"])

    # 2. Detect topology defects (Classes 1-3) + candidate repair bridges
    topo_defects, bridges = detect_topology_defects(cid, graph, inputs.osm_crossings, params)
    log.info("[%s] topology defects=%d, candidate bridges=%d", cid, len(topo_defects), len(bridges))

    # 3. Allocate population to residential buildings & detect conflation/semantic/reach defects (Classes 4-6)
    inhabited = allocate_population_to_buildings(inputs.buildings, inputs.population_grid, inputs.districts)
    other_defects, buildings_reach, conflation_metrics = detect_conflation_semantic_and_reach_defects(
        cid, graph, inputs.auth_network, inhabited, params
    )
    log.info("[%s] conflation/semantic/reach defects=%d, inhabited=%d (%.0f residents)",
             cid, len(other_defects), len(buildings_reach), conflation_metrics["residents_total"])

    # 4. Dual-graph accessibility impact (as-mapped OSM vs topology-repaired)
    buildings_scored, access_summary = evaluate_accessibility_impact(
        graph, bridges, buildings_reach, inputs.transit_stops, inputs.schools, params
    )
    log.info("[%s] accessibility: transit 5min %.1f%% -> %.1f%%, school 15min %.1f%% -> %.1f%%",
             cid,
             access_summary["transit_raw_served_pct"].get(str(access_summary["canonical_transit_min"]), 0.0),
             access_summary["transit_rep_served_pct"].get(str(access_summary["canonical_transit_min"]), 0.0),
             access_summary["school_raw_served_pct"].get(str(access_summary["canonical_school_min"]), 0.0),
             access_summary["school_rep_served_pct"].get(str(access_summary["canonical_school_min"]), 0.0))

    # 5. Combine defects, attach district names and nearby resident exposure
    all_defects = topo_defects + other_defects
    if all_defects:
        defects_gdf = gpd.GeoDataFrame(all_defects, geometry="geometry", crs=crs)
    else:
        defects_gdf = gpd.GeoDataFrame(
            columns=["defect_id", "city_id", "defect_class", "osm_id", "metric_value", "gap_m",
                     "segment_count", "severity_score", "summary", "geometry"],
            geometry="geometry",
            crs=crs,
        )
    if "affected_residents" not in defects_gdf.columns:
        defects_gdf["affected_residents"] = np.nan

    # Estimate nearby residents within 150 m for non-building-reach defects so all defects can be ranked by population impact
    if len(defects_gdf) > 0 and len(buildings_scored) > 0:
        from scipy.spatial import cKDTree
        b_pts = buildings_scored.geometry.representative_point()
        b_xy = np.column_stack([b_pts.x.to_numpy(), b_pts.y.to_numpy()])
        b_pop = buildings_scored["est_residents"].to_numpy(dtype=np.float64)
        b_tree = cKDTree(b_xy)
        d_xy = np.column_stack([defects_gdf.geometry.x.to_numpy(), defects_gdf.geometry.y.to_numpy()])
        need_pop = defects_gdf["affected_residents"].isna().to_numpy()
        if np.any(need_pop):
            nbr_lists = b_tree.query_ball_point(d_xy[need_pop], r=150.0)
            est = [round(float(b_pop[idx_list].sum()), 0) if idx_list else 0.0 for idx_list in nbr_lists]
            defects_gdf.loc[need_pop, "affected_residents"] = est
    defects_gdf["affected_residents"] = defects_gdf["affected_residents"].fillna(0.0).astype(float)

    # Spatial join defects -> districts
    dj = gpd.sjoin(defects_gdf[["defect_id", "geometry"]], inputs.districts[["district_id", "district_name", "geometry"]], how="left", predicate="within")
    dj = dj.drop_duplicates(subset=["defect_id"]).set_index("defect_id")
    defects_gdf["district_id"] = defects_gdf["defect_id"].map(dj["district_id"]).fillna("outside")
    defects_gdf["district_name"] = defects_gdf["defect_id"].map(dj["district_name"]).fillna("Outside districts")

    # Deterministic ordering
    defects_gdf = defects_gdf.sort_values(["defect_class", "severity_score", "defect_id"], ascending=[True, False, True]).reset_index(drop=True)
    defects_wgs84 = defects_gdf.to_crs("EPSG:4326")

    # 6. Stratified review sample & precision evaluation
    per_class = int(params.get("review_sample_per_class", 12))
    sample_df = build_stratified_sample(defects_wgs84, cfg, per_class=per_class)
    review_csv = root / "reviews" / f"{cid}_defect_review.csv"
    merged_sample, precision_df, precision_summary = evaluate_precision_reviews(sample_df, review_csv, cid)

    # 7. District-level summary GeoDataFrame (EPSG:4326 for map + table)
    dist_rows = []
    ct_min = access_summary["canonical_transit_min"]
    cs_min = access_summary["canonical_school_min"]
    for drow in inputs.districts.itertuples(index=False):
        dname = drow.district_name
        sub_d = defects_gdf[defects_gdf["district_name"] == dname]
        sub_b = buildings_scored[buildings_scored["district_name"] == dname]
        pop_sum = float(sub_b["est_residents"].sum())
        area_km2 = round(float(drow.geometry.area) / 1e6, 2)
        t_raw_pct = round(100.0 * float(sub_b.loc[sub_b["transit_raw_min"] <= ct_min, "est_residents"].sum()) / pop_sum, 1) if pop_sum > 0 else 0.0
        t_rep_pct = round(100.0 * float(sub_b.loc[sub_b["transit_rep_min"] <= ct_min, "est_residents"].sum()) / pop_sum, 1) if pop_sum > 0 else 0.0
        s_raw_pct = round(100.0 * float(sub_b.loc[sub_b["school_raw_min"] <= cs_min, "est_residents"].sum()) / pop_sum, 1) if pop_sum > 0 else 0.0
        s_rep_pct = round(100.0 * float(sub_b.loc[sub_b["school_rep_min"] <= cs_min, "est_residents"].sum()) / pop_sum, 1) if pop_sum > 0 else 0.0
        rec = {
            "city_id": cid,
            "city_name": cfg.name,
            "district_id": drow.district_id,
            "district_name": dname,
            "area_km2": area_km2,
            "residents_est": int(round(pop_sum)),
            "buildings_count": int(len(sub_b)),
            "defects_total": int(len(sub_d)),
            "defects_per_km2": round(len(sub_d) / max(area_km2, 0.05), 1),
            "topology_defects": int(sub_d["defect_class"].isin(["disconnected_island", "missing_crossing", "near_miss_node"]).sum()),
            "auth_osm_mismatch": int((sub_d["defect_class"] == "auth_osm_mismatch").sum()),
            "missing_semantics": int((sub_d["defect_class"] == "missing_semantics").sum()),
            "building_reach_gap": int((sub_d["defect_class"] == "building_reach_gap").sum()),
            "transit_5min_raw_pct": t_raw_pct,
            "transit_5min_rep_pct": t_rep_pct,
            "school_15min_raw_pct": s_raw_pct,
            "school_15min_rep_pct": s_rep_pct,
            "geometry": drow.geometry,
        }
        dist_rows.append(rec)

    districts_summary = gpd.GeoDataFrame(dist_rows, geometry="geometry", crs=crs).to_crs("EPSG:4326")
    districts_summary = districts_summary.sort_values(["defects_total", "district_name"], ascending=[False, True]).reset_index(drop=True)

    defect_counts = {c: int((defects_gdf["defect_class"] == c).sum()) for c in DEFECT_CLASSES}
    scorecard = compute_city_scorecard(
        cid, cfg.name, crs, graph_stats, conflation_metrics, access_summary, defect_counts, precision_summary
    )

    # 8. Country-law & real-practice 3-tier cycling audit (with 6 cycling defect classes)
    cycling_res = audit_city_cycling(inputs, buildings_scored, params)
    # Attach cycling defect & gap metrics onto district polygons so the map choropleth supports Walk vs Cycling modes
    cyc_d_map = cycling_res.district_summary.set_index("district_name")
    districts_summary["cycling_defects_total"] = districts_summary["district_name"].map(cyc_d_map["cycling_defects_total"]).fillna(0).astype(int)
    districts_summary["cycling_defects_per_km2"] = districts_summary["district_name"].map(cyc_d_map["cycling_defects_per_km2"]).fillna(0.0).astype(float)
    districts_summary["dedicated_cycle_km"] = districts_summary["district_name"].map(cyc_d_map["dedicated_cycle_km"]).fillna(0.0).astype(float)
    districts_summary["arterial_gap_km"] = districts_summary["district_name"].map(cyc_d_map["arterial_gap_km"]).fillna(0.0).astype(float)
    log.info("[%s] cycling: dedicated=%.1f km (%.1f%% main), arterial_gaps=%.1f km, defects=%d, school 10min %.1f%% -> %.1f%% -> %.1f%%, index=%.1f",
             cid, cycling_res.scorecard["dedicated_cycle_km"], cycling_res.scorecard["dedicated_main_comp_pct"],
             cycling_res.scorecard["arterial_gap_km"], cycling_res.scorecard["cycling_defects_total"],
             cycling_res.scorecard["school_10min_dedicated_pct"],
             cycling_res.scorecard["school_10min_low_stress_pct"], cycling_res.scorecard["school_10min_everyday_pct"],
             cycling_res.scorecard["cycling_quality_index"])

    runtime_s = time.perf_counter() - t0
    log.info("[%s] finished in %.2fs | total_defects=%d | overall_index=%.1f",
             cid, runtime_s, scorecard["total_defects"], scorecard["overall_quality_index"])

    return CityAuditResult(
        city_id=cid,
        city_name=cfg.name,
        analysis_crs=crs,
        runtime_s=runtime_s,
        graph=graph,
        graph_stats=graph_stats,
        conflation_metrics=conflation_metrics,
        access_summary=access_summary,
        defects_metric=defects_gdf,
        defects_wgs84=defects_wgs84,
        districts_summary=districts_summary,
        buildings_scored=buildings_scored,
        sample_df=merged_sample,
        precision_df=precision_df,
        precision_summary=precision_summary,
        scorecard=scorecard,
        landmark_check=landmark_check,
        cycling=cycling_res,
    )
