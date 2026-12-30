"""Bookkeeping for the Tallinn building footprint sample.

Everything here is downstream of the analysis in pipeline.py: the headline
facts, the validation checks, findings.md, the dashboard and the run record.
Nothing in this module matches geometry or decides a class; it reads
project.yaml and the frames the pipeline produced.
"""

from __future__ import annotations

import datetime
import hashlib
import html as html_lib
import json
import logging
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import openmapstack
import pandas as pd
import pyogrio
import shapely
import yaml
from openmapstack import credits as oms_credits, delivery as oms_delivery, findings as oms_findings

import classes
import matching

log = logging.getLogger("pipeline")

# ---- photo review vocabulary -------------------------------------------------
# What the reviewer may record for one outline on the orthophoto.
VERDICTS = ["building", "building_other_shape", "other_structure", "nothing", "unclear"]
VERDICT_TEXT = {
    "building": "A building stands at the outline and the outline fits it",
    "building_other_shape": "A building stands there, but the outline clearly does not fit it",
    "other_structure": "Something built, but not a building: glasshouse, canopy, tank, building site, foundation",
    "nothing": "No building: ground, vegetation, parking, road",
    "unclear": "Cannot tell from the photo",
}
# Verdicts that agree with the official map, by what the pipeline said about the case. The first two
# and the fourth are claims that a building stands there; a surplus footprint is a claim that none does.
CONFIRMS = {
    "matched": {"building", "building_other_shape"},
    "missing": {"building", "building_other_shape"},
    "outdated_shape": {"building"},
    "surplus": {"nothing", "other_structure"},
    "shape_differs": {"nothing", "other_structure", "building_other_shape"},
}
PHOTO_WMS = "https://kaart.maaamet.ee/wms/ajalooline"
PHOTO_LAYER = "of2025asulad"

# Colours: one blue ramp for the share that is not matched, orange for official buildings a
# dataset lacks, aqua for footprints only the dataset has (validated together for colour-blind readers).
STYLE = {
    "gap_breaks": [2, 5, 10, 20],
    "gap_light": ["#cce3fd", "#9dc8f7", "#519ced", "#2370cd", "#0e3d7e"],
    "gap_dark": ["#0e3d7e", "#1757ac", "#257de0", "#6aabf1", "#cce3fd"],
    "too_few": "#b9b8b2",
    "official_light": "#f47230", "official_dark": "#e76624",
    "candidate_light": "#00b894", "candidate_dark": "#00a888",
    "district_line": "#52514e",
}
KNOWN_PLACE = {"name": "Tallinn Town Hall (Raekoda)", "lon": 24.74530, "lat": 59.43700}
TRIAL_CELL = (540000, 6586000, 541000, 6587000)
TRIAL_EXPECTED = {"core_reference": 841, "osm_matched": 817, "overture_matched": 824}


def openmapstack_version() -> str:
    return getattr(openmapstack, "__version__", "unknown")


def photo_box(x: float, y: float, half: float) -> tuple[float, float, float, float]:
    """The box of a photo request around a point, in whole metres: min x, min y, max x, max y.

    Whoever draws on the photo must place the drawing by this box, not by the unrounded point.
    """
    return tuple(float(f"{value:.0f}") for value in (x - half, y - half, x + half, y + half))


