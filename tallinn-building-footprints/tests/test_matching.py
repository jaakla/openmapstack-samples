"""The matching rule, the grouping and the class rules on hand-made footprints."""

import numpy as np
import pytest
from shapely.geometry import box

import classes
import matching
from matching import MATCHED, PARTIAL, UNLINKED


def square(x, y, side=10.0):
    return box(x, y, x + side, y + side)


# ---------------------------------------------------------------- link rule
def test_link_needs_share_of_the_smaller_footprint():
    ref = [square(0, 0)]                      # 100 m2
    # 10 x 2.9 m of the candidate lies on the reference: 29 m2 = 29 % of the smaller one
    below = [box(0, 7.1, 10, 17.1)]
    # 10 x 3.0 m: exactly 30 %
    at = [box(0, 7.0, 10, 17.0)]
    assert len(matching.link_pairs(ref, below)[0]) == 0
    assert len(matching.link_pairs(ref, at)[0]) == 1


def test_link_uses_the_smaller_footprint_so_an_annex_links():
    house = [square(0, 0, 20.0)]              # 400 m2
    annex = [box(18, 0, 22, 4)]               # 16 m2, half of it (8 m2) on the house
    i, j, overlap = matching.link_pairs(house, annex)
    assert list(i) == [0] and list(j) == [0]
    assert overlap[0] == pytest.approx(8.0)


def test_link_needs_two_square_metres():
    ref = [square(0, 0)]
    tiny = [box(9, 0, 10.9, 1)]               # 1.9 m2 candidate, 1.0 m2 of it (53 %) on the reference
    assert len(matching.link_pairs(ref, tiny)[0]) == 0
    small = [box(8, 0, 10.5, 1)]              # 2.5 m2 candidate, 2.0 m2 (80 %) on the reference
    assert len(matching.link_pairs(ref, small)[0]) == 1


def test_sliver_along_a_shared_wall_is_not_a_link():
    left = [square(0, 0)]
    right = [box(9.8, 0, 19.8, 10)]           # 0.2 m x 10 m = 2 m2 overlap, 2 % of either
    assert len(matching.link_pairs(left, right)[0]) == 0


def test_empty_inputs():
    result = matching.match([], [square(0, 0)])
    assert len(result.ref_class) == 0 and list(result.cand_class) == [UNLINKED]
    result = matching.match([square(0, 0)], [])
    assert list(result.ref_class) == [UNLINKED] and len(result.cand_class) == 0


# ---------------------------------------------------------------- grouping
def test_one_to_one():
    result = matching.match([square(0, 0)], [square(1, 0)])
    assert list(result.ref_class) == [MATCHED] and list(result.cand_class) == [MATCHED]
    assert result.group_kind == {int(result.ref_group[0]): "1:1"}
    assert result.ref_group[0] == result.cand_group[0]


def test_one_reference_drawn_as_several_candidates():
    terrace = [box(0, 0, 30, 10)]
    houses = [box(0, 0, 10, 10), box(10, 0, 20, 10), box(20, 0, 30, 10)]
    result = matching.match(terrace, houses)
    assert list(result.ref_class) == [MATCHED]
    assert list(result.cand_class) == [MATCHED] * 3
    assert set(result.group_kind.values()) == {"1:n"}
    assert result.ref_cover[0] == pytest.approx(1.0)


def test_several_references_drawn_as_one_candidate():
    houses = [box(0, 0, 10, 10), box(10, 0, 20, 10), box(20, 0, 30, 10)]
    terrace = [box(0, 0, 30, 10)]
    result = matching.match(houses, terrace)
    assert list(result.ref_class) == [MATCHED] * 3
    assert list(result.cand_class) == [MATCHED]
    assert set(result.group_kind.values()) == {"n:1"}
    assert len(set(result.ref_group)) == 1


def test_several_to_several():
    # two reference halves, two candidate halves cut the other way: every pair overlaps by a quarter
    ref = [box(0, 0, 10, 20), box(10, 0, 20, 20)]
    cand = [box(0, 0, 20, 10), box(0, 10, 20, 20)]
    result = matching.match(ref, cand)
    assert set(result.group_kind.values()) == {"n:m"}
    assert list(result.ref_class) == [MATCHED, MATCHED]
    assert list(result.kind_of(result.ref_group)) == ["n:m", "n:m"]


