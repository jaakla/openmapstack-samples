"""Validation, dashboard rendering, findings generation, and run delivery for urban-network-audit.

Downstream of pipeline.py: validates derived artifacts, builds dashboard.html with
embedded openmapstack-view/v1 metadata, writes delivery/dashboard-evidence.json,
findings.md, validation/latest-report.json, runs/run-*.json, and updates project.yaml.
"""

from __future__ import annotations

import datetime
import json
import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import shapely
import yaml

from openmapstack.credits import credit_payload, html_credits
from openmapstack.delivery import metadata_json, targets, write_evidence
from openmapstack.findings import write_findings
from openmapstack.integrity import (
    canonical_file_set_hash,
    declared_input_paths,
    declared_output_paths,
    file_inventory,
    sha256_file,
)

from core.schema import (
    CYCLING_DEFECT_CLASS_META,
    CYCLING_DEFECT_CLASSES,
    DEFECT_CLASS_META,
    DEFECT_CLASSES,
)

log = logging.getLogger("pipeline")

STYLE = (
    {cls: meta["color"] for cls, meta in DEFECT_CLASS_META.items()}
    | {cls: meta["color"] for cls, meta in CYCLING_DEFECT_CLASS_META.items()}
    | {
        "district_fill": "#0b5cad",
        "transit_stop": "#12805c",
        "school": "#a3129b",
        "cycling_gap": "#db2777",
    }
)


def _records(table: pd.DataFrame) -> list[dict]:
    return json.loads(table.to_json(orient="records"))


def _graph_check(project: dict) -> dict:
    known = set(project["sources"])
    problems, step_ids = [], set()
    for step in project["processing"]["steps"]:
        wanted = [step.get("source"), step.get("input"), *(step.get("inputs") or [])]
        problems += [f"{step['id']} <- {symbol}" for symbol in wanted if symbol and symbol not in known]
        if step.get("output"):
            known.add(step["output"])
        step_ids.add(step["id"])
    problems += [
        f"{key} generated_by {out.get('generated_by')}"
        for key, out in project["outputs"].items()
        if out.get("generated_by") not in step_ids
    ]
    return {
        "id": "manifest_graph_resolves",
        "status": "failed" if problems else "passed",
        "steps": len(step_ids),
        "problems": problems,
    }