def photo_url(x: float, y: float, half: float, size: int = 800) -> str:
    """A direct link to the 2025 orthophoto around a point (EPSG:3301 easting, northing)."""
    box = ",".join(f"{value:.0f}" for value in photo_box(x, y, half))
    return (f"{PHOTO_WMS}?service=WMS&version=1.1.1&request=GetMap&layers={PHOTO_LAYER}&styles=&srs=EPSG:3301"
            f"&bbox={box}&width={size}&height={size}&format=image/jpeg")


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson score interval of a share."""
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _records(table: pd.DataFrame) -> list[dict]:
    return json.loads(table.to_json(orient="records"))


def _day(text) -> str:
    return str(text)[:10]


# ----------------------------------------------------------------------------
# Facts: the numbers the page, the findings and the checks all quote
# ----------------------------------------------------------------------------
def build_facts(run_id, ref, frames, comparisons, by_district, sensitivity, origin_facts, addition_facts, heights,
                scope_counts, photo_facts, p) -> dict:
    acquisition = json.loads((p.SOURCE / "acquisition.json").read_text(encoding="utf-8"))["sources"]
    city = by_district[by_district["district"] == "Tallinn"].set_index("dataset")
    headline = {d: {k: (v.item() if isinstance(v, np.generic) else v) for k, v in city.loc[d].items() if k != "district"}
                for d in p.DATASETS}
    sens = {d: {str(int(r.cover_share_pct)): r.matched_pct for r in sensitivity[(sensitivity["dataset"] == d)
                & (sensitivity["link_share_pct"] == int(round(p.LINK_SHARE * 100)))].itertuples()} for d in p.DATASETS}
    osm_date = pd.Timestamp(acquisition["osm_buildings"]["osm_date"])
    overture_osm = pd.Timestamp(acquisition["overture_buildings"]["latest_openstreetmap_update_time"])
    etak_at = pd.Timestamp(acquisition["etak_buildings"]["retrieved_at"])
    release = pd.Timestamp(acquisition["overture_buildings"]["release"][:10], tz="UTC")
    in_city = ref["in_city"].values
    core = in_city & (ref["scope"].values == classes.CORE)
    recent = core & (ref["geom_muutmisaeg"] >= etak_at - pd.Timedelta(days=365)).values
    two_years = core & (ref["geom_muutmisaeg"] >= etak_at - pd.Timedelta(days=730)).values
    fresh = {}
    for d in p.DATASETS:
        matched = comparisons[d]["ref_result"] == classes.R_MATCHED
        fresh[d] = {"last_12_months": int(recent.sum()), "last_12_months_matched": int((recent & matched).sum()),
                    "last_12_months_matched_pct": p.pct((recent & matched).sum(), recent.sum(), 1),
                    "last_24_months": int(two_years.sum()), "last_24_months_matched": int((two_years & matched).sum()),
                    "last_24_months_matched_pct": p.pct((two_years & matched).sum(), two_years.sum(), 1)}
    other = {}
    for scope in (classes.UNDER_MIN_AREA, classes.NOT_BUILT, classes.NOT_STANDING):
        mask = in_city & (ref["scope"].values == scope)
        other[scope] = {"buildings": int(mask.sum()), **{
            f"{d}_matched": int((mask & (comparisons[d]["ref_result"] == classes.R_MATCHED)).sum()) for d in p.DATASETS}}
    at_limit = in_city & (ref["area_m2"].values >= classes.ETAK_MIN_AREA_M2) & (ref["area_m2"].values < classes.MIN_AREA_M2)
    osm = frames["osm"]
    osm_in = osm["in_city"].values
    edit_years = osm.loc[osm_in, "edit_year"].value_counts().sort_index()
    return {
        "run_id": run_id, "analysis_crs": p.ANALYSIS_CRS,
        "parameters": {
            "link_share": p.LINK_SHARE, "min_overlap_m2": p.MIN_OVERLAP_M2, "cover_share": p.COVER_SHARE,
            "cover_shares": p.COVER_SHARES, "link_shares": p.LINK_SHARES, "min_area_m2": classes.MIN_AREA_M2,
            "cell_m": p.CELL_M, "min_cell_buildings": p.MIN_CELL_BUILDINGS,
            "vertex_tolerance_m": p.VERTEX_TOLERANCE_M, "identical_vertex_share": p.IDENTICAL_VERTEX_SHARE,
            "chance_shift_m": p.CHANCE_SHIFT_M, "same_shape_m2": p.SAME_SHAPE_M2,
            "duplicate_share": p.DUPLICATE_SHARE, "self_overlap_m2": p.SELF_OVERLAP_M2,
            "height_equal_m": p.HEIGHT_EQUAL_M, "import_2008_way_ids": list(p.IMPORT_2008_WAY_IDS),
            "photo_per_class": p.PHOTO_PER_CLASS, "photo_seed": p.PHOTO_SEED, "photo_cutoff": p.PHOTO_CUTOFF,
            "census_tolerance_pct": p.CENSUS_TOLERANCE_PCT},
        "dates": {
            "official_map_retrieved": _day(etak_at), "official_map_latest_geometry_change":
                _day(acquisition["etak_buildings"]["latest_geometry_change"]),
            "register_file_modified": acquisition["ehr_attributes"]["archive_last_modified"],
            "osm": _day(osm_date), "overture_release": acquisition["overture_buildings"]["release"],
            "overture_osm_content": _day(overture_osm),
            "days_osm_to_official_map": abs((etak_at.normalize() - osm_date.normalize()).days),
            "days_overture_release_to_official_map": abs((etak_at.normalize() - release).days),
            "days_overture_osm_content_to_official_map": abs((etak_at.normalize() - overture_osm.normalize()).days),
            "photo": "10–19 May 2025", "census": "2021-12-31"},
        "counts": {
            "reference_in_frame": int(len(ref)), "reference_in_city": int(in_city.sum()), "scope": scope_counts,
            "reference_at_official_size_limit_16_20_m2": int(at_limit.sum()),
            "reference_not_in_register_file": int((in_city & ~ref["in_national_file"].values).sum()),
            "reference_without_register_status": int((in_city & ref["ehr_status"].isna().values).sum()),
            "core_without_register_status": int((core & ref["ehr_status"].isna().values).sum()),
            "core_register_demolished_or_being_demolished": int(
                (core & ref["ehr_status"].isin(["Lammutatud", "Lammutamisel"]).values).sum()),
            "other_scopes": other,
            **{f"{d}_in_frame": int(len(frames[d])) for d in p.DATASETS},
            **{f"{d}_in_city": int(frames[d]["in_city"].sum()) for d in p.DATASETS},
            "osm_scope": {s: int((osm_in & (osm["scope"].values == s)).sum())
                          for s in (classes.COMPARABLE, classes.UNDER_MIN_AREA, classes.OTHER_KIND)},
            "osm_last_edit_year": {str(int(k)): int(v) for k, v in edit_years.items()},
            "osm_version_1": int((osm_in & (osm["version"].values == 1)).sum()),
        },
        "headline": headline, "sensitivity": sens, "freshness": fresh, "origin": origin_facts,
        "overture": addition_facts, "heights": heights, "photo": photo_facts,
    }


def city_summary(ref, frames, comparisons, by_district, facts, p) -> pd.DataFrame:
    """One row per measure, one column per dataset."""
    head, counts = facts["headline"], facts["counts"]
    rows = []

    def add(measure, label, unit, key=None, values=None):
        osm, overture = (values if values is not None else (head["osm"][key], head["overture"][key]))
        rows.append({"measure": measure, "label": label, "unit": unit, "osm": osm, "overture": overture})

    add("core_reference", "Core official buildings (20 m² or more, standing, not planned)", "buildings", "core_reference")
    add("matched", "Matched", "buildings", "matched")
    add("matched_pct", "Matched, share of buildings", "%", "matched_pct")
    add("matched_area_pct", "Matched, share of footprint area", "%", "matched_area_pct")
    add("outdated_shape", "Outdated shape (linked, less than half covered)", "buildings", "outdated_shape")
    add("missing", "Missing (no footprint linked under the link rule)", "buildings", "missing")
    add("missing_area_m2", "Missing, footprint area", "m²", "missing_area_m2")
    for scope, label in ((classes.UNDER_MIN_AREA, "Official buildings under 20 m²"),
                         (classes.NOT_BUILT, "Official buildings the register lists as planned or under construction"),
                         (classes.NOT_STANDING, "Official ruins, foundations and buildings under construction")):
        entry = counts["other_scopes"][scope]
        add(f"{scope}_matched", f"{label}: matched of {entry['buildings']:,}", "buildings",
            values=(entry["osm_matched"], entry["overture_matched"]))
    add("candidates", "Footprints in Tallinn", "buildings", "candidates")
    add("comparable_candidates", "Comparable footprints (20 m² or more, a kind the official map records)", "buildings",
        "comparable_candidates")
    add("surplus", "Surplus (no official building linked under the link rule)", "buildings", "surplus")
    add("surplus_pct", "Surplus, share of comparable footprints", "%", "surplus_pct")
    add("surplus_area_m2", "Surplus, footprint area", "m²", "surplus_area_m2")
    add("surplus_on_other_official_structure",
        "Surplus that lies on a structure the official map records as something else", "buildings",
        "surplus_on_other_official_structure")
    for kind in p.OTHER_STRUCTURE_KINDS:
        add("surplus_on_" + kind.replace(",", "").replace(" ", "_"), f"of which on: {kind}", "buildings",
            "surplus_on_" + kind.replace(",", "").replace(" ", "_"))
    add("shape_differs", "Shape differs (linked, less than half covered)", "buildings", "shape_differs")
    add("offset_identical_n", "1:1 pairs whose shape is copied from the official map", "pairs", "offset_identical_n")
    add("offset_identical_median_m", "Their median centroid offset", "m", "offset_identical_median_m")
    add("offset_other_n", "1:1 pairs drawn independently or changed since", "pairs", "offset_other_n")
    add("offset_other_median_m", "Their median centroid offset", "m", "offset_other_median_m")
    add("offset_other_p90_m", "Their 90th percentile centroid offset", "m", "offset_other_p90_m")
    add("iou_other_median", "Their median overlap ratio (IoU)", "ratio", "iou_other_median")
    add("height_pct", "Footprints with a height (largely imported from official data)", "%", "height_pct")
    add("levels_pct", "Footprints with a number of floors", "%", "levels_pct")
    add("specific_use_pct", "Footprints with a use more specific than 'building'", "%", "specific_use_pct")
    add("height_equal_pct", f"1:1 pairs with both heights where the height is within {p.HEIGHT_EQUAL_M} m of the official one", "%",
        values=(facts["heights"]["osm"]["equal_pct"], facts["heights"]["overture"]["equal_pct"]))
    add("invalid_geometry", "Invalid geometries", "footprints", "invalid_geometry")
    add("duplicate_pairs", "Near-duplicate pairs (over 90 % overlap)", "pairs", "duplicate_pairs")
    add("overlap_pairs", "Overlapping pairs (over 2 m²)", "pairs", "overlap_pairs")
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------------
def _graph_check(project: dict) -> dict:
    known = set(project["sources"])
    dangling, step_ids = [], set()
    for step in project["processing"]["steps"]:
        wanted = [step.get("source"), step.get("input"), *(step.get("inputs") or [])]
        dangling += [f"{step['id']} <- {symbol}" for symbol in wanted if symbol and symbol not in known]
        for produced in str(step.get("output", "")).split(","):
            if produced.strip():
                known.add(produced.strip())
        step_ids.add(step["id"])
    orphans = [f"{key} generated_by {out.get('generated_by')}" for key, out in project["outputs"].items()
               if out.get("generated_by") not in step_ids]
    problems = dangling + orphans
    return {"id": "manifest_graph_resolves", "status": "failed" if problems else "passed",
            "steps": len(step_ids), "problems": problems}


def _trial_cell(root: Path, p) -> dict:
    """The matching code on the hand-checked square kilometre of the scoping trial."""
    fixtures = root / "tests" / "fixtures"
    ref = gpd.read_parquet(fixtures / "trial-cell-etak.parquet")
    cell = shapely.box(*TRIAL_CELL)
    ref_geom = matching.clean(ref.geometry.values)
    inside = shapely.within(shapely.centroid(ref_geom), cell)
    core = inside & (classes.reference_scope(shapely.area(ref_geom), ref["tyyp_tekst"].values) == classes.CORE)
    got = {"core_reference": int(core.sum())}
    for name in ("osm", "overture"):
        cand = gpd.read_parquet(fixtures / f"trial-cell-{name}.parquet").to_crs(p.ANALYSIS_CRS)
        result = matching.match(ref_geom, matching.clean(cand.geometry.values), p.LINK_SHARE, p.MIN_OVERLAP_M2, p.COVER_SHARE)
        got[f"{name}_matched"] = int(((result.ref_class == matching.MATCHED) & core).sum())
    return {"id": "trial_cell_regression", "status": "passed" if got == TRIAL_EXPECTED else "failed",
            "expected": TRIAL_EXPECTED, "computed": got,
            "note": "One square kilometre in Kristiine on the scoping snapshot of 25 December 2026; expected numbers "
                    "come from an earlier, separate implementation of the same rule."}


def validate(project: dict, facts: dict, frames: dict, root: Path, run_id: str, p) -> dict:
    checks: list[dict] = []
    ref, cands, comparisons, tables = frames["ref"], frames["frames"], frames["comparisons"], frames["tables"]
    source_dir = root / "data" / "source"
    derived = root / "data" / "derived"

    geodata = {"overture_additions": frames["extra"], "disagreements": frames["disagreements"],
               "cells": frames["cells"], "districts": frames["districts_out"]}
    invalid = {name: int((~frame.geometry.is_valid).sum() + frame.geometry.is_empty.sum()) for name, frame in geodata.items()}
    checks.append({"id": "geometry_valid", "status": "passed" if not any(invalid.values()) else "failed",
                   "features_checked": int(sum(len(f) for f in geodata.values())), "invalid_or_empty": invalid,
                   "note": "Outputs hold geometry after a zero-width buffer; invalid source geometries are counted in the validity table."})

    crs_seen = {name: (gpd.read_parquet(derived / name).crs.to_string()) for name in ("overture-additions.parquet",)}
    geojson_crs = {name: pyogrio.read_info(derived / name)["crs"] for name in ("disagreements.geojson", "cells.geojson", "districts.geojson")}
    # Coordinates, not just labels: a known building must be where it stands.
    place = gpd.GeoSeries([shapely.Point(KNOWN_PLACE["lon"], KNOWN_PLACE["lat"])], crs=4326).to_crs(3301).iloc[0]
    near = ref[ref.geometry.distance(place) <= 30]
    located = len(near) > 0
    bounds = ref[ref["in_city"]].total_bounds
    in_frame = 530000 < bounds[0] < bounds[2] < 554000 and 6578000 < bounds[1] < bounds[3] < 6608000
    ok = (all(v == "EPSG:3301" for v in crs_seen.values()) and all(v == "EPSG:4326" for v in geojson_crs.values())
          and located and in_frame)
    crs_seen.update(geojson_crs)
    checks.append({"id": "crs_known", "status": "passed" if ok else "failed", "analysis_crs": "EPSG:3301",
                   "storage_crs": "EPSG:4326 (GeoJSON, RFC 7946)", "files": crs_seen,
                   "known_location": {"feature": KNOWN_PLACE["name"], "lon": KNOWN_PLACE["lon"], "lat": KNOWN_PLACE["lat"],
                                      "official_buildings_within_30_m": int(len(near)), "matches_reference": bool(located)},
                   "city_buildings_within_expected_frame": bool(in_frame)})

    counts = {name: int(len(frame)) for name, frame in geodata.items()}
    counts.update(reference_buildings=int(len(frames["ref_out"])), osm_buildings=int(len(frames["cand_out"]["osm"])))
    # Tables are keyed by file name, so that a table never stands in for the geodata file of a similar name.
    counts.update({f"{name}.csv": int(len(table)) for name, table in tables.items()})
    checks.append({"id": "row_count_gt_zero", "status": "passed" if all(v > 0 for v in counts.values()) else "failed", "rows": counts})

    ids = {"official_map.etak_id": ref["etak_id"], "osm.feature_id": cands["osm"]["feature_id"],
           "overture.feature_id": cands["overture"]["feature_id"]}
    duplicates = {k: int(v.duplicated().sum()) for k, v in ids.items()}
    nulls = {k: int(v.isna().sum()) for k, v in ids.items()}
    checks.append({"id": "no_duplicate_feature_id", "status": "passed" if not any(duplicates.values()) else "failed", "duplicates": duplicates})
    checks.append({"id": "no_null_feature_id", "status": "passed" if not any(nulls.values()) else "failed", "nulls": nulls})

    # Semantic predicates: every coded value a rule depends on is inside its documented domain.
    etak_types = set(ref["tyyp_tekst"].dropna().unique())
    known_types = {"Elu- või ühiskondlik hoone", "Kõrval- või tootmishoone"} | set(classes.ETAK_NOT_STANDING)
    statuses = set(ref["ehr_status"].dropna().unique())
    known_statuses = {"Olemas", "Lammutamisel", "Lammutatud"} | set(classes.EHR_NOT_BUILT)
    sources_seen = set(cands["overture"]["source_dataset"].unique())
    known_sources = {"OpenStreetMap", "Microsoft ML Buildings", "Esri Community Maps", "Google Open Buildings"}
    other = frames["other"]
    other_kinds = sorted({f"{a} / {b}" for a, b in zip(other["kood_tekst"], other["tyyp_tekst"])})
    semantics_ok = (etak_types <= known_types and statuses <= known_statuses and sources_seen <= known_sources
                    and set(ref["kood_tekst"].unique()) == {"Hoone"} and bool(other["kind"].notna().all())
                    and cands["osm"]["building"].notna().all())
    checks.append({"id": "source_semantics_verified", "status": "passed" if semantics_ok else "failed",
                   "official_building_types_seen": sorted(etak_types), "register_statuses_seen": sorted(statuses),
                   "register_status_missing": int(ref["ehr_status"].isna().sum()),
                   "overture_sources_seen": sorted(sources_seen), "other_official_structures_seen": other_kinds,
                   "other_official_structures_without_a_known_kind": int(other["kind"].isna().sum()),
                   "unknown_values_are_never_defaulted": "a building without register status stays in the core set and is counted in the limits"})

    acquisition = json.loads((source_dir / "acquisition.json").read_text(encoding="utf-8"))["sources"]
    incomplete, drift = [], []
    for key, entry in acquisition.items():
        if entry["matched"] != entry["returned"]:
            incomplete.append(key)
        if _sha256(source_dir / entry["file"]) != entry["sha256"]:
            drift.append(entry["file"])
    for key, source in project["sources"].items():
        pin = source.get("pin") or {}
        if pin.get("class") == "local_snapshot" and _sha256(root / pin["path"]) != pin["sha256"]:
            drift.append(f"{pin['path']} (manifest pin)")
    checks.append({"id": "source_result_complete", "status": "failed" if incomplete or drift else "passed",
                   "sources": {k: {"matched": e["matched"], "returned": e["returned"], "requests": e.get("pages", 1)}
                               for k, e in acquisition.items()},
                   "incomplete": incomplete, "hash_mismatch": drift})

    dates = facts["dates"]
    span_ok = dates["days_osm_to_official_map"] <= 14 and dates["days_overture_release_to_official_map"] <= 14
    checks.append({"id": "source_dates_within_14_days", "status": "passed" if span_ok else "warning",
                   "official_map_retrieved": dates["official_map_retrieved"], "osm_date": dates["osm"],
                   "overture_release": dates["overture_release"],
                   "days_osm_to_official_map": dates["days_osm_to_official_map"],
                   "days_overture_release_to_official_map": dates["days_overture_release_to_official_map"],
                   "overture_osm_content_date": dates["overture_osm_content"],
                   "days_overture_osm_content_to_official_map": dates["days_overture_osm_content_to_official_map"],
                   "note": "The rule is applied to the retrieval and release dates. The OpenStreetMap content inside the "
                           "Overture release is older; that gap is declared as warning DATA-002."})

    checks.append({"id": "overrides_applied", "status": "passed", "declared": len(project.get("overrides") or []),
                   "results": [], "note": "No source record is overridden in this project."})
    checks.append(_graph_check(project))

    # The page must show what the pipeline ran.
    controls = project["presentation"]["controls"]
    params = project["processing"]["parameters"]
    mismatches = []

    def expect(label, declared_value, actual):
        if declared_value != actual:
            mismatches.append(f"{label}: manifest {declared_value!r} != pipeline {actual!r}")

    cover = next(f for f in controls["filters"] if f["id"] == "cover_threshold")
    dataset = next(v for v in controls["variants"] if v["id"] == "dataset")
    measure = next(v for v in controls["variants"] if v["id"] == "measure")
    expect("controls.cover_threshold.canonical", cover["canonical"], int(round(p.COVER_SHARE * 100)))
    expect("controls.cover_threshold.options", cover["options"], [int(round(c * 100)) for c in p.COVER_SHARES])
    expect("controls.dataset.options", dataset["options"], p.DATASETS)
    expect("controls.dataset.canonical", dataset["canonical"], "osm")
    expect("controls.measure.options", measure["options"], ["count", "area"])
    for key, actual in (("link_share", p.LINK_SHARE), ("min_overlap_m2", p.MIN_OVERLAP_M2), ("cover_share", p.COVER_SHARE),
                        ("cover_shares_sensitivity", p.COVER_SHARES), ("link_shares_sensitivity", p.LINK_SHARES),
                        ("min_area_m2", classes.MIN_AREA_M2), ("official_min_area_m2", classes.ETAK_MIN_AREA_M2),
                        ("cell_m", p.CELL_M), ("min_cell_buildings", p.MIN_CELL_BUILDINGS),
                        ("vertex_tolerance_m", p.VERTEX_TOLERANCE_M), ("identical_vertex_share", p.IDENTICAL_VERTEX_SHARE),
                        ("duplicate_share", p.DUPLICATE_SHARE), ("self_overlap_m2", p.SELF_OVERLAP_M2),
                        ("height_equal_m", p.HEIGHT_EQUAL_M), ("import_2008_way_ids", list(p.IMPORT_2008_WAY_IDS)),
                        ("chance_shift_m_east", p.CHANCE_SHIFT_M), ("same_shape_m2", p.SAME_SHAPE_M2),
                        ("official_types_not_standing", sorted(classes.ETAK_NOT_STANDING)),
                        ("register_statuses_not_built", sorted(classes.EHR_NOT_BUILT)),
                        ("kinds_not_compared", sorted(classes.NOT_COMPARABLE_KINDS)),
                        ("photo_per_class", p.PHOTO_PER_CLASS), ("photo_seed", p.PHOTO_SEED), ("photo_cutoff", p.PHOTO_CUTOFF),
                        ("photo_pass_shares", p.PHOTO_PASS), ("census_tolerance_pct", p.CENSUS_TOLERANCE_PCT),
                        ("dwelling_use_prefixes", list(p.DWELLING_USE_PREFIXES))):
        expect(f"parameters.{key}", params.get(key), actual)
    cell_columns = set(frames["cells"].columns)
    for d in p.DATASETS:
        for c in p.COVER_SHARES:
            for stem in ("pct", "area_pct"):
                name = f"{d}_{stem}_{int(round(c * 100))}"
                if name not in cell_columns:
                    mismatches.append(f"cell column {name} missing for an offered control position")
    checks.append({"id": "view_controls_match_pipeline", "status": "failed" if mismatches else "passed",
                   "canonical": {"dataset": "osm", "measure": "count", "cover_threshold": int(round(p.COVER_SHARE * 100))},
                   "variants_materialised": len(p.DATASETS) * len(p.COVER_SHARES) * 2, "problems": mismatches})

    # ---- domain checks ----
    by_district = tables["district-summary"]
    partition_problems = []
    for row in by_district.itertuples():
        if row.matched + row.outdated_shape + row.missing != row.core_reference:
            partition_problems.append(f"{row.dataset}/{row.district}: classes do not add up to the core set")
    allowed = {"reference": {classes.R_MATCHED, classes.R_OUTDATED, classes.R_MISSING},
               "candidate": {classes.C_MATCHED, classes.C_DIFFERS, classes.C_SURPLUS}}
    labels_seen = {}
    for d in p.DATASETS:
        for side, values in (("reference", comparisons[d]["ref_result"]), ("candidate", comparisons[d]["cand_result"])):
            seen = pd.Series(values).value_counts(dropna=False).to_dict()
            labels_seen[f"{d}.{side}"] = {str(k): int(v) for k, v in seen.items()}
            unknown = sorted(str(k) for k in seen if k not in allowed[side])
            if unknown:
                partition_problems.append(f"{d}: {side} result labels outside the permitted three: {unknown}")
        if len(comparisons[d]["cand_result"]) != len(cands[d]) or len(comparisons[d]["ref_result"]) != len(ref):
            partition_problems.append(f"{d}: not every footprint has a result")
    checks.append({"id": "classes_partition", "status": "failed" if partition_problems else "passed",
                   "rows_checked": int(len(by_district)), "result_labels": labels_seen, "problems": partition_problems})

    totals_problems = []
    for d in p.DATASETS:
        part = by_district[by_district["dataset"] == d]
        city, parts = part[part["district"] == "Tallinn"].iloc[0], part[part["district"] != "Tallinn"]
        for column in ("core_reference", "matched", "outdated_shape", "missing", "comparable_candidates", "surplus", "shape_differs"):
            if int(parts[column].sum()) != int(city[column]):
                totals_problems.append(f"{d}.{column}: districts {int(parts[column].sum())} != city {int(city[column])}")
        key = int(round(p.COVER_SHARE * 100))
        cells = frames["cells"]
        for cell_column, city_column in ((f"{d}_matched_{key}", "matched"), ("core_reference", "core_reference"),
                                         (f"{d}_outdated_shape", "outdated_shape"), (f"{d}_missing", "missing"),
                                         (f"{d}_surplus", "surplus")):
            if int(cells[cell_column].sum()) != int(city[city_column]):
                totals_problems.append(f"{d}.{city_column}: cells {int(cells[cell_column].sum())} != city {int(city[city_column])}")
        kind_columns = [c for c in by_district.columns if c.startswith("surplus_on_") and c != "surplus_on_other_official_structure"]
        if int(city[kind_columns].sum()) != int(city["surplus_on_other_official_structure"]):
            totals_problems.append(f"{d}: surplus by kind of other structure does not add up")
    checks.append({"id": "totals_consistent", "status": "failed" if totals_problems else "passed",
                   "note": "District rows and 500 m cells add up to the city row for both datasets: core, matched, "
                           "outdated shape, missing and surplus.", "problems": totals_problems})

    sens = tables["sensitivity"]
    monotonic = True
    for d in p.DATASETS:
        part = sens[(sens["dataset"] == d) & (sens["link_share_pct"] == int(round(p.LINK_SHARE * 100)))].sort_values("cover_share_pct")
        monotonic &= bool((part["matched"].diff().dropna() <= 0).all())
    checks.append({"id": "sensitivity_monotonic", "status": "passed" if monotonic else "failed",
                   "matched_pct_by_cover_share": facts["sensitivity"],
                   "note": "A stricter cover threshold never matches more buildings."})

    # The official id that OpenStreetMap carries is independent of the geometry: where it is present and
    # still exists, it should name a building the geometric rule links the footprint to.
    osm, result = cands["osm"], comparisons["osm"]["match"]
    ref_ids = ref["etak_id"].values
    tag = osm["etak_tag"].to_numpy(dtype="float64", na_value=np.nan)
    known = np.isin(tag, ref_ids) & osm["in_city"].values
    linked = np.zeros(len(osm), dtype=bool)
    agree = np.zeros(len(osm), dtype=bool)
    linked[result.pair_cand] = True
    same = ref_ids[result.pair_ref] == tag[result.pair_cand]
    agree[result.pair_cand[same]] = True
    # Every footprint with a current id counts; one that is linked to nothing is a disagreement too.
    checked = int(known.sum())
    share = float((known & agree).sum() / checked) if checked else 0.0
    checks.append({"id": "official_id_tag_agrees_with_matching", "status": "passed" if share >= 0.90 else "failed",
                   "footprints_with_current_official_id": checked,
                   "linked_to_the_building_the_id_names": int((known & agree).sum()),
                   "share": round(share, 4), "required_share": 0.90,
                   "linked_only_to_other_buildings": int((known & linked & ~agree).sum()),
                   "linked_to_nothing": int((known & ~linked).sum())})

    both = ref["ehr_gid"].notna() & ref["ehr_gid_national"].notna()
    same_gid = (ref.loc[both, "ehr_gid"].astype(str) == ref.loc[both, "ehr_gid_national"].astype(str))
    join_share = float(same_gid.mean()) if both.any() else 0.0
    checks.append({"id": "register_join_consistent", "status": "passed" if join_share >= 0.99 else "failed",
                   "buildings_with_register_id_in_both_files": int(both.sum()), "same_register_id": int(same_gid.sum()),
                   "share": round(join_share, 4), "required_share": 0.99,
                   "official_buildings_absent_from_the_register_file": int((~ref["in_national_file"]).sum())})

    checks.append(_trial_cell(root, p))
    head = facts["headline"]

    # The published per-footprint files must give the published classes back: a reader who applies the
    # cover threshold to the downloaded covered share gets the same matched footprints.
    published = {"reference-buildings.parquet": pd.read_parquet(derived / "reference-buildings.parquet"),
                 "osm-buildings.parquet": pd.read_parquet(derived / "osm-buildings.parquet"),
                 "overture-additions.parquet": pd.read_parquet(derived / "overture-additions.parquet", columns=["cover", "result"])}
    pairs = [("reference-buildings.parquet", f"{d}_cover", f"{d}_result") for d in p.DATASETS]
    pairs += [("osm-buildings.parquet", "cover", "result"), ("overture-additions.parquet", "cover", "result")]
    cover_problems = [f"{name}: {int(wrong)} rows where {cover} >= {p.COVER_SHARE} disagrees with {result} = matched"
                      for name, cover, result in pairs
                      if (wrong := ((published[name][cover] >= p.COVER_SHARE) != (published[name][result] == "matched")).sum())]
    table = published["reference-buildings.parquet"]
    in_core = table["in_city"] & (table["scope"] == classes.CORE)
    from_download = {d: int((in_core & (table[f"{d}_cover"] >= p.COVER_SHARE)).sum()) for d in p.DATASETS}
    cover_problems += [f"{d}: {from_download[d]} from the download != {head[d]['matched']} published"
                       for d in p.DATASETS if from_download[d] != head[d]["matched"]]
    checks.append({"id": "published_cover_reproduces_classes", "status": "failed" if cover_problems else "passed",
                   "core_matched_from_download": from_download,
                   "core_matched_published": {d: head[d]["matched"] for d in p.DATASETS}, "problems": cover_problems})

    photo = tables["photo-check-summary"]
    reviewed_all = facts["photo"]["reviewed"] == facts["photo"]["cases"] and facts["photo"]["cases"] > 0
    photo_ok = reviewed_all and bool(photo["passed"].all()) and facts["photo"]["stale_verdicts"] == 0
    failing = [f"{r.sample_class}: {r.confirmed_pct} % < {r.required_pct} %" for r in photo.itertuples() if not r.passed]
    checks.append({"id": "photo_review_confirms_official_map", "status": "passed" if photo_ok else "warning",
                   "cases": facts["photo"]["cases"], "reviewed": facts["photo"]["reviewed"],
                   "stale_verdicts": facts["photo"]["stale_verdicts"],
                   "by_class": {r.sample_class: {"confirmed": int(r.official_map_confirmed), "cases": int(r.cases),
                                                 "confirmed_pct": r.confirmed_pct, "ci95_pct": [r.ci95_low_pct, r.ci95_high_pct],
                                                 "required_pct": r.required_pct, "unclear": int(r.unclear), "passed": bool(r.passed)}
                                for r in photo.itertuples()},
                   **({} if photo_ok else {"reason": ("Not every sampled case has a verdict. " if not reviewed_all else "")
                                           + ("Below the required share: " + "; ".join(failing) + "." if failing else "")}),
                   "note": "One AI reader judged the 2025 orthophoto without seeing the class; no person has checked the verdicts."})

    census = tables["census-check"]
    census_ok = bool(census["within_tolerance"].all())
    outside = [f"{r.area}: {r.difference_pct:+.1f} %" for r in census.itertuples() if not r.within_tolerance]
    checks.append({"id": "census_dwelling_buildings_agree", "status": "passed" if census_ok else "warning",
                   "tolerance_pct": p.CENSUS_TOLERANCE_PCT,
                   "difference_pct": {r.area: r.difference_pct for r in census.itertuples()},
                   **({} if census_ok else {"reason": "Outside the tolerance: " + "; ".join(outside) + "."}),
                   "note": "The census is register based, so this checks the register join of the reference, not the footprints."})

    declared_checks = list(project["validation"]["required"]) + [d["name"] for d in project["validation"]["domain_checks"]]
    seen = [c["id"] for c in checks] + ["manifest_report_parity"]
    missing = [name for name in declared_checks if seen.count(name) != 1]
    extra = [name for name in seen if name not in declared_checks]
    checks.append({"id": "manifest_report_parity", "status": "failed" if missing or extra else "passed",
                   "declared": len(declared_checks), "reported": len(seen), "missing_or_repeated": missing, "undeclared": extra})

    statuses_seen = {c["status"] for c in checks}
    status = "failed" if "failed" in statuses_seen else "warning" if statuses_seen & {"warning", "not_testable"} else "passed"
    return {"run_id": run_id, "status": status, "checks": checks,
            "headline": {d: {k: head[d][k] for k in ("core_reference", "matched", "outdated_shape", "missing", "matched_pct",
                                                    "matched_area_pct", "comparable_candidates", "surplus", "surplus_pct")}
                         for d in p.DATASETS}}


# ----------------------------------------------------------------------------
# Findings and delivery evidence
# ----------------------------------------------------------------------------
def write_findings_artifact(project: dict, facts: dict, frames: dict, report: dict, root: Path) -> Path:
    tables = frames["tables"]
    head, sens, fresh, dates = facts["headline"], facts["sensitivity"], facts["freshness"], facts["dates"]
    origin = tables["origin"].set_index("evidence")
    additions = tables["overture-additions"].set_index("source")
    photo = tables["photo-check-summary"].set_index("sample_class")
    by_result = tables["photo-check-by-result"].set_index("pipeline_result")
    census = tables["census-check"].set_index("area")
    worst = tables["worst-cells"]
    o, v = head["osm"], head["overture"]
    ov, ph = facts["overture"], facts["photo"]
    kinds = [(o["surplus_on_canopy"], "a canopy"), (o["surplus_on_greenhouse"], "a greenhouse"),
             (o["surplus_on_other_structure"], "another structure"),
             (o["surplus_on_underground_garage"] + o["surplus_on_underground_cellar"]
              + o["surplus_on_underground_building_other"], "an underground building")]
    kinds_text = ", ".join(f"{count:,} on {label}" for count, label in kinds)

    def share(key):
        return f"{origin.loc[key, 'share_pct']:.1f} %"

    extra = additions[additions.index != "OpenStreetMap"]
    photo_text = "; ".join(f"{name.replace('_', ' ')} {int(r.official_map_confirmed)} of {int(r.cases)} "
                           f"({r.confirmed_pct:.0f} %, needed {r.required_pct:.0f} %)" for name, r in photo.iterrows())
    districts_range = census.drop(index="Tallinn")["difference_pct"]
    items = [
        {"id": "F1",
         "statement": (
             f"OpenStreetMap's building footprints in Tallinn are not independent of the official map. Of "
             f"{facts['origin']['osm_buildings_in_city']:,} OpenStreetMap buildings, {share('import_2008_id')} still have a way id "
             f"from the bulk import of September 2008, {share('etak_id_tag')} carry an official map id, {share('official_tag')} "
             f"carry any official-data tag (that id, or a source tag that names the mapping agency or the address register), "
             f"{share('import_or_tag')} have the import id or any official-data tag, and {share('shape_identical')} have a shape "
             f"copied from today's official map (chance level {facts['origin']['vertex_chance_level_pct']} % per vertex). Overture takes "
             f"{additions.loc['OpenStreetMap', 'share_pct']:.1f} % of its Tallinn buildings from OpenStreetMap."),
         "evidence": ["origin", "osm_buildings", "overture_additions_table"],
         "limitations": ["An official id or address tag shows a link to official data, not that the shape was copied; "
                         "the copied-shape share is the direct evidence on shape.",
                         "The 2008 import is identified by its way id range, as described on the OpenStreetMap wiki; "
                         "its source is undocumented and only probably the official base map."]},
        {"id": "F2",
         "statement": (
             f"Against the official map of {dates['official_map_retrieved']}, OpenStreetMap ({dates['osm']}) matches "
             f"{o['matched']:,} of {o['core_reference']:,} core official buildings ({o['matched_pct']:.2f} %; "
             f"{o['matched_area_pct']:.2f} % by footprint area), has an outdated shape for {o['outdated_shape']:,} and has no "
             f"linked footprint for {o['missing']:,}. The share depends on the cover threshold: {sens['osm']['30']:.2f} % at 30 %, "
             f"{sens['osm']['50']:.2f} % at the accepted 50 % and {sens['osm']['70']:.2f} % at 70 %. Because of F1 this "
             f"measures how well OpenStreetMap follows the official map, not how accurate it is on its own."),
         "evidence": ["district_summary", "sensitivity", "reference_buildings", "cells"],
         "limitations": ["Core official buildings are 20 m² or larger, standing, and not listed as planned or under "
                         "construction in the Building Register; the other groups are reported separately.",
                         f"{facts['counts']['reference_without_register_status']:,} official buildings in Tallinn have no "
                         f"register status; {facts['counts']['core_without_register_status']:,} of them are in the core set "
                         "and the others are left out by size or type.",
                         "Linked means an overlap of at least 30 % of the smaller footprint and at least 2 m²; a missing "
                         "building may still be touched by a footprint below that rule."]},
        {"id": "F3",
         "statement": (
             f"OpenStreetMap lags on recent changes. Of the {fresh['osm']['last_12_months']:,} core official buildings whose "
             f"geometry changed in the 12 months before the snapshot it matches {fresh['osm']['last_12_months_matched_pct']:.1f} %, "
             f"and {fresh['osm']['last_24_months_matched_pct']:.1f} % of the {fresh['osm']['last_24_months']:,} changed in 24 months. "
             f"In the other direction {o['surplus']:,} comparable OpenStreetMap footprints ({o['surplus_pct']:.2f} %) have no "
             f"linked official building; {o['surplus_on_other_official_structure']:,} of them lie on something the official map "
             f"records in another layer ({kinds_text})."),
         "evidence": ["lag_by_year", "district_summary", "disagreements", "worst_cells"],
         "limitations": ["The date is the last change of the official geometry, not the year of construction.",
                         f"The worst cell is {worst.iloc[0]['cell_id']} in {worst.iloc[0]['district']} "
                         f"({worst.iloc[0]['osm_matched_pct']:.1f} % matched of {int(worst.iloc[0]['core_reference'])})."]},
        {"id": "F4",
         "statement": (
             f"Overture release {dates['overture_release']} adds {int(extra['buildings'].sum()):,} footprints to its "
             f"OpenStreetMap part: " + "; ".join(f"{int(r.buildings):,} from {name} (median {r.median_area_m2:.0f} m², "
                                               f"{r.shape_identical_pct:.0f} % with a shape copied from the official map)"
                                               for name, r in extra.iterrows())
             + f". Of the {ov['osm_gap']:,} core official buildings that OpenStreetMap does not match, these footprints match "
               f"{ov['additions_fill_osm_gap_alone']:,} on their own and help to match {ov['additions_fill_osm_gap_jointly']:,} more "
               f"together with Overture's OpenStreetMap part; {ov['additions_comparable_surplus']:,} comparable ones have no "
               f"linked official building. Overture as a whole matches "
               f"{v['matched_pct']:.2f} % of the core official buildings, although its OpenStreetMap content dates from "
               f"{dates['overture_osm_content']}, {dates['days_overture_osm_content_to_official_map']} days before the official snapshot."),
         "evidence": ["overture_additions_table", "overture_additions", "district_summary"],
         "limitations": ["Overture is shown as what it adds to OpenStreetMap, not as a second independent dataset.",
                         f"Overture gives no class to some footprints whose OpenStreetMap source is tagged as a ruin, "
                         f"building site or similar. {ov['osm_excluded_kinds_counted_in_overture']} objects of the same "
                         f"version are left out of the comparable set for OpenStreetMap but counted for Overture, "
                         f"{ov['osm_excluded_kinds_counted_in_overture_surplus']} of them as surplus."]},
        {"id": "F5",
         "statement": (
             f"Where a shape is copied from the official map the centroid offset says nothing: median "
             f"{o['offset_identical_median_m']} m over {o['offset_identical_n']:,} one-to-one pairs. For the other "
             f"{o['offset_other_n']:,} pairs the median offset is {o['offset_other_median_m']} m and the 90th percentile "
             f"{o['offset_other_p90_m']} m. {o['height_pct']:.1f} % of OpenStreetMap buildings have a height and "
             f"{facts['heights']['osm']['equal_pct']:.1f} % of the comparable heights are within "
             f"{facts['parameters']['height_equal_m']} m of the official one, so heights are "
             f"largely imported; {o['levels_pct']:.1f} % have a number of floors and {o['specific_use_pct']:.1f} % a specific use."),
         "evidence": ["city_summary", "district_summary", "validity"],
         "limitations": ["The offset of pairs that are not copies still includes shapes that were copied earlier and "
                         "changed in the official map since."]},
        {"id": "F6",
         "statement": (
             f"Cross-checks. A blind review of {ph['cases']} sampled cases on the 2025 orthophoto asked whether the "
             f"photo agrees with the official map: {photo_text}. {ph['unclear']} outlines could not be judged and count as no "
             f"agreement (the reader's notes name trees or shadow for {ph['unclear_notes_naming_trees_or_shadow']} of them); of the "
             f"clear verdicts the shares are {', '.join(f'{r.confirmed_of_decided_pct:.1f} %' for _, r in photo.iterrows())}. "
             f"The third class holds {int(by_result.loc['surplus', 'cases'])} surplus footprints and "
             f"{int(by_result.loc['shape_differs', 'cases'])} whose shape differs from a linked official building. At "
             f"{int(by_result.loc['surplus', 'building'])} of the {int(by_result.loc['surplus', 'cases'])} surplus footprints a "
             f"building stands that fits the OpenStreetMap outline; at "
             f"{int(by_result.loc['surplus', 'nothing'] + by_result.loc['surplus', 'other_structure'])} there is nothing or no "
             f"building. Dwelling buildings of the reference differ from the 2021 census by "
             f"{census.loc['Tallinn', 'difference_pct']:+.1f} % for the city and by {districts_range.min():+.1f} % to "
             f"{districts_range.max():+.1f} % by district (tolerance ±{facts['parameters']['census_tolerance_pct']:.0f} %)."),
         "evidence": ["photo_check_summary", "photo_check_by_result", "photo_check_cases", "census_check"],
         "limitations": ["One AI reader judged the photos and no person has checked the verdicts; the case list is published "
                         "for spot checks.",
                         "Official buildings whose geometry changed on or after the first flight day (10 May 2025) were left "
                         "out of the sample, and so were OpenStreetMap footprints whose only version is that recent. An "
                         f"OpenStreetMap footprint that was edited later stayed in: {ph['osm_cases_edited_after_photo']} of the "
                         "100 sampled were last edited after the flight, and the snapshot does not say whether their outline "
                         "existed on that day.",
                         f"On the sheets the reader saw, the outline was displaced from the photo by up to "
                         f"{ph['sheet_outline_shift_max_m']} m, and by more than 0.3 m in {ph['sheet_outline_shift_over_0_3_m']} of "
                         f"the {ph['cases']} cases ({ph['sheet_outline_shift_over_0_3_m_shape_cases']} of the "
                         f"{ph['shape_cases']} cases where the fit of the outline decides): the photo was requested for a box "
                         "rounded to whole metres and the outline drawn at its exact coordinates. Whether a building stands "
                         "is hardly affected; the judgement of outline fit can be. The verdicts were not redone.",
                         "The census is register based and five years older than the reference."]},
    ]
    scope = (f"Tallinn (8 city districts, {facts['counts']['reference_in_city']:,} official buildings, "
             f"{facts['counts']['osm_in_city']:,} OpenStreetMap and {facts['counts']['overture_in_city']:,} Overture footprints), "
             f"matched in EPSG:3301")
    path = oms_findings.write_findings(root, project, report=report, scope=scope, findings=items)
    log.info("findings written (%s)", path.relative_to(root).as_posix())
    return path


def write_delivery_evidence(project: dict, root: Path) -> None:
    oms_delivery.write_evidence(root, project)
    log.info("delivery evidence written")


# ----------------------------------------------------------------------------
# Dashboard
# ----------------------------------------------------------------------------
def _geojson(frame: gpd.GeoDataFrame, decimals: int = 6) -> dict:
    out = frame.to_crs(4326)
    out["geometry"] = shapely.make_valid(shapely.set_precision(out.geometry.values, 10 ** -decimals))
    out = out[~out.geometry.is_empty]
    return json.loads(out.to_json(drop_id=True))


def _static_provenance_html(project: dict, tables: dict, facts: dict) -> str:
    """The provenance strip that is visible when the page opens: sources with dates, and table downloads."""
    esc = html_lib.escape
    # Every provider is named in full: the delivery check looks for each source's provider text here.
    providers = list(dict.fromkeys(str(src.get("provider", "")).strip() for src in project["sources"].values()
                                   if src.get("provider")))
    dates = facts["dates"]
    links = " · ".join(
        f'{esc(table["title"])}: ' + " ".join(f'<a href="{esc(d["href"], quote=True)}" download>{esc(d["format"].upper())}</a>'
                                              for d in table["downloads"]) for table in tables.values())
    return (
        '<section data-openmapstack-provenance aria-label="Data provenance and table downloads" class="oms-provenance">'
        f'<div><b>Sources:</b> {" · ".join(esc(p) for p in providers)}</div>'
        f'<div><b>Dates:</b> official map {esc(dates["official_map_retrieved"])} · OpenStreetMap {esc(dates["osm"])} · '
        f'Overture {esc(dates["overture_release"])} (its OpenStreetMap content: {esc(dates["overture_osm_content"])})</div>'
        f'<details class="dl"><summary>Table downloads</summary>{links}</details>'
        '</section>')


def render_dashboard(project: dict, facts: dict, frames: dict, report: dict, root: Path,
                     started: datetime.datetime, completed: datetime.datetime) -> None:
    presentation = project["presentation"]
    sources = []
    for key, source in project["sources"].items():
        sources.append({"key": key, "provider": source["provider"], "dataset": source["dataset"], "role": source.get("role"),
                        "url": source.get("portal_page") or source["source_url"],
                        "retrieved_at": str(source["access"]["retrieved_at"]), "version": source["version"]["identifier"],
                        "license": source["license"]["name"], "license_url": source["license"].get("url"),
                        "attribution": source["license"].get("attribution"),
                        "rows": source["access"]["file"].get("row_count"), "rationale": source.get("rationale"),
                        "file": source["access"]["file"].get("name")})
    tables = {}
    for entry in presentation["tables"]:
        output = project["outputs"][entry["output"]]
        name = Path(output["path"]).stem
        tables[entry["output"]] = {
            "title": entry["title"], "columns": output["table"]["columns"], "rows": _records(frames["tables"][name]),
            "default_sort": entry.get("default_sort"),
            "downloads": [{"format": fmt, "href": str(Path(output["path"]).with_suffix("." + fmt))} for fmt in entry["downloads"]]}
    findings_payload = oms_findings.read_findings(root, project)
    cells = frames["cells"].drop(columns=["core_area_m2"])
    payload = {
        "project": project["project"] | {"status": "validated" if report["status"] == "passed" else report["status"]},
        "run": {"id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(),
                "status": report["status"]},
        "interpretation": project["interpretation"], "warnings": project.get("warnings") or [],
        "findings": findings_payload,
        "steps": [{"id": s["id"], "operation": s["operation"], "crs": s.get("crs")} for s in project["processing"]["steps"]],
        "sources": sources, "validation": report, "facts": facts,
        "outputs": [{"key": k, "path": o["path"], "format": o["format"], "kind": o.get("kind", "geodata"),
                     "license": o.get("license")} for k, o in project["outputs"].items()],
        "controls": presentation["controls"], "layout": presentation["layout"], "basemap": presentation["map"]["basemap"],
        "layer_groups": presentation["map"]["layer_groups"], "layers": presentation["map"]["layers"],
        "style": STYLE, "tables": tables, "verdict_text": VERDICT_TEXT,
        "data": {"cells": _geojson(cells, 5), "districts": _geojson(frames["districts_out"], 5),
                 "disagreements": _geojson(frames["disagreements"], 6)},
    }
    target = next(t for t in oms_delivery.targets(project) if t.get("kind") == "dashboard")
    view_meta = (f'<script id="openmapstack-view" type="application/json">'
                 f'{oms_delivery.metadata_json(root, project, target)}</script>')
    credit_html = oms_credits.html_credits(oms_credits.credit_payload(project, completed_at=completed.isoformat()))
    template = (root / "dashboard.template.html").read_text(encoding="utf-8")
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = (template.replace("__TITLE__", html_lib.escape(project["project"]["title"]))
            .replace("<!--__OMS_VIEW_META__-->", view_meta)
            .replace("<!--__OMS_CREDITS__-->", credit_html)
            .replace("<!--__OMS_PROVENANCE__-->", _static_provenance_html(project, tables, facts))
            .replace("/*__PAYLOAD__*/null", blob))
    (root / "dashboard.html").write_text(page, encoding="utf-8")
    log.info("dashboard written (%.1f MB)", len(page.encode("utf-8")) / 1e6)


# ----------------------------------------------------------------------------
# Run record
# ----------------------------------------------------------------------------
def _file_set_hash(root: Path, paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for relative in sorted({path.relative_to(root).as_posix() for path in paths}):
        encoded = relative.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        digest.update((root / relative).read_bytes())
    return "sha256:" + digest.hexdigest()


def _inventory(root: Path, paths: list[Path]) -> list[dict]:
    return [{"path": relative, "sha256": _sha256(root / relative)}
            for relative in sorted({path.relative_to(root).as_posix() for path in paths})]


def finalize_run(project: dict, report: dict, root: Path, started: datetime.datetime,
                 completed: datetime.datetime, environment: dict) -> None:
    """Write the report and run record, then point project.yaml at them. The
    pipeline owns runs.latest and project.status; they are never edited by hand."""
    inputs = {path for folder in ("data/source", "data/overrides") if (root / folder).is_dir()
              for path in (root / folder).rglob("*") if path.is_file()}
    implementation = project["runtime"]["implementation"]
    inputs |= {root / implementation["pipeline"], *[root / dep for dep in implementation.get("dependencies") or []]}
    outputs = []
    for output in project["outputs"].values():
        outputs.append(root / output["path"])
        outputs += [(root / output["path"]).with_suffix("." + fmt) for fmt in output.get("downloads") or []]
    report["inputs_hash"] = _file_set_hash(root, sorted(inputs))
    report["outputs_hash"] = _file_set_hash(root, outputs)
    (root / "validation" / "latest-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    run_file = root / "runs" / f"{report['run_id']}.json"
    run_file.write_text(json.dumps({
        "run_id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(),
        "status": report["status"], "inputs_hash": report["inputs_hash"], "outputs_hash": report["outputs_hash"],
        "validation_report": "validation/latest-report.json", "environment": environment,
        "headline": report["headline"], "inputs": _inventory(root, sorted(inputs)), "outputs": _inventory(root, outputs),
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))
    manifest["project"]["status"] = "validated" if report["status"] == "passed" else report["status"]
    manifest["project"]["updated_at"] = completed.isoformat()
    manifest["runs"] = {"latest": {
        "id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(),
        "status": report["status"], "inputs_hash": report["inputs_hash"], "outputs_hash": report["outputs_hash"],
        "record": {"path": run_file.relative_to(root).as_posix()},
        "validation_report": {"path": "validation/latest-report.json"}}}
    (root / "project.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
