"""Core arithmetic of the vegetation change sample.

Pure functions on numpy arrays and plain dictionaries: reflectance conversion,
cloud masking, the vegetation index, the yearly composite, the change classes,
the minimum mapped patch and the area arithmetic. Nothing here reads a file or
the network, so every rule can be tested on a small fixture (see tests/).
"""

from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

# ----------------------------------------------------------------------------
# Constants of the method. project.yaml repeats them; the pipeline checks that
# the two agree.
# ----------------------------------------------------------------------------
CELL_M = 10.0                       # analysis cell, EPSG:3301
GRID_SNAP_M = 100.0                 # the grid frame is snapped outwards to this multiple
ANALYSIS_CRS = "EPSG:3301"

# Scene Classification Layer (SCL) classes of Sentinel-2 L2A.
SCL_LABELS = {
    0: "no data", 1: "saturated or defective", 2: "dark area", 3: "cloud shadow", 4: "vegetation",
    5: "not vegetated", 6: "water", 7: "unclassified", 8: "cloud, medium probability",
    9: "cloud, high probability", 10: "thin cirrus", 11: "snow or ice",
}
# Clear means a class that describes the ground. Cloud, shadow, cirrus, no data and
# saturated pixels are the classes the method must mask; dark area, unclassified and
# snow are masked as well because they are mostly undetected shadow and cloud edge.
SCL_CLEAR = (4, 5, 6)

MIN_BAND_SUM = 0.01                 # reflectance; an observation with red + nir below it has no NDVI
                                    # (a ratio of two near-zero values is noise) and does not count as clear
MIN_CLEAR_OBSERVATIONS = 3          # clear scenes a pixel needs in a year
THRESHOLD_K = 4.0                   # change threshold in robust standard deviations
THRESHOLD_K_STEP = 0.5              # sensitivity runs at k - step and k + step
MIN_PATCH_PIXELS = 25               # minimum mapped patch: 25 cells of 100 m2 = 0.25 ha
PATCH_CONNECTIVITY = 4              # cells that share a side form one patch

NODATA_CHANGE = -128                # int8 code of "not enough clear data"
LOSS, STABLE, GAIN = -1, 0, 1

# Land cover classes of the rasterised topographic database extract.
LANDCOVER = {
    0: "unmapped (roads, buildings and other features without a land cover polygon)",
    1: "arable land", 2: "forest", 3: "shrub", 4: "open land (grassland and other open areas)",
    5: "wetland", 6: "peat field", 7: "yard", 8: "other land", 9: "standing water", 10: "watercourse",
}
LC_ARABLE = (1,)
LC_WATER = (9, 10)
LC_WOODY = (2, 3)


# ----------------------------------------------------------------------------
# Reflectance from item metadata
# ----------------------------------------------------------------------------
BASELINE_PROPERTIES = ("s2:processing_baseline", "processing:version")
OFFSET_ALREADY_APPLIED = ("earthsearch:boa_offset_applied",)


def reflectance_coefficients(properties: dict, asset: dict) -> tuple[float, float]:
    """Return (scale, offset) with reflectance = DN * scale + offset.

    Scale and offset come from the item, never from constants in this code:
    1. what the asset declares (raster:bands of STAC 1.0, or raster:scale and
       raster:offset of STAC 1.1);
    2. else ESA's encoding for the item's processing baseline (x 10000, plus
       1000 from baseline 04.00, 25 January 2022, on);
    3. an offset the catalogue says it has already applied to the pixels is
       never applied a second time.
    """
    band = (asset.get("raster:bands") or [{}])[0]
    scale = asset.get("raster:scale", band.get("scale"))
    offset = asset.get("raster:offset", band.get("offset"))
    if scale is None and offset is not None:
        raise ValueError("the asset declares an offset but no scale")
    if scale is None:
        baselines = [properties[name] for name in BASELINE_PROPERTIES if name in properties]
        if not baselines:
            raise ValueError("no scale, offset or processing baseline in the item")
        baseline = tuple(int(part) for part in str(baselines[0]).split("."))
        scale, offset = 1e-4, (-0.1 if baseline >= (4, 0) else 0.0)
    if offset is None:
        offset = 0.0
    if any(properties.get(name) for name in OFFSET_ALREADY_APPLIED):
        offset = 0.0
    return float(scale), float(offset)


