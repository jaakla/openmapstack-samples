# =============================================================================
# Tallinn building footprints: OpenStreetMap and Overture against the official
# map  --  canonical pipeline
# -----------------------------------------------------------------------------
# Reads ONLY the immutable inputs under data/source/ (the snapshots pulled by
# acquire.py, see data/source/acquisition.json, and the verdicts of the photo
# review) and writes every declared output, the dashboard, findings.md, the validation
# report and the run record.
#
#   python pipeline.py            (or: openmapstack run project.yaml)
#
# All metric work (areas, overlaps, offsets, cells) is in EPSG:3301 (L-EST97).
# EPSG:4326 is used only for the files the web map reads.
#
# The matching rule lives in matching.py, the scope and class rules in
# classes.py; both are tested in tests/. This file loads, compares, counts and
# writes. report.py holds the validation checks, the findings and the page.
# =============================================================================

from __future__ import annotations

import datetime
import json
import logging
import platform
import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
import scipy
import shapely
import yaml
from scipy.spatial import cKDTree

import classes
import matching
import report

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
OUT = ROOT / "data" / "derived"

ANALYSIS_CRS = "EPSG:3301"
STORAGE_CRS = "EPSG:4326"

# ---- analysis parameters (mirrored in project.yaml; drift is a failed check) --
LINK_SHARE = 0.30            # overlap, as a share of the smaller footprint, that links two footprints
MIN_OVERLAP_M2 = 2.0         # and the least overlap in square metres
COVER_SHARE = 0.50           # covered share from which a footprint counts as matched
COVER_SHARES = [0.30, 0.50, 0.70]            # published sensitivity
LINK_SHARES = [0.10, 0.30, 0.50, 0.70]
CELL_M = 500.0               # grid cell for the map
MIN_CELL_BUILDINGS = 20      # cells with fewer core reference buildings are greyed out
VERTEX_TOLERANCE_M = 0.30    # a vertex "on" an official vertex
IDENTICAL_VERTEX_SHARE = 0.90  # a shape counts as copied from the official map from this share of vertices
CHANCE_SHIFT_M = 3.0         # the vertices are moved this far east to measure how often they coincide by chance
SAME_SHAPE_M2 = 0.1          # two copies of one footprint count as the same shape below this difference in area
DUPLICATE_SHARE = 0.90
SELF_OVERLAP_M2 = 2.0
HEIGHT_EQUAL_M = 0.5         # OSM height and official height are "the same" within this
# Way ids created by the September 2008 bulk import of building outlines around Tallinn.
IMPORT_2008_WAY_IDS = (26_700_000, 26_930_000)
WORST_CELLS = 20
# Photo review (cross-check 1)
PHOTO_SEED = 30
PHOTO_PER_CLASS = 100
PHOTO_CUTOFF = "2025-05-10"  # first flight day of the 2025 orthophoto over Tallinn
PHOTO_UNCLEAR_WORDS = ("tree", "shadow", "shade", "forest", "pine", "crown", "shrub")   # reasons named in the notes
PHOTO_PASS = {"matched": 0.95, "missing_or_outdated": 0.80, "surplus_or_shape_differs": 0.80}
# Census (cross-check 2)
CENSUS_TOLERANCE_PCT = 5.0
EHR_EXISTING = "Olemas"
DWELLING_USE_PREFIXES = ("111", "112")     # one-dwelling, and two-or-more-dwelling buildings

DATASETS = ["osm", "overture"]
DATASET_LABEL = {"osm": "OpenStreetMap", "overture": "Overture"}
# The structures the official map records in other layers, by (layer, type) as published.
OTHER_STRUCTURE_KIND = {
    ("Muu rajatis", "Katusealune"): "canopy", ("Muu rajatis", "Kasvuhoone"): "greenhouse",
    ("Muu rajatis", "Muu"): "other structure", ("Maa-alune hoone", "Garaaž"): "underground garage",
    ("Maa-alune hoone", "Kelder"): "underground cellar", ("Maa-alune hoone", "Muu"): "underground building, other"}
OTHER_STRUCTURE_KINDS = list(OTHER_STRUCTURE_KIND.values())
OFFICIAL_TAG_PATTERN = re.compile(r"maa-?\s?amet|maa- ja ruumiamet|\bADS\b|\bETAK\b", re.IGNORECASE)

log = logging.getLogger("pipeline")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")


def pct(part, whole, digits: int = 2):
    return round(100.0 * float(part) / float(whole), digits) if whole else None


# ------------------------------ STEP 1 ---------------------------------------
# City districts.
#  Source: Maa- ja Ruumiamet, register of administrative and settlement units,
#  the eight "linnaosa" units of Tallinn.
#  Rationale: they define "Tallinn" and the areas the answer is reported by.
def load_districts() -> tuple[gpd.GeoDataFrame, shapely.Geometry]:
    frame = gpd.read_parquet(SOURCE / "tallinn-districts.parquet")
    assert frame.crs is not None and frame.crs.to_epsg() == 3301, frame.crs
    # The register gives the names in the genitive ("Kesklinna linnaosa"); the short everyday form is used here.
    frame["district"] = (frame["asustusyksus"].str.replace(" linnaosa", "", regex=False)
                         .replace({"Kesklinna": "Kesklinn", "Põhja-Tallinna": "Põhja-Tallinn"}))
    frame["geometry"] = shapely.make_valid(frame.geometry.values)
    frame = frame.sort_values("district").reset_index(drop=True)[["ehak_kood", "district", "geometry"]]
    city = shapely.union_all(frame.geometry.values)
    return frame, city


def locate(geometries: np.ndarray, districts: gpd.GeoDataFrame) -> pd.DataFrame:
    """District and 500 m cell of every footprint, by its centroid. District is None outside the city."""
    centroids = shapely.centroid(geometries)
    points = gpd.GeoDataFrame({"row": np.arange(len(geometries))}, geometry=centroids, crs=ANALYSIS_CRS)
    joined = gpd.sjoin(points, districts[["district", "geometry"]], predicate="within", how="left")
    joined = joined[~joined["row"].duplicated()].sort_values("row")
    xy = shapely.get_coordinates(centroids)
    ex = (np.floor(xy[:, 0] / CELL_M) * CELL_M).astype(int)
    ny = (np.floor(xy[:, 1] / CELL_M) * CELL_M).astype(int)
    return pd.DataFrame({"district": joined["district"].where(joined["district"].notna(), None).values,
                         "cell_id": [f"E{x}N{y}" for x, y in zip(ex, ny)], "cx": xy[:, 0], "cy": xy[:, 1]})


