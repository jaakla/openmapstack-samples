#!/usr/bin/env python3
"""Canonical reproducible pipeline: Urban Walking Network Quality & Accessibility Audit (Tartu + Riga).

Reads only pinned immutable snapshots in data/source/{tartu,riga}/ and versioned review
inputs in data/overrides/. Runs the identical shared core engine (core/) on both cities
via thin declarative city adapters (cities/tartu/, cities/riga/) in each city's native
metric CRS (EPSG:3301 for Tartu, EPSG:3059 for Riga).

Run:  openmapstack run project.yaml    (or: python pipeline.py)
"""

from __future__ import annotations

import datetime
import json
import logging
import platform
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely
import yaml

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cities import CITY_LOADERS
from core.runner import CityAuditResult, audit_city
from core.schema import CYCLING_DEFECT_CLASS_META, CYCLING_DEFECT_CLASSES, DEFECT_CLASS_META, DEFECT_CLASSES
from core.scorecard import compute_portability_metrics

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("pipeline")

DERIVED = ROOT / "data" / "derived"


def write_geojson(frame: gpd.GeoDataFrame, path: Path, decimals: int = 6) -> None:
    assert frame.crs is not None and frame.crs.to_epsg() == 4326
    out = frame.copy()
    out["geometry"] = shapely.set_precision(out.geometry.values, 10 ** -decimals)
    out = out[~out.geometry.is_empty]
    payload = json.loads(out.to_json(drop_id=True))
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def write_table(table: pd.DataFrame, path: Path) -> None:
    table.to_csv(path, index=False, lineterminator="\n")
    with pd.ExcelWriter(path.with_suffix(".xlsx"), engine="openpyxl") as writer:
        table.to_excel(writer, index=False, sheet_name="data")
        # Fixed document timestamps keep XLSX byte-stable across reruns
        writer.book.properties.created = datetime.datetime(2026, 1, 1)
        writer.book.properties.modified = datetime.datetime(2026, 1, 1)


def build_defect_class_table(results: dict[str, CityAuditResult]) -> pd.DataFrame:
    rows = []
    for cid, res in results.items():
        prec_by_cls = res.precision_df.set_index("defect_class").to_dict("index")
        for cls in DEFECT_CLASSES:
            sub = res.defects_metric[res.defects_metric["defect_class"] == cls]
            pinfo = prec_by_cls.get(cls, {})
            meta = DEFECT_CLASS_META[cls]
            rows.append({
                "city_id": cid,
                "city_name": res.city_name,
                "defect_class": cls,
                "label": meta["label"],
                "category": meta["category"],
                "defect_count": int(len(sub)),
                "residents_within_150m": int(round(float(sub["affected_residents"].sum()))) if len(sub) else 0,
                "median_severity": round(float(sub["severity_score"].median()), 1) if len(sub) else 0.0,
                "sampled_count": int(pinfo.get("sampled", 0)),
                "reviewed_count": int(pinfo.get("reviewed", 0)),
                "precision_pct": pinfo.get("precision_pct"),
            })
    return pd.DataFrame(rows)


def build_cycling_defect_class_table(results: dict[str, CityAuditResult]) -> pd.DataFrame:
    rows = []
    for cid, res in results.items():
        cdef = res.cycling.defects_metric
        for cls in CYCLING_DEFECT_CLASSES:
            sub = cdef[cdef["defect_class"] == cls]
            meta = CYCLING_DEFECT_CLASS_META[cls]
            rows.append({
                "city_id": cid,
                "city_name": res.city_name,
                "defect_class": cls,
                "label": meta["label"],
                "category": meta["category"],
                "defect_count": int(len(sub)),
                "residents_within_200m": int(round(float(sub["affected_residents"].sum()))) if len(sub) else 0,
                "median_severity": round(float(sub["severity_score"].median()), 1) if len(sub) else 0.0,
            })
    return pd.DataFrame(rows)


