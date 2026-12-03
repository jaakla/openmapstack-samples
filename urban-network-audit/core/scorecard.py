"""Benchmark scorecard synthesis and cross-city portability accounting."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def _count_nonblank_lines(path: Path) -> int:
    if not path.exists():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    return sum(1 for ln in lines if ln.strip() and not ln.strip().startswith("#"))


def compute_city_scorecard(
    city_id: str,
    city_name: str,
    analysis_crs: int,
    graph_stats: dict,
    conflation_metrics: dict,
    access_summary: dict,
    defect_counts: dict[str, int],
    precision_summary: dict,
) -> dict:
    """Compute standardized 0-100 sub-scores and overall Network Quality & Accessibility Index."""
    # 1. Topology score (0-100): share of OSM walkable km in main component + inverse defect density
    main_comp_pct = float(graph_stats["main_component_len_pct"])
    total_km = max(float(graph_stats["total_walkable_km"]), 1.0)
    topo_defects = (
        defect_counts.get("disconnected_island", 0)
        + defect_counts.get("missing_crossing", 0)
        + defect_counts.get("near_miss_node", 0)
    )
    topo_density_per_10km = topo_defects / (total_km / 10.0)
    topology_score = round(max(0.0, min(100.0, 0.55 * main_comp_pct + 0.45 * max(0.0, 100.0 - topo_density_per_10km * 12.0))), 1)

    # 2. Authoritative alignment score (0-100): harmonic mean of auth->OSM and OSM->auth coverage
    a2o = float(conflation_metrics["auth_matched_osm_pct"])
    o2a = float(conflation_metrics["osm_matched_by_auth_pct"])
    conflation_score = round((2 * a2o * o2a / (a2o + o2a)) if (a2o + o2a) > 0 else 0.0, 1)

    # 3. Semantic completeness score (0-100): average of walkway surface, walkway lit, and arterial sidewalk/footway coverage
    semantic_score = round((
        float(conflation_metrics["walkway_surface_tagged_pct"])
        + float(conflation_metrics["walkway_lit_tagged_pct"])
        + float(conflation_metrics["arterial_sidewalk_coverage_pct"])
    ) / 3.0, 1)

    # 4. Accessibility score (0-100): weighted blend of 5-min transit reach, 15-min school reach, and building network reach
    t5 = float(access_summary["transit_raw_served_pct"].get(str(access_summary["canonical_transit_min"]), 0.0))
    s15 = float(access_summary["school_raw_served_pct"].get(str(access_summary["canonical_school_min"]), 0.0))
    breach = float(conflation_metrics["buildings_within_reach_pct"])
    accessibility_score = round(0.40 * t5 + 0.35 * s15 + 0.25 * breach, 1)

    overall_index = round(
        0.30 * topology_score
        + 0.25 * conflation_score
        + 0.20 * semantic_score
        + 0.25 * accessibility_score,
        1,
    )

    return {
        "city_id": city_id,
        "city_name": city_name,
        "analysis_crs": f"EPSG:{analysis_crs}",
        "osm_walkable_km": round(total_km, 2),
        "main_component_pct": round(main_comp_pct, 2),
        "total_defects": int(sum(defect_counts.values())),
        "topology_defects": int(topo_defects),
        "auth_osm_mismatch": int(defect_counts.get("auth_osm_mismatch", 0)),
        "missing_semantics": int(defect_counts.get("missing_semantics", 0)),
        "building_reach_gap": int(defect_counts.get("building_reach_gap", 0)),
        "auth_matched_osm_pct": round(a2o, 1),
        "walkway_surface_pct": round(float(conflation_metrics["walkway_surface_tagged_pct"]), 1),
        "walkway_lit_pct": round(float(conflation_metrics["walkway_lit_tagged_pct"]), 1),
        "arterial_sidewalk_pct": round(float(conflation_metrics["arterial_sidewalk_coverage_pct"]), 1),
        "buildings_within_50m_pct": round(breach, 1),
        "transit_5min_raw_pct": round(t5, 1),
        "transit_5min_repaired_pct": round(float(access_summary["transit_rep_served_pct"].get(str(access_summary["canonical_transit_min"]), 0.0)), 1),
        "school_15min_raw_pct": round(s15, 1),
        "school_15min_repaired_pct": round(float(access_summary["school_rep_served_pct"].get(str(access_summary["canonical_school_min"]), 0.0)), 1),
        "residents_helped_by_repairs": int(max(access_summary["transit_improved_residents"], access_summary["school_improved_residents"])),
        "sample_precision_pct": precision_summary["precision_pct"],
        "sample_reviewed": int(precision_summary["reviewed"]),
        "topology_score": topology_score,
        "conflation_score": conflation_score,
        "semantic_score": semantic_score,
        "accessibility_score": accessibility_score,
        "overall_quality_index": overall_index,
    }


def compute_portability_metrics(root: Path, run_timings: dict[str, float]) -> pd.DataFrame:
    """Measure exact deterministic LOC split between shared core/pipeline/view and per-city adapters."""
    import yaml

    core_files = sorted((root / "core").glob("*.py"))
    shared_loc = sum(_count_nonblank_lines(f) for f in core_files)
    pipeline_loc = _count_nonblank_lines(root / "pipeline.py")
    view_loc = _count_nonblank_lines(root / "view.py")
    shared_total_loc = shared_loc + pipeline_loc + view_loc

    rows = []
    for city_dir in sorted((root / "cities").iterdir()):
        if not city_dir.is_dir() or city_dir.name.startswith("_"):
            continue
        cid = city_dir.name
        adapter_loc = _count_nonblank_lines(city_dir / "adapter.py")
        config_loc = _count_nonblank_lines(city_dir / "city.yaml")
        cfg = yaml.safe_load((city_dir / "city.yaml").read_text(encoding="utf-8"))
        city_total = adapter_loc + config_loc
        share_pct = round(100.0 * city_total / (shared_total_loc + city_total), 2) if (shared_total_loc + city_total) > 0 else 0.0
        rows.append({
            "city_id": cid,
            "shared_core_loc": shared_loc,
            "shared_pipeline_view_loc": pipeline_loc + view_loc,
            "city_adapter_py_loc": adapter_loc,
            "city_config_yaml_loc": config_loc,
            "city_specific_total_loc": city_total,
            "city_specific_share_pct": share_pct,
            "core_forks": 0,
            "pinned_sources_count": len(cfg.get("source_keys") or []),
        })
    return pd.DataFrame(rows)