def test_separate_groups_get_separate_labels_and_unlinked_get_none():
    ref = [square(0, 0), square(100, 0), square(200, 0)]
    cand = [square(0, 0), square(100, 1), square(300, 0)]
    result = matching.match(ref, cand)
    assert result.ref_group[0] != result.ref_group[1]
    assert result.ref_group[2] == -1 and result.cand_group[2] == -1
    assert list(result.kind_of(result.ref_group)) == ["1:1", "1:1", ""]
    assert sorted(result.group_kind.values()) == ["1:1", "1:1"]


# ---------------------------------------------------------------- matched / partial / unlinked
def test_cover_threshold_separates_matched_from_partial():
    big = [box(0, 0, 10, 30)]                 # 300 m2 reference
    small = [box(0, 0, 10, 14)]               # covers 140 m2 = 46.7 % of it, 100 % of itself
    result = matching.match(big, small)
    assert list(result.ref_class) == [PARTIAL]
    assert list(result.cand_class) == [MATCHED]
    half = [box(0, 0, 10, 15)]                # exactly 50 %
    assert list(matching.match(big, half).ref_class) == [MATCHED]


def test_cover_threshold_is_a_parameter():
    big, small = [box(0, 0, 10, 30)], [box(0, 0, 10, 14)]
    assert list(matching.match(big, small, cover_share=0.30).ref_class) == [MATCHED]
    assert list(matching.match(big, small, cover_share=0.70).ref_class) == [PARTIAL]


def test_unlinked_both_ways():
    result = matching.match([square(0, 0)], [square(50, 50)])
    assert list(result.ref_class) == [UNLINKED] and list(result.cand_class) == [UNLINKED]
    assert result.group_kind == {}


def test_cover_adds_up_over_several_partners():
    ref = [box(0, 0, 30, 10)]
    cand = [box(0, 0, 9, 10), box(21, 0, 30, 10)]     # 90 + 90 = 180 of 300 m2
    result = matching.match(ref, cand)
    assert result.ref_cover[0] == pytest.approx(0.6)
    assert list(result.ref_class) == [MATCHED]


def test_overlapping_partners_are_not_counted_twice():
    ref = [box(0, 0, 10, 20)]                          # 200 m2
    same = box(0, 0, 10, 6.5)                          # 65 m2 on the reference, 32.5 %
    result = matching.match(ref, [same, same])         # two identical partners
    assert list(result.ref_links) == [2]
    assert result.ref_cover[0] == pytest.approx(0.325)
    assert list(result.ref_class) == [PARTIAL]         # a sum would give 65 % and a false match


def test_cover_never_exceeds_one():
    ref = [square(0, 0)]
    cand = [square(0, 0), box(-1, -1, 11, 11), box(0, 0, 10, 6)]
    result = matching.match(ref, cand)
    assert result.ref_cover[0] == pytest.approx(1.0)
    assert (result.cand_cover <= 1.0 + 1e-9).all()


def test_partly_overlapping_partners_cover_their_union():
    ref = [box(0, 0, 10, 10)]
    cand = [box(0, 0, 6, 10), box(4, 0, 10, 10)]       # 60 + 60 m2, sharing 20 m2
    result = matching.match(ref, cand)
    assert result.ref_cover[0] == pytest.approx(1.0)
    half = [box(0, 0, 4, 10), box(2, 0, 6, 10)]        # 40 + 40 m2, sharing 20 m2: union 60 m2
    assert matching.match(ref, half).ref_cover[0] == pytest.approx(0.6)


def test_overlap_below_the_link_rule_is_unlinked():
    left, right = [square(0, 0)], [box(9.8, 0, 19.8, 10)]      # 2 m2 shared by two 100 m2 footprints
    result = matching.match(left, right)
    assert matching.overlap_pairs(left, right)[2][0] == pytest.approx(2.0)
    assert list(result.ref_class) == [UNLINKED] and list(result.cand_class) == [UNLINKED]


# ---------------------------------------------------------------- offset and overlap measures
def test_one_to_one_offset_and_iou():
    ref, cand = [square(0, 0)], [square(1, 0)]
    result = matching.match(ref, cand)
    metrics = matching.one_to_one_metrics(ref, cand, result)
    assert metrics["dx"][0] == pytest.approx(1.0) and metrics["dy"][0] == pytest.approx(0.0)
    assert metrics["distance"][0] == pytest.approx(1.0)
    assert metrics["iou"][0] == pytest.approx(90.0 / 110.0)