def build_mode_scorecard_table(results: dict[str, CityAuditResult]) -> pd.DataFrame:
    rows = []
    for cid, res in results.items():
        ws = res.scorecard
        cs = res.cycling.scorecard
        rows.append({
            "city_id": cid,
            "city_name": res.city_name,
            "mode": "walk",
            "mode_label": "Walking",
            "analysis_crs": ws["analysis_crs"],
            "overall_score": ws["overall_quality_index"],
            "subscore_1_label": "Topology",
            "subscore_1": ws["topology_score"],
            "subscore_2_label": "Auth. alignment",
            "subscore_2": ws["conflation_score"],
            "subscore_3_label": "Semantics",
            "subscore_3": ws["semantic_score"],
            "subscore_4_label": "Accessibility",
            "subscore_4": ws["accessibility_score"],
            "defects_total": ws["total_defects"],
            "primary_network_km": ws["osm_walkable_km"],
            "transit_access_pct": ws["transit_5min_raw_pct"],
            "school_access_pct": ws["school_15min_raw_pct"],
        })
        rows.append({
            "city_id": cid,
            "city_name": res.city_name,
            "mode": "cycling",
            "mode_label": "Cycling",
            "analysis_crs": cs["analysis_crs"],
            "overall_score": cs["cycling_quality_index"],
            "subscore_1_label": "Dedicated continuity",
            "subscore_1": cs["continuity_score"],
            "subscore_2_label": "Arterial protection",
            "subscore_2": cs["protection_score"],
            "subscore_3_label": "Register & surface",
            "subscore_3": cs["register_surface_score"],
            "subscore_4_label": "Law-aware access",
            "subscore_4": cs["law_access_score"],
            "defects_total": cs["cycling_defects_total"],
            "primary_network_km": cs["dedicated_cycle_km"],
            "transit_access_pct": cs["transit_10min_low_stress_pct"],
            "school_access_pct": cs["school_10min_low_stress_pct"],
        })
    return pd.DataFrame(rows)


