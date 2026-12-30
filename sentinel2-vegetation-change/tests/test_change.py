"""Tests of the index, the masking, the threshold and the area arithmetic on small fixtures.

Run from the sample folder:  python -m pytest tests -q
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import change  # noqa: E402
import imagery  # noqa: E402
import pipeline  # noqa: E402

BAND = {"raster:bands": [{"nodata": 0, "data_type": "uint16", "scale": 0.0001, "offset": -0.1}]}


# ---------------------------------------------------------------- reflectance from item metadata
def test_declared_offset_is_applied_when_the_catalogue_has_not_applied_it():
    assert change.reflectance_coefficients({"s2:processing_baseline": "05.11"}, BAND) == (0.0001, -0.1)


def test_offset_already_applied_by_the_catalogue_is_not_applied_twice():
    properties = {"s2:processing_baseline": "05.11", "earthsearch:boa_offset_applied": True}
    assert change.reflectance_coefficients(properties, BAND) == (0.0001, 0.0)


def test_stac_1_1_fields_win_over_raster_bands():
    asset = {"raster:scale": 0.0001, "raster:offset": -0.1, "raster:bands": [{"scale": 1, "offset": 5}]}
    assert change.reflectance_coefficients({}, asset) == (0.0001, -0.1)


@pytest.mark.parametrize("baseline, offset", [("03.01", 0.0), ("04.00", -0.1), ("05.11", -0.1)])
def test_undeclared_scale_falls_back_to_the_processing_baseline(baseline, offset):
    assert change.reflectance_coefficients({"s2:processing_baseline": baseline}, {}) == (0.0001, offset)


def test_missing_scale_and_baseline_is_an_error():
    with pytest.raises(ValueError):
        change.reflectance_coefficients({}, {})
    with pytest.raises(ValueError):
        change.reflectance_coefficients({}, {"raster:bands": [{"offset": -0.1}]})


def test_digital_numbers_to_reflectance():
    dn = np.array([[0, 1000, 3000]], dtype=np.uint16)
    shifted = change.to_reflectance(dn, 0.0001, -0.1)
    assert np.isnan(shifted[0, 0])                          # DN 0 is the band's no data
    assert shifted[0, 1] == 0.0                             # exactly zero, not -7e-9
    assert shifted[0, 2] == pytest.approx(0.2, abs=1e-6)
    plain = change.to_reflectance(dn, 0.0001, 0.0)
    assert plain[0, 2] == pytest.approx(0.3, abs=1e-6)


def test_the_same_ground_gives_the_same_ndvi_with_and_without_a_stored_offset():
    """A scene stored with the +1000 shift and a scene the catalogue has already shifted back."""
    rng = np.random.default_rng(7)
    red_true = rng.integers(150, 900, size=(20, 20)).astype(np.uint16)
    nir_true = rng.integers(1500, 5000, size=(20, 20)).astype(np.uint16)
    scl = np.full((20, 20), 4, dtype=np.uint8)
    applied = {"earthsearch:boa_offset_applied": True, "s2:processing_baseline": "05.11"}
    not_applied = {"s2:processing_baseline": "05.11"}
    a = change.scene_ndvi(red_true, nir_true, scl, change.reflectance_coefficients(applied, BAND),
                          change.reflectance_coefficients(applied, BAND))
    b = change.scene_ndvi(red_true + 1000, nir_true + 1000, scl, change.reflectance_coefficients(not_applied, BAND),
                          change.reflectance_coefficients(not_applied, BAND))
    assert np.allclose(a, b, atol=1e-5)
    # Ignoring the offset on shifted pixels would bias every value downwards.
    biased = change.normalized_difference((nir_true + 1000) * 1e-4, (red_true + 1000) * 1e-4)
    assert (a - biased).min() > 0.05


# ---------------------------------------------------------------- index and masking
def test_ndvi_values():
    nir = np.array([0.40, 0.30, 0.05, -0.01, 0.004], dtype=np.float32)
    red = np.array([0.05, 0.30, 0.20, 0.10, 0.004], dtype=np.float32)
    ndvi = change.normalized_difference(nir, red)
    assert ndvi[0] == pytest.approx((0.40 - 0.05) / 0.45, abs=1e-6)
    assert ndvi[1] == 0.0
    assert ndvi[2] == pytest.approx(-0.6, abs=1e-6)
    assert np.isnan(ndvi[3])                                # a negative band
    assert np.isnan(ndvi[4])                                # red + nir below MIN_BAND_SUM


def test_only_ground_classes_are_clear():
    scl = np.arange(12, dtype=np.uint8).reshape(1, 12)
    clear = change.clear_mask(scl)[0]
    assert [int(code) for code in np.flatnonzero(clear)] == [4, 5, 6]
    for cloud_or_shadow in (3, 8, 9, 10):
        assert not clear[cloud_or_shadow]


def test_scene_ndvi_masks_cloud_shadow_and_no_data():
    red = np.array([[500, 500, 500, 0]], dtype=np.uint16)
    nir = np.array([[4000, 4000, 4000, 4000]], dtype=np.uint16)
    scl = np.array([[4, 9, 3, 4]], dtype=np.uint8)
    ndvi = change.scene_ndvi(red, nir, scl, (1e-4, 0.0), (1e-4, 0.0))[0]
    assert ndvi[0] == pytest.approx((0.4 - 0.05) / 0.45, abs=1e-6)
    assert np.isnan(ndvi[1]) and np.isnan(ndvi[2])          # cloud, cloud shadow
    assert np.isnan(ndvi[3])                                # DN 0 although the class says vegetation


def test_composite_takes_the_maximum_and_needs_enough_clear_observations():
    nan = np.nan
    stack = [np.array([[0.80, 0.20, nan, nan]], dtype=np.float32),
             np.array([[0.70, 0.90, 0.50, nan]], dtype=np.float32),
             np.array([[0.60, nan, 0.40, nan]], dtype=np.float32)]
    composite = change.MaxComposite((1, 4))
    for scene in stack:
        composite.add(scene)
    assert composite.count.tolist() == [[3, 2, 2, 0]]
    result = composite.result(min_observations=3)[0]
    assert result[0] == pytest.approx(0.80)
    assert np.isnan(result[1:]).all()                       # too few clear observations: no data
    relaxed = composite.result(min_observations=2)[0]
    assert relaxed[1] == pytest.approx(0.90) and relaxed[2] == pytest.approx(0.50) and np.isnan(relaxed[3])


# ---------------------------------------------------------------- threshold and classes
def test_robust_centre_and_spread_ignore_the_changed_pixels():
    rng = np.random.default_rng(1)
    unchanged = rng.normal(-0.02, 0.03, 100_000)
    centre, sigma = change.robust_centre_and_sigma(unchanged)
    assert centre == pytest.approx(-0.02, abs=0.001) and sigma == pytest.approx(0.03, abs=0.001)
    with_change = np.concatenate([unchanged, np.full(3000, -0.6), [np.nan] * 10])
    centre2, sigma2 = change.robust_centre_and_sigma(with_change)
    assert centre2 == pytest.approx(centre, abs=0.002) and sigma2 == pytest.approx(sigma, abs=0.002)
    assert with_change[np.isfinite(with_change)].std() > 2 * sigma2     # the plain spread is stretched


def test_classes_and_inclusive_thresholds():
    # Binary-exact numbers, so "at the threshold" is not decided by rounding: loss <= -0.125, gain >= 0.1875.
    centre, sigma, k = 0.03125, 0.0390625, 4.0
    difference = np.array([[-0.5, -0.125, -0.124, 0.0, 0.187, 0.1875, 0.4, np.nan, -0.5]], dtype=np.float64)
    analysed = np.array([[True] * 8 + [False]])
    classes = change.classify_change(difference, analysed, centre, sigma, k)[0].tolist()
    assert classes == [change.LOSS, change.LOSS, change.STABLE, change.STABLE, change.STABLE, change.GAIN,
                       change.GAIN, change.NODATA_CHANGE, change.NODATA_CHANGE]


def test_a_stricter_threshold_removes_change():
    rng = np.random.default_rng(3)
    difference = rng.normal(0, 0.1, (200, 200))             # twice the spread the thresholds use: many cells beyond each
    analysed = np.ones((200, 200), dtype=bool)
    counts = []
    for k in (3.5, 4.0, 4.5):
        classes = change.classify_change(difference, analysed, 0.0, 0.05, k)
        counts.append((int((classes == change.LOSS).sum()), int((classes == change.GAIN).sum())))
    # Strict: the test must fail if the threshold k were ignored.
    assert counts[0][0] > counts[1][0] > counts[2][0] > 0
    assert counts[0][1] > counts[1][1] > counts[2][1] > 0
    # The counts are the cells beyond the thresholds, nothing else.
    for k, (loss, gain) in zip((3.5, 4.0, 4.5), counts):
        assert loss == int((difference <= -k * 0.05).sum()) and gain == int((difference >= k * 0.05).sum())


def test_zero_spread_marks_no_change():
    analysed = np.ones((5, 5), dtype=bool)
    flat = np.zeros((5, 5))
    classes = change.classify_change(flat, analysed, 0.0, 0.0, 4.0)
    assert (classes == change.STABLE).all()                 # 25 identical cells are not a 0.25 ha gain patch
    assert (change.apply_minimum_patch(classes) == change.STABLE).all()
    # Even real differences cannot be classed without a spread to measure them against.
    mixed = np.array([[-0.4, 0.0, 0.4]])
    assert change.classify_change(mixed, np.ones((1, 3), dtype=bool), 0.0, 0.0, 4.0).tolist() == [[0, 0, 0]]
    assert change.classify_change(mixed, np.ones((1, 3), dtype=bool), 0.0, 0.05, 0.0).tolist() == [[0, 0, 0]]
    # With a spread, loss and gain are disjoint and neither overwrites the other.
    assert change.classify_change(mixed, np.ones((1, 3), dtype=bool), 0.0, 0.05, 4.0).tolist() == [[-1, 0, 1]]


def test_low_reflectance_observation_is_not_a_clear_observation():
    # Class 4 (vegetation), valid digital numbers 40 and 50: red + nir = 0.009 < MIN_BAND_SUM.
    red = np.array([[40, 400, 0]], dtype=np.uint16)
    nir = np.array([[50, 4000, 50]], dtype=np.uint16)
    scl = np.array([[4, 4, 4]], dtype=np.uint8)
    ndvi = change.scene_ndvi(red, nir, scl, (1e-4, 0.0), (1e-4, 0.0))
    assert np.isnan(ndvi[0, 0]) and np.isfinite(ndvi[0, 1]) and np.isnan(ndvi[0, 2])
    excluded = change.undefined_index_mask(red, nir, scl, ndvi)
    assert excluded.tolist() == [[True, False, False]]      # the band no data pixel is not counted here
    # With two other clear observations the pixel has two, not three, and is no data.
    composite = change.MaxComposite((1, 3))
    for scene in (ndvi, np.full((1, 3), 0.8, dtype=np.float32), np.full((1, 3), 0.7, dtype=np.float32)):
        composite.add(scene)
    assert composite.count.tolist() == [[2, 3, 2]]
    assert np.isnan(composite.result(min_observations=3)[0, 0])


def test_minimum_mapped_patch():
    classes = np.zeros((30, 30), dtype=np.int8)
    classes[1:6, 1:6] = change.LOSS                         # 25 cells: kept
    classes[10:14, 1:7] = change.LOSS                       # 24 cells: removed
    classes[20:25, 1:5] = change.GAIN                       # 20 cells ...
    classes[20:25, 5:6] = change.LOSS                       # ... beside 5 loss cells: both too small, never merged
    classes[1:6, 10:14] = change.GAIN                       # 20 cells joined to
    classes[6:11, 14:15] = change.GAIN                      # 5 cells only by a corner: two patches, both removed
    classes[15, 15] = change.NODATA_CHANGE
    out = change.apply_minimum_patch(classes, min_pixels=25, connectivity=4)
    assert (out == change.LOSS).sum() == 25 and (out[1:6, 1:6] == change.LOSS).all()
    assert (out == change.GAIN).sum() == 0
    assert out[15, 15] == change.NODATA_CHANGE              # no data stays no data
    joined = change.apply_minimum_patch(classes, min_pixels=25, connectivity=8)
    assert (joined == change.GAIN).sum() == 25              # with corner contact the two parts are one patch


def test_guard_band_grows_by_one_cell_in_all_eight_directions():
    mask = np.zeros((5, 5), dtype=bool)
    mask[2, 2] = True
    assert change.dilate(mask, 1).sum() == 9
    assert change.dilate(mask, 0).sum() == 1


# ---------------------------------------------------------------- area and grid arithmetic
def test_hectares_of_cells():
    assert change.hectares(25) == 0.25
    assert change.hectares(1) == 0.01
    assert change.hectares(np.array([100, 10_000])).tolist() == [1.0, 100.0]
    assert change.hectares(4, cell_m=20.0) == 0.16


def test_grid_frame_snaps_outwards_and_counts_cells():
    frame = change.grid_frame((621005.83, 6433781.83, 647354.09, 6479867.7))
    assert (frame["west"], frame["south"], frame["east"], frame["north"]) == (621000.0, 6433700.0, 647400.0, 6479900.0)
    assert (frame["width"], frame["height"]) == (2640, 4620)
    x, y = change.cell_centres(frame)
    assert x[0] == 621005.0 and y[0] == 6479895.0 and x[-1] == 647395.0 and y[-1] == 6433705.0


def test_nearest_source_pixel_is_the_one_that_contains_the_point():
    x = np.array([399960.0, 399969.99, 399970.0, 400059.0, 399950.0])
    y = np.array([6500040.0, 6500030.01, 6500030.0, 6499941.0, 6500040.0])
    row, col, inside = change.nearest_source_index(x, y, 399960.0, 6500040.0, 10.0, (10, 10))
    assert row.tolist()[:4] == [0, 0, 1, 9] and col.tolist()[:4] == [0, 0, 1, 9]
    assert inside.tolist() == [True, True, True, True, False]


def test_window_alignment_and_pixel_hash():
    window = imagery.window_for((443785.0, 6452705.0, 472215.0, 6500035.0), 399960.0, 6500040.0, 20.0, align=1)
    assert window == {"col_off": 2191, "row_off": 0, "width": 1422, "height": 2367}
    a = np.arange(12, dtype=np.uint16).reshape(3, 4)
    assert imagery.array_sha256(a) == imagery.array_sha256(a.copy())
    assert imagery.array_sha256(a) != imagery.array_sha256(a.reshape(4, 3))
    assert imagery.array_sha256(a) != imagery.array_sha256(a.astype(np.uint8))
    changed = a.copy()
    changed[0, 0] = 1
    assert imagery.array_sha256(a) != imagery.array_sha256(changed)


# ---------------------------------------------------------------- patches: polygons, hectares, tables
def synthetic_case():
    shape_ = (40, 40)
    frame = {"west": 600000.0, "south": 6400000.0, "east": 600400.0, "north": 6400400.0, "cell_m": 10.0,
             "width": 40, "height": 40}
    grid = {"frame": frame, "shape": shape_, "transform": from_origin(600000.0, 6400400.0, 10.0, 10.0),
            "units": [{"index": 1, "name": "West", "ehak_code": "0001", "type": "küla"},
                      {"index": 2, "name": "East", "ehak_code": "0002", "type": "küla"}],
            "unit_grid": np.repeat(np.array([[1] * 20 + [2] * 20], dtype=np.uint8), 40, axis=0)}
    classes = np.zeros(shape_, dtype=np.int8)
    classes[2:8, 2:8] = change.LOSS                         # 36 cells, with a hole
    classes[4, 4] = change.STABLE
    classes[20:25, 25:35] = change.GAIN                     # 50 cells
    landcover = np.full(shape_, 2, dtype=np.uint8)
    landcover[20:25, 25:35] = 4
    a = np.full(shape_, 0.9, dtype=np.float32)
    b = a.copy()
    b[classes == change.LOSS] = 0.4
    b[classes == change.GAIN] = 0.95
    a[classes == change.GAIN] = 0.5
    masks = {"landcover": landcover, "woody": landcover == 2}
    scenes = {"years": {pipeline.YEAR_A: {"ndvi": a}, pipeline.YEAR_B: {"ndvi": b}}}
    result = {"classes": classes, "difference": b - a}
    hansen = np.zeros(shape_, dtype=np.uint8)
    hansen[2:8, 2:5] = 24                                   # half of the loss patch is loss of 2024
    checks = {"hansen": hansen, "notice_flags": np.zeros(shape_, dtype=np.uint8)}
    return grid, masks, scenes, result, checks


def test_patch_polygons_carry_the_area_of_their_cells():
    grid, masks, scenes, result, checks = synthetic_case()
    patches = pipeline.build_patches(grid, masks, scenes, result, checks)
    assert [p["id"] for p in patches] == ["L0001", "G0001"]
    loss, gain = patches
    assert loss["cells"] == 35 and loss["area_ha"] == 0.35 and gain["cells"] == 50 and gain["area_ha"] == 0.5
    assert loss["settlement"] == "West" and gain["settlement"] == "East"
    assert loss["land_cover"] == "forest" and loss["woody_share_pct"] == 100.0 and gain["woody_share_pct"] == 0.0
    assert loss["ndvi_change"] == pytest.approx(-0.5, abs=1e-3) and gain["ndvi_change"] == pytest.approx(0.45, abs=1e-3)
    assert loss["hansen_loss_2022_2025_share_pct"] == pytest.approx(100 * 17 / 35, abs=0.1)
    # The polygon, measured on the ellipsoid from its lon/lat vertices, has the area of 35 cells of 100 m2.
    import pyproj
    area, _ = pyproj.Geod(ellps="GRS80").geometry_area_perimeter(loss["_wgs"])
    assert abs(area) == pytest.approx(3500, rel=0.002)
    assert loss["_wgs"].is_valid and len(loss["_wgs"].interiors) == 1


def test_patch_size_table_sums_cells():
    patches = [{"kind": "loss", "cells": 35, "area_ha": 0.35, "_woody_cells": 35},
               {"kind": "loss", "cells": 120, "area_ha": 1.2, "_woody_cells": 60},
               {"kind": "gain", "cells": 50, "area_ha": 0.5, "_woody_cells": 10}]
    rows = {row["min_patch_ha"]: row for row in pipeline.patch_size_rows(patches)}
    assert rows[0.25]["loss_ha"] == 1.55 and rows[0.25]["loss_patches"] == 2 and rows[0.25]["canonical"] is True
    assert rows[0.25]["net_ha"] == -1.05 and rows[0.25]["woody_loss_ha"] == 0.95 and rows[0.25]["woody_gain_ha"] == 0.1
    assert rows[0.5]["loss_ha"] == 1.2 and rows[0.5]["gain_ha"] == 0.5 and rows[0.5]["net_ha"] == -0.7
    assert rows[0.5]["woody_loss_ha"] == 0.6                 # every figure follows the size, none stays behind
    assert rows[1.0]["gain_patches"] == 0 and rows[1.0]["net_ha"] == -1.2 and rows[1.0]["woody_gain_ha"] == 0.0
    assert rows[2.0]["loss_ha"] == 0.0 and rows[2.0]["net_ha"] == 0.0


def test_overlay_extent_is_the_extent_of_the_image_written():
    # 1,369.4 pixels across are written as 1,370: the image ends 0.6 pixel past the frame, and so must its bounds.
    west, north, step = 2_900_000.0, 8_090_000.0, 38.0
    frame_east, frame_south = west + 1369.4 * step, north - 2395.2 * step
    width, height = int(np.ceil((frame_east - west) / step)), int(np.ceil((north - frame_south) / step))
    left, bottom, right, top = pipeline.image_extent(west, north, step, width, height)
    assert (left, top) == (west, north)
    assert right == west + 1370 * step and bottom == north - 2396 * step
    assert right > frame_east and bottom < frame_south
    # With these bounds the centre of the last column is where the sampler put it.
    assert left + (width - 0.5) * (right - left) / width == pytest.approx(west + (width - 0.5) * step)


def test_a_run_without_any_change_goes_through_findings_and_readme(monkeypatch):
    """Identical NDVI in both summers: zero spread, zero loss and gain, and no division by zero afterwards."""
    import shapely
    import records

    n = 30
    shape_ = (n, n)
    frame = {"west": 600000.0, "south": 6400000.0, "east": 600300.0, "north": 6400300.0, "cell_m": 10.0,
             "width": n, "height": n}
    everywhere = np.ones(shape_, dtype=bool)
    nowhere = np.zeros(shape_, dtype=bool)
    grid = {"frame": frame, "shape": shape_, "transform": from_origin(600000.0, 6400300.0, 10.0, 10.0),
            "municipality": everywhere, "polygon": shapely.box(600000, 6400000, 600300, 6400300),
            "boundary_properties": {"omavalitsus": "Test", "maakond": "Test county", "ehak_kood": "0000"},
            "units": [{"index": 1, "name": "Only", "ehak_code": "0001", "type": "küla"}],
            "unit_grid": np.ones(shape_, dtype=np.uint8)}
    masks = {"landcover": np.full(shape_, 2, dtype=np.uint8), "arable": nowhere, "water": nowhere, "guard": nowhere,
             "analysed": everywhere, "woody": everywhere}
    ndvi = np.full(shape_, 0.85, dtype=np.float32)
    year = {"ndvi": ndvi, "count": np.full(shape_, 3, dtype=np.uint8), "scenes": 3,
            "undefined_count": np.zeros(shape_, dtype=np.uint8)}
    scenes = {"years": {pipeline.YEAR_A: dict(year), pipeline.YEAR_B: dict(year)},
              "scene_rows": [{"year": y, "date": f"{y}-07-01"} for y in (pipeline.YEAR_A, pipeline.YEAR_B)]}
    monkeypatch.setattr(pipeline, "hansen_on_grid", lambda grid: np.zeros(shape_, dtype=np.uint8))
    monkeypatch.setattr(pipeline, "notices_on_grid", lambda grid: (np.zeros(shape_, dtype=np.uint8), {
        "features_in_snapshot": 0, "used_by_work_code": {}, "skipped_decided_after_window": 0,
        "skipped_not_approved": 0, "unknown_work_codes": {}, "decided_until": pipeline.NOTICE_UNTIL}))

    result = pipeline.classify(grid, masks, scenes)
    assert result["sigma"] == 0.0
    for variant in result["variants"].values():
        assert (variant["mapped"] == change.STABLE).all()
    checks = pipeline.cross_check(grid, masks, result)
    summary = pipeline.summarise(grid, masks, scenes, result, checks)
    patches = pipeline.build_patches(grid, masks, scenes, result, checks)
    assert patches == [] and summary["total"]["loss_ha"] == 0.0 and summary["total"]["gain_ha"] == 0.0
    summary["patch_size_rows"] = pipeline.patch_size_rows(patches)
    facts = records.collect_facts(None, grid, masks, scenes, result, checks, summary, patches, {"overview": {}}, {
        "year_a": pipeline.YEAR_A, "year_b": pipeline.YEAR_B, "guard_pixels": pipeline.GUARD_PIXELS,
        "sensitivity_k": list(pipeline.SENSITIVITY_K), "status_classes": pipeline.STATUS, "notice_groups": {},
        "difference_bins": [], "overview_cell_m": 20.0, "patch_size_options_ha": list(pipeline.PATCH_SIZE_OPTIONS_HA),
        "season_window": list(pipeline.SEASON_WINDOW)})

    rows_k = sorted(facts["sensitivity_rows"], key=lambda row: row["k"])
    assert records.sensitivity_spread(rows_k) == {"loss_ha": [0.0, 0.0], "gain_ha": [0.0, 0.0]}
    items = records.findings_items(facts)
    assert [item["id"] for item in items] == ["F1", "F2", "F3", "F4"]
    assert "lost on 0 ha and gained on 0 ha" in items[0]["statement"]
    assert "0 ha of the loss (0 %)" in items[1]["statement"]
    blocks = records.readme_blocks(facts)
    assert "**lost on 0 ha** and **gained on 0 ha**" in blocks["answer"]
    assert "| **Vegetation cover lost** | **0** | 0.0 % |" in blocks["result"]
    assert set(blocks) == {"answer", "result", "crosscheck", "clearobs"}
    assert records.percent(1.0, 0.0) == 0.0 and records.percent(1.0, 4.0) == 25.0


def test_palette_png_round_trip(tmp_path):
    indices = np.array([[0, 1, 2], [2, 1, 0]], dtype=np.uint8)
    path = tmp_path / "x.png"
    pipeline.write_png(path, indices, [(0, 0, 0, 0), (255, 0, 0, 255), (0, 0, 255, 128)])
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, depth, colour_type = struct.unpack(">IIBB", data[16:26])
    assert (width, height, depth, colour_type) == (3, 2, 8, 3)
    start = data.index(b"IDAT") + 4
    length = struct.unpack(">I", data[start - 8:start - 4])[0]
    rows = np.frombuffer(zlib.decompress(data[start:start + length]), dtype=np.uint8).reshape(2, 4)
    assert (rows[:, 0] == 0).all() and (rows[:, 1:] == indices).all()