def test_one_to_one_metrics_skip_other_groups():
    ref = [box(0, 0, 30, 10), square(100, 0)]
    cand = [box(0, 0, 10, 10), box(10, 0, 20, 10), square(100, 0)]
    result = matching.match(ref, cand)
    metrics = matching.one_to_one_metrics(ref, cand, result)
    assert list(metrics["ref"]) == [1] and list(metrics["cand"]) == [2]


def test_self_overlaps_and_duplicates():
    shapes = [square(0, 0), square(0.2, 0), square(50, 0), box(55, 0, 65, 10)]
    found = matching.self_overlaps(shapes)
    assert found["overlap_pairs"] == 2          # the near-copy, and the 5 m overlap
    assert found["duplicate_pairs"] == 1        # only the near-copy is above 90 %
    assert list(found["in_duplicate"]) == [True, True, False, False]
    assert list(found["in_overlap"]) == [True, True, True, True]


def test_vertex_coincidence():
    from scipy.spatial import cKDTree
    import shapely

    reference = [square(0, 0)]
    tree = cKDTree(shapely.get_coordinates(np.array(reference, dtype=object)))
    copied, shifted = square(0.1, 0.1), square(3, 3)
    share = matching.vertex_coincidence([copied, shifted], tree, tolerance_m=0.3)
    assert share[0] == pytest.approx(1.0) and share[1] == pytest.approx(0.0)


def test_vertex_coincidence_counts_the_closing_vertex_once():
    from scipy.spatial import cKDTree
    import shapely
    from shapely.geometry import Polygon

    # Nine distinct vertices; eight lie on reference vertices, the ninth does not.
    ring = [(0, 0), (10, 0), (20, 0), (20, 10), (20, 20), (10, 20), (0, 20), (0, 10), (5, 5)]
    reference = Polygon(ring[:8])
    tree = cKDTree(shapely.get_coordinates(np.array([reference], dtype=object)))
    share = matching.vertex_coincidence([Polygon(ring)], tree, tolerance_m=0.3)
    assert share[0] == pytest.approx(8 / 9)            # not 9 / 10, which would pass a 90 % threshold
    coordinates, owner = matching.ring_vertices([Polygon(ring), square(0, 0)])
    assert len(coordinates) == 9 + 4 and list(np.bincount(owner)) == [9, 4]


def test_ring_vertices_handle_holes_and_multipolygons():
    from shapely.geometry import MultiPolygon, Polygon

    holed = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], [[(2, 2), (4, 2), (4, 4), (2, 4)]])
    multi = MultiPolygon([square(20, 0), square(40, 0)])
    coordinates, owner = matching.ring_vertices([holed, multi])
    assert list(np.bincount(owner)) == [8, 8]


# ---------------------------------------------------------------- class rules
def test_reference_scope_rules_and_their_order():
    area = [150.0, 19.9, 20.0, 150.0, 150.0, 10.0, 150.0, 10.0]
    kind = ["Elu- või ühiskondlik hoone", "Kõrval- või tootmishoone", "Kõrval- või tootmishoone", "Vare",
            "Elu- või ühiskondlik hoone", "Vundament", "Ehitatav hoone", "Elu- või ühiskondlik hoone"]
    status = ["Olemas", None, float("nan"), "Olemas", "Püstitamisel", "Kavandatav", "Olemas", "Kavandatav"]
    assert list(classes.reference_scope(area, kind, status)) == [
        classes.CORE, classes.UNDER_MIN_AREA, classes.CORE, classes.NOT_STANDING,
        classes.NOT_BUILT, classes.NOT_STANDING, classes.NOT_STANDING, classes.NOT_BUILT]


def test_reference_scope_without_register_status():
    assert list(classes.reference_scope([25.0, 5.0], ["Kelder", "Kõrval- või tootmishoone"])) == [
        classes.NOT_STANDING, classes.UNDER_MIN_AREA]


def test_candidate_scope_rules():
    area = [100.0, 100.0, 19.0, 19.0, 100.0, 100.0]
    kind = ["yes", "greenhouse", "house", "roof", None, "garage"]
    underground = [False, False, False, False, False, True]
    assert list(classes.candidate_scope(area, kind, underground)) == [
        classes.COMPARABLE, classes.OTHER_KIND, classes.UNDER_MIN_AREA, classes.OTHER_KIND,
        classes.COMPARABLE, classes.OTHER_KIND]


def test_result_names_mirror_each_other():
    states = np.array([MATCHED, PARTIAL, UNLINKED], dtype=object)
    assert list(classes.reference_result(states)) == ["matched", "outdated_shape", "missing"]
    assert list(classes.candidate_result(states)) == ["matched", "shape_differs", "surplus"]