def main() -> None:
    started = datetime.datetime.now(datetime.timezone.utc)
    run_id = started.strftime("run-%Y%m%d-%H%M%S")
    DERIVED.mkdir(parents=True, exist_ok=True)

    project = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))
    params = project["processing"]["parameters"]
    city_order = list(params.get("cities", ["tartu", "riga"]))

    results: dict[str, CityAuditResult] = {}
    inputs_by_city = {}
    timings: dict[str, float] = {}

    for cid in city_order:
        inp = CITY_LOADERS[cid](ROOT)
        inputs_by_city[cid] = inp
        res = audit_city(inp, params, ROOT)
        results[cid] = res
        timings[cid] = res.runtime_s

    # 1. Export per-city walk and cycling defect GeoParquets (native metric CRS) and compact WGS84 GeoJSONs
    defect_cols = [
        "defect_id", "city_id", "defect_class", "district_name", "osm_id",
        "metric_value", "gap_m", "segment_count", "affected_residents",
        "severity_score", "summary", "geometry",
    ]
    for cid, res in results.items():
        res.defects_metric[defect_cols].to_parquet(DERIVED / f"{cid}-defects.parquet", index=False)
        write_geojson(res.defects_wgs84[defect_cols], DERIVED / f"{cid}-defects.geojson", decimals=5)
        res.cycling.defects_metric[defect_cols].to_parquet(DERIVED / f"{cid}-cycling-defects.parquet", index=False)
        write_geojson(res.cycling.defects_wgs84[defect_cols], DERIVED / f"{cid}-cycling-defects.geojson", decimals=5)

    # 2. Export combined districts summary, transit stops, and schools (EPSG:4326)
    districts_all = gpd.GeoDataFrame(
        pd.concat([results[c].districts_summary for c in city_order], ignore_index=True),
        geometry="geometry",
        crs="EPSG:4326",
    )
    write_geojson(districts_all, DERIVED / "districts-summary.geojson", decimals=5)

    stops_frames = []
    schools_frames = []
    for cid in city_order:
        s = inputs_by_city[cid].transit_stops.to_crs("EPSG:4326").copy()
        s["city_id"] = cid
        stops_frames.append(s[["city_id", "stop_id", "stop_name", "geometry"]])
        sc = inputs_by_city[cid].schools.to_crs("EPSG:4326").copy()
        sc["city_id"] = cid
        schools_frames.append(sc[["city_id", "school_id", "school_name", "geometry"]])

    transit_all = gpd.GeoDataFrame(pd.concat(stops_frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
    schools_all = gpd.GeoDataFrame(pd.concat(schools_frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
    write_geojson(transit_all, DERIVED / "transit-stops.geojson", decimals=5)
    write_geojson(schools_all, DERIVED / "schools.geojson", decimals=5)

    cycling_gaps_all = gpd.GeoDataFrame(
        pd.concat([results[c].cycling.stress_gaps_wgs84 for c in city_order], ignore_index=True),
        geometry="geometry",
        crs="EPSG:4326",
    )
    write_geojson(cycling_gaps_all, DERIVED / "cycling-stress-gaps.geojson", decimals=5)

    # 3. Export canonical CSV + XLSX tables
    scorecard_df = pd.DataFrame([results[c].scorecard for c in city_order])
    write_table(scorecard_df, DERIVED / "city-scorecard.csv")

    cycling_scorecard_df = pd.DataFrame([results[c].cycling.scorecard for c in city_order])
    write_table(cycling_scorecard_df, DERIVED / "cycling-scorecard.csv")

    cycling_district_df = pd.concat([results[c].cycling.district_summary for c in city_order], ignore_index=True)
    write_table(cycling_district_df, DERIVED / "cycling-district-summary.csv")

    district_table = pd.DataFrame(districts_all.drop(columns=["geometry"]))
    write_table(district_table, DERIVED / "district-summary.csv")

    defect_class_df = build_defect_class_table(results)
    write_table(defect_class_df, DERIVED / "defect-class-summary.csv")

    cycling_defect_class_df = build_cycling_defect_class_table(results)
    write_table(cycling_defect_class_df, DERIVED / "cycling-defect-class-summary.csv")

    mode_scorecard_df = build_mode_scorecard_table(results)
    write_table(mode_scorecard_df, DERIVED / "mode-scorecard.csv")

    precision_df = pd.concat([results[c].precision_df for c in city_order], ignore_index=True)
    write_table(precision_df, DERIVED / "precision-audit.csv")

    review_sample_df = pd.concat([results[c].sample_df for c in city_order], ignore_index=True)
    write_table(review_sample_df, DERIVED / "review-sample.csv")

    portability_df = compute_portability_metrics(ROOT, timings)
    write_table(portability_df, DERIVED / "portability-metrics.csv")

    # 4. Export machine-readable benchmark-scores.json (OpenMapBench + audit scorecard)
    benchmark_doc = {
        "schema": "urban-network-audit-benchmark/v1",
        "cities": {cid: results[cid].scorecard for cid in city_order},
        "cycling": {cid: results[cid].cycling.scorecard for cid in city_order},
        "mode_scorecard": json.loads(mode_scorecard_df.to_json(orient="records")),
        "accessibility": {cid: results[cid].access_summary for cid in city_order},
        "precision": {cid: results[cid].precision_summary for cid in city_order},
        "portability": json.loads(portability_df.to_json(orient="records")),
    }
    (DERIVED / "benchmark-scores.json").write_text(
        json.dumps(benchmark_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 5. Deliver validation report, dashboard, delivery evidence, findings, and run record
    import view

    frames = {
        "results": results,
        "inputs": inputs_by_city,
        "districts_all": districts_all,
        "transit_all": transit_all,
        "schools_all": schools_all,
        "cycling_gaps_all": cycling_gaps_all,
        "scorecard_df": scorecard_df,
        "cycling_scorecard_df": cycling_scorecard_df,
        "cycling_district_df": cycling_district_df,
        "district_table": district_table,
        "defect_class_df": defect_class_df,
        "cycling_defect_class_df": cycling_defect_class_df,
        "mode_scorecard_df": mode_scorecard_df,
        "precision_df": precision_df,
        "review_sample_df": review_sample_df,
        "portability_df": portability_df,
        "benchmark_doc": benchmark_doc,
    }
    env_info = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "geopandas": gpd.__version__,
        "shapely": shapely.__version__,
        "pandas": pd.__version__,
    }
    view.deliver(project, frames, ROOT, run_id, started, env_info)


if __name__ == "__main__":
    main()