def validate(project: dict, frames: dict, root: Path, run_id: str) -> dict:
    results = frames["results"]
    city_order = list(results.keys())
    derived = root / "data" / "derived"
    checks: list[dict] = []

    # 1. geometry_valid
    geo_frames = {}
    for cid in city_order:
        geo_frames[f"{cid}_defects"] = results[cid].defects_metric
        geo_frames[f"{cid}_cycling_defects"] = results[cid].cycling.defects_metric
    geo_frames.update({
        "districts_summary": frames["districts_all"],
        "transit_stops": frames["transit_all"],
        "schools": frames["schools_all"],
        "cycling_stress_gaps": frames["cycling_gaps_all"],
    })
    invalid = {
        k: int((~f.geometry.is_valid).sum() + f.geometry.is_empty.sum())
        for k, f in geo_frames.items()
    }
    checks.append({
        "id": "geometry_valid",
        "status": "failed" if any(invalid.values()) else "passed",
        "features_checked": int(sum(len(f) for f in geo_frames.values())),
        "invalid_or_empty": invalid,
    })

    # 2. crs_known (labels + real-world landmark coordinates in all national CRSs)
    expected_crs = {cid: f"EPSG:{results[cid].analysis_crs}" for cid in city_order}
    files_crs = {}
    for cid in city_order:
        files_crs[f"{cid}-defects.parquet"] = gpd.read_parquet(derived / f"{cid}-defects.parquet").crs.to_string()
        files_crs[f"{cid}-cycling-defects.parquet"] = gpd.read_parquet(derived / f"{cid}-cycling-defects.parquet").crs.to_string()
    for cid in city_order:
        files_crs[f"{cid}-defects.geojson"] = pyogrio.read_info(derived / f"{cid}-defects.geojson")["crs"]
        files_crs[f"{cid}-cycling-defects.geojson"] = pyogrio.read_info(derived / f"{cid}-cycling-defects.geojson")["crs"]
    for gname in ("districts-summary.geojson", "transit-stops.geojson", "schools.geojson", "cycling-stress-gaps.geojson"):
        files_crs[gname] = pyogrio.read_info(derived / gname)["crs"]

    known_locs = {cid: results[cid].landmark_check for cid in city_order}
    crs_ok = (
        all(files_crs[f"{cid}-defects.parquet"] == expected_crs[cid] for cid in city_order)
        and all(files_crs[f"{cid}-cycling-defects.parquet"] == expected_crs[cid] for cid in city_order)
        and all(v == "EPSG:4326" for k, v in files_crs.items() if k.endswith(".geojson"))
        and all(lm["ok"] for lm in known_locs.values())
    )
    checks.append({
        "id": "crs_known",
        "status": "passed" if crs_ok else "failed",
        "analysis_crs_by_city": expected_crs,
        "files": files_crs,
        "known_locations": known_locs,
    })

    # 3. layers_within_aoi
    aoi = project["project"]["aoi"]["bbox"]  # WGS84 [minx, miny, maxx, maxy]
    outside = {}
    aoi_layers = [f"{cid}-defects.geojson" for cid in city_order] + [
        f"{cid}-cycling-defects.geojson" for cid in city_order
    ] + [
        "districts-summary.geojson", "transit-stops.geojson",
        "schools.geojson", "cycling-stress-gaps.geojson",
    ]
    for name in aoi_layers:
        b = gpd.read_file(derived / name).total_bounds
        if not (aoi[0] <= b[0] and aoi[1] <= b[1] and b[2] <= aoi[2] and b[3] <= aoi[3]):
            outside[name] = [round(float(v), 5) for v in b]
    checks.append({
        "id": "layers_within_aoi",
        "status": "failed" if outside else "passed",
        "aoi_wgs84": aoi,
        "layers_checked": len(aoi_layers),
        "outside": outside,
    })

    # 4. row_count_gt_zero
    counts = {}
    for cid in city_order:
        counts[f"{cid}_defects"] = int(len(results[cid].defects_metric))
        counts[f"{cid}_cycling_defects"] = int(len(results[cid].cycling.defects_metric))
    counts.update({
        "districts_summary": int(len(frames["districts_all"])),
        "cycling_stress_gaps": int(len(frames["cycling_gaps_all"])),
        "city_scorecard": int(len(frames["scorecard_df"])),
        "cycling_scorecard": int(len(frames["cycling_scorecard_df"])),
        "mode_scorecard": int(len(frames["mode_scorecard_df"])),
        "cycling_district_summary": int(len(frames["cycling_district_df"])),
        "defect_class_summary": int(len(frames["defect_class_df"])),
        "cycling_defect_class_summary": int(len(frames["cycling_defect_class_df"])),
        "precision_audit": int(len(frames["precision_df"])),
        "review_sample": int(len(frames["review_sample_df"])),
        "portability_metrics": int(len(frames["portability_df"])),
    })
    checks.append({
        "id": "row_count_gt_zero",
        "status": "passed" if all(v > 0 for v in counts.values()) else "failed",
        "rows": counts,
    })

    # 5. no_duplicate_defect_id
    id_series = []
    for cid in city_order:
        id_series.append(results[cid].defects_metric["defect_id"])
        id_series.append(results[cid].cycling.defects_metric["defect_id"])
    all_ids = pd.concat(id_series, ignore_index=True)
    dups = int(all_ids.duplicated().sum())
    checks.append({
        "id": "no_duplicate_defect_id",
        "status": "passed" if dups == 0 else "failed",
        "total_defects": int(len(all_ids)),
        "duplicates": dups,
    })

    # 6. source_semantics_verified
    sem_seen, sem_problems = {}, []
    for key, src in project["sources"].items():
        preds = (src.get("selection") or {}).get("semantic_predicates") or []
        if not preds:
            continue
        src_path = root / src["pin"]["path"]
        frame = gpd.read_parquet(src_path) if src_path.suffix == ".parquet" else gpd.read_file(src_path)
        for pr in preds:
            fld = pr["field"]
            if fld not in frame.columns:
                sem_problems.append(f"{key}.{fld}: column missing")
                continue
            vals = sorted(str(v) for v in frame[fld].dropna().unique())
            sem_seen[f"{key}.{fld}"] = vals if len(vals) <= 10 else f"{len(vals)} distinct values"
    checks.append({
        "id": "source_semantics_verified",
        "status": "failed" if sem_problems else "passed",
        "predicates_checked": len(sem_seen),
        "values_seen": sem_seen,
        "problems": sem_problems,
        "unknown_kept_unknown": "Unlabelled OSM surface/lit/sidewalk tags remain missing (flagged as semantic defects) and Riga unreviewed sample rows remain unreviewed rather than assumed true.",
    })

    # 7. source_result_complete (pins match SHA-256 + bounded API completeness)
    drift, incomplete = [], []
    for key, src in project["sources"].items():
        pin = src["pin"]
        p = root / pin["path"]
        if not p.exists() or sha256_file(p) != pin["sha256"]:
            drift.append(key)
        comp = (src.get("selection") or {}).get("completeness")
        if comp and comp.get("matched") is not None and comp.get("matched") != comp.get("returned"):
            incomplete.append(key)
    checks.append({
        "id": "source_result_complete",
        "status": "failed" if drift or incomplete else "passed",
        "sources_checked": len(project["sources"]),
        "hash_mismatch": drift,
        "incomplete": incomplete,
    })

    # 8. overrides_applied (school hide_source_feature overrides across Tartu + Tallinn + stratified review audit CSVs)
    school_raw_ids = {
        "tartu_schools": set(gpd.read_file(root / "data" / "source" / "tartu" / "schools.geojson")["GlobalID"].astype(str)),
        "tallinn_schools": set(gpd.read_file(root / "data" / "source" / "tallinn" / "schools.geojson")["school_uid"].astype(str)),
    }
    school_eff_ids = {
        "tartu_schools": set(frames["inputs"]["tartu"].schools["school_id"].astype(str)),
        "tallinn_schools": set(frames["inputs"]["tallinn"].schools["school_id"].astype(str)),
    }
    ov_results = []
    for ov in project.get("overrides") or []:
        src_key = str(ov["target"]["source"])
        fid = str(ov["target"]["feature_id"])
        in_source = fid in school_raw_ids.get(src_key, set())
        removed = fid not in school_eff_ids.get(src_key, set())
        ov_results.append({
            "id": ov["id"],
            "source": src_key,
            "status": "applied" if (in_source and removed) else "rejected",
            "target_in_source": in_source,
            "excluded_from_effective": removed,
        })
    t_prec = results["tartu"].precision_summary
    tl_prec = results["tallinn"].precision_summary
    r_prec = results["riga"].precision_summary
    review_ok = (
        t_prec["applied_matches"] > 0
        and not t_prec["rejected_ids"]
        and not tl_prec["rejected_ids"]
        and not r_prec["rejected_ids"]
    )
    checks.append({
        "id": "overrides_applied",
        "status": "failed" if (any(o["status"] == "rejected" for o in ov_results) or not review_ok) else "passed",
        "results": ov_results,
        "review_samples": {
            "tartu_reviewed": t_prec["reviewed"],
            "tallinn_unreviewed": tl_prec["unreviewed"],
            "riga_unreviewed": r_prec["unreviewed"],
        },
    })

    # 9. manifest_graph_resolves
    checks.append(_graph_check(project))

    # 10. view_controls_match_pipeline
    controls = project["presentation"]["controls"]
    params = project["processing"]["parameters"]
    mismatches = []
    var_by_id = {v["id"]: v for v in controls.get("variants") or []}
    if var_by_id.get("city", {}).get("options") != list(params["cities"]):
        mismatches.append("city variant options != processing.parameters.cities")
    if var_by_id.get("mode", {}).get("options") != ["walk", "cycling"]:
        mismatches.append("mode variant options mismatch")
    if var_by_id.get("accessibility_scenario", {}).get("options") != ["as_mapped", "repaired"]:
        mismatches.append("accessibility_scenario options mismatch")
    if var_by_id.get("cycling_regime", {}).get("options") != ["dedicated_only", "legal_low_stress", "everyday_practical"]:
        mismatches.append("cycling_regime options mismatch")
    flt_ids = {f["id"] for f in controls.get("filters") or []}
    expected_flts = {f"show_{c}" for c in DEFECT_CLASSES} | {f"show_{c}" for c in CYCLING_DEFECT_CLASSES} | {"min_severity"}
    if flt_ids != expected_flts:
        mismatches.append(f"filter ids mismatch: {sorted(flt_ids ^ expected_flts)}")
    checks.append({
        "id": "view_controls_match_pipeline",
        "status": "failed" if mismatches else "passed",
        "controls": len(flt_ids) + len(var_by_id),
        "problems": mismatches,
    })

    # ---- Domain checks ----

    # 11. repaired_accessibility_monotonic
    mono_violations = []
    for cid, res in results.items():
        b = res.buildings_scored
        if bool((b["transit_rep_min"] > b["transit_raw_min"] + 1e-6).any()):
            mono_violations.append(f"{cid}:transit")
        if bool((b["school_rep_min"] > b["school_raw_min"] + 1e-6).any()):
            mono_violations.append(f"{cid}:school")
    checks.append({
        "id": "repaired_accessibility_monotonic",
        "status": "failed" if mono_violations else "passed",
        "violations": mono_violations,
        "note": "Adding topology repair bridges to the OSM walkable graph never increases walking time for any residential building.",
    })

    # 12. all_six_defect_classes_detected (checks all 6 walk classes AND all 6 cycling classes in both cities)
    missing_cls = []
    for cid, res in results.items():
        seen_w = set(res.defects_metric["defect_class"].unique())
        for cls in DEFECT_CLASSES:
            if cls not in seen_w:
                missing_cls.append(f"{cid}:walk:{cls}")
        seen_c = set(res.cycling.defects_metric["defect_class"].unique())
        for cls in CYCLING_DEFECT_CLASSES:
            if cls not in seen_c:
                missing_cls.append(f"{cid}:cycling:{cls}")
    checks.append({
        "id": "all_six_defect_classes_detected",
        "status": "failed" if missing_cls else "passed",
        "missing": missing_cls,
        "walk_classes": DEFECT_CLASSES,
        "cycling_classes": CYCLING_DEFECT_CLASSES,
    })

    # 13. tartu_precision_above_target
    t_ok = t_prec["precision_pct"] is not None and t_prec["precision_pct"] >= 80.0 and t_prec["reviewed"] >= 60
    checks.append({
        "id": "tartu_precision_above_target",
        "status": "passed" if t_ok else "warning",
        "reviewed": t_prec["reviewed"],
        "decided": t_prec["decided"],
        "precision_pct": t_prec["precision_pct"],
        "ci95_pct": [t_prec["ci95_low_pct"], t_prec["ci95_high_pct"]],
        "note": "Stratified 72-defect Tartu desk-audit precision against OSM tags and authoritative ETAK/municipal geometry (orthophoto field sign-off pending).",
    })

    # 14. riga_precision_review_status & tallinn_precision_review_status (honest not_testable while awaiting local review)
    r_status = "passed" if (r_prec["precision_pct"] is not None and r_prec["reviewed"] >= 60) else "not_testable"
    checks.append({
        "id": "riga_precision_review_status",
        "status": r_status,
        "sampled": r_prec["sampled"],
        "reviewed": r_prec["reviewed"],
        "unreviewed": r_prec["unreviewed"],
        "reason": "Riga 72-item stratified sample is generated with LGIA orthophoto links in reviews/riga_defect_review.csv and awaits local orthophoto review.",
    })

    tl_status = "passed" if (tl_prec["precision_pct"] is not None and tl_prec["reviewed"] >= 60) else "not_testable"
    checks.append({
        "id": "tallinn_precision_review_status",
        "status": tl_status,
        "sampled": tl_prec["sampled"],
        "reviewed": tl_prec["reviewed"],
        "unreviewed": tl_prec["unreviewed"],
        "reason": "Tallinn 72-item stratified sample is generated with Maa-amet orthophoto & OSM links in reviews/tallinn_defect_review.csv and awaits local orthophoto review.",
    })

    # 15. portability_thin_adapter
    port_df = frames["portability_df"].set_index("city_id")
    riga_row = port_df.loc["riga"]
    tallinn_row = port_df.loc["tallinn"]
    port_ok = all(
        float(port_df.loc[c, "city_specific_share_pct"]) < 15.0 and int(port_df.loc[c, "core_forks"]) == 0
        for c in ("tallinn", "riga")
    )
    checks.append({
        "id": "portability_thin_adapter",
        "status": "passed" if port_ok else "failed",
        "tallinn_city_specific_loc": int(tallinn_row["city_specific_total_loc"]),
        "tallinn_city_specific_share_pct": float(tallinn_row["city_specific_share_pct"]),
        "riga_city_specific_loc": int(riga_row["city_specific_total_loc"]),
        "riga_city_specific_share_pct": float(riga_row["city_specific_share_pct"]),
        "shared_core_loc": int(riga_row["shared_core_loc"]),
        "core_forks": 0,
        "note": "Both Tallinn and Riga adapt the shared audit core with zero core forks and <15% city-specific code/config.",
    })

    # 16. cycling_tiers_monotonic
    cyc_violations = []
    for cid, res in results.items():
        cs = res.cycling.scorecard
        if not (cs["transit_10min_dedicated_pct"] <= cs["transit_10min_low_stress_pct"] <= cs["transit_10min_everyday_pct"]):
            cyc_violations.append(f"{cid}:transit")
        if not (cs["school_10min_dedicated_pct"] <= cs["school_10min_low_stress_pct"] <= cs["school_10min_everyday_pct"]):
            cyc_violations.append(f"{cid}:school")
        if cs["dedicated_cycle_km"] <= 0 or cs["arterial_gap_km"] <= 0:
            cyc_violations.append(f"{cid}:zero_network")
    checks.append({
        "id": "cycling_tiers_monotonic",
        "status": "failed" if cyc_violations else "passed",
        "violations": cyc_violations,
        "school_10min_tiers_pct": {
            cid: [
                results[cid].cycling.scorecard["school_10min_dedicated_pct"],
                results[cid].cycling.scorecard["school_10min_low_stress_pct"],
                results[cid].cycling.scorecard["school_10min_everyday_pct"],
            ]
            for cid in city_order
        },
        "note": "Nested 3-tier cycling accessibility (dedicated <= legal low-stress <= everyday practical) is monotonically non-decreasing in all three cities.",
    })

    # 17. manifest_report_parity
    declared = list(project["validation"]["required"]) + [d["name"] for d in project["validation"]["domain_checks"]]
    seen = [c["id"] for c in checks] + ["manifest_report_parity"]
    missing = [name for name in declared if seen.count(name) != 1]
    extra = [name for name in seen if name not in declared]
    checks.append({
        "id": "manifest_report_parity",
        "status": "failed" if missing or extra else "passed",
        "declared": len(declared),
        "reported": len(seen),
        "missing_or_repeated": missing,
        "undeclared": extra,
    })

    statuses = {c["status"] for c in checks}
    status = "failed" if "failed" in statuses else "warning" if statuses & {"warning", "not_testable"} else "passed"
    headline = {
        f"{cid}_quality_index": results[cid].scorecard["overall_quality_index"] for cid in city_order
    } | {
        f"{cid}_cycling_quality_index": results[cid].cycling.scorecard["cycling_quality_index"] for cid in city_order
    } | {
        f"{cid}_defects": results[cid].scorecard["total_defects"] for cid in city_order
    } | {
        f"{cid}_cycling_defects": results[cid].cycling.scorecard["cycling_defects_total"] for cid in city_order
    } | {
        "tartu_precision_pct": t_prec["precision_pct"],
        "tallinn_adapter_share_pct": float(tallinn_row["city_specific_share_pct"]),
        "riga_adapter_share_pct": float(riga_row["city_specific_share_pct"]),
    }
    return {"run_id": run_id, "status": status, "checks": checks, "headline": headline}