# ------------------------------ STEP 2 ---------------------------------------
# Reference: the official map (ETAK) buildings, with Building Register status
# and main use joined by etak_id from the national combined file.
#  Rationale: ETAK shows what the national mapping agency's surveyors saw. The
#  register adds whether a building is planned, under construction or existing.
def load_reference(districts: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    etak = gpd.read_parquet(SOURCE / "etak-buildings-tallinn.parquet")
    assert etak.crs.to_epsg() == 3301 and etak["etak_id"].is_unique
    ehr = pd.read_parquet(SOURCE / "ehr-attributes-tallinn.parquet").rename(columns={
        "seisund": "ehr_status", "kaos_kood_peamine": "use_code", "kaos_nimetus_peamine": "use_name",
        "ehr_gid": "ehr_gid_national"})
    ref = etak.merge(ehr[["etak_id", "ehr_gid_national", "ehr_status", "use_code", "use_name"]],
                     on="etak_id", how="left", validate="one_to_one")
    ref["in_national_file"] = ref["etak_id"].isin(ehr["etak_id"])
    ref = ref.sort_values("etak_id").reset_index(drop=True)
    geometry = matching.clean(ref.geometry.values)
    ref["source_valid"] = shapely.is_valid(ref.geometry.values)
    ref = ref.set_geometry(gpd.GeoSeries(geometry, crs=ANALYSIS_CRS))
    ref["area_m2"] = shapely.area(geometry)
    ref = pd.concat([ref, locate(geometry, districts)], axis=1)
    ref["in_city"] = ref["district"].notna()
    ref["scope"] = classes.reference_scope(ref["area_m2"].values, ref["tyyp_tekst"].values, ref["ehr_status"].values)
    ref["geometry_year"] = ref["geom_muutmisaeg"].dt.year
    return gpd.GeoDataFrame(ref, geometry="geometry", crs=ANALYSIS_CRS)


def load_other_structures() -> gpd.GeoDataFrame:
    """What the official map records in its other two structure layers: canopies, greenhouses, other
    structures and underground buildings. Not buildings, but not nothing."""
    frame = gpd.read_parquet(SOURCE / "etak-other-structures-tallinn.parquet")
    assert frame.crs.to_epsg() == 3301
    frame = frame.sort_values("etak_id").reset_index(drop=True)
    frame["geometry"] = matching.clean(frame.geometry.values)
    # An unknown (layer, type) pair stays None and fails the semantics check; it is never guessed.
    frame["kind"] = [OTHER_STRUCTURE_KIND.get(pair) for pair in zip(frame["kood_tekst"], frame["tyyp_tekst"])]
    return frame[~frame.geometry.is_empty].reset_index(drop=True)


# ------------------------------ STEP 3 ---------------------------------------
# Candidates.
def _finish_candidates(frame: gpd.GeoDataFrame, districts: gpd.GeoDataFrame, kind, underground) -> gpd.GeoDataFrame:
    metric = frame.geometry.to_crs(ANALYSIS_CRS)
    frame["source_valid"] = shapely.is_valid(frame.geometry.values)
    geometry = matching.clean(metric.values)
    frame = frame.set_geometry(gpd.GeoSeries(geometry, crs=ANALYSIS_CRS))
    usable = ~shapely.is_empty(geometry) & (shapely.area(geometry) > 0)
    frame["kind"], frame["underground"] = kind, underground
    frame = frame[usable].reset_index(drop=True)
    geometry = frame.geometry.values
    frame["area_m2"] = shapely.area(geometry)
    frame = pd.concat([frame, locate(geometry, districts)], axis=1)
    frame["in_city"] = frame["district"].notna()
    frame["scope"] = classes.candidate_scope(frame["area_m2"].values, frame["kind"].values, frame["underground"].values)
    return gpd.GeoDataFrame(frame, geometry="geometry", crs=ANALYSIS_CRS)


def _number(text) -> float:
    if text is None:
        return np.nan
    found = re.match(r"\s*(-?\d+(?:[.,]\d+)?)", str(text))
    return float(found.group(1).replace(",", ".")) if found else np.nan


def load_osm(districts: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """OpenStreetMap ways and multipolygon relations with a building tag, at the pinned date."""
    osm = gpd.read_parquet(SOURCE / "osm-buildings-tallinn.parquet")
    assert osm.crs.to_epsg() == 4326
    osm = osm.sort_values(["osm_type", "osm_id"]).reset_index(drop=True)
    tags = [json.loads(t) for t in osm["tags"]]
    osm["feature_id"] = osm["osm_type"].str[0] + osm["osm_id"].astype(str)
    osm["height_m"] = [_number(t.get("height")) for t in tags]
    osm["levels"] = [_number(t.get("building:levels")) for t in tags]
    osm["has_height"] = [("height" in t) for t in tags]
    osm["has_levels"] = [("building:levels" in t) for t in tags]
    osm["specific_use"] = osm["building"].ne("yes")
    etak_tag = [t.get("maaamet:ETAK") for t in tags]
    osm["etak_tag"] = pd.array([int(v) if v is not None and str(v).isdigit() else pd.NA for v in etak_tag], dtype="Int64")
    osm["has_etak_tag"] = [v is not None for v in etak_tag]
    osm["has_official_tag"] = [
        ("maaamet:ETAK" in t) or ("maaamet:orig_tunnus" in t)
        or any(k.startswith("source") and OFFICIAL_TAG_PATTERN.search(str(v)) for k, v in t.items()) for t in tags]
    lo, hi = IMPORT_2008_WAY_IDS
    osm["import_2008_id"] = (osm["osm_type"] == "way") & osm["osm_id"].between(lo, hi)
    osm["edit_year"] = osm["timestamp"].dt.year
    underground = np.array([t.get("location") == "underground" or str(t.get("layer", "")).startswith("-") for t in tags])
    keep = ["feature_id", "osm_type", "osm_id", "version", "timestamp", "edit_year", "building", "height_m", "levels",
            "has_height", "has_levels", "specific_use", "etak_tag", "has_etak_tag",
            "has_official_tag", "import_2008_id", "geometry"]
    # A bus or picnic shelter is a canopy for the official map, whatever its building=* value.
    kind = np.where([t.get("amenity") == "shelter" for t in tags], "shelter", osm["building"].values)
    return _finish_candidates(osm[keep].copy(), districts, kind, underground)


def load_overture(districts: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Overture buildings of one release; the first entry of `sources` says where a footprint came from."""
    overture = gpd.read_parquet(SOURCE / "overture-buildings-tallinn.parquet")
    assert overture.crs.to_epsg() == 4326
    overture = overture.sort_values("id").reset_index(drop=True).rename(columns={"id": "feature_id", "height": "height_m"})
    overture["has_height"] = overture["height_m"].notna()
    overture["has_levels"] = overture["num_floors"].notna()
    overture["specific_use"] = overture["class"].notna()
    overture["from_osm"] = overture["source_dataset"].eq("OpenStreetMap")
    record = overture["source_record_id"].fillna("")
    overture["osm_feature_id"] = np.where(overture["from_osm"], record.str.split("@").str[0], None)
    overture["osm_version"] = pd.to_numeric(np.where(overture["from_osm"], record.str.split("@").str[1], None),
                                            errors="coerce")
    keep = ["feature_id", "source_dataset", "from_osm", "osm_feature_id", "osm_version", "source_update_time",
            "height_m", "num_floors", "class", "subtype", "has_height", "has_levels", "specific_use", "geometry"]
    underground = overture["is_underground"].fillna(False).astype(bool).values
    return _finish_candidates(overture[keep].copy(), districts, overture["class"].values, underground)


# ------------------------------ STEP 4 ---------------------------------------
# Compare a candidate dataset with the reference.
def compare(ref: gpd.GeoDataFrame, cand: gpd.GeoDataFrame, other: gpd.GeoDataFrame, vertex_tree: cKDTree) -> dict:
    ref_geom, cand_geom = ref.geometry.values, cand.geometry.values
    pairs = matching.overlap_pairs(ref_geom, cand_geom)
    result = matching.match(ref_geom, cand_geom, LINK_SHARE, MIN_OVERLAP_M2, COVER_SHARE, pairs=pairs)
    out = {"pairs": pairs, "match": result}

    # Reference side: one row per reference building.
    out["ref_result"] = classes.reference_result(result.ref_class)
    out["ref_cover"] = result.ref_cover
    out["ref_group_kind"] = result.kind_of(result.ref_group)
    # The class at every published cover threshold needs only the covered share.
    out["ref_matched_at"] = {c: (result.ref_links > 0) & (result.ref_cover >= c) for c in COVER_SHARES}

    # Candidate side.
    cand_result = classes.candidate_result(result.cand_class)
    out["cand_result"] = cand_result
    out["cand_cover"] = result.cand_cover
    out["cand_group_kind"] = result.kind_of(result.cand_group)
    # A candidate without an official building may still lie on something the official map records
    # in another layer (canopy, greenhouse, other structure, underground building).
    oi, oj, oarea = matching.link_pairs(cand_geom, other.geometry.values, LINK_SHARE, MIN_OVERLAP_M2)
    on_other = np.zeros(len(cand), dtype=bool)
    on_other[oi] = True
    # Where several structures are linked, the one with the largest overlap names the kind.
    order = np.lexsort((oj, -oarea, oi))
    first = np.r_[True, oi[order][1:] != oi[order][:-1]] if len(oi) else np.zeros(0, dtype=bool)
    other_kind = np.full(len(cand), None, dtype=object)
    other_kind[oi[order][first]] = other["kind"].values[oj[order][first]]
    out["cand_on_other_structure"] = on_other & (cand_result != classes.C_MATCHED)
    out["cand_other_structure_kind"] = np.where(out["cand_on_other_structure"], other_kind, None)

    # How much of each candidate shape lies on official vertices.
    out["cand_vertex_share"] = matching.vertex_coincidence(cand_geom, vertex_tree, VERTEX_TOLERANCE_M)
    out["cand_identical"] = out["cand_vertex_share"] >= IDENTICAL_VERTEX_SHARE

    # One to one groups: offset and overlap, and whether the candidate shape is the official one.
    metrics = matching.one_to_one_metrics(ref_geom, cand_geom, result)
    out["one_to_one"] = pd.DataFrame({
        "ref": metrics["ref"], "cand": metrics["cand"], "dx": metrics["dx"], "dy": metrics["dy"],
        "offset_m": metrics["distance"], "iou": metrics["iou"], "identical": out["cand_identical"][metrics["cand"]]})

    # Sensitivity of the headline to the two thresholds.
    core = (ref["scope"].values == classes.CORE) & ref["in_city"].values
    area = ref["area_m2"].values
    rows = []
    for link in LINK_SHARES:
        variant = result if link == LINK_SHARE else matching.match(
            ref_geom, cand_geom, link, MIN_OVERLAP_M2, COVER_SHARE, pairs=pairs)
        for cover in (COVER_SHARES if link == LINK_SHARE else [COVER_SHARE]):
            linked = variant.ref_links > 0
            matched = linked & (variant.ref_cover >= cover)
            rows.append({"link_share_pct": int(round(link * 100)), "cover_share_pct": int(round(cover * 100)),
                         "accepted_rule": link == LINK_SHARE and cover == COVER_SHARE,
                         "core_reference": int(core.sum()), "matched": int((matched & core).sum()),
                         "outdated_shape": int((linked & ~matched & core).sum()), "missing": int((~linked & core).sum()),
                         "matched_pct": pct((matched & core).sum(), core.sum()),
                         "matched_area_pct": pct(area[matched & core].sum(), area[core].sum())})
    out["sensitivity"] = pd.DataFrame(rows)
    return out


# ------------------------------ STEP 5 ---------------------------------------
# Counting. Every table is plain numbers; the page formats them.
def reference_counts(ref: gpd.GeoDataFrame, result: np.ndarray, mask: np.ndarray) -> dict:
    area = ref["area_m2"].values
    out = {"core_reference": int(mask.sum()), "core_area_m2": round(float(area[mask].sum()))}
    for name in (classes.R_MATCHED, classes.R_OUTDATED, classes.R_MISSING):
        hit = mask & (result == name)
        out[name] = int(hit.sum())
        out[f"{name}_area_m2"] = round(float(area[hit].sum()))
    out["matched_pct"] = pct(out["matched"], out["core_reference"])
    out["matched_area_pct"] = pct(out["matched_area_m2"], out["core_area_m2"])
    return out


def candidate_counts(cand: gpd.GeoDataFrame, comparison: dict, mask: np.ndarray) -> dict:
    result, area = comparison["cand_result"], cand["area_m2"].values
    comparable = mask & (cand["scope"].values == classes.COMPARABLE)
    surplus = comparable & (result == classes.C_SURPLUS)
    differs = comparable & (result == classes.C_DIFFERS)
    kinds = pd.Series(comparison["cand_other_structure_kind"][surplus & comparison["cand_on_other_structure"]])
    return {"candidates": int(mask.sum()), "comparable_candidates": int(comparable.sum()),
            "surplus": int(surplus.sum()), "surplus_area_m2": round(float(area[surplus].sum())),
            "surplus_pct": pct(surplus.sum(), comparable.sum()),
            "surplus_on_other_official_structure": int((surplus & comparison["cand_on_other_structure"]).sum()),
            **{"surplus_on_" + kind.replace(",", "").replace(" ", "_"): int((kinds == kind).sum())
               for kind in OTHER_STRUCTURE_KINDS},
            "shape_differs": int(differs.sum()), "shape_differs_area_m2": round(float(area[differs].sum()))}


def offset_counts(ref: gpd.GeoDataFrame, comparison: dict, mask: np.ndarray) -> dict:
    """Offsets of 1:1 groups whose reference building is in `mask`, split by copied shape or not."""
    table = comparison["one_to_one"]
    table = table[mask[table["ref"].values]]
    out = {}
    for label, part in (("identical", table[table["identical"]]), ("other", table[~table["identical"]])):
        out[f"offset_{label}_n"] = int(len(part))
        out[f"offset_{label}_median_m"] = round(float(part["offset_m"].median()), 2) if len(part) else None
        out[f"offset_{label}_p90_m"] = round(float(part["offset_m"].quantile(0.9)), 2) if len(part) else None
        out[f"iou_{label}_median"] = round(float(part["iou"].median()), 3) if len(part) else None
    return out


def attribute_counts(cand: gpd.GeoDataFrame, mask: np.ndarray) -> dict:
    part = cand[mask]
    n = len(part)
    return {"height_pct": pct(part["has_height"].sum(), n, 1), "levels_pct": pct(part["has_levels"].sum(), n, 1),
            "height_or_levels_pct": pct((part["has_height"] | part["has_levels"]).sum(), n, 1),
            "specific_use_pct": pct(part["specific_use"].sum(), n, 1)}


def validity_counts(frame: gpd.GeoDataFrame, mask: np.ndarray) -> dict:
    part = frame[mask]
    found = matching.self_overlaps(part.geometry.values, SELF_OVERLAP_M2, DUPLICATE_SHARE)
    return {"features": int(len(part)), "invalid_geometry": int((~part["source_valid"]).sum()),
            "overlap_pairs": found["overlap_pairs"], "duplicate_pairs": found["duplicate_pairs"],
            "features_in_overlap": int(found["in_overlap"].sum())}


def district_table(ref, frames, comparisons, districts) -> pd.DataFrame:
    rows = []
    names = list(districts["district"]) + ["Tallinn"]
    for dataset in DATASETS:
        cand, comparison = frames[dataset], comparisons[dataset]
        for name in names:
            ref_in = ref["in_city"].values if name == "Tallinn" else (ref["district"].values == name)
            cand_in = cand["in_city"].values if name == "Tallinn" else (cand["district"].values == name)
            core = ref_in & (ref["scope"].values == classes.CORE)
            row = {"dataset": dataset, "district": name}
            row.update(reference_counts(ref, comparison["ref_result"], core))
            row.update(candidate_counts(cand, comparison, cand_in))
            row.update(offset_counts(ref, comparison, core))
            row.update(attribute_counts(cand, cand_in))
            validity = validity_counts(cand, cand_in)
            row.update({"invalid_geometry": validity["invalid_geometry"], "duplicate_pairs": validity["duplicate_pairs"],
                        "overlap_pairs": validity["overlap_pairs"]})
            rows.append(row)
    return pd.DataFrame(rows)


def cell_frame(ref, frames, comparisons, districts, city) -> gpd.GeoDataFrame:
    """One 500 m cell per row: core reference buildings and how each dataset covers them.

    A cell exists when it holds a core reference building or a comparable footprint of either dataset,
    so that the surplus footprints of all cells add up to the city total. A cell without core reference
    buildings has no share.
    """
    core = ref["in_city"].values & (ref["scope"].values == classes.CORE)
    area = ref["area_m2"].values
    base = pd.DataFrame({"cell_id": ref["cell_id"].values[core], "area": area[core], "district": ref["district"].values[core]})
    comparable = {d: frames[d]["in_city"].values & (frames[d]["scope"].values == classes.COMPARABLE) for d in DATASETS}
    extra = pd.concat([pd.DataFrame({"cell_id": frames[d]["cell_id"].values[comparable[d]],
                                     "district": frames[d]["district"].values[comparable[d]]}) for d in DATASETS])
    extra = extra[~extra["cell_id"].isin(set(base["cell_id"]))]

    def majority(values):
        counts = values.value_counts()
        return sorted(counts.index[counts == counts.max()])[0]

    with_core = base.groupby("cell_id").agg(core_reference=("area", "size"), core_area_m2=("area", "sum"),
                                            district=("district", majority)).reset_index()
    without_core = extra.groupby("cell_id").agg(district=("district", majority)).reset_index()
    without_core["core_reference"], without_core["core_area_m2"] = 0, 0.0
    cells = pd.concat([with_core, without_core], ignore_index=True)
    enough = cells["core_reference"] >= MIN_CELL_BUILDINGS       # a cell with fewer gets no share
    for dataset in DATASETS:
        cand, comparison = frames[dataset], comparisons[dataset]
        for cover in COVER_SHARES:
            key = int(round(cover * 100))
            hit = comparison["ref_matched_at"][cover][core]
            counted = base.assign(hit=hit, hit_area=np.where(hit, base["area"], 0.0)).groupby("cell_id")[["hit", "hit_area"]].sum()
            cells[f"{dataset}_matched_{key}"] = cells["cell_id"].map(counted["hit"]).fillna(0).astype(int)
            matched_area = cells["cell_id"].map(counted["hit_area"]).fillna(0.0)
            cells[f"{dataset}_pct_{key}"] = (100 * cells[f"{dataset}_matched_{key}"] / cells["core_reference"].where(enough)).round(1)
            cells[f"{dataset}_area_pct_{key}"] = (100 * matched_area / cells["core_area_m2"].where(enough)).round(1)
        result = comparison["ref_result"][core]
        for name in (classes.R_OUTDATED, classes.R_MISSING):
            per_cell = base.assign(hit=result == name).groupby("cell_id")["hit"].sum()
            cells[f"{dataset}_{name}"] = cells["cell_id"].map(per_cell).fillna(0).astype(int)
        surplus = comparable[dataset] & (comparison["cand_result"] == classes.C_SURPLUS)
        per_cell = pd.Series(cand["cell_id"].values[surplus]).value_counts()
        cells[f"{dataset}_surplus"] = cells["cell_id"].map(per_cell).fillna(0).astype(int)
    cells["core_area_m2"] = cells["core_area_m2"].round().astype(int)
    cells["enough_buildings"] = enough
    ex = cells["cell_id"].str.extract(r"E(\d+)N(\d+)").astype(int)
    cells["geometry"] = shapely.box(ex[0].values, ex[1].values, ex[0].values + CELL_M, ex[1].values + CELL_M)
    cells = gpd.GeoDataFrame(cells, geometry="geometry", crs=ANALYSIS_CRS).sort_values("cell_id").reset_index(drop=True)
    return cells


def worst_cells(cells: gpd.GeoDataFrame) -> pd.DataFrame:
    """Cells with at least 20 core reference buildings where OpenStreetMap matches the smallest share."""
    key = int(round(COVER_SHARE * 100))
    table = cells[cells["enough_buildings"]].copy()
    table["not_matched"] = table["core_reference"] - table[f"osm_matched_{key}"]
    table = table.sort_values([f"osm_pct_{key}", "not_matched", "cell_id"], ascending=[True, False, True]).head(WORST_CELLS)
    centre = gpd.GeoSeries(table.geometry.centroid, crs=ANALYSIS_CRS).to_crs(STORAGE_CRS)
    out = pd.DataFrame({
        "rank": np.arange(1, len(table) + 1), "cell_id": table["cell_id"].values, "district": table["district"].values,
        "core_reference": table["core_reference"].values, "osm_matched": table[f"osm_matched_{key}"].values,
        "osm_outdated_shape": table["osm_outdated_shape"].values, "osm_missing": table["osm_missing"].values,
        "osm_matched_pct": table[f"osm_pct_{key}"].values, "overture_matched_pct": table[f"overture_pct_{key}"].values,
        "osm_surplus": table["osm_surplus"].values,
        "lon": centre.x.round(5).values, "lat": centre.y.round(5).values})
    out["osm_map_url"] = [f"https://www.openstreetmap.org/#map=17/{lat}/{lon}" for lon, lat in zip(out["lon"], out["lat"])]
    return out


def lag_table(ref, comparisons) -> pd.DataFrame:
    """Matched share of core reference buildings by the year their official geometry last changed."""
    core = ref["in_city"].values & (ref["scope"].values == classes.CORE)
    years = ref["geometry_year"].values
    rows = []
    for year in sorted(set(years[core].tolist())):
        mask = core & (years == year)
        row = {"geometry_year": int(year), "core_reference": int(mask.sum())}
        for dataset in DATASETS:
            result = comparisons[dataset]["ref_result"]
            row[f"{dataset}_matched"] = int((mask & (result == classes.R_MATCHED)).sum())
            row[f"{dataset}_matched_pct"] = pct(row[f"{dataset}_matched"], row["core_reference"], 1)
            row[f"{dataset}_missing"] = int((mask & (result == classes.R_MISSING)).sum())
        rows.append(row)
    return pd.DataFrame(rows)


def origin_table(osm, overture, comparisons, ref, vertex_tree) -> tuple[pd.DataFrame, dict]:
    """How much of the candidate footprints can be traced to the official map."""
    inside = osm["in_city"].values
    n = int(inside.sum())
    identical = comparisons["osm"]["cand_identical"]
    tag_known = osm["etak_tag"].isin(set(ref["etak_id"])).values
    # Chance level: the same vertices, each once, moved 3 m east, so that no real correspondence is left.
    coordinates, _ = matching.ring_vertices(osm.geometry.values[inside])
    coordinates = coordinates + np.array([CHANCE_SHIFT_M, 0.0])
    chance = float((vertex_tree.query(coordinates)[0] <= VERTEX_TOLERANCE_M).mean())
    rows = []

    def add(dataset, evidence, label, mask, total):
        rows.append({"dataset": dataset, "evidence": evidence, "label": label, "buildings": int(mask.sum()),
                     "of_buildings": int(total), "share_pct": pct(mask.sum(), total, 1)})

    flags = {
        "import_2008_id": ("Way id from the September 2008 bulk import", osm["import_2008_id"].values),
        "etak_id_tag": ("Carries an official map id (maaamet:ETAK)", osm["has_etak_tag"].values),
        "official_tag": ("Any official-data tag (id, or a source tag naming Maa-amet or ADS)", osm["has_official_tag"].values),
        "import_or_tag": ("2008 import id or any official-data tag", osm["import_2008_id"].values | osm["has_official_tag"].values),
        "etak_id_tag_current": ("Official map id that exists in the official map today", tag_known),
        "shape_identical": (f"Shape copied: at least {int(IDENTICAL_VERTEX_SHARE * 100)} % of vertices within "
                            f"{VERTEX_TOLERANCE_M} m of an official vertex", identical),
        "any_evidence": ("Any of the above", osm["import_2008_id"].values | osm["has_official_tag"].values | identical),
    }
    for key, (label, mask) in flags.items():
        add("osm", key, label, mask & inside, n)
    ov_in = overture["in_city"].values
    ov_identical = comparisons["overture"]["cand_identical"]
    for source in sorted(overture["source_dataset"].unique()):
        mask = ov_in & (overture["source_dataset"].values == source)
        add("overture", f"source:{source}", f"Footprints taken from {source}", mask, ov_in.sum())
        add("overture", f"shape_identical:{source}", f"{source}: shape copied from the official map",
            mask & ov_identical, mask.sum())
    facts = {"vertex_chance_level_pct": round(100 * chance, 2), "osm_buildings_in_city": n}
    return pd.DataFrame(rows), facts


def height_evidence(ref, cand, comparison) -> dict:
    """Among 1:1 groups, how often the candidate's height equals the official map's height."""
    table = comparison["one_to_one"]
    table = table[ref["in_city"].values[table["ref"].values]]
    official = ref["korgus_m"].values[table["ref"].values]
    height = cand["height_m"].values[table["cand"].values]
    both = ~np.isnan(official) & ~np.isnan(height)
    equal = both & (np.abs(official - height) <= HEIGHT_EQUAL_M)
    return {"one_to_one_groups": int(len(table)), "with_both_heights": int(both.sum()), "equal_heights": int(equal.sum()),
            "equal_pct": pct(equal.sum(), both.sum(), 1)}


def overture_additions(ref, osm, overture, comparisons) -> tuple[pd.DataFrame, dict]:
    """What Overture holds beyond its OpenStreetMap part, and what that changes."""
    inside = overture["in_city"].values
    result, comparison = comparisons["overture"]["cand_result"], comparisons["overture"]
    core = ref["in_city"].values & (ref["scope"].values == classes.CORE)
    gap = core & (comparisons["osm"]["ref_result"] != classes.R_MATCHED)       # not matched by pinned OpenStreetMap
    ref_geom, ov_geom, ref_area = ref.geometry.values, overture.geometry.values, ref["area_m2"].values
    i, j, overlap = matching.link_pairs(ref_geom, ov_geom, LINK_SHARE, MIN_OVERLAP_M2, pairs=comparison["pairs"])
    source_of = overture["source_dataset"].values

    def gap_fill(from_source: np.ndarray) -> tuple[int, int]:
        """Gap buildings that footprints of these origins match on their own, and those they only help
        to match: linked, below the cover threshold alone, matched by Overture as a whole."""
        keep = from_source[j]
        linked = np.zeros(len(ref), dtype=bool)
        linked[i[keep]] = True
        covered = matching.union_cover(ref_geom, ov_geom, i[keep], j[keep], overlap[keep])
        alone = linked & (covered / ref_area >= COVER_SHARE)
        jointly = linked & ~alone & (comparison["ref_result"] == classes.R_MATCHED)
        return int((gap & alone).sum()), int((gap & jointly).sum())

    rows = []
    for source in sorted(overture["source_dataset"].unique()):
        mask = inside & (source_of == source)
        comparable = mask & (overture["scope"].values == classes.COMPARABLE)
        alone, jointly = gap_fill(source_of == source) if source != "OpenStreetMap" else (0, 0)
        rows.append({
            "source": source, "buildings": int(mask.sum()), "share_pct": pct(mask.sum(), inside.sum(), 1),
            "median_area_m2": round(float(np.median(overture["area_m2"].values[mask])), 1) if mask.any() else None,
            "comparable": int(comparable.sum()),
            "matched": int((comparable & (result == classes.C_MATCHED)).sum()),
            "shape_differs": int((comparable & (result == classes.C_DIFFERS)).sum()),
            "surplus": int((comparable & (result == classes.C_SURPLUS)).sum()),
            "shape_identical_pct": pct((mask & comparison["cand_identical"]).sum(), mask.sum(), 1),
            "with_height_pct": pct((mask & overture["has_height"].values).sum(), mask.sum(), 1),
            "fills_osm_gap_alone": alone, "fills_osm_gap_jointly": jointly,
        })
    table = pd.DataFrame(rows)
    all_alone, all_jointly = gap_fill(source_of != "OpenStreetMap")
    # The OpenStreetMap part of Overture is an older copy of OpenStreetMap: how old, and how different?
    part = overture[inside & overture["from_osm"].values]
    pinned = osm.set_index("feature_id")["version"]
    known = part["osm_feature_id"].isin(pinned.index)
    same_version = known & (part["osm_feature_id"].map(pinned) == part["osm_version"])
    osm_ids_in_city = set(osm.loc[osm["in_city"].values, "feature_id"])
    # Overture gives no class to some footprints whose OpenStreetMap source names a kind that is not compared.
    osm_scope = osm.set_index("feature_id")["scope"]
    not_compared_in_osm = (part["osm_feature_id"].map(osm_scope) == classes.OTHER_KIND) & same_version
    counted_here = not_compared_in_osm & (part["scope"] == classes.COMPARABLE)
    counted_surplus = counted_here & (pd.Series(result, index=overture.index).loc[part.index] == classes.C_SURPLUS)
    additions = inside & ~overture["from_osm"].values
    facts = {
        "additions": int(additions.sum()),
        "additions_comparable_surplus": int((additions & (overture["scope"].values == classes.COMPARABLE)
                                             & (result == classes.C_SURPLUS)).sum()),
        "additions_fill_osm_gap_alone": all_alone, "additions_fill_osm_gap_jointly": all_jointly,
        "osm_gap": int(gap.sum()),
        "osm_part": int(len(part)), "osm_part_id_in_pinned_osm": int(known.sum()),
        "osm_part_same_version": int(same_version.sum()),
        "osm_excluded_kinds_counted_in_overture": int(counted_here.sum()),
        "osm_excluded_kinds_counted_in_overture_surplus": int(counted_surplus.sum()),
        "osm_part_latest_update": str(pd.to_datetime(part["source_update_time"], utc=True).max().date()),
        "pinned_osm_buildings_not_in_overture": int(len(osm_ids_in_city - set(part["osm_feature_id"]))),
    }
    return table, facts


# ------------------------------ STEP 6 ---------------------------------------
# Cross-check 1: photo review. The pipeline draws the sample; a reviewer who does
# not see the class records what the orthophoto shows; the pipeline counts.
PHOTO_CLASSES = ["matched", "missing_or_outdated", "surplus_or_shape_differs"]


def photo_sample(ref, osm, comparison) -> pd.DataFrame:
    """Draw the cases. What is left out because the photo cannot show it:

    - official buildings whose geometry last changed on or after the first flight day;
    - OpenStreetMap footprints whose only version dates from that day or later.

    An OpenStreetMap footprint with an earlier first version stays in, also when it was edited after
    the flight: the snapshot does not say what that edit changed. Such cases are flagged
    (changed_after_photo), not removed.
    """
    cutoff = pd.Timestamp(PHOTO_CUTOFF, tz="UTC")
    core = ref["in_city"].values & (ref["scope"].values == classes.CORE) & (ref["geom_muutmisaeg"] < cutoff).values
    result = comparison["ref_result"]
    comparable = (osm["in_city"].values & (osm["scope"].values == classes.COMPARABLE)
                  & ~((osm["version"].values == 1) & (osm["timestamp"] >= cutoff).values))
    frames = {
        "matched": ref[core & (result == classes.R_MATCHED)],
        "missing_or_outdated": ref[core & (result != classes.R_MATCHED)],
        "surplus_or_shape_differs": osm[comparable & (comparison["cand_result"] != classes.C_MATCHED)],
    }
    rng = np.random.default_rng(PHOTO_SEED)
    rows = []
    for name in PHOTO_CLASSES:
        frame = frames[name]
        is_ref = name != "surplus_or_shape_differs"
        ids = frame["etak_id"].astype(str).values if is_ref else frame["feature_id"].values
        order = np.argsort(ids, kind="stable")
        picked = np.sort(rng.choice(len(frame), size=min(PHOTO_PER_CLASS, len(frame)), replace=False))
        chosen = frame.iloc[order].iloc[picked]
        lonlat = gpd.GeoSeries(gpd.points_from_xy(chosen["cx"], chosen["cy"]), crs=ANALYSIS_CRS).to_crs(STORAGE_CRS)
        detail = (comparison["ref_result"][chosen.index.values] if is_ref
                  else comparison["cand_result"][chosen.index.values])
        changed = chosen["geom_muutmisaeg"] if is_ref else chosen["timestamp"]
        for k, (_, row) in enumerate(chosen.iterrows()):
            rows.append({
                "case_id": f"{'etak' if is_ref else 'osm'}:{row['etak_id'] if is_ref else row['feature_id']}",
                "sample_class": name, "pipeline_result": detail[k], "outline_from": "official map" if is_ref else "OpenStreetMap",
                "frame_size": int(len(frame)), "area_m2": round(float(row["area_m2"]), 1),
                "district": row["district"], "x_3301": round(float(row["cx"]), 1), "y_3301": round(float(row["cy"]), 1),
                "lon": round(float(lonlat.iloc[k].x), 6), "lat": round(float(lonlat.iloc[k].y), 6),
                "last_change": changed.iloc[k].strftime("%Y-%m-%d"),
                "osm_version": None if is_ref else int(row["version"]),
                "changed_after_photo": bool(changed.iloc[k] >= cutoff)})
    cases = pd.DataFrame(rows)
    cases["osm_version"] = cases["osm_version"].astype("Int64")
    half = np.maximum(20.0, np.sqrt(cases["area_m2"]) * 1.6).round()
    cases["photo_url"] = [report.photo_url(x, y, h) for x, y, h in zip(cases["x_3301"], cases["y_3301"], half)]
    cases["osm_map_url"] = [f"https://www.openstreetmap.org/#map=19/{lat}/{lon}" for lon, lat in zip(cases["lon"], cases["lat"])]
    return cases


def _verdict_counts(part: pd.DataFrame) -> dict:
    n = int(len(part))
    row = {"cases": n}
    for verdict in report.VERDICTS + ["not_reviewed"]:
        row[verdict] = int((part["verdict"] == verdict).sum())
    confirmed = int(part["official_map_confirmed"].sum())
    decided = n - row["unclear"] - row["not_reviewed"]
    low, high = report.wilson(confirmed, n)
    row.update({"official_map_confirmed": confirmed, "confirmed_pct": pct(confirmed, n, 1), "decided": decided,
                "confirmed_of_decided_pct": pct(confirmed, decided, 1),
                "ci95_low_pct": round(100 * low, 1), "ci95_high_pct": round(100 * high, 1)})
    return row


def photo_check(cases: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Join the recorded verdicts to the sample and count how often the photo agrees with the official map:
    by sample class (the unit the thresholds apply to) and by the pipeline's result (the population a
    statement about, say, surplus footprints must be made for)."""
    path = SOURCE / "photo-check-verdicts.csv"
    verdicts = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else pd.DataFrame(
        columns=["case_id", "verdict", "note"])
    merged = cases.merge(verdicts[["case_id", "verdict", "note"]], on="case_id", how="left")
    merged["verdict"] = merged["verdict"].fillna("not_reviewed")
    merged["note"] = merged["note"].fillna("")
    # Whether the photo agrees with the official map depends on what the pipeline said about the case
    # (report.CONFIRMS); "unclear" and unreviewed cases never count as agreement.
    merged["official_map_confirmed"] = [verdict in report.CONFIRMS[result] for verdict, result in
                                        zip(merged["verdict"], merged["pipeline_result"])]
    unclear = merged[merged["verdict"] == "unclear"]
    named = unclear["note"].str.lower().apply(lambda text: any(word in text for word in PHOTO_UNCLEAR_WORDS))
    osm_cases = merged[merged["sample_class"] == "surplus_or_shape_differs"]
    facts = {"reviewed": int((merged["verdict"] != "not_reviewed").sum()), "cases": int(len(merged)),
             "verdict_file_present": path.exists(),
             "stale_verdicts": int((~verdicts["case_id"].isin(cases["case_id"])).sum()),
             "unclear": int(len(unclear)), "unclear_notes_naming_trees_or_shadow": int(named.sum()),
             "osm_cases_edited_after_photo": int(osm_cases["changed_after_photo"].sum())}
    # The sheets the reader judged drew the outline at its exact coordinates on a photo whose box was
    # rounded to whole metres (photo_check.py as it then was). How far apart that put them:
    half = np.maximum(20.0, np.sqrt(merged["area_m2"]) * 1.6).round()
    boxes = np.array([report.photo_box(x, y, h) for x, y, h in zip(merged["x_3301"], merged["y_3301"], half)])
    shift = np.hypot((merged["x_3301"] - half) - boxes[:, 0], (merged["y_3301"] + half) - boxes[:, 3])
    shape_case = merged["pipeline_result"].isin([classes.R_OUTDATED, classes.C_DIFFERS])
    facts.update({"sheet_outline_shift_max_m": round(float(shift.max()), 2),
                  "sheet_outline_shift_over_0_3_m": int((shift > 0.3).sum()),
                  "sheet_outline_shift_over_0_3_m_shape_cases": int(((shift > 0.3) & shape_case).sum()),
                  "shape_cases": int(shape_case.sum())})
    rows = []
    for name in PHOTO_CLASSES:
        part = merged[merged["sample_class"] == name]
        row = {"sample_class": name, "frame_size": int(part["frame_size"].iloc[0]) if len(part) else 0}
        row.update(_verdict_counts(part))
        row.update({"required_pct": round(100 * PHOTO_PASS[name], 1),
                    "passed": bool(len(part) > 0 and row["official_map_confirmed"] / len(part) >= PHOTO_PASS[name])})
        rows.append(row)
    by_result = []
    for result in (classes.R_MATCHED, classes.R_MISSING, classes.R_OUTDATED, classes.C_SURPLUS, classes.C_DIFFERS):
        for name in PHOTO_CLASSES:
            part = merged[(merged["sample_class"] == name) & (merged["pipeline_result"] == result)]
            if len(part):
                by_result.append({"pipeline_result": result, "sample_class": name, **_verdict_counts(part)})
    return merged, pd.DataFrame(rows), pd.DataFrame(by_result), facts


# Cross-check 2: dwellings. Census 2021 buildings with dwellings against the
# reference buildings that the Building Register lists as existing dwellings.
def census_check(ref: gpd.GeoDataFrame) -> pd.DataFrame:
    payload = json.loads((SOURCE / "census-2021-rl21202-tallinn.json").read_text(encoding="utf-8"))
    dims = payload["id"]
    labels = {d: list(payload["dimension"][d]["category"]["label"].values()) for d in dims}
    values = np.array(payload["value"], dtype=float).reshape([len(labels[d]) for d in dims])
    place_axis, type_axis = dims.index("Asukoht"), dims.index("Hoone tüüp")
    assert all(len(labels[d]) == 1 for d in dims if d not in ("Asukoht", "Hoone tüüp"))
    table = np.moveaxis(values, [place_axis, type_axis], [0, 1]).reshape(len(labels["Asukoht"]), len(labels["Hoone tüüp"]))
    types = labels["Hoone tüüp"]
    residential = [k for k, t in enumerate(types) if t.startswith("Residential building")]
    assert len(residential) == 3, types
    dwelling = (ref["in_city"].values & (ref["ehr_status"].values == EHR_EXISTING)
                & ref["use_code"].fillna("").astype(str).str.startswith(DWELLING_USE_PREFIXES).values)
    rows = []
    for k, place in enumerate(labels["Asukoht"]):
        name = place.strip(". ").replace(" city district", "")
        mask = dwelling if name == "Tallinn" else dwelling & (ref["district"].values == name)
        census = int(table[k, residential].sum())
        ours = int(mask.sum())
        # The tolerance is tested on the exact difference; the table shows it rounded.
        exact = 100.0 * (ours - census) / census
        rows.append({"area": name, "census_2021_residential_buildings": census,
                     "census_2021_all_buildings_with_dwellings": int(table[k, types.index("All types of building")]),
                     "reference_existing_dwelling_buildings": ours, "difference_pct": round(exact, 1),
                     "tolerance_pct": CENSUS_TOLERANCE_PCT, "within_tolerance": bool(abs(exact) <= CENSUS_TOLERANCE_PCT)})
    return pd.DataFrame(rows)


# ------------------------------ STEP 7 ---------------------------------------
# Export. GeoParquet in EPSG:3301 for analysis, GeoJSON in EPSG:4326 for the map.
def to_geojson(frame: gpd.GeoDataFrame, path: Path, decimals: int = 6) -> None:
    out = frame.to_crs(STORAGE_CRS)
    out["geometry"] = shapely.make_valid(shapely.set_precision(out.geometry.values, 10 ** -decimals))
    out = out[~out.geometry.is_empty]
    payload = json.loads(out.to_json(drop_id=True))
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def write_table(table: pd.DataFrame, path: Path) -> None:
    table.to_csv(path, index=False, lineterminator="\n")


def disagreement_frame(ref, frames, comparisons) -> gpd.GeoDataFrame:
    """The footprints where the datasets disagree with the official map, for the map layer."""
    parts = []
    core = ref["in_city"].values & (ref["scope"].values == classes.CORE)
    osm_result, ov_result = comparisons["osm"]["ref_result"], comparisons["overture"]["ref_result"]
    mask = core & ((osm_result != classes.R_MATCHED) | (ov_result != classes.R_MATCHED))
    part = ref[mask]
    parts.append(gpd.GeoDataFrame({
        "layer": "official", "feature_id": "etak:" + part["etak_id"].astype(str).values,
        "osm": osm_result[mask], "overture": ov_result[mask], "kind": part["tyyp_tekst"].values,
        "area_m2": part["area_m2"].round().astype(int).values, "year": part["geometry_year"].values,
        "status": part["ehr_status"].where(part["ehr_status"].notna(), None).values,
        "district": part["district"].values}, geometry=part.geometry.values, crs=ANALYSIS_CRS))
    def unmatched(dataset):
        cand, comparison = frames[dataset], comparisons[dataset]
        return (cand["in_city"].values & (cand["scope"].values == classes.COMPARABLE)
                & (comparison["cand_result"] != classes.C_MATCHED))

    # Overture repeats most OpenStreetMap footprints. One that is unmatched in both, with the same result
    # and the same shape, is written once, from OpenStreetMap, and flagged as also being in Overture.
    # Where Overture holds an older version with another shape, its own geometry is written.
    osm, overture = frames["osm"], frames["overture"]
    osm_mask, ov_mask = unmatched("osm"), unmatched("overture")
    osm_result = pd.Series(comparisons["osm"]["cand_result"][osm_mask], index=osm["feature_id"].values[osm_mask])
    osm_shape = pd.Series(osm.geometry.values[osm_mask], index=osm["feature_id"].values[osm_mask])
    ov_ids = overture["osm_feature_id"].values
    ov_result = comparisons["overture"]["cand_result"]
    same_result = np.flatnonzero(ov_mask & overture["from_osm"].values
                                 & (pd.Series(ov_ids).map(osm_result).values == ov_result))
    difference = shapely.area(shapely.symmetric_difference(overture.geometry.values[same_result],
                                                           osm_shape.loc[ov_ids[same_result]].values))
    repeated = np.zeros(len(overture), dtype=bool)
    repeated[same_result[difference <= SAME_SHAPE_M2]] = True
    also_overture = osm["feature_id"].isin(set(ov_ids[repeated])).values
    for dataset, mask in (("osm", osm_mask), ("overture", ov_mask & ~repeated)):
        cand, comparison = frames[dataset], comparisons[dataset]
        part = cand[mask]
        frame = gpd.GeoDataFrame({
            "layer": dataset, "feature_id": (("osm:" if dataset == "osm" else "overture:") + part["feature_id"]).values,
            dataset: comparison["cand_result"][mask],
            "also_in_overture": also_overture[mask] if dataset == "osm" else None,
            "kind": (part["kind"].where(part["kind"].notna(), None).values if dataset == "osm"
                     else part["source_dataset"].values),
            "area_m2": part["area_m2"].round().astype(int).values,
            "year": part["edit_year"].values if dataset == "osm" else None,
            "status": comparison["cand_other_structure_kind"][mask], "district": part["district"].values},
            geometry=part.geometry.values, crs=ANALYSIS_CRS)
        parts.append(frame)
    out = pd.concat(parts, ignore_index=True)
    return gpd.GeoDataFrame(out, geometry="geometry", crs=ANALYSIS_CRS)


def main() -> None:
    for folder in (OUT, ROOT / "runs", ROOT / "validation", ROOT / "delivery"):
        folder.mkdir(parents=True, exist_ok=True)
    started = datetime.datetime.now(datetime.timezone.utc)
    run_id = started.strftime("run-%Y%m%d-%H%M%S")
    project = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))

    log.info("step 1-3: districts, reference, candidates")
    districts, city = load_districts()
    ref = load_reference(districts)
    other = load_other_structures()
    frames = {"osm": load_osm(districts), "overture": load_overture(districts)}
    vertex_tree = cKDTree(shapely.get_coordinates(ref.geometry.values))

    log.info("step 4: matching (%d reference, %d OpenStreetMap, %d Overture footprints)",
             len(ref), len(frames["osm"]), len(frames["overture"]))
    comparisons = {name: compare(ref, frames[name], other, vertex_tree) for name in DATASETS}

    log.info("step 5: counts")
    by_district = district_table(ref, frames, comparisons, districts)
    cells = cell_frame(ref, frames, comparisons, districts, city)
    worst = worst_cells(cells)
    lag = lag_table(ref, comparisons)
    origin, origin_facts = origin_table(frames["osm"], frames["overture"], comparisons, ref, vertex_tree)
    additions, addition_facts = overture_additions(ref, frames["osm"], frames["overture"], comparisons)
    sensitivity = pd.concat([comparisons[d]["sensitivity"].assign(dataset=d) for d in DATASETS], ignore_index=True)
    sensitivity = sensitivity[["dataset"] + [c for c in sensitivity.columns if c != "dataset"]]
    heights = {d: height_evidence(ref, frames[d], comparisons[d]) for d in DATASETS}
    validity = pd.DataFrame(
        [{"dataset": "official_map", **validity_counts(ref, ref["in_city"].values)}]
        + [{"dataset": d, **validity_counts(frames[d], frames[d]["in_city"].values)} for d in DATASETS])

    log.info("step 6: cross-checks")
    cases = photo_sample(ref, frames["osm"], comparisons["osm"])
    reviewed, photo_summary, photo_by_result, photo_facts = photo_check(cases)
    census = census_check(ref)

    log.info("step 7: export")
    scope_counts = {s: int(((ref["scope"].values == s) & ref["in_city"].values).sum())
                    for s in (classes.CORE, classes.UNDER_MIN_AREA, classes.NOT_BUILT, classes.NOT_STANDING)}
    facts = report.build_facts(run_id, ref, frames, comparisons, by_district, sensitivity, origin_facts, addition_facts,
                               heights, scope_counts, photo_facts, sys.modules[__name__])
    summary = report.city_summary(ref, frames, comparisons, by_district, facts, sys.modules[__name__])

    ref_out = ref[["etak_id", "tyyp_tekst", "ehr_gid", "ehr_status", "use_code", "korgus_m", "geom_muutmisaeg",
                   "area_m2", "district", "cell_id", "in_city", "scope"]].copy()
    cand_out = {}
    for dataset in DATASETS:
        comparison = comparisons[dataset]
        ref_out[f"{dataset}_result"] = comparison["ref_result"]
        ref_out[f"{dataset}_cover"] = comparison["ref_cover"]      # unrounded: the threshold must work on the download
        ref_out[f"{dataset}_group"] = comparison["ref_group_kind"]
        cand = frames[dataset]
        columns = (["feature_id", "version", "timestamp", "building", "height_m", "levels", "etak_tag", "has_official_tag",
                    "import_2008_id"] if dataset == "osm" else
                   ["feature_id", "source_dataset", "osm_feature_id", "height_m", "num_floors", "class"])
        frame = cand[columns + ["area_m2", "district", "cell_id", "in_city", "scope"]].copy()
        frame["result"] = comparison["cand_result"]
        frame["cover"] = comparison["cand_cover"]
        frame["group"] = comparison["cand_group_kind"]
        frame["vertex_share"] = comparison["cand_vertex_share"].round(3)
        frame["on_other_official_structure"] = comparison["cand_on_other_structure"]
        frame["area_m2"] = frame["area_m2"].round(2)
        cand_out[dataset] = frame
    ref_out["area_m2"] = ref_out["area_m2"].round(2)
    # The per-building results are tables keyed by the source id. The geometry stays in the pinned
    # sources, and every footprint that is not matched is written with its geometry to disagreements.geojson.
    ref_out.to_parquet(OUT / "reference-buildings.parquet", index=False, compression="zstd")
    cand_out["osm"].to_parquet(OUT / "osm-buildings.parquet", index=False, compression="zstd")
    additions_mask = ~frames["overture"]["from_osm"].values & frames["overture"]["in_city"].values
    extra = gpd.GeoDataFrame(cand_out["overture"][additions_mask].drop(columns="osm_feature_id"),
                             geometry=frames["overture"].geometry.values[additions_mask], crs=ANALYSIS_CRS)
    extra.to_parquet(OUT / "overture-additions.parquet", index=False, compression="zstd")

    disagreements = disagreement_frame(ref, frames, comparisons)
    to_geojson(disagreements, OUT / "disagreements.geojson")
    to_geojson(cells, OUT / "cells.geojson")
    districts_out = districts.merge(by_district[by_district["dataset"] == "osm"].drop(columns="dataset"), on="district")
    to_geojson(districts_out[["district", "core_reference", "matched_pct", "matched_area_pct", "surplus", "geometry"]],
               OUT / "districts.geojson")
    tables = {"city-summary": summary, "district-summary": by_district, "worst-cells": worst, "sensitivity": sensitivity,
              "lag-by-year": lag, "origin": origin, "overture-additions": additions, "validity": validity,
              "photo-check-cases": reviewed, "photo-check-summary": photo_summary,
              "photo-check-by-result": photo_by_result, "census-check": census}
    for name, table in tables.items():
        write_table(table, OUT / f"{name}.csv")

    frames_out = {"ref": ref, "frames": frames, "comparisons": comparisons, "districts": districts, "cells": cells,
                  "disagreements": disagreements, "tables": tables, "ref_out": ref_out, "cand_out": cand_out,
                  "extra": extra, "districts_out": districts_out, "other": other}
    completed = datetime.datetime.now(datetime.timezone.utc)

    log.info("step 8: validation, findings, dashboard, run record")
    validation = report.validate(project, facts, frames_out, ROOT, run_id, sys.modules[__name__])
    report.write_findings_artifact(project, facts, frames_out, validation, ROOT)
    report.render_dashboard(project, facts, frames_out, validation, ROOT, started, completed)
    report.write_delivery_evidence(project, ROOT)
    report.finalize_run(project, validation, ROOT, started, completed, {
        "python": platform.python_version(), "geopandas": gpd.__version__, "shapely": shapely.__version__,
        "geos": shapely.geos_version_string, "pyproj": pyproj.__version__, "proj": pyproj.proj_version_str,
        "scipy": scipy.__version__, "numpy": np.__version__, "pandas": pd.__version__,
        "openmapstack": report.openmapstack_version()})
    head = facts["headline"]
    log.info("done %s: OSM matches %s of %s core official buildings (%.2f %%), Overture %.2f %%; status %s", run_id,
             head["osm"]["matched"], head["osm"]["core_reference"], head["osm"]["matched_pct"],
             head["overture"]["matched_pct"], validation["status"])


if __name__ == "__main__":
    sys.exit(main())