def to_reflectance(dn: np.ndarray, scale: float, offset: float) -> np.ndarray:
    """Digital numbers to reflectance; DN 0 (the band's no data) becomes NaN.

    Shift, then scale: in float32 DN * scale + offset turns DN 1000 at offset
    -0.1 into -7e-9 instead of 0.
    """
    values = dn.astype(np.float32)
    reflectance = (values + np.float32(offset / scale)) * np.float32(scale)
    reflectance[dn == 0] = np.nan
    return reflectance


# ----------------------------------------------------------------------------
# Masking and index
# ----------------------------------------------------------------------------
def clear_mask(scl: np.ndarray) -> np.ndarray:
    """True where the scene classification names a ground class."""
    return np.isin(scl, SCL_CLEAR)


def normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(a - b) / (a + b); NaN where a band is negative, missing or the sum is too small."""
    with np.errstate(invalid="ignore", divide="ignore"):
        total = a + b
        index = (a - b) / total
        valid = (a >= 0) & (b >= 0) & (total >= MIN_BAND_SUM)
    return np.where(valid, index, np.nan).astype(np.float32)


def scene_ndvi(red_dn: np.ndarray, nir_dn: np.ndarray, scl: np.ndarray,
               red_coefficients: tuple[float, float], nir_coefficients: tuple[float, float]) -> np.ndarray:
    """NDVI of one scene on clear pixels; NaN where cloud, shadow or no data.

    An observation counts as clear only when its NDVI is defined: a clear-class pixel whose
    red + nir reflectance is below MIN_BAND_SUM (or negative) is NaN as well.
    """
    red = to_reflectance(red_dn, *red_coefficients)
    nir = to_reflectance(nir_dn, *nir_coefficients)
    ndvi = normalized_difference(nir, red)
    ndvi[~clear_mask(scl)] = np.nan
    return ndvi


def undefined_index_mask(red_dn: np.ndarray, nir_dn: np.ndarray, scl: np.ndarray, ndvi: np.ndarray) -> np.ndarray:
    """True where a clear-class observation with data in both bands still has no NDVI.

    These are the observations the low-reflectance rule (MIN_BAND_SUM) or a negative band removes.
    """
    return clear_mask(scl) & (red_dn != 0) & (nir_dn != 0) & ~np.isfinite(ndvi)


class MaxComposite:
    """Running per-pixel maximum of NDVI and count of clear observations."""

    def __init__(self, shape: tuple[int, int]):
        self.maximum = np.full(shape, -np.inf, dtype=np.float32)
        self.count = np.zeros(shape, dtype=np.uint8)

    def add(self, ndvi: np.ndarray) -> None:
        valid = np.isfinite(ndvi)
        self.count += valid
        np.fmax(self.maximum, np.where(valid, ndvi, -np.inf), out=self.maximum)

    def result(self, min_observations: int = MIN_CLEAR_OBSERVATIONS) -> np.ndarray:
        """Composite NDVI; NaN where a pixel has fewer clear observations than the minimum."""
        return np.where(self.count >= min_observations, self.maximum, np.nan).astype(np.float32)


# ----------------------------------------------------------------------------
# Threshold and classes
# ----------------------------------------------------------------------------
def robust_centre_and_sigma(values: np.ndarray) -> tuple[float, float]:
    """Median and 1.4826 x median absolute deviation of the finite values.

    The plain mean and standard deviation are pulled by the changed pixels
    themselves; the median and MAD describe the unchanged majority.
    """
    finite = values[np.isfinite(values)].astype(np.float64)
    if finite.size == 0:
        raise ValueError("no finite values")
    centre = float(np.median(finite))
    sigma = float(1.4826 * np.median(np.abs(finite - centre)))
    return centre, sigma


def classify_change(difference: np.ndarray, analysed: np.ndarray, centre: float, sigma: float,
                    k: float = THRESHOLD_K) -> np.ndarray:
    """int8 classes: -1 loss, 0 stable, 1 gain, -128 no data.

    Loss is difference <= centre - k * sigma, gain is difference >= centre + k * sigma.
    A pixel outside the analysed land or without a difference is no data, never "no change".
    When the spread is zero (or k is not positive) there is no threshold to exceed: every valid
    pixel is stable. Loss and gain never overlap, so one cannot overwrite the other.
    """
    out = np.full(difference.shape, NODATA_CHANGE, dtype=np.int8)
    valid = analysed & np.isfinite(difference)
    out[valid] = STABLE
    margin = k * sigma
    if not (np.isfinite(margin) and margin > 0):
        return out
    with np.errstate(invalid="ignore"):
        out[valid & (difference <= centre - margin)] = LOSS
        out[valid & (difference >= centre + margin)] = GAIN
    return out


def label_patches(mask: np.ndarray, connectivity: int = PATCH_CONNECTIVITY) -> tuple[np.ndarray, np.ndarray]:
    """Label connected patches of a boolean mask; returns (labels, pixels per label)."""
    structure = np.ones((3, 3), dtype=bool) if connectivity == 8 else ndimage.generate_binary_structure(2, 1)
    labels, count = ndimage.label(mask, structure=structure)
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    return labels, sizes


def apply_minimum_patch(classes: np.ndarray, min_pixels: int = MIN_PATCH_PIXELS,
                        connectivity: int = PATCH_CONNECTIVITY) -> np.ndarray:
    """Set loss and gain patches smaller than the minimum mapped patch to stable.

    Loss and gain are labelled separately, so a loss patch never merges with a gain patch.
    """
    out = classes.copy()
    for value in (LOSS, GAIN):
        labels, sizes = label_patches(classes == value, connectivity)
        small = sizes < min_pixels
        small[0] = False
        out[small[labels]] = STABLE
    return out


def dilate(mask: np.ndarray, pixels: int = 1) -> np.ndarray:
    """Grow a mask by whole cells in all eight directions (the guard band)."""
    if pixels <= 0:
        return mask.copy()
    return ndimage.binary_dilation(mask, structure=np.ones((3, 3), dtype=bool), iterations=pixels)


# ----------------------------------------------------------------------------
# Area
# ----------------------------------------------------------------------------
def hectares(pixels, cell_m: float = CELL_M):
    """Area of a number of square cells of a projected grid, in hectares."""
    return np.asarray(pixels, dtype=np.float64) * (cell_m * cell_m) / 10_000.0


def grid_frame(bounds: tuple[float, float, float, float], cell_m: float = CELL_M,
               snap_m: float = GRID_SNAP_M) -> dict:
    """The analysis grid: the bounds snapped outwards, north-up, square cells.

    Returns west, south, east, north (metres, EPSG:3301), width and height (cells).
    """
    west = math.floor(bounds[0] / snap_m) * snap_m
    south = math.floor(bounds[1] / snap_m) * snap_m
    east = math.ceil(bounds[2] / snap_m) * snap_m
    north = math.ceil(bounds[3] / snap_m) * snap_m
    return {"west": west, "south": south, "east": east, "north": north, "cell_m": cell_m,
            "width": int(round((east - west) / cell_m)), "height": int(round((north - south) / cell_m))}


def cell_centres(frame: dict) -> tuple[np.ndarray, np.ndarray]:
    """x of every column centre and y of every row centre (row 0 is the northern row)."""
    x = frame["west"] + (np.arange(frame["width"]) + 0.5) * frame["cell_m"]
    y = frame["north"] - (np.arange(frame["height"]) + 0.5) * frame["cell_m"]
    return x, y


def nearest_source_index(x_source: np.ndarray, y_source: np.ndarray, origin_x: float, origin_y: float,
                         pixel_m: float, shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Row and column of the source pixel that contains each point, plus an inside flag.

    The source grid is north-up with its upper-left corner at (origin_x, origin_y).
    Taking the containing pixel is nearest-neighbour resampling: no value is blended.
    """
    col = np.floor((x_source - origin_x) / pixel_m).astype(np.int64)
    row = np.floor((origin_y - y_source) / pixel_m).astype(np.int64)
    inside = (row >= 0) & (row < shape[0]) & (col >= 0) & (col < shape[1])
    return row, col, inside