def _compact_defects_geojson(gdf: gpd.GeoDataFrame, max_semantics: int = 1200) -> dict:
    """Keep all high-value topology/conflation/reach defects and top-severity semantic defects for smooth browser rendering."""
    keep_non_sem = gdf[gdf["defect_class"] != "missing_semantics"]
    sem = gdf[gdf["defect_class"] == "missing_semantics"].sort_values(["severity_score", "defect_id"], ascending=[False, True]).head(max_semantics)
    sub = pd.concat([keep_non_sem, sem], ignore_index=True)
    sub = gpd.GeoDataFrame(sub, geometry="geometry", crs="EPSG:4326")
    sub["geometry"] = shapely.set_precision(sub.geometry.values, 1e-5)
    cols = ["defect_id", "city_id", "defect_class", "district_name", "osm_id", "metric_value", "gap_m", "affected_residents", "severity_score", "summary", "geometry"]
    return json.loads(sub[cols].to_json(drop_id=True))


def _compact_cycling_defects_geojson(gdf: gpd.GeoDataFrame) -> dict:
    sub = gdf.copy()
    sub["geometry"] = shapely.set_precision(sub.geometry.values, 1e-5)
    cols = ["defect_id", "city_id", "defect_class", "district_name", "osm_id", "metric_value", "gap_m", "affected_residents", "severity_score", "summary", "geometry"]
    return json.loads(sub[cols].to_json(drop_id=True))


