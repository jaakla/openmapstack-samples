"""Bookkeeping and views of the vegetation change sample.

Everything here is downstream of the analysis in pipeline.py: the facts handed
to the validation stage, findings.md, the dashboard and the run record. Nothing
in this module measures a pixel or decides a result.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import html as html_escape
import json
import logging
from pathlib import Path

import numpy as np
import openmapstack
import rasterio
import shapely
import yaml
from openmapstack import credits as oms_credits, delivery as oms_delivery, findings as oms_findings
from shapely.geometry import shape

import change

log = logging.getLogger("pipeline")

# Colours of the map, the legend and the overview rasters (R, G, B, alpha).
COLOURS = {
    "loss": "#d1432f", "gain": "#1f7fb8", "arable": "#b9b6aa", "water": "#9ec3da", "guard": "#d6d3c8",
    "no_data": "#5c5b57", "settlement_line": "#3d3c39", "boundary": "#1d1c1a",
}
STATUS_PALETTE = [
    (0, 0, 0, 0),            # 0 outside
    (0, 0, 0, 0),            # 1 stable (transparent: the basemap shows)
    (0, 0, 0, 0),            # 2 loss (drawn as vector patches)
    (0, 0, 0, 0),            # 3 gain (drawn as vector patches)
    (185, 182, 170, 150),    # 4 arable
    (158, 195, 218, 150),    # 5 water
    (214, 211, 200, 150),    # 6 guard band
    (92, 91, 87, 200),       # 7 not enough clear data
]
DIFFERENCE_PALETTE = [
    (0, 0, 0, 0),            # 0 no value
    (140, 29, 24, 230), (209, 67, 47, 230), (238, 139, 110, 230), (248, 205, 186, 200),
    (245, 244, 240, 90),     # 5 within +-0.05
    (190, 219, 235, 200), (116, 173, 209, 230), (31, 127, 184, 230), (12, 74, 122, 230),
]


def openmapstack_version() -> str:
    return getattr(openmapstack, "__version__", "unknown")


def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


# ----------------------------------------------------------------------------
# Facts: plain numbers and rows, ready for the report, findings and the page
# ----------------------------------------------------------------------------
def collect_facts(project: dict, grid: dict, masks: dict, scenes: dict, result: dict, checks: dict,
                  summary: dict, patches: list[dict], exported: dict, constants: dict) -> dict:
    ha = change.hectares
    inside = grid["municipality"]
    total = summary["total"]
    classes = result["classes"]
    k = change.THRESHOLD_K
    loss_patches = [p for p in patches if p["kind"] == "loss"]
    gain_patches = [p for p in patches if p["kind"] == "gain"]
    scene_months = {year: sorted({row["date"][5:7] for row in scenes["scene_rows"] if row["year"] == year})
                    for year in (constants["year_a"], constants["year_b"])}
    counts = {year: scenes["years"][year]["count"] for year in scenes["years"]}
    facts = {
        "area": {"name": grid["boundary_properties"]["omavalitsus"], "county": grid["boundary_properties"]["maakond"],
                 "ehak_code": grid["boundary_properties"]["ehak_kood"],
                 "polygon_area_ha": round(grid["polygon"].area / 10_000, 2),
                 "raster_area_ha": float(ha(inside.sum())), "settlement_units": len(grid["units"])},
        "frame": grid["frame"], "years": [constants["year_a"], constants["year_b"]],
        "parameters": {
            "cell_m": change.CELL_M, "scl_clear_classes": list(change.SCL_CLEAR), "min_band_sum": change.MIN_BAND_SUM,
            "min_clear_observations": change.MIN_CLEAR_OBSERVATIONS, "threshold_k": k,
            "threshold_k_step": change.THRESHOLD_K_STEP, "min_patch_pixels": change.MIN_PATCH_PIXELS,
            "min_patch_ha": change.MIN_PATCH_PIXELS / 100, "patch_connectivity": change.PATCH_CONNECTIVITY,
            "guard_pixels": constants["guard_pixels"], "sensitivity_k": constants["sensitivity_k"],
            "overview_cell_m": constants["overview_cell_m"], "difference_bins": constants["difference_bins"],
            "patch_size_options_ha": constants["patch_size_options_ha"], "season_window": constants["season_window"],
        },
        "threshold": {"centre": round(result["centre"], 4), "sigma": round(result["sigma"], 4), "k": k,
                      "loss_at_or_below": round(result["centre"] - k * result["sigma"], 4),
                      "gain_at_or_above": round(result["centre"] + k * result["sigma"], 4)},
        "total": total, "year_rows": summary["year_rows"], "scene_rows": scenes["scene_rows"],
        "scene_months": {str(year): months for year, months in scene_months.items()},
        "settlement_rows": summary["settlement_rows"], "landcover_rows": summary["landcover_rows"],
        "sensitivity_rows": summary["sensitivity_rows"], "patch_size_rows": summary["patch_size_rows"],
        "unassigned_cells": summary["unassigned_cells"],
        "masked": {
            "arable_pct_of_municipality": round(100 * total["arable_masked_ha"] / total["area_ha"], 2),
            "water_pct_of_municipality": round(100 * total["water_masked_ha"] / total["area_ha"], 2),
            "guard_pct_of_municipality": round(100 * total["guard_masked_ha"] / total["area_ha"], 2),
            "analysed_pct_of_municipality": round(100 * total["analysed_ha"] / total["area_ha"], 2),
            "no_data_pct_of_analysed": round(100 * total["no_data_ha"] / total["analysed_ha"], 3),
            "arable_pct_of_land": round(100 * total["arable_masked_ha"]
                                        / (total["area_ha"] - total["water_masked_ha"]), 2),
        },
        "cells": {
            "municipality": int(inside.sum()), "arable": int(masks["arable"].sum()), "water": int(masks["water"].sum()),
            "guard": int(masks["guard"].sum()), "analysed": int(masks["analysed"].sum()),
            "compared": int(result["compared"].sum()), "stable": int((classes == change.STABLE).sum()),
            "loss": int((classes == change.LOSS).sum()), "gain": int((classes == change.GAIN).sum()),
            "change_on_masked": int(((classes == change.LOSS) | (classes == change.GAIN))[~masks["analysed"]].sum()),
            "min_clear_count_on_compared": {str(year): int(counts[year][result["compared"]].min()) for year in counts},
        },
        "patches": {
            "loss": len(loss_patches), "gain": len(gain_patches),
            "loss_ha": round(sum(p["area_ha"] for p in loss_patches), 2),
            "gain_ha": round(sum(p["area_ha"] for p in gain_patches), 2),
            "smallest_ha": min((p["area_ha"] for p in patches), default=0.0),
            "largest_loss": [{key: p[key] for key in ("id", "area_ha", "settlement", "land_cover")}
                             for p in loss_patches[:5]],
            "largest_gain": [{key: p[key] for key in ("id", "area_ha", "settlement", "land_cover")}
                             for p in gain_patches[:5]],
            "duplicate_ids": len(patches) - len({p["id"] for p in patches}),
            "invalid_or_empty": sum((not p["_wgs"].is_valid) or p["_wgs"].is_empty for p in patches),
        },
        "cross_check": {"forest_loss": checks["hansen_result"], "forest_notices": checks["notice_result"]},
        "overview": exported["overview"], "status_classes": constants["status_classes"],
        "notice_groups": constants["notice_groups"],
    }
    return facts


# ----------------------------------------------------------------------------
# Validation stage
# ----------------------------------------------------------------------------
def validate(project: dict, facts: dict, root: Path, run_id: str) -> dict:
    checks: list[dict] = []
    source_dir = root / "data" / "source"
    derived = root / "data" / "derived"

    def add(check_id: str, ok, **details) -> None:
        status = ok if isinstance(ok, str) else ("passed" if ok else "failed")
        checks.append({"id": check_id, "status": status, **details})

    # Sources: every pinned snapshot matches its manifest pin and the acquisition record.
    acquisition = json.loads((source_dir / "acquisition.json").read_text(encoding="utf-8"))
    recorded = {entry["file"]: entry["sha256"] for entry in acquisition["sources"].values()}
    drift, pinned = [], 0
    for key, source in project["sources"].items():
        pin = source["pin"]
        actual = sha256_file(root / pin["path"])
        pinned += 1
        if actual != pin["sha256"] or recorded.get(Path(pin["path"]).name) != actual:
            drift.append(key)
    add("source_pins_match", not drift, sources_checked=pinned, hash_mismatch=drift)

    incomplete = []
    for name, entry in acquisition["sources"].items():
        for layer in entry.get("layers") or [entry]:
            if "matched" in layer and layer["matched"] != layer["returned"]:
                incomplete.append(f"{name}:{layer.get('type_name', '')}")
    add("source_result_complete", not incomplete, incomplete=incomplete,
        requests_checked=sum(len(entry.get("layers") or [entry]) for entry in acquisition["sources"].values()))

    # A licence is resolved when the manifest names one. "The service declares no fees" is an access condition,
    # not a licence, and does not count.
    def names_a_licence(name: str) -> bool:
        lowered = name.lower()
        return (not any(marker in lowered for marker in ("not stated", "unknown", "unresolved"))
                and any(token in lowered for token in ("licence", "license", "cc by", "cc-by", "cc0", "data terms")))

    unresolved = [key for key, source in project["sources"].items() if not names_a_licence(source["license"]["name"])]
    without_attribution = [key for key, source in project["sources"].items() if not source.get("attribution")]
    add("source_licenses_resolved", "warning" if unresolved or without_attribution else "passed",
        unresolved=unresolved, without_attribution=without_attribution,
        licences={key: source["license"]["name"] for key, source in project["sources"].items()})

    # Every scene window was checked against its pinned hash by the loader; a mismatch stops the run.
    add("scene_windows_match_pins", len(facts["scene_rows"]) > 0,
        scenes=len(facts["scene_rows"]), windows_checked=3 * len(facts["scene_rows"]),
        note="imagery.load_pinned_window raises on any window whose pixels differ from the pinned SHA-256")

    # Coordinates, not just labels: the status raster is on the EPSG:3301 grid and a known place lands where it is.
    with rasterio.open(derived / "change-status-10m.tif") as dataset:
        raster_crs = dataset.crs.to_string()
        raster_ok = (dataset.transform.c, dataset.transform.f, dataset.transform.a) == (
            facts["frame"]["west"], facts["frame"]["north"], facts["frame"]["cell_m"])
        status = dataset.read(1)
    settlements = json.loads((derived / "settlements.geojson").read_text(encoding="utf-8"))["features"]
    patches = json.loads((derived / "change-patches.geojson").read_text(encoding="utf-8"))["features"]
    probe = shapely.Point(26.4211, 58.2228)                  # Elva town centre, lon/lat
    hit = [f["properties"]["settlement"] for f in settlements if shape(f["geometry"]).contains(probe)]
    lon = [c for f in patches[:200] for c in np.asarray(shape(f["geometry"]).exterior.coords)[:, 0]] if patches else [26.3]
    lat = [c for f in patches[:200] for c in np.asarray(shape(f["geometry"]).exterior.coords)[:, 1]] if patches else [58.2]
    in_frame = 25.9 < min(lon) and max(lon) < 26.7 and 58.0 < min(lat) and max(lat) < 58.5
    add("crs_known", raster_crs == "EPSG:3301" and raster_ok and hit == ["Elva linn"] and in_frame,
        analysis_crs="EPSG:3301", raster_crs=raster_crs, raster_on_analysis_grid=bool(raster_ok),
        storage_crs="EPSG:4326 (GeoJSON, RFC 7946, longitude first)",
        known_location={"point_lon_lat": [26.4211, 58.2228], "expected": "Elva linn", "found": hit},
        patches_within_lon_lat_frame=bool(in_frame))

    geometries = [shape(f["geometry"]) for f in patches + settlements]
    invalid = sum((not g.is_valid) or g.is_empty for g in geometries)
    add("geometry_valid", invalid == 0, features_checked=len(geometries), invalid_or_empty=invalid)
    rows = {"change_patches": len(patches), "settlements": len(settlements),
            "change_by_settlement": len(facts["settlement_rows"]), "change_by_land_cover": len(facts["landcover_rows"]),
            "threshold_sensitivity": len(facts["sensitivity_rows"]), "scenes": len(facts["scene_rows"]),
            "forest_loss_cross_check": len(facts["cross_check"]["forest_loss"]["by_year"]),
            "minimum_patch_sensitivity": len(facts["patch_size_rows"])}
    add("row_count_gt_zero", all(value > 0 for value in rows.values()), rows=rows)
    ids = [f["properties"]["id"] for f in patches]
    add("no_duplicate_patch_id", len(ids) == len(set(ids)), duplicates=len(ids) - len(set(ids)))

    # The manifest states the same method constants the code used.
    declared = project["processing"]["parameters"]
    used = facts["parameters"]
    mismatches = [f"{name}: manifest {declared.get(name)!r} != pipeline {used[name]!r}" for name in (
        "cell_m", "scl_clear_classes", "min_band_sum", "min_clear_observations", "threshold_k", "threshold_k_step",
        "min_patch_pixels", "min_patch_ha", "patch_connectivity", "guard_pixels", "patch_size_options_ha",
        "season_window") if declared.get(name) != used[name]]
    control = next(c for c in project["presentation"]["controls"]["filters"] if c["id"] == "min_patch_ha")
    if control["canonical"] != used["min_patch_ha"]:
        mismatches.append("control min_patch_ha canonical differs from the pipeline")
    if control["options"] != used["patch_size_options_ha"]:
        mismatches.append("control min_patch_ha options differ from the pipeline")
    if declared.get("years") != facts["years"]:
        mismatches.append("parameters.years differ from the pipeline")
    add("parameters_match_manifest", not mismatches, problems=mismatches)

    # ---- domain checks ----
    scene_rows = facts["scene_rows"]
    double = [row["scene_id"] for row in scene_rows if row["offset_already_applied"] and row["applied_offset"] != 0]
    missed = [row["scene_id"] for row in scene_rows
              if not row["offset_already_applied"] and row["declared_offset"] not in (None, 0) and row["applied_offset"] == 0]
    medians = {str(row["year"]): row["median_ndvi_woody"] for row in facts["year_rows"]}
    plausible = all(0.70 <= value <= 0.97 for value in medians.values())
    add("reflectance_offset_handled", not double and not missed and plausible,
        scenes=len(scene_rows),
        processing_baselines={str(year): sorted({row["processing_baseline"] for row in scene_rows if row["year"] == year})
                              for year in facts["years"]},
        declared_offsets=sorted({str(row["declared_offset"]) for row in scene_rows}),
        catalogue_says_offset_already_applied=sorted({row["offset_already_applied"] for row in scene_rows}),
        applied_offsets=sorted({row["applied_offset"] for row in scene_rows}),
        offset_applied_twice=double, offset_not_applied=missed, median_ndvi_woody=medians,
        note="Scale and offset are read from each item; an offset the catalogue has already applied is not applied again.")

    window = facts["parameters"]["season_window"]
    outside = [row["scene_id"] for row in scene_rows if not (window[0] <= row["date"][5:] <= window[1])]
    months = facts["scene_months"]
    same_months = len({tuple(value) for value in months.values()}) == 1
    add("same_season_window", not outside and same_months, season_window=window, scene_months=months,
        scenes_outside_window=outside)

    minimum = facts["parameters"]["min_clear_observations"]
    counts_ok = all(value >= minimum for value in facts["cells"]["min_clear_count_on_compared"].values())
    no_data_pct = facts["masked"]["no_data_pct_of_analysed"]
    add("clear_observation_minimum", "passed" if counts_ok and no_data_pct <= 5 else ("warning" if counts_ok else "failed"),
        min_clear_observations=minimum, lowest_count_on_compared_cells=facts["cells"]["min_clear_count_on_compared"],
        no_data_pct_of_analysed_land=no_data_pct, accepted_no_data_pct=5,
        analysed_land_with_enough_clear_data_pct={str(row["year"]): row["analysed_land_with_enough_clear_data_pct"]
                                                  for row in facts["year_rows"]},
        low_reflectance_rule={
            "min_band_sum": facts["parameters"]["min_band_sum"],
            "observations_without_ndvi_on_analysed_land": {
                str(row["year"]): row["low_reflectance_excluded_observations"] for row in facts["year_rows"]},
            "observations_without_ndvi_in_municipality": {
                str(row["year"]): row["low_reflectance_excluded_observations_municipality"] for row in facts["year_rows"]},
            "of_which_on_masked_water": {
                str(row["year"]): row["low_reflectance_excluded_observations_on_masked_water"] for row in facts["year_rows"]},
            "cells_no_data_only_by_this_rule": {
                str(row["year"]): row["cells_no_data_only_by_low_reflectance_rule"] for row in facts["year_rows"]},
            "note": "A clear-class observation whose red + nir reflectance is below min_band_sum has no NDVI and "
                    "does not count as a clear observation."})

    cells = facts["cells"]
    area = facts["area"]
    closes = (cells["municipality"] == cells["arable"] + cells["water"] + cells["guard"] + cells["analysed"]
              and cells["compared"] == cells["stable"] + cells["loss"] + cells["gain"]
              and cells["analysed"] >= cells["compared"])
    by_unit = sum(round(row["area_ha"] * 100) for row in facts["settlement_rows"]) + facts["unassigned_cells"]
    raster_vs_polygon = abs(area["raster_area_ha"] - area["polygon_area_ha"]) / area["polygon_area_ha"]
    status_counts = {str(code): int((status == code).sum()) for code in sorted(facts["status_classes"], key=int)}
    raster_agrees = (status_counts["2"] == cells["loss"] and status_counts["3"] == cells["gain"]
                     and status_counts["1"] == cells["stable"])
    add("area_accounting_closes", closes and by_unit == cells["municipality"] and raster_vs_polygon < 0.001 and raster_agrees,
        cells=cells, settlement_cells_plus_unassigned=by_unit, unassigned_cells=facts["unassigned_cells"],
        municipality_polygon_ha=area["polygon_area_ha"], municipality_raster_ha=area["raster_area_ha"],
        raster_vs_polygon_relative_difference=round(raster_vs_polygon, 6), status_raster_cells=status_counts)

    total = facts["total"]
    patch = facts["patches"]
    patch_ok = (abs(patch["loss_ha"] - total["loss_ha"]) < 0.005 and abs(patch["gain_ha"] - total["gain_ha"]) < 0.005
                and patch["smallest_ha"] >= facts["parameters"]["min_patch_ha"] and patch["invalid_or_empty"] == 0)
    add("patches_match_raster", patch_ok, patch_loss_ha=patch["loss_ha"], raster_loss_ha=total["loss_ha"],
        patch_gain_ha=patch["gain_ha"], raster_gain_ha=total["gain_ha"], smallest_patch_ha=patch["smallest_ha"],
        minimum_mapped_patch_ha=facts["parameters"]["min_patch_ha"],
        note="Each polygon's area in EPSG:3301 equals its cell count x 100 m2; the pipeline stops otherwise.")

    add("farmland_and_water_masked", cells["change_on_masked"] == 0, change_cells_on_masked_land=cells["change_on_masked"],
        arable_pct_of_municipality=facts["masked"]["arable_pct_of_municipality"],
        water_pct_of_municipality=facts["masked"]["water_pct_of_municipality"],
        guard_pct_of_municipality=facts["masked"]["guard_pct_of_municipality"])

    rows_k = sorted(facts["sensitivity_rows"], key=lambda row: row["k"])
    monotonic = all(rows_k[i]["loss_ha"] >= rows_k[i + 1]["loss_ha"] and rows_k[i]["gain_ha"] >= rows_k[i + 1]["gain_ha"]
                    for i in range(len(rows_k) - 1))
    spread = sensitivity_spread(rows_k)
    add("threshold_sensitivity_reported", monotonic and len(rows_k) == 3,
        k_values=[row["k"] for row in rows_k], loss_ha=[row["loss_ha"] for row in rows_k],
        gain_ha=[row["gain_ha"] for row in rows_k], change_vs_canonical_pct=spread)

    forest = facts["cross_check"]["forest_loss"]
    add("cross_check_forest_loss_location", "passed" if forest["location_ok"] else "warning",
        **{key: forest[key] for key in (
            "product", "mapped_woody_loss_ha", "mapped_on_hansen_2022_2025_ha", "mapped_on_hansen_2001_2021_ha",
            "mapped_on_no_hansen_loss_ha", "location_share", "location_share_required", "location_ok")},
        **({} if forest["location_ok"] else {
            "reason": "Less of the mapped loss on forest and shrub land lies on forest loss pixels of 2022-2025 than "
                      "required."}))
    add("cross_check_forest_loss_area", "passed" if forest["area_ok"] else "warning",
        **{key: forest[key] for key in (
            "product", "mapped_woody_loss_ha", "hansen_loss_ha_matched_years", "matched_years", "hansen_loss_ha_2022_2025",
            "hansen_loss_ha_2023_2024", "area_difference", "area_difference_accepted", "area_ok",
            "mapped_to_hansen_matched_ratio", "hansen_matched_mapped_as_loss_ha", "hansen_matched_mapped_share")},
        mapped_share_by_loss_year_pct={str(row["loss_year"]): row["mapped_share_pct"] for row in forest["by_year"]},
        **({} if forest["area_ok"] else {
            "reason": "The mapped loss on forest and shrub land differs from the forest loss product by more than the "
                      "accepted difference. Clearings of earlier years are green again and are not mapped; see warnings "
                      "METHOD-001 and CROSSCHECK-001."}))
    notices = facts["cross_check"]["forest_notices"]
    add("cross_check_forest_notices", "passed" if notices["share_ok"] else "warning",
        **{key: notices[key] for key in (
            "register", "features_in_snapshot", "used_by_work_code", "skipped_decided_after_window",
            "skipped_not_approved", "unknown_work_codes", "decided_until", "mapped_woody_loss_ha",
            "in_regeneration_or_clearing_notice_ha", "in_sanitary_notice_only_ha", "in_tending_or_other_notice_only_ha",
            "in_no_notice_ha", "share_in_regeneration_clearing_or_sanitary", "share_required", "share_ok")},
        **({} if notices["share_ok"] else {"reason": "Less of the mapped woody loss lies inside a forest notice than expected."}))

    declared_checks = list(project["validation"]["required"]) + [d["name"] for d in project["validation"]["domain_checks"]]
    seen = [c["id"] for c in checks] + ["manifest_report_parity"]
    missing = [name for name in declared_checks if seen.count(name) != 1]
    extra = [name for name in seen if name not in declared_checks]
    checks.append({"id": "manifest_report_parity", "status": "failed" if missing or extra else "passed",
                   "declared": len(declared_checks), "reported": len(seen), "missing_or_repeated": missing,
                   "undeclared": extra})

    statuses = {c["status"] for c in checks}
    status_value = "failed" if "failed" in statuses else "warning" if statuses & {"warning", "not_testable"} else "passed"
    return {"run_id": run_id, "status": status_value, "checks": checks,
            "headline": {"area": area["name"], "years": facts["years"], "loss_ha": total["loss_ha"],
                         "gain_ha": total["gain_ha"], "net_ha": total["net_ha"], "compared_ha": total["compared_ha"],
                         "woody_loss_ha": total["woody_loss_ha"], "woody_gain_ha": total["woody_gain_ha"],
                         "loss_ha_range": [rows_k[-1]["loss_ha"], rows_k[0]["loss_ha"]],
                         "gain_ha_range": [rows_k[-1]["gain_ha"], rows_k[0]["gain_ha"]]}}


# ----------------------------------------------------------------------------
# Findings and delivery evidence
# ----------------------------------------------------------------------------
def fmt(value: float, digits: int = 0) -> str:
    return f"{value:,.{digits}f}"


def percent(part: float, whole: float) -> float:
    """100 * part / whole; 0 when the whole is zero (a run without any loss or gain must not stop here)."""
    return 100 * part / whole if whole else 0.0


def sensitivity_spread(rows_k: list[dict]) -> dict:
    """Change of the hectares at the loosest and the strictest k against the accepted k, in per cent."""
    canonical = next(row for row in rows_k if row["canonical"])
    return {name: [round(percent(rows_k[0][name] - canonical[name], canonical[name]), 1),
                   round(percent(rows_k[-1][name] - canonical[name], canonical[name]), 1)]
            for name in ("loss_ha", "gain_ha")}


def share_text(value: float) -> str:
    """A share for prose: a small share that is not zero is never printed as "0 %"."""
    if value == 0:
        return "0 %"
    return "under 1 %" if value < 1 else f"{value:.0f} %"


def findings_items(facts: dict) -> list[dict]:
    """The findings of the run as statements with evidence keys and limitations."""
    total, threshold, masked = facts["total"], facts["threshold"], facts["masked"]
    year_a, year_b = facts["years"]
    rows_k = sorted(facts["sensitivity_rows"], key=lambda row: row["k"])
    forest, notices = facts["cross_check"]["forest_loss"], facts["cross_check"]["forest_notices"]
    by_loss = sorted(facts["settlement_rows"], key=lambda row: -row["loss_ha"])[:5]
    by_gain = sorted(facts["settlement_rows"], key=lambda row: -row["gain_ha"])[:5]
    by_year = {row["loss_year"]: row for row in forest["by_year"]}
    return [
        {
            "id": "F1",
            "statement": (
                f"Between the summers of {year_a} and {year_b}, vegetation cover in {facts['area']['name']} was lost on "
                f"{fmt(total['loss_ha'])} ha and gained on {fmt(total['gain_ha'])} ha of the {fmt(total['compared_ha'])} ha "
                f"of land that could be compared (net {total['net_ha']:+,.0f} ha). Loss is a fall of the summer maximum "
                f"NDVI by at least {abs(threshold['loss_at_or_below']):.3f}, gain a rise by at least "
                f"{threshold['gain_at_or_above']:.3f} (median change {threshold['centre']:+.3f} -+ {threshold['k']:g} robust "
                f"standard deviations of {threshold['sigma']:.3f}), in patches of at least "
                f"{facts['parameters']['min_patch_ha']} ha. At k = {rows_k[0]['k']:g} and {rows_k[-1]['k']:g} the loss is "
                f"{fmt(rows_k[0]['loss_ha'])} and {fmt(rows_k[-1]['loss_ha'])} ha and the gain "
                f"{fmt(rows_k[0]['gain_ha'])} and {fmt(rows_k[-1]['gain_ha'])} ha."
            ),
            "evidence": ["change_patches", "threshold_sensitivity", "change_by_settlement"],
            "limitations": [
                "A two-date NDVI difference shows where the ground was less green in the second summer. A clearing that "
                "has regrown grass and shrubs by then is not counted as loss, and loss on peat fields and wetland is not "
                "felling, so the total is neither the area felled nor a bound on it (METHOD-001).",
                "The threshold is a choice; the hectares move with it as the sensitivity table shows (METHOD-002).",
            ],
        },
        {
            "id": "F2",
            "statement": (
                f"{fmt(total['woody_loss_ha'])} ha of the loss ({percent(total['woody_loss_ha'], total['loss_ha']):.0f} %) "
                f"and {fmt(total['woody_gain_ha'])} ha of the gain "
                f"({percent(total['woody_gain_ha'], total['gain_ha']):.0f} %) lie on forest and shrub land of the "
                "topographic database. The settlement units with the most loss are "
                + ", ".join(f"{row['settlement']} ({fmt(row['loss_ha'], 1)} ha)" for row in by_loss)
                + "; with the most gain "
                + ", ".join(f"{row['settlement']} ({fmt(row['gain_ha'], 1)} ha)" for row in by_gain)
                + f". Of the gain on forest and shrub land, {fmt(forest['gain_on_hansen_2022_2025_ha'])} ha lies where the "
                f"Global Forest Change product dates a loss to 2022-2025 and {fmt(forest['gain_on_hansen_2001_2021_ha'])} ha "
                "where it dates one to 2001-2021: clearings that were bare in the first summer and green again in the "
                "second."
            ),
            "evidence": ["change_by_settlement", "change_by_land_cover", "settlements"],
            "limitations": ["Gain on a clearing is ground vegetation and young trees, not the return of forest."],
        },
        {
            "id": "F3",
            "statement": (
                f"Arable land ({masked['arable_pct_of_municipality']:.1f} % of the municipality, "
                f"{masked['arable_pct_of_land']:.1f} % of its land), water ({masked['water_pct_of_municipality']:.1f} %) and a "
                f"10 m guard band beside them ({masked['guard_pct_of_municipality']:.1f} %) are left out, so crop rotation "
                f"is not counted as change. Of the remaining {fmt(total['analysed_ha'])} ha, "
                f"{masked['no_data_pct_of_analysed']:.2f} % had fewer than "
                f"{facts['parameters']['min_clear_observations']} clear observations in one of the summers and is no data."
            ),
            "evidence": ["change_by_land_cover", "scenes"],
            "limitations": ["Mown or grazed grassland outside mapped arable land stays in the analysis (METHOD-003)."],
        },
        {
            "id": "F4",
            "statement": (
                f"Cross-check with the Global Forest Change loss-year layer on the same forest and shrub cells: it "
                f"reports {fmt(forest['hansen_loss_ha_matched_years'])} ha of loss for {forest['matched_years'][0]}-"
                f"{forest['matched_years'][-1]}, against {fmt(forest['mapped_woody_loss_ha'])} ha mapped here "
                f"({100 * forest['area_difference']:+.0f} %; accepted -+{100 * forest['area_difference_accepted']:.0f} %). "
                f"The two totals are not the same land: of the product's {fmt(forest['hansen_loss_ha_matched_years'])} ha, "
                f"{fmt(forest['hansen_matched_mapped_as_loss_ha'])} ha "
                f"({100 * forest['hansen_matched_mapped_share']:.0f} %) is mapped as loss here. "
                f"{100 * forest['location_share']:.0f} % of the mapped loss lies on loss pixels of 2022-2025 "
                f"(required {100 * forest['location_share_required']:.0f} %). By loss year the share mapped here is "
                + ", ".join(f"{year}: {share_text(by_year[year]['mapped_share_pct'])}" for year in (2022, 2023, 2024, 2025))
                + f". {100 * notices['share_in_regeneration_clearing_or_sanitary']:.0f} % of the mapped loss lies inside a "
                f"forest notice for regeneration felling, clearing or sanitary felling decided from 2021-06-01 to "
                f"{notices['decided_until']} (expected at least {100 * notices['share_required']:.0f} %)."
            ),
            "evidence": ["forest_loss_cross_check", "change_patches"],
            "limitations": [
                "The forest loss product has pixels of about 28 m by 15 m here, dates loss by calendar year, and counts "
                "tree cover, not greenness (CROSSCHECK-001).",
                "A forest notice is a permission to fell, not a record of felling. No independent source was found for "
                "gain.",
            ],
        },
    ]


def write_findings_artifact(project: dict, facts: dict, report: dict, root: Path) -> Path:
    year_a, year_b = facts["years"]
    scope = (f"{facts['area']['name']}, {facts['area']['county']} ({fmt(facts['area']['polygon_area_ha'])} ha including "
             f"its part of Lake Võrtsjärv), summers of {year_a} and {year_b}, 10 m cells in EPSG:3301")
    path = oms_findings.write_findings(root, project, report=report, scope=scope, findings=findings_items(facts))
    log.info("findings written")
    return path


def write_delivery_evidence(project: dict, root: Path) -> None:
    oms_delivery.write_evidence(root, project)


# ----------------------------------------------------------------------------
# README: the result numbers are written from the run, not typed by hand
# ----------------------------------------------------------------------------
def readme_blocks(facts: dict) -> dict[str, str]:
    """Markdown for the marked blocks of README.md, from the facts of this run."""
    total, threshold, masked = facts["total"], facts["threshold"], facts["masked"]
    year_a, year_b = facts["years"]
    rows_k = sorted(facts["sensitivity_rows"], key=lambda row: row["k"])
    canonical = next(row for row in rows_k if row["canonical"])
    forest, notices = facts["cross_check"]["forest_loss"], facts["cross_check"]["forest_notices"]
    land = {row["class_code"]: row for row in facts["landcover_rows"]}
    by_year = {row["loss_year"]: row for row in forest["by_year"]}
    matched = f"{forest['matched_years'][0]}–{forest['matched_years'][-1]}"

    def pct(part: float, whole: float, digits: int = 0) -> str:
        return f"{percent(part, whole):.{digits}f} %"

    def signed(value: float) -> str:
        return f"{value:+,.0f}".replace("-", "−")

    answer = (
        f"**Answer.** On the {fmt(total['compared_ha'])} ha of land that could be compared, vegetation cover was "
        f"**lost on {fmt(total['loss_ha'])} ha** and **gained on {fmt(total['gain_ha'])} ha**.\n"
        f"These figures depend on the threshold: one half-step stricter or looser gives {fmt(rows_k[-1]['loss_ha'])} to "
        f"{fmt(rows_k[0]['loss_ha'])} ha of loss and {fmt(rows_k[-1]['gain_ha'])} to {fmt(rows_k[0]['gain_ha'])} ha of gain.\n"
        f"\"Lost\" means that the land was still clearly less green in summer {year_b} than in summer {year_a}. "
        f"It is not the area of forest felled: clearings of {year_a} to {year_b - 1} that were green again by {year_b} are "
        f"not counted, and {fmt(land[6]['loss_ha'])} ha of the loss is on peat fields and {fmt(land[5]['loss_ha'])} ha on "
        "wetland (see [Cross-check](#cross-check)).")

    other = {key: land[0][key] + land[8][key] for key in ("compared_ha", "loss_ha", "gain_ha")}
    cover_rows = [("Forest", land[2]), ("Shrub", land[3]), ("Wetland", land[5]),
                  ("Open land (grassland and other open areas)", land[4]), ("Peat field", land[6]), ("Yard", land[7]),
                  ("Other and unmapped land", other)]
    result = "\n".join([
        "| | Hectares | Share of compared land |", "| --- | ---: | ---: |",
        f"| Municipality (with its part of Lake Võrtsjärv) | {fmt(total['area_ha'])} | |",
        f"| Arable land, masked | {fmt(total['arable_masked_ha'])} | |",
        f"| Water, masked | {fmt(total['water_masked_ha'])} | |",
        f"| 10 m guard band beside arable land and water, masked | {fmt(total['guard_masked_ha'])} | |",
        f"| Analysed land | {fmt(total['analysed_ha'])} | |",
        f"| No data: fewer than {facts['parameters']['min_clear_observations']} clear observations in a summer | "
        f"{fmt(total['no_data_ha'])} | |",
        f"| **Compared land** | **{fmt(total['compared_ha'])}** | 100 % |",
        f"| **Vegetation cover lost** | **{fmt(total['loss_ha'])}** | {pct(total['loss_ha'], total['compared_ha'], 1)} |",
        f"| **Vegetation cover gained** | **{fmt(total['gain_ha'])}** | {pct(total['gain_ha'], total['compared_ha'], 1)} |",
        f"| Net | {signed(total['net_ha'])} | |", "",
        "Where the change is, by land cover of the Estonian Topographic Database:", "",
        "| Land cover | Compared ha | Loss ha | Gain ha |", "| --- | ---: | ---: | ---: |",
        *[f"| {label} | {fmt(row['compared_ha'])} | {fmt(row['loss_ha'])} | {fmt(row['gain_ha'])} |"
          for label, row in cover_rows], "",
        f"{fmt(total['woody_loss_ha'])} ha of the loss ({pct(total['woody_loss_ha'], total['loss_ha'])}) is on forest and "
        f"shrub land, {fmt(land[6]['loss_ha'])} ha ({pct(land[6]['loss_ha'], total['loss_ha'])}) on peat extraction fields "
        f"and {fmt(land[5]['loss_ha'])} ha ({pct(land[5]['loss_ha'], total['loss_ha'])}) on wetland.",
        f"Of the {fmt(forest['mapped_woody_gain_ha'])} ha gained on forest and shrub land, "
        f"{fmt(forest['gain_on_hansen_2022_2025_ha'])} ha lies where the Global Forest Change product dates a loss to "
        f"2022–2025 and {fmt(forest['gain_on_hansen_2001_2021_ha'])} ha where it dates one to 2001–2021: clearings that "
        f"were bare in summer {year_a} and green again, with ground vegetation and young trees, in {year_b}.", "",
        "### Threshold sensitivity", "",
        "| k | Loss when NDVI falls by | Gain when NDVI rises by | Loss ha | Gain ha |", "| ---: | ---: | ---: | ---: | ---: |",
        *[(f"| **{row['k']:.1f}** (accepted) | **{abs(row['loss_threshold_ndvi']):.3f}** | "
           f"**{row['gain_threshold_ndvi']:.3f}** | **{fmt(row['loss_ha'])}** | **{fmt(row['gain_ha'])}** |")
          if row["canonical"] else
          (f"| {row['k']:.1f} | {abs(row['loss_threshold_ndvi']):.3f} | {row['gain_threshold_ndvi']:.3f} | "
           f"{fmt(row['loss_ha'])} | {fmt(row['gain_ha'])} |") for row in rows_k], "",
        f"The loss changes by {signed(percent(rows_k[-1]['loss_ha'] - canonical['loss_ha'], canonical['loss_ha']))} % and "
        f"{signed(percent(rows_k[0]['loss_ha'] - canonical['loss_ha'], canonical['loss_ha']))} % around the accepted value, "
        f"the gain by {signed(percent(rows_k[-1]['gain_ha'] - canonical['gain_ha'], canonical['gain_ha']))} % and "
        f"{signed(percent(rows_k[0]['gain_ha'] - canonical['gain_ha'], canonical['gain_ha']))} %. "
        "The gain figure is the more fragile of the two.",
    ])

    def verdict(ok: bool) -> str:
        return "met" if ok else "**not met**"

    crosscheck = "\n".join([
        f"Two independent sources check the mapped loss on forest and shrub land ({fmt(forest['mapped_woody_loss_ha'])} ha). "
        "The accepted differences were fixed before the comparison was run. No independent source was found for gain.", "",
        "| Check | Accepted | Found | Result |", "| --- | --- | --- | --- |",
        f"| Share of the mapped loss that lies on loss pixels of 2022–2025 of the Global Forest Change product (v1.13) | "
        f"at least {100 * forest['location_share_required']:.0f} % | {100 * forest['location_share']:.0f} % | "
        f"{verdict(forest['location_ok'])} |",
        f"| Total mapped loss against the total loss the product reports for {matched} on the same cells "
        f"({fmt(forest['hansen_loss_ha_matched_years'])} ha) | within ±{100 * forest['area_difference_accepted']:.0f} % | "
        f"{signed(100 * forest['area_difference'])} % | {verdict(forest['area_ok'])} |",
        f"| Share of the mapped loss inside a forest notice for regeneration felling, clearing or sanitary felling, decided "
        f"2021-06-01 to {notices['decided_until']} | at least {100 * notices['share_required']:.0f} % | "
        f"{100 * notices['share_in_regeneration_clearing_or_sanitary']:.0f} % | {verdict(notices['share_ok'])} |", "",
        f"The second row compares two totals: {fmt(forest['mapped_woody_loss_ha'])} ha is "
        f"{100 * forest['mapped_to_hansen_matched_ratio']:.0f} % of {fmt(forest['hansen_loss_ha_matched_years'])} ha. "
        f"It is not an overlap. The overlap is smaller: of the product's {fmt(forest['hansen_loss_ha_matched_years'])} ha "
        f"of loss for {matched}, {fmt(forest['hansen_matched_mapped_as_loss_ha'])} ha "
        f"({100 * forest['hansen_matched_mapped_share']:.1f} %) is mapped as loss here. By the product's loss year that "
        "share is " + ", ".join(f"{share_text(by_year[year]['mapped_share_pct'])} for {year}" for year in (2025, 2024, 2023))
        + f" and {share_text(by_year[2022]['mapped_share_pct'])} for 2022.",
    ])

    years = {row["year"]: row for row in facts["year_rows"]}
    def both_years(field: str, noun: str) -> str:
        return " and ".join(f"{fmt(years[year][field])} {noun} in {year}" for year in (year_a, year_b))

    clearobs = (
        "An observation counts as clear only when its NDVI is defined: a clear-class observation whose red + near infrared "
        f"reflectance is below {facts['parameters']['min_band_sum']} is left out, because a ratio of two near-zero values "
        "is noise. In this run the rule leaves out "
        + both_years("low_reflectance_excluded_observations_municipality", "observations")
        + " in the whole municipality, of which "
        + both_years("low_reflectance_excluded_observations_on_masked_water", "observations")
        + " are on masked water. On analysed land it leaves out "
        + both_years("low_reflectance_excluded_observations", "observations")
        + ", and " + both_years("cells_no_data_only_by_low_reflectance_rule", "cells")
        + " are no data only because of it. The rule is kept because without it a few water cells of the NDVI "
        "difference overview would hold noise instead of no data.")
    return {"answer": answer, "result": result, "crosscheck": crosscheck, "clearobs": clearobs}


def update_readme(facts: dict, root: Path) -> None:
    """Rewrite the marked blocks of README.md. Text outside the markers is left alone."""
    path = root / "README.md"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    for name, body in readme_blocks(facts).items():
        start, end = f"<!-- generated:{name}:start -->", f"<!-- generated:{name}:end -->"
        if start in text and end in text:
            text = text[:text.index(start) + len(start)] + "\n" + body + "\n" + text[text.index(end):]
    path.write_text(text, encoding="utf-8")


# ----------------------------------------------------------------------------
# Dashboard
# ----------------------------------------------------------------------------
def _data_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _provenance_html(project: dict, tables: dict) -> str:
    esc = html_escape.escape
    providers = sorted({str(source.get("provider", "")).strip() for source in project["sources"].values()})
    links = []
    for table in tables.values():
        files = " ".join(f'<a href="{esc(d["href"], quote=True)}" download>{esc(d["format"].upper())}</a>'
                         for d in table["downloads"])
        links.append(f"<span>{esc(table['title'])}: {files}</span>")
    return ('<section data-openmapstack-provenance aria-label="Data provenance and table downloads" class="oms-provenance">'
            f'<div><b>Sources:</b> {" · ".join(esc(p) for p in providers)}</div>'
            f'<div class="dl"><b>Downloads:</b> {" · ".join(links)}</div></section>')


def render_dashboard(project: dict, facts: dict, report: dict, root: Path, started: datetime.datetime,
                     completed: datetime.datetime) -> None:
    derived = root / "data" / "derived"
    presentation = project["presentation"]
    table_rows = {"change_by_settlement": facts["settlement_rows"], "change_by_land_cover": facts["landcover_rows"],
                  "threshold_sensitivity": facts["sensitivity_rows"], "scenes": facts["scene_rows"],
                  "forest_loss_cross_check": facts["cross_check"]["forest_loss"]["by_year"],
                  "minimum_patch_sensitivity": facts["patch_size_rows"]}
    tables = {}
    for entry in presentation["tables"]:
        output = project["outputs"][entry["output"]]
        tables[entry["output"]] = {
            "title": entry["title"], "columns": output["table"]["columns"], "rows": table_rows[entry["output"]],
            "default_sort": entry.get("default_sort"),
            "downloads": [{"format": fmt_, "href": str(Path(output["path"]).with_suffix("." + fmt_))}
                          for fmt_ in entry["downloads"]]}
    sources = [{"key": key, "provider": source["provider"], "dataset": source["dataset"],
                "url": source.get("portal_page") or source["source_url"],
                "retrieved_at": source["access"]["retrieved_at"], "version": source["version"]["identifier"],
                "license": source["license"]["name"], "license_url": source["license"].get("url"),
                "attribution": source.get("attribution"), "file": source["pin"]["path"],
                "sha256": source["pin"]["sha256"], "rationale": source.get("rationale")}
               for key, source in project["sources"].items()]
    payload = {
        "project": project["project"] | {"status": "validated" if report["status"] == "passed" else report["status"]},
        "run": {"id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(),
                "status": report["status"]},
        "interpretation": project["interpretation"], "warnings": project.get("warnings") or [],
        "findings": oms_findings.read_findings(root, project), "facts": facts, "validation": report,
        "sources": sources, "tables": tables,
        "steps": [{"id": step["id"], "operation": step["operation"]} for step in project["processing"]["steps"]],
        "outputs": [{"key": key, "path": output["path"], "format": output["format"],
                     "kind": output.get("kind", "geodata")} for key, output in project["outputs"].items()],
        "controls": presentation["controls"], "layer_groups": presentation["map"]["layer_groups"],
        "basemap": presentation["map"]["basemap"], "colours": COLOURS,
        "difference_palette": DIFFERENCE_PALETTE, "status_palette": STATUS_PALETTE,
        "data": {
            "patches": json.loads((derived / "change-patches.geojson").read_text(encoding="utf-8")),
            "settlements": json.loads((derived / "settlements.geojson").read_text(encoding="utf-8")),
            "status_png": _data_uri(derived / "change-status-web.png"),
            "difference_png": _data_uri(derived / "ndvi-difference-web.png"),
        },
    }
    target = next(t for t in oms_delivery.targets(project) if t.get("kind") == "dashboard")
    view_meta = ('<script id="openmapstack-view" type="application/json">'
                 f"{oms_delivery.metadata_json(root, project, target)}</script>")
    credit_html = oms_credits.html_credits(oms_credits.credit_payload(project, completed_at=completed.isoformat()))
    template = (root / "dashboard.template.html").read_text(encoding="utf-8")
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = (template.replace("__TITLE__", html_escape.escape(project["project"]["title"]))
            .replace("<!--__OMS_VIEW_META__-->", view_meta)
            .replace("<!--__OMS_CREDITS__-->", credit_html)
            .replace("<!--__OMS_PROVENANCE__-->", _provenance_html(project, tables))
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
    return [{"path": relative, "sha256": sha256_file(root / relative)}
            for relative in sorted({path.relative_to(root).as_posix() for path in paths})]


def finalize_run(project: dict, report: dict, root: Path, started: datetime.datetime,
                 completed: datetime.datetime, environment: dict) -> None:
    """Write the report and the run record, then point project.yaml at them."""
    inputs = {path for folder in ("data/source", "data/overrides") if (root / folder).is_dir()
              for path in (root / folder).rglob("*") if path.is_file()}
    implementation = project["runtime"]["implementation"]
    inputs |= {root / implementation["pipeline"], *[root / dep for dep in implementation.get("dependencies") or []]}
    outputs = []
    for output in project["outputs"].values():
        outputs.append(root / output["path"])
        outputs += [(root / output["path"]).with_suffix("." + fmt_) for fmt_ in output.get("downloads") or []
                    if (root / output["path"]).suffix != "." + fmt_]
    report["inputs_hash"] = _file_set_hash(root, sorted(inputs))
    report["outputs_hash"] = _file_set_hash(root, outputs)
    (root / "validation").mkdir(exist_ok=True)
    (root / "runs").mkdir(exist_ok=True)
    (root / "validation" / "latest-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    run_file = root / "runs" / f"{report['run_id']}.json"
    run_file.write_text(json.dumps({
        "run_id": report["run_id"], "started_at": started.isoformat(), "completed_at": completed.isoformat(),
        "status": report["status"], "inputs_hash": report["inputs_hash"], "outputs_hash": report["outputs_hash"],
        "validation_report": "validation/latest-report.json", "environment": environment,
        "headline": report["headline"], "inputs": _inventory(root, sorted(inputs)),
        "outputs": _inventory(root, outputs),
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
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
