"""Regression test: one square kilometre in Kristiine, checked by hand during scoping.

The fixture is the data of that trial (see fixtures/README.md). The expected
numbers were produced by an earlier, separate implementation of the same rule.
"""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import shapely

import classes
import matching

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CELL = shapely.box(540000, 6586000, 541000, 6587000)


@pytest.fixture(scope="module")
def data():
    ref = gpd.read_parquet(FIXTURES / "trial-cell-etak.parquet")
    assert ref.crs.to_epsg() == 3301
    osm = gpd.read_parquet(FIXTURES / "trial-cell-osm.parquet").to_crs(3301)
    overture = gpd.read_parquet(FIXTURES / "trial-cell-overture.parquet").to_crs(3301)
    out = {"ref": ref, "osm": osm, "overture": overture}
    out["ref_geom"] = matching.clean(ref.geometry.values)
    out["osm_geom"] = matching.clean(osm.geometry.values)
    out["overture_geom"] = matching.clean(overture.geometry.values)
    out["ref_in"] = shapely.within(shapely.centroid(out["ref_geom"]), CELL)
    out["osm_in"] = shapely.within(shapely.centroid(out["osm_geom"]), CELL)
    out["overture_in"] = shapely.within(shapely.centroid(out["overture_geom"]), CELL)
    scope = classes.reference_scope(shapely.area(out["ref_geom"]), ref["tyyp_tekst"].values)
    out["core"] = out["ref_in"] & (scope == classes.CORE)
    return out


def test_reference_counts(data):
    assert int(data["ref_in"].sum()) == 906
    assert int(data["core"].sum()) == 841
    assert int((data["ref_in"] & (shapely.area(data["ref_geom"]) < 20)).sum()) == 57


def test_osm_matches_817_of_841(data):
    result = matching.match(data["ref_geom"], data["osm_geom"])
    matched = result.ref_class == matching.MATCHED
    assert int(matched[data["core"]].sum()) == 817
    area = result.ref_area
    assert (area * matched)[data["core"]].sum() / area[data["core"]].sum() == pytest.approx(0.9906, abs=5e-5)
    small = data["ref_in"] & (area < 20)
    assert int(matched[small].sum()) == 43


def test_overture_matches_824_of_841(data):
    result = matching.match(data["ref_geom"], data["overture_geom"])
    matched = result.ref_class == matching.MATCHED
    assert int(matched[data["core"]].sum()) == 824
    assert int(matched[data["ref_in"] & (result.ref_area < 20)].sum()) == 55
    assert int(data["overture_in"].sum()) == 964


def test_osm_groups(data):
    result = matching.match(data["ref_geom"], data["osm_geom"])
    groups = set(result.ref_group[data["ref_in"] & (result.ref_group >= 0)].tolist())
    kinds = [result.group_kind[g] for g in groups]
    assert {k: kinds.count(k) for k in matching.GROUP_KINDS} == {"1:1": 683, "1:n": 5, "n:1": 85, "n:m": 1}


def test_osm_candidates_without_a_match(data):
    result = matching.match(data["ref_geom"], data["osm_geom"])
    not_matched = data["osm_in"] & (result.cand_class != matching.MATCHED)
    assert int(data["osm_in"].sum()) == 866
    assert int(not_matched.sum()) == 94
    assert int((not_matched & (result.cand_area >= 20)).sum()) == 51
    scope = classes.candidate_scope(result.cand_area, data["osm"]["building"].values)
    assert int((not_matched & (scope == classes.COMPARABLE)).sum()) == 42


@pytest.mark.parametrize("cover, expected", [(0.30, 826), (0.50, 817), (0.70, 787)])
def test_cover_threshold_sensitivity(data, cover, expected):
    result = matching.match(data["ref_geom"], data["osm_geom"], cover_share=cover)
    assert int((result.ref_class == matching.MATCHED)[data["core"]].sum()) == expected


@pytest.mark.parametrize("link, expected", [(0.10, 817), (0.30, 817), (0.50, 817), (0.70, 810)])
def test_link_threshold_sensitivity(data, link, expected):
    result = matching.match(data["ref_geom"], data["osm_geom"], link_share=link)
    assert int((result.ref_class == matching.MATCHED)[data["core"]].sum()) == expected


def test_offset_and_iou_of_one_to_one_groups(data):
    result = matching.match(data["ref_geom"], data["osm_geom"])
    metrics = matching.one_to_one_metrics(data["ref_geom"], data["osm_geom"], result)
    inside = data["ref_in"][metrics["ref"]]
    assert np.median(metrics["distance"][inside]) == pytest.approx(0.31, abs=0.005)
    assert np.quantile(metrics["distance"][inside], 0.9) == pytest.approx(0.98, abs=0.005)
    assert np.median(metrics["iou"][inside]) == pytest.approx(0.888, abs=0.0005)


def test_no_invalid_shapes_and_one_near_duplicate_in_osm(data):
    assert bool(data["osm"].geometry.is_valid.all())
    found = matching.self_overlaps(data["osm_geom"])
    assert found["overlap_pairs"] == 2 and found["duplicate_pairs"] == 1
    assert matching.self_overlaps(data["ref_geom"])["overlap_pairs"] == 0