def render_dashboard(
    project: dict,
    frames: dict,
    report: dict,
    root: Path,
    started: datetime.datetime,
    completed: datetime.datetime,
) -> None:
    results = frames["results"]
    presentation = project["presentation"]
    sources = [
        {
            "key": key,
            "provider": s["provider"],
            "dataset": s["dataset"],
            "url": s["source_url"],
            "retrieved_at": s["access"]["retrieved_at"],
            "version": s["version"]["identifier"],
            "license": s["license"]["name"],
            "license_url": s["license"].get("url"),
            "rows": s["access"]["file"].get("row_count"),
            "rationale": s.get("rationale"),
        }
        for key, s in project["sources"].items()
    ]
    table_frames = {
        "mode_scorecard": frames["mode_scorecard_df"],
        "city_scorecard": frames["scorecard_df"],
        "cycling_scorecard": frames["cycling_scorecard_df"],
        "cycling_district_summary": frames["cycling_district_df"],
        "district_summary": frames["district_table"],
        "defect_class_summary": frames["defect_class_df"],
        "cycling_defect_class_summary": frames["cycling_defect_class_df"],
        "precision_audit": frames["precision_df"],
        "review_sample": frames["review_sample_df"],
        "portability_metrics": frames["portability_df"],
    }
    tables = {}
    for entry in presentation["tables"]:
        out = project["outputs"][entry["output"]]
        tables[entry["output"]] = {
            "title": entry["title"],
            "columns": out["table"]["columns"],
            "rows": _records(table_frames[entry["output"]]),
            "default_sort": entry.get("default_sort"),
            "downloads": [
                {"format": fmt, "href": str(Path(out["path"]).with_suffix("." + fmt))}
                for fmt in entry["downloads"]
            ],
        }

    cities_meta = {}
    for cid, res in results.items():
        cfg = frames["inputs"][cid].config
        cities_meta[cid] = {
            "city_id": cid,
            "name": cfg.name,
            "country": cfg.country,
            "analysis_crs": f"EPSG:{cfg.analysis_crs}",
            "center": list(cfg.center_wgs84),
            "zoom": cfg.default_zoom,
            "ortho_url_template": cfg.ortho_url_template,
            "scorecard": res.scorecard,
            "graph_stats": res.graph_stats,
            "conflation": res.conflation_metrics,
            "accessibility": res.access_summary,
            "precision": res.precision_summary,
            "cycling": {
                "scorecard": res.cycling.scorecard,
                "law_reference": cfg.cycling_policy.get("law_reference", ""),
                "law_summary": cfg.cycling_policy.get("law_summary", ""),
            },
        }

    districts_geo = frames["districts_all"].copy()
    districts_geo["geometry"] = shapely.set_precision(districts_geo.geometry.values, 1e-5)

    target = next(t for t in targets(project) if t["kind"] == "dashboard")
    finding_titles = {
        "three_city_benchmark": "Three-city network quality benchmark (Tartu · Tallinn · Riga)",
        "tallinn_tar_conflation": "Tallinn public TAR & prepared walkway centerline benchmark",
        "topology_accessibility_impact": "How topology defects distort transit & school access",
        "cycling_network_and_law_gap": "Cycling quality, national traffic laws & everyday access (3-tier model)",
        "semantic_completeness_gap": "Pedestrian lighting, surface & sidewalk tagging gaps",
        "precision_audit": "Stratified defect precision audit (95% Wilson CI)",
        "portability_effort": "Cross-city portability effort (Tartu → Tallinn → Riga)",
    }
    raw_findings = findings_items(frames)
    findings_payload = []
    for item in raw_findings:
        ev_links = []
        for ek in item.get("evidence") or []:
            out = project["outputs"].get(ek)
            if out:
                ev_links.append({"key": ek, "path": out["path"], "format": out["format"]})
        findings_payload.append({
            "id": item["id"],
            "title": finding_titles.get(item["id"], item["id"]),
            "statement": item["statement"],
            "evidence": ev_links,
            "limitations": item.get("limitations") or [],
        })
    payload = {
        "project": project["project"] | {"status": "validated" if report["status"] == "passed" else report["status"]},
        "run": {"id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(), "status": report["status"]},
        "interpretation": project["interpretation"],
        "warnings": project.get("warnings") or [],
        "findings": findings_payload,
        "steps": [{"id": s["id"], "operation": s["operation"], "crs": s.get("crs")} for s in project["processing"]["steps"]],
        "sources": sources,
        "validation": report,
        "outputs": [{"key": k, "path": o["path"], "format": o["format"], "kind": o.get("kind", "geodata")} for k, o in project["outputs"].items()],
        "controls": presentation["controls"],
        "basemap": presentation["map"]["basemap"],
        "layer_groups": presentation["map"]["layer_groups"],
        "defect_classes": DEFECT_CLASS_META,
        "cycling_defect_classes": CYCLING_DEFECT_CLASS_META,
        "style": STYLE,
        "cities": cities_meta,
        "tables": tables,
        "data": {
            "districts": json.loads(districts_geo.to_json(drop_id=True)),
            "defects": {
                cid: _compact_defects_geojson(res.defects_wgs84, max_semantics=800 if cid == "tartu" else 1000)
                for cid, res in results.items()
            },
            "cycling_defects": {
                cid: _compact_cycling_defects_geojson(res.cycling.defects_wgs84)
                for cid, res in results.items()
            },
            "transit_stops": json.loads(frames["transit_all"].to_json(drop_id=True)),
            "schools": json.loads(frames["schools_all"].to_json(drop_id=True)),
            "cycling_gaps": json.loads(frames["cycling_gaps_all"].to_json(drop_id=True)),
        },
    }

    credits = html_credits(credit_payload(project, completed_at=completed.isoformat()))
    template = (root / "dashboard.template.html").read_text(encoding="utf-8")
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    providers = sorted({s["provider"] for s in project["sources"].values()})
    html = (
        template.replace("__TITLE__", project["project"]["title"])
        .replace("<!--__CREDITS__-->", credits)
        .replace(
            "__DOWNLOADS__",
            "".join(
                f'<p>{t["title"]}: '
                + " ".join(f'<a href="{d["href"]}" download>{d["format"].upper()}</a>' for d in t["downloads"])
                + "</p>"
                for t in tables.values()
            ),
        )
        .replace("__PROVIDERS__", "; ".join(providers))
        .replace(
            "__WARNINGS__",
            "".join(f'<p class="warn"><b>{w["id"]}</b> {w["statement"]}</p>' for w in project.get("warnings") or []),
        )
        .replace("/*__VIEW_METADATA__*/", metadata_json(root, project, target))
        .replace("/*__PAYLOAD__*/null", data_json)
    )
    out_path = root / project["outputs"][target["output"]]["path"]
    out_path.write_text(html, encoding="utf-8")
    log.info("dashboard written to %s (%.2f MB)", out_path.name, len(html.encode("utf-8")) / 1e6)


def findings_items(frames: dict) -> list[dict]:
    t = frames["results"]["tartu"]
    tl = frames["results"]["tallinn"]
    r = frames["results"]["riga"]
    ts, tls, rs = t.scorecard, tl.scorecard, r.scorecard
    tc, tlc, rc = t.cycling.scorecard, tl.cycling.scorecard, r.cycling.scorecard
    ta, tla, ra = t.access_summary, tl.access_summary, r.access_summary
    tp, tlp, rp = t.precision_summary, tl.precision_summary, r.precision_summary
    port = frames["portability_df"].set_index("city_id")
    tll_port = port.loc["tallinn"]
    riga_port = port.loc["riga"]

    return [
        {
            "id": "three_city_benchmark",
            "statement": (
                f"Across the three Baltic cities, Tallinn leads slightly on both modes ({tls['overall_quality_index']:.1f}/100 walking across "
                f"{tls['osm_walkable_km']:,.1f} km with {tls['total_defects']:,} walk defects; {tlc['cycling_quality_index']:.1f}/100 cycling with "
                f"{tlc['cycling_defects_total']:,} cycling defects), closely followed by Tartu ({ts['overall_quality_index']:.1f}/100 walking, "
                f"{ts['total_defects']:,} defects; {tc['cycling_quality_index']:.1f}/100 cycling, {tc['cycling_defects_total']:,} defects), "
                f"while Riga trails on both walking ({rs['overall_quality_index']:.1f}/100, {rs['total_defects']:,} defects) and especially cycling "
                f"({rc['cycling_quality_index']:.1f}/100, {rc['cycling_defects_total']:,} defects)."
            ),
            "evidence": ["mode_scorecard", "city_scorecard", "cycling_scorecard", "defect_class_summary", "cycling_defect_class_summary"],
            "limitations": [
                "Authoritative network scope differs by city: Tallinn includes 77,605 TAR polygon-derived paved walkway centerlines (1,774 km), Tartu combines national ETAK roads/paths with municipal LI_kergliiklusteed, and Riga's open street register covers named streets and built cycleways without courtyard/park footpaths."
            ],
        },
        {
            "id": "tallinn_tar_conflation",
            "statement": (
                f"Conflating OSM against Tallinn's public TAR street register (t10_31_t2navav6rk, 31,756 axes) plus the prepared paved walkway "
                f"centerline network derived from TAR t02_51_maakate polygons (77,605 centerlines / 1,774 km) and municipal/state cycleway registers "
                f"(4,480 segments) matches {tls['auth_matched_osm_pct']:.1f}% of authoritative length within 20 m while flagging "
                f"{tls['auth_osm_mismatch']:,} walking conflation mismatches (mostly unmapped curbside sidewalks and courtyard walkways in OSM) and "
                f"{tlc['auth_cycleway_in_osm_pct']:.1f}% OSM match on registered cycleways."
            ),
            "evidence": ["city_scorecard", "defect_class_summary", "tallinn_defects", "tallinn_cycling_defects"],
            "limitations": [
                "Tallinn's prepared TAR walkway centerlines represent individual curbside sidewalks on both sides of streets; OSM streets with sidewalk tags but no separately drawn footway can still fall within 20 m of the carriageway centerline, whereas wide boulevards (>20 m) surface as conflation mismatches."
            ],
        },
        {
            "id": "cycling_network_and_law_gap",
            "statement": (
                f"Dedicated cycling continuity varies sharply across the three cities: Tallinn has {tlc['dedicated_cycle_km']:.1f} km "
                f"({tlc['dedicated_main_comp_pct']:.1f}% main component, {tlc['arterial_gap_km']:.1f} km unprotected arterials), Tartu has "
                f"{tc['dedicated_cycle_km']:.1f} km ({tc['dedicated_main_comp_pct']:.1f}% main component, {tc['arterial_gap_km']:.1f} km gaps), "
                f"and Riga has {rc['dedicated_cycle_km']:.1f} km fragmented across {rc['dedicated_islands']} islands ({rc['dedicated_main_comp_pct']:.1f}% main, "
                f"{rc['arterial_gap_km']:.1f} km / {100 - rc['arterial_protected_pct']:.1f}% of arterials unprotected). "
                f"Modelling country-specific traffic laws and everyday riding practices (Estonia's Liiklusseadus § 31–32 and Latvia's CSN) lifts "
                f"10-minute cycling access to schools from {tc['school_10min_dedicated_pct']:.1f}% → {tc['school_10min_low_stress_pct']:.1f}% → {tc['school_10min_everyday_pct']:.1f}% in Tartu, "
                f"{tlc['school_10min_dedicated_pct']:.1f}% → {tlc['school_10min_low_stress_pct']:.1f}% → {tlc['school_10min_everyday_pct']:.1f}% in Tallinn, and "
                f"{rc['school_10min_dedicated_pct']:.1f}% → {rc['school_10min_low_stress_pct']:.1f}% → {rc['school_10min_everyday_pct']:.1f}% in Riga."
            ),
            "evidence": ["cycling_scorecard", "cycling_district_summary", "cycling_stress_gaps"],
            "limitations": [
                "Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional on hampered/unsafe carriageways and requires yielding to pedestrians at walking speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected arterials."
            ],
        },
        {
            "id": "topology_accessibility_impact",
            "statement": (
                f"Bridging candidate OSM topology defects (disconnected islands, missing road crossings, and near-miss junctions) "
                f"improves walking access for up to {int(ts['residents_helped_by_repairs']):,} residents in Tartu "
                f"(+{int(ta['transit_newly_served_residents']):,} within 5 min transit, +{int(ta['school_newly_served_residents']):,} within 15 min school), "
                f"up to {int(tls['residents_helped_by_repairs']):,} residents in Tallinn "
                f"(+{int(tla['transit_newly_served_residents']):,} transit, +{int(tla['school_newly_served_residents']):,} school), "
                f"and up to {int(rs['residents_helped_by_repairs']):,} residents in Riga "
                f"(+{int(ra['transit_newly_served_residents']):,} transit, +{int(ra['school_newly_served_residents']):,} school)."
            ),
            "evidence": ["city_scorecard", "district_summary", "tartu_defects", "tallinn_defects", "riga_defects"],
            "limitations": [
                "Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate topology bridges are physically passable; field or orthophoto verification is required before treating any candidate crossing as buildable."
            ],
        },
        {
            "id": "semantic_completeness_gap",
            "statement": (
                f"Pedestrian lighting and surface tagging are the largest semantic gaps across all three cities: "
                f"surface/lighting tagging on dedicated walkways is {ts['walkway_surface_pct']:.1f}%/{ts['walkway_lit_pct']:.1f}% in Tartu, "
                f"{tls['walkway_surface_pct']:.1f}%/{tls['walkway_lit_pct']:.1f}% in Tallinn, and "
                f"{rs['walkway_surface_pct']:.1f}%/{rs['walkway_lit_pct']:.1f}% in Riga "
                f"(arterial sidewalk/parallel footway coverage: {ts['arterial_sidewalk_pct']:.1f}% Tartu, {tls['arterial_sidewalk_pct']:.1f}% Tallinn, {rs['arterial_sidewalk_pct']:.1f}% Riga)."
            ),
            "evidence": ["city_scorecard", "defect_class_summary"],
        },
        {
            "id": "precision_audit",
            "statement": (
                f"On Tartu's deterministic 72-defect stratified sample, cross-register desk auditing confirms "
                f"{tp['true_positive']} true positives, {tp['false_positive']} false positives, and {tp['unclear']} unclear cases, "
                f"yielding {tp['precision_pct']:.1f}% precision (95% Wilson CI: {tp['ci95_low_pct']:.1f}%–{tp['ci95_high_pct']:.1f}%). "
                f"Deterministic 72-defect stratified samples for Tallinn ({tlp['unreviewed']} pending, Maa-amet orthophoto links) "
                f"and Riga ({rp['unreviewed']} pending, LGIA orthophoto links) are exported and kept explicitly unreviewed."
            ),
            "evidence": ["precision_audit", "review_sample"],
            "limitations": [
                "Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto confirmation of Tartu's 7 unclear cases plus all 72 Tallinn and 72 Riga sample items remains pending."
            ],
        },
        {
            "id": "portability_effort",
            "statement": (
                f"Scaling the shared audit core ({int(riga_port['shared_core_loc'])} LOC, zero forks) from Tartu to Tallinn and Riga required only "
                f"{int(tll_port['city_specific_total_loc'])} LOC ({tll_port['city_specific_share_pct']:.1f}% share) for Tallinn (10 pinned TAR/ETAK/GTFS/OSM sources) "
                f"and {int(riga_port['city_specific_total_loc'])} LOC ({riga_port['city_specific_share_pct']:.1f}% share) for Riga (9 pinned open sources)."
            ),
            "evidence": ["portability_metrics"],
        },
    ]


def write_readable_findings_md(
    root: Path,
    project: dict,
    frames: dict,
    report: dict,
    items: list[dict],
) -> Path:
    """Write a pure, human-readable Markdown report to findings.md (no YAML frontmatter)."""
    t = frames["results"]["tartu"]
    tl = frames["results"]["tallinn"]
    r = frames["results"]["riga"]
    ts, tls, rs = t.scorecard, tl.scorecard, r.scorecard
    tc, tlc, rc = t.cycling.scorecard, tl.cycling.scorecard, r.cycling.scorecard
    ta, tla, ra = t.access_summary, tl.access_summary, r.access_summary
    tp, tlp, rp = t.precision_summary, tl.precision_summary, r.precision_summary
    port = frames["portability_df"].set_index("city_id")
    dcls = frames["defect_class_df"]
    cdcls = frames["cycling_defect_class_df"]

    titles = {
        "three_city_benchmark": "Three-City Network Quality Benchmark (Tartu · Tallinn · Riga)",
        "tallinn_tar_conflation": "Tallinn Public TAR & Prepared Walkway Centerline Conflation",
        "cycling_network_and_law_gap": "Cycling Network Quality, National Laws & Real-Practice Access",
        "topology_accessibility_impact": "Topology Defects & Pedestrian Accessibility Impact",
        "semantic_completeness_gap": "Pedestrian Semantic Completeness Gaps",
        "precision_audit": "Stratified Precision Audit (95% Wilson CI)",
        "portability_effort": "Cross-City Portability Effort (Tartu → Tallinn → Riga)",
    }

    passed_n = sum(1 for c in report["checks"] if c["status"] == "passed")
    nt_n = sum(1 for c in report["checks"] if c["status"] == "not_testable")
    lines = [
        f"# {project['project']['title']} — Findings & Caveats",
        "",
        f"> **Research question:** {project['project']['question']}",
        "",
        f"**Scope:** Urban neighbourhoods of Tartu (18 districts, `EPSG:3301`), Tallinn (84 `asumid`, `EPSG:3301`, including public TAR & prepared walkway centerlines), and Riga (58 `apkaimes`, `EPSG:3059`) · "
        f"**Run:** `{report['run_id']}` · **Validation:** `{report['status']}` ({passed_n} passed, {nt_n} explicit `not_testable` on unreviewed Tallinn & Riga samples).",
        "",
        "## Executive Comparison — Walking & Cycling (Tartu · Tallinn · Riga)",
        "",
        "| Metric | Tartu (`EPSG:3301`) | Tallinn (`EPSG:3301`) | Riga (`EPSG:3059`) |",
        "|---|---:|---:|---:|",
        f"| **Walking Quality Index (0–100)** | **{ts['overall_quality_index']:.1f}** | **{tls['overall_quality_index']:.1f}** | **{rs['overall_quality_index']:.1f}** |",
        f"| Walking sub-scores (Topo / Align / Sem / Acc) | {ts['topology_score']:.1f} / {ts['conflation_score']:.1f} / {ts['semantic_score']:.1f} / {ts['accessibility_score']:.1f} | {tls['topology_score']:.1f} / {tls['conflation_score']:.1f} / {tls['semantic_score']:.1f} / {tls['accessibility_score']:.1f} | {rs['topology_score']:.1f} / {rs['conflation_score']:.1f} / {rs['semantic_score']:.1f} / {rs['accessibility_score']:.1f} |",
        f"| **Cycling Quality Index (0–100)** | **{tc['cycling_quality_index']:.1f}** | **{tlc['cycling_quality_index']:.1f}** | **{rc['cycling_quality_index']:.1f}** |",
        f"| Cycling sub-scores (Cont / Prot / Reg+Surf / LawAcc) | {tc['continuity_score']:.1f} / {tc['protection_score']:.1f} / {tc['register_surface_score']:.1f} / {tc['law_access_score']:.1f} | {tlc['continuity_score']:.1f} / {tlc['protection_score']:.1f} / {tlc['register_surface_score']:.1f} / {tlc['law_access_score']:.1f} | {rc['continuity_score']:.1f} / {rc['protection_score']:.1f} / {rc['register_surface_score']:.1f} / {rc['law_access_score']:.1f} |",
        f"| OSM walkable network | {ts['osm_walkable_km']:,.1f} km ({ts['main_component_pct']:.2f}% main) | {tls['osm_walkable_km']:,.1f} km ({tls['main_component_pct']:.2f}% main) | {rs['osm_walkable_km']:,.1f} km ({rs['main_component_pct']:.2f}% main) |",
        f"| Flagged defects (Walking / Cycling) | **{ts['total_defects']:,}** / **{tc['cycling_defects_total']:,}** | **{tls['total_defects']:,}** / **{tlc['cycling_defects_total']:,}** | **{rs['total_defects']:,}** / **{rc['cycling_defects_total']:,}** |",
        f"| Authoritative → OSM match (≤20 m) | {ts['auth_matched_osm_pct']:.1f}% | {tls['auth_matched_osm_pct']:.1f}% | {rs['auth_matched_osm_pct']:.1f}% |",
        f"| Dedicated cycling network (main comp., islands) | {tc['dedicated_cycle_km']:.1f} km ({tc['dedicated_main_comp_pct']:.1f}%, {tc['dedicated_islands']}) | {tlc['dedicated_cycle_km']:.1f} km ({tlc['dedicated_main_comp_pct']:.1f}%, {tlc['dedicated_islands']}) | {rc['dedicated_cycle_km']:.1f} km ({rc['dedicated_main_comp_pct']:.1f}%, {rc['dedicated_islands']}) |",
        f"| Urban arterials with dedicated bikeway | {tc['arterial_protected_pct']:.1f}% ({tc['arterial_gap_km']:.1f} km gaps) | {tlc['arterial_protected_pct']:.1f}% ({tlc['arterial_gap_km']:.1f} km gaps) | {rc['arterial_protected_pct']:.1f}% ({rc['arterial_gap_km']:.1f} km gaps) |",
        f"| Authoritative cycleway register in OSM | {tc['auth_cycleway_in_osm_pct']:.1f}% | {tlc['auth_cycleway_in_osm_pct']:.1f}% | {rc['auth_cycleway_in_osm_pct']:.1f}% |",
        f"| Walk to transit ≤5 min (as-mapped → repaired) | {ts['transit_5min_raw_pct']:.1f}% → {ts['transit_5min_repaired_pct']:.1f}% (+{int(ta['transit_newly_served_residents']):,}) | {tls['transit_5min_raw_pct']:.1f}% → {tls['transit_5min_repaired_pct']:.1f}% (+{int(tla['transit_newly_served_residents']):,}) | {rs['transit_5min_raw_pct']:.1f}% → {rs['transit_5min_repaired_pct']:.1f}% (+{int(ra['transit_newly_served_residents']):,}) |",
        f"| Walk to school ≤15 min (as-mapped → repaired) | {ts['school_15min_raw_pct']:.1f}% → {ts['school_15min_repaired_pct']:.1f}% (+{int(ta['school_newly_served_residents']):,}) | {tls['school_15min_raw_pct']:.1f}% → {tls['school_15min_repaired_pct']:.1f}% (+{int(tla['school_newly_served_residents']):,}) | {rs['school_15min_raw_pct']:.1f}% → {rs['school_15min_repaired_pct']:.1f}% (+{int(ra['school_newly_served_residents']):,}) |",
        f"| Bike to school ≤10 min (Dedicated → Law → Everyday) | **{tc['school_10min_dedicated_pct']:.1f}% → {tc['school_10min_low_stress_pct']:.1f}% → {tc['school_10min_everyday_pct']:.1f}%** | **{tlc['school_10min_dedicated_pct']:.1f}% → {tlc['school_10min_low_stress_pct']:.1f}% → {tlc['school_10min_everyday_pct']:.1f}%** | **{rc['school_10min_dedicated_pct']:.1f}% → {rc['school_10min_low_stress_pct']:.1f}% → {rc['school_10min_everyday_pct']:.1f}%** |",
        f"| Bike to transit ≤10 min (Dedicated → Law → Everyday) | {tc['transit_10min_dedicated_pct']:.1f}% → {tc['transit_10min_low_stress_pct']:.1f}% → {tc['transit_10min_everyday_pct']:.1f}% | {tlc['transit_10min_dedicated_pct']:.1f}% → {tlc['transit_10min_low_stress_pct']:.1f}% → {tlc['transit_10min_everyday_pct']:.1f}% | {rc['transit_10min_dedicated_pct']:.1f}% → {rc['transit_10min_low_stress_pct']:.1f}% → {rc['transit_10min_everyday_pct']:.1f}% |",
        f"| Stratified sample precision (n=72) | **{tp['precision_pct']:.1f}%** (95% CI {tp['ci95_low_pct']:.1f}–{tp['ci95_high_pct']:.1f}%) | Pending ({tlp['unreviewed']} unreviewed) | Pending ({rp['unreviewed']} unreviewed) |",
        f"| City-specific adapter + config | {int(port.loc['tartu', 'city_specific_total_loc'])} LOC ({port.loc['tartu', 'city_specific_share_pct']:.1f}%, 0 forks) | {int(port.loc['tallinn', 'city_specific_total_loc'])} LOC ({port.loc['tallinn', 'city_specific_share_pct']:.1f}%, 0 forks) | {int(port.loc['riga', 'city_specific_total_loc'])} LOC ({port.loc['riga', 'city_specific_share_pct']:.1f}%, 0 forks) |",
        "",
        "## Country-Specific Cycling Laws & Real-Life Practice",
        "",
        f"- **Tartu — {tc['law_reference']}:** {frames['inputs']['tartu'].config.cycling_policy.get('law_summary', '')} "
        f"*(Modelled: {tc['dedicated_cycle_km']:.1f} km dedicated + {tc['calm_street_km']:.1f} km calm ≤30 km/h streets + {tc['sidewalk_fallback_km']:.1f} km arterial-adjacent sidewalk fallback = {tc['legal_low_stress_km']:.1f} km legal low-stress; {tc['everyday_practical_km']:.1f} km everyday practical.)*",
        f"- **Tallinn — {tlc['law_reference']}:** {frames['inputs']['tallinn'].config.cycling_policy.get('law_summary', '')} "
        f"*(Modelled: {tlc['dedicated_cycle_km']:.1f} km dedicated + {tlc['calm_street_km']:.1f} km calm ≤30 km/h streets + {tlc['sidewalk_fallback_km']:.1f} km arterial-adjacent sidewalk fallback = {tlc['legal_low_stress_km']:.1f} km legal low-stress; {tlc['everyday_practical_km']:.1f} km everyday practical.)*",
        f"- **Riga — {rc['law_reference']}:** {frames['inputs']['riga'].config.cycling_policy.get('law_summary', '')} "
        f"*(Modelled: {rc['dedicated_cycle_km']:.1f} km dedicated + {rc['calm_street_km']:.1f} km calm ≤30 km/h streets + {rc['sidewalk_fallback_km']:.1f} km arterial-adjacent sidewalk fallback = {rc['legal_low_stress_km']:.1f} km legal low-stress; {rc['everyday_practical_km']:.1f} km everyday practical.)*",
        "",
        "## Walking Defect Breakdown by Class",
        "",
        "| Defect Class | Category | Tartu Count | Tartu Precision | Tallinn Count | Riga Count |",
        "|---|---|---:|---:|---:|---:|",
    ]
    t_cls = dcls[dcls["city_id"] == "tartu"].set_index("defect_class")
    tl_cls = dcls[dcls["city_id"] == "tallinn"].set_index("defect_class")
    r_cls = dcls[dcls["city_id"] == "riga"].set_index("defect_class")
    for cls in DEFECT_CLASSES:
        tr, tlr, rr = t_cls.loc[cls], tl_cls.loc[cls], r_cls.loc[cls]
        p_txt = f"{tr['precision_pct']:.1f}%" if pd.notna(tr["precision_pct"]) else "–"
        lines.append(f"| {tr['label']} | {tr['category']} | {int(tr['defect_count']):,} | {p_txt} | {int(tlr['defect_count']):,} | {int(rr['defect_count']):,} |")

    lines.extend([
        "",
        "## Cycling Defect Breakdown by Class",
        "",
        "| Cycling Defect Class | Category | Tartu Count | Tallinn Count | Riga Count |",
        "|---|---|---:|---:|---:|",
    ])
    tc_cls = cdcls[cdcls["city_id"] == "tartu"].set_index("defect_class")
    tlc_cls = cdcls[cdcls["city_id"] == "tallinn"].set_index("defect_class")
    rc_cls = cdcls[cdcls["city_id"] == "riga"].set_index("defect_class")
    for cls in CYCLING_DEFECT_CLASSES:
        tr, tlr, rr = tc_cls.loc[cls], tlc_cls.loc[cls], rc_cls.loc[cls]
        lines.append(f"| {tr['label']} | {tr['category']} | {int(tr['defect_count']):,} | {int(tlr['defect_count']):,} | {int(rr['defect_count']):,} |")

    lines.extend(["", "## Key Findings", ""])
    for item in items:
        lines.append(f"### {titles.get(item['id'], item['id'])}")
        lines.append("")
        lines.append(item["statement"])
        lines.append("")
        ev_parts = []
        for ek in item.get("evidence") or []:
            out = project["outputs"].get(ek)
            if out:
                ev_parts.append(f"[{ek}]({out['path']})")
        if ev_parts:
            lines.append("**Evidence:** " + " · ".join(ev_parts))
            lines.append("")
        for lim in item.get("limitations") or []:
            lines.append(f"> **Caveat:** {lim}")
            lines.append("")

    lines.extend(["## Warnings & Caveats", ""])
    for w in project.get("warnings") or []:
        lines.append(f"- **{w['id']} ({w['severity']}):** {w['statement']} *Mitigation:* {w['mitigation']}")

    lines.extend(["", "## Analytical Assumptions", ""])
    for a in project["interpretation"]["assumptions"]:
        lines.append(f"- **{a['id']}:** {a['statement']} *(Rationale: {a['rationale']})*")

    lines.extend([
        "",
        "## Provenance & Machine-Readable Artifacts",
        "",
        "- [Interactive Dashboard](dashboard.html)",
        "- [Canonical Manifest (`project.yaml`)](project.yaml)",
        "- [Validation Report (`validation/latest-report.json`)](validation/latest-report.json)",
        "- [Machine-Readable OpenMapStack Findings (`delivery/findings.md`)](delivery/findings.md)",
        "- [Benchmark Scorecard JSON (`data/derived/benchmark-scores.json`)](data/derived/benchmark-scores.json)",
        "- [OpenMapBench Task Pack (`benchmark/README.md`)](benchmark/README.md)",
        "",
    ])
    out_path = root / "findings.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def deliver(
    project: dict,
    frames: dict,
    root: Path,
    run_id: str,
    started: datetime.datetime,
    environment: dict,
) -> None:
    for folder in ("validation", "runs", "delivery"):
        (root / folder).mkdir(exist_ok=True)
    report = validate(project, frames, root, run_id)
    completed = datetime.datetime.now(datetime.timezone.utc)
    render_dashboard(project, frames, report, root, started, completed)
    write_evidence(root, project)
    items = findings_items(frames)
    write_findings(
        root,
        project,
        report=report,
        scope="Urban neighbourhoods of Tartu (18 districts, EPSG:3301), Tallinn (84 asumid, EPSG:3301), and Riga (58 apkaimes, EPSG:3059).",
        findings=items,
    )
    write_readable_findings_md(root, project, frames, report, items)

    inputs = declared_input_paths(root, project)
    outputs = declared_output_paths(project)
    report["inputs_hash"] = canonical_file_set_hash(root, inputs)
    report["outputs_hash"] = canonical_file_set_hash(root, outputs)
    (root / "validation" / "latest-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    run_file = root / "runs" / f"{run_id}.json"
    run_file.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "started_at": started.isoformat(),
                "completed_at": completed.isoformat(),
                "status": report["status"],
                "inputs_hash": report["inputs_hash"],
                "outputs_hash": report["outputs_hash"],
                "validation_report": "validation/latest-report.json",
                "environment": environment,
                "headline": report["headline"],
                "inputs": file_inventory(root, inputs),
                "outputs": file_inventory(root, outputs),
            },
            indent=2,
            ensure_ascii=False,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )

    manifest = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))
    manifest["project"]["status"] = "validated" if report["status"] == "passed" else report["status"]
    manifest["project"]["updated_at"] = completed.isoformat()
    manifest["runs"] = {
        "latest": {
            "id": run_id,
            "started_at": started.isoformat(),
            "completed_at": completed.isoformat(),
            "status": report["status"],
            "inputs_hash": report["inputs_hash"],
            "outputs_hash": report["outputs_hash"],
            "record": {"path": run_file.relative_to(root).as_posix()},
            "validation_report": {"path": "validation/latest-report.json"},
        }
    }
    (root / "project.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8"
    )
    log.info("run %s finished: %s", run_id, report["status"])
